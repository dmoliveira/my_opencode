.DEFAULT_GOAL := help

data-lifecycle-help: python-check ## Show offline local-data workflow and summary CLI help (no source writes)
	$(PYTHON) scripts/data_lifecycle_command.py --help

PYTHON ?= python3
PYTHON_MIN_VERSION := 3.11
OPENCODE_BIN ?= opencode

help: ## Show available targets
	@awk 'BEGIN {FS = ":.*##"} /^[a-zA-Z0-9_-]+:.*##/ {printf "%-14s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

codememory-tui-config: ## Preview optional dashboard setup (TUI_CONFIG_ARGS may include --apply)
	$(PYTHON) scripts/codememory_tui_config.py $(TUI_CONFIG_ARGS)

codememory-tui-live-smoke: ## Qualify the Codememory dashboard on OpenCode 2.4.3 or 2.5.1 in isolated stores
	$(PYTHON) plugin/codememory-dashboard-v2/test/live_smoke.py --opencode-bin "$(OPENCODE_BIN)"

PYTHON_TARGETS := data-lifecycle-help codememory-tui-config codememory-tui-live-smoke check-changed lean-v2-config lean-install lean-package lean-refresh asset-doctor integration-check context code-context benchmark validate validate-static release-index-update docs-automation-summary-update docs-automation-check pages-readiness-check release-note-validation-check release-note-quality-check plan-hygiene-check wave-linkage-check wave-handoff-summary wave-completion-update quality-fast quality-strict quality-off quality-status gateway-v2-dependency-probe gateway-v2-dependency-profile-probe gateway-v2-auxiliary-redaction-probe gateway-v2-native-settlement-probe gateway-v2-claim-lifecycle-probe gateway-v2-execution-status-live-smoke gateway-v2-slice-smoke reservation-status task-lease-status rolling-decomposition-live selftest doctor doctor-json sqlite-doctor sqlite-doctor-json devtools-status hooks-install install-test release-check release
.PHONY: help python-check $(PYTHON_TARGETS)
$(PYTHON_TARGETS): python-check

python-check: ## Verify Python $(PYTHON_MIN_VERSION)+ runtime
	@$(PYTHON) -c 'import sys; required=(3, 11); current=sys.version_info[:2]; version=sys.version.split()[0]; print(f"python: {sys.executable} {version}"); sys.stderr.write(f"Error: Python {required[0]}.{required[1]}+ is required; selected {sys.executable} {version}. Fix PATH or run make PYTHON=/path/to/python3.11+ <target>.\n" if current < required else ""); raise SystemExit(2 if current < required else 0)' $(if $(filter python-check,$(MAKECMDGOALS)),,>/dev/null)

check-changed: ## Run checks for the local diff, including untracked files (CHECK_BASE=ref)
	@$(PYTHON) scripts/check_changed.py

lean-v2-config: ## Print the global V2 profile with the packaged music skill path
	@$(PYTHON) -B scripts/lean_refresh.py --print-config

lean-package: ## Build the V2 profile and music skills in a private temporary home
	@$(PYTHON) -B scripts/lean_refresh.py --package

lean-install: ## Install the V2 profile, review helper and music skills for all projects
	@$(PYTHON) -B scripts/lean_refresh.py --install

asset-doctor: ## Check local music tools and SoundFonts without rendering
	@$(PYTHON) -I -B scripts/asset_doctor.py --json

lean-refresh: ## Preview workflow updates from the installed commit (BASE=sha)
	@$(PYTHON) -B scripts/lean_refresh.py --base "$${BASE:?set BASE to the original workflow commit}"

integration-check: ## Check optional Codememory and shared links without opening stores
	@$(PYTHON) -B scripts/check_integrations.py

context: ## Inspect V2 usage and drift (BRIEF=1/CACHE=1: window; TOTALS=1: whole session)
	@$(PYTHON) -B scripts/lean_context.py $(if $(filter 1,$(BRIEF)),--brief) $(if $(filter 1,$(CACHE)),--cache) $(if $(filter 1,$(TOTALS)),--totals)

code-context: ## Inspect code, e.g. make code-context MODE=symbol QUERY=changed_files
	@$(PYTHON) -B scripts/code_context.py "$${MODE:-outline}" "$${QUERY:-scripts/check_changed.py}"

