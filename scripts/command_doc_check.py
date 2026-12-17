"""Check the shortcut lists in the guides against the native profile."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
HANDBOOK = REPO_ROOT / "docs" / "command-handbook.md"
CONFIG = REPO_ROOT / "opencode.json"


def load_known_commands() -> set[str]:
    payload = json.loads(CONFIG.read_text(encoding="utf-8"))
    return set(payload["commands"])


def parse_referenced_heads(text: str) -> set[str]:
    heads: set[str] = set()
    inside_block = False
    pattern = re.compile(r"^/([a-z0-9][a-z0-9\-]*)\b")
    for line in text.splitlines():
        if line.strip().startswith("```"):
            inside_block = not inside_block
            continue
        if not inside_block:
            continue
        match = pattern.match(line.strip())
        if match:
            heads.add(match.group(1))
    return heads


def main() -> int:
    if not HANDBOOK.exists():
        print("command-doc-check: FAIL")
        print("- missing docs/command-handbook.md")
        return 1

    known = load_known_commands()
    handbook = HANDBOOK.read_text(encoding="utf-8")
    index = handbook.partition("\n## Profile shortcuts\n")[2].partition("\n## ")[0]
    shortcut_row = re.compile(r"^\| \[`/([\w-]+)`\]", re.M)
    pages = (REPO_ROOT / "docs/pages/index.html").read_text(encoding="utf-8")
    profile = pages.partition('id="profile-commands"')[2].partition("</section>")[0]
    sources = {
        "handbook": parse_referenced_heads(index),
        "Pages profile group": set(re.findall(r"<code>/([\w-]+)\b", profile)),
    }
    for path in ("README.md", "docs/quickstart.md"):
        sources[path] = set(shortcut_row.findall((REPO_ROOT / path).read_text(encoding="utf-8")))
    problems = []
    for label, commands in sources.items():
        problems.extend(f"unknown command in {label}: /{cmd}" for cmd in sorted(commands - known))
        problems.extend(f"missing command in {label}: /{cmd}" for cmd in sorted(known - commands))
    if problems:
        print("command-doc-check: FAIL")
        for problem in problems:
            print(f"- {problem}")
        return 1

    print("command-doc-check: PASS")
    print(f"references_checked: {sum(map(len, sources.values()))}")
    print(f"commands_covered: {len(known)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
