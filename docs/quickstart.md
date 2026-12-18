# OpenCode V2 quickstart

**[New V2 profile](#native-v2-profile)** · [Existing setup](#preview-a-workflow-refresh) · [Which version?](upgrade.md) · [All guides](index.md)

## Default workflow

The built-in `build` agent works directly. No tracking session or plugin is
required. To try the profile before installing it globally, use this checkout.

Use **[OpenCode 2.x](https://opencode.ai/docs/)** (tested on 2.5.1), Git, Make and Python 3.11+.
Start in your projects directory and skip any checkout you already have.
For an older linked install, [check the upgrade guide](upgrade.md) first.

```sh
git clone https://github.com/dmoliveira/agents.md.git agents_md
git clone https://github.com/dmoliveira/my_opencode.git
cd my_opencode
make lean-v2-config
```

The `agents_md` checkout supplies the linked `AGENTS.md` and `.agents/skills`.
`make lean-v2-config` **prints** the global profile, based on
[opencode.json](../opencode.json) with the packaged music skill path added.
Run `make install-test` to check the profile and helpers in a temporary home.

## First session

Open `opencode` in `my_opencode`. It reads the repository’s `opencode.json`
as [project configuration](https://opencode.ai/docs/config/#locations).
Choose an available model with `/models` and type `/check plan`. Expect a list
of proposed checks or a clean-checkout report. No tests run.

| Shortcut | What you need |
| --- | --- |
| [`/check`](lean-tools.md#validate-a-change) | In this checkout it runs `make check-changed`. |
| [`/review`](lean-tools.md#review-a-change) | The local `opencode-review` helper installed below. |
| [`/handoff`](lean-tools.md#hand-off-work) | Just the conversation, unless you supply a Codememory task ID. |
| [`/pickup`](codememory-workflow.md#choose-one-read) | The optional [Codememory CLI](codememory-workflow.md#repository-scope-and-storage) and a saved task or session. |

## Native V2 profile

> [!IMPORTANT]
> **Already have a config or helper?** [Preview the update](#preview-a-workflow-refresh)
> instead. The steps below are for a **new** global setup. Check the
> `~/Codes/Projects/**` permission, [agent models](lean-tools.md#subagent-models)
> and [Portkey title model](portkey-provider-quickstart.md#rate-limit-mitigation) before installing.

**1. Install for all projects** from the repository root:

```sh
make lean-install
```

The installer creates new files only. It installs the profile, shell guidance,
review helper and [both music skills](studio-skills.md#compose-and-render-a-loop).
The skills, Python tools and music guides live under `~/.config/opencode/lean-v2/`.
To inspect a fresh install first, `make lean-package` prints the path of a
private temporary home. [Audio dependencies and banks](asset-tools.md#sampled-music)
are needed only for music production.

**2. Verify.** Run `opencode debug agents --standalone` from a neutral
directory and from your project. Check for `build` and `reviewer`.
[Project settings](https://opencode.ai/docs/config/#locations) can override
the global profile. OpenCode reloads changes live; use `/reload` to force a refresh.

**3. Review an edit.** In a [task worktree](parallel-wt-playbook.md#prepare-the-branch),
make a change and ask `/review` to inspect the diff. Then run `/check`.
See [shortcut options](command-handbook.md#profile-shortcuts) for other scopes.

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
The refresh adds the global music skill path before custom skill sources.
It checks the files under `lean-v2/` against `.managed.json` and carries
personal skill files separately. Overlapping edits, an unrecognized package
or a personal agent with the same name block staging.
Exit codes: `0` ready, `1` conflicts, `2` unavailable.

Set `candidate` to the printed temporary home and test outside project overrides:

```sh
cd "$candidate"
env -i HOME="$candidate" PATH="$PATH" opencode debug agents --standalone
```

Staging leaves the active link in place. Review the private files locally.
For music, transfer the staged `~/.config/opencode/lean-v2/` directory
along with the matching `skills` entry from `lean-v2.json`. Back up the
previous files first and remove the temporary home after inspection.

**Custom paths or JSONC:** compare with [opencode.json](../opencode.json) and merge manually.
Compare `lean-shell.md` with [the current instructions](../instructions/shell_strategy.md).
For provider-specific changes, see [Portkey caching](portkey-provider-quickstart.md#response-caching-and-provider-prompt-caching).

## 🧭 Next steps

- [Choose optional V2 tools](index.md#optional-v2-tools) for tasks, goals, dashboards or project assets.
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
