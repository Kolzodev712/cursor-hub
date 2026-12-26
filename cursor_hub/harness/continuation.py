"""Completion evaluation, guarded readiness, and bounded stop-hook continuation."""
from __future__ import annotations

import os
import re
from typing import Any

from .config import ConfigError, load_verification_config, required_checks_for, review_requirement
from .fingerprint import fingerprint_source_state
from .io import atomic_write_json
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
    _check_duration,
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
    blocking = [
        f
        for f in (task.get("findings") or [])
        if f.get("status") == "OPEN" and str(f.get("severity") or "").lower() in {"material", "blocking", "blocker"}
    ]
    if blocking:
        return "unresolved blocking findings: " + ", ".join(str(f.get("id")) for f in blocking)
    if not required:
        return None
    if status in {"PENDING", "IN_PROGRESS", "NOT_REQUIRED", None, ""}:
        return "required independent review was never completed"
    if status == "STALE":
        return "review is stale relative to current source"
    if status == "CHANGES_REQUIRED":
        return "independent review requires changes"
    if status != "COMPLETED":
        return "required independent review is not current"
    if not review.get("independent"):
        return "recorded review is not an independent review"
    if review.get("provenance_level") == "self_reported_review":
        return "self-reported review cannot satisfy a required independent review"
    return None


def _investigation_artifact_allowed(rel: str, task_id: str) -> bool:
    if not rel or rel.startswith("../") or rel == "..":
        return False
    blocked = {
        ".cursor/harness/verification.json",
        ".cursor/harness/.gitignore",
        ".cursor/harness/bindings.json",
        ".cursor/harness/active.json",
        ".cursor/harness/profile.json",
        ".cursor/harness/last_stop.json",
        ".cursor/harness/last_prompt.json",
        ".cursor/design-log/README.md",
    }
    if rel in blocked or rel.startswith(".cursor/harness/prompts/") or rel.startswith(".cursor/harness/runs/"):
        return False
    if rel.startswith(".cursor/harness/tasks/") and task_id and f"/{task_id}" in rel:
        return True
    if rel.startswith(".cursor/harness/") and rel.endswith((".md", ".txt", ".json")):
        return True
    name = rel.rsplit("/", 1)[-1]
    return rel.startswith(".cursor/design-log/") and bool(re.match(r"^\d{3}-.+\.md$", name))


def _artifact_path(root: str, rel: str) -> str | None:
    if not rel or os.path.isabs(rel) or ".." in rel.replace("\\", "/").split("/"):
        return None
    path = os.path.abspath(os.path.join(root, rel))
    try:
        if os.path.commonpath([os.path.abspath(root), path]) != os.path.abspath(root):
            return None
    except ValueError:
        return None
    return path if os.path.isfile(path) else None


