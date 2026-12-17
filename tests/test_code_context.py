import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "scripts/code_context.py"
with patch.object(sys, "path", [str(CLI.parent), *sys.path]):
    import code_context


class CodeContextTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        subprocess.run(["git", "--no-pager", "init", "-q"], cwd=self.root, timeout=8, check=True)
        (self.root / "parser.py").write_text(
            "class Parser:\n    async def parse_item(self, value: int = 0):\n        return value\n"
        )
        (self.root / "test_parser.py").write_text(
            "from parser import parse_item as parse\nparse(3)\n# parse_item\n"
        )
        (self.root / "client.ts").write_text("export async function parse_item() { return 7; }\n")

    def run_cli(self, *args, success=True):
        # Exercise the real argument parser, Git scans and binary stdout without
        # paying for interpreter startup on every input and continuation.
        errors = io.StringIO()
        with (
            io.TextIOWrapper(io.BytesIO(), encoding="utf-8", write_through=True) as output,
            chdir(self.root),
            patch.object(sys, "argv", [str(CLI), *args]),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            status = code_context.main()
            self.assertEqual(status, 0 if success else 1, errors.getvalue())
            return output.buffer.getvalue().decode()

    def run_process(self, *args):
        # Keep a fresh-process success for each mode, plus the --whole failures below.
        result = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                                timeout=8, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.decode()

    def test_python_definitions_alias_references_and_test_candidates(self):
        self.assertIn("async def parse_item(self, value: int=0)", self.run_process("outline", "parser.py"))
        output = self.run_process("symbol", "parse_item")
        self.assertIn("client.ts:1 export async function", output)
        self.assertEqual(output.count("client.ts:1"), 1)
        self.assertIn("test_parser.py:2 test ref", output)
        self.assertNotIn("test_parser.py:3", output)
        self.assertIn("test_parser.py:1 test import", self.run_process("impact", "parser.py"))
        self.assertNotIn("client.ts", self.run_cli("symbol", "parse_item", "--scope", "parser.py"))

    def test_symbol_batch_preserves_shared_lines_import_aliases_and_name_order(self):
        (self.root / "policy.py").write_text(
            "from store import load as read\n"
            "Low = High = 3\n"
            "def apply(): return read(Low), read(High)\n"
            "def local(read): return read(High)\n"
            "def nested():\n"
            "    from other import save as read\n"
            "    return read(Low)\n"
        )
        keys = ("save", "load", "read", "Low", "High", "store")
        args = ("--scope", "policy.py")
        rows = self.run_cli("symbol", *keys, "load", *args).splitlines()
        self.assertEqual(rows[:6], [
            "policy.py:6 import save", "policy.py:1 import load", "policy.py:3 ref read",
            "policy.py:2 binding Low", "policy.py:2 binding High", "policy.py:1 import store",
        ])
        self.assertEqual([r for r in rows if r.endswith("ref load")], ["policy.py:3 ref load"])
        self.assertIn("policy.py:7 ref save", rows)
        self.assertIn("policy.py:4 ref read", rows)
        self.assertEqual(rows[-1], "14/14 results; 0 skipped")
        self.assertEqual(self.run_cli("symbol", *keys, *args, "--limit", "3").splitlines()[:-1], rows[:3])

    def test_symbol_batch_keeps_reference_on_a_different_keys_definition_line(self):
        (self.root / "names.ts").write_text(
            "export const total = price + price;\n"
            "export function price() { return total; }\n"
            "const subtotal = priced;\n"
            "// total price\n"
        )
        self.assertEqual(self.run_cli("symbol", "total", "price", "--scope", "names.ts").splitlines(), [
            "names.ts:1 export const total = price + price;", "names.ts:2 export function price()",
            "names.ts:2 text total", "names.ts:1 text price", "4/4 results; 0 skipped",
        ])
        self.assertEqual(self.run_cli("symbol", *("total",) * 9, success=False), "")
        self.assertEqual(self.run_cli("symbol", "total", "a+b", success=False), "")

    def test_definition_filter_keeps_class_bindings_but_not_locals_or_imports(self):
        (self.root / "policy.py").write_text(
            "from external import MAX\n"
            "if active:\n"
            "    LOW = HIGH = 1\n"
            "def choose():\n"
            "    LOW = MAX\n"
            "    class Policy:\n"
            "        if active:\n"
            "            HIGH: int = MAX\n"
            "    def pick(value=HIGH): return value\n"
            "    return pick(Policy.HIGH)\n"
        )
        rows = self.run_cli("symbol", "HIGH", "LOW", "pick", "MAX", "--definitions").splitlines()
        self.assertEqual(rows, [
            "policy.py:3 binding HIGH", "policy.py:3 binding LOW", "policy.py:9 def pick(value=HIGH)",
            "policy.py:8 binding HIGH", "4/4 results; 0 skipped",
        ])

    def test_definition_filter_counts_and_ranks_declarations_before_the_shared_limit(self):
        (self.root / "bindings.ts").write_text(
            "const ref = price(total);\nexport function price() { return total; }\n"
        )
        (self.root / "schema.go").write_text("type Order struct { value string }\n")
        (self.root / "schema.rs").write_text("pub struct Order { value: String }\n")
        rows = self.run_cli("symbol", "Order", "price", "total", "--definitions", "--limit", "2").splitlines()
        self.assertEqual(rows, [
            "schema.go:1 type Order struct", "bindings.ts:2 export function price()", "2/3 results; 0 skipped",
        ])

    def test_import_aliases_follow_nested_scopes_but_not_other_parameters_or_siblings(self):
        (self.root / "calls.py").write_text(
            "def outer():\n"
            "    from parser import parse_item as parse\n"
            "    def nested(): return parse(1)\n"
            "    def shadow(parse): return parse(2)\n"
            "    def assigned():\n"
            "        parse = str\n"
            "        return parse(3)\n"
            "    return parse(4)\n"
            "def other(parse): return parse(5)\n"
        )
        rows = self.run_cli("symbol", "parse_item", "--scope", "calls.py").splitlines()
        self.assertEqual([line.split()[0] for line in rows[:-1]], ["calls.py:2", "calls.py:3", "calls.py:8"])

    def test_callers_group_direct_calls_by_owner_and_keep_the_first_line(self):
        (self.root / "client.py").write_text(
            "from parser import parse_item as parse\n"
            "parse(0)\n"
            "alias = parse_item\n"
            "class Worker:\n"
            "    async def run(self):\n"
            "        results = (parse(1), parse(2))\n"
            "        def nested(): return self.parse_item(3)\n"
            "        return [parse(x) for x in results], nested\n"
            "def other(parse): return parse(4)\n"
            "def reassigned():\n"
            "    parse = str\n"
            "    return parse(5)\n"
        )
        (self.root / "secrets.py").write_text("parse_item(0)\n")
        (self.root / "bad.py").write_text("parse_item(\n")
        self.assertEqual(self.run_cli("callers", "parse_item").splitlines(), [
            "test_parser.py:2 <module> -> parse_item x1",
            "client.py:2 <module> -> parse_item x1",
            "client.py:6 Worker.run -> parse_item x3",
            "client.py:7 Worker.run.nested -> parse_item x1",
            "4/4 results; 1 skipped",
        ])
        self.assertIn("1/3 results; 0 skipped", self.run_cli(
            "callers", "parse_item", "--scope", "client.py", "--limit", "1"
        ))

    def test_callers_keep_defaults_and_anonymous_bindings_in_the_right_scope(self):
        (self.root / "bindings.py").write_text(
            "from parser import parse_item as p\n"
            "@p()\n"
            "def build(p=p()): return p()\n"
            "def consume():\n"
            "    a = [p() for p in p()]\n"
            "    b = lambda p: p()\n"
            "    return p(), (lambda: p()), (lambda: p())\n"
            "class Handler:\n"
            "    p = str\n"
            "    def run(self): return p()\n"
        )
        self.assertEqual(self.run_cli("callers", "parse_item", "--scope", "bindings.py").splitlines(), [
            "bindings.py:2 <module> -> parse_item x2",
            "bindings.py:5 consume -> parse_item x4",
            "bindings.py:10 Handler.run -> parse_item x1",
            "3/3 results; 0 skipped",
        ])
        rows = self.run_cli("symbol", "parse_item", "--scope", "bindings.py").splitlines()
        self.assertEqual([int(line.split()[0].split(":")[1]) for line in rows[:-1]], [1, 2, 3, 5, 7, 10])

    def test_batched_callers_keep_rare_names_and_separate_import_aliases(self):
        (self.root / "a.py").write_text(
            "from policy import allowed as check, wait_for as wait\n"
            "def first(): return check(1), check(2)\n"
            "def second(): return check(3), wait(4)\n"
            "def third(wait): return check(5), wait(6)\n"
        )
        (self.root / "b.py").write_text("def last(): return client.flush()\n")
        (self.root / "bad.py").write_text("allowed(wait_for(flush(\n")
        keys = ("allowed", "flush", "wait_for")
        rows = self.run_cli("callers", *keys, "allowed").splitlines()
        self.assertEqual(rows[:3], [
            "a.py:2 first -> allowed x2", "b.py:1 last -> flush x1", "a.py:3 second -> wait_for x1",
        ])
        self.assertEqual(rows[-1], "5/5 results; 1 skipped")
        individual = [row for k in keys for row in self.run_cli("callers", k).splitlines()[:-1]]
        self.assertCountEqual(rows[:-1], individual)
        limited = self.run_cli("callers", *keys, "--limit", "3")
        self.assertEqual(limited.splitlines(), [*rows[:3], "3/5 results; 1 skipped"])
        self.assertLessEqual(len(self.run_cli("callers", *keys, "--max-bytes", "128").encode()), 128)
        for invalid in [("allowed", "not.valid"), ("allowed",) * 9]:
            self.assertEqual(self.run_cli("callers", *invalid, success=False), "")

    def test_callers_keep_both_requested_spellings_of_an_alias(self):
        (self.root / "aliases.py").write_text(
            "try:\n    from fast import load as fetch\n"
            "except ImportError:\n    from slow import read as fetch\n"
            "def work(): return fetch()\n"
        )
        rows = self.run_process("callers", "load", "read", "fetch", "--scope", "aliases.py").splitlines()
        self.assertEqual(rows[:-1], [f"aliases.py:5 work -> {key} x1" for key in ("load", "read", "fetch")])

    def test_together_intersects_before_limit_without_joining_distinct_scopes(self):
        (self.root / "flows.py").write_text(
            "from policy import release as undo\n"
            "def process(): reserve()\n"
            "def process(): undo()\n"
            "def outer():\n"
            "    reserve()\n"
            "    def inner(): undo()\n"
            "class Booking:\n"
            "    def cancel(self):\n"
            "        self.reserve()\n"
            "        undo(); undo()\n"
            "def retry(): reserve(); undo()\n"
        )
        args = ("callers", "release", "reserve", "--together")
        self.assertEqual(self.run_cli(*args, "--limit", "1").splitlines(), [
            "flows.py:9 Booking.cancel -> release x2, reserve x1", "1/2 results; 0 skipped",
        ])
        self.assertIn("0/0 results", self.run_cli("callers", "release", "reserve", "confirm", "--together"))
        self.assertEqual(self.run_cli("callers", "reserve", "reserve", "--together", success=False), "")

    def test_impact_disambiguates_relative_imports_and_same_named_modules(self):
        for name in ("pkg", "other"):
            folder = self.root / name
            folder.mkdir()
            (folder / "parser.py").write_text("VALUE = 1\n")
            (folder / "client.py").write_text("from . import parser as local\n")
        (self.root / "consumer.py").write_text("from pkg.parser import VALUE\n")
        (self.root / "unrelated.py").write_text("import other.parser\nparser = None\nprint(parser)\n")
        (self.root / "test_parser.ts").write_text("import { value } from './parser';\n")
        (self.root / "parser_test.py").write_text("assert True\n")
        result = self.run_cli("impact", "pkg/parser.py")
        self.assertIn("pkg/client.py:1 import parser", result)
        self.assertIn("consumer.py:1 import parser", result)
        self.assertIn("parser_test.py:1 test candidate", result)
        for unrelated in ("other/client.py", "unrelated.py", "test_parser.ts"):
            self.assertNotIn(unrelated, result)
        scoped = self.run_cli("impact", "pkg/parser.py", "--scope", "other")
        self.assertIn("1/1 results", scoped)

    def test_impact_follows_submodule_imports_through_package_initializers(self):
        for name in ("pkg", "pkg/views", "other", "other/views"):
            folder = self.root / "src" / name
            folder.mkdir(parents=True)
            (folder / "__init__.py").touch()
            (folder / "theme.py").write_text("COLOR = 1\n")
        (self.root / "client.py").write_text("import other.views, pkg.views.theme as colors\n")
        (self.root / "test_ui.py").write_text("from ｐkg.views.theme import COLOR\n")
        (self.root / "src/pkg/render.py").write_text("from . import views\n")
        (self.root / "src/pkg/views/display.py").write_text("def draw():\n    from \\\n        .theme import COLOR\n")
        (self.root / "src/pkg/views/parent.py").write_text("from ..theme import COLOR\n")
        (self.root / "src/other/views/client.py").write_text("from .theme import COLOR\n")
        (self.root / "unrelated.py").write_text("import views\nimport pkg2.views.theme as pkg\n")
        (self.root / "test_views.py").write_text("# import pkg.views\n")

        views = self.run_cli("impact", "src/pkg/views/__init__.py")
        self.assertEqual(views.splitlines(), [
            "src/pkg/views/__init__.py:1 source", "test_ui.py:1 test import views",
            "test_views.py:1 test candidate", "client.py:1 import views",
            "src/pkg/render.py:1 import views", "src/pkg/views/display.py:2 import views",
            "6/6 results; 0 skipped",
        ])
        package = self.run_cli("impact", "src/pkg/__init__.py", "--scope", "src/pkg/views")
        self.assertIn("src/pkg/views/display.py:2 import pkg", package)
        self.assertIn("src/pkg/views/parent.py:1 import pkg", package)
        self.assertIn("3/3 results; 0 skipped", package)
        self.assertIn("1/1 results", self.run_cli("impact", "src/pkg/views/__init__.py", "--scope", "unrelated.py"))

    def test_impact_keeps_wrapped_imports_and_ignores_unrelated_broken_scripts(self):
        (self.root / "pkg").mkdir()
        (self.root / "pkg/item.py").touch()
        (self.root / "aliases.py").write_text("import sys,pkg.item\\\n as module\n")
        (self.root / "list.py").write_text("from pkg import (ｉtem,)\n")
        (self.root / "unfinished.py").write_text("path = 'pkg/item.py'\ndef unfinished(\n")
        self.assertEqual(self.run_cli("impact", "pkg/item.py").splitlines(), [
            "pkg/item.py:1 source", "aliases.py:1 import item", "list.py:1 import item",
            "3/3 results; 0 skipped",
        ])

    def test_impact_follows_literal_importlib_loads_without_running_them(self):
        (self.root / "pkg").mkdir()
        (self.root / "pkg/__init__.py").touch()
        (self.root / "pkg/item.py").write_text("raise RuntimeError('do not execute')\n")
        (self.root / "client.py").write_text(
            "import importlib\n"
            "def load():\n"
            "    return importlib.reload(importlib.import_module(\n"
            "        'pkg.item'))\n"
        )
        (self.root / "noise.py").write_text(
            "import importlib\n"
            "name = 'pkg.item'\n"
            "importlib.import_module(name)\n"
            "other.import_module('pkg.item')\n"
            "importlib.import_module('other.item')\n"
            "# importlib.import_module('pkg.item')\n"
        )
        for target, key in (("pkg/item.py", "item"), ("pkg/__init__.py", "pkg")):
            self.assertEqual(self.run_cli("impact", target).splitlines(), [
                f"{target}:1 source", f"client.py:3 import {key}", "2/2 results; 0 skipped",
            ])

    def test_limit_keeps_late_definitions_and_counts_matches_without_repeating_declarations(self):
        (self.root / "a.ts").write_text("// setting\n" + "use(setting);\n" * 250)
        (self.root / "z.py").write_text("setting: int = 42\n")
        result = self.run_cli("symbol", "setting", "--limit", "1")
        self.assertIn("z.py:1 binding setting", result)
        self.assertIn("1/251 results", result)
        (self.root / "worker.go").write_text("func (w *Worker) Run() error { return nil }\n")
        self.assertIn("func (w *Worker) Run()", self.run_cli("outline", "worker.go"))

    def test_nested_outline_includes_return_types_and_skips_strings(self):
        (self.root / "typed.py").write_text(
            "'def fake(): pass'\n"
            "try:\n    pass\nexcept Exception:\n"
            "    def real() -> list[int]: return []\n"
        )
        outline = self.run_cli("outline", "typed.py")
        self.assertNotIn("fake", outline)
        self.assertIn("typed.py:5 def real() -> list[int]", outline)

    def test_show_disambiguates_qualified_names_and_reads_only_the_decorated_definition(self):
        (self.root / "logic.py").write_text(
            "raise RuntimeError('must never import this file')\n"
            "class First:\n    def parse(self): return 'other'\n"
            "class Second:\n    @staticmethod\n    async def parse(x):\n"
            "        def nested(): return x\n        return nested()\n"
            "    def unrelated(self): return 'private'\n"
        )
        self.run_cli("show", "logic.py", "parse", success=False)
        shown = self.run_cli("show", "logic.py", "Second.parse")
        self.assertIn("logic.py:5-8 Second.parse", shown)
        self.assertIn("5:     @staticmethod", shown)
        self.assertIn("8:         return nested()", shown)
        for outside in ("private", "other", "RuntimeError"):
            self.assertNotIn(outside, shown)
        nested = self.run_cli("show", "logic.py", "Second.parse.nested")
        self.assertIn("logic.py:7-7", nested)
        self.assertNotIn("return nested()", nested)
        self.assertIn("First.parse", self.run_cli("show", "logic.py", "parse", "--line", "3"))
        self.run_cli("show", "logic.py", "Second.parse", "--line", "9", success=False)

    def test_resolve_matches_show_across_files_and_preserves_the_shared_budget(self):
        (self.root / "steps.py").write_bytes(
            b"raise RuntimeError('never execute')\r\n"
            b"@cache\r\ndef first():\r\n    def nested(): return 1\r\n    return nested()\r\n"
            b"def outside(): pass\r\n"
        )
        names = ["first", "Parser.parse_item", "parse_item"]
        known = ["steps.py", "first", "--also", "parser.py", "Parser.parse_item"]
        for options in [[], ["--limit", "2"], ["--max-bytes", "256"]]:
            result = self.run_cli("resolve", *names, *options)
            self.assertEqual(result, self.run_cli("show", *known, *options))
            self.assertTrue(result.startswith("steps.py:2-5 first\n2: @cache\n"))
            self.assertIn("parser.py:2-3 Parser.parse_item", result)
            self.assertNotIn("outside", result)
        self.assertEqual(self.run_process("resolve", "first.nested"),
                         "steps.py:4-4 first.nested\n4:     def nested(): return 1\n")

    def test_resolve_continuation_never_selects_another_definition_or_outside_line(self):
        self.assertIn("[more: --line 3]", self.run_cli("resolve", "parse_item", "--limit", "1"))
        self.assertEqual(self.run_cli("resolve", "parse_item", "--line", "3"),
                         "parser.py:2-3 Parser.parse_item\n3:         return value\n")
        for line in ("1", "4"):
            self.assertEqual(self.run_cli("resolve", "parse_item", "--line", line, success=False), "")
        module = self.root / "other"
        module.mkdir()
        (module / "alt.py").write_text("def parse_item(): return 4\n")
        self.assertEqual(self.run_cli("resolve", "parse_item", "--line", "3", success=False), "")
        self.assertIn("return 4", self.run_cli("resolve", "parse_item", "--scope", "other"))
        self.assertIn("return value", self.run_cli("resolve", "Parser.parse_item"))

    def test_resolve_rejects_incomplete_scans_and_invalid_batches_before_printing(self):
        (self.root / "secrets.py").write_text("def parse_item(): pass\n")
        (self.root / ".gitignore").write_text("ignored.py\n")
        (self.root / "ignored.py").write_text("def parse_item(): pass\n")
        self.assertIn("return value", self.run_cli("resolve", "parse_item"))
        for extra in [("missing",), ("foo..bar",), ("--scope", ".."), ("Parser", "--line", "2"),
                      ("Parser", "--limit", "1"), ("Parser", "--max-bytes", "255"), ("Parser",) * 8]:
            with self.subTest(extra=extra):
                self.assertEqual(self.run_cli("resolve", "parse_item", *extra, success=False), "")
        last = self.root / "z.py"
        for data in [b"def parse_item(", b"\0", b"\xff", b" " * (1024 * 1024 + 1)]:
            last.write_bytes(data)
            self.assertEqual(self.run_cli("resolve", "parse_item", success=False), "")
        last.unlink()
        last.symlink_to("parser.py")
        self.assertEqual(self.run_cli("resolve", "parse_item", success=False), "")
        self.assertIn("return value", self.run_cli("resolve", "parse_item", "--scope", "parser.py"))

    def test_resolve_accounts_for_python_identifier_normalization_before_declaring_a_name_unique(self):
        (self.root / "alt.py").write_text("def ｐarse_item(): return 1\n")
        for name in ("parse_item", "ｐarse_item"):
            self.assertEqual(self.run_cli("resolve", name, success=False), "")
            self.assertIn("return 1", self.run_cli("resolve", name, "--scope", "alt.py"))

    def test_python_search_matches_normalized_names_without_rewriting_source_or_other_languages(self):
        (self.root / "alias.py").write_text(
            "from ｐarser import ｐarse_item as run\n"
            "def ｒead(value='ｐreserve'):\n    return run(value)\n"
        )
        self.assertIn("alias.py:1 import parser", self.run_cli("impact", "parser.py"))
        self.assertIn("alias.py:2 def read(value='ｐreserve')", self.run_cli("symbol", "read", "--definitions"))
        self.assertIn("alias.py:3 ref parse_item", self.run_cli("symbol", "parse_item"))
        for name in ("parse_item", "ｐarse_item"):
            self.assertIn("alias.py:3 read -> parse_item x1", self.run_cli("callers", name))
        self.assertEqual(self.run_cli("callers", "parse_item", "ｐarse_item", "--together", success=False), "")
        literal = self.run_cli("symbol", "ｐarse_item")
        self.assertIn("alias.py:1 import", literal)
        self.assertNotIn("client.ts:", literal)

    def test_show_can_continue_after_a_long_unicode_line_without_leaving_the_body(self):
        (self.root / "wide.py").write_text(
            "def wide():\n    value = '" + "🍒" * 2000 + "'\n    return value\noutside = 99\n"
        )
        first = self.run_cli("show", "wide.py", "wide", "--limit", "1")
        self.assertIn("more: --line 2", first)
        second = self.run_cli("show", "wide.py", "wide", "--line", "2", "--max-bytes", "128")
        self.assertLessEqual(len(second.encode()), 128)
        self.assertIn("line clipped; more: --line 3", second)
        last = self.run_cli("show", "wide.py", "wide", "--line", "3")
        self.assertIn("3:     return value", last)
        self.assertNotIn("outside", last)
        self.assertNotIn("more:", last)

    def test_show_batch_shares_space_across_files_and_deduplicates_in_request_order(self):
        (self.root / "logic.py").write_text(
            "def tiny(): return 42\n"
            "def unrelated(): return 'PRIVATE'\n"
            "class Example:\n    @staticmethod\n    def big():\n"
            + "".join(f"        # step {i}\n" for i in range(32))
            + "        return 7\n"
        )
        (self.root / "other.py").write_text("def tiny(): return 99\n")
        args = ["show", "logic.py", "Example.big", "tiny", "--also", "other.py", "tiny", "--also", "logic.py", "big"]
        result = self.run_cli(*args)
        self.assertEqual(result.count("def big("), 1)
        self.assertNotIn("PRIVATE", result)
        self.assertLess(result.index("return 7"), result.index("return 42"))
        self.assertLess(result.index("return 42"), result.index("return 99"))
        # The first definition needs more than its equal share of either limit.
        self.assertEqual(self.run_cli(*args, "--limit", "37", "--max-bytes", str(len(result.encode()))), result)
        clipped = self.run_cli(*args, "--limit", "4")
        self.assertIn("5:     def big():\n[more: --line 6]", clipped)
        self.assertIn("return 42", clipped)
        self.assertIn("return 99", clipped)
        self.assertNotIn("step 0", clipped)

    def test_whole_keeps_complete_mixed_blocks_and_rejects_a_short_budget_atomically(self):
        doc = "## Queue\n\n12: queued\n### State\n" + "東京" * 12 + "\n"
        (self.root / "jobs.md").write_bytes(("# Jobs\n" + doc + "\n## Other\nPRIVATE\n").replace("\n", "\r\n").encode())
        args = ("show", "parser.py", "parse_item", "Parser.parse_item", "--also", "jobs.md", "Queue", "--whole")
        expected = ("parser.py:2-3 Parser.parse_item\n    async def parse_item(self, value: int = 0):\n"
                    "        return value\njobs.md:2-6 Queue\n" + doc)
        size = len(expected.encode())
        self.assertEqual(self.run_process(*args, "--limit", "7", "--max-bytes", str(size)), expected)
        for flag, cap, need in (("--limit", 6, "7 lines"), ("--max-bytes", size - 1, f"{size} bytes")):
            with self.subTest(flag=flag):
                result = subprocess.run([sys.executable, "-B", str(CLI), *args, flag, str(cap)],
                                        cwd=self.root, capture_output=True, timeout=8, check=False)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stdout, b"")
                self.assertIn(need, result.stderr.decode())
                self.assertNotIn(b"queued", result.stderr)

    def test_whole_disambiguates_without_losing_a_heading_or_decorator(self):
        (self.root / "jobs.md").write_text("# Run\nOLD\n# Run\ncurrent\n## Gates\npassed\n")
        self.assertEqual(self.run_cli("show", "jobs.md", "Run", "--line", "6", "--whole"),
                         "jobs.md:3-6 Run\n# Run\ncurrent\n## Gates\npassed\n")
        self.assertEqual(self.run_cli("show", "jobs.md", "Run", "--whole", success=False), "")
        body = "@guard\nasync def locked():\n    return 'ok'\n"
        (self.root / "worker.py").write_text(body + "PRIVATE = True\n")
        expected = "worker.py:1-3 locked\n" + body
        for args in (("show", "worker.py", "locked"), ("resolve", "locked")):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli(*args, "--whole", "--line", "3"), expected)
                self.assertEqual(self.run_cli(*args, "--whole", "--limit", "2", success=False), "")
                self.assertEqual(self.run_cli(*args, "--whole", "--line", "4", success=False), "")

    def test_show_batch_keeps_each_start_and_independent_continuations_under_byte_pressure(self):
        (self.root / "wide.py").write_text(
            "def first():\n    x = '" + "🍒" * 3000 + "'\n    return x\n"
            "def second():\n" + "    # more\n" * 80 + "    return True\n"
        )
        output = self.run_cli("show", "wide.py", "first", "second", "--max-bytes", "256")
        self.assertLessEqual(len(output.encode()), 256)
        self.assertIn("1: def first():\n[more: --line 2]", output)
        self.assertIn("4: def second():", output)
        self.assertEqual(output.count("[more:"), 2)
        continuation = output.strip().rsplit("--line ", 1)[1].rstrip("]")
        tail = self.run_cli("show", "wide.py", "second", "--line", continuation)
        self.assertTrue(tail.splitlines()[1].startswith(f"{continuation}:"))
        self.assertIn("return True", tail)

    def test_show_batch_rejects_invalid_selections_before_emitting_any_source(self):
        (self.root / "extra.py").write_text("def a(): pass\ndef a(): pass\n")
        (self.root / "link.py").symlink_to("parser.py")
        args = ["show", "parser.py", "Parser.parse_item"]
        for extra in (
            ["missing"], ["--also", "extra.py", "a"], ["--also", "link.py", "parse_item"],
            ["--also", "../outside.py", "parse_item"], ["Parser", "--line", "2"],
            ["Parser", "--max-bytes", "255"], ["Parser", "--limit", "1"], ["Parser"] * 8,
        ):
            with self.subTest(extra=extra):
                self.assertEqual(self.run_cli(*args, *extra, success=False), "")

    def test_markdown_outline_and_show_respect_fence_lengths_and_nested_levels(self):
        (self.root / "Guide.MD").write_bytes((
            "\ufeff# Guide\r\n## Cache C# ###\r\nRead this.\r\n"
            "````md\r\n## Fake\r\n```\r\n# Still fenced\r\n````\r\n"
            "   ### Details\r\n  ~~~sh\r\n## Comment\r\n~~~~\r\n"
            "<!--\r\n## Hidden\r\n-->\r\n    # indented\r\n##not a heading\r\n"
            "\r\n## Outside\r\nnot requested\r\n"
        ).encode())
        self.assertEqual(self.run_cli("outline", "Guide.MD").splitlines(), [
            "Guide.MD:1 # Guide", "Guide.MD:2 ## Cache C#", "Guide.MD:9 ### Details",
            "Guide.MD:19 ## Outside", "4/4 results; 0 skipped",
        ])
        body = self.run_cli("show", "Guide.MD", "Cache C#")
        self.assertTrue(body.startswith("Guide.MD:2-17 Cache C#\n2: ## Cache C# ###\n"))
        self.assertIn("9:    ### Details", body)
        self.assertIn("17: ##not a heading", body)
        self.assertNotIn("not requested", body)
        self.assertNotIn("Guide.MD", self.run_cli("symbol", "Guide"))

    def test_markdown_batch_and_duplicate_titles_share_the_code_budget_and_boundaries(self):
        guide = self.root / "plan.md"
        guide.write_text(
            "# Start\n## Setup\nalpha\n## Next\n" + "more details\n" * 30
            + "# Finish\n## Setup\nβeta\n"
        )
        self.assertEqual(self.run_cli("show", guide.name, "Setup", success=False), "")
        self.assertIn("37: βeta", self.run_cli("show", guide.name, "Setup", "--line", "36"))
        parts = self.run_cli("show", guide.name, "Next", "Next", "--also", "parser.py", "Parser.parse_item",
                             "--max-bytes", "320")
        self.assertLessEqual(len(parts.encode()), 320)
        self.assertEqual(parts.count("plan.md:4-34 Next"), 1)
        self.assertIn("[more: --line ", parts)
        self.assertIn("parser.py:2-3 Parser.parse_item", parts)
        self.assertNotIn("# Finish", parts)
        self.assertEqual(self.run_cli("show", "parser.py", "Parser", "--also", guide.name, "Missing",
                                      success=False), "")
        (self.root / "secrets.md").write_text("# Keys\nPRIVATE")
        (self.root / "link.md").symlink_to(guide)
        (self.root / "binary.md").write_bytes(b"# Keys\n\0PRIVATE")
        for path in ("secrets.md", "link.md", "binary.md"):
            self.assertEqual(self.run_cli("outline", path, success=False), "")
            self.assertEqual(self.run_cli("show", path, "Keys", success=False), "")
        self.assertEqual(self.run_cli("impact", guide.name, success=False), "")

    def test_markdown_metadata_and_nested_duplicate_heading(self):
        (self.root / "notes.md").write_text(
            "---\n# internal\nlayout: manual\n---\n# Setup\n## Setup\ninner\n## Later\noutside\n"
        )
        self.assertNotIn("internal", self.run_cli("outline", "notes.md"))
        self.assertEqual(self.run_cli("show", "notes.md", "Setup", "--line", "6").splitlines(), [
            "notes.md:6-7 Setup", "6: ## Setup", "7: inner",
        ])

    def test_focus_groups_literals_by_owner_without_repeating_or_crossing_neighbors(self):
        (self.root / "worker.py").write_text(
            "class Jobs:\n    secret = 'outside'\n    @label('ship.*')\n    async def send(self):\n"
            "        check('ship.*', 'fast')\n        audit()\n        return 'fast'\n"
            "    def unrelated(self): return 'outside'\n"
        )
        (self.root / "guide.md").write_bytes(
            b"# Ship\r\n## Queue\r\n```md\r\n## Example\r\n```\r\nship.*\r\n## Else\r\noutside\r\n"
        )
        result = self.run_cli("focus", "worker.py", "fast", "ship.*", "--also", "guide.md", "ship.*",
                              "--also", "worker.py", "fast", "--context", "3")
        self.assertEqual(result.splitlines(), [
            "worker.py: 3 matching lines", "@ 3 Jobs.send", "3:     @label('ship.*')",
            "4-     async def send(self):", "5:         check('ship.*', 'fast')", "6-         audit()",
            "7:         return 'fast'", "guide.md: 1 matching line", "@ 2 Queue", "3- ```md",
            "4- ## Example", "5- ```", "6: ship.*",
        ])
        self.assertEqual(self.run_cli("focus", "worker.py", "SHIP.*"), "worker.py: 0 matching lines\n")

    def test_focus_owner_counts_span_nested_scopes_and_resume_only_at_first_hits(self):
        (self.root / "jobs.py").write_text(
            "import audit\nclass Jobs:\n    @tag('audit')\n    def send(self):\n"
            "        audit('mark', 'mark')\n        def inner():\n            audit('inside')\n"
            "        mark('outside')\n    audit('class')\naudit('module')\n"
        )
        (self.root / "guide.md").write_text(
            "audit\n## Queue\naudit\n```md\n## Example\n```\nmark\n## Queue\naudit\n"
        )
        excerpts = self.run_cli("focus", "jobs.py", "guide.md", "-e", "audit", "--context", "0")
        self.assertIn("@ 1 <module>\n1: import audit", excerpts)
        self.assertIn("@ 1 <preamble>\n1: audit", excerpts)
        args = ("focus", "jobs.py", "guide.md", "-e", "audit", "-e", "mark", "--owners")
        self.assertEqual(self.run_cli(*args).splitlines(), [
            "jobs.py: 4 owners, 7 matching lines", "1: x2 @ 1 <module>", "3: x3 @ 3 Jobs.send",
            "7: x1 @ 6 Jobs.send.inner", "9: x1 @ 2 Jobs", "guide.md: 3 owners, 4 matching lines",
            "1: x1 @ 1 <preamble>", "3: x2 @ 2 Queue", "9: x1 @ 8 Queue",
        ])
        first = self.run_cli(*args, "--limit", "4")
        self.assertIn("3: x3 @ 3 Jobs.send\n[more: --line 7]", first)
        self.assertIn("3: x2 @ 2 Queue\n[more: --line 9]", first)
        self.assertEqual(self.run_cli(*args, "--resume", "7", "9").splitlines(), [
            "jobs.py: 2 owners, 2 matching lines", "7: x1 @ 6 Jobs.send.inner", "9: x1 @ 2 Jobs",
            "guide.md: 1 owner, 1 matching line", "9: x1 @ 8 Queue",
        ])
        self.assertEqual(self.run_cli(*args, "--resume", "8", "0", success=False), "")
        self.assertEqual(self.run_cli(*args, "--context", "0", success=False), "")

    def test_focus_owner_budget_preserves_counts_and_does_not_copy_matching_source(self):
        (self.root / "queue.py").write_text(
            "def publish():\n" + "    enqueue('payload')\n" * 250
            + "def pause():\n    enqueue('payload')\ndef resume():\n    enqueue('payload')\n"
        )
        args = ("focus", "queue.py", "enqueue", "--owners", "--max-bytes", "128")
        first = self.run_cli(*args, "--limit", "1")
        self.assertIn("3 owners, 252 matching lines\n2: x250 @ 1 publish\n[more: --line 253]", first)
        self.assertLessEqual(len(first.encode()), 128)
        self.assertNotIn("payload", first)
        self.assertEqual(self.run_cli(*args, "--line", "253").splitlines()[1:],
                         ["253: x1 @ 252 pause", "255: x1 @ 254 resume"])
        self.assertEqual(self.run_cli("focus", "queue.py", "missing", "--owners"),
                         "queue.py: 0 owners, 0 matching lines\n")

    def test_focus_paginates_by_hit_with_context_and_gives_each_file_a_share(self):
        (self.root / "queue.py").write_text(
            "def run():\n    if ready():\n        send()\n    log()\n    send()\n    send()\n"
        )
        output = self.run_cli("focus", "queue.py", "send()", "--also", "parser.py", "return",
                              "--limit", "2", "--max-bytes", "256")
        self.assertLessEqual(len(output.encode()), 256)
        self.assertIn("3:         send()\n4-     log()\n[more: --line 5]", output)
        self.assertIn("3:         return value", output)
        second = self.run_cli("focus", "queue.py", "send()", "--line", "5", "--context", "2")
        self.assertIn("4-     log()\n5:     send()\n6:     send()\n", second)
        self.assertNotIn("3: ", second)
        self.assertNotIn("7-", second)
        self.assertNotIn("more:", second)
        self.assertNotIn("log()", self.run_cli("focus", "queue.py", "send()", "--context", "0"))

    def test_focus_prefers_complete_hits_and_resumes_at_the_first_unshown_match(self):
        (self.root / "worker.py").write_text(
            "def update():\n" + "".join(f"    # {'苗' * 16}\n    set_limit({i})\n" for i in range(5))
        )
        args = ("focus", "worker.py", "set_limit")
        first = self.run_cli(*args, "--max-bytes", "128")
        self.assertLessEqual(len(first.encode()), 128)
        self.assertEqual(first.splitlines(), [
            "worker.py: 5 matching lines", "@ 1 update", "3:     set_limit(0)", "5:     set_limit(1)",
            "7:     set_limit(2)", "[more: --line 9]",
        ])
        last = self.run_cli(*args, "--line", "9", "--max-bytes", "128")
        self.assertIn("9:     set_limit(3)\n11:     set_limit(4)\n", last)
        self.assertNotIn("more:", last)
        fixed = self.run_cli(*args, "--context", "1", "--max-bytes", "220")
        self.assertIn("苗", fixed)
        self.assertIn("[more: --line 5]", fixed)
        self.assertEqual(self.run_cli(*args), self.run_cli(*args, "--context", "1"))

    def test_focus_reclaims_optional_context_across_files_without_changing_the_hit_limit(self):
        (self.root / "worker.py").write_text(
            "def update():\n" + "".join(f"    # {'x' * 40}\n    set_limit({i})\n" for i in range(5))
        )
        (self.root / "policy.md").write_text("# Policy\nset_limit(9)\n" + "y" * 100 + "\n")
        args = ("focus", "worker.py", "policy.md", "-e", "set_limit")
        tight = self.run_cli(*args, "--max-bytes", "256")
        self.assertEqual(tight, self.run_cli(*args, "--context", "0", "--max-bytes", "256"))
        self.assertNotIn("more:", tight)
        self.assertEqual(tight.count("set_limit("), 6)
        self.assertIn("@ 1 Policy\n2: set_limit(9)", tight)
        roomier = self.run_cli(*args, "--max-bytes", "364")
        self.assertIn("3- yyyyy", roomier)
        self.assertNotIn("xxxxx", roomier)
        self.assertNotIn("more:", roomier)
        limited = self.run_cli(*args, "--max-bytes", "256", "--limit", "4")
        self.assertEqual(limited.count("set_limit("), 4)
        self.assertIn("7:     set_limit(2)\n[more: --line 9]", limited)
        self.assertIn("2: set_limit(9)", limited)

    def test_focus_keeps_a_short_last_hit_when_it_costs_less_than_a_continuation(self):
        name = "very-long-notes-about-service-health-checks.md"
        (self.root / name).write_text("# API\n" + "a" * 67 + "\nX\nX\n")
        for budget in (128, 140):
            output = self.run_cli("focus", name, "X", "--max-bytes", str(budget))
            self.assertLessEqual(len(output.encode()), budget)
            self.assertIn("@ 1 API\n", output)
            self.assertTrue(output.endswith("3: X\n4: X\n"))
        self.assertIn("2- aaaaa", output)

    def test_focus_reuses_spare_bytes_even_when_another_page_is_needed(self):
        (self.root / "logs.md").write_text(
            "# Jobs\n" + "".join(f"job {i}: process the next item\n" for i in range(8))
        )
        (self.root / "api.py").write_text("def run():\n    # " + "x" * 60 + "\n    job(1)\n    job(2)\n")
        args = ("focus", "logs.md", "api.py", "-e", "job", "--max-bytes", "256")
        first = self.run_cli(*args)
        self.assertLessEqual(len(first.encode()), 256)
        self.assertIn("5: job 3: process the next item\n[more: --line 6]\napi.py:", first)
        self.assertIn("@ 1 run\n3:     job(1)\n4:     job(2)\n", first)
        last = self.run_cli(*args, "--resume", "6", "0")
        self.assertIn("6: job 4: process the next item\n", last)
        self.assertNotIn("more:", last)
        self.assertNotIn("api.py", last)

    def test_focus_keeps_a_clipped_owner_without_displacing_later_hits(self):
        (self.root / "queue.md").write_text("# Rate limits\nX = 7\n" + "z" * 128 + "\n")
        (self.root / "guide.md").write_text(
            "# Jobs\n" + "".join(f"X{i}: {'y' * 15}\n" for i in range(1, 9))
        )
        solo = self.run_cli("focus", "queue.md", "X", "--max-bytes", "128")
        self.assertIn("@ 1 Rate limits\n2: X = 7\n[excerpt clipped]", solo)
        batch = self.run_cli("focus", "queue.md", "guide.md", "-e", "X", "--max-bytes", "256")
        self.assertLessEqual(len(batch.encode()), 256)
        self.assertIn("2: X = 7\n[excerpt clipped]\nguide.md:", batch)
        self.assertIn("7: X6: " + "y" * 15 + "\n[more: --line 8]", batch)

    def test_focus_shared_literal_handles_flags_and_files_with_no_matches(self):
        (self.root / "cli.py").write_text("def run():\n    return '--force'\n")
        (self.root / "guide.md").write_text("# CLI\nUse --force carefully.\n")
        direct = self.run_cli("focus", "cli.py", "guide.md", "parser.py", "--literal=--force")
        self.assertIn("@ 1 run", direct)
        self.assertIn("Use --force carefully.", direct)
        self.assertIn("parser.py: 0 matching lines", direct)
        self.assertEqual(self.run_cli("focus", "cli.py", "guide.md", "-e", "force"),
                         self.run_cli("focus", "cli.py", "force", "--also", "guide.md", "force"))
        self.assertIn("1: def run():", self.run_cli("focus", "cli.py", "-e", "def", "-e", "force"))
        self.assertEqual(self.run_cli("focus", "cli.py", "guide.md", *(["-e", "x"] * 5), success=False), "")
        self.assertEqual(self.run_cli("focus", "cli.py", "missing.py", "-e", "force", success=False), "")

    def test_focus_resumes_multiple_files_in_order_without_repeating_matches(self):
        (self.root / "jobs.py").write_text(
            "def ship():\n    mark('first')\n    mark('second')\n    mark('last')\n"
        )
        (self.root / "notes.md").write_text(
            "# Queue\nmark('start')\n\n## Archives\nsaved\nmark('end')\n"
        )
        args = ("focus", "jobs.py", "parser.py", "notes.md", "-e", "mark(", "-e", "return", "--limit", "3")
        first = self.run_cli(*args)
        self.assertIn("2:     mark('first')\n[more: --line 3]", first)
        self.assertIn("parser.py: 1 matching line", first)
        self.assertIn("[more: --line 6]", first)
        last = self.run_cli(*args, "--resume", "3", "0", "6")
        self.assertEqual(last, self.run_cli("focus", "jobs.py", "mark(", "--line", "3")
                         + self.run_cli("focus", "notes.md", "mark(", "--line", "6"))
        self.assertNotIn("first", last)
        self.assertNotIn("start", last)
        self.assertIn("3:     mark('second')\n4:     mark('last')", last)
        self.assertIn("@ 4 Archives\n5- saved\n6: mark('end')", last)

    def test_focus_resume_groups_terms_and_skips_finished_source_reads(self):
        (self.root / "jobs.py").write_text("def run():\n    check()\n    retry()\n")
        (self.root / "done.py").write_text("def invalid(")
        args = ("focus", "jobs.py", "check", "--also", "done.py", "check", "--also", "jobs.py", "retry")
        resumed = self.run_cli(*args, "--resume", "3", "0", "--limit", "1", "--max-bytes", "128")
        self.assertIn("@ 1 run\n3:     retry()", resumed)
        self.assertNotIn("check()", resumed)
        self.assertNotIn("done.py", resumed)
        self.assertEqual(self.run_cli(*args, "--resume", "3", "1", success=False), "")

    def test_focus_resume_rejects_inconsistent_or_stale_positions_before_printing(self):
        (self.root / "plans.md").write_text("# Start\nreturn early\nlater\nreturn late\n")
        args = ("focus", "parser.py", "plans.md", "-e", "return", "--resume")
        for positions in (("3",), ("3", "2", "0"), ("-1", "2"), ("0", "0"), ("3", "2", "--line", "3"),
                          ("3", "1"), ("3", "3"), ("4", "3"), ("3", "50000")):
            with self.subTest(positions=positions):
                self.assertEqual(self.run_cli(*args, *positions, success=False), "")
        self.assertEqual(self.run_cli("focus", "parser.py", "return", "--line", "1"),
                         self.run_cli("focus", "parser.py", "return", "--resume", "3"))

    def test_focus_preserves_a_late_unicode_anchor_and_continues_past_a_clipped_result(self):
        (self.root / "wide.md").write_text("# A\n" + "苗" * 400 + "目标\nnote\n目标 again\n")
        result = self.run_process("focus", "wide.md", "目标", "--max-bytes", "128")
        self.assertLessEqual(len(result.encode()), 128)
        self.assertIn("2: ...目标\n[excerpt clipped]\n[more: --line 4]", result)
        (self.root / "wide.md").write_text("# B\n" + "苗" * 400 + "\nprice: 77\n")
        result = self.run_cli("focus", "wide.md", "77", "--max-bytes", "128")
        self.assertIn("3: price: 77\n[excerpt clipped]", result)
        self.assertNotIn("more:", result)

    def test_focus_keeps_a_late_qualifier_only_when_the_suffix_fits(self):
        (self.root / "queue.py").write_text(
            "ok = " + "active and " * 35 + "队列.refresh(item)\n"
            + "send(" + "item, " * 55 + 'label = "refresh")\n'
            + "ok = " + "valid and " * 42 + 'notes.refresh("' + "a" * 120 + '")\n'
        )
        args = ("focus", "queue.py", "refresh", "--limit", "1", "--max-bytes", "128")
        self.assertIn("...队列.refresh(item)\n[excerpt clipped]\n[more: --line 2]", self.run_cli(*args))
        second = self.run_cli(*args, "--resume", "2")
        self.assertIn('...label = "refresh")\n[excerpt clipped]\n[more: --line 3]', second)
        last = self.run_cli(*args, "--resume", "3")
        self.assertIn('3: ...refresh("aaaa', last)
        self.assertEqual(len(last.encode()), 128)
        self.assertIn("1: ...refresh(item)", self.run_cli(*args, "--context", "0"))

    def test_focus_rejects_an_ineligible_batch_before_printing_text(self):
        (self.root / "secrets.md").write_text("# Private\nreturn\n")
        (self.root / "broken.py").write_text("def return(")
        (self.root / "alias.py").symlink_to("parser.py")
        for args in (["--also", "secrets.md", "return"], ["--also", "broken.py", "return"],
                     ["--also", "alias.py", "return"], ["--also", "../parser.py", "return"],
                     ["--also", "client.ts", "return"], ["--also", "test_parser.py", "parse", "--line", "2"],
                     ["--context", "9"], ["--context", "-1"], ["\n"], ["return"] * 8):
            with self.subTest(args=args):
                self.assertEqual(self.run_cli("focus", "parser.py", "return", *args, success=False), "")

    def test_limits_and_repository_boundary(self):
        (self.root / "bad.py").write_text("def parse_item(")
        (self.root / "secrets.py").write_text("def parse_item(PRIVATE): pass")
        (self.root / "other.py").symlink_to("secrets.py")
        result = self.run_cli("symbol", "parse_item", "--max-bytes", "128")
        self.assertLessEqual(len(result.encode()), 128)
        self.assertIn("skipped", result)
        self.assertNotIn("PRIVATE", self.run_cli("symbol", "parse_item"))
        (self.root / ".gitignore").write_text("ignored.py\n")
        (self.root / "ignored.py").write_text("def parse_item(): pass\n")
        for path in ("bad.py", "other.py", "secrets.py", "../outside.py", "ignored.py"):
            self.run_cli("outline", path, success=False)
            self.run_cli("show", path, "parse_item", success=False)
