"""Merge Cursor hooks.json fragments idempotently."""
from __future__ import annotations

import json
import os
from typing import Any

# Known hub hook scripts, keyed by owning pack. Ownership is not inferred from
# arbitrary command substrings.
HUB_PACK_HOOKS: dict[str, tuple[str, ...]] = {
    "engineering-doctrine": (
        "doctrine_enforcement.py",
        "doctrine_setup_gate.py",
    ),
    "engineering-harness": (
        "harness_stop.py",
        "harness_bootstrap.py",
        "harness_write_gate.py",
        "hub_write_gate.py",
    ),
}
COMPOSER_COMMAND = "python3 .cursor/hooks/hub_write_gate.py"
DOCTRINE_WRITE_COMMAND = "python3 .cursor/hooks/doctrine_enforcement.py gate-write"
HARNESS_WRITE_COMMAND = "python3 .cursor/hooks/harness_write_gate.py"


def hook_owner(entry: dict[str, Any]) -> str | None:
    cmd = str(entry.get("command") or "")
    tagged = entry.get("hub_pack")
    if isinstance(tagged, str) and tagged in HUB_PACK_HOOKS:
        return tagged
    normalized = cmd.replace("\\", "/")
    for pack, scripts in HUB_PACK_HOOKS.items():
        for script in scripts:
            if f".cursor/hooks/{script}" in normalized:
                return pack
    if "cursor-hub stop-hook" in cmd or "cursor_hub.harness" in cmd:
        return "engineering-harness"
    return None


def is_hub_owned_hook(entry: dict[str, Any]) -> bool:
    return hook_owner(entry) is not None


def _hook_key(entry: dict[str, Any]) -> str:
    """Stable identity for deduplication."""
    cmd = entry.get("command", "")
    matcher = entry.get("matcher", "")
    hook_type = entry.get("type", "command")
    owner = hook_owner(entry) or ""
    return f"{owner}|{hook_type}|{matcher}|{cmd}"


def parse_hooks_json_file(path: str) -> tuple[dict[str, Any] | None, str | None]:
    """Return (data, error). error set when file exists but is not valid hooks JSON."""
    if not os.path.isfile(path):
        return None, None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return None, f"hooks.json exists but is invalid JSON: {e}"
    if not isinstance(data, dict):
        return None, "hooks.json must be a JSON object"
    hooks = data.get("hooks")
    if hooks is not None and not isinstance(hooks, dict):
        return None, "hooks.json: 'hooks' must be an object"
    return data, None


def load_hooks_json(path: str) -> dict[str, Any] | None:
    data, err = parse_hooks_json_file(path)
    if err:
        return None
    return data


def fragment_owner(fragment: dict[str, Any]) -> str | None:
    owners: set[str] = set()
    for entries in (fragment.get("hooks") or {}).values():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if isinstance(entry, dict):
                owner = hook_owner(entry)
                if owner:
                    owners.add(owner)
    if len(owners) == 1:
        return next(iter(owners))
    return None


def merge_hooks_json(
    existing: dict[str, Any] | None,
    fragment: dict[str, Any],
    *,
    pack_name: str | None = None,
) -> dict[str, Any]:
    """
    Merge one pack fragment:
    - Refresh only hook entries owned by the pack being installed.
    - Preserve hooks belonging to other hub packs and unrelated user hooks.
    - Deduplicate identical entries.
    """
    owner = pack_name or fragment_owner(fragment)
    if existing:
        existing = expand_composer(json.loads(json.dumps(existing)))
    base: dict[str, Any] = {"version": 1, "hooks": {}}
    if existing:
        base["version"] = existing.get("version", 1)
        base["hooks"] = {k: list(v) for k, v in (existing.get("hooks") or {}).items()}
        for key, value in existing.items():
            if key not in {"version", "hooks"}:
                base[key] = value
    frag_hooks = fragment.get("hooks") or {}
    for event, entries in frag_hooks.items():
        if not isinstance(entries, list):
            continue
        current = base["hooks"].setdefault(event, [])
        kept: list[Any] = []
        for entry in current:
            if not isinstance(entry, dict):
                kept.append(entry)
                continue
            entry_owner = hook_owner(entry)
            if owner and entry_owner == owner:
                continue
            if entry.get("command") == COMPOSER_COMMAND:
                continue
            kept.append(entry)
        seen = {_hook_key(e) for e in kept if isinstance(e, dict)}
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            item = dict(entry)
            item.pop("hub_pack", None)
            key = _hook_key(item)
            if key in seen:
                continue
            kept.append(item)
            seen.add(key)
        base["hooks"][event] = kept
    return compose_write_gates(base)


def _is_write_gate(entry: dict[str, Any]) -> bool:
    cmd = str(entry.get("command") or "").replace("\\", "/")
    return cmd in {DOCTRINE_WRITE_COMMAND, HARNESS_WRITE_COMMAND, COMPOSER_COMMAND} or any(
        marker in cmd
        for marker in (
            ".cursor/hooks/doctrine_enforcement.py gate-write",
            ".cursor/hooks/harness_write_gate.py",
            ".cursor/hooks/hub_write_gate.py",
        )
    )


