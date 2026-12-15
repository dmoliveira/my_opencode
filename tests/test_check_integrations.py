"""Verify shared report prerequisites without executing a linked checkout."""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_integrations as checks


class IntegrationChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("AGENTS.md", ".agents/skills/example/SKILL.md", "docs/execution-contract.md"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        scripts = self.root / "scripts"
        scripts.mkdir()
        (scripts / "evaluate_efficiency.py").write_text(
            'parser.add_argument("--input", help="see --zero-cost-unknown")\n'
        )
        (scripts / "slash_command_audit.py").write_text(
            'parser.add_argument("--json")  # --profile\n'
        )

    def preflight(self, tools=""):
        output = io.StringIO()
        with (
            patch.object(checks, "ROOT", self.root),
            patch.object(checks, "check_oc", return_value="codememory fixture"),
            patch.dict(os.environ, {"SHARED_TOOLS": str(tools)}),
            redirect_stdout(output),
        ):
            code = checks.main()
        return code, output.getvalue()

    def test_old_tools_are_visible_and_fail_an_explicit_report_check(self):
        code, output = self.preflight()
        self.assertEqual(code, 0)
        self.assertIn("evaluate_efficiency.py --zero-cost-unknown", output)
        self.assertIn("evaluate_efficiency.py --strict-tasks", output)
        self.assertIn("evaluate_efficiency.py --brief", output)
        self.assertIn("evaluate_efficiency.py --by-order", output)
        self.assertIn("slash_command_audit.py --profile", output)
        self.assertIn("agent_bash.py --view ci,", output)
        self.assertIn("agent_bash.py --view ci-brief", output)
        self.assertIn("agent_bash.py --view diff", output)
        self.assertIn("agent_bash.py --from-log", output)
        self.assertIn("agent_bash.py --failure,", output)
        self.assertIn("agent_bash.py --failure-start", output)
        self.assertIn("agent_bash.py --match-file", output)
        self.assertIn("agent_bash.py --match-start", output)
        self.assertIn("agent_bash.py --diff-file", output)
        self.assertIn("agent_bash.py --diff-start", output)
        self.assertIn("agent_bash.py --diff-hunk", output)
        self.assertIn("check_lanes.py --verify", output)
        self.assertIn("check_lanes.py --tips", output)
        self.assertIn("checkout_summary.py roots", output)
        self.assertEqual(self.preflight(self.root)[0], 1)

    def test_task_only_pickup_is_flagged_before_config_access(self):
        binary = self.root / "oc"
        binary.touch()
        help_text = "Usage: codememory pickup [OPTIONS]\n--task --scope --limit-bytes --session-name"
        with (
            patch.object(checks.shutil, "which", return_value=str(binary)),
            patch.dict(os.environ, {"OC_SOURCE": ""}),
            patch.object(checks, "read", side_effect=["codememory fixture", help_text]),
            self.assertRaisesRegex(ValueError, "task/session pickup"),
        ):
            checks.check_oc()

    def test_alternate_checkout_is_inspected_without_loading_code_or_replacing_links(self):
        tools = self.root / "updated tools"
        scripts = tools / "scripts"
        scripts.mkdir(parents=True)
        marker = self.root / "executed"
        (scripts / "evaluate_efficiency.py").write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).touch()\n"
            'parser.add_argument("-i", "--input")\nparser.add_argument("--zero-cost-unknown")\n'
            'parser.add_argument("--compact")\nparser.add_argument("--brief")\nparser.add_argument("--strict-tasks")\n'
            'parser.add_argument("--by-order")\n'
        )
        audit = scripts / "slash_command_audit.py"
        audit.write_text('parser.add_argument("--profile")\nparser.add_argument("--json")\n')
        (scripts / "output_views.py").touch()
        runner = scripts / "agent_bash.py"
        runner.write_text(
            'p.add_argument("--view", choices=["matches", "checks"], help="ci")\n'
            'p.add_argument("--since-log")\np.add_argument("--from-log")\n'
            'p.add_argument("--failure")\n'
            'p.add_argument("--match-file")\np.add_argument("--match-start")\n'
        )
        lanes = scripts / "check_lanes.py"
        lanes.write_text('p.add_argument("--lane")\np.add_argument("--verify")\n')
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("check_lanes.py --tips", output)
        self.assertIn("agent_bash.py --view ci,", output)
        self.assertIn("agent_bash.py --view actions", output)
        self.assertIn("agent_bash.py --view pr", output)
        self.assertIn("agent_bash.py --view unittest", output)
        self.assertIn("agent_bash.py --failure-start", output)
        self.assertNotIn("agent_bash.py --view matches", output)
        runner.write_text(runner.read_text().replace('["matches"', '["ci", "actions", "pr", "unittest", "diff", "matches"')
                          + 'p.add_argument("--failure-start")\n')
        lanes.write_text(lanes.read_text() + 'p.add_argument("--tips", action="store_true")\n')
        self.assertIn("checkout_summary.py roots", self.preflight(tools)[1])
        (scripts / "checkout_summary.py").write_text('p.add_argument("roots", nargs="+")\n')
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("missing report options: agent_bash.py --view ci-brief", output)
        runner.write_text(runner.read_text().replace('["ci"', '["ci-brief", "ci"'))
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("missing report options: agent_bash.py --diff-file, agent_bash.py --diff-start", output)
        runner.write_text(runner.read_text() + 'p.add_argument("--diff-file")\np.add_argument("--diff-start")\n')
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("missing report options: agent_bash.py --diff-hunk", output)
        runner.write_text(runner.read_text() + 'p.add_argument("--diff-hunk")\n')
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("missing report options: checkout_summary.py --remote", output)
        (scripts / "checkout_summary.py").write_text('p.add_argument("roots", nargs="+")\np.add_argument("--remote")\n')
        merge = scripts / "check_merge.py"
        merge.write_text('p.add_argument("root")\np.add_argument("pr")\np.add_argument("merge")\n'
                         'p.add_argument("--digests", help="--preserve")\n')
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("missing report options: check_merge.py --preserve", output)
        merge.write_text(merge.read_text() + 'p.add_argument("--preserve")\n')
        capture = scripts / "capture_digests.py"
        capture.write_text('p.add_argument("--preserve")\np.add_argument("output")\np.add_argument("paths")\n')
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertIn("missing report options: capture_digests.py --root", output)
        capture.write_text(capture.read_text() + 'p.add_argument("--root")\n')
        self.assertEqual(self.preflight(tools)[0], 0)
        self.assertFalse(marker.exists())
        (self.root / "AGENTS.md").unlink()
        self.assertEqual(self.preflight(tools)[0], 1)
        (self.root / "AGENTS.md").touch()
        audit.write_text("PRIVATE SOURCE !")
        code, output = self.preflight(tools)
        self.assertEqual(code, 1)
        self.assertNotIn("PRIVATE", output)
        self.assertIn("slash_command_audit.py --profile", output)
