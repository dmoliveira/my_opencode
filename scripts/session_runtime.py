"""Session inspection, diagnostics and repair for the CLI and Gateway."""

from __future__ import annotations

import contextlib
import json
import os
import shlex
import sqlite3
import stat
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from runtime_stale_pagination import (  # type: ignore
    PARENT_CHILD_FINDING_CLASSES,
    STALE_CURSOR_MAX_STALE_SECONDS,
    STALE_FINDING_CLASSES,
    STALE_FINDINGS_LOOKAHEAD_LIMIT,
    STALE_FINDINGS_PAGE_SIZE,
    RuntimeStaleCursorError,
    decode_runtime_stale_cursor,
    empty_runtime_stale_pagination,
    encode_runtime_stale_cursor,
    initial_runtime_stale_class_states,
    materialize_runtime_stale_class_page,
)
from session_metadata_index import SessionIndexError, load_session_index  # type: ignore
from session_sidecar_security import (  # type: ignore
    SidecarInspection,
    SidecarSecurityError,
    assert_distinct_sidecars,
    inspect_private_directory,
    inspect_sidecar,
    read_private_json,
    repair_active_file_mode,
    repair_private_directory_mode,
    repair_sidecar_mode,
)

DIGEST_MAX_BYTES = 1024 * 1024


def _index_path() -> Path:
    return Path(
        os.environ.get(
            "MY_OPENCODE_SESSION_INDEX_PATH", "~/.config/opencode/sessions/index.json"
        )
    ).expanduser()


def _digest_path() -> Path:
    return Path(
        os.environ.get(
            "MY_OPENCODE_DIGEST_PATH", "~/.config/opencode/digests/last-session.json"
        )
    ).expanduser()


def _runtime_db_candidates() -> list[Path]:
    configured = os.environ.get("MY_OPENCODE_RUNTIME_DB_PATH", "").strip()
    if configured:
        return [Path(configured).expanduser()]
    # OpenCode V2 may use an explicit database path. Do not fall back to a
    # different existing database when that path has not been created yet.
    opencode_db = os.environ.get("OPENCODE_DB", "").strip()
    if opencode_db:
        return [Path(opencode_db).expanduser()]

    home = Path.home()
    candidates: list[Path] = []
    xdg_data_home = os.environ.get("XDG_DATA_HOME", "").strip()
    if xdg_data_home:
        return [Path(xdg_data_home).expanduser() / "opencode" / "opencode.db"]
    candidates.append(home / ".local" / "share" / "opencode" / "opencode.db")

    if sys.platform == "darwin":
        candidates.append(home / "Library" / "Application Support" / "opencode" / "opencode.db")
    elif sys.platform == "win32":
        local_appdata = os.environ.get("LOCALAPPDATA", "").strip()
        appdata = os.environ.get("APPDATA", "").strip()
        if local_appdata:
            candidates.append(Path(local_appdata) / "opencode" / "opencode.db")
        if appdata:
            candidates.append(Path(appdata) / "opencode" / "opencode.db")

    deduped: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        normalized = str(candidate.expanduser())
        if normalized and normalized not in seen:
            deduped.append(Path(normalized))
            seen.add(normalized)
    return deduped


def resolve_runtime_db_path() -> Path:
    """Resolve the active runtime path at command time, including env overrides."""
    candidates = _runtime_db_candidates()
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0] if candidates else Path("~/.local/share/opencode/opencode.db").expanduser()


MAX_RUNTIME_STALE_FINDINGS = 100
RUNTIME_STALE_CURSOR_MARKER = "/* runtime_stale_cursor */"
RUNTIME_PERMISSION_RECONCILE_ATTEMPTS = 3
RUNTIME_PERMISSION_TARGETS = (
    "runtime_parent",
    "runtime_db",
    "runtime_wal",
    "runtime_shm",
)
RUNTIME_DB_SIZE_WARN_BYTES = max(
    1, int(os.environ.get("MY_OPENCODE_RUNTIME_DB_SIZE_WARN_BYTES", str(1024**3)))
)
RUNTIME_DB_SCAN_WARN_MS = max(
    1, int(os.environ.get("MY_OPENCODE_RUNTIME_DB_SCAN_WARN_MS", "1000"))
)
RUNTIME_DB_SCAN_TIMEOUT_MS = max(
    1, int(os.environ.get("MY_OPENCODE_RUNTIME_DB_SCAN_TIMEOUT_MS", "5000"))
)
RUNTIME_DB_BUSY_TIMEOUT_MS = min(5_000, RUNTIME_DB_SCAN_TIMEOUT_MS)
RUNTIME_DB_PROGRESS_OPCODES = 1_000

DEFAULT_STALE_SESSION_SECONDS = max(
    60,
    int(os.environ.get("MY_OPENCODE_STUCK_SESSION_THRESHOLD_SECONDS", "300") or "300"),
)

DEFAULT_GENERIC_STALE_PROBLEM_THRESHOLD = max(
    1,
    int(os.environ.get("MY_OPENCODE_GENERIC_STALE_PROBLEM_THRESHOLD", "25") or "25"),
)


def _usage() -> int:
    print(
        "usage: /session current [--json] | /session list [--limit <n>] [--json] | /session show <id> [--json] "
        "| /session search <query> [--limit <n>] [--json] | /session handoff [--id <session_id>] [--launch-cwd <path>] [--fork] [--json] | /session doctor [--db-path <path>] [--stale-seconds <n>] [--generic-stale-problem-threshold <n>] [--stale-cursor <opaque>] [--json] | /session snapshot-runtime [--db-path <active-path>] [--output-dir <private-dir>] [--full-integrity-check] [--json] | /session repair-sidecars [--apply] [--json] | /session repair-runtime-permissions [--db-path <active-path>] [--apply] [--json] | /session repair-stale [--db-path <path>] [--stale-seconds <n>] [--session-id <id>] [--include-generic --confirm-generic] [--apply] [--json]"
    )
    return 2


def _parse_limit(argv: list[str], default: int = 10) -> int:
    if "--limit" not in argv:
        return default
    idx = argv.index("--limit")
    if idx + 1 >= len(argv):
        raise ValueError("missing limit value")
    try:
        return max(1, int(argv[idx + 1]))
    except ValueError as exc:
        raise ValueError("invalid limit value") from exc


def _parse_positive_int_option(argv: list[str], name: str, default: int) -> int:
    if name not in argv:
        return default
    idx = argv.index(name)
    if idx + 1 >= len(argv):
        raise ValueError(f"missing value for {name}")
    try:
        value = int(argv[idx + 1])
    except ValueError as exc:
        raise ValueError(f"invalid value for {name}") from exc
    if value <= 0:
        raise ValueError(f"invalid value for {name}")
    return value


def _parse_text_option(argv: list[str], name: str) -> str | None:
    if name not in argv:
        return None
    idx = argv.index(name)
    if idx + 1 >= len(argv) or not argv[idx + 1].strip():
        raise ValueError(f"missing value for {name}")
    return argv[idx + 1]


def _parse_path_option(argv: list[str], name: str, default: Path) -> Path:
    if name not in argv:
        return default
    idx = argv.index(name)
    if idx + 1 >= len(argv):
        raise ValueError(f"missing value for {name}")
    return Path(argv[idx + 1]).expanduser()


def _parse_doctor_options(argv: list[str]) -> dict[str, Any]:
    value_options = {
        "--db-path",
        "--generic-stale-problem-threshold",
        "--stale-cursor",
        "--stale-seconds",
    }
    seen: set[str] = set()
    values: dict[str, str] = {}
    json_output = False
    index = 0
    while index < len(argv):
        option = argv[index]
        if option == "--json":
            if option in seen:
                raise ValueError("duplicate doctor option")
            seen.add(option)
            json_output = True
            index += 1
            continue
        if option not in value_options or option in seen or index + 1 >= len(argv):
            raise ValueError("invalid doctor option")
        value = argv[index + 1]
        if not value.strip() or value.startswith("--"):
            raise ValueError("invalid doctor option value")
        seen.add(option)
        values[option] = value
        index += 2

    stale_seconds_explicit = "--stale-seconds" in values
    try:
        stale_seconds = int(
            values.get("--stale-seconds", str(DEFAULT_STALE_SESSION_SECONDS))
        )
        generic_threshold = int(
            values.get(
                "--generic-stale-problem-threshold",
                str(DEFAULT_GENERIC_STALE_PROBLEM_THRESHOLD),
            )
        )
    except ValueError as exc:
        raise ValueError("invalid doctor numeric option") from exc
    if (
        stale_seconds <= 0
        or stale_seconds > STALE_CURSOR_MAX_STALE_SECONDS
        or generic_threshold <= 0
    ):
        raise ValueError("doctor numeric options must be positive")
    stale_cursor = values.get("--stale-cursor")
    if stale_cursor is not None and not json_output:
        raise ValueError("--stale-cursor requires --json")
    return {
        "db_path": Path(
            values.get("--db-path", str(resolve_runtime_db_path()))
        ).expanduser(),
        "stale_seconds": stale_seconds,
        "stale_seconds_explicit": stale_seconds_explicit,
        "generic_stale_problem_threshold": generic_threshold,
        "stale_cursor": stale_cursor,
        "json_output": json_output,
    }


def _load_index(path: Path) -> dict:
    return load_session_index(path)


def _index_failure_fields(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, SessionIndexError):
        fields: dict[str, Any] = {
            "reason_code": exc.reason_code,
            "error": str(exc),
        }
        if exc.corruption_kind:
            fields["corruption_kind"] = exc.corruption_kind
        return fields
    return {
        "reason_code": "session_index_unavailable",
        "error": "session index is unavailable",
    }


def _session_row_timestamp_sort_key(row: dict) -> tuple[bool, float]:
    value = row.get("last_event_at")
    if not isinstance(value, str) or not value:
        return (False, 0.0)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return (False, 0.0)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return (True, parsed.timestamp())


def _session_rows(index: dict) -> list[dict]:
    rows: list[dict] = []
    for item in index.get("sessions", []):
        if isinstance(item, dict):
            rows.append(item)
    rows.sort(key=_session_row_timestamp_sort_key, reverse=True)
    return rows


def _stale_cause_details(finding: dict) -> tuple[str, str]:
    issue_type = str(finding.get("issue_type") or "")
    if issue_type == "parent_child_mismatch":
        return (
            "child_completed_parent_tool_still_running",
            "delegated child finished, but the parent task tool still appears to be running",
        )
    if issue_type == "silent_parent_after_delegation_abort":
        return (
            "delegated_abort_not_reconciled_to_parent_text",
            "delegated child finished with parent abort/error state, but no parent text completion/recovery was recorded",
        )
    if issue_type == "stale_delegated_child_runtime_recovery_missed":
        return (
            "delegated_child_still_active_without_parent_recovery",
            "delegated child is still stale and incomplete while the parent task tool remains running",
        )
    if issue_type == "stale_running_tool":
        last_tool = str(finding.get("last_tool") or "")
        if last_tool == "question":
            return (
                "question_lifecycle_not_closed",
                "question tool is still marked running after the session went stale, suggesting the reply/cleanup path did not close it",
            )
        if last_tool == "apply_patch":
            return (
                "apply_patch_lifecycle_not_closed",
                "apply_patch tool is still marked running after the session went stale, suggesting the completion/error path did not close it",
            )
        return (
            "running_tool_not_closed",
            "a running tool remained open after the session went stale",
        )
    if issue_type == "generic_stale_incomplete_assistant":
        last_part_type = str(finding.get("last_part_type") or "none")
        if last_part_type == "step-start":
            return (
                "assistant_step_started_without_terminal_message",
                "assistant started a step but never recorded a terminal completion or error for the message",
            )
        if last_part_type == "text":
            return (
                "assistant_text_emitted_without_terminal_message",
                "assistant emitted text but never recorded a terminal completion or error for the message",
            )
        if last_part_type == "tool":
            return (
                "assistant_tool_state_left_incomplete",
                "assistant last recorded a tool-related part, but the message never reached a terminal completion or error",
            )
        if last_part_type == "none":
            return (
                "assistant_message_missing_parts_or_terminal_state",
                "assistant message has no terminal completion/error and no final part was recorded",
            )
        return (
            "assistant_incomplete_without_terminal_state",
            "assistant message never reached a terminal completion or error state",
        )
    return (
        "unknown_stale_cause",
        "session appears stale, but no specialized stale-cause summary is available",
    )


def _annotate_stale_findings(findings: list[dict]) -> list[dict]:
    annotated: list[dict] = []
    for finding in findings:
        item = dict(finding)
        cause_code, cause_summary = _stale_cause_details(item)
        item["stale_cause_code"] = cause_code
        item["stale_cause_summary"] = cause_summary
        annotated.append(item)
    return annotated


