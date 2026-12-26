"""
Install logic for Cursor packs: find hub root, resolve packs, merge into target.
Used by both tools/install.py and the cursor-hub CLI.
"""
from __future__ import annotations

import json
import os
import shutil
import sys

from cursor_hub.hooks_merge import (
    load_hooks_json,
    merge_hooks_json,
    parse_hooks_json_file,
    write_hooks_json,
)
from cursor_hub.pack_yml import read_pack_yml

PACKS_ROOT = "packs"
SKILLS_ROOT = "skills"
CURSOR_DIR = ".cursor"
PACK_YML = "pack.yml"
RULES = "rules"
COMMANDS = "commands"
AGENTS = "agents"
HOOKS = "hooks"
TOOLS_DIR = "tools"
DESIGN_LOG_DIR = "design-log"
DOCTRINE_DIR = "doctrine"
SHARED_PACK = "_shared"
HOOKS_JSON = "hooks.json"
HOOKS_FRAGMENT = "hooks.fragment.json"
DOCTRINE_BOOTSTRAP = "doctrine-bootstrap"

# Only these subdirectories under a pack's `.cursor/` are merged into the target.
# `.cursor/design-log/` is NEVER merged from packs — project logs (`NNN-*.md`) must survive reinstalls.
# The installer only bootstraps an empty-ish directory + README.md (see ensure_design_log_dir).
# `.cursor/doctrine/` is bootstrapped once; project-owned doctrine files are never overwritten.
CURSOR_SUBDIRS_MERGED_FROM_PACKS = (RULES, COMMANDS, AGENTS)

ALL_RUST_PACKS = [
    "design-log",
    "engineering-harness",
    "rust-design-review",
    "rust-implementation",
    "rust-testing",
    "rust-bugfix",
    "rust-review",
    "rust-refactor",
    "documentation",
    "security",
]
ALL_PYTHON_PACKS = [
    "design-log",
    "engineering-harness",
    "python-design-review",
    "python-implementation",
    "python-testing",
    "python-bugfix",
    "python-review",
    "python-refactor",
    "documentation",
    "security",
]
ALL_JS_TS_PACKS = [
    "design-log",
    "engineering-harness",
    "js-ts-design-review",
    "js-ts-implementation",
    "js-ts-testing",
    "js-ts-bugfix",
    "js-ts-review",
    "js-ts-refactor",
    "documentation",
    "security",
]
ALL_TERRAFORM_PACKS = [
    "design-log",
    "engineering-harness",
    "terraform-design-review",
    "terraform-implementation",
    "terraform-testing",
    "terraform-bugfix",
    "terraform-review",
    "documentation",
    "security",
]
PROJECT_TOOLS = (
    "new_design_log.py",
    "validate_workflow_design_log.py",
)
LANGUAGE_PACK_SETS: dict[str, list[str]] = {
    "rust": ALL_RUST_PACKS,
    "python": ALL_PYTHON_PACKS,
    "js-ts": ALL_JS_TS_PACKS,
    "terraform": ALL_TERRAFORM_PACKS,
}

DESIGN_LOG_README = """# Design Log

Design decisions and implementation notes live here as `NNN-short-name.md`.
Create new entries from the project root:

    python .cursor/tools/new_design_log.py --slug <short-name>

Use `--dir` to target a different directory (e.g. another repo).
"""


def find_repo_root(start: str) -> str | None:
    """Walk up from start to find a directory containing packs/cursor/_shared."""
    current = os.path.abspath(start)
    while current and current != os.path.dirname(current):
        check = os.path.join(current, PACKS_ROOT, "cursor", SHARED_PACK)
        if os.path.isdir(check):
            return current
        current = os.path.dirname(current)
    return None


