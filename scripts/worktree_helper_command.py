#!/usr/bin/env python3

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from bounded_subprocess import BoundedCommandError, run_bounded  # type: ignore


def usage() -> int:
    print(
        "usage: /worktree-helper maintenance [--directory <path>] [--branch <name>] [--command <text>] [--execute] [--json]"
    )
    return 2


def slugify(value: str) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.strip().lower())
    normalized = re.sub(r"-+", "-", normalized).strip("-")
    return normalized or "maintenance"


def shell_quote(value: str) -> str:
    return shlex.quote(value)


def short_hash(value: str) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:8]


def unique_slug(value: str, limit: int) -> str:
    slug = slugify(value)
    if len(slug) <= limit:
        return slug
    digest = short_hash(value)
    prefix_limit = max(1, limit - len(digest) - 1)
    return f"{slug[:prefix_limit]}-{digest}"


_SHELL_TOKEN = r'(?:"[^"]*"|\'[^\']*\'|\S+)'
_SAFE_ENV_KEY = r"(?:CI|GIT_TERMINAL_PROMPT|GIT_EDITOR|GIT_PAGER|PAGER|GCM_INTERACTIVE|OPENCODE_SESSION_ID)"
_SAFE_EXECUTE_ENV_KEYS = {
    "CI",
    "GIT_TERMINAL_PROMPT",
    "GIT_EDITOR",
    "GIT_PAGER",
    "PAGER",
    "GCM_INTERACTIVE",
    "OPENCODE_SESSION_ID",
}
_SAFE_ENV_PREFIX = rf"(?:(?:env\s+)?(?:{_SAFE_ENV_KEY}={_SHELL_TOKEN}\s+)*)"
_OC_BINARY = r"(?:[^\s;&|]*/)?oc"
_GIT_BINARY = r"(?:(?:[^\s;&|]*/)?rtk\s+)?(?:[^\s;&|]*/)?git"
_GH_BINARY = r"(?:(?:[^\s;&|]*/)?rtk\s+)?(?:[^\s;&|]*/)?gh"
_PYTHON_BINARY = r"(?:[^\s;&|]*/)?python3?"
_SQLITE_SAFE_FLAG = r"(?:-readonly|-header|-column|-csv|-json|-line|-list)"
_DEFAULT_EXECUTE_TIMEOUT_SECONDS = 10.0
_TRUE_PATTERN = re.compile(rf"^{_SAFE_ENV_PREFIX}true\s*$")
_PRINTF_LITERAL_PATTERN = re.compile(rf"^{_SAFE_ENV_PREFIX}printf\s+(?:'[^']*'|\"[^\"]*\")(?:\s+(?:'[^']*'|\"[^\"]*\"))*\s*$")
_OC_STATUS_PATTERN = re.compile(rf"^{_SAFE_ENV_PREFIX}{_OC_BINARY}\s+(?:current|next|queue|pickup)(?:\s+.+)?\s*$")
_SQLITE_DANGEROUS_TOKEN_PATTERN = re.compile(
    r"\b(?:load_extension|readfile|writefile|attach|vacuum|alter|insert|update|delete|replace|create|drop|reindex|analyze|backup|restore|detach)\b",
    re.IGNORECASE,
)
_GIT_SAFE_GLOBAL_FLAGS = rf"(?:\s+(?:--no-pager|-C\s+{_SHELL_TOKEN}|--git-dir\s+{_SHELL_TOKEN}|--work-tree\s+{_SHELL_TOKEN}))*"
_GIT_READ_ONLY_PATTERN = (
    rf"(?:status(?:\s+{_SHELL_TOKEN})*"
    rf"|diff(?:\s+{_SHELL_TOKEN})*"
    rf"|log(?:\s+{_SHELL_TOKEN})*"
    rf"|remote\s+-v"
    rf"|branch\s+--show-current"
    rf"|branch\s+-r(?:\s+--contains\s+{_SHELL_TOKEN})?"
    rf"|branch\s+(?:--list|-a)(?:\s+{_SHELL_TOKEN})*"
    rf"|remote\s+get-url\s+{_SHELL_TOKEN}"
    rf"|rev-parse(?:\s+{_SHELL_TOKEN})+"
    rf"|rev-list(?:\s+{_SHELL_TOKEN})+"
    rf"|merge-base(?:\s+{_SHELL_TOKEN})+"
    rf"|show(?:\s+{_SHELL_TOKEN})+"
    rf"|ls-files(?:\s+{_SHELL_TOKEN})*"
    rf"|for-each-ref(?:\s+{_SHELL_TOKEN})+"
    rf"|symbolic-ref(?:\s+{_SHELL_TOKEN})+"
    rf"|worktree\s+list(?:\s+{_SHELL_TOKEN})*)"
)
_GIT_SAFE_MUTATION_PATTERN = (
    rf"(?:push(?:\s+(?:-u|--set-upstream))?\s+origin\s+(?:main|master)"
    rf"|remote\s+(?:add|set-url)\s+{_SHELL_TOKEN}\s+{_SHELL_TOKEN}"
    rf"|worktree\s+(?:add|remove)(?:\s+{_SHELL_TOKEN})+"
    rf"|branch\s+(?:-d|--delete)(?:\s+{_SHELL_TOKEN})+"
    rf"|stash\s+(?:push(?:\s+{_SHELL_TOKEN})+|list|show))"
)


