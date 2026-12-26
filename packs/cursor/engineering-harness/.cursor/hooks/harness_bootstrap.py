#!/usr/bin/env python3
"""Record prompts / session identity and inject lightweight harness context."""
from __future__ import annotations

import json
import os
import sys


def _hub_root(project_root: str) -> str | None:
    env = os.environ.get("CURSOR_HUB_ROOT")
    if env and os.path.isdir(env):
        return env
    path = os.path.join(project_root, ".cursor", "cursor-hub-manifest.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        root = data.get("hub_root")
        return root if isinstance(root, str) and os.path.isdir(root) else None
    except (OSError, json.JSONDecodeError, AttributeError):
        return None


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        print(json.dumps({"continue": True}))
        return 0
    if not isinstance(payload, dict):
        print(json.dumps({"continue": True}))
        return 0
    project_root = os.getcwd()
    roots = payload.get("workspace_roots")
    if isinstance(roots, list) and roots and isinstance(roots[0], str):
        project_root = roots[0]
    hub_root = _hub_root(project_root)
    event = str(payload.get("hook_event_name") or "")
    if hub_root and hub_root not in sys.path:
        sys.path.insert(0, hub_root)
    try:
        from cursor_hub.harness.bootstrap import record_prompt, session_context
        from cursor_hub.doctrine_enforcement import resolve_project_root
    except ImportError:
        if event == "beforeSubmitPrompt":
            print(json.dumps({"continue": True}))
        else:
            print(json.dumps({}))
        return 0
    root = resolve_project_root(payload, os.getcwd()) or project_root
    if payload.get("prompt") or event == "beforeSubmitPrompt":
        record_prompt(root, payload)
    conversation_id = payload.get("conversation_id") or payload.get("session_id")
    if event == "sessionStart":
        print(json.dumps({"additional_context": session_context(root, str(conversation_id) if conversation_id else None)}))
        return 0
    if event == "beforeSubmitPrompt":
        print(json.dumps({"continue": True}))
        return 0
    print(json.dumps({}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
