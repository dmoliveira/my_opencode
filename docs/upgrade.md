# Upgrade to OpenCode V2

[Check your setup](#check-your-setup) · [Choose a path](#choose-a-path) · [Missing a command?](#missing-a-command) · [Release history](../CHANGELOG.md#published-highlights)

**[v2.0.0](plan/release-notes-2026-12-17-v2-0-0.md) and `main` require OpenCode 2.x.**
The app and this repository have separate versions. The repository tag
[v1.0.0](plan/release-notes-2026-12-16-v1-0-0.md) introduced the native V2
profile and was the last snapshot with OpenCode 1.x support.

## Check your setup

Run these in a shell in your `my_opencode` checkout. They don’t change files.

```sh
opencode --version
git status --short --branch
git tag --points-at HEAD
```

- **First line:** the OpenCode CLI version. `2.x` uses the V2 instructions.
- **Branch:** `main` follows development. A detached checkout may be pinned
  to a release. Check for local edits before updating.
- **Tags:** a name such as `v1.0.0` identifies a snapshot. No output means
  no local tag points at this commit. It does not tell you which profile
  the app loaded.

## Choose a path

| You have… | Next step |
| --- | --- |
| OpenCode V2 and no existing setup | [Install the lean profile](quickstart.md#native-v2-profile) from `main`. The four shortcuts work without plugins. `/pickup` also needs Codememory. |
| An older pinned release and you want to try V2 | [Clone `main`](quickstart.md#default-workflow) in a separate directory and run `make lean-v2-config` there to preview the profile. |
| An existing lean V2 installation | [Preview a refresh](quickstart.md#preview-a-workflow-refresh) using the commit you originally installed. Review the staged copy before replacing any files. |
| Custom V2 settings | Compare with [opencode.json](../opencode.json) and merge the settings you need. Check the [model choices](lean-tools.md#subagent-models) and project permissions. |
| A linked OpenCode 1.x installation | [Prepare the switch](#from-v04x-to-v100) before updating any linked files. |
| Standalone Python scripts | [Move tool settings](#if-you-use-the-python-tools) before the next write. |

Already using V2 from `v1.0.0`? Run `make lean-refresh BASE=cb0307d7`
to preview the workflow changes. The refresh understands the earlier split profile.
The staged profile includes [music composition and rendering](studio-skills.md#compose-and-render-a-loop).
For the other [Studio skills](studio-skills.md#enable), point the project's
`skills` array at the group you want in your updated checkout.

**Verify V2:** run `opencode debug agents --standalone` in a neutral
directory and in your project. Look for `build` and `reviewer`. Then
open OpenCode in this repo and try `/check plan`. It previews the checks
or reports a clean checkout. It doesn’t run tests.

## From v0.4.x to v1.0.0

The [v1.0.0 tag](https://github.com/dmoliveira/my_opencode/tree/v1.0.0) kept
the old command catalog as an option. v2.0.0 removed the V1 installer, gateway,
sidebar, agent pack, templates and session repair tools.

1. Inspect `~/.config/opencode/my_opencode` and `~/.config/opencode/opencode.json`.
   Back up your settings **and the link targets**. Keep the old checkout pinned
   if it still serves a 1.x installation.
2. Install OpenCode 2.x and try `make install-test` in a separate checkout of
   `main`. Review permissions, model choices and provider environment variables.
3. For a new home, follow the [quickstart](quickstart.md#native-v2-profile).
   For a customized home, merge manually. Retire links to the gateway build,
   sidebar and specialist agents before switching. The experimental V2 adapters
   are opt-in and do not replace the old gateway's protections.

## If you use the Python tools

Move tool settings such as `quality` or `rules` out of your OpenCode profile
and into [standalone settings](command-handbook.md#standalone-settings).
If `OPENCODE_CONFIG_PATH` points to the native profile, unset it. Check the
destination with `make quality-status` before your next edit.

Remove `--hook` and `--run-post` from [digest jobs](command-handbook.md#session-digests).
Run follow-up steps after the digest succeeds. The standalone background manager
can print completion notices to stderr with `MY_OPENCODE_BG_NOTIFICATIONS_ENABLED=1`.
See [background restrictions](command-handbook.md#background-restrictions).

## Missing a command?

**Profile shortcuts**

- **No `/check` or `/handoff`?** [Verify the active profile](quickstart.md#native-v2-profile).
  Printing JSON alone doesn’t install it.
- **Different `/review`?** Check for a [project override](https://opencode.ai/docs/config/#locations)
  or V1 template. [Lean `/review`](lean-tools.md#review-a-change) needs `~/.local/bin/opencode-review`.
- **No `/pickup` result?** Check that `oc` is installed and the worktree has
  [a task in the selected store](codememory-workflow.md#repository-scope-and-storage).
- **Wrong chat in `/pickup`?** It reads a saved task. Use [a handoff](lean-tools.md#hand-off-work)
  for the conversation or [pick a task ID](codememory-workflow.md#choose-one-read).

**Optional plugins**

- **No `/tasks` or `/idea`?** Enable the [idea plugin](ideas.md#enable). Browsing an
  existing store needs no model call. Capturing a new idea requires GPT-6 Luna.
- **No `/persistent`?** Enable the [Persistent plugin](persistent-mode.md#enable).
  It loads separately from the idea plugin.
- **Looking for `/assets`?** The [assets plugin](asset-tools.md#enable) adds tools.
  Ask for a file in plain language: “Create a short chime at `audio/success.wav`.”

[Compare commands](tooling-quick-ref.md) · [Release highlights](../CHANGELOG.md#published-highlights) · [All guides](index.md)
