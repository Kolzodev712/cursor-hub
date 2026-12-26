# Catalog of packs

Packs live under `packs/cursor/`. Each has a `pack.yml` and optional `.cursor/rules/`, `.cursor/commands/`, `.cursor/agents/`. Command filenames use the `pack-name__command-name` convention so installing multiple packs does not collide.

## system-orchestration (optional — construction kit and offline simulation)

**Purpose:** Design and review event-driven AI systems using explicit missions, bounded authority, state transitions, evidence and recovery. Includes an offline reference supervisor, not a live autonomous runtime.

**Install:** `cursor-hub install system-orchestration <target>` — not part of default `--lang` bundles or `all`. Install the optional CLI validation dependency from the hub checkout with `python -m pip install -e '.[orchestration]'`.

**Contents:** `/system-orchestration__design`, `/system-orchestration__review`, a scoped non-always-on rule, a read-only reviewer role, the `system-orchestration` skill, references and synthetic repository/maintenance examples. No hooks, credentials, services, provider calls or real action executors.

**CLI:** `cursor-hub orchestration schema`, `validate`, `simulate`, and `replay`. Simulation is in-memory unless a journal path is explicitly supplied. Project doctrine, fault-first and user-led/no-code learning boundaries remain unchanged. See [docs/system-orchestration.md](docs/system-orchestration.md).

---

There are **three ways** to use commands:

1. **Main workflow** — Use design review, implement, and/or add tests in any order or on their own. Each pack numbers its own workflow steps (e.g. rust-design-review has wf-1, rust-implementation has wf-1, rust-testing has wf-1). Workflow commands record a design-log step when the change is significant. Routine work can use a completion record instead. To create a log manually, use `/design-log__create`. Default delivery installs also include the engineering harness; natural language is enough for ordinary tasks.
2. **Other structured flows** — **Bugfix** (investigation → proposed solution → resolution) and **Refactor** (assessment → execute → verify improvement, for Rust / Python / JS/TS) are linear multi-step flows; see below.
3. **Standalone commands** — Use when you have a specific need (strict gates, small safe refactor, PR review, decision summary); not part of a numbered workflow.

---

## _shared (foundation)

**Purpose:** Concise design-record policy. Always included when installing any other pack.

**Contents:**

- **Rules:** `design-log.mdc` — routine work uses a completion record; significant decisions use `.cursor/design-log/`. Templates live in the `design-log-methodology` skill.

**No commands or agents.** Other packs add those.

---

## engineering-harness (included in `--lang` bundles)

**Purpose:** Delivery-profile ambient policy, workflow discovery skill, verification/task CLI integration, independent reviewer, and stop-hook continuation.

**Install:** included in `cursor-hub install --lang <language> all <target>`; or `cursor-hub install engineering-harness <target>`.

**Contents:** `harness-ambient.mdc`, `/engineering-harness__task-start`, `/engineering-harness__evaluate`, `independent-reviewer` agent, skills `engineering-harness` and `design-log-methodology`, bootstrap/write-gate/stop hooks, and `hub_write_gate.py` when doctrine is also installed. See [docs/harness.md](docs/harness.md).

---

## learning (optional)

**Purpose:** Senior Teacher questions-first profile. Not installed by default.

**Install:** `cursor-hub install learning <target>` then `cursor-hub profile learning <target>`.

---

## engineering-doctrine (optional — ambient engineering)

**Purpose:** Short always-on **policy rule**, **engineering-doctrine** skill (decision router + reference topics), **project doctrine** bootstrap under `.cursor/doctrine/`, and **hooks** that record doctrine/skill reads and block writes to classified paths until required context was read in the session.

**Install:** `cursor-hub install engineering-doctrine <target>` — **not** part of default `--lang rust all` unless you add it explicitly.

**Contents:**

- **Rule:** `engineering-doctrine-ambient.mdc` — classify components, consult doctrine progressively, evidence bar.
- **Skill:** `engineering-doctrine` (installed to `.cursor/skills/`).
- **Hooks:** merged into `.cursor/hooks.json`; scripts under `.cursor/hooks/`.

