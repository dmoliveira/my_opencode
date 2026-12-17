#!/usr/bin/env python3
"""Find definitions, references, callers and focused excerpts without an index or server."""
from __future__ import annotations

import argparse
import ast
import gc
import os
import re
import stat
import subprocess
import sys
import unicodedata
from collections.abc import Iterable
from contextlib import contextmanager
from itertools import chain, pairwise, zip_longest
from pathlib import Path
from typing import NamedTuple

from lean_review import GENERATED, SENSITIVE, names
from symbol_patterns import JS_SUFFIXES, symbol_patterns

FILE_LIMIT = 1024 * 1024
SCAN_LIMIT = 16 * FILE_LIMIT
FILE_COUNT = 1200
NOFOLLOW_ANY = getattr(os, "O_NOFOLLOW_ANY", 0)
MARKDOWN = {".md", ".markdown"}
DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
STATEMENT_BLOCKS = {"body", "handlers", "orelse", "finalbody", "cases"}
COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
SCOPES = frozenset((*DEFINITIONS, ast.Lambda, *COMPREHENSIONS))
BINDINGS = SCOPES | {ast.Name, ast.Import, ast.ImportFrom}
SYMBOL_NODES = BINDINGS | {ast.Attribute, ast.Assign, ast.AnnAssign}
CALL_NODES = BINDINGS | {ast.Call}


class Hit(NamedTuple):
    line: int
    label: str
    definition: bool = False
    key: str = ""


def source(path: Path, *, root: Path | None = None, limit: int = FILE_LIMIT) -> bytes:
    """Read one repository file relative to the working directory or a resolved root."""
    if path.anchor or ".." in path.parts:
        raise ValueError("unsupported file")
    target = root / path if root is not None else path
    metadata = target.lstat()
    if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
            or metadata.st_size > min(limit, FILE_LIMIT)):
        raise ValueError("unsupported file")
    # Where supported, have the kernel reject links in every path component
    # at open time instead of resolving the same parent chain for every file.
    if not NOFOLLOW_ANY and target.resolve() != (root or Path.cwd()) / path:
        raise ValueError("unsupported file")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(target, flags | (NOFOLLOW_ANY or getattr(os, "O_NOFOLLOW", 0)))
    try:
        opened = os.fstat(fd)
        if (not os.path.samestat(metadata, opened) or not stat.S_ISREG(opened.st_mode)
                or opened.st_nlink != 1 or opened.st_size != metadata.st_size):
            raise ValueError("source changed during scan")
        data = os.read(fd, metadata.st_size + 1)
        if len(data) != metadata.st_size:
            raise ValueError("incomplete source read")
        return data
    finally:
        os.close(fd)


@contextmanager
def transient_ast(path: Path):
    """Defer cyclic collection until a single bounded Python tree has been consumed."""
    pause = path.suffix == ".py" and gc.isenabled()
    try:
        if pause:
            gc.disable()
        yield
    finally:
        if pause:
            gc.enable()


