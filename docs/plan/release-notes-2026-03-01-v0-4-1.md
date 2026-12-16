# v0.4.1 · Hotfix postmortems and PR preparation

**March 1, 2026** · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.4.1) · [Release history](v0.4-release-index.md)

The February 24 draft was titled *v0.4.0*. Its two follow-up PRs, #315
and #316, landed after that tag and first shipped in **v0.4.1**. See the
[tag comparison](https://github.com/dmoliveira/my_opencode/compare/v0.4.0...v0.4.1).

## Included PRs

- #300–305 · [Audit reports and language-server checks](release-notes-2026-02-24-governance-lsp.md)
- #308–313 · [Checkpoints, review and recovery](release-notes-2026-02-24-v0-9-claude-flow.md)
- #315 · [Standardized diagnostic reason codes](https://github.com/dmoliveira/my_opencode/pull/315)
- #316 · [Added follow-up commands and exports](https://github.com/dmoliveira/my_opencode/pull/316)

## Highlights

- Generate a hotfix postmortem linked to the incident.
- Prepare a PR and confirm before creating it.
- Save a review checklist with `--write <path>`.
- Export diagnostic codes with `/doctor reason-codes --json`.

## Validation Evidence

- `make validate`
- `make selftest`
- `make install-test`
- `pre-commit run --all-files`

## Milestone Sources

- [Merge timeline](v0.4.1-flow-milestones-changelog.md)
- [Original plans](v1.0-claude-flow-plus-plan.md) · [Follow-ups](v1.1-flow-followups-plan.md)
