"""CLI handlers for verification, tasks, profiles, diagnostics, and continuation."""
from __future__ import annotations

import argparse
import json
import os
import sys

from cursor_hub.install_manifest import detect_local_modifications, load_manifest

from .config import ConfigError, detect_starter_config, load_verification_config
from .continuation import accept_task, continuation_decision, evaluate_task, mark_ready, run_task_verification
from .doctor import format_doctor, run_doctor
from .fingerprint import fingerprint_source_state
from .io import atomic_write_json
from .task import (
    TASK_CLASSES,
    TaskError,
    attach_criterion_evidence,
    cancel_task,
    define_task,
    list_tasks,
    load_task,
    record_judgment,
    record_review,
    resolve_finding,
    resume_task,
    start_task,
    transition,
)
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
        result = run_task_verification(root, args.task, level=args.level, check_ids=args.check)
    else:
        result = run_verification(root, task_id=task_id, level=args.level, check_ids=args.check)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def cmd_task_start(args: argparse.Namespace) -> int:
    scope = None
    if args.scope or args.allow or args.protect:
        scope = {
            "summary": args.scope or args.objective,
            "allowed_paths": args.allow or [],
            "protected_paths": args.protect or [],
        }
    try:
        task = start_task(
            _root(args),
            objective=args.objective,
            task_class=args.task_class,
            acceptance=args.accept or [],
            scope=scope,
            conversation_id=args.conversation_id,
            authorize_writes=False if args.investigate else None,
            intent="investigate" if args.investigate else args.intent,
        )
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(task, indent=2))
    return 0


def cmd_task_status(args: argparse.Namespace) -> int:
    try:
        task = load_task(_root(args), args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(task, indent=2))
    return 0


def cmd_task_list(args: argparse.Namespace) -> int:
    print(json.dumps(list_tasks(_root(args)), indent=2))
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


def cmd_task_ready(args: argparse.Namespace) -> int:
    try:
        report = mark_ready(_root(args), args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


def cmd_task_accept(args: argparse.Namespace) -> int:
    try:
        task = accept_task(_root(args), args.task, authority=args.authority, human=bool(getattr(args, "human", False)))
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"task_id": task["task_id"], "status": task["status"], "acceptance": task.get("acceptance")}, indent=2))
    return 0


def cmd_task_cancel(args: argparse.Namespace) -> int:
    try:
        task = cancel_task(_root(args), args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"task_id": task["task_id"], "status": task["status"]}, indent=2))
    return 0


def cmd_task_resume(args: argparse.Namespace) -> int:
    root = _root(args)
    try:
        task = resume_task(root, args.task, conversation_id=args.conversation_id)
        report = evaluate_task(root, args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "task_id": task["task_id"],
                "status": task["status"],
                "source_fingerprint": report.get("source_fingerprint"),
                "stale": report.get("stale"),
                "next_action": task.get("next_action"),
                "budgets": {
                    "repair_attempt_count": task.get("repair_attempt_count"),
                    "verification_count": task.get("verification_count"),
                    "continuation_count": task.get("continuation_count"),
                    "review_cycle_count": task.get("review_cycle_count"),
                },
                "evaluation": report,
            },
            indent=2,
        )
    )
    return 0


def cmd_task_evidence(args: argparse.Namespace) -> int:
    root = _root(args)
    try:
        if args.criterion and args.judgment:
            task = record_judgment(root, args.task, args.criterion, args.judgment, authority=args.authority)
        elif args.criterion and args.check:
            task = attach_criterion_evidence(
                root,
                args.task,
                args.criterion,
                {"kind": "check", "check_id": args.check},
            )
        elif args.criterion and args.artifact:
            task = attach_criterion_evidence(
                root,
                args.task,
                args.criterion,
                {"kind": args.kind or "investigation_result", "artifact": args.artifact},
            )
        elif args.criterion and args.finding:
            task = attach_criterion_evidence(
                root,
                args.task,
                args.criterion,
                {"kind": "review_finding", "finding_id": args.finding},
            )
        else:
            task = load_task(root, args.task)
        report = evaluate_task(root, args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"acceptance_criteria": task.get("acceptance_criteria"), "evaluation": report}, indent=2))
    return 0


