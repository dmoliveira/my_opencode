#!/usr/bin/env python3

import base64
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from hook_framework import HookRegistration, resolve_event_plan  # type: ignore
from hook_actions import (  # type: ignore
    continuation_reminder,
    error_recovery_hint,
    output_truncation_safety,
)
from model_routing_schema import (  # type: ignore
    default_schema,
    resolve_category,
    resolve_model_settings,
    validate_schema,
)
from keyword_mode_schema import resolve_prompt_modes  # type: ignore
from context_resilience import (  # type: ignore
    build_recovery_plan,
    prune_context,
    resolve_policy,
)
from rules_engine import (  # type: ignore
    discover_rules,
    parse_frontmatter,
    resolve_effective_rules,
)
from todo_enforcement import (  # type: ignore
    build_bypass_event,
    remediation_prompts,
    validate_plan_completion,
    validate_todo_set,
    validate_todo_transition,
)
from recovery_engine import (  # type: ignore
    evaluate_resume_eligibility,
    execute_resume,
)
from safe_edit_adapters import (  # type: ignore
    detect_language,
    evaluate_semantic_capability,
    validate_changed_references,
)
from lsp_command import (  # type: ignore
    _capability_matrix,
    _code_action_summary,
    _command_warnings,
    _diagnostic_summary,
    _normalize_code_actions,
    _normalize_protocol_diagnostics,
    _parse_code_actions_args,
    _preflight_server_capability,
    _resource_operation_policy_blockers,
    _validate_renamefile_operations,
    _validate_single_uri_resource_operations,
)
from checkpoint_snapshot_manager import (  # type: ignore
    list_snapshots,
    prune_snapshots,
    restore_runtime_from_snapshot,
    runtime_run_id,
    show_snapshot,
    write_snapshot,
)
from execution_budget_runtime import (  # type: ignore
    build_budget_state,
    evaluate_budget,
    resolve_budget_policy,
)
from health_score_collector import (  # type: ignore
    apply_suppression_window,
    build_indicators,
    evaluate_health,
    load_health_state,
    persist_health_snapshot,
    save_health_state,
)
from knowledge_capture_pipeline import (  # type: ignore
    collect_pr_signals,
    collect_task_digest_signals,
    generate_draft_entries,
    transition_entry,
)
from autopilot_runtime import (  # type: ignore
    execute_cycle,
    initialize_run,
    validate_objective,
)
from autopilot_integration import integrate_controls  # type: ignore
from pages_readiness_check import evaluate_pages_readiness  # type: ignore
from completion_gates import git_state_fingerprint  # type: ignore


REPO_ROOT = Path(__file__).resolve().parents[1]
DIGEST_SCRIPT = REPO_ROOT / "scripts" / "session_digest.py"
SESSION_SCRIPT = REPO_ROOT / "scripts" / "session_command.py"
QUALITY_SCRIPT = REPO_ROOT / "scripts" / "quality_command.py"
DOCTOR_SCRIPT = REPO_ROOT / "scripts" / "doctor_command.py"
CONFIG_SCRIPT = REPO_ROOT / "scripts" / "config_command.py"
NVIM_INTEGRATION_SCRIPT = REPO_ROOT / "scripts" / "nvim_integration_command.py"
BG_MANAGER_SCRIPT = REPO_ROOT / "scripts" / "background_task_manager.py"
REFACTOR_LITE_SCRIPT = REPO_ROOT / "scripts" / "refactor_lite_command.py"
HOOKS_SCRIPT = REPO_ROOT / "scripts" / "hooks_command.py"
MODEL_ROUTING_SCRIPT = REPO_ROOT / "scripts" / "model_routing_command.py"
ROUTING_SCRIPT = REPO_ROOT / "scripts" / "routing_command.py"
KEYWORD_MODE_SCRIPT = REPO_ROOT / "scripts" / "keyword_mode_command.py"
IMAGE_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "image_command.py"
INIT_DEEP_SCRIPT = REPO_ROOT / "scripts" / "init_deep_command.py"
CONTINUATION_STOP_SCRIPT = REPO_ROOT / "scripts" / "continuation_stop_command.py"
CLAIMS_SCRIPT = REPO_ROOT / "scripts" / "claims_command.py"
WORKFLOW_SCRIPT = REPO_ROOT / "scripts" / "workflow_command.py"
AUTOFLOW_SCRIPT = REPO_ROOT / "scripts" / "autoflow_command.py"
TASK_GRAPH_SCRIPT = REPO_ROOT / "scripts" / "task_graph_command.py"
DAEMON_SCRIPT = REPO_ROOT / "scripts" / "daemon_command.py"
DELIVERY_SCRIPT = REPO_ROOT / "scripts" / "delivery_command.py"
AUDIT_SCRIPT = REPO_ROOT / "scripts" / "audit_command.py"
GOVERNANCE_SCRIPT = REPO_ROOT / "scripts" / "governance_command.py"
AGENT_POOL_SCRIPT = REPO_ROOT / "scripts" / "agent_pool_command.py"
MEMORY_LIFECYCLE_SCRIPT = REPO_ROOT / "scripts" / "memory_lifecycle_command.py"
MEMORY_SCRIPT = REPO_ROOT / "scripts" / "memory_command.py"
HOOK_LEARNING_SCRIPT = REPO_ROOT / "scripts" / "hook_learning_command.py"
RULES_SCRIPT = REPO_ROOT / "scripts" / "rules_command.py"
RESILIENCE_SCRIPT = REPO_ROOT / "scripts" / "context_resilience_command.py"
START_WORK_SCRIPT = REPO_ROOT / "scripts" / "start_work_command.py"
TODO_SCRIPT = REPO_ROOT / "scripts" / "todo_command.py"
RESUME_SCRIPT = REPO_ROOT / "scripts" / "resume_command.py"
SAFE_EDIT_SCRIPT = REPO_ROOT / "scripts" / "safe_edit_command.py"
CHECKPOINT_SCRIPT = REPO_ROOT / "scripts" / "checkpoint_command.py"
PLAN_SCRIPT = REPO_ROOT / "scripts" / "plan_command.py"
BUDGET_SCRIPT = REPO_ROOT / "scripts" / "budget_command.py"
WORKTREE_HELPER_SCRIPT = REPO_ROOT / "scripts" / "worktree_helper_command.py"
AUTOPILOT_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "autopilot_command.py"
PR_REVIEW_ANALYZER_SCRIPT = REPO_ROOT / "scripts" / "pr_review_analyzer.py"
PR_REVIEW_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "pr_review_command.py"
REVIEW_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "review_command.py"
CHANGES_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "changes_command.py"
DO_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "do_command.py"
SHIP_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "ship_command.py"
RELEASE_TRAIN_ENGINE_SCRIPT = REPO_ROOT / "scripts" / "release_train_engine.py"
RELEASE_TRAIN_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "release_train_command.py"
RELEASE_INDEX_UPDATE_SCRIPT = REPO_ROOT / "scripts" / "update_release_index.py"
DOCS_AUTOMATION_SUMMARY_UPDATE_SCRIPT = (
    REPO_ROOT / "scripts" / "update_docs_automation_summary.py"
)
DOCS_AUTOMATION_SYNC_CHECK_SCRIPT = (
    REPO_ROOT / "scripts" / "docs_automation_sync_check.py"
)
PLAN_HYGIENE_CHECK_SCRIPT = REPO_ROOT / "scripts" / "plan_hygiene_check.py"
WAVE_COMPLETION_UPDATE_SCRIPT = REPO_ROOT / "scripts" / "update_wave_completion_doc.py"
RELEASE_NOTE_VALIDATION_CHECK_SCRIPT = (
    REPO_ROOT / "scripts" / "release_note_validation_check.py"
)
RELEASE_NOTE_QUALITY_CHECK_SCRIPT = (
    REPO_ROOT / "scripts" / "release_note_quality_check.py"
)
WAVE_LINKAGE_CHECK_SCRIPT = REPO_ROOT / "scripts" / "wave_linkage_check.py"
WAVE_HANDOFF_SUMMARY_SCRIPT = REPO_ROOT / "scripts" / "wave_handoff_summary.py"
HOTFIX_RUNTIME_SCRIPT = REPO_ROOT / "scripts" / "hotfix_runtime.py"
HOTFIX_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "hotfix_command.py"
HEALTH_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "health_command.py"
LEARN_COMMAND_SCRIPT = REPO_ROOT / "scripts" / "learn_command.py"
BASE_CONFIG = REPO_ROOT / "opencode.json"


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def _isolated_git_environment(environment: dict[str, str]) -> dict[str, str]:
    sanitized = {key: value for key, value in environment.items() if not key.startswith("GIT_")}
    sanitized.update({
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_EDITOR": "true",
        "GIT_PAGER": "cat",
    })
    return sanitized


def _selftest_runtime_paths(tmp: Path) -> dict[str, str]:
    runtime = tmp / "selftest-runtime"
    return {
        "MY_OPENCODE_CLAIMS_PATH": str(runtime / "claims.json"),
        "MY_OPENCODE_AGENT_POOL_PATH": str(runtime / "agent_pool.json"),
        "MY_OPENCODE_AUDIT_PATH": str(runtime / "audit_log.json"),
        "MY_OPENCODE_WORKFLOW_STATE_PATH": str(runtime / "workflow_state.json"),
        "MY_OPENCODE_DAEMON_STATE_PATH": str(runtime / "daemon_state.json"),
        "MY_OPENCODE_DELIVERY_STATE_PATH": str(runtime / "delivery_runs.json"),
        "MY_OPENCODE_TASK_GRAPH_PATH": str(runtime / "task_graph.json"),
        "MY_OPENCODE_TASK_GRAPH_LOCK_PATH": str(runtime / "task_graph.lock"),
        "MY_OPENCODE_BG_DIR": str(runtime / "bg"),
    }


def _wait_for_fixture_background_job(bg_dir: Path, job_id: str) -> None:
    if not job_id:
        raise AssertionError("synthetic background job id is missing")
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        try:
            payload = json.loads((bg_dir / "jobs.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = {}
        jobs = payload.get("jobs", []) if isinstance(payload, dict) else []
        for job in jobs if isinstance(jobs, list) else []:
            if not isinstance(job, dict) or job.get("id") != job_id:
                continue
            status = job.get("status")
            if status == "completed":
                try:
                    meta = json.loads(
                        (bg_dir / "runs" / f"{job_id}.meta.json").read_text(encoding="utf-8")
                    )
                except (OSError, json.JSONDecodeError):
                    meta = {}
                if isinstance(meta, dict) and meta.get("id") == job_id and meta.get("status") == status:
                    return
            if status in {"failed", "cancelled"}:
                raise AssertionError(f"synthetic background job ended as {status}")
        time.sleep(0.05)
    raise AssertionError("synthetic background job did not finish in time")


def _isolated_application_environment(
    environment: dict[str, str], tmp: Path, home: Path
) -> dict[str, str]:
    sanitized = {
        key: value
        for key, value in environment.items()
        if not key.startswith(("MY_OPENCODE_", "OPENCODE_", "XDG_"))
    }
    sanitized.update({
        "HOME": str(home),
        "TMPDIR": str(tmp),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "XDG_CONFIG_DIRS": str(tmp / "xdg-config-dirs"),
        "XDG_DATA_DIRS": str(tmp / "xdg-data-dirs"),
        "XDG_RUNTIME_DIR": str(tmp / "xdg-runtime"),
    })
    sanitized.update(_selftest_runtime_paths(tmp))
    return sanitized


def _selftest_image_environment(tmp: Path, home: Path) -> dict[str, str]:
    fixture_bin = tmp / "image-fixture-bin"
    fixture_bin.mkdir(mode=0o700)
    codex_stub = fixture_bin / "codex"
    codex_stub.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    codex_stub.chmod(0o700)
    environment = {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "TMPDIR": str(tmp),
        "TMP": str(tmp),
        "TEMP": str(tmp),
        "PATH": os.pathsep.join((str(fixture_bin), os.defpath)),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LC_ALL": "C",
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "XDG_CONFIG_DIRS": str(tmp / "image-config-dirs"),
        "XDG_DATA_DIRS": str(tmp / "image-data-dirs"),
        "XDG_RUNTIME_DIR": str(tmp / "xdg-runtime"),
        "CODEX_HOME": str(tmp / "image-codex-home"),
        "OPENAI_IMAGE_PROVIDER_CONFIG_PATH": str(tmp / "image-provider.txt"),
        "OPENAI_IMAGE_PROVIDER_PREFERENCE": "",
        "OPENAI_IMAGE_OUTPUT_LOCATION_CONFIG_PATH": str(tmp / "image-output-location.txt"),
        "OPENAI_IMAGE_OUTPUT_LOCATION_PREFERENCE": "",
    }
    if os.name == "nt":
        for name in ("SYSTEMROOT", "WINDIR"):
            if name in os.environ:
                environment[name] = os.environ[name]
    return _isolated_git_environment(environment)


def initialize_validation_git_fixture(
    directory: Path, *, env: dict[str, str] | None = None
) -> None:
    subprocess.run(["git", "init", "-q"], cwd=directory, env=env, check=True)
    subprocess.run(
        ["git", "config", "user.email", "selftest@example.invalid"],
        cwd=directory,
        env=env,
        check=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Selftest"], cwd=directory, env=env, check=True
    )
    (directory / ".gitignore").write_text(".opencode/*\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=directory, env=env, check=True)
    subprocess.run(["git", "commit", "-qm", "fixture"], cwd=directory, env=env, check=True)


def check_changes_since_fixture(tmp: Path, environment: dict[str, str]) -> None:
    """Exercise a real tag without creating or deleting refs in the checkout."""
    fixture_env = _isolated_git_environment(environment)
    with tempfile.TemporaryDirectory(prefix="changes-since-", dir=tmp) as raw:
        fixture = Path(raw)
        initialize_validation_git_fixture(fixture, env=fixture_env)
        tag = "selftest-since-tag"
        created = subprocess.run(
            ["git", "tag", tag, "HEAD"],
            capture_output=True,
            text=True,
            env=fixture_env,
            check=False,
            cwd=fixture,
        )
        expect(created.returncode == 0, "selftest should create a fixture tag for --since")
        report = subprocess.run(
            [sys.executable, str(CHANGES_COMMAND_SCRIPT), "explain", "--since", tag, "--json"],
            capture_output=True,
            text=True,
            env=fixture_env,
            check=False,
            cwd=fixture,
        )
        expect(report.returncode == 0, "changes explain should support release-window diff via --since")
        payload = parse_json_output(report.stdout)
        expect(
            payload.get("result") == "PASS" and payload.get("base") == tag,
            "changes explain --since should report selected tag as base",
        )


def write_test_validation_evidence(
    directory: Path, *, categories: tuple[str, ...]
) -> None:
    fingerprint = git_state_fingerprint(directory)
    if not fingerprint:
        raise AssertionError("validation fixture fingerprint is unavailable")
    snapshot = {
        "lint": "lint" in categories,
        "test": "test" in categories,
        "typecheck": "typecheck" in categories,
        "build": "build" in categories,
        "security": "security" in categories,
        "updatedAt": "2026-02-13T00:00:03Z",
    }
    runtime = directory / ".opencode" / "runtime"
    runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
    runtime.chmod(0o700)
    path = runtime / "validation-evidence.json"
    path.write_text(
        json.dumps(
            {
                "version": 2,
                "worktrees": {
                    fingerprint["root"]: {
                        "fingerprint": fingerprint,
                        "evidence": snapshot,
                    }
                },
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    path.chmod(0o600)


def parse_json_output(text: str) -> dict:
    return json.loads(text)


def _check_background_fixtures(bg_env: dict[str, str]) -> None:
    bg_dir = Path(bg_env["MY_OPENCODE_BG_DIR"])

    def run_bg(
        *args: str, env: dict[str, str] = bg_env, expected: int = 0
    ) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            [sys.executable, str(BG_MANAGER_SCRIPT), *args],
            capture_output=True,
            text=True,
            env=env,
            check=False,
            cwd=REPO_ROOT,
            timeout=60,
        )
        expect(
            result.returncode == expected,
            f"bg {args[0]} exited {result.returncode}, expected {expected}: {result.stderr}",
        )
        return result

    def job_id(result: subprocess.CompletedProcess[str]) -> str:
        for line in result.stdout.splitlines():
            if line.startswith("id: ") and line[4:].strip():
                return line[4:].strip()
        raise AssertionError(f"bg {result.args[2]} should print id")

    def check_timeout() -> None:
        # Isolate the slow job so cleanup and status never race its worker.
        timeout_env = dict(
            bg_env, MY_OPENCODE_BG_DIR=str(bg_dir.with_name("bg-timeout"))
        )
        timed = job_id(
            run_bg(
                "enqueue",
                "--timeout-seconds",
                "1",
                "--",
                sys.executable,
                "-c",
                "import time; time.sleep(2)",
                env=timeout_env,
            )
        )
        result = run_bg("run", "--id", timed, env=timeout_env, expected=1)
        expect(
            "[bg notify][error]" in result.stderr,
            "bg timeout run should emit error notification",
        )
        report = parse_json_output(
            run_bg("read", timed, "--json", env=timeout_env).stdout
        )
        job = report.get("job", {})
        expect(
            job.get("id") == timed and job.get("status") == "failed",
            "bg timeout job should be marked failed",
        )
        expect(
            "timed out" in str(job.get("summary", "")),
            "bg timeout job should include timeout summary",
        )
        doctor = parse_json_output(run_bg("doctor", "--json", env=timeout_env).stdout)
        expect(
            doctor.get("queue_depth") == 0
            and doctor.get("stale_running") == 0
            and doctor.get("failed_jobs") == 1,
            "bg doctor should report one failed timeout job and no pending work",
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        timeout = pool.submit(check_timeout)
        completed = job_id(
            run_bg(
                "enqueue",
                "--timeout-seconds",
                "30",
                "--",
                sys.executable,
                "-c",
                'print("bg-ok")',
            )
        )
        result = run_bg("run", "--id", completed)
        expect(completed in result.stdout, "bg run output should include job id")
        expect(
            "[bg notify][complete]" in result.stderr,
            "bg run should emit completion notification when notify stack allows it",
        )
        report = parse_json_output(run_bg("read", completed, "--json").stdout)
        expect(
            report.get("job", {}).get("status") == "completed",
            "bg run should complete successful job",
        )
        expect("bg-ok" in report.get("log_tail", ""), "bg log should include output")

        queued = job_id(
            run_bg("enqueue", "--", sys.executable, "-c", 'print("queued")')
        )
        run_bg("cancel", queued)
        cancelled = parse_json_output(run_bg("read", queued, "--json").stdout)
        expect(
            cancelled.get("job", {}).get("status") == "cancelled",
            "bg cancelled job should be marked cancelled",
        )

        cleanup = parse_json_output(
            run_bg("cleanup", "--max-terminal", "1", "--json", expected=1).stdout
        )
        expect(
            cleanup.get("terminal_retention_mode") == "deferred"
            and int(cleanup.get("terminal_retention_deferred", 0)) >= 1
            and cleanup.get("pruned") == 0
            and cleanup.get("deleted_files") == 0,
            "bg cleanup should report deferred retention without pruning records or files",
        )
        preserved = parse_json_output(run_bg("read", completed, "--json").stdout)
        expect(
            preserved.get("job", {}).get("status") == "completed"
            and "bg-ok" in preserved.get("log_tail", ""),
            "bg cleanup should preserve the terminal record and its log",
        )

        expect(
            "jobs_total:" in run_bg("status").stdout,
            "bg status should print aggregate counts",
        )
        status = parse_json_output(run_bg("status", "--json").stdout)
        owner = status.get("runtime_owner", {})
        expect(
            owner.get("execution_backend") == "/bg"
            and owner.get("observability_surface") == "/agent-pool",
            "bg status should declare bg as execution backend and agent-pool as observability surface",
        )
        expect(
            "queue_depth" in status
            and "stale_running" in status
            and isinstance(status.get("counts"), dict),
            "bg status should expose queue depth and stale-running signals",
        )

        started = job_id(
            run_bg("start", "--", sys.executable, "-c", 'print("bg-start")')
        )
        _wait_for_fixture_background_job(bg_dir, started)
        report = parse_json_output(run_bg("read", started, "--json").stdout)
        job = report.get("job", {})
        expect(
            job.get("id") == started
            and job.get("status") == "completed"
            and report.get("meta_exists") is True,
            "bg start should publish the completed job and its metadata",
        )
        expect(
            "bg-start" in report.get("log_tail", ""),
            "bg start log should include output",
        )
        doctor = parse_json_output(run_bg("doctor", "--json").stdout)
        expect(doctor.get("result") == "PASS", "bg doctor should pass")
        expect(
            isinstance(doctor.get("notify"), dict),
            "bg doctor should include notify diagnostics",
        )
        timeout.result()


def load_json_file(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def plan_runtime_path(config_path: Path) -> Path:
    return config_path.parent / "my_opencode" / "runtime" / "plan_execution.json"


def load_plan_runtime(config_path: Path) -> dict:
    runtime_path = plan_runtime_path(config_path)
    expect(runtime_path.exists(), "plan runtime state file should exist")
    return load_json_file(runtime_path)


def save_plan_runtime(config_path: Path, runtime: dict) -> None:
    runtime_path = plan_runtime_path(config_path)
    runtime_path.parent.mkdir(parents=True, exist_ok=True)
    runtime_path.write_text(json.dumps(runtime, indent=2) + "\n", encoding="utf-8")


class LocalTcpProbeServer:
    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self) -> None:
        self.sock.settimeout(0.2)
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            try:
                conn.close()
            except OSError:
                pass

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass
        self.thread.join(timeout=1)


def main() -> int:
    # Inherited Git overrides can redirect fixture mutations into a real repo.
    safe_environment = _isolated_git_environment(dict(os.environ))
    for name in tuple(os.environ):
        if name.startswith("GIT_"):
            del os.environ[name]
    os.environ.update({
        name: value for name, value in safe_environment.items() if name.startswith("GIT_")
    })
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        home = tmp / "home"
        home.mkdir(parents=True, exist_ok=True)
        # Child commands and direct runtime helpers must not inherit caller state paths.
        safe_environment = _isolated_application_environment(dict(os.environ), tmp, home)
        for name in tuple(os.environ):
            if name not in safe_environment:
                del os.environ[name]
        os.environ.update(safe_environment)
        (tmp / "xdg-runtime").mkdir(mode=0o700)
        tempfile.tempdir = str(tmp)
        test_env = os.environ.copy()
        test_env["HOME"] = str(home)
        cfg = tmp / "opencode.json"
        shutil.copy2(BASE_CONFIG, cfg)

        base_config_payload = load_json_file(cfg)
        expect(set(base_config_payload["commands"]) == {"check", "review", "pickup", "handoff"},
               "expected the native V2 workflow")
        expect(not base_config_payload.get("plugins"), "plugins must remain opt-in")
        expect(
            str(base_config_payload.get("default_agent") or "") == "build",
            "default_agent should remain build",
        )
        codememory_workflow_doc = REPO_ROOT / "docs" / "codememory-workflow.md"
        codememory_conventions_doc = REPO_ROOT / "docs" / "codememory-conventions.md"
        codememory_scope_config = REPO_ROOT / ".codememory" / "config.sqlite.yaml"
        expect(codememory_workflow_doc.exists(), "docs/codememory-workflow.md should exist")
        expect(codememory_conventions_doc.exists(), "docs/codememory-conventions.md should exist")
        expect(codememory_scope_config.exists(), ".codememory/config.sqlite.yaml should exist")
        expect(
            "dmoliveira/my_opencode" in codememory_workflow_doc.read_text(encoding="utf-8"),
            "Codememory workflow doc should mention the my_opencode scope",
        )
        expect(
            "dmoliveira/my_opencode" in codememory_conventions_doc.read_text(encoding="utf-8"),
            "Codememory conventions doc should mention the my_opencode scope",
        )
        expect(
            "dmoliveira/my_opencode" in codememory_scope_config.read_text(encoding="utf-8"),
            ".codememory/config.sqlite.yaml should set the my_opencode scope",
        )
        healthy_signals = {
            "observed_at": "2026-02-14T00:00:00Z",
            "validation_targets": {
                "validate": True,
                "selftest": True,
                "install_test": True,
            },
            "git": {"clean_worktree": True, "behind_remote": False},
            "runtime_policy": {
                "budget_profile": "balanced",
                "hooks_enabled": False,
                "disabled_hooks": [],
            },
            "automation": {"bg_failed_jobs": 0, "doctor_failed_count": 0},
            "freshness": {
                "stale_checkpoints": 0,
                "overdue_followups": 0,
                "stale_branches": 0,
            },
        }
        healthy_indicators = build_indicators(healthy_signals)
        healthy_report = evaluate_health(healthy_indicators)
        expect(
            healthy_report.get("status") == "healthy"
            and float(healthy_report.get("score") or 0.0) == 100.0,
            "health score should be healthy for all-pass indicators",
        )

        critical_signals = {
            "observed_at": "2026-02-14T00:00:00Z",
            "validation_targets": {
                "validate": False,
                "selftest": True,
                "install_test": True,
            },
            "git": {"clean_worktree": False, "behind_remote": False},
            "runtime_policy": {
                "budget_profile": "balanced",
                "hooks_enabled": False,
                "disabled_hooks": [],
            },
            "automation": {"bg_failed_jobs": 1, "doctor_failed_count": 0},
            "freshness": {
                "stale_checkpoints": 0,
                "overdue_followups": 0,
                "stale_branches": 0,
            },
        }
        critical_indicators = build_indicators(critical_signals)
        critical_report = evaluate_health(critical_indicators)
        expect(
            critical_report.get("status") == "critical",
            "health score should become critical when multiple fail indicators are present",
        )
        expect(
            "validation_suite_failed" in set(critical_report.get("reason_codes", [])),
            "health score should surface validation_suite_failed reason code",
        )

        warning_signals = {
            "observed_at": "2026-02-14T00:00:00Z",
            "validation_targets": {
                "validate": True,
                "selftest": True,
                "install_test": True,
            },
            "git": {"clean_worktree": True, "behind_remote": False},
            "runtime_policy": {
                "budget_profile": "extended",
                "hooks_enabled": False,
                "disabled_hooks": [],
            },
            "automation": {"bg_failed_jobs": 0, "doctor_failed_count": 0},
            "freshness": {
                "stale_checkpoints": 0,
                "overdue_followups": 0,
                "stale_branches": 0,
            },
        }
        warning_indicators = build_indicators(warning_signals)
        suppression_start = datetime(2026, 2, 14, 0, 0, tzinfo=UTC)
        suppression_summary_1, suppression_state_1 = apply_suppression_window(
            warning_indicators,
            {"suppression": {}, "updated_at": None},
            now=suppression_start,
        )
        expect(
            suppression_summary_1.get("emitted_count", 0) >= 1,
            "suppression should emit first warning observation",
        )
        suppression_summary_2, _ = apply_suppression_window(
            warning_indicators,
            suppression_state_1,
            now=suppression_start + timedelta(hours=1),
        )
        expect(
            suppression_summary_2.get("suppressed_count", 0) >= 1,
            "suppression should suppress repeated warning signals inside window",
        )

        save_health_state(cfg, suppression_state_1)
        loaded_state = load_health_state(cfg)
        expect(
            isinstance(loaded_state.get("suppression"), dict),
            "health state should persist suppression map",
        )
        snapshot_paths = persist_health_snapshot(
            cfg,
            {
                "observed_at": "2026-02-14T00:00:00Z",
                "score": 82.5,
                "status": "degraded",
                "indicators": warning_indicators,
                "reason_codes": ["policy_drift_detected"],
                "next_actions": ["restore expected budget profile baseline"],
                "suppression": suppression_summary_2,
                "weight_normalized": False,
            },
        )
        expect(
            Path(str(snapshot_paths.get("latest", ""))).exists()
            and Path(str(snapshot_paths.get("history", ""))).exists(),
            "health snapshot persistence should write latest and history files",
        )

        health_repo = tmp / "health_repo"
        health_repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=health_repo,
        )
        subprocess.run(
            ["git", "config", "user.email", "selftest@example.com"],
            capture_output=True,
            text=True,
            check=False,
            cwd=health_repo,
        )
        subprocess.run(
            ["git", "config", "user.name", "Selftest"],
            capture_output=True,
            text=True,
            check=False,
            cwd=health_repo,
        )
        (health_repo / "README.md").write_text("health fixture\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "README.md"],
            capture_output=True,
            text=True,
            check=False,
            cwd=health_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "seed health fixture"],
            capture_output=True,
            text=True,
            check=False,
            cwd=health_repo,
        )

        health_env = os.environ.copy()
        health_env["OPENCODE_CONFIG_PATH"] = str(cfg)
        health_env["HOME"] = str(home)
        health_env.pop("SUPERMEMORY_API_KEY", None)
        health_env.pop("MORPH_API_KEY", None)

        health_status = subprocess.run(
            [
                sys.executable,
                str(HEALTH_COMMAND_SCRIPT),
                "status",
                "--force-refresh",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=health_env,
            check=False,
            cwd=health_repo,
        )
        expect(
            health_status.returncode == 0,
            "health command status should succeed with force-refresh",
        )
        health_status_payload = parse_json_output(health_status.stdout)
        expect(
            health_status_payload.get("result") == "PASS"
            and health_status_payload.get("status")
            in {"healthy", "degraded", "critical"},
            "health status should return a valid status payload",
        )

        health_status_repeat = subprocess.run(
            [
                sys.executable,
                str(HEALTH_COMMAND_SCRIPT),
                "status",
                "--force-refresh",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=health_env,
            check=False,
            cwd=health_repo,
        )
        expect(
            health_status_repeat.returncode == 0,
            "health status repeat run should succeed",
        )
        health_status_repeat_payload = parse_json_output(health_status_repeat.stdout)
        expect(
            health_status_repeat_payload.get("score")
            == health_status_payload.get("score")
            and health_status_repeat_payload.get("status")
            == health_status_payload.get("status"),
            "health scoring should be deterministic across repeated runs with unchanged signals",
        )

        health_trend = subprocess.run(
            [
                sys.executable,
                str(HEALTH_COMMAND_SCRIPT),
                "trend",
                "--limit",
                "5",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=health_env,
            check=False,
            cwd=health_repo,
        )
        expect(
            health_trend.returncode == 0,
            "health command trend should succeed",
        )
        health_trend_payload = parse_json_output(health_trend.stdout)
        expect(
            int(health_trend_payload.get("count", 0)) >= 1,
            "health trend should include at least one snapshot entry",
        )

        health_drift = subprocess.run(
            [sys.executable, str(HEALTH_COMMAND_SCRIPT), "drift", "--json"],
            capture_output=True,
            text=True,
            env=health_env,
            check=False,
            cwd=health_repo,
        )
        expect(
            health_drift.returncode == 0,
            "health command drift should succeed",
        )
        health_drift_payload = parse_json_output(health_drift.stdout)
        expect(
            health_drift_payload.get("result") == "PASS"
            and "drift_count" in health_drift_payload,
            "health drift should return drift summary fields",
        )

        cfg_payload = json.loads(cfg.read_text(encoding="utf-8"))
        budget_runtime = (
            cfg_payload.get("budget_runtime")
            if isinstance(cfg_payload.get("budget_runtime"), dict)
            else {}
        )
        budget_runtime["profile"] = "extended"
        cfg_payload["budget_runtime"] = budget_runtime
        cfg.write_text(json.dumps(cfg_payload, indent=2) + "\n", encoding="utf-8")

        health_drift_precise = subprocess.run(
            [
                sys.executable,
                str(HEALTH_COMMAND_SCRIPT),
                "drift",
                "--force-refresh",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=health_env,
            check=False,
            cwd=health_repo,
        )
        expect(
            health_drift_precise.returncode == 0,
            "health drift force-refresh should succeed",
        )
        health_drift_precise_payload = parse_json_output(health_drift_precise.stdout)
        expect(
            "policy_drift_detected"
            in set(health_drift_precise_payload.get("reason_codes", [])),
            "health drift should surface policy_drift_detected for budget profile drift",
        )
        precise_indicators = {
            str(item.get("indicator_id"))
            for item in health_drift_precise_payload.get("drift", [])
            if isinstance(item, dict)
        }
        expect(
            "runtime_policy_drift" in precise_indicators,
            "health drift should attribute profile mismatch to runtime_policy_drift indicator",
        )

        health_doctor = subprocess.run(
            [sys.executable, str(HEALTH_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=health_env,
            check=False,
            cwd=health_repo,
        )
        expect(
            health_doctor.returncode == 0,
            "health command doctor should pass when collector and policy exist",
        )
        health_doctor_payload = parse_json_output(health_doctor.stdout)
        expect(
            health_doctor_payload.get("result") == "PASS",
            "health doctor should report pass",
        )

        knowledge_repo = tmp / "knowledge_repo"
        knowledge_repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            ["git", "config", "user.email", "selftest@example.com"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            ["git", "config", "user.name", "Selftest"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        (knowledge_repo / "README.md").write_text(
            "knowledge fixture\n", encoding="utf-8"
        )
        subprocess.run(
            ["git", "add", "README.md"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "seed knowledge fixture"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            ["git", "checkout", "-b", "feature/e27-t2"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        (knowledge_repo / "notes.txt").write_text("task signal\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "notes.txt"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "Add E27-T2 capture notes"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            ["git", "checkout", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )
        subprocess.run(
            [
                "git",
                "merge",
                "--no-ff",
                "feature/e27-t2",
                "-m",
                "Merge pull request #999 from selftest/feature/e27-t2 E27-T2",
            ],
            capture_output=True,
            text=True,
            check=False,
            cwd=knowledge_repo,
        )

        digest_dir = home / ".config" / "opencode" / "digests"
        digest_dir.mkdir(parents=True, exist_ok=True)
        (digest_dir / "e27-t2.json").write_text(
            json.dumps(
                {
                    "timestamp": "2026-02-14T00:00:00Z",
                    "reason": "E27-T2 lifecycle verification",
                    "cwd": str(knowledge_repo),
                    "branch": "main",
                    "changes": 3,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        pr_signals = collect_pr_signals(knowledge_repo, limit=5)
        expect(
            any(
                int(item.get("metadata", {}).get("pr_number") or 0) == 999
                for item in pr_signals
            ),
            "knowledge pipeline should extract merged PR signals with PR number",
        )

        digest_signals = collect_task_digest_signals(digest_dir, limit=5)
        expect(
            any(
                str(item.get("source_link", "")).startswith("digest:")
                for item in digest_signals
            ),
            "knowledge pipeline should extract task digest signals",
        )

        knowledge_drafts = generate_draft_entries(pr_signals + digest_signals)
        e27_draft = next(
            (
                entry
                for entry in knowledge_drafts
                if str(entry.get("entry_id", "")).startswith("kc-e27-t2")
            ),
            None,
        )
        expect(
            isinstance(e27_draft, dict)
            and len(e27_draft.get("evidence_sources", [])) >= 2,
            "knowledge pipeline should generate grouped draft entries with source links",
        )
        if not isinstance(e27_draft, dict):
            raise RuntimeError("knowledge pipeline draft entry missing")

        reviewed_entry, review_failures = transition_entry(
            e27_draft,
            target_status="review",
        )
        expect(
            not review_failures and reviewed_entry.get("status") == "review",
            "knowledge pipeline should allow draft-to-review transition when quality gates pass",
        )

        published_entry, publish_failures = transition_entry(
            reviewed_entry,
            target_status="published",
            approved_by="selftest-reviewer",
        )
        expect(
            not publish_failures and published_entry.get("status") == "published",
            "knowledge pipeline should allow review-to-published transition with approval metadata",
        )

        learn_env = os.environ.copy()
        learn_env["OPENCODE_CONFIG_PATH"] = str(cfg)
        learn_env["HOME"] = str(home)
        learn_env.pop("SUPERMEMORY_API_KEY", None)
        learn_env.pop("MORPH_API_KEY", None)

        learn_capture = subprocess.run(
            [
                sys.executable,
                str(LEARN_COMMAND_SCRIPT),
                "capture",
                "--limit",
                "5",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_capture.returncode == 0,
            "learn capture should succeed",
        )
        learn_capture_payload = parse_json_output(learn_capture.stdout)
        expect(
            int(learn_capture_payload.get("total_entries", 0)) >= 1,
            "learn capture should persist at least one entry",
        )
        captured_entries = learn_capture_payload.get("entries", [])
        capture_entry_id = ""
        if isinstance(captured_entries, list):
            for entry in captured_entries:
                if not isinstance(entry, dict):
                    continue
                if len(entry.get("evidence_sources", [])) >= 2:
                    capture_entry_id = str(entry.get("entry_id", ""))
                    break
            if (
                not capture_entry_id
                and captured_entries
                and isinstance(captured_entries[0], dict)
            ):
                capture_entry_id = str(captured_entries[0].get("entry_id", ""))
        expect(bool(capture_entry_id), "learn capture should return an entry id")

        learn_entries_path = Path(str(learn_capture_payload.get("entries_path", "")))
        if learn_entries_path.exists():
            learn_entries_payload = json.loads(
                learn_entries_path.read_text(encoding="utf-8")
            )
            if isinstance(learn_entries_payload, list):
                mutated_entries = []
                for entry in learn_entries_payload:
                    if not isinstance(entry, dict):
                        continue
                    if str(entry.get("entry_id", "")) == capture_entry_id:
                        sources = [
                            str(item) for item in entry.get("evidence_sources", [])
                        ]
                        if len(sources) < 2:
                            sources.append("digest:selftest-extra-source.json")
                        entry["evidence_sources"] = sorted(set(sources))
                    mutated_entries.append(entry)
                learn_entries_path.write_text(
                    json.dumps(mutated_entries, indent=2) + "\n",
                    encoding="utf-8",
                )

        learn_review_low_confidence = subprocess.run(
            [
                sys.executable,
                str(LEARN_COMMAND_SCRIPT),
                "review",
                "--entry-id",
                capture_entry_id,
                "--confidence",
                "40",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_review_low_confidence.returncode != 0,
            "learn review should fail when confidence is below threshold",
        )

        learn_review = subprocess.run(
            [
                sys.executable,
                str(LEARN_COMMAND_SCRIPT),
                "review",
                "--entry-id",
                capture_entry_id,
                "--summary",
                "E27-T2 reviewed guidance",
                "--confidence",
                "88",
                "--risk",
                "high",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_review.returncode == 0,
            "learn review should succeed",
        )
        learn_review_payload = parse_json_output(learn_review.stdout)
        expect(
            str(learn_review_payload.get("status", "")) == "review",
            "learn review should promote entry to review status",
        )

        learn_publish_requires_second_approval = subprocess.run(
            [
                sys.executable,
                str(LEARN_COMMAND_SCRIPT),
                "publish",
                "--entry-id",
                capture_entry_id,
                "--approved-by",
                "selftest-reviewer",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_publish_requires_second_approval.returncode != 0,
            "learn publish should fail for high-risk entries without second approval",
        )

        learn_publish = subprocess.run(
            [
                sys.executable,
                str(LEARN_COMMAND_SCRIPT),
                "publish",
                "--entry-id",
                capture_entry_id,
                "--approved-by",
                "selftest-reviewer-2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_publish.returncode == 0,
            "learn publish should succeed after second approval",
        )
        learn_publish_payload = parse_json_output(learn_publish.stdout)
        expect(
            str(learn_publish_payload.get("status", "")) == "published",
            "learn publish should promote entry to published status",
        )
        expect(
            isinstance(learn_publish_payload.get("integrations", {}), dict),
            "learn publish should return integration payload",
        )

        learn_search = subprocess.run(
            [
                sys.executable,
                str(LEARN_COMMAND_SCRIPT),
                "search",
                "--query",
                "e27-t2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_search.returncode == 0,
            "learn search should succeed",
        )
        learn_search_payload = parse_json_output(learn_search.stdout)
        expect(
            int(learn_search_payload.get("count", 0)) >= 1,
            "learn search should return matching entries",
        )

        learn_doctor = subprocess.run(
            [sys.executable, str(LEARN_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=learn_env,
            check=False,
            cwd=knowledge_repo,
        )
        expect(
            learn_doctor.returncode == 0,
            "learn doctor should pass when command and contract are present",
        )
        learn_doctor_payload = parse_json_output(learn_doctor.stdout)
        expect(
            learn_doctor_payload.get("result") == "PASS",
            "learn doctor should report pass",
        )

        digest_path = home / ".config" / "opencode" / "digests" / "selftest.json"
        session_index_path = home / ".config" / "opencode" / "sessions" / "index.json"
        session_index_path.parent.mkdir(parents=True, exist_ok=True)
        session_index_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "generated_at": "2025-01-01T00:00:00+00:00",
                    "sessions": [
                        {
                            "session_id": "stale-session",
                            "cwd": "/tmp/stale",
                            "started_at": "2025-01-01T00:00:00+00:00",
                            "last_event_at": "2025-01-01T00:00:00+00:00",
                            "event_count": 1,
                            "last_reason": "manual",
                            "reasons": ["manual"],
                            "plan_ids": [],
                            "events": [
                                {
                                    "timestamp": "2025-01-01T00:00:00+00:00",
                                    "reason": "manual",
                                    "changes": 0,
                                    "branch": "main",
                                    "plan_status": "idle",
                                    "plan_id": None,
                                }
                            ],
                        }
                    ],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        session_index_path.chmod(0o600)
        digest_env = os.environ.copy()
        digest_env["MY_OPENCODE_DIGEST_PATH"] = str(digest_path)
        digest_env["MY_OPENCODE_SESSION_INDEX_PATH"] = str(session_index_path)
        digest_env["OPENCODE_SESSION_ID"] = "selftest-session"
        digest_env["MY_OPENCODE_SESSION_ID"] = "selftest-session"
        missing_runtime_dir = tmp / "missing-runtime"
        missing_runtime_dir.mkdir(mode=0o700)
        digest_env["MY_OPENCODE_RUNTIME_DB_PATH"] = str(
            missing_runtime_dir / "opencode.db"
        )
        digest_env["OPENCODE_SESSION_ID"] = "selftest-session"
        digest_env["MY_OPENCODE_SESSION_ID"] = "selftest-session"

        result = subprocess.run(
            [sys.executable, str(DIGEST_SCRIPT), "run", "--reason", "selftest"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"digest run failed: {result.stderr}")
        expect(digest_path.exists(), "digest run should create digest file")
        digest = load_json_file(digest_path)
        expect(digest.get("reason") == "selftest", "digest reason should match")
        raw_session_index_result = digest.get("session_index")
        session_index_result: dict = (
            raw_session_index_result
            if isinstance(raw_session_index_result, dict)
            else {}
        )
        expect(
            session_index_result.get("result") == "PASS",
            "digest run should persist session metadata index",
        )
        expect(
            digest_path.stat().st_mode & 0o777 == 0o600,
            "digest run should publish digest as 0600",
        )
        expect(
            session_index_path.stat().st_mode & 0o777 == 0o600,
            "digest run should publish session index as 0600",
        )
        expect(
            digest_path.with_name(f"{digest_path.name}.lock").stat().st_mode
            & 0o777
            == 0o600,
            "digest run should keep the digest lock private",
        )
        expect(
            session_index_path.with_name(
                f"{session_index_path.name}.lock"
            ).stat().st_mode
            & 0o777
            == 0o600,
            "digest run should keep the session-index lock private",
        )

        raw_session_index = load_json_file(session_index_path)
        session_index: dict = (
            raw_session_index if isinstance(raw_session_index, dict) else {}
        )
        raw_index_sessions = session_index.get("sessions")
        index_sessions: list[dict] = (
            raw_index_sessions if isinstance(raw_index_sessions, list) else []
        )
        expect(
            isinstance(index_sessions, list)
            and any(
                isinstance(item, dict)
                and item.get("session_id") == "selftest-session"
                and int(item.get("event_count", 0)) >= 1
                for item in index_sessions
            ),
            "session index should include active selftest session entry",
        )
        expect(
            not any(
                isinstance(item, dict) and item.get("session_id") == "stale-session"
                for item in index_sessions
            ),
            "session index should prune stale sessions using retention policy",
        )

        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "list", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"session list --json failed: {result.stderr}")
        session_list_payload = parse_json_output(result.stdout)
        expect(
            session_list_payload.get("result") == "PASS"
            and session_list_payload.get("count", 0) >= 1,
            "session list should return at least one indexed session",
        )

        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "show", "selftest-session", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"session show --json failed: {result.stderr}")
        session_show_payload = parse_json_output(result.stdout)
        expect(
            session_show_payload.get("result") == "PASS"
            and session_show_payload.get("session", {}).get("session_id")
            == "selftest-session",
            "session show should resolve indexed session by id",
        )

        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "current", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"session current --json failed: {result.stderr}"
        )
        session_current_payload = parse_json_output(result.stdout)
        expect(
            session_current_payload.get("result") == "PASS"
            and session_current_payload.get("session", {}).get("session_id")
            == "selftest-session",
            "session current should resolve the active session id",
        )

        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "search", "selftest", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"session search --json failed: {result.stderr}")
        session_search_payload = parse_json_output(result.stdout)
        expect(
            session_search_payload.get("result") == "PASS"
            and session_search_payload.get("count", 0) >= 1,
            "session search should match indexed selftest session",
        )

        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"session doctor --json failed: {result.stderr}")
        session_doctor_payload = parse_json_output(result.stdout)
        expect(
            session_doctor_payload.get("result") == "PASS",
            "session doctor should pass when index is readable",
        )

        sidecar_bytes = {
            "index": session_index_path.read_bytes(),
            "digest": digest_path.read_bytes(),
        }
        sidecar_identities = {
            "index": (session_index_path.stat().st_dev, session_index_path.stat().st_ino),
            "digest": (digest_path.stat().st_dev, digest_path.stat().st_ino),
        }
        session_index_path.chmod(0o644)
        digest_path.chmod(0o700)
        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "repair-sidecars", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 1,
            "session repair-sidecars preview should fail while repair is required",
        )
        repair_preview = parse_json_output(result.stdout)
        expect(
            repair_preview.get("reason_code") == "session_sidecar_repair_required"
            and repair_preview.get("changed_count") == 0,
            "session repair-sidecars preview should report zero-mutation candidates",
        )
        expect(
            session_index_path.stat().st_mode & 0o777 == 0o644
            and digest_path.stat().st_mode & 0o777 == 0o700,
            "session repair-sidecars preview should not change modes",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(SESSION_SCRIPT),
                "repair-sidecars",
                "--apply",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"session repair-sidecars apply failed: {result.stderr}",
        )
        repair_apply = parse_json_output(result.stdout)
        expect(
            repair_apply.get("result") == "PASS"
            and repair_apply.get("changed_count") == 2
            and repair_apply.get("partial") is False,
            "session repair-sidecars apply should narrow both active sidecars",
        )
        expect(
            session_index_path.read_bytes() == sidecar_bytes["index"]
            and digest_path.read_bytes() == sidecar_bytes["digest"],
            "session repair-sidecars should preserve sidecar bytes",
        )
        expect(
            (session_index_path.stat().st_dev, session_index_path.stat().st_ino)
            == sidecar_identities["index"]
            and (digest_path.stat().st_dev, digest_path.stat().st_ino)
            == sidecar_identities["digest"],
            "session repair-sidecars should preserve sidecar inode identity",
        )

        result = subprocess.run(
            [sys.executable, str(SESSION_SCRIPT), "handoff", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"session handoff --json failed: {result.stderr}"
        )
        session_handoff_payload = parse_json_output(result.stdout)
        expect(
            session_handoff_payload.get("result") == "PASS"
            and session_handoff_payload.get("session_id") == "selftest-session",
            "session handoff should resolve latest indexed session",
        )
        expect(
            isinstance(session_handoff_payload.get("next_actions"), list)
            and len(session_handoff_payload.get("next_actions", [])) >= 2,
            "session handoff should include actionable next steps",
        )
        expect(
            isinstance(session_handoff_payload.get("launch_command"), str)
            and session_handoff_payload.get("launch_command", "").startswith(
                "opencode "
            ),
            "session handoff should include a launch command for reopening in the target cwd",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(SESSION_SCRIPT),
                "handoff",
                "--launch-cwd",
                str(REPO_ROOT),
                "--fork",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"session handoff --launch-cwd --fork --json failed: {result.stderr}",
        )
        session_handoff_launch_payload = parse_json_output(result.stdout)
        expect(
            session_handoff_launch_payload.get("launch_cwd") == str(REPO_ROOT),
            "session handoff should honor explicit launch cwd overrides",
        )
        expect(
            session_handoff_launch_payload.get("resume_command", "").endswith(
                " --fork"
            ),
            "session handoff should expose fork resume command when requested",
        )

        init_workspace = tmp / "init-deep-workspace"
        src_dir = init_workspace / "src"
        pkg_dir = src_dir / "pkg"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (src_dir / "main.py").write_text("print('ok')\n", encoding="utf-8")
        (pkg_dir / "util.py").write_text("def run():\n    return 1\n", encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(INIT_DEEP_SCRIPT), "--max-depth", "2", "--json"],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=init_workspace,
        )
        expect(result.returncode == 0, f"init-deep --json failed: {result.stderr}")
        init_payload = parse_json_output(result.stdout)
        expect(
            init_payload.get("result") == "PASS"
            and init_payload.get("created_count", 0) >= 2,
            "init-deep should create AGENTS scaffolding for code directories",
        )
        expect(
            (init_workspace / "AGENTS.md").exists()
            and (src_dir / "AGENTS.md").exists(),
            "init-deep should create AGENTS files at root and nested code scope",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CONTINUATION_STOP_SCRIPT),
                "--reason",
                "selftest cleanup",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"continuation-stop --json failed: {result.stderr}",
        )
        continuation_payload = parse_json_output(result.stdout)
        expect(
            continuation_payload.get("result") == "PASS"
            and continuation_payload.get("actions", {})
            .get("resume_disable", {})
            .get("enabled")
            is False,
            "continuation-stop should stop continuation and disable resume",
        )

        productivity_env = digest_env.copy()
        productivity_env["HOME"] = str(home)
        productivity_env["MY_OPENCODE_SHARED_MEMORY_PATH"] = str(
            tmp / "shared-memory.db"
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "claim",
                "issue-101",
                "--by",
                "agent:orchestrator",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"claims claim failed: {result.stderr}")
        claims_payload = parse_json_output(result.stdout)
        expect(
            claims_payload.get("result") == "PASS"
            and claims_payload.get("status") == "active",
            "claims claim should create active claim",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "handoff",
                "issue-101",
                "--to",
                "human:alex",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"claims handoff failed: {result.stderr}")
        claims_handoff_payload = parse_json_output(result.stdout)
        expect(
            claims_handoff_payload.get("status") == "handoff-pending",
            "claims handoff should set handoff-pending state",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "handoff",
                "issue-101",
                "--to",
                "",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "claims handoff should reject blank handoff owners",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "accept-handoff",
                "issue-101",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"claims accept-handoff failed: {result.stderr}",
        )
        claims_accept_payload = parse_json_output(result.stdout)
        expect(
            claims_accept_payload.get("status") == "active"
            and claims_accept_payload.get("owner") == "human:alex",
            "claims accept-handoff should transfer ownership",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "handoff",
                "issue-101",
                "--to",
                "human:sam",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"claims second handoff failed: {result.stderr}")

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "reject-handoff",
                "issue-101",
                "--reason",
                "needs more context",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"claims reject-handoff failed: {result.stderr}",
        )
        claims_reject_payload = parse_json_output(result.stdout)
        expect(
            claims_reject_payload.get("status") == "active"
            and claims_reject_payload.get("owner") == "human:alex",
            "claims reject-handoff should keep current owner active",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "handoff",
                "issue-101",
                "--to",
                "human:zoe",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"claims active handoff after reject failed: {result.stderr}",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "release",
                "issue-101",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"claims release issue-101 failed: {result.stderr}"
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "handoff",
                "issue-101",
                "--to",
                "human:pat",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "claims handoff should reject non-active claims",
        )

        claims_state_path = Path(productivity_env["MY_OPENCODE_CLAIMS_PATH"])
        claims_state = load_json_file(claims_state_path)
        claims_state_claims = claims_state.get("claims")
        agent_pool_path = Path(productivity_env["MY_OPENCODE_AGENT_POOL_PATH"])
        previous_agent_pool_text = None
        if agent_pool_path.exists():
            previous_agent_pool_text = agent_pool_path.read_text(encoding="utf-8")
        agent_pool_path.parent.mkdir(parents=True, exist_ok=True)
        agent_pool_path.write_text(
            json.dumps(
                {
                    "agents": [
                        {
                            "agent_id": "alex",
                            "status": "active",
                            "role": "coder",
                            "load": 1,
                        }
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        if isinstance(claims_state_claims, dict):
            claims_state_claims["issue-101"]["updated_at"] = "2000-01-01T00:00:00Z"
            claims_state_claims["issue-101"]["status"] = "active"
            claims_state_claims["issue-101"]["owner"] = "agent:alex"
            claims_state_claims["issue-101"]["handoff_to"] = None
            claims_state_path.parent.mkdir(parents=True, exist_ok=True)
            claims_state_path.write_text(
                json.dumps(claims_state, indent=2) + "\n", encoding="utf-8"
            )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "expire-stale",
                "--hours",
                "1",
                "--apply",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"claims expire-stale failed: {result.stderr}")
        claims_expire_payload = parse_json_output(result.stdout)
        expect(
            "issue-101" in claims_expire_payload.get("updated", []),
            "claims expire-stale should expire stale claims in apply mode",
        )
        agent_pool_state = load_json_file(agent_pool_path)
        agent_entries = (
            agent_pool_state.get("agents") if isinstance(agent_pool_state, dict) else []
        )
        agent_alex = {}
        if isinstance(agent_entries, list):
            for entry in agent_entries:
                if (
                    isinstance(entry, dict)
                    and str(entry.get("agent_id") or "") == "alex"
                ):
                    agent_alex = entry
                    break
        expect(
            int(agent_alex.get("load") or 0) == 0,
            "claims expire-stale should decrement agent pool load for expired owners",
        )
        if previous_agent_pool_text is None:
            agent_pool_path.unlink(missing_ok=True)
        else:
            agent_pool_path.write_text(previous_agent_pool_text, encoding="utf-8")

        wf_path = tmp / "wf-selftest.json"
        wf_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {"id": "run", "action": "execute"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow run failed: {result.stderr}")
        wf_payload = parse_json_output(result.stdout)
        expect(
            wf_payload.get("result") == "PASS"
            and wf_payload.get("status") == "completed",
            "workflow run should execute steps and finish completed",
        )
        expect(
            wf_payload.get("completed_steps") == 2
            and len(wf_payload.get("steps", [])) == 2,
            "workflow run should record per-step execution results",
        )
        expect(
            wf_payload.get("execution_mode") == "dry-run",
            "workflow run should default to dry-run execution mode",
        )
        expect(
            wf_payload.get("model_routing", {}).get("entrypoint") == "workflow",
            "workflow run should expose entrypoint model routing metadata",
        )
        expect(
            "task_graph_path" not in wf_payload,
            "workflow dry-run should not claim shared task graph snapshot state",
        )
        workflow_task_graph_path = Path(str(tmp / "task-graph-dry-run.json"))
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(workflow_task_graph_path)
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"task graph ready failed: {result.stderr}")
        task_ready_payload = parse_json_output(result.stdout)
        expect(
            task_ready_payload.get("count") == 0,
            "workflow dry-run should not mutate shared ready tasks",
        )
        expect(
            isinstance(task_ready_payload.get("summary", {}), dict)
            and task_ready_payload.get("summary", {}).get("lane_count") == 0,
            "task graph ready should expose lane summary for empty graph state",
        )

        wf_exec_path = tmp / "wf-selftest-exec.json"
        wf_exec_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-exec",
                    "steps": [
                        {
                            "id": "verify",
                            "action": "run-check",
                            "depends_on": ["prep"],
                            "command": [
                                "python3",
                                "scripts/claims_command.py",
                                "doctor",
                                "--json",
                            ],
                        },
                        {"id": "prep", "action": "gather-context"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_exec_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow execute run failed: {result.stderr}",
        )
        wf_exec_payload = parse_json_output(result.stdout)
        expect(
            wf_exec_payload.get("execution_mode") == "execute"
            and wf_exec_payload.get("ordered_step_ids") == ["prep", "verify"],
            "workflow execute should respect dependency ordering",
        )

        wf_skip_path = tmp / "wf-selftest-skip.json"
        wf_skip_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-skip",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {
                            "id": "only-on-failure",
                            "action": "run-fallback",
                            "when": "on_failure",
                        },
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_skip_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow skip run failed: {result.stderr}")
        wf_skip_payload = parse_json_output(result.stdout)
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(
            wf_skip_payload.get("task_graph_path") or ""
        )
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph ready failed after skip workflow: {result.stderr}",
        )
        wf_skip_ready_payload = parse_json_output(result.stdout)
        wf_skip_ready_tasks = [
            item
            for item in wf_skip_ready_payload.get("tasks", [])
            if isinstance(item, dict)
            and item.get("metadata", {}).get("run_id") == wf_skip_payload.get("run_id")
        ]
        expect(
            not wf_skip_ready_tasks,
            "workflow on_failure steps skipped on success should not become ready tasks",
        )
        expect(
            isinstance(wf_skip_ready_payload.get("blocked", []), list)
            and isinstance(wf_skip_ready_payload.get("summary", {}), dict),
            "task graph ready should expose blocked detail payloads",
        )

        wf_prefix_path = tmp / "wf-selftest-prefix.json"
        wf_prefix_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-prefix",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {"id": "verify", "action": "run-fixed"},
                        {
                            "id": "after-success",
                            "action": "run-after",
                            "when": "on_success",
                        },
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_prefix_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow prefix run failed: {result.stderr}")
        wf_prefix_payload = parse_json_output(result.stdout)
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(
            wf_prefix_payload.get("task_graph_path") or ""
        )
        result = subprocess.run(
            [
                sys.executable,
                str(TASK_GRAPH_SCRIPT),
                "get",
                "workflow:" + str(wf_prefix_path.resolve()) + "#after-success",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph get failed after prefix workflow: {result.stderr}",
        )
        wf_prefix_task = parse_json_output(result.stdout).get("task", {})
        expect(
            sorted(wf_prefix_task.get("blockedBy", []))
            == sorted(
                [
                    "workflow:" + str(wf_prefix_path.resolve()) + "#prep",
                    "workflow:" + str(wf_prefix_path.resolve()) + "#verify",
                ]
            ),
            "implicit on_success task graph dependencies should include the full settled prefix",
        )

        wf_mixed_prefix_path = tmp / "wf-selftest-mixed-prefix.json"
        wf_mixed_prefix_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-mixed-prefix",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {"id": "verify", "action": "run-fixed"},
                        {
                            "id": "publish",
                            "action": "run-after",
                            "depends_on": ["verify"],
                            "when": "on_success",
                        },
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_mixed_prefix_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow mixed prefix run failed: {result.stderr}"
        )
        wf_mixed_prefix_payload = parse_json_output(result.stdout)
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(
            wf_mixed_prefix_payload.get("task_graph_path") or ""
        )
        result = subprocess.run(
            [
                sys.executable,
                str(TASK_GRAPH_SCRIPT),
                "get",
                "workflow:" + str(wf_mixed_prefix_path.resolve()) + "#publish",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph get failed after mixed prefix workflow: {result.stderr}",
        )
        wf_mixed_prefix_task = parse_json_output(result.stdout).get("task", {})
        expect(
            sorted(wf_mixed_prefix_task.get("blockedBy", []))
            == sorted(
                [
                    "workflow:" + str(wf_mixed_prefix_path.resolve()) + "#prep",
                    "workflow:" + str(wf_mixed_prefix_path.resolve()) + "#verify",
                ]
            ),
            "explicit depends_on plus on_success should still include the full settled prefix",
        )

        wf_reservation_path = tmp / "wf-selftest-reservation.json"
        wf_reservation_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-reservation",
                    "steps": [
                        {
                            "id": "write-step",
                            "action": "run-fixed",
                            "reservation_paths": ["src/owned.py"],
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_reservation_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow reservation run failed: {result.stderr}"
        )
        wf_reservation_payload = parse_json_output(result.stdout)
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(
            wf_reservation_payload.get("task_graph_path") or ""
        )
        task_id = "workflow:" + str(wf_reservation_path.resolve()) + "#write-step"
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "get", task_id, "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph get failed after reservation workflow: {result.stderr}",
        )
        reservation_task = parse_json_output(result.stdout).get("task", {})
        expect(
            reservation_task.get("metadata", {}).get("reservation_paths")
            == ["src/owned.py"],
            "workflow projection should persist reservation path metadata",
        )
        wf_reservation_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-reservation",
                    "steps": [{"id": "write-step", "action": "run-fixed"}],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_reservation_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow reservation-clear run failed: {result.stderr}",
        )
        wf_reservation_clear_payload = parse_json_output(result.stdout)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(
            wf_reservation_clear_payload.get("task_graph_path") or ""
        )
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "get", task_id, "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph get failed after reservation clear workflow: {result.stderr}",
        )
        reservation_task = parse_json_output(result.stdout).get("task", {})
        expect(
            "reservation_paths" not in reservation_task.get("metadata", {}),
            "workflow projection should clear stale reservation path metadata when removed",
        )

        result = subprocess.run(
            [sys.executable, str(GOVERNANCE_SCRIPT), "profile", "strict", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"governance strict profile failed: {result.stderr}"
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_exec_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow execute should be blocked in strict governance without authorization",
        )
        wf_blocked_payload = parse_json_output(result.stdout)
        expect(
            wf_blocked_payload.get("reason_code")
            == "governance_strict_requires_authorize",
            "workflow execute block should expose strict governance reason code",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(GOVERNANCE_SCRIPT),
                "authorize",
                "workflow.execute",
                "--ttl-minutes",
                "30",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"governance authorize failed: {result.stderr}")

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_exec_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            "workflow execute should pass after governance authorization",
        )

        result = subprocess.run(
            [sys.executable, str(GOVERNANCE_SCRIPT), "profile", "balanced", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"governance profile balanced failed: {result.stderr}",
        )

        wf_retry_path = tmp / "wf-selftest-retry.json"
        wf_retry_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-retry",
                    "steps": [
                        {
                            "id": "unstable",
                            "action": "check",
                            "simulate": "fail-once",
                            "retry": 1,
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_retry_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow retry run failed: {result.stderr}")
        wf_retry_payload = parse_json_output(result.stdout)
        unstable = (wf_retry_payload.get("steps") or [{}])[0]
        expect(
            unstable.get("status") == "passed" and unstable.get("attempts") == 2,
            "workflow retry should recover fail-once step on second attempt",
        )

        wf_when_path = tmp / "wf-selftest-when.json"
        wf_when_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-when",
                    "steps": [
                        {"id": "fail-step", "action": "fail"},
                        {
                            "id": "cleanup",
                            "action": "run-cleanup",
                            "when": "on_failure",
                        },
                        {
                            "id": "post-success",
                            "action": "run-post",
                            "when": "on_success",
                        },
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_when_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow when run failed: {result.stderr}")
        wf_when_payload = parse_json_output(result.stdout)
        step_map = {
            str(step.get("id") or ""): step
            for step in (wf_when_payload.get("steps") or [])
            if isinstance(step, dict)
        }
        expect(
            step_map.get("cleanup", {}).get("status") == "passed"
            and step_map.get("post-success", {}).get("status") == "skipped",
            "workflow when should run on_failure step and skip on_success after failure",
        )

        wf_resume_path = tmp / "wf-selftest-resume.json"
        wf_resume_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-resume",
                    "steps": [
                        {"id": "blocking", "action": "fail"},
                        {"id": "after", "action": "run-after", "when": "on_success"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_resume_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow initial fail run failed: {result.stderr}"
        )
        wf_fail_payload = parse_json_output(result.stdout)
        expect(
            wf_fail_payload.get("status") == "failed",
            "workflow resume setup run should fail first",
        )
        expect(
            str(wf_fail_payload.get("run_id") or "").startswith("wf-run-"),
            "workflow runs should use deterministic state-derived run ids",
        )
        fail_task_graph_path = Path(str(wf_fail_payload.get("task_graph_path") or ""))
        expect(
            fail_task_graph_path.exists(),
            "failed workflow run should still persist shared task graph path",
        )
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(fail_task_graph_path)
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph ready failed after workflow fail: {result.stderr}",
        )
        wf_fail_ready_payload = parse_json_output(result.stdout)
        wf_fail_ready_tasks = [
            item
            for item in wf_fail_ready_payload.get("tasks", [])
            if isinstance(item, dict)
        ]
        expect(
            any(
                item.get("metadata", {}).get("step_id") == "blocking"
                for item in wf_fail_ready_tasks
            )
            and not any(
                item.get("metadata", {}).get("step_id") == "after"
                for item in wf_fail_ready_tasks
            ),
            "failed workflow run should keep the failed step ready and downstream conditional steps blocked",
        )
        expect(
            wf_fail_ready_payload.get("summary", {}).get("lane_count") == 1,
            "failed workflow run should expose one runnable lane",
        )
        wf_resume_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-resume",
                    "steps": [
                        {"id": "blocking", "action": "run-fixed"},
                        {"id": "after", "action": "run-after", "when": "on_success"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "resume",
                "--run-id",
                str(wf_fail_payload.get("run_id") or ""),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow resume failed: {result.stderr}")
        wf_resume_payload = parse_json_output(result.stdout)
        expect(
            wf_resume_payload.get("status") == "completed"
            and wf_resume_payload.get("resumed_from") == wf_fail_payload.get("run_id"),
            "workflow resume should continue from failed run context",
        )
        expect(
            str(wf_resume_payload.get("run_id") or "").startswith("wf-run-")
            and wf_resume_payload.get("run_id") != wf_fail_payload.get("run_id"),
            "workflow resume should allocate a new deterministic run id",
        )
        expect(
            str(wf_resume_payload.get("task_graph_path") or "")
            == str(fail_task_graph_path),
            "workflow resume should keep updating the shared task graph path",
        )
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph ready failed after workflow resume: {result.stderr}",
        )
        wf_resume_ready_payload = parse_json_output(result.stdout)
        wf_resume_ready_tasks = [
            item
            for item in wf_resume_ready_payload.get("tasks", [])
            if isinstance(item, dict)
            and item.get("metadata", {}).get("workflow_name")
            == "selftest-workflow-resume"
        ]
        expect(
            not wf_resume_ready_tasks,
            "resumed workflow completion should clear ready tasks for that workflow from the shared graph",
        )
        expect(
            wf_resume_ready_payload.get("summary", {}).get("lane_count") == 0,
            "workflow resume completion should clear runnable lanes",
        )

        wf_interrupt_path = tmp / "wf-selftest-interrupt.json"
        wf_interrupt_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-interrupt",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {"id": "verify", "action": "run-fixed"},
                        {"id": "after", "action": "run-after", "when": "on_success"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        interrupt_env = dict(productivity_env)
        interrupt_env["MY_OPENCODE_WORKFLOW_INTERRUPT_AFTER_STEP"] = "1"
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_interrupt_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=interrupt_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 1, "workflow interrupt fixture should stop mid-run")
        wf_interrupt_payload = parse_json_output(result.stdout)
        expect(
            wf_interrupt_payload.get("status") == "interrupted"
            and wf_interrupt_payload.get("failed_step_id") == "verify",
            "interrupted workflow run should preserve the next step id for resume",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow status failed after interruption: {result.stderr}",
        )
        wf_interrupt_status = parse_json_output(result.stdout)
        expect(
            wf_interrupt_status.get("status") == "interrupted"
            and wf_interrupt_status.get("run_id") == wf_interrupt_payload.get("run_id"),
            "workflow status should expose active interrupted run state",
        )
        interrupt_task_graph_path = Path(
            str(wf_interrupt_status.get("task_graph_path") or "")
        )
        task_graph_env = dict(productivity_env)
        task_graph_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(interrupt_task_graph_path)
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=task_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph ready failed after interruption: {result.stderr}",
        )
        wf_interrupt_ready = parse_json_output(result.stdout)
        expect(
            any(
                item.get("metadata", {}).get("step_id") == "verify"
                for item in wf_interrupt_ready.get("tasks", [])
            ),
            "interrupted workflow graph should keep the next resumable step ready",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "resume",
                "--run-id",
                str(wf_interrupt_payload.get("run_id") or ""),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow resume failed after interruption: {result.stderr}",
        )
        wf_interrupt_resume = parse_json_output(result.stdout)
        expect(
            wf_interrupt_resume.get("status") == "completed"
            and wf_interrupt_resume.get("resumed_from")
            == wf_interrupt_payload.get("run_id"),
            "workflow resume should complete interrupted runs",
        )

        direct_task_graph_path = tmp / "task-graph-direct.json"
        direct_task_env = dict(productivity_env)
        direct_task_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(direct_task_graph_path)
        for command in [
            ["create", "--id", "A", "--subject", "alpha"],
            ["create", "--id", "B", "--subject", "beta", "--blocked-by", "A"],
            ["create", "--id", "C", "--subject", "gamma"],
        ]:
            result = subprocess.run(
                [sys.executable, str(TASK_GRAPH_SCRIPT), *command, "--json"],
                capture_output=True,
                text=True,
                env=direct_task_env,
                check=False,
                cwd=REPO_ROOT,
            )
        expect(result.returncode == 0, f"task graph create failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(TASK_GRAPH_SCRIPT),
                "update",
                "A",
                "--reservation-paths",
                "src/owned.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=direct_task_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph update should allow reservation-path-only updates: {result.stderr}",
        )
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=direct_task_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"task graph ready direct failed: {result.stderr}"
        )
        direct_ready_payload = parse_json_output(result.stdout)
        expect(
            direct_ready_payload.get("summary", {}).get("lane_count") == 2,
            "independent ready tasks should surface as separate runnable lanes",
        )
        expect(
            any(
                item.get("id") == "B"
                for item in direct_ready_payload.get("blocked", [])
            ),
            "task graph ready should report blocked tasks with dependency reasons",
        )
        direct_failed_graph_path = tmp / "task-graph-failed-parent.json"
        direct_failed_graph_path.write_text(
            json.dumps(
                {
                    "format_version": 1,
                    "updated_at": "2026-03-09T00:00:00Z",
                    "tasks": [
                        {
                            "id": "A",
                            "subject": "alpha",
                            "description": "",
                            "status": "pending",
                            "activeForm": "",
                            "blockedBy": [],
                            "blocks": ["B"],
                            "owner": "workflow",
                            "metadata": {"step_status": "failed"},
                            "threadID": "wf-run-failed",
                            "created_at": "2026-03-09T00:00:00Z",
                            "updated_at": "2026-03-09T00:00:00Z",
                        },
                        {
                            "id": "B",
                            "subject": "beta",
                            "description": "",
                            "status": "pending",
                            "activeForm": "",
                            "blockedBy": ["A"],
                            "blocks": [],
                            "owner": "workflow",
                            "metadata": {},
                            "threadID": "wf-run-failed",
                            "created_at": "2026-03-09T00:00:00Z",
                            "updated_at": "2026-03-09T00:00:00Z",
                        },
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        failed_reason_env = dict(productivity_env)
        failed_reason_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(direct_failed_graph_path)
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=failed_reason_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph ready failed for failed-parent fixture: {result.stderr}",
        )
        direct_failed_payload = parse_json_output(result.stdout)
        expect(
            any(
                blocker.get("reason_code") == "dependency_failed"
                for item in direct_failed_payload.get("blocked", [])
                if item.get("id") == "B"
                for blocker in item.get("blocked_by", [])
            ),
            "task graph ready should preserve failure-specific blocked reasons",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(TASK_GRAPH_SCRIPT),
                "create",
                "--id",
                "D",
                "--subject",
                "delta",
                "--blocked-by",
                "A,C",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=direct_task_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"task graph fan-in create failed: {result.stderr}"
        )
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=direct_task_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"task graph ready fan-in failed: {result.stderr}"
        )
        direct_fanin_payload = parse_json_output(result.stdout)
        expect(
            not any(
                "D" in lane.get("task_ids", [])
                for lane in direct_fanin_payload.get("runnable_lanes", [])
                if isinstance(lane, dict)
            ),
            "fan-in dependent tasks should stay out of runnable lanes until all parents are satisfied",
        )

        reservation_graph_path = tmp / "task-graph-reservation.json"
        reservation_graph_path.write_text(
            json.dumps(
                {
                    "format_version": 1,
                    "updated_at": "2026-03-09T00:00:00Z",
                    "tasks": [
                        {
                            "id": "writer-owned",
                            "subject": "owned writer lane",
                            "status": "pending",
                            "blockedBy": [],
                            "blocks": [],
                            "metadata": {"reservation_paths": ["src/owned.py"]},
                            "created_at": "2026-03-09T00:00:00Z",
                            "updated_at": "2026-03-09T00:00:00Z",
                        },
                        {
                            "id": "writer-conflict",
                            "subject": "conflicting writer lane",
                            "status": "pending",
                            "blockedBy": [],
                            "blocks": [],
                            "metadata": {"reservation_paths": ["src/conflict.py"]},
                            "created_at": "2026-03-09T00:00:00Z",
                            "updated_at": "2026-03-09T00:00:00Z",
                        },
                        {
                            "id": "writer-uncovered",
                            "subject": "uncovered writer lane",
                            "status": "pending",
                            "blockedBy": [],
                            "blocks": [],
                            "metadata": {"reservation_paths": ["src/uncovered.py"]},
                            "created_at": "2026-03-09T00:00:00Z",
                            "updated_at": "2026-03-09T00:00:00Z",
                        },
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        reservation_state_path = tmp / "reservation-state.json"
        reservation_state_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/owned.py"],
                    "activePaths": ["src/owned.py", "src/conflict.py"],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        reservation_env = dict(productivity_env)
        reservation_env["MY_OPENCODE_TASK_GRAPH_PATH"] = str(reservation_graph_path)
        reservation_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            reservation_state_path
        )
        result = subprocess.run(
            [sys.executable, str(TASK_GRAPH_SCRIPT), "ready", "--json"],
            capture_output=True,
            text=True,
            env=reservation_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"task graph ready reservation failed: {result.stderr}",
        )
        reservation_payload = parse_json_output(result.stdout)
        expect(
            [item.get("id") for item in reservation_payload.get("tasks", [])]
            == ["writer-owned"],
            "reservation-aware ready view should keep only owned non-conflicting writer lanes runnable",
        )
        expect(
            any(
                item.get("id") == "writer-conflict"
                and item.get("reason_code") == "reservation_conflict"
                for item in reservation_payload.get("blocked", [])
            )
            and any(
                item.get("id") == "writer-uncovered"
                and item.get("reason_code") == "reservation_uncovered"
                for item in reservation_payload.get("blocked", [])
            ),
            "reservation-aware ready view should explain conflict and uncovered writer lanes",
        )

        workflow_state_path = Path(productivity_env["MY_OPENCODE_WORKFLOW_STATE_PATH"])
        workflow_state_path.parent.mkdir(parents=True, exist_ok=True)
        workflow_state_path.write_text(
            json.dumps(
                {
                    "active": {"run_id": "wf-run-000007", "status": "idle"},
                    "history": [
                        {"run_id": "wf-run-000006", "status": "completed"},
                        {"run_id": "wf-run-000005", "status": "failed"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        wf_seq_path = tmp / "wf-selftest-seq.json"
        wf_seq_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-seq",
                    "steps": [{"id": "only", "action": "run-fixed"}],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_seq_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow deterministic id run failed: {result.stderr}",
        )
        wf_seq_payload = parse_json_output(result.stdout)
        expect(
            wf_seq_payload.get("run_id") == "wf-run-000008",
            "workflow run ids should advance from persisted active/history state",
        )

        wf_resume_missing_path = tmp / "wf-selftest-resume-missing-step.json"
        wf_resume_missing_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-resume-missing",
                    "steps": [
                        {"id": "blocking", "action": "fail"},
                        {"id": "after", "action": "run-after", "when": "on_success"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(wf_resume_missing_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow missing-step setup run failed: {result.stderr}",
        )
        wf_resume_missing_payload = parse_json_output(result.stdout)
        expect(
            wf_resume_missing_payload.get("status") == "failed",
            "workflow missing-step resume setup should fail first",
        )
        dependency_fail_workflow_path = tmp / "workflow-dependency-fail.json"
        dependency_fail_workflow_path.write_text(
            json.dumps(
                {
                    "name": "Dependency fail workflow",
                    "steps": [
                        {"id": "prep", "action": "fail"},
                        {"id": "verify", "action": "check", "depends_on": ["prep"]},
                    ],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(dependency_fail_workflow_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow dependency-fail run failed unexpectedly: {result.stderr}",
        )
        dependency_fail_payload = parse_json_output(result.stdout)
        dependency_fail_steps = {
            step.get("id"): step for step in dependency_fail_payload.get("steps", [])
        }
        expect(
            dependency_fail_steps.get("prep", {}).get("status") == "failed"
            and dependency_fail_steps.get("verify", {}).get("status") == "skipped"
            and dependency_fail_steps.get("verify", {}).get("reason_code")
            == "dependency_not_passed",
            "workflow run should skip dependent steps when a dependency fails",
        )
        dependency_resume_path = tmp / "workflow-resume-dependency.json"
        dependency_resume_path.write_text(
            json.dumps(
                {
                    "name": "Resume dependency workflow",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {
                            "id": "verify",
                            "action": "check",
                            "simulate": "fail-once",
                            "depends_on": ["prep"],
                        },
                        {"id": "cleanup", "action": "cleanup", "when": "on_failure"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "run",
                "--file",
                str(dependency_resume_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow dependency resume setup failed: {result.stderr}",
        )
        dependency_resume_payload = parse_json_output(result.stdout)
        expect(
            dependency_resume_payload.get("status") == "failed"
            and dependency_resume_payload.get("failed_step_id") == "verify",
            "workflow dependency resume setup should fail on verify step",
        )
        dependency_resume_path.write_text(
            json.dumps(
                {
                    "name": "Resume dependency workflow",
                    "steps": [
                        {"id": "prep", "action": "gather-context"},
                        {"id": "verify", "action": "check", "depends_on": ["prep"]},
                        {"id": "cleanup", "action": "cleanup", "when": "on_failure"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "resume",
                "--run-id",
                str(dependency_resume_payload.get("run_id") or ""),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow dependency resume failed: {result.stderr}",
        )
        dependency_resume_retry_payload = parse_json_output(result.stdout)
        dependency_resume_steps = {
            step.get("id"): step
            for step in dependency_resume_retry_payload.get("steps", [])
        }
        expect(
            dependency_resume_retry_payload.get("status") == "completed"
            and dependency_resume_steps.get("verify", {}).get("status") == "passed",
            "workflow resume should allow dependent failed steps to retry when prerequisites previously passed",
        )
        wf_resume_missing_path.write_text(
            json.dumps(
                {
                    "name": "selftest-workflow-resume-missing",
                    "steps": [
                        {"id": "replacement", "action": "run-fixed"},
                        {"id": "after", "action": "run-after", "when": "on_success"},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "resume",
                "--run-id",
                str(wf_resume_missing_payload.get("run_id") or ""),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow resume should reject runs whose failed step no longer exists",
        )
        wf_resume_missing_error = parse_json_output(result.stdout)
        expect(
            wf_resume_missing_error.get("reason_code")
            == "workflow_resume_failed_step_missing",
            "workflow resume should report a deterministic missing-step reason code",
        )

        workflow_state_path = Path(productivity_env["MY_OPENCODE_WORKFLOW_STATE_PATH"])
        workflow_state_path.parent.mkdir(parents=True, exist_ok=True)
        workflow_state_path.write_text(
            json.dumps(
                {
                    "active": {
                        "run_id": "wf-active-selftest",
                        "name": "selftest-active-workflow",
                        "status": "running",
                        "path": str(wf_resume_path),
                        "started_at": "2026-03-08T09:00:00Z",
                        "step_count": 2,
                        "completed_steps": 1,
                    },
                    "history": [
                        {
                            "run_id": "wf-active-selftest",
                            "name": "selftest-active-workflow",
                            "status": "running",
                            "path": str(wf_resume_path),
                            "started_at": "2026-03-08T09:00:00Z",
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow status failed: {result.stderr}")
        workflow_status_payload = parse_json_output(result.stdout)
        expect(
            workflow_status_payload.get("status") == "running"
            and workflow_status_payload.get("run_id") == "wf-active-selftest",
            "workflow status should surface persisted active runs",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "stop",
                "--reason",
                "selftest stop",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow stop failed: {result.stderr}")
        workflow_stop_payload = parse_json_output(result.stdout)
        expect(
            workflow_stop_payload.get("status") == "stopped"
            and workflow_stop_payload.get("stop_reason") == "selftest stop",
            "workflow stop should finalize persisted active runs with a stop reason",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow idle status failed: {result.stderr}")
        workflow_idle_payload = parse_json_output(result.stdout)
        expect(
            workflow_idle_payload.get("status") == "idle"
            and isinstance(workflow_idle_payload.get("latest"), dict)
            and workflow_idle_payload.get("latest", {}).get("status") == "stopped",
            "workflow status should return idle with the stopped run as latest history",
        )

        swarm_bg_workspace = tmp / "swarm-bg-workspace"
        swarm_bg_scripts = swarm_bg_workspace / "scripts"
        swarm_bg_scripts.mkdir(parents=True)
        (swarm_bg_scripts / "doctor_command.py").write_text(
            "print('synthetic background fixture')\n", encoding="utf-8"
        )
        swarm_env = productivity_env.copy()
        # No notification work should outlive these immediately completing fixtures.
        swarm_env["MY_OPENCODE_BG_NOTIFICATIONS_ENABLED"] = "0"
        swarm_workflow_state_path = tmp / "swarm-workflow-state.json"
        swarm_claims_path = tmp / "swarm-claims.json"
        swarm_agent_pool_path = tmp / "swarm-agent-pool.json"
        swarm_reservation_path = tmp / "swarm-reservation-state.json"
        swarm_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(swarm_workflow_state_path)
        swarm_env["MY_OPENCODE_CLAIMS_PATH"] = str(swarm_claims_path)
        swarm_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(swarm_agent_pool_path)
        swarm_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(swarm_reservation_path)
        swarm_claims_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "claims": {
                        "issue-301": {
                            "issue_id": "issue-301",
                            "owner": "agent:discover-1",
                            "status": "active",
                            "updated_at": "2026-03-10T12:00:00Z",
                        }
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        swarm_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 1,
                        },
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        swarm_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 1,
                    "ownPaths": ["scripts/*.py"],
                    "activePaths": ["scripts/*.py"],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Ship shared memory",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=swarm_bg_workspace,
        )
        expect(result.returncode == 0, f"workflow swarm plan failed: {result.stderr}")
        swarm_plan_payload = parse_json_output(result.stdout)
        expect(
            swarm_plan_payload.get("status") == "planned"
            and swarm_plan_payload.get("lane_count") == 3,
            "workflow swarm plan should create a planned multi-lane swarm record",
        )
        expect(
            swarm_plan_payload.get("lanes", [{}])[1].get("depends_on") == ["lane-1"],
            "workflow swarm plan should emit explicit lane dependency metadata",
        )
        expect(
            swarm_plan_payload.get("lanes", [{}])[0].get("reservation_mode")
            == "reservation-safe-read",
            "workflow swarm plan should mark read-only lanes with reservation-safe-read metadata",
        )
        expect(
            swarm_plan_payload.get("lanes", [{}])[0].get("path_scopes") == ["**/*"],
            "workflow swarm plan should emit default read-only path scopes",
        )

        custom_graph_path = tmp / "swarm-custom-graph.json"
        custom_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "objective": "Custom discover lane",
                            "depends_on": [],
                        },
                        {
                            "lane_id": "lane-verify",
                            "lane_type": "verify",
                            "objective": "Custom verify lane",
                            "depends_on": ["lane-discover"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        custom_graph_env = productivity_env.copy()
        custom_graph_workflow_state_path = tmp / "custom-graph-workflow-state.json"
        custom_graph_claims_path = tmp / "custom-graph-claims.json"
        custom_graph_agent_pool_path = tmp / "custom-graph-agent-pool.json"
        custom_graph_reservation_path = tmp / "custom-graph-reservation-state.json"
        custom_graph_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            custom_graph_workflow_state_path
        )
        custom_graph_env["MY_OPENCODE_CLAIMS_PATH"] = str(custom_graph_claims_path)
        custom_graph_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            custom_graph_agent_pool_path
        )
        custom_graph_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            custom_graph_reservation_path
        )
        custom_graph_claims_path.write_text(
            swarm_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        custom_graph_agent_pool_path.write_text(
            swarm_agent_pool_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        custom_graph_reservation_path.write_text(
            swarm_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Custom graph swarm",
                "--graph-file",
                str(custom_graph_path),
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow custom swarm plan failed: {result.stderr}",
        )
        custom_graph_payload = parse_json_output(result.stdout)
        expect(
            custom_graph_payload.get("graph_mode") == "custom-v1"
            and custom_graph_payload.get("lanes", [{}])[1].get("depends_on")
            == ["lane-discover"],
            "workflow swarm plan should support authorable custom lane graphs with explicit dependencies",
        )
        expect(
            custom_graph_payload.get("lanes", [{}])[0].get("reservation_mode")
            == "reservation-safe-read",
            "workflow custom swarm plan should materialize reservation-safe read metadata",
        )
        expect(
            custom_graph_payload.get("lanes", [{}])[0].get("path_scopes") == ["**/*"],
            "workflow custom swarm plan should materialize default path scopes when omitted",
        )

        invalid_graph_path = tmp / "swarm-invalid-graph.json"
        invalid_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-a",
                            "lane_type": "discover",
                            "depends_on": ["lane-b"],
                        },
                        {
                            "lane_id": "lane-b",
                            "lane_type": "review",
                            "depends_on": ["lane-a"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Invalid graph swarm",
                "--graph-file",
                str(invalid_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_graph_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm plan should reject cyclic custom lane graphs",
        )
        expect(
            any(
                str(lane.get("owner") or "").startswith("agent:")
                for lane in swarm_plan_payload.get("lanes", [])
            ),
            "workflow swarm plan should assign active agents to lanes when available",
        )

        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow swarm status failed: {result.stderr}")
        swarm_status_payload = parse_json_output(result.stdout)
        expect(
            str(swarm_status_payload.get("swarm_id") or "").startswith("swarm-plan-")
            and swarm_status_payload.get("lane_count", 0) >= 2,
            "workflow swarm status should surface an active swarm plan",
        )

        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "doctor", "--json"],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow swarm doctor failed: {result.stderr}")
        swarm_doctor_payload = parse_json_output(result.stdout)
        expect(
            swarm_doctor_payload.get("warning_count") == 0,
            "workflow swarm doctor should pass cleanly for a seeded healthy swarm plan",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow swarm handoff failed: {result.stderr}"
        )
        swarm_handoff_payload = parse_json_output(result.stdout)
        expect(
            swarm_handoff_payload.get("lane", {}).get("owner") == "agent:discover-1"
            and swarm_handoff_payload.get("lane", {}).get("status")
            == "handoff-pending",
            "workflow swarm handoff should transfer lane ownership into handoff-pending state",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:missing",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm handoff should reject invalid inactive owners",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm accept-handoff should reject mismatched accepting owners",
        )

        result = subprocess.run(
            [sys.executable, str(GOVERNANCE_SCRIPT), "profile", "strict", "--json"],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"swarm governance strict profile failed: {result.stderr}",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "python3 scripts/doctor_command.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm accept-handoff should enforce governance for background execution",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(GOVERNANCE_SCRIPT),
                "authorize",
                "workflow.swarm_accept_handoff_bg",
                "--ttl-minutes",
                "30",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"swarm governance authorize failed: {result.stderr}",
        )

        result = subprocess.run(
            [sys.executable, str(GOVERNANCE_SCRIPT), "profile", "balanced", "--json"],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"swarm governance profile balanced failed: {result.stderr}",
        )

        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "doctor", "--json"],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm doctor after handoff failed: {result.stderr}",
        )
        swarm_handoff_doctor_payload = parse_json_output(result.stdout)
        expect(
            swarm_handoff_doctor_payload.get("warning_count", 0) >= 1,
            "workflow swarm doctor should warn when a lane is pending handoff",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "python3 scripts/doctor_command.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm accept-handoff failed: {result.stderr}",
        )
        swarm_accept_payload = parse_json_output(result.stdout)
        expect(
            swarm_accept_payload.get("lane", {}).get("status") == "active"
            and bool(swarm_accept_payload.get("lane", {}).get("bg_job_id")),
            "workflow swarm accept-handoff should activate the lane and enqueue background work when requested",
        )
        _wait_for_fixture_background_job(
            Path(swarm_env["MY_OPENCODE_BG_DIR"]),
            str(swarm_accept_payload.get("lane", {}).get("bg_job_id") or ""),
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Traversal rejection",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"traversal swarm plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"traversal swarm handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "python3 scripts/../../tmp/evil.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm accept-handoff should reject traversal bg commands",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Allowlist rejection",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"allowlist swarm plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"allowlist swarm handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "python3 scripts/hooks_command.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm accept-handoff should reject non-allowlisted background scripts",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Make exactness rejection",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"make exactness swarm plan failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"make exactness swarm handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "make validate EXTRA=1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm accept-handoff should reject make commands that do not exactly match the allowlist",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Bare python rejection",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"bare python swarm plan failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"bare python swarm handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "python3",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm accept-handoff should reject bare python commands",
        )

        offroot_dir = tmp / "swarm-offroot"
        offroot_dir.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Off-root acceptance",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=swarm_bg_workspace,
        )
        expect(result.returncode == 0, f"off-root swarm plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"off-root swarm handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--bg-command",
                "python3 scripts/doctor_command.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=offroot_dir,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm off-root accept-handoff failed: {result.stderr}",
        )
        offroot_accept_payload = parse_json_output(result.stdout)
        _wait_for_fixture_background_job(
            Path(swarm_env["MY_OPENCODE_BG_DIR"]),
            str(offroot_accept_payload.get("lane", {}).get("bg_job_id") or ""),
        )
        bg_read_result = subprocess.run(
            [
                sys.executable,
                str(BG_MANAGER_SCRIPT),
                "read",
                str(offroot_accept_payload.get("lane", {}).get("bg_job_id") or ""),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            bg_read_result.returncode == 0,
            f"background read for off-root swarm job failed: {bg_read_result.stderr}",
        )
        offroot_bg_payload = parse_json_output(bg_read_result.stdout)
        expect(
            Path(offroot_bg_payload.get("job", {}).get("cwd", "")).resolve()
            == swarm_bg_workspace.resolve(),
            "workflow swarm accept-handoff should enqueue background work against the swarm plan cwd",
        )

        lane_outcome_env = productivity_env.copy()
        lane_outcome_workflow_state_path = tmp / "lane-outcome-workflow-state.json"
        lane_outcome_claims_path = tmp / "lane-outcome-claims.json"
        lane_outcome_agent_pool_path = tmp / "lane-outcome-agent-pool.json"
        lane_outcome_reservation_path = tmp / "lane-outcome-reservation-state.json"
        lane_outcome_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            lane_outcome_workflow_state_path
        )
        lane_outcome_env["MY_OPENCODE_CLAIMS_PATH"] = str(lane_outcome_claims_path)
        lane_outcome_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            lane_outcome_agent_pool_path
        )
        lane_outcome_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            lane_outcome_reservation_path
        )
        lane_outcome_claims_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "claims": {
                        "issue-301": {
                            "issue_id": "issue-301",
                            "owner": "agent:discover-1",
                            "status": "active",
                            "updated_at": "2026-03-10T12:00:00Z",
                        }
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        lane_outcome_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        lane_outcome_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 1,
                    "ownPaths": ["scripts/*.py"],
                    "activePaths": ["scripts/*.py"],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Lane outcome swarm",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"lane outcome swarm plan failed: {result.stderr}"
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm lane-1 handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm lane-1 accept failed: {result.stderr}",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-1",
                "--summary",
                "Review completed",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm complete-lane failed: {result.stderr}",
        )
        swarm_complete_payload = parse_json_output(result.stdout)
        expect(
            swarm_complete_payload.get("lane", {}).get("status") == "completed"
            and swarm_complete_payload.get("progress", {}).get("completed_count", 0)
            >= 1,
            "workflow swarm complete-lane should mark lanes completed and update swarm progress",
        )
        expect(
            swarm_complete_payload.get("followups", [{}])[0].get("type")
            in {"monitor-active-lane", "accept-next-lane", "swarm-complete"},
            "workflow swarm complete-lane should emit follow-up orchestration guidance",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-1",
                "--summary",
                "Should fail",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm complete-lane should reject non-active lanes",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm handoff should reject terminal lanes",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-2",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm handoff should reject a second active lane path while another lane is active",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-2",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm lane-2 accept failed: {result.stderr}",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "fail-lane",
                "--lane-id",
                "lane-2",
                "--reason",
                "Verification failed",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm fail-lane failed: {result.stderr}",
        )
        swarm_fail_payload = parse_json_output(result.stdout)
        expect(
            swarm_fail_payload.get("lane", {}).get("status") == "failed"
            and swarm_fail_payload.get("status") == "failed",
            "workflow swarm fail-lane should mark a lane failed and escalate swarm status",
        )
        expect(
            swarm_fail_payload.get("followups", [{}])[0].get("type")
            == "resolve-failure",
            "workflow swarm fail-lane should emit failure follow-up guidance",
        )
        expect(
            swarm_fail_payload.get("failure_policy", {}).get("policy")
            == "halt_downstream_on_failure",
            "workflow swarm fail-lane should emit explicit failure recovery policy",
        )
        expect(
            "lane-3"
            in swarm_fail_payload.get("failure_policy", {}).get("blocked_lane_ids", []),
            "workflow swarm failure policy should block dependent downstream lanes via dependency metadata",
        )
        expect(
            swarm_fail_payload.get("failure_policy", {}).get("recommended_action")
            == "retry-lane",
            "workflow swarm fail-lane should recommend retry first for initial failures",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "reset-lane",
                "--lane-id",
                "lane-2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow swarm reset-lane failed: {result.stderr}"
        )
        swarm_reset_payload = parse_json_output(result.stdout)
        expect(
            swarm_reset_payload.get("lane", {}).get("status")
            in {"planned", "handoff-pending"},
            "workflow swarm reset-lane should return failed lanes to a recoverable state",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-2",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm lane-2 re-handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-2",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm lane-2 re-accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "fail-lane",
                "--lane-id",
                "lane-2",
                "--reason",
                "Retry me",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm second fail-lane failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "retry-lane",
                "--lane-id",
                "lane-2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow swarm retry-lane failed: {result.stderr}"
        )
        swarm_retry_payload = parse_json_output(result.stdout)
        expect(
            swarm_retry_payload.get("lane", {}).get("status") == "handoff-pending"
            and swarm_retry_payload.get("lane", {}).get("retry_count", 0) >= 1,
            "workflow swarm retry-lane should move failed lanes into retry handoff state",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-2",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm lane-2 retry accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "fail-lane",
                "--lane-id",
                "lane-2",
                "--reason",
                "Repeated failure",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm repeated fail-lane failed: {result.stderr}",
        )
        repeated_fail_payload = parse_json_output(result.stdout)
        expect(
            repeated_fail_payload.get("failure_policy", {}).get("recommended_action")
            == "reset-lane",
            "workflow swarm repeated failures should recommend reset after retry budget is consumed",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "resolve-failure",
                "--lane-id",
                "lane-2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=lane_outcome_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm resolve-failure failed: {result.stderr}",
        )
        resolve_failure_payload = parse_json_output(result.stdout)
        expect(
            resolve_failure_payload.get("action") == "reset-lane"
            and resolve_failure_payload.get("lane", {}).get("status")
            in {"planned", "handoff-pending"},
            "workflow swarm resolve-failure should execute the recommended recovery action",
        )

        reassign_env = productivity_env.copy()
        reassign_workflow_state_path = tmp / "reassign-workflow-state.json"
        reassign_claims_path = tmp / "reassign-claims.json"
        reassign_agent_pool_path = tmp / "reassign-agent-pool.json"
        reassign_reservation_path = tmp / "reassign-reservation-state.json"
        reassign_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            reassign_workflow_state_path
        )
        reassign_env["MY_OPENCODE_CLAIMS_PATH"] = str(reassign_claims_path)
        reassign_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(reassign_agent_pool_path)
        reassign_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            reassign_reservation_path
        )
        reassign_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        reassign_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        reassign_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "discover-2",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Reassign swarm",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=reassign_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"reassign swarm plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=reassign_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"reassign lane-1 handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=reassign_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"reassign lane-1 accept failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "fail-lane",
                "--lane-id",
                "lane-1",
                "--reason",
                "owner handoff issue",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=reassign_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"reassign fail-lane failed: {result.stderr}")
        reassign_fail_payload = parse_json_output(result.stdout)
        expect(
            reassign_fail_payload.get("failure_policy", {}).get("recommended_action")
            == "reassign-lane",
            "workflow swarm owner-related failures should recommend reassignment",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "reassign-lane",
                "--lane-id",
                "lane-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=reassign_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm reassign-lane failed: {result.stderr}",
        )
        reassign_payload = parse_json_output(result.stdout)
        expect(
            reassign_payload.get("lane", {}).get("owner") == "agent:discover-2",
            "workflow swarm reassign-lane should move recovery to an alternate active owner",
        )
        expect(
            reassign_payload.get("lane", {}).get("lease_identity") in {None, ""},
            "workflow swarm reassign-lane should leave read-only lanes without lease identity",
        )

        no_alt_env = productivity_env.copy()
        no_alt_workflow_state_path = tmp / "no-alt-workflow-state.json"
        no_alt_claims_path = tmp / "no-alt-claims.json"
        no_alt_agent_pool_path = tmp / "no-alt-agent-pool.json"
        no_alt_reservation_path = tmp / "no-alt-reservation-state.json"
        no_alt_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(no_alt_workflow_state_path)
        no_alt_env["MY_OPENCODE_CLAIMS_PATH"] = str(no_alt_claims_path)
        no_alt_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(no_alt_agent_pool_path)
        no_alt_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(no_alt_reservation_path)
        no_alt_claims_path.write_text(
            reassign_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        no_alt_reservation_path.write_text(
            reassign_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        no_alt_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "No alternate swarm",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=no_alt_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"no-alt swarm plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=no_alt_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"no-alt lane-1 handoff failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=no_alt_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"no-alt lane-1 accept failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "fail-lane",
                "--lane-id",
                "lane-1",
                "--reason",
                "owner handoff issue",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=no_alt_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"no-alt fail-lane failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "reassign-lane",
                "--lane-id",
                "lane-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=no_alt_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm reassign-lane should fail closed when no same-role alternate owner exists",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "fail-lane",
                "--lane-id",
                "lane-3",
                "--reason",
                "Second failure",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm fail-lane should reject already terminal lanes",
        )

        swarm_running_bg_path = tmp / "swarm-running-bg"
        swarm_running_bg_path.mkdir(parents=True, exist_ok=True)
        swarm_running_env = swarm_env.copy()
        swarm_running_env["MY_OPENCODE_BG_DIR"] = str(swarm_running_bg_path)
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Running bg guard",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_running_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"running-bg swarm plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_running_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"running-bg swarm handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_running_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"running-bg accept-handoff failed: {result.stderr}"
        )
        running_accept_payload = parse_json_output(result.stdout)
        expect(
            running_accept_payload.get("lane", {}).get("status") == "active",
            "running-bg fixture should activate its synthetic lane",
        )
        running_job_id = "bg-selftest-status-only"
        running_state = load_json_file(swarm_workflow_state_path)
        running_lanes = running_state.get("swarm", {}).get("active", {}).get("lanes", [])
        running_lane = next(
            (lane for lane in running_lanes if lane.get("lane_id") == "lane-1"), None
        )
        expect(isinstance(running_lane, dict), "running-bg fixture lane should exist")
        running_lane["bg_job_id"] = running_job_id
        running_lane["bg_job_status"] = "running"
        swarm_workflow_state_path.write_text(
            json.dumps(running_state, indent=2) + "\n", encoding="utf-8"
        )
        (swarm_running_bg_path / "jobs.json").write_text(
            json.dumps({"version": 1, "jobs": [{"id": running_job_id, "status": "running"}]}) + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-1",
                "--summary",
                "Should block",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_running_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0
            and parse_json_output(result.stdout).get("error")
            == "background job still in progress for lane: lane-1",
            "workflow swarm complete-lane should reject lanes with running background jobs",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_running_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0
            and parse_json_output(result.stdout).get("error")
            == "lane has active background work: lane-1",
            "workflow swarm handoff should reject lanes with running background jobs",
        )

        missing_bg_env = swarm_env.copy()
        missing_bg_env["MY_OPENCODE_BG_DIR"] = str(tmp / "missing-bg-dir")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=missing_bg_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0
            and parse_json_output(result.stdout).get("error")
            == "lane has active background work: lane-1",
            "workflow swarm handoff should reject lanes with unknown background job state",
        )

        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"workflow swarm status after lane outcomes failed: {result.stderr}",
        )
        swarm_outcome_status_payload = parse_json_output(result.stdout)
        expect(
            isinstance(swarm_outcome_status_payload.get("progress"), dict)
            or isinstance(swarm_outcome_status_payload.get("latest"), dict),
            "workflow swarm status should surface swarm-level progression summary from lane outcomes",
        )

        auto_progress_env = productivity_env.copy()
        auto_progress_workflow_state_path = tmp / "auto-progress-workflow-state.json"
        auto_progress_claims_path = tmp / "auto-progress-claims.json"
        auto_progress_agent_pool_path = tmp / "auto-progress-agent-pool.json"
        auto_progress_reservation_path = tmp / "auto-progress-reservation-state.json"
        auto_progress_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            auto_progress_workflow_state_path
        )
        auto_progress_env["MY_OPENCODE_CLAIMS_PATH"] = str(auto_progress_claims_path)
        auto_progress_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            auto_progress_agent_pool_path
        )
        auto_progress_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            auto_progress_reservation_path
        )
        auto_progress_claims_path.write_text(
            swarm_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        auto_progress_agent_pool_path.write_text(
            swarm_agent_pool_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        auto_progress_reservation_path.write_text(
            swarm_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Auto progress swarm",
                "--lanes",
                "3",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=auto_progress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"auto-progress swarm plan failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=auto_progress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"auto-progress lane-1 handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=auto_progress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"auto-progress lane-1 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-1",
                "--summary",
                "Auto progressed",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=auto_progress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"auto-progress complete-lane failed: {result.stderr}",
        )
        auto_progress_payload = parse_json_output(result.stdout)
        lane_two = next(
            (
                lane
                for lane in auto_progress_payload.get("lanes", [])
                if lane.get("lane_id") == "lane-2"
            ),
            {},
        )
        expect(
            lane_two.get("status") == "handoff-pending"
            and auto_progress_payload.get("followups", [{}])[0].get("lane_id")
            == "lane-2",
            "workflow swarm should auto-progress the next planned lane into handoff-pending with follow-up guidance",
        )
        expect(
            auto_progress_payload.get("coordination", {}).get("max_active_lanes") == 1,
            "workflow swarm should surface safe multi-lane coordination policy",
        )

        parallel_env = productivity_env.copy()
        parallel_workflow_state_path = tmp / "parallel-workflow-state.json"
        parallel_claims_path = tmp / "parallel-claims.json"
        parallel_agent_pool_path = tmp / "parallel-agent-pool.json"
        parallel_reservation_path = tmp / "parallel-reservation-state.json"
        parallel_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            parallel_workflow_state_path
        )
        parallel_env["MY_OPENCODE_CLAIMS_PATH"] = str(parallel_claims_path)
        parallel_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(parallel_agent_pool_path)
        parallel_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            parallel_reservation_path
        )
        parallel_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        parallel_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        parallel_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "verify-1",
                            "role": "verify",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Dependency parallel swarm",
                "--lanes",
                "4",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"parallel safe swarm plan failed: {result.stderr}"
        )
        dependency_plan_payload = parse_json_output(result.stdout)
        expect(
            dependency_plan_payload.get("lanes", [{}, {}, {}, {}])[3].get("depends_on")
            == ["lane-2"],
            "workflow swarm should allow verify lanes to depend on implement output directly",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"parallel lane-1 handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"parallel lane-1 accept failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-2",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject parallel activation for implement lanes",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-3",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should block downstream read-only lanes until dependency metadata is satisfied",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"parallel swarm status failed: {result.stderr}")
        parallel_payload = parse_json_output(result.stdout)
        expect(
            parallel_payload.get("coordination", {}).get("max_active_lanes") == 2
            and isinstance(
                parallel_payload.get("coordination", {}).get(
                    "parallel_candidate_lane_ids"
                ),
                list,
            ),
            "workflow swarm should surface reservation-safe parallel capacity without enabling parallel activation yet",
        )
        expect(
            parallel_payload.get("coordination", {}).get("parallel_candidate_lane_ids")
            == [],
            "workflow swarm should not surface dependency-qualified parallel candidates before dependencies complete",
        )
        expect(
            parallel_payload.get("coordination", {}).get("reservation_safe_read")
            is True,
            "workflow swarm coordination should report reservation-safe read availability when reservation state is present",
        )

        dependency_parallel_env = productivity_env.copy()
        dependency_parallel_workflow_state_path = (
            tmp / "dependency-parallel-workflow-state.json"
        )
        dependency_parallel_claims_path = tmp / "dependency-parallel-claims.json"
        dependency_parallel_agent_pool_path = (
            tmp / "dependency-parallel-agent-pool.json"
        )
        dependency_parallel_reservation_path = (
            tmp / "dependency-parallel-reservation-state.json"
        )
        dependency_parallel_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            dependency_parallel_workflow_state_path
        )
        dependency_parallel_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            dependency_parallel_claims_path
        )
        dependency_parallel_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            dependency_parallel_agent_pool_path
        )
        dependency_parallel_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            dependency_parallel_reservation_path
        )
        dependency_parallel_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        dependency_parallel_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        dependency_parallel_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "verify-1",
                            "role": "verify",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Dependency parallel swarm",
                "--lanes",
                "4",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel swarm plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel initial status failed: {result.stderr}",
        )
        dependency_initial_status_payload = parse_json_output(result.stdout)
        expect(
            dependency_initial_status_payload.get("coordination", {}).get(
                "reservation_safe_read"
            )
            is True,
            "workflow swarm status should report reservation-safe reads before parallel activation",
        )
        Path(dependency_parallel_env["MY_OPENCODE_RESERVATION_STATE_PATH"]).write_text(
            json.dumps(
                {
                    "reservationActive": False,
                    "writerCount": 0,
                    "ownPaths": [],
                    "activePaths": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel reservation drop status failed: {result.stderr}",
        )
        dependency_dropped_status_payload = parse_json_output(result.stdout)
        expect(
            dependency_dropped_status_payload.get("coordination", {}).get(
                "reservation_safe_read"
            )
            is False,
            "workflow swarm status should refresh reservation-safe read state from current reservation data",
        )
        Path(dependency_parallel_env["MY_OPENCODE_RESERVATION_STATE_PATH"]).write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-1 handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-1 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-1",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-1 complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-2",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-2 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-2",
                "--summary",
                "Implement done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-2 complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-3",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-3 handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-3",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel lane-3 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-4",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should keep generated broad path scopes serialized even when dependencies are satisfied",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel status failed: {result.stderr}",
        )
        dependency_parallel_payload = parse_json_output(result.stdout)
        expect(
            dependency_parallel_payload.get("coordination", {}).get("max_active_lanes")
            == 2
            and dependency_parallel_payload.get("coordination", {}).get("parallel_mode")
            == "read-only-safe"
            and dependency_parallel_payload.get("coordination", {}).get(
                "reservation_safe_read"
            )
            is True
            and dependency_parallel_payload.get("coordination", {}).get(
                "parallel_candidate_lane_ids"
            )
            == ["lane-4"]
            and set(
                dependency_parallel_payload.get("coordination", {}).get(
                    "active_lane_ids", []
                )
            )
            == {"lane-3"},
            "workflow swarm should surface dependency-satisfied candidates while broad generated scopes still serialize execution",
        )
        disjoint_graph_path = tmp / "swarm-disjoint-graph.json"
        disjoint_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "path_scopes": ["src/**/*.py"],
                        },
                        {
                            "lane_id": "lane-review",
                            "lane_type": "review",
                            "depends_on": ["lane-implement"],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-verify",
                            "lane_type": "verify",
                            "depends_on": ["lane-implement"],
                            "path_scopes": ["tests/**/*.py"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        disjoint_env = productivity_env.copy()
        disjoint_workflow_state_path = tmp / "disjoint-workflow-state.json"
        disjoint_claims_path = tmp / "disjoint-claims.json"
        disjoint_agent_pool_path = tmp / "disjoint-agent-pool.json"
        disjoint_reservation_path = tmp / "disjoint-reservation-state.json"
        disjoint_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            disjoint_workflow_state_path
        )
        disjoint_env["MY_OPENCODE_CLAIMS_PATH"] = str(disjoint_claims_path)
        disjoint_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(disjoint_agent_pool_path)
        disjoint_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            disjoint_reservation_path
        )
        disjoint_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        disjoint_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        disjoint_agent_pool_path.write_text(
            dependency_parallel_agent_pool_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Disjoint graph",
                "--graph-file",
                str(disjoint_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"disjoint graph plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint discover handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint discover accept failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"disjoint discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint implement accept failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-implement",
                "--summary",
                "Implement done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"disjoint implement complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-review",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint review handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-review",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint review accept failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-verify",
                "--to",
                "agent:verify-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint verify handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-verify",
                "--by",
                "agent:verify-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"disjoint verify accept failed: {result.stderr}"
        )
        disjoint_payload = parse_json_output(result.stdout)
        expect(
            disjoint_payload.get("coordination", {}).get("parallel_mode")
            == "read-only-safe"
            and set(disjoint_payload.get("coordination", {}).get("active_lane_ids", []))
            == {"lane-review", "lane-verify"},
            "workflow swarm should allow dependency-satisfied parallel activation when read-only lane path scopes are disjoint",
        )
        overlap_graph_path = tmp / "swarm-overlap-graph.json"
        overlap_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-a",
                            "lane_type": "review",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-b",
                            "lane_type": "verify",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        overlap_env = productivity_env.copy()
        overlap_workflow_state_path = tmp / "overlap-workflow-state.json"
        overlap_claims_path = tmp / "overlap-claims.json"
        overlap_agent_pool_path = tmp / "overlap-agent-pool.json"
        overlap_reservation_path = tmp / "overlap-reservation-state.json"
        overlap_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            overlap_workflow_state_path
        )
        overlap_env["MY_OPENCODE_CLAIMS_PATH"] = str(overlap_claims_path)
        overlap_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(overlap_agent_pool_path)
        overlap_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            overlap_reservation_path
        )
        overlap_fresh_lease_timestamp = (
            datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        )
        overlap_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        overlap_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/shared/**/*.py"],
                    "activePaths": ["src/shared/**/*.py"],
                    "leaseId": "lease-writer-overlap",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": overlap_fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        overlap_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "verify-1",
                            "role": "verify",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Overlap graph",
                "--graph-file",
                str(overlap_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"overlap graph plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-a",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"overlap lane-a handoff failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-a",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"overlap lane-a accept failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-b",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject dependency-satisfied parallel read-only activation when path scopes overlap",
        )

        semantic_overlap_graph_path = tmp / "swarm-semantic-overlap-graph.json"
        semantic_overlap_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-a",
                            "lane_type": "review",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-b",
                            "lane_type": "verify",
                            "depends_on": [],
                            "path_scopes": ["docs/README.md"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        semantic_overlap_env = productivity_env.copy()
        semantic_overlap_workflow_state_path = (
            tmp / "semantic-overlap-workflow-state.json"
        )
        semantic_overlap_claims_path = tmp / "semantic-overlap-claims.json"
        semantic_overlap_agent_pool_path = tmp / "semantic-overlap-agent-pool.json"
        semantic_overlap_reservation_path = (
            tmp / "semantic-overlap-reservation-state.json"
        )
        semantic_overlap_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            semantic_overlap_workflow_state_path
        )
        semantic_overlap_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            semantic_overlap_claims_path
        )
        semantic_overlap_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            semantic_overlap_agent_pool_path
        )
        semantic_overlap_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            semantic_overlap_reservation_path
        )
        semantic_overlap_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        semantic_overlap_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        semantic_overlap_agent_pool_path.write_text(
            overlap_agent_pool_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Semantic overlap graph",
                "--graph-file",
                str(semantic_overlap_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=semantic_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"semantic overlap plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-a",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=semantic_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"semantic overlap lane-a handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-a",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=semantic_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"semantic overlap lane-a accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-b",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=semantic_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject semantically overlapping path scopes even when glob strings differ",
        )

        wildcard_noncoverage_graph_path = tmp / "swarm-wildcard-noncoverage-graph.json"
        wildcard_noncoverage_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-a",
                            "lane_type": "implement",
                            "depends_on": [],
                            "writer_paths": ["src/app/**/*.py"],
                            "path_scopes": ["src/app/**/*.py"],
                        }
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        wildcard_noncoverage_env = productivity_env.copy()
        wildcard_noncoverage_workflow_state_path = (
            tmp / "wildcard-noncoverage-workflow-state.json"
        )
        wildcard_noncoverage_claims_path = tmp / "wildcard-noncoverage-claims.json"
        wildcard_noncoverage_agent_pool_path = (
            tmp / "wildcard-noncoverage-agent-pool.json"
        )
        wildcard_noncoverage_reservation_path = (
            tmp / "wildcard-noncoverage-reservation-state.json"
        )
        wildcard_noncoverage_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            wildcard_noncoverage_workflow_state_path
        )
        wildcard_noncoverage_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            wildcard_noncoverage_claims_path
        )
        wildcard_noncoverage_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            wildcard_noncoverage_agent_pool_path
        )
        wildcard_noncoverage_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            wildcard_noncoverage_reservation_path
        )
        wildcard_fresh_lease_timestamp = (
            datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        )
        wildcard_noncoverage_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        wildcard_noncoverage_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        wildcard_noncoverage_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/*/tests/*.py"],
                    "activePaths": ["src/*/tests/*.py"],
                    "leaseId": "lease-wildcard-noncoverage",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": wildcard_fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Wildcard noncoverage",
                "--graph-file",
                str(wildcard_noncoverage_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=wildcard_noncoverage_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"wildcard noncoverage plan failed: {result.stderr}"
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=wildcard_noncoverage_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"wildcard noncoverage status failed: {result.stderr}",
        )
        wildcard_noncoverage_payload = parse_json_output(result.stdout)
        expect(
            wildcard_noncoverage_payload.get("coordination", {}).get(
                "write_parallel_candidate_lane_ids"
            )
            == [],
            "workflow swarm should not claim wildcard-vs-wildcard reservation coverage unless it can be proven",
        )

        suffix_disjoint_graph_path = tmp / "swarm-suffix-disjoint-graph.json"
        suffix_disjoint_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-md",
                            "lane_type": "review",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-txt",
                            "lane_type": "verify",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.txt"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        suffix_disjoint_env = productivity_env.copy()
        suffix_disjoint_workflow_state_path = (
            tmp / "suffix-disjoint-workflow-state.json"
        )
        suffix_disjoint_claims_path = tmp / "suffix-disjoint-claims.json"
        suffix_disjoint_agent_pool_path = tmp / "suffix-disjoint-agent-pool.json"
        suffix_disjoint_reservation_path = (
            tmp / "suffix-disjoint-reservation-state.json"
        )
        suffix_disjoint_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            suffix_disjoint_workflow_state_path
        )
        suffix_disjoint_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            suffix_disjoint_claims_path
        )
        suffix_disjoint_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            suffix_disjoint_agent_pool_path
        )
        suffix_disjoint_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            suffix_disjoint_reservation_path
        )
        suffix_disjoint_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        suffix_disjoint_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        suffix_disjoint_agent_pool_path.write_text(
            overlap_agent_pool_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Suffix disjoint graph",
                "--graph-file",
                str(suffix_disjoint_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=suffix_disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"suffix disjoint plan failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-md",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=suffix_disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"suffix disjoint lane-md handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-md",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=suffix_disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"suffix disjoint lane-md accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-txt",
                "--to",
                "agent:verify-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=suffix_disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"suffix disjoint lane-txt handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-txt",
                "--by",
                "agent:verify-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=suffix_disjoint_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"suffix disjoint lane-txt accept failed: {result.stderr}",
        )
        suffix_disjoint_payload = parse_json_output(result.stdout)
        expect(
            set(
                suffix_disjoint_payload.get("coordination", {}).get(
                    "active_lane_ids", []
                )
            )
            == {"lane-md", "lane-txt"},
            "workflow swarm should allow same-prefix but suffix-disjoint path scopes to run in parallel",
        )

        writer_candidate_graph_path = tmp / "swarm-writer-candidate-graph.json"
        writer_candidate_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement-a",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/a/**/*.py"],
                            "path_scopes": ["src/a/**/*.py"],
                        },
                        {
                            "lane_id": "lane-implement-b",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/b/**/*.py"],
                            "path_scopes": ["src/b/**/*.py"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        writer_candidate_env = productivity_env.copy()
        writer_candidate_workflow_state_path = (
            tmp / "writer-candidate-workflow-state.json"
        )
        writer_candidate_claims_path = tmp / "writer-candidate-claims.json"
        writer_candidate_agent_pool_path = tmp / "writer-candidate-agent-pool.json"
        writer_candidate_reservation_path = (
            tmp / "writer-candidate-reservation-state.json"
        )
        writer_candidate_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            writer_candidate_workflow_state_path
        )
        writer_candidate_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            writer_candidate_claims_path
        )
        writer_candidate_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            writer_candidate_agent_pool_path
        )
        writer_candidate_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            writer_candidate_reservation_path
        )
        writer_candidate_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        writer_candidate_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-2",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        writer_candidate_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 1,
                    "ownPaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Writer candidate graph",
                "--graph-file",
                str(writer_candidate_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate graph plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "human:operator",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "human:operator",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"writer candidate status failed: {result.stderr}"
        )
        writer_candidate_payload = parse_json_output(result.stdout)
        expect(
            set(
                writer_candidate_payload.get("coordination", {}).get(
                    "write_parallel_candidate_lane_ids", []
                )
            )
            == set(),
            "workflow swarm should not surface writer candidates without explicit reservation lease guarantees",
        )
        expect(
            writer_candidate_payload.get("coordination", {}).get(
                "reservation_writer_guarantees"
            )
            is False,
            "workflow swarm should report missing writer lease guarantees when lease metadata is absent",
        )
        fresh_lease_timestamp = (
            datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
        )
        future_lease_timestamp = (
            (datetime.now(UTC) + timedelta(minutes=120))
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        reservation_cli_state_path = tmp / "reservation-cli-state.json"
        result = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "reservation_command.py"),
                "--state-file",
                str(reservation_cli_state_path),
                "set",
                "--own-paths",
                "src/a/**/*.py",
                "--active-paths",
                "src/a/**/*.py,src/b/**/*.py",
                "--writer-count",
                "2",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"reservation command set without lease failed: {result.stderr}",
        )
        reservation_cli_payload = json.loads(
            reservation_cli_state_path.read_text(encoding="utf-8")
        )
        expect(
            not reservation_cli_payload.get("leaseId")
            and not reservation_cli_payload.get("leaseOwner")
            and not reservation_cli_payload.get("leaseUpdatedAt"),
            "reservation set should not auto-mint lease metadata for multi-writer state",
        )

        Path(writer_candidate_env["MY_OPENCODE_RESERVATION_STATE_PATH"]).write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "leaseId": "lease-writer-1",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate leased status failed: {result.stderr}",
        )
        writer_candidate_leased_payload = parse_json_output(result.stdout)
        expect(
            set(
                writer_candidate_leased_payload.get("coordination", {}).get(
                    "write_parallel_candidate_lane_ids", []
                )
            )
            == {"lane-implement-a", "lane-implement-b"},
            "workflow swarm should surface lease-backed disjoint writer candidates when overlap checks pass",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-a",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate lane-a accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-implement-b",
                "--to",
                "agent:implement-2",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject write-parallel handoff when the handoff owner does not match the lease owner",
        )
        writer_lease_identity_graph_path = (
            tmp / "swarm-writer-lease-identity-graph.json"
        )
        writer_lease_identity_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement-a",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/a/**/*.py"],
                            "path_scopes": ["src/a/**/*.py"],
                            "lease_identity": "agent:implement-2",
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        writer_lease_identity_env = productivity_env.copy()
        writer_lease_identity_workflow_state_path = (
            tmp / "writer-lease-identity-workflow-state.json"
        )
        writer_lease_identity_claims_path = tmp / "writer-lease-identity-claims.json"
        writer_lease_identity_agent_pool_path = (
            tmp / "writer-lease-identity-agent-pool.json"
        )
        writer_lease_identity_reservation_path = (
            tmp / "writer-lease-identity-reservation-state.json"
        )
        writer_lease_identity_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            writer_lease_identity_workflow_state_path
        )
        writer_lease_identity_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            writer_lease_identity_claims_path
        )
        writer_lease_identity_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            writer_lease_identity_agent_pool_path
        )
        writer_lease_identity_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            writer_lease_identity_reservation_path
        )
        writer_lease_identity_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        writer_lease_identity_agent_pool_path.write_text(
            writer_candidate_agent_pool_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        writer_lease_identity_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "leaseId": "lease-writer-identity",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Writer lease identity graph",
                "--graph-file",
                str(writer_lease_identity_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-a",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject writer activation when lane lease identity does not match the accepting owner",
        )
        custom_write_lease_identity_graph_path = (
            tmp / "swarm-custom-write-lease-identity-graph.json"
        )
        custom_write_lease_identity_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-review-write",
                            "lane_type": "review",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["docs/review/**/*.md"],
                            "path_scopes": ["docs/review/**/*.md"],
                            "lease_identity": "agent:review-2",
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        custom_write_lease_identity_env = productivity_env.copy()
        custom_write_lease_identity_workflow_state_path = (
            tmp / "custom-write-lease-identity-workflow-state.json"
        )
        custom_write_lease_identity_claims_path = (
            tmp / "custom-write-lease-identity-claims.json"
        )
        custom_write_lease_identity_agent_pool_path = (
            tmp / "custom-write-lease-identity-agent-pool.json"
        )
        custom_write_lease_identity_reservation_path = (
            tmp / "custom-write-lease-identity-reservation-state.json"
        )
        custom_write_lease_identity_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            custom_write_lease_identity_workflow_state_path
        )
        custom_write_lease_identity_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            custom_write_lease_identity_claims_path
        )
        custom_write_lease_identity_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            custom_write_lease_identity_agent_pool_path
        )
        custom_write_lease_identity_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            custom_write_lease_identity_reservation_path
        )
        custom_write_lease_identity_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        custom_write_lease_identity_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "review-2",
                            "role": "review",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        custom_write_lease_identity_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["docs/review/**/*.md"],
                    "activePaths": ["docs/review/**/*.md"],
                    "leaseId": "lease-custom-write-identity",
                    "leaseOwner": "agent:review-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Custom write lease identity graph",
                "--graph-file",
                str(custom_write_lease_identity_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_write_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"custom write lease identity plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_write_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"custom write lease identity discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_write_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"custom write lease identity discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_write_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"custom write lease identity discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-review-write",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=custom_write_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should enforce lane lease identity for custom write-capable non-implement lanes too",
        )
        writer_lease_identity_graph_path = (
            tmp / "swarm-writer-lease-identity-graph.json"
        )
        writer_lease_identity_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement-a",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/a/**/*.py"],
                            "path_scopes": ["src/a/**/*.py"],
                            "lease_identity": "agent:implement-2",
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        writer_lease_identity_env = productivity_env.copy()
        writer_lease_identity_workflow_state_path = (
            tmp / "writer-lease-identity-workflow-state.json"
        )
        writer_lease_identity_claims_path = tmp / "writer-lease-identity-claims.json"
        writer_lease_identity_agent_pool_path = (
            tmp / "writer-lease-identity-agent-pool.json"
        )
        writer_lease_identity_reservation_path = (
            tmp / "writer-lease-identity-reservation-state.json"
        )
        writer_lease_identity_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            writer_lease_identity_workflow_state_path
        )
        writer_lease_identity_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            writer_lease_identity_claims_path
        )
        writer_lease_identity_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            writer_lease_identity_agent_pool_path
        )
        writer_lease_identity_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            writer_lease_identity_reservation_path
        )
        writer_lease_identity_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        writer_lease_identity_agent_pool_path.write_text(
            writer_candidate_agent_pool_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        writer_lease_identity_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "leaseId": "lease-writer-identity",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Writer lease identity graph",
                "--graph-file",
                str(writer_lease_identity_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-a",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject writer activation when lane lease identity does not match the accepting owner",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=writer_lease_identity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer lease identity status failed: {result.stderr}",
        )
        writer_lease_identity_status = parse_json_output(result.stdout)
        expect(
            writer_lease_identity_status.get("coordination", {}).get(
                "write_parallel_candidate_lane_ids"
            )
            == [],
            "workflow swarm should not surface custom non-implement or lease-identity-mismatched write lanes as parallel candidates",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-implement-b",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate lane-b handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-b",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer candidate lane-b accept failed: {result.stderr}",
        )
        writer_parallel_payload = parse_json_output(result.stdout)
        expect(
            writer_parallel_payload.get("coordination", {}).get("parallel_mode")
            == "writer-safe"
            and set(
                writer_parallel_payload.get("coordination", {}).get(
                    "active_lane_ids", []
                )
            )
            == {"lane-implement-a", "lane-implement-b"},
            "workflow swarm should allow a tiny write-capable parallel allowlist for disjoint implement lanes under lease-backed guarantees",
        )
        Path(writer_candidate_env["MY_OPENCODE_RESERVATION_STATE_PATH"]).write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "leaseId": "lease-writer-future",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": future_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=writer_candidate_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer future lease status failed: {result.stderr}",
        )
        writer_future_payload = parse_json_output(result.stdout)
        expect(
            writer_future_payload.get("coordination", {}).get(
                "reservation_writer_guarantees"
            )
            is False,
            "workflow swarm should reject future-dated writer leases as stale/invalid guarantees",
        )
        reservation_cli_invalid_state_path = tmp / "reservation-cli-invalid-state.json"
        result = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "reservation_command.py"),
                "--state-file",
                str(reservation_cli_invalid_state_path),
                "set",
                "--own-paths",
                "src/a/**/*.py",
                "--active-paths",
                "src/a/**/*.py,src/b/**/*.py",
                "--writer-count",
                "2",
                "--lease-owner",
                "writer:test",
                "--lease-id",
                "lease-invalid",
                "--lease-updated-at",
                "2030-01-01T00:00:00",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "reservation set should reject timezone-naive lease timestamps",
        )

        writer_overlap_graph_path = tmp / "swarm-writer-overlap-graph.json"
        writer_overlap_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement-a",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/shared/**/*.py"],
                            "path_scopes": ["src/shared/**/*.py"],
                        },
                        {
                            "lane_id": "lane-implement-b",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/shared/module.py"],
                            "path_scopes": ["src/shared/module.py"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        writer_overlap_env = productivity_env.copy()
        writer_overlap_workflow_state_path = tmp / "writer-overlap-workflow-state.json"
        writer_overlap_claims_path = tmp / "writer-overlap-claims.json"
        writer_overlap_agent_pool_path = tmp / "writer-overlap-agent-pool.json"
        writer_overlap_reservation_path = tmp / "writer-overlap-reservation-state.json"
        writer_overlap_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            writer_overlap_workflow_state_path
        )
        writer_overlap_env["MY_OPENCODE_CLAIMS_PATH"] = str(writer_overlap_claims_path)
        writer_overlap_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            writer_overlap_agent_pool_path
        )
        writer_overlap_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            writer_overlap_reservation_path
        )
        writer_overlap_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        writer_overlap_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-2",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        writer_overlap_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/shared/**/*.py"],
                    "activePaths": ["src/shared/**/*.py"],
                    "leaseId": "lease-writer-overlap",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": overlap_fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Writer overlap graph",
                "--graph-file",
                str(writer_overlap_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"writer overlap graph plan failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "human:operator",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer overlap discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "human:operator",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer overlap discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer overlap discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=writer_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"writer overlap status failed: {result.stderr}")
        writer_overlap_payload = parse_json_output(result.stdout)
        expect(
            set(
                writer_overlap_payload.get("coordination", {}).get(
                    "write_parallel_candidate_lane_ids", []
                )
            )
            == {"lane-implement-a"},
            "workflow swarm should surface only disjoint writer candidates and exclude overlapping writer scopes",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-a",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=writer_overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"writer overlap lane-a accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-implement-b",
                "--to",
                "agent:verify-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=overlap_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should keep overlapping implement lanes serialized even under valid writer leases",
        )

        active_writer_uncovered_graph_path = tmp / "swarm-active-writer-uncovered.json"
        active_writer_uncovered_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement-a",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/a/**/*.py"],
                            "path_scopes": ["src/a/**/*.py"],
                        },
                        {
                            "lane_id": "lane-implement-b",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/b/**/*.py"],
                            "path_scopes": ["src/b/**/*.py"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        active_writer_uncovered_env = productivity_env.copy()
        active_writer_uncovered_workflow_state_path = (
            tmp / "active-writer-uncovered-workflow-state.json"
        )
        active_writer_uncovered_claims_path = (
            tmp / "active-writer-uncovered-claims.json"
        )
        active_writer_uncovered_agent_pool_path = (
            tmp / "active-writer-uncovered-agent-pool.json"
        )
        active_writer_uncovered_reservation_path = (
            tmp / "active-writer-uncovered-reservation-state.json"
        )
        active_writer_uncovered_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            active_writer_uncovered_workflow_state_path
        )
        active_writer_uncovered_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            active_writer_uncovered_claims_path
        )
        active_writer_uncovered_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            active_writer_uncovered_agent_pool_path
        )
        active_writer_uncovered_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            active_writer_uncovered_reservation_path
        )
        active_writer_uncovered_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        active_writer_uncovered_agent_pool_path.write_text(
            writer_candidate_agent_pool_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        active_writer_uncovered_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "leaseId": "lease-active-writer-uncovered",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Active writer uncovered",
                "--graph-file",
                str(active_writer_uncovered_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=active_writer_uncovered_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"active writer uncovered plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=active_writer_uncovered_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"active writer uncovered discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=active_writer_uncovered_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"active writer uncovered discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=active_writer_uncovered_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"active writer uncovered discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-a",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=active_writer_uncovered_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"active writer uncovered lane-a accept failed: {result.stderr}",
        )
        Path(
            active_writer_uncovered_env["MY_OPENCODE_RESERVATION_STATE_PATH"]
        ).write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py"],
                    "activePaths": ["src/b/**/*.py"],
                    "leaseId": "lease-active-writer-uncovered-2",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=active_writer_uncovered_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"active writer uncovered status failed: {result.stderr}",
        )
        active_writer_uncovered_payload = parse_json_output(result.stdout)
        expect(
            active_writer_uncovered_payload.get("coordination", {}).get(
                "reservation_covers_active_writers"
            )
            is False
            and active_writer_uncovered_payload.get("coordination", {}).get(
                "write_parallel_candidate_lane_ids"
            )
            == [],
            "workflow swarm should suppress writer candidates when an already-active writer is no longer covered by the lease",
        )

        uncovered_target_graph_path = tmp / "swarm-uncovered-target-writer.json"
        uncovered_target_graph_path.write_text(
            json.dumps(
                {
                    "lanes": [
                        {
                            "lane_id": "lane-discover",
                            "lane_type": "discover",
                            "depends_on": [],
                            "path_scopes": ["docs/**/*.md"],
                        },
                        {
                            "lane_id": "lane-implement-a",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/a/**/*.py"],
                            "path_scopes": ["src/a/**/*.py"],
                        },
                        {
                            "lane_id": "lane-implement-b",
                            "lane_type": "implement",
                            "depends_on": ["lane-discover"],
                            "writer_paths": ["src/c/**/*.py"],
                            "path_scopes": ["src/c/**/*.py"],
                        },
                    ]
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        uncovered_target_env = productivity_env.copy()
        uncovered_target_workflow_state_path = (
            tmp / "uncovered-target-workflow-state.json"
        )
        uncovered_target_claims_path = tmp / "uncovered-target-claims.json"
        uncovered_target_agent_pool_path = tmp / "uncovered-target-agent-pool.json"
        uncovered_target_reservation_path = (
            tmp / "uncovered-target-reservation-state.json"
        )
        uncovered_target_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            uncovered_target_workflow_state_path
        )
        uncovered_target_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            uncovered_target_claims_path
        )
        uncovered_target_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            uncovered_target_agent_pool_path
        )
        uncovered_target_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            uncovered_target_reservation_path
        )
        uncovered_target_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        uncovered_target_agent_pool_path.write_text(
            writer_candidate_agent_pool_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        uncovered_target_reservation_path.write_text(
            json.dumps(
                {
                    "reservationActive": True,
                    "writerCount": 2,
                    "ownPaths": ["src/a/**/*.py"],
                    "activePaths": ["src/a/**/*.py", "src/b/**/*.py"],
                    "leaseId": "lease-target-gap",
                    "leaseOwner": "agent:implement-1",
                    "leaseUpdatedAt": fresh_lease_timestamp,
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Uncovered target writer",
                "--graph-file",
                str(uncovered_target_graph_path),
                "--claim-ids",
                "issue-301",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=uncovered_target_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"uncovered target writer plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-discover",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=uncovered_target_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"uncovered target discover handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-discover",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=uncovered_target_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"uncovered target discover accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-discover",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=uncovered_target_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"uncovered target discover complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-implement-a",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=uncovered_target_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"uncovered target lane-a accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-implement-b",
                "--to",
                "agent:implement-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=uncovered_target_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject write-parallel activation when the target writer lane is outside the leased reservation scopes",
        )

        revoked_parallel_env = productivity_env.copy()
        revoked_parallel_workflow_state_path = (
            tmp / "revoked-parallel-workflow-state.json"
        )
        revoked_parallel_claims_path = tmp / "revoked-parallel-claims.json"
        revoked_parallel_agent_pool_path = tmp / "revoked-parallel-agent-pool.json"
        revoked_parallel_reservation_path = (
            tmp / "revoked-parallel-reservation-state.json"
        )
        revoked_parallel_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(
            revoked_parallel_workflow_state_path
        )
        revoked_parallel_env["MY_OPENCODE_CLAIMS_PATH"] = str(
            revoked_parallel_claims_path
        )
        revoked_parallel_env["MY_OPENCODE_AGENT_POOL_PATH"] = str(
            revoked_parallel_agent_pool_path
        )
        revoked_parallel_env["MY_OPENCODE_RESERVATION_STATE_PATH"] = str(
            revoked_parallel_reservation_path
        )
        revoked_parallel_claims_path.write_text(
            lane_outcome_claims_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        revoked_parallel_agent_pool_path.write_text(
            dependency_parallel_agent_pool_path.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        revoked_parallel_reservation_path.write_text(
            lane_outcome_reservation_path.read_text(encoding="utf-8"), encoding="utf-8"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "plan",
                "--objective",
                "Revoked reservation parallel swarm",
                "--lanes",
                "4",
                "--claim-ids",
                "issue-301",
                "--writer-paths",
                "scripts/*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation swarm plan failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-1",
                "--to",
                "agent:discover-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-1 handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-1",
                "--by",
                "agent:discover-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-1 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-1",
                "--summary",
                "Discover done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-1 complete failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-2",
                "--by",
                "agent:implement-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-2 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "complete-lane",
                "--lane-id",
                "lane-2",
                "--summary",
                "Implement done",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-2 complete failed: {result.stderr}",
        )
        Path(revoked_parallel_env["MY_OPENCODE_RESERVATION_STATE_PATH"]).write_text(
            json.dumps(
                {
                    "reservationActive": False,
                    "writerCount": 0,
                    "ownPaths": [],
                    "activePaths": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-3",
                "--to",
                "agent:review-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-3 handoff failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "accept-handoff",
                "--lane-id",
                "lane-3",
                "--by",
                "agent:review-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"revoked reservation lane-3 accept failed: {result.stderr}",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "handoff",
                "--lane-id",
                "lane-4",
                "--to",
                "agent:verify-1",
                "--status",
                "handoff-pending",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=revoked_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow swarm should reject parallel activation when reservation-safe read guarantees are revoked between activations",
        )
        result = subprocess.run(
            [sys.executable, str(WORKFLOW_SCRIPT), "swarm", "status", "--json"],
            capture_output=True,
            text=True,
            env=dependency_parallel_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"dependency parallel status failed: {result.stderr}",
        )
        dependency_parallel_status_payload = parse_json_output(result.stdout)
        expect(
            dependency_parallel_payload.get("coordination", {}).get("active_lane_ids")
            == dependency_parallel_status_payload.get("coordination", {}).get(
                "active_lane_ids"
            ),
            "workflow swarm status should preserve active parallel lane state",
        )

        swarm_agent_pool_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "agents": [
                        {
                            "agent_id": "discover-1",
                            "role": "discover",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "implement-1",
                            "role": "implement",
                            "status": "active",
                            "load": 0,
                        },
                        {
                            "agent_id": "review-1",
                            "role": "review",
                            "status": "drained",
                            "load": 0,
                        },
                    ],
                    "events": [],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "rebalance",
                "--lane-id",
                "lane-1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"workflow swarm rebalance failed: {result.stderr}"
        )
        swarm_rebalance_payload = parse_json_output(result.stdout)
        expect(
            swarm_rebalance_payload.get("updated_count") == 0,
            "workflow swarm rebalance should preserve terminal lane outcomes",
        )

        bg_status_result = subprocess.run(
            [
                sys.executable,
                str(BG_MANAGER_SCRIPT),
                "status",
                str(swarm_accept_payload.get("lane", {}).get("bg_job_id") or ""),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            bg_status_result.returncode == 0,
            f"background status for swarm job failed: {bg_status_result.stderr}",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "swarm",
                "close",
                "--reason",
                "selftest close",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=swarm_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"workflow swarm close failed: {result.stderr}")
        swarm_close_payload = parse_json_output(result.stdout)
        expect(
            swarm_close_payload.get("status") == "closed"
            and swarm_close_payload.get("close_reason") == "selftest close",
            "workflow swarm close should finalize the active swarm plan",
        )

        workflow_state_path.write_text(
            json.dumps(
                {
                    "active": {
                        "run_id": "wf-active-conflict",
                        "name": "selftest-active-conflict",
                        "status": "running",
                        "path": str(wf_resume_path),
                        "started_at": "2026-03-08T09:05:00Z",
                    },
                    "history": [
                        {
                            "run_id": str(wf_fail_payload.get("run_id") or ""),
                            "name": "selftest-workflow-resume",
                            "path": str(wf_resume_path),
                            "status": "failed",
                            "failed_step_id": "blocking",
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(WORKFLOW_SCRIPT),
                "resume",
                "--run-id",
                str(wf_fail_payload.get("run_id") or ""),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode != 0,
            "workflow resume should reject while another active run is marked running",
        )
        workflow_resume_conflict = parse_json_output(result.stdout)
        expect(
            workflow_resume_conflict.get("reason_code") == "workflow_already_running"
            and workflow_resume_conflict.get("active_run_id") == "wf-active-conflict",
            "workflow resume should preserve the active run and report the conflicting run id",
        )
        workflow_state_path.write_text(
            json.dumps({"active": {}, "history": []}, indent=2) + "\n",
            encoding="utf-8",
        )

        result = subprocess.run(
            [sys.executable, str(DAEMON_SCRIPT), "start", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"daemon start failed: {result.stderr}")
        daemon_payload = parse_json_output(result.stdout)
        expect(
            daemon_payload.get("status") == "running",
            "daemon start should set running status",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(AGENT_POOL_SCRIPT),
                "spawn",
                "--type",
                "coder",
                "--count",
                "2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"agent-pool spawn failed: {result.stderr}")
        pool_payload = parse_json_output(result.stdout)
        expect(
            pool_payload.get("count") == 2,
            "agent-pool spawn should create requested count",
        )
        expect(
            pool_payload.get("owns_execution") is False
            and pool_payload.get("execution_backend") == "/bg"
            and pool_payload.get("contract")
            == "manual capacity registry only; /bg runs jobs",
            "agent-pool spawn should explicitly declare the thin registry contract",
        )

        result = subprocess.run(
            [sys.executable, str(AGENT_POOL_SCRIPT), "health", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"agent-pool health failed: {result.stderr}")
        agent_pool_health = parse_json_output(result.stdout)
        expect(
            agent_pool_health.get("runtime_owner", {}).get("execution_backend") == "/bg"
            and agent_pool_health.get("runtime_owner", {}).get("control_surface")
            == "/agent-pool",
            "agent-pool health should declare bg as execution backend and agent-pool as control surface",
        )
        expect(
            isinstance(agent_pool_health.get("backend_health", {}), dict)
            and "queue_depth" in agent_pool_health.get("backend_health", {})
            and "stale_running" in agent_pool_health.get("backend_health", {})
            and "failed_jobs" in agent_pool_health.get("backend_health", {}),
            "agent-pool health should surface backend queue depth, stale-running, and failed-job signals",
        )
        result = subprocess.run(
            [sys.executable, str(AGENT_POOL_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"agent-pool doctor failed: {result.stderr}")
        agent_pool_doctor = parse_json_output(result.stdout)
        expect(
            agent_pool_doctor.get("execution_backend") == "/bg"
            and agent_pool_doctor.get("control_surface") == "/agent-pool",
            "agent-pool doctor should expose the ownership split",
        )
        expect(
            agent_pool_doctor.get("owns_execution") is False
            and agent_pool_doctor.get("contract")
            == "manual capacity registry only; /bg runs jobs",
            "agent-pool doctor should declare that bg owns execution",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "claim",
                "issue-202",
                "--role",
                "coder",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"claims role claim failed: {result.stderr}")
        claims_role_payload = parse_json_output(result.stdout)
        expect(
            str(claims_role_payload.get("owner", "")).startswith("agent:coder-"),
            "claims role claim should auto-assign least-loaded active pool agent",
        )

        claims_state = load_json_file(claims_state_path)
        claims_state_claims = claims_state.get("claims")
        if isinstance(claims_state_claims, dict):
            claims_state_claims["issue-202"]["updated_at"] = "2000-01-01T00:00:00Z"
            claims_state_claims["issue-202"]["status"] = "active"
            claims_state_path.write_text(
                json.dumps(claims_state, indent=2) + "\n", encoding="utf-8"
            )

        result = subprocess.run(
            [
                sys.executable,
                str(DAEMON_SCRIPT),
                "tick",
                "--claims-hours",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"daemon tick failed: {result.stderr}")
        daemon_tick_payload = parse_json_output(result.stdout)
        expect(
            "issue-202"
            in daemon_tick_payload.get("last_tick_summary", {}).get("updated", []),
            "daemon tick should apply stale claims expiration",
        )

        wf_delivery_path = tmp / "wf-delivery.json"
        wf_delivery_path.write_text(
            json.dumps(
                {
                    "name": "delivery-workflow",
                    "steps": [
                        {
                            "id": "verify-claims",
                            "action": "run-check",
                            "command": [
                                "python3",
                                "scripts/claims_command.py",
                                "doctor",
                                "--json",
                            ],
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(DELIVERY_SCRIPT),
                "start",
                "--issue",
                "issue-303",
                "--role",
                "coder",
                "--workflow",
                str(wf_delivery_path),
                "--execute",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"delivery start failed: {result.stderr}")
        delivery_payload = parse_json_output(result.stdout)
        expect(
            delivery_payload.get("status") == "completed"
            and delivery_payload.get("final_step") == "release",
            "delivery start should complete workflow and release claim",
        )
        expect(
            delivery_payload.get("model_routing", {}).get("entrypoint") == "delivery",
            "delivery start should expose entrypoint model routing metadata",
        )

        delivery_doctor = subprocess.run(
            [sys.executable, str(DELIVERY_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            delivery_doctor.returncode == 0,
            f"delivery doctor failed: {delivery_doctor.stderr}",
        )
        delivery_doctor_payload = parse_json_output(delivery_doctor.stdout)
        expect(
            delivery_doctor_payload.get("result") == "PASS",
            "delivery doctor should pass for healthy delivery runtime state",
        )
        expect(
            delivery_doctor_payload.get("latest_run", {}).get("issue_id") == "issue-303"
            and delivery_doctor_payload.get("latest_run", {}).get("status")
            == "completed",
            "delivery doctor should surface the latest successful delivery run summary",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "status",
                "--id",
                "issue-303",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"claims status issue-303 failed: {result.stderr}"
        )
        issue_303 = parse_json_output(result.stdout)
        expect(
            issue_303.get("status") == "completed",
            "delivery flow should leave claimed issue in completed status",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(DELIVERY_SCRIPT),
                "start",
                "--issue",
                "issue-304",
                "--role",
                "coder",
                "--workflow",
                str(wf_delivery_path),
                "--execute",
                "--handoff-to",
                "human:alex",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"delivery handoff start failed: {result.stderr}"
        )
        delivery_handoff_payload = parse_json_output(result.stdout)
        expect(
            delivery_handoff_payload.get("status") == "handoff-pending"
            and delivery_handoff_payload.get("final_step") == "handoff",
            "delivery start with handoff should leave the run awaiting handoff",
        )
        delivery_handoff_run_id = str(delivery_handoff_payload.get("run_id") or "")
        expect(
            bool(delivery_handoff_run_id),
            "delivery handoff flow should persist a run id for follow-up status checks",
        )

        delivery_doctor_handoff = subprocess.run(
            [sys.executable, str(DELIVERY_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            delivery_doctor_handoff.returncode == 0,
            f"delivery doctor after handoff failed: {delivery_doctor_handoff.stderr}",
        )
        delivery_doctor_handoff_payload = parse_json_output(
            delivery_doctor_handoff.stdout
        )
        expect(
            delivery_doctor_handoff_payload.get("latest_run", {}).get("status")
            == "handoff-pending",
            "delivery doctor should surface handoff-pending as the latest run status",
        )
        expect(
            any(
                isinstance(item, str) and "waiting on an accept-handoff" in item
                for item in delivery_doctor_handoff_payload.get("warnings", [])
            ),
            "delivery doctor should warn when the latest run is waiting on handoff completion",
        )

        umbrella_doctor = subprocess.run(
            [
                sys.executable,
                str(DOCTOR_SCRIPT),
                "run",
                "--profile",
                "ops",
                "--json",
                "--brief",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        umbrella_doctor_payload = parse_json_output(umbrella_doctor.stdout)
        expect(
            umbrella_doctor_payload.get("profile") == "ops"
            and umbrella_doctor_payload.get("brief") is True
            and [check["name"] for check in umbrella_doctor_payload["checks"]]
            == ["delivery", "ship", "release-train", "hotfix"],
            "handoff readiness should run only the four operations checks",
        )
        expect(
            isinstance(umbrella_doctor_payload.get("ops_readiness"), dict),
            "umbrella doctor should expose aggregated ops readiness summary",
        )
        expect(
            umbrella_doctor_payload.get("ops_readiness", {})
            .get("latest", {})
            .get("delivery", {})
            .get("status")
            == "handoff-pending",
            "umbrella doctor should include latest delivery drift in ops readiness summary",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(DELIVERY_SCRIPT),
                "status",
                "--id",
                delivery_handoff_run_id,
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"delivery status by run id failed: {result.stderr}",
        )
        delivery_status_payload = parse_json_output(result.stdout)
        expect(
            delivery_status_payload.get("run_id") == delivery_handoff_run_id
            and delivery_status_payload.get("status") == "handoff-pending",
            "delivery status should return the persisted handoff run by id",
        )

        result = subprocess.run(
            [sys.executable, str(DELIVERY_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"delivery latest status failed: {result.stderr}"
        )
        delivery_latest_payload = parse_json_output(result.stdout)
        expect(
            delivery_latest_payload.get("run_id") == delivery_handoff_run_id
            and delivery_latest_payload.get("final_step") == "handoff",
            "delivery status without id should return the latest persisted run",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "status",
                "--id",
                "issue-304",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"claims status issue-304 failed: {result.stderr}",
        )
        issue_304 = parse_json_output(result.stdout)
        expect(
            issue_304.get("status") == "handoff-pending"
            and issue_304.get("handoff_to") == "human:alex",
            "delivery handoff flow should leave the issue in handoff-pending state",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(DELIVERY_SCRIPT),
                "close",
                "--issue",
                "issue-304",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"delivery close failed: {result.stderr}")
        delivery_close_payload = parse_json_output(result.stdout)
        expect(
            delivery_close_payload.get("status") == "completed"
            and delivery_close_payload.get("handoff_to") is None,
            "delivery close should release a handoff-pending issue and clear handoff metadata",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(CLAIMS_SCRIPT),
                "status",
                "--id",
                "issue-304",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"claims status issue-304 after close failed: {result.stderr}",
        )
        issue_304_closed = parse_json_output(result.stdout)
        expect(
            issue_304_closed.get("status") == "completed"
            and issue_304_closed.get("handoff_to") is None,
            "delivery close should leave the issue completed without stale handoff metadata",
        )

        audit_export = tmp / "audit-export.json"
        result = subprocess.run(
            [sys.executable, str(AUDIT_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"audit status failed: {result.stderr}")
        audit_status_payload = parse_json_output(result.stdout)
        expect(
            int(audit_status_payload.get("count", 0) or 0) >= 3,
            "audit status should include events from mutating runtime commands",
        )

        audit_bucket_path = tmp / "audit-bucket-fixture.json"
        audit_bucket_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "events": [
                        {"at": "2026-05-01T10:00:00Z", "command": "claims", "action": "claim", "result": "PASS", "details": {}},
                        {"at": "2026-05-08T11:00:00Z", "command": "claims", "action": "claim", "result": "FAIL", "details": {}},
                        {"at": "2026-05-15T12:00:00Z", "command": "audit", "action": "report", "result": "WARN", "details": {}},
                        {"at": "2026-05-20T09:00:00Z", "command": "claims", "action": "release", "result": "PASS", "details": {}},
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        audit_bucket_env = productivity_env.copy()
        audit_bucket_env["MY_OPENCODE_AUDIT_PATH"] = str(audit_bucket_path)
        audit_bucket_env["MY_OPENCODE_AUDIT_NOW"] = "2026-05-21T00:00:00Z"

        result = subprocess.run(
            [
                sys.executable,
                str(AUDIT_SCRIPT),
                "report",
                "--days",
                "30",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"audit report failed: {result.stderr}")
        audit_report_payload = parse_json_output(result.stdout)
        expect(
            audit_report_payload.get("result") == "PASS"
            and audit_report_payload.get("command") == "report"
            and int(audit_report_payload.get("days", 0) or 0) == 30,
            "audit report should return command metadata and selected horizon",
        )
        expect(
            isinstance(audit_report_payload.get("by_result"), dict)
            and isinstance(audit_report_payload.get("by_command"), dict)
            and isinstance(audit_report_payload.get("by_action"), dict),
            "audit report should include trend breakdown maps",
        )
        expect(
            int(audit_report_payload.get("events_in_window", 0) or 0)
            <= int(audit_report_payload.get("total_events", 0) or 0),
            "audit report window count should not exceed total event count",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(AUDIT_SCRIPT),
                "report",
                "--days",
                "30",
                "--bucket",
                "week",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=audit_bucket_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"audit report bucket failed: {result.stderr}")
        audit_bucket_payload = parse_json_output(result.stdout)
        expect(
            audit_bucket_payload.get("bucket") == "week"
            and audit_bucket_payload.get("bucket_series")
            == [
                {"bucket": "2026-W18", "total": 1, "by_result": {"PASS": 1}},
                {"bucket": "2026-W19", "total": 1, "by_result": {"FAIL": 1}},
                {"bucket": "2026-W20", "total": 1, "by_result": {"WARN": 1}},
                {"bucket": "2026-W21", "total": 1, "by_result": {"PASS": 1}},
            ],
            "audit report should expose selected temporal bucket metadata and series",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(AUDIT_SCRIPT),
                "export",
                "--path",
                str(audit_export),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"audit export failed: {result.stderr}")
        expect(audit_export.exists(), "audit export should create output file")

        memory_export = tmp / "memory-export.json"
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "export",
                "--path",
                str(memory_export),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"memory-lifecycle export failed: {result.stderr}",
        )
        expect(memory_export.exists(), "memory-lifecycle export should create file")

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Release checklist decision",
                "--content",
                "Prefer release-train rollups before manual changelog edits.",
                "--kind",
                "decision",
                "--tags",
                "release,checklist",
                "--confidence",
                "88",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory add failed: {result.stderr}")
        memory_add_payload = parse_json_output(result.stdout)
        memory_id = str(memory_add_payload.get("memory", {}).get("id") or "")
        expect(memory_id.startswith("mem-"), "memory add should create memory id")

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "pin",
                memory_id,
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory pin failed: {result.stderr}")
        memory_pin_payload = parse_json_output(result.stdout)
        expect(
            memory_pin_payload.get("memory", {}).get("pinned") is True,
            "memory pin should mark entry pinned",
        )

        result = subprocess.run(
            [sys.executable, str(MEMORY_LIFECYCLE_SCRIPT), "stats", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"memory-lifecycle stats failed: {result.stderr}"
        )
        memory_stats_payload = parse_json_output(result.stdout)
        expect(
            memory_stats_payload.get("entry_count", 0) >= 1,
            "memory-lifecycle stats should report shared-memory entries",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "export",
                "--path",
                str(memory_export),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"memory-lifecycle re-export failed: {result.stderr}",
        )
        exported_memory_payload = load_json_file(memory_export)
        expect(
            len(exported_memory_payload.get("entries", [])) >= 1,
            "memory-lifecycle export should include shared-memory entries",
        )

        imported_env = productivity_env.copy()
        imported_env["MY_OPENCODE_SHARED_MEMORY_PATH"] = str(
            tmp / "imported-shared-memory.db"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "import",
                "--path",
                str(memory_export),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=imported_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"memory-lifecycle import failed: {result.stderr}"
        )
        imported_payload = parse_json_output(result.stdout)
        expect(
            imported_payload.get("entry_count", 0) >= 1,
            "memory-lifecycle import should restore exported shared-memory entries",
        )

        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "recall", "--pinned-only", "--json"],
            capture_output=True,
            text=True,
            env=imported_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"imported memory recall failed: {result.stderr}"
        )
        imported_recall_payload = parse_json_output(result.stdout)
        expect(
            any(
                item.get("pinned") is True
                for item in imported_recall_payload.get("memories", [])
            ),
            "memory-lifecycle import should preserve pinned source-backed memories",
        )

        cleanup_env = productivity_env.copy()
        cleanup_env["MY_OPENCODE_SHARED_MEMORY_PATH"] = str(
            tmp / "cleanup-shared-memory.db"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Cleanup candidate",
                "--content",
                "Old memory for lifecycle cleanup.",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"cleanup seed add failed: {result.stderr}")
        cleanup_add_payload = parse_json_output(result.stdout)
        cleanup_memory_id = str(cleanup_add_payload.get("memory", {}).get("id") or "")
        cleanup_db = sqlite3.connect(cleanup_env["MY_OPENCODE_SHARED_MEMORY_PATH"])
        cleanup_db.execute(
            "UPDATE memories SET updated_at = ?, created_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z", cleanup_memory_id),
        )
        cleanup_db.commit()
        cleanup_db.close()

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "cleanup",
                "--older-days",
                "1",
                "--scope",
                "repo",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"memory-lifecycle cleanup preview failed: {result.stderr}",
        )
        cleanup_preview = parse_json_output(result.stdout)
        expect(
            cleanup_preview.get("candidate_count") == 1
            and cleanup_preview.get("changed_count") == 0
            and cleanup_preview.get("moved") == 1
            and cleanup_preview.get("archive_count") == 0
            and cleanup_preview.get("scope") == "repo"
            and cleanup_preview.get("transaction_outcome") == "not_started",
            "memory-lifecycle cleanup preview should report one scoped candidate without mutation",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "cleanup",
                "--older-days",
                "1",
                "--scope",
                "repo",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"memory-lifecycle cleanup failed: {result.stderr}"
        )
        cleanup_payload = parse_json_output(result.stdout)
        expect(
            cleanup_payload.get("archive_count", 0) >= 1
            and cleanup_payload.get("changed_count") == 1
            and cleanup_payload.get("moved") == 1
            and cleanup_payload.get("transaction_outcome") == "committed",
            "memory-lifecycle cleanup should atomically archive its scoped candidate",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "restore",
                "--id",
                cleanup_memory_id,
                "--json",
            ],
            capture_output=True,
            text=True,
            env=cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"memory-lifecycle restore failed: {result.stderr}",
        )
        cleanup_restore = parse_json_output(result.stdout)
        expect(
            cleanup_restore.get("reason_code") == "memory_restored"
            and cleanup_restore.get("restored") == 1
            and cleanup_restore.get("transaction_outcome") == "committed",
            "memory-lifecycle restore should explicitly undo one archived candidate",
        )

        pinned_cleanup_env = productivity_env.copy()
        pinned_cleanup_env["MY_OPENCODE_SHARED_MEMORY_PATH"] = str(
            tmp / "pinned-cleanup-shared-memory.db"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Pinned cleanup candidate",
                "--content",
                "Pinned memory should survive cleanup.",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=pinned_cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"pinned cleanup seed add failed: {result.stderr}"
        )
        pinned_cleanup_payload = parse_json_output(result.stdout)
        pinned_cleanup_id = str(
            pinned_cleanup_payload.get("memory", {}).get("id") or ""
        )
        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "pin", pinned_cleanup_id, "--json"],
            capture_output=True,
            text=True,
            env=pinned_cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"pinned cleanup pin failed: {result.stderr}")
        pinned_cleanup_db = sqlite3.connect(
            pinned_cleanup_env["MY_OPENCODE_SHARED_MEMORY_PATH"]
        )
        pinned_cleanup_db.execute(
            "UPDATE memories SET updated_at = ?, created_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00Z", "2000-01-01T00:00:00Z", pinned_cleanup_id),
        )
        pinned_cleanup_db.commit()
        pinned_cleanup_db.close()
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "cleanup",
                "--older-days",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=pinned_cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"pinned cleanup run failed: {result.stderr}")
        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "recall", "--pinned-only", "--json"],
            capture_output=True,
            text=True,
            env=pinned_cleanup_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"pinned cleanup recall failed: {result.stderr}")
        pinned_cleanup_recall = parse_json_output(result.stdout)
        expect(
            any(
                item.get("id") == pinned_cleanup_id
                for item in pinned_cleanup_recall.get("memories", [])
            ),
            "memory-lifecycle cleanup should not archive pinned memories",
        )

        compress_env = productivity_env.copy()
        compress_env["MY_OPENCODE_SHARED_MEMORY_PATH"] = str(
            tmp / "compress-shared-memory.db"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Compress title",
                "--content",
                "Duplicate content",
                "--summary",
                "Duplicate summary",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"compress seed first add failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Compress title",
                "--content",
                "Duplicate content",
                "--summary",
                "Duplicate summary",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"compress seed second add failed: {result.stderr}"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "compress",
                "--scope",
                "repo",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"memory-lifecycle compress preview failed: {result.stderr}",
        )
        compress_preview = parse_json_output(result.stdout)
        expect(
            int(compress_preview.get("candidate_count") or 0) >= 1
            and compress_preview.get("changed_count") == 0
            and compress_preview.get("before") == compress_preview.get("after")
            and compress_preview.get("removed")
            == compress_preview.get("candidate_count")
            and compress_preview.get("transaction_outcome") == "not_started",
            "memory-lifecycle compress preview should preserve actual counts and expose its projection",
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_LIFECYCLE_SCRIPT),
                "compress",
                "--scope",
                "repo",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"memory-lifecycle compress failed: {result.stderr}"
        )
        compress_payload = parse_json_output(result.stdout)
        expect(
            compress_payload.get("removed", 0) >= 1
            and compress_payload.get("transaction_outcome") == "committed",
            "memory-lifecycle compress should archive duplicate memories",
        )

        pinned_compress_env = productivity_env.copy()
        pinned_compress_env["MY_OPENCODE_SHARED_MEMORY_PATH"] = str(
            tmp / "pinned-compress-shared-memory.db"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Pinned compress title",
                "--content",
                "Pinned duplicate content",
                "--summary",
                "Pinned duplicate summary",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=pinned_compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"pinned compress first add failed: {result.stderr}"
        )
        pinned_compress_first = parse_json_output(result.stdout)
        pinned_compress_id = str(
            pinned_compress_first.get("memory", {}).get("id") or ""
        )
        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "pin", pinned_compress_id, "--json"],
            capture_output=True,
            text=True,
            env=pinned_compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"pinned compress pin failed: {result.stderr}")
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "add",
                "--title",
                "Pinned compress title",
                "--content",
                "Pinned duplicate content",
                "--summary",
                "Pinned duplicate summary",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=pinned_compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"pinned compress second add failed: {result.stderr}",
        )
        result = subprocess.run(
            [sys.executable, str(MEMORY_LIFECYCLE_SCRIPT), "compress", "--json"],
            capture_output=True,
            text=True,
            env=pinned_compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"pinned compress run failed: {result.stderr}")
        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "recall", "--pinned-only", "--json"],
            capture_output=True,
            text=True,
            env=pinned_compress_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0, f"pinned compress recall failed: {result.stderr}"
        )
        pinned_compress_recall = parse_json_output(result.stdout)
        expect(
            any(
                item.get("id") == pinned_compress_id
                for item in pinned_compress_recall.get("memories", [])
            ),
            "memory-lifecycle compress should preserve pinned duplicates",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "find",
                "release checklist",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory find failed: {result.stderr}")
        memory_find_payload = parse_json_output(result.stdout)
        expect(
            any(
                item.get("id") == memory_id
                for item in memory_find_payload.get("memories", [])
            ),
            "memory find should return added entry",
        )

        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "recall", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory recall failed: {result.stderr}")
        memory_recall_payload = parse_json_output(result.stdout)
        expect(
            memory_recall_payload.get("memories", [{}])[0].get("id") == memory_id,
            "memory recall should prioritize pinned memory",
        )

        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "summarize", "--json"],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory summarize failed: {result.stderr}")
        memory_summary_payload = parse_json_output(result.stdout)
        expect(
            any(
                "Release checklist decision" in line
                for line in memory_summary_payload.get("lines", [])
            ),
            "memory summarize should include added memory title",
        )

        promotion_digest_path = tmp / "promotion-digest.json"
        promotion_digest_path.write_text(
            json.dumps(
                {
                    "timestamp": "2026-03-10T12:30:00Z",
                    "reason": "manual",
                    "cwd": str(REPO_ROOT),
                    "git": {"branch": "feat/test", "status_count": 3},
                    "plan_execution": {"status": "running", "plan_id": "plan-123"},
                    "session_index": {"session_id": "ses-test-001"},
                }
            )
            + "\n",
            encoding="utf-8",
        )
        promotion_digest_path.chmod(0o600)
        promotion_session_index_path = tmp / "promotion-session-index.json"
        promotion_session_index_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "sessions": [
                        {
                            "session_id": "ses-test-001",
                            "cwd": str(REPO_ROOT),
                            "started_at": "2026-03-10T12:00:00Z",
                            "last_event_at": "2026-03-10T12:31:00Z",
                            "event_count": 4,
                            "last_reason": "manual",
                            "plan_ids": ["plan-123"],
                            "events": [
                                {"branch": "feat/test", "plan_status": "running"}
                            ],
                        }
                    ],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        promotion_session_index_path.chmod(0o600)
        promotion_workflow_path = tmp / "promotion-workflow-state.json"
        promotion_workflow_path.write_text(
            json.dumps(
                {
                    "active": {},
                    "history": [
                        {
                            "run_id": "wf-run-000001",
                            "name": "Ship flow",
                            "path": "workflows/ship.json",
                            "status": "failed",
                            "execution_mode": "execute",
                            "step_count": 3,
                            "completed_steps": 2,
                            "failed_step_id": "verify",
                            "finished_at": "2026-03-10T12:32:00Z",
                        }
                    ],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        promotion_claims_path = tmp / "promotion-claims.json"
        promotion_claims_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "claims": {
                        "issue-501": {
                            "issue_id": "issue-501",
                            "owner": "agent:orchestrator",
                            "status": "handoff-pending",
                            "claimed_at": "2026-03-10T12:10:00Z",
                            "updated_at": "2026-03-10T12:33:00Z",
                            "handoff_to": "human:alex",
                        }
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )
        promotion_env = productivity_env.copy()
        promotion_env["MY_OPENCODE_DIGEST_PATH"] = str(promotion_digest_path)
        promotion_env["MY_OPENCODE_SESSION_INDEX_PATH"] = str(
            promotion_session_index_path
        )
        promotion_env["MY_OPENCODE_WORKFLOW_STATE_PATH"] = str(promotion_workflow_path)
        promotion_env["MY_OPENCODE_CLAIMS_PATH"] = str(promotion_claims_path)

        shared_memory_path = Path(productivity_env["MY_OPENCODE_SHARED_MEMORY_PATH"])
        shared_memory_namespace = [
            shared_memory_path,
            Path(f"{shared_memory_path}-wal"),
            Path(f"{shared_memory_path}-shm"),
            Path(f"{shared_memory_path}-journal"),
        ]
        namespace_before = {
            str(path): path.read_bytes()
            for path in shared_memory_namespace
            if path.exists()
        }
        promotion_digest_path.chmod(0o644)
        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "promote",
                "--source",
                "all",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=promotion_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 1,
            "memory promote should fail before SQLite for an insecure digest",
        )
        unsafe_promote = parse_json_output(result.stdout)
        expect(
            unsafe_promote.get("reason_code")
            == "session_sidecar_insecure_permissions"
            and unsafe_promote.get("count") == 0,
            "memory promote should report a stable sidecar preflight failure",
        )
        namespace_after = {
            str(path): path.read_bytes()
            for path in shared_memory_namespace
            if path.exists()
        }
        expect(
            namespace_after == namespace_before,
            "failed memory sidecar preflight should not change SQLite namespace files",
        )
        promotion_digest_path.chmod(0o600)

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "promote",
                "--source",
                "all",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=promotion_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory promote failed: {result.stderr}")
        memory_promote_payload = parse_json_output(result.stdout)
        promoted_sources = {
            item.get("source_type")
            for item in memory_promote_payload.get("memories", [])
        }
        expect(
            promoted_sources == {"digest", "session", "workflow", "claims"},
            "memory promote should ingest digest, session, workflow, and claims sources",
        )

        doctor_report_path = tmp / "promotion-doctor-report.json"
        doctor_report_path.write_text(
            json.dumps(
                {
                    "result": "FAIL",
                    "checks": [
                        {
                            "name": "workflow",
                            "kind": "doctor-json",
                            "exit_code": 1,
                            "ok": False,
                            "stdout": "workflow failed",
                            "stderr": "step crashed",
                            "report_result": "FAIL",
                            "report": {"warnings": ["workflow warning"]},
                        }
                    ],
                    "warnings": ["memory: fallback search mode"],
                }
            )
            + "\n",
            encoding="utf-8",
        )
        promotion_env["MY_OPENCODE_DOCTOR_REPORT_PATH"] = str(doctor_report_path)

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "promote",
                "--source",
                "all",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=promotion_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory doctor promote failed: {result.stderr}")
        doctor_promote_payload = parse_json_output(result.stdout)
        expect(
            any(
                item.get("source_type") == "doctor"
                for item in doctor_promote_payload.get("memories", [])
            ),
            "memory promote should ingest doctor findings when report is available",
        )
        expect(
            any(
                any(
                    str(link).startswith("memory-ref:")
                    for link in item.get("links", [])
                )
                for item in doctor_promote_payload.get("memories", [])
                if item.get("source_type") in {"digest", "session"}
            ),
            "memory promote should attach internal relationship links to related session-linked memories",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(MEMORY_SCRIPT),
                "promote",
                "--source",
                "all",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=promotion_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory re-promote failed: {result.stderr}")

        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "find", "wf-run-000001", "--json"],
            capture_output=True,
            text=True,
            env=promotion_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"memory workflow find failed: {result.stderr}")
        workflow_find_payload = parse_json_output(result.stdout)
        expect(
            any(
                item.get("source_type") == "workflow"
                for item in workflow_find_payload.get("memories", [])
            ),
            "memory find should support punctuation-heavy workflow ids",
        )

        result = subprocess.run(
            [sys.executable, str(MEMORY_SCRIPT), "recall", "--limit", "10", "--json"],
            capture_output=True,
            text=True,
            env=promotion_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"memory recall after promote failed: {result.stderr}",
        )
        promoted_recall_payload = parse_json_output(result.stdout)
        expect(
            promoted_recall_payload.get("count") == 7,
            "memory promote should upsert promoted records without duplicates",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(HOOK_LEARNING_SCRIPT),
                "route",
                "review security risks",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=productivity_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"hook-learning route failed: {result.stderr}")
        hook_payload = parse_json_output(result.stdout)
        expect(
            hook_payload.get("recommended_agent") == "reviewer",
            "hook-learning route should map risk review tasks to reviewer",
        )

        digest_path.write_text(json.dumps(digest, indent=2) + "\n", encoding="utf-8")

        result = subprocess.run(
            [sys.executable, str(DIGEST_SCRIPT), "show", "--path", str(digest_path)],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"digest show failed: {result.stderr}")
        expect("reason: selftest" in result.stdout, "digest show should print reason")

        result = subprocess.run(
            [
                sys.executable,
                str(DIGEST_SCRIPT),
                "doctor",
                "--path",
                str(digest_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=digest_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(result.returncode == 0, f"digest doctor --json failed: {result.stderr}")
        report = parse_json_output(result.stdout)
        expect(report.get("result") == "PASS", "digest doctor should pass")

        layered_cfg_path = tmp / "layered-commands.json"
        shutil.copy2(BASE_CONFIG, layered_cfg_path)
        quality_env = os.environ.copy()
        quality_env["OPENCODE_CONFIG_PATH"] = str(layered_cfg_path)
        quality_env["HOME"] = str(home)

        def run_quality(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(QUALITY_SCRIPT), *args],
                capture_output=True,
                text=True,
                env=quality_env,
                check=False,
            )

        result = run_quality("profile", "strict", "--json")
        expect(
            result.returncode == 0, f"quality profile strict failed: {result.stderr}"
        )
        quality_report = parse_json_output(result.stdout)
        expect(
            quality_report.get("profile") == "strict",
            "quality profile strict should persist strict profile",
        )

        result = run_quality("status", "--json")
        expect(result.returncode == 0, f"quality status failed: {result.stderr}")
        quality_status = parse_json_output(result.stdout)
        expect(
            quality_status.get("quality", {}).get("ts", {}).get("tests") is True,
            "quality strict profile should enable ts tests",
        )

        result = run_quality("doctor", "--json")
        expect(result.returncode == 0, f"quality doctor failed: {result.stderr}")
        quality_doctor = parse_json_output(result.stdout)
        expect(
            quality_doctor.get("result") == "PASS",
            "quality doctor should pass for valid profile",
        )

        config_dir = home / ".config" / "opencode"
        config_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BASE_CONFIG, config_dir / "opencode.json")
        profile_path = config_dir / "opencode.json"
        config_env = os.environ.copy()
        config_env["OPENCODE_CONFIG_DIR"] = str(home / ".config" / "opencode")
        config_env["HOME"] = str(home)

        def run_config(*args: str) -> subprocess.CompletedProcess[str]:
            return subprocess.run(
                [sys.executable, str(CONFIG_SCRIPT), *args],
                capture_output=True,
                text=True,
                env=config_env,
                check=False,
            )

        result = run_config("backup", "--name", "selftest")
        expect(result.returncode == 0, f"config backup failed: {result.stderr}")
        backup_line = next(
            (
                line
                for line in result.stdout.splitlines()
                if line.startswith("backup: ")
            ),
            "",
        )
        expect(bool(backup_line), "config backup should output backup id")
        backup_id = backup_line.replace("backup: ", "", 1).strip()

        profile_path.write_text('{"commands": {}}\n', encoding="utf-8")

        result = run_config("restore", backup_id)
        expect(result.returncode == 0, f"config restore failed: {result.stderr}")

        expect(
            load_json_file(profile_path) == base_config_payload,
            "config restore should recover the native profile",
        )

        result = run_config("list")
        expect(result.returncode == 0, f"config list failed: {result.stderr}")
        expect(backup_id in result.stdout, "config list should include created backup")

        layered_project_dir = tmp / "layered-project"
        (layered_project_dir / ".opencode").mkdir(parents=True, exist_ok=True)
        (layered_project_dir / ".opencode" / "my_opencode.jsonc").write_text(
            """
            {
              // project layered config for selftest
              "quality": {"profile": "strict"},
            }
            """,
            encoding="utf-8",
        )

        result = subprocess.run(
            [sys.executable, str(CONFIG_SCRIPT), "layers"],
            capture_output=True,
            text=True,
            env=config_env,
            check=False,
            cwd=layered_project_dir,
        )
        expect(result.returncode == 0, f"config layers failed: {result.stderr}")
        expect("config layers" in result.stdout, "config layers should print heading")
        expect(
            "project_jsonc" in result.stdout,
            "config layers should include project_jsonc layer",
        )

        result = subprocess.run(
            [sys.executable, str(CONFIG_SCRIPT), "layers", "--json"],
            capture_output=True,
            text=True,
            env=config_env,
            check=False,
            cwd=layered_project_dir,
        )
        expect(
            result.returncode == 0,
            f"config layers --json failed: {result.stderr}",
        )
        layers_report = parse_json_output(result.stdout)
        expect(
            isinstance(layers_report.get("layers"), list),
            "config layers --json should emit layers list",
        )
        project_layer = next(
            (
                layer
                for layer in layers_report.get("layers", [])
                if layer.get("name") == "project_jsonc"
            ),
            {},
        )
        expect(
            project_layer.get("exists") is True,
            "config layers --json should mark project_jsonc as active when present",
        )
        expect(
            str(layers_report.get("write_path", "")).endswith(
                "/.opencode/my_opencode.jsonc"
            ),
            "config layers --json should choose project_jsonc write path",
        )

        bg_env = os.environ.copy()
        bg_env["HOME"] = str(home)
        bg_env["OPENCODE_NOTIFICATIONS_PATH"] = str(tmp / "bg-notify.json")

        (tmp / "bg-notify.json").write_text(
            json.dumps(
                {
                    "enabled": True,
                    "sound": {"enabled": False},
                    "visual": {"enabled": True},
                    "events": {
                        "complete": True,
                        "error": True,
                        "permission": True,
                        "question": True,
                    },
                    "channels": {
                        "complete": {"sound": False, "visual": True},
                        "error": {"sound": False, "visual": True},
                        "permission": {"sound": False, "visual": True},
                        "question": {"sound": False, "visual": True},
                    },
                }
            )
            + "\n",
            encoding="utf-8",
        )

        _check_background_fixtures(bg_env)

        refactor_env = os.environ.copy()
        refactor_env["HOME"] = str(home)
        hook_audit_path = home / ".config" / "opencode" / "hooks" / "actions.jsonl"
        refactor_env["MY_OPENCODE_HOOK_AUDIT_PATH"] = str(hook_audit_path)

        analyzer_missing_evidence_diff = tmp / "pr_review_missing_evidence.diff"
        analyzer_missing_evidence_diff.write_text(
            """diff --git a/scripts/new_logic.py b/scripts/new_logic.py
index 1111111..2222222 100644
--- a/scripts/new_logic.py
+++ b/scripts/new_logic.py
@@ -0,0 +1,2 @@
+def compute_total(values):
+    return sum(values)
""",
            encoding="utf-8",
        )
        analyzer_missing_evidence = subprocess.run(
            [
                sys.executable,
                str(PR_REVIEW_ANALYZER_SCRIPT),
                "analyze",
                "--diff-file",
                str(analyzer_missing_evidence_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            analyzer_missing_evidence.returncode == 0,
            "pr-review analyzer should parse synthetic missing-evidence diff",
        )
        analyzer_missing_evidence_report = parse_json_output(
            analyzer_missing_evidence.stdout
        )
        expect(
            analyzer_missing_evidence_report.get("recommendation")
            == "changes_requested",
            "pr-review analyzer should request changes when tests/docs evidence is missing",
        )
        expect(
            set(analyzer_missing_evidence_report.get("missing_evidence", []))
            == {"CHANGELOG", "README", "tests"},
            "pr-review analyzer should report deterministic missing evidence keys",
        )

        analyzer_security_diff = tmp / "pr_review_security.diff"
        analyzer_security_diff.write_text(
            """diff --git a/scripts/unsafe_runner.py b/scripts/unsafe_runner.py
index 3333333..4444444 100644
--- a/scripts/unsafe_runner.py
+++ b/scripts/unsafe_runner.py
@@ -10,0 +11,2 @@
+def run(raw):
+    return eval(raw)
""",
            encoding="utf-8",
        )
        analyzer_security = subprocess.run(
            [
                sys.executable,
                str(PR_REVIEW_ANALYZER_SCRIPT),
                "analyze",
                "--diff-file",
                str(analyzer_security_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            analyzer_security.returncode == 0,
            "pr-review analyzer should parse synthetic security diff",
        )
        analyzer_security_report = parse_json_output(analyzer_security.stdout)
        expect(
            analyzer_security_report.get("recommendation") == "block",
            "pr-review analyzer should block high-severity security findings with hard evidence",
        )
        expect(
            any(
                finding.get("category") == "security"
                for finding in analyzer_security_report.get("findings", [])
                if isinstance(finding, dict)
            ),
            "pr-review analyzer should emit security category findings",
        )

        pr_review_command_report = subprocess.run(
            [
                sys.executable,
                str(PR_REVIEW_COMMAND_SCRIPT),
                "--diff-file",
                str(analyzer_missing_evidence_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            pr_review_command_report.returncode == 0,
            "pr-review command should succeed for synthetic diff",
        )
        pr_review_command_payload = parse_json_output(pr_review_command_report.stdout)
        checklist = pr_review_command_payload.get("checklist", {})
        checks = checklist.get("checks", []) if isinstance(checklist, dict) else []
        expect(
            isinstance(checks, list) and len(checks) >= 4,
            "pr-review command should include deterministic pre-merge checklist entries",
        )

        pr_review_command_doctor = subprocess.run(
            [sys.executable, str(PR_REVIEW_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            pr_review_command_doctor.returncode == 0,
            "pr-review doctor should pass when command and rubric files are present",
        )
        pr_review_doctor_payload = parse_json_output(pr_review_command_doctor.stdout)
        expect(
            pr_review_doctor_payload.get("result") == "PASS"
            and pr_review_doctor_payload.get("analyzer_exists") is True,
            "pr-review doctor should confirm analyzer readiness",
        )

        review_local_report = subprocess.run(
            [
                sys.executable,
                str(REVIEW_COMMAND_SCRIPT),
                "local",
                "--diff-file",
                str(analyzer_missing_evidence_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            review_local_report.returncode == 0,
            "review local should succeed for synthetic diff analysis",
        )
        review_local_payload = parse_json_output(review_local_report.stdout)
        review_sections = review_local_payload.get("sections", {})
        expect(
            isinstance(review_sections, dict)
            and isinstance(review_sections.get("correctness"), dict)
            and isinstance(review_sections.get("risk"), dict)
            and isinstance(review_sections.get("tests"), dict)
            and isinstance(review_sections.get("docs"), dict)
            and isinstance(review_sections.get("migration"), dict),
            "review local should emit structured section diagnostics",
        )
        expect(
            isinstance(review_local_payload.get("remediation_hints"), list)
            and bool(review_local_payload.get("remediation_hints")),
            "review local should emit deterministic remediation hints",
        )

        review_checklist_report = subprocess.run(
            [
                sys.executable,
                str(REVIEW_COMMAND_SCRIPT),
                "apply-checklist",
                "--diff-file",
                str(analyzer_missing_evidence_diff),
                "--include-findings",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            review_checklist_report.returncode == 0,
            "review apply-checklist should generate checklist output",
        )
        review_checklist_payload = parse_json_output(review_checklist_report.stdout)
        expect(
            review_checklist_payload.get("reason_code") == "review_checklist_generated"
            and isinstance(review_checklist_payload.get("checklist_markdown"), str),
            "review apply-checklist should emit deterministic markdown checklist",
        )
        expect(
            review_checklist_payload.get("include_findings") is True
            and isinstance(review_checklist_payload.get("finding_summaries"), list),
            "review apply-checklist should include finding summaries when requested",
        )

        review_checklist_path = tmp / "review_checklist.md"
        review_checklist_write = subprocess.run(
            [
                sys.executable,
                str(REVIEW_COMMAND_SCRIPT),
                "apply-checklist",
                "--diff-file",
                str(analyzer_missing_evidence_diff),
                "--write",
                str(review_checklist_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            review_checklist_write.returncode == 0,
            "review apply-checklist should support writing checklist artifact",
        )
        review_checklist_write_payload = parse_json_output(
            review_checklist_write.stdout
        )
        expect(
            isinstance(review_checklist_write_payload.get("written_path"), str)
            and review_checklist_path.exists(),
            "review apply-checklist should report and write checklist path",
        )

        review_doctor_report = subprocess.run(
            [sys.executable, str(REVIEW_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(review_doctor_report.returncode == 0, "review doctor should succeed")
        review_doctor_payload = parse_json_output(review_doctor_report.stdout)
        expect(
            review_doctor_payload.get("result") == "PASS"
            and review_doctor_payload.get("analyzer_exists") is True,
            "review doctor should report analyzer readiness",
        )
        expect(
            isinstance(review_doctor_payload.get("policy_diagnostics"), dict)
            and review_doctor_payload.get("policy_diagnostics", {}).get("status")
            == "pass",
            "review doctor should include reviewer policy diagnostics payload",
        )

        review_doctor_policy_conflict = subprocess.run(
            [
                sys.executable,
                str(REVIEW_COMMAND_SCRIPT),
                "doctor",
                "--allow-reviewer",
                "alice",
                "--deny-reviewer",
                "alice",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            review_doctor_policy_conflict.returncode == 0,
            "review doctor should succeed while surfacing reviewer policy misconfiguration warnings",
        )
        review_doctor_policy_conflict_payload = parse_json_output(
            review_doctor_policy_conflict.stdout
        )
        expect(
            review_doctor_policy_conflict_payload.get("policy_diagnostics", {}).get(
                "status"
            )
            == "warn"
            and "reviewer_policy_conflict"
            in set(
                review_doctor_policy_conflict_payload.get("policy_diagnostics", {}).get(
                    "reason_codes", []
                )
            ),
            "review doctor should report deterministic conflict diagnostics for overlapping allow/deny policies",
        )

        changes_explain_diff = tmp / "changes_explain.diff"
        changes_explain_diff.write_text(
            """diff --git a/opencode.json b/opencode.json
index 1111111..2222222 100644
--- a/opencode.json
+++ b/opencode.json
@@ -1,3 +1,6 @@
+  \"command\": {
+    \"changes\": {
+      \"description\": \"example\"
+    }
+  }
diff --git a/docs/command-handbook.md b/docs/command-handbook.md
index 3333333..4444444 100644
--- a/docs/command-handbook.md
+++ b/docs/command-handbook.md
@@ -1,0 +1,1 @@
+/changes - Explain local change narrative
""",
            encoding="utf-8",
        )
        changes_explain_report = subprocess.run(
            [
                sys.executable,
                str(CHANGES_COMMAND_SCRIPT),
                "explain",
                "--diff-file",
                str(changes_explain_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            changes_explain_report.returncode == 0,
            "changes explain should succeed for synthetic diff file",
        )
        changes_explain_payload = parse_json_output(changes_explain_report.stdout)
        expect(
            changes_explain_payload.get("result") == "PASS"
            and isinstance(changes_explain_payload.get("why"), list)
            and isinstance(changes_explain_payload.get("risk"), list)
            and isinstance(changes_explain_payload.get("verify"), list),
            "changes explain should emit why/risk/verify narrative sections",
        )

        check_changes_since_fixture(tmp, refactor_env)

        analyzer_docs_only_diff = tmp / "pr_review_docs_only.diff"
        analyzer_docs_only_diff.write_text(
            """diff --git a/README.md b/README.md
index 1111111..2222222 100644
--- a/README.md
+++ b/README.md
@@ -10,0 +11,2 @@
+## Notes
+Updated documentation only.
""",
            encoding="utf-8",
        )
        analyzer_docs_only = subprocess.run(
            [
                sys.executable,
                str(PR_REVIEW_ANALYZER_SCRIPT),
                "analyze",
                "--diff-file",
                str(analyzer_docs_only_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            analyzer_docs_only.returncode == 0,
            "pr-review analyzer should parse docs-only diff",
        )
        analyzer_docs_only_report = parse_json_output(analyzer_docs_only.stdout)
        expect(
            analyzer_docs_only_report.get("recommendation") == "approve",
            "pr-review analyzer should avoid false positives for docs-only changes",
        )
        expect(
            not analyzer_docs_only_report.get("findings"),
            "pr-review analyzer should keep docs-only default output low-noise",
        )

        analyzer_tested_change_diff = tmp / "pr_review_tested_change.diff"
        analyzer_tested_change_diff.write_text(
            """diff --git a/scripts/calc.py b/scripts/calc.py
index 1111111..2222222 100644
--- a/scripts/calc.py
+++ b/scripts/calc.py
@@ -1,0 +1,2 @@
+def calc_total(values):
+    return sum(values)
diff --git a/tests/test_calc.py b/tests/test_calc.py
index 3333333..4444444 100644
--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1,0 +1,2 @@
+def test_calc_total():
+    assert True
""",
            encoding="utf-8",
        )
        analyzer_tested_change = subprocess.run(
            [
                sys.executable,
                str(PR_REVIEW_ANALYZER_SCRIPT),
                "analyze",
                "--diff-file",
                str(analyzer_tested_change_diff),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            analyzer_tested_change.returncode == 0,
            "pr-review analyzer should parse tested source-change diff",
        )
        analyzer_tested_change_report = parse_json_output(analyzer_tested_change.stdout)
        expect(
            "tests"
            not in set(analyzer_tested_change_report.get("missing_evidence", [])),
            "pr-review analyzer should not report missing tests when test files changed",
        )

        release_engine_doctor = subprocess.run(
            [sys.executable, str(RELEASE_TRAIN_ENGINE_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_engine_doctor.returncode == 0,
            "release-train engine doctor should pass when policy contract exists",
        )
        release_engine_doctor_payload = parse_json_output(release_engine_doctor.stdout)
        expect(
            release_engine_doctor_payload.get("result") == "PASS"
            and release_engine_doctor_payload.get("contract_exists") is True,
            "release-train engine doctor should confirm policy contract wiring",
        )

        release_engine_prepare = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_ENGINE_SCRIPT),
                "prepare",
                "--version",
                "0.0.1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_engine_prepare.returncode == 1,
            "release-train prepare should block invalid release preconditions",
        )
        release_engine_prepare_payload = parse_json_output(
            release_engine_prepare.stdout
        )
        expect(
            "changelog_missing_version"
            in set(release_engine_prepare_payload.get("reason_codes", [])),
            "release-train prepare should report missing changelog version evidence",
        )

        release_engine_draft = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_ENGINE_SCRIPT),
                "draft",
                "--head",
                "HEAD",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_engine_draft.returncode == 0,
            "release-train draft should generate release note entries",
        )
        release_engine_draft_payload = parse_json_output(release_engine_draft.stdout)
        expect(
            release_engine_draft_payload.get("result") == "PASS"
            and isinstance(release_engine_draft_payload.get("entries"), list),
            "release-train draft should emit structured release note entries",
        )

        release_command_doctor = subprocess.run(
            [sys.executable, str(RELEASE_TRAIN_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_command_doctor.returncode == 0,
            "release-train command doctor should pass",
        )
        release_command_doctor_payload = parse_json_output(
            release_command_doctor.stdout
        )
        expect(
            release_command_doctor_payload.get("result") == "PASS"
            and release_command_doctor_payload.get("engine_exists") is True
            and release_command_doctor_payload.get("plan_hygiene_pass") is True,
            "release-train command doctor should confirm engine availability",
        )

        release_command_prepare = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "prepare",
                "--version",
                "0.0.1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_command_prepare.returncode == 1,
            "release-train command should block prepare when preconditions fail",
        )
        release_command_prepare_payload = parse_json_output(
            release_command_prepare.stdout
        )
        expect(
            "reason_codes" in release_command_prepare_payload,
            "release-train command prepare should emit reason codes",
        )
        checklist_ids = {
            item.get("id")
            for item in release_command_prepare_payload.get("checklist", [])
            if isinstance(item, dict)
        }
        expect(
            "plan_hygiene" in checklist_ids,
            "release-train prepare should include plan hygiene checklist status",
        )

        rollup_milestone_a = tmp / "rollup_milestone_a.md"
        rollup_milestone_a.write_text(
            """# Milestone A

| Milestone | PR |
| --- | --- |
| A | [#101](https://github.com/org/repo/pull/101) |
| B | [#102](https://github.com/org/repo/pull/102) |
""",
            encoding="utf-8",
        )
        rollup_milestone_b = tmp / "rollup_milestone_b.md"
        rollup_milestone_b.write_text(
            """# Milestone B

| Milestone | PR |
| --- | --- |
| C | [#102](https://github.com/org/repo/pull/102) |
| D | [#103](https://github.com/org/repo/pull/103) |
""",
            encoding="utf-8",
        )
        rollup_output_path = tmp / "release_rollup.md"
        release_rollup_draft = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "rollup",
                "--title",
                "Selftest Rollup",
                "--milestone",
                str(rollup_milestone_a),
                "--milestone",
                str(rollup_milestone_b),
                "--write",
                str(rollup_output_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_rollup_draft.returncode == 0,
            "release-rollup draft should generate deterministic rollup output",
        )
        release_rollup_draft_payload = parse_json_output(release_rollup_draft.stdout)
        expect(
            release_rollup_draft_payload.get("result") == "PASS"
            and release_rollup_draft_payload.get("pr_numbers") == [101, 102, 103]
            and isinstance(release_rollup_draft_payload.get("markdown"), str),
            "release-rollup draft should emit deduped PR list and markdown payload",
        )
        expect(
            isinstance(release_rollup_draft_payload.get("provenance"), dict)
            and release_rollup_draft_payload.get("provenance", {}).get("generated_by")
            == "release_train_command.rollup"
            and "## Provenance"
            in str(release_rollup_draft_payload.get("markdown", "")),
            "release-rollup draft should emit provenance metadata in payload and markdown",
        )
        expect(
            "npm --prefix plugin/gateway-core run lint"
            in str(release_rollup_draft_payload.get("markdown", "")),
            "release-rollup draft should include lint evidence in validation section",
        )
        expect(
            rollup_output_path.exists()
            and isinstance(release_rollup_draft_payload.get("written_path"), str),
            "release-rollup draft should support artifact writing",
        )

        release_rollup_doctor = subprocess.run(
            [sys.executable, str(RELEASE_TRAIN_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_rollup_doctor.returncode == 0,
            "release-rollup doctor should succeed",
        )
        release_rollup_doctor_payload = parse_json_output(release_rollup_doctor.stdout)
        expect(
            release_rollup_doctor_payload.get("result") == "PASS"
            and release_rollup_doctor_payload.get("engine_exists") is True,
            "release-rollup doctor should confirm command availability",
        )

        docs_update_fixture = tmp / "docs_update_fixture"
        fixture_plan_dir = docs_update_fixture / "docs" / "plan"
        fixture_workflow_dir = docs_update_fixture / ".github" / "workflows"
        fixture_pages_dir = docs_update_fixture / "docs" / "pages"
        fixture_plan_dir.mkdir(parents=True, exist_ok=True)
        fixture_workflow_dir.mkdir(parents=True, exist_ok=True)
        fixture_pages_dir.mkdir(parents=True, exist_ok=True)
        tracked_release_index_path = (
            REPO_ROOT / "docs" / "plan" / "v0.4-release-index.md"
        )
        tracked_docs_summary_path = (
            REPO_ROOT / "docs" / "plan" / "docs-automation-summary.md"
        )
        tracked_release_index_before = tracked_release_index_path.read_bytes()
        tracked_docs_summary_before = tracked_docs_summary_path.read_bytes()
        for pattern in (
            "v0.4.*-flow-milestones-changelog.md",
            "release-notes-*-v0-4-*.md",
        ):
            for source in (REPO_ROOT / "docs" / "plan").glob(pattern):
                shutil.copy2(source, fixture_plan_dir / source.name)
        shutil.copy2(
            REPO_ROOT / "docs" / "plan" / "docs-automation-summary.md",
            fixture_plan_dir / "docs-automation-summary.md",
        )
        shutil.copy2(
            REPO_ROOT / ".github" / "workflows" / "docs-automation.yml",
            fixture_workflow_dir / "docs-automation.yml",
        )
        shutil.copy2(
            REPO_ROOT / "docs" / "pages" / "index.html",
            fixture_pages_dir / "index.html",
        )

        release_index_update = subprocess.run(
            [
                sys.executable,
                str(RELEASE_INDEX_UPDATE_SCRIPT),
                "--repo-root",
                str(docs_update_fixture),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_index_update.returncode == 0,
            "release index update helper should regenerate index without errors",
        )
        release_index_text = (
            fixture_plan_dir / "v0.4-release-index.md"
        ).read_text(encoding="utf-8")
        release_index_lines = [
            line
            for line in release_index_text.splitlines()
            if line.startswith("| v0.4.")
        ]
        release_tokens = [line.split("|")[1].strip() for line in release_index_lines]
        latest_release_token = release_tokens[0] if release_tokens else ""
        expect(
            bool(release_tokens)
            and release_tokens == sorted(
                release_tokens, key=lambda v: int(v.split(".")[-1]), reverse=True
            ),
            "the release index should list published versions newest first",
        )
        expect(
            release_index_text.splitlines()
            == tracked_release_index_before.decode("utf-8").splitlines(),
            "release notes and published links changed; run make release-index-update",
        )
        expect(
            "v0.4.20" not in release_tokens
            and "[v0.4.20](release-notes-2026-03-10-v0-4-20.md)" in release_index_text,
            "the untagged v0.4.20 draft should be discoverable but excluded from published releases",
        )
        expect(
            tracked_release_index_path.read_bytes() == tracked_release_index_before,
            "release index fixture generation should not mutate the tracked repository index",
        )

        fixed_docs_generated_at = "2026-07-27T00:00:00Z"
        docs_automation_summary_command = [
            sys.executable,
            str(DOCS_AUTOMATION_SUMMARY_UPDATE_SCRIPT),
            "--repo-root",
            str(docs_update_fixture),
            "--generated-at",
            fixed_docs_generated_at,
        ]
        docs_automation_summary_update = subprocess.run(
            docs_automation_summary_command,
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            docs_automation_summary_update.returncode == 0,
            "docs automation summary updater should regenerate summary without errors",
        )
        docs_automation_summary_text = (
            fixture_plan_dir / "docs-automation-summary.md"
        ).read_text(encoding="utf-8")
        expect(
            bool(latest_release_token)
            and f"latest_indexed_release: {latest_release_token}"
            in docs_automation_summary_text,
            "docs automation summary should include latest indexed release marker",
        )
        expect(
            f"generated_at_utc: {fixed_docs_generated_at}"
            in docs_automation_summary_text
            and "publication_target_coverage:" in docs_automation_summary_text,
            "docs automation summary should honor the fixed generation timestamp and include publication coverage",
        )
        expect(
            "## Remediation Summary" in docs_automation_summary_text
            and "summary_status: ok" in docs_automation_summary_text,
            "docs automation summary should include top-level remediation summary status",
        )
        expect(
            tracked_docs_summary_path.read_bytes() == tracked_docs_summary_before,
            "docs summary fixture generation should not mutate the tracked repository summary",
        )

        docs_automation_summary_repeat = subprocess.run(
            docs_automation_summary_command,
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            docs_automation_summary_repeat.returncode == 0
            and (fixture_plan_dir / "docs-automation-summary.md").read_text(
                encoding="utf-8"
            )
            == docs_automation_summary_text,
            "docs automation summary generation should be byte-identical with a fixed timestamp",
        )

        docs_automation_sync_check = subprocess.run(
            [
                sys.executable,
                str(DOCS_AUTOMATION_SYNC_CHECK_SCRIPT),
                "--repo-root",
                str(docs_update_fixture),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            docs_automation_sync_check.returncode == 0,
            "docs automation sync check should pass when workflow/pages/summary are synchronized",
        )
        docs_automation_sync_payload = parse_json_output(
            docs_automation_sync_check.stdout
        )
        expect(
            isinstance(docs_automation_sync_payload.get("reason_code_map"), dict),
            "docs automation sync check should emit reason-code map metadata",
        )
        expect(
            docs_automation_sync_payload.get("summary_status") == "ok"
            and isinstance(docs_automation_sync_payload.get("reason_groups"), dict),
            "docs automation sync check should emit grouped fail-fast status metadata",
        )

        docs_automation_fixture = tmp / "docs_automation_fixture"
        (docs_automation_fixture / ".github" / "workflows").mkdir(
            parents=True, exist_ok=True
        )
        (docs_automation_fixture / "docs" / "pages").mkdir(parents=True, exist_ok=True)
        (docs_automation_fixture / "docs" / "plan").mkdir(parents=True, exist_ok=True)
        (
            docs_automation_fixture / ".github" / "workflows" / "docs-automation.yml"
        ).write_text(
            """name: Docs Automation
jobs:
  sync-wiki:
    runs-on: ubuntu-latest
""",
            encoding="utf-8",
        )
        (docs_automation_fixture / "docs" / "pages" / "index.html").write_text(
            '<html><body><a href="https://example.com">Placeholder</a></body></html>'
            + "\n",
            encoding="utf-8",
        )
        (
            docs_automation_fixture / "docs" / "plan" / "v0.4-release-index.md"
        ).write_text(
            "| Release | Notes |"
            + "\n"
            + "|---|---|"
            + "\n"
            + "| v0.4.19 | fixture |"
            + "\n",
            encoding="utf-8",
        )
        (
            docs_automation_fixture / "docs" / "plan" / "docs-automation-summary.md"
        ).write_text(
            "# Docs Automation Summary"
            + "\n\n"
            + "- latest_indexed_release: v0.4.18"
            + "\n",
            encoding="utf-8",
        )

        docs_automation_fixture_check = subprocess.run(
            [
                sys.executable,
                str(DOCS_AUTOMATION_SYNC_CHECK_SCRIPT),
                "--repo-root",
                str(docs_automation_fixture),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            docs_automation_fixture_check.returncode == 1,
            "docs automation sync check should fail for intentionally broken fixture inputs",
        )
        docs_automation_fixture_payload = parse_json_output(
            docs_automation_fixture_check.stdout
        )
        expect(
            docs_automation_fixture_payload.get("summary_status") == "action_required"
            and docs_automation_fixture_payload.get("highest_severity") == "high",
            "docs automation sync check should escalate fail-fast status for broken fixture inputs",
        )
        expect(
            isinstance(docs_automation_fixture_payload.get("reason_groups"), dict)
            and {"workflow", "pages", "summary"}.issubset(
                set(docs_automation_fixture_payload.get("reason_groups", {}).keys())
            ),
            "docs automation sync check should group reason codes by workflow, pages, and summary areas",
        )
        expect(
            docs_automation_fixture_payload.get("recommended_next_step")
            == "run: make docs-automation-check",
            "docs automation sync check should recommend the full check command when multiple failures exist",
        )

        docs_automation_fixture_update = subprocess.run(
            [
                sys.executable,
                str(DOCS_AUTOMATION_SUMMARY_UPDATE_SCRIPT),
                "--repo-root",
                str(docs_automation_fixture),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            docs_automation_fixture_update.returncode == 0,
            "docs automation summary updater should render remediation summary for broken fixture inputs",
        )
        docs_automation_fixture_summary = (
            docs_automation_fixture / "docs" / "plan" / "docs-automation-summary.md"
        ).read_text(encoding="utf-8")
        expect(
            "## Remediation Summary" in docs_automation_fixture_summary
            and "summary_status: action_required" in docs_automation_fixture_summary,
            "docs automation summary should render fail-fast remediation summary for broken fixture inputs",
        )
        expect(
            "## Suggested Fixes" in docs_automation_fixture_summary
            and "recommended_next_step: run: make docs-automation-check"
            in docs_automation_fixture_summary,
            "docs automation summary should surface suggested fixes and next-step guidance for broken fixture inputs",
        )

        docs_automation_summary_only_fixture = (
            tmp / "docs_automation_summary_only_fixture"
        )
        (docs_automation_summary_only_fixture / ".github" / "workflows").mkdir(
            parents=True, exist_ok=True
        )
        (docs_automation_summary_only_fixture / "docs" / "pages").mkdir(
            parents=True, exist_ok=True
        )
        (docs_automation_summary_only_fixture / "docs" / "plan").mkdir(
            parents=True, exist_ok=True
        )
        (
            docs_automation_summary_only_fixture
            / ".github"
            / "workflows"
            / "docs-automation.yml"
        ).write_text(
            (REPO_ROOT / ".github" / "workflows" / "docs-automation.yml").read_text(
                encoding="utf-8"
            ),
            encoding="utf-8",
        )
        (
            docs_automation_summary_only_fixture / "docs" / "pages" / "index.html"
        ).write_text(
            (REPO_ROOT / "docs" / "pages" / "index.html").read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        (
            docs_automation_summary_only_fixture
            / "docs"
            / "plan"
            / "v0.4-release-index.md"
        ).write_text(
            (REPO_ROOT / "docs" / "plan" / "v0.4-release-index.md").read_text(
                encoding="utf-8"
            ),
            encoding="utf-8",
        )
        (
            docs_automation_summary_only_fixture
            / "docs"
            / "plan"
            / "docs-automation-summary.md"
        ).write_text(
            "# Docs Automation Summary"
            + "\n\n"
            + "- latest_indexed_release: v0.4.18"
            + "\n",
            encoding="utf-8",
        )
        docs_automation_summary_only_update = subprocess.run(
            [
                sys.executable,
                str(DOCS_AUTOMATION_SUMMARY_UPDATE_SCRIPT),
                "--repo-root",
                str(docs_automation_summary_only_fixture),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            docs_automation_summary_only_update.returncode == 0,
            "docs automation summary updater should repair a summary-only drift fixture in one run",
        )
        docs_automation_summary_only_text = (
            docs_automation_summary_only_fixture
            / "docs"
            / "plan"
            / "docs-automation-summary.md"
        ).read_text(encoding="utf-8")
        expect(
            "summary_status: ok" in docs_automation_summary_only_text
            and "recommended_next_step: none" in docs_automation_summary_only_text,
            "docs automation summary updater should converge summary-only drift to ok status in one run",
        )

        pages_readiness_fixture = tmp / "pages_readiness_fixture"
        (pages_readiness_fixture / ".github" / "workflows").mkdir(
            parents=True, exist_ok=True
        )
        (
            pages_readiness_fixture / ".github" / "workflows" / "docs-automation.yml"
        ).write_text(
            """name: Docs Automation
jobs:
  deploy-pages:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/configure-pages@v6
      - uses: actions/upload-pages-artifact@v5
        with:
          path: docs/pages
      - uses: actions/deploy-pages@v5
""",
            encoding="utf-8",
        )
        pages_readiness_uninitialized = evaluate_pages_readiness(
            repo_root=pages_readiness_fixture,
            repo="owner/repo",
            pages_payload=None,
            fetch_error="gh: Not Found (HTTP 404)",
            fetch_status=404,
        )
        expect(
            pages_readiness_uninitialized.get("result") == "FAIL"
            and "github_pages_site_uninitialized"
            in set(pages_readiness_uninitialized.get("reason_codes", [])),
            "pages readiness check should report an uninitialized site clearly",
        )
        pages_readiness_ready = evaluate_pages_readiness(
            repo_root=pages_readiness_fixture,
            repo="owner/repo",
            pages_payload={
                "html_url": "https://example.github.io/repo/",
                "build_type": "workflow",
            },
            fetch_error=None,
            fetch_status=None,
        )
        expect(
            pages_readiness_ready.get("result") == "PASS"
            and pages_readiness_ready.get("build_type") == "workflow",
            "pages readiness check should pass when workflow publishing is configured",
        )

        release_note_validation_check = subprocess.run(
            [sys.executable, str(RELEASE_NOTE_VALIDATION_CHECK_SCRIPT)],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_note_validation_check.returncode == 0,
            "release note validation checker should pass for repository release-note artifacts",
        )
        release_note_validation_payload = parse_json_output(
            release_note_validation_check.stdout
        )
        expect(
            release_note_validation_payload.get("result") == "PASS"
            and isinstance(
                release_note_validation_payload.get("checked_file_count"), int
            ),
            "release note validation checker should emit structured validation payload",
        )

        quality_fixture = tmp / "quality_release_note.md"
        quality_fixture.write_text(
            """# Release Notes Draft (2026-03-02) - v9.9.9

## Milestone Sources
- docs/plan/v9.9.9-flow-milestones-changelog.md

## Included PRs
- #900

## Validation Evidence
- make validate
- make selftest
- make install-test
- npm --prefix plugin/gateway-core run lint
- pre-commit run --all-files
""",
            encoding="utf-8",
        )
        quality_check = subprocess.run(
            [
                sys.executable,
                str(RELEASE_NOTE_QUALITY_CHECK_SCRIPT),
                "--note",
                str(quality_fixture),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            quality_check.returncode == 0,
            "release note quality checker should execute successfully",
        )
        quality_payload = parse_json_output(quality_check.stdout)
        expect(
            quality_payload.get("average_score") == 100
            and quality_payload.get("below_threshold_count") == 0,
            "release note quality checker should emit deterministic high-score snapshot for complete fixtures",
        )

        quality_fixture_regressed = tmp / "quality_release_note_regressed.md"
        quality_fixture_regressed.write_text(
            """# Release Notes Draft (2026-03-02) - v9.9.10

## Milestone Sources
- docs/plan/v9.9.10-flow-milestones-changelog.md

## Included PRs
- #901

## Validation Evidence
- make validate
""",
            encoding="utf-8",
        )
        quality_regressed = subprocess.run(
            [
                sys.executable,
                str(RELEASE_NOTE_QUALITY_CHECK_SCRIPT),
                "--note",
                str(quality_fixture_regressed),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            quality_regressed.returncode == 0,
            "release note quality checker should still return pass in triage mode",
        )
        quality_regressed_payload = parse_json_output(quality_regressed.stdout)
        expect(
            "release_note_missing_lint_evidence"
            in set(quality_regressed_payload.get("reason_codes", []))
            and quality_regressed_payload.get("average_score") == 80,
            "release note quality checker should emit deterministic regression reason codes and score snapshots",
        )

        active_plan = tmp / "active_plan.md"
        active_plan.write_text(
            """# Active Plan

## Worklog

| UTC | Task | Status | Notes |
|---|---|---|---|
| 2026-02-01T00:00:00Z | E1 complete | done | completed rollout |

## Epics

- [ ] Follow-up task
""",
            encoding="utf-8",
        )
        plan_hygiene_fail = subprocess.run(
            [
                sys.executable,
                str(PLAN_HYGIENE_CHECK_SCRIPT),
                "--plan",
                str(active_plan),
                "--stale-hours",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            plan_hygiene_fail.returncode == 1,
            "plan hygiene checker should fail for stale done rows without evidence links",
        )
        plan_hygiene_fail_payload = parse_json_output(plan_hygiene_fail.stdout)
        expect(
            "plan_hygiene_missing_closure_evidence"
            in set(plan_hygiene_fail_payload.get("reason_codes", [])),
            "plan hygiene checker should emit closure evidence reason code",
        )

        completed_plan = tmp / "completed_plan.md"
        completed_plan.write_text(
            """# Completed Plan

## Worklog

| UTC | Task | Status | Notes |
|---|---|---|---|
| 2026-02-01T00:00:00Z | E1 complete | done | #999 |
""",
            encoding="utf-8",
        )
        plan_hygiene_completed_skip = subprocess.run(
            [
                sys.executable,
                str(PLAN_HYGIENE_CHECK_SCRIPT),
                "--plan",
                str(completed_plan),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            plan_hygiene_completed_skip.returncode == 0,
            "plan hygiene checker should pass completed plans with closure evidence",
        )
        plan_hygiene_completed_skip_payload = parse_json_output(
            plan_hygiene_completed_skip.stdout
        )
        expect(
            plan_hygiene_completed_skip_payload.get("fallback_completed_scan")
            == str(completed_plan.resolve()),
            "plan hygiene checker should fall back to latest completed plan when no active plans exist",
        )

        ignored_plan = tmp / "ignored_plan.md"
        ignored_plan.write_text(
            """# Ignored Plan

## Worklog

| UTC | Task | Status | Notes |
|---|---|---|---|
| 2026-02-01T00:00:00Z | E1 complete | done | missing closure link |

## Epics

- [ ] Follow-up task
""",
            encoding="utf-8",
        )
        plan_hygiene_ignored = subprocess.run(
            [
                sys.executable,
                str(PLAN_HYGIENE_CHECK_SCRIPT),
                "--plan",
                str(ignored_plan),
                "--ignore-plan",
                "*ignored_plan.md",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            plan_hygiene_ignored.returncode == 0,
            "plan hygiene checker should allow ignored plan paths",
        )
        plan_hygiene_ignored_payload = parse_json_output(plan_hygiene_ignored.stdout)
        expect(
            str(ignored_plan.resolve())
            in set(plan_hygiene_ignored_payload.get("ignored_paths", [])),
            "plan hygiene checker should report ignored plan paths",
        )

        wave_plan = tmp / "v9.9-flow-wave-plan.md"
        wave_plan.write_text(
            """# v9.9 Flow Wave Plan

### E1 Reliability

- [x] task

### E2 Throughput

- [x] task
""",
            encoding="utf-8",
        )
        pr_metadata_file = tmp / "wave_prs.json"
        pr_metadata_file.write_text(
            json.dumps(
                [
                    {
                        "number": 900,
                        "title": "Synthetic wave change",
                        "mergedAt": "2026-03-02T00:00:00Z",
                        "url": "https://github.com/example/repo/pull/900",
                        "mergeCommit": {"oid": "abc123def456"},
                    }
                ]
            ),
            encoding="utf-8",
        )
        wave_completion_output = tmp / "v9.9-flow-wave-completion.md"
        wave_completion_generate = subprocess.run(
            [
                sys.executable,
                str(WAVE_COMPLETION_UPDATE_SCRIPT),
                "--wave",
                "v9.9",
                "--plan",
                str(wave_plan),
                "--output",
                str(wave_completion_output),
                "--pr-metadata-file",
                str(pr_metadata_file),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            wave_completion_generate.returncode == 0,
            "wave completion updater should generate completion docs from PR metadata",
        )
        wave_completion_text = wave_completion_output.read_text(encoding="utf-8")
        expect(
            "[#900](https://github.com/example/repo/pull/900)" in wave_completion_text
            and "Synthetic wave change" in wave_completion_text,
            "wave completion updater should include merged PR rows in generated completion docs",
        )

        closure_repo = tmp / "closure_repo"
        (closure_repo / "docs" / "plan").mkdir(parents=True, exist_ok=True)
        closure_plan = closure_repo / "docs" / "plan" / "v9.9-flow-wave-plan.md"
        closure_plan.write_text(
            """# v9.9 Flow Wave Plan

### E1 Reliability

- [x] done

### E2 Throughput

- [x] done
""",
            encoding="utf-8",
        )
        release_doctor_closure = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "doctor",
                "--repo-root",
                str(closure_repo),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_doctor_closure.returncode == 0,
            "release-train doctor should still pass when only closure artifact is recommended",
        )
        release_doctor_closure_payload = parse_json_output(
            release_doctor_closure.stdout
        )
        expect(
            release_doctor_closure_payload.get("wave_closure_recommended") is True
            and "wave_completion_artifact_recommended"
            in set(release_doctor_closure_payload.get("wave_closure_reason_codes", [])),
            "release-train doctor should emit closure-artifact recommendation reason code",
        )

        closure_completion = (
            closure_repo / "docs" / "plan" / "v9.9-flow-wave-completion.md"
        )
        closure_completion.write_text(
            "# v9.9 Flow Wave Completion\n\nLinked plan: docs/plan/v9.9-flow-wave-plan.md\n",
            encoding="utf-8",
        )
        release_doctor_no_recommend = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "doctor",
                "--repo-root",
                str(closure_repo),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_doctor_no_recommend.returncode == 0,
            "release-train doctor should pass when completion artifact exists",
        )
        release_doctor_no_recommend_payload = parse_json_output(
            release_doctor_no_recommend.stdout
        )
        expect(
            release_doctor_no_recommend_payload.get("wave_closure_recommended")
            is False,
            "release-train doctor should clear closure recommendation after completion artifact exists",
        )

        wave_linkage_check_pass = subprocess.run(
            [
                sys.executable,
                str(WAVE_LINKAGE_CHECK_SCRIPT),
                "--repo-root",
                str(closure_repo),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            wave_linkage_check_pass.returncode == 0,
            "wave linkage checker should pass when completed wave and completion doc are linked",
        )

        closure_completion.write_text("# v9.9 Flow Wave Completion\n", encoding="utf-8")
        wave_linkage_check_fail = subprocess.run(
            [
                sys.executable,
                str(WAVE_LINKAGE_CHECK_SCRIPT),
                "--repo-root",
                str(closure_repo),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            wave_linkage_check_fail.returncode == 1,
            "wave linkage checker should fail when completion docs omit plan references",
        )
        wave_linkage_check_fail_payload = parse_json_output(
            wave_linkage_check_fail.stdout
        )
        expect(
            "wave_completion_missing_plan_reference"
            in set(wave_linkage_check_fail_payload.get("reason_codes", [])),
            "wave linkage checker should emit missing plan reference reason code",
        )

        active_a = closure_repo / "docs" / "plan" / "v9.10-flow-wave-plan.md"
        active_a.write_text(
            """# v9.10 Flow Wave Plan

### E1 Reliability

- [ ] ongoing
""",
            encoding="utf-8",
        )
        active_b = closure_repo / "docs" / "plan" / "v9.11-flow-wave-plan.md"
        active_b.write_text(
            """# v9.11 Flow Wave Plan

### E1 Throughput

- [ ] ongoing
""",
            encoding="utf-8",
        )
        wave_linkage_conflict = subprocess.run(
            [
                sys.executable,
                str(WAVE_LINKAGE_CHECK_SCRIPT),
                "--repo-root",
                str(closure_repo),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            wave_linkage_conflict.returncode == 1,
            "wave linkage checker should fail when multiple active wave plans exist",
        )
        wave_linkage_conflict_payload = parse_json_output(wave_linkage_conflict.stdout)
        expect(
            wave_linkage_conflict_payload.get("transition", {}).get("status")
            == "conflict"
            and "wave_multiple_active_plans_detected"
            in set(wave_linkage_conflict_payload.get("reason_codes", [])),
            "wave linkage checker should emit conflict transition metadata for multi-wave edge cases",
        )

        active_a.unlink()
        active_b.unlink()
        handoff_summary = subprocess.run(
            [
                sys.executable,
                str(WAVE_HANDOFF_SUMMARY_SCRIPT),
                "--repo-root",
                str(closure_repo),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            handoff_summary.returncode == 0,
            "wave handoff summary helper should execute successfully",
        )
        handoff_summary_payload = parse_json_output(handoff_summary.stdout)
        expect(
            any(
                isinstance(item, str)
                and item.startswith("scaffold docs/plan/v9.10-flow-wave-plan.md")
                for item in handoff_summary_payload.get("next_actions", [])
            ),
            "wave handoff summary should recommend next-wave scaffold when no active wave remains",
        )

        do_usage = subprocess.run(
            [sys.executable, str(DO_COMMAND_SCRIPT)],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(do_usage.returncode == 2, "do command should require a goal argument")

        ship_missing_version = subprocess.run(
            [sys.executable, str(SHIP_COMMAND_SCRIPT), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_missing_version.returncode == 2,
            "ship command should require explicit version input",
        )

        ship_preflight = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "--version",
                "0.0.1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_preflight.returncode in (0, 1),
            "ship command should execute release preflight deterministically",
        )
        ship_preflight_payload = parse_json_output(ship_preflight.stdout)
        expect(
            ship_preflight_payload.get("reason_code")
            in {"ship_ready", "ship_prepare_blocked"}
            and isinstance(ship_preflight_payload.get("required_evidence"), list),
            "ship command should emit safety-gated reason code and evidence checklist",
        )

        ship_preflight_template = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "--version",
                "0.0.1",
                "--emit-pr-template",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_preflight_template.returncode in (0, 1),
            "ship command should support PR template emission",
        )
        ship_preflight_template_payload = parse_json_output(
            ship_preflight_template.stdout
        )
        expect(
            isinstance(ship_preflight_template_payload.get("pr_template"), dict)
            and isinstance(
                ship_preflight_template_payload.get("pr_template", {}).get(
                    "body_markdown"
                ),
                str,
            ),
            "ship command should emit deterministic PR template scaffolding",
        )

        ship_create_pr_preview = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "create-pr",
                "--version",
                "0.0.1",
                "--reviewer",
                "alice",
                "--reviewer",
                "@bob",
                "--allow-reviewer",
                "alice",
                "--deny-reviewer",
                "bob",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_create_pr_preview.returncode == 1,
            "ship create-pr should require explicit confirmation",
        )
        ship_create_pr_preview_payload = parse_json_output(
            ship_create_pr_preview.stdout
        )
        expect(
            ship_create_pr_preview_payload.get("reason_code")
            in {"confirmation_required", "ship_prepare_blocked"}
            and isinstance(ship_create_pr_preview_payload.get("pr_template"), dict),
            "ship create-pr preview should emit confirmation gate and template",
        )
        expect(
            isinstance(ship_create_pr_preview_payload.get("requested_reviewers"), list)
            and "alice" in ship_create_pr_preview_payload.get("requested_reviewers", [])
            and "bob" in ship_create_pr_preview_payload.get("requested_reviewers", []),
            "ship create-pr preview should include normalized requested reviewers",
        )
        expect(
            ship_create_pr_preview_payload.get("resolved_reviewers") == ["alice"]
            and "bob"
            in ship_create_pr_preview_payload.get("filtered_out_reviewers", []),
            "ship create-pr preview should apply allow/deny reviewer policy filtering",
        )
        expect(
            isinstance(ship_create_pr_preview_payload.get("policy_diagnostics"), dict)
            and ship_create_pr_preview_payload.get("policy_diagnostics", {}).get(
                "status"
            )
            == "pass",
            "ship create-pr preview should include reviewer policy diagnostics",
        )

        delivery_state_path = Path(refactor_env["MY_OPENCODE_DELIVERY_STATE_PATH"])
        delivery_state_path.parent.mkdir(parents=True, exist_ok=True)
        delivery_state_path.write_text(
            json.dumps(
                {
                    "version": 1,
                    "runs": [
                        {
                            "run_id": "dlv-test-001",
                            "issue_id": "issue-900",
                            "workflow_file": "workflows/ship.json",
                            "execute": True,
                            "status": "completed",
                            "claim": {"owner": "coder"},
                            "workflow": {"result": "PASS"},
                            "final_step": "release",
                            "final": {"result": "PASS"},
                            "created_at": "2026-03-13T21:00:00Z",
                        }
                    ],
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

        ship_doctor_with_delivery = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "doctor",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_doctor_with_delivery.returncode == 0,
            "ship doctor should pass when delivery handoff state exists",
        )
        ship_doctor_with_delivery_payload = parse_json_output(
            ship_doctor_with_delivery.stdout
        )
        expect(
            ship_doctor_with_delivery_payload.get("latest_delivery", {}).get("issue_id")
            == "issue-900",
            "ship doctor should surface the latest delivery handoff summary",
        )
        expect(
            isinstance(ship_doctor_with_delivery_payload.get("release_context"), dict),
            "ship doctor should surface release-train draft context when available",
        )

        ship_create_pr_with_delivery = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "create-pr",
                "--version",
                "0.0.1",
                "--issue",
                "issue-900",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_create_pr_with_delivery.returncode == 1,
            "ship create-pr preview should still require confirmation when delivery context is added",
        )
        ship_create_pr_with_delivery_payload = parse_json_output(
            ship_create_pr_with_delivery.stdout
        )
        expect(
            ship_create_pr_with_delivery_payload.get("delivery_summary", {}).get(
                "run_id"
            )
            == "dlv-test-001",
            "ship create-pr preview should include matched delivery summary",
        )
        expect(
            "## Delivery Context"
            in str(
                ship_create_pr_with_delivery_payload.get("pr_template", {}).get(
                    "body_markdown"
                )
            ),
            "ship create-pr preview should inject delivery context into the PR template",
        )
        expect(
            isinstance(
                ship_create_pr_with_delivery_payload.get("release_context"), dict
            )
            and "## Release Context"
            in str(
                ship_create_pr_with_delivery_payload.get("pr_template", {}).get(
                    "body_markdown"
                )
            ),
            "ship create-pr preview should inject release-train draft context into the PR template",
        )

        ship_create_pr_policy_conflict = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "create-pr",
                "--version",
                "0.0.1",
                "--reviewer",
                "alice",
                "--allow-reviewer",
                "alice",
                "--deny-reviewer",
                "alice",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_create_pr_policy_conflict.returncode == 1,
            "ship create-pr should still require confirmation under reviewer policy conflicts",
        )
        ship_create_pr_policy_conflict_payload = parse_json_output(
            ship_create_pr_policy_conflict.stdout
        )
        expect(
            ship_create_pr_policy_conflict_payload.get("policy_diagnostics", {}).get(
                "status"
            )
            == "warn"
            and "reviewer_policy_conflict"
            in set(
                ship_create_pr_policy_conflict_payload.get(
                    "policy_diagnostics", {}
                ).get("reason_codes", [])
            ),
            "ship create-pr should expose deterministic reviewer policy conflict diagnostics",
        )

        ship_doctor = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "doctor",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(ship_doctor.returncode == 0, "ship doctor should pass")
        ship_doctor_payload = parse_json_output(ship_doctor.stdout)
        expect(
            ship_doctor_payload.get("result") == "PASS"
            and ship_doctor_payload.get("command") == "doctor",
            "ship doctor should report pass status",
        )
        expect(
            isinstance(ship_doctor_payload.get("release_train"), dict)
            and isinstance(ship_doctor_payload.get("reviewer_policy"), dict),
            "ship doctor should expose release-train and reviewer-policy diagnostics",
        )

        ship_doctor_conflict_env = refactor_env.copy()
        ship_doctor_conflict_env["MY_OPENCODE_SHIP_REVIEWER_ALLOW"] = "alice"
        ship_doctor_conflict_env["MY_OPENCODE_SHIP_REVIEWER_DENY"] = "alice"
        ship_doctor_conflict = subprocess.run(
            [
                sys.executable,
                str(SHIP_COMMAND_SCRIPT),
                "doctor",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=ship_doctor_conflict_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            ship_doctor_conflict.returncode == 0,
            "ship doctor should stay healthy while surfacing reviewer policy warnings",
        )
        ship_doctor_conflict_payload = parse_json_output(ship_doctor_conflict.stdout)
        expect(
            ship_doctor_conflict_payload.get("reviewer_policy", {}).get("status")
            == "warn"
            and "reviewer_policy_conflict"
            in set(
                ship_doctor_conflict_payload.get("reviewer_policy", {}).get(
                    "reason_codes", []
                )
            ),
            "ship doctor should surface deterministic reviewer policy conflict diagnostics",
        )

        release_repo = tmp / "release_repo"
        release_repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "config", "user.email", "selftest@example.com"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "config", "user.name", "Selftest"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        (release_repo / "Makefile").write_text(
            "validate:\n\t@true\nselftest:\n\t@true\ninstall-test:\n\t@true\n",
            encoding="utf-8",
        )
        (release_repo / "CHANGELOG.md").write_text(
            "## v1.0.0\n\n- baseline release\n\n## v1.1.0\n\n- breaking: incompatible flag removal\n",
            encoding="utf-8",
        )
        subprocess.run(
            ["git", "add", "Makefile", "CHANGELOG.md"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "seed release fixture"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "tag", "v1.0.0"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )

        release_engine_breaking = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_ENGINE_SCRIPT),
                "prepare",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.1.0",
                "--allowed-branch-re",
                ".*",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_engine_breaking.returncode == 1,
            "release-train prepare should block changelog breaking mismatches",
        )
        release_engine_breaking_payload = parse_json_output(
            release_engine_breaking.stdout
        )
        expect(
            "version_mismatch_breaking_change"
            in set(release_engine_breaking_payload.get("reason_codes", [])),
            "release-train prepare should report breaking-change version mismatch",
        )

        (release_repo / "CHANGELOG.md").write_text(
            "## v1.0.10 - candidate\n\n- breaking: different version\n\n"
            "## v1.0.1 - candidate\n\n### Fixed\n\n- patch follow-up\n\n"
            "## v1.0.0\n\n- breaking: previous release\n",
            encoding="utf-8",
        )
        subprocess.run(
            ["git", "add", "CHANGELOG.md"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "prepare patch release changelog"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )

        release_publish_dry_run = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--dry-run",
                "--write-summary",
                str(tmp / "publish-summary-dry-run.json"),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_dry_run.returncode == 0,
            "release-train publish dry-run should pass when preconditions are met",
        )
        release_publish_dry_run_payload = parse_json_output(
            release_publish_dry_run.stdout
        )
        expect(
            release_publish_dry_run_payload.get("result") == "PASS"
            and release_publish_dry_run_payload.get("dry_run") is True,
            "release-train publish dry-run should emit pass payload",
        )
        expect(
            isinstance(release_publish_dry_run_payload.get("summary_path"), str)
            and (tmp / "publish-summary-dry-run.json").exists(),
            "release-train publish should persist dry-run summary when requested",
        )
        expect(
            release_publish_dry_run_payload.get("summary_schema_version") == "1.0"
            and isinstance(
                release_publish_dry_run_payload.get("summary_checksum"), str
            ),
            "release-train publish should expose summary schema and checksum metadata",
        )
        dry_run_summary_payload = json.loads(
            (tmp / "publish-summary-dry-run.json").read_text(encoding="utf-8")
        )
        dry_run_summary_checksum = dry_run_summary_payload.get("summary_checksum")
        dry_run_summary_payload.pop("summary_checksum", None)
        dry_run_recomputed_checksum = sha256(
            json.dumps(dry_run_summary_payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        expect(
            dry_run_summary_payload.get("summary_schema_version") == "1.0"
            and isinstance(dry_run_summary_checksum, str)
            and dry_run_summary_checksum == dry_run_recomputed_checksum
            and release_publish_dry_run_payload.get("summary_checksum")
            == dry_run_summary_checksum,
            "release-train publish dry-run summary should include verifiable schema checksum",
        )
        dry_run_action_matrix = release_publish_dry_run_payload.get("action_matrix")
        expect(
            isinstance(dry_run_action_matrix, list)
            and any(
                entry.get("action") == "create_tag" and entry.get("status") == "skipped"
                for entry in dry_run_action_matrix
                if isinstance(entry, dict)
            )
            and any(
                entry.get("action") == "create_release"
                and entry.get("status") == "skipped"
                for entry in dry_run_action_matrix
                if isinstance(entry, dict)
            ),
            "release-train publish dry-run should expose explicit action matrix when no external actions are selected",
        )

        release_publish_profile_docs_only = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--profile",
                "docs-only",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_profile_docs_only.returncode == 0,
            "release-train publish docs-only profile should produce a valid dry-run plan",
        )
        release_publish_profile_docs_only_payload = parse_json_output(
            release_publish_profile_docs_only.stdout
        )
        docs_only_action_matrix = release_publish_profile_docs_only_payload.get(
            "action_matrix"
        )
        expect(
            release_publish_profile_docs_only_payload.get("publish_profile")
            == "docs-only"
            and isinstance(docs_only_action_matrix, list)
            and any(
                entry.get("action") == "create_tag" and entry.get("status") == "planned"
                for entry in docs_only_action_matrix
                if isinstance(entry, dict)
            )
            and any(
                entry.get("action") == "create_release"
                and entry.get("status") == "skipped"
                for entry in docs_only_action_matrix
                if isinstance(entry, dict)
            ),
            "release-train publish docs-only profile should map to tag-only publish planning",
        )

        release_notes_profile_path = tmp / "release-notes-profile.md"
        release_notes_profile_path.write_text(
            "# Release Notes Profile Fixture\n\n- Runtime release fixture\n",
            encoding="utf-8",
        )
        release_publish_profile_runtime = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--profile",
                "runtime",
                "--notes-file",
                str(release_notes_profile_path),
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_profile_runtime.returncode == 0,
            "release-train publish runtime profile should produce a valid dry-run plan",
        )
        release_publish_profile_runtime_payload = parse_json_output(
            release_publish_profile_runtime.stdout
        )
        runtime_action_matrix = release_publish_profile_runtime_payload.get(
            "action_matrix"
        )
        expect(
            release_publish_profile_runtime_payload.get("publish_profile") == "runtime"
            and isinstance(runtime_action_matrix, list)
            and any(
                entry.get("action") == "create_tag" and entry.get("status") == "planned"
                for entry in runtime_action_matrix
                if isinstance(entry, dict)
            )
            and any(
                entry.get("action") == "create_release"
                and entry.get("status") == "planned"
                for entry in runtime_action_matrix
                if isinstance(entry, dict)
            ),
            "release-train publish runtime profile should map to tag and release planning",
        )

        subprocess.run(
            ["git", "tag", "v1.0.1"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        release_publish_conflicting_tag = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--create-tag",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_conflicting_tag.returncode == 1,
            "release-train publish should fail preflight when tag already exists",
        )
        release_publish_conflicting_tag_payload = parse_json_output(
            release_publish_conflicting_tag.stdout
        )
        expect(
            "publish_tag_already_exists"
            in set(release_publish_conflicting_tag_payload.get("reason_codes", [])),
            "release-train publish should report deterministic reason code for tag conflicts",
        )
        subprocess.run(
            ["git", "tag", "-d", "v1.0.1"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )

        canonical_release_notes_path = (
            release_repo / "docs" / "plan" / "release-notes-2026-03-11-v1-0-1.md"
        )
        canonical_release_notes_path.parent.mkdir(parents=True, exist_ok=True)
        canonical_release_notes_path.write_text(
            "# Release Notes\n\n- Canonical fixture release\n", encoding="utf-8"
        )
        subprocess.run(
            ["git", "add", str(canonical_release_notes_path.relative_to(release_repo))],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "add canonical release notes fixture"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        release_publish_release_auto_notes = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--create-release",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_release_auto_notes.returncode == 1,
            "release-train publish should still require an existing tag when auto-notes resolution succeeds",
        )
        release_publish_release_auto_notes_payload = parse_json_output(
            release_publish_release_auto_notes.stdout
        )
        expect(
            release_publish_release_auto_notes_payload.get("notes_file_resolution")
            == "auto"
            and release_publish_release_auto_notes_payload.get("notes_file")
            == str(canonical_release_notes_path.resolve())
            and "publish_release_tag_missing"
            in set(release_publish_release_auto_notes_payload.get("reason_codes", [])),
            "release-train publish should auto-resolve canonical release notes before tag preflight",
        )

        release_notes_path = release_repo / "release-notes.md"
        release_notes_path.write_text(
            "# Release Notes\n\n- Fixture release\n", encoding="utf-8"
        )
        subprocess.run(
            ["git", "add", "release-notes.md"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "add release notes fixture"],
            capture_output=True,
            text=True,
            check=False,
            cwd=release_repo,
        )
        release_publish_release_missing_tag = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--create-release",
                "--notes-file",
                str(release_notes_path),
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_release_missing_tag.returncode == 1,
            "release-train publish should fail preflight when create-release is requested without an existing tag",
        )
        release_publish_release_missing_tag_payload = parse_json_output(
            release_publish_release_missing_tag.stdout
        )
        expect(
            "publish_release_tag_missing"
            in set(release_publish_release_missing_tag_payload.get("reason_codes", [])),
            "release-train publish should report deterministic reason code when release tag is missing",
        )

        release_publish_release_dry_run = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--create-tag",
                "--create-release",
                "--notes-file",
                str(release_notes_path),
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_release_dry_run.returncode == 0,
            "release-train publish dry-run should accept create-release with notes file",
        )
        release_publish_release_dry_run_payload = parse_json_output(
            release_publish_release_dry_run.stdout
        )
        expect(
            release_publish_release_dry_run_payload.get("publish_stage")
            == "dry_run_plan"
            and isinstance(
                release_publish_release_dry_run_payload.get("publish_plan"), list
            ),
            "release-train publish dry-run should emit publish action plan",
        )
        release_dry_run_action_matrix = release_publish_release_dry_run_payload.get(
            "action_matrix"
        )
        expect(
            isinstance(release_dry_run_action_matrix, list)
            and any(
                entry.get("action") == "create_release"
                and entry.get("status") == "planned"
                for entry in release_dry_run_action_matrix
                if isinstance(entry, dict)
            ),
            "release-train publish dry-run should mark create-release as planned in action matrix",
        )

        release_publish_confirmation = subprocess.run(
            [
                sys.executable,
                str(RELEASE_TRAIN_COMMAND_SCRIPT),
                "publish",
                "--repo-root",
                str(release_repo),
                "--version",
                "1.0.1",
                "--allowed-branch-re",
                ".*",
                "--write-summary",
                str(tmp / "publish-summary-confirmation.json"),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            release_publish_confirmation.returncode == 1,
            "release-train publish should require explicit confirmation when not dry-run",
        )
        release_publish_confirmation_payload = parse_json_output(
            release_publish_confirmation.stdout
        )
        expect(
            "confirmation_required"
            in set(release_publish_confirmation_payload.get("reason_codes", [])),
            "release-train publish should emit confirmation_required reason code",
        )
        expect(
            isinstance(release_publish_confirmation_payload.get("summary_path"), str)
            and (tmp / "publish-summary-confirmation.json").exists(),
            "release-train publish confirmation response should persist summary when requested",
        )
        expect(
            release_publish_confirmation_payload.get("summary_schema_version") == "1.0"
            and isinstance(
                release_publish_confirmation_payload.get("summary_checksum"), str
            ),
            "release-train publish confirmation response should include summary metadata",
        )
        confirmation_summary_payload = json.loads(
            (tmp / "publish-summary-confirmation.json").read_text(encoding="utf-8")
        )
        confirmation_summary_checksum = confirmation_summary_payload.get(
            "summary_checksum"
        )
        confirmation_summary_payload.pop("summary_checksum", None)
        confirmation_recomputed_checksum = sha256(
            json.dumps(confirmation_summary_payload, sort_keys=True).encode("utf-8")
        ).hexdigest()
        expect(
            confirmation_summary_payload.get("summary_schema_version") == "1.0"
            and isinstance(confirmation_summary_checksum, str)
            and confirmation_summary_checksum == confirmation_recomputed_checksum
            and release_publish_confirmation_payload.get("summary_checksum")
            == confirmation_summary_checksum,
            "release-train publish confirmation summary should include verifiable schema checksum",
        )

        hotfix_repo = tmp / "hotfix_repo"
        hotfix_repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_repo,
        )
        subprocess.run(
            ["git", "config", "user.email", "selftest@example.com"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_repo,
        )
        subprocess.run(
            ["git", "config", "user.name", "Selftest"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_repo,
        )
        (hotfix_repo / "README.md").write_text("hotfix fixture\n", encoding="utf-8")
        subprocess.run(
            ["git", "add", "README.md"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_repo,
        )
        subprocess.run(
            ["git", "commit", "-m", "seed hotfix fixture"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_repo,
        )

        (hotfix_repo / "DIRTY.md").write_text("dirty fixture\n", encoding="utf-8")
        hotfix_start_dirty = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "start",
                "--incident-id",
                "INC-DIRTY",
                "--scope",
                "patch",
                "--impact",
                "sev2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_start_dirty.returncode == 1,
            "hotfix runtime start should fail on dirty worktree",
        )
        hotfix_start_dirty_payload = parse_json_output(hotfix_start_dirty.stdout)
        expect(
            "dirty_worktree" in set(hotfix_start_dirty_payload.get("reason_codes", [])),
            "hotfix runtime start should emit dirty_worktree reason code",
        )
        (hotfix_repo / "DIRTY.md").unlink(missing_ok=True)

        hotfix_start = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "start",
                "--incident-id",
                "INC-123",
                "--scope",
                "patch",
                "--impact",
                "sev2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(hotfix_start.returncode == 0, "hotfix runtime start should succeed")
        hotfix_start_payload = parse_json_output(hotfix_start.stdout)
        expect(
            hotfix_start_payload.get("active") is True,
            "hotfix runtime should activate incident mode on start",
        )

        hotfix_checkpoint = subprocess.run(
            [sys.executable, str(HOTFIX_RUNTIME_SCRIPT), "checkpoint", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_checkpoint.returncode == 0,
            "hotfix runtime should create rollback checkpoint",
        )

        hotfix_mark_patch = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "mark-patch",
                "--summary",
                "apply urgent mitigation",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_mark_patch.returncode == 0,
            "hotfix runtime should capture patch timeline event",
        )

        hotfix_validate = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "validate",
                "--target",
                "validate",
                "--result",
                "pass",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_validate.returncode == 0,
            "hotfix runtime should record mandatory validation result",
        )

        hotfix_close_missing_followup = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "close",
                "--outcome",
                "resolved",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_close_missing_followup.returncode == 1,
            "hotfix runtime close should enforce follow-up requirements",
        )
        hotfix_close_missing_followup_payload = parse_json_output(
            hotfix_close_missing_followup.stdout
        )
        expect(
            "followup_issue_required"
            in set(hotfix_close_missing_followup_payload.get("reason_codes", [])),
            "hotfix runtime close should emit followup_issue_required reason code",
        )

        hotfix_close = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "close",
                "--outcome",
                "resolved",
                "--followup-issue",
                "bd-xyz",
                "--deferred-validation-owner",
                "oncall",
                "--deferred-validation-due",
                "2026-02-20",
                "--postmortem-id",
                "pm-123",
                "--risk-ack",
                "accepted for emergency patch",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(hotfix_close.returncode == 0, "hotfix runtime close should succeed")
        hotfix_close_payload = parse_json_output(hotfix_close.stdout)
        expect(
            hotfix_close_payload.get("result") == "PASS",
            "hotfix runtime close should report pass result",
        )

        hotfix_command_status = subprocess.run(
            [sys.executable, str(HOTFIX_COMMAND_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_status.returncode == 0,
            "hotfix command status should pass after runtime close",
        )
        hotfix_command_status_payload = parse_json_output(hotfix_command_status.stdout)
        expect(
            hotfix_command_status_payload.get("incident_id") == "INC-123",
            "hotfix command status should proxy runtime incident id",
        )

        hotfix_command_doctor = subprocess.run(
            [sys.executable, str(HOTFIX_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_doctor.returncode == 0,
            "hotfix command doctor should pass when runtime and policy are present",
        )
        hotfix_command_doctor_payload = parse_json_output(hotfix_command_doctor.stdout)
        expect(
            hotfix_command_doctor_payload.get("result") == "PASS",
            "hotfix command doctor should report pass",
        )
        expect(
            hotfix_command_doctor_payload.get("latest_followup", {}).get(
                "linkage_complete"
            )
            is True,
            "hotfix command doctor should report complete follow-up linkage after close",
        )

        hotfix_command_remind = subprocess.run(
            [sys.executable, str(HOTFIX_COMMAND_SCRIPT), "remind", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_remind.returncode == 0,
            "hotfix command remind should return actionable reminders",
        )
        hotfix_command_remind_payload = parse_json_output(hotfix_command_remind.stdout)
        expect(
            hotfix_command_remind_payload.get("followup_issue") == "bd-xyz",
            "hotfix command remind should surface close metadata",
        )
        expect(
            isinstance(hotfix_command_remind_payload.get("reminders"), list)
            and len(hotfix_command_remind_payload.get("reminders", [])) >= 2,
            "hotfix command remind should emit reminder list",
        )

        hotfix_command_postmortem = subprocess.run(
            [sys.executable, str(HOTFIX_COMMAND_SCRIPT), "postmortem", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_postmortem.returncode == 0,
            "hotfix command postmortem should return template output",
        )
        hotfix_command_postmortem_payload = parse_json_output(
            hotfix_command_postmortem.stdout
        )
        expect(
            hotfix_command_postmortem_payload.get("reason_code")
            == "hotfix_postmortem_template"
            and isinstance(
                hotfix_command_postmortem_payload.get("template_markdown"), str
            ),
            "hotfix command postmortem should emit deterministic template markdown",
        )
        expect(
            "followup_linkage_complete"
            in set(hotfix_command_postmortem_payload.get("reason_codes", []))
            and isinstance(
                hotfix_command_postmortem_payload.get("followup_status_summary"), dict
            )
            and hotfix_command_postmortem_payload.get(
                "followup_status_summary", {}
            ).get("linkage_complete")
            is True,
            "hotfix command postmortem should report complete follow-up linkage summary when closure metadata is present",
        )

        hotfix_command_postmortem_link = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_COMMAND_SCRIPT),
                "postmortem",
                "--link-followup",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_postmortem_link.returncode == 0,
            "hotfix command postmortem should support followup link resolution",
        )
        hotfix_command_postmortem_link_payload = parse_json_output(
            hotfix_command_postmortem_link.stdout
        )
        expect(
            hotfix_command_postmortem_link_payload.get("followup_link_status")
            in {
                "followup_link_resolved",
                "followup_lookup_failed",
                "followup_lookup_invalid_json",
                "followup_lookup_empty",
                "followup_missing",
            },
            "hotfix command postmortem should expose deterministic followup link status",
        )

        hotfix_command_postmortem_open_preview = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_COMMAND_SCRIPT),
                "postmortem",
                "--open-followup",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_postmortem_open_preview.returncode == 0,
            "hotfix command postmortem open-followup preview should succeed",
        )
        hotfix_command_postmortem_open_preview_payload = parse_json_output(
            hotfix_command_postmortem_open_preview.stdout
        )
        expect(
            hotfix_command_postmortem_open_preview_payload.get("open_followup_status")
            == "confirmation_required"
            and isinstance(
                hotfix_command_postmortem_open_preview_payload.get(
                    "followup_preview", {}
                ).get("title"),
                str,
            ),
            "hotfix command postmortem should require explicit confirmation before opening follow-up issue",
        )

        hotfix_postmortem_path = tmp / "hotfix_postmortem.md"
        hotfix_command_postmortem_write = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_COMMAND_SCRIPT),
                "postmortem",
                "--write",
                str(hotfix_postmortem_path),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_postmortem_write.returncode == 0,
            "hotfix command postmortem should support writing artifact output",
        )
        hotfix_command_postmortem_write_payload = parse_json_output(
            hotfix_command_postmortem_write.stdout
        )
        expect(
            isinstance(hotfix_command_postmortem_write_payload.get("written_path"), str)
            and hotfix_postmortem_path.exists(),
            "hotfix command postmortem should report and write artifact path",
        )

        hotfix_unlinked_repo = tmp / "hotfix_unlinked_repo"
        hotfix_unlinked_repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_unlinked_repo,
        )
        subprocess.run(
            ["git", "config", "user.email", "selftest@example.com"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_unlinked_repo,
        )
        subprocess.run(
            ["git", "config", "user.name", "Selftest"],
            capture_output=True,
            text=True,
            check=False,
            cwd=hotfix_unlinked_repo,
        )
        hotfix_unlinked_config = tmp / "hotfix_unlinked_opencode.json"
        hotfix_unlinked_config.write_text("{}\n", encoding="utf-8")
        hotfix_unlinked_env = dict(refactor_env)
        hotfix_unlinked_env["OPENCODE_CONFIG_PATH"] = str(hotfix_unlinked_config)
        hotfix_command_postmortem_unlinked = subprocess.run(
            [sys.executable, str(HOTFIX_COMMAND_SCRIPT), "postmortem", "--json"],
            capture_output=True,
            text=True,
            env=hotfix_unlinked_env,
            check=False,
            cwd=hotfix_unlinked_repo,
        )
        expect(
            hotfix_command_postmortem_unlinked.returncode == 0,
            "hotfix command postmortem should still emit template output when runtime linkage metadata is absent",
        )
        hotfix_command_postmortem_unlinked_payload = parse_json_output(
            hotfix_command_postmortem_unlinked.stdout
        )
        expect(
            "followup_linkage_incomplete"
            in set(hotfix_command_postmortem_unlinked_payload.get("reason_codes", []))
            and isinstance(
                hotfix_command_postmortem_unlinked_payload.get(
                    "followup_status_summary"
                ),
                dict,
            )
            and hotfix_command_postmortem_unlinked_payload.get(
                "followup_status_summary", {}
            ).get("linkage_status")
            == "incomplete",
            "hotfix command postmortem should report incomplete linkage when follow-up metadata is missing",
        )

        hotfix_command_doctor = subprocess.run(
            [sys.executable, str(HOTFIX_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_doctor.returncode == 0,
            "hotfix command doctor should pass when runtime and policy are present",
        )
        hotfix_command_doctor_payload = parse_json_output(hotfix_command_doctor.stdout)
        expect(
            hotfix_command_doctor_payload.get("result") == "PASS",
            "hotfix command doctor should report pass",
        )

        hotfix_command_restart = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_COMMAND_SCRIPT),
                "start",
                "--incident-id",
                "INC-124",
                "--scope",
                "config_only",
                "--impact",
                "sev3",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_restart.returncode == 0,
            "hotfix command start should allow reopening a new incident",
        )

        subprocess.run(
            [sys.executable, str(HOTFIX_RUNTIME_SCRIPT), "checkpoint", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "validate",
                "--target",
                "validate",
                "--result",
                "pass",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )

        hotfix_command_close_missing = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_COMMAND_SCRIPT),
                "close",
                "--outcome",
                "resolved",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_command_close_missing.returncode == 1,
            "hotfix command close should enforce follow-up requirements",
        )
        hotfix_command_close_missing_payload = parse_json_output(
            hotfix_command_close_missing.stdout
        )
        expect(
            "followup_issue_required"
            in set(hotfix_command_close_missing_payload.get("reason_codes", [])),
            "hotfix command close should emit followup_issue_required reason code",
        )

        hotfix_close_missing_postmortem = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "close",
                "--outcome",
                "resolved",
                "--followup-issue",
                "bd-followup",
                "--deferred-validation-owner",
                "incident-lead",
                "--deferred-validation-due",
                "2026-03-01",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_close_missing_postmortem.returncode == 1,
            "hotfix runtime close should require postmortem id and risk ack",
        )
        hotfix_close_missing_postmortem_payload = parse_json_output(
            hotfix_close_missing_postmortem.stdout
        )
        expect(
            "postmortem_id_required"
            in set(hotfix_close_missing_postmortem_payload.get("reason_codes", []))
            and "risk_ack_required"
            in set(hotfix_close_missing_postmortem_payload.get("reason_codes", [])),
            "hotfix runtime close should emit postmortem and risk-ack reason codes",
        )

        hotfix_rollback_start = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "start",
                "--incident-id",
                "INC-ROLLBACK",
                "--scope",
                "rollback",
                "--impact",
                "sev1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_rollback_start.returncode == 0,
            "hotfix runtime should allow rollback incident start",
        )
        subprocess.run(
            [sys.executable, str(HOTFIX_RUNTIME_SCRIPT), "checkpoint", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        hotfix_rollback_patch = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "mark-patch",
                "--summary",
                "rollback to stable commit",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_rollback_patch.returncode == 0,
            "hotfix runtime rollback mark-patch should succeed",
        )
        hotfix_rollback_patch_payload = parse_json_output(hotfix_rollback_patch.stdout)
        expect(
            hotfix_rollback_patch_payload.get("event") == "rollback_applied",
            "hotfix runtime should emit rollback_applied for rollback scope",
        )
        subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "validate",
                "--target",
                "validate",
                "--result",
                "pass",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        hotfix_rollback_close = subprocess.run(
            [
                sys.executable,
                str(HOTFIX_RUNTIME_SCRIPT),
                "close",
                "--outcome",
                "rolled_back",
                "--followup-issue",
                "bd-rollback",
                "--deferred-validation-owner",
                "incident-commander",
                "--deferred-validation-due",
                "2026-03-02",
                "--postmortem-id",
                "pm-rollback-1",
                "--risk-ack",
                "residual rollback risk accepted",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=hotfix_repo,
        )
        expect(
            hotfix_rollback_close.returncode == 0,
            "hotfix runtime rollback close should succeed",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(REFACTOR_LITE_SCRIPT),
                "profile",
                "--scope",
                "scripts/*.py",
                "--dry-run",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 0,
            f"refactor-lite dry-run json failed: {result.stderr}",
        )
        refactor_report = parse_json_output(result.stdout)
        expect(
            refactor_report.get("result") == "PASS", "refactor-lite dry-run should pass"
        )
        expect(
            refactor_report.get("preflight", {}).get("matched_file_count", 0) > 0,
            "refactor-lite should return a non-empty file map",
        )

        refactor_tmp = tmp / "refactor_tmp"
        refactor_tmp.mkdir(parents=True, exist_ok=True)
        (refactor_tmp / "sample.py").write_text(
            'def run_profile():\n    return "profile"\n', encoding="utf-8"
        )
        result = subprocess.run(
            [
                sys.executable,
                str(REFACTOR_LITE_SCRIPT),
                "profile",
                "--scope",
                "*.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=refactor_tmp,
        )
        expect(
            result.returncode == 1, "refactor-lite should fail when hooks cannot run"
        )
        refactor_fail_report = parse_json_output(result.stdout)
        expect(
            refactor_fail_report.get("error_code") == "verification_failed",
            "refactor-lite should report verification_failed when make validate is unavailable",
        )

        result = subprocess.run(
            [sys.executable, str(REFACTOR_LITE_SCRIPT), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            result.returncode == 1,
            "refactor-lite should fail when target argument is missing",
        )
        missing_target_report = parse_json_output(result.stdout)
        expect(
            missing_target_report.get("error_code") == "target_required",
            "refactor-lite should report target_required when target is absent",
        )

        ambiguous_dir = tmp / "refactor_ambiguous"
        ambiguous_dir.mkdir(parents=True, exist_ok=True)
        for idx in range(30):
            (ambiguous_dir / f"file_{idx}.py").write_text(
                'def profile_value():\n    return "profile"\n', encoding="utf-8"
            )

        result = subprocess.run(
            [
                sys.executable,
                str(REFACTOR_LITE_SCRIPT),
                "profile",
                "--json",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=ambiguous_dir,
        )
        expect(
            result.returncode == 1,
            "refactor-lite safe mode should fail for ambiguous broad target",
        )
        ambiguous_report = parse_json_output(result.stdout)
        expect(
            ambiguous_report.get("error_code") == "ambiguous_target",
            "refactor-lite should report ambiguous_target in safe mode",
        )

        result = subprocess.run(
            [
                sys.executable,
                str(REFACTOR_LITE_SCRIPT),
                "profile",
                "--strategy",
                "aggressive",
                "--json",
                "--dry-run",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=ambiguous_dir,
        )
        expect(
            result.returncode == 0,
            "refactor-lite aggressive mode should allow broad target analysis",
        )
        aggressive_report = parse_json_output(result.stdout)
        expect(
            aggressive_report.get("result") == "PASS",
            "refactor-lite aggressive mode should pass dry-run preflight",
        )

        semantic_lsp = evaluate_semantic_capability(
            "rename",
            ["src/example.py"],
            available_binaries={
                "pyright-langserver": True,
                "python3": True,
            },
        )
        expect(
            semantic_lsp.get("result") == "PASS"
            and semantic_lsp.get("adapters", [{}])[0].get("backend") == "lsp",
            "safe-edit adapter should prefer lsp backend for rename when available",
        )

        semantic_extract_blocked = evaluate_semantic_capability(
            "extract",
            ["src/example.py"],
            available_binaries={
                "pyright-langserver": False,
                "python3": False,
            },
            allow_text_fallback=True,
            scope_explicit=True,
        )
        expect(
            semantic_extract_blocked.get("result") == "FAIL"
            and semantic_extract_blocked.get("reason_code")
            == "safe_edit_ast_unavailable",
            "safe-edit adapter should block extract when semantic backends are unavailable",
        )

        semantic_fallback_needs_opt_in = evaluate_semantic_capability(
            "rename",
            ["src/example.py"],
            available_binaries={
                "pyright-langserver": False,
                "python3": False,
            },
            allow_text_fallback=False,
            scope_explicit=True,
        )
        expect(
            semantic_fallback_needs_opt_in.get("result") == "FAIL"
            and semantic_fallback_needs_opt_in.get("reason_code")
            == "safe_edit_fallback_requires_opt_in",
            "safe-edit adapter should require explicit fallback opt-in",
        )

        semantic_fallback_ambiguous = evaluate_semantic_capability(
            "rename",
            ["src/example.py"],
            available_binaries={
                "pyright-langserver": False,
                "python3": False,
            },
            allow_text_fallback=True,
            scope_explicit=True,
            ambiguous_target=True,
        )
        expect(
            semantic_fallback_ambiguous.get("result") == "FAIL"
            and semantic_fallback_ambiguous.get("reason_code")
            == "safe_edit_fallback_blocked_ambiguity",
            "safe-edit adapter should block fallback for ambiguous targets",
        )

        lsp_preflight_ok, lsp_preflight_reason = _preflight_server_capability(
            {"definitionProvider": True}, "goto-definition"
        )
        expect(
            lsp_preflight_ok and not lsp_preflight_reason,
            "lsp preflight should pass when required capability is available",
        )

        lsp_preflight_missing, lsp_missing_reason = _preflight_server_capability(
            {"referencesProvider": True}, "goto-definition"
        )
        expect(
            (not lsp_preflight_missing)
            and lsp_missing_reason == "lsp_capability_missing_definition_provider",
            "lsp preflight should emit capability reason code when definition support is missing",
        )

        lsp_missing_warnings = _command_warnings(lsp_missing_reason, "")
        expect(
            any(
                "definitionProvider" in str(item) or "definition" in str(item)
                for item in lsp_missing_warnings
            ),
            "lsp warnings should guide fallback when definition capability is missing",
        )

        capability_matrix = _capability_matrix(
            {
                "definitionProvider": True,
                "referencesProvider": False,
                "documentSymbolProvider": {"label": "document"},
                "workspaceSymbolProvider": {"label": "workspace"},
            }
        )
        by_capability = {
            str(item.get("capability")): bool(item.get("supported"))
            for item in capability_matrix
        }
        expect(
            by_capability.get("definitionProvider") is True
            and by_capability.get("referencesProvider") is False
            and by_capability.get("documentSymbolProvider") is True
            and by_capability.get("workspaceSymbolProvider") is True,
            "lsp capability matrix should deterministically represent provider support",
        )

        lsp_ops_root = (tmp / "lsp-ops").resolve()
        lsp_ops_root.mkdir(parents=True, exist_ok=True)
        existing_source = lsp_ops_root / "source.py"
        existing_source.write_text("print('x')\n", encoding="utf-8")
        existing_target = lsp_ops_root / "target.py"
        existing_target.write_text("print('y')\n", encoding="utf-8")

        rename_missing_errors = _validate_renamefile_operations(
            lsp_ops_root,
            [
                {
                    "kind": "renamefile",
                    "old_uri": (lsp_ops_root / "missing.py").as_uri(),
                    "new_uri": (lsp_ops_root / "missing-renamed.py").as_uri(),
                }
            ],
        )
        expect(
            any("renamefile source missing" in item for item in rename_missing_errors),
            "lsp rename validation should reject missing rename source files",
        )

        rename_existing_target_errors = _validate_renamefile_operations(
            lsp_ops_root,
            [
                {
                    "kind": "renamefile",
                    "old_uri": existing_source.as_uri(),
                    "new_uri": existing_target.as_uri(),
                }
            ],
        )
        expect(
            any(
                "renamefile target already exists" in item
                for item in rename_existing_target_errors
            ),
            "lsp rename validation should reject rename targets that already exist",
        )

        rename_outside_root_errors = _validate_renamefile_operations(
            lsp_ops_root,
            [
                {
                    "kind": "renamefile",
                    "old_uri": existing_source.as_uri(),
                    "new_uri": tmp.resolve().as_uri(),
                }
            ],
        )
        expect(
            any(
                "renamefile operation points outside repository root" in item
                for item in rename_outside_root_errors
            ),
            "lsp rename validation should reject operations outside repository root",
        )

        createfile_validation_errors = _validate_single_uri_resource_operations(
            lsp_ops_root,
            [{"kind": "createfile", "uri": existing_target.as_uri()}],
            kind="createfile",
        )
        expect(
            any(
                "createfile target already exists" in item
                for item in createfile_validation_errors
            ),
            "lsp resource validation should reject createfile when target already exists",
        )

        deletefile_validation_errors = _validate_single_uri_resource_operations(
            lsp_ops_root,
            [{"kind": "deletefile", "uri": (lsp_ops_root / "ghost.py").as_uri()}],
            kind="deletefile",
        )
        expect(
            any(
                "deletefile target missing" in item
                for item in deletefile_validation_errors
            ),
            "lsp resource validation should reject deletefile when target is missing",
        )

        policy_blockers = _resource_operation_policy_blockers(
            grouped_resource_ops={
                "renamefile": [{"kind": "renamefile"}],
                "createfile": [{"kind": "createfile"}],
                "deletefile": [{"kind": "deletefile"}],
                "other": [],
            },
            renamefile_operations=[{"kind": "renamefile"}],
            blocked_resource_ops=[],
            allow_rename_file_ops=False,
            allow_create_file_ops=False,
            allow_delete_file_ops=False,
            apply_changes=True,
        )
        expect(
            "renamefile operations require --allow-rename-file-ops" in policy_blockers
            and "createfile operations require --allow-create-file-ops"
            in policy_blockers
            and "deletefile operations require --allow-delete-file-ops"
            in policy_blockers
            and "createfile operations are not supported for apply" in policy_blockers
            and "deletefile operations are not supported for apply" in policy_blockers,
            "lsp rename policy should require explicit opt-in and keep create/delete apply blocked",
        )

        lsp_diag_path = lsp_ops_root / "diagnostics.py"
        lsp_diag_path.write_text("print('diagnostics')\n", encoding="utf-8")
        normalized_diagnostics = _normalize_protocol_diagnostics(
            [
                {
                    "range": {"start": {"line": 1, "character": 4}},
                    "severity": 1,
                    "message": "hard failure",
                    "code": "E100",
                    "source": "pyright",
                },
                {
                    "range": {"start": {"line": 2, "character": 1}},
                    "severity": 2,
                    "message": "be careful",
                    "code": "W200",
                    "source": "ruff",
                },
            ],
            lsp_diag_path,
            lsp_ops_root,
        )
        expect(
            len(normalized_diagnostics) == 2
            and normalized_diagnostics[0].get("path") == "diagnostics.py"
            and normalized_diagnostics[0].get("line") == 2
            and normalized_diagnostics[0].get("severity") == "error"
            and normalized_diagnostics[1].get("severity") == "warning",
            "lsp diagnostics normalization should preserve path/position and severity mapping",
        )

        diagnostic_summary = _diagnostic_summary(
            normalized_diagnostics, scanned_files=5
        )
        expect(
            int(diagnostic_summary.get("total", 0)) == 2
            and int(diagnostic_summary.get("scanned_files", 0)) == 5
            and int(diagnostic_summary.get("files_with_diagnostics", 0)) == 1,
            "lsp diagnostics summary should expose total/scanned/files_with_diagnostics counts",
        )
        expect(
            diagnostic_summary.get("severity", {}).get("error") == 1
            and diagnostic_summary.get("severity", {}).get("warning") == 1,
            "lsp diagnostics summary should include deterministic severity counts",
        )
        expect(
            diagnostic_summary.get("sources", {}).get("pyright") == 1
            and diagnostic_summary.get("sources", {}).get("ruff") == 1
            and diagnostic_summary.get("top_codes", [{}])[0].get("code")
            in {"E100", "W200"},
            "lsp diagnostics summary should report source counts and top diagnostic codes",
        )

        code_actions_file_args = _parse_code_actions_args(
            ["--file", "scripts/selftest.py", "--kind", "quickfix", "--json"]
        )
        expect(
            code_actions_file_args
            == (
                "scripts/selftest.py",
                "",
                [],
                "quickfix",
                0,
                False,
                True,
            ),
            "lsp code-actions parser should support file-targeted dry-run args",
        )

        code_actions_symbol_args = _parse_code_actions_args(
            [
                "--symbol",
                "foo",
                "--scope",
                "scripts/*.py",
                "--index",
                "2",
                "--apply",
                "--json",
            ]
        )
        expect(
            code_actions_symbol_args
            == (
                "",
                "foo",
                ["scripts/*.py"],
                "",
                2,
                True,
                True,
            ),
            "lsp code-actions parser should support symbol scope apply args",
        )

        normalized_actions = _normalize_code_actions(
            [
                {
                    "title": "Apply fix",
                    "kind": "quickfix.import",
                    "isPreferred": True,
                    "edit": {"changes": {}},
                },
                {
                    "title": "Refactor rename",
                    "kind": "refactor.rename",
                    "disabled": {"reason": "needs project context"},
                },
            ],
            lsp_diag_path,
            lsp_ops_root,
        )
        expect(
            len(normalized_actions) == 2
            and normalized_actions[0].get("path") == "diagnostics.py"
            and normalized_actions[0].get("is_preferred") is True
            and normalized_actions[0].get("has_edit") is True
            and normalized_actions[1].get("disabled_reason") == "needs project context",
            "lsp code-actions normalization should expose stable dry-run schema fields",
        )

        code_action_summary = _code_action_summary(normalized_actions)
        expect(
            code_action_summary.get("total") == 2
            and code_action_summary.get("editable") == 1
            and code_action_summary.get("disabled") == 1
            and code_action_summary.get("preferred") == 1,
            "lsp code-actions summary should count editable/disabled/preferred actions",
        )
        expect(
            code_action_summary.get("by_kind", {}).get("quickfix.import") == 1
            and code_action_summary.get("by_kind", {}).get("refactor.rename") == 1,
            "lsp code-actions summary should aggregate deterministic kind counts",
        )

        ref_validation_pass = validate_changed_references(
            "def foo():\n    return foo\n",
            "def bar():\n    return bar\n",
            "foo",
            "bar",
        )
        expect(
            ref_validation_pass.get("result") == "PASS"
            and int(ref_validation_pass.get("changed_references", 0)) >= 2,
            "safe-edit adapter should validate changed references for rename paths",
        )

        ref_validation_fail = validate_changed_references(
            "def foo():\n    return foo\n",
            "def bar():\n    return foo\n",
            "foo",
            "bar",
        )
        expect(
            ref_validation_fail.get("result") == "FAIL",
            "safe-edit adapter should fail validation when old references remain",
        )

        safe_edit_status = subprocess.run(
            [sys.executable, str(SAFE_EDIT_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            safe_edit_status.returncode == 0,
            f"safe-edit status should succeed: {safe_edit_status.stderr}",
        )
        safe_edit_status_report = parse_json_output(safe_edit_status.stdout)
        expect(
            isinstance(safe_edit_status_report.get("backend_status"), dict),
            "safe-edit status should report backend availability map",
        )

        safe_edit_plan = subprocess.run(
            [
                sys.executable,
                str(SAFE_EDIT_SCRIPT),
                "plan",
                "--operation",
                "rename",
                "--scope",
                "scripts/*.py",
                "--allow-text-fallback",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            safe_edit_plan.returncode == 0,
            f"safe-edit plan should succeed for scripts scope: {safe_edit_plan.stderr}",
        )
        safe_edit_plan_report = parse_json_output(safe_edit_plan.stdout)
        expect(
            safe_edit_plan_report.get("result") == "PASS"
            and isinstance(safe_edit_plan_report.get("adapters"), list),
            "safe-edit plan should emit adapter decisions for matched files",
        )

        safe_edit_doctor = subprocess.run(
            [sys.executable, str(SAFE_EDIT_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            safe_edit_doctor.returncode == 0,
            f"safe-edit doctor should succeed in test environment: {safe_edit_doctor.stderr}",
        )
        safe_edit_doctor_report = parse_json_output(safe_edit_doctor.stdout)
        expect(
            safe_edit_doctor_report.get("result") == "PASS",
            "safe-edit doctor should report PASS when at least one backend is available",
        )

        cross_language_plan = evaluate_semantic_capability(
            "rename",
            [
                "src/a.py",
                "src/b.ts",
                "src/c.go",
                "src/d.rs",
            ],
            available_binaries={
                "pyright-langserver": True,
                "python3": True,
                "typescript-language-server": True,
                "node": True,
                "gopls": True,
                "go": True,
                "rust-analyzer": True,
                "cargo": True,
            },
        )
        expect(
            cross_language_plan.get("result") == "PASS"
            and len(cross_language_plan.get("adapters", [])) == 4,
            "safe-edit adapter should support deterministic cross-language backend planning",
        )

        expect(
            detect_language("src/a.py") == "python", "safe-edit should detect python"
        )
        expect(
            detect_language("src/a.ts") == "typescript",
            "safe-edit should detect typescript",
        )
        expect(detect_language("src/a.go") == "go", "safe-edit should detect go")
        expect(detect_language("src/a.rs") == "rust", "safe-edit should detect rust")

        for before_text, after_text in (
            (
                "def old_name():\n    return old_name\n",
                "def new_name():\n    return new_name\n",
            ),
            (
                "function old_name() { return old_name }\n",
                "function new_name() { return new_name }\n",
            ),
            (
                "func old_name() { _ = old_name }\n",
                "func new_name() { _ = new_name }\n",
            ),
            (
                "fn old_name() { let _x = old_name; }\n",
                "fn new_name() { let _x = new_name; }\n",
            ),
        ):
            cross_ref = validate_changed_references(
                before_text,
                after_text,
                "old_name",
                "new_name",
            )
            expect(
                cross_ref.get("result") == "PASS",
                "safe-edit changed-reference validation should pass across language samples",
            )

        fallback_scope_block = evaluate_semantic_capability(
            "rename",
            ["src/example.py"],
            available_binaries={
                "pyright-langserver": False,
                "python3": False,
            },
            allow_text_fallback=True,
            scope_explicit=False,
        )
        expect(
            fallback_scope_block.get("result") == "FAIL"
            and fallback_scope_block.get("reason_code")
            == "safe_edit_fallback_blocked_scope",
            "safe-edit fallback should fail when explicit scope is missing",
        )

        fallback_unknown_language = evaluate_semantic_capability(
            "rename",
            ["docs/unknown.txt"],
            available_binaries={
                "pyright-langserver": True,
                "python3": True,
            },
            allow_text_fallback=True,
            scope_explicit=True,
        )
        expect(
            fallback_unknown_language.get("result") == "FAIL"
            and fallback_unknown_language.get("reason_code")
            == "safe_edit_unknown_language",
            "safe-edit adapter should fail deterministically for unsupported file languages",
        )

        hook_plan = resolve_event_plan(
            "PostToolUse",
            [
                HookRegistration("continuation-reminder", "PostToolUse", priority=50),
                HookRegistration("truncate-safety", "PostToolUse", priority=80),
                HookRegistration("error-hints", "PostToolUse", priority=70),
                HookRegistration("stop-audit", "Stop", priority=10),
            ],
            {
                "enabled": True,
                "disabled": ["truncate-safety"],
                "order": ["error-hints", "continuation-reminder"],
            },
        )
        expect(
            [hook.hook_id for hook in hook_plan]
            == ["error-hints", "continuation-reminder"],
            "hook framework should apply deterministic order and disabled list",
        )

        hook_tie_break = resolve_event_plan(
            "PostToolUse",
            [
                HookRegistration("bbb", "PostToolUse", priority=100),
                HookRegistration("aaa", "PostToolUse", priority=100),
            ],
            {"enabled": True},
        )
        expect(
            [hook.hook_id for hook in hook_tie_break] == ["aaa", "bbb"],
            "hook framework should use stable id ordering as deterministic fallback",
        )

        reminder_report = continuation_reminder(
            {"checklist": ["update docs", "", "run tests"]}
        )
        expect(
            reminder_report.get("triggered") is True
            and reminder_report.get("pending_count") == 2,
            "continuation reminder should trigger for unfinished checklist items",
        )

        no_reminder_report = continuation_reminder({"checklist": []})
        expect(
            no_reminder_report.get("triggered") is False,
            "continuation reminder should stay quiet when checklist is empty",
        )

        truncation_report = output_truncation_safety(
            {
                "text": "\n".join(f"line {idx}" for idx in range(300)),
                "max_lines": 120,
                "max_chars": 2_000,
            }
        )
        expect(
            truncation_report.get("truncated") is True,
            "truncate safety should trigger for oversized output",
        )

        git_hint_report = error_recovery_hint(
            {
                "command": "git status",
                "exit_code": 128,
                "stderr": "fatal: not a git repository",
            }
        )
        expect(
            git_hint_report.get("category") == "git_context",
            "error hints should detect git context failures",
        )

        hook_enable = subprocess.run(
            [sys.executable, str(HOOKS_SCRIPT), "enable"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(hook_enable.returncode == 0, "hooks enable should succeed")

        hook_disable_id = subprocess.run(
            [sys.executable, str(HOOKS_SCRIPT), "disable-hook", "error-hints"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(hook_disable_id.returncode == 0, "hooks disable-hook should succeed")

        hook_skipped = subprocess.run(
            [
                sys.executable,
                str(HOOKS_SCRIPT),
                "run",
                "error-hints",
                "--json",
                json.dumps(
                    {
                        "command": "python3 missing.py",
                        "exit_code": 2,
                        "stderr": "No such file or directory",
                    }
                ),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(hook_skipped.returncode == 0, "hooks command run should succeed")
        skipped_report = parse_json_output(hook_skipped.stdout)
        expect(
            skipped_report.get("reason") == "hook_disabled",
            "disabled hook should return hook_disabled skip reason",
        )

        hook_enable_id = subprocess.run(
            [sys.executable, str(HOOKS_SCRIPT), "enable-hook", "error-hints"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(hook_enable_id.returncode == 0, "hooks enable-hook should succeed")

        hook_run = subprocess.run(
            [
                sys.executable,
                str(HOOKS_SCRIPT),
                "run",
                "error-hints",
                "--json",
                json.dumps(
                    {
                        "command": "python3 missing.py",
                        "exit_code": 2,
                        "stderr": "No such file or directory",
                    }
                ),
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(hook_run.returncode == 0, "hooks command run should succeed")
        hook_report = parse_json_output(hook_run.stdout)
        expect(
            hook_report.get("category") == "path_missing",
            "hooks command should return path_missing category",
        )
        expect(hook_audit_path.exists(), "hook audit log should be created")
        audit_lines = [
            line.strip()
            for line in hook_audit_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        expect(len(audit_lines) >= 2, "hook audit log should capture hook events")
        audit_last = json.loads(audit_lines[-1])
        expect(
            "stderr" not in audit_last and "stdout" not in audit_last,
            "hook audit log should not include raw command output",
        )

        hooks_doctor = subprocess.run(
            [sys.executable, str(HOOKS_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(hooks_doctor.returncode == 0, "hooks doctor should pass")
        hooks_doctor_report = parse_json_output(hooks_doctor.stdout)
        expect(
            hooks_doctor_report.get("result") == "PASS",
            "hooks doctor json should report PASS",
        )

        invalid_todo_transition = validate_todo_transition(
            todo_id="todo-1",
            from_state="pending",
            to_state="done",
        )
        expect(
            isinstance(invalid_todo_transition, dict)
            and invalid_todo_transition.get("code") == "missing_bypass_metadata",
            "todo enforcement should require bypass metadata for pending->done transition",
        )

        valid_bypass_transition = validate_todo_transition(
            todo_id="todo-2",
            from_state="pending",
            to_state="done",
            bypass={
                "bypass_reason": "covered by prior migration",
                "bypass_actor": "owner",
                "bypass_at": "2026-02-13T12:05:00Z",
                "bypass_type": "scope_change",
            },
        )
        expect(
            valid_bypass_transition is None,
            "todo enforcement should allow pending->done with valid bypass metadata",
        )

        bypass_event = build_bypass_event(
            todo_id="todo-2",
            from_state="pending",
            to_state="done",
            at="2026-02-13T12:05:00Z",
            actor="owner",
            bypass={
                "bypass_reason": "covered by prior migration",
                "bypass_actor": "owner",
                "bypass_at": "2026-02-13T12:05:00Z",
                "bypass_type": "scope_change",
            },
        )
        expect(
            bypass_event.get("event") == "todo_bypass"
            and bypass_event.get("bypass", {}).get("type") == "scope_change",
            "todo enforcement should emit deterministic bypass audit event payloads",
        )

        todo_set_violations = validate_todo_set(
            [
                {"id": "todo-1", "state": "in_progress"},
                {"id": "todo-2", "state": "in_progress"},
            ]
        )
        expect(
            any(
                v.get("code") == "multiple_in_progress_items"
                for v in todo_set_violations
            ),
            "todo enforcement should detect multiple in-progress items",
        )

        completion_violations = validate_plan_completion(
            [
                {"id": "todo-1", "state": "done"},
                {"id": "todo-2", "state": "pending"},
            ]
        )
        expect(
            any(v.get("code") == "incomplete_todo_set" for v in completion_violations),
            "todo enforcement should block completion when required todos remain pending",
        )

        remediation = remediation_prompts(completion_violations)
        expect(
            len(remediation) >= 1,
            "todo enforcement should emit actionable remediation prompts",
        )

        routing_schema = default_schema()
        schema_problems = validate_schema(routing_schema)
        expect(not schema_problems, "default model routing schema should validate")
        expect(
            routing_schema.get("default_category") == "balanced",
            "default model routing category should be balanced",
        )
        routing_categories = routing_schema.get("categories", {})
        expect(
            isinstance(routing_categories, dict)
            and "balanced" in routing_categories
            and "critical" in routing_categories
            and routing_categories.get("quick", {}).get("model")
            == "openai/gpt-6-luna",
            "model routing schema should define balanced/critical categories and quick Luna profile",
        )
        expect(
            routing_categories.get("balanced", {}).get("model")
            == "openai/gpt-5.6-terra"
            and routing_categories.get("visual", {}).get("model")
            == "openai/gpt-5.6-terra"
            and routing_categories.get("deep", {}).get("model")
            == "openai/gpt-6.1-sol"
            and routing_categories.get("critical", {}).get("model")
            == "openai/gpt-6.1-sol"
            and routing_categories.get("writing", {}).get("model")
            == "openai/gpt-5.6-terra",
            "model routing schema should use current GPT-6 routing tiers for all categories",
        )

        resolved_requested = resolve_category(routing_schema, "deep")
        expect(
            resolved_requested.get("category") == "deep"
            and resolved_requested.get("reason") == "requested_category",
            "model routing should resolve explicit known category",
        )
        expect(
            resolved_requested.get("settings", {}).get("model")
            == "openai/gpt-6.1-sol",
            "deep category should resolve to GPT-6.1 Sol by default",
        )

        resolved_missing = resolve_category(routing_schema, "unknown")
        expect(
            resolved_missing.get("category") == routing_schema.get("default_category")
            and resolved_missing.get("reason") == "fallback_missing_category",
            "model routing should fallback to default when category is missing",
        )

        resolved_unavailable = resolve_category(
            routing_schema,
            "deep",
            available_models={"openai/gpt-6-luna"},
        )
        expect(
            resolved_unavailable.get("category")
            == routing_schema.get("default_category")
            and resolved_unavailable.get("reason") == "fallback_unavailable_model",
            "model routing should fallback when requested model is unavailable",
        )

        resolved_with_precedence = resolve_model_settings(
            schema=routing_schema,
            requested_category="deep",
            user_overrides={"verbosity": "high", "model": "openai/custom-unavailable"},
            system_defaults={
                "model": "openai/gpt-5.6-terra",
                "temperature": 0.3,
                "reasoning": "medium",
                "verbosity": "low",
            },
            available_models={
                "openai/gpt-6-luna",
                "openai/gpt-5.6-terra",
                "openai/gpt-6.1-sol",
            },
        )
        expect(
            resolved_with_precedence.get("settings", {}).get("model")
            == "openai/gpt-6.1-sol",
            "model routing should fallback to available category/system model deterministically",
        )
        expect(
            len(resolved_with_precedence.get("trace", [])) >= 4,
            "model routing should include deterministic fallback trace",
        )
        last_trace = resolved_with_precedence.get("trace", [])[-1]
        expect(
            isinstance(last_trace, dict)
            and last_trace.get("reason") == "fallback_unavailable_model_to_category",
            "model routing fallback reason should be deterministic and explicit",
        )

        model_routing_set = subprocess.run(
            [sys.executable, str(MODEL_ROUTING_SCRIPT), "set-category", "visual"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_set.returncode == 0,
            "model-routing set-category should succeed",
        )
        model_routing_state_path = (
            home / ".config" / "opencode" / "opencode-model-routing.json"
        )
        model_routing_state_path.parent.mkdir(parents=True, exist_ok=True)
        model_routing_state_path.write_text("", encoding="utf-8")
        model_routing_resolve = subprocess.run(
            [
                sys.executable,
                str(MODEL_ROUTING_SCRIPT),
                "resolve",
                "--override-model",
                "openai/nonexistent",
                "--available-models",
                "openai/gpt-6-luna,openai/gpt-5.6-terra,openai/gpt-6.1-sol",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_resolve.returncode != 0,
            "model-routing resolve should fail closed on malformed persisted state",
        )
        expect(
            model_routing_state_path.read_bytes() == b"",
            "model-routing failure should preserve malformed persisted bytes",
        )
        model_routing_state_path.write_text("{}\n", encoding="utf-8")
        model_routing_resolve = subprocess.run(
            [
                sys.executable,
                str(MODEL_ROUTING_SCRIPT),
                "resolve",
                "--override-model",
                "openai/nonexistent",
                "--available-models",
                "openai/gpt-6-luna,openai/gpt-5.6-terra,openai/gpt-6.1-sol",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_resolve.returncode == 0,
            "model-routing resolve should recover from a valid empty object",
        )
        model_routing_report = parse_json_output(model_routing_resolve.stdout)
        expect(
            model_routing_report.get("category") == "balanced"
            and model_routing_report.get("settings", {}).get("model")
            == "openai/gpt-5.6-terra",
            "model-routing resolve should recover from a valid empty object by falling back to defaults and applying model fallback",
        )
        expect(
            isinstance(model_routing_report.get("resolution_trace"), dict),
            "model-routing resolve should emit requested/attempted/selected trace payload",
        )

        model_routing_trace = subprocess.run(
            [sys.executable, str(MODEL_ROUTING_SCRIPT), "trace", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_trace.returncode == 0,
            "model-routing trace should succeed",
        )
        model_routing_trace_report = parse_json_output(model_routing_trace.stdout)
        expect(
            model_routing_trace_report.get("has_trace") is True,
            "model-routing trace should persist latest resolution trace",
        )
        expect(
            model_routing_trace_report.get("trace", {}).get("selected", {}).get("model")
            == "openai/gpt-5.6-terra",
            "model-routing trace should expose selected model from latest resolve",
        )

        read_only_routing_path = home / ".config" / "opencode" / "readonly-model-routing.json"
        if read_only_routing_path.exists():
            read_only_routing_path.unlink()
        read_only_env = dict(refactor_env)
        read_only_env["OPENCODE_MODEL_ROUTING_PATH"] = str(read_only_routing_path)

        model_routing_status_read_only = subprocess.run(
            [sys.executable, str(MODEL_ROUTING_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=read_only_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_status_read_only.returncode == 0,
            "model-routing status should succeed with a fresh read-only state path",
        )
        expect(
            not read_only_routing_path.exists(),
            "model-routing status should not persist state on inspection",
        )
        model_routing_status_read_only_report = parse_json_output(
            model_routing_status_read_only.stdout
        )
        expect(
            model_routing_status_read_only_report.get("active_category"),
            "model-routing status should resolve the default category",
        )

        model_routing_trace_read_only = subprocess.run(
            [sys.executable, str(MODEL_ROUTING_SCRIPT), "trace", "--json"],
            capture_output=True,
            text=True,
            env=read_only_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_trace_read_only.returncode == 0,
            "model-routing trace should succeed with a fresh read-only state path",
        )
        expect(
            not read_only_routing_path.exists(),
            "model-routing trace should not persist state on inspection",
        )

        routing_status = subprocess.run(
            [sys.executable, str(ROUTING_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(routing_status.returncode == 0, "routing status should succeed")
        routing_status_report = parse_json_output(routing_status.stdout)
        expect(
            routing_status_report.get("active_category") == "balanced",
            "routing status should fall back to default category when model routing state is empty or malformed",
        )

        routing_explain = subprocess.run(
            [
                sys.executable,
                str(ROUTING_SCRIPT),
                "explain",
                "--category",
                "deep",
                "--override-model",
                "openai/nonexistent",
                "--available-models",
                "openai/gpt-6-luna,openai/gpt-5.6-terra,openai/gpt-6.1-sol",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(routing_explain.returncode == 0, "routing explain should succeed")
        routing_explain_report = parse_json_output(routing_explain.stdout)
        expect(
            routing_explain_report.get("selected_model") == "openai/gpt-6.1-sol",
            "routing explain should expose selected model",
        )
        expect(
            isinstance(routing_explain_report.get("resolution_trace"), dict),
            "routing explain should include structured resolution trace",
        )
        expect(
            routing_explain_report.get("fallback_reason")
            == "fallback_unavailable_model_to_category",
            "routing explain should report fallback reason for unavailable model scenario",
        )

        routing_explain_no_fallback = subprocess.run(
            [
                sys.executable,
                str(ROUTING_SCRIPT),
                "explain",
                "--category",
                "quick",
                "--available-models",
                "openai/gpt-6-luna,openai/gpt-5.6-terra,openai/gpt-6.1-sol",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            routing_explain_no_fallback.returncode == 0,
            "routing explain should succeed for no-fallback scenario",
        )
        routing_explain_no_fallback_report = parse_json_output(
            routing_explain_no_fallback.stdout
        )
        expect(
            routing_explain_no_fallback_report.get("fallback_reason") == "none",
            "routing explain should report explicit no-fallback reason when first candidate is accepted",
        )

        model_routing_reset = subprocess.run(
            [sys.executable, str(MODEL_ROUTING_SCRIPT), "set-category", "visual"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            model_routing_reset.returncode == 0,
            "model-routing reset to original category should succeed",
        )

        deterministic_trace_a = resolve_model_settings(
            schema=routing_schema,
            requested_category="deep",
            user_overrides={"model": "openai/nonexistent"},
            system_defaults={
                "model": "openai/gpt-5.6-terra",
                "temperature": 0.2,
                "reasoning": "medium",
                "verbosity": "medium",
            },
            available_models={
                "openai/gpt-6-luna",
                "openai/gpt-5.6-terra",
                "openai/gpt-6.1-sol",
            },
        )
        deterministic_trace_b = resolve_model_settings(
            schema=routing_schema,
            requested_category="deep",
            user_overrides={"model": "openai/nonexistent"},
            system_defaults={
                "model": "openai/gpt-5.6-terra",
                "temperature": 0.2,
                "reasoning": "medium",
                "verbosity": "medium",
            },
            available_models={
                "openai/gpt-6-luna",
                "openai/gpt-5.6-terra",
                "openai/gpt-6.1-sol",
            },
        )
        expect(
            deterministic_trace_a.get("resolution_trace")
            == deterministic_trace_b.get("resolution_trace"),
            "model routing resolution trace should remain deterministic for identical inputs",
        )

        plan_path = tmp / "plan_execution_selftest.md"
        plan_path.write_text(
            """---
id: selftest-plan-001
title: Selftest Plan
owner: selftest
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

- [x] 1. Preserve previously completed setup
- [ ] 2. Execute pending task
- [ ] 3. Capture final checkpoint
""",
            encoding="utf-8",
        )

        start_work = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                str(plan_path),
                "--deviation",
                "manual verification note",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(start_work.returncode == 0, "start-work should execute valid plan")
        start_work_report = parse_json_output(start_work.stdout)
        expect(
            start_work_report.get("status") == "completed",
            "start-work should report completed status for fully executed plan",
        )
        expect(
            start_work_report.get("step_counts", {}).get("done") == 3,
            "start-work should complete all plan steps",
        )
        expect(
            start_work_report.get("todo_compliance", {}).get("result") == "PASS",
            "start-work should report PASS todo compliance for valid plan execution",
        )
        expect(
            start_work_report.get("model_routing", {}).get("entrypoint") == "start-work"
            and start_work_report.get("model_routing", {}).get("category") == "deep",
            "start-work should expose entrypoint model routing metadata",
        )
        expect(
            start_work_report.get("deviation_count", 0) >= 2,
            "start-work should capture precompleted and manual deviations",
        )
        expect(
            isinstance(start_work_report.get("budget"), dict)
            and start_work_report.get("budget", {}).get("result")
            in {"PASS", "WARN", "FAIL"},
            "start-work should include budget runtime evaluation payload",
        )

        budget_policy = resolve_budget_policy(
            {"budget_runtime": {"profile": "balanced"}}
        )
        budget_counters = build_budget_state(
            "2026-02-13T00:00:00Z",
            tool_call_count=5,
            token_estimate=100,
            now_ts="2026-02-13T00:00:05Z",
        )
        budget_eval_ok = evaluate_budget(budget_policy, budget_counters)
        expect(
            budget_eval_ok.get("result") == "PASS",
            "budget runtime should stay PASS when counters are below thresholds",
        )
        config_path = Path(str(start_work_report.get("config") or ""))

        invalid_autopilot_objective = validate_objective(
            {
                "goal": "Ship automation objective",
                "done-criteria": "all checks pass",
                "max-budget": "balanced",
            }
        )
        expect(
            invalid_autopilot_objective.get("result") == "FAIL"
            and "scope" in invalid_autopilot_objective.get("missing_fields", []),
            "autopilot objective validation should fail when required scope is missing",
        )

        autopilot_objective = {
            "goal": "Ship E28 objective",
            "scope": "scripts/autopilot_runtime.py, scripts/selftest.py",
            "done-criteria": [
                "define objective orchestration loop",
                "enforce budget and checkpoints",
                "emit progress and next actions",
            ],
            "max-budget": "conservative",
        }
        autopilot_init = initialize_run(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            objective=autopilot_objective,
            actor="selftest",
        )
        expect(
            autopilot_init.get("result") == "PASS"
            and autopilot_init.get("run", {}).get("status") == "draft",
            "autopilot runtime should initialize in draft state with dry-run requirement",
        )
        init_checkpoint_paths = autopilot_init.get("checkpoint", {}).get("paths", {})
        expect(
            Path(str(init_checkpoint_paths.get("latest", ""))).exists()
            and Path(str(init_checkpoint_paths.get("history", ""))).exists(),
            "autopilot initialization should write checkpoint latest/history files",
        )

        autopilot_run = dict(autopilot_init.get("run", {}))
        autopilot_cycle_1 = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=autopilot_run,
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            now_ts="2026-02-13T00:00:01Z",
        )
        expect(
            autopilot_cycle_1.get("result") == "PASS"
            and autopilot_cycle_1.get("run", {})
            .get("progress", {})
            .get("completed_cycles")
            == 1,
            "autopilot execute cycle should progress bounded cycle completion",
        )
        expect(
            isinstance(autopilot_cycle_1.get("run", {}).get("next_actions", []), list)
            and autopilot_cycle_1.get("run", {}).get("next_actions"),
            "autopilot execute cycle should emit actionable next_actions",
        )

        autopilot_promise_objective = {
            "goal": "Ship continuously until promise token is emitted",
            "scope": "scripts/autopilot_runtime.py",
            "max-budget": "balanced",
            "completion-mode": "promise",
            "completion-promise": "DONE",
        }
        autopilot_promise_init = initialize_run(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            objective=autopilot_promise_objective,
            actor="selftest",
        )
        expect(
            autopilot_promise_init.get("result") == "PASS",
            "autopilot should allow promise-mode objective without explicit done-criteria",
        )
        autopilot_promise_cycle = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(autopilot_promise_init.get("run", {})),
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            now_ts="2026-02-13T00:00:01Z",
        )
        expect(
            autopilot_promise_cycle.get("run", {}).get("status") == "running",
            "autopilot promise mode should remain running when completion promise is not signaled",
        )
        autopilot_promise_complete = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(autopilot_promise_cycle.get("run", {})),
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            now_ts="2026-02-13T00:00:02Z",
        )
        expect(
            autopilot_promise_complete.get("run", {}).get("status") == "completed"
            and autopilot_promise_complete.get("run", {}).get("reason_code")
            == "autopilot_completion_promise_detected",
            "autopilot promise mode should complete when completion signal is provided",
        )
        expect(
            isinstance(autopilot_promise_complete.get("run", {}).get("todos"), list)
            and autopilot_promise_complete.get("run", {}).get("todos")
            and autopilot_promise_complete.get("run", {}).get("todos")[0].get("id")
            == "1"
            and autopilot_promise_complete.get("run", {}).get("todos")[0].get("state")
            == "done"
            and autopilot_promise_complete.get("run", {}).get("todos")[0].get("status")
            == "done",
            "autopilot should seed and update todo state from cycle progress",
        )

        autopilot_promise_continuation_pending = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(autopilot_promise_cycle.get("run", {})),
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            assistant_text=(
                "Task complete for now. Best next safe slice: wire explicit failure recovery. "
                "I'm continuing with the next swarm slice now."
            ),
            now_ts="2026-02-13T00:00:02Z",
        )
        expect(
            autopilot_promise_continuation_pending.get("run", {}).get("status")
            == "running"
            and autopilot_promise_continuation_pending.get("run", {}).get("reason_code")
            == "autopilot_continuation_pending",
            "autopilot promise mode should defer completion when assistant text signals immediate continuation",
        )
        expect(
            autopilot_promise_continuation_pending.get("run", {}).get("blockers")
            == ["continuation_pending"]
            and autopilot_promise_continuation_pending.get("run", {}).get(
                "next_actions", []
            )
            == [
                "continue the next actionable slice before finalizing the run",
                "output <promise>DONE</promise> only after continuation cues are cleared",
            ],
            "autopilot promise continuation veto should preserve branch-specific blockers and guidance",
        )

        completion_gate_dir = tmp / "autopilot_completion_gates"
        completion_gate_dir.mkdir(parents=True, exist_ok=True)
        initialize_validation_git_fixture(completion_gate_dir)
        completion_gate_objective = {
            "goal": "Require validation before completion",
            "scope": "scripts/autopilot_runtime.py",
            "done-criteria": "complete objective",
            "required-validation": "test",
            "completion-mode": "promise",
            "completion-promise": "DONE",
            "max-budget": "balanced",
        }
        completion_gate_init = initialize_run(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            objective=completion_gate_objective,
            actor="selftest",
            directory=completion_gate_dir,
        )
        completion_gate_blocked = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(completion_gate_init.get("run", {})),
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            now_ts="2026-02-13T00:00:02Z",
            directory=completion_gate_dir,
        )
        expect(
            completion_gate_blocked.get("run", {}).get("status") == "running"
            and completion_gate_blocked.get("run", {}).get("reason_code")
            == "completion_gates_blocked",
            "autopilot completion gates should block completion when required validation evidence is missing",
        )
        write_test_validation_evidence(completion_gate_dir, categories=("test",))
        completion_gate_complete = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(completion_gate_blocked.get("run", {})),
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            now_ts="2026-02-13T00:00:03Z",
            directory=completion_gate_dir,
        )
        expect(
            completion_gate_complete.get("run", {}).get("status") == "completed"
            and completion_gate_complete.get("run", {})
            .get("completion_gate_status", {})
            .get("result")
            == "PASS",
            "autopilot completion gates should allow completion once required validation evidence exists",
        )

        completion_task_gate_dir = tmp / "autopilot_completion_task_gates"
        completion_task_gate_dir.mkdir(parents=True, exist_ok=True)
        completion_task_gate_objective = {
            "goal": "Require completed task ids before completion",
            "scope": "scripts/autopilot_runtime.py",
            "done_criteria": "finish the only cycle",
            "completion_mode": "objective",
            "completion_gates": {"required_task_ids": ["1"]},
            "max_budget": "balanced",
        }
        completion_task_gate_init = initialize_run(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            objective=completion_task_gate_objective,
            actor="selftest",
            directory=completion_task_gate_dir,
        )
        completion_task_gate_run = dict(completion_task_gate_init.get("run", {}))
        completion_task_gate_cycles = completion_task_gate_run.get("cycles")
        if (
            isinstance(completion_task_gate_cycles, list)
            and completion_task_gate_cycles
        ):
            completion_task_gate_cycles[0]["state"] = "done"
        completion_task_gate_complete = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=completion_task_gate_run,
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            now_ts="2026-02-13T00:00:03Z",
            directory=completion_task_gate_dir,
        )
        expect(
            completion_task_gate_complete.get("run", {}).get("status") == "completed"
            and completion_task_gate_complete.get("run", {})
            .get("completion_gate_status", {})
            .get("result")
            == "PASS",
            "autopilot should satisfy required_task_ids gates from completed cycle/todo state",
        )

        completion_manual_task_gate_run = dict(completion_task_gate_init.get("run", {}))
        completion_manual_task_gate_cycles = completion_manual_task_gate_run.get(
            "cycles"
        )
        if (
            isinstance(completion_manual_task_gate_cycles, list)
            and completion_manual_task_gate_cycles
        ):
            completion_manual_task_gate_cycles[0]["state"] = "done"
        completion_manual_task_gate_run["todos"] = [
            {"id": "manual-done", "state": "done", "priority": "high"}
        ]
        completion_manual_task_gate_run["objective"] = {
            **dict(completion_manual_task_gate_run.get("objective", {})),
            "completion_gates": {"required_task_ids": ["manual-done"]},
        }
        completion_manual_task_gate_complete = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=completion_manual_task_gate_run,
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            now_ts="2026-02-13T00:00:04Z",
            directory=completion_task_gate_dir,
        )
        expect(
            completion_manual_task_gate_complete.get("run", {}).get("status")
            == "completed"
            and completion_manual_task_gate_complete.get("run", {})
            .get("completion_gate_status", {})
            .get("result")
            == "PASS",
            "autopilot should satisfy required_task_ids gates from todo state-only completions",
        )

        objective_continuation_dir = tmp / "autopilot_objective_continuation"
        objective_continuation_dir.mkdir(parents=True, exist_ok=True)
        objective_continuation_objective = {
            "goal": "Complete objective only after final slice",
            "scope": "scripts/autopilot_runtime.py",
            "done_criteria": "finish the only cycle",
            "max_budget": "balanced",
            "completion_mode": "objective",
        }
        objective_continuation_init = initialize_run(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            objective=objective_continuation_objective,
            actor="selftest",
            directory=objective_continuation_dir,
        )
        objective_continuation_run = dict(objective_continuation_init.get("run", {}))
        objective_continuation_cycles = objective_continuation_run.get("cycles")
        if (
            isinstance(objective_continuation_cycles, list)
            and objective_continuation_cycles
        ):
            objective_continuation_cycles[0]["state"] = "done"
        objective_continuation_blocked = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=objective_continuation_run,
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            assistant_text=(
                "Work from this slice is done. Best next safe slice: validate drift checks. "
                "I'll continue directly with that pass."
            ),
            now_ts="2026-02-13T00:00:04Z",
            directory=objective_continuation_dir,
        )
        expect(
            objective_continuation_blocked.get("run", {}).get("status") == "running"
            and objective_continuation_blocked.get("run", {}).get("reason_code")
            == "autopilot_continuation_pending",
            "autopilot objective mode should defer completion when assistant text signals immediate continuation",
        )
        expect(
            objective_continuation_blocked.get("run", {}).get("blockers")
            == ["continuation_pending"]
            and objective_continuation_blocked.get("run", {}).get("next_actions", [])
            == [
                "continue the next actionable slice before finalizing the run",
                "resume autopilot after the assistant no longer signals immediate continuation",
            ],
            "autopilot objective continuation veto should preserve branch-specific blockers and guidance",
        )

        autopilot_todo_blocked = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run={
                **dict(autopilot_promise_cycle.get("run", {})),
                "todos": [
                    {"id": "todo-1", "state": "done"},
                    {"id": "todo-2", "state": "pending"},
                ],
            },
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            now_ts="2026-02-13T00:00:05Z",
        )
        expect(
            autopilot_todo_blocked.get("run", {}).get("status") == "running"
            and autopilot_todo_blocked.get("run", {}).get("reason_code")
            == "incomplete_todo_set",
            "autopilot promise mode should defer completion when required todos remain incomplete",
        )
        expect(
            autopilot_todo_blocked.get("run", {}).get("blockers")
            == ["incomplete_todo_set"]
            and any(
                violation.get("code") == "incomplete_todo_set"
                for violation in autopilot_todo_blocked.get("run", {}).get(
                    "todo_violations", []
                )
                if isinstance(violation, dict)
            ),
            "autopilot todo completion block should surface todo violations deterministically",
        )

        autopilot_multiple_in_progress_blocked = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run={
                **dict(autopilot_promise_cycle.get("run", {})),
                "todos": [
                    {"id": "todo-1", "state": "in_progress"},
                    {"id": "todo-2", "state": "in_progress"},
                ],
            },
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            now_ts="2026-02-13T00:00:06Z",
        )
        expect(
            autopilot_multiple_in_progress_blocked.get("run", {}).get("status")
            == "running"
            and autopilot_multiple_in_progress_blocked.get("run", {}).get("reason_code")
            == "multiple_in_progress_items",
            "autopilot promise mode should defer completion when todo set is non-compliant",
        )

        autopilot_continuation_with_todo_block = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run={
                **dict(autopilot_promise_cycle.get("run", {})),
                "todos": [
                    {
                        "id": "1",
                        "content": "goal",
                        "status": "done",
                        "priority": "high",
                    },
                    {
                        "id": "todo-2",
                        "content": "follow-up",
                        "status": "pending",
                        "priority": "high",
                    },
                ],
            },
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            completion_signal=True,
            assistant_text=(
                "Task complete for now. Best next safe slice: validate release notes. "
                "I'll continue directly with that pass."
            ),
            now_ts="2026-02-13T00:00:07Z",
        )
        expect(
            autopilot_continuation_with_todo_block.get("run", {}).get("reason_code")
            == "autopilot_continuation_pending"
            and autopilot_continuation_with_todo_block.get("run", {}).get("blockers")
            == ["continuation_pending", "incomplete_todo_set"],
            "autopilot continuation veto should retain todo blockers for operator visibility",
        )

        autopilot_promise_wallclock_run = dict(autopilot_promise_cycle.get("run", {}))
        autopilot_promise_wallclock_run["started_at"] = "2026-01-01T00:00:00Z"
        autopilot_promise_wallclock_resume = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=autopilot_promise_wallclock_run,
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["scripts/autopilot_runtime.py"],
            now_ts="2026-02-13T00:00:03Z",
        )
        expect(
            autopilot_promise_wallclock_resume.get("run", {}).get("status")
            != "budget_stopped",
            "autopilot promise mode should use rolling wall-clock anchor and avoid stale-start hard stop",
        )

        autopilot_cycle_scope_stop = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(autopilot_cycle_1.get("run", {})),
            tool_call_increment=1,
            token_increment=50,
            touched_paths=["README.md"],
            now_ts="2026-02-13T00:00:01Z",
        )
        expect(
            autopilot_cycle_scope_stop.get("result") == "FAIL"
            and autopilot_cycle_scope_stop.get("run", {}).get("status")
            == "scope_stopped",
            "autopilot execute cycle should hard-stop on out-of-scope paths",
        )
        expect(
            autopilot_cycle_scope_stop.get("run", {}).get("reason_code")
            == "scope_violation_detected"
            and "README.md"
            in autopilot_cycle_scope_stop.get("run", {}).get("scope_violations", []),
            "autopilot scope stop should preserve deterministic scope violation details",
        )

        autopilot_cycle_budget_stop = execute_cycle(
            config={"budget_runtime": {"profile": "balanced"}},
            write_path=config_path,
            run=dict(autopilot_cycle_1.get("run", {})),
            tool_call_increment=500,
            token_increment=500_000,
            touched_paths=["scripts/autopilot_runtime.py"],
            now_ts="2026-02-13T00:00:02Z",
        )
        expect(
            autopilot_cycle_budget_stop.get("result") == "FAIL"
            and autopilot_cycle_budget_stop.get("run", {}).get("status")
            == "budget_stopped",
            "autopilot execute cycle should hard-stop on budget threshold exceedance",
        )
        expect(
            str(
                autopilot_cycle_budget_stop.get("run", {}).get("reason_code", "")
            ).startswith("budget_"),
            "autopilot budget stop should expose deterministic budget reason codes",
        )

        autopilot_integration_report = integrate_controls(
            run={
                **dict(autopilot_cycle_1.get("run", {})),
                "todos": [
                    {"id": "todo-1", "state": "in_progress"},
                    {"id": "todo-2", "state": "in_progress"},
                ],
            },
            write_path=config_path,
            confidence_score=0.42,
            interruption_class="tool_failure",
        )
        expect(
            autopilot_integration_report.get("control_integrations", {})
            .get("manual_handoff", {})
            .get("mode")
            == "manual"
            and autopilot_integration_report.get("run", {}).get("status") == "paused",
            "autopilot integration should trigger manual handoff when confidence drops",
        )
        expect(
            autopilot_integration_report.get("control_integrations", {})
            .get("todo_controls", {})
            .get("result")
            == "FAIL",
            "autopilot integration should surface todo compliance violations",
        )
        expect(
            isinstance(
                autopilot_integration_report.get("control_integrations", {}).get(
                    "checkpoint_count"
                ),
                int,
            ),
            "autopilot integration should include checkpoint count from checkpoint subsystem",
        )

        autopilot_doctor = subprocess.run(
            [sys.executable, str(AUTOPILOT_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(autopilot_doctor.returncode == 0, "autopilot doctor should succeed")
        autopilot_doctor_report = parse_json_output(autopilot_doctor.stdout)
        expect(
            autopilot_doctor_report.get("result") == "PASS",
            "autopilot doctor should report PASS when required modules exist",
        )
        autopilot_command_start = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "start",
                "--goal",
                "Deliver selftest autopilot flow",
                "--scope",
                "scripts/autopilot_command.py",
                "--done-criteria",
                "verify start output;verify status/report controls",
                "--max-budget",
                "balanced",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_start.returncode == 0,
            "autopilot start should initialize objective runtime",
        )
        autopilot_command_start_report = parse_json_output(
            autopilot_command_start.stdout
        )
        expect(
            autopilot_command_start_report.get("result") == "PASS"
            and autopilot_command_start_report.get("run", {}).get("status") == "draft",
            "autopilot start should persist dry-run-required draft state",
        )
        expect(
            autopilot_command_start_report.get("model_routing", {}).get("entrypoint")
            == "autopilot"
            and autopilot_command_start_report.get("run", {})
            .get("model_routing", {})
            .get("category")
            == "balanced",
            "autopilot start should expose entrypoint model routing metadata",
        )

        autopilot_command_status = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "status",
                "--confidence",
                "0.9",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_status.returncode == 0,
            "autopilot status should return integration payload",
        )
        autopilot_command_status_report = parse_json_output(
            autopilot_command_status.stdout
        )
        expect(
            autopilot_command_status_report.get("result") == "PASS"
            and isinstance(
                autopilot_command_status_report.get("control_integrations", {}), dict
            )
            and autopilot_command_status_report.get("state")
            == autopilot_command_status_report.get("status")
            and isinstance(autopilot_command_status_report.get("objective", {}), dict)
            and isinstance(autopilot_command_status_report.get("budget", {}), dict)
            and isinstance(autopilot_command_status_report.get("progress", {}), dict)
            and isinstance(
                autopilot_command_status_report.get("next_actions", []), list
            )
            and bool(str(autopilot_command_status_report.get("task_graph_path") or "")),
            "autopilot status should expose the contracted top-level state, progress, and task graph fields",
        )
        expect(
            isinstance(autopilot_command_status_report.get("task_graph", {}), dict)
            and isinstance(
                autopilot_command_status_report.get("task_graph", {}).get(
                    "runnable_lanes", []
                ),
                list,
            )
            and isinstance(
                autopilot_command_status_report.get("task_graph", {}).get(
                    "blocked", []
                ),
                list,
            ),
            "autopilot status should expose task graph lanes and blocked details",
        )
        expect(
            autopilot_command_status_report.get("model_routing", {}).get("entrypoint")
            == "autopilot",
            "autopilot status should expose entrypoint model routing metadata",
        )
        infer_repo = tmp / "autopilot_infer_repo"
        infer_repo.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["git", "init", "-b", "main"],
            capture_output=True,
            text=True,
            check=False,
            cwd=infer_repo,
        )
        (infer_repo / "src").mkdir(parents=True, exist_ok=True)
        (infer_repo / "src" / "feature.txt").write_text(
            "tracked change\n", encoding="utf-8"
        )
        (infer_repo / "node_modules" / "pkg").mkdir(parents=True, exist_ok=True)
        (infer_repo / "node_modules" / "pkg" / "index.js").write_text(
            "module.exports = {}\n", encoding="utf-8"
        )
        autopilot_command_go_infer = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "go",
                "--goal",
                "validate inferred path filtering",
                "--scope",
                "**",
                "--max-cycles",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=infer_repo,
        )
        expect(
            autopilot_command_go_infer.returncode == 0,
            "autopilot go should run with inferred touched paths in git workspace",
        )
        autopilot_command_go_infer_report = parse_json_output(
            autopilot_command_go_infer.stdout
        )
        inferred_paths_any = autopilot_command_go_infer_report.get(
            "inferred_touched_paths", []
        )
        inferred_paths = (
            inferred_paths_any if isinstance(inferred_paths_any, list) else []
        )
        expect(
            "src/feature.txt" in inferred_paths,
            "autopilot inferred touched paths should include regular workspace files",
        )
        expect(
            not any("node_modules/" in str(path) for path in inferred_paths),
            "autopilot inferred touched paths should exclude node_modules files",
        )

        autopilot_command_go_placeholder_goal = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "go",
                "--goal",
                "${ARGUMENTS:-continue}",
                "--max-cycles",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=infer_repo,
        )
        expect(
            autopilot_command_go_placeholder_goal.returncode == 0,
            "autopilot go should tolerate template placeholder goal literals",
        )
        autopilot_command_go_placeholder_goal_report = parse_json_output(
            autopilot_command_go_placeholder_goal.stdout
        )
        placeholder_run_any = autopilot_command_go_placeholder_goal_report.get("run")
        placeholder_run = (
            placeholder_run_any if isinstance(placeholder_run_any, dict) else {}
        )
        placeholder_objective_any = placeholder_run.get("objective")
        placeholder_objective = (
            placeholder_objective_any
            if isinstance(placeholder_objective_any, dict)
            else {}
        )
        expect(
            str(placeholder_objective.get("goal") or "")
            == "continue the active user request from current session context until done",
            "autopilot go should normalize placeholder goal literals into inferred default goal",
        )

        autopilot_command_go_missing_goal_value = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "go",
                "--goal",
                "--completion-mode",
                "promise",
                "--max-cycles",
                "1",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=infer_repo,
        )
        expect(
            autopilot_command_go_missing_goal_value.returncode == 0,
            "autopilot go should treat missing --goal value as inferred default",
        )

        autopilot_command_pause = subprocess.run(
            [sys.executable, str(AUTOPILOT_COMMAND_SCRIPT), "pause", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_pause.returncode == 0, "autopilot pause should succeed"
        )
        autopilot_command_pause_report = parse_json_output(
            autopilot_command_pause.stdout
        )
        expect(
            autopilot_command_pause_report.get("status") == "paused",
            "autopilot pause should persist paused status",
        )

        autopilot_command_status_after_pause = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "status",
                "--confidence",
                "0.9",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_status_after_pause.returncode == 0,
            "autopilot status should succeed after pause",
        )
        autopilot_command_status_after_pause_report = parse_json_output(
            autopilot_command_status_after_pause.stdout
        )
        expect(
            autopilot_command_status_after_pause_report.get("state") == "paused",
            "autopilot status should retain paused state after pause transition",
        )

        autopilot_command_resume = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "resume",
                "--confidence",
                "0.9",
                "--tool-calls",
                "1",
                "--token-estimate",
                "50",
                "--touched-paths",
                "scripts/autopilot_command.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_resume.returncode == 0,
            "autopilot resume should execute the next bounded cycle",
        )
        autopilot_command_resume_report = parse_json_output(
            autopilot_command_resume.stdout
        )
        expect(
            autopilot_command_resume_report.get("result") == "PASS"
            and autopilot_command_resume_report.get("run", {})
            .get("progress", {})
            .get("completed_cycles", 0)
            >= 1,
            "autopilot resume should increment cycle progress after resume",
        )
        expect(
            bool(str(autopilot_command_resume_report.get("task_graph_path") or "")),
            "autopilot resume should expose shared task graph path",
        )

        autopilot_command_start_budget = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "start",
                "--goal",
                "Exercise budget hard stop",
                "--scope",
                "scripts/autopilot_command.py",
                "--done-criteria",
                "force budget threshold",
                "--max-budget",
                "conservative",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_start_budget.returncode == 0,
            "autopilot start should initialize budget-stop verification run",
        )

        autopilot_command_resume_budget_stop = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "resume",
                "--confidence",
                "0.9",
                "--tool-calls",
                "999",
                "--token-estimate",
                "999999",
                "--touched-paths",
                "scripts/autopilot_command.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_resume_budget_stop.returncode == 1,
            "autopilot resume should fail when budget hard-stop thresholds are exceeded",
        )
        autopilot_command_resume_budget_stop_report = parse_json_output(
            autopilot_command_resume_budget_stop.stdout
        )
        run_payload = autopilot_command_resume_budget_stop_report.get("run", {})
        expect(
            isinstance(run_payload, dict),
            "autopilot resume budget-stop response should include run payload",
        )

        autopilot_command_report = subprocess.run(
            [sys.executable, str(AUTOPILOT_COMMAND_SCRIPT), "report", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_report.returncode == 0,
            "autopilot report should summarize run progress",
        )
        autopilot_command_report_payload = parse_json_output(
            autopilot_command_report.stdout
        )
        expect(
            autopilot_command_report_payload.get("result") == "PASS"
            and autopilot_command_report_payload.get("state")
            == autopilot_command_report_payload.get("status")
            and isinstance(autopilot_command_report_payload.get("summary", {}), dict)
            and isinstance(autopilot_command_report_payload.get("decisions", {}), dict)
            and isinstance(
                autopilot_command_report_payload.get("recommendations", []), list
            )
            and bool(
                str(autopilot_command_report_payload.get("task_graph_path") or "")
            ),
            "autopilot report should include contracted summary, decision, recommendation, and task graph fields",
        )
        expect(
            isinstance(autopilot_command_report_payload.get("task_graph", {}), dict)
            and isinstance(
                autopilot_command_report_payload.get("task_graph", {}).get(
                    "summary", {}
                ),
                dict,
            ),
            "autopilot report should expose task graph summary snapshot",
        )
        expect(
            autopilot_command_report_payload.get("gateway_loop_state_reason_code") == "loop_state_available",
            "autopilot report should include the local loop state",
        )

        autopilot_command_stop = subprocess.run(
            [
                sys.executable,
                str(AUTOPILOT_COMMAND_SCRIPT),
                "stop",
                "--reason",
                "selftest",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(autopilot_command_stop.returncode == 0, "autopilot stop should succeed")
        autopilot_command_stop_report = parse_json_output(autopilot_command_stop.stdout)
        expect(
            autopilot_command_stop_report.get("status") == "stopped"
            and autopilot_command_stop_report.get("reason_code")
            == "autopilot_stop_requested",
            "autopilot stop should persist deterministic stop state",
        )

        autopilot_command_status_after_stop = subprocess.run(
            [sys.executable, str(AUTOPILOT_COMMAND_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autopilot_command_status_after_stop.returncode == 0,
            "autopilot status should succeed after stop",
        )
        autopilot_command_status_after_stop_report = parse_json_output(
            autopilot_command_status_after_stop.stdout
        )
        expect(
            autopilot_command_status_after_stop_report.get("state") == "stopped",
            "autopilot status should retain stopped state after stop transition",
        )

        forced_budget_config = load_json_file(config_path)
        forced_budget_config["budget_runtime"] = {
            "profile": "conservative",
            "overrides": {
                "wall_clock_seconds": 2,
                "tool_call_count": 2,
                "token_estimate": 10,
            },
        }
        config_path.write_text(
            json.dumps(forced_budget_config, indent=2) + "\n", encoding="utf-8"
        )
        start_work_budget_stop = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), str(plan_path), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            start_work_budget_stop.returncode == 1,
            "start-work should fail when budget hard thresholds are exceeded",
        )
        start_work_budget_stop_report = parse_json_output(start_work_budget_stop.stdout)
        expect(
            start_work_budget_stop_report.get("status") == "budget_stopped"
            and start_work_budget_stop_report.get("budget", {}).get("result") == "FAIL",
            "start-work should report budget_stopped with FAIL budget payload",
        )
        expect(
            str(
                start_work_budget_stop_report.get("budget", {}).get("reason_code", "")
            ).startswith("budget_"),
            "start-work budget stop should expose deterministic budget reason codes",
        )

        restored_config = load_json_file(config_path)
        restored_config.pop("budget_runtime", None)
        config_path.write_text(
            json.dumps(restored_config, indent=2) + "\n", encoding="utf-8"
        )
        start_work_reset = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                str(plan_path),
                "--deviation",
                "manual verification note",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            start_work_reset.returncode == 0,
            "start-work should recover to completed status after clearing forced budget override",
        )

        start_work_status = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(start_work_status.returncode == 0, "start-work status should succeed")
        start_work_status_report = parse_json_output(start_work_status.stdout)
        expect(
            start_work_status_report.get("status") == "completed",
            "start-work status should persist latest run status",
        )
        expect(
            start_work_status_report.get("model_routing", {}).get("entrypoint")
            == "start-work",
            "start-work status should expose entrypoint model routing metadata",
        )

        budget_status = subprocess.run(
            [sys.executable, str(BUDGET_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(budget_status.returncode == 0, "budget status should succeed")
        budget_status_report = parse_json_output(budget_status.stdout)
        expect(
            budget_status_report.get("profile")
            in {"conservative", "balanced", "extended"}
            and isinstance(budget_status_report.get("limits"), dict),
            "budget status should report active profile and limits",
        )

        budget_profile_set = subprocess.run(
            [sys.executable, str(BUDGET_SCRIPT), "profile", "conservative"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            budget_profile_set.returncode == 0,
            "budget profile should update successfully",
        )

        budget_override_set = subprocess.run(
            [
                sys.executable,
                str(BUDGET_SCRIPT),
                "override",
                "--tool-call-count",
                "120",
                "--token-estimate",
                "120000",
                "--reason",
                "selftest",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            budget_override_set.returncode == 0,
            "budget override should accept deterministic positive values",
        )
        budget_override_report = parse_json_output(budget_override_set.stdout)
        expect(
            budget_override_report.get("overrides", {}).get("tool_call_count") == 120
            and budget_override_report.get("override_reason") == "selftest",
            "budget override should persist explicit limits and reason",
        )

        budget_override_invalid = subprocess.run(
            [
                sys.executable,
                str(BUDGET_SCRIPT),
                "override",
                "--tool-call-count",
                "0",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            budget_override_invalid.returncode == 2,
            "budget override should reject non-positive numeric values",
        )
        expect(
            "usage: /budget" in budget_override_invalid.stdout,
            "budget override invalid path should emit usage guidance",
        )

        budget_doctor = subprocess.run(
            [sys.executable, str(BUDGET_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(budget_doctor.returncode == 0, "budget doctor should succeed")
        budget_doctor_report = parse_json_output(budget_doctor.stdout)
        expect(
            budget_doctor_report.get("result") == "PASS",
            "budget doctor should report PASS for valid profile and overrides",
        )

        budget_override_clear = subprocess.run(
            [sys.executable, str(BUDGET_SCRIPT), "override", "--clear", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            budget_override_clear.returncode == 0,
            "budget override clear should remove temporary limits",
        )

        budget_profile_reset = subprocess.run(
            [sys.executable, str(BUDGET_SCRIPT), "profile", "balanced"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            budget_profile_reset.returncode == 0,
            "budget profile should reset to balanced for remaining checks",
        )

        runtime_config_path = Path(str(start_work_report.get("config") or ""))
        runtime_cfg = load_plan_runtime(runtime_config_path)
        runtime_cfg["status"] = "failed"
        runtime_cfg["steps"] = [
            {"ordinal": 1, "state": "done", "idempotent": True},
            {"ordinal": 2, "state": "pending", "idempotent": False},
        ]
        runtime_cfg["resume"] = {
            "enabled": True,
            "attempt_count": 0,
            "max_attempts": 3,
            "trail": [],
        }
        save_plan_runtime(runtime_config_path, runtime_cfg)

        resume_after_seed = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "now",
                "--interruption-class",
                "tool_failure",
                "--approve-step",
                "2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resume_after_seed.returncode == 0,
            "resume now should complete seeded non-idempotent checkpoint when explicitly approved",
        )

        todo_status = subprocess.run(
            [sys.executable, str(TODO_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(todo_status.returncode == 0, "todo status should succeed")
        todo_status_report = parse_json_output(todo_status.stdout)
        expect(
            todo_status_report.get("result") == "PASS",
            "todo status should pass after compliant start-work run",
        )

        todo_enforce = subprocess.run(
            [sys.executable, str(TODO_SCRIPT), "enforce", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(todo_enforce.returncode == 0, "todo enforce should pass")
        todo_enforce_report = parse_json_output(todo_enforce.stdout)
        expect(
            todo_enforce_report.get("result") == "PASS",
            "todo enforce should report PASS for complete todo set",
        )

        start_work_deviations = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), "deviations", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            start_work_deviations.returncode == 0,
            "start-work deviations should succeed",
        )
        start_work_deviation_report = parse_json_output(start_work_deviations.stdout)
        expect(
            start_work_deviation_report.get("count", 0) >= 2,
            "start-work deviations should return captured deviation entries",
        )

        start_work_background = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                str(plan_path),
                "--background",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            start_work_background.returncode == 0,
            "start-work should enqueue background-safe execution",
        )
        start_work_background_report = parse_json_output(start_work_background.stdout)
        expect(
            start_work_background_report.get("status") == "queued"
            and bool(start_work_background_report.get("job_id")),
            "start-work background mode should return queued job id",
        )
        expect(
            start_work_background_report.get("evidence", {}).get("parent_command")
            == "/start-work"
            and start_work_background_report.get("evidence", {}).get(
                "parent_session_id"
            )
            == str(refactor_env.get("OPENCODE_SESSION_ID") or "")
            and bool(
                start_work_background_report.get("evidence", {}).get("task_graph_path")
            ),
            "start-work background mode should expose parent/task-graph evidence links",
        )
        queued_job_id = str(start_work_background_report.get("job_id"))
        bg_read_before_run = subprocess.run(
            [sys.executable, str(BG_MANAGER_SCRIPT), "read", queued_job_id, "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            bg_read_before_run.returncode == 0,
            f"bg read failed: {bg_read_before_run.stderr}",
        )
        bg_read_before_run_payload = parse_json_output(bg_read_before_run.stdout)
        bg_read_evidence = bg_read_before_run_payload.get("evidence", {})
        if not isinstance(bg_read_evidence, dict) or not bg_read_evidence:
            fallback_evidence = bg_read_before_run_payload.get("job", {}).get(
                "evidence", {}
            )
            bg_read_evidence = (
                fallback_evidence if isinstance(fallback_evidence, dict) else {}
            )
        bg_read_labels = bg_read_before_run_payload.get("job", {}).get("labels", [])
        if not isinstance(bg_read_labels, list):
            bg_read_labels = []
        parent_session_value = str(refactor_env.get("OPENCODE_SESSION_ID") or "")
        expect(
            (
                bg_read_evidence.get("parent_command") == "/start-work"
                or "parent_command:/start-work" in bg_read_labels
            )
            and (
                bg_read_evidence.get("parent_session_id") == parent_session_value
                or f"parent_session_id:{parent_session_value}" in bg_read_labels
            )
            and (
                bool(bg_read_evidence.get("task_graph_path"))
                or any(
                    str(label).startswith("task_graph_path:")
                    for label in bg_read_labels
                )
            ),
            "bg read should expose parent/task-graph evidence for queued start-work jobs",
        )
        bg_status_before_run = subprocess.run(
            [sys.executable, str(BG_MANAGER_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            bg_status_before_run.returncode == 0,
            f"bg status failed: {bg_status_before_run.stderr}",
        )
        bg_status_before_run_payload = parse_json_output(bg_status_before_run.stdout)
        status_links = bg_status_before_run_payload.get("evidence_links", {})
        if not isinstance(status_links, dict):
            status_links = {}
        parent_session_ids = status_links.get("parent_session_ids", [])
        if not isinstance(parent_session_ids, list):
            parent_session_ids = []
        task_graph_paths = status_links.get("task_graph_paths", [])
        if not isinstance(task_graph_paths, list):
            task_graph_paths = []
        expect(
            (
                str(refactor_env.get("OPENCODE_SESSION_ID") or "") in parent_session_ids
                or f"parent_session_id:{str(refactor_env.get('OPENCODE_SESSION_ID') or '')}"
                in bg_read_labels
            )
            and (
                bool(task_graph_paths)
                or any(
                    str(label).startswith("task_graph_path:")
                    for label in bg_read_labels
                )
            ),
            "bg status should aggregate parent-session and task-graph evidence links",
        )
        bg_doctor_before_run = subprocess.run(
            [sys.executable, str(BG_MANAGER_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            bg_doctor_before_run.returncode == 0,
            f"bg doctor failed: {bg_doctor_before_run.stderr}",
        )
        bg_doctor_before_run_payload = parse_json_output(bg_doctor_before_run.stdout)
        doctor_links = bg_doctor_before_run_payload.get("evidence_links", {})
        if not isinstance(doctor_links, dict):
            doctor_links = {}
        doctor_parent_session_ids = doctor_links.get("parent_session_ids", [])
        if not isinstance(doctor_parent_session_ids, list):
            doctor_parent_session_ids = []
        doctor_task_graph_paths = doctor_links.get("task_graph_paths", [])
        if not isinstance(doctor_task_graph_paths, list):
            doctor_task_graph_paths = []
        expect(
            (
                str(refactor_env.get("OPENCODE_SESSION_ID") or "")
                in doctor_parent_session_ids
                or f"parent_session_id:{str(refactor_env.get('OPENCODE_SESSION_ID') or '')}"
                in bg_read_labels
            )
            and (
                bool(doctor_task_graph_paths)
                or any(
                    str(label).startswith("task_graph_path:")
                    for label in bg_read_labels
                )
            ),
            "bg doctor should aggregate parent-session and task-graph evidence links",
        )

        bg_run_plan = subprocess.run(
            [
                sys.executable,
                str(BG_MANAGER_SCRIPT),
                "run",
                "--id",
                queued_job_id,
                "--max-jobs",
                "1",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            bg_run_plan.returncode == 0,
            "bg run should execute queued start-work job successfully",
        )

        digest_plan_path = home / ".config" / "opencode" / "digests" / "plan-run.json"
        digest_plan_env = refactor_env.copy()
        digest_plan_env["MY_OPENCODE_DIGEST_PATH"] = str(digest_plan_path)
        digest_after_plan = subprocess.run(
            [sys.executable, str(DIGEST_SCRIPT), "run", "--reason", "manual"],
            capture_output=True,
            text=True,
            env=digest_plan_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            digest_after_plan.returncode == 0,
            "digest run should succeed after start-work execution",
        )
        digest_after_plan_payload = load_json_file(digest_plan_path)
        plan_digest_block = digest_after_plan_payload.get("plan_execution", {})
        expect(
            isinstance(plan_digest_block, dict)
            and plan_digest_block.get("status") == "completed",
            "digest should include completed plan execution recap",
        )
        resume_hints_block = plan_digest_block.get("resume_hints", {})
        expect(
            isinstance(resume_hints_block, dict)
            and resume_hints_block.get("reason_code") == "resume_allowed",
            "digest plan execution recap should include resume hint diagnostics",
        )
        expect(
            plan_digest_block.get("plan_id") == "selftest-plan-001",
            "digest plan execution recap should include plan id",
        )

        invalid_plan_path = tmp / "invalid_plan_execution_selftest.md"
        invalid_plan_path.write_text(
            """---
id: invalid-plan-001
title: Invalid Plan
owner: selftest
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

- [ ] validate command wiring without ordinal
""",
            encoding="utf-8",
        )
        invalid_start_work = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), str(invalid_plan_path), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            invalid_start_work.returncode == 1,
            "start-work should fail invalid plan artifacts",
        )
        invalid_start_work_report = parse_json_output(invalid_start_work.stdout)
        expect(
            invalid_start_work_report.get("code") == "validation_failed",
            "start-work should report validation_failed for invalid plan format",
        )

        contract_missing_plan = tmp / "contract_missing_sections_plan.md"
        contract_missing_plan.write_text(
            """---
id: contract-missing-plan
title: Contract Missing Plan
owner: selftest
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

## Objective

Validate plan run command.

- [ ] 1. Execute plan contract checks
""",
            encoding="utf-8",
        )
        plan_run_missing_contract = subprocess.run(
            [
                sys.executable,
                str(PLAN_SCRIPT),
                "run",
                str(contract_missing_plan),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            plan_run_missing_contract.returncode == 1,
            "plan run should fail when required contract sections are missing",
        )
        plan_run_missing_contract_report = parse_json_output(
            plan_run_missing_contract.stdout
        )
        expect(
            plan_run_missing_contract_report.get("reason_code")
            == "plan_contract_missing_sections"
            and isinstance(
                plan_run_missing_contract_report.get("missing_sections"), list
            ),
            "plan run should emit deterministic contract-missing reason code and section list",
        )

        contract_valid_plan = tmp / "contract_valid_plan.md"
        contract_valid_plan.write_text(
            """---
id: contract-valid-plan
title: Contract Valid Plan
owner: selftest
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

## Objective

Validate that `/plan run` delegates to deterministic plan runtime.

## Scope

- command wrapper checks
- runtime delegation

## Acceptance Criteria

- contract headings are present
- runtime execution completes

## Stop Conditions

- validation failure blocks run

- [ ] 1. Run contract plan
""",
            encoding="utf-8",
        )
        plan_run_valid = subprocess.run(
            [
                sys.executable,
                str(PLAN_SCRIPT),
                "run",
                str(contract_valid_plan),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            plan_run_valid.returncode == 0,
            "plan run should succeed for valid contract plan",
        )
        plan_run_valid_report = parse_json_output(plan_run_valid.stdout)
        expect(
            plan_run_valid_report.get("result") == "PASS"
            and plan_run_valid_report.get("status") in {"in_progress", "completed"},
            "plan run should delegate to start-work and return runtime status payload",
        )

        plan_status = subprocess.run(
            [sys.executable, str(PLAN_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(plan_status.returncode == 0, "plan status should succeed")
        plan_status_report = parse_json_output(plan_status.stdout)
        expect(
            plan_status_report.get("result") == "PASS"
            and isinstance(plan_status_report.get("plan"), dict),
            "plan status should proxy runtime status output",
        )

        plan_doctor = subprocess.run(
            [sys.executable, str(PLAN_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(plan_doctor.returncode == 0, "plan doctor should succeed")
        plan_doctor_report = parse_json_output(plan_doctor.stdout)
        expect(
            plan_doctor_report.get("result") == "PASS"
            and isinstance(plan_doctor_report.get("required_contract_sections"), list),
            "plan doctor should report required contract sections",
        )

        malformed_frontmatter_plan = tmp / "invalid_frontmatter_plan.md"
        malformed_frontmatter_plan.write_text(
            """# Plan

- [ ] 1. Missing metadata should fail
""",
            encoding="utf-8",
        )
        malformed_start_work = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                str(malformed_frontmatter_plan),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            malformed_start_work.returncode == 1,
            "start-work should fail when frontmatter is missing",
        )
        malformed_start_work_report = parse_json_output(malformed_start_work.stdout)
        expect(
            malformed_start_work_report.get("code") == "validation_failed",
            "start-work should return validation_failed for missing frontmatter",
        )

        out_of_order_plan = tmp / "invalid_out_of_order_plan.md"
        out_of_order_plan.write_text(
            """---
id: out-of-order-plan
title: Out Of Order Plan
owner: selftest
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

- [ ] 2. Second task appears first
- [ ] 1. First task appears second
""",
            encoding="utf-8",
        )
        out_of_order_start_work = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), str(out_of_order_plan), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            out_of_order_start_work.returncode == 1,
            "start-work should fail out-of-order step ordinals",
        )
        out_of_order_report = parse_json_output(out_of_order_start_work.stdout)
        expect(
            any(
                violation.get("code") == "out_of_order_ordinals"
                for violation in out_of_order_report.get("violations", [])
                if isinstance(violation, dict)
            ),
            "start-work should surface out_of_order_ordinals violation",
        )

        completion_gate_plan_dir = tmp / "start_work_completion_gates"
        completion_gate_plan_dir.mkdir(parents=True, exist_ok=True)
        completion_gate_plan = completion_gate_plan_dir / "plan.md"
        completion_gate_plan.write_text(
            "---\n"
            "id: gate-plan\n"
            "title: Gate Plan\n"
            "owner: orchestrator\n"
            "created_at: 2026-02-13T00:00:00Z\n"
            "version: 1\n"
            "completion_validation: test\n"
            "---\n\n"
            "- [ ] 1. finish gated plan\n",
            encoding="utf-8",
        )
        initialize_validation_git_fixture(completion_gate_plan_dir)
        start_work_gate_fail = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                str(completion_gate_plan),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=completion_gate_plan_dir,
        )
        expect(
            start_work_gate_fail.returncode == 1,
            "start-work should fail when required completion-gate validation evidence is missing",
        )
        start_work_gate_fail_report = parse_json_output(start_work_gate_fail.stdout)
        expect(
            any(
                violation.get("code") == "completion_gates_blocked"
                for violation in start_work_gate_fail_report.get(
                    "todo_compliance", {}
                ).get("violations", [])
                if isinstance(violation, dict)
            ),
            "start-work should surface deterministic completion-gate blocked violations",
        )
        write_test_validation_evidence(
            completion_gate_plan_dir, categories=("test",)
        )
        start_work_gate_pass = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                str(completion_gate_plan),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=completion_gate_plan_dir,
        )
        expect(
            start_work_gate_pass.returncode == 0,
            "start-work should pass once required completion-gate validation evidence exists",
        )

        runtime_config_path = Path(str(start_work_report.get("config") or ""))
        expect(
            runtime_config_path.exists(),
            "start-work should report writable config path",
        )
        runtime_cfg = load_plan_runtime(runtime_config_path)
        runtime_cfg["status"] = "in_progress"
        runtime_cfg["steps"] = [
            {"ordinal": 1, "state": "in_progress"},
            {"ordinal": 2, "state": "in_progress"},
        ]
        save_plan_runtime(runtime_config_path, runtime_cfg)

        start_work_doctor_fail = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            start_work_doctor_fail.returncode == 1,
            "start-work doctor should fail invalid in-progress step recovery state",
        )
        start_work_doctor_fail_report = parse_json_output(start_work_doctor_fail.stdout)
        expect(
            start_work_doctor_fail_report.get("result") == "FAIL",
            "start-work doctor should report FAIL for invalid recovery state",
        )

        todo_enforce_fail = subprocess.run(
            [sys.executable, str(TODO_SCRIPT), "enforce", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            todo_enforce_fail.returncode == 1,
            "todo enforce should fail for invalid runtime todo state",
        )
        todo_enforce_fail_report = parse_json_output(todo_enforce_fail.stdout)
        expect(
            any(
                violation.get("code")
                in ("multiple_in_progress_items", "incomplete_todo_set")
                for violation in todo_enforce_fail_report.get("violations", [])
                if isinstance(violation, dict)
            ),
            "todo enforce should surface compliance violations with deterministic codes",
        )

        start_work_recover = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), str(plan_path), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            start_work_recover.returncode == 0,
            "start-work should recover by re-running valid plan after invalid runtime state",
        )

        resume_runtime = {
            "status": "failed",
            "steps": [
                {
                    "ordinal": 1,
                    "state": "done",
                    "idempotent": True,
                },
                {
                    "ordinal": 2,
                    "state": "pending",
                    "idempotent": False,
                },
            ],
            "resume": {
                "attempt_count": 0,
                "max_attempts": 3,
                "trail": [],
            },
        }
        resume_eval_blocked = evaluate_resume_eligibility(
            resume_runtime,
            "tool_failure",
        )
        expect(
            resume_eval_blocked.get("eligible") is False
            and resume_eval_blocked.get("reason_code") == "resume_non_idempotent_step",
            "recovery engine should block non-idempotent pending step without explicit approval",
        )

        for interruption_class in (
            "tool_failure",
            "timeout",
            "context_reset",
            "process_crash",
        ):
            class_runtime = {
                "status": "failed",
                "steps": [
                    {"ordinal": 1, "state": "done", "idempotent": True},
                    {"ordinal": 2, "state": "pending", "idempotent": True},
                ],
                "resume": {
                    "enabled": True,
                    "attempt_count": 0,
                    "max_attempts": 3,
                    "last_attempt_at": "2026-02-13T00:00:00Z",
                    "trail": [],
                },
            }
            eval_allowed = evaluate_resume_eligibility(
                class_runtime, interruption_class
            )
            expect(
                eval_allowed.get("eligible") is True
                and eval_allowed.get("reason_code") == "resume_allowed",
                f"recovery engine should allow interruption class {interruption_class} when cooldown has elapsed",
            )

        eval_timeout_cooldown = evaluate_resume_eligibility(
            {
                "status": "failed",
                "steps": [
                    {"ordinal": 1, "state": "done", "idempotent": True},
                    {"ordinal": 2, "state": "pending", "idempotent": True},
                ],
                "resume": {
                    "enabled": True,
                    "attempt_count": 0,
                    "max_attempts": 3,
                    "last_attempt_at": "2026-02-13T00:00:30Z",
                    "trail": [],
                },
            },
            "timeout",
            now_ts="2026-02-13T00:01:00Z",
        )
        expect(
            eval_timeout_cooldown.get("eligible") is False
            and eval_timeout_cooldown.get("reason_code") == "resume_blocked_cooldown",
            "recovery engine should enforce timeout interruption cooldown windows",
        )

        eval_disabled = evaluate_resume_eligibility(
            {
                "status": "failed",
                "steps": [
                    {"ordinal": 1, "state": "done", "idempotent": True},
                    {"ordinal": 2, "state": "pending", "idempotent": True},
                ],
                "resume": {
                    "enabled": False,
                    "attempt_count": 0,
                    "max_attempts": 3,
                    "trail": [],
                },
            },
            "tool_failure",
        )
        expect(
            eval_disabled.get("eligible") is False
            and eval_disabled.get("reason_code") == "resume_disabled",
            "recovery engine should block resume when runtime controls disable automation",
        )

        resume_exec_allowed = execute_resume(
            resume_runtime,
            "tool_failure",
            approved_steps={2},
            actor="selftest",
        )
        expect(
            resume_exec_allowed.get("result") == "PASS"
            and resume_exec_allowed.get("runtime", {}).get("status") == "completed",
            "recovery engine should resume approved non-idempotent step and complete run",
        )
        blocked_execute = execute_resume(
            resume_runtime,
            "tool_failure",
            actor="selftest",
        )
        expect(
            blocked_execute.get("result") == "FAIL"
            and blocked_execute.get("reason_code") == "resume_non_idempotent_step",
            "execute_resume should fail fast on non-idempotent step without consuming a real retry",
        )
        blocked_resume_meta = blocked_execute.get("runtime", {}).get("resume", {})
        expect(
            blocked_resume_meta.get("attempt_count") == 0
            and not blocked_resume_meta.get("last_attempt_at"),
            "non-idempotent approval gate should not consume cooldown or attempt budget",
        )
        immediate_retry = execute_resume(
            blocked_execute.get("runtime", {}),
            "tool_failure",
            approved_steps={2},
            actor="selftest",
        )
        expect(
            immediate_retry.get("result") == "PASS"
            and immediate_retry.get("runtime", {}).get("status") == "completed",
            "approved retry should succeed immediately after non-idempotent approval gate failure",
        )

        recover_plan_path = tmp / "recovery_plan_selftest.md"
        recover_plan_path.write_text(
            """---
id: selftest-recovery-plan
title: Recovery Plan
owner: selftest
created_at: 2026-02-13T00:00:00Z
version: 1
---

# Plan

- [ ] 1. Stable resumable setup
- [ ] 2. [non-idempotent] Risky operation requiring explicit approval
""",
            encoding="utf-8",
        )
        recover_start = subprocess.run(
            [sys.executable, str(START_WORK_SCRIPT), str(recover_plan_path), "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            recover_start.returncode == 0, "start-work recover fixture should execute"
        )

        recover_config_path = Path(
            str(parse_json_output(recover_start.stdout).get("config"))
        )
        recover_state = load_plan_runtime(recover_config_path)
        if isinstance(recover_state, dict):
            recover_state["status"] = "failed"
            recover_steps = recover_state.get("steps")
            if isinstance(recover_steps, list) and len(recover_steps) >= 2:
                if isinstance(recover_steps[0], dict):
                    recover_steps[0]["state"] = "done"
                if isinstance(recover_steps[1], dict):
                    recover_steps[1]["state"] = "pending"
                    recover_steps[1]["idempotent"] = False
            recover_state["resume"] = {
                "attempt_count": 0,
                "max_attempts": 3,
                "trail": [],
            }
        save_plan_runtime(recover_config_path, recover_state)

        recover_blocked = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                "recover",
                "--interruption-class",
                "tool_failure",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            recover_blocked.returncode == 1,
            "start-work recover should fail for non-idempotent pending step without approval",
        )
        recover_blocked_report = parse_json_output(recover_blocked.stdout)
        expect(
            recover_blocked_report.get("reason_code") == "resume_non_idempotent_step",
            "start-work recover should surface deterministic reason code",
        )
        expect(
            any(
                "--approve-step 2" in str(action)
                for action in (
                    recover_blocked_report.get("resume_hints", {}) or {}
                ).get("next_actions", [])
            ),
            "start-work recover should include resume hints for explicit approval replay",
        )
        expect(
            "requires explicit approval"
            in str(recover_blocked_report.get("reason", "")),
            "start-work recover should provide a human-readable reason",
        )

        recover_state_after_block = load_plan_runtime(recover_config_path)
        if isinstance(recover_state_after_block, dict):
            resume_meta = recover_state_after_block.get("resume")
            if isinstance(resume_meta, dict):
                resume_meta["last_attempt_at"] = "2026-02-13T00:00:00Z"
                resume_meta["attempt_count"] = 0
        save_plan_runtime(recover_config_path, recover_state_after_block)

        recover_allowed = subprocess.run(
            [
                sys.executable,
                str(START_WORK_SCRIPT),
                "recover",
                "--interruption-class",
                "tool_failure",
                "--approve-step",
                "2",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            recover_allowed.returncode == 0,
            "start-work recover should pass when explicit approval is provided",
        )
        recover_allowed_report = parse_json_output(recover_allowed.stdout)
        expect(
            recover_allowed_report.get("result") == "PASS"
            and recover_allowed_report.get("status") == "completed",
            "start-work recover should complete failed run when recovery eligibility is satisfied",
        )
        expect(
            bool(str(recover_allowed_report.get("task_graph_path") or "")),
            "start-work recover should expose shared task graph path",
        )

        autoflow_status = subprocess.run(
            [sys.executable, str(AUTOFLOW_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autoflow_status.returncode == 0,
            f"autoflow status failed: {autoflow_status.stderr}",
        )
        autoflow_status_report = parse_json_output(autoflow_status.stdout)
        expect(
            autoflow_status_report.get("state") == autoflow_status_report.get("status")
            and autoflow_status_report.get("phase")
            == autoflow_status_report.get("status")
            and autoflow_status_report.get("model_routing", {}).get("entrypoint")
            == "autoflow"
            and bool(str(autoflow_status_report.get("task_graph_path") or "")),
            "autoflow status should expose the shared orchestration identity and graph path",
        )

        autoflow_report = subprocess.run(
            [sys.executable, str(AUTOFLOW_SCRIPT), "report", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            autoflow_report.returncode == 0,
            f"autoflow report failed: {autoflow_report.stderr}",
        )
        autoflow_report_payload = parse_json_output(autoflow_report.stdout)
        expect(
            autoflow_report_payload.get("state")
            == autoflow_report_payload.get("status")
            and isinstance(autoflow_report_payload.get("summary", {}), dict)
            and isinstance(autoflow_report_payload.get("recommendations", []), list)
            and autoflow_report_payload.get("model_routing", {}).get("entrypoint")
            == "autoflow"
            and isinstance(autoflow_report_payload.get("deviations", {}), dict),
            "autoflow report should expose a normalized orchestration summary payload",
        )
        recover_persistence = recover_allowed_report.get("snapshot", {})
        expect(
            isinstance(recover_persistence, dict)
            and isinstance(recover_persistence.get("snapshot"), dict)
            and recover_persistence.get("snapshot", {}).get("result") == "PASS",
            "start-work recover should persist checkpoint snapshots via snapshot manager",
        )

        recover_runtime = load_plan_runtime(recover_config_path)
        if isinstance(recover_runtime, dict):
            run_id = runtime_run_id(recover_runtime)
            listed_snapshots = list_snapshots(recover_config_path, run_id)
            expect(
                bool(listed_snapshots)
                and all(
                    snapshot.get("run_id") == run_id for snapshot in listed_snapshots
                ),
                "snapshot manager should list persisted snapshots for active run",
            )
            latest_snapshot = show_snapshot(recover_config_path, run_id, "latest")
            expect(
                latest_snapshot.get("result") == "PASS"
                and isinstance(latest_snapshot.get("snapshot"), dict)
                and latest_snapshot.get("snapshot", {}).get("status")
                == recover_runtime.get("status"),
                "snapshot manager should load latest checkpoint snapshot with matching runtime status",
            )
            prune_report = prune_snapshots(
                recover_config_path,
                max_per_run=10,
                max_age_days=30,
                compress_after_hours=720,
            )
            expect(
                prune_report.get("result") == "PASS",
                "snapshot manager prune should complete successfully with bounded retention policy",
            )

        checkpoint_list = subprocess.run(
            [sys.executable, str(CHECKPOINT_SCRIPT), "list", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(checkpoint_list.returncode == 0, "checkpoint list should succeed")
        checkpoint_list_report = parse_json_output(checkpoint_list.stdout)
        expect(
            int(checkpoint_list_report.get("count", 0)) >= 1,
            "checkpoint list should report at least one snapshot after start-work execution",
        )

        checkpoint_show = subprocess.run(
            [
                sys.executable,
                str(CHECKPOINT_SCRIPT),
                "show",
                "--snapshot",
                "latest",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(checkpoint_show.returncode == 0, "checkpoint show should succeed")
        checkpoint_show_report = parse_json_output(checkpoint_show.stdout)
        expect(
            checkpoint_show_report.get("result") == "PASS"
            and isinstance(checkpoint_show_report.get("snapshot"), dict),
            "checkpoint show should return latest snapshot payload",
        )

        checkpoint_create = subprocess.run(
            [
                sys.executable,
                str(CHECKPOINT_SCRIPT),
                "create",
                "--source",
                "selftest_manual",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(checkpoint_create.returncode == 0, "checkpoint create should succeed")
        checkpoint_create_report = parse_json_output(checkpoint_create.stdout)
        created_snapshot_any = checkpoint_create_report.get("snapshot")
        created_snapshot = (
            created_snapshot_any if isinstance(created_snapshot_any, dict) else {}
        )
        expect(
            checkpoint_create_report.get("result") == "PASS"
            and isinstance(created_snapshot.get("runtime_state"), dict),
            "checkpoint create should persist runtime state for restore safety",
        )
        restored_runtime = restore_runtime_from_snapshot(created_snapshot)
        expect(
            isinstance(restored_runtime, dict),
            "checkpoint manager should extract runtime state from persisted snapshots",
        )

        runtime_before_restore = load_plan_runtime(recover_config_path)
        runtime_modified = dict(runtime_before_restore)
        runtime_modified["status"] = "failed"
        save_plan_runtime(recover_config_path, runtime_modified)

        checkpoint_restore_requires_force = subprocess.run(
            [
                sys.executable,
                str(CHECKPOINT_SCRIPT),
                "restore",
                "--run-id",
                str(created_snapshot.get("run_id") or ""),
                "--snapshot",
                str(created_snapshot.get("snapshot_id") or "latest"),
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            checkpoint_restore_requires_force.returncode == 1,
            "checkpoint restore should require explicit --force when overwriting runtime",
        )
        checkpoint_restore_requires_force_report = parse_json_output(
            checkpoint_restore_requires_force.stdout
        )
        expect(
            checkpoint_restore_requires_force_report.get("reason_code")
            == "checkpoint_restore_force_required",
            "checkpoint restore should emit deterministic force-required reason code",
        )

        checkpoint_restore = subprocess.run(
            [
                sys.executable,
                str(CHECKPOINT_SCRIPT),
                "restore",
                "--run-id",
                str(created_snapshot.get("run_id") or ""),
                "--snapshot",
                str(created_snapshot.get("snapshot_id") or "latest"),
                "--force",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(checkpoint_restore.returncode == 0, "checkpoint restore should succeed")
        checkpoint_restore_report = parse_json_output(checkpoint_restore.stdout)
        expect(
            checkpoint_restore_report.get("result") == "PASS"
            and checkpoint_restore_report.get("reason_code") == "checkpoint_restored",
            "checkpoint restore should emit restored status payload",
        )
        runtime_after_restore = load_plan_runtime(recover_config_path)
        expect(
            runtime_after_restore.get("status") == runtime_before_restore.get("status"),
            "checkpoint restore should recover previous runtime status",
        )

        checkpoint_prune = subprocess.run(
            [
                sys.executable,
                str(CHECKPOINT_SCRIPT),
                "prune",
                "--max-per-run",
                "10",
                "--max-age-days",
                "30",
                "--compress-after-hours",
                "720",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(checkpoint_prune.returncode == 0, "checkpoint prune should succeed")
        checkpoint_prune_report = parse_json_output(checkpoint_prune.stdout)
        expect(
            checkpoint_prune_report.get("result") == "PASS",
            "checkpoint prune should return PASS for valid retention settings",
        )

        checkpoint_doctor = subprocess.run(
            [sys.executable, str(CHECKPOINT_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(checkpoint_doctor.returncode == 0, "checkpoint doctor should succeed")
        checkpoint_doctor_report = parse_json_output(checkpoint_doctor.stdout)
        expect(
            checkpoint_doctor_report.get("result") == "PASS",
            "checkpoint doctor should report PASS when snapshots are readable",
        )

        runtime_before_missing_checkpoint = load_plan_runtime(recover_config_path)
        save_plan_runtime(
            recover_config_path,
            {
                "plan": {
                    "path": str(recover_plan_path),
                    "metadata": {"id": "selftest-missing-checkpoint"},
                },
                "status": "failed",
                "resume": {"enabled": True, "attempt_count": 0, "max_attempts": 3},
                "steps": [],
            },
        )
        resume_status_missing_checkpoint = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resume_status_missing_checkpoint.returncode == 0,
            "resume status should pass when runtime exists but no checkpoint is available yet",
        )
        resume_status_missing_checkpoint_report = parse_json_output(
            resume_status_missing_checkpoint.stdout
        )
        expect(
            resume_status_missing_checkpoint_report.get("result") == "PASS"
            and resume_status_missing_checkpoint_report.get("reason_code")
            == "resume_missing_checkpoint",
            "resume status should downgrade missing-checkpoint empty state to PASS diagnostics",
        )
        if isinstance(runtime_before_missing_checkpoint, dict):
            save_plan_runtime(recover_config_path, runtime_before_missing_checkpoint)

        direct_write = write_snapshot(
            recover_config_path,
            {
                "plan": {
                    "path": str(recover_plan_path),
                    "metadata": {"id": "selftest-direct-write"},
                },
                "status": "failed",
                "steps": [
                    {"ordinal": 1, "state": "done", "idempotent": True},
                    {"ordinal": 2, "state": "pending", "idempotent": False},
                ],
                "todo_compliance": {"result": "PASS", "violations": []},
                "started_at": "2026-02-13T00:00:00Z",
            },
            source="error_boundary",
            command_outcomes=[
                {
                    "kind": "tool_use",
                    "name": "selftest",
                    "result": "FAIL",
                    "duration_ms": 1,
                    "reason_code": "selftest_error_boundary",
                    "summary": "direct checkpoint write fixture",
                }
            ],
        )
        expect(
            direct_write.get("result") == "PASS",
            "checkpoint manager should atomically persist direct snapshot writes",
        )
        direct_paths = direct_write.get("paths", {})
        expect(
            isinstance(direct_paths, dict)
            and Path(str(direct_paths.get("latest", ""))).exists()
            and Path(str(direct_paths.get("history", ""))).exists(),
            "checkpoint manager should create latest and history files for direct writes",
        )

        direct_snapshot = direct_write.get("snapshot", {})
        direct_run_id = str(direct_snapshot.get("run_id") or "")
        latest_path = Path(str(direct_paths.get("latest", "")))
        if latest_path.exists() and direct_run_id:
            latest_path.write_text("{", encoding="utf-8")
            corrupted_report = show_snapshot(
                recover_config_path, direct_run_id, "latest"
            )
            expect(
                corrupted_report.get("result") == "FAIL"
                and corrupted_report.get("reason_code") == "checkpoint_schema_invalid",
                "checkpoint manager should fail deterministically on corrupted snapshot payloads",
            )

            latest_path.write_text(
                json.dumps(direct_snapshot, indent=2) + "\n",
                encoding="utf-8",
            )
            tampered_latest = dict(direct_snapshot)
            tampered_latest["status"] = "completed"
            latest_path.write_text(
                json.dumps(tampered_latest, indent=2) + "\n",
                encoding="utf-8",
            )
            mismatch_report = show_snapshot(
                recover_config_path, direct_run_id, "latest"
            )
            expect(
                mismatch_report.get("result") == "FAIL"
                and mismatch_report.get("reason_code")
                == "checkpoint_integrity_mismatch",
                "checkpoint manager should detect integrity mismatches for tampered snapshots",
            )

        retention_run = "selftest-retention"
        retention_history = (
            recover_config_path.parent / "checkpoints" / retention_run / "history"
        )
        retention_history.mkdir(parents=True, exist_ok=True)
        for idx in range(3):
            payload = {
                "snapshot_id": f"cp_retention_{idx}",
                "created_at": f"2026-02-13T00:00:0{idx}Z",
                "run_id": retention_run,
                "status": "in_progress",
            }
            (retention_history / f"cp_retention_{idx}.json").write_text(
                json.dumps(payload, indent=2) + "\n",
                encoding="utf-8",
            )
        retention_prune = prune_snapshots(
            recover_config_path,
            max_per_run=1,
            max_age_days=36500,
            compress_after_hours=100000,
        )
        expect(
            retention_prune.get("result") == "PASS"
            and int(retention_prune.get("removed", 0)) >= 2,
            "checkpoint retention prune should enforce bounded history per run",
        )

        compression_run = "selftest-compression"
        compression_history = (
            recover_config_path.parent / "checkpoints" / compression_run / "history"
        )
        compression_history.mkdir(parents=True, exist_ok=True)
        compression_json = compression_history / "cp_compress_0.json"
        compression_json.write_text(
            json.dumps(
                {
                    "snapshot_id": "cp_compress_0",
                    "created_at": "2020-01-01T00:00:00Z",
                    "run_id": compression_run,
                    "status": "failed",
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        compression_prune = prune_snapshots(
            recover_config_path,
            max_per_run=50,
            max_age_days=36500,
            compress_after_hours=0,
        )
        expect(
            compression_prune.get("result") == "PASS"
            and int(compression_prune.get("compressed", 0)) >= 1
            and (compression_history / "cp_compress_0.json.gz").exists(),
            "checkpoint prune should rotate old snapshots into compressed history artifacts",
        )

        recover_state_after_allowed = load_plan_runtime(recover_config_path)
        if isinstance(recover_state_after_allowed, dict):
            resume_meta = recover_state_after_allowed.get("resume")
            if isinstance(resume_meta, dict):
                resume_meta["last_attempt_at"] = "2026-02-13T00:00:00Z"
        save_plan_runtime(recover_config_path, recover_state_after_allowed)

        resume_status_ok = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resume_status_ok.returncode == 0,
            "resume status should pass when runtime recovery is eligible",
        )
        resume_status_ok_report = parse_json_output(resume_status_ok.stdout)
        expect(
            resume_status_ok_report.get("reason_code") == "resume_allowed",
            "resume status should report resume_allowed when checkpoint is resumable",
        )
        expect(
            any(
                "resume now" in str(action) or "autopilot status" in str(action)
                for action in (
                    resume_status_ok_report.get("resume_hints", {}) or {}
                ).get("next_actions", [])
            ),
            "resume status should expose actionable resume hints when eligible",
        )

        resume_smart_ok = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "smart", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(resume_smart_ok.returncode == 0, "resume smart should succeed")
        resume_smart_ok_report = parse_json_output(resume_smart_ok.stdout)
        expect(
            resume_smart_ok_report.get("result") == "PASS"
            and isinstance(resume_smart_ok_report.get("likely_fix_paths"), list)
            and isinstance(resume_smart_ok_report.get("diagnostics"), dict),
            "resume smart should emit triage bundle with likely fix paths and diagnostics",
        )

        resume_disable = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "disable", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(resume_disable.returncode == 0, "resume disable should succeed")

        resume_status_disabled = subprocess.run(
            [sys.executable, str(RESUME_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resume_status_disabled.returncode == 0,
            "resume status should return diagnostics even when resume is disabled",
        )
        resume_status_disabled_report = parse_json_output(resume_status_disabled.stdout)
        expect(
            resume_status_disabled_report.get("reason_code") == "resume_disabled",
            "resume status should expose resume_disabled reason code",
        )
        expect(
            any(
                "plan_execution.resume.enabled" in str(action)
                for action in (
                    resume_status_disabled_report.get("resume_hints", {}) or {}
                ).get("next_actions", [])
            ),
            "resume status should expose enablement playbook when automation is disabled",
        )

        resume_smart_disabled = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "smart",
                "--interruption-class",
                "tool_failure",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resume_smart_disabled.returncode == 0,
            "resume smart should still return triage diagnostics when resume is disabled",
        )
        resume_smart_disabled_report = parse_json_output(resume_smart_disabled.stdout)
        expect(
            resume_smart_disabled_report.get("triage_result") == "action_required"
            and resume_smart_disabled_report.get("reason_code") == "resume_disabled"
            and isinstance(
                resume_smart_disabled_report.get("recommended_next_steps"), list
            ),
            "resume smart should surface disabled-state reason and actionable recovery hints",
        )

        resume_now_disabled = subprocess.run(
            [
                sys.executable,
                str(RESUME_SCRIPT),
                "now",
                "--interruption-class",
                "tool_failure",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resume_now_disabled.returncode == 1,
            "resume now should fail while resume automation is disabled",
        )
        resume_now_disabled_report = parse_json_output(resume_now_disabled.stdout)
        expect(
            resume_now_disabled_report.get("reason_code") == "resume_disabled",
            "resume now should surface resume_disabled reason code",
        )

        keyword_report = resolve_prompt_modes(
            "Please safe-apply and deep-analyze this migration; ulw can wait.",
            enabled=True,
            disabled_keywords=set(),
        )
        expect(
            keyword_report.get("matched_keywords")
            == ["safe-apply", "deep-analyze", "ulw"],
            "keyword detector should resolve matched keywords in precedence order",
        )
        expect(
            keyword_report.get("effective_flags", {}).get("analysis_depth") == "high",
            "keyword detector should keep higher-precedence conflicting flag values",
        )
        expect(
            len(keyword_report.get("conflicts", [])) >= 1,
            "keyword detector should report conflicts when lower-precedence flags are discarded",
        )

        keyword_opt_out = resolve_prompt_modes(
            "no-keyword-mode safe-apply deep-analyze",
            enabled=True,
            disabled_keywords=set(),
        )
        expect(
            keyword_opt_out.get("matched_keywords") == []
            and keyword_opt_out.get("request_opt_out") == "no-keyword-mode",
            "keyword detector should support prompt-level global opt-out",
        )

        keyword_no_partial_match = resolve_prompt_modes(
            "please go deeper and safely apply this refactor",
            enabled=True,
            disabled_keywords=set(),
        )
        expect(
            keyword_no_partial_match.get("matched_keywords") == [],
            "keyword detector should avoid partial-word false positives",
        )

        keyword_ignore_inline_code = resolve_prompt_modes(
            "Document this literal command: `safe-apply deep-analyze`",
            enabled=True,
            disabled_keywords=set(),
        )
        expect(
            keyword_ignore_inline_code.get("matched_keywords") == [],
            "keyword detector should ignore inline code literal keywords",
        )

        keyword_ignore_fenced_code = resolve_prompt_modes(
            """Use this snippet:\n```text\nsafe-apply deep-analyze\n```\nthen explain docs.""",
            enabled=True,
            disabled_keywords=set(),
        )
        expect(
            keyword_ignore_fenced_code.get("matched_keywords") == [],
            "keyword detector should ignore fenced code literal keywords",
        )

        keyword_detect = subprocess.run(
            [
                sys.executable,
                str(KEYWORD_MODE_SCRIPT),
                "detect",
                "--prompt",
                "safe-apply deep-analyze ulw refactor this module",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(keyword_detect.returncode == 0, "keyword-mode detect should succeed")
        keyword_detect_report = parse_json_output(keyword_detect.stdout)
        expect(
            keyword_detect_report.get("matched_keywords")
            == ["safe-apply", "deep-analyze", "ulw"],
            "keyword-mode detect should emit deterministic keyword ordering",
        )

        keyword_apply = subprocess.run(
            [
                sys.executable,
                str(KEYWORD_MODE_SCRIPT),
                "apply",
                "--prompt",
                "parallel-research deep-analyze check call graph",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(keyword_apply.returncode == 0, "keyword-mode apply should succeed")
        keyword_state = parse_json_output(keyword_apply.stdout)
        expect(
            keyword_state.get("matched_keywords")
            == ["deep-analyze", "parallel-research"],
            "keyword-mode apply should persist precedence-ordered active modes",
        )
        keyword_status = subprocess.run(
            [sys.executable, str(KEYWORD_MODE_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(keyword_status.returncode == 0, "keyword-mode status should succeed")
        keyword_status_report = parse_json_output(keyword_status.stdout)
        expect(
            keyword_status_report.get("active_modes")
            == ["deep-analyze", "parallel-research"],
            "keyword-mode status should expose persisted runtime context",
        )

        keyword_disable_ulw = subprocess.run(
            [sys.executable, str(KEYWORD_MODE_SCRIPT), "disable-keyword", "ulw"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            keyword_disable_ulw.returncode == 0,
            "keyword-mode disable-keyword should succeed",
        )
        keyword_detect_after_disable = subprocess.run(
            [
                sys.executable,
                str(KEYWORD_MODE_SCRIPT),
                "detect",
                "--prompt",
                "ulw deep-analyze",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            keyword_detect_after_disable.returncode == 0,
            "keyword-mode detect after disable-keyword should succeed",
        )
        keyword_detect_after_disable_report = parse_json_output(
            keyword_detect_after_disable.stdout
        )
        expect(
            keyword_detect_after_disable_report.get("matched_keywords")
            == ["deep-analyze"],
            "keyword-mode detect should respect disabled keyword config",
        )

        keyword_global_disable = subprocess.run(
            [sys.executable, str(KEYWORD_MODE_SCRIPT), "disable"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            keyword_global_disable.returncode == 0,
            "keyword-mode disable should succeed",
        )
        keyword_detect_disabled = subprocess.run(
            [
                sys.executable,
                str(KEYWORD_MODE_SCRIPT),
                "detect",
                "--prompt",
                "safe-apply deep-analyze",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            keyword_detect_disabled.returncode == 0,
            "keyword detect should run while disabled",
        )
        keyword_detect_disabled_report = parse_json_output(
            keyword_detect_disabled.stdout
        )
        expect(
            keyword_detect_disabled_report.get("request_opt_out") == "global_disabled"
            and keyword_detect_disabled_report.get("matched_keywords") == [],
            "keyword-mode detect should report global disabled state",
        )

        keyword_global_enable = subprocess.run(
            [sys.executable, str(KEYWORD_MODE_SCRIPT), "enable"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            keyword_global_enable.returncode == 0, "keyword-mode enable should succeed"
        )
        keyword_enable_ulw = subprocess.run(
            [sys.executable, str(KEYWORD_MODE_SCRIPT), "enable-keyword", "ulw"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            keyword_enable_ulw.returncode == 0,
            "keyword-mode enable-keyword should succeed",
        )

        keyword_doctor = subprocess.run(
            [sys.executable, str(KEYWORD_MODE_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=refactor_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(keyword_doctor.returncode == 0, "keyword-mode doctor should succeed")
        keyword_doctor_report = parse_json_output(keyword_doctor.stdout)
        expect(
            keyword_doctor_report.get("result") == "PASS",
            "keyword-mode doctor should report PASS",
        )

        image_pref_path = tmp / "image-provider.txt"
        image_location_pref_path = tmp / "image-output-location.txt"
        image_env = _selftest_image_environment(tmp, home)

        image_doctor = subprocess.run(
            [sys.executable, str(IMAGE_COMMAND_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=image_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            image_doctor.returncode == 1,
            "image doctor should fail without OPENAI_API_KEY in selftest env",
        )
        image_doctor_report = parse_json_output(image_doctor.stdout)
        expect(
            image_doctor_report.get("result") == "FAIL",
            "image doctor should report FAIL when key is missing",
        )
        expect(
            "OPENAI_API_KEY is not set" in image_doctor_report.get("problems", []),
            "image doctor should report the missing API key",
        )

        image_access = subprocess.run(
            [sys.executable, str(IMAGE_COMMAND_SCRIPT), "access", "--json"],
            capture_output=True,
            text=True,
            env=image_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(image_access.returncode == 0, "image access should succeed")
        image_access_report = parse_json_output(image_access.stdout)
        expect(
            image_access_report.get("supports_chatgpt_plan_entitlement") is False,
            "image access should explain that chatgpt plan access does not automatically unlock image generation",
        )
        expect(
            image_access_report.get("access_model") == "api-key-backed-openai-images",
            "image access should describe the API-backed access model",
        )
        expect(
            image_access_report.get("effective_provider") == "openai_api",
            "image access should report the stable default provider when no preference is set",
        )
        image_location_show = subprocess.run(
            [sys.executable, str(IMAGE_COMMAND_SCRIPT), "location", "show", "--json"],
            capture_output=True,
            text=True,
            env=image_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(image_location_show.returncode == 0, "image location show should succeed")
        image_location_show_report = parse_json_output(image_location_show.stdout)
        expect(
            image_location_show_report.get("effective_output_location") == "repo-artifacts",
            "image location show should default to repo-artifacts when no location preference is configured",
        )

        with tempfile.TemporaryDirectory() as codex_tmpdir:
            codex_tmp = Path(codex_tmpdir)
            codex_home = codex_tmp / ".codex"
            generated_dir = codex_home / "generated_images" / "thread-test"
            generated_dir.mkdir(parents=True, exist_ok=True)
            (generated_dir / "ig_test.png").write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAFgwJ/lv6c3QAAAABJRU5ErkJggg=="))
            codex_bin_dir = codex_tmp / "bin"
            codex_bin_dir.mkdir(parents=True, exist_ok=True)
            codex_script = codex_bin_dir / "codex"
            codex_script.write_text(
                """#!/bin/sh
if [ "$1" = "login" ] && [ "$2" = "status" ]; then
  printf 'Logged in using ChatGPT\n'
  exit 0
fi
if [ "$1" = "features" ] && [ "$2" = "list" ]; then
  printf 'image_generation stable true\n'
  exit 0
fi
if [ "$1" = "exec" ]; then
  printf '{\"type\":\"thread.started\",\"thread_id\":\"thread-test\"}\n'
  printf '{\"type\":\"item.completed\",\"item\":{\"id\":\"item_1\",\"type\":\"agent_message\",\"text\":\"/fake/generated_image.png\"}}\n'
  exit 0
fi
printf 'unsupported codex command\n' >&2
exit 1
""",
                encoding="utf-8",
            )
            codex_script.chmod(0o755)
            codex_env = image_env.copy()
            codex_env["CODEX_HOME"] = str(codex_home)
            codex_env["PATH"] = os.pathsep.join((str(codex_bin_dir), codex_env["PATH"]))

            image_status = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "status", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_status.returncode == 0, "image status should succeed with fake codex")
            image_status_report = parse_json_output(image_status.stdout)
            expect(
                ((image_status_report.get("codex") or {}).get("image_generation_feature_enabled") is True),
                "image status should report codex image generation when fake codex enables it",
            )
            expect(
                str(image_status_report.get("resolved_output_root") or "").endswith("artifacts/design"),
                "image status should report the resolved output root for the effective output location",
            )
            expect(
                image_status_report.get("resolved_output_root_exists") in {True, False},
                "image status should report whether the resolved output root exists",
            )

            image_codex_access = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "access", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_codex_access.returncode == 0, "image access should succeed with fake codex")
            image_codex_access_report = parse_json_output(image_codex_access.stdout)
            codex_provider = (image_codex_access_report.get("experimental_providers") or {}).get("codex-experimental") or {}
            expect(
                codex_provider.get("login_status_ok") is True,
                "image access should report codex login as available when fake codex is signed in",
            )

            image_pref_show = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "preference", "show", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_pref_show.returncode == 0, "image preference show should succeed")
            image_pref_show_report = parse_json_output(image_pref_show.stdout)
            expect(
                image_pref_show_report.get("effective_provider") == "openai_api",
                "image preference show should default to openai_api when no preference is configured",
            )

            image_pref_set = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "preference", "set", "codex-experimental", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_pref_set.returncode == 0, "image preference set should succeed")
            image_pref_set_report = parse_json_output(image_pref_set.stdout)
            expect(
                image_pref_set_report.get("effective_provider") == "codex-experimental",
                "image preference set should make codex-experimental the effective provider",
            )
            expect(
                image_pref_set_report.get("effective_provider_source", "").startswith("file:"),
                "image preference set should report a file-based effective provider source",
            )
            image_codex_access_after_pref = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "access", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_codex_access_after_pref.returncode == 0, "image access after codex preference should succeed")
            image_codex_access_after_pref_report = parse_json_output(image_codex_access_after_pref.stdout)
            expect(
                image_codex_access_after_pref_report.get("required_env_for_effective_provider") == [],
                "image access should not require OPENAI_API_KEY when codex-experimental is the effective provider",
            )
            expect(
                image_codex_access_after_pref_report.get("required_env_for_openai_api") == ["OPENAI_API_KEY"],
                "image access should still report the API key requirement for the openai_api path",
            )

            image_location_set = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "location", "set", "cwd-artifacts", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_location_set.returncode == 0, "image location set should succeed")
            image_location_set_report = parse_json_output(image_location_set.stdout)
            expect(
                image_location_set_report.get("effective_output_location") == "cwd-artifacts",
                "image location set should make cwd-artifacts the effective location",
            )

            codex_env["OPENAI_IMAGE_OUTPUT_LOCATION_PREFERENCE"] = "desktop"
            image_location_arg_prompt = subprocess.run(
                [
                    sys.executable,
                    str(IMAGE_COMMAND_SCRIPT),
                    "prompt",
                    "--output-location",
                    "cwd-artifacts",
                    "--kind",
                    "mockup",
                    "--subject",
                    "output-location-arg-wins",
                    "--json",
                ],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=codex_tmp,
            )
            expect(image_location_arg_prompt.returncode == 0, "image prompt with explicit output location should succeed")
            image_location_arg_prompt_report = parse_json_output(image_location_arg_prompt.stdout)
            expect(
                image_location_arg_prompt_report.get("output_location") == "cwd-artifacts",
                "explicit output location should win over env preference in metadata",
            )
            expect(
                image_location_arg_prompt_report.get("output_location_source") == "arg",
                "explicit output location should report arg as the winning source",
            )
            expect(
                str(image_location_arg_prompt_report.get("suggested_output") or "").endswith("artifacts/design/mockups/output-location-arg-wins.png"),
                "explicit output location should control the generated default path",
            )
            codex_env["OPENAI_IMAGE_OUTPUT_LOCATION_PREFERENCE"] = ""

            codex_output = codex_tmp / "artifacts" / "design" / "mockups" / "blue-square.png"
            image_codex_generate = subprocess.run(
                [
                    sys.executable,
                    str(IMAGE_COMMAND_SCRIPT),
                    "generate",
                    "--provider",
                    "codex-experimental",
                    "--kind",
                    "mockup",
                    "--subject",
                    "blue square",
                    "--output",
                    str(codex_output),
                    "--json",
                ],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=codex_tmp,
            )
            expect(image_codex_generate.returncode == 0, "codex experimental image generate should succeed")
            image_codex_generate_report = parse_json_output(image_codex_generate.stdout)
            expect(codex_output.exists(), "codex experimental image generate should materialize the resolved artifact")
            expect(
                image_codex_generate_report.get("provider") == "codex-experimental",
                "codex experimental image generate should report the provider used",
            )
            expect(
                str(image_codex_generate_report.get("resolved_generated_image") or "").endswith("ig_test.png"),
                "codex experimental image generate should report the resolved Codex cache image",
            )
            expect(
                image_codex_generate_report.get("resolved_generated_image_selection") == "single-fresh-image",
                "codex experimental image generate should report how the artifact was selected",
            )

            image_pref_generate = subprocess.run(
                [
                    sys.executable,
                    str(IMAGE_COMMAND_SCRIPT),
                    "generate",
                    "--kind",
                    "mockup",
                    "--subject",
                    "blue square implicit provider",
                    "--output",
                    str(codex_tmp / "artifacts" / "design" / "mockups" / "blue-square-implicit.png"),
                    "--json",
                ],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=codex_tmp,
            )
            expect(image_pref_generate.returncode == 0, "image generate should honor repo-local provider preference")
            image_pref_generate_report = parse_json_output(image_pref_generate.stdout)
            expect(
                image_pref_generate_report.get("provider") == "codex-experimental",
                "image generate should use the repo-local codex provider preference when no explicit provider is passed",
            )
            expect(
                image_pref_generate_report.get("output_location") == "explicit-output",
                "image generate should mark explicit output as bypassing output-location preference resolution",
            )
            expect(
                "artifacts/design/mockups/blue-square-implicit.png" in str(image_pref_generate_report.get("artifact_path") or ""),
                "image generate should still honor the explicit output path under conflicting location preferences",
            )

            image_pref_clear = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "preference", "clear", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_pref_clear.returncode == 0, "image preference clear should succeed")
            expect(not image_pref_path.exists(), "image preference clear should remove the configured preference file")

            image_location_clear = subprocess.run(
                [sys.executable, str(IMAGE_COMMAND_SCRIPT), "location", "clear", "--json"],
                capture_output=True,
                text=True,
                env=codex_env,
                check=False,
                cwd=REPO_ROOT,
            )
            expect(image_location_clear.returncode == 0, "image location clear should succeed")
            expect(not image_location_pref_path.exists(), "image location clear should remove the configured location preference file")

        image_setup = subprocess.run(
            [sys.executable, str(IMAGE_COMMAND_SCRIPT), "setup-keys"],
            capture_output=True,
            text=True,
            env=image_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(image_setup.returncode == 0, "image setup-keys should succeed")
        expect(
            "sk add -k OPENAI_API_KEY --stdin --force" in image_setup.stdout,
            "image setup-keys should recommend sk-backed secret storage",
        )
        expect(
            "export OPENAI_API_KEY=\"$(sk get -k OPENAI_API_KEY)\"" in image_setup.stdout,
            "image setup-keys should show the safe runtime export pattern",
        )

        image_prompt = subprocess.run(
            [
                sys.executable,
                str(IMAGE_COMMAND_SCRIPT),
                "prompt",
                "--kind",
                "wireframe",
                "--subject",
                "mobile onboarding",
                "--goal",
                "reduce clutter",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=image_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(image_prompt.returncode == 0, "image prompt should succeed")
        image_prompt_report = parse_json_output(image_prompt.stdout)
        expect(
            "mobile onboarding" in str(image_prompt_report.get("prompt") or ""),
            "image prompt should include the requested subject",
        )
        expect(
            str(image_prompt_report.get("suggested_output") or "").endswith("artifacts/design/wireframes/mobile-onboarding.png"),
            "image prompt should suggest a repo-native artifact path",
        )

        frontmatter, body = parse_frontmatter(
            """---\ndescription: Rule example\npriority: 60\nglobs:\n  - scripts/*.py\n---\nUse safe edits.\n"""
        )
        expect(
            frontmatter.get("priority") == 60,
            "rules frontmatter should parse integer fields",
        )
        expect(
            frontmatter.get("globs") == ["scripts/*.py"],
            "rules frontmatter should parse list fields",
        )
        expect(
            body.strip() == "Use safe edits.",
            "rules frontmatter parser should return markdown body",
        )

        project_tmp = tmp / "rules-project"
        project_rules_dir = project_tmp / ".opencode" / "rules"
        user_rules_dir = home / ".config" / "opencode" / "rules"
        project_rules_dir.mkdir(parents=True, exist_ok=True)
        user_rules_dir.mkdir(parents=True, exist_ok=True)

        (project_rules_dir / "python-safe.md").write_text(
            """---\nid: style-python\ndescription: Python strict style\npriority: 80\nglobs:\n  - scripts/*.py\n---\nPrefer explicit typing for new functions.\n""",
            encoding="utf-8",
        )
        (project_rules_dir / "docs-a.md").write_text(
            """---\nid: docs-a\ndescription: Project docs first\npriority: 50\nglobs:\n  - README.md\n---\nProject docs ordering A.\n""",
            encoding="utf-8",
        )
        (project_rules_dir / "docs-z.md").write_text(
            """---\nid: docs-z\ndescription: Project docs second\npriority: 50\nglobs:\n  - README.md\n---\nProject docs ordering Z.\n""",
            encoding="utf-8",
        )
        (user_rules_dir / "python-safe.md").write_text(
            """---\nid: style-python\ndescription: User python defaults\npriority: 70\nglobs:\n  - scripts/*.py\n---\nPrefer concise comments.\n""",
            encoding="utf-8",
        )
        (user_rules_dir / "docs-rule.md").write_text(
            """---\ndescription: Docs guidance\npriority: 50\nglobs:\n  - README.md\n---\nKeep examples concise.\n""",
            encoding="utf-8",
        )
        (user_rules_dir / "global-safety.md").write_text(
            """---\nid: global-safety\ndescription: Always-on safety guidance\npriority: 40\nalwaysApply: true\n---\nKeep generated code deterministic and auditable.\n""",
            encoding="utf-8",
        )

        discovered_rules = discover_rules(project_tmp, home=home)
        expect(
            len(discovered_rules) == 6,
            "rules discovery should include user and project markdown rules",
        )
        resolved_rules = resolve_effective_rules(
            discovered_rules, "scripts/selftest.py"
        )
        effective_rule_ids = [
            str(rule.get("id")) for rule in resolved_rules.get("effective_rules", [])
        ]
        expect(
            "style-python" in effective_rule_ids,
            "rules resolution should include matching python rule",
        )
        winning_python_rule = next(
            rule
            for rule in resolved_rules.get("effective_rules", [])
            if rule.get("id") == "style-python"
        )
        expect(
            winning_python_rule.get("scope") == "project",
            "project-scoped rule should win when duplicate ids conflict",
        )
        expect(
            len(resolved_rules.get("conflicts", [])) == 1,
            "rules resolution should report duplicate-id conflicts",
        )
        readme_rules = resolve_effective_rules(discovered_rules, "README.md")
        expect(
            any(
                str(rule.get("id")) == "docs-rule"
                for rule in readme_rules.get("effective_rules", [])
            ),
            "rules resolution should match README-targeted docs rule",
        )
        readme_rule_ids = [
            str(rule.get("id")) for rule in readme_rules.get("effective_rules", [])
        ]
        expect(
            readme_rule_ids[:2] == ["docs-a", "docs-z"],
            "rules resolution should preserve deterministic lexical ordering for equal-priority project rules",
        )

        non_matching_rules = resolve_effective_rules(
            discovered_rules, "scripts/unknown.txt"
        )
        expect(
            any(
                str(rule.get("id")) == "global-safety"
                for rule in non_matching_rules.get("effective_rules", [])
            ),
            "alwaysApply rules should apply regardless of target path",
        )

        rules_env = os.environ.copy()
        rules_env["HOME"] = str(home)
        rules_env.pop("OPENCODE_CONFIG_PATH", None)

        rules_status = subprocess.run(
            [sys.executable, str(RULES_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=project_tmp,
        )
        expect(rules_status.returncode == 0, "rules status should succeed")
        rules_status_report = parse_json_output(rules_status.stdout)
        expect(
            rules_status_report.get("discovered_count") == 6,
            "rules status should report discovered rules count",
        )

        rules_explain = subprocess.run(
            [
                sys.executable,
                str(RULES_SCRIPT),
                "explain",
                "scripts/selftest.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=project_tmp,
        )
        expect(rules_explain.returncode == 0, "rules explain should succeed")
        rules_explain_report = parse_json_output(rules_explain.stdout)
        expect(
            any(
                str(rule.get("id")) == "style-python"
                for rule in rules_explain_report.get("effective_rules", [])
            ),
            "rules explain should include effective matching rules",
        )

        rules_disable_id = subprocess.run(
            [sys.executable, str(RULES_SCRIPT), "disable-id", "style-python"],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=project_tmp,
        )
        expect(rules_disable_id.returncode == 0, "rules disable-id should succeed")
        rules_explain_disabled = subprocess.run(
            [
                sys.executable,
                str(RULES_SCRIPT),
                "explain",
                "scripts/selftest.py",
                "--json",
            ],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=project_tmp,
        )
        expect(
            rules_explain_disabled.returncode == 0,
            "rules explain after disable-id should succeed",
        )
        rules_explain_disabled_report = parse_json_output(rules_explain_disabled.stdout)
        expect(
            not any(
                str(rule.get("id")) == "style-python"
                for rule in rules_explain_disabled_report.get("effective_rules", [])
            ),
            "rules explain should exclude disabled rule ids",
        )

        rules_doctor = subprocess.run(
            [sys.executable, str(RULES_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=project_tmp,
        )
        expect(rules_doctor.returncode == 0, "rules doctor should succeed")
        rules_doctor_report = parse_json_output(rules_doctor.stdout)
        expect(
            rules_doctor_report.get("result") == "PASS",
            "rules doctor should report PASS for valid rules",
        )

        rules_enable_id = subprocess.run(
            [sys.executable, str(RULES_SCRIPT), "enable-id", "style-python"],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=project_tmp,
        )
        expect(rules_enable_id.returncode == 0, "rules enable-id should succeed")

        resilience_policy, resilience_policy_problems = resolve_policy(
            {
                "truncation_mode": "aggressive",
                "notification_level": "verbose",
                "protected_tools": ["read"],
                "protected_message_kinds": ["decision"],
            }
        )
        expect(
            not resilience_policy_problems,
            "resilience policy should accept valid aggressive configuration",
        )
        expect(
            resilience_policy.get("old_error_turn_threshold") == 2,
            "aggressive resilience mode should tighten old-error threshold",
        )

        invalid_policy, invalid_policy_problems = resolve_policy(
            {
                "truncation_mode": "unsafe",
                "notification_level": "loud",
                "protected_tools": "bash",
            }
        )
        expect(
            bool(invalid_policy_problems),
            "resilience policy should report schema problems for invalid values",
        )
        expect(
            invalid_policy.get("truncation_mode") == "default",
            "invalid resilience mode should fall back to default",
        )

        context_messages = [
            {
                "role": "assistant",
                "kind": "analysis",
                "content": "consider option A",
                "turn": 1,
            },
            {
                "role": "assistant",
                "kind": "analysis",
                "content": "consider option A",
                "turn": 2,
            },
            {
                "role": "tool",
                "tool_name": "write",
                "kind": "write",
                "target_path": "README.md",
                "content": "draft 1",
                "turn": 3,
            },
            {
                "role": "tool",
                "tool_name": "write",
                "kind": "write",
                "target_path": "README.md",
                "content": "draft 2",
                "turn": 4,
            },
            {
                "role": "tool",
                "tool_name": "bash",
                "kind": "error",
                "command": "make validate",
                "exit_code": 1,
                "content": "lint failed",
                "turn": 5,
            },
            {
                "role": "tool",
                "tool_name": "bash",
                "kind": "result",
                "command": "make validate",
                "exit_code": 0,
                "content": "lint pass",
                "turn": 9,
            },
            {
                "role": "assistant",
                "kind": "decision",
                "content": "ship with tests",
                "turn": 10,
            },
            {
                "role": "assistant",
                "kind": "analysis",
                "content": "historical note",
                "turn": 2,
            },
        ]
        pruned_context = prune_context(
            context_messages, resilience_policy, max_messages=5
        )
        drop_reasons = {
            item.get("reason") for item in pruned_context.get("dropped", [])
        }
        expect(
            "deduplicated" in drop_reasons,
            "context pruning should deduplicate repeated non-protected messages",
        )
        expect(
            "superseded_write" in drop_reasons,
            "context pruning should prune superseded writes for same target",
        )
        expect(
            "stale_error_purged" in drop_reasons,
            "context pruning should purge old errors when newer success exists",
        )
        expect(
            any(
                message.get("kind") == "decision"
                for message in pruned_context.get("messages", [])
            ),
            "context pruning should preserve protected decision messages",
        )
        expect(
            any(
                message.get("command") == "make validate"
                and message.get("exit_code") == 0
                for message in pruned_context.get("messages", [])
            ),
            "context pruning should preserve latest command outcomes as critical evidence",
        )

        recovery_plan = build_recovery_plan(
            context_messages, pruned_context, resilience_policy
        )
        expect(
            recovery_plan.get("can_resume") is True,
            "recovery plan should allow resume when success anchor exists",
        )
        expect(
            recovery_plan.get("recovery_action") == "resume_hint",
            "recovery plan should emit resume hints after successful recovery",
        )
        expect(
            "make validate" in str(recovery_plan.get("resume_hint", "")),
            "resume hint should reference latest successful command",
        )
        expect(
            isinstance(recovery_plan.get("diagnostics", {}).get("drop_counts"), dict),
            "recovery diagnostics should include pruning reason counts",
        )

        failed_only_messages = [
            {
                "role": "tool",
                "tool_name": "bash",
                "kind": "error",
                "command": "make install-test",
                "exit_code": 2,
                "content": "missing dependency",
                "turn": 1,
            },
            {
                "role": "assistant",
                "kind": "analysis",
                "content": "investigate dependency mismatch",
                "turn": 2,
            },
        ]
        failed_pruned = prune_context(failed_only_messages, resilience_policy)
        failed_plan = build_recovery_plan(
            failed_only_messages, failed_pruned, resilience_policy
        )
        expect(
            failed_plan.get("can_resume") is False,
            "recovery plan should block resume when no success anchor is available",
        )
        expect(
            failed_plan.get("recovery_action") == "safe_fallback",
            "recovery plan should provide safe fallback path for unrecoverable contexts",
        )
        expect(
            bool(failed_plan.get("fallback", {}).get("steps")),
            "safe fallback should include actionable recovery steps",
        )

        resilience_status = subprocess.run(
            [sys.executable, str(RESILIENCE_SCRIPT), "status", "--json"],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(
            resilience_status.returncode == 0,
            "resilience status should succeed",
        )
        resilience_status_report = parse_json_output(resilience_status.stdout)
        expect(
            resilience_status_report.get("enabled") is True,
            "resilience status should report subsystem enabled by default",
        )

        resilience_doctor = subprocess.run(
            [sys.executable, str(RESILIENCE_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=rules_env,
            check=False,
            cwd=REPO_ROOT,
        )
        expect(resilience_doctor.returncode == 0, "resilience doctor should succeed")
        resilience_doctor_report = parse_json_output(resilience_doctor.stdout)
        expect(
            resilience_doctor_report.get("result") == "PASS",
            "resilience doctor should pass stress diagnostics",
        )
        expect(
            int(resilience_doctor_report.get("stress_dropped_count", 0)) > 0,
            "resilience doctor stress run should prune at least one message",
        )

        nvim_cfg_dir = home / ".config" / "nvim"
        nvim_plugin_dir = (
            home
            / ".local"
            / "share"
            / "nvim"
            / "site"
            / "pack"
            / "opencode"
            / "start"
            / "opencode.nvim"
        )
        (nvim_plugin_dir / "lua").mkdir(parents=True, exist_ok=True)
        nvim_env = os.environ.copy()
        nvim_env["HOME"] = str(home)
        nvim_env["MY_OPENCODE_NVIM_CONFIG_DIR"] = str(nvim_cfg_dir)
        nvim_env["MY_OPENCODE_NVIM_PLUGIN_DIR"] = str(nvim_plugin_dir)

        result = subprocess.run(
            [
                sys.executable,
                str(NVIM_INTEGRATION_SCRIPT),
                "install",
                "minimal",
                "--link-init",
            ],
            capture_output=True,
            text=True,
            env=nvim_env,
            check=False,
        )
        expect(result.returncode == 0, f"nvim install minimal failed: {result.stderr}")
        expect(
            (nvim_cfg_dir / "lua" / "my_opencode" / "opencode.lua").exists(),
            "nvim integration install should write lua profile",
        )
        expect(
            (nvim_cfg_dir / "init.lua").exists(),
            "nvim integration install should write init.lua require",
        )

        result = subprocess.run(
            [sys.executable, str(NVIM_INTEGRATION_SCRIPT), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=nvim_env,
            check=False,
        )
        expect(result.returncode == 0, f"nvim doctor json failed: {result.stderr}")
        report = parse_json_output(result.stdout)
        expect(report.get("result") == "PASS", "nvim doctor should pass after install")

        result = subprocess.run(
            [
                sys.executable,
                str(NVIM_INTEGRATION_SCRIPT),
                "uninstall",
                "--unlink-init",
            ],
            capture_output=True,
            text=True,
            env=nvim_env,
            check=False,
        )
        expect(result.returncode == 0, f"nvim uninstall failed: {result.stderr}")
        expect(
            not (nvim_cfg_dir / "lua" / "my_opencode" / "opencode.lua").exists(),
            "nvim uninstall should remove lua profile",
        )

    print("selftest: PASS")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as exc:
        print(f"selftest: FAIL - {exc}")
        raise SystemExit(1)
