#!/usr/bin/env bash
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/dmoliveira/my_opencode.git}"
REPO_REF="${REPO_REF:-}"
INSTALL_DIR="${INSTALL_DIR:-$HOME/.config/opencode/my_opencode}"
CONFIG_DIR="$HOME/.config/opencode"
CONFIG_PATH="$CONFIG_DIR/opencode.json"
NON_INTERACTIVE=false
SKIP_SELF_CHECK=false
SELF_CHECK_PROFILE="core"
RUN_WIZARD=false
WIZARD_RECONFIGURE=false
QUIET=false
VERBOSE=false

while [ "$#" -gt 0 ]; do
	case "$1" in
	--non-interactive)
		NON_INTERACTIVE=true
		;;
	--skip-self-check)
		SKIP_SELF_CHECK=true
		;;
	--full-self-check)
		SELF_CHECK_PROFILE="full"
		;;
	--self-check-profile)
		shift
		if [ "$#" -eq 0 ]; then
			printf "Error: --self-check-profile requires value core|full\n" >&2
			exit 2
		fi
		case "$1" in
		core|full)
			SELF_CHECK_PROFILE="$1"
			;;
		*)
			printf "Error: invalid --self-check-profile value: %s\n" "$1" >&2
			exit 2
			;;
		esac
		;;
	--wizard)
		RUN_WIZARD=true
		;;
	--reconfigure)
		WIZARD_RECONFIGURE=true
		;;
	--quiet)
		QUIET=true
		;;
	--verbose)
		VERBOSE=true
		;;
	-h | --help)
		printf "Usage: %s [--non-interactive] [--skip-self-check] [--full-self-check] [--self-check-profile <core|full>] [--wizard] [--reconfigure] [--quiet] [--verbose]\n" "$0"
		exit 0
		;;
	*)
		printf "Error: unknown argument: %s\n" "$1" >&2
		exit 2
		;;
	esac
	shift
done


log_info() {
	if [ "$QUIET" = false ]; then
		printf "%s\n" "$1"
	fi
}

log_verbose() {
	if [ "$VERBOSE" = true ] && [ "$QUIET" = false ]; then
		printf "%s\n" "$1"
	fi
}

if ! command -v git >/dev/null 2>&1; then
	printf "Error: git is required but not installed.\n" >&2
	exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
	printf "Error: Python 3.11+ is required but python3 is not installed.\n" >&2
	exit 1
fi

PYTHON_BIN="$(command -v python3)"
if ! "$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 2)'; then
	PYTHON_VERSION="$("$PYTHON_BIN" --version 2>&1 || printf unknown)"
	printf "Error: Python 3.11+ is required; selected %s (%s). Fix PATH so python3 resolves to a supported runtime.\n" "$PYTHON_BIN" "$PYTHON_VERSION" >&2
	exit 2
fi

# The configured gateway is a V1 plugin. Do not replace an existing config or
# install an apparently protected runtime when V2 cannot load that plugin.
if command -v opencode >/dev/null 2>&1; then
	# This installer can be streamed before the repository exists, so the
	# isolated version probe must remain self-contained.
	if ! OPENCODE_VERSION="$("$PYTHON_BIN" - 2>/dev/null <<'PY'
import os
import selectors
import shutil
import signal
import subprocess
import tempfile
import time

binary = shutil.which("opencode")
if not binary:
    raise RuntimeError("OpenCode executable unavailable")
