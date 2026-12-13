"""Compare native V2 system messages and tool schemas using a loopback provider."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

from benchmark_lean_flow import ROOT, render, skill_fixtures


class Snapshot(NamedTuple):
    system: bytes
    visible: int
    tools: int
    system_digest: bytes
    tool_digest: bytes


def digest(value) -> bytes:
    # Keep ordering: a reordered tool list can change a cache prefix.
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).digest()


def capture(names: list[str], snapshots: list[Snapshot]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/v1/chat/completions" or not 0 < size <= 2_000_000:
                self.send_error(400)
                return
            request = json.loads(self.rfile.read(size))
            system = [m for m in request["messages"] if m["role"] in {"system", "developer"}]
            text = "\n".join(m["content"] for m in system)
            tools = request["tools"]
            snapshots.append(Snapshot(text.encode(), sum(name in text for name in names),
                                      len(tools), digest(system), digest(tools)))
            chunks = [
                {"id": "chatcmpl-fixture", "model": "mock", "object": "chat.completion.chunk", "created": 1,
                 "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
                for delta, reason in (({"role": "assistant", "content": "OK"}, None), ({}, "stop"))
            ]
            body = ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def configure(home: Path, port: int) -> None:
    config = home / ".config/opencode"
    config.mkdir(parents=True)
    # Use only the workflow settings, with no installed credentials, plugins or MCP.
    profile = render()
    settings = {k: profile[k] for k in ("permissions", "commands", "instructions", "tool_output", "default_agent")}
    settings["agents"] = {"reviewer": profile["agents"]["reviewer"], "title": {"model": "capture/mock"}}
    settings["providers"] = {"capture": {
        "name": "Fixture", "package": "@opencode/ai/providers/openai-compatible",
        "settings": {"baseURL": f"http://127.0.0.1:{port}/v1", "apiKey": "fixture"},
        "models": {"mock": {"name": "mock"}},
    }}
    settings["model"] = "capture/mock"
    (config / "opencode.json").write_text(json.dumps(settings))
    shutil.copyfile(ROOT / "instructions/shell_strategy.md", config / "lean-shell.md")


def run(home: Path, project: Path, state: Path, *, timeout: int = 30) -> bytes:
    # Separate stores for every call, even when the instruction path is stable.
    (state / "run").mkdir(parents=True, mode=0o700)
    env = {
        "HOME": str(home), "PATH": os.environ["PATH"], "CI": "true",
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(state / "data"),
        "XDG_STATE_HOME": str(state / "state"), "XDG_CACHE_HOME": str(state / "cache"),
        "XDG_RUNTIME_DIR": str(state / "run"), "GIT_EDITOR": "true", "GIT_TERMINAL_PROMPT": "0",
    }
    return subprocess.run(
        ["opencode", "run", "--standalone", "--archived", "--format", "json", "--model", "capture/mock",
         "--agent", "build", "--title", "Fixture", "Reply OK."],
        cwd=project, env=env, timeout=timeout, check=True, stdin=subprocess.DEVNULL, capture_output=True,
    ).stdout


def replay(root: Path) -> dict:
    project = root / "project"
    home, moved = root / "home-a", root / "home-b"
    names = skill_fixtures(project)
    snapshots: list[Snapshot] = []
    with ThreadingHTTPServer(("127.0.0.1", 0), capture(names, snapshots)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            configure(home, server.server_port)
            configure(moved, server.server_port)
            for count, name in enumerate(("scoped", "repeat", "moved", "opt-in"), 1):
                if name == "opt-in":
                    rule = {"action": "skill", "resource": "google-agents-cli-*", "effect": "allow"}
                    (project / "opencode.json").write_text(json.dumps({"permissions": [rule]}))
                run(moved if name == "moved" else home, project, root / name)
                if len(snapshots) != count:
                    raise ValueError("expected one model request per run")
        finally:
            server.shutdown()
    scoped, repeat, relocated, enabled = snapshots
    same_tools = all(s.tool_digest == scoped.tool_digest for s in snapshots)
    return {
        "scoped_system_bytes": len(scoped.system),
        "opt_in_system_bytes": len(enabled.system),
        "scoped_skills": scoped.visible,
        "opt_in_skills": enabled.visible,
        "tools": scoped.tools,
        "same_system_on_repeat": scoped.system_digest == repeat.system_digest,
        "same_tools": same_tools,
        "moved_home_common_prefix_bytes": len(os.path.commonprefix([scoped.system, relocated.system])),
        "moved_home_changed_only_paths": (relocated.system != scoped.system and
                                         relocated.system.replace(os.fsencode(moved), os.fsencode(home)) == scoped.system),
        "passed": (scoped == repeat and scoped.visible == relocated.visible == 0 and enabled.visible == len(names)
                   and 0 < len(scoped.system) < len(enabled.system) and scoped.tools > 0 and same_tools),
    }


def main() -> int:
    try:
        with tempfile.TemporaryDirectory(prefix="lean-prompt-") as directory:
            result = replay(Path(directory).resolve())
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Native prompt replay unavailable; check the local OpenCode V2 CLI.", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
