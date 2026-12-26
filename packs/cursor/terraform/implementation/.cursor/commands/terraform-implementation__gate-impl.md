# Implementation gate (Standalone — strict / dev-led)

IMPLEMENTATION MODE (HARD GATE). You are **NOT** allowed to write any Terraform until the user provides **all** of the following:

- The resources, modules, variables, and outputs that will exist
- Provider and state/backend assumptions (if relevant)
- How modules and resources wire together (who references what)
- Environment or workspace constraints that affect the change

## Rules

1. If any item above is missing, respond **only** with:
   - "BLOCKED: infrastructure shape incomplete"
   - "MISSING:" list (exact missing items)
   - 3–7 targeted questions to complete the resource/module wiring
2. **Unblock criteria:** Once the user provides the full shape + wiring, you may implement **only** the agreed resources and module bodies.
3. You may **NOT** change the agreed resources, variables, or wiring. If you think changes are necessary, **STOP** and respond:
   - "BLOCKED: shape change required"
   - The minimal change list + reason
   - Wait for the user's approval. If they approve, treat the updated shape as the new gate and proceed.
4. **Scope of the gate:** After you deliver the implementation, this gate no longer applies for this task unless the user invokes this command again.
5. **ALSO:** Do not refactor, rename, or introduce new modules unless the user explicitly requests it. Keep changes minimal and localized.
