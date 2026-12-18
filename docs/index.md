# OpenCode V2 documentation

[Project overview](../README.md) · [Field guide](https://dmoliveira.github.io/my_opencode/) · [Command finder](https://dmoliveira.github.io/my_opencode/#commands) · [Shell reference](tooling-quick-ref.md)

## Set up or upgrade

Use **OpenCode 2.x** with `main`. The [native profile](../opencode.json) adds
`/check`, `/review`, `/handoff` and `/pickup` to the built-in [terminal commands](https://opencode.ai/docs/cli/tui/#commands).

- **New here?** [Try the profile](quickstart.md#default-workflow) · [Install for all projects](quickstart.md#native-v2-profile)
- **Already installed?** [Check your version](upgrade.md#check-your-setup) · [Refresh V2](quickstart.md#preview-a-workflow-refresh) · [Move from OpenCode 1.x](upgrade.md#from-v04x-to-v100)
- **Something missing?** [Troubleshoot commands](upgrade.md#missing-a-command) · [Compare your installed profile](lean-tools.md#compare-the-installed-profile) · [Check shared links](codememory-workflow.md#repository-scope-and-storage)

## Everyday workflows

| I want to… | Go to |
| --- | --- |
| Look up a command | [Shortcut options](command-handbook.md#profile-shortcuts) · [Shell equivalents](tooling-quick-ref.md#review-and-test) · [Ask a side question](quickstart.md#side-questions) |
| Check a change | [Review a diff](lean-tools.md#review-a-change) · [Select tests](lean-tools.md#validate-a-change) · [Read a failure](lean-tools.md#replay-a-failure) |
| Find code | [Outline a file](lean-tools.md#on-demand-code-navigation) · [Find references and callers](lean-tools.md#references-and-callers) |
| Pause and resume | [Write a handoff](lean-tools.md#hand-off-work) · [Recover a task](codememory-workflow.md#choose-one-read) |
| Work across branches | [Create a worktree](parallel-wt-playbook.md#prepare-the-branch) · [Follow a job in tmux](parallel-wt-playbook.md#visible-jobs) · [Verify a PR](lean-tools.md#verify-a-pull-request) |
| Reduce prompt size | [Filter command output](lean-tools.md#filter-large-command-results) · [Check context and cache](lean-tools.md#context-pressure-and-cache-reuse) |

## Optional V2 tools

The global install includes [music composition and rendering](studio-skills.md#compose-and-render-a-loop).
Choose additional [Studio skills](studio-skills.md) for game art and playtesting,
scientific validation and benchmarks, or QA and GitHub Pages releases.

The profile loads no plugins. Enable each one separately.

| Plugin | What it adds |
| --- | --- |
| [Ideas and tasks](ideas.md#enable) | [Capture ideas](ideas.md#capture-an-idea), [browse tasks](ideas.md#browse-tasks) and see [Codememory counts](ideas.md#codememory-sidebar). |
| [Persistent mode](persistent-mode.md#enable) | [Work toward a goal or monitor CI](persistent-mode.md#start-a-run), set [permissions](persistent-mode.md#session-permissions) or use [GPT Ultra](persistent-mode.md#gpt-ultra). |
| [Project assets](asset-tools.md#enable) | [Create images, audio, 3D models and JSON](asset-tools.md#what-the-model-can-use) from a request in chat. |
| [Codememory dashboard](codememory-tui-dashboard.md) | Explore epics and tasks in a separate terminal panel. |

For durable tasks, set up the [Codememory CLI](codememory-workflow.md) and check
[scope and storage](codememory-conventions.md). To customize the profile, see
[Portkey](portkey-provider-quickstart.md), [agent models](lean-tools.md#subagent-models)
and [project skills](lean-tools.md#project-skills).

## Standalone tools and data

- **Python:** [Run scripts](command-handbook.md#standalone-scripts) · [Configure `my_opencode.json(c)`](command-handbook.md#standalone-settings) · [Design artifacts](image-design-workflow.md) · [Tool restrictions](quickstart.md#safety-holds-for-optional-tools)
- **Local data:** [SQLite locations](sqlite-status-dashboard.md) · [Runtime schema](runtime-db-schema.md) · [Inventory and retention](local-data-lifecycle.md)

## Contribute

- **Delivery:** [PR guide](../CONTRIBUTING.md) · [GitHub CLI](github-cli.md) · [Parallel work](orchestration-advanced.md) · [Release process](plan/release-milestone-automation-runbook.md)
- **Testing:** [Local checks](tooling-quick-ref.md#local-checks) · [Validation policy](validation-policy.md) · [Sandbox checks](iterative-testing-workflow.md) · [Browser workflow](agent-browser.md) · [Playwright scenarios](playwright-ux-scenarios.md)
- **Efficiency:** [Concise answers](concise-communication-workflow.md) · [Quiet commands](silent-first-command-defaults.md) · [Benchmarks](lean-harness.md) · [Review pilot](lean-tools.md#historical-review-pilot)
- **Research:** [Experimental execution sidebar](execution-status-sidebar.md) · [Dependency checks](dependency-security-workflow.md) · [Design specs](specs/) · [Project plans](plan/)

## Releases and history

[Changes on main](../CHANGELOG.md#unreleased) · [Latest release](https://github.com/dmoliveira/my_opencode/releases/latest) · [Release highlights](../CHANGELOG.md#published-highlights) · [Stable tags through v1.0.0](plan/v1.0.0-flow-milestones-changelog.md#stable-release-history)

- [v2.0.0](plan/release-notes-2026-12-17-v2-0-0.md) requires OpenCode 2.x and adds
  six [Studio skills](studio-skills.md#enable), 3D previews and soundtrack mixing.
- [v1.0.0](plan/release-notes-2026-12-16-v1-0-0.md) introduced the V2 profile.
  It preserves the [OpenCode 1.x guides and plans](https://github.com/dmoliveira/my_opencode/tree/v1.0.0/docs).
