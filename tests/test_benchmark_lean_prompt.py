"""Exercise the two native loopback probes without a provider or installed CLI."""

import json
import sys
import tempfile
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_lean_prompt as bench


class PromptReplayTests(unittest.TestCase):
    def test_rejects_repeated_keys_null_omission_body_drift_and_lost_override(self):
        def simulate(home, project, state):
            config = json.loads((home / ".config/opencode/opencode.json").read_bytes())
            provider = config["providers"]["capture"]
            endpoint = urlsplit(provider["settings"]["baseURL"])
            self.assertEqual(endpoint.hostname, "127.0.0.1")
            self.assertEqual(provider["settings"]["transport"], "http")
            request = {"input": ["PRIVATE"], "tools": ["read", "list"]}
            if state.name in ("1", "4", "5"):
                request["prompt_cache_key"] = "PRIVATE"
            elif state.name == "2":
                request["prompt_cache_key"] = None
            else:
                request["tools"].reverse()
            conn = HTTPConnection("127.0.0.1", endpoint.port, timeout=3)
            try:
                conn.request("POST", "/v1/responses", json.dumps(request))
                self.assertIn(b"response.completed", conn.getresponse().read())
            finally:
                conn.close()
            return b'{"type":"step_finish"}\n'

        with tempfile.TemporaryDirectory() as tmp, patch.object(bench, "run", simulate):
            result = bench.replay_keys(Path(tmp))
        self.assertEqual(result.pop("requests"), 5)
        self.assertFalse(any(result.values()))
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_chat_probe_tracks_schema_order_even_with_unchanged_tool_count(self):
        snapshots = []
        request = {"messages": [{"role": "developer", "content": "first skill"},
                                {"role": "user", "content": "second skill"}],
                   "tools": [{"name": "read"}, {"name": "list"}]}
        for _ in range(2):
            response = bench.chat_response(request, ["first skill", "second skill"], snapshots)
            self.assertIn(b"data: [DONE]", response)
            request["tools"].reverse()
        self.assertEqual(snapshots[0].visible, 1)
        self.assertEqual(snapshots[0].system_digest, snapshots[1].system_digest)
        self.assertNotEqual(snapshots[0].tool_digest, snapshots[1].tool_digest)
