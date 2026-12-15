#!/usr/bin/env python3

from __future__ import annotations

import copy
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, NamedTuple

UTC = getattr(datetime, "UTC", timezone.utc)
RECOVERY_IDENTITY_UNVERIFIED = "recovery_process_identity_unverified"
RECOVERY_DISABLED_MESSAGE = (
    "Automatic memory recovery is disabled: process roles and stable identities "
    "are not verified. No recovery target was signaled."
)
DEFAULT_LONG_TURN_WATCHDOG = {
    "enabled": False,
    "warningThresholdMs": 60000,
    "toolCallWarningThreshold": 12,
    "reminderCooldownMs": 60000,
    "maxSessionStateEntries": 1024,
    "prefix": "[Turn Watchdog]:",
}

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
HOOK_DISPATCH_LATENCY_HOOK_IDS_PATH = (
    REPO_ROOT / "plugin" / "gateway-core" / "config" / "hook-ids.json"
)
HOOK_DISPATCH_LATENCY_BUCKETS_MS = (
    1,
    2,
    5,
    10,
    25,
    50,
    100,
    250,
    500,
    1000,
    2500,
    5000,
    10000,
)
HOOK_DISPATCH_LATENCY_EVENT_CLASSES = frozenset(
    {
        "tool_before",
        "tool_before_error",
        "tool_after",
        "command_before",
        "command_after",
        "chat_message",
        "chat_messages_transform",
        "chat_system_transform",
        "text_complete",
        "session",
        "message",
        "tool_lifecycle",
        "other",
    }
)
HOOK_DISPATCH_LATENCY_WINDOW_MS = 15 * 60 * 1000
HOOK_DISPATCH_LATENCY_MINIMUM_SAMPLES = 100
HOOK_DISPATCH_LATENCY_STATUS_LIMIT = 50
HOOK_DISPATCH_LATENCY_MAX_SAFE_INTEGER = 2**53 - 1
HOOK_DISPATCH_LATENCY_HOOK_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,127}$")
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from concise_mode_runtime import (  # type: ignore
    VALID_CONCISE_MODES,
    current_session_id,
    effective_concise_mode,
    find_skill_path,
    normalize_mode,
    set_active_mode,
    set_default_mode,
)
from config_reader import load_layered_config, resolve_write_path  # type: ignore
from gateway_local_plugin_runtime_smoke import (  # type: ignore
    CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_AGGREGATE_TIMEOUT_SECONDS,
    CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS,
    DEFAULT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS,
)
from gateway_plugin_bridge import (  # type: ignore
    cleanup_orphan_loop,
    gateway_loop_state_path,
    gateway_plugin_entries,
    gateway_plugin_entry_format,
    gateway_plugin_spec,
    load_gateway_loop_state,
    plugin_enabled,
    set_plugin_enabled,
)
from gateway_reason_codes import (  # type: ignore
    BRIDGE_STATE_IGNORED_IN_PLUGIN_MODE,
    GATEWAY_PLUGIN_DISABLED,
    GATEWAY_PLUGIN_INCOMPATIBLE_V2,
    GATEWAY_PLUGIN_NOT_READY,
    GATEWAY_PLUGIN_READY,
    GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE,
    LOOP_STATE_AVAILABLE,
)
from gateway_state_protocol import (  # type: ignore
    GatewayStateProtocolError,
    gateway_state_lock_status,
)
from opencode_version_probe import (  # type: ignore
    OpenCodeVersionProbeError,
    probe_opencode_version,
)


# Prints usage for gateway command.
def usage() -> int:
    print(
        "usage: /gateway status [--json] | /gateway enable [--force] [--json] | /gateway disable [--json] | /gateway doctor [--fresh|--deep] [--json] | /gateway concise <status|doctor|set|off|default|review|commit|compress> [mode] [--json] | /gateway watchdog <status|doctor|enable|disable|set> [--warning-threshold-ms <n>] [--warning-threshold-seconds <n>] [--tool-call-threshold <n>] [--reminder-cooldown-ms <n>] [--reminder-cooldown-seconds <n>] [--json] | /gateway tune memory [--apply] [--json] | /gateway recover memory [--apply] [--resume] [--compress] [--continue-prompt] [--force-kill] [--watch] [--interval-seconds <n>] [--max-cycles <n>] [--json] | /gateway protection <status|enable|disable|report|cache> [--interval-seconds <n>] [--max-cycles <n>] [--limit <n>] [--clear] [--json]"
    )
    return 2


# Emits payload in JSON or compact text form.
def emit(payload: dict[str, Any], *, as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2))
        return
    for key, value in payload.items():
        print(f"{key}: {value}")


def print_gateway_doctor_human(report: dict[str, Any]) -> None:
    status_any = report.get("status")
    status = status_any if isinstance(status_any, dict) else {}
    process_any = status.get("process_pressure")
    process = process_any if isinstance(process_any, dict) else {}
    print(f"result: {report.get('result')}")
    print(f"runtime_mode: {status.get('runtime_mode')}")
    print(f"runtime_reason_code: {status.get('runtime_reason_code')}")
    print(f"plugin_enabled: {'yes' if status.get('enabled') else 'no'}")
    state_lock_any = status.get("gateway_state_lock")
    state_lock = state_lock_any if isinstance(state_lock_any, dict) else {}
    if state_lock:
        print(
            "gateway_state_lock: "
            + f"present={bool(state_lock.get('present'))} "
            + f"safe={bool(state_lock.get('safe'))} "
            + f"state={state_lock.get('state') or 'unknown'}"
        )
        if state_lock.get("present") is True:
            print(
                "gateway_state_lock_recovery: "
                + str(state_lock.get("recovery_guidance") or "inspect lock owner")
            )
    concise_mode = status.get("concise_mode") if isinstance(status, dict) else {}
    if isinstance(concise_mode, dict):
        print(
            "concise_mode: "
            + str(concise_mode.get("effective_mode") or "off")
            + f" (source={concise_mode.get('effective_source') or 'default'})"
        )
        stored_active = concise_mode.get("stored_active_state")
        if isinstance(stored_active, dict) and concise_mode.get("session_match") is False:
            print(
                "concise_mode_warning: stored mode belongs to another session "
                + f"({stored_active.get('sessionId') or 'unknown'}); current session uses default/off"
            )
    print(
        "process_pressure: "
        + f"opencode={int(process.get('opencode_process_count') or 0)} "
        + f"continue={int(process.get('continue_process_count') or 0)} "
        + f"max_pressure_mb={float(process.get('max_pressure_mb') or process.get('max_rss_mb') or 0):.1f}"
    )

    warnings_any = report.get("warnings")
    warnings = warnings_any if isinstance(warnings_any, list) else []
    problems_any = report.get("problems")
    problems = problems_any if isinstance(problems_any, list) else []
    fixes_any = report.get("quick_fixes")
    fixes = fixes_any if isinstance(fixes_any, list) else []
    remediations_any = report.get("remediation_commands")
    remediations = remediations_any if isinstance(remediations_any, list) else []

    print(f"problems: {len(problems)}")
    for item in problems:
        print(f"- problem: {item}")
    print(f"warnings: {len(warnings)}")
    for item in warnings:
        print(f"- warning: {item}")
    if remediations:
        print("remediation_commands:")
        for command in remediations:
            print(f"- {command}")
    if fixes:
        print("quick_fixes:")
        for item in fixes[:6]:
            print(f"- {item}")

    session_health_any = report.get("runtime_session_health")
    session_health = session_health_any if isinstance(session_health_any, dict) else {}
    if session_health:
        print("runtime_session_health:")
        print(f"- runtime_db_path: {session_health.get('runtime_db_path')}")
        print(f"- stale_seconds: {session_health.get('stale_seconds')}")
        print(f"- targeted_stuck_count: {session_health.get('targeted_stuck_count')}")
        print(f"- generic_stale_count: {session_health.get('generic_stale_count')}")
        issue_counts_any = session_health.get("issue_type_counts")
        issue_counts = issue_counts_any if isinstance(issue_counts_any, dict) else {}
        if issue_counts:
            print("- issue_type_counts:")
            for key, value in issue_counts.items():
                print(f"  - {key}: {value}")
        sample_findings_any = session_health.get("sample_findings")
        sample_findings = sample_findings_any if isinstance(sample_findings_any, list) else []
        if sample_findings:
            print("- sample_findings:")
            for item in sample_findings:
                if not isinstance(item, dict):
                    continue
                print(
                    "  - issue_type="
                    + str(item.get("issue_type") or "unknown")
                    + f" parent={item.get('parent_session_id') or 'unknown'}"
                    + f" child={item.get('child_session_id') or 'unknown'}"
                )
        repair_commands_any = session_health.get("repair_commands")
        repair_commands = repair_commands_any if isinstance(repair_commands_any, list) else []
        if repair_commands:
            print("- repair_commands:")
            for item in repair_commands:
                print(f"  - {item}")

    smoke_any = report.get("local_plugin_runtime_smoke")
    smoke = smoke_any if isinstance(smoke_any, dict) else {}
    smoke_results_any = smoke.get("results")
    smoke_results = smoke_results_any if isinstance(smoke_results_any, list) else []
    if smoke_results:
        print("local_plugin_runtime_smoke:")
        for item in smoke_results:
            if not isinstance(item, dict):
                continue
            print(
                "- mode="
                + str(item.get("mode") or "unknown")
                + f" audit_exists={item.get('audit_exists')}"
                + f" bootstrap_seen={item.get('bootstrap_seen')}"
                + f" plugin_install_failed={item.get('plugin_install_failed')}"
                + f" plugin_resolve_failed={item.get('plugin_resolve_failed')}"
            )
            server_log = str(item.get("server_log") or "").strip()
            if server_log:
                print(f"  server_log: {server_log}")


