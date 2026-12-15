#!/usr/bin/env python3
"""Gateway CLI and the installer and Autopilot import surface."""

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if not sys.path or sys.path[0] != str(SCRIPT_DIR):
    sys.path.insert(0, str(SCRIPT_DIR))

from gateway_runtime import (
    enable_safety_problems,
    hook_diagnostics,
    main,
    mode_loop_state,
    plugin_status,
)

__all__ = [
    "enable_safety_problems",
    "hook_diagnostics",
    "main",
    "mode_loop_state",
    "plugin_status",
]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
