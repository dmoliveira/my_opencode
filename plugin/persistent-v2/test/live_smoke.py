"""Exercise the shipped plugin in a private V2 server with a localhost model."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN.parents[1] / "scripts"))
from gateway_v2_dependency_contract_probe import child_env, native_input, preflight, schema_summary
from gateway_v2_dependency_profile_probe import PrivateRuntime, ProfileProvider, ProfileState


class Model(ProfileState):
    def answer(self, payload):
        if not any(m["role"] == "system" and "Persistent mode (" in str(m["content"]) for m in payload["messages"]):
            return {"role": "assistant", "content": "Ordinary reply"}, "stop"
        self.requests += 1
        return {"role": "assistant", "content": self.reply()}, "stop"

    def reply(self):
        replies = ["Step one.\n[persistent:continue]", "Evidence: both steps passed.\n[persistent:done]",
                   "Waiting.\n[persistent:wait 15m]", "Evidence: fixture is ready.\n[persistent:done]"]
        return replies[self.requests - 1] if self.requests <= len(replies) else "Unexpected turn"


class TimerModel(Model):
    def reply(self):
        if self.requests == 1:
            return "Waiting.\n[persistent:wait 5m]"
        if self.requests == 2:
            self.control.arrived.set()
        if self.requests == 3:
            self.model.arrived.set()
            self.model.released.wait(6)
        return "Evidence: fixture is ready.\n[persistent:done]"


class ParallelModel(Model):
    def reply(self):
        if self.requests == 1:
            self.model.arrived.set()
            self.model.released.wait(25)
            return "Finished.\n[persistent:done]"
        if self.requests == 3:
            return "Checked again.\n[persistent:wait 30m]"
        return "Waiting.\n[persistent:wait 15m]"


class RecoveryModel(Model):
    def reply(self):
        replies = ["Watching.\n[persistent:wait 15m]", "Adjusted.\n[persistent:wait 30m]",
                   "Incomplete reply without a checkpoint.", "Evidence: fixture is ready.\n[persistent:done]"]
        return replies[self.requests - 1] if self.requests <= len(replies) else "Unexpected turn"


class WorktreeModel(Model):
    def answer(self, payload):
        system = [m["content"] for m in payload["messages"] if m["role"] == "system"]
        if "Continuous improvement" not in str(system):
            return {"role": "assistant", "content": "Ordinary reply"}, "stop"
        if not self.requests:
            # The shared fixture runs one local shell command that writes a witness.
            return ProfileState.answer(self, payload)
        self.requests += 1
        if self.requests == 2:
            if not any(m["role"] == "tool" and "PROFILE_BASELINE" in str(m["content"]) for m in payload["messages"]):
                raise RuntimeError("Expected the native tool result")
            reply = "Verified first milestone.\n[persistent:done]"
        elif self.requests == 3:
            self.model.arrived.set()
            self.model.released.wait(8)
            reply = "Waiting for a signal.\n[persistent:wait 10m]"
        else:
            reply = "Need a decision.\n[persistent:blocked]"
        return {"role": "assistant", "content": reply}, "stop"


class PermissionModel(Model):
    """Use the real shell and a fixed witness under the disposable home."""

    phase = ""
    exposed = set()

    def answer(self, payload):
        self.requests += 1
        phase = self.phase
        if not phase:
            raise ValueError("Permission control invoked the model")
        tools = {t["function"]["name"]: t["function"] for t in payload.get("tools", [])}
        if phase == "inspect":
            self.exposed = set(tools)
        elif not any(m.get("tool_call_id") == "probe_" + phase for m in payload["messages"]):
            schema = schema_summary(tools["shell"]["parameters"])
            directory = self.root / ("tmp" if phase in ("external", "outside") else "project")
            args = native_input(schema, f"printf {phase} > {phase}.txt", directory)
            if phase == "late":
                self.model.hold(self.deadline, self.stopped)
            return {"role": "assistant", "tool_calls": [{
                "index": 0, "id": "probe_" + phase, "type": "function",
                "function": {"name": "shell", "arguments": json.dumps(args)},
            }]}, "tool_calls"
        return {"role": "assistant", "content": f"Checked {phase}."}, "stop"


def make_worktree(root, *, primary="project", linked="other"):
    def git(*args):
        subprocess.run(
            ["git", "--no-pager", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", *args],
            cwd=root / primary, env=child_env(root), stdin=subprocess.DEVNULL, timeout=6,
            capture_output=True, check=True,
        )

    git("init", "-q")
    git("add", "--", "opencode.json")
    git("commit", "-qm", "fixture")
    git("worktree", "add", "-q", "--detach", str(root / linked), "HEAD")


# A separate sandbox-only plugin holds prompt preparation behind a localhost
# barrier. Stop must finish before the barrier opens, regardless of machine speed.
HOLD_ADMISSION = """
import { Plugin } from "@opencode/plugin"
export default Plugin.define({ id: "hold-admission", async setup(ctx) {
  await ctx.session.hook("prompt", async ({prompt}) => {
    if (prompt.text !== "4h hold admission") return
    await fetch(ctx.options.url, {
      headers: { Authorization: `Bearer ${ctx.options.key}` },
      signal: AbortSignal.timeout(9000),
    })
  })
}})
"""


# Inject a clock only in the disposable test package. Four hours take 2.4s.
FAST_CLOCK = """
import { Plugin } from "@opencode/plugin"
import { setup } from "./server.ts"
export default Plugin.define({id: "clock-test", setup(ctx) {
  const epoch = Date.now(), rate = 6000
  return setup(ctx, {
    now: () => epoch + (Date.now() - epoch) * rate,
    after(ms, callback) {
      const timer = setTimeout(callback, Math.ceil(ms / rate))
      return () => clearTimeout(timer)
    },
  })
}})
"""


# Use a half-hour offset in the terminal only, independent of the server clock.
TERMINAL_ZONE = "Australia/Adelaide"


def local_clock(timestamp):
    local = datetime.fromtimestamp(timestamp / 1000, ZoneInfo(TERMINAL_ZONE))
    return f"{local.hour % 12 or 12}:{local:%M} {'am' if local.hour < 12 else 'pm'} {local:%Z}"


@contextmanager
def terminal(runtime, session):
    """Drive the real terminal on a disposable tmux socket."""
    root = runtime.root
    env = dict(child_env(root), OPENCODE_PASSWORD=runtime.password, TERM="xterm-256color", TZ=TERMINAL_ZONE)
    binary = shutil.which("tmux")
    if not binary:
        raise RuntimeError("--tui requires tmux")

    def tmux(*args, check=True):
        return subprocess.run(
            [binary, "-S", str(root / "t"), "-f", "/dev/null", *args],
            cwd=root / "project", env=env, stdin=subprocess.DEVNULL,
            check=check, capture_output=True, text=True, timeout=5,
        ).stdout

    def screen(needle, present=True, *, copies=1):
        until = time.monotonic() + 8
        while time.monotonic() < until:
            pane = tmux("capture-pane", "-p")
            if (pane.count(needle) >= copies) == present:
                return pane
            time.sleep(0.1)
        raise RuntimeError(f"TUI did not {'show' if present else 'hide'} {needle}")

    def slash(arguments="", *, name="persistent"):
        tmux("send-keys", "-l", "/" + name)
        suggestion = {"permissions": "Session permissions · default", "idea": "Capture an idea ·"}.get(name, "Persistent goal ·")
        screen(suggestion)
        tmux("send-keys", "Enter")
        # Selecting the completion and submitting it are separate UI actions.
        screen(suggestion, present=False)
        if arguments:
            tmux("send-keys", "-l", " " + arguments)
        tmux("send-keys", "Enter")

    try:
        tmux("new-session", "-d", "-x", "140", "-y", "40", runtime.binary,
             "--server", f"http://127.0.0.1:{runtime.port}", "--session", session, str(root / "project"))
        screen("Synthetic goal")
        yield screen, tmux, slash
    finally:
        tmux("kill-server", check=False)


def select_command(screen, tmux, title):
    tmux("send-keys", "C-p")
    screen("Search commands")  # The palette must own the input before typing.
    tmux("send-keys", "-l", title)
    # The unfiltered list can already contain the title. Require the query too.
    screen(title, copies=2)
    tmux("send-keys", "Enter")


def check_picker(screen, tmux, slash):
    # The session title can render before the location's commands are ready.
    tmux("send-keys", "-l", "/per")
    screen("Persistent goal ·")
    screen("Session permissions · default")
    tmux("send-keys", "C-u")
    screen("Persistent goal ·", present=False)

    # "persistent" alone also matches the permission action's plugin ID.
    select_command(screen, tmux, "Show persistent goals")
    screen("None in this directory")
    slash()
    menu = screen("maximum duration")
    if not all(option in menu for option in ("4 hours", "12 hours", "24 hours", "48 hours", "7 days")):
        raise RuntimeError("Missing duration option")
    tmux("send-keys", "Down", "Down", "Enter")
    choices = screen("choose a mode")
    if not all(option in choices for option in ("Continuous", "Goal", "Monitor")):
        raise RuntimeError("Missing execution mode")
    tmux("send-keys", "Down", "Enter")
    screen("What should be true")
    tmux("send-keys", "-l", "Finish the two steps")
    tmux("send-keys", "Enter")
    screen("Goal finished.")


def check_switcher(screen, tmux, slash):
    screen("4h · active")
    slash("list")
    menu = screen("Persistent goals · 2")
    if not all(item in menu for item in ("Active", "Resting", "Independent monitor", "check in 15m")):
        raise RuntimeError("Missing parallel goal details")
    tmux("send-keys", "-l", "Independent")
    tmux("send-keys", "Enter")
    screen("12h · resting")
    slash()
    screen("Check now")
    tmux("send-keys", "Enter")
    screen("check in 30m")


def clock_status(runtime, session, folder="project"):
    rpc = "/api/rpc/my-opencode-persistent/status?" + urlencode({"location[directory]": str(runtime.root / folder)})
    return runtime.request("POST", rpc, {"input": {"sessionID": session}})["output"]


def check_permissions(runtime, state, session, other):
    route = f"/api/session/{session}"

    def prompt(phase):
        state.phase = phase
        runtime.mutate("POST", route + "/prompt", {"text": "Exercise " + phase})

    with terminal(runtime, session) as (screen, tmux, slash):
        slash(name="permissions")
        menu = screen("Permissions · this session")
        if not all(option in menu for option in ("Default", "Read-only", "Auto", "Full access", "Deny prompts", "Global permissions")):
            raise RuntimeError("Missing permission option")
        tmux("send-keys", "Down", "Enter")
        screen("Permissions · Read-only · /permissions")
        prompt("inspect")
        screen("Checked inspect.")
        if not {"read", "glob", "grep"} <= state.exposed or {"shell", "edit", "write", "execute", "subagent"} & state.exposed:
            raise RuntimeError("Read-only tool set is incorrect")

        slash("auto", name="permissions")
        screen("Permissions · Auto · /permissions")
        prompt("routine")
        screen("Checked routine.")
        if (runtime.root / "project/routine.txt").read_text() != "routine":
            raise RuntimeError("Auto did not approve the shell request")

        state.phase = "external"
        tmux("send-keys", "-l", "Exercise external")
        tmux("send-keys", "Enter")
        screen("Allow once")
        tmux("send-keys", "Enter")
        screen("Checked external.")
        if (runtime.root / "tmp/external.txt").read_text() != "external":
            raise RuntimeError("Auto did not preserve an external-directory prompt")

        select_command(screen, tmux, "Change session permissions")
        screen("Permissions · this session")
        tmux("send-keys", "-l", "Full access")
        screen("Full access", copies=2)
        tmux("send-keys", "Enter")
        screen("Permissions · Full access · /permissions")
        if clock_status(runtime, other) != {"state": "off"}:
            raise RuntimeError("Permission grant reached another session")

        slash(name="permissions")
        screen("Global permissions")
        tmux("send-keys", "-l", "Global permissions")
        screen("Global permissions", copies=2)
        tmux("send-keys", "Enter")
        screen("Global permissions · all projects")
        # The session indicator and option already say "Full access". Wait
        # for the lowercase search query before accepting the filtered row.
        tmux("send-keys", "-l", "full access")
        screen("full access")
        tmux("send-keys", "Enter")
        screen("This session overrides it")
        slash("default", name="permissions")
        screen("Permissions · Full access (global) · /permissions")
        prompt("outside")
        screen("Checked outside.")
        if (runtime.root / "tmp/outside.txt").read_text() != "outside":
            raise RuntimeError("Full access did not approve the external directory")
        for denied in ("denied", "policy"):
            prompt(denied)
            screen(f"Checked {denied}.")
            if (runtime.root / f"project/{denied}.txt").exists():
                raise RuntimeError("Full access overrode a configured denial")

        # The model has already seen a shell tool. Downgrade access before
        # its response arrives and ensure the pending call is also blocked.
        prompt("late")
        try:
            if not state.model.arrived.wait(4):
                raise RuntimeError("The held model request did not start")
            runtime.mutate("POST", route + "/command", {"name": "permissions", "text": "global read-only"})
            screen("Permissions · Read-only (global) · /permissions")
        finally:
            state.model.release()
        screen("Checked late.")
        if (runtime.root / "project/late.txt").exists():
            raise RuntimeError("Late tool bypassed Read-only")

        slash("global default", name="permissions")
        screen("Global permissions · Default")
        screen("Permissions · Read-only (global) · /permissions", present=False)
        prompt("restored")
        screen("Allow once")
        tmux("send-keys", "Enter")
        screen("Checked restored.")
        if (runtime.root / "project/restored.txt").read_text() != "restored" or state.failure or state.requests != 15:
            raise RuntimeError("Default did not restore the original approval prompt")
        slash("global deny", name="permissions")
        screen("Permissions · Deny prompts (global) · /permissions")


def check_global_restart(runtime, state, session):
    """A cold server, a new project, and a terminal left open in the original one."""
    runtime.start()
    runtime.ready()
    peer = runtime.mutate("POST", "/api/session", {
        "location": {"directory": str(runtime.root / "peer")}, "title": "New project",
    })["data"]
    if peer["projectID"] == runtime.request("GET", f"/api/session/{session}")["data"]["projectID"]:
        raise RuntimeError("Expected two independent projects")

    def change(text):
        runtime.mutate("POST", f"/api/session/{peer['id']}/command", {"name": "permissions", "text": text})

    change("status")
    if clock_status(runtime, peer["id"], "peer").get("globalAccess") != "deny":
        raise RuntimeError("New project did not inherit the saved global choice")
    with terminal(runtime, session) as (screen, tmux, slash):
        screen("Permissions · Deny prompts (global) · /permissions")
        slash("global", name="permissions")
        screen("Global permissions · all projects")
        change("global allow")
        tmux("send-keys", "-l", "Auto")
        screen("Auto", copies=2)
        tmux("send-keys", "Enter")
        screen("Permissions changed. Reopen")
        screen("Permissions · Full access (global) · /permissions")
        change("global default")
        screen("Permissions · Full access (global) · /permissions", present=False)
    if state.requests != 15 or state.failure:
        raise RuntimeError("Permission controls invoked the model")


def exercise(runtime, state, tui):
    runtime.start()
    runtime.ready()
    directory = str(state.root / "project")

    def create(title):
        return runtime.mutate("POST", "/api/session", {
            "location": {"directory": directory},
            "title": title, "model": {"id": "mock", "providerID": "probe"},
        })["data"]["id"]

    session = create("Synthetic goal")
    route = f"/api/session/{session}"

    def command(text, wait=True, target=session):
        runtime.mutate("POST", f"/api/session/{target}/command", {"name": "persistent", "text": text})
        if wait:
            settle(target)

    def settle(target=session):
        runtime.mutate("POST", f"/api/experimental/session/{target}/wait")

    if isinstance(state, PermissionModel):
        check_permissions(runtime, state, session, create("Independent session"))
        return (session,)

    if isinstance(state, WorktreeModel):
        runtime.mutate("POST", route + "/command", {"name": "permissions", "text": "auto"})
        command("continuous 12h improve the fixture", wait=False)
        try:
            if not state.model.arrived.wait(5):
                raise RuntimeError("A completed milestone ended Continuous mode")
            initial = clock_status(runtime, session)
            if initial["iteration"] != 2 or initial["milestones"] != 1:
                raise RuntimeError("Missing evidence-backed progress")
            runtime.mutate("POST", route + "/move", {"directory": str(runtime.root / "other")})
        finally:
            state.model.release()
        settle()
        # A separate native prompt should remain independent of the plugin's
        # wake, including when the goal pauses. This server is private.
        schedule = runtime.mutate("POST", "/api/experimental/automation", {
            "sessionID": session, "name": "Later fixture check",
            "trigger": {"type": "at", "at": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()},
            "action": {"type": "prompt", "prompt": "Native check", "to": {"session": session}},
        })["data"]
        with terminal(runtime, session) as (screen, _, slash):
            screen("Permissions · Auto · /permissions")
            screen("Continuous · 12h · resting")
            screen("Iteration 2 · 1 milestone")
            moved = clock_status(runtime, session, "other")
            if (clock_status(runtime, session)["state"] != "off" or moved["deadline"] != initial["deadline"]
                    or moved["mode"] != "continuous" or state.requests != 3):
                raise RuntimeError("Move duplicated work or changed the original window")
            slash("wake")
            screen("Continuous · 12h · paused")
            screen("Input needed")
            slash("status")
            screen("Separate scheduled prompts: 1")
            screen(local_clock(schedule["nextDueAt"]))
            schedules = runtime.request("GET", f"/api/experimental/automation?sessionID={session}")["data"]
            if len(schedules) != 1 or schedules[0]["id"] != schedule["id"] or schedules[0]["status"] != "active":
                raise RuntimeError("Native schedule was lost or duplicated")
            if state.requests != 4 or state.failure:
                raise RuntimeError("Worktree did not receive the next iteration exactly once")
        return

    if isinstance(state, RecoveryModel):
        state.expected_callback_disconnect = True
        with ThreadPoolExecutor(max_workers=1) as pool:
            held = pool.submit(command, "4h hold admission", False)
            try:
                if not state.callback.arrived.wait(4):
                    raise RuntimeError("The admission hook did not receive the prompt")
                command("stop", wait=False)
                held.result(timeout=3)
            finally:
                state.callback.release()
        settle()
        if clock_status(runtime, session)["state"] != "off" or state.requests:
            raise RuntimeError("Stop left a pending goal or invoked the model")

        runtime.mutate("POST", route + "/command", {"name": "permissions", "text": "read-only"})
        command("24h watch the fixture")
        before = clock_status(runtime, session)
        runtime.mutate("POST", route + "/prompt", {"text": "Change the interval to 30 minutes."})
        settle()
        after = clock_status(runtime, session)
        if (before["state"] != "resting" or after["state"] != "resting" or
                after["wake"] <= before["wake"] or after["deadline"] != before["deadline"] or state.requests != 2):
            raise RuntimeError("Steering did not replace the wake within the original window")
        return session, after["deadline"]

    if isinstance(state, ParallelModel):
        other = create("Independent monitor")
        command("4h held request", wait=False)
        if not state.model.arrived.wait(3):
            raise RuntimeError("The first goal did not start")
        command("12h monitor", target=other)
        deadlines = {}
        for sid, expected in ((session, ("4h", "active")), (other, ("12h", "resting"))):
            status = clock_status(runtime, sid)
            if (status["preset"], status["state"]) != expected:
                raise RuntimeError("The sessions do not have independent clocks")
            deadlines[sid] = status["deadline"]

        with terminal(runtime, session) if tui else nullcontext() as ui:
            if ui:
                check_switcher(*ui)
                settle(other)
            # Keep the terminal connected across reload. Both timers must visibly
            # pause, but only the held model request should be interrupted.
            runtime.mutate("POST", "/api/location/reload")
            settle()
            if ui:
                screen, _, slash = ui
                screen("12h · paused")
                screen("/persistent resume")
                slash("status")
                # The status notification and persistent indicator must agree.
                screen(local_clock(deadlines[other]), copies=2)
            for sid, deadline in deadlines.items():
                status = clock_status(runtime, sid)
                if status["state"] != "paused" or status["deadline"] != deadline:
                    raise RuntimeError("Reload lost a timer or changed its deadline")
        outcomes = [runtime.request("GET", f"/api/session/{sid}")["data"].get("outcome")
                    for sid in (session, other)]
        expected_requests = 3 if tui else 2
        if outcomes != ["interrupted", "succeeded"] or state.requests != expected_requests or state.failure:
            raise RuntimeError("Reload did not safely pause both goals")
        return

    if isinstance(state, TimerModel):
        command("24h watch the fixture")
        if not state.control.arrived.wait(3):
            raise RuntimeError("The resting goal did not wake")
        settle()
        command("4h blocked model", wait=False)
        if not state.model.arrived.wait(2):
            raise RuntimeError("The held model request did not start")
        settle()
        if state.requests != 3 or runtime.request("GET", route)["data"].get("outcome") != "interrupted":
            raise RuntimeError("The deadline did not interrupt the held request")
        return

    with terminal(runtime, session) if tui else nullcontext() as ui:
        if ui:
            check_picker(*ui)
        else:
            command("24h Finish the two steps")
        if state.requests != 2:
            raise RuntimeError(f"Expected one same-execution continuation, got {state.requests} model calls")
        command("monitor 7d every 15m watch the fixture")
        if runtime.request("GET", route)["data"].get("outcome") != "succeeded":
            raise RuntimeError("Resting session is not eligible to wake")
        if ui:
            screen, tmux, slash = ui
            screen("Monitor · 7d · resting")
            screen("check in 15m")
            timing = clock_status(runtime, session)
            screen(local_clock(timing["wake"]))
            screen(local_clock(timing["deadline"]))
            slash()
            screen("Check now")
            tmux("send-keys", "Down", "Down")
        command("pause")
        if state.requests != 3:
            raise RuntimeError("Rest or pause made an unexpected request")
        if ui:
            screen("7d · paused")
            # The menu predates the external pause. Its Stop must not apply.
            tmux("send-keys", "Enter")
            screen("Goal changed or unavailable")
        command("resume")
        if state.requests != 4 or state.failure:
            raise RuntimeError("Resume did not finish the resting goal")
        if ui:
            screen("∞ Monitor", present=False)
    messages = runtime.request("GET", route + "/message?order=asc&limit=30")["data"]
    if [m["text"] for m in messages if m["type"] == "user"] != [
        "goal 24h Finish the two steps" if tui else "24h Finish the two steps", "monitor 7d every 15m watch the fixture"
    ]:
        raise RuntimeError("Goal prompt or selected duration changed")
    if [m["type"] for m in messages if m["type"] in ("user", "synthetic", "assistant")] != [
        "user", "assistant", "synthetic", "assistant", "user", "assistant", "synthetic", "assistant"
    ]:
        raise RuntimeError("Unexpected conversation or control turns")


def check_restart(runtime, state, session, deadline):
    runtime.start()
    runtime.ready()
    route = f"/api/session/{session}"

    def command(text):
        runtime.mutate("POST", route + "/command", {"name": "persistent", "text": text})
        runtime.mutate("POST", f"/api/experimental/session/{session}/wait")
        return clock_status(runtime, session)

    def paused(status):
        return (status["state"] == "paused" and status["preset"] == "24h"
                and status["deadline"] == deadline and status.get("access") == "read-only")

    if not paused(command("status")) or state.requests != 2:
        raise RuntimeError("Server restart changed the deadline or resumed work automatically")
    if not paused(command("resume")) or state.requests != 3:
        raise RuntimeError("An incomplete response did not pause the goal")
    if command("resume") != {"state": "off", "access": "read-only"} or state.requests != 4 or state.failure:
        raise RuntimeError("Resumed goal did not finish cleanly")
    messages = runtime.request("GET", route + "/message?order=asc&limit=30")["data"]
    if [m["text"] for m in messages if m["type"] == "user"] != [
        "24h watch the fixture", "Change the interval to 30 minutes."
    ]:
        raise RuntimeError("A cancelled prompt leaked into the session or steering was lost")


def check_ultra(binary, root, package):
    """Exercise native variant resolution, including a project override applied after transforms."""
    sys.path.insert(0, str(PLUGIN.parents[1] / "tests"))
    from benchmark_lean_prompt import capture

    observed = []

    def respond(request):
        instructions = str(request.get("instructions")) + str(request.get("input"))
        observed.append((request["model"], request["reasoning"]["effort"], "Ultra:" in instructions))
        response = {"id": "resp_fixture", "object": "response", "model": request["model"],
                    "status": "completed", "output": []}
        event = {"type": "response.completed", "response": response}
        return f"event: response.completed\ndata: {json.dumps(event)}\n\n".encode()

    with capture("/v1/responses", respond) as port:
        config = {
            "update": "disable", "snapshots": False, "plugins": [str(package)],
            "providers": {"openai": {
                "package": "@opencode/ai/providers/openai/responses",
                "settings": {"apiKey": "fixture", "transport": "http", "baseURL": f"http://127.0.0.1:{port}/v1"},
                "models": {"gpt-6.1-sol": {"variants": [{"id": "ultra", "settings": {"reasoningEffort": "low"}}]}},
            }},
        }
        (root / "project/opencode.json").write_text(json.dumps(config))
        for model, variant, effort, guidance in [
            ("gpt-6.2-sol", "ultra", "xhigh", True),
            ("gpt-6-sol", "ultra", "max", True),
            ("gpt-6.2-sol", "max", "max", False),
            ("gpt-6.1-sol", "ultra", "low", False),
        ]:
            observed.clear()
            result = subprocess.run(
                [binary, "run", "--standalone", "--archived", "--format", "json", "--agent", "build",
                 "--model", f"openai/{model}#{variant}", "--title", "Fixture", "Reply OK."],
                cwd=root / "project", env=child_env(root), stdin=subprocess.DEVNULL,
                capture_output=True, timeout=20, check=True,
            )
            events = [json.loads(line)["type"] for line in result.stdout.splitlines()]
            if observed != [(model, effort, guidance)] or events.count("step_finish") != 1 or "error" in events:
                raise RuntimeError(f"Unexpected {model}#{variant} request: {observed}")
    print("PASS: Ultra, Max and project override (4 local Responses requests)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tui", action="store_true")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--accelerated", action="store_true")
    group.add_argument("--parallel", action="store_true")
    group.add_argument("--recovery", action="store_true")
    group.add_argument("--worktree", action="store_true", help="move a live Continuous session (requires tmux)")
    group.add_argument("--permissions", action="store_true", help="exercise session and global permissions (requires tmux)")
    group.add_argument("--ultra", action="store_true", help="verify GPT variants against a local Responses endpoint")
    args = parser.parse_args()
    if args.tui and (args.accelerated or args.recovery or args.ultra):
        parser.error("--tui supports the basic and --parallel cases")
    parent = Path(tempfile.gettempdir()).resolve()
    preflight(parent)
    binary = shutil.which("opencode")
    if not binary:
        raise RuntimeError("OpenCode V2 is required")
    with tempfile.TemporaryDirectory(prefix="persist-", dir=parent) as temp:
        root = Path(temp)
        for name in ("home", "bin", "tmp", "project"):
            (root / name).mkdir()
        # Test the operator install, without devDependencies or a build step.
        package = root / "persistent"
        shutil.copytree(PLUGIN / "src", package / "src")
        shutil.copy(PLUGIN / "package.json", package)
        if args.ultra:
            return check_ultra(binary, root, package)
        model = ParallelModel if args.parallel else RecoveryModel if args.recovery else Model
        if args.worktree:
            model = WorktreeModel
        if args.permissions:
            model = PermissionModel
        if args.accelerated:
            model = TimerModel
            (package / "src/clock.ts").write_text(FAST_CLOCK)
            manifest = package / "package.json"
            metadata = json.loads(manifest.read_text())
            metadata["exports"]["."] = "./src/clock.ts"
            manifest.write_text(json.dumps(metadata))
        state = model("persistent", root, time.monotonic() + (45 if args.permissions else 30))
        with ProfileProvider(state) as provider:
            config = {
                "update": "disable", "snapshots": False, "model": "probe/mock",
                "plugins": [str(package)],
                "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
                "providers": {"probe": {
                    "name": "Local fixture", "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {"apiKey": "synthetic-only", "baseURL": f"http://127.0.0.1:{provider.server_port}/v1"},
                    "models": {"mock": {"name": "mock", "capabilities": {"tools": False}}},
                }},
            }
            if args.recovery:
                gate = root / "hold-admission"
                gate.mkdir()
                (gate / "index.ts").write_text(HOLD_ADMISSION)
                config["plugins"].append({"package": str(gate), "options": {
                    "url": f"http://127.0.0.1:{provider.server_port}/callback", "key": state.control_key,
                }})
            if args.worktree:
                config["automations"] = True
                config["providers"]["probe"]["models"]["mock"]["capabilities"]["tools"] = True
                config["permissions"] = [{"action": "shell", "resource": "*", "effect": "ask"}]
            if args.permissions:
                config["providers"]["probe"]["models"]["mock"]["capabilities"]["tools"] = True
                config["permissions"] = [
                    {"action": "shell", "resource": "*", "effect": "ask"},
                    {"action": "external_directory", "resource": "*", "effect": "ask"},
                    {"action": "shell", "resource": "printf denied*", "effect": "deny"},
                ]
                config["policies"] = [{"action": "tool.use", "resource": "shell:printf policy*", "effect": "deny"}]
            (root / "project/opencode.json").write_text(json.dumps(config))
            if args.permissions:
                (root / "peer").mkdir()
                shutil.copy(root / "project/opencode.json", root / "peer")
                make_worktree(root)
            if args.worktree:
                make_worktree(root)
            runtime = PrivateRuntime(binary, root, state.deadline)
            worker = threading.Thread(target=provider.serve_forever, args=(0.05,), daemon=True)
            worker.start()
            try:
                restart = exercise(runtime, state, args.tui)
                if restart:
                    runtime.close(time.monotonic() + 5)
                    runtime = PrivateRuntime(binary, root, state.deadline)
                    if args.permissions:
                        check_global_restart(runtime, state, *restart)
                    else:
                        check_restart(runtime, state, *restart)
            finally:
                state.stop()
                provider.shutdown()
                provider.close_connections()
                worker.join(2)
                runtime.close(time.monotonic() + 5)
    if model is TimerModel:
        print("PASS: timed wake and deadline interruption (6000x clock, 3 local model requests)")
    elif model is ParallelModel:
        print(f"PASS: independent sessions across reload ({state.requests} local model requests)")
    elif model is RecoveryModel:
        print("PASS: cancelled admission, steering, process restart and explicit recovery (4 local model requests)")
    elif model is WorktreeModel:
        print("PASS: Continuous milestone, active worktree handoff, rest, wake and blocker (4 local model requests)")
    elif model is PermissionModel:
        print("PASS: session and global permissions, denials, late tool, reset, restart and live cross-project updates (15 local model requests)")
    else:
        print("PASS: continue, finish, rest, pause and resume in one session (4 local model requests)")


if __name__ == "__main__":
    main()
