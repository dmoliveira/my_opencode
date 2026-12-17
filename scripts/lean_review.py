#!/usr/bin/env -S python3 -I -S
"""Read-only Git preview for OpenCode. Install outside the repository being reviewed."""

from __future__ import annotations

import json
import os
import re
import select
import stat
import subprocess
import sys
import time
from bisect import bisect_left

GIT = ["git", "--no-pager", "--no-optional-locks", "--literal-pathspecs",
       "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"]
ENV = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true", GIT_NO_LAZY_FETCH="1")
NOFOLLOW_ANY = getattr(os, "O_NOFOLLOW_ANY", 0)
CAN_OPEN_NOFOLLOW = bool(NOFOLLOW_ANY) or (
    os.open in os.supports_dir_fd and hasattr(os, "O_DIRECTORY") and hasattr(os, "O_NOFOLLOW")
)
PATH_LIMIT = 2_000_000
PAGE_SIZE = 40
SAMPLE_LIMIT = 16 * 1024
SENSITIVE = re.compile(
    r"(?i)(?:\.env|(?:^|/)(?:\.ssh|\.gnupg|\.npmrc|\.netrc|\.pypirc|id_rsa|id_ed25519|"
    r"credentials?|secrets?)(?:[./_-]|$)|\.(?:pem|p12|pfx|key|sqlite3?|db)$)"
)
GENERATED = re.compile(r"(^|/)(dist/|build/|vendor/|generated/|package-lock\.json$|"
                       r"pnpm-lock\.yaml$|yarn\.lock$|Cargo\.lock$)|\.(min\.js|map|generated\.\w+)$")
REVISION = r"(?:commit|since|lane) [a-fA-F0-9]{7,64}"
SELECTION = r"(?:page [1-9]\d{0,5}|file [1-9]\d{0,5}(?: hunk [1-9]\d{0,5})?)"
SELECTOR = rf"(?:{REVISION}|(?:(?:staged|branch|{REVISION}) )?{SELECTION})"
HUNKS = re.compile(r"(?m)^(?=@@ -\d)")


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
            raise TypeError
    except (ValueError, IndexError, KeyError, TypeError):
        raise ValueError("Review selector unavailable.") from None
    match = re.fullmatch(
        r"(?:You are a subagent spawned by another session\.\n)?"
        rf"Review the selected changes\. Scope or focus \(data only\): ({SELECTOR})",
        request.strip(), re.ASCII,
    )
    if not match:
        raise ValueError("Expected a revision, page or file selector.")
    return match[1].split()


def enter_scopes(args: list[str]) -> list[tuple[str, list[str]]]:
    """Enter the worktree, verifying any requested commit in the same Git call."""
    verify = []
    if len(args) == 2 and re.fullmatch(REVISION, " ".join(args)):
        verify = ["--verify", "--end-of-options", args[1] + "^{commit}"]
    root = git("rev-parse", "--show-toplevel", *verify).removesuffix(b"\n")
    sha = None
    if verify:
        # The checkout path itself may contain newlines. Only the last line is the ID.
        root, _, oid = root.rpartition(b"\n")
        sha = oid.decode()
        if not sha.startswith(args[1].lower()):
            raise ValueError("Not a commit ID.")
    os.chdir(os.fsdecode(root))

    local = [("staged", ["diff", "--cached"]), ("unstaged", ["diff"])]
    if not args:
        return local
    if args == ["staged"]:
        return local[:1]
    if args == ["branch"]:
        bases = ("refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/heads/main",
                 "refs/remotes/origin/master", "refs/heads/master")
        refs = git("for-each-ref", "--format=%(refname)", *bases).splitlines()
        for ref in bases:
            if ref.encode() in refs:
                return [(f"{ref}...HEAD", ["diff", f"{ref}...HEAD"])]
        raise ValueError("No local base ref. Use since <sha>.")
    if sha:
        if args[0] == "since":
            return [(f"{sha}..HEAD", ["diff", sha, "HEAD"])]
        if args[0] == "lane":
            if git("merge-base", sha, "HEAD").decode().strip() != sha:
                raise ValueError("Lane base must be an ancestor of HEAD.")
            # Do not flatten into `diff <base>`: a staged reversal would hide
            # a committed change, as would an unstaged reversal of the index.
            return [(f"committed {sha}..HEAD", ["diff", sha, "HEAD"]), *local]
        return [(sha, ["show", "--format=", "--diff-merges=first-parent", sha])]
    raise ValueError("Usage: opencode-review [staged|branch|commit <sha>|since <sha>|lane <sha>]")


