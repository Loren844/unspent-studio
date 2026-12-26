"""Creates runtimes through the public Colab API.

The `colab` tool still asks for GPUs in an older way, which often fails and never says why. The API
names each runtime before it exists, so a request that breaks midway can always be cleaned up.
"""

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from typing import Any

import requests
from colab_cli.auth import LEGACY_TOKEN_PATH, _get_token_from_keyring
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from studio_core.compute.base import ComputeError, Gpu, GpuUnavailableError
from studio_core.store import write_atomic

CONSOLE_URL = "https://console.cloud.google.com/flows/enableapi?apiid=colaboratory.googleapis.com"
_BASE_URL = "https://colaboratory.googleapis.com/v1beta"
_ENABLE_URL = (
    "https://serviceusage.googleapis.com/v1/projects/{project}/services/"
    "colaboratory.googleapis.com:enable"
)
_PROJECTS_URL = "https://cloudresourcemanager.googleapis.com/v1/projects"
_ENABLE_CHECKS = 20
_ENABLE_CHECK_SECONDS = 3
_REQUEST_SECONDS = 60
_CREATE_SECONDS = 240
_POLL_SECONDS = 2


class RequestRefusedError(ComputeError):
    """The API rejected a request, so it had no effect."""


class NotFoundError(RequestRefusedError):
    """The API does not know this runtime or operation."""


