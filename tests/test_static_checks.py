from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import layered_config_hygiene_check as hygiene
import script_reachability_check as reachability


class ScriptReachabilityTest(unittest.TestCase):
    def test_mixed_references_follow_only_reachable_cycles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            makefile = root / "Makefile"
            makefile.write_text("python scripts/main.py\n")
            (root / "main.py").write_text('task = "worker.py"\n')
            (root / "worker.py").write_text("def run():\n    import lib as helper\n")
            (root / "lib.py").write_text('task = "end.py"\n')
            (root / "end.py").write_text("from worker import run\n")
            (root / "unused.py").write_text("import detached\n")
            (root / "detached.py").write_text("import unused\n")
            with patch.multiple(reachability, ROOT_FILES=[makefile], SCRIPTS_DIR=root):
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(reachability.main(), 1)
                self.assertEqual(
                    output.getvalue().splitlines()[1:],
                    [
                        "- unreachable script: scripts/detached.py",
                        "- unreachable script: scripts/unused.py",
                    ],
                )
                (root / "worker.py").write_text("import unused, lib as helper\n")
                with redirect_stdout(io.StringIO()):
                    self.assertEqual(reachability.main(), 0)

    def test_normalized_import_and_references_in_invalid_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            makefile = root / "Makefile"
            makefile.write_text("python main.py\n")
            (root / "main.py").write_text(
                "from \ufb01le import run\n", encoding="utf-8"
            )
            (root / "file.py").write_text('run("helper.py"\n')
            (root / "helper.py").write_text("pass\n")
            with (
                patch.multiple(reachability, ROOT_FILES=[makefile], SCRIPTS_DIR=root),
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(reachability.main(), 0)


class LayeredConfigHygieneTest(unittest.TestCase):
    def test_invalid_first_file_does_not_hide_second_layer_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first, second = root / "my_opencode.json", root / "my_opencode.jsonc"
            first.write_text('{"private-key": 1, "private-key": 2}')
            second.write_text(
                '{/* config */ "model": "example", "hooks": ["/private/path"]}'
            )
            with (
                patch.multiple(
                    hygiene, REPO_ROOT=root, PROJECT_LAYER_PATHS=[first, second]
                ),
                redirect_stdout(io.StringIO()) as output,
            ):
                self.assertEqual(hygiene.main(), 1)
            report = output.getvalue()
            self.assertIn("my_opencode.json is not a valid settings file", report)
            self.assertIn("my_opencode.jsonc uses blocked top-level key: model", report)
            self.assertIn("absolute-path value at: hooks.0", report)
            self.assertNotIn("private", report)

    def test_missing_optional_file_and_unreadable_layer_are_distinct(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "my_opencode.json"
            with patch.multiple(hygiene, REPO_ROOT=root, PROJECT_LAYER_PATHS=[path]):
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(hygiene.main(), 0)
                self.assertIn("checked_files: 0", output.getvalue())
                path.mkdir()
                with redirect_stdout(io.StringIO()) as output:
                    self.assertEqual(hygiene.main(), 1)
                self.assertIn("my_opencode.json could not be read", output.getvalue())
