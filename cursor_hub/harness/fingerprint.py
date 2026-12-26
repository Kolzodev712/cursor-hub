"""Source-state fingerprinting for verification evidence binding."""
from __future__ import annotations

import hashlib
import os
import subprocess
from typing import Iterable

DEFAULT_EXCLUDE_DIR_NAMES = frozenset(
    {
        ".git",
        "target",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        "htmlcov",
    }
)
DEFAULT_EXCLUDE_PREFIXES = (
    ".cursor/harness/runs/",
    ".cursor/harness/tasks/",
    ".cursor/hooks/.doctrine-gate-state",
)
CONFIG_NAMES = frozenset(
    {
        "Cargo.toml",
        "Cargo.lock",
        "pyproject.toml",
        "setup.py",
        "setup.cfg",
        "requirements.txt",
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "yarn.lock",
        "go.mod",
        "go.sum",
        "rust-toolchain.toml",
        "rust-toolchain",
        "Makefile",
        "justfile",
        "Justfile",
    }
)
SOURCE_SUFFIXES = (
    ".rs",
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".go",
    ".tf",
    ".tfvars",
    ".toml",
    ".json",
    ".yml",
    ".yaml",
    ".md",
    ".lock",
)


def _posix(path: str) -> str:
    return path.replace("\\", "/")


def _excluded(rel: str) -> bool:
    rel = _posix(rel)
    parts = rel.split("/")
    if any(p in DEFAULT_EXCLUDE_DIR_NAMES for p in parts):
        return True
    return any(rel.startswith(prefix) for prefix in DEFAULT_EXCLUDE_PREFIXES)


def _is_relevant_file(rel: str) -> bool:
    if _excluded(rel):
        return False
    name = os.path.basename(rel)
    if name in CONFIG_NAMES:
        return True
    if rel.startswith(".cursor/harness/") and name.endswith(".json"):
        return True
    return rel.endswith(SOURCE_SUFFIXES)


def _file_sha256(path: str) -> str | None:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def _git_listed_files(root: str) -> list[str] | None:
    try:
        tracked = subprocess.run(
            ["git", "-C", root, "ls-files", "-z"],
            capture_output=True,
            check=False,
        )
        untracked = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--others", "--exclude-standard"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if tracked.returncode != 0:
        return None
    names: list[str] = []
    for blob in (tracked.stdout, untracked.stdout):
        if not blob:
            continue
        names.extend(p.decode("utf-8", errors="replace") for p in blob.split(b"\0") if p)
    return names


def _walk_files(root: str) -> Iterable[str]:
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in DEFAULT_EXCLUDE_DIR_NAMES]
        for name in filenames:
            abs_path = os.path.join(dirpath, name)
            rel = _posix(os.path.relpath(abs_path, root))
            yield rel


def collect_relevant_files(root: str) -> list[str]:
    root = os.path.abspath(root)
    listed = _git_listed_files(root)
    candidates = listed if listed is not None else list(_walk_files(root))
    # Always include working-tree files that git might omit but still affect verification.
    extra = []
    harness_cfg = os.path.join(root, ".cursor", "harness", "verification.json")
    if os.path.isfile(harness_cfg):
        extra.append(".cursor/harness/verification.json")
    profile = os.path.join(root, ".cursor", "harness", "profile.json")
    if os.path.isfile(profile):
        extra.append(".cursor/harness/profile.json")
    out: list[str] = []
    seen: set[str] = set()
    for rel in list(candidates) + extra:
        rel = _posix(rel)
        if rel in seen or not _is_relevant_file(rel):
            continue
        abs_path = os.path.join(root, rel)
        if os.path.isfile(abs_path):
            seen.add(rel)
            out.append(rel)
    out.sort()
    return out


def fingerprint_source_state(root: str) -> dict[str, object]:
    """Return a deterministic fingerprint of relevant working-tree files."""
    root = os.path.abspath(root)
    files = collect_relevant_files(root)
    h = hashlib.sha256()
    entries: list[dict[str, str]] = []
    for rel in files:
        digest = _file_sha256(os.path.join(root, rel))
        if digest is None:
            continue
        entries.append({"path": rel, "sha256": digest})
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(digest.encode("ascii"))
        h.update(b"\n")
    return {
        "algorithm": "sha256-path-content-v1",
        "root": root,
        "file_count": len(entries),
        "fingerprint": h.hexdigest(),
        "files": entries,
    }


def config_fingerprint(root: str) -> str | None:
    path = os.path.join(os.path.abspath(root), ".cursor", "harness", "verification.json")
    if not os.path.isfile(path):
        return None
    return _file_sha256(path)