See [docs/engineering-doctrine.md](docs/engineering-doctrine.md).

---

## fault-first (optional — read-only failure analysis)

**Purpose:** Explicit, bounded failure-oriented review of a named component, boundary, or top event. Uses FMEA-/FTA-/STPA-*inspired* reasoning without claiming standards compliance. Read-only: no edits, no test execution, no hooks.

**Install:** `cursor-hub install fault-first <target>` — **not** part of default `--lang` bundles.

**Contents:**

- **Command:** `/fault-first__analyze` — delegates to the `fault-first` skill.
- **Agent:** `fault-first-analyst.md` — skeptical analyst role (not an implementer).
- **Skill:** `fault-first` (installed to `.cursor/skills/` via `pack.yml` `skills:`).

See [docs/fault-first.md](docs/fault-first.md).

---

## Main workflow (use in any order or on their own)

Each pack has its own workflow step numbering. Use design review, implement, and/or add tests as needed — you are not forced to run all of them. Significant workflow steps record a design log; routine work can keep a completion record.

| Pack | Command | Description |
|------|---------|-------------|
| **rust-design-review** | `/rust-design-review__wf-1-design-review` | Strict design review: critical questions, alternatives, recommended option, risks, verification. Record a design log for significant decisions. |
| **rust-implementation** | `/rust-implementation__wf-1-implement-module` | Implement from the design log when one exists; cite log; stepwise phases; verification loop; **Implementation results** appended when a log is in use. |
| **rust-testing** | `/rust-testing__wf-1-add-tests-only` | Add or extend tests only; no prod code changes; justify coverage. **Verification** updated in the design log when a log is in use. |

**Design log (manual):** To create a new log without running a workflow step, use `/design-log__create`. To record a step manually, use `/design-log__record-step`.

---

## Bugfix workflow (separate)

**Not connected to the main design → implement → test flow.** Use for non-trivial bugs that need investigation and a proposed solution before coding. Each step records in its own design log (e.g. `bugfix-<name>.md`).

| Step | Command | Description |
|------|---------|-------------|
| **Standalone** | `/rust-bugfix__standalone-fix-small-bug` | Point the agent to identify and fix a small bug; minimal workflow, design log optional. |
| **1. Investigation** | `/rust-bugfix__wf-1-investigation` | Bug investigation and evidence collection. Design log: Investigation section (reproduction, evidence, scope, hypotheses). |
| **2. Proposed solution** | `/rust-bugfix__wf-2-proposed-solution` | Proposed solution and design trade-offs. Design log: Proposed solution, Trade-offs, Verification plan. |
| **3. Resolution** | `/rust-bugfix__wf-3-resolution` | Systematic resolution: implement fix, verification. Design log: Resolution section. |

---

## Refactor workflow (Rust, Python, JS/TS)

**Linear assessment → refactor → improvement review.** Challenge whether an abstraction or dependency **still earns its place**, execute phased changes aligned with that assessment, then **verify improvement** against explicit criteria—not only that tests/lint/tsc pass. Separate from main design → implement → test.

**Safer-but-narrow standalone refactors:** behavior-preserving cleanups → `/<lang>-implementation__standalone-refactor-safe`.

| Step | Rust | Python | JS/TS |
|------|------|--------|-------|
| **1. Assess fit & alternatives** | `/rust-refactor__wf-1-assess-fit-and-alternatives` | `/python-refactor__wf-1-assess-fit-and-alternatives` | `/js-ts-refactor__wf-1-assess-fit-and-alternatives` |
| **2. Execute refactor** | `/rust-refactor__wf-2-execute-refactor` | `/python-refactor__wf-2-execute-refactor` | `/js-ts-refactor__wf-2-execute-refactor` |
| **3. Verify improvement** | `/rust-refactor__wf-3-verify-improvement` | `/python-refactor__wf-3-verify-improvement` | `/js-ts-refactor__wf-3-verify-improvement` |

