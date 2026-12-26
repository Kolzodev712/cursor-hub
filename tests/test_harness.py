#!/usr/bin/env python3
"""Harness fingerprint, verification, task lifecycle, and install-manifest tests."""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

_REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from cursor_hub.harness.config import ConfigError, load_verification_config, validate_verification_config
from cursor_hub.harness.continuation import continuation_decision, evaluate_task
from cursor_hub.harness.fingerprint import fingerprint_source_state
from cursor_hub.harness.task import TaskError, start_task, transition
from cursor_hub.harness.verify import run_verification
from cursor_hub.install_manifest import load_manifest
from cursor_hub import installer


def _write_config(root: str, checks: dict) -> None:
    path = os.path.join(root, ".cursor", "harness", "verification.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {
        "version": 1,
        "working_directory": ".",
        "timeout_seconds": 30,
        "checks": checks,
        "levels": {"fast": list(checks)[:1], "completion": list(checks)},
        "task_classes": {"mechanical": {"completion": list(checks)}, "bug": {"completion": list(checks)}},
        "repair": {"max_attempts": 3, "max_identical_failures": 2, "max_review_cycles": 2},
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


class HarnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="harness-")
        with open(os.path.join(self.tmp, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fingerprint_changes_when_untracked_source_changes(self) -> None:
        before = fingerprint_source_state(self.tmp)["fingerprint"]
        with open(os.path.join(self.tmp, "extra.py"), "w", encoding="utf-8") as f:
            f.write("x = 1\n")
        after = fingerprint_source_state(self.tmp)["fingerprint"]
        self.assertNotEqual(before, after)

    def test_missing_config_is_blocked_not_invented(self) -> None:
        result = run_verification(self.tmp, task_id="t1")
        self.assertFalse(result["ok"])
        self.assertEqual(result["classification"], "BLOCKED")
        self.assertIn("verification.json", result["reason"])

    def test_mutating_verification_argv_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            validate_verification_config(
                {
                    "version": 1,
                    "checks": {
                        "clippy": {
                            "argv": ["cargo", "clippy", "--fix", "--allow-dirty"],
                        }
                    },
                }
            )

    def test_runner_executes_real_command_and_records_pass(self) -> None:
        _write_config(
            self.tmp,
            {"ok": {"argv": [sys.executable, "-c", "print('verified')"], "timeout_seconds": 10}},
        )
        result = run_verification(self.tmp, task_id="t-pass", level="completion")
        self.assertTrue(result["ok"], result)
        rec = result["results"][0]
        self.assertEqual(rec["classification"], "PASSED")
        self.assertEqual(rec["exit_status"], 0)
        self.assertIn("verified", rec["stdout"])
        self.assertTrue(rec["source_fingerprint"])

    def test_failed_check_is_not_success(self) -> None:
        _write_config(
            self.tmp,
            {"bad": {"argv": [sys.executable, "-c", "raise SystemExit(3)"], "timeout_seconds": 10}},
        )
        result = run_verification(self.tmp, task_id="t-fail")
        self.assertFalse(result["ok"])
        self.assertEqual(result["results"][0]["classification"], "FAILED")

    def test_stale_after_source_edit(self) -> None:
        _write_config(
            self.tmp,
            {"ok": {"argv": [sys.executable, "-c", "print('verified')"], "timeout_seconds": 10}},
        )
        task = start_task(self.tmp, objective="keep green", task_class="mechanical")
        run_verification(self.tmp, task_id=task["task_id"])
        with open(os.path.join(self.tmp, "app.py"), "a", encoding="utf-8") as f:
            f.write("# changed\n")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "INCOMPLETE")
        self.assertTrue(report["stale"])

    def test_illegal_transition_and_terminal_protection(self) -> None:
        task = start_task(self.tmp, objective="x", task_class="mechanical")
        with self.assertRaises(TaskError):
            transition(self.tmp, task["task_id"], "READY")
        transition(self.tmp, task["task_id"], "INVESTIGATING")
        transition(self.tmp, task["task_id"], "CANCELLED")
        with self.assertRaises(TaskError):
            transition(self.tmp, task["task_id"], "IMPLEMENTING")

    def test_investigation_does_not_authorize_writes(self) -> None:
        _write_config(
            self.tmp,
            {"ok": {"argv": [sys.executable, "-c", "print('verified')"], "timeout_seconds": 10}},
        )
        task = start_task(
            self.tmp,
            objective="investigate lock contention",
            task_class="investigation",
            authorize_writes=False,
        )
        self.assertFalse(task["authorize_writes"])
        with open(os.path.join(self.tmp, "app.py"), "a", encoding="utf-8") as f:
            f.write("# unauthorized\n")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "BLOCKED")

    def test_continuation_requests_followup_when_evidence_missing(self) -> None:
        _write_config(
            self.tmp,
            {"ok": {"argv": [sys.executable, "-c", "print('verified')"], "timeout_seconds": 10}},
        )
        task = start_task(self.tmp, objective="fix bug", task_class="bug")
        transition(self.tmp, task["task_id"], "INVESTIGATING")
        decision = continuation_decision(
            self.tmp, {"status": "completed", "loop_count": 0, "conversation_id": None}
        )
        self.assertIn("followup_message", decision)
        self.assertIn(task["task_id"], decision["followup_message"])

    def test_continuation_silent_when_aborted(self) -> None:
        start_task(self.tmp, objective="fix bug", task_class="bug")
        decision = continuation_decision(self.tmp, {"status": "aborted", "loop_count": 0})
        self.assertEqual(decision, {})

    def test_language_install_writes_manifest_and_unique_agents(self) -> None:
        target = tempfile.mkdtemp(prefix="hub-install-")
        try:
            rc = installer.run_install(
                _REPO_ROOT,
                target,
                installer.expand_pack_names(["all"], ["rust", "python"]),
                dry_run=False,
            )
            self.assertEqual(rc, 0)
            manifest = load_manifest(target)
            self.assertIsNotNone(manifest)
            self.assertEqual(manifest["hub_version"], "0.8.2")
            self.assertIn("engineering-harness", manifest["packs"])
            agents = os.listdir(os.path.join(target, ".cursor", "agents"))
            self.assertIn("rust-reviewer.md", agents)
            self.assertIn("python-reviewer.md", agents)
            self.assertNotIn("reviewer.md", agents)
            self.assertTrue(
                os.path.isfile(os.path.join(target, ".cursor", "rules", "harness-ambient.mdc"))
            )
            self.assertFalse(
                os.path.isfile(os.path.join(target, ".cursor", "rules", "senior-teacher.mdc"))
            )
            self.assertFalse(
                os.path.isfile(os.path.join(target, ".cursor", "rules", "present-before-writing.mdc"))
            )
            tools = os.listdir(os.path.join(target, ".cursor", "tools"))
            self.assertIn("new_design_log.py", tools)
            self.assertNotIn("install.py", tools)
        finally:
            shutil.rmtree(target, ignore_errors=True)

    def test_load_config_after_write(self) -> None:
        _write_config(
            self.tmp,
            {"ok": {"argv": [sys.executable, "-c", "print(1)"], "timeout_seconds": 5}},
        )
        cfg = load_verification_config(self.tmp)
        self.assertIn("ok", cfg["checks"])


if __name__ == "__main__":
    unittest.main()
