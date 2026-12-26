# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.8.2] - 2026-12-26

### Fixed

- Installing or reinstalling engineering-doctrine or engineering-harness no longer removes the other pack's hooks. When both write gates are present, `hub_write_gate.py` composes them.
- Automatic prompt classification no longer grants source writes for explanation, review, investigation, recommendation, or explicit restriction requests.
- Later prompts can narrow an existing task's write authority. Prompt records are isolated by conversation and worktree.
- Follow-up investigation such as `Now investigate ...` no longer keeps write authority merely because it starts with `now`.
- Hook ownership matches `.cursor/hooks/<script>` paths rather than filename suffixes.
- `uninstall --pack` removes that pack's unmodified owned files, keeps the installation manifest and shared files, and leaves the harness `.gitignore` block unless engineering-harness is the pack being removed.
- Investigation evidence must point at a harness or design-log artifact. Judgment evidence must carry the current source fingerprint. Recorded checks must belong to the evaluating task.
- Follow-ups such as `continue investigating` no longer keep write authority. Managed writes cannot escape the project or edit harness control files.
- Verification records now advance task lifecycle state. Verification working directories are checked after symlink resolution.
- Untagged 0.8.1 owned files recover pack attribution from the hub checkout during uninstall.
- Reinstall preserves the original installed fingerprint of a locally modified hub-owned file, so uninstall keeps that file.
- Requested pack versions are distinguished from installed versions. Partial installs are recorded as `partial`.
- Installation rejects destinations that escape the project through a symlinked parent, destination symlink, or path traversal.
- Acceptance evidence is validated against recorded checks, artifacts, findings, or judgments. Optional-review material findings still block readiness.
- Writer reservation is atomic. READY and ACCEPTED transitions re-check current evidence.
- Terminal, blocked, judgment, and budget-exhausted stop-hook outcomes no longer return `followup_message`.

### Added

- `cursor-hub task define` for acceptance criteria, scope, components, and authorized requirement changes.
- `docs/migration-0.8.2.md` and `docs/live-cursor-acceptance.md`.
- Regression coverage in `tests/test_harness_082.py`.

### Removed

- Unused installer copy helpers superseded by installation planning.

## [0.8.1] - 2026-12-26

### Fixed

- Installation ownership is planned from hub sources and prior verified ownership. Destination-directory scans no longer mark project files as hub-owned.
- Uninstall preserves project-owned files, locally modified hub files, ambiguous legacy paths, and unrelated `hooks.json` entries. Manifest paths are checked for traversal and symlink escape.
- Source fingerprints ignore harness operational state and cover additional project inputs such as SQL, Dockerfiles, and fixtures.
- READY and ACCEPTED require current evidence. Generic transitions cannot create those states.
- Specialized completion checks run through the same required-check selection used by evaluation. `verify --task --check` forwards the requested identifiers.
- Verification that mutates relevant inputs is recorded as `MUTATED`. `ModuleNotFoundError` is not automatically classified as an environment blocker.
- Task updates use locked compare-and-swap writes. Conversation and worktree bindings replace the single active-task pointer.
- Repair, verification, review, and continuation budgets are accounted separately and persist across sessions.

### Added

- `cursor-hub doctor .`
- Task operations: `list`, `resume`, `cancel`, `accept`, `mark-ready`, `evidence`, `findings`, `record-review`, `report`.
- Conservative 0.8.0 manifest migration and [docs/migration-0.8.1.md](docs/migration-0.8.1.md).

## [0.8.0] - 2026-12-26

### Added

- **Engineering harness (delivery profile)** — Ambient delivery rule, `engineering-harness` and `design-log-methodology` skills, durable task state, project-owned verification config, deterministic check runner, source-state fingerprinting, stale-evidence detection, and a bounded stop-hook continuation path. Included in `--lang` bundles.
- **Learning profile pack** — Optional Senior Teacher pack. Default installs no longer apply questions-only first responses.
- **Installation manifest and uninstall** — `.cursor/cursor-hub-manifest.json` records hub version, packs, owned files, and fingerprints. `cursor-hub uninstall` removes unmodified owned files.
- **CLI** — `cursor-hub verify`, `verify-init`, `fingerprint`, `task`, `profile`, and `stop-hook`.

