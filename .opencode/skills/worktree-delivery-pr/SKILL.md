---
name: worktree-delivery-pr
description: Use when worktree setup, branch freshness, push, PR creation, checks, merge, or cleanup flow is needed for end-to-end delivery.
---

## Goal
Run the smallest safe worktree-to-PR delivery flow with clear validation and cleanup.

## Use When
- the user wants end-to-end delivery
- the user asks to implement, fix, or improve something without an explicit `local-only`, `no-push`, or `no-PR` boundary
- a new task needs a dedicated worktree branch
- the task includes push, PR, checks, merge, or cleanup work
- branch freshness or PR guardrails are part of the work

## Do Not Use When
- the task is planning-only
- the request explicitly selects `local-only`, `no-push`, or `no-PR`
- protected `main` inspection alone answers the question

## First Steps
- `git fetch --all --prune --quiet`
- Create a dedicated worktree branch from current `origin/main`.
- Attach a Codememory task and session to that worktree.
- Check open PR state before creating a new PR.

## Working Rules
- Keep `main` as sync/merge only; do implementation in the task worktree.
- Treat clear implementation, fix, and improvement requests as Delivery by default; explicit local-only boundaries select the Implementation lane.
- Validate the current diff before commit, then keep commit and push separate.
- Re-check branch freshness before PR create or merge.
- Prefer automation-safe `gh` usage and structured status output.
- Before deleting a task worktree, complete the location-safe session handoff below; then sync local `main`.

## Location-safe worktree cleanup
- OpenCode 2.4.2 can leave sessions pointed at a managed worktree after it is removed. Later requests may fail with `Location not found`, while snapshot capture logs `ENOENT`. Do not assume worktree removal also relocates session history.
- Before removing a worktree, identify the task's root OpenCode session and its subagents. If any still target that worktree, move the root session to the existing canonical checkout while the worktree still exists.
- In this OpenCode harness, use the native session-move capability (`tools.opencode.session.move`) for the root session. Wait for the move to complete at a safe boundary, then verify the destination exists and the root and its subagents are no longer located inside the worktree. OpenCode V2 2.4.2+ also moves the session's subagents with the parent.
- If the move is unavailable, fails, or cannot be verified—or if any affected session remains pointed at the worktree—retain the worktree and report a cleanup blocker. Never delete an active session's location.
- To recover an already-orphaned session, move it through OpenCode's native session-move UI/API to the existing canonical checkout; do not recreate an empty directory or edit the runtime database.

## Evidence / Done
- Worktree branch and Codememory session are explicit.
- Validation for the delivered diff is recorded.
- PR URL, checks state, and merge outcome are captured.
- Merged worktree cleanup and local `main` sync are complete.

## References
- `AGENTS.md`
- `docs/github-cli.md`
- `docs/validation-policy.md`
- `docs/parallel-wt-playbook.md`
- `docs/orchestration-advanced.md`
