# v0.4.20 · Session diagnostics draft

**Unpublished · March 10, 2026.** This work shipped in
[v0.4.21](release-notes-2026-03-11-v0-4-21.md). There is no v0.4.20 tag.

## Milestone Sources
- [Timeline](v0.4.20-flow-milestones-changelog.md) · [Release history](v0.4-release-index.md)

## Included PRs
- #446 · [Stuck sessions in the doctor summary](https://github.com/dmoliveira/my_opencode/pull/446)
- #449 · [Structured output for gating hooks](https://github.com/dmoliveira/my_opencode/pull/449)
- #451 · [Structured output for other hooks](https://github.com/dmoliveira/my_opencode/pull/451)
- #454 · [End-to-end check for delegated PR readiness](https://github.com/dmoliveira/my_opencode/pull/454)

## Validation Evidence
- `npm --prefix plugin/gateway-core run lint`
- `python3 -m py_compile scripts/session_command.py scripts/doctor_command.py scripts/selftest.py`
- Custom `/session doctor --json` pass path with missing runtime DB returned `PASS`
- Custom `/session doctor --json` fail path with temp SQLite runtime DB returned `FAIL` with stuck findings for parent/child mismatch and stale running `question`
- Custom `/doctor run --json` path surfaced the session health problem summary
- `CI=true node --test plugin/gateway-core/test/delegated-pr-readiness.integration.test.mjs`