### Fixed

- Doctrine hooks now credit JSON-encoded Read envelopes, deny malformed `gate-write` input, resolve nested working directories to the workspace root, and serialize state updates with locking and atomic writes.
- Default Rust verification instructions no longer prescribe `cargo clippy --fix` or silent `--all-features`.
- JS/TS and Terraform packs no longer carry Python toolchain or type-gate copy-paste.
- Catalog, README, and usage docs now match 0.8 install, agent filenames, uninstall, and harness behaviour.

### Changed

- Always-applied `_shared` design-log text is shorter; present-before-writing is hub-authoring guidance rather than a target-project ambient rule.
- Language agent filenames are unique across packs (`rust-reviewer.md`, `python-reviewer.md`, …).
- Target `.cursor/tools/` receives only project-facing design-log helpers.
- Empty language-root placeholder packs (`python`, `js-ts`, `terraform`) were removed. Real language packs remain under those directories.

## [0.7.0] - 2026-11-28

### Added

- **`fault-first` pack (opt-in, v0.1.0)** — Read-only failure analysis: `/fault-first__analyze` command, `fault-first-analyst` agent, and the `fault-first` skill (method, report, sources references). Installs no hooks, is not part of `--lang` bundles, and does not authorize edits, test generation or fault injection. Documented in [docs/fault-first.md](docs/fault-first.md). Tests: `tests/test_fault_first_pack.py`.
- **`system-orchestration` pack (opt-in, v0.1.0)** — Construction kit for designing and reviewing event-driven AI systems: `/system-orchestration__design` and `/system-orchestration__review`, a scoped non-always-on rule, a read-only reviewer agent, and the `system-orchestration` skill (references, charter/adapter templates, two synthetic examples: repository analysis and maintenance diagnostics). Not part of `all` or any language bundle; installs no hooks.
- **Offline orchestration supervisor and CLI** — `cursor-hub orchestration schema|validate|simulate|replay` (also `python -m cursor_hub.orchestration`): closed JSON contracts generated from one executable definition, validation, a deterministic event reducer with bounded fixture execution, and optional transactional SQLite checkpoints with read-only replay via an explicit `--journal`. Simulation only: no model calls, services, hooks or real actions; fixture `VERIFIED` means declared fixture checks passed, and identities, usage and evidence are fixture assertions, not authenticated facts. Optional dependency: `pip install -e '.[orchestration]'` (`jsonschema>=4.18,<5`). Documented in [docs/system-orchestration.md](docs/system-orchestration.md) and [docs/system-orchestration-release.md](docs/system-orchestration-release.md). Tests: `tests/test_orchestration.py`.
- **Isolation and boundary tests** — `tests/test_orchestration_boundaries.py` checks that optional orchestration tooling stays isolated from the default install and that concurrent simulation checkpoints behave correctly. CI installs the optional extra, runs `validate_doctrine_sources.py`, runs the full `unittest` suite, and checks patch whitespace.
- **Public-release community files** — Rewritten README (problem-first, Git-checkout installation, advisory versus enforced controls), expanded CONTRIBUTING, SECURITY, CODE_OF_CONDUCT, ROADMAP, pull request template and issue forms.

### Changed