_ALLOWED_DIRECT_PATTERNS = [
    re.compile(rf"^{_SAFE_ENV_PREFIX}date(?:\s+.+)?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}pwd\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}ls(?:\s+[^;&|]+)*\s*$"),
    re.compile(
        rf"^{_SAFE_ENV_PREFIX}{_OC_BINARY}\s+(?:"
        rf"(?:current|next|queue|pickup)(?:\s+.+)?"
        rf"|(?:add\s+task)(?:\s+.+)"
        rf"|(?:add\s+session)(?:\s+.+)"
        rf"|(?:resume)(?:\s+.+)"
        rf"|(?:done)(?:\s+.+)"
        rf"|(?:end-session)(?:\s+.+)"
        rf")\s*$"
    ),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+{_GIT_READ_ONLY_PATTERN}\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+fetch(?:\s+--(?:all|prune|quiet))*(?:\s+(?!-){_SHELL_TOKEN})?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+pull\s+--rebase(?:\s+--autostash)?(?:\s+origin\s+(?:main|master))?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+merge\s+--(?:no-edit|ff-only)\s+{_SHELL_TOKEN}\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+remote\s+(?:-v|get-url\s+{_SHELL_TOKEN})\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+{_GIT_SAFE_MUTATION_PATTERN}\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+switch\s+--detach\s+(?:origin/)?(?:main|master)\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+checkout\s+--detach\s+(?:origin/)?(?:main|master)\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+restore\s+--source\s+(?:main|master)\s+--(?:\s+{_SHELL_TOKEN})+\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GIT_BINARY}{_GIT_SAFE_GLOBAL_FLAGS}\s+checkout\s+(?:main|master)\s+--(?:\s+{_SHELL_TOKEN})+\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GH_BINARY}\s+auth\s+status(?:\s+.+)?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GH_BINARY}\s+pr\s+(?:view|checks)(?:\s+.+)?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GH_BINARY}\s+repo\s+(?:view|create|edit)(?:\s+.+)?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_GH_BINARY}\s+api\s+user(?:\s+.+)?\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_PYTHON_BINARY}\s+[^;&|]*scripts/session_command\.py\s+doctor(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_PYTHON_BINARY}\s+[^;&|]*scripts/session_command\.py\s+repair-sidecars(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_PYTHON_BINARY}\s+[^;&|]*scripts/session_command\.py\s+repair-runtime-permissions(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}{_PYTHON_BINARY}\s+[^;&|]*scripts/session_command\.py\s+repair-stale(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}make\s+(?:help|validate|selftest|doctor|doctor-json|install-test|release-check)\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}npm\s+install\s+--yes(?:\s+--(?:no-audit|no-fund|silent|ignore-scripts))*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}npm\s+ci\s+--yes(?:\s+--(?:no-audit|no-fund|silent|ignore-scripts))*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}npm\s+init\s+-y\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}npm(?:\s+--prefix\s+[^;&|]+)?\s+(?:test|run\s+(?:lint|test|build))\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}pnpm(?:\s+--dir\s+[^;&|]+)?\s+(?:test|lint|build)\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}yarn(?:\s+--cwd\s+[^;&|]+)?\s+(?:test|lint|build)\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}bun(?:\s+--cwd\s+[^;&|]+)?\s+(?:test|run\s+(?:lint|test|build))\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}python3?\s+-m\s+(?:unittest|pytest|py_compile)(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}pytest(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}node\s+--test(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}pre-commit\s+run(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}eslint(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}tsc(?:\s+[^;&|]+)*\s*$"),
    re.compile(rf"^{_SAFE_ENV_PREFIX}ruff(?:\s+[^;&|]+)*\s*$"),
]