**Design log (all three stacks):** **Refactor assessment** → **Refactor implementation** → **Refactor outcome review**; stamps `refactor-assessment`, `refactor-implement`, `refactor-outcome-review` (same validator flags for every language).

---

## Standalone commands

Use when you have a specific need. **Not** intended to be followed in the structured order above.

### Gates (strict / dev-led)

You drive the inputs; the model refuses to propose solutions or write code until you provide the required shape. Use when you want maximum control.

| Command | Description |
|--------|-------------|
| `/rust-design-review__gate-design` | Refuse to propose a solution until you provide complete architecture (modules, data flow, alternatives); BLOCKED + MISSING + questions → then PROPOSED PLAN only. |
| `/rust-implementation__gate-impl` | Refuse to write code until you provide types, error types, function signatures, and wiring; then implement only function bodies. |
| `/rust-testing__gate-test` | Refuse to write test code until you provide full test breakdown; then implement tests exactly as specified. |

### Design / decisions

| Command | Description |
|--------|-------------|
| `/rust-design-review__standalone-decision-summary` | Summarize final decision and why alternatives were rejected (paste into log or ADR). |

### Refactor / review

| Command | Description |
|--------|-------------|
| `/rust-implementation__standalone-refactor-safe` | Plan 3–6 steps; limit files per step; run tests after each step; no behavior change (`cargo`; lighter than **rust-refactor** wf‑1–3). |
| `/python-implementation__standalone-refactor-safe` | Same intent for Python (format/lint/test each step; lighter than **python-refactor** wf‑1–3). |
| `/js-ts-implementation__standalone-refactor-safe` | Same intent for JS/TS (lint/typecheck/test each step; lighter than **js-ts-refactor** wf‑1–3). |
| `/rust-review__standalone-pr-review` | File-by-file review with must-fix vs nice-to-have. |
| `/rust-review__standalone-risky-changes-scan` | Flag unsafe, unwrap, panics, new deps, public API breaks. |

### Documentation

| Command | Description |
|--------|-------------|
| `/documentation__standalone-architecture-doc` | General-level architecture doc: components, boundaries, data flow, tech stack. |
| `/documentation__standalone-feature-doc` | In-depth feature-specific doc: behavior, APIs, examples, edge cases. |
| `/documentation__standalone-workflow-doc` | General-level workflow doc: how work gets done, phases, tooling, conventions. |
| `/documentation__standalone-specific-workflow-doc` | In-depth specific workflow doc: step-by-step guide for one workflow, with examples. |
| `/documentation__standalone-bug-summary` | Bug summary: what was wrong, root cause, fix, verification (for tickets or handoffs). |

### Security

| Command | Description |
|--------|-------------|
| `/security__standalone-audit` | One-pass security review: vulnerabilities, deps, secrets, auth, crypto, misconfiguration, CI/CD; report with severity and recommendations. |

### Fault-first (read-only)

| Command | Description |
|--------|-------------|
| `/fault-first__analyze` | Bounded failure analysis for an explicitly scoped component or top event; epistemic labels, falsifiable test proposals, no autonomous implementation. |

---

## Pack reference (by pack)

### design-log

**Purpose:** Create and update design logs. Main workflow (wf-1 per design-review/implementation/testing), bugfix wf-1–wf-3, and **refactor** wf‑1–wf‑3 (**rust-refactor**, **python-refactor**, **js-ts-refactor**) record where a log is in use; this pack provides manual commands and the recording rule reference.

**Rules:** `design-log-record.mdc` — how to create/append after each workflow step.

**Commands:** design-log__create (create new log with template), design-log__record-step (manually record a step).

**Workflow verification:** Workflow commands (not standalone) run `python .cursor/tools/validate_workflow_design_log.py --step <step>` after recording. The script expects either an exact line **`[cursor-hub workflow] step=<step>`** (for slim templates) **or** the older legacy section titles for that step. If validation fails, add the missing log content **and/or** the stamp line and re-run until it passes.

