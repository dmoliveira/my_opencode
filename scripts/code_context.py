#!/usr/bin/env python3
"""Find definitions, references and test candidates without an index or server."""
from __future__ import annotations

import argparse
import ast
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

from lean_review import GENERATED, SENSITIVE, names
from symbol_patterns import JS_SUFFIXES, symbol_patterns

FILE_LIMIT = 1024 * 1024
SCAN_LIMIT = 16 * FILE_LIMIT
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class Hit(NamedTuple):
    line: int
    label: str
    definition: bool = False


def source(path: Path) -> bytes:
    metadata = path.lstat()
    if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1 or metadata.st_size > FILE_LIMIT
            or path.is_absolute() or ".." in path.parts or path.resolve() != Path.cwd() / path):
        raise ValueError("unsupported file")
    with path.open("rb") as stream:
        return stream.read(FILE_LIMIT + 1)


def signature(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> Hit:
    if isinstance(node, ast.ClassDef):
        return Hit(node.lineno, "class " + node.name, True)
    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    result = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return Hit(node.lineno, f"{prefix}def {node.name}({ast.unparse(node.args)}){result}", True)


def statements(tree: ast.Module):
    # Outlines and imports don't need to visit expression trees.
    stack = [(tree, "")]
    while stack:
        node, name = stack.pop()
        if isinstance(node, DEFINITIONS):
            name = f"{name}.{node.name}" if name else node.name
        yield node, name
        stack.extend((child, name) for child in ast.iter_child_nodes(node)
                     if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)))


def imports_target(node: ast.Import | ast.ImportFrom, path: Path, target: Path) -> bool:
    """Match package suffixes for absolute imports and resolve explicit relative imports."""
    expected = target.parent if target.name == "__init__.py" else target.with_suffix("")
    if isinstance(node, ast.ImportFrom):
        prefix = tuple(node.module.split(".")) if node.module else ()
        modules = [prefix, *(prefix + (alias.name,) for alias in node.names)]
        if node.level:
            return node.level <= len(path.parents) and any(
                path.parents[node.level - 1].joinpath(*parts) == expected for parts in modules
            )
    else:
        modules = [tuple(alias.name.split(".")) for alias in node.names]
    return any(parts and expected.parts[-len(parts):] == parts for parts in modules)


def python_symbols(scope: ast.AST, key: str, inherited: frozenset[str] = frozenset()):
    """Walk once per scope. Resolve import aliases locally, never across sibling functions."""
    nested, reads = [], []
    aliases, bound = set(), set()
    stack = list(ast.iter_child_nodes(scope))
    while stack:
        node = stack.pop()
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                reads.append(node)
            else:
                bound.add(node.id)
            continue
        if isinstance(node, ast.Constant):
            continue
        if isinstance(node, DEFINITIONS):
            if node.name == key:
                yield signature(node)
            bound.add(node.name)
            nested.append(node)
            continue
        if isinstance(node, ast.Lambda):
            nested.append(node)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[-1] == key:
                yield Hit(node.lineno, "import")
            for alias in node.names:
                bound.add(alias.asname or alias.name.split(".")[0])
                if alias.name.split(".")[-1] == key:
                    yield Hit(alias.lineno, "import")
                    if alias.asname:
                        aliases.add(alias.asname)
            continue
        if isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.Attribute) and node.attr == key and isinstance(node.ctx, ast.Load):
            yield Hit(node.lineno, "ref")
        elif isinstance(scope, (ast.Module, ast.ClassDef)) and isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == key for t in targets):
                yield Hit(node.lineno, f"binding {key}", True)
        stack.extend(ast.iter_child_nodes(node))
    visible = (inherited - bound) | aliases
    for node in reads:
        if node.id == key or node.id in visible:
            yield Hit(node.lineno, "ref")
    for child in nested:
        # Methods don't close over a class's local names.
        yield from python_symbols(child, key, inherited if isinstance(scope, ast.ClassDef) else visible)


def text_hits(path: Path, text: str, mode: str, key: str, word: re.Pattern[str]):
    patterns = symbol_patterns(path.suffix)
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("//", "/*")):
            continue
        if mode != "outline" and (key not in line or not word.search(line)):
            continue
        if mode == "impact":
            yield Hit(number, "text")
            return
        for pattern in patterns:
            if (match := pattern.search(line)) and (mode == "outline" or match[1] == key):
                yield Hit(number, line.split("{", 1)[0].strip(), True)
                break
        else:
            if mode == "symbol":
                yield Hit(number, "text")


