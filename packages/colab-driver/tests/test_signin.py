import json
import stat
from pathlib import Path

import pytest
import requests
from google.auth.exceptions import RefreshError, TransportError
from google.oauth2.credentials import Credentials
from studio_colab import api, signin
from studio_core.compute.base import ComputeError

TOKEN = {"token": "a", "refresh_token": "r", "client_id": "i", "client_secret": "s"}


@pytest.fixture
def token_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A system without a keyring, where nobody is signed in."""
    path = tmp_path / "colab-cli" / "token.json"

    def no_keyring(*_: object) -> None:
        raise RuntimeError("No keyring")

    monkeypatch.setattr(signin, "LEGACY_TOKEN_PATH", str(path))
    monkeypatch.setattr(api, "LEGACY_TOKEN_PATH", str(path))
    monkeypatch.setattr(signin, "_save_token_to_keyring", no_keyring)
    monkeypatch.setattr(api, "_get_token_from_keyring", no_keyring)
    return path


def test_a_sign_in_survives_without_a_keyring(
    token_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    credentials = Credentials.from_authorized_user_info(TOKEN)
    monkeypatch.setattr(Credentials, "refresh", lambda *_: None)
    monkeypatch.setattr(signin, "_run_remote_flow", lambda _: credentials)
    assert not signin.is_signed_in()
    assert signin.sign_in() is False
    assert signin.is_signed_in()
    assert json.loads(token_file.read_text())["refresh_token"] == "r"
    assert stat.S_IMODE(token_file.stat().st_mode) == 0o600


def test_an_empty_code_is_explained(token_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _: "")
    with pytest.raises(ComputeError, match="did not accept"):
        signin.sign_in()
    assert not token_file.exists()


def test_a_wrong_code_is_explained(token_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_: object) -> Credentials:
        raise signin.OAuth2Error(description="invalid_grant")

    monkeypatch.setattr(signin, "_run_remote_flow", refuse)
    with pytest.raises(ComputeError, match="did not accept"):
        signin.sign_in()
    assert not token_file.exists()


def test_a_revoked_sign_in_is_asked_again(
    token_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token_file.parent.mkdir()
    token_file.write_text(json.dumps(TOKEN))
    failure: Exception = RefreshError("revoked")

    def refresh(*_: object) -> None:
        raise failure

    monkeypatch.setattr(Credentials, "refresh", refresh)
    assert not signin.is_signed_in()
    # Being offline says nothing about the sign-in, so it must not be thrown away.
    failure = TransportError("offline")
    with pytest.raises(ComputeError, match="Could not reach Google"):
        signin.is_signed_in()


def test_a_sign_in_without_every_permission_is_refused(
    token_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    partial = Credentials.from_authorized_user_info(TOKEN, scopes=["openid"])
    monkeypatch.setattr(signin, "_run_remote_flow", lambda _: partial)
    with pytest.raises(ComputeError, match="does not include Colab"):
        signin.sign_in()
    assert not token_file.exists()


def test_every_page_of_projects_is_listed(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = {
        None: {"projects": [{"projectId": "a", "name": "First"}], "nextPageToken": "next"},
        "next": {"projects": [{"projectId": "b"}]},
    }

    class Session:
        def get(self, _: str, *, params: dict[str, str], timeout: float) -> requests.Response:
            response = requests.Response()
            response.status_code = 200
            response._content = json.dumps(pages[params.get("pageToken")]).encode()
            return response

    monkeypatch.setattr(api, "_open_session", Session)
    assert api.list_projects() == [api.CloudProject("a", "First"), api.CloudProject("b", "b")]
