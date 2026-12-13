"""Shared symbol fallback, importable without loading the LSP client."""

import re
from functools import lru_cache

JS_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})


@lru_cache(maxsize=32)
def symbol_patterns(suffix: str) -> tuple[re.Pattern[str], ...]:
    if suffix == ".py":
        return (
            re.compile(r"^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
            re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
        )
    if suffix in JS_SUFFIXES:
        return (
            re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
            re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
            re.compile(r"^\s*(?:export\s+)?(?:default\s+)?(?:class|interface|type)\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
        )
    if suffix == ".go":
        return (
            re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\("),
            re.compile(r"^\s*type\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
        )
    if suffix == ".rs":
        return (
            re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_][A-Za-z0-9_]*)\s*\("),
            re.compile(r"^\s*(?:pub\s+)?(?:struct|enum|trait|type)\s+([A-Za-z_][A-Za-z0-9_]*)\b"),
        )
    return ()