def _emit(payload: dict, json_output: bool) -> int:
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload.get("result") == "PASS" else 1
    command = payload.get("command")
    if payload.get("redacted") is True and command in {"search", "handoff"}:
        if payload.get("result") != "PASS":
            print(f"error_code: {payload.get('error_code', 'session_redacted_failure')}")
            return 1
        print(f"session {command} (redacted)")
        print("--------------------------")
        if command == "search":
            print(f"count: {payload.get('count', 0)}")
            for row in payload.get("sessions", []):
                print(
                    "- "
                    f"started={row.get('started_at')} "
                    f"last={row.get('last_event_at')} "
                    f"events={row.get('event_count')}"
                )
        else:
            print(f"started_at: {payload.get('started_at')}")
            print(f"last_event_at: {payload.get('last_event_at')}")
            print(f"event_count: {payload.get('event_count')}")
        return 0
    if payload.get("result") != "PASS" and command not in {
        "doctor",
        "repair-runtime-permissions",
        "repair-sidecars",
        "repair-stale",
        "snapshot-runtime",
    }:
        print("result: FAIL")
        if payload.get("reason_code"):
            print(f"reason_code: {payload.get('reason_code')}")
        print(f"error: {payload.get('error', 'session command failed')}")
        return 1
    if payload.get("command") == "current":
        row = payload.get("session", {})
        print(f"session_id: {row.get('session_id')}")
        print(f"source: {payload.get('source')}")
        if row.get("cwd"):
            print(f"cwd: {row.get('cwd')}")
        if row.get("last_event_at"):
            print(f"last_event_at: {row.get('last_event_at')}")
        return 0
    if payload.get("command") == "list":
        print(f"index: {payload.get('index_path')}")
        print(f"count: {payload.get('count')}")
        for row in payload.get("sessions", []):
            print(
                f"- {row.get('session_id')} | last={row.get('last_event_at')} "
                f"| reason={row.get('last_reason')} | events={row.get('event_count')}"
            )
        return 0
    if payload.get("command") == "show":
        row = payload.get("session", {})
        print(f"session_id: {row.get('session_id')}")
        print(f"cwd: {row.get('cwd')}")
        print(f"started_at: {row.get('started_at')}")
        print(f"last_event_at: {row.get('last_event_at')}")
        print(f"event_count: {row.get('event_count')}")
        print(f"last_reason: {row.get('last_reason')}")
        return 0
    if payload.get("command") == "search":
        print(f"query: {payload.get('query')}")
        print(f"count: {payload.get('count')}")
        for row in payload.get("sessions", []):
            print(
                f"- {row.get('session_id')} | last={row.get('last_event_at')} "
                f"| reason={row.get('last_reason')}"
            )
        return 0
    if payload.get("command") == "doctor":
        print("session doctor")
        print("--------------")
        print(f"index: {payload.get('index_path')}")
        if payload.get("runtime_db_path"):
            print(f"runtime_db: {payload.get('runtime_db_path')}")
        print(f"exists: {'yes' if payload.get('exists') else 'no'}")
        if payload.get("reason_code"):
            print(f"reason_code: {payload.get('reason_code')}")
        if payload.get("error"):
            print(f"error: {payload.get('error')}")
        if payload.get("warnings"):
            print("warnings:")
            for warning in payload.get("warnings", []):
                print(f"- {warning}")
        if payload.get("problems"):
            print("problems:")
            for problem in payload.get("problems", []):
                print(f"- {problem}")
        sidecar_findings = payload.get("sidecar_findings") or []
        if sidecar_findings:
            print("sidecar_findings:")
            for finding in sidecar_findings:
                print(
                    "- "
                    f"target={finding.get('target')} "
                    f"state={finding.get('state')} "
                    f"mode={finding.get('before_mode')} "
                    f"reason={finding.get('reason_code') or 'none'}"
                )
        runtime_permission_findings = payload.get("runtime_permission_findings") or []
        if runtime_permission_findings:
            print("runtime_permission_findings:")
            for finding in runtime_permission_findings:
                print(
                    "- "
                    f"target={finding.get('target')} "
                    f"state={finding.get('state')} "
                    f"mode={finding.get('before_mode')} "
                    f"reason={finding.get('reason_code') or 'none'}"
                )
        findings = payload.get("stuck_findings") or []
        if findings:
            print("stuck_findings:")
            for finding in findings[:10]:
                issue_type = str(finding.get("issue_type") or "stuck")
                cause_summary = str(finding.get("stale_cause_summary") or "unknown")
                if issue_type == "parent_child_mismatch":
                    print(
                        "- "
                        f"type={issue_type} parent={finding.get('parent_session_id')} "
                        f"child={finding.get('child_session_id')} "
                        f"age={finding.get('parent_stale_seconds')}s "
                        f"parent_tool={finding.get('parent_last_tool') or 'none'} "
                        f"child_state={finding.get('child_state')} "
                        f"cause={cause_summary}"
                    )
                elif issue_type == "stale_delegated_child_runtime_recovery_missed":
                    print(
                        "- "
                        f"type={issue_type} parent={finding.get('parent_session_id')} "
                        f"child={finding.get('child_session_id')} "
                        f"parent_age={finding.get('parent_stale_seconds')}s "
                        f"child_age={finding.get('child_stale_seconds')}s "
                        f"child_last_part={finding.get('child_last_part_type') or 'none'} "
                        f"cause={cause_summary}"
                    )
                else:
                    print(
                        "- "
                        f"type={issue_type} session={finding.get('session_id')} "
                        f"age={finding.get('stale_seconds')}s "
                        f"tool={finding.get('last_tool') or 'none'} "
                        f"status={finding.get('last_tool_status') or 'unknown'} "
                        f"cause={cause_summary}"
                    )
        generic_findings = payload.get("generic_stale_findings") or []
        if generic_findings:
            print("generic_stale_findings:")
            for finding in generic_findings[:10]:
                print(
                    "- "
                    f"type={finding.get('issue_type') or 'generic_stale'} "
                    f"session={finding.get('session_id')} "
                    f"age={finding.get('stale_seconds')}s "
                    f"last_part={finding.get('last_part_type') or 'none'} "
                    f"cause={finding.get('stale_cause_summary') or 'unknown'}"
                )
        print(f"result: {payload.get('result')}")
        return 0 if payload.get("result") == "PASS" else 1
    if payload.get("command") == "snapshot-runtime":
        print("session snapshot-runtime")
        print("------------------------")
        print(f"runtime_db: {payload.get('runtime_db_path')}")
        print(f"output_dir: {payload.get('output_dir')}")
        if payload.get("reason_code"):
            print(f"reason_code: {payload.get('reason_code')}")
        if payload.get("phase"):
            print(f"phase: {payload.get('phase')}")
        if payload.get("bundle_path"):
            print(f"bundle: {payload.get('bundle_path')}")
        if payload.get("manifest_path"):
            print(f"manifest: {payload.get('manifest_path')}")
        if payload.get("bytes") is not None:
            print(f"bytes: {payload.get('bytes')}")
        if payload.get("sha256"):
            print(f"sha256: {payload.get('sha256')}")
        if payload.get("check"):
            print(f"check: {payload.get('check')}={payload.get('check_result')}")
        print(f"committed: {'yes' if payload.get('committed') else 'no'}")
        print(f"durability: {payload.get('durability') or 'not_committed'}")
        print(f"result: {payload.get('result')}")
        return 0 if payload.get("result") == "PASS" else 1
    if payload.get("command") == "repair-stale":
        print("session repair-stale")
        print("--------------------")
        print(f"runtime_db: {payload.get('runtime_db_path')}")
        print(f"stale_seconds: {payload.get('stale_seconds')}")
        print(f"apply: {'yes' if payload.get('apply') else 'no'}")
        print(f"include_generic: {'yes' if payload.get('include_generic') else 'no'}")
        if payload.get("warnings"):
            print("warnings:")
            for warning in payload.get("warnings", []):
                print(f"- {warning}")
        if payload.get("problems"):
            print("problems:")
            for problem in payload.get("problems", []):
                print(f"- {problem}")
        print(f"candidate_count: {payload.get('candidate_count', 0)}")
        print(f"repaired_count: {payload.get('repaired_count', 0)}")
        for item in payload.get("repairs", [])[:10]:
            print(
                "- "
                f"type={item.get('issue_type')} "
                f"session={item.get('session_id') or item.get('parent_session_id')} "
                f"tool={item.get('tool') or item.get('parent_last_tool') or 'none'}"
            )
        if payload.get("quick_fixes"):
            print("quick_fixes:")
            for fix in payload.get("quick_fixes", []):
                print(f"- {fix}")
        print(f"result: {payload.get('result')}")
        return 0 if payload.get("result") == "PASS" else 1
    if payload.get("command") == "repair-sidecars":
        print("session repair-sidecars")
        print("-----------------------")
        print(f"apply: {'yes' if payload.get('apply') else 'no'}")
        if payload.get("reason_code"):
            print(f"reason_code: {payload.get('reason_code')}")
        for item in payload.get("sidecars", []):
            print(
                "- "
                f"target={item.get('target')} "
                f"state={item.get('state')} "
                f"before={item.get('before_mode')} "
                f"after={item.get('after_mode')} "
                f"changed={'yes' if item.get('changed') else 'no'}"
            )
        print(f"changed_count: {payload.get('changed_count', 0)}")
        print(f"partial: {'yes' if payload.get('partial') else 'no'}")
        print(f"result: {payload.get('result')}")
        return 0 if payload.get("result") == "PASS" else 1
    if payload.get("command") == "repair-runtime-permissions":
        print("session repair-runtime-permissions")
        print("----------------------------------")
        print(f"runtime_db: {payload.get('runtime_db_path')}")
        print(f"apply: {'yes' if payload.get('apply') else 'no'}")
        if payload.get("reason_code"):
            print(f"reason_code: {payload.get('reason_code')}")
        for item in payload.get("runtime_permission_findings", []):
            print(
                "- "
                f"target={item.get('target')} "
                f"state={item.get('state')} "
                f"before={item.get('before_mode')} "
                f"after={item.get('after_mode')} "
                f"changed={'yes' if item.get('changed') else 'no'}"
            )
        print(f"changed_count: {payload.get('changed_count', 0)}")
        print(f"partial: {'yes' if payload.get('partial') else 'no'}")
        print(
            f"reconciliation_attempts: {payload.get('reconciliation_attempts', 0)}"
        )
        print(f"result: {payload.get('result')}")
        return 0 if payload.get("result") == "PASS" else 1
    if payload.get("command") == "handoff":
        print("session handoff")
        print("---------------")
        print(f"session_id: {payload.get('session_id')}")
        print(f"cwd: {payload.get('cwd')}")
        if payload.get("launch_cwd"):
            print(f"launch_cwd: {payload.get('launch_cwd')}")
        print(f"last_event_at: {payload.get('last_event_at')}")
        print(f"event_count: {payload.get('event_count')}")
        print(f"last_reason: {payload.get('last_reason')}")
        if payload.get("git_branch"):
            print(f"git_branch: {payload.get('git_branch')}")
        if payload.get("launch_command"):
            print(f"launch_command: {payload.get('launch_command')}")
        if payload.get("resume_command"):
            print(f"resume_command: {payload.get('resume_command')}")
        if isinstance(payload.get("next_actions"), list) and payload.get(
            "next_actions"
        ):
            print("next_actions:")
            for action in payload.get("next_actions", []):
                print(f"- {action}")
        return 0
    return 0


def _active_sidecar_paths(index_path: Path) -> dict[str, Path]:
    digest = _digest_path()
    return {
        "index": index_path,
        "index_lock": index_path.with_name(f"{index_path.name}.lock"),
        "digest": digest,
        "digest_lock": digest.with_name(f"{digest.name}.lock"),
    }


def _sidecar_failure_fields(exc: SidecarSecurityError) -> dict[str, Any]:
    return {
        "reason_code": exc.reason_code,
        "error": "session sidecar safety check failed",
    }


def _load_digest(path: Path) -> dict:
    loaded = read_private_json(
        path,
        max_bytes=DIGEST_MAX_BYTES,
        allow_missing=True,
    )
    return loaded.payload if loaded is not None else {}


def _blocked_inspection(target: str, path: Path, reason_code: str) -> dict[str, Any]:
    return {
        "target": target,
        "path": str(path),
        "state": "blocked",
        "exists": False,
        "before_mode": None,
        "after_mode": None,
        "reason_code": reason_code,
        "changed": False,
    }


def _inspect_active_sidecars(
    index_path: Path,
) -> tuple[list[dict[str, Any]], SidecarSecurityError | None]:
    paths = _active_sidecar_paths(index_path)
    alias_error: SidecarSecurityError | None = None
    try:
        assert_distinct_sidecars(paths)
    except SidecarSecurityError as exc:
        alias_error = exc
    findings: list[dict[str, Any]] = []
    for target in ("index", "digest"):
        try:
            findings.append(
                inspect_sidecar(paths[target], target=target).to_payload()
            )
        except SidecarSecurityError as exc:
            findings.append(_blocked_inspection(target, paths[target], exc.reason_code))
    return findings, alias_error


def _runtime_path_key(path: Path) -> str:
    return os.path.abspath(os.fspath(path.expanduser()))


def _runtime_permission_paths(db_path: Path) -> dict[str, Path]:
    normalized = Path(_runtime_path_key(db_path))
    return {
        "runtime_parent": normalized.parent,
        "runtime_db": normalized,
        "runtime_wal": Path(f"{normalized}-wal"),
        "runtime_shm": Path(f"{normalized}-shm"),
    }


def _blocked_runtime_inspection(
    target: str,
    path: Path,
    reason_code: str,
) -> SidecarInspection:
    return SidecarInspection(
        target=target,
        path=path,
        state="blocked",
        exists=False,
        before_mode=None,
        after_mode=None,
        reason_code=reason_code,
    )


def _collect_runtime_permission_inspections(
    db_path: Path,
) -> tuple[dict[str, Path], list[SidecarInspection], SidecarSecurityError | None]:
    paths = _runtime_permission_paths(db_path)
    alias_error: SidecarSecurityError | None = None
    try:
        assert_distinct_sidecars(
            {target: paths[target] for target in RUNTIME_PERMISSION_TARGETS[1:]}
        )
    except SidecarSecurityError as exc:
        alias_error = exc

    inspections: list[SidecarInspection] = []
    try:
        inspections.append(
            inspect_private_directory(
                paths["runtime_parent"],
                target="runtime_parent",
            )
        )
    except SidecarSecurityError as exc:
        inspections.append(
            _blocked_runtime_inspection(
                "runtime_parent",
                paths["runtime_parent"],
                exc.reason_code,
            )
        )
    for target in RUNTIME_PERMISSION_TARGETS[1:]:
        try:
            inspections.append(inspect_sidecar(paths[target], target=target))
        except SidecarSecurityError as exc:
            inspections.append(
                _blocked_runtime_inspection(target, paths[target], exc.reason_code)
            )
    return paths, inspections, alias_error


def _runtime_permission_summary(db_path: Path) -> dict[str, Any]:
    _, inspections, alias_error = _collect_runtime_permission_inspections(db_path)
    by_target = {item.target: item for item in inspections}
    blocked = [item for item in inspections if item.state == "blocked"]
    repairable = [item for item in inspections if item.state == "repairable"]
    runtime_db_missing = by_target.get("runtime_db") is None or by_target[
        "runtime_db"
    ].state == "missing"
    reason_code: str | None = None
    if alias_error is not None:
        status = "blocked"
        reason_code = alias_error.reason_code
    elif blocked:
        status = "blocked"
        reason_code = blocked[0].reason_code or "runtime_permission_check_failed"
    elif runtime_db_missing:
        status = "missing"
        reason_code = "runtime_db_missing"
    elif repairable:
        status = "repair_required"
        reason_code = "runtime_permission_repair_required"
    else:
        status = "private"
    apply_allowed = _runtime_path_key(db_path) == _runtime_path_key(
        resolve_runtime_db_path()
    )
    return {
        "runtime_permission_status": status,
        "runtime_permission_reason_code": reason_code,
        "runtime_permission_repair_required": bool(repairable),
        "runtime_permission_apply_allowed": apply_allowed,
        "runtime_permission_findings": [item.to_payload() for item in inspections],
    }


def _runtime_permission_quick_fixes(
    db_path: Path,
    summary: dict[str, Any],
) -> list[str]:
    if summary.get("runtime_permission_status") != "repair_required" or not summary.get(
        "runtime_permission_apply_allowed"
    ):
        return []
    return [
        f"/session repair-runtime-permissions --db-path {shlex.quote(str(db_path))} --json"
    ]


def _connect_runtime_database_readonly(db_path: Path) -> sqlite3.Connection:
    """Open the upstream runtime history without creating or modifying it."""
    connection = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    connection.execute(f"PRAGMA busy_timeout = {RUNTIME_DB_BUSY_TIMEOUT_MS}")
    return connection


def _connect_runtime_database_writable(db_path: Path) -> sqlite3.Connection:
    """Open an existing runtime database without creating a replacement."""
    return sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=rw", uri=True)


def _has_v2_session_schema(conn: sqlite3.Connection) -> bool:
    """Conservatively detect a V2 table or view using SQLite identifier rules."""
    return conn.execute(
        "SELECT 1 FROM main.sqlite_master "
        "WHERE type IN ('table', 'view') AND name = ? COLLATE NOCASE LIMIT 1",
        ("session_v2",),
    ).fetchone() is not None


class _RuntimeScanBudget:
    def __init__(self, timeout_ms: int) -> None:
        self.deadline = time.monotonic() + (max(1, timeout_ms) / 1000.0)
        self.timed_out = False

    def progress(self) -> int:
        if time.monotonic() < self.deadline:
            return 0
        self.timed_out = True
        return 1


def _runtime_stale_class_states(
    stale_cursor: dict[str, Any] | None,
) -> dict[str, dict[str, Any]]:
    if stale_cursor is None:
        return initial_runtime_stale_class_states()
    raw_classes = stale_cursor.get("classes")
    if not isinstance(raw_classes, dict):
        raise ValueError("stale cursor classes are unavailable")
    return {
        issue_type: {
            "after": list(raw_classes[issue_type]["after"])
            if isinstance(raw_classes[issue_type].get("after"), list)
            else None,
            "exhausted": bool(raw_classes[issue_type].get("exhausted")),
        }
        for issue_type in STALE_FINDING_CLASSES
    }


def _runtime_stale_cursor_clause(
    issue_type: str,
    state: dict[str, Any],
) -> tuple[str, tuple[Any, ...]]:
    after = state.get("after")
    if after is None:
        return "", ()
    if issue_type in PARENT_CHILD_FINDING_CLASSES:
        timestamp, parent_id, child_id = after
        return (
            """
              AND (
                p.time_updated < ?
                OR (p.time_updated = ? AND p.id < ?)
                OR (p.time_updated = ? AND p.id = ? AND c.id < ?)
              )
            """,
            (timestamp, timestamp, parent_id, timestamp, parent_id, child_id),
        )
    timestamp, session_id = after
    return (
        """
          AND (
            s.time_updated < ?
            OR (s.time_updated = ? AND s.id < ?)
          )
        """,
        (timestamp, timestamp, session_id),
    )


def _runtime_stale_pagination_fields(
    *,
    db_path: Path,
    now_ms: int,
    stale_seconds: int,
    cursor_applied: bool,
    class_states: dict[str, dict[str, Any]],
    findings: list[dict[str, Any]],
    generic_stale_findings: list[dict[str, Any]],
) -> dict[str, Any]:
    counts = {issue_type: 0 for issue_type in STALE_FINDING_CLASSES}
    for item in [*findings, *generic_stale_findings]:
        issue_type = str(item.get("issue_type") or "")
        if issue_type in counts:
            counts[issue_type] += 1
    page_count = sum(counts.values())
    has_more = any(
        not bool(class_states[issue_type].get("exhausted"))
        for issue_type in STALE_FINDING_CLASSES
    )
    next_cursor = (
        encode_runtime_stale_cursor(
            now_ms=now_ms,
            stale_seconds=stale_seconds,
            db_path=db_path,
            classes=class_states,
        )
        if has_more
        else None
    )
    return {
        "stale_findings_page_size": STALE_FINDINGS_PAGE_SIZE,
        "stale_findings_page_count": page_count,
        "stale_findings_page_counts": counts,
        "stale_findings_has_more": has_more,
        "stale_findings_truncated": has_more,
        "stale_findings_next_cursor": next_cursor,
        "stale_findings_cursor_applied": cursor_applied,
        "stale_findings_pagination_complete": not has_more,
    }




_INDEXED_PARENT_CHILD_FROM_SQL = """
    FROM session p
    JOIN session c ON c.parent_id = p.id
    JOIN message pm ON pm.id = (
      SELECT latest_parent.id
      FROM message latest_parent
      WHERE latest_parent.session_id = p.id
      ORDER BY latest_parent.time_created DESC, latest_parent.id DESC
      LIMIT 1
    )
    LEFT JOIN part pp ON pp.id = (
      SELECT latest_parent_part.id
      FROM part latest_parent_part
      WHERE latest_parent_part.message_id = pm.id
      ORDER BY latest_parent_part.time_created DESC, latest_parent_part.id DESC
      LIMIT 1
    )
    LEFT JOIN message cm ON cm.id = (
      SELECT latest_child.id
      FROM message latest_child
      WHERE latest_child.session_id = c.id
      ORDER BY latest_child.time_created DESC, latest_child.id DESC
      LIMIT 1
    )
    LEFT JOIN part cp ON cp.id = (
      SELECT latest_child_part.id
      FROM part latest_child_part
      WHERE latest_child_part.message_id = cm.id
      ORDER BY latest_child_part.time_created DESC, latest_child_part.id DESC
      LIMIT 1
    )
    WHERE p.time_updated <= ?
      AND c.time_updated <= ?
"""

_INDEXED_PARENT_CHILD_SELECT_SQL = """
    SELECT
      p.id AS parent_session_id,
      pm.id AS parent_message_id,
      pp.id AS parent_part_id,
      p.title AS parent_title,
      c.id AS child_session_id,
      cm.id AS child_message_id,
      c.title AS child_title,
      p.time_updated AS parent_time_updated,
      c.time_updated AS child_time_updated,
      CAST(((_runtime_scan_now_ms() - p.time_updated) / 1000) AS INT) AS parent_stale_seconds,
      CAST(((_runtime_scan_now_ms() - c.time_updated) / 1000) AS INT) AS child_stale_seconds,
      COALESCE(json_extract(pp.data,'$.type'),'none') AS parent_last_part_type,
      COALESCE(json_extract(pp.data,'$.tool'),'') AS parent_last_tool,
      COALESCE(json_extract(pp.data,'$.state.status'),'') AS parent_last_tool_status,
      COALESCE(
        json_extract(pm.data,'$.error.message'),
        json_extract(pm.data,'$.error.data.message'),
        ''
      ) AS parent_error_message,
      COALESCE(json_extract(cp.data,'$.type'),'none') AS child_last_part_type,
      COALESCE(json_extract(cp.data,'$.tool'),'') AS child_last_tool,
      COALESCE(json_extract(cp.data,'$.state.status'),'') AS child_last_tool_status,
      CASE
        WHEN json_extract(cm.data,'$.time.completed') IS NOT NULL THEN 'completed'
        WHEN json_extract(cm.data,'$.error') IS NOT NULL THEN 'failed'
        ELSE 'active_or_unknown'
      END AS child_state
"""

