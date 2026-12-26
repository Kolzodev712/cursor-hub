# Security

## Supported versions

Security fixes apply to the latest `main` branch of this repository and the most recent release. Older versions are not separately supported.

## Reporting a vulnerability

Use **GitHub private vulnerability reporting** (Security Advisories) for this repository:

https://github.com/Kolzodev712/cursor-hub/security/advisories/new

Do not open public issues or pull requests that disclose a vulnerability, and do not include credentials or private data in any report.

This is a personally maintained open-source project. Maintainers triage reports as capacity allows; there is no guaranteed response time.

## Scope notes

cursor-hub installs files (rules, commands, agents, skills, scripts, and for the doctrine pack, Cursor hooks) into projects you choose. Reports are most useful when they concern:

- the installer writing outside the intended `.cursor/` target, or overwriting project-owned files it documents as protected
- `hooks.json` merging or hook scripts behaving in ways the documentation does not describe
- path handling, symlink, or journal-file handling in the offline orchestration CLI

Known, documented limits are not vulnerabilities by themselves:

- The engineering-doctrine hooks are engineering-process gates, not a security boundary. They cover only supported Cursor file-write tools; shell redirects, MCP writes and other paths bypass them.
- Markdown rules, commands and skills are advisory. They do not guarantee that an agent complies.
- The orchestration CLI is offline simulation only. Its journal is local, operator-owned storage, and it does not authenticate actors or verify real artifacts.
- `cursor-hub uninstall` removes only unmodified files recorded in the installation manifest. It is not a full rollback of `hooks.json` or project-owned files.

## Secrets

Never commit API keys, tokens or private keys to this repository. If you believe a credential appeared in this repository's history, report it through the advisory link above.
