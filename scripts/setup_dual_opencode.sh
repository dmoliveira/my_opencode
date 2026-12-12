#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
python3 "$SCRIPT_DIR/setup_safety.py" runtime

MY_OPENCODE_REPO="${MY_OPENCODE_REPO:-$HOME/Codes/Projects/my_opencode}"
OPENCODE_CONFIG_DIR="${OPENCODE_CONFIG_DIR:-$HOME/.config/opencode}"
OHMY_CONFIG_HOME="${OHMY_CONFIG_HOME:-$HOME/.config/opencode-ohmy}"
ZSHRC_FILE="${ZSHRC_FILE:-$HOME/.zshrc}"

if [[ ! -d "$MY_OPENCODE_REPO" ]]; then
  echo "my_opencode repo not found at: $MY_OPENCODE_REPO" >&2
  echo "Set MY_OPENCODE_REPO to your repo path and rerun." >&2
  exit 1
fi

if [[ -e "$OPENCODE_CONFIG_DIR/lean-shell.md" || -L "$OPENCODE_CONFIG_DIR/lean-shell.md" ]] &&
  [[ ! -L "$OPENCODE_CONFIG_DIR/lean-shell.md" || ! "$OPENCODE_CONFIG_DIR/lean-shell.md" -ef "$OPENCODE_CONFIG_DIR/my_opencode/instructions/shell_strategy.md" ]]; then
  printf 'error: refusing to replace existing lean-shell.md\n' >&2
  exit 1
fi
mkdir -p "$OPENCODE_CONFIG_DIR"

# Move runtime state under the same namespace lock used by config writers.
python3 "$SCRIPT_DIR/config_layering.py" provision-move \
  --source "$OPENCODE_CONFIG_DIR/my_opencode/runtime/plan_execution.json" \
  --target "$MY_OPENCODE_REPO/runtime/plan_execution.json"

# Ensure ~/.config/opencode/my_opencode points to repo.
python3 "$SCRIPT_DIR/config_layering.py" provision-link \
  --link "$OPENCODE_CONFIG_DIR/my_opencode" \
  --target "$MY_OPENCODE_REPO"
if [[ -f "$MY_OPENCODE_REPO/instructions/shell_strategy.md" ]]; then
  python3 "$SCRIPT_DIR/config_layering.py" provision-link \
    --link "$OPENCODE_CONFIG_DIR/lean-shell.md" \
    --target "$OPENCODE_CONFIG_DIR/my_opencode/instructions/shell_strategy.md"
fi

# Ensure default config is the repo opencode.json.
python3 "$SCRIPT_DIR/config_layering.py" provision-link \
  --link "$OPENCODE_CONFIG_DIR/opencode.json" \
  --target "$OPENCODE_CONFIG_DIR/my_opencode/opencode.json"

# Set up isolated oh-my-opencode config home.
mkdir -p "$OHMY_CONFIG_HOME/opencode"
python3 "$SCRIPT_DIR/config_layering.py" provision-json \
  --path "$OHMY_CONFIG_HOME/opencode/opencode.json" \
  --content '{"$schema":"https://opencode.ai/config.json","plugin":["oh-my-opencode@latest"]}'

if [[ -f "$OPENCODE_CONFIG_DIR/oh-my-opencode.json" ]]; then
  python3 "$SCRIPT_DIR/config_layering.py" provision-json \
    --path "$OHMY_CONFIG_HOME/opencode/oh-my-opencode.json" \
    --source "$OPENCODE_CONFIG_DIR/oh-my-opencode.json"
else
  python3 "$SCRIPT_DIR/config_layering.py" provision-json \
    --path "$OHMY_CONFIG_HOME/opencode/oh-my-opencode.json" \
    --content '{"$schema":"https://raw.githubusercontent.com/code-yeongyu/oh-my-opencode/dev/assets/oh-my-opencode.schema.json"}'
fi

# Add zsh alias if missing.
ALIAS_LINE="alias opencode-ohmy='XDG_CONFIG_HOME=$OHMY_CONFIG_HOME opencode'"
python3 "$SCRIPT_DIR/config_layering.py" provision-line \
  --path "$ZSHRC_FILE" \
  --line "$ALIAS_LINE" \
  --if-missing

echo "Done. Default: opencode (my_opencode). Alternate: opencode-ohmy (oh-my-opencode)."
