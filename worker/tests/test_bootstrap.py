"""The VM setup survives a download that breaks off."""

import importlib.util
import io
import json
import subprocess
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "bootstrap", Path(__file__).parents[1] / "bootstrap.py"
)
assert _SPEC is not None
assert _SPEC.loader is not None
bootstrap = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(bootstrap)


@pytest.fixture
def vm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    monkeypatch.setattr(bootstrap, "COMFY", tmp_path / "ComfyUI")
    monkeypatch.setattr(bootstrap, "RETRY_SECONDS", 0)
    return tmp_path


def flaky_run(monkeypatch: pytest.MonkeyPatch, *, failures: int) -> list[str]:
    calls: list[str] = []

    def run(*command: object, environment: dict[str, str] | None = None) -> None:
        calls.append("hf")
        if len(calls) <= failures:
            raise subprocess.CalledProcessError(1, "hf")
        staging = Path(str(command[command.index("--local-dir") + 1]))
        target = staging / "split_files/vae/tiny.safetensors"
        target.parent.mkdir(parents=True)
        target.write_bytes(b"weights")

    monkeypatch.setattr(bootstrap, "run", run)
    return calls


def test_a_broken_download_is_tried_again(vm: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = flaky_run(monkeypatch, failures=2)

    bootstrap.download("org/model", "abc", "split_files/vae/tiny.safetensors", {})

    assert len(calls) == 3
    assert (vm / "ComfyUI/models/vae/tiny.safetensors").read_bytes() == b"weights"


def test_a_file_can_be_sent_to_another_folder(vm: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    flaky_run(monkeypatch, failures=0)

    bootstrap.download("org/model", "abc", "split_files/vae/tiny.safetensors", {}, "loras")

    assert (vm / "ComfyUI/models/loras/tiny.safetensors").is_file()


def test_a_download_that_never_works_names_the_file(
    vm: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = flaky_run(monkeypatch, failures=99)

    with pytest.raises(RuntimeError, match=r"tiny\.safetensors could not be downloaded"):
        bootstrap.download("org/model", "abc", "split_files/vae/tiny.safetensors", {})

    assert len(calls) == bootstrap.DOWNLOAD_ATTEMPTS


def test_any_failure_is_reported_at_once(vm: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(names: list[str], token: str) -> None:
        raise KeyError(names[0])

    monkeypatch.setattr(bootstrap, "STATUS", vm / "status.json")
    monkeypatch.setattr(bootstrap, "run", lambda *_, **__: None)
    monkeypatch.setattr(bootstrap, "download_models", fail)
    monkeypatch.setattr("sys.argv", ["bootstrap.py", "unknown-model"])
    monkeypatch.setattr("sys.stdin", io.StringIO("\n"))
    with pytest.raises(KeyError):
        bootstrap.main()
    status = json.loads((vm / "status.json").read_text())
    assert status == {"state": "failed", "message": "KeyError('unknown-model')"}
