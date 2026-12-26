#!/usr/bin/env python3
"""Deny managed source writes that bypass task initialization or authorization."""
from __future__ import annotations

import json
import os
import sys


def _deny(message: str) -> None:
    print(
        json.dumps(
            {
                "permission": "deny",
                "agent_message": message,
                "user_message": message,
            }
        )
    )


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        _deny("Harness write gate: malformed hook input.")
        return 0
    if not isinstance(payload, dict):
        _deny("Harness write gate: payload must be a JSON object.")
        return 0
    project_root = os.getcwd()
    roots = payload.get("workspace_roots")
    if isinstance(roots, list) and roots and isinstance(roots[0], str):
        project_root = roots[0]
    hub_root = os.environ.get("CURSOR_HUB_ROOT")
    if not hub_root:
        try:
            with open(os.path.join(project_root, ".cursor", "cursor-hub-manifest.json"), encoding="utf-8") as f:
                hub_root = json.load(f).get("hub_root")
        except (OSError, json.JSONDecodeError, AttributeError):
            hub_root = None
    if not hub_root or not os.path.isdir(str(hub_root)):
        _deny("Harness write gate: hub checkout unavailable. Run cursor-hub doctor .")
        return 0
    if hub_root not in sys.path:
        sys.path.insert(0, str(hub_root))
    try:
        from cursor_hub.harness.write_gate import handle_write_gate
    except ImportError as e:
        _deny(f"Harness write gate: cannot import cursor_hub ({e}).")
        return 0
    print(json.dumps(handle_write_gate(payload, os.getcwd())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
