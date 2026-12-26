# Engineering harness — daily use

The harness lets you describe an engineering objective in natural language. Delivery is the default profile. Slash commands remain available as explicit entry points.

This document describes **implemented** commands only. Local CLI and hook checks are process controls, not an operating-system sandbox. An agent with unrestricted filesystem or terminal access can bypass them.

## Install into a new Rust project

From a cursor-hub Git checkout:

```bash
python -m pip install -e .
cursor-hub install --dry-run --lang rust all /path/to/project
cursor-hub install --lang rust all /path/to/project
cursor-hub verify-init /path/to/project
cursor-hub doctor /path/to/project
```

Edit `/path/to/project/.cursor/harness/verification.json` so the commands match the project and CI. Do not enable `--all-features` if the crate has mutually exclusive features.

Optional: `cursor-hub install engineering-doctrine /path/to/project` for doctrine gates.

## Upgrade an existing installation

```bash
git -C /path/to/cursor-hub pull
cursor-hub install --dry-run --lang rust all /path/to/project
cursor-hub install --overwrite --lang rust all /path/to/project
cursor-hub doctor /path/to/project
```

The installer plans destinations before writing. Ownership is recorded from actual install operations, not from a scan of `.cursor/`. `--overwrite` refreshes previously hub-owned files, including locally modified hub copies. It does not replace project-owned files. Numbered design logs and bootstrapped doctrine stay project-owned. `hooks.json` and `.gitignore` are shared configuration: the hub manages only the entries it introduced.

See [migration-0.8.2.md](migration-0.8.2.md).

## Delivery vs learning

| Profile | How to select | Behavior |
|---|---|---|
| Delivery (default) | Language bundle install; `cursor-hub profile delivery` | Investigate immediately; ask only when the answer changes the outcome |
| Learning | `cursor-hub install learning <target>` and `cursor-hub profile learning` | Senior Teacher questions-first rule is always applied |

Do not install the learning pack for ordinary production work. `cursor-hub profile delivery` removes `.cursor/rules/senior-teacher.mdc` only when that file is verified unmodified hub-owned content. A user-owned or locally modified rule with the same name is preserved.

## Configure verification

Project-owned file: `.cursor/harness/verification.json` (version 1).

Required fields: `version`, `checks.<id>.argv` (list of strings, not a shell string). Check identifiers must be simple tokens. Implementation task classes need a non-empty completion list. Investigation classes may have an empty completion list.

```bash
cursor-hub verify-init .
cursor-hub verify --level fast
cursor-hub verify --level completion --task <task-id>
cursor-hub verify --task <task-id> --check <check-id>
cursor-hub fingerprint
```

Missing config is reported as `BLOCKED`. The runner does not invent commands. Verification argv must be non-mutating (`clippy --fix` is rejected). After each check the runner recomputes the source fingerprint. Unexpected relevant mutation is recorded as `MUTATED` and does not count as successful verification. Generated artifacts may be declared in `generated_artifacts`.

Evidence is stored under `.cursor/harness/runs/<task-id>/`. Results include command, cwd, timestamps, exit status, classification, observed facts, diagnostic interpretation, and source/config fingerprints. Output can contain secrets; treat run records as sensitive and keep them out of version control.

Classifications: `PASSED`, `FAILED`, `BLOCKED`, `TIMED_OUT`, `SKIPPED`, `STALE`, `MUTATED`. Only a missing executable is classified as `BLOCKED` without further evidence. `ModuleNotFoundError` is a failed observation until compared with a baseline.

Operational state under `.cursor/harness/tasks/`, `runs/`, `bindings.json`, and lock files does not affect the source fingerprint. `.cursor/harness/verification.json` does. The fingerprint covers tracked and relevant untracked inputs, including SQL, Dockerfiles, shell, native sources, fixtures, and executable-bit changes. Declared verification inputs that are missing or unreadable fail the fingerprint rather than being skipped.

## Start an ordinary development task

Natural language is enough for ordinary work. Prompt classification is probabilistic and conservative. Where Cursor delivers `beforeSubmitPrompt` and `preToolUse`, the harness records a conversation-scoped prompt excerpt and refuses managed source writes until durable task state exists.

| Request | Writes authorized? |
|---|---|
| `Explain this module.` | No |
| `How would you fix this?` | No |
| `Review the current changes.` | No |
| `Investigate the cause of the reconnect failure.` | No |
| `Do not change anything.` | No |
| `What changes would you recommend?` | No |
| `Fix the reconnect behavior.` | Yes, after task initialization |
| `Implement the proposed correction.` | Yes, after task initialization |

A later investigation, review, explanation, or restriction prompt narrows an earlier implementation task, including follow-ups such as `Now investigate the risk engine` and `continue investigating`. A follow-up implementation prompt such as `also add tests` keeps write authority. Historical write authority is not reused for a new objective. Managed writes cannot leave the project or edit harness control files such as `hooks.json` and hook scripts.

