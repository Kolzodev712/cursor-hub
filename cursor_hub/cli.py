"""
cursor-hub CLI: install Cursor packs into a project.

Usage:
  cursor-hub install [options] [packs...] [target]
  cursor-hub install --lang rust all .
  cursor-hub install --lang python all ../my-project
"""
from __future__ import annotations

import argparse
import os
import sys

from . import installer
from cursor_hub.doctrine.setup import run_setup
from cursor_hub.doctrine.setup_io import ConsoleIO
from cursor_hub.doctrine.validate import (
    format_validation_report,
    validate_doctrine_setup,
)


def _get_hub_root() -> str | None:
    """Hub root: from cwd, then from parent of this package (repo root when run as CLI)."""
    root = installer.get_hub_root()
    if root:
        return root
    pkg_dir = os.path.dirname(os.path.abspath(__file__))
    return installer.get_hub_root(os.path.normpath(os.path.join(pkg_dir, "..")))


def _is_known_pack(name: str) -> bool:
    """Recognize opt-in/new packs through the installer's manifest index."""
    root = _get_hub_root()
    if root is None:
        return False
    try:
        installer.get_pack_dirs(root, [name])
    except FileNotFoundError:
        return False
    return True


def cmd_doctrine_setup(args: argparse.Namespace) -> int:
    target = os.path.abspath(args.target)
    return run_setup(
        target,
        ConsoleIO(),
        review=args.review,
        review_unknowns=args.review_unknowns,
    )


def cmd_doctrine_status(args: argparse.Namespace) -> int:
    target = os.path.abspath(args.target)
    result = validate_doctrine_setup(target)
    lines = [
        "Engineering Doctrine",
        "",
        f"Installed: {'yes' if os.path.isfile(os.path.join(target, '.cursor', 'rules', 'engineering-doctrine-ambient.mdc')) else 'no'}",
        "",
        f"Setup status:\n{result.status}",
        "",
        f"Schema: 2",
        "",
        "Sections:",
    ]
    for name, st in result.sections.items():
        mark = "✓" if st == "complete" else "✗"
        lines.append(f"{mark} {name}")
    lines.append(f"\nUnknown facts:\n{result.unknown_count}")
    if result.ok_for_install and result.unknown_count:
        lines.append("\nSuggested next command:\ncursor-hub doctrine setup --review-unknowns .")
    elif not result.ok_for_install:
        lines.append("\nSuggested next command:\ncursor-hub doctrine setup .")
    print("\n".join(lines))
    return 0


def cmd_doctrine_validate(args: argparse.Namespace) -> int:
    target = os.path.abspath(args.target)
    result = validate_doctrine_setup(target)
    print(format_validation_report(target, result))
    return result.exit_code


