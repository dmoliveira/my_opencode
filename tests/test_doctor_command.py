from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import doctor_command  # type: ignore
import gateway_command  # type: ignore


class DoctorCommandTest(unittest.TestCase):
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