def _evidence_valid(
    root: str,
    task: dict[str, Any],
    item: dict[str, Any],
    results: dict[str, Any],
    current_fp: str,
) -> bool:
    kind = item.get("kind")
    if kind in {"check", "regression_test", "integration_test"}:
        rec = results.get(str(item.get("check_id") or ""))
        return bool(
            rec
            and rec.get("task_id") == task.get("task_id")
            and rec.get("classification") == "PASSED"
            and rec.get("source_fingerprint") == current_fp
        )
    if kind == "investigation_result":
        rel = str(item.get("artifact") or item.get("path") or "").replace("\\", "/")
        if not _investigation_artifact_allowed(rel, str(task.get("task_id") or "")):
            return False
        artifact = _artifact_path(root, rel)
        return bool(artifact)
    if kind == "review_finding":
        finding_id = str(item.get("finding_id") or item.get("id") or "")
        return any(str(f.get("id")) == finding_id for f in (task.get("findings") or []))
    if kind == "benchmark":
        artifact = _artifact_path(root, str(item.get("artifact") or item.get("path") or ""))
        if not artifact:
            return False
        try:
            import json

            with open(artifact, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return False
        if not isinstance(data, dict):
            return False
        required = ("baseline", "current", "workload", "source_fingerprint")
        if any(k not in data or data.get(k) in {None, ""} for k in required):
            return False
        return data.get("source_fingerprint") == current_fp
    if kind in {"human_judgment", "model_assessment", "reviewer_judgment"}:
        if not str(item.get("note") or "").strip():
            return False
        return item.get("source_fingerprint") == current_fp
    return False


def _criterion_status(
    root: str,
    task: dict[str, Any],
    criterion: dict[str, Any],
    results: dict[str, Any],
    current_fp: str,
) -> str:
    evidence = list(criterion.get("evidence") or [])
    judged = False
    kinds_ok = 0
    for item in evidence:
        if not _evidence_valid(root, task, item, results, current_fp):
            continue
        if item.get("kind") in {"human_judgment", "model_assessment", "reviewer_judgment"}:
            judged = True
        else:
            kinds_ok += 1
    if criterion.get("relevance") == "mechanical_checks":
        return "SATISFIED_BY_CHECKS"
    if judged:
        return "JUDGED"
    if kinds_ok:
        return "EVIDENCED"
    return "UNVERIFIED"


def evaluate_task(root: str, task_id: str, *, persist: bool = True) -> dict[str, Any]:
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
        status = _criterion_status(root, task, criterion, results, current_fp)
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

    if persist:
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
    expected_fp = report["source_fingerprint"]

    def apply(task: dict[str, Any]) -> None:
        fresh = evaluate_task(root, task_id, persist=False)
        if fresh["outcome"] != "READY" or fresh.get("source_fingerprint") != expected_fp:
            raise TaskError("cannot mark READY: evaluation changed before the transition")
        task["status"] = "READY"
        task["readiness"] = {
            "source_fingerprint": fresh["source_fingerprint"],
            "outcome": "READY",
            "required_checks": fresh["required_checks"],
        }
        task["next_action"] = "Await authorized acceptance of the current evidence."
        task["history"].append({"at": task.get("updated_at"), "status": "READY", "note": "prerequisites satisfied"})

    mutate_task(root, task_id, apply)
    return evaluate_task(root, task_id)


def accept_task(root: str, task_id: str, *, authority: str = "cli", human: bool = False) -> dict[str, Any]:
    if str(authority).lower() in {"implementer", "agent", "model", "self"}:
        raise TaskError("implementer judgment cannot be recorded as human acceptance")
    report = evaluate_task(root, task_id)
    task = load_task(root, task_id)
    if task.get("status") != "READY":
        raise TaskError("acceptance requires a fresh READY evaluation")
    readiness = task.get("readiness") or {}
    if readiness.get("source_fingerprint") != report.get("source_fingerprint"):
        raise TaskError("acceptance rejected: readiness is stale")
    if report["outcome"] != "READY":
        raise TaskError("acceptance rejected: " + "; ".join(report.get("reasons") or []))
    level = "explicit_human_acceptance" if human or authority == "human" else "recorded_cli_acceptance"
    expected_fp = report["source_fingerprint"]

    def apply(rec: dict[str, Any]) -> None:
        fresh = evaluate_task(root, task_id, persist=False)
        if rec.get("status") != "READY" or fresh["outcome"] != "READY" or fresh.get("source_fingerprint") != expected_fp:
            raise TaskError("acceptance rejected: evaluation changed before the transition")
        record = {
            "authority": authority,
            "authority_level": level,
            "source_fingerprint": fresh["source_fingerprint"],
            "required_checks": fresh["required_checks"],
            "acceptance_criteria": fresh["acceptance_criteria"],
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


def _stop(root: str, task_id: str | None, reason: str, next_action: str = "") -> dict[str, Any]:
    payload = {
        "action": "STOP",
        "task_id": task_id,
        "reason": reason,
        "next_action": next_action,
    }
    try:
        os.makedirs(os.path.join(root, ".cursor", "harness"), exist_ok=True)
        atomic_write_json(os.path.join(root, ".cursor", "harness", "last_stop.json"), payload)
    except OSError:
        pass
    return {}


def continuation_decision(root: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return stop-hook JSON. CONTINUE uses followup_message; STOP returns {}."""
    status = str(payload.get("status") or "")
    if status in {"aborted"}:
        return {}
    if status == "error":
        return _stop(root, None, "agent loop error", "Inspect the failure before continuing.")
    loop_count = int(payload.get("loop_count") or 0)
    conversation_id = payload.get("conversation_id")
    conv = str(conversation_id) if conversation_id else None
    task_id = get_active_task_id(root, conv)
    if not task_id:
        return {}
    try:
        task = load_task(root, task_id)
    except Exception as e:
        return _stop(root, task_id, f"active task could not be loaded ({e})")
    if task.get("status") in TERMINAL | {"BLOCKED", "READY", "ACCEPTED", "NEEDS_JUDGMENT"}:
        reason = (task.get("blocker") or {}).get("reason") or task.get("status")
        return _stop(root, task_id, str(reason), str(task.get("next_action") or ""))
    budget = task.get("execution_budget") or DEFAULT_BUDGET
    max_cont = int(budget.get("max_continuations", 5))
    durable = int(task.get("continuation_count") or 0)
    if durable >= max_cont or loop_count >= max_cont:
        def exhaust(rec: dict[str, Any]) -> None:
            rec["status"] = "BUDGET_EXHAUSTED"
            rec["blocker"] = {"reason": "continuation budget exhausted", "continuation_count": durable}
            rec["next_action"] = "Stop: continuation budget exhausted."
            from .bindings import release_task

            release_task(root, task_id)

        try:
            mutate_task(root, task_id, exhaust)
        except TaskError:
            pass
        return _stop(root, task_id, "continuation budget exhausted")
    probe = dict(task)
    _check_duration(probe)
    if probe.get("status") == "BUDGET_EXHAUSTED":
        def exhaust_duration(rec: dict[str, Any]) -> None:
            rec["status"] = "BUDGET_EXHAUSTED"
            rec["blocker"] = probe.get("blocker")
            rec["next_action"] = probe.get("next_action")

        try:
            mutate_task(root, task_id, exhaust_duration)
        except TaskError:
            pass
        return _stop(root, task_id, "task duration budget exhausted")
    report = evaluate_task(root, task_id)
    if report["outcome"] in {"READY", "ACCEPTED"}:
        try:
            maybe_mark_ready(root, task_id)
        except TaskError:
            pass
        return _stop(root, task_id, str(report["outcome"]), "Await authorized acceptance.")
    if report["outcome"] == "NEEDS_JUDGMENT":
        def need(rec: dict[str, Any]) -> None:
            rec["status"] = "NEEDS_JUDGMENT"
            rec["next_action"] = "Record judgment or evidence for: " + "; ".join(report.get("reasons") or [])

        try:
            mutate_task(root, task_id, need)
        except TaskError:
            pass
        return _stop(root, task_id, "NEEDS_JUDGMENT", "; ".join(report.get("reasons") or []))
    if report["outcome"] in {"BLOCKED", "CANCELLED", "BUDGET_EXHAUSTED"}:
        return _stop(root, task_id, str(report["outcome"]), "; ".join(report.get("reasons") or []))

    def bump(rec: dict[str, Any]) -> None:
        current = int(rec.get("continuation_count") or 0)
        if current >= max_cont:
            rec["status"] = "BUDGET_EXHAUSTED"
            rec["blocker"] = {"reason": "continuation budget exhausted", "continuation_count": current}
            rec["next_action"] = "Stop: continuation budget exhausted."
            return
        rec["continuation_count"] = current + 1

    updated = mutate_task(root, task_id, bump)
    if updated.get("status") == "BUDGET_EXHAUSTED":
        return _stop(root, task_id, "continuation budget exhausted")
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
    from .task import begin_verification

    task = load_task(root, task_id)
    current_fp = str(fingerprint_source_state(root)["fingerprint"])
    maybe_count_repair_after_source_change(root, task_id, current_fp)
    begin_verification(root, task_id)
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
