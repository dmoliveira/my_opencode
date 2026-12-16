# 🌿 Worktrees and visible jobs

[Start a branch](#prepare-the-branch) · [Inspect tmux panes](#visible-jobs) · [Parallel writers](#explicit-v2-parallel-work) · [Cleanup](#merge-and-cleanup)

Use a dedicated worktree for implementation. The built-in `build` agent can
work directly there. Only use reservations and specialists for explicitly
requested parallel work.

## Prepare the branch

A worktree is a separate directory with its own checked-out branch. From
the primary checkout on `main`, pick a new branch and directory, for example:

```sh
git worktree add -b docs/setup ../my_opencode-setup HEAD
cd ../my_opencode-setup
git status --short --branch
```

Check that the new directory shows `docs/setup`. Edit there. Keep the
primary checkout on `main` for inspection and sync. A linked worktree is
an ordinary editing location unless its own branch is protected.

## Visible jobs

For a long check, use [background shell](https://opencode.ai/docs/tools/#shell)
and continue independent work. OpenCode V2 notifies the parent on completion.
Use tmux for a live terminal or reconnecting. For example:

> Run the integration tests in a visible pane while you review the docs.
> Give me the attach command and verify the result when you're done.

Follow the shared [CLI recipe](https://github.com/dmoliveira/agents.md/blob/main/docs/cli-panes.md)
or, for requested parallel AI work, the [worker guide](https://github.com/dmoliveira/agents.md/blob/main/docs/opencode-panes.md).
Resolve both beside the real `AGENTS.md`. Record the full `ai-oc-<task>-<run>`
name and stable `%pane` IDs. Use the exact name from the launch receipt:

```sh
scripts/lean_panes.sh ai-oc-41-42-b19f358a
```

```text
ai-oc-41-42-b19f358a
%7 worker-41-parser view-pid=932 task_23 ses_example running
%8 cli-tests exit=7 task_24
```

This reads one to eight panes tagged `@oc_task=cli-…` or `worker-…` on
the current tmux server. `@oc_task_id` is optional; reuse an existing
[Codememory task](codememory-workflow.md#start-and-finish-tracked-work).
The command reads no screen contents or tracker records. Check once at a
milestone. Its exit code describes the snapshot, not the tests.

- **CLI:** `pid` means live; `exit` or `signal` describes the retained
  process. Confirm the expected output. Use the CLI's own control interface.
- **Worker:** `view-` describes the terminal only. One `GET /api/session/active`
  on the shared V2 service checks all tagged `@oc_session` IDs. `not-active`
  does not establish success. For `unknown`, check the service, `jq` and
  GNU `timeout` or `gtimeout`.
  Verify the session, worktree, outstanding input and result before acting.
  Steer by `ses_…`, never by typing into a pane.

For the timing and model costs behind these defaults, see the
[local comparison](lean-harness.md#overlapping-waits).

## Explicit V2 parallel work

Keep routine tasks in the parent. For a requested split, identify two
independent deliverables. Readers can share a checkout. Give each writer
a separate, clean task branch at the parent's HEAD. Reserve integration,
shared docs, CI and config for the parent. Serialize overlapping work.

From the parent Git root, with two existing writer worktrees:

```sh
shared=$(python3 -c 'from pathlib import Path; print(Path("AGENTS.md").resolve(strict=True).parent)')
python3 "$shared/scripts/check_lanes.py" --lane ../worker-a src/parser --lane ../worker-b tests/parser --shared docs Makefile .github
```

Pass the base SHA, owned paths, objective and acceptance check to each
requested host CLI in its own cwd. Require one short [handoff](codememory-workflow.md)
per worker. No nested delegation. Reuse a worker for a scoped follow-up.
After completion, repeat the same command with `--verify <full-base-sha>`.
This checks ancestry and the committed, staged, unstaged and non-ignored
new paths. It cannot prevent writes, see ignored files or detect reverted
intermediate edits. The V1 gateway does not enforce V2 ownership.

Inspect both diffs, reconcile unexpected changes and integrate once in
the parent. Run `make check-changed` there. Use a focused review only for
risks or unresolved questions. For a disposable comparison, see the
[paired CLI benchmark](lean-harness.md#paired-flow-benchmark).

## Optional V1 parallel work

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
