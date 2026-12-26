# Example: one feature from design to review

Scenario: add a "config from env" feature to a Rust binary. Use the **main workflow** (design, implement, test — in any order or on their own), or pick **standalone** commands when you have a specific need.

---

## Main workflow (use in any order or on their own)

**Design review** (rust-design-review)

- Run **`/rust-design-review__wf-1-design-review`** — *"How would we add config loaded from env vars (PREFIX_*) for the binary?"*  
  Agent: questions, alternatives, recommended option, risks, verification. Answer and refine until you have an approved design. Record a design log for this significant decision (Design discussion section).
- In the default delivery profile, describe the objective in natural language; slash commands remain available for a deliberate design review. Learning-mode Senior Teacher applies only if the optional `learning` pack is installed.

**Implement** (rust-implementation)

- Run **`/rust-implementation__wf-1-implement-module`** — *Implement .cursor/design-log/001-config-from-env.md. Go phase by phase (types, then load, then wire into main).*  
  Agent follows the log and runs the project's verification after each phase (prefer `cursor-hub verify` when configured). Implementation Results are appended when a design log exists.

**Add tests** (rust-testing)

- **`/rust-testing__wf-1-add-tests-only`** — *Add tests for Config: valid env, missing required var, invalid value.*  
  Only tests/fixtures; justifies coverage. Test session is recorded in the design log when a log is in use.

**Bugfix (separate workflow):** For a small bug use **`/rust-bugfix__standalone-fix-small-bug`**. For a non-trivial bug use the 3-step flow: **`/rust-bugfix__wf-1-investigation`** → **`/rust-bugfix__wf-2-proposed-solution`** → **`/rust-bugfix__wf-3-resolution`** (e.g. *Config panics when PREFIX_PORT is not a number* — each step records in its own design log).

**Refactor workflow (Rust / Python / JS/TS):** When an abstraction or dependency needs a **honest usefulness review** plus **proof** the change helped—not just “tests pass”—run wf-1 → wf-2 → wf-3 for your stack **`/rust-refactor__…`**, **`/python-refactor__…`**, or **`/js-ts-refactor__…`** (`wf-1-assess-fit-and-alternatives`, `wf-2-execute-refactor`, `wf-3-verify-improvement`). For **behavior-preserving cleanup only**, use **`/rust-implementation__standalone-refactor-safe`**, **`/python-implementation__standalone-refactor-safe`**, or **`/js-ts-implementation__standalone-refactor-safe`** (lighter).

**Manual design log:** To create a new log without running a workflow step (e.g. start a log before design), use **`/design-log__create`** — *slug: config-from-env*.

**Optional — Review**

- **`/rust-review__standalone-pr-review`** — *Review the config-from-env changes in src/main.rs and src/config.rs.*  
- **`/rust-review__standalone-risky-changes-scan`** — same files; flags unwrap, panics, new deps, API breaks.

---

## Standalone commands (when you need them)

Use these **instead of** or **in addition to** the main workflow when they fit.

**Gates (strict / dev-led)** — You provide all inputs; the model refuses to propose or write until you do.

| Command | Use when |
|---------|----------|
| `/rust-design-review__gate-design` | You want to drive the full architecture yourself; get BLOCKED + MISSING + questions until complete, then PROPOSED PLAN only. |
| `/rust-implementation__gate-impl` | You want to define types, signatures, and wiring yourself; then get only function bodies. |
| `/rust-testing__gate-test` | You want to define the full test breakdown yourself; then get tests exactly as specified. |

**Other standalone**

| Command | Use when |
|---------|----------|
| `/rust-design-review__standalone-decision-summary` | You want a short block summarizing the decision and rejected alternatives (e.g. to paste into a log). |
| `/rust-implementation__standalone-refactor-safe` | Refactor Rust without behavior change (lighter than `*-refactor` wf‑1–3). |
| `/python-implementation__standalone-refactor-safe` | Same intent for Python. |
| `/js-ts-implementation__standalone-refactor-safe` | Same intent for JS/TS. |
| `/rust-review__standalone-pr-review`, `/rust-review__standalone-risky-changes-scan` | Review a PR or scan for risky patterns. |
| `/documentation__standalone-architecture-doc`, `standalone-feature-doc`, `standalone-workflow-doc`, `standalone-specific-workflow-doc`, `standalone-bug-summary` | Create architecture, feature, workflow, or bug-summary docs. |

---

## Summary table

| Step / need | Command | What you say (example) |
|-------------|---------|------------------------|
| **Main workflow** | | |
| Design review | `/rust-design-review__wf-1-design-review` | describe the approach to review (record a design log for significant decisions) |
| Implement | `/rust-implementation__wf-1-implement-module` | .cursor/design-log/NNN-name.md, phases |
| Add tests | `/rust-testing__wf-1-add-tests-only` | what to cover |
| **Bugfix (separate)** | | |
| Small bug | `/rust-bugfix__standalone-fix-small-bug` | describe the bug |
| Non-trivial bug | wf-1: `/rust-bugfix__wf-1-investigation` → wf-2: `/rust-bugfix__wf-2-proposed-solution` → wf-3: `/rust-bugfix__wf-3-resolution` | investigation → solution → resolution |
| **Refactor wf (Rust / Python / JS/TS)** | | |
| Assess / alternatives | `/rust-refactor__wf-1-assess-fit-and-alternatives` (or **`/python-…`**, **`/js-ts-…`**) | subsystem or deps under review |
| Execute | `…/__wf-2-execute-refactor` | align with Refactor assessment |
| Verify improvement | `…/__wf-3-verify-improvement` | criteria vs outcome |
| **Design log (manual)** | | |
| Create log | `/design-log__create` | slug + topic (when you want a log without running a workflow step) |
| Record step | `/design-log__record-step` | step type + context |
| **Standalone — gates** | | |
| Design gate | `/rust-design-review__gate-design` | provide full architecture; get PROPOSED PLAN at the end |
| Impl gate | `/rust-implementation__gate-impl` | provide types, signatures, wiring; get implementation only |
| Test gate | `/rust-testing__gate-test` | provide full test breakdown; get tests as specified |
| **Standalone — other** | | |
| Decision summary | `/rust-design-review__standalone-decision-summary` | summarize decision for log/ADR |
| Refactor safe (Rust) | `/rust-implementation__standalone-refactor-safe` | refactor scope |
| Refactor safe (Python/JS/TS) | `/python-implementation__standalone-refactor-safe`, `/js-ts-implementation__standalone-refactor-safe` | refactor scope |
| Review / scan | `/rust-review__standalone-pr-review`, `standalone-risky-changes-scan` | files or diff |
| **Documentation** | | |
| Architecture doc | `/documentation__standalone-architecture-doc` | scope (repo/service) |
| Feature doc | `/documentation__standalone-feature-doc` | feature or area |
| Workflow doc | `/documentation__standalone-workflow-doc` | what workflow |
| Specific workflow doc | `/documentation__standalone-specific-workflow-doc` | which workflow in detail |
| Bug summary | `/documentation__standalone-bug-summary` | bug or fix to summarize |
