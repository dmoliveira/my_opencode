"""Opt-in historical /review evaluations. Keep the grading key outside the reviewer workspace."""
from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shlex
import shutil
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from benchmark_lean_flow import ROOT, git, reader_profile, run, session_totals
from benchmark_lean_v2 import order_options, orders, usage_row
from gateway_v2_dependency_profile_probe import PrivateRuntime
from lean_review import SENSITIVE


class Case(NamedTuple):
    pr: int
    revision: str
    marker: str = ""
    defect: str = ""
    fix: str = ""


# One finding per positive. Controls mean no known introduced defect, not proof of correctness.
CASES = (
    Case(832, "ed0bd1917967f6551cf94847f4e3c7a7af7f19d4", "start = data.find(name)",
         "check_changed.py: byte prefilter skips valid equivalent Python imports (normalized "
         "identifiers or source encoding), omitting dependent tests.", "876"),
    Case(874, "f27d7c1a6ee67bd97870caee649be270c0e2a53b"),
    Case(860, "42264b78f9ed1c6d3b8319926e520e91cc643740"),
    Case(834, "ceb38c35d6023a12cefbda37d199a51a784630f6", "enumerate(pairwise(steps), 2)",
         "lean_context.py: Uncached input sums only comparable follow-ups, dropping the first "
         "measured request or an unpaired reset/compaction from the reported total.", "836"),
    Case(861, "25cb53d7d5fd4663a6262079ae5d69d31789015c", 'next_page = f"; next: {command}"',
         "lean_review.py: new continuation text breaks benchmark_review.py's literal page check; "
         "multi-page replays silently stop after the first page.", "66422fa6"),
    Case(868, "87abc22cdeaa69ccfc760617dc295fb1c32d3dba"),
)
RULE = ("When the preview is partial, read the changed implementation most likely to affect callers "
        "before concluding. Check boundary inputs and unchanged consumers of changed outputs.")
HELPER = "~/.local/bin/opencode-review selected"


def snapshot(source: Path, project: Path, revision: str) -> None:
    """Keep real commit/first-parent IDs without a remote, later refs or a linked worktree."""
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    git(project, "fetch", "--quiet", "--no-tags", "--depth=2", "--no-recurse-submodules",
        "--no-write-fetch-head", str(source), revision)
    git(project, "update-ref", "HEAD", revision)
    changed = set(git(project, "diff", "--no-renames", "--name-only", "-z",
                      "HEAD^1", "HEAD", "--").decode().split("\0")[:-1])
    # Materialize regular source and test context plus the reviewed files. Never check
    # out historical runtime config, skills, instructions, symlinks or credentials.
    paths = []
    for item in git(project, "ls-tree", "-rz", "HEAD").split(b"\0")[:-1]:
        meta, path = item.decode().split("\t", 1)
        if not meta.startswith(("100644 ", "100755 ")) or SENSITIVE.search(path):
            continue
        if re.fullmatch(r"(scripts|tests)/[\w.-]+\.py", path) or (
            path in changed and re.fullmatch(
                r"Makefile|README\.md|docs/[\w.-]+\.md|scripts/config_writer_sink_manifest\.json|"
                r"profiles/lean-v2\.json|plugin/persistent-v2/test/[\w.-]+\.py", path
            )
        ):
            paths.append(path)
    if not changed or changed.difference(paths):
        raise ValueError("unreviewed historical paths; check this case before running it")
    git(project, "read-tree", "HEAD")
    git(project, "checkout-index", "--", *paths)


class ReviewRuntime(PrivateRuntime):
    """Only the opt-in live benchmark uses OpenCode's existing provider storage."""
    wait_timeout = 120

    def environment(self) -> dict[str, str]:
        env = super().environment()
        # As in measure_turns, let V2 resolve live credentials in its own store.
        # A fresh DB can list the same models but lack the active account.
        env.pop("OPENCODE_DB")
        env["XDG_DATA_HOME"] = os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share"))
        env.pop("OPENCODE_DISABLE_DEFAULT_PLUGINS")
        env.pop("OPENCODE_DISABLE_MODELS_FETCH")
        return env


def configure(runtime: PrivateRuntime, candidate: bool) -> None:
    root = runtime.root
    settings = reader_profile()
    settings.update(update="disable", snapshots=False)
    if candidate:
        settings["agents"]["reviewer"]["system"] += "\n" + RULE
    config = root / "home/.config/opencode"
    config.mkdir(parents=True)
    (config / "opencode.json").write_text(json.dumps(settings))
    shutil.copyfile(ROOT / "instructions/shell_strategy.md", config / "lean-shell.md")
    helper = root / "home/.local/bin/opencode-review"
    helper.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / "scripts/lean_review.py", helper)
    helper.chmod(0o700)
    (root / "tmp").mkdir()
    (root / "bin").mkdir()
    (root / "bin/python3").symlink_to(sys.executable)
    # The installed helper reads its own user message with `opencode api`.
    # Never let that nested CLI auto-discover or start the shared service.
    launcher = root / "bin/opencode"
    launcher.write_text(f'#!/bin/sh\nexec {shlex.quote(runtime.binary)} '
                        f'--server http://127.0.0.1:{runtime.port} "$@"\n')
    launcher.chmod(0o700)


