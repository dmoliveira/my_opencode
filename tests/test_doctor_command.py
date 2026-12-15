from __future__ import annotations

import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import doctor_command  # type: ignore
import gateway_command  # type: ignore


class DoctorCommandTest(unittest.TestCase):
    def test_ops_brief_keeps_handoff_and_failure_without_release_history(self) -> None:
        delivery = {"status": "handoff-pending", "issue_id": "item-4"}
        context = {"base_tag": "v1", "head": "HEAD", "entry_count": 1}
        reports = {
            "delivery_command.py": {"result": "PASS", "latest_run": delivery},
            "ship_command.py": {
                "result": "PASS",
                "latest_delivery": {"handoff_to": "human:reviewer"},
                "release_context": {
                    **context,
                    "entries": ["draft entry"],
                    "milestone_context": {"sources": ["draft source"]},
                },
            },
            "release_train_command.py": {
                "result": "FAIL",
                "reason_code": "invalid_plan",
                "problems": ["invalid plan"],
            },
            "hotfix_command.py": {"result": "PASS", "warnings": ["missing link"]},
        }

        def child(command: list[str], **kwargs: object) -> subprocess.CompletedProcess:
            report = reports[Path(command[1]).name]
            return subprocess.CompletedProcess(command, 0, json.dumps(report), "debug logs")

        output = StringIO()
        with (
            patch.object(doctor_command.subprocess, "run", side_effect=child) as run,
            redirect_stdout(output),
        ):
            code = doctor_command.main(["run", "--profile", "ops", "--json", "--brief"])
        self.assertEqual(1, code)
        self.assertEqual(4, run.call_count)
        data = json.loads(output.getvalue())
        self.assertEqual("FAIL", data["result"])
        self.assertEqual(["release-train: invalid plan"], data["problems"])
        self.assertEqual(["hotfix: missing link"], data["warnings"])
        checks = {item["name"]: item for item in data["checks"]}
        self.assertEqual("invalid_plan", checks["release-train"]["reason_code"])
        self.assertEqual(0, checks["release-train"]["exit_code"])
        self.assertEqual("FAIL", checks["release-train"]["normalized_result"])
        ops = data["ops_readiness"]
        self.assertEqual(["release-train"], ops["failing"])
        self.assertEqual(delivery, ops["latest"]["delivery"])
        ship = ops["latest"]["ship"]
        self.assertEqual("human:reviewer", ship["latest_delivery"]["handoff_to"])
        self.assertEqual(context, ship["release_context"])
        for check in checks.values():
            self.assertTrue({"stdout", "stderr", "report"}.isdisjoint(check))

    def test_brief_preserves_skip_timeout_and_parse_errors(self) -> None:
        responses = [
            subprocess.CompletedProcess(
                [], 1, '{"result":"FAIL","reason_code":"resume_disabled"}', ""
            ),
            subprocess.TimeoutExpired([], 30, output="partial"),
            subprocess.CompletedProcess([], 0, "not json", ""),
        ]
        with patch.object(doctor_command.subprocess, "run", side_effect=responses):
            items = [
                doctor_command.run_check({"name": name, "kind": "doctor-json", "command": []})
                for name in ("resume", "delivery", "ship")
            ]
        brief = doctor_command.summarize(items, brief=True)
        detailed = doctor_command.summarize(items)
        self.assertEqual(2, brief["failed_count"])
        self.assertEqual(brief["ops_readiness"], detailed["ops_readiness"])
        skipped, timeout, malformed = brief["checks"]
        self.assertEqual("SKIP", skipped["normalized_result"])
        self.assertEqual("FAIL", skipped["raw_report_result"])
        self.assertEqual("resume runtime disabled", skipped["skip_reason"])
        self.assertTrue(timeout["timeout"])
        self.assertEqual(30, timeout["timeout_seconds"])
        self.assertIn("parse_error", malformed)
        self.assertEqual("not json", detailed["checks"][-1]["stdout"])

    def test_brief_requires_json_before_any_checks_run(self) -> None:
        with patch.object(doctor_command, "run_check") as run, redirect_stdout(StringIO()):
            self.assertEqual(2, doctor_command.main(["run", "--brief"]))
        run.assert_not_called()

    def test_gateway_doctor_timeout_allows_smoke_wrapper_to_finish(self) -> None:
        gateway_check = next(
            entry for entry in doctor_command.CHECKS if entry["name"] == "gateway"
        )

        smoke_wrapper_timeout = max(
            120,
            gateway_command.DEFAULT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS + 30,
        )
        contract_wrapper_timeout = max(
            120,
            gateway_command.CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS + 30,
            gateway_command.CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_AGGREGATE_TIMEOUT_SECONDS
            + 30,
        )
        self.assertGreaterEqual(
            gateway_check["timeout_seconds"],
            max(smoke_wrapper_timeout, contract_wrapper_timeout) + 30,
        )

    def test_gateway_contract_smoke_is_opt_in_for_doctor_profile(self) -> None:
        normal_gateway_check = next(
            entry
            for entry in doctor_command.profile_entries("full")
            if entry["name"] == "gateway"
        )
        contract_gateway_check = next(
            entry
            for entry in doctor_command.profile_entries(
                "full", gateway_contract_smoke=True
            )
            if entry["name"] == "gateway"
        )
        normal_mcp_check = next(
            entry
            for entry in doctor_command.profile_entries("full")
            if entry["name"] == "mcp"
        )
        contract_mcp_check = next(
            entry
            for entry in doctor_command.profile_entries(
                "full", gateway_contract_smoke=True
            )
            if entry["name"] == "mcp"
        )

        self.assertNotIn("--deep", normal_gateway_check["command"])
        self.assertEqual(
            [*normal_gateway_check["command"], "--deep"],
            contract_gateway_check["command"],
        )
        self.assertEqual(normal_mcp_check, contract_mcp_check)
        self.assertNotIn(
            "gateway",
            {
                entry["name"]
                for entry in doctor_command.profile_entries(
                    "core", gateway_contract_smoke=True
                )
            },
        )

    def test_gateway_contract_smoke_flag_is_parsed_by_doctor_run(self) -> None:
        with (
            patch.object(doctor_command, "profile_entries", return_value=[]) as entries,
            patch.object(doctor_command, "summarize", return_value={}),
            patch.object(doctor_command, "print_human", return_value=0),
        ):
            result = doctor_command.command_run(["--gateway-contract-smoke"])

        self.assertEqual(0, result)
        entries.assert_called_once_with("full", gateway_contract_smoke=True)


if __name__ == "__main__":
    unittest.main()
