# Tooling Quick Reference

Use the commands relevant to the current task. See the [quickstart](quickstart.md)
for installation and restrictions on live diagnostics.

## Core references

- `docs/index.md`
- `docs/codememory-workflow.md`
- `docs/codememory-conventions.md`
- `docs/github-cli.md`
- `docs/validation-policy.md`
- `docs/iterative-testing-workflow.md`
- `docs/concise-communication-workflow.md`
- `docs/orchestration-advanced.md`

## Canonical instruction file

- Repo-root `AGENTS.md` is the source of truth.
- Runtime mirrors such as `my_opencode/AGENTS.md` should resolve to the repo-root file via symlink.

## High-value commands in this repo

- `/btw <question>`: ask about this conversation without extending its history (V2 TUI)
- `/fork`: branch from a message for a multi-turn detour; `/new`: start fresh
- `make help`: list available targets
- `make check-changed`: check the current branch and working tree locally
- `make check-changed CHECK_BASE=HEAD`: check just the working tree and index
- `python3 scripts/check_changed.py --plan`: list checks without running them
- `make lean-v2-config`: render the [native V2 profile](quickstart.md#native-v2-profile)
- `make context`: inspect V2 usage, instructions, integrations and profile drift
- `make integration-check OC_SOURCE=/path/to/codememory`: verify the installed build against source
- `make benchmark`: time recovery and discovery on a disposable SQLite fixture
- `make validate`: validate scripts and JSON config
- `make selftest`: run deterministic command self-tests
- `make install-test`: run installer smoke test in a temp `HOME`
- `make doctor` / `make doctor-json`: runtime/plugin diagnostics
- `make gateway-status` / `make gateway-doctor`: gateway plugin status and diagnostics
- `make devtools-status`: external productivity tooling status
- `make release-check`: verify release prerequisites

`check-changed` uses the local merge base without fetching. It checks branch,
index and worktree changes separately, so a reversal cannot hide an earlier
change. It skips whitespace checks for empty ranges. It selects docs
checks, matching Python tests and affected plugin packages. Unmapped changes
and shared configuration fall back to `make validate`; installer and command
catalog changes also run `make selftest`. Plugin checks use the dependencies
already installed for that package. On failure, rerun the printed command
for the unabridged log.

## Optional Codememory commands

- `oc pickup --task <task_id>`: known task (`/pickup task_123`)
- `oc pickup --session <session_id>`: known session (`/pickup session_123`)
- `oc current`: worktree binding (`/pickup` or `/pickup current`)
- `oc next --limit 3`: recommendation and preview (`/pickup next`)
- `oc resume --task <task_id> --limit 5`: expand file history only when needed
- `oc add task "<title>" ...`
- `oc add session "<title>" --task <task_id> --worktree . --branch <branch> ...`
- `oc report improvement "<title>" --body "<context>" ...`

## Git and GitHub fast path

- `git fetch --all --prune --quiet`
- `git status --short --branch`
- `gh pr view --json number,title,headRefName,mergeStateStatus`
- `gh issue list --state open --limit 20 --json number,title,state,url`
- `gh repo view --json name,defaultBranchRef`

## Search and doc review helpers

- `rg -n "pattern" docs -g "*.md"`
- `fd -e md docs`
- `git --no-pager diff --stat`
- `git --no-pager diff --check`

## Local execution defaults

- Prefer JSON or machine-readable output first when a command supports it.
- Prefer worktree branches over editing the protected main project folder.
- Keep shell commands non-interactive and CI-safe.
- Use the smallest validation bundle that matches the active slice.
