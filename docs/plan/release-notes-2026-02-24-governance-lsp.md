# Audit reports and language-server checks

**February 24, 2026 milestone** · First published in [v0.4.1](release-notes-2026-03-01-v0-4-1.md) · [Release history](v0.4-release-index.md)

V1 operators could inspect why an operation was allowed and check whether
a language server supported an edit before attempting it.

## Included PRs

### Audit and authorization

- #300 · [Record an audit trail](https://github.com/dmoliveira/my_opencode/pull/300)
- #301 · [Add authorization profiles for risky operations](https://github.com/dmoliveira/my_opencode/pull/301)
- #302 · [Report trends with `/audit report --days <n>`](https://github.com/dmoliveira/my_opencode/pull/302)

### Language servers

- #303 · [Test capability diagnostics](https://github.com/dmoliveira/my_opencode/pull/303)
- #304 · [Check resource operations during renames](https://github.com/dmoliveira/my_opencode/pull/304)
- #305 · [Test diagnostic and code-action response formats](https://github.com/dmoliveira/my_opencode/pull/305)

## Validation Evidence

- `make validate`
- `make selftest`
- `make install-test`
- `pre-commit run --all-files`

## Milestone Sources

- [Audit timeline](governance-milestones-changelog.md) · [Language-server timeline](lsp-milestones-changelog.md)
