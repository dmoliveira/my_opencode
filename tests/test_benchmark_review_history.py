"""Exercise historical review isolation and grading without credentials or models."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_review_history as history
from benchmark_lean_flow import git


class HistoricalReviewTests(unittest.TestCase):
    def test_additional_cases_require_explicit_selection_before_spending_reviews(self):
        for args, expected in [([], [832, 874, 860, 834, 861, 868]), (["--case", "575", "--case", "540"], [575, 540])]:
            argv = ["benchmark_review_history.py", "compare", "--model", "demo/mock", "--out", "unused", *args]
            with patch.object(sys, "argv", argv), patch.object(history, "collect") as collect, patch("builtins.print"):
                history.main()
            self.assertEqual([c.pr for c in collect.call_args.args[0]], expected)

    def test_snapshot_excludes_the_fix_runtime_config_and_untracked_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source, target = root / "source", root / "fixture"
            source.mkdir()
            git(source, "init", "-q", "-b", "main")
            (source / "opencode.json").write_text("do not load")
            (source / "AGENTS.md").write_text("not our rubric")
            (source / "scripts").mkdir()
            script = source / "scripts/limits.py"
            script.write_text("LIMIT = 10\n")
            git(source, "add", "--", ".")
            git(source, "commit", "-qm", "base")
            script.write_text("LIMIT = 11\n")
            git(source, "commit", "-qam", "change")
            revision = git(source, "rev-parse", "HEAD").decode().strip()
            script.write_text("LIMIT = 10\n")
            git(source, "commit", "-qam", "fix")
            fix = git(source, "rev-parse", "HEAD").decode().strip()
            self.assertEqual(history.leads(source, [fix]), [f"{fix[:10]} prior={revision[:10]} comparison=-"])
            (source / "scripts/answers.py").write_text("labels")
            history.snapshot(source, target, revision)
            self.assertEqual((target / "scripts/limits.py").read_text(), "LIMIT = 11\n")
            self.assertEqual(git(target, "remote"), b"")
            for path in ("AGENTS.md", "opencode.json", "scripts/answers.py"):
                self.assertFalse((target / path).exists())
            with self.assertRaises(subprocess.CalledProcessError):
                git(target, "cat-file", "-e", fix)
            self.assertIn(b"-LIMIT = 10", git(target, "diff", "HEAD^1", "HEAD", "--"))

    def test_discovery_skips_unusable_owners_and_comparisons(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            git(source, "init", "-q", "-b", "main")
            (source / "scripts").mkdir()
            script = source / "scripts/limits.py"

            def commit(value, subject="change"):
                script.write_text(f"LIMIT = {value}\n")
                git(source, "add", "--", ".")
                git(source, "commit", "-qm", subject)
                return git(source, "rev-parse", "HEAD").decode().strip()

            root = commit(0)
            control = commit(1)
            (source / "opencode.json").write_text("{}")
            blocked = commit(2)
            first_fix = commit(1, "fix invalid change")
            owner = commit(3)
            fix = commit(1, "limits\u2028fix upper bound")
            with patch.object(history, "ROOT", source), patch("builtins.print") as output:
                history.discover()
            output.assert_called_with(f"{fix[:10]} prior={owner[:10]} comparison={control[:10]}")
            with patch.object(history, "CASES", (history.Case(1, owner),)):
                self.assertEqual(history.leads(source, [fix, first_fix]), [])

            link = source / "scripts/alias.py"
            link.symlink_to(script.name)
            linked = commit(4)
            link.unlink()
            deleted = commit(5)
            (source / "scripts/credentials.py").touch()
            sensitive = commit(6)
            changes = {root, owner, control, blocked, linked, deleted, sensitive}
            ready = history.replayable(source, "--no-walk=unsorted", *changes, "--")
            self.assertEqual(set(ready), {owner, control})

    def test_score_the_child_and_charge_both_sessions_once(self):
        case = history.CASES[0]
        step = {"agent": "reviewer", "finish": "tool-calls", "cost": 0,
                "tokens": {"input": 11, "cache": {"read": 20, "write": 3}, "output": 2, "reasoning": 1}}
        state = {"input": {"command": history.HELPER}, "status": "completed",
                 "content": [{"type": "text", "text": case.revision + ": patch"}]}
        tool = {"type": "tool", "name": "shell", "state": state}
        read = {"type": "tool", "name": "read", "state": {
            "status": "completed", "content": [{"type": "text", "text": case.marker}]}}
        final = dict(step, finish="stop", content=[{"type": "text", "text": "Specific defect"}])
        parent = [dict(final, agent="handoff-reader", content=[{"type": "text", "text": "No findings"}])]
        review = [dict(step, content=[tool, read]), final]
        row, answer = history.observation(case, "demo/mock", 1.25, review, parent)
        self.assertEqual(answer, "Specific defect")
        self.assertTrue(row["visible"])
        self.assertEqual((row["turns"], row["tools"], row["elapsed_seconds"]), (3, ["shell", "read"], 1.25))
        self.assertEqual((row["prompt_tokens"], row["cached_prompt_tokens"], row["completion_tokens"]), (102, 60, 9))
        self.assertEqual(row["session_prompts"], [[[34, 20], [34, 20]], [[34, 20]]])
        self.assertNotIn(case.marker, str(row))
        denied = {"type": "tool", "name": "shell", "state": {
            "status": "error", "input": {"command": "PRIVATE"}, "error": "PRIVATE"}}
        review[0]["content"].append(denied)
        mixed, _ = history.observation(case, "demo/mock", 1, review, parent)
        self.assertEqual((mixed["failed_tools"], mixed["failed_only_turns"]), (1, 0))
        review.insert(1, dict(step, content=[denied, dict(denied, name="read")]))
        failed, _ = history.observation(case, "demo/mock", 1, review, parent)
        self.assertEqual((failed["failed_tools"], failed["failed_only_turns"]), (3, 1))
        self.assertEqual(failed["tools"], ["shell", "read", "shell", "shell", "read"])
        self.assertNotIn("PRIVATE", str(failed))
        report = history.summarize([dict(r, passed=False) for r in (mixed, failed)])
        self.assertEqual(report["failed_by_tool"], {"shell": 3, "read": 1})
        self.assertEqual(report["failed_only_turns"], 1)
        state["content"][0]["text"] = "Review unavailable"
        with self.assertRaisesRegex(RuntimeError, "revision"):
            history.observation(case, "demo/mock", 1, review, parent)

    def test_blind_grading_requires_complete_matched_trials_and_keeps_answers_private(self):
        cases = history.CASES[:2]
        calls = []

        def snapshot(source, project, revision):
            project.mkdir()

        def trial(case, model, root, candidate):
            self.assertFalse((root / "prior").exists())
            (root / "prior").touch()
            calls.append((case.pr, candidate))
            row = {"model": model, "turns": 3, "prompt_tokens": 120, "cached_prompt_tokens": 50, "failed_tools": 0}
            if case.marker:
                row["visible"] = candidate
            return row, "PRIVATE"

        with tempfile.TemporaryDirectory() as tmp, patch.object(history, "snapshot", snapshot), \
                patch.object(history, "trial", trial), patch.object(history.shutil, "which", return_value="/mock"), \
                patch.object(history, "run", return_value=b"v2"):
            out = Path(tmp) / "run"
            history.collect(list(cases), "demo/mock", out, compare=True, both_orders=True)
            self.assertFalse(out.stat().st_mode & 0o077)
            key, grades = [json.loads((out / f"{name}.json").read_text()) for name in ("key", "reviews")]
        self.assertEqual(calls[:4], [(832, False), (832, True), (832, True), (832, False)])
        self.assertNotIn("PRIVATE", str(key))
        self.assertTrue(all("arm" not in g and "visible" not in g for g in grades.values()))
        with self.assertRaises(ValueError):
            history.score(key, grades)
        for code, grade in grades.items():
            candidate = key["key"][code]["arm"] == "candidate"
            grade.update({"caught": candidate} if "caught" in grade else {"noise": 2 if candidate else 0})
        pairs = history.score(key, grades)
        self.assertNotIn("PRIVATE", str(pairs))
        self.assertEqual(history.summarize(pairs["baseline"])["caught"], 0)
        self.assertIsNone(history.summarize(pairs["baseline"])["failed_only_turns"])
        self.assertIsNone(history.summarize(pairs["baseline"])["failed_by_tool"])
        self.assertEqual(history.summarize(pairs["candidate"])["caught"], 2)
        self.assertEqual(history.summarize(pairs["candidate"])["noise_per_control"], 2)
        self.assertEqual(sum(r["passed"] for r in pairs["candidate"]), 2)
        code, _ = grades.popitem()
        del key["key"][code]
        with self.assertRaisesRegex(ValueError, "missing trial"):
            history.score(key, grades)
