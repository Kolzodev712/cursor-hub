"""Completion evaluation and bounded stop-hook continuation."""
from __future__ import annotations

import os
from typing import Any

from .config import ConfigError, load_verification_config
from .fingerprint import fingerprint_source_state
from .task import (
    INVESTIGATION_CLASSES,
    get_active_task_id,
    load_task,
    save_task,
    transition,
)
from .verify import load_recorded_results, run_verification

READY_STATUSES = frozenset({"READY", "ACCEPTED"})


def _required_completion_checks(root: str, task: dict[str, Any]) -> list[str]:
    try:
        cfg = load_verification_config(root)
    except ConfigError:
        return ["__missing_config__"]
    task_class = str(task.get("task_class") or "")
    class_cfg = (cfg.get("task_classes") or {}).get(task_class) or {}
    if "completion" in class_cfg:
        required = list(class_cfg.get("completion") or [])
    else:
        required = list((cfg.get("levels") or {}).get("completion") or [])
    specialized = list(class_cfg.get("specialized") or [])
    return required + specialized


def evaluate_task(root: str, task_id: str) -> dict[str, Any]:
    task = load_task(root, task_id)
    source = fingerprint_source_state(root)
    current_fp = str(source["fingerprint"])
    task["current_fingerprint"] = current_fp
    results = load_recorded_results(root, task_id)
    task["recorded_results"] = {
        cid: {
            "classification": rec.get("classification"),
            "source_fingerprint": rec.get("source_fingerprint"),
        }
        for cid, rec in results.items()
    }
    required = _required_completion_checks(root, task)
    missing: list[str] = []
    stale: list[str] = []
    failed: list[str] = []
    blocked: list[str] = []
    if required == ["__missing_config__"] and task.get("authorize_writes"):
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
        elif klass != "PASSED":
            failed.append(check_id)
        elif rec.get("source_fingerprint") != current_fp:
            stale.append(check_id)

    findings = [f for f in (task.get("outstanding_findings") or []) if f.get("severity") == "material"]
    writes_ok = True
    if not task.get("authorize_writes") and current_fp != task.get("starting_fingerprint"):
        writes_ok = False

    outcome = "READY"
    reasons: list[str] = []
    if task.get("status") in {"CANCELLED", "BUDGET_EXHAUSTED"}:
        outcome = str(task["status"])
        reasons.append("task is terminal")
    elif not writes_ok:
        outcome = "BLOCKED"
        reasons.append("investigation/review task changed source without write authorization")
    elif findings:
        outcome = "BLOCKED"
        reasons.append("material review findings remain unresolved")
    elif blocked:
        outcome = "BLOCKED"
        reasons.append("required checks blocked: " + ", ".join(blocked))
    elif missing or stale or failed:
        outcome = "INCOMPLETE"
        if missing:
            reasons.append("missing checks: " + ", ".join(missing))
        if stale:
            reasons.append("stale checks: " + ", ".join(stale))
        if failed:
            reasons.append("failed checks: " + ", ".join(failed))
    elif task.get("task_class") in INVESTIGATION_CLASSES and not task.get("acceptance_criteria"):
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
        "source_fingerprint": current_fp,
        "authorize_writes": task.get("authorize_writes"),
        "acceptance_criteria": task.get("acceptance_criteria") or [],
    }
    save_task(root, task)
    return report


def maybe_mark_ready(root: str, task_id: str) -> dict[str, Any]:
    report = evaluate_task(root, task_id)
    task = load_task(root, task_id)
    if report["outcome"] == "READY" and task["status"] not in READY_STATUSES | {"CANCELLED", "BUDGET_EXHAUSTED"}:
        # Move through VERIFYING if needed, then READY.
        if task["status"] in {"CREATED"}:
            transition(root, task_id, "INVESTIGATING", "auto")
            task = load_task(root, task_id)
        if task["status"] == "INVESTIGATING" and task.get("authorize_writes"):
            transition(root, task_id, "IMPLEMENTING", "auto")
            task = load_task(root, task_id)
        if task["status"] in {"IMPLEMENTING", "REPAIRING"}:
            transition(root, task_id, "VERIFYING", "auto")
            task = load_task(root, task_id)
        if task["status"] in {"VERIFYING", "REVIEWING", "INVESTIGATING", "BLOCKED"}:
            try:
                transition(root, task_id, "READY", "completion evaluation passed")
            except Exception:
                pass
    return evaluate_task(root, task_id)


def continuation_decision(root: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Return stop-hook JSON. Never runs expensive verification itself."""
    status = str(payload.get("status") or "")
    if status in {"aborted", "error"}:
        return {}
    loop_count = int(payload.get("loop_count") or 0)
    conversation_id = payload.get("conversation_id")
    task_id = get_active_task_id(root, str(conversation_id) if conversation_id else None)
    if not task_id:
        return {}
    try:
        task = load_task(root, task_id)
    except Exception:
        return {}
    if task.get("status") in {"READY", "ACCEPTED", "CANCELLED", "BUDGET_EXHAUSTED", "BLOCKED"}:
        return {}
    budget = task.get("execution_budget") or {}
    max_cont = int(budget.get("max_continuations", 5))
    if loop_count >= max_cont:
        return {}
    report = evaluate_task(root, task_id)
    if report["outcome"] in {"READY", "NEEDS_JUDGMENT"}:
        return {}
    if report["outcome"] == "BLOCKED":
        return {}
    task["continuation_count"] = int(task.get("continuation_count") or 0) + 1
    save_task(root, task)
    reasons = "; ".join(report.get("reasons") or ["required evidence is missing"])
    follow = (
        f"Harness continuation for task {task_id}: required evidence is incomplete ({reasons}). "
        "Continue the authorized task. Run `cursor-hub verify --task "
        f"{task_id}` after changes. Do not expand scope. "
        "Do not claim completion without current verification evidence."
    )
    return {"followup_message": follow}


def run_task_verification(root: str, task_id: str, level: str = "completion") -> dict[str, Any]:
    task = load_task(root, task_id)
    result = run_verification(
        root,
        task_id=task_id,
        level=level,
        task_class=str(task.get("task_class") or "") or None,
    )
    if not result.get("ok") and task.get("authorize_writes"):
        signature = result.get("classification", "FAILED") + ":" + ",".join(
            r.get("check_id", "") + "=" + r.get("classification", "")
            for r in result.get("results") or []
        )
        from .task import record_repair

        if task["status"] not in {"VERIFYING", "REPAIRING", "IMPLEMENTING"}:
            try:
                if task["status"] == "CREATED":
                    transition(root, task_id, "INVESTIGATING", "verify")
                    task = load_task(root, task_id)
                if task["status"] == "INVESTIGATING":
                    transition(root, task_id, "IMPLEMENTING", "verify")
                    task = load_task(root, task_id)
                if task["status"] == "IMPLEMENTING":
                    transition(root, task_id, "VERIFYING", "verify")
            except Exception:
                pass
        record_repair(root, task_id, signature)
    elif result.get("ok"):
        maybe_mark_ready(root, task_id)
    return result
