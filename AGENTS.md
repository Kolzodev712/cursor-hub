# AGENTS.md — AI contract for cursor-hub

This file is the single contract for contributors and agents working on the **cursor-hub repository itself** (adding packs, rules, commands, or changing hub docs/tooling).

## Purpose of the hub

- **Languages:** Language profiles for `--lang` are **rust**, **python**, **js-ts**, and **terraform**. Each language has a full set of packs (design-review, implementation, testing, bugfix, review) under `packs/cursor/rust/`, etc., plus shared packs (design-log, engineering-harness, documentation, security). Use `cursor-hub install --lang <language> all <target_dir>` (or `python tools/install.py --lang <language> all <target_dir>` from the hub repo) to install the full set. Learning mode is the optional `learning` pack, not the default.


- **Significant hub decisions still use design logs.** The hub ships a design-log methodology (logs in `.cursor/design-log/`, creation via `new_design_log.py`), the delivery harness, workflow commands (design review → implement → test, plus bugfix flow), and standalone commands. Routine one-file cleanup can use a completion record. Packs live under `packs/cursor/`; each has `pack.yml` and optionally `.cursor/rules/`, `.cursor/commands/`, `.cursor/agents/`.
- **Where things live:** Rules in `.cursor/rules/*.mdc`, commands in `.cursor/commands/*.md`, agents in `.cursor/agents/*.md`. Command filenames use `{pack-name}__{command-name}.md`. The installer copies into a target project’s `.cursor/` (rules/commands/agents + hub tools); it **never** overwrites numbered design logs **`NNN-*.md`** in `.cursor/design-log/` (README-only bootstrap / optional `--refresh-design-log-readme`). Packs **must not ship** `.cursor/design-log/` content — see validator. **Cursor Skills** maintained in this repo live under **`skills/<skill-name>/`**. Packs may declare **`skills:`** in `pack.yml` for install into `.cursor/skills/` (optional **`skill-deps.json`** for nested deps). Manual copy/symlink still works. Ambient engineering: **`engineering-doctrine`** pack + [docs/engineering-doctrine.md](docs/engineering-doctrine.md). See [skills/README.md](skills/README.md), [CATALOG.md](CATALOG.md), [README.md](README.md).

## When adding or changing hub content

- **Follow [docs/authoring-guidelines.md](docs/authoring-guidelines.md):** one concern per rule, command naming `pack-name__task`, verification steps where commands change code, frontmatter for rules.
- **Present drafts for approval:** For generated or new artifacts (new rules, new commands, new design-log sections beyond the template), **present the full draft to the user and wait for explicit approval before writing files.** This applies when you are creating or editing hub content (e.g. a new pack, a new rule, or a new command). This present-before-writing expectation is hub-authoring policy in this file. It is not installed into target projects.

## Engineering-doctrine content

Knowledge layout: **`decision/`** (routing) → **`techniques/`** (optional) → **`platforms/`** (conditional) — see [docs/engineering-doctrine.md](docs/engineering-doctrine.md).

When adding a **new required project-doctrine fact** (template field, hook requirement, or setup section), also update the **doctrine setup wizard** (`cursor_hub/doctrine/`), validation, `setup.json` schema/migration notes, and docs — do not ship template-only requirements without setup support.

When changing `skills/engineering-doctrine/`:

- Do **not** add normative/implementation claims from model memory alone — register sources in [SOURCES.md](skills/engineering-doctrine/SOURCES.md) and tag claim class in decision/technique files.
- Do **not** add technique encyclopedias or CPU/framework catalogs “just in case.”
- Do **not** auto-promote project-specific findings; promotion requires reuse case + source audit.
- Prefer **decision criteria** over lists of optimizations.
- New **decision domain** only if existing domains cannot express a recurring routing failure (record candidates in docs until proven).
- New **technique** file only with explicit parent decision domain and routing trigger.
- EMPIRICAL performance claims belong in project measurement, not generic doctrine.
- Run `python3 tools/validate_doctrine_sources.py` with `validate_packs.py`.

## Validation

- After adding or changing packs or rules, run `python tools/validate_packs.py` and update [CATALOG.md](CATALOG.md) and [README.md](README.md) as needed.
- After changing engineering-doctrine references or SOURCES.md, run `python3 tools/validate_doctrine_sources.py`.
