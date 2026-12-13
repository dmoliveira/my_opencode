from __future__ import annotations

from contextlib import redirect_stdout
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_changed


class ChangedChecksTest(unittest.TestCase):
    def test_only_clipped_failures_keep_a_private_log(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(tempfile, "tempdir", directory):
            for status in (0, 3):
                command = [sys.executable, "-c", f"print('x'*6000+'needle'+'y'*12000);exit({status})"]
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(check_changed.run(command), status)
                logs = list(Path(directory).glob("opencode-check-*.log"))
                if status:
                    log, = logs
                    self.assertIn(str(log), output.getvalue())
                    self.assertNotIn("needle", output.getvalue())
                    self.assertIn("needle", log.read_text())
                    self.assertFalse(log.stat().st_mode & 0o077)
                else:
                    self.assertEqual(logs, [])

    def test_feature_commit_stage_reversal_and_untracked_test_are_all_seen(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)

            def git(*args: str) -> None:
                subprocess.run(
                    ["git", "--no-pager", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                    cwd=repo, check=True, capture_output=True, timeout=8, stdin=subprocess.DEVNULL,
                )

            git("init", "-b", "main")
            (repo / "scripts").mkdir()
            (repo / "tests").mkdir()
            (repo / "tests/__init__.py").touch()
            shutil.copy(ROOT / "scripts/isolated_unittest.py", repo / "scripts")
            (repo / "README.md").write_text("Original\n")
            git("add", "README.md", "scripts", "tests")
            git("commit", "-m", "base")
            with patch.object(check_changed, "ROOT", repo):
                clean = check_changed.changed_files(None)
                self.assertFalse(clean.paths)
                self.assertEqual(clean, check_changed.changed_files("HEAD"))
                self.assertEqual(clean, check_changed.changed_files(clean.base))
            git("switch", "-c", "feature")
            (repo / "scripts/example.py").write_text("VALUE = 1\n")
            git("add", "scripts/example.py")
            git("commit", "-m", "implementation")
            (repo / "README.md").write_text("Staged\n")
            git("add", "README.md")
            (repo / "README.md").write_text("Original\n")
            (repo / "tests/test_example.py").write_text(
                "import unittest\nclass Test(unittest.TestCase):\n"
                "    def test_failure(self): self.fail('expected diagnostic')\n"
            )
            with patch.object(check_changed, "ROOT", repo):
                _, paths, whitespace = check_changed.changed_files(None)
                self.assertEqual(paths, {"scripts/example.py", "README.md", "tests/test_example.py"})
                self.assertEqual(len(whitespace), 3)
                local = check_changed.changed_files("HEAD")
                self.assertEqual(local.paths, {"README.md", "tests/test_example.py"})
                self.assertEqual(len(local.whitespace_checks), 2)
                plan = check_changed.checks(paths)
                self.assertFalse(any(cmd[:2] == ["make", "validate"] for cmd in plan))
                test, = [cmd for cmd in plan if "scripts/isolated_unittest.py" in cmd]
                # A file committed on this branch then removed from the index
                # used to vanish when comparing the index to the merge base.
                git("rm", "-q", "--", "scripts/example.py")
                (repo / "new\nname").touch()
                self.assertEqual(check_changed.changed_files(None).paths, paths | {"new\nname"})
                git("mv", "--", "README.md", "  leading \tspace.md")
                self.assertEqual(check_changed.changed_files(None).paths,
                                 paths | {"new\nname", "  leading \tspace.md"})
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertNotEqual(check_changed.run(test), 0)
                self.assertIn("expected diagnostic", output.getvalue())

    def test_unmapped_and_plugin_edits_keep_both_validation_lanes(self) -> None:
        plan = check_changed.checks({"scripts/deleted.py", "plugin/gateway-core/src/index.ts"})
        self.assertTrue(any(cmd[:2] == ["make", "validate"] for cmd in plan))
        self.assertIn(["npm", "--prefix", "plugin/gateway-core", "test"], plan)
