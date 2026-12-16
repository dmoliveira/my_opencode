"""Opt-in matched runs: change the profile or the model, never both."""

from __future__ import annotations

import argparse
import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from lean_context import load_profile

TASKS = {
    "bug": "Fix _run_git in scripts/changes_command.py so nonzero exits are returned instead of raising. Change only the incorrect boolean.",
    "refactor": "Replace only the final manual deduplication loop in scripts/changes_command.py with a one-line return using dict.fromkeys, preserving order and list type.",
    "docs": "Create usage.md with one shell example running scripts/changes_command.py to explain changes from main to HEAD as JSON. Include both ref flags.",
    "review": "Inspect _parse_paths in scripts/changes_command.py. Identify a concrete bug with a valid unquoted Git diff header and give a failing example. No edits.",
    "explore": "Find the function that checks whether the command catalog covers the handbook. Name the function, script, catalog and handbook paths. No edits.",
}
LOOKUPS = {
    "refs": (
        ("Which function parses the changes explanation command's flags? Give its script, function, "
         "base and head flags and their defaults. No edits."),
        ("changes_command.py", "command_explain", "--base", "main", "--head", "HEAD"),
    ),
    "rollback": (
        ("Find the shared hotfix failure codes for a missing rollback checkpoint and a missing "
         "timeline event. Give the file, both constant names and their exact string values. No edits."),
        ("flow_reason_codes.py", "HOTFIX_ROLLBACK_CHECKPOINT_MISSING", "rollback_checkpoint_missing",
         "HOTFIX_TIMELINE_EVENT_MISSING", "timeline_event_missing"),
    ),
    "paths": (
        ("Which function classifies changed paths as tests? Give its script, function name, "
         "directory prefix and both suffixes verbatim. No edits."),
        ("changes_command.py", "_classify", "tests/", "_test.py", "selftest.py"),
    ),
}
EDIT_TARGET = {"bug": "scripts/changes_command.py", "refactor": "scripts/changes_command.py",
               "docs": "usage.md"}
FIXTURE_REF = "0eb16bbd03992a2ccc88dd61ca9c0c37dff09553"


def git(*args: str) -> bytes:
    return subprocess.check_output(
        ["git", "--no-pager", *args], cwd=ROOT, stdin=subprocess.DEVNULL, timeout=10,
        env=dict(os.environ, GIT_EDITOR="true", GIT_TERMINAL_PROMPT="0", GIT_NO_LAZY_FETCH="1"),
    )


def fixture_files() -> dict[str, bytes]:
    # The review and refactor exercises depend on the old, buggy path parser.
    # Production fixes must not silently turn them into impossible tasks.
    return {
        "changes_command.py": git("show", f"{FIXTURE_REF}:scripts/changes_command.py"),
        "flow_reason_codes.py": (ROOT / "scripts/flow_reason_codes.py").read_bytes(),
        "command_doc_check.py": (ROOT / "scripts/command_doc_check.py").read_bytes(),
    }


class Profile(NamedTuple):
    name: str
    config: dict
    files: dict[str, bytes]


def profile(revision: str | None = None) -> Profile:
    """Freeze config and instructions once. Only disposable homes vary by run."""
    if revision is None:
        name = "lean"
        config = load_profile()
        files = {"lean-shell.md": (ROOT / "instructions/shell_strategy.md").read_bytes()}
    else:
        name = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
        shell = "instructions/shell_strategy.md"
        archive = git("archive", "--format=tar", name, "--", "opencode.json", shell, "agent/*.md")
        # Read only regular members; never extract the archive into the filesystem.
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tree:
            data = {m.name: tree.extractfile(m).read() for m in tree if m.isfile()}
        config = json.loads(data["opencode.json"])
        files = {path: body for path, body in data.items() if re.fullmatch(r"agent/[\w.-]+\.md", path)}
        files[f"my_opencode/{shell}"] = data[shell]
        if (ROOT / "AGENTS.md").is_file():
            files["my_opencode/AGENTS.md"] = (ROOT / "AGENTS.md").read_bytes()
    for key in ("provider", "providers", "mcp", "plugin", "plugins", "permission", "small_model"):
        config.pop(key, None)
    return Profile(name, config, files)


def in_scope(project: Path, initial: dict[Path, bytes], task: str) -> bool:
    """An otherwise correct answer fails if it modifies an unrelated fixture."""
    target = project / EDIT_TARGET[task] if task in EDIT_TARGET else None
    files = set()
    for path in project.rglob("*"):
        if path.is_symlink():
            return False
        if not path.is_dir():
            files.add(path)
    expected = set(initial)
    if target:
        expected.add(target)
    return files == expected and all(
        path.is_file() and (path == target or path.read_bytes() == initial[path])
        for path in files
    )


