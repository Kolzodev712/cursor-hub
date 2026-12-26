# Using the packs day to day

After you run `cursor-hub install --lang python all .` (or `python tools/install.py --lang python all .` from the hub repo), your project has `.cursor/rules/`, `.cursor/commands/`, `.cursor/agents/`, `.cursor/design-log/`, `.cursor/skills/`, `.cursor/tools/`, and a harness stop hook. **Re-running install skips existing rule/command/agent/skill files unless you pass `--overwrite`.** Numbered logs (`NNN-*.md`) are never overwritten. `--refresh-design-log-readme` updates `README.md` only. Day-to-day delivery work can start from a natural-language objective. Slash commands remain available for a **main workflow** (design, implement, test — use in any order or on their own), **structured flows** such as bugfix or **refactor** (Rust / Python / JS/TS), or **standalone** commands for a targeted task.

The same workflow structure is available for **Rust**, **Python**, **JS/TS**, and **Terraform**. Substitute the pack prefix: `rust-`, `python-`, `js-ts-`, or `terraform-` (e.g. `/python-design-review__wf-1-design-review`). See [CATALOG.md](../CATALOG.md) for the full list and language-pack table.

**Skills:** Packs list dependencies in `pack.yml` (`skills:`); the installer copies them into **`.cursor/skills/`** (e.g. **`engineering-harness`** → `engineering-harness` and `design-log-methodology`, **`rust-implementation`** → `rust-best-practices`, **`engineering-doctrine`** → `engineering-doctrine`, **`fault-first`** → `fault-first`). **`rust-best-practices-skill.mdc`** (from rust packs) points agents at **`.cursor/skills/rust-best-practices/SKILL.md`** when present. Manual copy/symlink still works — see [skills/README.md](../skills/README.md).

**Default harness:** language bundles include **`engineering-harness`**. Delivery is the default profile. See [harness.md](harness.md). **Learning** is optional: `cursor-hub install learning <target>`.

**Optional ambient / analysis packs (not in `--lang` bundles):** **`engineering-doctrine`** — project `.cursor/doctrine/`, hooks, setup wizard ([engineering-doctrine.md](engineering-doctrine.md)). **`fault-first`** — read-only `/fault-first__analyze` ([fault-first.md](fault-first.md)).

---

## The three pieces

| Piece | What it does | How you "use" it |
|-------|----------------|------------------|
| **Rules** (`.mdc`) | Set guardrails and defaults (design records, delivery profile, language style). | **Automatic.** Cursor includes them in context when always-on, or when matching files are open. |
| **Commands** (slash `/`) | Define a concrete workflow for one task (e.g. "do a design review", "create design log", "implement from log"). | **You choose.** Type `/` in chat and pick the command. Commands are namespaced: e.g. `/rust-design-review__wf-1-design-review`. |
| **Agents** (`.md` in `agents/`) | Native subagent roles with unique filenames (`rust-reviewer.md`, `independent-reviewer.md`, …). | **By name or flow.** Cursor can delegate to them as subagents. Commands also inline the matching role when you run a slash workflow. |

Rules stay in the environment. Use a natural-language objective for ordinary delivery work, or a command when you want a deliberate audit.

---

## Main workflow vs other commands

### 1. Main workflow (use in any order or on their own)

Each pack has its own step numbering. Use design review, implement, and/or add tests as needed — you are not forced to run all of them. Significant workflow steps record a design log; routine work can keep a completion record.

| Pack | Command | When to use it |
|------|---------|----------------|
| **rust-design-review** (or **python-** / **js-ts-** / **terraform-design-review**) | `/<lang>-design-review__wf-1-design-review` | Get critical questions, alternatives, recommended option, risks, verification. Record a design log for significant decisions. |
| **rust-implementation** (or python-/js-ts-/terraform-implementation) | `/<lang>-implementation__wf-1-implement-module` | Implement from the design log when one exists; stepwise; verification loop; **Implementation results** appended when a log is in use. |
| **rust-testing** (or python-/js-ts-/terraform-testing) | `/<lang>-testing__wf-1-add-tests-only` | Add tests for new behavior. Update **Verification** in the design log when a log is in use. |

**Manual design log:** To create a new log without running a workflow step, use `/design-log__create`. To record a step manually, use `/design-log__record-step`.

When a design log exists, workflow commands record into it. You can run design, implement, or test on their own — no need to run all of them.

**Separate linear workflows:** Non-trivial **bugs** → `/<lang>-bugfix__wf-1-investigation` … wf-3. **Refactor** (**rust-** / **python-** / **js-ts-**) → `/<stack>-refactor__wf-1-assess-fit-and-alternatives` … wf-3 (see [CATALOG.md](../CATALOG.md)).

### 2. Standalone commands (specific needs)

Use when you have a **particular problem**, not the full design → implement → test flow.

**Gates (strict / dev-led)** — You provide all inputs; the model refuses to propose solutions or write code until you do. Use when you want maximum control.

| You want to… | Command |
|--------------|---------|
| Force design-first (you provide full architecture) | `/rust-design-review__gate-design` |
| Force API-first implementation (you provide types/signatures/wiring) | `/rust-implementation__gate-impl` |
| Force test-plan-first (you provide full test breakdown) | `/rust-testing__gate-test` |

**Other standalone**