_INDEXED_SINGLE_SESSION_FROM_SQL = """
    FROM session s
    JOIN message m ON m.id = (
      SELECT latest_message.id
      FROM message latest_message
      WHERE latest_message.session_id = s.id
      ORDER BY latest_message.time_created DESC, latest_message.id DESC
      LIMIT 1
    )
    LEFT JOIN part p ON p.id = (
      SELECT latest_part.id
      FROM part latest_part
      WHERE latest_part.message_id = m.id
      ORDER BY latest_part.time_created DESC, latest_part.id DESC
      LIMIT 1
    )
    WHERE s.time_updated <= ?
"""

_INDEXED_GENERIC_WHERE_SQL = """
      AND json_extract(m.data,'$.role') = 'assistant'
      AND json_extract(m.data,'$.time.completed') IS NULL
      AND json_extract(m.data,'$.error') IS NULL
      AND s.parent_id IS NULL
      AND NOT EXISTS (
        SELECT 1
        FROM session child
        WHERE child.parent_id = s.id
      )
      AND NOT (
        COALESCE(json_extract(p.data,'$.type'),'') = 'tool'
        AND COALESCE(json_extract(p.data,'$.state.status'),'') = 'running'
        AND COALESCE(json_extract(p.data,'$.tool'),'') IN ('question', 'apply_patch')
      )
"""

INDEXED_RUNTIME_STALE_SESSION_QUERIES = {
    "parent_child_mismatch": f"""
        {_INDEXED_PARENT_CHILD_SELECT_SQL}
        {_INDEXED_PARENT_CHILD_FROM_SQL}
          AND json_extract(pm.data,'$.role') = 'assistant'
          AND json_extract(pm.data,'$.time.completed') IS NULL
          AND COALESCE(json_extract(pp.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(pp.data,'$.tool'),'') = 'task'
          AND COALESCE(json_extract(pp.data,'$.state.status'),'') = 'running'
          AND c.time_updated > p.time_updated
          AND (
            json_extract(cm.data,'$.time.completed') IS NOT NULL
            OR json_extract(cm.data,'$.error') IS NOT NULL
          )
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY p.time_updated DESC, p.id DESC, c.id DESC
        LIMIT ?
    """,
    "silent_parent_after_delegation_abort": f"""
        {_INDEXED_PARENT_CHILD_SELECT_SQL}
        {_INDEXED_PARENT_CHILD_FROM_SQL}
          AND json_extract(pm.data,'$.role') = 'assistant'
          AND json_extract(pm.data,'$.error') IS NOT NULL
          AND (
            COALESCE(json_extract(pm.data,'$.error.name'),'') = 'MessageAbortedError'
            OR COALESCE(
              json_extract(pm.data,'$.error.data.message'),
              json_extract(pm.data,'$.error.message'),
              ''
            ) = 'The operation was aborted.'
          )
          AND COALESCE(json_extract(pp.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(pp.data,'$.tool'),'') = 'task'
          AND COALESCE(json_extract(pp.data,'$.state.status'),'') IN ('error', 'failed')
          AND NOT EXISTS (
            SELECT 1
            FROM part parent_text
            WHERE parent_text.message_id = pm.id
              AND COALESCE(json_extract(parent_text.data,'$.type'),'') = 'text'
          )
          AND (
            json_extract(cm.data,'$.time.completed') IS NOT NULL
            OR json_extract(cm.data,'$.error') IS NOT NULL
          )
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY p.time_updated DESC, p.id DESC, c.id DESC
        LIMIT ?
    """,
    "stale_delegated_child_runtime_recovery_missed": f"""
        {_INDEXED_PARENT_CHILD_SELECT_SQL}
        {_INDEXED_PARENT_CHILD_FROM_SQL}
          AND json_extract(pm.data,'$.role') = 'assistant'
          AND json_extract(pm.data,'$.time.completed') IS NULL
          AND COALESCE(json_extract(pp.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(pp.data,'$.tool'),'') = 'task'
          AND COALESCE(json_extract(pp.data,'$.state.status'),'') = 'running'
          AND json_extract(cm.data,'$.role') = 'assistant'
          AND json_extract(cm.data,'$.time.completed') IS NULL
          AND json_extract(cm.data,'$.error') IS NULL
          AND c.time_updated > p.time_updated
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY p.time_updated DESC, p.id DESC, c.id DESC
        LIMIT ?
    """,
    "stale_running_tool": f"""
        SELECT
          s.id AS session_id,
          m.id AS message_id,
          p.id AS part_id,
          s.title AS session_title,
          s.time_updated AS session_time_updated,
          CAST(((_runtime_scan_now_ms() - s.time_updated) / 1000) AS INT) AS stale_seconds,
          COALESCE(json_extract(p.data,'$.type'),'none') AS last_part_type,
          COALESCE(json_extract(p.data,'$.tool'),'') AS last_tool,
          COALESCE(json_extract(p.data,'$.state.status'),'') AS last_tool_status
        {_INDEXED_SINGLE_SESSION_FROM_SQL}
          AND json_extract(m.data,'$.role') = 'assistant'
          AND json_extract(m.data,'$.time.completed') IS NULL
          AND COALESCE(json_extract(p.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(p.data,'$.state.status'),'') = 'running'
          AND COALESCE(json_extract(p.data,'$.tool'),'') IN ('question', 'apply_patch')
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY s.time_updated DESC, s.id DESC
        LIMIT ?
    """,
    "generic_stale_rows": f"""
        SELECT
          s.id AS session_id,
          m.id AS message_id,
          p.id AS part_id,
          s.title AS session_title,
          s.time_updated AS session_time_updated,
          CAST(((_runtime_scan_now_ms() - s.time_updated) / 1000) AS INT) AS stale_seconds,
          COALESCE(json_extract(p.data,'$.type'),'none') AS last_part_type,
          COALESCE(json_extract(p.data,'$.tool'),'') AS last_tool,
          COALESCE(json_extract(p.data,'$.state.status'),'') AS last_tool_status
        {_INDEXED_SINGLE_SESSION_FROM_SQL}
        {_INDEXED_GENERIC_WHERE_SQL}
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY s.time_updated DESC, s.id DESC
        LIMIT ?
    """,
    "generic_stale_count": f"""
        SELECT COUNT(*)
        {_INDEXED_SINGLE_SESSION_FROM_SQL}
        {_INDEXED_GENERIC_WHERE_SQL}
    """,
}

REQUIRED_RUNTIME_INDEX_PREFIXES: dict[str, tuple[str, ...]] = {
    "session": ("parent_id",),
    "message": ("session_id", "time_created", "id"),
    "part": ("message_id",),
}


def _runtime_index_columns(
    conn: sqlite3.Connection, table: str
) -> dict[str, list[str]]:
    indexes: dict[str, list[str]] = {}
    for row in conn.execute(f"PRAGMA index_list({table})"):
        index_name = str(row[1])
        quoted_name = index_name.replace('"', '""')
        indexes[index_name] = [
            str(index_row[2])
            for index_row in conn.execute(f'PRAGMA index_info("{quoted_name}")')
        ]
    return indexes


def _has_index_prefix(
    indexes: dict[str, list[str]], required_prefix: tuple[str, ...]
) -> bool:
    return any(
        tuple(columns[: len(required_prefix)]) == required_prefix
        for columns in indexes.values()
    )


def _missing_runtime_index_prefixes(
    index_columns: dict[str, dict[str, list[str]]],
) -> list[str]:
    return [
        f"{table}({','.join(prefix)})"
        for table, prefix in REQUIRED_RUNTIME_INDEX_PREFIXES.items()
        if not _has_index_prefix(index_columns.get(table, {}), prefix)
    ]


