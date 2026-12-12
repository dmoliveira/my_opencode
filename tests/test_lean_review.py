from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HELPER = Path(__file__).resolve().parents[1] / "scripts/lean_review.py"


class ReviewTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "--no-pager", "-c", "user.name=Test", "-c", "user.email=t@example.invalid",
             "-c", "commit.gpgsign=false", *args], cwd=self.repo, timeout=8, text=True,
        ).strip()

    def view(self, *args):
        return subprocess.check_output([sys.executable, "-I", str(HELPER), *args],
                                       cwd=self.repo, timeout=15, text=True)

    def test_local_includes_new_files_and_both_sides_of_index_reversal(self):
        file = self.repo / "changed"
        file.write_text("baseline\n")
        self.git("add", "--", "changed")
        self.git("commit", "-qm", "base")
        file.write_text("staged edit\n")
        self.git("add", "--", "changed")
        file.write_text("baseline\n")
        (self.repo / "new file").write_text("brand new\n")
        (self.repo / ".env.local").write_text("private fixture")
        (self.repo / "link").symlink_to(".env.local")
        (self.repo / "credentials.json").write_text("private fixture")
        self.git("add", "--", "credentials.json")
        before = (self.repo / ".git/index").read_bytes()
        output = self.view()
        self.assertIn("brand new", output)
        self.assertNotIn("private fixture", output)
        self.assertIn("+staged edit", output)
        self.assertIn("-staged edit", output)
        staged = self.view("staged")
        self.assertIn("+staged edit", staged)
        self.assertNotIn("-staged edit", staged)
        self.assertNotIn("brand new", staged)
        self.assertEqual((self.repo / ".git/index").read_bytes(), before)

    def test_history_ignores_uncommitted_changes_and_rejects_options(self):
        self.git("commit", "--allow-empty", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "-c", "topic")
        file = self.repo / "topic.txt"
        file.write_text("first change\n")
        self.git("add", "--", file.name)
        self.git("commit", "-qm", "first")
        first = self.git("rev-parse", "HEAD")
        file.write_text("second change\n")
        self.git("commit", "-qam", "second")
        file.write_text("uncommitted change\n")
        self.assertIn("+first change", self.view("commit", first[:9]))
        for output in (self.view("branch"), self.view("since", base)):
            self.assertIn("+second change", output)
            self.assertNotIn("uncommitted change", output)
        result = subprocess.run([sys.executable, "-I", str(HELPER), "commit", "--output=unsafe"],
                                cwd=self.repo, timeout=10, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.repo / "unsafe").exists())

    def test_new_repo_skips_binary_and_bounds_large_new_files(self):
        (self.repo / "binary").write_bytes(b"\0hidden marker")
        (self.repo / "long").write_text("large\n" * 10000)
        output = self.view()
        self.assertNotIn("hidden marker", output)
        self.assertIn("partial preview", output)
        self.assertLessEqual(len(output.splitlines()), 220)
        self.assertLessEqual(len(output.encode()), 12000)

    def test_replaced_file_never_selects_a_filtered_descendant(self):
        node = self.repo / "node"
        node.write_text("old\n")
        self.git("add", "--", "node")
        self.git("commit", "-qm", "base")
        node.unlink()
        node.mkdir()
        (node / ".env").write_text("private fixture\n")
        (node / "public").write_text("normal fixture\n")
        self.git("add", "--", "node")
        local, staged = self.view(), self.view("staged")
        self.git("commit", "-qm", "replace file with directory")
        committed = self.view("commit", self.git("rev-parse", "HEAD"))
        for output in (local, staged, committed):
            self.assertIn("overlapping directory", output)
            self.assertIn("normal fixture", output)
            self.assertNotIn("private fixture", output)

    def test_large_tracked_patch_and_literal_paths_remain_bounded(self):
        name = "new\nfile with spaces"
        (self.repo / name).write_text("first line\n" + "more\n" * 90000 + "last line\n")
        self.git("add", "--", name)
        (self.repo / ".gitignore").write_text("ignored\n")
        (self.repo / "ignored").write_text("excluded content\n")
        output = self.view()
        self.assertIn("first line", output)
        self.assertIn("partial preview", output)
        self.assertNotIn("last line", output)
        self.assertNotIn("excluded content", output)
        self.assertLessEqual(len(output.encode()), 12000)