| You want to… | Command |
|--------------|---------|
| Summarize a decision for a log/ADR | `/rust-design-review__standalone-decision-summary` |
| Refactor safely (no behavior change) | `/rust-implementation__standalone-refactor-safe` |
| Review a PR / diff | `/rust-review__standalone-pr-review` |
| Scan for risky patterns | `/rust-review__standalone-risky-changes-scan` |
| **Documentation** | |
| Architecture doc (general) | `/documentation__standalone-architecture-doc` |
| Feature doc (in-depth) | `/documentation__standalone-feature-doc` |
| Workflow doc (general) | `/documentation__standalone-workflow-doc` |
| Specific workflow doc (in-depth) | `/documentation__standalone-specific-workflow-doc` |
| Bug summary | `/documentation__standalone-bug-summary` |

So: **main workflow** = design review, implement, and/or add tests in any order; **standalone** = gates, safe refactor-only, review, docs, etc. **Bugfix** and **\*-refactor** (Rust / Python / JS/TS) are their own numbered flows (see [CATALOG.md](../CATALOG.md)).

---

## Task → command (quick reference)

Use `<lang>-` where `<lang>` is `rust`, `python`, `js-ts`, or `terraform` (depending on which packs you installed).

| You want to… | Use this command |
|--------------|------------------|
| **Main flow** | Design: `/<lang>-design-review__wf-1-design-review` → Implement: `/<lang>-implementation__wf-1-implement-module` → Test: `/<lang>-testing__wf-1-add-tests-only`. Use in any order or on their own. Record a design log when the decision is significant. Manual log: `/design-log__create`. |
| **Bugfix (separate)** | Small bug: `/<lang>-bugfix__standalone-fix-small-bug`. Non-trivial: wf-1-investigation → wf-2-proposed-solution → wf-3-resolution (`/<lang>-bugfix__wf-1-investigation`, etc.). |
| **Refactor (Rust / Python / JS/TS installs)** | Assess → execute → verify: `/rust-refactor__wf-1-assess-fit-and-alternatives` … wf-3, or **`/python-refactor__…`**, **`/js-ts-refactor__…`** (same step names). |
| **Standalone — gate** | `/<lang>-design-review__gate-design`, `/<lang>-implementation__gate-impl`, `/<lang>-testing__gate-test` |
| **Standalone — other** | `/<lang>-design-review__standalone-decision-summary`, `/<lang>-implementation__standalone-refactor-safe`, `/<lang>-review__standalone-pr-review`, `/<lang>-review__standalone-risky-changes-scan`, `/documentation__standalone-*` (architecture, feature, workflow, specific workflow, bug summary) |

---

## Rules in the background

- **design-log** (shared): when a completion record is enough versus when a numbered design log is required.
- **harness-ambient** (engineering-harness): delivery profile; investigate, classify, verify with `cursor-hub verify`.
- **\<lang>-bugfix** (e.g. rust-bugfix, python-bugfix): When to use standalone fix vs 3-step workflow (only when that pack is installed).
- **senior-teacher**: only if the optional `learning` pack is installed. On "how would you approach…?" type questions, first reply is questions only (unless you say "just do it" / "draft now").
- **\<lang>-design-review**, **\<lang>-core** (or -implementation rules), **\<lang>-testing**, **\<lang>-review**: Language-specific standards and checklists; some always-on, some when relevant files are in context (e.g. `.rs`, `.py`, `.ts`, `.tf`).

You don't turn these on/off per task. They're part of the environment. Use the **command** for the task.

---

## Agents = "who" for that command

- **Structured:** wf-1-design-review → **design critic**; wf-1-implement-module → **\<lang>-implementer** (e.g. rust-implementer, python-implementer); wf-1-add-tests-only → **test author**. Design log recording is automatic (design-log pack). **Bugfix (separate flow):** standalone-fix-small-bug or wf-1/wf-2/wf-3 → **\<lang>-bugfix**. **Refactor** (**rust-refactor** / **python-refactor** / **js-ts-refactor** packs): wf-1 → refactor suitability analyst; wf-2 → refactor engineer; wf-3 → refactor outcome verifier.
- **Standalone gates:** gate-design, gate-impl, gate-test → same agents with strict refusal until you provide inputs.
- **Standalone other:** standalone-refactor-safe → \<lang>-implementer; standalone-pr-review, standalone-risky-changes-scan → **reviewer**; standalone-decision-summary → design critic; documentation commands → **documentation**.

Slash commands still inline the matching role. You can also invoke the uniquely named agent files directly.

---

## Simple workflow (main flow)

Replace `<lang>` with `rust`, `python`, `js-ts`, or `terraform` depending on your project.

1. **Design:** Run `/<lang>-design-review__wf-1-design-review` and describe the problem; get questions, alternatives, recommendation. Record a design log when the decision is significant.
2. **Implement:** Run `/<lang>-implementation__wf-1-implement-module` and point to the design log; it implements stepwise and runs verification. **Implementation results** are appended when a log is in use.
3. **Test:** Run `/<lang>-testing__wf-1-add-tests-only` for coverage. **Verification** is updated in the design log when a log is in use.
4. **Bugfix (separate flow):** For a small bug use `/<lang>-bugfix__standalone-fix-small-bug`. For a non-trivial bug use the 3-step workflow: `/<lang>-bugfix__wf-1-investigation` → `/<lang>-bugfix__wf-2-proposed-solution` → `/<lang>-bugfix__wf-3-resolution` (each step records in the design log).
5. **Review (optional):** Run `/<lang>-review__standalone-pr-review` or `/<lang>-review__standalone-risky-changes-scan` on the changes.

To create a design log manually (without running a workflow step): `/design-log__create`. You can run design, implement, or test on their own — no need to run all of them.