- **Installer optional-pack discovery** — A single-argument `cursor-hub install <name>` now recognizes optional packs (including `fault-first` and `system-orchestration`) through the installer's pack index. The legacy interpretation of language shortcuts and target arguments is retained.
- **Engineering-doctrine gate and setup corrections** — Classified writes now require a verified full read or hook-supplied content; setup schema v2 adds approval staging, Markdown preservation on re-render, and deterministic unknown-fact review (`cursor-hub doctrine setup --review-unknowns`); hub hook merging into `hooks.json` was made safer. Tests: `tests/test_doctrine_corrective.py`, `tests/test_doctrine_gate_mandatory.py`, `tests/test_doctrine_markdown_merge.py`, `tests/test_doctrine_unknowns.py`, `tests/test_doctrine_component_e2e.py`.
- **Docs** — README, CATALOG, using-packs and pack-versioning updated for the optional packs; added [docs/cursor-hub-corrective-review.md](docs/cursor-hub-corrective-review.md).
- **Packaging metadata** — Package version `0.7.0`; description, author and keywords updated. Packs, skills and tools are used from a Git checkout (`pip install -e .` from a clone provides the CLI); there is no standalone wheel containing them. Compiled Python bytecode is no longer tracked, and `.gitignore` was strengthened.

### Known limitations

- There is no uninstall or rollback command for installed packs.
- Orchestration is offline simulation only; no live runtime, authenticated approval, or real artifact verification is provided. See [docs/system-orchestration-release.md](docs/system-orchestration-release.md).
- Doctrine hooks cover only supported Cursor file-write tools and are not a security boundary.

## [0.6.0] - 2026-10-05

### Added

- **Mandatory engineering-doctrine repository setup** — Installing `engineering-doctrine` runs or resumes a guided, offline wizard (repository responsibility, objectives, invariants, workload, components). Project-owned `.cursor/doctrine/setup.json` tracks setup lifecycle only. CLI: `cursor-hub doctrine setup|status|validate` (plus `--review`, `--review-unknowns`). Non-interactive installs fail with remediation when setup is required; `--dry-run` reports setup status without launching the wizard. Hooks block substantive writes when setup is `INCOMPLETE`, `INVALID`, or `STALE_SCHEMA` (unknown facts do not block). Deterministic component → decision-domain routing in `cursor_hub/doctrine/routing.py`. Tests: `tests/test_doctrine_setup.py`.

### Added (continued from prior unreleased work)

