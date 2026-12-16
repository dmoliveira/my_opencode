# Checkpoints, review and recovery

**February 24, 2026 milestone** · First published in [v0.4.1](release-notes-2026-03-01-v0-4-1.md) · [Release history](v0.4-release-index.md)

The `v0.9` in the filename identifies the workflow plan. The six V1
changes below shipped together in the next stable tag after `v0.4.0`.

## Included PRs

- #308 · [Create and restore checkpoints](https://github.com/dmoliveira/my_opencode/pull/308) with run-ID checks and overwrite confirmation.
- #309 · [Check plans before delegation](https://github.com/dmoliveira/my_opencode/pull/309). `/plan run` requires an objective, scope, acceptance criteria and stop conditions.
- #310 · [Review local work](https://github.com/dmoliveira/my_opencode/pull/310) with `/review local` before opening a PR.
- #311 · [Diagnose a failed run](https://github.com/dmoliveira/my_opencode/pull/311) with `/resume smart`.
- #312 · [Explain a diff](https://github.com/dmoliveira/my_opencode/pull/312) with `/changes explain` to show intent, risk and verification.
- #313 · [Route `/do` and `/ship`](https://github.com/dmoliveira/my_opencode/pull/313) to autopilot and release checks.

## Validation Evidence

- `make validate`
- `make selftest`
- `make install-test`
- `pre-commit run --all-files`

## Milestone Sources

- [Workflow plan](v0.9-claude-flow-upgrades-plan.md) · [Merge timeline](v0.9-claude-flow-milestones-changelog.md)
