# Grok harness adapter

This page is the host adapter for Grok. It does not weaken `AGENTS.md`.

OpenCode loads the gateway, `AGENTS.md`, Codememory (`oc`), and Langfuse through
`~/.config/opencode`. Grok cannot load that V1 plugin. The equivalent surfaces
are:

| OpenCode surface | Grok surface |
| --- | --- |
| Repo `AGENTS.md` | Same file. Grok appends it after folder trust. A later project file wins over `~/.grok/AGENTS.md`. |
| Codememory `oc` | `scripts/grok_harness_hook.py` prints a session-start reminder when the workspace has `AGENTS.md` or `.codememory`. |
| Langfuse via `@langfuse/opencode-observability-plugin` | The same hook posts metadata-only OTLP traces to `/api/public/otel/v1/traces` with `x-langfuse-ingestion-version: 4`. It reads `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, and `LANGFUSE_BASE_URL` from the environment or `~/.config/opencode/env`. The legacy `/api/public/ingestion` batch API is not used. |
| Gateway shell and tool guards | Not replicated here. Those guards are inactive on OpenCode 2.4.3 until the V2 port in `docs/specs/opencode-v2-hook-equivalence.md`. |

The live user hook is `~/.grok/hooks/my-opencode-harness.json`. It runs
`~/.grok/hooks/my_opencode_harness.py`, which is a copy of
`scripts/grok_harness_hook.py`. Keep the copy aligned when the script changes.

The hook traces `SessionStart`, `SessionEnd`, `Stop`, `StopFailure`, and
`PreToolUse` for `run_terminal_command`, `search_replace`, and `write`. Each
event records the event name, tool name, and workspace directory name. It does
not record prompts, tool arguments, file paths, or secrets. A Langfuse failure
exits 0.

Install or refresh the user copy from a checkout:

```bash
mkdir -p ~/.grok/hooks
cp scripts/grok_harness_hook.py ~/.grok/hooks/my_opencode_harness.py
```

Point the hook command at that copied file. Restart the Grok session after
changing hooks.
