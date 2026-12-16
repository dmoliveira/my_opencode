"""Private V2 terminal, localhost models, real oc and a disposable SQLite graph."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from live_smoke import (
    PLUGIN, PrivateRuntime, ProfileProvider, ProfileState, child_env, make_worktree, preflight, select_command, terminal,
)

sys.path.insert(0, str(PLUGIN.parents[1] / "tests"))
from benchmark_lean_prompt import capture


class Main(ProfileState):
    def answer(self, payload):
        if not self.requests:
            return super().answer(payload)  # A completed, harmless fixture tool.
        self.requests += 1
        if self.requests == 2:
            self.model.arrived.set()
            if not self.model.released.wait(30):
                self.failure = "main gate timed out"
            reply = "Verified the fixture.\n[persistent:done]"
        else:
            self.continuation = json.dumps(payload["messages"])
            reply = "End fixture.\n[persistent:blocked]"
        return {"role": "assistant", "content": reply}, "stop"


def response(text):
    output = {"type": "output_text", "text": text, "annotations": []}
    item = {"id": "msg_test", "type": "message", "role": "assistant", "status": "completed", "content": [output]}
    completed = {"id": "resp_test", "object": "response", "model": "gpt-6-luna", "status": "completed", "output": [item]}
    events = [
        {"type": "response.output_item.added", "output_index": 0, "item": {**item, "content": [], "status": "in_progress"}},
        {"type": "response.output_text.delta", "item_id": "msg_test", "output_index": 0, "content_index": 0, "delta": text},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": completed},
    ]
    return "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode()


def exercise(root):
    for name in ("home", "tmp", "bin", "owner"):
        (root / name).mkdir(parents=True)
    binary = shutil.which("oc")
    if not binary:
        raise RuntimeError("The standalone oc CLI is required.")
    (root / "bin/oc").symlink_to(binary)
    (root / "bin/python3").symlink_to(sys.executable)
    store = root / "owner/.codememory"

    def owner(*args):
        return subprocess.run(
            args, cwd=root / "owner", env=child_env(root), stdin=subprocess.DEVNULL,
            timeout=5, capture_output=True, check=True,
        ).stdout

    side = []
    state = Main("ideas", root, time.monotonic() + 65)

    def respond(request):
        side.append(request)
        state.callback.arrived.set()
        state.callback.released.wait(15)
        return response(json.dumps({
            "priority": "P3", "matches": [], "epic": "Support exports",
            "tasks": [
                {"title": "Build exporter", "goal": "Write CSV output", "after": []},
                {"title": "Wire download button", "goal": "Download exported CSV", "after": [1]},
            ],
        }))

    with ProfileProvider(state) as provider, capture("/v1/responses", respond) as port:
        config = {
            "update": "disable", "snapshots": False, "model": "probe/mock",
            "plugins": [str(PLUGIN), {"package": str(PLUGIN / "idea"), "options": {"autoInit": True}}],
            "permissions": [{"action": "shell", "resource": "*", "effect": "allow"}],
            "providers": {
                "probe": {
                    "name": "Local fixture", "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {"apiKey": "synthetic-only", "baseURL": f"http://127.0.0.1:{provider.server_port}/v1"},
                    "models": {"mock": {"name": "mock", "capabilities": {"tools": True}}},
                },
                "openai": {
                    "package": "@opencode/ai/providers/openai/responses",
                    "settings": {"apiKey": "fixture", "transport": "http", "baseURL": f"http://127.0.0.1:{port}/v1"},
                },
            },
        }
        (root / "owner/opencode.json").write_text(json.dumps(config))
        make_worktree(root, primary="owner", linked="project")
        runtime = PrivateRuntime(shutil.which("opencode"), root, state.deadline)
        worker = threading.Thread(target=provider.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            runtime.start()
            runtime.ready()
            session = runtime.mutate("POST", "/api/session", {
                "location": {"directory": str(root / "project")}, "title": "Synthetic goal",
                "model": {"id": "mock", "providerID": "probe"},
            })["data"]["id"]
            route = f"/api/session/{session}"
            with terminal(runtime, session) as (screen, tmux, slash):
                def tasks(args=""):
                    tmux("send-keys", "-l", f"/tasks {args}")
                    tmux("send-keys", "Enter")

                def click(label):
                    # Send a left click at the actual text, not a fixed sidebar offset.
                    y, line = next((i, line) for i, line in enumerate(screen(label).splitlines(), 1) if label in line)
                    x = line.index(label) + 2
                    tmux("send-keys", "-l", f"\x1b[<0;{x};{y}M\x1b[<0;{x};{y}m")

                slash("status", name="idea")
                screen("No Codememory store yet")
                assert not store.exists() and not side
                slash("continuous 4h MAIN_ONLY")
                if not state.model.arrived.wait(6):
                    raise RuntimeError(state.failure or "main fixture did not run")
                slash("SIDE_ONLY export CSV", name="idea")
                screen("Captured")
                if not state.callback.arrived.wait(5):
                    raise RuntimeError("missing side request")
                screen("Intake  1 processing")
                slash("pending", name="idea")
                intake = screen("Triage in progress")
                assert "SIDE_ONLY" not in intake and "1 processing" in intake
                tmux("send-keys", "Escape")
                screen("Triage in progress", present=False)
                slash("SIDE_ONLY export CSV", name="idea")
                screen("already processing")
                state.callback.released.set()
                screen("P2 created task_1, task_2")
                expanded = screen("▼ Codememory")
                assert "○ Idle" in expanded and "2       2" in expanded and "·       ·" in expanded
                click("▼ Codememory")
                folded = screen("▶ Codememory")
                assert "2 open · 2 ideas" in folded and "○ Idle" not in folded
                select_command(screen, tmux, "Toggle Codememory details")
                screen("▼ Codememory")
                click("/idea pending")
                assert "0 processing" not in screen("Ideas (2)")
                tmux("send-keys", "Escape")
                screen("Ideas (2)", present=False)
                slash("SIDE_ONLY export CSV", name="idea")
                screen("Already tracked")
                slash("status", name="idea")
                screen("P2 task_1 · Next verified milestone")
                slash("pending", name="idea")
                screen("Ideas (2)")
                screen("Waiting for dependency")
                screen("/idea pickup task_1")
                tmux("send-keys", "Escape")
                screen("Ideas (2)", present=False)
                assert store.is_dir() and not (root / "project/.codememory").exists()
                assert not owner("git", "--no-pager", "status", "--porcelain", "--", ".codememory")
                rows = json.loads(owner(binary, "queue", "--label", "idea", "--format", "json"))["items"]
                assert [(r["priority"], r["ready"]) for r in rows] == [("P2", True), ("P2", False)]
                assert rows[0]["epic_id"] == rows[1]["epic_id"] and rows[0]["unlock_count"] == 1
                assert state.requests == 2 and len(side) == 1
                assert side[0]["model"] == "gpt-6-luna" and side[0]["reasoning"]["effort"] == "low"
                assert "SIDE_ONLY" in str(side) and "MAIN_ONLY" not in str(side) and not side[0].get("tools")
                tasks("closed")
                screen("Tasks · closed")
                tmux("send-keys", "C-f")
                screen("Tasks (2)")
                tmux("send-keys", "Escape")
                screen("Tasks (2)", present=False)
                state.model.release()
                runtime.mutate("POST", f"/api/experimental/session/{session}/wait")
                screen("Input needed")
                assert not state.failure and state.requests == 3
                assert "Ready /idea P2" in state.continuation and "task_1" in state.continuation
                assert "task_2" not in state.continuation and "SIDE_ONLY" not in state.continuation
                history = runtime.request("GET", route + "/context")
                assert "SIDE_ONLY" not in str(history) and "Build exporter" not in str(history)
                slash("pending", name="idea")
                screen("Offered · not started")
                tmux("send-keys", "Escape")
                screen("Ideas (2)", present=False)
                slash("read-only", name="permissions")
                screen("Permissions · Read-only")

                # The delivered task must still be visible after its offer is
                # consumed. A different task in the same repo does not belong.
                owner(binary, "done", "task_1", "--note", "Fixture complete")
                owner(binary, "add", "task", "Unrelated task", "--summary", "Details " * 30)
                tasks("session all")
                snapshot = screen("Tasks (2)")
                assert "Unrelated task" not in snapshot and "Build exporter" in snapshot
                tmux("send-keys", "-l", "task_1")
                tmux("send-keys", "Enter")
                detail = screen("Lifetime")
                assert "Opened" in detail and "Closed" in detail and "Write CSV output" in detail
                tmux("send-keys", "Escape")
                screen("Tasks (2)")
                tmux("send-keys", "Escape")
                screen("Tasks (2)", present=False)
                # The permissions toast can cover the top counters briefly.
                screen("▼ Codememory")
                counts = screen("2       1")
                assert "✓ Done" in counts and "1       1" in counts, counts
                (root / "bin/oc").unlink()
                tasks()
                screen("Cannot run oc")
                screen("Unavailable")
                (root / "bin/oc").symlink_to(binary)
                tmux("send-keys", "Enter")
                screen("Unrelated task")
                tmux("send-keys", "C-f")
                screen("Tasks (1)")
                screen("Build exporter")
                tmux("send-keys", "Escape")
                screen("Tasks (1)", present=False)
                tasks("log")
                screen("Codememory failures")
                screen("Cannot run oc")
                assert state.requests == 3 and len(side) == 1
                assert "Build exporter" not in str(runtime.request("GET", route + "/context"))
                tmux("send-keys", "Escape")
                screen("Codememory failures", present=False)
                slash("pickup task_2", name="idea")
                screen("does not allow /idea writes")
                slash("default", name="permissions")
                screen("Session permissions · Default")
                owner(binary, "add", "task", "Old backlog", "--priority", "P3", "--label", "idea")
                slash("pending", name="idea")
                screen("Manual backlog")
                tmux("send-keys", "Escape")
                screen("Ideas (2)", present=False)
                slash("pickup task_4", name="idea")
                screen("Offered task_4")
                runtime.mutate("POST", f"/api/experimental/session/{session}/wait")
                assert state.requests == 4 and len(side) == 1
                assert "oc pickup --task task_4" in state.continuation and "Old backlog" not in state.continuation
        finally:
            state.stop()
            provider.shutdown()
            provider.close_connections()
            worker.join(2)
            runtime.close(time.monotonic() + 5)


if __name__ == "__main__":
    parent = Path(tempfile.gettempdir()).resolve()
    preflight(parent)
    with tempfile.TemporaryDirectory(prefix="idea-", dir=parent) as path:
        exercise(Path(path))
    print("PASS: P2 intake, sidebar counts, folding and shortcuts, pending, checkpoint, /tasks, retry, log and P3 pickup")
