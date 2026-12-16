"""Read layered settings without loading the configuration transaction machinery."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

MAX_CONFIG_BYTES = 4 * 1024 * 1024
MAX_SAFE_INTEGER = 9_007_199_254_740_991


def _strip_jsonc(content: str) -> str:
    out: list[str] = []
    i = 0
    in_string = False
    escape = False
    while i < len(content):
        ch = content[i]

        if in_string:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue

        if ch == '"':
            in_string = True
            out.append(ch)
            i += 1
            continue

        if ch == "/" and content.startswith("//", i):
            out.extend((" ", " "))
            i += 2
            while i < len(content) and content[i] not in "\r\n":
                out.append(" ")
                i += 1
            continue

        if ch == "/" and content.startswith("/*", i):
            out.extend((" ", " "))
            i += 2
            while i + 1 < len(content) and not (
                content[i] == "*" and content[i + 1] == "/"
            ):
                out.append(content[i] if content[i] in "\r\n" else " ")
                i += 1
            if i + 1 >= len(content):
                raise ValueError("Unterminated JSONC block comment")
            out.extend((" ", " "))
            i += 2
            continue

        out.append(ch)
        i += 1

    stripped = "".join(out)
    # Remove trailing commas before object/array close.
    result: list[str] = []
    in_string = False
    escape = False
    for i, ch in enumerate(stripped):
        if in_string:
            result.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue

        if ch == '"':
            in_string = True
            result.append(ch)
            continue

        if ch == ",":
            j = i + 1
            while j < len(stripped) and stripped[j].isspace():
                j += 1
            k = i - 1
            while k >= 0 and stripped[k].isspace():
                k -= 1
            if (
                j < len(stripped)
                and stripped[j] in "]}"
                and k >= 0
                and stripped[k] not in "[{,:"
            ):
                continue

        result.append(ch)

    return "".join(result)


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _safe_parse_int(value: str) -> int:
    parsed = int(value)
    if abs(parsed) > MAX_SAFE_INTEGER:
        raise ValueError("Integer exceeds cross-runtime safe range")
    return parsed


def _reject_nonfinite(_value: str) -> None:
    raise ValueError("Non-finite JSON number")


def _validate_json_value(value: Any) -> None:
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INTEGER:
            raise ValueError("Integer exceeds cross-runtime safe range")
        return
    if isinstance(value, float):
        if not math.isfinite(value) or (
            value.is_integer() and abs(value) > MAX_SAFE_INTEGER
        ):
            raise ValueError("Number exceeds cross-runtime safe range")
        return
    if isinstance(value, list):
        for item in value:
            _validate_json_value(item)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON object keys must be strings")
            _validate_json_value(item)
        return
    raise ValueError("Value is not JSON-compatible")


def _parse_config_text(content: str, path: Path) -> dict[str, Any]:
    # Most layers are plain JSON. Only scan for comments and trailing commas
    # on failure, using the same validation hooks for both formats.
    options = dict(
        object_pairs_hook=_reject_duplicate_keys,
        parse_int=_safe_parse_int,
        parse_constant=_reject_nonfinite,
    )
    try:
        parsed = json.loads(content, **options)
    except ValueError:
        stripped = _strip_jsonc(content)
        if stripped == content:
            raise
        parsed = json.loads(stripped, **options)
    _validate_json_value(parsed)
    if not isinstance(parsed, dict):
        raise ValueError(f"Config root must be object: {path}")
    return parsed


def _load_json_or_jsonc(path: Path) -> dict[str, Any]:
    with path.open("rb", buffering=0) as stream:
        size = os.fstat(stream.fileno()).st_size
        if size > MAX_CONFIG_BYTES:
            raise ValueError(f"Config exceeds {MAX_CONFIG_BYTES} bytes: {path}")
        # Read a stable file in one allocation. Check for EOF even after a
        # short read: the file can grow or report zero size despite having data.
        raw = stream.read(max(size, 1))
        if raw and (chunk := stream.read(1)):
            raw = bytearray(raw)
            while chunk:
                raw.extend(chunk)
                if len(raw) > MAX_CONFIG_BYTES:
                    raise ValueError(f"Config exceeds {MAX_CONFIG_BYTES} bytes: {path}")
                chunk = stream.read(min(64 * 1024, MAX_CONFIG_BYTES + 1 - len(raw)))
    return _parse_config_text(raw.decode("utf-8", errors="strict"), path)


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        existing = merged.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merged[key] = _deep_merge(existing, value)
        else:
            merged[key] = value
    return merged


def _candidate_paths() -> list[Path]:
    cwd = Path.cwd()
    home = Path("~").expanduser()
    return [
        cwd / ".opencode" / "my_opencode.jsonc",
        cwd / ".opencode" / "my_opencode.json",
        home / ".config" / "opencode" / "my_opencode.jsonc",
        home / ".config" / "opencode" / "my_opencode.json",
        home / ".config" / "opencode" / "opencode.jsonc",
        home / ".config" / "opencode" / "opencode.json",
    ]


def _base_config_path() -> Path:
    return Path(__file__).resolve().parents[1] / "opencode.json"


def resolve_write_path(env_var: str = "OPENCODE_CONFIG_PATH") -> Path:
    env_path = os.environ.get(env_var, "").strip()
    if env_path:
        return Path(env_path).expanduser()

    for path in _candidate_paths():
        if path.exists():
            return path

    return Path("~/.config/opencode/opencode.json").expanduser()


def load_layered_config(
    env_var: str = "OPENCODE_CONFIG_PATH",
) -> tuple[dict[str, Any], Path]:
    env_path = os.environ.get(env_var, "").strip()
    if env_path:
        path = Path(env_path).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")
        return _load_json_or_jsonc(path), path

    base = _base_config_path()
    if not base.exists():
        raise FileNotFoundError(f"Base config not found: {base}")

    merged = _load_json_or_jsonc(base)
    paths = _candidate_paths()
    write_path = paths[-1]  # Default user config when no override exists.
    for path in reversed(paths):
        if path.exists():
            merged = _deep_merge(merged, _load_json_or_jsonc(path))
            # Layers are applied from lowest to highest priority. A second
            # discovery pass could select a file that we never read.
            write_path = path

    return merged, write_path
