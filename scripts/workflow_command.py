#!/usr/bin/env python3
"""Keep the CLI small so Python can reuse bytecode for the workflow runtime."""

import sys

from workflow_runtime import main


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
