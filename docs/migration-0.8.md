# Migration to cursor-hub 0.8.0

## What changed

- Default language installs now include the `engineering-harness` pack (delivery profile).
- Senior Teacher is **not** always-on after a default install. It lives in the optional `learning` pack.
- `_shared` no longer installs `present-before-writing.mdc` into target projects. That rule remains a hub-authoring expectation in `AGENTS.md`.
- Design-log ambient text is shorter. Details moved to the `design-log-methodology` skill.
- Language agent filenames are unique (`rust-reviewer.md`, `python-reviewer.md`, …) so multi-language installs do not collide.
- Project installs receive only `new_design_log.py` and `validate_workflow_design_log.py` under `.cursor/tools/`.
- Installs write `.cursor/cursor-hub-manifest.json`.
- `cursor-hub uninstall` removes unmodified owned files.

## Upgrade steps

1. Commit or stash the target project.
2. Update the hub checkout and reinstall the CLI: `python -m pip install -e .`
3. Dry-run: `cursor-hub install --dry-run --lang rust all .`
4. Install with overwrite after reviewing local edits: `cursor-hub install --overwrite --lang rust all .`
5. Delete leftover pre-0.8 files if they remain:
   - `.cursor/rules/present-before-writing.mdc`
   - `.cursor/rules/senior-teacher.mdc` (unless you want learning mode)
   - `.cursor/agents/reviewer.md`, `design-critic.md`, `test-author.md`, `refactor-*.md`
   - hub-only tools previously copied into `.cursor/tools/` (`install.py`, `validate_packs.py`, TTY helpers, Mongo stub)
6. Run `cursor-hub verify-init .` and edit the generated verification commands.
7. If you want learning mode: `cursor-hub install learning .` and `cursor-hub profile learning .`

## Compatibility

Existing slash commands and design logs keep working. Workflow design-log validation still accepts historical stamps unless `--task` is passed. New harness completion uses verification evidence, not stamps.
