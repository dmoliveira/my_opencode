# README Deep Notes

> **Historical notes for [v1.0.0](https://github.com/dmoliveira/my_opencode/tree/v1.0.0).**
> For OpenCode V2 use the [command handbook](command-handbook.md) and
> [project assets](asset-tools.md).

> [!NOTE]
> **Historical archive.** Some installation and command examples below are
> obsolete. Use the [quickstart](quickstart.md), [V2 reference](tooling-quick-ref.md)
> or [V1 handbook](command-handbook.md) for current instructions.

**Safety hold:** Background mutations, untrusted background-record reads, and
live ast-grep installation, retries, recovery, or version probes are not safe
to run as examples. Live Playwright CLI installation and retries are also on
hold. Preserve ast-grep journals and stages and the Playwright CLI cache.
`/doctor`, `/doctor status`, and `/doctor run` also access the background store
and its lock; avoid them on live state that must be preserved. Some health and
swarm operations read background records. See the [safety holds](quickstart.md#safety-holds-for-optional-tools).

## Roadmap plan 🗺️

- Track upcoming orchestration features in `IMPLEMENTATION_ROADMAP.md`.
- Release slicing baseline (Task C1) now groups delivery into deterministic phases (A-N) with explicit readiness gates per slice.
- Epic acceptance baseline (Task C2) now defines reusable completion criteria for functional behavior, reliability, docs quality, validation gates, and rollback evidence.
- Tracking cadence baseline (Task C3) now requires weekly roadmap status entries, a single active `in_progress` epic, and monthly review of paused/postponed epics.
- Command UX baseline (Task C4) now standardizes shortcut aliases, help/doctor discoverability, and troubleshooting-first quick paths across command families.
- Session intelligence baseline (E6-T1) now records digest-linked session metadata in `~/.config/opencode/sessions/index.json` with retention pruning for stale or oversized histories.
- Session command baseline (E6-T2) now exposes `/session list|show|search` plus `/session doctor` for indexed-session visibility and diagnostics.
- Resume support baseline (E6-T3) now emits actionable `resume_hints` in `/resume` and `/start-work recover` JSON output, and includes resume eligibility hints in digest `plan_execution` snapshots.
- Roadmap status sync marks Epic 6 and Epic 28 complete after verification and aligns dashboard/task state with shipped functionality.
- Dashboard reconciliation now aligns Epic 25-E27 summary statuses with completed implementation sections.
- Epic 18 roadmap task checkboxes now align with previously shipped safe-edit adapter and command-integration completion notes.
- Paused-epic governance now defines measurable exit criteria for E7/E10 promotion, including demand/prototype/safety gates.
- Auto-slash detector now ships with preview-first dispatch, per-command toggles, and execution audit logging for E10 intent routing.

Release slicing gate checklist (per phase):

- command contracts and user workflows are documented (`README` + relevant `instructions/*`)
- validation bundle passes: `make validate`, `make selftest`, `make install-test`
- rollback/remediation notes are explicit for newly introduced runtime controls
- roadmap/checklist/changelog entries are updated before merge

## Safe-edit capability baseline

Epic 18 Task 18.1 defines the semantic safe-edit baseline in:

- `instructions/safe_edit_capability_matrix.md`

Current scope includes:

- supported operations: `rename`, `extract`, `organize_imports`, `scoped_replace`
- operation/backend matrix: preferred LSP/AST path plus guarded text fallback
- deterministic availability checks for language, LSP, and AST readiness
- explicit fallback blocking conditions and reason-code contract for explainability

Task 18.2 implementation baseline:

- adapter module: `scripts/safe_edit_adapters.py`
- operation planner: deterministic backend choice (`lsp`, `ast`, or guarded `text` fallback)
- validation helper: changed-reference verification for rename-like symbol updates

Task 18.3 command integration:

- command module: `scripts/safe_edit_command.py`
- diagnostics: `/safe-edit status --json`, `/safe-edit doctor --json`
- planning surface: `/safe-edit plan --operation <rename|extract|organize_imports|scoped_replace> --scope <glob[,glob...]> [--allow-text-fallback] --json`

Examples:

```text
/safe-edit status --json
/safe-edit plan --operation rename --scope scripts/*.py --json
/safe-edit plan --operation scoped_replace --scope scripts/*.py --allow-text-fallback --json
/safe-edit doctor --json
```

Verification notes:

- selftest now covers cross-language rename/reference validation samples (`python`, `typescript`, `go`, `rust`).
- fallback tests cover explicit-scope gating and unsupported-language failure paths.
- install smoke now exercises `/safe-edit plan` in addition to status/doctor checks.

## Checkpoint snapshot baseline

Epic 19 Task 19.1 defines checkpoint snapshot lifecycle semantics in:

- `instructions/checkpoint_snapshot_lifecycle.md`

Current baseline includes:

- snapshot schema for step state, context digest, command outcomes, and integrity metadata.
- deterministic trigger boundaries (`step_boundary`, `error_boundary`, `timer`, `manual`) with coalescing behavior.
- retention/rotation defaults (bounded history per run plus terminal snapshot preservation).
- optional history compression policy with checksum continuity requirements.

Task 19.2 implementation baseline:

- manager module: `scripts/checkpoint_snapshot_manager.py`
- persistence semantics: atomic writes to `checkpoints/<run_id>/history/<snapshot_id>.json` and `checkpoints/<run_id>/latest.json`
- runtime integration: `/start-work` and `/start-work recover` now persist checkpoint snapshots after state writes
- lifecycle controls: list/show/prune APIs with integrity verification and bounded retention defaults

Task 19.3 visibility tooling:

- command module: `scripts/checkpoint_command.py`
- command surface: `/checkpoint list|show|prune|doctor`
- doctor integration: unified `/doctor run --json` now includes checkpoint health checks

Examples:

```text
/checkpoint list --json
/checkpoint show --snapshot latest --json
/checkpoint prune --max-per-run 50 --max-age-days 14 --json
/checkpoint doctor --json
```

Task 19.4 verification notes:

- selftest verifies atomic checkpoint writes and deterministic corruption/integrity-failure reason codes.
- retention tests verify bounded per-run history and gzip rotation for older snapshots.
- install smoke now exercises `/checkpoint list|show|prune|doctor` alongside `/start-work` recovery flows.

## Execution budget baseline

Epic 20 Task 20.1 defines execution budget guardrail policy in:

- `instructions/execution_budget_model.md`

Current baseline includes:

- budget dimensions for wall-clock duration, tool-call count, and token estimates.
- profile defaults for `conservative`, `balanced`, and `extended` execution envelopes.
- deterministic soft/hard threshold semantics and reason-code contract.
- auditable override and emergency-stop behavior with bounded escalation limits.

Task 20.2 runtime integration:

- runtime module: `scripts/execution_budget_runtime.py`
- `/start-work` and `/start-work recover` now emit budget counters, threshold evaluation, and recommendations in JSON reports
- hard-limit crossings transition run state to `budget_stopped` with deterministic `budget_*` reason codes
- `/start-work status` and `/start-work doctor` include persisted budget diagnostics

Task 20.3 commands and diagnostics:

- command module: `scripts/budget_command.py`
- command surface: `/budget status|profile|override|doctor`
- unified diagnostics: `/doctor run --json` includes budget guardrail health checks
- runtime tuning path: profile switching plus auditable temporary overrides for high-variance workloads

Examples:

```text
/budget status --json
/budget profile conservative
/budget override --tool-call-count 120 --token-estimate 120000 --reason "large refactor" --json
/budget override --clear --json
/budget doctor --json
```

Task 20.4 verification notes:

- selftest covers PASS/WARN/FAIL budget threshold evaluation and `budget_stopped` hard-stop behavior in `/start-work`.
- selftest covers override apply/clear paths plus invalid override input rejection with deterministic usage guidance.
- install smoke includes `/budget status`, `/budget override`, `/budget doctor`, and `/budget override --clear` checks.

## Autoflow contract baseline

Epic 22 Task 22.1 defines unified orchestration command semantics in:

- `instructions/autoflow_command_contract.md`

Current baseline includes:

- `/autoflow` subcommands: `start`, `status`, `resume`, `report`, `doctor`
- deterministic validation/error payload rules with stable reason codes and remediation hints
- concise human output plus structured `--json` schema for automation
- lifecycle status model and recovery gating for the active `/autoflow` surface

Task 22.2 orchestration baseline:

- primitive composition: `plan`, `todo_compliance`, `budget`, `checkpoint`, `resume`, and `loop_guard`
- deterministic transition matrix for `start|status|resume|report|doctor`
- explain path that returns trace entries plus fallback intent/reason when transitions are illegal or resume gating fails

Task 22.3 safety and usability controls:

- command module: `scripts/autoflow_command.py`
- migration path from low-level commands to `/autoflow`:
  - `/start-work <plan.md>` -> `/autoflow start <plan.md>`
  - `/start-work status --json` -> `/autoflow status --json`
  - `/start-work deviations --json` -> `/autoflow report --json`
  - `/resume now --interruption-class <class> --json` -> `/autoflow resume --interruption-class <class> --json`

Task 22.4 verification notes:

- selftest validates `/autoflow` lifecycle coverage across `start -> status/report` with deterministic payload assertions.
- selftest validates `/autoflow resume` recovery gating for non-idempotent steps and explicit approval replay.
- install smoke validates `/autoflow status`, `/autoflow report`, and `/autoflow doctor` happy-path controls.

Runtime storage note:

- `plan_execution` runtime state is persisted to `~/.config/opencode/my_opencode/runtime/plan_execution.json`.
- this avoids invalid top-level keys in `~/.config/opencode/opencode.json` and prevents OpenCode startup config parsing errors.

## PR review rubric baseline

Epic 23 Task 23.1 defines pre-merge risk scoring semantics in:

- `instructions/pr_review_rubric.md`

Current baseline includes:

- deterministic risk categories for `security`, `data_loss`, `migration_impact`, `test_coverage`, and `docs_changelog`.
- explicit severity (`S0-S3`) and confidence (`C0-C3`) scales with conservative blocker thresholds.
- required evidence contract for every finding (`file_refs`, rationale, and remediation), plus hard-evidence gating for blocker recommendations.
- low-noise recommendation mapping (`approve`, `needs_review`, `changes_requested`, `block`) with deterministic tie-break behavior.

Task 23.2 analyzer baseline:

- analyzer module: `scripts/pr_review_analyzer.py`
- parses unified git diffs (`git diff --unified=0`) into file/line evidence and classifies changed areas.
- emits rubric-aligned findings with deterministic severity/confidence and `file_refs`.
- detects missing release evidence (`tests`, `README`, `CHANGELOG`) and folds gaps into recommendation scoring.

Examples:

```text
python3 ~/.config/opencode/my_opencode/scripts/pr_review_analyzer.py analyze --base main --head HEAD --json
python3 ~/.config/opencode/my_opencode/scripts/pr_review_analyzer.py analyze --diff-file /tmp/pr.diff --json
```

Task 23.3 command integration:

- command module: `scripts/pr_review_command.py`
- command surface: `/pr-review`, `/pr-review-json`, `/pr-review-checklist`, `/pr-review-doctor`
- doctor integration: unified `/doctor run --json` includes `pr-review` subsystem readiness

Warning vs blocker triage flow:

- `block`: at least one `S3` finding with `C2+` confidence and hard evidence; do not merge until fixed.
- `changes_requested`: repeated `S2` findings with concrete remediation and missing evidence.
- `needs_review`: medium-risk findings or uncertain evidence requiring reviewer attention.
- `approve`: no meaningful risk findings beyond informational noise.

Examples:

```text
/pr-review --base main --head HEAD --json
/pr-review checklist --base main --head HEAD --json
/pr-review doctor --json
```

Task 23.4 verification notes:

- selftest validates blocker detection for hard-evidence security findings and missing-evidence recommendation behavior.
- selftest validates false-positive control for docs-only diffs (`recommendation=approve`, no findings).
- install smoke validates `/pr-review`, `/pr-review checklist`, and `/pr-review doctor` command paths.

Task 24.1 release policy contract notes:

- release preconditions now require clean git state plus passing `make validate`, `make selftest`, and `make install-test` evidence before publish readiness.
- semantic-version gating now defines deterministic patch/minor/major validation and breaking-change mismatch blocking.
- rollback policy now defines partial-failure handling with explicit reason codes and follow-up guidance.

Task 24.2 release assistant engine notes:

- backend module: `scripts/release_train_engine.py` with `status`, `prepare`, `draft`, `publish`, and `doctor` command flows.
- `prepare` emits deterministic `reason_codes` and remediation for clean-tree, branch, validation, changelog, and semver gating checks.
- `draft` composes release-note entries from git history since the latest (or provided) tag.
- `publish` enforces readiness and explicit confirmation, with dry-run and rollback action metadata.

Task 24.3 command integration notes:

- command module: `scripts/release_train_command.py`
- command surface: `/release-train`, `/release-train-json`, `/release-train-prepare`, `/release-train-draft`, `/release-train-doctor`
- doctor integration: unified `/doctor run --json` now includes `release-train` subsystem readiness checks.
- release-check integration: `make release-check VERSION=x.y.z` now invokes release-train preflight gating.

Examples:

```text
/release-train status --json
/release-train prepare --version 0.3.0 --json
/release-train draft --head HEAD --json
/release-train doctor --json
```

Task 24.4 verification notes:

- selftest validates breaking-change/changelog mismatch blocking with `version_mismatch_breaking_change` reason codes.
- selftest validates publish behavior split between `--dry-run` pass and confirmation-required blocking for live publish.
- install smoke validates `/release-train` status, prepare, draft, and doctor command paths.

Task 25.1 hotfix policy contract notes:

- hotfix activation now requires incident id, declared scope, declared impact, and recorded operator context.
- mandatory guardrails define non-skippable checks for git hygiene, `make validate`, rollback checkpoint, and timeline completeness.
- reduced validation profile allows targeted tests during incident response but requires deferred full-suite follow-up with ownership.
- post-incident closure now requires follow-up issue linkage, deferred validation plan, and timeline export artifacts.

Task 25.2 hotfix runtime notes:

- backend module: `scripts/hotfix_runtime.py` with `start`, `checkpoint`, `mark-patch`, `validate`, `close`, `status`, and `doctor` flows.
- runtime profile now persists constrained budget and tool-permission defaults for incident handling.
- rollback checkpoint and patch/validation events are captured in append-only timeline records.
- closure now enforces follow-up issue linkage and deferred validation ownership metadata.

Task 25.3 hotfix command integration notes:

- command module: `scripts/hotfix_command.py`
- command surface: `/hotfix`, `/hotfix-json`, `/hotfix-start`, `/hotfix-status`, `/hotfix-close`, `/hotfix-remind`, `/hotfix-doctor`
- doctor integration: unified `/doctor run --json` now includes `hotfix` subsystem readiness checks.
- install/self-check integration: installer smoke now exercises hotfix start, checkpoint, validate, status, remind, close, and doctor paths.

Examples:

```text
/hotfix start --incident-id INC-42 --scope patch --impact sev2 --json
/hotfix status --json
/hotfix close --outcome resolved --followup-issue bd-123 --deferred-validation-owner oncall --deferred-validation-due 2026-03-01 --json
/hotfix remind --json
/hotfix doctor --json
```

Task 25.4 hotfix verification notes:

- selftest now validates mandatory guardrail enforcement for dirty-worktree incident start blocking (`reason_code=dirty_worktree`).
- selftest now validates rollback incident flow end-to-end (`scope=rollback`) including `rollback_applied` timeline events and closure with `outcome=rolled_back`.
- install smoke now validates both failure and success closure paths for `/hotfix close` to ensure follow-up metadata remains mandatory.

Task 26.1 health model contract notes:

- policy contract: `instructions/health_score_policy_contract.md`
- indicator model covers validation health, git/release hygiene, policy drift, automation reliability, and operational freshness.
- weighted scoring now defines deterministic penalties and status thresholds (`healthy`, `degraded`, `critical`).
- drift alert suppression now defines per-reason suppression keys, 24h default windows, and critical bypass behavior.

Task 26.2 health collector backend notes:

- backend module: `scripts/health_score_collector.py`
- collector now aggregates repo/runtime health signals across validation targets, git hygiene, policy drift, automation reliability, and freshness debt.
- scoring now applies weighted penalties with forced-status escalation rules from the Epic 26 contract.
- runtime persistence now writes latest and append-only history snapshots plus suppression-window state for repeated drift alerts.

Task 26.3 health command integration notes:

- command module: `scripts/health_command.py`
- command surface: `/health status|trend|drift|doctor`
- JSON export paths: trend and drift output are CLI-friendly JSON payloads for dashboards/CI ingestion.
- remediation guidance now includes score-bucket defaults (`healthy`, `degraded`, `critical`) when indicator-specific actions are missing.

`/health`, health status, and drift refreshes may read the background job
index; do not use them with untrusted job records. Other command examples:

```text
/health trend --limit 10 --json
/health doctor --json
```

Task 26.4 health verification notes:

- selftest now validates score determinism by repeating `/health status --force-refresh --json` on unchanged repository signals.
- selftest now validates drift precision by injecting budget profile drift and asserting `policy_drift_detected` attribution under `runtime_policy_drift`.
- install smoke now validates drift force-refresh behavior under controlled profile drift in temporary config state.

Task 27.1 knowledge capture contract notes:

- policy contract: `instructions/knowledge_capture_policy_contract.md`
- entry taxonomy now defines `pattern`, `pitfall`, `checklist`, and `rule_candidate` capture types.
- confidence scoring now uses deterministic factor weights (`evidence_quality`, `repeatability`, `scope_clarity`, `freshness`) for publish eligibility.
- approval quality gates now require evidence links, confidence thresholds, and reviewer metadata before publication.

Task 27.2 knowledge pipeline backend notes:

- backend module: `scripts/knowledge_capture_pipeline.py`
- extraction pipeline now collects merged-PR signals from git history and task digest signals from JSON digest artifacts.
- draft generation now groups signals by objective key (`E##-T##`) and emits evidence-linked draft entries with deterministic confidence scoring.
- lifecycle transitions now enforce review/publish/archive quality gates with explicit failure reason codes and approval metadata.

Task 27.3 learn command and integration notes:

- command module: `scripts/learn_command.py`
- command surface: `/learn capture|review|publish|search|doctor` with JSON-friendly outputs for automation.
- publish/search outputs now include `rule_injector_candidates` and `autoflow_guidance` so published patterns can be reused by rule workflows and `/autoflow` planning docs.
- maintenance workflow: use `/learn search --status published --json` to inspect stale or low-confidence entries, then archive or refresh entries before they drive automation.

Examples:

```text
/learn capture --limit 20 --json
/learn review --entry-id kc-e27-t2 --summary "reviewed guidance" --confidence 90 --risk medium --json
/learn publish --entry-id kc-e27-t2 --approved-by oncall --json
/learn search --query release --json
/learn doctor --json
```

Task 27.4 learn verification notes:

- selftest now validates extraction quality thresholds by asserting `/learn review` rejects low-confidence drafts.
- selftest now validates publish permissions by enforcing high-risk dual-approval gates before `/learn publish` can succeed.
- install smoke now validates the same high-risk publish guardrail by expecting single-approval failure and second-approval success.

Task 28.1 autopilot contract notes:

- policy contract: `instructions/autopilot_command_contract.md`
- command surface now defines `/autopilot start|go|status|pause|resume|stop|report` with JSON output requirements.
- objective schema now supports dual completion modes: `completion-mode=promise` (default, requires `<promise>DONE</promise>`) and `completion-mode=objective` (done-criteria gates).
- `/autopilot start` and `/autopilot go` infer missing fields for context-first usage and default to promise-based continuous operation.
- safety defaults now require dry-run preview before first stateful cycle and enforce budget/scope guardrails with explicit reason codes.

Task 28.2 autopilot loop backend notes:

- backend module: `scripts/autopilot_runtime.py`
- runtime now validates objective schema and materializes bounded execution cycles from `done-criteria`.
- cycle execution now applies budget guardrails per cycle and writes mandatory checkpoint snapshots for initialization and each cycle evaluation.
- loop payloads now emit deterministic progress counts, blocker reason codes, and next-action recommendations (including budget hard-stop guidance).

Task 28.3 autopilot control-integration notes:

- integration module: `scripts/autopilot_integration.py`
- `/autoflow` bridge reuse now maps autopilot run states into deterministic autoflow transition evaluations.
- control diagnostics now combine todo-enforcement, resume eligibility, and checkpoint-count signals for operator visibility.
- confidence-drop behavior now enforces explicit manual handoff mode (`reason_code=confidence_drop_requires_handoff`) before autonomous progression resumes.

Task 28.4 autopilot command UX/workflow notes:

- command module: `scripts/autopilot_command.py`
- canonical slash command is `/autopilot` with subcommands `start|go|status|pause|resume|stop|report|doctor`
- objective-mode uses `/autopilot go --completion-mode objective ...` when you want done-criteria gates instead of promise token.
- canonical guidance should prefer `/autopilot ...`, even when compatibility aliases exist for operator convenience.
- unified workflow controls now expose `start|go|status|pause|resume|stop|report|doctor` with deterministic JSON payloads and reason codes.
- status/report/go payloads now include gateway bridge telemetry via `gateway_loop_state` and `gateway_orphan_cleanup`.
- legacy `/start-work*` compatibility aliases remain secondary to `/autoflow` and should not be used in new guidance.
- resume path now supports `--touched-paths <csv>` to enforce objective scope boundaries before cycle execution.

Autopilot gateway telemetry fields (`--json`):

| Field | Type | Meaning |
|---|---|---|
| `gateway_runtime_mode` | `string` | Active routing mode for autopilot controls: `plugin_gateway` when gateway plugin is enabled and hook-complete, otherwise `python_command_bridge`. |
| `gateway_runtime_reason_code` | `string` | Routing decision reason (`gateway_plugin_ready`, `gateway_plugin_disabled`, `gateway_plugin_not_ready`). |
| `gateway_plugin_enabled` | `boolean` | Whether gateway-core file plugin is currently enabled in layered config. |
| `gateway_bun_available` | `boolean` | Whether an optional standalone `bun` executable is currently available; direct built gateway entries do not require it. |
| `gateway_missing_hook_capabilities` | `string[]` | Missing required dist hook capabilities when plugin mode cannot be selected. |
| `gateway_loop_state` | `object|null` | Current loop state for the active runtime mode; bridge state is hidden when plugin mode is active. |
| `gateway_loop_state_reason_code` | `string` | Loop state selection reason (`loop_state_available`, `bridge_state_ignored_in_plugin_mode`). |
| `gateway_orphan_cleanup.attempted` | `boolean` | Always `true` when status snapshot runs cleanup check. |
| `gateway_orphan_cleanup.changed` | `boolean` | `true` when stale/invalid active loop was deactivated and state file was updated. |
| `gateway_orphan_cleanup.reason` | `string` | Cleanup outcome reason: `state_missing`, `not_active`, `within_age_limit`, `invalid_started_at`, or `stale_loop_deactivated`. |
| `gateway_orphan_cleanup.state_path` | `string|null` | State file path only when cleanup mutated persisted bridge state. |
| `gateway_orphan_cleanup.error` | `object|null` | Structured gateway-state protocol error when cleanup cannot acquire or safely inspect state. |

Gateway status and doctor also expose `gateway_state_lock` and
`state_protocol_errors`. The fixed lock is
`.opencode/gateway-core.state.json.lock`; it is never reclaimed from PID or age
heuristics. If a lock remains, stop its owner first, then remove it manually.
Malformed, unsafe, or contended state is reported with a stable reason code
instead of being overwritten.

```bash
# Quick-fix objective (single-script scope)
/autopilot start --goal "patch failing smoke check" --scope "scripts/install.sh" --done-criteria "install-test passes" --max-budget conservative --json
/autopilot status --json
/autopilot report --json

# Context-first one-shot iteration (start-or-resume and run bounded cycles)
/autopilot go --goal "continue active docs request" --max-cycles 10 --json

# Canonical stop flow
/autopilot stop --reason "finish docs checklist end-to-end" --json

# Objective-gate completion mode (alternative to promise mode)
/autopilot go --completion-mode objective --goal "close all docs checklists" --scope "docs/**" --done-criteria "all docs updated;checks green" --max-budget balanced

# Feature objective (multi-step implementation)
/autopilot start --goal "ship command UX polish" --scope "scripts/*.py, README.md" --done-criteria "code complete;docs updated;validation green" --max-budget balanced --json
/autopilot pause --json
/autopilot resume --confidence 0.9 --tool-calls 1 --token-estimate 120 --json

# Release objective (high signal, high control)
/autopilot start --goal "prepare release candidate" --scope "CHANGELOG.md, README.md, scripts/**" --done-criteria "release checks pass;notes updated" --max-budget conservative --json
/autopilot stop --reason "manual release hold" --json

# Troubleshooting for paused/stopped runs
/autopilot doctor --json
/autopilot report --json
```

- troubleshooting guide:
  - `autopilot_runtime_missing`: initialize objective with `/autopilot start ...`.
  - `confidence_drop_requires_handoff`: operator review required before calling `/autopilot resume`.
  - `budget_*`: reduce scope or lower cycle load, then resume with conservative increments.
  - `scope_violation_detected`: remove out-of-scope targets or tighten `--touched-paths` to declared objective scope.
  - `autopilot_stop_requested`: inspect `/autopilot report` and start a fresh run when ready.

Task 28.5 autopilot verification notes:

- selftest now validates scope-bounded cycle execution (`scope_violation_detected`) and budget hard-stop behavior for `/autopilot resume`.
- selftest now validates pause/resume/stop transitions through repeated `/autopilot status` checks after each lifecycle control action.
- install smoke now exercises `/autopilot` objective lifecycle with both in-scope resume and explicit out-of-scope failure scenario (`|| true` guard) before stop/doctor checks.

## External plugin policy 🔌

Managed installs use only the maintained local `gateway-core` plugin. The former curated aliases are retired:

- `@mohak34/opencode-notifier@latest` duplicated gateway notifications and added another subprocess and timer policy surface.
- `github:JRedeker/opencode-morph-fast-apply` introduced remote code egress and a second privileged write path.
- `github:kdcokenny/opencode-worktree` lacked a packaged release and conflicted with the repository's governed worktree and PR lifecycle.

`/plugin profile lean` removes those exact legacy string or tuple entries while preserving manually managed unknown plugins. Legacy `stable`, `experimental`, and installer `custom` selections normalize to the same external-free policy. No replacement plugin was selected because reviewed notifier, Morph, context-pruning, and PTY candidates overlapped existing gateway, Codememory, or tmux capabilities more than they improved the workflow.

## Installed instruction packs 📘

- `instructions/shell_strategy.md` - non-interactive shell strategy rules to avoid hangs and improve autonomous execution.
- `instructions/release_train_policy_contract.md` - release preflight, semver gating, reason-code, and rollback contract for upcoming `/release-train` flows.
- `instructions/hotfix_mode_policy_contract.md` - incident hotfix activation, mandatory safety checks, reduced validation limits, and follow-up audit contract.
- `instructions/health_score_policy_contract.md` - repo health indicator model, weighted thresholds, and drift suppression-window contract.
- `instructions/knowledge_capture_policy_contract.md` - reusable-learning entry schema, confidence scoring, approval quality gates, and search metadata contract.
- `instructions/autopilot_command_contract.md` - objective runner command surface, lifecycle transitions, required fields, and dry-run-first safety contract.

## Ecosystem extensions (optional) 🧰

These are not managed by `opencode.json` plugins, but they pair well with this setup.

### 1) Neovim integration: `opencode.nvim`

- Repo: `nickjvandyke/opencode.nvim`
- Best for editor-native OpenCode workflows (selection-aware prompts, statusline, and provider controls)

Minimal `lazy.nvim` setup:

```lua
{
  "nickjvandyke/opencode.nvim",
  config = function()
    vim.o.autoread = true
    vim.keymap.set({ "n", "x" }, "<leader>oa", function()
      require("opencode").ask("@this: ", { submit = true })
    end, { desc = "Ask opencode" })
    vim.keymap.set({ "n", "x" }, "<leader>os", function()
      require("opencode").select()
    end, { desc = "Select opencode action" })
  end,
}
```

Quick verify inside Neovim:

```vim
:checkhealth opencode
```

Use OpenCode-native setup and diagnostics:

```text
/nvim status
/nvim help
/nvim install minimal --link-init
/nvim install power --link-init
/nvim doctor
/nvim doctor --json
/nvim uninstall --unlink-init
```


Profiles:
- `minimal`: two keymaps (`<leader>oa`, `<leader>os`) for fast ask/select loops.
- `power`: adds draft ask and health shortcuts for heavier editor-driven workflows.

Installed integration file path:
- `~/.config/nvim/lua/my_opencode/opencode.lua`

When `--link-init` is used, the command appends:
- `require("my_opencode.opencode")` to `~/.config/nvim/init.lua`.

### 2) Rich desktop/web UI: `OpenChamber`

- Repo: `btriapitsyn/openchamber`
- Best for visual session management, remote/browser access, and mobile continuation

Install and run:

```bash
npm install -g @openchamber/web
openchamber --port 3000
```

Useful commands:

```bash
openchamber status
openchamber serve --daemon --port 3111
openchamber stop --port 3111
```

### Evaluation result

- `opencode.nvim`: recommended when your main loop is Neovim and you want context-rich editor prompts.
- `OpenChamber`: recommended when you want a richer visual layer over OpenCode sessions and remote access.
- Keep both optional; core repo behavior remains terminal-first and fully functional without them.

## External productivity tooling (outside OpenCode) ⚙️

Recommended baseline stack:

- `ripgrep` (`rg`) for fast repo-wide text and symbol discovery.
- `direnv` for per-project environment auto-loading (`.envrc`).
- `watchexec` for auto-rerun loops while iterating on tests, lint, or docs.
- `tmux` for persistent multi-pane agent sessions when you need visible parallel work.
- `pre-commit` for local hooks aligned with CI checks.

Optional/manual add-ons:

- `browser-use` when you need a higher-level browser agent beyond the built-in Playwright-first path; install it manually and keep `BROWSER_USE_API_KEY` scoped to workflows that actually need it.
- Context7 only when you have a local CLI workflow you trust; keep the remote MCP path disabled by default when token cost matters.

`/devtools status` and `/devtools doctor` inspect managed ast-grep state and may
also inspect Playwright CLI state. They may still recommend the held installers.
Avoid them on live state that must be preserved or remain unaccessed, and
disregard those recommendations while the safety holds apply.
Other commands:

```text
/devtools help
/devtools hooks-install
/tmux status --json
/tmux doctor --json
/tmux config session-prefix ai-oc
```


First-time shell setup for direnv (`zsh`):

```bash
echo 'eval "$(direnv hook zsh)"' >> ~/.zshrc
```

Project setup for direnv:

```bash
cp .envrc.example .envrc
direnv allow
```

Notes:
- Do not run live ast-grep installation, retries, recovery, or version probes, including `/devtools install ast-grep` and `/devtools install all`, until process containment, bounded draining, and recovery ownership and cleanup are qualified. Preserve existing journals and staged files. The installer targets pinned Darwin arm64 `ast-grep 0.45.0`; see `docs/command-handbook.md` for the safety hold.
- `/devtools` observes all other host-managed tools and gives manual guidance without invoking a host package manager.
- Do not run live Playwright CLI installation or retries. Preserve its existing cache, npm config, and attestation files; see `docs/command-handbook.md`.
- `.pre-commit-config.yaml` is the canonical local hook configuration; `/devtools hooks-install` invokes the resolved local `pre-commit` executable with a finite deadline.
- Browser-use and Context7 remain manual/opt-in because they need SDK/API-key or CLI-specific setup outside the default host-tool path.
- Prefer tmux session names with an AI/OpenCode prefix such as `ai-oc-<task>` so cleanup and resume targeting stay obvious.
- Before leaving a tmux-heavy session behind, run `/tmux doctor --json` and close panes/sessions you no longer need so background state does not drift.

## Quick install (popular way) ⚡

Run this from anywhere:

```bash
curl -fsSL https://raw.githubusercontent.com/dmoliveira/my_opencode/main/install.sh | bash
```

CI/non-interactive mode:

```bash
curl -fsSL https://raw.githubusercontent.com/dmoliveira/my_opencode/main/install.sh | bash -s -- --non-interactive
```

Run guided setup/reconfigure wizard:

```bash
curl -fsSL https://raw.githubusercontent.com/dmoliveira/my_opencode/main/install.sh | bash -s -- --wizard
```

Run wizard on an existing install:

```bash
~/.config/opencode/my_opencode/install.sh --wizard --reconfigure
```

This will:

- clone or update this repo into `~/.config/opencode/my_opencode`
- link `~/.config/opencode/opencode.json` to this repo config
- enable `/mcp` command backend automatically
- run a post-install self-check (`/mcp status`, `/plugin status`, `/notify status`, `/digest show`, `/session list --json`, `/session doctor --json`, `/telemetry status`, `/post-session status`, `/notify policy status`, `/config status`, `/bg status`, `/refactor-lite profile --scope scripts/*.py --dry-run --json`, `/safe-edit status --json`, `/stack status`, `/browser status`, `/doctor run`, `/plugin doctor`)

The historical self-check includes background store access; do not run it on
live state that must be preserved while the safety hold applies.

## Manual install 🛠️

```bash
git clone https://github.com/dmoliveira/my_opencode.git ~/.config/opencode/my_opencode
ln -sfn ~/.config/opencode/my_opencode/opencode.json ~/.config/opencode/opencode.json
chmod +x ~/.config/opencode/my_opencode/install.sh ~/.config/opencode/my_opencode/scripts/mcp_command.py
chmod +x ~/.config/opencode/my_opencode/scripts/plugin_command.py
chmod +x ~/.config/opencode/my_opencode/scripts/notify_command.py ~/.config/opencode/my_opencode/scripts/session_digest.py ~/.config/opencode/my_opencode/scripts/session_command.py ~/.config/opencode/my_opencode/scripts/opencode_session.sh ~/.config/opencode/my_opencode/scripts/telemetry_command.py ~/.config/opencode/my_opencode/scripts/post_session_command.py ~/.config/opencode/my_opencode/scripts/policy_command.py ~/.config/opencode/my_opencode/scripts/doctor_command.py ~/.config/opencode/my_opencode/scripts/config_command.py ~/.config/opencode/my_opencode/scripts/stack_profile_command.py ~/.config/opencode/my_opencode/scripts/browser_command.py ~/.config/opencode/my_opencode/scripts/start_work_command.py ~/.config/opencode/my_opencode/scripts/install_wizard.py ~/.config/opencode/my_opencode/scripts/nvim_integration_command.py
chmod +x ~/.config/opencode/my_opencode/scripts/devtools_command.py
chmod +x ~/.config/opencode/my_opencode/scripts/background_task_manager.py
chmod +x ~/.config/opencode/my_opencode/scripts/todo_command.py ~/.config/opencode/my_opencode/scripts/resume_command.py ~/.config/opencode/my_opencode/scripts/safe_edit_command.py
```

## Install wizard flow 🧭

The wizard lets each user decide what they want now and reconfigure later.

- Select plugin profile (`lean`, `stable`, `experimental`, or custom plugin-by-plugin).
- Select MCP, policy, telemetry, and post-session defaults.
- Select browser automation provider (`playwright` recommended stable-first, `agent-browser` optional).
- Optionally install/uninstall ecosystem integrations (`opencode.nvim`, `OpenChamber`).
- When `opencode.nvim` is selected, wizard bootstraps a minimal integration profile at `~/.config/nvim/lua/my_opencode/opencode.lua`.
- Stable-first recommendation: keep `playwright` unless you specifically rely on `agent-browser` workflows.
- Re-run any time to change choices: `~/.config/opencode/my_opencode/install.sh --wizard --reconfigure`.
- Wizard state is stored in `~/.config/opencode/my_opencode-install-state.json`.

## Stack bundles inside OpenCode 🧩

Use these directly in OpenCode:

```text
/stack status
/stack help
/stack apply focus
/stack apply research
/stack apply quiet-ci
```


Profiles:
- `focus`: notify focus, telemetry off, post-session disabled, policy strict
- `research`: notify all, telemetry local, post-session enabled with `make selftest`, policy balanced
- `quiet-ci`: notify quiet + no complete event, telemetry off, post-session manual `make validate`, policy strict

## Config backup inside OpenCode 💾

Use these directly in OpenCode:

```text
/config status
/config layers
/config layers --json
/config backup
/config backup --name pre-upgrade
/config list
/config restore <backup-id>
```


`/config` snapshots all `opencode*.json` files under `~/.config/opencode/` into `~/.config/opencode/my_opencode-backups/`.

`/config layers` shows effective layered config precedence and selected write path.

## Layered config precedence 🧩

`/mcp`, `/plugin`, `/notify`, `/telemetry`, `/post-session`, and `/stack` now resolve configuration with stable layered precedence:

1. `OPENCODE_CONFIG_PATH` (runtime override, highest priority)
2. `.opencode/my_opencode.jsonc` (project override)
3. `.opencode/my_opencode.json`
4. `~/.config/opencode/my_opencode.jsonc` (user override)
5. `~/.config/opencode/my_opencode.json`
6. `~/.config/opencode/opencode.jsonc` (legacy user override)
7. `~/.config/opencode/opencode.json` (legacy user override)
8. bundled `opencode.json` from this repo (base)

Notes:
- Merge behavior is deep for objects and replace-on-write for arrays.
- JSONC files support comments and trailing commas.
- Writes target the highest-precedence existing config path (or `~/.config/opencode/opencode.json` when no override exists).
- Legacy per-command files remain supported for compatibility and env-var override use.

## Unified doctor inside OpenCode 🩺

The unified doctor includes a background check that accesses the job store and
its lock. Do not run it on live state that must be preserved.

```text
/doctor help
```


`/doctor` runs diagnostics across `mcp`, `plugin`, `notify`, `digest`, `telemetry`, `post-session`, `policy`, `bg`, and optional `refactor-lite` checks in one pass.

## Refactor workflow backend inside OpenCode 🧱

Use these directly in OpenCode:

```text
/refactor-lite <target>
/refactor-lite <target> --scope scripts/*.py --dry-run --json
/refactor-lite <target> --scope scripts/*.py --run-selftest --json
```


`/refactor-lite` backend behavior:
- runs deterministic preflight analysis (target search + file map)
- defaults to `--strategy safe` guardrails
- executes verification hooks on non-dry runs (`make validate`, optional `make selftest`)

Strategies:
- `safe` (default): blocks ambiguous broad targets unless scope is narrowed.
- `balanced`: broader analysis with the same verification expectations.
- `aggressive`: explicit opt-in for broad target analysis when ambiguity is acceptable.

Recommended flow:
1. Start with `--dry-run --json` and inspect `preflight.file_map`.
2. Narrow with `--scope` until safe mode is deterministic.
3. Run without `--dry-run` to enforce verification hooks.

## Hook framework baseline

Epic 4 starts with a minimal hook framework in `scripts/hook_framework.py`.

- Supported events: `PreToolUse`, `PostToolUse`, `Stop`
- Config section: `hooks.enabled`, `hooks.disabled`, `hooks.order`
- Deterministic ordering for each event:
  1. explicit `hooks.order`
  2. numeric `priority` (ascending)
  3. hook id (lexicographic)

This baseline intentionally ships without default active hooks. Epic 4.2 adds concrete hook implementations.

## Initial safety hooks

Use these directly in OpenCode:

```text
/hooks status
/hooks enable
/hooks disable
/hooks disable-hook truncate-safety
/hooks enable-hook truncate-safety
/hooks doctor
/hooks doctor --json
/hooks run continuation-reminder --json '{"checklist":["update docs","run tests"]}'
/hooks run truncate-safety --json '{"text":"...large output...","max_lines":120,"max_chars":8000}'
/hooks run error-hints --json '{"command":"git status","exit_code":128,"stderr":"fatal: not a git repository"}'
```

Autocomplete-friendly shortcut:

```text
/hooks-help
/hooks-enable
/hooks-disable
/hooks-status
/hooks-doctor
/hooks-doctor-json
```

Hook behavior:
- `continuation-reminder` triggers when checklist items remain unfinished.
- `truncate-safety` clips oversized output and returns warnings with limits used.
- `error-hints` maps common failures (missing command/path, permission, git context, timeout) to actionable hints.

Governance controls:
- global toggle in config: `hooks.enabled`
- per-hook opt-out list: `hooks.disabled`
- telemetry-safe audit log: `~/.config/opencode/hooks/actions.jsonl`
- audit log records only metadata (hook id, category, triggered, exit status), not raw command output

## Category routing schema baseline

Epic 5 starts with a schema contract in `scripts/model_routing_schema.py` and docs in
`instructions/model_routing_schema.md`.

Baseline categories:
- `quick`
- `balanced`
- `deep`
- `critical`
- `visual`
- `writing`

Each category includes `model`, `temperature`, `reasoning`, `verbosity`, and `description`.
Fallback behavior is deterministic:
- unknown category -> `default_category`
- unavailable model -> `default_category`

Fallback explanation contract (Epic 12 Task 12.1):
- `instructions/model_fallback_explanation_model.md`
- trace stages: `requested -> attempted -> selected`
- output levels: `compact` and `verbose`
- redaction policy for sensitive provider details

Resolution precedence (Task 5.2):
1. `system_defaults`
2. selected category defaults
3. explicit user overrides
4. model availability fallback (category -> system default)

Use:
```text
/model-routing status
/model-routing set-category deep
/model-routing resolve --category deep --override-model openai/gpt-5.4 --json
/model-routing trace --json
/model-routing recommend --agent reviewer --json
/model-routing recommend --agent reviewer --apply --json
```

`/model-routing resolve` now emits a structured fallback trace (`requested -> attempted -> selected`) and persists the latest trace for `/model-routing trace` debug introspection.

Routing command surface (Epic 12 Task 12.3):
```text
/model-routing status --json
/model-routing resolve --category deep --available-models openai/gpt-5.1-codex-mini --json
```

Troubleshooting unexpected model selection:
- run `/model-routing resolve --json` and inspect `trace` and `resolution_trace`
- confirm `attempted_count` is non-zero and review `resolution_trace.attempted`
- verify available model set passed to resolve commands matches runtime availability

Practical routing examples:
- Fast repo hygiene (`git status`, light checks): `quick`
- Default implementation and planning work: `balanced`
- Architecture/debug planning and complex refactors: `deep`
- Critical release/security sign-off: `critical`
- UI polish and design-heavy implementation notes: `visual`
- Changelogs, release notes, and long-form docs: `writing`

Integration points:
- `/stack apply <profile>` now sets a routing category (`focus/research -> deep`, `quiet-ci -> quick`).
- install wizard supports `--model-profile <quick|balanced|deep|critical|visual|writing>`.

## Browser profile switching

Use:
```text
/browser status
/browser ensure --json
/browser profile playwright
/browser profile agent-browser
/browser doctor --json
```

Provider trade-offs:
- `playwright`: stable-first default and broad compatibility.
- `agent-browser`: optional path when your workflow depends on agent-browser tooling.

Recommended defaults:
- start with `playwright`
- run `/browser ensure --json` before browser-first tasks so provider drift and missing deps become explicit remediation instead of a vague unavailable-tool reply
- switch to `agent-browser` only when you need those capabilities
- run `/browser doctor --json` after changes to inspect selected-provider config, capability drift, and dependency warnings; treat `/browser ensure --json` as the primary readiness/remediation check

Wizard support:
- `install_wizard.py` supports `--browser-profile <playwright|agent-browser>`
- interactive wizard includes the same provider choice during fresh setup and reconfigure

## Keyword-triggered execution modes

Epic 8 Task 8.2 adds a deterministic keyword detector engine:

- schema + precedence rules: `scripts/keyword_mode_schema.py`
- command wrapper: `scripts/keyword_mode_command.py`
- dictionary contract: `instructions/keyword_execution_modes.md`

Use via `/auto-slash keyword`:
```text
/auto-slash keyword status
/auto-slash keyword detect --prompt "safe-apply deep-analyze review this migration" --json
/auto-slash keyword apply --prompt "parallel-research deep-analyze inspect API usage" --json
/auto-slash keyword disable-keyword ulw
/auto-slash keyword enable-keyword ulw
/auto-slash keyword disable
/auto-slash keyword enable
/auto-slash keyword doctor --json
```

Detector behavior:
- case-insensitive keyword token matching (`ulw`, `deep-analyze`, `parallel-research`, `safe-apply`)
- deterministic precedence for conflicts (`safe-apply` > `deep-analyze` > `parallel-research` > `ulw`)
- prompt-level opt-out support (`no-keyword-mode` and `no-<keyword>` tokens)
- persisted runtime context via `keyword_modes` config section (`active_modes`, `effective_flags`)

Examples:
- basic: `/auto-slash keyword apply --prompt "safe-apply review this migration" --json`
- intermediate: `/auto-slash keyword disable-keyword ulw` then `/auto-slash keyword detect --prompt "ulw deep-analyze audit" --json`
- override path: `/auto-slash keyword detect --prompt "no-keyword-mode safe-apply deep-analyze" --json`

Anti-patterns:
- avoid mixing contradictory intent keywords casually (`ulw` + `deep-analyze`) unless you expect precedence conflict resolution.
- avoid relying on partial words (`deep` or `safe`) because matching is exact-token only.
- avoid forgetting local opt-outs in copied prompts; `no-keyword-mode` intentionally disables all activation for that request.

## Auto slash command detector

Epic 10 introduces an intent-mapping detector for common command families:

- schema + scoring engine: `scripts/auto_slash_schema.py`
- command wrapper: `scripts/auto_slash_command.py`
- contract guide: `instructions/auto_slash_detector.md`

**Safety hold:** `/auto-slash execute` can dispatch `/doctor` or a devtools
install request. The former accesses the background store; an install intent
without a recognized devtools target can resolve to `install all`, which includes
ast-grep. Do not execute prompts that route to held commands. Preview-first can be
disabled, so execution without `--force` is not always a preview.
`/auto-slash doctor --json` may suggest executing `/doctor`; disregard that
suggestion when background state must be preserved.

Use:
```text
/auto-slash status --json
/auto-slash preview --prompt "run doctor diagnostics" --json
/auto-slash disable-command devtools
/auto-slash audit --limit 10 --json
/auto-slash doctor --json
```

Detector behavior:
- maps natural-language prompts to `/doctor`, `/stack`, `/nvim`, or `/devtools`
- enforces confidence + ambiguity thresholds before selecting a command
- defaults to preview-first execution; `--force` is required only when that setting is enabled
- keeps per-command enable/disable controls in layered config
- appends execution events to the runtime audit log

Examples:
- basic: `/auto-slash preview --prompt "please run doctor diagnostics" --json`
- intermediate: `/auto-slash preview --prompt "switch to focus mode" --json`
- do not execute a preview that routes to a command under a safety hold

Limitations:
- intentionally limited command set to reduce misfire risk
- does not auto-dispatch when prompts already include explicit slash commands
- low-confidence or ambiguous prompts return explicit no-op reasons

## Conditional rules injector

Epic 9 introduces a rules engine for conditional instruction injection:

- schema contract: `instructions/conditional_rules_schema.md`
- team pack examples: `instructions/rules_team_pack_examples.md`
- engine implementation: `scripts/rules_engine.py`
- command wrapper: `scripts/rules_command.py`

Use:
```text
/rules status
/rules explain scripts/selftest.py --json
/rules disable-id style-python
/rules enable-id style-python
/rules doctor --json
```

Gateway runtime rule injection currently scans project-local markdown from:
- `.github/instructions/**/*.md`
- `.github/copilot-instructions.md`
- `.claude/rules/**/*.md`
- `.cursor/rules/**/*.md`
- `.sisyphus/rules/**/*.md`

For runtime behavior, keep active project rules in one of the directories above. The `/rules` command can still be used to inspect rule-engine behavior, but gateway hook injection should be documented against the actual runtime loader surface.

Recommended workflow:
- create project rules under `.github/instructions/` or a supported `*/rules/` directory
- run `/rules status` after edits to validate discovery
- use `/rules explain <path> --json` to verify effective rule stack before relying on behavior

## Plan execution artifact contract

Epic 14 Task 14.1 defines the baseline plan format and execution-state rules for the upcoming `/start-work <plan>` command:

- contract spec: `instructions/plan_artifact_contract.md`
- validation/workflow guide: `instructions/plan_execution_workflows.md`
- backend command: `scripts/start_work_command.py`
- format scope: markdown checklist + YAML metadata frontmatter
- validation scope: deterministic preflight failures with line-level remediation hints
- state model scope: `pending/in_progress/done/skipped` with strict transition semantics

Use:
```text
/start-work path/to/plan.md --json
/start-work status --json
/start-work deviations --json
/start-work-doctor-json
```

Integration notes:
- `/start-work-bg` and `/bg run` are on hold for live use; see the background safety warning below
- `/digest run` now includes a `plan_execution` recap block (status, plan id, step counts, deviation count)
- `/doctor run` includes `start-work` health diagnostics for execution-state visibility

## Todo compliance model

Epic 15 Task 15.1 defines the baseline compliance contract for enforced todo execution:

- compliance spec: `instructions/todo_compliance_model.md`
- required states: `pending`, `in_progress`, `done`, `skipped`
- enforcement: one active item at a time with deterministic transition validation
- bypass path: explicit metadata + audit event requirements for controlled exceptions

Epic 15 Task 15.2 implements the enforcement backend:

- engine module: `scripts/todo_enforcement.py`
- `/start-work` now validates todo transitions before state mutation and blocks completion when required items remain unchecked
- compliance violations now emit deterministic remediation prompts and persisted audit events

Use:
```text
/todo status --json
/todo enforce --json
```

Compliant workflow pattern:
- run `/start-work path/to/plan.md --json`
- inspect `/todo status --json` for current state counts
- gate handoff/closure with `/todo enforce --json`

## Resume policy model

Epic 17 Task 17.1 defines the baseline policy contract for safe auto-resume behavior:

- policy spec: `instructions/resume_policy_model.md`
- interruption classes: `tool_failure`, `timeout`, `context_reset`, `process_crash`
- eligibility gate: checkpoint availability + idempotency + artifact readiness + attempt budget
- safety controls: class-specific cool-down windows and escalation after max attempts

Epic 17 Task 17.2 implements the recovery backend:

- engine module: `scripts/recovery_engine.py`
- backend path: `/start-work recover --interruption-class <tool_failure|timeout|context_reset|process_crash> --json`
- approval gate: non-idempotent pending steps require explicit `--approve-step <ordinal>`
- audit trail: persisted `resume_decision` and `resume_transition` events under runtime `resume.trail`

Epic 17 Task 17.3 adds operator-facing resume controls:

- command module: `scripts/resume_command.py`
- status surface: `/resume status --json` with explicit `reason_code` + human-readable `reason`
- execution control: `/resume now --interruption-class <class> --json`
- safety toggle: `/resume disable --json` to block resume attempts until re-enabled in runtime state
- actionable guidance: `resume_hints.next_actions` describes the next safe recovery command for the current reason code

Use:
```text
/resume status --json
/resume now --interruption-class tool_failure --json
/resume now --interruption-class tool_failure --approve-step 2 --json
/resume disable --json
```

Recovery playbooks:
- `resume_blocked_cooldown`: wait for cooldown and rerun `/resume status --json` until eligible.
- `resume_non_idempotent_step`: explicitly approve only the needed step with `--approve-step <ordinal>`.
- `resume_attempt_limit_reached`: escalate to manual review and restart from `/start-work <plan.md>` after inspection.
- `resume_disabled`: keep disabled during high-risk runs; re-enable by updating runtime `plan_execution.resume.enabled` to `true`.

Digest integration:
- `plan_execution.resume_hints` includes the latest resume eligibility state, reason code, and suggested next actions.
- use `/digest show` after interrupted runs to get lightweight recovery cues without loading full runtime state.

Verification notes:
- selftest now covers all interruption classes (`tool_failure`, `timeout`, `context_reset`, `process_crash`) plus cooldown and disable safeguards.
- install smoke includes interrupted-flow replay with expected non-idempotent block and explicit approval retry.

## Context resilience policy

Epic 11 Task 11.1 defines the baseline policy schema for context-window resilience:

- schema contract: `instructions/context_resilience_policy_schema.md`
- tuning guide: `instructions/context_resilience_tuning.md`
- pruning engine: `scripts/context_resilience.py`
- command diagnostics: `scripts/context_resilience_command.py`

Initial schema covers:
- truncation modes (`default`, `aggressive`)
- protected tools/messages to preserve critical evidence
- pruning/recovery notification levels (`quiet`, `normal`, `verbose`)

Engine behavior currently includes:
- duplicate message pruning for repeated non-protected context entries
- superseded write pruning (older writes to same target path)
- stale error purging once newer successful command outcomes exist beyond threshold
- preservation of protected artifacts and latest command outcomes as critical evidence
- recovery planning with automatic resume hints, safe fallback steps, and pruning diagnostics

The historical `/doctor run --json` example includes a background check and
must not be run on live state that must be preserved. `/health status --json`
may refresh by reading the background job index; do not use it with untrusted
job records.

## Background jobs inside OpenCode 🧵

**Safety hold:** Do not run live `/bg enqueue`, `start`, `run`, `cancel`,
`reconcile`, or `cleanup`, including indirect enqueue through `/start-work-bg`,
`/start-work --background`, or a swarm handoff with `--bg-command`.
Stored artifact paths can truncate or replace unrelated files, and process
signals are not atomically tied to identity. Do not use `/bg read` or
`/bg status <id>` on untrusted records: stored paths can expose other files.
Other `/bg` diagnostics and listing commands access the store and its lock;
avoid them on live state that must be preserved. Observed unsafe locks are
refused, but pathname-based store access remains unsafe. `/doctor`,
`/doctor status`, and `/doctor run` include a background check.
`/agent-pool health` invokes background status. Health refreshes and some swarm
lane operations can also read job records. See `docs/command-handbook.md`.

`/bg` uses `~/.config/opencode/my_opencode/bg/` by default with:
- `jobs.json` as authoritative state
- `runs/<job-id>.log` for combined stdout/stderr
- `runs/<job-id>.meta.json` for execution metadata

Notification behavior:
- Background terminal states emit optional alerts through the existing notify stack (`notify` config event/channel rules).
- Set `MY_OPENCODE_BG_NOTIFICATIONS_ENABLED=0` to suppress background notifications without changing global notify settings.