with tempfile.TemporaryDirectory(prefix="my-opencode-version-") as home:
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL") if key in os.environ}
    env.update(
        CI="true",
        GIT_TERMINAL_PROMPT="0",
        GCM_INTERACTIVE="never",
        HOME=home,
        XDG_CONFIG_HOME=os.path.join(home, "config"),
        XDG_DATA_HOME=os.path.join(home, "data"),
        XDG_STATE_HOME=os.path.join(home, "state"),
        XDG_CACHE_HOME=os.path.join(home, "cache"),
        XDG_RUNTIME_DIR=home,
        TMPDIR=home,
        TMP=home,
        TEMP=home,
    )
    process = subprocess.Popen(
        [os.path.abspath(binary), "--version"], stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True,
        cwd=home, env=env,
    )
    assert process.stdout is not None
    output = bytearray()
    deadline = time.monotonic() + 5
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while True:
                if not selector.select(max(0, deadline - time.monotonic())):
                    raise subprocess.TimeoutExpired(process.args, 5)
                chunk = os.read(process.stdout.fileno(), 513 - len(output))
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > 512:
                    raise ValueError("OpenCode version output is too large")
        process.wait(timeout=max(0, deadline - time.monotonic()))
        if process.returncode != 0:
            raise ValueError("OpenCode version probe failed")
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
        raise
    finally:
        process.stdout.close()
print(output.decode("utf-8").strip())
PY
	)"; then
		printf "Error: unable to determine OpenCode compatibility; no installation changes were made.\n" >&2
		exit 1
	fi
	if [[ "$OPENCODE_VERSION" =~ ^(opencode[[:space:]]+)?v?([0-9]+)\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$ ]]; then
		OPENCODE_MAJOR="${BASH_REMATCH[2]}"
		if [ "${#OPENCODE_MAJOR}" -gt 3 ] || [ "$OPENCODE_MAJOR" -ge 2 ]; then
			printf "Error: the gateway plugin is not yet compatible with OpenCode V2; no installation changes were made. See docs/plan/doing/opencode-v2-migration.md.\n" >&2
			exit 1
		elif [ "$OPENCODE_MAJOR" != "1" ]; then
			printf "Error: only OpenCode V1 is supported by this installer; no installation changes were made.\n" >&2
			exit 1
		fi
	else
		printf "Error: unrecognized OpenCode version; no installation changes were made.\n" >&2
		exit 1
	fi
else
	printf "Error: OpenCode is not installed or not on PATH; no installation changes were made.\n" >&2
	exit 1
fi

mkdir -p "$CONFIG_DIR"

if [ -d "$INSTALL_DIR/.git" ]; then
	log_info "Updating existing config repo at $INSTALL_DIR"
	git -C "$INSTALL_DIR" fetch --all --prune
	git -C "$INSTALL_DIR" pull --ff-only
else
	if [ -e "$INSTALL_DIR" ] && [ ! -d "$INSTALL_DIR/.git" ]; then
		printf "Error: %s exists and is not a git repository.\n" "$INSTALL_DIR" >&2
		exit 1
	fi
	log_info "Cloning config repo into $INSTALL_DIR"
	git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

if [ -n "$REPO_REF" ]; then
	log_info "Checking out repo ref $REPO_REF"
	git -C "$INSTALL_DIR" fetch --all --prune >/dev/null 2>&1 || true
	git -C "$INSTALL_DIR" checkout "$REPO_REF"
fi

