---
status: done
priority: high
updated: 2026-11-30
---

# Playwright CLI Cache Write Safety

Task: `task_184`; worktree: `fix/playwright-cli-cache-safety`.

## Goal and boundary

Prevent Playwright CLI setup from following or modifying unsafe cache entries.
Preserve the existing cache, npm config files, attestation, and safety hold.
Do not run the live Playwright CLI installer as part of this task.

## Slices

1. Anchor cache operations to verified directory descriptors. Reject symlinked,
   replaced, or unsafe ancestor namespaces; permit a root-owned sticky ancestor
   only when it protects a current-user-owned child. Require the version cache
   and managed child directories to be current-user-owned mode `0700`.
2. Create npm config files only when absent, using exclusive no-follow opens and
   mode `0600`. Existing files must be safe, single-link, empty regular files;
   inspect without truncating or chmodding them. Fail closed on drift.
3. Read attestations through no-follow descriptors. Stage new metadata with
   exclusive creation, validate its identity, and publish without replacing an
   existing destination. Accept an existing attestation only when it is safe and
   byte-identical; otherwise preserve it and fail.
4. Add synthetic regressions for symlinks, hard links, unsafe directories,
   existing destination collisions, and no-mutation guarantees.

## Acceptance

- Unsafe or replaced paths fail before npm/npx runs.
- No symlink or hard-linked external file is written, chmodded, or replaced.
- Existing cache state is preserved on failure; repeated verified setup is
  idempotent without rewriting existing files.
- The live-install safety hold remains in place.

## Validation

- Targeted `tests/test_devtools_command.py` and Ruff checks.
- Full Python test suite, `make validate`, and `make selftest` because this is a
  high-risk filesystem-write boundary.
- `git diff --check`; inspect the complete diff for path/race and no-clobber
  regressions. No live npm/npx or Playwright install.

## Outcome

- Cache path traversal is descriptor-anchored and rejects unsafe or replaced
  directories and files without repairing existing state.
- npm config files are only created when absent; attestation publication is
  exclusive and never replaces existing data.
- Synthetic regressions pass, including symlink/hard-link preservation and
  cleanup of an owned staging file after a failed write.
- PR #819: https://github.com/dmoliveira/my_opencode/pull/819
- The documented live-install safety hold remains unchanged; no live installer
  was run.
