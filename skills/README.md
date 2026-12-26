# Cursor skills (hub-maintained)

These are **Cursor Agent Skills** (`SKILL.md` + optional reference files). Packs declare **`skills:`** in `pack.yml`; the installer copies listed skills into `.cursor/skills/` (e.g. `engineering-harness`, `design-log-methodology`, `engineering-doctrine`, `rust-best-practices`, `fault-first`). Manual copy/symlink still works.

To use a skill in a project:

```bash
mkdir -p /path/to/project/.cursor/skills
cp -r /path/to/cursor-hub/skills/rust-best-practices /path/to/project/.cursor/skills/
```

Or symlink for development. Cursor discovers skills under **`.cursor/skills/<name>/`** in the project.

**Pack install:** Packs can declare skill dependencies in `pack.yml` (`skills:` list). Installing e.g. `rust-implementation` or `engineering-doctrine` copies the listed trees into `.cursor/skills/` (existing files are kept unless you pass `--overwrite`). Nested deps may be listed in `skills/<name>/skill-deps.json`.

| Skill | Purpose |
|-------|---------|
| [rust-best-practices](rust-best-practices/SKILL.md) | Rust idioms, API guidelines checklist, security/tooling baseline; see references inside. |
| [fault-first](fault-first/SKILL.md) | Read-only, bounded failure analysis (FMEA-/FTA-/STPA-inspired); installed with the `fault-first` pack. |
| [engineering-doctrine](engineering-doctrine/SKILL.md) | Layered doctrine router; installed with the `engineering-doctrine` pack. |
| [system-orchestration](system-orchestration/SKILL.md) | Construction kit for event-driven AI systems; installed with the `system-orchestration` pack. |
| [engineering-harness](engineering-harness/SKILL.md) | Task classification, verification commands, and completion evaluation. |
| [design-log-methodology](design-log-methodology/SKILL.md) | When to write a design log versus a lightweight completion record. |
