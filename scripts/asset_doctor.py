"""Inspect local music dependencies without installing packages or producing audio."""

import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/studio/music/music-rendering"))
import soundfonts


def music_status():
    override = os.environ.get("SOUNDFONT") or os.environ.get("SOUNDFONT_PATH")
    try:
        bank = soundfonts.select()
        selected = "override" if override else bank.name
    except (OSError, ValueError, RuntimeError):
        selected = "invalid-override" if override else None
    search = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    return {
        "uv": bool(shutil.which("uv", path=search)), "ffmpeg": bool(shutil.which("ffmpeg", path=search)),
        "python_modules": {name: importlib.util.find_spec(name) is not None for name in ("mido", "numpy", "scipy")},
        "fluidsynth_library": bool(soundfonts.library()),
        "gm_banks": [path.name for path in soundfonts.banks()],
        "selected": selected,
        "render": "not-tested",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = music_status()
    print(json.dumps({"local_music": result}, indent=2) if args.json else f"local_music: {json.dumps(result)}")
