#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from config_reader import load_layered_config  # type: ignore
from model_routing_schema import (  # type: ignore
    default_schema,
    resolve_model_settings,
    validate_schema,
)


SECTION = "model_routing"
CONFIG_PATH = Path(
    os.environ.get(
        "OPENCODE_MODEL_ROUTING_PATH", "~/.config/opencode/opencode-model-routing.json"
    )
).expanduser()
LEGACY_ENV_SET = "OPENCODE_MODEL_ROUTING_PATH" in os.environ
_DEFAULT_SCHEMA = default_schema()
_DEFAULT_CATEGORY = str(_DEFAULT_SCHEMA.get("default_category") or "balanced")
_DEFAULT_CATEGORY_SETTINGS = _DEFAULT_SCHEMA.get("categories", {}).get(_DEFAULT_CATEGORY, {})
DEFAULT_STATE = {
    "active_category": _DEFAULT_CATEGORY,
    "system_defaults": {
        "model": _DEFAULT_CATEGORY_SETTINGS.get("model", "openai/gpt-5.6-terra"),
        "temperature": _DEFAULT_CATEGORY_SETTINGS.get("temperature", 0.2),
        "reasoning": _DEFAULT_CATEGORY_SETTINGS.get("reasoning", "medium"),
        "verbosity": _DEFAULT_CATEGORY_SETTINGS.get("verbosity", "medium"),
    },
    "latest_trace": {},
}

ENTRYPOINT_CATEGORY_DEFAULTS = {
    "autopilot": "balanced",
    "delivery": "balanced",
    "start-work": "deep",
    "workflow": "balanced",
}


def print_help() -> int:
    print(
        "usage: /model-routing status [--json] | /model-routing set-category <quick|balanced|deep|critical|visual|writing> | /model-routing resolve [--category <name>] [--override-model <id>] [--override-temperature <value>] [--override-reasoning <value>] [--override-verbosity <value>] [--available-models <csv>] [--json] | /model-routing trace [--json]"
    )
    return 0


def usage() -> int:
    print_help()
    return 2


def _merged_state(raw_state: Any) -> dict[str, Any]:
    state = raw_state if isinstance(raw_state, dict) else {}
    merged = dict(DEFAULT_STATE)
    merged.update(state)
    system_defaults = merged.get("system_defaults")
    if not isinstance(system_defaults, dict):
        merged["system_defaults"] = dict(DEFAULT_STATE["system_defaults"])
    else:
        merged["system_defaults"] = {
            **DEFAULT_STATE["system_defaults"],
            **system_defaults,
        }
    if not isinstance(merged.get("latest_trace"), dict):
        merged["latest_trace"] = {}
    return merged


def _load_json_file(path: Path) -> dict[str, Any] | None:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return loaded if isinstance(loaded, dict) else {}


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    from config_layering import ConfigFileParticipant, edit_layered_config  # type: ignore

    replacement = json.loads(json.dumps(payload))

    def replace(data: dict[str, Any]) -> None:
        data.clear()
        data.update(replacement)

    edit_layered_config(
        lambda _config: None,
        direct_participants=(ConfigFileParticipant(path, replace),),
    )


def load_state_snapshot(
    *, persist_missing: bool = False, config: dict[str, Any] | None = None
) -> tuple[dict[str, Any], dict[str, Any], Path]:
    if config is None:
        config, _ = load_layered_config()

    # The sidecar can change independently of the command's config layers.
    if LEGACY_ENV_SET and CONFIG_PATH.exists():
        loaded = _load_json_file(CONFIG_PATH)
        if loaded is not None:
            return config, _merged_state(loaded), CONFIG_PATH

    if CONFIG_PATH.exists():
        loaded = _load_json_file(CONFIG_PATH)
        if loaded is not None:
            return config, _merged_state(loaded), CONFIG_PATH

    merged = _merged_state(config.get(SECTION))
    if persist_missing:
        _write_json_atomic(CONFIG_PATH, merged)
    return config, merged, CONFIG_PATH


def load_state() -> tuple[dict[str, Any], dict[str, Any], Path]:
    return load_state_snapshot(persist_missing=True)


def save_state(config: dict[str, Any], state: dict[str, Any], write_path: Path) -> None:
    payload = {
        "active_category": state.get("active_category", "balanced"),
        "system_defaults": state.get("system_defaults", {}),
        "latest_trace": state.get("latest_trace", {}),
    }
    if LEGACY_ENV_SET:
        _write_json_atomic(CONFIG_PATH, payload)
        return

    _write_json_atomic(CONFIG_PATH, payload)


