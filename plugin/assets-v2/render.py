"""One isolated asset per invocation. Only a small receipt crosses stdout."""

from __future__ import annotations

import array
import io
import json
import math
import os
from pathlib import Path
import re
import signal
import struct
import sys
import tempfile
import wave
from contextlib import contextmanager

# -I excludes both the working directory and this plugin's bundled modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from runtime import AssetError, artifact, project_file, run

RATE = 22050
SUFFIX = {"image": ".png", "sound": ".wav", "sfx": ".wav", "speech": ".wav", "mix": ".wav", "json": ".json",
          "model": (".glb", ".blend", ".obj", ".stl", ".step", ".3mf", ".png", ".sculta")}


@contextmanager
def destination(path: str, kind: str):
    if not path.endswith(SUFFIX[kind]):
        suffix = "3D asset" if kind == "model" else SUFFIX[kind]
        raise AssetError(f"Use a new project-relative {suffix} path.")
    if kind == "json" and not {"assets", "data"}.intersection(path.split("/")[:-1]):
        raise AssetError("Write JSON under an assets/ or data/ directory.")

    # Keep the same parent open across provider work and publication.
    with project_file(path, create_dirs=True) as (directory, name):
        stage = f".{name}.asset-part"
        try:
            os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise AssetError("Asset already exists. Choose a new path.")
        # Reserve before spending subscription usage, including concurrent calls.
        try:
            fd = os.open(stage, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=directory)
        except FileExistsError:
            raise AssetError("Asset generation already pending. Do not retry.")
        with os.fdopen(fd, "wb") as output:
            def own_stage():
                try:
                    return os.path.samestat(os.fstat(fd), os.stat(stage, dir_fd=directory, follow_symlinks=False))
                except FileNotFoundError:
                    return False

            try:
                yield output
                output.flush()
                if not own_stage():
                    raise AssetError("Asset stage changed.")
                os.link(stage, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
            finally:
                if own_stage():
                    os.unlink(stage, dir_fd=directory)


def valid_image_size(size):
    # Match codex-image's request limits. The returned PNG can differ from
    # this best-effort hint and has its own validation before publication.
    if size == "auto":
        return True
    if not isinstance(size, str) or not re.fullmatch(r"[0-9]{1,4}x[0-9]{1,4}", size):
        return False
    width, height = map(int, size.split("x"))
    return (width % 16 == height % 16 == 0 and max(width, height) <= 3840
            and max(width, height) <= 3 * min(width, height) and 655360 <= width * height <= 8294400)


def image(request, work):
    from asset_png import checked_png

    prompt = request["prompt"]
    size = request.get("size", "auto")
    if not prompt.strip() or len(prompt) > 32000:
        raise AssetError("Use 1–32000 characters for the image prompt.")
    if not valid_image_size(size):
        raise AssetError("Invalid size. Codex not called. Use auto or WxH, e.g. 1024x1024, 2048x1152 or 1024x1536.")
    (work / "prompt").write_text(prompt, encoding="utf-8")
    code, raw = run([os.environ["CODEX_IMAGE_PATH"], "generate", "--provider", "codex",
                     "--prompt-file", "prompt", "--size", size, "--output-dir", ".", "--name", "asset",
                     "--timeout-seconds", "300", "--json"], work, 310)
    try:
        report = json.loads(raw)
    except ValueError:
        raise AssetError("Unreadable codex-image report.")
    if code or report.get("ok") is not True:
        error = report.get("error", {}).get("code", "")
        label = error if re.fullmatch("[a-z0-9_]{1,64}", error) else "generation_failed"
        raise AssetError(f"codex-image: {label} (exit {code}).")
    operation = report["request"]
    if (report["schema_version"] not in (2, 3, 4) or report["status"] != "success"
            or report["exit_code"] != 0 or operation["provider"] != "codex"
            or operation["attempted"] is not True or operation["image_count"] != 1
            or report["outputs"] not in (["./asset.png"], ["asset.png"], [str(work / "asset.png")])):
        raise AssetError("Unexpected codex-image report.")
    # A successful CLI report can still accompany an incomplete PNG. Keep
    # the provider's actual dimensions and bytes, including provenance.
    data = artifact(work / "asset.png")
    if checked_png(data) is None:
        raise AssetError("Invalid or oversized PNG output.")
    width, height = struct.unpack_from(">II", data, 16)
    return data, {"width": width, "height": height}


def installed_voice(value, work):
    import unicodedata

    # say can exit successfully with a different voice for an unknown name.
    # Resolve only explicit requests against the current system inventory.
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise AssetError("Use an installed macOS voice or locale, e.g. pt-BR.")
    inventory = os.environ.pop("ASSET_SAY_VOICES", None)
    if inventory is None:
        code, raw = run(["/usr/bin/say", "-v", "?"], work, 10)
        if code:
            raise AssetError("Cannot list installed macOS voices.")
        inventory = raw.decode("utf-8")
    desired = unicodedata.normalize("NFC", value.strip()).casefold()
    locale = desired.replace("-", "_")
    matches = []
    for row in inventory.splitlines():
        columns = row.partition("#")[0].rsplit(None, 1)
        if len(columns) != 2:
            continue
        name, tag = columns
        name = name.strip()
        if not name or name.startswith("-") or name == "?":
            continue
        if unicodedata.normalize("NFC", name).casefold() == desired:
            return name
        if tag.casefold().replace("-", "_") == locale:
            matches.append(name)
    if not matches:
        raise AssetError("Voice unavailable. Use an installed name, a locale such as en-US, or omit voice.")
    # Prefer the standard narrator over localized character voices. US
    # English also includes novelty voices that sort before Samantha.
    return min(matches, key=lambda name: (name != "Samantha", "(" in name))


def speech(request, work):
    text = request["text"]
    if not text.strip() or len(text) > 4000 or "[[" in text or "\0" in text:
        raise AssetError("Use 1–4000 characters of plain speech text.")
    args = ["/usr/bin/say"]
    if "wpm" in request:
        rate = request["wpm"]
        if type(rate) is not int or not 80 <= rate <= 350:
            raise AssetError("Use 80–350 words per minute.")
        args.extend(["-r", str(rate)])
    if "voice" in request:
        args.extend(["-v", installed_voice(request["voice"], work)])
    (work / "text").write_text(text, encoding="utf-8")
    code, _ = run([*args, "-o", "asset.wav", "--file-format=WAVE",
                   f"--data-format=LEI16@{RATE}", "-f", "text"], work, 60)
    if code:
        raise AssetError("macOS speech unavailable.")
    return artifact(work / "asset.wav")


def frequency(note):
    match = re.fullmatch(r"([A-G])([#b]?)([1-7])", note)
    if not match:
        raise AssetError("Use notes C1–B7, e.g. C4+Eb4:2 - G#5.")
    key, accidental, octave = match.groups()
    step = "C D EF G A B".index(key) + {"b": -1, "": 0, "#": 1}[accidental]
    return 440 * 2 ** ((int(octave) - 4) + (step - 9) / 12)


def music(request):
    bpm, tone = request.get("bpm", 120), request.get("tone", "bell")
    if tone not in ("bell", "sine", "chip", "pluck"):
        raise AssetError("Use tone: bell, sine, chip, pluck.")
    notes = request["notes"].split()
    if not 30 <= bpm <= 300 or not 1 <= len(notes) <= 512:
        raise AssetError("Use 30–300 bpm and 1–512 notes.")
    samples = array.array("h")
    offsets = {}
    elapsed_beats = 0.0
    for token in notes:
        chord, separator, beats = token.partition(":")
        if separator and not re.fullmatch(r"\d{1,3}(?:\.\d{1,3})?", beats):
            raise AssetError("Expected a beat count, e.g. C4:0.5.")
        # Round positions, not individual notes: two eighth notes at 120 bpm
        # span exactly 11025 samples, even though each is 5512.5 samples.
        elapsed_beats += float(beats or 1)
        length = round(elapsed_beats * 60 * RATE / bpm) - len(samples)
        if length < 100 or len(samples) + length > 30 * RATE or chord.count("+") > 5:
            raise AssetError("Use up to 30s, 6 notes per chord, and at least 5ms per event.")
        if chord == "-":
            samples.extend(array.array("h", [0]) * length)
            continue
        # Each event resets phase and envelope. Reuse its position in this
        # clip only when the rounded length (including release) matches.
        previous = offsets.get((chord, length))
        if previous is not None:
            samples.extend(samples[previous:previous + length])
            continue
        offsets[chord, length] = len(samples)
        steps = [math.tau * frequency(n) / RATE for n in chord.split("+")]
        for i in range(length):
            # Short attack/release keeps adjacent notes and loop boundaries click-free.
            envelope = min(1, i / 100, (length - 1 - i) / 300)
            value = (math.sin(steps[0] * i) if len(steps) == 1 else
                     sum(math.sin(step * i) for step in steps) / len(steps))
            if tone == "bell":
                value *= math.exp(-3 * i / RATE)
            elif tone == "pluck":
                value *= math.exp(-9 * i / RATE)
            elif tone == "chip":
                value = math.tanh(5 * value)
            samples.append(round(24000 * envelope * value))
    return samples


def sound(kind, request):
    if kind == "mix":
        from mix import mix
        samples = mix(request["tracks"], RATE)
    elif kind == "sfx":
        from sfx import synthesize
        samples = synthesize(request, RATE)
    else:
        samples = music(request)
    if sys.byteorder != "little":
        samples.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())
    return buffer.getvalue()


