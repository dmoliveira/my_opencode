---
name: Game Art Direction
description: Build a game's look from a handoff, extend concept art into sprites or 3D assets, or close a visual gap in a playable scene.
---

## Pick one playable shot

Read the brief and open the actual references. Find the gameplay camera, main
action and first thing the player needs to see. Capture the existing scene or
block out a new one at the right scale. Record three features to preserve,
the biggest mismatch and the next asset or view needed. Keep the original
art, runtime assets and promotional images distinct.

## Fill the gap

Reuse good references. For a new art direction start with one key scene.
If the user asked for generated art, produce the most useful missing study
first: the back of a character seen from behind, wheel centres in side view,
material swatches or a pose at impact.

- Check the requested provider and available tool signature. Viewing an image
  in chat does not attach it to a generation call. For direct reference input,
  pass the selected files in order (e.g. `generate_image` → `images`) and
  give each a role. Keep outputs separate from the originals.
- The optional Codex `assets.image` takes `path`, `prompt` and optional `size`.
  It creates a new PNG from text. Describe the observed anchors explicitly and
  label that route text-guided. If direct image input is required and unavailable
  with the requested provider, report the gap before switching routes.
- Example: “Image 1 fixes the pilot's coat, emblem and proportions. Image 2
  fixes the camera. Draw the missing rear three-quarter pose at heel strike.
  Keep the cape on the left and pack visible. Neutral background, no HUD.”
  For text-only generation, replace the image numbers with visual details.

## Check it in the game

- **3D:** use the engine for repeated geometry. For distinct moving parts,
  consider Blender for modelling, rigging and baking or Sculta for precise
  mechanical parts. Inspect pivots, scale, normals, material colour space and
  animation in the real loader. Measure load and frame cost before adding detail.
- **Sprites:** check grid boundaries, alpha edges, padding, common foot pivot
  and frame timing at game scale. Use Pillow or the project's sprite editor
  to crop and pack. Generated sheets can have uneven cells.
- **Compare:** replay the shot with the same camera, seed, lighting and viewport.
  Check silhouette at play distance, focal point, depth, material contrast and
  HUD obstruction. Fix the largest visible miss and recapture before producing
  the rest of the set. Use a clip for motion.

Use the project's capture tooling or this skill's `scripts/compare.py` with
Python 3.11+, uv and Pillow. Resolve the script's local path first. Example
from the project, with the skill copied into `.opencode/skills`:

```sh
uv run .opencode/skills/game-art-direction/scripts/compare.py --out review.webp --pair "Jump" art/jump.png captures/jump.png
```

Repeat `--pair` for more rows. Return the comparison, what changed in play,
the remaining mismatch and how to reach the shot.