def is_direct_allowed_protected_main_command(command: str | None) -> bool:
    if not command:
        return False
    normalized = command.strip()
    if is_allowed_oc_status_bundle_command(normalized):
        return True
    if is_allowed_readonly_sqlite_command(normalized):
        return True
    if has_disallowed_shell_syntax(normalized):
        return False
    if re.search(r"(?:^|\s)--output(?:=|\s)", normalized):
        return False
    if re.search(r"(?:^|\s)--(?:ext-diff|textconv)(?:\s|$)", normalized):
        return False
    return any(pattern.match(normalized) for pattern in _ALLOWED_DIRECT_PATTERNS)


def split_shell_sequence(command: str) -> tuple[list[str], list[str]]:
    segments: list[str] = []
    separators: list[str] = []
    current: list[str] = []
    quote: str | None = None
    index = 0
    while index < len(command):
        char = command[index]
        next_char = command[index + 1] if index + 1 < len(command) else ""
        if quote:
            current.append(char)
            if char == quote:
                quote = None
            elif char == "\\" and quote == '"' and index + 1 < len(command):
                index += 1
                current.append(command[index])
            index += 1
            continue
        if char in {'"', "'"}:
            quote = char
            current.append(char)
            index += 1
            continue
        if char == ";":
            normalized = "".join(current).strip()
            if normalized:
                segments.append(normalized)
                separators.append(";")
            current = []
            index += 1
            continue
        if char == "&" and next_char == "&":
            normalized = "".join(current).strip()
            if normalized:
                segments.append(normalized)
                separators.append("&&")
            current = []
            index += 2
            continue
        if char == "|" and next_char == "|":
            normalized = "".join(current).strip()
            if normalized:
                segments.append(normalized)
                separators.append("||")
            current = []
            index += 2
            continue
        current.append(char)
        index += 1
    normalized = "".join(current).strip()
    if normalized:
        segments.append(normalized)
    if len(separators) >= len(segments):
        separators = separators[: max(0, len(segments) - 1)]
    return segments, separators


def is_allowed_oc_status_bundle_command(command: str) -> bool:
    if not command or has_shell_expansion_syntax(command):
        return False
    segments, separators = split_shell_sequence(command)
    if not segments:
        return False
    saw_oc_status = False
    for idx, segment in enumerate(segments):
        if has_disallowed_shell_syntax(segment) or has_shell_expansion_syntax(segment):
            return False
        if _OC_STATUS_PATTERN.match(segment):
            saw_oc_status = True
        elif _TRUE_PATTERN.match(segment):
            if idx == 0 or separators[idx - 1] != "||":
                return False
        elif _PRINTF_LITERAL_PATTERN.match(segment):
            if idx == 0:
                return False
        else:
            return False
        if idx > 0 and separators[idx - 1] == "||" and not _TRUE_PATTERN.match(segment):
            return False
    return saw_oc_status


def has_shell_expansion_syntax(command: str) -> bool:
    return bool(re.search(r"`|\$\(|\$\{|\$[A-Za-z_]", command))


def is_allowed_readonly_sqlite_command(command: str) -> bool:
    if not command or has_disallowed_shell_syntax(command) or has_shell_expansion_syntax(command):
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if not argv:
        return False
    env: dict[str, str] = {}
    try:
        argv = apply_execute_env_prefix(argv, env)
    except ValueError:
        return False
    if len(argv) < 3:
        return False
    if not argv[0].endswith("sqlite3"):
        return False
    if "-readonly" not in argv[1:]:
        return False
    trailing = argv[1:]
    while trailing and re.fullmatch(_SQLITE_SAFE_FLAG, trailing[0]):
        trailing = trailing[1:]
    if any(token.startswith("-") for token in trailing[:-2]):
        return False
    if len(trailing) < 2:
        return False
    statement = trailing[-1].strip()
    if not statement:
        return False
    if "\n" in statement or "\r" in statement:
        return False
    normalized = statement.rstrip(";").strip()
    lowered = normalized.lower()
    if not lowered:
        return False
    if lowered == ".tables":
        return True
    if lowered.startswith(".schema"):
        return True
    if re.fullmatch(r"pragma\s+table_info\s*\([^);=]+\)", lowered, re.IGNORECASE):
        return True
    if _SQLITE_DANGEROUS_TOKEN_PATTERN.search(lowered):
        return False
    if lowered.startswith("select"):
        return True
    if lowered.startswith("with") and re.search(r"\bselect\b", lowered, re.IGNORECASE):
        return True
    return False


