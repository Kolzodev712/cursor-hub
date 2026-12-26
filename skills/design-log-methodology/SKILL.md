---
name: design-log-methodology
description: >-
  When and how to record design logs versus lightweight completion records.
  Use for significant engineering decisions, not routine mechanical edits.
---

# Design-log methodology

Logs live only in `.cursor/design-log/` as `NNN-short-name.md`. Create them with:

```bash
python .cursor/tools/new_design_log.py --slug <short-name>
python .cursor/tools/new_design_log.py --slug <short-name> --kind bugfix
```

## Routine changes

Use a short completion record: objective, change summary, verification, remaining limitations. A design log is optional.

## Significant decisions

Create a design log for public interfaces, architecture, concurrency, data ownership, persistence, reliability, performance-sensitive design, security boundaries, or significant infrastructure.

## Approval

An accepted implementation objective authorizes routine work in that scope. Do not re-ask for unchanged decisions. Ask when requirements change, scope expands, or a consequential ambiguity remains.

## Validation

`python .cursor/tools/validate_workflow_design_log.py --step <step> --task <task-id>` checks documentation records. A historical stamp from another task is not evidence that the current task recorded its step. Documentation validation is not implementation verification.