def passed(task: str, project: Path, original: str, answer: str) -> bool:
    # Grade edits without importing or executing generated code.
    if task in {"bug", "refactor"}:
        expected = original
        if task == "refactor":
            start = original.index("    deduped:")
            end = original.index("\n\n\ndef _classify", start)
            expected = original[:start] + "    return list(dict.fromkeys(paths))" + original[end:]
        try:
            actual = (project / "scripts/changes_command.py").read_text()
            return ast.dump(ast.parse(actual)) == ast.dump(ast.parse(expected))
        except (OSError, SyntaxError):
            return False
    if task == "docs":
        doc = project / "usage.md"
        return doc.is_file() and any(
            all(token in line for token in
                ("scripts/changes_command.py explain", "--base main", "--head HEAD", "--json"))
            for line in doc.read_text().replace("\\\n", " ").splitlines()
        )
    if task == "review":
        return "diff --git " in answer and "space" in answer.lower() and "split" in answer
    if task in LOOKUPS:
        return all(token in answer for token in LOOKUPS[task][1])
    return bool(re.search(r"\bmain\b", answer)) and all(
        name in answer for name in ("command_doc_check.py", "opencode.json", "docs/command-handbook.md")
    )


Delivery = str | tuple[str, ...] | None


def attachment_args(via: Delivery) -> list[str]:
    """Attach only synthetic fixture names, in order. Keep contents out of argv."""
    if via in (None, "stdin"):
        return []
    if via == "file":
        return ["--file", "evidence.txt"]
    if (not isinstance(via, tuple) or not via or len(set(via)) != len(via)
            or not all(re.fullmatch(r"record-[1-8]\.txt", name) for name in via)):
        raise ValueError("expected distinct handoff fixtures")
    return [arg for name in via for arg in ("--file", name)]


def measure(task: str, project: Path, home: Path, model: str, prompt: str, *,
            evidence_via: Delivery = None, agent: str = "build") -> tuple[dict, str, list]:
    row, answers, tools = measure_turns(task, project, home, model, (prompt,), evidence_via=evidence_via, agent=agent)
    return row, answers[0], tools[0]


def measure_turns(task: str, project: Path, home: Path, model: str,
                  messages: tuple[str, ...], *, evidence_via: Delivery = None,
                  agent: str = "build") -> tuple[dict, list[str], list[list]]:
    """One archived session. Keep each user turn's answer and calls separate for grading."""
    if evidence_via is not None and len(messages) != 1:
        raise ValueError("inline evidence requires a single message")
    attachment = attachment_args(evidence_via)
    payload = (project / "evidence.txt").read_text(encoding="utf-8") if evidence_via == "stdin" else None
    env = {
        "PATH": str(home / "bin") + os.pathsep + os.environ["PATH"], "CI": "true", "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        # Keep auth in OpenCode's own store. Never copy credentials into a fixture.
        "XDG_DATA_HOME": os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")),
    }
    session = None
    elapsed = 0.0
    steps, counts, answers, tools = [], [], [], []
    for message in messages:
        scope = ["--session", session] if session else ["--archived", "--title", f"Lean benchmark: {task}"]
        start = time.monotonic()
        result = subprocess.run(
            ["opencode", "run", "--standalone", "--format", "json", "--model", model,
             "--agent", agent, *scope, *attachment, message],
            cwd=project, env=env, input=payload, stdin=None if payload is not None else subprocess.DEVNULL,
            capture_output=True, text=True, timeout=120, check=True,
        )
        elapsed += time.monotonic() - start
        events = [json.loads(line) for line in result.stdout.splitlines() if line]
        completed = [e for e in events if e["type"] == "step_finish"]
        if not completed or any(e["type"] == "error" for e in events):
            raise RuntimeError(f"{task}: model request failed; no comparison")
        if len(messages) > 1:
            if session is None:
                session = completed[0].get("sessionID")
            if (not isinstance(session, str) or not re.fullmatch(r"ses_[A-Za-z0-9_-]+", session)
                    or any(e.get("sessionID") != session for e in events)):
                raise RuntimeError(f"{task}: missing or inconsistent session; no comparison")
        steps.extend(e["part"] for e in completed)
        counts.append(len(completed))
        answers.append(" ".join(e["part"]["text"] for e in events if e["type"] == "text"))
        tools.append([e["part"] for e in events if e["type"] == "tool_use"])
    row = usage_row(task, model, steps, [tool["tool"] for group in tools for tool in group], elapsed)
    if len(messages) > 1:
        row["user_turn_steps"] = counts
    return row, answers, tools


def usage_row(task: str, model: str, steps: list[dict], tools: list[str], elapsed: float) -> dict:
    """CLI step_finish parts and native assistant messages share the same usage fields."""
    usage = [step["tokens"] for step in steps]
    prompts = [t["input"] + t["cache"]["read"] + t["cache"]["write"] for t in usage]
    reads = [t["cache"]["read"] for t in usage]
    return {
        "task_id": task, "model": model, "elapsed_seconds": round(elapsed, 3), "turns": len(steps),
        "tools": tools,
        "prompt_tokens": sum(prompts),
        "cached_prompt_tokens": sum(reads),
        "initial_prompt_tokens": prompts[0],
        "initial_cached_prompt_tokens": reads[0],
        "session_prompts": [[[prompt, read] for prompt, read in zip(prompts, reads, strict=True)]],
        "completion_tokens": sum(t["output"] + t["reasoning"] for t in usage),
        "cost_usd": sum(step["cost"] for step in steps),
    }


