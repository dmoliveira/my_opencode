"""Read Git ranges and paths in supplied patches without executing diff drivers."""

from __future__ import annotations

from codecs import escape_decode
import os
import subprocess
from typing import Iterable, Iterator


class GitDiffError(RuntimeError):
    pass


def git_diff(base: str, head: str, *, paths_only: bool) -> bytes:
    options = ["--name-only", "-z"] if paths_only else ["--unified=0", "--src-prefix=a/", "--dst-prefix=b/"]
    try:
        return subprocess.run(
            ["git", "--no-pager", "diff", "--no-ext-diff", "--no-textconv", "--no-color",
             "--no-relative", *options, "--end-of-options", f"{base}...{head}", "--"],
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true"),
            stdin=subprocess.DEVNULL, capture_output=True, timeout=15 if paths_only else 60, check=True,
        ).stdout
    except subprocess.CalledProcessError as exc:
        raise GitDiffError(exc.stderr.decode(errors="replace").strip() or "Git diff failed") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitDiffError("Git diff timed out") from exc
    except OSError as exc:
        raise GitDiffError("Git unavailable") from exc


def _unquote(raw: str) -> str:
    if raw.startswith('"') and raw.endswith('"'):
        try:
            return os.fsdecode(escape_decode(os.fsencode(raw[1:-1]))[0])
        except ValueError:
            pass
    return raw


def _header_path(pair: str) -> str:
    # Git does not quote spaces. A path may itself contain " b/", so match
    # the two equal halves before falling back to the usual prefix boundary.
    middle = len(pair) // 2
    if pair[middle:middle + 1] == " " and pair[:middle] == pair[middle + 1:]:
        return _unquote(pair[:middle])
    if pair.startswith("a/") and pair.startswith(" b/", middle) and pair[2:middle] == pair[middle + 3:]:
        return pair[2:middle]
    if ' "b/' in pair:
        return _unquote(pair[pair.index(' "b/') + 1:]).removeprefix("b/")
    return pair.partition(" b/")[2]


def patch_files(lines: Iterable[str], *, include_hunks: bool = False) -> Iterator[tuple[str, list[str]]]:
    """Stream files in order; only the analyzer needs to retain hunk lines."""
    path = None
    body: list[str] = []
    in_hunk = False
    for line in lines:
        if line.startswith("diff --git "):
            if path:
                yield path, body
            path = _header_path(line.removeprefix("diff --git ").rstrip("\r\n"))
            body = []
            in_hunk = False
        elif path is None:
            continue
        elif in_hunk or line.startswith("@@ "):
            in_hunk = True
            if include_hunks:
                body.append(line.rstrip("\r\n"))
        elif line.startswith(("rename to ", "copy to ")):
            path = _unquote(line.split(" ", 2)[2].rstrip("\r\n"))
        elif line.startswith("+++ "):
            # Git terminates an unquoted name containing spaces with a tab.
            target = line[4:].partition("\t")[0].rstrip("\r\n")
            if target != "/dev/null":
                path = _unquote(target).removeprefix("b/")
    if path:
        yield path, body
