#!/usr/bin/env python3
"""Select iteration checks locally, without fetching or installing dependencies."""

from __future__ import annotations

import argparse
import ast
import os
import re
import shlex
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
PLUGINS = {"assets-v2", "gateway-core", "gateway-sidebar-v2", "codememory-dashboard-v2", "persistent-v2"}
RUNTIME_INPUTS = {"opencode.json", "scripts/selftest.py"}


class Changes(NamedTuple):
    base: str
    paths: set[str]
    whitespace_checks: list[list[str]]


def git(*args: str) -> bytes:
    return subprocess.check_output(
        ["git", "--no-pager", "--no-optional-locks", *args], cwd=ROOT, timeout=15,
        stdin=subprocess.DEVNULL,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_NO_LAZY_FETCH="1"),
    )


def changed_files(base: str | None) -> Changes:
    # Porcelain v2 includes the current commit in the same snapshot as the
    # index and worktree. Do not walk upstream history for ahead/behind counts.
    status = git("status", "--porcelain=v2", "--branch", "--no-ahead-behind", "-z",
                 "--no-renames", "--untracked-files=all", "--")
    paths = set()
    staged = unstaged = False
    head = ""
    for row in status.split(b"\0"):
        if row.startswith(b"# branch.oid "):
            head = row.removeprefix(b"# branch.oid ").decode("ascii")
        elif not row or row.startswith(b"# "):
            continue
        elif row.startswith(b"? "):
            paths.add(os.fsdecode(row[2:]))
        elif row.startswith(b"u "):
            raise ValueError("Resolve and stage unmerged paths before validation.")
        elif row.startswith(b"1 "):
            # Split only the fixed fields: the path can start with spaces.
            fields = 8
            parts = row.split(b" ", fields)
            if len(parts) != fields + 1 or len(parts[1]) != 2:
                raise ValueError("Malformed Git status record")
            paths.add(os.fsdecode(parts[-1]))
            staged |= parts[1][:1] != b"."
            unstaged |= parts[1][1:] != b"."
        else:
            raise ValueError("Unexpected Git status record")
    if not head or head == "(initial)":
        raise ValueError("Cannot determine HEAD; a commit is required")

    if not base:
        candidates = ("refs/remotes/origin/main", "refs/heads/main")
        refs = git("for-each-ref", "--format=%(refname) %(objectname)", *candidates)
        tips = dict(line.split(b" ", 1) for line in refs.splitlines())
        revision = next((tips[ref.encode()].decode() for ref in candidates if ref.encode() in tips), head)
    elif base == "HEAD":
        revision = head
    else:
        revision = git("rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").decode().strip()

    # A staged reversal can erase a committed change in an ancestor-to-index
    # diff. Keep each boundary separate, including for whitespace checks.
    checks = []
    diff = ("diff", "--no-ext-diff", "--no-textconv", "--no-renames")
    check = ["git", "--no-pager", *diff, "--check"]
    ancestor = head if revision == head else git("merge-base", head, revision).decode().strip()
    if ancestor != head:
        committed = git(*diff, "--name-only", "-z", ancestor, head, "--")
        if committed:
            paths.update(os.fsdecode(p) for p in committed.split(b"\0") if p)
            checks.append([*check, ancestor, "HEAD", "--"])

    if staged:
        checks.append([*check, "--cached", "--"])
    if unstaged:
        checks.append([*check, "--"])
    return Changes(ancestor, paths, checks)


