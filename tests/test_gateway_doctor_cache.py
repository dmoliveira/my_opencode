from __future__ import annotations

import importlib
import json
import os
import stat
import subprocess
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in os.sys.path:
    os.sys.path.insert(0, str(SCRIPTS_DIR))


class GatewayDoctorCacheTest(unittest.TestCase):
    def _module(self):
        return importlib.import_module("gateway_runtime")

    @staticmethod
    def _live_pass() -> dict:
        return {
            "result": "PASS",
            "reason": "local_plugin_runtime_loader_ok",
            "path": "/temporary/smoke.py",
            "exit": 0,
            "results": [
                {
                    "mode": "direct",
                    "result": "PASS",
                    "run_exit": 0,
                    "audit_exists": True,
                    "bootstrap_seen": True,
                    "plugin_install_failed": False,
                    "plugin_resolve_failed": False,
                    "work_dir": "/temporary/private-work",
                    "server_log": "/temporary/private-server.log",
                }
            ],
        }

    @classmethod
    def _contract_pass(cls) -> dict:
        direct = cls._live_pass()["results"][0]
        return {
            "result": "PASS",
            "reason": "local_plugin_runtime_loader_ok",
            "exit": 0,
            "results": [direct, {**direct, "mode": "tuple"}],
        }

    def test_success_cache_is_owner_only_sanitized_and_reused(self) -> None:
        module = self._module()
        now = datetime(2026, 7, 26, 10, 0, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"HOME": tmp, "XDG_CACHE_HOME": str(Path(tmp) / "cache")},
            clear=False,
        ), patch.object(module, "_gateway_smoke_fingerprint", return_value="f" * 64), patch.object(
            module, "_gateway_smoke_cache_now", return_value=now
        ), patch.object(
            module, "_run_local_plugin_runtime_smoke_live", return_value=self._live_pass()
        ) as live:
            first = module.run_local_plugin_runtime_smoke()
            second = module.run_local_plugin_runtime_smoke()
            cache_path = module.gateway_doctor_smoke_cache_path()
            cached_payload = json.loads(cache_path.read_text(encoding="utf-8"))

            self.assertFalse(first["cached"])
            self.assertTrue(first["cache_stored"])
            self.assertTrue(second["cached"])
            self.assertEqual(1, live.call_count)
            self.assertEqual(0o600, stat.S_IMODE(cache_path.stat().st_mode))
            self.assertEqual(0o700, stat.S_IMODE(cache_path.parent.stat().st_mode))
            self.assertEqual(
                {"schema", "fingerprint", "checked_at", "result"},
                set(cached_payload),
            )
            retained = cache_path.read_text(encoding="utf-8")
            self.assertNotIn("work_dir", retained)
            self.assertNotIn("server_log", retained)
            self.assertNotIn("/temporary/", retained)
            self.assertNotIn("work_dir", json.dumps(second))

    def test_corrupt_insecure_expired_and_future_cache_entries_rerun_live(self) -> None:
        module = self._module()
        base = datetime(2026, 7, 26, 10, 0, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"HOME": tmp, "XDG_CACHE_HOME": str(Path(tmp) / "cache")},
            clear=False,
        ), patch.object(module, "_gateway_smoke_fingerprint", return_value="a" * 64), patch.object(
            module, "_run_local_plugin_runtime_smoke_live", return_value=self._live_pass()
        ) as live:
            with patch.object(module, "_gateway_smoke_cache_now", return_value=base):
                module.run_local_plugin_runtime_smoke()
            cache_path = module.gateway_doctor_smoke_cache_path()

            cache_path.write_text("{broken", encoding="utf-8")
            cache_path.chmod(0o600)
            with patch.object(module, "_gateway_smoke_cache_now", return_value=base):
                self.assertFalse(module.run_local_plugin_runtime_smoke()["cached"])

            cache_path.chmod(0o644)
            with patch.object(module, "_gateway_smoke_cache_now", return_value=base):
                self.assertFalse(module.run_local_plugin_runtime_smoke()["cached"])
            self.assertEqual(0o600, stat.S_IMODE(cache_path.stat().st_mode))

            cache_path.parent.chmod(0o755)
            with patch.object(module, "_gateway_smoke_cache_now", return_value=base):
                self.assertFalse(module.run_local_plugin_runtime_smoke()["cached"])
            self.assertEqual(0o700, stat.S_IMODE(cache_path.parent.stat().st_mode))

            with patch.object(
                module, "_gateway_smoke_cache_now", return_value=base + timedelta(seconds=900)
            ):
                self.assertFalse(module.run_local_plugin_runtime_smoke()["cached"])

            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            payload["checked_at"] = (base + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
            cache_path.write_text(json.dumps(payload), encoding="utf-8")
            cache_path.chmod(0o600)
            with patch.object(module, "_gateway_smoke_cache_now", return_value=base):
                self.assertFalse(module.run_local_plugin_runtime_smoke()["cached"])
            self.assertEqual(6, live.call_count)

    def test_fingerprint_mismatch_and_fresh_failure_invalidate_prior_pass(self) -> None:
        module = self._module()
        now = datetime(2026, 7, 26, 10, 0, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"HOME": tmp, "XDG_CACHE_HOME": str(Path(tmp) / "cache")},
            clear=False,
        ), patch.object(module, "_gateway_smoke_cache_now", return_value=now):
            with patch.object(module, "_gateway_smoke_fingerprint", return_value="a" * 64), patch.object(
                module, "_run_local_plugin_runtime_smoke_live", return_value=self._live_pass()
            ) as live:
                module.run_local_plugin_runtime_smoke()
                self.assertEqual(1, live.call_count)
            cache_path = module.gateway_doctor_smoke_cache_path()
            self.assertTrue(cache_path.exists())

            with patch.object(module, "_gateway_smoke_fingerprint", return_value="b" * 64), patch.object(
                module, "_run_local_plugin_runtime_smoke_live", return_value=self._live_pass()
            ) as live:
                mismatch = module.run_local_plugin_runtime_smoke()
                self.assertFalse(mismatch["cached"])
                self.assertEqual(1, live.call_count)

            failure = {"result": "FAIL", "reason": "smoke_failed", "results": []}
            with patch.object(module, "_gateway_smoke_fingerprint", return_value="b" * 64), patch.object(
                module, "_run_local_plugin_runtime_smoke_live", return_value=failure
            ) as live:
                fresh = module.run_local_plugin_runtime_smoke(
                    cache_policy="refresh"
                )
                self.assertEqual("FAIL", fresh["result"])
                self.assertFalse(fresh["cached"])
                self.assertEqual(1, live.call_count)
            self.assertFalse(cache_path.exists())

    def test_symlink_cache_is_neither_read_written_nor_removed(self) -> None:
        module = self._module()
        now = datetime(2026, 7, 26, 10, 0, tzinfo=UTC)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"HOME": tmp, "XDG_CACHE_HOME": str(Path(tmp) / "cache")},
            clear=False,
        ), patch.object(module, "_gateway_smoke_cache_now", return_value=now), patch.object(
            module, "_gateway_smoke_fingerprint", return_value="c" * 64
        ), patch.object(
            module, "_run_local_plugin_runtime_smoke_live", return_value=self._live_pass()
        ):
            cache_path = module.gateway_doctor_smoke_cache_path()
            cache_path.parent.mkdir(parents=True, mode=0o700)
            victim = Path(tmp) / "victim.json"
            victim.write_text("do-not-touch", encoding="utf-8")
            cache_path.symlink_to(victim)

            result = module.run_local_plugin_runtime_smoke()
            self.assertFalse(result["cached"])
            self.assertFalse(result["cache_stored"])
            self.assertTrue(cache_path.is_symlink())
            self.assertEqual("do-not-touch", victim.read_text(encoding="utf-8"))

    def test_cli_forwards_fresh_to_doctor(self) -> None:
        module = self._module()
        with patch.object(module, "command_doctor", return_value=7) as doctor:
            self.assertEqual(7, module.main(["doctor", "--fresh", "--json"]))
        doctor.assert_called_once_with(True, fresh=True, deep=False)

    def _doctor_fixture(self):
        module = self._module()
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(tmp)
        binary = root / "opencode"
        binary.touch(mode=0o700)
        self.enterContext(
            patch.dict(os.environ, HOME=tmp, XDG_CACHE_HOME=str(root / "cache"))
        )
        self.enterContext(patch.object(Path, "cwd", return_value=root))
        self.enterContext(
            patch.object(module, "load_config", return_value=({}, root / "config"))
        )
        self.enterContext(patch.object(module, "process_pressure", return_value={}))
        self.enterContext(
            patch.object(module, "runtime_session_health_summary", return_value={})
        )
        self.enterContext(
            patch.object(module, "_gateway_smoke_fingerprint_files", return_value=[])
        )
        self.enterContext(patch.object(module.shutil, "which", return_value=str(binary)))
        version = self.enterContext(
            patch.object(module, "probe_opencode_version", return_value="1.18.18")
        )
        live = self.enterContext(
            patch.object(
                module,
                "_run_local_plugin_runtime_smoke_live",
                return_value=self._live_pass(),
            )
        )
        emit = self.enterContext(patch.object(module, "emit"))

        def report(*, fresh=False, deep=False):
            module.command_doctor(True, fresh=fresh, deep=deep)
            return emit.call_args.args[0]

        return binary, version, live, report

    def test_deep_overlaps_isolated_probes_only_after_sampling_the_host(self) -> None:
        module = self._module()
        _, version, live, report = self._doctor_fixture()
        both = threading.Barrier(2, timeout=5)
        sampled = threading.Event()

        def pressure(config):
            self.assertFalse(version.called or live.called)
            sampled.set()
            return {"sampled": True, "opencode_process_count": 2}

        def probe():
            self.assertTrue(sampled.is_set())
            both.wait()
            return "1.18.18"

        def contract(*, mode):
            self.assertTrue(sampled.is_set())
            self.assertEqual("contract", mode)
            both.wait()
            return self._contract_pass()

        version.side_effect = probe
        live.side_effect = contract
        with (
            patch.object(module, "process_pressure", side_effect=pressure) as sampler,
            patch.object(module, "_gateway_smoke_fingerprint") as fingerprint,
        ):
            result = report(deep=True)
        sampler.assert_called_once()
        fingerprint.assert_not_called()
        version.assert_called_once()
        live.assert_called_once()
        self.assertEqual(2, result["status"]["process_pressure"]["opencode_process_count"])
        self.assertEqual(1, result["status"]["opencode_cli_major"])
        self.assertEqual("none", result["local_plugin_runtime_smoke"]["cache_policy"])

    def test_deep_includes_contract_failure_even_when_status_succeeds(self) -> None:
        _, _, live, report = self._doctor_fixture()
        failure = self._contract_pass()
        failure.update(result="FAIL", reason="smoke_timeout", exit=124)
        failure["results"][1]["result"] = "FAIL"
        live.return_value = failure
        result = report(deep=True)
        self.assertEqual("PASS", result["status"]["result"])
        self.assertEqual("FAIL", result["result"])
        smoke = result["local_plugin_runtime_smoke"]
        self.assertEqual(124, smoke["exit"])
        self.assertFalse(smoke["cached"] or smoke["cache_stored"])
        self.assertEqual(["PASS", "FAIL"], [item["result"] for item in smoke["results"]])

    def test_doctor_samples_version_once_per_report_including_cache_hits(self) -> None:
        _, version, live, report = self._doctor_fixture()
        for index, (fresh, text, major, cached) in enumerate(
            [
                (False, "1.18.18", 1, False),
                (False, "1.18.18", 1, True),
                (True, "1.18.18", 1, False),
                (False, "opencode v2.5.1", 2, False),
            ],
            start=1,
        ):
            version.return_value = text
            result = report(fresh=fresh)
            self.assertEqual(index, version.call_count)
            self.assertEqual(cached, result["local_plugin_runtime_smoke"]["cached"])
            self.assertEqual(major, result["status"]["opencode_cli_major"])
        self.assertEqual(3, live.call_count)

    def test_replaced_executable_invalidates_report_sample_and_cached_success(self) -> None:
        binary, probe, live, report = self._doctor_fixture()
        binary.write_bytes(b"old")
        first = report()["local_plugin_runtime_smoke"]

        def replace_after_status():
            replacement = binary.with_name("replacement")
            replacement.write_bytes(b"new")
            stamp = binary.stat().st_mtime_ns
            os.utime(replacement, ns=(stamp, stamp))
            replacement.replace(binary)
            return {}

        with patch.object(
            self._module(),
            "runtime_session_health_summary",
            side_effect=replace_after_status,
        ):
            second = report()["local_plugin_runtime_smoke"]
        self.assertNotEqual(first["cache_fingerprint"], second["cache_fingerprint"])
        self.assertFalse(second["cached"])
        self.assertEqual(3, probe.call_count)
        self.assertEqual(2, live.call_count)

    @unittest.skipUnless(os.name == "posix", "requires a symlinked executable")
    def test_fingerprint_probes_the_loader_alias_and_retries_unknown_version(self) -> None:
        alias, probe, _, report = self._doctor_fixture()
        target = alias.rename(alias.with_name("wrapper"))
        alias.symlink_to(target)
        probe.side_effect = ["?", "1.18.18"]
        result = report()
        self.assertIsNone(result["status"]["opencode_cli_major"])
        self.assertTrue(result["local_plugin_runtime_smoke"]["cache_stored"])
        self.assertEqual([(str(alias),)] * 2, [c.args for c in probe.call_args_list])

    def test_deep_cache_policy_never_reads_writes_or_invalidates_direct_cache(self) -> None:
        module = self._module()
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ,
            {"HOME": tmp, "XDG_CACHE_HOME": str(Path(tmp) / "cache")},
            clear=False,
        ):
            cache_path = module.gateway_doctor_smoke_cache_path()
            cache_path.parent.mkdir(parents=True, mode=0o700)
            cache_path.write_text("direct-cache-sentinel", encoding="utf-8")
            cache_path.chmod(0o600)
            with patch.object(
                module,
                "_run_local_plugin_runtime_smoke_live",
                return_value=self._contract_pass(),
            ) as live:
                result = module.run_local_plugin_runtime_smoke(
                    cache_policy="none", mode="contract"
                )
            self.assertEqual("PASS", result["result"])
            self.assertEqual("none", result["cache_policy"])
            self.assertEqual("direct-cache-sentinel", cache_path.read_text())
            live.assert_called_once_with(mode="contract")

            cache_path.unlink()
            with patch.object(
                module,
                "_run_local_plugin_runtime_smoke_live",
                return_value={"result": "FAIL", "reason": "probe_failed"},
            ):
                result = module.run_local_plugin_runtime_smoke(
                    cache_policy="none", mode="contract"
                )
            self.assertEqual("FAIL", result["result"])
            self.assertFalse(cache_path.exists())

    def test_direct_cache_rejects_contract_or_duplicate_results(self) -> None:
        module = self._module()
        self.assertIsNone(module._cacheable_smoke_summary(self._contract_pass()))
        duplicate = self._live_pass()
        duplicate["results"].append(dict(duplicate["results"][0]))
        self.assertIsNone(module._cacheable_smoke_summary(duplicate))

    def test_launcher_and_runtime_edits_each_invalidate_a_cached_pass(self) -> None:
        module = self._module()
        read_bytes = Path.read_bytes
        for name in ("gateway_command.py", "gateway_runtime.py"):
            with (
                self.subTest(name=name),
                tempfile.TemporaryDirectory() as tmp,
                patch.dict(os.environ, HOME=tmp, XDG_CACHE_HOME=tmp),
                patch.object(module.shutil, "which", return_value=os.sys.executable),
                patch.object(module, "probe_opencode_version", return_value="1.18.18"),
                patch.object(
                    module, "_run_local_plugin_runtime_smoke_live", return_value=self._live_pass()
                ) as live,
            ):
                first = module.run_local_plugin_runtime_smoke()
                self.assertTrue(first["cache_stored"])
                self.assertTrue(module.run_local_plugin_runtime_smoke()["cached"])

                def edited(path: Path, target: Path = SCRIPTS_DIR / name) -> bytes:
                    return read_bytes(path) + (b"\n# edit" if path == target else b"")

                with patch.object(Path, "read_bytes", edited):
                    changed = module.run_local_plugin_runtime_smoke()
                self.assertFalse(changed["cached"])
                self.assertNotEqual(first["cache_fingerprint"], changed["cache_fingerprint"])
                self.assertEqual(2, live.call_count)

    def test_fingerprint_includes_bundled_gateway_default(self) -> None:
        module = self._module()
        expected = (
            module.REPO_ROOT
            / "plugin"
            / "gateway-core"
            / "config"
            / "default-gateway-core.config.json"
        )
        self.assertIn(expected, module._gateway_smoke_fingerprint_files())

    def test_live_contract_requires_exact_modes_and_projects_failure(self) -> None:
        module = self._module()
        canary = "WAVE4_RAW_SMOKE_CANARY"
        direct = self._live_pass()["results"][0]
        completed = subprocess.CompletedProcess(
            ["gateway-smoke"],
            0,
            json.dumps(
                {
                    "reason": canary,
                    "results": [
                        {
                            **direct,
                            "stdout": canary,
                            "work_dir": f"/tmp/{canary}",
                        }
                    ]
                }
            ),
            canary,
        )
        with patch.object(module.subprocess, "run", return_value=completed) as run:
            result = module._run_local_plugin_runtime_smoke_live(
                mode="contract"
            )

        self.assertEqual("FAIL", result["result"])
        self.assertEqual(["direct"], [item["mode"] for item in result["results"]])
        self.assertNotIn(canary, json.dumps(result))
        command = run.call_args.args[0]
        self.assertIn("contract", command)
        self.assertNotIn("--ephemeral", command)
        run_timeout_index = command.index("--run-timeout-seconds") + 1
        aggregate_timeout_index = command.index("--aggregate-timeout-seconds") + 1
        self.assertEqual(
            str(module.CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS),
            command[run_timeout_index],
        )
        self.assertEqual(
            str(module.CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_AGGREGATE_TIMEOUT_SECONDS),
            command[aggregate_timeout_index],
        )
        self.assertEqual(
            180, module.CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS
        )
        self.assertEqual(
            180, module.CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_AGGREGATE_TIMEOUT_SECONDS
        )
        self.assertEqual(210, run.call_args.kwargs["timeout"])

    def test_live_direct_has_cold_start_timeout_headroom(self) -> None:
        module = self._module()
        completed = subprocess.CompletedProcess(
            ["gateway-smoke"],
            0,
            json.dumps({"results": self._live_pass()["results"]}),
            "",
        )
        with patch.object(module.subprocess, "run", return_value=completed) as run:
            result = module._run_local_plugin_runtime_smoke_live(mode="direct")

        self.assertEqual("PASS", result["result"])
        command = run.call_args.args[0]
        self.assertIn("--ephemeral", command)
        timeout_index = command.index("--run-timeout-seconds") + 1
        self.assertEqual("180", command[timeout_index])
        self.assertEqual(210, run.call_args.kwargs["timeout"])

    def test_cli_forwards_deep_and_rejects_deep_fresh(self) -> None:
        module = self._module()
        with patch.object(module, "command_doctor", return_value=9) as doctor:
            self.assertEqual(9, module.main(["doctor", "--deep", "--json"]))
        doctor.assert_called_once_with(True, fresh=False, deep=True)

        with (
            patch.object(module, "command_doctor") as doctor,
            redirect_stdout(StringIO()) as output,
        ):
            self.assertEqual(2, module.main(["doctor", "--deep", "--fresh"]))
        doctor.assert_not_called()
        self.assertIn("/gateway doctor [--fresh|--deep]", output.getvalue())


if __name__ == "__main__":
    unittest.main()
