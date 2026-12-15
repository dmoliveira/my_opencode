from __future__ import annotations

import argparse
import copy
import errno
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import background_task_runtime as bg
import task_lease_command as leases

SCOPE = "dmoliveira/my_opencode"
TASK = "task_129"
SESSION = "session_74"
SYNTHETIC_FINGERPRINT = "a" * 64


class BackgroundTaskManagerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="bg-manager-")
        self.root = Path(self.temporary.name)
        self.bg_root = self.root / "bg"
        self.env = {
            **os.environ,
            "MY_OPENCODE_BG_DIR": str(self.bg_root),
            "MY_OPENCODE_BG_NOTIFICATIONS_ENABLED": "0",
        }

    def tearDown(self) -> None:
        self.temporary.cleanup()

    @contextmanager
    def patched_store(self):
        with patch.dict(os.environ, self.env, clear=False):
            yield

    def lease_paths(self) -> tuple[Path, Path]:
        config_path = self.root / "config.sqlite.yaml"
        config_path.write_text("database:\n  backend: sqlite\n", encoding="utf-8")
        return self.root / "leases.json", config_path

    def source_runner(self, config_path: Path):
        def run(_arguments: list[str], operation: str) -> dict[str, object]:
            if operation == "task_lease_codememory_doctor":
                return {
                    "status": "ok",
                    "runtime_ready": True,
                    "config_path": str(config_path.resolve()),
                    "backend": "sqlite",
                    "database_path": str(self.root / "codememory.sqlite3"),
                    "database_url_scheme": None,
                }
            if operation == "task_lease_codememory_current":
                return {
                    "scope_key": SCOPE,
                    "worktree_path": str(ROOT.resolve()),
                    "session_id": SESSION,
                    "session_outcome": "active",
                    "session_stale": False,
                    "task_id": TASK,
                }
            if operation == "task_lease_codememory_get":
                return {
                    "id": TASK,
                    "type": "task",
                    "scope_key": SCOPE,
                    "status": "doing",
                }
            raise AssertionError(f"unexpected operation: {operation}")

        return run

    def enqueue_lease(
        self,
        command: list[str],
        *,
        max_attempts: int = 1,
        retry_safe: bool = False,
        max_log_bytes: int = bg.DEFAULT_MAX_LOG_BYTES,
        ttl_seconds: int = 3,
    ) -> tuple[dict, Path]:
        state_path, config_path = self.lease_paths()
        job = bg.enqueue_job(
            command,
            cwd_value=str(ROOT),
            labels=[],
            timeout_seconds=5,
            stale_after_seconds=10,
            lease_request={
                "task_id": TASK,
                "session_id": SESSION,
                "owner": "opencode",
                "scope": SCOPE,
                "codememory_config": str(config_path),
                "worktree_path": str(ROOT),
                "oc_bin": "oc",
                "state_path": str(state_path),
                "ttl_seconds": ttl_seconds,
            },
            retry_policy={
                "max_attempts": max_attempts,
                "retry_safe": retry_safe,
            },
            max_log_bytes=max_log_bytes,
        )
        assert job is not None
        return job, config_path

    def reserve_and_claim(
        self, job: dict, config_path: Path
    ) -> tuple[bg.LeaseIdentity, dict]:
        with patch.object(
            bg,
            "make_oc_runner",
            return_value=self.source_runner(config_path),
        ):
            _, leased, _ = bg._reserve_jobs(
                job_id=job["id"], max_jobs=1, lease_max_concurrency=1
            )
            identity, status = bg._claim_reserved_attempt(leased[0])
        self.assertEqual("starting", status)
        assert identity is not None
        current = bg._snapshot_job(job["id"])
        assert current is not None
        return identity, current

    def run_bg(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "background_task_manager.py"), *arguments],
            cwd=ROOT,
            env=self.env,
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )

    def enqueue(self, *command: str, timeout_seconds: int = 10) -> str:
        result = self.run_bg(
            "enqueue",
            "--timeout-seconds",
            str(timeout_seconds),
            "--",
            *command,
        )
        self.assertEqual(0, result.returncode, result.stderr)
        for line in result.stdout.splitlines():
            if line.startswith("id: "):
                return line.removeprefix("id: ").strip()
        self.fail(f"enqueue did not return an id: {result.stdout}")

    def read_job(self, job_id: str) -> dict:
        result = self.run_bg("read", job_id, "--json")
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)["job"]

    def cancel(self, job_id: str, *expected_statuses: str) -> int:
        # Workers may be active. Keep the capture local to the task manager.
        output = StringIO()
        with patch.object(bg, "print", partial(print, file=output), create=True):
            result = bg.command_cancel(argparse.Namespace(id=job_id))
        self.assertIn(
            output.getvalue().splitlines(),
            [[f"id: {job_id}", f"status: {status}"] for status in expected_statuses],
        )
        return result

    def test_jobs_transaction_does_not_commit_failed_mutation(self) -> None:
        jobs_path = self.bg_root / "jobs.json"
        with self.patched_store():
            bg.ensure_store()
            before = jobs_path.read_bytes()
            with (
                self.assertRaisesRegex(RuntimeError, "stop"),
                bg.locked_jobs(writeback=True) as data,
            ):
                data["jobs"].append({"id": "must-not-commit"})
                raise RuntimeError("stop")
            self.assertEqual(before, jobs_path.read_bytes())

    def test_store_switch_takes_effect_only_after_locked_writeback(self) -> None:
        second = self.root / "second"
        with self.patched_store():
            with bg.locked_jobs() as data:
                data["jobs"].append({"id": "first"})
                os.environ["MY_OPENCODE_BG_DIR"] = str(second)
            self.assertFalse(second.exists())
            with bg.locked_jobs(writeback=False) as data:
                self.assertEqual([], data["jobs"])
            self.assertTrue((second / "jobs.json").is_file())
        first = json.loads((self.bg_root / "jobs.json").read_text())
        self.assertEqual([{"id": "first"}], first["jobs"])

    def test_workflow_handoff_and_status_follow_the_selected_store(self) -> None:
        import workflow_runtime as workflow

        second = self.root / "second"
        with self.patched_store(), patch.object(subprocess, "Popen") as spawn:
            spawn.return_value.pid = 42
            for root in (self.bg_root, second):
                os.environ["MY_OPENCODE_BG_DIR"] = str(root)
                job = workflow.start_background_job(
                    tokens=["synthetic"], cwd_value=str(self.root), labels=[]
                )
                assert job is not None
                self.assertEqual(42, job["worker_pid"])
                self.assertEqual(root / "runs", Path(job["log_path"]).parent)
                self.assertEqual("queued", workflow.background_job_status(job["id"]))
                self.assertEqual(
                    [sys.executable, str(SCRIPTS / "background_task_manager.py"),
                     "run", "--id", job["id"]],
                    spawn.call_args.args[0],
                )
                self.assertEqual(str(root), spawn.call_args.kwargs["env"]["MY_OPENCODE_BG_DIR"])
            os.environ["MY_OPENCODE_BG_DIR"] = str(self.bg_root)
            self.assertEqual("unknown", workflow.background_job_status(job["id"]))

    def test_relative_store_survives_gate_change_of_directory(self) -> None:
        project = self.root / "project"
        project.mkdir()
        env = {**self.env, "MY_OPENCODE_BG_DIR": "bg"}

        def run(*args: str) -> str:
            result = subprocess.run(
                [sys.executable, "-I", str(SCRIPTS / "background_task_manager.py"), *args],
                cwd=self.root, env=env, stdin=subprocess.DEVNULL,
                capture_output=True, text=True, timeout=15, check=False,
            )
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)
            return result.stdout

        text = run("enqueue", "--cwd", str(project), "--", sys.executable, "-c", "print('ok')")
        job_id = text.splitlines()[0].removeprefix("id: ")
        run("run", "--id", job_id)
        job = json.loads(run("read", job_id, "--json"))["job"]
        self.assertEqual("completed", job["status"])
        self.assertEqual("ok", Path(job["log_path"]).read_text().strip())
        self.assertFalse((project / "bg").exists())

    def test_atomic_publish_reports_post_replace_commit_ambiguity(self) -> None:
        target = self.root / "state.json"
        with (
            patch.object(bg.os, "fsync", side_effect=[None, OSError("dir sync")]),
            self.assertRaises(bg.BackgroundStoreError) as raised,
        ):
            bg._atomic_write_json(target, {"version": 1})
        self.assertEqual("bg_store_commit_indeterminate", raised.exception.reason_code)
        self.assertEqual({"version": 1}, json.loads(target.read_text(encoding="utf-8")))

    def test_gate_marker_failure_never_executes_command(self) -> None:
        read_fd, write_fd = os.pipe()
        os.close(write_fd)
        with (
            patch.object(
                bg,
                "_write_gate_marker",
                side_effect=bg.BackgroundStoreError(
                    "bg_store_write_failed", "failed"
                ),
            ),
            self.assertRaises(bg.BackgroundStoreError),
        ):
            bg._run_lease_gate(
                    read_fd,
                    self.root / "gate.json",
                    "bg_test",
                    "attempt_test",
                "raise AssertionError('must not execute')",
            )

    def test_zombie_only_linux_group_is_not_executable_liveness(self) -> None:
        with (
            patch.object(bg.os, "killpg"),
            patch.object(
                bg, "_linux_process_group_has_executable_members", return_value=False
            ),
        ):
            self.assertFalse(bg.is_process_group_alive(12345))
        with (
            patch.object(bg.os, "killpg"),
            patch.object(
                bg, "_linux_process_group_has_executable_members", return_value=True
            ),
        ):
            self.assertTrue(bg.is_process_group_alive(12345))

    def test_linux_group_classifier_requires_positive_complete_evidence(self) -> None:
        parsed = bg._parse_linux_process_stat(
            b"123 (worker with spaces) Z 1 123 123 0 0 0"
        )
        self.assertEqual(("Z", 123), parsed)
        self.assertEqual(
            ("Z", 123),
            bg._parse_linux_process_stat(
                b"123 (worker-\xff-name) Z 1 123 123 0 0 0"
            ),
        )
        self.assertIsNone(bg._parse_linux_process_stat(b"malformed"))
        self.assertFalse(
            bg._classify_linux_process_group(123, [("Z", 123)], uncertain=False)
        )
        self.assertTrue(
            bg._classify_linux_process_group(123, [("S", 123)], uncertain=False)
        )
        self.assertIsNone(
            bg._classify_linux_process_group(123, [("Z", 123)], uncertain=True)
        )
        self.assertIsNone(
            bg._classify_linux_process_group(123, [("Z", 999)], uncertain=False)
        )

    def test_linux_live_leader_proves_liveness_without_enumerating_other_jobs(self) -> None:
        leader = self.root / "123" / "stat"
        leader.parent.mkdir()
        leader.write_bytes(b"123 (worker) S 1 123 123")
        with (
            patch.object(bg.sys, "platform", "linux"),
            patch.object(bg, "Path", return_value=self.root),
            patch.object(bg.os, "scandir", side_effect=AssertionError("unneeded scan")),
        ):
            self.assertTrue(bg._linux_process_group_has_executable_members(123))

    def test_linux_group_still_checks_descendants_and_uncertainty(self) -> None:
        leader = self.root / "123" / "stat"
        member = self.root / "456" / "stat"
        leader.parent.mkdir()
        member.parent.mkdir()

        def paths(*parts):
            return self.root if parts == ("/proc",) else Path(*parts)

        with patch.object(bg.sys, "platform", "linux"), patch.object(bg, "Path", paths):
            leader.write_bytes(b"123 (worker) Z 1 123 123")
            member.write_bytes(b"456 (child) S 1 123 123")
            self.assertTrue(bg._linux_process_group_has_executable_members(123))
            member.write_bytes(b"456 (child) Z 1 123 123")
            self.assertFalse(bg._linux_process_group_has_executable_members(123))
            leader.write_bytes(b"123 (reused) S 1 999 999")
            self.assertFalse(bg._linux_process_group_has_executable_members(123))
            leader.write_bytes(b"malformed")
            self.assertIsNone(bg._linux_process_group_has_executable_members(123))
            leader.unlink()
            member.write_bytes(b"456 (child) S 1 123 123")
            self.assertTrue(bg._linux_process_group_has_executable_members(123))

    def test_liveness_checks_treat_only_esrch_as_absent(self) -> None:
        for error_number, expected in (
            (errno.ESRCH, False),
            (errno.EPERM, True),
            (errno.EIO, True),
        ):
            with self.subTest(check="pid", error_number=error_number), patch.object(
                bg.os,
                "kill",
                side_effect=OSError(error_number, "test liveness"),
            ):
                self.assertEqual(expected, bg.is_pid_alive(12345))
            with self.subTest(check="group", error_number=error_number):
                with (
                    patch.object(
                        bg.os,
                        "killpg",
                        side_effect=OSError(error_number, "test liveness"),
                    ),
                    patch.object(
                        bg,
                        "_linux_process_group_has_executable_members",
                    ) as classifier,
                ):
                    self.assertEqual(expected, bg.is_process_group_alive(12345))
                classifier.assert_not_called()

    def test_termination_proof_actions_are_explicit(self) -> None:
        for action, expected in (
            ("already-stopped", True),
            ("not-found", True),
            ("terminated", True),
            ("killed", True),
            ("identity-mismatch", False),
            ("kill-pending", False),
            ("signal-failed", False),
            ("unknown-action", False),
        ):
            with self.subTest(action=action):
                self.assertEqual(expected, bg.termination_proves_containment(action))

    def test_terminate_process_only_confirms_esrch_signal_errors(self) -> None:
        with (
            patch.object(bg, "is_process_group_alive", return_value=True),
            patch.object(
                bg.os,
                "killpg",
                side_effect=OSError(errno.ESRCH, "missing process group"),
            ),
        ):
            self.assertEqual("not-found", bg.terminate_process(12345, 12345))
        for error_number in (errno.EPERM, errno.EIO):
            with (
                self.subTest(signal="SIGTERM", error_number=error_number),
                patch.object(bg, "is_process_group_alive", return_value=True),
                patch.object(
                    bg.os,
                    "killpg",
                    side_effect=OSError(error_number, "signal failed"),
                ),
            ):
                self.assertEqual(
                    "signal-failed",
                    bg.terminate_process(12345, 12345),
                )
        with (
            patch.object(bg, "is_process_group_alive", return_value=True),
            patch.object(
                bg.os,
                "killpg",
                side_effect=[
                    None,
                    OSError(errno.ESRCH, "missing after SIGTERM"),
                ],
            ),
        ):
            self.assertEqual(
                "terminated",
                bg.terminate_process(12345, 12345, grace_seconds=0),
            )
        for error_number in (errno.EPERM, errno.EIO):
            with (
                self.subTest(signal="SIGKILL", error_number=error_number),
                patch.object(bg, "is_process_group_alive", return_value=True),
                patch.object(
                    bg.os,
                    "killpg",
                    side_effect=[
                        None,
                        OSError(error_number, "signal failed after SIGTERM"),
                    ],
                ),
            ):
                self.assertEqual(
                    "signal-failed",
                    bg.terminate_process(12345, 12345, grace_seconds=0),
                )

    def test_worker_reaps_its_leader_before_deciding_whether_to_escalate(self) -> None:
        # Model a platform where an exited leader remains in the group until
        # its Popen handle collects the exit status.
        def check_group(descendant: bool) -> None:
            sent = []
            leader_reaped = False

            def poll():
                nonlocal leader_reaped
                leader_reaped = bool(sent)
                return -signal.SIGTERM if leader_reaped else None

            def group_alive(_pgid):
                return not leader_reaped or (descendant and signal.SIGKILL not in sent)

            with (
                patch.object(bg, "is_process_group_alive", side_effect=group_alive),
                patch.object(bg, "process_group_identity_matches", return_value=True),
                patch.object(bg.os, "killpg", side_effect=lambda _, sig: sent.append(sig)),
            ):
                action = bg._terminate_child_group(
                    SimpleNamespace(pid=12345, poll=poll),
                    SYNTHETIC_FINGERPRINT,
                    grace_seconds=0,
                )
                self.assertEqual("killed" if descendant else "terminated", action)
                self.assertEqual(
                    [signal.SIGTERM, signal.SIGKILL] if descendant else [signal.SIGTERM],
                    sent,
                )

        for descendant in (False, True):
            with self.subTest(descendant=descendant):
                check_group(descendant)

    def test_worker_rechecks_group_identity_after_reaping_the_leader(self) -> None:
        with (
            patch.object(bg, "is_process_group_alive", return_value=True),
            patch.object(bg, "process_group_identity_matches", side_effect=[True, False]),
            patch.object(bg.os, "killpg") as send,
        ):
            leader = SimpleNamespace(pid=12345, poll=lambda: -signal.SIGTERM if send.called else None)
            result = bg._terminate_child_group(leader, SYNTHETIC_FINGERPRINT, grace_seconds=0)
            self.assertEqual("identity-mismatch", result)
            send.assert_called_once_with(12345, signal.SIGTERM)

    def test_concurrent_runners_execute_one_legacy_reservation(self) -> None:
        marker = self.root / "executions.txt"
        job_id = self.enqueue(
            sys.executable,
            "-c",
            (
                "import pathlib,time; "
                f"p=pathlib.Path({str(marker)!r}); "
                "time.sleep(0.4); "
                "p.write_text((p.read_text() if p.exists() else '')+'run\\n')"
            ),
        )
        command = [
            sys.executable,
            str(SCRIPTS / "background_task_manager.py"),
            "run",
            "--id",
            job_id,
        ]
        first = subprocess.Popen(
            command,
            cwd=ROOT,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        second = subprocess.Popen(
            command,
            cwd=ROOT,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        first.communicate(timeout=10)
        second.communicate(timeout=10)
        self.assertEqual("run\n", marker.read_text(encoding="utf-8"))
        self.assertEqual("completed", self.read_job(job_id)["status"])

    def test_legacy_natural_exit_contains_background_descendants(self) -> None:
        child_pid_path = self.root / "legacy-child.pid"
        child_code = "import time; time.sleep(30)"
        parent_code = (
            "import pathlib,subprocess,sys; "
            f"p=subprocess.Popen([sys.executable,'-c',{child_code!r}]); "
            f"pathlib.Path({str(child_pid_path)!r}).write_text(str(p.pid))"
        )
        job_id = self.enqueue(sys.executable, "-c", parent_code)
        result = self.run_bg("run", "--id", job_id)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual("completed", self.read_job(job_id)["status"])
        child_pid = int(child_pid_path.read_text(encoding="utf-8"))
        for _ in range(100):
            if not bg.is_pid_alive(child_pid):
                break
            time.sleep(0.03)
        self.assertFalse(bg.is_pid_alive(child_pid))

    def test_cancellation_cannot_be_overwritten_by_runner(self) -> None:
        marker = self.root / "completed.txt"
        child_pid_path = self.root / "cancel-child.pid"
        job_id = self.enqueue(
            sys.executable,
            "-c",
            (
                "import pathlib,subprocess,sys,time; "
                "child=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)']); "
                f"pathlib.Path({str(child_pid_path)!r}).write_text(str(child.pid)); "
                "time.sleep(30); "
                f"pathlib.Path({str(marker)!r}).write_text('completed')"
            ),
            timeout_seconds=60,
        )
        runner = subprocess.Popen(
            [
                sys.executable,
                str(SCRIPTS / "background_task_manager.py"),
                "run",
                "--id",
                job_id,
            ],
            cwd=ROOT,
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for _ in range(100):
            job = self.read_job(job_id)
            if job.get("status") == "running" and job.get("pid"):
                break
            time.sleep(0.03)
        else:
            runner.kill()
            self.fail("runner did not publish a PID")
        for _ in range(100):
            if child_pid_path.exists():
                break
            time.sleep(0.03)
        else:
            runner.kill()
            self.fail("command did not publish its child PID")

        cancelled = self.run_bg("cancel", job_id)
        self.assertEqual(0, cancelled.returncode, cancelled.stderr)
        runner.communicate(timeout=10)
        self.assertEqual("cancelled", self.read_job(job_id)["status"])
        self.assertFalse(marker.exists())
        child_pid = int(child_pid_path.read_text(encoding="utf-8"))
        for _ in range(100):
            if not bg.is_pid_alive(child_pid):
                break
            time.sleep(0.03)
        self.assertFalse(bg.is_pid_alive(child_pid))

    def test_cancel_containment_failure_stays_reconciling(self) -> None:
        job_id = self.enqueue(sys.executable, "-c", "pass")
        jobs_path = self.bg_root / "jobs.json"
        with self.patched_store():
            with bg.locked_jobs(writeback=True) as data:
                job = bg.find_job(data, job_id)
                assert job is not None
                job.update(
                    {
                        "status": "running",
                        "pid": 12345,
                        "pgid": 12345,
                        "process_start_fingerprint": SYNTHETIC_FINGERPRINT,
                        "run_token": "reserved",
                    }
                )
            with (
                patch.object(bg, "terminate_process", return_value="signal-failed"),
                patch.object(
                    bg,
                    "is_process_group_alive",
                    side_effect=AssertionError("must not re-probe containment"),
                ),
            ):
                self.assertEqual(1, self.cancel(job_id, "reconciling"))
            job = json.loads(jobs_path.read_text(encoding="utf-8"))["jobs"][0]
            self.assertEqual("reconciling", job["status"])
            self.assertEqual(12345, job["pgid"])

    def test_cancel_accepts_proven_containment_without_recheck(self) -> None:
        job_id = self.enqueue(sys.executable, "-c", "pass")
        jobs_path = self.bg_root / "jobs.json"
        with self.patched_store():
            with bg.locked_jobs(writeback=True) as data:
                job = bg.find_job(data, job_id)
                assert job is not None
                job.update(
                    {
                        "status": "running",
                        "pid": 12345,
                        "pgid": 12345,
                        "process_start_fingerprint": SYNTHETIC_FINGERPRINT,
                        "run_token": "reserved",
                    }
                )
            with (
                patch.object(bg, "terminate_process", return_value="terminated"),
                patch.object(
                    bg,
                    "is_process_group_alive",
                    side_effect=AssertionError("must not re-probe containment"),
                ),
            ):
                self.assertEqual(0, self.cancel(job_id, "cancelled"))
            job = json.loads(jobs_path.read_text(encoding="utf-8"))["jobs"][0]
            self.assertEqual("cancelled", job["status"])
            self.assertIsNone(job["pid"])
            self.assertIsNone(job["pgid"])

    def test_cleanup_accepts_proven_containment_without_recheck(self) -> None:
        job_id = self.enqueue(sys.executable, "-c", "pass")
        with self.patched_store():
            with bg.locked_jobs(writeback=True) as data:
                job = bg.find_job(data, job_id)
                assert job is not None
                job.update(
                    {
                        "status": "running",
                        "pid": 12345,
                        "pgid": 12345,
                        "started_at": "2000-01-01T00:00:00Z",
                        "process_start_fingerprint": SYNTHETIC_FINGERPRINT,
                    }
                )
                with (
                    patch.object(bg, "terminate_process", return_value="killed"),
                    patch.object(
                        bg,
                        "is_process_group_alive",
                        side_effect=AssertionError("must not re-probe containment"),
                    ),
                ):
                    result = bg.cleanup_jobs(data)
            self.assertEqual(1, result["stale_cancelled"])
            current = bg._snapshot_job(job_id)
            assert current is not None
            self.assertEqual("cancelled", current["status"])

    def test_attempt_containment_accepts_proven_action_without_recheck(self) -> None:
        with (
            patch.object(bg, "terminate_process", return_value="already-stopped"),
            patch.object(
                bg,
                "is_process_group_alive",
                side_effect=AssertionError("must not re-probe containment"),
            ),
        ):
            self.assertTrue(
                bg._contain_attempt_process(
                    {
                        "pid": 12345,
                        "pgid": 12345,
                        "process_start_fingerprint": SYNTHETIC_FINGERPRINT,
                    }
                )
            )

    def test_legacy_settlement_accepts_proven_containment_without_recheck(self) -> None:
        with self.patched_store():
            job = bg.enqueue_job(
                [sys.executable, "-c", "pass"],
                cwd_value=str(ROOT),
                labels=[],
                timeout_seconds=5,
                stale_after_seconds=10,
            )
            assert job is not None
            legacy, _, _ = bg._reserve_jobs(
                job_id=job["id"], max_jobs=1, lease_max_concurrency=1
            )
            with (
                patch.object(bg, "terminate_process", return_value="terminated"),
                patch.object(
                    bg,
                    "is_process_group_alive",
                    side_effect=AssertionError("must not re-probe containment"),
                ),
            ):
                status, exit_code = bg._run_single_job(legacy[0])
            self.assertEqual(("completed", 0), (status, exit_code))

    def test_lease_settlement_accepts_proven_containment_without_recheck(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease([sys.executable, "-c", "pass"])
            with patch.object(
                bg,
                "make_oc_runner",
                return_value=self.source_runner(config_path),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                with (
                    patch.object(
                        bg, "terminate_process", return_value="terminated"
                    ),
                    patch.object(
                        bg,
                        "is_process_group_alive",
                        side_effect=AssertionError("must not re-probe containment"),
                    ),
                ):
                    status, exit_code = bg._run_lease_job(leased[0])
            self.assertEqual(("completed", 0), (status, exit_code))

    def test_cancel_between_legacy_spawn_and_pid_publish_never_opens_gate(self) -> None:
        command_marker = self.root / "legacy-command-ran"
        spawned = threading.Event()
        proceed = threading.Event()
        with self.patched_store():
            job = bg.enqueue_job(
                [
                    sys.executable,
                    "-c",
                    f"import pathlib; pathlib.Path({str(command_marker)!r}).write_text('ran')",
                ],
                cwd_value=str(ROOT),
                labels=[],
                timeout_seconds=10,
                stale_after_seconds=30,
            )
            assert job is not None
            legacy, _, _ = bg._reserve_jobs(
                job_id=job["id"], max_jobs=1, lease_max_concurrency=1
            )
            real_publish = bg._publish_legacy_process

            def delayed_publish(*args, **kwargs):
                spawned.set()
                self.assertTrue(proceed.wait(timeout=5))
                return real_publish(*args, **kwargs)

            with (
                patch.object(bg, "_publish_legacy_process", side_effect=delayed_publish),
                ThreadPoolExecutor(max_workers=1) as executor,
            ):
                future = executor.submit(bg._run_single_job, legacy[0])
                self.assertTrue(spawned.wait(timeout=5))
                self.assertEqual(1, self.cancel(job["id"], "reconciling"))
                during = bg._snapshot_job(job["id"])
                assert during is not None
                self.assertEqual("reconciling", during["status"])
                self.assertTrue(during["run_token"])
                proceed.set()
                self.assertEqual("cancelled", future.result(timeout=10)[0])
            self.assertFalse(command_marker.exists())
            final = bg._snapshot_job(job["id"])
            assert final is not None
            self.assertEqual("cancelled", final["status"])

    def test_stale_cleanup_during_legacy_pid_publish_never_opens_gate(self) -> None:
        command_marker = self.root / "stale-command-ran"
        spawned = threading.Event()
        proceed = threading.Event()
        with self.patched_store():
            job = bg.enqueue_job(
                [
                    sys.executable,
                    "-c",
                    f"import pathlib; pathlib.Path({str(command_marker)!r}).write_text('ran')",
                ],
                cwd_value=str(ROOT),
                labels=[],
                timeout_seconds=10,
                stale_after_seconds=1,
            )
            assert job is not None
            legacy, _, _ = bg._reserve_jobs(
                job_id=job["id"], max_jobs=1, lease_max_concurrency=1
            )
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored["started_at"] = "2000-01-01T00:00:00Z"
            real_publish = bg._publish_legacy_process

            def delayed_publish(*args, **kwargs):
                spawned.set()
                self.assertTrue(proceed.wait(timeout=5))
                return real_publish(*args, **kwargs)

            with (
                patch.object(bg, "_publish_legacy_process", side_effect=delayed_publish),
                ThreadPoolExecutor(max_workers=1) as executor,
            ):
                future = executor.submit(bg._run_single_job, legacy[0])
                self.assertTrue(spawned.wait(timeout=5))
                with bg.locked_jobs(writeback=True) as data:
                    cleanup = bg.cleanup_jobs(data)
                self.assertEqual(1, cleanup["stale_reconciling"])
                during = bg._snapshot_job(job["id"])
                assert during is not None
                self.assertEqual("reconciling", during["status"])
                self.assertTrue(during["run_token"])
                proceed.set()
                self.assertEqual("cancelled", future.result(timeout=10)[0])
            self.assertFalse(command_marker.exists())

    def test_lease_capacity_is_separate_and_atomic(self) -> None:
        with self.patched_store(), patch.object(bg, "LEASE_EXECUTION_ENABLED", True):
            for value in ("one", "two", "three"):
                self.enqueue_lease([sys.executable, "-c", f"print({value!r})"])
            legacy, leased, _ = bg._reserve_jobs(
                job_id=None,
                max_jobs=None,
                lease_max_concurrency=2,
            )
            self.assertEqual([], legacy)
            self.assertEqual(2, len(leased))
            _, second, _ = bg._reserve_jobs(
                job_id=None,
                max_jobs=None,
                lease_max_concurrency=2,
            )
            self.assertEqual([], second)

    def test_lease_job_writes_gate_receipt_and_bounded_log(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "print('x' * 4096)"],
                max_log_bytes=128,
            )
            with patch.object(
                bg,
                "make_oc_runner",
                return_value=self.source_runner(config_path),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"],
                    max_jobs=1,
                    lease_max_concurrency=2,
                )
                status, exit_code = bg._run_lease_job(leased[0])
            self.assertEqual(("completed", 0), (status, exit_code))
            completed = bg._snapshot_job(job["id"])
            assert completed is not None
            self.assertEqual("completed", completed["status"])
            self.assertEqual("succeeded", completed["attempts"][0]["status"])
            self.assertTrue(completed["attempts"][0]["log_truncated"])
            self.assertEqual(
                "effect_possible",
                json.loads(
                    Path(completed["attempts"][0]["gate_path"]).read_text(
                        encoding="utf-8"
                    )
                )["state"],
            )
            receipt = json.loads(
                Path(completed["attempts"][0]["receipt_path"]).read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual("terminal", receipt["status"])
            self.assertEqual("succeeded", receipt["attempt_status"])
            self.assertLessEqual(Path(completed["log_path"]).stat().st_size, 128)
            self.assertEqual(
                0,
                leases.lease_status(state_path=self.root / "leases.json")["count"],
            )

    def test_retry_keeps_failed_attempts_terminal(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "raise SystemExit(7)"],
                max_attempts=2,
                retry_safe=True,
            )
            with patch.object(
                bg,
                "make_oc_runner",
                return_value=self.source_runner(config_path),
            ):
                _, first, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                self.assertEqual("queued", bg._run_lease_job(first[0])[0])
                after_first = bg._snapshot_job(job["id"])
                assert after_first is not None
                self.assertEqual("failed", after_first["attempts"][0]["status"])
                _, second, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                self.assertEqual("failed", bg._run_lease_job(second[0])[0])
            final = bg._snapshot_job(job["id"])
            assert final is not None
            self.assertEqual("failed", final["status"])
            self.assertEqual(["failed", "failed"], [a["status"] for a in final["attempts"]])

    def test_heartbeat_loss_quarantines_effect_possible_attempt(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "import time; time.sleep(2)"],
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "heartbeat_lease",
                    side_effect=leases.TaskLeaseError(
                        "task_lease_holder_mismatch", "lost"
                    ),
                ),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, _ = bg._run_lease_job(leased[0])
            self.assertEqual("reconciling", status)
            current = bg._snapshot_job(job["id"])
            assert current is not None
            self.assertEqual("reconciling", current["status"])
            self.assertEqual("unknown", current["attempts"][0]["status"])

    def test_heartbeat_projection_lock_timeout_marks_keeper_lost(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease([sys.executable, "-c", "pass"])
            identity, current = self.reserve_and_claim(job, config_path)
            attempt = bg.current_attempt(current)
            assert attempt is not None
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored_attempt = bg.current_attempt(stored)
                assert stored_attempt is not None
                stored_attempt["status"] = "running"
            keeper = bg._LeaseHeartbeatKeeper(
                job["id"],
                str(attempt["id"]),
                identity,
                ttl_seconds=1,
                state_path=self.root / "leases.json",
            )

            def timeout_commit(*_args, **kwargs):
                self.assertEqual(
                    keeper.lock_timeout, kwargs.get("lock_timeout_seconds")
                )
                raise leases.TaskLeaseError(
                    "task_lease_lock_timeout", "forced contention"
                )

            with patch.object(
                bg, "guarded_local_commit", side_effect=timeout_commit
            ):
                keeper.start()
                keeper.stop()
            self.assertTrue(keeper.lease_lost)
            self.assertFalse(keeper.superseded)
            bg._best_effort_release(identity, self.root / "leases.json")

    def test_unexpected_periodic_heartbeat_failure_marks_keeper_lost(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease([sys.executable, "-c", "pass"])
            identity, current = self.reserve_and_claim(job, config_path)
            attempt = bg.current_attempt(current)
            assert attempt is not None
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored_attempt = bg.current_attempt(stored)
                assert stored_attempt is not None
                stored_attempt["status"] = "running"

            real_heartbeat = bg.heartbeat_lease
            calls = 0

            def fail_after_initial(*args, **kwargs):
                nonlocal calls
                calls += 1
                if calls > 1:
                    raise RuntimeError("unexpected heartbeat failure")
                return real_heartbeat(*args, **kwargs)

            keeper = bg._LeaseHeartbeatKeeper(
                job["id"],
                str(attempt["id"]),
                identity,
                ttl_seconds=1,
                state_path=self.root / "leases.json",
            )
            with (
                patch.object(bg, "heartbeat_lease", side_effect=fail_after_initial),
                patch.object(keeper._stop, "wait", wraps=keeper._stop.wait) as scheduled,
            ):
                keeper.start()
                try:
                    self.assertTrue(keeper._lease_lost.wait(timeout=3))
                finally:
                    keeper.stop()
            # Check the real renewal schedule independently of the controlled
            # lease clock used to exercise slow settlement.
            scheduled.assert_called_once()
            (delay,) = scheduled.call_args.args
            self.assertGreater(delay, 0)
            self.assertLess(delay, keeper.ttl_seconds)
            self.assertGreaterEqual(calls, 2)
            self.assertTrue(keeper.lease_lost)
            self.assertFalse(keeper.superseded)
            bg._best_effort_release(identity, self.root / "leases.json")

    def test_unexpected_periodic_heartbeat_failure_contains_worker(self) -> None:
        started = self.root / "worker-started"
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [
                    sys.executable,
                    "-c",
                    f"import pathlib,time; pathlib.Path({str(started)!r}).touch(); time.sleep(30)",
                ],
                ttl_seconds=1,
            )
            real_heartbeat = bg.heartbeat_lease
            calls = 0

            def fail_during_execution(*args, **kwargs):
                nonlocal calls
                calls += 1
                # A slow first launch can outlast the first renewal interval.
                if calls > 1 and started.is_file():
                    raise RuntimeError("unexpected heartbeat failure")
                return real_heartbeat(*args, **kwargs)

            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg, "heartbeat_lease", side_effect=fail_during_execution
                ),
                patch.object(
                    bg,
                    "_best_effort_release",
                    wraps=bg._best_effort_release,
                ) as release_spy,
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, _ = bg._run_lease_job(leased[0])

            self.assertTrue(started.is_file())
            self.assertEqual("reconciling", status)
            self.assertGreaterEqual(calls, 2)
            self.assertEqual(0, release_spy.call_count)
            current = bg._snapshot_job(job["id"])
            assert current is not None
            self.assertEqual("reconciling", current["status"])
            self.assertEqual("unknown", current["attempts"][0]["status"])
            self.assertEqual("task_lease_lost", current["attempts"][0]["failure_class"])
            self.assertEqual(
                1,
                leases.lease_status(state_path=self.root / "leases.json")["count"],
            )

    def assert_renews_during_settlement(self, phase: str) -> None:
        progress = threading.Condition()
        record = bg._record_attempt_heartbeat
        settle = getattr(bg, phase)
        status = partial(leases.lease_status, state_path=self.root / "leases.json")

        def notify_after_commit(*args, **kwargs):
            record(*args, **kwargs)
            with progress:
                progress.notify_all()

        def projected() -> bool:
            current = bg._snapshot_job(job["id"])
            assert current is not None
            attempt = bg.current_attempt(current)
            assert attempt is not None
            return attempt["heartbeat_at"] == leases._iso_from_ms(leases._now_ms())

        def delayed_settlement(*args, **kwargs):
            (original,) = status()["leases"]
            # Advance only the lease store clock. The real periodic thread must
            # renew and project twice, crossing the original one-second expiry.
            with progress:
                for _ in range(2):
                    lease_time.time_ns.return_value += 600_000_000
                    self.assertTrue(progress.wait_for(projected, timeout=5), phase)
            (renewed,) = status()["leases"]
            self.assertEqual(original["lease_id"], renewed["lease_id"])
            self.assertEqual(original["fencing_token"], renewed["fencing_token"])
            self.assertGreater(renewed["heartbeat_at"], original["expires_at"])
            self.assertFalse(renewed["expired"])
            return settle(*args, **kwargs)

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
            patch.object(leases, "time", wraps=time) as lease_time,
        ):
            lease_time.time_ns.return_value = time.time_ns()
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "pass"],
                ttl_seconds=1,
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(bg, "_record_attempt_heartbeat", notify_after_commit),
                patch.object(bg, phase, side_effect=delayed_settlement) as observed,
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                self.assertEqual(("completed", 0), bg._run_lease_job(leased[0]))
                observed.assert_called_once()
            self.assertEqual(0, status()["count"])

    def test_settlement_heartbeats_until_terminal_projection(self) -> None:
        self.assert_renews_during_settlement("_write_terminal_receipt")

    def test_settlement_heartbeats_through_terminal_receipt_validation(self) -> None:
        self.assert_renews_during_settlement("_validate_terminal_receipt")

    def test_heartbeat_loss_during_receipt_validation_blocks_projection(self) -> None:
        validation_entered = threading.Event()
        heartbeat_failed = threading.Event()
        real_validate_receipt = bg._validate_terminal_receipt
        real_heartbeat = bg.heartbeat_lease

        def fail_during_validation(*args, **kwargs):
            if validation_entered.is_set():
                heartbeat_failed.set()
                raise leases.TaskLeaseError("task_lease_holder_mismatch", "lost")
            return real_heartbeat(*args, **kwargs)

        def delayed_validation(*args, **kwargs):
            validation_entered.set()
            self.assertTrue(heartbeat_failed.wait(timeout=5))
            return real_validate_receipt(*args, **kwargs)

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "pass"],
                ttl_seconds=1,
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "heartbeat_lease",
                    side_effect=fail_during_validation,
                ),
                patch.object(
                    bg,
                    "_validate_terminal_receipt",
                    side_effect=delayed_validation,
                ),
                patch.object(
                    bg,
                    "_best_effort_release",
                    wraps=bg._best_effort_release,
                ) as release_spy,
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, _ = bg._run_lease_job(leased[0])
            self.assertEqual("reconciling", status)
            self.assertEqual(0, release_spy.call_count)
            current = bg._snapshot_job(job["id"])
            assert current is not None
            self.assertEqual("reconciling", current["status"])
            self.assertEqual("unknown", current["attempts"][0]["status"])

    def test_cancellation_during_receipt_validation_wins_projection(self) -> None:
        validation_entered = threading.Event()
        release_validation = threading.Event()
        real_validate_receipt = bg._validate_terminal_receipt

        def delayed_first_validation(*args, **kwargs):
            if not validation_entered.is_set():
                validation_entered.set()
                self.assertTrue(release_validation.wait(timeout=5))
            return real_validate_receipt(*args, **kwargs)

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease([sys.executable, "-c", "pass"])
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "_validate_terminal_receipt",
                    side_effect=delayed_first_validation,
                ),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                with ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(bg._run_lease_job, leased[0])
                    self.assertTrue(validation_entered.wait(timeout=5))
                    self.assertEqual(0, self.cancel(job["id"], "cancelling"))
                    during = bg._snapshot_job(job["id"])
                    assert during is not None
                    attempt = bg.current_attempt(during)
                    assert attempt is not None
                    self.assertEqual("cancelling", attempt["status"])
                    release_validation.set()
                    self.assertEqual("cancelled", future.result(timeout=10)[0])
            final = bg._snapshot_job(job["id"])
            assert final is not None
            self.assertEqual("cancelled", final["status"])
            self.assertEqual("user_cancelled", final["attempts"][0]["failure_class"])
            receipt = json.loads(
                Path(final["attempts"][0]["receipt_path"]).read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual("cancelled", receipt["attempt_status"])
            self.assertTrue(receipt["cancelled"])

    def test_settlement_heartbeat_loss_cannot_publish_success(self) -> None:
        receipt_entered = threading.Event()
        heartbeat_failed = threading.Event()
        real_write_receipt = bg._write_terminal_receipt
        real_heartbeat = bg.heartbeat_lease

        def fail_during_receipt(*args, **kwargs):
            if receipt_entered.is_set():
                heartbeat_failed.set()
                raise leases.TaskLeaseError("task_lease_holder_mismatch", "lost")
            return real_heartbeat(*args, **kwargs)

        def delayed_receipt(*args, **kwargs):
            receipt_entered.set()
            self.assertTrue(heartbeat_failed.wait(timeout=5))
            return real_write_receipt(*args, **kwargs)

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "pass"],
                ttl_seconds=1,
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "heartbeat_lease",
                    side_effect=fail_during_receipt,
                ),
                patch.object(
                    bg,
                    "_write_terminal_receipt",
                    side_effect=delayed_receipt,
                ),
                patch.object(
                    bg,
                    "_best_effort_release",
                    wraps=bg._best_effort_release,
                ) as release_spy,
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, _ = bg._run_lease_job(leased[0])
            self.assertEqual("reconciling", status)
            self.assertEqual(0, release_spy.call_count)
            current = bg._snapshot_job(job["id"])
            assert current is not None
            self.assertEqual("reconciling", current["status"])
            self.assertEqual("unknown", current["attempts"][0]["status"])

    def test_reconcile_gate_aborted_proves_no_effect(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "raise AssertionError('must not run')"],
            )
            with patch.object(
                bg,
                "make_oc_runner",
                return_value=self.source_runner(config_path),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                identity, status = bg._claim_reserved_attempt(leased[0])
            self.assertEqual("starting", status)
            assert identity is not None
            current = bg._snapshot_job(job["id"])
            assert current is not None
            attempt = bg.current_attempt(current)
            assert attempt is not None
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored_attempt = bg.current_attempt(stored)
                assert stored_attempt is not None
                stored_attempt["status"] = "running"
                stored_attempt["worker_pid"] = 2**30
                stored_attempt["pid"] = 2**30
                stored_attempt["pgid"] = 2**30
                stored_attempt["process_start_fingerprint"] = SYNTHETIC_FINGERPRINT
            bg._write_gate_marker(
                Path(attempt["gate_path"]),
                "gate_aborted",
                job_id=job["id"],
                attempt_id=attempt["id"],
                pid=2**30,
                process_start_fingerprint=SYNTHETIC_FINGERPRINT,
            )
            report = bg.reconcile_lease_jobs()
            self.assertEqual(1, report["failed"])
            reconciled = bg._snapshot_job(job["id"])
            assert reconciled is not None
            self.assertEqual("failed", reconciled["status"])
            self.assertEqual("known_no_effect", reconciled["attempts"][0]["outcome_confidence"])

    def test_reconcile_adopts_terminal_receipt_under_exact_lease(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "print('already-finished')"],
            )
            with patch.object(
                bg,
                "make_oc_runner",
                return_value=self.source_runner(config_path),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                identity, _ = bg._claim_reserved_attempt(leased[0])
            assert identity is not None
            current = bg._snapshot_job(job["id"])
            assert current is not None
            attempt = bg.current_attempt(current)
            assert attempt is not None
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored_attempt = bg.current_attempt(stored)
                assert stored_attempt is not None
                stored_attempt["status"] = "running"
                stored_attempt["worker_pid"] = 2**30
                stored_attempt["pid"] = 2**30
                stored_attempt["pgid"] = 2**30
                stored_attempt["process_start_fingerprint"] = SYNTHETIC_FINGERPRINT
            current = bg._snapshot_job(job["id"])
            assert current is not None
            attempt = bg.current_attempt(current)
            assert attempt is not None
            bg._write_gate_marker(
                Path(attempt["gate_path"]),
                "effect_possible",
                job_id=job["id"],
                attempt_id=attempt["id"],
                pid=2**30,
                process_start_fingerprint=SYNTHETIC_FINGERPRINT,
            )
            Path(attempt["log_path"]).write_bytes(b"")
            receipt = bg._prepared_receipt(current, attempt, identity)
            receipt["receipt_path"] = attempt["receipt_path"]
            receipt["started_at"] = bg.to_iso(bg.now_utc())
            receipt["process_start_fingerprint"] = SYNTHETIC_FINGERPRINT
            bg._write_terminal_receipt(
                receipt,
                attempt_status="succeeded",
                outcome_confidence="known_process_outcome",
                process=SimpleNamespace(pid=2**30),  # type: ignore[arg-type]
                exit_code=0,
                timed_out=False,
                cancelled=False,
                lease_lost=False,
                gate_state="effect_possible",
                log_result={"bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()},
            )
            report = bg.reconcile_lease_jobs()
            self.assertEqual(1, report["inspected"])
            reconciled = bg._snapshot_job(job["id"])
            assert reconciled is not None
            self.assertEqual("completed", reconciled["status"])
            self.assertEqual("succeeded", reconciled["attempts"][0]["status"])

    def test_reconcile_quarantines_receipt_with_stale_lease_identity(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "print('forged')"],
            )
            identity, current = self.reserve_and_claim(job, config_path)
            attempt = bg.current_attempt(current)
            assert attempt is not None
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored_attempt = bg.current_attempt(stored)
                assert stored_attempt is not None
                stored_attempt.update(
                    {
                        "status": "running",
                        "worker_pid": 2**30,
                        "pid": 2**30,
                        "pgid": 2**30,
                        "process_start_fingerprint": SYNTHETIC_FINGERPRINT,
                    }
                )
            current = bg._snapshot_job(job["id"])
            assert current is not None
            attempt = bg.current_attempt(current)
            assert attempt is not None
            bg._write_gate_marker(
                Path(attempt["gate_path"]),
                "effect_possible",
                job_id=job["id"],
                attempt_id=attempt["id"],
                pid=2**30,
                process_start_fingerprint=SYNTHETIC_FINGERPRINT,
            )
            Path(attempt["log_path"]).write_bytes(b"")
            receipt = bg._prepared_receipt(current, attempt, identity)
            receipt["started_at"] = bg.to_iso(bg.now_utc())
            receipt["process_start_fingerprint"] = SYNTHETIC_FINGERPRINT
            terminal, _ = bg._write_terminal_receipt(
                receipt,
                attempt_status="succeeded",
                outcome_confidence="known_process_outcome",
                process=SimpleNamespace(pid=2**30),  # type: ignore[arg-type]
                exit_code=0,
                timed_out=False,
                cancelled=False,
                lease_lost=False,
                gate_state="effect_possible",
                log_result={"bytes": 0, "sha256": hashlib.sha256(b"").hexdigest()},
            )
            forged_log = dict(terminal)
            forged_log["log_sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "log digest or byte count"):
                bg._validate_terminal_receipt(
                    current,
                    attempt,
                    identity,
                    forged_log,
                )
            terminal["lease"] = dict(terminal["lease"])
            terminal["lease"]["lease_id"] = "forged-lease"
            bg._atomic_write_json(Path(attempt["receipt_path"]), terminal)
            report = bg.reconcile_lease_jobs()
            self.assertEqual(1, report["reconciling"])
            quarantined = bg._snapshot_job(job["id"])
            assert quarantined is not None
            self.assertEqual("reconciling", quarantined["status"])
            bg._best_effort_release(identity, self.root / "leases.json")

    def test_lease_cancellation_wins_terminal_race(self) -> None:
        release_threads: list[str] = []
        real_release = bg._best_effort_release

        def tracked_release(*args, **kwargs):
            release_threads.append(threading.current_thread().name)
            return real_release(*args, **kwargs)

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "import time; time.sleep(5)"],
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "_best_effort_release",
                    side_effect=tracked_release,
                ) as release_spy,
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                with ThreadPoolExecutor(max_workers=1) as executor:
                    future = executor.submit(bg._run_lease_job, leased[0])
                    for _ in range(100):
                        current = bg._snapshot_job(job["id"])
                        if current is not None and current.get("pid"):
                            break
                        time.sleep(0.03)
                    else:
                        self.fail("lease worker did not publish a PID")
                    attempt = bg.current_attempt(current)
                    assert attempt is not None
                    gate_path = Path(attempt["gate_path"])
                    for _ in range(100):
                        if gate_path.is_file():
                            gate = json.loads(gate_path.read_text(encoding="utf-8"))
                            if gate.get("state") == "effect_possible":
                                break
                        time.sleep(0.03)
                    else:
                        self.fail("lease worker did not open its command gate")
                    self.assertEqual(
                        0,
                        self.cancel(job["id"], "cancelling", "cancelled"),
                    )
                    self.assertEqual("cancelled", future.result(timeout=10)[0])
                    self.assertEqual(1, release_spy.call_count)
                    self.assertNotIn(threading.current_thread().name, release_threads)
            cancelled = bg._snapshot_job(job["id"])
            assert cancelled is not None
            self.assertEqual("cancelled", cancelled["status"])
            self.assertIn(
                cancelled["attempts"][0]["status"],
                {"cancelled", "unknown"},
            )

    def test_lease_cancel_before_gate_admission_aborts_without_effect(self) -> None:
        command_marker = self.root / "lease-command-ran"
        admission_entered = threading.Event()
        release_admission = threading.Event()
        termination_entered = threading.Event()
        release_termination = threading.Event()
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [
                    sys.executable,
                    "-c",
                    (
                        "import pathlib; "
                        f"pathlib.Path({str(command_marker)!r}).write_text('ran')"
                    ),
                ],
            )
            real_admission = bg._grant_lease_gate
            real_terminate = bg.terminate_process

            def delayed_admission(*args, **kwargs):
                admission_entered.set()
                self.assertTrue(release_admission.wait(timeout=5))
                return real_admission(*args, **kwargs)

            def delayed_termination(*args, **kwargs):
                termination_entered.set()
                self.assertTrue(release_termination.wait(timeout=5))
                return real_terminate(*args, **kwargs)

            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "_grant_lease_gate",
                    side_effect=delayed_admission,
                ),
                patch.object(
                    bg,
                    "terminate_process",
                    side_effect=delayed_termination,
                ),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                with ThreadPoolExecutor(max_workers=2) as executor:
                    runner = executor.submit(bg._run_lease_job, leased[0])
                    self.assertTrue(admission_entered.wait(timeout=5))
                    cancelled = executor.submit(self.cancel, job["id"], "cancelled")
                    self.assertTrue(termination_entered.wait(timeout=5))
                    during = bg._snapshot_job(job["id"])
                    assert during is not None
                    attempt = bg.current_attempt(during)
                    assert attempt is not None
                    release_admission.set()
                    gate_path = Path(attempt["gate_path"])
                    for _ in range(100):
                        if gate_path.is_file():
                            gate = json.loads(gate_path.read_text(encoding="utf-8"))
                            if gate.get("state") == "gate_aborted":
                                break
                        time.sleep(0.03)
                    else:
                        self.fail("lease gate did not record an aborted admission")
                    self.assertEqual("gate_aborted", gate["state"])
                    self.assertEqual(attempt["id"], gate["attempt_id"])
                    self.assertEqual(attempt["pid"], gate["pid"])
                    self.assertEqual(attempt["pgid"], gate["pgid"])
                    self.assertEqual(
                        attempt["process_start_fingerprint"],
                        gate["process_start_fingerprint"],
                    )
                    # Let the fenced worker reap the aborted gate before the
                    # delayed cancel probes its process group. Otherwise macOS
                    # can return EPERM for the transient zombie-only group,
                    # for which cancellation correctly reports uncertainty.
                    self.assertEqual("cancelled", runner.result(timeout=10)[0])
                    release_termination.set()
                    self.assertEqual(0, cancelled.result(timeout=10))
            self.assertFalse(command_marker.exists())
            final = bg._snapshot_job(job["id"])
            assert final is not None
            self.assertEqual("cancelled", final["status"])

    def test_scaled_process_reservation_race_and_owner_death_recovery(self) -> None:
        for size in (50, 250, 1000):
            with self.subTest(size=size), self.patched_store():
                with bg.locked_jobs(writeback=True) as data:
                    data["jobs"] = []
                template, config_path = self.enqueue_lease(
                    [sys.executable, "-c", "pass"]
                )
                jobs = []
                for number in range(size):
                    worktree = self.root / f"source-{number:05}"
                    worktree.mkdir(exist_ok=True)
                    job = copy.deepcopy(template)
                    job["id"] = f"bg_qual_{number:05}"
                    job["cwd"] = str(worktree)
                    job["lease_request"].update(
                        task_id=f"task_{number + 1}",
                        session_id=f"session_{number + 1}",
                        worktree_path=str(worktree),
                    )
                    jobs.append(job)
                with bg.locked_jobs(writeback=True) as data:
                    data["jobs"] = jobs
                barrier = self.root / f"start-{size}"
                release = self.root / f"release-{size}"
                children = []
                results = []
                worker_code = """import json,sys,time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import background_task_runtime as bg
barrier,release,ready,result=map(Path,sys.argv[2:])
ready.write_text('ready')
deadline=time.monotonic()+20
while not barrier.exists() and time.monotonic()<deadline: time.sleep(.01)
if not barrier.exists(): raise SystemExit(2)
_,leased,_=bg._reserve_jobs(job_id=None,max_jobs=None,lease_max_concurrency=2)
result.write_text(json.dumps({job['id']:job['current_attempt_id'] for job in leased}))
while not release.exists() and time.monotonic()<deadline: time.sleep(.01)
raise SystemExit(0 if release.exists() else 3)
"""
                try:
                    ready_paths = []
                    for worker in range(2):
                        ready = self.root / f"ready-{size}-{worker}"
                        result = self.root / f"result-{size}-{worker}"
                        ready_paths.append(ready)
                        results.append(result)
                        children.append(
                            subprocess.Popen(
                                [
                                    sys.executable,
                                    "-c",
                                    worker_code,
                                    str(SCRIPTS),
                                    str(barrier),
                                    str(release),
                                    str(ready),
                                    str(result),
                                ],
                                env=self.env,
                                stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE,
                                text=True,
                            )
                        )
                    deadline = time.monotonic() + 15
                    while not all(path.exists() for path in ready_paths):
                        self.assertLess(
                            time.monotonic(), deadline, "reservation workers not ready"
                        )
                        time.sleep(0.01)
                    barrier.write_text("race")
                    while not all(path.exists() for path in results):
                        self.assertLess(
                            time.monotonic(),
                            deadline,
                            "reservation workers did not settle",
                        )
                        time.sleep(0.01)
                    admitted = {}
                    for path in results:
                        result = json.loads(path.read_text())
                        self.assertFalse(set(admitted) & set(result))
                        admitted.update(result)
                    self.assertEqual(2, len(admitted))
                    _, additional, _ = bg._reserve_jobs(
                        job_id=None, max_jobs=None, lease_max_concurrency=2
                    )
                    self.assertEqual([], additional)
                    with bg.locked_jobs(writeback=False) as data:
                        active = {
                            job["id"]: job["current_attempt_id"]
                            for job in data["jobs"]
                            if job["status"] == "running"
                        }
                        self.assertEqual(admitted, active)
                        self.assertEqual(
                            size - 2,
                            sum(job["status"] == "queued" for job in data["jobs"]),
                        )
                    self.assertEqual(2, bg.reconcile_lease_jobs()["active"])
                finally:
                    release.write_text("settle")
                    for child in children:
                        stdout, stderr = child.communicate(timeout=10)
                        self.assertEqual(0, child.returncode, stdout + stderr)

                def source_factory(*, cwd, config_path=config_path, **_kwargs):
                    number = int(Path(cwd).name.split("-")[-1]) + 1
                    base = self.source_runner(config_path)

                    def source(arguments, operation):
                        result = base(arguments, operation)
                        if operation == "task_lease_codememory_current":
                            result.update(
                                worktree_path=str(cwd),
                                task_id=f"task_{number}",
                                session_id=f"session_{number}",
                            )
                        elif operation == "task_lease_codememory_get":
                            result["id"] = f"task_{number}"
                        return result

                    return source

                with patch.object(bg, "make_oc_runner", side_effect=source_factory):
                    recovered = bg.reconcile_lease_jobs()
                self.assertEqual(2, recovered["failed"])
                with bg.locked_jobs(writeback=False) as data:
                    for job in data["jobs"]:
                        if job["id"] in admitted:
                            self.assertEqual("failed", job["status"])
                            self.assertIsNone(job["current_attempt_id"])
                            self.assertEqual(
                                admitted[job["id"]], job["attempts"][0]["id"]
                            )
                            self.assertEqual(1, len(job["attempts"]))
                            self.assertEqual(
                                "known_no_effect",
                                job["attempts"][0]["outcome_confidence"],
                            )
                _, next_jobs, _ = bg._reserve_jobs(
                    job_id=None, max_jobs=None, lease_max_concurrency=2
                )
                self.assertEqual(2, len(next_jobs))
                self.assertFalse(set(admitted) & {job["id"] for job in next_jobs})

    def test_lease_gate_write_failure_aborts_without_effect(self) -> None:
        command_marker = self.root / "lease-command-ran"
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [
                    sys.executable,
                    "-c",
                    (
                        "import pathlib; "
                        f"pathlib.Path({str(command_marker)!r}).write_text('ran')"
                    ),
                ],
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg.os,
                    "write",
                    side_effect=OSError("forced gate write failure"),
                ),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, exit_code = bg._run_lease_job(leased[0])
            self.assertEqual(("failed", None), (status, exit_code))
            self.assertFalse(command_marker.exists())
            failed = bg._snapshot_job(job["id"])
            assert failed is not None
            attempt = failed["attempts"][0]
            self.assertEqual("failed", failed["status"])
            self.assertEqual("known_no_effect", attempt["outcome_confidence"])
            self.assertEqual(
                "gate_aborted",
                json.loads(Path(attempt["gate_path"]).read_text(encoding="utf-8"))["state"],
            )
            self.assertEqual(
                0,
                leases.lease_status(state_path=self.root / "leases.json")["count"],
            )

    def test_natural_exit_contains_background_descendants(self) -> None:
        child_pid_path = self.root / "child.pid"
        child_code = "import time; time.sleep(30)"
        parent_code = (
            "import pathlib,subprocess,sys; "
            f"p=subprocess.Popen([sys.executable,'-c',{child_code!r}]); "
            f"pathlib.Path({str(child_pid_path)!r}).write_text(str(p.pid))"
        )
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", parent_code],
            )
            with patch.object(
                bg,
                "make_oc_runner",
                return_value=self.source_runner(config_path),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, exit_code = bg._run_lease_job(leased[0])
            self.assertEqual(("completed", 0), (status, exit_code))
            child_pid = int(child_pid_path.read_text(encoding="utf-8"))
            for _ in range(100):
                if not bg.is_pid_alive(child_pid):
                    break
                time.sleep(0.03)
            self.assertFalse(bg.is_pid_alive(child_pid))

    def test_reconcile_contains_expired_attempt_despite_live_worker_pid(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
            patch.object(leases, "time", wraps=time) as lease_time,
        ):
            lease_time.time_ns.return_value = time.time_ns()
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                ttl_seconds=1,
            )
            identity, current = self.reserve_and_claim(job, config_path)
            attempt = bg.current_attempt(current)
            assert attempt is not None
            child = subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                start_new_session=True,
            )
            try:
                process_start = bg.process_start_fingerprint(child.pid)
                assert process_start is not None
                worker_start = bg.process_start_fingerprint(os.getpid())
                assert worker_start is not None
                with bg.locked_jobs(writeback=True) as data:
                    stored = bg.find_job(data, job["id"])
                    assert stored is not None
                    stored_attempt = bg.current_attempt(stored)
                    assert stored_attempt is not None
                    stored_attempt.update(
                        {
                            "status": "running",
                            "worker_pid": os.getpid(),
                            "worker_start_fingerprint": worker_start,
                            "pid": child.pid,
                            "pgid": child.pid,
                            "process_start_fingerprint": process_start,
                        }
                    )
                    stored["pid"] = child.pid
                    stored["pgid"] = child.pid
                bg._write_gate_marker(
                    Path(attempt["gate_path"]),
                    "effect_possible",
                    job_id=job["id"],
                    attempt_id=attempt["id"],
                    pid=child.pid,
                    process_start_fingerprint=process_start,
                )
                # Hold the worker timestamp fresh so the lease check itself
                # distinguishes one millisecond before expiry from expiry.
                heartbeat = bg.parse_iso(attempt["heartbeat_at"])
                assert heartbeat is not None
                with patch.object(bg, "now_utc", return_value=heartbeat):
                    lease_time.time_ns.return_value += 999_000_000
                    self.assertEqual(1, bg.reconcile_lease_jobs()["active"])
                    self.assertIsNone(child.poll())
                    lease_time.time_ns.return_value += 1_000_000
                    # Reconciliation has only a recorded PID. Reap the test's
                    # child concurrently, as its spawning worker would.
                    with ThreadPoolExecutor(max_workers=1) as executor:
                        exit_code = executor.submit(child.wait, timeout=5)
                        report = bg.reconcile_lease_jobs()
                        self.assertEqual(1, report["reconciling"])
                        self.assertEqual(-signal.SIGTERM, exit_code.result(timeout=5))
                self.assertFalse(bg.is_process_group_alive(child.pid))
                reconciled = bg._snapshot_job(job["id"])
                assert reconciled is not None
                self.assertEqual("reconciling", reconciled["status"])
                self.assertEqual(
                    "worker_lost_after_start", reconciled["attempts"][0]["failure_class"]
                )
            finally:
                if child.poll() is None:
                    bg.terminate_process(child.pid, child.pid)
                    child.wait(timeout=5)
                bg._best_effort_release(identity, self.root / "leases.json")

    def test_log_drain_failure_cannot_publish_success(self) -> None:
        def fail_drain(stream, _path, _max_bytes, result) -> None:
            stream.read()
            stream.close()
            result["error"] = "forced drain failure"

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "pass"],
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(bg, "_drain_bounded_output", side_effect=fail_drain),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, _ = bg._run_lease_job(leased[0])
            self.assertEqual("reconciling", status)
            current = bg._snapshot_job(job["id"])
            assert current is not None
            self.assertEqual("reconciling", current["status"])

    def test_worker_exception_does_not_touch_successor_attempt(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, _ = self.enqueue_lease([sys.executable, "-c", "pass"])
            _, leased, _ = bg._reserve_jobs(
                job_id=job["id"], max_jobs=1, lease_max_concurrency=1
            )
            predecessor_id = str(leased[0]["current_attempt_id"])
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                predecessor = bg.current_attempt(stored)
                assert predecessor is not None
                predecessor["status"] = "unknown"
                predecessor["ended_at"] = bg.to_iso(bg.now_utc())
                successor = bg._new_attempt(stored, "successor-worker")
                successor.update(
                    {
                        "status": "running",
                        "pid": 12345,
                        "pgid": 12345,
                        "process_start_fingerprint": "successor-process",
                    }
                )
                stored["attempts"].append(successor)
                stored["current_attempt_id"] = successor["id"]
                stored["status"] = "running"
                stored["pid"] = successor["pid"]
                stored["pgid"] = successor["pgid"]
            with (
                patch.object(bg, "terminate_process") as terminate_mock,
                patch.object(bg, "_best_effort_release") as release_mock,
            ):
                status = bg._handle_lease_worker_exception(
                    leased[0], predecessor_id, RuntimeError("predecessor failed")
                )
            self.assertEqual("running", status)
            terminate_mock.assert_not_called()
            release_mock.assert_not_called()
            current = bg._snapshot_job(job["id"])
            assert current is not None
            attempt = bg.current_attempt(current)
            assert attempt is not None
            self.assertEqual(successor["id"], attempt["id"])
            self.assertEqual("running", attempt["status"])

    def test_spawned_worker_setup_failure_reaps_before_release(self) -> None:
        spawned: list[subprocess.Popen[bytes]] = []
        real_fingerprint = bg.process_start_fingerprint
        real_popen = bg.subprocess.Popen
        real_release = bg._best_effort_release

        def fail_child_fingerprint(pid: int):
            if pid != os.getpid():
                raise RuntimeError("forced process fingerprint failure")
            return real_fingerprint(pid)

        def capture_process(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            command = args[0] if args else kwargs.get("args")
            if isinstance(command, list) and "__lease_gate__" in command:
                spawned.append(process)
            return process

        def release_after_reap(*args, **kwargs):
            self.assertEqual(1, len(spawned))
            self.assertIsNotNone(spawned[0].poll())
            return real_release(*args, **kwargs)

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease([sys.executable, "-c", "pass"])
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "process_start_fingerprint",
                    side_effect=fail_child_fingerprint,
                ),
                patch.object(bg.subprocess, "Popen", side_effect=capture_process),
                patch.object(
                    bg,
                    "_best_effort_release",
                    side_effect=release_after_reap,
                ) as release_mock,
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                status, exit_code = bg._run_lease_job(leased[0])
            self.assertEqual(("failed", None), (status, exit_code))
            release_mock.assert_called_once()
            self.assertEqual(1, len(spawned))
            self.assertIsNotNone(spawned[0].poll())
            self.assertEqual(
                0,
                leases.lease_status(state_path=self.root / "leases.json")["count"],
            )

    def test_worker_exception_requires_fingerprint_containment_before_release(
        self,
    ) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease([sys.executable, "-c", "pass"])
            identity, current = self.reserve_and_claim(job, config_path)
            attempt = bg.current_attempt(current)
            assert attempt is not None
            attempt_id = str(attempt["id"])
            with bg.locked_jobs(writeback=True) as data:
                stored = bg.find_job(data, job["id"])
                assert stored is not None
                stored_attempt = bg.current_attempt(stored)
                assert stored_attempt is not None
                stored_attempt.update(
                    {
                        "status": "running",
                        "pid": 12345,
                        "pgid": 12345,
                        "process_start_fingerprint": SYNTHETIC_FINGERPRINT,
                    }
                )
                stored["pid"] = 12345
                stored["pgid"] = 12345
            with (
                patch.object(
                    bg, "terminate_process", return_value="identity-mismatch"
                ) as terminate_mock,
                patch.object(bg, "_best_effort_release") as release_mock,
            ):
                status = bg._handle_lease_worker_exception(
                    job, attempt_id, RuntimeError("worker failed")
                )
            self.assertEqual("reconciling", status)
            self.assertEqual(
                SYNTHETIC_FINGERPRINT,
                terminate_mock.call_args.kwargs["expected_start_fingerprint"],
            )
            release_mock.assert_not_called()
            quarantined = bg._snapshot_job(job["id"])
            assert quarantined is not None
            self.assertEqual("reconciling", quarantined["status"])
            self.assertEqual("unknown", quarantined["attempts"][0]["status"])
            bg._best_effort_release(identity, self.root / "leases.json")

    def test_worker_exception_stops_keeper_before_containment_and_release(self) -> None:
        keeper_stopped = threading.Event()
        spawned: list[subprocess.Popen[bytes]] = []
        real_stop = bg._LeaseHeartbeatKeeper.stop
        real_release = bg._best_effort_release
        real_popen = bg.subprocess.Popen

        def observed_stop(keeper):
            real_stop(keeper)
            keeper_stopped.set()

        def release_after_stop(*args, **kwargs):
            self.assertTrue(keeper_stopped.is_set())
            return real_release(*args, **kwargs)

        def capture_process(*args, **kwargs):
            process = real_popen(*args, **kwargs)
            command = args[0] if args else kwargs.get("args")
            if isinstance(command, list) and "__lease_gate__" in command:
                spawned.append(process)
            return process

        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "import time; time.sleep(30)"]
            )
            with (
                patch.object(
                    bg,
                    "make_oc_runner",
                    return_value=self.source_runner(config_path),
                ),
                patch.object(
                    bg,
                    "_lease_attempt_is_active",
                    side_effect=RuntimeError("forced worker failure"),
                ),
                patch.object(bg.subprocess, "Popen", side_effect=capture_process),
                patch.object(bg._LeaseHeartbeatKeeper, "stop", new=observed_stop),
            ):
                _, leased, _ = bg._reserve_jobs(
                    job_id=job["id"], max_jobs=1, lease_max_concurrency=1
                )
                attempt_id = str(leased[0]["current_attempt_id"])
                with self.assertRaisesRegex(RuntimeError, "forced worker failure"):
                    bg._run_lease_job(leased[0])
            self.assertTrue(keeper_stopped.is_set())
            self.assertEqual(1, len(spawned))
            with ThreadPoolExecutor(max_workers=1) as executor:
                reaped = executor.submit(spawned[0].wait)
                with patch.object(
                    bg,
                    "_best_effort_release",
                    side_effect=release_after_stop,
                ) as release_mock:
                    status = bg._handle_lease_worker_exception(
                        leased[0], attempt_id, RuntimeError("forced worker failure")
                    )
                reaped.result(timeout=5)
            self.assertEqual("reconciling", status)
            release_mock.assert_called_once()
            self.assertEqual(
                0,
                leases.lease_status(state_path=self.root / "leases.json")["count"],
            )

    def test_stale_fence_cannot_requeue_prestart_attempt(self) -> None:
        with (
            self.patched_store(),
            patch.object(bg, "LEASE_EXECUTION_ENABLED", True),
        ):
            job, config_path = self.enqueue_lease(
                [sys.executable, "-c", "pass"],
                max_attempts=2,
                retry_safe=True,
            )
            identity, current = self.reserve_and_claim(job, config_path)
            attempt = bg.current_attempt(current)
            assert attempt is not None
            bg.release_lease(identity, state_path=self.root / "leases.json")
            status = bg._finish_prestart_attempt(
                job["id"],
                attempt["id"],
                failure_class="test_fence_loss",
                summary="must not retry",
                identity=identity,
                state_path=self.root / "leases.json",
            )
            self.assertEqual("reconciling", status)
            current = bg._snapshot_job(job["id"])
            assert current is not None
            self.assertEqual("reconciling", current["status"])
            self.assertNotEqual("queued", current["status"])


if __name__ == "__main__":
    unittest.main()
