"""Offline engine routing, failure containment and publication, without 3D dependencies."""

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RENDER = Path(__file__).resolve().parents[1] / "render.py"
SCENE = "base=box(2,1,0.4,at=(1,0,0)) | move(0,2,0) | color(0.9,0.2,0.6)"
ADVANCED = "base=box(2,1,0.4) | cut(cyl(0.1,0.5))"

# Assert the public CLI contract and simulate an engine that hangs or lies
# about its output. No real engine or user configuration can be reached.
ENGINE = r"""
import json, os, subprocess, sys
from pathlib import Path
root = Path(sys.argv[0]).parent
engine, mode = Path(sys.argv[0]).name.split("-")
with (root / "calls").open("a") as log:
    print(engine, file=log)
assert Path.home().resolve() == Path.cwd() == Path(os.environ["TMPDIR"]).resolve()
assert "OPENAI_API_KEY" not in os.environ and "CODEX_HOME" not in os.environ
assert "box(" not in str(sys.argv)
if engine == "sculta":
    assert sys.argv[1] == "eval" and {"--strict", "--scene", "--no-fs"} <= set(sys.argv)
    assert Path(sys.argv[-1]).read_text()
    if "--render" in sys.argv:
        assert sys.argv[sys.argv.index("--size")+1] == "512"
        view = sys.argv[sys.argv.index("--view")+1]
        out = Path(sys.argv[sys.argv.index("--render")+1])
    else:
        out = Path(sys.argv[sys.argv.index("--out")+1])
else:
    assert {"--background", "--factory-startup", "--disable-autoexec", "--offline-mode"} <= set(sys.argv)
    assert Path(sys.argv[sys.argv.index("--python")+1]).name == "blender_export.py"
    if Path("parts.json").exists():
        plan = json.loads(Path("parts.json").read_text())
        part = plan["parts"]["base"]
        assert part["at"] == [1,2,0] and part["color"] == [0.9,0.2,0.6]
        assert part["dims"] == [2,1,0.4]
        (root / "meters").write_text(str(plan["meters"]))
    else:
        assert Path("source.glb").read_bytes().startswith(b"glTF")
    color, view, name = sys.argv[sys.argv.index("--")+1:]
    out = Path(name)
    assert color == "RGB" or (color == "RGBA" and out.suffix == ".png")
if out.suffix == ".png":
    with (root / "views").open("a") as log:
        print(engine, view, file=log)
if mode == "reject":
    print("ERR: line 7: private input", file=sys.stderr)
    sys.exit(1)
if mode == "hang":
    out.write_bytes(b"partial")
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"])
    (root / "pid").write_text(str(child.pid))
    child.wait()
if mode == "broken":
    out.write_bytes(b"glTF")
elif mode == "link":
    out.symlink_to(root / "calls")
elif out.suffix == ".png":
    import struct, zlib
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    size = 1 if mode == "tiny" else 512
    rgba = engine == "blender" and color == "RGBA" and mode != "opaque"
    header = struct.pack(">IIBBBBB", size, size, 8, 6 if rgba else 0, 0, 0, 0)
    row = bytes(size*2) + b"\x46\xaf\xe3\xff" * (size//2) if rgba else bytes(size)
    pixels = (b"\0" + row) * size
    if mode == "overflow":
        pixels += b"\0"
    if mode == "filter":
        pixels = b"\x05" + pixels[1:]
    compressed = zlib.compress(pixels)
    if mode == "truncated":
        compressed = compressed[:-1]
    stamps = (chunk(b"tEXt", b"cycles.ViewLayer.render_time\0" + out.name.encode() + mode.encode())
              + chunk(b"tIME", bytes(7)))
    if mode == "crc":
        stamps = stamps[:-1] + bytes([stamps[-1] ^ 1])
    split = chunk(b"IDAT", compressed[:1]) + chunk(b"IDAT", compressed[1:])
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"gAMA", struct.pack(">I", 45455))
           + stamps + split + chunk(b"IEND", b""))
    out.write_bytes(png + (chunk(b"IEND", b"") if mode == "extra" else b""))
elif out.suffix == ".obj":
    out.write_text("# " + engine + "\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
elif out.suffix == ".blend":
    out.write_bytes(b"BLENDER" + bytes(1000) + b"ENDB" + bytes(20))
elif out.suffix == ".glb":
    import struct
    doc = json.dumps({"asset":{"version":"2.0"},"buffers":[{"byteLength":36}],
                      "meshes":[{"primitives":[{"attributes":{"POSITION":0}}]}]}).encode()
    doc += b" " * (-len(doc) % 4)
    out.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, len(doc)+64, len(doc), b"JSON")
                    + doc + struct.pack("<I4s", 36, b"BIN\0") + bytes(36))
"""


class ModelTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.calls = self.root / "calls"

    def render(self, path, scene=SCENE, *, sculta="ok", blender="ok", engine="auto", **options):
        env = dict(TMPDIR=str(self.root), OPENAI_API_KEY="fixture", CODEX_HOME="fixture",
                   ASSET_3D_TIMEOUT="3" if sculta == "hang" else "5")
        for name, mode in (("sculta", sculta), ("blender", blender)):
            if not mode:
                continue
            binary = self.root / f"{name}-{mode}"
            binary.write_text(f"#!{sys.executable}\n{ENGINE}")
            binary.chmod(0o700)
            env[name.upper() + "_BIN"] = str(binary)
        proc = subprocess.run(
            [sys.executable, "-I", "-B", RENDER, "model"], cwd=self.root, env=env, timeout=13,
            input=json.dumps(dict(path=path, scene=scene, engine=engine, **options)),
            capture_output=True, text=True, check=True,
        )
        self.assertNotIn("private", proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        self.assertFalse(list(self.root.rglob("*.asset-part")))
        if "error" in result:
            self.assertFalse((self.root / path).exists())
        else:
            self.assertEqual(result["bytes"], (self.root / path).stat().st_size)
        return result

    def test_missing_or_incompatible_engine_and_source_only(self):
        result = self.render("demo.glb", sculta=None, blender=None)
        self.assertIn("sculta missing; blender missing", result["error"])
        self.assertIn(".sculta", result["error"])
        self.assertIn("missing", self.render("exact.obj", engine="sculta", sculta=None)["error"])
        self.assertIn("missing", self.render("edit.blend", blender=None)["error"])
        self.assertIn("do not match", self.render("edit.step", engine="blender")["error"])
        for scene in ("", "\0", "é" * 8193):
            self.assertIn("error", self.render("bad.glb", scene))
        self.assertFalse(self.render("save.sculta", ADVANCED, sculta=None, blender=None)["compiled"])
        self.assertEqual((self.root / "save.sculta").read_text(), ADVANCED + "\n")
        self.assertFalse(self.calls.exists())

    def test_automatic_and_explicit_engine_routing(self):
        self.assertEqual(self.render("fast.obj")["engine"], "sculta")
        self.assertEqual(self.render("native.obj", engine="blender")["engine"], "blender")
        self.assertEqual(self.render("edit.blend")["engine"], "blender")
        self.assertEqual(self.render("cut.blend", ADVANCED)["engine"], "sculta+blender")
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta", "blender", "blender", "sculta", "blender"])

    def test_blender_units_from_saved_source_without_sculta(self):
        for unit, meters in (("m", 1), ("cm", .01), ("mm", .001), ("um", 1e-6),
                             ("in", .0254), ("ft", .3048), ("Millimetres", .001)):
            with self.subTest(unit=unit):
                scene = f'# Maße\nunits("{unit}") # scene scale\n{SCENE}'
                (self.root / "test.sculta").write_text(scene)
                result = self.render(f"{unit}.glb", "@test.sculta", sculta=None)
                self.assertEqual((result["engine"], result["fallback"]), ("blender", ["sculta missing"]))
                self.assertEqual(float((self.root / "meters").read_text()), meters)
        lock = self.root / f"opencode-assets-{os.getuid()}-sculta.lock"
        lock.touch(mode=0o600)
        with lock.open() as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            self.assertEqual(self.render("part.blend", "units('mm')\n" + SCENE)["engine"], "blender")
            self.assertEqual(self.render("part.obj", "@test.sculta")["fallback"], ["sculta busy"])

    def test_unsupported_units_and_operations_never_drop_into_plain_meters(self):
        for scene in ('units("mm")', SCENE + '\nunits("cm")', 'units("m")\nunits("mm")\n' + SCENE,
                      'units("mm")\n' + ADVANCED, 'units("mm")\n' + SCENE + '\nunknown()'):
            self.assertIn("portable", self.render("bad.glb", scene, sculta=None)["error"])
        for value in ('"yards"', 'mm', 'True', '"m" "m"', r'"m\x6d"', '"mm", "ft"', 'open("mm")'):
            self.assertIn("portable", self.render("bad.glb", f"units({value})\n{SCENE}", sculta=None)["error"])
        self.assertFalse(self.calls.exists())
        result = self.render("cut.blend", 'units("mm")\n' + ADVANCED)
        self.assertEqual(result["engine"], "sculta+blender")
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta", "blender"])

    def test_saved_scene_reuse_preserves_routing_and_size_limit(self):
        source = "designs/night light.sculta"
        scene = SCENE + "\n#"
        scene += "x" * (16384 - len(scene))
        self.assertFalse(self.render(source, scene, sculta=None, blender=None)["compiled"])
        self.assertEqual((self.root / source).stat().st_size, 16384)
        self.assertEqual(self.render("mesh.obj", "@" + source)["engine"], "sculta")
        self.assertEqual(self.render("edit.blend", "@" + source, sculta=None)["engine"], "blender")
        self.assertEqual((self.root / source).read_text(), scene)
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta", "blender"])

    def test_references_cannot_follow_links_or_read_unbounded_input(self):
        (self.root / "good.sculta").write_text(SCENE)
        (self.root / "link.sculta").symlink_to("good.sculta")
        (self.root / "alias").symlink_to(self.root, target_is_directory=True)
        os.mkfifo(self.root / "pipe.sculta")
        for name, data in (("large", b"x" * 16385), ("invalid", b"\xff"), ("empty", b""),
                           ("nested", b"@good.sculta"), ("nul", b"\0"), (".hidden", b"private")):
            (self.root / (name + ".sculta")).write_bytes(data)
        for path in ("link.sculta", "alias/good.sculta", "pipe.sculta", "large.sculta", "invalid.sculta",
                     "empty.sculta", "nested.sculta", "nul.sculta", ".hidden.sculta", "missing/test.sculta",
                     "no.txt", "../good.sculta", str(self.root / "good.sculta")):
            with self.subTest(path=path):
                self.assertIn("error", self.render("invalid.obj", "@" + path))
        self.assertFalse((self.root / "missing").exists())
        self.assertFalse(self.calls.exists())

    def test_busy_does_not_queue_or_drop_features(self):
        lock = self.root / f"opencode-assets-{os.getuid()}-sculta.lock"
        lock.touch(mode=0o600)
        with lock.open() as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            self.assertEqual(self.render("fallback.obj")["fallback"], ["sculta busy"])
            self.assertIn("busy", self.render("explicit.obj", engine="sculta")["error"])
            self.assertIn("busy", self.render("cut.glb", ADVANCED)["error"])
            self.assertIn("busy", self.render("precise.step")["error"])
        self.assertEqual(self.render("again.obj")["engine"], "sculta")
        self.assertEqual(self.calls.read_text().splitlines(), ["blender", "sculta"])

    def test_preview_failover_is_limited_to_portable_scenes(self):
        self.assertEqual(self.render("auto.png")["engine"], "sculta")
        self.assertEqual(self.render("explicit.png", engine="blender")["engine"], "blender")
        self.assertEqual(self.render("fallback.png", sculta=None)["engine"], "blender")
        self.assertIn("portable", self.render("cut.png", ADVANCED, sculta=None)["error"])
        self.assertIn("missing", self.render("pinned.png", sculta=None, engine="sculta")["error"])
        self.assertIn("no valid", self.render("tiny.png", sculta=None, blender="tiny")["error"])
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta", "blender", "blender", "blender"])

    def test_preview_angles_and_sheet_survive_fallback(self):
        self.assertEqual(self.render("default.png")["engine"], "sculta")
        for view in ("front", "right", "top", "back", "left", "iso", "quad"):
            self.assertEqual(self.render(view + ".png", view=view)["engine"], "sculta")
        self.assertEqual(self.render("overhead.png", engine="blender", view="top")["engine"], "blender")
        lock = self.root / f"opencode-assets-{os.getuid()}-sculta.lock"
        with lock.open() as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            result = self.render("sheet.png", view="quad")
        self.assertEqual(result["fallback"], ["sculta busy"])
        self.assertEqual((self.root / "views").read_text().splitlines(), [
            "sculta iso", "sculta front", "sculta right", "sculta top", "sculta back", "sculta left",
            "sculta iso", "sculta quad", "blender top", "blender quad",
        ])

    def test_render_stamps_do_not_change_blender_preview_bytes(self):
        for name, mode in (("one.png", "first"), ("two.png", "second")):
            self.assertEqual(self.render(name, blender=mode, transparent=True)["engine"], "blender")
        first = (self.root / "one.png").read_bytes()
        self.assertEqual(first, (self.root / "two.png").read_bytes())
        self.assertNotIn(b"cycles.ViewLayer", first)
        self.assertNotIn(b"tIME", first)
        self.assertIn(b"gAMA", first)
        self.assertEqual(first.count(b"IDAT"), 2)
        self.assertEqual(self.render("native.png")["engine"], "sculta")
        self.assertIn(b"cycles.ViewLayer", (self.root / "native.png").read_bytes())

    def test_invalid_png_is_not_published_or_retried(self):
        # Even bad checksums on annotations that would be removed are fatal.
        for mode in ("crc", "filter", "overflow", "truncated", "extra"):
            with self.subTest(mode=mode):
                result = self.render("invalid.png", sculta=mode)
                self.assertIn("no valid", result["error"])
        self.assertIn("no valid", self.render("corrupt.png", blender="crc", transparent=True)["error"])
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta"] * 5 + ["blender"])

    def test_reject_invalid_view_before_reading_scene_or_starting_engines(self):
        for path, view in (("x.glb", "iso"), ("x.sculta", "left"), ("x.blend", "front"),
                           ("x.png", "bottom"), ("x.png", "--out"), ("x.png", None)):
            with self.subTest(path=path, view=view):
                self.assertIn("view", self.render(path, "@missing.sculta", view=view)["error"])
        self.assertFalse(self.calls.exists())

    def test_transparent_preview_uses_blender_and_preserves_advanced_geometry(self):
        self.assertEqual(self.render("normal.png", transparent=False)["engine"], "sculta")
        self.assertEqual(self.render("sprite.png", transparent=True, sculta=None)["engine"], "blender")
        sheet = self.render("sheet.png", ADVANCED, transparent=True, view="quad")
        self.assertEqual(sheet["engine"], "sculta+blender")
        self.assertEqual((self.root / "sheet.png").read_bytes()[24:26], b"\x08\x06")
        self.assertEqual((self.root / "views").read_text().splitlines(), [
            "sculta iso", "blender iso", "blender quad",
        ])
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta", "blender", "sculta", "blender"])

    def test_transparency_never_falls_back_to_an_opaque_preview(self):
        for path, options in (("x.obj", {}), ("x.sculta", {}), ("x.png", {"engine": "sculta"})):
            error = self.render(path, "@missing.sculta", transparent=True, **options)["error"]
            self.assertIn("transparent", error.lower())
        for value in (1, 0, "yes", None):
            self.assertIn("transparent", self.render("x.png", transparent=value)["error"])
        self.assertIn("missing", self.render("x.png", transparent=True, blender=None)["error"])
        self.assertIn("missing", self.render("x.png", ADVANCED, transparent=True, sculta=None)["error"])
        pinned = self.render("x.png", ADVANCED, engine="blender", transparent=True)
        self.assertIn("portable", pinned["error"])
        lock = self.root / f"opencode-assets-{os.getuid()}-blender.lock"
        with lock.open() as lease:
            fcntl.flock(lease, fcntl.LOCK_EX)
            self.assertIn("busy", self.render("x.png", ADVANCED, transparent=True)["error"])
        self.assertFalse(self.calls.exists())
        self.assertIn("RGBA", self.render("x.png", transparent=True, blender="opaque")["error"])
        self.assertEqual(self.calls.read_text().splitlines(), ["blender"])

    def test_timeout_cleans_up_before_fallback(self):
        result = self.render("recovered.obj", 'units("mm")\n' + SCENE, sculta="hang")
        self.assertEqual(result["fallback"], ["sculta timed out after 3s"])
        self.assertTrue((self.root / "recovered.obj").read_text().startswith("# blender"))
        pid = (self.root / "pid").read_text()
        state = subprocess.run(["/bin/ps", "-o", "stat=", "-p", pid], timeout=3,
                               text=True, capture_output=True).stdout.strip()
        self.assertTrue(not state or state.startswith("Z"), state)
        self.assertEqual(self.render("again.obj")["engine"], "sculta")
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta", "blender", "sculta"])

    def test_invalid_or_unsafe_input_never_runs_as_python(self):
        for scene in (ADVANCED, "x=__import__('os')", "base=box(1,1,1) | unknown(1)",
                      "x=box(1,2,3,at={1,2,3})", "x=cyl(1,2,segs=9999)", "x=sphere(1e900)"):
            self.assertIn("portable", self.render("invalid.glb", scene, sculta=None)["error"])
        self.assertFalse(self.calls.exists())
        self.assertIn("line 7", self.render("invalid.obj", sculta="reject")["error"])
        for mode in ("broken", "link"):
            self.assertIn("no valid", self.render("invalid.glb", sculta=mode)["error"])
        self.assertEqual(self.calls.read_text().splitlines(), ["sculta"] * 3)