def expand_composer(data: dict[str, Any]) -> dict[str, Any]:
    """Restore pack write gates from the composer before a pack refresh or removal."""
    hooks = data.setdefault("hooks", {})
    entries = list(hooks.get("preToolUse") or [])
    if not any(isinstance(e, dict) and "hub_write_gate.py" in str(e.get("command") or "") for e in entries):
        return data
    matcher = "Write|StrReplace|ApplyPatch|Delete|EditNotebook|NotebookEdit"
    kept = [e for e in entries if not (isinstance(e, dict) and "hub_write_gate.py" in str(e.get("command") or ""))]
    commands = [str(e.get("command") or "") for e in kept if isinstance(e, dict)]
    if not any("doctrine_enforcement.py gate-write" in c for c in commands):
        kept.append({"command": DOCTRINE_WRITE_COMMAND, "matcher": matcher, "failClosed": True})
    if not any("harness_write_gate.py" in c for c in commands):
        kept.append({"command": HARNESS_WRITE_COMMAND, "matcher": matcher, "failClosed": True})
    hooks["preToolUse"] = kept
    return data


def compose_write_gates(data: dict[str, Any]) -> dict[str, Any]:
    """If both write gates are present, replace them with one deterministic composer.

    Live Cursor composition of multiple preToolUse hooks is unverified. The composer
    runs doctrine then harness and denies if either policy denies.
    """
    hooks = data.setdefault("hooks", {})
    entries = list(hooks.get("preToolUse") or [])
    commands = [str(e.get("command") or "") for e in entries if isinstance(e, dict)]
    has_doctrine = any("doctrine_enforcement.py gate-write" in c for c in commands)
    has_harness = any("harness_write_gate.py" in c for c in commands)
    has_composer = any("hub_write_gate.py" in c for c in commands)
    if has_doctrine and has_harness:
        kept = [e for e in entries if not (isinstance(e, dict) and _is_write_gate(e))]
        matcher = "Write|StrReplace|ApplyPatch|Delete|EditNotebook|NotebookEdit"
        kept.append(
            {
                "command": COMPOSER_COMMAND,
                "matcher": matcher,
                "failClosed": True,
            }
        )
        hooks["preToolUse"] = kept
    elif has_composer and not (has_doctrine and has_harness):
        kept = [e for e in entries if not (isinstance(e, dict) and "hub_write_gate.py" in str(e.get("command") or ""))]
        matcher = "Write|StrReplace|ApplyPatch|Delete|EditNotebook|NotebookEdit"
        if has_doctrine and not any("doctrine_enforcement.py gate-write" in str(e.get("command") or "") for e in kept if isinstance(e, dict)):
            kept.append({"command": DOCTRINE_WRITE_COMMAND, "matcher": matcher, "failClosed": True})
        if has_harness and not any("harness_write_gate.py" in str(e.get("command") or "") for e in kept if isinstance(e, dict)):
            kept.append({"command": HARNESS_WRITE_COMMAND, "matcher": matcher, "failClosed": True})
        hooks["preToolUse"] = kept
        if not has_harness and not has_doctrine:
            # Detect remaining pack scripts in other events to restore the surviving write gate.
            events = data.get("hooks") or {}
            doctrine_present = any(
                "doctrine_" in str(e.get("command") or "")
                for ev in events.values()
                if isinstance(ev, list)
                for e in ev
                if isinstance(e, dict)
            )
            harness_present = any(
                "harness_" in str(e.get("command") or "")
                for ev in events.values()
                if isinstance(ev, list)
                for e in ev
                if isinstance(e, dict)
            )
            restored = list(hooks.get("preToolUse") or [])
            if doctrine_present:
                restored.append({"command": DOCTRINE_WRITE_COMMAND, "matcher": matcher, "failClosed": True})
            if harness_present:
                restored.append({"command": HARNESS_WRITE_COMMAND, "matcher": matcher, "failClosed": True})
            if restored:
                hooks["preToolUse"] = restored
            elif "preToolUse" in hooks and not hooks["preToolUse"]:
                hooks.pop("preToolUse", None)
    return data


def remove_pack_hooks(data: dict[str, Any], pack_name: str | None = None) -> dict[str, Any]:
    """Remove hub hooks for one pack, or all hub hooks when pack_name is None."""
    if pack_name is not None:
        expand_composer(data)
    hooks = data.get("hooks") or {}
    for event, entries in list(hooks.items()):
        if not isinstance(entries, list):
            continue
        kept = []
        for entry in entries:
            if not isinstance(entry, dict):
                kept.append(entry)
                continue
            owner = hook_owner(entry)
            if owner is None:
                kept.append(entry)
                continue
            if pack_name is None or owner == pack_name or (
                pack_name == "engineering-harness" and "hub_write_gate.py" in str(entry.get("command") or "")
            ):
                continue
            kept.append(entry)
        if kept:
            hooks[event] = kept
        else:
            hooks.pop(event, None)
    data["hooks"] = hooks
    return compose_write_gates(data)


def write_hooks_json(path: str, data: dict[str, Any], dry_run: bool) -> None:
    if dry_run:
        print(f"[dry-run] would write merged hooks.json -> {path}")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
