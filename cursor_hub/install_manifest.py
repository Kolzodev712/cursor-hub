"""Versioned installation manifest and conservative ownership checks."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any

from cursor_hub.harness.io import atomic_write_json, read_json

MANIFEST_REL = os.path.join(".cursor", "cursor-hub-manifest.json")
MANIFEST_VERSION = 2
LEGACY_MANIFEST_VERSIONS = frozenset({1, None})


def manifest_path(target: str) -> str:
    return os.path.join(os.path.abspath(target), MANIFEST_REL)


def file_sha256(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def posix_rel(path: str) -> str:
    return path.replace("\\", "/")


def is_safe_relative_path(rel: str) -> bool:
    """Reject absolute paths, traversal, and empty segments."""
    if not rel or not isinstance(rel, str):
        return False
    cleaned = posix_rel(rel).strip()
    if not cleaned or cleaned.startswith("/") or cleaned.startswith("~"):
        return False
    if os.path.isabs(cleaned):
        return False
    parts = cleaned.split("/")
    if any(p in {"", ".", ".."} for p in parts):
        return False
    return True


def resolve_owned_path(target: str, rel: str) -> str | None:
    """Return an absolute path inside target, or None if the relative path is unsafe."""
    return contained_path(target, rel, allow_missing=True, allow_dest_symlink=True)


def contained_path(
    target: str,
    rel: str,
    *,
    allow_missing: bool = True,
    allow_dest_symlink: bool = False,
) -> str | None:
    """Resolve a project-relative path with symlink and traversal checks.

    Writes must not follow a destination symlink or a parent symlink that escapes
    the intended project. Reads of owned files may still inspect a remaining path.
    """
    if not is_safe_relative_path(rel):
        return None
    root = os.path.realpath(os.path.abspath(target))
    parts = posix_rel(rel).split("/")
    current = os.path.abspath(target)
    for i, part in enumerate(parts):
        current = os.path.join(current, part)
        is_last = i == len(parts) - 1
        if os.path.islink(current):
            real = os.path.realpath(current)
            try:
                if os.path.commonpath([root, real]) != root:
                    return None
            except ValueError:
                return None
            if not is_last:
                return None
            if not allow_dest_symlink:
                return None
        elif os.path.exists(current) and not is_last and not os.path.isdir(current):
            return None
        elif not os.path.exists(current) and not allow_missing:
            return None
    candidate = os.path.abspath(os.path.join(os.path.abspath(target), rel))
    try:
        resolved_parent = os.path.realpath(os.path.dirname(candidate) if os.path.dirname(candidate) else target)
        if os.path.commonpath([root, resolved_parent]) != root:
            return None
        if os.path.lexists(candidate):
            real = os.path.realpath(candidate)
            if os.path.commonpath([root, real]) != root:
                return None
    except ValueError:
        return None
    return candidate


def load_manifest(target: str) -> dict[str, Any] | None:
    path = manifest_path(target)
    if not os.path.isfile(path):
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def detect_local_modifications(target: str, manifest: dict[str, Any] | None) -> list[dict[str, str]]:
    if not manifest:
        return []
    changed: list[dict[str, str]] = []
    for rel, meta in (manifest.get("owned_files") or {}).items():
        abs_path = resolve_owned_path(target, str(rel))
        if abs_path is None:
            changed.append({"path": str(rel), "expected": "", "current": "unsafe-path"})
            continue
        current = file_sha256(abs_path) if os.path.isfile(abs_path) else None
        expected = (meta or {}).get("sha256")
        if current != expected:
            changed.append(
                {
                    "path": str(rel),
                    "expected": str(expected or ""),
                    "current": str(current or "missing"),
                }
            )
    return changed


def write_manifest(
    target: str,
    *,
    hub_version: str,
    packs: list[str],
    pack_versions: dict[str, str],
    requested_pack_versions: dict[str, str] | None = None,
    profiles: list[str],
    owned_files: dict[str, dict[str, Any]],
    install_status: str = "complete",
    conflicts: list[dict[str, str]] | None = None,
    hub_root: str | None = None,
    shared_config: dict[str, Any] | None = None,
    skipped: list[dict[str, str]] | None = None,
    ambiguous: list[dict[str, str]] | None = None,
    obsolete: list[str] | None = None,
    mixed_versions: list[str] | None = None,
) -> dict[str, Any]:
    previous = load_manifest(target)
    local_mods = detect_local_modifications(target, previous)
    data = {
        "manifest_version": MANIFEST_VERSION,
        "hub_version": hub_version,
        "hub_root": hub_root,
        "installed_at": datetime.now(timezone.utc).isoformat(),
        "packs": packs,
        "profiles": profiles,
        "component_versions": pack_versions,
        "requested_pack_versions": requested_pack_versions or pack_versions,
        "install_status": install_status,
        "owned_files": owned_files,
        "detected_local_modifications": local_mods,
        "conflicts": conflicts or [],
        "skipped": skipped or [],
        "ambiguous": ambiguous or [],
        "obsolete": obsolete or [],
        "mixed_versions": mixed_versions or [],
        "shared_config": shared_config or {},
        "runtime_compatibility": {
            "hooks": "project .cursor/hooks.json command hooks",
            "stop_followup": "documented stop.followup_message; live runtime unverified in unit tests",
        },
    }
    atomic_write_json(manifest_path(target), data)
    return data


def infer_owned_pack(rel: str) -> str | None:
    """Best-effort pack attribution for untagged owned paths. Ambiguous paths stay untagged."""
    path = posix_rel(rel)
    if path.startswith(".cursor/tools/") or path.startswith(".cursor/design-log/"):
        return "_shared"
    if path == ".cursor/rules/design-log.mdc":
        return "_shared"
    if path.startswith(".cursor/skills/design-log-methodology/") or path.startswith(".cursor/commands/design-log__"):
        return "design-log"
    if (
        path.startswith(".cursor/harness/")
        or path.startswith(".cursor/hooks/harness_")
        or path == ".cursor/hooks/hub_write_gate.py"
        or path == ".cursor/rules/harness-ambient.mdc"
        or path.startswith(".cursor/commands/engineering-harness__")
        or path == ".cursor/agents/independent-reviewer.md"
        or path.startswith(".cursor/skills/engineering-harness/")
    ):
        return "engineering-harness"
    if (
        "doctrine" in path
        or path.startswith(".cursor/hooks/doctrine_")
        or path.startswith(".cursor/commands/engineering-doctrine__")
        or path.startswith(".cursor/skills/engineering-doctrine/")
    ):
        return "engineering-doctrine"
    if "/commands/" in path and "__" in os.path.basename(path):
        return os.path.basename(path).split("__", 1)[0]
    return None


def collect_owned_files(
    target: str,
    relative_paths: list[str],
    *,
    previous_owned: dict[str, dict[str, Any]] | None = None,
    modified_paths: list[str] | None = None,
    owners: dict[str, str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Record last-installed fingerprints. Local edits must not replace them."""
    owned: dict[str, dict[str, Any]] = {}
    previous_owned = previous_owned or {}
    owners = owners or {}
    modified = set(modified_paths or [])
    for rel in relative_paths:
        if not is_safe_relative_path(rel):
            continue
        abs_path = resolve_owned_path(target, rel)
        if abs_path is None:
            continue
        current = file_sha256(abs_path) if os.path.isfile(abs_path) else None
        prev = previous_owned.get(posix_rel(rel)) or previous_owned.get(rel) or {}
        prev_sha = prev.get("sha256")
        locally_modified = posix_rel(rel) in modified or rel in modified
        if prev_sha and current and current != prev_sha:
            locally_modified = True
        if locally_modified:
            if not prev_sha:
                continue
            rec: dict[str, Any] = {
                "sha256": prev_sha,
                "current_sha256": current,
                "locally_modified": True,
            }
        else:
            if not current:
                continue
            rec = {"sha256": current, "current_sha256": current, "locally_modified": False}
        pack = owners.get(posix_rel(rel)) or owners.get(rel) or prev.get("pack") or infer_owned_pack(rel)
        if pack:
            rec["pack"] = pack
        owned[posix_rel(rel)] = rec
    return owned
