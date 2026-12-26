"""Probabilistic intent recording and deterministic task-state bootstrap."""
from __future__ import annotations

import hashlib
import os
import re
import time
from typing import Any

from .bindings import worktree_id
from .io import atomic_write_json, read_json
from .task import TaskError, define_task, get_active_task_id, list_tasks, load_task, narrow_authorization, start_task

PROMPT_EXCERPT_LIMIT = 240
PROMPT_RETENTION_SECONDS = 7 * 24 * 3600
PROMPT_RETENTION_COUNT = 20

RESTRICT_RE = re.compile(
    r"\b(do not|don't|dont|without)\b.{0,40}\b(change|modify|edit|write|implement|refactor|fix|alter|touch)\b"
    r"|\b(read[- ]only|no source writes|do not change anything|don't change anything)\b",
    re.I,
)
QUESTION_RE = re.compile(
    r"^(what|why|how|when|where|who|explain|describe|summarize|summarise)\b"
    r"|\bhow would you\b"
    r"|\bwhat changes would you\b"
    r"|\bexplain how to\b",
    re.I,
)
REVIEW_RE = re.compile(r"\b(review this|review the|code review|review current|reviewing)\b", re.I)
INVESTIGATE_RE = re.compile(
    r"\b(investigat\w*|research\w*|analy[sz]\w*|diagnos\w*)\b|\bwhy does\b|\bwhat is causing\b",
    re.I,
)
FOLLOW_UP_RE = re.compile(r"^(also|and|then|continue|now|please|go ahead|proceed)\b", re.I)
PURE_CONTINUE_RE = re.compile(r"^(please\s+)?(continue|go ahead|proceed)\b", re.I)
IMPLEMENT_IMPERATIVE_RE = re.compile(
    r"^(please\s+)?(fix|implement|repair|add|refactor|patch|correct|migrate|update|change|write)\b",
    re.I,
)
IMPLEMENT_VERB_RE = re.compile(
    r"\b(fix|implement|repair|add|refactor|patch|correct|migrate|update|change|write)\b",
    re.I,
)


def _safe_id(value: str | None) -> str:
    raw = (value or "unbound").strip() or "unbound"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    cleaned = re.sub(r"[^A-Za-z0-9._-]", "_", raw)[:40]
    return f"{cleaned}-{digest}"


def prompt_dir(root: str) -> str:
    return os.path.join(os.path.abspath(root), ".cursor", "harness", "prompts")


def last_prompt_path(root: str, conversation_id: str | None = None) -> str:
    """Per-conversation prompt record. The historical shared last_prompt.json is unused."""
    return os.path.join(prompt_dir(root), _safe_id(conversation_id) + ".json")


def _excerpt(prompt: str) -> str:
    text = " ".join((prompt or "").split())
    if len(text) <= PROMPT_EXCERPT_LIMIT:
        return text
    return text[:PROMPT_EXCERPT_LIMIT]


def _prune_prompts(root: str) -> None:
    directory = prompt_dir(root)
    if not os.path.isdir(directory):
        return
    now = time.time()
    records: list[tuple[float, str]] = []
    for name in os.listdir(directory):
        if not name.endswith(".json"):
            continue
        path = os.path.join(directory, name)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            continue
        if now - mtime > PROMPT_RETENTION_SECONDS:
            try:
                os.remove(path)
            except OSError:
                pass
            continue
        records.append((mtime, path))
    records.sort(reverse=True)
    for _, path in records[PROMPT_RETENTION_COUNT:]:
        try:
            os.remove(path)
        except OSError:
            pass


def classify_prompt(prompt: str) -> dict[str, Any]:
    """Classify a prompt. Ambiguous or restricted intent does not grant writes."""
    text = (prompt or "").strip()
    if not text:
        return {
            "managed": False,
            "intent": "explain",
            "task_class": "investigation",
            "authorize_writes": False,
            "ambiguous": True,
        }
    restricted = bool(RESTRICT_RE.search(text))
    question = bool(QUESTION_RE.search(text))
    review = bool(REVIEW_RE.search(text))
    investigate = bool(INVESTIGATE_RE.search(text))
    imperative = bool(IMPLEMENT_IMPERATIVE_RE.search(text))
    follow_up = bool(FOLLOW_UP_RE.search(text))
    pure_continue = bool(PURE_CONTINUE_RE.search(text)) and not (
        question or review or investigate or restricted or bool(re.search(r"\breview\b", text, re.I))
    )
    follow_up_implement = follow_up and bool(IMPLEMENT_VERB_RE.search(text)) and not (
        question or review or investigate or restricted
    )
    if restricted:
        return {
            "managed": True,
            "intent": "investigate",
            "task_class": "investigation",
            "authorize_writes": False,
            "restricted": True,
            "follow_up": follow_up,
            "pure_continue": False,
        }
    if question or review or (investigate and not imperative and not follow_up_implement):
        intent = "review" if review and not investigate else ("explain" if question and not investigate else "investigate")
        managed = intent != "explain"
        return {
            "managed": managed,
            "intent": intent,
            "task_class": "review" if intent == "review" else "investigation",
            "authorize_writes": False,
            "follow_up": follow_up,
            "pure_continue": False,
        }
    if (imperative or follow_up_implement) and not question:
        task_class = "bug" if re.search(r"\b(fix|bug|repair|correct)\b", text, re.I) else "feature"
        if re.search(r"\brefactor\b", text, re.I):
            task_class = "refactor"
        if re.search(r"\b(performance|latency|throughput)\b", text, re.I):
            task_class = "performance"
        if re.search(r"\b(concurren|race|lock)\b", text, re.I):
            task_class = "concurrency"
        return {
            "managed": True,
            "intent": "implement",
            "task_class": task_class,
            "authorize_writes": True,
            "follow_up": follow_up,
            "pure_continue": False,
        }
    return {
        "managed": False,
        "intent": "explain",
        "task_class": "investigation",
        "authorize_writes": False,
        "ambiguous": True,
        "follow_up": follow_up,
        "pure_continue": pure_continue,
    }


