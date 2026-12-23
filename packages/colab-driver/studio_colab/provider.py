"""Runs tasks on a Colab VM, and makes sure that VM does not outlive the batch."""

import json
import logging
import os
import secrets
import shlex
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import httpx
from studio_core.compute.base import (
    Account,
    ComputeError,
    ConnectionLostError,
    Estimate,
    Gpu,
    InsufficientUnitsError,
    Progress,
    SessionLimits,
    SessionState,
    SessionStatus,
    StopNotConfirmedError,
    Task,
    TaskState,
    TaskStatus,
    VideoTask,
)
from studio_core.errors import MissingToolError, NotReadyError
from studio_core.models import VideoModel
from studio_core.schema import Model
from studio_core.store import write_atomic

from studio_colab import estimates
from studio_colab.cli import ColabCli, ColabCommandError, Session
from studio_colab.remote import Comfy, Watchdog
from studio_colab.tunnel import Tunnel, ensure_key, free_port
from studio_colab.workflows import WORKER, build_workflow

COMFY_PORT = 8188
WATCHDOG_PORT = 8190
LEASE_SECONDS = 300
"""How long the VM survives without news from this machine."""
_SETUP_LEASE_SECONDS = 600
_RENEW_SECONDS = 30
_WATCHDOG_START_SECONDS = 90
_SETUP_SECONDS = 30 * 60
_STOP_ATTEMPTS = 5
_REMOTE_FOLDER = "/content/studio"

logger = logging.getLogger(__name__)


class SessionRecord(Model):
    """Saved before the VM is requested, so that any process can stop it later."""

    name: str
    gpu: Gpu
    started_at: float
    endpoint: str | None = None
    units_per_hour: float


