# my_opencode 🚀

![CI](https://img.shields.io/github/actions/workflow/status/dmoliveira/my_opencode/ci.yml?branch=main&label=CI)
![Latest Release](https://img.shields.io/github/v/release/dmoliveira/my_opencode?label=latest%20release)
![License](https://img.shields.io/github/license/dmoliveira/my_opencode)

The repo uses `build` as the default agent. Work directly, with no automatic
delegation, memory injection, retries, MCP connections or sidebar. OpenCode
discovers the project's `AGENTS.md` and shared `.agents/skills` normally.

## Start here

- **OpenCode V2:** [set up the lean profile](docs/quickstart.md#native-v2-profile)
  for `/review` (read-only), `/check`, `/handoff` and `/pickup`.
  In the terminal, use `/btw <question>` for a side question or `/fork`
  to branch from an earlier message.
  `make lean-v2-config` prints native JSON. For an existing setup,
  [preview a workflow refresh](docs/quickstart.md#preview-a-workflow-refresh)
  in a separate home. The V1 gateway cannot protect V2 sessions.
- **OpenCode V1:** follow the [quickstart](docs/quickstart.md) for a managed
  installation or a linked checkout. The tracked gateway build supplies the
  tool, secret, dependency and worktree guards. The default hook set excludes
  automatic continuation, prompt injection, delegation advice and retries.
- **Upgrading:** existing global agents, commands, plugins and settings can
  still load alongside the project. Check where `~/.config/opencode/my_opencode`
  points before updating; it may be a separate checkout.

Before editing, use a dedicated Git worktree on a task branch. Keep the primary
checkout on `main` for inspection and sync. See the [worktree guide](docs/parallel-wt-playbook.md).

## Optional tools

- [Async ideas](docs/ideas.md) — `/idea [p0–p3] <text>` uses GPT-6 Luna
  to create or match Codememory tasks while the main session keeps working.
  New ideas default to P2. Check `/idea pending` for blockers and retries,
  or `/idea pickup` to send one ready idea to an idle session.
- [Task browser](docs/ideas.md#browse-tasks) — `/tasks` shows open work in the
  repo. Click [▼ Codememory](docs/ideas.md#codememory-sidebar) to fold the
  task and idea counts. Try `/tasks ideas`, `/tasks session all` or
  `/tasks closed` without a model call.
- [Persistent mode](docs/persistent-mode.md) — use `/persistent` in OpenCode V2
  for continuous improvement, a finite goal or monitoring. Pick 4h, 12h, 24h, 48h or 7d.
  Use `/permissions` for one session or `/permissions global` to save a
  default for all projects, with or without a goal.
- [Codememory](docs/codememory-workflow.md) — `/pickup` shows the current
  binding. Use `/pickup next`, `/pickup task_123` or `/pickup session_123`
  for one other read. `/handoff` uses the chat; `/handoff task_123` adds task context.
- [Historical review pilot](docs/quickstart.md#historical-review-pilot) — opt in
  to `/eval` in this checkout to compare bug detection, noise and review cost.
- [Code navigation](docs/quickstart.md#on-demand-code-navigation) — `make code-context`
  for an outline, `make code-context MODE=symbol QUERY=changed_files` for
  references or `python3 scripts/code_context.py show scripts/selftest.py run_script run_script_layered`
  for related definitions under one output budget.
- [Output views](docs/quickstart.md#filter-large-command-results) and
  [parallel writer checks](docs/parallel-wt-playbook.md#explicit-v2-parallel-work)
  use the shared checkout. `make integration-check` reports missing options.
- [Visible jobs](docs/parallel-wt-playbook.md#visible-jobs) — `scripts/lean_panes.sh ai-oc-41-42-b19f358a`
  shows CLI exits, task IDs and worker activity for one named tmux session.
- `optional/commands.json` — legacy V1 template reference for the
  [command handbook](docs/command-handbook.md). Run the Python backends
  directly for deterministic output without a model turn.
- `optional/skills/` — reference material outside automatic skill discovery.
- `agent/` — optional V1 [specialist pack](docs/agents-playbook.md), including
  `tasker`, `strategic-planner`, `ambiguity-analyst` and `plan-critic`.
- `scripts/mcp_command.py` — legacy MCP configuration. All servers, including
  Google Drive, start disabled. See [MCP controls](docs/command-handbook.md).
- `plugin/gateway-core/` — V1 gateway source, checked-in distribution and tests.
- `scripts/tui_config.py` — opt-in [V1 sidebar](docs/execution-status-sidebar.md).

**Safety holds:** read the [quickstart](docs/quickstart.md) before using
background jobs, live diagnostics, digest writers, ast-grep or Playwright CLI
installation. Preserve their existing state.

## Checks

Use `make check-changed` for local iteration. It compares against the merge
base with local `origin/main`, then `main`, then `HEAD`. Set `CHECK_BASE=HEAD`
for just staged, unstaged and untracked changes (`/check local`). Preview
with `/check plan` or `/check local plan`. Targeted Python checks follow
direct and indirect imports to affected tests. CI runs the full suite.

`make validate-static` checks Python syntax, script reachability, configuration
and documentation. `make validate` runs those checks before the test suite.

`make context BRIEF=1 CACHE=1` checks compaction headroom, checkpoint cost
and uncached growth in one V2 service read. Use `BRIEF=1` alone for pressure
or `CACHE=1` alone for individual peaks. `TOTALS=1` shows prompt use across
compactions, by itself or alongside either view. `make context` also checks configuration.
`make integration-check` checks shared links and `oc`. `make benchmark` compares
workflows on a temporary database. All three run without a model request.

Full local checks:

```sh
make validate
make selftest
npm --prefix plugin/gateway-core ci --ignore-scripts --no-audit --no-fund
npm --prefix plugin/gateway-core run lint
npm --prefix plugin/gateway-core test
```

The gateway test command rebuilds `dist/`. Include the matching output when
changing TypeScript. `make validate` uses local checks; set
`MY_OPENCODE_CHECK_PR_METADATA=1` to include the optional GitHub metadata check.

[Docs hub](docs/index.md) · [Shared playbook](https://github.com/dmoliveira/agents.md) · [Support](https://buy.stripe.com/8x200i8bSgVe3Vl3g8bfO00)
