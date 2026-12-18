# /// script
# requires-python = ">=3.11"
# dependencies = ["mido==1.3.3", "numpy>=1.26,<3", "scipy>=1.12,<2"]
# ///
"""Run the audio checks with `uv run --no-config tests/test_music.py`."""

import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
MUSIC = ROOT / "skills/studio/music"
sys.path[:0] = [str(ROOT / "scripts"), str(MUSIC / "music-composition"), str(MUSIC / "music-rendering")]
import asset_doctor
import soundfonts


class BankDiscoveryTest(unittest.TestCase):
    def test_requested_bank_takes_priority_and_invalid_override_never_falls_back(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, {"HOME": str(root), "PATH": "/no-tools"}, clear=True))
        folder = root / ".local/share/soundfonts"
        folder.mkdir(parents=True)
        header = b"RIFF\x04\x00\x00\x00sfbk"
        compact, full = folder / "TimGM6mb.sf2", folder / "FluidR3_GM.sf2"
        compact.write_bytes(header)
        full.write_bytes(b"not a SoundFont")
        self.assertFalse(soundfonts.is_bank(full))
        full.write_bytes(header)
        self.assertEqual(full, soundfonts.select())
        os.environ["SOUNDFONT_PATH"] = str(compact)
        self.assertEqual(compact, soundfonts.select())
        os.environ["SOUNDFONT"] = str(root / "private.sfz")
        self.assertEqual(compact, soundfonts.select(compact))
        with self.assertRaisesRegex(ValueError, "sampler"):
            soundfonts.select()
        with patch("ctypes.CDLL", side_effect=AssertionError), patch("subprocess.run", side_effect=AssertionError):
            result = asset_doctor.music_status()
        self.assertEqual("invalid-override", result["selected"])
        self.assertNotIn("private", str(result))
        self.assertIn("TimGM6mb.sf2", result["gm_banks"])


class SoundtrackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(importlib.util.find_spec(m) for m in ("mido", "numpy", "scipy")):
            raise unittest.SkipTest("optional audio dependencies; run uv run --no-config tests/test_music.py")

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_tempo_map_and_trailing_rest_set_the_period(self):
        import mido
        import synth

        path = self.root / "two-tempos.mid"
        score = mido.MidiFile(ticks_per_beat=480)
        tempo = score.add_track()
        tempo.append(mido.MetaMessage("set_tempo", tempo=500000))
        tempo.append(mido.MetaMessage("set_tempo", tempo=1000000, time=480))
        tempo.append(mido.MetaMessage("end_of_track", time=960))
        part = score.add_track()
        part.append(mido.Message("note_on", note=60, velocity=80, time=240))
        part.append(mido.Message("note_off", note=60, time=720))
        score.save(path)
        frames, notes = synth.timeline(path)
        self.assertEqual(120000, frames)  # 0.5 s + 1 s + 1 s of rest
        self.assertEqual([12000, 72000], [frame for frame, _ in notes])

    def test_decay_wraps_across_multiple_short_periods_and_stereo_balance_survives(self):
        import numpy as np
        import soundtrack

        rate, period = 48000, 4800
        impulse = np.zeros((3 * period, 2), dtype=np.float32)
        impulse[20] = (.8, .2)
        impulse[2 * period + 100] = (.4, .1)
        pcm = soundtrack.master(impulse, rate, period, wet=0)
        self.assertEqual((period, 2), pcm.shape)
        self.assertAlmostEqual(.5, pcm[100, 0] / pcm[20, 0], places=3)
        self.assertAlmostEqual(.25, pcm[20, 1] / pcm[20, 0], places=3)
        self.assertLess(np.abs(pcm).max(), 28000)
        with self.assertRaisesRegex(ValueError, "silent"):
            soundtrack.master(np.zeros_like(impulse), rate, period, wet=.16)

    def test_stereo_bounce_keeps_period_and_refuses_mono(self):
        import numpy as np
        import soundtrack
        from scipy.io import wavfile

        path = self.root / "bounce.wav"
        left = np.sin(np.arange(44100) * 440 * 2 * np.pi / 44100)
        wavfile.write(path, 44100, left)
        with self.assertRaisesRegex(ValueError, "stereo"):
            soundtrack.bounce(path)
        wavfile.write(path, 44100, np.column_stack((left, -left)).astype(np.float32))
        rate, audio = soundtrack.bounce(path)
        pcm = soundtrack.master(audio, rate, len(audio), wet=.16)
        self.assertEqual((44100, 2), pcm.shape)
        self.assertGreater(np.abs(pcm[:, 0] + pcm[:, 1]).max(), 100)
        self.assertEqual(0, soundtrack.measure(pcm, rate, True)["clipped_samples"])

    def test_sample_score_through_local_fluidsynth(self):
        import lantern
        import soundtrack
        import synth

        bank = next(soundfonts.banks(), None)
        if bank is None or not soundfonts.library():
            self.skipTest("optional local GM bank and FluidSynth required")
        path = self.root / "score.mid"
        lantern.compose().save(path)
        audio, frames = synth.render(path, bank)
        pcm = soundtrack.master(audio, synth.RATE, frames, wet=.16)
        stats = soundtrack.measure(pcm, synth.RATE, True)
        self.assertEqual(960000, stats["frames"])
        self.assertEqual(0, stats["clipped_samples"])
        self.assertGreater(stats["rms_dbfs"], -40)
        self.assertLess(stats["seam_step"], stats["p999_step"])


if __name__ == "__main__":
    unittest.main()
