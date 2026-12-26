# Authoring guidelines

How to keep packs “just right”: clear purpose, no bloat, commands that force verification.

## Sizing rules

- **One concern per rule.** If a rule file grows beyond a single theme (e.g. “design review bar” or “Rust error handling”), split it.
- **Keep alwaysApply rules short.** If it’s always-on, every conversation pays the token cost. Put long procedures in commands.
- **Commands: one workflow per file.** The command filename must be `{pack-name}__{task}.md` (e.g. `rust-design-review__wf-1-design-review.md` → `/rust-design-review__wf-1-design-review`). Same pattern for python-*, js-ts-*, terraform-* packs. This avoids collisions when installing multiple packs.
- **Agents: one role per file.** Describe behavior and scope; avoid duplicating long rule text.

## Avoid alwaysApply bloat

- Reserve `alwaysApply: true` for a small set of global constraints (design-record policy, delivery-harness ambient policy, optional learning-profile Senior Teacher). Prefer `alwaysApply: false` and `globs` for everything else so rules apply only when relevant files are open.
- If a rule is only needed for a specific command, consider inlining the instructions in the command instead of a separate always-on rule.

## Commands that force verification

Commands that change code should end with an explicit verification step so the model doesn’t skip it:

- **Rust:** “Prefer `cursor-hub verify` when `.cursor/harness/verification.json` exists. Otherwise run `cargo fmt --all -- --check` (then `cargo fmt --all` if needed), `cargo clippy --all-targets -- -D warnings`, and `cargo test`. Optionally `cargo audit`. Do not use `cargo clippy --fix` or silent `--all-features` as verification. If the project has a justfile, `just test` / `just fmt` may substitute when they run non-mutating checks. Fix any failures before considering the task done.”
- **Design/ADR:** “Create the log with `python .cursor/tools/new_design_log.py --slug <name>`; do not guess the next NNN.”
- **Python:** "Run format/lint (e.g. `black .`, `ruff check .`), type check if used (e.g. `mypy .`), and tests (`pytest`). Fix any failures."
- **JS/TS:** "Run lint (e.g. `npm run lint` or `eslint .`), type check if used (`tsc --noEmit` or `npm run typecheck`), and tests (`npm test`). Fix any failures."
- **Terraform:** "Run `terraform fmt -recursive`, `terraform validate`; optionally `terraform plan`. Fix any failures."
- **Refactor:** “Run verification after each step; do not proceed to the next step until it passes.”

State the exact commands and the success criterion (e.g. “all tests pass”, “script prints the new file path”).

## Naming

- **Rules:** `kebab-case.mdc`, descriptive (e.g. `rust-anti-footguns.mdc`, `python-core.mdc`, `terraform-review.mdc`, `design-log.mdc`). Language-scoped: `{language}-{concern}.mdc` (rust, python, js-ts, terraform).
- **Commands:** `{pack-name}__{kebab-case}.md`; the stem is the slash command (e.g. `rust-design-review__wf-1-design-review.md` → `/rust-design-review__wf-1-design-review`). Same for python-*, js-ts-*, terraform-*. See [pack-versioning](pack-versioning.md) for the naming convention.
- **Agents:** language-prefixed `kebab-case.md` (e.g. `rust-design-critic.md`, `rust-implementer.md`, `python-implementer.md`, `terraform-bugfix.md`). Native subagent frontmatter should include `name`, `description`, `model`, and `readonly`.

## Frontmatter (rules)

Every `.mdc` rule must have a YAML frontmatter block with at least:

```yaml
---
description: "Short description for the rule picker"
alwaysApply: true   # or false
globs:             # only if file-scoped
  - "**/*.rs"
---
```

Keep the description to one line so the rule picker stays readable.

## Rule templates

Copy-paste and adapt these templates. Naming for language-scoped rules: `{language}-{concern}.mdc` (e.g. `rust-error-handling.mdc`, `rust-testing.mdc`).

### Always-on rule (alwaysApply: true)

Use sparingly; prefer file-scoped rules to limit token cost.

```yaml
---
description: "One-line description for the rule picker"
alwaysApply: true
---

# Rule title

- **Principle one:** Short instruction. Optional good/bad example.
- **Principle two:** Keep each bullet focused; long procedures belong in commands.
```

### File-scoped rule (globs)

Use for language- or path-specific guidance.

```yaml
---
description: "One-line description for the rule picker"
alwaysApply: false
globs:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# Rule title

- **Do:** Preferred pattern with brief example.
- **Avoid:** Anti-pattern; use X instead.
- Keep under ~50 lines; split into multiple rules if needed.
```

### Example: testing rule

```yaml
---
description: "Testing philosophy: unit vs integration, deterministic, fixtures"
alwaysApply: false
globs:
  - "**/*.rs"
  - "**/tests/**/*.rs"
---

# Testing

- **Unit vs integration:** Use unit tests for pure logic; integration for I/O and cross-module.
- **Deterministic:** No wall clock or unseeded randomness; use mocks for I/O.
- **Fixtures:** Shared setup; avoid duplicating large setup across tests.
```

### Example: API rule

```yaml
---
description: "Public API design: stability, visibility, documentation"
alwaysApply: false
globs:
  - "**/src/lib.rs"
  - "**/src/**/public*.rs"
---

# API design

- **Stability:** Prefer non-breaking changes; document semver expectations.
- **Visibility:** Expose only what callers need; keep internals in crate-private or pub(crate).
- **Docs:** Public items must have doc comments; include examples for non-obvious APIs.
```

## Engineering-doctrine knowledge layers

When editing `skills/engineering-doctrine/`:

- **`decision/`** — problem dimensions and questions; ends with “Possible next investigations”, not technique tutorials.
- **`techniques/`** — optional mechanisms; require **`## Parent decision domain`**; load only when routed.
- **`platforms/`** — scoped IMPLEMENTATION facts; do not fold into generic decision files.
- Do **not** add techniques to core policy or bulk-load technique catalogs in the router.
- Do **not** add platform-specific facts to generic decision doctrine.
- Do **not** promote project findings into the hub without source audit and reuse justification.
- Before a **new decision domain**, show existing domains cannot express the recurring decision.
- Before new **technique/platform** files, define the routing trigger that loads them.
- Every decision/technique doc (except README): **`## Epistemic status`** + **`## Sources`** ([SOURCES.md](../skills/engineering-doctrine/SOURCES.md)).
- Run `python3 tools/validate_doctrine_sources.py`.

