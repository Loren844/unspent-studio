"""Google sign-in, shared with the `colab` tool."""

import json
import os
from importlib import resources
from pathlib import Path

from colab_cli.auth import LEGACY_TOKEN_PATH, _run_remote_flow, _save_token_to_keyring
from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from oauthlib.oauth2 import OAuth2Error
from requests import RequestException
from studio_core.compute.base import ComputeError

from studio_colab.api import load_credentials

_NEEDED = ("cloud-platform", "colaboratory")


def is_signed_in() -> bool:
    """False when there is no sign-in, or when Google does not accept it any longer."""
    try:
        credentials = load_credentials()
    except ComputeError:
        return False
    try:
        credentials.refresh(Request())  # type: ignore[no-untyped-call]
    except RefreshError:
        return False
    except GoogleAuthError as error:
        raise ComputeError("Could not reach Google.", hint="Check your connection.") from error
    return _allows_colab(credentials)


def _allows_colab(credentials: Credentials) -> bool:
    if credentials.scopes is None:
        return True  # Unknown: the first request will tell.
    granted = {scope.rsplit("/", 1)[-1] for scope in credentials.scopes}
    return granted.issuperset(_NEEDED)


def sign_in() -> bool:
    """Show a link and ask for the code it gives. False when no keyring could keep the result.

    The tool then asks for a new code at every command. The studio instead leaves the token where
    older versions of the tool kept it, which the current one still reads.
    """
    client = json.loads(resources.files("colab_cli").joinpath("oauth_config.json").read_text())
    try:
        credentials = _run_remote_flow(client)
    except RequestException as error:
        raise ComputeError("Could not reach Google.", hint="Check your connection.") from error
    except (OAuth2Error, GoogleAuthError, EOFError, ValueError) as error:
        raise ComputeError(
            "Google did not accept the sign-in.", hint="Start again, and copy the whole code."
        ) from error
    if not _allows_colab(credentials):
        raise ComputeError(
            "The sign-in does not include Colab and Google Cloud.",
            hint="Start again, and tick every permission on Google's page.",
        )
    token = credentials.to_json()
    try:
        _save_token_to_keyring(token)
    except Exception:  # Each keyring backend fails in its own way.
        _save_to_file(token)
        return False
    return True


def _save_to_file(token: str) -> None:
    path = Path(LEGACY_TOKEN_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    # Private from the start: a later chmod would leave a moment when others can read it.
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(token)