def model_ref(model: str) -> dict:
    provider, _, name = model.partition("/")
    name, _, variant = name.partition("#")
    if not provider or not name:
        raise ValueError("expected provider/model#variant")
    return {"providerID": provider, "id": name, **({"variant": variant} if variant else {})}


def dispatch(runtime: PrivateRuntime, revision: str, model: str) -> tuple[list[dict], list[dict]]:
    # Use the actual command and its isolated reviewer. The parent gets the result
    # automatically; restrict it to a tool-free receipt rather than a second review.
    ref = model_ref(model)
    parent = runtime.mutate("POST", "/api/session", {
        "title": "Historical review", "agent": "handoff-reader", "model": ref,
        "location": {"directory": str(runtime.root / "project")},
    })["data"]["id"]
    runtime.mutate("PATCH", f"/api/session/{parent}", {"archived": True})
    runtime.mutate("POST", f"/api/session/{parent}/command", {"name": "review", "text": "commit " + revision})
    runtime.mutate("POST", f"/api/experimental/session/{parent}/wait")
    child, = runtime.request("GET", "/api/session?parentID=" + parent)["data"]
    if child.get("agent") != "reviewer" or child.get("parentID") != parent:
        raise RuntimeError("expected one reviewer child")
    result = []
    for session in (child["id"], parent):
        runtime.mutate("POST", f"/api/experimental/session/{session}/wait")
        if session != parent:
            runtime.mutate("PATCH", f"/api/session/{session}", {"archived": True})
        info = runtime.request("GET", f"/api/session/{session}")["data"]
        messages = runtime.request("GET", f"/api/session/{session}/context")["data"]
        if info.get("outcome") != "succeeded":
            reason = next((m["error"]["type"] for m in messages if m.get("error")), "incomplete")
            raise RuntimeError(f"review failed ({reason}); no comparison")
        if not ref.items() <= info["model"].items():
            raise RuntimeError("unexpected model; no comparison")
        result.append([m for m in messages if m["type"] == "assistant"])
    return result[0], result[1]


def observation(case: Case, model: str, elapsed: float, review: list[dict], parent: list[dict]) -> tuple[dict, str]:
    rows, evidence = [], []
    failures = Counter()
    previews = failed_turns = 0
    for agent, steps in (("reviewer", review), ("handoff-reader", parent)):
        if (not steps or steps[-1].get("finish") != "stop"
                or any(s.get("error") or s["agent"] != agent for s in steps)):
            raise RuntimeError("incomplete assistant response")
        batches = [[p for p in s["content"] if p["type"] == "tool"] for s in steps]
        tools = [tool for batch in batches for tool in batch]
        names = [t["name"] for t in tools]
        if agent == "handoff-reader" and tools:
            raise RuntimeError("unexpected parent tools")
        # Several denied calls can cost one turn, or share a turn with a useful read.
        failed_turns += sum(all(t["state"]["status"] == "error" for t in batch) for batch in batches if batch)
        for tool in tools:
            state = tool["state"]
            # A denied follow-up is measured work, not grounds to reroll a review.
            if state["status"] == "error":
                failures[tool["name"]] += 1
                continue
            if state["status"] != "completed" or tool["name"] not in ("shell", "read"):
                raise RuntimeError("incomplete or unexpected reviewer tool")
            text = "\n".join(p["text"] for p in state["content"] if p["type"] == "text")
            if tool["name"] == "shell":
                if state["input"]["command"] != HELPER or case.revision not in text:
                    raise RuntimeError("incorrect revision or preview command")
                previews += 1
            evidence.append(text)
        rows.append(usage_row("", model, steps, names, 0))
    answer = "\n".join(p["text"] for p in review[-1]["content"] if p["type"] == "text").strip()
    if not previews or not answer:
        raise RuntimeError("missing reviewer preview or answer")
    row = dict(session_totals(rows), model=model, elapsed_seconds=round(elapsed, 3),
               failed_tools=failures.total(), failed_by_tool=dict(failures), failed_only_turns=failed_turns)
    if case.marker:
        row["visible"] = any(case.marker in text for text in evidence)
    return row, answer