**Agents:** `design-log.md`.

### rust-design-review

**Purpose:** Design review bar, ADR creation, decision summaries.

**Rules:** `rust-design-review.mdc`.

**Commands (structured):** wf-1-design-review (step 1).  
**Commands (standalone):** gate-design, standalone-decision-summary.

**Agents:** `rust-design-critic.md`.

### rust-implementation

**Purpose:** Small diffs, verification loop, Rust anti-footguns.

**Rules:** `rust-core.mdc`, `rust-best-practices-skill.mdc`, `rust-anti-footguns.mdc`, `rust-design-patterns.mdc`, `rust-error-handling.mdc`.

**Commands (structured):** wf-1-implement-module (step 1).  
**Commands (standalone):** gate-impl, standalone-refactor-safe.

**Agents:** `rust-implementer.md`.

### rust-testing

**Purpose:** Regression tests first, deterministic tests, fixtures.

**Rules:** `rust-testing.mdc`.

**Commands (structured):** wf-1-add-tests-only (step 1).  
**Commands (standalone):** gate-test.

**Agents:** `rust-test-author.md`.

### rust-review

**Purpose:** PR review, risky-changes scan.

**Rules:** `rust-review.mdc`.

**Commands (standalone):** standalone-pr-review, standalone-risky-changes-scan.

**Agents:** `rust-reviewer.md`.

### rust-bugfix

**Purpose:** Bugfix: standalone fix for small bugs, or 3-step workflow (investigation → proposed solution → resolution). Separate from the main design/implement/test flow; uses its own design logs.

**Rules:** `rust-bugfix.mdc` — when to use standalone vs workflow.

**Commands (standalone):** standalone-fix-small-bug.  
**Commands (workflow):** wf-1-investigation, wf-2-proposed-solution, wf-3-resolution.

**Agents:** `rust-bugfix.md`.

### rust-refactor

**Purpose:** Three-step Rust workflow: assess fit vs alternatives (engineering + language practice), execute refactor, verify the result is an improvement.

**Rules:** `rust-refactor.mdc`.

**Commands (workflow):** wf-1-assess-fit-and-alternatives, wf-2-execute-refactor, wf-3-verify-improvement.

**Agents:** `rust-refactor-suitability-analyst.md`, `rust-refactor-engineer.md`, `rust-refactor-outcome-verifier.md`.

### python-refactor

**Purpose:** Same three-step refactor flow as Rust, for Python (engineering + idiomatic Python).

**Rules:** `python-refactor.mdc`.

**Commands (workflow):** wf-1-assess-fit-and-alternatives, wf-2-execute-refactor, wf-3-verify-improvement.

**Agents:** `python-refactor-suitability-analyst.md`, `python-refactor-engineer.md`, `python-refactor-outcome-verifier.md`.

### js-ts-refactor

**Purpose:** Same three-step refactor flow for JavaScript / TypeScript.

**Rules:** `js-ts-refactor.mdc`.

**Commands (workflow):** wf-1-assess-fit-and-alternatives, wf-2-execute-refactor, wf-3-verify-improvement.

**Agents:** `js-ts-refactor-suitability-analyst.md`, `js-ts-refactor-engineer.md`, `js-ts-refactor-outcome-verifier.md`.

### documentation

**Purpose:** Produce documentation on demand — architecture, feature, workflow, and bug summaries. All commands are standalone; no workflow or design log required.

**Commands (standalone):** standalone-architecture-doc, standalone-feature-doc, standalone-workflow-doc, standalone-specific-workflow-doc, standalone-bug-summary.

**Agents:** `documentation.md`.

### security

**Purpose:** Security review: code vulnerabilities, dependency audit, secrets, auth, crypto, misconfiguration, CI/CD. Severity levels and report format.

**Commands (standalone):** security__standalone-audit.

**Agents:** `security.md`.

### fault-first

**Purpose:** Opt-in, read-only failure-mode / fault-tree / control-interaction analysis for a user-named scope. Consumes project doctrine when present; does not modify doctrine or install hooks.

