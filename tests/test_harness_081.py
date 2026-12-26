#!/usr/bin/env python3
"""Regression tests for cursor-hub 0.8.1 correctness and lifecycle integrity."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

_REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from cursor_hub import installer
from cursor_hub.cli import cmd_uninstall
from cursor_hub.harness.bootstrap import classify_prompt, ensure_task_for_write, record_prompt
from cursor_hub.harness.continuation import accept_task, continuation_decision, evaluate_task, mark_ready, run_task_verification
from cursor_hub.harness.fingerprint import fingerprint_source_state
from cursor_hub.harness.task import (
    TaskError,
    get_active_task_id,
    load_task,
    mutate_task,
    record_judgment,
    record_review,
    resume_task,
    start_task,
    transition,
)
from cursor_hub.harness.verify import classify_failure, run_verification
from cursor_hub.harness.write_gate import handle_write_gate
from cursor_hub.install_manifest import load_manifest, write_manifest
from cursor_hub.install_plan import migrate_manifest
from tools.validate_workflow_design_log import file_has_workflow_stamp_for_step


def _write_config(root: str, checks: dict, extra: dict | None = None) -> None:
    path = os.path.join(root, ".cursor", "harness", "verification.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {
        "version": 1,
        "working_directory": ".",
        "timeout_seconds": 30,
        "checks": checks,
        "levels": {"fast": list(checks)[:1], "completion": list(checks)},
        "task_classes": {
            "mechanical": {"completion": list(checks)},
            "bug": {"completion": list(checks)},
            "feature": {"completion": list(checks)},
            "investigation": {"completion": []},
        },
        "repair": {
            "max_attempts": 3,
            "max_identical_failures": 2,
            "max_review_cycles": 2,
            "max_verifications": 20,
            "max_continuations": 5,
        },
    }
    if extra:
        data.update(extra)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class InstallSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.target = tempfile.mkdtemp(prefix="hub-own-")

    def tearDown(self) -> None:
        shutil.rmtree(self.target, ignore_errors=True)

    def _seed_project_files(self) -> None:
        rules = os.path.join(self.target, ".cursor", "rules")
        agents = os.path.join(self.target, ".cursor", "agents")
        hooks = os.path.join(self.target, ".cursor", "hooks")
        os.makedirs(rules)
        os.makedirs(agents)
        os.makedirs(hooks)
        with open(os.path.join(rules, "company-policy.mdc"), "w", encoding="utf-8") as f:
            f.write("company\n")
        with open(os.path.join(agents, "custom-reviewer.md"), "w", encoding="utf-8") as f:
            f.write("custom\n")
        with open(os.path.join(hooks, "custom-security-hook.py"), "w", encoding="utf-8") as f:
            f.write("print('custom')\n")
        with open(os.path.join(self.target, ".cursor", "hooks.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "version": 1,
                    "hooks": {"beforeShellExecution": [{"command": ".cursor/hooks/custom-security-hook.py"}]},
                },
                f,
            )

    def test_preexisting_project_files_survive_install_and_uninstall(self) -> None:
        self._seed_project_files()
        rc = installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        self.assertEqual(rc, 0)
        manifest = load_manifest(self.target)
        owned = manifest["owned_files"]
        self.assertNotIn(".cursor/rules/company-policy.mdc", owned)
        self.assertNotIn(".cursor/agents/custom-reviewer.md", owned)
        self.assertNotIn(".cursor/hooks/custom-security-hook.py", owned)
        self.assertNotIn(".cursor/hooks.json", owned)
        ns = type("A", (), {"target": self.target, "dry_run": False})()
        self.assertEqual(cmd_uninstall(ns), 0)
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "rules", "company-policy.mdc")))
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "agents", "custom-reviewer.md")))
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "hooks", "custom-security-hook.py")))
        with open(os.path.join(self.target, ".cursor", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)
        commands = [e.get("command") for e in hooks["hooks"].get("beforeShellExecution", [])]
        self.assertIn(".cursor/hooks/custom-security-hook.py", commands)
        stop_cmds = [e.get("command") for e in hooks.get("hooks", {}).get("stop", [])]
        self.assertFalse(any("harness_stop.py" in str(c) for c in stop_cmds))

    def test_incremental_install_preserves_previous_ownership(self) -> None:
        self.assertEqual(installer.run_install(_REPO_ROOT, self.target, ["design-log"], dry_run=False), 0)
        first = set((load_manifest(self.target) or {}).get("owned_files") or {})
        self.assertTrue(first)
        self.assertEqual(installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False), 0)
        second = load_manifest(self.target)
        owned = set(second["owned_files"])
        self.assertTrue(first <= owned)
        self.assertIn("design-log", second["packs"])
        self.assertIn("engineering-harness", second["packs"])

    def test_conflicting_artifact_not_attributed(self) -> None:
        dest = os.path.join(self.target, ".cursor", "rules", "harness-ambient.mdc")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            f.write("project owned harness rule\n")
        self.assertEqual(installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False), 0)
        manifest = load_manifest(self.target)
        self.assertNotIn(".cursor/rules/harness-ambient.mdc", manifest["owned_files"])
        with open(dest, encoding="utf-8") as f:
            self.assertEqual(f.read(), "project owned harness rule\n")

    def test_legacy_ambiguous_files_preserved(self) -> None:
        self._seed_project_files()
        write_manifest(
            self.target,
            hub_version="0.8.0",
            packs=["engineering-harness"],
            pack_versions={},
            profiles=["delivery"],
            owned_files={
                ".cursor/rules/company-policy.mdc": {"sha256": "abc"},
                ".cursor/hooks.json": {"sha256": "def"},
            },
        )
        # Force legacy version marker.
        path = os.path.join(self.target, ".cursor", "cursor-hub-manifest.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["manifest_version"] = 1
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        with open(path, encoding="utf-8") as f:
            migrated = migrate_manifest(self.target, json.load(f), hub_root=_REPO_ROOT)
        self.assertTrue(any(i["path"] == ".cursor/rules/company-policy.mdc" for i in migrated["ambiguous"]))
        ns = type("A", (), {"target": self.target, "dry_run": False})()
        cmd_uninstall(ns)
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "rules", "company-policy.mdc")))

    def test_malformed_manifest_paths_do_not_delete(self) -> None:
        victim = os.path.join(self.target, "secret.txt")
        with open(victim, "w", encoding="utf-8") as f:
            f.write("keep\n")
        os.makedirs(os.path.join(self.target, ".cursor"), exist_ok=True)
        with open(os.path.join(self.target, ".cursor", "cursor-hub-manifest.json"), "w", encoding="utf-8") as f:
            json.dump({"manifest_version": 2, "owned_files": {"../secret.txt": {"sha256": "x"}}}, f)
        ns = type("A", (), {"target": self.target, "dry_run": False})()
        cmd_uninstall(ns)
        self.assertTrue(os.path.isfile(victim))

    def test_dry_run_does_not_write_manifest(self) -> None:
        rc = installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=True)
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.isfile(os.path.join(self.target, ".cursor", "cursor-hub-manifest.json")))

    def test_overwrite_does_not_replace_project_owned_file(self) -> None:
        dest = os.path.join(self.target, ".cursor", "rules", "harness-ambient.mdc")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "w", encoding="utf-8") as f:
            f.write("project\n")
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], overwrite=True, dry_run=False)
        with open(dest, encoding="utf-8") as f:
            self.assertEqual(f.read(), "project\n")


class FingerprintAndVerifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="fp-")
        with open(os.path.join(self.tmp, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_task_and_binding_updates_do_not_change_fingerprint(self) -> None:
        _write_config(self.tmp, {"ok": {"argv": [sys.executable, "-c", "print(1)"], "timeout_seconds": 5}})
        before = fingerprint_source_state(self.tmp)["fingerprint"]
        start_task(self.tmp, objective="keep green", task_class="mechanical")
        after_task = fingerprint_source_state(self.tmp)["fingerprint"]
        self.assertEqual(before, after_task)
        with open(os.path.join(self.tmp, ".cursor", "harness", "active.json"), "w", encoding="utf-8") as f:
            f.write('{"task_id":"other"}\n')
        after_active = fingerprint_source_state(self.tmp)["fingerprint"]
        self.assertEqual(before, after_active)

    def test_sql_and_dockerfile_invalidate_fingerprint(self) -> None:
        before = fingerprint_source_state(self.tmp)["fingerprint"]
        with open(os.path.join(self.tmp, "001.sql"), "w", encoding="utf-8") as f:
            f.write("select 1;\n")
        mid = fingerprint_source_state(self.tmp)["fingerprint"]
        self.assertNotEqual(before, mid)
        with open(os.path.join(self.tmp, "Dockerfile"), "w", encoding="utf-8") as f:
            f.write("FROM scratch\n")
        after = fingerprint_source_state(self.tmp)["fingerprint"]
        self.assertNotEqual(mid, after)

    def test_source_mutation_during_verification_rejected(self) -> None:
        script = "open('app.py','a').write('# mutated\\n')"
        _write_config(self.tmp, {"mutate": {"argv": [sys.executable, "-c", script], "timeout_seconds": 5}})
        result = run_verification(self.tmp, task_id="t-mut")
        self.assertFalse(result["ok"])
        self.assertEqual(result["results"][0]["classification"], "MUTATED")

    def test_module_not_found_is_failed_not_blocked(self) -> None:
        self.assertEqual(classify_failure(1, "ModuleNotFoundError: no module named x", False), "FAILED")

    def test_specialized_check_required_and_explicit_check_forwarded(self) -> None:
        _write_config(
            self.tmp,
            {
                "ok": {"argv": [sys.executable, "-c", "print('ok')"], "timeout_seconds": 5},
                "reconnect": {"argv": [sys.executable, "-c", "print('reconnect')"], "timeout_seconds": 5},
            },
            extra={
                "task_classes": {
                    "bug": {"completion": ["ok"], "specialized": ["reconnect"]},
                    "mechanical": {"completion": ["ok"]},
                    "investigation": {"completion": []},
                }
            },
        )
        task = start_task(self.tmp, objective="fix reconnect", task_class="bug", acceptance=["reconnect works"])
        run_task_verification(self.tmp, task["task_id"], check_ids=["ok"])
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertIn("reconnect", report["missing"])
        result = run_task_verification(self.tmp, task["task_id"], check_ids=["reconnect"])
        ran = [r["check_id"] for r in result["results"]]
        self.assertEqual(ran, ["reconnect"])
        rec_path = os.path.join(self.tmp, ".cursor", "harness", "runs", task["task_id"], "reconnect.json")
        self.assertTrue(os.path.isfile(rec_path))


class LifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="life-")
        with open(os.path.join(self.tmp, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        _write_config(self.tmp, {"ok": {"argv": [sys.executable, "-c", "print('verified')"], "timeout_seconds": 5}})

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_direct_ready_and_accept_rejected_without_evidence(self) -> None:
        task = start_task(self.tmp, objective="Fix reconnect logic", task_class="bug", acceptance=["reconnect"])
        transition(self.tmp, task["task_id"], "INVESTIGATING")
        with self.assertRaises(TaskError):
            transition(self.tmp, task["task_id"], "READY")
        with self.assertRaises(TaskError):
            mark_ready(self.tmp, task["task_id"])
        with self.assertRaises(TaskError):
            accept_task(self.tmp, task["task_id"])

    def test_missing_acceptance_criteria_cannot_become_ready(self) -> None:
        task = start_task(self.tmp, objective="add feature", task_class="feature")
        run_task_verification(self.tmp, task["task_id"])
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(report["outcome"], "READY")
        self.assertTrue(any("acceptance criteria" in r for r in report["reasons"]))

    def test_missing_acceptance_evidence_cannot_become_ready(self) -> None:
        task = start_task(self.tmp, objective="fix bug", task_class="bug", acceptance=["no duplicate processing"])
        run_task_verification(self.tmp, task["task_id"])
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "NEEDS_JUDGMENT")
        record_judgment(self.tmp, task["task_id"], "AC-001", "reviewed reconnect path")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "READY")

    def test_required_review_blocks_and_stales(self) -> None:
        task = start_task(self.tmp, objective="refactor parser", task_class="refactor", acceptance=["behavior preserved"])
        record_judgment(self.tmp, task["task_id"], "AC-001", "behavior checked")
        run_task_verification(self.tmp, task["task_id"])
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(report["outcome"], "READY")
        self.assertTrue(any("review" in r for r in report["reasons"]))
        record_review(self.tmp, task["task_id"], reviewer="independent-reviewer", outcome="no_defects")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "READY")
        mark_ready(self.tmp, task["task_id"])
        with open(os.path.join(self.tmp, "app.py"), "a", encoding="utf-8") as f:
            f.write("# changed\n")
        with self.assertRaises(TaskError):
            accept_task(self.tmp, task["task_id"])
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(load_task(self.tmp, task["task_id"])["status"], "READY")
        self.assertTrue(any("stale" in r or "review" in r for r in report["reasons"]) or report["stale"])

    def test_self_review_rejected(self) -> None:
        task = start_task(self.tmp, objective="refactor parser", task_class="refactor", acceptance=["ok"])
        with self.assertRaises(TaskError):
            record_review(
                self.tmp,
                task["task_id"],
                reviewer="implementer",
                outcome="no_defects",
                independent=False,
            )

    def test_investigation_source_change_blocked(self) -> None:
        task = start_task(
            self.tmp,
            objective="investigate lock",
            task_class="investigation",
            authorize_writes=False,
        )
        with open(os.path.join(self.tmp, "app.py"), "a", encoding="utf-8") as f:
            f.write("# unauthorized\n")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "BLOCKED")

    def test_performance_implementation_requires_explicit_intent(self) -> None:
        task = start_task(
            self.tmp,
            objective="speed up parse",
            task_class="performance",
            intent="implement",
            authorize_writes=True,
            acceptance=["faster"],
        )
        self.assertTrue(task["authorize_writes"])
        self.assertEqual(task["task_class"], "performance")
        other = tempfile.mkdtemp(prefix="perf-inv-")
        try:
            with open(os.path.join(other, "app.py"), "w", encoding="utf-8") as f:
                f.write("print(1)\n")
            inv = start_task(other, objective="measure parse", task_class="performance", intent="investigate")
            self.assertFalse(inv["authorize_writes"])
        finally:
            shutil.rmtree(other, ignore_errors=True)


class IsolationAndConcurrencyTests(unittest.TestCase):
    def test_two_conversations_route_independently(self) -> None:
        tmp = tempfile.mkdtemp(prefix="bind-")
        try:
            with open(os.path.join(tmp, "app.py"), "w", encoding="utf-8") as f:
                f.write("x=1\n")
            a = start_task(tmp, objective="look", task_class="investigation", conversation_id="conv-a")
            b = start_task(tmp, objective="read", task_class="research", conversation_id="conv-b")
            self.assertEqual(get_active_task_id(tmp, "conv-a"), a["task_id"])
            self.assertEqual(get_active_task_id(tmp, "conv-b"), b["task_id"])
            self.assertIsNone(get_active_task_id(tmp, "conv-c"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_unbound_task_does_not_attach_to_other_conversation(self) -> None:
        tmp = tempfile.mkdtemp(prefix="unbind-")
        try:
            with open(os.path.join(tmp, "app.py"), "w", encoding="utf-8") as f:
                f.write("x=1\n")
            start_task(tmp, objective="cli task", task_class="investigation")
            self.assertIsNone(get_active_task_id(tmp, "unrelated"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_worktrees_isolate_task_state(self) -> None:
        a = tempfile.mkdtemp(prefix="wt-a-")
        b = tempfile.mkdtemp(prefix="wt-b-")
        try:
            for root in (a, b):
                with open(os.path.join(root, "app.py"), "w", encoding="utf-8") as f:
                    f.write("x=1\n")
            ta = start_task(a, objective="a", task_class="investigation", conversation_id="c1")
            tb = start_task(b, objective="b", task_class="investigation", conversation_id="c1")
            self.assertNotEqual(ta["task_id"], tb["task_id"])
            self.assertTrue(os.path.isfile(os.path.join(a, ".cursor", "harness", "tasks", ta["task_id"] + ".json")))
            self.assertFalse(os.path.isfile(os.path.join(b, ".cursor", "harness", "tasks", ta["task_id"] + ".json")))
        finally:
            shutil.rmtree(a, ignore_errors=True)
            shutil.rmtree(b, ignore_errors=True)

    def test_concurrent_task_mutations_do_not_lose_updates(self) -> None:
        tmp = tempfile.mkdtemp(prefix="cas-")
        try:
            with open(os.path.join(tmp, "app.py"), "w", encoding="utf-8") as f:
                f.write("x=1\n")
            task = start_task(tmp, objective="concurrent", task_class="investigation")
            errors: list[str] = []

            def bump(field: str) -> None:
                try:
                    def apply(rec: dict) -> None:
                        rec[field] = int(rec.get(field) or 0) + 1

                    mutate_task(tmp, task["task_id"], apply)
                except Exception as e:  # pragma: no cover
                    errors.append(str(e))

            threads = [threading.Thread(target=bump, args=("repair_attempt_count",)) for _ in range(8)]
            threads += [threading.Thread(target=bump, args=("continuation_count",)) for _ in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            loaded = load_task(tmp, task["task_id"])
            self.assertEqual(loaded["repair_attempt_count"], 8)
            self.assertEqual(loaded["continuation_count"], 8)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_second_write_task_in_worktree_rejected(self) -> None:
        tmp = tempfile.mkdtemp(prefix="write-")
        try:
            with open(os.path.join(tmp, "app.py"), "w", encoding="utf-8") as f:
                f.write("x=1\n")
            start_task(tmp, objective="impl a", task_class="mechanical", conversation_id="c1")
            with self.assertRaises(TaskError):
                start_task(tmp, objective="impl b", task_class="mechanical", conversation_id="c2")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class BudgetHookAndBootstrapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="budg-")
        with open(os.path.join(self.tmp, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        _write_config(
            self.tmp,
            {"bad": {"argv": [sys.executable, "-c", "raise SystemExit(2)"], "timeout_seconds": 5}},
            extra={"repair": {"max_attempts": 1, "max_identical_failures": 1, "max_continuations": 1, "max_verifications": 20}},
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_failed_verify_does_not_increment_repair_until_source_changes(self) -> None:
        _write_config(self.tmp, {"bad": {"argv": [sys.executable, "-c", "raise SystemExit(2)"], "timeout_seconds": 5}})
        task = start_task(self.tmp, objective="fix", task_class="mechanical")
        run_task_verification(self.tmp, task["task_id"])
        after = load_task(self.tmp, task["task_id"])
        self.assertEqual(after["repair_attempt_count"], 0)
        self.assertGreaterEqual(after["verification_count"], 1)
        with open(os.path.join(self.tmp, "app.py"), "a", encoding="utf-8") as f:
            f.write("# repair\n")
        run_task_verification(self.tmp, task["task_id"])
        repaired = load_task(self.tmp, task["task_id"])
        self.assertGreaterEqual(repaired["repair_attempt_count"], 1)

    def test_runtime_loop_reset_does_not_reset_durable_continuation_budget(self) -> None:
        _write_config(
            self.tmp,
            {"ok": {"argv": [sys.executable, "-c", "print(1)"], "timeout_seconds": 5}},
            extra={"repair": {"max_attempts": 3, "max_identical_failures": 2, "max_continuations": 1}},
        )
        task = start_task(
            self.tmp,
            objective="fix bug",
            task_class="bug",
            acceptance=["fixed"],
            conversation_id="conv-1",
        )
        first = continuation_decision(self.tmp, {"status": "completed", "loop_count": 0, "conversation_id": "conv-1"})
        self.assertIn("followup_message", first)
        second = continuation_decision(self.tmp, {"status": "completed", "loop_count": 0, "conversation_id": "conv-1"})
        self.assertEqual(second, {})
        loaded = load_task(self.tmp, task["task_id"])
        self.assertEqual(loaded["status"], "BUDGET_EXHAUSTED")

    def test_missing_task_write_requires_initialization(self) -> None:
        os.makedirs(os.path.join(self.tmp, ".cursor", "rules"), exist_ok=True)
        with open(os.path.join(self.tmp, ".cursor", "rules", "harness-ambient.mdc"), "w", encoding="utf-8") as f:
            f.write("harness\n")
        denied = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "conv-z",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(denied["permission"], "deny")
        record_prompt(self.tmp, {"conversation_id": "conv-z", "prompt": "Fix the reconnect logic"})
        allowed = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "conv-z",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(allowed["permission"], "allow")
        self.assertTrue(get_active_task_id(self.tmp, "conv-z"))

    def test_explain_prompt_stays_unmanaged(self) -> None:
        classified = classify_prompt("What does the reconnect helper do?")
        self.assertFalse(classified["managed"])

    def test_resume_preserves_budgets(self) -> None:
        task = start_task(self.tmp, objective="fix", task_class="mechanical", conversation_id="c1")
        run_task_verification(self.tmp, task["task_id"])
        before = load_task(self.tmp, task["task_id"])
        resumed = resume_task(self.tmp, task["task_id"], conversation_id="c1")
        self.assertEqual(resumed["verification_count"], before["verification_count"])
        self.assertEqual(get_active_task_id(self.tmp, "c1"), task["task_id"])

    def test_design_log_task_substring_is_not_enough(self) -> None:
        log_dir = os.path.join(self.tmp, ".cursor", "design-log")
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, "001-old.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write("task 20260101-abcd\n[cursor-hub workflow] step=implement\n")
        self.assertFalse(
            file_has_workflow_stamp_for_step(path, "implement", task_id="20260101-abcd", fingerprint="abc")
        )
        with open(path, "a", encoding="utf-8") as f:
            f.write("[cursor-hub workflow] step=implement task=20260101-abcd fingerprint=abc\n")
        self.assertTrue(
            file_has_workflow_stamp_for_step(path, "implement", task_id="20260101-abcd", fingerprint="abc")
        )


class ProfileDoctorTests(unittest.TestCase):
    def test_profile_delivery_preserves_user_senior_teacher(self) -> None:
        target = tempfile.mkdtemp(prefix="prof-")
        try:
            installer.run_install(_REPO_ROOT, target, ["engineering-harness"], dry_run=False)
            rule = os.path.join(target, ".cursor", "rules", "senior-teacher.mdc")
            with open(rule, "w", encoding="utf-8") as f:
                f.write("user owned teacher\n")
            from cursor_hub.harness.cli import cmd_profile

            ns = type("A", (), {"profile_cmd": "delivery", "target": target})()
            cmd_profile(ns)
            self.assertTrue(os.path.isfile(rule))
            with open(rule, encoding="utf-8") as f:
                self.assertEqual(f.read(), "user owned teacher\n")
        finally:
            shutil.rmtree(target, ignore_errors=True)

    def test_doctor_reports_unverified_live_runtime(self) -> None:
        from cursor_hub.harness.doctor import run_doctor

        target = tempfile.mkdtemp(prefix="doc-")
        try:
            installer.run_install(_REPO_ROOT, target, ["engineering-harness"], dry_run=False)
            report = run_doctor(target)
            self.assertEqual(report["RUNTIME"]["live_runtime_verification"]["status"], "UNVERIFIED")
            self.assertNotEqual(report["RUNTIME"]["known_cursor_compatibility"]["status"], "PASS")
        finally:
            shutil.rmtree(target, ignore_errors=True)

    def test_stop_hook_missing_hub_is_visible(self) -> None:
        target = tempfile.mkdtemp(prefix="hook-")
        try:
            script = os.path.join(_REPO_ROOT, "packs", "cursor", "engineering-harness", ".cursor", "hooks", "harness_stop.py")
            proc = subprocess.run(
                [sys.executable, script],
                input="{}",
                text=True,
                capture_output=True,
                cwd=target,
            )
            self.assertEqual(proc.returncode, 0)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload, {})
            self.assertIn("hub checkout is unavailable", proc.stderr)
        finally:
            shutil.rmtree(target, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