def direct_guidance_report(directory: Path, blocked_command: str) -> dict[str, object]:
    return {
        "result": "NOT_EXECUTED",
        "mode": "direct_guidance",
        "directory": str(directory),
        "blocked_command": blocked_command,
        "note": (
            "This command is already allowed directly on protected main. "
            "Do not wrap it with the maintenance helper; it did not execute the command. "
            "Run it directly instead."
        ),
        "commands": [blocked_command],
    }


def invalid_directory_report(directory: Path, blocked_command: str | None, message: str) -> dict[str, object]:
    return {
        "result": "ERROR",
        "mode": "invalid_directory",
        "directory": str(directory),
        "blocked_command": blocked_command,
        "error": message,
    }


def invalid_branch_report(directory: Path, blocked_command: str | None, branch: str, message: str) -> dict[str, object]:
    return {
        "result": "ERROR",
        "mode": "invalid_branch",
        "directory": str(directory),
        "blocked_command": blocked_command,
        "suggested_branch": branch,
        "error": message,
    }


def invalid_repository_report(directory: Path, blocked_command: str | None, message: str) -> dict[str, object]:
    return {
        "result": "ERROR",
        "mode": "invalid_repository",
        "directory": str(directory),
        "blocked_command": blocked_command,
        "error": message,
    }


def invalid_command_report(directory: Path, blocked_command: str | None, message: str) -> dict[str, object]:
    return {
        "result": "ERROR",
        "mode": "invalid_command",
        "directory": str(directory),
        "blocked_command": blocked_command,
        "error": message,
    }


def _append_probe_reason(
    diagnostics: list[str] | None,
    error: BoundedCommandError,
) -> None:
    if diagnostics is not None and error.reason_code not in diagnostics:
        diagnostics.append(error.reason_code)


def is_valid_git_branch_name(
    branch: str,
    diagnostics: list[str] | None = None,
) -> bool:
    try:
        result = run_bounded(
            ["git", "check-ref-format", "--branch", branch],
            operation="worktree_git_branch_name_check",
            capture_output=True,
            text=True,
        )
    except BoundedCommandError as exc:
        _append_probe_reason(diagnostics, exc)
        return False
    return result.returncode == 0


def is_git_repository(
    directory: Path,
    diagnostics: list[str] | None = None,
) -> bool:
    try:
        result = run_bounded(
            ["git", "rev-parse", "--is-inside-work-tree"],
            operation="worktree_git_repository_probe",
            cwd=directory,
            capture_output=True,
            text=True,
        )
    except BoundedCommandError as exc:
        _append_probe_reason(diagnostics, exc)
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def suggested_worktree_path(directory: Path, repo_name: str, suggested_branch: str, blocked_slug: str) -> Path:
    branch_slug = unique_slug(suggested_branch.replace("/", "-"), 48)
    suffix = branch_slug or blocked_slug or "maintenance"
    return (directory.parent / f"{repo_name}-wt-{suffix}").resolve()


def has_disallowed_shell_syntax(command: str) -> bool:
    quote: str | None = None
    index = 0
    while index < len(command):
        char = command[index]
        if quote:
            if char == quote:
                quote = None
            elif char == "\\" and quote == '"' and index + 1 < len(command):
                index += 1
            index += 1
            continue
        if char in {'"', "'"}:
            quote = char
            index += 1
            continue
        if char == "&" and index + 1 < len(command) and command[index + 1] == "&":
            return True
        if char == "|" and index + 1 < len(command) and command[index + 1] == "|":
            return True
        if char in {";", "\n", "|", "<", ">", "`", "(", ")"}:
            return True
        if char == "$" and index + 1 < len(command):
            next_char = command[index + 1]
            if next_char in {"(", "{"} or next_char.isalpha() or next_char == "_":
                return True
        index += 1
    return False


def has_head_commit(
    directory: Path,
    diagnostics: list[str] | None = None,
) -> bool:
    try:
        result = run_bounded(
            ["git", "rev-parse", "--verify", "HEAD"],
            operation="worktree_git_head_probe",
            cwd=directory,
            capture_output=True,
            text=True,
        )
    except BoundedCommandError as exc:
        _append_probe_reason(diagnostics, exc)
        return False
    return result.returncode == 0