benchmark: ## Compare startup and one-read workflows on disposable SQLite (OC_BASELINE=path)
	@$(PYTHON) -B tests/benchmark_codememory.py

validate: validate-static ## Run static checks, then the full Python test suite
	$(PYTHON) scripts/isolated_unittest.py discover -s tests -p 'test_*.py'

validate-static: ## Check syntax, reachability, configuration and docs without running the test suite
	$(PYTHON) -m py_compile scripts/*.py tests/benchmark*.py
	$(PYTHON) -m json.tool opencode.json >/dev/null
	$(PYTHON) scripts/command_doc_check.py
	$(PYTHON) scripts/readme_layout_check.py
	$(PYTHON) scripts/active_doc_script_ref_check.py
	$(PYTHON) scripts/script_reachability_check.py
	$(PYTHON) scripts/layered_config_hygiene_check.py
	$(PYTHON) scripts/check_config_writer_inventory.py
	$(PYTHON) scripts/docs_automation_sync_check.py
	$(PYTHON) scripts/release_note_validation_check.py
	$(PYTHON) scripts/plan_hygiene_check.py --json
	$(PYTHON) scripts/wave_linkage_check.py --json

release-index-update: ## Regenerate v0.4 release index doc
	$(PYTHON) scripts/update_release_index.py

docs-automation-summary-update: ## Regenerate docs automation summary artifact
	$(PYTHON) scripts/update_docs_automation_summary.py

docs-automation-check: ## Check docs automation workflow/pages/summary synchronization
	$(PYTHON) scripts/docs_automation_sync_check.py

pages-readiness-check: ## Check remote GitHub Pages readiness for docs automation
	$(PYTHON) scripts/pages_readiness_check.py --json

release-note-validation-check: ## Check release-note docs include validation evidence headings
	$(PYTHON) scripts/release_note_validation_check.py

release-note-quality-check: ## Score release-note quality signals for operator triage
	$(PYTHON) scripts/release_note_quality_check.py --json

plan-hygiene-check: ## Check stale done worklog rows for closure evidence links
	$(PYTHON) scripts/plan_hygiene_check.py --json

wave-linkage-check: ## Check completed wave plans map to completion docs
	$(PYTHON) scripts/wave_linkage_check.py --json

wave-handoff-summary: ## Summarize current wave transition handoff state
	$(PYTHON) scripts/wave_handoff_summary.py --json

wave-completion-update: ## Generate wave completion doc (WAVE=vX.Y, PRS="123 124")
	@if [ -z "$(WAVE)" ]; then echo "WAVE is required (for example WAVE=v2.2)"; exit 2; fi
	@ARGS=""; for pr in $(PRS); do ARGS="$$ARGS --pr $$pr"; done; $(PYTHON) scripts/update_wave_completion_doc.py --wave "$(WAVE)" $$ARGS --json

quality-fast: ## Set quality profile to fast
	$(PYTHON) scripts/quality_command.py profile fast --json

quality-strict: ## Set quality profile to strict
	$(PYTHON) scripts/quality_command.py profile strict --json

quality-off: ## Set quality profile to off
	$(PYTHON) scripts/quality_command.py profile off --json

quality-status: ## Show active quality profile
	$(PYTHON) scripts/quality_command.py status --json

gateway-v2-dependency-probe: python-check ## Measure native V2 shell boundaries without dependency authority
	$(PYTHON) scripts/gateway_v2_dependency_contract_probe.py --opencode-bin "$(OPENCODE_BIN)"

gateway-v2-dependency-profile-probe: ## Qualify isolated V2 profile boundaries without dependency authority
	$(PYTHON) scripts/gateway_v2_dependency_profile_probe.py --opencode-bin "$(OPENCODE_BIN)"

gateway-v2-auxiliary-redaction-probe: python-check ## Measure four V2 request kinds without gateway authority
	npm --prefix plugin/gateway-core run build
	$(PYTHON) scripts/gateway_v2_auxiliary_redaction_probe.py --opencode-bin "$(OPENCODE_BIN)"

gateway-v2-native-settlement-probe: python-check ## Measure V2 interruption and wait ordering without authority
	$(PYTHON) scripts/gateway_v2_native_settlement_probe.py --opencode-bin "$(OPENCODE_BIN)"

gateway-v2-claim-lifecycle-probe: python-check ## Measure V2 session claims in synthetic runtime
	$(PYTHON) scripts/gateway_v2_claim_lifecycle_probe.py --opencode-bin "$(OPENCODE_BIN)"

gateway-v2-execution-status-live-smoke: python-check ## Test the experimental V2 status writer and sidebar
	npm --prefix plugin/gateway-core run build
	$(PYTHON) plugin/gateway-core/test/v2/execution_status_live_smoke.py --opencode-bin "$(OPENCODE_BIN)" --with-tui

gateway-v2-slice-smoke: ## Test experimental V2 security adapters against localhost (not full gateway parity)
	npm --prefix plugin/gateway-core run build
	$(PYTHON) scripts/gateway_v2_context_live_smoke.py
	$(PYTHON) scripts/gateway_v2_shell_live_smoke.py
	$(PYTHON) scripts/gateway_v2_worktree_live_smoke.py
	$(PYTHON) scripts/gateway_v2_tool_error_live_smoke.py
	$(PYTHON) scripts/gateway_v2_permission_rejection_live_smoke.py

reservation-status: ## Show file reservation state used by parallel writer guards
	$(PYTHON) scripts/reservation_command.py status --json

task-lease-status: ## Show cooperative Codememory task lease state
	$(PYTHON) scripts/task_lease_command.py status --json

rolling-decomposition-live: python-check ## Qualify isolated native rolling intake at 50, 250 and 1000 tasks
	$(PYTHON) scripts/rolling_decomposition_qualification.py

selftest: ## Run deterministic command self-tests
	$(PYTHON) scripts/selftest.py

doctor: ## Run workspace diagnostics (human-readable)
	$(PYTHON) scripts/doctor_command.py run

doctor-json: ## Run workspace diagnostics (JSON)
	$(PYTHON) scripts/doctor_command.py run --json

sqlite-doctor: ## Inspect all local SQLite stores (human-readable)
	$(PYTHON) scripts/sqlite_doctor_command.py run

sqlite-doctor-json: ## Inspect all local SQLite stores (JSON)
	$(PYTHON) scripts/sqlite_doctor_command.py run --json

devtools-status: ## Show external productivity tooling status
	$(PYTHON) scripts/devtools_command.py status

hooks-install: ## Install pre-commit git hooks
	$(PYTHON) scripts/devtools_command.py hooks-install

install-test: ## Load the V2 profile and helpers in an isolated OpenCode home
	$(PYTHON) scripts/lean_install_smoke.py --opencode-bin "$(OPENCODE_BIN)"

RELEASE_BREAKING_FLAG = $(if $(filter 1,$(BREAKING_CHANGE)),--breaking-change)

release-check: validate selftest install-test ## Verify release prerequisites (BREAKING_CHANGE=1 for a major release)
	@test -n "$(VERSION)" || (echo "VERSION is required, eg: make release-check VERSION=0.1.1" && exit 2)
	@git diff --quiet && git diff --cached --quiet || (echo "working tree must be clean before release" && exit 1)
	@git ls-files --error-unmatch CHANGELOG.md >/dev/null 2>&1 || (echo "CHANGELOG.md is missing" && exit 1)
	@git diff-tree --no-commit-id --name-only -r HEAD | grep -qx "CHANGELOG.md" || (echo "latest commit must update CHANGELOG.md before release" && exit 1)
	@$(PYTHON) scripts/release_train_command.py prepare --version "$(VERSION)" $(RELEASE_BREAKING_FLAG) --json >/dev/null || (echo "release-train preflight failed" && exit 1)
	@echo "release-check: PASS"

release: release-check ## Create and publish release (VERSION=0.1.1)
	@test -n "$(VERSION)" || (echo "VERSION is required, eg: make release VERSION=0.1.1" && exit 2)
	$(PYTHON) scripts/release_train_command.py publish --version "$(VERSION)" $(RELEASE_BREAKING_FLAG) --profile runtime --confirm
