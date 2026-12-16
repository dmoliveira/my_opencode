from __future__ import annotations

import json
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


class ModelSelectionTest(unittest.TestCase):
    def _config(self) -> dict:
        return json.loads((REPO_ROOT / "opencode.json").read_text(encoding="utf-8"))

    def test_gpt6_model_entries_have_exact_reasoning_variants(self) -> None:
        models = self._config()["providers"]["openai"]["models"]
        for name in ("gpt-6-luna", "gpt-6.1-sol"):
            efforts = ["low", "medium", "high", "xhigh", "max"]
            if name == "gpt-6-luna":
                efforts.insert(0, "none")
            self.assertEqual(
                [{"id": level, "settings": {"reasoningEffort": level}} for level in efforts],
                models[name]["variants"],
            )


if __name__ == "__main__":
    unittest.main()