def get_hub_root(start: str | None = None) -> str | None:
    """Find cursor-hub root: optional start path, then cwd, then script/package location."""
    if start:
        root = find_repo_root(start)
        if root:
            return root
    root = find_repo_root(os.getcwd())
    if root:
        return root
    # Fallback: parent of this package (when running as cursor-hub CLI from repo)
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    candidate = os.path.normpath(os.path.join(pkg_dir, ".."))
    if os.path.isdir(os.path.join(candidate, PACKS_ROOT, "cursor", SHARED_PACK)):
        return candidate
    return None


def get_pack_dirs(repo_root: str, pack_names: list[str]) -> list[str]:
    """Resolve pack names to full paths by scanning for pack.yml files."""
    cursor_root = os.path.join(repo_root, PACKS_ROOT, "cursor")
    if not os.path.isdir(cursor_root):
        raise FileNotFoundError(f"Cursor packs root not found at {cursor_root}")

    index: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(cursor_root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".")]
        if PACK_YML not in filenames:
            continue
        pack_path = dirpath
        pack_name = os.path.basename(pack_path)
        pack_yml = os.path.join(pack_path, PACK_YML)
        explicit_name: str | None = None
        try:
            with open(pack_yml, "r", encoding="utf-8") as f:
                for raw in f:
                    line = raw.strip()
                    if line.startswith("name:") and ":" in line:
                        val = line.split(":", 1)[1].strip().strip("'\"")
                        if val:
                            explicit_name = val
                        break
        except OSError:
            pass
        key = explicit_name or pack_name
        index[key] = pack_path

    ordered = [SHARED_PACK] + [p for p in pack_names if p != SHARED_PACK]
    seen: set[str] = set()
    out: list[str] = []
    for name in ordered:
        if name in seen:
            continue
        if name not in index:
            raise FileNotFoundError(f"Pack not found: {name}")
        out.append(index[name])
        seen.add(name)
    return out


def merge_cursor_dir(src: str, dst: str, overwrite: bool, dry_run: bool) -> tuple[int, int, int]:
    """Copy rules, commands, and agents from src/.cursor/{rules,commands,agents} into dst.

    Never reads or writes dst .cursor/design-log/ — project design logs stay untouched.
    """
    src_cursor = os.path.join(src, CURSOR_DIR)
    r, c, a = 0, 0, 0
    if not os.path.isdir(src_cursor):
        return (r, c, a)
    for sub in CURSOR_SUBDIRS_MERGED_FROM_PACKS:
        src_sub = os.path.join(src_cursor, sub)
        if not os.path.isdir(src_sub):
            continue
        dst_sub = os.path.join(dst, CURSOR_DIR, sub)
        if dry_run:
            for name in os.listdir(src_sub):
                f = os.path.join(src_sub, name)
                if os.path.isfile(f):
                    print(f"[dry-run] would add {os.path.join(CURSOR_DIR, sub, name)}")
            continue
        os.makedirs(dst_sub, exist_ok=True)
        for name in os.listdir(src_sub):
            src_file = os.path.join(src_sub, name)
            if not os.path.isfile(src_file):
                continue
            dst_file = os.path.join(dst_sub, name)
            if overwrite or not os.path.exists(dst_file):
                shutil.copy2(src_file, dst_file)
                if sub == RULES:
                    r += 1
                elif sub == COMMANDS:
                    c += 1
                else:
                    a += 1
    return (r, c, a)


def merge_hooks_dir(
    src_pack: str,
    target: str,
    overwrite: bool,
    dry_run: bool,
) -> int:
    """Copy pack `.cursor/hooks/` scripts into target; return count added/refreshed."""
    src_hooks = os.path.join(src_pack, CURSOR_DIR, HOOKS)
    if not os.path.isdir(src_hooks):
        return 0
    dst_hooks = os.path.join(target, CURSOR_DIR, HOOKS)
    n = 0
    for name in os.listdir(src_hooks):
        src_file = os.path.join(src_hooks, name)
        if not os.path.isfile(src_file):
            continue
        dst_file = os.path.join(dst_hooks, name)
        if dry_run:
            print(f"[dry-run] would add {os.path.join(CURSOR_DIR, HOOKS, name)}")
            n += 1
            continue
        os.makedirs(dst_hooks, exist_ok=True)
        if overwrite or not os.path.exists(dst_file):
            shutil.copy2(src_file, dst_file)
            if name.endswith(".py") or name.endswith(".sh"):
                try:
                    os.chmod(dst_file, os.stat(dst_file).st_mode | 0o111)
                except OSError:
                    pass
            n += 1
    return n


