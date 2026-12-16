#!/usr/bin/env python3

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config_reader import load_layered_config  # type: ignore
from keyword_mode_schema import (  # type: ignore
    KEYWORDS,
    default_state,
    normalize_disabled_keywords,
    resolve_prompt_modes,
)


SECTION = "keyword_modes"


def usage() -> int:
    print(
        "usage: /keyword-mode status [--json] | /keyword-mode detect --prompt <text> [--json] | /keyword-mode apply --prompt <text> [--json] | /keyword-mode enable | /keyword-mode disable | /keyword-mode disable-keyword <keyword> | /keyword-mode enable-keyword <keyword> | /keyword-mode doctor [--json]"
    )
    return 2


def parse_value(argv: list[str], flag: str) -> str | None:
    if flag not in argv:
        return None
    idx = argv.index(flag)
    if idx + 1 >= len(argv):
        return None
    return argv[idx + 1]


def state_from_config(config: dict[str, Any]) -> dict[str, Any]:
    state = config.get(SECTION)
    merged = default_state()
    if isinstance(state, dict):
        merged["enabled"] = bool(state.get("enabled", True))
        merged["disabled_keywords"] = sorted(
            normalize_disabled_keywords(state.get("disabled_keywords"))
        )
        if isinstance(state.get("active_modes"), list):
            merged["active_modes"] = [
                str(item)
                for item in state.get("active_modes", [])
                if isinstance(item, str)
            ]
        effective_flags = state.get("effective_flags")
        if isinstance(effective_flags, dict):
            merged["effective_flags"] = dict(effective_flags)
        if isinstance(state.get("last_prompt"), str):
            merged["last_prompt"] = state.get("last_prompt")
    return merged


def persisted_state(state: dict[str, Any]) -> dict[str, Any]:
    return {
        "enabled": bool(state.get("enabled", True)),
        "disabled_keywords": sorted(
            normalize_disabled_keywords(state.get("disabled_keywords"))
        ),
        "active_modes": state.get("active_modes", []),
        "effective_flags": state.get("effective_flags", {}),
        "last_prompt": state.get("last_prompt"),
    }


def load_state() -> tuple[dict[str, Any], dict[str, Any], Path]:
    config, write_path = load_layered_config()
    return config, state_from_config(config), write_path


def edit_state(mutator) -> tuple[dict[str, Any], Path]:
    from config_layering import edit_layered_config  # type: ignore

    state: dict[str, Any] = {}

    def mutate(config: dict[str, Any]) -> None:
        nonlocal state
        state = state_from_config(config)
        mutator(state)
        config[SECTION] = persisted_state(state)

    result = edit_layered_config(mutate)
    return state, result.files[0].path


def resolve_from_prompt(state: dict[str, Any], prompt: str) -> dict[str, Any]:
    disabled_keywords = normalize_disabled_keywords(state.get("disabled_keywords"))
    report = resolve_prompt_modes(
        prompt,
        enabled=bool(state.get("enabled", True)),
        disabled_keywords=disabled_keywords,
    )
    return {
        "result": "PASS",
        "available_keywords": sorted(KEYWORDS.keys()),
        "global_enabled": bool(state.get("enabled", True)),
        "global_disabled_keywords": sorted(disabled_keywords),
        **report,
    }


def parse_keyword(argv: list[str]) -> str | None:
    if len(argv) != 1:
        return None
    keyword = argv[0].strip().lower()
    if keyword not in KEYWORDS:
        return None
    return keyword


def command_enable(argv: list[str], enabled: bool) -> int:
    if argv:
        return usage()
    _state, write_path = edit_state(lambda state: state.update({"enabled": enabled}))
    print(f"enabled: {'yes' if enabled else 'no'}")
    print(f"config: {write_path}")
    return 0


def command_disable_keyword(argv: list[str], disable: bool) -> int:
    keyword = parse_keyword(argv)
    if not keyword:
        return usage()
    def mutate(state: dict[str, Any]) -> None:
        disabled_keywords = normalize_disabled_keywords(state.get("disabled_keywords"))
        if disable:
            disabled_keywords.add(keyword)
        else:
            disabled_keywords.discard(keyword)
        state["disabled_keywords"] = sorted(disabled_keywords)

    state, write_path = edit_state(mutate)
    print(f"keyword: {keyword}")
    print(f"disabled: {'yes' if disable else 'no'}")
    print(f"disabled_keywords: {','.join(state['disabled_keywords']) or '(none)'}")
    print(f"config: {write_path}")
    return 0


