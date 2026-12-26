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
    if not is_safe_relative_path(rel):
        return None
    root = os.path.abspath(target)
    candidate = os.path.abspath(os.path.join(root, rel))
    try:
        if os.path.commonpath([root, candidate]) != root:
            return None
    except ValueError:
        return None
    if os.path.islink(candidate):
        real = os.path.realpath(candidate)
        try:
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
    owned_files: dict[str, dict[str, str]],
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


def collect_owned_files(target: str, relative_paths: list[str]) -> dict[str, dict[str, str]]:
    owned: dict[str, dict[str, str]] = {}
    for rel in relative_paths:
        if not is_safe_relative_path(rel):
            continue
        abs_path = resolve_owned_path(target, rel)
        if abs_path is None:
            continue
        digest = file_sha256(abs_path)
        if digest:
            owned[posix_rel(rel)] = {"sha256": digest}
    return owned
