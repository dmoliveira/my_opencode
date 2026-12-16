# v0.4.22 · Session recovery and fewer false alarms

**April 18, 2026** · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.4.22) · [Source at this tag](https://github.com/dmoliveira/my_opencode/tree/v0.4.22) · [Release history](v0.4-release-index.md)

This release helps stalled conversations resume. It also reduces false
alarms when coordinating work on protected branches or retrying a reviewed
dependency change. Self-tests now restore local configuration and the docs
summary so release checks can finish with a clean checkout.

Looking for `/check` or `/handoff`? The [lean V2 profile](../quickstart.md#native-v2-profile)
first shipped in [v1.0.0](release-notes-2026-12-16-v1-0-0.md).

## Milestone Sources

- [Timeline and commits](v0.4.22-flow-milestones-changelog.md)
- [Original notes at v0.4.22](https://github.com/dmoliveira/my_opencode/blob/v0.4.22/docs/plan/release-notes-2026-04-18-v0-4-22.md)

## Included PRs

- #507 · [OX prompts and automatic slash-command suggestions](https://github.com/dmoliveira/my_opencode/pull/507)
- #508 · [Browser readiness guidance](https://github.com/dmoliveira/my_opencode/pull/508)
- #510 · [Conversation recovery and guard fixes](https://github.com/dmoliveira/my_opencode/pull/510) (included in the tag; the PR closed without merging into `main`)

## Validation Evidence

The [original notes](https://github.com/dmoliveira/my_opencode/blob/v0.4.22/docs/plan/release-notes-2026-04-18-v0-4-22.md)
record these checks for the tagged code:

- `make validate`, `python3 scripts/selftest.py` and `make install-test`
- `npm --prefix plugin/gateway-core run lint` and `npm --prefix plugin/gateway-core run build`
- Node tests for session recovery, workflow conformance, dependency risk and todo continuation
- `make release-check VERSION=0.4.22`