Manual equivalent:

```bash
cursor-hub task start --objective "Fix reconnect behavior; preserve ordering" --class bug --accept "no duplicate processing"
cursor-hub task define <task-id> --accept "Prevent duplicate message processing" --scope "src/reconnect"
```

Mechanical work may omit `--accept`; the harness records one lightweight criterion from the objective. Other implementation classes cannot become READY without recorded acceptance criteria. Automatically initialized implementation tasks receive a criterion from the recorded objective and can add more with `task define`.

Intent and authorization are separate from task class:

```bash
cursor-hub task start --objective "Reduce parse latency" --class performance --intent implement
cursor-hub task start --objective "Measure parse latency" --class performance --investigate
```

## Start an investigation-only task

```bash
cursor-hub task start --objective "Investigate lock contention" --class investigation --investigate
```

`--investigate` records `authorize_writes: false`. Source changes make completion `BLOCKED`.

## Inspect progress and evidence

```bash
cursor-hub task list
cursor-hub task status <task-id>
cursor-hub task define <task-id> --accept "<criterion>"
cursor-hub task evaluate <task-id>
cursor-hub task evidence <task-id>
cursor-hub task evidence <task-id> --criterion AC-001 --check <check-id>
cursor-hub task evidence <task-id> --criterion AC-001 --judgment "<note>"
cursor-hub task findings <task-id>
cursor-hub task record-review <task-id> --reviewer <name> --outcome no_defects
cursor-hub task mark-ready <task-id>
cursor-hub task accept <task-id> --human
cursor-hub task resume <task-id>
cursor-hub task cancel <task-id>
cursor-hub task report <task-id>
cursor-hub doctor .
```

`task evaluate` reports READY only when required checks are current, acceptance criteria have validated evidence or recorded judgment, required review is current, optional-review material findings are disposed, and scope was respected. Investigation, review-finding, and benchmark evidence must resolve to an artifact or recorded finding. `task mark-ready` and `task accept` enforce those prerequisites. Generic `task transition` cannot move a task to READY or ACCEPTED. `task accept --human` records explicit human acceptance. A CLI acceptance without `--human` is recorded as CLI acceptance, not as independently verified human approval.

Authorization coverage: `source_writes`, `allowed_paths`, and `protected_paths` are enforced by the write gate for matched write tools. `dependency_changes` and `external_writes` are recorded and advisory; they are not enforced.

## Resume an interrupted task

```bash
cursor-hub task resume <task-id> --conversation-id <id>
```

Resume checks worktree identity, rebinds the conversation, preserves budget counters, and reports stale evidence plus the next required action.

Bindings are stored in `.cursor/harness/bindings.json` and keyed by worktree and conversation. Starting one conversation's task does not replace another conversation's binding. A task started without a conversation id is not automatically attached to an unrelated conversation. Conversation identity is a routing key, not a security boundary. If the runtime does not supply `conversation_id`, automatic routing stays conservative and may require an explicit resume.

## Blockers

The harness stops when:

- verification config is missing
- a required check is `BLOCKED` because a configured executable is missing
- verification mutated relevant inputs
- repair, verification, review, continuation, or duration budget is exhausted
- investigation tasks changed source
- required independent review is missing or stale
- material review findings remain
- acceptance criteria lack evidence or judgment

Do not weaken checks to finish. Report the recorded blocker. Resume does not reset budgets or reopen a terminal task. After a STOP outcome, inspect `cursor-hub task status` and `.cursor/harness/last_stop.json`.

## Disable or override automation

- Omit or remove the engineering-harness pack to drop the ambient harness rule and hooks.
- Remove hub hook entries from `.cursor/hooks.json` to disable automatic bootstrap, write gating, or continuation.
- Run slash commands manually.
- `cursor-hub uninstall <target>` removes unmodified verified hub-owned files and hub hook entries. Ambiguous legacy paths are preserved and reported.
- `cursor-hub uninstall --pack <name> <target>` removes that pack's unmodified owned files and hook entries. Shared files and the installation manifest remain.

## Runtime limits

Documented Cursor hook fields include `conversation_id`, `workspace_roots`, `stop.followup_message`, `sessionStart.additional_context`, `beforeSubmitPrompt.continue`, and `preToolUse.permission`. In this implementation environment, `https://cursor.com/docs/agent/hooks` resolved to Agents Window / Grok Build hook documentation rather than a live Cursor editor session. Unit tests exercise the decision functions and synthetic payloads. They do not prove live editor behavior. See [harness-limitations.md](harness-limitations.md).

The stop hook does not run the verification suite. Continuation uses `followup_message` only when a bounded additional action is required. READY, ACCEPTED, BLOCKED, NEEDS_JUDGMENT, CANCELLED, BUDGET_EXHAUSTED, and runtime errors stop without requesting more agent execution. Live Cursor honor of these fields is unverified; follow [live-cursor-acceptance.md](live-cursor-acceptance.md).
