"""Durable task lifecycle, authorization, and transactional state updates."""
from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from .bindings import (
    bind_task,
    lock_path,
    release_task,
    resolve_task_id,
    worktree_id,
    write_tasks_in_worktree,
)
from .config import (
    ConfigError,
    INVESTIGATION_CLASSES,
    load_verification_config,
    review_requirement,
)
from .fingerprint import fingerprint_source_state
from .io import cas_write_json, exclusive_lock, read_json

TASK_CLASSES = (
    "mechanical",
    "bug",
    "feature",
    "refactor",
    "performance",
    "concurrency",
    "investigation",
    "review",
    "research",
)
STATUSES = (
    "CREATED",
    "INVESTIGATING",
    "PLANNING",
    "IMPLEMENTING",
    "VERIFYING",
    "REPAIRING",
    "REVIEWING",
    "READY",
    "ACCEPTED",
    "BLOCKED",
    "CANCELLED",
    "BUDGET_EXHAUSTED",
    "NEEDS_JUDGMENT",
)
TERMINAL = frozenset({"ACCEPTED", "CANCELLED", "BUDGET_EXHAUSTED"})
GUARDED_STATUSES = frozenset({"READY", "ACCEPTED"})
TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"INVESTIGATING", "CANCELLED"}),
    "INVESTIGATING": frozenset({"PLANNING", "IMPLEMENTING", "BLOCKED", "READY", "NEEDS_JUDGMENT", "CANCELLED"}),
    "PLANNING": frozenset({"IMPLEMENTING", "BLOCKED", "CANCELLED"}),
    "IMPLEMENTING": frozenset({"VERIFYING", "BLOCKED", "CANCELLED"}),
    "VERIFYING": frozenset({"REPAIRING", "REVIEWING", "READY", "BLOCKED", "BUDGET_EXHAUSTED", "CANCELLED", "NEEDS_JUDGMENT"}),
    "REPAIRING": frozenset({"VERIFYING", "BLOCKED", "BUDGET_EXHAUSTED", "CANCELLED"}),
    "REVIEWING": frozenset({"REPAIRING", "READY", "BLOCKED", "CANCELLED", "NEEDS_JUDGMENT"}),
    "READY": frozenset({"ACCEPTED", "IMPLEMENTING", "VERIFYING", "CANCELLED"}),
    "BLOCKED": frozenset({"INVESTIGATING", "IMPLEMENTING", "VERIFYING", "CANCELLED"}),
    "NEEDS_JUDGMENT": frozenset({"INVESTIGATING", "IMPLEMENTING", "VERIFYING", "READY", "CANCELLED"}),
    "ACCEPTED": frozenset(),
    "CANCELLED": frozenset(),
    "BUDGET_EXHAUSTED": frozenset(),
}
DEFAULT_BUDGET = {
    "max_repair_attempts": 3,
    "max_identical_failures": 2,
    "max_review_cycles": 2,
    "max_continuations": 5,
    "max_verifications": 20,
    "max_duration_seconds": 3600,
}
TASK_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


class TaskError(ValueError):
    pass


class StaleWriterError(TaskError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def harness_dir(root: str) -> str:
    return os.path.join(os.path.abspath(root), ".cursor", "harness")


def tasks_dir(root: str) -> str:
    return os.path.join(harness_dir(root), "tasks")


def task_path(root: str, task_id: str) -> str:
    if not TASK_ID_RE.match(task_id):
        raise TaskError(f"invalid task id: {task_id}")
    return os.path.join(tasks_dir(root), f"{task_id}.json")


def active_path(root: str) -> str:
    return os.path.join(harness_dir(root), "active.json")


def new_task_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]


def load_task(root: str, task_id: str) -> dict[str, Any]:
    path = task_path(root, task_id)
    if not os.path.isfile(path):
        raise TaskError(f"unknown task id: {task_id}")
    data = read_json(path)
    if not isinstance(data, dict):
        raise TaskError("task record is not an object")
    return data


