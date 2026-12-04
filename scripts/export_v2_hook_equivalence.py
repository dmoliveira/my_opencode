#!/usr/bin/env python3
"""Write the V1 gateway hook to OpenCode V2 equivalence inventory."""

from __future__ import annotations

import re
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA = REPO_ROOT / "plugin/gateway-core/src/config/schema.ts"
HOOKS = REPO_ROOT / "plugin/gateway-core/src/hooks"
OUTPUT = REPO_ROOT / "docs/specs/opencode-v2-hook-equivalence.md"

HOST_ADMISSION = {
    "noninteractive-shell-guard": "No V2 equivalent until the host shell-admission boundary exists.",
    "dangerous-command-guard": "No V2 equivalent until the host shell-admission boundary exists.",
    "secret-commit-guard": "No V2 equivalent until the host shell-admission boundary exists.",
    "primary-worktree-guard": "No V2 equivalent. A later tool hook cannot prove worktree enforcement.",
}


def hook_order() -> list[str]:
    text = SCHEMA.read_text(encoding="utf-8")
    match = re.search(r"order: \[(.*?)\]", text, re.S)
    if match is None:
        raise RuntimeError("gateway hook order not found")
    return re.findall(r'"([^"]+)"', match.group(1))


def hook_events(hook_id: str) -> list[str] | None:
    matches = list(HOOKS.glob(f"{hook_id}/index.ts")) + list(HOOKS.glob(f"{hook_id}/**/index.ts"))
    if not matches:
        return None
    text = matches[0].read_text(encoding="utf-8")
    found = re.search(r"events:\s*(\[[^\]]*\])", text, re.S)
    if found is None:
        return None
    return re.findall(r'"([^"]+)"', found.group(1))


def destination(hook_id: str, events: list[str] | None) -> str:
    if hook_id in HOST_ADMISSION:
        return HOST_ADMISSION[hook_id]
    if events is None:
        return (
            "Legacy wildcard. V2 has no wildcard. Split the handler onto "
            '`ctx.tool.hook`, `ctx.session.hook("prompt"|"context"|"compaction")`, '
            "`ctx.command.transform`, and `ctx.event.subscribe()` for the events it actually uses."
        )
    parts: list[str] = []
    if any(item.startswith("tool.execute.before") for item in events):
        parts.append('`ctx.tool.hook("execute.before")`')
    if any(item.startswith("tool.execute.after") for item in events):
        parts.append('`ctx.tool.hook("execute.after")`')
    if "chat.message" in events:
        parts.append('`ctx.session.hook("prompt")`')
    if any(
        item.startswith("session.") or item.startswith("message.")
        for item in events
    ):
        parts.append("`ctx.event.subscribe()`")
    if not parts:
        return "Inspect the handler before choosing a V2 registration."
    return "Port only after the host gate. Closest APIs: " + "; ".join(dict.fromkeys(parts)) + "."


def render() -> str:
    rows = []
    for hook_id in hook_order():
        events = hook_events(hook_id)
        shown = "every dispatched V1 event" if events is None else ", ".join(f"`{item}`" for item in events)
        rows.append(
            f"| `{hook_id}` | {shown} | {destination(hook_id, events)} | Inactive on OpenCode 2.4.3 |"
        )
    table = "\n".join(rows)
    return f"""# OpenCode V2 hook equivalence

Status: inventory only. This does not enable the V2 gateway.

The installed CLI can be OpenCode 2.4.3 while this repository still loads the V1
gateway file plugin. V1 plugin functions do not run in V2. Moving
`plugin/gateway-core/dist/index.js` or renaming the config key does not port these
hooks. Shell guards stay unmapped until the host-owned final shell-admission
boundary in `docs/specs/opencode-v2-host-admission-boundary.md` exists. Upstream
issues `#61645`, `#57614`, and `#62993` were still open at the 2026-12-03 review.

Source of the V1 event names: `plugin/gateway-core/src/index.ts` dispatches
`tool.execute.before`, `tool.execute.after`, `command.execute.before`,
`command.execute.after`, `chat.message`, `chat.params`,
`experimental.chat.messages.transform`, `experimental.chat.system.transform`,
`experimental.text.complete`, and the public session event stream. A hook with
no `events` list is a legacy wildcard and receives every one of those dispatches.

V2 destinations below follow the upstream migration guide
(<https://opencode.ai/v2/docs/build/plugins/migrate-v1>):

| V1 dispatch | Closest V2 API | Limit |
| --- | --- | --- |
| `tool.execute.before` | `ctx.tool.hook("execute.before")` | Not the final shell admission boundary |
| `tool.execute.after` | `ctx.tool.hook("execute.after")` | Runs only when the tool actually executed |
| `chat.message` | `ctx.session.hook("prompt")` | Prompt admission, not every model request |
| `chat.params` and experimental system or message transforms | `ctx.session.hook("context")` | Register separately for compaction, generate, and title |
| `command.execute.before` / `after` | `ctx.command.transform` or the prompt hook | No one-to-one global hook |
| `experimental.text.complete` | none | Re-evaluate against session, provider, and model APIs |
| `session.*` and message-part events | `ctx.event.subscribe()` | Public event stream, not a tool guard |
| `shell.env` | `ctx.shell.hook("create.before")` | Still not host admission |

`scripts/gateway_command.py` keeps refusing to enable this gateway on V2, including
with `--force`. The experimental sidebar stays unconfigured.

Regenerate this inventory by writing the script's stdout over this file.
The checked-in table has one row per id in `DEFAULT_GATEWAY_HOOK_ORDER`.

| Hook | V1 events | V2 destination | Activation |
| --- | --- | --- | --- |
{table}
"""


def main() -> None:
    sys.stdout.write(render())


if __name__ == "__main__":
    main()
