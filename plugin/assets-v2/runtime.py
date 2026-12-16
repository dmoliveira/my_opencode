"""Process and artifact boundaries shared by the local renderers."""

import os
import re
import resource
import signal
import stat
import subprocess
import tempfile
from contextlib import contextmanager

MAX_BYTES = 32 * 1024 * 1024


class AssetError(Exception):
    pass


def stop(child):
    # codex-image starts `codex exec` in its own process group. Both belong
    # to the new session below, so killing only the CLI would orphan Codex.
    try:
        os.killpg(child.pid, signal.SIGSTOP)
        groups = subprocess.check_output(["/bin/ps", "-axo", "pgid="], timeout=2)
        for group in set(map(int, groups.split())) - {child.pid, 0}:
            try:
                if os.getsid(group) == child.pid:
                    os.killpg(group, signal.SIGKILL)
            except (PermissionError, ProcessLookupError):
                pass
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=3)


def model_limits():
    # The renderer is a single-threaded, one-shot Python process. Only
    # constrain the offline engine, never the parent or Codex CLI.
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_BYTES, MAX_BYTES))


def run(args, cwd, timeout, *, model_env=None):
    with tempfile.TemporaryFile() as log:
        child = subprocess.Popen(
            args, cwd=cwd, stdin=subprocess.DEVNULL, start_new_session=True,
            stdout=log if model_env is None else subprocess.DEVNULL,
            stderr=subprocess.DEVNULL if model_env is None else log,
            env=model_env, preexec_fn=model_limits if model_env is not None else None,
        )
        try:
            code = child.wait(timeout=timeout)
        except BaseException:
            stop(child)
            raise
        log.seek(0)
        return code, log.read(65536)


@contextmanager
def project_file(path, *, create_dirs=False):
    """Walk once under the project, returning a pinned parent and a basename."""
    parts = path.split("/")
    if len(path) > 512 or not all(re.fullmatch(r"[\w-][\w. -]*", p, re.ASCII) for p in parts):
        raise AssetError("Use a project-relative file path.")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    directory = os.open(".", flags)
    try:
        for component in parts[:-1]:
            if create_dirs:
                try:
                    os.mkdir(component, dir_fd=directory)
                except FileExistsError:
                    pass
            child = os.open(component, flags, dir_fd=directory)
            os.close(directory)
            directory = child
        yield directory, parts[-1]
    finally:
        os.close(directory)


def artifact(path, *, directory=None, limit=MAX_BYTES):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags, dir_fd=directory), "rb") as file:
        if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
            raise AssetError("Expected a regular asset file.")
        data = file.read(limit + 1)
        if not 0 < len(data) <= limit:
            raise AssetError("Empty or oversized asset.")
        return data
