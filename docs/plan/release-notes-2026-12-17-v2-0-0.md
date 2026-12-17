# v2.0.0 · Studio skills for games, science and delivery

[GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v2.0.0) · [Milestones](v2.0.0-flow-milestones-changelog.md) · [Release history](../../CHANGELOG.md#published-highlights)

Check whether a game matches its concept, a simulation agrees with a reference
or a release works on the public site. Six optional skills bring those checks
into OpenCode. Enable just the pair your project needs.

> [!IMPORTANT]
> **Breaking change: OpenCode 2.x is required.** If a linked checkout still
> serves OpenCode 1.x, keep it at v1.0.0 and [prepare the switch](../upgrade.md).
> Existing V2 users can [preview a refresh](../quickstart.md#preview-a-workflow-refresh).
> Standalone Python settings now live in `my_opencode.json` or `my_opencode.jsonc`.

## Added

- **Games:** compare a reference with a playable frame using `@game-art-direction`
  and the local WebP helper. Use `@game-playtest` to reproduce handling,
  animation, sound or frame-time problems with the same inputs.
- **Science:** `@scientific-validation` checks the calculation and the
  displayed reading. `@benchmark-study` compares correctness, time and
  memory on matched workloads.
- **Delivery:** `@review-to-regression` turns QA feedback into repeatable
  checks. `@pages-release-proof` verifies the revision and the changed
  behaviour on the deployed site.
- **Project assets:** [preview a 3D model](../asset-tools.md#preview-a-model-from-several-angles)
  from six angles, render transparent sprites with Blender, and
  [mix local WAV tracks](../asset-tools.md#mixing-a-soundtrack) with repeats,
  gain and relative start times.

**Try it:** [Enable a skill group](../studio-skills.md#enable) in a project.
For example, ask `@game-playtest` to reproduce a rollover at full throttle
and check that the fix preserves steering.

## Changed

- The four native shortcuts and provider settings share one [profile](../../opencode.json).
  The Studio catalog stays outside the default prompt.
- Targeted Python checks follow more package imports and CLI consumers.
  Review previews show both sides of more edits within the same output budget.

## Removed

- The OpenCode 1.x installer, specialist agents, command templates, gateway
  plugin, sidebar and legacy session repair tools. [Migration steps](../upgrade.md#from-v04x-to-v100)

## Fixed

- Persistent mode respects stop and pause requests while background work runs
  and retains evidence of completed steps across context compaction.
- Concurrent idea submissions respect inbox limits. Manual pending pages
  skip an unnecessary wait for Persistent mode.
- The asset plugin rejects unsupported image arguments before generation
  and checks PNG integrity before publishing files.

## Milestone Sources

- [Timeline and commit ranges](v2.0.0-flow-milestones-changelog.md)
- [All 224 commits since v1.0.0](https://github.com/dmoliveira/my_opencode/compare/v1.0.0...v2.0.0)
- [Previous release](https://github.com/dmoliveira/my_opencode/releases/tag/v1.0.0)

## Included PRs

Selected starting points for each workflow:

- #951 · [Mix local audio](https://github.com/dmoliveira/my_opencode/pull/951)
- #954 · [Render multiple views](https://github.com/dmoliveira/my_opencode/pull/954)
- #958 · [Require OpenCode V2](https://github.com/dmoliveira/my_opencode/pull/958)
- #961 · [Render transparent sprites](https://github.com/dmoliveira/my_opencode/pull/961)
- #983 · [Separate Python settings](https://github.com/dmoliveira/my_opencode/pull/983)
- #993 · [Sequence audio](https://github.com/dmoliveira/my_opencode/pull/993)
- #999 · [Frame Blender models](https://github.com/dmoliveira/my_opencode/pull/999)
- #1000 · [Update transitive dependencies](https://github.com/dmoliveira/my_opencode/pull/1000)
- #1005 · [Find clients of Python packages](https://github.com/dmoliveira/my_opencode/pull/1005)
- #1014 · [Handle simultaneous idea submissions](https://github.com/dmoliveira/my_opencode/pull/1014)
- #1015 · [Keep evidence across compaction](https://github.com/dmoliveira/my_opencode/pull/1015)
- #1024 · [Respect stop requests](https://github.com/dmoliveira/my_opencode/pull/1024)
- #1045 · [Open manual idea pages sooner](https://github.com/dmoliveira/my_opencode/pull/1045)
- #1046 · [Studio skills and live prompt checks](https://github.com/dmoliveira/my_opencode/pull/1046)
- #1047 · [Release packaging](https://github.com/dmoliveira/my_opencode/pull/1047)

## Validation Evidence

- `make release-check VERSION=2.0.0 BREAKING_CHANGE=1` passed, including
  1,038 tests (5 skipped), selftest and the isolated OpenCode 2.5.1 install.
  The [release build](https://github.com/dmoliveira/my_opencode/actions/runs/50164105110)
  passed on the [tagged merge](https://github.com/dmoliveira/my_opencode/commit/6c74a4594e6bbdeec3d32a0c3cefa58267f9e434).
- All 18 checks on [#1046](https://github.com/dmoliveira/my_opencode/pull/1046/checks)
  passed. The merge at `2a15fb7f` has the same tree as the tested head.
- `python3 tests/benchmark_lean_prompt.py --studio` on OpenCode 2.5.1:
  zero Studio skills by default, two per group, six together. All six
  loaded on demand with a loopback provider. This checks discovery and
  loading, not model quality.
- The comparison helper produced a two-row WebP and refused to overwrite it.
  Chrome displayed six Studio entries and found the benchmark skill at
  375 and 1366 pixels.
- `make check-changed` and `npm --prefix plugin/gateway-core run lint` passed.