def signature(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> Hit:
    if isinstance(node, ast.ClassDef):
        return Hit(node.lineno, "class " + node.name, True, node.name)
    prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
    result = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    return Hit(node.lineno, f"{prefix}def {node.name}({ast.unparse(node.args)}){result}", True, node.name)


def statement_scopes(tree: ast.Module):
    # Outlines and import statements don't need to visit expression trees.
    stack = [(tree, "", tree)]
    while stack:
        node, name, owner = stack.pop()
        if isinstance(node, DEFINITIONS):
            name = f"{name}.{node.name}" if name else node.name
            owner = node
        yield node, name, owner
        # Keep AST field order, but skip arguments, decorators and expressions.
        # Both exception handlers and match cases have statement bodies.
        for field in node._fields:
            if field in STATEMENT_BLOCKS:
                for child in getattr(node, field):
                    stack.append((child, name, owner))


def statements(tree: ast.Module):
    return ((node, name) for node, name, _ in statement_scopes(tree))


def bindings(node: ast.Assign | ast.AnnAssign, keys: tuple[str, ...]):
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    for target in targets:
        if isinstance(target, ast.Name) and target.id in keys:
            yield Hit(node.lineno, f"binding {target.id}", True, target.id)


def python_definitions(tree: ast.Module, keys: tuple[str, ...]):
    for node, _, owner in statement_scopes(tree):
        if isinstance(node, DEFINITIONS) and node.name in keys:
            yield signature(node)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(owner, (ast.Module, ast.ClassDef)):
            yield from bindings(node, keys)


def may_import(data: bytes, name: bytes) -> bool:
    # Avoid parsing large scripts for "tool.py", scripts/tool or tool_suffix.
    # Preserve dotted imports, explicit continuations and parenthesized lists.
    if not name:
        return True
    start = data.find(name)
    quoted = -1
    while start != -1:
        end = start + len(name)
        if ((start == 0 or data[start - 1] in b" \t\f\r\n(.,")
                and (end == len(data) or data[end] in b" \t\f\r\n.),;#\\")):
            return True
        if start and end < len(data) and data[start - 1] in b"'.\"" and data[end] in b"'.\"":
            quoted = start
        start = data.find(name, end)
    # A literal module argument follows its loader. Check the prefix once,
    # even for a common name in a large file.
    return quoted != -1 and data.find(b"import_module", 0, quoted) != -1


def python_imports(tree: ast.Module):
    """Keep the statement-only walk unless the file imports importlib."""
    has_importlib = False
    for node, _ in statements(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            yield node
            if isinstance(node, ast.Import) and not has_importlib:
                has_importlib = any(a.name == "importlib" and not a.asname for a in node.names)
    if not has_importlib:
        return
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call) or not call.args:
            continue
        fn, arg = call.func, call.args[0]
        if (isinstance(fn, ast.Attribute) and fn.attr == "import_module"
                and isinstance(fn.value, ast.Name) and fn.value.id == "importlib"
                and isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                and arg.value and not arg.value.startswith(".")):
            # Resolve as an absolute import at the call site. Python string
            # values, unlike identifiers, must retain their original spelling.
            yield ast.copy_location(ast.Import(names=[ast.alias(name=arg.value)]), call)


def package_prefixes(target: Path, *, allow_nested_roots: bool = False) -> tuple[tuple[str, ...], ...]:
    """A submodule loads each parent package. Keep src/pkg/ui qualified as pkg.ui, not ui."""
    if target.name != "__init__.py":
        return ()
    parts = target.parent.parts
    prefixes = []
    for i in range(len(parts)):
        prefixes.append(parts[i:])
        if not allow_nested_roots and os.path.lexists(Path(*parts[:i + 1], "__init__.py")):
            break
    return tuple(prefixes)


def imports_target(node: ast.Import | ast.ImportFrom, path: Path, target: Path,
                   packages: tuple[tuple[str, ...], ...]) -> bool:
    """Match package suffixes for absolute imports and resolve explicit relative imports."""
    expected = target.parent if target.name == "__init__.py" else target.with_suffix("")
    if isinstance(node, ast.ImportFrom):
        prefix = tuple(node.module.split(".")) if node.module else ()
        modules = [prefix, *(prefix + (alias.name,) for alias in node.names)]
        if node.level:
            if node.level > len(path.parents):
                return False
            base = path.parents[node.level - 1]
            if packages:
                return any(base.joinpath(*parts).is_relative_to(expected) for parts in modules)
            return any(base.joinpath(*parts) == expected for parts in modules)
    else:
        modules = [tuple(alias.name.split(".")) for alias in node.names]
    if packages:
        return any(parts[:len(name)] == name for parts in modules for name in packages)
    return any(parts and expected.parts[-len(parts):] == parts for parts in modules)


def scope_nodes(scope: ast.AST, selected: frozenset[type]):
    """Keep defaults, decorators and the outermost iterable in the parent scope."""
    if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        stack = [scope.body] if isinstance(scope, ast.Lambda) else list(scope.body)
        yield from (arg for arg in ast.iter_child_nodes(scope.args) if isinstance(arg, ast.arg))
    elif isinstance(scope, COMPREHENSIONS):
        first, *rest = scope.generators
        stack = [first.target, *first.ifs, *rest]
        stack.extend([scope.key, scope.value] if isinstance(scope, ast.DictComp) else [scope.elt])
    else:
        stack = list(scope.body)
    while stack:
        node = stack.pop()
        # ast.parse returns concrete types. Skip leaf nodes and avoid dispatching
        # every expression to a consumer that only needs names or call sites.
        kind = type(node)
        if kind in selected:
            yield node
        if not kind._fields or kind in (ast.Constant, ast.Name, ast.Import, ast.ImportFrom):
            continue
        if kind not in SCOPES:
            stack.extend(ast.iter_child_nodes(node))
            continue
        if isinstance(node, DEFINITIONS):
            stack.extend(node.decorator_list)
            stack.extend(getattr(node, "type_params", ()))
        if isinstance(node, ast.ClassDef):
            stack.extend(node.bases)
            stack.extend(node.keywords)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            for arg in ast.iter_child_nodes(node.args):
                if not isinstance(arg, ast.arg):
                    stack.append(arg)
                elif arg.annotation:
                    stack.append(arg.annotation)
            if not isinstance(node, ast.Lambda) and node.returns:
                stack.append(node.returns)
        else:
            stack.append(node.generators[0].iter)


def python_symbols(scope: ast.AST, keys: tuple[str, ...], inherited: dict[str, set[str]] | None = None,
                   *, owner: str = "", calls: dict[str, list[int]] | None = None, together: bool = False):
    """Resolve import aliases locally, never across sibling functions."""
    nested, reads = [], []
    aliases: dict[str, set[str]] = {}
    bound = set()
    for node in scope_nodes(scope, SYMBOL_NODES if calls is None else CALL_NODES):
        if isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                bound.add(node.id)
            elif calls is None:
                reads.append(node)
        elif isinstance(node, DEFINITIONS):
            if calls is None and node.name in keys:
                yield signature(node)
            bound.add(node.name)
            nested.append(node)
        elif type(node) in SCOPES:
            nested.append(node)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            if calls is None and isinstance(node, ast.ImportFrom):
                module = (node.module or "").split(".")[-1]
                if module in keys:
                    yield Hit(node.lineno, "import", key=module)
            for alias in node.names:
                bound.add(alias.asname or alias.name.split(".")[0])
                name = alias.name.split(".")[-1]
                if name in keys:
                    if calls is None:
                        yield Hit(alias.lineno, "import", key=name)
                    if alias.asname and alias.asname != name:
                        aliases.setdefault(alias.asname, set()).add(name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif calls is not None and isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                reads.append(node.func)
            elif isinstance(node.func, ast.Attribute) and node.func.attr in keys:
                calls.setdefault(node.func.attr, []).append(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr in keys and isinstance(node.ctx, ast.Load):
            yield Hit(node.lineno, "ref", key=node.attr)
        elif isinstance(scope, (ast.Module, ast.ClassDef)) and isinstance(node, (ast.Assign, ast.AnnAssign)):
            yield from bindings(node, keys)
    visible = {k: v for k, v in (inherited or {}).items() if k not in bound} | aliases
    for node in reads:
        # A batch may request both the spelling at the use site and the
        # imported name. Keep the same matches as each standalone lookup.
        if node.id in keys:
            if calls is None:
                yield Hit(node.lineno, "ref", key=node.id)
            else:
                calls.setdefault(node.id, []).append(node.lineno)
        for name in visible.get(node.id, ()):
            if calls is None:
                yield Hit(node.lineno, "ref", key=name)
            else:
                calls.setdefault(name, []).append(node.lineno)
    # Methods don't close over a class's local names. Anonymous scopes have
    # their own bindings, but their calls belong to the nearest named owner.
    outer = inherited if isinstance(scope, ast.ClassDef) else visible
    for child in nested:
        if calls is not None and isinstance(child, DEFINITIONS):
            name = f"{owner}.{child.name}" if owner else child.name
            yield from python_symbols(child, keys, outer, owner=name, calls={}, together=together)
        else:
            yield from python_symbols(child, keys, outer, owner=owner, calls=calls, together=together)
    if calls and isinstance(scope, (ast.Module, *DEFINITIONS)):
        # Intersect inside the actual AST scope, before ranking or clipping.
        # Joining printed names would combine distinct same-named definitions.
        label = owner or "<module>"
        if together:
            if len(calls) == len(keys):
                counts = ", ".join(f"{k} x{len(calls[k])}" for k in keys)
                yield Hit(min(map(min, calls.values())), f"{label} -> {counts}", key=keys[0])
        else:
            for name, lines in calls.items():
                yield Hit(min(lines), f"{label} -> {name} x{len(lines)}", key=name)


def text_hits(path: Path, text: str, mode: str, keys: tuple[str, ...], word: re.Pattern[str]):
    patterns = symbol_patterns(path.suffix)
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("//", "/*")):
            continue
        if mode == "outline":
            matches = ()
        elif len(keys) == 1:
            if keys[0] not in line or not word.search(line):
                continue
            matches = keys
        else:
            matches = set(word.findall(line))
            if not matches:
                continue
        if mode == "impact":
            yield Hit(number, "text")
            return
        declared = ""
        for pattern in patterns:
            if (match := pattern.search(line)) and (mode == "outline" or match[1] in matches):
                declared = match[1]
                yield Hit(number, line.split("{", 1)[0].strip(), True, declared)
                break
        if mode == "symbol":
            for key in matches:
                if key != declared:
                    yield Hit(number, "text", key=key)


def sources(targets: list[Path], scope: Path | None = None, *, python_only: bool = False) -> list[Path]:
    # Stay inside the caller's Git subtree and ignore worktree-external inputs.
    if scope is not None and (scope.is_absolute() or ".." in scope.parts):
        raise ValueError("expected a relative scope")
    if any(t.is_absolute() or ".." in t.parts for t in targets):
        raise ValueError("expected a relative source path")
    # Restrict Git itself so a small lookup also works in a very large checkout.
    specs = [str(t) for t in targets]
    if scope is not None:
        specs.append(str(scope))
    suffix = targets[0].suffix if targets and scope is not None else None
    candidates = set()
    for name in names("ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *specs):
        if python_only and not name.endswith(".py"):
            continue
        path = Path(name)
        if suffix and path.suffix != suffix and not (path.suffix in JS_SUFFIXES and suffix in JS_SUFFIXES):
            continue
        # Only explicit file requests can read documentation. Never
        # add Markdown files to code scans or their shared byte budget.
        document = scope is None and path.suffix.lower() in MARKDOWN
        if ((document or symbol_patterns(path.suffix)) and "node_modules" not in path.parts
                and not SENSITIVE.search(name) and not GENERATED.search(name)):
            candidates.add(path)
    if not candidates.issuperset(targets):
        raise ValueError("expected an eligible Git source path relative to the working directory")
    paths = targets.copy()
    if scope is not None:
        paths.extend(p for p in sorted(candidates.difference(targets)) if p.is_relative_to(scope))
    return paths


def bounded(text: str, budget: int) -> bytes:
    raw = text.encode()
    if len(raw) <= budget:
        return raw
    return raw[:budget - 3].decode(errors="ignore").encode() + b"..."


def clipped_match(text: str, offset: int, budget: int, *, qualify: bool) -> bytes:
    """Preserve the hit and its suffix before adding context on the left."""
    if not offset or len(text.encode()) <= budget:
        return bounded(text, budget)
    tail = text[offset:]
    if qualify and len(tail) + 3 < budget:
        # Look for an adjacent name, flag or assignment. Skip a name that
        # reaches the edge of the window: it could be part of a longer one.
        left = text[max(0, offset - 32):offset]
        prefix = re.search(r"(?:[\w.-]*\w|--)[^\w\s]*(?:\s*[:=]\s*[^\w\s]*)?\Z", left)
        if prefix and prefix.start():
            expanded = ("..." + prefix[0] + tail).encode()
            if len(expanded) <= budget:
                return expanded
    return bounded("..." + tail, budget)


class Page(NamedTuple):
    """A source line or a match with its neighbors is one indivisible result."""
    header: str
    numbers: range | list[int]
    rows: list[bytes]
    anchor: tuple[str, int] | None = None
    matches: list[bytes] | None = None

    def more(self, count: int) -> bytes:
        return f"[more: --line {self.numbers[count]}]\n".encode() if count < len(self.numbers) else b""

    def size(self, count: int) -> int:
        return len(self.header.encode()) + 1 + sum(map(len, self.rows[:count])) + len(self.more(count))

    def fitting(self, rows: list[bytes], count: int, budget: int) -> int:
        """Count complete results, reserving the actual continuation when needed."""
        used = 0
        best = 0
        for i, row in enumerate(rows[:count], 1):
            used += len(row)
            if used > budget:
                break
            # The last line can cost fewer bytes than the footer it replaces.
            if used + len(self.more(i)) <= budget:
                best = i
        return best

    def render(self, count: int, budget: int, *, use_spare: bool = True) -> bytes:
        if self.size(count) <= budget:
            return self.header.encode() + b"\n" + b"".join(self.rows[:count]) + self.more(count)
        output = bytearray(bounded(self.header, budget // 3) + b"\n")
        if self.matches and count > 1:
            # Only default focus can trade neighbors for more literal hits.
            room = budget - len(output)
            kept = self.fitting(self.matches, count, room)
            if kept > 1:
                # Keep neighbors on a tie. Emit the fitted prefix together:
                # its last row can be shorter than the footer it replaces.
                rows = self.rows if self.fitting(self.rows, count, room) == kept else self.matches
                body = b"".join(rows[:kept]) + self.more(kept)
                return bounded(self.header, budget - len(body) - 1) + b"\n" + body
        for i, row in enumerate(self.rows[:count]):
            if len(output) + len(row) + len(self.more(i + 1)) <= budget:
                output.extend(row)
            elif i:
                return bytes(output) + self.more(i)
            elif self.anchor:
                # Prefer the matching line over its context, even for a late hit on a wide line.
                footer = b"[excerpt clipped]\n" + self.more(1)
                room = budget - len(output) - len(footer)
                if use_spare and self.matches and len(self.matches[0]) <= room:
                    return bytes(output) + self.matches[0] + footer
                prefix = f"{self.numbers[0]}: ".encode()
                room -= len(prefix) + 1
                hit = clipped_match(*self.anchor, room, qualify=use_spare and bool(self.matches))
                return bytes(output) + prefix + hit + b"\n" + footer
            else:
                # Never point a caller back to the same oversized line.
                more = f"; more: --line {self.numbers[1]}" if len(self.numbers) > 1 else ""
                footer = f"\n[line clipped{more}]\n".encode()
                return bytes(output) + bounded(row.decode(), budget - len(output) - len(footer)) + footer
        return bytes(output) + self.more(count)


def headings(rows: list[str]):
    """Column-based ATX headings outside fenced examples and standalone comments."""
    fence = ""
    comment = False
    start = 0
    if rows and rows[0].removeprefix("\ufeff").rstrip() == "---":
        start = next((n + 1 for n in range(1, len(rows)) if rows[n].rstrip() in {"---", "..."}), 0)
    for number, row in enumerate(rows, 1):
        if number <= start:
            continue
        if number == 1:
            row = row.removeprefix("\ufeff")
        if comment:
            comment = "-->" not in row
            continue
        if row.startswith("    "):
            continue
        text = row.lstrip(" ")
        if fence:
            if text.startswith(fence) and not text.rstrip(" \t").strip(fence[0]):
                fence = ""
            continue
        if text.startswith("<!--"):
            comment = "-->" not in text
        elif text.startswith(("```", "~~~")):
            info = text.lstrip(text[0])
            if text[0] == "~" or "`" not in info:
                fence = text[:len(text) - len(info)]
        elif text.startswith("#"):
            rest = text.lstrip("#")
            level = len(text) - len(rest)
            if level <= 6 and (not rest or rest[0] in " \t"):
                title = rest.rstrip(" \t")
                bare = title.rstrip("#")
                if bare.endswith((" ", "\t")):
                    title = bare
                yield number, level, title.strip(" \t")


def sections(rows: list[str], titles: list[str], line: int | None) -> dict[str, list[tuple[int, int, str]]]:
    """An equal or shallower heading closes every selected section at that depth."""
    matches = {title: [] for title in titles}
    active = []
    for number, level, title in chain(headings(rows), [(len(rows) + 1, 0, "")]):
        while active and active[-1][1] >= level:
            first, _, name = active.pop()
            last = number - 1
            while last > first and not rows[last - 1].strip():
                last -= 1
            # Nested sections close first. An explicit line resolves to
            # the innermost matching title that contains it.
            if line is None or (first <= line <= last and not matches[name]):
                matches[name].append((first, last, name))
        if title in matches:
            active.append((number, level, title))
    return matches


def definition_start(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
    return min([node.lineno, *(d.lineno for d in node.decorator_list)])


def python_spans(tree: ast.Module, symbols: list[str], line: int | None):
    matches = {symbol: [] for symbol in symbols}
    for node, name in statements(tree):
        if not isinstance(node, DEFINITIONS) or (node.name not in matches and name not in matches):
            continue
        first = definition_start(node)
        if line is None or first <= line <= node.end_lineno:
            for symbol in {node.name, name} & matches.keys():
                matches[symbol].append((first, node.end_lineno, name))
    return matches


def excerpt(path: Path, rows: list[str], span: tuple[int, int, str], line: int | None, limit: int, *,
            whole: bool = False) -> Page:
    first, last, name = span
    if line is not None and not first <= line <= last:
        raise ValueError("--line must be inside the selected definition")
    # In whole mode a line disambiguates the selection but never drops its beginning.
    start = first if whole or line is None else line
    header = f"{ascii(str(path))[1:-1]}:{first}-{last} {name}"
    body = [(("" if whole else f"{n}: ") + rows[n - 1] + "\n").encode()
            for n in range(start, min(start + limit, last + 1))]
    return Page(header, range(start, last + 1), body)


def parse_source(path: Path) -> tuple[list[str], ast.Module | None]:
    try:
        data = source(path)
        if len(data) > FILE_LIMIT or b"\0" in data:
            raise ValueError
        text = data.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
        tree = ast.parse(text) if path.suffix == ".py" else None
    except (OSError, ValueError, SyntaxError, RecursionError):
        raise ValueError("target unavailable, oversized or invalid") from None
    return text.split("\n"), tree


def definitions(path: Path, symbols: list[str], line: int | None, limit: int, budget: int, *,
                whole: bool = False) -> dict[str, Page]:
    """Parse a file once. Keep only requested ranges, including decorators."""
    rows, tree = parse_source(path)
    matches = sections(rows, symbols, line) if tree is None else python_spans(tree, symbols, line)
    result = {}
    for symbol, spans in matches.items():
        if not spans:
            kind = "section" if tree is None else "definition"
            raise ValueError(bounded(f"no matching {kind} at this location: {symbol}", budget - 1).decode())
        if len(spans) > 1:
            options = ", ".join(f"{name}:{start}" for start, _, name in sorted(spans)[:6])
            hint = "a qualified name or " if tree is not None else ""
            message = f"ambiguous; use {hint}--line N: {options}"
            raise ValueError(bounded(message, budget - 1).decode())
        result[symbol] = excerpt(path, rows, spans[0], line, limit, whole=whole)
    return result


def shares(sizes: list[int], total: int) -> list[int]:
    """Let short results return spare capacity before dividing the rest evenly."""
    portions = [0] * len(sizes)
    for used, index in enumerate(sorted(range(len(sizes)), key=sizes.__getitem__)):
        portions[index] = min(sizes[index], total // (len(sizes) - used))
        total -= portions[index]
    return portions


def focus_owners(rows: list[str], tree: ast.Module | None, numbers: Iterable[int]):
    """Label sorted lines once, restoring the parent after each nested definition."""
    if tree is None:
        boundaries = chain(headings(rows), [(len(rows) + 1, 0, "")])
        spans = ((first, end - 1, title) for (first, _, title), (end, _, _) in pairwise(boundaries))
    else:
        spans = iter(sorted((definition_start(node), node.end_lineno, name)
                            for node, name in statements(tree) if isinstance(node, DEFINITIONS)))
    pending = next(spans, None)
    fallback = (1, "<module>" if tree else "<preamble>")
    active = []
    for n in numbers:
        while active and active[-1][1] < n:
            active.pop()
        while pending and pending[0] <= n:
            if pending[1] >= n:
                active.append(pending)
            pending = next(spans, None)
        yield n, (active[-1][0], active[-1][2]) if active else fallback


def owner_page(path: Path, rows: list[str], tree: ast.Module | None, hits: Iterable[int],
               start: int, limit: int) -> Page:
    """One row per owner. Its first hit is the cursor, even if a child splits its body."""
    first_hits = {}
    counts = {}
    numbers = []
    total = owners = 0
    for n, owner in focus_owners(rows, tree, hits):
        if owner not in first_hits:
            if tree is None:
                first_hits.clear()  # A Markdown heading never resumes after a later heading.
            first_hits[owner] = n
            if n >= start:
                owners += 1
                if len(numbers) <= limit:
                    numbers.append(n)
                if len(counts) < limit:
                    counts[owner] = 0
        if first_hits[owner] >= start:
            total += 1
            if owner in counts:
                counts[owner] += 1
    header = (f"{ascii(str(path))[1:-1]}: {owners} owner{'s' if owners != 1 else ''}, "
              f"{total} matching line{'s' if total != 1 else ''}")
    blocks = [f"{hit}: x{count} @ {first} {name}\n".encode()
              for hit, ((first, name), count) in zip(numbers[:limit], counts.items(), strict=True)]
    return Page(header, numbers, blocks)


def focus_file(path: Path, terms: list[str], start: int, limit: int, context: int | None,
               *, owners_only: bool = False) -> Page:
    rows, tree = parse_source(path)
    if rows[-1] == "":
        rows.pop()  # A terminal newline is not an extra context line.
    begin = 1 if owners_only else start
    matching = (n for n in range(begin, len(rows) + 1) if any(term in rows[n - 1] for term in terms))
    if owners_only:
        return owner_page(path, rows, tree, matching, start, limit)
    matches = [] if context is None else None
    if context is None:
        context = 1
    hits = []
    total = 0
    for n in matching:
        total += 1
        if len(hits) <= limit:  # One extra anchor supplies the continuation.
            hits.append(n)
    header = f"{ascii(str(path))[1:-1]}: {total} matching line{'s' if total != 1 else ''}"
    if not hits:
        return Page(header, [], [])
    numbers = sorted({n for hit in hits[:limit]
                      for n in range(max(1, hit - context), min(len(rows), hit + context) + 1)})
    owners = dict(focus_owners(rows, tree, numbers))
    blocks = []
    previous = 0
    for i, hit in enumerate(hits[:limit]):
        owner = owners[hit]
        label = f"@ {owner[0]} {owner[1]}\n" if not i or owners[hits[i - 1]] != owner else ""
        first = last = hit
        while (first > max(previous + 1, hit - context)
               and owners[first - 1] == owner):
            if first <= start and any(term in rows[first - 2] for term in terms):
                break  # A preceding page already showed this match.
            first -= 1
        next_hit = hits[i + 1] if i + 1 < len(hits) else len(rows) + 1
        while (last < min(next_hit - 1, hit + context)
               and owners[last + 1] == owner):
            last += 1
        body = "".join(f"{n}{':' if n == hit else '-'} {rows[n - 1]}\n" for n in range(first, last + 1))
        blocks.append((label + body).encode())
        if matches is not None:
            matches.append(blocks[-1] if first == last else f"{label}{hit}: {rows[hit - 1]}\n".encode())
        previous = last
    row = rows[hits[0] - 1]
    offset = min(row.index(term) for term in terms if term in row)
    return Page(header, hits, blocks, (row, offset), matches)


def focus(requests: list[tuple[Path, str]], line: int | None, limit: int, budget: int, context: int | None,
          *, resume: list[int] | None = None, owners_only: bool = False) -> bytes:
    if owners_only and context is not None:
        raise ValueError("--owners cannot be combined with --context")
    if not 1 <= len(requests) <= 8 or (context is not None and not 0 <= context <= 8):
        raise ValueError("use 1–8 literals and 0–8 lines of context")
    grouped: dict[Path, list[str]] = {}
    for path, term in requests:
        if path.suffix != ".py" and path.suffix.lower() not in MARKDOWN:
            raise ValueError("expected a Python or Markdown file")
        if not term.strip() or "\n" in term or "\r" in term:
            raise ValueError("expected a nonempty single-line literal")
        grouped.setdefault(path, []).append(term)
    if line is not None and len(grouped) != 1:
        raise ValueError("--line requires one file")
    if resume is not None:
        if (line is not None or len(resume) != len(grouped)
                or not any(resume) or any(n < 0 for n in resume)):
            raise ValueError("use --resume with one next hit per distinct file, 0 for finished files")
        starts = resume
    else:
        starts = [line or 1] * len(grouped)
    active = sum(n > 0 for n in starts)
    if limit < active or budget < 128 * active:
        raise ValueError("allow at least one match and 128 bytes per active file")
    items = []
    for path, start in zip(sources(list(grouped)), starts, strict=True):
        if not start:
            continue
        with transient_ast(path):
            page = focus_file(path, grouped[path], start, limit, context, owners_only=owners_only)
        if resume is not None and (not page.numbers or page.numbers[0] != start):
            raise ValueError("resume line no longer matches; check file order or repeat the original search")
        items.append(page)
    return render_pages(items, limit, budget)


def show(requests: list[tuple[Path, str]], line: int | None, limit: int, budget: int, *,
         whole: bool = False) -> bytes:
    """Resolve a whole batch before printing, sharing both limits in request order."""
    if not 1 <= len(requests) <= 8 or (line is not None and len(requests) != 1):
        raise ValueError("use 1–8 definitions; --line requires exactly one")
    grouped: dict[Path, list[str]] = {}
    for path, symbol in requests:
        if path.suffix.lower() in MARKDOWN:
            if not symbol.strip() or "\n" in symbol or "\r" in symbol:
                raise ValueError("expected a Markdown heading title")
        elif path.suffix != ".py" or not all(part.isidentifier() for part in symbol.split(".")):
            raise ValueError("expected a Python name such as Parser.parse or a Markdown heading title")
        grouped.setdefault(path, []).append(symbol)
    files = {}
    for path in sources(list(grouped)):
        with transient_ast(path):
            files[path] = definitions(path, grouped[path], line, limit, budget, whole=whole)
    return render_pages([files[path][symbol] for path, symbol in requests], limit, budget, whole=whole)


def render_pages(results: list[Page], limit: int, budget: int, *, whole: bool = False) -> bytes:
    # A short name and its qualified form may identify the very same definition.
    items = list({item.header: item for item in results}.values())
    if whole:
        lines = sum(len(item.numbers) for item in items)
        if lines > limit:
            raise ValueError(f"whole selection needs {lines} lines; narrow the selection or increase --limit")
        size = sum(item.size(len(item.rows)) for item in items)
        if size > budget:
            raise ValueError(f"whole selection needs {size} bytes; narrow the selection or increase --max-bytes")
        return b"".join(item.render(len(item.rows), budget) for item in items)
    if limit < len(items) or budget < 128 * len(items):
        raise ValueError("allow at least one line and 128 bytes per distinct definition")
    counts = shares([len(item.rows) for item in items], limit)
    sizes = [item.size(count) for item, count in zip(items, counts, strict=True)]
    budgets = shares(sizes, budget)
    if len(items) > 1 and sum(sizes) > budget and any(item.matches for item in items):
        # A short file's optional neighbors can force a continuation in
        # another file even when all requested matches fit together.
        compact = [item._replace(rows=item.matches) if item.matches else item for item in items]
        saved = [size - page.size(n) for size, page, n in zip(sizes, compact, counts, strict=True)]
        needed = sum(sizes) - budget
        if sum(saved) >= needed:
            for i in sorted(range(len(items)), key=saved.__getitem__, reverse=True):
                items[i] = compact[i]
                sizes[i] -= saved[i]
                needed -= saved[i]
                if needed <= 0:
                    break
            budgets = sizes
        else:
            # Even the hits alone need another page. Shorter excerpts can
            # drop neighbors or stop at a line break below their fair share.
            # Give only those unused bytes to longer excerpts, in one pass.
            chunks = [b""] * len(items)
            spare = 0
            order = sorted(range(len(items)), key=sizes.__getitem__)
            for i in order:
                room = budgets[i] + spare
                # Optional labels or qualifiers on a donor could displace a later hit.
                chunks[i] = items[i].render(counts[i], room, use_spare=i == order[-1])
                spare = room - len(chunks[i])
            return b"".join(chunks)
    return b"".join(item.render(count, portion)
                    for item, count, portion in zip(items, counts, budgets, strict=True))


def resolve(symbols: list[str], scope: Path, line: int | None, limit: int, budget: int, *,
            whole: bool = False) -> bytes:
    """Find unique Python definitions and capture their bodies from the scan itself."""
    if not 1 <= len(symbols) <= 8 or (line is not None and len(symbols) != 1):
        raise ValueError("use 1–8 Python names; --line requires exactly one")
    if not all(part.isidentifier() for symbol in symbols for part in symbol.split(".")):
        raise ValueError("expected a Python name such as Parser.parse")
    symbols = list(dict.fromkeys(unicodedata.normalize("NFKC", key) for key in symbols))
    leaves = {key.rsplit(".", 1)[-1] for key in symbols}
    found: dict[str, Page] = {}
    paths = sources([], scope, python_only=True)
    if len(paths) > FILE_COUNT:
        raise ValueError("incomplete Python scan: narrow --scope")
    remaining = SCAN_LIMIT
    for path in paths:
        try:
            data = source(path)
            remaining -= len(data)
            if remaining < 0 or len(data) > FILE_LIMIT or b"\0" in data:
                raise ValueError
            text = data.decode("utf-8")
            # Python normalizes identifiers. The prefilter must not conceal a
            # second definition written with a compatibility character.
            if not any(k in text for k in leaves):
                if text.isascii():
                    continue
                normalized = unicodedata.normalize("NFKC", text)
                if not any(k in normalized for k in leaves):
                    continue
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            with transient_ast(path):
                matches = python_spans(ast.parse(text), symbols, None)
        except (OSError, ValueError, SyntaxError, RecursionError):
            message = f"incomplete Python scan at {str(path)!a}; narrow --scope or use show"
            raise ValueError(bounded(message, budget - 1).decode()) from None
        rows = None
        for key, spans in matches.items():
            for span in sorted(spans):
                if key in found:
                    message = (f"ambiguous {key}: {found[key].header}, {ascii(str(path))[1:-1]}:{span[0]} {span[2]}; "
                               "qualify the name, narrow --scope or use show")
                    raise ValueError(bounded(message, budget - 1).decode())
                if rows is None:
                    rows = text.split("\n")
                found[key] = excerpt(path, rows, span, line, limit, whole=whole)
    for key in symbols:
        if key not in found:
            raise ValueError(bounded(f"no matching Python definition: {key}", budget - 1).decode())
    return render_pages([found[key] for key in symbols], limit, budget, whole=whole)


def file_hits(path: Path, text: str, mode: str, target: Path | None, keys: tuple[str, ...],
              word: re.Pattern[str], together: bool, packages: tuple[tuple[str, ...], ...]):
    if mode == "outline" and path.suffix.lower() in MARKDOWN:
        rows = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        return (Hit(n, f"{'#' * level} {title}", True) for n, level, title in headings(rows) if title)
    tree = ast.parse(text) if path.suffix == ".py" else None
    if path == target and mode == "impact":
        return [Hit(1, "source", True)]
    if tree is None:
        return text_hits(path, text, mode, keys, word)
    if mode == "outline":
        return sorted(signature(node) for node, _ in statements(tree) if isinstance(node, DEFINITIONS))
    if mode == "symbol":
        return sorted(set(python_symbols(tree, keys)))
    if mode == "definitions":
        return sorted(set(python_definitions(tree, keys)))
    if mode == "callers":
        return sorted(python_symbols(tree, keys, calls={}, together=together))
    line = min((node.lineno for node in python_imports(tree) if imports_target(node, path, target, packages)),
               default=None)
    return [Hit(line, "import")] if line else []


def scan(mode: str, query: str, scope: Path, limit: int,
         extra: tuple[str, ...] = (), *, together: bool = False,
         definitions_only: bool = False) -> tuple[list[str], int, int, bool]:
    target = Path(query) if mode not in ("symbol", "callers") else None
    key = target.stem if target else query
    if target and target.name == "__init__.py" and target.parent.name:
        key = target.parent.name
    keys = tuple(dict.fromkeys((key, *extra)))
    if target is None and (len(extra) >= 8 or not all(k.isidentifier() for k in keys)):
        raise ValueError("expected 1–8 identifiers")
    # Match Python's identifier normalization without rewriting the parsed
    # source or changing literal lookups in other languages.
    python_names = {}
    for name in keys:
        python_names.setdefault(unicodedata.normalize("NFKC", name), name)
    python_keys = tuple(python_names)
    if together and len(python_keys) < 2:
        raise ValueError("--together requires at least two distinct names")
    present = all if together else any
    lookup = "definitions" if definitions_only else mode
    word = re.compile(r"\b(?:" + "|".join(map(re.escape, keys)) + r")\b")
    # Python identifiers can end in combining marks that \b does not recognize.
    python_word = word if python_keys == keys and all(k.isascii() for k in keys) else None
    groups = {k: ([], [], []) for k in keys}  # definitions, tests, other references
    total = skipped = scanned = 0
    capped = False
    packages = ()
    import_name = python_keys[0].encode() if mode == "impact" and target.suffix == ".py" else None
    paths = sources([target] if target else [], scope if mode != "outline" else None, python_only=mode == "callers")
    for index, path in enumerate(paths):
        if index >= FILE_COUNT or scanned >= SCAN_LIMIT:
            capped = True
            break
        try:
            data = source(path)
            scanned += len(data)
            if len(data) > FILE_LIMIT or b"\0" in data:
                raise ValueError("unsupported file")
            text = data.decode("utf-8")
            nearby = mode == "impact" and path.stem in (f"test_{key}", f"{key}_test", f"{key}.test", f"{key}.spec")
            python = path.suffix == ".py"
            names = python_keys if python else keys
            if path == target and mode == "impact":
                # sources() puts the target first. Check its ancestors only after source() verified the path.
                packages = package_prefixes(target)
            elif path != target and not nearby:
                probe = unicodedata.normalize("NFKC", text) if python else text
                pattern = python_word if python else word
                if import_name is not None:
                    # "from .child import X" need not mention the enclosing package.
                    if not (may_import(data if probe is text else probe.encode(), import_name)
                            or packages and path.is_relative_to(target.parent) and re.search(r"from[\s\\]*\.", text)):
                        continue
                elif not present(k in probe for k in names) or (pattern and not pattern.search(probe)):
                    continue
            test = (nearby or "tests" in path.parts or "test" in path.parts or path.name.startswith("test_")
                    or path.stem.endswith(("_test", ".test", ".spec")))
            found = False
            with transient_ast(path):
                hits = file_hits(path, text, lookup, target, names, word, together, packages)
            for hit in hits:
                found = True
                name = key if target else hit.key
                if python and not target:
                    name = python_names[name]
                group = groups[name][0 if hit.definition else 1 if test else 2]
                if len(group) < limit:
                    label = hit.label
                    if not hit.definition and mode != "callers":
                        label = f"{'test ' if test else ''}{label} {name}"
                    group.append(f"{ascii(str(path))[1:-1]}:{hit.line} {label if mode == 'callers' else label[:180]}")
                total += 1
            if nearby and not found:
                tests = groups[key][1]
                if len(tests) < limit:
                    tests.append(f"{ascii(str(path))[1:-1]}:1 test candidate")
                total += 1
        except (OSError, ValueError, SyntaxError, RecursionError):
            if path == target:
                raise ValueError("target unavailable, oversized or invalid") from None
            skipped += 1
    # Round-robin across requested names so a common one cannot crowd out a rare one.
    ranked = [[row for group in buckets for row in group] for buckets in groups.values()]
    rows = [row for batch in zip_longest(*ranked) for row in batch if row is not None]
    return rows[:limit], total, skipped, capped


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("outline", "symbol", "callers", "impact", "show", "resolve", "focus"))
    parser.add_argument("query", help="relative file or identifier; resolve: Python name, optionally qualified")
    parser.add_argument("definition", nargs="*", help="focus: literal text; show: names or titles; other lookups: names")
    parser.add_argument("--together", action="store_true", help="callers: require all names in the same owner")
    parser.add_argument("--definitions", action="store_true", help="symbol: only declarations and Python bindings")
    parser.add_argument("--whole", action="store_true",
                        help="show/resolve: complete blocks without line prefixes; fail if the selection exceeds a limit")
    parser.add_argument("--also", action="append", nargs=2, metavar=("PATH", "TEXT"), default=[],
                        help="show/focus: add a name, title or literal from another file (repeatable)")
    parser.add_argument("-e", "--literal", action="append", metavar="TEXT",
                        help="focus PATH [PATH ...] -e TEXT: shared literal across files (repeatable)")
    parser.add_argument("--line", type=int, help="show/resolve/focus: start at this absolute line")
    parser.add_argument("--resume", type=int, nargs="+", action="extend", metavar="N",
                        help="focus: next matching line per distinct file in request order; 0 skips a finished file")
    parser.add_argument("--context", type=int, help="focus: fix adjacent lines per side (0–8; default 1, 0 if crowded)")
    parser.add_argument("--owners", action="store_true", help="focus: first hit and matching-line count per owner")
    parser.add_argument("--scope", type=Path, default=Path("."), help="limit search to a relative directory or file")
    parser.add_argument("--limit", type=int, help="results (default 25), or source lines for show/resolve (default 100)")
    parser.add_argument("--max-bytes", type=int, default=3200, help="total output budget (default 3200)")
    args = parser.parse_args()
    if args.together and args.mode != "callers":
        parser.error("--together requires callers")
    if args.definitions and args.mode != "symbol":
        parser.error("--definitions requires symbol")
    if args.whole and args.mode not in ("show", "resolve"):
        parser.error("--whole requires show or resolve")
    if args.context is not None and args.mode != "focus":
        parser.error("--context requires focus")
    if args.owners and args.mode != "focus":
        parser.error("--owners requires focus")
    if args.resume is not None and args.mode != "focus":
        parser.error("--resume requires focus")
    if args.literal is not None and (args.mode != "focus" or args.also):
        parser.error("-e requires focus and cannot be combined with --also")
    if args.mode in ("show", "focus"):
        if ((not args.definition and args.literal is None) or args.scope != Path(".")
                or (args.line is not None and args.line < 1)):
            parser.error(f"use {args.mode} PATH TEXT [TEXT ...] [--also PATH TEXT] or --line N")
    elif args.mode == "resolve":
        if args.also or (args.line is not None and args.line < 1):
            parser.error("use resolve NAME [NAME ...] [--scope PATH] or resolve NAME --line N")
    elif args.line is not None or args.also or (args.definition and args.mode not in ("callers", "symbol")):
        parser.error("additional names require show, resolve, focus, callers or symbol; --line needs show, resolve or focus")
    if args.limit is None:
        args.limit = 100 if args.mode in ("show", "resolve") else 25
    if not 128 <= args.max_bytes <= 12000 or not 1 <= args.limit <= 200:
        parser.error("use 128–12000 bytes and 1–200 results")
    try:
        if args.mode == "resolve":
            sys.stdout.buffer.write(resolve([args.query, *args.definition], args.scope, args.line,
                                            args.limit, args.max_bytes, whole=args.whole))
            return 0
        if args.mode in ("show", "focus"):
            if args.literal is not None:
                if (1 + len(args.definition)) * len(args.literal) > 8:
                    raise ValueError("use at most 8 file/literal pairs")
                requests = [(Path(p), term) for p in (args.query, *args.definition) for term in args.literal]
            else:
                requests = [(Path(args.query), symbol) for symbol in args.definition]
                requests.extend((Path(path), symbol) for path, symbol in args.also)
            if args.mode == "focus":
                output = focus(requests, args.line, args.limit, args.max_bytes, args.context,
                               resume=args.resume, owners_only=args.owners)
            else:
                output = show(requests, args.line, args.limit, args.max_bytes, whole=args.whole)
            sys.stdout.buffer.write(output)
            return 0
        rows, total, skipped, capped = scan(args.mode, args.query, args.scope, args.limit, tuple(args.definition),
                                            together=args.together, definitions_only=args.definitions)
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
