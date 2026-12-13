"""The benchmark must compare equivalent fixtures before recommending a model."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_lean_v2 as bench


class MatchedRunTest(unittest.TestCase):
    def test_measure_counts_writes_as_input_and_keeps_first_request_separate(self):
        def step(input_tokens, read, write):
            return json.dumps({"type": "step_finish", "part": {"cost": 0, "tokens": {
                "input": input_tokens, "cache": {"read": read, "write": write}, "output": 4, "reasoning": 3,
            }}})

        events = "\n".join([step(80, 100, 20), step(50, 200, 0), step(20, 250, 10)])
        with patch.object(bench.subprocess, "run") as cli:
            cli.return_value.stdout = events
            result, _, _ = bench.measure("refs", Path.cwd(), Path.cwd(), "fixture", "read")
        self.assertEqual(result["turns"], 3)
        self.assertEqual(result["initial_prompt_tokens"], 200)
        self.assertEqual(result["initial_cached_prompt_tokens"], 100)
        self.assertEqual(result["prompt_tokens"], 730)
        self.assertEqual(result["cached_prompt_tokens"], 550)
        self.assertEqual(result["session_prompts"], [[[200, 100], [250, 200], [280, 250]]])
        self.assertEqual(result["completion_tokens"], 21)

    def setUp(self):
        # Offline tests must also work in shallow clones and source archives.
        fixtures = {"changes_command.py": b"def command_explain():\n    run(check=False)\n"
                    b"    # --base main --head HEAD\n"}
        files = patch.object(bench, "fixture_files", return_value=fixtures)
        files.start()
        self.addCleanup(files.stop)

    def test_model_comparison_isolates_arms_and_catches_unrelated_edits(self):
        calls = []

        def simulate(task, project, home, model, prompt):
            config = json.loads((home / ".config/opencode/opencode.json").read_text())
            source = project / "scripts/changes_command.py"
            calls.append((task, model, config, source.read_bytes(), prompt, home, project))
            residue = home / "previous-run"
            self.assertFalse(residue.exists())
            residue.touch()
            if task == "bug":
                source.write_text(source.read_text().replace("check=True", "check=False", 1))
                if model == "first":
                    (project / "other").write_text("unrelated")
            return {"task_id": task}, " ".join(bench.LOOKUPS["refs"][1]), []

        with patch.object(bench, "measure", simulate):
            result = bench.compare(["bug", "refs"], "first", "second", "unused")
        self.assertEqual([c[1] for c in calls], ["first", "second", "second", "first"])
        for a, b in ((0, 1), (2, 3)):
            self.assertEqual(calls[a][2:], calls[b][2:])
        self.assertNotEqual(calls[0][5], calls[2][5])
        self.assertFalse(any(c[5].exists() for c in calls))
        self.assertNotIn("edit", [p["action"] for p in calls[2][2]["permissions"]])
        self.assertFalse(result["baseline"][0]["passed"])
        self.assertTrue(all(r["passed"] for r in result["candidate"]))

    def test_stale_rubric_stops_before_any_model_calls(self):
        bad = {"refs": ("question", ("changes_command.py", "NONEXISTENT_SYMBOL"))}
        with patch.dict(bench.LOOKUPS, bad), patch.object(bench, "measure") as model:
            with self.assertRaisesRegex(ValueError, "fixture"):
                bench.compare(["bug", "refs"], "a", "b", "unused")
            model.assert_not_called()

    def test_reverse_order_keeps_report_labels_and_task_order(self):
        with patch.object(bench, "measure", side_effect=lambda task, project, home, model, prompt:
                          ({"task_id": task, "model": model}, "", [])) as model:
            result = bench.compare(["refs", "bug"], "base", "new", "unused", candidate_first=True)
        self.assertEqual([call.args[3] for call in model.call_args_list], ["new", "base", "base", "new"])
        for arm, name in (("baseline", "base"), ("candidate", "new")):
            self.assertEqual([(r["task_id"], r["model"]) for r in result[arm]], [("refs", name), ("bug", name)])

    def test_both_orders_use_the_same_paths_but_never_reuse_runtime_state(self):
        visits = []

        def simulate(task, project, home, model, prompt):
            visits.append((model, project, home, prompt))
            marker = home / "residue"
            self.assertFalse(marker.exists())
            marker.touch()
            return {"task_id": task, "model": model}, " ".join(bench.LOOKUPS[task][1]), []

        with patch.object(bench, "measure", simulate):
            report = bench.compare(["refs"], "old", "new", "unused", candidate_first=True, both_orders=True)
        self.assertEqual([item[0] for item in visits], ["new", "old", "old", "new"])
        self.assertEqual(len({item[1:] for item in visits}), 1)
        self.assertFalse(visits[0][2].exists())
        for arm, model in (("baseline", "old"), ("candidate", "new")):
            self.assertEqual([item["task_id"] for item in report[arm]], ["refs:candidate-first", "refs:baseline-first"])
            self.assertTrue(all(item["model"] == model and item["passed"] for item in report[arm]))
