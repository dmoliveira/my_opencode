"""Replay OpenAI Responses in a private OpenCode V2 with a fixture Codex."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import shutil
import struct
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
TERMS = {
    "image": ["icon", "sprite", "illustration", "logo", "texture"],
    "sound": ["melody", "chime", "loop", "bell", "sine", "chip", "pluck", "jingle", "make a tune"],
    "sfx": ["click", "pop", "coin", "thud", "footstep", "whoosh", "rain", "wind", "ambience", "ambient audio"],
    "mix": ["mixer", "soundtrack", "repeat", "join", "gap", "combine WAV", "sequence"],
    "model": ["units", "mm"],
    "json": ["manifest", "playlist", "dataset"],
}
if sys.platform == "darwin" and Path("/usr/bin/say").is_file():
    TERMS["speech"] = ["TTS", "narration", "voiceover", "speak"]
FIND = ("return " + json.dumps([q for group in TERMS.values() for q in group])
        + ".map(q=>search(q).items[0]?.path)")
BAD_PRESETS = ('return (await Promise.allSettled(['
               'tools.assets.sound({path:"assets/bad-tone.wav",notes:"C4",tone:"kazoo"}),'
               'tools.assets.sfx({path:"assets/bad-fx.wav",effect:"glitter"})'
               '])).map(x=>String(x.reason))')
BAD_OPTIONS = ('return (await Promise.allSettled(['
               'tools.assets.image({path:"assets/bad-edit.png",prompt:"Private edit",'
               'reference:"logo.png",size:"1536x1024"}),'
               'tools.assets.image({path:"assets/bad-size.png",prompt:"New logo",size:null}),'
               'tools.assets.sound({path:"assets/bad-default.wav",notes:"E4",tone:null}),'
               'tools.assets.model({path:"assets/bad.sculta",scene:"s=box(1,1,1)",engine:null})'
               '])).map(x=>String(x.reason))')
BY_PURPOSE = ('return ["chime","rain","manifest"].flatMap(query=>'
              'search({namespace:"assets",query,limit:1}).items)')
PLAYLIST = ('const data=await Promise.all(['
            'tools.assets.sound({path:"assets/chime.wav",notes:"C4 E4"}),'
            'tools.assets.sfx({path:"assets/rain.wav",effect:"rain",seconds:2,seed:7})]);'
            'return tools.assets.json({path:"assets/list.json",data})')
SPEECH_LOOKUP = 'return search("assets.speech")'
MIX_LOOKUP = 'return search("assets.mix")'
MIX = ('return tools.assets.mix({path:"assets/mix.wav",tracks:['
       '{path:"clips/bed.wav",gain:0.25},{path:"clips/cue.wav",at:0.5}]})')
REPEAT = MIX.replace("gain:0.25", "gain:0.25,repeat:24")
SEQUENCE = ('return tools.assets.mix({path:"assets/mix.wav",tracks:['
            '{path:"clips/cue.wav",repeat:2},{path:"clips/bed.wav",after:0.1}]})')
# The absolute-time workflow needs the duration of the existing cue.
PROBE = """python3 -I -c 'import wave; w=wave.open("clips/cue.wav"); print(w.getnframes()/w.getframerate())'"""
MEASURED = SEQUENCE.replace("after:0.1", "at:0.5")
BAD_REPEATS = ('return (await Promise.allSettled([0,1.5,"3",null].map((repeat,i)=>tools.assets.mix({'
               'path:`assets/bad-${i}.wav`,tracks:[{path:"clips/bed.wav",repeat}]})))).map(x=>x.status)')
BAD_NUMBERS = [
    'tools.assets.sound({path:"assets/bad-bpm.wav",notes:"G4",bpm:null})',
    'tools.assets.sfx({path:"assets/bad-duration.wav",effect:"pop",seconds:NaN})',
    'tools.assets.sfx({path:"assets/bad-seed.wav",effect:"click",seed:"7"})',
    'tools.assets.mix({path:"assets/bad-start.wav",tracks:[{path:"clips/cue.wav",at:Infinity}]})',
    'tools.assets.mix({path:"assets/bad-gain.wav",tracks:[{path:"clips/cue.wav",gain:null}]})',
    'tools.assets.mix({path:"assets/bad-volume.wav",tracks:[{path:"clips/cue.wav",volume:0.1}]})',
    'tools.assets.mix({path:"assets/bad-gap.wav",tracks:[{path:"clips/cue.wav"},{path:"clips/bed.wav",after:null}]})',
    'tools.assets.mix({path:"assets/bad-delay.wav",tracks:[{path:"clips/cue.wav"},{path:"clips/bed.wav",after:"0"}]})',
]
if "speech" in TERMS:
    BAD_NUMBERS.append('tools.assets.speech({path:"assets/bad-rate.wav",text:"Test.",wpm:"180"})')
CHECK_NUMBERS = "return (await Promise.allSettled([" + ",".join(BAD_NUMBERS) + "])).map(x=>x.status)"
# Before per-track repeats, 24 plays and a cue need an intermediate WAV
# to stay within 16 tracks. Both workflows fit in one execute call.
STAGED = ('const bed=await tools.assets.mix({path:"assets/bed.wav",'
          'tracks:Array.from({length:12},(_,at)=>({path:"clips/bed.wav",at}))});'
          'return tools.assets.mix({path:"assets/mix.wav",tracks:['
          '{path:bed,gain:0.25},{path:bed,gain:0.25,at:12},{path:"clips/cue.wav",at:0.5}]})')
MIX_SHELL = ("ffmpeg -nostdin -n -v error -i clips/bed.wav -i clips/cue.wav -filter_complex "
             "'[0]volume=0.25[b];[1]adelay=500[c];[b][c]amix=inputs=2:normalize=0' "
             "-ar 22050 -ac 1 -c:a pcm_s16le assets/mix.wav")
SHELL = f"codex-image generate --provider codex --prompt '{PROMPT}' --output-dir assets --name hero --size 1536x1024 --json"
LAMP = """base=cyl(.36,.1,at=(0,0,.05)) | color(.1,.28,.43)
stem=cyl(.04,.8,at=(0,0,.5)) | color(.7,.4,.1)
shade=cone(.4,.2,.4,at=(0,0,1.1)) | color(1,.63,.16)"""
MODEL = 'return tools.assets.model({path:"assets/lamp.glb",scene:`' + LAMP + '`})'
GLOBE_MODEL = MODEL.replace("cone(.4,.2,.4,", "sphere(.4,")
MICRO_MODEL = MODEL.replace(LAMP, 'units("um")\n' + LAMP)
TINY_OFFSET = MODEL.replace(".4,at=(0,0,1.1)", ".000004,at=(0,0,.000001)")
MODEL_LOOKUP = 'return search("assets.model")'
VIEW_LOOKUP = 'return ["3D","mesh","PNG preview","quad"].map(q=>search(q).items[0]?.path)'
MODEL_SHELL = f"sculta eval --strict --no-fs --scene --out assets/lamp.glb - <<'SCENE'\n{LAMP}\nSCENE"
SOURCE = "designs/lamp.sculta"
READ_MODEL = "read " + SOURCE
REEXPORT = 'return tools.assets.model({path:"assets/lamp.glb",scene:"@' + SOURCE + '"})'
SHEET = 'return tools.assets.model({path:"assets/lamp.png",scene:"@' + SOURCE + '",view:"quad"})'
SPRITE = 'return tools.assets.model({path:"assets/lamp.png",scene:"@' + SOURCE + '",transparent:true})'
SPRITE_SHEET = SPRITE.replace("transparent:true", 'transparent:true,view:"quad"')
BAD_SPRITE = ('return (await Promise.allSettled(['
              'tools.assets.model({path:"assets/bad.png",scene:"s=sphere(1)",transparent:true}),'
              'tools.assets.model({path:"assets/bad-flag.png",scene:"s=sphere(1)",transparent:"false"}),'
              'tools.assets.model({path:"assets/bad.glb",scene:"s=sphere(1)",engine:"guess"})'
              '])).map(x=>String(x.reason))')
ANGLES = ('const paths=[];for(const view of ["front","right","top","iso"]) '
          'paths.push(await tools.assets.model({path:`assets/lamp.${view}.png`,scene:"@' + SOURCE + '",view}));'
          'return paths')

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
    elif command in (READ_MODEL, PROBE) or command.startswith(("codex-image", "sculta ", "ffmpeg ")):
        name, args = ("read", {"path": SOURCE}) if command == READ_MODEL else ("shell", {"command": command})
        item.update(id=f"fc_{index}", type="function_call", name=name, call_id=call, arguments=encode(args))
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


def check_lamp(file, *, width=0.8, height=1.1):
    data = file.read_bytes()
    assert data[:8] == b"glTF\x02\0\0\0"
    doc = json.loads(data[20:20 + struct.unpack_from("<I", data, 12)[0]])
    nodes = {node["name"]: node for node in doc["nodes"]}
    assert set(nodes) == {"base", "stem", "shade"}
    node = nodes["shade"]
    shade = doc["meshes"][node["mesh"]]["primitives"][0]
    color = doc["materials"][shade["material"]]["pbrMetallicRoughness"]["baseColorFactor"]
    assert math.dist(color, [1, 0.35469, 0.02198, 1]) < 0.001, color
    positions = doc["accessors"][shade["attributes"]["POSITION"]]
    scale = node.get("scale", [1, 1, 1])
    span = (positions["max"][0] - positions["min"][0]) * scale[0]
    center = (positions["min"][1] + positions["max"][1]) * scale[1] / 2  # GLB is Y-up.
    center += node.get("translation", [0, 0, 0])[1]
    assert math.isclose(span, width, rel_tol=0.0001), span
    assert math.isclose(center, height, rel_tol=0.0001), center


def check_layout(blender, root):
    """Reopen the saved lamp and project its vertices into a wide editor."""
    check = """
