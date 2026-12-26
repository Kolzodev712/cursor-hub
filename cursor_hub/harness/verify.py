"""Deterministic verification runner. Executes configured argv lists; never shell-interpolates."""
from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

from .config import ConfigError, load_verification_config
from .fingerprint import config_fingerprint, fingerprint_source_state
from .io import atomic_write_json, exclusive_lock, read_json

RESULT_CLASSES = frozenset({"PASSED", "FAILED", "BLOCKED", "TIMED_OUT", "SKIPPED", "STALE"})
OUTPUT_LIMIT = 64_000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def runs_dir(root: str, task_id: str) -> str:
    return os.path.join(os.path.abspath(root), ".cursor", "harness", "runs", task_id)


def result_path(root: str, task_id: str, check_id: str) -> str:
    return os.path.join(runs_dir(root, task_id), f"{check_id}.json")


def _trim(text: str) -> str:
    if len(text) <= OUTPUT_LIMIT:
        return text
    return text[:OUTPUT_LIMIT] + "\n...[truncated]...\n"


def classify_failure(exit_status: int | None, stderr: str, timed_out: bool) -> str:
    if timed_out:
        return "TIMED_OUT"
    blob = (stderr or "").lower()
    env_markers = (
        "command not found",
        "no such file or directory",
        "is not recognized as",
        "modulenotfounderror",
        "cannot find module",
    )
    if any(m in blob for m in env_markers):
        return "BLOCKED"
    if exit_status == 0:
        return "PASSED"
    return "FAILED"


def _required_checks(cfg: dict[str, Any], level: str, task_class: str | None) -> list[str]:
    if task_class:
        class_cfg = (cfg.get("task_classes") or {}).get(task_class) or {}
        if level == "specialized":
            return list(class_cfg.get("specialized") or [])
        if level in class_cfg:
            return list(class_cfg.get(level) or [])
        if level == "completion" and "completion" in class_cfg:
            return list(class_cfg.get("completion") or [])
    levels = cfg.get("levels") or {}
    if level in levels:
        return list(levels[level])
    if level == "fast":
        return list(levels.get("fast") or [])
    return list((cfg.get("checks") or {}).keys())


def run_check(
    root: str,
    task_id: str,
    check_id: str,
    spec: dict[str, Any],
    cfg: dict[str, Any],
    source_fp: str,
    config_fp: str | None,
) -> dict[str, Any]:
    argv = list(spec["argv"])
    cwd_rel = spec.get("cwd", cfg.get("working_directory", "."))
    cwd = os.path.abspath(os.path.join(root, cwd_rel))
    timeout = float(spec.get("timeout_seconds", cfg.get("timeout_seconds", 120)))
    started = time.time()
    started_iso = _now()
    timed_out = False
    exit_status: int | None = None
    stdout = ""
    stderr = ""
    classification = "FAILED"
    try:
        proc = subprocess.run(
            argv,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False,
            check=False,
        )
        exit_status = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
        classification = classify_failure(exit_status, stderr, False)
        if exit_status == 0:
            classification = "PASSED"
    except subprocess.TimeoutExpired as e:
        timed_out = True
        stdout = (e.stdout or "") if isinstance(e.stdout, str) else ""
        stderr = (e.stderr or "") if isinstance(e.stderr, str) else "timed out"
        classification = "TIMED_OUT"
    except FileNotFoundError as e:
        stderr = str(e)
        classification = "BLOCKED"
    except OSError as e:
        stderr = str(e)
        classification = "BLOCKED"
    finished = time.time()
    record = {
        "task_id": task_id,
        "check_id": check_id,
        "argv": argv,
        "cwd": cwd,
        "started_at": started_iso,
        "completed_at": _now(),
        "duration_seconds": round(finished - started, 3),
        "exit_status": exit_status,
        "classification": classification,
        "stdout": _trim(stdout),
        "stderr": _trim(stderr),
        "source_fingerprint": source_fp,
        "config_fingerprint": config_fp,
        "timed_out": timed_out,
    }
    os.makedirs(runs_dir(root, task_id), exist_ok=True)
    atomic_write_json(result_path(root, task_id, check_id), record)
    return record


def mark_stale_if_needed(record: dict[str, Any], source_fp: str, config_fp: str | None) -> dict[str, Any]:
    current = dict(record)
    if record.get("source_fingerprint") != source_fp or record.get("config_fingerprint") != config_fp:
        current["classification"] = "STALE"
        current["stale_reason"] = "source or verification configuration changed after this result"
    return current


def load_recorded_results(root: str, task_id: str) -> dict[str, dict[str, Any]]:
    directory = runs_dir(root, task_id)
    out: dict[str, dict[str, Any]] = {}
    if not os.path.isdir(directory):
        return out
    source_fp = fingerprint_source_state(root)["fingerprint"]
    cfg_fp = config_fingerprint(root)
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        try:
            record = read_json(path)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("check_id"):
            out[str(record["check_id"])] = mark_stale_if_needed(record, str(source_fp), cfg_fp)
    return out


def run_verification(
    root: str,
    *,
    task_id: str,
    level: str = "completion",
    task_class: str | None = None,
    check_ids: list[str] | None = None,
) -> dict[str, Any]:
    root = os.path.abspath(root)
    try:
        cfg = load_verification_config(root)
    except ConfigError as e:
        return {
            "ok": False,
            "classification": "BLOCKED",
            "reason": str(e),
            "results": [],
        }
    selected = check_ids if check_ids is not None else _required_checks(cfg, level, task_class)
    checks = cfg["checks"]
    unknown = [c for c in selected if c not in checks]
    if unknown:
        return {
            "ok": False,
            "classification": "BLOCKED",
            "reason": f"unknown check identifiers: {', '.join(unknown)}",
            "results": [],
        }
    source = fingerprint_source_state(root)
    source_fp = str(source["fingerprint"])
    cfg_fp = config_fingerprint(root)
    lock = os.path.join(root, ".cursor", "harness", "verify.lock")
    results: list[dict[str, Any]] = []
    with exclusive_lock(lock):
        if not selected:
            return {
                "ok": True,
                "classification": "SKIPPED",
                "reason": "no checks required for this level/class",
                "source_fingerprint": source_fp,
                "results": [],
            }
        for check_id in selected:
            results.append(
                run_check(root, task_id, check_id, checks[check_id], cfg, source_fp, cfg_fp)
            )
    blocking = [r for r in results if r["classification"] != "PASSED"]
    return {
        "ok": not blocking,
        "classification": "PASSED" if not blocking else blocking[0]["classification"],
        "source_fingerprint": source_fp,
        "config_fingerprint": cfg_fp,
        "results": results,
    }