def trial(case: Case, model: str, root: Path, candidate: bool) -> tuple[dict, str]:
    started = time.monotonic()
    runtime = ReviewRuntime(shutil.which("opencode"), root, started + 120)
    configure(runtime, candidate)
    try:
        runtime.start()
        runtime.ready()
        review, parent = dispatch(runtime, case.revision, model)
        return observation(case, model, time.monotonic() - started, review, parent)
    finally:
        runtime.close(time.monotonic() + 5)


def lead(source: Path, fix: str, exclude: set[str]) -> str:
    """Trace one replaced line. Blame is a lead, not proof of introduction."""
    parent = fix + "^1"
    patch = git(source, "diff", "--no-ext-diff", "--no-textconv", "--no-renames", "--diff-filter=M",
                "-U0", parent, fix, "--", "scripts/*.py", "tests/benchmark*.py")
    for section in patch.split(b"\ndiff --git "):
        path = re.search(rb"(?m)^--- a/((?:scripts|tests)/[\w.-]+\.py)$", section)
        old = re.search(rb"(?m)^@@ -([1-9]\d*)(?:,[1-9]\d*)? \+", section)
        if not path or not old:
            continue
        name, line = path[1].decode(), old[1].decode()
        before = git(source, "blame", "--first-parent", "--no-textconv", "--porcelain", "-L", f"{line},+1",
                     parent, "--", name).split()[0].decode()
        recent = git(source, "log", "--first-parent", "-5", "--format=%H", parent, "--", name).decode()
        other = next((r[:10] for r in recent.splitlines() if r != before and r not in exclude), "-")
        return f"{fix[:10]} prior={before[:10]} comparison={other}"
    return fix[:10]


def discover() -> None:
    """Suggest fixes for human triage; a fix is not the change to review."""
    for case in CASES:
        label = f"fixed by {case.fix}" if case.defect else "control"
        print(f"#{case.pr} {case.revision[:10]} {label}")
    history = git(ROOT, "log", "--first-parent", "--min-parents=1", "-200", "--format=%H %s", "--").decode(errors="replace")
    fixes = [line.split()[0] for line in history.splitlines()
             if re.search(r"\b(fix|revert|rollback)\b", line, re.I)]
    exclude = set(fixes) | {c.revision for c in CASES if c.defect}
    print("Unverified fix/revert leads: prior line owner and same-file comparison")
    with ThreadPoolExecutor(4) as workers:
        for result in workers.map(lambda fix: lead(ROOT, fix, exclude), fixes[:12]):
            print(result)


def collect(cases: list[Case], model: str, directory: Path, *, compare: bool,
            both_orders: bool = False, candidate_first: bool = False) -> None:
    model_ref(model)
    if not shutil.which("opencode"):
        raise ValueError("OpenCode V2 is required")
    if not cases or len(set(cases)) != len(cases):
        raise ValueError("select distinct cases")
    directory.mkdir(mode=0o700)
    key, reviews = {}, {}
    version = run(ROOT, "opencode", "--version").decode().strip()
    manifest = {"version": version, "model": model, "candidate_rule": RULE if compare else None,
                "cases": {str(c.pr): c.revision for c in cases}, "both_orders": both_orders, "key": key}
    with tempfile.TemporaryDirectory(prefix="historical-review-") as temp:
        base = Path(temp).resolve()
        # Verify the entire selection before spending any model calls. The
        # reviewer sees only its own snapshot, copied to a stable absolute path.
        for case in cases:
            snapshot(ROOT, base / str(case.pr), case.revision)
        for index, case in enumerate(cases):
            for order in orders(index, candidate_first, both_orders):
                task = f"pr-{case.pr}" + (f":{order[0]}-first" if both_orders else "")
                arms = order if compare else ["baseline"]
                for arm in arms:
                    root = base / "trial"
                    shutil.copytree(base / str(case.pr), root / "project")
                    row, answer = trial(case, model, root, arm == "candidate")
                    shutil.rmtree(root)
                    # Random per-review IDs blind order and prevent cross-run grades.
                    code = f"{task}-{secrets.token_hex(6)}"
                    key[code] = {"arm": arm, "task": task, "pr": case.pr, "row": row}
                    grade = {"caught": None} if case.defect else {"noise": None}
                    reviews[code] = {"answer": answer, "rubric": case.defect or "Adjudicate control findings", **grade}
                # Preserve finished pairs on interruption, but never score a partial suite.
                # Neither arm names nor visibility measurements belong in the grading sheet.
                for name, data in (("key", manifest), ("reviews", reviews)):
                    (directory / f"{name}.json").write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")


