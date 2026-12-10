---
name: run-plan
description: Execute PLAN.md step by step and track it in PROGRESS.md. Use when the user asks to run, continue or resume the plan, or to work through PLAN.md. Reads PROGRESS.md first when resuming; gives every step a "done when" check before starting; retries failures up to 3 different ways, then marks the step blocked and continues with independent steps; resolves ambiguity with the most reversible option and logs why.
---

# run-plan — execute and track PLAN.md

You are executing a written plan. The plan is the contract: do what it says, in its order, and record what happened.

## 0. Resume or start

1. Read `PROGRESS.md` **first** if it exists. It is the source of truth for what is done, in progress, blocked, and which decisions were already made. Never redo a `done` step unless its verification has since failed.
2. Read `PLAN.md` in full. Note the ground rules and the dependency graph.
3. If `PROGRESS.md` does not exist, create it from the template below with every step `todo`.

## 1. Before starting any step

- Make sure the step has a **"done when"** check that a third party could run: a command that exits 0, a file that exists, a count/metric compared to a threshold. If the plan's check is vague, write a concrete one into PROGRESS.md *before* doing the work (tighten, never loosen).
- Confirm its dependencies are `done`. If a dependency is `blocked`, skip to the next step whose dependencies are satisfied.
- Set the step to `in_progress` in PROGRESS.md with a timestamp.

## 2. Doing the step

- Stick to the plan's scope. Work that is not in the plan but turns out to be necessary is allowed only if it is the smallest change that unblocks the step; log it under **Decisions** with the reason.
- Obey the plan's ground rules (credentials, append-only data, destructive operations, test integrity) at all times.
- Prefer commands whose output can be pasted as evidence (counts, exit codes, test summaries).

## 3. On failure

1. Diagnose: read the actual error, reproduce it minimally, identify the cause. Do not guess-and-retry the same thing.
2. Try up to **3 different fixes** (different hypotheses, not the same fix three times). Log each attempt in PROGRESS.md (what, why, result).
3. After 3 failed attempts: mark the step `blocked` with the error, the attempts, and what would unblock it. Continue with steps that do not depend on it.

## 4. On ambiguity

Pick the **most reversible** option (additive over destructive, configurable over hard-coded, new file over rewriting a shared one, keep old data over deleting it). Log under **Decisions**: the question, the options considered, the choice, and why it is the most reversible. Keep going; do not stop to ask unless the plan says the decision belongs to the user.

## 5. Finishing a step

1. Run the step's "done when" check and paste the decisive output (trimmed) under **Evidence**.
2. Invoke the `verify-step` skill for the step — in a fresh subagent when the Agent tool is available, so the work is not graded by its author. Pass it the step number, the plan text for that step, and where the evidence is.
3. Only if verification returns PASS: mark the step `done`. If it returns FAIL, treat its findings as a failure (section 3).

## 6. Wrap-up

When every step is `done` or `blocked`, add a **Summary** to PROGRESS.md: what works, what is blocked and why, known limitations, and anything the user must do. Report that summary to the user.

## PROGRESS.md template

```markdown
# PROGRESS — execution log for PLAN.md
Last updated: <ISO timestamp>

| Step | Status | Done-when check | Verified |
|---|---|---|---|
| 3.1 | todo | <check> | — |

## Step <n> — <title>
- Status: todo | in_progress | done | blocked
- Started / finished: <timestamps>
- Evidence: <commands + trimmed output>
- Attempts (on failure): <1..3>
- Verification: <PASS/FAIL + verifier notes>

## Decisions
| # | Step | Question | Choice | Why (reversibility) |

## Summary
```
