"""Process-wide limits for the isolated shared-memory inspection workers."""

from __future__ import annotations

import sqlite3
import sys
from contextlib import closing

MAX_SOURCE_BYTES = 64 * 1024 * 1024
MAX_SQLITE_HEAP_BYTES = 128 * 1024 * 1024
MAX_WORKER_MEMORY_BYTES = 512 * 1024 * 1024


def enforce_worker_limits(*, require_sqlite_heap: bool) -> None:
    """Call only in a worker. Both limits affect the entire process."""
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    limit = MAX_WORKER_MEMORY_BYTES
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    if soft == resource.RLIM_INFINITY or soft > limit:
        try:
            resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
        except (OSError, ValueError):
            if not sys.platform.startswith("darwin"):
                raise
        else:
            actual, _ = resource.getrlimit(resource.RLIMIT_AS)
            if actual == resource.RLIM_INFINITY or actual > limit:
                raise ValueError("address-space limit was not enforced")

    # Darwin can reject RLIMIT_AS or alias it to RSS. Both workers also cap
    # each source file on Darwin; neither cap is a process-wide memory bound.
    if require_sqlite_heap or sys.platform.startswith("darwin"):
        with closing(sqlite3.connect(":memory:")) as probe:
            row = probe.execute(f"PRAGMA hard_heap_limit={MAX_SQLITE_HEAP_BYTES}").fetchone()
            if not row or type(row[0]) is not int or not 0 < row[0] <= MAX_SQLITE_HEAP_BYTES:
                raise ValueError("SQLite heap limit was not enforced")
