# Coordinate parallel work in OpenCode V2

Use `build` directly for ordinary work. For an explicitly requested split,
follow the [worktree playbook](parallel-wt-playbook.md#explicit-v2-parallel-work)
and the [shared worker guide](https://github.com/dmoliveira/agents.md/blob/main/docs/opencode-panes.md).
The profile does not enforce a worker limit through a gateway.

## Before starting

1. Identify independent results. Keep shared files and final integration with the parent.
2. Give each writer a clean worktree and an exclusive set of paths. Readers can share a checkout.
3. Send the objective, base SHA, owned paths, acceptance criteria and checks.
   Sequence dependent edits instead of assigning overlapping files.

## Bring the results together

Ask for changed paths, decisions, check results and remaining blockers.
Use a [short handoff](lean-tools.md#hand-off-work) for each worker. Verify
the worktrees against the original base, inspect the diffs and integrate once.
Run [`make check-changed`](lean-tools.md#validate-a-change) on the combined branch,
then [verify the PR](lean-tools.md#verify-a-pull-request).
