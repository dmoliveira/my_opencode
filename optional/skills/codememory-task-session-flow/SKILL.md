---
name: codememory-task-session-flow
description: Use only for explicitly requested Codememory tracking, recovery or closeout.
---

## Goal
Keep meaningful work attached to the right Codememory task and session so another AI can resume safely.

## Use When
- a new meaningful task needs tracking
- a worktree needs a fresh Codememory session
- durable decisions, blockers, or handoff context must be captured
- the task is being resumed or closed out

## Do Not Use When
- the request is trivial and fully answerable without durable execution
- GitHub state alone is enough and no internal handoff value exists
- the task is only about runtime SQLite inspection

## First Steps
Choose one read for this repository:
- Known task: `oc pickup --task <task_id>` (add `--scope dmoliveira/my_opencode` to specify this repository).
- Find work: `oc next --limit 3` includes a queue preview.
- Unsure about the worktree binding: `oc current`.
- Expand only missing detail with `oc resume --scope dmoliveira/my_opencode --task <task_id> --limit 5`.

## Working Rules
- Use one active session per active worktree path.
- Reuse the active session or attach once with `oc add session "<title>" --worktree . --task <task_id> --actor opencode`. New tasks move to `doing` automatically.
- Record only durable blockers, decisions, conventions, and handoff context.
- Update task state when scope or outcome changes materially.
- Close the task and session when the slice outcome is known.

## Evidence / Done
- Active task and session ids are explicit.
- Worktree binding is correct.
- Durable context was recorded when needed.
- Closeout state matches the actual outcome.

## References
- `AGENTS.md`
- `docs/codememory-workflow.md`
- `docs/codememory-conventions.md`