def import_sources() -> dict[Path, bytes]:
    """Take one bounded snapshot of tracked and non-ignored local Python files."""
    from code_context import FILE_COUNT, source

    paths = git("ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "scripts", "tests")
    files = {}
    remaining = 8 * 1024 * 1024
    root = ROOT.resolve()
    for raw in paths.split(b"\0"):
        if not raw.endswith(b".py"):
            continue
        if len(files) >= FILE_COUNT:
            raise ValueError("incomplete Python source scan")
        relative = Path(os.fsdecode(raw))
        data = source(relative, root=root, limit=remaining)
        remaining -= len(data)
        files[relative] = data
    return files


def import_probe(data: bytes) -> bytes | None:
    """Build a search hint, leaving the actual source for Python to parse."""
    import io
    import tokenize
    import unicodedata

    # A source encoding can change even ASCII spellings. Leave those files
    # to ast.parse; an explicit UTF-8 declaration still gets the fast path.
    # BytesIO alone would miss a second-line declaration after a bare CR.
    header = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n") if b"\r" in data else data
    encoding, _ = tokenize.detect_encoding(io.BytesIO(header).readline)
    if encoding not in ("utf-8", "utf8", "utf-8-sig"):
        return None
    if data.isascii():
        return data

    text = data.decode("utf-8")
    normalized = unicodedata.normalize("NFKC", text)
    return data if normalized == text else normalized.encode()


def python_entrypoint(path: Path) -> bool:
    return (path.parent == Path("scripts") and path.suffix == ".py"
            or path.parent == Path("tests") and path.match("benchmark_*.py"))


def import_candidates(target: Path, pending: set[Path], probes: dict[Path, bytes | None],
                      mentions: dict[Path, set[Path]]):
    import unicodedata

    from code_context import may_import

    # Match the normalized probe here, then compare the actual import or
    # literal string against the original path in imports_target.
    name = unicodedata.normalize("NFKC", target.stem).encode() if target.name != "__init__.py" else b""
    paths = pending & mentions[target] if target in mentions else pending
    test = Path("tests") / f"test_{target.name}"
    if test in pending:
        # An import of test_sample must mention sample, even though sample
        # isn't a separate identifier there. Reuse that scan for the next hop.
        paths = {p for p in paths if probes[p] is None or name in probes[p]}
        mentions[test] = paths
    for path in paths:
        probe = probes[path]
        if probe is None or may_import(probe, name):
            yield path


def script_literals(tree: ast.AST) -> set[str]:
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
            and isinstance(n.value, str) and n.value.endswith(".py")}


def launched_scripts(tree: ast.Module) -> set[str]:
    """Look for Python argv lists and tuples, excluding inline code and module runs."""
    names = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)) or not node.elts:
            continue
        exe = node.elts[0]
        if not (isinstance(exe, ast.Attribute) and exe.attr == "executable"
                and isinstance(exe.value, ast.Name) and exe.value.id == "sys"):
            continue
        for arg in node.elts[1:]:
            if isinstance(arg, ast.Starred):
                break
            if isinstance(arg, ast.Constant):
                if not isinstance(arg.value, str) or arg.value.startswith(("-c", "-m")) or arg.value == "-":
                    break
                if arg.value.startswith("-"):
                    continue
                names.add(arg.value)
            else:
                # Prefer str(ROOT / "tool.py"). For str(SCRIPT) or a helper
                # parameter the filename can be elsewhere in the same test file.
                paths = script_literals(arg)
                if not paths:
                    return script_literals(tree)
                names.update(paths)
            break
    return names


def importing_tests(sources: set[str]) -> tuple[set[str], set[str]] | None:
    """Walk reverse imports, parsing each candidate at most once. None requests full validation."""
    try:
        # The selector's own dependencies can be among the files being edited.
        from code_context import imports_target, package_prefixes, python_imports, transient_ast

        files = import_sources()
        frontier = {Path(p) for p in sources}
        if not frontier <= files.keys():
            return None
        pending = files.keys() - frontier
        probes = {path: import_probe(files[path]) for path in pending}
        test_files = {p for p in pending if p.parts[0] == "tests" and p.match("test_*.py")}
        imports = {}
        mentions = {}
        direct, indirect = set(), set()
        named_tests = {Path("tests") / f"test_{p.name}" for p in frontier}
        candidates = test_files - named_tests
        launchers = {p for p in candidates if probes[p] is None or b"executable" in probes[p] and b".py" in files[p]}
        affected_scripts = set()
        launches = {}

        def references(paths: set[Path], tests: set[Path]) -> tuple[set[str], set[Path]]:
            names = {name for p in paths for name in (p.name, p.as_posix(), "./" + p.as_posix())}
            filenames = {p.name.encode() for p in paths}
            return names, {p for p in tests if probes[p] is None or any(name in files[p] for name in filenames)}

        edited, direct_candidates = references(frontier, candidates)

        def scan(path: Path, target: Path | None = None, packages=()) -> bool:
            def matches() -> bool:
                return target is not None and any(imports_target(n, path, target, packages) for n in imports[path])

            if path in imports:
                return matches()
            with transient_ast(path):
                tree = ast.parse(files[path])
                imports[path] = list(python_imports(tree))
                found = matches()
                if path in direct_candidates and any(
                    isinstance(n, ast.Constant) and n.value in edited for n in ast.walk(tree)
                ):
                    direct.add(str(path))
                elif not found and path in launchers:
                    # A later import hop can reach a script named by an already parsed test.
                    launches[path] = launched_scripts(tree)
                del tree  # Release the rest of the tree before cyclic collection resumes.
                return found

        # CLI and source-inventory tests can name an edited script without
        # importing it. Confirm whole string literals, not comments or prose.
        for path in direct_candidates:
            scan(path)

        layer_tests = direct
        while frontier:
            consumers = set()
            for target in frontier:
                # Test suites can add a nested directory to sys.path. Keep all possible roots.
                packages = package_prefixes(target, allow_nested_roots=True)
                for path in import_candidates(target, pending, probes, mentions):
                    if scan(path, target, packages):
                        consumers.add(path)
            for path in consumers:
                if path in test_files:
                    layer_tests.add(str(path))
                elif python_entrypoint(path):
                    # CLI tests often launch the consumer rather than importing it.
                    affected_scripts.add(path)
                    named = Path("tests") / f"test_{path.name}"
                    if named in files:
                        indirect.add(str(named))
            pending -= consumers  # Also breaks cycles and deduplicates diamond imports.
            mentions = {p: mentions[p] for p in consumers if p in mentions}
            frontier = consumers
            layer_tests = indirect

        # Indirect filenames alone also match inventories and mock fixtures.
        if affected_scripts:
            names, remaining = references(affected_scripts, launchers - imports.keys())
            for path in remaining:
                if str(path) not in indirect:
                    scan(path)
            indirect.update(str(p) for p, paths in launches.items() if names & paths)
    except (ImportError, OSError, RuntimeError, SyntaxError, ValueError, subprocess.SubprocessError):
        return None
    return direct, indirect - direct