def cmd_task_findings(args: argparse.Namespace) -> int:
    root = _root(args)
    try:
        if args.resolve:
            task = resolve_finding(root, args.task, args.resolve, args.disposition, args.evidence or "")
        else:
            task = load_task(root, args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"findings": task.get("findings"), "review": task.get("review")}, indent=2))
    return 0


def cmd_task_review(args: argparse.Namespace) -> int:
    findings = json.loads(args.findings) if args.findings else []
    try:
        task = record_review(
            _root(args),
            args.task,
            reviewer=args.reviewer,
            outcome=args.outcome,
            findings=findings,
            provenance=args.provenance,
            independent=not args.self_review,
        )
    except (TaskError, json.JSONDecodeError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(task.get("review"), indent=2))
    return 0


def cmd_task_define(args: argparse.Namespace) -> int:
    scope = None
    if args.scope or args.allow or args.protect:
        scope = {
            "summary": args.scope or "",
            "allowed_paths": args.allow or [],
            "protected_paths": args.protect or [],
        }
    try:
        task = define_task(
            _root(args),
            args.task,
            acceptance=args.accept or None,
            scope=scope,
            objective=args.objective,
            components=args.component or None,
            authorize_requirement_change=bool(args.authorize_requirement_change),
        )
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps(task, indent=2))
    return 0


def cmd_task_report(args: argparse.Namespace) -> int:
    root = _root(args)
    try:
        task = load_task(root, args.task)
        report = evaluate_task(root, args.task)
    except TaskError as e:
        print(str(e), file=sys.stderr)
        return 1
    print(json.dumps({"task": task, "evaluation": report}, indent=2))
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
    rel = ".cursor/rules/senior-teacher.mdc"
    if profile == "learning":
        print("Install the learning pack to enable Senior Teacher: cursor-hub install learning .")
        if os.path.isfile(rule):
            print("Learning rule is present.")
        else:
            print("Learning rule is not installed; profile file alone does not activate Senior Teacher.")
    else:
        manifest = load_manifest(root)
        owned = (manifest or {}).get("owned_files") or {}
        if os.path.isfile(rule):
            if rel not in owned:
                print("Preserved .cursor/rules/senior-teacher.mdc because it is not verified hub-owned.")
            else:
                mods = detect_local_modifications(root, {"owned_files": {rel: owned[rel]}})
                if mods:
                    print("Preserved locally modified .cursor/rules/senior-teacher.mdc.")
                else:
                    os.remove(rule)
                    print("Removed unmodified hub-owned .cursor/rules/senior-teacher.mdc for the delivery profile.")
        print("Delivery is the default.")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    report = run_doctor(_root(args))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_doctor(report))
    failed = any(item.get("status") == "FAIL" for section in report.values() for item in section.values())
    return 1 if failed else 0