def merge_hooks_json_from_pack(
    pack_dir: str,
    target: str,
    dry_run: bool,
) -> tuple[bool, str | None]:
    """Merge hooks fragment into target hooks.json. Returns (merged, error)."""
    cursor = os.path.join(pack_dir, CURSOR_DIR)
    fragment_path = os.path.join(cursor, HOOKS_FRAGMENT)
    if not os.path.isfile(fragment_path):
        fragment_path = os.path.join(cursor, HOOKS_JSON)
    if not os.path.isfile(fragment_path):
        return False, None
    try:
        with open(fragment_path, "r", encoding="utf-8") as f:
            fragment = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return False, f"Pack hooks fragment invalid: {e}"
    if not isinstance(fragment, dict):
        return False, "Pack hooks fragment must be a JSON object"
    dst = os.path.join(target, CURSOR_DIR, HOOKS_JSON)
    existing, hooks_err = parse_hooks_json_file(dst)
    if hooks_err:
        return False, hooks_err
    merged = merge_hooks_json(existing, fragment)
    write_hooks_json(dst, merged, dry_run)
    return True, None


def copy_skill_tree(
    repo_root: str,
    skill_name: str,
    target: str,
    overwrite: bool,
    dry_run: bool,
    *,
    _installing: set[str] | None = None,
) -> tuple[int, list[str]]:
    """Install skill and nested skill dependencies from skills/<name>/skill-deps.json."""
    installing = _installing if _installing is not None else set()
    if skill_name in installing:
        return 0, []
    installing.add(skill_name)
    src = os.path.join(repo_root, SKILLS_ROOT, skill_name)
    if not os.path.isdir(src):
        raise FileNotFoundError(f"Skill not found: {skill_name} (expected {src})")
    deps: list[str] = []
    deps_file = os.path.join(src, "skill-deps.json")
    if os.path.isfile(deps_file):
        try:
            with open(deps_file, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, list):
                deps = [str(x) for x in raw]
            elif isinstance(raw, dict) and isinstance(raw.get("dependencies"), list):
                deps = [str(x) for x in raw["dependencies"]]
        except (OSError, json.JSONDecodeError):
            pass
    total = 0
    for dep in deps:
        n, _ = copy_skill_tree(repo_root, dep, target, overwrite, dry_run, _installing=installing)
        total += n
    dst = os.path.join(target, CURSOR_DIR, "skills", skill_name)
    if dry_run:
        print(f"[dry-run] would merge skill {skill_name} -> {os.path.join(CURSOR_DIR, 'skills', skill_name)}/")
        return total + 1, deps
    os.makedirs(dst, exist_ok=True)
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "__pycache__"]
        rel = os.path.relpath(dirpath, src)
        for fname in filenames:
            if fname == "skill-deps.json":
                continue
            src_file = os.path.join(dirpath, fname)
            rel_dir = rel if rel != "." else ""
            dst_dir = os.path.join(dst, rel_dir) if rel_dir else dst
            os.makedirs(dst_dir, exist_ok=True)
            dst_file = os.path.join(dst_dir, fname)
            if overwrite or not os.path.exists(dst_file):
                shutil.copy2(src_file, dst_file)
                total += 1
    return total, deps


