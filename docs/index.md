# 🧭 Documentation

[Project overview](../README.md) · [Quickstart](quickstart.md) · [Command finder](https://dmoliveira.github.io/my_opencode/#commands) · [Shell reference](tooling-quick-ref.md)

## Start with your task

| I want to… | Go to |
| --- | --- |
| Set up OpenCode | [First session](quickstart.md#default-workflow) · [Install V2](quickstart.md#native-v2-profile) · [Update an existing profile](quickstart.md#preview-a-workflow-refresh) |
| Catch up after a break | [Check your version](upgrade.md#check-your-setup) · [Find a missing command](upgrade.md#missing-a-command) · [Review the highlights](../CHANGELOG.md#published-highlights) |
| Check a change | [Review a diff](lean-tools.md#review-a-change) · [Select tests](lean-tools.md#validate-a-change) · [Read a failure](lean-tools.md#replay-a-failure) |
| Find code | [Outline a file](lean-tools.md#on-demand-code-navigation) · [Find references and callers](lean-tools.md#references-and-callers) |
| Pause and resume | [Write a handoff](lean-tools.md#hand-off-work) · [Recover a task](codememory-workflow.md#choose-one-read) |
| Follow a long job | [Background shell or tmux](parallel-wt-playbook.md#visible-jobs) · [Monitor with a deadline](persistent-mode.md) |
| Reduce prompt size | [Filter command output](lean-tools.md#filter-large-command-results) · [Check context and cache](lean-tools.md#context-pressure-and-cache-reuse) |

## 🧩 What comes from where?

**OpenCode** supplies the `build` agent and the [terminal](https://opencode.ai/docs/cli/tui/).
A **profile** is a configuration file: [lean V2](../profiles/lean-v2.json) adds four
shortcuts. A **plugin** adds behavior, such as a task browser. A **skill** supplies
instructions on demand. Project rules and shared skills come from the
[sibling checkout](https://github.com/dmoliveira/agents.md), via `AGENTS.md` and `.agents`.

### Optional V2 tools

- 🎨 **[Project assets](asset-tools.md)** — generate Codex PNGs, local audio, JSON and 3D models. See [setup](asset-tools.md#enable) and [measured token costs](asset-tools.md#measured-cost).
- 💡 **[Ideas and the Codememory sidebar](ideas.md#codememory-sidebar)** — [capture a request](ideas.md#capture-an-idea), [check pending ideas](ideas.md#check-progress) or [browse tasks](ideas.md#browse-tasks).
- ⏱️ **[Persistent mode](persistent-mode.md)** — work toward a goal, improve continuously or monitor a condition. Also provides [permissions](persistent-mode.md#session-permissions) and [GPT Ultra](persistent-mode.md#gpt-ultra).
- 🗂️ **[Codememory](codememory-workflow.md)** — keep tasks across sessions. See [scope and storage rules](codememory-conventions.md) or add the separate [epics dashboard](codememory-tui-dashboard.md).
- 🔌 **[Portkey](portkey-provider-quickstart.md)** — configure a provider and check a model. For agent choices, see [subagent models](lean-tools.md#subagent-models).

## 🛠️ Work on the repository

- **Branches and delivery:** [Worktrees](parallel-wt-playbook.md) · [Parallel writers](parallel-wt-playbook.md#explicit-v2-parallel-work) · [GitHub CLI](github-cli.md) · [Verify a merge](lean-tools.md#verify-a-pull-request)
- **Testing:** [Validation policy](validation-policy.md) · [Live and sandbox checks](iterative-testing-workflow.md) · [Browser workflow](agent-browser.md) · [Playwright scenarios](playwright-ux-scenarios.md)
- **Efficiency:** [Concise communication](concise-communication-workflow.md) · [Quiet commands](silent-first-command-defaults.md) · [Benchmarks](lean-harness.md) · [Historical review pilot](lean-tools.md#historical-review-pilot)
- **Dependencies and data:** [Locked Python setup](dependency-security-workflow.md) · [SQLite locations](sqlite-status-dashboard.md) · [Runtime schema](runtime-db-schema.md) · [Local data inventory](local-data-lifecycle.md)

## 🗃️ OpenCode V1

Maintaining an older install? Read the [V1 installation guide](quickstart.md#v1-installation)
and [current safety holds](quickstart.md#safety-holds-for-optional-tools) first.
The [migration inventory](plan/doing/opencode-v2-migration.md) explains the differences.

- **Commands:** [V1 handbook](command-handbook.md) · [OX prompts](ox-command-pack.md) · [Image and design](image-design-workflow.md) · [KVForge](kvforge-local-openai-runtime.md)
- **Agents:** [Specialist pack](agents-playbook.md) · [Architecture](agent-architecture.md) · [Tool restrictions](agent-tool-restrictions.md) · [Orchestration](orchestration-advanced.md)
- **Operations:** [Operator playbook](operator-playbook.md) · [Gateway](plugin-gateway-plan.md) · [Execution sidebar](execution-status-sidebar.md) · [Memory incidents](memory-incident-playbook.md)

## 📚 Design and history

- [Reliability review](plan/opencode-reliability-review-runbook.md) · [Handoff semantics](specs/e8-plan-handoff-continuity-mapping.md) · [Upstream differences](upstream-divergence-registry.md)
- [Owner admission proposal](specs/opencode-v2-owner-admission-proposal.md) · [Redaction experiment](specs/opencode-v2-auxiliary-redaction-probe.md) · [Background artifact design](specs/background-artifact-authority.md)
- [Project plans](plan/) · [Historical implementation notes](readme-deep-notes.md)
- **Releases:** [Latest release](https://github.com/dmoliveira/my_opencode/releases/latest) · [Tag history through v1.0.0](plan/v1.0.0-flow-milestones-changelog.md#stable-release-history) · [Changes on main](../CHANGELOG.md#unreleased) · [Prepare a release](plan/release-milestone-automation-runbook.md)

[Field guide](https://dmoliveira.github.io/my_opencode/) · [Publishing workflow](../.github/workflows/docs-automation.yml)
