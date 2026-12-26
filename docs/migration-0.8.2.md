# Migration to cursor-hub 0.8.2

0.8.2 stabilizes installation ownership, hook composition, automatic authorization, task definition, evidence validation, and continuation. It does not introduce a new architecture.

## Upgrade

From a hub checkout:

```bash
git pull
python -m pip install -e .
cursor-hub install --dry-run --lang rust all /path/to/project
cursor-hub install --lang rust all /path/to/project
cursor-hub doctor /path/to/project
```

Use `--overwrite` only when you intend to refresh locally modified hub-owned files.

## What changes for an existing project

- Reinstalling one pack no longer removes the other pack's hooks. If both engineering-doctrine and engineering-harness are installed, `.cursor/hooks.json` registers `hub_write_gate.py`, which runs both write policies.
- Reinstalling without `--overwrite` keeps the original installed fingerprint when a hub-owned file was edited locally. Uninstall then preserves that modified file.
- Requested pack versions are recorded separately from installed versions. A skipped or preserved required file makes `install_status` `partial`.
- Prompt records live under `.cursor/harness/prompts/` and are isolated by conversation. The shared `last_prompt.json` file is no longer written.
- Automatically initialized implementation tasks receive a lightweight acceptance criterion from the recorded objective. Use `cursor-hub task define` to add criteria or scope.
- Terminal and blocked stop-hook outcomes no longer return `followup_message`. Inspect `.cursor/harness/last_stop.json` and `cursor-hub task status`.

## Compatibility

- 0.8.1 manifest version 2 records remain valid. Upgrade rewrites fingerprints only for files that were actually refreshed.
- 0.8.0 destination-scan manifests remain untrusted. Migration recovers a file only when current bytes match a file this hub still ships.
- A 0.7.0 install has no ownership manifest. Current install treats colliding existing files as project-owned unless hashes match hub sources. Those files are preserved and reported as conflicts.
- `cursor-hub uninstall --pack engineering-doctrine` removes that pack's unmodified owned files and hook entries, restores the remaining pack write gate, and keeps the installation manifest. Shared tools and the harness `.gitignore` block stay in place.

## Safety

The installer rejects destinations that escape the project through `..`, destination symlinks, or a symlinked parent directory. Numbered design logs, project doctrine, and locally modified hub files remain project-owned.
