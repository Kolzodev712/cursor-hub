# cursor-hub

A modular toolkit for Cursor-based AI engineering: reusable workflows, agent skills, project governance, verification gates, and an optional offline system-orchestration kit. You install the parts you want into a project's `.cursor/` directory from a Git checkout of this repository.

Version 0.8.2 · [MIT](LICENSE) · Author and maintainer: Nikola Kolev ([Kolzodev712](https://github.com/Kolzodev712))

## What problems does cursor-hub solve?

| Problem | What cursor-hub provides |
|---------|--------------------------|
| AI-assisted changes jump straight to code, and the reasoning is lost. | A delivery-default harness plus optional design-review, implement, test, bugfix, refactor, and review flows. Significant decisions can be recorded as numbered **design logs** in the project's `.cursor/design-log/`. |
| Rules, commands and agents are copied between repositories by hand and drift apart. | Versioned **packs** with one installer that merges them into a project, with documented overwrite behaviour. |
| Language-specific habits (Rust, Python, JS/TS, Terraform) are re-explained in every chat. | Per-language **packs** with matching structure: design-review, implementation, testing, bugfix, review, and (for Rust, Python, JS/TS) refactor. |
| Generic AI advice ignores a project's objectives, invariants and workload. | An optional **engineering-doctrine** pack: a guided repository setup, project-owned doctrine files, a layered knowledge skill, and hooks that gate certain writes. |
| Instructions in Markdown are advisory, so "the agent was told to" is not a control. | Where Cursor exposes hooks, some controls are enforced mechanically (see [Advisory instructions versus enforced controls](#advisory-instructions-versus-enforced-controls)). The documentation states the limits of each. |
| It is hard to reason about event-driven AI systems (authority, state, evidence, recovery) before building them. | An optional **system-orchestration** construction kit with design/review commands, closed contracts, and an offline simulator. |

## Who should use it?

- Engineers who use Cursor and want repeatable, reviewable AI-assisted workflows across several repositories.
- Teams that want design decisions kept in the repository, not only in chat history.
- Maintainers who want ambient project policy (doctrine) plus a small set of mechanical write gates, and who accept that those gates are engineering-process controls, not a security boundary.
- People designing AI-driven systems who want a structured design/review kit and an offline way to exercise lifecycle contracts.

It is probably not for you if you want a hosted service, a standalone PyPI package, or a live autonomous runtime. cursor-hub is a Cursor-only collection of files, a small Python installer, and a local verification/task harness.

## How is this different from a collection of prompts or Cursor rules?

- **One installer, explicit effects.** Packs have a `pack.yml`, a naming convention (`pack-name__command-name.md`), and a validator (`tools/validate_packs.py`) that checks structure, rule frontmatter, command names, and that packs never ship design-log content. The installer documents what it writes, what it skips and what it never overwrites.
- **Project-owned state is protected.** Numbered design logs (`NNN-*.md`) and bootstrapped `.cursor/doctrine/` content are never overwritten by the installer, including with `--overwrite`.
- **Some enforcement, honestly scoped.** The engineering-doctrine pack ships Cursor hooks and a setup lifecycle with fail-closed behaviour for the cases it covers. The design-log validator can check that a workflow step recorded its section. These are narrow, tested controls with documented gaps.
- **Source-audited knowledge.** The doctrine skill classifies claims (SPEC, IMPLEMENTATION, EMPIRICAL, HEURISTIC, POLICY) and registers sources in [SOURCES.md](skills/engineering-doctrine/SOURCES.md); `tools/validate_doctrine_sources.py` checks the structure.
- **Tests.** The installer, doctrine setup and gates, the fault-first pack and the orchestration tooling have a `unittest` suite that runs in CI on Python 3.10, 3.11 and 3.12.

What it is **not**: a guarantee that an agent follows instructions, a sandbox, a security product, or a live autonomous runtime.

## Install and try it

### Supported installation method: a Git checkout

The supported way to use cursor-hub is from a **Git checkout** of this repository. Packs, skills and tools live in the checkout. They are not bundled into a standalone wheel, and there is no PyPI release to install from.

`pip install -e .` from the clone provides the `cursor-hub` command. The command locates the packs in your checkout and copies files from there into a target project. Keep the clone in place and `git pull` it to update. If the CLI cannot find `packs/cursor/_shared`, it exits with an error instead of installing anything.

You can also run the installer without pip from the checkout: `python tools/install.py ...` or `python -m cursor_hub install ...`.

### Quickstart (try it in a disposable project)

```bash
# 1. Clone and create an environment
git clone https://github.com/Kolzodev712/cursor-hub.git
cd cursor-hub
python3 -m venv .venv
. .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1

# 2. Install the CLI from the clone
python -m pip install -e .
# Optional: add the orchestration validation/simulation dependency (jsonschema)
python -m pip install -e '.[orchestration]'

# 3. Create a disposable target project (must be OUTSIDE the hub checkout)
TARGET="$(mktemp -d)"

# 4. Dry run: prints what would be added; writes nothing
cursor-hub install --dry-run --lang python all "$TARGET"

# 5a. Install a language pack set...
cursor-hub install --lang python all "$TARGET"

# 5b. ...or, separately, the engineering-doctrine pack (see notes below)
cursor-hub install --dry-run engineering-doctrine "$TARGET"

# 6. Inspect what was installed
find "$TARGET/.cursor" -type f | sort

# 7. Doctrine status (only if you installed engineering-doctrine)
cursor-hub doctrine status "$TARGET"

# 8. From the hub checkout, validate the packs
python tools/validate_packs.py
```

Notes:

- Step 5b with a real (non-dry-run) install launches an **interactive** guided setup wizard. A non-interactive install (CI, pipes) **fails** with remediation if setup is still required; the hub does not guess defaults. `--dry-run` reports the setup status without launching the wizard. Resume later with `cursor-hub doctrine setup "$TARGET"`.
- To install into a real project, replace `"$TARGET"` with its path (`.` for the current directory) and review the result with `git status` first. The installer refuses to install into the hub checkout itself.
- Other useful commands: `cursor-hub install rust-design-review rust-implementation ../my-project` (named packs; the last argument is the target) and `cursor-hub install --lang js-ts all .`.
- Contributors also run `python3 tools/validate_doctrine_sources.py` and `python3 -m unittest discover -s tests -v`; see [CONTRIBUTING.md](CONTRIBUTING.md).

### What an install does

The installer writes only inside the target's `.cursor/`:

| Writes | Details |
|--------|---------|
| `.cursor/rules/`, `.cursor/commands/`, `.cursor/agents/` | Merged from the selected packs, plus the shared `_shared` foundation (design-log methodology), which is always included. |
| `.cursor/tools/` | Project-facing helpers `new_design_log.py` and `validate_workflow_design_log.py`, merged by filename; extra local files are kept; same-named files are replaced. |
| `.cursor/skills/` | Skills declared by a pack's `skills:` (for example `engineering-harness`, `design-log-methodology`, `engineering-doctrine`, `fault-first`, `system-orchestration`, `rust-best-practices`). |
| `.cursor/design-log/README.md` | Created only when absent. Numbered logs are never touched. |
| `.cursor/hooks/`, `.cursor/hooks.json` | Hook scripts copied and `hooks.json` **merged**. Each pack refreshes only its own entries. Doctrine and harness write gates compose when both packs are installed. Unrelated user hooks are preserved. The install errors out if an existing `hooks.json` is invalid JSON. |
| Doctrine pack only: `.cursor/doctrine/` | Missing doctrine files are bootstrapped once. |

### Conflicts and overwrite behaviour

- **Default:** the installer plans each destination. New hub files are written. Unmodified previously hub-owned files are kept unless `--overwrite` is set. Project-owned collisions are skipped and reported.
- **`--overwrite`:** refreshes previously hub-owned files, including locally modified hub copies. It does not replace project-owned files, numbered design logs, or bootstrapped `.cursor/doctrine/` project files.
- **Always refreshed on doctrine install:** the hub-owned doctrine hook scripts and their `hooks.json` entries.
- **`--refresh-design-log-readme`:** an explicit escape hatch that overwrites `.cursor/design-log/README.md` only.
- Use `--dry-run` first. Re-running an install is the supported way to add packs or pick up hub updates.

### Uninstall

Installs write `.cursor/cursor-hub-manifest.json`. `cursor-hub uninstall <target>` removes unmodified verified hub-owned files and hub hook entries. `cursor-hub uninstall --pack <name> <target>` removes only that pack. Locally modified files, project-owned files, and ambiguous legacy paths are preserved. Numbered design logs and project doctrine are never treated as hub-owned. `hooks.json` remains when unrelated entries exist.

Day-to-day harness use: [docs/harness.md](docs/harness.md). Upgrade notes: [docs/migration-0.8.2.md](docs/migration-0.8.2.md). Live-runtime procedure: [docs/live-cursor-acceptance.md](docs/live-cursor-acceptance.md). Diagnose with `cursor-hub doctor .`.

## Which components are optional?

The shared foundation (`_shared`, design-log methodology and tools) comes with any install. Everything else is selected by you.

| Component | What it is | Included in `--lang <language> all`? | Hooks? | Install |
|-----------|-----------|:---:|:---:|---------|
| **Language packs** | design-review, implementation, testing, bugfix, review (and refactor for Rust, Python, JS/TS) for **rust**, **python**, **js-ts**, **terraform**, plus shared `design-log`, `engineering-harness`, `documentation`, `security`. | Yes | Harness stop hook | `cursor-hub install --lang python all <target>` |
| **Learning profile** | Optional Senior Teacher questions-first rule. Not part of default delivery installs. | No (opt in) | No | `cursor-hub install learning <target>` |
| **Engineering doctrine** | Ambient policy rule, layered knowledge skill, project `.cursor/doctrine/` bootstrap, guided repository setup, write gates. See [docs/engineering-doctrine.md](docs/engineering-doctrine.md). | No (opt in) | **Yes** | `cursor-hub install engineering-doctrine <target>` |
| **Design logs** | Numbered decisions in `.cursor/design-log/`, a deterministic `new_design_log.py`, and a workflow validator. | Yes (via `design-log` and workflows) | No | Comes with the language packs; or `cursor-hub install design-log <target>` |
| **Verification gates** | Mechanical checks: `cursor-hub verify` from project config, doctrine write gates (hooks), and the design-log step validator. Standalone `gate-*` commands are advisory prompts, not enforcement. | Harness runner and validator: yes. Hook gates: no | Harness stop hook; doctrine hook gates only with doctrine | `cursor-hub verify-init`; hook gates come with `engineering-doctrine` |
| **Fault-first** | Read-only failure analysis: `/fault-first__analyze` plus a skill. No edits, no fault injection. See [docs/fault-first.md](docs/fault-first.md). | No (opt in) | No | `cursor-hub install fault-first <target>` |
| **System orchestration** | Design/review commands, skill, and an offline simulator CLI. Not a live runtime. See [docs/system-orchestration.md](docs/system-orchestration.md). | No (opt in) | No | `cursor-hub install system-orchestration <target>` |

The full per-pack list of commands, rules and agents is in [CATALOG.md](CATALOG.md).

## Advisory instructions versus enforced controls

Most of cursor-hub is **Markdown instructions** (rules, commands, agents, skills). They shape what a model is asked to do, but **Markdown alone does not guarantee that an agent complies**. Treat them as advisory.

A small number of controls are **mechanical**:

- **Doctrine hooks** (`engineering-doctrine` pack) run as Cursor project hooks. They deny substantive writes while repository setup is `INCOMPLETE`, `INVALID` or `STALE_SCHEMA`, and deny writes to classified paths until the required doctrine files were read in full in that session. An invalid `components.json` blocks all substantive writes (fail-closed).
- **Harness verification** (`cursor-hub verify`) runs project-owned commands from `.cursor/harness/verification.json` and records evidence. Missing config is `BLOCKED`. The stop hook requests continuation only for bounded incomplete work; terminal and blocked outcomes stop without a follow-up. It does not itself run the suite.
- **Harness write gate** refuses managed source edits until a durable task exists and the task authorizes writes. Explanation, review, investigation, and explicit restrictions do not grant write authority.
- **Design-log validator** (`validate_workflow_design_log.py --step <step>`) checks that a recorded workflow step exists. Workflow commands tell the agent to run it; whether they do is still up to the agent. A stamp is not proof that implementation is correct.
- **Repository validators and tests** (`validate_packs.py`, `validate_doctrine_sources.py`, `unittest`) check the hub's own content in CI.

Limits you should know:

- Hooks only cover the Cursor file-write tools they can see. Shell redirects, MCP writes and other paths bypass the gate.
- Satisfying the read gate means the file content was recorded, not that the model understood it.
- Two chats in the same Cursor process and workspace that both lack a `conversation_id` can share read state.
- This is engineering-process enforcement, **not a security boundary**.
- Fault-first and system-orchestration install no hooks; they are advisory plus (for orchestration) an offline tool.

Details: [docs/engineering-doctrine.md](docs/engineering-doctrine.md) ("Hooks — what they guarantee").

## Optional: system orchestration construction kit

The **`system-orchestration`** pack helps design and review event-driven AI systems with explicit missions, bounded authority, state transitions, evidence and recovery. It adds `/system-orchestration__design` and `/system-orchestration__review`, progressive references, project design scaffolds and two synthetic examples.

The accompanying CLI is **offline simulation only**, not a live autonomous runtime. It makes no model calls, starts no services, installs no hooks and dispatches no real actions. Simulated `VERIFIED` means the fixture's declared checks passed. It does not mean an actual system, artifact or model finding was verified. Actor identities, usage and evidence in fixtures are assertions, not authenticated facts.

```bash
# From the hub checkout: install the optional validation/simulation dependency
python -m pip install -e '.[orchestration]'

# Install the opt-in design pack into a disposable project (activates nothing)
cursor-hub install system-orchestration "$TARGET"

# Run a synthetic example in memory; no persistent journal by default
cursor-hub orchestration validate skills/system-orchestration/examples/repository-analysis.json
cursor-hub orchestration simulate skills/system-orchestration/examples/repository-analysis.json
```

Schemas can be exported with `cursor-hub orchestration schema mission`. An explicit `--journal` path enables transactional local checkpoints and read-only replay (a local, operator-owned file, not a security boundary). Exit code 0 does not by itself mean the scenario completed; check the reported `complete` and `expectations_met`. See [docs/system-orchestration.md](docs/system-orchestration.md) for lifecycle semantics, limitations and the separately approved path to live adapters. The pack is not part of `all` or any language bundle.

## Companion project: company-ai-poc

[company-ai-poc](https://github.com/Kolzodev712/company-ai-poc) is a separate Rust proof of concept that treats cursor-hub as a **conceptual and methodological reference**: governance, evidence separation, and execution boundaries for one read-only investigation workflow. It has **no runtime dependency** on cursor-hub (it does not import or start it) and cursor-hub does not depend on it. It is where one live, narrowly scoped adapter implementation of the ideas in the orchestration kit is explored; the hub's simulator stays offline. Its documented limitations and follow-up ideas for the hub are tracked as design-only proposals in [ROADMAP.md](ROADMAP.md).

## Design logs

Create the next numbered log without guessing the number:

- **From your project root** (after installing packs): `python .cursor/tools/new_design_log.py --slug short-name` (add `--kind bugfix --slug bugfix-short-name` for bugfix logs).
- **From the hub checkout:** `python tools/new_design_log.py --slug short-name --dir /path/to/project/.cursor/design-log`

After a workflow command, run `python .cursor/tools/validate_workflow_design_log.py --step <step>`. Slim logs must include an exact line `[cursor-hub workflow] step=<same-as---step>`; older logs using legacy headings still pass. Steps: `design-review`, `implement`, `add-tests`, `investigation`, `proposed-solution`, `resolution`, `refactor-assessment`, `refactor-implement`, `refactor-outcome-review`. Standalone commands do not run this validator.

`tools/export_design_logs_mongo.py` is an optional **stub** that prints design-log metadata as JSON lines; it does not push anywhere yet.

## Languages

Language profiles for `--lang` are **rust**, **python**, **js-ts** and **terraform**. Each installs `design-log`, `engineering-harness`, `documentation`, `security` and that language's packs. Rust, Python and JS/TS include a refactor pack; Terraform does not yet. `rust-implementation` also installs the `rust-best-practices` skill. `engineering-harness` installs the delivery-profile rule, independent reviewer, stop hook, and skills. Use `cursor-hub install --lang <language> all <target_dir>`. On Windows PowerShell the same commands work with `..\my-project` style paths.

## Pack overview

| Pack | Use when you want... |
|------|----------------------|
| **design-log** | Design log creation, manual recording, `/design-log__create` and `/design-log__record-step`. |
| **engineering-harness** | Delivery-profile ambient rule, task/verification CLI integration, independent reviewer, stop hook. |
| **learning** | Optional Senior Teacher questions-first rule (opt in). |
| **`<lang>`-design-review** | A design-review bar, alternatives, ADR creation, decision summaries. |
| **`<lang>`-implementation** | Small diffs, no scope creep, a language-appropriate verification loop. |
| **`<lang>`-testing** | Add-tests-only, deterministic tests, fixtures. |
| **`<lang>`-bugfix** | Small standalone fixes or a 3-step workflow (investigation, proposed solution, resolution). |
| **`<lang>`-review** | PR review checklist and risky-changes scan. |
| **`<lang>`-refactor** | Assess fit, execute, verify improvement (Rust, Python, JS/TS). |
| **documentation** | Architecture, feature, workflow and bug-summary docs. |
| **security** | Security audit agent and `/security__standalone-audit`. |
| **engineering-doctrine** | Ambient policy, project doctrine, hooks (opt in). |
| **fault-first** | Read-only failure analysis (opt in). |
| **system-orchestration** | Orchestration design/review kit and offline simulator (opt in). |

Commands are namespaced by pack (for example `/python-design-review__wf-1-design-review`). Workflow, bugfix, refactor and standalone flows can be used in any order or on their own; see [CATALOG.md](CATALOG.md).

## Contributing

Contributions are welcome. Start with [CONTRIBUTING.md](CONTRIBUTING.md) (setup, architecture overview, required verification, high-scrutiny areas) and [AGENTS.md](AGENTS.md) (contract for contributors and agents working on the hub, including present-before-writing). See [ROADMAP.md](ROADMAP.md) for where help is wanted, [SECURITY.md](SECURITY.md) for vulnerability reporting, and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

Before opening a PR, from the hub checkout:

```bash
python tools/validate_packs.py
python3 tools/validate_doctrine_sources.py
python3 -m unittest discover -s tests -v
```

## Further reading

- [CATALOG.md](CATALOG.md): every pack, command, rule and agent
- [AGENTS.md](AGENTS.md): contributor/agent contract
- [docs/harness.md](docs/harness.md), [docs/harness-limitations.md](docs/harness-limitations.md), [docs/migration-0.8.md](docs/migration-0.8.md)
- [docs/using-packs.md](docs/using-packs.md), [docs/pack-versioning.md](docs/pack-versioning.md), [docs/authoring-guidelines.md](docs/authoring-guidelines.md), [docs/cursor-primitives.md](docs/cursor-primitives.md)
- [docs/engineering-doctrine.md](docs/engineering-doctrine.md), [docs/doctrine-source-audit.md](docs/doctrine-source-audit.md), [docs/experiment-engineering-doctrine.md](docs/experiment-engineering-doctrine.md)
- [docs/fault-first.md](docs/fault-first.md)
- [docs/system-orchestration.md](docs/system-orchestration.md), [docs/system-orchestration-release.md](docs/system-orchestration-release.md)
- [skills/README.md](skills/README.md): Cursor skills maintained in this repository
- [CHANGELOG.md](CHANGELOG.md)

## License

[MIT](LICENSE). Author and maintainer: Nikola Kolev ([Kolzodev712](https://github.com/Kolzodev712)).
