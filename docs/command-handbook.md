# Command handbook · OpenCode V1

> [!NOTE]
> **Using V2?** Go to the [command finder](https://dmoliveira.github.io/my_opencode/#commands)
> or [lean tools](lean-tools.md). Identically named commands like `/review`
> behave differently in the two versions.

These [V1 templates](../optional/commands.json) are **optional**. Default
installs register none of them. For direct use, run the matching script,
for example `python3 scripts/mcp_command.py status`.

| I need to… | Go to |
| --- | --- |
| Look up a name | [Complete command index](#complete-slash-command-index) · [Recommended flows](#recommended-flow-map) |
| Configure tools | [MCP](#mcp-control-inside-opencode-) · [Plugins](#plugin-control-inside-opencode-) · [Gateway](#plugin-gateway-controls-) · [KVForge](#kvforge-native-connect) |
| Resume work | [Digests](#session-digest-inside-opencode-) · [Session handoff](#session-index-and-handoff-inside-opencode-) · [Shared memory](#shared-memory-inside-opencode-) |
| Coordinate delivery | [Claims](#claims-and-workflow-coordination-) · [Release readiness](#delivery-and-release-readiness) · [Notifications](#notification-control-inside-opencode-) |
| Work on a design | [Images](#design-and-image-workflows-) · [OX prompts](#ox-prompt-pack-namespace) |

⚠️ Read the [safety holds](quickstart.md#safety-holds-for-optional-tools)
before running diagnostics, installers, digest writers or background tools.

## MCP control inside OpenCode 🧠

An MCP server connects OpenCode to external tools. All managed servers
start disabled. Use `/mcp status` to inspect the legacy config, then pick
a [profile](#mcp-profiles) or enable one server by name. For example:

```text
/mcp status
/mcp help
/mcp doctor --json
/mcp profile research
/mcp enable google-drive
/mcp disable google-drive
/mcp profile minimal
```

### MCP profiles

| Profile | Managed servers |
| --- | --- |
| `minimal` | Disable all managed entries. |
| `research` | `context7`, `gh_grep` |
| `web` | `playwright`, `exa_search` |
| `ghgrep` or `exa` | `gh_grep` or `exa_search`, respectively |
| `context7`, `playwright`, `github`, `miro`, `google-drive` | The single server with that name. |
| `all` | All seven servers, including Miro. |

The helper edits its resolved legacy config. It refuses `mcp.servers` layouts
(including a V1 server named `servers`). A config edit alone doesn’t verify
the running service. For V2 use `opencode mcp list` and [native controls](https://opencode.ai/docs/mcp-servers/).

`firecrawl` is retired. `/mcp disable firecrawl` changes only `enabled` on an
existing entry, without printing the custom command or URL. Enable requests
fail without rewriting the config.

### Devtools restrictions

**Playwright CLI safety hold:** Do not run live
`/devtools install playwright-cli` or retry it until cache-write authority and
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
version probes, including `/devtools install ast-grep` and
`/devtools install all`, until process containment, bounded draining, and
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

`/devtools status` and `/devtools doctor` inspect managed ast-grep and Playwright
CLI state; avoid them on live state that must be preserved or remain unaccessed.
They may still recommend the held installers: disregard those recommendations.
`/auto-slash execute` can route a devtools install request with no target to
`install all`. Do not execute such requests while the hold applies; preview-first
can be disabled, so execution without `--force` is not always a preview.
`/auto-slash doctor --json` may also suggest executing `/doctor`; disregard that
suggestion when the background state must be preserved.

The managed installer targets only pinned Darwin arm64 `ast-grep 0.45.0`;
other host tools remain observation/manual-only. Git hooks use the resolved
local `pre-commit` executable only.

Reuse a session only when its backend is independently safe, and close only the
session you opened. Do not use a close command that implicitly installs a package.

Use `close-all` or `kill-all` only in a disposable sandbox with a fully owned `HOME`, cache, and process group. Do not install external CLI skill bundles.

### Browser tools

Use the Playwright MCP when you need integrated network, storage, assertion,
vision or PDF tools:

```text
/browser ensure --json
/mcp profile playwright
```

`/browser ensure --json` switches the selected provider to `playwright` and
reports missing dependencies. `/browser doctor --json` and `/mcp doctor --json`
report configuration and capabilities. For repeated interactions, an already
verified CLI can reduce output. See [browser workflows](agent-browser.md)
and [test scenarios](playwright-ux-scenarios.md).

### Connect Miro

Use `/mcp enable miro` or `/mcp profile miro` for `https://mcp.miro.com/`.
The first connection opens Miro OAuth. Select the target team. This config
stores no token or authorization header. See [Miro’s connection guide](https://developers.miro.com/docs/connecting-to-miro-mcp.md).

## Plugin control inside OpenCode 🔧

Managed profiles remove exact retired curated entries from the helper's legacy configuration:

```text
/plugin status
/plugin help
/plugin doctor
/plugin doctor --json
/plugin setup-keys
/plugin profile lean
/plugin disable notifier
/plugin disable morph
/plugin disable worktree
/plugin disable all
```

`notifier`, `morph`, and `worktree` are retired, disable-only aliases. Plugin enable requests reject them instead of introducing an unpinned or privileged in-process dependency. Legacy `stable` and `experimental` profile arguments remain accepted but normalize to `lean`.

Applying a managed profile removes exact retired string or tuple entries while preserving gateway entries, manually managed unknown plugins, malformed entries, tuple options, and relative order. `/plugin doctor` fails while an exact retired entry remains and reports normalized package names only; option objects are never printed. `/plugin setup-keys` reports that managed profiles require no external plugin credentials.

The helper reports and edits its own resolved legacy `plugin` layers, not every OpenCode configuration source or a running service. It refuses status, doctor, setup-keys, profile, and disable when those layers contain a native or ambiguous `plugins` key; manage native V2 entries in the intended configuration and verify the intended service separately. A successful legacy edit does not prove a plugin unloaded. The V1 gateway plugin is incompatible with V2, so these controls do not establish that gateway hooks are active.

Repository worktree commands own branch and PR lifecycle. Add a third-party plugin only after reviewing and pinning an immutable release, its permissions, and any code or data egress.

## Concise / caveman mode

```text
/gateway concise status
/gateway concise doctor
/gateway concise set lite
/gateway concise set full
/gateway concise review
/gateway concise commit
/gateway concise default lite
/gateway concise off
/gateway concise compress
```

Supported modes: `off`, `lite`, `full`, `ultra`, `review`, `commit`.

- `review` keeps one-line, blocker-first review guidance active for the current runtime session.
- `commit` keeps terse, why-focused commit-message guidance active for the current runtime session.
- `compress` is a one-shot alias to the memory lifecycle compression flow.
- The effective mode is visible through `/gateway concise status` and `/gateway status`.
- `/gateway concise default <mode>` changes the repo-level sidecar default for future sessions in the current repo.

## KVForge native connect

```text
/kvforge-models --json
/kvforge-connect --json
/kvforge-connect --name kvforge-gpt-5-4-mini --json
/kvforge-connect --model kvforge/gpt-5.4-mini --mode assist --json
```

- `/kvforge-models` lists the KVForge server records currently discovered from `~/.kvforge/server.json` and `~/.kvforge/servers/*.json`.
- `/kvforge-connect` writes the native OpenCode provider/model config plus gateway sidecar connection details for the selected KVForge server.
- Selection precedence is: explicit `--name` > explicit `--model` > current running singleton server.
- Native OpenCode `/models` and `/connect` remain available for provider/model selection and authentication.

Quick taxonomy:

| Category | Values | Scope |
|---|---|---|
| repo default | `off`, `lite`, `full`, `ultra` | future sessions in current repo |
| active session mode | `lite`, `full`, `ultra`, `review`, `commit` | current runtime session |
| one-shot alias | `compress` | single command run |

## Design and image workflows 🎨

Use `/ox-design` to plan an asset and `/image` to create it. See the
[design workflow](image-design-workflow.md) for provider and output choices.

```text
/ox-design --goal "explore a calmer onboarding direction"
/ox-design --focus wireframes,icons,palette
/image status
/image access --json
/image preference show --json
/image preference set codex-experimental
/image location show --json
/image location set cwd-artifacts
/image doctor --json
/image setup-keys
/image prompt --kind wireframe --subject "mobile onboarding" --goal "reduce clutter" --json
/image generate --kind icon --subject "settings gear" --style "minimal, rounded, monochrome" --json
/image generate --provider codex-experimental --kind mockup --subject "mobile onboarding" --goal "cleaner hierarchy" --json
```

Use `/ox-design` for concepting, artifact planning, and image-ready prompt generation.

Use `/image` for explicit image generation into `artifacts/design/`.

Important: `/image` defaults to the OpenAI API path via `OPENAI_API_KEY`; ChatGPT plan access alone does not automatically enable that default path. A separate opt-in `codex-experimental` provider can use your local signed-in Codex session when available.

If you prefer Codex locally, use `/image preference set codex-experimental`. Precedence is: explicit `--provider` > `OPENAI_IMAGE_PROVIDER_PREFERENCE` env > repo-local preference file > hardcoded default.

Output precedence is: explicit `--output` > explicit `--output-location` > `OPENAI_IMAGE_OUTPUT_LOCATION_PREFERENCE` env > repo-local location preference file > hardcoded default.

If you prefer images under the folder where the AI is running, use `/image location set cwd-artifacts`. If you prefer Desktop, use `/image location set desktop`.

Preferred safe key storage for this setup: use your local `sk` Keychain flow, then export `OPENAI_API_KEY` only into the current shell right before `/image` usage.

Use `/ox-ux` or `/browser` when the real implemented UI needs browser-first validation.


## Notification control inside OpenCode 🔔

```text
/notify status
/notify help
/notify doctor
/notify doctor --json
/notify inbox
/notify inbox --limit 10 --json
/notify profile all
/notify profile quiet
/notify profile focus
/notify profile sound-only
/notify profile visual-only
/notify enable all
/notify disable all
/notify enable sound
/notify disable visual
/notify disable complete
/notify enable permission
/notify channel question sound off
/notify channel error visual on
```


`/notify` writes preferences into layered config under `notify` (or `OPENCODE_NOTIFICATIONS_PATH` when explicitly set):
- global: `enabled`
- channel: `sound.enabled`, `visual.enabled`
- event: `events.<type>`
- per-event channel: `channels.<type>.sound|visual`

`/notify inbox` reads the repo-local gateway event audit feed from `.opencode/gateway-events.jsonl` (or `MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH` when set). Enable gateway event auditing with `MY_OPENCODE_GATEWAY_EVENT_AUDIT=1` before starting a compatible gateway to populate inbox entries. After an audited session, `/gateway continuation report` summarizes recorded `todo-continuation-enforcer` activity.

For runtime AI-output injection work, treat the gateway event audit as the fastest way to identify the real render path instead of guessing from nearby lifecycle names. The practical mapping from the timestamp fix is:
- `experimental.chat.messages.transform`: mutate message history or synthetic context before the model call
- `experimental.chat.system.transform`: mutate the system prompt before the model call
- `experimental.text.complete`: mutate the final rendered assistant text that `opencode run` prints to the terminal
- `message.updated` / `message.part.updated` / `message.part.delta`: useful for debugging streaming and message lifecycle state, but not reliable as the final `opencode run` print surface
- `session.idle`: end-of-turn lifecycle signal; too late for terminal text injection in the reproduced timestamp case

Recommended runtime-injection debug loop:
- run `python3 scripts/gateway_command.py status --json` and confirm `runtime_mode` is `plugin_gateway`
- enable audit with `MY_OPENCODE_GATEWAY_EVENT_AUDIT=1`
- smoke test with `opencode run "Tell me one short random fact."`
- inspect `.opencode/gateway-events.jsonl` for the event type that actually fires on the rendered path you care about
- if `opencode run` output is the target, start with `experimental.text.complete` before trying lower-level lifecycle events

The terminal timestamp work uses `experimental.text.complete` in `plugin/gateway-core/src/index.ts` and `plugin/gateway-core/src/hooks/assistant-message-timestamp/index.ts`. Use that pair as the reference example for future runtime output decoration. As of 2026-08-04, the timestamp hook is render/lifecycle-only: it must not mutate `experimental.chat.messages.transform`, because transform-time clocks mislabel stored replies and add dynamic provider input.

For human-written assistant progress lines in this repo's operating model, prefer host-clock timestamps over inferred timestamps. If you prefix a status line with a time, fetch it from the machine first (for example `date "+%Y-%m-%d %H:%M:%S %Z"`). If that lookup is unavailable, omit the timestamp rather than guessing.

## Bounded Git and GitHub probes

Read-only Git/GitHub guards, status checks, and capped metadata lookups use explicit operation policies. Timeouts, missing executables, launch errors, and invalid timeout configuration have distinct operation-specific reason codes. Security gates fail closed; best-effort collectors keep their previous fallback fields and add diagnostics where their payload supports them. Full diffs, arbitrary release-range logs, mutations, installers, and user-driven subprocesses are not routed through this policy.

| Class | Environment override | Default | Hard cap |
| --- | --- | ---: | ---: |
| Git probe | `MY_OPENCODE_GIT_PROBE_TIMEOUT_SECONDS` | 5s | 30s |
| Git status/fingerprint | `MY_OPENCODE_GIT_STATUS_TIMEOUT_SECONDS` | 15s | 60s |
| Capped Git metadata | `MY_OPENCODE_GIT_METADATA_TIMEOUT_SECONDS` | 20s | 60s |
| GitHub probe | `MY_OPENCODE_GITHUB_PROBE_TIMEOUT_SECONDS` | 10s | 30s |
| GitHub metadata | `MY_OPENCODE_GITHUB_METADATA_TIMEOUT_SECONDS` | 30s | 120s |

When set, an override must be a finite positive number no greater than its hard cap. Empty, nonnumeric, zero, negative, non-finite, or over-cap values fail the operation rather than restoring an unbounded call. On timeout, the bounded runner starts the invoked `git` or `gh` command in an isolated process group, terminates that group, and waits for the direct child before returning the reason. This contains descendant processes such as credential or SSH helpers on POSIX hosts; Windows uses a new process group with direct-child fallback when group termination is unavailable.

The gateway's isolated executable-version probe also uses this runner. `MY_OPENCODE_VERSION_PROBE_TIMEOUT_SECONDS` defaults to 5 seconds and cannot exceed 5; termination and cleanup add a short grace period. Processes that deliberately escape the process group or Windows job are outside this containment boundary. The probe checks the selected CLI, not a separate service.

## Session digest inside OpenCode 🧾

Use `/digest show` to read the latest summary. Run a manual digest only
after excluding other digest and index writers for the entire operation.

```text
/digest run --reason manual
/digest run --reason manual --run-post
/digest show
/digest doctor
/digest doctor --json
```


The digest command writes to `~/.config/opencode/digests/last-session.json` by default.

Automatic digest-on-exit is disabled by default. Do not opt in unless other
digest and index writers, including noncooperating hooks, can be excluded for
the whole operation. The optional wrapper setting is:

```bash
MY_OPENCODE_AUTO_DIGEST=1 ~/.config/opencode/my_opencode/scripts/opencode_session.sh
```

Optional environment variables:
- `MY_OPENCODE_AUTO_DIGEST` enables the exit digest when set to `1` (default `0`)
- `MY_OPENCODE_DIGEST_PATH` custom output path
- `MY_OPENCODE_DIGEST_HOOK` command to run after digest is written
- `DIGEST_REASON_ON_EXIT` custom reason label (default `exit`)
- `MY_OPENCODE_GATEWAY_EVENT_AUDIT` audit toggle for hook diagnostics (`opencode_session.sh` defaults to `0`; set `1` to opt in)
- `MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH` audit output path (defaults to `.opencode/gateway-events.jsonl` in the launch directory)
- `MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BYTES` max audit file size before rotation (`opencode_session.sh` defaults to `8388608`)
- `MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BACKUPS` rotated audit backup count (`opencode_session.sh` defaults to `5`)

When `--run-post` is used, digest also evaluates `post_session` config and stores hook results in the digest JSON.

## Session index and handoff inside OpenCode 📚

Start with `/session list` to find a conversation. For a short summary
and suggested next steps, use `/session handoff` with the latest session
or pass `--id`. Use `--launch-cwd` for another worktree and `--fork` to branch.

```text
/session list --json
/session show <session-id> --json
/session search <query> --json
/session handoff --json
/session handoff --launch-cwd ../my_opencode-wt-task --fork --json
/session doctor --json
/session doctor --stale-cursor <opaque-cursor-from-prior-json-response> --json
/session snapshot-runtime --json
/session snapshot-runtime --output-dir ~/.local/state/my_opencode/runtime-history-snapshots --full-integrity-check --json
/session repair-sidecars --json
/session repair-sidecars --apply --json
/session repair-runtime-permissions --json
/session repair-runtime-permissions --apply --json
```

`/session show`, `/session current`, and `/session handoff` fail when multiple
parsed index rows have the selected ID; they do not choose a row. Unredacted
output uses `session_index_duplicate_id`; redacted handoff reports the fixed
`session_index_unavailable` error. This read-time check is not proof of
uniqueness in other artifacts or after a later write.

<details>
<summary><strong>Diagnose a stale session, repair permissions or verify a runtime backup</strong></summary>

`/session doctor` inspects the active digest and session index without changing them. `/session repair-sidecars` previews permission repairs and exits nonzero while a repair is needed. Add `--apply` to narrow a safe current-user-owned regular single-link file to `0600`. The command never changes content, inode identity, quarantine artifacts, lock files, or directories. It refuses aliases, unsafe targets, and modes such as `0400` that would require adding owner permissions. If one target changes before a later repair fails, the result reports `partial=true` and does not restore permissive bits.

Stale runtime findings in `/session doctor --json` are paginated in fixed per-class chunks: up to 20 rows for each of five finding classes and up to 100 rows in one response. When `stale_findings_has_more` is true, pass the opaque `stale_findings_next_cursor` back with `--stale-cursor` and `--json`; cursor input is JSON-only. Do not decode or edit it. A continuation reuses the original scan clock and stale threshold, so omit `--stale-seconds` or repeat the same value. The cursor is bound to the resolved database path and is not an authentication token, but it is local-sensitive because its encoded payload includes session identifiers; do not publish it.

`stale_findings_page_count` is the sum of the five stable keys in `stale_findings_page_counts`. `stale_findings_truncated=true` means this response omitted rows that can be requested with the non-null cursor. `stale_findings_pagination_complete=true` means a successful cursor chain is exhausted. Invalid cursors fail before SQLite opens; missing/incompatible stores, timeout, and query failures return no partial page or continuation cursor. Pages are independent read-only transactions, not one persistent SQLite snapshot, so active-row updates can move, skip, or repeat a finding across a boundary; see `docs/runtime-db-schema.md` for the exact keyset semantics.

Session and gateway doctor suggest stale-repair previews only after a successful
scan page (`runtime_db_scan_complete=true`). This is not proof that all pages
were inspected or authorization to apply a repair. Preview does not apply repairs
and may exit nonzero when candidates need attention. Inspect the candidates and
choose a scope before any explicit apply; generic-session apply also requires
`--include-generic --confirm-generic`. SQLite reads may update transient WAL
coordination bytes, as described in `docs/runtime-db-schema.md`. Apply refuses
blocked or unverified runtime paths and creates a private no-clobber backup,
but pathname checks do not prove quiescence or exclude same-UID replacement
races. Stop the owner and verify recovery before any explicit repair.

`/session doctor` also reports the active runtime SQLite directory, database, WAL, and SHM permission states. `/session repair-runtime-permissions` previews only that doctor-resolved active path; an explicit `--db-path` must match current runtime resolution. Apply narrows the runtime directory to `0700`, then the database and every present WAL/SHM generation to `0600` through `O_NOFOLLOW`, descriptor identity checks, and `fchmod`. It never replaces files, writes SQLite content, or broadens owner permissions. Missing databases, unsafe authority, linked or foreign targets, and persistent WAL/SHM churn fail closed. A partial result records every completed narrowing and never restores broader modes automatically. Stop OpenCode and retry if active sidecar churn cannot converge within the fixed bound.

`/session snapshot-runtime` creates a consistent SQLite Online Backup of only the doctor-resolved active runtime database. The default destination is `${MY_OPENCODE_RUNTIME_SNAPSHOT_OUTPUT_DIR:-${XDG_STATE_HOME:-~/.local/state}/my_opencode/runtime-history-snapshots}`; an explicit `--db-path` must still match active resolution. Each atomically published `0700` bundle contains exactly `runtime.sqlite3` and `manifest.json`, both `0600`. The manifest records the source observations and SQLite metadata, selected OpenCode validator version, byte count, SHA-256, durations, capacity checks, consistency check, and limitations. Only identified V1 executables support the current application validation; V2 and unidentifiable versions fail without publishing a bundle. The selected executable's version does not identify a separately running source service. Use `--full-integrity-check` when the longer full check is required; the default is `quick_check`.

Preflight requires room for the backup, a disposable validation copy, 1 MiB of metadata allowance, and at least 64 MiB or 10% reserve. Backup, manifest creation, hashing, and consistency checks stay bound to open staging descriptors. Before publication, the command streams the backup into an isolated XDG/HOME/TMPDIR sandbox and opens that copy with the installed OpenCode binary. That application check proves readability only, not supported restoration. A completed Online Backup reflects one consistent state reached during the operation, not necessarily invocation-start state. Normal WAL-reader coordination may update transient source SHM read marks, but the command does not write runtime database or WAL content. Pre-publication failures remove only identity-tracked partial/sandbox artifacts. Publication uses an atomic no-replace rename. A post-rename durability failure reports `committed=true`, `durability=uncertain`, and the bundle path; inspect that bundle before retrying.

Digest and index readers require private sidecars before parsing them. A permissive corrupt index therefore needs two explicit steps: run `/session repair-sidecars --apply --json` to narrow its mode, then run `/digest run --reason manual` to classify and preserve the unchanged corrupt bytes. An existing digest that is malformed, invalid UTF-8, or not a JSON object is left unchanged and causes digest runs to fail before hooks or publication; inspect and recover it separately. Digest publication uses two atomic generations around the independent index update; a final digest failure does not roll back an index that already committed. Observed content or identity changes during the post-session hook or before publication cause failure instead of an intentional overwrite; the final hook is rechecked without another built-in rewrite.

These bounded content checks and cooperative locks are observations, not an
atomic compare-and-swap. A noncooperating writer can change a sidecar during a
read or after its last check and before replacement. Exclude such writers for
the entire digest/index operation; do not rely on fingerprint matches to prove
that concurrent changes cannot be lost. Hooks must not continue writing after
they return.

If `/digest run` detects a corrupt session index, it leaves the active bytes unchanged and exits nonzero. When source and destination safety checks pass, it stores an owner-only hash-addressed copy under `${XDG_STATE_HOME:-~/.local/state}/my_opencode/quarantine/session-index` and reports stable recovery metadata; collisions or unsafe paths fail closed without claiming preservation. Set `MY_OPENCODE_SESSION_INDEX_QUARANTINE_DIR` only to another private location outside active configuration. Stop index writers, inspect any reported local copy/checksum, repair or replace the active index from a verified source, then run `/digest run --reason manual` and `/session doctor --json`. Session readers never create quarantine artifacts; `--redact` failures expose only `session_index_unavailable`.

For direct inspection, see the [runtime database schema](runtime-db-schema.md).

</details>

## Delivery and release readiness

For a handoff or shipping decision, run just the delivery, ship, release-train
and hotfix checks:

```text
/doctor run --profile ops --json --brief
```

Read `ops_readiness.latest.delivery.status` and
`ops_readiness.latest.ship.latest_delivery.handoff_to` for the latest handoff.
The exit code and `result` cover the selected checks only. Inspect `checks`
for `SKIP` when an optional backend is missing. The ops profile does not run
the background doctor.

`--json --brief` works with `ops`, `core` and the default `full` profile.
It keeps check verdicts, exit codes, warnings, problems and readiness, but
omits raw child output, nested reports and release history. Drop `--brief`
for the detailed evidence. Omitting `--profile ops` runs the full diagnostic,
including the background check described below.

## SQLite store doctor

Use the focused store dashboard when one diagnosis must cover every local persistence boundary:

```text
/doctor sqlite
/doctor sqlite --json
```

| Store in the JSON report | Source |
| --- | --- |
| `runtime_history` and `session_sidecars` | One `/session doctor` scan |
| `shared_memory` | Read-only preview |
| `codememory` | `oc plan doctor` in this worktree |

The command never creates a missing database. `FAIL` takes precedence
over `WARN`. Warnings exit successfully so an uninitialized store isn’t
mistaken for corruption. Use `quick_fixes` through the owning command;
never hand-edit a SQLite file.

## Shared memory inside OpenCode 🧠

`/memory` stores notes locally. `/memory-lifecycle` maintains the same
SQLite database, `~/.config/opencode/my_opencode/runtime/shared_memory.db`
by default.

```text
/memory add --title "Release decision" --content "Use release-train rollups first" --tags release,ops --json
/memory find "release rollups" --json
/memory recall --json
/memory pin <memory-id> --json
/memory summarize --json
/memory promote --source all --json
/memory doctor --json
/memory-lifecycle cleanup --older-days 30 --scope repo --dry-run --json
/memory-lifecycle compress --scope repo --namespace <exact-namespace> --dry-run --json
/memory-lifecycle import --path <verified-export.json> --conflict skip --json
/memory-lifecycle restore --id <memory-id> --json
/memory-lifecycle migrate --dry-run --json
/memory-lifecycle migrate --apply --json
```

### Preview, apply and recover

1. **Preview** cleanup and compression with `--dry-run`. Narrow the operation
   with a validated `--scope` and exact `--namespace`. Samples omit memory
   content but still contain sensitive local IDs.
2. **Export** to a private path before broad changes. Don’t assume an automatic
   export. Use `restore --id` for one archived note or import a verified export
   for a full rollback.
3. **Check the outcome** of an import: `transaction_outcome`, `commit_attempted`
   and `backup_path`. If the outcome is `unknown`, inspect and export current
   state before retrying. The commit may already be durable.

Import validates both active and archived rows before opening SQLite. On
apply, it publishes a pre-import export atomically and runs the database backup
and writes in one transaction. Database changes roll back if import fails.

Migration previews by default. Only the known versionless/v0 schema can accept
the v1 marker with `--apply`. Unknown, newer or incompatible stores fail before
WAL, DDL, FTS or data writes.

### Promote a local record

`/memory promote` reads local digests, the session index, workflow history,
claims and saved doctor reports without external requests. It adds `memory-ref:`
links between notes that share session context. Unsafe, malformed, oversized
or database-aliased digest and index files fail before SQLite can create or
change the database, WAL, SHM or journal.

## Claims and workflow coordination 🧩

See the [operator playbook](operator-playbook.md) for common sequences.
Read the [background restrictions](#background-restrictions) before using
commands that interact with jobs.

```text
/claims claim issue-101 --by agent:orchestrator --json
/claims claim issue-202 --role coder --json
/claims handoff issue-101 --to human:alex --json
/claims accept-handoff issue-101 --json
/claims reject-handoff issue-101 --reason "needs context" --json
/claims expire-stale --hours 48 --apply --json

/reservation status --json
/reservation set --own-paths "plugin/gateway-core/src/**" --active-paths "plugin/gateway-core/src/**,docs/**" --writer-count 2
/reservation export
/reservation clear

/workflow template init ship --json
/workflow validate --file <workflow.json> --json
/workflow run --file <workflow.json> --json
/workflow run --file <workflow.json> --execute --json

/workflow validate --file workflows/ship.json --json
/workflow run --file workflows/ship.json --json
/workflow run --file workflows/ship.json --execute --json
/workflow status --json
/workflow swarm plan --objective "Ship shared memory" --lanes 3 --claim-ids issue-301 --writer-paths scripts/*.py --json
/workflow swarm plan --objective "Custom graph" --graph-file workflows/swarm-custom.json --claim-ids issue-301 --json
/workflow swarm status --json
/workflow swarm doctor --json
/workflow swarm handoff --lane-id lane-2 --to agent:review-1 --json
/workflow swarm accept-handoff --lane-id lane-2 --by agent:review-1 --bg-command "python3 scripts/selftest.py" --json
/workflow swarm complete-lane --lane-id lane-2 --summary "Review completed" --json
/workflow swarm fail-lane --lane-id lane-3 --reason "Verification failed" --json
/workflow swarm reset-lane --lane-id lane-3 --json
/workflow swarm retry-lane --lane-id lane-3 --json
/workflow swarm resolve-failure --lane-id lane-3 --json
/workflow swarm rebalance --lane-id lane-2 --json
/workflow swarm close --reason "manual close" --json
/workflow resume --run-id wf-20260224091500 --execute --json
/workflow stop --reason "manual intervention" --json

/daemon tick --claims-hours 24 --json

/delivery start --issue issue-900 --role coder --workflow <workflow.json> --execute --json
/delivery status --json
/delivery handoff --issue issue-900 --to human:alex --json
/delivery close --issue issue-900 --json

/audit status --json
/audit list --limit 20 --json
/audit report --days 7 --bucket week --json
/audit export --path ./runtime-audit-export.json --json

/governance profile strict --json
/governance authorize workflow.execute --ttl-minutes 30 --json
/governance status --json

/intent research --file <request.json> --root <repository> [--ingress-file <envelope.json>]
/intent plan --file <wrapper.json> --root <repository> [--ingress-file <envelope.json>]
/intent schema --json
/intent preview --file <proposal.json> --json
/intent apply --file <proposal.json> --json
/intent doctor --json
```


`/claims claim --role <role>` auto-assigns the least-loaded active agent from `/agent-pool` for that role.
`/workflow run` now supports dependency-aware step ordering (`depends_on`) and records per-step execution results (status, timestamps, failure reason codes). Use `--execute` to run guarded command steps.
`/intent research` collects bounded local file evidence with at most two read-only workers. The calling agent synthesizes a typed proposal; `/intent plan` verifies source/ingress binding, fresh evidence and complete record/link assessments, then returns an advisory artifact. These offline stages emit JSON and do not call providers, subprocesses, Codememory or state writers. Extract only `report.artifact.proposal` for the separate coordinator preview/apply flow. Schemas, limits and cancellation semantics are in `docs/specs/intent-control-plane.md`.

`/intent preview|apply` is the explicit manual intake coordinator. The MVP accepts fresh add-only proposals with at most ten combined records and links, rejects title collisions, writes a private prepared receipt, and applies the deterministic graph fragment through one idempotent Codememory batch operation. It does not enable automatic chat hooks or task execution.
Operator-only binary, config, state-directory, and actor overrides are environment variables documented in `docs/specs/intent-control-plane.md`; `/intent` does not accept executable or state-path overrides as command arguments.

### Background restrictions

**Background safety hold:** Do not run live `/bg enqueue`, `start`, `run`,
`cancel`, `reconcile`, or `cleanup`, including workflows such as
`/start-work-bg` and `/start-work --background` that enqueue indirectly. A
swarm handoff with `--bg-command` also starts background work. Stored artifact
paths can lead to unowned file writes or truncation, and process identity checks
are not atomic with signals. Do not use `/bg read` or `/bg status <id>` on
untrusted job records: a stored path can disclose another file's contents.
These issues were confirmed with synthetic fixtures, not live jobs.

Other `/bg` diagnostics and listing commands read or initialize the store even
without job writeback. The lock now refuses observed symlinks, hardlinks,
nonregular files, unsafe parent paths, and non-private existing locks without
repairing them. Index access also rejects unsafe or non-`0600` existing files
and indexes larger than 16 MiB, without repairing or deleting them. These
checks do not make subsequent pathname-based store access or
noncooperating writers safe. Avoid these commands on live state that must be
preserved. `/doctor`, `/doctor status`, and `/doctor run` include a background
doctor check, and `/agent-pool health` invokes background status, so they have
the same risk. `/health`,
`/health status`, and `/health drift` may refresh by reading the background job
index; some swarm lane operations also read linked job records. Avoid those
paths when records are untrusted. Health derives its index path from the config
write path; setting `MY_OPENCODE_BG_DIR` alone does not isolate that read.

Background cancellation and cleanup leave records with missing process-start
fingerprints in `reconciling` rather than signalling the recorded PID. A worker
stopping its own command collects the child's exit status while checking the
whole process group. This avoids waiting on a zombie leader on macOS. A live
descendant still keeps the group active. On Linux a live group leader is
enough to establish liveness; otherwise the manager checks the other group
members. If a target exits during identity verification, a fresh liveness
check can confirm it stopped. A live mismatch still prevents signalling
and leaves cancellation unresolved. Identity checks are not atomic with
signals, and a leaderless process group's origin is
not verified. See `docs/specs/intent-control-plane.md` before relying on process
containment. Terminal record pruning and artifact deletion are deferred;
`/bg cleanup --json` reports `terminal_retention_mode` and
`terminal_retention_deferred` rather than deleting them. Records and files can
therefore accumulate; explicit cleanup exits nonzero when retention is deferred,
even though preceding stale-job or reconciliation changes are not rolled back.
Enqueue, start, run, and cancel can also trigger stale-job cleanup implicitly.
Other background artifact reads and writes still use stored paths without
established ownership or pathname-race guarantees.

### Swarm lanes

`/workflow swarm` builds a plan from workflows, claims, the agent pool and
reservations. A **lane** is one unit of work with dependencies (`depends_on`),
paths (`path_scopes`) and access rules. A custom `--graph-file` must be
acyclic and include valid lane metadata.

| Transition | Effect |
| --- | --- |
| `handoff`, `rebalance` | Change lane ownership. |
| `accept-handoff` | Activate a pending lane. The [background hold](#background-restrictions) applies even to allowlisted jobs. |
| `complete-lane`, `fail-lane` | Record the result and next action. If no lane remains active, the next planned lane moves to `handoff-pending`. |
| `reset-lane`, `retry-lane` | Return a failed lane to `planned` or `handoff-pending`, respectively. |
| `resolve-failure` | Perform the recommended recovery action. |

Parallel lanes require satisfied dependencies and disjoint paths.
Readers need `reservation-safe-read`. Writers use `writer-reserved` and
run serially except for allowlisted `implement` lanes: the activating owner
must match the reservation lease and any custom `lease_identity`.
Supply lease fields explicitly; `/reservation set` doesn’t generate them.

The background allowlist is limited to `make validate`, `make selftest`,
`make install-test`, `python3 scripts/selftest.py` and `python3 scripts/doctor_command.py`.

## Post-session hook inside OpenCode ✅

```text
/post-session status
/post-session enable
/post-session disable
/post-session set command make test
/post-session set timeout 120000
/post-session set run-on exit,manual
```


`/post-session` writes to layered config under `post_session` (or `MY_OPENCODE_SESSION_CONFIG_PATH` when explicitly set):
- `post_session.enabled`
- `post_session.command`
- `post_session.timeout_ms`
- `post_session.run_on` (`exit`, `manual`, `idle`)

Typical flow:
1. Configure command with `/post-session set command <your-test-or-lint-command>`
2. Enable with `/post-session enable`
3. Use wrapper `opencode_session.sh` so command runs automatically on exit/Ctrl+C
4. Optionally run now with `/digest run --reason manual --run-post`

## Notification policy profiles inside OpenCode 🛡️

```text
/notify policy status
/notify policy help
/notify policy profile strict
/notify policy profile balanced
/notify policy profile fast
```


`/notify policy` applies policy presets while writing policy metadata under `policy` and channel posture under `notify`.

## Plugin gateway controls 🔌

```text
/gateway status
/gateway enable
/gateway disable
/gateway doctor
/gateway doctor --fresh --json
/gateway doctor --deep --json
/gateway watchdog status
/gateway watchdog doctor
/gateway watchdog set --warning-threshold-seconds 60 --tool-call-threshold 12 --reminder-cooldown-seconds 60
/gateway watchdog disable
/gateway continuation report --minutes 120 --limit 10 --json
/gateway tune memory --json
/gateway recover memory --json
/gateway protection report --limit 20 --json
```

Notes:
- `/gateway enable` adds the direct built `gateway-core/dist/index.js` file entry to your config plugin list. It migrates older directory entries and preserves the first matching tuple's options.
- `/gateway enable` runs a safety preflight (built dist + required hook capabilities) and leaves the existing plugin configuration unchanged when preflight fails.
- `/gateway enable --force` can bypass missing build or hook checks, but cannot bypass an unverified OpenCode version or the V1 gateway's incompatibility with OpenCode V2.
- `install.sh` requires an identifiable OpenCode V1 executable and checks the tracked gateway-core build before linking the config; it refuses V2 before changing files. OpenCode `1.18.18` loads this entry without a standalone `bun` executable. The V1 gateway does not protect V2 sessions.
- Automatic memory recovery and new protection agents are disabled until process roles and stable identities can be verified. Existing watchers using this version run diagnostics only; separately installed code is unchanged.
- `/gateway status` and `/gateway doctor` run orphan cleanup before reporting runtime loop state.
- `/gateway watchdog status` shows the effective long-turn watchdog thresholds and any sidecar overrides.
- Progress pulses are off by default. `/gateway watchdog doctor` flags overly aggressive thresholds and missing cooldown protection.
- `/gateway watchdog set --warning-threshold-seconds <n> --tool-call-threshold <n> [--reminder-cooldown-seconds <n>]` writes long-turn watchdog overrides to `gateway-core.config.json` without editing the main OpenCode config.
- `/gateway watchdog enable` and `/gateway watchdog disable` toggle runtime progress pulse injection from the same sidecar config.
- `/gateway status --json` includes `mistake_ledger` and a bounded `hook_dispatch_latency` summary. The latency summary reads only valid aggregate records from the active audit file, omits audit timestamps, and never echoes arbitrary audit fields.
- `/gateway doctor --json` includes `hook_diagnostics` and reuses a fingerprinted successful direct-loader smoke for up to 15 minutes; cache entries contain only allowlisted status fields.
- `/gateway doctor --fresh --json` bypasses that cache and runs the real loader smoke once; use it after changing the OpenCode runtime or when diagnosing loader state.
- `/gateway doctor --deep --json` runs uncached, loader-only direct and tuple contract probes in isolated temporary homes. It never runs legacy serve/model probes, never reads or changes the direct-loader cache, and returns only allowlisted status fields. `--deep` and `--fresh` are mutually exclusive.
- `/gateway continuation report --json` summarizes audited `todo-continuation-enforcer` events by reason, stage and session. `assistant_message_open_todo_events` counts replies made while tasks were still open.
- See the [upstream differences](upstream-divergence-registry.md) for naming and behavior changes.

<details>
<summary><strong>Opt into event audits and interpret hook latency</strong></summary>

- `scripts/opencode_session.sh` defaults gateway event audit to `0`. Set `MY_OPENCODE_GATEWAY_EVENT_AUDIT=1` before launch to opt in, and optionally override the path with `MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH`. The wrapper's rotation settings apply when auditing is active.
- set `MY_OPENCODE_GATEWAY_DISPATCH_SAMPLE_RATE=<n>` to reduce noisy dispatch audit events (`message.*`, `session.*`, transform dispatch); `1` logs every event, default is `20`.

Hook dispatch latency measurement is aggregate-only and uses the existing local event-audit opt-in. `hookDispatchLatency.enabled` defaults to `true`, but the collector is inactive unless `MY_OPENCODE_GATEWAY_EVENT_AUDIT=1` was effective when the plugin initialized. Set `hookDispatchLatency.enabled=false` in `gateway-core.config.json` and restart OpenCode to roll it back without changing hook order or outcomes. `windowMs` defaults to 900000 and is clamped to 60000–3600000; `minimumSamples` defaults to 100 and is clamped to 20–10000.

Each completed window keeps only fixed latency buckets and aggregate outcome counts keyed by canonical hook ID and a coarse event class. Qualified series report histogram upper-bound estimates for p50/p95/p99 and become optimization candidates only when their same-event-class elapsed share is greater than 10% and p50 exceeds 10 ms, p95 exceeds 50 ms, p99 exceeds 250 ms, or the percentile overflows the 10000 ms bucket. A candidate is evidence for a separate optimization decision, not an automatic behavior change. Records never contain arguments, tool or command names, paths, prompts, content, errors, session IDs, raw unknown event types, individual durations, or window start/end times. This slice writes owner-private local audit records only; it does not export latency aggregates to OTLP.

Window rollover queues bounded background publication and never waits for audit I/O in hook dispatch. Loss counters are cleared only after the whole aggregate batch is written; rejected queues and failed writes carry into the next successful batch. Process exit can still discard the active partial window or queued records before that acknowledgement is durable. `hook_dispatch_latency.measurement_incomplete=true` means a series, detached window, or audit batch was dropped, rejected, or failed and the displayed measurement is not qualified for optimization. Status recomputes percentiles from the histogram and elapsed share from the persisted event-class denominator before accepting a record. It deduplicates the latest valid series from the active audit file only, returns at most 50, and exposes `runtime_collector_active=null` because the status process cannot assert how the live plugin initialized. Audit rotation applies to these records. To reset local history, stop OpenCode before deleting the active gateway audit and any rotated backups; that deletion removes all gateway audit history, not only latency aggregates.

Auditing adds CPU and file I/O overhead and grows the log. Disable it
after diagnosis to reduce disk activity.

</details>

## Delegation health summary 🧪

```text
/delegation-health status
/delegation-health status --minutes 120 --json
/delegation-health doctor
/delegation-health doctor --json
```

Notes:
- reads gateway audit events from `.opencode/gateway-events.jsonl` by default (or `MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH`).
- `status` summarizes recent delegation reason codes and per-subagent signal ratios.
- `doctor` warns on mutation-intent blocks / denied-tool enforcement and fails on excessive fallback routing.

Gateway orphan cleanup report fields (`--json`):

| Field | Type | Meaning |
|---|---|---|
| `orphan_cleanup.attempted` | `boolean` | `true` when cleanup check was evaluated. |
| `orphan_cleanup.changed` | `boolean` | `true` when active orphan loop was deactivated. |
| `orphan_cleanup.reason` | `string` | Cleanup result reason (`state_missing`, `not_active`, `within_age_limit`, `invalid_started_at`, `stale_loop_deactivated`). |
| `orphan_cleanup.state_path` | `string|null` | Updated state path when cleanup changes were persisted. |

Gateway hook diagnostics fields (`--json`):

| Field | Type | Meaning |
|---|---|---|
| `hook_diagnostics.source_hooks_exist` | `boolean` | Source hook modules exist for autopilot-loop, continuation, and safety. |
| `hook_diagnostics.dist_hooks_exist` | `boolean` | Built dist hook modules exist for autopilot-loop, continuation, and safety. |
| `hook_diagnostics.dist_exposes_tool_execute_before` | `boolean` | Built plugin exports slash-command interception handler. |
| `hook_diagnostics.dist_exposes_chat_message` | `boolean` | Built plugin exports chat-message lifecycle handler. |
| `hook_diagnostics.dist_continuation_handles_session_idle` | `boolean` | Continuation hook handles idle-cycle progression logic. |

## Telemetry forwarding inside OpenCode 📡

```text
/telemetry status
/telemetry help
/telemetry doctor
/telemetry doctor --json
/telemetry profile off
/telemetry profile local
/telemetry profile errors-only
/telemetry set endpoint http://localhost:3000/opencode/events
/telemetry set timeout 1500
/telemetry enable error
/telemetry disable question
```


`/telemetry` writes to layered config under `telemetry` (or `OPENCODE_TELEMETRY_PATH` when explicitly set) and supports:
- global on/off (`enabled`)
- endpoint URL (`endpoint`)
- timeout (`timeout_ms`)
- per-event toggles (`events.complete|error|permission|question`)

For your LangGraph setup, default endpoint target is `http://localhost:3000/opencode/events`.

## Recommended flow map

| Goal | Command |
| --- | --- |
| Deliver an issue from claim to close | `/delivery` |
| Run a reusable sequence | `/workflow` |
| Work toward an open-ended objective | `/autopilot` |
| Execute a plan file deterministically | `/autoflow` |
| Research a request and propose tasks before updating Codememory | `/intent` |
| Reuse a prompt for design, review or shipping | [`/ox-*`](#ox-prompt-pack-namespace) |

### Task Graph And Bounded Frontier

```text
python3 scripts/task_graph_command.py list --json
python3 scripts/task_graph_command.py ready --json
python3 scripts/task_graph_command.py frontier --limit 2 --json
python3 scripts/task_graph_command.py project --scope <scope> --codememory-config <config> --check --json
python3 scripts/task_graph_command.py doctor --json
```

`frontier` returns deterministic read-only scheduling advice and the projection
revision when present. Existing `in_progress` tasks consume capacity; the default
limit is two and the allowed range is 1–32. Over-capacity state is reported and
admits zero additional candidates. The full graph remains intact. This command
creates no reservations and grants no execution or lifecycle authority; execution
still needs current Codememory task/session identity and fenced `/bg` admission.
Use the direct backend shown above; this slice adds no slash-command alias.

### Compatibility aliases (secondary)

- `/plan` -> compatibility/internal contract-checking wrapper; prefer `/autoflow` for new usage

## OX prompt-pack namespace

Use `ox` when you want a short custom prefix that expands into a repeatable execution contract instead of rewriting the same request each time.

```text
/ox
/ox doctor
/ox ecosystem
/ox-ux --repo top-uni
/ox-review "review this branch end to end and improve it"
/ox-review "review the latest work, polish it, and fix inconsistencies"
/ox-ship --goal "prepare this branch for PR"
/ox-start --scope "new task bootstrap"
/ox-wrap
/ox-debug --target "failing mobile nav"
/ox-refactor --scope scripts/ox_command.py
```

See the [OX command pack](ox-command-pack.md) for details.

Natural-language routing examples:

```text
/auto-slash preview --prompt "(playwright) analyze the website and polish the UX" --json
/auto-slash preview --prompt "review this code and improve end to end" --json
/auto-slash preview --prompt "is this branch ready to ship?" --json
```

Continuation/iteration controls stay canonical under the existing loop surface:

```text
/autopilot go --goal "continue active objective" --max-cycles 10 --json
/autopilot resume --json
/resume now --interruption-class tool_failure --json
/resume smart --json
/continuation-stop --reason "manual checkpoint" --json
```

## Complete slash-command index

Source: [`optional/commands.json`](../optional/commands.json). These are
capabilities, not a sequence to run. Check the [safety holds](quickstart.md#safety-holds-for-optional-tools)
before using optional tools.

[Setup](#setup-and-integrations) · [Planning](#planning-and-coordination) · [Delivery](#editing-and-delivery) · [Memory](#sessions-and-memory) · [Diagnostics](#diagnostics-and-policy) · [Prompts](#prompt-packs)

### Setup and integrations

```text
/agent-catalog    List or explain agents
/agent-doctor     Check contracts and discovery
/browser          Choose a browser provider
/config           Inspect layers, back up or restore config
/devtools         Manage external tools (restrictions apply)
/gateway          Configure guards and the watchdog
/image            Set preferences and generate images
/init-deep        Create nested AGENTS.md files
/kvforge-connect  Connect to a running KVForge server
/kvforge-models   List discovered model mappings
/mcp              Choose servers and profiles
/model-routing    Resolve or trace model selection
/notify           Select channels and notification policy
/nvim             Configure Neovim integration
/plugin           Inspect and manage legacy plugins
/stack            Apply settings across commands
```

### Planning and coordination

```text
/agent-pool         Register capacity without starting workers
/auto-slash         Preview a command from natural language
/autoflow           Execute a plan file
/autopilot          Continue an open-ended task
/bg                 Manage background jobs (restrictions apply)
/budget             Inspect or override an execution budget
/claims             Claim, hand off or release an issue
/continuation-stop  Stop loops and disable auto-resume
/intent             Research, plan and preview task proposals
/plan               Compatibility wrapper; prefer /autoflow
/reservation        Reserve paths for parallel writers
/todo               Check outstanding work
/workflow           Run templates and plan swarm lanes
```

### Editing and delivery

```text
/changes        Explain changes for a handoff or release
/delivery       Start, hand off or close issue delivery
/hotfix         Track an incident and its follow-ups
/pr-review      Review a pull request with a checklist
/refactor-lite  Run a scoped refactor
/release-train  Prepare, draft, roll up or publish a release
/review         Review local edits with V1 diagnostics
/safe-edit      Plan semantic edits
/ship           Check readiness and prepare a pull request
```

### Sessions and memory

```text
/checkpoint        Create or restore a snapshot
/digest            Show or generate a session digest
/learn             Capture and publish reusable knowledge
/memory            Add, find, recall or pin notes
/memory-lifecycle  Preview cleanup, export or restore notes
/post-session      Configure an end-of-session hook
/resume            Inspect or trigger runtime recovery
/session           Search sessions or prepare a handoff
```

### Diagnostics and policy

```text
/audit              Inspect or export the audit trail
/daemon             Manage the observability daemon
/delegation-health  Check delegation and routing drift
/doctor             Diagnose runtime and SQLite stores
/governance         Set policy and manage authorizations
/health             Inspect repo health and drift
/hook-learning      Inspect hook routing and metrics
/hooks              Configure and run safety hooks
/rules              Explain or toggle conditional rules
/telemetry          Configure telemetry forwarding
```

### Prompt packs

```text
/ox           Browse the prompt catalog
/ox-debug     Reproduce a bug and verify a fix
/ox-design    Plan assets and image prompts
/ox-refactor  Scope and validate a refactor
/ox-review    Review and improve a change
/ox-ship      Prepare a pull request
/ox-start     Set up a worktree and task scope
/ox-ux        Audit an interface in the browser
/ox-wrap      Prepare a session handoff
```

[↑ Back to the index](#complete-slash-command-index) · [V2 commands](tooling-quick-ref.md) · [All guides](index.md)
