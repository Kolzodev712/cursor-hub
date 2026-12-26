"""Atomic JSON persistence and exclusive locks for harness state."""
from __future__ import annotations

import json
import os
import tempfile
import time
from contextlib import contextmanager
from typing import Any, Iterator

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
    with open(lock_path, "a+", encoding="utf-8") as fh:
        _lock(fh, timeout=timeout)
        try:
            yield
        finally:
            _unlock(fh)