def _scan_runtime_stuck_sessions_indexed_queries(
    conn: sqlite3.Connection,
    *,
    stale_seconds: int,
    now_ms: int,
    stale_cursor: dict[str, Any] | None = None,
    page_state_output: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    cutoff_ms = now_ms - stale_seconds * 1000
    parent_params = (cutoff_ms, cutoff_ms)
    class_states = _runtime_stale_class_states(stale_cursor)
    next_class_states: dict[str, dict[str, Any]] = {}

    def bounded_rows(
        query_name: str,
        params: tuple[Any, ...],
        *,
        drop: tuple[str, ...] = (),
        issue_type: str | None = None,
    ) -> list[dict[str, Any]]:
        resolved_issue_type = issue_type or query_name
        previous_state = class_states[resolved_issue_type]
        if previous_state["exhausted"]:
            next_class_states[resolved_issue_type] = previous_state
            return []
        cursor_clause, cursor_params = _runtime_stale_cursor_clause(
            resolved_issue_type,
            previous_state,
        )
        query = INDEXED_RUNTIME_STALE_SESSION_QUERIES[query_name].replace(
            RUNTIME_STALE_CURSOR_MARKER,
            cursor_clause,
        )
        rows = conn.execute(
            query,
            (*params, *cursor_params, STALE_FINDINGS_LOOKAHEAD_LIMIT),
        ).fetchall()
        materialized, next_state = materialize_runtime_stale_class_page(
            resolved_issue_type,
            rows,
            previous_state,
        )
        next_class_states[resolved_issue_type] = next_state
        output: list[dict[str, Any]] = []
        for item in materialized:
            for key in drop:
                item.pop(key, None)
            item["issue_type"] = resolved_issue_type
            output.append(item)
        return output

    parent_child = bounded_rows(
        "parent_child_mismatch",
        parent_params,
        drop=("parent_error_message", "child_last_tool", "child_last_tool_status"),
    )
    silent_abort = bounded_rows(
        "silent_parent_after_delegation_abort",
        parent_params,
        drop=("child_last_tool", "child_last_tool_status"),
    )
    stale_delegated_child = bounded_rows(
        "stale_delegated_child_runtime_recovery_missed",
        parent_params,
        drop=("parent_error_message",),
    )
    stale_tool = bounded_rows("stale_running_tool", (cutoff_ms,))
    generic_stale_findings = bounded_rows(
        "generic_stale_rows",
        (cutoff_ms,),
        issue_type="generic_stale_incomplete_assistant",
    )
    generic_stale_count = int(
        conn.execute(
            INDEXED_RUNTIME_STALE_SESSION_QUERIES["generic_stale_count"],
            (cutoff_ms,),
        ).fetchone()[0]
    )
    findings = parent_child + silent_abort + stale_delegated_child + stale_tool
    if page_state_output is not None:
        page_state_output.update(next_class_states)
    return findings, generic_stale_findings, generic_stale_count


_LEGACY_LATEST_MESSAGE_CTE_SQL = """
    latest_message AS (
      SELECT id, session_id FROM (
        SELECT
          id,
          session_id,
          ROW_NUMBER() OVER (
            PARTITION BY session_id
            ORDER BY time_created DESC, id DESC
          ) AS row_number
        FROM message
      ) WHERE row_number = 1
    )
"""

_LEGACY_LATEST_PART_CTE_SQL = """
    latest_part AS (
      SELECT id, message_id FROM (
        SELECT
          id,
          message_id,
          ROW_NUMBER() OVER (
            PARTITION BY message_id
            ORDER BY time_created DESC, id DESC
          ) AS row_number
        FROM part
      ) WHERE row_number = 1
    )
"""


def _scan_runtime_stuck_sessions_legacy_queries(
    conn: sqlite3.Connection,
    stale_seconds: int,
    *,
    stale_cursor: dict[str, Any] | None = None,
    page_state_output: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    findings: list[dict[str, Any]] = []
    generic_stale_findings: list[dict[str, Any]] = []
    class_states = _runtime_stale_class_states(stale_cursor)
    next_class_states: dict[str, dict[str, Any]] = {}

    def paginated_rows(
        issue_type: str,
        query: str,
        params: tuple[Any, ...],
    ) -> list[dict[str, Any]]:
        previous_state = class_states[issue_type]
        if previous_state["exhausted"]:
            next_class_states[issue_type] = previous_state
            return []
        cursor_clause, cursor_params = _runtime_stale_cursor_clause(
            issue_type,
            previous_state,
        )
        rows = conn.execute(
            query.replace(RUNTIME_STALE_CURSOR_MARKER, cursor_clause),
            (*params, *cursor_params, STALE_FINDINGS_LOOKAHEAD_LIMIT),
        ).fetchall()
        materialized, next_state = materialize_runtime_stale_class_page(
            issue_type,
            rows,
            previous_state,
        )
        next_class_states[issue_type] = next_state
        for item in materialized:
            item["issue_type"] = issue_type
        return materialized

    parent_child_rows = paginated_rows(
        "parent_child_mismatch",
        f"""
        WITH {_LEGACY_LATEST_MESSAGE_CTE_SQL},
             {_LEGACY_LATEST_PART_CTE_SQL}
        SELECT
          p.id AS parent_session_id,
          pm.id AS parent_message_id,
          pp.id AS parent_part_id,
          p.title AS parent_title,
          c.id AS child_session_id,
          cm.id AS child_message_id,
          c.title AS child_title,
          p.time_updated AS parent_time_updated,
          c.time_updated AS child_time_updated,
          CAST(((_runtime_scan_now_ms() - p.time_updated) / 1000) AS INT) AS parent_stale_seconds,
          CAST(((_runtime_scan_now_ms() - c.time_updated) / 1000) AS INT) AS child_stale_seconds,
          COALESCE(json_extract(pp.data,'$.type'),'none') AS parent_last_part_type,
          COALESCE(json_extract(pp.data,'$.tool'),'') AS parent_last_tool,
          COALESCE(json_extract(pp.data,'$.state.status'),'') AS parent_last_tool_status,
          COALESCE(json_extract(cp.data,'$.type'),'none') AS child_last_part_type,
          CASE
            WHEN json_extract(cm.data,'$.time.completed') IS NOT NULL THEN 'completed'
            WHEN json_extract(cm.data,'$.error') IS NOT NULL THEN 'failed'
            ELSE 'active_or_unknown'
          END AS child_state
        FROM session p
        JOIN session c ON c.parent_id = p.id
        JOIN latest_message plm ON plm.session_id = p.id
        JOIN message pm ON pm.id = plm.id
        LEFT JOIN latest_part plp ON plp.message_id = pm.id
        LEFT JOIN part pp ON pp.id = plp.id
        LEFT JOIN latest_message clm ON clm.session_id = c.id
        LEFT JOIN message cm ON cm.id = clm.id
        LEFT JOIN latest_part clp ON clp.message_id = cm.id
        LEFT JOIN part cp ON cp.id = clp.id
        WHERE json_extract(pm.data,'$.role') = 'assistant'
          AND json_extract(pm.data,'$.time.completed') IS NULL
          AND p.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND c.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND COALESCE(json_extract(pp.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(pp.data,'$.tool'),'') = 'task'
          AND COALESCE(json_extract(pp.data,'$.state.status'),'') = 'running'
          AND c.time_updated > p.time_updated
          AND (
            json_extract(cm.data,'$.time.completed') IS NOT NULL
            OR json_extract(cm.data,'$.error') IS NOT NULL
          )
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY p.time_updated DESC, p.id DESC, c.id DESC
        LIMIT ?
        """,
        (stale_seconds, stale_seconds),
    )
    findings.extend(parent_child_rows)

    silent_abort_rows = paginated_rows(
        "silent_parent_after_delegation_abort",
        f"""
        WITH {_LEGACY_LATEST_MESSAGE_CTE_SQL},
             {_LEGACY_LATEST_PART_CTE_SQL}
        SELECT
          p.id AS parent_session_id,
          pm.id AS parent_message_id,
          pp.id AS parent_part_id,
          p.title AS parent_title,
          c.id AS child_session_id,
          cm.id AS child_message_id,
          c.title AS child_title,
          p.time_updated AS parent_time_updated,
          c.time_updated AS child_time_updated,
          CAST(((_runtime_scan_now_ms() - p.time_updated) / 1000) AS INT) AS parent_stale_seconds,
          CAST(((_runtime_scan_now_ms() - c.time_updated) / 1000) AS INT) AS child_stale_seconds,
          COALESCE(json_extract(pp.data,'$.type'),'none') AS parent_last_part_type,
          COALESCE(json_extract(pp.data,'$.tool'),'') AS parent_last_tool,
          COALESCE(json_extract(pp.data,'$.state.status'),'') AS parent_last_tool_status,
          COALESCE(
            json_extract(pm.data,'$.error.message'),
            json_extract(pm.data,'$.error.data.message'),
            ''
          ) AS parent_error_message,
          COALESCE(json_extract(cp.data,'$.type'),'none') AS child_last_part_type,
          CASE
            WHEN json_extract(cm.data,'$.time.completed') IS NOT NULL THEN 'completed'
            WHEN json_extract(cm.data,'$.error') IS NOT NULL THEN 'failed'
            ELSE 'active_or_unknown'
          END AS child_state
        FROM session p
        JOIN session c ON c.parent_id = p.id
        JOIN latest_message plm ON plm.session_id = p.id
        JOIN message pm ON pm.id = plm.id
        LEFT JOIN latest_part plp ON plp.message_id = pm.id
        LEFT JOIN part pp ON pp.id = plp.id
        LEFT JOIN latest_message clm ON clm.session_id = c.id
        LEFT JOIN message cm ON cm.id = clm.id
        LEFT JOIN latest_part clp ON clp.message_id = cm.id
        LEFT JOIN part cp ON cp.id = clp.id
        WHERE json_extract(pm.data,'$.role') = 'assistant'
          AND json_extract(pm.data,'$.error') IS NOT NULL
          AND (
            COALESCE(json_extract(pm.data,'$.error.name'),'') = 'MessageAbortedError'
            OR COALESCE(
              json_extract(pm.data,'$.error.data.message'),
              json_extract(pm.data,'$.error.message'),
              ''
            ) = 'The operation was aborted.'
          )
          AND p.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND c.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND COALESCE(json_extract(pp.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(pp.data,'$.tool'),'') = 'task'
          AND COALESCE(json_extract(pp.data,'$.state.status'),'') IN ('error', 'failed')
          AND NOT EXISTS (
            SELECT 1
            FROM part ptext
            WHERE ptext.message_id = pm.id
              AND COALESCE(json_extract(ptext.data,'$.type'),'') = 'text'
          )
          AND (
            json_extract(cm.data,'$.time.completed') IS NOT NULL
            OR json_extract(cm.data,'$.error') IS NOT NULL
          )
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY p.time_updated DESC, p.id DESC, c.id DESC
        LIMIT ?
        """,
        (stale_seconds, stale_seconds),
    )
    findings.extend(silent_abort_rows)

    stale_delegated_child_rows = paginated_rows(
        "stale_delegated_child_runtime_recovery_missed",
        f"""
        WITH {_LEGACY_LATEST_MESSAGE_CTE_SQL},
             {_LEGACY_LATEST_PART_CTE_SQL}
        SELECT
          p.id AS parent_session_id,
          pm.id AS parent_message_id,
          pp.id AS parent_part_id,
          p.title AS parent_title,
          c.id AS child_session_id,
          cm.id AS child_message_id,
          c.title AS child_title,
          p.time_updated AS parent_time_updated,
          c.time_updated AS child_time_updated,
          CAST(((_runtime_scan_now_ms() - p.time_updated) / 1000) AS INT) AS parent_stale_seconds,
          CAST(((_runtime_scan_now_ms() - c.time_updated) / 1000) AS INT) AS child_stale_seconds,
          COALESCE(json_extract(pp.data,'$.type'),'none') AS parent_last_part_type,
          COALESCE(json_extract(pp.data,'$.tool'),'') AS parent_last_tool,
          COALESCE(json_extract(pp.data,'$.state.status'),'') AS parent_last_tool_status,
          COALESCE(json_extract(cp.data,'$.type'),'none') AS child_last_part_type,
          COALESCE(json_extract(cp.data,'$.tool'),'') AS child_last_tool,
          COALESCE(json_extract(cp.data,'$.state.status'),'') AS child_last_tool_status,
          CASE
            WHEN json_extract(cm.data,'$.time.completed') IS NOT NULL THEN 'completed'
            WHEN json_extract(cm.data,'$.error') IS NOT NULL THEN 'failed'
            ELSE 'active_or_unknown'
          END AS child_state
        FROM session p
        JOIN session c ON c.parent_id = p.id
        JOIN latest_message plm ON plm.session_id = p.id
        JOIN message pm ON pm.id = plm.id
        LEFT JOIN latest_part plp ON plp.message_id = pm.id
        LEFT JOIN part pp ON pp.id = plp.id
        JOIN latest_message clm ON clm.session_id = c.id
        JOIN message cm ON cm.id = clm.id
        LEFT JOIN latest_part clp ON clp.message_id = cm.id
        LEFT JOIN part cp ON cp.id = clp.id
        WHERE json_extract(pm.data,'$.role') = 'assistant'
          AND json_extract(pm.data,'$.time.completed') IS NULL
          AND p.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND c.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND COALESCE(json_extract(pp.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(pp.data,'$.tool'),'') = 'task'
          AND COALESCE(json_extract(pp.data,'$.state.status'),'') = 'running'
          AND json_extract(cm.data,'$.role') = 'assistant'
          AND json_extract(cm.data,'$.time.completed') IS NULL
          AND json_extract(cm.data,'$.error') IS NULL
          AND c.time_updated > p.time_updated
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY p.time_updated DESC, p.id DESC, c.id DESC
        LIMIT ?
        """,
        (stale_seconds, stale_seconds),
    )
    findings.extend(stale_delegated_child_rows)

    stale_tool_rows = paginated_rows(
        "stale_running_tool",
        f"""
        WITH {_LEGACY_LATEST_MESSAGE_CTE_SQL},
             {_LEGACY_LATEST_PART_CTE_SQL}
        SELECT
          s.id AS session_id,
          m.id AS message_id,
          p.id AS part_id,
          s.title AS session_title,
          s.time_updated AS session_time_updated,
          CAST(((_runtime_scan_now_ms() - s.time_updated) / 1000) AS INT) AS stale_seconds,
          COALESCE(json_extract(p.data,'$.type'),'none') AS last_part_type,
          COALESCE(json_extract(p.data,'$.tool'),'') AS last_tool,
          COALESCE(json_extract(p.data,'$.state.status'),'') AS last_tool_status
        FROM session s
        JOIN latest_message lm ON lm.session_id = s.id
        JOIN message m ON m.id = lm.id
        LEFT JOIN latest_part lp ON lp.message_id = m.id
        LEFT JOIN part p ON p.id = lp.id
        WHERE json_extract(m.data,'$.role') = 'assistant'
          AND json_extract(m.data,'$.time.completed') IS NULL
          AND s.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND COALESCE(json_extract(p.data,'$.type'),'') = 'tool'
          AND COALESCE(json_extract(p.data,'$.state.status'),'') = 'running'
          AND COALESCE(json_extract(p.data,'$.tool'),'') IN ('question', 'apply_patch')
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY s.time_updated DESC, s.id DESC
        LIMIT ?
        """,
        (stale_seconds,),
    )
    findings.extend(stale_tool_rows)

    generic_stale_with_sql = f"""
        WITH {_LEGACY_LATEST_MESSAGE_CTE_SQL},
             {_LEGACY_LATEST_PART_CTE_SQL}
    """
    generic_stale_from_sql = """
        FROM session s
        JOIN latest_message lm ON lm.session_id = s.id
        JOIN message m ON m.id = lm.id
        LEFT JOIN latest_part lp ON lp.message_id = m.id
        LEFT JOIN part p ON p.id = lp.id
        WHERE json_extract(m.data,'$.role') = 'assistant'
          AND json_extract(m.data,'$.time.completed') IS NULL
          AND json_extract(m.data,'$.error') IS NULL
          AND s.parent_id IS NULL
          AND s.time_updated <= (_runtime_scan_now_ms() - (? * 1000))
          AND NOT EXISTS (
            SELECT 1
            FROM session c
            WHERE c.parent_id = s.id
          )
          AND NOT (
            COALESCE(json_extract(p.data,'$.type'),'') = 'tool'
            AND COALESCE(json_extract(p.data,'$.state.status'),'') = 'running'
            AND COALESCE(json_extract(p.data,'$.tool'),'') IN ('question', 'apply_patch')
          )
    """

    generic_stale_findings = paginated_rows(
        "generic_stale_incomplete_assistant",
        f"""
        {generic_stale_with_sql}
        SELECT
          s.id AS session_id,
          m.id AS message_id,
          p.id AS part_id,
          s.title AS session_title,
          s.time_updated AS session_time_updated,
          CAST(((_runtime_scan_now_ms() - s.time_updated) / 1000) AS INT) AS stale_seconds,
          COALESCE(json_extract(p.data,'$.type'),'none') AS last_part_type,
          COALESCE(json_extract(p.data,'$.tool'),'') AS last_tool,
          COALESCE(json_extract(p.data,'$.state.status'),'') AS last_tool_status
        {generic_stale_from_sql}
        {RUNTIME_STALE_CURSOR_MARKER}
        ORDER BY s.time_updated DESC, s.id DESC
        LIMIT ?
        """,
        (stale_seconds,),
    )

    generic_stale_count = int(
        conn.execute(
            f"""
            {generic_stale_with_sql}
            SELECT COUNT(*)
            {generic_stale_from_sql}
            """,
            (stale_seconds,),
        ).fetchone()[0]
    )
    if page_state_output is not None:
        page_state_output.update(next_class_states)
    return findings, generic_stale_findings, generic_stale_count


def _scan_runtime_stuck_sessions(
    db_path: Path,
    stale_seconds: int,
    generic_stale_problem_threshold: int = DEFAULT_GENERIC_STALE_PROBLEM_THRESHOLD,
    *,
    now_ms: int | None = None,
    stale_cursor: dict[str, Any] | None = None,
) -> dict:
    started_at = time.perf_counter()
    cursor_applied = stale_cursor is not None
    if stale_cursor is not None:
        cursor_stale_seconds = int(stale_cursor["stale_seconds"])
        if cursor_stale_seconds != stale_seconds:
            raise ValueError("stale cursor threshold does not match scan threshold")
        scan_now_ms = int(stale_cursor["now_ms"])
    else:
        scan_now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    warnings: list[str] = []
    problems: list[str] = []
    remediation_codes: list[str] = []
    runtime_permissions = _runtime_permission_summary(db_path)
    runtime_permission_quick_fixes = _runtime_permission_quick_fixes(
        db_path, runtime_permissions
    )
    permission_status = runtime_permissions["runtime_permission_status"]
    if permission_status == "repair_required":
        warnings.append(
            "runtime database directory and artifacts should be owner-only"
        )
        remediation_codes.append("runtime_permission_repair_required")
    elif permission_status == "blocked":
        problems.append("runtime database permission safety check failed")
        remediation_codes.append("runtime_permission_check_failed")
    runtime_db_size_bytes = db_path.stat().st_size if db_path.exists() else 0
    runtime_db_wal_path = Path(f"{db_path}-wal")
    runtime_db_wal_bytes = (
        runtime_db_wal_path.stat().st_size if runtime_db_wal_path.exists() else 0
    )
    if runtime_db_size_bytes + runtime_db_wal_bytes >= RUNTIME_DB_SIZE_WARN_BYTES:
        warnings.append(
            f"runtime database footprint exceeds configured budget {RUNTIME_DB_SIZE_WARN_BYTES} bytes"
        )
        remediation_codes.append("runtime_storage_budget_exceeded")

    findings: list[dict] = []
    generic_stale_findings: list[dict] = []
    generic_stale_count = 0
    runtime_db_journal_mode: str | None = None
    runtime_db_sqlite_version: str | None = None
    runtime_db_missing_tables: list[str] = []
    runtime_db_v2_detected = False
    runtime_db_json1_available = False
    runtime_db_json1_checked = False
    runtime_db_indexes: dict[str, list[str]] = {}
    runtime_db_index_columns: dict[str, dict[str, list[str]]] = {}
    runtime_db_scan_mode = "unavailable"
    runtime_db_query_only = False
    runtime_db_snapshot_started = False
    runtime_db_scan_complete = False
    stale_pagination = empty_runtime_stale_pagination(
        cursor_applied=cursor_applied,
    )

    def add_remediation(code: str) -> None:
        if code not in remediation_codes:
            remediation_codes.append(code)

    def result() -> dict:
        runtime_db_scan_duration_ms = round(
            (time.perf_counter() - started_at) * 1000, 2
        )
        latency_warning = (
            f"runtime diagnostic scan exceeds configured latency budget {RUNTIME_DB_SCAN_WARN_MS} ms"
        )
        if (
            runtime_db_scan_duration_ms >= RUNTIME_DB_SCAN_WARN_MS
            and latency_warning not in warnings
        ):
            warnings.append(latency_warning)
        return {
            "warnings": warnings,
            "problems": problems,
            "remediation_codes": remediation_codes,
            **runtime_permissions,
            "runtime_permission_quick_fixes": runtime_permission_quick_fixes,
            "stuck_findings": findings,
            "generic_stale_findings": generic_stale_findings,
            "generic_stale_count": generic_stale_count,
            "generic_stale_problem_threshold": generic_stale_problem_threshold,
            "runtime_db_busy_timeout_ms": RUNTIME_DB_BUSY_TIMEOUT_MS,
            "runtime_db_scan_timeout_ms": RUNTIME_DB_SCAN_TIMEOUT_MS,
            "runtime_db_query_only": runtime_db_query_only,
            "runtime_db_snapshot_started": runtime_db_snapshot_started,
            "runtime_db_scan_complete": runtime_db_scan_complete,
            "runtime_db_journal_mode": runtime_db_journal_mode,
            "runtime_db_sqlite_version": runtime_db_sqlite_version,
            "runtime_db_missing_tables": runtime_db_missing_tables,
            "runtime_db_v2_detected": runtime_db_v2_detected,
            "runtime_db_json1_available": runtime_db_json1_available,
            "runtime_db_indexes": runtime_db_indexes,
            "runtime_db_index_columns": runtime_db_index_columns,
            "runtime_db_scan_mode": runtime_db_scan_mode,
            "runtime_db_size_bytes": runtime_db_size_bytes,
            "runtime_db_wal_bytes": runtime_db_wal_bytes,
            "runtime_db_size_warn_bytes": RUNTIME_DB_SIZE_WARN_BYTES,
            "runtime_db_scan_duration_ms": runtime_db_scan_duration_ms,
            **stale_pagination,
        }

    if not db_path.exists():
        warnings.append("runtime session database does not exist yet")
        return result()

    budget: _RuntimeScanBudget | None = None
    try:
        conn = _connect_runtime_database_readonly(db_path)
    except Exception as exc:
        problems.append(f"failed to open runtime session database: {exc}")
        add_remediation("runtime_db_open_failed")
        return result()

    try:
        try:
            conn.execute("PRAGMA query_only = ON")
            query_only_row = conn.execute("PRAGMA query_only").fetchone()
            runtime_db_query_only = bool(
                query_only_row is not None and int(query_only_row[0]) == 1
            )
        except Exception as exc:
            problems.append(f"failed to enable query-only runtime diagnosis: {exc}")
            add_remediation("runtime_query_only_unavailable")
            return result()
        if not runtime_db_query_only:
            problems.append("runtime database query-only mode could not be verified")
            add_remediation("runtime_query_only_unavailable")
            return result()

        budget = _RuntimeScanBudget(RUNTIME_DB_SCAN_TIMEOUT_MS)
        conn.set_progress_handler(budget.progress, RUNTIME_DB_PROGRESS_OPCODES)
        conn.execute("BEGIN")
        runtime_db_snapshot_started = True
        conn.row_factory = sqlite3.Row

        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        # A migrated V2 database can retain V1 tables. Never diagnose or repair
        # those stale tables as if they were the active V2 session store.
        runtime_db_v2_detected = _has_v2_session_schema(conn)
        journal_row = conn.execute("PRAGMA journal_mode").fetchone()
        runtime_db_journal_mode = str(journal_row[0]) if journal_row else None
        version_row = conn.execute("SELECT sqlite_version()").fetchone()
        runtime_db_sqlite_version = str(version_row[0]) if version_row else None
        runtime_db_missing_tables = sorted({"session", "message", "part"} - tables)
        runtime_db_indexes = {
            table: [str(row[1]) for row in conn.execute(f"PRAGMA index_list({table})")]
            for table in ("session", "message", "part")
            if table in tables
        }
        runtime_db_index_columns = {
            table: _runtime_index_columns(conn, table)
            for table in ("session", "message", "part")
            if table in tables
        }
        conn.create_function(
            "_runtime_scan_now_ms",
            0,
            lambda: scan_now_ms,
            deterministic=True,
        )
        try:
            json1_row = conn.execute("SELECT json_valid('{}')").fetchone()
            runtime_db_json1_checked = True
            runtime_db_json1_available = bool(json1_row and json1_row[0])
        except sqlite3.OperationalError as exc:
            if "no such function" not in str(exc).lower() or "json_valid" not in str(exc).lower():
                raise
            runtime_db_json1_checked = True
            runtime_db_json1_available = False

        if runtime_db_missing_tables:
            problems.append(
                "runtime session database is missing required table(s): "
                + ", ".join(runtime_db_missing_tables)
            )
            add_remediation("runtime_schema_incompatible")
        if runtime_db_v2_detected:
            problems.append(
                "OpenCode V2 session schema detected; legacy session scan and repair are unavailable"
            )
            add_remediation("runtime_schema_incompatible")
        if runtime_db_json1_checked and not runtime_db_json1_available:
            problems.append("runtime session database SQLite build lacks JSON1 support")
            add_remediation("runtime_json1_unavailable")

        if runtime_db_v2_detected or runtime_db_missing_tables or not runtime_db_json1_available:
            runtime_db_scan_mode = "incompatible"
        else:
            missing_index_prefixes = _missing_runtime_index_prefixes(
                runtime_db_index_columns
            )
            page_states: dict[str, dict[str, Any]] = {}
            if missing_index_prefixes:
                runtime_db_scan_mode = "legacy_fallback"
                warnings.append(
                    "runtime diagnostic indexed snapshot unavailable; using compatibility scan "
                    f"(missing index prefixes: {', '.join(missing_index_prefixes)})"
                )
                findings, generic_stale_findings, generic_stale_count = (
                    _scan_runtime_stuck_sessions_legacy_queries(
                        conn,
                        stale_seconds,
                        stale_cursor=stale_cursor,
                        page_state_output=page_states,
                    )
                )
            else:
                runtime_db_scan_mode = "indexed_snapshot"
                findings, generic_stale_findings, generic_stale_count = (
                    _scan_runtime_stuck_sessions_indexed_queries(
                        conn,
                        stale_seconds=stale_seconds,
                        now_ms=scan_now_ms,
                        stale_cursor=stale_cursor,
                        page_state_output=page_states,
                    )
                )
            stale_pagination = _runtime_stale_pagination_fields(
                db_path=db_path,
                now_ms=scan_now_ms,
                stale_seconds=stale_seconds,
                cursor_applied=cursor_applied,
                class_states=page_states,
                findings=findings,
                generic_stale_findings=generic_stale_findings,
            )
            runtime_db_scan_complete = True
    except sqlite3.DatabaseError as exc:
        findings = []
        generic_stale_findings = []
        generic_stale_count = 0
        stale_pagination = empty_runtime_stale_pagination(
            cursor_applied=cursor_applied,
        )
        if budget is not None and budget.timed_out:
            runtime_db_scan_mode = "timeout"
            problems.append(
                f"runtime session database scan exceeded {RUNTIME_DB_SCAN_TIMEOUT_MS} ms execution budget"
            )
            add_remediation("runtime_scan_timeout")
        else:
            runtime_db_scan_mode = "query_failed"
            problems.append(f"failed to query runtime session database: {exc}")
            add_remediation("runtime_query_failed")
    except Exception as exc:
        findings = []
        generic_stale_findings = []
        generic_stale_count = 0
        stale_pagination = empty_runtime_stale_pagination(
            cursor_applied=cursor_applied,
        )
        runtime_db_scan_mode = "query_failed"
        problems.append(f"failed to query runtime session database: {exc}")
        add_remediation("runtime_query_failed")
    finally:
        try:
            conn.set_progress_handler(None, 0)
        except Exception:
            pass
        try:
            if conn.in_transaction:
                conn.rollback()
        finally:
            conn.close()

    findings = _annotate_stale_findings(findings)
    generic_stale_findings = _annotate_stale_findings(generic_stale_findings)
    findings_truncated = max(0, len(findings) - MAX_RUNTIME_STALE_FINDINGS)
    generic_findings_truncated = max(
        0, len(generic_stale_findings) - MAX_RUNTIME_STALE_FINDINGS
    )
    if findings_truncated or generic_findings_truncated:
        warnings.append(
            "runtime stale findings were capped; use scoped repair or raise diagnostic limits deliberately"
        )
    findings = findings[:MAX_RUNTIME_STALE_FINDINGS]
    generic_stale_findings = generic_stale_findings[:MAX_RUNTIME_STALE_FINDINGS]

    if runtime_db_scan_complete and findings:
        problems.append(
            f"detected {len(findings)} stuck session health finding(s) older than {stale_seconds}s"
        )
    if runtime_db_scan_complete and generic_stale_count > 0:
        generic_stale_message = f"detected {generic_stale_count} stale incomplete assistant session(s) older than {stale_seconds}s"
        if generic_stale_count >= generic_stale_problem_threshold:
            problems.append(
                f"{generic_stale_message}; exceeds backlog threshold {generic_stale_problem_threshold}"
            )
        else:
            warnings.append(generic_stale_message)

    return result()


def _runtime_doctor_fields(runtime: dict[str, Any]) -> dict[str, Any]:
    names = (
        "remediation_codes",
        "stuck_findings",
        "generic_stale_findings",
        "generic_stale_count",
        "generic_stale_problem_threshold",
        "stale_findings_page_size",
        "stale_findings_page_count",
        "stale_findings_page_counts",
        "stale_findings_has_more",
        "stale_findings_truncated",
        "stale_findings_next_cursor",
        "stale_findings_cursor_applied",
        "stale_findings_pagination_complete",
        "runtime_db_busy_timeout_ms",
        "runtime_db_scan_timeout_ms",
        "runtime_db_query_only",
        "runtime_db_snapshot_started",
        "runtime_db_scan_complete",
        "runtime_db_journal_mode",
        "runtime_db_sqlite_version",
        "runtime_db_missing_tables",
        "runtime_db_v2_detected",
        "runtime_db_json1_available",
        "runtime_db_indexes",
        "runtime_db_index_columns",
        "runtime_db_scan_mode",
        "runtime_db_size_bytes",
        "runtime_db_wal_bytes",
        "runtime_db_size_warn_bytes",
        "runtime_db_scan_duration_ms",
        "runtime_permission_status",
        "runtime_permission_reason_code",
        "runtime_permission_repair_required",
        "runtime_permission_apply_allowed",
        "runtime_permission_findings",
    )
    return {name: runtime.get(name) for name in names}


def _runtime_stale_cursor_failure_payload(
    *,
    index_path: Path,
    db_path: Path,
    stale_seconds: int,
    generic_stale_problem_threshold: int,
    error: RuntimeStaleCursorError,
) -> dict[str, Any]:
    return {
        "result": "FAIL",
        "command": "doctor",
        "reason_code": error.reason_code,
        "error": str(error),
        "index_path": str(index_path),
        "runtime_db_path": str(db_path),
        "warnings": [],
        "problems": [str(error)],
        "remediation_codes": [error.reason_code],
        "stuck_findings": [],
        "generic_stale_findings": [],
        "generic_stale_count": 0,
        "generic_stale_problem_threshold": generic_stale_problem_threshold,
        "runtime_db_scan_mode": "cursor_invalid",
        "runtime_db_scan_complete": False,
        "stale_seconds": stale_seconds,
        "quick_fixes": [],
        **empty_runtime_stale_pagination(cursor_applied=False),
    }


def _repair_message_and_tool(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    message_id: str,
    part_id: str,
    expected_session_time_updated: int,
    tool_name: str,
    reason_code: str,
) -> bool:
    if (
        not session_id
        or not message_id
        or not part_id
        or expected_session_time_updated <= 0
    ):
        return False

    session_row = conn.execute(
        "SELECT time_updated FROM session WHERE id = ?",
        (session_id,),
    ).fetchone()
    if session_row is None or int(session_row["time_updated"] or 0) != int(
        expected_session_time_updated
    ):
        return False

    message_row = conn.execute(
        "SELECT data FROM message WHERE id = ? AND session_id = ?",
        (message_id, session_id),
    ).fetchone()
    part_row = conn.execute(
        "SELECT data FROM part WHERE id = ? AND session_id = ? AND message_id = ?",
        (part_id, session_id, message_id),
    ).fetchone()
    if message_row is None or part_row is None:
        return False

    now_ms = int(
        conn.execute("SELECT CAST(strftime('%s','now') * 1000 AS INT)").fetchone()[0]
    )
    message_data = json.loads(message_row["data"] or "{}")
    if not isinstance(message_data, dict):
        message_data = {}
    existing_time_payload = message_data.get("time")
    if (
        isinstance(existing_time_payload, dict)
        and existing_time_payload.get("completed") is not None
    ):
        return False
    time_payload = message_data.get("time")
    if not isinstance(time_payload, dict):
        time_payload = {}
    time_payload["completed"] = now_ms
    message_data["time"] = time_payload
    if message_data.get("error") is None:
        message_data["error"] = {
            "name": "RecoveredStaleSession",
            "message": reason_code,
        }

    part_data = json.loads(part_row["data"] or "{}")
    if not isinstance(part_data, dict):
        part_data = {}
    state_payload = part_data.get("state")
    if not isinstance(state_payload, dict):
        state_payload = {}
    if str(state_payload.get("status") or "").lower() != "running":
        return False
    state_payload["status"] = "failed"
    state_payload["reason"] = reason_code
    part_data["state"] = state_payload
    if tool_name and not part_data.get("tool"):
        part_data["tool"] = tool_name

    message_update = conn.execute(
        "UPDATE message SET data = ? WHERE id = ? AND session_id = ? AND json_extract(data,'$.time.completed') IS NULL",
        (json.dumps(message_data, separators=(",", ":")), message_id, session_id),
    )
    if message_update.rowcount != 1:
        return False
    part_update = conn.execute(
        "UPDATE part SET data = ? WHERE id = ? AND session_id = ? AND COALESCE(json_extract(data,'$.state.status'),'') = 'running'",
        (json.dumps(part_data, separators=(",", ":")), part_id, session_id),
    )
    if part_update.rowcount != 1:
        return False
    session_update = conn.execute(
        "UPDATE session SET time_updated = ? WHERE id = ? AND time_updated = ?",
        (now_ms, session_id, expected_session_time_updated),
    )
    return session_update.rowcount == 1


def _repair_stale_assistant_session(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    message_id: str,
    expected_session_time_updated: int,
    reason_code: str,
    part_id: str = "",
    expected_running_tool: bool = False,
) -> bool:
    if not session_id or not message_id or expected_session_time_updated <= 0:
        return False
    session_row = conn.execute(
        "SELECT time_updated FROM session WHERE id = ?",
        (session_id,),
    ).fetchone()
    if session_row is None or int(session_row["time_updated"] or 0) != int(
        expected_session_time_updated
    ):
        return False
    message_row = conn.execute(
        "SELECT data FROM message WHERE id = ? AND session_id = ?",
        (message_id, session_id),
    ).fetchone()
    if message_row is None:
        return False
    message_data = json.loads(message_row["data"] or "{}")
    if not isinstance(message_data, dict):
        return False
    time_payload = message_data.get("time")
    if isinstance(time_payload, dict) and time_payload.get("completed") is not None:
        return False
    now_ms = int(
        conn.execute("SELECT CAST(strftime('%s','now') * 1000 AS INT)").fetchone()[0]
    )
    if not isinstance(time_payload, dict):
        time_payload = {}
    time_payload["completed"] = now_ms
    message_data["time"] = time_payload
    if message_data.get("error") is None:
        message_data["error"] = {
            "name": "RecoveredStaleSession",
            "message": reason_code,
        }
    message_update = conn.execute(
        "UPDATE message SET data = ? WHERE id = ? AND session_id = ? AND json_extract(data,'$.time.completed') IS NULL",
        (json.dumps(message_data, separators=(",", ":")), message_id, session_id),
    )
    if message_update.rowcount != 1:
        return False
    if expected_running_tool and part_id:
        part_row = conn.execute(
            "SELECT data FROM part WHERE id = ? AND session_id = ? AND message_id = ?",
            (part_id, session_id, message_id),
        ).fetchone()
        if part_row is None:
            return False
        part_data = json.loads(part_row["data"] or "{}")
        if not isinstance(part_data, dict):
            return False
        state_payload = part_data.get("state")
        if not isinstance(state_payload, dict):
            state_payload = {}
        if str(state_payload.get("status") or "").lower() != "running":
            return False
        state_payload["status"] = "failed"
        state_payload["reason"] = reason_code
        part_data["state"] = state_payload
        part_update = conn.execute(
            "UPDATE part SET data = ? WHERE id = ? AND session_id = ? AND message_id = ? AND COALESCE(json_extract(data,'$.state.status'),'') = 'running'",
            (
                json.dumps(part_data, separators=(",", ":")),
                part_id,
                session_id,
                message_id,
            ),
        )
        if part_update.rowcount != 1:
            return False
    session_update = conn.execute(
        "UPDATE session SET time_updated = ? WHERE id = ? AND time_updated = ?",
        (now_ms, session_id, expected_session_time_updated),
    )
    return session_update.rowcount == 1


def _repair_silent_parent_after_delegation_abort(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    message_id: str,
    part_id: str,
    expected_session_time_updated: int,
    tool_name: str,
    reason_code: str,
) -> bool:
    if (
        not session_id
        or not message_id
        or not part_id
        or expected_session_time_updated <= 0
    ):
        return False
    session_row = conn.execute(
        "SELECT time_updated FROM session WHERE id = ?",
        (session_id,),
    ).fetchone()
    if session_row is None or int(session_row["time_updated"] or 0) != int(
        expected_session_time_updated
    ):
        return False
    message_row = conn.execute(
        "SELECT data FROM message WHERE id = ? AND session_id = ?",
        (message_id, session_id),
    ).fetchone()
    part_row = conn.execute(
        "SELECT data FROM part WHERE id = ? AND session_id = ? AND message_id = ?",
        (part_id, session_id, message_id),
    ).fetchone()
    if message_row is None or part_row is None:
        return False

    message_data = json.loads(message_row["data"] or "{}")
    if not isinstance(message_data, dict) or message_data.get("error") is None:
        return False
    existing_text = conn.execute(
        "SELECT 1 FROM part WHERE message_id = ? AND session_id = ? AND COALESCE(json_extract(data,'$.type'),'') = 'text' LIMIT 1",
        (message_id, session_id),
    ).fetchone()
    if existing_text is not None:
        return False

    part_data = json.loads(part_row["data"] or "{}")
    if not isinstance(part_data, dict):
        return False
    if (
        str(part_data.get("tool") or "").strip().lower()
        != str(tool_name or "task").strip().lower()
    ):
        return False
    state_payload = part_data.get("state")
    if not isinstance(state_payload, dict):
        state_payload = {}
    if str(state_payload.get("status") or "").lower() not in {"error", "failed"}:
        return False
    state_payload["reason"] = reason_code
    part_data["state"] = state_payload

    now_ms = int(
        conn.execute("SELECT CAST(strftime('%s','now') * 1000 AS INT)").fetchone()[0]
    )
    time_payload = message_data.get("time")
    if not isinstance(time_payload, dict):
        time_payload = {}
    time_payload["completed"] = now_ms
    message_data["time"] = time_payload

    message_update = conn.execute(
        "UPDATE message SET data = ? WHERE id = ? AND session_id = ?",
        (json.dumps(message_data, separators=(",", ":")), message_id, session_id),
    )
    if message_update.rowcount != 1:
        return False
    part_update = conn.execute(
        "UPDATE part SET data = ? WHERE id = ? AND session_id = ? AND message_id = ?",
        (
            json.dumps(part_data, separators=(",", ":")),
            part_id,
            session_id,
            message_id,
        ),
    )
    if part_update.rowcount != 1:
        return False
    text_part_id = f"prt_{uuid.uuid4().hex[:24]}"
    text_part_data = {
        "type": "text",
        "text": "[recovered stale delegated abort after child completion]",
        "synthetic": True,
    }
    part_columns = {
        str(row["name"]) for row in conn.execute("PRAGMA table_info(part)").fetchall()
    }
    if "time_updated" in part_columns:
        conn.execute(
            "INSERT INTO part (id, session_id, message_id, time_created, time_updated, data) VALUES (?, ?, ?, ?, ?, ?)",
            (
                text_part_id,
                session_id,
                message_id,
                now_ms,
                now_ms,
                json.dumps(text_part_data, separators=(",", ":")),
            ),
        )
    else:
        conn.execute(
            "INSERT INTO part (id, session_id, message_id, time_created, data) VALUES (?, ?, ?, ?, ?)",
            (
                text_part_id,
                session_id,
                message_id,
                now_ms,
                json.dumps(text_part_data, separators=(",", ":")),
            ),
        )
    session_update = conn.execute(
        "UPDATE session SET time_updated = ? WHERE id = ? AND time_updated = ?",
        (now_ms, session_id, expected_session_time_updated),
    )
    return session_update.rowcount == 1


def _child_session_still_terminal(
    conn: sqlite3.Connection,
    *,
    parent_session_id: str,
    child_session_id: str,
    child_message_id: str,
    expected_child_time_updated: int,
) -> bool:
    if (
        not parent_session_id
        or not child_session_id
        or not child_message_id
        or expected_child_time_updated <= 0
    ):
        return False
    session_row = conn.execute(
        "SELECT time_updated FROM session WHERE id = ? AND parent_id = ?",
        (child_session_id, parent_session_id),
    ).fetchone()
    if session_row is None or int(session_row["time_updated"] or 0) != int(
        expected_child_time_updated
    ):
        return False
    message_row = conn.execute(
        "SELECT data FROM message WHERE id = ? AND session_id = ?",
        (child_message_id, child_session_id),
    ).fetchone()
    if message_row is None:
        return False
    message_data = json.loads(message_row["data"] or "{}")
    if not isinstance(message_data, dict):
        return False
    time_payload = message_data.get("time")
    return bool(
        (isinstance(time_payload, dict) and time_payload.get("completed") is not None)
        or message_data.get("error") is not None
    )


def _child_session_still_stale_incomplete(
    conn: sqlite3.Connection,
    *,
    parent_session_id: str,
    child_session_id: str,
    child_message_id: str,
    expected_child_time_updated: int,
) -> bool:
    if (
        not parent_session_id
        or not child_session_id
        or not child_message_id
        or expected_child_time_updated <= 0
    ):
        return False
    session_row = conn.execute(
        "SELECT time_updated FROM session WHERE id = ? AND parent_id = ?",
        (child_session_id, parent_session_id),
    ).fetchone()
    if session_row is None or int(session_row["time_updated"] or 0) != int(
        expected_child_time_updated
    ):
        return False
    message_row = conn.execute(
        "SELECT data FROM message WHERE id = ? AND session_id = ?",
        (child_message_id, child_session_id),
    ).fetchone()
    if message_row is None:
        return False
    message_data = json.loads(message_row["data"] or "{}")
    if not isinstance(message_data, dict):
        return False
    if message_data.get("error") is not None:
        return False
    time_payload = message_data.get("time")
    return not (
        isinstance(time_payload, dict) and time_payload.get("completed") is not None
    )


def _backup_runtime_database(db_path: Path) -> Path:
    """Create a private, no-clobber SQLite backup before runtime repair."""
    backup_path = db_path.with_name(f"{db_path.name}.pre-repair-{uuid.uuid4().hex}.sqlite3")
    required_flags = ("O_DIRECTORY", "O_NOFOLLOW", "O_CLOEXEC")
    if os.name != "posix" or not all(hasattr(os, flag) for flag in required_flags):
        raise sqlite3.OperationalError("private descriptor-bound runtime backup is unavailable")
    created = False
    try:
        # Load the backup machinery before creating any artifact. Inspection
        # and repair previews do not need the snapshot workers.
        from runtime_history_snapshot import (  # type: ignore
            _run_online_backup,
            _validate_snapshot_database,
        )

        with contextlib.ExitStack() as resources:
            source_inspection = inspect_sidecar(db_path, target="runtime_db")
            if source_inspection.state not in {"private", "repairable"}:
                raise sqlite3.OperationalError("pre-repair backup source is unsafe or unverified")
            source = _connect_runtime_database_readonly(db_path)
            resources.callback(source.close)
            parent_fd = os.open(
                db_path.parent,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
            )
            resources.callback(os.close, parent_fd)
            parent = os.fstat(parent_fd)
            if (
                not stat.S_ISDIR(parent.st_mode)
                or parent.st_uid != os.geteuid()
                or stat.S_IMODE(parent.st_mode) & 0o022
            ):
                raise sqlite3.OperationalError("pre-repair backup parent is unsafe")
            descriptor = os.open(
                backup_path.name,
                os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                0o600,
                dir_fd=parent_fd,
            )
            created = True
            resources.callback(os.close, descriptor)
            os.fchmod(descriptor, 0o600)
            original = os.fstat(descriptor)
            if (
                not stat.S_ISREG(original.st_mode)
                or original.st_uid != os.geteuid()
                or original.st_nlink != 1
                or stat.S_IMODE(original.st_mode) != 0o600
            ):
                raise sqlite3.OperationalError("pre-repair backup file is unsafe")
            _run_online_backup(source, descriptor)
            _validate_snapshot_database(descriptor, "quick_check")
            os.fsync(descriptor)
            current = os.stat(backup_path.name, dir_fd=parent_fd, follow_symlinks=False)
            current_parent = os.stat(db_path.parent, follow_symlinks=False)
            opened_parent = os.fstat(parent_fd)
            opened = os.fstat(descriptor)
            if (
                (current_parent.st_dev, current_parent.st_ino) != (parent.st_dev, parent.st_ino)
                or (opened_parent.st_dev, opened_parent.st_ino) != (parent.st_dev, parent.st_ino)
                or not stat.S_ISDIR(current_parent.st_mode)
                or current_parent.st_uid != os.geteuid()
                or stat.S_IMODE(current_parent.st_mode) & 0o022
                or stat.S_IMODE(opened_parent.st_mode) & 0o022
                or (current.st_dev, current.st_ino) != (original.st_dev, original.st_ino)
                or (opened.st_dev, opened.st_ino) != (original.st_dev, original.st_ino)
                or not stat.S_ISREG(current.st_mode)
                or not stat.S_ISREG(opened.st_mode)
                or current.st_uid != os.geteuid()
                or opened.st_uid != os.geteuid()
                or current.st_nlink != 1
                or opened.st_nlink != 1
                or stat.S_IMODE(current.st_mode) != 0o600
                or stat.S_IMODE(opened.st_mode) != 0o600
            ):
                raise sqlite3.OperationalError("pre-repair backup identity changed")
            os.fsync(parent_fd)
            return backup_path
    except Exception as exc:
        if created:
            raise sqlite3.OperationalError(
                f"pre-repair backup failed; an unverified artifact may remain at {backup_path}: {exc}"
            ) from exc
        if isinstance(exc, sqlite3.Error):
            raise
        raise sqlite3.OperationalError("private pre-repair backup could not be created") from exc


def _runtime_repair_source_identity(db_path: Path) -> tuple[int, int, int, int, int] | None:
    """Observe source identity and permissions without claiming an atomic binding."""
    try:
        summary = _runtime_permission_summary(db_path)
        source = inspect_sidecar(db_path, target="runtime_db")
        snapshot = source.snapshot
        if (
            summary.get("runtime_permission_status") not in {"private", "repair_required"}
            or source.state not in {"private", "repairable"}
            or snapshot is None
        ):
            return None
        return snapshot.dev, snapshot.ino, snapshot.uid, snapshot.nlink, snapshot.mode
    except (SidecarSecurityError, OSError, ValueError):
        return None


def _repair_runtime_stuck_sessions(
    db_path: Path,
    stale_seconds: int,
    apply_changes: bool,
    include_generic: bool,
    scope_session_id: str | None = None,
) -> dict:
    repairs: list[dict] = []
    repairable_issue_types = {
        "parent_child_mismatch",
        "silent_parent_after_delegation_abort",
        "stale_delegated_child_runtime_recovery_missed",
        "stale_running_tool",
    }
    initial_source_identity = (
        _runtime_repair_source_identity(db_path) if apply_changes else None
    )
    scan = _scan_runtime_stuck_sessions(db_path, stale_seconds)

    def collect_candidates(current_scan: dict) -> list[dict]:
        current_candidates = [
            finding
            for finding in (current_scan["stuck_findings"] or [])
            if str(finding.get("issue_type") or "") in repairable_issue_types
        ]
        if include_generic:
            current_candidates.extend(current_scan.get("generic_stale_findings") or [])
        if scope_session_id:
            current_candidates = [
                finding
                for finding in current_candidates
                if scope_session_id
                in {
                    str(finding.get("session_id") or ""),
                    str(finding.get("parent_session_id") or ""),
                    str(finding.get("child_session_id") or ""),
                }
            ]
        deduplicated: dict[tuple[str, str, str, str], dict] = {}
        parent_issue_types = {
            "parent_child_mismatch",
            "silent_parent_after_delegation_abort",
            "stale_delegated_child_runtime_recovery_missed",
        }
        for finding in current_candidates:
            issue_type = str(finding.get("issue_type") or "")
            if issue_type in parent_issue_types:
                key = (
                    "parent",
                    str(finding.get("parent_session_id") or ""),
                    str(finding.get("parent_message_id") or ""),
                    str(finding.get("parent_part_id") or ""),
                )
            else:
                key = (
                    "session",
                    str(finding.get("session_id") or ""),
                    str(finding.get("message_id") or ""),
                    str(finding.get("part_id") or ""),
                )
            deduplicated.setdefault(key, finding)
        return list(deduplicated.values())

    # An incomplete scan cannot authorize writes, even if it contains findings.
    candidate_findings = (
        collect_candidates(scan) if scan.get("runtime_db_scan_complete") is True else []
    )
    # Scoping can suppress findings outside the target, not an incomplete scan.
    if scan.get("runtime_db_scan_complete") is not True:
        base_problems = list(
            scan.get("problems") or ["runtime session database scan did not complete"]
        )
    else:
        base_problems = scan["problems"] if not scope_session_id else []
    unsafe_runtime = apply_changes and (
        initial_source_identity is None
        or scan.get("runtime_permission_status") not in {"private", "repair_required"}
    )
    if unsafe_runtime:
        base_problems = [
            *base_problems,
            "stale repair refused: runtime filesystem safety is blocked or unverified",
        ]
    missing_after_scan = apply_changes and bool(candidate_findings) and not db_path.exists()
    if missing_after_scan:
        base_problems = [*base_problems, "runtime session database disappeared after scan"]
    if not apply_changes or not candidate_findings or missing_after_scan or unsafe_runtime:
        return {
            "warnings": scan["warnings"],
            "problems": base_problems,
            "candidate_count": len(candidate_findings),
            "repaired_count": 0,
            "repairs": repairs,
            "preview": candidate_findings,
            "backup_path": None,
            "runtime_permission_status": scan.get("runtime_permission_status"),
        }

    source_identity = _runtime_repair_source_identity(db_path)
    if source_identity is None or source_identity != initial_source_identity:
        return {
            "warnings": scan["warnings"],
            "problems": [*base_problems, "stale repair refused: runtime source identity is unverified"],
            "candidate_count": len(candidate_findings),
            "repaired_count": 0,
            "repairs": repairs,
            "preview": candidate_findings,
            "backup_path": None,
        }
    try:
        backup_path = _backup_runtime_database(db_path)
    except sqlite3.DatabaseError as exc:
        return {
            "warnings": scan["warnings"],
            "problems": [*base_problems, f"failed to back up runtime session database: {exc}"],
            "candidate_count": len(candidate_findings),
            "repaired_count": 0,
            "repairs": repairs,
            "preview": candidate_findings,
            "backup_path": None,
        }
    if _runtime_repair_source_identity(db_path) != source_identity:
        return {
            "warnings": scan["warnings"],
            "problems": [*base_problems, "stale repair refused: runtime source identity changed after backup"],
            "candidate_count": len(candidate_findings),
            "repaired_count": 0,
            "repairs": repairs,
            "preview": candidate_findings,
            "backup_path": str(backup_path),
        }
    try:
        conn = _connect_runtime_database_writable(db_path)
    except (sqlite3.DatabaseError, OSError) as exc:
        return {
            "warnings": scan["warnings"],
            "problems": [*base_problems, f"failed to open runtime session database for repair: {exc}"],
            "candidate_count": len(candidate_findings),
            "repaired_count": 0,
            "repairs": repairs,
            "preview": candidate_findings,
            "backup_path": str(backup_path),
        }
    try:
        if _runtime_repair_source_identity(db_path) != source_identity:
            return {
                "warnings": scan["warnings"],
                "problems": [*base_problems, "stale repair refused: runtime source identity changed while opening writer"],
                "candidate_count": len(candidate_findings),
                "repaired_count": 0,
                "repairs": repairs,
                "preview": candidate_findings,
                "backup_path": str(backup_path),
            }
        conn.row_factory = sqlite3.Row
        remaining_candidates = candidate_findings
        for _round in range(20):
            if not remaining_candidates:
                break
            progress_this_round = 0
            round_repairs: list[dict] = []
            conn.execute("BEGIN IMMEDIATE")
            if _has_v2_session_schema(conn):
                raise sqlite3.OperationalError(
                    "OpenCode V2 session schema detected; legacy repair refused"
                )
            for candidate_index, finding in enumerate(remaining_candidates):
                # Savepoint identifiers cannot be bound parameters; keep them internal and fixed-format.
                savepoint_name = f"repair_{candidate_index}"
                conn.execute(f"SAVEPOINT {savepoint_name}")
                repaired = False
                issue_type = str(finding.get("issue_type") or "")
                if issue_type == "parent_child_mismatch":
                    session_id = str(finding.get("parent_session_id") or "")
                    if not _child_session_still_terminal(
                        conn,
                        parent_session_id=session_id,
                        child_session_id=str(finding.get("child_session_id") or ""),
                        child_message_id=str(finding.get("child_message_id") or ""),
                        expected_child_time_updated=int(
                            finding.get("child_time_updated") or 0
                        ),
                    ):
                        conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint_name}")
                        conn.execute(f"RELEASE SAVEPOINT {savepoint_name}")
                        continue
                    repaired = _repair_message_and_tool(
                        conn,
                        session_id=session_id,
                        message_id=str(finding.get("parent_message_id") or ""),
                        part_id=str(finding.get("parent_part_id") or ""),
                        expected_session_time_updated=int(
                            finding.get("parent_time_updated") or 0
                        ),
                        tool_name=str(finding.get("parent_last_tool") or "task"),
                        reason_code="stale_parent_reconciled_from_child_completion",
                    )
                    if repaired:
                        round_repairs.append(
                            {
                                "issue_type": issue_type,
                                "parent_session_id": session_id,
                                "child_session_id": finding.get("child_session_id"),
                                "tool": finding.get("parent_last_tool") or "task",
                            }
                        )
                elif issue_type == "silent_parent_after_delegation_abort":
                    session_id = str(finding.get("parent_session_id") or "")
                    if not _child_session_still_terminal(
                        conn,
                        parent_session_id=session_id,
                        child_session_id=str(finding.get("child_session_id") or ""),
                        child_message_id=str(finding.get("child_message_id") or ""),
                        expected_child_time_updated=int(
                            finding.get("child_time_updated") or 0
                        ),
                    ):
                        conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint_name}")
                        conn.execute(f"RELEASE SAVEPOINT {savepoint_name}")
                        continue
                    repaired = _repair_silent_parent_after_delegation_abort(
                        conn,
                        session_id=session_id,
                        message_id=str(finding.get("parent_message_id") or ""),
                        part_id=str(finding.get("parent_part_id") or ""),
                        expected_session_time_updated=int(
                            finding.get("parent_time_updated") or 0
                        ),
                        tool_name=str(finding.get("parent_last_tool") or "task"),
                        reason_code="silent_parent_after_delegation_abort_repaired",
                    )
                    if repaired:
                        round_repairs.append(
                            {
                                "issue_type": issue_type,
                                "parent_session_id": session_id,
                                "child_session_id": finding.get("child_session_id"),
                                "tool": finding.get("parent_last_tool") or "task",
                            }
                        )
                elif issue_type == "stale_delegated_child_runtime_recovery_missed":
                    session_id = str(finding.get("parent_session_id") or "")
                    if not _child_session_still_stale_incomplete(
                        conn,
                        parent_session_id=session_id,
                        child_session_id=str(finding.get("child_session_id") or ""),
                        child_message_id=str(finding.get("child_message_id") or ""),
                        expected_child_time_updated=int(
                            finding.get("child_time_updated") or 0
                        ),
                    ):
                        conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint_name}")
                        conn.execute(f"RELEASE SAVEPOINT {savepoint_name}")
                        continue
                    repaired = _repair_message_and_tool(
                        conn,
                        session_id=session_id,
                        message_id=str(finding.get("parent_message_id") or ""),
                        part_id=str(finding.get("parent_part_id") or ""),
                        expected_session_time_updated=int(
                            finding.get("parent_time_updated") or 0
                        ),
                        tool_name=str(finding.get("parent_last_tool") or "task"),
                        reason_code="stale_delegated_child_runtime_recovery_missed",
                    )
                    if repaired:
                        round_repairs.append(
                            {
                                "issue_type": issue_type,
                                "parent_session_id": session_id,
                                "child_session_id": finding.get("child_session_id"),
                                "tool": finding.get("parent_last_tool") or "task",
                            }
                        )
                elif issue_type == "stale_running_tool":
                    session_id = str(finding.get("session_id") or "")
                    repaired = _repair_message_and_tool(
                        conn,
                        session_id=session_id,
                        message_id=str(finding.get("message_id") or ""),
                        part_id=str(finding.get("part_id") or ""),
                        expected_session_time_updated=int(
                            finding.get("session_time_updated") or 0
                        ),
                        tool_name=str(finding.get("last_tool") or ""),
                        reason_code="stale_running_tool_repaired",
                    )
                    if repaired:
                        round_repairs.append(
                            {
                                "issue_type": issue_type,
                                "session_id": session_id,
                                "tool": finding.get("last_tool") or "",
                            }
                        )
                elif issue_type == "generic_stale_incomplete_assistant":
                    session_id = str(finding.get("session_id") or "")
                    repaired = _repair_stale_assistant_session(
                        conn,
                        session_id=session_id,
                        message_id=str(finding.get("message_id") or ""),
                        expected_session_time_updated=int(
                            finding.get("session_time_updated") or 0
                        ),
                        reason_code="generic_stale_incomplete_assistant_repaired",
                        part_id=str(finding.get("part_id") or ""),
                        expected_running_tool=bool(
                            str(finding.get("last_part_type") or "") == "tool"
                            and str(finding.get("last_tool_status") or "") == "running"
                        ),
                    )
                    if repaired:
                        round_repairs.append(
                            {
                                "issue_type": issue_type,
                                "session_id": session_id,
                                "tool": finding.get("last_tool") or "",
                            }
                        )
                if not repaired:
                    conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint_name}")
                else:
                    progress_this_round += 1
                conn.execute(f"RELEASE SAVEPOINT {savepoint_name}")
            conn.commit()
            repairs.extend(round_repairs)
            if progress_this_round <= 0:
                break
            scan = _scan_runtime_stuck_sessions(db_path, stale_seconds)
            if scan.get("runtime_db_scan_complete") is not True:
                break
            remaining_candidates = collect_candidates(scan)
    except sqlite3.DatabaseError as exc:
        conn.rollback()
        return {
            "warnings": scan["warnings"],
            "problems": [
                *scan["problems"],
                f"failed to repair runtime session database: {exc}",
            ],
            "candidate_count": len(candidate_findings),
            "repaired_count": len(repairs),
            "repairs": repairs,
            "preview": candidate_findings,
            "backup_path": str(backup_path),
        }
    finally:
        conn.close()

    # A post-commit rescan can encounter a migrated schema or other failure.
    # Preserve that evidence instead of reporting the earlier repair as fully verified.
    problems = (
        list(scan.get("problems") or ["runtime session database rescan did not complete"])
        if scan.get("runtime_db_scan_complete") is not True
        else []
    )
    if len(repairs) != len(candidate_findings):
        problems.append(
            f"repaired {len(repairs)} of {len(candidate_findings)} stale finding(s); rerun doctor before trusting the result"
        )

    return {
        "warnings": scan["warnings"],
        "problems": problems,
        "candidate_count": len(candidate_findings),
        "repaired_count": len(repairs),
        "repairs": repairs,
        "preview": candidate_findings,
        "backup_path": str(backup_path),
    }


