#!/usr/bin/env python3
"""Validate that scripts/ Python modules are reachable from active roots."""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
ROOT_FILES = [
    REPO_ROOT / "opencode.json",
    REPO_ROOT / "Makefile",
    REPO_ROOT / "docs" / "quickstart.md",
    REPO_ROOT / ".github" / "workflows" / "ci.yml",
]


def _load_script_names() -> list[str]:
    return sorted(path.name for path in SCRIPTS_DIR.glob("*.py"))


def _script_references(text: str) -> set[str]:
    if ".py" not in text:
        return set()
    return set(re.findall(r"[A-Za-z0-9_-]+\.py", text))


def _operational_roots(script_names: set[str]) -> set[str]:
    roots: set[str] = set()
    for path in ROOT_FILES:
        text = path.read_text(encoding="utf-8", errors="ignore")
        roots.update(_script_references(text) & script_names)
    return roots


def _imports(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()

    targets: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                targets.add(alias.name.partition(".")[0] + ".py")
        elif isinstance(node, ast.ImportFrom) and node.module:
            targets.add(node.module.partition(".")[0] + ".py")
    return targets


def _unreachable(script_names: set[str], roots: set[str]) -> list[str]:
    missing = script_names - roots
    pending = sorted(roots)
    deferred: list[str] = []
    # Follow cheap filename references before parsing reachable modules.
    while missing and (pending or deferred):
        if pending:
            path = SCRIPTS_DIR / pending.pop()
            source = path.read_text(encoding="utf-8", errors="ignore")
            deferred.append(source)
            targets = _script_references(source)
        else:
            source = deferred.pop()
            # Non-ASCII import identifiers can normalize to different spellings.
            # Only skip a parse when no remaining name can occur in an import.
            if source.isascii() and not any(name[:-3] in source for name in missing):
                continue
            targets = _imports(source)
        found = missing & targets
        missing.difference_update(found)
        pending.extend(sorted(found))
    return sorted(missing)


def main() -> int:
    script_names = set(_load_script_names())
    unreachable = _unreachable(script_names, _operational_roots(script_names))
    if unreachable:
        print("script-reachability-check: FAIL")
        for name in unreachable:
            print(f"- unreachable script: scripts/{name}")
        return 1

    print("script-reachability-check: PASS")
    print(f"scripts_checked: {len(script_names)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
