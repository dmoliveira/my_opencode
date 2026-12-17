import json
import os
import runpy
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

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
                                cwd=self.repo, timeout=10, capture_output=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.repo / "unsafe").exists())

    def test_history_from_nested_directory_in_multiline_checkout_requires_a_real_id(self):
        self.repo = self.repo / "checkout\nroot"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        (self.repo / "outside").write_text("top-level change\n")
        self.git("add", "--", "outside")
        self.git("commit", "-qm", "base")
        sha = self.git("rev-parse", "HEAD")
        branch = "aaaaaaa" if not sha.startswith("aaaaaaa") else "bbbbbbb"
        self.git("branch", branch)
        self.repo = self.repo / "subdirectory"
        self.repo.mkdir()
        self.assertIn("+top-level change", self.view("commit", sha[:10].upper()))
        result = subprocess.run([sys.executable, "-I", str(HELPER), "commit", branch],
                                cwd=self.repo, timeout=10, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Not a commit ID", result.stderr)

    def test_lane_includes_each_layer_even_when_changes_cancel(self):
        file = self.repo / "item"
        file.write_text("initial\n")
        self.git("add", "--", "item")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        self.git("switch", "-qc", "worker")
        self.assertEqual(self.view("lane", base).strip(), "No changes in scope.")
        file.write_text("committed\n")
        self.git("commit", "-qam", "worker change")
        file.write_text("initial\n")
        self.git("add", "--", "item")
        file.write_text("committed\n")
        (self.repo / "note").write_text("pending note\n")
        (self.repo / ".env").write_text("PRIVATE\n")
        before = (self.repo / ".git/index").read_bytes()
        text = self.view("lane", base[:10])
        self.assertIn(f"committed {base}..HEAD: 1 paths", text)
        self.assertEqual(text.count("+committed\n"), 2)
        self.assertIn("-committed\n+initial", text)
        self.assertIn('#4 "note"', text)
        self.assertIn("pending note", text)
        self.assertNotIn("PRIVATE", text)
        staged = self.view("lane", base, "file", "2", "hunk", "1")
        self.assertIn("--- staged ---", staged)
        self.assertIn("-committed\n+initial", staged)
        self.assertNotIn("+committed", staged)
        self.assertNotIn("pending note", staged)
        self.assertEqual((self.repo / ".git/index").read_bytes(), before)

    def test_lane_rejects_unrelated_base_conflicts_and_redirected_index(self):
        file = self.repo / "item"
        file.write_text("base\n")
        self.git("add", "--", "item")
        self.git("commit", "-qm", "base")
        base = self.git("rev-parse", "HEAD")
        self.git("switch", "-qc", "other")
        file.write_text("other\n")
        self.git("commit", "-qam", "other")
        other = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "main")
        file.write_text("parent\n")
        self.git("commit", "-qam", "parent")

        def reject(revision, message, **overrides):
            result = subprocess.run([sys.executable, "-I", str(HELPER), "lane", revision],
                                    env=dict(os.environ, **overrides), cwd=self.repo,
                                    capture_output=True, timeout=10, text=True, check=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertIn(message, result.stderr)

        reject(other, "ancestor")
        reject("main", "Usage:")
        reject(base, "overrides", GIT_INDEX_FILE=str(self.repo / ".git/index"))
        with self.assertRaises(subprocess.CalledProcessError):
            self.git("merge", "other")
        reject(base, "unmerged")

    def test_new_repo_skips_binary_and_bounds_large_new_files(self):
        (self.repo / "binary").write_bytes(b"\0hidden marker")
        (self.repo / "long").write_text("large\n" * 10000)
        output = self.view()
        self.assertNotIn("hidden marker", output)
        self.assertIn("partial preview", output)
        self.assertLessEqual(len(output.splitlines()), 220)
        self.assertLessEqual(len(output.encode()), 12000)

    def test_untracked_sample_skips_a_replacement_between_inspection_and_open(self):
        sample = runpy.run_path(str(HELPER))["untracked_sample"]
        item = self.repo / "item"
        item.write_text("first\n")
        replacement = self.repo / "other"
        replacement.write_text("later\n")
        real_open = os.open

        def replace_then_open(path, flags):
            replacement.replace(item)
            return real_open(path, flags)

        with chdir(self.repo):
            with patch.object(os, "open", replace_then_open):
                self.assertIn(b"non-regular; skipped", sample("item", {}))
            self.assertEqual(sample("item", {}), b"later\n")

    def test_untracked_sample_skips_linked_ancestors_and_hard_links(self):
        sample = runpy.run_path(str(HELPER))["untracked_sample"]
        real_open = os.open

        def link_then_open(path, flags):
            # Preserve the file identity: only the path to it changes.
            Path("dir").rename("moved")
            Path("dir").symlink_to("moved")
            return real_open(path, flags)

        with chdir(self.repo):
            Path("dir").mkdir()
            Path("dir/file").write_text("ordinary\n")
            with patch.object(os, "open", link_then_open):
                self.assertIn(b"non-regular; skipped", sample("dir/file", {}))
            self.assertIn(b"non-regular; skipped", sample("dir/file", {}))
            self.assertEqual(sample("moved/file", {}), b"ordinary\n")
            Path("other").hardlink_to("moved/file")
            self.assertIn(b"non-regular; skipped", sample("moved/file", {}))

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
        partial = self.view("staged", "file", "1", "hunk", "1")
        self.assertIn("1 clipped; scan capped", partial)
        self.assertNotIn("selected hunk complete", partial)

    def test_compact_batch_fits_all_edits_and_preserves_non_text_headers(self):
        names = [f"edit{i:02}" for i in range(28)] + ["quoted\nname", "removed", "script"]
        for name in names:
            (self.repo / name).write_text("before\n")
        (self.repo / "binary").write_bytes(b"\0before")
        self.git("add", "--", ".")
        self.git("commit", "-qm", "base")
        for name in names:
            (self.repo / name).write_text("after\n")
        (self.repo / "removed").unlink()
        (self.repo / "new").write_text("created\n")
        (self.repo / "binary").write_bytes(b"\0after")
        self.git("add", "--", ".")
        self.git("update-index", "--chmod=+x", "--", "script")

        output = self.view("staged")
        self.assertNotIn("partial preview", output)
        self.assertEqual(output.count("+after\n"), 30)
        self.assertIn(r'diff --git "a/quoted\nname" "b/quoted\nname"', output)
        for notice in ("new file mode", "deleted file mode", "new mode 100755", "Binary files"):
            self.assertIn(notice, output)
        self.assertIn("--- a/edit00", self.view("staged", "file", "2"))

    def test_clipped_file_points_to_unseen_edits_in_the_same_scope(self):
        path = self.repo / "config.py"
        path.write_text("before = 0\n" + "unchanged\n" * 8 + "last = 0\n")
        self.git("add", "--", path.name)
        self.git("commit", "-qm", "base")
        path.write_text("first = 1\n" * 180 + "unchanged\n" * 8 + "last = 1\n")
        self.git("add", "--", path.name)
        path.write_text("unstaged = True\n")
        preview = self.view("staged")
        self.assertNotIn("+last = 1", preview)
        self.assertIn("next: /review staged file 1 hunk 2]", preview)
        self.assertIn("+last = 1", self.view("staged", "file", "1", "hunk", "2"))

        (self.repo / "a").write_text("another file\n")
        self.git("add", "--", "a")
        self.git("commit", "-qm", "change")
        sha = self.git("rev-parse", "HEAD")[:10]
        partial = self.view("commit", sha, "file", "2")
        command = partial.split("next: ")[1].split("]")[0]
        self.assertEqual(command, f"/review commit {sha} file 2 hunk 2")
        more = self.view(*command.split()[1:])
        self.assertIn("+last = 1", more)
        self.assertIn("[selected hunk complete]", more)
        self.assertIn("1 other paths omitted", more)
        self.assertNotIn("unstaged", more)
        self.assertNotIn("another file", more)

    def test_clipped_file_does_not_suggest_replaying_a_giant_hunk_or_repeated_edits(self):
        path = self.repo / "data"
        path.write_text("row\n" * 300)
        self.git("add", "--", path.name)
        self.assertNotIn("next:", self.view("staged"))
        self.git("commit", "-qm", "base")
        path.write_text("changed\n" * 200 + "row\n" * 300 + "changed\n")
        self.git("add", "--", path.name)
        self.assertNotIn("next:", self.view("staged", "file", "1"))
        self.assertIn("+changed", self.view("staged", "file", "1", "hunk", "2"))
        # A plus sign after a Unicode line separator is still part of the
        # context line, not a new edit in the second hunk.
        context = "row\n" * 300 + "row\u2028+not an addition\n"
        path.write_text(context)
        self.git("add", "--", path.name)
        self.git("commit", "-qm", "context")
        path.write_text("changed\n" * 200 + context + "changed\n")
        self.assertNotIn("next:", self.view())

    def test_hunk_hint_looks_past_the_byte_cut_without_guessing_at_a_partial_line(self):
        path = self.repo / "config"
        path.write_text("old\n" + "same\n" * 8)
        self.git("add", "--", path.name)
        self.git("commit", "-qm", "base")
        path.write_text("x" * 7520 + "\n" + "same\n" * 8 + "next edit\n")
        preview = self.view()
        self.assertNotIn("+next edit", preview)
        self.assertIn("next: /review file 1 hunk 2]", preview)
        self.assertIn("+next edit", self.view("file", "1", "hunk", "2"))
        path.write_text("x" * 7520 + "\n" + "same\n" * 8 + "too long" * 1500 + "\n")
        self.assertNotIn("next:", self.view())
        clipped = self.view("file", "1", "hunk", "2")
        self.assertIn("1 clipped", clipped)
        self.assertNotIn("selected hunk complete", clipped)

    def test_balances_files_and_expands_only_the_selected_staged_hunk(self):
        source = self.repo / "z.py"
        source.write_text("old\n" + "unchanged\n" * 12 + "middle\n" + "stable\n" * 12 + "last\n")
        self.git("add", "--", "z.py")
        self.git("commit", "-qm", "base")
        (self.repo / "a").write_text("large\n" * 30000)
        (self.repo / "dist").mkdir()
        (self.repo / "dist/gen").write_text("generated\n" * 30000)
        (self.repo / ".env").write_text("private fixture")
        source.write_text("first fix\n" + "unchanged\n" * 12 + "faulty return\n" + "stable\n" * 12 + "last fix\n")
        self.git("add", "--", ".")
        source.write_text("unrelated working tree\n")
        preview = self.view("staged")
        self.assertIn('#2 "z.py" hunk 2', preview)
        self.assertIn("+faulty return", preview)
        self.assertIn("+last fix", preview)
        self.assertIn("clipped", preview)
        self.assertNotIn("private fixture", preview)
        self.assertLessEqual(len(preview.encode()), 12000)
        expanded = self.view("staged", "file", "2", "hunk", "2")
        self.assertIn("+faulty return", expanded)
        for forbidden in ("first fix", "last fix", "generated", "private fixture", "unrelated working tree"):
            self.assertNotIn(forbidden, expanded)

    def test_clipped_replacement_shows_the_new_code_before_the_next_file(self):
        source = self.repo / "a.py"
        source.write_text("old_setting = 0\n" + "obsolete = True\n" * 60)
        self.git("add", "--", "a.py")
        self.git("commit", "-qm", "base")
        source.write_text("new_setting = 1\n")
        (self.repo / "b").write_text("other edit\n" + "large\n" * 2000)
        self.git("add", "--", "a.py", "b")

        preview = self.view("staged")
        sample = preview.split('#2 "b" hunk 1')[0]
        self.assertIn("[samples]\n@@ -1,61 +1 @@\n-old_setting = 0", sample)
        self.assertIn("+new_setting = 1", sample)
        self.assertIn("+other edit", preview)
        full = self.view("staged", "file", "1", "hunk", "1")
        self.assertIn("-obsolete = True\n" * 60 + "+new_setting = 1", full)
        self.assertNotIn("[samples]", full)

    def test_wide_additions_leave_complete_edits_visible_in_later_hunks(self):
        target = self.repo / "target.py"
        target.write_text("".join(f"old{i}\n" + "keep\n" * 5 for i in range(16)))
        self.git("add", "--", "target.py")
        self.git("commit", "-qm", "base")
        target.write_text(target.read_text().replace("old", "new"))
        wide = "".join(f"wide{i:02} " + "é" * 45 + "\n" for i in range(30))
        for i in range(9):
            (self.repo / f"large{i}").write_text(wide)
        self.git("add", "--", ".")

        preview = self.view("staged")
        self.assertIn("+new15\n", preview)
        self.assertEqual(preview.count("+wide00 "), 9)
        for line in preview.splitlines():
            if line.startswith("+wide"):
                self.assertIn(line[1:], wide.splitlines())
        self.assertLessEqual(len(preview.encode()), 12000)

    def test_shortening_a_sample_does_not_shift_later_excerpts(self):
        excerpts = runpy.run_path(str(HELPER))["excerpts"]
        left = b"@@ -1,31 +1,2 @@\n start\n" + b"-obsolete entry\n" * 30
        right = b"@@ -1,2 +1,31 @@\n more\n-old\n" + b"+edit\n" * 30

        def preview(value):
            patches = {"a": left + b"+" + value + b"\n", "b": right}
            return excerpts(["diff"], [(1, "a"), (2, "b")], 400, 14, None, patches)

        short, long = preview(b"ready"), preview(b"x" * 500)
        self.assertIn("+ready", short[0])
        self.assertNotIn("[samples]", long[0])
        self.assertEqual(short[1:], long[1:])

    def test_type_change_does_not_sample_the_following_patch_header_as_code(self):
        source = self.repo / "a"
        source.write_text("old content\n" * 60)
        self.git("add", "--", "a")
        self.git("commit", "-qm", "base")
        source.unlink()
        source.symlink_to("b")
        (self.repo / "b").write_text("other content\n" * 1000)
        self.git("add", "--", "a", "b")
        preview = self.view("staged")
        self.assertIn("-old content", preview)
        self.assertIn("+b", preview)
        self.assertNotIn("+++ b/a", preview)
        self.assertNotIn("[samples]", preview)

    def test_untracked_line_overflow_opens_each_file_once_per_preview(self):
        paths = ["one", "two"]
        for name in paths:
            (self.repo / name).write_text(f"original {name}\n" * 100)
        preview = runpy.run_path(str(HELPER))["preview"]
        with chdir(self.repo), patch.object(os, "open", wraps=os.open) as opened:
            result = preview([])
            self.assertIn("clipped", result)
            for name in paths:
                self.assertIn(f"original {name}", result)
                self.assertEqual(sum(os.fsdecode(call.args[0]) == name for call in opened.call_args_list), 1)
            (self.repo / "one").write_text("updated\n")
            self.assertIn("updated", preview([]))

    def test_untracked_overflow_selects_beyond_default_cap_and_rejects_invalid_index(self):
        for i in range(45):
            (self.repo / f"f{i:02d}").write_text(f"distinct {i}\n" * 500)
        result = self.view()
        self.assertIn("5 other paths omitted", result)
        self.assertIn("files without excerpts", result)
        self.assertLessEqual(len(result.splitlines()), 220)
        self.assertLessEqual(len(result.encode()), 12000)
        self.assertIn("next: /review page 2", result)
        page = self.view("page", "2")
        self.assertIn('#41 "f40"', page)
        self.assertNotIn("distinct 39", page)
        self.assertNotIn("next:", page)
        self.assertIn("distinct 44", self.view("file", "45"))
        for selector in (["file", "0"], ["file", "46"], ["file", "1", "hunk", "--output=x"],
                         ["page", "0"], ["page", "3"], ["page", "2", "file", "1"],
                         ["page", "1;echo"], ["page", "٢"]):
            with self.assertRaises(subprocess.CalledProcessError):
                subprocess.check_output([sys.executable, "-I", str(HELPER), *selector], cwd=self.repo,
                                        stderr=subprocess.PIPE, timeout=8)

    def test_paging_preserves_scope_numbers_and_filters_before_slicing(self):
        for i in range(42):
            (self.repo / f"f{i:02d}").write_text(f"change {i}\n" * 80)
        (self.repo / ".env").write_text("private marker\n")
        (self.repo / "build").mkdir()
        (self.repo / "build/a").write_text("generated last\n")
        self.git("add", "--", ".")
        first = self.view("staged")
        self.assertIn("page 1/2", first)
        self.assertIn("+change 39", first)
        self.assertNotIn("+change 40", first)
        self.assertNotIn("private marker", first)
        self.assertLessEqual(len(first.splitlines()), 220)
        self.assertLessEqual(len(first.encode()), 12000)
        next_command = first.splitlines()[0].split("next: ", 1)[1].removesuffix("]")
        self.assertEqual(next_command, "/review staged page 2")
        second = self.view(*next_command.split()[1:])
        self.assertIn('#41 "f40"', second)
        self.assertIn('#43 "build/a"', second)
        self.assertNotIn("private marker", second)
        self.assertNotIn("+change 39", second)
        for i in range(41):
            (self.repo / f"new{i:02d}").write_text(f"local {i}\n")
        local = self.view("page", "2")
        self.assertIn('#41 "new40"', local)
        self.assertIn('#82 "f40"', local)
        self.assertIn("+change 40", self.view("file", "82"))
        self.git("commit", "-qm", "large commit")
        sha = self.git("rev-parse", "HEAD")
        self.assertIn(f"next: /review commit {sha[:9]} page 2", self.view("commit", sha[:9]))
        self.assertIn("+change 40", self.view("commit", sha, "page", "2"))
        report = json.loads(subprocess.check_output(
            [sys.executable, "-I", str(Path(__file__).with_name("benchmark_review.py")),
             "--tip", sha, "--count", "1", "--pages", "4"], cwd=self.repo, timeout=15,
        ))
        self.assertEqual((report["previews"], report["files_with_changes"]), (2, 43))

    def test_batches_follow_git_path_order_and_survive_an_oversized_first_patch(self):
        (self.repo / "a").write_text("very large\n" * 60000)
        (self.repo / "build").mkdir()
        (self.repo / "build/b").write_text("generated\n" * 300)
        (self.repo / "c\ntab").write_text("diff --git a/fake b/fake\n" * 300)
        (self.repo / "z").write_text("last file\n" * 300)
        self.git("add", "--", ".")
        output = self.view("staged")
        for header, change in ((r'#2 "c\ntab"', "+diff --git a/fake b/fake"),
                               ('#3 "z"', "+last file"), ('#4 "build/b"', "+generated")):
            sample = output.split(header + " hunk 1", 1)[1].split("\n#", 1)[0]
            self.assertIn(change, sample)
        self.assertIn("scan capped", output)