def execute_timeout_seconds() -> float:
    raw = os.environ.get("OPENCODE_MAINTENANCE_HELPER_EXEC_TIMEOUT", "").strip()
    if not raw:
        return _DEFAULT_EXECUTE_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError("OPENCODE_MAINTENANCE_HELPER_EXEC_TIMEOUT must be a positive number") from exc
    if not math.isfinite(value):
        raise ValueError("OPENCODE_MAINTENANCE_HELPER_EXEC_TIMEOUT must be a finite number")
    if value <= 0:
        raise ValueError("OPENCODE_MAINTENANCE_HELPER_EXEC_TIMEOUT must be greater than zero")
    return value


def ensure_safe_execute_env_key(key: str) -> None:
    if key not in _SAFE_EXECUTE_ENV_KEYS:
        raise ValueError(f"unsupported execute-mode environment key: {key}")


def apply_execute_env_prefix(argv: list[str], env: dict[str, str]) -> list[str]:
    explicit_env = False
    while argv:
        token = argv[0]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", token):
            key, value = token.split("=", 1)
            ensure_safe_execute_env_key(key)
            env[key] = value
            argv.pop(0)
            continue
        if token == "env":
            explicit_env = True
            argv.pop(0)
            continue
        if token == "--":
            if not explicit_env:
                break
            argv.pop(0)
            break
        if token in {"-u", "--unset"}:
            if not explicit_env:
                raise ValueError(f"unsupported execute-mode prefix without env: {token}")
            option = argv.pop(0)
            if not argv:
                raise ValueError(f"execute mode requires a variable name after env {option}")
            unset_key = argv.pop(0)
            ensure_safe_execute_env_key(unset_key)
            env.pop(unset_key, None)
            continue
        if token.startswith("--unset="):
            if not explicit_env:
                raise ValueError(f"unsupported execute-mode prefix without env: {token}")
            unset_key = token.split("=", 1)[1]
            ensure_safe_execute_env_key(unset_key)
            env.pop(unset_key, None)
            argv.pop(0)
            continue
        if token.startswith("-"):
            if explicit_env:
                raise ValueError(f"unsupported env option for execute mode: {token}")
            break
        break
    return argv


def parse_execute_command(command: str) -> tuple[dict[str, str], list[str]]:
    if has_disallowed_shell_syntax(command):
        raise ValueError("execute mode only supports a single command without shell chaining or redirection")
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        raise ValueError("execute mode requires valid shell-style quoting") from exc
    if not argv:
        raise ValueError("execute mode requires a command to run")
    env = os.environ.copy()
    argv = apply_execute_env_prefix(argv, env)
    if not argv:
        raise ValueError("execute mode requires a command after environment assignments")
    return env, argv