def _safe_smoke_int(value: Any, fallback: int = 1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


def _safe_smoke_reason(value: Any, fallback: str) -> str:
    reason = str(value or "").strip().lower()
    return reason if re.fullmatch(r"[a-z0-9_]{1,128}", reason) else fallback


def _project_smoke_payload(payload: Any) -> dict[str, Any]:
    source = payload if isinstance(payload, dict) else {}
    result = str(source.get("result") or "FAIL").strip().upper()
    if result not in {"PASS", "FAIL", "SKIP"}:
        result = "FAIL"
    raw_results = source.get("results")
    results: list[dict[str, Any]] = []
    if isinstance(raw_results, list):
        for item in raw_results:
            if not isinstance(item, dict):
                continue
            item_result = str(item.get("result") or "FAIL").strip().upper()
            if item_result not in {"PASS", "FAIL", "SKIP"}:
                item_result = "FAIL"
            results.append(
                {
                    "mode": str(item.get("mode") or "")[:32],
                    "result": item_result,
                    "run_exit": _safe_smoke_int(item.get("run_exit")),
                    "audit_exists": bool(item.get("audit_exists")),
                    "bootstrap_seen": bool(item.get("bootstrap_seen")),
                    "plugin_install_failed": bool(
                        item.get("plugin_install_failed")
                    ),
                    "plugin_resolve_failed": bool(
                        item.get("plugin_resolve_failed")
                    ),
                }
            )
    return {
        "result": result,
        "reason": _safe_smoke_reason(source.get("reason"), "smoke_failed"),
        "exit": _safe_smoke_int(source.get("exit")),
        "results": results,
    }


def _smoke_results_pass(
    results: list[dict[str, Any]], expected_modes: list[str]
) -> bool:
    if [str(item.get("mode") or "") for item in results] != expected_modes:
        return False
    return all(
        item.get("result") == "PASS"
        and int(item.get("run_exit") or 0) == 0
        and item.get("audit_exists") is True
        and item.get("bootstrap_seen") is True
        and item.get("plugin_install_failed") is False
        and item.get("plugin_resolve_failed") is False
        for item in results
    )


def _run_local_plugin_runtime_smoke_live(
    *, mode: str = "direct"
) -> dict[str, Any]:
    if mode not in {"direct", "contract"}:
        raise ValueError(f"unsupported gateway smoke mode: {mode}")
    script = SCRIPT_DIR / "gateway_local_plugin_runtime_smoke.py"
    if not script.exists():
        return _project_smoke_payload(
            {
                "result": "SKIP",
                "reason": "smoke_script_missing",
                "exit": 1,
                "results": [],
            }
        )
    env = os.environ.copy()
    env.setdefault("CI", "true")
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    env.setdefault("GIT_EDITOR", "true")
    env.setdefault("GIT_PAGER", "cat")
    env.setdefault("PAGER", "cat")
    env.setdefault("GCM_INTERACTIVE", "never")
    try:
        contract_mode = mode == "contract"
        run_timeout_seconds = (
            CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS
            if contract_mode
            else DEFAULT_LOCAL_PLUGIN_RUNTIME_SMOKE_TIMEOUT_SECONDS
        )
        aggregate_timeout_seconds = (
            CONTRACT_LOCAL_PLUGIN_RUNTIME_SMOKE_AGGREGATE_TIMEOUT_SECONDS
            if contract_mode
            else None
        )
        command = [
            sys.executable,
            str(script),
            "--mode",
            mode,
            "--output",
            "json",
            "--run-timeout-seconds",
            str(run_timeout_seconds),
        ]
        if aggregate_timeout_seconds is not None:
            command.extend(
                ["--aggregate-timeout-seconds", str(aggregate_timeout_seconds)]
            )
        else:
            # Doctor consumes only the verdict, never the direct probe's debug files.
            command.append("--ephemeral")
        wrapper_timeout_seconds = max(
            120,
            run_timeout_seconds + 30,
            aggregate_timeout_seconds + 30
            if aggregate_timeout_seconds is not None
            else 0,
        )
        completed = subprocess.run(
            command,
            cwd=REPO_ROOT,
            env=env,
            text=True,
            capture_output=True,
            timeout=wrapper_timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _project_smoke_payload(
            {
                "result": "FAIL",
                "reason": "smoke_timeout",
                "exit": 124,
                "results": [],
            }
        )
    stdout = str(completed.stdout or "")
    try:
        payload = json.loads(stdout) if stdout.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    projected = _project_smoke_payload(
        {
            **(payload if isinstance(payload, dict) else {}),
            "exit": completed.returncode,
        }
    )
    expected_modes = ["direct"] if mode == "direct" else ["direct", "tuple"]
    passed = completed.returncode == 0 and _smoke_results_pass(
        projected["results"], expected_modes
    )
    projected["result"] = "PASS" if passed else "FAIL"
    projected["reason"] = (
        "local_plugin_runtime_loader_ok"
        if passed
        else "local_plugin_runtime_loader_failed"
    )
    return projected


GATEWAY_SMOKE_CACHE_SCHEMA = 1
GATEWAY_SMOKE_CACHE_TTL_SECONDS = 900
GATEWAY_SMOKE_CACHE_FILENAME = "gateway-doctor-loader-smoke-v1.json"
GATEWAY_SMOKE_CACHE_RESULT_KEYS = {"result", "reason", "exit", "results"}
GATEWAY_SMOKE_CACHE_ITEM_KEYS = {
    "mode",
    "result",
    "run_exit",
    "audit_exists",
    "bootstrap_seen",
    "plugin_install_failed",
    "plugin_resolve_failed",
}


def gateway_doctor_smoke_cache_path() -> Path:
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    cache_root = Path(
        os.environ.get("XDG_CACHE_HOME") or str(home / ".cache")
    ).expanduser()
    return cache_root / "my_opencode" / GATEWAY_SMOKE_CACHE_FILENAME


def gateway_doctor_smoke_cache_ttl_seconds() -> int:
    raw = os.environ.get(
        "MY_OPENCODE_GATEWAY_DOCTOR_SMOKE_CACHE_TTL_SECONDS",
        str(GATEWAY_SMOKE_CACHE_TTL_SECONDS),
    )
    try:
        return max(0, int(raw))
    except (TypeError, ValueError):
        return GATEWAY_SMOKE_CACHE_TTL_SECONDS


def _gateway_smoke_cache_now() -> datetime:
    return datetime.now(UTC)


def _gateway_smoke_checked_at() -> str:
    return (
        _gateway_smoke_cache_now()
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _gateway_smoke_fingerprint_files() -> list[Path]:
    plugin_root = REPO_ROOT / "plugin" / "gateway-core"
    relevant_files = [
        Path(__file__).resolve(),
        SCRIPT_DIR / "gateway_local_plugin_runtime_smoke.py",
        plugin_root / "package.json",
        plugin_root / "package-lock.json",
        plugin_root / "routing-profiles.data.json",
        plugin_root / "config" / "default-gateway-core.config.json",
    ]
    dist_dir = plugin_root / "dist"
    if dist_dir.exists():
        relevant_files.extend(sorted(path for path in dist_dir.rglob("*") if path.is_file()))
    return sorted(set(relevant_files), key=lambda item: str(item))


class _CLIIdentity(NamedTuple):
    selected: str
    resolved: str
    device: int
    inode: int
    size: int
    mtime_ns: int
    ctime_ns: int


def _cli_identity() -> _CLIIdentity:
    selected = shutil.which("opencode")
    if not selected:
        raise OpenCodeVersionProbeError("OpenCode executable unavailable")
    selected = os.path.abspath(selected)
    resolved = Path(selected).resolve(strict=True)
    info = resolved.stat()
    return _CLIIdentity(
        selected,
        str(resolved),
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


class _DoctorVersion:
    """One report's status observation. Failed and unparseable probes are not reused."""

    def __init__(self) -> None:
        self.binary: _CLIIdentity | None = None
        self.version: str | None = None

    def sample_major(self) -> int | None:
        self.binary = self.version = None
        try:
            binary = _cli_identity()
            version = probe_opencode_version(binary.selected)
        except (OSError, RuntimeError):
            return None
        major = _parse_opencode_major(version)
        if major is not None:
            self.binary, self.version = binary, version
        return major


def _gateway_smoke_fingerprint(sample: _DoctorVersion | None = None) -> str:
    digest = hashlib.sha256()
    root = REPO_ROOT.resolve()
    for path in _gateway_smoke_fingerprint_files():
        relative = str(path.resolve(strict=False).relative_to(root))
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        if path.is_symlink():
            digest.update(os.readlink(path).encode("utf-8"))
        else:
            digest.update(path.read_bytes())
        digest.update(b"\0")

    # Re-resolve after the status checks and file scan. A PATH wrapper can
    # depend on its invocation name, so probe the same entry the loader uses.
    binary = _cli_identity()
    if sample is not None and sample.binary == binary and sample.version is not None:
        version = sample.version
    else:
        version = probe_opencode_version(binary.selected)
        if _cli_identity() != binary:
            raise OpenCodeVersionProbeError("OpenCode changed during version probe")
    material = {
        "binary": binary._asdict(),
        "version": version,
        "platform": sys.platform,
        "machine": platform.machine(),
    }
    digest.update(json.dumps(material, sort_keys=True).encode("utf-8"))
    return digest.hexdigest()


def _cacheable_smoke_summary(payload: dict[str, Any]) -> dict[str, Any] | None:
    projected = _project_smoke_payload(payload)
    if projected["result"] != "PASS" or projected["exit"] != 0:
        return None
    results = projected["results"]
    if not _smoke_results_pass(results, ["direct"]):
        return None
    return projected


def _validated_cached_smoke_summary(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict) or set(value) != GATEWAY_SMOKE_CACHE_RESULT_KEYS:
        return None
    results = value.get("results")
    if not isinstance(results, list) or len(results) != 1:
        return None
    if any(not isinstance(item, dict) or set(item) != GATEWAY_SMOKE_CACHE_ITEM_KEYS for item in results):
        return None
    sanitized = _cacheable_smoke_summary(value)
    if sanitized != value:
        return None
    return sanitized


def _load_gateway_smoke_cache(
    path: Path,
    *,
    fingerprint: str,
    ttl_seconds: int,
) -> tuple[dict[str, Any], str, float] | None:
    cache_dir = path.parent
    if ttl_seconds <= 0 or cache_dir.is_symlink() or path.is_symlink():
        return None
    try:
        if (
            not cache_dir.is_dir()
            or stat.S_IMODE(cache_dir.stat().st_mode) != 0o700
            or not path.is_file()
            or stat.S_IMODE(path.stat().st_mode) != 0o600
        ):
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or set(payload) != {
        "schema",
        "fingerprint",
        "checked_at",
        "result",
    }:
        return None
    if payload.get("schema") != GATEWAY_SMOKE_CACHE_SCHEMA:
        return None
    if payload.get("fingerprint") != fingerprint:
        return None
    checked_at = payload.get("checked_at")
    if not isinstance(checked_at, str):
        return None
    try:
        checked = datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    if checked.tzinfo is None:
        checked = checked.replace(tzinfo=UTC)
    age_seconds = (_gateway_smoke_cache_now() - checked.astimezone(UTC)).total_seconds()
    if age_seconds < 0 or age_seconds >= ttl_seconds:
        return None
    result = _validated_cached_smoke_summary(payload.get("result"))
    if result is None:
        return None
    return result, checked_at, round(age_seconds, 3)


def _write_gateway_smoke_cache(
    path: Path,
    *,
    fingerprint: str,
    checked_at: str,
    result: dict[str, Any],
) -> bool:
    cache_dir = path.parent
    temporary_path: Path | None = None
    try:
        if cache_dir.is_symlink() or path.is_symlink():
            return False
        cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if cache_dir.is_symlink() or not cache_dir.is_dir():
            return False
        cache_dir.chmod(0o700)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            dir=cache_dir,
            text=True,
        )
        temporary_path = Path(temporary_name)
        os.fchmod(descriptor, 0o600)
        payload = {
            "schema": GATEWAY_SMOKE_CACHE_SCHEMA,
            "fingerprint": fingerprint,
            "checked_at": checked_at,
            "result": result,
        }
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
        temporary_path = None
        path.chmod(0o600)
        return True
    except OSError:
        return False
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def _invalidate_gateway_smoke_cache(path: Path) -> None:
    try:
        if path.is_symlink():
            return
        if path.is_file():
            path.unlink()
    except OSError:
        return


def run_local_plugin_runtime_smoke(
    *,
    cache_policy: str = "reuse",
    mode: str = "direct",
    sample: _DoctorVersion | None = None,
) -> dict[str, Any]:
    if cache_policy not in {"reuse", "refresh", "none"}:
        raise ValueError(f"unsupported gateway smoke cache policy: {cache_policy}")
    if cache_policy == "none":
        live = _project_smoke_payload(
            _run_local_plugin_runtime_smoke_live(mode=mode)
        )
        return {
            **live,
            "cached": False,
            "cache_policy": "none",
            "cache_stored": False,
        }
    if mode != "direct":
        raise ValueError("cached gateway smoke only supports direct mode")

    cache_path = gateway_doctor_smoke_cache_path()
    ttl_seconds = gateway_doctor_smoke_cache_ttl_seconds()
    fingerprint: str | None = None
    try:
        fingerprint = _gateway_smoke_fingerprint(sample)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        fingerprint = None

    if cache_policy == "reuse" and fingerprint is not None:
        cached = _load_gateway_smoke_cache(
            cache_path,
            fingerprint=fingerprint,
            ttl_seconds=ttl_seconds,
        )
        if cached is not None:
            result, checked_at, age_seconds = cached
            return {
                **result,
                "cached": True,
                "cache_policy": cache_policy,
                "cache_checked_at": checked_at,
                "cache_age_seconds": age_seconds,
                "cache_fingerprint": fingerprint,
            }

    live = _project_smoke_payload(
        _run_local_plugin_runtime_smoke_live(mode="direct")
    )
    checked_at = _gateway_smoke_checked_at()
    cacheable = _cacheable_smoke_summary(live)
    if fingerprint is None or ttl_seconds <= 0 or cacheable is None:
        _invalidate_gateway_smoke_cache(cache_path)
        return {
            **live,
            "cached": False,
            "cache_policy": cache_policy,
            "cache_checked_at": checked_at,
            "cache_age_seconds": 0.0,
            "cache_fingerprint": fingerprint,
            "cache_stored": False,
        }
    stored = _write_gateway_smoke_cache(
        cache_path,
        fingerprint=fingerprint,
        checked_at=checked_at,
        result=cacheable,
    )
    return {
        **live,
        "cached": False,
        "cache_policy": cache_policy,
        "cache_checked_at": checked_at,
        "cache_age_seconds": 0.0,
        "cache_fingerprint": fingerprint,
        "cache_stored": stored,
    }


def reject_unverified_recovery(as_json: bool, action: str) -> int:
    emit(
        {
            "result": "FAIL",
            "action": action,
            "reason_code": RECOVERY_IDENTITY_UNVERIFIED,
            "error": RECOVERY_DISABLED_MESSAGE,
        },
        as_json=as_json,
    )
    return 1


def print_gateway_recover_human(payload: dict[str, Any]) -> None:
    policy_any = payload.get("policy")
    policy = policy_any if isinstance(policy_any, dict) else {}
    print(f"result: {payload.get('result')}")
    print(f"mode: {payload.get('mode')}")
    print(f"candidate_mode: {payload.get('candidate_mode')}")
    print(f"candidate_count: {int(payload.get('candidate_count') or 0)}")
    print(
        "policy_thresholds: "
        + f"footprint>={float(policy.get('candidate_min_footprint_mb') or 0):.0f}MB "
        + f"rss>={float(policy.get('candidate_min_rss_mb') or 0):.0f}MB"
    )

    aggregate_reason = str(payload.get("aggregate_reason") or "").strip()
    emergency_reason = str(payload.get("emergency_reason") or "").strip()
    if aggregate_reason:
        print(f"aggregate_reason: {aggregate_reason}")
    if emergency_reason:
        print(f"emergency_reason: {emergency_reason}")

    actions_any = payload.get("actions")
    actions = actions_any if isinstance(actions_any, list) else []
    if not actions:
        print("actions: none")
        print("hint: no candidates matched current thresholds; automatic termination is disabled")
    else:
        print(f"actions: {len(actions)}")
        for item in actions[:8]:
            if not isinstance(item, dict):
                continue
            pid = item.get("pid")
            action = item.get("action")
            result = item.get("result")
            signal_name = item.get("signal")
            print(
                f"- pid={pid} action={action} result={result}"
                + (f" signal={signal_name}" if signal_name else "")
            )

    next_steps_any = payload.get("next_steps")
    next_steps = next_steps_any if isinstance(next_steps_any, list) else []
    if next_steps:
        print("next_steps:")
        for step in next_steps:
            print(f"- {step}")


# Loads writable layered config data and path.
def load_config() -> tuple[dict[str, Any], Path]:
    config, _ = load_layered_config()
    return config, resolve_write_path()


# Returns gateway plugin package path under local config.
def plugin_dir(home: Path) -> Path:
    return home / ".config" / "opencode" / "my_opencode" / "plugin" / "gateway-core"


def gateway_event_audit_enabled() -> bool:
    raw = os.environ.get("MY_OPENCODE_GATEWAY_EVENT_AUDIT", "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def gateway_event_audit_path(cwd: Path) -> Path:
    raw = os.environ.get("MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH", "").strip()
    if raw:
        return Path(raw).expanduser()
    return cwd / ".opencode" / "gateway-events.jsonl"


def _audit_record(line: str) -> dict[str, Any] | None:
    text = line.strip()
    if not text:
        return None
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        return None
    return payload if isinstance(payload, dict) else None


def _iter_gateway_event_audit(path: Path) -> Iterator[dict[str, Any]]:
    if not path.is_file():
        return
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            for part in line.splitlines():
                if (event := _audit_record(part)) is not None:
                    yield event


def load_gateway_event_audit(
    path: Path, *, hook: str | None = None
) -> list[dict[str, Any]]:
    try:
        events = _iter_gateway_event_audit(path)
        if hook is None:
            return list(events)
        return [event for event in events if event.get("hook") == hook]
    except OSError:
        return []


def load_gateway_hook_ids(
    path: Path = HOOK_DISPATCH_LATENCY_HOOK_IDS_PATH,
) -> frozenset[str]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return frozenset()
    if not isinstance(payload, dict) or payload.get("version") != 1:
        return frozenset()
    raw_hook_ids = payload.get("hook_ids")
    if not isinstance(raw_hook_ids, list) or not 1 <= len(raw_hook_ids) <= 512:
        return frozenset()
    hook_ids: list[str] = []
    for item in raw_hook_ids:
        if not isinstance(item, str) or not HOOK_DISPATCH_LATENCY_HOOK_ID_PATTERN.fullmatch(
            item
        ):
            return frozenset()
        hook_ids.append(item)
    if len(set(hook_ids)) != len(hook_ids):
        return frozenset()
    return frozenset(hook_ids)


def _latency_non_negative_int(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    if not 0 <= value <= HOOK_DISPATCH_LATENCY_MAX_SAFE_INTEGER:
        return None
    return value


def _latency_percentile(
    event: dict[str, Any], prefix: str
) -> tuple[int | None, bool] | None:
    upper_bound = event.get(f"{prefix}_upper_bound_ms")
    overflow = event.get(f"{prefix}_overflow")
    if not isinstance(overflow, bool):
        return None
    if overflow:
        return (None, True) if upper_bound is None else None
    if (
        isinstance(upper_bound, bool)
        or not isinstance(upper_bound, int)
        or upper_bound not in HOOK_DISPATCH_LATENCY_BUCKETS_MS
    ):
        return None
    return upper_bound, False


def _latency_percentile_from_buckets(
    bucket_counts: list[int], sample_count: int, numerator: int
) -> tuple[int | None, bool]:
    rank = (numerator * sample_count + 99) // 100
    cumulative = 0
    for upper_bound, count in zip(
        HOOK_DISPATCH_LATENCY_BUCKETS_MS, bucket_counts, strict=True
    ):
        cumulative += count
        if cumulative >= rank:
            return upper_bound, False
    return None, True


def _latency_share_pct(elapsed_total_ms: int, denominator_ms: int) -> float:
    if denominator_ms <= 0:
        return 0.0
    basis_points = int((elapsed_total_ms / denominator_ms) * 10_000 + 0.5)
    return basis_points / 100


def _parse_hook_dispatch_latency_aggregate(
    event: dict[str, Any], hook_ids: frozenset[str]
) -> dict[str, Any] | None:
    if (
        event.get("reason_code") != "hook_dispatch_latency_window"
        or event.get("stage") != "aggregate"
    ):
        return None
    hook = event.get("hook")
    event_class = event.get("event_class")
    if not isinstance(hook, str) or hook not in hook_ids:
        return None
    if (
        not isinstance(event_class, str)
        or event_class not in HOOK_DISPATCH_LATENCY_EVENT_CLASSES
    ):
        return None

    window_ms = _latency_non_negative_int(event.get("window_ms"))
    minimum_samples = _latency_non_negative_int(event.get("minimum_samples"))
    sample_count = _latency_non_negative_int(event.get("sample_count"))
    success_count = _latency_non_negative_int(event.get("success_count"))
    failure_count = _latency_non_negative_int(event.get("failure_count"))
    blocked_count = _latency_non_negative_int(event.get("blocked_count"))
    overflow_count = _latency_non_negative_int(event.get("overflow_count"))
    elapsed_total_ms = _latency_non_negative_int(event.get("elapsed_total_ms"))
    event_class_elapsed_total_ms = _latency_non_negative_int(
        event.get("event_class_elapsed_total_ms")
    )
    if (
        window_ms is None
        or not 60_000 <= window_ms <= 3_600_000
        or minimum_samples is None
        or not 20 <= minimum_samples <= 10_000
        or sample_count is None
        or sample_count < minimum_samples
        or success_count is None
        or failure_count is None
        or blocked_count is None
        or overflow_count is None
        or elapsed_total_ms is None
        or event_class_elapsed_total_ms is None
        or event_class_elapsed_total_ms < elapsed_total_ms
        or success_count + failure_count + blocked_count != sample_count
    ):
        return None

    bucket_bounds = event.get("bucket_upper_bounds_ms")
    raw_bucket_counts = event.get("bucket_counts")
    if bucket_bounds != list(HOOK_DISPATCH_LATENCY_BUCKETS_MS) or not isinstance(
        raw_bucket_counts, list
    ):
        return None
    parsed_bucket_counts = [
        _latency_non_negative_int(item) for item in raw_bucket_counts
    ]
    if (
        len(parsed_bucket_counts) != len(HOOK_DISPATCH_LATENCY_BUCKETS_MS)
        or any(item is None for item in parsed_bucket_counts)
        or sum(item for item in parsed_bucket_counts if item is not None)
        + overflow_count
        != sample_count
    ):
        return None
    bucket_counts = [
        int(item) for item in parsed_bucket_counts if item is not None
    ]

    p50 = _latency_percentile(event, "p50")
    p95 = _latency_percentile(event, "p95")
    p99 = _latency_percentile(event, "p99")
    share = event.get("latency_share_pct")
    if (
        p50 is None
        or p95 is None
        or p99 is None
        or isinstance(share, bool)
        or not isinstance(share, (int, float))
        or not 0 <= share <= 100
    ):
        return None
    expected_p50 = _latency_percentile_from_buckets(bucket_counts, sample_count, 50)
    expected_p95 = _latency_percentile_from_buckets(bucket_counts, sample_count, 95)
    expected_p99 = _latency_percentile_from_buckets(bucket_counts, sample_count, 99)
    expected_share = _latency_share_pct(
        elapsed_total_ms, event_class_elapsed_total_ms
    )
    if (
        p50 != expected_p50
        or p95 != expected_p95
        or p99 != expected_p99
        or share != expected_share
    ):
        return None

    expected_gates: list[str] = []
    for name, percentile, threshold in (
        ("p50", p50, 10),
        ("p95", p95, 50),
        ("p99", p99, 250),
    ):
        upper_bound, percentile_overflow = percentile
        if percentile_overflow or (
            upper_bound is not None and upper_bound > threshold
        ):
            expected_gates.append(name)
    candidate = event.get("optimization_candidate")
    candidate_gate_names = event.get("candidate_gate_names")
    expected_candidate = share > 10 and bool(expected_gates)
    if (
        not isinstance(candidate, bool)
        or candidate != expected_candidate
        or candidate_gate_names != expected_gates
    ):
        return None

    window_series_total = _latency_non_negative_int(event.get("window_series_total"))
    window_series_enqueued = _latency_non_negative_int(
        event.get("window_series_enqueued")
    )
    window_series_dropped = _latency_non_negative_int(
        event.get("window_series_dropped")
    )
    detached_windows_dropped = _latency_non_negative_int(
        event.get("detached_windows_dropped")
    )
    audit_batches_rejected = _latency_non_negative_int(
        event.get("audit_batches_rejected")
    )
    audit_batches_failed = _latency_non_negative_int(
        event.get("audit_batches_failed")
    )
    series_samples_dropped = _latency_non_negative_int(
        event.get("series_samples_dropped")
    )
    if (
        window_series_total is None
        or window_series_enqueued is None
        or not 1 <= window_series_enqueued <= 128
        or window_series_dropped is None
        or window_series_total != window_series_enqueued + window_series_dropped
        or detached_windows_dropped is None
        or audit_batches_rejected is None
        or audit_batches_failed is None
        or series_samples_dropped is None
    ):
        return None

    return {
        "hook": hook,
        "event_class": event_class,
        "window_ms": window_ms,
        "minimum_samples": minimum_samples,
        "sample_count": sample_count,
        "success_count": success_count,
        "failure_count": failure_count,
        "blocked_count": blocked_count,
        "bucket_upper_bounds_ms": list(HOOK_DISPATCH_LATENCY_BUCKETS_MS),
        "bucket_counts": bucket_counts,
        "overflow_count": overflow_count,
        "elapsed_total_ms": elapsed_total_ms,
        "event_class_elapsed_total_ms": event_class_elapsed_total_ms,
        "p50_upper_bound_ms": p50[0],
        "p50_overflow": p50[1],
        "p95_upper_bound_ms": p95[0],
        "p95_overflow": p95[1],
        "p99_upper_bound_ms": p99[0],
        "p99_overflow": p99[1],
        "latency_share_pct": share,
        "optimization_candidate": candidate,
        "candidate_gate_names": expected_gates,
        "window_series_total": window_series_total,
        "window_series_enqueued": window_series_enqueued,
        "window_series_dropped": window_series_dropped,
        "detached_windows_dropped": detached_windows_dropped,
        "audit_batches_rejected": audit_batches_rejected,
        "audit_batches_failed": audit_batches_failed,
        "series_samples_dropped": series_samples_dropped,
    }


class _HookDispatchLatency:
    """Keep only the latest validated aggregate per hook and event class."""

    def __init__(self) -> None:
        self.hook_ids = load_gateway_hook_ids()
        self.latest: dict[tuple[str, str], dict[str, Any]] = {}
        self.reset()

    def reset(self) -> None:
        self.latest.clear()
        self.valid = 0
        self.invalid = 0

    def record_line(self, line: str, payload: dict[str, Any] | None) -> None:
        # Counters use physical JSONL lines. Latency historically recognizes
        # splitlines() separators too, even inside a JSON string. A decoded
        # ASCII object cannot contain such unescaped control characters.
        if payload is None or not line.isascii():
            parts = line.splitlines()
            if len(parts) > 1:
                for part in parts:
                    if (event := _audit_record(part)) is not None:
                        self.record(event)
                return
        if payload is not None:
            self.record(payload)

    def record(self, event: dict[str, Any]) -> None:
        if event.get("reason_code") != "hook_dispatch_latency_window":
            return
        parsed = _parse_hook_dispatch_latency_aggregate(event, self.hook_ids)
        if parsed is None:
            self.invalid += 1
            return
        self.valid += 1
        self.latest[(parsed["hook"], parsed["event_class"])] = parsed


def gateway_hook_dispatch_latency_summary(cwd: Path) -> dict[str, Any]:
    path = gateway_event_audit_path(cwd)
    latency = _HookDispatchLatency()
    try:
        for event in _iter_gateway_event_audit(path):
            latency.record(event)
    except OSError:
        latency.reset()
    return _latency_summary(path, latency)


def _latency_summary(path: Path, latency: _HookDispatchLatency) -> dict[str, Any]:
    latest = list(latency.latest.values())
    latest.sort(
        key=lambda item: (
            not bool(item["optimization_candidate"]),
            -float(item["latency_share_pct"]),
            str(item["hook"]),
            str(item["event_class"]),
        )
    )
    returned = latest[:HOOK_DISPATCH_LATENCY_STATUS_LIMIT]
    measurement_incomplete = any(
        int(item["window_series_dropped"]) > 0
        or int(item["detached_windows_dropped"]) > 0
        or int(item["audit_batches_rejected"]) > 0
        or int(item["audit_batches_failed"]) > 0
        or int(item["series_samples_dropped"]) > 0
        for item in latest
    )
    return {
        "source_scope": "active_audit_file",
        "audit_path": str(path),
        "current_file_audit_enabled": gateway_event_audit_enabled(),
        "runtime_collector_active": None,
        "runtime_collector_reason": "not_exposed_by_runtime",
        "hook_manifest_available": bool(latency.hook_ids),
        "configured_defaults": {
            "enabled": True,
            "window_ms": HOOK_DISPATCH_LATENCY_WINDOW_MS,
            "minimum_samples": HOOK_DISPATCH_LATENCY_MINIMUM_SAMPLES,
        },
        "valid_record_count": latency.valid,
        "invalid_record_count": latency.invalid,
        "series_total": len(latest),
        "series_returned": len(returned),
        "truncated": len(latest) > len(returned),
        "measurement_incomplete": measurement_incomplete,
        "latest_aggregates": returned,
    }


def parse_gateway_event_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _summarize_stuck_finding(item: dict[str, Any]) -> dict[str, Any]:
    return {
        "issue_type": item.get("issue_type"),
        "stale_cause_code": item.get("stale_cause_code"),
        "stale_cause_summary": item.get("stale_cause_summary"),
        "parent_session_id": item.get("parent_session_id"),
        "child_session_id": item.get("child_session_id"),
        "parent_last_tool_status": item.get("parent_last_tool_status"),
        "child_state": item.get("child_state"),
    }


def runtime_session_health_summary(
    *,
    db_path: Path | None = None,
    stale_seconds: int | None = None,
    generic_stale_problem_threshold: int | None = None,
    sample_limit: int | None = None,
) -> dict[str, Any]:
    # Only Doctor needs the runtime database, SQLite and session recovery code.
    import session_runtime as session

    if db_path is None:
        db_path = session.resolve_runtime_db_path()
    if stale_seconds is None:
        stale_seconds = max(
            60,
            int(
                os.environ.get("MY_OPENCODE_GATEWAY_DOCTOR_STALE_SECONDS")
                or session.DEFAULT_STALE_SESSION_SECONDS
            ),
        )
    if generic_stale_problem_threshold is None:
        generic_stale_problem_threshold = session.DEFAULT_GENERIC_STALE_PROBLEM_THRESHOLD
    if sample_limit is None:
        sample_limit = max(
            1,
            int(os.environ.get("MY_OPENCODE_GATEWAY_DOCTOR_SESSION_HEALTH_SAMPLE_LIMIT") or 3),
        )
    runtime = session._scan_runtime_stuck_sessions(
        db_path,
        stale_seconds,
        generic_stale_problem_threshold,
    )
    stuck_findings_any = runtime.get("stuck_findings")
    stuck_findings = stuck_findings_any if isinstance(stuck_findings_any, list) else []
    generic_stale_findings_any = runtime.get("generic_stale_findings")
    generic_stale_findings = (
        generic_stale_findings_any if isinstance(generic_stale_findings_any, list) else []
    )
    issue_type_counts = Counter(
        str(item.get("issue_type") or "unknown")
        for item in stuck_findings
        if isinstance(item, dict)
    )
    repair_commands: list[str] = []
    result = "PASS"
    if runtime.get("problems") or stuck_findings:
        result = "FAIL"
    elif runtime.get("warnings") or generic_stale_findings:
        result = "WARN"
    if stuck_findings or generic_stale_findings or int(runtime.get("generic_stale_count") or 0) > 0:
        repair_commands = [
            f"/session doctor --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds} --generic-stale-problem-threshold {generic_stale_problem_threshold} --json",
        ]
        if runtime.get("runtime_db_scan_complete") is True:
            repair_commands.extend([
                f"/session repair-stale --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds} --json",
                f"/session repair-stale --db-path {shlex.quote(str(db_path))} --stale-seconds {stale_seconds} --include-generic --json",
            ])
    for command in runtime.get("runtime_permission_quick_fixes") or []:
        if command not in repair_commands:
            repair_commands.append(command)
    return {
        "result": result,
        "runtime_db_path": str(db_path),
        "exists": db_path.exists(),
        "runtime_db_scan_mode": runtime.get("runtime_db_scan_mode"),
        "runtime_db_scan_duration_ms": runtime.get("runtime_db_scan_duration_ms"),
        "runtime_db_scan_timeout_ms": runtime.get("runtime_db_scan_timeout_ms"),
        "runtime_db_query_only": runtime.get("runtime_db_query_only"),
        "runtime_db_snapshot_started": runtime.get("runtime_db_snapshot_started"),
        "runtime_db_scan_complete": runtime.get("runtime_db_scan_complete"),
        "runtime_db_v2_detected": runtime.get("runtime_db_v2_detected"),
        "runtime_permission_status": runtime.get("runtime_permission_status"),
        "runtime_permission_reason_code": runtime.get(
            "runtime_permission_reason_code"
        ),
        "runtime_permission_repair_required": runtime.get(
            "runtime_permission_repair_required"
        ),
        "runtime_permission_apply_allowed": runtime.get(
            "runtime_permission_apply_allowed"
        ),
        "runtime_permission_findings": list(
            runtime.get("runtime_permission_findings") or []
        ),
        "remediation_codes": list(runtime.get("remediation_codes") or []),
        "stale_seconds": stale_seconds,
        "generic_stale_problem_threshold": generic_stale_problem_threshold,
        "targeted_stuck_count": len(stuck_findings),
        "generic_stale_count": int(runtime.get("generic_stale_count") or 0),
        "issue_type_counts": dict(issue_type_counts),
        "sample_findings": [
            _summarize_stuck_finding(item)
            for item in stuck_findings[: max(1, sample_limit)]
            if isinstance(item, dict)
        ],
        "sample_generic_stale_findings": [
            {
                "session_id": item.get("session_id"),
                "title": item.get("title"),
                "stale_seconds": item.get("stale_seconds"),
                "last_tool": item.get("last_tool"),
                "stale_cause_code": item.get("stale_cause_code"),
            }
            for item in generic_stale_findings[: max(1, sample_limit)]
            if isinstance(item, dict)
        ],
        "warnings": list(runtime.get("warnings") or []),
        "problems": list(runtime.get("problems") or []),
        "repair_commands": repair_commands,
    }


def command_continuation_report(as_json: bool, *, minutes: int, limit: int) -> int:
    path = gateway_event_audit_path(Path.cwd())
    # Drop unrelated events as they are decoded. Keep the time cutoff after
    # the read so the report still covers the same window.
    events = load_gateway_event_audit(path, hook="todo-continuation-enforcer")
    cutoff = datetime.now(UTC) - timedelta(minutes=max(1, minutes))

    continuation_events: list[dict[str, Any]] = []
    for event in events:
        ts = parse_gateway_event_ts(event.get("ts") or event.get("timestamp"))
        if ts is not None and ts < cutoff:
            continue
        continuation_events.append(event)

    reason_counts = Counter(
        str(event.get("reason_code") or "unknown") for event in continuation_events
    )
    stage_counts = Counter(
        str(event.get("stage") or "unknown") for event in continuation_events
    )
    assistant_message_open_todo_events = [
        {
            "ts": event.get("ts") or event.get("timestamp"),
            "session_id": event.get("session_id"),
            "trace_id": event.get("trace_id"),
            "open_todo_count": event.get("open_todo_count"),
        }
        for event in continuation_events
        if str(event.get("reason_code") or "")
        == "todo_continuation_assistant_message_with_open_todos"
    ]
    session_counts = Counter(
        str(event.get("session_id") or "unknown") for event in continuation_events
    )
    recent = continuation_events[-max(1, limit) :]
    payload = {
        "result": "PASS",
        "command": "continuation-report",
        "path": str(path),
        "minutes": max(1, minutes),
        "audit_enabled": gateway_event_audit_enabled(),
        "event_count": len(continuation_events),
        "reason_counts": dict(reason_counts),
        "stage_counts": dict(stage_counts),
        "assistant_message_open_todo_events": list(
            reversed(assistant_message_open_todo_events[-max(1, limit) :])
        ),
        "top_sessions": [
            {"session_id": session_id, "count": count}
            for session_id, count in session_counts.most_common(10)
        ],
        "recent_events": [
            {
                "ts": event.get("ts") or event.get("timestamp"),
                "stage": event.get("stage"),
                "reason_code": event.get("reason_code"),
                "session_id": event.get("session_id"),
                "trace_id": event.get("trace_id"),
                "decision_source": event.get("decision_source"),
                "llm_decision_char": event.get("llm_decision_char"),
                "llm_decision_mode": event.get("llm_decision_mode"),
            }
            for event in reversed(recent)
        ],
        "warnings": []
        if continuation_events
        else ["no todo-continuation-enforcer events found in the selected window"],
    }
    emit(payload, as_json=as_json)
    return 0


def gateway_sidecar_paths(cwd: Path) -> list[Path]:
    raw = os.environ.get("MY_OPENCODE_GATEWAY_CONFIG_PATH", "").strip()
    if raw:
        return [Path(raw).expanduser()]
    home = Path.home() / ".config" / "opencode" / "my_opencode" / "gateway-core.config.json"
    local = cwd / ".opencode" / "gateway-core.config.json"
    return [home, local] if local.exists() else [home]


def deep_merge_dicts(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = deep_merge_dicts(current, value)
        else:
            merged[key] = value
    return merged


def parse_positive_int_flag(raw: str) -> int | None:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def parse_non_negative_int_flag(raw: str) -> int | None:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def watchdog_settings() -> tuple[dict[str, Any], dict[str, Any], Path]:
    """Report effective selection and the editable layer, not hook tuning alone."""
    paths = gateway_sidecar_paths(Path.cwd())
    config: dict[str, Any] = {}
    sidecar: dict[str, Any] = {}
    for path in paths:
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            parsed = None
        sidecar = parsed if isinstance(parsed, dict) else {}
        config = deep_merge_dicts(config, sidecar) if isinstance(parsed, dict) else {}

    root, _ = load_config()
    plugins = root.get("plugin")
    for entry in plugins if isinstance(plugins, list) else []:
        if isinstance(entry, list) and plugin_enabled({"plugin": [entry]}, Path.home()):
            config = deep_merge_dicts(config, entry[1])
            break

    raw = config.get("longTurnWatchdog")
    section = raw if isinstance(raw, dict) else {}
    merged = dict(DEFAULT_LONG_TURN_WATCHDOG)
    merged.update(section)
    hooks = config.get("hooks")
    hooks = hooks if isinstance(hooks, dict) else {}
    order = hooks.get("order")
    hook = "long-turn-watchdog"
    selected = section.get("enabled") is True
    if isinstance(order, list):
        selected = not order or hook in order
    disabled = hooks.get("disabled", [])
    merged["enabled"] = (
        selected
        and hooks.get("enabled") is not False
        and section.get("enabled") is not False
        and isinstance(disabled, list)
        and hook not in disabled
    )
    overrides = sidecar.get("longTurnWatchdog")
    return merged, overrides if isinstance(overrides, dict) else {}, paths[-1]


def command_watchdog_status(as_json: bool) -> int:
    merged, sidecar_watchdog, sidecar_path = watchdog_settings()
    payload = {
        "result": "PASS",
        "config": str(sidecar_path),
        "watchdog": {
            "enabled": merged.get("enabled"),
            "warningThresholdMs": merged.get("warningThresholdMs"),
            "toolCallWarningThreshold": merged.get("toolCallWarningThreshold"),
            "reminderCooldownMs": merged.get("reminderCooldownMs"),
            "maxSessionStateEntries": merged.get("maxSessionStateEntries"),
            "prefix": merged.get("prefix"),
        },
        "sidecar_overrides": sidecar_watchdog,
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        watchdog = payload["watchdog"]
        print(f"enabled: {watchdog['enabled']}")
        print(f"warning_threshold_ms: {watchdog['warningThresholdMs']}")
        print(f"tool_call_threshold: {watchdog['toolCallWarningThreshold']}")
        print(f"reminder_cooldown_ms: {watchdog['reminderCooldownMs']}")
        print(f"config: {sidecar_path}")
        print(f"sidecar_overrides: {json.dumps(sidecar_watchdog)}")
    return 0


def command_watchdog_doctor(as_json: bool) -> int:
    watchdog, sidecar_section, sidecar_path = watchdog_settings()
    warnings: list[str] = []
    problems: list[str] = []
    quick_fixes: list[str] = []

    enabled = bool(watchdog.get("enabled"))
    warning_threshold_ms = int(watchdog.get("warningThresholdMs") or 0)
    tool_call_threshold = int(watchdog.get("toolCallWarningThreshold") or 0)
    reminder_cooldown_ms = int(watchdog.get("reminderCooldownMs") or 0)

    if warning_threshold_ms <= 0:
        problems.append("warning threshold must be a positive number of milliseconds")
    elif warning_threshold_ms < 60000:
        warnings.append(
            "warning threshold is under 60 seconds; users may see progress pulses too early"
        )
    if tool_call_threshold <= 0:
        problems.append("tool call threshold must be a positive integer")
    elif tool_call_threshold < 3:
        warnings.append(
            "tool call threshold is below 3; frequent tool-heavy turns may pulse too aggressively"
        )
    if reminder_cooldown_ms < 0:
        problems.append("reminder cooldown must be zero or greater")
    elif reminder_cooldown_ms == 0:
        warnings.append(
            "reminder cooldown is disabled; repeated turns can emit pulses without a cooldown gap"
        )

    if warning_threshold_ms != DEFAULT_LONG_TURN_WATCHDOG["warningThresholdMs"]:
        quick_fixes.append(
            f"/gateway watchdog set --warning-threshold-seconds {DEFAULT_LONG_TURN_WATCHDOG['warningThresholdMs'] // 1000}"
        )
    if tool_call_threshold != DEFAULT_LONG_TURN_WATCHDOG["toolCallWarningThreshold"]:
        quick_fixes.append(
            f"/gateway watchdog set --tool-call-threshold {DEFAULT_LONG_TURN_WATCHDOG['toolCallWarningThreshold']}"
        )

    payload = {
        "result": "PASS" if not problems else "FAIL",
        "config": str(sidecar_path),
        "watchdog": {
            "enabled": enabled,
            "warningThresholdMs": warning_threshold_ms,
            "toolCallWarningThreshold": tool_call_threshold,
            "reminderCooldownMs": reminder_cooldown_ms,
        },
        "defaults": DEFAULT_LONG_TURN_WATCHDOG,
        "sidecar_overrides": sidecar_section,
        "problems": problems,
        "warnings": warnings,
        "quick_fixes": quick_fixes,
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"result: {payload['result']}")
        print(f"enabled: {enabled}")
        print(f"warning_threshold_ms: {warning_threshold_ms}")
        print(f"tool_call_threshold: {tool_call_threshold}")
        print(f"reminder_cooldown_ms: {reminder_cooldown_ms}")
        print(f"config: {sidecar_path}")
        print(f"problems: {len(problems)}")
        for item in problems:
            print(f"- problem: {item}")
        print(f"warnings: {len(warnings)}")
        for item in warnings:
            print(f"- warning: {item}")
        if quick_fixes:
            print("quick_fixes:")
            for item in quick_fixes:
                print(f"- {item}")
    return 0


def command_watchdog_update(
    as_json: bool,
    *,
    enabled: bool | None = None,
    warning_threshold_ms: int | None = None,
    tool_call_threshold: int | None = None,
    reminder_cooldown_ms: int | None = None,
) -> int:
    from config_layering import ConfigFileParticipant, edit_layered_config

    sidecar_path = gateway_sidecar_paths(Path.cwd())[-1]

    def mutate(sidecar_config: dict[str, Any]) -> None:
        current_any = sidecar_config.get("longTurnWatchdog")
        current = dict(current_any) if isinstance(current_any, dict) else {}
        if enabled is not None:
            current["enabled"] = enabled
        if warning_threshold_ms is not None:
            current["warningThresholdMs"] = warning_threshold_ms
        if tool_call_threshold is not None:
            current["toolCallWarningThreshold"] = tool_call_threshold
        if reminder_cooldown_ms is not None:
            current["reminderCooldownMs"] = reminder_cooldown_ms
        sidecar_config["longTurnWatchdog"] = current

    result = edit_layered_config(
        lambda _config: None,
        direct_participants=(ConfigFileParticipant(sidecar_path, mutate),),
    )
    sidecar_path = result.files[-1].path

    merged, current, _ = watchdog_settings()
    payload = {
        "result": "PASS",
        "config": str(sidecar_path),
        "watchdog": {
            "enabled": merged.get("enabled"),
            "warningThresholdMs": merged.get("warningThresholdMs"),
            "toolCallWarningThreshold": merged.get("toolCallWarningThreshold"),
            "reminderCooldownMs": merged.get("reminderCooldownMs"),
        },
        "sidecar_overrides": current,
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"enabled: {payload['watchdog']['enabled']}")
        print(f"warning_threshold_ms: {payload['watchdog']['warningThresholdMs']}")
        print(f"tool_call_threshold: {payload['watchdog']['toolCallWarningThreshold']}")
        print(f"reminder_cooldown_ms: {payload['watchdog']['reminderCooldownMs']}")
        print(f"config: {sidecar_path}")
    return 0


MISTAKE_LEDGER_RELATIVE_PATH = Path(".opencode") / "mistake-ledger.jsonl"
MISTAKE_LEDGER_TAIL_BYTES = 256 * 1024
MISTAKE_LEDGER_MAX_RECORDS = 500
MISTAKE_LEDGER_CATEGORIES = {"completion_without_validation"}


def gateway_mistake_ledger_path(cwd: Path) -> Path:
    """Return the fixed workspace-local ledger path shared with gateway-core."""
    return cwd / MISTAKE_LEDGER_RELATIVE_PATH


def _empty_mistake_ledger_summary(*, exists: bool) -> dict[str, Any]:
    return {
        "exists": exists,
        "window_entry_count": 0,
        "window_category_counts": {},
        "invalid_lines": 0,
        "truncated": False,
        "last_entry": None,
    }


def _safe_mistake_ledger_timestamp(value: Any) -> str | None:
    if not isinstance(value, str) or not value or len(value) > 64:
        return None
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value


def _safe_mistake_ledger_category(value: Any) -> str:
    category = str(value or "").strip()
    return category if category in MISTAKE_LEDGER_CATEGORIES else "unknown"


def _mistake_ledger_error(error_code: str) -> dict[str, Any]:
    summary = _empty_mistake_ledger_summary(exists=True)
    summary["error_code"] = error_code
    return summary


def _read_mistake_ledger_tail(descriptor: int, size: int) -> tuple[bytes, bool]:
    start = max(0, size - MISTAKE_LEDGER_TAIL_BYTES)
    os.lseek(descriptor, start, os.SEEK_SET)
    remaining = min(size, MISTAKE_LEDGER_TAIL_BYTES)
    chunks: list[bytes] = []
    while remaining > 0:
        chunk = os.read(descriptor, min(64 * 1024, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    data = b"".join(chunks)
    truncated = start > 0
    if truncated:
        _, separator, data = data.partition(b"\n")
        if not separator:
            data = b""
    return data, truncated


def gateway_mistake_ledger_summary(cwd: Path) -> dict[str, Any]:
    path = gateway_mistake_ledger_path(cwd)
    try:
        path_state = path.lstat()
    except FileNotFoundError:
        return _empty_mistake_ledger_summary(exists=False)
    except OSError:
        return _mistake_ledger_error("mistake_ledger_read_failed")

    try:
        parent_state = path.parent.lstat()
    except OSError:
        return _mistake_ledger_error("mistake_ledger_unsafe_directory")
    if not stat.S_ISDIR(parent_state.st_mode) or stat.S_ISLNK(parent_state.st_mode):
        return _mistake_ledger_error("mistake_ledger_unsafe_directory")
    if parent_state.st_mode & 0o022:
        return _mistake_ledger_error("mistake_ledger_unsafe_directory")
    if not stat.S_ISREG(path_state.st_mode) or stat.S_ISLNK(path_state.st_mode) or path_state.st_nlink != 1:
        return _mistake_ledger_error("mistake_ledger_unsafe_file")
    if path_state.st_mode & 0o077:
        return _mistake_ledger_error("mistake_ledger_unsafe_permissions")
    if not hasattr(os, "getuid") or not hasattr(os, "O_NOFOLLOW"):
        return _mistake_ledger_error("mistake_ledger_unsupported_platform")
    current_uid = os.getuid()
    if parent_state.st_uid != current_uid or path_state.st_uid != current_uid:
        return _mistake_ledger_error("mistake_ledger_ownership_mismatch")

    descriptor: int | None = None
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW
        if hasattr(os, "O_CLOEXEC"):
            flags |= os.O_CLOEXEC
        descriptor = os.open(path, flags)
        opened = os.fstat(descriptor)
        if (
            not stat.S_ISREG(opened.st_mode)
            or opened.st_nlink != 1
            or opened.st_uid != current_uid
            or opened.st_dev != path_state.st_dev
            or opened.st_ino != path_state.st_ino
            or opened.st_mode & 0o077
        ):
            return _mistake_ledger_error("mistake_ledger_target_changed")
        data, truncated = _read_mistake_ledger_tail(descriptor, opened.st_size)
    except OSError:
        return _mistake_ledger_error("mistake_ledger_read_failed")
    finally:
        if descriptor is not None:
            os.close(descriptor)

    raw_lines = data.decode("utf-8", errors="replace").splitlines()
    if len(raw_lines) > MISTAKE_LEDGER_MAX_RECORDS:
        raw_lines = raw_lines[-MISTAKE_LEDGER_MAX_RECORDS:]
        truncated = True
    window_entry_count = 0
    invalid_lines = 0
    window_category_counts: dict[str, int] = {}
    last_entry: dict[str, Any] | None = None
    for raw_line in raw_lines:
        line = raw_line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            invalid_lines += 1
            continue
        if not isinstance(entry, dict):
            invalid_lines += 1
            continue
        window_entry_count += 1
        category = _safe_mistake_ledger_category(entry.get("category"))
        window_category_counts[category] = window_category_counts.get(category, 0) + 1
        last_entry = {
            "ts": _safe_mistake_ledger_timestamp(entry.get("ts")),
            "category": category,
        }
    return {
        "exists": True,
        "window_entry_count": window_entry_count,
        "window_category_counts": window_category_counts,
        "invalid_lines": invalid_lines,
        "truncated": truncated,
        "last_entry": last_entry,
    }


def gateway_audit_summaries(cwd: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Read both status views from the same open file, even across rotation."""
    path = gateway_event_audit_path(cwd)
    latency = _HookDispatchLatency()
    counters = _event_counters(path, latency)
    if counters.get("read_error"):
        # Neither report should publish a partial read.
        latency.reset()
    return _latency_summary(path, latency), counters


def gateway_event_counters(cwd: Path) -> dict[str, Any]:
    return _event_counters(gateway_event_audit_path(cwd))


def _event_counters(
    path: Path, latency: _HookDispatchLatency | None = None
) -> dict[str, Any]:
    if not path.exists():
        return {
            "audit_path": str(path),
            "counter_semantics": "hook_audit_events",
            "total_events": 0,
            "context_warnings_triggered": 0,
            "compactions_triggered": 0,
            "global_process_pressure_warnings": 0,
            "global_process_pressure_critical_events": 0,
            "delegation_fallback_matches": 0,
            "ambiguous_cleanup_skips": 0,
            "stale_prunes": 0,
            "stale_loop_expirations": 0,
            "delegation_fallback_match_events": 0,
            "ambiguous_cleanup_skip_events": 0,
            "stale_prune_events": 0,
            "stale_loop_expiration_events": 0,
            "recent_window_minutes": 30,
            "recent_context_warnings": 0,
            "recent_compactions": 0,
            "recent_global_process_pressure_warnings": 0,
            "recent_global_process_pressure_critical_events": 0,
            "recent_delegation_fallback_matches": 0,
            "recent_ambiguous_cleanup_skips": 0,
            "recent_stale_prunes": 0,
            "recent_stale_loop_expirations": 0,
            "recent_delegation_fallback_match_events": 0,
            "recent_ambiguous_cleanup_skip_events": 0,
            "recent_stale_prune_events": 0,
            "recent_stale_loop_expiration_events": 0,
            "session_pressure_attribution": [],
            "last_critical_triggered_at": None,
            "last_triggered_at": None,
        }

    total_events = 0
    context_warnings = 0
    compactions = 0
    global_pressure_warnings = 0
    global_pressure_critical_events = 0
    delegation_fallback_matches = 0
    ambiguous_cleanup_skips = 0
    stale_prunes = 0
    stale_loop_expirations = 0
    recent_context_warnings = 0
    recent_compactions = 0
    recent_global_pressure_warnings = 0
    recent_global_pressure_critical_events = 0
    recent_delegation_fallback_matches = 0
    recent_ambiguous_cleanup_skips = 0
    recent_stale_prunes = 0
    recent_stale_loop_expirations = 0
    attribution: dict[str, dict[str, Any]] = {}
    recent_window_minutes = 30
    now_utc = datetime.now(UTC)
    last_triggered_at: str | None = None
    last_critical_triggered_at: str | None = None
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                payload = _audit_record(line)
                if latency is not None:
                    latency.record_line(line, payload)
                if payload is None:
                    continue
                total_events += 1
                reason_code = str(payload.get("reason_code") or "")
                session_id = str(payload.get("session_id") or "").strip()
                event_time: datetime | None = None
                for key in ("timestamp", "ts", "time"):
                    event_time = parse_iso(payload.get(key))
                    if event_time is not None:
                        break
                in_recent_window = False
                if event_time is not None:
                    delta_seconds = (now_utc - event_time).total_seconds()
                    in_recent_window = (
                        0 <= delta_seconds <= (recent_window_minutes * 60)
                    )
                if reason_code == "context_warning_appended":
                    context_warnings += 1
                    if in_recent_window:
                        recent_context_warnings += 1
                elif reason_code == "session_compacted_preemptively":
                    compactions += 1
                    if in_recent_window:
                        recent_compactions += 1
                elif reason_code in {
                    "global_process_pressure_warning_appended",
                    "global_process_pressure_warning_detected_no_append",
                }:
                    global_pressure_warnings += 1
                    if in_recent_window:
                        recent_global_pressure_warnings += 1
                    if session_id:
                        row = attribution.setdefault(
                            session_id,
                            {
                                "session_id": session_id,
                                "warning_events": 0,
                                "critical_events": 0,
                                "observed_global_rss_mb": 0.0,
                                "last_event_at": None,
                            },
                        )
                        row["warning_events"] = int(row["warning_events"]) + 1
                elif reason_code in {
                    "global_process_pressure_critical_appended",
                    "global_process_pressure_critical_detected_no_append",
                }:
                    global_pressure_critical_events += 1
                    if in_recent_window:
                        recent_global_pressure_critical_events += 1
                    if session_id:
                        row = attribution.setdefault(
                            session_id,
                            {
                                "session_id": session_id,
                                "warning_events": 0,
                                "critical_events": 0,
                                "observed_global_rss_mb": 0.0,
                                "last_event_at": None,
                            },
                        )
                        row["critical_events"] = int(row["critical_events"]) + 1
                elif reason_code in {
                    "delegation_concurrency_trace_fallback_matched",
                    "delegation_concurrency_subagent_fallback_matched",
                    "subagent_lifecycle_trace_fallback_matched",
                    "subagent_lifecycle_subagent_fallback_matched",
                }:
                    delegation_fallback_matches += 1
                    if in_recent_window:
                        recent_delegation_fallback_matches += 1
                elif reason_code in {
                    "delegation_concurrency_after_ambiguous_skip",
                    "subagent_lifecycle_after_ambiguous_skip",
                }:
                    ambiguous_cleanup_skips += 1
                    if in_recent_window:
                        recent_ambiguous_cleanup_skips += 1
                elif reason_code == "delegation_concurrency_stale_pruned":
                    stale_prunes += 1
                    if in_recent_window:
                        recent_stale_prunes += 1
                elif reason_code == "stale_loop_expired":
                    stale_loop_expirations += 1
                    if in_recent_window:
                        recent_stale_loop_expirations += 1
                rss_value = payload.get("max_rss_mb")
                if (
                    session_id
                    and isinstance(rss_value, (int, float))
                    and in_recent_window
                ):
                    row = attribution.setdefault(
                        session_id,
                        {
                            "session_id": session_id,
                            "warning_events": 0,
                            "critical_events": 0,
                            "observed_global_rss_mb": 0.0,
                            "last_event_at": None,
                        },
                    )
                    row["observed_global_rss_mb"] = max(
                        float(row["observed_global_rss_mb"]), float(rss_value)
                    )
                if reason_code in {
                    "context_warning_appended",
                    "session_compacted_preemptively",
                    "global_process_pressure_warning_appended",
                    "global_process_pressure_warning_detected_no_append",
                    "global_process_pressure_critical_appended",
                    "global_process_pressure_critical_detected_no_append",
                }:
                    if event_time is not None:
                        last_triggered_at = event_time.isoformat()
                        if session_id and session_id in attribution:
                            attribution[session_id]["last_event_at"] = (
                                event_time.isoformat()
                            )
                    else:
                        for key in ("timestamp", "ts", "time"):
                            value = payload.get(key)
                            if isinstance(value, str) and value.strip():
                                last_triggered_at = value.strip()
                                if session_id and session_id in attribution:
                                    attribution[session_id]["last_event_at"] = (
                                        value.strip()
                                    )
                                break
                if reason_code in {
                    "global_process_pressure_critical_appended",
                    "global_process_pressure_critical_detected_no_append",
                }:
                    if event_time is not None:
                        last_critical_triggered_at = event_time.isoformat()
                    else:
                        for key in ("timestamp", "ts", "time"):
                            value = payload.get(key)
                            if isinstance(value, str) and value.strip():
                                last_critical_triggered_at = value.strip()
                                break
    except (OSError, UnicodeDecodeError):
        return {
            "audit_path": str(path),
            "counter_semantics": "hook_audit_events",
            "total_events": 0,
            "context_warnings_triggered": 0,
            "compactions_triggered": 0,
            "recent_window_minutes": recent_window_minutes,
            "recent_context_warnings": 0,
            "recent_compactions": 0,
            "global_process_pressure_warnings": 0,
            "recent_global_process_pressure_warnings": 0,
            "global_process_pressure_critical_events": 0,
            "recent_global_process_pressure_critical_events": 0,
            "delegation_fallback_matches": 0,
            "ambiguous_cleanup_skips": 0,
            "stale_prunes": 0,
            "stale_loop_expirations": 0,
            "delegation_fallback_match_events": 0,
            "ambiguous_cleanup_skip_events": 0,
            "stale_prune_events": 0,
            "stale_loop_expiration_events": 0,
            "recent_delegation_fallback_matches": 0,
            "recent_ambiguous_cleanup_skips": 0,
            "recent_stale_prunes": 0,
            "recent_stale_loop_expirations": 0,
            "recent_delegation_fallback_match_events": 0,
            "recent_ambiguous_cleanup_skip_events": 0,
            "recent_stale_prune_events": 0,
            "recent_stale_loop_expiration_events": 0,
            "session_pressure_attribution": [],
            "last_critical_triggered_at": None,
            "last_triggered_at": None,
            "read_error": True,
        }

    attribution_rows = sorted(
        [
            row
            for row in attribution.values()
            if isinstance(row.get("last_event_at"), str)
            and (
                (
                    lambda dt: (
                        dt is not None
                        and 0
                        <= (now_utc - dt).total_seconds()
                        <= (recent_window_minutes * 60)
                    )
                )(parse_iso(row.get("last_event_at")))
            )
        ],
        key=lambda row: (
            int(row.get("critical_events") or 0),
            float(row.get("observed_global_rss_mb") or 0),
            int(row.get("warning_events") or 0),
        ),
        reverse=True,
    )[:5]
    for row in attribution_rows:
        row["attribution_scope"] = "global_sample_observed_during_session_event"

    return {
        "audit_path": str(path),
        "counter_semantics": "hook_audit_events",
        "total_events": total_events,
        "context_warnings_triggered": context_warnings,
        "compactions_triggered": compactions,
        "recent_window_minutes": recent_window_minutes,
        "recent_context_warnings": recent_context_warnings,
        "recent_compactions": recent_compactions,
        "global_process_pressure_warnings": global_pressure_warnings,
        "recent_global_process_pressure_warnings": recent_global_pressure_warnings,
        "global_process_pressure_critical_events": global_pressure_critical_events,
        "recent_global_process_pressure_critical_events": recent_global_pressure_critical_events,
        "delegation_fallback_matches": delegation_fallback_matches,
        "ambiguous_cleanup_skips": ambiguous_cleanup_skips,
        "stale_prunes": stale_prunes,
        "stale_loop_expirations": stale_loop_expirations,
        "delegation_fallback_match_events": delegation_fallback_matches,
        "ambiguous_cleanup_skip_events": ambiguous_cleanup_skips,
        "stale_prune_events": stale_prunes,
        "stale_loop_expiration_events": stale_loop_expirations,
        "recent_delegation_fallback_matches": recent_delegation_fallback_matches,
        "recent_ambiguous_cleanup_skips": recent_ambiguous_cleanup_skips,
        "recent_stale_prunes": recent_stale_prunes,
        "recent_stale_loop_expirations": recent_stale_loop_expirations,
        "recent_delegation_fallback_match_events": recent_delegation_fallback_matches,
        "recent_ambiguous_cleanup_skip_events": recent_ambiguous_cleanup_skips,
        "recent_stale_prune_events": recent_stale_prunes,
        "recent_stale_loop_expiration_events": recent_stale_loop_expirations,
        "session_pressure_attribution": attribution_rows,
        "last_critical_triggered_at": last_critical_triggered_at,
        "last_triggered_at": last_triggered_at,
    }


def parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def runtime_staleness(home: Path) -> dict[str, Any]:
    runtime_path = (
        home
        / ".config"
        / "opencode"
        / "my_opencode"
        / "runtime"
        / "autopilot_runtime.json"
    )
    if not runtime_path.exists():
        return {
            "exists": False,
            "path": str(runtime_path),
            "status": None,
            "is_stale_running": False,
            "age_minutes": None,
            "blockers": [],
        }
    try:
        payload = json.loads(runtime_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {
            "exists": True,
            "path": str(runtime_path),
            "status": None,
            "is_stale_running": False,
            "age_minutes": None,
            "blockers": [],
            "read_error": True,
        }
    runtime = payload if isinstance(payload, dict) else {}
    status = str(runtime.get("status") or "").strip().lower()
    blockers_any = runtime.get("blockers")
    blockers = blockers_any if isinstance(blockers_any, list) else []
    updated_at = parse_iso(runtime.get("updated_at"))
    age_minutes: int | None = None
    if updated_at is not None:
        age_minutes = int((datetime.now(UTC) - updated_at).total_seconds() / 60)
    is_stale_running = (
        status == "running" and age_minutes is not None and age_minutes >= 30
    )
    return {
        "exists": True,
        "path": str(runtime_path),
        "status": status or None,
        "is_stale_running": is_stale_running,
        "age_minutes": age_minutes,
        "blockers": [str(item) for item in blockers if isinstance(item, str)],
    }


def process_pressure(config: dict[str, Any] | None = None) -> dict[str, Any]:
    def is_opencode_command(command: str) -> bool:
        lowered = command.strip().lower()
        if not lowered:
            return False
        return bool(re.search(r"(^|[\s/])opencode(\s|$)", lowered))

    def parse_elapsed_seconds(value: str) -> int:
        text = value.strip()
        if not text:
            return 0
        days = 0
        clock = text
        if "-" in text:
            parts = text.split("-", 1)
            try:
                days = int(parts[0])
            except ValueError:
                days = 0
            clock = parts[1] if len(parts) > 1 else ""
        chunks = clock.split(":")
        try:
            nums = [int(item) for item in chunks]
        except ValueError:
            return 0
        hours = 0
        minutes = 0
        seconds = 0
        if len(nums) == 3:
            hours, minutes, seconds = nums
        elif len(nums) == 2:
            minutes, seconds = nums
        elif len(nums) == 1:
            seconds = nums[0]
        return max(0, days * 86400 + hours * 3600 + minutes * 60 + seconds)

    def duration_threshold_seconds(raw: Any) -> int:
        text = str(raw or "").strip().lower()
        match = re.match(
            r"^(\d+)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)$",
            text,
        )
        if not match:
            return 0
        value = int(match.group(1))
        unit = match.group(2)
        if unit in {"s", "sec", "secs", "second", "seconds"}:
            return value
        if unit in {"m", "min", "mins", "minute", "minutes"}:
            return value * 60
        if unit in {"h", "hr", "hrs", "hour", "hours"}:
            return value * 3600
        return value * 86400

    def size_to_mb(raw: Any) -> float:
        text = str(raw or "").strip().upper()
        if not text:
            return 0.0
        match = re.match(r"^([0-9]+(?:\.[0-9]+)?)\s*([KMGTP])(?:B)?$", text)
        if not match:
            return 0.0
        value = float(match.group(1))
        unit = match.group(2)
        factors = {
            "K": 1 / 1024,
            "M": 1.0,
            "G": 1024.0,
            "T": 1024.0 * 1024.0,
            "P": 1024.0 * 1024.0 * 1024.0,
        }
        return round(value * factors.get(unit, 0.0), 1)

    def resolve_self_session(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
        by_pid = {
            int(row["pid"]): row for row in rows if isinstance(row.get("pid"), int)
        }
        current = os.getpid()
        visited: set[int] = set()
        while current > 1 and current not in visited:
            visited.add(current)
            row = by_pid.get(current)
            if row is None:
                break
            if is_opencode_command(str(row.get("command") or "")):
                cwd = ""
                try:
                    lsof = subprocess.run(
                        ["lsof", "-a", "-p", str(current), "-d", "cwd", "-Fn"],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=2,
                    )
                    if lsof.returncode == 0:
                        for item in lsof.stdout.splitlines():
                            if item.startswith("n"):
                                cwd = item[1:].strip()
                                break
                except Exception:
                    cwd = ""
                return {
                    "pid": current,
                    "cpu_pct": float(row.get("cpu_pct") or 0),
                    "mem_pct": float(row.get("mem_pct") or 0),
                    "rss_mb": float(row.get("rss_mb") or 0),
                    "elapsed": str(row.get("elapsed") or ""),
                    "elapsed_seconds": int(row.get("elapsed_seconds") or 0),
                    "cwd": cwd,
                }
            current = int(row.get("ppid") or 0)
        return None

    try:
        result = subprocess.run(
            ["ps", "-axo", "pid=,ppid=,pcpu=,pmem=,rss=,etime=,tty=,command="],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except Exception:
        return {
            "sampled": False,
            "opencode_process_count": 0,
            "continue_process_count": 0,
            "max_rss_mb": 0,
            "high_rss": [],
            "self_session": None,
        }
    if result.returncode != 0:
        return {
            "sampled": False,
            "opencode_process_count": 0,
            "continue_process_count": 0,
            "max_rss_mb": 0,
            "high_rss": [],
            "self_session": None,
        }

    rows: list[dict[str, Any]] = []
    rows_by_pid: dict[int, dict[str, Any]] = {}
    opencode_process_count = 0
    continue_process_count = 0
    max_rss_kb = 0
    opencode_rss_total_mb = 0.0
    high_rss: list[dict[str, Any]] = []
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split(maxsplit=7)
        if len(parts) < 8:
            continue
        (
            pid_text,
            ppid_text,
            cpu_text,
            mem_text,
            rss_text,
            elapsed_text,
            tty_text,
            command,
        ) = parts
        lowered = command.lower()
        try:
            pid = int(pid_text)
        except ValueError:
            continue
        try:
            ppid = int(ppid_text)
        except ValueError:
            ppid = 0
        try:
            cpu_pct = float(cpu_text)
        except ValueError:
            cpu_pct = 0.0
        try:
            mem_pct = float(mem_text)
        except ValueError:
            mem_pct = 0.0
        try:
            rss_kb = int(rss_text)
        except ValueError:
            rss_kb = 0
        row = {
            "pid": pid,
            "ppid": ppid,
            "cpu_pct": cpu_pct,
            "mem_pct": mem_pct,
            "rss_mb": round(rss_kb / 1024, 1),
            "elapsed": elapsed_text,
            "elapsed_seconds": parse_elapsed_seconds(elapsed_text),
            "tty": tty_text,
            "command": command,
        }
        rows.append(row)
        rows_by_pid[pid] = row
        if not is_opencode_command(command):
            continue
        opencode_process_count += 1
        opencode_rss_total_mb += round(rss_kb / 1024, 1)
        if "--continue" in lowered:
            continue_process_count += 1
        if rss_kb > max_rss_kb:
            max_rss_kb = rss_kb
        if rss_kb >= 1_000_000:
            command_preview = command.strip()
            if command_preview:
                try:
                    command_preview = shlex.join(shlex.split(command_preview)[:8])
                except ValueError:
                    command_preview = command_preview[:180]
            high_rss.append(
                {
                    "pid": pid,
                    "rss_mb": round(rss_kb / 1024, 1),
                    "elapsed": elapsed_text,
                    "command": command_preview,
                }
            )

    top_footprint_by_pid: dict[int, float] = {}
    try:
        top_result = subprocess.run(
            ["top", "-l", "1", "-stats", "pid,command,mem"],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
        if top_result.returncode == 0:
            for raw_line in top_result.stdout.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                match = re.match(r"^(\d+)\s+(\S+)\s+([0-9.]+\s*[KMGTP](?:B)?)$", line)
                if not match:
                    continue
                pid = int(match.group(1))
                command_name = match.group(2).lower()
                if pid not in rows_by_pid:
                    continue
                if not (
                    "opencode" in command_name
                    or is_opencode_command(str(rows_by_pid[pid].get("command") or ""))
                ):
                    continue
                top_footprint_by_pid[pid] = size_to_mb(match.group(3))
    except Exception:
        top_footprint_by_pid = {}

    max_footprint_mb = 0.0
    high_footprint: list[dict[str, Any]] = []
    for pid, footprint_mb in top_footprint_by_pid.items():
        if footprint_mb > max_footprint_mb:
            max_footprint_mb = footprint_mb
        if footprint_mb >= 1024:
            row = rows_by_pid.get(pid, {})
            high_footprint.append(
                {
                    "pid": pid,
                    "footprint_mb": round(footprint_mb, 1),
                    "rss_mb": float(row.get("rss_mb") or 0.0),
                    "elapsed": str(row.get("elapsed") or ""),
                    "command": str(row.get("command") or "")[:180],
                }
            )

    opencode_footprint_total_mb = round(sum(top_footprint_by_pid.values()), 1)

    swap_total_mb = 0.0
    swap_used_mb = 0.0
    swap_free_mb = 0.0
    try:
        swap_result = subprocess.run(
            ["sysctl", "vm.swapusage"],
            capture_output=True,
            text=True,
            check=False,
            timeout=3,
        )
        if swap_result.returncode == 0:
            text = swap_result.stdout
            total_match = re.search(r"total\s*=\s*([0-9.]+\s*[KMGTP](?:B)?)", text)
            used_match = re.search(r"used\s*=\s*([0-9.]+\s*[KMGTP](?:B)?)", text)
            free_match = re.search(r"free\s*=\s*([0-9.]+\s*[KMGTP](?:B)?)", text)
            swap_total_mb = size_to_mb(total_match.group(1) if total_match else "")
            swap_used_mb = size_to_mb(used_match.group(1) if used_match else "")
            swap_free_mb = size_to_mb(free_match.group(1) if free_match else "")
    except Exception:
        swap_total_mb = 0.0
        swap_used_mb = 0.0
        swap_free_mb = 0.0

    self_session = resolve_self_session(rows)
    pressure_cfg_any = (
        config.get("globalProcessPressure") if isinstance(config, dict) else {}
    )
    pressure_cfg = pressure_cfg_any if isinstance(pressure_cfg_any, dict) else {}
    operator = (
        "all"
        if str(pressure_cfg.get("selfSeverityOperator") or "").strip().lower() == "all"
        else "any"
    )
    high_cpu = float(pressure_cfg.get("selfHighCpuPct") or 100)
    high_rss_threshold = float(pressure_cfg.get("selfHighRssMb") or 10240)
    high_elapsed_seconds = duration_threshold_seconds(
        pressure_cfg.get("selfHighElapsed") or "5h"
    )
    high_label = str(pressure_cfg.get("selfHighLabel") or "HIGH").strip() or "HIGH"
    low_label = str(pressure_cfg.get("selfLowLabel") or "LOW").strip() or "LOW"

    conditions: list[bool] = []
    cpu_match = bool(
        self_session
        and high_cpu > 0
        and float(self_session.get("cpu_pct") or 0) >= high_cpu
    )
    rss_match = bool(
        self_session
        and high_rss_threshold > 0
        and float(self_session.get("rss_mb") or 0) >= high_rss_threshold
    )
    elapsed_match = bool(
        self_session
        and high_elapsed_seconds > 0
        and int(self_session.get("elapsed_seconds") or 0) >= high_elapsed_seconds
    )
    if high_cpu > 0:
        conditions.append(cpu_match)
    if high_rss_threshold > 0:
        conditions.append(rss_match)
    if high_elapsed_seconds > 0:
        conditions.append(elapsed_match)
    is_high = False
    if conditions:
        is_high = all(conditions) if operator == "all" else any(conditions)

    if self_session is not None:
        self_session["severity"] = high_label if is_high else low_label
        self_session["severity_operator"] = operator
        self_session["thresholds"] = {
            "cpu_pct": high_cpu,
            "rss_mb": high_rss_threshold,
            "elapsed_seconds": high_elapsed_seconds,
        }
        self_session["matches"] = {
            "cpu": cpu_match,
            "rss": rss_match,
            "elapsed": elapsed_match,
        }

    return {
        "sampled": True,
        "opencode_process_count": opencode_process_count,
        "continue_process_count": continue_process_count,
        "max_rss_mb": round(max_rss_kb / 1024, 1),
        "opencode_rss_total_mb": round(opencode_rss_total_mb, 1),
        "max_footprint_mb": round(max_footprint_mb, 1),
        "max_pressure_mb": round(max(round(max_rss_kb / 1024, 1), max_footprint_mb), 1),
        "opencode_footprint_total_mb": opencode_footprint_total_mb,
        "high_rss": high_rss[:5],
        "high_footprint": sorted(
            high_footprint,
            key=lambda item: float(item.get("footprint_mb") or 0.0),
            reverse=True,
        )[:5],
        "swap": {
            "total_mb": swap_total_mb,
            "used_mb": swap_used_mb,
            "free_mb": swap_free_mb,
        },
        "self_session": self_session,
    }


# Returns gateway-core hook diagnostics for source and dist artifacts.
def hook_diagnostics(pdir: Path) -> dict[str, Any]:
    src_index = pdir / "src" / "index.ts"
    src_hook_files = [
        pdir / "src" / "hooks" / "autopilot-loop" / "index.ts",
        pdir / "src" / "hooks" / "continuation" / "index.ts",
        pdir / "src" / "hooks" / "safety" / "index.ts",
    ]
    dist_index = pdir / "dist" / "index.js"
    dist_hook_files = [
        pdir / "dist" / "hooks" / "autopilot-loop" / "index.js",
        pdir / "dist" / "hooks" / "continuation" / "index.js",
        pdir / "dist" / "hooks" / "safety" / "index.js",
    ]
    src_state_protocol = pdir / "src" / "state" / "protocol.ts"
    dist_state_protocol = pdir / "dist" / "state" / "protocol.js"

    content = ""
    if dist_index.exists():
        try:
            content = dist_index.read_text(encoding="utf-8")
        except OSError:
            content = ""

    autopilot_loop_content = ""
    autopilot_loop_path = pdir / "dist" / "hooks" / "autopilot-loop" / "index.js"
    if autopilot_loop_path.exists():
        try:
            autopilot_loop_content = autopilot_loop_path.read_text(encoding="utf-8")
        except OSError:
            autopilot_loop_content = ""

    continuation_content = ""
    continuation_path = pdir / "dist" / "hooks" / "continuation" / "index.js"
    if continuation_path.exists():
        try:
            continuation_content = continuation_path.read_text(encoding="utf-8")
        except OSError:
            continuation_content = ""

    safety_content = ""
    safety_path = pdir / "dist" / "hooks" / "safety" / "index.js"
    if safety_path.exists():
        try:
            safety_content = safety_path.read_text(encoding="utf-8")
        except OSError:
            safety_content = ""

    return {
        "source_index_exists": src_index.exists(),
        "source_hooks_exist": all(path.exists() for path in src_hook_files),
        "source_state_protocol_exists": src_state_protocol.exists(),
        "dist_index_exists": dist_index.exists(),
        "dist_hooks_exist": all(path.exists() for path in dist_hook_files),
        "dist_state_protocol_exists": dist_state_protocol.exists(),
        "dist_exposes_tool_execute_before": '"tool.execute.before"' in content,
        "dist_exposes_command_execute_before": '"command.execute.before"' in content,
        "dist_exposes_command_execute_after": '"command.execute.after"' in content,
        "dist_exposes_chat_message": '"chat.message"' in content,
        "dist_exposes_messages_transform": '"experimental.chat.messages.transform"'
        in content,
        "dist_autopilot_handles_slashcommand": "tool.execute.before"
        in autopilot_loop_content
        and "slashcommand" in autopilot_loop_content,
        "dist_continuation_handles_session_idle": "session.idle"
        in continuation_content,
        "dist_safety_handles_session_deleted": "session.deleted" in safety_content,
        "dist_safety_handles_session_error": "session.error" in safety_content,
    }


# Resolves effective bun availability with optional deterministic overrides.
def bun_runtime_available() -> bool:
    forced = (
        os.environ.get("MY_OPENCODE_GATEWAY_FORCE_BUN_AVAILABLE", "").strip().lower()
    )
    if forced in {"1", "true", "yes", "on"}:
        return True
    if forced in {"0", "false", "no", "off"}:
        return False
    return shutil.which("bun") is not None


def opencode_major_version() -> int | None:
    """Detect the CLI version without assuming an unavailable binary is V1."""
    try:
        return _parse_opencode_major(probe_opencode_version())
    except OpenCodeVersionProbeError:
        return None


def _parse_opencode_major(version: str) -> int | None:
    match = re.fullmatch(
        r"(?:opencode\s+)?v?(\d+)\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?",
        version,
    )
    return int(match.group(1)) if match else None


# Resolves active gateway runtime mode and deterministic reason code.
def gateway_runtime_mode(
    *,
    enabled: bool,
    bun_available: bool,
    hooks: dict[str, Any],
    opencode_major: int | None = None,
) -> dict[str, Any]:
    del bun_available
    required_dist_flags = [
        "dist_exposes_tool_execute_before",
        "dist_exposes_command_execute_before",
        "dist_exposes_command_execute_after",
        "dist_exposes_chat_message",
        "dist_exposes_messages_transform",
        "dist_autopilot_handles_slashcommand",
        "dist_continuation_handles_session_idle",
        "dist_safety_handles_session_deleted",
        "dist_safety_handles_session_error",
        "dist_state_protocol_exists",
    ]
    missing = [flag for flag in required_dist_flags if hooks.get(flag) is not True]
    plugin_ready = (
        enabled
        and hooks.get("dist_index_exists") is True
        and not missing
    )
    mode = "plugin_gateway" if plugin_ready else "python_command_bridge"
    reason_code = GATEWAY_PLUGIN_READY
    if not enabled:
        reason_code = GATEWAY_PLUGIN_DISABLED
    elif opencode_major is None:
        mode = "python_command_bridge"
        reason_code = GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE
    elif opencode_major >= 2:
        mode = "python_command_bridge"
        reason_code = GATEWAY_PLUGIN_INCOMPATIBLE_V2
    elif opencode_major != 1:
        mode = "python_command_bridge"
        reason_code = GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE
    elif not plugin_ready:
        reason_code = GATEWAY_PLUGIN_NOT_READY
    return {
        "mode": mode,
        "reason_code": reason_code,
        "missing_hook_capabilities": missing,
    }


# Returns loop state filtered for active runtime mode semantics.
def mode_loop_state(
    runtime_mode: str, loop_state: dict[str, Any]
) -> tuple[dict[str, Any] | None, str]:
    source = str(loop_state.get("source") or "") if isinstance(loop_state, dict) else ""
    if runtime_mode == "plugin_gateway" and source == "python-command-bridge":
        return None, BRIDGE_STATE_IGNORED_IN_PLUGIN_MODE
    if loop_state:
        return loop_state, LOOP_STATE_AVAILABLE
    return None, "state_missing"


def plugin_status(
    config: dict[str, Any],
    home: Path,
    *,
    probe_when_disabled: bool = True,
    sample: _DoctorVersion | None = None,
) -> dict[str, Any]:
    """Always verify enabled plugins. Only diagnostics need the CLI major when disabled."""
    pdir = plugin_dir(home)
    gateway_entries = gateway_plugin_entries(config, home)
    enabled = bool(gateway_entries)
    bun_available = bun_runtime_available()
    hooks = hook_diagnostics(pdir)
    opencode_major = None
    if enabled or probe_when_disabled:
        opencode_major = (
            sample.sample_major() if sample is not None else opencode_major_version()
        )
    runtime_mode = gateway_runtime_mode(
        enabled=enabled,
        bun_available=bun_available,
        hooks=hooks,
        opencode_major=opencode_major,
    )
    return {
        "result": "FAIL"
        if runtime_mode["reason_code"]
        in {GATEWAY_PLUGIN_INCOMPATIBLE_V2, GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE}
        else "PASS",
        "enabled": enabled,
        "opencode_cli_major": opencode_major,
        "plugin_spec": gateway_plugin_spec(home),
        "plugin_entry_count": len(gateway_entries),
        "plugin_entries": gateway_entries,
        "plugin_entry_formats": [
            gateway_plugin_entry_format(entry, home) for entry in gateway_entries
        ],
        "plugin_dir": str(pdir),
        "plugin_dir_exists": pdir.exists(),
        "plugin_dist_exists": (pdir / "dist" / "index.js").exists(),
        "bun_available": bun_available,
        "npm_available": shutil.which("npm") is not None,
        "hook_diagnostics": hooks,
        "runtime_mode": runtime_mode["mode"],
        "runtime_reason_code": runtime_mode["reason_code"],
        "missing_hook_capabilities": runtime_mode["missing_hook_capabilities"],
    }


# Computes gateway runtime status payload.
def status_payload(
    config: dict[str, Any],
    home: Path,
    cwd: Path,
    *,
    cleanup_orphans: bool = False,
    orphan_max_age_hours: int = 12,
    sample: _DoctorVersion | None = None,
    pressure: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cleanup: dict[str, Any] | None = None
    state_protocol_errors: list[dict[str, Any]] = []
    if cleanup_orphans:
        try:
            cleanup_path, changed, reason = cleanup_orphan_loop(
                cwd, max_age_hours=orphan_max_age_hours
            )
            cleanup = {
                "attempted": True,
                "changed": changed,
                "reason": reason,
                "state_path": str(cleanup_path) if cleanup_path else None,
            }
        except GatewayStateProtocolError as error:
            state_protocol_errors.append(error.as_dict())
            cleanup = {
                "attempted": True,
                "changed": False,
                "reason": error.reason_code,
                "state_path": None,
                "error": error.as_dict(),
            }
    try:
        loop_state = load_gateway_loop_state(cwd)
    except GatewayStateProtocolError as error:
        state_protocol_errors.append(error.as_dict())
        loop_state = {}
    plugin = plugin_status(config, home, sample=sample)
    try:
        concise_mode = effective_concise_mode(cwd)
    except GatewayStateProtocolError as error:
        state_protocol_errors.append(error.as_dict())
        concise_mode = {
            "effective_mode": "off",
            "effective_source": "state_error",
            "state_path": str(gateway_loop_state_path(cwd)),
            "state_exists": gateway_loop_state_path(cwd).exists(),
            "active_state": None,
            "stored_active_state": None,
            "session_match": False,
            "error": error.as_dict(),
        }
    state_lock = gateway_state_lock_status(cwd)
    filtered_loop_state, loop_state_reason = mode_loop_state(
        plugin["runtime_mode"], loop_state
    )
    latency, counters = gateway_audit_summaries(cwd)
    payload = {
        **plugin,
        "concise_mode": {
            **concise_mode,
            "skill_path": find_skill_path(cwd),
        },
        "loop_state_path": str(gateway_loop_state_path(cwd)),
        "loop_state": filtered_loop_state,
        "loop_state_reason_code": loop_state_reason,
        "gateway_state_lock": state_lock,
        "state_protocol_errors": state_protocol_errors,
        "event_audit_enabled": gateway_event_audit_enabled(),
        "event_audit_path": str(gateway_event_audit_path(cwd)),
        "event_audit_exists": gateway_event_audit_path(cwd).exists(),
        "hook_dispatch_latency": latency,
        "mistake_ledger": gateway_mistake_ledger_summary(cwd),
        "guard_event_counters": counters,
        "runtime_staleness": runtime_staleness(home),
        "process_pressure": process_pressure(config) if pressure is None else pressure,
    }
    if cleanup is not None:
        payload["orphan_cleanup"] = cleanup
    return payload


# Direct built-entrypoint specs do not need the legacy package-directory aliases.
def ensure_file_plugin_compat(home: Path, pdir: Path) -> dict[str, Any]:
    del home, pdir
    return {
        "applied": False,
        "reason": "direct_dist_entry_no_compat_needed",
    }


# Returns hard safety problems that should block non-forced enable.
def enable_safety_problems(status: dict[str, Any]) -> list[str]:
    problems: list[str] = []
    if status.get("runtime_reason_code") == GATEWAY_PLUGIN_INCOMPATIBLE_V2:
        problems.append(
            "gateway V1 plugin is incompatible with OpenCode V2; security hooks are not active"
        )
    if status.get("runtime_reason_code") == GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE:
        problems.append("A compatible OpenCode V1 executable could not be verified; gateway security hooks are not verified")
    if status.get("plugin_dir_exists") is not True:
        problems.append("gateway plugin directory is missing")
    if status.get("plugin_dist_exists") is not True:
        problems.append("gateway plugin dist build is missing")
    hooks_any = status.get("hook_diagnostics")
    hooks = hooks_any if isinstance(hooks_any, dict) else {}
    required_dist_flags = [
        "dist_exposes_tool_execute_before",
        "dist_exposes_command_execute_before",
        "dist_exposes_command_execute_after",
        "dist_exposes_chat_message",
        "dist_exposes_messages_transform",
        "dist_autopilot_handles_slashcommand",
        "dist_continuation_handles_session_idle",
        "dist_safety_handles_session_deleted",
        "dist_safety_handles_session_error",
        "dist_state_protocol_exists",
    ]
    missing = [flag for flag in required_dist_flags if hooks.get(flag) is not True]
    if missing:
        problems.append(
            "gateway-core dist is missing required hook capabilities: "
            + ", ".join(missing)
        )
    return problems


# Enables gateway plugin spec in opencode config.
def command_enable(as_json: bool, *, force: bool = False) -> int:
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    config, cfg_path = load_config()
    original_config = copy.deepcopy(config)
    set_plugin_enabled(config, home, True)
    # A full status (including process pressure) is only emitted for the
    # original or committed config. Always probe that final state afresh.
    staged = plugin_status(config, home)
    problems = enable_safety_problems(staged)
    incompatible = staged.get("runtime_reason_code") in {
        GATEWAY_PLUGIN_INCOMPATIBLE_V2,
        GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE,
    }
    if problems and (not force or incompatible):
        fallback = status_payload(original_config, home, Path.cwd())
        fallback["result"] = "FAIL"
        fallback["reason_code"] = "gateway_enable_blocked_for_safety"
        fallback["problems"] = problems
        fallback["config"] = str(cfg_path)
        fallback["quick_fixes"] = [
            "run npm run build in plugin/gateway-core",
            "run /gateway doctor",
        ]
        if not incompatible:
            fallback["quick_fixes"].append("run /gateway enable --force to bypass safeguard")
        emit(fallback, as_json=as_json)
        return 1

    from config_layering import edit_layered_config

    committed_config: dict[str, Any] = {}

    def mutate(current: dict[str, Any]) -> None:
        nonlocal committed_config
        set_plugin_enabled(current, home, True)
        committed_config = copy.deepcopy(current)

    result = edit_layered_config(mutate)
    cfg_path = result.files[0].path
    payload = status_payload(committed_config, home, Path.cwd())
    payload["config"] = str(cfg_path)
    try:
        payload["compat"] = ensure_file_plugin_compat(home, plugin_dir(home))
    except OSError as cause:
        payload["result"] = "WARN"
        payload["compat"] = {
            "applied": False,
            "reason": "config_committed_compat_failed",
            "error": type(cause).__name__,
        }
    emit(payload, as_json=as_json)
    return 0


# Disables gateway plugin spec in opencode config.
def command_disable(as_json: bool) -> int:
    from config_layering import edit_layered_config

    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    committed_config: dict[str, Any] = {}

    def mutate(current: dict[str, Any]) -> None:
        nonlocal committed_config
        set_plugin_enabled(current, home, False)
        committed_config = copy.deepcopy(current)

    result = edit_layered_config(mutate)
    cfg_path = result.files[0].path
    payload = status_payload(committed_config, home, Path.cwd())
    payload["config"] = str(cfg_path)
    emit(payload, as_json=as_json)
    return 0


# Shows gateway plugin status.
def command_status(as_json: bool) -> int:
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    config, _ = load_config()
    payload = status_payload(config, home, Path.cwd(), cleanup_orphans=True)
    emit(payload, as_json=as_json)
    return 1 if payload.get("result") == "FAIL" else 0


# Runs gateway plugin diagnostics with quick fixes.
def command_doctor(
    as_json: bool, *, fresh: bool = False, deep: bool = False
) -> int:
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    config, _ = load_config()
    if deep:
        from concurrent.futures import ThreadPoolExecutor

        # Sample the host before either CLI starts. The uncached contract
        # uses private homes and needs no version or fingerprint from status.
        pressure = process_pressure(config)
        session_health = runtime_session_health_summary()
        with ThreadPoolExecutor(max_workers=1) as pool:
            contract = pool.submit(
                run_local_plugin_runtime_smoke, cache_policy="none", mode="contract"
            )
            status = status_payload(
                config, home, Path.cwd(), cleanup_orphans=True, pressure=pressure
            )
            local_plugin_runtime_smoke = contract.result()
    else:
        sample = _DoctorVersion()
        status = status_payload(
            config, home, Path.cwd(), cleanup_orphans=True, sample=sample
        )
        session_health = runtime_session_health_summary()
        local_plugin_runtime_smoke = run_local_plugin_runtime_smoke(
            cache_policy="refresh" if fresh else "reuse", sample=sample
        )

    problems: list[str] = []
    warnings: list[str] = []
    if status.get("runtime_reason_code") == GATEWAY_PLUGIN_INCOMPATIBLE_V2:
        problems.append(
            "gateway V1 plugin is incompatible with OpenCode V2; security hooks are not active"
        )
    if status.get("runtime_reason_code") == GATEWAY_PLUGIN_RUNTIME_UNAVAILABLE:
        problems.append("A compatible OpenCode V1 executable could not be verified; gateway security hooks are not verified")
    if not status["plugin_dir_exists"]:
        warnings.append("gateway plugin directory is missing")
    if not status["plugin_dist_exists"]:
        warnings.append("gateway plugin is not built (dist/index.js missing)")
    if status["enabled"] and not status["plugin_dist_exists"]:
        problems.append("gateway plugin enabled without built dist assets")
    if status.get("plugin_dist_exists") is True and status.get("enabled") is not True:
        warnings.append(
            "gateway direct entrypoint is built but disabled; enable for plugin-first mode"
        )
    entry_formats = status.get("plugin_entry_formats")
    if isinstance(entry_formats, list) and "legacy_directory" in entry_formats:
        warnings.append(
            "gateway plugin uses the legacy directory entry; run /gateway enable to migrate to direct dist loading"
        )
    plugin_entry_count = int(status.get("plugin_entry_count") or 0)
    if plugin_entry_count > 1:
        message = "gateway plugin is configured multiple times; keep one canonical file: entry to avoid duplicate hook registration"
        if status.get("enabled") is True:
            problems.append(message)
        else:
            warnings.append(message)

    state_lock_any = status.get("gateway_state_lock")
    state_lock = state_lock_any if isinstance(state_lock_any, dict) else {}
    if state_lock.get("safe") is False:
        problems.append(
            "gateway state lock metadata is unsafe; stop the owner and inspect the lock before manual removal"
        )
    elif state_lock.get("present") is True:
        warnings.append(
            "gateway state lock is present; it may be active. Stop the owner before manually removing the lock directory"
        )
    state_errors_any = status.get("state_protocol_errors")
    state_errors = state_errors_any if isinstance(state_errors_any, list) else []
    for item in state_errors:
        if not isinstance(item, dict):
            continue
        reason_code = str(item.get("reason_code") or "gateway_state_io_failed")
        problems.append(f"gateway state protocol error: {reason_code}")

    runtime_stale_any = status.get("runtime_staleness")
    runtime_stale = runtime_stale_any if isinstance(runtime_stale_any, dict) else {}
    if runtime_stale.get("is_stale_running") is True:
        age_minutes = runtime_stale.get("age_minutes")
        warnings.append(
            f"autopilot runtime appears stale in running state ({age_minutes} minutes since update); consider /autopilot pause then /autopilot status"
        )
    blockers_any = runtime_stale.get("blockers")
    blockers = blockers_any if isinstance(blockers_any, list) else []
    if blockers and runtime_stale.get("status") == "running":
        warnings.append(
            "autopilot runtime is running with blockers present; inspect /autopilot report before continuing"
        )

    process_pressure_any = status.get("process_pressure")
    process_pressure_status = (
        process_pressure_any if isinstance(process_pressure_any, dict) else {}
    )
    continue_count = int(process_pressure_status.get("continue_process_count") or 0)
    opencode_count = int(process_pressure_status.get("opencode_process_count") or 0)
    max_pressure_mb = float(process_pressure_status.get("max_pressure_mb") or 0)
    high_rss_any = process_pressure_status.get("high_rss")
    high_rss = high_rss_any if isinstance(high_rss_any, list) else []
    high_footprint_any = process_pressure_status.get("high_footprint")
    high_footprint = high_footprint_any if isinstance(high_footprint_any, list) else []
    swap_any = process_pressure_status.get("swap")
    swap = swap_any if isinstance(swap_any, dict) else {}
    swap_used_mb = float(swap.get("used_mb") or 0)
    if continue_count >= 3:
        warnings.append(
            f"detected {continue_count} concurrent opencode --continue processes; this can accelerate memory pressure"
        )
        if continue_count >= 5:
            warnings.append(
                "pressure escalation guard may block non-essential reviewer/verifier task escalations until pressure drops"
            )
    if opencode_count >= 8:
        warnings.append(
            f"detected {opencode_count} concurrent opencode-related processes; consider pruning stale sessions"
        )
    if max_pressure_mb >= 1400 or high_rss or high_footprint:
        warnings.append(
            "detected high opencode memory pressure (rss/footprint); capture /gateway status --json baseline and reduce concurrent long-lived sessions"
        )
    if swap_used_mb >= 12_000:
        warnings.append(
            "detected elevated swap usage; memory pressure may persist despite low per-process RSS"
        )
    if max_pressure_mb >= 10240:
        problems.append(
            "detected critical opencode memory pressure (>10GB rss/footprint); current-session continuation should be auto-paused by global process pressure guard"
        )

    counters_any = status.get("guard_event_counters")
    counters = counters_any if isinstance(counters_any, dict) else {}
    if status.get("event_audit_enabled") is not True:
        warnings.append(
            "gateway event audit is disabled; enable MY_OPENCODE_GATEWAY_EVENT_AUDIT=1 for richer delegation and pressure diagnostics"
        )
    hook_latency_any = status.get("hook_dispatch_latency")
    hook_latency = hook_latency_any if isinstance(hook_latency_any, dict) else {}
    if hook_latency.get("measurement_incomplete") is True:
        warnings.append(
            "hook dispatch latency aggregates report dropped series/windows/batches; do not optimize from the incomplete measurement"
        )
    critical_events_recent = int(
        counters.get("recent_global_process_pressure_critical_events") or 0
    )
    if critical_events_recent >= 1:
        warnings.append(
            "recent critical global pressure event(s) detected; prioritize recovery flow before opening new long-running sessions"
        )

    session_health_warnings_any = session_health.get("warnings")
    session_health_warnings = (
        session_health_warnings_any if isinstance(session_health_warnings_any, list) else []
    )
    warnings.extend(
            f"runtime session health scan: {item}"
        for item in session_health_warnings
        if isinstance(item, str) and item.strip()
    )
    session_health_problems_any = session_health.get("problems")
    session_health_problems = (
        session_health_problems_any if isinstance(session_health_problems_any, list) else []
    )
    for item in session_health_problems:
        if not isinstance(item, str) or not item.strip():
            continue
        normalized = item.strip()
        if normalized.startswith("detected ") and "stuck session health finding" in normalized:
            continue
        problems.append(f"runtime session health scan: {normalized}")
    targeted_stuck_count = int(session_health.get("targeted_stuck_count") or 0)
    issue_type_counts_any = session_health.get("issue_type_counts")
    issue_type_counts = issue_type_counts_any if isinstance(issue_type_counts_any, dict) else {}
    if targeted_stuck_count >= 1:
        summary = ", ".join(
            f"{key}={value}" for key, value in issue_type_counts.items() if value
        ) or "unknown"
        problems.append(
            f"runtime session health scan found {targeted_stuck_count} actionable stuck "
            f"runtime finding(s) older than {session_health['stale_seconds']}s ({summary})"
        )
    generic_stale_count = int(session_health.get("generic_stale_count") or 0)
    if generic_stale_count >= 1 and not session_health_problems:
        warnings.append(
            f"runtime session health scan found {generic_stale_count} generic stale "
            f"assistant/runtime session(s) older than {session_health['stale_seconds']}s"
        )

    remediation_commands: list[str] = []
    manual_emergency_steps: list[str] = []
    if max_pressure_mb >= 10240 or critical_events_recent >= 1:
        remediation_commands = [
            "/gateway status --json",
            "/autopilot pause",
            "/gateway tune memory --json",
            "/gateway recover memory",
        ]
        manual_emergency_steps = [
            "use PID-targeted termination from process_pressure.high_footprint or process_pressure.high_rss entries when recovery commands are insufficient",
        ]

    hooks_any = status.get("hook_diagnostics")
    hooks = hooks_any if isinstance(hooks_any, dict) else {}
    if hooks and hooks.get("source_index_exists") is not True:
        warnings.append("gateway-core source index is missing")
    if hooks and hooks.get("source_hooks_exist") is not True:
        warnings.append("gateway-core source hook files are incomplete")
    if status["plugin_dist_exists"] and hooks:
        required_dist_flags = [
            "dist_exposes_tool_execute_before",
            "dist_exposes_command_execute_before",
            "dist_exposes_chat_message",
            "dist_exposes_messages_transform",
            "dist_autopilot_handles_slashcommand",
            "dist_continuation_handles_session_idle",
            "dist_safety_handles_session_deleted",
            "dist_safety_handles_session_error",
            "dist_state_protocol_exists",
        ]
        missing = [flag for flag in required_dist_flags if hooks.get(flag) is not True]
        if missing:
            problems.append(
                "gateway-core dist is missing required hook capabilities: "
                + ", ".join(missing)
            )

    smoke_result = str(local_plugin_runtime_smoke.get("result") or "").upper()
    if smoke_result == "FAIL" or (deep and smoke_result != "PASS"):
        problems.append(
            "local gateway plugin runtime smoke failed; OpenCode could not reliably load the repo-local gateway plugin"
        )
        warnings.append(
            "repo-local patched gateway runtime did not initialize through the supported local plugin shim"
        )

    report = {
        "result": "PASS" if not problems else "FAIL",
        "doctor_mode": "deep" if deep else "fresh" if fresh else "normal",
        "status": status,
        "warnings": warnings,
        "problems": problems,
        "quick_fixes": [
            "/gateway disable",
            "/gateway enable",
            "run npm run build in plugin/gateway-core",
            "dedupe gateway plugin entries to file://{env:HOME}/.config/opencode/my_opencode/plugin/gateway-core/dist/index.js",
            "run /autopilot report to inspect blockers and stale runtime status",
            "stop the gateway state owner, then manually remove .opencode/gateway-core.state.json.lock only when the owner is stopped",
            "run python3 scripts/gateway_local_plugin_runtime_smoke.py --mode direct --output json",
            "run python3 scripts/gateway_local_plugin_runtime_smoke.py --mode contract --output json for uncached direct+tuple loader evidence",
            "run make gateway-execution-status-live-smoke for a no-model server lifecycle check",
        ]
        + [
            item
            for item in (session_health.get("repair_commands") or [])
            if isinstance(item, str) and item.strip()
        ],
        "remediation_commands": remediation_commands,
        "manual_emergency_steps": manual_emergency_steps,
        "runtime_session_health": session_health,
        "local_plugin_runtime_smoke": local_plugin_runtime_smoke,
    }
    if as_json:
        emit(report, as_json=True)
    else:
        print_gateway_doctor_human(report)
    return 0 if not problems else 1


def command_tune_memory(as_json: bool, *, apply: bool = False) -> int:
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    config, config_path = load_config()
    status = status_payload(config, home, Path.cwd(), cleanup_orphans=True)
    counters_any = status.get("guard_event_counters")
    counters = counters_any if isinstance(counters_any, dict) else {}
    process_any = status.get("process_pressure")
    process = process_any if isinstance(process_any, dict) else {}

    warnings_count = int(counters.get("recent_context_warnings") or 0)
    compactions_count = int(counters.get("recent_compactions") or 0)
    global_pressure_count = int(
        counters.get("recent_global_process_pressure_warnings") or 0
    )
    global_pressure_critical_count = int(
        counters.get("recent_global_process_pressure_critical_events") or 0
    )
    continue_count = int(process.get("continue_process_count") or 0)
    max_rss_mb = float(process.get("max_rss_mb") or 0)
    max_pressure_mb = float(process.get("max_pressure_mb") or max_rss_mb)
    swap_any = process.get("swap")
    swap = swap_any if isinstance(swap_any, dict) else {}
    swap_used_mb = float(swap.get("used_mb") or 0)
    opencode_total_pressure_mb = float(
        process.get("opencode_footprint_total_mb")
        or process.get("opencode_rss_total_mb")
        or 0
    )
    audit_enabled = status.get("event_audit_enabled") is True

    current = {
        "contextWindowMonitor": config.get("contextWindowMonitor", {}),
        "preemptiveCompaction": config.get("preemptiveCompaction", {}),
        "globalProcessPressure": config.get("globalProcessPressure", {}),
        "pressureEscalationGuard": config.get("pressureEscalationGuard", {}),
        "memoryRecovery": config.get("memoryRecovery", {}),
    }
    recommended = {
        "contextWindowMonitor": {
            "warningThreshold": 0.72,
            "reminderCooldownToolCalls": 14,
            "minTokenDeltaForReminder": 30000,
            "defaultContextLimitTokens": 128000,
            "guardMarkerMode": "both",
            "guardVerbosity": "normal",
            "maxSessionStateEntries": 512,
        },
        "preemptiveCompaction": {
            "warningThreshold": 0.8,
            "compactionCooldownToolCalls": 12,
            "minTokenDeltaForCompaction": 40000,
            "defaultContextLimitTokens": 128000,
            "guardMarkerMode": "both",
            "guardVerbosity": "normal",
            "maxSessionStateEntries": 512,
        },
        "globalProcessPressure": {
            "enabled": True,
            "checkCooldownToolCalls": 2,
            "reminderCooldownToolCalls": 6,
            "criticalReminderCooldownToolCalls": 10,
            "criticalEscalationWindowToolCalls": 25,
            "criticalPauseAfterEvents": 1,
            "criticalEscalationAfterEvents": 3,
            "warningContinueSessions": 3,
            "warningOpencodeProcesses": 7,
            "warningMaxRssMb": 1400,
            "criticalMaxRssMb": 10240,
            "autoPauseOnCritical": True,
            "notifyOnCritical": True,
            "guardMarkerMode": "both",
            "guardVerbosity": "normal",
            "maxSessionStateEntries": 1024,
        },
        "pressureEscalationGuard": {
            "enabled": True,
            "maxContinueBeforeBlock": 5,
            "blockedSubagentTypes": [
                "reviewer",
                "verifier",
                "explore",
                "librarian",
                "general",
            ],
            "allowPromptPatterns": [
                "blocker",
                "critical",
                "sev0",
                "sev1",
                "check failed",
                "pressure-override",
            ],
        },
        "memoryRecovery": {
            "candidateMinFootprintMb": 6000,
            "candidateMinRssMb": 1400,
            "forceKillMinPressureMb": 10240,
            "aggregateEnabled": True,
            "aggregateMaxPressureMb": 40960,
            "aggregateCandidateMinFootprintMb": 5000,
            "aggregateCandidateMinRssMb": 1800,
            "aggregateRequireSwapUsedMb": 12000,
            "aggregateRequireContinueSessions": 4,
            "aggregateBatchSize": 1,
            "emergencySwapEnabled": True,
            "emergencySwapUsedMb": 28000,
            "emergencyCandidateMinFootprintMb": 4500,
            "emergencyBatchSize": 1,
            "compactWaitSeconds": 10,
            "compactPollSeconds": 0.5,
            "autoContinuePromptOnResume": True,
            "notificationsEnabled": True,
            "notifyBeforeRecovery": True,
            "notifyAfterRecovery": True,
            "criticalPressureMb": 10240,
            "criticalSwapUsedMb": 12000,
        },
    }
    rationale: list[str] = [
        "keep guard markers trigger-only to avoid steady-state noise",
        "use dual marker mode for Nerd Font + plain fallback readability",
        "cap per-session state maps to limit long-runtime memory growth",
    ]
    if not audit_enabled:
        rationale.append(
            "event audit is disabled; recent trigger counters may be incomplete"
        )
    if warnings_count >= 5:
        rationale.append(
            "high warning frequency in recent window; increase reminder cooldown or token delta"
        )
    if compactions_count >= 3:
        rationale.append(
            "frequent compactions in recent window; increase compaction cooldown and minimum token delta"
        )
    if global_pressure_count >= 3:
        rationale.append(
            "global process pressure repeatedly hit recent thresholds; many concurrent sessions are saturating memory"
        )
    if global_pressure_critical_count >= 1:
        rationale.append(
            "critical global process pressure observed (>10GB RSS); continuation auto-pause should activate for the triggering current session"
        )
    if continue_count >= 3:
        rationale.append(
            "multiple concurrent --continue sessions detected; prune stale sessions to reduce pressure"
        )
    if max_pressure_mb >= 10240:
        rationale.append(
            "max opencode pressure is above 10GB now; expect immediate critical guard behavior and session-level continuation pause"
        )
    if swap_used_mb >= 12_000:
        rationale.append(
            "swap usage is elevated; process RSS can look low while memory pressure remains critical"
        )
    if opencode_total_pressure_mb >= 40_960 and continue_count >= 6:
        rationale.append(
            "aggregate opencode pressure is high despite no single process crossing critical threshold; aggregate recovery candidates should be considered"
        )
    if swap_used_mb >= 28_000:
        rationale.append(
            "emergency swap guard should select top footprint candidates even when normal per-process thresholds are not crossed"
        )
    if (
        float((current.get("memoryRecovery") or {}).get("candidateMinFootprintMb") or 0)
        < 6000
    ):
        rationale.append(
            "candidateMinFootprintMb below 6000 may cause frequent auto-restarts in high-session environments"
        )

    payload = {
        "result": "PASS",
        "profile": "memory-balanced",
        "mode": "apply" if apply else "report",
        "status_snapshot": {
            "runtime_mode": status.get("runtime_mode"),
            "process_pressure": process,
            "guard_event_counters": counters,
        },
        "current": current,
        "recommended": recommended,
        "rationale": rationale,
        "next_steps": [
            "apply recommended values under contextWindowMonitor and preemptiveCompaction",
            "run /gateway status --json and /gateway doctor --json",
            "collect 20-30 minute baseline with MY_OPENCODE_GATEWAY_EVENT_AUDIT=1",
            "optionally set MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BYTES and MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BACKUPS for rotated audit retention",
        ],
    }
    if apply:
        from config_layering import edit_layered_config

        applied_sections: list[str] = []

        def mutate(current_config: dict[str, Any]) -> None:
            for section, values in recommended.items():
                current_section = current_config.get(section)
                merged = (
                    dict(current_section) if isinstance(current_section, dict) else {}
                )
                merged.update(values)
                current_config[section] = merged
                applied_sections.append(section)

        result = edit_layered_config(mutate)
        config_path = result.files[0].path
        payload["applied"] = {
            "config_path": str(config_path),
            "sections": applied_sections,
        }
    emit(payload, as_json=as_json)
    return 0


def command_recover_memory(
    as_json: bool,
    *,
    apply: bool = False,
    resume: bool = False,
    compress: bool = False,
    continue_prompt: bool = False,
    force_kill: bool = False,
) -> int:
    # PID selection is not bound to a stable process identity or service role.
    if apply:
        return reject_unverified_recovery(as_json, "recover_memory_apply")

    def normalize_tty(value: str) -> str:
        text = str(value or "").strip()
        if text.startswith("/dev/"):
            return text.replace("/dev/", "", 1)
        return text

    def pid_ttys(pids: list[int]) -> dict[int, str]:
        if not pids:
            return {}
        try:
            proc = subprocess.run(
                ["ps", "-o", "pid=,tty=", "-p", ",".join(str(pid) for pid in pids)],
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
        except Exception:
            return {}
        if proc.returncode != 0:
            return {}
        mapping: dict[int, str] = {}
        for raw in proc.stdout.splitlines():
            parts = raw.strip().split(maxsplit=1)
            if len(parts) != 2:
                continue
            try:
                pid = int(parts[0])
            except ValueError:
                continue
            mapping[pid] = normalize_tty(parts[1])
        return mapping

    def tmux_panes_by_tty() -> dict[str, dict[str, Any]]:
        try:
            proc = subprocess.run(
                [
                    "tmux",
                    "list-panes",
                    "-a",
                    "-F",
                    "#{session_name}\t#{window_index}\t#{pane_index}\t#{pane_id}\t#{pane_tty}\t#{pane_dead}\t#{pane_current_command}\t#{pane_title}",
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
        except Exception:
            return {}
        if proc.returncode != 0:
            return {}
        mapping: dict[str, dict[str, Any]] = {}
        for raw in proc.stdout.splitlines():
            cols = raw.split("\t")
            if len(cols) < 8:
                continue
            tty = normalize_tty(cols[4])
            if not tty:
                continue
            mapping[tty] = {
                "session_name": cols[0],
                "window_index": cols[1],
                "pane_index": cols[2],
                "pane_id": cols[3],
                "pane_tty": cols[4],
                "pane_dead": cols[5],
                "pane_current_command": cols[6],
                "pane_title": cols[7],
            }
        return mapping

    def pane_is_safe(pane: dict[str, Any]) -> bool:
        dead = str(pane.get("pane_dead") or "").strip()
        command = str(pane.get("pane_current_command") or "").strip().lower()
        safe_commands = {"bash", "zsh", "sh", "fish", "login", "tmux"}
        return dead == "0" and command in safe_commands

    def send_to_pane(pane_id: str, text: str) -> bool:
        try:
            proc = subprocess.run(
                ["tmux", "send-keys", "-t", pane_id, text, "C-m"],
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def notify_user(title: str, message: str, subtitle: str = "") -> bool:
        if sys.platform != "darwin":
            return False
        safe_title = title.replace('"', "'")
        safe_message = message.replace('"', "'")
        safe_subtitle = subtitle.replace('"', "'")
        script = f'display notification "{safe_message}" with title "{safe_title}"' + (
            f' subtitle "{safe_subtitle}"' if safe_subtitle else ""
        )
        try:
            proc = subprocess.run(
                ["osascript", "-e", script],
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def send_ctrl_c(pane_id: str) -> bool:
        try:
            proc = subprocess.run(
                ["tmux", "send-keys", "-t", pane_id, "C-c"],
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
            return proc.returncode == 0
        except Exception:
            return False

    def pane_current_command(pane_id: str) -> str:
        try:
            proc = subprocess.run(
                [
                    "tmux",
                    "display-message",
                    "-p",
                    "-t",
                    pane_id,
                    "#{pane_current_command}",
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=4,
            )
        except Exception:
            return ""
        if proc.returncode != 0:
            return ""
        return proc.stdout.strip().lower()

    def pid_process_context(pids: list[int]) -> dict[int, dict[str, str]]:
        if not pids:
            return {}
        try:
            proc = subprocess.run(
                [
                    "ps",
                    "eww",
                    "-o",
                    "pid=,command=",
                    "-p",
                    ",".join(str(pid) for pid in pids),
                ],
                capture_output=True,
                text=True,
                check=False,
                timeout=6,
            )
        except Exception:
            return {}
        if proc.returncode != 0:
            return {}
        output: dict[int, dict[str, str]] = {}
        for raw in proc.stdout.splitlines():
            line = raw.strip()
            if not line:
                continue
            parts = line.split(maxsplit=1)
            if len(parts) != 2:
                continue
            try:
                pid = int(parts[0])
            except ValueError:
                continue
            record: dict[str, str] = {}
            for key in ("PWD", "TMUX_PANE"):
                match = re.search(rf"\b{key}=([^\s]+)", parts[1])
                if match:
                    record[key.lower()] = match.group(1)
            output[pid] = record
        return output

    session_cache: dict[str, str] = {}

    def extract_session_id(text: str) -> str:
        match = re.search(r"\b(ses_[A-Za-z0-9]+)\b", str(text or ""))
        return match.group(1) if match else ""

    pane_session_cache_path = (
        Path(os.environ.get("HOME") or str(Path.home())).expanduser()
        / ".config"
        / "opencode"
        / "my_opencode"
        / "runtime"
        / "gateway-pane-session-cache.json"
    )

    def load_pane_session_cache() -> dict[str, str]:
        if not pane_session_cache_path.exists():
            return {}
        try:
            payload = json.loads(pane_session_cache_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        rows_any = payload.get("panes")
        rows = rows_any if isinstance(rows_any, dict) else {}
        out: dict[str, str] = {}
        for pane_key, session_value in rows.items():
            pane_text = str(pane_key or "").strip()
            session_text = str(session_value or "").strip()
            if pane_text and session_text.startswith("ses_"):
                out[pane_text] = session_text
        return out

    def save_pane_session_cache(cache: dict[str, str]) -> None:
        pane_session_cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(UTC).isoformat(),
            "panes": cache,
        }
        pane_session_cache_path.write_text(
            json.dumps(payload, indent=2) + "\n", encoding="utf-8"
        )

    pane_session_cache = load_pane_session_cache()

    def latest_session_for_cwd(cwd: str) -> str:
        value = str(cwd or "").strip()
        if not value:
            return ""
        if value in session_cache:
            return session_cache[value]
        try:
            proc = subprocess.run(
                ["opencode", "session", "list", "--format", "json", "-n", "1"],
                capture_output=True,
                text=True,
                check=False,
                timeout=8,
                cwd=value,
            )
        except Exception:
            session_cache[value] = ""
            return ""
        if proc.returncode != 0:
            session_cache[value] = ""
            return ""
        try:
            payload = json.loads(proc.stdout)
        except Exception:
            session_cache[value] = ""
            return ""
        entries = payload if isinstance(payload, list) else []
        if not entries or not isinstance(entries[0], dict):
            session_cache[value] = ""
            return ""
        session_id = str(entries[0].get("id") or "")
        session_cache[value] = session_id
        return session_id

    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    config, _ = load_config()
    recovery_any = config.get("memoryRecovery") if isinstance(config, dict) else {}
    recovery = recovery_any if isinstance(recovery_any, dict) else {}

    def parse_float(raw: Any, default: float) -> float:
        try:
            value = float(raw)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
        return default

    def parse_int(raw: Any, default: int) -> int:
        try:
            value = int(raw)
            if value >= 0:
                return value
        except (TypeError, ValueError):
            pass
        return default

    candidate_min_footprint_mb = parse_float(
        recovery.get("candidateMinFootprintMb"), 6000.0
    )
    candidate_min_rss_mb = parse_float(recovery.get("candidateMinRssMb"), 1400.0)
    force_kill_min_pressure_mb = parse_float(
        recovery.get("forceKillMinPressureMb"), 10240.0
    )
    auto_continue_prompt = recovery.get("autoContinuePromptOnResume") is True
    continue_prompt_enabled = continue_prompt or auto_continue_prompt
    notifications_enabled = recovery.get("notificationsEnabled") is not False
    notify_before_recovery = recovery.get("notifyBeforeRecovery") is not False
    notify_after_recovery = recovery.get("notifyAfterRecovery") is not False
    aggregate_enabled = recovery.get("aggregateEnabled") is not False
    aggregate_max_pressure_mb = parse_float(
        recovery.get("aggregateMaxPressureMb"), 40_960.0
    )
    aggregate_candidate_min_footprint_mb = parse_float(
        recovery.get("aggregateCandidateMinFootprintMb"), 5_000.0
    )
    aggregate_candidate_min_rss_mb = parse_float(
        recovery.get("aggregateCandidateMinRssMb"), 1_800.0
    )
    aggregate_require_swap_used_mb = parse_float(
        recovery.get("aggregateRequireSwapUsedMb"), 12_000.0
    )
    aggregate_require_continue_sessions = parse_int(
        recovery.get("aggregateRequireContinueSessions"), 4
    )
    aggregate_batch_size = max(1, parse_int(recovery.get("aggregateBatchSize"), 1))
    emergency_swap_enabled = recovery.get("emergencySwapEnabled") is not False
    emergency_swap_used_mb = parse_float(recovery.get("emergencySwapUsedMb"), 28_000.0)
    emergency_candidate_min_footprint_mb = parse_float(
        recovery.get("emergencyCandidateMinFootprintMb"), 4_500.0
    )
    emergency_batch_size = max(1, parse_int(recovery.get("emergencyBatchSize"), 1))
    compact_wait_seconds = parse_float(recovery.get("compactWaitSeconds"), 10.0)
    compact_poll_seconds = max(
        0.2, parse_float(recovery.get("compactPollSeconds"), 0.5)
    )

    status = status_payload(config, home, Path.cwd(), cleanup_orphans=False)
    process_any = status.get("process_pressure")
    process = process_any if isinstance(process_any, dict) else {}
    max_pressure_now_mb = float(
        process.get("max_pressure_mb") or process.get("max_rss_mb") or 0
    )
    swap_any = process.get("swap") if isinstance(process, dict) else {}
    swap = swap_any if isinstance(swap_any, dict) else {}
    swap_used_mb = float(swap.get("used_mb") or 0)
    continue_count = int(process.get("continue_process_count") or 0)
    opencode_total_pressure_mb = float(
        process.get("opencode_footprint_total_mb")
        or process.get("opencode_rss_total_mb")
        or 0
    )

    candidates: list[dict[str, Any]] = []
    candidate_mode = "primary"
    aggregate_trigger = False
    aggregate_reason = ""
    emergency_trigger = False
    emergency_reason = ""
    high_footprint_any = process.get("high_footprint")
    high_footprint = high_footprint_any if isinstance(high_footprint_any, list) else []
    for entry in high_footprint:
        if not isinstance(entry, dict):
            continue
        try:
            pid = int(entry.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        if pid <= 1:
            continue
        footprint_mb = float(entry.get("footprint_mb") or 0)
        if footprint_mb < candidate_min_footprint_mb:
            continue
        candidates.append(
            {
                "pid": pid,
                "footprint_mb": footprint_mb,
                "rss_mb": float(entry.get("rss_mb") or 0),
                "elapsed": str(entry.get("elapsed") or ""),
                "command": str(entry.get("command") or ""),
            }
        )

    if not candidates:
        high_rss_any = process.get("high_rss")
        high_rss = high_rss_any if isinstance(high_rss_any, list) else []
        for entry in high_rss:
            if not isinstance(entry, dict):
                continue
            try:
                pid = int(entry.get("pid") or 0)
            except (TypeError, ValueError):
                pid = 0
            if pid <= 1:
                continue
            rss_mb = float(entry.get("rss_mb") or 0)
            if rss_mb < candidate_min_rss_mb:
                continue
            candidates.append(
                {
                    "pid": pid,
                    "footprint_mb": 0.0,
                    "rss_mb": rss_mb,
                    "elapsed": str(entry.get("elapsed") or ""),
                    "command": str(entry.get("command") or ""),
                }
            )

    if not candidates and aggregate_enabled:
        aggregate_trigger = (
            opencode_total_pressure_mb >= aggregate_max_pressure_mb
            and swap_used_mb >= aggregate_require_swap_used_mb
            and continue_count >= aggregate_require_continue_sessions
        )
        if aggregate_trigger:
            candidate_mode = "aggregate"
            aggregate_reason = (
                f"opencode_total_pressure_mb={opencode_total_pressure_mb:.1f} "
                f"swap_used_mb={swap_used_mb:.1f} continue_count={continue_count}"
            )
            for entry in high_footprint:
                if not isinstance(entry, dict):
                    continue
                try:
                    pid = int(entry.get("pid") or 0)
                except (TypeError, ValueError):
                    pid = 0
                if pid <= 1:
                    continue
                footprint_mb = float(entry.get("footprint_mb") or 0)
                if footprint_mb < aggregate_candidate_min_footprint_mb:
                    continue
                candidates.append(
                    {
                        "pid": pid,
                        "footprint_mb": footprint_mb,
                        "rss_mb": float(entry.get("rss_mb") or 0),
                        "elapsed": str(entry.get("elapsed") or ""),
                        "command": str(entry.get("command") or ""),
                    }
                )
            if not candidates:
                high_rss_any = process.get("high_rss")
                high_rss = high_rss_any if isinstance(high_rss_any, list) else []
                for entry in high_rss:
                    if not isinstance(entry, dict):
                        continue
                    try:
                        pid = int(entry.get("pid") or 0)
                    except (TypeError, ValueError):
                        pid = 0
                    if pid <= 1:
                        continue
                    rss_mb = float(entry.get("rss_mb") or 0)
                    if rss_mb < aggregate_candidate_min_rss_mb:
                        continue
                    candidates.append(
                        {
                            "pid": pid,
                            "footprint_mb": 0.0,
                            "rss_mb": rss_mb,
                            "elapsed": str(entry.get("elapsed") or ""),
                            "command": str(entry.get("command") or ""),
                        }
                    )

    candidates = sorted(
        candidates,
        key=lambda item: max(
            float(item.get("footprint_mb") or 0), float(item.get("rss_mb") or 0)
        ),
        reverse=True,
    )
    if candidate_mode == "aggregate":
        candidates = candidates[:aggregate_batch_size]

    if not candidates and emergency_swap_enabled:
        emergency_trigger = swap_used_mb >= emergency_swap_used_mb
        if emergency_trigger:
            candidate_mode = "emergency_swap"
            emergency_reason = f"swap_used_mb={swap_used_mb:.1f} >= emergencySwapUsedMb={emergency_swap_used_mb:.1f}"
            for entry in high_footprint:
                if not isinstance(entry, dict):
                    continue
                try:
                    pid = int(entry.get("pid") or 0)
                except (TypeError, ValueError):
                    pid = 0
                if pid <= 1:
                    continue
                footprint_mb = float(entry.get("footprint_mb") or 0)
                if footprint_mb < emergency_candidate_min_footprint_mb:
                    continue
                candidates.append(
                    {
                        "pid": pid,
                        "footprint_mb": footprint_mb,
                        "rss_mb": float(entry.get("rss_mb") or 0),
                        "elapsed": str(entry.get("elapsed") or ""),
                        "command": str(entry.get("command") or ""),
                    }
                )
            candidates = sorted(
                candidates,
                key=lambda item: max(
                    float(item.get("footprint_mb") or 0),
                    float(item.get("rss_mb") or 0),
                ),
                reverse=True,
            )[:emergency_batch_size]

    actions: list[dict[str, Any]] = []
    pids = [int(item.get("pid") or 0) for item in candidates]
    ttys = pid_ttys(pids)
    process_ctx = pid_process_context(pids)
    panes = tmux_panes_by_tty() if resume else {}
    autopilot_pause_attempted = False
    autopilot_pause_ok = False
    if apply:
        autopilot_pause_attempted = True
        pause_script = Path(__file__).resolve().parent / "autopilot_command.py"
        try:
            pause = subprocess.run(
                [sys.executable, str(pause_script), "pause", "--json"],
                capture_output=True,
                text=True,
                check=False,
                timeout=8,
            )
            autopilot_pause_ok = pause.returncode == 0
        except Exception:
            autopilot_pause_ok = False

    for entry in candidates:
        pid = int(entry.get("pid") or 0)
        if pid <= 1:
            continue
        tty = normalize_tty(ttys.get(pid, ""))
        pane = panes.get(tty, {}) if tty else {}
        ctx = process_ctx.get(pid, {})
        cwd = str(ctx.get("pwd") or "")
        tmux_pane_env = str(ctx.get("tmux_pane") or "")
        if resume and not pane and tmux_pane_env:
            pane = {
                "pane_id": tmux_pane_env,
                "pane_dead": "0",
                "pane_current_command": pane_current_command(tmux_pane_env),
            }
        pane_id = str(pane.get("pane_id") or "")
        pane_title = str(pane.get("pane_title") or "")
        session_id = extract_session_id(pane_title)
        session_id_source = "pane_title" if session_id else ""
        if not session_id and pane_id:
            cached_session = str(pane_session_cache.get(pane_id) or "")
            if cached_session:
                session_id = cached_session
                session_id_source = "pane_cache"
        if not session_id and apply:
            session_id = latest_session_for_cwd(cwd)
            session_id_source = "cwd_latest" if session_id else ""
        if apply and pane_id and session_id and session_id_source == "pane_title":
            pane_session_cache[pane_id] = session_id
            save_pane_session_cache(pane_session_cache)
        if not apply:
            actions.append(
                {
                    "pid": pid,
                    "action": "candidate",
                    "result": "unqualified",
                    "process_identity_verified": False,
                    "tty": tty or None,
                    "cwd": cwd or None,
                    "session_id": session_id or None,
                    "session_id_source": session_id_source or None,
                    "pane": pane or None,
                    "resume_planned": False,
                    "compress_planned": False,
                }
            )
            continue

        pane_ref = ""
        if pane:
            pane_ref = (
                f"{pane.get('session_name') or '?'}:"
                f"{pane.get('window_index') or '?'}"
                f".{pane.get('pane_index') or '?'}"
            )
        reason_bits = [
            f"pid={pid}",
            f"rss={float(entry.get('rss_mb') or 0):.1f}MB",
            f"footprint={float(entry.get('footprint_mb') or 0):.1f}MB",
            f"pressure={max_pressure_now_mb:.1f}MB",
        ]
        if notifications_enabled and notify_before_recovery:
            before_sent = notify_user(
                "OpenCode Recovery",
                "Graceful recovery starting",
                f"{pane_ref or tty or 'no-pane'} | {' '.join(reason_bits)}",
            )
            actions.append(
                {
                    "pid": pid,
                    "action": "notify_before",
                    "result": "sent" if before_sent else "failed",
                    "pane": pane or None,
                    "tty": tty or None,
                    "session_id": session_id or None,
                    "session_id_source": session_id_source or None,
                }
            )

        interrupted = False
        if pane_id:
            interrupt_action = {
                "pid": pid,
                "action": "interrupt",
                "signal": "CTRL_C",
                "tty": tty or None,
                "cwd": cwd or None,
                "session_id": session_id or None,
                "session_id_source": session_id_source or None,
                "pane": pane or None,
            }
            sent_interrupt = send_ctrl_c(pane_id)
            interrupt_action["sent"] = sent_interrupt
            if sent_interrupt:
                interrupt_deadline = time.time() + 4
                while time.time() < interrupt_deadline:
                    try:
                        os.kill(pid, 0)
                    except ProcessLookupError:
                        interrupted = True
                        break
                    except PermissionError:
                        break
                    time.sleep(0.2)
            interrupt_action["result"] = "interrupted" if interrupted else "still_alive"
            actions.append(interrupt_action)

        if interrupted:
            action = {
                "pid": pid,
                "action": "terminate",
                "signal": "CTRL_C",
                "result": "interrupted",
                "tty": tty or None,
                "cwd": cwd or None,
                "session_id": session_id or None,
                "session_id_source": session_id_source or None,
                "pane": pane or None,
            }
        else:
            try:
                os.kill(pid, signal.SIGTERM)
                action: dict[str, Any] = {
                    "pid": pid,
                    "action": "terminate",
                    "signal": "SIGTERM",
                    "result": "sent",
                    "tty": tty or None,
                    "cwd": cwd or None,
                    "session_id": session_id or None,
                    "session_id_source": session_id_source or None,
                    "pane": pane or None,
                }
            except ProcessLookupError:
                actions.append(
                    {
                        "pid": pid,
                        "action": "terminate",
                        "signal": "SIGTERM",
                        "result": "not_found",
                    }
                )
                continue
            except PermissionError:
                actions.append(
                    {
                        "pid": pid,
                        "action": "terminate",
                        "signal": "SIGTERM",
                        "result": "permission_denied",
                    }
                )
                continue

        terminated = False
        deadline = time.time() + 6
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                terminated = True
                break
            except PermissionError:
                break
            time.sleep(0.2)
        if terminated:
            action["result"] = "terminated"
        else:
            allow_force_kill = (
                force_kill and max_pressure_now_mb >= force_kill_min_pressure_mb
            )
            if allow_force_kill:
                try:
                    os.kill(pid, signal.SIGKILL)
                    action["result"] = "killed"
                    action["signal_escalated"] = "SIGKILL"
                except ProcessLookupError:
                    action["result"] = "terminated"
                except PermissionError:
                    action["result"] = "alive_after_timeout"
                    action["next_step"] = "automatic process signaling is disabled"
            else:
                action["result"] = "alive_after_timeout"
                action["next_step"] = "automatic process signaling is disabled"
                if force_kill and not allow_force_kill:
                    action["force_kill_skipped_reason"] = (
                        f"max_pressure_mb={max_pressure_now_mb:.1f} below forceKillMinPressureMb={force_kill_min_pressure_mb:.1f}"
                    )

        if resume:
            action["resume_attempted"] = False
            action["compress_attempted"] = False
            if pane_id and action["result"] in {"terminated", "killed", "not_found"}:
                safe_ready = False
                last_cmd = str(pane.get("pane_current_command") or "").strip().lower()
                wait_deadline = time.time() + 8
                while time.time() < wait_deadline:
                    last_cmd = pane_current_command(pane_id)
                    probe = {"pane_dead": "0", "pane_current_command": last_cmd}
                    if pane_is_safe(probe):
                        safe_ready = True
                        break
                    time.sleep(0.4)

                if safe_ready:
                    resume_cmd = (
                        f"opencode --session {session_id}"
                        if session_id
                        else "opencode --continue"
                    )
                    resumed = send_to_pane(pane_id, resume_cmd)
                    action["resume_attempted"] = True
                    action["resume_ok"] = resumed
                    action["resume_command"] = resume_cmd
                    if resumed and pane_id and session_id:
                        pane_session_cache[pane_id] = session_id
                        save_pane_session_cache(pane_session_cache)
                    if resumed and compress:
                        last_compact_cmd = ""
                        compact_deadline = time.time() + compact_wait_seconds
                        while time.time() < compact_deadline:
                            last_compact_cmd = pane_current_command(pane_id)
                            if last_compact_cmd == "opencode":
                                compressed = send_to_pane(pane_id, "/compact")
                                action["compress_attempted"] = True
                                action["compress_ok"] = compressed
                                break
                            time.sleep(compact_poll_seconds)
                        if not action.get("compress_attempted"):
                            action["compress_attempted"] = False
                            action["compress_skipped_reason"] = (
                                f"pane command is '{last_compact_cmd or 'unknown'}' after {compact_wait_seconds:.1f}s wait"
                            )
                    if resumed and continue_prompt_enabled:
                        time.sleep(1)
                        cmd_name = pane_current_command(pane_id)
                        if cmd_name == "opencode":
                            continued = send_to_pane(pane_id, "continue")
                            action["continue_prompt_attempted"] = True
                            action["continue_prompt_ok"] = continued
                        else:
                            action["continue_prompt_attempted"] = False
                            action["continue_prompt_skipped_reason"] = (
                                f"pane command is '{cmd_name or 'unknown'}'"
                            )
                else:
                    action["resume_skipped_reason"] = (
                        f"pane_not_ready_for_resume(last_command='{last_cmd or 'unknown'}')"
                    )
            elif not pane_id:
                action["resume_skipped_reason"] = "no_tmux_pane_mapping"
            elif action["result"] not in {"terminated", "killed", "not_found"}:
                action["resume_skipped_reason"] = "target_process_still_alive"

        actions.append(action)

        if notifications_enabled and notify_after_recovery:
            after_summary = (
                f"result={action.get('result')} "
                f"resume={'ok' if action.get('resume_ok') else 'no'} "
                f"session={session_id or '-'}"
            )
            after_sent = notify_user(
                "OpenCode Recovery",
                "Recovery step finished",
                f"{pane_ref or tty or 'no-pane'} | {after_summary}",
            )
            actions.append(
                {
                    "pid": pid,
                    "action": "notify_after",
                    "result": "sent" if after_sent else "failed",
                    "pane": pane or None,
                    "tty": tty or None,
                    "session_id": session_id or None,
                    "session_id_source": session_id_source or None,
                }
            )

    after_status = (
        status_payload(config, home, Path.cwd(), cleanup_orphans=False)
        if apply
        else None
    )

    payload = {
        "result": "PASS",
        "mode": "apply" if apply else "dry_run",
        "automatic_recovery_available": False,
        "automatic_recovery_reason": RECOVERY_IDENTITY_UNVERIFIED,
        "options": {
            "resume": resume,
            "compress": compress,
            "continue_prompt": continue_prompt_enabled,
            "force_kill": force_kill,
        },
        "policy": {
            "candidate_min_footprint_mb": candidate_min_footprint_mb,
            "candidate_min_rss_mb": candidate_min_rss_mb,
            "force_kill_min_pressure_mb": force_kill_min_pressure_mb,
            "aggregate_enabled": aggregate_enabled,
            "aggregate_max_pressure_mb": aggregate_max_pressure_mb,
            "aggregate_candidate_min_footprint_mb": aggregate_candidate_min_footprint_mb,
            "aggregate_candidate_min_rss_mb": aggregate_candidate_min_rss_mb,
            "aggregate_require_swap_used_mb": aggregate_require_swap_used_mb,
            "aggregate_require_continue_sessions": aggregate_require_continue_sessions,
            "aggregate_batch_size": aggregate_batch_size,
            "emergency_swap_enabled": emergency_swap_enabled,
            "emergency_swap_used_mb": emergency_swap_used_mb,
            "emergency_candidate_min_footprint_mb": emergency_candidate_min_footprint_mb,
            "emergency_batch_size": emergency_batch_size,
            "compact_wait_seconds": compact_wait_seconds,
            "compact_poll_seconds": compact_poll_seconds,
            "auto_continue_prompt_on_resume": auto_continue_prompt,
            "notifications_enabled": notifications_enabled,
            "notify_before_recovery": notify_before_recovery,
            "notify_after_recovery": notify_after_recovery,
        },
        "status_snapshot": {
            "runtime_mode": status.get("runtime_mode"),
            "process_pressure": process,
            "guard_event_counters": status.get("guard_event_counters"),
        },
        "autopilot_pause": {
            "attempted": autopilot_pause_attempted,
            "ok": autopilot_pause_ok,
        },
        "candidate_mode": candidate_mode,
        "aggregate_trigger": aggregate_trigger,
        "aggregate_reason": aggregate_reason,
        "emergency_trigger": emergency_trigger,
        "emergency_reason": emergency_reason,
        "candidate_count": len(candidates),
        "candidates": candidates[:8],
        "actions": actions,
        "recommended_commands": [
            "/gateway status --json",
            "/gateway doctor --json",
        ],
        "next_steps": [
            "automatic process recovery is disabled until process roles and identities can be verified",
            "inspect the relevant service and sessions before taking any manual action",
        ],
    }
    if after_status is not None:
        payload["post_recovery_snapshot"] = {
            "runtime_mode": after_status.get("runtime_mode"),
            "process_pressure": after_status.get("process_pressure"),
            "guard_event_counters": after_status.get("guard_event_counters"),
        }
    if as_json:
        emit(payload, as_json=True)
    else:
        print_gateway_recover_human(payload)
    return 0


def command_recover_memory_watch(
    as_json: bool,
    *,
    apply: bool,
    resume: bool,
    compress: bool,
    continue_prompt: bool,
    force_kill: bool,
    interval_seconds: int,
    max_cycles: int,
) -> int:
    requested_apply = apply
    if requested_apply:
        # Preserve the configured watch cadence for existing KeepAlive agents,
        # but never forward mutation or pane-control flags to the diagnostic child.
        print(
            f"warning: {RECOVERY_DISABLED_MESSAGE} Watch continues in diagnostic-only mode.",
            file=sys.stderr,
            flush=True,
        )
        apply = resume = compress = continue_prompt = force_kill = False
    config, _ = load_config()
    recovery_any = config.get("memoryRecovery") if isinstance(config, dict) else {}
    recovery = recovery_any if isinstance(recovery_any, dict) else {}

    def parse_float(raw: Any, default: float) -> float:
        try:
            value = float(raw)
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
        return default

    critical_threshold = parse_float(recovery.get("criticalPressureMb"), 10_240.0)
    critical_swap_mb = parse_float(recovery.get("criticalSwapUsedMb"), 12_000.0)
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    runtime_dir = home / ".config" / "opencode" / "my_opencode" / "runtime"
    state_path = runtime_dir / "gateway-protection-state.json"

    def load_state() -> dict[str, Any]:
        if not state_path.exists():
            return {"version": 1, "updated_at": "", "runs": []}
        try:
            payload = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                return payload
        except Exception:
            pass
        return {"version": 1, "updated_at": "", "runs": []}

    def save_state(run_row: dict[str, Any]) -> None:
        runtime_dir.mkdir(parents=True, exist_ok=True)
        state = load_state()
        runs_any = state.get("runs")
        runs = runs_any if isinstance(runs_any, list) else []
        runs.append(run_row)
        state["version"] = 1
        state["updated_at"] = datetime.now(UTC).isoformat()
        state["runs"] = runs[-500:]
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    cycles: list[dict[str, Any]] = []
    cycle_index = 0
    script_path = Path(__file__).resolve()

    while True:
        if max_cycles > 0 and cycle_index >= max_cycles:
            break
        cycle_index += 1
        started_at = datetime.now(UTC).isoformat()
        command = [
            sys.executable,
            str(script_path),
            "recover",
            "memory",
            "--json",
        ]
        if apply:
            command.append("--apply")
        if resume:
            command.append("--resume")
        if compress:
            command.append("--compress")
        if continue_prompt:
            command.append("--continue-prompt")
        if force_kill:
            command.append("--force-kill")
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                check=False,
                timeout=120,
            )
        except Exception as exc:
            row = {
                "cycle": cycle_index,
                "started_at": started_at,
                "result": "error",
                "error": str(exc),
            }
            cycles.append(row)
            if not as_json:
                print(
                    f"watch cycle={cycle_index} result=error error={str(exc)[:120]}",
                    flush=True,
                )
            break

        payload: dict[str, Any] | None = None
        stdout = proc.stdout.strip()
        if stdout:
            try:
                parsed = json.loads(stdout)
                if isinstance(parsed, dict):
                    payload = parsed
            except json.JSONDecodeError:
                payload = None

        snapshot_any = (
            payload.get("status_snapshot") if isinstance(payload, dict) else {}
        )
        snapshot = snapshot_any if isinstance(snapshot_any, dict) else {}
        process_any = (
            snapshot.get("process_pressure") if isinstance(snapshot, dict) else {}
        )
        process = process_any if isinstance(process_any, dict) else {}
        max_pressure_mb = float(process.get("max_pressure_mb") or 0)
        opencode_total_pressure_mb = float(
            process.get("opencode_footprint_total_mb")
            or process.get("opencode_rss_total_mb")
            or 0
        )
        swap_any = process.get("swap") if isinstance(process, dict) else {}
        swap = swap_any if isinstance(swap_any, dict) else {}
        swap_used_mb = float(swap.get("used_mb") or 0)
        candidate_count = (
            int(payload.get("candidate_count") or 0) if isinstance(payload, dict) else 0
        )
        action_count = (
            len(payload.get("actions") or [])
            if isinstance(payload, dict) and isinstance(payload.get("actions"), list)
            else 0
        )
        aggregate_triggered = (
            bool(payload.get("aggregate_trigger"))
            if isinstance(payload, dict)
            else False
        )
        emergency_triggered = (
            bool(payload.get("emergency_trigger"))
            if isinstance(payload, dict)
            else False
        )
        triggered = (
            candidate_count > 0
            or max_pressure_mb >= critical_threshold
            or swap_used_mb >= critical_swap_mb
            or aggregate_triggered
            or emergency_triggered
        )
        row = {
            "cycle": cycle_index,
            "started_at": started_at,
            "returncode": proc.returncode,
            "result": "PASS" if proc.returncode == 0 else "FAIL",
            "triggered": triggered,
            "max_pressure_mb": max_pressure_mb,
            "opencode_total_pressure_mb": opencode_total_pressure_mb,
            "swap_used_mb": swap_used_mb,
            "candidate_count": candidate_count,
            "action_count": action_count,
            "aggregate_trigger": aggregate_triggered,
            "emergency_trigger": emergency_triggered,
        }
        if requested_apply:
            row["apply_blocked"] = True
            row["reason_code"] = RECOVERY_IDENTITY_UNVERIFIED
            if proc.returncode == 0:
                row["result"] = "BLOCKED"
        if isinstance(payload, dict):
            row["mode"] = payload.get("mode")
            actions_any = payload.get("actions")
            if isinstance(actions_any, list) and actions_any:
                row["actions_preview"] = actions_any[:3]
        if proc.returncode != 0 and proc.stderr.strip():
            row["stderr"] = proc.stderr.strip()[:400]
        cycles.append(row)
        save_state(row)

        if not as_json:
            print(
                "watch"
                f" cycle={cycle_index}"
                f" result={row['result']}"
                f" triggered={'yes' if triggered else 'no'}"
                f" pressure_mb={max_pressure_mb:.1f}"
                f" swap_mb={swap_used_mb:.1f}"
                f" candidates={candidate_count}"
                f" actions={action_count}",
                flush=True,
            )

        if proc.returncode != 0:
            break
        if max_cycles > 0 and cycle_index >= max_cycles:
            break
        time.sleep(max(1, interval_seconds))

    report = {
        "result": "PASS"
        if not requested_apply and cycles and all(item.get("result") == "PASS" for item in cycles)
        else "FAIL",
        "mode": "watch",
        "automatic_recovery_available": False,
        "automatic_recovery_reason": RECOVERY_IDENTITY_UNVERIFIED,
        "state_path": str(state_path),
        "options": {
            "apply": apply,
            "apply_requested": requested_apply,
            "resume": resume,
            "compress": compress,
            "continue_prompt": continue_prompt,
            "force_kill": force_kill,
            "interval_seconds": interval_seconds,
            "max_cycles": max_cycles,
            "critical_pressure_mb": critical_threshold,
            "critical_swap_mb": critical_swap_mb,
        },
        "cycle_count": len(cycles),
        "cycles": cycles,
    }
    emit(report, as_json=as_json)
    return 0 if report["result"] == "PASS" else 1


def command_concise(as_json: bool, args: list[str]) -> int:
    cwd = Path.cwd()
    if not args:
        return usage()
    action = args[0].strip().lower()
    session_id = current_session_id()
    if action == "status" and len(args) == 1:
        return emit({"result": "PASS", **effective_concise_mode(cwd), "skill_path": find_skill_path(cwd)}, as_json=as_json) or 0
    if action == "doctor" and len(args) == 1:
        problems: list[str] = []
        quick_fixes: list[str] = []
        skill_path = find_skill_path(cwd)
        status = effective_concise_mode(cwd)
        stored_active = status.get("stored_active_state")
        if skill_path is None:
            problems.append("shared concise-mode skill not found; runtime will use fallback rules")
            quick_fixes.append("ensure sibling agents_md checkout is available or merge the concise-mode contract repo first")
        if isinstance(stored_active, dict) and status.get("session_match") is False:
            quick_fixes.append("run /gateway concise off in the owning session or /gateway concise set <mode> in the current session")
        payload = {"result": "PASS" if not problems else "WARN", "status": status, "skill_path": skill_path, "problems": problems, "quick_fixes": quick_fixes}
        emit(payload, as_json=as_json)
        return 0 if payload["result"] == "PASS" else 1
    if action == "compress" and len(args) == 1:
        command = [sys.executable, str(SCRIPT_DIR / "memory_lifecycle_command.py"), "compress"]
        if as_json:
            command.append("--json")
        completed = subprocess.run(command, check=False)
        return int(completed.returncode)
    if action in {"off", "review", "commit", "lite", "full", "ultra"} and len(args) == 1:
        if not session_id:
            return emit({"result": "FAIL", "reason": "missing_session_id", "hint": "run this command from an active OpenCode session"}, as_json=as_json) or 1
        mode = action
        payload = {"result": "PASS", "action": "set", **set_active_mode(cwd, mode, source="gateway_concise_command", session_id=session_id)}
        emit(payload, as_json=as_json)
        return 0
    if action == "set" and len(args) == 2:
        mode = normalize_mode(args[1])
        if mode != args[1].strip().lower() or mode not in VALID_CONCISE_MODES:
            return emit({"result": "FAIL", "reason": "invalid_mode", "valid_modes": list(VALID_CONCISE_MODES)}, as_json=as_json) or 1
        if not session_id:
            return emit({"result": "FAIL", "reason": "missing_session_id", "hint": "run this command from an active OpenCode session"}, as_json=as_json) or 1
        payload = {"result": "PASS", "action": "set", **set_active_mode(cwd, mode, source="gateway_concise_command", session_id=session_id)}
        emit(payload, as_json=as_json)
        return 0
    if action == "default" and len(args) == 2:
        mode = normalize_mode(args[1])
        if mode not in {"off", "lite", "full", "ultra"}:
            return emit({"result": "FAIL", "reason": "invalid_default_mode", "valid_modes": ["off", "lite", "full", "ultra"]}, as_json=as_json) or 1
        payload = {"result": "PASS", "action": "default", **set_default_mode(cwd, mode, enabled=mode != "off")}
        emit(payload, as_json=as_json)
        return 0
    return usage()


def command_protection(
    as_json: bool,
    action: str,
    *,
    interval_seconds: int,
    max_cycles: int,
    limit: int,
    clear_cache: bool,
) -> int:
    if action == "enable":
        return reject_unverified_recovery(as_json, "protection_enable")
    home = Path(os.environ.get("HOME") or str(Path.home())).expanduser()
    label = "com.my_opencode.gateway-protection"
    launch_dir = home / "Library" / "LaunchAgents"
    plist_path = launch_dir / f"{label}.plist"
    log_dir = home / ".config" / "opencode" / "my_opencode" / "logs"
    stdout_log = log_dir / "gateway-protection.stdout.log"
    stderr_log = log_dir / "gateway-protection.stderr.log"
    runtime_state = (
        home
        / ".config"
        / "opencode"
        / "my_opencode"
        / "runtime"
        / "gateway-protection-state.json"
    )
    pane_cache_path = (
        home
        / ".config"
        / "opencode"
        / "my_opencode"
        / "runtime"
        / "gateway-pane-session-cache.json"
    )

    def read_report_rows() -> list[dict[str, Any]]:
        if not runtime_state.exists():
            return []
        try:
            payload = json.loads(runtime_state.read_text(encoding="utf-8"))
        except Exception:
            return []
        rows_any = payload.get("runs") if isinstance(payload, dict) else []
        rows = rows_any if isinstance(rows_any, list) else []
        output: list[dict[str, Any]] = []
        for item in rows:
            if isinstance(item, dict):
                output.append(item)
        return output

    def read_pane_cache() -> dict[str, str]:
        if not pane_cache_path.exists():
            return {}
        try:
            payload = json.loads(pane_cache_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
        panes_any = payload.get("panes") if isinstance(payload, dict) else {}
        panes = panes_any if isinstance(panes_any, dict) else {}
        out: dict[str, str] = {}
        for pane_id, session_id in panes.items():
            pane_text = str(pane_id or "").strip()
            session_text = str(session_id or "").strip()
            if pane_text and session_text.startswith("ses_"):
                out[pane_text] = session_text
        return out

    def is_loaded() -> bool:
        proc = subprocess.run(
            ["launchctl", "print", f"gui/{os.getuid()}/{label}"],
            capture_output=True,
            text=True,
            check=False,
            timeout=6,
        )
        return proc.returncode == 0

    if action == "status":
        payload = {
            "result": "PASS",
            "label": label,
            "plist_path": str(plist_path),
            "plist_exists": plist_path.exists(),
            "loaded": is_loaded(),
            "local_code_automatic_recovery_available": False,
            "loaded_agent_code_verified": False,
            "stdout_log": str(stdout_log),
            "stderr_log": str(stderr_log),
            "state_path": str(runtime_state),
            "state_exists": runtime_state.exists(),
            "pane_cache_path": str(pane_cache_path),
            "pane_cache_exists": pane_cache_path.exists(),
        }
        emit(payload, as_json=as_json)
        return 0

    if action == "cache":
        if clear_cache:
            pane_cache_path.parent.mkdir(parents=True, exist_ok=True)
            pane_cache_path.write_text(
                json.dumps(
                    {"updated_at": datetime.now(UTC).isoformat(), "panes": {}},
                    indent=2,
                )
                + "\n",
                encoding="utf-8",
            )
        panes = read_pane_cache()
        payload = {
            "result": "PASS",
            "label": label,
            "action": "cache",
            "cleared": clear_cache,
            "path": str(pane_cache_path),
            "entry_count": len(panes),
            "panes": panes,
        }
        emit(payload, as_json=as_json)
        return 0

    if action == "report":
        rows = read_report_rows()
        n = max(1, limit)
        tail = rows[-n:]
        triggered_rows = [item for item in tail if item.get("triggered")]
        payload = {
            "result": "PASS",
            "label": label,
            "action": "report",
            "loaded": is_loaded(),
            "local_code_automatic_recovery_available": False,
            "loaded_agent_code_verified": False,
            "state_path": str(runtime_state),
            "state_exists": runtime_state.exists(),
            "total_rows": len(rows),
            "returned_rows": len(tail),
            "triggered_rows": len(triggered_rows),
            "rows": tail,
        }
        emit(payload, as_json=as_json)
        return 0

    if action == "disable":
        subprocess.run(
            ["launchctl", "bootout", f"gui/{os.getuid()}", str(plist_path)],
            capture_output=True,
            text=True,
            check=False,
            timeout=8,
        )
        payload = {
            "result": "PASS",
            "label": label,
            "action": "disable",
            "loaded": is_loaded(),
            "plist_path": str(plist_path),
        }
        emit(payload, as_json=as_json)
        return 0

    if action == "enable":
        launch_dir.mkdir(parents=True, exist_ok=True)
        log_dir.mkdir(parents=True, exist_ok=True)
        script_path = Path(__file__).resolve()
        max_cycles_args = []
        if max_cycles > 0:
            max_cycles_args = [
                "    <string>--max-cycles</string>",
                f"    <string>{max_cycles}</string>",
            ]
        program_lines = [
            "    <string>python3</string>",
            f"    <string>{script_path}</string>",
            "    <string>recover</string>",
            "    <string>memory</string>",
            "    <string>--watch</string>",
            "    <string>--apply</string>",
            "    <string>--resume</string>",
            "    <string>--compress</string>",
            "    <string>--continue-prompt</string>",
            "    <string>--force-kill</string>",
            "    <string>--interval-seconds</string>",
            f"    <string>{max(1, interval_seconds)}</string>",
            *max_cycles_args,
            "    <string>--json</string>",
        ]
        plist = "\n".join(
            [
                '<?xml version="1.0" encoding="UTF-8"?>',
                '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">',
                '<plist version="1.0">',
                "<dict>",
                "  <key>Label</key>",
                f"  <string>{label}</string>",
                "  <key>ProgramArguments</key>",
                "  <array>",
                *program_lines,
                "  </array>",
                "  <key>EnvironmentVariables</key>",
                "  <dict>",
                "    <key>MY_OPENCODE_GATEWAY_EVENT_AUDIT</key>",
                "    <string>1</string>",
                "    <key>MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BYTES</key>",
                "    <string>524288</string>",
                "    <key>MY_OPENCODE_GATEWAY_EVENT_AUDIT_MAX_BACKUPS</key>",
                "    <string>5</string>",
                "    <key>PATH</key>",
                f"    <string>{os.environ.get('PATH', '/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin')}</string>",
                "  </dict>",
                "  <key>RunAtLoad</key>",
                "  <true/>",
                "  <key>KeepAlive</key>",
                "  <true/>",
                "  <key>StandardOutPath</key>",
                f"  <string>{stdout_log}</string>",
                "  <key>StandardErrorPath</key>",
                f"  <string>{stderr_log}</string>",
                "</dict>",
                "</plist>",
                "",
            ]
        )
        plist_path.write_text(plist, encoding="utf-8")
        subprocess.run(
            ["launchctl", "bootout", f"gui/{os.getuid()}", str(plist_path)],
            capture_output=True,
            text=True,
            check=False,
            timeout=8,
        )
        bootstrap = subprocess.run(
            ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist_path)],
            capture_output=True,
            text=True,
            check=False,
            timeout=8,
        )
        if bootstrap.returncode == 0:
            try:
                subprocess.run(
                    ["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{label}"],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=8,
                )
            except subprocess.TimeoutExpired:
                pass
        payload = {
            "result": "PASS" if bootstrap.returncode == 0 else "FAIL",
            "label": label,
            "action": "enable",
            "plist_path": str(plist_path),
            "loaded": is_loaded(),
            "stdout_log": str(stdout_log),
            "stderr_log": str(stderr_log),
            "bootstrap_returncode": bootstrap.returncode,
            "bootstrap_stderr": bootstrap.stderr.strip()[:300],
        }
        emit(payload, as_json=as_json)
        return 0 if bootstrap.returncode == 0 else 1

    return usage()


# Dispatches gateway command subcommands.
def _main(argv: list[str]) -> int:
    args = list(argv)
    as_json = False
    force = False
    apply = False
    resume = False
    compress = False
    continue_prompt = False
    force_kill = False
    watch = False
    interval_seconds = 20
    interval_seconds_set = False
    max_cycles = 0
    max_cycles_set = False
    limit = 20
    limit_set = False
    minutes = 120
    minutes_set = False
    warning_threshold_ms: int | None = None
    warning_threshold_ms_set = False
    tool_call_threshold: int | None = None
    tool_call_threshold_set = False
    reminder_cooldown_ms: int | None = None
    reminder_cooldown_ms_set = False
    clear_cache = False
    fresh = False
    deep = False
    if "--json" in args:
        args.remove("--json")
        as_json = True
    if "--force" in args:
        args.remove("--force")
        force = True
    if "--fresh" in args:
        args.remove("--fresh")
        fresh = True
    if "--deep" in args:
        args.remove("--deep")
        deep = True
    if "--apply" in args:
        args.remove("--apply")
        apply = True
    if "--resume" in args:
        args.remove("--resume")
        resume = True
    if "--compress" in args:
        args.remove("--compress")
        compress = True
    if "--continue-prompt" in args:
        args.remove("--continue-prompt")
        continue_prompt = True
    if "--force-kill" in args:
        args.remove("--force-kill")
        force_kill = True
    if "--clear" in args:
        args.remove("--clear")
        clear_cache = True
    if "--watch" in args:
        args.remove("--watch")
        watch = True
    if "--interval-seconds" in args:
        idx = args.index("--interval-seconds")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        try:
            interval_seconds = max(1, int(value))
            interval_seconds_set = True
        except ValueError:
            return usage()
    if "--max-cycles" in args:
        idx = args.index("--max-cycles")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        try:
            max_cycles = max(0, int(value))
            max_cycles_set = True
        except ValueError:
            return usage()
    if "--limit" in args:
        idx = args.index("--limit")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        try:
            limit = max(1, int(value))
            limit_set = True
        except ValueError:
            return usage()
    if "--minutes" in args:
        idx = args.index("--minutes")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        try:
            minutes = max(1, int(value))
            minutes_set = True
        except ValueError:
            return usage()
    if "--warning-threshold-ms" in args:
        idx = args.index("--warning-threshold-ms")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        parsed = parse_positive_int_flag(value)
        if parsed is None:
            return usage()
        warning_threshold_ms = parsed
        warning_threshold_ms_set = True
    if "--warning-threshold-seconds" in args:
        idx = args.index("--warning-threshold-seconds")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        parsed = parse_positive_int_flag(value)
        if parsed is None:
            return usage()
        warning_threshold_ms = parsed * 1000
        warning_threshold_ms_set = True
    if "--tool-call-threshold" in args:
        idx = args.index("--tool-call-threshold")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        parsed = parse_positive_int_flag(value)
        if parsed is None:
            return usage()
        tool_call_threshold = parsed
        tool_call_threshold_set = True
    if "--reminder-cooldown-ms" in args:
        idx = args.index("--reminder-cooldown-ms")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        parsed = parse_non_negative_int_flag(value)
        if parsed is None:
            return usage()
        reminder_cooldown_ms = parsed
        reminder_cooldown_ms_set = True
    if "--reminder-cooldown-seconds" in args:
        idx = args.index("--reminder-cooldown-seconds")
        if idx + 1 >= len(args):
            return usage()
        value = args[idx + 1]
        del args[idx : idx + 2]
        parsed = parse_non_negative_int_flag(value)
        if parsed is None:
            return usage()
        reminder_cooldown_ms = parsed * 1000
        reminder_cooldown_ms_set = True

    used_flags: set[str] = set()
    if as_json:
        used_flags.add("--json")
    if force:
        used_flags.add("--force")
    if fresh:
        used_flags.add("--fresh")
    if deep:
        used_flags.add("--deep")
    if apply:
        used_flags.add("--apply")
    if resume:
        used_flags.add("--resume")
    if compress:
        used_flags.add("--compress")
    if continue_prompt:
        used_flags.add("--continue-prompt")
    if force_kill:
        used_flags.add("--force-kill")
    if watch:
        used_flags.add("--watch")
    if clear_cache:
        used_flags.add("--clear")
    if interval_seconds_set:
        used_flags.add("--interval-seconds")
    if max_cycles_set:
        used_flags.add("--max-cycles")
    if limit_set:
        used_flags.add("--limit")
    if minutes_set:
        used_flags.add("--minutes")
    if warning_threshold_ms_set:
        used_flags.add("--warning-threshold-ms")
    if tool_call_threshold_set:
        used_flags.add("--tool-call-threshold")
    if reminder_cooldown_ms_set:
        used_flags.add("--reminder-cooldown-ms")

    def flags_allowed(*allowed: str) -> bool:
        allowed_set = set(allowed)
        return all(flag in allowed_set for flag in used_flags)

    if not args:
        if not flags_allowed("--json"):
            return usage()
        return command_status(as_json)
    cmd = args.pop(0)
    if cmd in {"help", "--help", "-h"}:
        return usage()
    if cmd == "tune":
        if len(args) == 1 and args[0] == "memory":
            if not flags_allowed("--json", "--apply"):
                return usage()
            return command_tune_memory(as_json, apply=apply)
        return usage()
    if cmd == "recover":
        if len(args) == 1 and args[0] == "memory":
            if not flags_allowed(
                "--json",
                "--apply",
                "--resume",
                "--compress",
                "--continue-prompt",
                "--force-kill",
                "--watch",
                "--interval-seconds",
                "--max-cycles",
            ):
                return usage()
            if watch:
                return command_recover_memory_watch(
                    as_json,
                    apply=apply,
                    resume=resume,
                    compress=compress,
                    continue_prompt=continue_prompt,
                    force_kill=force_kill,
                    interval_seconds=interval_seconds,
                    max_cycles=max_cycles,
                )
            return command_recover_memory(
                as_json,
                apply=apply,
                resume=resume,
                compress=compress,
                continue_prompt=continue_prompt,
                force_kill=force_kill,
            )
        return usage()
    if cmd == "continuation":
        if len(args) != 1 or args[0] != "report":
            return usage()
        if not flags_allowed("--json", "--minutes", "--limit"):
            return usage()
        return command_continuation_report(as_json, minutes=minutes, limit=limit)
    if cmd == "watchdog":
        if len(args) != 1:
            return usage()
        action = args[0]
        if action not in {"status", "doctor", "enable", "disable", "set"}:
            return usage()
        if action == "status":
            if not flags_allowed("--json"):
                return usage()
            return command_watchdog_status(as_json)
        if action == "doctor":
            if not flags_allowed("--json"):
                return usage()
            return command_watchdog_doctor(as_json)
        if action in {"enable", "disable"}:
            if not flags_allowed("--json"):
                return usage()
            return command_watchdog_update(as_json, enabled=(action == "enable"))
        if not flags_allowed(
            "--json",
            "--warning-threshold-ms",
            "--tool-call-threshold",
            "--reminder-cooldown-ms",
        ):
            return usage()
        if (
            warning_threshold_ms is None
            and tool_call_threshold is None
            and reminder_cooldown_ms is None
        ):
            return usage()
        return command_watchdog_update(
            as_json,
            warning_threshold_ms=warning_threshold_ms,
            tool_call_threshold=tool_call_threshold,
            reminder_cooldown_ms=reminder_cooldown_ms,
        )
    if cmd == "concise":
        if not flags_allowed("--json"):
            return usage()
        return command_concise(as_json, args)
    if cmd == "protection":
        if len(args) != 1:
            return usage()
        action = args[0]
        if action not in {"status", "enable", "disable", "report", "cache"}:
            return usage()
        if action == "enable":
            if not flags_allowed("--json", "--interval-seconds", "--max-cycles"):
                return usage()
        elif action == "report":
            if not flags_allowed("--json", "--limit"):
                return usage()
        elif action == "cache":
            if not flags_allowed("--json", "--clear"):
                return usage()
        elif not flags_allowed("--json"):
            return usage()
        return command_protection(
            as_json,
            action,
            interval_seconds=interval_seconds,
            max_cycles=max_cycles,
            limit=limit,
            clear_cache=clear_cache,
        )
    if args:
        return usage()
    if cmd == "status":
        if not flags_allowed("--json"):
            return usage()
        return command_status(as_json)
    if cmd == "enable":
        if not flags_allowed("--json", "--force"):
            return usage()
        return command_enable(as_json, force=force)
    if cmd == "disable":
        if not flags_allowed("--json"):
            return usage()
        return command_disable(as_json)
    if cmd == "doctor":
        if deep and fresh:
            return usage()
        if not flags_allowed("--json", "--fresh", "--deep"):
            return usage()
        return command_doctor(as_json, fresh=fresh, deep=deep)
    return usage()


def main(argv: list[str]) -> int:
    try:
        return _main(argv)
    except GatewayStateProtocolError as error:
        emit(
            {
                "result": "FAIL",
                "reason_code": error.reason_code,
                "gateway_state_error": error.as_dict(),
                "quick_fixes": [
                    "run /gateway doctor --json",
                    "stop the gateway state owner before manually removing .opencode/gateway-core.state.json.lock",
                ],
            },
            as_json="--json" in argv,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
