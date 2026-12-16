---
name: codex-image-generation
description: Use for standalone image generation with the repo’s Python CLI, Codex image access, `codex-experimental` or PNG output artifacts.
---

## Goal
Generate a PNG artifact using `scripts/image_command.py`. For the native V2 plugin, see `docs/asset-tools.md`.

## Use When
- the user asks to generate an image, icon, mockup, wireframe, or concept art
- the request mentions Codex image access, `codex-experimental`, or prompt-to-PNG flow
- the agent needs to choose between OpenAI API access and the local Codex-backed path
- the task needs a real PNG artifact under `artifacts/design/`

## Do Not Use When
- the user only wants concept critique or prompt planning without generation
- the real implemented UI should be validated in-browser instead
- the task is backend-only or code-review-only

## First Steps
- `python3 scripts/image_command.py access --json`
- `python3 scripts/image_command.py location show --json`
- If local Codex is desired: `python3 scripts/image_command.py preference set codex-experimental`
- If the user only needs prompt drafting first: `python3 scripts/image_command.py prompt ... --json`
- If the user wants the actual image now: `python3 scripts/image_command.py generate ... --json`

## Provider Rules
- Stable default: `openai_api` via `OPENAI_API_KEY`.
- Local experimental option: `codex-experimental` via a signed-in local Codex session.
- ChatGPT plan access alone does **not** automatically unlock the default API-backed image path.
- If the user explicitly wants Codex local image generation, prefer `--provider codex-experimental` or repo-local preference `codex-experimental`.

## Prompt-to-PNG Workflow
1. Check access with `python3 scripts/image_command.py access --json`.
2. Check where artifacts will land with `python3 scripts/image_command.py location show --json`.
3. Draft the prompt with `python3 scripts/image_command.py prompt ... --json` when prompt quality matters.
4. Generate the real artifact with `python3 scripts/image_command.py generate ... --json`.
5. Read the JSON response and report:
   - `provider`
   - `output`
   - `metadata`
   - for Codex path also `resolved_generated_image` and `resolved_generated_image_selection`
6. If needed, open the PNG from the returned artifact path and review it before iterating.

## Common Command Patterns

### Draft prompt only
```text
python3 scripts/image_command.py prompt --kind wireframe --subject "mobile onboarding" --goal "cleaner hierarchy" --json
```

### Generate a PNG with the stable API-backed path
```text
python3 scripts/image_command.py generate --kind icon --subject "settings gear" --style "minimal, rounded, monochrome" --json
```

### Generate a PNG with local Codex access
```text
python3 scripts/image_command.py generate --provider codex-experimental --kind mockup --subject "mobile onboarding" --goal "cleaner hierarchy" --json
```

### Make Codex the local preference first
```text
python3 scripts/image_command.py preference set codex-experimental
python3 scripts/image_command.py generate --kind mockup --subject "game inventory HUD" --goal "clearer spacing and calmer scan path" --json
```

### Force current-working-directory output location
```text
python3 scripts/image_command.py location set cwd-artifacts
python3 scripts/image_command.py generate --provider codex-experimental --kind mockup --subject "game inventory HUD" --goal "clearer spacing and calmer scan path" --json
```

## What Success Looks Like
- `result` is `PASS`.
- `output` points to the final PNG artifact path.
- `metadata` points to the sidecar JSON file.
- For `codex-experimental`, `resolved_generated_image` points to the underlying Codex cache PNG that was copied into the repo-native artifact path.

## Failure Handling
- If `python3 scripts/image_command.py access --json` says the effective provider is `openai_api` and `OPENAI_API_KEY` is missing, either:
  - use `python3 scripts/image_command.py setup-keys`, or
  - switch to `codex-experimental` if local Codex image access is available.
- If Codex access is desired, verify from `python3 scripts/image_command.py access --json` that:
  - `experimental_providers.codex-experimental.login_status_ok` is true
  - `experimental_providers.codex-experimental.image_generation_feature_enabled` is true
- If access is still blocked, report the exact missing condition instead of guessing.

## Working Rules
- Prefer repo-native artifact paths under `artifacts/design/`.
- Discuss concept direction before generation when requested.
- Use `python3 scripts/image_command.py prompt` when the prompt needs refinement before spending generation effort.
- Use `python3 scripts/image_command.py generate --json` when the user wants the actual image file back.
- For game/app UI concepts, keep the prompt focused on hierarchy, affordances, feedback, and cognitive load.

## Evidence / Done
- Effective provider is explicit.
- Output PNG path is explicit.
- Any provider/setup blocker is explicit.
- The returned artifact path is ready for review or iteration.

## References
- `docs/asset-tools.md`
- `docs/command-handbook.md`
- `scripts/image_command.py`
