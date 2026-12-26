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
| performance | workload, baseline, investigate, modify, compare | only with explicit implement intent |
| concurrency | invariants, interleavings, implement, validate | only with explicit implement intent |
| investigation | gather evidence, compare alternatives, document | no |
| review | inspect changes, report evidence | no |
| research | sources, distinguish evidence from inference | no |

Cursor selects skills probabilistically from descriptions. After a class is chosen, use the deterministic CLI for state and verification.

## Commands

```bash
cursor-hub task start --objective "..." --class bug --accept "..."
cursor-hub task define <id> --accept "..." --scope "..."
cursor-hub task start --objective "..." --class investigation --investigate
cursor-hub task start --objective "..." --class performance --intent implement
cursor-hub verify --task <id> --level completion
cursor-hub verify --task <id> --check <check-id>
cursor-hub task evaluate <id>
cursor-hub task mark-ready <id>
cursor-hub task accept <id> --human
cursor-hub task resume <id>
cursor-hub doctor .
cursor-hub fingerprint
```

If `.cursor/harness/verification.json` is missing, stop and ask the developer to run `cursor-hub verify-init` or write the config. Do not invent Cargo feature flags.

READY requires current checks, acceptance-criterion evidence or recorded judgment, and a current independent review when policy requires it. Passing tests do not automatically prove a natural-language criterion.

## Repair

Classify failures before editing. A failed verification invocation is not itself a repair attempt. `ModuleNotFoundError` is an observed failure, not automatically an environment blocker. Default budget: 3 repair attempts. Repeated identical failures without new evidence are stagnation.

## Review

Invoke `independent-reviewer` when policy requires it. Record the review with `cursor-hub task record-review`. Do not label implementer self-review as independent. Native subagent delegation is a runtime capability and is not proven by unit tests. Do not invoke every specialist on every task.
