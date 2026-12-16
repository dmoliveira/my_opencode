# Plan Execution Validation and Workflow Guide

Run these standalone Python tools from the checkout.

## Sample plan artifact

Use this baseline plan format:

```markdown
---
id: sample-plan-001
title: Sample implementation plan
owner: diego
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

- [ ] 1. Prepare implementation environment
- [ ] 2. Apply code changes
- [ ] 3. Run verification and summarize results
```

## Primary execution workflow

1. Run `python3 scripts/start_work_command.py path/to/plan.md --json`.
2. Verify state with `python3 scripts/start_work_command.py status --json`.
3. Review deviations with `python3 scripts/start_work_command.py deviations --json`.
4. Run `python3 scripts/start_work_command.py doctor --json` before handoff.

## Background workflow on hold

Do not pass `--background` to the plan runner or run queued work
against live state while background artifact ownership and process-signal
safety remain unresolved.
Do not read untrusted jobs with the background manager's `read` or `status <id>`. Use the primary
execution workflow above instead; see `instructions/background_task_model.md`
for the full safety hold.

## Validation failure examples

- Missing frontmatter should fail with `validation_failed` and `missing_frontmatter` violation.
- Out-of-order checklist ordinals should fail with `validation_failed` and `out_of_order_ordinals` violation.
- Non-numbered checklist items should fail with `validation_failed` and `missing_step_ordinal` violation.

## Recovery workflow

When runtime state is inconsistent (for example, multiple steps marked `in_progress`):

1. Run `python3 scripts/start_work_command.py doctor --json` to confirm failure diagnostics.
2. Re-run a valid plan with `python3 scripts/start_work_command.py path/to/plan.md --json`.
3. Re-check with `python3 scripts/start_work_command.py doctor --json`.
4. With other digest and index writers excluded, use `python3 scripts/session_digest.py run --reason manual` for a recap including the `plan_execution` summary.

## Knowledge-assisted workflow

Use published knowledge entries to inform Autoflow plans:

1. Run `python3 scripts/learn_command.py search --status published --json` to retrieve approved guidance.
2. Review `autoflow_guidance` and `rule_injector_candidates` from search output.
3. Apply relevant guidance before `python3 scripts/autoflow_command.py start path/to/plan.md`.
4. After execution, run `python3 scripts/learn_command.py capture --json` to record new outcomes.