class ColabProvider:
    name = "colab"
    simulated = False

    def __init__(
        self,
        state_folder: Path,
        *,
        cli: ColabCli | None = None,
        sleep: Callable[[float], None] = time.sleep,
        ssh_user: str = "root",
        reconnect_seconds: float = 180,
        renew_seconds: float = _RENEW_SECONDS,
    ) -> None:
        self._cli = cli or ColabCli()
        self._sleep = sleep
        self._ssh_user = ssh_user
        self._reconnect_seconds = reconnect_seconds
        self._renew_seconds = renew_seconds
        self._record_path = state_folder / "colab-session.json"
        self._key_path = state_folder / "ssh" / "id_ed25519"
        self._measurements = estimates.Measurements(state_folder / "colab-measurements.json")
        self._record = self._read_record()
        self._state = SessionState.STOPPED
        self._tunnel: Tunnel | None = None
        self._comfy: Comfy | None = None
        self._watchdog: Watchdog | None = None
        self._cell: subprocess.Popen[bytes] | None = None
        self._tasks: dict[str, tuple[Task, float]] = {}
        self._closing = threading.Event()
        self._connection_lock = threading.Lock()
        self._keeper: threading.Thread | None = None

    # Account and cost

    def account(self) -> Account:
        try:
            usage = self._cli.usage()
            sessions = self._cli.sessions()
        except (ComputeError, MissingToolError) as error:
            return Account(connected=False, problem=str(error))
        return Account(
            connected=True,
            balance=usage.balance,
            active_sessions=tuple(f"{item.name} ({item.hardware})" for item in sessions),
        )

    def estimate(self, tasks: Sequence[Task], gpu: Gpu) -> Estimate:
        return estimates.estimate(tasks, gpu, self._measurements)

    # Session

    def start(
        self, gpu: Gpu, tasks: Sequence[Task], limits: SessionLimits, progress: Progress
    ) -> None:
        models = sorted({task.model.value for task in tasks})
        token = _hugging_face_token(models)
        progress("Checking the unit balance")
        units = self._affordable_units(limits)
        began = time.time()
        try:
            self._allocate(gpu, progress)
            self._start_watchdog(limits, units, progress)
            self._connect(progress)
            self._apply_measured_rate(units, began)
            self._install(models, token, progress)
        except BaseException:
            # Ctrl+C included: never leave without releasing the VM.
            self.stop()
            raise
        self._state = SessionState.READY
        self._measurements.add(estimates.setup_key(gpu, models), time.time() - began)

    def status(self) -> SessionStatus:
        if self._record is None:
            return SessionStatus(SessionState.STOPPED)
        elapsed = time.time() - self._record.started_at
        return SessionStatus(
            state=self._state,
            gpu=self._record.gpu,
            elapsed_seconds=elapsed,
            units_used=round(elapsed / 3600 * self._record.units_per_hour, 3),
            units_per_hour=self._record.units_per_hour,
        )

    def stop(self) -> SessionStatus:
        record = self._record or self._read_record()
        final = self.status()
        self._disconnect()
        if record is not None:
            self._release(record)
            self._record_path.unlink(missing_ok=True)
        self._record = None
        self._state = SessionState.STOPPED
        return SessionStatus(
            SessionState.STOPPED, final.gpu, final.elapsed_seconds, final.units_used
        )

    # Tasks

    def submit(self, task: Task) -> str:
        gpu = self._require_record().gpu

        def send(comfy: Comfy) -> str:
            keyframe = comfy.upload_image(task.keyframe) if isinstance(task, VideoTask) else None
            return comfy.submit(build_workflow(task, gpu, keyframe))

        handle = self._call(send)
        self._tasks[handle] = (task, time.monotonic())
        return handle

    def poll(self, handle: str) -> TaskStatus:
        status = self._call(lambda comfy: comfy.poll(handle))
        task, submitted = self._tasks[handle]
        gpu = self._require_record().gpu
        if status.state is TaskState.DONE:
            per_unit = status.compute_seconds / estimates.task_size(task)
            self._measurements.add(estimates.task_key(task, gpu), per_unit)
        if status.state is not TaskState.RUNNING:
            return status
        # ComfyUI only streams step counts to browsers. Time is accurate enough for a bar.
        expected = max(1.0, estimates.expected_seconds(task, gpu, self._measurements))
        elapsed = time.monotonic() - submitted
        return TaskStatus(TaskState.RUNNING, progress=min(0.95, elapsed / expected))

    def download(self, handle: str, destination: Path) -> None:
        self._call(lambda comfy: comfy.download(handle, destination))
        self._tasks.pop(handle, None)

    def cancel(self, handle: str) -> None:
        self._tasks.pop(handle, None)
        comfy = self._comfy
        if comfy is None:
            return
        try:
            comfy.cancel(handle)
        except httpx.HTTPError:
            logger.info("Could not cancel the task; the VM is about to be released anyway")

    # Start-up steps

    def _affordable_units(self, limits: SessionLimits) -> float:
        balance = self._cli.usage().balance
        if balance <= 0:
            raise InsufficientUnitsError(
                "Your Colab balance has no compute units left.",
                hint="SSH access is not allowed on the free tier. Wait for your monthly units.",
            )
        return min(balance, limits.max_units)

    def _allocate(self, gpu: Gpu, progress: Progress) -> None:
        progress(f"Asking Colab for an {gpu}")
        before = {session.endpoint for session in self._cli.sessions()}
        record = SessionRecord(
            name=f"studio-{secrets.token_hex(3)}",
            gpu=gpu,
            started_at=time.time(),
            units_per_hour=estimates.reference_rate(gpu),
        )
        self._save_record(record)
        self._state = SessionState.STARTING
        try:
            self._cli.new(record.name, gpu)
        finally:
            created = self._find_created(record, before)
            if created is not None:
                self._save_record(record.model_copy(update={"endpoint": created.endpoint}))
        if created is None:
            raise ComputeError("Colab reported a new VM, but it is not in the session list.")

    def _find_created(self, record: SessionRecord, before: set[str]) -> Session | None:
        """The new VM. A request that timed out may still have produced one, without a name."""
        sessions = self._cli.sessions()
        named = [session for session in sessions if session.name == record.name]
        nameless = [
            session
            for session in sessions
            if session.name == "?"
            and session.hardware == record.gpu
            and session.endpoint not in before
        ]
        return next(iter(named + nameless), None)

    def _start_watchdog(self, limits: SessionLimits, units: float, progress: Progress) -> None:
        progress("Starting the watchdog")
        record = self._require_record()
        elapsed = time.time() - record.started_at
        limit = min(limits.max_minutes * 60, units / record.units_per_hour * 3600) - elapsed
        self._cli.upload(record.name, WORKER / "watchdog.py", "/content/watchdog.py")
        arguments = [
            *("--port", str(WATCHDOG_PORT), "--lease", str(_SETUP_LEASE_SECONDS)),
            *("--limit", f"{limit:.0f}", "--status-file", f"{_REMOTE_FOLDER}/status.json"),
        ]
        template = (WORKER / "launch_watchdog.py").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="studio-") as name:
            script, log = Path(name) / "cell.py", Path(name) / "cell.log"
            script.write_text(template.replace("__WATCHDOG_ARGUMENTS__", repr(arguments)))
            self._cell = self._cli.start_cell(record.name, script, log)
            deadline = time.monotonic() + _WATCHDOG_START_SECONDS
            while time.monotonic() < deadline:
                if "WATCHDOG RUNNING" in log.read_text(errors="replace"):
                    return
                if self._cell.poll() is not None:
                    break
                self._sleep(0.5)
        raise ComputeError("The watchdog did not start, so the VM was released.")

    def _connect(self, progress: Progress) -> None:
        progress("Opening the private connection")
        comfy_port, watchdog_port = free_port(), free_port()
        self._tunnel = Tunnel(
            self._cli.program,
            self._require_record().name,
            ensure_key(self._key_path),
            {comfy_port: COMFY_PORT, watchdog_port: WATCHDOG_PORT},
            user=self._ssh_user,
        )
        self._tunnel.open()
        self._comfy = Comfy(f"http://127.0.0.1:{comfy_port}")
        self._watchdog = Watchdog(f"http://127.0.0.1:{watchdog_port}")
        self._watchdog.renew(_SETUP_LEASE_SECONDS)
        self._closing.clear()
        self._keeper = threading.Thread(target=self._keep_alive, name="colab-lease", daemon=True)
        self._keeper.start()

    def _apply_measured_rate(self, units: float, began: float) -> None:
        """Replace the reference rate by the real one, and the VM's deadline with it."""
        usage = self._cli.usage()
        # The rate covers the whole account, so it only means something with one VM running.
        if usage.units_per_hour <= 0 or usage.assignments != 1 or self._watchdog is None:
            return
        record = self._require_record()
        self._save_record(record.model_copy(update={"units_per_hour": usage.units_per_hour}))
        self._measurements.add(estimates.rate_key(record.gpu), usage.units_per_hour)
        elapsed = time.time() - began
        self._watchdog.tighten_limit(units / usage.units_per_hour * 3600 - elapsed)

    def _install(self, models: Sequence[str], token: str, progress: Progress) -> None:
        tunnel, watchdog = self._tunnel, self._watchdog
        if tunnel is None or watchdog is None:
            raise ComputeError("The VM is not connected.")
        for name in ("bootstrap.py", "models.json"):
            content = (WORKER / name).read_bytes()
            tunnel.run(f"cat > {_REMOTE_FOLDER}/{name}", stdin=content)
        command = shlex.join(["python3", f"{_REMOTE_FOLDER}/bootstrap.py", *models])
        log = f"{_REMOTE_FOLDER}/bootstrap.log"
        # The token goes through a pipe held by the shell: no file, no argument, no log.
        tunnel.run(
            f'read -r TOKEN; (echo "$TOKEN" | setsid nohup {command}) > {log} 2>&1 &',
            stdin=f"{token}\n".encode(),
        )
        deadline = time.monotonic() + _SETUP_SECONDS
        while time.monotonic() < deadline:
            status = self._retry(watchdog.setup)
            if status is not None:
                progress(status.message)
                if status.state == "ready":
                    return
                if status.state == "failed":
                    tail = tunnel.run(f"tail -n 15 {log} || true")
                    logger.error("VM setup failed:\n%s", tail)
                    raise ComputeError(f"Setting up the VM failed: {status.message}")
            else:
                progress("Setting up the VM")
            self._sleep(2)
        raise ComputeError("Setting up the VM took too long.")

    # Connection upkeep

    def _keep_alive(self) -> None:
        while not self._closing.wait(self._renew_seconds):
            watchdog = self._watchdog
            if watchdog is None:
                return
            try:
                watchdog.renew(LEASE_SECONDS)
            except httpx.HTTPError:
                logger.warning("Could not renew the lease of the VM; reconnecting")
                self._reopen()

    def _call[T](self, action: Callable[[Comfy], T]) -> T:
        comfy = self._comfy
        if comfy is None or self._state is not SessionState.READY:
            raise ConnectionLostError("The VM is not connected.")
        return self._retry(lambda: action(comfy))

    def _retry[T](self, action: Callable[[], T]) -> T:
        """Ride out short network failures by reopening the tunnel."""
        deadline = time.monotonic() + self._reconnect_seconds
        while True:
            try:
                return action()
            except httpx.HTTPStatusError as error:
                raise ComputeError(
                    f"The VM answered with an error {error.response.status_code}."
                ) from error
            except httpx.TransportError as error:
                if self._closing.is_set() or time.monotonic() >= deadline:
                    self._state = SessionState.LOST
                    raise ConnectionLostError(
                        "The connection to the VM was lost.",
                        hint="Finished files are safe. Run the step again to resume.",
                    ) from error
                self._reopen()
                self._sleep(2)

    def _reopen(self) -> None:
        with self._connection_lock:
            if self._tunnel is None or self._closing.is_set():
                return
            try:
                if self._watchdog is not None:
                    self._watchdog.renew(LEASE_SECONDS)
            except httpx.HTTPError:
                try:
                    self._tunnel.open()
                except ComputeError:
                    logger.warning("The VM is still unreachable")

    def _disconnect(self) -> None:
        self._closing.set()
        with self._connection_lock:
            for client in (self._comfy, self._watchdog):
                if client is not None:
                    client.close()
            if self._tunnel is not None:
                self._tunnel.close()
            self._tunnel = self._comfy = self._watchdog = None
        if self._keeper is not None:
            self._keeper.join(timeout=10)
            self._keeper = None
        if self._cell is not None:
            self._cell.terminate()
            self._cell.wait()
            self._cell = None
        self._tasks.clear()

    # Release

    def _release(self, record: SessionRecord) -> None:
        """Stop the VM and check that Colab no longer lists it."""
        for attempt in range(_STOP_ATTEMPTS):
            if attempt:
                self._sleep(2**attempt)
            try:
                running = [
                    session
                    for session in self._cli.sessions()
                    if session.name == record.name or session.endpoint == record.endpoint
                ]
                if not running:
                    return
                for session in running:
                    self._cli.stop(session.endpoint if session.name == "?" else session.name)
            except (ColabCommandError, MissingToolError) as error:
                logger.warning("Stopping the VM failed: %s", error)
        raise StopNotConfirmedError(
            f"Could not confirm that the Colab VM '{record.name}' is stopped.",
            hint=(
                "Run `colab sessions`, then `colab stop -s NAME`. The watchdog on the VM releases "
                f"it by itself after {LEASE_SECONDS // 60} minutes without contact."
            ),
        )

    # Session record

    def _require_record(self) -> SessionRecord:
        if self._record is None:
            raise ComputeError("There is no Colab session.")
        return self._record

    def _save_record(self, record: SessionRecord) -> None:
        self._record = record
        write_atomic(self._record_path, record.model_dump_json(indent=2).encode())

    def _read_record(self) -> SessionRecord | None:
        try:
            return SessionRecord.model_validate(json.loads(self._record_path.read_bytes()))
        except FileNotFoundError:
            return None


def _hugging_face_token(models: Sequence[str]) -> str:
    """LTX-2.5 is behind a license the user has to accept with their own account."""
    if VideoModel.LTX25.value not in models:
        return ""
    token = os.environ.get("HF_TOKEN", "")
    if not token:
        raise NotReadyError(
            "LTX-2.5 needs a Hugging Face token.",
            hint=(
                "Accept its license at https://huggingface.co/Lightricks/LTX-2.5, then set "
                "HF_TOKEN. Wan 2.2 needs no account."
            ),
        )
    return token
