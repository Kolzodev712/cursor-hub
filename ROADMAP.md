# Roadmap

This roadmap describes direction and contribution opportunities. It contains **no delivery dates** and no commitments; priorities change with maintainer capacity and real demand. Items outside "Available functionality" are not implemented.

## Available functionality

Implemented in the current release (see [CHANGELOG.md](CHANGELOG.md) and [CATALOG.md](CATALOG.md)):

- Language packs for Rust, Python, JS/TS and Terraform (design-review, implementation, testing, bugfix, review; refactor for Rust, Python, JS/TS) plus shared `design-log`, `engineering-harness`, `documentation` and `security` packs. Optional `learning` profile.
- Installer and CLI (`cursor-hub install`) used from a Git checkout, with `--dry-run`, `--overwrite`, an installation manifest, and `cursor-hub uninstall` for unmodified hub-owned files. Numbered design logs and bootstrapped doctrine files stay protected.
- Design-log numbering tool and workflow step validator.
- Engineering-doctrine pack: layered, source-audited knowledge skill; guided repository setup (`cursor-hub doctrine setup|status|validate`); hook-based write gates with documented limits.
- Fault-first pack: read-only failure analysis command, agent and skill.
- System-orchestration pack: design/review commands and skill, plus an offline contract validator, simulator and local journal replay. No live runtime.
- Hub validators (`validate_packs.py`, `validate_doctrine_sources.py`) and a `unittest` suite in CI.

## Accepted contribution opportunities

Published issues (start here):

| Issue | Labels |
|-------|--------|
| [#2 — Which packs should I install?](https://github.com/Kolzodev712/cursor-hub/issues/2) | good first issue, documentation |
| [#3 — Engineering-doctrine worked example](https://github.com/Kolzodev712/cursor-hub/issues/3) | help wanted, documentation |
| [#4 — Authoring skills and `pack.yml`](https://github.com/Kolzodev712/cursor-hub/issues/4) | good first issue, documentation |
| [#5 — Installer conflict/overwrite tests](https://github.com/Kolzodev712/cursor-hub/issues/5) | help wanted, testing |
| [#6 — Offline orchestration walkthrough + test](https://github.com/Kolzodev712/cursor-hub/issues/6) | help wanted, documentation, testing |
| [#7 — Skill audience metadata (design)](https://github.com/Kolzodev712/cursor-hub/issues/7) | needs-design, enhancement |

High-scrutiny areas listed in [CONTRIBUTING.md](CONTRIBUTING.md) still need an issue and design discussion first.

## Maintainer-led

Work the maintainer intends to drive, because it touches core guarantees:

- Installer behaviour and ownership rules. Uninstall currently removes only unmodified files recorded in the current manifest and does not fully roll back `hooks.json`.
- Doctrine setup lifecycle, schema and hook behaviour.
- Session isolation and fail-closed verification in hooks.
- Orchestration contracts and lifecycle semantics.
- Release process and packaging decisions.

External pull requests in these areas are considered case by case after discussion.

## Experimental design proposals

Design-only ideas. They are not implemented, not scheduled, and need a design review before any code. Several come from the limitations notes of the companion proof of concept [company-ai-poc](https://github.com/Kolzodev712/company-ai-poc) (a separate project with no runtime dependency on cursor-hub):

1. **Import-safe canonical JSON and SHA-256 fingerprint helper.** A small helper that does not import the simulation reducer, so a companion project could reuse the idea instead of reimplementing it.
2. **Machine-readable audience marking for skill files** (for example `cursor-design` versus `runtime-excerpt`), so a runtime does not have to guess which prose is safe to put in a worker prompt.
3. **Machine-readable epistemic status on simulation contracts** stating that fixture approvals and `VERIFIED` are not authentication or live evidence. The prose already says this; a field would let other tools test it.

The hub's offline reducer is intended to stay simulation-only. Any live adapter would need a separate design and approval and is outside this repository's current scope.

## Demand-driven

Considered only if there is clear, repeated demand from real use:

- Additional language profiles or additional packs for existing languages (for example a Terraform refactor pack).
- Further engineering-doctrine decision domains. New domains need a recurring routing failure that existing domains cannot express (see [AGENTS.md](AGENTS.md)).
- Packaging beyond a Git checkout.
- Integrations or exports beyond the current design-log export stub.

Community: [Welcome discussion](https://github.com/Kolzodev712/cursor-hub/discussions/8). To suggest something, open a feature proposal issue or use Discussions (Ideas).
