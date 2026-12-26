# Contributing to cursor-hub

Thank you for your interest in cursor-hub. This document explains how to set up, how the repository is organized, how to propose changes, and what is expected in a pull request. Please also read [AGENTS.md](AGENTS.md) (the contract for contributors and agents working on the hub) and [docs/authoring-guidelines.md](docs/authoring-guidelines.md).

## Ground rules

- Prefer small, focused pull requests. One logical change per PR (for example one new rule, or one pack update).
- Do not commit secrets, credentials, personal `.env` files, or private project content.
- Do not claim more than the code does. In particular, Markdown instructions are advisory; only describe something as *enforced* if a hook, validator or test actually enforces it, and state its limits.
- AI-assisted contributions are welcome only if you reviewed the change and can explain it. Large generated diffs without justification may be rejected.
- Be kind. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Development setup

cursor-hub is used from a Git checkout. Packs, skills and tools live in the checkout; `pip install -e .` provides the `cursor-hub` CLI.

```bash
git clone https://github.com/Kolzodev712/cursor-hub.git   # or your fork
cd cursor-hub
python3 -m venv .venv
. .venv/bin/activate                  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e '.[orchestration]'
```

Python 3.10 or newer is required (CI runs 3.10, 3.11 and 3.12). The `orchestration` extra installs `jsonschema`; without it, orchestration-dependent tests skip, and a skipped suite is not full verification.

## Architecture overview

| Area | Location | Notes |
|------|----------|-------|
| Packs | `packs/cursor/<pack>/` (language packs under `packs/cursor/<lang>/`) | Each has `pack.yml` and optionally `.cursor/rules/*.mdc`, `.cursor/commands/{pack}__{command}.md`, `.cursor/agents/*.md`. Doctrine and the engineering harness also ship `.cursor/hooks/` and a hooks fragment. |
| Language bundles | `LANGUAGE_PACK_SETS` in `cursor_hub/installer.py` | Which packs `--lang` installs. |
| Installer and CLI | `cursor_hub/installer.py`, `cursor_hub/cli.py`, `tools/install.py` | Merges rules/commands/agents, skills, hub tools, hooks and doctrine bootstrap into a target `.cursor/`. |
| Doctrine setup | `cursor_hub/doctrine/` | Guided setup wizard, routing, validation. |
| Hooks | Doctrine scripts, `packs/cursor/engineering-harness/.cursor/hooks/harness_stop.py`, `cursor_hub/doctrine_enforcement.py`, `cursor_hub/hooks_merge.py` | Write gates, harness continuation, and `hooks.json` merging. |
| Orchestration | `cursor_hub/orchestration/`, `skills/system-orchestration/` | Offline contracts, reducer, journal and CLI. Simulation only. |
| Skills | `skills/<skill>/` | Installed into `.cursor/skills/` when a pack declares `skills:`. |
| Validators and tools | `tools/` | `validate_packs.py`, `validate_doctrine_sources.py`, `new_design_log.py`, `validate_workflow_design_log.py`. |
| Tests | `tests/` | `unittest` suite. |
| Docs | `docs/`, `CATALOG.md`, `README.md` | Keep in step with behaviour changes. |

Key invariants:

- Packs **must not** ship `.cursor/design-log/` content; the installer never overwrites numbered logs (`NNN-*.md`) or bootstrapped `.cursor/doctrine/` project files.
- Commands are named `{pack-name}__{command-name}.md`; rules need valid frontmatter with a `description`.
- Language bundles include `engineering-harness`. Optional packs (`learning`, `engineering-doctrine`, `fault-first`, `system-orchestration`) are not part of default language bundles unless documented otherwise.

## Choosing something to work on

- Look for issues labeled `good first issue` or `help wanted` once they are published, and see [ROADMAP.md](ROADMAP.md) for areas where contributions are wanted.
- For anything else, open an issue first. Bug reports, documentation fixes and feature proposals each have an issue form.
- Small documentation fixes and typo corrections do not need prior discussion.

## Proposing changes

