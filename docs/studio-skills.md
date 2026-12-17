# Studio skills for OpenCode V2

Give a project two relevant workflows, or enable all six. For example, ask
for better vehicle handling and get a replay of the troublesome turn with
speed and ground contact before and after the change.

## Enable

Add a [skill source](https://opencode.ai/docs/skills/#sources) to the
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
The full instructions load on demand. The default profile enables none
of these skills. No new permissions, provider or plugin are required for
discovery.

## Try it

[Copy a skill mention from the field guide](https://dmoliveira.github.io/my_opencode/#studio-skills)
and add a request like one of these:

| Group | Mention | Example request |
| --- | --- | --- |
| Games | [@game-art-direction](../optional/skills/studio/games/game-art-direction/SKILL.md) | Compare the first playable scene with the handoff. Which detail would improve the silhouette most? |
| Games | [@game-playtest](../optional/skills/studio/games/game-playtest/SKILL.md) | Reproduce a rollover at full throttle. Fix it without losing steering and show me how to replay the turn. |
| Science | [@scientific-validation](../optional/skills/studio/science/scientific-validation/SKILL.md) | Check the RC curve against an independent solution. Does the instrument show the correct value after a power cycle? |
| Science | [@benchmark-study](../optional/skills/studio/science/benchmark-study/SKILL.md) | Compare native and reference predictions first, then measure fit, inference and peak memory on the same split. |
| Delivery | [@review-to-regression](../optional/skills/studio/delivery/review-to-regression/SKILL.md) | Reproduce this QA report on the current revision and keep a regression check for each confirmed failure. |
| Delivery | [@pages-release-proof](../optional/skills/studio/delivery/pages-release-proof/SKILL.md) | Find the revision on Pages and try the new filter there. Report any difference from the local production build. |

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
provider in temporary homes. It checks zero Studio entries by default, two
per group, all six together, then requests their full text and checks that
the comparison helper is listed. It reports system prompt bytes for each
scope. It does not measure a model's skill selection or task quality.
