"""Replay long tool-heavy sessions on a loopback V2 provider. No real history or model."""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import NamedTuple

from benchmark_lean_flow import ROOT, home
from benchmark_lean_prompt import run

BATCH = 4
ROUNDS = 24
WINDOW = 272_000
CHECKPOINT = "SUMMARY_OF_SYNTHETIC_CHECKS"


def evidence(root: Path, shared: Path) -> tuple[bytes, bytes]:
    """Use the shared CLI once on a template, then give each log a distinct failure ID."""
    log = root / "watch.log"
    rows = []
    for tick in range(25):
        rows.append("Refreshing checks status every 20 seconds. Press Ctrl+C to quit.\n")
        for index in range(8):
            done = tick >= 17 + index
            status = "fail" if index == 7 else "pass"
            detail = "FAULT0000" if done and status == "fail" else ""
            rows.append(f"test-{index}\t{status if done else 'pending'}\t{tick}s\thttps://example.test/{index}\t{detail}")
    raw = ("\n".join(rows) + "\n").encode()
    log.write_bytes(raw)
    view = subprocess.check_output(
        [sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--view", "ci", "--from-log", str(log)],
        stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10,
    )
    if raw.count(b"FAULT0000") != 1 or view.count(b"FAULT0000") != 1 or b"7 pass" not in view:
        raise ValueError("incomplete CI fixture")
    return raw, view


class Request(NamedTuple):
    summary: bool
    chars: int
    faults: frozenset[int]
    recovered: bool


def capture(ledger: list[Request], batches: list[list[str]]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.connection.settimeout(10)
            length = int(self.headers.get("Content-Length", "0"))
            if self.path != "/v1/chat/completions" or not 0 < length <= 2_000_000:
                self.send_error(400)
                return
            data = json.loads(self.rfile.read(length))
            messages = json.dumps(data["messages"], ensure_ascii=False)
            summary = data["model"] == "summary"
            step = sum(not entry.summary for entry in ledger)
            faults = frozenset(map(int, re.findall(r"FAULT(\d{4})", messages)))
            ledger.append(Request(summary, len(messages), faults, CHECKPOINT in messages))

            delta = {"role": "assistant", "content": "OK"}
            reason = "stop"
            if summary:
                # Never echo tool output or identifiers into the synthetic summary.
                headings = re.findall(r"^## [^\n]{1,45}$", str(data["messages"][-1]["content"]), re.MULTILINE)
                delta["content"] = "\n\n".join(f"{h}\n- {CHECKPOINT}" for h in headings)
            elif step < len(batches):
                delta = {"role": "assistant", "tool_calls": [
                    {"index": i, "id": f"call_{step}_{i}", "type": "function",
                     "function": {"name": "shell", "arguments": json.dumps({"command": command})}}
                    for i, command in enumerate(batches[step])
                ]}
                reason = "tool_calls"
            tokens = len(messages) // 4
            base = {
                "id": "chatcmpl-fixture", "created": 1, "model": data["model"],
                "usage": {"prompt_tokens": tokens, "completion_tokens": 10, "total_tokens": tokens + 10},
            }
            if data.get("stream"):
                chunks = [{**base, "object": "chat.completion.chunk",
                           "choices": [{"index": 0, "delta": part, "finish_reason": end}]}
                          for part, end in ((delta, None), ({}, reason))]
                body = ("".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n").encode()
                self.send_header_body("text/event-stream", body)
            else:
                body = {**base, "object": "chat.completion",
                        "choices": [{"index": 0, "message": delta, "finish_reason": reason}]}
                self.send_header_body("application/json", json.dumps(body).encode())

        def send_header_body(self, kind, body):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def replay(root: Path, sample: bytes, *, background: bool) -> list[Request]:
    project = root / "project"
    project.mkdir(parents=True)
    markers = {}
    for number in range(1, ROUNDS * BATCH + 1):
        path = project / f"check-{number:04d}.log"
        marker = f"FAULT{number:04d}"
        path.write_bytes(sample.replace(b"FAULT0000", marker.encode()))
        markers[f"cat {path.name}"] = marker
    commands = list(markers)
    batches = [commands[i:i + BATCH] for i in range(0, len(commands), BATCH)]
    directory = home(root, "home", [], commands=tuple(commands))
    config = directory / ".config/opencode/opencode.json"
    profile = json.loads(config.read_bytes())
    ledger: list[Request] = []
    with ThreadingHTTPServer(("127.0.0.1", 0), capture(ledger, batches)) as server:
        profile["providers"] = {"capture": {
            "name": "Fixture", "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": f"http://127.0.0.1:{server.server_port}/v1", "apiKey": "fixture"},
            "models": {key: {"name": key, "limit": {"input": WINDOW, "context": WINDOW, "output": 4096},
                             "capabilities": {"tools": True}} for key in ("mock", "summary")},
        }}
        profile["model"] = "capture/mock"
        profile["agents"] = {"compaction": {"model": "capture/summary"}}
        profile["compaction"] = {"background": background}
        config.write_text(json.dumps(profile))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            output = run(directory, project, root / "state", timeout=100)
        finally:
            server.shutdown()
    events = [json.loads(line) for line in output.splitlines() if line]
    calls = [e["part"] for e in events if e["type"] == "tool_use"]
    if len(calls) != len(commands) or any(e["type"] == "error" for e in events):
        raise ValueError("unexpected tool execution")
    # Verify the marker in each actual tool result before measuring what
    # survived in subsequent requests. Count each command exactly once.
    for call in calls:
        state = call["state"]
        marker = markers.pop(state["input"].get("command"), None)
        if not marker or call["tool"] != "shell" or state["status"] != "completed" or marker not in state["output"]:
            raise ValueError("missing diagnostic in tool result")
    return ledger


def summarize(ledger: list[Request]) -> dict:
    turns = [entry for entry in ledger if not entry.summary]
    if len(turns) != ROUNDS + 1:
        raise ValueError("unexpected request count")
    recovered = next((entry for entry in turns if entry.recovered), None)
    visible = frozenset().union(*(entry.faults for entry in turns))
    summaries = frozenset().union(*(entry.faults for entry in ledger if entry.summary))
    if not (visible | summaries) <= set(range(1, ROUNDS * BATCH + 1)):
        raise ValueError("unexpected diagnostic ID")
    return {
        "requests": len(turns),
        "summaries": len(ledger) - len(turns),
        "message_chars": sum(entry.chars for entry in ledger),
        "first_recovered_chars": recovered.chars if recovered else None,
        "faults_at_recovery": len(recovered.faults) if recovered else None,
        "faults_delivered": len(visible),
        "faults_only_in_summary_request": len(summaries - visible),
        "faults_at_end": len(turns[-1].faults),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shared", type=Path, default=(ROOT / "AGENTS.md").resolve().parent)
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="lean-recovery-") as tmp:
            root = Path(tmp).resolve()
            raw, view = evidence(root, args.shared.resolve(strict=True))
            result = {}
            for name, sample, background in (("background", raw, True), ("on_demand", raw, False),
                                             ("filtered", view, True)):
                # Message paths affect serialization. Reuse only the path.
                arm = root / "arm"
                result[name] = summarize(replay(arm, sample, background=background))
                shutil.rmtree(arm)
    except (OSError, ValueError, subprocess.SubprocessError):
        print("Recovery replay unavailable; check OpenCode V2 and the shared runner.", file=sys.stderr)
        return 2
    # Raw losses are observations, not requirements: newer clients may
    # preserve more recent tool output across a checkpoint.
    filtered = result["filtered"]
    passed = (all(result[k]["first_recovered_chars"] for k in ("background", "on_demand"))
              and filtered["faults_at_end"] == ROUNDS * BATCH
              and filtered["message_chars"] < result["background"]["message_chars"])
    print(json.dumps({"passed": passed, "checks": ROUNDS * BATCH, "raw_bytes": len(raw),
                      "filtered_bytes": len(view), **result}))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