def _find_unique_indexed_session(
    rows: list[dict], target_id: str
) -> tuple[dict | None, bool]:
    match = None
    for row in rows:
        if row.get("session_id") != target_id:
            continue
        if match is not None:
            return None, True
        match = row
    return match, False


def _duplicate_index_id_failure(command: str, index_path: Path) -> dict:
    return {
        "result": "FAIL",
        "command": command,
        "reason_code": "session_index_duplicate_id",
        "error": "multiple session-index entries match the selected ID",
        "index_path": str(index_path),
    }


def _resolve_current_session(rows: list[dict]) -> tuple[dict | None, str]:
    explicit = os.environ.get("OPENCODE_SESSION_ID", "").strip()
    cwd = str(Path.cwd())
    cwd_rows = [row for row in rows if str(row.get("cwd") or "") == cwd]

    if explicit:
        selected = next(
            (row for row in cwd_rows if str(row.get("session_id") or "") == explicit),
            None,
        )
        if selected is None:
            selected = next(
                (row for row in rows if str(row.get("session_id") or "") == explicit),
                None,
            )
        if isinstance(selected, dict):
            return selected, "env+index"
        return {"session_id": explicit, "cwd": cwd}, "env_only"
    if cwd_rows:
        return cwd_rows[0], "cwd_latest"
    if rows:
        return rows[0], "index_latest"
    return None, ""


