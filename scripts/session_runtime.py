"""Inspect local session sidecars and runtime artifact permissions."""

from __future__ import annotations

import json
import os
import shlex
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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


RUNTIME_PERMISSION_RECONCILE_ATTEMPTS = 3
RUNTIME_PERMISSION_TARGETS = (
    "runtime_parent",
    "runtime_db",
    "runtime_wal",
    "runtime_shm",
)


def _usage() -> int:
    print(
        "usage: python3 scripts/session_command.py "
        "current | list | show <id> | search <query> | handoff | doctor [--db-path PATH] "
        "| repair-sidecars [--apply] | repair-runtime-permissions [--apply] [--json]"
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
        if option != "--db-path" or option in seen or index + 1 >= len(argv):
            raise ValueError("invalid doctor option")
        value = argv[index + 1]
        if not value.strip() or value.startswith("--"):
            raise ValueError("invalid doctor option value")
        seen.add(option)
        values[option] = value
        index += 2

    return {
        "db_path": Path(values["--db-path"]).expanduser() if "--db-path" in values else resolve_runtime_db_path(),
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
    db = by_target["runtime_db"].snapshot
    wal = by_target["runtime_wal"].snapshot
    return {
        "runtime_db_size_bytes": db.size if db else None,
        "runtime_db_wal_bytes": wal.size if wal else None,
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
        f"python3 scripts/session_command.py repair-runtime-permissions --db-path {shlex.quote(str(db_path))} --json"
    ]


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
        ["python3 scripts/session_command.py repair-sidecars --json"] if repair_needed else []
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
    # V2 owns its session schema. Inspect only artifact permissions, without
    # opening the live database or interpreting rows from an earlier runtime.
    runtime = _runtime_permission_summary(db_path)
    if runtime["runtime_permission_status"] == "blocked":
        problems.append("runtime database permission safety check failed")
    elif runtime["runtime_permission_status"] == "repair_required":
        problems.append("runtime database permissions need attention")
    runtime_permission_quick_fixes = _runtime_permission_quick_fixes(db_path, runtime)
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
                **runtime,
                "count": 0,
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
                **runtime,
                "count": 0,
                "quick_fixes": sidecar_quick_fixes
                + runtime_permission_quick_fixes,
                **_index_failure_fields(exc),
            },
            json_output,
        )
    rows = _session_rows(index)
    if not rows:
        warnings.append("session index exists but no sessions are recorded yet")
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
            **runtime,
            "count": len(rows),
            "quick_fixes": sidecar_quick_fixes + runtime_permission_quick_fixes,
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
        "python3 scripts/session_command.py show <session_id> --json",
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
    if command == "repair-sidecars":
        return _command_repair_sidecars(rest, index_path)
    if command == "repair-runtime-permissions":
        return _command_repair_runtime_permissions(rest)
    return _usage()
