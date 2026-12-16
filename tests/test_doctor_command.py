from __future__ import annotations

import json
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from threading import Event, Lock
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import doctor_command  # type: ignore


class DoctorCommandTest(unittest.TestCase):
    def test_check_commands_point_to_existing_scripts(self) -> None:
        for entry in doctor_command.CHECKS:
            with self.subTest(check=entry["name"]):
                self.assertTrue(Path(entry["command"][1]).is_file())

    def test_full_run_drains_checks_before_stateful_and_unknown_probes(self) -> None:
        entries = list(doctor_command.CHECKS)
        entries.insert(2, {"name": "unclassified", "kind": "doctor-json"})
        names = [entry["name"] for entry in entries]
        exclusive = {"bg", "memory-lifecycle", "memory", "unclassified"}
        started: set[str] = set()
        finished: set[str] = set()
        lock = Lock()
        devtools_done = Event()

        def probe(entry: dict) -> dict:
            name = entry["name"]
            with lock:
                if name in exclusive:
                    self.assertEqual(set(names[: names.index(name)]), finished)
                    self.assertEqual(started, finished)
                self.assertFalse((started - finished) & exclusive)
                started.add(name)
                self.assertLessEqual(len(started - finished), 3)
            if name == "quality":
                self.assertTrue(devtools_done.wait(5), "independent checks did not overlap")
            with lock:
                finished.add(name)
            if name == "devtools":
                devtools_done.set()
            return {"name": name, "ok": True, "report": {"warnings": [name]}}

        output = StringIO()
        with (
            patch.object(doctor_command, "CHECKS", entries),
            patch.object(doctor_command, "run_check", side_effect=probe),
            redirect_stdout(output),
        ):
            code = doctor_command.main(["run", "--json"])
        self.assertEqual(0, code)
        data = json.loads(output.getvalue())
        self.assertEqual(names, [check["name"] for check in data["checks"]])
        self.assertEqual([f"{name}: {name}" for name in names], data["warnings"])

    def test_ops_timeout_does_not_drop_later_failures_or_reorder_results(self) -> None:
        ship_done = Event()

        def child(
            command: list[str], *, timeout: int, **kwargs: object
        ) -> subprocess.CompletedProcess:
            script = Path(command[1]).name
            if script == "delivery_command.py":
                self.assertTrue(ship_done.wait(5), "ship did not start during delivery")
                raise subprocess.TimeoutExpired(command, timeout, output=b"partial")
            if script == "ship_command.py":
                ship_done.set()
                return subprocess.CompletedProcess(command, 0, "invalid JSON", "")
            return subprocess.CompletedProcess(command, 0, '{"result":"PASS"}', "")

        output = StringIO()
        with (
            patch.object(doctor_command.subprocess, "run", side_effect=child),
            redirect_stdout(output),
        ):
            code = doctor_command.main(["run", "--profile", "ops", "--json", "--brief"])
        self.assertEqual(1, code)
        data = json.loads(output.getvalue())
        self.assertEqual(["delivery", "ship"], data["ops_readiness"]["failing"])
        delivery, ship, train, hotfix = data["checks"]
        self.assertTrue(delivery["timeout"])
        self.assertEqual(30, delivery["timeout_seconds"])
        self.assertIn("parse_error", ship)
        self.assertTrue(train["ok"])
        self.assertTrue(hotfix["ok"])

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

if __name__ == "__main__":
    unittest.main()
