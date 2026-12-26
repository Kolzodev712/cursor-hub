"""Completion evaluation, guarded readiness, and bounded stop-hook continuation."""
from __future__ import annotations

import os
import re
from typing import Any

from .config import ConfigError, load_verification_config, required_checks_for, review_requirement
from .fingerprint import fingerprint_source_state
from .task import (
    DEFAULT_BUDGET,
    TERMINAL,
    TaskError,
    get_active_task_id,
    load_task,
    mutate_task,
    record_failure_signature,
    record_verification_invocation,
    maybe_count_repair_after_source_change,
)
from .verify import load_recorded_results, run_verification

READY_STATUSES = frozenset({"READY", "ACCEPTED"})
TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2}T[\d:.+-]+")


def _required_completion_checks(root: str, task: dict[str, Any]) -> list[str]:
    try:
        cfg = load_verification_config(root)
    except ConfigError:
        return ["__missing_config__"]
    return required_checks_for(
        cfg,
        level=str(task.get("required_verification_level") or "completion"),
        task_class=str(task.get("task_class") or "") or None,
    )


def _changed_paths(task: dict[str, Any], current_files: dict[str, str]) -> list[str]:
    start = task.get("starting_files") or {}
    changed = []
    for path in sorted(set(start) | set(current_files)):
        if start.get(path) != current_files.get(path):
            changed.append(path)
    return changed


def _scope_violations(task: dict[str, Any], changed: list[str]) -> list[str]:
    scope = task.get("authorized_scope") or {}
    if not isinstance(scope, dict):
        return []
    allowed = [str(p).rstrip("/") for p in (scope.get("allowed_paths") or [])]
    protected = [str(p).rstrip("/") for p in (scope.get("protected_paths") or [])]
    violations = []
    for path in changed:
        if any(path == p or path.startswith(p + "/") for p in protected):
            violations.append(path)
            continue
        if allowed and not any(path == p or path.startswith(p + "/") for p in allowed):
            if path.startswith(".cursor/harness/verification.json"):
                continue
            violations.append(path)
    return violations


def _review_blocks(task: dict[str, Any], current_fp: str) -> str | None:
    review = task.get("review") or {}
    required = bool(review.get("required"))
    status = str(review.get("status") or "NOT_REQUIRED")
    if review.get("source_fingerprint") and review.get("source_fingerprint") != current_fp:
        if required or status not in {"NOT_REQUIRED", None}:
            return "review is stale relative to current source"
    if not required:
        return None
    if status in {"PENDING", "IN_PROGRESS", "NOT_REQUIRED", None, ""}:
        return "required independent review was never completed"
    if status == "STALE":
        return "review is stale relative to current source"
    if status == "CHANGES_REQUIRED":
        return "independent review requires changes"
    blocking = [
        f
        for f in (task.get("findings") or [])
        if f.get("status") == "OPEN" and str(f.get("severity") or "").lower() in {"material", "blocking", "blocker"}
    ]
    if blocking:
        return "unresolved blocking findings: " + ", ".join(str(f.get("id")) for f in blocking)
    if status != "COMPLETED":
        return "required independent review is not current"
    if not review.get("independent"):
        return "recorded review is not an independent review"
    return None


def _criterion_status(task: dict[str, Any], criterion: dict[str, Any], results: dict[str, Any], current_fp: str) -> str:
    evidence = list(criterion.get("evidence") or [])
    if any(e.get("kind") == "human_judgment" for e in evidence):
        return "JUDGED"
    kinds_ok = 0
    for item in evidence:
        kind = item.get("kind")
        if kind in {"check", "regression_test", "integration_test"}:
            rec = results.get(str(item.get("check_id") or ""))
            if rec and rec.get("classification") == "PASSED" and rec.get("source_fingerprint") == current_fp:
                kinds_ok += 1
        elif kind in {"investigation_result", "review_finding", "benchmark"}:
            kinds_ok += 1
    if criterion.get("relevance") == "mechanical_checks":
        required = True
        # Mechanical criteria are satisfied by current passing required checks, recorded separately.
        return "SATISFIED_BY_CHECKS" if required else "UNVERIFIED"
    if kinds_ok:
        return "EVIDENCED"
    return "UNVERIFIED"


