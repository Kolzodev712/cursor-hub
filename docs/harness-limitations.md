# Known limitations and runtime compatibility

## What unit tests establish

- Doctrine hook payload normalization, fail-closed malformed `gate-write` input, workspace-root resolution, and locked state updates.
- Installation planning, conservative legacy ownership recovery, shared `hooks.json` handling, and uninstall path safety.
- Verification runner execution, fingerprint invalidation, mutation detection, specialized-check selection, guarded lifecycle transitions, acceptance-criterion evaluation, review staleness, binding isolation, transactional task updates, and durable budgets.

## What unit tests do not establish

- Live Cursor / Agents Window hook delivery, including real `tool_output` shapes from the editor.
- That `stop.followup_message` is honored in a given installed runtime.
- That multiple `preToolUse` hooks compose. When both doctrine and harness are installed, 0.8.2 registers one composer command instead of relying on unverified multi-hook composition.
- That `beforeSubmitPrompt` delivers the user prompt to the bootstrap hook.
- That `preToolUse` intercepts every managed write tool in every client.
- That custom `.cursor/agents/` files are delegated to as native subagents.
- Comparative productivity versus ordinary Cursor usage.

Capture live hook fixtures by logging stdin of a wrapper command in `.cursor/hooks.json`, then sanitizing secrets. Until that capture exists for a runtime, treat compatibility as **documented but unverified**. Do not treat synthetic fixtures as observed editor events.

In this pass, fetching `https://cursor.com/docs/agent/hooks` returned Agents Window / Grok Build hook documentation. Classic Cursor hook field names were cross-checked against `https://cursor.com/cn/docs/hooks`. Neither fetch is a live Cursor execution.

## Enforcement coverage

Doctrine and harness `preToolUse` gates apply only to the matched write tools (`Write`, `StrReplace`, `ApplyPatch`, `Delete`, `EditNotebook`, `NotebookEdit`). The harness gate rejects paths that escape the project and managed edits to hook scripts, `hooks.json`, the installation manifest, and the ambient harness rule. They do **not** mediate:

- arbitrary terminal / Shell commands
- MCP writes
- format-on-save or external editors

The stop hook can request continuation only for bounded incomplete work. Terminal and blocked outcomes stop without a follow-up. The stop hook does not roll back edits or run the verification suite.

`dependency_changes` and `external_writes` are recorded authorization fields. They are advisory and are not enforced by the write gate.

Fingerprint comparison after a check detects relevant mutation. It does not prevent a command from writing files.

## Evidence integrity

An agent with unrestricted filesystem access can edit recorded results. Treat CI or another trusted runner as the acceptance boundary for consequential changes.

A passing check is evidence that the command succeeded. It is not automatic proof of an arbitrary natural-language acceptance criterion. Semantic relevance may require reviewer or human judgment.

## Classification

Task-class and intent selection from natural language is performed by the model, with a conservative deterministic fallback heuristic in the bootstrap hook. Ambiguous or restricted prompts do not grant writes. It is not a general natural-language authorization engine. After a task record exists, lifecycle and verification requirements are mechanical.

## Worktrees and isolation

Separate Git worktrees isolate harness state when each worktree has its own `.cursor/harness/` directory. They do not isolate databases, ports, Docker resources, or credentials. The harness never discards developer work, merges, pushes, deploys, or runs destructive Git operations.

Conversation identity routes tasks. It is not authentication.

## Installation

Uninstall removes only unmodified files recovered as hub-owned. User-created files, locally modified hub files, and ambiguous legacy paths are left in place. `hooks.json` remains if unrelated entries exist. Shared `.gitignore` markers introduced by the hub are removed on a full uninstall, or when engineering-harness is the pack being removed. `uninstall --pack` keeps the installation manifest and shared files.

0.8.0 manifests that enumerated destination directories are not trusted. Migration recovers a file only when its current bytes match a file the current hub still ships.

## Security boundary

The harness is not a sandbox. Local locks, write gates, and manifests reduce accidental process errors. They do not contain a hostile agent with shell access.