def score(manifest: dict, reviews: dict) -> dict:
    """One binary result per trial for efficiency; retain noise and visibility separately."""
    cases = {str(c.pr): c for c in CASES}
    arms = ["baseline", "candidate"] if manifest["candidate_rule"] else ["baseline"]
    suffixes = (":baseline-first", ":candidate-first") if manifest["both_orders"] else ("",)
    expected = {(arm, f"pr-{pr}{suffix}") for arm in arms for pr in manifest["cases"] for suffix in suffixes}
    if (not expected or reviews.keys() != manifest["key"].keys()
            or any(cases[pr].revision != rev for pr, rev in manifest["cases"].items())):
        raise ValueError("incomplete or mismatched review set")
    results = {arm: [] for arm in arms}
    for code, item in manifest["key"].items():
        arm, task, row = item["arm"], item["task"], item["row"]
        case, grade = cases[str(item["pr"])], reviews[code]
        if ((arm, task) not in expected or task.split(":")[0] != f"pr-{case.pr}"
                or row["model"] != manifest["model"]):
            raise ValueError("unmatched trial")
        expected.remove((arm, task))
        if case.defect:
            if type(grade.get("caught")) is not bool or type(row.get("visible")) is not bool:
                raise ValueError(f"{code}: grade caught as true or false")
            passed = grade["caught"]
        else:
            if type(grade.get("noise")) is not int or grade["noise"] < 0:
                raise ValueError(f"{code}: count unsupported findings after checking for real bugs")
            passed = grade["noise"] == 0
            row = dict(row, noise=grade["noise"])
        results[arm].append(dict(row, task_id=task, passed=passed))
    if expected:
        raise ValueError("missing trial")
    return results


def summarize(rows: list[dict]) -> dict:
    defects = [r for r in rows if "visible" in r]
    controls = [r for r in rows if "noise" in r]
    caught = sum(r["passed"] for r in defects)
    noise = sum(r["noise"] for r in controls)
    # Older grading keys recorded only the total. Don't count missing details as zero.
    detailed = all("failed_by_tool" in r and "failed_only_turns" in r for r in rows)
    failures = Counter()
    if detailed:
        for row in rows:
            failures.update(row["failed_by_tool"])
    return {
        "defect_reviews": len(defects), "caught": caught,
        "recall": caught / len(defects) if defects else None,
        "visible": sum(r["visible"] for r in defects),
        "missed_despite_visibility": sum(r["visible"] and not r["passed"] for r in defects),
        "control_reviews": len(controls), "noise": noise,
        "noise_per_control": noise / len(controls) if controls else None,
        "turns": sum(r["turns"] for r in rows),
        "failed_tools": sum(r["failed_tools"] for r in rows),
        "failed_by_tool": dict(failures) if detailed else None,
        "failed_only_turns": sum(r["failed_only_turns"] for r in rows) if detailed else None,
        "uncached": sum(r["prompt_tokens"] - r["cached_prompt_tokens"] for r in rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("discover", help="list the pilot and local fix/revert candidates (offline)")
    for name in ("review", "compare"):
        command = commands.add_parser(name, help="run the current reviewer" if name == "review" else "run matched pairs")
        command.add_argument("--model", required=True, help="provider/model#variant")
        command.add_argument("--out", type=Path, help="new private directory (default runtime/eval-ID)")
        command.add_argument("--case", type=int, action="append", choices=[c.pr for c in CASES])
        if name == "compare":
            order_options(command)
    report = commands.add_parser("report", help="score a completed grading sheet (offline)")
    report.add_argument("directory", type=Path)
    report.add_argument("--pairs", action="store_true", help="emit counts for evaluate_efficiency.py")
    args = parser.parse_args()
    if args.action == "discover":
        discover()
    elif args.action == "report":
        key, reviews = (json.loads((args.directory / f"{name}.json").read_text()) for name in ("key", "reviews"))
        results = score(key, reviews)
        if args.pairs and "candidate" not in results:
            parser.error("--pairs requires a compare run")
        print(json.dumps(results if args.pairs else {k: summarize(v) for k, v in results.items()}, indent=2))
    else:
        lookup = {c.pr: c for c in CASES}
        cases = [lookup[pr] for pr in args.case] if args.case else list(CASES)
        directory = args.out
        if directory is None:
            runtime = ROOT / "runtime"
            runtime.mkdir(mode=0o700, exist_ok=True)
            if runtime.is_symlink():
                parser.error("use --out instead of a linked runtime directory")
            directory = runtime / ("eval-" + secrets.token_hex(6))
        collect(cases, args.model, directory, compare=args.action == "compare",
                both_orders=getattr(args, "both_orders", False), candidate_first=getattr(args, "candidate_first", False))
        print(f"Grade {directory / 'reviews.json'} before running report.")


if __name__ == "__main__":
    main()