def _command_current(argv: list[str], index_path: Path) -> int:
    json_output = "--json" in argv
    args = [arg for arg in argv if arg != "--json"]
    if args:
        return _usage()

    cwd = str(Path.cwd())
    try:
        rows = _session_rows(_load_index(index_path))
    except Exception as exc:
        return _emit(
            {
                "result": "FAIL",
                "command": "current",
                "index_path": str(index_path),
                **_index_failure_fields(exc),
            },
            json_output,
        )

    selected, source = _resolve_current_session(rows)
    if not isinstance(selected, dict):
        return _emit(
            {
                "result": "FAIL",
                "command": "current",
                "error": "no indexed session found for current workspace",
                "index_path": str(index_path),
                "cwd": cwd,
            },
            json_output,
        )

    selected_id = selected.get("session_id")
    if (
        isinstance(selected_id, str)
        and _find_unique_indexed_session(rows, selected_id)[1]
    ):
        return _emit(_duplicate_index_id_failure("current", index_path), json_output)

    return _emit(
        {
            "result": "PASS",
            "command": "current",
            "index_path": str(index_path),
            "source": source,
            "session": selected,
        },
        json_output,
    )


def _command_list(argv: list[str], index_path: Path) -> int:
    json_output = "--json" in argv
    try:
        limit = _parse_limit(argv)
        rows = _session_rows(_load_index(index_path))[:limit]
    except Exception as exc:
        return _emit(
            {
                "result": "FAIL",
                "command": "list",
                "index_path": str(index_path),
                **_index_failure_fields(exc),
            },
            json_output,
        )
    return _emit(
        {
            "result": "PASS",
            "command": "list",
            "index_path": str(index_path),
            "count": len(rows),
            "sessions": rows,
        },
        json_output,
    )


