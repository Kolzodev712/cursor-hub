#!/usr/bin/env python3
"""Runtime-contract and regression tests for doctrine hook enforcement."""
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

from cursor_hub.doctrine_enforcement import (
    handle_gate_write,
    handle_track_read,
    load_state,
    read_result_text_from_payload,
    resolve_project_root,
)

HOOK = os.path.join(_REPO_ROOT, "cursor_hub", "doctrine_enforcement.py")


def _run_hook(mode: str, payload, cwd: str) -> subprocess.CompletedProcess[str]:
    raw = payload if isinstance(payload, str) else json.dumps(payload)
    return subprocess.run(
        [sys.executable, HOOK, mode],
        input=raw,
        text=True,
        capture_output=True,
        cwd=cwd,
    )


class DoctrineHookRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="doctrine-hook-runtime-")
        doctrine = os.path.join(self.tmp, ".cursor", "doctrine")
        os.makedirs(doctrine, exist_ok=True)
        os.makedirs(os.path.join(self.tmp, ".cursor", "hooks"), exist_ok=True)
        os.makedirs(os.path.join(self.tmp, ".cursor", "rules"), exist_ok=True)
        os.makedirs(os.path.join(self.tmp, "src"), exist_ok=True)
        self.obj_rel = ".cursor/doctrine/objectives.md"
        self.obj_text = "# Engineering objectives\n\n## Selected properties\n\n- Correctness\n"
        with open(os.path.join(self.tmp, self.obj_rel), "w", encoding="utf-8") as f:
            f.write(self.obj_text)
        with open(os.path.join(doctrine, "components.json"), "w", encoding="utf-8") as f:
            json.dump(
                {
                    "components": [
                        {
                            "id": "core",
                            "patterns": ["src/**"],
                            "required_project_files": [self.obj_rel],
                            "required_doctrine_refs": [],
                        }
                    ]
                },
                f,
            )
        with open(os.path.join(self.tmp, "src", "x.rs"), "w", encoding="utf-8") as f:
            f.write("fn main() {}\n")

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_json_encoded_envelope_grants_full_read_credit(self) -> None:
        session = "json-envelope"
        handle_track_read(
            {
                "tool_name": "Read",
                "tool_input": {"path": self.obj_rel},
                "tool_output": json.dumps({"content": self.obj_text}),
                "conversation_id": session,
                "workspace_roots": [self.tmp],
            },
            self.tmp,
        )
        state = load_state(self.tmp)
        credit = state["sessions"][session]["reads"][self.obj_rel]["credit"]
        self.assertEqual(credit, "full_text")
        out = handle_gate_write(
            {
                "tool_name": "Write",
                "tool_input": {"path": "src/x.rs"},
                "conversation_id": session,
            },
            self.tmp,
        )
        self.assertEqual(out["permission"], "allow")

    def test_unknown_envelope_does_not_grant_full_credit(self) -> None:
        body = read_result_text_from_payload(
            {"tool_output": json.dumps({"unexpected": True, "bytes": 12})}
        )
        self.assertIsNone(body)

    def test_truncated_or_partial_json_string_does_not_unlock(self) -> None:
        session = "partial-json"
        handle_track_read(
            {
                "tool_name": "Read",
                "tool_input": json.dumps({"path": self.obj_rel}),
                "tool_output": json.dumps({"content": "partial snippet only"}),
                "conversation_id": session,
            },
            self.tmp,
        )
        out = handle_gate_write(
            {
                "tool_name": "Write",
                "tool_input": {"path": "src/x.rs"},
                "conversation_id": session,
            },
            self.tmp,
        )
        self.assertEqual(out["permission"], "deny")

    def test_malformed_gate_write_stdin_denies(self) -> None:
        proc = _run_hook("gate-write", "{not json", self.tmp)
        self.assertEqual(proc.returncode, 2)
        data = json.loads(proc.stdout)
        self.assertEqual(data["permission"], "deny")

    def test_empty_and_non_object_stdin_deny(self) -> None:
        for raw in ("", "[]", "null"):
            proc = _run_hook("gate-write", raw, self.tmp)
            self.assertEqual(proc.returncode, 2, raw)
            self.assertEqual(json.loads(proc.stdout)["permission"], "deny")

    def test_missing_tool_name_denies_gate_write(self) -> None:
        proc = _run_hook("gate-write", {"workspace_roots": [self.tmp]}, self.tmp)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["permission"], "deny")

    def test_nested_cwd_does_not_bypass_when_workspace_roots_present(self) -> None:
        nested = os.path.join(self.tmp, "nested", "sub")
        os.makedirs(nested, exist_ok=True)
        proc = _run_hook(
            "gate-write",
            {
                "tool_name": "Write",
                "tool_input": {"path": os.path.join(self.tmp, "src", "x.rs")},
                "cwd": nested,
                "workspace_roots": [self.tmp],
                "conversation_id": "nested",
            },
            nested,
        )
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["permission"], "deny")

    def test_nested_process_cwd_walks_up_to_project_root(self) -> None:
        nested = os.path.join(self.tmp, "nested", "sub")
        os.makedirs(nested, exist_ok=True)
        resolved = resolve_project_root({"cwd": nested}, nested)
        self.assertEqual(os.path.abspath(resolved or ""), os.path.abspath(self.tmp))
        proc = _run_hook(
            "gate-write",
            {
                "tool_name": "Write",
                "tool_input": {"path": os.path.join(self.tmp, "src", "x.rs")},
                "conversation_id": "walk",
            },
            nested,
        )
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertEqual(json.loads(proc.stdout)["permission"], "deny")

    def test_cwd_is_not_preferred_over_workspace_roots(self) -> None:
        nested = os.path.join(self.tmp, "crate")
        os.makedirs(nested, exist_ok=True)
        resolved = resolve_project_root(
            {"cwd": nested, "workspace_roots": [self.tmp]},
            nested,
        )
        self.assertEqual(os.path.abspath(resolved or ""), os.path.abspath(self.tmp))

    def test_concurrent_track_read_preserves_all_credits(self) -> None:
        files = []
        for i in range(20):
            rel = f".cursor/doctrine/f{i}.md"
            path = os.path.join(self.tmp, rel)
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"file {i}\n")
            files.append((rel, path))

        errors: list[str] = []

        def worker(i: int) -> None:
            rel, path = files[i]
            with open(path, encoding="utf-8") as f:
                content = f.read()
            proc = _run_hook(
                "track-read",
                {
                    "tool_name": "Read",
                    "tool_input": {"path": path},
                    "tool_output": json.dumps({"content": content}),
                    "workspace_roots": [self.tmp],
                    "conversation_id": "conc",
                },
                self.tmp,
            )
            if proc.returncode != 0:
                errors.append(proc.stderr or proc.stdout)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        state = load_state(self.tmp)
        reads = state.get("sessions", {}).get("conc", {}).get("reads", {})
        self.assertEqual(len(reads), 20)
        for rel, _path in files:
            self.assertEqual(reads[rel]["credit"], "full_text")

    def test_path_traversal_not_rewritten_by_lstrip(self) -> None:
        out = handle_gate_write(
            {
                "tool_name": "Write",
                "tool_input": {"path": "../outside.rs"},
                "conversation_id": "escape",
            },
            self.tmp,
        )
        self.assertEqual(out["permission"], "deny")


if __name__ == "__main__":
    unittest.main()
