# Parallel WT Playbook

Use a dedicated worktree for implementation. The built-in `build` agent can
work directly there. Only use reservations and specialists for explicitly
requested parallel work.

## Prepare the branch

1. Create a dedicated worktree branch for the task from the current root branch.
2. Leave the main project folder on `main`; do not edit task files there.
3. Never `git checkout` or `git switch` the main project folder onto a task branch.
4. Treat linked worktrees as the normal editing surface; only block them when that linked worktree itself is on a protected branch.
## Optional parallel work

The examples below assume the [V1 command templates](command-handbook.md)
and [specialist pack](agents-playbook.md) are installed. Split planned edits
into disjoint paths, then set and confirm reservations:

```text
/reservation set --own-paths "plugin/gateway-core/src/**" --active-paths "plugin/gateway-core/src/**,docs/**" --writer-count 2
/reservation status --json
```

1. Keep at most two concurrent subagents.
2. Choose the specialist needed for the task.
3. Keep a single writer per reserved path.
4. If a delegation is blocked, capture the blocker text and retry with adjusted sequencing.

## Validate

1. Run targeted checks for the change. See the [validation policy](validation-policy.md).
2. For gateway changes, the integration checks include:
   - `npm --prefix plugin/gateway-core run lint`
   - `npm --prefix plugin/gateway-core run test`
   - `make validate`
   - `pre-commit run --all-files`

## Merge and cleanup

1. Open PR with summary + validation evidence.
2. After merge, verify the remote branch was auto-deleted and sync the primary checkout on `main`.
3. If you reserved paths, clear them with `/reservation clear`.
4. Before removing a worktree, verify it has no pending work and move any
   OpenCode sessions that still point to it. See the
   [session handoff procedure](../optional/skills/worktree-delivery-pr/SKILL.md#location-safe-worktree-cleanup).

## Pilot evidence (Wave 2)

- Reservation state set successfully via `scripts/reservation_command.py` and verified with `--json`.
- Gateway hook simulations now confirm same-session fan-out is allowed when delegations are differentiated:
  - mixed subagents in one session without explicit traces are allowed by `subagent-lifecycle-supervisor`
  - `delegation-concurrency-guard` counts mixed subagents separately instead of collapsing them into one session slot
- Live tool-layer fan-out can still block a second concurrent subagent launch with:
  - `Blocked delegation: subagent session ... is already running for explore.`

This means reservation-first parallel worktree flow is operational, gateway runtime guards now better distinguish different delegations, and the remaining live blocker still needs deeper tracing at the task-runner boundary before we can claim a single root cause.
