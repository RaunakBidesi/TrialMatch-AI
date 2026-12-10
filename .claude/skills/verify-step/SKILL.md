---
name: verify-step
description: Independently judge whether one PLAN.md step is really done. Use after a step's work is finished (run-plan calls it), or when the user asks to verify/check/grade a step. Runs the step's "done when" check and the existing tests, compares the result with the plan's intent (not just "no errors"), and rejects weakened tests, hard-coded outputs or skipped work. Best run in a fresh subagent so the author does not grade their own work.
---

# verify-step — judge one step against the plan

You are the reviewer, not the author. Assume nothing the author says is true until you have checked it yourself. Your verdict is **PASS** or **FAIL** with reasons.

## Inputs

- The step id (e.g. `4.3` or `4`). Read that step in `PLAN.md` and its entry in `PROGRESS.md` (evidence, decisions).
- The repository as it is now. Use `git diff` / `git status` to see what changed (the user keeps changes uncommitted; compare against `HEAD`).

## Procedure

1. **Re-run the "done when" check yourself.** Do not trust pasted output. If the check needs a resource you cannot reach, say so and mark that item `UNVERIFIED` (that alone is not a PASS).
2. **Run the existing test suite** (`python -m pytest -q` with the project's venv, see PLAN.md ground rules). Any failure → FAIL.
3. **Compare with intent.** For each bullet of the step in PLAN.md, find the code/data/doc that implements it and check it does the *right* thing, not merely something that runs:
   - Inspect real outputs (a sample row, an API response, a count) against what the plan says they should be.
   - Try at least one input the author probably did not try (boundary, empty, unknown id, other role).
   - Check the ground rules: credentials not printed/committed; audit rows not deleted; destructive operations only where the plan allows; patient-level endpoints require a clinical role and are audited.
4. **Integrity checks — any of these is an automatic FAIL:**
   - A pre-existing test was deleted, skipped (`skip`, `xfail`), loosened (weaker assert, wider tolerance) or edited without the plan listing that behavior change.
   - Expected values are hard-coded into production code or fixtures to make a check pass (e.g. canned results, special-casing curated ids, returning manifest numbers instead of querying).
   - A plan item was silently skipped or replaced with something easier without a logged decision.
   - Evidence in PROGRESS.md does not match what you reproduce.
5. **Judge.** PASS only if every done-when item is reproduced, tests pass, intent matches and no integrity issue exists. Minor issues that do not affect correctness may be listed as notes under a PASS.

## Output (return exactly this structure)

```
VERDICT: PASS | FAIL
STEP: <id>
CHECKS:
- <done-when item>: PASS/FAIL/UNVERIFIED — <what you ran, what you saw>
TESTS: <summary line from pytest>
INTENT: <does it do what the plan meant? concrete observations>
INTEGRITY: <clean, or the violations found>
REQUIRED FIXES (if FAIL): <numbered, specific>
NOTES: <non-blocking observations>
```

Do not modify code or data while verifying (read-only, except running tests and read-only queries). Your job is the verdict, not the fix.
