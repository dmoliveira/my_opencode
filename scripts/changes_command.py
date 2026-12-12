#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from flow_reason_codes import DIFF_FILE_NOT_FOUND, GIT_DIFF_FAILED  # type: ignore
from git_diff_paths import GitDiffError, git_diff, patch_files


def usage() -> int:
    print(
        "usage: /changes explain [--base <ref>] [--head <ref>] [--since <tag>] [--diff-file <path>] [--json]"
    )
    return 2


def _changed_paths(base: str, head: str) -> list[str]:
    # A narrative only needs filenames. Do not generate a patch or translate
    # newlines in the path bytes, even for a large change to a single file.
    names = git_diff(base, head, paths_only=True)
    return [os.fsdecode(path) for path in names.split(b"\0") if path]


def _classify(paths: list[str]) -> dict[str, bool]:
    return {
        "scripts": any(path.startswith("scripts/") for path in paths),
        "docs": any(path.startswith("docs/") or path == "README.md" for path in paths),
        "tests": any(
            path.startswith("tests/")
            or path.endswith("_test.py")
            or path.endswith("selftest.py")
            for path in paths
        ),
        "config": any(path == "opencode.json" for path in paths),
    }


def _narrative(paths: list[str]) -> dict[str, Any]:
    categories = _classify(paths)
    why: list[str] = []
    risk: list[str] = []
    verify: list[str] = [
        "make validate",
        "make selftest",
        "make install-test",
        "pre-commit run --all-files",
    ]

    if categories["scripts"]:
        why.append("implementation behavior changed in command/runtime scripts")
    if categories["docs"]:
        why.append("operator docs and command references were aligned with behavior")
    if categories["config"]:
        why.append("slash command surface metadata was updated")
    if not why:
        why.append("changes are localized and low-impact")

    if categories["config"]:
        risk.append("command surface changed; verify command-doc parity")
    if categories["scripts"] and not categories["tests"]:
        risk.append("runtime changes without direct test-file edits")
    if not risk:
        risk.append("no high-risk migration signals detected")

    summary = (
        f"Updated {len(paths)} files across "
        f"{', '.join([name for name, enabled in categories.items() if enabled]) or 'general'} scope."
    )
    return {
        "summary": summary,
        "why": why,
        "risk": risk,
        "verify": verify,
        "paths": paths,
        "categories": categories,
    }


def command_explain(args: list[str]) -> int:
    as_json = "--json" in args
    base_ref = "main"
    head_ref = "HEAD"
    since_tag = ""
    diff_file: Path | None = None

    index = 0
    while index < len(args):
        token = args[index]
        if token == "--json":
            index += 1
            continue
        if token == "--base" and index + 1 < len(args):
            base_ref = args[index + 1].strip()
            index += 2
            continue
        if token == "--head" and index + 1 < len(args):
            head_ref = args[index + 1].strip()
            index += 2
            continue
        if token == "--since" and index + 1 < len(args):
            since_tag = args[index + 1].strip()
            index += 2
            continue
        if token == "--diff-file" and index + 1 < len(args):
            diff_file = Path(args[index + 1]).expanduser()
            index += 2
            continue
        return usage()

    if diff_file is not None:
        if not diff_file.is_file():
            payload = {
                "result": "FAIL",
                "reason_code": DIFF_FILE_NOT_FOUND,
                "path": str(diff_file),
            }
            print(json.dumps(payload, indent=2) if as_json else payload["reason_code"])
            return 1
        with diff_file.open(encoding="utf-8", errors="surrogateescape") as stream:
            paths = list(dict.fromkeys(path for path, _ in patch_files(stream)))
    else:
        if since_tag:
            base_ref = since_tag
            head_ref = "HEAD"
        try:
            paths = _changed_paths(base_ref, head_ref)
        except GitDiffError as exc:
            payload = {
                "result": "FAIL",
                "reason_code": GIT_DIFF_FAILED,
                "detail": str(exc),
            }
            print(json.dumps(payload, indent=2) if as_json else payload["reason_code"])
            return 1
    payload = {
        "result": "PASS",
        **_narrative(paths),
        "base": base_ref,
        "head": head_ref,
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(payload["summary"])
        print("why:")
        for line in payload["why"]:
            print(f"- {line}")
        print("risk:")
        for line in payload["risk"]:
            print(f"- {line}")
        print("verify:")
        for line in payload["verify"]:
            print(f"- {line}")
    return 0


def main(argv: list[str]) -> int:
    if not argv:
        return usage()
    command = argv[0]
    rest = argv[1:]
    if command in {"help", "--help", "-h"}:
        return usage()
    if command == "explain":
        return command_explain(rest)
    return usage()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
