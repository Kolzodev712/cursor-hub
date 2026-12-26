---
name: engineering-harness
description: >-
  Select and run the engineering harness methodology for a natural-language
  objective: classify the task, keep investigation distinct from implementation,
  verify with project-configured commands, and evaluate completion from evidence.
---

# Engineering harness

Use this skill when carrying out a development, investigation, or review objective.

## Profiles

- **Delivery (default):** investigate immediately, decide routine implementation details, verify, repair within budget.
- **Learning:** only when `.cursor/rules/senior-teacher.mdc` from the learning pack is installed.

## Task classes

| Class | Methodology | Writes authorized? |
|---|---|---|
| mechanical | inspect, edit, verify | yes, if asked to change code |
| bug | reproduce, diagnose, repair, regression-test | yes, if asked to fix |
| feature | acceptance criteria, proportional design, implement, verify | yes, if asked to implement |
| refactor | establish behavior, change structure, verify preservation | yes, if asked to refactor |
| performance | workload, baseline, investigate, modify, compare | only if asked to change code |
| concurrency | invariants, interleavings, implement, validate | only if asked to change code |
| investigation | gather evidence, compare alternatives, document | no |
| review | inspect changes, report evidence | no |
| research | sources, distinguish evidence from inference | no |

Cursor selects skills probabilistically from descriptions. After a class is chosen, use the deterministic CLI for state and verification.

## Commands

```bash
cursor-hub task start --objective "..." --class bug
cursor-hub task start --objective "..." --class investigation --investigate
cursor-hub verify --task <id> --level fast
cursor-hub verify --task <id> --level completion
cursor-hub task evaluate <id>
cursor-hub fingerprint
```

If `.cursor/harness/verification.json` is missing, stop and ask the developer to run `cursor-hub verify init` or write the config. Do not invent Cargo feature flags.

## Repair

Classify failures before editing. Environment failures are not application bugs. Default budget: 3 repair attempts. Repeated identical failures without new evidence are stagnation.

## Review

Invoke `independent-reviewer` when the change is non-mechanical or risk warrants it. Do not invoke every specialist on every task.
