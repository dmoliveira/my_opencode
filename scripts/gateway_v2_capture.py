"""Local capture provider for the V2 adapter smokes."""
from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any


class CaptureState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.paths: list[str] = []
        self.header_names: list[list[str]] = []
        self.authorization_present: list[bool] = []

    def record(
        self,
        path: str,
        payload: dict[str, Any],
        header_names: list[str],
        authorization_present: bool,
    ) -> None:
        with self.lock:
            self.paths.append(path)
            self.requests.append(payload)
            self.header_names.append(header_names)
            self.authorization_present.append(authorization_present)


class CaptureHandler(BaseHTTPRequestHandler):
    server_version = "Wave2Capture/1.0"

    def log_message(self, format: str, *args: object) -> None:
        return

    @property
    def state(self) -> CaptureState:
        return self.server.capture_state  # type: ignore[attr-defined]

    def do_GET(self) -> None:
        if self.path.rstrip("/").endswith("/models"):
            body = json.dumps(
                {
                    "object": "list",
                    "data": [{"id": "mock", "object": "model", "owned_by": "wave2"}],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or "0")
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_error(400)
            return
        if not isinstance(payload, dict):
            self.send_error(400)
            return
        self.state.record(
            self.path,
            payload,
            sorted(str(name).lower() for name in self.headers),
            bool(self.headers.get("Authorization")),
        )

        now = int(time.time())
        chunks = [
            {
                "id": "chatcmpl-wave2",
                "object": "chat.completion.chunk",
                "created": now,
                "model": "mock",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": "MOCK_OK"},
                        "finish_reason": None,
                    }
                ],
            },
            {
                "id": "chatcmpl-wave2",
                "object": "chat.completion.chunk",
                "created": now,
                "model": "mock",
                "choices": [
                    {"index": 0, "delta": {}, "finish_reason": "stop"}
                ],
            },
        ]
        body = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in chunks)
        body += "data: [DONE]\n\n"
        encoded = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def isolated_env(home: Path, audit_path: Path) -> dict[str, str]:
    env = {
        key: value
        for key in ("LANG", "LC_ALL", "LOGNAME", "PATH", "SHELL", "TMPDIR", "USER")
        if (value := os.environ.get(key))
    }
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "CI": "true",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_EDITOR": "true",
            "GIT_PAGER": "cat",
            "PAGER": "cat",
            "GCM_INTERACTIVE": "never",
            "npm_config_offline": "true",
            "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
            "OPENCODE_DISABLE_MODELS_FETCH": "1",
            "OPENCODE_DISABLE_LSP_DOWNLOAD": "1",
            "MY_OPENCODE_GATEWAY_EVENT_AUDIT": "1",
            "MY_OPENCODE_GATEWAY_EVENT_AUDIT_PATH": str(audit_path),
        }
    )
    session_id = os.environ.get("OPENCODE_SESSION_ID", "").strip()
    if session_id:
        env["OPENCODE_SESSION_ID"] = session_id
    return env
