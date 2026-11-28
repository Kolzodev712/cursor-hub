## Related issue

Fixes #

## Problem

## Implementation summary

## Areas touched

- [ ] Docs only
- [ ] Packs (rules / commands / agents / skills)
- [ ] Installer or CLI
- [ ] Engineering doctrine (setup, content, sources)
- [ ] Orchestration tooling
- [ ] CI / tooling

## High-scrutiny impact

- [ ] None
- [ ] Touches hooks, installer overwrite, doctrine activation, fail-closed verification, session isolation, permission/execution boundaries, or orchestration lifecycle (explain below and link the design discussion)

## Verification

Commands run (see CONTRIBUTING.md):

```text
python tools/validate_packs.py
python3 tools/validate_doctrine_sources.py
python3 -m unittest discover -s tests -v
```

Results (state anything not run and why):

## Documentation

- [ ] CHANGELOG.md `[Unreleased]` updated for user-visible changes
- [ ] CATALOG.md / README.md / docs updated where behaviour changed

## Known limitations

## Breaking changes

- [ ] None
- [ ] Yes — describe migration / compatibility notes

## AI assistance

- [ ] No AI assistance used
- [ ] AI assistance used; I reviewed the change and can explain it
