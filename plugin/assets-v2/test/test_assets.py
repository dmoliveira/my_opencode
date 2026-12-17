"""Black-box filesystem and provider boundaries of the one-shot renderer."""

import array
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
import zlib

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
if mode == "png":
    Path("asset.png").write_bytes((home / "input.png").read_bytes())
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
            # Real macOS voices can take several seconds to start under load.
            # Let the provider's own timeout clean up its process group first.
            cwd=self.root, timeout=80 if kind == "speech" else 6, capture_output=True, check=True,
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

    def test_image_size_checked_before_cli_invocation(self):
        for size in (None, {}, 1024, "1024", "0x0", "512x512", "1920x1080", "4000x1000",
                     "3840x1024", "3840x2176", "١٠٢٤x١٠٢٤"):
            with self.subTest(size=size):
                result = self.run_asset("image", "hero.png", prompt="private prompt", size=size)
                self.assertIn("Codex not called", result["error"])
                self.assertFalse((self.root / ".hero.png.asset-part").exists())
        self.assertFalse((self.root / "calls").exists())
        self.assertFalse((self.root / "hero.png").exists())
        for size in ("auto", "640x1024", "2048x1152", "3840x1280", "2160x3840"):
            with self.subTest(size=size):
                result = self.run_asset("image", "hero.png", mode="5", prompt="private prompt", size=size)
                self.assertIn("exit 5", result["error"])
        calls = [json.loads(line) for line in (self.root / "calls").read_text().splitlines()]
        self.assertEqual([args[args.index("--size") + 1] for args in calls],
                         ["auto", "640x1024", "2048x1152", "3840x1280", "2160x3840"])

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

    def test_successful_report_still_requires_a_complete_png(self):
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

        def image(data):
            (self.root / "input.png").write_bytes(data)
            return self.run_asset("image", "hero.png", mode="png", prompt="private prompt", size="1024x1024")

        signature = b"\x89PNG\r\n\x1a\n"
        # 3x2 indexed Adam7: four nonempty pass rows, each one packed byte.
        header = signature + chunk(b"IHDR", struct.pack(">IIBBBBB", 3, 2, 1, 3, 0, 0, 1))
        palette = chunk(b"PLTE", b"\0\0\0\xff\xff\xff")
        body = b"\0\x80\0\0\0\x80\0\xa0"
        pixels = zlib.compress(body)
        data = chunk(b"IDAT", pixels[:1]) + chunk(b"IDAT", pixels[1:])
        end = chunk(b"IEND", b"")
        prefix = header + palette
        broken = [
            prefix + end, header + data + end, prefix + data + end + end,
            prefix + chunk(b"IDAT", pixels[:-1]) + end,
            prefix + chunk(b"IDAT", pixels + pixels) + end,
            prefix + chunk(b"IDAT", zlib.compress(body[:-2] + b"\x05\0")) + end,
            prefix + chunk(b"IDAT", zlib.compress(bytes(65537))) + end,
            prefix + data[:-1] + bytes([data[-1] ^ 1]) + end,
            signature + chunk(b"IHDR", struct.pack(">IIBBBBB", 0, 0, 8, 2, 0, 0, 0)) + data + end,
        ]
        for count, content in enumerate(broken, 1):
            with self.subTest(case=count):
                error = image(content)["error"]
                self.assertIn("PNG", error)
                self.assertIn("Do not retry", error)
                self.assertEqual(len((self.root / "calls").read_text().splitlines()), count)
                self.assertFalse((self.root / "hero.png").exists())
                self.assertFalse((self.root / ".hero.png.asset-part").exists())
        original = prefix + chunk(b"tEXt", b"Title\0Preserve me") + data + end
        self.assertEqual(image(original), {"width": 3, "height": 2, "bytes": len(original)})
        self.assertEqual((self.root / "hero.png").read_bytes(), original)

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
        self.assertIn("tone", self.run_asset("sound", "bad.wav", notes="G4", tone="kazoo")["error"])
        self.assertFalse((self.root / "bad.wav").exists())

    def test_repeated_chords_preserve_fractional_timing_and_release(self):
        # Four half-beats at 120 bpm take one second. Their boundaries
        # fall on alternating whole and half samples.
        notes = "C4+G4:0.5 " * 4 + "-:2 C4+G4:0.5"
        result = self.run_asset("sound", "pulse.wav", notes=notes, tone="chip")
        self.assertEqual(result["seconds"], 2.25)
        with wave.open(str(self.root / "pulse.wav")) as wav:
            self.assertEqual(wav.getnframes(), 44100 + 5512)
            first, second, third, fourth = [wav.readframes(n) for n in (5512, 5513, 5513, 5512)]
            self.assertEqual(first, fourth)
            self.assertEqual(second, third)
            self.assertTrue(any(first))
            # The attack is identical, but the longer chord's release starts
            # a sample later. Copying and padding the shorter one won't do.
            middle = len(first) // 2
            self.assertEqual(first[:middle], second[:middle])
            self.assertNotEqual(first[middle:], second[middle:len(first)])
            self.assertEqual(wav.readframes(22050), bytes(44100))
            self.assertEqual(wav.readframes(5512), first)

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

    def clip(self, name, samples, rate=22050, channels=1):
        with wave.open(str(self.root / name), "wb") as wav:
            wav.setparams((channels, 2, rate, 0, "NONE", ""))
            wav.writeframes(struct.pack(f"<{len(samples)}h", *samples))
        return {"path": name}

    def mix(self, name, *tracks):
        result = self.run_asset("mix", name, tracks=tracks)
        self.assertNotIn("error", result)
        with wave.open(str(self.root / name), "rb") as wav:
            frames = wav.getnframes()
            self.assertEqual((wav.getframerate(), wav.getsampwidth(), wav.getnchannels()), (22050, 2, 1))
            self.assertEqual(result["seconds"], round(frames / 22050, 3))
            return struct.unpack(f"<{frames}h", wav.readframes(frames))

    def test_mix_offsets_gains_repeated_sources_and_peak_protection(self):
        a = self.clip("cue.wav", [2000, 1000, -500])
        b = self.clip("bed.wav", [400, -800])
        mixed = self.mix("mix.wav", b, dict(a, gain=0.5, at=1 / 22050), dict(a, at=6 / 22050))
        self.assertEqual(mixed, (400, 200, 500, -250, 0, 0, 2000, 1000, -500))
        self.assertEqual(self.mix("copy.wav", {"path": "mix.wav"}), mixed)
        loud = self.clip("loud.wav", [-32768, 32767, 0])
        self.assertEqual(self.mix("hot.wav", loud, loud, dict(a, at=3 / 22050)),
                         (-32768, 32767, 0, 1000, 500, -250))
        self.assertIn("already exists", self.run_asset("mix", "cue.wav", tracks=[b])["error"])
        self.assertEqual(self.mix("unchanged.wav", a), (2000, 1000, -500))

    def test_mix_rounding_is_independent_of_order(self):
        # Real samples from an overlapping music, rain and narration cue.
        tracks = [dict(self.clip("music.wav", [1143]), gain=0.18), dict(self.clip("rain.wav", [-1857]), gain=0.32),
                  self.clip("voice.wav", [176])]
        self.assertEqual(self.mix("a.wav", *tracks), (-212,))
        self.assertEqual(self.mix("b.wav", *reversed(tracks)), (-212,))

    def test_mix_repeats_whole_clips_from_one_rounded_start(self):
        cue = self.clip("cue.wav", [-32768, 7, 32767])
        self.assertEqual(self.mix("loop.wav", dict(cue, repeat=23, at=1.8 / 22050)),
                         (0, 0) + (-32768, 7, 32767) * 23)
        # The cached cue still has three samples on the overlapping track.
        a = dict(cue, repeat=3, gain=0.5)
        b = dict(cue, at=3 / 22050, gain=0.5)
        self.assertEqual(self.mix("layer.wav", a, b),
                         (-16384, 4, 16384, -32768, 7, 32767, -16384, 4, 16384))
        self.assertEqual(self.mix("loud.wav", dict(cue, repeat=2), cue),
                         (-32768, 7, 32767, -16384, 4, 16384))
        pulse = dict(self.clip("pulse.wav", [2, 4]), repeat=3, at=1 / 22050)
        expected = (-16384, 6, 16388, -16382, 8, 16386, -16380, 4, 16384)
        self.assertEqual(self.mix("overlap.wav", pulse, a), expected)
        self.assertEqual(self.mix("reversed.wav", a, pulse), expected)

    def test_mix_bounds_include_every_play(self):
        cue = self.clip("cue.wav", [100] * 2205)
        for count in (True, 0, -1, 1.5, "2", None):
            with self.subTest(count=count):
                result = self.run_asset("mix", "bad.wav", tracks=[dict(cue, repeat=count)])
                self.assertIn("repeat", result["error"])
        for tracks in ([dict(cue, repeat=2**60)], [dict(cue, repeat=1200, at=1 / 22050)],
                       [dict(cue, repeat=801)] * 3):
            with self.subTest(tracks=tracks):
                self.assertIn("240 seconds", self.run_asset("mix", "bad.wav", tracks=tracks)["error"])
        self.assertFalse((self.root / "bad.wav").exists())
        self.assertFalse((self.root / ".bad.wav.asset-part").exists())

    def test_mix_joins_after_repeats_with_sample_rounded_gaps(self):
        a = self.clip("a.wav", [-32768, 32767, 40])
        b = self.clip("b.wav", [-7, 6])
        joined = self.mix("joined.wav", dict(a, at=1 / 22050, repeat=2),
                          dict(b, after=0, repeat=2), dict(a, after=1.8 / 22050))
        self.assertEqual(joined, (0,) + (-32768, 32767, 40) * 2 + (-7, 6) * 2 + (0, 0, -32768, 32767, 40))

    def test_sequence_scales_repeats_without_changing_the_cached_clip(self):
        cue = self.clip("cue.wav", [-7, -1, 3, 5])
        result = self.mix("sequence.wav", dict(cue, gain=0.5, repeat=2),
                          dict(cue, after=1 / 22050), dict(cue, after=0, gain=0, repeat=2))
        self.assertEqual(result, (-4, 0, 2, 2) * 2 + (0, -7, -1, 3, 5) + (0,) * 8)

    def test_sequence_uses_one_peak_even_when_tracks_are_out_of_order(self):
        quiet = self.clip("quiet.wav", [400, -200])
        peak = self.clip("peak.wav", [-16384, 8000])
        # The first listed clip starts last. The middle clip sets the
        # attenuation for all three, including the earlier half-volume cue.
        result = self.mix("gain.wav", dict(quiet, at=6 / 22050), dict(quiet, gain=0.5),
                          dict(peak, after=0, gain=4, repeat=2))
        self.assertEqual(result, (100, -50, -32768, 16000, -32768, 16000, 200, -100))
        self.assertEqual(self.mix("boost.wav", dict(quiet, gain=2, repeat=2)), (800, -400) * 2)

    def test_mix_after_uses_previous_track_not_furthest_end(self):
        bed = self.clip("bed.wav", [40] * 9)
        cue = self.clip("cue.wav", [6, 8])
        # The mixer sorts repeated layers for speed, but the last cue
        # still follows the two plays of the previous cue, not the bed.
        result = self.mix("intro.wav", bed, dict(cue, at=1 / 22050, repeat=2),
                          dict(cue, after=1 / 22050, gain=0.5))
        self.assertEqual(result, (40, 46, 48, 46, 48, 40, 43, 44, 40))

    def test_mix_rejects_ambiguous_or_invalid_after(self):
        cue = self.clip("cue.wav", [100] * 2205)
        invalid = [[dict(cue, after=0)], [cue, dict(cue, at=0, after=0)]]
        invalid.extend([cue, dict(cue, after=value)] for value in (True, None, "1", -0.1, 120))
        for tracks in invalid:
            with self.subTest(tracks=tracks):
                self.assertIn("after", self.run_asset("mix", "bad.wav", tracks=tracks)["error"])
        late = [dict(cue, repeat=1199), dict(cue, after=1 / 22050)]
        self.assertIn("120 seconds", self.run_asset("mix", "bad.wav", tracks=late)["error"])
        self.assertFalse((self.root / "bad.wav").exists())
        self.assertFalse((self.root / ".bad.wav.asset-part").exists())

    def test_mix_rejects_invalid_and_unbounded_inputs_without_publishing(self):
        cue = self.clip("cue.wav", [1000] * 32)
        stereo = self.clip("stereo.wav", [0, 100], channels=2)
        slow = self.clip("slow.wav", [0, 100], rate=8000)
        (self.root / "broken.wav").write_bytes((self.root / "cue.wav").read_bytes()[:-4])
        (self.root / "link.wav").symlink_to(self.root / "cue.wav")
        (self.root / "sub").symlink_to(self.root)
        os.mkfifo(self.root / "pipe.wav")
        invalid = [[], [cue] * 17, [cue, stereo], [slow], [dict(cue, gain=-1)], [dict(cue, gain=4.1)],
                   [dict(cue, at=True)], [dict(cue, at=-1)], [dict(cue, at=119.9999)]]
        invalid.extend([[{"path": path}] for path in ("../cue.wav", "link.wav", "pipe.wav", "sub/cue.wav",
                                                      "absent.wav", "broken.wav", "other.mp3")])
        for tracks in invalid:
            with self.subTest(tracks=tracks):
                self.assertIn("error", self.run_asset("mix", "bad.wav", tracks=tracks))
                self.assertFalse((self.root / "bad.wav").exists())
                self.assertFalse((self.root / ".bad.wav.asset-part").exists())
        self.assertFalse((self.root / "calls").exists())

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
