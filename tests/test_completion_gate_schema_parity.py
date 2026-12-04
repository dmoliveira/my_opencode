from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import completion_gates


FIXTURE = REPO_ROOT / "tests" / "fixtures" / "completion_gates_parity.json"


class CompletionGateSchemaParityTest(unittest.TestCase):
    def test_python_matches_shared_fixture(self) -> None:
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        for case in payload["normalize"]:
            with self.subTest(case=case["name"]):
                actual = completion_gates.normalize_completion_gates(
                    case["raw"],
                    fallback_markers=case["fallback_markers"],
                )
                self.assertEqual(case["expect"], actual)
        for case in payload["evaluate"]:
            with self.subTest(case=case["name"]):
                actual = completion_gates.evaluate_completion_gates(
                    case["gates"],
                    directory=Path("."),
                    completed_task_ids=case["completed_task_ids"],
                    current_owner=case["current_owner"],
                    completion_text=case["completion_text"],
                    snapshot=case["snapshot"],
                )
                self.assertEqual(case["expect_result"], actual["result"])
                self.assertEqual(case["expect_blockers"], actual["blockers"])
                self.assertEqual(case["gates"].get("allow_bypass", False), actual["gates"]["allow_bypass"])


if __name__ == "__main__":
    unittest.main()
