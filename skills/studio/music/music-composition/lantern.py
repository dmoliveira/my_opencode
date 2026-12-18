# /// script
# requires-python = ">=3.11"
# dependencies = ["mido==1.3.3"]
# ///
"""Lantern Tide: an editable eight-bar orchestral loop in D minor."""

import argparse
from pathlib import Path

from mido import Message, MetaMessage, MidiFile, bpm2tempo

PPQ = 480
# Bass, two inner voices, three notes for the harp. Middle C = 60.
HARMONY = [
    (38, (53, 60), (57, 64, 65)),  # Dm9
    (34, (53, 62), (53, 57, 62)),  # Bbmaj7
    (33, (52, 60), (53, 60, 64)),  # Fmaj7/A
    (36, (52, 55), (55, 62, 64)),  # Cadd9
    (31, (53, 58), (55, 62, 69)),  # Gm9
    (34, (50, 57), (53, 62, 65)),  # Bbmaj7
    (36, (52, 55), (55, 60, 62)),  # Cadd9
    (33, (49, 55), (52, 58, 61)),  # A7b9 leads back to D
]
BEATS = 4 * len(HARMONY)

# Each event is (start in quarter notes, duration, MIDI pitch, velocity).
# Leave a breath after the first question; the second reaches higher.
FLUTE = [
    (0.50, .43, 69, 67), (1, .75, 74, 79), (1.82, .19, 76, 70), (2, 1.42, 77, 85),
    (4.02, .83, 76, 68), (5, .58, 74, 72), (5.73, .24, 72, 58), (6, 1.17, 69, 64),
    (8.50, .45, 72, 63), (9, 1.25, 76, 73), (10.5, .47, 77, 77), (11, .82, 76, 70),
    (12, 1.68, 74, 65), (13.75, .84, 67, 56),
    (16.50, .43, 70, 73), (17, .74, 74, 78), (17.82, .19, 77, 76), (18, 1.37, 81, 88),
    (19.5, .43, 79, 75), (20, 1.29, 77, 80), (21.5, .43, 74, 72), (22, 1.19, 69, 63),
    (24.01, .73, 67, 61), (24.8, .2, 69, 66), (25, 1.33, 72, 74), (26.5, 1.28, 74, 70),
    (28.02, 1.38, 76, 73), (29.5, .45, 74, 66), (30, 1.16, 73, 59),
]
HORN = [(6.5, 1.32, 53, 60), (8, 2.8, 57, 69), (12, 1.6, 55, 62), (14, 1.7, 52, 56),
        (20, 1.9, 62, 64), (22, 1.7, 65, 73), (24, 2.8, 64, 69), (28, 2.7, 61, 56)]


def part(score, name, channel, program, volume, pan, notes, expression=()):
    """Write absolute beats as MIDI deltas. Programs and channels are zero-based."""
    track = score.add_track(name)
    track.append(Message("program_change", channel=channel, program=program))
    events = []
    controls = [(0, 7, volume), (0, 10, pan)]
    controls.extend((beat, 11, value) for beat, value in expression)
    for beat, cc, value in controls:
        events.append((round(beat * PPQ), 0, Message("control_change", channel=channel, control=cc, value=value)))
    for start, length, key, velocity in notes:
        on, off = round(start * PPQ), round((start + length) * PPQ)
        if not 0 <= on < off <= BEATS * PPQ or not velocity:
            raise ValueError(f"{name}: check beat {start}, length {length} and velocity {velocity}")
        events.append((on, 2, Message("note_on", channel=channel, note=key, velocity=velocity)))
        events.append((off, 1, Message("note_off", channel=channel, note=key, velocity=0)))
    previous = 0
    for tick, _, event in sorted(events, key=lambda row: row[:2]):  # releases before retriggers
        track.append(event.copy(time=tick - previous))
        previous = tick
    track.append(MetaMessage("end_of_track", time=BEATS * PPQ - previous))


def compose(bpm=96):
    score = MidiFile(type=1, ticks_per_beat=PPQ)
    conductor = score.add_track("Lantern Tide")
    conductor.append(MetaMessage("set_tempo", tempo=bpm2tempo(bpm)))
    conductor.append(MetaMessage("time_signature", numerator=4, denominator=4))
    conductor.append(MetaMessage("key_signature", key="Dm"))
    conductor.append(MetaMessage("end_of_track", time=BEATS * PPQ))
    cello, strings, harp, swells = [], [], [], []
    for bar, (bass, inner, arpeggio) in enumerate(HARMONY):
        t = bar * 4
        lift = (0, -3, 2, -6, 6, 3, 0, -7)[bar]
        cello.extend([(t, 2.85, bass, 71 + lift), (t + 3.02, .71, bass + 12, 53 + lift)])
        strings.extend((t + .02, 3.89, pitch, 61 + lift) for pitch in inner)
        # Shape a bow over each bar, independent of note attacks.
        for step in range(16):
            swells.append((t + step / 4, 75 + 4 * min(step, 16 - step)))
        a, b, c = arpeggio
        for offset, note, velocity in [(0, a, 75), (.52, b, 58), (1, c, 69), (1.53, b, 55),
                                       (2.02, a + 12, 71), (2.5, c, 59), (3.51, b, 51)]:
            harp.append((t + offset, .45, note, velocity + lift))
    part(score, "Flute", 0, 73, 93, 57, FLUTE)
    # The compact TimGM harp is already panned left in the bank.
    part(score, "Concert harp", 1, 46, 88, 66, harp)
    part(score, "Cello", 2, 42, 85, 74, cello)
    part(score, "Bowed strings", 3, 48, 88, 48, strings, swells)
    part(score, "French horn", 4, 60, 80, 85, HORN)
    return score


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bpm", type=int, default=96)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not 30 <= args.bpm <= 240 or args.out.suffix.lower() != ".mid":
        parser.error("use 30–240 BPM and a new .mid path")
    try:
        score = compose(args.bpm)
        with args.out.open("xb") as stream:
            score.save(file=stream)
        print(f"{args.out}: {len(score.tracks)-1} parts, {BEATS} beats, {score.length:.3f} seconds")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
