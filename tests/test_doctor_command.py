from __future__ import annotations

import sys
import unittest
from pathlib import Path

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
        self.assertGreaterEqual(
            gateway_check["timeout_seconds"], smoke_wrapper_timeout + 30
        )


if __name__ == "__main__":
    unittest.main()
