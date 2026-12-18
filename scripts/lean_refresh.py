"""Install the native V2 profile and music skills, or stage a refresh in a private home."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import io
import json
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
ACTIVE = CONFIG / "opencode.json"
PACKAGE = CONFIG / "lean-v2"
INVENTORY = PACKAGE / ".managed.json"
SKILL_SOURCE = "~/.config/opencode/lean-v2/skills"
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


def checkout() -> dict[Path, bytes]:
    files = {target: read_regular(ROOT / name) for target, name in SOURCES.items()}
    profile = _parse_config_text(files[PROFILE].decode(), PROFILE)
    profile.setdefault("skills", []).insert(0, SKILL_SOURCE)
    files[PROFILE] = _serialize_config(profile)
    return files


def runtime_files() -> dict[Path, bytes]:
    """Ship an explicit set of sources, never user scores, audio, sample banks or bytecode."""
    music = Path("skills/studio/music")
    sources = [
        Path("scripts/asset_doctor.py"), Path("docs/asset-tools.md"), Path("docs/studio-skills.md"),
        music / "music-composition/SKILL.md", music / "music-composition/lantern.py",
        music / "music-rendering/SKILL.md", music / "music-rendering/soundfonts.py",
        music / "music-rendering/synth.py", music / "music-rendering/soundtrack.py",
    ]
    return {PACKAGE / path: read_regular(ROOT / path) for path in sources}


def check_layout(home: Path) -> None:
    config = home / CONFIG
    if (any(os.environ.get(k) for k in ("OPENCODE_CONFIG", "OPENCODE_CONFIG_DIR", "OPENCODE_CONFIG_CONTENT"))
            or Path(os.getenv("XDG_CONFIG_HOME") or home / ".config").resolve() != home / ".config"
            or config.resolve() != config or (home / HELPER.parent).resolve() != home / HELPER.parent
            or os.path.lexists(config / "opencode.jsonc")):
        raise ValueError


def installed(home: Path) -> dict[Path, bytes]:
    """Only the documented global layout, never an arbitrary active link target."""
    check_layout(home)
    if (home / ACTIVE).readlink() not in (Path(PROFILE.name), home / PROFILE):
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
    # Prepend the package so a user's later skill sources keep precedence.
    sources = current.setdefault("skills", [])
    if not isinstance(sources, list) or not all(isinstance(s, str) for s in sources):
        raise ValueError
    if SKILL_SOURCE not in sources and str(Path.home() / PACKAGE / "skills") not in sources:
        sources.insert(0, SKILL_SOURCE)
        updates.append("music skills")
        output[PROFILE] = _serialize_config(current)
    return updates, conflicts, output


def inventory(runtime: dict[Path, bytes]) -> dict[str, str]:
    return {str(path.relative_to(PACKAGE)): hashlib.sha256(data).hexdigest()
            for path, data in sorted(runtime.items())}


def plan_runtime(home: Path, runtime: dict[Path, bytes], files: dict[Path, bytes]) -> tuple[bool, int]:
    """Keep personal skill resources separate and block edits to managed files."""
    root = home / PACKAGE
    if not os.path.lexists(root):
        return True, 0
    if root.resolve(strict=True) != root or not root.is_dir():
        raise ValueError
    manifest = home / INVENTORY
    previous = json.loads(read_regular(manifest)) if os.path.lexists(manifest) else {}
    desired = inventory(runtime)
    if not isinstance(previous, dict) or not all(
        isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest) for digest in previous.values()
    ):
        raise ValueError
    # A larger installation must not be replaced with a music-only runtime.
    if previous.keys() - desired.keys():
        return True, len(previous.keys() - desired.keys())
    seen = set()
    conflicts = 0
    pending = [root]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                path = Path(entry.path)
                if entry.is_dir(follow_symlinks=False):
                    pending.append(path)
                    continue
                if not entry.is_file(follow_symlinks=False):
                    raise ValueError
                if path == manifest or (path.parent.name == "__pycache__" and path.suffix == ".pyc"):
                    continue
                key = str(path.relative_to(root))
                data = read_regular(path)
                digest = hashlib.sha256(data).hexdigest()
                if key not in previous and key not in desired and key.startswith("skills/"):
                    if entry.stat(follow_symlinks=False).st_mode & 0o111:
                        conflicts += 1
                    else:
                        files[PACKAGE / key] = data
                elif digest == desired.get(key):
                    seen.add(key)
                elif digest != previous.get(key):
                    conflicts += 1
    return previous != desired or seen != desired.keys(), conflicts


def install_new(home: Path, files: dict[Path, bytes]) -> None:
    """Create files exclusively, activating the global profile last."""
    if any(os.path.lexists(home / target) for target in (*SOURCES, ACTIVE, PACKAGE)):
        raise FileExistsError
    runtime = runtime_files().copy()
    if runtime.keys() & files.keys() or INVENTORY in files:
        raise ValueError
    runtime[INVENTORY] = (json.dumps(inventory(runtime), indent=2) + "\n").encode()
    with ExitStack() as rollback:
        for target, contents in {**runtime, **files}.items():
            if target.is_absolute() or ".." in target.parts:
                raise ValueError
            path = home / target
            for parent in reversed(path.parents):
                if parent.is_relative_to(home) and not parent.is_dir():
                    parent.mkdir(mode=0o700)
                    rollback.callback(parent.rmdir)
            if path.parent.resolve(strict=True) != path.parent:
                raise ValueError
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
            with os.fdopen(os.open(path, flags, 0o700 if target == HELPER else 0o600), "wb") as stream:
                rollback.callback(path.unlink)
                stream.write(contents)
        (home / ACTIVE).symlink_to(PROFILE.name)
        rollback.pop_all()


def stage(files: dict[Path, bytes]) -> Path:
    """Create an isolated candidate. Never open an installed file for writing."""
    if Path(tempfile.gettempdir()).resolve().is_relative_to(ROOT):
        raise ValueError
    home = Path(tempfile.mkdtemp(prefix="opencode-lean-stage-")).resolve()
    try:
        install_new(home, files)
        return home
    except BaseException:
        shutil.rmtree(home)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--print-config", action="store_true", help="print the global profile as JSON")
    mode.add_argument("--package", action="store_true", help="stage a fresh install in a private home")
    mode.add_argument("--install", action="store_true", help="install a new package without replacing any files")
    mode.add_argument("--base", help="7–64 hex digits of the installed workflow's original commit")
    parser.add_argument("--stage", action="store_true", help="create a separate candidate home in the temp directory")
    args = parser.parse_args(argv)
    if args.stage and not args.base:
        parser.error("--stage requires --base")
    step = "checkout package files"
    try:
        if args.print_config:
            sys.stdout.buffer.write(checkout()[PROFILE])
            return 0
        if args.package:
            print(stage(checkout()))
            return 0
        home = Path.home().resolve(strict=True)
        if args.install:
            step = "new global layout (existing setup? use lean-refresh)"
            check_layout(home)
            install_new(home, checkout())
            print("Installed the V2 profile, music skills and review helper.")
            return 0
        step = "original workflow commit"
        base = baseline(args.base)
        step = "standard global lean V2 layout"
        local = installed(home)
        step = "checkout workflow files"
        source = checkout()
        step = "workflow JSON and permissions"
        updates, conflicts, files = plan(base, local, source)
        step = "package sources and installed runtime"
        changed, collisions = plan_runtime(home, runtime_files(), files)
        if changed:
            updates.append("package files")
        if collisions:
            conflicts.append(f"local or unrecognized package files ({collisions})")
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
        print(f"V2 package unavailable: check {step}.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
