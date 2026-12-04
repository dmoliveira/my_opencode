#!/usr/bin/env python3
"""Grok harness hook for Codememory reminders and metadata-only Langfuse traces.

The hook reads one JSON event on stdin. It never prints secrets, prompts, or
tool arguments. Network and parse failures exit 0 so a trace outage cannot
block the session.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen


TRACE_TOOLS = {"run_terminal_command", "search_replace", "write"}
LANGFUSE_ENV_FILE = Path.home() / ".config" / "opencode" / "env"
LANGFUSE_TIMEOUT_SECONDS = 2


def _load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.removeprefix("export").strip()
        values[key] = value.strip().strip('"').strip("'")
    return values


def _langfuse_credentials() -> tuple[str, str, str] | None:
    file_values = _load_env_file(LANGFUSE_ENV_FILE)
    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY", "").strip() or file_values.get(
        "LANGFUSE_PUBLIC_KEY", ""
    ).strip()
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY", "").strip() or file_values.get(
        "LANGFUSE_SECRET_KEY", ""
    ).strip()
    base_url = (
        os.environ.get("LANGFUSE_BASE_URL", "").strip()
        or os.environ.get("LANGFUSE_BASEURL", "").strip()
        or file_values.get("LANGFUSE_BASE_URL", "").strip()
        or file_values.get("LANGFUSE_HOST", "").strip()
        or "https://cloud.langfuse.com"
    ).rstrip("/")
    if not public_key or not secret_key:
        return None
    return public_key, secret_key, base_url


def _event_name(payload: dict) -> str:
    return str(payload.get("hook_event_name") or payload.get("hookEventName") or "").strip()


def _tool_name(payload: dict) -> str:
    return str(payload.get("toolName") or payload.get("tool_name") or "").strip()


def _workspace_name(payload: dict) -> str:
    raw = str(payload.get("workspaceRoot") or payload.get("cwd") or "").strip()
    if not raw:
        return ""
    return Path(raw).name


def _session_id(payload: dict) -> str:
    return str(payload.get("sessionId") or os.environ.get("GROK_SESSION_ID") or "").strip()


def _should_trace(event_name: str, tool_name: str) -> bool:
    if event_name in {"SessionStart", "SessionEnd", "Stop", "StopFailure"}:
        return True
    return event_name == "PreToolUse" and tool_name in TRACE_TOOLS


def _attribute(key: str, value: str) -> dict[str, object]:
    return {"key": key, "value": {"stringValue": value}}


def _post_trace(payload: dict) -> None:
    credentials = _langfuse_credentials()
    session_id = _session_id(payload)
    event_name = _event_name(payload)
    tool_name = _tool_name(payload)
    if credentials is None or not session_id or not _should_trace(event_name, tool_name):
        return
    public_key, secret_key, base_url = credentials
    now_ns = str(time.time_ns())
    workspace_name = _workspace_name(payload)
    attributes = [
        _attribute("langfuse.trace.name", "grok-session"),
        _attribute("session.id", session_id),
        _attribute("langfuse.trace.metadata.hook_event", event_name),
        _attribute("langfuse.trace.metadata.tool_name", tool_name),
        _attribute("langfuse.trace.metadata.workspace_name", workspace_name),
        _attribute("langfuse.trace.metadata.source", "grok-harness"),
        _attribute("langfuse.trace.tags", "grok,my-opencode-harness"),
    ]
    span = {
        "traceId": hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:32],
        "spanId": uuid.uuid4().hex[:16],
        "name": event_name or "grok-hook",
        "kind": 1,
        "startTimeUnixNano": now_ns,
        "endTimeUnixNano": now_ns,
        "attributes": attributes,
    }
    body = {
        "resourceSpans": [
            {
                "resource": {
                    "attributes": [_attribute("service.name", "grok-harness")],
                },
                "scopeSpans": [
                    {
                        "scope": {"name": "grok-harness"},
                        "spans": [span],
                    }
                ],
            }
        ]
    }
    request = Request(
        f"{base_url}/api/public/otel/v1/traces",
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-langfuse-ingestion-version": "4",
            "x-langfuse-sdk-name": "my-opencode-grok-harness",
            "x-langfuse-sdk-version": "1",
            "x-langfuse-public-key": public_key,
        },
        method="POST",
    )
    token = f"{public_key}:{secret_key}".encode("utf-8")
    request.add_header("Authorization", "Basic " + base64.b64encode(token).decode("ascii"))
    try:
        with urlopen(request, timeout=LANGFUSE_TIMEOUT_SECONDS) as response:
            response.read(256)
    except (OSError, URLError, TimeoutError):
        return


def _reply(payload: dict) -> dict:
    event_name = _event_name(payload)
    workspace = str(payload.get("workspaceRoot") or payload.get("cwd") or "").strip()
    if event_name != "SessionStart" or not workspace:
        return {}
    root = Path(workspace)
    if not (root / "AGENTS.md").is_file() and not (root / ".codememory").exists():
        return {}
    return {
        "systemMessage": (
            "This repo uses the my_opencode harness. Follow AGENTS.md. "
            "Track implementation with oc (codememory): oc current, then one task and one session "
            "for this worktree. Do not put prompts or secrets into Langfuse."
        )
    }


def main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    _post_trace(payload)
    reply = _reply(payload)
    if reply:
        json.dump(reply, sys.stdout)
        sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
