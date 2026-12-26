#!/usr/bin/env python3
"""Regression and integration tests for cursor-hub 0.8.2 stabilization."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

_REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from cursor_hub import installer
from cursor_hub.cli import cmd_uninstall
from cursor_hub.harness.bootstrap import classify_prompt, ensure_task_for_write, record_prompt
from cursor_hub.harness.continuation import continuation_decision, evaluate_task, mark_ready
from cursor_hub.harness.task import (
    TaskError,
    attach_criterion_evidence,
    define_task,
    get_active_task_id,
    load_task,
    record_judgment,
    record_review,
    resolve_finding,
    start_task,
)
from cursor_hub.harness.verify import run_verification
from cursor_hub.harness.write_gate import handle_write_gate
from cursor_hub.hooks_merge import merge_hooks_json
from cursor_hub.install_manifest import load_manifest


def _write_config(root: str, checks: dict) -> None:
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
            "refactor": {"completion": list(checks)},
            "investigation": {"completion": []},
        },
        "repair": {"max_attempts": 3, "max_identical_failures": 2, "max_continuations": 5},
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def _load_json(path: str):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _pre_commands(target: str) -> list[str]:
    path = os.path.join(target, ".cursor", "hooks.json")
    data = _load_json(path)
    return [str(e.get("command") or "") for e in (data.get("hooks") or {}).get("preToolUse") or []]


class HookCompositionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.target = tempfile.mkdtemp(prefix="hooks-")

    def tearDown(self) -> None:
        shutil.rmtree(self.target, ignore_errors=True)

    def test_both_orders_and_simultaneous_keep_composed_write_gate(self) -> None:
        for packs in (
            ["engineering-harness", "engineering-doctrine"],
            ["engineering-doctrine", "engineering-harness"],
        ):
            target = tempfile.mkdtemp(prefix="hooks-ord-")
            try:
                if packs[0] != packs[-1] and len(packs) == 2:
                    self.assertIn(installer.run_install(_REPO_ROOT, target, [packs[0]], dry_run=False), {0, 1})
                    self.assertIn(installer.run_install(_REPO_ROOT, target, [packs[1]], dry_run=False), {0, 1})
                cmds = _pre_commands(target)
                self.assertTrue(any("hub_write_gate.py" in c or "harness_write_gate.py" in c for c in cmds), cmds)
                self.assertTrue(
                    any("hub_write_gate.py" in c or "doctrine_enforcement.py" in c for c in cmds),
                    cmds,
                )
                self.assertTrue(os.path.isfile(os.path.join(target, ".cursor", "hooks", "hub_write_gate.py")))
            finally:
                shutil.rmtree(target, ignore_errors=True)
        self.assertIn(
            installer.run_install(_REPO_ROOT, self.target, ["engineering-harness", "engineering-doctrine"], dry_run=False),
            {0, 1},
        )
        cmds = _pre_commands(self.target)
        self.assertEqual(cmds, ["python3 .cursor/hooks/hub_write_gate.py"])

    def test_reinstall_does_not_duplicate_or_drop_other_pack(self) -> None:
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        installer.run_install(_REPO_ROOT, self.target, ["engineering-doctrine"], dry_run=False)
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        cmds = _pre_commands(self.target)
        self.assertEqual(len(cmds), 1)
        self.assertIn("hub_write_gate.py", cmds[0])
        hooks = _load_json(os.path.join(self.target, ".cursor", "hooks.json"))
        stop = [e.get("command") for e in hooks["hooks"].get("stop") or []]
        self.assertTrue(any("harness_stop.py" in str(c) for c in stop))
        post = [e.get("command") for e in hooks["hooks"].get("postToolUse") or []]
        self.assertTrue(any("doctrine_enforcement.py" in str(c) for c in post))

    def test_user_hook_survives_hub_uninstall(self) -> None:
        os.makedirs(os.path.join(self.target, ".cursor"), exist_ok=True)
        with open(os.path.join(self.target, ".cursor", "hooks.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "hooks": {"beforeShellExecution": [{"command": ".cursor/hooks/user.sh"}]}}, f)
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        ns = type("A", (), {"target": self.target, "dry_run": False, "pack": None})()
        cmd_uninstall(ns)
        hooks = _load_json(os.path.join(self.target, ".cursor", "hooks.json"))
        commands = [e.get("command") for e in hooks["hooks"].get("beforeShellExecution") or []]
        self.assertIn(".cursor/hooks/user.sh", commands)

    def test_merge_does_not_use_unrelated_filename_substrings(self) -> None:
        existing = {
            "hooks": {
                "preToolUse": [{"command": "python3 tools/my_harness_write_gate.py.backup", "matcher": "Write"}]
            }
        }
        fragment = {
            "hooks": {
                "preToolUse": [
                    {
                        "command": "python3 .cursor/hooks/harness_write_gate.py",
                        "matcher": "Write",
                    }
                ]
            }
        }
        merged = merge_hooks_json(existing, fragment, pack_name="engineering-harness")
        commands = [e.get("command") for e in merged["hooks"]["preToolUse"]]
        self.assertIn("python3 tools/my_harness_write_gate.py.backup", commands)

    def test_filename_suffix_is_not_hub_ownership(self) -> None:
        from cursor_hub.hooks_merge import hook_owner

        self.assertIsNone(hook_owner({"command": "python3 tools/custom_harness_write_gate.py"}))
        self.assertEqual(
            hook_owner({"command": "python3 .cursor/hooks/harness_write_gate.py"}),
            "engineering-harness",
        )

    def test_composer_fails_closed_when_a_script_is_missing(self) -> None:
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness", "engineering-doctrine"], dry_run=False)
        os.remove(os.path.join(self.target, ".cursor", "hooks", "harness_write_gate.py"))
        payload = json.dumps(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "workspace_roots": [self.target],
            }
        )
        proc = subprocess.run(
            [sys.executable, os.path.join(self.target, ".cursor", "hooks", "hub_write_gate.py")],
            input=payload,
            text=True,
            capture_output=True,
            cwd=self.target,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        decision = json.loads(proc.stdout)
        self.assertEqual(decision.get("permission"), "deny")


class AuthorizationAndDefinitionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="auth-")
        with open(os.path.join(self.tmp, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        os.makedirs(os.path.join(self.tmp, ".cursor", "rules"), exist_ok=True)
        with open(os.path.join(self.tmp, ".cursor", "rules", "harness-ambient.mdc"), "w", encoding="utf-8") as f:
            f.write("harness\n")
        _write_config(self.tmp, {"ok": {"argv": [sys.executable, "-c", "print(1)"], "timeout_seconds": 5}})

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_explanation_and_review_prompts_do_not_grant_writes(self) -> None:
        cases = [
            "How would you fix this?",
            "Review this fix",
            "Investigate whether we should change the lock",
            "Do not change anything",
            "Explain how to refactor this module",
            "What changes would you recommend?",
        ]
        for prompt in cases:
            classified = classify_prompt(prompt)
            self.assertFalse(classified.get("authorize_writes"), prompt)
        for prompt in ("Fix the reconnect behavior", "Implement the proposed correction"):
            classified = classify_prompt(prompt)
            self.assertTrue(classified.get("authorize_writes"), prompt)

    def test_explanation_write_is_denied(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-ex", "prompt": "How would you fix this?"})
        denied = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-ex",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(denied["permission"], "deny")

    def test_implementation_prompt_initializes_and_defines_task(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-fix", "prompt": "Fix the reconnect behavior"})
        allowed = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-fix",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(allowed["permission"], "allow")
        task_id = get_active_task_id(self.tmp, "c-fix")
        task = load_task(self.tmp, task_id)
        self.assertTrue(task["authorize_writes"])
        self.assertTrue(task.get("acceptance_criteria"))

    def test_investigation_after_implementation_does_not_inherit_writes(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-seq", "prompt": "Fix the market data service."})
        ensure_task_for_write(self.tmp, "c-seq")
        record_prompt(
            self.tmp,
            {"conversation_id": "c-seq", "prompt": "Now investigate the risk engine, but do not modify it."},
        )
        denied = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-seq",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(denied["permission"], "deny")
        task = load_task(self.tmp, get_active_task_id(self.tmp, "c-seq"))
        self.assertFalse(task["authorize_writes"])

    def test_follow_up_investigation_without_restriction_narrows_writes(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-now", "prompt": "Fix the market data service."})
        ensure_task_for_write(self.tmp, "c-now")
        record_prompt(self.tmp, {"conversation_id": "c-now", "prompt": "Now investigate the risk engine"})
        denied = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-now",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(denied["permission"], "deny")
        task = load_task(self.tmp, get_active_task_id(self.tmp, "c-now"))
        self.assertFalse(task["authorize_writes"])

    def test_continue_investigating_does_not_keep_writes(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-cont", "prompt": "Fix the reconnect behavior"})
        ensure_task_for_write(self.tmp, "c-cont")
        classified = classify_prompt("continue investigating the lock")
        self.assertFalse(classified.get("pure_continue"))
        record_prompt(self.tmp, {"conversation_id": "c-cont", "prompt": "continue investigating the lock"})
        denied = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-cont",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(denied["permission"], "deny")

    def test_write_gate_rejects_path_escape_and_control_files(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-esc", "prompt": "Fix the reconnect behavior"})
        ensure_task_for_write(self.tmp, "c-esc")
        for path in ("../outside.py", "/tmp/outside.py", ".cursor/hooks.json", ".cursor/hooks/harness_write_gate.py"):
            denied = handle_write_gate(
                {
                    "tool_name": "Write",
                    "tool_input": {"path": path, "contents": "x"},
                    "conversation_id": "c-esc",
                    "workspace_roots": [self.tmp],
                },
                self.tmp,
            )
            self.assertEqual(denied["permission"], "deny", path)

    def test_follow_up_implementation_keeps_writes(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "c-add", "prompt": "Fix the reconnect behavior"})
        ensure_task_for_write(self.tmp, "c-add")
        record_prompt(self.tmp, {"conversation_id": "c-add", "prompt": "also add tests"})
        allowed = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-add",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(allowed["permission"], "allow")
        task = load_task(self.tmp, get_active_task_id(self.tmp, "c-add"))
        self.assertTrue(task["authorize_writes"])

    def test_prompt_records_are_isolated_by_conversation(self) -> None:
        record_prompt(self.tmp, {"conversation_id": "a", "prompt": "Fix A"})
        record_prompt(self.tmp, {"conversation_id": "b", "prompt": "Explain B"})
        from cursor_hub.harness.bootstrap import load_last_prompt

        self.assertEqual(load_last_prompt(self.tmp, "a")["prompt_excerpt"], "Fix A")
        self.assertEqual(load_last_prompt(self.tmp, "b")["prompt_excerpt"], "Explain B")
        self.assertFalse(os.path.isfile(os.path.join(self.tmp, ".cursor", "harness", "last_prompt.json")))

    def test_task_define_adds_criteria(self) -> None:
        task = start_task(self.tmp, objective="add feature", task_class="feature")
        self.assertFalse(task.get("acceptance_criteria"))
        defined = define_task(self.tmp, task["task_id"], acceptance=["Reconnect after timeout"])
        self.assertEqual(defined["acceptance_criteria"][0]["requirement"], "Reconnect after timeout")
        run_verification(self.tmp, task_id=task["task_id"])
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "NEEDS_JUDGMENT")


class EvidenceReviewAndLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="ev2-")
        with open(os.path.join(self.tmp, "app.py"), "w", encoding="utf-8") as f:
            f.write("print('ok')\n")
        _write_config(self.tmp, {"ok": {"argv": [sys.executable, "-c", "print(1)"], "timeout_seconds": 5}})

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_named_evidence_kinds_require_artifacts(self) -> None:
        task = start_task(self.tmp, objective="fix", task_class="bug", acceptance=["reconnect"])
        run_verification(self.tmp, task_id=task["task_id"])
        for kind in ("investigation_result", "review_finding", "benchmark"):
            attach_criterion_evidence(self.tmp, task["task_id"], "AC-001", {"kind": kind})
            report = evaluate_task(self.tmp, task["task_id"])
            self.assertNotEqual(report["outcome"], "READY", kind)
        artifact = os.path.join(self.tmp, ".cursor", "harness", "investigation.md")
        os.makedirs(os.path.dirname(artifact), exist_ok=True)
        with open(artifact, "w", encoding="utf-8") as f:
            f.write("reconnect timeout reproduced\n")
        attach_criterion_evidence(
            self.tmp,
            task["task_id"],
            "AC-001",
            {"kind": "investigation_result", "artifact": "app.py"},
        )
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(report["outcome"], "READY")
        attach_criterion_evidence(
            self.tmp,
            task["task_id"],
            "AC-001",
            {"kind": "investigation_result", "artifact": ".cursor/harness/verification.json"},
        )
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(report["outcome"], "READY")
        attach_criterion_evidence(
            self.tmp,
            task["task_id"],
            "AC-001",
            {"kind": "investigation_result", "artifact": ".cursor/harness/investigation.md"},
        )
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "READY")

    def test_optional_review_material_finding_blocks_ready(self) -> None:
        task = start_task(self.tmp, objective="tweak", task_class="mechanical")
        run_verification(self.tmp, task_id=task["task_id"])
        record_review(
            self.tmp,
            task["task_id"],
            reviewer="reviewer",
            outcome="changes",
            findings=[{"id": "R-001", "severity": "material", "status": "OPEN", "text": "bug"}],
        )
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(report["outcome"], "READY")
        self.assertTrue(any("finding" in r for r in report["reasons"]))
        with self.assertRaises(TaskError):
            resolve_finding(self.tmp, task["task_id"], "R-001", "RESOLVED", "")
        resolve_finding(self.tmp, task["task_id"], "R-001", "RESOLVED", "patched reconnect path")
        record_judgment(self.tmp, task["task_id"], "AC-001", "mechanical completion checked")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertEqual(report["outcome"], "READY")

    def test_stale_review_requires_revalidation(self) -> None:
        task = start_task(self.tmp, objective="refactor parser", task_class="refactor", acceptance=["behavior"])
        record_judgment(self.tmp, task["task_id"], "AC-001", "checked")
        run_verification(self.tmp, task_id=task["task_id"])
        record_review(self.tmp, task["task_id"], reviewer="independent-reviewer", outcome="no_defects")
        self.assertEqual(evaluate_task(self.tmp, task["task_id"])["outcome"], "READY")
        mark_ready(self.tmp, task["task_id"])
        with open(os.path.join(self.tmp, "app.py"), "a", encoding="utf-8") as f:
            f.write("# changed\n")
        report = evaluate_task(self.tmp, task["task_id"])
        self.assertNotEqual(report["outcome"], "READY")

    def test_blocked_and_ready_stop_without_followup(self) -> None:
        task = start_task(self.tmp, objective="fix", task_class="mechanical", conversation_id="c-stop")
        run_verification(self.tmp, task_id=task["task_id"])
        record_judgment(self.tmp, task["task_id"], "AC-001", "ok")
        mark_ready(self.tmp, task["task_id"])
        decision = continuation_decision(
            self.tmp, {"status": "completed", "loop_count": 0, "conversation_id": "c-stop"}
        )
        self.assertEqual(decision, {})

    def test_terminal_task_rejects_managed_writes(self) -> None:
        os.makedirs(os.path.join(self.tmp, ".cursor", "rules"), exist_ok=True)
        with open(os.path.join(self.tmp, ".cursor", "rules", "harness-ambient.mdc"), "w", encoding="utf-8") as f:
            f.write("harness\n")
        task = start_task(self.tmp, objective="fix", task_class="mechanical", conversation_id="c-term")
        from cursor_hub.harness.task import cancel_task

        cancel_task(self.tmp, task["task_id"])
        denied = handle_write_gate(
            {
                "tool_name": "Write",
                "tool_input": {"path": "app.py", "contents": "x"},
                "conversation_id": "c-term",
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        self.assertEqual(denied["permission"], "deny")

    def test_concurrent_writer_acquisition_allows_one(self) -> None:
        ids: list[str] = []
        errors: list[str] = []

        def go(i: int) -> None:
            try:
                task = start_task(self.tmp, objective=f"impl {i}", task_class="mechanical", conversation_id=f"c{i}")
                ids.append(task["task_id"])
            except TaskError as e:
                errors.append(str(e))

        threads = [threading.Thread(target=go, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(ids), 1, ids)
        self.assertEqual(len(errors), 7)

    def test_successful_verification_records_current_evidence(self) -> None:
        task = start_task(self.tmp, objective="keep green", task_class="mechanical")
        result = run_verification(self.tmp, task_id=task["task_id"])
        self.assertTrue(result["ok"])
        rec = result["results"][0]
        self.assertEqual(rec["classification"], "PASSED")
        self.assertEqual(rec["task_id"], task["task_id"])
        self.assertTrue(rec["source_fingerprint"])


class InstallIntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.target = tempfile.mkdtemp(prefix="inst2-")

    def tearDown(self) -> None:
        shutil.rmtree(self.target, ignore_errors=True)

    def test_reinstall_preserves_original_fingerprint_and_uninstall_keeps_modified_file(self) -> None:
        self.assertEqual(installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False), 0)
        rel = ".cursor/rules/harness-ambient.mdc"
        original = load_manifest(self.target)["owned_files"][rel]["sha256"]
        path = os.path.join(self.target, rel)
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n# local edit\n")
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        owned = load_manifest(self.target)["owned_files"][rel]
        self.assertEqual(owned["sha256"], original)
        self.assertTrue(owned.get("locally_modified"))
        ns = type("A", (), {"target": self.target, "dry_run": False, "pack": None})()
        cmd_uninstall(ns)
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as f:
            self.assertIn("# local edit", f.read())

    def test_pack_uninstall_keeps_manifest_gitignore_and_other_pack(self) -> None:
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness", "engineering-doctrine"], dry_run=False)
        owned = load_manifest(self.target)["owned_files"]
        self.assertEqual(owned[".cursor/rules/harness-ambient.mdc"].get("pack"), "engineering-harness")
        ns = type("A", (), {"target": self.target, "dry_run": False, "pack": "engineering-doctrine"})()
        cmd_uninstall(ns)
        manifest = load_manifest(self.target)
        self.assertIsNotNone(manifest)
        self.assertIn("engineering-harness", manifest["packs"])
        self.assertNotIn("engineering-doctrine", manifest["packs"])
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "rules", "harness-ambient.mdc")))
        self.assertFalse(os.path.isfile(os.path.join(self.target, ".cursor", "hooks", "doctrine_enforcement.py")))
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "tools", "new_design_log.py")))
        with open(os.path.join(self.target, ".gitignore"), encoding="utf-8") as f:
            self.assertIn("# BEGIN cursor-hub", f.read())
        cmds = _pre_commands(self.target)
        self.assertEqual(cmds, ["python3 .cursor/hooks/harness_write_gate.py"])

    def test_partial_upgrade_is_reported(self) -> None:
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        path = os.path.join(self.target, ".cursor", "rules", "harness-ambient.mdc")
        with open(path, "a", encoding="utf-8") as f:
            f.write("\n# local\n")
        installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
        manifest = load_manifest(self.target)
        self.assertEqual(manifest.get("install_status"), "partial")
        self.assertTrue(manifest.get("requested_pack_versions"))

    def test_symlinked_parent_destination_is_rejected(self) -> None:
        outside = tempfile.mkdtemp(prefix="out-")
        try:
            os.symlink(outside, os.path.join(self.target, ".cursor"))
            rc = installer.run_install(_REPO_ROOT, self.target, ["engineering-harness"], dry_run=False)
            self.assertEqual(rc, 1)
            self.assertEqual(os.listdir(outside), [])
        finally:
            shutil.rmtree(outside, ignore_errors=True)

    def test_interrupted_task_resume_keeps_identity(self) -> None:
        from cursor_hub.harness.task import resume_task

        task = start_task(self.target, objective="fix", task_class="mechanical", conversation_id="c1")
        resumed = resume_task(self.target, task["task_id"], conversation_id="c1")
        self.assertEqual(resumed["task_id"], task["task_id"])
        self.assertEqual(get_active_task_id(self.target, "c1"), task["task_id"])

    def test_untagged_pack_files_are_removed_by_pack_uninstall(self) -> None:
        self.assertEqual(installer.run_install(_REPO_ROOT, self.target, ["rust-implementation"], dry_run=False), 0)
        manifest = load_manifest(self.target)
        for rec in manifest["owned_files"].values():
            rec.pop("pack", None)
        with open(os.path.join(self.target, ".cursor", "cursor-hub-manifest.json"), "w", encoding="utf-8") as f:
            json.dump(manifest, f)
        ns = type("A", (), {"target": self.target, "dry_run": False, "pack": "rust-implementation"})()
        cmd_uninstall(ns)
        self.assertFalse(os.path.isfile(os.path.join(self.target, ".cursor", "rules", "rust-core.mdc")))
        self.assertTrue(os.path.isfile(os.path.join(self.target, ".cursor", "rules", "design-log.mdc")))


class MigrationPathTests(unittest.TestCase):
    def test_upgrade_from_current_081_manifest_shape(self) -> None:
        target = tempfile.mkdtemp(prefix="mig-")
        try:
            self.assertEqual(installer.run_install(_REPO_ROOT, target, ["engineering-harness"], dry_run=False), 0)
            manifest = load_manifest(target)
            self.assertEqual(manifest["manifest_version"], 2)
            installer.run_install(_REPO_ROOT, target, ["engineering-harness"], dry_run=False)
            again = load_manifest(target)
            self.assertTrue(again["owned_files"])
        finally:
            shutil.rmtree(target, ignore_errors=True)

    def test_v070_install_then_current_upgrade_preserves_project_files(self) -> None:
        tag = subprocess.run(["git", "-C", _REPO_ROOT, "rev-parse", "v0.7.0"], capture_output=True, text=True)
        if tag.returncode != 0:
            self.skipTest("v0.7.0 tag is unavailable")
        export = tempfile.mkdtemp(prefix="hub070-")
        target = tempfile.mkdtemp(prefix="proj070-")
        try:
            archive = subprocess.run(
                ["git", "-C", _REPO_ROOT, "archive", "v0.7.0"],
                capture_output=True,
                check=True,
            )
            subprocess.run(["tar", "-x", "-C", export], input=archive.stdout, check=True)
            installer_py = os.path.join(export, "tools", "install.py")
            if not os.path.isfile(installer_py):
                self.skipTest("v0.7.0 installer is unavailable")
            with open(os.path.join(target, "app.py"), "w", encoding="utf-8") as f:
                f.write("print(1)\n")
            proc = subprocess.run(
                [sys.executable, installer_py, "design-log", target],
                cwd=export,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rc = installer.run_install(_REPO_ROOT, target, ["engineering-harness"], dry_run=False)
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(os.path.join(target, "app.py")))
            self.assertTrue(os.path.isfile(os.path.join(target, ".cursor", "rules", "design-log.mdc")))
        finally:
            shutil.rmtree(export, ignore_errors=True)
            shutil.rmtree(target, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
