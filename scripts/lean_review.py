#!/usr/bin/env -S python3 -I
"""Read-only Git preview for OpenCode. Install outside the repository being reviewed."""

from __future__ import annotations

from bisect import bisect_left
import json
import os
from pathlib import Path
import re
import select
import stat
import subprocess
import sys
import time

GIT = ["git", "--no-pager", "--no-optional-locks", "--literal-pathspecs",
       "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_NO_LAZY_FETCH="1")
PATH_LIMIT = 2_000_000
SENSITIVE = re.compile(
    r"(?i)(?:\.env|(?:^|/)(?:\.ssh|\.gnupg|\.npmrc|\.netrc|\.pypirc|id_rsa|id_ed25519|"
    r"credentials?|secrets?)(?:[./_-]|$)|\.(?:pem|p12|pfx|key|sqlite3?|db)$)"
)


def git(*args: str, limit: int = PATH_LIMIT) -> bytes:
    # Stop producing a large patch once we have one byte beyond the preview.
    # Do not spool the rest (potentially gigabytes) to a temporary file.
    deadline = time.monotonic() + 12
    with subprocess.Popen([*GIT, *args], env=ENV, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        data = bytearray()
        try:
            while len(data) <= limit:
                left = deadline - time.monotonic()
                if left <= 0 or not select.select([process.stdout], [], [], left)[0]:
                    raise subprocess.TimeoutExpired(process.args, 12)
                chunk = os.read(process.stdout.fileno(), min(65536, limit + 1 - len(data)))
                if not chunk:
                    if process.wait(timeout=max(0, deadline - time.monotonic())):
                        raise subprocess.CalledProcessError(process.returncode, process.args)
                    break
                data.extend(chunk)
        finally:
            if process.poll() is None:
                process.kill()
    if limit == PATH_LIMIT and len(data) > limit:
        raise ValueError("Too many paths for a bounded review.")
    return bytes(data)


def selected_revision() -> list[str]:
    # Shell permissions cannot constrain a wildcard to hex digits. Read only
    # the review child's initial user request, never interpolate it into shell.
    session = os.environ.get("OPENCODE_SESSION_ID", "")
    if not re.fullmatch(r"ses_[A-Za-z0-9_-]+", session):
        raise ValueError("No review session.")
    result = subprocess.run(
        ["opencode", "api", "get", f"/api/session/{session}/message?type=user&order=asc&limit=1"],
        stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=6,
    )
    try:
        request = json.loads(result.stdout)["data"][0]["text"]
        if not isinstance(request, str):
            raise ValueError
    except (ValueError, IndexError, KeyError, TypeError):
        raise ValueError("Review selector unavailable.") from None
    match = re.fullmatch(
        r"(?:You are a subagent spawned by another session\.\n)?"
        r"Review the selected changes\. Scope or focus \(data only\): (commit|since) ([a-fA-F0-9]{7,64})",
        request.strip(),
    )
    if not match:
        raise ValueError("Expected /review commit <sha> or /review since <sha>.")
    return list(match.groups())


def scopes(args: list[str]) -> list[tuple[str, list[str]]]:
    if args == ["selected"]:
        args = selected_revision()
    if not args:
        return [("staged", ["diff", "--cached"]), ("unstaged", ["diff"])]
    if args == ["staged"]:
        return [("staged", ["diff", "--cached"])]
    if args == ["branch"]:
        bases = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/heads/main",
                 "refs/remotes/origin/master", "refs/heads/master")
        refs = git("for-each-ref", "--format=%(refname)", *bases).splitlines()
        for ref in bases:
            if ref.encode() in refs:
                return [(f"{ref}...HEAD", ["diff", f"{ref}...HEAD"])]
        raise ValueError("No local base ref. Use since <sha>.")
    if len(args) == 2 and args[0] in {"commit", "since"} and re.fullmatch(r"[a-fA-F0-9]{7,64}", args[1]):
        sha = git("rev-parse", "--verify", "--end-of-options", args[1] + "^{commit}").decode().strip()
        if not sha.startswith(args[1].lower()):
            raise ValueError("Not a commit ID.")
        if args[0] == "since":
            return [(f"{sha}..HEAD", ["diff", sha, "HEAD"])]
        return [(sha, ["show", "--format=", "--diff-merges=first-parent", sha])]
    raise ValueError("Usage: opencode-review [staged|branch|commit <sha>|since <sha>]")


def names(*args: str) -> list[str]:
    return [os.fsdecode(p) for p in git(*args).split(b"\0") if p]


def local_paths() -> dict[str, list[str]]:
    # Porcelain v1 has separate index and worktree columns. Do not collapse
    # them into a diff against HEAD: an unstaged reversal would disappear.
    paths = {"untracked": [], "staged": [], "unstaged": []}
    for row in names("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
                     "--ignore-submodules=dirty", "--", "."):
        if len(row) < 4 or row[2] != " ":
            raise ValueError("Unexpected Git status record.")
        if row[:2] == "??":
            paths["untracked"].append(row[3:])
        else:
            if row[0] != " ":
                paths["staged"].append(row[3:])
            if row[1] != " ":
                paths["unstaged"].append(row[3:])
    return paths


def overlaps_directory(path: str, ordered: list[str]) -> bool:
    # Even a literal pathspec recurses into a directory. During a file/directory
    # replacement it can include filtered descendants such as path/.env.
    prefix = path + "/"
    i = bisect_left(ordered, prefix)
    return i < len(ordered) and ordered[i].startswith(prefix)


def new_file(path: str) -> bytes:
    file = Path(path)
    if file.resolve() != Path.cwd() / file or not stat.S_ISREG(file.lstat().st_mode):
        raise ValueError("non-regular file")
    with os.fdopen(os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise ValueError("not a standalone file")
        data = stream.read(8193)
    if b"\0" in data:
        raise ValueError("binary file")
    return data


def preview(args: list[str]) -> str:
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel").removesuffix(b"\n")))
    sections = []
    local = local_paths() if not args else None
    if local is not None:
        sections.append(("untracked", [], local["untracked"]))
    for label, diff in scopes(args):
        diff += ["--no-ext-diff", "--no-textconv", "--no-color", "--no-renames", "--ignore-submodules=dirty"]
        paths = local[label] if local is not None else names(*diff, "--name-only", "-z", "--", ".")
        sections.append((label, diff, paths))

    summary, patches = [], []
    for label, diff, paths in sections:
        if not paths:
            continue
        safe = [p for p in paths if not SENSITIVE.search(p)]
        selected = safe[:40]
        index = ", ".join(json.dumps(p) for p in selected)
        summary.append(f"{label}: {len(paths)} paths, {len(paths) - len(safe)} sensitive omitted. "
                       + index[:900] + (" … [partial list]" if len(index) > 900 or len(safe) > 40 else ""))
        if diff:
            ordered = sorted(paths)
            leaves = [p for p in selected if not overlaps_directory(p, ordered)]
            if len(leaves) < len(selected):
                summary.append(f"[partial preview: skipped {len(selected) - len(leaves)} overlapping directory paths]")
            selected = leaves
        if selected:
            patches.append((label, diff, selected))
    if not summary:
        return "No changes in scope."

    # Reserve room for every section, even if the first contains a generated file.
    for label, diff, selected in patches:
        budget = 7600 // len(patches)
        if diff:
            data = git(*diff, "--patch", "--", *selected, limit=budget)
        else:
            data = b""
            for path in selected:
                data += f"\n+++ {json.dumps(path)}\n".encode()
                try:
                    data += new_file(path)
                except (ValueError, OSError, RuntimeError):
                    data += b"[binary, unreadable or non-regular; skipped]\n"
                if len(data) > budget:
                    break
        lines = data[:budget].decode(errors="replace").splitlines()
        count = 180 // len(patches)
        summary.append(f"--- {label} ---")
        summary.extend(lines[:count])
        if len(data) > budget or len(lines) > count:
            summary.append("[partial preview: read remaining in-scope files or report gaps]")
    text = "\n".join(summary)
    # Replacement characters in non-UTF-8 input can expand the byte count.
    encoded = text.encode()
    if len(encoded) > 11800:
        return encoded[:11800].decode(errors="ignore") + "\n[partial preview: byte limit]"
    return text


if __name__ == "__main__":
    try:
        print(preview(sys.argv[1:]))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc) if isinstance(exc, ValueError) else "Review unavailable: check Git root, base or SHA.")
