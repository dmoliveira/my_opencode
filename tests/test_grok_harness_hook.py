from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import grok_harness_hook as hook


class GrokHarnessHookTest(unittest.TestCase):
    def test_session_start_reminder_stays_metadata_only(self) -> None:
        reply = hook._reply(
            {
                "hook_event_name": "SessionStart",
                "workspaceRoot": str(REPO_ROOT),
                "prompt": "do not copy this",
            }
        )
        encoded = json.dumps(reply)
        self.assertIn("oc current", encoded)
        self.assertNotIn("do not copy this", encoded)

    def test_trace_selection_skips_reads_and_arguments(self) -> None:
        self.assertFalse(hook._should_trace("PreToolUse", "read_file"))
        self.assertTrue(hook._should_trace("PreToolUse", "run_terminal_command"))
        self.assertTrue(hook._should_trace("SessionEnd", ""))
        self.assertEqual(hook._tool_name({"toolInput": {"command": "rm -rf /"}}), "")


if __name__ == "__main__":
    unittest.main()
