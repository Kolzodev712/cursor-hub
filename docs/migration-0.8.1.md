# Migration to cursor-hub 0.8.1

## What changed

- Installation ownership is planned before writes. Destination-directory scans are no longer used to decide hub ownership.
- `.cursor/hooks.json` is shared configuration. Uninstall removes hub hook entries and preserves unrelated hooks.
- 0.8.0 manifests are migrated conservatively. Ambiguous paths are preserved and reported.
- Source fingerprints ignore harness operational state and cover a wider set of project inputs.
- READY and ACCEPTED require evidence. Generic status transitions cannot create those states.
- Task routing uses conversation/worktree bindings instead of a single active-task pointer.
- `cursor-hub doctor .` reports installation, runtime, project, and task diagnostics.

## Upgrade steps

1. Commit or stash the target project.
2. Update the hub checkout and reinstall the CLI: `python -m pip install -e .`
3. Dry-run: `cursor-hub install --dry-run --lang rust all .`
4. Reinstall: `cursor-hub install --lang rust all .`
5. Use `--overwrite` only after reviewing locally modified **hub-owned** files. Project-owned files are still skipped.
6. Run `cursor-hub doctor .`
7. If `doctor` reports ambiguous legacy ownership, inspect those files. They will not be deleted by uninstall.
8. Re-run `cursor-hub verify-init` only if `.cursor/harness/verification.json` is missing. Existing project verification config is preserved.
9. Existing open 0.8.0 tasks may lack structured acceptance records, bindings, or review state. Start a new task or resume after recording the missing fields.

## Compatibility

Existing slash commands and design logs keep working. Workflow design-log validation still accepts historical stamps unless `--task` or `--fingerprint` is passed. When those flags are supplied, the stamp line itself must carry `task=` and `fingerprint=`.

0.8.0 `active.json` is retained as a compatibility mirror. Routing uses `bindings.json`.
