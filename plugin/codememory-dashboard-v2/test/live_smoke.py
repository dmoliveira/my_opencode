#!/usr/bin/env python3
"""Exercise the Codememory panel on pinned OpenCode without a model request."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

PLUGIN = Path(__file__).resolve().parents[1]
SUPPORTED_VERSIONS = ("opencode v2.4.3", "opencode v2.5.1")
SCOPE = "qualification/codememory-dashboard"
PANEL_TEXT = "Codememory"
WAIT_SECONDS = 20


def _run(
    argv: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    timeout: float = 15,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _json_command(binary: str, config: Path, cwd: Path, env: dict[str, str], *args: str) -> dict:
    result = _run([binary, "--config", str(config), *args, "--format", "json"], cwd=cwd, env=env)
    if result.returncode != 0:
        raise RuntimeError("isolated Codememory fixture command failed")
    try:
        value = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError("isolated Codememory fixture returned invalid JSON") from error
    if not isinstance(value, dict):
        raise TypeError("isolated Codememory fixture returned an unexpected shape")
    return value


def _write_config(path: Path, data: dict) -> bytes:
    encoded = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(encoded)
    os.chmod(temporary, 0o600)
    temporary.replace(path)
    return encoded


def _fixture_config(root: Path, database: Path, cache: Path) -> Path:
    config = root / "codememory.sqlite.yaml"
    config.write_text(
        "\n".join(
            (
                "version: 1",
                "database:",
                "  backend: sqlite",
                "  url: ''",
                f"  path: {json.dumps(str(database))}",
                "  max_connections: 1",
                "cache:",
                "  enabled: false",
                f"  dir: {json.dumps(str(cache))}",
                "  reuse_unchanged: false",
                "  ttl_minutes: 60",
                "defaults:",
                f"  scope_key: {json.dumps(SCOPE)}",
                "  canonicalize_worktree: true",
                "  prefer_alias: true",
                "session:",
                "  stale_after_minutes: 30",
                "  touch_on_write: true",
                "",
            )
        ),
        encoding="utf-8",
    )
    os.chmod(config, 0o600)
    return config


def _seed_store(
    root: Path, oc_binary: str, env: dict[str, str]
) -> tuple[Path, Path, str, str]:
    store_root = root / "codememory"
    store_root.mkdir(mode=0o700)
    database = store_root / "graph.sqlite3"
    config = _fixture_config(store_root, database, root / "codememory-cache")
    migrated = _json_command(oc_binary, config, root, env, "db", "migrate")
    if migrated.get("status") != "ok" or not database.is_file():
        raise RuntimeError("disposable SQLite Codememory store did not initialize")

    epic = _json_command(
        oc_binary,
        config,
        root,
        env,
        "add",
        "epic",
        "Dashboard smoke epic",
        "--scope",
        SCOPE,
        "--kind",
        "feature",
        "--priority",
        "P2",
    )
    task = _json_command(
        oc_binary,
        config,
        root,
        env,
        "add",
        "task",
        "Dashboard smoke task",
        "--scope",
        SCOPE,
        "--kind",
        "feature",
        "--priority",
        "P1",
    )
    if epic.get("type") != "epic" or task.get("type") != "task":
        raise RuntimeError("disposable SQLite Codememory records were not created")
    _json_command(
        oc_binary,
        config,
        root,
        env,
        "link",
        str(epic.get("id")),
        "parent-of",
        str(task.get("id")),
    )
    listed = _json_command(
        oc_binary,
        config,
        root,
        env,
        "list",
        "epic",
        "--scope",
        SCOPE,
        "--status",
        "not-started",
        "--limit",
        "8",
    )
    next_task = _json_command(
        oc_binary,
        config,
        root,
        env,
        "next",
        "--scope",
        SCOPE,
        "--limit",
        "5",
    )
    if not listed.get("items") or not isinstance(next_task.get("top_task"), dict):
        raise RuntimeError("disposable SQLite fixture did not produce dashboard data")
    if next_task["top_task"].get("ready") is not True:
        raise RuntimeError("disposable SQLite fixture has no ready recommendation")

    with sqlite3.connect(f"file:{database}?mode=ro", uri=True) as connection:
        integrity = connection.execute("PRAGMA quick_check").fetchone()
    if integrity != ("ok",):
        raise RuntimeError("disposable Codememory SQLite store failed quick_check")
    return config, database, str(epic["id"]), str(task["id"])


def _fake_oc(
    root: Path, real_oc: str, log_path: Path, mode_path: Path
) -> Path:
    executable = root / "bin" / "oc-dashboard-fixture"
    executable.parent.mkdir(mode=0o700)
    source = f"""#!/usr/bin/env python3
