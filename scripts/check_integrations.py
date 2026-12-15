"""On-demand, no-database preflight for this repository's optional integrations."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCOPE = "dmoliveira/my_opencode"


def check_shared(root: Path) -> Path:
    shared = (root / "AGENTS.md").resolve(strict=True).parent
    if (root / ".agents").resolve(strict=True) != (shared / ".agents").resolve(strict=True):
        raise ValueError("AGENTS.md and .agents point to different shared checkouts")
    for name in ("scripts/evaluate_efficiency.py", "docs/execution-contract.md"):
        if not (shared / name).is_file():
            raise ValueError(f"missing shared {name}")
    if not any((shared / ".agents/skills").glob("*/SKILL.md")):
        raise ValueError("missing portable skills")
    return shared


def declared_options(script: Path) -> set[str]:
    """Read literal argparse flags and choices without running the checkout."""
    import ast

    try:
        if not script.is_file() or script.stat().st_size > 256 * 1024:
            return set()
        tree = ast.parse(script.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeError, RecursionError):
        # A parse error can include an entire line of private source.
        return set()
    options = set()
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument"):
            continue
        flags = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        options.update(flags)
        for keyword in node.keywords:
            if keyword.arg == "choices" and isinstance(keyword.value, (ast.List, ast.Tuple, ast.Set)):
                options.update(f"{flag} {item.value}" for flag in flags for item in keyword.value.elts
                               if isinstance(item, ast.Constant) and isinstance(item.value, str))
    return options


def report_gaps(shared: Path) -> list[str]:
    missing = []
    for name, options in (
        ("evaluate_efficiency.py", ("--input", "--zero-cost-unknown", "--compact", "--brief", "--strict-tasks", "--by-order")),
        ("slash_command_audit.py", ("--profile", "--json")),
        ("agent_bash.py", ("--view ci", "--view ci-brief", "--view actions", "--view pr", "--view matches",
                           "--view diff", "--view checks", "--view unittest", "--from-log", "--since-log", "--failure",
                           "--failure-start", "--match-file", "--match-start", "--diff-file", "--diff-start",
                           "--diff-hunk")),
        ("check_lanes.py", ("--lane", "--verify", "--tips")),
        ("checkout_summary.py", ("roots", "--remote")),
        ("check_merge.py", ("root", "pr", "merge", "--digests", "--preserve")),
        ("capture_digests.py", ("--root", "--preserve", "output", "paths")),
    ):
        declared = declared_options(shared / "scripts" / name)
        missing.extend(f"{name} {option}" for option in options if option not in declared)
    if not (shared / "scripts/output_views.py").is_file():
        missing.append("output_views.py")
    return missing


def read(*args: str) -> str:
    return subprocess.run(
        args, cwd=ROOT, check=True, capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
        env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_EDITOR="true"),
    ).stdout.strip()


def source_id(root: Path) -> str:
    """Match Codememory build.rs without running anything from that checkout."""
    files = [root / name for name in ("Cargo.toml", "Cargo.lock", "build.rs")]
    files.extend(p for p in (root / "src").rglob("*")
                 if p.suffix in {".rs", ".sql"} and not p.is_symlink() and p.is_file())
    digest = hashlib.sha256()
    for path in sorted(files):  # Rust PathBuf sorts by component, not by slash-delimited string.
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()[:16]


def check_oc() -> str:
    binary = shutil.which("oc")
    if not binary:
        raise ValueError("missing oc or broken link; run make install-oc in Codememory")
    path = Path(binary).resolve(strict=True)
    if "target" in path.parts or (path.parent.parent / ".git").exists():
        raise ValueError("oc points into a development checkout; install a standalone release")
    version = read(binary, "--version")
    checkout = os.getenv("OC_SOURCE")
    if checkout and not version.endswith("+" + source_id(Path(checkout).expanduser())):
        raise ValueError("oc differs from OC_SOURCE; rebuild with make install-oc")
    pickup = read(binary, "pickup", "--help")
    required = {"--task", "--session", "--scope", "--limit-bytes"}
    if (not version.startswith("codememory ") or "pickup [OPTIONS]" not in pickup
            or not required.issubset(pickup.split())):
        raise ValueError("oc lacks scoped, bounded task/session pickup; update with make install-oc")
    if "--limit " not in read(binary, "resume", "--help"):
        raise ValueError("oc lacks bounded resume")
    config = json.loads(read(binary, "config", "--format", "json"))
    if config["defaults"]["scope_key"] != SCOPE:
        raise ValueError("unexpected default scope")
    db = config["database"]
    if db["backend"] == "sqlite":
        store = Path(db["path"])
        if not store.is_file():
            raise ValueError("selected SQLite store is missing; verify routing before initialization")
        if not (ROOT / ".codememory/config.yaml").exists() and not os.getenv("CODEMEMORY_SQLITE_PATH"):
            common = read("git", "--no-pager", "rev-parse", "--path-format=absolute", "--git-common-dir")
            owner = Path(common).parent / ".codememory"
            expected = owner / "config.yaml"
            if not expected.exists():
                expected = owner / "config.sqlite.yaml"
            if not expected.samefile(config["config_path"]):
                raise ValueError("oc selected a different worktree's config")
    return version


def main() -> int:
    try:
        shared = check_shared(ROOT)
        tools = os.getenv("SHARED_TOOLS")
        missing = report_gaps(Path(tools).expanduser() if tools else shared)
        if tools and missing:
            raise ValueError("SHARED_TOOLS missing report options: " + ", ".join(missing))
        version = check_oc()
    except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, TypeError,
            json.JSONDecodeError, UnicodeError):
        print("Integration check failed: verify shared links, oc capabilities and repository config")
        return 1
    except ValueError as error:
        print(f"Integration check failed: {error}")
        return 1
    print(f"OK: shared instructions and skills; {version}, bounded pickup/resume, {SCOPE}")
    if missing:
        print("Optional tools: linked checkout missing " + ", ".join(missing)
              + ". Check an updated checkout with SHARED_TOOLS=/path/to/agents_md.")
    else:
        print("OK: shared benchmark, V2 audit, output views, checkout summaries, lane and merge checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