def _command_show(argv: list[str], index_path: Path) -> int:
    json_output = "--json" in argv
    args = [arg for arg in argv if arg != "--json"]
    if not args:
        return _usage()
    target_id = args[0]
    try:
        rows = _session_rows(_load_index(index_path))
    except Exception as exc:
        return _emit(
            {
                "result": "FAIL",
                "command": "show",
                "index_path": str(index_path),
                **_index_failure_fields(exc),
            },
            json_output,
        )
    match, duplicate = _find_unique_indexed_session(rows, target_id)
    if duplicate:
        return _emit(_duplicate_index_id_failure("show", index_path), json_output)
    if not isinstance(match, dict):
        return _emit(
            {
                "result": "FAIL",
                "command": "show",
                "error": f"session not found: {target_id}",
                "index_path": str(index_path),
            },
            json_output,
        )
    return _emit(
        {
            "result": "PASS",
            "command": "show",
            "index_path": str(index_path),
            "session": match,
        },
        json_output,
    )


def _redaction_enabled(argv: list[str]) -> bool:
    return "--redact" in argv or os.environ.get(
        "MY_OPENCODE_SESSION_REDACT_DEFAULT", ""
    ).lower() in {"1", "true", "yes"}


def _redacted_timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 64:
        return None
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value


