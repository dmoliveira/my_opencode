# 🧭 Which version do I need?

[Check your setup](#check-your-setup) · [Choose a path](#choose-a-path) · [Missing a command?](#missing-a-command) · [Release history](../CHANGELOG.md#published-highlights)

**OpenCode V2** is the app. **`my_opencode`** is this repository of
profiles, plugins and scripts. Updating one doesn’t update the other.
For the V2 shortcuts shown in the README, use the repository’s `main`
branch. The April [v0.4.22 release](plan/release-notes-2026-04-18-v0-4-22.md)
predates the lean profile.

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
- **Tags:** a name such as `v0.4.22` identifies a snapshot. No output means
  no local tag points at this commit. It does not tell you which profile
  the app loaded.

## Choose a path

| You have… | Next step |
| --- | --- |
| OpenCode V2 and no existing setup | [Install the lean profile](quickstart.md#native-v2-profile) from `main`. The four shortcuts work without plugins. `/pickup` also needs Codememory. |
| A pinned release and you want to try V2 | Keep the pinned checkout. [Clone `main`](quickstart.md#default-workflow) in a separate directory and run `make lean-v2-config` there to preview the profile. |
| An existing lean V2 installation | [Preview a refresh](quickstart.md#preview-a-workflow-refresh) using the commit you originally installed. Review the staged copy before replacing any files. |
| Custom V2 settings | Render the profile to a separate file and merge the settings you need. Check the [model choices](lean-tools.md#subagent-models) and your project permissions. |
| A V1 installation that uses the gateway | Follow the [V1 guide](quickstart.md#v1-installation). Read the [migration inventory](plan/doing/opencode-v2-migration.md) before switching. V2 does not run the V1 gateway. |

**Verify V2:** run `opencode debug agents --standalone` in a neutral
directory and in your project. Look for `build` and `reviewer`. Then
open OpenCode in this repo and try `/check plan`. It previews the checks
or reports a clean checkout. It doesn’t run tests.

## Missing a command?

| Symptom | Where to look |
| --- | --- |
| `/check` or `/handoff` is missing | Verify the active profile with [the setup checks](quickstart.md#native-v2-profile). Printing JSON alone doesn’t install it. |
| `/review` opens a different workflow | Check for a project override or a V1 command template. [Lean `/review`](lean-tools.md#review-a-change) uses one read-only reviewer. |
| `/tasks` or `/idea` is missing | Enable the [idea plugin](ideas.md#enable). Browsing an existing store needs no model call; capturing a new idea requires GPT-6 Luna. |
| `/persistent` is missing | Enable the [Persistent plugin](persistent-mode.md#enable). It loads separately from the idea plugin. |
| I can’t find an `/assets` command | The [assets plugin](asset-tools.md#enable) adds tools. Ask for a file in plain language, such as “Create a short chime at `audio/success.wav`.” |
| `/pickup` can’t find my previous chat | It reads a **saved task**, not chat history. Use [a handoff](lean-tools.md#hand-off-work) for the conversation or [pick a task ID](codememory-workflow.md#choose-one-read). |

[Compare commands](tooling-quick-ref.md) · [See what changed on main](../CHANGELOG.md#unreleased) · [All guides](index.md)
