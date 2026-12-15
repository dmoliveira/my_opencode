"""Read-only settings shared by store owners and SQLite diagnostics."""

from __future__ import annotations

import os
from pathlib import Path

DEFAULT_CLEANUP_DAYS = 30


def shared_memory_path() -> Path:
    return Path(
        os.environ.get(
            "MY_OPENCODE_SHARED_MEMORY_PATH",
            "~/.config/opencode/my_opencode/runtime/shared_memory.db",
        )
    ).expanduser()


def session_index_policy() -> dict[str, int]:
    from config_reader import load_layered_config

    policy = {
        "max_sessions": 120,
        "max_age_days": 30,
        "max_events_per_session": 24,
        "max_reasons_per_session": 12,
        "max_plan_ids_per_session": 12,
    }
    try:
        config, _ = load_layered_config()
    except Exception:
        return policy
    section = config.get("session_index")
    if not isinstance(section, dict):
        return policy
    for key in policy:
        value = section.get(key)
        if isinstance(value, int) and value > 0:
            policy[key] = value
    return policy
