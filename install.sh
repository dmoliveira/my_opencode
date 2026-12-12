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

if [ "$NON_INTERACTIVE" = true ]; then
	export GIT_TERMINAL_PROMPT=0 GCM_INTERACTIVE=never
fi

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

log_verbose "Verified $OPENCODE_VERSION on PATH"
if [[ "$INSTALL_DIR" != /* ]]; then
	INSTALL_DIR="$PWD/$INSTALL_DIR"
fi
if [[ "$REPO_REF" == -* ]]; then
	printf 'Error: invalid repo ref: %s\n' "$REPO_REF" >&2
	exit 2
fi
# Don't pull into a linked development checkout or repoint a user's config.
if [[ -L "$INSTALL_DIR" ]]; then
	printf 'Error: update the linked checkout directly: %s\n' "$INSTALL_DIR" >&2
	exit 1
fi
if [[ "$INSTALL_DIR" != "$CONFIG_DIR/my_opencode" && ( -e "$CONFIG_DIR/my_opencode" || -L "$CONFIG_DIR/my_opencode" ) ]] &&
	[[ ! -L "$CONFIG_DIR/my_opencode" || ! "$CONFIG_DIR/my_opencode" -ef "$INSTALL_DIR" ]]; then
	printf 'Error: refusing to replace existing checkout: %s\n' "$CONFIG_DIR/my_opencode" >&2
	exit 1
fi
if [[ -e "$CONFIG_PATH" || -L "$CONFIG_PATH" ]] &&
	[[ ! -L "$CONFIG_PATH" || ! "$CONFIG_PATH" -ef "$INSTALL_DIR/opencode.json" ]]; then
	printf 'Error: refusing to replace existing config: %s\n' "$CONFIG_PATH" >&2
	exit 1
fi
if [[ -e "$CONFIG_DIR/lean-shell.md" || -L "$CONFIG_DIR/lean-shell.md" ]] &&
	[[ ! -L "$CONFIG_DIR/lean-shell.md" || ! "$CONFIG_DIR/lean-shell.md" -ef "$INSTALL_DIR/instructions/shell_strategy.md" ]]; then
	printf 'Error: refusing to replace existing instructions: %s\n' "$CONFIG_DIR/lean-shell.md" >&2
	exit 1
fi
mkdir -p "$CONFIG_DIR"

if [ -d "$INSTALL_DIR/.git" ]; then
	log_info "Updating existing config repo at $INSTALL_DIR"
	if [ -z "$REPO_REF" ] || [ "$REPO_REF" = "$(git -C "$INSTALL_DIR" branch --show-current)" ]; then
		git -C "$INSTALL_DIR" pull --ff-only
	else
		git -C "$INSTALL_DIR" fetch origin "$REPO_REF"
		REPO_REF=FETCH_HEAD
	fi
else
	if [ -e "$INSTALL_DIR" ] && [ ! -d "$INSTALL_DIR/.git" ]; then
		printf "Error: %s exists and is not a git repository.\n" "$INSTALL_DIR" >&2
		exit 1
	fi
	log_info "Cloning config repo into $INSTALL_DIR"
	git clone --depth 1 -- "$REPO_URL" "$INSTALL_DIR"
fi

if [ -n "$REPO_REF" ] && [ "$REPO_REF" != "$(git -C "$INSTALL_DIR" branch --show-current)" ]; then
	log_info "Checking out repo ref $REPO_REF"
	if ! git -C "$INSTALL_DIR" rev-parse --verify --quiet --end-of-options "$REPO_REF^{commit}" >/dev/null; then
		git -C "$INSTALL_DIR" fetch --depth 1 origin "$REPO_REF"
		REPO_REF=FETCH_HEAD
	fi
	git -C "$INSTALL_DIR" checkout --detach "$REPO_REF"
fi

# The gateway distribution is tracked and built in CI. Validate the shipped
# entry and its guard capabilities before publishing a link to the config.
"$PYTHON_BIN" -B - "$INSTALL_DIR" <<'PY'
import json
from pathlib import Path
import sys

repo = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(repo / "scripts"))
from gateway_command import enable_safety_problems, hook_diagnostics
from gateway_plugin_bridge import gateway_plugin_spec

config = json.loads((repo / "opencode.json").read_text(encoding="utf-8"))
gateway = repo / "plugin/gateway-core"
problems = enable_safety_problems({
    "plugin_dir_exists": gateway.is_dir(),
    "plugin_dist_exists": (gateway / "dist/index.js").is_file(),
    "hook_diagnostics": hook_diagnostics(gateway),
})
if gateway_plugin_spec(Path.home()) not in config.get("plugin", []):
    problems.append("expected direct gateway entry is missing")
if problems:
    raise SystemExit("Error: " + "; ".join(problems))
PY

provision_link() {
	"$PYTHON_BIN" "$INSTALL_DIR/scripts/config_layering.py" provision-link --link "$1" --target "$2"
}
if [ "$INSTALL_DIR" != "$CONFIG_DIR/my_opencode" ]; then
	provision_link "$CONFIG_DIR/my_opencode" "$INSTALL_DIR"
fi
provision_link "$CONFIG_DIR/lean-shell.md" "$CONFIG_DIR/my_opencode/instructions/shell_strategy.md"
provision_link "$CONFIG_PATH" "$CONFIG_DIR/my_opencode/opencode.json"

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
	"$PYTHON_BIN" "$INSTALL_DIR/scripts/install_wizard.py" "${WIZARD_ARGS[@]}"
fi

if [ "$SKIP_SELF_CHECK" = false ]; then
	log_info "Checking installation ($SELF_CHECK_PROFILE)"
	"$PYTHON_BIN" -m json.tool "$CONFIG_PATH" >/dev/null
	"$PYTHON_BIN" -m json.tool "$INSTALL_DIR/gateway-core.config.json" >/dev/null
	if [ "$SELF_CHECK_PROFILE" = full ]; then
		"$PYTHON_BIN" -B "$INSTALL_DIR/scripts/build_agents.py" --profile balanced --check
		"$PYTHON_BIN" -B "$INSTALL_DIR/scripts/command_doc_check.py"
		"$PYTHON_BIN" -B "$INSTALL_DIR/scripts/check_config_writer_inventory.py"
	fi
fi

log_info "Config linked: $CONFIG_PATH -> $INSTALL_DIR/opencode.json"
