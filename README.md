# [![my_opencode — OpenCode V2 field guide](docs/pages/banner.webp)](https://dmoliveira.github.io/my_opencode/)

[![CI status on main][ci]][checks] [![Latest release][release]][latest] [![MIT license][license]](LICENSE) [![Open the field guide][docs]][guide]

[ci]: https://img.shields.io/github/actions/workflow/status/dmoliveira/my_opencode/ci.yml?branch=main&label=CI&style=flat-square&labelColor=152436&color=b7afff
[checks]: https://github.com/dmoliveira/my_opencode/actions/workflows/ci.yml
[release]: https://img.shields.io/github/v/release/dmoliveira/my_opencode?label=release&style=flat-square&labelColor=152436&color=ffbf89
[latest]: https://github.com/dmoliveira/my_opencode/releases/latest
[license]: https://img.shields.io/badge/license-MIT-8fc9ff?style=flat-square&labelColor=152436
[docs]: https://img.shields.io/badge/docs-guide-6ee7c4?style=flat-square&labelColor=152436
[guide]: https://dmoliveira.github.io/my_opencode/

**One [native profile](opencode.json) for OpenCode 2.x.** Start with the built-in
`build` agent and four shortcuts. The global install includes two
[music skills](docs/studio-skills.md#compose-and-render-a-loop) for editable
MIDI and sampled stereo soundtracks. Memory, plugins and MCP connections are opt-in.

**[🚀 Set up V2](docs/quickstart.md)** · [Upgrade](docs/upgrade.md) · [Commands](https://dmoliveira.github.io/my_opencode/#commands) · [All guides](docs/index.md)

## ⚡ Your first change

After [setup](docs/quickstart.md#native-v2-profile), type `/check plan` in OpenCode
to preview the checks for your branch without running them.

| Shortcut | What happens |
| --- | --- |
| [`/review`](docs/lean-tools.md#review-a-change) | Ask one read-only reviewer to look for bugs in local edits. |
| [`/check`](docs/lean-tools.md#validate-a-change) | Test branch commits and uncommitted changes. |
| [`/handoff`](docs/lean-tools.md#hand-off-work) | Summarize this chat for the next session. |
| [`/pickup`](docs/codememory-workflow.md#choose-one-read) | Read the worktree’s saved task. Requires the Codememory CLI. |

[Shortcut options](docs/command-handbook.md) · [Shell equivalents](docs/tooling-quick-ref.md) · [Missing a command?](docs/upgrade.md#missing-a-command)

## Optional tools

- [Ideas and tasks](docs/ideas.md) — capture a request with `/idea` or browse `/tasks` without a model call.
- [Persistent mode](docs/persistent-mode.md) — use `/persistent` to work toward a goal or monitor CI.
- [Project assets](docs/asset-tools.md) — ask for images, audio, 3D models or JSON files in plain language.
- [Studio skills](docs/studio-skills.md) — compare a game to its art, validate a scientific result or verify a live release. Enable one pair or all six.

## 🆕 What’s new

- **[v2.0.0](docs/plan/release-notes-2026-12-17-v2-0-0.md)** — six optional [Studio skills](https://dmoliveira.github.io/my_opencode/#studio-skills), 3D previews and soundtrack mixing. Requires OpenCode 2.x. [Upgrade guide](docs/upgrade.md)
- **[v1.0.0](docs/plan/release-notes-2026-12-16-v1-0-0.md)** — the first repository release with the native V2 profile and the last with OpenCode 1.x support. [Check linked installations before updating](docs/upgrade.md#from-v04x-to-v100).

## Contributing

Start in a [task worktree](docs/parallel-wt-playbook.md#prepare-the-branch), run
[`make check-changed`](docs/tooling-quick-ref.md#local-checks) and follow the [PR guide](CONTRIBUTING.md).

[Shared instructions](https://github.com/dmoliveira/agents.md) · [Release history](CHANGELOG.md#published-highlights) · [Support the project](https://buy.stripe.com/8x200i8bSgVe3Vl3g8bfO00)