- **Engineering-doctrine knowledge layers** — `decision/`, `techniques/`, `platforms/`; SIMD split (cpu-execution + techniques/simd); knowledge-gap policy; removed flat `reference/` tree.
- **Engineering-doctrine source audit** — Epistemic classes (SPEC/IMPLEMENTATION/EMPIRICAL/HEURISTIC/POLICY), [skills/engineering-doctrine/SOURCES.md](skills/engineering-doctrine/SOURCES.md), rewritten references, [docs/doctrine-source-audit.md](docs/doctrine-source-audit.md), `tools/validate_doctrine_sources.py`.
- **Doctrine gate hardening** — invalid `components.json` fail-closed for substantive writes; read state stores **SHA-256** fingerprints (stale context requires reread); session keys use **conversation_id** or **ephemeral pid+root** (no shared `default` bucket).
- **Ambient engineering architecture** — **`engineering-doctrine`** pack (policy rule, `.cursor/doctrine/` bootstrap, hooks, skill install); **`skills/engineering-doctrine/`** decision router with reference topics; installer support for **`skills:`** in `pack.yml`, **`hooks_merge`**, idempotent **`hooks.json`** merge, and doctrine protection on reinstall. Docs: [docs/engineering-doctrine.md](docs/engineering-doctrine.md). Tests: `tests/test_installer_doctrine.py`.
- **`skills/rust-best-practices` Cursor skill** — `SKILL.md` plus reference maps for [Rust API Guidelines](https://rust-lang.github.io/api-guidelines/checklist.html) and distilled [Project Rules Rust](https://www.projectrules.ai/rules/rust) themes; documented in [skills/README.md](skills/README.md); not merged by pack install (manual copy/symlink to `.cursor/skills/`).
- **`*-refactor` packs (`rust-refactor`, `python-refactor`, `js-ts-refactor`)** — Parallel 3-step workflow: wf-1 assess fit vs alternatives, wf-2 execute refactor with language-appropriate verification, wf-3 verify improvement vs acceptance criteria. Design log sections **Refactor assessment**, **Refactor implementation**, **Refactor outcome review**; validator steps `refactor-assessment`, `refactor-implement`, `refactor-outcome-review` (shared script). Included in **`--lang rust`**, **`--lang python`**, and **`--lang js-ts`** installs.

### Changed

- **rust-implementation** — Declares **`skills: [rust-best-practices]`** for automatic skill install; **`rust-best-practices-skill.mdc`** (`**/*.rs`, `**/Cargo.toml`, `**/build.rs`): agents must read **`.cursor/skills/rust-best-practices/SKILL.md`** when present before substantive Rust / API work; points at local **`reference-*.md`**. Pack version **0.3.1**.
- **Installer → design-log safety** — Merges only `.cursor/rules`, `.cursor/commands`, `.cursor/agents` from packs, plus hub `tools/` (`CURSOR_SUBDIRS_MERGED_FROM_PACKS`). Targets’ **numbered design logs (`NNN-*.md`) are never modified**. New **`--refresh-design-log-readme`** overwrites **`README.md` only** when you want the hub blurb synced. **`validate_packs`** fails if any pack ships `.cursor/design-log/` content (audit guarantee).
- **Installer** — `expand_pack_names`: language shorthand (`rust` / `python` / `js-ts` / `terraform`) installs that language bundle; `--lang …` combined with positional `all` no longer duplicates packs; repeating the same language in `--lang` and as a positional is deduped. `cursor-hub install <lang>` is consistent across languages (not only Rust).
- **Tools merge** — `copy_tools` merges files into `.cursor/tools/` instead of deleting the folder (local scripts alongside hub tools are preserved).
- **Workflow design-log validator** — Requires `[cursor-hub workflow] step=<step>` for slim logs (legacy section-only logs still validate). Documentation and workflow commands describe the stamp; CLI hints when hub pack source cannot be found (PyPI wheels without packs).

---

## [0.4.0] - 2026-03-15

### Added

- **cursor-hub CLI** — Install packs via `cursor-hub install` (after `pip install -e .` from the hub repo). Same behavior as `python tools/install.py`; install logic lives in `cursor_hub/installer.py`. Use `cursor-hub install --lang rust all .` or `python -m cursor_hub install all .`.

### Changed

- **Installer refactor** — `tools/install.py` now delegates to `cursor_hub/installer.py`. Language pack sets and install logic are in the package; the script remains supported for run-from-repo usage.
- **Docs** — README, CATALOG, AGENTS, using-packs, pack-versioning, and CONTRIBUTING updated to recommend the CLI and mention both entry points.

---

## [0.3.0] - 2026-03-13

### Added

- **Present-before-writing rule** — `_shared` now includes `present-before-writing.mdc`, a global rule for hub/meta artifacts (new rules, commands, design-log sections): present the full draft in chat and wait for explicit approval before writing files.
- **AGENTS.md** — Root-level AI contract describing the hub’s purpose, where packs/commands/rules live, the present-before-writing expectation, validation, and how agents should treat the hub itself.
- **Security pack** — New `security` pack with a security reviewer agent and `/security__standalone-audit` command for one-pass security reviews (vulnerabilities, deps, secrets, auth, crypto, misconfiguration, CI/CD) and severity-graded reports.
- **Rust idiom rules** — Additional Rust rules in the implementation pack: `rust-design-patterns.mdc` (iterators, newtype, extension traits, `non_exhaustive`, `Result<Option<T>,E>`) and `rust-error-handling.mdc` (error types, propagation, unwrap/expect guidance, boundaries).
- **Language placeholders** — Empty packs for `python`, `js-ts`, and `terraform` to prepare for future language-specific rules/commands.
- **Language manifests** — `packs/cursor/languages/<lang>/manifest.yml` (rust, python, js-ts, terraform) define, per language, which shared packs (e.g. `design-log`, `documentation`, `security`) and language-specific packs are installed.

### Changed

- **Rust pack layout** — All Rust packs are now under `packs/cursor/rust/` (design-review, implementation, testing, bugfix, review) instead of top-level `rust-*` folders. Shared packs remain at top level.
- **Installer (`tools/install.py`)** — Pack discovery now walks `packs/cursor/**` and resolves pack names via `name:` in `pack.yml`; `--lang <lang>` expands to packs listed in `packs/cursor/languages/<lang>/manifest.yml` (in addition to any explicitly named packs). The `all`/`rust` aliases still expand to the Rust pack set.
- **Pack validator (`tools/validate_packs.py`)** — Validation now recurses under `packs/cursor/**` and uses `name:` from `pack.yml` as the pack name for command/agent checks, so nested packs validate correctly.
- **Rust testing rule** — `rust-testing.mdc` extended with guidance on running tests under Miri for unsafe/subtle code and using coverage tools (e.g. `cargo tarpaulin`, `cargo llvm-cov`) to find gaps rather than chase coverage percentages.
- **Docs: cursor-primitives** — Added a compact comparison table for Rules, Commands, Agents, and (optionally) Skills, with columns for location, format, activation, purpose, and scope.
- **Docs: authoring-guidelines** — Added rule templates (always-on and file-scoped/globs) plus concrete examples (testing rule, API rule) and clarified naming `{language}-{concern}.mdc`.
- **Docs: command-authoring-examples** — New reference with a short command template (objective, steps, constraints, output) and three full examples (code review, run tests and fix, PR description) for pack authors.
- **Docs: README, CATALOG, AGENTS** — Updated to describe the new language-aware structure: shared packs plus language-specific packs under `packs/cursor/<lang>/…`, language manifests in `packs/cursor/languages/<lang>/manifest.yml`, and the `--lang` installer flag.

---

## [0.2.0] - 2025-03-10

### Added

- **design-log pack** — Dedicated pack for design log creation and step recording. Workflow commands (design review, implement, add tests, bugfix steps) now create or append the design log automatically at the end of each run; no separate "create design log" step. Commands: `design-log__create`, `design-log__record-step`. Rule: `design-log-record.mdc` (reference only).
- **rust-bugfix pack** — Separate pack for bugfix: standalone command `standalone-fix-small-bug` and 3-step workflow (wf-1-investigation → wf-2-proposed-solution → wf-3-resolution), each with design log recording. Not connected to the main design/implement/test flow.
- **Workflow design-log validator** — `tools/validate_workflow_design_log.py --step <step>` verifies that the expected section is present in the design log after a workflow command. Workflow commands include a "Verify" step that runs the validator; standalone commands do not. Steps: design-review, implement, add-tests, investigation, proposed-solution, resolution.
- **documentation pack** — Standalone commands only: `standalone-architecture-doc`, `standalone-feature-doc`, `standalone-workflow-doc`, `standalone-specific-workflow-doc`, `standalone-bug-summary` for generating architecture, feature, workflow, and bug-summary docs.
- **Design review: check existing logs** — New step 1 in wf-1-design-review: check `.cursor/design-log/` for related or overlapping logs and reference/extend them when relevant.
- **Optional cargo audit / cargo check** — Implement (wf-1-implement-module) and bugfix resolution (wf-3-resolution) verification steps now mention optional `cargo audit` and `cargo check --all-targets --all-features` if the project uses them.

### Changed

- **Pack-local workflow numbering** — Workflow step numbers are per pack only (no cross-pack "Step 1, 3, 4"). rust-design-review has wf-1-design-review; rust-implementation has wf-1-implement-module; rust-testing has wf-1-add-tests-only. You can run design, implement, or add tests in any order or on their own.
- **Design log creation** — Removed manual "Step 2: create design log" from the main flow. Recording is mandatory at the end of each workflow command (design discussion, Implementation Results, Test session, or bugfix Investigation/Proposed solution/Resolution).
- **design-log-record.mdc** — Clarified as reference-only (not auto-applied); workflow commands inline the recording and verification steps.
- **Bugfix** — Moved from rust-testing (wf-4-bugfix-tdr) into the new rust-bugfix pack (standalone + 3-step workflow). rust-testing now has only wf-1-add-tests-only.
- **CATALOG, README, docs/using-packs, examples/feature-workflow** — Updated for design-log pack, rust-bugfix pack, pack-local numbering, validator, and documentation pack.

### Removed

- **rust-design-review__wf-2-design-log-create** — Replaced by design-log pack's `design-log__create` and automatic recording in workflow commands.
- **rust-testing__wf-4-bugfix-tdr** — Replaced by rust-bugfix pack (standalone-fix-small-bug and wf-1/wf-2/wf-3 workflow).

---

## [0.1.1] - 2025-03-02

### Added

- **CONTRIBUTING.md** — How to contribute, run validation, add packs/commands, and open PRs.
- **CI** — GitHub Actions workflow runs `python tools/validate_packs.py` on push/PR to `main`.
- **Install tools** — Installer copies scripts into the target project under `.cursor/tools/` so `new_design_log.py` can be run from the project root.
- **Installer prints pack versions** — When `pack.yml` includes `version`, the installer reports installed pack versions (e.g. `_shared=0.1.0 rust-design-review=0.1.0`).
- **Command naming convention** — Commands must be named `{pack-name}__{command-name}.md`; validator enforces this to avoid cross-pack collisions. Command names are explicit about intent (e.g. `/rust-design-review__wf-1-design-review`, `/rust-review__standalone-pr-review`, `/rust-design-review__gate-design`).
- **Cross-platform install docs** — README uses cursor-hub naming, Unix/macOS examples first, then Windows (PowerShell) examples; tools are installed into `.cursor/tools/`.

### Changed

- **Repo naming** — README and tooling refer to "cursor-hub" (replacing "AI_Rules_Kolzo") for consistency.
- **docs/pack-versioning.md** — Documents command naming convention, installer version output, and CI.
- **docs/authoring-guidelines.md** — Commands must use `pack-name__command-name` convention.
- **CATALOG.md, examples/feature-workflow.md, docs/using-packs.md, docs/cursor-primitives.md** — Command references updated to match the explicit workflow/standalone naming scheme.
- **design-log.mdc, rust-implementer.md, reviewer.md** — Internal command references updated to namespaced commands.

### Fixed

- Installer error message when target is inside hub is now cross-platform (no Windows-specific path hint).

---

## [0.1.0] - 2025-03-02

### Added

- Initial public release of the Cursor AI hub (modular rules, commands, and agents).
- **Packs** (under `packs/cursor/`): _shared, rust-design-review, rust-implementation, rust-testing, rust-review.
- **Tools**: install.py, validate_packs.py, new_design_log.py, export_design_logs_mongo.py (stub).
- **Documentation**: CATALOG.md, using-packs, cursor-primitives, authoring-guidelines, pack-versioning, feature-workflow example.
- LICENSE (MIT), CHANGELOG.md.

[Unreleased]: https://github.com/Kolzodev712/cursor-hub/compare/v0.8.2...HEAD
[0.8.2]: https://github.com/Kolzodev712/cursor-hub/compare/v0.8.1...v0.8.2
[0.8.1]: https://github.com/Kolzodev712/cursor-hub/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Kolzodev712/cursor-hub/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Kolzodev712/cursor-hub/compare/v0.6.0...v0.7.0
[0.6.0]: https://github.com/Kolzodev712/cursor-hub/compare/v0.4.0...v0.6.0
[0.4.0]: https://github.com/Kolzodev712/cursor-hub/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Kolzodev712/cursor-hub/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Kolzodev712/cursor-hub/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/Kolzodev712/cursor-hub/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/Kolzodev712/cursor-hub/releases/tag/v0.1.0
