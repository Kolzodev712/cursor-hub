"""Installation planning, ownership attribution, and conservative legacy recovery."""
from __future__ import annotations

import json
import os
from typing import Any

from cursor_hub.hooks_merge import is_hub_owned_hook
from cursor_hub.install_manifest import (
    LEGACY_MANIFEST_VERSIONS,
    contained_path,
    file_sha256,
    is_safe_relative_path,
    load_manifest,
    posix_rel,
    resolve_owned_path,
)
from cursor_hub.pack_yml import read_pack_yml

CURSOR_DIR = ".cursor"
RULES = "rules"
COMMANDS = "commands"
AGENTS = "agents"
HOOKS = "hooks"
TOOLS_DIR = "tools"
SKILLS = "skills"
PROJECT_TOOLS = (
    "new_design_log.py",
    "validate_workflow_design_log.py",
)
HUB_HOOK_SCRIPTS = (
    "doctrine_enforcement.py",
    "doctrine_setup_gate.py",
    "harness_stop.py",
    "harness_bootstrap.py",
    "harness_write_gate.py",
    "hub_write_gate.py",
)


def _skill_names_with_deps(repo_root: str, names: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()

    def add(name: str) -> None:
        if name in seen:
            return
        seen.add(name)
        deps_file = os.path.join(repo_root, "skills", name, "skill-deps.json")
        deps: list[str] = []
        if os.path.isfile(deps_file):
            try:
                with open(deps_file, encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, list):
                    deps = [str(x) for x in raw]
                elif isinstance(raw, dict) and isinstance(raw.get("dependencies"), list):
                    deps = [str(x) for x in raw["dependencies"]]
            except (OSError, json.JSONDecodeError):
                deps = []
        for dep in deps:
            add(dep)
        ordered.append(name)

    for name in names:
        add(str(name))
    return ordered


def _walk_files(root: str) -> list[str]:
    out: list[str] = []
    if not os.path.isdir(root):
        return out
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "__pycache__"]
        for name in filenames:
            out.append(os.path.join(dirpath, name))
    return out


def _pack_name(pack_dir: str) -> str:
    return str(read_pack_yml(pack_dir).get("name") or os.path.basename(pack_dir))


def collect_hub_artifact_sources(
    repo_root: str,
    pack_dirs: list[str],
) -> dict[str, str]:
    """Map destination relative paths to hub source files for this install request."""
    sources, _owners = collect_hub_artifacts(repo_root, pack_dirs)
    return sources


def collect_hub_artifact_owners(
    repo_root: str,
    pack_dirs: list[str],
) -> dict[str, str]:
    """Map destination relative paths to the pack that owns them."""
    _sources, owners = collect_hub_artifacts(repo_root, pack_dirs)
    return owners


