"""CLI handlers for verification, tasks, profiles, and continuation."""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .config import ConfigError, detect_starter_config, load_verification_config
from .continuation import continuation_decision, evaluate_task, run_task_verification
from .fingerprint import fingerprint_source_state
from .io import atomic_write_json
from .task import TASK_CLASSES, TaskError, load_task, start_task, transition
from .verify import run_verification


def _root(args: argparse.Namespace) -> str:
    return os.path.abspath(getattr(args, "target", None) or os.getcwd())


def cmd_fingerprint(args: argparse.Namespace) -> int:
    data = fingerprint_source_state(_root(args))
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print(data["fingerprint"])
        print(f"files: {data['file_count']}")
    return 0


def cmd_verify_init(args: argparse.Namespace) -> int:
    root = _root(args)
    path = os.path.join(root, ".cursor", "harness", "verification.json")
    if os.path.isfile(path) and not args.force:
        print(f"Refusing to overwrite existing {path} (use --force).", file=sys.stderr)
        return 1
    try:
        cfg = detect_starter_config(root)
    except ConfigError as e:
        print(str(e), file=sys.stderr)
        return 1
    if args.dry_run:
        print(json.dumps(cfg, indent=2))
        return 0
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write_json(path, cfg)
    print(f"Wrote starter verification config: {path}")
    print("Edit the commands so they match this project and CI. Do not enable all Cargo features blindly.")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    root = _root(args)
    task_id = args.task or "adhoc"
    try:
        load_verification_config(root)
    except ConfigError as e:
        print(str(e), file=sys.stderr)
        return 2
    if args.task:
        result = run_task_verification(root, args.task, level=args.level)
    else:
        result = run_verification(root, task_id=task_id, level=args.level, check_ids=args.check)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def cmd_task_start(args: argparse.Namespace) -> int:
    try:
        task = start_task(
            _root(args),
            objective=args.objective,
            task_class=args.task_class,
            acceptance=args.accept or [],
            scope=args.scope,
            conversation_id=args.conversation_id,
            authorize_writes=False if args.investigate else None,
        )
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(task, indent=2))
    return 0


def cmd_task_status(args: argparse.Namespace) -> int:
    root = _root(args)
    try:
        task = load_task(root, args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(task, indent=2))
    return 0


def cmd_task_eval(args: argparse.Namespace) -> int:
    try:
        report = evaluate_task(_root(args), args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report.get("outcome") == "READY" else 1


def cmd_task_transition(args: argparse.Namespace) -> int:
    try:
        task = transition(_root(args), args.task, args.status, args.note or "")
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"task_id": task["task_id"], "status": task["status"]}, indent=2))
    return 0


def cmd_profile(args: argparse.Namespace) -> int:
    root = _root(args)
    path = os.path.join(root, ".cursor", "harness", "profile.json")
    if args.profile_cmd == "show":
        if not os.path.isfile(path):
            print(json.dumps({"profile": "delivery", "source": "default"}, indent=2))
            return 0
        with open(path, encoding="utf-8") as f:
            print(f.read())
        return 0
    profile = args.profile_cmd
    payload = {
        "profile": profile,
        "updated_by": "cursor-hub profile",
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write_json(path, payload)
    print(json.dumps(payload, indent=2))
    rule = os.path.join(root, ".cursor", "rules", "senior-teacher.mdc")
    if profile == "learning":
        print("Install the learning pack to enable Senior Teacher: cursor-hub install learning .")
    else:
        if os.path.isfile(rule):
            os.remove(rule)
            print("Removed .cursor/rules/senior-teacher.mdc for the delivery profile.")
        print("Delivery is the default.")
    return 0


def cmd_stop_hook(_args: argparse.Namespace) -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        print("{}")
        return 0
    if not isinstance(payload, dict):
        print("{}")
        return 0
    from cursor_hub.doctrine_enforcement import resolve_project_root

    root = resolve_project_root(payload, os.getcwd()) or os.getcwd()
    print(json.dumps(continuation_decision(root, payload)))
    return 0


def configure_parser(subparsers: argparse._SubParsersAction) -> None:
    fp = subparsers.add_parser("fingerprint", help="Print the current source-state fingerprint")
    fp.add_argument("target", nargs="?", default=".")
    fp.add_argument("--json", action="store_true")
    fp.set_defaults(func=cmd_fingerprint)

    verify = subparsers.add_parser("verify", help="Run project-configured verification checks")
    verify.add_argument("target", nargs="?", default=".")
    verify.add_argument("--level", default="completion", choices=["fast", "completion", "specialized"])
    verify.add_argument("--task", help="Task id used to record evidence")
    verify.add_argument("--check", action="append", help="Run a specific check id (repeatable)")
    verify.set_defaults(func=cmd_verify)

    verify_init = subparsers.add_parser(
        "verify-init",
        help="Write a starter .cursor/harness/verification.json for a detected project type",
    )
    verify_init.add_argument("target", nargs="?", default=".")
    verify_init.add_argument("--force", action="store_true")
    verify_init.add_argument("--dry-run", action="store_true")
    verify_init.set_defaults(func=cmd_verify_init)

    task = subparsers.add_parser("task", help="Create and inspect durable harness tasks")
    task_sub = task.add_subparsers(dest="task_cmd", required=True)

    start = task_sub.add_parser("start", help="Create a durable task")
    start.add_argument("--objective", required=True)
    start.add_argument("--class", dest="task_class", required=True, choices=list(TASK_CLASSES))
    start.add_argument("--accept", action="append")
    start.add_argument("--scope")
    start.add_argument("--conversation-id")
    start.add_argument("--investigate", action="store_true", help="Do not authorize source writes")
    start.add_argument("target", nargs="?", default=".")
    start.set_defaults(func=cmd_task_start)

    status = task_sub.add_parser("status", help="Show a task record")
    status.add_argument("task")
    status.add_argument("target", nargs="?", default=".")
    status.set_defaults(func=cmd_task_status)

    ev = task_sub.add_parser("evaluate", help="Evaluate completion from recorded evidence")
    ev.add_argument("task")
    ev.add_argument("target", nargs="?", default=".")
    ev.set_defaults(func=cmd_task_eval)

    tr = task_sub.add_parser("transition", help="Apply a legal status transition")
    tr.add_argument("task")
    tr.add_argument("status")
    tr.add_argument("--note", default="")
    tr.add_argument("target", nargs="?", default=".")
    tr.set_defaults(func=cmd_task_transition)

    profile = subparsers.add_parser("profile", help="Show or set delivery/learning profile")
    profile.add_argument("profile_cmd", choices=["show", "delivery", "learning"])
    profile.add_argument("target", nargs="?", default=".")
    profile.set_defaults(func=cmd_profile)

    stop = subparsers.add_parser("stop-hook", help="Stop-hook continuation evaluator (stdin JSON)")
    stop.set_defaults(func=cmd_stop_hook)
