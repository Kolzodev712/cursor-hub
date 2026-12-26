"""Atomic JSON persistence and exclusive locks for harness state."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

_LOCK_STATE = threading.local()

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]


def atomic_write_json(path: str, data: Any) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".harness.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def read_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def cas_write_json(path: str, data: Any, *, expected_version: int | None) -> None:
    """Write JSON only if the on-disk record_version matches expected_version.

    Callers must hold exclusive_lock for the containing directory/file.
    """
    current_version = None
    if os.path.isfile(path):
        try:
            current = read_json(path)
        except (OSError, ValueError, json.JSONDecodeError):
            current = None
        if isinstance(current, dict):
            current_version = current.get("record_version")
    if expected_version is not None and current_version != expected_version:
        raise ValueError(
            f"stale writer for {path}: expected record_version {expected_version}, found {current_version}"
        )
    atomic_write_json(path, data)


def _lock(fh: Any, timeout: float = 5.0) -> None:
    if fcntl is not None:
        deadline = time.time() + timeout
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.time() >= deadline:
                    raise TimeoutError(f"timed out locking {fh.name}")
                time.sleep(0.01)
    deadline = time.time() + timeout
    excl = fh.name + ".excl"
    while True:
        try:
            fd = os.open(excl, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            fh._excl = excl  # type: ignore[attr-defined]
            return
        except FileExistsError:
            if time.time() >= deadline:
                raise TimeoutError(f"timed out locking {fh.name}")
            time.sleep(0.01)


def _unlock(fh: Any) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        return
    excl = getattr(fh, "_excl", None)
    if excl:
        try:
            os.unlink(excl)
        except OSError:
            pass


@contextmanager
def exclusive_lock(lock_path: str, timeout: float = 5.0) -> Iterator[None]:
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    held = getattr(_LOCK_STATE, "held", None)
    if held is None:
        held = {}
        _LOCK_STATE.held = held
    key = os.path.abspath(lock_path)
    if held.get(key):
        held[key] += 1
        try:
            yield
        finally:
            held[key] -= 1
        return
    with open(lock_path, "a+", encoding="utf-8") as fh:
        _lock(fh, timeout=timeout)
        held[key] = 1
        try:
            yield
        finally:
            held[key] = 0
            _unlock(fh)