def collect_hub_artifacts(
    repo_root: str,
    pack_dirs: list[str],
) -> tuple[dict[str, str], dict[str, str]]:
    """Map destination paths to hub sources and owning packs. Shared claims become `_shared`."""
    sources: dict[str, str] = {}
    claims: dict[str, set[str]] = {}

    def claim(rel: str, src: str, pack: str) -> None:
        key = posix_rel(rel)
        sources[key] = src
        claims.setdefault(key, set()).add(pack)

    for pack_dir in pack_dirs:
        pack = _pack_name(pack_dir)
        cursor = os.path.join(pack_dir, CURSOR_DIR)
        for sub in (RULES, COMMANDS, AGENTS):
            src_sub = os.path.join(cursor, sub)
            if not os.path.isdir(src_sub):
                continue
            for name in os.listdir(src_sub):
                src = os.path.join(src_sub, name)
                if os.path.isfile(src):
                    claim(os.path.join(CURSOR_DIR, sub, name), src, pack)
        meta = read_pack_yml(pack_dir)
        if meta.get("hooks_merge"):
            hooks_dir = os.path.join(cursor, HOOKS)
            if os.path.isdir(hooks_dir):
                for name in os.listdir(hooks_dir):
                    src = os.path.join(hooks_dir, name)
                    if os.path.isfile(src):
                        claim(os.path.join(CURSOR_DIR, HOOKS, name), src, pack)
        for skill in _skill_names_with_deps(repo_root, list(meta.get("skills") or [])):
            skill_root = os.path.join(repo_root, "skills", str(skill))
            for abs_src in _walk_files(skill_root):
                rel = os.path.relpath(abs_src, skill_root)
                if os.path.basename(rel) == "skill-deps.json":
                    continue
                claim(os.path.join(CURSOR_DIR, SKILLS, str(skill), rel), abs_src, pack)
    for name in PROJECT_TOOLS:
        src = os.path.join(repo_root, "tools", name)
        if os.path.isfile(src):
            claim(os.path.join(CURSOR_DIR, TOOLS_DIR, name), src, "_shared")
    if any(read_pack_yml(p).get("hooks_merge") for p in pack_dirs):
        for name in ("doctrine_enforcement.py", "doctrine_setup_gate.py"):
            src = os.path.join(repo_root, "cursor_hub", name)
            if os.path.isfile(src) and any(
                os.path.basename(p) == "engineering-doctrine" or read_pack_yml(p).get("name") == "engineering-doctrine"
                for p in pack_dirs
            ):
                claim(os.path.join(CURSOR_DIR, HOOKS, name), src, "engineering-doctrine")
    gitignore_src = os.path.join(
        repo_root, "packs", "cursor", "engineering-harness", ".cursor", "harness.gitignore"
    )
    if any(
        (read_pack_yml(p).get("name") or os.path.basename(p)) == "engineering-harness" for p in pack_dirs
    ) and os.path.isfile(gitignore_src):
        claim(os.path.join(CURSOR_DIR, "harness", ".gitignore"), gitignore_src, "engineering-harness")
    owners = {
        rel: (next(iter(packs)) if len(packs) == 1 else "_shared")
        for rel, packs in claims.items()
    }
    return sources, owners


def known_hub_relative_paths(repo_root: str) -> set[str]:
    """All artifact paths the current hub checkout can install."""
    packs_root = os.path.join(repo_root, "packs", "cursor")
    pack_dirs: list[str] = []
    if os.path.isdir(packs_root):
        for dirpath, dirnames, filenames in os.walk(packs_root):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            if "pack.yml" in filenames:
                pack_dirs.append(dirpath)
    sources = collect_hub_artifact_sources(repo_root, pack_dirs)
    # Include historical hub tool names that older installs may have copied.
    for name in PROJECT_TOOLS:
        sources.setdefault(posix_rel(os.path.join(CURSOR_DIR, TOOLS_DIR, name)), "")
    for name in HUB_HOOK_SCRIPTS:
        sources.setdefault(posix_rel(os.path.join(CURSOR_DIR, HOOKS, name)), "")
    return set(sources)