def evaluate_task(root: str, task_id: str) -> dict[str, Any]:
    task = load_task(root, task_id)
    source = fingerprint_source_state(root)
    current_fp = str(source["fingerprint"])
    current_files = {e["path"]: e["sha256"] for e in source.get("files") or []}
    results = load_recorded_results(root, task_id)
    required = _required_completion_checks(root, task)
    missing: list[str] = []
    stale: list[str] = []
    failed: list[str] = []
    blocked: list[str] = []
    mutated: list[str] = []
    writes = bool(task.get("authorize_writes"))
    if required == ["__missing_config__"] and writes:
        missing.append("verification configuration")
    for check_id in required:
        rec = results.get(check_id)
        if rec is None:
            missing.append(check_id)
            continue
        klass = rec.get("classification")
        if klass == "STALE":
            stale.append(check_id)
        elif klass == "BLOCKED":
            blocked.append(check_id)
        elif klass == "MUTATED":
            mutated.append(check_id)
        elif klass != "PASSED":
            failed.append(check_id)
        elif rec.get("source_fingerprint") != current_fp:
            stale.append(check_id)

    changed = _changed_paths(task, current_files)
    writes_ok = True
    if not writes and current_fp != task.get("starting_fingerprint"):
        writes_ok = False
    violations = _scope_violations(task, changed)
    criteria = []
    unverified_required = []
    for criterion in task.get("acceptance_criteria") or []:
        status = _criterion_status(task, criterion, results, current_fp)
        if status == "SATISFIED_BY_CHECKS" and not (missing or stale or failed or blocked or mutated):
            status = "EVIDENCED"
        criterion = dict(criterion)
        criterion["evaluated_status"] = status
        criteria.append(criterion)
        if criterion.get("required", True) and status in {"UNVERIFIED"}:
            unverified_required.append(str(criterion.get("id")))

    review_reason = _review_blocks(task, current_fp)
    outcome = "READY"
    reasons: list[str] = []
    if task.get("status") in {"CANCELLED", "BUDGET_EXHAUSTED"}:
        outcome = str(task["status"])
        reasons.append("task is terminal")
    elif not writes_ok:
        outcome = "BLOCKED"
        reasons.append("investigation/review task changed source without write authorization")
    elif violations:
        outcome = "BLOCKED"
        reasons.append("unauthorized path changes: " + ", ".join(violations))
    elif review_reason:
        outcome = "INCOMPLETE"
        reasons.append(review_reason)
    elif blocked:
        outcome = "BLOCKED"
        reasons.append("required checks blocked: " + ", ".join(blocked))
    elif mutated:
        outcome = "INCOMPLETE"
        reasons.append("verification mutated source: " + ", ".join(mutated))
    elif missing or stale or failed:
        outcome = "INCOMPLETE"
        if missing:
            reasons.append("missing checks: " + ", ".join(missing))
        if stale:
            reasons.append("stale checks: " + ", ".join(stale))
        if failed:
            reasons.append("failed checks: " + ", ".join(failed))
    elif writes and not (task.get("acceptance_criteria") or []):
        outcome = "INCOMPLETE"
        reasons.append("implementation task has no recorded acceptance criteria")
    elif unverified_required:
        outcome = "NEEDS_JUDGMENT"
        reasons.append("acceptance criteria lack evidence or judgment: " + ", ".join(unverified_required))
    elif (not writes) and task.get("task_class") in {"investigation", "review", "research"} and not (
        task.get("acceptance_criteria") or []
    ):
        outcome = "NEEDS_JUDGMENT"
        reasons.append("investigation completed without recorded acceptance criteria")

    report = {
        "task_id": task_id,
        "status": task.get("status"),
        "outcome": outcome,
        "reasons": reasons,
        "required_checks": required,
        "missing": missing,
        "stale": stale,
        "failed": failed,
        "blocked": blocked,
        "mutated": mutated,
        "source_fingerprint": current_fp,
        "authorize_writes": writes,
        "acceptance_criteria": criteria,
        "changed_paths": changed,
        "scope_violations": violations,
        "review": task.get("review"),
    }

    def apply(rec: dict[str, Any]) -> None:
        rec["current_fingerprint"] = current_fp
        rec["recorded_results"] = {
            cid: {
                "classification": r.get("classification"),
                "source_fingerprint": r.get("source_fingerprint"),
            }
            for cid, r in results.items()
        }
        rec["acceptance_criteria"] = [
            {**orig, "evaluated_status": evaluated.get("evaluated_status")}
            for orig, evaluated in zip(rec.get("acceptance_criteria") or [], criteria)
        ] or rec.get("acceptance_criteria")
        review = rec.get("review") or {}
        if review.get("source_fingerprint") and review.get("source_fingerprint") != current_fp:
            review["status"] = "STALE"
            rec["review"] = review
        if rec.get("status") == "READY" and outcome != "READY":
            rec["status"] = "VERIFYING" if writes else "INVESTIGATING"
            rec["readiness"] = None
            rec["history"].append(
                {
                    "at": rec.get("updated_at"),
                    "status": rec["status"],
                    "note": "readiness invalidated: " + "; ".join(reasons),
                }
            )
            rec["next_action"] = "Revalidate stale readiness before acceptance."

    try:
        mutate_task(root, task_id, apply, allow_terminal=True)
    except TaskError:
        pass
    report["status"] = load_task(root, task_id).get("status")
    return report


