#!/usr/bin/env python3
"""A stand-in for the `colab` command, for tests that must not touch a real account.

It answers with the exact text of google-colab-cli 0.8.1. The "VM" is a folder on this machine:
notebook cells run as local processes, and `ssh --proxy-mode` starts a private `sshd` that speaks
over stdin, so the driver's real tunnel code is exercised.

Behavior is read from `state.json` in FAKE_COLAB_HOME, which tests edit to simulate problems.
"""

import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

HOME = Path(os.environ["FAKE_COLAB_HOME"])
STATE = HOME / "state.json"
VM = HOME / "vm"


def load() -> dict[str, Any]:
    state: dict[str, Any] = json.loads(STATE.read_text())
    known = HOME / "sessions.json"
    if known.is_file():
        # Like the real tool, which names the sessions its own file knows.
        names = {item["endpoint"]: item["name"] for item in json.loads(known.read_text()).values()}
        for session in state["sessions"]:
            session["name"] = names.get(session["endpoint"], session["name"])
    return state


def save(state: dict[str, Any]) -> None:
    temporary = STATE.with_suffix(f".{os.getpid()}")
    temporary.write_text(json.dumps(state))
    temporary.replace(STATE)


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def option(arguments: list[str], name: str) -> str:
    return arguments[arguments.index(name) + 1]


def visible_sessions(state: dict[str, Any]) -> list[dict[str, Any]]:
    """A VM can take a while to show up in Colab's list."""
    return [item for item in state["sessions"] if item.get("visible_at", 0) <= time.time()]


def usage() -> None:
    state = load()
    running = len(state["sessions"])
    print(f"Current balance: {state['balance']:.2f} compute units")
    print(f"Usage rate: {state['rate'] * running:.2f}/hr")
    print(f"Active assignments: {running}")


def sessions() -> None:
    state = load()
    if state["failing_lists"] > 0:
        state["failing_lists"] -= 1
        save(state)
        fail("ConnectionError: could not reach colab.research.google.com")
    listed = visible_sessions(state)
    if not listed:
        print("[colab] No active sessions found on server.")
    for item in listed:
        print(
            f"[{item['name']}] {item['endpoint']} | Hardware: {item['gpu']} | Shape: Standard"
            " | Variant: GPU"
        )


def new(arguments: list[str]) -> None:
    state, gpu = load(), option(arguments, "--gpu")
    if gpu in state["refused_gpus"]:
        fail("[colab] Allocation refused (precondition failed). This can mean too many sessions.")
    if gpu in state["broken_gpus"]:
        fail("[colab] Backend returned HTTP 504.")
    is_short = gpu in state["short_gpus"]
    if is_short and state["late_seconds"] == 0:
        fail("[colab] Backend returned HTTP 503.")
    slow = is_short or gpu in state["slow_gpus"]
    name = "?" if slow else option(arguments, "-s")
    endpoint = f"m-s-{len(state['log'])}"
    visible_at = time.time() + (state["late_seconds"] if slow else 0)
    state["sessions"].append(
        {"name": name, "endpoint": endpoint, "gpu": gpu, "visible_at": visible_at}
    )
    state["log"].append(f"new {gpu}")
    save(state)
    (VM / "content").mkdir(parents=True, exist_ok=True)
    if slow:
        if is_short:
            fail("[colab] Backend returned HTTP 503.")
        # The real tool repeats a request that timed out, unless told not to.
        if state["retry_is_refused"] and os.environ.get("COLAB_CLI_ASSIGN_RETRIES") != "0":
            fail("[colab] Allocation refused (precondition failed).")
        fail(f"[colab] Allocation request for {gpu} timed out.")
    print("[colab] Session READY.")


def stop(arguments: list[str]) -> None:
    state, target = load(), option(arguments, "-s")
    if state["failing_stops"] > 0:
        state["failing_stops"] -= 1
        save(state)
        fail("ConnectionError: could not reach colab.research.google.com")
    kept = [item for item in state["sessions"] if target not in (item["name"], item["endpoint"])]
    if len(kept) == len(state["sessions"]):
        fail(f"[colab] Session '{target}' not found.")
    state["sessions"] = kept
    state["log"].append(f"stop {target}")
    save(state)
    # What runs on a VM ends with it.
    subprocess.run(["pkill", "-KILL", "-f", str(VM / "content" / "watchdog.py")], check=False)
    print("[colab] Session terminated.")


def execute(arguments: list[str]) -> None:
    """Run a cell. Like a real kernel, it keeps running when the client goes away."""
    state = load()
    if state["broken_kernels"] > 0:
        state["broken_kernels"] -= 1
        save(state)
        fail("Kernel error")
    code = Path(option(arguments, "-f")).read_text().replace("/content", str(VM / "content"))
    cell = VM / "cell.py"
    cell.write_text(code)
    environment = {**os.environ, "TBE_RUNTIME_ADDR": load()["runtime_address"]}
    kernel = subprocess.Popen(
        [sys.executable, "-u", str(cell)], env=environment, start_new_session=True
    )
    kernel.wait()


def upload(arguments: list[str]) -> None:
    source, destination = arguments[-2:]
    (VM / destination.lstrip("/")).write_bytes(Path(source).read_bytes())


def ssh(arguments: list[str]) -> None:
    state, name = load(), option(arguments, "-s")
    if all(item["name"] != name for item in state["sessions"]):
        if "--colab-internal-mode" in arguments:
            fail(f"[colab] session '{name}' not found.")
        # Like the real tool, whose default is to create what is missing.
        new(["-s", name, "--gpu", "CPU"])
    if state["offline"]:
        fail("Runtime sshd unreachable")
    public_key = Path(option(arguments, "-i") + ".pub").read_text()
    (HOME / "authorized_keys").write_text(public_key)
    shell = shlex.join([sys.executable, __file__, "remote-shell"])
    sshd = ["/usr/sbin/sshd", "-i", "-f", "/dev/null", "-h", str(HOME / "host_key")]
    for setting in (
        f"AuthorizedKeysFile={HOME / 'authorized_keys'}",
        "StrictModes=no",
        "UsePAM=no",
        f"SetEnv=FAKE_COLAB_HOME={HOME}",
        f"ForceCommand={shell}",
    ):
        sshd += ["-o", setting]
    os.execv(sshd[0], sshd)


def remote_shell() -> None:
    """What the VM does with a command received over SSH."""
    command = os.environ["SSH_ORIGINAL_COMMAND"].replace("/content", str(VM / "content"))
    if "bootstrap.py" in command and "nohup" in command:
        # Installing gigabytes of models is the one part that is not simulated for real.
        (HOME / "bootstrap-token").write_text(sys.stdin.readline().strip())
        status = VM / "content" / "studio" / "status.json"
        status.write_text(json.dumps(load()["setup_result"]))
        return
    os.execv("/bin/sh", ["/bin/sh", "-c", command])


COMMANDS: dict[str, Callable[[list[str]], None]] = {
    "usage": lambda _: usage(),
    "sessions": lambda _: sessions(),
    "new": new,
    "stop": stop,
    "exec": execute,
    "upload": upload,
    "ssh": ssh,
    "remote-shell": lambda _: remote_shell(),
}

if __name__ == "__main__":
    with (HOME / "commands.log").open("a") as log:
        log.write(shlex.join(sys.argv[1:]) + "\n")
    COMMANDS[sys.argv[1]](sys.argv[2:])
