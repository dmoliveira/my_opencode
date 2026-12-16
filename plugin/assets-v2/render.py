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
import stat
import struct
import subprocess
import sys
import tempfile
import wave
from contextlib import contextmanager

RATE = 22050
MAX_BYTES = 32 * 1024 * 1024
SUFFIX = {"image": ".png", "sound": ".wav", "speech": ".wav", "json": ".json"}


class AssetError(Exception):
    pass


@contextmanager
def destination(path: str, kind: str):
    parts = path.split("/")
    if (not path.endswith(SUFFIX[kind]) or len(path) > 512
            or not all(re.fullmatch(r"[\w-][\w. -]*", p, re.ASCII) for p in parts)):
        raise AssetError(f"Use a new project-relative {SUFFIX[kind]} path.")
    if kind == "json" and not {"assets", "data"}.intersection(parts[:-1]):
        raise AssetError("Write JSON under an assets/ or data/ directory.")

    # Walk once, relative to open directory descriptors. Never follow links
    # or reopen a path supplied by the model after waiting for a provider.
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(".", flags)
    name = parts[-1]
    stage = f".{name}.asset-part"
    try:
        for component in parts[:-1]:
            try:
                os.mkdir(component, dir_fd=directory)
            except FileExistsError:
                pass
            child = os.open(component, flags, dir_fd=directory)
            os.close(directory)
            directory = child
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
    finally:
        os.close(directory)


def stop(child):
    # codex-image starts `codex exec` in its own process group. Both belong
    # to the new session below, so killing only the CLI would orphan Codex.
    try:
        os.killpg(child.pid, signal.SIGSTOP)
        groups = subprocess.check_output(["/bin/ps", "-axo", "pgid="], timeout=2)
        for group in set(map(int, groups.split())) - {child.pid, 0}:
            try:
                if os.getsid(group) == child.pid:
                    os.killpg(group, signal.SIGKILL)
            except (PermissionError, ProcessLookupError):
                pass
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=3)


def run(args, cwd, timeout):
    with tempfile.TemporaryFile() as log:
        child = subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=log,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            code = child.wait(timeout=timeout)
        except BaseException:
            stop(child)
            raise
        log.seek(0)
        return code, log.read(65536)


def artifact(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise AssetError("Expected a regular asset file.")
        data = file.read(MAX_BYTES + 1)
        if not 0 < len(data) <= MAX_BYTES:
            raise AssetError("Empty or oversized asset.")
        return data


def image(request, work):
    prompt = request["prompt"]
    size = request.get("size", "auto")
    if not prompt.strip() or len(prompt) > 32000 or not re.fullmatch(r"auto|\d{1,4}x\d{1,4}", size):
        raise AssetError("Expected an image prompt and optional WxH size.")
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
    # The CLI decodes the PNG. Verify the actual staged container and dimensions
    # rather than treating the requested size hint as the result.
    data = artifact(work / "asset.png")
    if not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") or not data.endswith(b"IEND\xaeB`\x82"):
        raise AssetError("Missing PNG output.")
    width, height = struct.unpack_from(">II", data, 16)
    return data, {"width": width, "height": height}


def speech(request, work):
    text = request["text"]
    if not text.strip() or len(text) > 4000 or "[[" in text:
        raise AssetError("Use 1–4000 characters of plain speech text.")
    (work / "text").write_text(text, encoding="utf-8")
    code, _ = run(["/usr/bin/say", "-o", "asset.wav", "--file-format=WAVE",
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


def sound(request):
    bpm, tone = request.get("bpm", 120), request.get("tone", "bell")
    notes = request["notes"].split()
    if not 30 <= bpm <= 300 or not 1 <= len(notes) <= 512:
        raise AssetError("Use 30–300 bpm and 1–512 notes.")
    samples = array.array("h")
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
        steps = [] if chord == "-" else [math.tau * frequency(n) / RATE for n in chord.split("+")]
        for i in range(length):
            # Short attack/release keeps adjacent notes and loop boundaries click-free.
            envelope = min(1, i / 100, (length - 1 - i) / 300)
            value = sum(math.sin(step * i) for step in steps) / max(1, len(steps))
            if tone == "bell":
                value *= math.exp(-3 * i / RATE)
            elif tone == "pluck":
                value *= math.exp(-9 * i / RATE)
            elif tone == "chip":
                value = math.tanh(5 * value)
            samples.append(round(24000 * envelope * value))
    if sys.byteorder != "little":
        samples.byteswap()
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", ""))
        wav.writeframes(samples.tobytes())
    return buffer.getvalue()


def render(kind, request):
    with destination(request["path"], kind) as output, tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        if kind == "image":
            data, metadata = image(request, work)
        elif kind == "json":
            data = (json.dumps(request["data"], separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n").encode()
            metadata = {}
        else:
            data = speech(request, work) if kind == "speech" else sound(request)
            with wave.open(io.BytesIO(data), "rb") as wav:
                if not wav.getnframes() or wav.getframerate() != RATE or wav.getsampwidth() != 2:
                    raise AssetError("Invalid WAV.")
                metadata = {"seconds": round(wav.getnframes() / RATE, 3)}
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