def mark_ready(root: str, task_id: str) -> dict[str, Any]:
    report = evaluate_task(root, task_id)
    if report["outcome"] != "READY":
        raise TaskError("cannot mark READY: " + "; ".join(report.get("reasons") or [report["outcome"]]))

    def apply(task: dict[str, Any]) -> None:
        task["status"] = "READY"
        task["readiness"] = {
            "source_fingerprint": report["source_fingerprint"],
            "outcome": "READY",
            "required_checks": report["required_checks"],
        }
        task["next_action"] = "Await authorized acceptance of the current evidence."
        task["history"].append({"at": task.get("updated_at"), "status": "READY", "note": "prerequisites satisfied"})

    mutate_task(root, task_id, apply)
    return evaluate_task(root, task_id)


def accept_task(root: str, task_id: str, *, authority: str = "cli") -> dict[str, Any]:
    report = evaluate_task(root, task_id)
    task = load_task(root, task_id)
    if task.get("status") != "READY":
        raise TaskError("acceptance requires a fresh READY evaluation")
    readiness = task.get("readiness") or {}
    if readiness.get("source_fingerprint") != report.get("source_fingerprint"):
        raise TaskError("acceptance rejected: readiness is stale")
    if report["outcome"] != "READY":
        raise TaskError("acceptance rejected: " + "; ".join(report.get("reasons") or []))

    def apply(rec: dict[str, Any]) -> None:
        record = {
            "authority": authority,
            "source_fingerprint": report["source_fingerprint"],
            "required_checks": report["required_checks"],
            "acceptance_criteria": report["acceptance_criteria"],
        }
        rec["status"] = "ACCEPTED"
        rec["acceptance"] = record
        history = list(rec.get("acceptance_history") or [])
        history.append(record)
        rec["acceptance_history"] = history
        rec["next_action"] = "Accepted."
        rec["history"].append({"at": rec.get("updated_at"), "status": "ACCEPTED", "note": f"accepted by {authority}"})
        from .bindings import release_task

        release_task(root, task_id)

    return mutate_task(root, task_id, apply)


def maybe_mark_ready(root: str, task_id: str) -> dict[str, Any]:
    report = evaluate_task(root, task_id)
    task = load_task(root, task_id)
    if report["outcome"] == "READY" and task["status"] not in READY_STATUSES | TERMINAL:
        try:
            return mark_ready(root, task_id)
        except TaskError:
            return evaluate_task(root, task_id)
    return report


def _normalize_diag(text: str) -> str:
    text = TIMESTAMP_RE.sub("<ts>", text or "")
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text[:400]


def failure_signature(result: dict[str, Any], source_fp: str) -> str:
    parts = [str(result.get("classification") or "FAILED"), source_fp]
    for rec in result.get("results") or []:
        parts.append(
            "|".join(
                [
                    str(rec.get("check_id") or ""),
                    str(rec.get("classification") or ""),
                    _normalize_diag(str(rec.get("diagnostic") or rec.get("stderr") or "")),
                ]
            )
        )
    return ";".join(parts)


