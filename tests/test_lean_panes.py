import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/lean_panes.sh"
GROUP = "ai-oc-41-42-abcd"


@unittest.skipUnless(shutil.which("tmux"), "requires tmux")
class PaneTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        socket = str(self.root / "s")
        self.cmd = ["tmux", "-S", socket, "-f", "/dev/null"]
        self.env = {"HOME": tmp.name, "TMUX": f"{socket},1,0", "PATH": f"{tmp.name}:{os.environ['PATH']}"}
        self.tmux("new-session", "-ds", GROUP, "env", "cat")
        self.addCleanup(subprocess.run, [*self.cmd, "kill-server"], capture_output=True, timeout=5, check=False)
        stub = self.root / "opencode"
        stub.write_text('#!/bin/sh\necho "$*" >> "$HOME/calls"\ncat "$HOME/active"\n')
        stub.chmod(0o700)

    def tmux(self, *args):
        return subprocess.check_output([*self.cmd, *args], timeout=5, text=True).strip()

    def pane(self, role, sid=None):
        pane = self.tmux("new-window", "-dt", f"={GROUP}:", "-P", "-F", "#{pane_id}", "env", "cat")
        self.tmux("set-option", "-pt", pane, "@oc_task", role)
        if sid:
            self.tmux("set-option", "-pt", pane, "@oc_session", sid)
        return pane

    def report(self, group=GROUP, *, code=0):
        result = subprocess.run(["bash", SCRIPT, group], env=self.env, text=True, timeout=5,
                                capture_output=True, check=False)
        self.assertEqual(result.returncode, code, result.stderr)
        return result.stdout.splitlines()

    def test_only_exact_tagged_panes_and_retained_failure(self):
        pane = self.pane("cli-checks")
        self.assertEqual(self.report(GROUP[:-1], code=1), [])
        self.assertEqual(self.report(GROUP + "*", code=1), [])
        self.assertIn(f"{pane} cli-checks pid=", self.report()[1])
        self.tmux("set-option", "-pt", pane, "remain-on-exit", "on")
        self.tmux("set-hook", "-pt", pane, "pane-died", "wait-for -S done")
        self.tmux("respawn-pane", "-kt", pane, "sh", "-c", "echo PRIVATE; exit 7")
        self.tmux("wait-for", "done")
        self.assertEqual(self.report(), [GROUP, f"{pane} cli-checks exit=7"])
        self.assertFalse((self.root / "calls").exists())

    @unittest.skipUnless(shutil.which("jq") and (shutil.which("timeout") or shutil.which("gtimeout")),
                         "requires jq and GNU timeout")
    def test_one_service_read_and_no_false_idle_on_failure(self):
        first = self.pane("worker-41-parser", "ses_one")
        self.tmux("set-option", "-pt", first, "@oc_task_id", "task_23")
        second = self.pane("worker-42-ui", "ses_two")
        active = self.root / "active"
        active.write_text('{"data":{"ses_one":{"type":"running"},"ses_other":{"type":"running"}}}')
        group, one, two = self.report()
        self.assertEqual(group, GROUP)
        self.assertRegex(one, rf"^{first} worker-41-parser view-pid=\d+ task_23 ses_one running$")
        self.assertRegex(two, rf"^{second} worker-42-ui view-pid=\d+ ses_two not-active$")
        self.assertEqual((self.root / "calls").read_text(), "api get /api/session/active\n")
        active.write_text("PRIVATE")
        self.assertEqual(sum(row.endswith(" unknown") for row in self.report(code=1)), 2)
        self.tmux("set-option", "-pt", second, "@oc_session", "PRIVATE\nses_one")
        self.assertEqual(self.report(code=1), [])