def cmd_uninstall(args: argparse.Namespace) -> int:
    from cursor_hub.hooks_merge import is_hub_owned_hook, parse_hooks_json_file, write_hooks_json
    from cursor_hub.install_manifest import (
        detect_local_modifications,
        load_manifest,
        manifest_path,
        resolve_owned_path,
    )
    from cursor_hub.install_plan import migrate_manifest

    target = os.path.abspath(args.target)
    raw = load_manifest(target)
    if not raw:
        print("No .cursor/cursor-hub-manifest.json found; nothing to uninstall.", file=sys.stderr)
        return 1
    if not isinstance(raw.get("owned_files"), dict):
        print("Manifest is malformed; refusing to delete files.", file=sys.stderr)
        return 1
    from cursor_hub.installer import get_hub_root

    migrated = migrate_manifest(target, raw, hub_root=raw.get("hub_root") or get_hub_root())
    owned = migrated["owned_files"]
    mods = detect_local_modifications(target, {"owned_files": owned})
    modified = {m["path"] for m in mods}
    removed = 0
    skipped = 0
    unsafe = 0
    for rel in sorted(owned):
        path = resolve_owned_path(target, rel)
        if path is None:
            print(f"skip unsafe manifest path: {rel}")
            unsafe += 1
            continue
        if rel in modified:
            print(f"skip locally modified: {rel}")
            skipped += 1
            continue
        if args.dry_run:
            print(f"[dry-run] would remove {rel}")
            removed += 1
            continue
        if os.path.isfile(path) and not os.path.islink(path):
            os.remove(path)
            removed += 1
        elif os.path.islink(path):
            print(f"skip symlink: {rel}")
            skipped += 1
    hooks_path = os.path.join(target, ".cursor", "hooks.json")
    existing, err = parse_hooks_json_file(hooks_path)
    if err:
        print(f"hooks.json left unchanged: {err}")
    elif existing:
        hooks = existing.get("hooks") or {}
        changed = False
        for event, entries in list(hooks.items()):
            if not isinstance(entries, list):
                continue
            kept = [e for e in entries if not (isinstance(e, dict) and is_hub_owned_hook(e))]
            if kept != entries:
                changed = True
            if kept:
                hooks[event] = kept
            else:
                hooks.pop(event, None)
        if changed:
            if args.dry_run:
                print("[dry-run] would remove hub-owned hook entries from hooks.json")
            else:
                if hooks:
                    existing["hooks"] = hooks
                    write_hooks_json(hooks_path, existing, dry_run=False)
                elif os.path.isfile(hooks_path):
                    os.remove(hooks_path)
    from cursor_hub.installer import GITIGNORE_MARK_BEGIN, GITIGNORE_MARK_END

    gitignore = os.path.join(target, ".gitignore")
    if os.path.isfile(gitignore):
        with open(gitignore, encoding="utf-8") as f:
            body = f.read()
        if GITIGNORE_MARK_BEGIN in body and GITIGNORE_MARK_END in body:
            start = body.index(GITIGNORE_MARK_BEGIN)
            end = body.index(GITIGNORE_MARK_END) + len(GITIGNORE_MARK_END)
            updated = (body[:start] + body[end:]).replace("\n\n\n", "\n\n")
            if args.dry_run:
                print("[dry-run] would remove hub harness ignore block from .gitignore")
            else:
                with open(gitignore, "w", encoding="utf-8") as f:
                    f.write(updated.lstrip("\n") if updated.strip() else "")
    for item in migrated.get("ambiguous") or []:
        print(f"preserved ambiguous path: {item.get('path')} ({item.get('reason')})")
    if not args.dry_run and skipped == 0 and unsafe == 0 and not migrated.get("ambiguous"):
        mpath = manifest_path(target)
        if os.path.isfile(mpath):
            os.remove(mpath)
    elif not args.dry_run:
        print("Manifest retained because some owned, modified, or ambiguous paths remain.")
    print(
        f"Uninstall complete: removed={removed} skipped_modified={skipped} "
        f"unsafe={unsafe} ambiguous={len(migrated.get('ambiguous') or [])}"
    )
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    target = args.target
    pack_names = installer.expand_pack_names(args.packs, args.lang)
    repo_root = _get_hub_root()
    if not repo_root:
        print(
            "Error: Could not find cursor-hub pack source (directory containing packs/cursor/_shared).",
            file=sys.stderr,
        )
        print(
            "  Install merges rules from this repository; run from a hub clone or use "
            "`pip install -e .` at the hub root. A standalone wheel without bundled packs "
            "cannot install commands and rules.",
            file=sys.stderr,
        )
        return 1
    return installer.run_install(
        repo_root,
        target,
        pack_names,
        overwrite=args.overwrite,
        dry_run=args.dry_run,
        refresh_design_log_readme=args.refresh_design_log_readme,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="cursor-hub",
        description="Install Cursor packs (rules, commands, agents) into a project.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True, help="Command")
    from cursor_hub.orchestration.cli import configure_parser
    configure_parser(subparsers)
    from cursor_hub.harness.cli import configure_parser as configure_harness_parser
    configure_harness_parser(subparsers)

    # install
    install_parser = subparsers.add_parser("install", help="Install packs into a target directory")
    install_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print what would be done without writing",
    )
    install_parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Refresh previously hub-owned files, including locally modified hub copies. Does not replace project-owned files.",
    )
    install_parser.add_argument(
        "--refresh-design-log-readme",
        action="store_true",
        help="Overwrite .cursor/design-log/README.md with the hub template; never touches NNN-*.md or other logs.",
    )
    install_parser.add_argument(
        "--target",
        "-t",
        metavar="DIR",
        help="Target project directory (default: current directory if no packs/target given)",
    )
    install_parser.add_argument(
        "--lang",
        "-l",
        metavar="LANG",
        action="append",
        help="Language shortcut (rust, python, js-ts, terraform). May be repeated.",
    )
    install_parser.add_argument(
        "packs",
        nargs="*",
        help="Pack name(s), language shorthand (rust/python/js-ts/terraform), or 'all' (default Rust set if no --lang). "
        "With --lang, positional 'all' is optional. If target is omitted, last arg is used as target.",
    )
    install_parser.set_defaults(func=cmd_install)

    doctrine_parser = subparsers.add_parser(
        "doctrine",
        help="Engineering doctrine repository setup and validation",
    )
    doctrine_sub = doctrine_parser.add_subparsers(dest="doctrine_cmd", required=True)

    def _doctrine_target(p: argparse.ArgumentParser) -> None:
        p.add_argument(
            "target",
            nargs="?",
            default=".",
            help="Project directory (default: current directory)",
        )

    setup_p = doctrine_sub.add_parser(
        "setup",
        help="Run or resume guided repository doctrine setup",
    )
    _doctrine_target(setup_p)
    setup_p.add_argument(
        "--review",
        action="store_true",
        help="Review or edit existing setup section-by-section",
    )
    setup_p.add_argument(
        "--review-unknowns",
        action="store_true",
        help="Review fields explicitly marked UNKNOWN",
    )
    setup_p.set_defaults(func=cmd_doctrine_setup)

    status_p = doctrine_sub.add_parser("status", help="Show doctrine setup status (read-only)")
    _doctrine_target(status_p)
    status_p.set_defaults(func=cmd_doctrine_status)

    validate_p = doctrine_sub.add_parser("validate", help="Validate doctrine setup files")
    _doctrine_target(validate_p)
    validate_p.set_defaults(func=cmd_doctrine_validate)

    uninstall_parser = subparsers.add_parser(
        "uninstall",
        help="Remove unmodified hub-owned files recorded in the installation manifest",
    )
    uninstall_parser.add_argument("target", nargs="?", default=".")
    uninstall_parser.add_argument("--dry-run", action="store_true")
    uninstall_parser.set_defaults(func=cmd_uninstall)

    parsed = parser.parse_args()

    # Resolve target for install: --target, or last positional if multiple, or cwd
    if parsed.command == "install":
        packs = parsed.packs
        if parsed.target is not None:
            parsed.target = os.path.abspath(parsed.target)
        elif len(packs) == 0:
            parsed.target = os.path.abspath(os.getcwd())
            parsed.packs = ["all"]
        elif len(packs) == 1:
            # Discover new packs while retaining the legacy pack/path interpretation.
            one = packs[0]
            if (
                one == "all"
                or one in installer.LANGUAGE_PACK_SETS
                or _is_known_pack(one)
                or one.startswith(
                    (
                        "rust-",
                        "python-",
                        "js-ts-",
                        "terraform-",
                        "design-log",
                        "documentation",
                        "security",
                        "engineering-doctrine",
                        "engineering-harness",
                        "learning",
                        "fault-first",
                        "system-orchestration",
                    )
                )
            ):
                parsed.target = os.path.abspath(os.getcwd())
            else:
                parsed.target = os.path.abspath(one)
                parsed.packs = ["all"]
        else:
            parsed.target = os.path.abspath(packs[-1])
            parsed.packs = packs[:-1]

    return parsed.func(parsed)


if __name__ == "__main__":
    sys.exit(main())
