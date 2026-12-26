"""Durable task lifecycle for the engineering harness."""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any

from .config import ConfigError, load_verification_config
from .fingerprint import fingerprint_source_state
from .io import atomic_write_json, exclusive_lock, read_json
from .verify import load_recorded_results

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
)
TERMINAL = frozenset({"ACCEPTED", "CANCELLED", "BUDGET_EXHAUSTED"})
TRANSITIONS: dict[str, frozenset[str]] = {
    "CREATED": frozenset({"INVESTIGATING", "CANCELLED"}),
    "INVESTIGATING": frozenset({"PLANNING", "IMPLEMENTING", "BLOCKED", "READY", "CANCELLED"}),
    "PLANNING": frozenset({"IMPLEMENTING", "BLOCKED", "CANCELLED"}),
    "IMPLEMENTING": frozenset({"VERIFYING", "BLOCKED", "CANCELLED"}),
    "VERIFYING": frozenset({"REPAIRING", "REVIEWING", "READY", "BLOCKED", "BUDGET_EXHAUSTED", "CANCELLED"}),
    "REPAIRING": frozenset({"VERIFYING", "BLOCKED", "BUDGET_EXHAUSTED", "CANCELLED"}),
    "REVIEWING": frozenset({"REPAIRING", "READY", "BLOCKED", "CANCELLED"}),
    "READY": frozenset({"ACCEPTED", "IMPLEMENTING", "VERIFYING", "CANCELLED"}),
    "BLOCKED": frozenset({"INVESTIGATING", "IMPLEMENTING", "VERIFYING", "CANCELLED"}),
    "ACCEPTED": frozenset(),
    "CANCELLED": frozenset(),
    "BUDGET_EXHAUSTED": frozenset(),
}
INVESTIGATION_CLASSES = frozenset({"investigation", "review", "research", "performance"})
DEFAULT_BUDGET = {
    "max_repair_attempts": 3,
    "max_identical_failures": 2,
    "max_review_cycles": 2,
    "max_continuations": 5,
}


class TaskError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def harness_dir(root: str) -> str:
    return os.path.join(os.path.abspath(root), ".cursor", "harness")


def tasks_dir(root: str) -> str:
    return os.path.join(harness_dir(root), "tasks")


def task_path(root: str, task_id: str) -> str:
    return os.path.join(tasks_dir(root), f"{task_id}.json")


def active_path(root: str) -> str:
    return os.path.join(harness_dir(root), "active.json")


def lock_path(root: str) -> str:
    return os.path.join(harness_dir(root), "task.lock")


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
    atomic_write_json(task_path(root, str(task["task_id"])), task)


def set_active(root: str, task_id: str | None, conversation_id: str | None = None) -> None:
    payload = {"task_id": task_id, "conversation_id": conversation_id, "updated_at": _now()}
    atomic_write_json(active_path(root), payload)


def get_active_task_id(root: str, conversation_id: str | None = None) -> str | None:
    path = active_path(root)
    if not os.path.isfile(path):
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if conversation_id and data.get("conversation_id") not in (None, conversation_id):
        return None
    task_id = data.get("task_id")
    return str(task_id) if task_id else None


def start_task(
    root: str,
    *,
    objective: str,
    task_class: str,
    acceptance: list[str] | None = None,
    scope: str | None = None,
    conversation_id: str | None = None,
    authorize_writes: bool | None = None,
) -> dict[str, Any]:
    if task_class not in TASK_CLASSES:
        raise TaskError(f"unknown task class: {task_class}")
    if not objective.strip():
        raise TaskError("objective is required")
    writes = authorize_writes
    if writes is None:
        writes = task_class not in INVESTIGATION_CLASSES
    source = fingerprint_source_state(root)
    budget = dict(DEFAULT_BUDGET)
    try:
        cfg = load_verification_config(root)
        repair = cfg.get("repair") or {}
        budget["max_repair_attempts"] = int(repair.get("max_attempts", budget["max_repair_attempts"]))
        budget["max_identical_failures"] = int(
            repair.get("max_identical_failures", budget["max_identical_failures"])
        )
        budget["max_review_cycles"] = int(repair.get("max_review_cycles", budget["max_review_cycles"]))
    except ConfigError:
        pass
    task = {
        "task_id": new_task_id(),
        "objective": objective.strip(),
        "acceptance_criteria": acceptance or [],
        "task_class": task_class,
        "authorized_scope": scope or objective.strip(),
        "authorize_writes": bool(writes),
        "relevant_components": [],
        "starting_fingerprint": source["fingerprint"],
        "current_fingerprint": source["fingerprint"],
        "required_verification_level": "completion",
        "recorded_results": {},
        "outstanding_findings": [],
        "repair_attempt_count": 0,
        "identical_failure_count": 0,
        "last_failure_signature": None,
        "review_cycle_count": 0,
        "continuation_count": 0,
        "execution_budget": budget,
        "status": "CREATED",
        "blocker": None,
        "next_action": "Investigate the repository and establish acceptance criteria.",
        "conversation_id": conversation_id,
        "created_at": _now(),
        "updated_at": _now(),
        "history": [{"at": _now(), "status": "CREATED", "note": "task created"}],
    }
    with exclusive_lock(lock_path(root)):
        save_task(root, task)
        set_active(root, task["task_id"], conversation_id)
    return task


def transition(root: str, task_id: str, new_status: str, note: str = "") -> dict[str, Any]:
    if new_status not in STATUSES:
        raise TaskError(f"unknown status: {new_status}")
    with exclusive_lock(lock_path(root)):
        task = load_task(root, task_id)
        current = str(task["status"])
        if current in TERMINAL:
            raise TaskError(f"terminal task {task_id} cannot return to {new_status}")
        allowed = TRANSITIONS.get(current, frozenset())
        if new_status not in allowed:
            raise TaskError(f"illegal transition {current} -> {new_status}")
        task["status"] = new_status
        task["updated_at"] = _now()
        task["history"].append({"at": _now(), "status": new_status, "note": note})
        if new_status in TERMINAL:
            active = get_active_task_id(root)
            if active == task_id:
                set_active(root, None, task.get("conversation_id"))
        save_task(root, task)
        return task


def record_repair(root: str, task_id: str, failure_signature: str) -> dict[str, Any]:
    with exclusive_lock(lock_path(root)):
        task = load_task(root, task_id)
        if task["status"] in TERMINAL:
            raise TaskError("cannot repair a terminal task")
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
            set_active(root, None, task.get("conversation_id"))
        else:
            task["status"] = "REPAIRING"
            task["next_action"] = "Repair the classified failure, then re-run verification."
        task["updated_at"] = _now()
        task["history"].append({"at": _now(), "status": task["status"], "note": failure_signature})
        save_task(root, task)
        return task


def refresh_fingerprint(root: str, task: dict[str, Any]) -> dict[str, Any]:
    current = fingerprint_source_state(root)
    task["current_fingerprint"] = current["fingerprint"]
    return task
