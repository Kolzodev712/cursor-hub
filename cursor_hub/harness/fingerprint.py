"""Source-state fingerprinting for verification evidence binding."""
from __future__ import annotations

import hashlib
import os
import stat
import subprocess
from typing import Any, Iterable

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
OPERATIONAL_PREFIXES = (
    ".cursor/harness/runs/",
    ".cursor/harness/tasks/",
    ".cursor/harness/prompts/",
)
OPERATIONAL_FILES = frozenset(
    {
        ".cursor/harness/active.json",
        ".cursor/harness/bindings.json",
        ".cursor/harness/profile.json",
        ".cursor/harness/task.lock",
        ".cursor/harness/verify.lock",
        ".cursor/harness/.gitignore",
        ".cursor/harness/last_prompt.json",
        ".cursor/harness/last_stop.json",
        ".cursor/cursor-hub-manifest.json",
    }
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
        "Dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "CMakeLists.txt",
        "meson.build",
        "pom.xml",
        "build.gradle",
        "build.gradle.kts",
        "Gemfile",
        "Gemfile.lock",
        "composer.json",
        "mix.exs",
        "LICENSE",
        "NOTICE",
        ".gitignore",
        "CODEOWNERS",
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
    ".sql",
    ".proto",
    ".sh",
    ".bash",
    ".zsh",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".java",
    ".kt",
    ".rb",
    ".php",
    ".cs",
    ".swift",
    ".m",
    ".mm",
    ".scala",
    ".ex",
    ".exs",
    ".erl",
    ".hs",
    ".lua",
    ".r",
    ".jl",
    ".gradle",
    ".cmake",
    ".mk",
    ".xml",
    ".ini",
    ".cfg",
    ".env.example",
    ".txt",
    ".mdc",
    ".csv",
    ".graphql",
    ".gql",
    ".wasm",
)


class FingerprintError(RuntimeError):
    pass


def _posix(path: str) -> str:
    return path.replace("\\", "/")


def _load_input_policy(root: str) -> dict[str, Any]:
    path = os.path.join(root, ".cursor", "harness", "verification.json")
    if not os.path.isfile(path):
        return {}
    try:
        import json

        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    inputs = data.get("inputs") if isinstance(data, dict) else None
    return inputs if isinstance(inputs, dict) else {}


def _excluded(rel: str, policy: dict[str, Any]) -> bool:
    rel = _posix(rel)
    parts = rel.split("/")
    extra_dirs = set(policy.get("exclude_dirs") or [])
    if any(p in DEFAULT_EXCLUDE_DIR_NAMES or p in extra_dirs for p in parts):
        return True
    if rel in OPERATIONAL_FILES or any(rel.startswith(prefix) for prefix in OPERATIONAL_PREFIXES):
        return True
    if rel.startswith(".cursor/harness/") and rel != ".cursor/harness/verification.json":
        return True
    for prefix in policy.get("exclude") or []:
        if rel == prefix or rel.startswith(str(prefix).rstrip("/") + "/"):
            return True
    return False


def _explicitly_included(rel: str, policy: dict[str, Any]) -> bool:
    for prefix in policy.get("include") or []:
        prefix_s = str(prefix)
        if rel == prefix_s or rel.startswith(prefix_s.rstrip("/") + "/"):
            return True
    extras = policy.get("verification_inputs") or []
    return rel in extras


def _is_relevant_file(rel: str, policy: dict[str, Any]) -> bool:
    if _explicitly_included(rel, policy):
        return not _excluded(rel, {"exclude_dirs": policy.get("exclude_dirs") or []})
    if _excluded(rel, policy):
        return False
    name = os.path.basename(rel)
    if name in CONFIG_NAMES or name.startswith("Dockerfile"):
        return True
    if rel == ".cursor/harness/verification.json":
        return True
    return rel.endswith(SOURCE_SUFFIXES)