def edit_state(mutator) -> tuple[dict[str, Any], Path]:
    from config_layering import ConfigFileParticipant, edit_layered_config  # type: ignore

    seed = _merged_state({})
    state: dict[str, Any] = {}

    def inspect_layered(config: dict[str, Any]) -> None:
        nonlocal seed
        seed = _merged_state(config.get(SECTION))

    def mutate_sidecar(data: dict[str, Any]) -> None:
        nonlocal state
        state = _merged_state(data if data else seed)
        mutator(state)
        data.clear()
        data.update(
            {
                "active_category": state.get("active_category", "balanced"),
                "system_defaults": state.get("system_defaults", {}),
                "latest_trace": state.get("latest_trace", {}),
            }
        )

    result = edit_layered_config(
        inspect_layered,
        direct_participants=(ConfigFileParticipant(CONFIG_PATH, mutate_sidecar),),
    )
    return state, result.files[-1].path


def active_config_path(write_path: Path) -> Path:
    if LEGACY_ENV_SET:
        return CONFIG_PATH
    if CONFIG_PATH.exists():
        return CONFIG_PATH
    return write_path


def parse_value(argv: list[str], flag: str) -> str | None:
    if flag not in argv:
        return None
    idx = argv.index(flag)
    if idx + 1 >= len(argv):
        return None
    return argv[idx + 1]


def parse_available_models(raw: str | None) -> set[str] | None:
    if not raw:
        return None
    parts = {item.strip() for item in raw.split(",") if item.strip()}
    return parts if parts else None


def parse_temperature(raw: str | None) -> float | None:
    if raw is None:
        return None
    return float(raw)


def run_resolve(state: dict[str, Any], argv: list[str]) -> dict[str, Any]:
    schema = default_schema()
    problems = validate_schema(schema)
    if problems:
        return {"result": "FAIL", "problems": problems}

    category = parse_value(argv, "--category") or state.get("active_category")
    available_models = parse_available_models(parse_value(argv, "--available-models"))

    user_overrides: dict[str, Any] = {}
    override_model = parse_value(argv, "--override-model")
    if override_model:
        user_overrides["model"] = override_model
    override_temperature = parse_value(argv, "--override-temperature")
    if override_temperature is not None:
        user_overrides["temperature"] = parse_temperature(override_temperature)
    override_reasoning = parse_value(argv, "--override-reasoning")
    if override_reasoning:
        user_overrides["reasoning"] = override_reasoning
    override_verbosity = parse_value(argv, "--override-verbosity")
    if override_verbosity:
        user_overrides["verbosity"] = override_verbosity

    resolved = resolve_model_settings(
        schema=schema,
        requested_category=str(category) if category else None,
        user_overrides=user_overrides,
        system_defaults=state.get("system_defaults"),
        available_models=available_models,
    )
    return {
        "result": "PASS",
        "active_category": state.get("active_category"),
        "requested_category": category,
        "available_models": sorted(available_models) if available_models else None,
        **resolved,
    }


