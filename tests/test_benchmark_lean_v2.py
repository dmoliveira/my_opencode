"""The benchmark must compare equivalent fixtures before recommending a model."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_lean_v2 as bench


class MatchedRunTest(unittest.TestCase):
    def test_inline_delivery_uses_only_the_fixture_and_keeps_the_record_out_of_argv(self):
        event = {"type": "step_finish", "part": {"cost": 0, "tokens": {
            "input": 100, "cache": {"read": 0, "write": 0}, "output": 4, "reasoning": 0,
        }}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(bench.subprocess, "run") as cli:
            project = Path(tmp)
            record = "checks: $HOME — 12 passed\nremaining: verify `literal`\n"
            (project / "evidence.txt").write_text(record, encoding="utf-8")
            cli.return_value.stdout = json.dumps(event)
            for via in ("file", "stdin", None):
                row, _, _ = bench.measure("handoff", project, project, "fixture", "Summarize", evidence_via=via)
                args, kwargs = cli.call_args
                self.assertNotIn("$HOME", str(args))
                self.assertNotIn("$HOME", str(row))
                self.assertEqual(args[0][args[0].index("--agent") + 1], "build")
                self.assertEqual(args[0].count("--file"), int(via == "file"))
                if via == "file":
                    self.assertEqual(args[0][args[0].index("--file") + 1], "evidence.txt")
                self.assertEqual(kwargs["input"], record if via == "stdin" else None)
                if via != "stdin":
                    self.assertEqual(kwargs["stdin"], bench.subprocess.DEVNULL)
            with self.assertRaisesRegex(ValueError, "single message"):
                bench.measure_turns("handoff", project, project, "fixture", ("one", "two"), evidence_via="file")
            self.assertEqual(cli.call_count, 3)

    def test_record_attachments_are_ordered_distinct_fixtures_only(self):
        self.assertEqual(bench.attachment_args(("record-3.txt", "record-1.txt")),
                         ["--file", "record-3.txt", "--file", "record-1.txt"])
        with patch.object(bench.subprocess, "run") as cli:
            for via in ((), ("record-1.txt",) * 2, ("../record-1.txt",), ("--title",), ("other.txt",)):
                with self.assertRaisesRegex(ValueError, "distinct handoff"):
                    bench.measure("reader-batch", Path.cwd(), Path.cwd(), "fixture", "Facts", evidence_via=via)
            cli.assert_not_called()

    def test_continuation_uses_its_own_session_and_counts_the_new_turn_once(self):
        def response(session, inputs):
            events = [{"type": "step_finish", "sessionID": session, "part": {"cost": 0, "tokens": {
                "input": size, "cache": {"read": read, "write": 0}, "output": 4, "reasoning": 2,
            }}} for size, read in inputs]
            return SimpleNamespace(stdout="\n".join(map(json.dumps, events)))

        fixture = "ses_fixture"
        first = response(fixture, [(1000, 0), (600, 950)])
        last = response(fixture, [(1200, 100)])
        args = ("continue", Path.cwd(), Path.cwd(), "fixture", ("first", "second"))
        with patch.object(bench.subprocess, "run", side_effect=[first, last]) as cli:
            row, _, _ = bench.measure_turns(*args)
        create, resume = (call.args[0] for call in cli.call_args_list)
        self.assertIn("--archived", create)
        self.assertEqual(resume[resume.index("--session") + 1], fixture)
        self.assertNotIn("--continue", resume)
        self.assertNotIn(fixture, str(row))
        self.assertEqual(row["user_turn_steps"], [2, 1])
        self.assertEqual(row["session_prompts"], [[[1000, 0], [1550, 950], [1300, 100]]])
        self.assertEqual(row["initial_prompt_tokens"], 1000)
        self.assertEqual(row["prompt_tokens"], 3850)
        self.assertEqual(row["completion_tokens"], 18)
        with (patch.object(bench.subprocess, "run", side_effect=[first, response("ses_other", [(200, 0)])]),
              self.assertRaisesRegex(RuntimeError, "inconsistent session")):
            bench.measure_turns(*args)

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
