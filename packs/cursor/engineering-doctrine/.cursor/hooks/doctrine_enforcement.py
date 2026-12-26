"""
Doctrine context gate — shared logic for hook script and unit tests.

Tracks Read tool paths under `.cursor/doctrine/` and required skill references;
blocks Write-family tools to classified components until requirements are met.
Stdlib only; copied to target `.cursor/hooks/` on install.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows fallback
    fcntl = None  # type: ignore[assignment]


DOCTRINE_DIR = os.path.join(".cursor", "doctrine")
COMPONENTS_FILE = os.path.join(DOCTRINE_DIR, "components.json")
STATE_FILE = os.path.join(".cursor", "hooks", ".doctrine-gate-state.json")
STATE_LOCK_FILE = os.path.join(".cursor", "hooks", ".doctrine-gate-state.lock")
STATE_VERSION = 3

MANDATORY_CREDITS = frozenset({"full_text", "hook_supplied"})
HOOK_SUPPLIED_MAX_BYTES = 512_000

WRITE_TOOLS = frozenset(
    {"Write", "StrReplace", "ApplyPatch", "Delete", "EditNotebook", "NotebookEdit"}
)
READ_TOOLS = frozenset({"Read"})

INVALID_CONFIG_AGENT_MSG = (
    "Doctrine configuration is invalid; fix `.cursor/doctrine/components.json` before continuing. "
    "Details: {detail}"
)
INVALID_CONFIG_USER_MSG = (
    "Engineering-doctrine gate: components.json exists but is invalid — substantive file writes are blocked."
)
MALFORMED_AGENT_MSG = (
    "Doctrine gate received malformed or incomplete hook input and refused to grant permission."
)
MALFORMED_USER_MSG = "Doctrine gate: malformed hook input; write blocked."
ROOT_AGENT_MSG = (
    "Doctrine gate could not determine the project root safely; write blocked."
)
ROOT_USER_MSG = "Doctrine gate: project root could not be resolved."

_LOCK_TIMEOUT_SEC = 5.0
_JSON_TEXT_KEYS = ("content", "text", "stdout", "output", "result")


def _deny(agent: str, user: str) -> dict[str, Any]:
    return {"permission": "deny", "agent_message": agent, "user_message": user}


def _allow() -> dict[str, Any]:
    return {"permission": "allow"}


def norm_rel_path(path: str, workspace_root: str | None) -> str:
    """Project-relative path with forward slashes (keeps leading `.cursor/` when present)."""
    if workspace_root:
        root = os.path.abspath(workspace_root)
        if os.path.isabs(path):
            ap = os.path.normpath(path)
        else:
            ap = os.path.normpath(os.path.join(root, path))
        try:
            rel = os.path.relpath(ap, root)
        except ValueError:
            rel = path
        if rel == ".":
            return ""
        return rel.replace("\\", "/")
    return path.replace("\\", "/")


def path_matches_glob(rel_path: str, pattern: str) -> bool:
    rel_path = rel_path.replace("\\", "/")
    if rel_path.startswith("./"):
        rel_path = rel_path[2:]
    pattern = pattern.replace("\\", "/")
    if pattern.startswith("./"):
        pattern = pattern[2:]
    if fnmatch.fnmatch(rel_path, pattern):
        return True
    if "**" not in pattern:
        return False
    prefix, suffix = pattern.split("**", 1)
    prefix = prefix.rstrip("/")
    suffix = suffix.lstrip("/")
    if prefix and not (rel_path == prefix or rel_path.startswith(prefix + "/")):
        return False
    if not suffix or suffix == "*":
        return True
    tail = rel_path[len(prefix) + 1 :] if prefix else rel_path
    return fnmatch.fnmatch(tail, suffix) or fnmatch.fnmatch(tail, "**/" + suffix)


@dataclass
class Component:
    id: str
    patterns: list[str]
    required_project_files: list[str]
    required_doctrine_refs: list[str]


def components_file_path(project_root: str) -> str:
    return os.path.join(project_root, COMPONENTS_FILE)


def load_components(project_root: str) -> tuple[list[Component], str | None]:
    path = components_file_path(project_root)
    if not os.path.isfile(path):
        return [], None
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        return [], f"Invalid {COMPONENTS_FILE}: {e}"
    if not isinstance(raw, dict):
        return [], f"{COMPONENTS_FILE} must be a JSON object"
    items = raw.get("components")
    if items is None:
        return [], None
    if not isinstance(items, list):
        return [], f"{COMPONENTS_FILE}: 'components' must be a list"
    out: list[Component] = []
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            return [], f"{COMPONENTS_FILE}: components[{i}] must be an object"
        cid = item.get("id")
        if not cid or not isinstance(cid, str):
            return [], f"{COMPONENTS_FILE}: components[{i}] missing string 'id'"
        patterns = item.get("patterns") or []
        if not isinstance(patterns, list):
            return [], f"{COMPONENTS_FILE}: components[{i}].patterns must be a list"
        rpf = item.get("required_project_files") or []
        rdr = item.get("required_doctrine_refs") or []
        if not isinstance(rpf, list) or not isinstance(rdr, list):
            return [], f"{COMPONENTS_FILE}: components[{i}] file lists must be arrays"
        out.append(
            Component(
                id=cid,
                patterns=[str(p) for p in patterns],
                required_project_files=[str(x).replace("\\", "/") for x in rpf],
                required_doctrine_refs=[str(x).replace("\\", "/") for x in rdr],
            )
        )
    return out, None


def match_components(rel_path: str, components: list[Component]) -> list[Component]:
    matched: list[Component] = []
    for comp in components:
        for pat in comp.patterns:
            if path_matches_glob(rel_path, pat):
                matched.append(comp)
                break
    return matched


def _explicit_conversation_id(payload: dict[str, Any]) -> str | None:
    for key in ("conversation_id", "conversationId", "session_id", "sessionId", "chat_id"):
        val = payload.get(key)
        if val:
            return str(val)
    return None


def _ephemeral_session_key(project_root: str) -> str:
    """Process+workspace scoped key when Cursor does not supply conversation_id (never shared 'default')."""
    root = os.path.abspath(project_root)
    root_tag = hashlib.sha256(root.encode("utf-8")).hexdigest()[:16]
    return f"ephemeral:pid-{os.getpid()}:root-{root_tag}"


def session_key_from_payload(payload: dict[str, Any], project_root: str) -> str:
    explicit = _explicit_conversation_id(payload)
    if explicit:
        return explicit
    return _ephemeral_session_key(project_root)


def _lock_exclusive(fh: Any) -> None:
    if fcntl is not None:
        deadline = time.time() + _LOCK_TIMEOUT_SEC
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.time() >= deadline:
                    raise TimeoutError("timed out acquiring doctrine gate state lock")
                time.sleep(0.01)
        return
    # Best-effort exclusive create loop when fcntl is unavailable.
    lock_path = fh.name + ".excl"
    deadline = time.time() + _LOCK_TIMEOUT_SEC
    while True:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
            fh._excl_lock_path = lock_path  # type: ignore[attr-defined]
            return
        except FileExistsError:
            if time.time() >= deadline:
                raise TimeoutError("timed out acquiring doctrine gate state lock")
            time.sleep(0.01)


def _unlock_exclusive(fh: Any) -> None:
    if fcntl is not None:
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        return
    lock_path = getattr(fh, "_excl_lock_path", None)
    if lock_path:
        try:
            os.unlink(lock_path)
        except OSError:
            pass


@contextmanager
def locked_state(project_root: str) -> Iterator[dict[str, Any]]:
    """Load, yield, and atomically persist gate state under an exclusive lock."""
    lock_path = os.path.join(project_root, STATE_LOCK_FILE)
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        _lock_exclusive(lock_fh)
        try:
            state = load_state(project_root)
            yield state
            save_state(project_root, state)
        finally:
            _unlock_exclusive(lock_fh)


def load_state(project_root: str) -> dict[str, Any]:
    path = os.path.join(project_root, STATE_FILE)
    if not os.path.isfile(path):
        return {"version": STATE_VERSION, "sessions": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and "sessions" in data:
            if "version" not in data:
                data["version"] = 1
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return {"version": STATE_VERSION, "sessions": {}}


def save_state(project_root: str, state: dict[str, Any]) -> None:
    state["version"] = STATE_VERSION
    path = os.path.join(project_root, STATE_FILE)
    directory = os.path.dirname(path)
    os.makedirs(directory, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".doctrine-gate-state.", suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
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


def _canonical_path(rel_path: str) -> str:
    p = rel_path.replace("\\", "/")
    if p.startswith("./"):
        return p[2:]
    return p


def file_fingerprint(project_root: str, rel_path: str) -> str | None:
    """SHA-256 of file bytes for context invalidation; None if missing/unreadable."""
    key = _canonical_path(rel_path)
    abs_path = os.path.join(project_root, key)
    if not os.path.isfile(abs_path):
        return None
    try:
        h = hashlib.sha256()
        with open(abs_path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return None


def mark_read(
    state: dict[str, Any],
    session: str,
    rel_path: str,
    project_root: str,
    *,
    content_sha256: str | None = None,
    credit: str = "path",
) -> None:
    sessions = state.setdefault("sessions", {})
    sess = sessions.setdefault(session, {"reads": {}})
    reads = sess.setdefault("reads", {})
    key = _canonical_path(rel_path)
    fp = file_fingerprint(project_root, key)
    if fp is None:
        reads[key] = {"sha256": None, "missing": True, "credit": credit}
    else:
        entry: dict[str, Any] = {"sha256": fp, "credit": credit}
        if content_sha256:
            entry["content_sha256"] = content_sha256
        reads[key] = entry


def _mandatory_context_satisfied(
    entry: Any,
    project_root: str,
    req_path: str,
) -> bool:
    """Mandatory reads require verified full content or hook-supplied full file version."""
    if entry is True:
        return False
    if not isinstance(entry, dict):
        return False
    if entry.get("missing"):
        return False
    credit = str(entry.get("credit") or "")
    if credit not in MANDATORY_CREDITS:
        return False
    stored = entry.get("sha256")
    if not stored or not isinstance(stored, str):
        return False
    current = file_fingerprint(project_root, req_path)
    if current is None or stored != current:
        return False
    content_sha = entry.get("content_sha256")
    if not content_sha or not isinstance(content_sha, str):
        return False
    return content_sha == current


def has_read(state: dict[str, Any], session: str, rel_path: str, project_root: str) -> bool:
    sessions = state.get("sessions", {})
    sess = sessions.get(session, {})
    reads = sess.get("reads", {})
    key = _canonical_path(rel_path)
    entry = reads.get(key)
    if entry is None and key.startswith(".cursor/"):
        entry = reads.get(key.lstrip("./"))
    if entry is None:
        return False
    return _mandatory_context_satisfied(entry, project_root, key)


def _looks_like_project_root(path: str) -> bool:
    if not path or not os.path.isdir(path):
        return False
    markers = (
        os.path.join(path, ".cursor"),
        os.path.join(path, ".git"),
        os.path.join(path, "hooks.json"),
    )
    return any(os.path.exists(m) for m in markers)


def _walk_up_project_root(start: str) -> str | None:
    current = os.path.abspath(start)
    if os.path.isfile(current):
        current = os.path.dirname(current)
    seen: set[str] = set()
    while current and current not in seen:
        seen.add(current)
        if _looks_like_project_root(current):
            return current
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    return None


def _payload_workspace_candidates(payload: dict[str, Any]) -> list[str]:
    out: list[str] = []
    roots = payload.get("workspace_roots") or payload.get("workspaceRoots")
    if isinstance(roots, list):
        for item in roots:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
    for key in ("workspace_root", "workspaceRoot", "project_root", "projectRoot"):
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            out.append(val.strip())
    return out


def resolve_project_root(payload: dict[str, Any], cwd: str | None = None) -> str | None:
    """Resolve the repository/workspace root without treating nested cwd as the project."""
    cwd = os.path.abspath(cwd or os.getcwd())
    candidates = _payload_workspace_candidates(payload)
    resolved: list[str] = []
    for raw in candidates:
        abs_path = os.path.abspath(raw)
        walked = _walk_up_project_root(abs_path) or (abs_path if os.path.isdir(abs_path) else None)
        if walked and walked not in resolved:
            resolved.append(walked)
    if resolved:
        # Prefer a candidate that actually contains Cursor project files.
        for path in resolved:
            if os.path.isdir(os.path.join(path, ".cursor")):
                return path
        return resolved[0]
    payload_cwd = payload.get("cwd")
    start = payload_cwd if isinstance(payload_cwd, str) and payload_cwd.strip() else cwd
    return _walk_up_project_root(start)


def workspace_root_from_payload(payload: dict[str, Any]) -> str | None:
    """Backward-compatible helper: first documented workspace candidate, else None."""
    resolved = resolve_project_root(payload)
    return resolved


def tool_name_from_payload(payload: dict[str, Any]) -> str:
    for key in ("tool_name", "toolName", "tool"):
        val = payload.get(key)
        if isinstance(val, str):
            return val
    return ""


def _maybe_parse_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return value
    if text[0] not in "{[\"'":
        return value
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return value


def tool_input_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("tool_input", "toolInput", "input", "arguments"):
        val = payload.get(key)
        parsed = _maybe_parse_json(val)
        if isinstance(parsed, dict):
            return parsed
    return {}


def file_path_from_tool_input(tool_input: dict[str, Any]) -> str | None:
    for key in ("path", "file_path", "filePath", "target_file", "targetFile"):
        val = tool_input.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def extract_write_paths(tool: str, tool_input: dict[str, Any]) -> tuple[list[str], str | None]:
    """Return project-relative paths affected by a mutation tool, or ( [], error )."""
    if tool in ("Write", "StrReplace", "Delete", "EditNotebook", "NotebookEdit"):
        p = file_path_from_tool_input(tool_input)
        if not p:
            return [], f"{tool}: missing path in tool_input"
        return [p], None
    if tool == "ApplyPatch":
        p = file_path_from_tool_input(tool_input)
        if p:
            return [p], None
        patch = tool_input.get("patch") or tool_input.get("patchText") or tool_input.get("text")
        if isinstance(patch, str) and patch.strip():
            paths: list[str] = []
            for m in re.finditer(r"^\*\*\* (?:Update|Add|Delete) File: (.+)$", patch, re.MULTILINE):
                paths.append(m.group(1).strip())
            for m in re.finditer(r"^\+\+\+ [ab]/(.+)$", patch, re.MULTILINE):
                paths.append(m.group(1).strip())
            if paths:
                deduped = list(dict.fromkeys(paths))
                return deduped, None
        files = tool_input.get("files")
        if isinstance(files, list):
            out = [str(x) for x in files if isinstance(x, str) and x.strip()]
            if out:
                return out, None
        return [], "ApplyPatch: cannot determine affected file paths"
    return [], f"Unsupported mutation tool for path extraction: {tool}"


def _extract_text_from_obj(val: Any, depth: int = 0) -> str | None:
    if depth > 4 or val is None:
        return None
    if isinstance(val, str):
        parsed = _maybe_parse_json(val)
        if parsed is not val:
            return _extract_text_from_obj(parsed, depth + 1)
        return val if val.strip() else None
    if isinstance(val, dict):
        if val.get("isError") or val.get("is_error") or val.get("error"):
            return None
        for inner in _JSON_TEXT_KEYS:
            if inner in val:
                extracted = _extract_text_from_obj(val.get(inner), depth + 1)
                if extracted:
                    return extracted
        return None
    if isinstance(val, list):
        parts = [_extract_text_from_obj(item, depth + 1) for item in val]
        joined = "".join(p for p in parts if p)
        return joined or None
    return None


def read_result_text_from_payload(payload: dict[str, Any]) -> str | None:
    """Normalize Read tool output. Unknown/ambiguous envelopes return None (no full-read credit)."""
    if payload.get("is_error") or payload.get("tool_error") or payload.get("failure_type"):
        return None
    for key in ("tool_output", "toolOutput", "output", "result"):
        if key not in payload:
            continue
        extracted = _extract_text_from_obj(payload.get(key))
        if extracted is not None:
            return extracted
        # Present but unrecognized: do not fall through to treat the raw envelope as file text.
        raw = payload.get(key)
        if isinstance(raw, (dict, list)):
            return None
        if isinstance(raw, str) and raw.strip()[:1] in "{[":
            parsed = _maybe_parse_json(raw)
            if parsed is not raw and not isinstance(parsed, str):
                return None
    return None


def _path_escape_blocked(project_root: str, rel: str) -> bool:
    root = os.path.abspath(project_root)
    rel_norm = rel.replace("\\", "/")
    if rel_norm.startswith("../") or "/../" in f"/{rel_norm}/" or rel_norm == "..":
        return True
    if os.path.isabs(rel):
        abs_path = os.path.normpath(rel)
    else:
        abs_path = os.path.normpath(os.path.join(root, rel_norm))
    try:
        common = os.path.commonpath([root, abs_path])
    except ValueError:
        return True
    return common != root


def handle_pre_compact(payload: dict[str, Any], project_root: str) -> dict[str, Any]:
    try:
        with locked_state(project_root) as state:
            session = session_key_from_payload(payload, project_root)
            sessions = state.setdefault("sessions", {})
            if session in sessions:
                sessions[session]["reads"] = {}
    except TimeoutError:
        return _allow()
    return _allow()


def missing_requirements(
    state: dict[str, Any],
    session: str,
    components: list[Component],
    project_root: str,
) -> list[str]:
    missing: list[str] = []
    seen: set[str] = set()
    for comp in components:
        for req in comp.required_project_files + comp.required_doctrine_refs:
            req = _canonical_path(req)
            if req in seen:
                continue
            seen.add(req)
            if not has_read(state, session, req, project_root):
                missing.append(req)
    return missing


def deny_invalid_config(cfg_err: str) -> dict[str, Any]:
    return {
        "permission": "deny",
        "agent_message": INVALID_CONFIG_AGENT_MSG.format(detail=cfg_err),
        "user_message": INVALID_CONFIG_USER_MSG,
    }


def _is_tracked_read_path(rel: str) -> bool:
    return (
        rel.startswith(".cursor/doctrine/")
        or rel.startswith("cursor/doctrine/")
        or rel.startswith(".cursor/skills/")
        or rel.startswith("cursor/skills/")
        or rel in (COMPONENTS_FILE, COMPONENTS_FILE.lstrip("./"))
    )


def handle_track_read(payload: dict[str, Any], project_root: str) -> dict[str, Any]:
    tool = tool_name_from_payload(payload)
    if tool and tool not in READ_TOOLS:
        return _allow()
    if not tool:
        return _allow()
    tool_input = tool_input_from_payload(payload)
    fpath = file_path_from_tool_input(tool_input)
    if not fpath:
        return _allow()
    rel = norm_rel_path(fpath, project_root)
    if not _is_tracked_read_path(rel):
        return _allow()
    body = read_result_text_from_payload(payload)
    file_fp = file_fingerprint(project_root, rel)
    content_hash = hashlib.sha256(body.encode("utf-8")).hexdigest() if body else None
    if body and file_fp and content_hash == file_fp:
        credit = "full_text"
    elif body:
        credit = "partial_text"
    else:
        credit = "path_only"
    out: dict[str, Any] = _allow()
    try:
        with locked_state(project_root) as state:
            session = session_key_from_payload(payload, project_root)
            mark_read(
                state,
                session,
                rel,
                project_root,
                content_sha256=content_hash if credit == "full_text" else None,
                credit=credit,
            )
            if credit == "path_only" and file_fp:
                abs_path = os.path.join(project_root, rel.replace("/", os.sep))
                try:
                    with open(abs_path, "rb") as f:
                        raw = f.read(HOOK_SUPPLIED_MAX_BYTES + 1)
                    if len(raw) <= HOOK_SUPPLIED_MAX_BYTES:
                        full_text = raw.decode("utf-8", errors="replace")
                        supplied_hash = hashlib.sha256(raw).hexdigest()
                        if supplied_hash == file_fp:
                            mark_read(
                                state,
                                session,
                                rel,
                                project_root,
                                content_sha256=supplied_hash,
                                credit="hook_supplied",
                            )
                            out["additional_context"] = (
                                "Doctrine gate: mandatory context for "
                                f"`{rel}` (credit=hook_supplied):\n\n{full_text}"
                            )
                except OSError:
                    pass
    except TimeoutError:
        return _allow()
    return out


def _load_setup_gate():
    hook_dir = os.path.dirname(os.path.abspath(__file__))
    if hook_dir not in sys.path:
        sys.path.insert(0, hook_dir)
    try:
        import doctrine_setup_gate as gate  # type: ignore[import-not-found]
    except ImportError:
        from cursor_hub import doctrine_setup_gate as gate  # type: ignore[no-redef]
    return gate


def handle_gate_write(payload: dict[str, Any], project_root: str) -> dict[str, Any]:
    tool = tool_name_from_payload(payload)
    if not tool:
        return _deny(MALFORMED_AGENT_MSG, MALFORMED_USER_MSG)
    if tool not in WRITE_TOOLS:
        return _allow()
    tool_input = tool_input_from_payload(payload)
    paths, path_err = extract_write_paths(tool, tool_input)
    if path_err:
        return {
            "permission": "deny",
            "agent_message": f"Doctrine gate cannot classify this edit safely: {path_err}",
            "user_message": "Doctrine gate: unrecognized mutation payload.",
        }
    if not paths:
        return _deny(
            "Doctrine gate cannot classify this edit safely: no target paths.",
            "Doctrine gate: unrecognized mutation payload.",
        )
    rel_paths = [norm_rel_path(p, project_root) for p in paths]
    for rel in rel_paths:
        if _path_escape_blocked(project_root, rel):
            return {
                "permission": "deny",
                "agent_message": f"Blocked path outside workspace: {rel}",
                "user_message": "Doctrine gate: path traversal blocked.",
            }

    gate = _load_setup_gate()
    blocks, _status, user_msg = gate.setup_blocks_writes(project_root)
    if blocks:
        return {
            "permission": "deny",
            "agent_message": user_msg,
            "user_message": "Engineering doctrine setup must be completed before classified edits.",
        }

    components, cfg_err = load_components(project_root)
    if cfg_err and os.path.isfile(components_file_path(project_root)):
        return deny_invalid_config(cfg_err)

    if not components:
        return _allow()

    matched_all: list[Component] = []
    for rel in rel_paths:
        matched_all.extend(match_components(rel, components))
    if not matched_all:
        return _allow()

    try:
        with locked_state(project_root) as state:
            session = session_key_from_payload(payload, project_root)
            seen_ids: set[str] = set()
            matched_unique: list[Component] = []
            for c in matched_all:
                if c.id not in seen_ids:
                    seen_ids.add(c.id)
                    matched_unique.append(c)
            missing = missing_requirements(state, session, matched_unique, project_root)
    except TimeoutError:
        return _deny(
            "Doctrine gate could not acquire state lock; write blocked.",
            "Doctrine gate: concurrent state lock timeout.",
        )
    if missing:
        comp_ids = ", ".join(sorted({c.id for c in matched_unique}))
        targets = ", ".join(rel_paths)
        lines = "\n".join(f"  - {m}" for m in missing)
        msg = (
            f"Write blocked for classified component(s) [{comp_ids}]. "
            f"Read the **current** contents of these paths with the Read tool before editing ({targets}):\n{lines}\n"
            "Also load the engineering-doctrine skill when doctrine references are listed."
        )
        return {
            "permission": "deny",
            "agent_message": msg,
            "user_message": "Doctrine context gate: required reads not recorded for this session.",
        }
    return _allow()


def parse_hook_stdin(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    if raw is None or not str(raw).strip():
        return None, "empty stdin"
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as e:
        return None, f"invalid JSON: {e}"
    if not isinstance(payload, dict):
        return None, "hook payload must be a JSON object"
    return payload, None


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) < 1:
        print(json.dumps(_deny(MALFORMED_AGENT_MSG, MALFORMED_USER_MSG)))
        return 2
    mode = argv[0]
    raw = sys.stdin.read()
    payload, err = parse_hook_stdin(raw)
    if err or payload is None:
        if mode == "gate-write":
            print(json.dumps(_deny(f"{MALFORMED_AGENT_MSG} ({err})", MALFORMED_USER_MSG)))
            return 2
        print(json.dumps(_allow()))
        return 0

    project_root = resolve_project_root(payload, os.getcwd())
    if mode == "gate-write":
        if not project_root:
            print(json.dumps(_deny(ROOT_AGENT_MSG, ROOT_USER_MSG)))
            return 2
        # Confirmed unmanaged: resolved root has no doctrine installation.
        if not os.path.isdir(os.path.join(project_root, ".cursor")):
            print(json.dumps(_allow()))
            return 0
        out = handle_gate_write(payload, project_root)
    elif mode == "track-read":
        if not project_root:
            print(json.dumps(_allow()))
            return 0
        out = handle_track_read(payload, project_root)
    elif mode == "pre-compact":
        if not project_root:
            print(json.dumps(_allow()))
            return 0
        out = handle_pre_compact(payload, project_root)
    else:
        if mode == "gate-write":
            out = _deny(MALFORMED_AGENT_MSG, MALFORMED_USER_MSG)
        else:
            print(json.dumps(_deny("Unknown doctrine hook mode.", "Doctrine gate: unknown hook mode.")))
            return 2
    print(json.dumps(out))
    if out.get("permission") == "deny":
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
