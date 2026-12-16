"""Standalone Autopilot keeps its config snapshot and local loop state."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import autopilot_command as autopilot
import autopilot_runtime
import model_routing_command as routing
import task_graph_runtime
from autopilot_loop import (
    bridge_start_loop,
    load_gateway_loop_state,
)


class AutopilotConfigTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        home = root / "home"
        project = root / "project"
        self.user = home / ".config/opencode/my_opencode.json"
        self.local = project / ".opencode/my_opencode.json"
        self.sidecar = root / "routing.json"
        self.user.parent.mkdir(parents=True)
        self.local.parent.mkdir(parents=True)
        self.enterContext(chdir(project))
        self.enterContext(patch.dict(os.environ, HOME=str(home)))
        for key in (
            "OPENCODE_CONFIG_PATH",
            autopilot_runtime.RUNTIME_ENV_VAR,
            task_graph_runtime.RUNTIME_ENV_VAR,
        ):
            os.environ.pop(key, None)
        self.enterContext(patch.object(routing, "CONFIG_PATH", self.sidecar))
        self.user.write_text('{"model_routing":{"active_category":"quick"}}')
        for config, name in [(self.user, "home"), (self.local, "project")]:
            autopilot_runtime.save_runtime(
                config, {"run_id": name, "status": "running"}
            )

    def command(self, name: str, *args: str, expected: int = 0):
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(expected, autopilot.main([name, *args, "--json"]))
        return json.loads(output.getvalue())

    def add_project_after_read(self):
        selected = autopilot.load_layered_config()
        self.assertEqual(self.user, selected[1])
        self.local.write_text('{"model_routing":{"active_category":"deep"}}')
        return selected

    def test_pause_cannot_switch_runs_after_reading_configuration(self) -> None:
        selected = self.add_project_after_read()
        with patch.object(autopilot, "load_layered_config", return_value=selected):
            paused = self.command("pause")
        self.assertEqual("paused", autopilot_runtime.load_runtime(self.user)["status"])
        self.assertEqual(
            "running", autopilot_runtime.load_runtime(self.local)["status"]
        )
        self.assertEqual("quick", paused["model_routing"]["active_category"])
        self.assertEqual("project", self.command("status")["run_id"])

    def test_graph_runtime_and_routing_share_the_selected_layers(self) -> None:
        selected = self.add_project_after_read()
        with patch.object(autopilot, "load_layered_config", return_value=selected):
            report = self.command("status")
        self.assertEqual("home", report["run_id"])
        self.assertEqual(
            str(task_graph_runtime.runtime_path(self.user)), report["task_graph_path"]
        )
        self.assertEqual("quick", report["model_routing"]["active_category"])
        self.assertFalse(self.sidecar.exists())
        report = self.command("status")
        self.assertEqual("project", report["run_id"])
        self.assertEqual("deep", report["model_routing"]["active_category"])
        self.sidecar.write_text('{"active_category":"visual"}')
        self.assertEqual(
            "visual", self.command("report")["model_routing"]["active_category"]
        )

    def test_start_follows_a_new_routing_sidecar_without_reloading_layers(self) -> None:
        start = autopilot.initialize_run

        def initialize(**kwargs):
            result = start(**kwargs)
            self.sidecar.write_text('{"active_category":"visual"}')
            self.user.write_text("{")
            return result

        with patch.object(autopilot, "initialize_run", initialize):
            report = self.command("start", "--goal", "Check configuration")
        self.assertEqual("quick", report["run"]["model_routing"]["active_category"])
        self.assertEqual("visual", report["model_routing"]["active_category"])
        with self.assertRaises(ValueError):
            self.command("doctor")

    def test_graph_error_uses_initial_routing_after_a_bad_config_appears(self) -> None:
        task_graph_runtime.runtime_path(self.user).write_text('{"tasks":"invalid"}')
        selected = autopilot.load_layered_config()
        self.local.write_text("{")
        with patch.object(autopilot, "load_layered_config", return_value=selected):
            error = self.command("status", expected=1)
        self.assertEqual("task_graph_state_invalid", error["reason_code"])
        self.assertEqual("quick", error["model_routing"]["active_category"])
        with self.assertRaises(ValueError):
            self.command("status")


class AutopilotGatewayTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(self.root)))

    def test_snapshot_uses_post_cleanup_state(self) -> None:
        bridge_start_loop(self.root, {"run_id": "old", "started_at": "2000-01-01T00:00:00Z"})
        snapshot = autopilot.gateway_state_snapshot(self.root)
        self.assertEqual(snapshot["gateway_orphan_cleanup"]["reason"], "stale_loop_deactivated")
        self.assertFalse(snapshot["gateway_loop_state"]["activeLoop"]["active"])
        self.assertEqual(snapshot["gateway_loop_state"], load_gateway_loop_state(self.root))

    def test_unreadable_state_preserves_the_cleanup_error_and_original_bytes(self) -> None:
        path = bridge_start_loop(self.root, {"run_id": "broken"})
        path.write_bytes(b"{bad json")
        snapshot = autopilot.gateway_state_snapshot(self.root)
        self.assertIsNone(snapshot["gateway_loop_state"])
        self.assertEqual(snapshot["gateway_loop_state_reason_code"], "state_missing")
        cleanup = snapshot["gateway_orphan_cleanup"]
        self.assertFalse(cleanup["changed"])
        self.assertEqual(cleanup["error"]["reason_code"], "gateway_state_malformed_json")
        self.assertEqual(path.read_bytes(), b"{bad json")
