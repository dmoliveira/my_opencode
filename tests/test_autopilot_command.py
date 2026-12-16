"""Autopilot needs current gateway routing and loop state, not host diagnostics."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import autopilot_command as autopilot
import gateway_runtime as gateway
from gateway_plugin_bridge import (
    bridge_start_loop,
    gateway_plugin_spec,
    load_gateway_loop_state,
)


class AutopilotGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(self.root)))
        self.version = self.enterContext(patch.object(gateway, "opencode_major_version", return_value=2))
        for name in (
            "process_pressure",
            "gateway_audit_summaries",
            "gateway_event_counters",
            "gateway_hook_dispatch_latency_summary",
        ):
            self.enterContext(patch.object(gateway, name, side_effect=AssertionError(f"unexpected {name}")))

    def test_routing_reads_current_config_without_doctor_or_writer(self) -> None:
        config = self.root / "config.jsonc"
        with (
            patch.dict(os.environ, OPENCODE_CONFIG_PATH=str(config)),
            patch.dict(
                sys.modules,
                {
                    "config_layering": None,
                    "session_command": None,
                    "session_runtime": None,
                    "concurrent.futures": None,
                },
            ),
        ):
            for name in (
                "autopilot_command",
                "gateway_command",
                "gateway_runtime",
                "gateway_local_plugin_runtime_smoke",
            ):
                sys.modules.pop(name, None)
            import autopilot_command as routing
            import gateway_runtime as diagnostics

            def read_reason():
                current, path = diagnostics.load_config()
                self.assertEqual(config, path)
                self.assertEqual(current, routing.load_layered_config()[0])
                return routing.gateway_plugin_status(current)["runtime_reason_code"]

            with patch.object(diagnostics, "opencode_major_version", return_value=2) as probe:
                config.write_text("{/* disabled */}", encoding="utf-8")
                self.assertEqual("gateway_plugin_disabled", read_reason())
                probe.assert_not_called()
                config.write_text(
                    json.dumps({"plugin": [gateway_plugin_spec(self.root)]}),
                    encoding="utf-8",
                )
                self.assertEqual("gateway_plugin_incompatible_opencode_v2", read_reason())
                probe.assert_called_once_with()

    def test_disabled_routing_skips_version_but_diagnostics_and_enable_still_probe(self) -> None:
        snapshot = autopilot.gateway_state_snapshot(self.root, {})
        self.assertEqual(snapshot["gateway_runtime_mode"], "python_command_bridge")
        self.assertEqual(snapshot["gateway_runtime_reason_code"], "gateway_plugin_disabled")
        self.version.assert_not_called()

        # Gateway status reports the installed major even when the plugin is off.
        self.assertEqual(gateway.plugin_status({}, self.root)["opencode_cli_major"], 2)
        self.version.assert_called_once_with()
        self.version.return_value = None
        enabled = {"plugin": [gateway_plugin_spec(self.root)]}
        snapshot = autopilot.gateway_state_snapshot(self.root, enabled)
        self.assertEqual(snapshot["gateway_runtime_reason_code"], "gateway_plugin_runtime_unavailable")
        self.assertEqual(self.version.call_count, 2)

    def test_snapshot_uses_post_cleanup_state_and_current_runtime(self) -> None:
        config = {"plugin": [gateway_plugin_spec(self.root)]}
        bridge_start_loop(self.root, {"run_id": "old", "started_at": "2000-01-01T00:00:00Z"})
        snapshot = autopilot.gateway_state_snapshot(self.root, config)
        self.assertEqual(snapshot["gateway_runtime_reason_code"], "gateway_plugin_incompatible_opencode_v2")
        self.assertEqual(snapshot["gateway_orphan_cleanup"]["reason"], "stale_loop_deactivated")
        self.assertFalse(snapshot["gateway_loop_state"]["activeLoop"]["active"])
        self.assertEqual(snapshot["gateway_loop_state"], load_gateway_loop_state(self.root))

        # A newly available V1 plugin must not adopt an existing Python bridge loop.
        self.version.return_value = 1
        ready = dict.fromkeys(gateway.hook_diagnostics(gateway.plugin_dir(self.root)), True)
        with patch.object(gateway, "hook_diagnostics", return_value=ready):
            snapshot = autopilot.gateway_state_snapshot(self.root, config)
        self.assertEqual(snapshot["gateway_runtime_mode"], "plugin_gateway")
        self.assertIsNone(snapshot["gateway_loop_state"])
        self.assertEqual(snapshot["gateway_loop_state_reason_code"], "bridge_state_ignored_in_plugin_mode")

    def test_unreadable_state_preserves_the_cleanup_error_and_original_bytes(self) -> None:
        path = bridge_start_loop(self.root, {"run_id": "broken"})
        path.write_bytes(b"{bad json")
        snapshot = autopilot.gateway_state_snapshot(self.root, {})
        self.assertIsNone(snapshot["gateway_loop_state"])
        self.assertEqual(snapshot["gateway_loop_state_reason_code"], "state_missing")
        cleanup = snapshot["gateway_orphan_cleanup"]
        self.assertFalse(cleanup["changed"])
        self.assertEqual(cleanup["error"]["reason_code"], "gateway_state_malformed_json")
        self.assertEqual(path.read_bytes(), b"{bad json")

    def test_doctor_reports_the_same_hooks_it_used_for_routing(self) -> None:
        output = StringIO()
        with (
            patch.object(autopilot, "load_layered_config", return_value=({}, {})),
            patch.object(autopilot, "resolve_write_path", return_value=self.root / "config.json"),
            patch.object(gateway, "hook_diagnostics", wraps=gateway.hook_diagnostics) as hooks,
            redirect_stdout(output),
        ):
            self.assertEqual(0, autopilot.main(["doctor", "--json"]))
        report = json.loads(output.getvalue())
        self.version.assert_not_called()
        hooks.assert_called_once_with(gateway.plugin_dir(self.root))
        self.assertFalse(report["gateway_hook_diagnostics"]["dist_index_exists"])
        self.assertEqual(report["gateway_runtime_reason_code"], "gateway_plugin_disabled")
        self.assertEqual(report["gateway_plugin_dir"], str(gateway.plugin_dir(self.root)))
