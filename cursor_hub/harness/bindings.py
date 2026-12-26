"""Conversation, worktree, and task bindings. Routing only; not a security boundary."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

from .io import atomic_write_json, exclusive_lock, read_json


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def harness_dir(root: str) -> str:
    return os.path.join(os.path.abspath(root), ".cursor", "harness")


def bindings_path(root: str) -> str:
    return os.path.join(harness_dir(root), "bindings.json")


def active_path(root: str) -> str:
    return os.path.join(harness_dir(root), "active.json")


def lock_path(root: str) -> str:
    return os.path.join(harness_dir(root), "task.lock")


def worktree_id(root: str) -> str:
    return os.path.realpath(os.path.abspath(root))


def _empty() -> dict[str, Any]:
    return {"record_version": 0, "bindings": []}


def load_bindings(root: str) -> dict[str, Any]:
    path = bindings_path(root)
    if not os.path.isfile(path):
        return _empty()
    try:
        data = read_json(path)
    except (OSError, ValueError):
        return _empty()
    if not isinstance(data, dict):
        return _empty()
    data.setdefault("bindings", [])
    data.setdefault("record_version", 0)
    return data


def save_bindings(root: str, data: dict[str, Any]) -> None:
    data["record_version"] = int(data.get("record_version") or 0) + 1
    atomic_write_json(bindings_path(root), data)
    # Compatibility pointer: last updated binding, never used as the sole router.
    last = data["bindings"][-1] if data["bindings"] else None
    atomic_write_json(
        active_path(root),
        {
            "task_id": None if last is None else last.get("task_id"),
            "conversation_id": None if last is None else last.get("conversation_id"),
            "updated_at": _now(),
            "note": "compatibility mirror; resolve tasks through bindings.json",
        },
    )


def bind_task(
    root: str,
    *,
    task_id: str,
    conversation_id: str | None,
    writes: bool,
) -> dict[str, Any]:
    with exclusive_lock(lock_path(root)):
        data = load_bindings(root)
        wt = worktree_id(root)
        kept: list[dict[str, Any]] = []
        for item in data.get("bindings") or []:
            same_conv = (item.get("conversation_id") or None) == (conversation_id or None)
            same_wt = item.get("worktree") == wt
            if same_wt and same_conv:
                continue
            kept.append(item)
        kept.append(
            {
                "workspace": wt,
                "worktree": wt,
                "conversation_id": conversation_id,
                "task_id": task_id,
                "writes": bool(writes),
                "updated_at": _now(),
            }
        )
        data["bindings"] = kept
        save_bindings(root, data)
        return data


def release_task(root: str, task_id: str) -> None:
    with exclusive_lock(lock_path(root)):
        data = load_bindings(root)
        data["bindings"] = [b for b in data.get("bindings") or [] if b.get("task_id") != task_id]
        save_bindings(root, data)


def resolve_task_id(root: str, conversation_id: str | None = None) -> str | None:
    """Return the task bound to this conversation, or None if missing/ambiguous."""
    data = load_bindings(root)
    wt = worktree_id(root)
    matches = [
        b
        for b in data.get("bindings") or []
        if b.get("worktree") == wt and (b.get("conversation_id") or None) == (conversation_id or None)
    ]
    if conversation_id:
        if len(matches) == 1:
            return str(matches[0]["task_id"])
        return None
    # No conversation id: only a unique unbound-or-cli binding in this worktree.
    unbound = [b for b in data.get("bindings") or [] if b.get("worktree") == wt and not b.get("conversation_id")]
    if len(unbound) == 1:
        return str(unbound[0]["task_id"])
    all_here = [b for b in data.get("bindings") or [] if b.get("worktree") == wt]
    if len(all_here) == 1 and not conversation_id:
        # CLI without conversation may use the single binding.
        return str(all_here[0]["task_id"])
    return None


def write_tasks_in_worktree(root: str) -> list[str]:
    data = load_bindings(root)
    wt = worktree_id(root)
    return [
        str(b["task_id"])
        for b in data.get("bindings") or []
        if b.get("worktree") == wt and b.get("writes")
    ]