def _file_digest(path: str) -> str:
    try:
        st = os.lstat(path)
    except OSError as e:
        raise FingerprintError(f"inaccessible relevant path {path}: {e}") from e
    h = hashlib.sha256()
    mode = stat.S_IMODE(st.st_mode)
    h.update(f"mode:{mode:o}".encode("ascii"))
    h.update(b"\0")
    if stat.S_ISLNK(st.st_mode):
        try:
            target = os.readlink(path)
        except OSError as e:
            raise FingerprintError(f"unreadable symlink {path}: {e}") from e
        h.update(b"symlink\0")
        h.update(target.encode("utf-8", errors="surrogateescape"))
        return h.hexdigest()
    if not stat.S_ISREG(st.st_mode):
        raise FingerprintError(f"relevant path is not a regular file: {path}")
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
    except OSError as e:
        raise FingerprintError(f"inaccessible relevant file {path}: {e}") from e
    return h.hexdigest()


def _inside_root(root: str, path: str) -> bool:
    try:
        return os.path.commonpath([os.path.abspath(root), os.path.abspath(path)]) == os.path.abspath(root)
    except ValueError:
        return False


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
        deleted = subprocess.run(
            ["git", "-C", root, "ls-files", "-z", "--deleted"],
            capture_output=True,
            check=False,
        )
    except OSError:
        return None
    if tracked.returncode != 0:
        return None
    names: list[str] = []
    for blob in (tracked.stdout, untracked.stdout, deleted.stdout):
        if not blob:
            continue
        names.extend(p.decode("utf-8", errors="replace") for p in blob.split(b"\0") if p)
    return names


def _walk_files(root: str) -> Iterable[str]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d not in DEFAULT_EXCLUDE_DIR_NAMES]
        for name in filenames:
            abs_path = os.path.join(dirpath, name)
            rel = _posix(os.path.relpath(abs_path, root))
            yield rel
        for name in list(dirnames):
            abs_dir = os.path.join(dirpath, name)
            if os.path.islink(abs_dir) and not _inside_root(root, os.path.realpath(abs_dir)):
                dirnames.remove(name)


def collect_relevant_files(root: str) -> list[str]:
    root = os.path.abspath(root)
    policy = _load_input_policy(root)
    listed = _git_listed_files(root)
    candidates = listed if listed is not None else list(_walk_files(root))
    extra = [".cursor/harness/verification.json"]
    extra.extend(str(x) for x in (policy.get("include") or []))
    extra.extend(str(x) for x in (policy.get("verification_inputs") or []))
    out: list[str] = []
    seen: set[str] = set()
    for rel in list(candidates) + extra:
        rel = _posix(rel)
        if rel in seen or not _is_relevant_file(rel, policy):
            continue
        abs_path = os.path.join(root, rel)
        if os.path.lexists(abs_path):
            if os.path.islink(abs_path):
                real = os.path.realpath(abs_path)
                if not _inside_root(root, real):
                    raise FingerprintError(f"symlink escapes repository: {rel}")
            seen.add(rel)
            out.append(rel)
        elif rel in (policy.get("verification_inputs") or []):
            raise FingerprintError(f"declared verification input is missing: {rel}")
    out.sort()
    return out


def fingerprint_source_state(root: str) -> dict[str, object]:
    """Return a deterministic fingerprint of relevant working-tree files."""
    root = os.path.abspath(root)
    files = collect_relevant_files(root)
    h = hashlib.sha256()
    entries: list[dict[str, str]] = []
    for rel in files:
        digest = _file_digest(os.path.join(root, rel))
        entries.append({"path": rel, "sha256": digest})
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(digest.encode("ascii"))
        h.update(b"\n")
    return {
        "algorithm": "sha256-path-content-mode-v2",
        "root": root,
        "file_count": len(entries),
        "fingerprint": h.hexdigest(),
        "files": entries,
    }


def config_fingerprint(root: str) -> str | None:
    path = os.path.join(os.path.abspath(root), ".cursor", "harness", "verification.json")
    if not os.path.isfile(path):
        return None
    return _file_digest(path)
