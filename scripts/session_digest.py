#!/usr/bin/env python3

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from bounded_subprocess import BoundedCommandError, run_bounded  # type: ignore
from config_reader import load_layered_config  # type: ignore
from plan_execution_runtime import load_plan_execution_state  # type: ignore
from recovery_engine import (  # type: ignore
    build_resume_hints,
    evaluate_resume_eligibility,
    explain_resume_reason,
)
from session_metadata_index import (  # type: ignore
    DEFAULT_INDEX_PATH,
    DUPLICATE_ID_RECOVERY_STEPS,
    DUPLICATE_KEY_RECOVERY_STEPS,
    update_session_index,
)
from session_sidecar_security import (  # type: ignore
    PublicationResult,
    SidecarSecurityError,
    SidecarSnapshot,
    assert_distinct_sidecars,
    atomic_write_private_json,
    inspect_sidecar,
    read_private_json,
    secure_sidecar_lock,
)
from todo_enforcement import normalize_todo_state  # type: ignore

DEFAULT_DIGEST_PATH = Path(
    os.environ.get(
        "MY_OPENCODE_DIGEST_PATH", "~/.config/opencode/digests/last-session.json"
    )
).expanduser()

DIGEST_MAX_BYTES = 1024 * 1024


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_text(
    command: list[str],
    *,
    operation: str,
    diagnostics: list[str] | None = None,
) -> str:
    try:
        result = run_bounded(
            command,
            operation=operation,
            capture_output=True,
            text=True,
        )
    except BoundedCommandError as exc:
        if diagnostics is not None and exc.reason_code not in diagnostics:
            diagnostics.append(exc.reason_code)
        return ""
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def collect_git_snapshot(cwd: Path) -> dict:
    diagnostics: list[str] = []
    branch = run_text(
        ["git", "-C", str(cwd), "branch", "--show-current"],
        operation="session_git_branch",
        diagnostics=diagnostics,
    )
    status = run_text(
        ["git", "-C", str(cwd), "status", "--short"],
        operation="session_git_status",
        diagnostics=diagnostics,
    )
    ahead_behind = run_text(
        ["git", "-C", str(cwd), "status", "--short", "--branch"],
        operation="session_git_ahead_behind",
        diagnostics=diagnostics,
    )

    status_lines = [line for line in status.splitlines() if line.strip()]
    return {
        "branch": branch or None,
        "status_count": len(status_lines),
        "status_preview": status_lines[:20],
        "branch_header": ahead_behind.splitlines()[0] if ahead_behind else None,
        "diagnostics": diagnostics,
    }


def build_digest(reason: str, cwd: Path) -> dict:
    return {
        "timestamp": now_iso(),
        "reason": reason,
        "cwd": str(cwd),
        "git": collect_git_snapshot(cwd),
        "plan_execution": collect_plan_execution_snapshot(),
    }


def collect_plan_execution_snapshot() -> dict:
    try:
        layered, write_path = load_layered_config()
    except Exception:
        return {"status": "unknown", "available": False}

    section, _ = load_plan_execution_state(layered, write_path)
    if not isinstance(section, dict) or not section:
        return {"status": "idle", "available": False}

    raw_steps = section.get("steps")
    steps = raw_steps if isinstance(raw_steps, list) else []
    counts = {
        "total": len(steps),
        "done": sum(
            1
            for step in steps
            if isinstance(step, dict)
            and normalize_todo_state(step.get("state")) == "done"
        ),
        "failed": sum(
            1
            for step in steps
            if isinstance(step, dict) and step.get("state") == "failed"
        ),
        "in_progress": sum(
            1
            for step in steps
            if isinstance(step, dict)
            and normalize_todo_state(step.get("state")) == "in_progress"
        ),
        "pending": sum(
            1
            for step in steps
            if isinstance(step, dict)
            and normalize_todo_state(step.get("state")) == "pending"
        ),
        "skipped": sum(
            1
            for step in steps
            if isinstance(step, dict)
            and normalize_todo_state(step.get("state")) == "skipped"
        ),
    }
    raw_plan = section.get("plan")
    plan: dict = raw_plan if isinstance(raw_plan, dict) else {}
    raw_metadata = plan.get("metadata")
    metadata: dict = raw_metadata if isinstance(raw_metadata, dict) else {}
    raw_deviations = section.get("deviations")
    deviations: list = raw_deviations if isinstance(raw_deviations, list) else []
    raw_resume = section.get("resume")
    resume: dict = raw_resume if isinstance(raw_resume, dict) else {}
    interruption_class = str(resume.get("last_interruption_class") or "tool_failure")
    eligibility = evaluate_resume_eligibility(section, interruption_class)
    reason_code = str(
        eligibility.get("reason_code") or "resume_missing_runtime_artifacts"
    )
    cooldown_remaining = int(eligibility.get("cooldown_remaining", 0) or 0)
    checkpoint = (
        eligibility.get("checkpoint")
        if isinstance(eligibility.get("checkpoint"), dict)
        else None
    )
    resume_hints = {
        "enabled": bool(resume.get("enabled", True)),
        "interruption_class": interruption_class,
        "eligible": bool(eligibility.get("eligible")),
        "reason_code": reason_code,
        "reason": explain_resume_reason(
            reason_code,
            cooldown_remaining=cooldown_remaining,
        ),
        "cooldown_remaining": cooldown_remaining,
        "hints": build_resume_hints(
            reason_code,
            interruption_class=interruption_class,
            checkpoint=checkpoint,
            cooldown_remaining=cooldown_remaining,
        ),
    }

    return {
        "status": str(section.get("status") or "idle"),
        "available": True,
        "plan_id": metadata.get("id"),
        "plan_path": plan.get("path"),
        "finished_at": section.get("finished_at"),
        "step_counts": counts,
        "deviation_count": len(deviations),
        "resume_hints": resume_hints,
    }


