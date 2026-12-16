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
| `assets.sound` | `notes`, optional `bpm` and `tone` | Local WAV synthesis for musical phrases, loops and sound effects. |
| `assets.speech` | `text` | Local default voice to WAV, on macOS with `/usr/bin/say`. Up to 4,000 characters of plain text. |
| `assets.json` | `data` | JSON file under an `assets/` or `data/` directory. Useful for manifests and procedurally generated datasets. |

Only images use the Codex subscription. The model composes musical notes;
the renderer synthesizes them locally. There is no verified Codex subscription
route here for speech, recorded instruments or vocals. Image editing with
references and video belong to OpenCode's native generation tools when available.

By default only the image signature is pinned. For a sound project use an
entry like `{"package":"/absolute/path/to/my_opencode/plugin/assets-v2","options":{"pin":["sound","speech"]}}`.
Set `pin` to `[]` for the smallest idle catalog. Other signatures are available
via `search("assets.sound")` or `search({namespace:"assets"})` in Code Mode.
If `execute` is disabled, OpenCode exposes the tools directly and the catalog
measurements below don't apply.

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

## Files and permissions

- Use new relative paths. Missing subdirectories are created. Existing files,
  hidden paths, traversal and symlinks are refused. Calls reserve their name
  before provider work and publish the completed file without overwriting a
  competing writer. Input is bounded to 1 MiB.
- Each call checks its `assets_image`, `assets_sound`, `assets_speech` or
  `assets_json` permission and `edit` against the relative path. Images also
  check `generate_image` with resource `codex/subscription`.
- The CLI gets a private prompt file and an explicit Codex provider. The
  adapter omits `OPENAI_API_KEY`, never selects the separately billed API
  and makes no automatic retries. Image generation can take up to five minutes.
  On interruption, malformed output or CLI exits 5–7, usage may already have
  occurred. Inspect the destination before deciding on a new request.

## Measured cost

OpenCode 2.5.1 on macOS, `codex-image` 0.1.0 (report v2), local scripted
OpenAI Responses endpoint and fixture `codex`. Both image routes produced
the same valid PNG. Values are `o200k_base` estimates over the captured
instructions, input, tool schemas and scripted completions, including replayed
history, with temporary roots normalized and no cache discount.

| Matched task | Shell CLI | Default pin | All on demand |
| --- | ---: | ---: | ---: |
| Unrelated one-turn request | 4,787 | 4,858 (+71) | 4,811 (+24) |
| Image, CLI command already known | 9,836 | 9,897 (+61) | 14,924 |
| Image, CLI requires `ai-help --json` | 15,631 | 9,897 (−36.7%) | 14,924 |

The PNG receipt dropped from **63 to 4 tokens** (`assets/hero.png`). The
default takes two model requests per image, including the final answer.
Looking up `assets.image` on demand takes three, **one extra turn** versus
the known CLI. This is why the image signature is pinned by default. For
occasional use, enabling the plugin only in relevant projects avoids the idle
cost elsewhere.

All three routes passed the three replay cases. Time from first request to
final request for the two image tasks combined was 0.858 s (shell), 0.631 s
(default) and 0.649 s (on demand). These single-run timings measure local
integration overhead. The scripted test measures neither model tool-selection
accuracy nor live image quality, latency, subscription usage or billing.

## Reproduce

```sh
npm ci --prefix plugin/assets-v2 --ignore-scripts --no-audit --no-fund
npm --prefix plugin/assets-v2 run typecheck
npm --prefix plugin/assets-v2 test
npm --prefix plugin/assets-v2 run test:live
python3 -B plugin/assets-v2/test/live_smoke.py --cli "$(command -v codex-image)"
uv run --no-project --python 3.12 --with tiktoken python -B plugin/assets-v2/test/live_smoke.py \
  --cli "$(command -v codex-image)" --benchmark "${TMPDIR:-/tmp}/asset-replay"
```

Use a new benchmark directory. `default.json` and `lazy.json` are matched
inputs for the shared `evaluate_efficiency.py` checker. The private runtime
uses a disposable home and a fixture `codex` even with the real `--cli`.
The installed report v2 and sibling source report v4 were both exercised.
