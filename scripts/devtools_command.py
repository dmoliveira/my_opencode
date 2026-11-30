#!/usr/bin/env python3

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

from ast_grep_installer import (
    AstGrepInstallError,
    ast_grep_binary_path,
    ast_grep_status,
    install_ast_grep,
)
from playwright_defaults import (
    PLAYWRIGHT_CLI_COMMAND,
    PLAYWRIGHT_CLI_INTEGRITY,
    PLAYWRIGHT_CLI_LICENSE,
    PLAYWRIGHT_CLI_METADATA_FIELDS,
    PLAYWRIGHT_CLI_MIN_NODE_MAJOR,
    PLAYWRIGHT_CLI_NODE_RANGE,
    PLAYWRIGHT_CLI_PACKAGE_SPEC,
    PLAYWRIGHT_CLI_SHASUM,
    PLAYWRIGHT_CLI_SOURCE_REVISION,
    PLAYWRIGHT_CLI_VERSION,
    PLAYWRIGHT_CLI_VERSION_COMMAND,
    PLAYWRIGHT_CLI_VERSION_OUTPUT,
    inspect_playwright_cli_metadata,
    playwright_cli_npm_environment,
)

TOOLS = {
    "ast-grep": {"bin": "ast-grep", "managed": True},
    "direnv": {"bin": "direnv"},
    "ripgrep": {"bin": "rg"},
    "pre-commit": {"bin": "pre-commit"},
    "tmux": {"bin": "tmux"},
    "watchexec": {"bin": "watchexec"},
}
PLAYWRIGHT_CLI_TARGET = "playwright-cli"
PLAYWRIGHT_CLI_CACHE_ENV = "OPENCODE_DEVTOOLS_CACHE_ROOT"
PLAYWRIGHT_CLI_ATTESTATION = "provenance.json"
PLAYWRIGHT_CLI_ATTESTATION_STAGE = f".{PLAYWRIGHT_CLI_ATTESTATION}.tmp"
PLAYWRIGHT_CLI_ATTESTATION_MAX_BYTES = 64 * 1024
PLAYWRIGHT_CLI_PRIVATE_DIRECTORY_MODE = 0o700
PLAYWRIGHT_CLI_PRIVATE_FILE_MODE = 0o600
PLAYWRIGHT_CLI_COMMAND_TIMEOUT = 180
HOOK_INSTALL_TIMEOUT_SECONDS = 30
AST_GREP_ROOT_GUIDANCE = (
    "set OPENCODE_DEVTOOLS_CACHE_ROOT and OPENCODE_DEVTOOLS_BIN_ROOT to "
    "pre-existing absolute current-user-owned mode-0700 directories"
)


def usage() -> int:
    print(
        "usage: /devtools status | /devtools help | /devtools doctor [--json] | /devtools install [all|playwright-cli|<tool> ...] | /devtools hooks-install"
    )
    print(
        "managed exact tool: ast-grep; observed host tools: direnv, ripgrep, pre-commit, tmux, watchexec; optional exact installer: playwright-cli"
    )
    print(
        "notes: install all manages exact ast-grep only; other host tools are manual; playwright-cli requires an explicit exact install"
    )
    print(f"ast-grep setup: {AST_GREP_ROOT_GUIDANCE}")
    return 2


def installed_path(name: str) -> str | None:
    if name == "ast-grep":
        status = ast_grep_status()
        return str(ast_grep_binary_path()) if status.get("ready") else None
    return shutil.which(TOOLS[name]["bin"])


def tool_installed(name: str) -> bool:
    return bool(installed_path(name))


def list_status() -> dict:
    result = {}
    for name in TOOLS:
        if name == "ast-grep":
            managed = ast_grep_status()
            result[name] = {
                "installed": bool(managed.get("ready")),
                "binary": TOOLS[name]["bin"],
                "path": managed.get("path") if managed.get("ready") else None,
                "managed": managed,
            }
            continue
        path = installed_path(name)
        result[name] = {
            "installed": tool_installed(name),
            "binary": TOOLS[name]["bin"],
            "path": path,
        }
    return result


