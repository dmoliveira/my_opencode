#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
from typing import Any

from config_reader import _load_json_or_jsonc

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_LAYER_PATHS = [
    REPO_ROOT / ".opencode" / "my_opencode.json",
    REPO_ROOT / ".opencode" / "my_opencode.jsonc",
]
BLOCKED_TOP_LEVEL_KEYS = {
    "provider",
    "providers",
    "agents",
    "commands",
    "mcp",
    "model",
    "permissions",
    "plugins",
    "llmDecisionRuntime",
    "kvforge",
    "policy",
    "stack_profile",
    "budget_runtime",
}


def _find_abs_paths(value: Any, trail: tuple[str, ...] = ()) -> list[str]:
    hits: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(key, str):
                hits.extend(_find_abs_paths(child, trail + (key,)))
        return hits
    if isinstance(value, list):
        for idx, child in enumerate(value):
            hits.extend(_find_abs_paths(child, trail + (str(idx),)))
        return hits
    if isinstance(value, str) and value.startswith("/"):
        hits.append(".".join(trail) or "<root>")
    return hits


def main() -> int:
    findings: list[str] = []
    for path in PROJECT_LAYER_PATHS:
        if not path.exists():
            continue
        payload = _load_json_or_jsonc(path)
        blocked = sorted(BLOCKED_TOP_LEVEL_KEYS.intersection(payload.keys()))
        for key in blocked:
            findings.append(f"{path.relative_to(REPO_ROOT)} uses blocked top-level key: {key}")
        for trail in _find_abs_paths(payload):
            findings.append(f"{path.relative_to(REPO_ROOT)} contains absolute-path value at: {trail}")
    if findings:
        print("layered-config-hygiene-check: FAIL")
        for item in findings:
            print(f"- {item}")
        return 1
    print("layered-config-hygiene-check: PASS")
    checked = [str(p.relative_to(REPO_ROOT)) for p in PROJECT_LAYER_PATHS if p.exists()]
    print(f"checked_files: {len(checked)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
