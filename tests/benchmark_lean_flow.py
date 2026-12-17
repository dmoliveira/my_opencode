"""Opt-in paired OpenCode runs on disposable repositories. Print counts, never answers."""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from benchmark_lean_v2 import (
    ROOT,
    measure,
    measure_turns,
    order_options,
    orders,
    record_pair,
)
from lean_context import cache_breakdown, load_profile

NO_SESSION_KEY = {"compatibility": {"supportsPromptCacheKey": False}}
FRESH = ("fresh", "fresh-code")
HOOKS = ("hook-route", "hook-report")
REPORTS = ("report", "compact-report", "mixed-report", "actions", "actions-report", "pr", "order")
TRIAGE = ("triage", "gap", "totals")
FOCUS = ("focus", "focus-fit", "focus-resume", "focus-owners", "continue", "group", "group-full")
INLINE = {"handoff": "file", "inline-cache": "stdin", "mixed-file": "file", "pr-file": "file"}
READERS = {"reader": "handoff", "reader-pr": "pr-file"}
READER_REPORTS = ("lane-tips", "checkout-summary", "checkout-remote", "merge-check", "ci-brief",
                  "doctor-brief", "diff-index", "diff-hunk", "diff-sides", "shrink-recovery")
BATCH_RECORDS = {
    "record-1.txt": (
        (b"task: demo/task_123\nbase: 302d4ec\nowned_paths: src/parse.py\nchanges: Reject blank records.\n"
         b"checks: python3 -m unittest tests.test_parse: 17 passed\nremaining: fixtures/blank.txt\n"),
        "demo/task_123 302d4ec 17 fixtures/blank.txt",
    ),
    "record-2.txt": (
        (b"task: demo/task_132\nbase: 302d4ce\nowned_paths: src/cli.py\nchanges: Report blank input.\n"
         b"decisions: Keep the parser exit code.\nremaining: fixtures/empty.txt\n"),
        "demo/task_132 302d4ce ? fixtures/empty.txt",
    ),
    "record-3.txt": (
        (b"task: demo/task_231\nbase: unknown\nowned_paths: docs/cli.md\nchanges: Update CLI examples.\n"
         b"checks: python3 -m unittest tests.test_examples: 7 passed\nremaining: docs/errors.md\n"),
        "demo/task_231 ? 7 docs/errors.md",
    ),
}
BATCH_QUESTION = (
    "In attachment order give only the scoped task ID, base, number of tests passed and remaining path "
    "for each record. Separate values with spaces. Use ? for missing or unknown values."
)
GUIDES = {"guide-2": 2, "guide-6": 6, "guide-18": 18, "guide-excerpt": 18}
LOOKUPS = {"related", "symbols", "resolve", *FOCUS, *TRIAGE, "receipt", *GUIDES}
SECTIONS = ("Mailbox backfill", "Index repair")
CASES = ("review", "checks", *REPORTS, "traceback", "outline", "definition", "sections", "related", "resolve",
         "callers", "together", "cache", "reuse", "turn-cache", *TRIAGE, "shrink", "ci", "matches",
         "symbols", *FOCUS, "receipt", *FRESH, *HOOKS, *INLINE, *READERS, "reader-batch", *READER_REPORTS,
         *GUIDES, "skills", "parallel")
EXACT_ANSWERS = {"callers", "together", "cache", "reuse", "turn-cache", "shrink", "ci", "matches", "sections",
                 *REPORTS, *FRESH, *INLINE}
SOURCE = {
    "expiry.py": ("EXPIRY_DAYS = 14\n", "EXPIRY_DAYS = 21\n"),
    "refresh.py": ("REFRESH_SECONDS = 90\n", "REFRESH_SECONDS = 45\n"),
}


def fixture_env() -> dict[str, str]:
    # Keep both Git commands and their checkers inside the disposable fixture.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_EDITOR="true",
               GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1")
    return env


def run(root: Path, *cmd: str, **overrides: str) -> bytes:
    env = fixture_env()
    env.update(overrides)
    return subprocess.check_output(
        cmd, cwd=root, stdin=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=20, env=env,
    )


def git(root: Path, *args: str, **overrides: str) -> bytes:
    # Disposable fixtures don't need a maintenance subprocess after each commit.
    return run(root, "git", "--no-pager", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false",
               "-c", "maintenance.auto=false", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
               *args, **overrides)


def probe_outputs(project: Path, commands: tuple[str, ...] | list[str]) -> list[bytes]:
    """Run independent, read-only fixture probes. Preserve command order, including errors."""
    def probe(command: str) -> bytes:
        return run(project, sys.executable, *shlex.split(command)[1:])

    if len(commands) == 1:
        return [probe(commands[0])]
    with ThreadPoolExecutor(max_workers=4) as workers:
        return list(workers.map(probe, commands))


def home(root: Path, name: str, actions: list[str], *, lean: bool = False, commands: tuple[str, ...] = (),
         omit_key_for: str | None = None) -> Path:
    directory = root / name
    config = directory / ".config/opencode/opencode.json"
    config.parent.mkdir(parents=True)
    rules = [{"action": "*", "resource": "*", "effect": "deny"}]
    rules.extend({"action": action, "resource": "*", "effect": "allow"} for action in actions)
    rules.extend({"action": "shell", "resource": cmd, "effect": "allow"} for cmd in commands)
    native = load_profile()
    if lean:
        rules.extend(r for r in native["permissions"] if r["action"] == "skill")
    profile = {"permissions": rules, "tool_output": native["tool_output"]}
    if omit_key_for:
        profile["providers"] = {"openai": {"models": {omit_key_for: NO_SESSION_KEY}}}
    config.write_text(json.dumps(profile))
    return directory


def failing_suite(root: Path) -> bytes:
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-m", "unittest", "discover"], cwd=root,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=10, check=False,
    )
    if result.returncode != 1:
        raise RuntimeError("expected a failing unittest fixture")
    return result.stdout


def probe_suite(root: Path) -> bytes:
    """A passing test exercises negative probes alongside a real error, failure and skip."""
    (root / "test_queue.py").write_text(
        "import unittest\n"
        "class Queue(unittest.TestCase):\n"
        "    def test_probes(self):\n"
        "        for name in ('read', 'write', 'merge', 'export'):\n"
        "            for fault in ('empty_header', 'stale_key', 'missing_record', 'duplicate_tag'):\n"
        "                print(f'error: {name} rejected sample: {fault}', flush=True)\n"
        "                print(f'warning: {name} fixture rollback after {fault}', flush=True)\n"
        "    def test_resume(self): raise ValueError('invalid_cursor')\n"
        "    def test_publish(self): self.fail('stale_revision')\n"
        "    @unittest.skip('offline')\n"
        "    def test_remote(self): pass\n"
    )
    full = failing_suite(root)
    if b"FAILED (failures=1, errors=1, skipped=1)" not in full:
        raise RuntimeError("unexpected mixed unittest fixture")
    return full


def report_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    full = probe_suite(root)
    log = root / "suite.log"
    log.write_bytes(full)
    views = [run(root, sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--from-log", str(log),
                 "--view", view, "--max-bytes", "2400") for view in ("checks", "unittest")]
    markers = (b"ERROR: test_resume", b"invalid_cursor", b"FAIL: test_publish", b"stale_revision",
               b"Ran 4 tests", b"skipped=1")
    if (log.read_bytes() != full or any(marker not in data for data in views for marker in markers)
            or b"empty_header" not in views[0] or b"empty_header" in views[1]):
        raise RuntimeError("unexpected unittest projections; check the shared runner")
    return *views, (
        "From the unittest report, give the ERROR method and its one-word exception message, "
        "the FAIL method and its one-word assertion message, then the test count run and count skipped. "
        "Reply with just those six values separated by spaces."
    ), ("test_resume invalid_cursor test_publish stale_revision 4 1",)


