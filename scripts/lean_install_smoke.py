#!/usr/bin/env python3
"""Load the documented V2 layout in a disposable home, without a model call."""

import argparse
import json
import os
import re
import shutil
import subprocess

from lean_refresh import HELPER, PACKAGE, checkout, stage


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--opencode-bin", default="opencode")
    args = parser.parse_args()
    binary = shutil.which(args.opencode_bin)
    if not binary:
        raise SystemExit("install-test: OpenCode 2.x is required")
    binary = os.path.abspath(binary)
    home = stage(checkout())
    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "CI": "true",
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_EDITOR": "true",
        "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
        "OPENCODE_DISABLE_MODELS_FETCH": "1",
        "npm_config_offline": "true",
    }

    def run(*command: str) -> str:
        return subprocess.run(
            command, cwd=home, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, text=True, timeout=45, check=True,
        ).stdout.strip()

    try:
        version = run(binary, "--version")
        if not re.match(r"^(?:opencode )?v?2\.", version):
            raise SystemExit("install-test: expected OpenCode 2.x")
        agents = json.loads(run(binary, "debug", "agents", "--standalone"))
        missing = {"build", "reviewer", "handoff-reader"} - {agent["id"] for agent in agents}
        if missing:
            raise SystemExit(f"install-test: missing agents: {sorted(missing)}")
        music = home / PACKAGE / "skills/studio/music"
        for script in ("music-composition/lantern.py", "music-rendering/soundtrack.py"):
            if not (music / script).is_file():
                raise SystemExit(f"install-test: missing music helper: {script}")
        report = json.loads(run("python3", "-I", "-B", home / PACKAGE / "scripts/asset_doctor.py", "--json"))
        if report["local_music"]["render"] != "not-tested":
            raise SystemExit("install-test: music inventory must not render audio")
        run("git", "init", "--quiet", "project")
        # Run the installed helper from an empty checkout with no inherited Git state.
        result = subprocess.run(
            [home / HELPER], cwd=home / "project", env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, text=True, timeout=20, check=True,
        )
        if result.stdout.strip() != "No changes in scope.":
            raise SystemExit("install-test: unexpected review scope")
        print(f"install-test: PASS ({version}, profile, music helpers and review helper)")
    finally:
        shutil.rmtree(home)


if __name__ == "__main__":
    main()
