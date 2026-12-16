"""Replay OpenAI Responses in a private OpenCode V2 with a fixture Codex."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import wave

PLUGIN = Path(__file__).resolve().parents[1]
ROOT = PLUGIN.parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
from benchmark_lean_prompt import capture
from gateway_v2_dependency_contract_probe import child_env, preflight

PROMPT = "Amber reading light, cozy library"
IMAGE = 'return tools.assets.image({path:"assets/hero.png",prompt:"' + PROMPT + '",size:"1536x1024"})'
SEARCH = 'return search({namespace:"assets"})'
LOOKUP = 'return search("assets.image")'
SHELL = f"codex-image generate --provider codex --prompt '{PROMPT}' --output-dir assets --name hero --size 1536x1024 --json"

# The same fixture accepts the real Rust CLI's private request, or stands
# in for the CLI in CI. Neither mode can reach a real Codex login.
FIXTURE = r'''#!/usr/bin/env python3
import base64, json, os, sys
from pathlib import Path
args = sys.argv
if args[1] == "exec":
    request = json.loads((Path(args[args.index("-C")+1]) / "request.json").read_text())
    output = Path(request["artifact_path"])
    prompt = request["prompt"]
    assert request["size"] == "1536x1024" and request["format"] == "png"
else:
    assert args[1] == "generate" and args[args.index("--provider")+1] == "codex"
    prompt = Path(args[args.index("--prompt-file")+1]).read_text()
    output = Path("asset.png")
assert "OPENAI_API_KEY" not in os.environ
with (Path.home() / "calls").open("a") as log:
    print(prompt, file=log)
output.write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGMwaPj/HwAFQgKv8Qz/1QAAAABJRU5ErkJggg=="))
if args[1] == "generate":
    print(json.dumps({"ok":True,"schema_version":4,"status":"success","exit_code":0,"outputs":[str(output)],
                      "request":{"provider":"codex","attempted":True,"image_count":1}}))
'''


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def respond(index, command):
    """Stream exactly one scripted tool call or a final answer."""
    call = f"call_{index}"
    item = {"status": "completed"}
    if command is None:
        item.update(id="msg_done", type="message", role="assistant",
                    content=[{"type": "output_text", "text": "Done.", "annotations": []}])
        field, delta, kind = "content", "Done.", "output_text"
    elif command.startswith("codex-image"):
        item.update(id=f"fc_{index}", type="function_call", name="shell", call_id=call,
                    arguments=encode({"command": command}))
        field, delta, kind = "arguments", item["arguments"], "function_call_arguments"
    else:
        item.update(id=f"ctc_{index}", type="custom_tool_call", name="execute", call_id=call, input=command)
        field, delta, kind = "input", command, "custom_tool_call_input"
    events = [
        {"type": "response.output_item.added", "output_index": 0,
         "item": {**item, "status": "in_progress", field: [] if field == "content" else ""}},
        {"type": f"response.{kind}.delta", "item_id": item["id"], "output_index": 0, "content_index": 0, "delta": delta},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": {"id": f"resp_{index}", "object": "response",
                                                  "model": "gpt-6-luna", "status": "completed", "output": [item]}},
    ]
    return "".join(f"event: {e['type']}\ndata: {encode(e)}\n\n" for e in events).encode()


def replay(root, cli, commands, *, options=None, deny=None, local_only=False):
    project = root / "project"
    for name in ("bin", "home", "tmp", "project/assets"):
        (root / name).mkdir(parents=True)
    (root / "bin/python3").symlink_to(sys.executable)
    for name in ("codex-image", "codex"):
        file = root / "bin" / name
        if name == "codex-image" and cli:
            file.symlink_to(cli)
        else:
            file.write_text(FIXTURE)
            file.chmod(0o700)
    inputs, times = [], []

    def answer(request):
        times.append(time.perf_counter())
        index = len(inputs)
        inputs.append(request)
        return respond(index, commands[index] if index < len(commands) else None)

    with capture("/v1/responses", answer) as port:
        config = {
            "update": "disable", "snapshots": False,
            "plugins": [] if options is None else [{"package": str(PLUGIN), "options": options}],
            "permissions": [{"action": deny, "resource": "assets/*" if deny == "edit" else "*",
                             "effect": "deny"}] if deny else [],
            "providers": {"openai": {
                "package": "@opencode/ai/providers/openai/responses",
                "settings": {"apiKey": "fixture", "transport": "http", "baseURL": f"http://127.0.0.1:{port}/v1"},
            }},
        }
        (project / "opencode.json").write_text(encode(config))
        prompt = ("Reply Done." if not commands else
                  "Make a short chime and a JSON playlist." if "sound" in commands[-1]
                  else f"Create assets/hero.png with Codex, 1536x1024. {PROMPT}")
        env = dict(child_env(root), CODEX_CLI_PATH=str(root / "bin/codex"))
        if local_only:
            env["CODEX_IMAGE_PATH"] = str(root / "bin/missing")
        if options is not None:
            env["OPENAI_API_KEY"] = "fixture-must-not-reach-provider"
        result = subprocess.run(
            [shutil.which("opencode"), "run", "--standalone", "--archived", "--format", "json", "--title",
             "Fixture", "--model", "openai/gpt-6-luna", prompt],
            env=env, cwd=project,
            timeout=25, capture_output=True, stdin=subprocess.DEVNULL,
        )
    if result.returncode or len(inputs) != len(commands) + 1:
        raise RuntimeError(f"OpenCode exit {result.returncode}, {len(inputs)} requests: {result.stderr[-300:]}")
    outputs = [r["input"][-1]["output"] for r in inputs[1:]]
    catalog = encode(inputs[0]["input"])
    if options is not None:
        assert "assets (" in catalog and "local music/SFX" in catalog, "missing asset namespace"
        assert ("Codex images" in catalog) == (not local_only)
        assert ("tools.assets.image(" in catalog) == (not local_only and "image" in options.get("pin", ["image"]))
        assert "tools.assets.sound(" not in catalog
    else:
        assert "tools.assets.image(" not in catalog
    calls = root / "home/calls"
    if not commands:
        assert not calls.exists()
        return inputs, outputs, 0
    if commands[0] == SEARCH:
        assert ("tools.assets.image" in outputs[0]) == (not local_only)
        assert all("tools.assets." + name in outputs[0] for name in ("sound", "json")), outputs[0][:500]
    if commands[0] == LOOKUP:
        assert "tools.assets.image(" in outputs[0]
    if deny:
        assert not calls.exists() and not list((project / "assets").iterdir()), outputs[-1][:400]
        assert "den" in outputs[-1].lower(), outputs[-1][:400]
    elif "sound" in commands[-1]:
        listing = project / "assets/list.json"
        assert listing.exists(), outputs[-1][:500]
        assert json.loads(listing.read_text()) == ["assets/chime.wav"]
        with wave.open(str(project / "assets/chime.wav"), "rb") as wav:
            assert wav.getnframes() == 22050
        assert "assets/list.json" in outputs[-1]
    else:
        assert calls.exists() and calls.read_text().splitlines() == [PROMPT], outputs[-1][:500]
        assert (project / "assets/hero.png").read_bytes().startswith(b"\x89PNG")
        assert "assets/hero.png" in outputs[-1] and "iVBOR" not in outputs[-1]
        if options is not None:
            assert outputs[-1].strip('"') == "assets/hero.png", outputs[-1][:500]
    return inputs, outputs, times[-1] - times[0]


def benchmark(parent, cli, destination):
    import tiktoken
    codec = tiktoken.get_encoding("o200k_base")
    destination.mkdir()
    rows = {"shell": [], "default": [], "lazy": []}
    for task in ("idle", "known", "cold"):
        variants = [
            ("shell", None, ["codex-image ai-help --json", SHELL] if task == "cold" else [SHELL]),
            ("default", {}, [IMAGE]),
            ("lazy", {"pin": []}, [LOOKUP, IMAGE]),
        ]
        for name, options, calls in reversed(variants) if task == "cold" else variants:
            if task == "idle":
                calls = []
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                requests, results, elapsed = replay(Path(tmp), cli, calls, options=options)
            def tokens(value):
                text = value if isinstance(value, str) else encode(value)
                return len(codec.encode_ordinary(text.replace(tmp, "/fixture")))

            inputs = [tokens([r.get("instructions"), r["input"], r["tools"]]) for r in requests]
            outputs = [tokens(r["input"][-2]) for r in requests[1:]]
            rows[name].append(dict(task_id=task, passed=True, turns=len(inputs), prompt_tokens=sum(inputs),
                                   initial_prompt_tokens=inputs[0], completion_tokens=sum(outputs) + tokens("Done."),
                                   cached_prompt_tokens=0, initial_cached_prompt_tokens=0, cost_usd=None,
                                   elapsed_seconds=round(elapsed, 3), tool_calls=len(calls)))
            print(f"{task}/{name}: input={inputs} calls={outputs} results={list(map(tokens, results))} {elapsed:.3f}s")
    for mode in ("default", "lazy"):
        (destination / f"{mode}.json").write_text(encode({"baseline": rows["shell"], "candidate": rows[mode]}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="Use this real codex-image executable with a fake codex")
    parser.add_argument("--benchmark", type=Path, help="Write matched replay counts to a new directory")
    args = parser.parse_args()
    parent = Path(tempfile.gettempdir()).resolve()
    preflight(parent)
    cli = args.cli.resolve(strict=True) if args.cli else None
    if args.benchmark:
        if not cli:
            parser.error("--benchmark requires --cli")
        benchmark(parent, cli, args.benchmark)
    else:
        for deny in (None, "edit", "generate_image"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [IMAGE], options={}, deny=deny)
        calls = [SEARCH, 'const path=await tools.assets.sound({path:"assets/chime.wav",notes:"C4 E4"});'
                         'return tools.assets.json({path:"assets/list.json",data:[path]})']
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            replay(Path(tmp), cli, calls, options={}, local_only=True)
        print("PASS: V2 catalog, Codex PNG, edit and generation denials, WAV → JSON with no image CLI")
