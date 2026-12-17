"""Report the environment at the first config read in a disposable selftest process."""

import json
import os
import sys
import tempfile
from pathlib import Path

import selftest


def before_config(path: Path) -> None:
    print(json.dumps({
        "values": {name: os.environ.get(name) for name in sys.argv[1:]},
        "tempfile_dir": tempfile.gettempdir(),
        "xdg_runtime_exists": Path(os.environ["XDG_RUNTIME_DIR"]).is_dir(),
    }))
    raise SystemExit(0)


def unexpected_child(*args, **kwargs) -> None:
    raise AssertionError("selftest started a child before the environment probe")


if __name__ == "__main__":
    selftest.subprocess.Popen = unexpected_child
    selftest.load_json_file = before_config
    selftest.main()
    raise AssertionError("selftest never reached configuration")
