"""Round-trip Git's own filenames through both change consumers."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from pr_review_analyzer import parse_diff


class GitDiffTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.repo = Path(directory.name)
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "--no-pager", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
             "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
            cwd=self.repo, stdin=subprocess.DEVNULL, timeout=8,
        )

    def command(self, script, action, *args, expect=0):
        result = subprocess.run(
            [sys.executable, "-B", SCRIPTS / script, action, *args, "--json"],
            cwd=self.repo, stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
        )
        self.assertEqual(result.returncode, expect, result.stderr)
        return json.loads(result.stdout)

    def test_range_and_exported_patch_match_for_edits_deletes_renames_and_binary(self):
        old = self.repo / "old name"
        old.write_text("kept\n")
        removed = self.repo / "deleted file"
        removed.write_text("gone\n")
        self.git("add", "--", ".")
        self.git("commit", "-qm", "base")
        self.git("switch", "-qc", "topic")
        old.rename(self.repo / "other name")
        removed.unlink()
        (self.repo / "scripts").mkdir()
        (self.repo / "scripts/a name.py").write_text("++ b/not-a-header\nnext\n")
        (self.repo / "dir b").mkdir()
        (self.repo / "dir b/binary blob").write_bytes(b"\x00\xff")
        (self.repo / 'quote"\t☃\n').write_bytes(b"\x00")
        self.git("add", "--", ".")
        self.git("commit", "-qm", "edits")
        expected = {"other name", "deleted file", "scripts/a name.py", "dir b/binary blob", 'quote"\t☃\n'}
        diff = self.git("diff", "main...HEAD", "--")
        (self.repo / "patch").write_bytes(diff + diff)
        for args in (("--since", "main"), ("--diff-file", "patch")):
            report = self.command("changes_command.py", "explain", *args)
            self.assertCountEqual(report["paths"], expected)
            self.assertTrue(report["categories"]["scripts"])
        entries = {entry.path: entry for entry in parse_diff(diff.decode())}
        self.assertEqual(set(entries), expected)
        self.assertEqual(entries["scripts/a name.py"].added, [(1, "++ b/not-a-header"), (2, "next")])
        report = self.command("pr_review_analyzer.py", "analyze")
        self.assertEqual(report["files_changed"], len(expected))

    def test_option_like_revision_is_a_failed_range_not_a_diff_option(self):
        self.git("commit", "-qm", "base", "--allow-empty")
        for script, action, key in (("changes_command.py", "explain", "reason_code"),
                                    ("pr_review_analyzer.py", "analyze", "code")):
            report = self.command(script, action, "--base", "--output=unexpected", expect=1)
            self.assertEqual(report[key], "git_diff_failed")
            self.assertEqual({file.name for file in self.repo.iterdir()}, {".git"})
