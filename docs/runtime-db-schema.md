# Runtime DB and local stores

OpenCode owns V2 session history. `python3 scripts/session_command.py doctor --json`
reports the database path and permissions, plus the separate local digest and
index. It does not open the database, diagnose stale rows or repair history.
`MY_OPENCODE_RUNTIME_DB_PATH` overrides `OPENCODE_DB`, then the platform
defaults apply (normally `$XDG_DATA_HOME/opencode/opencode.db` or
`~/.local/share/opencode/opencode.db`).

For a [four-store overview](sqlite-status-dashboard.md), run
`python3 scripts/doctor_command.py sqlite status --json --redact`.
For live V2 usage use [make context](lean-tools.md#context-pressure-and-cache-reuse).
The V2 schema can vary by release. Inspect the schema on an isolated copy
before querying `session_v2`, `session_message` or `session_part`.
Use the [owner workflow](local-data-lifecycle.md#runtime-history) for exports.

## Store boundaries

This repository operates separate local stores with different ownership and safety rules:

| Store | Default location | Owner | Mutation rule |
| --- | --- | --- | --- |
| OpenCode runtime history | platform-specific `opencode.db` | OpenCode | Inspect content read-only; use `python3 scripts/session_command.py repair-runtime-permissions` only for descriptor-bound mode narrowing. |
| Shared memory | `~/.config/opencode/my_opencode/runtime/shared_memory.db` | my_opencode | Use lifecycle commands; export before import/cleanup/compression. |
| Codememory task graph | `.codememory/codememory.sqlite3` | Codememory | Use `oc`; do not hand-edit or mix it with runtime-history recovery. |
| Session sidecars | `~/.config/opencode/sessions/index.json`, `~/.config/opencode/digests/last-session.json`, and `${XDG_STATE_HOME:-~/.local/state}/my_opencode/quarantine/session-index` | my_opencode | Require current-user-owned regular single-link `0600` files; preview permission repair before explicit apply. |

A backup or restore applies to exactly one store. Never replace the OpenCode runtime DB with shared-memory or Codememory artifacts, and do not run destructive operations while the owning process is active.

## Runtime-artifact privacy

`python3 scripts/session_command.py doctor` reports one exact runtime directory and its database, WAL, and SHM permission states. `python3 scripts/session_command.py repair-runtime-permissions --json` is a mutation-free preview. Add `--apply` only when its `--db-path`, if supplied, exactly matches current runtime resolution. Apply narrows the current-user-owned runtime directory to `0700`, the existing main database to `0600`, and every safely bound WAL/SHM generation present at stable completion to `0600`. The command opens through verified parent authority with `O_NOFOLLOW`, checks file type, owner, link count, mode, device, inode, and path identity, then uses descriptor-bound `fchmod`. It does not replace files, write database content, delete sidecars, or run SQLite maintenance.

The live chmod path tolerates SQLite size and timestamp changes while preserving identity/security checks. Parent and database repairs happen before a fixed three-attempt WAL/SHM convergence loop. Missing WAL/SHM files are valid; linked, symlinked, foreign-owned, non-regular, permission-adding, replaced, or persistently churning targets fail closed. `changed_count` counts completed descriptor mode changes, and `partial=true` means an earlier narrowing remains after a later failure. Stop OpenCode and retry when convergence fails. Restoring `0644` or another broader mode is a manual emergency-only rollback that can expose private history; the command never performs it.

## Session-sidecar privacy

The session index and last-session digest are local-sensitive state. New parent directories are created as `0700`; sidecars, persistent lock files, and quarantine artifacts are `0600`. Reads are bounded to 16 MiB for the index and 1 MiB for the digest. Readers reject symlinks, hard links, non-regular files, foreign ownership, permissive modes, unsafe ancestors, and identity changes before parsing content. Unsupported platforms fail closed.

Treat these persisted values as sensitive:

- working directories, session IDs, plan IDs, plan paths, and digest/index/quarantine paths;
- reasons, branches, branch headers, Git status previews, and change counts;
- plan status, resume hints, interruption details, timestamps, and event history;
- post-session command text and results in older digests;
- quarantine checksums, byte counts, and local recovery metadata.

Local doctor and recovery output may include paths, modes, reason codes, quarantine checksums, and byte counts. It is intended for the operator on the same machine. Only the fixed projections from `python3 scripts/session_command.py search --redact` and `python3 scripts/session_command.py handoff --redact` are share-safe. Do not copy unredacted doctor, digest, index, handoff, or quarantine output into tickets or chat.

`python3 scripts/session_command.py doctor` is observation-only. Use `python3 scripts/session_command.py repair-sidecars --json` for a mutation-free preview and add `--apply` only after reviewing both active targets. Apply narrows safe permissions in place and preserves bytes and inode identity. Missing and already-private files are no-ops. Aliased, linked, foreign-owned, non-regular, unsafe, or permission-adding repairs are blocked before either target changes. The command never repairs lock files, directories, or quarantine artifacts.

A permissive corrupt index is not parsed or quarantined. First narrow it explicitly with `python3 scripts/session_command.py repair-sidecars --apply --json`; then rerun `python3 scripts/session_digest.py run --reason manual`. The second command can classify the unchanged bytes and publish an independent private quarantine artifact. Never replace, reset, delete, or rebuild a corrupt active index automatically.

## Recovery drill checklist

1. Stop the process that owns the affected store; do not delete WAL/SHM files by hand.
2. Record `python3 scripts/session_command.py doctor --json` output and copy the affected database using SQLite `.backup`.
3. Run `PRAGMA integrity_check` on the backup. If it fails, quarantine the original with owner-only permissions and restore the latest verified backup.
4. For a malformed session index, inspect the hash-addressed quarantine copy reported by `python3 scripts/session_digest.py run`, leave the active file unchanged until writers are stopped, repair or replace it from a known-good copy, then rerun `python3 scripts/session_digest.py run --reason manual` and `python3 scripts/session_command.py doctor --json`.
5. For a failed shared-memory import or lifecycle operation, export the current store first, restore the pre-operation export, and verify recall/order before re-enabling writers.
6. Confirm recovery with the owner command (`python3 scripts/session_command.py doctor`, shared-memory status, or `oc plan doctor`) and record the incident without copying sensitive runtime content into tickets.

## Sanitization and deletion

The bounded offline planning slice is documented in `docs/local-data-lifecycle.md`.
`python3 scripts/data_lifecycle_command.py preview --file <private-request.json>`
emits owner-scoped workflow guidance but does not inspect sources or authorize
apply. `summarize-export` emits counts-only support metadata, not a restorable
sanitized export. Cross-store source mutation remains blocked pending the safety
contracts described there.

Treat local AI history as sensitive data. Before deleting or redacting any store, stop its owner, create a verified SQLite backup/export, and list the target path with `ls -l` or the owner status command. Prefer store-level operations that show scope and counts first; never recursively remove a parent configuration directory.

For runtime history, use an isolated copy to test a query or restoration path before replacing the live database. For shared memory, export first and use lifecycle `--dry-run` before cleanup/compression. For session sidecars, preserve malformed files for recovery analysis rather than overwriting them. For Codememory, use `oc` state changes rather than direct SQLite edits.

Shared-memory schema migration is explicit and narrow. `python3 scripts/memory_lifecycle_command.py migrate --dry-run --json` inspects an existing store without creating it or changing its schema. Only a structurally exact versionless or canonical version `0` store can migrate to supported schema version `1`; use `--apply` to write the version marker in one immediate transaction. Future, malformed, missing-column, or otherwise incompatible stores fail before WAL, FTS, DDL, or data writes. A successful apply reports `changed=true` and `transaction_outcome=committed`; rerunning it is an idempotent no-op.
