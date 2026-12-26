"""Deterministic verification runner. Executes configured argv lists; never shell-interpolates."""
from __future__ import annotations

import os
import signal
import subprocess
import time
from datetime import datetime, timezone
from typing import Any

from .config import ConfigError, load_verification_config, required_checks_for
from .fingerprint import FingerprintError, config_fingerprint, fingerprint_source_state
from .io import atomic_write_json, exclusive_lock, read_json

RESULT_CLASSES = frozenset({"PASSED", "FAILED", "BLOCKED", "TIMED_OUT", "SKIPPED", "STALE", "MUTATED"})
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


def _decode(data: str | bytes | None) -> str:
    if data is None:
        return ""
    if isinstance(data, bytes):
        return data.decode("utf-8", errors="replace")
    return data


def classify_execution(
    *,
    exit_status: int | None,
    stdout: str,
    stderr: str,
    timed_out: bool,
    missing_executable: bool,
) -> dict[str, str]:
    observed = {
        "exit_status": "" if exit_status is None else str(exit_status),
        "timed_out": "true" if timed_out else "false",
    }
    if timed_out:
        return {
            "classification": "TIMED_OUT",
            "observed": "process exceeded timeout",
            "diagnostic": "timeout",
            "cause": "UNKNOWN",
        }
    if missing_executable:
        return {
            "classification": "BLOCKED",
            "observed": "configured executable was not found",
            "diagnostic": stderr or "missing executable",
            "cause": "MISSING_EXECUTABLE",
        }
    blob = f"{stdout}\n{stderr}".lower()
    diagnostic = "none"
    if "modulenotfounderror" in blob or "cannot find module" in blob:
        diagnostic = "unresolved import or module"
    elif "no such file or directory" in blob:
        diagnostic = "missing path reported by the command"
    if exit_status == 0:
        return {
            "classification": "PASSED",
            "observed": "command exited 0",
            "diagnostic": diagnostic,
            "cause": "NONE",
        }
    return {
        "classification": "FAILED",
        "observed": f"command exited {exit_status}",
        "diagnostic": diagnostic,
        "cause": "UNKNOWN",
    }


def classify_failure(exit_status: int | None, stderr: str, timed_out: bool) -> str:
    """Compatibility wrapper. Missing modules are failures, not automatic blockers."""
    return classify_execution(
        exit_status=exit_status,
        stdout="",
        stderr=stderr,
        timed_out=timed_out,
        missing_executable=False,
    )["classification"]


def _generated_set(cfg: dict[str, Any]) -> set[str]:
    return {str(x).replace("\\", "/") for x in (cfg.get("generated_artifacts") or [])}


def _changed_relevant_paths(before: dict[str, Any], after: dict[str, Any], generated: set[str]) -> list[str]:
    before_map = {e["path"]: e["sha256"] for e in before.get("files") or []}
    after_map = {e["path"]: e["sha256"] for e in after.get("files") or []}
    changed = []
    for path in sorted(set(before_map) | set(after_map)):
        if path in generated or any(path == g or path.startswith(g.rstrip("/") + "/") for g in generated):
            continue
        if before_map.get(path) != after_map.get(path):
            changed.append(path)
    return changed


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
    root_abs = os.path.abspath(root)
    try:
        if os.path.commonpath([root_abs, cwd]) != root_abs:
            raise ConfigError(f"check {check_id}: cwd escapes project root")
        real_root = os.path.realpath(root_abs)
        real_cwd = os.path.realpath(cwd) if os.path.exists(cwd) else cwd
        if os.path.commonpath([real_root, real_cwd]) != real_root:
            raise ConfigError(f"check {check_id}: cwd escapes project root")
    except ValueError as e:
        raise ConfigError(f"check {check_id}: cwd escapes project root") from e
    timeout = float(spec.get("timeout_seconds", cfg.get("timeout_seconds", 120)))
    started = time.time()
    started_iso = _now()
    timed_out = False
    missing_executable = False
    exit_status: int | None = None
    stdout = ""
    stderr = ""
    try:
        proc = subprocess.Popen(
            argv,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            shell=False,
            start_new_session=True,
        )
        try:
            out, err = proc.communicate(timeout=timeout)
            exit_status = proc.returncode
            stdout = _decode(out)
            stderr = _decode(err)
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            out, err = proc.communicate()
            stdout = _decode(out)
            stderr = _decode(err) or "timed out"
    except FileNotFoundError as e:
        missing_executable = True
        stderr = str(e)
    except OSError as e:
        missing_executable = True
        stderr = str(e)
    judged = classify_execution(
        exit_status=exit_status,
        stdout=stdout,
        stderr=stderr,
        timed_out=timed_out,
        missing_executable=missing_executable,
    )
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
        "classification": judged["classification"],
        "observed": judged["observed"],
        "diagnostic": judged["diagnostic"],
        "cause": judged["cause"],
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
    source_fp = str(fingerprint_source_state(root)["fingerprint"])
    cfg_fp = config_fingerprint(root)
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        try:
            record = read_json(path)
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("check_id") and record.get("task_id") in {None, task_id}:
            out[str(record["check_id"])] = mark_stale_if_needed(record, source_fp, cfg_fp)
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
    selected = check_ids if check_ids is not None else required_checks_for(cfg, level=level, task_class=task_class)
    checks = cfg["checks"]
    unknown = [c for c in selected if c not in checks]
    if unknown:
        return {
            "ok": False,
            "classification": "BLOCKED",
            "reason": f"unknown check identifiers: {', '.join(unknown)}",
            "results": [],
        }
    try:
        before = fingerprint_source_state(root)
    except FingerprintError as e:
        return {"ok": False, "classification": "BLOCKED", "reason": str(e), "results": []}
    source_fp = str(before["fingerprint"])
    cfg_fp = config_fingerprint(root)
    lock = os.path.join(root, ".cursor", "harness", "verify.lock")
    results: list[dict[str, Any]] = []
    generated = _generated_set(cfg)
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
            rec = run_check(root, task_id, check_id, checks[check_id], cfg, source_fp, cfg_fp)
            try:
                after = fingerprint_source_state(root)
            except FingerprintError as e:
                rec["classification"] = "BLOCKED"
                rec["cause"] = "FINGERPRINT_ERROR"
                rec["diagnostic"] = str(e)
                atomic_write_json(result_path(root, task_id, check_id), rec)
                results.append(rec)
                continue
            mutated = _changed_relevant_paths(before, after, generated)
            if mutated:
                rec["classification"] = "MUTATED"
                rec["cause"] = "UNEXPECTED_MUTATION"
                rec["mutated_paths"] = mutated
                rec["diagnostic"] = "verification changed relevant inputs: " + ", ".join(mutated)
                atomic_write_json(result_path(root, task_id, check_id), rec)
            results.append(rec)
            before = after
            source_fp = str(after["fingerprint"])
    blocking = [r for r in results if r["classification"] != "PASSED"]
    return {
        "ok": not blocking,
        "classification": "PASSED" if not blocking else blocking[0]["classification"],
        "source_fingerprint": source_fp,
        "config_fingerprint": cfg_fp,
        "results": results,
    }