import bpy
space = next(a.spaces.active for a in bpy.context.screen.areas if a.type == "VIEW_3D")
view = space.region_3d
assert view.view_perspective == "ORTHO", "missing isometric layout"
rotation = view.view_rotation.inverted()
points = [rotation @ (obj.matrix_world @ v.co - view.view_location)
          for obj in bpy.context.scene.objects for v in obj.data.vertices]
height = view.view_distance * 36 / space.lens  # 2:1 orthographic viewport
assert all(abs(p.x) < height and abs(p.y) < height / 2 for p in points), "lamp outside view"
assert max(p.y for p in points) - min(p.y for p in points) > height / 2, "lamp too small"
"""
    result = subprocess.run(
        [blender, "--background", "--factory-startup", "--disable-autoexec", "--offline-mode",
         "--threads", "2", root / "project/assets/lamp.blend", "--python-exit-code", "31", "--python-expr", check],
        cwd=root, env=child_env(root), timeout=30, capture_output=True, stdin=subprocess.DEVNULL,
    )
    assert result.returncode == 0, (result.stdout[-300:], result.stderr[:300])


def replay(root, cli, commands, *, options=None, deny=None, resource=None, local_only=False,
           sculta=None, blender=None, ffmpeg=None):
    project = root / "project"
    for name in ("bin", "home", "tmp", "project/assets"):
        (root / name).mkdir(parents=True)
    saved = READ_MODEL in commands or any("@" + SOURCE in command for command in commands)
    if saved:
        (project / "designs").mkdir()
        (project / SOURCE).write_text(LAMP + "\n")
    repeated = bool(commands and commands[-1] in (REPEAT, STAGED))
    sequence = bool(commands and commands[-1] in (SEQUENCE, MEASURED))
    mixing = repeated or sequence or bool(commands and commands[-1] in (MIX, MIX_SHELL))
    if mixing:
        (project / "clips").mkdir()
        for name, frames, level in (("bed", 22050, 1200), ("cue", 4410, -6000)):
            with wave.open(str(project / f"clips/{name}.wav"), "wb") as wav:
                wav.setparams((1, 2, 22050, 0, "NONE", ""))
                wav.writeframes(struct.pack("<h", level) * frames)
        if ffmpeg and options is None:
            (root / "bin/ffmpeg").symlink_to(ffmpeg)
    (root / "bin/python3").symlink_to(sys.executable)
    if sculta:
        (root / "bin/sculta").symlink_to(sculta)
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
        restricted = resource or {"generate_image": "*", "read": SOURCE}.get(deny, "assets/*")
        config = {
            "update": "disable", "snapshots": False,
            "plugins": [] if options is None else [{"package": str(PLUGIN), "options": options}],
            "permissions": [{"action": deny, "resource": restricted, "effect": "deny"}] if deny else [],
            "providers": {"openai": {
                "package": "@opencode/ai/providers/openai/responses",
                "settings": {"apiKey": "fixture", "transport": "http", "baseURL": f"http://127.0.0.1:{port}/v1"},
            }},
        }
        (project / "opencode.json").write_text(encode(config))
        model = bool(commands and "assets/lamp." in commands[-1])
        if not commands:
            prompt = "Reply Done."
        elif repeated:
            prompt = ("Play the one-second clips/bed.wav 24 times at quarter volume with clips/cue.wav "
                      "starting at 0.5 s. Save assets/mix.wav.")
        elif sequence:
            prompt = "Play clips/cue.wav twice, wait 0.1 s and append clips/bed.wav. Save assets/mix.wav."
        elif mixing:
            prompt = "Mix clips/bed.wav at quarter volume and clips/cue.wav starting at 0.5 s into assets/mix.wav."
        elif commands[-1] in (SHEET, ANGLES):
            prompt = f"Show {SOURCE} from the front, right, top and isometric angles."
        elif commands[-1] in (SPRITE, SPRITE_SHEET):
            kind = "four-view sheet" if commands[-1] == SPRITE_SHEET else "sprite"
            prompt = f"Render {SOURCE} as a transparent {kind} at assets/lamp.png."
        elif model:
            suffix = "sculta" if "assets/lamp.sculta" in commands[-1] else "png" if ".png" in commands[-1] else "glb"
            prompt = (f"Re-export {SOURCE} to assets/lamp.{suffix}." if saved else
                      f"Make a three-part desk lamp with an orange shade at assets/lamp.{suffix}.")
        elif "sound" in commands[-1]:
            prompt = "Make a short chime and rain ambience, then save their paths in a JSON playlist."
        elif "assets.sfx" in commands[-1]:
            prompt = "Make a rain ambience at assets/rain.wav."
        elif "assets.speech" in commands[-1]:
            prompt = "Save a local speech cue at 130 and 220 words per minute."
        else:
            prompt = f"Create assets/hero.png with Codex, 1536x1024. {PROMPT}"
        env = dict(child_env(root), CODEX_CLI_PATH=str(root / "bin/codex"),
                   BLENDER_BIN=str(blender or root / "bin/missing"), SCULTA_BIN=str(root / "bin/sculta"))
        if local_only:
            env["CODEX_IMAGE_PATH"] = str(root / "bin/missing")
        if options is not None:
            env["OPENAI_API_KEY"] = "fixture-must-not-reach-provider"
        # The Blender replay can export twice at 30 s per engine, and
        # macOS speech allows 60 s after the voice lookup.
        timeout = 90 if (model and blender) or SPEECH_LOOKUP in commands else 25
        result = subprocess.run(
            [shutil.which("opencode"), "run", "--standalone", "--archived", "--format", "json", "--title",
             "Fixture", "--model", "openai/gpt-6-luna", prompt],
            env=env, cwd=project,
            timeout=timeout, capture_output=True, stdin=subprocess.DEVNULL,
        )
    if result.returncode or len(inputs) != len(commands) + 1:
        raise RuntimeError(f"OpenCode exit {result.returncode}, {len(inputs)} requests: {result.stderr[-300:]}")
    outputs = [r["input"][-1]["output"] for r in inputs[1:]]
    catalog = encode(inputs[0]["input"])
    if options is not None:
        assert "assets (" in catalog and "music/SFX" in catalog, "missing asset namespace"
        assert ("Codex images" in catalog) == (not local_only)
        assert ("tools.assets.image(" in catalog) == (not local_only and "image" in options.get("pin", ["image"]))
        for tool in ("sound", "sfx", "mix", "json", "model"):
            assert (f"tools.assets.{tool}(" in catalog) == (tool in options.get("pin", []))
        assert "3D" in catalog and ("3D source" in catalog) == (not sculta and not blender)
    else:
        assert "tools.assets.image(" not in catalog
    calls = root / "home/calls"
    if not commands:
        assert not calls.exists()
        return inputs, outputs, 0
    if commands[0] == SEARCH:
        assert ("tools.assets.image" in outputs[0]) == (not local_only)
        assert all("tools.assets." + name in outputs[0] for name in ("sound", "sfx", "json", "model")), outputs[0][:500]
        assert "whoosh" in outputs[0] and "rain" in outputs[0]
    if commands[0] == MODEL_LOOKUP:
        assert all(word in outputs[0] for word in ("tools.assets.model(", "Sculta-Pipe", "@file.sculta"))
        assert ("blender:" in outputs[0]) == bool(blender)
        assert ("sculta:" in outputs[0]) == bool(sculta)
        assert ("CAD" in outputs[0]) == bool(sculta)
        assert "units('mm')" in outputs[0]
        assert ("transparent sprites" in outputs[0]) == bool(blender)
        for field in ("view?", "quad"):
            assert (field in outputs[0]) == bool(sculta or blender)
    if commands[0] == VIEW_LOOKUP:
        assert json.loads(outputs[0]) == ["tools.assets.model"] * 4, outputs[0]
    if commands[0] == LOOKUP:
        assert "tools.assets.image(" in outputs[0]
    if commands[0] == FIND:
        hits = json.loads(outputs[0])
        expected = [(q, "tools.assets." + name) for name, group in TERMS.items() for q in group]
        assert len(hits) == len(expected)
        for (query, tool), hit in zip(expected, hits):
            assert hit == tool, (query, tool, hit)
    if commands[0] == BY_PURPOSE:
        assert [item["path"] for item in json.loads(outputs[0])] == [
            "tools.assets.sound", "tools.assets.sfx", "tools.assets.json",
        ]
    if BAD_PRESETS in commands:
        tone, effect = json.loads(outputs[commands.index(BAD_PRESETS)])
        assert "Use tone:" in tone and "Use effect:" in effect, (tone, effect)
        assert not list((project / "assets").glob("bad-*.wav"))
    if BAD_OPTIONS in commands:
        edit, size, tone, engine = json.loads(outputs[commands.index(BAD_OPTIONS)])
        assert "Unsupported image option" in edit and "Private edit" not in edit and "logo.png" not in edit
        assert all("Invalid arguments" in error for error in (size, tone, engine))
        assert not list((project / "assets").glob("bad*"))
    if BAD_SPRITE in commands:
        transparent, flag, engine = json.loads(outputs[commands.index(BAD_SPRITE)])
        assert "transparent" in transparent.lower() and "Use engine:" in engine, (transparent, engine)
        assert "Invalid arguments" in flag and "transparent" in flag
        assert not list((project / "assets").glob("bad*"))
    if commands[0] == SPEECH_LOOKUP:
        assert all(field in outputs[0] for field in ("tools.assets.speech(", "voice?", "wpm?"))
    if commands[0] == MIX_LOOKUP:
        assert all(field in outputs[0] for field in ("tools.assets.mix(", "tracks:", "gain?", "at?")), outputs[0]
        if commands[-1] == REPEAT:
            assert "repeat?: number" in outputs[0], outputs[0]
        if commands[-1] == SEQUENCE:
            assert "after?: number" in outputs[0], outputs[0]
    for check, count in ((BAD_REPEATS, 4), (CHECK_NUMBERS, len(BAD_NUMBERS))):
        if check in commands:
            assert json.loads(outputs[commands.index(check)]) == ["rejected"] * count
            assert not list((project / "assets").glob("bad-*.wav"))
    if saved:
        assert (project / SOURCE).read_text() == LAMP + "\n"
        assert ("base=cyl" in encode(outputs)) == (READ_MODEL in commands)
    if deny:
        assert not calls.exists() and not list((project / "assets").iterdir()), outputs[-1][:400]
        assert "den" in outputs[-1].lower(), outputs[-1][:400]
    elif mixing:
        assert not calls.exists()
        if options is not None:
            assert outputs[-1].strip('"') == "assets/mix.wav", outputs[-1][:300]
        frames = 33075 if sequence else 22050 * (24 if repeated else 1)
        if commands[-1] == REPEAT:
            assert not (project / "assets/bed.wav").exists()
        with wave.open(str(project / "assets/mix.wav"), "rb") as wav:
            assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth(), wav.getnframes()) == (22050, 1, 2, frames)
            if sequence:
                if PROBE in commands:
                    assert outputs[commands.index(PROBE)].strip() == "0.2"
                assert wav.readframes(8820) == struct.pack("<h", -6000) * 8820
                assert wav.readframes(2205) == bytes(4410)
                assert wav.readframes(22050) == struct.pack("<h", 1200) * 22050
            else:
                assert wav.readframes(11025) == struct.pack("<h", 300) * 11025
                assert wav.readframes(4410) == struct.pack("<h", -5700) * 4410
                assert wav.readframes(frames) == struct.pack("<h", 300) * (frames - 15435)
    elif model:
        assert not calls.exists(), "a local model must not use Codex"
        if "assets/lamp.sculta" in commands[-1]:
            assert (project / "assets/lamp.sculta").read_text() == LAMP + "\n", outputs[-1][:300]
            assert outputs[-1].strip('"') == "assets/lamp.sculta"
        elif ".png" in commands[-1]:
            if commands[-1] == ANGLES:
                paths = [f"assets/lamp.{angle}.png" for angle in ("front", "right", "top", "iso")]
                assert json.loads(outputs[-1]) == paths
            else:
                paths = ["assets/lamp.png"]
                assert outputs[-1].strip('"') == paths[0], outputs[-1][:300]
            assert sorted(p.name for p in (project / "assets").iterdir()) == sorted(Path(p).name for p in paths)
            for path in paths:
                png = (project / path).read_bytes()
                assert png[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack_from(">II", png, 16) == (512, 512)
                assert b"IDAT" in png and str(root).encode() not in png and b"base=cyl" not in png
                if commands[-1] in (SPRITE, SPRITE_SHEET):
                    assert png[24:26] == b"\x08\x06", "expected 8-bit RGBA sprite"
        else:
            lamp = project / "assets/lamp.glb"
            assert lamp.exists(), outputs[-1][:300]
            if commands[-1] == MICRO_MODEL:
                check_lamp(lamp, width=0.8e-6, height=1.1e-6)
            elif commands[-1] == TINY_OFFSET:
                check_lamp(lamp, height=1e-6)
            else:
                check_lamp(lamp)
            if options is not None:
                assert outputs[-1].strip('"') == "assets/lamp.glb"
            if ".blend" in commands[-1]:
                blend = (project / "assets/lamp.blend").read_bytes()
                assert blend.startswith(b"BLENDER")
                # Catch stale bytes past a shorter NUL-terminated directory too.
                assert root.name.encode() not in blend, "Blender saved its temporary directory"
    elif "sound" in commands[-1]:
        listing = project / "assets/list.json"
        assert listing.exists(), outputs[-1][:500]
        assert json.loads(listing.read_text()) == ["assets/chime.wav", "assets/rain.wav"]
        for path, frames in (("assets/chime.wav", 22050), ("assets/rain.wav", 44100)):
            with wave.open(str(project / path), "rb") as wav:
                assert wav.getnframes() == frames and any(wav.readframes(frames))
        assert not calls.exists() and outputs[-1].strip('"') == "assets/list.json"
    elif "assets.speech" in commands[-1]:
        assert not calls.exists()
        lengths = []
        for speed in (130, 220):
            path = f"assets/cue-{speed}.wav"
            assert path in outputs[-1], outputs[-1][:200]
            with wave.open(str(project / path), "rb") as wav:
                assert wav.getframerate() == 22050 and wav.getsampwidth() == 2 and wav.getnchannels() == 1
                lengths.append(wav.getnframes())
                assert any(wav.readframes(lengths[-1]))
        assert lengths[0] > lengths[1] > 0
    else:
        assert calls.exists() and calls.read_text().splitlines() == [PROMPT], outputs[-1][:500]
        assert (project / "assets/hero.png").read_bytes().startswith(b"\x89PNG")
        assert "assets/hero.png" in outputs[-1] and "iVBOR" not in outputs[-1]
        if options is not None:
            assert outputs[-1].strip('"') == "assets/hero.png", outputs[-1][:500]
    return inputs, outputs, times[-1] - times[0]


def measure(codec, task, name, calls, root, replayed):
    requests, results, elapsed = replayed

    def tokens(value):
        text = value if isinstance(value, str) else encode(value)
        return len(codec.encode_ordinary(text.replace(root, "/fixture")))

    inputs = [tokens([r.get("instructions"), r["input"], r["tools"]]) for r in requests]
    outputs = [tokens(r["input"][-2]) for r in requests[1:]]
    print(f"{task}/{name}: input={inputs} calls={outputs} results={list(map(tokens, results))} {elapsed:.3f}s")
    return dict(task_id=task, passed=True, turns=len(inputs), prompt_tokens=sum(inputs),
                initial_prompt_tokens=inputs[0], completion_tokens=sum(outputs) + tokens("Done."),
                cached_prompt_tokens=0, initial_cached_prompt_tokens=0, cost_usd=None,
                elapsed_seconds=round(elapsed, 3), tool_calls=len(calls))


def benchmark(parent, cli, destination, sculta=None, blender=None, *, models=False, ffmpeg=None):
    import tiktoken
    codec = tiktoken.get_encoding("o200k_base")
    alternative = "pinned" if models or ffmpeg else "lazy"
    rows = {"shell": [], "default": [], alternative: []}
    for task in ("idle", "known", "cold"):
        if models or ffmpeg:
            tool, help_cmd, shell, lookup, call = (
                ("model", "sculta spec", MODEL_SHELL, MODEL_LOOKUP, MODEL) if models else
                ("mix", "ffmpeg -hide_banner -h filter=amix", MIX_SHELL, MIX_LOOKUP, MIX)
            )
            variants = [
                ("shell", None, [help_cmd, shell] if task == "cold" else [shell]),
                ("default", {}, [lookup, call]),
                ("pinned", {"pin": ["image", tool]}, [call]),
            ]
        else:
            variants = [
                ("shell", None, ["codex-image ai-help --json", SHELL] if task == "cold" else [SHELL]),
                ("default", {}, [IMAGE]),
                ("lazy", {"pin": []}, [LOOKUP, IMAGE]),
            ]
        for name, options, calls in reversed(variants) if task == "cold" else variants:
            if task == "idle":
                calls = []
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                result = replay(Path(tmp), cli, calls, options=options, sculta=sculta, blender=blender, ffmpeg=ffmpeg)
                rows[name].append(measure(codec, task, name, calls, tmp, result))
    for mode in ("default", alternative):
        prefix = "model-" if models else "mix-" if ffmpeg else ""
        (destination / f"{prefix}{mode}.json").write_text(encode({"baseline": rows["shell"], "candidate": rows[mode]}))
    if not models and not ffmpeg:
        comparison = {}
        playlists = []
        for name, lookup in (("baseline", SEARCH), ("candidate", BY_PURPOSE)):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                calls = [lookup, PLAYLIST]
                result = replay(Path(tmp), cli, calls, options={}, sculta=sculta, blender=blender)
                comparison[name] = [measure(codec, "playlist", name, calls, tmp, result)]
                playlists.append({p.name: p.read_bytes() for p in (Path(tmp) / "project/assets").iterdir()})
        assert playlists[0] == playlists[1], "discovery changed the playlist or its WAVs"
        (destination / "discovery.json").write_text(encode(comparison))
    if ffmpeg:
        for task, baseline, candidate in (("repeat", [STAGED], [REPEAT]), ("sequence", [PROBE, MEASURED], [SEQUENCE])):
            comparison = {"baseline": [], "candidate": []}
            for label, lookup in ((task, []), (task + "-cold", [MIX_LOOKUP])):
                mixes = []
                for name, steps in (("baseline", baseline), ("candidate", candidate)):
                    with tempfile.TemporaryDirectory(dir=parent) as tmp:
                        calls = lookup + steps
                        result = replay(Path(tmp), cli, calls, options={}, sculta=sculta, blender=blender)
                        comparison[name].append(measure(codec, label, name, calls, tmp, result))
                        mixes.append((Path(tmp) / "project/assets/mix.wav").read_bytes())
                assert mixes[0] == mixes[1], f"{label} mixes differ"
            (destination / f"mix-{task}.json").write_text(encode(comparison))
    if models:
        comparison = {"baseline": [], "candidate": []}
        for task, lookup in (("reexport", []), ("reexport-cold", [MODEL_LOOKUP])):
            meshes = []
            for name, export in (("baseline", [READ_MODEL, MODEL]), ("candidate", [REEXPORT])):
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    calls = lookup + export
                    result = replay(Path(tmp), cli, calls, options={}, sculta=sculta, blender=blender)
                    comparison[name].append(measure(codec, task, name, calls, tmp, result))
                    meshes.append((Path(tmp) / "project/assets/lamp.glb").read_bytes())
            assert meshes[0] == meshes[1], "saved and inline GLBs differ"
        (destination / "model-source.json").write_text(encode(comparison))
        comparison = {"baseline": [], "candidate": []}
        for task, lookup in (("views", []), ("views-cold", [MODEL_LOOKUP])):
            for name, call in (("baseline", ANGLES), ("candidate", SHEET)):
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    calls = lookup + [call]
                    result = replay(Path(tmp), cli, calls, options={}, sculta=sculta, blender=blender)
                    comparison[name].append(measure(codec, task, name, calls, tmp, result))
        (destination / "model-views.json").write_text(encode(comparison))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, help="Use this real codex-image executable with a fake codex")
    parser.add_argument("--sculta", type=Path, help="Also verify local GLB generation using this native Sculta")
    parser.add_argument("--blender", type=Path, help="Also verify Blender-only GLB and .blend exports")
    parser.add_argument("--voice", help="Also verify two speech rates using this installed macOS voice or locale")
    parser.add_argument("--ffmpeg", type=Path, help="Benchmark mixes against this FFmpeg executable")
    parser.add_argument("--benchmark", type=Path, help="Write matched replay counts to a new directory")
    args = parser.parse_args()
    parent = Path(tempfile.gettempdir()).resolve()
    preflight(parent)
    cli = args.cli.resolve(strict=True) if args.cli else None
    sculta = args.sculta.resolve(strict=True) if args.sculta else None
    blender = args.blender.resolve(strict=True) if args.blender else None
    if args.benchmark:
        if not cli:
            parser.error("--benchmark requires --cli")
        args.benchmark.mkdir()
        benchmark(parent, cli, args.benchmark, sculta, blender)
        if sculta:
            benchmark(parent, cli, args.benchmark, sculta, blender, models=True)
        if args.ffmpeg:
            benchmark(parent, cli, args.benchmark, sculta, blender, ffmpeg=args.ffmpeg.resolve(strict=True))
    else:
        for deny in (None, "edit", "generate_image"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [IMAGE] if deny else [FIND, BAD_PRESETS, BAD_OPTIONS, IMAGE],
                       options={}, deny=deny)
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            replay(Path(tmp), cli, [SEARCH, PLAYLIST], options={}, local_only=True)
        for deny in ("assets_sfx", "assets_sound"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, ['return tools.assets.sfx({path:"assets/rain.wav",effect:"rain"})'],
                       options={}, local_only=True, deny=deny)
        for deny in (None, "assets_mix", "assets_sound", "edit", "read"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [MIX_LOOKUP, MIX], options={}, local_only=True,
                       deny=deny, resource="clips/cue.wav" if deny == "read" else None)
        for deny in (None, "read"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                commands = [MIX_LOOKUP, REPEAT] if deny else [MIX_LOOKUP, CHECK_NUMBERS, BAD_REPEATS, REPEAT]
                replay(Path(tmp), cli, commands, options={}, local_only=True,
                       deny=deny, resource="clips/bed.wav")
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [MIX_LOOKUP, SEQUENCE], options={}, local_only=True,
                       deny=deny, resource="clips/bed.wav")
        for suffix, deny in (("sculta", None), ("glb", "assets_model"), ("png", "generate_image")):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [MODEL_LOOKUP, MODEL.replace(".glb", "." + suffix)],
                       options={}, local_only=True, deny=deny)
        for deny in (None, "read"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [REEXPORT.replace(".glb", ".sculta")], options={}, local_only=True, deny=deny)
        stub = Path(shutil.which("false"))
        # A Sculta-only host must not silently discard transparent:true.
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            replay(Path(tmp), cli, [MODEL_LOOKUP, BAD_SPRITE, REEXPORT.replace(".glb", ".sculta")],
                   options={}, sculta=sculta or stub)
        # Both executable probes succeed. A denial for either possible route
        # must stop an automatic preview before either program runs.
        for resource in ("blender/preview", "sculta/preview"):
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [SHEET], options={}, deny="generate_image", resource=resource,
                       sculta=stub, blender=stub)
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            replay(Path(tmp), cli, [MODEL_LOOKUP, SPRITE], options={}, deny="generate_image",
                   resource="blender/preview", sculta=stub, blender=stub)
        print("PASS: V2 discovery, Codex PNG, permission denials, music + SFX → JSON, WAV mix, engine-free 3D source")
        if args.voice:
            speech = ('return Promise.all([130,220].map(wpm=>tools.assets.speech({'
                      'path:`assets/cue-${wpm}.wav`,text:"Checkpoint reached. The next level is ready.",'
                      'voice:' + encode(args.voice) + ',wpm})))')
            for deny in (None, "assets_speech"):
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    replay(Path(tmp), cli, [SPEECH_LOOKUP, speech], options={}, local_only=True, deny=deny)
            print("PASS: local speech discovery, rate control and permission denial")
        if sculta:
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [MODEL_LOOKUP, REEXPORT], options={}, sculta=sculta)
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [VIEW_LOOKUP, SHEET], options={}, sculta=sculta)
            print("PASS: Sculta-only quad preview, GLB geometry and material from saved source")
        for engine, binary in (("sculta", sculta), ("blender", blender)):
            if binary:
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    replay(Path(tmp), cli, [MODEL_LOOKUP, MICRO_MODEL], options={}, **{engine: binary})
                print(f"PASS: {engine} GLB dimensions and placement in microns")
        if blender:
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                replay(Path(tmp), cli, [TINY_OFFSET], options={}, blender=blender)
            globes = []
            for _ in range(2):
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    replay(Path(tmp), cli, [GLOBE_MODEL], options={}, blender=blender)
                    globes.append((Path(tmp) / "project/assets/lamp.glb").read_bytes())
            assert globes[0] == globes[1], "Blender sphere GLB changed between processes"
            with tempfile.TemporaryDirectory(dir=parent) as tmp:
                edit = REEXPORT.replace("return ", "await ").replace(".glb", ".blend")
                replay(Path(tmp), cli, [MODEL_LOOKUP, edit + ";\n" + REEXPORT], options={}, blender=blender)
                check_layout(blender, Path(tmp))
            sprites = []
            for command in (SHEET, SPRITE, SPRITE_SHEET, SPRITE):
                with tempfile.TemporaryDirectory(dir=parent) as tmp:
                    replay(Path(tmp), cli, [VIEW_LOOKUP, command], options={}, blender=blender)
                    if command == SPRITE:
                        sprites.append((Path(tmp) / "project/assets/lamp.png").read_bytes())
            assert sprites[0] == sprites[1], "repeated Blender sprite changed bytes"
            print("PASS: Blender-only quad preview, repeatable sphere GLB and sprites, saved layout and GLB from source")