chmod +x "$INSTALL_DIR/scripts/mcp_command.py" "$INSTALL_DIR/scripts/plugin_command.py" "$INSTALL_DIR/scripts/notify_command.py" "$INSTALL_DIR/scripts/session_digest.py" "$INSTALL_DIR/scripts/opencode_session.sh" "$INSTALL_DIR/scripts/telemetry_command.py" "$INSTALL_DIR/scripts/post_session_command.py" "$INSTALL_DIR/scripts/policy_command.py" "$INSTALL_DIR/scripts/doctor_command.py" "$INSTALL_DIR/scripts/config_command.py" "$INSTALL_DIR/scripts/stack_profile_command.py" "$INSTALL_DIR/scripts/install_wizard.py" "$INSTALL_DIR/scripts/nvim_integration_command.py" "$INSTALL_DIR/scripts/devtools_command.py" "$INSTALL_DIR/scripts/background_task_manager.py" "$INSTALL_DIR/scripts/refactor_lite_command.py"
if [ -f "$INSTALL_DIR/scripts/session_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/session_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/browser_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/browser_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/todo_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/todo_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/resume_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/resume_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/safe_edit_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/safe_edit_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/budget_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/budget_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/autopilot_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/autopilot_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/pr_review_analyzer.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/pr_review_analyzer.py"
fi
if [ -f "$INSTALL_DIR/scripts/pr_review_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/pr_review_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/release_train_engine.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/release_train_engine.py"
fi
if [ -f "$INSTALL_DIR/scripts/release_train_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/release_train_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/hotfix_runtime.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/hotfix_runtime.py"
fi
if [ -f "$INSTALL_DIR/scripts/hotfix_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/hotfix_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/health_score_collector.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/health_score_collector.py"
fi
if [ -f "$INSTALL_DIR/scripts/health_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/health_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/learn_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/learn_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/agent_doctor.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/agent_doctor.py"
fi
if [ -f "$INSTALL_DIR/scripts/quality_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/quality_command.py"
fi
if [ -f "$INSTALL_DIR/scripts/gateway_command.py" ]; then
	chmod +x "$INSTALL_DIR/scripts/gateway_command.py"
fi
ln -sfn "$INSTALL_DIR/opencode.json" "$CONFIG_PATH"

if [ -d "$INSTALL_DIR/agent" ]; then
	mkdir -p "$CONFIG_DIR/agent"
	cp -f "$INSTALL_DIR"/agent/*.md "$CONFIG_DIR/agent/" 2>/dev/null || true
fi

if [ -d "$INSTALL_DIR/plugin/gateway-core" ]; then
	if command -v npm >/dev/null 2>&1; then
		(
			cd "$INSTALL_DIR/plugin/gateway-core" && npm ci --yes --no-audit --no-fund --silent && npm run build --silent
		) || {
			printf "error: gateway-core plugin build failed; installation aborted\n" >&2
			exit 1
		}
	else
		printf "error: npm not found; gateway-core plugin build is required\n" >&2
		exit 1
	fi
	if [ -f "$INSTALL_DIR/scripts/gateway_command.py" ]; then
		"$PYTHON_BIN" "$INSTALL_DIR/scripts/gateway_command.py" enable --json >/dev/null || {
			printf "error: failed to enable direct gateway plugin mode\n" >&2
			exit 1
		}
		log_info "gateway mode: direct plugin entry enabled"
	fi
fi

if [ -d "$INSTALL_DIR/plugin/gateway-sidebar" ]; then
	if command -v npm >/dev/null 2>&1; then
		(
			cd "$INSTALL_DIR/plugin/gateway-sidebar" && npm ci --yes --no-audit --no-fund --silent && npm run build --silent
		) || {
			printf "error: gateway-sidebar plugin build failed; installation aborted\n" >&2
			exit 1
		}
	else
		printf "error: npm not found; gateway-sidebar plugin build is required\n" >&2
		exit 1
	fi
	if [ ! -f "$INSTALL_DIR/tui.json" ] || [ ! -f "$INSTALL_DIR/scripts/tui_config.py" ]; then
		printf "error: gateway-sidebar TUI configuration helper is missing; installation aborted\n" >&2
		exit 1
	fi
	"$PYTHON_BIN" "$INSTALL_DIR/scripts/tui_config.py" ensure-execution-sidebar \
		--config "$CONFIG_DIR/tui.json" \
		--plugin-path "$INSTALL_DIR/plugin/gateway-sidebar" || {
		printf "error: gateway-sidebar TUI configuration failed; installation aborted\n" >&2
		exit 1
	}
fi
if [ "$RUN_WIZARD" = true ]; then
	log_info ""
	log_info "Running install wizard..."
	WIZARD_ARGS=()
	if [ "$WIZARD_RECONFIGURE" = true ]; then
		WIZARD_ARGS+=("--reconfigure")
	fi
	if [ "$NON_INTERACTIVE" = true ]; then
		WIZARD_ARGS+=("--non-interactive")
	fi
	python3 "$INSTALL_DIR/scripts/install_wizard.py" "${WIZARD_ARGS[@]}"
fi

if [ "$SKIP_SELF_CHECK" = false ]; then
	log_info ""
	log_info "Running self-check ($SELF_CHECK_PROFILE profile)..."
	if [ "$SELF_CHECK_PROFILE" = "full" ]; then
		python3 "$INSTALL_DIR/scripts/doctor_command.py" run --json --profile full --gateway-contract-smoke
	else
		python3 "$INSTALL_DIR/scripts/doctor_command.py" run --json --profile core >/dev/null
		python3 "$INSTALL_DIR/scripts/gateway_command.py" status --json >/dev/null
	fi

	if [ "$SELF_CHECK_PROFILE" = "full" ]; then
		python3 "$INSTALL_DIR/scripts/session_digest.py" show || true
		if [ -f "$INSTALL_DIR/scripts/session_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/session_command.py" list --json
			python3 "$INSTALL_DIR/scripts/session_command.py" search selfcheck --json
		fi
		python3 "$INSTALL_DIR/scripts/config_command.py" layers
		if [ -f "$INSTALL_DIR/scripts/refactor_lite_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/refactor_lite_command.py" profile --scope "scripts/*.py" --dry-run --json
		fi
		python3 "$INSTALL_DIR/scripts/stack_profile_command.py" status
		SELF_CHECK_PLAN="$HOME/.config/opencode/my_opencode/.install-selfcheck-plan.md"
		mkdir -p "$(dirname "$SELF_CHECK_PLAN")"
		cat > "$SELF_CHECK_PLAN" <<'EOF'
---
id: install-selfcheck-plan
title: Install Selfcheck Plan
owner: installer
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

- [ ] 1. Confirm command wiring
- [ ] 2. Confirm checkpoint persistence
EOF
		if [ -f "$INSTALL_DIR/scripts/todo_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/todo_command.py" status --json
			python3 "$INSTALL_DIR/scripts/todo_command.py" enforce --json
		fi
			if [ -f "$INSTALL_DIR/scripts/resume_command.py" ]; then
				python3 "$INSTALL_DIR/scripts/resume_command.py" status --json || true
				RUNTIME_PATH="$HOME/.config/opencode/my_opencode/runtime/plan_execution.json"
				python3 - "$RUNTIME_PATH" <<'PY'
import json
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
steps = data.get("steps", [])
data["status"] = "failed"
data["resume"] = {"enabled": True, "attempt_count": 0, "max_attempts": 3, "trail": []}
if isinstance(steps, list) and len(steps) >= 2:
	steps[0]["state"] = "done"
	steps[1]["state"] = "pending"
	steps[1]["idempotent"] = False
p.parent.mkdir(parents=True, exist_ok=True)
p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY
			RESUME_STATUS=0
			RESUME_OUTPUT="$(python3 "$INSTALL_DIR/scripts/resume_command.py" now --interruption-class tool_failure --approve-step 2 --json 2>&1)" || RESUME_STATUS=$?
			printf '%s\n' "$RESUME_OUTPUT"
			if [ "$RESUME_STATUS" -ne 0 ]; then
				if ! printf '%s' "$RESUME_OUTPUT" | python3 -c 'import json,sys; report=json.load(sys.stdin); raise SystemExit(0 if report.get("reason_code") == "resume_missing_checkpoint" else 1)'; then
					printf "Self-check failed: unexpected resume result\n" >&2
					exit 1
				fi
			fi
		fi
		if [ -f "$INSTALL_DIR/scripts/safe_edit_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/safe_edit_command.py" status --json
			python3 "$INSTALL_DIR/scripts/safe_edit_command.py" plan --operation rename --scope "scripts/*.py" --allow-text-fallback --json
			python3 "$INSTALL_DIR/scripts/safe_edit_command.py" doctor --json || true
		fi
		if [ -f "$INSTALL_DIR/scripts/checkpoint_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/checkpoint_command.py" list --json
			python3 "$INSTALL_DIR/scripts/checkpoint_command.py" show --snapshot latest --json || true
			python3 "$INSTALL_DIR/scripts/checkpoint_command.py" prune --max-per-run 50 --max-age-days 14 --json
			python3 "$INSTALL_DIR/scripts/checkpoint_command.py" doctor --json || true
		fi
		if [ -f "$INSTALL_DIR/scripts/budget_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/budget_command.py" status --json
			python3 "$INSTALL_DIR/scripts/budget_command.py" override --tool-call-count 120 --reason install-self-check --json
			python3 "$INSTALL_DIR/scripts/budget_command.py" doctor --json
			python3 "$INSTALL_DIR/scripts/budget_command.py" override --clear --json
		fi
		if [ -f "$INSTALL_DIR/scripts/autopilot_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" start --goal "Install self-check objective" --scope "scripts/autopilot_command.py" --done-criteria "verify command wiring;verify runtime status" --max-budget balanced --json
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" status --confidence 0.9 --json
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" report --json
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" pause --json
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" resume --confidence 0.9 --tool-calls 1 --token-estimate 50 --touched-paths scripts/autopilot_command.py --json
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" resume --confidence 0.9 --tool-calls 1 --token-estimate 50 --touched-paths README.md --json || true
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" stop --reason install-self-check --json
			python3 "$INSTALL_DIR/scripts/autopilot_command.py" doctor --json
		fi
		if [ -f "$INSTALL_DIR/scripts/pr_review_command.py" ]; then
			SELF_CHECK_DIFF="$HOME/.config/opencode/my_opencode/.install-selfcheck-pr.diff"
			cat > "$SELF_CHECK_DIFF" <<'EOF'
diff --git a/scripts/install_selfcheck.py b/scripts/install_selfcheck.py
index 0000000..1111111 100644
--- a/scripts/install_selfcheck.py
+++ b/scripts/install_selfcheck.py
@@ -0,0 +1,1 @@
+print("install")
EOF
			python3 "$INSTALL_DIR/scripts/pr_review_command.py" --diff-file "$SELF_CHECK_DIFF" --json
			python3 "$INSTALL_DIR/scripts/pr_review_command.py" checklist --diff-file "$SELF_CHECK_DIFF" --json
			python3 "$INSTALL_DIR/scripts/pr_review_command.py" doctor --json
		fi
		if [ -f "$INSTALL_DIR/scripts/release_train_command.py" ]; then
			python3 "$INSTALL_DIR/scripts/release_train_command.py" status --json
			python3 "$INSTALL_DIR/scripts/release_train_command.py" prepare --version 0.0.1 --json || true
			python3 "$INSTALL_DIR/scripts/release_train_command.py" draft --head HEAD --json
			python3 "$INSTALL_DIR/scripts/release_train_command.py" doctor --json
		fi
		if [ -f "$INSTALL_DIR/scripts/hotfix_command.py" ]; then
			(
				HOTFIX_WORKTREE="$(mktemp -d)"
				cleanup_hotfix_worktree() {
					git -C "$INSTALL_DIR" worktree remove --force "$HOTFIX_WORKTREE" >/dev/null 2>&1 || rm -rf "$HOTFIX_WORKTREE"
					git -C "$INSTALL_DIR" worktree prune --expire now >/dev/null 2>&1 || true
				}
				trap cleanup_hotfix_worktree EXIT HUP INT TERM
				git -C "$INSTALL_DIR" worktree add --detach "$HOTFIX_WORKTREE" HEAD >/dev/null
				cd "$HOTFIX_WORKTREE"
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_command.py" start --incident-id INSTALL-SELF-CHECK --scope config_only --impact sev3 --json
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_runtime.py" checkpoint --label install-self-check --json
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_runtime.py" validate --target validate --result pass --json
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_command.py" status --json
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_command.py" remind --json
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_command.py" close --outcome resolved --followup-issue install-self-check --deferred-validation-owner installer --deferred-validation-due 2026-03-01 --postmortem-id install-self-check-postmortem --risk-ack "disposable installer self-check risk acknowledged" --json
				python3 "$HOTFIX_WORKTREE/scripts/hotfix_command.py" doctor --json
			)
		fi
		if [ -f "$INSTALL_DIR/scripts/health_command.py" ]; then
			(
				cd "$INSTALL_DIR"
				python3 "$INSTALL_DIR/scripts/health_command.py" status --force-refresh --json
				python3 "$INSTALL_DIR/scripts/health_command.py" trend --limit 5 --json
				python3 "$INSTALL_DIR/scripts/health_command.py" drift --json
				python3 "$INSTALL_DIR/scripts/health_command.py" doctor --json
			)
		fi
		if [ -f "$INSTALL_DIR/scripts/learn_command.py" ]; then
			(
				cd "$INSTALL_DIR"
				python3 "$INSTALL_DIR/scripts/learn_command.py" capture --limit 5 --json
				LEARN_ENTRIES_PATH="$HOME/.config/opencode/my_opencode/runtime/knowledge_entries.json"
				python3 - "$LEARN_ENTRIES_PATH" <<'PY'
import json
import pathlib
import sys

p = pathlib.Path(sys.argv[1])
entries = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
if entries:
	entry = entries[0]
	sources = list(entry.get("evidence_sources", []))
	if "install-self-check:second-source" not in sources:
		sources.append("install-self-check:second-source")
	entry["evidence_sources"] = sources
	p.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
PY
				LEARN_ENTRY_ID=$(python3 "$INSTALL_DIR/scripts/learn_command.py" search --limit 1 --json | python3 -c 'import json,sys; payload=json.load(sys.stdin); entries=payload.get("entries", []); print(entries[0].get("entry_id", "") if entries else "")')
				if [ -n "$LEARN_ENTRY_ID" ]; then
					python3 "$INSTALL_DIR/scripts/learn_command.py" review --entry-id "$LEARN_ENTRY_ID" --summary "install-self-check review" --confidence 88 --risk high --json
					if python3 "$INSTALL_DIR/scripts/learn_command.py" publish --entry-id "$LEARN_ENTRY_ID" --approved-by installer --json; then
						printf "learn publish high-risk single approval unexpectedly passed
" >&2
						exit 1
					fi
					python3 "$INSTALL_DIR/scripts/learn_command.py" publish --entry-id "$LEARN_ENTRY_ID" --approved-by installer-2 --json
				fi
				python3 "$INSTALL_DIR/scripts/learn_command.py" search --query release --json
				python3 "$INSTALL_DIR/scripts/learn_command.py" doctor --json
			)
		fi
		python3 "$INSTALL_DIR/scripts/nvim_integration_command.py" status
		python3 "$INSTALL_DIR/scripts/devtools_command.py" status
		if ! python3 "$INSTALL_DIR/scripts/plugin_command.py" doctor; then
			if [ "$NON_INTERACTIVE" = true ]; then
				printf "
Self-check failed in non-interactive mode.
" >&2
				exit 1
			fi
			printf "
Self-check reported missing prerequisites; setup can continue.
"
			python3 "$INSTALL_DIR/scripts/plugin_command.py" setup-keys
		fi
	fi
fi

if [ "$QUIET" = false ]; then
	printf "
Done! ✅
"
	printf "Config linked: %s -> %s
" "$CONFIG_PATH" "$INSTALL_DIR/opencode.json"
	printf "
Open OpenCode quickstart:
"
	printf "  /doctor run
"
	printf "  /plugin status
"
	printf "  /mcp status
"
	printf "  /notify status
"
	printf "  /autopilot go --goal 'finish current objective' --json
"
	printf "  /budget status --json
"
	printf "  /gateway status
"
	printf "  /hooks status
"
	printf "
Command references:
"
	printf "  docs/quickstart.md (installation + first run)
"
	printf "  docs/command-handbook.md (full slash-command catalog)
"
	printf "  ~/.config/opencode/my_opencode/install.sh --wizard --reconfigure
"
fi
