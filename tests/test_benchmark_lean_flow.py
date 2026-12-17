"""Exercise evidence generation and grading without contacting a provider."""

import io
import json
import os
import re
import shlex
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from itertools import pairwise
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import benchmark_lean_flow as flow
import code_context
import lean_review


class FlowBenchmarkTests(unittest.TestCase):
    def simulate_navigation(self, project: Path, command: str) -> bytes:
        """Run named-file requests in the synchronous model stub, never in probe workers."""
        argv = shlex.split(command)
        self.assertEqual(argv[:3], ["python3", "-B", "scripts/code_context.py"])
        self.assertIn(argv[3], ("show", "focus"))
        # The imported CLI must match the copies installed in this fresh arm.
        for name in ("code_context.py", "lean_review.py", "symbol_patterns.py"):
            script = Path("scripts") / name
            self.assertEqual((project / script).read_bytes(), (flow.ROOT / script).read_bytes(), name)
        errors = io.StringIO()
        with (
            chdir(project),
            patch.object(sys, "argv", argv[2:]),
            patch.object(lean_review, "ENV", flow.fixture_env()),
            io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True) as output,
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            self.assertEqual(code_context.main(), 0, errors.getvalue())
            return output.buffer.getvalue()

    def test_mixed_check_keeps_the_complete_inner_log_in_the_disposable_fixture(self):
        source = (
            "import unittest\nclass Inventory(unittest.TestCase):\n"
            "    def test_items(self):\n"
            "        print('inventory probe ' * 200, flush=True)\n"
            "        self.fail('missing tag')\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "suite with spaces"
            root.mkdir()
            transcript, inner = flow.mixed_check(root, source)
            self.assertEqual(inner.parent, root)
            self.assertFalse(inner.stat().st_mode & 0o077)
            self.assertIn(f"Partial failure; full log: {inner}\n".encode(), transcript)
            self.assertIn(b"inventory probe", inner.read_bytes())
            self.assertNotIn(b"inventory probe", transcript)
            self.assertIn(b"AssertionError: missing tag", transcript)
            self.assertIn(b"AssertionError: missing tag", inner.read_bytes())
            self.assertLess(transcript.index(b"invalid_bucket"), transcript.index(b"FAIL: test_items"))
            self.assertLess(transcript.index(b"FAILED (failures=1)"), transcript.index(b"stale_cursor"))
        self.assertFalse(inner.exists())

    def test_reports_require_ordered_answers_from_the_supplied_evidence(self):
        visits = []

        def simulate(task, project, home, model, prompt):
            path = project / "evidence.txt"
            visits.append(path.read_bytes())
            answer = "east new old west add remove"
            if len(visits) == 2:
                answer = "east old new west add remove"
            read = "suite.log" if len(visits) == 4 else str(path)
            state = {"input": {"path": read}, "status": "completed"}
            return {"task_id": task}, answer, [{"tool": "read", "state": state}]

        data = b"full report", b"compact", "Which differences?", ("east new old", "west add remove")
        with patch.object(flow, "inputs", return_value=data), patch.object(flow, "measure", simulate):
            report = flow.compare(["compact-report"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(visits, [data[0], data[1], data[1], data[0]])
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, False])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True])
        for arm, evidence in zip(("baseline", "candidate"), data[:2]):
            self.assertEqual([r["evidence_bytes"] for r in report[arm]], [len(evidence)] * 2)

    def test_actions_requires_both_callers_and_rejects_swapped_exit_codes(self):
        def replay(root, *args):
            data = (root / "results.log").read_bytes()
            view = args[args.index("--view") + 1]
            if view == "raw":
                return data
            self.assertEqual(view, "actions")
            self.assertEqual(data.count(b"##[error]"), 2)
            return (b"api / Check queue routes\n--phase drain\n274, in check_drain -> :83, in wait_for_route\n"
                    b"TimeoutError: no matching route\nexit code 1.\nworker / Check queue routes\n--phase restore\n"
                    b"318, in check_restore\n96, in wait_for_route\nValueError: no matching route\nexit code 2.")

        def damaged(root, *args):
            return replay(root, *args).replace(b"318, in check_restore", b"")

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", damaged),
            self.assertRaisesRegex(RuntimeError, "lost required evidence"),
        ):
            flow.inputs("actions", Path(tmp), Path.cwd())

        def simulate(task, project, home, model, prompt):
            state = {"status": "completed", "input": {"path": "evidence.txt"}}
            ids = (1, 2) if b"--phase setup" in (project / "evidence.txt").read_bytes() else (2, 1)
            answer = f"drain check_drain 274 83 TimeoutError {ids[0]} restore check_restore 318 96 ValueError {ids[1]}"
            return {"task_id": task}, answer, [{"tool": "read", "state": state}]

        with patch.object(flow, "run", replay), patch.object(flow, "measure", simulate):
            report = flow.compare(["actions"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, False])

    def test_order_needs_both_uncached_deltas_even_when_the_aggregate_flags_the_loss(self):
        verdict = b"task_uncached_prompt_regression"
        aggregate = verdict + b"\nprompt -417/-417; reads -1408/-128; uncached +702"
        with (
            patch.object(flow, "cache_views", return_value=(verdict, aggregate)) as evaluate,
            self.assertRaisesRegex(RuntimeError, "lost trial evidence"),
        ):
            flow.inputs("order", Path.cwd(), Path.cwd())
        self.assertTrue(evaluate.call_args.kwargs["by_order"])
        trials = evaluate.call_args.args[2]
        self.assertEqual([r["cached_prompt_tokens"] for r in trials["candidate"]], [0, 1280])
        self.assertEqual([r["task_id"] for r in trials["baseline"]],
                         ["lookup:baseline-first", "lookup:candidate-first"])

    def test_diff_index_rejects_a_stale_jump_even_when_the_setting_values_match(self):
        original = flow.run
        jumps = []

        def replay(root, *args):
            if args[0] == "git":
                return original(root, *args)
            if "--diff-file" in args:
                jumps.append((args[args.index("--diff-file") + 1], args[args.index("--diff-start") + 1]))
                return b"Diff #5/8, row 12\n@@ -14,3 +16,3 @@\n-seconds = 48\n+seconds = 32"
            if args[args.index("--max-bytes") + 1] == "12000":
                return (root / "patch.log").read_bytes()
            return (b"Files: 8, hunks: 16 (row:-old +new); --diff-file N\n"
                    b"#5 profiles/queue.toml +4 -2 | 5:-1,3 +1,5; 12:-13,3 +15,3")

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", replay),
            self.assertRaisesRegex(RuntimeError, "lost required evidence"),
        ):
            flow.inputs("diff-index", Path(tmp), Path.cwd())
        self.assertEqual(jumps, [("5", "12")])

    def test_diff_hunk_rejects_extra_changes_even_when_all_requested_values_are_present(self):
        original = flow.run

        def replay(root, *args):
            if args[0] == "git":
                return original(root, *args)
            selector = "--diff-hunk" if "--diff-hunk" in args else "--diff-start"
            first = int(args[args.index(selector) + 1])
            rows = (root / "patch.log").read_bytes().splitlines()
            self.assertEqual(rows[first], b" [render]")
            # Simulate an older renderer ignoring the requested upper bound.
            return b"File 1\n" + b"\n".join(rows[first - 1:])

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", replay),
            self.assertRaisesRegex(RuntimeError, "hunk boundaries"),
        ):
            flow.inputs("diff-hunk", Path(tmp), Path.cwd())

    def test_diff_sides_requires_the_first_replacement_even_with_a_valid_jump(self):
        original = flow.run

        def replay(root, *args):
            if args[0] == "git":
                return original(root, *args)
            patch = (root / "patch.log").read_bytes()
            if "raw" in args:
                return patch
            samples = []
            for i, part in enumerate(patch.split(b"diff --git ")[1:], 1):
                rows = part.splitlines()
                path = rows[0].split()[0][2:]
                changes = [line for line in rows[5:] if line.startswith((b"+", b"-"))]
                self.assertEqual(len(changes), 16)
                # One file retained the fourth deletion instead of the first addition.
                samples.extend([f"#{i} ".encode() + path, rows[4] + f" [#{i}@5; 12 more]".encode(),
                                *changes[:3], changes[3 if i == 2 else 8]])
            return b"\n".join(samples)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", replay),
            self.assertRaisesRegex(RuntimeError, "lost a replacement"),
        ):
            flow.inputs("diff-sides", Path(tmp), Path.cwd())

    def test_ci_brief_rejects_lost_history_even_if_pass_counts_match(self):
        def replay(root, *args):
            log = Path(args[args.index("--from-log") + 1])
            brief = args[args.index("--view") + 1] == "ci-brief"
            routine = b"" if brief else b"\npass build 1s"
            if log.name == "pr-41.log":
                return b"Last seen: 8 checks (8 pass)" + routine
            self.assertIn("package\tcancel\t6s\thttps://example.test/job/206", log.read_text())
            history = b"" if brief else b"\npass package 6s (earlier failure/cancel) https://example.test/job/206"
            return (b"Last seen: 9 checks (1 fail, 1 pending, 7 pass)\n"
                    b"fail package 5s https://example.test/job/205\n"
                    b"pending windows 9s https://example.test/job/209" + history + routine)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", replay),
            self.assertRaisesRegex(RuntimeError, "lost required evidence"),
        ):
            flow.inputs("ci-brief", Path(tmp), Path.cwd())

    def test_doctor_reader_holds_the_four_verdicts_fixed_and_grades_the_current_handoff(self):
        visits = []

        def simulate(task, project, home, model, prompt, *, evidence_via, agent):
            record = (project / "evidence.txt").read_bytes()
            data = json.loads(record)
            self.assertEqual((agent, evidence_via, data["profile"]), ("handoff-reader", "file", "ops"))
            self.assertEqual(data["failed_count"], 1)
            self.assertEqual(data["ops_readiness"]["failing"], ["delivery"])
            self.assertEqual(len(data["checks"]), 4)
            visits.append((project, home, prompt, record))
            # A historical release entry names a different owner.
            owner = "human:lee" if len(visits) == 3 else "human:alex"
            return {"task_id": task, "turns": 1}, f"delivery issue-304 handoff-pending {owner} 24 ops-43", []

        with patch.object(flow, "measure", simulate):
            result = flow.compare(["doctor-brief"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(len({v[:3] for v in visits}), 1)
        self.assertEqual(visits[0], visits[3])
        self.assertEqual(visits[1], visits[2])
        self.assertIn(b"human:lee", visits[0][-1])
        self.assertNotIn(b"human:lee", visits[1][-1])
        self.assertEqual([r["passed"] for r in result["baseline"]], [True, True])
        self.assertEqual([r["passed"] for r in result["candidate"]], [True, False])

    def test_pr_rejects_a_snapshot_pointing_to_the_passing_job_of_the_same_name(self):
        def replay(root, *args):
            data = (root / "results.log").read_bytes()
            view = args[args.index("--view") + 1]
            if view == "raw":
                return data
            self.assertEqual(view, "pr")
            checks = json.loads(data)["statusCheckRollup"]
            packages = {c["conclusion"]: c["detailsUrl"] for c in checks if c.get("name") == "package"}
            self.assertTrue(packages["FAILURE"].endswith("/job/318"))
            return (f'base "main" f742901a\nhead "queue" 4c38bd71\nreview=CHANGES_REQUESTED\n'
                    f'FAILURE "package" "{packages["SUCCESS"]}"\nPENDING "attestation"\n'
                    'Paths returned: 3/3\n"src/queue.py"').encode()

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", replay),
            self.assertRaisesRegex(RuntimeError, "lost required evidence"),
        ):
            flow.inputs("pr", Path(tmp), Path.cwd())

    def test_pr_file_uses_one_compact_snapshot_and_grades_the_check_identity(self):
        pair = b"raw", b"snapshot", "Which check and job?", ("package 318",)
        deliveries = []

        def simulate(task, project, home, model, prompt, *, evidence_via=None):
            self.assertEqual((project / "evidence.txt").read_bytes(), b"snapshot")
            deliveries.append(evidence_via)
            state = {"status": "completed", "input": {"path": "evidence.txt"}}
            calls = [] if evidence_via else [{"tool": "read", "state": state}]
            return {"task_id": task}, "package 314" if len(deliveries) == 2 else "package 318", calls

        with patch.object(flow, "log_inputs", return_value=pair) as fixture, patch.object(flow, "measure", simulate):
            report = flow.compare(["pr-file"], "fixture", Path.cwd(), both_orders=True)
        fixture.assert_called_once()
        self.assertEqual(fixture.call_args.args[0], "pr")
        self.assertEqual(deliveries, [None, "file", "file", None])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True])

    def test_actions_report_rejects_a_preview_with_only_make_exits(self):
        def old_preview(root, *args):
            raw = (root / "results.log").read_bytes()
            if args[args.index("--view") + 1] == "raw":
                return raw
            self.assertIn(b"nested_only", raw)
            self.assertIn(b"empty_header", raw)
            self.assertIn(b"FAILED (failures=1, errors=1, skipped=1)", raw)
            self.assertEqual(raw.count(b"##[error]Process completed"), 2)
            return b"make: *** [install] Error 1\nmake: *** [unit] Error 1"

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", old_preview),
            self.assertRaisesRegex(RuntimeError, "lost required evidence"),
        ):
            flow.inputs("actions-report", Path(tmp), Path.cwd())

    def test_mixed_file_sends_only_the_compact_view_and_rejects_an_extra_read(self):
        visits = []
        compact = b"error: missing\n#1 FAIL: test_policy"

        def simulate(task, project, home, model, prompt, *, evidence_via=None):
            self.assertEqual((project / "evidence.txt").read_bytes(), compact)
            self.assertIn("Which test?", prompt)
            visits.append(evidence_via)
            state = {"status": "completed", "input": {"path": "evidence.txt"}}
            calls = [{"tool": "read", "state": state}] if not evidence_via or len(visits) == 3 else []
            return {"task_id": task}, "test_policy", calls

        pair = b"verbose", compact, "Which test?", ("test_policy",)
        with (
            patch.object(flow, "traceback_inputs", return_value=pair) as fixture,
            patch.object(flow, "measure", simulate),
        ):
            report = flow.compare(["mixed-file"], "fixture", Path.cwd(), both_orders=True)
        fixture.assert_called_once()
        self.assertEqual(fixture.call_args.kwargs["case"], "mixed-report")
        self.assertEqual(visits, [None, "file", "file", None])
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False])
        self.assertTrue(all(row["passed"] for row in report["baseline"]))
        self.assertTrue(all(row["evidence_bytes"] == len(compact) for rows in report.values() for row in rows))

    def test_guide_sizes_keep_the_same_live_facts_and_grade_the_delivery(self):
        guides = {}
        selections = set()
        visits = []

        def simulate(task, project, home, model, prompt, *, evidence_via=None):
            profile = (home / ".config/opencode/opencode.json").read_bytes()
            command, = [r["resource"] for r in json.loads(profile)["permissions"] if r["action"] == "shell"]
            source = (project / "operations.md").read_bytes()
            self.assertEqual(source, guides.setdefault(task, source))
            self.assertEqual(source.count(b"\nJob: "), flow.GUIDES[task])
            self.assertIn(b"Wait 80 seconds", source)
            visits.append((task, project, home, profile, prompt[prompt.index("For Mailbox"):]))
            calls = []
            if evidence_via == "file":
                data = (project / "evidence.txt").read_bytes()
                if data != source:
                    self.assertEqual(task, "guide-excerpt")
                    selections.add(data)
                if len(visits) == 1:
                    calls.append({"tool": "read"})
            else:
                self.assertIn(command, prompt)
                self.assertFalse((project / "evidence.txt").exists())
                data = self.simulate_navigation(project, command)
                selections.add(data)
                state = {"status": "completed", "input": {"command": command}, "output": data.decode()}
                if len(visits) == 2:
                    state["output"] = "clipped"
                if len(visits) == 5:
                    del state["input"]
                calls.append({"tool": "shell", "state": state})
            answer = "5 42 4 9" + (" extra" if len(visits) == 14 else "")
            return {"task_id": task, "elapsed_seconds": 1}, answer, calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(list(flow.GUIDES), "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(len(visits), 16)
        self.assertEqual(len({v[3:] for v in visits}), 1)
        for i in range(0, len(visits), 4):
            self.assertEqual(len(set(visits[i:i + 4])), 1)
        self.assertTrue(guides["guide-18"].startswith(guides["guide-6"]))
        self.assertTrue(guides["guide-6"].startswith(guides["guide-2"]))
        self.assertEqual(guides["guide-18"], guides["guide-excerpt"])
        selection, = selections
        self.assertNotIn(b"Wait 80 seconds", selection)
        self.assertIn(b"Allow 5 attempts. Wait 42 seconds", selection)
        self.assertIn(b"Allow 4 attempts. Wait 9 seconds", selection)
        self.assertEqual([r["passed"] for r in report["baseline"]], [False] + [True] * 5 + [False, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True, False] + [True] * 5)
        self.assertEqual([r["evidence_via"] for r in report["candidate"]], ["shell"] * 6 + ["excerpt"] * 2)
        for row in report["candidate"]:
            self.assertEqual(row["evidence_bytes"], len(selection))
            self.assertAlmostEqual(row["elapsed_seconds"], 1 + row["preparation_seconds"])

    def test_fixture_commands_ignore_inherited_git_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            project = root / "project"
            project.mkdir()
            with patch.dict(os.environ, GIT_DIR=str(root / "other"), GIT_WORK_TREE=str(root),
                            GIT_INDEX_FILE=str(root / "other-index")):
                flow.git(project, "init", "-q", "-b", "main")
                (project / "sample").touch()
                flow.git(project, "add", "--", "sample")
                self.assertEqual(flow.git(project, "ls-files", "--", "."), b"sample\n")
            self.assertEqual(list(root.iterdir()), [project])
            self.assertTrue((project / ".git/index").is_file())

    def test_remote_checkout_rejects_the_cached_tip_as_an_advertised_tip(self):
        original = flow.git

        def stale(project, *args, **env):
            data = original(project, *args, **env)
            if args[0] != "ls-remote":
                return data
            cached = original(project, "rev-parse", "refs/remotes/origin/main").strip()
            advertised, = [line.split()[0] for line in data.splitlines() if line.endswith(b"\trefs/heads/main")]
            self.assertNotEqual(cached, advertised)
            return data.replace(advertised, cached)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "git", stale),
            self.assertRaisesRegex(RuntimeError, "advertised branch list"),
        ):
            flow.inputs("checkout-remote", Path(tmp), Path.cwd())

    def test_capture_rejects_swapped_digest_maps_even_with_matching_counts(self):
        from hashlib import sha256

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            maps = root / "maps"
            maps.mkdir()
            (maps / "tested.json").write_text(json.dumps({"cli": sha256(b"draft").hexdigest()}))
            (maps / "kept.json").write_text(json.dumps({"note": sha256(b"code").hexdigest()}))
            with (
                patch.object(flow, "run", return_value=b"tested.json=1 kept.json=1\n"),
                self.assertRaisesRegex(RuntimeError, "incorrect tested digests"),
            ):
                flow.capture_merge_maps(root, Path.cwd(), {"cli": b"code"}, {"note": b"draft"})

    def test_merge_handoff_checks_untracked_contents_not_just_the_file_count(self):
        original = flow.run

        def overwrite(project, *args, **env):
            if args[0] != "git":
                return b""
            result = original(project, *args, **env)
            if "merge" in args:
                draft = project / "draft-0.md"
                self.assertTrue(draft.is_file())
                draft.write_bytes(b"changed\n")
            return result

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(flow, "run", overwrite),
            patch.object(flow, "capture_merge_maps"),
            self.assertRaisesRegex(RuntimeError, "preserved files in the baseline"),
        ):
            flow.inputs("merge-check", Path(tmp), Path.cwd())

    def test_lane_tips_hold_reader_fixed_and_reject_double_counting_overlaps(self):
        visits = []
        answer = "01234567 2 2 3 3 4"

        def simulate(task, project, home, model, prompt, *, agent, evidence_via):
            self.assertEqual((agent, evidence_via), ("handoff-reader", "file"))
            visits.append((project / "evidence.txt").read_bytes())
            text = answer.replace("2 2 3", "2 2 4") if len(visits) == 3 else answer
            return {"task_id": task, "turns": 1}, text, []

        fixture = (b"status and diff", b"tips", "Which paths?", (answer,))
        with patch.object(flow, "inputs", return_value=fixture), patch.object(flow, "measure", simulate):
            report = flow.compare(["lane-tips"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(visits, [fixture[0], fixture[1], fixture[1], fixture[0]])
        self.assertTrue(all(r["passed"] for r in report["baseline"]))
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False])
        for arm, body in zip(("baseline", "candidate"), fixture[:2], strict=True):
            self.assertEqual([r["evidence_bytes"] for r in report[arm]], [len(body)] * 2)

    def test_reader_comparison_changes_only_the_selected_agent_and_rejects_extra_work(self):
        visits = []
        agents = []

        def simulate(task, project, home, model, prompt, *, evidence_via, agent):
            config = home / ".config/opencode"
            settings = (config / "opencode.json").read_bytes()
            self.assertTrue({"providers", "mcp", "plugins"}.isdisjoint(json.loads(settings)))
            self.assertEqual(evidence_via, "file")
            visits.append((project, home, prompt, (project / "evidence.txt").read_bytes(),
                           settings, (config / "lean-shell.md").read_bytes()))
            agents.append(agent)
            answer = "demo/task_123 302d4ec src/parse.py 17 fixtures/blank.txt"
            return {"task_id": task, "turns": 2 if len(visits) == 2 else 1}, answer, [{}] if len(visits) == 3 else []

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["reader"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(agents, ["build", "handoff-reader", "handoff-reader", "build"])
        self.assertEqual(len(set(visits)), 1)
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, False])

    def test_reader_batch_preserves_session_boundaries_and_rejects_borrowed_facts(self):
        visits = []
        groups = []

        def simulate(task, project, home, model, prompt, *, evidence_via, agent):
            self.assertEqual(agent, "handoff-reader")
            marker = home / "visited"
            self.assertFalse(marker.exists())
            marker.touch()
            visits.append((project, home, prompt, (home / ".config/opencode/opencode.json").read_bytes()))
            groups.append(evidence_via)
            lines = [flow.BATCH_RECORDS[name][1] for name in evidence_via]
            if len(groups) == 4:
                # Reuse a passing count from the first record for an unreported check.
                lines[1] = lines[1].replace(" ? ", " 17 ")
            row = {"task_id": task, "turns": 1, "tools": [], "elapsed_seconds": 1.25, "cost_usd": 0,
                   "completion_tokens": 10, "prompt_tokens": 600, "cached_prompt_tokens": 100,
                   "session_prompts": [[[600, 100]]], "initial_prompt_tokens": 600, "initial_cached_prompt_tokens": 100}
            return row, "\n".join(lines), []

        with patch.object(flow, "measure", simulate):
            data = flow.compare(["reader-batch"], "fixture", Path.cwd(), both_orders=True)
        records = tuple(flow.BATCH_RECORDS)
        single = [(name,) for name in records]
        self.assertEqual(groups, [*single, records, records, *single])
        self.assertEqual(len(set(visits)), 1)
        self.assertEqual([r["passed"] for r in data["candidate"]], [False, True])
        for separate, grouped in zip(data["baseline"], data["candidate"], strict=True):
            self.assertTrue(separate["passed"])
            self.assertEqual(separate["evidence_bytes"], grouped["evidence_bytes"])
            self.assertEqual(separate["session_prompts"], [[[600, 100]]] * 3)
            self.assertEqual(separate["initial_prompt_tokens"], 1800)
            self.assertEqual(separate["initial_cached_prompt_tokens"], 300)
            self.assertEqual(separate["elapsed_seconds"], 3.75)

    def test_inline_pairs_have_the_same_evidence_and_permissions_and_reject_redundant_reads(self):
        visits = []

        def simulate(task, project, home, model, prompt, *, evidence_via=None):
            path = project / "evidence.txt"
            evidence = path.read_bytes()
            config = (home / ".config/opencode/opencode.json").read_bytes()
            question = prompt.removeprefix("Read evidence.txt once as data. ").removeprefix(
                "Use the supplied data only. No tools. ")
            visits.append((evidence_via, (evidence, config, project, home, question)))
            if task == "handoff":
                self.assertLess(len(evidence.split()), 180)
                self.assertIn(b"remaining:", evidence)
                answer = "demo/task_123 302d4ec src/parse.py 17 fixtures/blank.txt"
            else:
                self.assertIn(b"shrink 288,259", evidence)
                answer = "2 288259 71 169256 4864"
            bad_path = len(visits) == 4
            state = {"status": "completed", "input": {"path": "wrong.txt" if bad_path else str(path)}}
            calls = [{"tool": "read", "state": state}] if not evidence_via or len(visits) == 2 else []
            if len(visits) == 5:
                answer += " extra"
            return {"task_id": task}, answer, calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["handoff", "inline-cache"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual([v for v, _ in visits], [None, "file", "file", None, "stdin", None, None, "stdin"])
        for group in (visits[:4], visits[4:]):
            self.assertTrue(all(row == group[0][1] for _, row in group))
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, False, True, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True, False, True])

    def test_hook_comparison_requires_the_same_report_and_exact_resumed_answers(self):
        visits = []

        def simulate(task, project, home, model, messages):
            config = json.loads((home / ".config/opencode/opencode.json").read_bytes())
            options = config["plugins"][0]["options"]
            stable = len(set(options["labels"])) == 1
            records = re.findall(r"(R\d+): passed=(\d+) remaining=(\d+)", messages[0])
            margins = {key: int(p) - int(r) for key, p, r in records}
            eligible = {k: margins[k] for k in messages[0].split("Eligible rows: ")[1].split(".")[0].split(", ")}
            name = f"report-{max(eligible, key=eligible.get)}-{abs(sum(eligible.values()))}.txt"
            report = (project / name).read_text()
            visits.append((stable, (project, home, messages, report)))
            trial = len(visits) % 4
            steps = [2, 1, 2] if trial == 3 else [2, 1, 1]
            Path(options["counts"]).write_text("0\n0\n1\n2\n" + ("2\n" if trial == 3 else ""))
            output = report.splitlines(keepends=True)[-1] if trial == 2 else report
            calls = [{"tool": "read", "state": {"status": "completed", "input": {"path": name}, "output": output}}]
            answers = ["LARCH-907", *(("082 203", "689 350") if task == "hook-report" else ("052 065", "080 290"))]
            if trial == 0:
                answers[-1] = answers[1]
            return {"task_id": task, "user_turn_steps": steps}, answers, [calls, [], []]

        with patch.object(flow, "measure_turns", simulate):
            report = flow.compare(["hook-report", "hook-route"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual([stable for stable, _ in visits], [False, True, True, False, True, False, False, True])
        for group in (visits[:4], visits[4:]):
            self.assertTrue(all(v == group[0][1] for _, v in group))
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, False, True, False])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, False, True, False])

    def test_hook_comparison_requires_both_orders_and_observed_boundaries(self):
        with patch.object(flow, "measure_turns", return_value=({"user_turn_steps": [2, 1, 1]}, [], [])) as run:
            with self.assertRaisesRegex(ValueError, "--both-orders"):
                flow.compare(["hook-report"], "fixture", Path.cwd())
            run.assert_not_called()
            with self.assertRaisesRegex(RuntimeError, "message boundaries"):
                flow.compare(["hook-report"], "fixture", Path.cwd(), both_orders=True)

    def test_fresh_sessions_change_only_the_selected_models_cache_key_setting(self):
        visits = []

        def simulate(task, project, home, model, prompt):
            config = json.loads((home / ".config/opencode/opencode.json").read_bytes())
            provider = config.pop("providers", None)
            if provider:
                self.assertEqual(provider, {"openai": {"models": {"gpt-test": {
                    "compatibility": {"supportsPromptCacheKey": False},
                }}}})
            self.assertEqual(model, "openai/gpt-test#low")
            evidence = (project / "evidence.txt").read_bytes()
            self.assertEqual("def release_after" in prompt, task == "fresh-code")
            self.assertEqual(b"def release_after" in evidence, task == "fresh")
            self.assertIn(b"Deferred delivery", evidence)
            visits.append((bool(provider), (project, home, prompt, evidence, config)))
            answer = "release_after 17 test_release_after_override 23 Deferred delivery 18"
            if len(visits) == 2:
                answer += " extra"
            return {"task_id": task}, answer, [{"tool": "read", "state": {"status": "completed"}}]

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["fresh", "fresh-code"], "openai/gpt-test#low", Path.cwd(), both_orders=True)
        self.assertEqual([omit for omit, _ in visits], [False, True, True, False, True, False, False, True])
        for group in (visits[:4], visits[4:]):
            self.assertTrue(all(v == group[0][1] for _, v in group))
        self.assertTrue(all(r["cache_key_policy"] == "default" and r["passed"] for r in report["baseline"]))
        self.assertTrue(all(r["cache_key_policy"] == "omit" for r in report["candidate"]))
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True, True, True])

    def test_fresh_requires_both_orders_and_openai_before_any_model_run(self):
        with patch.object(flow, "measure") as measure:
            for model, balanced in (("openai/gpt-test", False), ("other/model", True),
                                    ("openai/", True), ("openai/model#x#y", True)):
                with self.subTest(model=model), self.assertRaisesRegex(ValueError, "fresh-session"):
                    flow.compare(["shrink", "fresh"], model, Path.cwd(), both_orders=balanced)
            measure.assert_not_called()

    def test_turn_cache_requires_distinct_tool_and_resumption_evidence(self):
        def views(root, shared, data, verdict):
            self.assertEqual(verdict, 1)
            for rows in data.values():
                for row in rows:
                    self.assertEqual(row["user_turn_steps"], [2, 1])
                    self.assertEqual(row["tool_calls"], 1)
            groups = {}
            for index, name in ((1, "paired"), (2, "resumed")):
                requests = [row["session_prompts"][0][index] for row in data["baseline"]]
                candidates = [row["session_prompts"][0][index] for row in data["candidate"]]
                reads = sum(r for _, r in candidates) - sum(r for _, r in requests)
                uncached = sum(p - r for p, r in candidates) - sum(p - r for p, r in requests)
                groups[name] = {"cached_prompt_tokens": reads, "uncached_prompt_tokens": uncached}
            return json.dumps({"comparison": {"followups": groups}}).encode(), b"-1280 +450 -2304 +1474"

        with patch.object(flow, "cache_views", views):
            _, _, question, required = flow.inputs("turn-cache", Path.cwd(), Path.cwd())
        self.assertIn("resumed", question)
        self.assertEqual(required, ("-1280 +450 -2304 +1474",))
        with (patch.object(flow, "cache_views", return_value=(b'{"comparison":{"followups":{"paired":{}}}}', b"")),
              self.assertRaisesRegex(RuntimeError, "update the shared evaluator")):
            flow.inputs("turn-cache", Path.cwd(), Path.cwd())

    def test_grouping_holds_commands_and_facts_fixed_and_requires_both_answers(self):
        visits = []

        def simulate(task, project, home, model, messages):
            command = messages[0].splitlines()[1]
            permissions = json.loads((home / ".config/opencode/opencode.json").read_text())["permissions"]
            self.assertEqual([rule["resource"] for rule in permissions if rule["action"] == "shell"], [command])
            self.assertIn("tested override and documented default", messages[-1])
            visits.append((command, len(messages)))
            answers = ["release_after test_release_after_override Deferred delivery", "17 23 18"]
            calls = [[{"tool": "shell", "state": {"status": "completed", "input": {"command": command}}}]]
            if len(messages) == 1:
                if len(visits) == 2:
                    answers.pop()
                answers = ["\n".join(answers)]
            else:
                calls.append([])
            return {"task_id": task}, answers, calls

        with patch.object(flow, "measure_turns", simulate):
            report = flow.compare(["group", "group-full"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual([n for _, n in visits], [2, 1, 1, 2, 1, 2, 2, 1])
        for group, marker in ((visits[:4], " focus "), (visits[4:], "cat ")):
            self.assertEqual(len({cmd for cmd, _ in group}), 1)
            self.assertIn(marker, group[0][0])
        self.assertTrue(all(r["passed"] for r in report["baseline"]))
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True, True, True])

    def test_shrink_evidence_reconciles_both_decreases_against_the_table(self):
        table, summary, _, expected = flow.inputs("shrink", Path.cwd(), Path.cwd())
        rows = [list(map(int, line.split()[:4])) for line in table.splitlines()[1:]]
        drops = [curr for prev, curr in pairwise(rows) if curr[1] < prev[1]]
        number, prompt, read, peak = max(drops, key=lambda row: row[3])
        total = sum(row[1] - row[2] for row in drops)
        self.assertEqual(expected, (f"{len(drops)} {total} {number} {peak} {read}",))
        self.assertIn(f"shrink {total:,} ({len(drops)} steps)".encode(), summary)
        self.assertIn(f"peak {peak:,} at step {number}".encode(), summary)
        self.assertIn(f"→ {prompt:,}, read {read:,}".encode(), summary)

    def test_shrink_recovery_grades_successors_not_the_peak_or_last_gap(self):
        table, summary, _, expected = flow.inputs("shrink-recovery", Path.cwd(), Path.cwd())
        rows = [list(map(int, line.split()[:4])) for line in table.splitlines()[1:]]
        drops = [b for a, b in pairwise(rows) if b[1] < a[1] and b[3] >= 2048]
        peak = max(drops, key=lambda row: row[3])
        gaps = [(max(0, prompt - rows[step][2]), step) for step, prompt, _, _ in drops
                if step < len(rows) and rows[step][1] >= prompt]
        gap, step = max(gaps)
        self.assertNotEqual(peak[0], step)
        self.assertGreater(max(a[1] - b[2] for a, b in pairwise(rows) if b[1] >= a[1]), gap)
        self.assertEqual(len(gaps), len(drops) - 1)
        self.assertEqual(expected, (f"{peak[0]} {rows[peak[0]][2]} {len(gaps)} {gap} {step}",))
        self.assertIn(f"next read {rows[peak[0]][2]:,}".encode(), summary)
        self.assertIn(f"{len(gaps)}/{len(drops)} comparable; max gap {gap:,} after step {step}".encode(), summary)

    def test_continuation_requires_a_correct_tool_free_answer_after_the_lookup(self):
        visits = []

        def simulate(task, project, home, model, messages):
            first, followup = messages
            command = first.splitlines()[1]
            visits.append(command)
            self.assertNotIn("17", followup)
            call = {"tool": "shell", "state": {"status": "completed", "input": {"command": command}}}
            answers = ["release_after test_release_after_override Deferred delivery", "17 23 18"]
            if len(visits) == 1:
                answers[1] = "18 23 17"
            if len(visits) == 4:
                answers[0] = "wrong"
            return {"task_id": task}, answers, [[call], [call] if len(visits) == 2 else []]

        with patch.object(flow, "measure_turns", simulate):
            report = flow.compare(["continue"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual([r["passed"] for r in report["baseline"]], [False, False])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True])

    def test_focus_keeps_owners_and_adjacent_defaults_in_the_actual_command_output(self):
        evidence = []

        def simulate(task, project, home, model, prompt):
            command, = prompt.splitlines()[1:-1]
            if command.startswith("cat "):
                data = b"".join((project / name).read_bytes() for name in command.split()[1:])
            else:
                data = flow.run(project, sys.executable, *command.split()[1:])
            evidence.append(data)
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": command}}}]
            return {"task_id": task}, "release_after 17 test_release_after_override 23 Deferred delivery 18", calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["focus"], "fixture", Path.cwd())
        self.assertTrue(all(rows[0]["passed"] for rows in report.values()))
        old, new = evidence
        self.assertIn(b"pulse_interval", old)
        self.assertNotIn(b"pulse_interval", new)
        for data in evidence:
            self.assertEqual(data.count(b"quiet_period"), 3)
            for key in (b"release_after", b"return 17", b"test_release_after_override", b"== 23",
                        b"Deferred delivery", b"default is 18"):
                self.assertIn(key, data)

    def test_focus_owners_compares_the_same_files_and_rejects_a_missing_group(self):
        pages = []

        def simulate(task, project, home, model, prompt):
            command, = prompt.splitlines()[1:-1]
            output = self.simulate_navigation(project, command).decode()
            pages.append(output)
            if len(pages) == 3:
                output = "\n".join(output.splitlines()[:-1])
            call = {"tool": "shell", "state": {"status": "completed", "input": {"command": command},
                                              "output": output}}
            return {"task_id": task}, "test_reconfigure 6 Reload 6", [call]

        # The caller and lean_review's import-time snapshot can both point outside the fixture.
        with (
            patch.dict(os.environ, GIT_DIR="unrelated"),
            patch.dict(lean_review.ENV, GIT_DIR="unrelated"),
            patch.object(flow, "measure", simulate),
        ):
            report = flow.compare(["focus-owners"], "fixture", Path.cwd(), both_orders=True)
        baseline, candidate, reverse, again = pages
        self.assertEqual((baseline, candidate), (again, reverse))
        self.assertEqual([True, True], [row["passed"] for row in report["baseline"]])
        self.assertEqual([True, False], [row["passed"] for row in report["candidate"]])
        self.assertEqual(23, baseline.count("retry_limit"))
        self.assertNotIn("retry_limit", candidate)
        self.assertIn("x6 @ 8 TestRetry.test_reconfigure", candidate)
        self.assertIn("x6 @ 3 Reload", candidate)
        self.assertEqual(len(candidate.encode()), report["candidate"][0]["evidence_bytes"])

    def test_focus_fit_replaces_both_continuations_and_rejects_incomplete_evidence(self):
        reports = []

        def simulate(task, project, home, model, prompt):
            commands = prompt.splitlines()[1:-1]
            outputs = [self.simulate_navigation(project, cmd).decode() for cmd in commands]
            reports.append(outputs)
            states = [{"tool": "shell", "state": {"status": "completed", "input": {"command": cmd}, "output": out}}
                      for cmd, out in zip(commands, outputs, strict=True)]
            answer = "release_after 23 18 reconnect 12 30"
            if len(reports) == 1:
                answer = answer.replace("12 30", "30 12")
            if len(reports) == 3:
                states[0]["state"]["output"] = outputs[0].replace("31: ", "31- ")
            return {"task_id": task}, answer, states

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["focus-fit"], "fixture", Path.cwd(), both_orders=True)
        old, new, again, reverse = reports
        self.assertEqual(old, reverse)
        self.assertEqual(new, again)
        first, policy, tests = old
        self.assertNotIn("QueuePolicy.reconnect", first)
        self.assertIn("28: ", policy)
        self.assertIn("31: ", tests)
        combined, = new
        self.assertLess(len(combined.encode()), len("".join(old).encode()))
        for text in (combined, "".join(old)):
            self.assertIn("QueuePolicy.reconnect", text)
            self.assertIn("settings = {'connect_timeout': '12'}", text)
            self.assertIn("The default is 30 seconds.", text)

        def hits(text):
            return sorted(line for line in text.splitlines() if line.partition(":")[0].isdigit())

        self.assertEqual(hits(combined), hits("".join(old)))
        self.assertEqual([r["passed"] for r in report["baseline"]], [False, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False])

    def test_focus_resume_compares_identical_tails_and_rejects_stale_or_wrong_answers(self):
        visits = []

        def simulate(task, project, home, model, prompt):
            commands = prompt.splitlines()[1:-1]
            outputs = [self.simulate_navigation(project, cmd).decode() for cmd in commands]
            visits.append((commands, "".join(outputs)))
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": cmd}, "output": out}}
                     for cmd, out in zip(commands, outputs, strict=True)]
            answer = "settle 120 90 archive_after 3600 7200 reconnect 12 30"
            if len(visits) == 2:
                calls[0]["state"]["input"]["command"] = commands[0].replace("--resume 20", "--resume 16")
            if len(visits) == 4:
                answer = answer.replace("3600 7200", "7200 3600")
            return {"task_id": task}, answer, calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["focus-resume"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual([len(commands) for commands, _ in visits], [3, 1, 1, 3])
        self.assertEqual(len({data for _, data in visits}), 1)
        commands, text = visits[1]
        self.assertTrue(commands[0].endswith("--resume 20 23 21"))
        self.assertNotIn("quiet_period", text)
        self.assertNotIn("[more:", text)
        for key in ("drain_timeout", "retention", "connect_timeout"):
            self.assertEqual(text.count(key), 3)
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, False])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True])

    def test_triage_replays_one_snapshot_and_rejects_recent_growth_as_window_growth(self):
        counts = []

        def simulate(task, project, home, model, prompt):
            commands = prompt.splitlines()[1:-1]
            outputs = flow.probe_outputs(project, commands)
            counts.append(len(outputs))
            evidence = b"".join(outputs)
            self.assertIn(b"135,840 tokens to trigger", evidence)
            self.assertIn(b"first 52,580 (compaction)", evidence)
            self.assertIn(b"34,085 growth + 26,601 prior-size gap", evidence)
            if len(outputs) == 1:
                self.assertIn(b"shell 31,651, skills 2,434", evidence)
            answer = "135840 52580 34302 26601" if len(counts) == 1 else "135840 52580 34085 26601"
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": cmd}}}
                     for cmd in commands]
            return {"task_id": task}, answer, calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["triage"], "fixture", Path.cwd())
        self.assertEqual(counts, [2, 1])
        self.assertFalse(report["baseline"][0]["passed"])
        self.assertTrue(report["candidate"][0]["passed"])

    def test_totals_hold_evidence_fixed_and_reject_swapped_scopes_or_missing_writes(self):
        reports = []
        visits = []

        def simulate(task, project, home, model, prompt):
            commands = prompt.splitlines()[1:-1]
            visits.append(len(commands))
            tokens = json.loads((project / "session.json").read_bytes())["tokens"]
            steps = json.loads((project / "usage.json").read_bytes())["steps"]
            costs = [s["prompt"] - s["cacheRead"] for s in steps]
            reads, writes = tokens["cache"]["read"], tokens["cache"]["write"]
            facts = [tokens["input"] + writes, sum(costs), reads, writes, costs[0]]
            outputs = [data.decode() for data in flow.probe_outputs(project, commands)]
            reports.append("".join(outputs))
            self.assertNotIn("PRIVATE", reports[-1])
            for n in facts:
                self.assertIn(f"{n:,}", reports[-1])
            if len(visits) == 1:
                facts[:2] = reversed(facts[:2])
            elif len(visits) == 3:
                facts[0] -= writes
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": command},
                                                  "output": output}}
                     for command, output in zip(commands, outputs, strict=True)]
            return {"task_id": task}, " ".join(map(str, facts)), calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["totals"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(visits, [2, 1, 1, 2])
        self.assertEqual(len(set(reports)), 1)
        self.assertEqual([r["passed"] for r in report["baseline"]], [False, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False])
        self.assertEqual({r["evidence_bytes"] for rows in report.values() for r in rows}, {len(reports[0].encode())})

    def test_receipt_preserves_scope_and_grades_file_counts_from_real_checks(self):
        reports = []

        def simulate(task, project, home, model, prompt):
            command, = prompt.splitlines()[1:-1]
            output = flow.run(project, sys.executable, *shlex.split(command)[1:], CHECK_VERBOSE="0").decode()
            reports.append(output)
            state = {"status": "completed", "input": {"command": command}, "output": output}
            if len(reports) == 3:
                state["output"] = "check-changed: PASS"
            # Nine selected files run ten individual tests.
            answer = "PASS 4 3 2 10" if len(reports) == 1 else "PASS 4 3 2 9"
            return {"task_id": task}, answer, [{"tool": "shell", "state": state}]

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["receipt"], "fixture", Path.cwd(), both_orders=True)
        verbose, compact, other_compact, other_verbose = reports
        self.assertEqual(verbose, other_verbose)
        self.assertEqual(compact, other_compact)
        self.assertEqual(verbose.splitlines()[0], compact.splitlines()[0])
        self.assertIn("4 changed files since", compact)
        self.assertEqual(verbose.count(" --check "), 3)
        self.assertEqual(verbose.count("tests/test_"), 9)
        self.assertIn("check_config_writer_inventory.py --scripts scripts/limits.py scripts/wait.py", verbose)
        self.assertIn("compile 2 files; writer inventory; unittest 9 files", compact)
        self.assertLess(len(compact), len(verbose))
        self.assertEqual([r["passed"] for r in report["baseline"]], [False, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False])

    def test_gap_triage_distinguishes_peak_from_shrink_last_gap_and_total(self):
        snapshots = []
        visits = []

        def simulate(task, project, home, model, prompt):
            counts = (project / "usage.json").read_bytes()
            snapshots.append(counts)
            usage = json.loads(counts)
            steps = usage["steps"]
            gaps = [(a["prompt"] - b["cacheRead"], i) for i, (a, b) in enumerate(pairwise(steps), 1)
                    if b["prompt"] >= a["prompt"] and a["prompt"] > b["cacheRead"]]
            peak, index = max(gaps)
            self.assertGreater(peak, gaps[-1][0])
            commands = prompt.splitlines()[1:-1]
            visits.append(len(commands))
            evidence = b"".join(flow.probe_outputs(project, commands))
            self.assertIn(b"92,762 prior-size gap", evidence)
            self.assertIn(b"shrink 81,142", evidence)
            self.assertIn(b"66,161 at step 6 (chat), prompt 71,025", evidence)
            self.assertIn(b"read 4,864; next read 71,808", evidence)
            window = usage["window"]
            facts = [window["compactionTrigger"] - window["measured"], index + 1, peak,
                     steps[index]["cacheRead"], steps[index + 1]["cacheRead"]]
            if len(visits) == 2:
                facts[2] = sum(value for value, _ in gaps)
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": cmd}}}
                     for cmd in commands]
            return {"task_id": task}, " ".join(map(str, facts)), calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["gap"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(visits, [2, 1, 1, 2])
        self.assertEqual(len(set(snapshots)), 1)
        self.assertEqual([r["passed"] for r in report["baseline"]], [True, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [False, True])

    def test_resolve_hides_paths_and_grades_the_dependent_lookup_in_order(self):
        visits = []

        def simulate(task, project, home, model, prompt):
            permissions = json.loads((home / ".config/opencode/opencode.json").read_text())["permissions"]
            group = [rule["resource"] for rule in permissions if rule["action"] == "shell"]
            self.assertNotIn("policy.py", prompt)
            self.assertNotIn("caller.py", prompt)
            visits.append(len(group))
            if len(group) == 2:
                self.assertIn(" symbol ", group[0])
                self.assertIn(" show ", group[1])
                if len(visits) == 1:
                    group.reverse()
            else:
                self.assertIn(" resolve ", group[0])
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": cmd}}}
                     for cmd in group]
            return {"task_id": task}, "12 -1 -1 60", calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["resolve"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(visits, [2, 1, 1, 2])
        self.assertEqual([r["passed"] for r in report["baseline"]], [False, True])
        self.assertTrue(all(r["passed"] for r in report["candidate"]))

    def test_symbol_grading_requires_every_permitted_command_once_even_with_the_right_answer(self):
        attempts = []
        sources = []

        def simulate(task, project, home, model, prompt):
            path = project / "display.ts"
            sources.append((path, path.read_bytes()))
            path.write_text("leftover from a previous call")
            commands = prompt.splitlines()[1:-1]
            attempts.append(len(commands))
            if len(attempts) == 1:
                commands[-1] = commands[0]  # Duplicate, leaving one location unchecked.
            calls = [{"tool": "shell", "state": {"status": "completed", "input": {"command": cmd}}}
                     for cmd in reversed(commands)]
            if len(attempts) == 3:
                calls[0]["state"]["status"] = "error"
            return {"task_id": task}, "display.ts:4 event.go:3 schedule.py:3", calls

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["symbols"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(len(set(sources)), 1)
        self.assertIn(b"formatDelay", sources[0][1])
        self.assertEqual(attempts, [3, 1, 1, 3])
        self.assertEqual([r["passed"] for r in report["baseline"]], [False, True])
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False])

    def test_both_orders_freeze_one_fixture_and_preserve_each_grade(self):
        visits = []

        def prepare(case, root, shared):
            return b"original", b"short", "Which tests?", ("two tests",)

        def simulate(task, project, home, model, prompt):
            visits.append(((project / "evidence.txt").read_bytes(), project, home, prompt))
            self.assertFalse((home / "residue").exists())
            (home / "residue").touch()
            answer = "two tests" if len(visits) != 3 else "two tests EXTRA"
            calls = [{"tool": "read", "state": {"status": "completed"}}]
            return {"task_id": task}, answer, calls

        with patch.object(flow, "inputs", side_effect=prepare) as inputs, patch.object(flow, "measure", simulate):
            report = flow.compare(["callers", "matches"], "fixture", Path.cwd(), both_orders=True)
        self.assertEqual(inputs.call_count, 2)
        self.assertEqual([v[0] for v in visits], [b"original", b"short", b"short", b"original",
                                                 b"short", b"original", b"original", b"short"])
        for group in (visits[:4], visits[4:]):
            self.assertEqual(len({v[1:] for v in group}), 1)
            self.assertFalse(group[0][1].exists())
        self.assertNotEqual(visits[0][1], visits[4][1])
        for rows in report.values():
            self.assertEqual([r["task_id"] for r in rows], [
                "callers:baseline-first", "callers:candidate-first", "matches:candidate-first", "matches:baseline-first",
            ])
        self.assertTrue(all(row["passed"] for row in report["baseline"]))
        self.assertEqual([r["passed"] for r in report["candidate"]], [True, False, True, True])

    def test_default_run_uses_real_definition_evidence_and_requires_one_successful_read(self):
        observations = []

        def simulate(task, project, home, model, prompt):
            data = (project / "evidence.txt").read_bytes()
            observations.append(data)
            status = "error" if len(observations) == 1 else "completed"
            return {"task_id": task}, "false true false", [{"tool": "read", "state": {"status": status}}]

        with patch.object(flow, "measure", simulate):
            report = flow.compare(["definition"], "fixture", Path.cwd())
        self.assertEqual(report["baseline"], [{"task_id": "definition", "passed": False}])
        self.assertEqual(report["candidate"], [{"task_id": "definition", "passed": True}])
        self.assertIn(b"ColdWindow", observations[0])
        self.assertNotIn(b"ColdWindow", observations[1])
        for data in observations:
            self.assertIn(b"size >= 4096 and hits * 4 >= size * 3", data)