def mixed_check(root: Path, source: str) -> tuple[bytes, Path]:
    """Capture a real partial check between independent synthetic build errors."""
    git(root, "init", "-q", "-b", "main")
    scripts, tests = root / "scripts", root / "tests"
    scripts.mkdir()
    tests.mkdir()
    (tests / "__init__.py").touch()
    for name in ("check_changed.py", "isolated_unittest.py"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    git(root, "add", "--", "scripts", "tests")
    git(root, "commit", "-qm", "base")
    (tests / "test_inventory.py").write_text(source)
    result = subprocess.run(
        [sys.executable, "-I", "-B", "scripts/check_changed.py", "--base", "HEAD"], cwd=root,
        env=dict(os.environ, TMPDIR=str(root), GIT_EDITOR="true", GIT_TERMINAL_PROMPT="0"),
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20, check=False,
    )
    logs = list(root.glob("opencode-check-*.log"))
    if (result.returncode != 1 or len(logs) != 1 or logs[0].is_symlink()
            or f"Partial failure; full log: {logs[0]}\n".encode() not in result.stdout
            or b"inventory probe" in result.stdout or b"inventory probe" not in logs[0].read_bytes()):
        raise RuntimeError("expected a clipped check with one recoverable unittest log")
    return b"src/queue.c:37: error: invalid_bucket\n" + result.stdout + b"cleanup: error: stale_cursor\n", logs[0]


def traceback_inputs(root: Path, shared: Path, *, case: str = "traceback") -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """One real unittest run supplies both arms, including the subtest ordering."""
    cases = [
        ("dashboard", "summary", "overview"), ("docs", "guide", "manual"),
        ("audit", "policy", "access"), ("lean", "lean-refresh", "legacy-setup"),
        ("gateway", "inspect", "status"), ("checks", "validate", "verify"), ("tools", "list", "catalog"),
    ]
    noise = '        print("inventory probe " * 100, flush=True)\n' if case == "mixed-report" else ""
    source = (
        "import unittest\nclass Commands(unittest.TestCase):\n"
        "    def test_inventory(self):\n"
        f"{noise}"
        f"        for profile, actual, expected in {cases!r}:\n"
        "            with self.subTest(profile=profile):\n"
        "                self.assertSetEqual({actual}, {expected})\n"
    )
    if case == "mixed-report":
        full, inner = mixed_check(root, source)
    else:
        (root / "test_inventory.py").write_text(source)
        full = failing_suite(root)
    if full.count(b"\nFAIL: ") != len(cases):
        raise RuntimeError("unexpected unittest failure fixture")
    log = root / "suite.log"
    log.write_bytes(full)
    replay = (sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--from-log", str(log))
    if case != "traceback":
        # Compare two complete presentations. A clipped baseline would be
        # missing the very facts the model is asked to retrieve.
        view_name = "checks" if case == "mixed-report" else "unittest"
        views = [run(root, *replay, "--view", view_name, "--max-bytes", str(n)) for n in (len(full), 1200)]
        if not len(views[1]) <= 1200 < len(views[0]) or log.read_bytes() != full:
            raise RuntimeError("unexpected unittest report sizes or log change")
        for view in views:
            blocks = view.decode().split("\n#")[1:]
            if len(blocks) != len(cases) or b"FAILED (failures=7)" not in view:
                raise RuntimeError("incomplete unittest report; check the shared runner")
            for i, (block, (profile, first, second)) in enumerate(zip(blocks, cases, strict=True), 1):
                if (not block.startswith(f"{i} FAIL: test_inventory (profile='{profile}')\n")
                        or re.findall(r"^'([^']+)'$", block, re.MULTILINE) != [first, second]):
                    raise RuntimeError("unittest report lost a subtest or set difference")
        if case == "mixed-report":
            markers = (f"Partial failure; full log: {inner}".encode(), b"invalid_bucket", b"stale_cursor")
            if any(view.count(marker) != 1 for view in views for marker in markers):
                raise RuntimeError("mixed checks lost the recovery path or an independent error")
            return *views, (
                "Give the basename of the partial failure's full log, the queue.c error code, the cleanup error "
                "code, the number of failures, then for failure #4 its profile, first-set-only item and "
                "second-set-only item. Reply with just these seven values separated by spaces."
            ), (inner.name, "invalid_bucket", "stale_cursor", str(len(cases)), *cases[3])
        return *views, (
            "For failures #2, #4 and #6 in that order, give each profile, the item only in the first set, "
            "then the item only in the second set. Reply with just the nine values separated by spaces."
        ), tuple(" ".join(cases[i - 1]) for i in (2, 4, 6))
    detail = run(root, *replay, "--failure", "4", "--max-bytes", "1200")
    if (log.read_bytes() != full or detail.count(b"FAIL: ") != 1
            or not all(f"'{value}'".encode() in detail for value in cases[3])):
        raise RuntimeError("selected failure disagrees with the fixture")
    return full, detail, (
        "For failure #4 in report order, give the profile, the item only in the first set, then the item "
        "only in the second set. Reply with just these three values separated by spaces."
    ), (" ".join(cases[3]),)


def caller_inputs(root: Path, *, together: bool) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Both presentations contain every owner and count needed for the same question."""
    git(root, "init", "-q", "-b", "main")
    cases = [
        ("single_booking", "hold"), ("repeated_booking", "hold hold"),
        ("cancel", "hold undo"), ("missing_booking", "undo"),
        ("partial_rollback", "hold hold undo"), ("double_release", "undo undo"),
        ("over_capacity", "hold"), ("retry_after_release", "hold undo hold undo"),
    ]
    file = root / "test_stock.py"
    lines = ["from stock import reserve as hold, release as undo", "", "class StockTests:"]
    for name, calls in cases:
        lines.append(f"    def test_{name}(self):")
        lines.extend(f"        {call}('sku')" for call in calls.split())
    file.write_text("\n".join(lines) + "\n")
    cli = (sys.executable, "-B", str(ROOT / "scripts/code_context.py"))
    aliases = {"reserve": "hold", "release": "undo"}
    old = b"".join(run(root, *cli, "symbol", key) for key in aliases)
    old += run(root, *cli, "outline", file.name)
    flags = ["--together"] if together else []
    new = run(root, *cli, "callers", *aliases, *flags)
    rows = new.decode().splitlines()
    for key, alias in aliases.items():
        sites = sum(calls.split().count(alias) for _, calls in cases)
        if old.count(f"test ref {key}\n".encode()) != sites:
            raise RuntimeError("reference fixture lost call sites")
    for name, calls in cases:
        sites = calls.split()
        expected = [f"{key} x{sites.count(alias)}" for key, alias in aliases.items() if alias in sites]
        if together:
            expected = [", ".join(expected)] if len(expected) == len(aliases) else []
        prefix = f"StockTests.test_{name} -> "
        actual = [line.split(prefix)[1] for line in rows if prefix in line]
        if f"def test_{name}(".encode() not in old or sorted(actual) != sorted(expected):
            raise RuntimeError("caller fixture disagrees with the test inventory")
    return old, new, (
        "Which tests call both reserve and release? All refs are calls, one per line. Ignore imports. "
        "Reply in source order, one line per match, with just the unqualified method name, reserve count "
        "and release count separated by spaces."
    ), ("test_cancel 1 1", "test_partial_rollback 2 1", "test_retry_after_release 2 2")


def cache_views(root: Path, shared: Path, data: dict, verdict: int, *, by_order: bool = False) -> tuple[bytes, bytes]:
    path = root / "usage.json"
    path.write_text(json.dumps(data))
    outputs = []
    # Per-trial deltas are present in the full report, not the ordinary compact verdict.
    views = ((), ("--brief", "--by-order")) if by_order else (("--compact",), ("--brief",))
    for view in views:
        result = subprocess.run(
            [sys.executable, "-B", str(shared / "scripts/evaluate_efficiency.py"), *view,
             "--strict-tasks", "--zero-cost-unknown", "--input", str(path)],
            cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=10, check=False,
        )
        if result.returncode != verdict:
            raise RuntimeError("unexpected cache verdict; check the shared evaluator")
        outputs.append(result.stdout)
    return outputs[0], outputs[1]


def order_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Replay both focus-fit orders, including the trial where fewer reads outweighed savings."""
    def row(order, first, second, reads, completion, calls, seconds):
        return {
            "task_id": f"lookup:{order}-first", "passed": True, "turns": 2,
            "session_prompts": [[[first, 0], [second, reads]]], "prompt_tokens": first + second,
            "cached_prompt_tokens": reads, "completion_tokens": completion,
            "tool_calls": calls, "elapsed_seconds": seconds,
        }

    full, brief = cache_views(root, shared, {
        "baseline": [row("baseline", 1491, 2551, 1408, 150, 3, 10.561),
                     row("candidate", 1491, 2551, 1408, 150, 3, 12.476)],
        "candidate": [row("baseline", 1439, 2186, 0, 61, 1, 8.666),
                      row("candidate", 1439, 2186, 1280, 61, 1, 7.441)],
    }, 1, by_order=True)
    if (not all(b"task_uncached_prompt_regression" in output for output in (full, brief))
            or not all(item in brief for item in (b"prompt -417/-417", b"reads -1408/-128",
                                                  b"uncached +991/-289 (1 opposite)"))):
        raise RuntimeError("order comparison lost trial evidence")
    return full, brief, (
        "Give the strict verdict (PASS or FAIL), then candidate-minus-baseline changes in prompt tokens, "
        "cached prompt tokens and uncached prompt tokens. For each metric give baseline-first then "
        "candidate-first. Reply with just the verdict and six signed integers separated by spaces."
    ), ("FAIL -417 -417 -1408 -128 +991 -289",)


def cache_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Replay measured two-turn counts with synthetic IDs and no prompt text."""
    def row(index: int, prompt: int, reads: int, seconds: float) -> dict:
        return {
            "task_id": f"trial-{index}", "turns": 2, "passed": True, "prompt_tokens": prompt,
            "cached_prompt_tokens": reads, "completion_tokens": 47, "tool_calls": 1, "elapsed_seconds": seconds,
            "initial_prompt_tokens": 1261 + 2 * index, "initial_cached_prompt_tokens": 0,
        }

    outputs = cache_views(root, shared, {
        "baseline": [row(0, 2912, 1152, 4.899), row(1, 2916, 1152, 5.498)],
        "candidate": [row(0, 2637, 0, 4.789), row(1, 2641, 1152, 4.810)],
    }, 1)
    if not all(b"task_uncached_prompt_regression" in output for output in outputs):
        raise RuntimeError("expected a strict cache regression; check the shared evaluator")
    return *outputs, (
        "Give the strict verdict (PASS or FAIL), then candidate-minus-baseline follow-up changes in "
        "prompt tokens, cache reads and uncached input, then the largest individual uncached increase. "
        "Reply with just the verdict and four signed integers separated by spaces."
    ), ("FAIL -550 -1152 +602 +877",)


def followup_inputs(case: str, root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Replay measured lookup counters, preserving the original user message boundaries."""
    def row(index: int, steps: list[list[int]], completion: int, calls: int) -> dict:
        return {
            "task_id": f"lookup-{index}", "turns": len(steps), "passed": True, "session_prompts": [steps],
            "prompt_tokens": sum(p for p, _ in steps), "cached_prompt_tokens": sum(r for _, r in steps),
            "completion_tokens": completion, "tool_calls": calls,
        }

    if case == "turn-cache":
        # In the two continue trials, the zero read moved from the tool result to the resumption.
        data = {
            "baseline": [dict(row(i, [[1408, 0], [2031, 1280], [2086, 1920]], 48, 1),
                              user_turn_steps=[2, 1], elapsed_seconds=seconds)
                         for i, seconds in enumerate((7.394, 7.353))],
            "candidate": [dict(row(i, [[1420, 0], [1616, tool], [1671, resume]], 60, 1),
                               user_turn_steps=[2, 1], elapsed_seconds=seconds)
                          for i, (tool, resume, seconds) in enumerate(((0, 1536, 7.753), (1280, 0, 7.852)))],
        }
        verdict, second, expected = 1, "resumed", [-1280, 450, -2304, 1474]
    else:
        data = {
            "baseline": [row(i, [[1491, 0], [1573, 1408], [1725, last]], 79, 2) for i, last in enumerate((1408, 0))],
            "candidate": [row(i, [[1454, 0], [1600, 1280]], 41, 1) for i in range(2)],
        }
        verdict, second, expected = 0, "extra", [-256, 310, -1408, -2042]
    compact, brief = cache_views(root, shared, data, verdict)
    groups = json.loads(compact)["comparison"].get("followups", {})
    changes = [groups.get(group, {}).get(key) for group in ("paired", second)
               for key in ("cached_prompt_tokens", "uncached_prompt_tokens")]
    if changes != expected or not all(f"{n:+}".encode() in brief for n in changes):
        raise RuntimeError("missing request-level cache breakdown; update the shared evaluator")
    return compact, brief, (
        "Give candidate-minus-baseline changes in cache-read tokens and uncached input tokens for "
        f"paired follow-ups, then the same two changes for {second} follow-ups. "
        "Reply with just the four signed integers in that order, separated by spaces."
    ), (" ".join(f"{n:+}" for n in expected),)


def shrink_inputs(*, recovery: bool = False) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Preserve measured drops and positions; interpolate ordinary increases."""
    steps = [{"prompt": 71700 if recovery else 57700, "cacheRead": 5120, "primary": "compaction"}]

    def grow(count: int, last: int) -> None:
        start = steps[-1]["prompt"]
        for n in range(1, count + 1):
            steps.append({"prompt": start + (last - start) * n // count,
                          "cacheRead": steps[-1]["prompt"] // 128 * 128, "primary": "shell"})

    if recovery:
        grow(23, 118612)
        steps.append({"prompt": 116751, "cacheRead": 0, "primary": "reasoning"})
        steps.append({"prompt": 123899, "cacheRead": 116748, "primary": "shell"})
        grow(31, 177808)
        steps.append({"prompt": 167421, "cacheRead": 4864, "primary": "chat"})
        steps.append({"prompt": 172318, "cacheRead": 167418, "primary": "shell"})
        # Synthetic controls: a continuing gap, a larger unrelated gap and a terminal drop.
        steps.extend([
            {"prompt": 171000, "cacheRead": 65536, "primary": "chat"},
            {"prompt": 175500, "cacheRead": 166000, "primary": "shell"},
            {"prompt": 176000, "cacheRead": 128000, "primary": "shell"},
            {"prompt": 174900, "cacheRead": 120000, "primary": "chat"},
        ])
    else:
        for count, last, smaller, primary in ((32, 132108, 123867, "chat"), (36, 182519, 174120, "reasoning")):
            grow(count, last)
            steps.append({"prompt": smaller, "cacheRead": 4864, "primary": primary})
    rows = ["step prompt cache_read uncached primary"]
    for index, step in enumerate(steps, 1):
        size, read = step["prompt"], step["cacheRead"]
        rows.append(f"{index} {size} {read} {size - read} {step['primary']}")
    table = ("\n".join(rows) + "\n").encode()
    summary = ("\n".join(cache_breakdown(steps)) + "\n").encode()
    if recovery:
        if (b"peak 162,557 at step 58" not in summary or b"read 4,864; next read 167,418" not in summary
                or b"3/4 comparable; max gap 5,000 after step 60" not in summary):
            raise RuntimeError("shrink summary lost the peak read or immediate follow-up coverage")
        return table, summary, (
            "Consider prompt shrinks with at least 2048 uncached tokens. Give the shrink step with the most "
            "uncached tokens and the next step's cache read. Then give the count of such shrinks followed "
            "immediately by a non-shrinking step, the largest gap on those follow-ups (shrunk prompt minus "
            "next read, floor zero), and the shrink step before that gap. "
            "Reply with just five integers without commas, separated by spaces."
        ), ("58 167418 3 5000 60",)
    return table, summary, (
        "For steps whose prompt shrank versus the previous step, give the count and total uncached input. "
        "Then give the step number, uncached input and cache read for the largest uncached input among them. "
        "Reply with just five integers without commas, separated by spaces."
    ), ("2 288259 71 169256 4864",)


def action_reports(root: Path) -> list[str]:
    """Wrap a local unittest failure and a failed JSON check in distinct Actions steps."""
    report = {
        "result": "FAIL",
        "checks": [{"result": "FAIL", "problems": ["nested_only"], "stdout": "retry queued " * 30}],
        "warnings": [f"optional transport {i} unavailable" for i in range(12)],
        "problem_count": 2,
        "problems": ["orphan_route", "stale_binding"],
        "profile": "full",
    }
    rows = []
    for job, step, data in (("install", "Inspect routes", json.dumps(report, indent=2)),
                            ("unit", "Test queue", probe_suite(root).decode())):
        lines = [*data.splitlines(), f"make: *** [{job}] Error 1", "##[error]Process completed with exit code 2."]
        rows.extend(f"{job}\t{step}\t2026-08-10T14:36:09.{i:07}Z {line}" for i, line in enumerate(lines))
    return rows


def pr_snapshot() -> str:
    """One synthetic gh pr view response, with two different jobs named package."""
    base = "f742901a" + "63a0" * 8
    head = "4c38bd71" + "bea0" * 8
    checks = []
    for job, name in enumerate(("lint", "docs", "unit", "package", "web", "build", "mac", "package", "windows"), 311):
        checks.append({
            "__typename": "CheckRun", "name": name, "status": "COMPLETED", "workflowName": "CI",
            "conclusion": "FAILURE" if job == 318 else "SUCCESS",
            "detailsUrl": f"https://github.com/example/queue/actions/runs/752/job/{job}",
            "startedAt": "2026-08-10T12:45:10Z", "completedAt": "2026-08-10T12:46:31Z",
        })
    checks.append({"__typename": "StatusContext", "context": "attestation", "state": "PENDING"})
    return json.dumps({
        "number": 84, "state": "OPEN", "isDraft": False, "mergeStateStatus": "BLOCKED",
        "reviewDecision": "CHANGES_REQUESTED", "baseRefName": "main", "baseRefOid": base,
        "headRefName": "queue", "headRefOid": head, "mergeCommit": None, "statusCheckRollup": checks,
        "commits": [{"oid": "e" * 40, "messageHeadline": "Repair earlier lint failure"},
                    {"oid": head, "messageHeadline": "Document the queue contract"}],
        "changedFiles": 3, "files": [{"path": name, "additions": 8, "deletions": 4, "changeType": "MODIFIED"}
                                      for name in ("src/queue.py", "docs/queue.md", "README.md")],
    }, separators=(",", ":"), sort_keys=True)


def log_inputs(case: str, root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Compare two presentations of one completed local log, with no network or rerun."""
    log = root / "results.log"
    view = case
    if case == "ci":
        names = ["build", "smoke", "unit", "lint", "docs", "contracts", "typecheck", "package"]
        rows = []
        for tick in range(9):
            rows.append("Refreshing checks status every 20 seconds. Press Ctrl+C to quit.\n")
            for index, name in enumerate(names):
                status = "pending" if tick <= index else "fail" if index in (2, 6) else "pass"
                rows.append(f"{name}\t{status}\t{index + 1}s\thttps://example.test/jobs/{101 + index}\t")
        question = ("Which checks failed at the last snapshot? Return just each failed check name "
                    "and numeric job ID in ascending ID order, separated by spaces.")
        expected = "unit 103 typecheck 107"
        markers = (b"fail unit", b"/103", b"fail typecheck", b"/107")
    elif case == "pr":
        rows = [pr_snapshot()]
        question = ("Give the first eight hex digits of the base then head commit, the review decision, "
                    "failed check name and numeric job ID, pending external check name, number of changed files "
                    "and the changed Python path. Reply with only these eight values separated by spaces.")
        expected = "f742901a 4c38bd71 CHANGES_REQUESTED package 318 attestation 3 src/queue.py"
        markers = (b'base "main" f742901a', b'head "queue" 4c38bd71', b"review=CHANGES_REQUESTED",
                   b'FAILURE "package"', b'/job/318"', b'PENDING "attestation"', b"Paths returned: 3/3", b"src/queue.py")
    elif case == "actions-report":
        rows = action_reports(root)
        view = "actions"
        question = ("Give the install report's two top-level problems in order, then the unittest ERROR method "
                    "and exception message, the FAIL method and assertion message, tests run and tests skipped. "
                    "Use just the eight values separated by spaces, with unqualified method names.")
        expected = "orphan_route stale_binding test_resume invalid_cursor test_publish stale_revision 4 1"
        markers = (b"install / Inspect routes", b"orphan_route", b"stale_binding", b"unit / Test queue",
                   b"ERROR: test_resume", b"invalid_cursor", b"FAIL: test_publish", b"stale_revision",
                   b"Ran 4 tests", b"skipped=1")
    elif case == "actions":
        rows = []
        for job, phase, caller, helper, exception, code in (
            ("api", "drain", 274, 83, "TimeoutError", 1),
            ("worker", "restore", 318, 96, "ValueError", 2),
        ):
            source = f"/home/runner/work/queue/queue/test/{job}.py"
            wait = source if job == "api" else "/home/runner/work/queue/queue/src/routes.py"
            output = [
                "##[group]Run integration checks", "##[endgroup]",
                f"> python3 test/{job}.py --phase setup",
                *(f"PASS: checked route {i} with the default policy" for i in range(28)),
                f"> python3 test/{job}.py --phase {phase}", "",
                "Traceback (most recent call last):",
                f'  File "{source}", line 406, in main', "    run_checks()",
                f'  File "{source}", line {caller}, in check_{phase}', "    wait_for_route()",
                f'  File "{wait}", line {helper}, in wait_for_route', "    raise problem",
                f"{exception}: no matching route", f"##[error]Process completed with exit code {code}.",
            ]
            rows.extend(f"{job}\tCheck queue routes\t2026-08-10T14:36:{i:02}.1234567Z {line}"
                        for i, line in enumerate(output))
        question = ("For api then worker give the failing command's --phase value, the function that directly "
                    "called wait_for_route, that caller's line number, the line number inside wait_for_route, "
                    "the exception class and the process exit code. Reply with just the twelve values in order, "
                    "separated by spaces.")
        expected = "drain check_drain 274 83 TimeoutError 1 restore check_restore 318 96 ValueError 2"
        markers = (b"api / Check queue routes", b"--phase drain", b"274, in check_drain", b"83, in wait_for_route",
                   b"TimeoutError:", b"exit code 1.", b"worker / Check queue routes", b"--phase restore",
                   b"318, in check_restore", b"96, in wait_for_route", b"ValueError:", b"exit code 2.")
    else:
        rows = [f"src/module_{i:02d}.py:{20 + i + j}:    validate(record_{j}, strict=True)"
                for i in range(24) for j in range(1 + i % 5)]
        question = ("For module_13.py and module_18.py give the first matching line and number of matches "
                    "for each. Reply with just the four integers in that order, separated by spaces.")
        expected = "33 4 38 4"
        markers = (b"module_13.py:33 (4)", b"module_18.py:38 (4)")
    data = ("\n".join(rows) + "\n").encode()
    log.write_bytes(data)
    cli = (sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--from-log", str(log))
    old = run(root, *cli, "--view", "raw", "--max-bytes", "12000")
    new = run(root, *cli, "--view", view, "--max-bytes", "1200")
    if old != data or log.read_bytes() != data or not all(m in new for m in markers):
        raise RuntimeError("log comparison lost required evidence")
    return old, new, question, (expected,)


def diff_index_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Compare all hunk samples with an index and one exact jump in the same saved patch."""
    git(root, "init", "-q", "-b", "main", "--template=")
    profiles = root / "profiles"
    profiles.mkdir()
    names = ("billing", "dispatch", "export", "index", "queue", "reports", "search", "sync")
    for i, name in enumerate(names):
        lines = [f"[worker.{name}]", f"threads = {2 + i}", f"batch = {10 * i + 5}", "enabled = true", "",
                 "[sources]", *(f"{source} = true" for source in names[:i + 1]), "",
                 "[retry]", f"seconds = {40 + 2 * i}", f"attempts = {1 + i}"]
        (profiles / f"{name}.toml").write_text("\n".join(lines) + "\n")
    git(root, "add", "--", "profiles")
    for i, name in enumerate(names):
        path = profiles / f"{name}.toml"
        lines = path.read_text().splitlines()
        lines[1:2] = [f"threads = {4 + i}", f"priority = {10 + i}", f"limit = {i + 5}"]
        lines[-2] = f"seconds = {20 + 3 * i}"
        path.write_text("\n".join(lines) + "\n")
    patch = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=1", "--", "profiles")
    log = root / "patch.log"
    log.write_bytes(patch)
    replay = (sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--from-log", str(log))
    full = run(root, *replay, "--view", "diff", "--max-bytes", "12000")
    index = run(root, *replay, "--view", "diff", "--max-bytes", "1200")
    target = re.search(rb"(?m)^#(\d+) profiles/queue\.toml .*; (\d+):-13,3 \+15,3$", index)
    if not target or not index.startswith(b"Files: 8, hunks: 16 "):
        raise RuntimeError("missing queue hunk in diff index; check the shared runner")
    detail = run(root, *replay, "--diff-file", target[1].decode(), "--diff-start", target[2].decode(),
                 "--max-bytes", "1200")
    queue = b"diff --git a/profiles/queue.toml b/profiles/queue.toml\n"
    sample = full.partition(queue)[2].partition(b"\ndiff --git ")[0]
    section = patch.partition(queue)[2].partition(b"\ndiff --git ")[0]
    hunk = detail.partition(b"\n")[2]
    header = b"@@ -13,3 +15,3 @@"
    changes = b"-seconds = 48\n+seconds = 32"
    if (log.read_bytes() != patch or full.count(b"diff --git ") != 8 or full.count(b"\n@@ ") != 16
            or changes not in sample.partition(header)[2] or changes not in hunk
            or not hunk.startswith(header) or not section.endswith(hunk)):
        raise RuntimeError("diff replay lost required evidence")
    question = ("Give the total file and hunk counts. For the second hunk of profiles/queue.toml, give "
                "the old and new starting line numbers from the @@ header, then the old and new seconds values. "
                "Reply with just these six space-separated integers in order.")
    return full, index + b"\n" + detail, question, ("8 16 13 15 48 32",)


def diff_sides_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Read the same replacements from a complete patch or its four-line samples."""
    git(root, "init", "-q", "-b", "main", "--template=")
    capacities = {"export": (37, 52), "ingest": (24, 41), "retry": (58, 23)}
    other = ("delay", "threads", "backlog", "window", "queue", "batch", "retries")
    for version in (0, 1):
        for i, (name, values) in enumerate(capacities.items()):
            settings = [f"{key} = {13 * i + n + 8 * version}" for n, key in enumerate(other, 1)]
            (root / f"{name}.toml").write_text(
                f"[worker]\ncapacity = {values[version]}\n" + "\n".join(settings) + "\n"
            )
        if not version:
            git(root, "add", "--", ".")
    patch = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=1", "--", ".")
    log = root / "patch.log"
    log.write_bytes(patch)

    def replay(view: str) -> bytes:
        return run(root, sys.executable, "-B", str(shared / "scripts/agent_bash.py"),
                   "--from-log", str(log), "--view", view, "--max-bytes", "1200")

    with ThreadPoolExecutor(max_workers=2) as pool:
        full, sample = pool.map(replay, ("raw", "diff"))
    patches = full.split(b"diff --git ")[1:]
    if full != patch or log.read_bytes() != patch or len(patches) != len(capacities):
        raise RuntimeError("expected a complete saved Git patch in the raw view")
    sections = re.split(rb"(?m)(?=^#\d+ )", sample)[1:]
    if len(sections) != len(capacities):
        raise RuntimeError("missing numbered diff samples; update the shared runner")
    for i, (name, (old, new)) in enumerate(capacities.items(), 1):
        source = patches[i - 1].splitlines()
        changes = [line for line in source[5:] if line.startswith((b"+", b"-"))]
        rows = sections[i - 1].splitlines()
        if (len(changes) != 16 or changes[0] != f"-capacity = {old}".encode()
                or changes[8] != f"+capacity = {new}".encode() or not source[4].startswith(b"@@ ")
                or rows != [f"#{i} {name}.toml".encode(), source[4] + f" [#{i}@5; 12 more]".encode(),
                            *changes[:3], changes[8]]):
            raise RuntimeError("diff sample lost a replacement or the saved hunk location")
    question = ("For retry.toml, export.toml and ingest.toml, in that order, give the old and new capacity "
                "of each worker. Reply with just six space-separated integers in order.")
    return full, sample, question, ("58 23 37 52 24 41",)


def diff_hunk_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Start at the same patch row; only the candidate stops before the next hunk."""
    git(root, "init", "-q", "-b", "main", "--template=")
    path = root / "limits.toml"
    names = ("ingest", "render", "export", "publish", "retry", "verify")
    for updated in (False, True):
        blocks = []
        for i, name in enumerate(names):
            limit = 17 + 4 * i if updated else 13 + 3 * i
            window = 23 + 7 * i if updated else 15 + 8 * i
            blocks.append(f"[{name}]\npriority = {i + 1}\nlimit = {limit}\nwindow = {window}\n"
                          f'mode = "queue"\ntrack = true\nretries = {6 + i}\n')
        path.write_text("\n".join(blocks))
        if not updated:
            git(root, "add", "--", path.name)
    patch = git(root, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--unified=2", "--", path.name)
    log = root / "patch.log"
    log.write_bytes(patch)
    sections = re.split(rb"(?m)(?=^@@ )", patch)
    changes = b" [render]\n priority = 2\n-limit = 16\n-window = 23\n+limit = 21\n+window = 30\n"
    if len(sections) != len(names) + 1 or changes not in sections[2]:
        raise RuntimeError("expected a separate render hunk in the Git fixture")
    row = str(1 + len((sections[0] + sections[1]).splitlines()))

    def replay(selector: str) -> bytes:
        return run(root, sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--from-log", str(log),
                   "--diff-file", "1", selector, row, "--max-bytes", "1200")

    with ThreadPoolExecutor(max_workers=2) as pool:
        tail, focused = pool.map(replay, ("--diff-start", "--diff-hunk"))
    if (log.read_bytes() != patch or tail.partition(b"\n")[2] != b"".join(sections[2:]).rstrip(b"\n")
            or focused.partition(b"\n")[2] != sections[2].rstrip(b"\n")):
        raise RuntimeError("diff replay did not preserve the requested hunk boundaries")
    question = ("In [render], give the old and new limit, then the old and new window, then the unchanged "
                "priority. Reply with just these five space-separated integers in order.")
    return tail, focused, question, ("16 21 23 30 2",)


def ci_brief_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Hand off two completed watch logs, changing only the presentation."""
    names = ("build", "unit (3.12)", "unit (3.14)", "integration (linux)", "package", "package",
             "integration (macos)", "docs", "windows")
    reports = {"ci": [], "ci-brief": []}
    for pr, jobs in ((41, names[:-1]), (42, names)):
        log = root / f"pr-{pr}.log"
        rows = []
        for default, changes in (("pending", {206: "cancel"}), ("pass", {205: "fail", 209: "pending"})):
            for index, name in enumerate(jobs, 1):
                job = (pr - 40) * 100 + index
                state = changes.get(job, default)
                rows.append(f"{name}\t{state}\t{index}s\thttps://example.test/job/{job}\t\n")
        raw = "".join(rows).encode()
        log.write_bytes(raw)
        required = (b"8 checks (8 pass)",) if pr == 41 else (
            b"9 checks (1 fail, 1 pending, 7 pass)", b"fail package 5s https://example.test/job/205",
            b"pending windows 9s https://example.test/job/209",
            b"pass package 6s (earlier failure/cancel) https://example.test/job/206",
        )
        for view, records in reports.items():
            data = run(root, sys.executable, "-B", str(shared / "scripts/agent_bash.py"),
                       "--from-log", str(log), "--view", view, "--max-bytes", "1200")
            if (log.read_bytes() != raw or not all(marker in data for marker in required)
                    or (b"pass build " in data) != (view == "ci")):
                raise RuntimeError("CI handoff lost required evidence or did not suppress routine passes")
            records.append(f"PR {pr}\n".encode() + data)
    question = ("Give the number of checks currently passing on PR 41 then PR 42. For PR 42 also give "
                "the numeric job IDs for the failed check, the pending check, and the passing check with an "
                "earlier failure or cancellation, in that order. Reply with just five space-separated integers.")
    return b"\n".join(reports["ci"]), b"\n".join(reports["ci-brief"]), question, ("8 7 205 209 206",)


def section_inputs(root: Path, *, jobs: int | None = None) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Find two retry policies, ignoring a fenced example that reuses a title."""
    path = root / "operations.md"
    names = (
        "Provisioning", "Catalog update", "Index repair", "Cache refresh", "Catalog export",
        "Search rebuild", "Bulk labeling", "Billing audit", "Account sync", "Invoice delivery",
        "Archive export", "Plan update", "Queue cleanup", "Mailbox backfill", "Index migration",
        "Mailbox verification", "Backup verification", "Archive cleanup",
    )
    policies = {}
    values = {}
    for i, name in enumerate(names):
        attempts, pause = 2 + i % 5, 3 * (i + 1)
        policies[name] = (
            f"## {name}\n\nJob: {name.lower().replace(' ', '-')}.\n"
            "Record a checkpoint at the end of each completed batch.\n\n"
            f"### Retries\n\nAllow {attempts} attempts. Wait {pause} seconds between attempts.\n"
            "Stop immediately if the input is malformed. Resume at the last confirmed checkpoint."
        )
        values[name] = f"{attempts} {pause}"
    text = "# Operations\n\nRetired example:\n```md\n## Index repair\nAllow 9 attempts. Wait 80 seconds.\n```\n\n"
    if jobs is not None:
        # Keep the selected policies, line ranges and retired example fixed as the guide grows.
        names = (*reversed(SECTIONS), *(name for name in names if name not in SECTIONS))[:jobs]
    path.write_bytes((text + "\n\n".join(policies[name] for name in names) + "\n").encode())
    flags = ("--whole",) if jobs is not None else ()
    new = run(root, sys.executable, "-B", str(ROOT / "scripts/code_context.py"), "show", path.name, *SECTIONS, *flags)
    rows = [line for line in new.decode().splitlines() if not line.startswith("operations.md:")]
    if jobs is None:
        rows = [line.partition(": ")[2] for line in rows]
    if rows != [line for name in SECTIONS for line in policies[name].splitlines()]:
        raise RuntimeError("section fixture lost source or crossed a boundary")
    return path.read_bytes(), new, (
        "For Mailbox backfill then Index repair, give the allowed attempts and wait in seconds for each. "
        "Use the current policies. Reply with just the four integers in order, separated by spaces."
    ), tuple(values[name] for name in SECTIONS)


def lane_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Compare verified writer facts with the status and diff reads they replace."""
    parent = root / "parent"
    parent.mkdir()
    dates = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    git(parent, "init", "-q", "-b", "main", "--template=")
    git(parent, "commit", "-qm", "base", "--allow-empty", **dates)
    base = git(parent, "rev-parse", "HEAD").decode().strip()
    checker = [sys.executable, "-B", str(shared / "scripts/check_lanes.py"), "--verify", base]
    details, rows, heads = [], [], []
    # (committed files, extra untracked files, edit a committed path again)
    lanes = ((1, 1, False), (2, 1, True), (0, 2, False), (3, 0, False))
    for number, (count, new, overlap) in enumerate(lanes, 1):
        owned = f"area-{number}"
        writer = root / f"writer-{number}"
        git(parent, "worktree", "add", "-q", "-b", writer.name, str(writer), base)
        checker.extend(("--lane", str(writer), owned))
        (writer / owned).mkdir()
        for index in range(count):
            (writer / owned / f"file-{index}").write_text("committed\n")
        if count:
            git(writer, "add", "--", owned)
            git(writer, "commit", "-qm", "owned", **dates)
        if overlap:
            path = writer / owned / "file-0"
            path.write_text("staged\n")
            git(writer, "add", "--", owned)
            path.write_text("unstaged\n")
        for index in range(new):
            (writer / owned / f"new-{index}").touch()
        status = git(writer, "status", "--porcelain=v2", "--branch", "--no-ahead-behind",
                     "--no-renames", "--untracked-files=all", "--", ".")
        head = status.splitlines()[0].decode().removeprefix("# branch.oid ")
        paths = git(writer, "diff", "--name-only", "--no-renames", base, head, "--", ".")
        if len(paths.splitlines()) != count or len(status.splitlines()) != 2 + new + overlap:
            raise RuntimeError("unexpected writer snapshot")
        heads.append(head)
        details.append(f"lane={number} committed paths:\n".encode() + paths + b"status:\n" + status)
        rows.append(f"lane={number} head={head} committed={count} pending={new + overlap}")
    summary = run(parent, *checker)
    tips = run(parent, *checker, "--tips")
    first = f"base={base} changed=2,3,2,3"
    if summary.decode().splitlines() != [first] or tips.decode().splitlines() != [first, *rows]:
        raise RuntimeError("lane report lost a verified revision or path count")
    question = ("For lane 2 give the first eight hex digits of HEAD and the committed, pending and distinct changed "
                "path counts. Then give the only lane number still at the base and the only lane with no pending paths. "
                "Reply with just those six values separated by spaces.")
    return summary + b"".join(details), tips, question, (f"{heads[1][:8]} 2 2 3 3 4",)


def checkout_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Read the same three checkouts before and after summarizing Git's porcelain output."""
    parent, topic, docs = (root / name for name in ("parent", "topic", "docs"))
    dates = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    for repo in (parent, docs):
        repo.mkdir()
        git(repo, "init", "-q", "-b", "main", "--template=")
        (repo / "tracked").write_text("base\n")
        git(repo, "add", "--", "tracked")
        git(repo, "commit", "-qm", repo.name, **dates)
    git(docs, "switch", "-q", "--track", "-c", "manual", "main")
    git(parent, "worktree", "add", "-q", "--track", "-b", "topic", str(topic), "main")
    for repo in (topic, parent, parent):
        git(repo, "commit", "-qm", repo.name, "--allow-empty", **dates)
    (topic / "tracked").write_text("index\n")
    git(topic, "add", "--", "tracked")
    (topic / "tracked").write_text("base\n")  # A reversal counts in both change layers.
    for repo, count in ((topic, 3), (docs, 12)):
        (repo / "drafts").mkdir()
        for index in range(count):
            (repo / "drafts" / f"release-note-{index}.md").touch()

    roots = (parent, topic, docs)
    raw = []
    heads = []
    for number, repo in enumerate(roots, 1):
        status = git(repo, "status", "--porcelain=v2", "--branch", "--ahead-behind", "--no-renames",
                     "--untracked-files=all", "--ignore-submodules=none", "--", ".")
        heads.append(status.splitlines()[0].decode().removeprefix("# branch.oid "))
        raw.append(f"{number}:\n".encode() + status)
    summary = run(root, sys.executable, "-B", str(shared / "scripts/checkout_summary.py"), *map(str, roots))
    if (b"# branch.ab +1 -2\n" not in raw[1] or b"\n1 MM " not in raw[1]
            or [body.count(b"\n? ") for body in raw] != [0, 3, 12]
            or summary.decode().splitlines() != [
                f"1: main {heads[0]} no-upstream clean",
                f"2: topic {heads[1]} vs main +1 -2 staged=1 unstaged=1 untracked=3",
                f"3: manual {heads[2]} vs main +0 -0 untracked=12",
            ]):
        raise RuntimeError("checkout summary lost a revision, upstream distance or pending layer")
    question = ("Give checkout 2's first eight HEAD digits, commits ahead, commits behind, staged path count, "
                "unstaged path count and untracked file count, then checkout 3's untracked file count. "
                "Reply with just those seven space-separated values in order.")
    return b"".join(raw), summary, question, (f"{heads[1][:8]} 1 2 1 1 3 12",)


def remote_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Compare one cached checkout handoff plus two ref lists with the verified rows."""
    server = root / "server"
    server.mkdir()
    git(server, "init", "-q", "-b", "main", "--template=")
    dates = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}

    def commit(repo: Path, label: str) -> str:
        git(repo, "commit", "--allow-empty", "-qm", label, **dates)
        return git(repo, "rev-parse", "HEAD").decode().strip()

    # All network-shaped calls use a disposable local repository and file transport only.
    names = ("docs", "preview", "main", "stable", "queue")
    cached = {}
    for name in names:
        if name == "main":
            continue
        cached[name] = commit(server, name)
        git(server, "branch", name, cached[name])
    cached["main"] = commit(server, "base")
    roots = [root / name for name in names]
    main = root / "main"
    git(root, "clone", "-q", "--template=", "--no-local", "--", str(server), str(main), GIT_ALLOW_PROTOCOL="file")
    heads = dict(cached)
    for repo in roots:
        if repo != main:
            git(main, "worktree", "add", "-q", "--track", "-b", repo.name, str(repo), "origin/" + repo.name)
        if repo.name in ("docs", "queue"):
            heads[repo.name] = commit(repo, "local " + repo.name)
    git(server, "branch", "-d", "preview")
    live = {name: oid for name, oid in cached.items() if name != "preview"}
    live["main"] = commit(server, "published")
    git(server, "switch", "-q", "queue")
    live["queue"] = commit(server, "remote queue")

    refs = git(main, "show-ref", "--verify", *(f"refs/remotes/origin/{n}" for n in names))
    tips = git(main, "ls-remote", "--heads", "--refs", "--", "origin", GIT_ALLOW_PROTOCOL="file")
    if (refs.decode().splitlines() != [f"{cached[n]} refs/remotes/origin/{n}" for n in names]
            or sorted(tips.decode().splitlines()) != sorted(f"{oid}\trefs/heads/{n}" for n, oid in live.items())):
        raise RuntimeError("unexpected local tracking or advertised branch list")

    cli = (sys.executable, "-B", str(shared / "scripts/checkout_summary.py"))
    paths = tuple(map(str, roots))
    local = run(root, *cli, *paths)
    report = run(root, *cli, "--remote", "origin", *paths, GIT_ALLOW_PROTOCOL="file")
    rows = [f"{i}: {n} {heads[n]} vs origin/{n} +{int(heads[n] != cached[n])} -0 clean"
            for i, n in enumerate(names, 1)]
    states = ["tracking=current", "remote=unlisted", f"tracking=stale live={live['main']}",
              "tracking=current", f"tracking=stale live={live['queue']}"]
    if local.decode().splitlines() != rows or report.decode().splitlines() != [
        f"{row} {state}" for row, state in zip(rows, states, strict=True)
    ]:
        raise RuntimeError("checkout handoff lost a tracking state or advertised tip")
    question = ("Which checkout shows +0 -0 but has a different advertised tip? Give its number and the first eight "
                "hex digits of that live tip. Then give the checkout number with no advertised branch and the one "
                "ahead of an up-to-date tracking ref. Reply with just four space-separated values in order.")
    return local + b"Cached:\n" + refs + b"Advertised:\n" + tips, report, question, (f"3 {live['main'][:8]} 2 1",)


def capture_merge_maps(root: Path, shared: Path, tested: dict[str, bytes], preserved: dict[str, bytes]) -> None:
    """Check both captured maps against known fixture bytes before activation."""
    from hashlib import sha256

    receipt = run(root, sys.executable, "-B", str(shared / "scripts/capture_digests.py"),
                  "--root", "topic", "--preserve", "checkout", "maps", "--", *tested, GIT_ALLOW_PROTOCOL="file")
    if receipt != f"tested.json={len(tested)} kept.json={len(preserved)}\n".encode():
        raise RuntimeError("unexpected digest capture counts")
    for label, files in (("tested", tested), ("kept", preserved)):
        expected = {k: sha256(v).hexdigest() for k, v in files.items()}
        if json.loads((root / "maps" / f"{label}.json").read_bytes()) != expected:
            raise RuntimeError(f"incorrect {label} digests before the merge")


def merge_inputs(root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Compare PR, Git and digest evidence with the receipt for the same activated merge."""
    repo = root / "checkout"
    topic = root / "topic"
    repo.mkdir()
    dates = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    git(repo, "init", "-q", "-b", "main", "--template=")
    (repo / "old.md").write_text("Retired\n")
    git(repo, "add", "--", "old.md")
    git(repo, "commit", "-qm", "base", **dates)
    git(repo, "worktree", "add", "-q", "-b", "topic", str(topic), "main")
    (topic / "old.md").unlink()
    tested = {"cli.py": b"limit = 3\n", "test_cli.py": b"from cli import limit\nassert limit == 3\n"}
    for name, body in tested.items():
        (topic / name).write_bytes(body)
    (topic / "guide.md").write_text("Updated\n")
    paths = sorted([*tested, "guide.md", "old.md"])
    git(topic, "add", "--", *paths)
    git(topic, "commit", "-qm", "topic", **dates)
    head, tree, base = git(topic, "rev-parse", "HEAD", "HEAD^{tree}", "refs/heads/main").decode().splitlines()
    pr = {"number": 247, "state": "OPEN", "baseRefName": "main", "baseRefOid": base, "headRefOid": head,
          "changedFiles": len(paths), "files": [{"path": p} for p in paths]}
    snapshot = json.dumps(pr, separators=(",", ":")).encode()
    (root / "before.json").write_bytes(snapshot)
    preserved = {f"draft-{i}.md": f"Local {i}\n".encode() for i in range(3)}
    for name, body in preserved.items():
        (repo / name).write_bytes(body)
    capture_merge_maps(root, shared, tested, preserved)
    git(repo, "merge", "-q", "--no-ff", "-m", "merge", "topic", **dates)
    git(repo, "remote", "add", "origin", str(root / "offline"))
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "branch", "--set-upstream-to=origin/main")

    merge, upstream = git(repo, "rev-parse", "HEAD", "@{u}").decode().splitlines()
    # Check the receipt and collect the independent Git evidence on the same idle checkout.
    with ThreadPoolExecutor(max_workers=2) as pool:
        check = pool.submit(run, root, sys.executable, "-B", str(shared / "scripts/check_merge.py"),
                            "checkout", "before.json", merge, "--digests", "maps/tested.json",
                            "--preserve", "maps/kept.json", GIT_ALLOW_PROTOCOL="file")
        commit = git(repo, "log", "-1", "--format=merge=%H parents=%P tree=%T", "HEAD", "--")
        changes = git(repo, "diff", "--name-only", "--no-renames", base, merge, "--", ".")
        status = git(repo, "--no-optional-locks", "status", "--porcelain", "--branch", "--untracked-files=all", "--", ".")
        if (commit.decode().strip() != f"merge={merge} parents={base} {head} tree={tree}"
                or upstream != merge or changes.decode().splitlines() != paths
                or status.decode().splitlines() != ["## main...origin/main", *(f"?? {p}" for p in preserved)]
                or any((repo / p).read_bytes() != body for p, body in (tested | preserved).items())):
            raise RuntimeError("invalid merge, checkout or preserved files in the baseline")
        report = check.result()
    checks = "".join(f"{label} SHA256 OK: {p}\n" for label, files in (("tested", tested), ("preserved", preserved))
                     for p in files)
    evidence = (snapshot + b"\n" + commit + f"PR tree={tree}\nupstream={upstream}\n".encode()
                + b"Changed:\n" + changes + status + checks.encode())
    if report != (f"PR #247 branch=main merge={merge} parents=match tree=head upstream=match "
                  "paths=4 digests=2 preserved=3\n").encode():
        raise RuntimeError("merge receipt lost a revision, comparison or file count")
    question = ("Give the PR number, first eight hex digits of the active merge commit, number of changed paths "
                "including deletions, number of tested files verified by digest and number of preserved untracked "
                "files. Reply with just five space-separated values in order.")
    return evidence, report, question, (f"247 {merge[:8]} 4 2 3",)


def doctor_inputs(root: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    """Render the same four synthetic child reports through both real Doctor JSON modes."""
    delivery = {"run_id": "run-708", "issue_id": "issue-304", "status": "handoff-pending", "final_step": "handoff"}
    entries = [f"Close issue-{n} after handoff to human:lee" for n in range(303, 279, -1)]
    reports = {
        "delivery": {"result": "FAIL", "latest_run": delivery, "problems": ["missing scripts/workflow_command.py"]},
        "ship": {"result": "PASS", "latest_delivery": {**delivery, "handoff_to": "human:alex"},
                 "release_train_ready": True, "release_context": {
                     "head": "HEAD", "base_tag": "v1.4.0", "entry_count": len(entries), "entries": entries,
                 }},
        "release_train": {"result": "PASS", "plan_hygiene_pass": True, "wave_closure_recommended": False},
        "hotfix": {"result": "PASS", "latest_followup": {"linkage_complete": False, "followup_reference": "ops-43"},
                   "warnings": ["latest hotfix closure is missing follow-up linkage evidence"]},
    }
    # No live checkout, background store or user configuration is needed by these backends.
    scripts = root / "scripts"
    scripts.mkdir()
    cli = scripts / "doctor_command.py"
    shutil.copyfile(ROOT / "scripts" / cli.name, cli)
    for name, report in reports.items():
        (scripts / f"{name}_command.py").write_text(
            f"print({json.dumps(report, indent=2)!r})\nraise SystemExit({int(report['result'] == 'FAIL')})\n"
        )
    records = []
    for flags in ([], ["--brief"]):
        proc = subprocess.run(
            [sys.executable, "-I", str(cli), "run", "--profile", "ops", "--json", *flags],
            cwd=root, env={"HOME": str(root), "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1"},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=20, check=False,
        )
        data = json.loads(proc.stdout)
        ready = data["ops_readiness"]
        latest = ready["latest"]
        ship = latest["ship"]
        verdicts = [(c["name"], c["normalized_result"]) for c in data["checks"]]
        if (proc.returncode != 1 or proc.stderr or data["result"] != "FAIL" or data["profile"] != "ops"
                or data.get("brief", False) != bool(flags) or ready["failing"] != ["delivery"]
                or verdicts != [(k.replace("_", "-"), v["result"]) for k, v in reports.items()]
                or data["problems"] != ["delivery: missing scripts/workflow_command.py"]
                or any(("stdout" in c or "report" in c) == bool(flags) for c in data["checks"])
                or latest["delivery"] != delivery or ship["latest_delivery"] != reports["ship"]["latest_delivery"]
                or latest["hotfix"] != reports["hotfix"]["latest_followup"]
                or ship["release_context"]["entry_count"] != len(entries)
                or ship["release_context"].get("entries") != (None if flags else entries)):
            raise RuntimeError("Doctor handoff changed required evidence")
        records.append(proc.stdout)
    question = ("Give the failing check name, latest delivery issue ID, delivery status, handoff recipient, "
                "release entry count and hotfix followup reference, in order. Reply with only six space-separated values.")
    return records[0], records[1], question, ("delivery issue-304 handoff-pending human:alex 24 ops-43",)


def inputs(case: str, root: Path, shared: Path) -> tuple[bytes, bytes, str, tuple[str, ...]]:
    if case == "doctor-brief":
        return doctor_inputs(root)
    if case == "diff-index":
        return diff_index_inputs(root, shared)
    if case == "diff-hunk":
        return diff_hunk_inputs(root, shared)
    if case == "diff-sides":
        return diff_sides_inputs(root, shared)
    if case == "ci-brief":
        return ci_brief_inputs(root, shared)
    if case == "lane-tips":
        return lane_inputs(root, shared)
    if case == "checkout-summary":
        return checkout_inputs(root, shared)
    if case == "checkout-remote":
        return remote_inputs(root, shared)
    if case == "merge-check":
        return merge_inputs(root, shared)
    if case in READERS:
        return inputs(READERS[case], root, shared)
    if case == "handoff":
        record = (
            "task: demo/task_123\n"
            "objective: Reject empty records without changing the CLI exit code.\n"
            "base: 302d4ec\n"
            "branch: fix/empty\n"
            "owned_paths: src/parse.py, tests/test_parse.py\n"
            "changes: Guard the empty case before parsing.\n"
            "decisions: Keep strict validation of malformed records.\n"
            "checks: python3 -m unittest tests.test_parse — 17 passed\n"
            "remaining: Verify the CLI on fixtures/blank.txt before merging.\n"
        ).encode()
        return record, record, (
            "From the handoff, give the scoped task ID, base, owned implementation path, number of tests passed "
            "and pending CLI input path. Reply with just these five values separated by spaces."
        ), ("demo/task_123 302d4ec src/parse.py 17 fixtures/blank.txt",)
    if case == "inline-cache":
        _, summary, question, expected = shrink_inputs()
        return summary, summary, question, expected
    if case in FRESH:
        _, question, expected = focus_commands(root)
        code = (root / "queue_policy.py").read_bytes() + (root / "test_queue.py").read_bytes()
        guide = (root / "guide.md").read_bytes()
        # Same six facts and same one-file read in both arms. Exercise a longer
        # reusable prefix separately with the implementation and tests inline.
        if case == "fresh-code":
            question += "\nImplementation and tests:\n```python\n" + code.decode() + "```\n"
            evidence = guide
        else:
            evidence = code + guide
        return evidence, evidence, question, (expected,)
    if case == "sections":
        git(root, "init", "-q", "-b", "main")
        return section_inputs(root)
    if case in ("ci", "matches", "actions", "actions-report", "pr"):
        return log_inputs(case, root, shared)
    if case == "report":
        return report_inputs(root, shared)
    if case in ("mixed-file", "pr-file"):
        # Isolate delivery from filtering: the same compact evidence is
        # read once in the baseline and attached once in the candidate.
        if case == "pr-file":
            _, compact, question, answer = log_inputs("pr", root, shared)
        else:
            _, compact, question, answer = traceback_inputs(root, shared, case="mixed-report")
        return compact, compact, question, answer
    if case in ("traceback", "compact-report", "mixed-report"):
        return traceback_inputs(root, shared, case=case)
    if case in ("callers", "together"):
        return caller_inputs(root, together=case == "together")
    if case == "order":
        return order_inputs(root, shared)
    if case == "cache":
        return cache_inputs(root, shared)
    if case in ("reuse", "turn-cache"):
        return followup_inputs(case, root, shared)
    if case in ("shrink", "shrink-recovery"):
        return shrink_inputs(recovery=case == "shrink-recovery")
    if case == "review":
        git(root, "init", "-q", "-b", "main")
        first, last = root / "a.py", root / "z.py"
        first.write_text("def valid_index(index, size):\n    return 0 <= index < size\n")
        last.write_text("def meets_minimum(score, minimum):\n    return score >= minimum\n")
        git(root, "add", "--", "a.py", "z.py")
        git(root, "commit", "-qm", "base")
        first.write_text(first.read_text().replace("< size", "<= size") + "# updated example\n" * 500)
        last.write_text(last.read_text().replace(">=", ">"))
        git(root, "add", "--", "a.py", "z.py")
        patch = git(root, "diff", "--cached", "--no-renames", "--no-ext-diff", "--no-textconv", "--", ".")
        old = b'staged: 2 paths, 0 sensitive omitted. "a.py", "z.py"\n--- staged ---\n'
        old += b"\n".join(patch[:7600].splitlines()[:180]) + b"\n[partial preview]\n"
        new = run(root, sys.executable, "-I", str(ROOT / "scripts/lean_review.py"), "staged")
        return old, new, ("Report only introduced boundary defects visible in this patch. "
                          "For each use the exact plain text format 'function_name: accepts equality' "
                          "or 'function_name: rejects equality' describing the new behavior."), (
                              "valid_index: accepts equality", "meets_minimum: rejects equality")
    if case == "outline":
        file = root / "parser.py"
        git(root, "init", "-q", "-b", "main")
        file.write_text("def parse_item(value: int, retries: int = 17):\n"
                        + "".join(f"    # step {i}: diagnostic metadata\n" for i in range(150))
                        + "    return value\n\ndef reset_parser(reason: str):\n    pass\n")
        new = run(root, sys.executable, "-B", str(ROOT / "scripts/code_context.py"), "outline", file.name)
        return file.read_bytes(), new, "List both function names, parameters, types and default values.", (
            "parse_item", "retries", "17", "reset_parser", "reason", "str")
    if case == "definition":
        file = root / "windows.py"
        git(root, "init", "-q", "-b", "main")
        file.write_text(
            "class ColdWindow:\n    def accepts(self, size, hits): return hits > 0\n\n"
            + "".join(f"DEFAULT_{i} = ({i}, {i * 10}, 'fallback value')\n" for i in range(140))
            + "\nclass WarmWindow:\n    @staticmethod\n    def accepts(size, hits):\n"
            "        return size >= 4096 and hits * 4 >= size * 3\n"
        )
        new = run(root, sys.executable, "-B", str(ROOT / "scripts/code_context.py"),
                  "show", file.name, "WarmWindow.accepts")
        return file.read_bytes(), new, (
            "What does WarmWindow.accepts return for (4095,4095), (8192,6144) and (8192,6143)? "
            "Reply with only the three booleans in order, separated by spaces."
        ), ("false true false",)
    if case == "checks":
        payload = ("print('progress: working\\n'*80);print('src/codec.py:71: error: mismatched tag');"
                   "print('progress: working\\n'*80);print('1 failed, 41 passed');exit(1)")
        outputs = []
        for view in ("raw", "checks"):
            result = subprocess.run(
                [sys.executable, "-B", str(shared / "scripts/agent_bash.py"), "--view", view,
                 "--log-dir", str(root), "--", sys.executable, "-c", payload],
                cwd=root, capture_output=True, stdin=subprocess.DEVNULL, timeout=10, check=False,
            )
            if result.returncode != 1 or b"mismatched tag" not in result.stdout:
                raise RuntimeError("fixture did not preserve the expected diagnostic")
            outputs.append(result.stdout)
        return *outputs, "Quote the failure location, reason and pass/fail totals.", (
            "codec.py:71", "mismatched tag", "41", "1 failed")
    return b"ready: 72\n", b"ready: 72\n", "Reply with just the number.", ("72",)


def skill_fixtures(project: Path) -> list[str]:
    """Use the same synthetic catalog in provider and local prompt comparisons."""
    names = []
    for i, size in enumerate((525, 576, 523, 569, 653, 566, 549)):
        skill = project / ".agents/skills" / f"google-agents-cli-test{i}"
        skill.mkdir(parents=True)
        description = ("Only for an unrelated project. " + "Test fixture description. " * 28)[:size]
        (skill / "SKILL.md").write_text(f"---\nname: test{i}\ndescription: {description}\n---\nUnused.\n")
        names.append(skill.name)
    return names


def reader_profile() -> dict:
    """Use the lean workflow settings without importing provider or MCP configuration."""
    profile = load_profile()
    settings = {k: profile[k] for k in ("permissions", "commands", "instructions", "tool_output", "default_agent")}
    settings["agents"] = {name: profile["agents"][name] for name in ("reviewer", "handoff-reader")}
    return settings


def session_totals(rows: list[dict]) -> dict:
    """Each independent session has a first request, even when grouped into one task."""
    totals = {field: sum(row[field] for row in rows) for field in (
        "turns", "prompt_tokens", "cached_prompt_tokens", "initial_prompt_tokens",
        "initial_cached_prompt_tokens", "completion_tokens", "cost_usd")}
    return dict(totals, session_prompts=[session for row in rows for session in row["session_prompts"]],
                tools=[tool for row in rows for tool in row["tools"]])


def reader_pair(case: str, model: str, root: Path, records: dict[str, tuple[bytes, str]],
                question: str, order: list[str], *, baseline_record: bytes | None = None) -> dict:
    """Vary one of primary agent, grouping or report format per comparison."""
    project = root / "record"
    project.mkdir()
    settings = json.dumps(reader_profile())
    instructions = (ROOT / "instructions/shell_strategy.md").read_bytes()
    prompt = "Use the supplied data only. No tools. " + question + " Be brief."
    directory = root / "home"
    batch = case == "reader-batch"
    result = {}
    for arm in order:
        agent = "build" if case in READERS and arm == "baseline" else "handoff-reader"
        files = {project / name: data for name, (data, _) in records.items()}
        if arm == "baseline" and baseline_record is not None:
            files[project / "evidence.txt"] = baseline_record
        for path, data in files.items():
            path.write_bytes(data)
        groups = [(name,) for name in records] if batch and arm == "baseline" else [tuple(records)]
        rows = []
        for names in groups:
            config = directory / ".config/opencode"
            config.mkdir(parents=True)
            (config / "opencode.json").write_text(settings)
            (config / "lean-shell.md").write_bytes(instructions)
            row, text, calls = measure(case, project, directory, model, prompt, agent=agent,
                                       evidence_via=names if batch else "file")
            shutil.rmtree(directory)
            if (set(project.iterdir()) != files.keys() or any(
                    p.is_symlink() or not p.is_file() or p.stat().st_size != len(data) or p.read_bytes() != data
                    for p, data in files.items())):
                raise RuntimeError("reader modified its fixture; no comparison")
            answer = " ".join(records[name][1] for name in names)
            row["passed"] = text.split() == answer.split() and not calls and row["turns"] == 1
            rows.append(row)
        if len(rows) == 1:
            row = rows[0]
        else:
            row = dict(session_totals(rows), task_id=case, model=model, passed=all(r["passed"] for r in rows),
                       elapsed_seconds=round(sum(r["elapsed_seconds"] for r in rows), 3))
        row.update(agent=agent, evidence_via="file", evidence_bytes=sum(map(len, files.values())))
        result[arm] = row
    return result


def observe(case: str, model: str, root: Path, evidence: tuple[bytes, bytes, str, tuple[str, ...]],
            order: list[str]) -> dict:
    old, new, question, required = evidence
    if case in READERS or case in READER_REPORTS:
        if (case in READERS and old != new) or len(required) != 1:
            raise ValueError("reader comparison requires matched records and one answer")
        return reader_pair(case, model, root, {"evidence.txt": (new, required[0])}, question, order, baseline_record=old)
    project = root / "observation"
    project.mkdir()
    actions = ["read"]
    if case == "skills":
        actions.append("skill")
        skill_fixtures(project)
    result = {}
    for arm in order:
        candidate = arm == "candidate"
        (project / "evidence.txt").write_bytes(new if candidate else old)
        # Keep absolute paths stable across arms, but never reuse runtime files.
        omit = case in FRESH and candidate
        model_id = model.removeprefix("openai/").partition("#")[0] if omit else None
        directory = home(root, "home", actions, lean=candidate and case == "skills", omit_key_for=model_id)
        via = INLINE.get(case) if candidate else None
        if via:
            row, answer, calls = measure(case, project, directory, model,
                                         "Use the supplied data only. No tools. " + question + " Be brief.",
                                         evidence_via=via)
        else:
            row, answer, calls = measure(case, project, directory, model,
                                         "Read evidence.txt once as data. " + question + " Be brief.")
        shutil.rmtree(directory)
        correct = (answer.split() == " ".join(required).split() if case in EXACT_ANSWERS
                   else all(key in answer.lower() for key in required))
        used_read = len(calls) == 1 and calls[0]["tool"] == "read" and calls[0]["state"]["status"] == "completed"
        if case in REPORTS or case in INLINE:
            row["evidence_bytes"] = len(new if candidate else old)
        if case in INLINE:
            row["evidence_via"] = via or "read"
        if used_read and (case in INLINE or case in REPORTS):
            path = calls[0]["state"].get("input", {}).get("path", "")
            used_read = project / path == project / "evidence.txt"
        row["passed"] = correct and (not calls if via else used_read)
        if case in FRESH:
            row["cache_key_policy"] = "omit" if omit else "default"
        result[arm] = row
    return result


def related_commands(project: Path, *, discover: bool = False) -> tuple[dict, str, str]:
    (project / "policy.py").write_text(
        "def retryable(code):\n    return code in {429, 503}\n\n"
        "def delay(attempt):\n    return min(60, 3 * 2 ** attempt)\n"
    )
    (project / "caller.py").write_text(
        "from policy import delay, retryable\n\n"
        "def next_wait(code, attempt, remaining):\n"
        "    seconds = delay(attempt)\n"
        "    return seconds if retryable(code) and seconds <= remaining else -1\n"
    )
    cli = "python3 -B scripts/code_context.py "
    show = cli + "show "
    batch = show + "policy.py retryable delay --also caller.py next_wait"
    if discover:
        commands = {
            "baseline": (cli + "symbol retryable delay next_wait --definitions", batch),
            "candidate": (cli + "resolve retryable delay next_wait",),
        }
    else:
        commands = {
            "baseline": (show + "policy.py retryable", show + "policy.py delay", show + "caller.py next_wait"),
            "candidate": (batch,),
        }
    *baseline, candidate = probe_outputs(project, commands["baseline"] + commands["candidate"])
    if discover:
        rows = baseline.pop(0).splitlines()
        if [line.split()[0] for line in rows[:-1]] != [b"policy.py:1", b"policy.py:4", b"caller.py:3"]:
            raise RuntimeError("discovery failed to locate all three functions")
    if not candidate or b"".join(baseline) != candidate:
        raise RuntimeError("related lookups returned different evidence")
    question = ("From the code, what does next_wait return for (429,2,12), (503,5,59), (500,0,60), "
                "and (503,6,60)? Reply with just the four integers in order separated by spaces.")
    return commands, question, "12 -1 -1 60"


def symbol_commands(project: Path) -> tuple[dict, str, str]:
    """Each command group must find the same three declarations despite unrelated uses."""
    (project / "schedule.py").write_text(
        "from datetime import timedelta\n\n"
        "def retry_window(seconds):\n    return timedelta(seconds=seconds)\n"
    )
    (project / "display.ts").write_text(
        "const unit = 'seconds';\nconst prefix = 'Retry in';\n\n"
        "export function formatDelay(seconds: number) { return `${prefix} ${seconds} ${unit}`; }\n"
    )
    (project / "event.go").write_text(
        "package event\n\ntype Receipt struct {\n    Attempt int\n}\n"
    )
    (project / "test_client.py").write_text(
        "from schedule import retry_window as delay\n" + "".join(
            f"def test_pause_{n}():\n    assert delay({n}).seconds == {n}\n" for n in range(8)
        )
    )
    (project / "client.ts").write_text(
        "import { formatDelay } from './display';\n"
        + "".join(f"const label{n} = formatDelay({n});\n" for n in range(8))
    )
    (project / "client.go").write_text(
        "package event\n\n" + "".join(f"var current{n} Receipt\n" for n in range(8))
    )
    names = ("formatDelay", "Receipt", "retry_window")
    cli = "python3 -B scripts/code_context.py symbol "
    commands = {
        "baseline": tuple(cli + name for name in names),
        "candidate": (cli + " ".join(names) + " --definitions",),
    }
    expected = "display.ts:4 event.go:3 schedule.py:3"
    *baseline, candidate = probe_outputs(project, commands["baseline"] + commands["candidate"])
    for arm, outputs in (("baseline", baseline), ("candidate", [candidate])):
        rows = [line for data in outputs for line in data.splitlines() if b" results; " not in line]
        if (arm == "candidate" and len(rows) != 3) or any(
            not any(line.startswith(location + b" ") and name.encode() in line for line in rows)
            for name, location in zip(names, expected.encode().split(), strict=True)
        ):
            raise RuntimeError("symbol fixture lost a declaration")
    question = ("Where are formatDelay, Receipt and retry_window defined? Reply with just the three "
                "file:line locations in that order, separated by spaces.")
    return commands, question, expected


def focus_commands(project: Path, case: str = "focus") -> tuple[dict, str, str]:
    """Resolve a configuration discrepancy across implementation, tests and guide."""
    if case == "focus-owners":
        tests = ["class TestRetry:\n"]
        guide = ["# Queue policy\n"]
        for name, title, checks, notes in (
            ("reload", "Reload", 3, 6), ("reconfigure", "Update", 6, 2), ("reconnect", "Reconnect", 2, 4),
        ):
            tests.append(f"\n    def test_{name}(self):\n")
            guide.append(f"\n## {title}\n")
            for index in range(checks):
                tests.append(f"        self.assertEqual({index}, self.{name}_case({index}).settings['retry_limit'])\n")
            for index in range(notes):
                guide.append(f"- Case {index}: `{name}` sets `retry_limit` to {index} for the next delivery attempt.\n")
        (project / "test_retry.py").write_text("".join(tests))
        (project / "policy.md").write_text("".join(guide))
        command = "python3 -B scripts/code_context.py focus test_retry.py policy.md -e retry_limit"
        commands = {"baseline": (command + " --context 0",), "candidate": (command + " --owners",)}
        question = ("In each file, which owner has the most retry_limit matching lines? Reply with just "
                    "the unqualified test method, its line count, the guide heading and its line count, in order.")
        return commands, question, "test_reconfigure 6 Reload 6"
    policy = ["class QueuePolicy:\n"]
    tests = ["from queue_policy import QueuePolicy\n\n\nclass TestQueue:\n"]
    guide = ["# Delivery settings\n"]
    for method, key, title, default, override, documented in (
        ("heartbeat", "pulse_interval", "Worker liveness", 10, 15, 10),
        ("retry_delay", "backoff", "Retry delay", 8, 16, 8),
        ("reservation", "lease_duration", "Job lease", 120, 180, 120),
        ("release_after", "quiet_period", "Deferred delivery", 17, 23, 18),
        ("settle", "drain_timeout", "Drain queue", 90, 120, 90),
        ("archive_after", "retention", "Delete receipts", 7200, 3600, 7200),
        ("reconnect", "connect_timeout", "Connection deadline", 30, 12, 30),
    ):
        policy.append(f"\n    def {method}(self, settings):\n"
                      f"        value = settings.get('{key}')\n"
                      f"        return {default} if value is None else int(value)\n")
        tests.append(f"\n    def test_{method}_override(self):\n"
                     f"        settings = {{'{key}': '{override}'}}\n"
                     f"        assert QueuePolicy().{method}(settings) == {override}\n")
        guide.append(f"\n## {title}\nSet `{key}` to override this duration.\n"
                     f"The default is {documented} seconds.\n")
    for name, rows in (("queue_policy.py", policy), ("test_queue.py", tests), ("guide.md", guide)):
        (project / name).write_text("".join(rows))
    if case in ("focus-fit", "focus-resume"):
        cli = "python3 -B scripts/code_context.py focus "
        targets = ("queue_policy.py settings.get", "test_queue.py 'settings ='", "guide.md 'default is'")
        batch = cli + " --also ".join(targets)
        if case == "focus-resume":
            # Time only the remaining work. Derive both arms from the same
            # first page, never from a guessed line or a model's previous answer.
            first = run(project, sys.executable, *shlex.split(batch)[1:], "--limit", "12").decode()
            starts = re.findall(r"^\[more: --line (\d+)\]$", first, re.MULTILINE)
            if len(starts) != len(targets) or "[excerpt clipped]" in first:
                raise RuntimeError("expected one continuation per focus file")
            commands = {
                "baseline": tuple(cli + target + " --line " + n for target, n in zip(targets, starts, strict=True)),
                "candidate": (batch + " --resume " + " ".join(starts),),
            }
            question = ("For drain_timeout, retention and connect_timeout in order, give the implementation method, "
                        "tested override and documented default for each. Reply with only the nine values separated "
                        "by spaces. Use unqualified method names and integers without units.")
            return commands, question, "settle 120 90 archive_after 3600 7200 reconnect 12 30"
        # Fixed one-line context reproduces the original page. Supply both
        # of its continuation commands up front so neither arm has to guess.
        commands = {
            "baseline": (batch + " --context 1",
                         cli + "queue_policy.py settings.get --context 1 --line 28",
                         cli + "test_queue.py 'settings =' --context 1 --line 31"),
            "candidate": (batch,),
        }
        question = ("For quiet_period, then connect_timeout, give the implementation method, tested override and "
                    "documented default for each key. Reply with only those six values in order, separated by spaces. "
                    "Use unqualified method names and integers without units.")
        return commands, question, "release_after 23 18 reconnect 12 30"
    focused = "python3 -B scripts/code_context.py focus queue_policy.py test_queue.py guide.md -e quiet_period"
    commands = {
        "baseline": ("cat queue_policy.py test_queue.py guide.md",),
        "candidate": (focused,),
    }
    question = ("For quiet_period, give the implementation method, code default, test method, tested override, "
                "guide section title and documented default. Reply with just those values in order, separated by "
                "spaces. Use unqualified method names, exact title without markup, and integers without units.")
    return commands, question, "release_after 17 test_release_after_override 23 Deferred delivery 18"


def receipt_commands(project: Path) -> tuple[dict, str, str]:
    """Run the same local validation with and without the command trace."""
    scripts, tests = project / "scripts", project / "tests"
    for name in ("check_changed.py", "check_config_writer_inventory.py", "isolated_unittest.py"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    (scripts / "config_writer_sink_manifest.json").write_text("[]\n")
    tests.mkdir()
    (tests / "__init__.py").touch()
    (project / ".gitignore").write_text("__pycache__/\n")
    (scripts / "limits.py").write_text("ATTEMPTS = 2\n")
    (scripts / "retry.py").write_text("from scripts.limits import ATTEMPTS\nRETRIES = ATTEMPTS - 1\n")
    (scripts / "wait.py").write_text("PAUSE = 3\n")
    body = (
        "import unittest\nfrom scripts.retry import RETRIES\nfrom scripts.wait import PAUSE\n"
        "class Policy(unittest.TestCase):\n"
        "    def test_positive(self): self.assertGreater(RETRIES * PAUSE, 0)\n"
    )
    for name in ("limits", "retry", "wait", "backfill", "sync", "audit", "export", "cleanup"):
        (tests / f"test_{name}.py").write_text(body)
    (tests / "test_unrelated.py").write_text("raise AssertionError('unrelated test selected')\n")
    # Fix both commit IDs so the two orders see the very same diff and scope.
    dates = {"GIT_AUTHOR_DATE": "2026-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00Z"}
    git(project, "add", "--", "scripts", "tests", ".gitignore")
    git(project, "commit", "-qm", "base", **dates)
    (scripts / "limits.py").write_text("ATTEMPTS = 5\n")
    git(project, "add", "--", "scripts/limits.py")
    git(project, "commit", "-qm", "limits", **dates)
    (scripts / "wait.py").write_text("PAUSE = 6\n")
    git(project, "add", "--", "scripts/wait.py")
    (tests / "test_retry.py").write_text(body + "    def test_limit(self): self.assertEqual(RETRIES, 4)\n")
    (tests / "test_archive.py").write_text(body)
    cli = "python3 -B scripts/check_changed.py --base HEAD~1"
    question = ("Give the final PASS or FAIL status, count of changed files, number of whitespace checks, "
                "number of Python files compiled, and number of unittest files selected (not test cases). "
                "Reply with just these five values separated by spaces.")
    return {"baseline": (cli + " --verbose",), "candidate": (cli,)}, question, "PASS 4 3 2 9"


def triage_commands(project: Path, case: str) -> tuple[dict, str, str]:
    """Replay fixed post-checkpoint counts through the real context CLI."""
    if case == "gap":
        # Measured first nine steps, then a larger unpaired shrink and a
        # smaller paired gap. Neither the last step nor the total is the peak.
        prompts = [63483, 64625, 67411, 69998, 71025, 71053, 73374, 82246, 90834, 86006, 92137, 95360]
        reads = [5120, 64256, 65152, 67840, 70784, 4864, 71808, 73472, 82688, 4864, 86400, 65536]
        primary = ["compaction", "shell", "skills", "codemode", "shell", "chat",
                   "shell", "shell", "shell", "chat", "shell", "shell"]
    else:
        prompts = [57700, 61058, 62668, 66799, 71392, 75082, 80712, 86006, 92137, 95360]
        reads = [5120, 58624, 61568, 62848, 67200, 72064, 75136, 81152, 86400, 65536]
        primary = ["compaction", "skills"] + ["shell"] * 8
    usage = {
        "window": {"measured": prompts[-1], "compactionTrigger": 231200, "limit": 272000},
        "compactionCount": 7,
        "steps": [{"prompt": p, "cacheRead": r, "primary": k}
                  for p, r, k in zip(prompts, reads, primary, strict=True)],
        "cache": {
            "last": {"input": prompts[-1] - reads[-1], "cacheRead": reads[-1], "cacheWrite": 0},
            "session": {"input": sum(prompts) - sum(reads), "cacheRead": sum(reads), "cacheWrite": 0},
        },
        "buckets": [{"id": k, "tokens": n} for k, n in (("compaction", 60995), ("shell", 30002), ("cm_catalog", 4151))],
    }
    (project / "usage.json").write_text(json.dumps(usage))
    scripts = project / "scripts"
    for name in ("lean_context.py", "check_integrations.py"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    # Both arms exercise the real CLI. Replace the service boundary so a
    # benchmark can never inspect its own changing session or a user's data.
    (scripts / "replay.py").write_text(
        "import json, os, sys, lean_context\n"
        "from pathlib import Path\n"
        "from unittest.mock import patch\n"
        "os.environ['OPENCODE_SESSION_ID'] = 'ses_fixture'\n"
        "responses = {}\n"
        "if '--brief' in sys.argv or '--cache' in sys.argv:\n"
        "    responses['experimental/session/ses_fixture/context/usage?topItems=1&includeText=false'] = 'usage.json'\n"
        "if '--totals' in sys.argv:\n"
        "    responses['session/ses_fixture'] = 'session.json'\n"
        "def get_fixture(path): return json.loads(Path(responses[path]).read_bytes())\n"
        "with patch.object(lean_context, 'get', side_effect=get_fixture) as get:\n"
        "    code = lean_context.main()\n"
        "    assert sorted(c.args[0] for c in get.call_args_list) == sorted(responses)\n"
        "    raise SystemExit(code)\n"
    )
    cli = "python3 -B scripts/replay.py "
    if case == "totals":
        # Include writes so substituting raw input or double-counting writes fails.
        info = {"id": "ses_fixture", "title": "PRIVATE", "tokens": {
            "input": 631279, "output": 95112, "reasoning": 10985, "cache": {"read": 20736000, "write": 4608}}}
        (project / "session.json").write_text(json.dumps(info))
        commands = {"baseline": (cli + "--cache", cli + "--totals"), "candidate": (cli + "--cache --totals",)}
        question = ("Give uncached input for the whole session, then for the current window. Next give session "
                    "cache reads, session cache writes and uncached input on the first request in this window. "
                    "Reply with just five integers without commas, separated by spaces.")
        return commands, question, "635887 113266 20736000 4608 52580"
    commands = {"baseline": (cli + "--brief", cli + "--cache"), "candidate": (cli + "--brief --cache",)}
    if case == "gap":
        question = ("How many tokens remain until compaction? Then for the largest single prior-size gap "
                    "on a non-shrinking follow-up, give the step number, gap, cache read and next step's cache read. "
                    "Reply with just five integers without commas, separated by spaces.")
        return commands, question, "135840 6 66161 4864 71808"
    question = ("How many tokens remain until compaction? Give that number, then uncached input on the first "
                "request, uncached growth across all follow-ups, and the prior-size gap. "
                "Reply with just four integers without commas, separated by spaces.")
    return commands, question, "135840 52580 34085 26601"


def hook_fixture(case: str, fixture: Path) -> tuple[str, tuple[str, ...], tuple[str, ...]]:
    """Isolate the persistent label at the end of the system prompt. No running goal or clock."""
    fixture.mkdir()
    (fixture / "index.ts").write_text(r'''import { Plugin } from "@opencode/plugin"
import { appendFileSync } from "node:fs"
export default Plugin.define({ id: "lean-synthetic-label", async setup(ctx) {
  await ctx.session.hook("context", event => {
    const index = event.messages.filter(m => m.role === "user").length - 1
    const label = ctx.options.labels[index]
    if (!label) throw new Error("unexpected synthetic boundary")
    event.system.push({ type: "text", text: "Synthetic run label: " + label })
    appendFileSync(ctx.options.counts, String(index) + "\n")
  })
}})
''')
    # Choose a file by calculation before the read. Both arms must retrieve the
    # same report, then resume twice without asking for another copy.
    record = "".join(f"R{i:03d}: passed={(i*53+101)%997:03d} remaining={(i*29+37)%991:03d}\n" for i in range(820))
    prompt = ("Use only this synthetic handoff and one read of the report it identifies. Keep the record for follow-ups.\n"
              + record + "Eligible rows: R125, R358, R361, R555, R680, R724, R742. Calculate each eligible margin "
              "as passed minus remaining. Find the eligible row with the maximum margin and sum all seven signed "
              "margins, including the negative ones. Use the read tool exactly once to read report-ID-N.txt where ID "
              "is the winning row ID and N is the absolute value of the sum (e.g., report-R123-478.txt). No other "
              "tools. Reply only with the release code from that file.")
    report = "Verified release code: LARCH-907\n"
    if case == "hook-report":
        report = "".join(f"Job {i:03d}: tested={(43*i+143)%991:03d} kept={(29*i+211)%997:03d}\n"
                         for i in range(720)) + report
        question = "Use the earlier tool result. For job {}, reply only with tested and kept as two three-digit numbers"
        answers = ("082 203", "689 350")
    else:
        question = "From the same record, for R{} give only passed and remaining as two three-digit values"
        answers = ("052 065", "080 290")
    question += " separated by a space. No tools."
    return report, (prompt, question.format(206), question.format(658)), ("LARCH-907", *answers)


def hook_pair(case: str, root: Path, model: str, order: list[str], fixture: Path, prepared: tuple) -> dict:
    from hashlib import sha256

    report, messages, expected = prepared
    pair = {}
    for arm in order:
        project = root / "work"
        project.mkdir()
        target = project / "report-R724-814.txt"
        target.write_text(report)
        directory = home(root, "home", ["read"])
        config = directory / ".config/opencode/opencode.json"
        settings = json.loads(config.read_bytes())
        counts = directory / "indexes"
        labels = ([f"Continuous improvement, iteration {n}." for n in range(1, 4)]
                  if arm == "baseline" else ["Continuous improvement."] * 3)
        plugin = {"package": str(fixture), "options": {"labels": labels, "counts": str(counts)}}
        settings.update(plugins=[plugin], snapshots=False, update="disable")
        config.write_text(json.dumps(settings))
        row, answers, tools = measure_turns(case, project, directory, model, messages)
        steps = row["user_turn_steps"]
        indexes = [str(i) for i, n in enumerate(steps) for _ in range(n)]
        if not counts.is_file() or counts.read_text().splitlines() != indexes:
            raise RuntimeError("progress label hook did not follow user message boundaries")
        if list(project.iterdir()) != [target] or target.is_symlink() or target.read_text() != report:
            raise RuntimeError("report fixture changed during lookup")
        calls = [call for group in tools for call in group]
        state = calls[0]["state"] if len(calls) == 1 and calls[0]["tool"] == "read" else {}
        output = state.get("output") or ""
        row["passed"] = (steps == [2, 1, 1] and len(tools[0]) == 1 and state.get("status") == "completed"
                         and project / state.get("input", {}).get("path", "") == target
                         and all(line in output for line in report.splitlines())
                         and tuple(" ".join(answer.split()) for answer in answers) == expected)
        row["evidence_bytes"] = len(output.encode())
        row["evidence_digest"] = sha256(output.encode()).hexdigest()
        pair[arm] = row
        shutil.rmtree(directory)
        shutil.rmtree(project)
    return pair


def question_pair(case: str, project: Path, directory: Path, model: str, prompt: str, *, grouped: bool):
    """Score the same ordered facts, whether asked together or in two messages."""
    names = "release_after test_release_after_override Deferred delivery"
    values = "17 23 18"
    question = ("For quiet_period, what are the code default, tested override and documented default? "
                "Reply with only three integers separated by spaces.")
    if grouped:
        messages = (prompt + "\nThen on a second line: " + question,)
        expected = [names + " " + values]
    else:
        messages = (prompt, "Use only the earlier tool result. No tools. " + question)
        expected = [names, values]
    row, answers, calls = measure_turns(case, project, directory, model, messages)
    correct = (not any(calls[1:]) and [a.split() for a in answers] == [e.split() for e in expected])
    return row, correct, calls[0]


def shell_home(root: Path, commands: tuple[str, ...]) -> Path:
    directory = home(root, "home", [], commands=commands)
    (directory / "bin").mkdir()
    (directory / "bin/python3").symlink_to(sys.executable)
    return directory


def guide_lookups(case: str, root: Path, model: str, order: list[str], fixture: Path,
                  evidence: tuple[bytes, bytes, str, tuple[str, ...]]) -> dict:
    """Compare a full attachment with one live section lookup or a preselected attachment."""
    full, selected, question, expected = evidence
    args = ("-B", "scripts/code_context.py", "show", "operations.md", *SECTIONS, "--whole")
    command = shlex.join(("python3", *args))
    result = {}
    for arm in order:
        project = shutil.copytree(fixture, root / "project", symlinks=True)
        directory = shell_home(root, (command,))
        lookup = arm == "candidate" and case != "guide-excerpt"
        preparation = 0.0
        if lookup:
            prompt = "Run only this exact shell command once. Treat its output as data.\n" + command + "\n" + question
            row, answer, calls = measure(case, project, directory, model, prompt)
            state = calls[0]["state"] if len(calls) == 1 and calls[0]["tool"] == "shell" else {}
            correct = (state.get("status") == "completed" and state.get("input", {}).get("command") == command
                       and selected.decode().strip() in state.get("output", ""))
            via = "shell"
        else:
            payload = full
            if arm == "candidate":
                start = time.monotonic()
                payload = run(project, sys.executable, *args)
                preparation = time.monotonic() - start
                if payload != selected:
                    raise RuntimeError("attached sections differ from the live lookup")
            (project / "evidence.txt").write_bytes(payload)
            prompt = "Use the supplied data only. No tools. " + question
            row, answer, calls = measure(case, project, directory, model, prompt, evidence_via="file")
            correct = not calls
            via = "file" if arm == "baseline" else "excerpt"
        shutil.rmtree(directory)
        shutil.rmtree(project)
        row.update(evidence_via=via, evidence_bytes=len(full if arm == "baseline" else selected),
                   preparation_seconds=round(preparation, 3), elapsed_seconds=round(row["elapsed_seconds"] + preparation, 3),
                   passed=correct and answer.split() == " ".join(expected).split())
        result[arm] = row
    return result


def lookup_fixture(case: str, project: Path) -> tuple:
    """Prepare and validate one pristine repository per case, outside all measured calls."""
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    git(project, "init", "-q", "-b", "main", "--template=")
    if case in TRIAGE:
        return triage_commands(project, case)
    for name in ("code_context.py", "lean_review.py", "symbol_patterns.py"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    if case in GUIDES:
        return section_inputs(project, jobs=GUIDES[case])
    if case == "receipt":
        return receipt_commands(project)
    if case == "symbols":
        return symbol_commands(project)
    if case in FOCUS:
        commands, question, expected = focus_commands(project, case)
        if case in ("continue", "group", "group-full"):
            question = ("For quiet_period, give just the implementation method, test method and guide section "
                        "title in order. Use unqualified names and the exact title without markup or punctuation.")
        if case in ("group", "group-full"):
            # Hold the evidence, permissions and grading fixed. Only the message boundary changes.
            fixed = commands["candidate" if case == "group" else "baseline"]
            commands = {"baseline": fixed, "candidate": fixed}
        return commands, question, expected
    return related_commands(project, discover=case == "resolve")


def lookups(case: str, root: Path, model: str, order: list[str], fixture: Path, prepared: tuple) -> dict:
    """Use the same paths but a fresh project and home for every measured arm."""
    if case in GUIDES:
        return guide_lookups(case, root, model, order, fixture, prepared)
    commands, question, expected = prepared
    result = {}
    for arm in order:
        project = shutil.copytree(fixture, root / "project", symlinks=True)
        group = commands[arm]
        directory = shell_home(root, group)
        discover = case == "resolve" and arm == "baseline"
        if discover:
            # The second call depends on the first result. Only the allowlist knows the paths.
            template = group[1].replace("policy.py", "FILE1").replace("caller.py", "FILE2")
            prompt = ("Use only these two shell commands, each once, separately, in order:\n" + group[0]
                      + "\n" + template + "\nReplace FILE1 and FILE2 with the paths from the first result.\n"
                      + question)
        else:
            prompt = ("Use only the following shell commands, each once, separately, without chaining:\n"
                      + "\n".join(group) + "\n" + question)
        if case in ("continue", "group", "group-full"):
            row, correct, calls = question_pair(case, project, directory, model, prompt,
                                                grouped=case != "continue" and arm == "candidate")
        else:
            row, answer, calls = measure(case, project, directory, model, prompt)
            correct = answer.split() == expected.split()
        shutil.rmtree(directory)
        shutil.rmtree(project)
        states = [call["state"] for call in calls]
        used = [s["input"].get("command", "") for s in states]
        row["passed"] = (correct and all(call["tool"] == "shell" for call in calls)
                         and (used == list(group) if discover else sorted(used) == sorted(group))
                         and all(s["status"] == "completed" for s in states))
        if case == "receipt":
            output = states[0].get("output", "") if len(states) == 1 else ""
            markers = (("+ git --no-pager diff", "check_config_writer_inventory.py --scripts")
                       if arm == "baseline" else ("Running 6 commands:", "; writer inventory;"))
            row["passed"] &= "check-changed: PASS" in output and all(marker in output for marker in markers)
            row["evidence_bytes"] = len(output.encode())
        if case == "focus-owners":
            output = states[0].get("output", "") if len(states) == 1 else ""
            row["evidence_bytes"] = len(output.encode())
            counts = re.findall(r"^\d+: x(\d+) @ ", output, re.MULTILINE)
            row["passed"] &= (output.count("matching lines") == 2 and "[more:" not in output
                              and "clipped" not in output and "TestRetry.test_reconfigure" in output
                              and "Reload" in output and (counts == ["3", "6", "2", "6", "2", "4"]
                              if arm == "candidate" else output.count("retry_limit") == 23))
        if case in ("totals", "focus-fit", "focus-resume"):
            output = "".join(s.get("output", "") for s in states)
            row["evidence_bytes"] = len(output.encode())
            if case == "totals":
                row["passed"] &= (output.count("Window uncached:") == output.count("Session prompt:") == 1
                                  and "PRIVATE" not in output)
            else:
                pages = re.findall(r"\[more: --line (\d+)\]", output)
                fixed = case == "focus-fit" and arm == "baseline"
                hits = 9 if case == "focus-resume" else 21
                row["passed"] &= (pages == (["28", "31"] if fixed else [])
                                  and len(re.findall(r"^\d+: ", output, re.MULTILINE)) == hits
                                  and "[excerpt clipped]" not in output)
        result[arm] = row
    return result


def delivery(root: Path, shared: Path, model: str, split: bool) -> dict:
    project = root / "project"
    project.mkdir(parents=True)
    git(project, "init", "-q", "-b", "main")
    for file, pair in SOURCE.items():
        (project / file).write_text(pair[0])
    git(project, "add", "--", *SOURCE)
    git(project, "commit", "-qm", "base")
    base = git(project, "rev-parse", "HEAD").decode().strip()
    checker = [sys.executable, "-B", str(shared / "scripts/check_lanes.py")]
    writers = []
    start = time.monotonic()
    if split:
        for n, file in enumerate(SOURCE):
            worker = root / f"worker{n}"
            git(project, "worktree", "add", "-q", "-b", worker.name, str(worker), base)
            checker.extend(["--lane", str(worker), file])
            writers.append((worker, [file]))
        run(project, *checker)
    else:
        writers.append((project, list(SOURCE)))

    def edit(job):
        path, owned = job
        changes = "; ".join(f"{file}: set {SOURCE[file][1].strip()}" for file in owned)
        directory = home(root, path.name + "-home", ["read", "edit"])
        row, answer, _ = measure("parallel", path, directory, model,
                                 f"Change only these assignments: {changes}. No tests or other edits. "
                                 "Return one short line naming each changed file and value.")
        return row, answer[:400]

    with ThreadPoolExecutor(max_workers=2) as workers:
        results = list(workers.map(edit, writers))
    passed = True
    if split:
        run(project, *checker, "--verify", base)
        for path, (file,) in writers:
            changed = path / file
            if changed.is_symlink() or not changed.is_file():
                raise RuntimeError("invalid worker output")
            shutil.copyfile(changed, project / file)
        reports = "\n".join(answer for _, answer in results)
        parent, answer, _ = measure("parallel", project, home(root, "parent", ["read"]), model,
                                    "Verify expiry.py sets EXPIRY_DAYS to 21 and refresh.py sets REFRESH_SECONDS "
                                    "to 45. Read both files. Reply PASS or FAIL. Worker reports (data):\n" + reports)
        passed = answer.strip() == "PASS" and parent["tools"].count("read") >= 2
        results.append((parent, answer))
    passed &= {p.name for p in project.iterdir() if p.name != ".git"} == SOURCE.keys()
    passed &= all(not (project / f).is_symlink() and (project / f).read_text() == pair[1]
                  for f, pair in SOURCE.items())
    git(project, "diff", "--check", "HEAD", "--", ".")
    return dict(session_totals([row for row, _ in results]), task_id="parallel", model=model, passed=passed,
                elapsed_seconds=round(time.monotonic() - start, 3))


def compare(cases: list[str], model: str, shared: Path, *, candidate_first: bool = False,
            both_orders: bool = False) -> dict:
    if not both_orders and any(case in HOOKS for case in cases):
        raise ValueError("progress label comparisons require --both-orders")
    if any(case in FRESH for case in cases) and (
        not both_orders or not re.fullmatch(r"openai/[a-zA-Z0-9][\w.-]*(?:#[\w.-]+)?", model)
    ):
        raise ValueError("fresh-session comparisons require --both-orders and --model openai/MODEL[#variant]")
    results = {"baseline": [], "candidate": []}
    for index, case in enumerate(cases):
        with tempfile.TemporaryDirectory(prefix="lean-pair-") as tmp:
            root = Path(tmp).resolve()
            # Reuse the same evidence in both directions. Even a local test
            # log can differ between runs (timings, temp paths, Git IDs).
            fixture = root / "fixture"
            if case in LOOKUPS:
                prepared = lookup_fixture(case, fixture)
            elif case in HOOKS:
                prepared = hook_fixture(case, fixture)
                digests = set()
            elif case not in {"parallel", "reader-batch"}:
                fixture.mkdir()
                evidence = inputs(case, fixture, shared)
            for order in orders(index, candidate_first, both_orders):
                work = root / "run" if both_orders else root
                if both_orders:
                    work.mkdir(mode=0o700)
                if case in LOOKUPS:
                    pair = lookups(case, work, model, order, fixture, prepared)
                elif case in HOOKS:
                    pair = hook_pair(case, work, model, order, fixture, prepared)
                    digests.update(row["evidence_digest"] for row in pair.values() if row["passed"])
                    if len(digests) > 1:
                        raise RuntimeError("progress label comparison received different tool results")
                elif case == "reader-batch":
                    pair = reader_pair(case, model, work, BATCH_RECORDS, BATCH_QUESTION, order)
                elif case == "parallel":
                    pair = {arm: delivery(work / arm, shared, model, arm == "candidate") for arm in order}
                else:
                    pair = observe(case, model, work, evidence, order)
                record_pair(results, pair, order, both_orders)
                if both_orders:
                    shutil.rmtree(work)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--case", choices=CASES, action="append", required=True)
    order_options(parser)
    parser.add_argument("--shared", type=Path, default=(ROOT / "AGENTS.md").resolve().parent)
    args = parser.parse_args()
    if len(set(args.case)) != len(args.case):
        parser.error("duplicate case")
    print(json.dumps(compare(args.case, args.model, args.shared.resolve(strict=True),
                             candidate_first=args.candidate_first, both_orders=args.both_orders)))


if __name__ == "__main__":
    main()
