"""Notebook cell that starts the watchdog and then stays busy.

The watchdog is a separate process, so it survives a kernel restart. The cell itself never
returns: Colab reclaims machines whose kernel looks idle, and rendering happens outside of it.
"""

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path("/content/studio")
COMMAND = [sys.executable, "/content/watchdog.py", *__WATCHDOG_ARGUMENTS__]  # noqa: F821
STARTUP_SECONDS = 2
BEAT_SECONDS = 30

ROOT.mkdir(exist_ok=True)
log = (ROOT / "watchdog.log").open("ab")
watchdog = subprocess.Popen(COMMAND, stdout=log, stderr=log, start_new_session=True)
time.sleep(STARTUP_SECONDS)
if watchdog.poll() is not None:
    raise SystemExit("WATCHDOG FAILED")
print("WATCHDOG RUNNING", flush=True)
while watchdog.poll() is None:
    time.sleep(BEAT_SECONDS)
    print(".", end="", flush=True)
