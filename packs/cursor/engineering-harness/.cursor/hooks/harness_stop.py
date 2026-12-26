#!/usr/bin/env python3
"""Stop hook: bounded continuation from durable task state. Stdlib only at the edges."""
from __future__ import annotations

import json
import os
import sys


def _hub_root_from_manifest(project_root: str) -> str | None:
    path = os.path.join(project_root, ".cursor", "cursor-hub-manifest.json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None
    root = data.get("hub_root") if isinstance(data, dict) else None
    return root if isinstance(root, str) and os.path.isdir(root) else None


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    print(json.dumps({}))
    return 0


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return _fail("Harness stop-hook: malformed JSON input. Continuation was not evaluated.")
    if not isinstance(payload, dict):
        return _fail("Harness stop-hook: hook payload must be a JSON object.")

    project_root = os.getcwd()
    roots = payload.get("workspace_roots")
    if isinstance(roots, list) and roots and isinstance(roots[0], str):
        project_root = roots[0]

    hub_root = os.environ.get("CURSOR_HUB_ROOT") or _hub_root_from_manifest(project_root)
    if not hub_root:
        return _fail(
            "Harness stop-hook: hub checkout is unavailable (missing hub_root / CURSOR_HUB_ROOT). "
            "Run cursor-hub doctor ."
        )
    if hub_root not in sys.path:
        sys.path.insert(0, hub_root)
    try:
        from cursor_hub.harness.continuation import continuation_decision
        from cursor_hub.doctrine_enforcement import resolve_project_root
        from cursor_hub import __version__ as imported_version
    except ImportError as e:
        return _fail(f"Harness stop-hook: cannot import cursor_hub ({e}). Run cursor-hub doctor .")
    manifest_version = None
    try:
        with open(os.path.join(project_root, ".cursor", "cursor-hub-manifest.json"), encoding="utf-8") as f:
            manifest_version = json.load(f).get("hub_version")
    except (OSError, json.JSONDecodeError, AttributeError):
        manifest_version = None
    if manifest_version and manifest_version != imported_version:
        return _fail(
            f"Harness stop-hook: installed hub version {manifest_version} is incompatible with imported {imported_version}."
        )
    resolved = resolve_project_root(payload, os.getcwd()) or project_root
    print(json.dumps(continuation_decision(resolved, payload)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
