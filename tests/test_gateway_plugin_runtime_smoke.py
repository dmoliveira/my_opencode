from __future__ import annotations

import importlib
import json
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class GatewayPluginRuntimeSmokeTest(unittest.TestCase):
    def test_loader_modes_need_no_checkout_workspace(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")

        def fake_run(command, *, cwd, env, timeout):
            audit = Path(env["MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH"])
            self.assertNotIn("MY_OPENCODE_GATEWAY_CONFIG_PATH", env)
            event = {
                "reason_code": "gateway_runtime_bootstrap",
                "hooks_enabled": (cwd / "gateway-core.js").exists(),
            }
            audit.write_text(json.dumps(event) + "\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0, "debug output", "debug log")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            blocked = root / "blocked"
            blocked.write_bytes(b"existing file")
            for mode, flags in (
                ("tuple", []),
                ("direct", ["--ephemeral"]),
                ("direct", []),
            ):
                argv = ["smoke", "--mode", mode, "--output", "json", *flags]
                with (
                    self.subTest(mode=mode, flags=flags),
                    patch.object(sys, "argv", argv),
                    patch.object(module, "RUNTIME_ROOT", blocked),
                    patch.object(tempfile, "tempdir", str(root)),
                    patch.object(module, "run_command", side_effect=fake_run),
                    redirect_stdout(StringIO()) as output,
                ):
                    self.assertEqual(0, module.main())
                    (result,) = json.loads(output.getvalue())["results"]
                    self.assertEqual("PASS", result["result"])
                    self.assertEqual(mode, result["mode"])
                    if flags or mode == "tuple":
                        self.assertTrue(result["artifacts_cleaned"])
                        self.assertNotIn(str(root), output.getvalue())
                        self.assertEqual([blocked], list(root.iterdir()))
                    else:
                        self.assertEqual(
                            "debug output", Path(result["run_log"]).read_text()
                        )
                        self.assertEqual(
                            "debug log", Path(result["server_log"]).read_text()
                        )
            self.assertEqual(b"existing file", blocked.read_bytes())

    def test_all_preflights_server_workspace_before_starting_loader_probes(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        with tempfile.TemporaryDirectory() as tmp:
            blocked = Path(tmp) / "blocked"
            blocked.write_bytes(b"existing file")
            with (
                patch.object(sys, "argv", ["smoke", "--mode", "all"]),
                patch.object(module, "RUNTIME_ROOT", blocked),
                patch.object(tempfile, "tempdir", tmp),
                patch.object(
                    module,
                    "run_command",
                    return_value=subprocess.CompletedProcess(["opencode"], 0, "", ""),
                ) as run,
                self.assertRaises(FileExistsError),
            ):
                module.main()
            run.assert_not_called()
            self.assertEqual([blocked], list(Path(tmp).iterdir()))

    def test_ephemeral_timeout_returns_failure_and_removes_private_home(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        timeout = subprocess.TimeoutExpired(
            ["opencode"], 10, stderr=b"private output"
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(tempfile, "tempdir", tmp),
            patch.object(module, "run_command", side_effect=timeout),
        ):
            result = module.collect_ephemeral_direct_result(10)
            self.assertEqual("FAIL", result["result"])
            self.assertEqual(124, result["run_exit"])
            self.assertNotIn("private output", json.dumps(result))
            self.assertEqual([], list(Path(tmp).iterdir()))

    def test_direct_probe_keeps_default_hook_configuration(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")

        def fake_run(command, *, cwd, env, timeout):
            project_dir = Path(cwd)
            self.assertFalse((project_dir / ".opencode").exists())
            self.assertTrue((project_dir / "gateway-core.js").exists())
            self.assertNotIn("MY_OPENCODE_GATEWAY_CONFIG_PATH", env)
            config_path = (
                Path(env["HOME"]) / ".config" / "opencode" / "opencode.json"
            )
            self.assertEqual(
                [(project_dir / "gateway-core.js").as_uri()],
                json.loads(config_path.read_text(encoding="utf-8"))["plugin"],
            )
            audit_path = Path(env["MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH"])
            audit_path.write_text(
                json.dumps(
                    {
                        "reason_code": "gateway_runtime_bootstrap",
                        "hooks_enabled": True,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "direct-default"
            with patch.object(module, "run_command", side_effect=fake_run):
                result = module.collect_direct_result(work_dir, 10)

            self.assertEqual("PASS", result["result"])
            self.assertEqual("runtime_bootstrap_seen", result["reason"])

    def test_direct_loader_only_probe_requires_disabled_hooks_bootstrap(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")

        def fake_run(command, *, cwd, env, timeout):
            sidecar = Path(cwd) / "gateway-core.config.json"
            self.assertEqual({"hooks": {"enabled": False}}, json.loads(sidecar.read_text()))
            self.assertEqual(
                str(sidecar.resolve()), env["MY_OPENCODE_GATEWAY_CONFIG_PATH"]
            )
            audit_path = Path(env["MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH"])
            audit_path.write_text(
                json.dumps(
                    {
                        "reason_code": "gateway_runtime_bootstrap",
                        "sidecar_loaded": True,
                        "sidecar_path": str(sidecar.resolve()),
                        "hooks_enabled": True,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "direct-loader-only"
            with patch.object(module, "run_command", side_effect=fake_run):
                result = module.collect_direct_result(work_dir, 10, loader_only=True)

            self.assertEqual("FAIL", result["result"])
            self.assertEqual(
                "runtime_bootstrap_hooks_not_disabled", result["reason"]
            )

    def test_direct_loader_only_probe_requires_explicit_sidecar_load(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")

        def fake_run(command, *, cwd, env, timeout):
            audit_path = Path(env["MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH"])
            audit_path.write_text(
                json.dumps(
                    {
                        "reason_code": "gateway_runtime_bootstrap",
                        "sidecar_loaded": False,
                        "sidecar_path": env["MY_OPENCODE_GATEWAY_CONFIG_PATH"],
                        "hooks_enabled": False,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "direct-loader-only"
            with patch.object(module, "run_command", side_effect=fake_run):
                result = module.collect_direct_result(work_dir, 10, loader_only=True)

            self.assertEqual("FAIL", result["result"])
            self.assertEqual(
                "runtime_bootstrap_config_not_loaded", result["reason"]
            )

    def test_tuple_probe_retains_only_sanitized_evidence_and_cleans_files(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        sentinel = "WAVE3_PRIVATE_PLUGIN_OPTION"

        def fake_run(command, *, cwd, env, timeout):
            audit_path = Path(env["MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH"])
            self.assertEqual(0o700, stat.S_IMODE(audit_path.parent.stat().st_mode))
            audit_path.write_text(
                json.dumps(
                    {
                        "reason_code": "gateway_runtime_bootstrap",
                        "hooks_enabled": False,
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, sentinel, "")

        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "tuple-probe"
            with patch.object(module, "run_command", side_effect=fake_run):
                result = module.collect_tuple_result(work_dir, 10)
            self.assertFalse(work_dir.exists())
            self.assertEqual("PASS", result["result"])
            self.assertEqual(0, result["shim_count"])
            self.assertTrue(result["raw_option_echo_seen"])
            self.assertTrue(result["audit_sanitized"])
            retained = json.dumps(result)
            self.assertNotIn(sentinel, retained)
            self.assertNotIn(str(work_dir), retained)

    def test_contract_probe_is_sanitized_bounded_and_cleans_outer_root(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        sentinel = "WAVE4_CONTRACT_PRIVATE_SENTINEL"
        both_probes_started = threading.Barrier(2)

        def fake_run(command, *, cwd, env, timeout):
            self.assertEqual(timeout, 45)
            both_probes_started.wait(timeout=5)
            direct_shim = Path(cwd) / "gateway-core.js"
            if direct_shim.exists():
                sidecar = Path(cwd) / "gateway-core.config.json"
                self.assertEqual(
                    {"hooks": {"enabled": False}},
                    json.loads(sidecar.read_text(encoding="utf-8")),
                )
                self.assertEqual(
                    str(sidecar.resolve()), env["MY_OPENCODE_GATEWAY_CONFIG_PATH"]
                )
            audit_path = Path(env["MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH"])
            self.assertEqual(0o700, stat.S_IMODE(audit_path.parent.stat().st_mode))
            event = {
                "reason_code": "gateway_runtime_bootstrap",
                "hooks_enabled": False,
            }
            if direct_shim.exists():
                event.update(
                    {
                        "sidecar_loaded": True,
                        "sidecar_path": env["MY_OPENCODE_GATEWAY_CONFIG_PATH"],
                    }
                )
            audit_path.write_text(
                json.dumps(event) + "\n",
                encoding="utf-8",
            )
            return subprocess.CompletedProcess(command, 0, sentinel, "")

        with tempfile.TemporaryDirectory() as tmp:
            outer_root = Path(tmp) / "contract-root"
            runtime_root = Path(tmp) / "runtime-root-must-not-exist"
            with (
                patch.object(module.tempfile, "mkdtemp", return_value=str(outer_root)),
                patch.object(module, "RUNTIME_ROOT", runtime_root),
                patch.object(module, "run_command", side_effect=fake_run),
            ):
                results = module.collect_contract_results(45, 100)

            self.assertFalse(outer_root.exists())
            self.assertFalse(runtime_root.exists())
            self.assertEqual(["direct", "tuple"], [item["mode"] for item in results])
            self.assertTrue(all(item["result"] == "PASS" for item in results))
            self.assertTrue(all(item["artifacts_cleaned"] for item in results))
            retained = json.dumps(results)
            self.assertNotIn(sentinel, retained)
            self.assertNotIn(str(outer_root), retained)
            self.assertNotIn("plugin_spec", retained)
            self.assertNotIn("stdout", retained)
            self.assertNotIn("stderr", retained)

    def test_contract_probe_enforces_shared_aggregate_deadline(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        with tempfile.TemporaryDirectory() as tmp:
            outer_root = Path(tmp) / "contract-timeout"
            with (
                patch.object(module.tempfile, "mkdtemp", return_value=str(outer_root)),
                patch.object(module.time, "monotonic", side_effect=[0.0, 101.0]),
                patch.object(module, "collect_direct_result") as direct,
                patch.object(module, "collect_tuple_result") as tuple_probe,
            ):
                results = module.collect_contract_results(45, 100)

            direct.assert_not_called()
            tuple_probe.assert_not_called()
            self.assertFalse(outer_root.exists())
            self.assertEqual(2, len(results))
            self.assertTrue(all(item["result"] == "FAIL" for item in results))
            self.assertTrue(
                all(item["reason"] == "contract_aggregate_timeout" for item in results)
            )

    def test_contract_probes_share_remaining_aggregate_budget(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        with tempfile.TemporaryDirectory() as tmp:
            outer_root = Path(tmp) / "contract-budget"
            with (
                patch.object(module.tempfile, "mkdtemp", return_value=str(outer_root)),
                patch.object(module.time, "monotonic", side_effect=[0.0, 80.0]),
                patch.object(
                    module, "collect_direct_result", return_value={"result": "PASS"}
                ) as direct,
                patch.object(
                    module, "collect_tuple_result", return_value={"result": "PASS"}
                ) as tuple_probe,
            ):
                results = module.collect_contract_results(45, 100)

            self.assertFalse(outer_root.exists())
            self.assertEqual(2, len(results))
            self.assertEqual(20, direct.call_args.args[1])
            self.assertEqual(20, tuple_probe.call_args.args[1])

    def test_private_probe_directory_rejects_permissive_parent(self) -> None:
        module = importlib.import_module("gateway_local_plugin_runtime_smoke")
        with tempfile.TemporaryDirectory() as tmp:
            work_dir = Path(tmp) / "permissive"
            work_dir.mkdir(mode=0o755)
            work_dir.chmod(0o755)

            with self.assertRaisesRegex(PermissionError, "owner-only"):
                module.ensure_private_directory(work_dir)

    def test_secret_smoke_hardens_owned_output_and_rejects_symlinks(self) -> None:
        module = importlib.import_module("gateway_secret_redaction_live_smoke")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "output"
            output.mkdir(mode=0o755)
            output.chmod(0o755)

            module.prepare_private_output_dir(output)

            self.assertEqual(0o700, stat.S_IMODE(output.stat().st_mode))
            linked = root / "linked"
            linked.symlink_to(output, target_is_directory=True)
            with self.assertRaisesRegex(PermissionError, "must not be a symlink"):
                module.prepare_private_output_dir(linked)


if __name__ == "__main__":
    unittest.main()
