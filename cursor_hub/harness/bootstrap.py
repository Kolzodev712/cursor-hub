"""Probabilistic intent recording and deterministic task-state bootstrap."""
from __future__ import annotations

import os
import re
from typing import Any

from .io import atomic_write_json, read_json
from .task import TaskError, get_active_task_id, list_tasks, start_task

IMPLEMENT_RE = re.compile(
    r"\b(implement|fix|repair|add|change|refactor|patch|write|update|correct|migrate)\b",
    re.I,
)
INVESTIGATE_RE = re.compile(
    r"\b(investigate|explain|review|research|analyze|analyse|why|how does|what is)\b",
    re.I,
)
EXPLAIN_ONLY_RE = re.compile(
    r"^(what|why|how|when|where|who|explain|describe|summarize|summarise)\b",
    re.I,
)


def last_prompt_path(root: str) -> str:
    return os.path.join(os.path.abspath(root), ".cursor", "harness", "last_prompt.json")


def record_prompt(root: str, payload: dict[str, Any]) -> dict[str, Any]:
    conversation_id = payload.get("conversation_id") or payload.get("session_id")
    prompt = str(payload.get("prompt") or payload.get("text") or "")
    data = {
        "conversation_id": conversation_id,
        "prompt": prompt,
        "hook_event_name": payload.get("hook_event_name"),
    }
    os.makedirs(os.path.dirname(last_prompt_path(root)), exist_ok=True)
    atomic_write_json(last_prompt_path(root), data)
    return data


def load_last_prompt(root: str, conversation_id: str | None) -> dict[str, Any] | None:
    path = last_prompt_path(root)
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
    return data


def classify_prompt(prompt: str) -> dict[str, Any]:
    text = (prompt or "").strip()
    if not text:
        return {"managed": False, "intent": "explain", "task_class": "investigation"}
    if EXPLAIN_ONLY_RE.search(text) and not IMPLEMENT_RE.search(text):
        return {"managed": False, "intent": "explain", "task_class": "investigation"}
    if INVESTIGATE_RE.search(text) and not IMPLEMENT_RE.search(text):
        return {"managed": True, "intent": "investigate", "task_class": "investigation"}
    if IMPLEMENT_RE.search(text):
        task_class = "bug" if re.search(r"\b(fix|bug|repair|correct)\b", text, re.I) else "feature"
        if re.search(r"\brefactor\b", text, re.I):
            task_class = "refactor"
        if re.search(r"\b(performance|latency|throughput)\b", text, re.I):
            task_class = "performance"
        if re.search(r"\b(concurren|race|lock)\b", text, re.I):
            task_class = "concurrency"
        return {"managed": True, "intent": "implement", "task_class": task_class}
    return {"managed": False, "intent": "explain", "task_class": "investigation"}


def ensure_task_for_write(root: str, conversation_id: str | None) -> dict[str, Any]:
    """Ensure durable task state exists before a managed source write.

    Classification is probabilistic. Absence of task state is mechanical.
    """
    existing = get_active_task_id(root, conversation_id)
    if existing:
        return {"ok": True, "task_id": existing, "created": False}
    last = load_last_prompt(root, conversation_id)
    prompt = str((last or {}).get("prompt") or "")
    classified = classify_prompt(prompt)
    if not classified["managed"]:
        return {
            "ok": False,
            "reason": (
                "No durable harness task is bound to this conversation. "
                "Managed source edits require `cursor-hub task start` or a recorded implementation prompt."
            ),
        }
    try:
        task = start_task(
            root,
            objective=prompt or "unspecified managed change",
            task_class=str(classified["task_class"]),
            conversation_id=conversation_id,
            intent=str(classified["intent"]),
            authorize_writes=classified["intent"] == "implement",
        )
    except TaskError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "task_id": task["task_id"], "created": True, "task": task}


def session_context(root: str, conversation_id: str | None) -> str:
    task_id = get_active_task_id(root, conversation_id)
    if task_id:
        return (
            f"cursor-hub: conversation is bound to task {task_id}. "
            "Resume that task; do not start a duplicate."
        )
    open_tasks = [t for t in list_tasks(root) if t.get("status") not in {"ACCEPTED", "CANCELLED", "BUDGET_EXHAUSTED"}]
    if open_tasks:
        ids = ", ".join(str(t["task_id"]) for t in open_tasks[:5])
        return (
            "cursor-hub: interrupted tasks exist ("
            + ids
            + "). Resume explicitly with `cursor-hub task resume <id>` if this conversation continues that work."
        )
    return (
        "cursor-hub delivery harness is installed. Investigation does not authorize writes. "
        "Managed implementation requires durable task state before source edits."
    )