def save_task(root: str, task: dict[str, Any]) -> None:
    """Persist a task. Prefer mutate_task for read-modify-write sequences."""
    task["record_version"] = int(task.get("record_version") or 0)
    cas_write_json(task_path(root, str(task["task_id"])), task, expected_version=None)


def mutate_task(
    root: str,
    task_id: str,
    mutator: Callable[[dict[str, Any]], None],
    *,
    allow_terminal: bool = False,
) -> dict[str, Any]:
    with exclusive_lock(lock_path(root)):
        task = load_task(root, task_id)
        expected = int(task.get("record_version") or 0)
        if task.get("status") in TERMINAL and not allow_terminal:
            raise TaskError(f"terminal task {task_id} cannot be mutated")
        mutator(task)
        task["updated_at"] = _now()
        task["record_version"] = expected + 1
        try:
            cas_write_json(task_path(root, task_id), task, expected_version=expected)
        except ValueError as e:
            raise StaleWriterError(str(e)) from e
        return task


def list_tasks(root: str) -> list[dict[str, Any]]:
    directory = tasks_dir(root)
    if not os.path.isdir(directory):
        return []
    out: list[dict[str, Any]] = []
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".json"):
            continue
        try:
            data = read_json(os.path.join(directory, name))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("task_id"):
            out.append(data)
    return out


def set_active(root: str, task_id: str | None, conversation_id: str | None = None) -> None:
    if task_id is None:
        return
    task = load_task(root, task_id)
    bind_task(
        root,
        task_id=task_id,
        conversation_id=conversation_id,
        writes=bool((task.get("authorization") or {}).get("source_writes", task.get("authorize_writes"))),
    )


def get_active_task_id(root: str, conversation_id: str | None = None) -> str | None:
    return resolve_task_id(root, conversation_id)


