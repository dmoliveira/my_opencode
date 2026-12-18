# Studio skills for OpenCode V2

The [global V2 installation](quickstart.md#native-v2-profile) includes
two music skills. Six additional skills cover games, science and delivery.

## Enable

For music, use `make lean-install` on a fresh setup or
[preview a refresh](quickstart.md#preview-a-workflow-refresh) for an existing
installation. No separate skill installation is needed.

For an optional group, add a [skill source](https://opencode.ai/docs/skills/#sources) to the
project's `opencode.jsonc`. Append to an existing `skills` array. Replace
the example path with the absolute path to a checkout you plan to keep.

```jsonc
{
  "$schema": "https://opencode.ai/config.json",
  "skills": ["/absolute/path/to/my_opencode/optional/skills/studio/games"]
}
```

Use `science` or `delivery` instead of `games` for the other pairs. Stop at
`optional/skills/studio` for all six. Use the global config for all projects,
or copy just one complete skill folder into a project's `.opencode/skills/`
for a self-contained installation. Copied folders need a fresh copy to update.

OpenCode reloads configuration on save. Use `/reload` to force a refresh.
Mention an ID below with `@` to load it explicitly, or ask in ordinary
language. The model sees names and descriptions before it chooses a skill.
The full instructions load on demand. No new permissions, provider or
plugin are required for discovery.

## Try it

[Copy a skill mention from the field guide](https://dmoliveira.github.io/my_opencode/#studio-skills)
and add a request like one of these:

| Group | Mention | Example request |
| --- | --- | --- |
| Music | [@music-composition](../skills/studio/music/music-composition/SKILL.md) | Write an eight-bar exploration theme in D minor. Let the flute ask a question and the horn answer it. Give me the editable MIDI. |
| Music | [@music-rendering](../skills/studio/music/music-rendering/SKILL.md) | Render the score with FluidR3 GM. Make a stereo WAV that loops on the downbeat and check the join. |
| Games | [@game-art-direction](../optional/skills/studio/games/game-art-direction/SKILL.md) | Compare the first playable scene with the handoff. Which detail would improve the silhouette most? |
| Games | [@game-playtest](../optional/skills/studio/games/game-playtest/SKILL.md) | Reproduce a rollover at full throttle. Fix it without losing steering and show me how to replay the turn. |
| Science | [@scientific-validation](../optional/skills/studio/science/scientific-validation/SKILL.md) | Check the RC curve against an independent solution. Does the instrument show the correct value after a power cycle? |
| Science | [@benchmark-study](../optional/skills/studio/science/benchmark-study/SKILL.md) | Compare native and reference predictions first, then measure fit, inference and peak memory on the same split. |
| Delivery | [@review-to-regression](../optional/skills/studio/delivery/review-to-regression/SKILL.md) | Reproduce this QA report on the current revision and keep a regression check for each confirmed failure. |
| Delivery | [@pages-release-proof](../optional/skills/studio/delivery/pages-release-proof/SKILL.md) | Find the revision on Pages and try the new filter there. Report any difference from the local production build. |

## Compose and render a loop

Try both skills together:

> @music-composition @music-rendering Write a 20-second orchestral loop for
> exploring a flooded observatory. Leave space for footsteps. Deliver the
> score, MIDI and a stereo WAV with the reverb tail wrapped into the opening.

The package includes [Lantern Tide](../skills/studio/music/music-composition/lantern.py),
an editable example for flute, harp, cello, strings and horn. With
[a SoundFont and FluidSynth](asset-tools.md#sampled-music) available, run
these commands from a project with fresh output names:

```sh
music="$HOME/.config/opencode/lean-v2/skills/studio/music"
uv run --no-config "$music/music-composition/lantern.py" --out lantern.mid
uv run --no-config "$music/music-rendering/soundtrack.py" lantern.mid --loop --out lantern.wav
```

The MIDI has five named parts plus a tempo track. At 96 BPM the eight bars
last exactly 20 seconds. The WAV should have 960,000 stereo frames at 48 kHz.
Play it on repeat and check the horn release under the next harp attack.
To change the music, copy `lantern.py` into your project and edit the copy.
For different orchestral libraries, keep the MIDI and change the
[instrument and rendering route](asset-tools.md#sampled-music).

## Compare a concept with a game frame

Open the source artwork and identify the pose, framing and light to keep.
For image-guided generation, choose a tool that accepts image inputs and
attach the source files. The [Codex assets plugin](asset-tools.md#what-the-model-can-use)
generates a new PNG from **text**. Opening artwork in the chat does not pass
its pixels to `assets.image`. When you need the same camera and character,
check the provider and request inputs before generating a full set.

Capture the real game using its own test harness or [browser workflow](agent-browser.md).
From this repository run the [comparison helper](../optional/skills/studio/games/game-art-direction/scripts/compare.py)
on local files. It uses Python 3.11+ and Pillow; `uv` resolves Pillow for
this script only. With Pillow already installed, `python3` also works.

```sh
uv run optional/skills/studio/games/game-art-direction/scripts/compare.py \
  --out review.webp \
  --pair "Opening jump" art/jump.png captures/jump.png \
  --pair "Landing" art/landing.png captures/landing.png
```

Each row keeps the original proportions with art on the left and the render
on the right. Supply one to 24 rows and a new output filename. The helper
doesn't upload the images or call a model. Compare poses and silhouettes
here; use a gameplay clip to judge timing.

## Verify discovery

Run `python3 tests/benchmark_lean_prompt.py --studio` from this checkout
with OpenCode 2.x on `PATH`. The test sends synthetic requests to a loopback
provider in temporary homes. It checks an empty control, each optional pair,
the two installed music skills and all eight together. It requests the full
instructions and checks the supporting files. It reports system prompt bytes for each
scope. It does not measure a model's skill selection or task quality.