import json
import os
import subprocess
import sys
import time
from pathlib import Path

args = sys.argv[1:]
mode_path = Path({str(mode_path)!r})
log_path = Path({str(log_path)!r})
mode = mode_path.read_text(encoding="utf-8").strip()
command = args[2:] if len(args) >= 3 and args[0] == "--config" else args
record = {{"pid": os.getpid(), "mode": mode, "args": args}}
with log_path.open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(record) + "\\n")

if command and command[0] == "next":
    if mode == "timeout":
        time.sleep(30)
        raise SystemExit(0)
    if mode == "malformed":
        sys.stdout.write("{{not-json")
        raise SystemExit(0)
    if mode in ("not-ready", "blocked"):
        status, task_id, title, reason = (
            ("doing", "task_claimed", "Claimed smoke task", "fixture task is already claimed")
            if mode == "not-ready"
            else ("blocked", "task_blocked", "Blocked smoke task", "fixture dependency is open")
        )
        response = {{
            "type": "next_action",
            "scope_key": {SCOPE!r},
            "top_task": {{
                "id": task_id,
                "title": title,
                "status": status,
                "priority": "P2",
                "ready": False,
                "why_not_ready": reason,
            }},
            "queue_preview": [],
        }}
        sys.stdout.write(json.dumps(response))
        raise SystemExit(0)
    if mode == "empty":
        sys.stdout.write(json.dumps({{
            "type": "next_action",
            "scope_key": {SCOPE!r},
            "top_task": None,
            "queue_preview": [],
        }}))
        raise SystemExit(0)

completed = subprocess.run(
    [{real_oc!r}, *args],
    stdin=subprocess.DEVNULL,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    check=False,
)
sys.stdout.buffer.write(completed.stdout)
sys.stderr.buffer.write(completed.stderr)
raise SystemExit(completed.returncode)
"""
    executable.write_text(source, encoding="utf-8")
    os.chmod(executable, 0o700)
    return executable


def _opencode_launcher(root: Path, binary: str, log_path: Path) -> Path:
    launcher = root / "bin" / "opencode-tui"
    launcher.write_text(
        f"""#!/usr/bin/env python3
import os
import sys

