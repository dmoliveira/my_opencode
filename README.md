# [![my_opencode — OpenCode field guide](docs/pages/banner.webp)](https://dmoliveira.github.io/my_opencode/)

[![CI status on main][ci]][checks] [![Latest release][release]][latest] [![MIT license][license]](LICENSE) [![Open the field guide][docs]][guide]

[ci]: https://img.shields.io/github/actions/workflow/status/dmoliveira/my_opencode/ci.yml?branch=main&label=CI&style=flat-square&labelColor=152436&color=b7afff
[checks]: https://github.com/dmoliveira/my_opencode/actions/workflows/ci.yml
[release]: https://img.shields.io/github/v/release/dmoliveira/my_opencode?label=release&style=flat-square&labelColor=152436&color=ffbf89
[latest]: https://github.com/dmoliveira/my_opencode/releases/latest
[license]: https://img.shields.io/badge/license-MIT-8fc9ff?style=flat-square&labelColor=152436
[docs]: https://img.shields.io/badge/docs-guide-6ee7c4?style=flat-square&labelColor=152436
[guide]: https://dmoliveira.github.io/my_opencode/

**A lean OpenCode setup for working across Git branches and sessions.**
The project uses `build` as the default agent. Delegation, memory, plugins and MCP connections are opt-in.

**[🚀 Set up V2](docs/quickstart.md)** · [Upgrade](docs/upgrade.md) · [Commands](https://dmoliveira.github.io/my_opencode/#commands) · [All guides](docs/index.md)

## 🆕 What’s new

- **[On `main`](CHANGELOG.md#unreleased)** — [mix music, effects and narration](docs/asset-tools.md#mixing-a-soundtrack) into one WAV file.
- **[v1.0.0](docs/plan/release-notes-2026-12-16-v1-0-0.md)** — review and hand off changes in OpenCode V2, [capture ideas](docs/ideas.md) or [generate project assets](docs/asset-tools.md).
- **[v0.4.22](docs/plan/release-notes-2026-04-18-v0-4-22.md)** — resumes stalled sessions and reduces false Git warnings.

[Release highlights](CHANGELOG.md#published-highlights) · [Upgrading from v0.4.x?](docs/upgrade.md#from-v04x-to-v100) · [Missing a command?](docs/upgrade.md#missing-a-command)

## ⚡ Your first change

With the [lean V2 profile](profiles/lean-v2.json), type these in OpenCode:

| Command | What happens |
| --- | --- |
| [`/check plan`](docs/lean-tools.md#validate-a-change) | Preview the checks without running them. |
| [`/review`](docs/lean-tools.md#review-a-change) | Ask one read-only reviewer to look for bugs in local edits. |
| [`/check`](docs/lean-tools.md#validate-a-change) | Test branch commits and uncommitted changes. |
| [`/handoff`](docs/lean-tools.md#hand-off-work) | Summarize the chat for the next session, without tools. |
| [`/pickup`](docs/codememory-workflow.md#choose-one-read) | Read the worktree’s task if you use Codememory. |

Prefer the shell? Run `make check-changed` in this repo or [look up a shell equivalent](docs/tooling-quick-ref.md).

## 🧰 Add what you need

- **[Project assets](docs/asset-tools.md)** — ask for Codex images, local 3D models with Sculta or Blender, music, sound effects, spoken cues, mixed soundtracks or JSON data. OpenCode gets a file path it can use in your project.
- **[Ideas and tasks](docs/ideas.md)** — capture work with `/idea`, browse with `/tasks` or fold the [▼ Codememory sidebar](docs/ideas.md#codememory-sidebar). Browsing uses no model calls.
- **[Persistent mode](docs/persistent-mode.md)** — use `/persistent` to finish a goal or monitor CI. Set access for [one session or all projects](docs/persistent-mode.md#session-permissions).
- **[Code navigation](docs/lean-tools.md#on-demand-code-navigation)** — find definitions, callers and tests locally. [Filter large logs](docs/lean-tools.md#filter-large-command-results) or [check context use](docs/lean-tools.md#context-pressure-and-cache-reuse).
- **[Visible jobs](docs/parallel-wt-playbook.md#visible-jobs)** — `scripts/lean_panes.sh` shows CLI exits and worker activity for a named tmux session.

## 🛠️ Contributing

Edit in a [task worktree](docs/parallel-wt-playbook.md#prepare-the-branch) and keep the primary checkout on `main`.

[Local checks](docs/tooling-quick-ref.md#local-checks) · [Validation policy](docs/validation-policy.md) · [Performance measurements](docs/lean-harness.md)

<details>
<summary><strong>Maintaining an OpenCode V1 installation?</strong></summary>

Start with [V1 setup](docs/quickstart.md#v1-installation) and the
[safety holds](docs/quickstart.md#safety-holds-for-optional-tools).
The V1 gateway does not protect V2 sessions.

- `plugin/gateway-core/` — [gateway settings](docs/quickstart.md#v1-gateway-settings) and tracked build.
- `scripts/mcp_command.py` — legacy MCP controls in the [V1 handbook](docs/command-handbook.md).
- `scripts/tui_config.py` — optional [execution sidebar](docs/execution-status-sidebar.md).
- The [specialist pack](docs/agents-playbook.md) includes `tasker`, `strategic-planner`, `ambiguity-analyst` and `plan-critic`.

</details>

[Shared instructions](https://github.com/dmoliveira/agents.md) · [Latest release][latest] · [Support the project](https://buy.stripe.com/8x200i8bSgVe3Vl3g8bfO00)