def collect_skill_names(repo_root: str, pack_dirs: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for pack_dir in pack_dirs:
        meta = read_pack_yml(pack_dir)
        for name in meta.get("skills") or []:
            if name not in seen:
                seen.add(name)
                ordered.append(name)
    return ordered


def bootstrap_doctrine(pack_dir: str, target: str, dry_run: bool) -> int:
    """Copy doctrine-bootstrap/* into .cursor/doctrine/ only when target file is absent."""
    src = os.path.join(pack_dir, DOCTRINE_BOOTSTRAP)
    if not os.path.isdir(src):
        return 0
    dst_root = os.path.join(target, CURSOR_DIR, DOCTRINE_DIR)
    n = 0
    for dirpath, _, filenames in os.walk(src):
        rel = os.path.relpath(dirpath, src)
        for fname in filenames:
            src_file = os.path.join(dirpath, fname)
            rel_dir = rel if rel != "." else ""
            dst_dir = os.path.join(dst_root, rel_dir) if rel_dir else dst_root
            dst_file = os.path.join(dst_dir, fname)
            if os.path.exists(dst_file):
                continue
            if dry_run:
                print(f"[dry-run] would bootstrap {os.path.join(CURSOR_DIR, DOCTRINE_DIR, rel_dir, fname)}")
                n += 1
                continue
            os.makedirs(dst_dir, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            n += 1
    return n


def sync_hub_doctrine_hook(repo_root: str, target: str, overwrite: bool, dry_run: bool) -> None:
    """Refresh hub-owned doctrine hook scripts when engineering-doctrine hooks are installed."""
    hook_files = ("doctrine_enforcement.py", "doctrine_setup_gate.py")
    for name in hook_files:
        src = os.path.join(repo_root, "cursor_hub", name)
        dst = os.path.join(target, CURSOR_DIR, HOOKS, name)
        if not os.path.isfile(src):
            continue
        if dry_run:
            print(f"[dry-run] would sync {os.path.join(CURSOR_DIR, HOOKS, name)} from hub")
            continue
        if overwrite or not os.path.exists(dst):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            if name.endswith(".py"):
                try:
                    os.chmod(dst, os.stat(dst).st_mode | 0o111)
                except OSError:
                    pass


def read_pack_version(pack_dir: str) -> str | None:
    """Read version from pack.yml if present."""
    path = os.path.join(pack_dir, PACK_YML)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line.startswith("version:") and ":" in line:
                    val = line.split(":", 1)[1].strip().strip("'\"")
                    return val if val else None
    except OSError:
        pass
    return None


def copy_tools(repo_root: str, target: str, dry_run: bool) -> None:
    """Merge project-facing hub tools into target/.cursor/tools/.

    Hub-only validators, the installer wrapper, and TTY helpers stay in the hub checkout.
    """
    src = os.path.join(repo_root, "tools")
    dst = os.path.join(target, CURSOR_DIR, TOOLS_DIR)
    if not os.path.isdir(src):
        return
    if dry_run:
        print(f"[dry-run] would merge project tools into {CURSOR_DIR}/{TOOLS_DIR}/")
        return
    os.makedirs(dst, exist_ok=True)
    for name in PROJECT_TOOLS:
        src_file = os.path.join(src, name)
        if not os.path.isfile(src_file):
            continue
        dst_file = os.path.join(dst, name)
        shutil.copy2(src_file, dst_file)
    print(f"  Merged tools into {CURSOR_DIR}/{TOOLS_DIR}/ (run from project root: python {CURSOR_DIR}/{TOOLS_DIR}/new_design_log.py --slug <name>).")


def detect_install_collisions(pack_dirs: list[str]) -> list[str]:
    """Detect same-named agents/commands/rules shipped by more than one pack in this install."""
    seen: dict[str, str] = {}
    errors: list[str] = []
    for pack_dir in pack_dirs:
        pack_name = os.path.basename(pack_dir)
        cursor = os.path.join(pack_dir, CURSOR_DIR)
        for sub in CURSOR_SUBDIRS_MERGED_FROM_PACKS:
            src_sub = os.path.join(cursor, sub)
            if not os.path.isdir(src_sub):
                continue
            for name in os.listdir(src_sub):
                key = f"{sub}/{name}"
                if key in seen and seen[key] != pack_name:
                    errors.append(f"{key} shipped by both {seen[key]} and {pack_name}")
                else:
                    seen[key] = pack_name
    return errors


GITIGNORE_MARK_BEGIN = "# BEGIN cursor-hub harness operational state"
GITIGNORE_MARK_END = "# END cursor-hub harness operational state"
GITIGNORE_BLOCK = "\n".join(
    [
        GITIGNORE_MARK_BEGIN,
        ".cursor/harness/tasks/",
        ".cursor/harness/runs/",
        ".cursor/harness/bindings.json",
        ".cursor/harness/active.json",
        ".cursor/harness/profile.json",
        ".cursor/harness/*.lock",
        ".cursor/harness/last_prompt.json",
        GITIGNORE_MARK_END,
        "",
    ]
)


def merge_project_gitignore(target: str, dry_run: bool) -> None:
    """Add hub operational-state ignores without claiming ownership of .gitignore."""
    path = os.path.join(target, ".gitignore")
    existing = ""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            existing = f.read()
    if GITIGNORE_MARK_BEGIN in existing:
        return
    if dry_run:
        print("[dry-run] would merge harness operational ignores into .gitignore")
        return
    prefix = existing if not existing or existing.endswith("\n") else existing + "\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(prefix + GITIGNORE_BLOCK)


def ensure_design_log_dir(target: str, dry_run: bool, *, refresh_readme: bool = False) -> None:
    """Bootstrap target/.cursor/design-log/ without touching numbered logs or other *.md entries.

    - Creates the directory when missing.
    - Writes README.md only if it is absent, unless refresh_readme=True (explicit opt-in overwrite).
    - Never deletes, renames, or overwrites ``NNN-*.md`` (or any non-README file) — those are owned by the project.
    """
    log_dir = os.path.join(target, CURSOR_DIR, DESIGN_LOG_DIR)
    readme = os.path.join(log_dir, "README.md")
    need_readme = refresh_readme or not os.path.isfile(readme)
    if not need_readme:
        return
    if dry_run:
        action = "refresh" if refresh_readme and os.path.isfile(readme) else "create"
        print(f"[dry-run] would {action} {CURSOR_DIR}/{DESIGN_LOG_DIR}/README.md (numbered logs unaffected)")
        return
    os.makedirs(log_dir, exist_ok=True)
    with open(readme, "w", encoding="utf-8") as f:
        f.write(DESIGN_LOG_README)


def run_install(
    repo_root: str,
    target: str,
    pack_names: list[str],
    *,
    overwrite: bool = False,
    dry_run: bool = False,
    refresh_design_log_readme: bool = False,
) -> int:
    """
    Install the given packs from repo_root into target.
    Returns 0 on success, 1 on error.

    Rules/commands/agents merge from packs; ``--overwrite`` affects only those files.
    Project design logs live under `.cursor/design-log/` and are never deleted or synced from hub packs.
    """
    repo_root = os.path.normpath(os.path.abspath(repo_root))
    target = os.path.normpath(os.path.abspath(target))

    if target == repo_root or target.startswith(repo_root + os.sep):
        print("Error: Target is inside the hub repo.", file=sys.stderr)
        print(f"  Target: {target}", file=sys.stderr)
        print(f"  Hub:    {repo_root}", file=sys.stderr)
        print("  Use a target outside the hub (e.g. ../my-project).", file=sys.stderr)
        return 1

    try:
        pack_dirs = get_pack_dirs(repo_root, pack_names)
    except FileNotFoundError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1

    collisions = detect_install_collisions(pack_dirs)
    if collisions:
        print("Error: pack filename collisions would silently overwrite installed files:", file=sys.stderr)
        for item in collisions:
            print(f"  {item}", file=sys.stderr)
        return 1

    print(f"Target: {target}")

    if not dry_run:
        os.makedirs(os.path.join(target, CURSOR_DIR), exist_ok=True)

    from cursor_hub.install_plan import apply_plan_copies, hub_hook_entries_from_packs, plan_install
    from cursor_hub import __version__ as hub_version

    plan = plan_install(repo_root, target, pack_dirs, overwrite=overwrite)
    if dry_run:
        print("Installation plan:")
        for op in plan["operations"]:
            print(f"  {op['action']}: {op['path']} ({op['classification']})")
        if plan["obsolete"]:
            print("  obsolete hub-owned artifacts:")
            for rel in plan["obsolete"]:
                print(f"    {rel}")
        if plan["ambiguous"]:
            print("  ambiguous ownership (preserved):")
            for item in plan["ambiguous"]:
                print(f"    {item.get('path')}: {item.get('reason')}")

    applied = apply_plan_copies(target, plan, dry_run=dry_run)
    total_r = sum(1 for p in applied["written"] if "/rules/" in p)
    total_c = sum(1 for p in applied["written"] if "/commands/" in p)
    total_a = sum(1 for p in applied["written"] if "/agents/" in p)
    total_skills = sum(1 for p in applied["written"] if "/skills/" in p)
    total_hooks = sum(1 for p in applied["written"] if "/hooks/" in p and p.endswith(".py"))
    hooks_json_merged = False
    for pack_dir in pack_dirs:
        meta = read_pack_yml(pack_dir)
        if meta.get("hooks_merge"):
            merged_ok, hooks_merge_err = merge_hooks_json_from_pack(pack_dir, target, dry_run)
            if hooks_merge_err:
                print(f"ERROR: {hooks_merge_err}", file=sys.stderr)
                print(
                    "Fix or rename the existing hooks.json before reinstalling hook-bearing packs.",
                    file=sys.stderr,
                )
                return 1
            if merged_ok:
                hooks_json_merged = True
            bootstrap_doctrine(pack_dir, target, dry_run)

    ensure_design_log_dir(target, dry_run, refresh_readme=refresh_design_log_readme)
    if dry_run:
        merge_project_gitignore(target, dry_run=True)

    if not dry_run:
        from cursor_hub.install_manifest import collect_owned_files, write_manifest

        versions = {}
        resolved_names = []
        previous_packs = list((plan.get("previous_owned") and []) or [])
        previous_manifest_packs = []
        from cursor_hub.install_manifest import load_manifest as _load_manifest

        previous_manifest = _load_manifest(target) or {}
        previous_manifest_packs = list(previous_manifest.get("packs") or [])
        previous_versions = dict(previous_manifest.get("component_versions") or {})
        for pack_dir in pack_dirs:
            meta = read_pack_yml(pack_dir)
            name = str(meta.get("name") or os.path.basename(pack_dir))
            resolved_names.append(name)
            ver = read_pack_version(pack_dir)
            if ver:
                versions[name] = ver
        merged_packs = []
        for name in previous_manifest_packs + resolved_names:
            if name not in merged_packs:
                merged_packs.append(name)
        installed_versions = dict(previous_versions)
        installed_versions.update(versions)
        profiles = ["delivery"]
        if "learning" in merged_packs or "learning" in pack_names:
            profiles.append("learning")
        owned = collect_owned_files(target, applied["owned_paths"])
        mixed = []
        prev_ver = previous_manifest.get("hub_version")
        if prev_ver and prev_ver != hub_version:
            mixed.append(f"previous hub_version {prev_ver} upgraded to {hub_version}")
        write_manifest(
            target,
            hub_version=hub_version,
            packs=merged_packs,
            pack_versions=installed_versions,
            requested_pack_versions=versions,
            profiles=profiles,
            owned_files=owned,
            conflicts=applied["conflicts"],
            skipped=applied["skipped"],
            ambiguous=plan["ambiguous"],
            obsolete=plan["obsolete"],
            mixed_versions=mixed,
            hub_root=repo_root,
            shared_config={
                "hooks.json": {
                    "ownership": "shared",
                    "hub_entries": hub_hook_entries_from_packs(pack_dirs),
                }
            },
        )
        if applied["conflicts"]:
            print("Conflicts (project-owned files preserved):")
            for item in applied["conflicts"]:
                print(f"  {item['path']}: {item['reason']}")
        merge_project_gitignore(target, dry_run=False)
        _ = previous_packs

    if dry_run:
        print("Dry run complete. No files written.")
    else:
        print(f"Installed into: {target}")
        print(f"  Packs: _shared, {', '.join(pack_names)}")
        versions = []
        for pack_dir in pack_dirs:
            pack_name = os.path.basename(pack_dir)
            ver = read_pack_version(pack_dir)
            if ver:
                versions.append(f"{pack_name}={ver}")
        if versions:
            print(f"  Versions: {' '.join(versions)}")
        if total_r or total_c or total_a:
            print(f"  Added: {total_r} rules, {total_c} commands, {total_a} agents")
        else:
            print("  (No new files; target already had these. Use --overwrite to replace.)")
        if total_skills:
            print(f"  Skills: {total_skills} file(s) installed/updated under {CURSOR_DIR}/skills/")
        if total_hooks or hooks_json_merged:
            print(
                f"  Hooks: {total_hooks} script(s); hooks.json merged={hooks_json_merged}. "
                f"Project {CURSOR_DIR}/{DOCTRINE_DIR}/ is bootstrap-only (never overwritten on reinstall)."
            )
        readme_note = " (README refreshed from hub)" if refresh_design_log_readme else ""
        print(
            f"  {CURSOR_DIR}/{DESIGN_LOG_DIR}/: README created if absent{readme_note}; "
            "numbered logs (NNN-*.md) and other markdown never modified by installer."
        )
        cursor_dir = os.path.join(target, CURSOR_DIR)
        if os.path.isdir(cursor_dir):
            for sub in (RULES, COMMANDS, AGENTS, DESIGN_LOG_DIR, TOOLS_DIR, HOOKS, DOCTRINE_DIR, "skills"):
                subpath = os.path.join(cursor_dir, sub)
                if os.path.isdir(subpath):
                    n = len([f for f in os.listdir(subpath) if os.path.isfile(os.path.join(subpath, f))])
                    print(f"  -> {os.path.join(target, CURSOR_DIR, sub)} ({n} files)")

    from cursor_hub.doctrine.install_integration import post_install_doctrine_setup

    return post_install_doctrine_setup(target, pack_names, dry_run=dry_run)


def expand_pack_names(
    pack_names: list[str],
    lang: list[str] | None,
) -> list[str]:
    """Expand 'all', language keys (rust, python, …), and --lang into full pack lists."""
    expanded: list[str] = []
    langs = list(lang) if lang else []
    lang_keys_from_flags = set(langs)

    for l in langs:
        packs_for_lang = LANGUAGE_PACK_SETS.get(l)
        if not packs_for_lang:
            known = ", ".join(sorted(LANGUAGE_PACK_SETS))
            print(f"Warning: unknown language '{l}' (known: {known})", file=sys.stderr)
            continue
        expanded.extend(packs_for_lang)

    for p in pack_names:
        if p == "all":
            if langs:
                # Full sets already added from each --lang; do not duplicate.
                continue
            expanded.extend(ALL_RUST_PACKS)
        elif p in LANGUAGE_PACK_SETS:
            # Avoid duplicating a language bundle already supplied via --lang.
            if p not in lang_keys_from_flags:
                expanded.extend(LANGUAGE_PACK_SETS[p])
        else:
            expanded.append(p)
    seen: set[str] = set()
    return [x for x in expanded if x not in seen and not seen.add(x)]
