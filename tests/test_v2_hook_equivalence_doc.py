from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import export_v2_hook_equivalence as exporter


class V2HookEquivalenceDocTest(unittest.TestCase):
    def test_checked_in_inventory_matches_generator(self) -> None:
        self.assertEqual(exporter.render(), exporter.OUTPUT.read_text(encoding="utf-8"))

    def test_every_configured_hook_has_one_row(self) -> None:
        rendered = exporter.render()
        for hook_id in exporter.hook_order():
            self.assertEqual(rendered.count(f"| `{hook_id}` |"), 1)


if __name__ == "__main__":
    unittest.main()
