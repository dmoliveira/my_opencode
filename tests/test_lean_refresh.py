import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import lean_refresh as refresh
from lean_refresh import CONFIG, HELPER, PROFILE, SHELL


class RefreshTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(temp).resolve()
        self.home = self.root / "installed"
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.enterContext(patch.object(refresh, "runtime_files", return_value=refresh.runtime_files()))
        self.enterContext(patch.object(tempfile, "tempdir", str(self.root)))
        self.enterContext(patch.object(refresh, "ROOT", self.repo))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.home), "PATH": os.environ["PATH"], "GIT_EDITOR": "true", "GIT_TERMINAL_PROMPT": "0",
        }, clear=True))
        self.active = self.home / CONFIG / "opencode.json"
        self.profile = self.home / PROFILE
        self.desired = json.loads((ROOT / refresh.SOURCES[PROFILE]).read_text())
        old = json.loads(json.dumps(self.desired))
        old["commands"]["check"]["template"] = "old check"
        old["agents"]["reviewer"]["system"] = "old reviewer"
        del old["agents"]["handoff-reader"]
        old["permissions"] = [r for r in old["permissions"] if r["resource"] != "google-agents-cli-*"]
        for target, data in ((PROFILE, json.dumps(old)), (SHELL, "guidance"), (HELPER, "old helper")):
            for path in (self.home / target, self.repo / refresh.SOURCES[target]):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data)
        self.active.symlink_to(self.profile)

        def git(*args):
            return subprocess.check_output(
                ["git", "--no-pager", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                 "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                cwd=self.repo, stdin=subprocess.DEVNULL, timeout=8,
            )

        git("init", "-q", "-b", "main")
        git("add", "--", *refresh.SOURCES.values())
        git("commit", "-qm", "original workflow")
        self.args = ["--base", git("rev-parse", "HEAD").decode().strip()[:12]]
        self.git = git
        (self.repo / refresh.SOURCES[PROFILE]).write_text(json.dumps(self.desired))
        (self.repo / refresh.SOURCES[HELPER]).write_text("new helper")
        self.local = old

    def test_refresh_from_split_profile_uses_workflow_instead_of_catalog(self):
        old_path = self.repo / "profiles/lean-v2.json"
        old_path.parent.mkdir()
        old_path.write_text(json.dumps(self.local))
        current = self.repo / "opencode.json"
        current.write_text('{"provider": {}}')
        self.git("add", "--", "opencode.json", "profiles/lean-v2.json")
        self.git("commit", "-qm", "split V2 profile")
        self.args = ["--base", self.git("rev-parse", "HEAD").decode().strip()]
        current.write_text(json.dumps(self.desired))
        self.assertIn("/check, reviewer, handoff-reader, permissions", self.run_cli("--stage"))
        staged, = self.root.glob("opencode-lean-stage-*")
        self.assertEqual(json.loads((staged / PROFILE).read_text()), {**self.desired, "skills": [refresh.SKILL_SOURCE]})

    def run_cli(self, *extra, status=0):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            self.assertEqual(refresh.main([*self.args, *extra]), status, output.getvalue())
        self.assertNotIn("PRIVATE", output.getvalue())
        return output.getvalue()

    def test_stage_preserves_local_fields_rules_and_links_and_replays_cleanly(self):
        custom = {"action": "skill", "resource": "google-agents-cli-eval", "effect": "allow"}
        self.local["permissions"].append(custom)
        self.local["providers"] = {"PRIVATE": {"settings": {"apiKey": "{env:PRIVATE}"}}}
        self.local["commands"]["PRIVATE"] = {"template": "PRIVATE"}
        self.local["commands"]["check"]["description"] = "PRIVATE"
        self.local["skills"] = ["~/private-skills"]
        self.local["agents"]["reviewer"]["steps"] = 3
        self.profile.write_text(json.dumps(self.local))
        (self.home / SHELL).write_text("PRIVATE guidance")
        original = {path: (self.home / path).read_bytes() for path in refresh.SOURCES}
        self.assertIn("/check, reviewer, handoff-reader, permissions, review helper", self.run_cli())
        self.assertFalse(list(self.root.glob("opencode-lean-stage-*")))
        self.run_cli("--stage")
        staged, = self.root.glob("opencode-lean-stage-*")
        self.assertFalse(staged.stat().st_mode & 0o077)
        self.assertTrue((staged / CONFIG / "opencode.json").samefile(staged / PROFILE))
        self.assertEqual(self.active.readlink(), self.profile)
        for path, data in original.items():
            self.assertEqual((self.home / path).read_bytes(), data)
            self.assertFalse((staged / path).stat().st_mode & 0o077)
        self.assertTrue(os.access(staged / HELPER, os.X_OK))
        self.assertEqual((staged / HELPER).read_text(), "new helper")
        self.assertEqual((staged / SHELL).read_bytes(), original[SHELL])
        candidate = json.loads((staged / PROFILE).read_text())
        self.assertEqual(candidate["providers"], self.local["providers"])
        self.assertEqual(candidate["skills"], [refresh.SKILL_SOURCE, "~/private-skills"])
        self.assertEqual(candidate["permissions"], [*self.desired["permissions"], custom])
        self.assertEqual(candidate["commands"]["PRIVATE"], self.local["commands"]["PRIVATE"])
        self.assertEqual(candidate["commands"]["check"]["description"], "PRIVATE")
        self.assertEqual(candidate["commands"]["check"]["template"], self.desired["commands"]["check"]["template"])
        self.assertEqual(candidate["agents"]["reviewer"]["steps"], 3)
        self.assertEqual(candidate["agents"]["reviewer"]["system"], self.desired["agents"]["reviewer"]["system"])
        self.assertEqual(candidate["agents"]["handoff-reader"], self.desired["agents"]["handoff-reader"])
        with patch.dict(os.environ, HOME=str(staged)):
            self.assertIn("Workflow updates: none", self.run_cli())

    def test_refresh_retains_personal_resources_and_blocks_edited_scores(self):
        self.run_cli("--stage")
        staged, = self.root.glob("opencode-lean-stage-*")
        local = refresh.PACKAGE / "skills/local/SKILL.md"
        (staged / local).parent.mkdir()
        (staged / local).write_text("personal")
        with patch.dict(os.environ, HOME=str(staged)):
            self.run_cli("--stage")
            candidate, = (p for p in self.root.glob("opencode-lean-stage-*") if p != staged)
            self.assertEqual("personal", (candidate / local).read_text())
            self.assertNotIn("skills/local/SKILL.md", json.loads((candidate / refresh.INVENTORY).read_text()))
            score = staged / refresh.PACKAGE / "skills/studio/music/music-composition/lantern.py"
            score.write_text("my arrangement")
            self.assertIn("Manual merge required", self.run_cli("--stage", status=1))
            self.assertEqual("my arrangement", score.read_text())

    def test_refuses_to_stage_over_a_larger_package(self):
        self.run_cli("--stage")
        staged, = self.root.glob("opencode-lean-stage-*")
        manifest = staged / refresh.INVENTORY
        previous = json.loads(manifest.read_text())
        previous["plugin/another-package.py"] = "0" * 64
        manifest.write_text(json.dumps(previous))
        with patch.dict(os.environ, HOME=str(staged)):
            self.assertIn("Manual merge required", self.run_cli("--stage", status=1))
        self.assertEqual([staged], list(self.root.glob("opencode-lean-stage-*")))

    def test_existing_personal_reader_blocks_automatic_addition(self):
        self.local["agents"]["handoff-reader"] = {"system": "PRIVATE"}
        self.profile.write_text(json.dumps(self.local))
        self.assertIn("Manual merge required: handoff-reader", self.run_cli("--stage", status=1))
        self.assertFalse(list(self.root.glob("opencode-lean-stage-*")))
        self.assertEqual(json.loads(self.profile.read_text()), self.local)

    def test_overlapping_edits_block_the_entire_stage(self):
        self.local["commands"]["check"]["template"] = "PRIVATE"
        self.local["permissions"].reverse()
        self.profile.write_text(json.dumps(self.local))
        (self.home / HELPER).write_text("PRIVATE helper")
        text = self.run_cli("--stage", status=1)
        self.assertIn("Manual merge required: /check, permissions, review helper", text)
        self.assertFalse(list(self.root.glob("opencode-lean-stage-*")))

    def test_rejects_ambiguous_or_redirected_inputs_without_exposing_values(self):
        with patch.dict(os.environ, OPENCODE_CONFIG_CONTENT="PRIVATE"):
            self.run_cli("--stage", status=2)
        self.active.unlink()
        self.active.symlink_to("PRIVATE.json")
        self.run_cli("--stage", status=2)
        self.active.unlink()
        self.active.symlink_to(PROFILE.name)
        self.profile.write_text('{"PRIVATE": 1, "PRIVATE": 2}')
        self.assertIn("workflow JSON", self.run_cli("--stage", status=2))
        self.profile.write_text(json.dumps(self.local))
        (self.home / HELPER).unlink()
        (self.home / HELPER).symlink_to(self.profile)
        self.assertIn("global lean V2 layout", self.run_cli("--stage", status=2))
        self.assertFalse(list(self.root.glob("opencode-lean-stage-*")))

    def test_failed_staging_cleans_up_only_its_own_directory(self):
        with patch.object(Path, "symlink_to", side_effect=OSError("PRIVATE")):
            self.assertIn("temporary directory", self.run_cli("--stage", status=2))
        self.assertFalse(list(self.root.glob("opencode-lean-stage-*")))
        self.assertTrue(self.active.samefile(self.profile))


class MusicInstallTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.home)}, clear=True))

    def test_global_install_is_self_contained_and_refuses_replacement(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(0, refresh.main(["--install"]))
            config = json.loads(refresh.installed(self.home)[PROFILE])
            skills = Path(config["skills"][0]).expanduser()
            self.assertEqual({p.parent.name for p in skills.rglob("SKILL.md")},
                             {"music-composition", "music-rendering"})
            for name in ("soundfonts.py", "synth.py", "soundtrack.py"):
                self.assertTrue((skills / "studio/music/music-rendering" / name).is_file())
            self.assertTrue((skills / "studio/music/music-composition/lantern.py").is_file())
            self.assertFalse(any(p.is_symlink() for p in (self.home / refresh.PACKAGE).rglob("*")))
            (self.home / SHELL).write_text("personal")
            self.assertEqual(2, refresh.main(["--install"]))
            self.assertEqual("personal", (self.home / SHELL).read_text())

    def test_activation_failure_rolls_back_without_writing_through_links(self):
        with redirect_stderr(io.StringIO()):
            with patch.object(Path, "symlink_to", side_effect=OSError):
                self.assertEqual(2, refresh.main(["--install"]))
            self.assertEqual([], list(self.home.iterdir()))
            (self.home / ".local").symlink_to(self.home)
            self.assertEqual(2, refresh.main(["--install"]))
            self.assertFalse((self.home / refresh.PACKAGE).exists())