def record_prompt(root: str, payload: dict[str, Any]) -> dict[str, Any]:
    conversation_id = payload.get("conversation_id") or payload.get("session_id")
    conv = str(conversation_id) if conversation_id else None
    prompt = str(payload.get("prompt") or payload.get("text") or "")
    classified = classify_prompt(prompt)
    data = {
        "conversation_id": conv,
        "worktree": worktree_id(root),
        "prompt_sha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "prompt_excerpt": _excerpt(prompt),
        "classification": classified,
        "hook_event_name": payload.get("hook_event_name"),
        "recorded_at": time.time(),
    }
    os.makedirs(prompt_dir(root), exist_ok=True)
    atomic_write_json(last_prompt_path(root, conv), data)
    _prune_prompts(root)
    reconcile_prompt(root, conv, classified)
    return data


def load_last_prompt(root: str, conversation_id: str | None) -> dict[str, Any] | None:
    path = last_prompt_path(root, conversation_id)
    if not os.path.isfile(path):
        return None
    try:
        data = read_json(path)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    if conversation_id and data.get("conversation_id") not in (None, conversation_id):
        return None
    if data.get("worktree") and data.get("worktree") != worktree_id(root):
        return None
    return data


def reconcile_prompt(root: str, conversation_id: str | None, classified: dict[str, Any]) -> dict[str, Any] | None:
    """Reconcile a new prompt with the bound task. Historical write authority is not inherited silently."""
    task_id = get_active_task_id(root, conversation_id)
    if not task_id:
        return None
    try:
        task = load_task(root, task_id)
    except TaskError:
        return None
    if classified.get("authorize_writes"):
        return {"action": "continue", "task_id": task_id}
    if classified.get("pure_continue"):
        return {"action": "continue", "task_id": task_id}
    if task.get("authorize_writes"):
        reason = (
            "explicit restriction in subsequent prompt"
            if classified.get("restricted")
            else "subsequent prompt did not authorize source writes"
        )
        narrow_authorization(root, task_id, reason=reason)
        return {"action": "narrow", "task_id": task_id}
    return {"action": "continue", "task_id": task_id}


def ensure_task_for_write(root: str, conversation_id: str | None) -> dict[str, Any]:
    """Ensure durable task state exists before a managed source write.

    Classification is probabilistic. Absence of task state is mechanical.
    """
    last = load_last_prompt(root, conversation_id)
    classified = (last or {}).get("classification") or classify_prompt(str((last or {}).get("prompt_excerpt") or ""))
    existing = get_active_task_id(root, conversation_id)
    if existing:
        try:
            task = load_task(root, existing)
        except TaskError as e:
            return {"ok": False, "reason": str(e)}
        if last and not classified.get("authorize_writes") and task.get("authorize_writes") and not classified.get(
            "pure_continue"
        ):
            narrow_authorization(root, existing, reason="current prompt does not authorize source writes")
            return {
                "ok": False,
                "reason": (
                    f"Task {existing} no longer authorizes source writes after the current prompt. "
                    "Start or define an implementation task if writes are required."
                ),
            }
        return {"ok": True, "task_id": existing, "created": False}
    if not classified.get("managed") or not classified.get("authorize_writes"):
        return {
            "ok": False,
            "reason": (
                "No durable harness task is bound to this conversation, and the recorded prompt "
                "does not clearly authorize source modification. "
                "Managed source edits require `cursor-hub task start` or a clearly authorized implementation prompt."
            ),
        }
    objective = str((last or {}).get("prompt_excerpt") or "unspecified managed change")
    try:
        task = start_task(
            root,
            objective=objective,
            task_class=str(classified.get("task_class") or "feature"),
            conversation_id=conversation_id,
            intent="implement",
            authorize_writes=True,
            acceptance=[objective] if classified.get("task_class") != "mechanical" else None,
        )
        define_task(
            root,
            task["task_id"],
            scope={"summary": objective, "allowed_paths": [], "protected_paths": []},
        )
    except TaskError as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, "task_id": task["task_id"], "created": True, "task": task}


def session_context(root: str, conversation_id: str | None) -> str:
    task_id = get_active_task_id(root, conversation_id)
    if task_id:
        return (
            f"cursor-hub: conversation is bound to task {task_id}. "
            "Resume that task; do not start a duplicate."
        )
    open_tasks = [t for t in list_tasks(root) if t.get("status") not in {"ACCEPTED", "CANCELLED", "BUDGET_EXHAUSTED"}]
    if open_tasks:
        ids = ", ".join(str(t["task_id"]) for t in open_tasks[:5])
        return (
            "cursor-hub: interrupted tasks exist ("
            + ids
            + "). Resume explicitly with `cursor-hub task resume <id>` if this conversation continues that work."
        )
    return (
        "cursor-hub delivery harness is installed. Investigation does not authorize writes. "
        "Managed implementation requires durable task state before source edits."
    )
