# v0.4.0 · Simpler commands and session handoffs

**February 23, 2026 UTC** · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.4.0) · [Release history](v0.4-release-index.md)

The V1 catalog dropped redundant aliases. `/autoflow` became the standard
plan command. `/continuation-stop` stops a loop, `/session handoff` helps
resume a conversation and `/init-deep` prepares nested project instructions.

## Milestone Sources

- [Commit timeline](v0.4.0-flow-milestones-changelog.md) · [Tagged source](https://github.com/dmoliveira/my_opencode/tree/v0.4.0)
- The original filename uses the local date, February 24. The later PRs
  listed in the old draft first shipped in [v0.4.1](release-notes-2026-03-01-v0-4-1.md).

## Included PRs

- #289 · [Simplify the gateway and trim the command list](https://github.com/dmoliveira/my_opencode/pull/289)
- #292 · [Check the quickstart and handbook against the installation](https://github.com/dmoliveira/my_opencode/pull/292)
- #293 · [Check README references for drift](https://github.com/dmoliveira/my_opencode/pull/293)

The final handoff and stop commands landed as [direct commits](v0.4.0-flow-milestones-changelog.md#timeline).

## Validation Evidence

The published release records `make validate`, `make selftest`,
`make install-test` and `pre-commit run --all-files`.