def _redacted_event_count(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _redact_session_record(record: dict) -> dict:
    return {
        "started_at": _redacted_timestamp(record.get("started_at")),
        "last_event_at": _redacted_timestamp(record.get("last_event_at")),
        "event_count": _redacted_event_count(record.get("event_count")),
    }


def _redacted_failure(command: str, error_code: str) -> dict:
    return {
        "result": "FAIL",
        "command": command,
        "redacted": True,
        "error_code": error_code,
    }


def _command_search(argv: list[str], index_path: Path) -> int:
    json_output = "--json" in argv
    redact = _redaction_enabled(argv)
    args = [arg for arg in argv if arg not in {"--json", "--redact"}]
    if not args:
        if redact:
            return _emit(
                _redacted_failure("search", "session_search_query_required"),
                json_output,
            )
        return _usage()
    query = args[0].strip().lower()
    try:
        limit = _parse_limit(argv)
        rows = _session_rows(_load_index(index_path))
    except Exception as exc:
        if redact:
            return _emit(
                _redacted_failure("search", "session_index_unavailable"),
                json_output,
            )
        return _emit(
            {
                "result": "FAIL",
                "command": "search",
                "index_path": str(index_path),
                **_index_failure_fields(exc),
            },
            json_output,
        )
    matches = [
        row
        for row in rows
        if query in str(row.get("session_id", "")).lower()
        or query in str(row.get("cwd", "")).lower()
        or query in str(row.get("last_reason", "")).lower()
    ][:limit]
    if redact:
        return _emit(
            {
                "result": "PASS",
                "command": "search",
                "redacted": True,
                "count": len(matches),
                "sessions": [_redact_session_record(row) for row in matches],
            },
            json_output,
        )
    return _emit(
        {
            "result": "PASS",
            "command": "search",
            "index_path": str(index_path),
            "query": query,
            "count": len(matches),
            "redacted": False,
            "sessions": matches,
        },
        json_output,
    )


def _command_doctor(argv: list[str], index_path: Path) -> int:
    try:
        options = _parse_doctor_options(argv)
    except ValueError:
        return _usage()
    json_output = bool(options["json_output"])
    db_path = Path(options["db_path"])
    stale_seconds = int(options["stale_seconds"])
    generic_stale_problem_threshold = int(
        options["generic_stale_problem_threshold"]
    )
    stale_cursor: dict[str, Any] | None = None
    raw_stale_cursor = options["stale_cursor"]
    if isinstance(raw_stale_cursor, str):
        try:
            stale_cursor = decode_runtime_stale_cursor(
                raw_stale_cursor,
                db_path=db_path,
                explicit_stale_seconds=stale_seconds
                if options["stale_seconds_explicit"]
                else None,
            )
        except RuntimeStaleCursorError as exc:
            return _emit(
                _runtime_stale_cursor_failure_payload(
                    index_path=index_path,
                    db_path=db_path,
                    stale_seconds=stale_seconds,
                    generic_stale_problem_threshold=generic_stale_problem_threshold,
                    error=exc,
                ),
                True,
            )
        stale_seconds = int(stale_cursor["stale_seconds"])
    warnings: list[str] = []
    problems: list[str] = []
    sidecar_findings, alias_error = _inspect_active_sidecars(index_path)
    index_sidecar = next(
        (item for item in sidecar_findings if item.get("target") == "index"),
        _blocked_inspection("index", index_path, "session_sidecar_unsafe_target"),
    )
    index_state = str(index_sidecar.get("state") or "blocked")
    index_permission_mode = index_sidecar.get("before_mode")
    repair_needed = any(
        item.get("state") == "repairable" for item in sidecar_findings
    )
    sidecar_reason_code = (
        alias_error.reason_code
        if alias_error is not None
        else next(
            (
                str(item.get("reason_code"))
                for item in sidecar_findings
                if item.get("state") == "blocked" and item.get("reason_code")
            ),
            None,
        )
    )
    sidecar_quick_fixes = (
        ["/session repair-sidecars --json"] if repair_needed else []
    )
    if alias_error is not None:
        problems.append("session sidecar paths are aliased or unsafe")
    for finding in sidecar_findings:
        target = str(finding.get("target") or "sidecar")
        state = str(finding.get("state") or "blocked")
        if state == "repairable":
            if target == "index":
                warnings.append("session index permissions should be 0600")
            else:
                warnings.append(f"{target} sidecar permissions should be 0600")
        elif state == "blocked":
            problems.append(f"{target} sidecar safety check failed")
        elif state == "missing" and target == "digest":
            warnings.append("digest does not exist yet; run /digest run first")
    runtime = _scan_runtime_stuck_sessions(
        db_path,
        stale_seconds,
        generic_stale_problem_threshold,
        stale_cursor=stale_cursor,
    )
    warnings.extend(runtime["warnings"])
    problems.extend(runtime["problems"])
    runtime_permission_quick_fixes = list(
        runtime.get("runtime_permission_quick_fixes") or []
    )
    if index_state == "missing":
        warnings.append("session index does not exist yet; run /digest run first")
        return _emit(
            {
                "result": "PASS" if not problems else "FAIL",
                "command": "doctor",
                "index_path": str(index_path),
                "runtime_db_path": str(db_path),
                "runtime_db_candidates": [str(candidate) for candidate in _runtime_db_candidates()],
                "exists": False,
                "index_permission_mode": index_permission_mode,
                "sidecar_findings": sidecar_findings,
                "sidecar_reason_code": sidecar_reason_code,
                "warnings": warnings,
                "problems": problems,
                **_runtime_doctor_fields(runtime),
                "count": 0,
                "stale_seconds": stale_seconds,
                "quick_fixes": sidecar_quick_fixes
                + runtime_permission_quick_fixes,
            },
            json_output,
        )
    try:
        index = _load_index(index_path)
    except Exception as exc:
        return _emit(
            {
                "result": "FAIL",
                "command": "doctor",
                "index_path": str(index_path),
                "runtime_db_path": str(db_path),
                "runtime_db_candidates": [str(candidate) for candidate in _runtime_db_candidates()],
                "exists": True,
                "index_permission_mode": index_permission_mode,
                "sidecar_findings": sidecar_findings,
                "sidecar_reason_code": sidecar_reason_code,
                "warnings": warnings,
                "problems": problems,
                **_runtime_doctor_fields(runtime),
                "count": 0,
                "stale_seconds": stale_seconds,
                "quick_fixes": sidecar_quick_fixes
                + runtime_permission_quick_fixes,
                **_index_failure_fields(exc),
            },
            json_output,
        )
    rows = _session_rows(index)
    if not rows:
        warnings.append("session index exists but no sessions are recorded yet")
    diagnosis_quick_fixes: list[str] = []
    if problems:
        diagnosis_quick_fixes = [
            "/doctor run",
            f"/session doctor --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds} --generic-stale-problem-threshold {generic_stale_problem_threshold} --json",
        ]
        if runtime.get("runtime_db_scan_complete") is True:
            diagnosis_quick_fixes.extend([
                f"/session repair-stale --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds} --json",
                f"/session repair-stale --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds} --include-generic --json",
            ])
    return _emit(
        {
            "result": "PASS" if not problems else "FAIL",
            "command": "doctor",
            "index_path": str(index_path),
            "runtime_db_path": str(db_path),
            "runtime_db_candidates": [str(candidate) for candidate in _runtime_db_candidates()],
            "exists": True,
            "index_permission_mode": index_permission_mode,
            "sidecar_findings": sidecar_findings,
            "sidecar_reason_code": sidecar_reason_code,
            "warnings": warnings,
            "problems": problems,
            **_runtime_doctor_fields(runtime),
            "count": len(rows),
            "stale_seconds": stale_seconds,
            "quick_fixes": diagnosis_quick_fixes + sidecar_quick_fixes + runtime_permission_quick_fixes,
        },
        json_output,
    )


def _command_handoff(argv: list[str], index_path: Path) -> int:
    json_output = "--json" in argv
    redact = _redaction_enabled(argv)
    args = [arg for arg in argv if arg not in {"--json", "--redact"}]
    target_id: str | None = None
    launch_cwd: str | None = None
    fork = False
    cursor = 0
    while cursor < len(args):
        token = args[cursor]
        if token == "--id":
            if cursor + 1 >= len(args):
                if redact:
                    return _emit(
                        _redacted_failure(
                            "handoff", "session_handoff_arguments_invalid"
                        ),
                        json_output,
                    )
                return _usage()
            target_id = args[cursor + 1]
            cursor += 2
            continue
        if token == "--launch-cwd":
            if cursor + 1 >= len(args):
                if redact:
                    return _emit(
                        _redacted_failure(
                            "handoff", "session_handoff_arguments_invalid"
                        ),
                        json_output,
                    )
                return _usage()
            launch_cwd = args[cursor + 1]
            cursor += 2
            continue
        if token == "--fork":
            fork = True
            cursor += 1
            continue
        if redact:
            return _emit(
                _redacted_failure("handoff", "session_handoff_arguments_invalid"),
                json_output,
            )
        return _usage()

    try:
        rows = _session_rows(_load_index(index_path))
    except Exception as exc:
        if redact:
            return _emit(
                _redacted_failure("handoff", "session_index_unavailable"),
                json_output,
            )
        return _emit(
            {
                "result": "FAIL",
                "command": "handoff",
                "index_path": str(index_path),
                **_index_failure_fields(exc),
            },
            json_output,
        )

    if not rows and not target_id:
        if redact:
            return _emit(
                _redacted_failure("handoff", "session_index_empty"),
                json_output,
            )
        return _emit(
            {
                "result": "FAIL",
                "command": "handoff",
                "error": "no indexed sessions found; run /digest run first",
                "index_path": str(index_path),
            },
            json_output,
        )
    selected, source = _resolve_current_session(rows)
    if target_id:
        selected_match = next(
            (row for row in rows if str(row.get("session_id")) == target_id),
            None,
        )
        if not isinstance(selected_match, dict):
            if redact:
                return _emit(
                    _redacted_failure("handoff", "session_not_found"),
                    json_output,
                )
            return _emit(
                {
                    "result": "FAIL",
                    "command": "handoff",
                    "error": f"session not found: {target_id}",
                    "index_path": str(index_path),
                },
                json_output,
            )
        selected = selected_match
    else:
        if source == "env_only":
            if redact:
                return _emit(
                    _redacted_failure("handoff", "session_not_indexed"),
                    json_output,
                )
            return _emit(
                {
                    "result": "FAIL",
                    "command": "handoff",
                    "error": "active runtime session is not indexed yet; inspect the index and digest before running /digest run",
                    "index_path": str(index_path),
                },
                json_output,
            )
        if not isinstance(selected, dict):
            selected = rows[0] if rows else {}

    selected_id = selected.get("session_id")
    if (
        isinstance(selected_id, str)
        and _find_unique_indexed_session(rows, selected_id)[1]
    ):
        if redact:
            return _emit(
                _redacted_failure("handoff", "session_index_unavailable"), json_output
            )
        return _emit(_duplicate_index_id_failure("handoff", index_path), json_output)

    if redact:
        projected = _redact_session_record(selected)
        return _emit(
            {
                "result": "PASS",
                "command": "handoff",
                "redacted": True,
                **projected,
            },
            json_output,
        )

    digest_path = _digest_path()
    try:
        digest = _load_digest(digest_path)
    except SidecarSecurityError as exc:
        return _emit(
            {
                "result": "FAIL",
                "command": "handoff",
                "digest_path": str(digest_path),
                **_sidecar_failure_fields(exc),
            },
            json_output,
        )
    raw_git = digest.get("git")
    git: dict = raw_git if isinstance(raw_git, dict) else {}
    raw_plan = digest.get("plan_execution")
    plan: dict = raw_plan if isinstance(raw_plan, dict) else {}
    plan_status = str(plan.get("status") or "idle")

    next_actions = [
        "/doctor run",
        "/session show <session_id> --json",
    ]
    if plan_status not in {"idle", "completed"}:
        next_actions.insert(0, "/autoflow status --json")

    resolved_launch_cwd = launch_cwd or selected.get("cwd")
    launch_command = ""
    resume_command = ""
    if isinstance(resolved_launch_cwd, str) and resolved_launch_cwd.strip():
        quoted_cwd = shlex.quote(resolved_launch_cwd)
        launch_command = f"opencode {quoted_cwd}"
        resume_command = f"opencode {quoted_cwd} --session {shlex.quote(str(selected.get('session_id') or ''))}"
        if fork:
            resume_command = f"{resume_command} --fork"
        next_actions.insert(0, launch_command)
        next_actions.insert(1, resume_command)

    payload = {
        "result": "PASS",
        "command": "handoff",
        "redacted": False,
        "session_id": selected.get("session_id"),
        "cwd": selected.get("cwd"),
        "launch_cwd": resolved_launch_cwd,
        "started_at": selected.get("started_at"),
        "last_event_at": selected.get("last_event_at"),
        "event_count": selected.get("event_count"),
        "last_reason": selected.get("last_reason"),
        "digest_path": str(digest_path),
        "git_branch": git.get("branch"),
        "git_status_count": git.get("status_count"),
        "plan_status": plan_status,
        "launch_command": launch_command,
        "resume_command": resume_command,
        "fork": fork,
        "next_actions": next_actions,
    }
    return _emit(payload, json_output)


def _parse_snapshot_runtime_options(
    argv: list[str],
) -> tuple[bool, bool, Path, Path] | None:
    from runtime_history_snapshot import default_runtime_snapshot_output_dir  # type: ignore

    if argv.count("--json") > 1 or argv.count("--full-integrity-check") > 1:
        return None
    json_output = "--json" in argv
    full_integrity_check = "--full-integrity-check" in argv
    db_path = resolve_runtime_db_path()
    output_dir = default_runtime_snapshot_output_dir()
    seen_values: set[str] = set()
    cursor = 0
    while cursor < len(argv):
        token = argv[cursor]
        if token in {"--json", "--full-integrity-check"}:
            cursor += 1
            continue
        if token not in {"--db-path", "--output-dir"} or token in seen_values:
            return None
        if cursor + 1 >= len(argv) or argv[cursor + 1].startswith("--"):
            return None
        seen_values.add(token)
        value = Path(argv[cursor + 1]).expanduser()
        if token == "--db-path":
            db_path = value
        else:
            output_dir = value
        cursor += 2
    return json_output, full_integrity_check, db_path, output_dir


def _command_snapshot_runtime(argv: list[str]) -> int:
    from runtime_history_snapshot import (  # type: ignore
        RuntimeSnapshotError,
        create_runtime_history_snapshot,
    )

    parsed = _parse_snapshot_runtime_options(argv)
    if parsed is None:
        return _usage()
    json_output, full_integrity_check, db_path, output_dir = parsed
    active_db_path = resolve_runtime_db_path()
    if _runtime_path_key(db_path) != _runtime_path_key(active_db_path):
        return _emit(
            {
                "result": "FAIL",
                "command": "snapshot-runtime",
                "runtime_db_path": str(db_path),
                "active_runtime_db_path": str(active_db_path),
                "output_dir": str(output_dir),
                "reason_code": "runtime_snapshot_path_not_active",
                "phase": "source_authority",
                "committed": False,
                "durability": "not_committed",
                "error": "runtime snapshot source path is not the active runtime database",
            },
            json_output,
        )
    try:
        snapshot = create_runtime_history_snapshot(
            db_path,
            output_dir,
            full_integrity_check=full_integrity_check,
        )
    except RuntimeSnapshotError as exc:
        return _emit(
            {
                "result": "FAIL",
                "command": "snapshot-runtime",
                "runtime_db_path": str(db_path),
                "active_runtime_db_path": str(active_db_path),
                "output_dir": str(output_dir),
                "reason_code": exc.reason_code,
                "phase": exc.phase,
                "committed": exc.committed,
                "durability": exc.durability,
                "bundle_path": str(exc.bundle_path) if exc.bundle_path else None,
                "error": "runtime snapshot creation failed",
            },
            json_output,
        )
    return _emit(
        {
            **snapshot,
            "command": "snapshot-runtime",
            "runtime_db_path": str(db_path),
            "active_runtime_db_path": str(active_db_path),
            "output_dir": str(output_dir),
            "full_integrity_check": full_integrity_check,
            "committed": True,
        },
        json_output,
    )


def _repair_inspection_payload(inspection: SidecarInspection) -> dict[str, Any]:
    return {
        "target": inspection.target,
        "before_mode": inspection.before_mode,
        "after_mode": inspection.after_mode,
        "reason_code": inspection.reason_code,
        "changed": inspection.changed,
        "state": inspection.state,
    }


def _failed_repair_payload(
    inspection: SidecarInspection,
    reason_code: str,
    *,
    changed: bool = False,
) -> dict[str, Any]:
    return {
        "target": inspection.target,
        "before_mode": inspection.before_mode,
        "after_mode": 0o600 if changed else inspection.after_mode,
        "reason_code": reason_code,
        "changed": changed,
        "state": "failed" if changed else "blocked",
    }


def _command_repair_sidecars(argv: list[str], index_path: Path) -> int:
    json_output = "--json" in argv
    apply_changes = "--apply" in argv
    args = [arg for arg in argv if arg not in {"--json", "--apply"}]
    if args:
        return _usage()

    paths = _active_sidecar_paths(index_path)
    alias_error: SidecarSecurityError | None = None
    try:
        assert_distinct_sidecars(paths)
    except SidecarSecurityError as exc:
        alias_error = exc

    inspections: list[SidecarInspection] = []
    for target in ("index", "digest"):
        try:
            inspections.append(inspect_sidecar(paths[target], target=target))
        except SidecarSecurityError as exc:
            inspections.append(
                SidecarInspection(
                    target=target,
                    path=paths[target],
                    state="blocked",
                    exists=False,
                    before_mode=None,
                    after_mode=None,
                    reason_code=exc.reason_code,
                )
            )

    if alias_error is not None:
        return _emit(
            {
                "result": "FAIL",
                "command": "repair-sidecars",
                "apply": apply_changes,
                "reason_code": alias_error.reason_code,
                "partial": False,
                "changed_count": 0,
                "sidecars": [
                    _failed_repair_payload(item, alias_error.reason_code)
                    for item in inspections
                ],
            },
            json_output,
        )

    blocked = [item for item in inspections if item.state == "blocked"]
    if blocked:
        reason_code = (
            blocked[0].reason_code or "session_sidecar_repair_failed"
        )
        return _emit(
            {
                "result": "FAIL",
                "command": "repair-sidecars",
                "apply": apply_changes,
                "reason_code": reason_code,
                "partial": False,
                "changed_count": 0,
                "sidecars": [
                    _repair_inspection_payload(item) for item in inspections
                ],
            },
            json_output,
        )

    repairable = [item for item in inspections if item.state == "repairable"]
    if not apply_changes:
        return _emit(
            {
                "result": "FAIL" if repairable else "PASS",
                "command": "repair-sidecars",
                "apply": False,
                "reason_code": "session_sidecar_repair_required"
                if repairable
                else None,
                "partial": False,
                "changed_count": 0,
                "sidecars": [
                    _repair_inspection_payload(item) for item in inspections
                ],
            },
            json_output,
        )

    results = [_repair_inspection_payload(item) for item in inspections]
    changed_count = 0
    failure_code: str | None = None
    for item in repairable:
        result_index = next(
            index
            for index, payload in enumerate(results)
            if payload.get("target") == item.target
        )
        try:
            assert_distinct_sidecars(paths)
            repaired = repair_sidecar_mode(
                paths[item.target],
                target=item.target,
                expected_snapshot=item.snapshot,
            )
            results[result_index] = _repair_inspection_payload(repaired)
            if repaired.changed:
                changed_count += 1
        except SidecarSecurityError as exc:
            failure_code = exc.reason_code
            changed = False
            try:
                after = inspect_sidecar(paths[item.target], target=item.target)
                changed = after.state == "private" and item.before_mode != 0o600
            except SidecarSecurityError:
                pass
            if changed:
                changed_count += 1
            results[result_index] = _failed_repair_payload(
                item,
                exc.reason_code,
                changed=changed,
            )
            break

    return _emit(
        {
            "result": "FAIL" if failure_code else "PASS",
            "command": "repair-sidecars",
            "apply": True,
            "reason_code": failure_code,
            "partial": bool(failure_code and changed_count),
            "changed_count": changed_count,
            "sidecars": results,
        },
        json_output,
    )


def _runtime_permission_result_findings(
    preflight: list[SidecarInspection],
    final: list[SidecarInspection],
    *,
    original_modes: dict[str, int | None],
    changed_targets: set[str],
    failure_target: str | None = None,
    failure_code: str | None = None,
) -> list[dict[str, Any]]:
    preflight_by_target = {item.target: item for item in preflight}
    final_by_target = {item.target: item for item in final}
    findings: list[dict[str, Any]] = []
    for target in RUNTIME_PERMISSION_TARGETS:
        initial = preflight_by_target[target]
        current = final_by_target.get(target, initial)
        changed = target in changed_targets
        state = current.state
        reason_code = current.reason_code
        if changed and state == "private":
            state = "repaired"
            reason_code = None
        if target == failure_target and failure_code:
            state = "failed" if changed else "blocked"
            reason_code = failure_code
        findings.append(
            {
                "target": target,
                "path": str(current.path),
                "state": state,
                "exists": current.exists,
                "before_mode": original_modes.get(target, initial.before_mode),
                "after_mode": current.before_mode,
                "reason_code": reason_code,
                "changed": changed,
            }
        )
    return findings


def _command_repair_runtime_permissions(argv: list[str]) -> int:
    json_output = "--json" in argv
    apply_changes = "--apply" in argv
    args = [arg for arg in argv if arg not in {"--json", "--apply"}]
    active_db_path = resolve_runtime_db_path()
    try:
        db_path = _parse_path_option(args, "--db-path", active_db_path)
        if "--db-path" in args:
            path_index = args.index("--db-path")
            del args[path_index : path_index + 2]
    except ValueError:
        return _usage()
    if args:
        return _usage()

    rollback_warning = (
        "Restoring broader modes is manual emergency-only and can expose private "
        "runtime history."
    )
    if _runtime_path_key(db_path) != _runtime_path_key(active_db_path):
        return _emit(
            {
                "result": "FAIL",
                "command": "repair-runtime-permissions",
                "runtime_db_path": str(db_path),
                "active_runtime_db_path": str(active_db_path),
                "apply": apply_changes,
                "reason_code": "runtime_permission_path_not_active",
                "partial": False,
                "changed_count": 0,
                "reconciliation_attempts": 0,
                "runtime_permission_findings": [],
                "rollback_warning": rollback_warning,
            },
            json_output,
        )

    paths, preflight, alias_error = _collect_runtime_permission_inspections(db_path)
    preflight_by_target = {item.target: item for item in preflight}
    original_modes = {item.target: item.before_mode for item in preflight}
    blocked = [item for item in preflight if item.state == "blocked"]
    db_missing = preflight_by_target["runtime_db"].state == "missing"
    preflight_reason: str | None = None
    if alias_error is not None:
        preflight_reason = alias_error.reason_code
    elif blocked:
        preflight_reason = blocked[0].reason_code or "runtime_permission_check_failed"
    elif db_missing:
        preflight_reason = "runtime_db_missing"

    if preflight_reason is not None:
        return _emit(
            {
                "result": "FAIL",
                "command": "repair-runtime-permissions",
                "runtime_db_path": str(paths["runtime_db"]),
                "active_runtime_db_path": str(active_db_path),
                "apply": apply_changes,
                "reason_code": preflight_reason,
                "partial": False,
                "changed_count": 0,
                "reconciliation_attempts": 0,
                "runtime_permission_findings": [
                    item.to_payload() for item in preflight
                ],
                "rollback_warning": rollback_warning,
            },
            json_output,
        )

    repairable = [item for item in preflight if item.state == "repairable"]
    if not apply_changes:
        return _emit(
            {
                "result": "FAIL" if repairable else "PASS",
                "command": "repair-runtime-permissions",
                "runtime_db_path": str(paths["runtime_db"]),
                "active_runtime_db_path": str(active_db_path),
                "apply": False,
                "reason_code": "runtime_permission_repair_required"
                if repairable
                else None,
                "partial": False,
                "changed_count": 0,
                "reconciliation_attempts": 0,
                "runtime_permission_findings": [
                    item.to_payload() for item in preflight
                ],
                "rollback_warning": rollback_warning,
            },
            json_output,
        )

    changed_count = 0
    changed_targets: set[str] = set()
    failure_code: str | None = None
    failure_target: str | None = None
    reconciliation_attempts = 0

    parent = preflight_by_target["runtime_parent"]
    if parent.state == "repairable":
        try:
            repaired = repair_private_directory_mode(
                paths["runtime_parent"],
                target="runtime_parent",
                expected_snapshot=parent.snapshot,
            )
            if repaired.changed:
                changed_count += 1
                changed_targets.add("runtime_parent")
        except SidecarSecurityError as exc:
            failure_code = exc.reason_code
            failure_target = "runtime_parent"
            if exc.committed:
                changed_count += 1
                changed_targets.add("runtime_parent")

    runtime_db = preflight_by_target["runtime_db"]
    if failure_code is None and runtime_db.state == "repairable":
        try:
            repaired = repair_active_file_mode(
                paths["runtime_db"],
                target="runtime_db",
                expected_snapshot=runtime_db.snapshot,
            )
            if repaired.changed:
                changed_count += 1
                changed_targets.add("runtime_db")
        except SidecarSecurityError as exc:
            failure_code = exc.reason_code
            failure_target = "runtime_db"
            if exc.committed:
                changed_count += 1
                changed_targets.add("runtime_db")

    for attempt in range(1, RUNTIME_PERMISSION_RECONCILE_ATTEMPTS + 1):
        if failure_code is not None:
            break
        reconciliation_attempts = attempt
        _, current, current_alias_error = _collect_runtime_permission_inspections(
            db_path
        )
        current_by_target = {item.target: item for item in current}
        if current_alias_error is not None:
            failure_code = current_alias_error.reason_code
            failure_target = "runtime_db"
            break
        fixed_targets = ("runtime_parent", "runtime_db")
        invalid_fixed = next(
            (
                current_by_target[target]
                for target in fixed_targets
                if current_by_target[target].state != "private"
            ),
            None,
        )
        if invalid_fixed is not None:
            failure_code = (
                invalid_fixed.reason_code
                or "runtime_permission_changed_during_repair"
            )
            failure_target = invalid_fixed.target
            break
        blocked_sidecar = next(
            (
                current_by_target[target]
                for target in ("runtime_wal", "runtime_shm")
                if current_by_target[target].state == "blocked"
            ),
            None,
        )
        if blocked_sidecar is not None:
            failure_code = (
                blocked_sidecar.reason_code or "runtime_permission_check_failed"
            )
            failure_target = blocked_sidecar.target
            break

        retry_after_race = False
        for target in ("runtime_wal", "runtime_shm"):
            inspection = current_by_target[target]
            if inspection.state != "repairable":
                continue
            if original_modes.get(target) is None:
                original_modes[target] = inspection.before_mode
            try:
                repaired = repair_active_file_mode(
                    paths[target],
                    target=target,
                    expected_snapshot=inspection.snapshot,
                )
                if repaired.changed:
                    changed_count += 1
                    changed_targets.add(target)
            except SidecarSecurityError as exc:
                if exc.committed:
                    changed_count += 1
                    changed_targets.add(target)
                if exc.reason_code == "session_sidecar_snapshot_changed":
                    retry_after_race = True
                    break
                failure_code = exc.reason_code
                failure_target = target
                break
        if failure_code is not None:
            break
        if retry_after_race:
            continue

        _, verified, verified_alias_error = _collect_runtime_permission_inspections(
            db_path
        )
        if verified_alias_error is not None:
            failure_code = verified_alias_error.reason_code
            failure_target = "runtime_db"
            break
        verified_by_target = {item.target: item for item in verified}
        insecure = next(
            (
                verified_by_target[target]
                for target in RUNTIME_PERMISSION_TARGETS
                if (
                    verified_by_target[target].state != "private"
                    and not (
                        target in {"runtime_wal", "runtime_shm"}
                        and verified_by_target[target].state == "missing"
                    )
                )
            ),
            None,
        )
        if insecure is None:
            break
        if insecure.state == "repairable" and insecure.target in {
            "runtime_wal",
            "runtime_shm",
        }:
            continue
        failure_code = (
            insecure.reason_code or "runtime_permission_changed_during_repair"
        )
        failure_target = insecure.target
        break
    else:
        failure_code = "runtime_permission_artifact_churn"

    _, final, final_alias_error = _collect_runtime_permission_inspections(db_path)
    if failure_code is None and final_alias_error is not None:
        failure_code = final_alias_error.reason_code
        failure_target = "runtime_db"
    if failure_code is None:
        final_by_target = {item.target: item for item in final}
        insecure = next(
            (
                final_by_target[target]
                for target in RUNTIME_PERMISSION_TARGETS
                if (
                    final_by_target[target].state != "private"
                    and not (
                        target in {"runtime_wal", "runtime_shm"}
                        and final_by_target[target].state == "missing"
                    )
                )
            ),
            None,
        )
        if insecure is not None:
            failure_code = (
                insecure.reason_code or "runtime_permission_changed_during_repair"
            )
            failure_target = insecure.target

    findings = _runtime_permission_result_findings(
        preflight,
        final,
        original_modes=original_modes,
        changed_targets=changed_targets,
        failure_target=failure_target,
        failure_code=failure_code,
    )
    return _emit(
        {
            "result": "FAIL" if failure_code else "PASS",
            "command": "repair-runtime-permissions",
            "runtime_db_path": str(paths["runtime_db"]),
            "active_runtime_db_path": str(active_db_path),
            "apply": True,
            "reason_code": failure_code,
            "partial": bool(failure_code and changed_count),
            "changed_count": changed_count,
            "reconciliation_attempts": reconciliation_attempts,
            "runtime_permission_findings": findings,
            "rollback_warning": rollback_warning,
        },
        json_output,
    )


def _command_repair_stale(argv: list[str], index_path: Path) -> int:
    del index_path
    json_output = "--json" in argv
    apply_changes = "--apply" in argv
    include_generic = "--include-generic" in argv
    confirm_generic = "--confirm-generic" in argv
    args = [
        arg
        for arg in argv
        if arg not in {"--json", "--apply", "--include-generic", "--confirm-generic"}
    ]
    try:
        session_id = _parse_text_option(args, "--session-id")
        if session_id:
            session_index = args.index("--session-id")
            del args[session_index : session_index + 2]
        db_path = _parse_path_option(args, "--db-path", resolve_runtime_db_path())
        stale_seconds = _parse_positive_int_option(
            args, "--stale-seconds", DEFAULT_STALE_SESSION_SECONDS
        )
    except ValueError:
        return _usage()

    if apply_changes and include_generic and not confirm_generic:
        return _emit(
            {
                "result": "FAIL",
                "command": "repair-stale",
                "runtime_db_path": str(db_path),
                "apply": apply_changes,
                "include_generic": include_generic,
                "confirm_generic": confirm_generic,
                "session_id": session_id,
                "warnings": [],
                "problems": [
                    "generic stale-session repair requires --confirm-generic with --include-generic --apply"
                ],
                "candidate_count": 0,
                "repaired_count": 0,
                "repairs": [],
                "preview": [],
                "backup_path": None,
                "quick_fixes": [],
            },
            json_output,
        )

    repair = _repair_runtime_stuck_sessions(
        db_path, stale_seconds, apply_changes, include_generic, session_id
    )
    result = "PASS"
    if repair["problems"]:
        result = "FAIL"
    elif not apply_changes and repair["candidate_count"]:
        result = "FAIL"
    payload = {
        "result": result,
        "command": "repair-stale",
        "runtime_db_path": str(db_path),
        "stale_seconds": stale_seconds,
        "apply": apply_changes,
        "include_generic": include_generic,
        "confirm_generic": confirm_generic,
        "session_id": session_id,
        "warnings": repair["warnings"],
        "problems": repair["problems"],
        "candidate_count": repair["candidate_count"],
        "repaired_count": repair["repaired_count"],
        "repairs": repair["repairs"],
        "preview": repair["preview"],
        "backup_path": repair["backup_path"],
        "quick_fixes": []
        if (
            apply_changes
            or not repair["candidate_count"]
            or repair.get("runtime_permission_status") not in {"private", "repair_required"}
        )
        else [
            f"/session repair-stale --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds}{f' --session-id {shlex.quote(session_id)}' if session_id else ''}{' --include-generic --confirm-generic' if include_generic else ''} --apply --json"
        ],
    }
    return _emit(payload, json_output)


def main(argv: list[str]) -> int:
    if not argv:
        return _usage()
    command = argv[0]
    rest = argv[1:]
    index_path = _index_path()

    if command == "help":
        return _usage()
    if command == "current":
        return _command_current(rest, index_path)
    if command == "list":
        return _command_list(rest, index_path)
    if command == "show":
        return _command_show(rest, index_path)
    if command == "search":
        return _command_search(rest, index_path)
    if command == "handoff":
        return _command_handoff(rest, index_path)
    if command == "doctor":
        return _command_doctor(rest, index_path)
    if command == "snapshot-runtime":
        return _command_snapshot_runtime(rest)
    if command == "repair-sidecars":
        return _command_repair_sidecars(rest, index_path)
    if command == "repair-runtime-permissions":
        return _command_repair_runtime_permissions(rest)
    if command == "repair-stale":
        return _command_repair_stale(rest, index_path)
    return _usage()
