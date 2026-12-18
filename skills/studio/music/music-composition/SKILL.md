---
name: Music Composition
description: Compose an original theme, arrange orchestral or game music, and sequence expressive MIDI parts for a song, cue or seamless loop.
---

## Write for the scene

Identify the listener's action, emotional turn, duration, playback context and
what must stay audible above the music. Choose the pulse, meter, tonal center
and ensemble. For a quick chime or chip phrase, `assets.sound` may be enough.
Use editable MIDI for sampled instruments, dynamics, stems or longer cues.

- Sing the contour in words first: for example, a rising fourth, two short
  steps up and a long answer down. Write an original two-bar motif. Vary
  the answer through rhythm, register or harmony before adding new material.
- Set the bass and cadence under the tune. Move inner voices by common tones
  or small steps, leave space between low notes and give the countermelody
  the gaps in the lead. Check ranges, breaths, bow changes and hand spans.
- Give each part a job. Try harp for pulse, cello for direction, strings
  for color, flute for the question and horn for the reply. Introduce or
  withdraw a part at a phrase boundary. Leave room for dialogue and effects.
- Shape velocity by accent and articulation. Use expression (CC11) for a
  sustained swell, pan (CC10) for seating and CC7 for balance. Check the
  patch before using CC1: many orchestral libraries use it for dynamics;
  General MIDI often uses it for vibrato. Offset responses by a few ticks
  deliberately. Keep the downbeat fixed and any randomness repeatable.

## Sequence and deliver

Read `lantern.py` beside this skill for a complete five-part example. Copy
it to a **new** project file and change the music for the brief. `part()`
takes `(start beat, length in beats, MIDI key, velocity)` events. Middle C
is 60. Programs and channels start at zero; reserve channel index 9 for drums.
Give each part its own named track and channel, even when sharing a patch.

```sh
cp -n ~/.config/opencode/lean-v2/skills/studio/music/music-composition/lantern.py cue.py
uv run --no-config cue.py --bpm 96 --out cue.mid
```

In 4/4, `bars × 4 × 60 / BPM` gives seconds. Set the end-of-track tick to
the full period, including the rest after the final note. For adaptive
music, give all layers the same tempo map, first tick and end tick. Write
an intro and ending separately. Test the last chord into the first and
listen for a repeated pickup, dead air or a distracting fill.

Keep the source and type 1 MIDI. For playable audio use `@music-rendering`
and name the actual library, tempo, length and loop points in the handoff.
