#!/usr/bin/env python3
"""Keep the CLI small so Python can reuse bytecode for the session runtime."""

import sys

from session_runtime import main


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"error: {exc}")
        raise SystemExit(1)
