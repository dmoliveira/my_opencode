"""Loaded as sitecustomize only in disposable hung-version probe tests."""

import atexit
import os
import select
import selectors
import time
from pathlib import Path


def record_cleanup(fd: int) -> None:
    # A killed leader alone isn't enough: a descendant may still own stdout.
    try:
        if select.select([fd], [], [], 1)[0] and os.read(fd, 1) == b"":
            Path(__file__).with_name("expired-and-closed").touch()
    finally:
        os.close(fd)


class LateRegistration(selectors.DefaultSelector):
    def __enter__(self):
        self.clock = time.monotonic
        return super().__enter__()

    def __exit__(self, *args):
        time.monotonic = self.clock
        return super().__exit__(*args)

    def register(self, fileobj, events, data=None):
        started = self.clock()
        key = super().register(fileobj, events, data)
        # Consume only the fixture's readiness byte. A slow shell launch
        # must not let the timeout race ahead of the child inheriting stdout.
        if not super().select(4) or os.read(key.fd, 1) != b"!":
            raise RuntimeError("version probe fixture did not signal readiness")
        # Include startup in the simulated 4.75 s, then let the probe spend
        # its remaining quarter second in the real selector.
        offset = 4.75 - (self.clock() - started)
        time.monotonic = lambda: self.clock() + offset
        self.pipe = key.fd
        return key

    def select(self, timeout=None):
        ready = super().select(timeout)
        if not ready and timeout is not None and 0 < timeout <= 0.25:
            atexit.register(record_cleanup, os.dup(self.pipe))
        return ready


if __name__ == "sitecustomize":
    selectors.DefaultSelector = LateRegistration
