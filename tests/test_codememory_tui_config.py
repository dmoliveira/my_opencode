from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from codememory_tui_config import (
    _main,
    add_dashboard_plugin,
    build_plugin_options,
    default_cli_config_path,
)
from config_layering import ConfigTransactionError


class CodememoryTuiConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="codememory-tui-config-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.plugin = self.root / "plugin" / "codememory-dashboard-v2"
        self.plugin.mkdir(parents=True)
        self.config_dir = self.root / "home" / ".config" / "opencode"
        self.config_dir.mkdir(parents=True)
        self.cli_config = self.config_dir / "cli.json"

    def test_default_config_path_obeys_xdg_config_home(self) -> None:
        xdg = self.root / "xdg"
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(xdg), "HOME": str(self.root)}):
            self.assertEqual(default_cli_config_path(), xdg / "opencode" / "cli.json")

    def test_default_config_path_falls_back_to_home_config_directory(self) -> None:
        with patch.dict(os.environ, {"HOME": str(self.root)}, clear=True):
            self.assertEqual(
                default_cli_config_path(),
                self.root / ".config" / "opencode" / "cli.json",
            )

    def test_options_are_normalized_and_refresh_interval_is_clamped(self) -> None:
        options = build_plugin_options(
            oc_path="/opt/local/bin/oc",
            config_path=str(self.root / ".codememory" / "config.yaml"),
            scope="dmoliveira/my_opencode",
            refresh_seconds=5,
        )

        self.assertEqual(
            options,
            {
                "ocPath": "/opt/local/bin/oc",
                "configPath": str(self.root / ".codememory" / "config.yaml"),
                "scope": "dmoliveira/my_opencode",
                "refreshSeconds": 15,
            },
        )

    def test_preview_is_default_and_does_not_read_or_create_cli_config(self) -> None:
        missing_config = self.config_dir / "missing" / "cli.json"
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = _main(
                [
                    "--cli-config",
                    str(missing_config),
                    "--plugin-path",
                    str(self.plugin),
                    "--scope",
                    "dmoliveira/my_opencode",
                    "--json",
                ]
            )

        self.assertEqual(result, 0, stderr.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["mode"], "preview")
        self.assertIsNone(payload["changed"])
        self.assertEqual(payload["plugin_entry"]["options"]["scope"], "dmoliveira/my_opencode")
        self.assertFalse(missing_config.parent.exists())

    def test_cli_writes_only_after_explicit_apply(self) -> None:
        arguments = [
            "--cli-config",
            str(self.cli_config),
            "--plugin-path",
            str(self.plugin),
            "--scope",
            "dmoliveira/my_opencode",
            "--json",
        ]
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            preview_result = _main(arguments)
        self.assertEqual(preview_result, 0, stderr.getvalue())
        self.assertFalse(self.cli_config.exists())

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            apply_result = _main([*arguments, "--apply"])
        self.assertEqual(apply_result, 0, stderr.getvalue())
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["mode"], "applied")
        self.assertTrue(payload["changed"])
        self.assertTrue(self.cli_config.exists())

    def test_apply_preserves_existing_settings_and_plugins(self) -> None:
        self.cli_config.write_text(
            """{
              // user-owned OpenCode settings
              "theme": "custom",
              "plugins": [
                "npm:unrelated-plugin",
                {"package": "/opt/other/plugin", "options": {"keep": true}}
              ],
              "keybinds": {"leader": "space"},
            }
            """,
            encoding="utf-8",
        )

        result = add_dashboard_plugin(
            self.cli_config,
            self.plugin,
            {"scope": "dmoliveira/my_opencode"},
        )

        self.assertTrue(result.changed)
        loaded = json.loads(self.cli_config.read_text(encoding="utf-8"))
        self.assertEqual(loaded["theme"], "custom")
        self.assertEqual(loaded["keybinds"], {"leader": "space"})
        self.assertEqual(
            loaded["plugins"][:2],
            [
                "npm:unrelated-plugin",
                {"package": "/opt/other/plugin", "options": {"keep": True}},
            ],
        )
        self.assertEqual(
            loaded["plugins"][2],
            {
                "package": str(self.plugin.resolve()),
                "options": {"scope": "dmoliveira/my_opencode"},
            },
        )

    def test_apply_is_idempotent_for_the_same_plugin_and_options(self) -> None:
        options = {"scope": "dmoliveira/my_opencode"}
        first = add_dashboard_plugin(self.cli_config, self.plugin, options)
        second = add_dashboard_plugin(self.cli_config, self.plugin, options)

        self.assertTrue(first.changed)
        self.assertFalse(second.changed)
        loaded = json.loads(self.cli_config.read_text(encoding="utf-8"))
        self.assertEqual(len(loaded["plugins"]), 1)

    def test_apply_recognizes_an_existing_string_plugin_path(self) -> None:
        original = json.dumps({"plugins": [str(self.plugin.resolve())]})
        self.cli_config.write_text(original, encoding="utf-8")

        result = add_dashboard_plugin(self.cli_config, self.plugin, {})

        self.assertFalse(result.changed)
        self.assertEqual(self.cli_config.read_text(encoding="utf-8"), original)

    def test_apply_refuses_options_for_an_existing_string_plugin_path(self) -> None:
        original = json.dumps({"plugins": [str(self.plugin.resolve())]})
        self.cli_config.write_text(original, encoding="utf-8")

        with self.assertRaisesRegex(ConfigTransactionError, "different options"):
            add_dashboard_plugin(
                self.cli_config,
                self.plugin,
                {"scope": "dmoliveira/my_opencode"},
            )

        self.assertEqual(self.cli_config.read_text(encoding="utf-8"), original)

    def test_apply_refuses_to_overwrite_existing_dashboard_options(self) -> None:
        original = json.dumps(
            {
                "plugins": [
                    {
                        "package": str(self.plugin.resolve()),
                        "options": {"scope": "other/scope"},
                    }
                ]
            }
        )
        self.cli_config.write_text(original, encoding="utf-8")

        with self.assertRaisesRegex(ConfigTransactionError, "different options"):
            add_dashboard_plugin(
                self.cli_config,
                self.plugin,
                {"scope": "dmoliveira/my_opencode"},
            )

        self.assertEqual(self.cli_config.read_text(encoding="utf-8"), original)

    def test_apply_rejects_malformed_plugins_without_replacing_config(self) -> None:
        original = '{"theme":"custom","plugins":{"not":"an array"}}'
        self.cli_config.write_text(original, encoding="utf-8")

        with self.assertRaisesRegex(ConfigTransactionError, "plugins must be an array"):
            add_dashboard_plugin(self.cli_config, self.plugin, {})

        with contextlib.redirect_stderr(io.StringIO()) as errors:
            result = _main([
                "--cli-config", str(self.cli_config),
                "--plugin-path", str(self.plugin),
                "--apply",
            ])
        self.assertEqual(result, 2)
        self.assertIn("plugins must be an array", errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())
        self.assertEqual(self.cli_config.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
