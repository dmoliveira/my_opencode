"""Read-only FluidSynth and General MIDI bank discovery for Studio and asset-doctor."""

import os
from pathlib import Path
import sysconfig


def library():
    """Look for the native library without loading code or launching a synth."""
    multiarch = sysconfig.get_config_var("MULTIARCH")
    locations = [Path(s) for s in ("/opt/homebrew/lib", "/usr/local/lib", "/usr/lib", "/usr/lib64", "/lib")]
    if multiarch:
        locations.extend([Path("/usr/lib") / multiarch, Path("/lib") / multiarch])
    for directory in locations:
        for name in ("libfluidsynth.dylib", "libfluidsynth.so.3", "libfluidsynth.so"):
            path = directory / name
            if path.is_file():
                return path
    return None


def is_bank(path):
    try:
        if path.suffix.lower() not in (".sf2", ".sf3") or not path.is_file():
            return False
        with path.open("rb") as stream:
            header = stream.read(12)
        return header[:4] == b"RIFF" and header[8:] == b"sfbk"
    except OSError:
        return False


def banks():
    """Prefer FluidR3 for full arrangements. Never guess a bank from a directory listing."""
    home = Path.home()
    locations = (home / ".local/share/soundfonts", home / "Library/Audio/Sounds/Banks",
                 Path("/Library/Audio/Sounds/Banks"), Path("/opt/homebrew/share/soundfonts"),
                 Path("/usr/local/share/soundfonts"), Path("/usr/share/soundfonts"),
                 Path("/usr/share/sounds/sf2"), Path("/usr/share/sounds/sf3"))
    for name in ("FluidR3_GM.sf2", "TimGM6mb.sf2", "default-GM.sf2", "default-GM.sf3"):
        for folder in locations:
            if is_bank(folder / name):
                yield folder / name
                break


def select(requested=None):
    override = os.environ.get("SOUNDFONT") or os.environ.get("SOUNDFONT_PATH")
    if requested is None and override:
        requested = Path(override).expanduser()
        if not requested.is_absolute():
            raise ValueError("set SOUNDFONT or SOUNDFONT_PATH to an absolute SoundFont filename")
    if requested is not None:
        if not is_bank(requested):
            raise ValueError("expected a readable .sf2 or .sf3 SoundFont; use a sampler for SFZ or plug-ins")
        return requested
    found = next(banks(), None)
    if found is None:
        raise ValueError("supply --soundfont FILE or install a GM bank such as TimGM6mb.sf2")
    return found
