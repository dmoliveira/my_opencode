# /// script
# requires-python = ">=3.11"
# dependencies = ["mido==1.3.3", "numpy>=1.26,<3", "scipy>=1.12,<2"]
# ///
"""Render General MIDI or master a stereo WAV bounce into a new 16-bit WAV."""

import argparse
import json
import os
from pathlib import Path
import sys

import numpy as np
from scipy import signal
from scipy.io import wavfile

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import soundfonts
import synth


def bounce(path):
    rate, samples = wavfile.read(path)
    if rate not in (44100, 48000) or samples.ndim != 2 or samples.shape[1] != 2:
        raise ValueError("supply a 44.1 or 48 kHz stereo WAV")
    if not rate // 10 <= len(samples) <= synth.MAX_SECONDS * rate:
        raise ValueError(f"use a bounce between 0.1 and {synth.MAX_SECONDS} seconds")
    if samples.dtype.kind == "i":
        return rate, samples.astype(np.float32) / float(-np.iinfo(samples.dtype).min)
    if samples.dtype.kind == "f":
        return rate, samples.astype(np.float32)
    raise ValueError("supply signed PCM or floating-point WAV audio")


def room(rate):
    """A synthetic stereo impulse response: pre-delay, early reflections, diffuse decay."""
    rng = np.random.default_rng(37)
    t = np.arange(round(rate * 1.6)) / rate
    noise = rng.standard_normal((len(t), 2))
    response = signal.sosfilt(signal.butter(2, [160, 6500], fs=rate, btype="bandpass", output="sos"),
                              noise, axis=0)
    response *= np.where(t >= .035, np.exp(-4.8 * t), 0)[:, None]
    response /= np.linalg.norm(response, axis=0)
    response[round(.019 * rate), 0] = .47
    response[round(.026 * rate), 1] = .42
    return response.astype(np.float32)


def master(audio, rate, period, wet):
    if not np.isfinite(audio).all() or not 0 <= wet <= 1:
        raise ValueError("expected finite audio and a wet level from 0 to 1")
    if wet:
        tail = signal.oaconvolve(audio, room(rate), axes=0)
        tail *= wet
        tail[:len(audio)] += audio
        audio = tail
    if period:
        # Fold every release and reflection, even when the decay spans several cycles.
        for offset in range(period, len(audio), period):
            chunk = audio[offset:offset + period]
            audio[:len(chunk)] += chunk
        audio = audio[:period]
    audio -= audio.mean(axis=0, dtype=np.float64)
    peak = np.abs(audio).max()
    if not np.isfinite(peak) or peak < 1e-6:
        raise ValueError("silent or invalid render; check the notes, bank and channel assignments")
    # One gain for both channels preserves dynamics and pan. Leave 1.5 dB peak headroom.
    rms = np.sqrt(np.mean(np.square(audio, dtype=np.float64)))
    audio *= min(10 ** (-1.5 / 20) / peak, 10 ** (-18 / 20) / rms)
    rng = np.random.default_rng(81)
    dither = rng.random(audio.shape, dtype=np.float32) - rng.random(audio.shape, dtype=np.float32)
    return np.rint(audio * 32768 + dither).astype(np.int16)


def measure(pcm, rate, loop):
    data = pcm.astype(np.float32) / 32768
    result = {
        "rate": rate, "frames": len(data), "seconds": len(data) / rate, "channels": 2, "bits": 16,
        "peak_dbfs": round(float(20 * np.log10(np.abs(data).max())), 2),
        "rms_dbfs": round(float(10 * np.log10(np.mean(data * data))), 2),
        "clipped_samples": int(np.count_nonzero(np.abs(data) >= 32767 / 32768)), "loop": loop,
    }
    if loop:
        result["seam_step"] = float(np.max(np.abs(data[0] - data[-1])))
        result["p999_step"] = float(np.quantile(np.abs(np.diff(data, axis=0)), .999))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="type 0/1 GM .mid or stereo .wav")
    parser.add_argument("--out", type=Path, required=True, help="new .wav file")
    parser.add_argument("--soundfont", type=Path, help="explicit .sf2 or .sf3 GM bank for MIDI")
    parser.add_argument("--wet", type=float, default=.16, help="convolution return, 0 (dry) to 1")
    parser.add_argument("--loop", action="store_true", help="wrap tails at end of score or exact WAV period")
    args = parser.parse_args()
    if args.out.suffix.lower() != ".wav" or os.path.lexists(args.out):
        parser.error("choose a new .wav output path")
    try:
        source = args.source
        if not source.is_file():
            raise ValueError("supply a local MIDI or WAV file")
        bank = None
        if source.suffix.lower() in (".mid", ".midi") and source.stat().st_size <= 1024 * 1024:
            bank = soundfonts.select(args.soundfont)
            audio, frames = synth.render(source, bank)
            rate = synth.RATE
        elif source.suffix.lower() == ".wav" and source.stat().st_size <= 96 * 1024 * 1024:
            if args.soundfont is not None:
                raise ValueError("--soundfont requires a MIDI score")
            rate, audio = bounce(source)
            frames = len(audio)
        else:
            raise ValueError("use a MIDI file up to 1 MiB or a stereo WAV up to 96 MiB")
        pcm = master(audio, rate, frames if args.loop else None, args.wet)
        report = measure(pcm, rate, args.loop)
        with args.out.open("xb") as stream:
            wavfile.write(stream, rate, pcm)
        print(json.dumps({"out": str(args.out), "soundfont": bank.name if bank else None, **report}))
    except (OSError, ValueError, EOFError, OverflowError) as exc:
        parser.error(str(exc) or "incomplete MIDI or WAV file")


if __name__ == "__main__":
    main()