1. Open an issue (or comment on an existing one) describing the problem, the intended user, and the proposed behaviour. Use the feature proposal form for new capabilities.
2. For high-scrutiny areas (below), wait for maintainer feedback on the approach before writing code.
3. Fork, branch from `main`, and keep the change scoped.
4. For new rules, commands, packs or design-log sections, follow the present-before-writing rule in [AGENTS.md](AGENTS.md): present the full draft and get approval before writing files when working with an AI assistant.

### Adding a pack, command or rule

- **Pack:** create `packs/cursor/<pack-name>/` with `pack.yml` (`name`, `description`, optional `version`), at least one `.mdc` rule with frontmatter, and commands named `<pack-name>__<command>.md`. Document it in [CATALOG.md](CATALOG.md) and register it in the pack sets in `cursor_hub/installer.py` if it should be part of a bundle.
- **Command:** keep it to one workflow; include verification steps where it changes code; update CATALOG.md and [docs/using-packs.md](docs/using-packs.md).
- **Rule:** one concern per rule, with frontmatter. See [docs/authoring-guidelines.md](docs/authoring-guidelines.md).
- **Skill:** lives under `skills/<name>/` with `SKILL.md`; see [skills/README.md](skills/README.md).
- **Engineering-doctrine content:** do not add normative claims from model memory; register sources in [SOURCES.md](skills/engineering-doctrine/SOURCES.md) and tag the claim class. See [AGENTS.md](AGENTS.md). Adding a required project-doctrine fact also requires wizard, validation, schema and docs updates.

## High-scrutiny areas

Open an issue (use the feature proposal form, or an issue labeled `needs-design`) and get feedback **before** changing any of these. They carry extra review and need tests that exercise the failure paths, not only the happy path:

- **Hooks** and `hooks.json` merging (`cursor_hub/hooks_merge.py`, doctrine hook scripts).
- **Installer overwrite behaviour**, target resolution, and anything that could touch project-owned files (design logs, `.cursor/doctrine/`, existing `hooks.json`).
- **Doctrine activation and setup lifecycle**, including setup states and the schema.
- **Fail-closed verification**: gates that must deny when state is invalid or unknown. Do not weaken a denial path without a documented reason and a test.
- **Session isolation**: session keys, read credits and anything that could let one conversation satisfy another's gate.
- **Permission and execution boundaries**: anything that would let an installed pack, hook or CLI command write more, run more, or call out more than it documents today.
- **Orchestration lifecycle**: state transitions, authority, evidence binding, journal and replay semantics. The supervisor is offline simulation only; changes must not imply or enable live execution.

## Required verification

Run these from the repository root and report the commands and results in your PR:

```bash
python tools/validate_packs.py
python3 tools/validate_doctrine_sources.py
python3 -m unittest discover -s tests -v
```

- Run `validate_packs.py` after any change to packs, rules, commands or agents.
- Run `validate_doctrine_sources.py` after changing engineering-doctrine references or `SOURCES.md`.
- Run the tests with the `orchestration` extra installed so nothing is skipped.
- Changes to the installer should be exercised with `--dry-run` and a real install into a disposable directory outside the repository.
- CI (`.github/workflows/validate.yml`) runs these on Python 3.10, 3.11 and 3.12, plus a patch whitespace check (`git diff --check`).

## Pull request expectations

- Link the related issue and fill in the pull request template.
- Summarize the problem, the approach, and any impact on high-scrutiny areas.
- List verification commands and outcomes. Say plainly what you did not test.
- Update [CHANGELOG.md](CHANGELOG.md) under `[Unreleased]` for user-visible changes, and update CATALOG.md, README.md and docs where behaviour changes.
- Call out breaking changes, migration notes and known limitations.
- Note whether AI assistance was used. You remain responsible for understanding and defending every line.

## Security

Do not report vulnerabilities in public issues or pull requests. Use GitHub private vulnerability reporting as described in [SECURITY.md](SECURITY.md).

## Conduct

Participation is governed by [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
