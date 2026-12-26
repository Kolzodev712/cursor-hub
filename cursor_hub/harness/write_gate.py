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
from .task import TERMINAL, TaskError, load_task

OPERATIONAL_PREFIXES = (
    ".cursor/harness/tasks/",
    ".cursor/harness/runs/",
    ".cursor/harness/bindings.json",
    ".cursor/harness/active.json",
)
CONTROL_PATHS = frozenset(
    {
        ".cursor/hooks.json",
        ".cursor/cursor-hub-manifest.json",
        ".cursor/rules/harness-ambient.mdc",
    }
)
CONTROL_PREFIXES = (".cursor/hooks/",)


def _allow() -> dict[str, Any]:
    return {"permission": "allow"}


def _deny(agent: str, user: str) -> dict[str, Any]:
    return {"permission": "deny", "agent_message": agent, "user_message": user}


def _inside_root(root: str, path: str) -> bool:
    try:
        return os.path.commonpath([os.path.abspath(root), os.path.abspath(path)]) == os.path.abspath(root)
    except ValueError:
        return False


def _rel(root: str, path: str) -> str | None:
    abs_path = path if os.path.isabs(path) else os.path.join(root, path)
    abs_path = os.path.abspath(abs_path)
    root_abs = os.path.abspath(root)
    if not _inside_root(root_abs, abs_path):
        return None
    if os.path.lexists(abs_path):
        real = os.path.realpath(abs_path)
        if not _inside_root(root_abs, real):
            return None
    parent = os.path.dirname(abs_path)
    if os.path.lexists(parent):
        real_parent = os.path.realpath(parent)
        if not _inside_root(root_abs, real_parent):
            return None
    try:
        rel = os.path.relpath(abs_path, root_abs).replace("\\", "/")
    except ValueError:
        return None
    if rel.startswith("../") or rel == "..":
        return None
    return rel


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
    rels: list[str] = []
    for path in paths:
        rel = _rel(root, path)
        if rel is None:
            return _deny(
                f"Harness write gate rejected a path outside the project: {path}",
                "Harness: write path escapes the project.",
            )
        rels.append(rel)
    if any(r in CONTROL_PATHS or r.startswith(CONTROL_PREFIXES) for r in rels):
        return _deny(
            "Harness control files cannot be modified through managed write tools.",
            "Harness: control file is protected.",
        )
    if rels and all(r.startswith(".cursor/") and r != ".cursor/harness/verification.json" for r in rels):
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
    if task.get("status") in TERMINAL:
        return _deny(
            f"Task {task['task_id']} is {task.get('status')} and cannot accept managed source edits.",
            "Harness: terminal task cannot edit source.",
        )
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
