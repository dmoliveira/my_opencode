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
    previous_end = 0
    can_copy = True
    for index, track in enumerate(tracks, 1):
        path = track.get("path") if isinstance(track, dict) else None
        if not isinstance(path, str) or not path.endswith(".wav"):
            raise AssetError(f"Track {index}: use a relative .wav path.")
        relative = "after" in track
        if relative and index == 1:
            raise AssetError("Track 1: after requires a previous track.")
        if relative and "at" in track:
            raise AssetError(f"Track {index}: choose either at or after.")
        offset = track["after"] if relative else track.get("at", 0)
        if type(offset) not in (int, float) or not 0 <= offset < 120:
            raise AssetError(f"Track {index}: use 0 to under 120 seconds for at or after.")
        gain, repeat = track.get("gain", 1), track.get("repeat", 1)
        if type(gain) not in (int, float) or not 0 <= gain <= 4:
            raise AssetError(f"Track {index}: use gain 0–4.")
        if type(repeat) is not int or repeat < 1:
            raise AssetError(f"Track {index}: repeat must be a positive integer (total plays).")
        # One bounded snapshot per source, even for a repeated cue.
        if path not in clips:
            try:
                clips[path] = read_clip(path, rate, limit)
            except AssetError as error:
                raise AssetError(f"Track {index}: {error}") from error
            except (EOFError, OSError, RuntimeError, struct.error, wave.Error) as error:
                raise AssetError(f"Track {index}: cannot read a valid WAV.") from error
        samples = clips[path]
        # Resolve in input order, before sorting layers for mixing. A long
        # background track must not move a cue chained to the narration.
        start = (previous_end if relative else 0) + round(offset * rate)
        frames = len(samples) * repeat
        end = start + frames
        budget -= frames
        if end > limit or budget < 0:
            raise AssetError("Mix up to 120 seconds of output and 240 seconds of combined inputs.")
        can_copy = can_copy and gain == 1 and start >= previous_end
        previous_end = end
        length = max(length, end)
        layers.append((samples, start, round(gain * UNITY), repeat))

    # A sequence at unity gain needs only gap silence and the original PCM.
    if can_copy:
        output = array.array("h")
        for samples, start, _, repeat in layers:
            if start > len(output):
                output.extend(array.array("h", [0]) * (start - len(output)))
            block = samples if repeat == 1 else samples * repeat
            if len(layers) == 1 and not start:
                return block
            output.extend(block)
        return output

    # Scale the track with the most repeated frames once and copy it into
    # the empty timeline. Add the other layers without modifying the cache.
    layers.sort(key=lambda layer: len(layer[0]) * (layer[3] - 1), reverse=True)
    timeline = array.array("q", [0]) * length
    for index, (samples, start, gain, repeat) in enumerate(layers):
        if index == 0 and repeat > 1:
            block = array.array("q", (sample * gain for sample in samples))
            width = len(block)
            for pos in range(start, start + width * repeat, width):
                timeline[pos:pos+width] = block
            continue
        if repeat > 1:
            samples = samples * repeat
        for i, sample in enumerate(samples, start):
            timeline[i] += sample * gain

    # Apply a single attenuation only on overflow. Hard clipping or scaling
    # each track independently would alter the requested balance.
    divisor = max(UNITY, max(timeline) / 32767, min(timeline) / -32768)
    return array.array("h", (round(sample / divisor) for sample in timeline))