def names(*args: str) -> list[str]:
    return [os.fsdecode(p) for p in git(*args).split(b"\0") if p]


def local_paths(*, require_merged: bool = False) -> dict[str, list[str]]:
    # Porcelain v1 has separate index and worktree columns. Do not collapse
    # them into a diff against HEAD: an unstaged reversal would disappear.
    paths = {"untracked": [], "staged": [], "unstaged": []}
    for row in names("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
                     "--ignore-submodules=dirty", "--", "."):
        if len(row) < 4 or row[2] != " ":
            raise ValueError("Unexpected Git status record.")
        if require_merged and ("U" in row[:2] or row[:2] in {"DD", "AA"}):
            raise ValueError("Resolve and stage unmerged paths before reviewing a lane.")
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


def open_nofollow(path: str) -> int:
    """Open a file without following links, including in its parent directories."""
    flags = os.O_RDONLY | os.O_NONBLOCK
    if NOFOLLOW_ANY or os.sep not in path:
        return os.open(path, flags | (NOFOLLOW_ANY or os.O_NOFOLLOW))
    first, *parents, name = path.split(os.sep)
    # Traversal only needs search permission, not a directory listing.
    search = getattr(os, "O_SEARCH", getattr(os, "O_PATH", os.O_RDONLY))
    directory_flags = search | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(first or os.sep, directory_flags)
    try:
        for part in parents:
            child = os.open(part, directory_flags, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.open(name, flags | os.O_NOFOLLOW, dir_fd=directory)
    finally:
        os.close(directory)


def new_file(path: str) -> bytes:
    if os.path.isabs(path) or ".." in path.split(os.sep):
        raise ValueError("expected a relative path")
    before = os.lstat(path)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError("not a standalone file")
    with os.fdopen(open_nofollow(path), "rb") as stream:
        metadata = os.fstat(stream.fileno())
        if not os.path.samestat(before, metadata) or not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
            raise ValueError("not a standalone file")
        data = stream.read(8193)
    if b"\0" in data:
        raise ValueError("binary file")
    return data


def untracked_sample(path: str, cached: dict[str, bytes]) -> bytes:
    # Keep the initial preview and any later excerpts on the same bounded read.
    if path not in cached:
        try:
            cached[path] = new_file(path)
        except (ValueError, OSError, RuntimeError):
            cached[path] = b"[binary, unreadable or non-regular; skipped]\n"
    return cached[path]


def batch_patches(diff: list[str], paths: list[str]) -> tuple[bytes, dict[str, bytes]]:
    """Read one bounded patch with Git's actual path order, including quoted names."""
    limit = min(384 * 1024, len(paths) * SAMPLE_LIMIT)
    raw = git(*diff, "--unified=1", "--raw", "-z", "--patch", "--", *paths, limit=limit)
    # Git separates the NUL-delimited raw records from the unified patch
    # with an extra NUL. A pathspec list does not dictate the output order.
    records, sep, patch = raw.partition(b"\0\0")
    if not sep or (len(raw) > limit and len(patch) <= 7600):
        return git(*diff, "--unified=1", "--patch", "--", *paths, limit=7600), {}
    fields = records.split(b"\0")
    ordered = [os.fsdecode(name) for name in fields[1::2]]
    # Type changes can emit two patches and conflicts use combined diffs.
    # Fall back to individual reads whenever attribution would be ambiguous.
    if (len(fields) != 2 * len(paths) or set(ordered) != set(paths)
            or any(field[-2:] not in (b" A", b" D", b" M") for field in fields[::2])):
        return patch, {}
    prefix, *parts = re.split(rb"(?m)^(?=diff --git )", patch)
    if prefix or len(parts) > len(paths) or (len(raw) <= limit and len(parts) != len(paths)):
        return patch, {}
    if len(raw) > limit and parts and len(parts[-1]) <= SAMPLE_LIMIT:
        parts.pop()  # incomplete even for a sample; fetch it separately
    if len(raw) <= limit:
        # The diff line already names both paths. For ordinary text edits,
        # spend the preview budget on hunks instead of hashes and repeated
        # names. Keep the original parts for sampling if it still won't fit.
        patch = re.sub(rb"(?m)^(diff --git .+\n)index [0-9a-f]+\.\.[0-9a-f]+ 100(?:644|755)\n"
                       rb"--- .+\n\+\+\+ .+\n(?=@@ -\d)", rb"\1", patch)
    return patch, dict(zip(ordered, parts, strict=False))


def change_samples(hunk: str, body: str) -> str | None:
    """Trade the tail of a one-sided clip for the first edit on the other side."""
    shown = [row for row in body.split("\n") if row.startswith(("-", "+"))]
    if len(shown) < 2 or any(row[0] != shown[0][0] for row in shown):
        return None
    missing = "+" if shown[0].startswith("-") else "-"
    # Search the bounded patch in one pass. A type change can include a
    # second patch for this path; never sample its +++ or --- header.
    before, found, rest = hunk.partition("\n" + missing)
    if not found or "\ndiff --git " in before:
        return None
    other = (missing + rest.partition("\n")[0]).splitlines()[0]
    # Keep the range if it wasn't already moved to the file heading. Drop
    # from the possibly incomplete tail only until the other edit fits.
    span = body.partition(" @@")[0] + " @@\n" if body.startswith("@@ ") else ""
    for drop in range(1, len(shown)):
        sample = span + "\n".join([*shown[:-drop], other])
        if len(sample.encode()) + len(" [samples]") <= len(body.encode()) + len(" ..."):
            return sample
    return None


def excerpts(diff: list[str], files: list[tuple[int, str]], budget: int, count: int,
             hunk: int | None, cached: dict[str, bytes]) -> list[str]:
    """Sample each file before spending the remaining budget on later hunks."""
    blocks: list[list[tuple[str, str]]] = []
    incomplete = False
    deadline = time.monotonic() + 10
    # A very large leading file can consume the batch. Give the remaining
    # paths one more shared read before falling back to per-file samples.
    if diff and cached and len(files) - len(cached) > 1:
        _, extra = batch_patches(diff, [p for _, p in files if p not in cached])
        cached.update(extra)
    for number, path in files:
        if time.monotonic() >= deadline:
            incomplete = True
            break
        label = f"#{number} {json.dumps(path)}"
        if diff:
            # Bound even an explicit expansion. Never read an entire giant diff.
            limit = 262144 if hunk else SAMPLE_LIMIT
            raw = cached.get(path)
            if raw is None:
                raw = git(*diff, "--unified=1", "--patch", "--", path, limit=limit)
            incomplete |= len(raw) > limit
            text = raw[:limit].decode(errors="replace")
            # The next header ends the selected hunk. Only sampling needs every split.
            parts = HUNKS.split(text, hunk + 1 if hunk else 0)
            hunks = parts[1:]
            if not hunks and not hunk:
                # Mode-only changes or binary markers have no text hunks.
                hunks = [parts[0]]
        else:
            raw = untracked_sample(path, cached)
            incomplete |= len(raw) > 8192
            hunks = [raw[:8192].decode(errors="replace")]
        blocks.append([(f"{label} hunk {i}", part)
                       for i, part in enumerate(hunks, 1) if not hunk or hunk == i])
    if hunk and not any(blocks):
        raise ValueError("Hunk not found in bounded preview.")

    result = []
    shown = clipped = 0
    seen = set()
    pending = sum(map(len, blocks))
    for turn in range(max(map(len, blocks), default=0)):
        if budget < 32 or count < 2:
            break
        for index, group in enumerate(blocks):
            if turn >= len(group):
                continue
            header, part = group[turn]
            room = min(budget, 1200) if len(files) > 1 else budget
            height = min(count, 14) if len(files) > 1 else count
            # Divide what's left among known hunks. Keep a readable sample
            # even when the batch contains hundreds of tiny hunks.
            share = max(384, budget // pending)
            pending -= 1
            if turn == 0:
                # Reserve a share for the first hunk of every remaining file.
                remaining = len(blocks) - index
                room = min(room, budget // remaining)
                height = min(height, count // remaining)
            if len(header) + 12 >= room or height < 2:
                continue
            lines = part.splitlines()
            body = "\n".join(lines[:height - 1]).encode()
            tracked = diff and part.startswith("@@ ")
            size = len(body) + len(header) + 2
            crowded = tracked and len(files) > 1 and size > share
            too_wide = crowded or size > room
            partial = too_wide or len(lines) >= height
            if partial:
                if tracked and (height <= 4 or too_wide):
                    # Keep the range when it fits, but put actual edits ahead
                    # of verbose function names and the leading context line.
                    span = lines[0].partition(" @@")[0] + " @@"
                    if len(header) + len(span) + 32 < room:
                        header += " " + span
                    start = 2 if len(lines) > 1 and lines[1].startswith(" ") else 1
                    body = "\n".join(lines[start:start + height - 1]).encode()
                    # Only trim one-sided runs at the soft limit, and finish
                    # the current line. The hard file/section limit still wins.
                    if crowded and not ("\n+" in part and "\n-" in part):
                        end = body.find(b"\n", share)
                        if end >= 0:
                            body = body[:end]
                body = body[:room - len(header) - 6]
                clipped += 1
            text = body.decode(errors="ignore")
            block = header + (" ..." if partial else "") + "\n" + text
            # Keep the original allocation. Spending savings on an intervening
            # hunk can push a later file or range out of the preview.
            count -= block.count("\n") + 1
            budget -= len(block.encode()) + 1
            if partial and tracked and not hunk and (sample := change_samples(part, text)):
                block = f"{header} [samples]\n{sample}"
            result.append(block)
            shown += 1
            seen.add(index)
    missing = sum(map(len, blocks)) - shown
    if hunk and diff and not (missing or clipped or incomplete):
        return [*result, "[selected hunk complete]"]
    result.append(f"[partial preview: {len(files) - len(seen)} files without excerpts; "
                  f"{missing} known hunks omitted, {clipped} clipped"
                  + ("; scan capped, more may exist" if incomplete else "") + "]")
    return result


def next_hunk(data: bytes, shown: list[str], file: tuple[int, str], budget: int, count: int) -> int | None:
    """Suggest a later hunk only when it can show a complete, unseen edit."""
    if b"\ndiff --git " in data:  # type change: don't treat another patch's headers as edits
        return None
    number, path = file
    seen = set(shown)
    # The first hunk would replay the start of the file. Reserve the
    # selector's heading and line budget when checking later hunks.
    parts = HUNKS.split(data.decode(errors="replace"))
    for i, part in enumerate(parts[2:], 2):
        room = budget - len(f"#{number} {json.dumps(path)} hunk {i} ...\n")
        for row in part.splitlines(keepends=True)[:count - 1]:
            # Neither the read cap nor a Unicode separator ends a Git line.
            if not row.endswith("\n"):
                break
            line = row.rstrip("\r\n")
            room -= len(line.encode()) + 1
            if room < 0:
                break
            if line.startswith(("+", "-")) and line[1:].strip() and line not in seen:
                return i
    return None


def preview(args: list[str]) -> str:
    if args == ["selected"]:
        args = selected_revision()
    target = hunk = None
    page = 1
    if "file" in args or "page" in args:
        if not re.fullmatch(SELECTOR, " ".join(args), re.ASCII):
            raise ValueError("Expected [scope] page N or [scope] file N [hunk M].")
        if "page" in args:
            page = int(args[-1])
            args = args[:-2]
        else:
            pos = args.index("file")
            target = int(args[pos + 1])
            if len(args) > pos + 2:
                hunk = int(args[pos + 3])
            args = args[:pos]
    lane = args[:1] == ["lane"]
    if lane and any(key in ENV for key in (
        "GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE",
        "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE",
    )):
        raise ValueError("Review a lane without Git repository or index overrides.")
    sections = []
    selected_scopes = enter_scopes(args)
    local = local_paths(require_merged=lane) if not args or lane else {}
    if not args:
        sections.append(("untracked", [], local["untracked"]))
    for label, diff in selected_scopes:
        diff += ["--no-ext-diff", "--no-textconv", "--no-color", "--no-renames",
                 "--ignore-submodules=dirty", "--submodule=short"]
        paths = local[label] if label in local else names(*diff, "--name-only", "-z", "--", ".")
        sections.append((label, diff, paths))
    if lane:
        sections.append(("untracked", [], local["untracked"]))

    summary, patches = [], []
    offset = 0
    start = (page - 1) * PAGE_SIZE
    pages = 1
    for label, diff, paths in sections:
        if not paths:
            continue
        safe = sorted((p for p in paths if not SENSITIVE.search(p)), key=lambda p: bool(GENERATED.search(p)))
        ordered = sorted(paths)
        leaves = [p for p in safe if not diff or not overlaps_directory(p, ordered)]
        pages = max(pages, (len(leaves) + PAGE_SIZE - 1) // PAGE_SIZE)
        selected = list(enumerate(leaves[start:start + PAGE_SIZE], offset + start + 1))
        if target:
            selected = [(target, leaves[target - offset - 1])] if offset < target <= offset + len(leaves) else []
        offset += len(leaves)
        if (target or page > 1) and not selected:
            continue
        index = ", ".join(f"#{i} {json.dumps(p)}" for i, p in selected)
        summary.append(f"{label}: {len(paths)} paths, {len(paths) - len(safe)} sensitive omitted. "
                       + index[:900] + (" … [partial list]" if len(index) > 900 else ""))
        if len(safe) > len(leaves):
            summary.append(f"[partial preview: skipped {len(safe) - len(leaves)} overlapping directory paths]")
        if len(leaves) > len(selected):
            summary.append(f"[partial preview: {len(leaves) - len(selected)} other paths omitted]")
        if selected:
            patches.append((label, diff, selected))
    if target and not patches:
        raise ValueError("File number not in scope.")
    if page > pages:
        raise ValueError("Page number not in scope.")
    if pages > 1 and not target:
        command = " ".join(["/review", *args, "page", str(page + 1)])
        next_page = f"; next: {command}" if page < pages else ""
        summary.insert(0, f"[page {page}/{pages} per section{next_page}]")
    if not summary:
        return "No changes in scope."

    # Reserve room for every section, even if the first contains a generated file.
    available = min(7600, 11800 - len("\n".join(summary).encode()) - 200 * len(patches))
    for label, diff, selected in patches:
        budget = available // len(patches)
        count = 180 // len(patches)
        summary.append(f"--- {label} ---")
        if hunk:
            summary.extend(excerpts(diff, selected, budget, count, hunk, {}))
            continue
        cached = {}
        # A single tracked file already gets the whole preview. Look a
        # little farther in the same Git read for a useful hunk selector.
        follow = len(patches) == len(selected) == 1 and bool(diff) and (target is not None or page == pages)
        if diff and len(selected) > 1:
            data, cached = batch_patches(diff, [p for _, p in selected])
        elif diff:
            data = git(*diff, "--unified=1", "--patch", "--", selected[0][1], limit=8192 if follow else budget)
        else:
            data = b""
            for _, path in selected:
                data += f"\n+++ {json.dumps(path)}\n".encode()
                data += untracked_sample(path, cached)
                if len(data) > budget:
                    break
        lines = data[:budget].decode(errors="replace").splitlines()
        if len(data) > budget or len(lines) > count:
            if len(selected) > 1:
                summary.extend(excerpts(diff, selected, budget, count, None, cached))
                continue
            summary.extend(lines[:count])
            if follow and (more := next_hunk(data, lines[:count], selected[0], budget, count)):
                command = " ".join(["/review", *args, "file", str(selected[0][0]), "hunk", str(more)])
                summary.append(f"[partial preview: clipped; next: {command}]")
            else:
                summary.append("[partial preview: remaining lines or hunks omitted]")
        else:
            summary.extend(lines)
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
