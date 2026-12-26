# Engineering harness — daily use

The harness lets you describe an engineering objective in natural language. Delivery is the default profile. Slash commands remain available as explicit entry points.

This document describes **implemented** commands only.

## Install into a new Rust project

From a cursor-hub Git checkout:

```bash
python -m pip install -e .
cursor-hub install --dry-run --lang rust all /path/to/project
cursor-hub install --lang rust all /path/to/project
cursor-hub verify-init /path/to/project
```

Edit `/path/to/project/.cursor/harness/verification.json` so the commands match the project and CI. Do not enable `--all-features` if the crate has mutually exclusive features.

Optional: `cursor-hub install engineering-doctrine /path/to/project` for doctrine gates.

## Upgrade an existing installation

```bash
git -C /path/to/cursor-hub pull
cursor-hub install --dry-run --lang rust all /path/to/project
cursor-hub install --overwrite --lang rust all /path/to/project
```

`--overwrite` replaces hub-owned rule/command/agent/skill files. It does not replace numbered design logs or bootstrapped doctrine. Locally modified files should be reviewed first: the installer writes `.cursor/cursor-hub-manifest.json` with owned-file fingerprints.

See [migration-0.8.md](migration-0.8.md).

## Delivery vs learning

| Profile | How to select | Behavior |
|---|---|---|
| Delivery (default) | Language bundle install; `cursor-hub profile delivery` | Investigate immediately; ask only when the answer changes the outcome |
| Learning | `cursor-hub install learning <target>` and `cursor-hub profile learning` | Senior Teacher questions-first rule is always applied |

Do not install the learning pack for ordinary production work. `cursor-hub profile delivery` removes `.cursor/rules/senior-teacher.mdc`.

## Configure verification

Project-owned file: `.cursor/harness/verification.json` (version 1).

Required fields: `version`, `checks.<id>.argv` (list of strings, not a shell string).

```bash
cursor-hub verify-init .
cursor-hub verify --level fast
cursor-hub verify --level completion --task <task-id>
cursor-hub fingerprint
```

Missing config is reported as `BLOCKED`. The runner does not invent commands. Verification argv must be non-mutating (`clippy --fix` is rejected).

Evidence is stored under `.cursor/harness/runs/<task-id>/`. Results include command, cwd, timestamps, exit status, classification, output, and source/config fingerprints.

Classifications: `PASSED`, `FAILED`, `BLOCKED`, `TIMED_OUT`, `SKIPPED`, `STALE`. Skipped, blocked, or stale required checks do not count as success.

Local evidence is not tamper-proof against an agent with unrestricted filesystem access. Consequential acceptance should be independently verified by CI.

## Start an ordinary development task

Natural language is enough, for example:

> Fix the reconnect behavior in the market data component. Preserve message ordering and prevent duplicate processing.

The delivery rule tells the agent to classify the task, load the engineering-harness skill, and continue without waiting for a chain of slash commands.

Manual equivalent:

```bash
cursor-hub task start --objective "Fix reconnect behavior; preserve ordering" --class bug --accept "no duplicate processing"
```

## Start an investigation-only task

> Investigate lock contention in the market data state manager and determine whether the synchronization model should change.

```bash
cursor-hub task start --objective "Investigate lock contention" --class investigation --investigate
```

`--investigate` records `authorize_writes: false`. Source changes make completion `BLOCKED`.

## Manual workflows

Existing slash commands still work, for example `/rust-bugfix__wf-1-investigation` and `/rust-review__standalone-pr-review`. Prefer them when you want a deliberate audit rather than the automatic loop.

## Inspect progress and evidence

```bash
cursor-hub task status <task-id>
cursor-hub task evaluate <task-id>
```

## Resume an interrupted task

Task records live in `.cursor/harness/tasks/<task-id>.json`. The active task id is in `.cursor/harness/active.json`. After a new session:

```bash
cursor-hub task status <task-id>
cursor-hub verify --task <task-id>
```

If source files changed, previous results become `STALE` and must be re-run.

## Blockers

The harness stops when:

- verification config is missing
- a required check is `BLOCKED` (environment)
- repair budget is exhausted (`cursor-hub` default: 3 attempts)
- investigation tasks changed source
- material review findings remain

Do not weaken checks to finish. Report the recorded blocker.

## Disable or override automation

- Omit or remove the engineering-harness pack to drop the ambient harness rule and stop hook.
- Remove the `stop` entry from `.cursor/hooks.json` to disable automatic continuation.
- Run slash commands manually.
- `cursor-hub uninstall <target>` removes unmodified hub-owned files listed in the manifest.

## Runtime limits

Stop-hook continuation uses the documented `followup_message` field and a default `loop_limit` of 5. Unit tests exercise the decision function; they do not prove live editor behavior. See [harness-limitations.md](harness-limitations.md).
