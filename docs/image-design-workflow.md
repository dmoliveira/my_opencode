# Design images and check the result

## In OpenCode V2

Enable the [assets plugin](asset-tools.md#enable) and ask for a file by path:

> Create a monochrome settings icon at `artifacts/design/icons/settings.png`.
> Use rounded edges and check that it reads clearly at 24 pixels.

The plugin returns a project-relative path. Use the image in the interface,
then [check the rendered result](agent-browser.md) at the sizes people will use.
Keep prompts and selected outputs together under [design artifacts](../artifacts/design/README.md).

For game art, [compare a reference with a playable frame](studio-skills.md#compare-a-concept-with-a-game-frame).
The Studio guide covers direct image inputs and text-guided Codex work.

## Standalone image script

From the repository root, draft a prompt without generating an image:

```sh
python3 scripts/image_command.py prompt --kind wireframe --subject "mobile onboarding" --goal "reduce clutter" --json
```

Before generating, check the selected provider and output location:

```sh
python3 scripts/image_command.py access --json
python3 scripts/image_command.py location show --json
```

The default API provider needs `OPENAI_API_KEY`. The optional
`codex-experimental` provider uses a local Codex session. See the
[CLI examples](../optional/skills/codex-image-generation/SKILL.md) for generation
and metadata. The old `/image` shortcut belongs to the [OpenCode 1.x guide](https://github.com/dmoliveira/my_opencode/blob/v1.0.0/docs/image-design-workflow.md).
