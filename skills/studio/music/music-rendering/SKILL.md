---
name: Music Rendering
description: Render MIDI with sampled instruments and FluidSynth, choose a SoundFont or orchestral library, and master stereo WAV soundtracks with reverb and loop checks.
---

## Choose instruments

For new music start with `@music-composition`. Check the installed tools:

```sh
python3 -I -B ~/.config/opencode/lean-v2/scripts/asset_doctor.py --json
```

Read `local_music`. `uv` can supply Mido, NumPy and SciPy in an isolated
script environment even when the doctor's Python lacks them. MIDI rendering
uses the local FluidSynth 2 library via `ctypes`. Use an available bank
that fits the brief. If a specific library is missing, say so before
substituting it. Keep the editable MIDI for a later pass.

| Sound | Route |
| --- | --- |
| Compact, retro orchestra | TimGM6mb.sf2, about 6 MB. Good for fast sketches and vintage game scores. |
| Fuller General MIDI | FluidR3_GM.sf2. Compare the lead, strings and percussion at matched levels. |
| Exposed chamber parts | VSCO 2 Community Edition. Load the SFZ edition in an SFZ player such as sfizz. |
| Cinematic indie score | Sonatina Symphonic Orchestra in an SFZ player. Assign sustain, short and pizzicato patches separately. |
| Cinematic orchestra | BBC Symphony Orchestra Discover in its Spitfire plug-in and a compatible host. |
| Detailed film or game score | BBC Symphony Orchestra Professional with the licensed plug-in. Choose articulations, seating and mic balance deliberately. |

Only feed actual GM `.sf2` or supported `.sf3` banks to FluidSynth. For
SFZ or plug-ins, import the named MIDI tracks and tempo map in a DAW, map
each articulation and controller, and remove unwanted GM program changes.
Check attack offsets and room sound before adding effects. Bounce a stereo
44.1/48 kHz WAV. For loops, play several cycles and export a single middle
cycle exactly on the beat grid, with the prior cycle's releases audible.

## Render and check

Use `soundtrack.py` beside this skill. From a project, choose a new file:

```sh
uv run --no-config ~/.config/opencode/lean-v2/skills/studio/music/music-rendering/soundtrack.py \
  cue.mid --loop --out cue.wav
```

- Add `--soundfont /absolute/path/to/bank.sf2` for a particular bank.
  Otherwise the helper checks `SOUNDFONT`, `SOUNDFONT_PATH`, then known GM
  files. Use `bounce.wav` instead of `cue.mid` for an external sampler.
- Balance the arrangement dry (`--wet 0`) before using convolution. Start
  with the default `--wet 0.16` for dry samples. Reduce it for recorded
  rooms. Omit `--loop` for a one-shot with its release and reverb tail.
- Check the receipt against the expected frame count, sample rate, stereo
  channels, peak, RMS and clipped samples. Compare `seam_step` to `p999_step`
  (the 99.9th percentile of ordinary sample changes). A large jump warrants
  checking the cut and the instrument releases. Keep the bar length fixed.
- Audition at least three passes in the intended player, including the
  transition back to beat one, then check in mono and under dialogue or SFX.
  Distinguish measurements from listening. For game integration also check
  unlock, mute and restart with `@game-playtest`.

Keep the stereo master. `assets.mix` takes a separate 22,050 Hz mono PCM16
copy; see `docs/asset-tools.md` under **Sampled music** for conversion.
