#!/usr/bin/env python3
"""Run unittest without inherited Git overrides that can redirect fixtures."""

from __future__ import annotations

import os
import runpy
import sys


def main() -> None:
    # This process is already dedicated to the test run. Scrub Git overrides
    # before loading unittest or any test module, including for spawned children.
    for key in tuple(os.environ):
        if key.startswith("GIT_"):
            del os.environ[key]
    os.environ.update(
        {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_EDITOR": "true",
            "GIT_PAGER": "cat",
        }
    )
    # Match `python -m unittest` import resolution and CLI semantics without
    # launching a second interpreter. Respect -P, -I and PYTHONSAFEPATH.
    if not sys.flags.safe_path:
        sys.path[0] = os.getcwd()
    runpy.run_module("unittest", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