def cmd_stop_hook(_args: argparse.Namespace) -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        print("Harness stop-hook: malformed JSON input.", file=sys.stderr)
        print(json.dumps({}))
        return 0
    if not isinstance(payload, dict):
        print("Harness stop-hook: payload must be a JSON object.", file=sys.stderr)
        print(json.dumps({}))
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
    start.add_argument("--allow", action="append")
    start.add_argument("--protect", action="append")
    start.add_argument("--conversation-id")
    start.add_argument("--intent", choices=["implement", "investigate", "review"])
    start.add_argument("--investigate", action="store_true", help="Do not authorize source writes")
    start.add_argument("target", nargs="?", default=".")
    start.set_defaults(func=cmd_task_start)

    status = task_sub.add_parser("status", help="Show a task record")
    status.add_argument("task")
    status.add_argument("target", nargs="?", default=".")
    status.set_defaults(func=cmd_task_status)

    listing = task_sub.add_parser("list", help="List durable tasks")
    listing.add_argument("target", nargs="?", default=".")
    listing.set_defaults(func=cmd_task_list)

    ev = task_sub.add_parser("evaluate", help="Evaluate completion from recorded evidence")
    ev.add_argument("task")
    ev.add_argument("target", nargs="?", default=".")
    ev.set_defaults(func=cmd_task_eval)

    tr = task_sub.add_parser("transition", help="Apply a legal non-guarded status transition")
    tr.add_argument("task")
    tr.add_argument("status")
    tr.add_argument("--note", default="")
    tr.add_argument("target", nargs="?", default=".")
    tr.set_defaults(func=cmd_task_transition)

    ready = task_sub.add_parser("mark-ready", help="Mark READY only if prerequisites are satisfied")
    ready.add_argument("task")
    ready.add_argument("target", nargs="?", default=".")
    ready.set_defaults(func=cmd_task_ready)

    acc = task_sub.add_parser("accept", help="Accept a READY task with fresh evidence")
    acc.add_argument("task")
    acc.add_argument("--authority", default="cli")
    acc.add_argument("--human", action="store_true", help="Record explicit human acceptance")
    acc.add_argument("target", nargs="?", default=".")
    acc.set_defaults(func=cmd_task_accept)

    cancel = task_sub.add_parser("cancel", help="Cancel a task and release its binding")
    cancel.add_argument("task")
    cancel.add_argument("target", nargs="?", default=".")
    cancel.set_defaults(func=cmd_task_cancel)

    resume = task_sub.add_parser("resume", help="Resume an interrupted task in this worktree")
    resume.add_argument("task")
    resume.add_argument("--conversation-id")
    resume.add_argument("target", nargs="?", default=".")
    resume.set_defaults(func=cmd_task_resume)

    evidence = task_sub.add_parser("evidence", help="Inspect or attach acceptance-criterion evidence")
    evidence.add_argument("task")
    evidence.add_argument("--criterion")
    evidence.add_argument("--check")
    evidence.add_argument("--judgment")
    evidence.add_argument("--artifact")
    evidence.add_argument("--kind", choices=["investigation_result", "benchmark", "review_finding"])
    evidence.add_argument("--finding")
    evidence.add_argument("--authority", default="cli_operator")
    evidence.add_argument("target", nargs="?", default=".")
    evidence.set_defaults(func=cmd_task_evidence)

    define = task_sub.add_parser("define", help="Record acceptance criteria, scope, and objective for a task")
    define.add_argument("task")
    define.add_argument("--accept", action="append")
    define.add_argument("--scope")
    define.add_argument("--allow", action="append")
    define.add_argument("--protect", action="append")
    define.add_argument("--objective")
    define.add_argument("--component", action="append")
    define.add_argument("--authorize-requirement-change", action="store_true")
    define.add_argument("target", nargs="?", default=".")
    define.set_defaults(func=cmd_task_define)

    findings = task_sub.add_parser("findings", help="Inspect or dispose review findings")
    findings.add_argument("task")
    findings.add_argument("--resolve")
    findings.add_argument("--disposition", default="RESOLVED", choices=["RESOLVED", "REJECTED", "REVALIDATED"])
    findings.add_argument("--evidence", default="")
    findings.add_argument("target", nargs="?", default=".")
    findings.set_defaults(func=cmd_task_findings)

    review = task_sub.add_parser("record-review", help="Record an independent review bound to current source")
    review.add_argument("task")
    review.add_argument("--reviewer", required=True)
    review.add_argument("--outcome", required=True)
    review.add_argument("--findings", help="JSON list of findings")
    review.add_argument("--provenance", default="manual")
    review.add_argument("--self-review", action="store_true")
    review.add_argument("target", nargs="?", default=".")
    review.set_defaults(func=cmd_task_review)

    report = task_sub.add_parser("report", help="Show task state and completion evaluation")
    report.add_argument("task")
    report.add_argument("target", nargs="?", default=".")
    report.set_defaults(func=cmd_task_report)

    profile = subparsers.add_parser("profile", help="Show or set delivery/learning profile")
    profile.add_argument("profile_cmd", choices=["show", "delivery", "learning"])
    profile.add_argument("target", nargs="?", default=".")
    profile.set_defaults(func=cmd_profile)

    doctor = subparsers.add_parser("doctor", help="Read-only installation and harness diagnostics")
    doctor.add_argument("target", nargs="?", default=".")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    stop = subparsers.add_parser("stop-hook", help="Stop-hook continuation evaluator (stdin JSON)")
    stop.set_defaults(func=cmd_stop_hook)
