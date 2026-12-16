# v1.0.0 · A lean workspace for OpenCode V2

**December 16, 2026** · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v1.0.0) · [Milestones](v1.0.0-flow-milestones-changelog.md) · [Release history](../../CHANGELOG.md#published-highlights)

Review a branch, run the checks it needs and carry the result into a fresh chat.
The first native OpenCode V2 profile brings those steps together in four shortcuts.
Add plugins for longer jobs, a task browser or project assets.

> [!IMPORTANT]
> **Upgrading from v0.4.x?** This is a breaking change for linked V1 setups.
> The default config no longer loads the command catalog or the five inline
> agent definitions. All 60 previous command names
> are available in [the optional V1 templates](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/optional/commands.json).
> Review your links and [choose an upgrade path](../upgrade.md) before switching.
> The V1 installer and gateway are for OpenCode 1.x only.

## Added

- **Review a branch.** Use `/check plan` to preview the tests, `/review` for a read-only
  second opinion, then `/check` to run the selected checks. [Review guide](../lean-tools.md#review-a-change)
- **Hand off work.** `/handoff` summarizes the conversation without tools. `/pickup` reads
  the worktree’s saved Codememory task. With the [idea plugin](../ideas.md), use `/idea`
  to capture a thought while the agent works, then browse `/tasks` without a model call.
- **Keep a goal running.** [Persistent mode](../persistent-mode.md) can monitor CI or work
  to a deadline. Set a default across projects with `/permissions global` or override it
  for one session. Eligible GPT models also get an Ultra option.
- **Create files in place.** Ask the [assets plugin](../asset-tools.md) for a Codex image,
  local music, sound effects, macOS speech or JSON. Choose a voice and speaking rate,
  or export a 3D model with Sculta or Blender and preview it locally.
- **Inspect local data.** The [SQLite dashboard](../sqlite-status-dashboard.md) shows
  storage and retention across four stores. [Offline previews](../local-data-lifecycle.md)
  let you inspect a proposed operation before touching a database.
- **Connect more tools.** Choose Google Drive or Miro from the optional MCP entries.
  The V1 tools also add [image workflows](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/image-design-workflow.md) and
  [local KVForge connections](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/command-handbook.md#kvforge-native-connect).

## Changed

- The V2 profile keeps review and validation separate. Check results include the
  selected commands on failure, and you can reopen one failed check from a saved log.
- The V1 wrapper now makes exit digests and gateway event logs opt-in. The [V1 handbook](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/command-handbook.md)
  covers both settings and session snapshots.
- Codememory can show which tasks are ready and reserve a task for one worker.
  The intake planner can propose a task list before saving it.

## Removed

- Removed Firecrawl from the bundled MCP configuration. The legacy plugin helper no longer
  enables `notifier`, `morph` or `worktree`; it can still disable existing entries.

## Fixed

- Sessions can resume after large provider messages and PNG collisions. Corrupt
  indexes are quarantined and ambiguous session updates are rejected.
- The V1 installer now detects OpenCode V2 before changing files. Legacy MCP and
  plugin helpers refuse native V2 layouts.
- Concurrent gateway writers no longer report an unsafe lock token when the
  previous writer has just released its lock.
- Release checks match the requested version, so an older migration cannot block a patch.

## Performance

Batching Git reads cut the median local review preview from **47.6 to 21.7 ms**
in a [50-commit macOS replay](../lean-harness.md#offline-review-replay). This measures
local preparation, excluding model time.

**Try it:** [Set up the V2 profile](../quickstart.md#native-v2-profile), open a changed
checkout and run `/check plan`. It lists the checks without running them.

## Milestone Sources

- [Timeline, comparison boundaries and the seven commits specific to v0.4.22](v1.0.0-flow-milestones-changelog.md)
- [Previous release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.4.22)

## Included PRs

Selected starting points for each workflow:

- #695 · [Session snapshots](https://github.com/dmoliveira/my_opencode/pull/695)
- #717 · [Task leases](https://github.com/dmoliveira/my_opencode/pull/717)
- #760 · [Retention dashboard](https://github.com/dmoliveira/my_opencode/pull/760)
- #826 · [Native V2 profile](https://github.com/dmoliveira/my_opencode/pull/826)
- #832 · [Portable handoffs and batched review](https://github.com/dmoliveira/my_opencode/pull/832)
- #846 · [Persistent goals](https://github.com/dmoliveira/my_opencode/pull/846)
- #891 · [Background ideas](https://github.com/dmoliveira/my_opencode/pull/891)
- #929 · [Task browser](https://github.com/dmoliveira/my_opencode/pull/929)
- #934 · [Global permission defaults](https://github.com/dmoliveira/my_opencode/pull/934)
- #940 · [Assets](https://github.com/dmoliveira/my_opencode/pull/940)
- #943 · [3D exports](https://github.com/dmoliveira/my_opencode/pull/943)
- #948 · [Local voice and speed selection](https://github.com/dmoliveira/my_opencode/pull/948)
- #950 · [Gateway lock handoffs](https://github.com/dmoliveira/my_opencode/pull/950)
- #949 · [Release notes and version checks](https://github.com/dmoliveira/my_opencode/pull/949)

## Validation Evidence

All 12 [pull request checks](https://github.com/dmoliveira/my_opencode/actions/runs/49710589819)
passed. The [release commit](https://github.com/dmoliveira/my_opencode/commit/cb0307d737d90e5583aa07f0146363ba025a06c2)
has the same Git tree as the tested PR head.

- `make release-check VERSION=1.0.0 BREAKING_CHANGE=1` with OpenCode 1.18.18 for the resume check
- `make install-test` with OpenCode 1.18.18
- `npm --prefix plugin/gateway-core run lint` and `pre-commit run --all-files`
