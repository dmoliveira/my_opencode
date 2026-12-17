# OpenCode V2 command handbook

[Profile shortcuts](#profile-shortcuts) · [Standalone scripts](#standalone-scripts) · [Settings](#standalone-settings) · [Shell reference](tooling-quick-ref.md) · [Troubleshooting](upgrade.md#missing-a-command)

## Profile shortcuts

Type these in OpenCode with the [native profile](../opencode.json) active:

```text
/check
/review
/handoff
/pickup
```

- **[Check](lean-tools.md#validate-a-change)** runs the project checks. `/check plan` previews the selection. Use `/check local` or `/check local plan` in this repo for uncommitted work only.
- **[Review](lean-tools.md#review-a-change)** asks one read-only reviewer to inspect local edits using the [installed helper](quickstart.md#native-v2-profile). Try `/review staged` for the index or `/review branch` for commits.
- **[Handoff](lean-tools.md#hand-off-work)** summarizes this chat. `/handoff task_123` adds one Codememory read.
- **[Pickup](codememory-workflow.md#choose-one-read)** reads the worktree’s saved task with `oc`. Choose another read with `/pickup next`, `/pickup task_123` or `/pickup session_123`. It does not reopen the chat.

OpenCode supplies built-ins such as `/models`, `/new` and `/fork`. See
[optional V2 tools](index.md#optional-v2-tools) for ideas, persistent mode
and assets. Use `opencode mcp list` for [native MCP controls](https://opencode.ai/docs/mcp-servers/).
All bundled MCP servers start disabled.

## Standalone scripts

Run Python tools in a shell from the checkout. Some usage messages and [design contracts](../instructions/)
use short labels such as `/session doctor`. Run that example in the shell as
`python3 scripts/session_command.py doctor`. These scripts do not register
additional shortcuts in OpenCode.

### Standalone settings

`make quality-status` shows the active quality profile and settings path. Tools that
use layered settings read `my_opencode.json` then `my_opencode.jsonc` under
`~/.config/opencode/`, then the same two names under `./.opencode/`. Later
values win. Edits go to the highest-priority file read, or to
`~/.config/opencode/my_opencode.json` on the first write.

Set `OPENCODE_CONFIG_PATH` to an existing standalone settings file to use
only that file. Keep the native profile separate: the writers reject
`opencode.json`, `opencode.jsonc` and `lean-v2.json` as destinations.

### Session digests

Use `python3 scripts/session_digest.py show` to read the last local summary.
`python3 scripts/session_digest.py run --reason manual` records a digest and
updates the session index. It no longer runs external commands from hooks.
Run a manual digest only with all other digest and index writers excluded
throughout the operation. See [session-sidecar privacy](runtime-db-schema.md#session-sidecar-privacy).

### Devtools restrictions

**Playwright CLI safety hold:** Do not run live
`python3 scripts/devtools_command.py install playwright-cli` or retry it until cache-write authority and
no-clobber publication are qualified. Preserve the existing Playwright CLI cache, npm
config files, and attestation files; do not clean or repair them as a shortcut.
Synthetic tests showed that an attestation-stage symlink or a hardlinked npm
config can overwrite and change permissions on a file outside the cache. No
live file or package was involved. Package provenance checks do not establish
filesystem write authority.

For browser-first work, use a backend only after independently confirming it is
safe for the state that must be preserved. The optional Playwright CLI target is
not part of `install all`; that does not qualify it for live installation.

**Safety hold:** Do not run live ast-grep installation, retries, recovery, or
version probes, including `python3 scripts/devtools_command.py install ast-grep` and
`python3 scripts/devtools_command.py install all`, until process containment, bounded draining, and
recovery ownership and cleanup are qualified.
Preserve existing ast-grep journals, staged files, and managed artifacts; do not
manually remove them as a recovery shortcut.

A version process whose leader has exited can leave a group that the current
teardown cannot authenticate, and permission errors are not handled reliably.
Downloader cleanup can also wait without a deadline after a timeout.
A mock-only test demonstrated the signal path, not that an unrelated process
was actually signalled. Separately, a synthetic same-UID test with a valid
journal showed that recovery can unlink a file moved from outside the cache
under an expected stage name. No live file was involved. A journal, pathname,
or metadata check does not prove stage ownership or make a later unlink atomic.

`python3 scripts/devtools_command.py status` and `python3 scripts/devtools_command.py doctor` inspect managed ast-grep and Playwright
CLI state; avoid them on live state that must be preserved or remain unaccessed.
They may still recommend the held installers: disregard those recommendations.

### Background restrictions

**Background safety hold:** Do not run live `python3 scripts/background_task_manager.py enqueue`, `start`, `run`,
`cancel`, `reconcile`, or `cleanup`, including workflows such as
`start-work background mode` and `python3 scripts/start_work_command.py --background` that enqueue indirectly. A
swarm handoff with `--bg-command` also starts background work. Stored artifact
paths can lead to unowned file writes or truncation, and process identity checks
are not atomic with signals. Do not use `python3 scripts/background_task_manager.py read` or `python3 scripts/background_task_manager.py status <id>` on
untrusted job records: a stored path can disclose another file's contents.
These issues were confirmed with synthetic fixtures, not live jobs.

Other `background manager` diagnostics and listing commands read or initialize the store even
without job writeback. The lock now refuses observed symlinks, hardlinks,
nonregular files, unsafe parent paths, and non-private existing locks without
repairing them. Index access also rejects unsafe or non-`0600` existing files
and indexes larger than 16 MiB, without repairing or deleting them. These
checks do not make subsequent pathname-based store access or
noncooperating writers safe. Avoid these commands on live state that must be
preserved. `make doctor` includes a background
doctor check, and `python3 scripts/agent_pool_command.py health` invokes background status, so they have
the same risk. `python3 scripts/health_command.py`,
`python3 scripts/health_command.py status`, and `python3 scripts/health_command.py drift` may refresh by reading the background job
index; some swarm lane operations also read linked job records. Avoid those
paths when records are untrusted. Health derives its index path from the config
write path; setting `MY_OPENCODE_BG_DIR` alone does not isolate that read.
