# Changelog

[Published highlights](#published-highlights) · [Every stable tag through v1.0.0](docs/plan/v1.0.0-flow-milestones-changelog.md#stable-release-history) · [On main](#unreleased) · [Upgrade guide](docs/upgrade.md)

**Looking for OpenCode V2?** Start with the [lean profile](docs/quickstart.md#native-v2-profile).
Repository tags and OpenCode CLI versions are independent.

## Unreleased

[Changes since v2.0.0](https://github.com/dmoliveira/my_opencode/compare/v2.0.0...main)

- **Added:** [Music Composition and Music Rendering](docs/studio-skills.md#compose-and-render-a-loop)
  with an editable five-part score, MIDI export, local FluidSynth rendering,
  convolution reverb and stereo WAV loop checks. The renderer also masters
  stereo bounces from other samplers.
- **Added:** [`make lean-install`](docs/quickstart.md#native-v2-profile) installs
  the profile, review helper and both music skills globally. Preview existing
  installations with `make lean-refresh` and check local banks with `make asset-doctor`.

## Published highlights

[Studio skills](#v200---2026-12-17) · [Lean V2](#v100---2026-12-16) · [Session recovery](#v0422---2026-04-18) · [Review and delivery](#v041---2026-03-01) · [CLI and planning](#v030---2026-02-19) · [First release](#v010---2026-02-11)

Dates use GitHub publication time in UTC. See the [latest release](https://github.com/dmoliveira/my_opencode/releases/latest)
for the current tag and the [field guide](docs/index.md) for setup.

## v2.0.0 - 2026-12-17

**Breaking change:** this is the first OpenCode 2.x-only release. Check the
[upgrade guide](docs/upgrade.md) before updating a linked installation.
[Release notes](docs/plan/release-notes-2026-12-17-v2-0-0.md) · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v2.0.0) · [Milestones](docs/plan/v2.0.0-flow-milestones-changelog.md)

- **Added:** [Studio skills](docs/studio-skills.md) for game art and playtesting,
  scientific validation and benchmarks, and QA and Pages verification. Load
  one pair or all six. The art skill includes a local WebP comparison tool.
- **Fixed:** [Continuous idea pickup](docs/ideas.md#when-the-main-agent-sees-a-task)
  can offer the next ready idea even if cleanup of a previous offer failed.
  Closing and reopening the earlier task no longer causes a repeat hint.
- **Improved:** [`/idea`](docs/ideas.md#what-gets-saved) gives distinctive
  words more weight when choosing up to five open tasks for Luna to
  consider. A CSV export is easier to find among other export requests.
  A spare slot can also surface “Sort invoices” for “sorting invoice data”.
- **Fixed:** [Persistent mode](docs/persistent-mode.md#how-it-works) honors
  stop acknowledgements and pauses for input even when a background job
  is still running. Its result can no longer restart the timed goal.
- **Fixed:** Simultaneous [idea submissions](docs/ideas.md#what-gets-saved)
  respect the 12-item session limit, keeping every saved retry reference
  visible. A concurrent discard can no longer remove an idea being retried.
- **Fixed:** [Persistent goals](docs/persistent-mode.md#how-it-works) recognize
  successful tool steps in the current pass even after automatic compaction,
  including background shells that finish after their launch leaves the
  transcript. This avoids unnecessary verification requests and missed
  Continuous milestones.
- **Fixed:** [Continuous idea pickup](docs/ideas.md#when-the-main-agent-sees-a-task)
  keeps ideas pending when a session inherits Read-only access or an earlier
  plugin removes `shell`. It can offer them once the session can run `oc pickup`.
- **Improved:** [Named idea pickup](docs/ideas.md#when-the-main-agent-sees-a-task)
  reads two session keys instead of scanning the full history. Pickup, status,
  pending pages and checkpoints skip a second queue lookup when the first
  already includes every task they need. A ready first choice also skips
  that lookup even if older session links are missing from the queue.
- **Improved:** Opening `/idea pending` refreshes the [Codememory sidebar](docs/ideas.md#codememory-sidebar)
  once even when the task list takes longer to load.
- **Documentation:** The [V2 field guide](https://dmoliveira.github.io/my_opencode/)
  and [docs index](docs/index.md) now separate profile shortcuts, optional plugins
  and standalone tools. The publishing summary includes releases after v0.4.x.
- **Improved:** [Review previews](docs/lean-tools.md#review-a-change) leave
  space for later hunks and show both sides of more replacements within the
  same output budget. `[samples]` flags excerpts that skip intervening lines.
- **Standalone tools:** Python settings now default to `my_opencode.json`,
  separate from the native profile. The old config provisioner and digest
  hooks are gone. See [how to update existing scripts](docs/upgrade.md#if-you-use-the-python-tools).
- **Fixed:** [Idea intake and pickup](docs/ideas.md#failures-and-recovery)
  retry an interrupted SQLite read once when another process updates the
  store, reducing spurious configuration errors.
- **Removed:** The V1 installer, command templates,
  specialist agents, gateway plugin, sidebar and legacy session repair tools have
  been removed. [Upgrade an existing setup](docs/upgrade.md). The four native V2
  shortcuts and provider settings now live together in [opencode.json](opencode.json).
- **Improved:** The [reviewer](docs/lean-tools.md#expand-a-preview) uses
  the review helper for its single shell call. A clipped single-file preview
  can now suggest a hunk with unseen edits instead of repeating the file.
  Expansions mark a fully displayed hunk as `[selected hunk complete]`.
- **Improved:** [Editable Blender models](docs/asset-tools.md#3d-scenes) open
  centered in the saved layout, including small parts and off-center designs.
- **Fixed:** The file browser in [editable Blender scenes](docs/asset-tools.md#3d-scenes)
  now points to the project folder instead of saving a temporary export path.
- **Fixed:** `impact` and [targeted checks](docs/lean-tools.md#how-python-tests-are-selected)
  now find Python clients that load a package's `__init__.py` by importing
  one of its submodules. They also follow `importlib.import_module` calls
  with literal absolute module names. Targeted checks run differently
  named tests that refer to an edited script by its literal filename or
  launch a Python CLI that depends on the edited code.
- **Improved:** The [WAV mixer](docs/asset-tools.md#mixing-a-soundtrack)
  now applies volume changes once per clip in a sequence, making long
  repeats faster while preserving the balance between tracks.
- **Improved:** Find [audio tools](docs/asset-tools.md#what-the-model-can-use)
  in Code Mode by searching for `jingle`, `ambient`, `sequence` or, on
  macOS, `speak`.
- **Fixed:** Repeating a [Blender export](docs/asset-tools.md#3d-scenes)
  of the same sphere no longer shuffles its faces, keeping GLB, OBJ and
  STL file hashes stable across runs.
- **Added:** [Blender exports](docs/asset-tools.md#3d-scenes) now honor
  `units("mm")` and five other units on portable scenes, even when Sculta
  is missing, busy or times out.
- **Added:** [Join WAV clips](docs/asset-tools.md#mixing-a-soundtrack) with
  `assets.mix`. Set `after: 0` to follow the preceding track immediately or
  `after: 0.25` to wait a quarter second, even when its duration is unknown.
- **Improved:** [Music generation](docs/asset-tools.md#what-the-model-can-use)
  reuses repeated notes and chords within a clip and fills rests directly,
  preserving timing and the original WAV samples.
- **Fixed:** [Asset tools](docs/asset-tools.md#what-the-model-can-use) reject
  unsupported options instead of ignoring them. For example, passing an image
  reference or an invalid size stops the request before Codex runs.
- **Fixed:** [Codex images](docs/asset-tools.md#files-and-permissions) now pass
  PNG integrity checks before publication, even when the CLI reports success.
  Valid images keep the provider's original bytes and metadata.
- **Fixed:** [Audio tools](docs/asset-tools.md#what-the-model-can-use) reject
  invalid numeric settings instead of silently rendering with default values.
  Pass numbers directly and omit optional settings to use their defaults.
- **Added:** [Repeat a WAV track](docs/asset-tools.md#mixing-a-soundtrack) with
  `assets.mix`. Set `repeat` to the total number of plays to loop a clip
  without calculating timestamps or making intermediate files.
- **Fixed:** Repeated [Blender previews](docs/asset-tools.md#preview-a-model-from-several-angles)
  no longer change file hashes just because the render time changed.
  The plugin checks PNG integrity before publishing either engine's preview.
- **Added:** [Render transparent PNG sprites](docs/asset-tools.md#render-a-transparent-sprite)
  from 3D scenes with `assets.model` and Blender. Use `transparent: true`
  for a single angle or a four-view sheet.
- **Improved:** Find [project asset tools](docs/asset-tools.md#what-the-model-can-use)
  with searches like `rain`, `pluck`, `soundtrack` or `manifest`. Music tones
  and sound effects are searchable by name in Code Mode.
- **Added:** [Preview a 3D model](docs/asset-tools.md#preview-a-model-from-several-angles)
  from six angles or ask `assets.model` for a four-view PNG with `view: "quad"`.
  Both Sculta and Blender support the same views.
- **Added:** [Mix a soundtrack](docs/asset-tools.md#mixing-a-soundtrack) with `assets.mix`.
  Combine local music, effects and narration into one WAV, setting the start time
  and gain for each track. [#951](https://github.com/dmoliveira/my_opencode/pull/951)

[Compare v1.0.0 → v2.0.0](https://github.com/dmoliveira/my_opencode/compare/v1.0.0...v2.0.0)

## v1.0.0 - 2026-12-16

**Review a change and pick it up tomorrow.** The first native OpenCode V2 profile
brings review, checks and handoffs together. Add plugins for long jobs, tasks or assets.
[Release notes](docs/plan/release-notes-2026-12-16-v1-0-0.md) · [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v1.0.0) · [Milestones and Git history](docs/plan/v1.0.0-flow-milestones-changelog.md)

### Changed

- **Breaking change for V1 installations:** the default config no longer loads
  the command catalog. All 60 previous names are in [optional/commands.json](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/optional/commands.json).
  Follow the [upgrade guide](docs/upgrade.md) before updating a linked checkout.
- Session digests on exit and gateway event logging are opt-in. See the
  [wrapper settings](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/command-handbook.md#session-digest-inside-opencode-).

### Added

| Workflow | What changed |
| --- | --- |
| **Reviews** | [Preview tests](docs/lean-tools.md#validate-a-change) with `/check plan`, then use the read-only `/review` and run `/check`. [#826](https://github.com/dmoliveira/my_opencode/pull/826) · [#853](https://github.com/dmoliveira/my_opencode/pull/853) |
| **Handoffs** | [Summarize the chat](docs/lean-tools.md#hand-off-work) with `/handoff`. For a saved Codememory task, use `/pickup`. [#832](https://github.com/dmoliveira/my_opencode/pull/832) · [#861](https://github.com/dmoliveira/my_opencode/pull/861) |
| **Ideas** | With the [idea plugin](docs/ideas.md#enable), send `/idea Add a CSV export` while the agent works. Browse `/tasks` without a model call. [#891](https://github.com/dmoliveira/my_opencode/pull/891) · [#929](https://github.com/dmoliveira/my_opencode/pull/929) |
| **Pending work** | Open `/idea pending` to see what blocked a task. Click the [Codememory sidebar](docs/ideas.md#codememory-sidebar) to fold the counters. [#931](https://github.com/dmoliveira/my_opencode/pull/931) · [#935](https://github.com/dmoliveira/my_opencode/pull/935) |
| **Long jobs** | Pick a deadline in [Persistent mode](docs/persistent-mode.md#start-a-run), or check [tmux panes](docs/parallel-wt-playbook.md#visible-jobs) for CLI exits and worker activity. [#846](https://github.com/dmoliveira/my_opencode/pull/846) · [#933](https://github.com/dmoliveira/my_opencode/pull/933) |
| **Assets** | Ask the [assets plugin](docs/asset-tools.md) for Codex images, local music, sound effects, macOS speech, JSON or 3D scenes. Reuse a saved scene for another export. [#940](https://github.com/dmoliveira/my_opencode/pull/940) · [#943](https://github.com/dmoliveira/my_opencode/pull/943) · [#945](https://github.com/dmoliveira/my_opencode/pull/945) · [#948](https://github.com/dmoliveira/my_opencode/pull/948) |

The Persistent plugin also adds [Ultra for eligible GPT models](docs/persistent-mode.md#gpt-ultra)
([#869](https://github.com/dmoliveira/my_opencode/pull/869)) and [session or global access settings](docs/persistent-mode.md#session-permissions)
([#934](https://github.com/dmoliveira/my_opencode/pull/934)). Neither needs a running goal.

### Performance and tooling

- **Faster reviews.** [Batching Git reads](https://github.com/dmoliveira/my_opencode/pull/832)
  cut Git calls from **499 to 202** in a [50-commit macOS replay](docs/lean-harness.md#offline-review-replay).
  Median local preview time fell from **47.6 to 21.7 ms**. The replay excludes model latency.
- **Delivery.** [Python and gateway CI](https://github.com/dmoliveira/my_opencode/pull/920)
  run in parallel and both must pass. The [command finder](https://dmoliveira.github.io/my_opencode/#commands)
  now shows where each command comes from ([#938](https://github.com/dmoliveira/my_opencode/pull/938)).
- **Local data.** The [SQLite dashboard](docs/sqlite-status-dashboard.md) shows
  locations and retention for four stores. [Offline previews](docs/local-data-lifecycle.md#what-is-available)
  turn a request file into a plan without opening a database.
  [#702](https://github.com/dmoliveira/my_opencode/pull/702) · [#758](https://github.com/dmoliveira/my_opencode/pull/758) · [#760](https://github.com/dmoliveira/my_opencode/pull/760)
- **Task coordination.** [Codememory dependencies](docs/specs/intent-control-plane.md#task-graph-projection)
  show which tasks are ready. [Leases](docs/specs/intent-control-plane.md#fenced-task-leases)
  keep two workers from claiming the same task. The [planner](docs/specs/intent-control-plane.md#proposal-only-intake-planner)
  can propose tasks before saving them.
  [#713](https://github.com/dmoliveira/my_opencode/pull/713) · [#717](https://github.com/dmoliveira/my_opencode/pull/717) · [#755](https://github.com/dmoliveira/my_opencode/pull/755)
- **V1 workflows.** [Plan images](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/image-design-workflow.md),
  [connect a local KVForge server](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/command-handbook.md#kvforge-native-connect)
  or [snapshot session history](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/command-handbook.md#session-index-and-handoff-inside-opencode-).
  [#526](https://github.com/dmoliveira/my_opencode/pull/526) · [#557](https://github.com/dmoliveira/my_opencode/pull/557) · [#695](https://github.com/dmoliveira/my_opencode/pull/695)

### Removed

- Removed Firecrawl from the bundled MCP configuration. The V1 plugin helper
  now accepts `notifier`, `morph` and `worktree` only for [disabling existing entries](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/command-handbook.md#plugin-control-inside-opencode-).

### Fixed

- [Session recovery](https://github.com/dmoliveira/my_opencode/pull/663) handles large provider payloads and
  [PNG collisions](https://github.com/dmoliveira/my_opencode/pull/666). Index updates reject ambiguous matches.
- [Legacy setup](https://github.com/dmoliveira/my_opencode/pull/765) detects V2 before changing files.
  The V1 helpers also refuse native MCP and plugin configurations.
- [Gateway writers](https://github.com/dmoliveira/my_opencode/pull/950) handle a lock changing hands without a false token error.
- Release checks read the exact version heading. A past breaking change no longer blocks a new patch.

## v0.4.22 - 2026-04-18

**Stalled sessions can resume.** Recovery handles idle turns and avoids
false alarms on protected branches and reviewed dependency retries. Self-tests
restore local configuration and the docs summary after validation.

The release also includes the OX prompt pack and browser readiness guidance.
[Release notes](docs/plan/release-notes-2026-04-18-v0-4-22.md) · [Commit timeline](docs/plan/v0.4.22-flow-milestones-changelog.md)

## v0.4.21 - 2026-03-11

**Find out why a session stopped.** Diagnostics surface stale tool calls
and mismatched parent and child tasks. Validation handles structured output,
and the docs workflow can publish to GitHub Pages.

The `v0.4.20` draft was folded into this release. There is no separate
`v0.4.20` tag. [Release notes](docs/plan/release-notes-2026-03-11-v0-4-21.md) · [Full PR review](docs/plan/release-notes-2026-03-11-post-v0-4-19-rollup.md)

## March 1 · v0.4.2 through v0.4.19

- **Review and ship:** [v0.4.2](docs/plan/v0.4.2-flow-milestones-changelog.md) added
  reviewer routing and release drafts. [v0.4.4](docs/plan/v0.4.4-flow-milestones-changelog.md)
  added checksums to publish summaries.
- **Publish docs:** [v0.4.5](docs/plan/v0.4.5-flow-milestones-changelog.md) introduced
  wiki and Pages automation. [v0.4.9](docs/plan/v0.4.9-flow-milestones-changelog.md)
  automated the [release index](docs/plan/v0.4-release-index.md).
  [v0.4.10 through v0.4.19](https://github.com/dmoliveira/my_opencode/compare/v0.4.9...v0.4.19)
  changed only documentation, including the status of project plans.

## v0.4.1 - 2026-03-01

**Take a review through to a PR.** Added hotfix postmortems, PR preparation,
saved checklists and diagnostic exports. [Release notes](docs/plan/release-notes-2026-03-01-v0-4-1.md)

## v0.4.0 - 2026-02-23

**Fewer commands to remember.** The V1 catalog consolidated aliases around
`/autoflow`, `/continuation-stop`, `/session handoff` and `/init-deep`.
[Release notes](docs/plan/release-notes-2026-02-24-v0-4-0.md)

## v0.3.0 - 2026-02-19

**Inspect a project before changing it.** Added a packaged CLI, optional
tmux helpers, planning specialists and language-server previews. The gateway
also gained memory-pressure controls and audit log rotation.
[GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.3.0) · [Packaged CLI](https://github.com/dmoliveira/my_opencode/pull/261) · [Code actions](https://github.com/dmoliveira/my_opencode/pull/264)

<details>
<summary><strong>Implementation archive</strong> · February 2026</summary>

These engineering notes were already present in the
[v0.3.0 changelog](https://github.com/dmoliveira/my_opencode/blob/v0.3.0/CHANGELOG.md#unreleased)
under “Unreleased”. Two `/autoflow` descriptions incorporate the later
[documentation correction](https://github.com/dmoliveira/my_opencode/pull/601).
For current command names, use the [V1 handbook](docs/command-handbook.md).

### Adds
- Added `pressure-escalation-guard` to block non-essential subagent task escalations under high continuation pressure, with blocker/critical override patterns.
- Added gateway event audit rotation controls (`MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BYTES`, `MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BACKUPS`) to preserve longer histories safely.
- Added `docs/memory-incident-playbook.md` with detect/stabilize/recover/verify incident workflow for memory pressure.
- Added e2e-style selftest coverage for repeated critical pressure audit signals across `/gateway doctor --json` and `/gateway tune memory --json` outputs.
- Added critical-pressure refinement controls: escalation window/event thresholds, optional desktop notifications, and best-effort session-level RSS attribution in guard telemetry.
- Added `remediation_commands` to `/gateway doctor --json` for critical pressure response workflows.
- Added critical global RSS pressure handling (`>=10GB`) that appends a critical guard warning and auto-pauses continuation for the current session.
- Added provider-agnostic gateway memory safeguards plus `global-process-pressure` warnings for high multi-session process/RSS pressure.
- Added global pressure warning counters to gateway audit telemetry and tune-memory rationale output.
- Added context guard operability controls for gateway hooks: marker mode (`nerd|plain|both`), verbosity (`minimal|normal|debug`), and bounded per-session state retention.
- Added `guard_event_counters` to `/gateway status --json` and `/gateway doctor --json`, plus `/gateway tune memory --json` profile recommendations.
- Added recurring cooldown + token-delta controls for `context-window-monitor` and `preemptive-compaction` gateway hooks, with test coverage for repeat and skip paths.
- Added gateway doctor diagnostics for duplicate gateway plugin entries, stale autopilot runtime state, and process-pressure telemetry.
- Added ecosystem extension guidance for `opencode.nvim` (Neovim integration) and `OpenChamber` (desktop/web UI).
- Added install and verification commands for both optional integrations.
- Added `scripts/install_wizard.py` for guided install/reconfigure flows across plugin, MCP, policy, telemetry, post-session, and optional ecosystem integrations.
- Added installer flags `--wizard` and `--reconfigure` for guided setup and repeatable reconfiguration.
- Added `/nvim` command suite with installable Neovim keymap profiles (`minimal`, `power`) plus status/doctor/uninstall flows.
- Added autocomplete shortcuts for Neovim integration workflows and JSON diagnostics.
- Added `/devtools` command suite for external productivity tooling status, doctor, install, and hook bootstrap flows.
- Added `.pre-commit-config.yaml`, `lefthook.yml`, and `.envrc.example` to standardize local productivity setup.
- Added `scripts/config_layering.py` with shared layered config discovery and JSONC parsing support.
- Added `/config layers` (and `--json`) to inspect layered config precedence and effective write path.
- Added `instructions/background_task_model.md` defining lifecycle, storage schema, retention, concurrency, and stale-timeout defaults for Epic 2 background orchestration.
- Added `scripts/background_task_manager.py` with enqueue/run/read/list/cancel/cleanup operations, log+metadata capture, and stale/retention cleanup controls.
- Added `/bg` command suite (`start|status|list|read|cancel|cleanup|doctor`) and autocomplete shortcuts (`/bg-help`, `/bg-list`, `/bg-running`, `/bg-doctor-json`).
- Added optional background completion/error notifications that honor existing `/notify` event/channel settings, with `MY_OPENCODE_BG_NOTIFICATIONS_ENABLED` override support.
- Added `/bg-status-json` shortcut and richer background diagnostics payloads (`/bg status --json`, `/bg doctor --json`).
- Added `instructions/refactor_lite_contract.md` defining `/refactor-lite` syntax, guardrails, and success/failure output contract for Epic 3.
- Added `scripts/refactor_lite_command.py` backend with preflight target analysis, structured plan output, and verification hooks (`make validate`, optional `make selftest`).
- Added `/refactor-lite` command templates and shortcuts in `opencode.json`, plus installer hints for dry-run/self-check usage.
- Added `instructions/keyword_execution_modes.md` defining reserved keywords, deterministic precedence rules, and request-level opt-out syntax for Epic 8 Task 8.1.
- Added `scripts/keyword_mode_schema.py` and `scripts/keyword_mode_command.py` to parse prompt keywords, resolve precedence-aware mode flags, and persist keyword mode runtime context.
- Added `/keyword-mode` aliases (`status|detect|apply`) to inspect and apply keyword-triggered execution modes.
- Added keyword mode controls for global enable/disable and per-keyword toggles (`disable-keyword` / `enable-keyword`) with persisted config state.
- Added `instructions/conditional_rules_schema.md` defining rule frontmatter schema, discovery precedence, conflict resolution, and validation requirements for Epic 9 Task 9.1.
- Added `scripts/rules_engine.py` implementing frontmatter parsing, layered rule discovery, path-based matching, deterministic precedence sorting, and duplicate-id conflict reporting.
- Added `scripts/rules_command.py` with `/rules status`, `/rules explain`, per-rule disable/enable controls, and `/rules doctor` diagnostics.
- Added `instructions/rules_team_pack_examples.md` with practical team rule-pack layout and sample rule files.
- Added `instructions/context_resilience_policy_schema.md` defining truncation modes, protected artifacts, and resilience notification levels for Epic 11 Task 11.1.
- Added `scripts/context_resilience.py` implementing resilience policy resolution and deterministic context pruning primitives.
- Added recovery workflow planning in `scripts/context_resilience.py` with resume hints, safe fallback steps, and diagnostics payloads.
- Added `scripts/context_resilience_command.py` with `/resilience status` and `/resilience doctor` stress diagnostics.
- Added `instructions/context_resilience_tuning.md` with practical tuning guidance and operating playbook.
- Added `instructions/model_fallback_explanation_model.md` defining provider/model fallback trace structure, output levels, and redaction rules for Epic 12 Task 12.1.
- Added persistent model-routing trace runtime support with `/model-routing trace --json` for latest requested/attempted/selected fallback diagnostics.
- Added `/routing` command surface (`status`, `explain`) via `scripts/routing_command.py` for compact fallback visibility workflows.
- Added `instructions/browser_profile_model.md` defining Browser Automation profile providers, defaults, migration behavior, and validation rules for Epic 13 Task 13.1.
- Added `scripts/browser_command.py` with `/browser status`, `/browser profile <provider>`, and `/browser doctor` for provider switching and dependency diagnostics.
- Added `/browser`, `/browser-status`, `/browser-profile`, and `/browser-doctor-json` aliases in `opencode.json`.
- Added browser profile selection support to `scripts/install_wizard.py` via `--browser-profile <playwright|agent-browser>`.
- Added `instructions/plan_artifact_contract.md` defining `/start-work` plan metadata/checklist format, validation rules, step transitions, and deviation capture requirements.
- Added `scripts/start_work_command.py` with `/start-work <plan>` execution, persisted checkpoint status, and deviation reporting (`status`, `deviations`).
- Added `/start-work`, `/start-work-status`, and `/start-work-deviations` aliases in `opencode.json`.
- Added `/start-work-bg` and `/start-work-doctor-json` aliases for background-safe queueing and execution health diagnostics.
- Added `instructions/plan_execution_workflows.md` with sample plans and direct/background/recovery workflows for `/start-work`.
- Added `instructions/todo_compliance_model.md` defining todo states, transition enforcement, bypass metadata, and compliance audit event format for Epic 15 Task 15.1.
- Added `scripts/todo_enforcement.py` with deterministic todo transition/completion validation and remediation hint helpers for Epic 15 Task 15.2.
- Added `scripts/todo_command.py` with `/todo status` and `/todo enforce` diagnostics for runtime compliance visibility.
- Added `/todo`, `/todo-status`, and `/todo-enforce` aliases in `opencode.json`.
- Added `instructions/resume_policy_model.md` defining interruption classes, resume eligibility/cool-down rules, attempt limits, escalation semantics, and deterministic reason codes for Epic 17 Task 17.1.
- Added `scripts/recovery_engine.py` implementing checkpoint loading, eligibility evaluation, idempotency gating, and persisted resume decision/transition trail events for Epic 17 Task 17.2.
- Added `scripts/resume_command.py` with `/resume status`, `/resume now`, and `/resume disable` runtime controls for Epic 17 Task 17.3.
- Added `/resume`, `/resume-status`, `/resume-now`, and `/resume-disable` aliases in `opencode.json`.
- Added interruption-class verification coverage for recovery eligibility and cooldown behavior across `tool_failure`, `timeout`, `context_reset`, and `process_crash`.
- Added `instructions/safe_edit_capability_matrix.md` defining Epic 18 Task 18.1 safe-edit operations, backend capability matrix, language/tool readiness checks, and guarded text fallback rules.
- Added `scripts/safe_edit_adapters.py` implementing deterministic semantic backend selection (LSP/AST/text fallback) and changed-reference validation helpers for Epic 18 Task 18.2.
- Added `scripts/safe_edit_command.py` with `/safe-edit status|plan|doctor` command surface and `/safe-edit*` aliases in `opencode.json` for Epic 18 Task 18.3.
- Added cross-language safe-edit verification coverage for semantic planning and changed-reference correctness across Python/TypeScript/Go/Rust fixtures.
- Added `instructions/checkpoint_snapshot_lifecycle.md` defining Epic 19 Task 19.1 snapshot schema, trigger cadence, retention, and rotation/compression rules.
- Added `scripts/checkpoint_snapshot_manager.py` implementing atomic checkpoint writes, integrity-aware load/list operations, and retention/rotation pruning with optional compression.
- Added `scripts/checkpoint_command.py` with `/checkpoint list|show|prune|doctor` checkpoint visibility and maintenance commands.
- Added deterministic checkpoint verification coverage for atomic writes, corrupted payload handling, integrity mismatch detection, bounded retention, and gzip rotation behavior.
- Added `instructions/execution_budget_model.md` defining Epic 20 Task 20.1 budget dimensions, profile defaults, threshold semantics, and override/emergency-stop rules.
- Added `scripts/execution_budget_runtime.py` implementing budget policy resolution, counter tracking, and threshold evaluation for runtime guardrails.
- Added `scripts/budget_command.py` with `/budget status|profile|override|doctor` controls for execution budget visibility and tuning.
- Added `/budget`, `/budget-status`, `/budget-profile`, `/budget-override`, and `/budget-doctor-json` aliases in `opencode.json`.
- Added `instructions/autoflow_command_contract.md` defining Epic 22 Task 22.1 `/autoflow` subcommands, validation/error contract, output schema modes, lifecycle states, and safety defaults.
- Added `scripts/autoflow_command.py` with `/autoflow start|status|resume|report|doctor` command controls over the current plan-execution backend.
- Added `instructions/pr_review_rubric.md` defining Epic 23 Task 23.1 deterministic risk categories, severity/confidence scoring, blocker evidence thresholds, and low-noise recommendation mapping for `/pr-review`.
- Added `scripts/pr_review_analyzer.py` implementing Epic 23 Task 23.2 diff parsing, changed-area classification, missing evidence detection, and deterministic rubric-aligned findings/recommendation output for PR risk triage.
- Added `scripts/pr_review_command.py` implementing Epic 23 Task 23.3 `/pr-review` command integration with concise/JSON review output, pre-merge checklist generation, and subsystem doctor diagnostics.
- Added `/pr-review`, `/pr-review-json`, `/pr-review-checklist`, and `/pr-review-doctor` aliases in `opencode.json`.
- Added `instructions/knowledge_capture_policy_contract.md` defining Epic 27 Task 27.1 entry taxonomy, confidence model, approval quality gates, and tagging/search metadata requirements.
- Added `scripts/knowledge_capture_pipeline.py` implementing Epic 27 Task 27.2 merged-PR/task-digest signal extraction, grouped draft generation with source links, and deterministic review/publish/archive lifecycle gating.
- Added `scripts/learn_command.py` implementing Epic 27 Task 27.3 `/learn capture|review|publish|search|doctor` flows with rules-injector candidates, `/autoflow` guidance payloads, and stale-entry maintenance support.
- Added `instructions/autopilot_command_contract.md` defining Epic 28 Task 28.1 `/autopilot` subcommands, required objective schema, lifecycle transitions, and dry-run-first safety defaults.
- Added `scripts/autopilot_runtime.py` implementing Epic 28 Task 28.2 bounded objective-cycle orchestration with per-cycle budget gating, checkpoint persistence, and deterministic progress/blocker recommendation payloads.
- Added `scripts/autopilot_integration.py` implementing Epic 28 Task 28.3 control-subsystem integration across autoflow transition reuse, todo/resume/checkpoint diagnostics, and confidence-triggered manual handoff mode.
- Added `scripts/autopilot_command.py` implementing Epic 28 Task 28.4 command UX controls for `/autopilot start|status|pause|resume|stop|report|doctor`.
- Added `/autopilot`, `/autopilot-status`, `/autopilot-report`, `/autopilot-pause`, `/autopilot-resume`, `/autopilot-stop`, and `/autopilot-doctor` aliases in `opencode.json`.
- Added objective scope guardrails in `scripts/autopilot_runtime.py` with deterministic `scope_violation_detected` hard-stop handling for out-of-scope cycle targets.
- Added `/autopilot resume --touched-paths <csv>` support in `scripts/autopilot_command.py` to validate cycle targets against declared objective scope.
- Expanded learn verification coverage for low-confidence review rejection, high-risk two-approval publish gating, and install-smoke enforcement of knowledge publish guardrails (Epic 27 Task 27.4).

### Changes
- Documented extension evaluation outcomes and when each tool is the better fit.
- Expanded install smoke and self-tests to cover non-interactive wizard execution paths.
- Expanded install smoke and selftest coverage for Neovim integration provisioning.
- Expanded installer and README guidance for direnv, gh-dash, ripgrep-all, and pre-commit + lefthook workflows.
- Updated `/mcp` and `/plugin` to resolve layered project/user config with runtime override support.
- Added selftest coverage for layered config precedence (`project > user > base`) and JSONC parsing.
- Expanded installer/readme/install-test coverage for layered config diagnostics.
- Migrated `/notify`, `/telemetry`, `/post-session`, `/policy`, and `/stack` state to layered config sections with legacy file fallback and env-var compatibility overrides.
- Expanded selftest coverage to validate layered command-state writes for telemetry/policy/post-session flows.
- Expanded selftest and installer smoke coverage for the background task manager backend.
- Integrated background task diagnostics into `/doctor` summary output.
- Expanded README async workflow examples for `/bg` including failure/recovery troubleshooting.
- Expanded selftest and install smoke coverage for `/refactor-lite` backend preflight and verification behavior.
- Added optional `/doctor` integration check for `refactor-lite` when backend script is present.
- Expanded `/refactor-lite` tests/docs for argument parsing, safe-vs-aggressive strategy guidance, and install smoke coverage.
- Added hook framework baseline module with `PreToolUse`/`PostToolUse`/`Stop` events, config normalization (`hooks.enabled`, `hooks.disabled`, `hooks.order`), and deterministic execution planning.
- Added initial safety hook implementations for continuation reminders, output truncation, and common error recovery hints with a new `/hooks` command wrapper.
- Added hook governance controls with global/per-hook toggles in config and telemetry-safe hook audit logging (`~/.config/opencode/hooks/actions.jsonl`).
- Added hook health diagnostics via `/hooks doctor --json` and wired hook checks into unified `/doctor` diagnostics.
- Added category-routing schema baseline (`quick`, `deep`, `visual`, `writing`) with deterministic fallback behavior and validation helpers.
- Added model-routing resolution engine with deterministic precedence/fallback tracing and integration points in stack profiles and install wizard model profile selection.
- Added `/model-profile` command aliases, practical routing guidance, and unified doctor visibility for model-routing health.
- Tightened model-routing verification coverage with deterministic fallback-reason assertions and expanded install smoke resolve scenarios.
- Expanded keyword mode docs with examples and anti-pattern guidance, plus stronger selftest/install smoke coverage for keyword toggle behavior.
- Added `/keyword-mode doctor --json` diagnostics and integrated keyword subsystem health into unified `/doctor` checks.
- Expanded keyword mode verification for false-positive resistance (partial words and code-literal contexts) and opt-out/toggle smoke scenarios.
- Expanded selftest coverage for conditional rule discovery and effective-stack resolution behavior.
- Added `/doctor` rules subsystem integration and expanded install/selftest coverage for rules command workflows.
- Expanded rules verification to cover always-apply behavior, equal-priority lexical ordering, and richer discovery scenarios.
- Expanded selftest coverage for context resilience policy validation and pruning behavior (dedupe, superseded writes, stale error purge, protected evidence retention).
- Expanded selftest coverage for context recovery outcomes, including resume hints and fallback-path diagnostics.
- Expanded doctor summary coverage to include context resilience subsystem health checks.
- Expanded selftest coverage for model-routing trace persistence and runtime fallback-chain reporting.
- Expanded README guidance with category-driven routing examples and troubleshooting steps for unexpected model selection.
- Expanded routing verification coverage for deterministic trace stability and explicit fallback/no-fallback explain outcomes, and added `/routing` smoke hints in install output.
- Expanded installer self-check coverage with `/autopilot` objective lifecycle smoke commands and executable wiring.
- Expanded unified `/doctor` integration checks to include the `/autopilot` subsystem.
- Expanded README with `/autopilot` quick-fix/feature/release workflows and paused/stopped troubleshooting guidance.
- Expanded autopilot verification coverage for scope bounding, budget-cap hard stops, and pause/resume/stop lifecycle transitions in selftest and install smoke paths.
- Added cross-cutting release slicing plan gates in `IMPLEMENTATION_ROADMAP.md` (Task C1) and documented phase readiness criteria in `README.md`.
- Added cross-cutting epic acceptance criteria template in `IMPLEMENTATION_ROADMAP.md` (Task C2) with measurable gates for functionality, reliability, docs, validation, evidence, and rollback.
- Added cross-cutting roadmap tracking cadence policy in `IMPLEMENTATION_ROADMAP.md` (Task C3) with weekly status logging, single-active-epic guidance, and monthly paused/postponed review checkpoints.
- Added cross-cutting command UX baseline completion notes in `IMPLEMENTATION_ROADMAP.md` (Task C4), including standardized shortcut/help/doctor discoverability and troubleshooting-friendly quick paths.
- Added `scripts/session_metadata_index.py` and integrated `/digest run` session index updates with deterministic event capture and retention pruning for Epic 6 Task 6.1.
- Added `scripts/session_command.py` and `/session*` aliases for Epic 6 Task 6.2, including list/show/search workflows and doctor diagnostics over indexed sessions.
- Added shared `resume_hints` guidance for Epic 6 Task 6.3 across `/resume status|now`, `/start-work recover`, and digest `plan_execution` snapshots.
- Updated roadmap/dashboard status alignment to mark Epic 6 and Epic 28 complete, including Task 28.5 verification closure notes.
- Reconciled roadmap dashboard status drift for Epic 25-E27 and marked cross-cutting delivery section complete to match shipped scope.
- Reconciled Epic 18 roadmap task checkbox state so Task 18.2/18.3 align with completed implementation notes and subtasks.
- Added measurable pause-exit criteria for E7/E10 in roadmap governance, including demand, prototype precision, and safety gating requirements.
- Added `/auto-slash` intent detection and preview-first dispatch for `/doctor`, `/stack`, `/nvim`, and `/devtools`, with per-command toggles and execution audit logging.
- Marked Epic 13 as in progress in the roadmap and completed Task 13.1 definition notes.
- Expanded install and selftest coverage for browser provider profile switching and missing dependency guidance.
- Expanded README wizard/browser guidance with provider trade-offs, stable-first defaults, and `/browser` usage examples.
- Expanded browser verification coverage to assert provider reset readiness and added install smoke checks that run browser status/doctor after switching across providers.
- Expanded install/selftest coverage for `/start-work` plan validation, execution state persistence, and deviation diagnostics.
- Expanded `/start-work` integrations with background queue handoff, digest recap payloads, and unified `/doctor` visibility.
- Expanded `/start-work` validation coverage for missing frontmatter, out-of-order ordinals, and recovery from invalid runtime state.
- Updated `/start-work` execution to enforce todo compliance transitions, emit audit events, and block completion when required items remain unchecked.
- Integrated todo compliance checks into `/doctor` summary, installer self-checks, and install-test smoke coverage.
- Expanded selftest coverage for todo transition gating, completion blocking, and bypass audit-event payload validation.
- Marked Epic 17 as in progress and completed Task 17.1 resume-policy definition notes in the roadmap.
- Added `/start-work recover` backend path with explicit interruption class handling and approval-gated replay for non-idempotent pending steps.
- Added human-readable recovery reason output (`reason`) for resume eligibility/execution responses and documented recovery playbooks in README.
- Expanded install smoke flow to include interrupted-run replay scenarios with non-idempotent approval gating for `/resume now`.
- Marked Epic 18 as in progress and completed Task 18.1 safe-edit capability definition notes in the roadmap.
- Expanded selftest coverage for safe-edit adapter backend selection, guarded fallback failure modes, and changed-reference validation behavior.
- Integrated `safe-edit` diagnostics into unified `/doctor` and expanded README/install guidance with semantic planning examples.
- Expanded fallback verification for missing-scope and unsupported-language failure modes, and added `/safe-edit plan` installer smoke coverage.
- Marked Epic 19 as in progress and completed Task 19.1 checkpoint lifecycle definition notes in the roadmap.
- Integrated checkpoint snapshot persistence into `/start-work` and `/start-work recover`, and expanded selftest coverage for checkpoint list/show/prune behavior.
- Integrated checkpoint diagnostics into unified `/doctor`, expanded README command examples, and added selftest coverage for `/checkpoint` command flows.
- Expanded installer self-check smoke flow and command hints to include `/checkpoint list|show|prune|doctor` lifecycle checks.
- Marked Epic 20 as in progress and completed Task 20.1 execution budget model definition notes in the roadmap.
- Integrated budget runtime evaluation into `/start-work` and `/start-work recover`, including `budget_stopped` hard-stop behavior and actionable continuation recommendations.
- Integrated budget diagnostics into unified `/doctor` summary checks and expanded selftest/install smoke coverage for budget profile+override workflows.
- Updated README and roadmap notes to document budget workload tuning commands and Epic 20 Task 20.3 completion.
- Expanded budget verification coverage for invalid override input handling and usage guidance in selftest.
- Marked Epic 20 Task 20.4 complete and promoted Epic 20 status to done in the roadmap.
- Marked Epic 22 as in progress and completed Task 22.1 contract definition notes in the roadmap.
- Expanded selftest coverage with `/autoflow` adapter status and explain-path checks for illegal transitions and resume-gating fallback reason codes.
- Integrated `/autoflow` diagnostics into unified `/doctor` and documented migration guidance from `/start-work` and `/resume` flows.
- Expanded `/autoflow` verification coverage for report lifecycle payloads and approval-gated resume recovery paths in selftest.
- Marked Epic 22 Task 22.4 complete and promoted Epic 22 status to done in the roadmap.
- Marked Epic 23 as in progress and completed Task 23.1 rubric-definition notes in the roadmap.
- Moved `plan_execution` runtime persistence out of `opencode.json` into `~/.config/opencode/my_opencode/runtime/plan_execution.json` to prevent OpenCode startup failures caused by unrecognized top-level config keys.
- Added selftest coverage for `/pr-review` analyzer missing-evidence and blocker-evidence decision paths, and marked Task 23.2 complete in the roadmap.
- Integrated `pr-review` checks into unified `/doctor`, updated installer self-check/hints for PR review workflows, and marked Task 23.3 complete in the roadmap.
- Expanded pr-review verification coverage for risk-detection false-positive control and missing-evidence behavior, and marked Epic 23 Task 23.4/exit criteria complete in the roadmap.
- Added release-train policy contract covering deterministic preflight gates, semantic-version blocking rules, and partial-failure rollback reason codes; marked Epic 24 Task 24.1 complete in the roadmap.
- Added `release_train_engine.py` backend with deterministic release preflight diagnostics, draft-note generation from git history, and confirmation-gated publish dry-run flow; marked Epic 24 Task 24.2 complete in the roadmap.
- Added `/release-train` command integration with aliases, doctor/install smoke wiring, and `make release-check VERSION=x.y.z` preflight gating via release-train diagnostics; marked Epic 24 Task 24.3 complete in the roadmap.
- Expanded release-train verification coverage for breaking-change/version mismatch blocking and publish dry-run vs confirmation gating, and marked Epic 24 Task 24.4/exit criteria complete in the roadmap.
- Added hotfix-mode policy contract for incident activation, mandatory non-skippable checks, reduced validation boundaries, and post-incident follow-up/audit requirements; marked Epic 25 Task 25.1 complete in the roadmap.
- Added `hotfix_runtime.py` backend implementing constrained incident runtime profiles, rollback checkpoint capture, and append-only timeline/closure guardrails; marked Epic 25 Task 25.2 complete in the roadmap.
- Added `/hotfix` command integration with aliases, doctor/install wiring, and post-incident reminder guidance backed by `hotfix_command.py`; marked Epic 25 Task 25.3 complete in the roadmap.
- Expanded hotfix verification coverage for dirty-worktree guardrail blocking, rollback closure lifecycle checks, and install-smoke enforcement of `/hotfix close` follow-up metadata; marked Epic 25 Task 25.4 and exit criteria complete in the roadmap.
- Added health-score policy contract defining indicator schema, weighted threshold model, and drift suppression-window behavior for Epic 26 Task 26.1.
- Added `health_score_collector.py` backend for health signal collection, weighted score computation, drift suppression-state tracking, and runtime snapshot history persistence; marked Epic 26 Task 26.2 complete in the roadmap.
- Added `/health` command integration with status/trend/drift reporting, JSON export outputs, doctor/install smoke wiring, and score-bucket remediation guidance; marked Epic 26 Task 26.3 complete in the roadmap.
- Expanded health verification coverage for deterministic score stability, precise policy-drift attribution, and install-smoke drift refresh checks; marked Epic 26 Task 26.4 and exit criteria complete in the roadmap.

</details>

## v0.2.0 - 2026-02-12

**Follow a session after it ends.** [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.2.0) · [Notifications](https://github.com/dmoliveira/my_opencode/pull/17) · [Digests](https://github.com/dmoliveira/my_opencode/pull/18)

<details>
<summary>Notification, digest and policy changes</summary>

### Adds
- Added `/notify` command with granular controls (global, channel, event, and per-event channel), plus shortcut commands and presets.
- Added `/digest` command enhancements including `--run-post`, plus a session wrapper script for digest on exit/Ctrl+C.
- Added `/telemetry` command for LangGraph/local endpoint forwarding with endpoint, timeout, per-event toggles, and diagnostics.
- Added `/post-session` command to configure and run post-session test/lint hooks with timeout and run-on policies.
- Added `/policy` command with `strict`, `balanced`, and `fast` permission-risk presets.
- Added `/notify doctor` and `/digest doctor` diagnostics with JSON output for automation.

### Changes
- Expanded installer self-check and command hints to include notify, digest, telemetry, post-session, and policy workflows.
- Expanded deterministic self-tests and `make install-test` coverage across notify, digest, telemetry, post-session, and policy flows.
- Updated README with complete usage, shortcuts, and configuration guidance for new command groups.

### Fixes
- Hardened notification config parsing to safely handle invalid/non-boolean values.

</details>

## v0.1.1 - 2026-02-11

**Make setup testable.** [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.1.1) · [JSON diagnostics, CI and Make](https://github.com/dmoliveira/my_opencode/pull/14)

<details>
<summary>Automation and maintenance changes</summary>

### Adds
- Added `/plugin doctor --json` output for automation and CI integrations.
- Added plugin command next-step suggestions and `/plugin help` guidance output.
- Added autocomplete-friendly shortcut commands for plugin toggles and profiles.
- Added GitHub Actions CI workflow for script/config validation and installer smoke tests.
- Added `Makefile` with `help`, `validate`, `doctor`, `doctor-json`, `install-test`, and `release` targets.

### Changes
- Expanded README with maintenance commands and machine-readable diagnostics usage.

### Fixes
- Added `.gitignore` entries for Python cache artifacts.

</details>

## v0.1.0 - 2026-02-11

**First public release.** [GitHub release](https://github.com/dmoliveira/my_opencode/releases/tag/v0.1.0) · [Installer, profiles and setup keys](https://github.com/dmoliveira/my_opencode/pull/12)

<details>
<summary>Original installation and plugin controls</summary>

### Adds
- Added portable OpenCode config with global symlink-based install flow.
- Added `/mcp` command with internal toggles for `context7` and `gh_grep`.
- Added `/plugin` command with stable/experimental plugin management.
- Added `/plugin doctor` diagnostics for plugin prerequisites.
- Added `/setup-keys` command for copy-paste API key setup snippets.
- Added installer self-check and `--non-interactive` mode for CI/bootstrap.
- Added MIT license and expanded setup/usage documentation.

### Changes
- Set stable plugin defaults to `notifier`.
- Kept `morph` and `worktree` as opt-in experimental plugins.

### Removals
- Removed external helper binaries in favor of internal OpenCode commands.

### Fixes
- Improved plugin management safety so `/plugin enable all` only targets stable plugins.
- Added clearer troubleshooting guidance for missing API key prerequisites.

</details>

[↑ Back to current work](#unreleased) · [All GitHub releases](https://github.com/dmoliveira/my_opencode/releases)
