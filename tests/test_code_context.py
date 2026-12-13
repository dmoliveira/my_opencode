import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parents[1] / "scripts/code_context.py"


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
        result = subprocess.run([sys.executable, "-B", str(CLI), *args], cwd=self.root,
                                timeout=8, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        return result.stdout.decode()

    def test_python_definitions_alias_references_and_test_candidates(self):
        self.assertIn("async def parse_item(self, value: int=0)", self.run_cli("outline", "parser.py"))
        output = self.run_cli("symbol", "parse_item")
        self.assertIn("client.ts:1 export async function", output)
        self.assertEqual(output.count("client.ts:1"), 1)
        self.assertIn("test_parser.py:2 test ref", output)
        self.assertNotIn("test_parser.py:3", output)
        self.assertIn("test_parser.py:1 test import", self.run_cli("impact", "parser.py"))
        self.assertNotIn("client.ts", self.run_cli("symbol", "parse_item", "--scope", "parser.py"))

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
