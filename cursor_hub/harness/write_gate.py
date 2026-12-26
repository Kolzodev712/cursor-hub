"""Managed-edit gate: require task state and respect authorization/scope."""
from __future__ import annotations

import os
from typing import Any

from cursor_hub.doctrine_enforcement import (
    WRITE_TOOLS,
    extract_write_paths,
    resolve_project_root,
    tool_input_from_payload,
    tool_name_from_payload,
)

from .bootstrap import ensure_task_for_write
from .task import TaskError, load_task

OPERATIONAL_PREFIXES = (
    ".cursor/harness/tasks/",
    ".cursor/harness/runs/",
    ".cursor/harness/bindings.json",
    ".cursor/harness/active.json",
)


def _allow() -> dict[str, Any]:
    return {"permission": "allow"}


def _deny(agent: str, user: str) -> dict[str, Any]:
    return {"permission": "deny", "agent_message": agent, "user_message": user}


def _rel(root: str, path: str) -> str:
    abs_path = path if os.path.isabs(path) else os.path.join(root, path)
    try:
        return os.path.relpath(os.path.abspath(abs_path), os.path.abspath(root)).replace("\\", "/")
    except ValueError:
        return path.replace("\\", "/")


def handle_write_gate(payload: dict[str, Any], cwd: str | None = None) -> dict[str, Any]:
    tool = tool_name_from_payload(payload)
    if tool not in WRITE_TOOLS:
        return _allow()
    root = resolve_project_root(payload, cwd or os.getcwd()) or (cwd or os.getcwd())
    harness_rule = os.path.join(root, ".cursor", "rules", "harness-ambient.mdc")
    if not os.path.isfile(harness_rule):
        return _allow()
    conversation_id = payload.get("conversation_id")
    conv = str(conversation_id) if conversation_id else None
    tool_input = tool_input_from_payload(payload)
    paths, err = extract_write_paths(tool, tool_input)
    if err:
        return _deny(f"Harness write gate cannot classify this edit: {err}", "Harness write gate: unrecognized mutation.")
    rels = [_rel(root, p) for p in paths]
    if rels and all(r.startswith(".cursor/") and not r.startswith(".cursor/harness/verification.json") for r in rels):
        # Installing or editing Cursor metadata is not application source.
        if not any(r.startswith(OPERATIONAL_PREFIXES) or r in OPERATIONAL_PREFIXES for r in rels):
            return _allow()
    ensured = ensure_task_for_write(root, conv)
    if not ensured.get("ok"):
        return _deny(str(ensured.get("reason")), "Harness: managed edit blocked until a task is initialized.")
    try:
        task = load_task(root, str(ensured["task_id"]))
    except TaskError as e:
        return _deny(str(e), "Harness: task state is invalid.")
    if not task.get("authorize_writes"):
        return _deny(
            f"Task {task['task_id']} is investigation-only and does not authorize source writes.",
            "Harness: investigation task cannot edit source.",
        )
    scope = task.get("authorized_scope") or {}
    protected = [str(p).rstrip("/") for p in (scope.get("protected_paths") or [])] if isinstance(scope, dict) else []
    allowed = [str(p).rstrip("/") for p in (scope.get("allowed_paths") or [])] if isinstance(scope, dict) else []
    for rel in rels:
        if any(rel == p or rel.startswith(p + "/") for p in protected):
            return _deny(
                f"Path {rel} is protected for task {task['task_id']}.",
                "Harness: protected path.",
            )
        if allowed and not any(rel == p or rel.startswith(p + "/") for p in allowed):
            if rel == ".cursor/harness/verification.json":
                continue
            return _deny(
                f"Path {rel} is outside the authorized scope of task {task['task_id']}.",
                "Harness: path outside authorized scope.",
            )
    return _allow()