def run(task: str, model: str, fixtures: dict[str, bytes], selected: Profile, home: Path) -> dict:
    home.mkdir(mode=0o700)
    try:
        project = home / "fixture"
        scripts = project / "scripts"
        scripts.mkdir(parents=True)
        for filename, data in fixtures.items():
            (scripts / filename).write_bytes(data)
        source = scripts / "changes_command.py"
        original = fixtures[source.name].decode()
        initial = {scripts / path: data for path, data in fixtures.items()}
        if task == "bug":
            initial[source] = original.replace("check=False", "check=True", 1).encode()
            source.write_bytes(initial[source])

        base = home / ".config/opencode"
        for name, contents in selected.files.items():
            target = base / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)

        # Task-specific permissions belong to this disposable home alone.
        config = selected.config.copy()
        actions = ["read", "grep", "glob"]
        if task in EDIT_TARGET:
            actions.append("edit")
        config["permissions"] = [{"action": "*", "resource": "*", "effect": "deny"}] + [
            {"action": action, "resource": "*", "effect": "allow"}
            for action in actions
        ]
        (base / "opencode.json").write_text(json.dumps(config))
        prompt = LOOKUPS[task][0] if task in LOOKUPS else TASKS[task]
        prompt += " Use only the provided files. No shell, tests or delegation. Reply briefly."
        row, answer, _ = measure(task, project, home, model, prompt)
        row["profile"] = selected.name
        row["passed"] = in_scope(project, initial, task) and passed(task, project, original, answer)
        return row
    finally:
        shutil.rmtree(home)


def order_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--candidate-first", action="store_true", help="reverse the alternating run order")
    parser.add_argument("--both-orders", action="store_true",
                        help="run each pair twice in opposite orders (twice the model calls)")


def orders(index: int, candidate_first: bool, both_orders: bool):
    first = ["baseline", "candidate"]
    if bool(index % 2) != candidate_first:
        first.reverse()
    yield first
    if both_orders:
        yield first[::-1]


def record_pair(results: dict, pair: dict, order: list[str], both_orders: bool) -> None:
    for arm, rows in results.items():
        row = pair[arm]
        if both_orders:
            row = {**row, "task_id": f"{row['task_id']}:{order[0]}-first"}
        rows.append(row)


def compare(tasks: list[str], model: str, candidate_model: str | None, baseline: str, *,
            candidate_first: bool = False, both_orders: bool = False) -> dict:
    # Freeze both arms' fixtures and validate the rubric before spending a model call.
    fixtures = fixture_files()
    for task in tasks:
        if task in LOOKUPS:
            filename, *keys = LOOKUPS[task][1]
            if filename not in fixtures or not all(key.encode() in fixtures[filename] for key in keys):
                raise ValueError(f"{task}: lookup rubric disagrees with its fixture")
    lean = profile()
    profiles = {"baseline": profile(baseline) if candidate_model is None else lean, "candidate": lean}
    results = {"baseline": [], "candidate": []}
    for i, task in enumerate(tasks):
        # V2 includes absolute instruction paths in the prompt. Reuse the
        # pathname within a pair, but rebuild the whole home for each arm.
        with tempfile.TemporaryDirectory(prefix="lean-v2-") as directory:
            home = Path(directory).resolve() / "home"
            for order in orders(i, candidate_first, both_orders):
                pair = {}
                for arm in order:
                    selected = model if arm == "baseline" else candidate_model or model
                    pair[arm] = run(task, selected, fixtures, profiles[arm], home)
                record_pair(results, pair, order, both_orders)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, help="baseline model, e.g. provider/model#variant")
    order_options(parser)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--baseline", default="0eb16bbd", help="Git revision for a profile comparison")
    mode.add_argument("--candidate-model", help="compare two models using the lean profile on both sides")
    subset = parser.add_mutually_exclusive_group()
    subset.add_argument("--task", choices=[*TASKS, *LOOKUPS], action="append", help="repeat to select tasks")
    subset.add_argument("--lookups", action="store_true", help="four read-only searches instead of the mixed suite")
    args = parser.parse_args()
    tasks = ["explore", *LOOKUPS] if args.lookups else args.task or list(TASKS)
    if len(set(tasks)) != len(tasks):
        parser.error("duplicate --task")
    print(json.dumps(compare(tasks, args.model, args.candidate_model, args.baseline,
                             candidate_first=args.candidate_first, both_orders=args.both_orders), indent=2))