def playwright_cli_cache_dir() -> Path:
    configured = os.environ.get(PLAYWRIGHT_CLI_CACHE_ENV, "").strip()
    root = (
        Path(configured).expanduser()
        if configured
        else Path.home() / ".cache" / "my_opencode" / "devtools"
    )
    return root / PLAYWRIGHT_CLI_TARGET / PLAYWRIGHT_CLI_VERSION


def _normalize_cache_path(path: Path) -> Path:
    expanded = path.expanduser()
    if not expanded.is_absolute() or ".." in expanded.parts:
        raise PermissionError(
            "Playwright CLI cache path must be absolute without traversal"
        )
    if sys.platform == "darwin":
        for alias, target in (
            (Path("/var"), Path("/private/var")),
            (Path("/tmp"), Path("/private/tmp")),
        ):
            if alias != expanded and alias not in expanded.parents:
                continue
            try:
                if alias.is_symlink() and alias.resolve(strict=True) == target:
                    return target / expanded.relative_to(alias)
            except OSError as error:
                raise PermissionError(
                    f"unable to verify Playwright CLI cache alias: {alias}"
                ) from error
    return expanded


def _directory_open_flags() -> int:
    if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
        raise PermissionError(
            "safe Playwright CLI cache writes require no-follow directory opens"
        )
    return os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _file_open_flags() -> int:
    if not hasattr(os, "O_NOFOLLOW"):
        raise PermissionError(
            "safe Playwright CLI cache writes require no-follow file opens"
        )
    return os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0)


def _entry_metadata_at(directory_fd: int, name: str) -> os.stat_result | None:
    try:
        return os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return None


def _validate_ancestor_directory(metadata: os.stat_result) -> None:
    mode = stat.S_IMODE(metadata.st_mode)
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid not in {0, os.getuid()}
        or (
            mode & 0o022
            and not (metadata.st_uid == 0 and metadata.st_mode & stat.S_ISVTX)
        )
    ):
        raise PermissionError("unsafe Playwright CLI cache ancestor directory")


def _validate_private_directory(metadata: os.stat_result) -> None:
    if (
        not stat.S_ISDIR(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) != PLAYWRIGHT_CLI_PRIVATE_DIRECTORY_MODE
    ):
        raise PermissionError("unsafe Playwright CLI cache directory")


def _open_directory_at(
    parent_fd: int,
    name: str,
    *,
    create: bool,
    private: bool,
) -> int:
    if not name or name in {".", ".."} or "/" in name:
        raise PermissionError("invalid Playwright CLI cache directory component")
    parent_metadata = os.fstat(parent_fd)
    _validate_ancestor_directory(parent_metadata)
    before = _entry_metadata_at(parent_fd, name)
    created = False
    if before is None:
        if not create:
            raise FileNotFoundError(name)
        try:
            os.mkdir(name, PLAYWRIGHT_CLI_PRIVATE_DIRECTORY_MODE, dir_fd=parent_fd)
            created = True
        except FileExistsError:
            pass
        before = _entry_metadata_at(parent_fd, name)
    if before is None or not stat.S_ISDIR(before.st_mode):
        raise PermissionError("unsafe Playwright CLI cache directory entry")
    try:
        descriptor = os.open(name, _directory_open_flags(), dir_fd=parent_fd)
    except OSError as error:
        raise PermissionError(
            "unable to open Playwright CLI cache directory safely"
        ) from error
    try:
        if created:
            os.fchmod(descriptor, PLAYWRIGHT_CLI_PRIVATE_DIRECTORY_MODE)
        opened = os.fstat(descriptor)
        current = _entry_metadata_at(parent_fd, name)
        if (
            current is None
            or (before.st_dev, before.st_ino) != (opened.st_dev, opened.st_ino)
            or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)
        ):
            raise PermissionError(
                "Playwright CLI cache directory changed while opening"
            )
        if private:
            _validate_private_directory(opened)
        else:
            _validate_ancestor_directory(opened)
        if stat.S_IMODE(parent_metadata.st_mode) & 0o022 and (
            opened.st_uid != os.getuid() or not (parent_metadata.st_mode & stat.S_ISVTX)
        ):
            raise PermissionError(
                "unsafe child in writable Playwright CLI cache ancestor"
            )
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _open_private_directory(path: Path, *, create: bool) -> int:
    absolute = _normalize_cache_path(path)
    try:
        descriptor = os.open(os.sep, _directory_open_flags())
    except OSError as error:
        raise PermissionError(
            "unable to open Playwright CLI filesystem root safely"
        ) from error
    components = absolute.parts[1:]
    if not components:
        try:
            _validate_private_directory(os.fstat(descriptor))
            return descriptor
        except BaseException:
            os.close(descriptor)
            raise
    try:
        for index, component in enumerate(components):
            child = _open_directory_at(
                descriptor,
                component,
                create=create,
                private=index == len(components) - 1,
            )
            os.close(descriptor)
            descriptor = child
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


