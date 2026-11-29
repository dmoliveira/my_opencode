from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from concise_mode_runtime import concise_skill_candidates, find_skill_path


def write_skill(path: Path, content: str = "Skill instructions.\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


class ConciseSkillPathTests(unittest.TestCase):
    def test_prefers_project_native_skill_then_shared_project_skill(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "my_opencode"
            native = write_skill(
                root / ".opencode/skills/concise-mode/SKILL.md", "Native rules.\n"
            )
            write_skill(
                root / ".agents/skills/concise-mode/SKILL.md", "Shared rules.\n"
            )

            with patch.dict(os.environ, {"HOME": str(Path(temporary) / "home")}):
                self.assertEqual(find_skill_path(root), str(native))

    def test_finds_project_shared_skill_without_copying_it(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "my_opencode"
            shared = write_skill(root / ".agents/skills/concise-mode/SKILL.md")

            with patch.dict(os.environ, {"HOME": str(Path(temporary) / "home")}):
                self.assertEqual(find_skill_path(root), str(shared))

    def test_follows_project_agents_symlink_to_canonical_skills(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            root = parent / "my_opencode"
            canonical = parent / "agents_md" / ".agents"
            root.mkdir()
            shared = write_skill(canonical / "skills/concise-mode/SKILL.md")
            (root / ".agents").symlink_to(canonical, target_is_directory=True)

            with patch.dict(os.environ, {"HOME": str(parent / "home")}):
                self.assertEqual(
                    find_skill_path(root),
                    str(root / ".agents/skills/concise-mode/SKILL.md"),
                )
                self.assertTrue(shared.is_file())

    def test_finds_canonical_skill_from_sibling_repository_names(self) -> None:
        for source_name in ("agents_md", "agents.md"):
            with (
                self.subTest(source_name=source_name),
                tempfile.TemporaryDirectory() as temporary,
            ):
                parent = Path(temporary)
                root = parent / "my_opencode"
                root.mkdir()
                shared = write_skill(
                    parent / source_name / ".agents/skills/concise-mode/SKILL.md"
                )

                with patch.dict(os.environ, {"HOME": str(parent / "home")}):
                    self.assertEqual(find_skill_path(root), str(shared))

    def test_finds_shared_skill_in_sibling_worktree(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary)
            root = parent / "my_opencode"
            root.mkdir()
            shared = write_skill(
                parent
                / "agents_md-wt-portable"
                / ".agents/skills/concise-mode/SKILL.md"
            )

            with patch.dict(os.environ, {"HOME": str(parent / "home")}):
                self.assertEqual(find_skill_path(root), str(shared))

    def test_does_not_use_legacy_root_skills_path(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "my_opencode"
            legacy = write_skill(root / "skills/concise-mode/SKILL.md")

            with patch.dict(os.environ, {"HOME": str(Path(temporary) / "home")}):
                self.assertNotIn(legacy, concise_skill_candidates(root))
                self.assertIsNone(find_skill_path(root))


if __name__ == "__main__":
    unittest.main()
