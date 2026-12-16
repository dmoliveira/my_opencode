# Contributing

Thanks for helping improve my_opencode. Keep changes focused and make them easy to review.

## Work and validation

- Start from the latest `main` in a dedicated branch/worktree; do not work in the primary checkout.
- Open a pull request for changes to `main`. Link a related issue when one exists; an issue is not required.
- Describe the behavior changed, relevant risk, and the exact checks run (including failures or checks skipped).
- Run the relevant tests. For broad changes, use the repository checks in [the tooling guide](docs/tooling-quick-ref.md#local-checks).
- Update docs and `CHANGELOG.md` when behavior or user-facing instructions change. Explain intentional dependency changes and commit the relevant lockfile.
- Do not commit credentials, local runtime state, caches, generated bundles, or unrelated formatting changes. Secret scanning push protection is enabled; treat a block as real until verified otherwise.

## Automated checks

- The protected `main` branch requires the `python-minimum` and `validate` checks. `validate` gates every CI test suite; wait for both required checks to pass before merging.
- CodeQL scans Python, JavaScript/TypeScript, and GitHub Actions on pull requests, pushes to `main`, and weekly. Review reported alerts; CodeQL is informational, not a required merge check.
- Dependabot opens weekly dependency-update PRs and security-fix PRs. Review and test those like any other change.

## Review and merge

- Resolve review conversations before merging. Request an independent review when another maintainer is available; approvals are not currently required, so a solo maintainer can still merge a fully checked PR.
- Prefer the repository's established merge-commit style so the PR boundary and its commits remain visible in history.

## After merging

GitHub automatically deletes the PR's remote head branch after merge. Local clones are separate: refresh remote-tracking refs with `git fetch --prune`, then inspect candidates with `git branch --merged origin/main`. Before deleting a local branch with `git branch -d <branch>`, confirm it is not checked out in `git worktree list` and has no work you still need. Do not use `git branch -D` or `git clean -fdx` as routine cleanup.
