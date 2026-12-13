#!/usr/bin/env python3
"""Find definitions, references and test candidates without an index or server."""
from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from pathlib import Path

from lean_review import GENERATED, SENSITIVE, names
from lsp_command import _symbol_patterns

FILE_LIMIT = 1024 * 1024
SCAN_LIMIT = 16 * FILE_LIMIT
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def source(path: Path) -> str:
    metadata = path.lstat()
    if (path.is_absolute() or ".." in path.parts or path.resolve() != Path.cwd() / path
            or not path.is_file() or metadata.st_nlink != 1 or metadata.st_size > FILE_LIMIT):
        raise ValueError("unsupported file")
    with path.open("rb") as stream:
        data = stream.read(FILE_LIMIT + 1)
    if len(data) > FILE_LIMIT or b"\0" in data:
        raise ValueError("unsupported file")
    return data.decode("utf-8")


def definitions(path: Path, text: str, tree: ast.Module | None):
    if tree is not None:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                yield node.name, node.lineno, "class " + node.name
            elif isinstance(node, FUNCTIONS):
                prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
                yield node.name, node.lineno, f"{prefix}def {node.name}({ast.unparse(node.args)})"
        return
    patterns = _symbol_patterns(path.suffix)
    for number, line in enumerate(text.splitlines(), 1):
        for pattern in patterns:
            if match := pattern.search(line):
                yield match[1], number, line.split("{", 1)[0].strip()
                break


def references(text: str, tree: ast.Module | None, name: str):
    if tree is None:
        pattern = re.compile(rf"\b{re.escape(name)}\b")
        for i, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                yield i, "text"
        return
    aliases = {name}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[-1] == name:
            yield node.lineno, "import"
        if isinstance(node, ast.alias) and node.name.split(".")[-1] == name:
            yield node.lineno, "import"
            if node.asname:
                aliases.add(node.asname)
    for node in ast.walk(tree):
        if ((isinstance(node, ast.Name) and node.id in aliases and isinstance(node.ctx, ast.Load))
                or (isinstance(node, ast.Attribute) and node.attr == name)):
            yield node.lineno, "ref"


def scan(mode: str, query: str, scope: Path) -> tuple[list[str], int, bool]:
    # Stay inside the caller's Git subtree and ignore worktree-external inputs.
    if scope.is_absolute() or ".." in scope.parts:
        raise ValueError("expected a relative scope")
    candidates = sorted({Path(p) for p in names("ls-files", "-z", "--cached", "--others",
                                                "--exclude-standard", "--", ".")
                         if not SENSITIVE.search(p) and not GENERATED.search(p)
                         and "node_modules" not in Path(p).parts and _symbol_patterns(Path(p).suffix)})
    target = Path(query) if mode != "symbol" else None
    if target is not None and target not in candidates:
        raise ValueError("expected an eligible Git source path relative to the working directory")
    if target is None and not query.isidentifier():
        raise ValueError("expected an identifier")
    key = target.stem if target else query
    hits = []
    skipped = scanned = 0
    capped = False
    paths = [target] if target else []
    if mode != "outline":
        paths.extend(p for p in candidates if p != target and p.is_relative_to(scope))
    for index, path in enumerate(paths):
        if index >= 1200 or scanned >= SCAN_LIMIT:
            capped = True
            break
        try:
            text = source(path)
            scanned += len(text.encode())
            nearby = mode == "impact" and path.stem in (f"test_{key}", f"{key}_test", f"{key}.test", f"{key}.spec")
            if path != target and key not in text and not nearby:
                continue
            tree = ast.parse(text) if path.suffix == ".py" else None
            if path == target and mode == "impact":
                hits.append((0, path, 1, "source"))
                continue
            if mode != "impact":
                for name, line, signature in definitions(path, text, tree):
                    if mode == "outline" or name == key:
                        hits.append((0, path, line, signature))
            if mode != "outline":
                test = nearby or "tests" in path.parts or path.name.startswith("test_")
                refs = sorted(set(references(text, tree, key)))
                if nearby and not refs:
                    hits.append((1, path, 1, "test candidate"))
                for line, kind in (refs[:1] if mode == "impact" else refs):
                    hits.append((1 if test else 2, path, line, f"{'test ' if test else ''}{kind} {key}"))
        except (OSError, ValueError, SyntaxError, RecursionError):
            if path == target:
                raise ValueError("target unavailable, oversized or invalid") from None
            skipped += 1
    rows = [f"{ascii(str(path))[1:-1]}:{line} {label[:180]}" for _, path, line, label in sorted(hits)]
    return rows, skipped, capped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("outline", "symbol", "impact"))
    parser.add_argument("query", help="relative file for outline/impact, identifier for symbol")
    parser.add_argument("--scope", type=Path, default=Path("."), help="limit reference search to a subtree")
    parser.add_argument("--limit", type=int, default=25)
    parser.add_argument("--max-bytes", type=int, default=3200)
    args = parser.parse_args()
    if not 128 <= args.max_bytes <= 12000 or not 1 <= args.limit <= 200:
        parser.error("use 128–12000 bytes and 1–200 results")
    try:
        rows, skipped, capped = scan(args.mode, args.query, args.scope)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(str(exc) if isinstance(exc, ValueError) else "Git source scan unavailable", file=sys.stderr)
        return 1
    output = bytearray()
    shown = 0
    for row in rows[:args.limit]:
        available = args.max_bytes - len(output) - 80
        if available < 16:
            break
        raw = row.encode()
        if len(raw) >= available:
            if shown:
                break
            raw = raw[:available - 4].decode(errors="ignore").encode() + b"..."
        output.extend(raw + b"\n")
        shown += 1
    output.extend(f"{shown}/{len(rows)} results; {skipped} skipped{'; scan capped' if capped else ''}\n".encode())
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