def _digest_lock_path(path: Path) -> Path:
    return path.with_name(f"{path.name}.lock")


def _index_lock_path() -> Path:
    return DEFAULT_INDEX_PATH.with_name(f"{DEFAULT_INDEX_PATH.name}.lock")


def _transaction_sidecars(path: Path) -> dict[str, Path]:
    return {
        "digest": path,
        "digest_lock": _digest_lock_path(path),
        "index": DEFAULT_INDEX_PATH,
        "index_lock": _index_lock_path(),
    }


def _raise_preflight_failure(reason_code: str, message: str) -> None:
    raise SidecarSecurityError(reason_code, message, phase="preflight")


def _preflight_digest_transaction(path: Path) -> bool:
    sidecars = _transaction_sidecars(path)
    assert_distinct_sidecars(sidecars)
    digest_exists = False
    for target in ("digest", "index"):
        inspection = inspect_sidecar(sidecars[target], target=target)
        if target == "digest":
            digest_exists = inspection.exists
        if inspection.state in {"missing", "private"}:
            continue
        reason_code = inspection.reason_code or "session_sidecar_unsafe_target"
        if inspection.state == "repairable":
            reason_code = "session_sidecar_insecure_permissions"
        _raise_preflight_failure(
            reason_code,
            f"{target} sidecar failed private-file preflight",
        )
    for target in ("digest_lock", "index_lock"):
        inspection = inspect_sidecar(sidecars[target], target=target)
        if inspection.state in {"missing", "private", "repairable"}:
            continue
        _raise_preflight_failure(
            inspection.reason_code or "session_sidecar_unsafe_target",
            f"{target} failed stable-lock preflight",
        )
    return digest_exists


def _read_digest(path: Path, *, allow_missing: bool) -> tuple[dict, SidecarSnapshot] | None:
    loaded = read_private_json(
        path,
        max_bytes=DIGEST_MAX_BYTES,
        allow_missing=allow_missing,
    )
    if loaded is None:
        return None
    return loaded.payload, loaded.snapshot


def write_digest(
    path: Path,
    digest: dict,
    *,
    expected_snapshot: SidecarSnapshot | None,
) -> PublicationResult:
    return atomic_write_private_json(
        path,
        digest,
        max_bytes=DIGEST_MAX_BYTES,
        expected_snapshot=expected_snapshot,
    )


def _print_sidecar_failure(
    path: Path,
    exc: SidecarSecurityError,
    *,
    generation: str,
    digest_committed: bool = False,
    session_index: dict | None = None,
) -> int:
    print("result: FAIL")
    print(f"digest: {path}")
    print(f"reason_code: {exc.reason_code}")
    print(f"phase: {exc.phase}")
    print(f"generation: {generation}")
    print(f"committed: {'yes' if exc.committed else 'no'}")
    print(f"durability: {exc.durability}")
    print(f"digest_committed: {'yes' if digest_committed or exc.committed else 'no'}")
    if isinstance(session_index, dict):
        print(f"session_index_result: {session_index.get('result', 'unknown')}")
        if session_index.get("reason_code"):
            print(f"session_index_reason: {session_index.get('reason_code')}")
    return 1