log = open({str(log_path)!r}, "ab", buffering=0)
os.dup2(log.fileno(), 2)
os.execv(
    {binary!r},
    [{binary!r}, "--print-logs", "--log-level", "debug", *sys.argv[1:]],
)
""",
        encoding="utf-8",
    )
    os.chmod(launcher, 0o700)
    return launcher


def _model_capture_server() -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self.server.requests.append((self.command, self.path))  # type: ignore[attr-defined]
            self.send_error(503)

        def do_POST(self) -> None:
            self.server.requests.append((self.command, self.path))  # type: ignore[attr-defined]
            self.send_error(503)

        def log_message(self, _format: str, *_args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.requests = []  # type: ignore[attr-defined]
    return server


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _screen(tmux: str, socket_path: Path, target: str, env: dict[str, str]) -> str:
    result = _run(
        [
            tmux,
            "-S",
            str(socket_path),
            "capture-pane",
            "-S",
            "-200",
            "-t",
            target,
            "-p",
        ],
        cwd=Path(env["HOME"]),
        env=env,
        timeout=5,
    )
    if result.returncode != 0:
        raise RuntimeError("isolated TUI session exited")
    return result.stdout


def _wait_screen(
    tmux: str,
    socket_path: Path,
    target: str,
    env: dict[str, str],
    needle: str,
    *,
    present: bool = True,
    timeout: float = WAIT_SECONDS,
) -> str:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        last = _screen(tmux, socket_path, target, env)
        if (needle in last) is present:
            return last
        time.sleep(0.1)
    captured = last[-4_000:].replace("\n", " | ")
    raise RuntimeError(
        f"isolated TUI did not reach expected state {needle!r}; captured {captured!r}"
    )


def _read_wrapper_log(path: Path) -> list[dict]:
    if not path.exists():
        return []
    content = path.read_text(encoding="utf-8")
    lines = content.splitlines()
    records: list[dict] = []
    for index, line in enumerate(lines):
        try:
            value = json.loads(line)
        except json.JSONDecodeError as error:
            if index == len(lines) - 1 and not content.endswith("\n"):
                break
            raise RuntimeError("fake oc invocation log is malformed") from error
        if isinstance(value, dict):
            records.append(value)
    return records


def _wait_for_mode_calls(
    path: Path, mode: str, previous_count: int, expected_count: int
) -> list[dict]:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        records = _read_wrapper_log(path)
        matches = [
            record
            for record in records[previous_count:]
            if record.get("mode") == mode and isinstance(record.get("args"), list)
        ]
        if len(matches) >= expected_count:
            return matches
        time.sleep(0.05)
    raise RuntimeError("fake oc did not receive every expected dashboard query")


def _wait_for_wrapper_call(path: Path, mode: str, previous_count: int) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        records = _read_wrapper_log(path)
        matches = [
            record
            for record in records[previous_count:]
            if record.get("mode") == mode
            and isinstance(record.get("args"), list)
            and record["args"][-1:] == ["json"]
            and "next" in record["args"]
        ]
        if matches:
            return matches[0]
        time.sleep(0.05)
    raise RuntimeError("fake oc did not receive the expected recommendation query")


def _set_mode(path: Path, mode: str) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(mode + "\n", encoding="utf-8")
    temporary.replace(path)


def _send_keys(tmux: str, socket_path: Path, target: str, env: dict[str, str], *keys: str) -> None:
    result = _run(
        [tmux, "-S", str(socket_path), "send-keys", "-t", target, *keys],
        cwd=Path(env["HOME"]),
        env=env,
        timeout=5,
    )
    if result.returncode != 0:
        raise RuntimeError("unable to control isolated TUI session")


def _pid_is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _database_snapshot(database: Path) -> dict[str, bytes]:
    artifacts = (
        database,
        database.with_name(database.name + "-wal"),
        database.with_name(database.name + "-journal"),
    )
    return {
        path.name: hashlib.sha256(path.read_bytes()).digest()
        for path in artifacts
        if path.is_file()
    }


def _wait_pid_stopped(pid: int, timeout: float = 2.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_is_running(pid):
            return
        time.sleep(0.05)
    raise RuntimeError("unloaded panel left an oc query process running")


def _run_smoke(opencode_binary: str, oc_binary: str, tmux_binary: str) -> None:
    with tempfile.TemporaryDirectory(prefix="codememory-dashboard-live-") as raw:
        root = Path(raw)
        home = root / "home"
        project = root / "project"
        config_dir = home / ".config" / "opencode"
        for path in (config_dir, project, root / "tmp"):
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        socket_path = root / "tmux.sock"
        server_log = root / "opencode-server.log"
        client_log = root / "opencode-client.log"
        wrapper_log = root / "oc-calls.jsonl"
        mode_path = root / "mode"
        _set_mode(mode_path, "normal")

        env = {
            key: os.environ[key]
            for key in ("PATH", "LANG", "LC_ALL", "SHELL", "USER", "LOGNAME")
            if key in os.environ
        }
        env.update(
            {
                "HOME": str(home),
                "XDG_CONFIG_HOME": str(home / ".config"),
                "XDG_DATA_HOME": str(home / ".local" / "share"),
                "XDG_CACHE_HOME": str(home / ".cache"),
                "XDG_STATE_HOME": str(home / ".local" / "state"),
                "TMPDIR": str(root / "tmp"),
                "CI": "true",
                "TERM": "xterm-256color",
                "OPENCODE_DISABLE_MODELS_FETCH": "1",
                "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1",
                "OPENCODE_DISABLE_LSP_DOWNLOAD": "1",
                "CODEMEMORY_DASHBOARD_FIXTURE_LOG": str(wrapper_log),
                "CODEMEMORY_DASHBOARD_FIXTURE_MODE": str(mode_path),
            }
        )
        password = secrets.token_urlsafe(24)
        env["OPENCODE_PASSWORD"] = password

        version = _run([opencode_binary, "--version"], cwd=project, env=env, timeout=10)
        host = version.stdout.strip()
        if version.returncode != 0 or host not in SUPPORTED_VERSIONS:
            raise RuntimeError(f"{' or '.join(SUPPORTED_VERSIONS)} is required for this smoke")

        codememory_config, database, epic_id, task_id = _seed_store(
            root, oc_binary, env
        )
        codememory_config_before = codememory_config.read_bytes()
        database_before = _database_snapshot(database)
        wrapper = _fake_oc(root, oc_binary, wrapper_log, mode_path)
        opencode_launcher = _opencode_launcher(root, opencode_binary, client_log)

        model_server = _model_capture_server()
        model_thread = Thread(target=model_server.serve_forever, daemon=True)
        model_thread.start()
        model_port = model_server.server_address[1]
        open_code_config = config_dir / "opencode.json"
        open_code_payload = {
            "theme": "opencode",
            "model": "capture/mock",
            "providers": {
                "capture": {
                    "name": "Local no-request fixture",
                    "package": "@opencode/ai/providers/openai-compatible",
                    "settings": {
                        "baseURL": f"http://127.0.0.1:{model_port}/v1",
                        "apiKey": "isolated-test-only",
                    },
                    "models": {"mock": {"name": "mock"}},
                }
            },
        }
        open_code_config_before = _write_config(open_code_config, open_code_payload)
        plugin_entry = {
            "package": str(PLUGIN.resolve()),
            "options": {
                "ocPath": str(wrapper),
                "configPath": str(codememory_config),
                "scope": SCOPE,
                "refreshSeconds": 15,
            },
        }
        unrelated_plugin = {
            "package": "-codememory-dashboard-sentinel",
        }
        cli_config = config_dir / "cli.json"
        cli_payload = {
            "theme": {"name": "opencode", "mode": "dark"},
            "plugins": [plugin_entry, unrelated_plugin],
        }
        cli_config_before = _write_config(cli_config, cli_payload)

        base_url = ""
        server = None
        tmux_target: str | None = None
        try:
            port = _free_port()
            base_url = f"http://127.0.0.1:{port}"
            authorization = base64.b64encode(("opencode:" + password).encode()).decode()
            opener = build_opener(ProxyHandler({}))

            def request(method: str, path: str, data: object = None) -> dict:
                body = json.dumps(data).encode() if data is not None else None
                req = Request(
                    base_url + path,
                    data=body,
                    method=method,
                    headers={
                        "Authorization": "Basic " + authorization,
                        "Content-Type": "application/json",
                    },
                )
                with opener.open(req, timeout=3) as response:
                    value = json.load(response)
                if not isinstance(value, dict):
                    raise TypeError("isolated OpenCode API returned an unexpected response")
                return value

            with server_log.open("wb") as server_log_handle:
                server = subprocess.Popen(
                    [
                        opencode_binary,
                        "serve",
                        "--hostname",
                        "127.0.0.1",
                        "--port",
                        str(port),
                    ],
                    cwd=project,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=server_log_handle,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("isolated OpenCode server exited")
                try:
                    if request("GET", "/api/info").get("pid") == server.pid:
                        break
                except (OSError, URLError):
                    time.sleep(0.1)
            else:
                raise RuntimeError("isolated OpenCode server did not start")
            if request("GET", "/api/info").get("pid") != server.pid:
                raise RuntimeError("isolated OpenCode server identity changed")

            created = request(
                "POST",
                "/api/session",
                {
                    "location": {"directory": str(project)},
                    "model": {"providerID": "capture", "id": "mock"},
                    "title": "Codememory dashboard smoke",
                },
            )
            session_id = created.get("data", {}).get("id")
            if not isinstance(session_id, str) or not session_id:
                raise RuntimeError("isolated OpenCode session did not initialize")

            tmux_name = "ai-oc-codememory-dashboard-" + secrets.token_hex(5)
            created_tui = _run(
                [
                    tmux_binary,
                    "-f",
                    "/dev/null",
                    "-S",
                    str(socket_path),
                    "new-session",
                    "-d",
                    "-P",
                    "-F",
                    "#{session_id}",
                    "-s",
                    tmux_name,
                    "-x",
                    "160",
                    "-y",
                    "45",
                    "-c",
                    str(project),
                    # The private tmux server inherits the isolated environment.
                    # Keep the temporary server password off the command line.
                    str(opencode_launcher),
                    "--server",
                    base_url,
                    "--session",
                    session_id,
                    str(project),
                ],
                cwd=project,
                env=env,
                timeout=10,
            )
            if created_tui.returncode != 0:
                raise RuntimeError("isolated tmux TUI did not start")
            tmux_target = created_tui.stdout.strip()
            if not tmux_target.startswith("$") or not tmux_target[1:].isdigit():
                raise RuntimeError("isolated tmux session identity was unexpected")

            _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Codememory dashboard smoke",
            )
            _send_keys(tmux_binary, socket_path, tmux_target, env, "C-p")
            _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Open Codememory dashboard",
            )
            _send_keys(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "-l",
                "Open Codememory dashboard",
            )
            _send_keys(tmux_binary, socket_path, tmux_target, env, "Enter")
            initial_screen = _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Dashboard smoke epic",
            )
            if PANEL_TEXT not in initial_screen or task_id not in initial_screen:
                raise RuntimeError("Codememory panel did not render fixture epic and task")
            if epic_id not in initial_screen or "Ready" not in initial_screen:
                raise RuntimeError("Codememory panel did not render its ready recommendation")

            def refresh_as(mode: str, needle: str) -> str:
                previous = len(_read_wrapper_log(wrapper_log))
                _set_mode(mode_path, mode)
                _send_keys(tmux_binary, socket_path, tmux_target, env, "r")
                _wait_for_wrapper_call(wrapper_log, mode, previous)
                return _wait_screen(
                    tmux_binary,
                    socket_path,
                    tmux_target,
                    env,
                    needle,
                )

            not_ready_screen = refresh_as("not-ready", "fixture task is already claimed")
            if "Not ready" not in not_ready_screen:
                raise RuntimeError("panel did not render a no-ready-task recommendation")
            blocked_screen = refresh_as("blocked", "fixture dependency is open")
            if "Not ready" not in blocked_screen:
                raise RuntimeError("panel did not render a blocked-task recommendation")
            empty_screen = refresh_as("empty", "No open task recommendation.")
            if "Active epics" not in empty_screen:
                raise RuntimeError("panel did not retain epic data for an empty queue")

            malformed_screen = refresh_as(
                "malformed",
                "Codememory returned an unexpected response.",
            )
            if (
                "Stale" not in malformed_screen
                or "Dashboard smoke epic" not in malformed_screen
                or "No open task recommendation." not in malformed_screen
            ):
                raise RuntimeError("malformed response did not retain stale dashboard data")
            timeout_screen = refresh_as("timeout", "Codememory query timed out.")
            if "Stale" not in timeout_screen or "No open task recommendation." not in timeout_screen:
                raise RuntimeError("timed-out response did not retain stale dashboard data")

            if cli_config.read_bytes() != cli_config_before:
                raise RuntimeError("panel changed its isolated cli.json configuration")
            if open_code_config.read_bytes() != open_code_config_before:
                raise RuntimeError("panel changed its OpenCode config sentinel")
            if codememory_config.read_bytes() != codememory_config_before:
                raise RuntimeError("panel changed its Codememory config sentinel")
            if _database_snapshot(database) != database_before:
                raise RuntimeError("read-only panel changed the isolated Codememory SQLite store")

            previous = len(_read_wrapper_log(wrapper_log))
            _set_mode(mode_path, "timeout")
            _send_keys(tmux_binary, socket_path, tmux_target, env, "r")
            in_flight = _wait_for_mode_calls(wrapper_log, "timeout", previous, 5)
            commands = [
                record["args"][2:]
                if len(record["args"]) >= 3 and record["args"][0] == "--config"
                else record["args"]
                for record in in_flight
            ]
            if sum(command[:2] == ["list", "epic"] for command in commands) != 4:
                raise RuntimeError("in-flight dashboard refresh did not issue four bounded epic reads")
            if sum(command[:1] == ["next"] for command in commands) != 1:
                raise RuntimeError("in-flight dashboard refresh did not issue one next-task read")
            pids = [record.get("pid") for record in in_flight]
            if any(not isinstance(pid, int) for pid in pids) or len(set(pids)) != 5:
                raise TypeError("fake oc did not record five distinct query processes")
            next_pid = next(
                pid for pid, command in zip(pids, commands, strict=True) if command[:1] == ["next"]
            )
            if not _pid_is_running(next_pid):
                raise RuntimeError("timed-out recommendation query ended before panel close")

            _send_keys(tmux_binary, socket_path, tmux_target, env, "C-p")
            _send_keys(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "-l",
                "Close Codememory dashboard",
            )
            close_started = time.monotonic()
            _send_keys(tmux_binary, socket_path, tmux_target, env, "Enter")
            _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Active epics",
                present=False,
            )
            for pid in pids:
                _wait_pid_stopped(pid)
            if time.monotonic() - close_started >= 2:
                raise RuntimeError("closing the panel did not cancel the query promptly")

            closed_count = len(_read_wrapper_log(wrapper_log))
            time.sleep(15.5)
            if len(_read_wrapper_log(wrapper_log)) != closed_count:
                raise RuntimeError("closed panel continued querying after its refresh interval")

            if cli_config.read_bytes() != cli_config_before:
                raise RuntimeError("closing the panel changed its isolated cli.json configuration")
            if open_code_config.read_bytes() != open_code_config_before:
                raise RuntimeError("closing the panel changed its OpenCode config sentinel")
            if codememory_config.read_bytes() != codememory_config_before:
                raise RuntimeError("closing the panel changed its Codememory config sentinel")
            if _database_snapshot(database) != database_before:
                raise RuntimeError("closing the panel changed the isolated Codememory SQLite store")

            _set_mode(mode_path, "normal")
            _send_keys(tmux_binary, socket_path, tmux_target, env, "C-p")
            _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Open Codememory dashboard",
            )
            _send_keys(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "-l",
                "Open Codememory dashboard",
            )
            _send_keys(tmux_binary, socket_path, tmux_target, env, "Enter")
            reopened_screen = _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Dashboard smoke epic",
            )
            if task_id not in reopened_screen or epic_id not in reopened_screen:
                raise RuntimeError("Codememory panel did not reload fixture data after closing")

            previous = len(_read_wrapper_log(wrapper_log))
            _set_mode(mode_path, "timeout")
            _send_keys(tmux_binary, socket_path, tmux_target, env, "r")
            in_flight = _wait_for_mode_calls(wrapper_log, "timeout", previous, 5)
            commands = [
                record["args"][2:]
                if len(record["args"]) >= 3 and record["args"][0] == "--config"
                else record["args"]
                for record in in_flight
            ]
            if sum(command[:2] == ["list", "epic"] for command in commands) != 4:
                raise RuntimeError("in-flight dashboard refresh did not issue four bounded epic reads")
            if sum(command[:1] == ["next"] for command in commands) != 1:
                raise RuntimeError("in-flight dashboard refresh did not issue one next-task read")
            pids = [record.get("pid") for record in in_flight]
            if any(not isinstance(pid, int) for pid in pids) or len(set(pids)) != 5:
                raise TypeError("fake oc did not record five distinct query processes")
            next_pid = next(
                pid for pid, command in zip(pids, commands, strict=True) if command[:1] == ["next"]
            )
            if not _pid_is_running(next_pid):
                raise RuntimeError("timed-out recommendation query ended before plugin unload")

            _write_config(
                cli_config,
                {
                    "theme": {"name": "opencode", "mode": "dark"},
                    "plugins": [unrelated_plugin],
                },
            )
            unload_started = time.monotonic()
            _wait_screen(
                tmux_binary,
                socket_path,
                tmux_target,
                env,
                "Active epics",
                present=False,
            )
            for pid in pids:
                _wait_pid_stopped(pid)
            if time.monotonic() - unload_started >= 2:
                raise RuntimeError("panel unload did not cancel the query promptly")

            unloaded_count = len(_read_wrapper_log(wrapper_log))
            time.sleep(0.5)
            if len(_read_wrapper_log(wrapper_log)) != unloaded_count:
                raise RuntimeError("panel continued querying after plugin unload")
            final_cli = json.loads(cli_config.read_text(encoding="utf-8"))
            if final_cli != {
                "theme": {"name": "opencode", "mode": "dark"},
                "plugins": [unrelated_plugin],
            }:
                raise RuntimeError("unload did not preserve unrelated config sentinels")
            if open_code_config.read_bytes() != open_code_config_before:
                raise RuntimeError("plugin unload changed the OpenCode config sentinel")
            if codememory_config.read_bytes() != codememory_config_before:
                raise RuntimeError("plugin unload changed the Codememory config sentinel")
            if _database_snapshot(database) != database_before:
                raise RuntimeError("plugin unload changed the Codememory SQLite store")

            calls = _read_wrapper_log(wrapper_log)
            allowed_epic_commands = {
                (
                    "list",
                    "epic",
                    "--scope",
                    SCOPE,
                    "--status",
                    status,
                    "--limit",
                    "8",
                    "--format",
                    "json",
                )
                for status in ("not-started", "doing", "in-progress", "blocked")
            }
            allowed_next_command = [
                "next",
                "--scope",
                SCOPE,
                "--limit",
                "5",
                "--format",
                "json",
            ]
            for record in calls:
                args = record.get("args")
                if not isinstance(args, list):
                    raise TypeError("fake oc invocation record is malformed")
                command = args[2:] if len(args) >= 3 and args[0] == "--config" else args
                if tuple(command) in allowed_epic_commands or command == allowed_next_command:
                    continue
                raise RuntimeError("panel invoked an unexpected Codememory command or query bound")
            if model_server.requests:
                raise RuntimeError("the no-model TUI smoke made a model-provider request")

            print(
                json.dumps(
                    {
                        "result": "PASS",
                        "host": host,
                        "rendered_epics": True,
                        "ready_task": True,
                        "not_ready_task": True,
                        "blocked_task": True,
                        "empty_queue": True,
                        "malformed_output": True,
                        "timeout": True,
                        "panel_close_aborted_inflight_read": True,
                        "panel_close_stopped_polling": True,
                        "unload_aborted_inflight_read": True,
                        "store_bytes_unchanged": True,
                        "config_sentinels_unchanged": True,
                        "model_requests": len(model_server.requests),
                        "read_invocations": len(calls),
                    },
                    indent=2,
                )
            )
        except RuntimeError as error:
            if client_log.exists():
                diagnostics = [
                    line.strip()
                    for line in client_log.read_text(encoding="utf-8", errors="replace").splitlines()
                    if "level=ERROR" in line
                    or "level=WARN" in line
                    or "my_opencode.codememory-dashboard" in line
                ][-12:]
                if diagnostics:
                    detail = " | ".join(diagnostics)
                    calls = _read_wrapper_log(wrapper_log)
                    modes = [record.get("mode") for record in calls]
                    raise RuntimeError(
                        f"{error}; CLI plugin diagnostics: {detail}; "
                        f"fake oc calls={len(calls)} modes={modes}"
                    ) from error
            raise
        finally:
            if tmux_target is not None:
                _run(
                    [
                        tmux_binary,
                        "-S",
                        str(socket_path),
                        "kill-session",
                        "-t",
                        tmux_target,
                    ],
                    cwd=project,
                    env=env,
                    timeout=5,
                )
            _run(
                [tmux_binary, "-S", str(socket_path), "kill-server"],
                cwd=project,
                env=env,
                timeout=5,
            )
            if server is not None and server.poll() is None:
                os.killpg(server.pid, signal.SIGTERM)
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait(timeout=5)
            model_server.shutdown()
            model_server.server_close()
            model_thread.join(timeout=2)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--opencode-bin", default="opencode")
    parser.add_argument("--oc-bin", default="oc")
    args = parser.parse_args()
    opencode = shutil.which(args.opencode_bin)
    oc_binary = shutil.which(args.oc_bin)
    tmux_binary = shutil.which("tmux")
    if not opencode or not oc_binary or not tmux_binary:
        print("ERROR: OpenCode, oc, and tmux are required", file=sys.stderr)
        return 2
    try:
        _run_smoke(
            str(Path(opencode).resolve()),
            str(Path(oc_binary).resolve()),
            str(Path(tmux_binary).resolve()),
        )
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
