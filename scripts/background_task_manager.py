#!/usr/bin/env python3
"""Public entry point for /bg, its workers and workflow handoffs."""

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from background_task_runtime import enqueue_job, main, start_worker

__all__ = ["enqueue_job", "main", "start_worker"]


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:  # noqa: BLE001 - CLI error boundary
        print(f"error: {exc}")
        raise SystemExit(1)
