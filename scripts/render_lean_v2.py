#!/usr/bin/env python3
"""Print the native V2 profile using this repository's provider and MCP catalog."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def render() -> dict:
    return json.loads((ROOT / "opencode.json").read_text(encoding="utf-8"))


if __name__ == "__main__":
    print(json.dumps(render(), indent=2, ensure_ascii=False))