def _validate_regular_file(
    metadata: os.stat_result,
    *,
    name: str,
    max_bytes: int,
) -> None:
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or metadata.st_nlink != 1
        or stat.S_IMODE(metadata.st_mode) != PLAYWRIGHT_CLI_PRIVATE_FILE_MODE
        or metadata.st_size < 0
        or metadata.st_size > max_bytes
    ):
        raise PermissionError(f"unsafe Playwright CLI cache file: {name}")


def _read_private_file_at(directory_fd: int, name: str, *, max_bytes: int) -> bytes:
    before = _entry_metadata_at(directory_fd, name)
    if before is None:
        raise FileNotFoundError(name)
    _validate_regular_file(before, name=name, max_bytes=max_bytes)
    descriptor = os.open(
        name,
        os.O_RDONLY | _file_open_flags() | getattr(os, "O_NONBLOCK", 0),
        dir_fd=directory_fd,
    )
    try:
        opened = os.fstat(descriptor)
        current = _entry_metadata_at(directory_fd, name)
        _validate_regular_file(opened, name=name, max_bytes=max_bytes)
        if (
            current is None
            or (before.st_dev, before.st_ino)
            != (
                opened.st_dev,
                opened.st_ino,
            )
            or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)
        ):
            raise PermissionError(
                f"Playwright CLI cache file changed while opening: {name}"
            )
        chunks: list[bytes] = []
        total = 0
        while total <= max_bytes:
            chunk = os.read(descriptor, min(64 * 1024, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
        if total > max_bytes:
            raise PermissionError(
                f"Playwright CLI cache file exceeds its limit: {name}"
            )
        after = os.fstat(descriptor)
        current = _entry_metadata_at(directory_fd, name)
        _validate_regular_file(after, name=name, max_bytes=max_bytes)
        if (
            current is None
            or (after.st_dev, after.st_ino) != (opened.st_dev, opened.st_ino)
            or (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino)
            or after.st_size != total
            or after.st_mtime_ns != opened.st_mtime_ns
            or after.st_ctime_ns != opened.st_ctime_ns
        ):
            raise PermissionError(
                f"Playwright CLI cache file changed while reading: {name}"
            )
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _write_all(descriptor: int, payload: bytes) -> None:
    view = memoryview(payload)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise OSError("short Playwright CLI cache write")
        view = view[written:]


def _create_empty_private_file_at(directory_fd: int, name: str) -> None:
    descriptor = os.open(
        name,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL | _file_open_flags(),
        PLAYWRIGHT_CLI_PRIVATE_FILE_MODE,
        dir_fd=directory_fd,
    )
    try:
        os.fchmod(descriptor, PLAYWRIGHT_CLI_PRIVATE_FILE_MODE)
        metadata = os.fstat(descriptor)
        _validate_regular_file(metadata, name=name, max_bytes=0)
        current = _entry_metadata_at(directory_fd, name)
        if current is None or (current.st_dev, current.st_ino) != (
            metadata.st_dev,
            metadata.st_ino,
        ):
            raise PermissionError(
                f"Playwright CLI cache file changed while creating: {name}"
            )
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _attestation_state_at(directory_fd: int) -> str:
    if _entry_metadata_at(directory_fd, PLAYWRIGHT_CLI_ATTESTATION_STAGE) is not None:
        return "drift"
    try:
        raw = _read_private_file_at(
            directory_fd,
            PLAYWRIGHT_CLI_ATTESTATION,
            max_bytes=PLAYWRIGHT_CLI_ATTESTATION_MAX_BYTES,
        )
    except FileNotFoundError:
        return "not_verified"
    except OSError:
        return "drift"
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return "drift"
    if not isinstance(payload, dict):
        return "drift"
    provenance = payload.get("provenance")
    if not isinstance(provenance, dict):
        return "drift"
    expected = {
        "version": PLAYWRIGHT_CLI_VERSION,
        "license": PLAYWRIGHT_CLI_LICENSE,
        "node_range": PLAYWRIGHT_CLI_NODE_RANGE,
        "integrity": PLAYWRIGHT_CLI_INTEGRITY,
        "shasum": PLAYWRIGHT_CLI_SHASUM,
        "lifecycle_scripts": [],
    }
    valid = all(
        (
            payload.get("package_spec") == PLAYWRIGHT_CLI_PACKAGE_SPEC,
            payload.get("command") == list(PLAYWRIGHT_CLI_COMMAND),
            payload.get("version_output") == PLAYWRIGHT_CLI_VERSION_OUTPUT,
            payload.get("source_revision") == PLAYWRIGHT_CLI_SOURCE_REVISION,
            provenance.get("verified") is True,
            provenance.get("mismatches") == [],
            provenance.get("expected") == expected,
            provenance.get("observed") == expected,
        )
    )
    return "verified" if valid else "drift"


def _validate_existing_cache_entries(directory_fd: int) -> str:
    for name in (
        "home",
        "tmp",
        "xdg-cache",
        "xdg-config",
        "npm-cache",
        "npm-prefix",
        "s",
    ):
        if _entry_metadata_at(directory_fd, name) is not None:
            child_fd = _open_directory_at(
                directory_fd,
                name,
                create=False,
                private=True,
            )
            os.close(child_fd)
    for name in ("user.npmrc", "global.npmrc"):
        try:
            _read_private_file_at(directory_fd, name, max_bytes=0)
        except FileNotFoundError:
            pass
    state = _attestation_state_at(directory_fd)
    if state == "drift":
        raise PermissionError("unsafe Playwright CLI attestation state")
    return state


def _private_directory_state(path: Path) -> str:
    try:
        descriptor = _open_private_directory(path, create=False)
    except FileNotFoundError:
        return "absent"
    except OSError:
        return "unsafe"
    os.close(descriptor)
    return "private"


def _attestation_state(cache: Path) -> str:
    try:
        descriptor = _open_private_directory(cache, create=False)
    except FileNotFoundError:
        return "not_verified"
    except OSError:
        return "drift"
    try:
        return _validate_existing_cache_entries(descriptor)
    except OSError:
        return "drift"
    finally:
        os.close(descriptor)


def prepare_playwright_cli_cache(path: Path) -> None:
    cache_fd = _open_private_directory(path, create=True)
    try:
        _validate_existing_cache_entries(cache_fd)
        for name in (
            "home",
            "tmp",
            "xdg-cache",
            "xdg-config",
            "npm-cache",
            "npm-prefix",
            "s",
        ):
            child_fd = _open_directory_at(
                cache_fd,
                name,
                create=True,
                private=True,
            )
            os.close(child_fd)
        for name in ("user.npmrc", "global.npmrc"):
            if _entry_metadata_at(cache_fd, name) is None:
                _create_empty_private_file_at(cache_fd, name)
        os.fsync(cache_fd)
    finally:
        os.close(cache_fd)


def _node_version() -> tuple[str, int | None]:
    node = shutil.which("node")
    if not node:
        return "", None
    try:
        result = subprocess.run(
            [node, "--version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "", None
    version = result.stdout.strip() if result.returncode == 0 else ""
    try:
        major = int(version.removeprefix("v").split(".", 1)[0])
    except (ValueError, IndexError):
        major = None
    return version, major


def playwright_cli_status() -> dict[str, Any]:
    cache = playwright_cli_cache_dir()
    cache_state = _private_directory_state(cache)
    node_version, node_major = _node_version()
    binaries = {name: bool(shutil.which(name)) for name in ("node", "npm", "npx")}
    missing_binaries = [name for name, present in binaries.items() if not present]
    attestation = (
        _attestation_state(cache) if cache_state == "private" else "not_verified"
    )
    if cache_state == "unsafe":
        attestation = "drift"
    node_supported = (
        node_major is not None and node_major >= PLAYWRIGHT_CLI_MIN_NODE_MAJOR
    )
    ready = not missing_binaries and node_supported and attestation == "verified"
    return {
        "optional": True,
        "ready": ready,
        "package_spec": PLAYWRIGHT_CLI_PACKAGE_SPEC,
        "version": PLAYWRIGHT_CLI_VERSION,
        "source_revision": PLAYWRIGHT_CLI_SOURCE_REVISION,
        "expected_integrity": PLAYWRIGHT_CLI_INTEGRITY,
        "invocation": list(PLAYWRIGHT_CLI_COMMAND),
        "node_version": node_version or None,
        "node_supported": node_supported,
        "missing_binaries": missing_binaries,
        "cache_state": cache_state,
        "attestation": attestation,
    }


def print_status() -> int:
    status = list_status()
    for name, data in status.items():
        if data["installed"]:
            print(f"{name}: installed ({data['path']})")
        else:
            print(f"{name}: missing")
        if name == "ast-grep" and isinstance(data.get("managed"), dict):
            print(f"  managed state: {data['managed'].get('state')}")
    cli = playwright_cli_status()
    print(
        f"{PLAYWRIGHT_CLI_TARGET}: "
        + (
            "ready (verified exact package)"
            if cli["ready"]
            else f"optional ({cli['attestation']})"
        )
    )
    print(f"  invocation: {' '.join(cli['invocation'])}")
    print(f"  expected integrity: {cli['expected_integrity']}")
    if cli["missing_binaries"]:
        print(f"  missing binaries: {', '.join(cli['missing_binaries'])}")
    missing = [name for name, data in status.items() if not data["installed"]]
    manual_missing = [name for name in missing if name != "ast-grep"]
    if manual_missing:
        print("manual guidance:")
        for name in manual_missing:
            print(
                f"- install {name} with your trusted host package workflow and expose {TOOLS[name]['bin']} on PATH"
            )
    print("next:")
    if not status["ast-grep"]["installed"]:
        print("- /devtools install ast-grep")
    print("- /devtools doctor --json")
    if not cli["ready"]:
        print("- /devtools install playwright-cli")
    print("- /devtools hooks-install")
    return 0


def print_doctor(json_output: bool) -> int:
    status = list_status()
    cli = playwright_cli_status()
    missing = [name for name, data in status.items() if not data["installed"]]
    ast_managed = status.get("ast-grep", {}).get("managed")
    ast_state = ast_managed.get("state") if isinstance(ast_managed, dict) else None
    managed_failure = ast_state not in {None, "verified", "missing", "unsupported"}
    optional_warnings = []
    if not cli["ready"]:
        optional_warnings.append(
            "optional playwright-cli is not ready; run /devtools install playwright-cli"
        )
    manual_guidance = [
        f"install {name} manually and expose {TOOLS[name]['bin']} on PATH"
        for name in missing
        if name != "ast-grep"
    ]
    managed_guidance = (
        [
            f"{AST_GREP_ROOT_GUIDANCE}, then run /devtools install ast-grep on Darwin arm64"
        ]
        if "ast-grep" in missing
        else []
    )
    report = {
        "result": "FAIL" if managed_failure else "PASS",
        "tools": status,
        "optional": {PLAYWRIGHT_CLI_TARGET: cli},
        "missing": missing,
        "warnings": [*managed_guidance, *manual_guidance, *optional_warnings],
        "managed_failures": (
            [f"ast-grep managed state requires recovery: {ast_state}"]
            if managed_failure
            else []
        ),
        "quick_fixes": [
            *managed_guidance,
            *manual_guidance,
            "run /devtools hooks-install after pre-commit is available",
            'enable direnv hook in your shell: eval "$(direnv hook zsh)"',
            "for browser-use, install browser-use-sdk manually and export BROWSER_USE_API_KEY before use",
            "for Context7, prefer a local CLI install only when you need it and keep remote MCP disabled by default",
        ]
        if missing
        else [],
    }

    if json_output:
        print(json.dumps(report, indent=2))
    else:
        print("devtools doctor")
        print("--------------")
        for name, data in status.items():
            state = "PASS" if data["installed"] else "MISSING (manual)"
            suffix = data["path"] if data["path"] else "not installed"
            print(f"- {name}: {state} ({suffix})")
        print(f"result: {report['result']}")
        for warning in optional_warnings:
            print(f"warning: {warning}")
        if missing:
            print("quick_fixes:")
            for item in report["quick_fixes"]:
                print(f"- {item}")
        for item in report["managed_failures"]:
            print(f"error: {item}")

    return 1 if managed_failure else 0


def _parse_metadata(stdout: str) -> dict[str, Any]:
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_attestation(cache: Path, payload: dict[str, Any]) -> None:
    encoded = (json.dumps(payload, indent=2) + "\n").encode("utf-8")
    if len(encoded) > PLAYWRIGHT_CLI_ATTESTATION_MAX_BYTES:
        raise PermissionError("Playwright CLI attestation exceeds its size limit")
    cache_fd = _open_private_directory(cache, create=False)
    stage_fd = -1
    stage_identity: tuple[int, int] | None = None
    published = False
    try:
        _validate_existing_cache_entries(cache_fd)
        try:
            existing = _read_private_file_at(
                cache_fd,
                PLAYWRIGHT_CLI_ATTESTATION,
                max_bytes=PLAYWRIGHT_CLI_ATTESTATION_MAX_BYTES,
            )
        except FileNotFoundError:
            existing = None
        if existing is not None:
            if existing == encoded:
                return
            raise PermissionError(
                "existing Playwright CLI attestation will not be replaced"
            )

        stage_fd = os.open(
            PLAYWRIGHT_CLI_ATTESTATION_STAGE,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | _file_open_flags(),
            PLAYWRIGHT_CLI_PRIVATE_FILE_MODE,
            dir_fd=cache_fd,
        )
        opened_stage = os.fstat(stage_fd)
        stage_identity = (opened_stage.st_dev, opened_stage.st_ino)
        stage_entry = _entry_metadata_at(cache_fd, PLAYWRIGHT_CLI_ATTESTATION_STAGE)
        if (
            stage_entry is None
            or (stage_entry.st_dev, stage_entry.st_ino) != stage_identity
        ):
            raise PermissionError(
                "Playwright CLI attestation stage changed after creation"
            )
        os.fchmod(stage_fd, PLAYWRIGHT_CLI_PRIVATE_FILE_MODE)
        _write_all(stage_fd, encoded)
        os.fsync(stage_fd)
        staged = os.fstat(stage_fd)
        _validate_regular_file(
            staged,
            name=PLAYWRIGHT_CLI_ATTESTATION_STAGE,
            max_bytes=PLAYWRIGHT_CLI_ATTESTATION_MAX_BYTES,
        )
        stage_entry = _entry_metadata_at(cache_fd, PLAYWRIGHT_CLI_ATTESTATION_STAGE)
        if (
            stage_entry is None
            or (stage_entry.st_dev, stage_entry.st_ino) != stage_identity
        ):
            raise PermissionError(
                "Playwright CLI attestation stage changed before publication"
            )
        try:
            os.link(
                PLAYWRIGHT_CLI_ATTESTATION_STAGE,
                PLAYWRIGHT_CLI_ATTESTATION,
                src_dir_fd=cache_fd,
                dst_dir_fd=cache_fd,
                follow_symlinks=False,
            )
        except FileExistsError as error:
            raise PermissionError(
                "Playwright CLI attestation appeared before publication"
            ) from error

        staged_entry = _entry_metadata_at(cache_fd, PLAYWRIGHT_CLI_ATTESTATION_STAGE)
        published_entry = _entry_metadata_at(cache_fd, PLAYWRIGHT_CLI_ATTESTATION)
        staged_after = os.fstat(stage_fd)
        if (
            staged_entry is None
            or published_entry is None
            or (staged_entry.st_dev, staged_entry.st_ino) != stage_identity
            or (published_entry.st_dev, published_entry.st_ino) != stage_identity
            or staged_after.st_nlink != 2
        ):
            raise PermissionError(
                "Playwright CLI attestation identity changed during publication"
            )
        os.unlink(PLAYWRIGHT_CLI_ATTESTATION_STAGE, dir_fd=cache_fd)
        os.fsync(cache_fd)
        published_entry = _entry_metadata_at(cache_fd, PLAYWRIGHT_CLI_ATTESTATION)
        published_after = os.fstat(stage_fd)
        if (
            published_entry is None
            or (published_entry.st_dev, published_entry.st_ino) != stage_identity
            or published_after.st_nlink != 1
        ):
            raise PermissionError(
                "Playwright CLI attestation identity changed after publication"
            )
        published = True
    finally:
        try:
            if stage_fd >= 0:
                try:
                    if not published and stage_identity is not None:
                        stage_entry = _entry_metadata_at(
                            cache_fd, PLAYWRIGHT_CLI_ATTESTATION_STAGE
                        )
                        staged = os.fstat(stage_fd)
                        if (
                            stage_entry is not None
                            and (stage_entry.st_dev, stage_entry.st_ino)
                            == stage_identity
                            and (staged.st_dev, staged.st_ino) == stage_identity
                            and staged.st_nlink == 1
                        ):
                            os.unlink(
                                PLAYWRIGHT_CLI_ATTESTATION_STAGE,
                                dir_fd=cache_fd,
                            )
                finally:
                    os.close(stage_fd)
        finally:
            os.close(cache_fd)


def install_playwright_cli() -> int:
    missing = [name for name in ("node", "npm", "npx") if not shutil.which(name)]
    if missing:
        print(f"error: Playwright CLI requires: {', '.join(missing)}")
        return 1
    node_version, node_major = _node_version()
    if node_major is None or node_major < PLAYWRIGHT_CLI_MIN_NODE_MAJOR:
        print(
            f"error: Playwright CLI requires Node {PLAYWRIGHT_CLI_MIN_NODE_MAJOR}+ "
            f"(found {node_version or 'unknown'})"
        )
        return 1

    cache = playwright_cli_cache_dir()
    cache_state = _private_directory_state(cache)
    if cache_state == "unsafe":
        print(f"error: unsafe Playwright CLI cache directory: {cache}")
        return 1
    if cache_state == "private":
        attestation = _attestation_state(cache)
        if attestation == "drift":
            print("error: unsafe Playwright CLI cache state; preserving existing files")
            return 1
        if attestation == "verified":
            try:
                prepare_playwright_cli_cache(cache)
            except OSError as error:
                print(f"error: {error}")
                return 1
            print(f"{PLAYWRIGHT_CLI_TARGET}: verified {PLAYWRIGHT_CLI_VERSION}")
            return 0
    try:
        prepare_playwright_cli_cache(cache)
    except OSError as error:
        print(f"error: {error}")
        return 1
    env = playwright_cli_npm_environment(cache)
    metadata_command = [
        "npm",
        "view",
        PLAYWRIGHT_CLI_PACKAGE_SPEC,
        *PLAYWRIGHT_CLI_METADATA_FIELDS,
        "--json",
    ]
    try:
        metadata_result = subprocess.run(
            metadata_command,
            cwd=cache,
            env=env,
            capture_output=True,
            text=True,
            timeout=PLAYWRIGHT_CLI_COMMAND_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("error: exact Playwright CLI registry metadata lookup timed out")
        return 1
    if metadata_result.returncode != 0:
        print("error: exact Playwright CLI registry metadata lookup failed")
        return 1
    provenance = inspect_playwright_cli_metadata(
        _parse_metadata(metadata_result.stdout)
    )
    if not provenance["verified"]:
        print(
            "error: Playwright CLI provenance mismatch: "
            + ", ".join(provenance["mismatches"])
        )
        return 1

    try:
        version_result = subprocess.run(
            list(PLAYWRIGHT_CLI_VERSION_COMMAND),
            cwd=cache,
            env=env,
            capture_output=True,
            text=True,
            timeout=PLAYWRIGHT_CLI_COMMAND_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        print("error: exact Playwright CLI version execution timed out")
        return 1
    version_output = version_result.stdout.strip()
    if (
        version_result.returncode != 0
        or version_output != PLAYWRIGHT_CLI_VERSION_OUTPUT
    ):
        print("error: exact Playwright CLI version execution failed closed")
        return 1
    try:
        _write_attestation(
            cache,
            {
                "package_spec": PLAYWRIGHT_CLI_PACKAGE_SPEC,
                "command": list(PLAYWRIGHT_CLI_COMMAND),
                "version_output": version_output,
                "source_revision": PLAYWRIGHT_CLI_SOURCE_REVISION,
                "provenance": provenance,
            },
        )
    except OSError as error:
        print(f"error: unable to publish Playwright CLI attestation safely: {error}")
        return 1
    print(f"{PLAYWRIGHT_CLI_TARGET}: verified {version_output}")
    return 0


def install_tools(targets: list[str]) -> int:
    observe_all = not targets or targets == ["all"]
    names = list(TOOLS.keys()) if observe_all else targets
    valid_targets = {*TOOLS, PLAYWRIGHT_CLI_TARGET}
    invalid = [name for name in names if name not in valid_targets]
    if invalid:
        print(f"error: unknown tool(s): {', '.join(invalid)}")
        return usage()

    if PLAYWRIGHT_CLI_TARGET in names:
        if install_playwright_cli() != 0:
            return 1
        names = [name for name in names if name != PLAYWRIGHT_CLI_TARGET]
    if not names:
        return 0
    if "ast-grep" in names:
        try:
            installed = install_ast_grep()
        except AstGrepInstallError as error:
            print(json.dumps(error.as_dict(), sort_keys=True))
            if error.reason_code in {
                "ast_grep_root_unavailable",
                "ast_grep_root_unsafe",
            }:
                print(f"ast-grep setup: {AST_GREP_ROOT_GUIDANCE}")
            return 1
        print(
            "ast-grep: "
            + ("installed" if installed.get("changed") else "already verified")
            + f" ({installed.get('path')})"
        )
        names = [name for name in names if name != "ast-grep"]
    missing = []
    for name in names:
        if tool_installed(name):
            print(f"{name}: observed ({installed_path(name)})")
            continue
        missing.append(name)
        print(
            f"{name}: not installed; manage it manually and expose "
            f"{TOOLS[name]['bin']} on PATH"
        )

    if missing and not observe_all:
        return 1
    return 0


def hooks_install() -> int:
    pre_commit = shutil.which("pre-commit")
    if not pre_commit:
        print(
            "error: pre-commit is missing; install it with your trusted host workflow"
        )
        return 1

    try:
        installed = subprocess.run(
            [pre_commit, "install"],
            timeout=HOOK_INSTALL_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        print("error: pre-commit hook installation timed out")
        return 1
    except OSError as error:
        print(f"error: unable to run pre-commit: {error}")
        return 1
    if installed.returncode != 0:
        return 1
    print("git hooks installed: pre-commit")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] == "status":
        return print_status()
    if argv[0] == "help":
        return usage()
    if argv[0] == "doctor":
        if len(argv) > 2 or (len(argv) == 2 and argv[1] != "--json"):
            return usage()
        return print_doctor(json_output=(len(argv) == 2 and argv[1] == "--json"))
    if argv[0] == "install":
        return install_tools(argv[1:])
    if argv[0] == "hooks-install":
        return hooks_install()
    return usage()


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except Exception as exc:
        print(f"error: {exc}")
        raise SystemExit(1)