def command_maintenance(args: list[str]) -> int:
    directory = Path.cwd()
    branch: str | None = None
    blocked_command: str | None = None
    json_output = False
    execute = False
    index = 0
    while index < len(args):
        token = args[index]
        if token == "--json":
            json_output = True
            index += 1
            continue
        if token == "--execute":
            execute = True
            index += 1
            continue
        if token == "--directory":
            if index + 1 >= len(args):
                return usage()
            directory = Path(args[index + 1]).expanduser().resolve()
            index += 2
            continue
        if token == "--branch":
            if index + 1 >= len(args):
                return usage()
            branch = args[index + 1].strip()
            index += 2
            continue
        if token == "--command":
            if index + 1 >= len(args):
                return usage()
            blocked_command = args[index + 1].strip()
            index += 2
            continue
        return usage()

    if not directory.exists():
        report = invalid_directory_report(directory, blocked_command, f"directory does not exist: {directory}")
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            print(report["error"], file=sys.stderr)
        return 1

    if not directory.is_dir():
        report = invalid_directory_report(directory, blocked_command, f"directory is not a folder: {directory}")
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            print(report["error"], file=sys.stderr)
        return 1

    probe_diagnostics: list[str] = []
    if not is_git_repository(directory, probe_diagnostics):
        report = invalid_repository_report(directory, blocked_command, f"directory is not a git repository: {directory}")
        if probe_diagnostics:
            report["reason_code"] = probe_diagnostics[0]
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            print(report["error"], file=sys.stderr)
        return 1

    branch_diagnostics: list[str] = []
    if branch and not is_valid_git_branch_name(branch, branch_diagnostics):
        report = invalid_branch_report(directory, blocked_command, branch, f"branch is not a valid git branch name: {branch}")
        if branch_diagnostics:
            report["reason_code"] = branch_diagnostics[0]
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            print(report["error"], file=sys.stderr)
        return 1

    if not blocked_command:
        report = invalid_command_report(directory, blocked_command, "command must not be empty")
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            print(report["error"], file=sys.stderr)
        return 1

    direct_allowed = is_direct_allowed_protected_main_command(blocked_command)

    if execute:
        if direct_allowed:
            report = direct_guidance_report(directory, blocked_command)
            if json_output:
                print(json.dumps(report, indent=2))
            else:
                print(report["note"])
            return 3
        try:
            env, argv = parse_execute_command(blocked_command)
            timeout_seconds = execute_timeout_seconds()
            result = subprocess.run(
                argv,
                cwd=directory,
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            report = {
                "result": "ERROR",
                "mode": "execute_timeout",
                "directory": str(directory),
                "command": blocked_command,
                "error": f"execute mode timed out after {timeout_seconds:g}s",
                "stdout": exc.stdout or "",
                "stderr": exc.stderr or "",
            }
            if json_output:
                print(json.dumps(report, indent=2))
            else:
                print(report["error"], file=sys.stderr)
            return 1
        except (OSError, ValueError) as exc:
            report = {
                "result": "ERROR",
                "mode": "execute_error",
                "directory": str(directory),
                "command": blocked_command,
                "error": str(exc),
            }
            if json_output:
                print(json.dumps(report, indent=2))
            else:
                print(str(exc), file=sys.stderr)
            return 1

        report = {
            "result": "EXECUTED",
            "mode": "execute_run",
            "directory": str(directory),
            "command": blocked_command,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        if json_output:
            print(json.dumps(report, indent=2))
        else:
            if result.stdout:
                print(result.stdout, end="")
            if result.stderr:
                print(result.stderr, end="", file=sys.stderr)
        return result.returncode

    if direct_allowed:
        report = direct_guidance_report(directory, blocked_command)
    else:
        repo_name = directory.name or "repo"
        blocked_slug = slugify(blocked_command or "maintenance")
        suggested_branch = branch or f"chore/{unique_slug(blocked_command or 'maintenance', 40)}"
        suggested_worktree = suggested_worktree_path(directory, repo_name, suggested_branch, blocked_slug)
        head_diagnostics: list[str] = []
        if has_head_commit(directory, head_diagnostics):
            commands = [
                f"git worktree add -b {shell_quote(suggested_branch)} {shell_quote(str(suggested_worktree))} HEAD",
                f"git -C {shell_quote(str(suggested_worktree))} status --short --branch",
            ]
        elif not head_diagnostics:
            commands = [
                f"git -C {shell_quote(str(directory))} add .",
                f'git -C {shell_quote(str(directory))} commit -m "Initial commit"',
                f"git -C {shell_quote(str(directory))} status --short --branch",
            ]
        else:
            report = invalid_repository_report(
                directory,
                blocked_command,
                "unable to determine whether the repository has a HEAD commit",
            )
            report["reason_code"] = head_diagnostics[0]
            if json_output:
                print(json.dumps(report, indent=2))
            else:
                print(report["error"], file=sys.stderr)
            return 1
        report = {
            "result": "FAIL",
            "mode": "maintenance_worktree",
            "directory": str(directory),
            "suggested_worktree": str(suggested_worktree),
            "suggested_branch": suggested_branch,
            "blocked_command": blocked_command,
            "note": (
                "Guidance only: the blocked command was not executed. "
                "Create or use the suggested worktree and rerun the intended command there."
            ),
            "commands": commands,
        }
    if json_output:
        print(json.dumps(report, indent=2))
        return 3

    print(f"directory: {report['directory']}")
    if report.get("mode") == "direct_guidance":
        print(f"note: {report['note']}")
    else:
        print(f"suggested_worktree: {report['suggested_worktree']}")
        print(f"suggested_branch: {report['suggested_branch']}")
        print(f"note: {report['note']}")
    if blocked_command:
        print(f"blocked_command: {blocked_command}")
    print("commands:")
    for command in report["commands"]:
        print(f"- {command}")
    return 3


def main(argv: list[str]) -> int:
    if not argv:
        return usage()
    command = argv[0].strip().lower()
    if command == "maintenance":
        return command_maintenance(argv[1:])
    return usage()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
