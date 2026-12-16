# 🚀 Quickstart

**[New V2 profile](#native-v2-profile)** · [Existing setup](#preview-a-workflow-refresh) · [Which version?](upgrade.md) · [All guides](index.md)

## Default workflow

With [OpenCode](https://opencode.ai/docs/) installed, run `opencode` in your
project and ask `Which tests cover the last change?` The built-in `build`
agent works directly. No tracking session, plugin or setup prompt is required.

Use **OpenCode 2.x** (tested on 2.5.1), Git, Make and Python 3.11+.
Start in your projects directory and skip any checkout you already have.
For an older linked install, [check the upgrade guide](upgrade.md) first.

```sh
git clone https://github.com/dmoliveira/agents.md.git agents_md
git clone https://github.com/dmoliveira/my_opencode.git
cd my_opencode
make lean-v2-config
```

The first checkout supplies the linked `AGENTS.md` and `.agents/skills`.
The last command **prints** the native [opencode.json](../opencode.json).
It includes providers and disabled MCP servers, with environment references
intact. Run `make install-test` to try the profile and review helper in a
temporary home before installing them.

## Native V2 profile

> [!IMPORTANT]
> **Already have a config or helper?** [Preview the update](#preview-a-workflow-refresh)
> instead. The steps below are for a **new** global setup. Check the
> `~/Codes/Projects/**` permission and [model choices](lean-tools.md#subagent-models)
> before installing.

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
Replace `cb0307d7` (the `v1.0.0` release) with the local commit you installed, including all four
commands and both helpers. Preview first, then optionally stage a private copy:

```sh
make lean-refresh BASE=cb0307d7
python3 -B scripts/lean_refresh.py --base cb0307d7 --stage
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

## Safety holds for optional tools

> [!WARNING]
> These restrictions apply to the standalone Python tools, including examples in older guides.

- **[Devtools](command-handbook.md#devtools-restrictions):** do not install or retry Playwright CLI or ast-grep, probe or recover ast-grep, or run `install all`. Preserve caches, npm config, attestations, journals and staged files. Avoid status and doctor on protected live state; ignore installation recommendations.
- **[Digest](command-handbook.md#session-digests):** run a manual digest only when other digest and index writers are excluded throughout.
- **[Background jobs](command-handbook.md#background-restrictions):** avoid live background job mutations and untrusted job reads. On state that must be preserved, also avoid listing, diagnostics, `make doctor`, agent-pool health checks, health refreshes and swarm operations that read background records.
