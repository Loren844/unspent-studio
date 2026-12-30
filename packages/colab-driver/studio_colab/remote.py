"""HTTP clients for the two services on the VM: ComfyUI and the watchdog."""

from dataclasses import dataclass
from pathlib import Path

import httpx
from studio_core.compute.base import ComputeError, TaskState, TaskStatus

from studio_colab.workflows import Workflow

_STATES = {
    "pending": TaskState.QUEUED,
    "in_progress": TaskState.RUNNING,
    "completed": TaskState.DONE,
    "failed": TaskState.FAILED,
    "cancelled": TaskState.FAILED,
}
_CHUNK_BYTES = 1 << 20


class Comfy:
    def __init__(self, base_url: str) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=30)

    def upload_image(self, path: Path) -> str:
        media_types = {
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".png": "image/png",
        }
        mime = media_types.get(path.suffix.lower(), "application/octet-stream")
        with path.open("rb") as file:
            files = {"image": (path.name, file, mime)}
            response = self._http.post("/upload/image", files=files, data={"overwrite": "true"})
        response.raise_for_status()
        name: str = response.json()["name"]
        return name

    def submit(self, workflow: Workflow) -> str:
        response = self._http.post("/prompt", json={"prompt": workflow})
        if response.status_code == httpx.codes.BAD_REQUEST:
            problem = response.json().get("error", {}).get("message", "unknown reason")
            raise ComputeError(f"ComfyUI refused the workflow: {problem}.")
        response.raise_for_status()
        handle: str = response.json()["prompt_id"]
        return handle

    def poll(self, handle: str) -> TaskStatus:
        response = self._http.get(f"/api/jobs/{handle}")
        if response.status_code == httpx.codes.NOT_FOUND:
            return TaskStatus(TaskState.FAILED, error="ComfyUI restarted and lost the task.")
        response.raise_for_status()
        job = response.json()
        state = _STATES[job["status"]]
        error = job.get("execution_error") or {}
        started, ended = job.get("execution_start_time"), job.get("execution_end_time")
        return TaskStatus(
            state=state,
            progress=1.0 if state is TaskState.DONE else 0.0,
            error=error.get("exception_message", "").strip() or None,
            compute_seconds=(ended - started) / 1000 if started and ended else 0.0,
        )

    def download(self, handle: str, destination: Path) -> None:
        response = self._http.get(f"/api/jobs/{handle}")
        response.raise_for_status()
        job = response.json()
        output = job.get("preview_output") or _find_saved_output(job)
        if not output:
            raise ComputeError("ComfyUI finished the task without saving an output file.")
        query = {key: output[key] for key in ("filename", "subfolder", "type") if key in output}
        with self._http.stream("GET", "/view", params=query) as stream:
            stream.raise_for_status()
            with destination.open("wb") as file:
                for chunk in stream.iter_bytes(_CHUNK_BYTES):
                    file.write(chunk)

    def cancel(self, handle: str) -> None:
        self._http.post(f"/api/jobs/{handle}/cancel").raise_for_status()

    def close(self) -> None:
        self._http.close()


@dataclass(frozen=True, slots=True)
class SetupStatus:
    state: str
    message: str


class Watchdog:
    def __init__(self, base_url: str) -> None:
        self._http = httpx.Client(base_url=base_url, timeout=15)

    def renew(self, seconds: float) -> None:
        self._http.post("/lease", json={"seconds": seconds}).raise_for_status()

    def tighten_limit(self, seconds: float) -> None:
        self._http.post("/limit", json={"seconds": seconds}).raise_for_status()

    def setup(self) -> SetupStatus | None:
        response = self._http.get("/status")
        response.raise_for_status()
        content = response.json()["setup"]
        return SetupStatus(**content) if content else None

    def close(self) -> None:
        self._http.close()


def _find_saved_output(job: dict[str, object]) -> dict[str, str] | None:
    """Fallback lookup if a ComfyUI job omits preview_output (e.g. custom 3D outputs)."""
    outputs = job.get("outputs")
    if not isinstance(outputs, dict):
        return None
    for node_out in outputs.values():
        if not isinstance(node_out, dict):
            continue
        for entries in node_out.values():
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if isinstance(entry, dict) and isinstance(entry.get("filename"), str):
                    return {str(k): str(v) for k, v in entry.items()}
    return None
