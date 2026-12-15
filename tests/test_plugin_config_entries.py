from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import gateway_plugin_bridge
import install_wizard
import plugin_command
from selftest_gateway import gateway_pressure_path


class PluginConfigEntriesTest(unittest.TestCase):
    def test_watchdog_requires_opt_in_and_honors_hook_selection(self) -> None:
        gateway = importlib.import_module("gateway_command")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            global_path = home / "global.json"
            project_path = home / "project.json"
            options = {}
            config = {"plugin": [[gateway_plugin_bridge.gateway_plugin_spec(home), options]]}
            with (
                patch.object(gateway, "gateway_sidecar_paths", return_value=[global_path, project_path]),
                patch.object(gateway, "load_config", return_value=(config, home / "opencode.json")),
            ):
                project_path.write_text('{"longTurnWatchdog":{"warningThresholdMs":70000}}')
                self.assertFalse(gateway.watchdog_settings()[0]["enabled"])
                global_path.write_text('{"longTurnWatchdog":{"enabled":true}}')
                settings, overrides, _ = gateway.watchdog_settings()
                self.assertTrue(settings["enabled"])
                self.assertEqual({"warningThresholdMs": 70000}, overrides)
                options["hooks"] = {"order": ["safety"]}
                self.assertFalse(gateway.watchdog_settings()[0]["enabled"])
                options["hooks"] = {"order": []}
                self.assertTrue(gateway.watchdog_settings()[0]["enabled"])
                options["hooks"]["disabled"] = ["long-turn-watchdog"]
                self.assertFalse(gateway.watchdog_settings()[0]["enabled"])

    def test_gateway_status_failure_uses_nonzero_exit(self) -> None:
        module = importlib.import_module("gateway_command")
        with (
            patch.object(module, "load_config", return_value=({}, Path("test"))),
            patch.object(module, "status_payload", return_value={"result": "FAIL"}),
            patch.object(module, "emit"),
        ):
            self.assertEqual(1, module.command_status(True))

    def test_gateway_v2_is_not_reported_as_ready(self) -> None:
        module = importlib.import_module("gateway_command")
        result = module.gateway_runtime_mode(
            enabled=True,
            bun_available=True,
            hooks={name: True for name in (
                "dist_index_exists", "dist_exposes_tool_execute_before",
                "dist_exposes_command_execute_before", "dist_exposes_command_execute_after",
                "dist_exposes_chat_message", "dist_exposes_messages_transform",
                "dist_autopilot_handles_slashcommand", "dist_continuation_handles_session_idle",
                "dist_safety_handles_session_deleted", "dist_safety_handles_session_error",
                "dist_state_protocol_exists",
            )},
            opencode_major=2,
        )
        self.assertEqual("python_command_bridge", result["mode"])
        self.assertEqual("gateway_plugin_incompatible_opencode_v2", result["reason_code"])
        problems = module.enable_safety_problems({"runtime_reason_code": result["reason_code"]})
        self.assertTrue(any("security hooks are not active" in problem for problem in problems))

    def test_opencode_version_detection(self) -> None:
        module = importlib.import_module("gateway_command")
        with patch.object(module, "probe_opencode_version") as probe:
            probe.return_value = "opencode v2.2.5"
            self.assertEqual(2, module.opencode_major_version())
            probe.return_value = "other 1.2.3 v2.2.5"
            self.assertIsNone(module.opencode_major_version())
            probe.side_effect = module.OpenCodeVersionProbeError("unavailable")
            self.assertIsNone(module.opencode_major_version())

    def test_unknown_opencode_runtime_is_not_reported_as_ready(self) -> None:
        module = importlib.import_module("gateway_command")
        hooks = {name: True for name in (
            "dist_index_exists", "dist_exposes_tool_execute_before",
            "dist_exposes_command_execute_before", "dist_exposes_command_execute_after",
            "dist_exposes_chat_message", "dist_exposes_messages_transform",
            "dist_autopilot_handles_slashcommand", "dist_continuation_handles_session_idle",
            "dist_safety_handles_session_deleted", "dist_safety_handles_session_error",
            "dist_state_protocol_exists",
        )}
        result = module.gateway_runtime_mode(enabled=True, bun_available=True, hooks=hooks)
        self.assertEqual("python_command_bridge", result["mode"])
        self.assertEqual("gateway_plugin_runtime_unavailable", result["reason_code"])
        problems = module.enable_safety_problems({"runtime_reason_code": result["reason_code"]})
        self.assertTrue(any("could not be verified" in problem for problem in problems))

    def test_force_cannot_enable_v1_gateway_on_v2_or_unknown_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            config_path = root / "opencode.json"
            original = '{"plugin": [["@scope/external", {"mode": "safe"}]]}\n'
            config_path.write_text(original, encoding="utf-8")
            binary_dir = root / "bin"
            binary_dir.mkdir()
            binary = binary_dir / "opencode"
            env = os.environ.copy()
            env.update({
                "HOME": str(home), "OPENCODE_CONFIG_PATH": str(config_path),
                "PATH": gateway_pressure_path(root, f"{binary_dir}{os.pathsep}{env['PATH']}"),
            })
            for version, expected in (
                ("opencode v2.2.5", "incompatible with OpenCode V2"),
                ("opencode v0.9.0", "could not be verified"),
                ("unknown-runtime", "could not be verified"),
            ):
                with self.subTest(version=version):
                    binary.write_text(f"#!/bin/sh\nprintf '%s\\n' '{version}'\n", encoding="utf-8")
                    binary.chmod(0o700)
                    result = subprocess.run(
                        [sys.executable, str(SCRIPTS_DIR / "gateway_command.py"), "enable", "--force", "--json"],
                        cwd=REPO_ROOT, env=env, capture_output=True, text=True, check=False, timeout=30,
                    )
                    self.assertNotEqual(0, result.returncode)
                    report = json.loads(result.stdout)
                    self.assertTrue(any(expected in problem for problem in report["problems"]))
                    self.assertFalse(any("--force" in item for item in report["quick_fixes"]))
                    self.assertEqual(original, config_path.read_text(encoding="utf-8"))
                    if os.name == "posix":
                        pressure = report["process_pressure"]
                        self.assertEqual(pressure["opencode_process_count"], 2)
                        self.assertEqual(pressure["continue_process_count"], 1)
                        self.assertEqual(pressure["opencode_rss_total_mb"], 768)
                        self.assertEqual(pressure["opencode_footprint_total_mb"], 1792)
                        self.assertEqual(pressure["max_pressure_mb"], 1536)
                        self.assertEqual(pressure["swap"]["used_mb"], 512)

    def test_gateway_tuple_detection_and_mutation_preserve_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            gateway = [
                gateway_plugin_bridge.gateway_plugin_spec(home),
                {"hooks": {"enabled": False}, "secret": "WAVE3_OPTION_SENTINEL"},
            ]
            external = ["@scope/external@1.2.3", {"mode": "safe"}]
            malformed = ["@scope/malformed", "not-an-object"]
            config = {
                "plugin": [gateway, "@superwhisper/opencode", external, malformed, gateway.copy()]
            }

            self.assertTrue(gateway_plugin_bridge.plugin_enabled(config, home))
            self.assertEqual(
                [gateway_plugin_bridge.gateway_plugin_spec(home)] * 2,
                gateway_plugin_bridge.gateway_plugin_entries(config, home),
            )
            gateway_plugin_bridge.set_plugin_enabled(config, home, True)
            self.assertEqual(gateway, config["plugin"][0])
            self.assertEqual(1, config["plugin"].count(gateway))
            self.assertIn(external, config["plugin"])
            self.assertIn(malformed, config["plugin"])
            gateway_plugin_bridge.set_plugin_enabled(config, home, False)
            self.assertFalse(gateway_plugin_bridge.plugin_enabled(config, home))
            self.assertIn(external, config["plugin"])
            self.assertIn(malformed, config["plugin"])

    def test_gateway_enable_migrates_legacy_directory_entries_to_direct_dist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            legacy = "file:{env:HOME}/.config/opencode/my_opencode/plugin/gateway-core"
            canonical = gateway_plugin_bridge.gateway_plugin_spec(home)
            legacy_tuple = [legacy, {"hooks": {"enabled": False}}]
            external = ["@scope/external", {"mode": "safe"}]
            config = {"plugin": [legacy_tuple, canonical, external]}

            self.assertEqual(
                ["legacy_directory", "direct_dist"],
                [
                    gateway_plugin_bridge.gateway_plugin_entry_format(entry, home)
                    for entry in gateway_plugin_bridge.gateway_plugin_entries(config, home)
                ],
            )
            gateway_plugin_bridge.set_plugin_enabled(config, home, True)

            self.assertEqual(
                [[canonical, {"hooks": {"enabled": False}}], external],
                config["plugin"],
            )
            gateway_plugin_bridge.set_plugin_enabled(config, home, False)
            self.assertEqual([external], config["plugin"])

    def test_gateway_runtime_mode_uses_direct_entry_without_bun(self) -> None:
        module = importlib.import_module("gateway_command")
        hooks = {
            "dist_index_exists": True,
            "dist_exposes_tool_execute_before": True,
            "dist_exposes_command_execute_before": True,
            "dist_exposes_command_execute_after": True,
            "dist_exposes_chat_message": True,
            "dist_exposes_messages_transform": True,
            "dist_autopilot_handles_slashcommand": True,
            "dist_continuation_handles_session_idle": True,
            "dist_safety_handles_session_deleted": True,
            "dist_safety_handles_session_error": True,
            "dist_state_protocol_exists": True,
        }
        result = module.gateway_runtime_mode(
            enabled=True,
            bun_available=False,
            hooks=hooks,
            opencode_major=1,
        )

        self.assertEqual("plugin_gateway", result["mode"])
        self.assertEqual("gateway_plugin_ready", result["reason_code"])
        self.assertNotIn(
            "bun runtime is unavailable",
            module.enable_safety_problems(
                {
                    "plugin_dir_exists": True,
                    "plugin_dist_exists": True,
                    "bun_available": False,
                    "hook_diagnostics": hooks,
                }
            ),
        )

    def test_external_free_composition_removes_retired_and_preserves_unknown(self) -> None:
        notifier = [
            plugin_command.RETIRED_PLUGINS["notifier"],
            {"quiet": True},
        ]
        morph = [
            plugin_command.RETIRED_PLUGINS["morph"],
            {"tokenRef": "env:MORPH_API_KEY"},
        ]
        external = ["@scope/external", {"mode": "safe"}]
        malformed = ["@scope/malformed", 3]

        composed = plugin_command.compose_plugin_entries(
            [notifier, morph, external, malformed], []
        )

        self.assertEqual([external, malformed], composed)

    def test_named_disable_removes_only_exact_retired_alias_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            config_path = Path(tmp) / "opencode.json"
            notifier = [
                plugin_command.RETIRED_PLUGINS["notifier"],
                {"secret": "WAVE5_NOTIFIER_OPTION"},
            ]
            morph = [
                plugin_command.RETIRED_PLUGINS["morph"],
                {"tokenRef": "env:MORPH_API_KEY"},
            ]
            external = ["@scope/external", {"mode": "safe"}]
            malformed = [plugin_command.RETIRED_PLUGINS["notifier"], 3]
            original_entries = [
                notifier,
                morph,
                external,
                malformed,
                plugin_command.RETIRED_PLUGINS["worktree"],
            ]
            config_path.write_text(
                json.dumps({"plugin": original_entries}, indent=2) + "\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "plugin_command.py"),
                    "disable",
                    "notifier",
                ],
                cwd=REPO_ROOT,
                env={
                    **os.environ,
                    "HOME": str(home),
                    "OPENCODE_CONFIG_PATH": str(config_path),
                    "CI": "true",
                },
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            self.assertNotIn("WAVE5_NOTIFIER_OPTION", result.stdout)
            self.assertNotIn("WAVE5_NOTIFIER_OPTION", result.stderr)
            saved = json.loads(config_path.read_text(encoding="utf-8"))
            self.assertEqual(
                [
                    morph,
                    external,
                    malformed,
                    plugin_command.RETIRED_PLUGINS["worktree"],
                ],
                saved["plugin"],
            )

    def test_absent_named_disable_is_byte_stable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            config_path = Path(tmp) / "opencode.json"
            original = (
                '{\n  "plugin": ["github:JRedeker/opencode-morph-fast-apply"],\n'
                '  "sentinel": "preserve-format"\n}\n'
            )
            config_path.write_text(original, encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "plugin_command.py"),
                    "disable",
                    "notifier",
                ],
                cwd=REPO_ROOT,
                env={
                    **os.environ,
                    "HOME": str(home),
                    "OPENCODE_CONFIG_PATH": str(config_path),
                    "CI": "true",
                },
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(0, result.returncode, result.stderr)
            self.assertEqual(original, config_path.read_text(encoding="utf-8"))

    def test_all_legacy_profiles_normalize_without_disclosing_tuple_options(self) -> None:
        for profile in ("lean", "stable", "experimental"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as tmp:
                home = Path(tmp) / "home"
                home.mkdir()
                config_path = Path(tmp) / "opencode.json"
                gateway = "file:{env:HOME}/.config/opencode/my_opencode/plugin/gateway-core"
                external = ["@scope/external", {"mode": "safe"}]
                malformed = ["@scope/malformed", 3]
                config_path.write_text(
                    json.dumps(
                        {
                            "plugin": [
                                [
                                    plugin_command.RETIRED_PLUGINS["notifier"],
                                    {"secret": "WAVE4_PRIVATE_PROFILE_OPTION"},
                                ],
                                plugin_command.RETIRED_PLUGINS["morph"],
                                plugin_command.RETIRED_PLUGINS["worktree"],
                                gateway,
                                external,
                                malformed,
                            ]
                        },
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )
                env = {
                    **os.environ,
                    "HOME": str(home),
                    "OPENCODE_CONFIG_PATH": str(config_path),
                    "CI": "true",
                }
                result = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "plugin_command.py"),
                        "profile",
                        profile,
                    ],
                    cwd=REPO_ROOT,
                    env=env,
                    text=True,
                    capture_output=True,
                    check=False,
                )

                self.assertEqual(0, result.returncode, result.stderr)
                self.assertNotIn("WAVE4_PRIVATE_PROFILE_OPTION", result.stdout)
                self.assertNotIn("WAVE4_PRIVATE_PROFILE_OPTION", result.stderr)
                saved = json.loads(config_path.read_text(encoding="utf-8"))
                self.assertEqual([gateway, external, malformed], saved["plugin"])

    def test_doctor_fails_retired_tuple_without_disclosing_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            config_path = Path(tmp) / "opencode.json"
            config_path.write_text(
                json.dumps(
                    {
                        "plugin": [
                            [
                                plugin_command.RETIRED_PLUGINS["notifier"],
                                {"secret": "WAVE4_PRIVATE_DOCTOR_OPTION"},
                            ]
                        ]
                    }
                ),
                encoding="utf-8",
            )
            env = {
                **os.environ,
                "HOME": str(home),
                "OPENCODE_CONFIG_PATH": str(config_path),
                "CI": "true",
            }
            result = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "plugin_command.py"), "doctor", "--json"],
                cwd=REPO_ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(1, result.returncode)
            report = json.loads(result.stdout)
            self.assertEqual("FAIL", report["result"])
            self.assertEqual("present", report["plugins"]["notifier"]["status"])
            self.assertNotIn("WAVE4_PRIVATE_DOCTOR_OPTION", result.stdout)
            self.assertNotIn("WAVE4_PRIVATE_DOCTOR_OPTION", result.stderr)

    def test_enable_retired_plugin_rejects_without_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            config_path = Path(tmp) / "opencode.json"
            original = json.dumps({"plugin": [["@scope/external", {"mode": "safe"}]]}, indent=2) + "\n"
            config_path.write_text(original, encoding="utf-8")
            env = {
                **os.environ,
                "HOME": str(home),
                "OPENCODE_CONFIG_PATH": str(config_path),
                "CI": "true",
            }
            result = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "plugin_command.py"), "enable", "notifier"],
                cwd=REPO_ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertEqual(1, result.returncode)
            self.assertIn("cannot be enabled", result.stdout)
            self.assertEqual(original, config_path.read_text(encoding="utf-8"))

    def test_installer_compatibility_profiles_normalize_without_enable_loop(self) -> None:
        for profile in ("lean", "stable", "experimental", "custom"):
            with self.subTest(profile=profile), redirect_stdout(StringIO()) as output:
                self.assertEqual(
                    ("lean", []), install_wizard.normalize_plugin_profile(profile)
                )
                self.assertEqual(profile != "lean", "is retired" in output.getvalue())

        with (
            patch.object(install_wizard, "run_repo_script", return_value=0) as run,
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(
                0,
                install_wizard.apply_plugin_profile(
                    "custom", custom_aliases=["notifier"]
                ),
            )
        run.assert_called_once_with("plugin_command.py", "profile", "lean")
        self.assertIn("Plugin profile 'custom' is retired", output.getvalue())

    def test_installer_persists_only_successful_logical_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "install-state.json"
            state_path.write_text(
                json.dumps(
                    {
                        "profiles": {
                            "mcp": "minimal",
                            "notify": "focus",
                            "post_session": "disabled",
                            "sentinel": "preserved",
                        },
                        "managed": {},
                    }
                ),
                encoding="utf-8",
            )
            calls: list[tuple[str, tuple[str, ...]]] = []

            def run_repo_script(name: str, *args: str) -> int:
                calls.append((name, args))
                if name == "mcp_command.py":
                    return 1
                if name == "post_session_command.py" and args[1:3] == (
                    "command",
                    "make validate",
                ):
                    return 1
                return 0

            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                patch.object(
                    install_wizard,
                    "run_repo_script",
                    side_effect=run_repo_script,
                ),
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(
                    [
                        "--non-interactive",
                        "--skip-extras",
                        "--plugin-profile",
                        "lean",
                        "--mcp-profile",
                        "research",
                        "--policy-profile",
                        "strict",
                        "--notify-profile",
                        "skip",
                        "--telemetry-profile",
                        "local",
                        "--post-session-profile",
                        "manual-validate",
                        "--model-profile",
                        "deep",
                        "--browser-profile",
                        "agent-browser",
                    ]
                )

            self.assertEqual(1, result, output.getvalue())
            self.assertCountEqual(
                ["- mcp profile", "- post-session profile"],
                [line for line in output.getvalue().splitlines() if line.startswith("- ")],
            )
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual("lean", saved["profiles"]["plugin"])
            self.assertEqual("minimal", saved["profiles"]["mcp"])
            self.assertEqual("focus", saved["profiles"]["notify"])
            self.assertEqual("disabled", saved["profiles"]["post_session"])
            self.assertEqual("strict", saved["profiles"]["policy"])
            self.assertEqual("local", saved["profiles"]["telemetry"])
            self.assertEqual("deep", saved["profiles"]["model_routing"])
            self.assertEqual("agent-browser", saved["profiles"]["browser"])
            self.assertEqual("preserved", saved["profiles"]["sentinel"])
            self.assertEqual(0o600, state_path.stat().st_mode & 0o777)
            post_calls = [call for call in calls if call[0] == "post_session_command.py"]
            self.assertEqual(3, len(post_calls))

    def test_installer_defaults_to_minimal_mcp_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "install-state.json"
            calls: list[tuple[str, tuple[str, ...]]] = []

            def run_repo_script(name: str, *args: str) -> int:
                calls.append((name, args))
                return 0

            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                patch.object(install_wizard, "run_repo_script", side_effect=run_repo_script),
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(
                    [
                        "--non-interactive",
                        "--skip-extras",
                        "--plugin-profile",
                        "lean",
                        "--policy-profile",
                        "balanced",
                        "--notify-profile",
                        "skip",
                        "--telemetry-profile",
                        "off",
                        "--post-session-profile",
                        "disabled",
                        "--model-profile",
                        "balanced",
                        "--browser-profile",
                        "playwright",
                    ]
                )

            self.assertEqual(0, result, output.getvalue())
            self.assertIn("MCP profile: minimal", output.getvalue())
            self.assertIn(
                ("mcp_command.py", ("profile", "minimal")),
                calls,
            )
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual("minimal", saved["profiles"]["mcp"])

    def test_installer_accepts_miro_mcp_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "install-state.json"
            calls: list[tuple[str, tuple[str, ...]]] = []

            def run_repo_script(name: str, *args: str) -> int:
                calls.append((name, args))
                return 0

            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                patch.object(
                    install_wizard, "run_repo_script", side_effect=run_repo_script
                ),
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(
                    [
                        "--non-interactive",
                        "--skip-extras",
                        "--plugin-profile",
                        "lean",
                        "--mcp-profile",
                        "miro",
                        "--policy-profile",
                        "balanced",
                        "--notify-profile",
                        "skip",
                        "--telemetry-profile",
                        "off",
                        "--post-session-profile",
                        "disabled",
                        "--model-profile",
                        "balanced",
                        "--browser-profile",
                        "playwright",
                    ]
                )

            self.assertEqual(0, result, output.getvalue())
            self.assertIn("Wizard completed successfully", output.getvalue())
            self.assertIn(("mcp_command.py", ("profile", "miro")), calls)
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual("miro", saved["profiles"]["mcp"])

    def test_installer_preserves_miro_mcp_profile_on_reconfigure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "install-state.json"
            state_path.write_text(
                json.dumps({"profiles": {"mcp": "miro"}, "managed": {}}),
                encoding="utf-8",
            )
            calls: list[tuple[str, tuple[str, ...]]] = []

            def run_repo_script(name: str, *args: str) -> int:
                calls.append((name, args))
                return 0

            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                patch.object(
                    install_wizard, "run_repo_script", side_effect=run_repo_script
                ),
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(
                    [
                        "--non-interactive",
                        "--skip-extras",
                        "--plugin-profile",
                        "lean",
                        "--policy-profile",
                        "balanced",
                        "--notify-profile",
                        "skip",
                        "--telemetry-profile",
                        "off",
                        "--post-session-profile",
                        "disabled",
                        "--model-profile",
                        "balanced",
                        "--browser-profile",
                        "playwright",
                    ]
                )

            self.assertEqual(0, result, output.getvalue())
            self.assertIn("MCP profile: miro", output.getvalue())
            self.assertIn(("mcp_command.py", ("profile", "miro")), calls)
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual("miro", saved["profiles"]["mcp"])

    def test_installer_fresh_failure_does_not_claim_failed_or_skipped_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "install-state.json"

            def run_repo_script(name: str, *args: str) -> int:
                del args
                return 1 if name == "mcp_command.py" else 0

            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                patch.object(
                    install_wizard,
                    "run_repo_script",
                    side_effect=run_repo_script,
                ),
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(
                    [
                        "--non-interactive",
                        "--skip-extras",
                        "--plugin-profile",
                        "lean",
                        "--mcp-profile",
                        "research",
                        "--policy-profile",
                        "balanced",
                        "--notify-profile",
                        "skip",
                        "--telemetry-profile",
                        "off",
                        "--post-session-profile",
                        "disabled",
                        "--model-profile",
                        "balanced",
                        "--browser-profile",
                        "playwright",
                    ]
                )

            self.assertEqual(1, result, output.getvalue())
            self.assertEqual(
                ["- mcp profile"],
                [line for line in output.getvalue().splitlines() if line.startswith("- ")],
            )
            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertNotIn("mcp", saved["profiles"])
            self.assertNotIn("notify", saved["profiles"])
            self.assertNotIn("opencode_nvim", saved["profiles"])
            self.assertNotIn("openchamber", saved["profiles"])

    def test_installer_state_write_is_atomic_private_and_preserves_unknown_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "install-state.json"
            with patch.object(install_wizard, "STATE_PATH", state_path):
                install_wizard.save_state(
                    {
                        "profiles": {"policy": "strict"},
                        "managed": {},
                        "unknown": {"sentinel": True},
                    }
                )

            saved = json.loads(state_path.read_text(encoding="utf-8"))
            self.assertEqual({"sentinel": True}, saved["unknown"])
            self.assertEqual(0o600, state_path.stat().st_mode & 0o777)
            self.assertEqual([], list(state_path.parent.glob(f".{state_path.name}.*.tmp")))

    def test_installer_state_preflight_rejects_unsafe_targets_before_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            victim = root / "victim.json"
            victim.write_text('{"victim": true}\n', encoding="utf-8")
            state_path = root / "install-state.json"
            state_path.symlink_to(victim)
            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                patch.object(install_wizard, "run_repo_script") as run,
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(["--non-interactive", "--skip-extras"])
            self.assertEqual(1, result, output.getvalue())
            self.assertIn(f"unsafe install state file: {state_path}", output.getvalue())
            run.assert_not_called()
            self.assertEqual('{"victim": true}\n', victim.read_text(encoding="utf-8"))

            state_path.unlink()
            os.link(victim, state_path)
            with (
                patch.object(install_wizard, "STATE_PATH", state_path),
                self.assertRaisesRegex(OSError, "unsafe install state file"),
            ):
                install_wizard.save_state({"profiles": {}, "managed": {}})
            self.assertEqual('{"victim": true}\n', victim.read_text(encoding="utf-8"))

            state_path.unlink()
            target_parent = root / "target-parent"
            target_parent.mkdir()
            linked_parent = root / "linked-parent"
            linked_parent.symlink_to(target_parent, target_is_directory=True)
            with (
                patch.object(install_wizard, "STATE_PATH", linked_parent / "state.json"),
                self.assertRaisesRegex(OSError, "unsafe install state parent"),
            ):
                install_wizard.save_state({"profiles": {}, "managed": {}})

            writable_parent = root / "writable-parent"
            writable_parent.mkdir()
            writable_parent.chmod(0o777)
            with (
                patch.object(install_wizard, "STATE_PATH", writable_parent / "state.json"),
                self.assertRaisesRegex(OSError, "writable install state parent"),
            ):
                install_wizard.save_state({"profiles": {}, "managed": {}})

            writable_state = root / "writable-state.json"
            writable_state.write_text(
                '{"profiles": {}, "managed": {}}\n', encoding="utf-8"
            )
            writable_state.chmod(0o666)
            with (
                patch.object(install_wizard, "STATE_PATH", writable_state),
                patch.object(install_wizard, "run_repo_script") as writable_run,
                redirect_stdout(StringIO()) as output,
            ):
                result = install_wizard.main(
                    ["--non-interactive", "--skip-extras"]
                )
            self.assertEqual(1, result, output.getvalue())
            self.assertIn(f"writable install state file: {writable_state}", output.getvalue())
            writable_run.assert_not_called()

    def test_blocked_gateway_enable_skips_compatibility_mutation(self) -> None:
        module = importlib.import_module("gateway_command")
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "opencode.json"
            config = {"plugin": [["@scope/external", {"mode": "safe"}]]}
            with (
                patch.object(module, "load_config", return_value=(config, config_path)),
                patch.object(module, "plugin_dir", return_value=Path(tmp) / "missing"),
                patch.object(module, "opencode_major_version", return_value=1),
                patch.object(module, "status_payload", return_value={"enabled": False}) as status,
                patch.object(module, "ensure_file_plugin_compat") as compat,
                patch("config_layering.edit_layered_config") as save,
                patch.object(module, "emit"),
            ):
                self.assertEqual(1, module.command_enable(as_json=True))
            status.assert_called_once()
            self.assertEqual(status.call_args.args[0], {"plugin": [["@scope/external", {"mode": "safe"}]]})
            compat.assert_not_called()
            save.assert_not_called()

    def test_enable_samples_pressure_only_after_commit_and_reports_current_runtime(self) -> None:
        module = importlib.import_module("gateway_command")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            config_path = home / "opencode.json"
            current = {"plugin": ["@scope/concurrent"]}
            with (
                patch.dict(os.environ, HOME=tmp),
                patch.object(module, "load_config", return_value=({}, config_path)),
                patch.object(module, "opencode_major_version", side_effect=[1, 2]),
                patch("config_layering.edit_layered_config") as save,
                patch.object(module, "process_pressure", return_value={"sampled": False}) as pressure,
                patch.object(module, "emit") as emit,
            ):
                def commit(mutate):
                    pressure.assert_not_called()
                    mutate(current)
                    return save.return_value

                save.side_effect = commit
                save.return_value.files[0].path = config_path
                self.assertEqual(0, module.command_enable(as_json=True, force=True))
            save.assert_called_once()
            pressure.assert_called_once_with(current)
            payload = emit.call_args.args[0]
            self.assertEqual(payload["opencode_cli_major"], 2)
            self.assertEqual(payload["runtime_reason_code"], module.GATEWAY_PLUGIN_INCOMPATIBLE_V2)
            self.assertEqual(payload["process_pressure"], {"sampled": False})

    def test_blocked_gateway_enable_leaves_config_bytes_and_options_private(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            home.mkdir()
            config_path = Path(tmp) / "opencode.json"
            payload = {
                "plugin": [
                    ["@scope/external", {"secret": "WAVE3_PRIVATE_OPTION"}],
                    "@superwhisper/opencode",
                ]
            }
            original = json.dumps(payload, indent=2) + "\n"
            config_path.write_text(original, encoding="utf-8")
            env = os.environ.copy()
            env.update(
                {
                    "HOME": str(home),
                    "OPENCODE_CONFIG_PATH": str(config_path),
                    "CI": "true",
                    "GIT_TERMINAL_PROMPT": "0",
                    "PATH": gateway_pressure_path(Path(tmp), env["PATH"]),
                }
            )
            result = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "gateway_command.py"), "enable", "--json"],
                cwd=REPO_ROOT,
                env=env,
                text=True,
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(1, result.returncode)
            self.assertEqual(original, config_path.read_text(encoding="utf-8"))
            self.assertNotIn("WAVE3_PRIVATE_OPTION", result.stdout)
            self.assertNotIn("WAVE3_PRIVATE_OPTION", result.stderr)


if __name__ == "__main__":
    unittest.main()
