"""Read dated release notes and build the historical v0.4 index."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

RELEASE_NOTES_RE = re.compile(r"release-notes-\d{4}-\d{2}-\d{2}-v(\d+-\d+-\d+)\.md")
MILESTONE_RE = re.compile(r"^v0\.4\.(\d+)-flow-milestones-changelog\.md$")

RELEASES = "https://github.com/dmoliveira/my_opencode/releases"


def _version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in value.split("."))


@dataclass(frozen=True)
class ReleaseNote:
    name: str
    title: str
    published: bool


def release_notes(plan_dir: Path) -> dict[str, ReleaseNote]:
    notes: dict[str, ReleaseNote] = {}
    for path in plan_dir.glob("release-notes-*-v*.md"):
        match = RELEASE_NOTES_RE.fullmatch(path.name)
        if not match:
            continue
        version = match.group(1).replace("-", ".")
        if path.is_symlink() or not path.is_file():
            raise SystemExit(f"Expected a regular release note: {path.name}")
        if version in notes:
            raise SystemExit(f"Multiple release notes for v{version}")
        # A dated draft is not a release. Only its own tag link in the intro counts.
        intro = path.read_text(encoding="utf-8").partition("\n## ")[0]
        published = f"[GitHub release]({RELEASES}/tag/v{version})" in intro
        prefix = f"# v{version} · "
        heading = intro.partition("\n")[0]
        title = heading[len(prefix):].strip() if heading.startswith(prefix) else ""
        if any(char in title for char in "[]|"):
            raise SystemExit(f"Use a plain-text highlight for v{version}")
        if published and not title:
            raise SystemExit(f"Start {path.name} with {prefix}and a short highlight")
        notes[version] = ReleaseNote(path.name, title, published)
    return notes


def published_versions(plan_dir: Path) -> list[str]:
    notes = release_notes(plan_dir)
    return sorted((v for v in notes if notes[v].published), key=_version_key, reverse=True)


def _build_index(milestones: dict[str, str], notes: dict[str, ReleaseNote]) -> str:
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
        if not note or not note.published:
            label = f"[v{version}]({note.name})" if note else f"v{version}"
            summary = f" · {note.title}" if note and note.title else ""
            drafts.append(f"- {label}{summary}{sources}")
            continue
        lines.append(f"| v{version} | [**{note.title}**]({note.name}) · [GitHub]({url}){sources} |")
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

    milestones = {
        f"0.4.{match.group(1)}": path.name
        for path in plan_dir.glob("v0.4.*-flow-milestones-changelog.md")
        if (match := MILESTONE_RE.fullmatch(path.name))
    }
    notes = {v: note for v, note in release_notes(plan_dir).items() if v.startswith("0.4.")}
    content = _build_index(milestones, notes)
    output.write_text(content, encoding="utf-8")
    print(f"updated: {output}")
    print(f"entries (including drafts): {len(milestones.keys() | notes.keys())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
