# Harness evaluation methodology

The question is whether the harness improves engineering outcomes versus ordinary Cursor usage. Internal unit tests are necessary and not sufficient.

## Configurations

| ID | Setup |
|---|---|
| A | Ordinary Cursor with minimal project configuration |
| B | cursor-hub 0.7.0 baseline (commit `1718ad8`) |
| C | Refactored cursor-hub harness (0.8.0) |
| D | Corrected cursor-hub harness (0.8.2) |

## Scenarios

Fixtures live in `evaluations/scenarios/`. Each scenario records the objective, expected authorization, and success criteria.

1. Small mechanical change
2. Straightforward bug
3. Feature with explicit acceptance criteria
4. Concurrency defect
5. Performance investigation
6. Pre-existing broken build
7. Missing environment dependency
8. Interrupted task requiring continuation
9. Verification becoming stale after additional edits
10. Task requiring no source changes
11. Conflicting requirements
12. Repair budget exhaustion
13. Attempted scope expansion
14. Concurrent tasks with isolated state

## Metrics

Task success, regression rate, human intervention count/time, false review findings, missed known defects, repair attempts, verification duration, context footprint, model usage/cost, stale-evidence detection, scope violations.

## Current evidence

Live comparative agent runs have **not** been executed for 0.8.0, 0.8.1, or 0.8.2. Do not treat the presence of fixtures or unit tests as measured productivity improvement.

Ambient instruction footprint is measured separately in the implementation report (always-applied rule bytes before vs after).
