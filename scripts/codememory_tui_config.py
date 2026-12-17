#!/usr/bin/env python3

"""Preview or explicitly add the optional Codememory V2 TUI plugin."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from config_layering import ConfigTransactionResult

DEFAULT_PLUGIN_PATH = (
    Path(__file__).resolve().parents[1] / "plugin" / "codememory-dashboard-v2"
)
_OPTION_NAMES = ("ocPath", "configPath", "scope", "refreshSeconds")


def default_cli_config_path() -> Path:
    xdg_config_home = os.environ.get("XDG_CONFIG_HOME")
    config_home = (
        Path(xdg_config_home).expanduser()
        if xdg_config_home
        else Path.home() / ".config"
    )
    return config_home / "opencode" / "cli.json"


def _absolute_lexical_path(path: Path) -> Path:
    return Path(os.path.abspath(path.expanduser()))


def _safe_option_text(value: str, name: str) -> str:
    if (
        not value
        or not value.strip()
        or value != value.strip()
        or len(value) > 4_096
        or any(ord(character) < 32 or ord(character) == 127 for character in value)
    ):
        raise ValueError(f"{name} must be a non-empty value without control characters")
    return value


def build_plugin_options(
    *,
    oc_path: str | None = None,
    config_path: str | None = None,
    scope: str | None = None,
    refresh_seconds: int | None = None,
) -> dict[str, Any]:
    options: dict[str, Any] = {}
    if oc_path is not None:
        options["ocPath"] = _safe_option_text(oc_path, "--oc-path")
    if config_path is not None:
        raw_config_path = _safe_option_text(config_path, "--codememory-config")
        if raw_config_path.startswith("-"):
            raise ValueError("--codememory-config must not start with '-'")
        options["configPath"] = str(_absolute_lexical_path(Path(raw_config_path)))
    if scope is not None:
        valid_scope = _safe_option_text(scope, "--scope")
        if len(valid_scope) > 200 or valid_scope.startswith("-"):
            raise ValueError("--scope must be a scope key of at most 200 characters")
        options["scope"] = valid_scope
    if refresh_seconds is not None:
        options["refreshSeconds"] = min(300, max(15, refresh_seconds))
    return options


def _same_plugin_package(entry: Any, plugin_path: Path) -> bool:
    if isinstance(entry, str):
        package = entry
    elif isinstance(entry, dict):
        package = entry.get("package")
    else:
        return False
    if not isinstance(package, str) or not package:
        return False
    candidate = Path(package).expanduser()
    if not candidate.is_absolute():
        return False
    try:
        return candidate.resolve(strict=False) == plugin_path
    except (OSError, RuntimeError):
        return False


def add_dashboard_plugin(
    cli_config_path: Path,
    plugin_path: Path,
    options: dict[str, Any],
) -> ConfigTransactionResult:
    from config_layering import (
        ConfigFileParticipant,
        ConfigTransactionError,
        edit_config_batch,
    )

    resolved_plugin_path = plugin_path.expanduser().resolve(strict=True)
    if not resolved_plugin_path.is_dir():
        raise ValueError(f"TUI plugin path is not a directory: {resolved_plugin_path}")
    unexpected_options = set(options) - set(_OPTION_NAMES)
    if unexpected_options:
        raise ValueError("unsupported Codememory dashboard plugin option")

    def mutate(config: dict[str, Any]) -> None:
        if "plugins" not in config:
            plugins: list[Any] = []
            config["plugins"] = plugins
        else:
            plugins = config["plugins"]
        if not isinstance(plugins, list):
            raise ConfigTransactionError(
                "codememory_tui_invalid_plugins",
                "cli.json plugins must be an array",
                phase="mutate",
            )

        for entry in plugins:
            if not _same_plugin_package(entry, resolved_plugin_path):
                continue
            existing_options = entry.get("options", {}) if isinstance(entry, dict) else {}
            if existing_options != options:
                raise ConfigTransactionError(
                    "codememory_tui_options_conflict",
                    "Codememory dashboard is already configured with different options; "
                    "edit that entry before retrying",
                    phase="mutate",
                )
            return

        plugins.append(
            {
                "package": str(resolved_plugin_path),
                "options": options,
            }
        )

    return edit_config_batch(
        (
            ConfigFileParticipant(
                _absolute_lexical_path(cli_config_path),
                mutate,
            ),
        )
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codememory_tui_config.py",
        description=(
            "Preview the global OpenCode V2 TUI plugin entry. "
            "No configuration is changed unless --apply is supplied."
        ),
    )
    parser.add_argument(
        "--cli-config",
        type=Path,
        help="OpenCode cli.json path (default: $XDG_CONFIG_HOME/opencode/cli.json or ~/.config/opencode/cli.json)",
    )
    parser.add_argument(
        "--plugin-path",
        type=Path,
        default=DEFAULT_PLUGIN_PATH,
        help="local codememory-dashboard-v2 directory (default: this checkout)",
    )
    parser.add_argument("--oc-path", help="oc executable name or absolute path")
    parser.add_argument(
        "--codememory-config",
        help="optional Codememory YAML config path passed to oc",
    )
    parser.add_argument("--scope", help="optional explicit Codememory scope key")
    parser.add_argument(
        "--refresh-seconds",
        type=int,
        help="refresh interval in seconds; values are clamped to 15–300",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="explicitly add the plugin entry to cli.json",
    )
    parser.add_argument("--json", action="store_true", help="emit a JSON result")
    return parser


def _result_payload(
    *,
    mode: str,
    config_path: Path,
    plugin_path: Path,
    options: dict[str, Any],
    result: ConfigTransactionResult | None,
) -> dict[str, Any]:
    return {
        "mode": mode,
        "changed": result.changed if result is not None else None,
        "cli_config": str(config_path),
        "plugin_entry": {
            "package": str(plugin_path),
            "options": options,
        },
    }


def _config_error(error: Exception) -> int:
    print(f"error: unable to configure Codememory TUI plugin: {error}", file=sys.stderr)
    return 2


def _main(argv: Sequence[str]) -> int:
    parser = _parser()
    args = parser.parse_args(list(argv))
    config_path = _absolute_lexical_path(
        args.cli_config if args.cli_config is not None else default_cli_config_path()
    )

    try:
        plugin_path = args.plugin_path.expanduser().resolve(strict=True)
        if not plugin_path.is_dir():
            raise ValueError(f"TUI plugin path is not a directory: {plugin_path}")
        options = build_plugin_options(
            oc_path=args.oc_path,
            config_path=args.codememory_config,
            scope=args.scope,
            refresh_seconds=args.refresh_seconds,
        )

        result = None
        if args.apply:
            if not config_path.parent.is_dir():
                raise ValueError(
                    "OpenCode config directory does not exist; create it before applying"
                )
            from config_layering import ConfigTransactionError

            try:
                result = add_dashboard_plugin(config_path, plugin_path, options)
            except ConfigTransactionError as error:
                return _config_error(error)

        payload = _result_payload(
            mode="applied" if args.apply else "preview",
            config_path=config_path,
            plugin_path=plugin_path,
            options=options,
            result=result,
        )
    except (OSError, ValueError) as error:
        return _config_error(error)

    if args.json:
        print(json.dumps(payload, indent=2))
    elif result is None:
        print("Preview only; no configuration was read or changed.")
        print(f"OpenCode config: {config_path}")
        print("Plugin entry to add:")
        print(json.dumps(payload["plugin_entry"], indent=2))
        print("Rerun this command with --apply to opt in.")
    else:
        print(f"OpenCode config: {config_path}")
        print(f"Codememory TUI plugin: {'enabled' if result.changed else 'already configured'}")
        print("Open a session and use /codememory to show the dashboard.")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
