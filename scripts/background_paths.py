"""Select the background store without loading the worker or lease machinery."""

import os
from pathlib import Path


def background_root() -> Path:
    # Keep the final component intact for the store lock's symlink check.
    return Path(
        os.environ.get("MY_OPENCODE_BG_DIR", "~/.config/opencode/my_opencode/bg")
    ).expanduser().absolute()


def worker_environment() -> dict[str, str]:
    """Keep a relative store anchored when a worker or gate changes cwd."""
    env = os.environ.copy()
    if "MY_OPENCODE_BG_DIR" in env:
        env["MY_OPENCODE_BG_DIR"] = str(background_root())
    return env
