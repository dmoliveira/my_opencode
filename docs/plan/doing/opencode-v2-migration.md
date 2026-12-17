# OpenCode V2 migration inventory

> **Historical migration inventory.** After `v1.0.0`, `main` dropped OpenCode
> 1.x support. See the [upgrade guide](../../upgrade.md) for the current
> configuration and [sidebar guide](../../execution-status-sidebar.md) for
> current host versions. The V2 probes below remain experimental.

Status at the checkpoint: in progress. Paths, versions and gaps below describe
the baseline at the time of the investigation.

## Review checkpoint (2026-12-02; repository baseline `f7a6ebc8`)

The installed CLI and shared service report OpenCode `2.4.3`. That confirms the runtime version only; this repository has
not been qualified on `2.4.3`. CI currently pins gateway V2 probes to `2.2.5` and `2.2.6`, and the experimental V2
sidebar to `2.2.6` and `2.3.2`. Treat every probe result below as specific to its stated version, not as evidence for
`2.4.3` or for full repository compatibility.

The upstream [V1-to-V2 migration guide](https://opencode.ai/docs/migrate-v1) and
[plugin guide](https://opencode.ai/docs/build/plugins) identify plugins, server APIs/clients,
and terminal-client configuration as migration surfaces. Supported legacy config is normalized without requiring a
format conversion, but normalization does not port V1 plugin implementations. V2 local plugin paths must name
directories. The initial `tui.json` migration only carries supported global settings into `cli.json`; project-local TUI
settings are not migrated.

The [isolated dependency-profile qualification](../../specs/opencode-v2-dependency-profile.md)
tests owned dispatch and generation fencing with synthetic child runtimes only.
It neither ports the backend guard nor grants parent-session authority.

## Review checkpoint (2026-12-03; repository baseline `8f1fa7a3`)

The installed CLI reports OpenCode `2.4.3`; this is runtime identification only.
Before this qualification slice, CI covered the experimental sidebar on 2.2.6 and
2.3.2, not 2.4.3. The sidebar can be qualified independently as a non-security
TUI integration, but it must remain unconfigured and this result cannot unblock
the V2 gateway.

Upstream `dev` was checked at
[`b6eedbdcc2cd30f4b528c0ba2e44aab7c246cb12`](https://github.com/anomalyco/opencode/commit/b6eedbdcc2cd30f4b528c0ba2e44aab7c246cb12).
Its shell handler still calls `Shell.Service.create`; core `Shell.create` runs
`shell.create.before` hooks and the optional callback before deriving arguments
and calling the process runner
([handler](https://github.com/anomalyco/opencode/blob/b6eedbdcc2cd30f4b528c0ba2e44aab7c246cb12/packages/server/src/handlers/shell.ts),
[core](https://github.com/anomalyco/opencode/blob/b6eedbdcc2cd30f4b528c0ba2e44aab7c246cb12/packages/core/src/shell.ts#L860-L940)).
This does not provide the host-owned final admission boundary in
[`opencode-v2-host-admission-boundary.md`](../../specs/opencode-v2-host-admission-boundary.md).
Upstream issues [#61645](https://github.com/anomalyco/opencode/issues/61645),
[#57614](https://github.com/anomalyco/opencode/issues/57614), and
[#62993](https://github.com/anomalyco/opencode/issues/62993) remain open; PR
[#54842](https://github.com/anomalyco/opencode/pull/54842) remains open and does
not implement that contract. This GitHub account has read-only access to the
upstream repository, so the host gate cannot be delivered from this worktree.

### Open-task relevance

| Codememory task | Relationship to this migration | Decision |
| --- | --- | --- |
| `task_161` — OpenCode V2 compatibility | Directly tracks the migration; blocked on host-owned shell admission and still has provider, transport, lifecycle, and runtime-data gates. | Keep blocked. Reopen only after the host boundary and remaining qualification gates pass. |
| `task_181` — background artifact ownership | Adjacent to tasker/background safety, but not a prerequisite for V2 sidebar qualification or shell admission. | Keep separate; preserve its live-data safety hold. |
| `task_182` — ast-grep teardown | Installer process-containment work, unrelated to the V2 plugin/API migration. | Keep separate. |
| `task_26` — local-data sanitization/deletion | Overlaps future V2-native database diagnosis and repair. Existing V2 schema detection remains fail-closed; deletion/redaction is not required to qualify the plugin/sidebar. | Keep separate; do not weaken V1 snapshot or data-mutation guards. |

The independent sidebar qualification is tracked by `task_201`. It may add a
version-specific compatibility result, but does not change `task_161` or permit
gateway/sidebar activation.

## Confirmed incompatibilities

The paths and configuration in this table describe the OpenCode 1.x baseline.

| Surface | Evidence | Required work |
| --- | --- | --- |
| Gateway loader | `opencode.json` still uses the legacy `plugin` entry and points to the file `plugin/gateway-core/dist/index.js`; `src/index.ts` default-exports the V1 function plugin. V2 can normalize the config key, but its local plugin paths must name directories and V1 implementations do not run. The no-loaded-plugin observation was specifically on 2.2.5, not 2.4.3. | Port to a V2 plugin definition and directory, then verify activation and teardown on each claimed version before claiming protection. |
| Gateway hooks | `plugin/gateway-core/src/index.ts` dispatches V1 tool, command, chat, transform and event hooks. The V2 migration guide maps these to changed APIs and notes that some V1 hooks have no direct equivalent. | Map each hook to V2 semantics, explicitly document missing equivalents, and test ordering and failure handling. |
| Gateway client | `plugin/gateway-core/src/index.ts` and hooks including `session-recovery`, `continuation`, `preemptive-compaction`, and `todo-continuation-enforcer` use V1 session-client methods and message shapes. V2 has new server API and client contracts. | Port clients and verify session identity, cancellation, and message conversion. |
| Security | The V1 gateway contains shell and tool guards, output secret filtering and provider-boundary redaction. It is not active under V2; experimental V2 adapters remain unconfigured and do not establish protection parity. | Test supported request kinds and transports against a controlled provider, including resume and compaction; do not claim protection based on source presence or plugin loading alone. |
| Sidebar | `plugin/gateway-sidebar/src/index.tsx` supports 1.18.18 and 1.18.33 using the V1 TUI API. The separate V2 sidebar is version-gated; its qualification matrix includes 2.2.6, 2.3.2, and 2.4.3. | Keep the independently qualified V2 TUI port separate from gateway security parity and unconfigured until activation gates pass. |
| Live tests | `scripts/gateway_execution_status_live_smoke.py` and `scripts/gateway_resume_redaction_e2e.py` retain V1 coverage (including V1 endpoints). V2 CI covers gateway probes on 2.2.5/2.2.6 and the sidebar on 2.2.6/2.3.2/2.4.3. | Keep V1 coverage distinct and add V2 live tests with a controlled local provider for every supported version. |

## Further audit required

- `scripts/session_command.py` and `scripts/runtime_history_snapshot.py` inspect or repair runtime SQLite data. Existing guards reject detected V2 schemas, but V2-native diagnosis and repair remain unimplemented. Verify paths and schemas using disposable snapshots; never assume a V1 write is safe against a V2 database.
- `scripts/tui_config.py`, `tui.json`, and installer/config tooling target V1 terminal settings. V2 migrates supported global `tui.json` settings on initial TUI startup only when `cli.json` is absent; project-local TUI settings are not migrated. The repo helper does not manage `cli.json`.
- Search scripts that invoke OpenCode or construct requests, including live smoke scripts and the LLM decision runtime, against V2 CLI and server contracts.
- Verify effective agent permissions and tool names, slash commands, model selection, skills and MCP connections in V2. Supported V1 configuration is normalized in memory; do not rewrite it just for syntax, but check unsupported fields and effective behavior.
- Inspect the installed runtime separately: resolve `~/.config/opencode/my_opencode` and preserve any separate runtime state. The CLI version probe does not establish the version or plugin state of a separate service.

## Sequence and gates

1. **Keep the implemented refusal guard:** `scripts/gateway_command.py` reports the V1 gateway as incompatible with V2 in status/doctor, and enable refuses V2 even with `--force`. `tests/test_plugin_config_entries.py` verifies the forced-enable refusal leaves config unchanged. This checks the selected CLI major, not a separate service or live plugin activation.
2. **Clear the host gate upstream:** provide and qualify the immutable final shell-admission contract, including direct API calls, startup readiness, disposal/reload, and no-spawn denial evidence. A plugin-only change here cannot satisfy it; keep all V2 security surfaces unconfigured until it passes.
3. **Advance independent non-security qualification:** test the experimental sidebar on each claimed V2 version, including 2.4.3, with cleanup/reload and terminal observation through tmux. This does not unlock gateway or sidebar activation.
4. **Port and qualify gateway security behavior after the host gate:** map V2 hooks and clients, then test supported request kinds/transports, errors, interruption, session lifecycle, and provider boundaries against a controlled local provider.
5. **Finish the separate runtime audit:** qualify V2-native database/config/CLI behavior and tasker invocation using disposable data; retain existing fail-closed guards and keep unrelated artifact-ownership, ast-grep, and local-data-deletion tasks separate.
6. Run the full repository checks and V2 live suite on each version intended for support, review security and migration behavior, and enable nothing until all applicable gates pass.

## Progress

The experimental V2 execution sidebar is a separate, unconfigured TUI plugin
under `plugin/gateway-sidebar-v2`. It reads the existing private, bounded status
format for the displayed session's location. Isolated tmux smokes on OpenCode
2.2.6, 2.3.2, 2.4.3 and 2.5.1 rendered, refreshed, unloaded and reloaded
the sidebar without submitting a prompt. CI pins all four hosts and runs the
host-independent typecheck and unit tests once.
This is sidebar qualification only, not evidence of gateway security parity.
Leave the sidebar unconfigured until the V2 gateway and its activation gates are
complete.

The separate, unconfigured `plugin/gateway-core/src/v2/execution-status.ts`
adapter translates V2 tool and session events into the existing bounded status
ledger. It checks each session's actual location against its own plugin
location and records generic milestones rather than tool output. Deletion and
move cleanup are best-effort for sessions observed during that plugin lifetime;
old entries remain bounded. A private-server smoke exercises a real V2 shell,
session deletion and, on 2.2.6, the rendered sidebar. The writer smoke targets
2.2.5 and 2.2.6. This adapter is not a V2 gateway entrypoint and does not enforce
or qualify security policy.

```sh
npm ci --prefix plugin/gateway-sidebar-v2 --ignore-scripts
npm --prefix plugin/gateway-sidebar-v2 run typecheck
npm --prefix plugin/gateway-sidebar-v2 test
npm --prefix plugin/gateway-sidebar-v2 run test:live -- --opencode-bin /path/to/opencode-2.2.6
make gateway-v2-execution-status-live-smoke OPENCODE_BIN=/path/to/opencode-2.2.6
```

The separate [native dependency-boundary probe](../../specs/opencode-v2-dependency-boundary-contract.md)
measures the installed 2.2.5 built-in shell with synthetic fixtures only. It does
not enable the gateway or qualify dependency installation authority; terminal
binding, raw-result guarantees and lifecycle revocation remain separate gates.
The native dependency-boundary and dependency-profile probes retain case and
version fixtures, but still write witnesses and traces by pathname. They require
independently verified OS restrictions when preserving local data matters; neither
probe is itself an OS sandbox.
Native shell permission and `tool.use` policy denied directly submitted and
late-mutated command text in the synthetic controls. They did not prevent a
trusted later hook from changing the shell and `BASH_ENV` so that an owned
startup file ran the same denied command. This is a process-binding limitation,
not a claim that policies sandbox plugin code.

`python plugin/gateway-core/test/v2/direct_shell_activation_live_smoke.py`
measures a separate, authenticated direct-shell path in private local servers
using selected executables reporting 2.2.5 and 2.2.6. With a configured plugin
deliberately paused in setup, a benign direct API command completes before the
shell hook is registered. After setup, the hook sees and can reject a direct
command; the tested executions did not supply the session-ID update observed
for model-driven shell calls. `tool.use` is an agent-tool policy; these controls
do not claim that it governs direct user API calls or demonstrate external
access. MEASURED means the known host behavior was reproduced, not that a guard
is active. CI measures both pinned versions. The probe uses authenticated
localhost trace, gate and synthetic witness controls rather than pathname-based
witness writes. It checks successful shell identity, exit and captured output,
and retains its fixture on every outcome. A missing blocked witness is only an
observation during that run, not proof that no delayed or external action can
occur. A private home is not an OS sandbox, and same-user interference remains
outside this measurement.
Teardown reports the checked runtime process group and controller, not proof
that no process escaped that group or executed a delayed external action.
The version check describes only the selected executable; it does not identify
a separate service or prevent executable replacement during a run.
Retained fixtures may contain synthetic credentials and runtime metadata; inspect
them before sharing or cleaning them up.

This direct-shell probe accepts only 2.2.5 and 2.2.6, as reflected in its CI
matrix, so it gives no evidence for current 2.4.3 behavior. The
[2.2.7 release notes](https://github.com/anomalyco/opencode/releases/tag/v2.2.7)
say `agent.list` can return before plugins finish loading; do not treat that
endpoint as an activation barrier on later versions. The
[2.3.0 release notes](https://github.com/anomalyco/opencode/releases/tag/v2.3.0)
also describe changed background subagent and shell lifecycles, which are not
qualified by these older-version results. Shell admission remains a host-level
blocker: pinned 2.2.5 source routes direct `shell.create` API calls into the core
shell service, which runs mutable plugin hooks before spawning. The direct API
does not carry agent-tool `tool.use` context, and a plugin hook is not a final
immutable process-binding point. See the [host admission contract](../../specs/opencode-v2-host-admission-boundary.md)
for the exact source references, required host behavior, and regression matrix.
No plugin-only change in this repository clears that blocker.

Experimental, unconfigured adapters cover V2 model-context and native transport redaction, tool-output and error redaction, two shell guards, and write/protected-worktree guards. `make gateway-v2-slice-smoke` builds and exercises them with isolated OpenCode processes, synthetic data, disposable Git worktrees and a localhost provider. The live checks cover a late context mutation before the HTTP hook, rejection of unsupported HTTP content, allowed and blocked shell commands, tool-output redaction, sanitized tool errors and redactor failures, explicit permission denial, interactive rejection with or without feedback, one running-tool interruption, and linked versus primary worktree writes. The error adapter accepts only OpenCode 2.2.5 or 2.2.6. It replaces the error with a host `Tool.Error` containing a redacted or generic message and no original metadata. For a plain rejection, it builds a clean cause from a separately supplied trusted host-decline factory and never takes a prototype from the tool's error. Registration calls the factory once and refuses to install the hook if it fails or produces a structurally invalid sample. The structural check cannot authenticate a host type; the caller must establish that the sample and its prototype are trusted.

The permission smoke first captures a genuine decline from its own controlled `ctx.permission.assert` call, then registers the adapter with that independently obtained sample. On both tested versions, a forged matching prototype exposed a synthetic canary through custom inspection without the adapter; with the adapter, inspection was clean and the rejection still stopped the step. This fixture is not a production source of trusted types. The 2.2.6 public plugin API does not expose the host's decline constructor, and a factory that derives its prototype from an arbitrary tool error would reintroduce the vulnerability. A trusted production capability is still required; this adapter does not protect the trusted prototype against same-privilege mutation by other plugins. Other AFTER-hook failures can reach the model as tool errors rather than stop the step, so registration alone does not establish an independent fail-closed boundary.

An alternative, also unconfigured, `registerV2InterruptingToolOutputRedaction`
does not copy a decline prototype. It replaces the error with a generic host
tool error, interrupts the affected session, and blocks its model-request hooks
until a successful interruption settles. Failed, refused, timed-out or
unverifiable settlement leaves that session quarantined for the plugin's
lifetime; unknown identity or exhausted bounds closes the guard globally.
An accepted interruption invalidates any earlier settlement wait: if that wait
succeeds, the adapter starts another before releasing quarantine. This local
ordering fence does not prove the host's `session.wait` identifies or settles a
particular interruption.
The [native settlement probe](../../specs/opencode-v2-native-settlement-probe.md)
measures two accepted interruptions and native waits in an isolated 2.2.5
runtime, using injected error events and deliberately delayed wait delivery. It
does not establish complete lifecycle or provider protection.
Interruption is session-wide and reports an interrupted outcome. On 2.2.5 and
2.2.6, isolated controls observed a stopped plain rejection, redacted feedback,
forged-cause containment, blocked retry, generate and compaction requests after
a simulated interruption failure, and an unaffected second session. A new
user prompt succeeded after a successful interruption settled. These tests
cover synthetic native HTTP requests, not every provider, title request,
concurrent in-flight operation or native question dismissal. Quarantine is in
memory and is lost on unload or restart; an unresolved host interrupt may also
outlive the plugin. The adapter
does not establish an independent enforcement boundary or authorize V2
activation.

These are **not** complete gateway protection or parity. Transport-hook ordering and non-native providers, WebSocket behavior, images and other encodings, large/resumed histories, all four request kinds live, other error paths, command and event lifecycles, and the remaining guards also require validation. The adapters are intentionally not registered in the user's configuration.

The 2.2.5 and 2.2.6 permission smokes also measure synthetic controls. A rejection caught directly from `ctx.permission.assert` in a tool owned by the fixture is the same cause later exposed to its after-hook; a fresh object with that observed prototype still stops the step. Dropping the cause or throwing a generic error from the after-hook instead allows a tool result to reach the model. An independently constructed Effect tagged-error class with the same name also fails the host's decline check on both versions. These observations neither authenticate an arbitrary tool's cause nor authorize the adapter. CI runs the permission, tool-error and shell smokes on each pinned version (2.2.5/2.2.6), not on 2.4.3; the smoke fails if a supported host does not reproduce the controls.

The isolated V2 runtime created `session_v2`, `session_message`, and `session_part` tables. The legacy stale-session scanner reports an incompatible schema and refuses repairs when a `session_v2` table or view exists, case-insensitively, even if old V1 tables remain. A scoped repair retains scan errors rather than reporting success, including an incomplete rescan after a committed repair round. Database path resolution honors `OPENCODE_DB` and explicit XDG data directories without falling back to an unrelated existing database; a separately started service may still have different environment variables. V2-native diagnosis and repair remain unimplemented. The standalone installer, local setup scripts, and gateway diagnostics run their executable-version probes in disposable homes; installer and setup refuse V2 or an unidentifiable executable before installation or configuration changes. Gateway enable also refuses incompatible executables even with `--force`. These probes do not establish the version or protection of a separate service. The local development setup refuses conflicting instruction and agent paths rather than replacing them.

The [execution-claim probe](../../specs/opencode-v2-claim-lifecycle-probe.md)
observes an active native 2.2.5 session with a durable claim, and claim release
after a controlled interruption or peer completion. A claim alone is not a
stale-session signal: upstream also retains it for certain restart recovery.
This unregistered-server measurement does not validate managed restart, jobs,
live owner identity, V2 repair, or another executable.
A separate [synthetic managed-restart control](../../specs/opencode-v2-claim-lifecycle-probe.md#separate-managed-restart-control)
observed one forced-kill claim resume and settlement on the selected 2.2.5
executable. It did not exercise jobs, graceful shutdown, or other versions.

Runtime snapshot application validation still uses the V1-only `--pure db` command. The snapshot flow rejects V2 and unidentifiable validator versions without publishing a bundle; the version of that executable does not establish the source service version. A synthetic V2 `session list --standalone` control opened its selected database but changed the disposable copy, so it is not a qualified replacement for the current strict-copy validation.

The tasker E2E evaluator examines both V1 `bash` and V2 `shell` event records and rejects incomplete or unrecognized evidence, including delegated tools whose nested execution it cannot see. This is a post-run check, not a sandbox. Both tasker harness entrypoints reject V2 and unidentifiable selected executables before fixture creation. This executable-version probe does not verify a separate service or protect against replacement after the probe. The live harness still uses V1 invocation and plugin configuration and is not qualified for V2; event parsing is not a harness port.

The opt-in LLM decision helper now rejects incomplete, ambiguous, errored or tool-bearing event streams, as well as synthetic or ignored text, before accepting or caching a decision. This checks output after execution, not tool prevention or event completeness. Its `allowStandaloneOpencode` setting does not add V2 `--standalone`; a child environment does not prove what a separate service receives. The V2 decision helper and gateway remain unqualified.

The legacy `/mcp` helper refuses an observed native or ambiguous `mcp.servers` layout, including during the locked mutation, rather than claiming a V1 toggle changed the V2 entry. Its resolved layers do not cover every OpenCode configuration source or prove a running service's state; this guard is not a V2 MCP management port.

The legacy `/plugin` helper similarly refuses an observed native or ambiguous `plugins` key, including during locked mutations. Its results describe only helper-resolved legacy configuration, not loaded plugins or active gateway hooks; it does not port V2 plugin management.

The [auxiliary redaction probe](../../specs/opencode-v2-auxiliary-redaction-probe.md) exercises native context, title, generate and compaction request hooks against an owned localhost provider, with unprotected controls and separate system/message canaries. It measures those synthetic requests only; it does not verify compaction completion, other transports, later-hook ordering or gateway protection.

For current setup, use the [V2 quickstart](../../quickstart.md) and
[execution sidebar compatibility matrix](../../execution-status-sidebar.md).