def print_summary(path: Path, digest: dict) -> None:
    print(f"digest: {path}")
    print(f"timestamp: {digest.get('timestamp')}")
    print(f"reason: {digest.get('reason')}")
    print(f"cwd: {digest.get('cwd')}")
    git = digest.get("git", {}) if isinstance(digest.get("git"), dict) else {}
    print(f"branch: {git.get('branch')}")
    print(f"changes: {git.get('status_count')}")
    plan_exec = (
        digest.get("plan_execution")
        if isinstance(digest.get("plan_execution"), dict)
        else {}
    )
    if plan_exec:
        print(f"plan_execution: {plan_exec.get('status', 'idle')}")
        if plan_exec.get("plan_id"):
            print(f"plan_id: {plan_exec.get('plan_id')}")
        resume_hints = (
            plan_exec.get("resume_hints")
            if isinstance(plan_exec.get("resume_hints"), dict)
            else {}
        )
        if resume_hints:
            print(f"resume_eligible: {'yes' if resume_hints.get('eligible') else 'no'}")
            print(f"resume_reason: {resume_hints.get('reason_code')}")
    session_index = (
        digest.get("session_index")
        if isinstance(digest.get("session_index"), dict)
        else {}
    )
    if session_index:
        print(f"session_index_result: {session_index.get('result', 'unknown')}")
        if session_index.get("reason_code"):
            print(f"session_index_reason: {session_index.get('reason_code')}")
        print(f"session_id: {session_index.get('session_id')}")
        print(f"session_index: {session_index.get('path')}")
        quarantine = (
            session_index.get("quarantine")
            if isinstance(session_index.get("quarantine"), dict)
            else {}
        )
        if quarantine:
            print(f"session_index_quarantine: {quarantine.get('path')}")
            print(f"session_index_sha256: {quarantine.get('sha256')}")


def command_run(path: Path, reason: str) -> int:
    try:
        digest_existed = _preflight_digest_transaction(path)
        before = _read_digest(path, allow_missing=True)
        if (before is not None) != digest_existed:
            raise SidecarSecurityError(
                "session_sidecar_snapshot_changed",
                "digest existence changed after preflight",
                phase="preflight",
            )
        before_snapshot = before[1] if before is not None else None
        del before
        digest = build_digest(reason=reason, cwd=Path.cwd())
    except SidecarSecurityError as exc:
        return _print_sidecar_failure(path, exc, generation="preflight")

    try:
        timeout_ms = max(
            0,
            min(
                60_000,
                int(os.environ.get("MY_OPENCODE_DIGEST_LOCK_TIMEOUT_MS", "5000")),
            ),
        )
    except ValueError:
        timeout_ms = 5_000

    initial_publication: PublicationResult
    final_publication: PublicationResult
    session_index: dict | None = None
    try:
        with secure_sidecar_lock(
            _digest_lock_path(path),
            timeout_seconds=timeout_ms / 1000.0,
        ):
            _preflight_digest_transaction(path)
            initial_publication = write_digest(path, digest, expected_snapshot=before_snapshot)
            try:
                session_index = update_session_index(digest)
            except Exception:
                session_index = {
                    "result": "FAIL",
                    "reason_code": "session_index_io_error",
                    "quarantine": None,
                    "error": "session index update failed unexpectedly",
                }
            digest["session_index"] = session_index
            final_publication = write_digest(
                path,
                digest,
                expected_snapshot=initial_publication.snapshot,
            )
    except SidecarSecurityError as exc:
        return _print_sidecar_failure(
            path,
            exc,
            generation="final" if session_index is not None else "initial",
            digest_committed="initial_publication" in locals(),
            session_index=session_index,
        )

    print_summary(path, digest)
    print(f"digest_initial_durability: {initial_publication.durability}")
    print(f"digest_final_durability: {final_publication.durability}")

    return 0 if digest.get("session_index", {}).get("result") == "PASS" else 1


def command_show(path: Path) -> int:
    try:
        loaded = _read_digest(path, allow_missing=True)
    except SidecarSecurityError as exc:
        return _print_sidecar_failure(path, exc, generation="show")
    if loaded is None:
        print(f"error: digest file not found: {path}")
        return 1

    digest, _ = loaded
    print_summary(path, digest)

    preview = digest.get("git", {}).get("status_preview", [])
    if preview:
        print("status preview:")
        for line in preview:
            print(f"- {line}")
    return 0


