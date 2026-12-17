from __future__ import annotations

import gc
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_changed


class ChangedChecksTest(unittest.TestCase):
    def test_receipt_runs_the_previewed_checks_and_keeps_the_failing_command(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            scripts = repo / "scripts"
            scripts.mkdir()
            for name in ("check_changed.py", "isolated_unittest.py"):
                shutil.copy(ROOT / "scripts" / name, scripts)
            tests = repo / "tests"
            tests.mkdir()
            (tests / "__init__.py").touch()
            first = tests / "test_first.py"
            first.write_text("import unittest\n")
            git = ["git", "--no-pager", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                   "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
            for args in (["init", "-q"], ["add", "--", "tests", "scripts"], ["commit", "-qm", "base"]):
                subprocess.run([*git, *args], cwd=repo, capture_output=True, check=True, timeout=8)
            first.write_text("import unittest\n\nclass Tests(unittest.TestCase):\n    def test_one(self): pass\n")
            subprocess.run([*git, "add", "--", "tests"], cwd=repo, check=True, timeout=8)
            first.write_text(first.read_text().replace("pass", "self.assertTrue(True)"))
            other = tests / "test_other.py"
            other.write_text("import unittest\n")

            def check(*args, verbose="0", status=0):
                result = subprocess.run(
                    [sys.executable, "-B", "scripts/check_changed.py", *args], cwd=repo,
                    env=dict(os.environ, CHECK_BASE="HEAD", CHECK_VERBOSE=verbose, PYTHONDONTWRITEBYTECODE="1"),
                    timeout=12, stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False,
                )
                self.assertEqual(result.returncode, status, result.stdout + result.stderr)
                return result.stdout

            plan = check("--plan")
            self.assertEqual(plan.count("\n+ "), 3)
            self.assertIn("tests/test_first.py tests/test_other.py", plan)
            verbose = check("--verbose")
            self.assertEqual(verbose, plan + "unittest: ran=1\ncheck-changed: PASS\n")
            self.assertEqual(check(verbose="1"), verbose)
            receipt = check()
            self.assertIn("Local only (HEAD): 2 changed files", receipt)
            self.assertIn("Running 3 commands: staged whitespace; unstaged whitespace; unittest 2 files", receipt)
            self.assertNotIn("test_other.py", receipt)
            self.assertTrue(receipt.endswith("unittest: ran=1\ncheck-changed: PASS\n"))
            other.write_text(
                "import unittest\nclass Tests(unittest.TestCase):\n"
                "    @unittest.skip('private reason')\n    def test_skip(self): pass\n"
                "    @unittest.expectedFailure\n    def test_known(self): self.fail('private failure')\n"
            )
            mixed = check()
            self.assertIn("unittest: ran=3, skipped=1, expected_failures=1\ncheck-changed: PASS", mixed)
            self.assertNotIn("private", mixed)
            other.write_text("import unittest\nclass Tests(unittest.TestCase):\n"
                             "    def test_bad(self): self.fail('expected diagnostic')\n")
            failed = check(status=1)
            self.assertIn("expected diagnostic", failed)
            self.assertNotIn("unittest: ran=", failed)
            self.assertNotIn("check-changed: PASS", failed)
            self.assertEqual([line for line in failed.splitlines() if line.startswith("+ ")], [plan.splitlines()[-1]])
            self.assertEqual(check(verbose="1", status=1).count(plan.splitlines()[-1]), 1)

    def test_count_receipt_requires_a_terminal_success_report(self):
        footer = b"-" * 70 + b"\r\nRan 14 tests in 0.063s\r\n\r\nOK (skipped=2)\r\n"
        self.assertEqual(check_changed.unittest_counts(b"setup\n" + footer), "unittest: ran=14, skipped=2")
        for incomplete in (footer[1:], footer[:-4], footer + b"other output\n", footer.replace(b"OK", b"FAILED"),
                           footer.replace(b"skipped=2", b"other data"), b"Ran 4 tests in 0.1s\n\nOK\n"):
            self.assertIsNone(check_changed.unittest_counts(incomplete))

    def test_compact_summary_keeps_package_and_full_validation_checks_distinct(self):
        plan = check_changed.checks({"plugin/gateway-core/package.json", "plugin/persistent-v2/src/foo.ts",
                                     "opencode.json"})
        text = check_changed.summary(plan)
        self.assertIn("gateway-core lint; gateway-core test", text)
        self.assertIn("persistent-v2 typecheck; persistent-v2 test", text)
        self.assertIn("make validate; make selftest", text)
        self.assertNotIn(sys.executable, text)

    def test_compact_run_reports_a_command_that_could_not_start(self):
        command = ["missing-program", "quoted path"]
        output = io.StringIO()
        with (patch.object(subprocess, "run", side_effect=FileNotFoundError), redirect_stdout(output),
              self.assertRaises(FileNotFoundError)):
            check_changed.run(command, echo_failure=True)
        self.assertIn("+ " + shlex.join(command), output.getvalue())

    def test_targeted_inventory_catches_moved_calls_before_tests(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run(["git", "--no-pager", "init", "-q"], cwd=repo, check=True, timeout=8)
            scripts = repo / "scripts"
            scripts.mkdir()
            checker = "scripts/check_config_writer_inventory.py"
            shutil.copy(ROOT / checker, scripts)
            (scripts / "config_writer_sink_manifest.json").write_text(json.dumps([{
                "language": "python", "file": "reader.py", "function": "read",
                "kind": "os.open", "destination": "path", "classification": "runtime_or_artifact_exemption",
            }]))
            (scripts / "unrelated.py").write_text("output.write_text('unclassified')\n")
            reader = scripts / "reader.py"
            reader.write_text("def read(path):\n    return os.open(path, os.O_RDONLY)\n")
            (repo / "tests").mkdir()
            (repo / "tests/test_reader.py").touch()
            with patch.object(check_changed, "ROOT", repo):
                plan = check_changed.checks({"scripts/reader.py"})
            gate, = [command for command in plan if checker in command]
            tests, = [cmd for cmd in plan if "scripts/isolated_unittest.py" in cmd]
            self.assertLess(plan.index(gate), plan.index(tests))

            def check():
                return subprocess.run(gate, cwd=repo, capture_output=True, timeout=8, check=False)

            self.assertEqual(check().returncode, 0)
            reader.write_text(reader.read_text().replace("def read(", "def load("))
            failed = check()
            self.assertEqual(failed.returncode, 1)
            problems = json.loads(failed.stdout)["problems"]
            self.assertEqual(len(problems), 2)
            self.assertIn("unmatched global sink", problems[0])
            self.assertIn("stale global sink exemption", problems[1])
            reader.unlink()
            self.assertNotEqual(check().returncode, 0)

    def test_benchmark_edit_runs_its_offline_tests_and_transitive_cli_consumers(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run(["git", "--no-pager", "init", "-q"], cwd=repo, check=True, timeout=8)
            tests = repo / "tests"
            tests.mkdir()
            (tests / "benchmark_usage.py").write_text("LIMIT = 0\n")
            (tests / "benchmark_client.py").write_text("from benchmark_usage import LIMIT\nprint(1 / LIMIT)\n")
            (tests / "test_benchmark_client.py").write_text(
                "import subprocess, sys, unittest\n"
                "class Reader(unittest.TestCase):\n"
                "    def test_client(self):\n"
                "        subprocess.run([sys.executable, 'tests/benchmark_client.py'], check=True, timeout=5)\n"
            )
            changes = {"tests/benchmark_usage.py"}
            with patch.object(check_changed, "ROOT", repo):
                self.assertEqual(check_changed.checks(changes)[0][:2], ["make", "validate"])
                (tests / "test_benchmark_usage.py").write_text(
                    "import unittest, benchmark_usage\n"
                    "class Usage(unittest.TestCase):\n"
                    "    def test_count(self): self.assertIsInstance(benchmark_usage.LIMIT, int)\n"
                )
                plan = check_changed.checks(changes)
            self.assertIn([sys.executable, "-m", "py_compile", *changes], plan)
            command = next(cmd for cmd in plan if "scripts/isolated_unittest.py" in cmd)
            command[1] = str(ROOT / command[1])
            failure = subprocess.run(command, cwd=repo, capture_output=True, timeout=12, check=False)
            self.assertEqual(failure.returncode, 1, failure.stderr)
            self.assertIn(b"ZeroDivisionError", failure.stderr)
            self.assertIn(b"Ran 2 tests", failure.stderr)

    def test_cli_references_match_whole_filenames_in_test_code(self):
        files = {
            Path("scripts/tool.py"): b"",
            Path("tests/benchmark_count.py"): b"",
            Path("tests/test_inventory.py"): b"entries = {'scripts/tool.py': 1}\n",
            Path("tests/test_batch.py"): b"argv = ['python', './tests/benchmark_count.py']\n",
            Path("tests/test_notes.py"): b"# 'tool.py'\nnote = 'see tool.py for details'\n",
            Path("tests/test_other.py"): b"other = ['other/tool.py', 'mytool.py', 'benchmark_count.pyi']\n",
            Path("tests/test_unicode.py"): "other = 'ｔool.py'\n".encode(),
            Path("scripts/test_driver.py"): b"cli = 'tool.py'\n",
        }
        with patch.object(check_changed, "import_sources", return_value=files):
            sources = {"scripts/tool.py", "tests/benchmark_count.py"}
            self.assertEqual(check_changed.importing_tests(sources), (
                {"tests/test_inventory.py", "tests/test_batch.py"}, set(),
            ))
            files[Path("tests/test_batch.py")] = b"argv = ['tests/benchmark_count.py'\n"
            self.assertIsNone(check_changed.importing_tests(sources))

    def test_indirect_cli_checks_require_a_script_launch(self):
        files = {
            Path("scripts/value.py"): b"LIMIT = 1\n",
            Path("scripts/helper.py"): b"from value import LIMIT\n",
            Path("scripts/command.py"): b"import helper\n",
            Path("tests/test_search.py"): (
                b"import subprocess, sys\nSCRIPT = ROOT / 'scripts' / 'command.py'\n"
                b"def run(*args): return subprocess.run([sys.executable, '-B', str(SCRIPT), *args])\n"
            ),
            Path("tests/test_cached.py"): (
                b"import sys\n# from value import LIMIT\nargv = (sys.executable, './scripts/command.py')\n"
            ),
            Path("tests/test_direct.py"): b"names = ['value.py', 'command.py']\n",
            Path("tests/test_inventory.py"): b"names = ['command.py']\n",
            Path("tests/test_module.py"): b"note = 'command.py'\nargv = [sys.executable, '-I', '-m', 'unrelated']\n",
            Path("tests/test_inline.py"): b"note = 'command.py'\nargv = [sys.executable, '-c', code]\n",
            Path("tests/test_comment.py"): b"# 'command.py'\nargv = [sys.executable, 'other_command.py']\n",
            Path("tests/test_other.py"): b"note = 'command.py'\nargv = [sys.executable, 'other.py', note]\n",
            Path("tests/test_path.py"): b"note = 'command.py'\nargv = [sys.executable, str(ROOT / 'other.py')]\n",
            Path("tests/test_opaque.py"): b"note = 'command.py'\nargv = [sys.executable, *args]\n",
        }
        with patch.object(check_changed, "import_sources", return_value=files):
            self.assertEqual(check_changed.importing_tests({"scripts/value.py"}), (
                {"tests/test_direct.py"}, {"tests/test_search.py", "tests/test_cached.py"},
            ))
            files[Path("tests/test_search.py")] = b"argv = [sys.executable, 'scripts/command.py'\n"
            self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))

    def test_indirect_consumers_include_cli_siblings_and_follow_helpers_through_cycles(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run(["git", "--no-pager", "init", "-q"], cwd=repo, check=True, timeout=8)
            (repo / "scripts").mkdir()
            (repo / "tests").mkdir()
            shutil.copy(ROOT / "scripts/isolated_unittest.py", repo / "scripts")
            (repo / "scripts/value.py").write_text("LIMIT = 0\n")
            (repo / "scripts/client.py").write_text(
                "from . import (\n    value as v,\n)\n"
                "def limit():\n    from . import facade\n    return v.LIMIT\n"
            )
            (repo / "scripts/facade.py").write_text("from scripts.client import limit as read\n")
            (repo / "tests/__init__.py").touch()
            (repo / "tests/helper.py").write_text("from scripts import \\\n    facade as api\n")
            (repo / "tests/test_value.py").write_text(
                "import unittest\nfrom scripts import value\n"
                "class Basic(unittest.TestCase):\n    def test_limit(self): self.assertGreaterEqual(value.LIMIT, 0)\n"
            )
            (repo / "tests/test_consumer.py").write_text(
                "import unittest\nfrom .helper import api\n"
                "class Consumer(unittest.TestCase):\n    def test_indirect(self): self.assertEqual(api.read(), 1)\n"
            )
            (repo / "tests/test_client.py").write_text("# CLI smoke test: no Python imports\n")
            (repo / "tests/test_other.py").write_text("import other.client\nfrom unrelated import facade\n")
            (repo / "tests/test_both.py").write_text("from scripts import value,client\n")
            output = io.StringIO()
            with patch.object(check_changed, "ROOT", repo), redirect_stdout(output):
                plan = check_changed.checks({"scripts/value.py"}, explain=True)
                test, = [cmd for cmd in plan if "scripts/isolated_unittest.py" in cmd]
                self.assertEqual(test[2:], [
                    "tests/test_both.py", "tests/test_client.py", "tests/test_consumer.py", "tests/test_value.py",
                ])
                self.assertIn("Additional direct test consumers: 1", output.getvalue())
                self.assertIn("Additional indirect test consumers: 2", output.getvalue())
                self.assertEqual(check_changed.run([p for p in test if p != "tests/test_consumer.py"]), 0)
                self.assertNotEqual(check_changed.run(test), 0)
                self.assertIn("FAIL: test_indirect", output.getvalue())

    def test_incomplete_intermediate_script_scan_requires_full_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run(["git", "--no-pager", "init", "-q"], cwd=repo, check=True, timeout=8)
            (repo / "scripts").mkdir()
            (repo / "tests").mkdir()
            (repo / "scripts/module.py").touch()
            (repo / "tests/test_module.py").touch()
            middle = repo / "scripts/bridge.py"
            with patch.object(check_changed, "ROOT", repo):
                with patch.dict(sys.modules, code_context=None):
                    plan = check_changed.checks({"scripts/module.py"})
                    self.assertEqual([cmd[:2] for cmd in plan], [["make", "validate"]])
                for body in (b"from module import (\n", b"x" * (1024 * 1024 + 1)):
                    middle.write_bytes(body)
                    plan = check_changed.checks({"scripts/module.py"})
                    self.assertEqual([cmd[:2] for cmd in plan], [["make", "validate"]])
                middle.unlink()
                middle.symlink_to("module.py")
                self.assertIsNone(check_changed.importing_tests({"scripts/module.py"}))

    def test_python_identifier_spellings_reach_direct_and_indirect_consumers(self):
        files = {
            Path("scripts/sample.py"): b"VALUE = 3\n",
            Path("scripts/helper.py"): "from . import ｓample as api\n".encode(),
            Path("tests/test_direct.py"): "import ſample\n".encode(),
            Path("tests/test_sample.py"): b"import sample\n",
            Path("tests/test_reuse.py"): "from tests import test_ｓample as suite\n".encode(),
            Path("tests/test_client.py"): "from scripts import ｈelper\n".encode(),
            Path("tests/test_quoted.py"): "note = 'import ſample'\n".encode(),
            Path("tests/test_encoded.py"): b"#!/usr/bin/python\n# coding: unicode_escape\nimport \\x73ample\n",
            Path("tests/test_cr.py"): b"\r# coding: unicode_escape\rimport \\x73ample\r",
        }
        with patch.object(check_changed, "import_sources", return_value=files):
            self.assertEqual(check_changed.importing_tests({"scripts/sample.py"}), (
                {"tests/test_direct.py", "tests/test_encoded.py", "tests/test_cr.py", "tests/test_sample.py"},
                {"tests/test_client.py", "tests/test_reuse.py"},
            ))
            # Search hints must never replace the bytes passed to the parser.
            files[Path("scripts/helper.py")] = "from . import ｓample，other\n".encode()
            self.assertIsNone(check_changed.importing_tests({"scripts/sample.py"}))

    def test_submodule_consumers_depend_on_code_loaded_by_the_package(self):
        files = {
            Path("scripts/value.py"): b"LIMIT = 0\n",
            Path("scripts/pkg/__init__.py"): b"from scripts.value import LIMIT\nRATIO = 1 / LIMIT\n",
            Path("scripts/pkg/client.py"): b"VALUE = 1\n",
            Path("tests/test_qualified.py"): b"from scripts.pkg.client import VALUE\n",
            Path("tests/test_short.py"): b"import pkg.client as api\n",
            Path("tests/test_other.py"): b"import other.pkg.client\n",
        }
        with patch.object(check_changed, "import_sources", return_value=files):
            self.assertEqual(check_changed.importing_tests({"scripts/value.py"}), (
                set(), {"tests/test_qualified.py", "tests/test_short.py"},
            ))

    def test_literal_importlib_consumers_reach_direct_and_indirect_tests(self):
        files = {
            Path("scripts/value.py"): b"LIMIT = 1\n",
            Path("scripts/ｖalue.py"): b"LIMIT = 2\n",
            Path("scripts/client.py"): b"from value import LIMIT\n",
            Path("tests/test_direct.py"): b"import importlib\napi = importlib.import_module('value')\n",
            Path("tests/test_lazy.py"): (
                b"import importlib\ndef read():\n    return importlib.import_module('scripts.client').LIMIT\n"
            ),
            Path("tests/test_other.py"): b"import importlib\napi = importlib.import_module('other.value')\n",
            Path("tests/test_name.py"): "import importlib\napi = importlib.import_module('ｖalue')\n".encode(),
        }
        with patch.object(check_changed, "import_sources", return_value=files):
            self.assertEqual(check_changed.importing_tests({"scripts/value.py"}), (
                {"tests/test_direct.py"}, {"tests/test_lazy.py"},
            ))
            self.assertEqual(check_changed.importing_tests({"scripts/ｖalue.py"}), (
                {"tests/test_name.py"}, set(),
            ))
            files[Path("tests/test_direct.py")] = b"import importlib\napi = importlib.import_module('value'\n"
            self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))

    def test_snapshot_rejects_linked_parents_hardlinks_and_incomplete_reads(self):
        import lean_review

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scripts = root / "scripts"
            scripts.mkdir()
            (scripts / "value.py").write_bytes(b"LIMIT = 1\n")
            (root / "real").mkdir()
            client = root / "real/test_client.py"
            client.write_bytes(b"import value\n")
            tests = root / "tests"
            paths = b"scripts/value.py\0tests/test_client.py\0"
            with (patch.object(check_changed, "ROOT", root), patch.object(check_changed, "git", return_value=paths)):
                tests.symlink_to(root / "real", target_is_directory=True)
                for flag in {0, lean_review.NOFOLLOW_ANY}:
                    with self.subTest(flag=flag), patch.object(lean_review, "NOFOLLOW_ANY", flag):
                        self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))
                tests.unlink()
                tests.mkdir()
                (tests / client.name).hardlink_to(client)
                self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))
                client.unlink()
                self.assertEqual(check_changed.importing_tests({"scripts/value.py"}), ({"tests/test_client.py"}, set()))
                with patch.object(os, "read", return_value=b""):
                    self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))

    @unittest.skipUnless(os.open in os.supports_dir_fd, "requires directory-relative opens")
    def test_snapshot_rejects_a_link_to_the_same_parent_at_open_time(self):
        import lean_review

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            scripts = root / "scripts"
            scripts.mkdir()
            (scripts / "value.py").write_text("LIMIT = 1\n")
            moved = root / "moved"
            real_open = os.open

            def link_then_open(*args, **kwargs):
                if not moved.exists():
                    scripts.rename(moved)
                    scripts.symlink_to(moved, target_is_directory=True)
                return real_open(*args, **kwargs)

            with (
                patch.object(check_changed, "ROOT", root),
                patch.object(check_changed, "git", return_value=b"scripts/value.py\0"),
                patch.object(lean_review, "NOFOLLOW_ANY", 0),
            ):
                self.assertEqual(check_changed.import_sources(), {Path("scripts/value.py"): b"LIMIT = 1\n"})
                with patch.object(os, "open", link_then_open):
                    self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))
                self.assertTrue(scripts.is_symlink())

    def test_nested_consumers_and_parse_fallback_preserve_collection_state(self):
        files = {
            Path("scripts/value.py"): b"LIMIT = 1\n",
            Path("scripts/reader.py"): (
                b"def read(key):\n"
                b"    match key:\n"
                b"        case 'limit':\n"
                b"            from .value import LIMIT\n"
                b"            return LIMIT\n"
            ),
            Path("tests/test_except.py"): b"try: pass\nexcept* ValueError: from scripts.reader import read\n",
            Path("tests/test_else.py"): b"for x in []: pass\nelse: from scripts.reader import read\n",
            Path("tests/test_finally.py"): b"try: pass\nfinally: from scripts.reader import read\n",
        }
        expected = {"tests/test_except.py", "tests/test_else.py", "tests/test_finally.py"}
        original = gc.isenabled()
        try:
            for enabled in (True, False):
                (gc.enable if enabled else gc.disable)()
                with patch.object(check_changed, "import_sources", return_value=files):
                    self.assertEqual(check_changed.importing_tests({"scripts/value.py"}), (set(), expected))
                    self.assertEqual(gc.isenabled(), enabled)
                    with patch.dict(files, {Path("scripts/reader.py"): b"from .value import (\n"}):
                        self.assertIsNone(check_changed.importing_tests({"scripts/value.py"}))
                    self.assertEqual(gc.isenabled(), enabled)
        finally:
            (gc.enable if original else gc.disable)()

    def test_direct_test_consumers_catch_a_failure_the_named_test_misses(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory).resolve()
            subprocess.run(["git", "--no-pager", "init", "-q"], cwd=repo, check=True, timeout=8)
            (repo / "scripts").mkdir()
            (repo / "tests").mkdir()
            (repo / "tests/__init__.py").touch()
            shutil.copy(ROOT / "scripts/isolated_unittest.py", repo / "scripts")
            (repo / "scripts/example.py").write_text("VALUE = 0\nif __name__ == '__main__': raise SystemExit(VALUE)\n")
            (repo / "tests/test_example.py").write_text(
                "import unittest\nfrom scripts import example\n"
                "class Basic(unittest.TestCase):\n    def test_type(self): self.assertIsInstance(example.VALUE, int)\n"
            )
            (repo / "tests/test_client.py").write_text(
                "import unittest\nfrom scripts import example as api\n"
                "class Client(unittest.TestCase):\n    def test_contract(self): self.assertEqual(api.VALUE, 1)\n"
            )
            (repo / "tests/test_workflow.py").write_text(
                "import subprocess, sys, unittest\nfrom pathlib import Path\n"
                "cli = Path('scripts') / 'example.py'\n"
                "class Workflow(unittest.TestCase):\n    def test_exit(self):\n"
                "        result = subprocess.run([sys.executable, cli], timeout=5)\n"
                "        self.assertEqual(result.returncode, 1)\n"
            )
            (repo / "tests/test_lazy.py").write_text("def func():\n    from scripts.example import VALUE\n")
            (repo / "tests/test_noise.py").write_text("# import example\ns = 'from example import VALUE'\n")
            (repo / ".gitignore").write_text("tests/test_ignored.py\n")
            (repo / "tests/test_ignored.py").write_text("import example\n")
            with patch.object(check_changed, "ROOT", repo):
                plan = check_changed.checks({"scripts/example.py"})
                test, = [cmd for cmd in plan if "scripts/isolated_unittest.py" in cmd]
                self.assertEqual(test[2:], [
                    "tests/test_client.py", "tests/test_example.py", "tests/test_lazy.py", "tests/test_workflow.py",
                ])
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(check_changed.run([*test[:2], "tests/test_example.py"]), 0)
                    self.assertNotEqual(check_changed.run(test), 0)
                self.assertIn("test_contract", output.getvalue())
                self.assertIn("FAIL: test_exit", output.getvalue())
                (repo / "tests/test_client.py").write_text("from example import (\n")
                self.assertTrue(any(cmd[:2] == ["make", "validate"]
                                    for cmd in check_changed.checks({"scripts/example.py"})))

    def test_unmerged_index_cannot_pass_without_staging_the_resolution(self):
        status = b"# branch.oid " + b"a" * 40 + b"\0u UU N... 100644 100644 100644 100644 a b c README.md\0"
        with patch.object(check_changed, "git", return_value=status), self.assertRaisesRegex(ValueError, "unmerged"):
            check_changed.changed_files("HEAD")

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

    def test_noisy_unittest_failure_keeps_traceback_and_replayable_full_log(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(tempfile, "tempdir", directory):
            root = Path(directory)
            test = root / "test_noisy.py"
            test.write_text(
                "import unittest\nclass Broken(unittest.TestCase):\n"
                "    def test_a(self): print('expected fixture noise ' * 600, flush=True)\n"
                "    def test_b(self): self.assertEqual({'missing-target'}, set())\n"
                "    def test_c(self): raise ValueError('bad tag')\n"
            )
            output = io.StringIO()
            with redirect_stdout(output):
                status = check_changed.run([sys.executable, "-B", "scripts/isolated_unittest.py",
                                            "discover", "-s", str(root)])
            self.assertEqual(status, 1)
            log, = root.glob("opencode-check-*.log")
            self.assertIn("expected fixture noise", log.read_text())
            self.assertFalse(log.stat().st_mode & 0o077)
            preview = output.getvalue()
            self.assertIn(str(log), preview)
            self.assertNotIn("expected fixture noise", preview)
            self.assertIn("FAIL: test_b", preview)
            self.assertIn("'missing-target'", preview)
            self.assertIn("ERROR: test_c", preview)
            self.assertIn("ValueError: bad tag", preview)
            self.assertIn("FAILED (failures=1, errors=1)", preview)
            self.assertLess(len(preview.encode()), 2400)

    def test_static_check_details_and_incomplete_test_output(self):
        prefix = b"checking\n" * 500
        failure = b"script-reachability-check: FAIL\n- unreachable script: scripts/foo.py\n"
        data = prefix + failure
        self.assertEqual(data[check_changed.failure_offset(data):], failure)
        partial = prefix + b"=" * 70 + b"\nFAIL: test_x\nkilled\n"
        self.assertEqual(check_changed.failure_offset(partial), 0)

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

    def test_local_plan_ignores_inherited_base_and_explains_without_running_checks(self):
        changes = check_changed.Changes("a" * 40, {"opencode.json", "private.env"}, [])
        output = io.StringIO()
        with (patch.object(sys, "argv", ["check_changed.py", "--base", "HEAD", "--plan"]),
              patch.dict(check_changed.os.environ, {"CHECK_BASE": "main"}),
              patch.object(check_changed, "changed_files", return_value=changes) as changed,
              patch.object(check_changed, "run") as run, redirect_stdout(output)):
            self.assertEqual(check_changed.main(), 0)
        changed.assert_called_once_with("HEAD")
        run.assert_not_called()
        self.assertIn("Local only", output.getvalue())
        self.assertIn("build or runtime input: 1", output.getvalue())
        self.assertIn("unmapped or removed path: 1", output.getvalue())
        self.assertIn("+ make selftest", output.getvalue())
        self.assertNotIn("private.env", output.getvalue())

    def test_unmapped_and_plugin_edits_keep_both_validation_lanes(self) -> None:
        plan = check_changed.checks({"scripts/deleted.py", "plugin/gateway-core/src/v2/execution-status.ts"})
        self.assertTrue(any(cmd[:2] == ["make", "validate"] for cmd in plan))
        self.assertIn(["npm", "--prefix", "plugin/gateway-core", "test"], plan)
