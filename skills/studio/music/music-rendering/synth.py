"""Sequence type 0/1 General MIDI into interleaved stereo via the FluidSynth 2 C API."""

from contextlib import ExitStack
import ctypes as ct
import os

import mido
import numpy as np

import soundfonts

RATE = 48000
MAX_SECONDS = 120


def timeline(path):
    midi = mido.MidiFile(path)
    if midi.type not in (0, 1) or midi.ticks_per_beat <= 0:
        raise ValueError("use synchronous type 0 or 1 MIDI with ticks per quarter note")
    events = []
    elapsed = 0.0
    # Mido merges tracks and applies tempo changes. Round cumulative time, not deltas.
    for msg in midi:
        elapsed += msg.time
        if elapsed > MAX_SECONDS + 1e-7:
            raise ValueError(f"score exceeds {MAX_SECONDS} seconds")
        if msg.is_meta:
            continue  # end-of-track deltas still count toward the period
        if msg.type not in ("program_change", "control_change", "pitchwheel", "note_on", "note_off"):
            raise ValueError(f"unsupported GM event: {msg.type}")
        if msg.type == "control_change" and msg.control in (0, 32) and msg.value:
            raise ValueError("use GM bank 0 with drums on channel 10")
        events.append((round(elapsed * RATE), msg))
    frames = round(elapsed * RATE)
    if frames < RATE // 10 or not any(m.type == "note_on" and m.velocity for _, m in events):
        raise ValueError("expected at least one note and 0.1 seconds of music")
    return frames, events


def render(path, bank):
    frames, events = timeline(path)
    library = soundfonts.library()
    if library is None:
        raise ValueError("install FluidSynth 2 (macOS: brew install fluid-synth; Debian: libfluidsynth3)")
    lib = ct.CDLL(str(library))
    ptr, integer, string = ct.c_void_p, ct.c_int, ct.c_char_p

    def bind(name, result, *args):
        func = getattr(lib, name)
        func.restype, func.argtypes = result, args
        return func

    def check(status, action):
        if status < 0:
            raise ValueError(f"FluidSynth failed to {action}")

    with ExitStack() as cleanup:
        settings = bind("new_fluid_settings", ptr)()
        if not settings:
            raise ValueError("could not allocate FluidSynth settings")
        cleanup.callback(bind("delete_fluid_settings", None, ptr), settings)
        setnum = bind("fluid_settings_setnum", integer, ptr, string, ct.c_double)
        setint = bind("fluid_settings_setint", integer, ptr, string, integer)
        check(setnum(settings, b"synth.sample-rate", RATE), "set sample rate")
        for option in (b"synth.reverb.active", b"synth.chorus.active"):
            check(setint(settings, option, 0), "disable built-in effects")
        synth = bind("new_fluid_synth", ptr, ptr)(settings)
        if not synth:
            raise ValueError("could not allocate FluidSynth")
        cleanup.callback(bind("delete_fluid_synth", None, ptr), synth)
        load = bind("fluid_synth_sfload", integer, ptr, string, integer)
        sfid = load(synth, os.fsencode(bank), 0)
        check(sfid, "load the requested SoundFont")
        select = bind("fluid_synth_program_select", integer, ptr, integer, integer, integer, integer)
        cc = bind("fluid_synth_cc", integer, ptr, integer, integer, integer)
        bend = bind("fluid_synth_pitch_bend", integer, ptr, integer, integer)
        start = bind("fluid_synth_noteon", integer, ptr, integer, integer, integer)
        stop = bind("fluid_synth_noteoff", integer, ptr, integer, integer)
        write = bind("fluid_synth_write_float", integer, ptr, integer, ptr, integer, integer, ptr, integer, integer)

        # Capture releases beyond the authored boundary for the master to wrap or keep.
        audio = np.empty((frames + 3 * RATE, 2), dtype=np.float32)
        address = audio.ctypes.data
        cursor = 0

        def advance(end):
            nonlocal cursor
            if end > cursor:
                check(write(synth, end - cursor, address, 2 * cursor, 2, address, 2 * cursor + 1, 2),
                      "render stereo audio")
                cursor = end

        channels = set()
        for frame, msg in events:
            advance(frame)
            ch = msg.channel
            if ch not in channels or msg.type == "program_change":
                program = getattr(msg, "program", 0)
                check(select(synth, ch, sfid, 128 if ch == 9 else 0, program),
                      f"select program {program} on channel {ch + 1}")
                channels.add(ch)
            if msg.type == "control_change":
                check(cc(synth, ch, msg.control, msg.value), "apply controller")
            elif msg.type == "pitchwheel":
                check(bend(synth, ch, msg.pitch + 8192), "apply pitch bend")
            elif msg.type == "note_on" and msg.velocity:
                check(start(synth, ch, msg.note, msg.velocity), "start note")
            elif msg.type in ("note_off", "note_on"):
                stop(synth, ch, msg.note)  # a short sample may have finished already
        advance(frames)
        for ch in channels:
            cc(synth, ch, 64, 0)
            cc(synth, ch, 123, 0)
        advance(len(audio))
    audio[-RATE // 20:] *= np.linspace(1, 0, RATE // 20, dtype=np.float32)[:, None]
    return audio, frames
