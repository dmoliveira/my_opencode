# v0.4.21 · Stuck-session diagnostics and Pages publishing

**March 11, 2026** · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.4.21) · [Release history](v0.4-release-index.md)

The doctor summary now calls out stalled tools and mismatched parent and
child tasks. Gateway hooks preserve structured output, and task resume
uses the shared decision runtime. CI and GitHub Pages publishing also
received fixes.

## Milestone Sources
- [Session diagnostics](release-notes-2026-03-10-v0-4-20.md) were drafted for v0.4.20 and first released here.
- [Merge timeline](v0.4.21-flow-milestones-changelog.md) · [Full review since v0.4.19](release-notes-2026-03-11-post-v0-4-19-rollup.md)

## Included PRs
- #446 · [Stuck-session diagnostics](https://github.com/dmoliveira/my_opencode/pull/446)
- #449 and #451 · [Structured output across gateway hooks](release-notes-2026-03-10-v0-4-20.md#included-prs)
- #450 and #458 · [Hook controls and orchestration guidance](v0.4.21-flow-milestones-changelog.md)
- #452, #453, #456 and #457 · [Decision routing and continuation](v0.4.21-flow-milestones-changelog.md)
- #454 · [Check readiness after delegated work](https://github.com/dmoliveira/my_opencode/pull/454)
- #459 · [CI and Pages publishing](https://github.com/dmoliveira/my_opencode/pull/459)
- #460 · [Task resume](https://github.com/dmoliveira/my_opencode/pull/460)

## Validation Evidence
- `python3 scripts/release_train_command.py draft --include-milestones --head HEAD --json`
- `python3 scripts/release_note_validation_check.py`
- `python3 scripts/release_note_quality_check.py --json --note docs/plan/release-notes-2026-03-11-v0-4-21.md`
- `npm --prefix plugin/gateway-core run lint`
- `make validate`
