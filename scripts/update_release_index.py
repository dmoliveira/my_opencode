"""Build the v0.4 release history from local milestones and notes."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

RELEASE_NOTES_RE = re.compile(r"^release-notes-\d{4}-\d{2}-\d{2}-v0-4-(\d+)\.md$")
MILESTONE_RE = re.compile(r"^v0\.4\.(\d+)-flow-milestones-changelog\.md$")

RELEASES = "https://github.com/dmoliveira/my_opencode/releases"


def _version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


def _collect_files(plan_dir: Path) -> tuple[dict[str, str], dict[str, Path]]:
    milestones: dict[str, str] = {}
    notes: dict[str, Path] = {}

    for path in plan_dir.glob("v0.4.*-flow-milestones-changelog.md"):
        match = MILESTONE_RE.match(path.name)
        if not match:
            continue
        patch = match.group(1)
        version = f"0.4.{patch}"
        milestones[version] = path.name

    for path in plan_dir.glob("release-notes-*-v0-4-*.md"):
        match = RELEASE_NOTES_RE.match(path.name)
        if not match:
            continue
        patch = match.group(1)
        version = f"0.4.{patch}"
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"Expected a regular release note: {path.name}")
        if version in notes:
            raise SystemExit(f"Multiple release notes for v{version}")
        notes[version] = path

    return milestones, notes


def _build_index(milestones: dict[str, str], notes: dict[str, Path]) -> str:
    versions = sorted(milestones.keys() | notes.keys(), key=_version_key, reverse=True)
    lines = [
        "# v0.4.x Release Index",
        "",
        (
            f"[Latest release]({RELEASES}/latest) · "
            "[Highlights since v0.1](../../CHANGELOG.md#published-highlights) · "
            "[Unreleased changes](../../CHANGELOG.md#unreleased) · "
            "[Release process](release-milestone-automation-runbook.md)"
        ),
        "",
        "Open a highlight for the changes and checks, or GitHub for the original release.",
        "",
        "| Version | Highlights and sources |",
        "| --- | --- |",
    ]
    drafts = []
    for version in versions:
        milestone = milestones.get(version)
        note = notes.get(version)
        url = f"{RELEASES}/tag/v{version}"
        sources = f" · [Milestones]({milestone})" if milestone else ""
        # A draft may have a date and PRs long before there is a published tag.
        # Require the version's own release link in the intro, without a network call.
        intro = note.read_text(encoding="utf-8").partition("\n## ")[0] if note else ""
        prefix = f"# v{version} · "
        heading = intro.partition("\n")[0]
        title = heading[len(prefix):].strip() if heading.startswith(prefix) else ""
        if any(char in title for char in "[]|"):
            raise SystemExit(f"Use a plain-text highlight for v{version}")
        if not note or f"[GitHub release]({url})" not in intro:
            label = f"[v{version}]({note.name})" if note else f"v{version}"
            summary = f" · {title}" if title else ""
            drafts.append(f"- {label}{summary}{sources}")
            continue
        if not title:
            raise SystemExit(f"Start {note.name} with {prefix}and a short highlight")
        lines.append(f"| v{version} | [**{title}**]({note.name}) · [GitHub]({url}){sources} |")
    if drafts:
        lines.extend(["", "## Unpublished milestones", "", *drafts])
    return "\n".join(lines) + "\n"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Regenerate the v0.4 release index")
    parser.add_argument("--repo-root", type=Path, help="Override repository root for testing")
    return parser.parse_args(argv)


def _resolve_repo_root(override: Path | None) -> Path:
    repo_root = (override or Path(__file__).resolve().parent.parent).resolve()
    plan_dir = (repo_root / "docs" / "plan").resolve()
    if not repo_root.is_dir() or not plan_dir.is_dir() or not plan_dir.is_relative_to(repo_root):
        raise SystemExit("--repo-root must contain a repository-scoped docs/plan directory")
    return repo_root


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo_root = _resolve_repo_root(args.repo_root)
    plan_dir = repo_root / "docs" / "plan"
    output = plan_dir / "v0.4-release-index.md"

    milestones, notes = _collect_files(plan_dir)
    content = _build_index(milestones, notes)
    output.write_text(content, encoding="utf-8")
    print(f"updated: {output}")
    print(f"entries (including drafts): {len(milestones.keys() | notes.keys())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