def checks(paths: set[str], *, explain: bool = False) -> list[list[str]]:
    full: Counter[str] = Counter()
    docs: set[str] = set()
    tests: set[str] = set()
    sources: set[str] = set()
    packages: set[str] = set()
    for path in paths:
        file = Path(path)
        if path.startswith("plugin/") and file.parts[1] in PLUGINS:
            packages.add(file.parts[1])
            if file.suffix not in {".py", ".sh"}:
                continue
        if path in {"README.md", "CHANGELOG.md"} or (path.startswith("docs/") and path.endswith(".md")):
            docs.update(("active_doc_script_ref_check", "command_doc_check", "readme_layout_check"))
            if path.startswith("docs/plan/"):
                docs.update(("plan_hygiene_check", "wave_linkage_check", "release_note_validation_check"))
        elif file.parent == Path("tests") and file.match("test_*.py") and (ROOT / file).is_file():
            tests.add(path)
        elif python_entrypoint(file) and (ROOT / file).is_file():
            test = f"tests/test_{file.stem}.py"
            if any(word in file.stem for word in ("config", "security", "install", "gateway", "runtime", "safety")):
                full["cross-cutting script"] += 1
            elif not (ROOT / test).is_file():
                full["script without a matching test"] += 1
            else:
                sources.add(path)
                tests.add(test)
        elif path in RUNTIME_INPUTS or path == "Makefile":
            full["build or runtime input"] += 1
        else:
            full["unmapped or removed path"] += 1

    if sources and not full:
        consumers = importing_tests(sources)
        if consumers is None:
            full["incomplete test import scan"] += 1
        else:
            direct, indirect = consumers
            for kind, selected in (("direct", direct), ("indirect", indirect)):
                if explain and selected - tests:
                    print(f"Additional {kind} test consumers: {len(selected - tests)}")
                tests.update(selected)

    plan: list[list[str]] = []
    # Fail fast on package errors and rebuild the gateway before Python smoke
    # tests load its distribution.
    for package in sorted(packages):
        npm = ["npm", "--prefix", f"plugin/{package}"]
        plan.append([*npm, "run", "lint" if package == "gateway-core" else "typecheck"])
        plan.append([*npm, "test"])
    if full:
        if explain:
            print("Full validation: " + "; ".join(f"{key}: {full[key]}" for key in sorted(full)))
        plan.append(["make", "validate", f"PYTHON={PYTHON}"])
    else:
        for check in sorted(docs):
            plan.append([PYTHON, f"scripts/{check}.py"])
        if sources:
            plan.append([PYTHON, "-m", "py_compile", *sorted(sources)])
            scripts = sorted(path for path in sources if path.startswith("scripts/"))
            if scripts:
                plan.append([PYTHON, "scripts/check_config_writer_inventory.py", "--scripts", *scripts])
        if tests:
            plan.append([PYTHON, "scripts/isolated_unittest.py", *sorted(tests)])
    if paths & RUNTIME_INPUTS:
        if explain:
            print("Self-test: runtime or profile input changed")
        plan.append(["make", "selftest", f"PYTHON={PYTHON}"])
    return plan


def failure_offset(data: bytes) -> int:
    """Skip setup and passing-fixture output only for recognizable failure reports."""
    tests = re.search(rb"(?m)^={70}\r?\n(?:FAIL|ERROR): ", data)
    if tests and re.search(rb"(?m)^-{70}\r?\nRan \d+ tests? in [^\n]+\n\r?\nFAILED \(", data[tests.end():]):
        return tests.start()
    check = re.search(rb"(?m)^[a-z][a-z-]+-check: FAIL\r?\n- ", data)
    return check.start() if check else 0


