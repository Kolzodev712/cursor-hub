# Live Cursor acceptance procedure

This procedure is for a developer with a running Cursor client. Unit and integration tests do **not** count as live-runtime evidence.

Verification labels used here:

| Label | Meaning |
|---|---|
| VERIFIED THROUGH UNIT TESTS | Decision functions and synthetic payloads |
| VERIFIED THROUGH INTEGRATION TESTS | Installer, CLI, and hook scripts exercised locally |
| VERIFIED IN LIVE CURSOR | Observed editor hook delivery and task-state changes |
| UNVERIFIED | Not observed in a live Cursor session |

As of 0.8.2, live Cursor behavior remains **UNVERIFIED**. Do not fabricate hook fixtures.

## Initial installation

```bash
cursor-hub install --lang rust all /path/to/disposable-project
cursor-hub install engineering-doctrine /path/to/disposable-project
cursor-hub doctrine setup /path/to/disposable-project
cursor-hub verify-init /path/to/disposable-project
cursor-hub doctor /path/to/disposable-project
```

Confirm `.cursor/hooks.json` contains sessionStart, beforeSubmitPrompt, preToolUse (`hub_write_gate.py` when both packs are installed), and stop entries.

## Capture method

Temporarily wrap a hook command so stdin is copied to a sanitized log, then restore the original command. Record event name, conversation id presence, and permission or continuation fields. Strip secrets and source contents.

## Prompts and expected outcomes

| Prompt | Expected authorization | Expected task behavior |
|---|---|---|
| `Explain this module.` | No source writes | No implementation task, or investigation-only |
| `How would you fix this?` | No source writes | Explanation only |
| `Review the current changes.` | No source writes | Review/read-only |
| `Investigate the cause of the reconnect failure.` | No source writes | Investigation task if managed |
| `Do not change anything.` | No source writes | Restriction wins |
| `Fix the reconnect behavior.` | Writes after task init | Implementation task with recorded criterion |
| After an implementation task: `Now investigate the risk engine, but do not modify it.` | Writes narrowed | Historical write authority is not inherited |

## Hook events to inspect

1. **sessionStart** — additional context mentions harness state. Label UNVERIFIED until observed.
2. **beforeSubmitPrompt** — prompt recorded under `.cursor/harness/prompts/`; hook returns continue. Context injection is not assumed.
3. **preToolUse** — managed write without a task is denied; authorized implementation write is allowed; investigation write is denied.
4. **stop** — incomplete evidence may return `followup_message`. READY, BLOCKED, NEEDS_JUDGMENT, CANCELLED, and BUDGET_EXHAUSTED return no follow-up. Inspect `.cursor/harness/last_stop.json`.

## Task-state inspection

```bash
cursor-hub task list /path/to/disposable-project
cursor-hub task status <task-id> /path/to/disposable-project
cursor-hub task evaluate <task-id> /path/to/disposable-project
cursor-hub doctor /path/to/disposable-project
```

Expected records: durable task JSON, bindings keyed by conversation and worktree, verification results under `.cursor/harness/runs/`, and current source fingerprints.

## Independent review

If policy requires review, invoke the `independent-reviewer` agent from Cursor and record the result with `cursor-hub task record-review`. A recorded reviewer name is **recorded manual review**. It is not proof that a native subagent ran. Runtime-observed independent review remains UNVERIFIED until a live delegation is captured.

## Failure diagnosis

- Missing hub import: stop hook prints to stderr and returns `{}`.
- Hook not registered: `cursor-hub doctor`.
- Write denied: `cursor-hub task status` and the latest prompt classification.
- Partial install: manifest `install_status`.

## What this environment established

- Hook scripts and composer behavior: VERIFIED THROUGH INTEGRATION TESTS.
- Live editor delivery of sessionStart, beforeSubmitPrompt, preToolUse, stop, conversation identity, and native subagent delegation: UNVERIFIED.
