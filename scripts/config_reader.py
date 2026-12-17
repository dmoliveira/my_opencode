"""Read layered settings without loading the configuration transaction machinery."""

from __future__ import annotations

import json
import math
import os
import re
from io import StringIO
from pathlib import Path
from typing import Any

MAX_CONFIG_BYTES = 4 * 1024 * 1024
MAX_SAFE_INTEGER = 9_007_199_254_740_991


# Consume escaped pairs and keep even an unterminated string opaque. The
# JSON decoder decides which strings are valid. Possessive repeats keep
# long runs of escapes from backtracking.
_STRING = r'"[^"\\]*+(?:\\.[^"\\]*+)*+"?'


class _CommentSpaces:
    def __getitem__(self, code: int) -> int:
        return code if code in (10, 13) else 32


def _strip_jsonc(content: str) -> str:
    if "//" in content or "/*" in content:
        # Preserve token boundaries and line/column offsets, including CRLF.
        pattern = _STRING + r"|//[^\r\n]*|/\*.*?\*/|/\*"
        out = StringIO()
        start = 0
        for match in re.finditer(pattern, content, re.DOTALL):
            if content[match.start()] == '"':
                continue
            comment = match[0]
            if comment == "/*":
                raise ValueError("Unterminated JSONC block comment")
            out.write(content[start : match.start()])
            if "\r" in comment or "\n" in comment:
                out.write(comment.translate(_CommentSpaces()))
            else:
                out.write(" " * len(comment))
            start = match.end()
        if start:
            out.write(content[start:])
            content = out.getvalue()

    if "," not in content:
        return content

    # Match only commas before a closing delimiter, after masking comments.
    # Keep commas after an opener, comma or colon so invalid JSON still fails.
    out = StringIO()
    start = 0
    for match in re.finditer(_STRING + r"|,(?=\s*[\]}])", content, re.DOTALL):
        i = match.start()
        if content[i] == '"':
            continue
        before = i - 1
        while before >= 0 and content[before].isspace():
            before -= 1
        if before >= 0 and content[before] not in "[{,:":
            out.write(content[start:i])
            start = match.end()
    if not start:
        return content
    out.write(content[start:])
    return out.getvalue()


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
    """Standalone tools own my_opencode.json(c). OpenCode owns opencode.json(c)."""
    cwd = Path.cwd()
    user = Path.home() / ".config" / "opencode"
    return [
        cwd / ".opencode" / "my_opencode.jsonc",
        cwd / ".opencode" / "my_opencode.json",
        user / "my_opencode.jsonc",
        user / "my_opencode.json",
    ]


def resolve_write_path(env_var: str = "OPENCODE_CONFIG_PATH") -> Path:
    env_path = os.environ.get(env_var, "").strip()
    if env_path:
        return Path(env_path).expanduser()

    paths = _candidate_paths()
    return next((path for path in paths if path.exists()), paths[-1])


def load_layered_config(
    env_var: str = "OPENCODE_CONFIG_PATH",
) -> tuple[dict[str, Any], Path]:
    env_path = os.environ.get(env_var, "").strip()
    if env_path:
        path = Path(env_path).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path}")
        return _load_json_or_jsonc(path), path

    merged: dict[str, Any] = {}
    paths = _candidate_paths()
    write_path = paths[-1]  # Default user config when no override exists.
    for path in reversed(paths):
        if path.exists():
            merged = _deep_merge(merged, _load_json_or_jsonc(path))
            # Layers are applied from lowest to highest priority. A second
            # discovery pass could select a file that we never read.
            write_path = path

    return merged, write_path
