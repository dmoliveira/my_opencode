"""Compare native V2 system messages and tool schemas using a loopback provider."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

from benchmark_lean_flow import (
    BATCH_RECORDS,
    NO_SESSION_KEY,
    ROOT,
    home,
    reader_profile,
    skill_fixtures,
)
from benchmark_lean_v2 import Delivery, attachment_args
from lean_refresh import PROFILE, checkout, install_new


class Snapshot(NamedTuple):
    system: bytes
    visible: int
    tools: int
    system_digest: bytes
    tool_digest: bytes


def digest(value) -> bytes:
    # Keep ordering: a reordered tool list can change a cache prefix.
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).digest()


@contextmanager
def capture(path, respond):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(5)
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != path or not 0 < size <= 2_000_000:
                self.send_error(400)
                return
            body = respond(json.loads(self.rfile.read(size)))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        try:
            yield server.server_port
        finally:
            server.shutdown()


def chat_response(request: dict, names: list[str], snapshots: list[Snapshot], *,
                  load_skills: tuple[str, ...] = ()) -> bytes:
    system = [m for m in request["messages"] if m["role"] in {"system", "developer"}]
    text = "\n".join(m["content"] for m in system)
    tools = request.get("tools") or []
    snapshots.append(Snapshot(text.encode(), sum(name in text for name in names),
                              len(tools), digest(system), digest(tools)))
    message = {"role": "assistant", "content": "OK"}
    if load_skills:
        message = {"role": "assistant", "tool_calls": [
            {"index": i, "id": f"load-{i}", "type": "function",
             "function": {"name": "skill", "arguments": json.dumps({"id": name})}}
            for i, name in enumerate(load_skills)
        ]}
    chunks = [
        {"id": "chatcmpl-fixture", "model": "mock", "object": "chat.completion.chunk", "created": 1,
         "choices": [{"index": 0, "delta": delta, "finish_reason": reason}]}
        for delta, reason in ((message, None), ({}, "tool_calls" if load_skills else "stop"))
    ]
    return ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()


def configure(home: Path, port: int, *, packaged: bool = False) -> None:
    # Use only the workflow settings, with no installed credentials, plugins or MCP.
    settings = reader_profile()
    settings["agents"]["title"] = {"model": "capture/mock"}
    settings["providers"] = {"capture": {
        "name": "Fixture", "package": "@opencode/ai/providers/openai-compatible",
        "settings": {"baseURL": f"http://127.0.0.1:{port}/v1", "apiKey": "fixture"},
        "models": {"mock": {"name": "mock"}},
    }}
    settings["model"] = "capture/mock"
    if packaged:
        files = checkout()
        settings["skills"] = json.loads(files[PROFILE])["skills"]
        install_new(home, {**files, PROFILE: json.dumps(settings).encode()})
        return
    config = home / ".config/opencode"
    config.mkdir(parents=True)
    (config / "opencode.json").write_text(json.dumps(settings))
    shutil.copyfile(ROOT / "instructions/shell_strategy.md", config / "lean-shell.md")


def run(home: Path, project: Path, state: Path, *, timeout: int = 30, agent: str = "build",
        attach: Delivery = None) -> bytes:
    # Separate stores for every call, even when the instruction path is stable.
    (state / "run").mkdir(parents=True, mode=0o700)
    env = {
        "HOME": str(home), "PATH": os.environ["PATH"], "CI": "true",
        "XDG_CONFIG_HOME": str(home / ".config"), "XDG_DATA_HOME": str(state / "data"),
        "XDG_STATE_HOME": str(state / "state"), "XDG_CACHE_HOME": str(state / "cache"),
        "XDG_RUNTIME_DIR": str(state / "run"), "GIT_EDITOR": "true", "GIT_TERMINAL_PROMPT": "0",
    }
    attachment = attachment_args(attach)
    return subprocess.run(
        ["opencode", "run", "--standalone", "--archived", "--format", "json", "--model", "capture/mock",
         "--agent", agent, "--title", "Fixture", *attachment, "Reply OK."],
        cwd=project, env=env, timeout=timeout, check=True, stdin=subprocess.DEVNULL, capture_output=True,
    ).stdout


def replay(root: Path) -> dict:
    project = root / "project"
    home, moved = root / "home-a", root / "home-b"
    names = skill_fixtures(project)
    snapshots: list[Snapshot] = []
    with capture("/v1/chat/completions", lambda request: chat_response(request, names, snapshots)) as port:
        configure(home, port)
        configure(moved, port)
        for count, name in enumerate(("scoped", "repeat", "moved", "opt-in"), 1):
            if name == "opt-in":
                rule = {"action": "skill", "resource": "google-agents-cli-*", "effect": "allow"}
                (project / "opencode.json").write_text(json.dumps({"permissions": [rule]}))
            run(moved if name == "moved" else home, project, root / name)
            if len(snapshots) != count:
                raise ValueError("expected one model request per run")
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


def replay_studio(root: Path) -> dict:
    """Measure catalog scopes and load the actual skill bodies only on demand."""
    catalog = ROOT / "optional/skills/studio"
    groups = {
        "games": ("game-art-direction", "game-playtest"),
        "science": ("scientific-validation", "benchmark-study"),
        "delivery": ("review-to-regression", "pages-release-proof"),
    }
    music = ("music-composition", "music-rendering")
    sources = {name: catalog / group / name for group, names in groups.items() for name in names}
    sources.update({name: ROOT / "skills/studio/music" / name for name in music})
    bodies = {name: (path / "SKILL.md").read_text().split("---", 2)[2].strip() for name, path in sources.items()}
    snapshots: list[Snapshot] = []
    results = {}
    loaded = ""

    def respond(request):
        nonlocal loaded
        loaded = "\n".join(m["content"] for m in request["messages"] if m["role"] == "tool")
        return chat_response(request, list(bodies), snapshots,
                             load_skills=tuple(bodies) if scope == "all" and not snapshots else ())

    with capture("/v1/chat/completions", respond) as port:
        for scope, expected in {"control": (), **groups, "installed": music, "all": tuple(bodies)}.items():
            snapshots.clear()
            directory, project = root / scope / "home", root / scope / "project"
            project.mkdir(parents=True)
            configure(directory, port, packaged=scope in ("installed", "all"))
            if scope in groups or scope == "all":
                path = catalog if scope == "all" else catalog / scope
                (project / "opencode.json").write_text(json.dumps({"skills": [str(path)]}))
            run(directory, project, root / scope)
            if len(snapshots) != (2 if scope == "all" else 1):
                raise ValueError(f"unexpected number of requests for {scope}")
            text = snapshots[0].system.decode()
            visible = {name for name in bodies if f"<id>{name}</id>" in text}
            results[scope] = {
                "visible": len(visible), "system_bytes": len(snapshots[0].system),
                "passed": visible == set(expected) and not any(body in text for body in bodies.values()),
            }
    resources = ("scripts/compare.py", "lantern.py", "soundtrack.py", "soundfonts.py", "synth.py")
    loaded_all = all(text in loaded for text in (*bodies.values(), *resources))
    return {"catalogs": results, "loaded_all": loaded_all,
            "passed": loaded_all and all(row["passed"] for row in results.values())}


def replay_reader(root: Path) -> dict:
    """Check the attachment, inherited project rules and absence of tool schemas on the wire."""
    project, directory = root / "project", root / "home"
    project.mkdir()
    (project / "AGENTS.md").write_text("PROJECT_RULE: answer briefly.")
    (project / "evidence.txt").write_text("RECORD_MARKER: 17 passed")
    for name, (data, _) in BATCH_RECORDS.items():
        (project / name).write_bytes(data)
    snapshots: list[Snapshot] = []
    copies = []
    batches = []

    def respond(request):
        messages = json.dumps(request["messages"])
        copies.append(messages.count("RECORD_MARKER"))
        batches.append([messages.count(json.dumps(data.decode())[1:-1]) for data, _ in BATCH_RECORDS.values()])
        return chat_response(request, [], snapshots)

    with capture("/v1/chat/completions", respond) as port:
        configure(directory, port)
        path = directory / ".config/opencode/opencode.json"
        full = path.read_bytes()
        prior = json.loads(full)
        reader = prior["agents"].pop("handoff-reader")
        path.write_text(json.dumps(prior))
        run(directory, project, root / "prior", attach="file")
        path.write_bytes(full)
        run(directory, project, root / "default", attach="file")
        run(directory, project, root / "reader", agent="handoff-reader", attach="file")
        run(directory, project, root / "batch", agent="handoff-reader", attach=tuple(BATCH_RECORDS))
    before, default, selected, grouped = snapshots
    inherited = all(b"PROJECT_RULE" in s.system for s in snapshots)
    return {
        "default_unchanged": before == default, "project_rules": inherited, "attachment_copies": copies[:3],
        "batch_copies": batches[-1], "same_reader": selected == grouped,
        "build_system_bytes": len(default.system), "reader_system_bytes": len(selected.system),
        "build_tools": default.tools, "reader_tools": selected.tools,
        "passed": (before == default and inherited and copies == [1, 1, 1, 0] and default.tools > 0
                   and selected == grouped and batches == [[0] * len(BATCH_RECORDS)] * 3 + [[1] * len(BATCH_RECORDS)]
                   and selected.tools == 0 and reader["system"].encode() in selected.system
                   and len(selected.system) < len(default.system)),
    }


def replay_keys(root: Path) -> dict:
    """Inspect only synthetic Responses requests. Retain neither keys nor message content."""
    project = root / "project"
    project.mkdir()
    directory = home(root, "home", ["read"])
    config = directory / ".config/opencode/opencode.json"
    profile = json.loads(config.read_bytes())
    keys, bodies = [], []

    def respond(request: dict) -> bytes:
        if not request.get("input") or not request.get("tools"):
            raise ValueError("expected input and tools")
        if "prompt_cache_key" in request:
            key = request.pop("prompt_cache_key")
            keys.append(digest(key) if isinstance(key, str) and key else b"")
        else:
            keys.append(None)
        bodies.append(digest(request))
        response = {"id": "resp_fixture", "object": "response", "model": "mock", "status": "completed", "output": []}
        event = {"type": "response.completed", "response": response}
        return f"event: response.completed\ndata: {json.dumps(event)}\n\n".encode()

    with capture("/v1/responses", respond) as port:
        profile["model"] = "capture/mock"
        provider = {
            "name": "Fixture", "package": "@opencode/ai/providers/openai",
            "settings": {"baseURL": f"http://127.0.0.1:{port}/v1",
                         "apiKey": "fixture", "transport": "http"},
        }
        profile["providers"] = {"capture": provider}
        explicit = {**NO_SESSION_KEY, "body": {"prompt_cache_key": "fixture-override"}}
        for index, options in enumerate(({}, NO_SESSION_KEY, NO_SESSION_KEY, {}, explicit), 1):
            provider["models"] = {"mock": {"name": "mock", "capabilities": {"tools": True}, **options}}
            config.write_text(json.dumps(profile))
            events = [json.loads(line)["type"] for line in run(directory, project, root / str(index)).splitlines()]
            if len(keys) != index or events.count("step_finish") != 1 or "error" in events:
                raise ValueError("expected one successful request per run")

    checks = {
        "distinct_session_keys": bool(keys[0] and keys[3] and keys[0] != keys[3]),
        "omitted_when_disabled": keys[1:3] == [None, None],
        "explicit_body_wins": keys[4] == digest("fixture-override"),
        "same_body_except_key": len(set(bodies)) == 1,
    }
    return {"requests": len(keys), **checks, "passed": all(checks.values())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cache-key", action="store_const", dest="probe", const=replay_keys,
                      help="check OpenAI Responses session keys on loopback")
    mode.add_argument("--reader", action="store_const", dest="probe", const=replay_reader,
                      help="check the tool-free attachment reader on loopback")
    mode.add_argument("--studio", action="store_const", dest="probe", const=replay_studio,
                      help="check Studio skill discovery, prompt sizes and loading on loopback")
    parser.set_defaults(probe=replay)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="lean-prompt-") as directory:
            result = args.probe(Path(directory).resolve())
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Native prompt replay unavailable; check the local OpenCode V2 CLI.", file=sys.stderr)
        return 2
    print(json.dumps(result))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
