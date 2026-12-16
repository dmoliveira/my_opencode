"""Exercise macOS voice selection on all CI platforms with a local inventory."""

import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import render

VOICES = """Albert    en_US  # a novelty voice
Eddy (Português (Brasil))    pt_BR   # character
Luciana   pt_BR   # Olá!
Joana   pt_PT   # Olá!
Samantha    en_US   # Hello
Mónica    es_ES   # Hola
Majed    ar_001
"""


class SpeechTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        env = patch.dict(os.environ, {}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        provider = patch.object(render, "run", side_effect=self.speak)
        self.provider = provider.start()
        self.addCleanup(provider.stop)
        self.text = "private: A próxima fase começa agora."

    def speak(self, args, work, timeout):
        self.assertEqual(args[0], "/usr/bin/say")
        self.assertNotIn("ASSET_SAY_VOICES", os.environ)
        if args[1:] == ["-v", "?"]:
            return 0, VOICES.encode()
        self.assertNotIn(self.text, " ".join(args))
        self.assertEqual((work / args[args.index("-f") + 1]).read_text(encoding="utf-8"), self.text)
        with wave.open(str(work / args[args.index("-o") + 1]), "wb") as wav:
            wav.setparams((1, 2, 22050, 0, "NONE", ""))
            wav.writeframes(b"\x00\x10" * 256)
        return 0, b""

    def test_explicit_locales_use_exact_installed_names(self):
        for value, expected in (("PT-br", "Luciana"), ("pt_PT", "Joana"), ("en-US", "Samantha"),
                                ("ar-001", "Majed"), ("MO\u0301NICA", "Mónica"),
                                ("Eddy (Português (Brasil))", "Eddy (Português (Brasil))")):
            with self.subTest(voice=value):
                self.provider.reset_mock()
                os.environ["ASSET_SAY_VOICES"] = VOICES
                data = render.speech({"text": self.text, "voice": value, "wpm": 140}, self.work)
                self.assertTrue(data.startswith(b"RIFF"))
                self.assertEqual(self.provider.call_count, 1)
                args = self.provider.call_args.args[0]
                self.assertEqual(args[args.index("-v") + 1], expected)
                self.assertEqual(args[args.index("-r") + 1], "140")

    def test_default_skips_inventory_and_unavailable_never_uses_default(self):
        render.speech({"text": self.text}, self.work)
        self.assertEqual(self.provider.call_count, 1)
        self.assertNotIn("-v", self.provider.call_args.args[0])
        self.assertNotIn("-r", self.provider.call_args.args[0])
        for value in ("pt", "pt-AO", "-v", "?", "unknown voice"):
            with self.subTest(voice=value):
                self.provider.reset_mock()
                with self.assertRaisesRegex(render.AssetError, "Voice unavailable"):
                    render.speech({"text": self.text, "voice": value}, self.work)
                self.assertEqual(self.provider.call_count, 1)
                self.assertEqual(self.provider.call_args.args[0], ["/usr/bin/say", "-v", "?"])

    def test_invalid_parameters_are_rejected_before_speech(self):
        for params in ({"wpm": 79}, {"wpm": 351}, {"wpm": 112.5}, {"wpm": True}, {"voice": " "},
                       {"voice": "a" * 129}, {"text": "hi\0there"}, {"text": "[[rate 900]]hello"}):
            with self.subTest(params=params), self.assertRaises(render.AssetError):
                render.speech({"text": self.text, **params}, self.work)
        self.provider.assert_not_called()

    def test_silent_and_incomplete_files_are_not_published(self):
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.work)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 22050, 0, "NONE", ""))
            wav.writeframes(b"\x07\x00\xf9\xff" * 128)
        data = buf.getvalue()
        for audio, message in ((data, "No audible speech"), (data[:-4], "Incomplete")):
            with patch.object(render, "speech", return_value=audio), self.assertRaisesRegex(render.AssetError, message):
                render.render("speech", {"path": "voice.wav", "text": "こんにちは。"})
            self.assertEqual(list(self.work.iterdir()), [])
