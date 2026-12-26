# Known limitations and runtime compatibility

## What unit tests establish

- Doctrine hook payload normalization, fail-closed malformed `gate-write` input, workspace-root resolution, and locked state updates.
- Verification runner execution, fingerprint invalidation, task transitions, repair-budget accounting, and install manifests.

## What unit tests do not establish

- Live Cursor / Agents Window hook delivery, including real `tool_output` shapes from the editor.
- That `stop.followup_message` is honored in a given installed runtime.
- That custom `.cursor/agents/` files are delegated to as native subagents in every client.
- Comparative productivity versus ordinary Cursor usage.

Capture live hook fixtures by logging stdin of a wrapper command in `.cursor/hooks.json`, then sanitizing secrets. Until that capture exists for a runtime, treat compatibility as **documented but unverified**.

## Enforcement coverage

Doctrine `preToolUse` gates apply only to the matched write tools (`Write`, `StrReplace`, `ApplyPatch`, `Delete`, `EditNotebook`, `NotebookEdit`). They do **not** mediate:

- arbitrary terminal / Shell commands
- MCP writes
- format-on-save or external editors

The stop hook can request continuation. It does not roll back edits or run the verification suite (that would make the hook slow and unpredictable).

## Evidence integrity

An agent with unrestricted filesystem access can edit recorded results. Treat CI or another trusted runner as the acceptance boundary for consequential changes.

## Classification

Task-class selection from natural language is performed by the model using skill/rule descriptions. It is not a deterministic router. After a task record exists, lifecycle and verification requirements are mechanical.

## Worktrees and isolation

Separate Git worktrees do not isolate databases, ports, Docker resources, or credentials. The harness never discards developer work, merges, pushes, deploys, or runs destructive Git operations.

## Installation

Uninstall removes only unmodified files recorded in the current manifest. User-created files and locally modified hub files are left in place. `hooks.json` may still contain hub entries after uninstall; remove them manually if needed.
