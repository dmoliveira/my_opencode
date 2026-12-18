# ⚡ Command quick reference

Type `/` commands in **OpenCode**. Run `make`, `python3` and `oc` in a **shell**.
The [lean V2 profile](quickstart.md#native-v2-profile) adds four shortcuts.
The shell commands below work directly, without a model turn.
[Missing a command?](upgrade.md#missing-a-command)

## Review and test

| OpenCode V2 | Shell in this repo |
| --- | --- |
| `/review` | `~/.local/bin/opencode-review` (diff preview only) |
| `/review staged` | `~/.local/bin/opencode-review staged` |
| `/check plan` | `python3 -B scripts/check_changed.py --plan` |
| `/check` | `make check-changed` |
| `/check local plan` | `python3 -B scripts/check_changed.py --base HEAD --plan` |
| `/check local` | `make check-changed CHECK_BASE=HEAD` |

**Which scope?** `/review` starts with uncommitted changes; `/review branch`
looks at commits. `/check` includes both. Add `local` to check just the index,
working tree and non-ignored new files.
[Review one file or hunk →](lean-tools.md#review-a-change)

## Keep your place

| Need | Try | Requires |
| --- | --- | --- |
| A one-off answer outside chat history | `/btw Why did that fail?` | [V2 terminal](quickstart.md#side-questions) |
| A separate conversation | `/fork` from a message or `/new` from scratch | V2 terminal |
| A summary of this chat | `/handoff` | [Lean profile](lean-tools.md#hand-off-work) |
| A saved task or worktree binding | `/pickup task_123` or `/pickup` | Lean profile + [Codememory](codememory-workflow.md#choose-one-read) |
| A request for later | `/idea Add CSV export to orders` | [Ideas plugin](ideas.md#enable) |
| A list of open tasks | `/tasks` | [Ideas plugin](ideas.md#browse-tasks) |
| A goal or a CI monitor | `/persistent` | [Persistent plugin](persistent-mode.md#enable) |
| Access for this session | `/permissions` | [Persistent plugin](persistent-mode.md#session-permissions) |

## Inspect the workspace

| Shell | Use it for |
| --- | --- |
| `make help` | List available targets. |
| `make lean-v2-config` | Print the global profile without applying it. |
| `make lean-package` | Inspect a fresh install in a temporary home. |
| `make lean-install` | [Install the profile and music skills](quickstart.md#native-v2-profile) in a new setup. |
| `make asset-doctor` | Check [music tools and SoundFonts](asset-tools.md#sampled-music) without rendering audio. |
| `make quality-status` | Find the active [standalone Python settings](command-handbook.md#standalone-settings) and quality profile. |
| `make context` | Compare live settings, instructions and installed helpers with the profile. |
| `make context BRIEF=1 CACHE=1` | Check [room before compaction and cache reuse](lean-tools.md#context-pressure-and-cache-reuse). Add `TOTALS=1` for the whole session. |
| `make code-context` | [Outline a file](lean-tools.md#on-demand-code-navigation); defaults to `scripts/check_changed.py`. |
| `scripts/lean_panes.sh ai-oc-41-42-b19f358a` | [Check visible jobs](parallel-wt-playbook.md#visible-jobs). Substitute the exact tmux group name. |
| `make integration-check` | Verify shared links and `oc`. Add `OC_SOURCE=/path/to/codememory` to compare the installed build with source. |
| `make benchmark` | Time task recovery and discovery on a disposable SQLite fixture. |

## Local checks

Start with `make check-changed`. On failure, follow the printed command
or [read the saved log](lean-tools.md#replay-a-failure). Only the final
`check-changed: PASS` confirms that the whole selection passed.

- `make validate-static` — check syntax, configuration, docs and script references.
- `make validate` — run static checks and the full Python suite.
- `make selftest` — exercise deterministic command workflows.
- `make install-test` — load the profile and run the review helper in a temporary OpenCode 2.x home.
- `make docs-automation-check` — compare the publication workflow, field guide and release summary with the repository.
- `make release-check VERSION=X.Y.Z` — [check release prerequisites](plan/release-milestone-automation-runbook.md). Replace `X.Y.Z` with the proposed version.

For changes to the V2 adapters and shared guards, also run:

```sh
npm --prefix plugin/gateway-core ci --ignore-scripts --no-audit --no-fund
npm --prefix plugin/gateway-core run lint
npm --prefix plugin/gateway-core test
python3 scripts/isolated_unittest.py tests.test_gateway_state_protocol tests.test_completion_gates_evidence
```

The npm tests build `dist/` locally. Python skips the Node interoperability
checks until that build exists; CI runs them after the build.
To include GitHub metadata in validation, set `MY_OPENCODE_CHECK_PR_METADATA=1`.

## Git and GitHub fast path

```sh
git status --short --branch
git --no-pager diff --stat
git --no-pager diff --check
gh pr view --json number,title,headRefName,mergeStateStatus
gh issue list --state open --limit 20 --json number,title,state,url
```

[GitHub CLI patterns](github-cli.md) · [Tracking work with `oc`](codememory-workflow.md#start-and-finish-tracked-work) · [Command handbook](command-handbook.md) · [All guides](index.md)