**Commands (standalone):** fault-first__analyze.

**Agents:** `fault-first-analyst.md`.

**Skills:** `fault-first`.

---

## Language packs (Python, JS/TS, Terraform)

The same workflow structure (design-review → implementation → testing, plus bugfix and review) is available for **Python**, **JS/TS**, and **Terraform**. **Rust**, **Python**, and **JS/TS** additionally ship a **\*-refactor** workflow pack (Terraform does not yet). Install with `--lang <language>`.

| Language   | Packs (use with `--lang python` / `--lang js-ts` / `--lang terraform`) |
|-----------|-----------------------------------------------------------------------|
| **Python**   | design-log, engineering-harness, python-design-review, python-implementation, python-testing, python-bugfix, python-review, python-refactor, documentation, security |
| **JS/TS**    | design-log, engineering-harness, js-ts-design-review, js-ts-implementation, js-ts-testing, js-ts-bugfix, js-ts-review, js-ts-refactor, documentation, security |
| **Terraform**| design-log, engineering-harness, terraform-design-review, terraform-implementation, terraform-testing, terraform-bugfix, terraform-review, documentation, security |

**Workflow commands** (same pattern as Rust; substitute the pack prefix):

- Design review: `/<lang>-design-review__wf-1-design-review`, `/<lang>-design-review__gate-design`, `/<lang>-design-review__standalone-decision-summary`
- Implementation: `/<lang>-implementation__wf-1-implement-module`, `/<lang>-implementation__gate-impl`, `/<lang>-implementation__standalone-refactor-safe`
- Testing: `/<lang>-testing__wf-1-add-tests-only`, `/<lang>-testing__gate-test`
- Bugfix: `/<lang>-bugfix__standalone-fix-small-bug`, `/<lang>-bugfix__wf-1-investigation`, `/<lang>-bugfix__wf-2-proposed-solution`, `/<lang>-bugfix__wf-3-resolution`
- Review: `/<lang>-review__standalone-pr-review`, `/<lang>-review__standalone-risky-changes-scan`
- Refactor (Rust / Python / JS/TS only): `/<stack>-refactor__wf-1-assess-fit-and-alternatives`, `wf-2-execute-refactor`, `wf-3-verify-improvement` where `<stack>` is `rust`, `python`, or `js-ts`

Where `<lang>` is `python`, `js-ts`, or `terraform`. The **Refactor** line uses **`/<stack>-refactor__…`** with `<stack>` in `rust`, `python`, or `js-ts` (Rust pack reference is documented in the Rust refactor section above; there is no `terraform-refactor`). Rules and agents are language-specific (e.g. Python: pytest, black/ruff; JS/TS: npm test, ESLint; Terraform: terraform fmt/validate, state/sensitive checks).

---

## Installing

**CLI (recommended):** From the hub repo, run `pip install -e .`, then from any directory:

```bash
cursor-hub install <pack> [pack ...] [target_dir]
cursor-hub install --lang rust all /path/to/project
cursor-hub install --lang python all .
```

`cursor-hub install all` without `--lang` still installs the Rust language bundle. Prefer `--lang <language> all`.

**Script:** From the cursor-hub repo root:

```bash
python tools/install.py <pack> [pack ...] <target_dir>
python tools/install.py --lang rust /path/to/project
python tools/install.py --lang python /path/to/project
python tools/install.py --lang js-ts /path/to/project
python tools/install.py --lang terraform /path/to/project
```

Example: `cursor-hub install --lang rust .` or `python tools/install.py --lang rust /path/to/your/project`

**Design logs:** Re-running install **never** deletes or merges over `NNN-*.md` files in `.cursor/design-log/`. Hub packs intentionally **do not** ship `.cursor/design-log/` (validated by `python tools/validate_packs.py`). The installer ensures the directory exists and adds `README.md` only when it is missing, unless you pass **`--refresh-design-log-readme`** (README overwrite only).