def resolve_for_entrypoint(
    entrypoint: str,
    *,
    config: dict[str, Any] | None = None,
    requested_category: str | None = None,
    available_models: set[str] | None = None,
    user_overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    _, state, _ = load_state_snapshot(config=config)
    schema = default_schema()
    problems = validate_schema(schema)
    if problems:
        return {
            "result": "FAIL",
            "entrypoint": entrypoint,
            "problems": problems,
        }

    effective_requested_category = requested_category
    requested_category_source = "requested_category"
    if not effective_requested_category:
        entrypoint_default = ENTRYPOINT_CATEGORY_DEFAULTS.get(entrypoint)
        if isinstance(entrypoint_default, str) and entrypoint_default:
            effective_requested_category = entrypoint_default
            requested_category_source = "entrypoint_default"
        else:
            active_category = state.get("active_category")
            effective_requested_category = (
                str(active_category).strip()
                if isinstance(active_category, str)
                else None
            )
            requested_category_source = "active_category"

    resolved = resolve_model_settings(
        schema=schema,
        requested_category=effective_requested_category,
        user_overrides=user_overrides,
        system_defaults=state.get("system_defaults"),
        available_models=available_models,
    )
    return {
        "result": "PASS",
        "entrypoint": entrypoint,
        "active_category": state.get("active_category"),
        "requested_category": effective_requested_category,
        "requested_category_source": requested_category_source,
        **resolved,
    }


def command_status(argv: list[str]) -> int:
    if any(arg not in ("--json",) for arg in argv):
        return usage()
    json_output = "--json" in argv
    _, state, write_path = load_state_snapshot(persist_missing=False)
    schema = default_schema()
    categories = schema.get("categories", {}) if isinstance(schema.get("categories"), dict) else {}
    payload = {
        "active_category": state.get("active_category"),
        "system_defaults": state.get("system_defaults"),
        "has_latest_trace": bool(state.get("latest_trace")),
        "config": str(active_config_path(write_path)),
        "category_models": {name: cfg.get("model") for name, cfg in categories.items() if isinstance(cfg, dict)},
    }
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        print(f"active_category: {payload['active_category']}")
        print(f"system_defaults: {json.dumps(payload['system_defaults'])}")
        print(f"has_latest_trace: {'yes' if payload['has_latest_trace'] else 'no'}")
        print(f"config: {payload['config']}")
        print(f"category_models: {json.dumps(payload['category_models'])}")
    return 0


def command_set_category(argv: list[str]) -> int:
    if len(argv) != 1:
        return usage()
    category = argv[0]
    schema = default_schema()
    categories = schema.get("categories", {})
    if category not in categories:
        return usage()
    state, write_path = edit_state(
        lambda current: current.update({"active_category": category})
    )
    print(f"active_category: {category}")
    print(f"config: {active_config_path(write_path)}")
    return 0


def command_resolve(argv: list[str]) -> int:
    json_output = "--json" in argv
    filtered = [arg for arg in argv if arg != "--json"]
    config, state, write_path = load_state()
    report = run_resolve(state, filtered)
    if report.get("result") != "PASS":
        print(json.dumps(report, indent=2))
        return 1

    resolution_trace = report.get("resolution_trace")
    if isinstance(resolution_trace, dict):
        state, write_path = edit_state(
            lambda current: current.update({"latest_trace": resolution_trace})
        )

    if json_output:
        print(json.dumps(report, indent=2))
        return 0
    settings = report.get("settings", {})
    print(f"category: {report.get('category')}")
    print(f"model: {settings.get('model')}")
    print(f"temperature: {settings.get('temperature')}")
    print(f"reasoning: {settings.get('reasoning')}")
    print(f"verbosity: {settings.get('verbosity')}")
    print(f"trace_steps: {len(report.get('trace', []))}")
    return 0


def command_trace(argv: list[str]) -> int:
    if any(arg not in ("--json",) for arg in argv):
        return usage()
    json_output = "--json" in argv
    _, state, _ = load_state_snapshot(persist_missing=False)
    trace = state.get("latest_trace")
    payload = {
        "result": "PASS",
        "has_trace": isinstance(trace, dict) and bool(trace),
        "trace": trace if isinstance(trace, dict) else {},
    }
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0
    print(f"has_trace: {'yes' if payload['has_trace'] else 'no'}")
    if payload["has_trace"]:
        selected = payload["trace"].get("selected", {})
        print(f"selected_model: {selected.get('model')}")
        print(f"selected_reason: {selected.get('reason')}")
    return 0


def command_doctor(argv: list[str]) -> int:
    if any(arg not in ("--json",) for arg in argv):
        return usage()
    json_output = "--json" in argv
    _, state, write_path = load_state_snapshot(persist_missing=False)
    schema = default_schema()
    problems = validate_schema(schema)
    categories = schema.get("categories", {}) if isinstance(schema.get("categories"), dict) else {}
    payload = {
        "result": "FAIL" if problems else "PASS",
        "active_category": state.get("active_category"),
        "system_defaults": state.get("system_defaults"),
        "has_latest_trace": bool(state.get("latest_trace")),
        "config": str(active_config_path(write_path)),
        "category_models": {name: cfg.get("model") for name, cfg in categories.items() if isinstance(cfg, dict)},
        "problems": problems,
        "warnings": [],
        "quick_fixes": [
            "/model-routing status --json",
            "/model-routing resolve --json",
        ],
    }
    if json_output:
        print(json.dumps(payload, indent=2))
        return 0 if payload["result"] == "PASS" else 1
    print(f"result: {payload['result']}")
    print(f"active_category: {payload['active_category']}")
    print(f"config: {payload['config']}")
    if payload["problems"]:
        print("problems:")
        for problem in payload["problems"]:
            print(f"- {problem}")
    return 0 if payload["result"] == "PASS" else 1


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "status":
        return command_status(argv[1:] if argv else [])
    if argv[0] == "set-category":
        return command_set_category(argv[1:])
    if argv[0] == "resolve":
        return command_resolve(argv[1:])
    if argv[0] == "trace":
        return command_trace(argv[1:])
    if argv[0] == "doctor":
        return command_doctor(argv[1:])
    if argv[0] == "help":
        return print_help()
    return usage()


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"error: {exc}")
        raise SystemExit(1)
