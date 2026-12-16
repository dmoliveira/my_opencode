"""Preview a native lean V2 workflow refresh or stage it in a new private home."""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from config_layering import _serialize_config
from config_reader import MAX_CONFIG_BYTES, _parse_config_text
from lean_review import git

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(".config/opencode")
PROFILE = CONFIG / "lean-v2.json"
SHELL = CONFIG / "lean-shell.md"
HELPER = Path(".local/bin/opencode-review")
SOURCES = {
    PROFILE: "opencode.json",
    SHELL: "instructions/shell_strategy.md",
    HELPER: "scripts/lean_review.py",
}


def baseline(revision: str) -> dict[Path, bytes]:
    """Read only the three original artifacts. Never execute a historical renderer."""
    if not re.fullmatch(r"[0-9A-Fa-f]{7,64}", revision):
        raise ValueError
    repo = ("-C", str(ROOT), "--no-replace-objects")
    commit = git(*repo, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    if not commit.startswith(revision.lower()):
        raise ValueError
    sources = SOURCES.copy()
    # Older V2 installs split the workflow from the provider catalog.
    workflow = "profiles/lean-v2.json"
    if git(*repo, "ls-tree", "--name-only", commit, "--", workflow):
        sources[PROFILE] = workflow
    data = git(*repo, "archive", "--format=tar", commit, "--", *sources.values())
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as archive:
        files = {}
        for target, name in sources.items():
            member = archive.getmember(name)
            if not member.isreg():
                raise ValueError
            files[target] = archive.extractfile(member).read()
        return files


def read_regular(path: Path) -> bytes:
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > MAX_CONFIG_BYTES:
            raise ValueError
        data = stream.read(MAX_CONFIG_BYTES + 1)
        if not data or len(data) > MAX_CONFIG_BYTES:
            raise ValueError
        return data


def installed(home: Path) -> dict[Path, bytes]:
    """Only the documented global layout, never an arbitrary active link target."""
    config = home / CONFIG
    if (any(os.environ.get(k) for k in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"))
            or Path(os.getenv("XDG_CONFIG_HOME") or home / ".config").resolve() != home / ".config"
            or os.path.lexists(config / "opencode.jsonc")
            or (config / "opencode.json").readlink() not in (Path(PROFILE.name), home / PROFILE)):
        raise ValueError
    return {target: read_regular(home / target) for target in SOURCES}


def plan(base: dict[Path, bytes], local: dict[Path, bytes],
         checkout: dict[Path, bytes]) -> tuple[list[str], list[str], dict[Path, bytes]]:
    """Merge only workflow components. A conflict blocks the entire staged home."""
    old, current, new = (_parse_config_text(files[PROFILE].decode(), PROFILE) for files in (base, local, checkout))
    updates, conflicts = [], []
    missing = object()

    def fields(label: str, before: dict, actual: dict | None, desired: dict) -> None:
        if before == desired or actual == desired:
            return
        if not isinstance(actual, dict):
            conflicts.append(label)
            return
        changed = [k for k in before | desired if before.get(k, missing) != desired.get(k, missing)]
        if any(actual.get(k, missing) not in (before.get(k, missing), desired.get(k, missing)) for k in changed):
            conflicts.append(label)
            return
        if any(actual.get(k, missing) != desired.get(k, missing) for k in changed):
            updates.append(label)
            for key in changed:
                if key in desired:
                    actual[key] = desired[key]
                else:
                    actual.pop(key, None)

    for name in ("review", "handoff", "pickup", "check"):
        fields("/" + name, old["commands"][name], current["commands"].get(name), new["commands"][name])
    fields("reviewer", old["agents"]["reviewer"], current["agents"].get("reviewer"), new["agents"]["reviewer"])
    # A reader introduced after the installed revision may collide with a personal agent.
    name = "handoff-reader"
    if name in old["agents"]:
        fields(name, old["agents"][name], current["agents"].get(name), new["agents"][name])
    elif name not in current["agents"]:
        current["agents"][name] = new["agents"][name]
        updates.append(name)
    elif current["agents"][name] != new["agents"][name]:
        conflicts.append(name)

    # V2 uses the last matching rule. Only insert new skill denies into an
    # intact managed prefix. Preserve the order and priority of local exceptions.
    before, actual, desired = (p["permissions"] for p in (old, current, new))
    if not all(isinstance(rules, list) and rules for rules in (before, actual, desired)):
        raise ValueError
    up_to_date = len(desired) >= len(before) and actual[:len(desired)] == desired
    if before != desired and not up_to_date:
        additions = [rule for rule in desired if rule not in before]
        if (actual[:len(before)] == before and [r for r in desired if r not in additions] == before
                and all(r["action"] == "skill" and r["effect"] == "deny" and r not in actual for r in additions)):
            current["permissions"] = desired + actual[len(before):]
            updates.append("permissions")
        else:
            conflicts.append("permissions")

    output = {PROFILE: _serialize_config(current) if updates else local[PROFILE]}
    for target, label in ((SHELL, "shell guidance"), (HELPER, "review helper")):
        output[target] = local[target]
        if base[target] != checkout[target] and local[target] != checkout[target]:
            if local[target] == base[target]:
                output[target] = checkout[target]
                updates.append(label)
            else:
                conflicts.append(label)
    return updates, conflicts, output


def stage(files: dict[Path, bytes]) -> Path:
    """Create an isolated candidate. Never open an installed file for writing."""
    if Path(tempfile.gettempdir()).resolve().is_relative_to(ROOT):
        raise ValueError
    home = Path(tempfile.mkdtemp(prefix="opencode-lean-stage-"))
    try:
        for target in SOURCES:
            path = home / target
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            with os.fdopen(os.open(path, flags, 0o700 if target == HELPER else 0o600), "wb") as stream:
                stream.write(files[target])
        (home / CONFIG / "opencode.json").symlink_to(PROFILE.name)
        return home
    except BaseException:
        shutil.rmtree(home)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="7–64 hex digits of the installed workflow's original commit")
    parser.add_argument("--stage", action="store_true", help="create a separate candidate home in the temp directory")
    args = parser.parse_args(argv)
    step = "original workflow commit"
    try:
        base = baseline(args.base)
        step = "standard global lean V2 layout"
        local = installed(Path.home().resolve(strict=True))
        step = "checkout workflow files"
        checkout = {target: read_regular(ROOT / name) for target, name in SOURCES.items()}
        step = "workflow JSON and permissions"
        updates, conflicts, files = plan(base, local, checkout)
        print("Workflow updates: " + (", ".join(updates) or "none"))
        if conflicts:
            print("Manual merge required: " + ", ".join(conflicts))
            return 1
        if args.stage:
            step = "private temporary directory outside the checkout"
            print("Staged home:", stage(files))
    except (OSError, ValueError, KeyError, AttributeError, TypeError, RuntimeError, tarfile.TarError,
            subprocess.SubprocessError):
        # Parsing errors, file paths and provider values can contain private data.
        print(f"Refresh unavailable: check {step}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
