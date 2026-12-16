"""Validate README script paths and the release link against the changelog."""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
README = REPO_ROOT / "README.md"


def main() -> int:
    text = README.read_text(encoding="utf-8")
    pattern = re.compile(r"^- `((?:scripts/|plugin/)[^`]+)`", re.MULTILINE)
    rel_paths = sorted(set(pattern.findall(text)))

    problems: list[str] = []
    for rel in rel_paths:
        if not (REPO_ROOT / rel).exists():
            problems.append(f"missing path referenced in README: {rel}")

    changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    release = re.search(r"^## (v\d+\.\d+\.\d+)(?:\s|$)", changelog, re.MULTILINE)
    if not release:
        problems.append("missing version heading in CHANGELOG.md")
    else:
        version = release.group(1)
        slug = version.replace(".", "-")
        notes = (REPO_ROOT / "docs/plan").glob(f"release-notes-*-{slug}.md")
        if not any(f"[{version}](docs/plan/{note.name})" in text for note in notes if note.is_file()):
            problems.append(f"link {version} in README.md to its notes in docs/plan/")

    if problems:
        print("readme-layout-check: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("readme-layout-check: PASS")
    print(f"paths_checked: {len(rel_paths)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