def command_doctor(argv: list[str]) -> int:
    if any(arg not in ("--json",) for arg in argv):
        return usage()
    json_output = "--json" in argv
    _, state, write_path = load_state()
    disabled_keywords = sorted(
        normalize_disabled_keywords(state.get("disabled_keywords"))
    )
    payload = {
        "result": "PASS",
        "enabled": bool(state.get("enabled", True)),
        "disabled_keywords": disabled_keywords,
        "active_modes": state.get("active_modes", []),
        "effective_flags": state.get("effective_flags", {}),
        "available_keywords": sorted(KEYWORDS.keys()),
        "config": str(write_path),
        "warnings": [],
        "problems": [],
        "quick_fixes": [
            "/keyword-mode status",
            "/keyword-mode detect --prompt 'safe-apply deep-analyze review this diff' --json",
        ],
    }
    if not payload["enabled"]:
        payload["warnings"].append("keyword mode detection is globally disabled")
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"result: {payload['result']}")
    print(f"enabled: {'yes' if payload['enabled'] else 'no'}")
    print(f"disabled_keywords: {','.join(disabled_keywords) or '(none)'}")
    print(f"active_modes: {','.join(payload['active_modes']) or '(none)'}")
    print(f"config: {payload['config']}")
    if payload["warnings"]:
        print("warnings:")
        for warning in payload["warnings"]:
            print(f"- {warning}")
    return 0


def command_status(argv: list[str]) -> int:
    if any(arg not in ("--json",) for arg in argv):
        return usage()
    json_output = "--json" in argv
    _, state, write_path = load_state()
    payload = {
        "enabled": bool(state.get("enabled", True)),
        "disabled_keywords": sorted(
            normalize_disabled_keywords(state.get("disabled_keywords"))
        ),
        "active_modes": state.get("active_modes", []),
        "effective_flags": state.get("effective_flags", {}),
        "last_prompt": state.get("last_prompt"),
        "available_keywords": sorted(KEYWORDS.keys()),
        "config": str(write_path),
    }
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        print(f"enabled: {'yes' if payload['enabled'] else 'no'}")
        print(
            f"disabled_keywords: {','.join(payload['disabled_keywords']) or '(none)'}"
        )
        print(f"active_modes: {','.join(payload['active_modes']) or '(none)'}")
        print(f"effective_flags: {json.dumps(payload['effective_flags'])}")
        print(f"last_prompt: {payload['last_prompt'] or '(none)'}")
        print(f"config: {payload['config']}")
    return 0


def command_detect(argv: list[str]) -> int:
    json_output = "--json" in argv
    prompt = parse_value([arg for arg in argv if arg != "--json"], "--prompt")
    if prompt is None:
        return usage()
    _, state, _ = load_state()
    report = resolve_from_prompt(state, prompt)
    if json_output:
        print(json.dumps(report, indent=2))
        return 0
    print(f"matched_keywords: {','.join(report['matched_keywords']) or '(none)'}")
    print(f"request_opt_out: {report['request_opt_out']}")
    print(f"conflicts: {len(report['conflicts'])}")
    print(f"effective_flags: {json.dumps(report['effective_flags'])}")
    return 0


def command_apply(argv: list[str]) -> int:
    json_output = "--json" in argv
    prompt = parse_value([arg for arg in argv if arg != "--json"], "--prompt")
    if prompt is None:
        return usage()
    report: dict[str, Any] = {}

    def mutate(state: dict[str, Any]) -> None:
        nonlocal report
        report = resolve_from_prompt(state, prompt)
        state["active_modes"] = report.get("matched_keywords", [])
        state["effective_flags"] = report.get("effective_flags", {})
        state["last_prompt"] = prompt

    _state, write_path = edit_state(mutate)

    payload = dict(report)
    payload["config"] = str(write_path)
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"active_modes: {','.join(payload['matched_keywords']) or '(none)'}")
    print(f"request_opt_out: {payload['request_opt_out']}")
    print(f"effective_flags: {json.dumps(payload['effective_flags'])}")
    print(f"config: {payload['config']}")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "status":
        return command_status(argv[1:] if argv else [])
    if argv[0] == "detect":
        return command_detect(argv[1:])
    if argv[0] == "apply":
        return command_apply(argv[1:])
    if argv[0] == "enable":
        return command_enable(argv[1:], True)
    if argv[0] == "disable":
        return command_enable(argv[1:], False)
    if argv[0] == "disable-keyword":
        return command_disable_keyword(argv[1:], True)
    if argv[0] == "enable-keyword":
        return command_disable_keyword(argv[1:], False)
    if argv[0] == "doctor":
        return command_doctor(argv[1:])
    if argv[0] == "help":
        return usage()
    return usage()


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"error: {exc}")
        raise SystemExit(1)
