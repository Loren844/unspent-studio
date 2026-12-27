"""Keeps a Mac awake while it works: asleep, it loses the machine it is paying for."""

import logging
import os
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager

logger = logging.getLogger(__name__)


@contextmanager
def kept_awake() -> Iterator[None]:
    """Closing the lid still puts it to sleep. Linux servers do not sleep, so nothing is done."""
    process = None
    if sys.platform == "darwin":
        try:
            # `-w`: it ends with this process, however that happens.
            process = subprocess.Popen(
                ["/usr/bin/caffeinate", "-i", "-s", "-w", str(os.getpid())],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            logger.warning("Could not keep the computer awake")
    try:
        yield
    finally:
        if process is not None:
            process.terminate()
            process.wait()
