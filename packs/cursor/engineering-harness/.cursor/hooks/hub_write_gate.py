#!/usr/bin/env python3
"""Compose doctrine and harness write gates. Deny if either policy denies."""
from __future__ import annotations

import json
import os
import subprocess
import sys


def _deny(message: str) -> dict:
    return {
        "permission": "deny",
        "agent_message": message,
        "user_message": message,
    }


def _project_root(payload: dict) -> str:
    roots = payload.get("workspace_roots") or payload.get("workspaceRoots")
    if isinstance(roots, list):
        for item in roots:
            if isinstance(item, str) and item.strip() and os.path.isdir(item.strip()):
                return os.path.abspath(item.strip())
    for key in ("workspace_root", "workspaceRoot", "project_root", "projectRoot"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip() and os.path.isdir(val.strip()):
            return os.path.abspath(val.strip())
    return os.path.abspath(os.getcwd())


def _run(script: str, payload: str, cwd: str, extra: list[str] | None = None) -> dict:
    proc = subprocess.run(
        [sys.executable, script, *(extra or [])],
        input=payload,
        text=True,
        capture_output=True,
        cwd=cwd,
    )
    raw = (proc.stdout or "").strip() or "{}"
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return _deny(f"Composed write gate: {script} returned invalid JSON.")
    if not isinstance(data, dict):
        return _deny(f"Composed write gate: {script} returned a non-object.")
    return data


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        print(json.dumps(_deny("Composed write gate: malformed hook input.")))
        return 0
    if not isinstance(payload, dict):
        print(json.dumps(_deny("Composed write gate: payload must be a JSON object.")))
        return 0
    root = _project_root(payload)
    doctrine = os.path.join(root, ".cursor", "hooks", "doctrine_enforcement.py")
    harness = os.path.join(root, ".cursor", "hooks", "harness_write_gate.py")
    if not os.path.isfile(doctrine) or not os.path.isfile(harness):
        print(json.dumps(_deny("Composed write gate: a required pack write-gate script is missing.")))
        return 0
    decisions = [
        _run(doctrine, raw, root, ["gate-write"]),
        _run(harness, raw, root),
    ]
    for decision in decisions:
        if str(decision.get("permission") or "allow") == "deny":
            print(json.dumps(decision))
            return 0
    print(json.dumps({"permission": "allow"}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
