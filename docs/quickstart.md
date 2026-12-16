# 🚀 Quickstart

**[New V2 profile](#native-v2-profile)** · [Existing setup](#preview-a-workflow-refresh) · [V1 installation](#v1-installation) · [Which version?](upgrade.md) · [All guides](index.md)

## Default workflow

With [OpenCode](https://opencode.ai/docs/) installed, run `opencode` in your
project and ask `Which tests cover the last change?` The built-in `build`
agent works directly. No tracking session, plugin or setup prompt is required.

The V2 tools first shipped in [v1.0.0](plan/release-notes-2026-12-16-v1-0-0.md).
You’ll need Git, Make and Python 3.11+. Start in your projects directory and
skip any checkout you already have. To follow `main` and try
[unreleased features](../CHANGELOG.md#unreleased), omit `--branch v1.0.0`.

```sh
git clone https://github.com/dmoliveira/agents.md.git agents_md
git clone --branch v1.0.0 https://github.com/dmoliveira/my_opencode.git
cd my_opencode
make lean-v2-config
```

The first checkout supplies the linked `AGENTS.md` and `.agents/skills`.
The last command **prints JSON** without installing it. It combines the
[profile](../profiles/lean-v2.json) with the repository’s providers, models
and disabled MCP servers. Environment references stay unexpanded.

## Native V2 profile

> [!IMPORTANT]
> **Already have a config or helper?** [Preview the update](#preview-a-workflow-refresh)
> instead. The steps below are for a **new** global setup. Check the
> `~/Codes/Projects/**` permission and [model choices](lean-tools.md#subagent-models)
> before installing. The V1 installer and gateway do not run on V2.

**1. Install** from the repository root:

```sh
mkdir -p "$HOME/.config/opencode" "$HOME/.local/bin"
install -m 755 scripts/lean_review.py "$HOME/.local/bin/opencode-review"
cp -n instructions/shell_strategy.md "$HOME/.config/opencode/lean-shell.md"
make lean-v2-config > "$HOME/.config/opencode/lean-v2.json"
ln -s lean-v2.json "$HOME/.config/opencode/opencode.json"
```

**2. Verify.** Run `opencode debug agents --standalone` from a neutral
directory and from your project. Check for `build` and `reviewer`.
[Project settings](https://opencode.ai/docs/config/#locations) can override
the global profile. OpenCode reloads changes live; use `/reload` to force a refresh.

**3. Try it.** In this checkout, open `opencode`, select an available model
with `/models` and type `/check plan`. Expect a list of checks or a report
that there are no changes. It won’t run the tests. When you’re ready to edit,
use a [task worktree](parallel-wt-playbook.md#prepare-the-branch).

The profile limits tool output to 220 lines or 12,000 bytes. Its four
shortcuts are [review](lean-tools.md#review-a-change), [check](lean-tools.md#validate-a-change),
[handoff](lean-tools.md#hand-off-work) and [pickup](codememory-workflow.md#choose-one-read).
Only pickup and task-specific handoffs need the `oc` CLI.

### Side questions

Try `/btw Which test exercises the fallback?` in the [V2 terminal](https://opencode.ai/docs/cli/tui/#side-questions).
It answers from the chat without tools or adding to history. Press **C** to copy.
Use `/fork` for follow-ups from a chosen message or `/new` for a fresh chat.

## Preview a workflow refresh

Check where `~/.config/opencode/my_opencode` and `~/.config/opencode/opencode.json`
point. They may link to a separate checkout. Back up the config and link
targets before applying changes. Never redirect output through the active symlink.

**Standard layout:** `opencode.json` links to the adjacent regular `lean-v2.json`,
with `lean-shell.md` and `~/.local/bin/opencode-review` installed as above.
Replace `7f53c4b1` with the local commit you installed, including all four
commands and both helpers. Preview first, then optionally stage a private copy:

```sh
make lean-refresh BASE=7f53c4b1
python3 -B scripts/lean_refresh.py --base 7f53c4b1 --stage
```

The comparison uses the original, installed and current versions. It updates
commands, reviewer and `handoff-reader` fields, unmodified helpers and new
skill denies in an intact permission prefix. Local exceptions stay last.
Providers, MCP choices, models and personal commands carry over.
Overlapping edits or a personal agent with the same name block staging.
Exit codes: `0` ready, `1` conflicts, `2` unavailable.

Set `candidate` to the printed temporary home and test outside project overrides:

```sh
cd "$candidate"
env -i HOME="$candidate" PATH="$PATH" opencode debug agents --standalone
```

Staging leaves the active link in place. Review the private files locally,
transfer the changes you want and remove the temporary home after inspection.

**Custom paths or JSONC:** render to a fresh file and merge manually.
Compare `lean-shell.md` with [the current instructions](../instructions/shell_strategy.md).
For just the Portkey Claude cache settings, merge
`"compatibility": { "cacheFormat": "anthropic" }` into `providers.portkey-claude`.

## 🧭 Next steps

- [Generate images, audio and data files](asset-tools.md) from a natural-language request with the optional assets plugin.
- [Capture ideas and browse tasks](ideas.md) or [run a goal and set permissions](persistent-mode.md) with optional plugins.
- <a name="on-demand-code-navigation"></a>[Find definitions and callers](lean-tools.md#on-demand-code-navigation) without a model or server.
- <a name="filter-large-command-results"></a>[Filter a long log](lean-tools.md#filter-large-command-results) and reopen just one failure.
- <a name="context-pressure-and-cache-reuse"></a>[Inspect context and cache use](lean-tools.md#context-pressure-and-cache-reuse) with `make context BRIEF=1 CACHE=1`.
- <a name="complete-blocks-for-a-handoff"></a>[Select whole sections](lean-tools.md#complete-blocks-for-a-handoff) to attach to a handoff.
- <a name="historical-review-pilot"></a>[Compare reviewers on historical PRs](lean-tools.md#historical-review-pilot) using the optional `/eval` pilot.
- <a name="subagent-models"></a>[Choose subagent models](lean-tools.md#subagent-models) or [enable project skills](lean-tools.md#project-skills).

## V1 installation

Use a verified OpenCode **V1** executable on `PATH`. See the
[migration inventory](plan/doing/opencode-v2-migration.md) for the worktree,
dependency and redaction guards that native V2 permissions don’t provide.

| Setup | From the repo root |
| --- | --- |
| Managed | `./install.sh --non-interactive` checks the tracked gateway build and links `~/.config/opencode/opencode.json`. Add `--full-self-check` for optional agents, commands and configuration writers. |
| Local development | `./scripts/setup_local_dev_symlinks.sh` links the main checkout, configuration and shared instructions from `../agents_md/` or `../agents.md/`. |

Version probes use disposable homes. The installer refuses unrelated files and
links. If `my_opencode` already links to a development checkout, update it directly.

### Upgrading and optional features

Check old links and copies in `~/.config/opencode/agent/` and the V1 sidebar
entry in `tui.json`. Remove only entries you recognize. The [V1 command
handbook](command-handbook.md) covers optional templates and direct scripts.
For example, `python3 scripts/mcp_command.py status` reads legacy MCP settings.
For V2, use `opencode mcp list` instead.

### V1 gateway settings

The gateway reads `~/.config/opencode/my_opencode/gateway-core.config.json`,
then the project’s `.opencode/gateway-core.config.json`, then plugin options.
`MY_OPENCODE_GATEWAY_CONFIG_PATH` replaces both file layers. Objects merge;
arrays replace earlier values.

Omit `hooks.order` to use the guard set. Enable individual hooks through their
settings, e.g. `{"executionStatus":{"enabled":true}}` for the [sidebar](execution-status-sidebar.md).
A custom order replaces the default guards. An empty order selects the legacy full pipeline.

## Safety holds for optional tools

> [!WARNING]
> These restrictions apply to the optional V1 tools, including examples in older guides.

- **[Devtools](command-handbook.md#devtools-restrictions):** do not install or retry Playwright CLI or ast-grep, probe or recover ast-grep, or run `install all` (including via auto-slash). Preserve caches, npm config, attestations, journals and staged files. Avoid status and doctor on protected live state; ignore installation recommendations.
- **[Digest](command-handbook.md#session-digest-inside-opencode-):** keep automatic digest-on-exit disabled. Run a manual digest only when other digest and index writers are excluded throughout.
- **[Background jobs](command-handbook.md#background-restrictions):** avoid live `/bg` mutations and untrusted job reads. On state that must be preserved, also avoid listing, diagnostics, `/doctor`, `/agent-pool health`, health refreshes and swarm operations that read background records.
