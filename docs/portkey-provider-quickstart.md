# Portkey provider quickstart (OpenCode)

`opencode.json` now includes optional Portkey providers for OpenAI, Claude, Gemini, Azure Foundry-compatible, and Bedrock models, without changing the repo default model.

## Required env

```bash
export PORTKEY_API_KEY="..."
```

If your shell/runtime currently exposes `PORTKEYAI_API_KEY`, map it once before running OpenCode:

```bash
export PORTKEY_API_KEY="$PORTKEYAI_API_KEY"
```

## Routing and current verified model set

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

Configured model sets:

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

| Provider family | Prompt-cache behavior | Gateway guidance |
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

See [V2 prompt-cache measurements](lean-harness.md#prompt-cache) and the
[V1 gateway audit](prompt-cache-dynamic-injection-audit-2026-07-28.md).

## Rate-limit mitigation for OpenAI route

OpenCode may issue a hidden `title` generation request using the configured `small_model` before/around the main `build` request. If both share the same constrained OpenAI virtual key, you can see intermittent `too_many_requests` even on early turns.

This repo sets:

```json
"small_model": "portkey-gemini/@vertex-ai-global-nonprod/gemini-2.5-flash-lite"
```

That shifts hidden small-model traffic to the Gemini virtual key and reduces contention on `PORTKEY_OPENAI_VIRTUAL_KEY`.

### Codex routing note

In this workspace, Codex routes responded successfully on the Portkey `/v1/responses` API. The same routes returned `The requested operation is unsupported` on `/v1/chat/completions`, so behavior in OpenCode depends on which OpenAI API surface the active client path uses.

### OpenAI reliability curation note

OpenAI and Foundry model lists in `opencode.json` are intentionally curated to known-working routes here. This reduces model-selection failures in `/models` when virtual-key backends expose mixed support.

### Azure OpenAI vs Azure Foundry note

In current tests for `gpt-5-mini`, both `azure-openai-useast2-nonprod` and `azure-foundry-useast2-nonprod` returned the same rate-limit headers (`10 RPM`, `10000 TPM`). Foundry is now enabled as an alternative route, but it may not improve throttling unless backend limits differ in your workspace.

### Context-injector cache tuning (toggle)

To reduce cache misses from tiny synthetic-context drift, gateway now supports context-injector dedupe controls.

Create or edit `.opencode/gateway-core.config.json`:

```json
{
  "contextInjector": {
    "dedupeEnabled": true,
    "minDeltaChars": 120,
    "dedupeNormalizeWhitespace": true
  }
}
```

If you also define `contextInjector` in repo-root `opencode.json`, root config values take precedence over sidecar defaults.

- Set `dedupeEnabled: false` to disable dedupe quickly.
- Increase `minDeltaChars` only with stale-context tests: differences below the
  threshold are consumed rather than deferred.
- Set `minDeltaChars: 0` to only skip exact duplicates.
- Keep `dedupeNormalizeWhitespace: true` (default) to treat formatting-only drift as duplicate.

### Stable OpenAI cache routing (V1 gateway)

The gateway replaces only OpenCode's session-scoped default
`prompt_cache_key`. Custom, absent, non-string, conflicting-provider, and
non-OpenAI keys are preserved.

```json
{
  "promptCache": {
    "stableKeyEnabled": true,
    "shardCount": 1
  }
}
```

- `stableKeyEnabled: true` is the default.
- Linked Git worktrees share a hashed repository scope; paths and cache keys are
  not written to gateway audit.
- Keep one shard until measured traffic approaches OpenAI's per-key routing
  guidance. Valid values are integers from `1` through `64`.
- Set `stableKeyEnabled: false` and restart OpenCode to restore the upstream
  session key.

### Session runtime context cache tuning (toggle)

To reduce cross-session cache fragmentation, you can disable runtime session-id system context injection while keeping concise-mode behavior.

```json
{
  "sessionRuntimeSystemContext": {
    "enabled": true,
    "injectSessionIdContext": false,
    "injectSessionIdWhenConciseModeOnly": false
  }
}
```

- `injectSessionIdContext: true` (default): preserve strict runtime session-id guidance in system prompt.
- `injectSessionIdContext: false`: remove that per-session marker from system prompt to improve cache reuse across sessions.
- `injectSessionIdWhenConciseModeOnly: true`: inject runtime session-id context only when concise mode context is active.
- Restart OpenCode after saving these settings.

### Cache-optimized sidecar profile (recommended baseline)

Use this when your priority is prompt-cache hit rate over strict per-session runtime id injection.

```json
{
  "contextInjector": {
    "dedupeEnabled": true,
    "minDeltaChars": 120,
    "dedupeNormalizeWhitespace": true
  },
  "promptCache": {
    "stableKeyEnabled": true,
    "shardCount": 1
  },
  "sessionRuntimeSystemContext": {
    "enabled": true,
    "injectSessionIdContext": false,
    "injectSessionIdWhenConciseModeOnly": false
  }
}
```

Save this in `.opencode/gateway-core.config.json`, then restart OpenCode.

If root `opencode.json` also sets the same keys, root values still win.

Quick rollback profile (strict runtime id semantics):

```json
{
  "promptCache": {
    "stableKeyEnabled": false,
    "shardCount": 1
  },
  "sessionRuntimeSystemContext": {
    "enabled": true,
    "injectSessionIdContext": true,
    "injectSessionIdWhenConciseModeOnly": false
  }
}
```

Restart OpenCode after applying the rollback profile.
