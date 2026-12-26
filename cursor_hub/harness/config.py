"""Project-owned verification configuration."""
from __future__ import annotations

import json
import os
from typing import Any

CONFIG_REL = os.path.join(".cursor", "harness", "verification.json")
CONFIG_VERSION = 1
MUTATING_FLAGS = ("--fix", "--allow-dirty")


class ConfigError(ValueError):
    pass


def config_path(root: str) -> str:
    return os.path.join(os.path.abspath(root), CONFIG_REL)


def load_verification_config(root: str) -> dict[str, Any]:
    path = config_path(root)
    if not os.path.isfile(path):
        raise ConfigError(
            "Missing .cursor/harness/verification.json. "
            "Create project-owned verification commands; the harness will not invent them. "
            "Run: cursor-hub verify init"
        )
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"Invalid verification config: {e}") from e
    return validate_verification_config(data)


def validate_verification_config(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ConfigError("verification config must be a JSON object")
    version = data.get("version")
    if version != CONFIG_VERSION:
        raise ConfigError(f"unsupported verification config version: {version!r}")
    checks = data.get("checks")
    if not isinstance(checks, dict) or not checks:
        raise ConfigError("verification config.checks must be a non-empty object")
    for check_id, spec in checks.items():
        if not isinstance(check_id, str) or not check_id.strip():
            raise ConfigError("check identifiers must be non-empty strings")
        if not isinstance(spec, dict):
            raise ConfigError(f"check {check_id}: spec must be an object")
        argv = spec.get("argv")
        if not isinstance(argv, list) or not argv or not all(isinstance(x, str) and x for x in argv):
            raise ConfigError(f"check {check_id}: argv must be a non-empty list of strings")
        if spec.get("mutates") is True:
            raise ConfigError(
                f"check {check_id}: verification checks must not mutate source; "
                "put automatic corrections in repair_checks"
            )
        joined = " ".join(argv)
        if any(flag in argv or flag in joined for flag in MUTATING_FLAGS) and not spec.get("repair"):
            raise ConfigError(
                f"check {check_id}: mutating flag detected in verification argv; "
                "use a non-mutating command or a separately identified repair check"
            )
        timeout = spec.get("timeout_seconds", data.get("timeout_seconds", 120))
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ConfigError(f"check {check_id}: timeout_seconds must be positive")
        cwd = spec.get("cwd", data.get("working_directory", "."))
        if not isinstance(cwd, str) or not cwd:
            raise ConfigError(f"check {check_id}: cwd must be a string")
    levels = data.get("levels") or {}
    if levels and not isinstance(levels, dict):
        raise ConfigError("levels must be an object")
    for level, ids in (levels or {}).items():
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            raise ConfigError(f"levels.{level} must be a list of check ids")
        for check_id in ids:
            if check_id not in checks:
                raise ConfigError(f"levels.{level} references unknown check {check_id}")
    repair = data.get("repair_checks") or {}
    if repair and not isinstance(repair, dict):
        raise ConfigError("repair_checks must be an object")
    return data


def detect_starter_config(root: str) -> dict[str, Any]:
    """Return a non-mutating starter config for a recognized project type.

    This is used only by the explicit `verify init` command.
    """
    root = os.path.abspath(root)
    checks: dict[str, Any] = {}
    if os.path.isfile(os.path.join(root, "Cargo.toml")):
        checks = {
            "fmt": {"argv": ["cargo", "fmt", "--all", "--", "--check"], "timeout_seconds": 60},
            "clippy": {
                "argv": ["cargo", "clippy", "--all-targets", "--", "-D", "warnings"],
                "timeout_seconds": 180,
            },
            "test": {"argv": ["cargo", "test"], "timeout_seconds": 180},
        }
    elif os.path.isfile(os.path.join(root, "pyproject.toml")) or os.path.isfile(
        os.path.join(root, "setup.py")
    ):
        checks = {
            "test": {"argv": ["python", "-m", "unittest", "discover", "-s", "tests"], "timeout_seconds": 120}
        }
    elif os.path.isfile(os.path.join(root, "package.json")):
        checks = {"test": {"argv": ["npm", "test"], "timeout_seconds": 120}}
    else:
        raise ConfigError(
            "Could not detect a supported project type for starter verification config. "
            "Write .cursor/harness/verification.json explicitly."
        )
    ids = list(checks)
    return {
        "version": CONFIG_VERSION,
        "working_directory": ".",
        "timeout_seconds": 120,
        "checks": checks,
        "levels": {"fast": ids[-1:], "completion": ids},
        "task_classes": {
            "mechanical": {"completion": ids[-1:]},
            "bug": {"completion": ids},
            "feature": {"completion": ids},
            "refactor": {"completion": ids},
            "performance": {"completion": ids, "specialized": []},
            "concurrency": {"completion": ids, "specialized": []},
            "investigation": {"completion": []},
            "review": {"completion": []},
            "research": {"completion": []},
        },
        "repair": {
            "max_attempts": 3,
            "max_identical_failures": 2,
            "max_review_cycles": 2,
        },
        "feature_combinations": [],
        "notes": "Starter config generated by cursor-hub verify init. Edit commands to match this project and CI.",
    }