def run_provider(provider, request):
    with tempfile.TemporaryDirectory() as tmp:
        return provider(request, Path(tmp).resolve())


def render(kind, request):
    with destination(request["path"], kind) as output:
        if kind == "image":
            data, metadata = run_provider(image, request)
        elif kind == "model":
            from model import build
            data, metadata = run_provider(build, request)
        elif kind == "json":
            data = (json.dumps(request["data"], separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()
            metadata = {}
        else:
            data = run_provider(speech, request) if kind == "speech" else sound(kind, request)
            with wave.open(io.BytesIO(data), "rb") as wav:
                frames = wav.getnframes()
                if not frames or wav.getframerate() != RATE or wav.getsampwidth() != 2 or wav.getnchannels() != 1:
                    raise AssetError("Invalid WAV.")
                if kind == "speech":
                    pcm = wav.readframes(frames)
                    if len(pcm) != frames * 2:
                        raise AssetError("Incomplete speech WAV.")
                    # say can succeed with just low-level dither for a script
                    # the selected voice cannot pronounce. Music may be rests.
                    if not any(abs(sample) >= 64 for sample, in struct.iter_unpack("<h", pcm)):
                        raise AssetError("No audible speech. Choose a voice matching the text's language.")
                metadata = {"seconds": round(frames / RATE, 3)}
        output.write(data)
        return {"bytes": len(data), **metadata}


if __name__ == "__main__":
    kind = sys.argv[1]
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        result = render(kind, json.load(sys.stdin))
    except (Exception, KeyboardInterrupt) as error:
        # The provider may have accepted the request even if no receipt arrived.
        message = str(error) if isinstance(error, AssetError) else "Asset failed. Check the path and provider."
        if kind == "image":
            message += " Do not retry automatically."
        result = {"error": message}
    print(json.dumps(result))
