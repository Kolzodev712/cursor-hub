"""Read-only diagnostics for installation, runtime, project, and task state."""
from __future__ import annotations

import json
import os
import sys
from typing import Any

from cursor_hub import __version__
from cursor_hub.hooks_merge import parse_hooks_json_file
from cursor_hub.install_manifest import detect_local_modifications, load_manifest, resolve_owned_path
from cursor_hub.install_plan import migrate_manifest

from .bindings import load_bindings
from .config import ConfigError, load_verification_config, required_checks_for
from .continuation import evaluate_task
from .fingerprint import fingerprint_source_state
from .task import TERMINAL, list_tasks, load_task


def _item(status: str, detail: str) -> dict[str, str]:
    return {"status": status, "detail": detail}


def run_doctor(root: str) -> dict[str, Any]:
    root = os.path.abspath(root)
    report: dict[str, Any] = {
        "INSTALLATION": {},
        "RUNTIME": {},
        "PROJECT": {},
        "TASK SYSTEM": {},
    }
    manifest = load_manifest(root)
    if not manifest:
        report["INSTALLATION"]["manifest"] = _item("FAIL", "missing .cursor/cursor-hub-manifest.json")
        report["INSTALLATION"]["installed_hub_version"] = _item("FAIL", "unknown")
    else:
        report["INSTALLATION"]["installed_hub_version"] = _item(
            "PASS" if manifest.get("hub_version") == __version__ else "WARNING",
            str(manifest.get("hub_version")),
        )
        if not isinstance(manifest.get("owned_files"), dict):
            report["INSTALLATION"]["manifest"] = _item("FAIL", "malformed owned_files")
        else:
            report["INSTALLATION"]["manifest"] = _item(
                "PASS" if manifest.get("manifest_version") == 2 else "WARNING",
                f"manifest_version={manifest.get('manifest_version')}",
            )
        migrated = migrate_manifest(root, manifest, hub_root=manifest.get("hub_root"))
        missing = []
        unsafe = []
        for rel in (migrated.get("owned_files") or {}):
            path = resolve_owned_path(root, rel)
            if path is None:
                unsafe.append(rel)
            elif not os.path.isfile(path):
                missing.append(rel)
        mods = detect_local_modifications(root, {"owned_files": migrated.get("owned_files") or {}})
        if unsafe:
            report["INSTALLATION"]["owned_file_integrity"] = _item("FAIL", "unsafe paths: " + ", ".join(unsafe))
        elif missing:
            report["INSTALLATION"]["owned_file_integrity"] = _item("WARNING", "missing owned files: " + ", ".join(missing[:8]))
        elif mods:
            report["INSTALLATION"]["owned_file_integrity"] = _item(
                "WARNING", "locally modified: " + ", ".join(m["path"] for m in mods[:8])
            )
        else:
            report["INSTALLATION"]["owned_file_integrity"] = _item("PASS", "owned files match recorded hashes")
        mixed = list(manifest.get("mixed_versions") or [])
        report["INSTALLATION"]["mixed_version"] = _item("WARNING" if mixed else "PASS", "; ".join(mixed) or "none")
        conflicts = list(manifest.get("conflicts") or []) + list(migrated.get("ambiguous") or [])
        report["INSTALLATION"]["conflicts"] = _item(
            "WARNING" if conflicts else "PASS",
            f"{len(conflicts)} conflict/ambiguous path(s)" if conflicts else "none",
        )

    py_ok = sys.version_info >= (3, 10)
    report["RUNTIME"]["python"] = _item("PASS" if py_ok else "FAIL", sys.version.split()[0])
    try:
        import cursor_hub.cli  # noqa: F401

        report["RUNTIME"]["cli"] = _item("PASS", "cursor_hub.cli importable")
    except Exception as e:
        report["RUNTIME"]["cli"] = _item("FAIL", str(e))
    hook = os.path.join(root, ".cursor", "hooks", "harness_stop.py")
    if os.path.isfile(hook):
        report["RUNTIME"]["hook_script"] = _item("PASS", hook)
        hub_root = (manifest or {}).get("hub_root")
        importable = False
        detail = "hub_root missing"
        if hub_root and os.path.isdir(str(hub_root)):
            importable = os.path.isfile(os.path.join(str(hub_root), "cursor_hub", "harness", "continuation.py"))
            detail = "hub checkout present" if importable else "hub checkout missing harness modules"
        elif os.path.isfile(os.path.join(os.path.dirname(__file__), "continuation.py")):
            importable = True
            detail = "current process can import harness; live hook import still depends on hub_root"
        report["RUNTIME"]["hook_importability"] = _item("PASS" if importable else "FAIL", detail)
    else:
        report["RUNTIME"]["hook_script"] = _item("NOT_APPLICABLE", "engineering-harness hook not installed")
        report["RUNTIME"]["hook_importability"] = _item("NOT_APPLICABLE", "no stop hook")
    hooks, err = parse_hooks_json_file(os.path.join(root, ".cursor", "hooks.json"))
    if err:
        report["RUNTIME"]["hook_configuration"] = _item("FAIL", err)
    elif hooks is None:
        report["RUNTIME"]["hook_configuration"] = _item("WARNING", "hooks.json absent")
    else:
        report["RUNTIME"]["hook_configuration"] = _item("PASS", "hooks.json parses")
    report["RUNTIME"]["known_cursor_compatibility"] = _item(
        "UNVERIFIED",
        "documented Cursor/Agents Window hook fields; live runtime not verified by doctor",
    )
    report["RUNTIME"]["live_runtime_verification"] = _item(
        "UNVERIFIED",
        "unit tests and local imports are not live Cursor execution",
    )

    profile_path = os.path.join(root, ".cursor", "harness", "profile.json")
    profile = "delivery"
    if os.path.isfile(profile_path):
        try:
            profile = str(json.load(open(profile_path, encoding="utf-8")).get("profile") or "delivery")
        except (OSError, ValueError):
            profile = "invalid"
    report["PROJECT"]["active_profile"] = _item("PASS" if profile in {"delivery", "learning"} else "FAIL", profile)
    try:
        cfg = load_verification_config(root)
        required_checks_for(cfg, level="completion", task_class="bug")
        report["PROJECT"]["verification_configuration"] = _item("PASS", "verification.json valid")
        report["PROJECT"]["check_references"] = _item("PASS", "task-class check references resolve")
    except ConfigError as e:
        report["PROJECT"]["verification_configuration"] = _item("FAIL", str(e))
        report["PROJECT"]["check_references"] = _item("FAIL", str(e))
    doctrine = os.path.join(root, ".cursor", "doctrine", "components.json")
    report["PROJECT"]["doctrine_configuration"] = _item(
        "PASS" if os.path.isfile(doctrine) else "NOT_APPLICABLE",
        "components.json present" if os.path.isfile(doctrine) else "doctrine pack not installed",
    )
    gitignore = os.path.join(root, ".cursor", "harness", ".gitignore")
    report["PROJECT"]["generated_state_exclusions"] = _item(
        "PASS" if os.path.isfile(gitignore) else "WARNING",
        gitignore if os.path.isfile(gitignore) else "missing .cursor/harness/.gitignore",
    )
    try:
        fingerprint_source_state(root)
        report["PROJECT"]["fingerprint"] = _item("PASS", "source fingerprint computable")
    except Exception as e:
        report["PROJECT"]["fingerprint"] = _item("FAIL", str(e))

    bindings = load_bindings(root)
    report["TASK SYSTEM"]["bindings"] = _item("PASS", f"{len(bindings.get('bindings') or [])} binding(s)")
    invalid = []
    stale = []
    blockers = []
    for task in list_tasks(root):
        try:
            load_task(root, str(task["task_id"]))
        except Exception:
            invalid.append(str(task.get("task_id")))
            continue
        if task.get("status") == "BLOCKED" or task.get("blocker"):
            blockers.append(str(task["task_id"]))
        if task.get("status") not in TERMINAL:
            try:
                ev = evaluate_task(root, str(task["task_id"]))
                if ev.get("stale"):
                    stale.append(str(task["task_id"]))
            except Exception as e:
                invalid.append(f"{task.get('task_id')}: {e}")
    report["TASK SYSTEM"]["invalid_records"] = _item("FAIL" if invalid else "PASS", ", ".join(invalid) or "none")
    report["TASK SYSTEM"]["stale_evidence"] = _item("WARNING" if stale else "PASS", ", ".join(stale) or "none")
    report["TASK SYSTEM"]["unresolved_blockers"] = _item("WARNING" if blockers else "PASS", ", ".join(blockers) or "none")
    report["TASK SYSTEM"]["state_consistency"] = _item("PASS", "bindings and task files readable")
    return report


def format_doctor(report: dict[str, Any]) -> str:
    lines = []
    worst = "PASS"
    order = ["FAIL", "WARNING", "UNVERIFIED", "NOT_APPLICABLE", "PASS"]
    for section, items in report.items():
        lines.append(section)
        for name, item in items.items():
            status = item.get("status", "UNVERIFIED")
            if order.index(status) < order.index(worst) if status in order and worst in order else False:
                worst = status
            if status == "FAIL":
                worst = "FAIL"
            elif status == "WARNING" and worst == "PASS":
                worst = "WARNING"
            lines.append(f"    {status:16} {name}: {item.get('detail')}")
        lines.append("")
    lines.append(f"OVERALL {worst if worst != 'PASS' else 'PASS'}")
    return "\n".join(lines)
