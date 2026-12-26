"""Versioned installation manifest for hub-owned files."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from typing import Any

from cursor_hub.harness.io import atomic_write_json, read_json

MANIFEST_REL = os.path.join(".cursor", "cursor-hub-manifest.json")
MANIFEST_VERSION = 1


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
        abs_path = os.path.join(target, rel)
        current = file_sha256(abs_path) if os.path.isfile(abs_path) else None
        expected = (meta or {}).get("sha256")
        if current != expected:
            changed.append(
                {
                    "path": rel,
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
    profiles: list[str],
    owned_files: dict[str, dict[str, str]],
    conflicts: list[dict[str, str]] | None = None,
    hub_root: str | None = None,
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
        "owned_files": owned_files,
        "detected_local_modifications": local_mods,
        "conflicts": conflicts or [],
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
        abs_path = os.path.join(target, rel)
        digest = file_sha256(abs_path)
        if digest:
            owned[rel.replace("\\", "/")] = {"sha256": digest}
    return owned
