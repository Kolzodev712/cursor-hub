# Roadmap

This roadmap describes remaining work. It contains no delivery dates. Items outside current functionality are not implemented.

## Current release

0.8.2 is a stabilization release of the delivery harness, installer, and optional packs. See [CHANGELOG.md](CHANGELOG.md), [CATALOG.md](CATALOG.md), and [docs/harness.md](docs/harness.md).

Available now:

- Language packs for Rust, Python, JS/TS, and Terraform, plus shared design-log, engineering-harness, documentation, and security packs.
- Optional learning, engineering-doctrine, fault-first, and system-orchestration packs. Orchestration remains offline simulation only.
- Installation ownership, uninstall, doctor diagnostics, task definition, verification evidence, and bounded continuation.

## Next work

Further development should be driven by failures observed in real engineering use:

1. Live Cursor runtime verification using [docs/live-cursor-acceptance.md](docs/live-cursor-acceptance.md).
2. Real-project evaluation of ordinary implementation, investigation, and review requests.
3. Failure-driven harness corrections from those evaluations.
4. Measured productivity comparison against ordinary Cursor use. No productivity claim exists yet.
5. Cursor Cloud integration only where a concrete evaluation need appears.
6. External orchestration only after the development harness is validated in live use.

## Contribution opportunities

Published issues remain the starting point for documentation and tests: [#2](https://github.com/Kolzodev712/cursor-hub/issues/2), [#3](https://github.com/Kolzodev712/cursor-hub/issues/3), [#4](https://github.com/Kolzodev712/cursor-hub/issues/4), [#5](https://github.com/Kolzodev712/cursor-hub/issues/5), [#6](https://github.com/Kolzodev712/cursor-hub/issues/6), [#7](https://github.com/Kolzodev712/cursor-hub/issues/7).

High-scrutiny areas in [CONTRIBUTING.md](CONTRIBUTING.md) still need an issue and design discussion first.

## Out of scope until evaluation requires it

- Additional language packs
- New doctrine domains without a recurring routing failure
- Packaging beyond a Git checkout
- Live orchestration adapters
- External agent platforms

Community: [Welcome discussion](https://github.com/Kolzodev712/cursor-hub/discussions/8).
