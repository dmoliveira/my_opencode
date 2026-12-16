"""Layer local asset WAVs on a sample-aligned timeline."""

import array
import io
import struct
import sys
import wave

from runtime import AssetError, artifact, project_file

# Fixed-point gains keep half-sample rounding independent of track order.
# 16 full-scale tracks at gain 4 still fit comfortably in signed 64 bits.
UNITY = 10**9


def read_clip(path, rate, limit):
    # Allow room for extra RIFF chunks, e.g. the padded header from macOS say.
    with project_file(path) as (directory, name):
        data = artifact(name, directory=directory, limit=limit * 2 + 65536)
    with wave.open(io.BytesIO(data), "rb") as wav:
        if (wav.getframerate(), wav.getsampwidth(), wav.getnchannels()) != (rate, 2, 1):
            raise AssetError(f"Expected a {rate} Hz mono 16-bit PCM WAV.")
        frames = wav.getnframes()
        if not 0 < frames <= limit:
            raise AssetError("Expected a nonempty WAV of at most 120 seconds.")
        pcm = wav.readframes(frames)
        if len(pcm) != frames * 2:
            raise AssetError("Incomplete WAV.")
    samples = array.array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    return samples


def mix(tracks, rate):
    if not isinstance(tracks, list) or not 1 <= len(tracks) <= 16:
        raise AssetError("Use 1–16 WAV tracks.")
    limit = 120 * rate
    budget = 240 * rate
    clips = {}
    layers = []
    length = 0
    for index, track in enumerate(tracks, 1):
        path = track.get("path") if isinstance(track, dict) else None
        if not isinstance(path, str) or not path.endswith(".wav"):
            raise AssetError(f"Track {index}: use a relative .wav path.")
        at, gain = track.get("at", 0), track.get("gain", 1)
        if type(at) not in (int, float) or not 0 <= at < 120:
            raise AssetError(f"Track {index}: start at 0 to under 120 seconds.")
        if type(gain) not in (int, float) or not 0 <= gain <= 4:
            raise AssetError(f"Track {index}: use gain 0–4.")
        # One bounded snapshot per source, even for a repeated cue.
        if path not in clips:
            try:
                clips[path] = read_clip(path, rate, limit)
            except AssetError as error:
                raise AssetError(f"Track {index}: {error}") from error
            except (EOFError, OSError, RuntimeError, struct.error, wave.Error) as error:
                raise AssetError(f"Track {index}: cannot read a valid WAV.") from error
        samples = clips[path]
        start = round(at * rate)
        end = start + len(samples)
        budget -= len(samples)
        if end > limit or budget < 0:
            raise AssetError("Mix up to 120 seconds of output and 240 seconds of combined inputs.")
        length = max(length, end)
        layers.append((samples, start, round(gain * UNITY)))

    timeline = array.array("q", [0]) * length
    for samples, start, gain in layers:
        for i, sample in enumerate(samples, start):
            timeline[i] += sample * gain

    # Apply a single attenuation only on overflow. Hard clipping or scaling
    # each track independently would alter the requested balance.
    divisor = max(UNITY, max(timeline) / 32767, min(timeline) / -32768)
    return array.array("h", (round(sample / divisor) for sample in timeline))
