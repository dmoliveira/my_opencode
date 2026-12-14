"""Process fixtures for gateway status, enable and doctor checks."""

import os
from pathlib import Path


def gateway_pressure_path(root: Path, search_path: str) -> str:
    """Give only the child CLI a fixed process tree, footprints and swap usage."""
    if os.name != "posix":
        return search_path
    directory = root / "gateway-pressure-bin"
    directory.mkdir(mode=0o700)
    # The ps child's parent is the Python sampler. Link it to a synthetic
    # OpenCode session so ancestry, elapsed time and cwd are exercised too.
    programs = {
        "ps": (
            'printf "%s 9100001 0 0 1024 00:01 ?? python\\n" "$PPID"\n'
            "printf '%s\\n' '9100001 1 3 2 524288 01:02:03 ?? /fixture/opencode --continue' "
            "'9100002 1 2 1 262144 00:30 ?? opencode serve' "
            "'9100003 1 4 9 4194304 00:40 ?? unrelated'"
        ),
        "top": "printf '%s\\n' '9100001 opencode 1.5G' '9100002 opencode 256M' '9100003 unrelated 12G'",
        "sysctl": "printf 'total = 8G used = 512M free = 7.5G\\n'",
        "lsof": "printf 'p9100001\\nfcwd\\nn/fixture/project\\n'",
    }
    for name, command in programs.items():
        binary = directory / name
        binary.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8")
        binary.chmod(0o700)
    return os.pathsep.join((str(directory), search_path))