def migrate_manifest(
    target: str,
    manifest: dict[str, Any] | None,
    *,
    hub_root: str | None,
) -> dict[str, Any]:
    """Return a conservative ownership view. Ambiguous files are preserved."""
    if not manifest:
        return {
            "owned_files": {},
            "ambiguous": [],
            "legacy": False,
            "shared_config": {},
            "packs": [],
        }
    version = manifest.get("manifest_version")
    owned_in = manifest.get("owned_files") or {}
    if version not in LEGACY_MANIFEST_VERSIONS and version == 2:
        safe_owned: dict[str, dict[str, str]] = {}
        ambiguous: list[dict[str, str]] = []
        for rel, meta in owned_in.items():
            if resolve_owned_path(target, str(rel)) is None:
                ambiguous.append({"path": str(rel), "reason": "unsafe path"})
                continue
            safe_owned[posix_rel(str(rel))] = dict(meta or {})
        return {
            "owned_files": safe_owned,
            "ambiguous": list(manifest.get("ambiguous") or []) + ambiguous,
            "legacy": False,
            "shared_config": manifest.get("shared_config") or {},
            "packs": list(manifest.get("packs") or []),
        }

    known = known_hub_relative_paths(hub_root) if hub_root and os.path.isdir(hub_root) else set()
    hub_sources: dict[str, str] = {}
    if hub_root and os.path.isdir(hub_root):
        packs_root = os.path.join(hub_root, "packs", "cursor")
        pack_dirs: list[str] = []
        if os.path.isdir(packs_root):
            for dirpath, dirnames, filenames in os.walk(packs_root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                if "pack.yml" in filenames:
                    pack_dirs.append(dirpath)
        hub_sources = collect_hub_artifact_sources(hub_root, pack_dirs)
    owned: dict[str, dict[str, str]] = {}
    ambiguous = []
    for rel, meta in owned_in.items():
        rel_s = posix_rel(str(rel))
        if rel_s == ".cursor/hooks.json":
            ambiguous.append({"path": rel_s, "reason": "shared configuration; not a wholly owned file"})
            continue
        if not is_safe_relative_path(rel_s):
            ambiguous.append({"path": rel_s, "reason": "unsafe path in legacy manifest"})
            continue
        if known and rel_s not in known:
            ambiguous.append({"path": rel_s, "reason": "legacy manifest listed a path the hub does not ship"})
            continue
        if not known:
            ambiguous.append({"path": rel_s, "reason": "legacy ownership cannot be verified without hub_root"})
            continue
        abs_path = resolve_owned_path(target, rel_s)
        current = file_sha256(abs_path) if abs_path and os.path.isfile(abs_path) else None
        hub_src = hub_sources.get(rel_s)
        hub_hash = file_sha256(hub_src) if hub_src and os.path.isfile(hub_src) else None
        # Recover only when the current bytes match a file this hub still ships.
        # Recorded hashes from 0.8.0 are not trusted: that manifest scanned the
        # destination tree and could fingerprint unrelated project files.
        if current and hub_hash and current == hub_hash:
            owned[rel_s] = {"sha256": current, "legacy_recovered": "hash-matched-hub-source"}
        else:
            ambiguous.append(
                {
                    "path": rel_s,
                    "reason": "legacy ownership is ambiguous; file preserved",
                }
            )
    return {
        "owned_files": owned,
        "ambiguous": ambiguous,
        "legacy": True,
        "shared_config": {"hooks.json": {"hub_entries": True}},
        "packs": list(manifest.get("packs") or []),
    }


def classify_destination(
    target: str,
    rel: str,
    src: str,
    previous_owned: dict[str, dict[str, str]],
) -> str:
    dest_resolved = contained_path(target, rel, allow_missing=True, allow_dest_symlink=False)
    if dest_resolved is None:
        return "unsafe_destination"
    dest = dest_resolved
    src_hash = file_sha256(src)
    if not os.path.exists(dest):
        return "new"
    dest_hash = file_sha256(dest) if os.path.isfile(dest) else None
    if rel in previous_owned:
        expected = (previous_owned.get(rel) or {}).get("sha256")
        if dest_hash == expected:
            return "existing_unmodified_hub"
        return "locally_modified_hub"
    if dest_hash and src_hash and dest_hash == src_hash:
        return "conflict_identical"
    return "project_owned"


def plan_install(
    repo_root: str,
    target: str,
    pack_dirs: list[str],
    *,
    overwrite: bool,
) -> dict[str, Any]:
    previous_raw = load_manifest(target)
    migrated = migrate_manifest(target, previous_raw, hub_root=repo_root)
    previous_owned = migrated["owned_files"]
    sources = collect_hub_artifact_sources(repo_root, pack_dirs)
    operations: list[dict[str, str]] = []
    for rel, src in sorted(sources.items()):
        klass = classify_destination(target, rel, src, previous_owned)
        action = "skip"
        if klass == "new":
            action = "write"
        elif klass == "existing_unmodified_hub":
            action = "refresh" if overwrite else "keep"
        elif klass == "locally_modified_hub":
            action = "refresh" if overwrite else "preserve_modified"
        elif klass == "unsafe_destination":
            action = "reject"
        elif klass in {"project_owned", "conflict_identical"}:
            action = "conflict"
        operations.append(
            {
                "path": rel,
                "source": src,
                "classification": klass,
                "action": action,
            }
        )
    planned = {op["path"] for op in operations}
    obsolete = sorted(p for p in previous_owned if p not in planned)
    return {
        "operations": operations,
        "previous_owned": previous_owned,
        "ambiguous": migrated["ambiguous"],
        "legacy": migrated["legacy"],
        "obsolete": obsolete,
        "shared_hooks": True,
    }


def apply_plan_copies(target: str, plan: dict[str, Any], *, dry_run: bool) -> dict[str, Any]:
    written: list[str] = []
    kept: list[str] = []
    conflicts: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    modified: list[str] = []
    for op in plan["operations"]:
        rel = op["path"]
        dest = contained_path(target, rel, allow_missing=True, allow_dest_symlink=False)
        action = op["action"]
        if dest is None or action == "reject":
            skipped.append({"path": rel, "reason": "unsafe destination or symlink escape"})
            conflicts.append({"path": rel, "reason": "unsafe_destination"})
            continue
        if dry_run:
            print(f"[dry-run] {action}: {rel} ({op['classification']})")
            continue
        if action in {"write", "refresh"}:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            dest = contained_path(target, rel, allow_missing=True, allow_dest_symlink=False)
            if dest is None:
                skipped.append({"path": rel, "reason": "unsafe destination after mkdir"})
                conflicts.append({"path": rel, "reason": "unsafe_destination"})
                continue
            with open(op["source"], "rb") as src_f, open(dest, "wb") as dst_f:
                dst_f.write(src_f.read())
            if dest.endswith(".py") or dest.endswith(".sh"):
                try:
                    os.chmod(dest, os.stat(dest).st_mode | 0o111)
                except OSError:
                    pass
            written.append(rel)
        elif action == "keep":
            kept.append(rel)
        elif action == "preserve_modified":
            modified.append(rel)
            skipped.append({"path": rel, "reason": "locally modified hub-owned file"})
        elif action == "conflict":
            conflicts.append({"path": rel, "reason": op["classification"]})
            skipped.append({"path": rel, "reason": "existing project-owned or colliding file"})
    conflicted = {item["path"] for item in conflicts}
    owned_paths = sorted((set(written) | set(kept) | set(modified) | set(plan["previous_owned"])) - conflicted)
    # Drop previously owned files that disappeared and were not rewritten.
    owned_paths = [p for p in owned_paths if os.path.isfile(os.path.join(target, p)) or p in written]
    return {
        "written": written,
        "kept": kept,
        "conflicts": conflicts,
        "skipped": skipped,
        "modified": modified,
        "owned_paths": owned_paths,
    }


def merge_gitignore_operational(target: str, dry_run: bool) -> None:
    """Ensure generated harness state is ignored without ignoring verification.json."""
    path = os.path.join(target, CURSOR_DIR, "harness", ".gitignore")
    body = (
        "# Generated by cursor-hub. Project-owned verification.json is not ignored.\n"
        "tasks/\n"
        "runs/\n"
        "prompts/\n"
        "bindings.json\n"
        "active.json\n"
        "*.lock\n"
        "profile.json\n"
        "last_prompt.json\n"
        "last_stop.json\n"
    )
    if dry_run:
        print(f"[dry-run] would write {CURSOR_DIR}/harness/.gitignore")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)


def hub_hook_entries_from_packs(pack_dirs: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for pack_dir in pack_dirs:
        fragment = os.path.join(pack_dir, CURSOR_DIR, "hooks.fragment.json")
        if not os.path.isfile(fragment):
            continue
        try:
            with open(fragment, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            continue
        for event, items in (data.get("hooks") or {}).items():
            if not isinstance(items, list):
                continue
            for item in items:
                if isinstance(item, dict) and is_hub_owned_hook(item):
                    entries.append({"event": event, "command": item.get("command")})
    return entries