def summary(commands: list[list[str]]) -> str:
    """Describe the actual plan without repeating executables, hashes or file lists."""
    def count(n: int, unit: str) -> str:
        return f"{n} {unit}{'' if n == 1 else 's'}"

    labels = []
    for command in commands:
        if command[:3] == ["git", "--no-pager", "diff"] and "--check" in command:
            boundary = "committed" if "HEAD" in command else "staged" if "--cached" in command else "unstaged"
            labels.append(f"{boundary} whitespace")
        elif command[:2] == ["npm", "--prefix"]:
            labels.append(f"{Path(command[2]).name} {command[-1]}")
        elif command[:1] == ["make"]:
            labels.append("make " + command[1])
        elif command[:3] == [PYTHON, "-m", "py_compile"]:
            labels.append("compile " + count(len(command) - 3, "file"))
        elif command[:2] == [PYTHON, "scripts/check_config_writer_inventory.py"]:
            labels.append("writer inventory")
        elif command[:2] == [PYTHON, "scripts/isolated_unittest.py"]:
            labels.append("unittest " + count(len(command) - 2, "file"))
        elif len(command) == 2 and command[0] == PYTHON and command[1].endswith("_check.py"):
            labels.append(Path(command[1]).stem.removesuffix("_check"))
        else:
            labels.append(shlex.join(command))
    return "Running " + count(len(commands), "command") + ": " + "; ".join(labels)


def unittest_counts(tail: bytes) -> str | None:
    """Report only a complete, final unittest success footer, never setup output."""
    match = re.search(
        rb"(?m)^-{70}\nRan (\d+) tests? in \d+(?:\.\d+)?s\n\n"
        rb"OK(?: \((skipped=\d+(?:, expected failures=\d+)?|expected failures=\d+)\))?\n\Z",
        tail.replace(b"\r\n", b"\n"),
    )
    if not match:
        return None
    counts = b"ran=" + match[1]
    if match[2]:
        counts += b", " + match[2].replace(b"expected failures", b"expected_failures")
    return "unittest: " + counts.decode("ascii")


def run(command: list[str], *, echo_failure: bool = False) -> int:
    import tempfile

    # Keep success logs private. Retain the first diagnostic and failure summary of large logs.
    with tempfile.NamedTemporaryFile(prefix="opencode-check-", suffix=".log", delete=False) as log:
        keep = False
        try:
            status = None
            try:
                status = subprocess.run(
                    command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    check=False,
                    env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_NO_LAZY_FETCH="1"),
                ).returncode
            finally:
                if echo_failure and status != 0:
                    print("+", shlex.join(command), flush=True)
            if not status:
                if command[:2] in ([PYTHON, "scripts/isolated_unittest.py"], ["make", "validate"]):
                    log.seek(max(0, log.tell() - 512))
                    if counts := unittest_counts(log.read(512)):
                        print(counts, flush=True)
                return status
            size = log.tell()
            start = 0
            if 2400 < size <= 4 * 1024 * 1024:
                log.seek(0)
                offset = failure_offset(log.read(size))
                if offset >= 512:
                    start = offset
            log.seek(start)
            if start or size > 11000:
                keep = True
                print(f"Partial failure; full log: {log.name}")
            if size - start > 11000:
                print(log.read(2000).decode(errors="replace"), "\n…")
                log.seek(-9000, os.SEEK_END)
            print(log.read().decode(errors="replace"), end="")
            return status
        finally:
            if not keep:
                Path(log.name).unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default=os.environ.get("CHECK_BASE"))
    parser.add_argument("--plan", action="store_true", help="show checks without running them")
    parser.add_argument("--verbose", action="store_true", default=os.environ.get("CHECK_VERBOSE") == "1",
                        help="print each command before running it (CHECK_VERBOSE=1)")
    args = parser.parse_args()
    try:
        base, paths, whitespace_checks = changed_files(args.base)
        scope = "Local only (HEAD): " if args.base == "HEAD" else ""
        print(f"{scope}{len(paths)} changed files since {base[:10]}")
        if not paths:
            return 0
        commands = [*whitespace_checks, *checks(paths, explain=args.plan)]
        echo = args.plan or args.verbose
        if not echo:
            print(summary(commands), flush=True)
        for command in commands:
            if echo:
                print("+", shlex.join(command), flush=True)
            if not args.plan and run(command, echo_failure=not echo):
                return 1
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"check-changed: {exc}", file=sys.stderr)
        return 1
    if not args.plan:
        print("check-changed: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
