# Project assets in OpenCode V2

Ask in the same message that describes the feature:

> Create a warm library illustration at `public/assets/hero.png` with Codex
> and use it in the header. Make a two-note success chime for the save button.

The optional [server plugin](../plugin/assets-v2/server.ts) registers an
`assets` namespace in [Code Mode](https://opencode.ai/docs/tools/#execute).
Each call waits for one file and returns its project-relative path. The model
can use that string in another tool, link it in code or request a preview.
No image bytes, audio samples, CLI logs or extra agent instructions travel
back in the receipt.

## Enable

Use OpenCode V2 (tested on 2.5.1), macOS or Linux and `python3` on the
server's PATH. The renderer uses the Python standard library. No npm install,
MCP service or build is required to load the plugin.

For images, install the sibling Rust CLI if needed. From this repo:

```sh
cargo install --locked --path ../ai-image-codex
codex-image doctor --json
```

Use the same Codex login as the `codex` CLI. `doctor` checks local setup;
only an actual generation can establish account access. The plugin looks for
`codex-image` on PATH and in `~/.cargo/bin`, and `codex` on PATH. The server
environment can set `CODEX_IMAGE_PATH` and `CODEX_CLI_PATH` to absolute paths.

For 3D, install either or both free local engines:

- [Native Sculta](https://github.com/wrong-nebula/sculta/releases) for fast
  mesh/CAD exports and software previews. Put `sculta` on PATH or in
  `~/.local/bin`, or set `SCULTA_BIN` to the executable.
- [Blender](https://www.blender.org/download/) for editable scenes, portable
  meshes and CPU previews. Use `blender` on PATH, the standard macOS app in
  `/Applications`, or set `BLENDER_BIN` to the executable inside the app.

Tested with Sculta 0.4.7 and Blender 5.3.1. Set overrides in the server
environment, using absolute paths. With neither engine installed, the tool
can still save a `.sculta` source file. It never installs or downloads an
engine during a request.

Add this entry to the `plugins` array in a project's `opencode.json(c)`, or
in the global config for all projects. Use an absolute checkout path you
intend to keep:

```json
{
  "$schema": "https://opencode.ai/config.json",
  "plugins": ["/absolute/path/to/my_opencode/plugin/assets-v2"]
}
```

OpenCode watches config changes. Use `/reload` after installing a new
executable. Discovery checks for binaries at plugin setup; it doesn't call
`doctor`, request a login or send a generation probe.

## What the model can use

| Tool | Input in addition to `path` | Source |
| --- | --- | --- |
| `assets.image` | `prompt`, optional `size` such as `1536x1024` | One new PNG via `codex-image generate --provider codex`, when both CLIs are present. Size is a hint. |
| `assets.sound` | `notes`, optional `bpm` and `tone` | Local WAV synthesis for musical phrases, loops and chimes. |
| `assets.sfx` | `effect`, optional `seconds` and `seed` | Local WAV synthesis for UI feedback, movement and ambient noise. |
| `assets.speech` | `text`, optional `voice` and `wpm` | Local macOS speech to WAV with `/usr/bin/say`. Up to 4,000 characters of plain text. |
| `assets.mix` | `tracks` with a `path`, optional `at` or `after`, `gain`, `repeat` | Layer, join and repeat music, effects and speech on a local WAV timeline. |
| `assets.json` | `data` | JSON file under an `assets/` or `data/` directory. Useful for manifests and procedurally generated datasets. |
| `assets.model` | `scene` (Sculta-Pipe or `@path.sculta`), optional `engine`, PNG `view` and `transparent` | Local 3D model, preview, sprite or source. Discovery lists the formats available on this machine. |

Only `assets.image` uses the Codex subscription. The model composes musical notes;
the renderer synthesizes them locally. There is no verified Codex subscription
route here for speech, recorded instruments or vocals. Image editing with
references and video belong to OpenCode's native generation tools when available.

Pass only the options listed for each tool. For example, `assets.image`
rejects a `reference` instead of starting a new generation without it.
Omit optional values to use defaults; `null` isn't a default. The contents
of `assets.json`'s `data` can still include arbitrary JSON keys and nulls.

For Codex, omit `size` for automatic sizing or use a string like
`"1024x1024"` (square), `"2048x1152"` (16:9) or `"1024x1536"` (portrait).
Both dimensions must be multiples of 16, at most 3,840 per side, with an
aspect ratio no wider or taller than 3:1 and 655,360–8,294,400 pixels total.
The plugin rejects an invalid size before running the CLI. For a small UI
icon, generate a square image and scale it down in the app.

By default only the image signature is pinned. For a sound project use an
entry like `{"package":"/absolute/path/to/my_opencode/plugin/assets-v2","options":{"pin":["sound","sfx","speech","mix"]}}`.
Set `pin` to `[]` for the smallest idle catalog. Other signatures are available
via `search("assets.sound")` or `search({namespace:"assets"})` in Code Mode.
If `execute` is disabled, OpenCode exposes the tools directly and the catalog
measurements below don't apply.

Code Mode can search by purpose as well as by tool name. Try
`search("logo")` for images, `search("jingle")` for music,
`search("ambient")` for effects, `search("sequence")` for the mixer
and `search("speak")` for narration on macOS. To find several tools at
once, limit the search to the `assets` namespace and return the first
match for each term:

```js
return ["chime", "rain", "manifest"].flatMap(query =>
  search({namespace: "assets", query, limit: 1}).items)
```

Check the returned paths and descriptions before calling the tools. If
you already know their names, look up the exact signatures instead:

```js
return ["sound", "sfx", "json"].flatMap(name => search("assets." + name).items)
```

For example, after discovery the model can compose a loop and return only
the manifest path, in one `execute` call:

```js
const music = await tools.assets.sound({
  path: "public/assets/menu.wav", bpm: 120, tone: "pluck",
  notes: "C4+E4+G4:2 E5 G5 A3+C4+E4:2 G5 E5"
})
return tools.assets.json({path: "public/data/menu.json", data: {music, loop: true}})
```

Use space-separated notes (`C1`–`B7`, `#` or `b`), `+` for a chord, `-`
for a rest and `:beats` for duration (`D5:0.5`). Defaults: one beat, 120 bpm,
`bell`. Also available: `sine`, `chip`, `pluck`. Limit: 30 seconds, 30–300 bpm,
512 events and six notes per chord. WAV output is 22,050 Hz mono PCM.

To repeat a phrase inside a composition, include the trailing space:
`notes: "C4+G4:2 E5 G5 ".repeat(4)`. The synthesizer reuses a note or chord
when its exact sample length matches. It rounds cumulative beat positions,
so even fractional beats stay on tempo. For a longer soundtrack made from
a finished WAV, use [the mixer's `repeat`](#mixing-a-soundtrack).

Pass audio settings as numbers, for example `bpm: 120`, not `bpm: "120"`.
Omit a setting to use its default. Explicit `null`, `NaN` and `Infinity` are
rejected so a calculation error can't silently change the tempo, duration,
seed, speech rate, start time or volume.

## Sampled music

Use `@music-composition` to arrange the parts and `@music-rendering` to
produce a stereo master. [Try the included score](studio-skills.md#compose-and-render-a-loop).
Both skills install with the [global profile](quickstart.md#native-v2-profile).
They run locally without the optional assets plug-in, an audio API or a sound device.

**Check the host.** Run `make asset-doctor` here or, from another project:

```sh
python3 -I -B ~/.config/opencode/lean-v2/scripts/asset_doctor.py --json
```

`local_music.python_modules` describes the invoking Python. With
[uv](https://docs.astral.sh/uv/), the scripts resolve Mido, NumPy and SciPy
in isolated environments on first use. The score needs only Mido. The
diagnostic checks library locations and SoundFont headers without loading
instruments, fetching dependencies or testing playback.

**Choose a bank.** MIDI rendering needs the FluidSynth 2 shared library
and a General MIDI SoundFont. On macOS use `brew install fluid-synth`.
On Debian, `libfluidsynth3` and either
[timgm6mb-soundfont](https://packages.debian.org/bookworm/timgm6mb-soundfont)
or [fluid-soundfont-gm](https://packages.debian.org/bookworm/fluid-soundfont-gm)
provide these. Keep a local copy with its license in `~/.local/share/soundfonts/`
or use your system's sound bank directory. The renderer leaves the banks there.

Use the compact **TimGM6mb** for a retro orchestra or **FluidR3 GM** for
a fuller first pass. Compare the same score using different output names:

```sh
render="$HOME/.config/opencode/lean-v2/skills/studio/music/music-rendering/soundtrack.py"
uv run --no-config "$render" lantern.mid --loop --out retro.wav \
  --soundfont "$HOME/.local/share/soundfonts/TimGM6mb.sf2"
uv run --no-config "$render" lantern.mid --loop --out full.wav \
  --soundfont "$HOME/.local/share/soundfonts/FluidR3_GM.sf2"
```

Selection order: `--soundfont`, `SOUNDFONT`, `SOUNDFONT_PATH`, then known
bank names (FluidR3 GM, TimGM6mb, system default). Set an environment
override to an absolute filename. An invalid choice stops the render.
The [sequencer](../skills/studio/music/music-rendering/synth.py) accepts
synchronous type 0/1 MIDI with quarter-note ticks, tempo changes, notes,
program changes, GM controllers and pitch bends. Use GM bank 0, with drums
on channel 10. Inputs are limited to 0.1–120 seconds and 1 MiB for MIDI.

**Use another orchestra.** Import the MIDI tracks into a DAW and map them to
[VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) or
[Sonatina](https://github.com/peastman/sso) in an SFZ player, or to the
Spitfire [BBC Symphony Orchestra Discover](https://www.spitfireaudio.com/bbc-symphony-orchestra-discover)
or Professional plug-in. Export one exact loop from the middle of repeated
playback as a 44.1 or 48 kHz stereo WAV (signed PCM or float, up to 96 MiB).
Master the bounce without FluidSynth:

```sh
uv run --no-config "$render" bounce.wav --wet 0 --loop --out master.wav
```

**Check the master.** MIDI renders to 48 kHz stereo through the FluidSynth
C API via Python `ctypes`. For WAV inputs the source rate is retained.
The [mastering helper](../skills/studio/music/music-rendering/soundtrack.py)
adds a synthetic stereo room by convolution (`--wet 0` to `1`, default `0.16`).
With `--loop`, it wraps releases and reverb into the start of the authored
period. Without it, tails extend the file. A shared gain targets −18 dBFS
RMS with a −1.5 dBFS sample peak ceiling before 16-bit dither. The receipt
gives duration, levels, clipped samples and, for a loop, the boundary step
and the 99.9th percentile of within-track sample steps. Listen across
several repeats to check the musical transition.

Keep the stereo master for playback. If the [mono mixer](#mixing-a-soundtrack)
needs a copy, convert to a new file and check its duration after resampling:

```sh
ffmpeg -nostdin -n -i master.wav -ar 22050 -ac 1 -c:a pcm_s16le mix-copy.wav
```

## Sound effects

Ask for a click on a button, a whoosh during a transition, or rain behind
a scene. After `search("assets.sfx")`, the model can generate several cues
in one Code Mode call:

```js
return Promise.all([
  tools.assets.sfx({path: "assets/click.wav", effect: "click"}),
  tools.assets.sfx({path: "assets/slide.wav", effect: "whoosh", seconds: 0.4}),
  tools.assets.sfx({path: "assets/rain.wav", effect: "rain", seconds: 8, seed: 7})
])
```

| Effect | Default length |
| --- | ---: |
| `click` | 0.06 s |
| `pop` | 0.14 s |
| `coin` | 0.36 s |
| `thud` | 0.32 s |
| `footstep` | 0.38 s |
| `whoosh` | 0.65 s |
| `rain`, `wind` | 5 s |

Override `seconds` from 0.02 to 30. Reuse the same integer `seed` (default
0, range 0–4294967295) for a repeatable take or change it for a variation.
These are synthesized effects, with no external samples or network requests.
Each file starts and ends at zero and uses the same PCM format as music.
Code Mode lists `effect` and `tone` choices in the searchable descriptions.
Unknown names are rejected before rendering. Direct tools expose the same
choices as enums.

## Spoken cues

Ask for the language and pace you need, for example “Record the checkpoint
message in Brazilian Portuguese at 150 words per minute.” After
`search("assets.speech")`:

```js
return tools.assets.speech({
  path: "assets/checkpoint-pt.wav", text: "Nível concluído. Vamos continuar?",
  voice: "pt-BR", wpm: 150
})
```

Supply the text in the intended language. `voice` accepts an installed
macOS name such as `Luciana` or a locale such as `pt-BR`, `en-GB` or
`ja-JP`. Locale matching includes the region; `pt_BR` works too. Use a
specific name to choose between voices for the same locale. The optional
`wpm` is an integer from 80 to 350. Omit either setting to keep the system
default for it.

Only explicit voice requests need the local voice list. The plugin shares
one lookup for up to a minute per instance and keeps the list out of the
conversation. Unknown voices fail before synthesis. If the voice produces
only silence, choose a locale matching the text. Run `say -v '?'` to
inspect the installed choices yourself. No voice download is performed.

## Mixing a soundtrack

Ask for a finished WAV, for example “Play the rain clip quietly three
times, bring the chime in after half a second and add narration at two
seconds.” In Code Mode, `search("assets.mix")` shows just the mixer.
Pass existing project WAVs or the paths returned by other asset calls:

```js
return tools.assets.mix({
  path: "assets/intro.wav",
  tracks: [
    {path: "assets/rain.wav", gain: 0.2, repeat: 3},
    {path: "assets/chime.wav", at: 0.5, gain: 0.5},
    {path: "assets/checkpoint-pt.wav", at: 2}
  ]
})
```

Use `at` for an absolute start time in seconds (default 0). For a sequence,
use `after` instead: it counts seconds from the **end of the preceding
track in the list**, including all its repeats. `after: 0` joins two WAVs
without adding silence. For example, sound a chime a quarter second after
the narrator finishes, even if the rain is still playing:

```js
return tools.assets.mix({
  path: "assets/arrival.wav",
  tracks: [
    {path: "assets/rain.wav", gain: 0.2, repeat: 3},
    {path: "assets/checkpoint-pt.wav", at: 1},
    {path: "assets/chime.wav", after: 0.25}
  ]
})
```

The mixer uses the actual frame count, so there's no need to measure the
speech first. Use a nonnegative gap, only on the second or later track.
Both timing options round to the nearest sample and affect only the first
play. Omit both to start at zero, including on later tracks.

`gain` is a linear multiplier from 0 to 4 (default 1). `repeat` is the
total number of plays, a positive integer (default 1). For example,
`repeat: 3` plays a five-second clip for 15 seconds on one track. Plays
run back to back, copying the exact sample count, including any silence.
For gaps or overlaps between plays, use separate tracks with the same path.

The output ends with the last track. If the sum would clip, the mixer turns
down the entire mix just enough to fit, preserving the relative levels.
For clips that don't overlap, it sets the level once per track and copies
the result for each repeat. For example, `{path: "assets/rain.wav",
gain: 0.25, repeat: 24}` turns a five-second clip into two minutes of
quiet rain without an intermediate file.

Use 1–16 tracks of 22,050 Hz mono 16-bit PCM, the format produced by the
asset tools. The mixer accepts up to 120 seconds of output and 240 seconds
of input summed across tracks, including repeats. It uses Python's standard
library; no external audio program is required.

## 3D scenes

Ask for a model and specify its intended use, for example:

> Make a three-part desk lamp with an orange shade. Save the web model as
> `assets/lamp.glb` and an editable Blender version as `assets/lamp.blend`.

After `search("assets.model")`, the same scene can produce both files:

```js
const scene = `base=cyl(.36,.1,at=(0,0,.05)) | color(.1,.28,.43)
stem=cyl(.04,.8,at=(0,0,.5)) | color(.7,.4,.1)
shade=cone(.4,.2,.4,at=(0,0,1.1)) | color(1,.63,.16)`
const web = await tools.assets.model({path: "assets/lamp.glb", scene})
const edit = await tools.assets.model({path: "assets/lamp.blend", scene})
return {web, edit}
```

For a design you'll use again, save the text once with
`tools.assets.model({path: "designs/lamp.sculta", scene})`. Later, ask
“Export `designs/lamp.sculta` as `assets/lamp-v2.glb`.” The model can pass
the saved path directly without reading the script into the conversation:

```js
return tools.assets.model({path: "assets/lamp-v2.glb", scene: "@designs/lamp.sculta"})
```

`@` refers to one existing, project-relative UTF-8 `.sculta` file. OpenCode
checks `read` on that file as well as the destination permissions. The
renderer takes one bounded copy for the entire call, including fallback.
Nested references, symlinks and file imports inside scenes are refused.

Use [Sculta-Pipe](https://github.com/wrong-nebula/sculta/blob/v0.4.7/docs/reference/language-and-formats.md),
Z up, meters by default, up to 16 KiB of text. The portable subset uses
one uniquely named part per line, literal numbers, `box(x,y,z)`, `cyl(r,h)`,
`sphere(r)`, `cone(r0,r1,h)` or `torus(R,r)`. Optional `at=(x,y,z)`,
`rot=(x,y,z)` in degrees, `segs=3`–`96` on round shapes, `| move(x,y,z)`
and `| color(r,g,b)` (sRGB 0–1) work with both engines. Blender supports
up to 128 portable parts. Use GLB for materials; OBJ and STL are geometry only.

For a design measured in millimeters, put `units("mm")` before the first part:

```js
return tools.assets.model({
  path: "assets/tile.glb",
  scene: `units("mm")
tile=box(40,25,3,at=(0,0,1.5)) | color(.12,.47,.78)`
})
```

Both engines accept one leading `units` line with `m`, `cm`, `mm`, `um`
(microns), `in` or `ft`. GLB and editable Blender scenes store lengths
and positions in meters: the tile is 0.04 m wide and its base is at Z = 0
in Blender. OBJ and STL store the original coordinates without unit metadata,
so import this tile as 40 mm wide. Previews frame the original dimensions.
Reusing a saved scene with `@` keeps the units even when Blender takes over.

| New file | Default routing (`engine: "auto"`) |
| --- | --- |
| `.glb`, `.obj`, `.stl` | Sculta first. If unavailable, busy or timed out, try Blender once for portable scenes. |
| `.blend` | Blender creates separate editable objects. For advanced scenes it imports a private GLB generated by Sculta, so both engines are required. |
| `.png` | 512×512 preview. Prefer Sculta; if unavailable, busy or timed out, use Blender Cycles on CPU for portable scenes. |
| `.png` with `transparent: true` | 512×512 RGBA sprite rendered by Blender. Advanced scenes use the same private GLB route as `.blend`. |
| `.step`, `.3mf` | Sculta only. |
| `.sculta` | Save source only, without parsing, compiling or starting an engine. |

Pin `engine: "sculta"` or `"blender"` to require that engine alone. No
conversion drops advanced features: e.g. `plate=box(2,1,.2) | cut(cyl(.2,.4))`
needs Sculta. A rejected scene or invalid file is an error. Missing engines
never change the filename or substitute source for a requested model.
Request a new `.sculta` path explicitly to keep the design for later.

Blender can generate the same sphere with its faces in a different order
on each run. The plugin sorts those faces before export, keeping the
texture coordinates and winding together. This avoids needless GLB, OBJ
and STL changes in version control. For reproducible builds, use the same
engine and version. Editable `.blend` files can still contain changing
metadata.

When Blender loads the saved layout, the model opens centered in an
isometric view, even for small parts or designs far from the origin.
Only the view moves: the objects keep their positions and scale. The saved
file browser uses Blender's `//` (the folder containing the `.blend`) so
it follows the project when you move it.

### Preview a model from several angles

Ask “Make a four-view preview of `designs/lamp.sculta` in one PNG.”
Both engines support `view: "quad"`. It produces one 512×512 image with
four 256×256 panels: front and right across the top, top and isometric
across the bottom. The tool returns one path.

```js
return tools.assets.model({
  scene: "@designs/lamp.sculta", path: "assets/lamp-views.png", view: "quad"
})
```

For a full 512×512 image of one angle, use `front`, `back`, `left`, `right`,
`top` or `iso` (the default). The top view puts +Y at the top. `view` is only
valid for `.png` paths. If Sculta is busy or unavailable, Blender keeps the
requested view for portable scenes.

For a CPU-rendered preview with studio lighting, request Blender directly:

```js
return tools.assets.model({
  scene: "@designs/lamp.sculta", path: "assets/lamp-preview.png", engine: "blender"
})
```

Blender frames all objects with an orthographic camera. Expect a different
lighting style and a longer wait than Sculta. For a single isometric view
of a ten-part lamp, Sculta took 0.11 s and Blender fallback took 3.8–4.0 s.
Neither path uses Codex, a display server or a dedicated GPU.

Blender previews omit the date and render statistics that otherwise change
the file on every export. This keeps identical renders useful for content
hashes and build caches. The plugin copies the compressed pixels, alpha
and color profile without re-encoding. Changes to Blender, the scene or
the render environment can still change the image.

### Render a transparent sprite

Ask “Render `designs/lamp.sculta` as a transparent PNG I can place over a
dark or light background.” With Blender installed, `search("transparent sprite")`
finds `assets.model`:

```js
return tools.assets.model({
  scene: "@designs/lamp.sculta", path: "assets/lamp-sprite.png", transparent: true
})
```

Blender keeps the studio lights and makes the background transparent. Use
the PNG directly in an `<img>` or canvas. Add `view: "quad"` for a sheet
with the same four panels as the opaque preview. Omit `engine` so that
advanced shapes, such as a plate with a hole, can use Sculta for geometry
before Blender renders them. A missing, busy or timed-out Blender returns
an error. The tool never substitutes an opaque image.

### Engine limits

Each engine handles one plugin job at a time per user and temporary root.
Busy calls don't queue. Sequence exports that need the same engine. Each
attempt has a 30-second limit (`options.modelTimeoutSeconds`: integer 1–120),
and cancellation or timeout stops that job's process group. A separate
interactive Blender window is independent. Outputs are limited to 32 MiB.
Sculta runs with strict geometry checks and file imports disabled. Blender
starts in background, offline, with factory settings and a bundled exporter.
The model supplies scene data, never a Python script or an existing `.blend`.
Before publishing either engine's PNG, the plugin checks the chunk lengths,
checksums and compressed scanlines against the expected 512×512 image.

## Files and permissions

- Use new relative output paths. Missing output subdirectories are created.
  Existing destinations, hidden paths, traversal and symlinks are refused.
  Calls reserve their name before provider work and publish the completed
  file without overwriting a competing writer. Input is bounded to 1 MiB.
- Each call checks its `assets_image`, `assets_sound`, `assets_sfx`, `assets_speech`,
  `assets_mix`, `assets_model` or `assets_json` permission and `edit` against the
  relative path. Sound effects and mixes also respect `assets_sound` restrictions.
  Mixing checks `read` for every distinct input and takes one bounded
  snapshot of each WAV before combining tracks.
  PNGs also check `generate_image` with resource `codex/subscription` for
  Codex or `sculta/preview` and `blender/preview` for local previews.
  Automatic routing checks all possible preview engines before rendering.
  A transparent sprite checks only `blender/preview`, even if Sculta compiles
  the geometry. Specifying `engine` checks only that engine.
- The CLI gets a private prompt file and an explicit Codex provider. The
  adapter omits `OPENAI_API_KEY`, never selects the separately billed API
  and makes no automatic retries. Image generation can take up to five minutes.
  On interruption, malformed output or CLI exits 5–7, usage may already have
  occurred. Inspect the destination before deciding on a new request.
- A successful CLI report alone doesn't publish a PNG. The plugin checks
  chunk checksums, dimensions and the complete compressed image stream,
  including interlaced rows. It keeps the exact Codex bytes and metadata.
  Limits: 32 MiB, 4,096 chunks, 16,384 pixels per side and 16,777,216
  pixels total. These limits apply to the returned image, not the size hint.

## Measured cost

OpenCode 2.5.1 on macOS, `codex-image` 0.1.0 (report v2), local scripted
OpenAI Responses endpoint and fixture `codex`. Both image routes produced
the same valid PNG. Values are `o200k_base` estimates over the captured
instructions, input, tool schemas and scripted completions, including replayed
history, with temporary roots normalized and no cache discount.

| Matched task | Shell CLI | Default pin | All on demand |
| --- | ---: | ---: | ---: |
| Unrelated one-turn request | 4,787 | 4,858 (+71) | 4,813 (+26) |
| Image, CLI command already known | 9,836 | 9,897 (+61) | 14,926 |
| Image, CLI requires `ai-help --json` | 15,631 | 9,897 (−36.7%) | 14,926 |

The PNG receipt dropped from **63 to 4 tokens** (`assets/hero.png`). The
default takes two model requests per image, including the final answer.
Looking up `assets.image` on demand takes three, **one extra turn** versus
the known CLI. This is why the image signature is pinned by default. For
occasional use, enabling the plugin only in relevant projects avoids the idle
cost elsewhere.

With both 3D engines installed, the default image and idle cases used
**the same tokens and turns** as before adding 3D (24,652 tokens, 5 turns).
All-on-demand grew by two tokens per case. Elapsed time over both image
tasks was 1.981 s (shell), 1.350 s (default) and 1.692 s (on demand).
The previous default sample was 0.631 s; these are single-run local timings,
not evidence of a speedup.

The same harness replayed the three-part lamp above through the real Sculta
CLI and the plugin. It checked the GLB's objects, shade width, height and color.

| Matched task | Shell CLI | Default (search for model) | Pin `image` and `model` |
| --- | ---: | ---: | ---: |
| Unrelated one-turn request | 4,787 | 4,858 | 4,993 |
| Lamp, CLI command already known | 10,212 | 15,363 | 10,291 |
| Lamp, CLI requires `sculta spec` | 16,617 | 15,363 (−7.5%) | 10,291 (−38.1%) |

The GLB receipt shrank from 294 to 5 tokens. Looking up `assets.model`
adds **one turn** versus the known CLI. For frequent 3D work,
`"options":{"pin":["image","model"]}` saves that turn at a cost of 135
extra idle tokens versus the default. Every route passed all three cases.

Re-exporting the saved lamp produced **byte-identical GLBs** in each pair:

| Saved scene, same user request | `read` then inline scene | `@designs/lamp.sculta` |
| --- | ---: | ---: |
| Model tool already known | 15,237 (3 turns) | 9,869 (2 turns, −35.2%) |
| Search for the tool first | 20,793 (4 turns) | 15,208 (3 turns, −26.9%) |

Each `@` call avoided a source-reading turn. The savings above apply when a
separate read would otherwise be necessary.

With only Blender installed, a millimeter version of the same lamp used
to require reading the file and rewriting the parts in meters. Direct
`@` export took 9,869 vs 15,251 tokens with the tool known and 15,190 vs
20,786 with discovery, saving one turn each. Colors matched and the largest
vertex difference was below 0.0001 mm.

For the same three-part lamp, the replay requested four angles in one
`execute` call. Returning one `quad` path instead of four paths took 4
rather than 25 result tokens. The whole task used 9,882 vs 9,952 tokens
with the tool known, or 15,225 vs 15,295 with discovery. Turns matched.
Adding `view` reduced `assets.model` discovery from 160 to 159 tokens;
default idle, image, mix and GLB task totals stayed the same. Some
existing tasks ran up to 0.11 s slower on this pass.

On the larger ten-part lamp, one `quad` preview took
**0.154 s vs 0.625 s** for four sequential previews in Sculta (median of
four pairs), and **5.836 s vs 21.310 s** in Blender (two pairs). Each pair
used the same four camera angles, alternating which method went first.
The sheet trades detail for speed: 256×256 per angle instead of 512×512.
Use individual previews to inspect fine details.

Transparent sprites use the same four-token PNG receipt as opaque previews.
With both engines available, adding transparency kept model lookup at 159
tokens and the full catalog at 591. For 14 matched 0.9.0 → 0.10.0 workflows,
19 output files matched byte for byte. Totals were 183,733 → 183,633 tokens
and 36 turns each. Elapsed tool time was 2.451 → 2.361 s overall; six tasks
took up to 0.029 s longer. These comparisons cover the existing workflows,
not the cost of running Blender instead of Sculta for a transparent sprite.

In five pairs of repeated local renders, identical file hashes increased
from two pairs to five. Each single-view Blender image lost 357 bytes of
render annotations. The Blender sheet and Sculta preview already matched.
All ten images retained their original decoded pixels and color data.

In 30 pairs of Blender exports, stable sphere ordering in 0.13.1 increased
byte-identical pairs from 6 to 30. All nine scenes matched the original
geometry in GLB, OBJ and STL, and three previews kept identical pixels.
Eight matched OpenCode replays used the same 85,712 tokens, 17 turns and
nine calls. Total tool time rose from 4.235 to 4.284 seconds.

For two Brazilian Portuguese cues at 130 and 220 wpm, the default
`search("assets.speech")` then `Promise.all` used 15,139 tokens in three
turns. Pinning `["image","speech"]` used 10,064 in two turns (−33.5%),
but added 63 tokens to an unrelated request. Both pairs of WAVs were
byte-identical. The default idle and image counts stayed the same after
adding voice controls; a full namespace search went from 538 to 534 tokens.

With both 3D engines, speech and Codex available, the searchable preset
descriptions reduced the full namespace result from 609 to 591 tokens.
In a private runtime, all eight effects and four tones ranked their tool
first when queried by name. Previously, none of the twelve names matched.

| Chime, rain effect and JSON playlist | Lookup result | Total tokens |
| --- | ---: | ---: |
| Entire `assets` namespace | 602 | 16,284 |
| Search by purpose: `chime`, `rain`, `manifest` | 226 | 15,525 |
| Search by name: `assets.sound`, `assets.sfx`, `assets.json` | 226 | 15,510 |

All three took three turns and produced byte-identical files. In 15
matched workflows comparing plugin 0.8.0 and 0.9.0, total estimated tokens
fell from 195,116 to 193,939 with 38 turns each. Elapsed tool time rose
from 7.047 s to 7.173 s. Default idle and image token counts matched.

For a two-track mix (quarter-volume bed plus a cue starting at 0.5 s),
all 22,050 output samples matched FFmpeg:

| Matched task | Shell FFmpeg | Default (search for mix) | Pin `image` and `mix` |
| --- | ---: | ---: | ---: |
| Unrelated one-turn request | 4,787 | 4,858 | 4,953 |
| Mix, command already known | 9,872 | 15,203 | 10,118 |
| Mix, FFmpeg needs `-h filter=amix` | 15,348 | 15,203 | 10,118 (−34.1%) |

The default takes one extra discovery turn versus a known command. For
frequent mixing, pinning `mix` saves that turn at a cost of 95 extra idle
tokens. The tool returns just the new WAV path (4 tokens here).

Playing a one-second music bed 24 times under a cue used to need two
mixes and a temporary WAV. Using `repeat: 24` produced the same 529,200
samples in one mix. With the current plugin, the staged and repeated
versions took 10,038 vs 9,950 tokens when the tool was known and 15,320
vs 15,232 with discovery. Each comparison used the same number of turns.
The repeat option grew the mixer lookup from 88 to 97 tokens, adding 20
tokens to a two-track task with discovery and none to default idle requests.

For two plays of an existing cue, a 0.1-second gap and a second WAV,
`after` avoided a shell call to measure the cue. All 33,075 samples matched:

| Same mixer, same files | Measure, then `at` | `after: 0.1` |
| --- | ---: | ---: |
| Mixer already known | 15,054 (3 turns) | 9,924 (2 turns, −34.1%) |
| Search for the mixer first | 20,508 (4 turns) | 15,199 (3 turns, −25.9%) |

If you already know the start time, `at` needs no measurement. Adding `after`
raised mixer lookup from 97 to 115 tokens. The default idle cost stayed fixed.
Across 13 existing 0.11.4 → 0.12.0 workflows, estimates rose by 168 tokens
in total (five increases of up to 38 tokens), with the same 30 turns.
Including both sequencing cases, the 15 matched workflows used 188,314 →
178,100 tokens and 37 → 35 turns. All 18 files matched byte for byte.
Seven tasks took up to 0.32 s longer.

Across 91 paired WAV renders, 0.13.3 took 15.334 s versus 33.011 s for
0.13.2. Median time for two minutes of quarter-volume rain fell from
383 to 70 ms, and peak memory from 61 to 37 MiB. Three case medians
increased, by up to 43 ms on a loud overlapping mix. All WAVs matched
byte for byte. Ten OpenCode replays used the same 125,227 tokens and
25 turns. Total tool time fell from 4.561 to 2.205 s, with one 14 ms
increase on a full-volume loop.

Validating numeric inputs before rendering reduced the full catalog from
600 to 591 tokens. In 15 matched 0.11.0 → 0.11.1 replays, all 26 outputs
matched byte for byte. Estimated tokens fell from 183,962 to 183,869 with
36 turns each. Tool time fell from 13.889 to 12.603 seconds overall; four
individual tasks took up to 0.279 seconds longer.

In 18 matched 0.11.2 → 0.11.3 replays, stricter option handling kept all
25 valid files byte-identical and reduced model lookup to 157 tokens.
Total estimates fell from 239,731 to 239,695 tokens with 47 turns and 29
calls each. Elapsed tool time rose from 13.166 to 25.748 seconds, mostly
in the Blender sprite and macOS speech cases. On a separate invalid-input
panel, unintended image requests reaching the fixture fell from eight to zero.

With both engines installed, the 0.13.0 description added units and CAD
while cutting model lookup from 157 to 155 tokens and the catalog from
607 to 605. Across 257 scripted searches, the intended tool ranked first
197 times (up from 186) and in the top three 216 times (up from 207).
Blender-only lookup fell from 149 to 146 tokens. Sculta alone and
source-only each saved one.

In 0.13.2, 291 of 388 scripted asset searches ranked the intended tool
first, up from 278. The first three results for 104 unrelated searches
stayed the same. Music lookup fell from 112 to 109 tokens. In three
workflows starting with `jingle` and `ambient`, `sequence`, or `speak`,
the script looked up missing tools by name. The new descriptions avoided
that extra turn each time: 61,279 → 45,851 tokens and 12 → 9 turns.
All six files matched byte for byte. In 19 other workflows, tokens fell
from 226,944 to 226,896 with 44 turns each. Five took up to 0.206 s longer.

In eight matched music replays, reusing events in 0.11.4 cut tool time
from 5.010 to 2.199 seconds compared with 0.11.3. All 4,378,501 samples
matched, as did the estimated tokens (124,789), turns (24) and calls (16).
Separately, using JavaScript `.repeat()` instead of spelling out repeated
notes in five of those scores reduced estimates from 79,548 to 75,278
tokens for identical WAVs. Both forms took 15 turns. Two cases ran up to
0.2 seconds longer with the shorter notation.

Scripted calls do not measure model tool-selection accuracy, live image
quality, provider latency, subscription usage or billing.

## Reproduce

```sh
npm ci --prefix plugin/assets-v2 --ignore-scripts --no-audit --no-fund
npm --prefix plugin/assets-v2 run typecheck
npm --prefix plugin/assets-v2 test
npm --prefix plugin/assets-v2 run test:live
python3 -B plugin/assets-v2/test/live_smoke.py --cli "$(command -v codex-image)" \
  --sculta "$(command -v sculta)" --blender /Applications/Blender.app/Contents/MacOS/Blender \
  --voice en-US
uv run --no-project --python 3.12 --with tiktoken python -B plugin/assets-v2/test/live_smoke.py \
  --cli "$(command -v codex-image)" --sculta "$(command -v sculta)" \
  --blender /Applications/Blender.app/Contents/MacOS/Blender --ffmpeg "$(command -v ffmpeg)" \
  --benchmark "${TMPDIR:-/tmp}/asset-replay"
```

Use a new benchmark directory. Omit optional engine flags when absent, or
substitute local binary paths. `default.json` and `lazy.json` compare the
image routes. `discovery.json` compares the full catalog with the three-term
lookup above and checks that both workflows produce identical files. These
are matched inputs for the shared `evaluate_efficiency.py` checker. With `--sculta`,
the benchmark also writes `model-default.json`, `model-pinned.json`,
`model-source.json` and `model-views.json`. The optional `--ffmpeg` baseline
adds `mix-default.json` and `mix-pinned.json`. `mix-repeat.json` compares
two staged mixes with one repeated track plus a cue and checks that the
finished WAVs match byte for byte. `mix-sequence.json` compares measuring a
cue with Python and setting `at` against placing the next clip with `after`.
Only the shell baseline invokes FFmpeg.
The private runtime uses a disposable home and a fixture `codex` even with
the real `--cli`. The installed report v2 and sibling source report v4 were
both exercised.
