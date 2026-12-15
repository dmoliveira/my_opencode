"""Replay first-parent review previews locally. Report counts, never patch text."""

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lean_review as review


def coverage(text: str) -> tuple[int, int]:
    """Count file sections with a visible +/- line, excluding diff headers."""
    files = set()
    current = None
    changes = 0
    for line in text.splitlines():
        if line.startswith("diff --git "):
            current = line
        elif match := re.match(r'^#(\d+) ".*" hunk \d+', line):
            current = match[1]
        elif current and line.startswith(("+", "-")) and not line.startswith(("+++ ", "--- ")):
            files.add(current)
            changes += 1
    return len(files), changes


def replay(tip: str, count: int, pages: int) -> dict:
    commits = review.git("rev-list", "--first-parent", f"--max-count={count}", tip, "--", ".")
    durations = []
    calls = []
    files = lines = size = 0
    for commit in commits.decode().splitlines():
        for page in range(1, pages + 1):
            args = ["commit", commit] + (["page", str(page)] if page > 1 else [])
            with patch.object(review, "git", wraps=review.git) as git:
                start = time.monotonic()
                text = review.preview(args)
                durations.append((time.monotonic() - start) * 1000)
                calls.append(git.call_count)
            length = len(text.encode())
            if length + 1 > 12000 or len(text.splitlines()) > 220:
                raise RuntimeError("Review exceeds the profile's output budget")
            shown, changed = coverage(text)
            files += shown
            lines += changed
            size += length
            # The continuation hint is a user command, not a pagination API.
            header = re.match(r"^\[page (\d+)/(\d+) per section[;\]]", text)
            if not header or int(header[1]) >= int(header[2]):
                break
    if not calls:
        raise ValueError("No commits to replay")
    return {
        "previews": len(calls), "git_calls": sum(calls), "max_git_calls": max(calls),
        "median_ms": round(statistics.median(durations), 1), "max_ms": round(max(durations), 1),
        "preview_bytes": size, "files_with_changes": files, "changed_lines": lines,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tip", required=True, help="local commit ID")
    parser.add_argument("--count", type=int, default=50, help="number of commits (1–200)")
    parser.add_argument("--pages", type=int, default=1, help="max pages per commit (1–10)")
    options = parser.parse_args()
    if not re.fullmatch("[a-fA-F0-9]{7,64}", options.tip):
        parser.error("expected a hex commit ID")
    if not 1 <= options.count <= 200 or not 1 <= options.pages <= 10:
        parser.error("use 1–200 commits and 1–10 pages")
    print(json.dumps(replay(options.tip, options.count, options.pages)))