class RuntimeApi:
    """`project` is the Google Cloud project whose quota the requests count against."""

    def __init__(
        self,
        project: str,
        session: Callable[[], requests.Session] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._project = project
        self._open_session = session or _open_session
        self._session: requests.Session | None = None
        self._sleep = sleep

    def enable(self) -> None:
        """Turn the API on in the project, then wait until it answers."""
        response = self._request("POST", _ENABLE_URL.format(project=self._project), json={})
        if not response.ok:
            raise ComputeError(
                f"Google did not let the studio enable the Colab API in '{self._project}'.",
                hint=f"Enable it yourself at {CONSOLE_URL}, then run this command again.",
            )
        for _ in range(_ENABLE_CHECKS):
            if self._request("GET", "subscription").ok:
                return
            self._sleep(_ENABLE_CHECK_SECONDS)
        raise ComputeError(
            "The Colab API is enabled but does not answer yet.",
            hint="This can take a few minutes. Run this command again.",
        )

    def request(self, name: str, gpu: Gpu) -> str:
        """Ask for a runtime. Returns the operation to wait for."""
        operation = self._send(
            "POST",
            "runtimes",
            params={"runtimeId": name, "requestId": str(uuid.uuid4())},
            json={
                "runtimeSpec": {
                    "variant": "VARIANT_GPU",
                    "accelerator": gpu.value,
                    "shape": "SHAPE_STANDARD",
                }
            },
        )
        return str(operation["name"])

    def wait(self, operation: str, gpu: Gpu) -> str:
        """Return the address of the new runtime. Raises GpuUnavailableError when there is none."""
        result = self.finish(operation, _CREATE_SECONDS)
        if "error" in result:
            raise _failure(result["error"], gpu)
        try:
            return str(result["response"]["connectionInfo"]["url"])
        except KeyError as error:
            raise ComputeError("Colab created a VM without giving its address.") from error

    def finish(self, operation: str, seconds: float) -> dict[str, Any]:
        """Wait for the outcome of an operation, whatever it is."""
        deadline = time.monotonic() + seconds
        while not (result := self._send("GET", operation)).get("done"):
            if time.monotonic() > deadline:
                raise ComputeError("Colab took too long to create the VM.")
            self._sleep(_POLL_SECONDS)
        return result

    def delete(self, name: str) -> bool:
        """Delete a runtime. False when there was none."""
        if self._request("GET", f"runtimes/{name}").status_code == HTTPStatus.NOT_FOUND:
            return False
        self._send("DELETE", f"runtimes/{name}", params={"allowMissing": "true"})
        return True

    def _send(self, method: str, path: str, **options: Any) -> dict[str, Any]:
        response = self._request(method, path, **options)
        if response.ok:
            try:
                content: dict[str, Any] = response.json()
            except ValueError as error:
                raise ComputeError("The Colab API returned something unexpected.") from error
            return content
        if response.status_code == HTTPStatus.FORBIDDEN:
            raise RequestRefusedError(
                f"The Colab API refused the project '{self._project}'.",
                hint=f"Run `unspent connect {self._project}`, or enable it at {CONSOLE_URL}.",
            )
        if response.status_code == HTTPStatus.TOO_MANY_REQUESTS:
            raise RequestRefusedError("Too many requests to the Colab API.", hint="Wait a while.")
        if response.status_code == HTTPStatus.NOT_FOUND:
            raise NotFoundError("The Colab API does not know this request.")
        message = f"The Colab API answered with an error {response.status_code}."
        if response.status_code < HTTPStatus.INTERNAL_SERVER_ERROR:
            raise RequestRefusedError(message)
        raise ComputeError(message)

    def _request(self, method: str, path: str, **options: Any) -> requests.Response:
        try:
            if self._session is None:
                self._session = self._open_session()
            return self._session.request(
                method,
                path if path.startswith("https:") else f"{_BASE_URL}/{path}",
                headers={"X-Goog-User-Project": self._project},
                timeout=_REQUEST_SECONDS,
                **options,
            )
        except (requests.RequestException, GoogleAuthError) as error:
            raise ComputeError("Could not reach the Colab API.") from error


@dataclass(frozen=True, slots=True)
class CloudProject:
    id: str
    name: str


def list_projects() -> list[CloudProject]:
    """The Google Cloud projects of the signed-in account."""
    session, found = _open_session(), []
    query = {"filter": "lifecycleState:ACTIVE"}
    try:
        while True:
            response = session.get(_PROJECTS_URL, params=query, timeout=_REQUEST_SECONDS)
            response.raise_for_status()
            page = response.json()
            found += page.get("projects", [])
            if not page.get("nextPageToken"):
                break
            query["pageToken"] = page["nextPageToken"]
    except (requests.RequestException, GoogleAuthError) as error:
        raise ComputeError(
            "Could not list your Google Cloud projects.",
            hint="Pass the id of one instead: `unspent connect PROJECT_ID`.",
        ) from error
    return [CloudProject(item["projectId"], item.get("name", item["projectId"])) for item in found]


def _open_session() -> requests.Session:
    return AuthorizedSession(load_credentials())  # type: ignore[no-untyped-call]


def load_credentials() -> Credentials:
    """Use the sign-in of the `colab` tool.

    Its own function for this asks for a code on standard input when the network is down. That would
    block a cleanup, and corrupt the MCP connection, which uses standard input.
    """
    try:
        token = _get_token_from_keyring()
    except Exception:  # Each keyring backend fails in its own way.
        token = None
    file = Path(LEGACY_TOKEN_PATH)
    try:
        content = json.loads(token or file.read_text())
        return Credentials.from_authorized_user_info(content)  # type: ignore[no-any-return, no-untyped-call]
    except (OSError, ValueError) as error:
        raise ComputeError(
            "No Google account is connected to Colab.",
            hint="Run `uv run unspent connect` in a terminal and follow the sign-in link.",
        ) from error


def _failure(error: dict[str, Any], gpu: Gpu) -> ComputeError:
    reasons = [detail["reason"] for detail in error.get("details", []) if "reason" in detail]
    if "NO_RUNTIMES" in reasons:
        return GpuUnavailableError(
            f"Colab has no {gpu} for this account right now.",
            hint="Nothing was spent. Try again later, not in a loop.",
        )
    # Anything else may concern the account, and another GPU would not solve it.
    reason = ", ".join(reasons) or error.get("message", "no reason given")
    return ComputeError(f"Colab could not create the VM: {reason}.")


def load_api(state_folder: Path) -> RuntimeApi | None:
    """The API, once the user chose a project with `unspent connect`."""
    path = _project_file(state_folder)
    return RuntimeApi(path.read_text().strip()) if path.is_file() else None


def save_project(state_folder: Path, project: str) -> None:
    write_atomic(_project_file(state_folder), project.encode())


def _project_file(state_folder: Path) -> Path:
    return state_folder / "colab-project"