def collect_doctor(path: Path) -> dict:
    problems: list[str] = []
    warnings: list[str] = []

    try:
        inspection = inspect_sidecar(path, target="digest")
    except SidecarSecurityError as exc:
        return {
            "result": "FAIL",
            "path": str(path),
            "exists": False,
            "reason_code": exc.reason_code,
            "warnings": warnings,
            "problems": ["digest sidecar safety check failed"],
            "quick_fixes": ["python3 scripts/session_command.py repair-sidecars --json"],
        }

    if not inspection.exists:
        warnings.append("digest file does not exist yet")
        return {
            "result": "PASS",
            "path": str(path),
            "exists": False,
            "warnings": warnings,
            "problems": problems,
            "quick_fixes": ["python3 scripts/session_digest.py run --reason manual"],
            "sidecar": inspection.to_payload(),
        }

    if inspection.state != "private":
        reason_code = inspection.reason_code or "session_sidecar_unsafe_target"
        problems.append("digest sidecar is not private and safe")
        return {
            "result": "FAIL",
            "path": str(path),
            "exists": True,
            "reason_code": reason_code,
            "warnings": warnings,
            "problems": problems,
            "sidecar": inspection.to_payload(),
            "quick_fixes": ["python3 scripts/session_command.py repair-sidecars --json"],
        }

    try:
        loaded = _read_digest(path, allow_missing=False)
        assert loaded is not None
        digest, _ = loaded
    except SidecarSecurityError as exc:
        problems.append("digest sidecar could not be loaded securely")
        return {
            "result": "FAIL",
            "path": str(path),
            "exists": True,
            "reason_code": exc.reason_code,
            "warnings": warnings,
            "problems": problems,
            "sidecar": inspection.to_payload(),
            "quick_fixes": ["inspect the local digest before regenerating it"],
        }

    for field in ("timestamp", "reason", "cwd", "git"):
        if field not in digest:
            warnings.append(f"missing digest field: {field}")

    plan_exec = digest.get("plan_execution")
    if plan_exec is not None and not isinstance(plan_exec, dict):
        warnings.append("plan_execution block is invalid")

    git_block = digest.get("git")
    if not isinstance(git_block, dict):
        warnings.append("git block is missing or invalid")
    else:
        if git_block.get("branch") is None:
            warnings.append("git branch is unknown")

    raw_session_index = digest.get("session_index")
    session_index = raw_session_index if isinstance(raw_session_index, dict) else {}
    if not session_index:
        warnings.append("session_index result is missing or invalid")
    elif session_index.get("result") != "PASS":
        reason_code = str(session_index.get("reason_code") or "session_index_unknown_failure")
        problems.append(f"session index update failed: {reason_code}")

    quick_fixes = ["python3 scripts/session_digest.py run --reason manual"] if warnings or problems else []
    if (
        session_index.get("result") != "PASS"
        and session_index.get("reason_code") == "session_index_duplicate_id"
    ):
        quick_fixes = list(DUPLICATE_ID_RECOVERY_STEPS)
    elif (
        session_index.get("result") != "PASS"
        and session_index.get("reason_code") == "session_index_duplicate_key"
    ):
        quick_fixes = list(DUPLICATE_KEY_RECOVERY_STEPS)

    return {
        "result": "PASS" if not problems else "FAIL",
        "path": str(path),
        "exists": True,
        "warnings": warnings,
        "problems": problems,
        "session_index": session_index,
        "sidecar": inspection.to_payload(),
        "quick_fixes": quick_fixes,
    }


def command_doctor(path: Path, json_output: bool) -> int:
    report = collect_doctor(path)

    if json_output:
        print(json.dumps(report, indent=2))
        return 0 if report["result"] == "PASS" else 1

    print("digest doctor")
    print("------------")
    print(f"path: {report['path']}")
    print(f"exists: {'yes' if report['exists'] else 'no'}")

    if report["warnings"]:
        print("\nwarnings:")
        for item in report["warnings"]:
            print(f"- {item}")

    if report["problems"]:
        print("\nproblems:")
        for item in report["problems"]:
            print(f"- {item}")
        print("\nresult: FAIL")
        return 1

    print("\nresult: PASS")
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Manage the local session digest.")
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("run", "show", "doctor"):
        options = commands.add_parser(command, allow_abbrev=False)
        options.add_argument("--path", type=Path, default=DEFAULT_DIGEST_PATH)
        if command == "run":
            options.add_argument("--reason", default="manual")
        elif command == "doctor":
            options.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    path = args.path.expanduser()
    if args.command == "run":
        return command_run(path, args.reason)
    if args.command == "show":
        return command_show(path)
    return command_doctor(path, args.json)


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"error: {exc}")
        raise SystemExit(1)
