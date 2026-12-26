"""Project-owned verification configuration."""
from __future__ import annotations

import json
import os
import re
from typing import Any

CONFIG_REL = os.path.join(".cursor", "harness", "verification.json")
CONFIG_VERSION = 1
MUTATING_FLAGS = ("--fix", "--allow-dirty")
CHECK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
IMPLEMENTATION_CLASSES = frozenset(
    {"mechanical", "bug", "feature", "refactor", "performance", "concurrency"}
)
INVESTIGATION_CLASSES = frozenset({"investigation", "review", "research"})
DEFAULT_REVIEW_POLICY = {
    "mechanical": "optional",
    "bug": "risk",
    "feature": "risk",
    "refactor": "required",
    "performance": "required",
    "concurrency": "required",
    "investigation": "optional",
    "review": "required",
    "research": "optional",
}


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
            "Run: cursor-hub verify-init"
        )
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise ConfigError(f"Invalid verification config: {e}") from e
    return validate_verification_config(data)


def _require_check_ids(checks: dict[str, Any], ids: list[Any], where: str) -> None:
    if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
        raise ConfigError(f"{where} must be a list of check ids")
    for check_id in ids:
        if check_id not in checks:
            raise ConfigError(f"{where} references unknown check {check_id}")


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
        if not isinstance(check_id, str) or not CHECK_ID_RE.match(check_id):
            raise ConfigError(
                "check identifiers must match [A-Za-z0-9][A-Za-z0-9._-]{0,63} and must not contain path separators"
            )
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
        if os.path.isabs(cwd) or ".." in cwd.replace("\\", "/").split("/"):
            raise ConfigError(f"check {check_id}: cwd must stay inside the project")
    levels = data.get("levels") or {}
    if levels and not isinstance(levels, dict):
        raise ConfigError("levels must be an object")
    for level, ids in (levels or {}).items():
        _require_check_ids(checks, ids, f"levels.{level}")
    task_classes = data.get("task_classes") or {}
    if task_classes and not isinstance(task_classes, dict):
        raise ConfigError("task_classes must be an object")
    for class_name, class_cfg in (task_classes or {}).items():
        if not isinstance(class_cfg, dict):
            raise ConfigError(f"task_classes.{class_name} must be an object")
        for key in ("fast", "completion", "specialized"):
            if key in class_cfg:
                _require_check_ids(checks, class_cfg.get(key) or [], f"task_classes.{class_name}.{key}")
        if class_name in IMPLEMENTATION_CLASSES:
            completion = class_cfg.get("completion")
            if completion is None:
                completion = (levels or {}).get("completion")
            if not completion:
                raise ConfigError(
                    f"task_classes.{class_name}: implementation classes require a non-empty completion check list"
                )
    repair = data.get("repair") or data.get("repair_checks") or {}
    if data.get("repair") and not isinstance(data.get("repair"), dict):
        raise ConfigError("repair must be an object")
    review = data.get("review_policy") or {}
    if review and not isinstance(review, dict):
        raise ConfigError("review_policy must be an object")
    inputs = data.get("inputs") or {}
    if inputs and not isinstance(inputs, dict):
        raise ConfigError("inputs must be an object")
    generated = data.get("generated_artifacts") or []
    if generated and (
        not isinstance(generated, list) or not all(isinstance(x, str) for x in generated)
    ):
        raise ConfigError("generated_artifacts must be a list of relative paths")
    wd = data.get("working_directory", ".")
    if not isinstance(wd, str) or os.path.isabs(wd) or ".." in wd.replace("\\", "/").split("/"):
        raise ConfigError("working_directory must be a relative path inside the project")
    _ = repair
    return data


def review_requirement(cfg: dict[str, Any] | None, task_class: str) -> str:
    policy = dict(DEFAULT_REVIEW_POLICY)
    if cfg:
        policy.update({k: str(v) for k, v in (cfg.get("review_policy") or {}).items()})
    return policy.get(task_class, "risk")


def required_checks_for(
    cfg: dict[str, Any],
    *,
    level: str,
    task_class: str | None,
) -> list[str]:
    """Authoritative required-check selection used by both runner and evaluator."""
    selected: list[str] = []
    class_cfg = ((cfg.get("task_classes") or {}).get(task_class) or {}) if task_class else {}
    if task_class and level in class_cfg:
        selected = list(class_cfg.get(level) or [])
    elif task_class and level == "completion" and "completion" in class_cfg:
        selected = list(class_cfg.get("completion") or [])
    else:
        levels = cfg.get("levels") or {}
        if level in levels:
            selected = list(levels[level])
        elif level == "fast":
            selected = list(levels.get("fast") or [])
        else:
            selected = list((cfg.get("checks") or {}).keys())
    if level == "completion" and task_class:
        for check_id in class_cfg.get("specialized") or []:
            if check_id not in selected:
                selected.append(check_id)
    return selected


def detect_starter_config(root: str) -> dict[str, Any]:
    """Return a non-mutating starter config for a recognized project type.

    This is used only by the explicit `verify-init` command.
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
            "max_verifications": 20,
            "max_continuations": 5,
            "max_duration_seconds": 3600,
        },
        "review_policy": dict(DEFAULT_REVIEW_POLICY),
        "inputs": {"include": [], "exclude": [], "verification_inputs": []},
        "generated_artifacts": [],
        "feature_combinations": [],
        "notes": "Starter config generated by cursor-hub verify-init. Edit commands to match this project and CI.",
    }
