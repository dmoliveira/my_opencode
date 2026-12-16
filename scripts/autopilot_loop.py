"""Store standalone Autopilot loops in the shared worktree state."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from gateway_state_protocol import (
    DomainMutation,
    gateway_state_path,
    load_gateway_state,
    mutate_gateway_state_domain,
    update_gateway_state_domain,
)


# Returns current UTC timestamp in ISO-8601 Z format.
def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


# Parses ISO timestamp into UTC datetime when valid.
def parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def gateway_loop_state_path(cwd: Path) -> Path:
    return gateway_state_path(cwd)


# Loads gateway loop bridge state if available.
def load_gateway_loop_state(cwd: Path) -> dict[str, Any]:
    return load_gateway_state(cwd)


# Persists gateway loop bridge state to disk.
def save_gateway_loop_state(cwd: Path, state: dict[str, Any]) -> Path:
    root_updates = {
        key: state[key] for key in ("lastUpdatedAt", "source") if key in state
    }
    result = update_gateway_state_domain(
        cwd,
        "activeLoop",
        state.get("activeLoop"),
        mode="replace",
        root_updates=root_updates,
    )
    return result.commit.path if result.commit else gateway_loop_state_path(cwd)


# Initializes or refreshes active gateway loop bridge state.
def bridge_start_loop(
    cwd: Path,
    run: dict[str, Any],
    *,
    session_id: str | None = None,
    source: str = "python-command-bridge",
    max_iterations: int = 100,
) -> Path:
    objective_any = run.get("objective")
    objective = objective_any if isinstance(objective_any, dict) else {}
    resolved_session = (
        str(session_id or "").strip() or f"bridge-{run.get('run_id', 'unknown')}"
    )
    resolved_max_iterations = int(max_iterations) if int(max_iterations) >= 0 else 100
    state = {
        "activeLoop": {
            "active": True,
            "sessionId": resolved_session,
            "objective": str(objective.get("goal") or "continue objective"),
            "completionMode": str(objective.get("completion_mode") or "promise"),
            "completionPromise": str(objective.get("completion_promise") or "DONE"),
            "iteration": 1,
            "maxIterations": resolved_max_iterations,
            "startedAt": str(run.get("started_at") or now_iso()),
        },
        "lastUpdatedAt": now_iso(),
        "source": source,
    }
    return save_gateway_loop_state(cwd, state)


# Marks bridge loop state inactive while preserving metadata.
def bridge_stop_loop(cwd: Path) -> Path | None:
    timestamp = now_iso()

    def stop_mutator(active: Any, state: dict[str, Any]) -> DomainMutation | None:
        if not state:
            return None
        if isinstance(active, dict):
            return DomainMutation(
                {"active": False},
                mode="patch",
                root_updates={"lastUpdatedAt": timestamp},
            )
        return DomainMutation(
            None,
            root_updates={"lastUpdatedAt": timestamp},
        )

    result = mutate_gateway_state_domain(cwd, "activeLoop", stop_mutator)
    return result.commit.path if result.commit else None


# Disables stale active loop state when it exceeds age threshold.
def cleanup_orphan_loop(
    cwd: Path, *, max_age_hours: int = 12
) -> tuple[Path | None, bool, str]:
    outcome = {"reason": "state_missing"}

    def cleanup_mutator(active: Any, state: dict[str, Any]) -> DomainMutation | None:
        if not state:
            outcome["reason"] = "state_missing"
            return None
        if not isinstance(active, dict) or active.get("active") is not True:
            outcome["reason"] = "not_active"
            return None
        started = parse_iso(active.get("startedAt"))
        if started is None:
            outcome["reason"] = "invalid_started_at"
            return DomainMutation(
                {"active": False},
                mode="patch",
                root_updates={"lastUpdatedAt": now_iso()},
            )
        age_hours = (datetime.now(UTC) - started).total_seconds() / 3600.0
        if age_hours <= max_age_hours:
            outcome["reason"] = "within_age_limit"
            return None
        outcome["reason"] = "stale_loop_deactivated"
        return DomainMutation(
            {"active": False},
            mode="patch",
            root_updates={"lastUpdatedAt": now_iso()},
        )

    result = mutate_gateway_state_domain(cwd, "activeLoop", cleanup_mutator)
    path = result.commit.path if result.commit else None
    return path, result.changed, outcome["reason"]
