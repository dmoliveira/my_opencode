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
        self.assertIn("test_parser.py:2 test ref", output)
        self.assertNotIn("test_parser.py:3", output)
        self.assertIn("test_parser.py:1 test import", self.run_cli("impact", "parser.py"))
        self.assertNotIn("client.ts", self.run_cli("symbol", "parse_item", "--scope", "parser.py"))

    def test_limits_and_repository_boundary(self):
        (self.root / "bad.py").write_text("def parse_item(")
        (self.root / "secrets.py").write_text("def parse_item(PRIVATE): pass")
        (self.root / "other.py").symlink_to("secrets.py")
        result = self.run_cli("symbol", "parse_item", "--max-bytes", "128")
        self.assertLessEqual(len(result.encode()), 128)
        self.assertIn("skipped", result)
        self.assertNotIn("PRIVATE", self.run_cli("symbol", "parse_item"))
        for path in ("bad.py", "other.py", "secrets.py", "../outside.py"):
            self.run_cli("outline", path, success=False)