def continuation_decision(root: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return stop-hook JSON. Never runs expensive verification itself."""
    status = str(payload.get("status") or "")
    if status in {"aborted"}:
        return {}
    if status == "error":
        return {
            "followup_message": "Harness stop-hook: the agent loop reported an error. Inspect the failure before continuing."
        }
    loop_count = int(payload.get("loop_count") or 0)
    conversation_id = payload.get("conversation_id")
    conv = str(conversation_id) if conversation_id else None
    task_id = get_active_task_id(root, conv)
    if not task_id:
        if conv:
            return {}
        return {}
    try:
        task = load_task(root, task_id)
    except Exception as e:
        return {"followup_message": f"Harness stop-hook: active task could not be loaded ({e})."}
    if task.get("status") in TERMINAL | {"BLOCKED"}:
        reason = (task.get("blocker") or {}).get("reason") or task.get("status")
        return {
            "followup_message": f"Stop: task {task_id} is {task.get('status')} ({reason}). {task.get('next_action') or ''}".strip()
        }
    budget = task.get("execution_budget") or DEFAULT_BUDGET
    max_cont = int(budget.get("max_continuations", 5))
    durable = int(task.get("continuation_count") or 0)
    if durable >= max_cont or loop_count >= max_cont:
        def exhaust(rec: dict[str, Any]) -> None:
            rec["status"] = "BUDGET_EXHAUSTED"
            rec["blocker"] = {"reason": "continuation budget exhausted", "continuation_count": durable}
            rec["next_action"] = "Stop: continuation budget exhausted."

        try:
            mutate_task(root, task_id, exhaust)
        except TaskError:
            pass
        return {
            "followup_message": (
                f"Stop: continuation budget exhausted for task {task_id} "
                f"(durable={durable}, loop_count={loop_count})."
            )
        }
    report = evaluate_task(root, task_id)
    if report["outcome"] == "READY":
        try:
            maybe_mark_ready(root, task_id)
        except TaskError:
            pass
        return {}
    if report["outcome"] == "NEEDS_JUDGMENT":
        return {
            "followup_message": (
                f"Task {task_id} needs judgment: " + "; ".join(report.get("reasons") or [])
            )
        }
    if report["outcome"] == "BLOCKED":
        return {
            "followup_message": (
                f"Stop: task {task_id} is blocked ({'; '.join(report.get('reasons') or [])}). "
                "Do not treat this as an application repair until the cause is established."
            )
        }

    def bump(rec: dict[str, Any]) -> None:
        rec["continuation_count"] = int(rec.get("continuation_count") or 0) + 1

    mutate_task(root, task_id, bump)
    reasons = report.get("reasons") or ["required evidence is missing"]
    missing = report.get("missing") or []
    stale = report.get("stale") or []
    if missing:
        action = "Run the missing checks: " + ", ".join(missing) + f" (`cursor-hub verify --task {task_id} --check {missing[0]}`)."
    elif stale:
        action = "Refresh stale verification results for: " + ", ".join(stale) + "."
    elif any("review" in r for r in reasons):
        action = "Invoke the required independent reviewer and record the review."
    elif any("finding" in r for r in reasons):
        action = "Resolve blocking findings before readiness."
    else:
        action = "; ".join(reasons)
    follow = (
        f"Harness continuation for task {task_id}: {action} "
        "Do not expand scope. Do not claim completion without current verification evidence."
    )
    return {"followup_message": follow}


def run_task_verification(
    root: str,
    task_id: str,
    level: str = "completion",
    check_ids: list[str] | None = None,
) -> dict[str, Any]:
    task = load_task(root, task_id)
    current_fp = str(fingerprint_source_state(root)["fingerprint"])
    maybe_count_repair_after_source_change(root, task_id, current_fp)
    record_verification_invocation(root, task_id)
    task = load_task(root, task_id)
    if task.get("status") == "BUDGET_EXHAUSTED":
        return {"ok": False, "classification": "BLOCKED", "reason": "verification budget exhausted", "results": []}
    result = run_verification(
        root,
        task_id=task_id,
        level=level,
        task_class=str(task.get("task_class") or "") or None,
        check_ids=check_ids,
    )
    source_fp = str(result.get("source_fingerprint") or current_fp)
    if not result.get("ok"):
        blocked_only = result.get("classification") == "BLOCKED" and not any(
            r.get("classification") not in {"BLOCKED", "PASSED"} for r in result.get("results") or []
        )
        if blocked_only:
            def block(rec: dict[str, Any]) -> None:
                rec["status"] = "BLOCKED"
                rec["blocker"] = {"reason": result.get("reason") or "required check blocked", "classification": "BLOCKED"}
                rec["next_action"] = "Resolve the environment or configuration blocker."

            try:
                mutate_task(root, task_id, block)
            except TaskError:
                pass
        else:
            record_failure_signature(root, task_id, failure_signature(result, source_fp), source_fp)
    else:
        maybe_mark_ready(root, task_id)
    return result
