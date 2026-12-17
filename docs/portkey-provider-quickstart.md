# Portkey provider quickstart (OpenCode)

The [native V2 profile](../opencode.json) includes optional Portkey providers
for OpenAI, Claude, Gemini, Azure Foundry-compatible and Bedrock models.
Choose a chat model with `/models`. Session titles have a [separate model](#rate-limit-mitigation).

## Required env

```bash
export PORTKEY_API_KEY="..."
```

If your shell/runtime currently exposes `PORTKEYAI_API_KEY`, map it once before running OpenCode:

```bash
export PORTKEY_API_KEY="$PORTKEYAI_API_KEY"
```

## Routing and tested models

The configured catalog routes use the full provider-qualified model IDs from
Portkey's `/v1/models` endpoint and `PORTKEY_API_KEY`; the configured providers
do not need `x-portkey-virtual-key` or family-specific virtual-key environment
variables. `x-portkey-config: pc-...` is also not used because this workspace
returns zero saved config routes from `/v1/configs`.

To discover the current catalog:

```bash
curl -fsS "https://api.portkey.ai/v1/models" \
  -H "x-portkey-api-key: ${PORTKEY_API_KEY}" \
  -H "accept: application/json" \
  -H "user-agent: Mozilla/5.0"
```

Portkey routes tested on December 15, 2026:

- OpenAI / Azure OpenAI: `gpt-5-mini`, `gpt-5.5` (US East 2).
- OpenAI catalog (Australia East): `gpt-5.6-luna`, `gpt-5.6-sol`,
  `gpt-5.6-terra`, `gpt-6-astra`, `gpt-6-luna`, `gpt-6-sol`,
  `gpt-6.1-terra`, `gpt-6.1-sol`, `gpt-6.2-astra`, `gpt-6.2-sol`.
- Azure Foundry: `gpt-5-mini`, `gpt-5.4`.
- Foundry-compatible: DeepSeek V4.1 Flash, DeepSeek V4 Pro, Kimi K2.6.
- Claude on Bedrock: Opus 5.5, Sonnet 5.5, Haiku 5.5, Opus 4.8/4.7/4.6,
  Sonnet 4.6/4.5, and Haiku 4.5.
- Bedrock: GLM 5.3.
- Gemini on Vertex: Gemini 4 Argon/Neon/Carbon/Hydrogen, 3.8 Flash,
  3.5 Flash, 3.1 Pro Preview, and 2.5 Pro.

On 2026-12-15, all 35 configured model routes returned a successful completion
using the API key and their exact catalog IDs; the latest route from each
provider family was also exercised through `opencode run`. GPT-5.3 Codex is
intentionally not listed in the chat provider: Portkey accepts it on the
Responses API, but not on the Chat Completions endpoint used by this provider.
Gemini 3.1 Flash Lite Preview, Gemini 2.5 Flash, and Gemini 2.5 Flash Lite were
removed because the active integration rejects them with `model_not_allowed`.

## Response caching and provider prompt caching

Portkey response caching is enabled by default for these providers through:

```json
"x-portkey-config": "{\"cache\":{\"mode\":\"simple\",\"max_age\":3600}}"
```

Notes:
- This is an exact-response cache: the first identical request is typically `MISS`; subsequent identical requests become `HIT`.
- To change TTL, edit `max_age` in `opencode.json`.
- It does **not** make changing agent conversations cheaper. Provider prompt caching is separate and needs provider-specific request support and usage telemetry.

For all providers, keep reusable instructions and tools at the start of the request, and append session, user, tool, and changing repository context afterwards.

| Provider family | Prompt-cache behavior | Profile guidance |
| --- | --- | --- |
| OpenAI / Azure OpenAI | Exact common prefixes are cacheable; supported API routes may use a stable `prompt_cache_key`. | Keep repo-level policy stable and use a repo/provider/model-scoped key only when the active route supports it. |
| Anthropic / Bedrock Claude | Explicit cache breakpoints (`cache_control`) cache tools, system blocks, and message prefixes. | Keep stable rules and local instructions before session-specific context; configure breakpoints in the provider adapter, not the generic Portkey response-cache header. |
| Gemini / Vertex | Gemini 2.5+ can implicitly cache repeated prefixes; explicit cached content has its own TTL. | Reuse stable leading instructions and avoid per-turn context duplication. |

The [native V2 profile](quickstart.md#native-v2-profile) sets
`providers.portkey-claude.compatibility.cacheFormat` to `anthropic`. The
OpenAI-compatible endpoint otherwise hides the need for
[Claude breakpoints](https://opencode.ai/docs/models/#prompt-caching).
On OpenCode 2.5.1 a localhost Sonnet 4.6 fixture went from zero to four
`cache_control` markers: one on tools, two in the system message and one
on the latest message. [Bedrock limits](https://docs.portkey.ai/docs/integrations/llms/bedrock/prompt-caching)
vary by model. Check `make context` for actual read counts; marker placement
alone doesn't establish savings.

See [V2 prompt-cache measurements](lean-harness.md#prompt-cache).

## Rate-limit mitigation

OpenCode may make a separate request to generate a session title. The
profile’s `agents.title.model` points to Gemini 2.5 Flash Lite, outside the
tested catalog above. If you don’t use Portkey or that route is unavailable,
remove the `title` override in your installed copy or choose an available model.

### Codex routing note

In this workspace, Codex routes responded successfully on the Portkey `/v1/responses` API. The same routes returned `The requested operation is unsupported` on `/v1/chat/completions`, so behavior in OpenCode depends on which OpenAI API surface the active client path uses.

### OpenAI reliability curation note

OpenAI and Foundry model lists in `opencode.json` are intentionally curated to known-working routes here. This reduces model-selection failures in `/models` when virtual-key backends expose mixed support.

### Azure OpenAI vs Azure Foundry note

In current tests for `gpt-5-mini`, both `azure-openai-useast2-nonprod` and `azure-foundry-useast2-nonprod` returned the same rate-limit headers (`10 RPM`, `10000 TPM`). Foundry is now enabled as an alternative route, but it may not improve throttling unless backend limits differ in your workspace.