def sources(mode: str, target: Path | None, scope: Path) -> list[Path]:
    # Stay inside the caller's Git subtree and ignore worktree-external inputs.
    if scope.is_absolute() or ".." in scope.parts:
        raise ValueError("expected a relative scope")
    if target and (target.is_absolute() or ".." in target.parts):
        raise ValueError("expected a relative source path")
    # Restrict Git itself so a small lookup also works in a very large checkout.
    specs = [str(target)] if target else []
    if mode in {"symbol", "impact"}:
        specs.append(str(scope))
    candidates = set()
    for name in names("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *specs):
        path = Path(name)
        if target and path.suffix != target.suffix and not (path.suffix in JS_SUFFIXES and target.suffix in JS_SUFFIXES):
            continue
        if (symbol_patterns(path.suffix) and "node_modules" not in path.parts
                and not SENSITIVE.search(name) and not GENERATED.search(name)):
            candidates.add(path)
    if target is not None and target not in candidates:
        raise ValueError("expected an eligible Git source path relative to the working directory")
    paths = [target] if target else []
    if mode in {"symbol", "impact"}:
        paths.extend(p for p in sorted(candidates) if p != target and p.is_relative_to(scope))
    return paths


def bounded(text: str, budget: int) -> bytes:
    raw = text.encode()
    if len(raw) <= budget:
        return raw
    return raw[:budget - 3].decode(errors="ignore").encode() + b"..."


def show(path: Path, symbol: str, line: int | None, limit: int, budget: int) -> bytes:
    """Read precisely one Python definition, including its decorators, without importing it."""
    if path.suffix != ".py" or not all(part.isidentifier() for part in symbol.split(".")):
        raise ValueError("expected a Python file and a name such as Parser.parse")
    sources("show", path, Path("."))
    try:
        data = source(path)
        if len(data) > FILE_LIMIT:
            raise ValueError
        text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        tree = ast.parse(text)
    except (OSError, ValueError, SyntaxError, RecursionError):
        raise ValueError("target unavailable, oversized or invalid") from None

    matches = []
    for node, name in statements(tree):
        if not isinstance(node, DEFINITIONS) or symbol not in (node.name, name):
            continue
        first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
        if line is None or first <= line <= node.end_lineno:
            matches.append((first, node.end_lineno, name))
    if not matches:
        raise ValueError("no matching definition at this location")
    if len(matches) > 1:
        options = ", ".join(f"{name}:{start}" for start, _, name in sorted(matches)[:6])
        message = f"ambiguous; use a qualified name or --line N: {options}"
        raise ValueError(bounded(message, budget - 1).decode())

    first, last, name = matches[0]
    start = line or first
    header = f"{ascii(str(path))[1:-1]}:{first}-{last} {name}"
    output = bytearray(bounded(header, budget // 3) + b"\n")
    rows = text.split("\n")
    for number in range(start, min(start + limit, last + 1)):
        row = f"{number}: {rows[number - 1]}"
        remaining = budget - len(output) - 1
        available = remaining if number == last else remaining - 48
        if len(row.encode()) > available:
            if number != start:
                output.extend(f"[more: --line {number}]\n".encode())
                break
            # A single oversized line must not send the caller back to itself.
            output.extend(bounded(row, remaining - 48) + b"\n")
            more = f"; more: --line {number + 1}" if number < last else ""
            output.extend(f"[line clipped{more}]\n".encode())
            break
        output.extend(row.encode() + b"\n")
    else:
        if start + limit <= last:
            output.extend(f"[more: --line {start + limit}]\n".encode())
    return bytes(output)


def file_hits(path: Path, text: str, mode: str, target: Path | None, key: str, word: re.Pattern[str]):
    tree = ast.parse(text) if path.suffix == ".py" else None
    if path == target and mode == "impact":
        return [Hit(1, "source", True)]
    if tree is None:
        return text_hits(path, text, mode, key, word)
    if mode == "outline":
        return sorted(signature(node) for node, _ in statements(tree) if isinstance(node, DEFINITIONS))
    if mode == "symbol":
        return sorted(set(python_symbols(tree, key)))
    line = min((node.lineno for node, _ in statements(tree)
                if isinstance(node, (ast.Import, ast.ImportFrom)) and imports_target(node, path, target)),
               default=None)
    return [Hit(line, "import")] if line else []


def scan(mode: str, query: str, scope: Path, limit: int) -> tuple[list[str], int, int, bool]:
    target = Path(query) if mode != "symbol" else None
    if target is None and not query.isidentifier():
        raise ValueError("expected an identifier")
    key = target.stem if target else query
    if target and target.name == "__init__.py" and target.parent.name:
        key = target.parent.name
    word = re.compile(rf"\b{re.escape(key)}\b")
    groups = ([], [], [])  # definitions, tests, other references
    total = skipped = scanned = 0
    capped = False
    for index, path in enumerate(sources(mode, target, scope)):
        if index >= 1200 or scanned >= SCAN_LIMIT:
            capped = True
            break
        try:
            data = source(path)
            scanned += len(data)
            if len(data) > FILE_LIMIT or b"\0" in data:
                raise ValueError("unsupported file")
            text = data.decode("utf-8")
            nearby = mode == "impact" and path.stem in (f"test_{key}", f"{key}_test", f"{key}.test", f"{key}.spec")
            if path != target and not nearby and (key not in text or not word.search(text)):
                continue
            test = (nearby or "tests" in path.parts or "test" in path.parts or path.name.startswith("test_")
                    or path.stem.endswith(("_test", ".test", ".spec")))
            found = False
            for hit in file_hits(path, text, mode, target, key, word):
                found = True
                group = groups[0 if hit.definition else 1 if test else 2]
                if len(group) < limit:
                    label = hit.label if hit.definition else f"{'test ' if test else ''}{hit.label} {key}"
                    group.append(f"{ascii(str(path))[1:-1]}:{hit.line} {label[:180]}")
                total += 1
            if nearby and not found:
                if len(groups[1]) < limit:
                    groups[1].append(f"{ascii(str(path))[1:-1]}:1 test candidate")
                total += 1
        except (OSError, ValueError, SyntaxError, RecursionError):
            if path == target:
                raise ValueError("target unavailable, oversized or invalid") from None
            skipped += 1
    rows = [row for group in groups for row in group]
    return rows[:limit], total, skipped, capped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("outline", "symbol", "impact", "show"))
    parser.add_argument("query", help="relative source file, or identifier for symbol")
    parser.add_argument("definition", nargs="?", help="show: Python name or qualified name")
    parser.add_argument("--line", type=int, help="show: start at this absolute line inside the definition")
    parser.add_argument("--scope", type=Path, default=Path("."), help="limit reference search to a subtree")
    parser.add_argument("--limit", type=int, help="result limit (default 25), or source lines for show (default 100)")
    parser.add_argument("--max-bytes", type=int, default=3200)
    args = parser.parse_args()
    if args.mode == "show":
        if not args.definition or args.scope != Path(".") or (args.line is not None and args.line < 1):
            parser.error("use show PATH NAME [--line N] with a positive line number")
    elif args.definition is not None or args.line is not None:
        parser.error("only show accepts a definition name or --line")
    if args.limit is None:
        args.limit = 100 if args.mode == "show" else 25
    if not 128 <= args.max_bytes <= 12000 or not 1 <= args.limit <= 200:
        parser.error("use 128–12000 bytes and 1–200 results")
    try:
        if args.mode == "show":
            sys.stdout.buffer.write(show(Path(args.query), args.definition, args.line, args.limit, args.max_bytes))
            return 0
        rows, total, skipped, capped = scan(args.mode, args.query, args.scope, args.limit)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(str(exc) if isinstance(exc, ValueError) else "Git source scan unavailable", file=sys.stderr)
        return 1
    output = bytearray()
    shown = 0
    for row in rows:
        available = args.max_bytes - len(output) - 80
        if available < 16:
            break
        raw = row.encode()
        if len(raw) >= available:
            if shown:
                break
            raw = bounded(row, available - 1)
        output.extend(raw + b"\n")
        shown += 1
    output.extend(f"{shown}/{total} results; {skipped} skipped{'; scan capped' if capped else ''}\n".encode())
    sys.stdout.buffer.write(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
