# Evaluate harness completion

Evaluate the active or named task from recorded evidence, not from chat claims.

```bash
cursor-hub task evaluate <task-id>
cursor-hub verify --task <task-id>
cursor-hub task evaluate <task-id>
cursor-hub task mark-ready <task-id>
```

If a design log is required for this workflow step, bind the stamp to the current task:

```bash
python .cursor/tools/validate_workflow_design_log.py --step implement --task <task-id> --fingerprint <source-fingerprint>
```

Report READY, BLOCKED, INCOMPLETE, or NEEDS_JUDGMENT with the recorded reasons. Do not weaken checks to finish. READY is not ACCEPTED.
