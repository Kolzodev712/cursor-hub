# Cursor primitives

Brief reference for how this hub uses Cursor’s building blocks.

## Rules (`.cursor/rules/*.mdc`)

- **What:** Persistent instructions the model can see. Stored as Markdown with YAML frontmatter.
- **When:** Either **always** (`alwaysApply: true`) or when **specific files** are in context (`globs: ["**/*.rs"]`).
- **Use:** Standards, “how we work” (e.g. design records, delivery harness), language-specific guidelines. Keep each rule focused and short; long procedures belong in commands. Learning-mode Senior Teacher is optional and not part of a default install.

## Commands (`.cursor/commands/*.md`)

- **What:** Slash-triggered workflows (e.g. `/rust-design-review__wf-1-design-review`, `/rust-review__standalone-pr-review`, `/documentation__standalone-architecture-doc`). Stored as Markdown.
- **When:** User types `/` and picks a command; the command content is used as instructions for that turn.
- **Use:** Multi-step workflows (design review, implement from log, add tests, bugfix, refactor-safe, PR review, documentation). Make the steps explicit and, where relevant, require verification (e.g. run cargo test, run the design-log validator).

## Agents (`.cursor/agents/*.md`)

- **What:** Specialized agent personas. Each file describes behavior and scope for an agent.
- **When:** Cursor can invoke them as native subagents. Slash commands also inline the matching role when you run that workflow.
- **Use:** Focused roles with unique filenames (`rust-design-critic.md`, `independent-reviewer.md`, …) so multi-pack installs do not collide.

## Comparison table

| Primitive | Location | Format | How activated | Purpose | Scope |
|-----------|----------|--------|----------------|---------|-------|
| **Rules** | `.cursor/rules/*.mdc` | Markdown + YAML frontmatter | Always (`alwaysApply: true`) or when globs match open files | Guardrails, standards, language/style | Per-file or global |
| **Commands** | `.cursor/commands/*.md` | Markdown | User runs `/command-name` | Multi-step workflows, one-off tasks | Single run |
| **Agents** | `.cursor/agents/*.md` | Markdown + YAML frontmatter | Native subagent, or inlined by the matching command | Persona, tone, checklist for that role | Per role |
| **Skills** (if adopted) | `.cursor/skills/` or hub-only | Skill definition | When skill is invoked | Reusable authoring or tooling workflows | As defined |

Use this table to choose the right primitive or to author new ones; see [authoring-guidelines.md](authoring-guidelines.md) for rule templates and [command-authoring-examples.md](command-authoring-examples.md) for command examples.

## Hooks

**Hooks:** The **engineering-harness** pack merges bootstrap, write-gate, and stop hooks. The optional **engineering-doctrine** pack merges write gates (for example, require project doctrine reads before writes to classified paths). See [harness.md](harness.md) and [engineering-doctrine.md](engineering-doctrine.md). Live hook delivery remains unverified until captured from the target runtime.

**Skills:** Hub skills live under `skills/` in the repo; packs may declare `skills:` dependencies in `pack.yml` for automatic install into `.cursor/skills/`.

## Summary

- **Rules** = always-on or file-scoped guardrails.
- **Commands** = on-demand workflows triggered by `/`.
- **Agents** = specialized assistants invoked by name or flow.
