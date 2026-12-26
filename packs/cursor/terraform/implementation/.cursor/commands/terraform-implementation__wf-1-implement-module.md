# Implement module (terraform-implementation WF Step 1)

Implement from an approved design log when one exists. Cite the log; make stepwise edits; run the verification loop after each logical step. You can use this command on its own (e.g. after a design done elsewhere) — no requirement to run any other pack's workflow first.

## Steps

1. **Identify the design log:** Note which design log (e.g. `042-auth-refactor.md`) or log number is being implemented. If the user did not specify, ask or infer from context. If there is no log yet, you will create one when recording (step 6).
2. **Plan phases:** Break the implementation into 3–6 small phases (e.g. "add variables/outputs", "wire modules/resources", then validation only if needed). Do not implement everything in one large edit.
3. **Tests:** Add or update tests only when (a) the design log specifies them, or (b) the behavior has non-obvious logic, edge cases, or invariants worth protecting. Do **not** add tests that only restate the implementation; such tests do not catch regressions and are noise.
4. **Per phase:**
   - Make only the edits for that phase. Limit files changed per step where possible.
   - Run verification: `terraform fmt -recursive -check` (then `terraform fmt -recursive` if needed), `terraform validate`. Optionally `terraform plan` (no apply). Fix any failures.
   - Optionally summarize what changed before moving to the next phase.
5. **Deviations:** If implementation diverged from the design, document why in the log.
6. **Record in design log (mandatory):** Append the design log under **Implementation results**: what was done, deviations from the plan, verification outcome. If no design log exists for this workstream, run `python .cursor/tools/new_design_log.py --slug <short-name>` (or fallback: create the file in `./.cursor/design-log/`). Create logs only in `./.cursor/design-log/`. Do not consider the command complete until the log is updated. **Workflow stamp:** After recording, append exactly one standalone line `[cursor-hub workflow] step=implement` (required so the validator accepts slim logs; legacy logs with old section headings only still pass without it).
7. **Verify:** Run `python .cursor/tools/validate_workflow_design_log.py --step implement` from the project root. Use the repo root or the Terraform module root as appropriate. If it fails, add the missing Implementation results content and/or the workflow stamp line and re-run the validator. Do not consider the command complete until the validator passes.

Do not add new dependencies or scope beyond the design log unless the user explicitly asks.
