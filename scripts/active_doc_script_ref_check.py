"""Check local guide links, Pages navigation and active code examples offline."""

from __future__ import annotations

import html
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

REPO_ROOT = Path(__file__).resolve().parents[1]
PAGES = REPO_ROOT / "docs/pages/index.html"
SITE = "https://dmoliveira.github.io/my_opencode/"
MAIN = re.compile(r"^https://github\.com/dmoliveira/my_opencode/(?:blob|tree)/main/")
LINK = re.compile(r'(?:\]\(|(?:href|src)="|^\[[^\]\n]+\]:\s+)([^\s)"]+)', re.M)
FENCE = re.compile(r"^ *```[^\n]*\n.*?^ *``` *$", re.M | re.S)
SOURCE = re.compile(r"(?<![\w/])(?:scripts|plugin)/[\w./-]+\.(?:py|sh|ts|mjs|tsx|md|js|json)\b")


def anchors(text: str) -> set[str]:
    """Named anchors and GitHub-style slugs for the headings used in the guides."""
    result = set(re.findall(r'\b(?:name|id)="([^"\n]+)"', text))
    for title in re.findall(r"^#{1,6} (.+)$", text, re.M):
        title = re.sub(r"\[(.*?)\]\([^)]+\)", r"\1", title)
        slug = re.sub(r"[^\w -]", "", html.unescape(title.lower())).replace(" ", "-")
        result.add(slug)
    return result


def local_target(doc: Path, link: str) -> tuple[Path, str] | None:
    if prefix := MAIN.match(link):
        doc, link = REPO_ROOT / "README.md", link[prefix.end():]
    elif link.startswith(SITE):
        doc, link = PAGES, link[len(SITE):]
    url = urlsplit(link)
    if url.scheme or url.netloc:
        return None
    target = doc.parent / unquote(url.path) if url.path else doc
    return target.resolve(), unquote(url.fragment)


def main() -> int:
    patterns = (
        "*.md", ".github/*.md", "docs/**/*.md", "instructions/*.md", "optional/**/*.md", "skills/**/*.md",
        "artifacts/design/README.md", "demo/**/*.md", "plugin/*/*/README.md",
    )
    docs = [p for pattern in patterns for p in REPO_ROOT.glob(pattern) if not p.is_symlink()]
    missing = []
    sections = {}
    links = []
    for doc in [*docs, PAGES]:
        text = doc.read_text(encoding="utf-8")
        if doc.parent == REPO_ROOT / "docs" or doc.name in {"README.md", "CONTRIBUTING.md"}:
            for source in set(SOURCE.findall(text)):
                if not (REPO_ROOT / source).is_file():
                    missing.append((doc, source))
        prose = FENCE.sub("", text)
        sections[doc] = anchors(prose)
        for link in LINK.findall(prose):
            target = local_target(doc, link)
            if target:
                links.append((doc, link, *target))

    for doc, link, target, fragment in links:
        if not target.is_relative_to(REPO_ROOT) or not target.exists():
            missing.append((doc, link))
        elif fragment and target in sections and fragment not in sections[target]:
            missing.append((doc, link))

    if missing:
        print("active-doc-script-ref-check: FAIL")
        for doc, reference in sorted(missing):
            print(f"- missing {reference} referenced in {doc.relative_to(REPO_ROOT)}")
        return 1

    print("active-doc-script-ref-check: PASS")
    print(f"docs_checked: {len(sections)}, links_checked: {len(links)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