def _normalize_criteria(acceptance: list[Any] | None, objective: str, task_class: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for i, item in enumerate(acceptance or [], start=1):
        if isinstance(item, dict):
            rec = dict(item)
            rec.setdefault("id", f"AC-{i:03d}")
            rec.setdefault("requirement", str(rec.get("requirement") or rec.get("text") or ""))
            rec.setdefault("required", True)
            rec.setdefault("status", "UNVERIFIED")
            rec.setdefault("evidence", [])
            rec.setdefault("relevance", "requires_judgment")
            records.append(rec)
        else:
            records.append(
                {
                    "id": f"AC-{i:03d}",
                    "requirement": str(item),
                    "required": True,
                    "status": "UNVERIFIED",
                    "evidence": [],
                    "relevance": "requires_judgment",
                }
            )
    if not records and task_class == "mechanical":
        records.append(
            {
                "id": "AC-001",
                "requirement": objective.strip(),
                "required": True,
                "status": "UNVERIFIED",
                "evidence": [],
                "relevance": "mechanical_checks",
                "note": "Lightweight mechanical path: completion checks plus this recorded objective.",
            }
        )
    return records


def start_task(
    root: str,
    *,
    objective: str,
    task_class: str,
    acceptance: list[Any] | None = None,
    scope: Any = None,
    conversation_id: str | None = None,
    authorize_writes: bool | None = None,
    intent: str | None = None,
    authorization: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if task_class not in TASK_CLASSES:
        raise TaskError(f"unknown task class: {task_class}")
    if not objective.strip():
        raise TaskError("objective is required")
    resolved_intent = intent or (
        "investigate" if (authorize_writes is False or task_class in INVESTIGATION_CLASSES) else "implement"
    )
    if resolved_intent not in {"investigate", "implement", "review"}:
        raise TaskError(f"unknown intent: {resolved_intent}")
    writes = authorize_writes
    if writes is None:
        writes = resolved_intent == "implement"
    if resolved_intent != "implement":
        writes = False if authorize_writes is not True else writes
    auth = {
        "source_writes": bool(writes),
        "dependency_changes": False,
        "external_writes": False,
    }
    if authorization:
        auth.update({k: bool(v) for k, v in authorization.items() if k in auth})
        writes = bool(auth["source_writes"])
    source = fingerprint_source_state(root)
    budget = dict(DEFAULT_BUDGET)
    review_needed = "optional"
    try:
        cfg = load_verification_config(root)
        repair = cfg.get("repair") or {}
        budget["max_repair_attempts"] = int(repair.get("max_attempts", budget["max_repair_attempts"]))
        budget["max_identical_failures"] = int(
            repair.get("max_identical_failures", budget["max_identical_failures"])
        )
        budget["max_review_cycles"] = int(repair.get("max_review_cycles", budget["max_review_cycles"]))
        budget["max_verifications"] = int(repair.get("max_verifications", budget["max_verifications"]))
        budget["max_continuations"] = int(repair.get("max_continuations", budget["max_continuations"]))
        budget["max_duration_seconds"] = int(repair.get("max_duration_seconds", budget["max_duration_seconds"]))
        review_needed = review_requirement(cfg, task_class)
    except ConfigError:
        review_needed = review_requirement(None, task_class)
    if review_needed == "required":
        review_status = "PENDING"
    elif review_needed == "optional":
        review_status = "NOT_REQUIRED"
    else:
        review_status = "PENDING" if task_class in {"refactor", "performance", "concurrency"} else "NOT_REQUIRED"
    structured_scope = scope if isinstance(scope, dict) else {
        "summary": scope or objective.strip(),
        "allowed_paths": [],
        "protected_paths": [],
    }
    task = {
        "record_version": 1,
        "task_id": new_task_id(),
        "objective": objective.strip(),
        "intent": resolved_intent,
        "acceptance_criteria": _normalize_criteria(acceptance, objective, task_class),
        "task_class": task_class,
        "authorized_scope": structured_scope,
        "authorization": auth,
        "authorization_coverage": {
            "source_writes": "enforced by the write gate for matched write tools",
            "allowed_paths": "enforced when the list is non-empty",
            "protected_paths": "enforced when the list is non-empty",
            "dependency_changes": "advisory; not enforced",
            "external_writes": "advisory; not enforced",
        },
        "authorize_writes": bool(writes),
        "relevant_components": [],
        "starting_fingerprint": source["fingerprint"],
        "starting_files": {e["path"]: e["sha256"] for e in source.get("files") or []},
        "current_fingerprint": source["fingerprint"],
        "required_verification_level": "completion",
        "recorded_results": {},
        "outstanding_findings": [],
        "findings": [],
        "review": {
            "status": review_status,
            "required": review_status != "NOT_REQUIRED",
            "source_fingerprint": None,
            "reviewer": None,
            "provenance": None,
            "outcome": None,
            "findings": [],
            "blocking_findings": [],
            "independent": False,
        },
        "repair_attempt_count": 0,
        "verification_count": 0,
        "identical_failure_count": 0,
        "last_failure_signature": None,
        "last_failed_fingerprint": None,
        "review_cycle_count": 0,
        "continuation_count": 0,
        "execution_budget": budget,
        "status": "CREATED",
        "blocker": None,
        "readiness": None,
        "acceptance": None,
        "acceptance_history": [],
        "next_action": "Investigate the repository and establish acceptance criteria.",
        "conversation_id": conversation_id,
        "worktree": worktree_id(root),
        "created_at": _now(),
        "updated_at": _now(),
        "history": [{"at": _now(), "status": "CREATED", "note": "task created"}],
    }
    with exclusive_lock(lock_path(root)):
        if writes:
            live = []
            for other_id in write_tasks_in_worktree(root):
                try:
                    other = load_task(root, other_id)
                except TaskError:
                    continue
                if other.get("status") not in TERMINAL:
                    live.append(other_id)
            if live:
                raise TaskError(
                    "a write-authorized task is already active in this worktree: "
                    + ", ".join(live)
                    + ". Resume or cancel it before starting another implementation task."
                )
        cas_write_json(task_path(root, task["task_id"]), task, expected_version=None)
        bind_task(root, task_id=task["task_id"], conversation_id=conversation_id, writes=bool(writes))
    return task


def _append_history(task: dict[str, Any], status: str, note: str) -> None:
    task["history"].append({"at": _now(), "status": status, "note": note})


def transition(root: str, task_id: str, new_status: str, note: str = "") -> dict[str, Any]:
    if new_status not in STATUSES:
        raise TaskError(f"unknown status: {new_status}")
    if new_status in GUARDED_STATUSES:
        raise TaskError(
            f"{new_status} cannot be requested through generic transition; "
            "use mark-ready or accept after evidence evaluation"
        )

    def apply(task: dict[str, Any]) -> None:
        current = str(task["status"])
        allowed = TRANSITIONS.get(current, frozenset())
        if new_status not in allowed:
            raise TaskError(f"illegal transition {current} -> {new_status}")
        task["status"] = new_status
        _append_history(task, new_status, note)
        if new_status in TERMINAL:
            release_task(root, task_id)

    return mutate_task(root, task_id, apply)


def begin_verification(root: str, task_id: str) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        current = str(task["status"])
        if current == "CREATED":
            task["status"] = "INVESTIGATING"
            _append_history(task, "INVESTIGATING", "begin-verification")
            current = "INVESTIGATING"
        if task.get("authorize_writes") and current in {"INVESTIGATING", "PLANNING", "BLOCKED"}:
            task["status"] = "IMPLEMENTING"
            _append_history(task, "IMPLEMENTING", "begin-verification")
            current = "IMPLEMENTING"
        if task.get("authorize_writes") and current in {"IMPLEMENTING", "REPAIRING", "READY", "NEEDS_JUDGMENT"}:
            task["status"] = "VERIFYING"
            _append_history(task, "VERIFYING", "verification started")
        elif not task.get("authorize_writes") and current == "INVESTIGATING":
            _append_history(task, "INVESTIGATING", "verification started")
        task["next_action"] = "Run required verification checks and record evidence."

    return mutate_task(root, task_id, apply)


def record_verification_invocation(root: str, task_id: str) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        budget = task.get("execution_budget") or DEFAULT_BUDGET
        task["verification_count"] = int(task.get("verification_count") or 0) + 1
        if task["verification_count"] > int(budget.get("max_verifications", 20)):
            task["status"] = "BUDGET_EXHAUSTED"
            task["blocker"] = {"reason": "verification budget exhausted"}
            task["next_action"] = "Stop: verification budget exhausted."
            release_task(root, task_id)
        _check_duration(task)

    return mutate_task(root, task_id, apply, allow_terminal=False)


def record_repair(root: str, task_id: str, failure_signature: str) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        budget = task.get("execution_budget") or DEFAULT_BUDGET
        task["repair_attempt_count"] = int(task.get("repair_attempt_count") or 0) + 1
        if task.get("last_failure_signature") == failure_signature:
            task["identical_failure_count"] = int(task.get("identical_failure_count") or 0) + 1
        else:
            task["identical_failure_count"] = 1
            task["last_failure_signature"] = failure_signature
        if task["repair_attempt_count"] > int(budget.get("max_repair_attempts", 3)) or task[
            "identical_failure_count"
        ] > int(budget.get("max_identical_failures", 2)):
            task["status"] = "BUDGET_EXHAUSTED"
            task["blocker"] = {
                "reason": "repair budget exhausted",
                "repair_attempt_count": task["repair_attempt_count"],
                "identical_failure_count": task["identical_failure_count"],
                "last_failure_signature": failure_signature,
            }
            task["next_action"] = "Stop and report the blocker; do not weaken verification."
            release_task(root, task_id)
        else:
            task["status"] = "REPAIRING"
            task["next_action"] = "Repair the classified failure, then re-run verification."
        _append_history(task, task["status"], failure_signature)

    return mutate_task(root, task_id, apply)


def record_failure_signature(root: str, task_id: str, signature: str, source_fp: str) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        if task.get("last_failure_signature") == signature:
            task["identical_failure_count"] = int(task.get("identical_failure_count") or 0) + 1
        else:
            task["identical_failure_count"] = 1
        task["last_failure_signature"] = signature
        task["last_failed_fingerprint"] = source_fp
        budget = task.get("execution_budget") or DEFAULT_BUDGET
        if task["identical_failure_count"] > int(budget.get("max_identical_failures", 2)):
            task["status"] = "BUDGET_EXHAUSTED"
            task["blocker"] = {"reason": "repeated identical failure", "signature": signature}
            task["next_action"] = "Stop: repeated failure without new evidence."
            release_task(root, task_id)
        elif task.get("status") not in TERMINAL | {"BLOCKED"}:
            if task.get("authorize_writes") and task.get("status") in {
                "IMPLEMENTING",
                "VERIFYING",
                "REPAIRING",
                "INVESTIGATING",
                "CREATED",
            }:
                if task["status"] in {"CREATED", "INVESTIGATING"}:
                    task["status"] = "VERIFYING" if not task.get("authorize_writes") else "IMPLEMENTING"
                if task.get("authorize_writes") and task["status"] == "IMPLEMENTING":
                    task["status"] = "VERIFYING"
        task["next_action"] = "Diagnose the recorded failure; repair only after classification."

    return mutate_task(root, task_id, apply)


def maybe_count_repair_after_source_change(root: str, task_id: str, current_fp: str) -> dict[str, Any]:
    task = load_task(root, task_id)
    last_failed = task.get("last_failed_fingerprint")
    if last_failed and last_failed != current_fp and task.get("authorize_writes"):
        if task.get("last_counted_repair_fingerprint") == current_fp:
            return task
        updated = record_repair(root, task_id, str(task.get("last_failure_signature") or "source-changed-after-failure"))

        def mark(rec: dict[str, Any]) -> None:
            rec["last_counted_repair_fingerprint"] = current_fp

        try:
            return mutate_task(root, task_id, mark, allow_terminal=True)
        except TaskError:
            return updated
    return task


REVIEW_PROVENANCE = {
    "self_reported": "self_reported_review",
    "manual": "recorded_manual_review",
    "recorded_manual": "recorded_manual_review",
    "runtime_observed": "runtime_observed_independent_review",
}


def record_review(
    root: str,
    task_id: str,
    *,
    reviewer: str,
    outcome: str,
    findings: list[dict[str, Any]] | None = None,
    provenance: str = "manual",
    independent: bool = True,
) -> dict[str, Any]:
    if not independent or provenance in {"self_reported", "implementer"}:
        raise TaskError("implementer self-review cannot be recorded as an independent review")
    source = fingerprint_source_state(root)
    level = REVIEW_PROVENANCE.get(provenance, "recorded_manual_review")

    def apply(task: dict[str, Any]) -> None:
        budget = task.get("execution_budget") or DEFAULT_BUDGET
        task["review_cycle_count"] = int(task.get("review_cycle_count") or 0) + 1
        if task["review_cycle_count"] > int(budget.get("max_review_cycles", 2)):
            task["status"] = "BUDGET_EXHAUSTED"
            task["blocker"] = {"reason": "review cycle budget exhausted"}
            task["next_action"] = "Stop: review budget exhausted."
            release_task(root, task_id)
            return
        blocking = [
            f
            for f in (findings or [])
            if str(f.get("severity") or "").lower() in {"material", "blocking", "blocker"}
            and str(f.get("status") or "OPEN") == "OPEN"
        ]
        status = "COMPLETED" if outcome in {"pass", "no_defects", "approved"} and not blocking else "CHANGES_REQUIRED"
        existing = list(task.get("findings") or [])
        for finding in findings or []:
            rec = dict(finding)
            rec.setdefault("id", f"R-{len(existing) + 1:03d}")
            rec.setdefault("status", "OPEN")
            rec.setdefault("recorded_at", _now())
            rec["source_fingerprint"] = source["fingerprint"]
            existing.append(rec)
        task["findings"] = existing
        task["outstanding_findings"] = [f for f in existing if f.get("status") == "OPEN"]
        task["review"] = {
            "status": status,
            "required": bool((task.get("review") or {}).get("required")),
            "source_fingerprint": source["fingerprint"],
            "reviewer": reviewer,
            "provenance": provenance,
            "provenance_level": level,
            "outcome": outcome,
            "findings": findings or [],
            "blocking_findings": blocking,
            "independent": level != "self_reported_review",
            "runtime_observed": level == "runtime_observed_independent_review",
            "acceptance_criteria": [c.get("id") for c in task.get("acceptance_criteria") or []],
        }
        task["status"] = "REVIEWING"
        task["next_action"] = (
            "Resolve blocking review findings." if blocking or status == "CHANGES_REQUIRED" else "Evaluate readiness."
        )
        _append_history(task, "REVIEWING", f"review {status} by {reviewer}")

    return mutate_task(root, task_id, apply)


def resolve_finding(root: str, task_id: str, finding_id: str, disposition: str, evidence: str = "") -> dict[str, Any]:
    if disposition not in {"RESOLVED", "REJECTED", "REVALIDATED"}:
        raise TaskError("finding disposition must be RESOLVED, REJECTED, or REVALIDATED")
    if not str(evidence or "").strip():
        raise TaskError("resolving or rejecting a finding requires a meaningful disposition and supporting evidence")

    def apply(task: dict[str, Any]) -> None:
        found = False
        for finding in task.get("findings") or []:
            if finding.get("id") == finding_id:
                finding["status"] = disposition
                finding["disposition_evidence"] = evidence.strip()
                finding["disposed_at"] = _now()
                found = True
        if not found:
            raise TaskError(f"unknown finding id: {finding_id}")
        task["outstanding_findings"] = [f for f in task.get("findings") or [] if f.get("status") == "OPEN"]

    return mutate_task(root, task_id, apply)


def attach_criterion_evidence(
    root: str,
    task_id: str,
    criterion_id: str,
    evidence: dict[str, Any],
) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        found = False
        for criterion in task.get("acceptance_criteria") or []:
            if criterion.get("id") == criterion_id:
                items = list(criterion.get("evidence") or [])
                items.append(evidence)
                criterion["evidence"] = items
                found = True
        if not found:
            raise TaskError(f"unknown acceptance criterion: {criterion_id}")
        if task.get("status") == "READY":
            task["status"] = "VERIFYING"
            task["readiness"] = None
            _append_history(task, "VERIFYING", "acceptance evidence updated")

    return mutate_task(root, task_id, apply)


def record_judgment(
    root: str,
    task_id: str,
    criterion_id: str,
    note: str,
    *,
    authority: str = "cli_operator",
) -> dict[str, Any]:
    if authority.lower() in {"implementer", "agent", "model", "self"}:
        raise TaskError("implementer judgment cannot be recorded as human acceptance evidence")
    if not str(note or "").strip():
        raise TaskError("judgment requires a note bound to the criterion")
    source = fingerprint_source_state(root)
    return attach_criterion_evidence(
        root,
        task_id,
        criterion_id,
        {
            "kind": "human_judgment",
            "note": note.strip(),
            "authority": authority,
            "authority_level": "explicit_human_judgment" if authority == "human" else "recorded_cli_judgment",
            "source_fingerprint": source["fingerprint"],
            "at": _now(),
        },
    )


def define_task(
    root: str,
    task_id: str,
    *,
    acceptance: list[Any] | None = None,
    scope: Any = None,
    objective: str | None = None,
    components: list[str] | None = None,
    authorize_requirement_change: bool = False,
) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        started = task.get("status") in {"IMPLEMENTING", "VERIFYING", "REPAIRING", "REVIEWING", "READY"}
        changing = bool(acceptance or scope or objective or components)
        if started and changing and not authorize_requirement_change:
            raise TaskError(
                "changing established requirements or scope after implementation requires explicit authorization"
            )
        if objective:
            task["objective"] = objective.strip()
        if acceptance:
            existing = list(task.get("acceptance_criteria") or [])
            start_n = len(existing)
            extra = _normalize_criteria(acceptance, str(task.get("objective") or ""), str(task.get("task_class") or ""))
            for i, rec in enumerate(extra, start=start_n + 1):
                rec["id"] = f"AC-{i:03d}"
                existing.append(rec)
            task["acceptance_criteria"] = existing
        if isinstance(scope, dict):
            current = task.get("authorized_scope") if isinstance(task.get("authorized_scope"), dict) else {}
            merged = dict(current)
            merged.update(scope)
            task["authorized_scope"] = merged
        elif isinstance(scope, str) and scope.strip():
            current = task.get("authorized_scope") if isinstance(task.get("authorized_scope"), dict) else {}
            current["summary"] = scope.strip()
            task["authorized_scope"] = current
        if components:
            task["relevant_components"] = [str(c) for c in components]
        if changing:
            task["readiness"] = None
            task["acceptance"] = None
            review = task.get("review") or {}
            if review.get("status") not in {None, "NOT_REQUIRED"}:
                review["status"] = "STALE"
                task["review"] = review
            if task.get("status") == "READY":
                task["status"] = "VERIFYING" if task.get("authorize_writes") else "INVESTIGATING"
            task["next_action"] = "Revalidate evidence after the requirement or scope change."
            _append_history(task, str(task.get("status")), "task definition updated")

    return mutate_task(root, task_id, apply)


def narrow_authorization(root: str, task_id: str, *, reason: str) -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        auth = dict(task.get("authorization") or {})
        auth["source_writes"] = False
        task["authorization"] = auth
        task["authorize_writes"] = False
        task["intent"] = "investigate" if task.get("intent") == "implement" else task.get("intent")
        task["next_action"] = reason
        _append_history(task, str(task.get("status")), "authorization narrowed: " + reason)
        bind_task(
            root,
            task_id=task_id,
            conversation_id=task.get("conversation_id"),
            writes=False,
        )

    return mutate_task(root, task_id, apply)


def _check_duration(task: dict[str, Any]) -> None:
    budget = task.get("execution_budget") or DEFAULT_BUDGET
    created = task.get("created_at")
    if not created:
        return
    try:
        start = datetime.fromisoformat(str(created))
    except ValueError:
        return
    elapsed = (datetime.now(timezone.utc) - start).total_seconds()
    if elapsed > float(budget.get("max_duration_seconds", 3600)):
        task["status"] = "BUDGET_EXHAUSTED"
        task["blocker"] = {"reason": "task duration budget exhausted"}
        task["next_action"] = "Stop: overall task duration exhausted."


def refresh_fingerprint(root: str, task: dict[str, Any]) -> dict[str, Any]:
    current = fingerprint_source_state(root)
    task["current_fingerprint"] = current["fingerprint"]
    return task


def cancel_task(root: str, task_id: str, note: str = "cancelled") -> dict[str, Any]:
    def apply(task: dict[str, Any]) -> None:
        task["status"] = "CANCELLED"
        task["next_action"] = "Cancelled."
        _append_history(task, "CANCELLED", note)
        release_task(root, task_id)

    return mutate_task(root, task_id, apply)


def resume_task(root: str, task_id: str, conversation_id: str | None = None) -> dict[str, Any]:
    task = load_task(root, task_id)
    if task.get("worktree") and task.get("worktree") != worktree_id(root):
        raise TaskError("task belongs to a different worktree")
    if task.get("status") in TERMINAL:
        raise TaskError(f"terminal task {task_id} cannot be resumed")
    with exclusive_lock(lock_path(root)):
        if task.get("authorize_writes"):
            live = []
            for other_id in write_tasks_in_worktree(root):
                if other_id == task_id:
                    continue
                try:
                    other = load_task(root, other_id)
                except TaskError:
                    continue
                if other.get("status") not in TERMINAL:
                    live.append(other_id)
            if live:
                raise TaskError(
                    "a write-authorized task is already active in this worktree: " + ", ".join(live)
                )
        bind_task(
            root,
            task_id=task_id,
            conversation_id=conversation_id or task.get("conversation_id"),
            writes=bool(task.get("authorize_writes")),
        )

    def apply(rec: dict[str, Any]) -> None:
        rec["conversation_id"] = conversation_id or rec.get("conversation_id")
        rec["next_action"] = rec.get("next_action") or "Resume the recorded next action."
        _append_history(rec, str(rec.get("status")), "resumed")

    return mutate_task(root, task_id, apply)
