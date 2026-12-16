"""Black-box filesystem and provider boundaries of the one-shot renderer."""

import array
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest
import wave

RENDER = Path(__file__).resolve().parents[1] / "render.py"
CLI = r"""
import json, os, sys
from pathlib import Path
home = Path.home()
mode = os.environ["MODE"]
with (home / "calls").open("a") as log:
    print(json.dumps(sys.argv), file=log)
assert sys.argv[sys.argv.index("--provider")+1] == "codex"
assert "private prompt" in Path(sys.argv[sys.argv.index("--prompt-file")+1]).read_text()
print("private diagnostics", file=sys.stderr)
if mode == "hang":
    import subprocess
    # The real CLI gives the Codex child its own process group.
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(12)"], process_group=0)
    with (home / "ready").open("w") as pipe:
        print(child.pid, file=pipe)
    child.wait()
if mode == "malformed":
    print("private report")
    sys.exit(0)
if mode == "collision":
    import base64
    Path("asset.png").write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGMwaPj/HwAFQgKv8Qz/1QAAAABJRU5ErkJggg=="))
    (home / "assets/hero.png").write_bytes(b"other writer")
if mode == "link":
    Path("asset.png").symlink_to(home / "calls")
code = int(mode) if mode.isdigit() else 0
print(json.dumps({"schema_version":4,"status":"success","exit_code":code,"ok":not code,
                  "error":{"code":"fixture_error","message":"private prompt"},
                  "request":{"provider":"codex","attempted":True,"image_count":1},
                  "outputs":["asset.png"]}))
sys.exit(code)
"""


class AssetTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.cli = self.root / "codex-image"
        self.cli.write_text(f"#!{sys.executable}\n{CLI}")
        self.cli.chmod(0o700)

    def run_asset(self, kind, path, *, mode="", **kwargs):
        result = subprocess.run(
            [sys.executable, "-I", "-B", RENDER, kind],
            env={"HOME": str(self.root), "TMPDIR": str(self.root), "MODE": mode, "CODEX_IMAGE_PATH": str(self.cli)},
            cwd=self.root, timeout=6, capture_output=True, check=True,
            input=json.dumps(dict(path=path, **kwargs)).encode(),
        )
        self.assertNotIn(b"private", result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_paths_and_collisions_rejected_before_provider_use(self):
        assets = self.root / "assets"
        assets.mkdir()
        (assets / "old.png").write_bytes(b"keep")
        (assets / "broken.png").symlink_to(self.root / "missing")
        (assets / "escape").symlink_to(self.root)
        (assets / ".concurrent.png.asset-part").write_bytes(b"in flight")
        for path in (str(self.root / "outside.png"), "assets/../outside.png", "assets/escape/outside.png",
                     "assets/old.png", "assets/broken.png", "assets/concurrent.png", "assets/bad.jpg"):
            with self.subTest(path=path):
                self.assertIn("error", self.run_asset("image", path, prompt="private prompt"))
        self.assertFalse((self.root / "calls").exists())
        self.assertEqual((assets / "old.png").read_bytes(), b"keep")
        self.assertEqual((assets / ".concurrent.png.asset-part").read_bytes(), b"in flight")
        self.assertFalse((self.root / "outside.png").exists())

    def test_uncertain_images_never_replayed_or_published(self):
        for index, mode in enumerate(["5", "6", "7", "malformed", "missing", "link", "collision"], 1):
            with self.subTest(mode=mode):
                error = self.run_asset("image", "assets/hero.png", mode=mode, prompt="private prompt --provider api")
                self.assertIn("Do not retry", error["error"])
                log = (self.root / "calls").read_text()
                self.assertNotIn("private prompt", log)
                self.assertEqual(len(log.splitlines()), index)
                self.assertFalse(list((self.root / "assets").glob("*.asset-part")))
                self.assertEqual((self.root / "assets/hero.png").exists(), mode == "collision")
        self.assertEqual((self.root / "assets/hero.png").read_bytes(), b"other writer")

    @unittest.skipIf(sys.version_info < (3, 11), "process_group requires Python 3.11")
    def test_cancellation_reaches_provider_group(self):
        ready = self.root / "ready"
        os.mkfifo(ready)
        with os.fdopen(os.open(ready, os.O_RDONLY | os.O_NONBLOCK), "rb") as pipe:
            process = subprocess.Popen(
                [sys.executable, "-I", "-B", RENDER, "image"], cwd=self.root,
                env={"HOME": str(self.root), "TMPDIR": str(self.root), "MODE": "hang",
                     "CODEX_IMAGE_PATH": str(self.cli)},
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            try:
                process.stdin.write(b'{"path":"hero.png","prompt":"private prompt"}')
                process.stdin.close()
                self.assertTrue(select.select([pipe], [], [], 5)[0], "fixture did not start")
                provider = int(pipe.readline())
                process.terminate()
                process.wait(timeout=6)
                self.assertIn("Do not retry", json.load(process.stdout)["error"])
                self.assertFalse((self.root / "hero.png").exists())
                self.assertFalse((self.root / ".hero.png.asset-part").exists())
                # A just-killed provider may still be waiting to be reaped by init.
                state = subprocess.run(["/bin/ps", "-o", "stat=", "-p", str(provider)],
                                       capture_output=True, timeout=3, text=True).stdout.strip()
                self.assertTrue(not state or state.startswith("Z"), state)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=3)
                process.stdout.close()
                process.stderr.close()

    def test_music_duration_chord_and_rest(self):
        result = self.run_asset("sound", "public/chime.wav", notes="C4+G4:2 - E5:0.5 F5:0.5", bpm=120, tone="pluck")
        self.assertEqual(result["seconds"], 2)
        with wave.open(str(self.root / "public/chime.wav"), "rb") as wav:
            rate = wav.getframerate()
            self.assertEqual((wav.getnframes(), wav.getnchannels(), wav.getsampwidth()), (2 * rate, 1, 2))
            self.assertTrue(any(wav.readframes(rate)))
            self.assertFalse(any(wav.readframes(rate // 2)))
            self.assertTrue(any(wav.readframes(rate // 2)))
        for notes in ("A4:100", "A4+B4+C5+D5+E5+F5+G5", "invalid"):
            self.assertIn("error", self.run_asset("sound", "bad.wav", notes=notes))
        self.assertFalse((self.root / "bad.wav").exists())

    def effect(self, name, **options):
        result = self.run_asset("sfx", name, **options)
        with wave.open(str(self.root / name), "rb") as wav:
            self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (22050, 1, 2))
            frames = wav.getnframes()
            self.assertEqual(result["seconds"], round(frames / 22050, 3))
            pcm = array.array("h", wav.readframes(frames))
        if sys.byteorder != "little":
            pcm.byteswap()
        self.assertEqual((pcm[0], pcm[-1]), (0, 0))
        self.assertTrue(10000 < max(map(abs, pcm)) < 32767)
        return pcm

    def test_effect_durations_and_envelopes(self):
        def energy(samples):
            return sum(x * x for x in samples) / len(samples)

        for effect in ("click", "pop", "coin", "thud", "footstep", "whoosh", "rain", "wind"):
            with self.subTest(effect=effect):
                pcm = self.effect(effect + ".wav", effect=effect, seconds=0.4)
                self.assertEqual(len(pcm), 8820)
                window = len(pcm) // 5
                start, middle, end = [energy(pcm[i*window:(i+1)*window]) for i in (0, 2, 4)]
                if effect == "whoosh":
                    self.assertGreater(middle, 10 * max(start, end))
                elif effect in ("rain", "wind"):
                    self.assertLess(max(start, middle, end), 6 * min(start, middle, end))
                else:
                    self.assertGreater(start, 5 * end)

    def test_seeded_effects_and_input_bounds(self):
        rain = self.effect("a.wav", effect="rain", seed=7)
        self.assertEqual(len(rain), 5 * 22050)
        self.assertEqual(rain, self.effect("b.wav", effect="rain", seed=7))
        self.assertNotEqual(rain, self.effect("c.wav", effect="rain", seed=8))
        for options in ({}, {"effect": "unknown"}, {"effect": "rain", "seconds": 30.1},
                        {"effect": "pop", "seconds": 0}, {"effect": "coin", "seed": -1},
                        {"effect": "click", "seed": 1.2}, {"effect": "wind", "seed": 2**32}):
            with self.subTest(options=options):
                self.assertIn("error", self.run_asset("sfx", "invalid.wav", **options))
                self.assertFalse((self.root / "invalid.wav").exists())

    def test_data_is_json_and_scoped(self):
        data = {"names": ["日本", "a\nb"], "offsets": [0, 0.5]}
        self.assertIn("error", self.run_asset("json", "opencode.json", data=data))
        self.assertFalse((self.root / "opencode.json").exists())
        self.run_asset("json", "public/data/levels.json", data=data)
        self.assertEqual(json.loads((self.root / "public/data/levels.json").read_text()), data)

    @unittest.skipUnless(sys.platform == "darwin", "requires macOS say")
    def test_local_voice(self):
        result = self.run_asset("speech", "voice.wav", text="Checkpoint reached.")
        self.assertGreater(result["seconds"], 0)
        with wave.open(str(self.root / "voice.wav"), "rb") as wav:
            self.assertTrue(any(wav.readframes(wav.getnframes())))
