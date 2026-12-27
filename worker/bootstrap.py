"""Prepares a fresh Colab VM: ComfyUI, its dependencies and the requested models.

Runs detached from SSH, so a dropped connection does not interrupt it. Progress goes to a status
file that the watchdog serves to the studio. Only the standard library is used.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path("/content/studio")
COMFY = ROOT / "ComfyUI"
PYTHON = ROOT / "venv" / "bin" / "python"
STATUS = ROOT / "status.json"
COMFY_TAG = "v0.49.0"
COMFY_PORT = 8188
PARALLEL_DOWNLOADS = 4
DOWNLOAD_ATTEMPTS = 4
RETRY_SECONDS = 5
SPARE_DISK_BYTES = 15 * 10**9
SERVER_START_SECONDS = 180


def report(state: str, message: str) -> None:
    temporary = STATUS.with_suffix(".tmp")
    temporary.write_text(json.dumps({"state": state, "message": message}))
    temporary.replace(STATUS)


def run(*command: object, environment: dict[str, str] | None = None) -> None:
    subprocess.run([str(part) for part in command], check=True, env=environment)


def install_comfyui() -> None:
    if not (COMFY / "main.py").exists():
        repository = "https://github.com/Comfy-Org/ComfyUI"
        run("git", "clone", "--quiet", "--depth", 1, "--branch", COMFY_TAG, repository, COMFY)
    run("uv", "venv", "--quiet", "--allow-existing", "--python", "3.12", ROOT / "venv")
    requirements: list[object] = [
        "torch",
        "torchvision",
        "torchaudio",
        "-r",
        COMFY / "requirements.txt",
    ]
    run("uv", "pip", "install", "--python", PYTHON, "--torch-backend", "auto", *requirements)


def download(
    repo: str, revision: str, name: str, environment: dict[str, str], folder: str = ""
) -> None:
    """Fetch one file into a ComfyUI folder, by default the one named after its parent."""
    target = COMFY / "models" / (folder or Path(name).parent.name) / Path(name).name
    if target.exists():
        return
    staging = ROOT / "downloads" / repo.replace("/", "--")
    hf = ["uvx", "--quiet", "--from", "huggingface_hub[hf_xet]", "hf", "download"]
    command = [*hf, repo, name, "--revision", revision, "--local-dir", staging]
    for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
        try:
            run(*command, environment=environment)
            break
        except subprocess.CalledProcessError:
            if attempt == DOWNLOAD_ATTEMPTS:
                raise RuntimeError(
                    f"{Path(name).name} could not be downloaded from Hugging Face "
                    f"after {DOWNLOAD_ATTEMPTS} attempts"
                ) from None
            print(f"Download of {name} failed, trying again", flush=True)
            time.sleep(RETRY_SECONDS)
    target.parent.mkdir(parents=True, exist_ok=True)
    (staging / name).replace(target)


def download_models(names: list[str], token: str) -> None:
    catalogue = json.loads((ROOT / "models.json").read_text())
    sources = [source for name in names for source in catalogue[name]]
    needed = sum(size for source in sources for size in source["files"].values())
    free = shutil.disk_usage(ROOT).free
    if free < needed + SPARE_DISK_BYTES:
        raise RuntimeError(f"{needed / 1e9:.0f} GB of models do not fit in {free / 1e9:.0f} GB")
    environment = {**os.environ, "HF_XET_HIGH_PERFORMANCE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"}
    if token:
        environment["HF_TOKEN"] = token
    started = time.monotonic()
    with ThreadPoolExecutor(PARALLEL_DOWNLOADS) as pool:
        jobs = [
            pool.submit(
                download,
                source["repo"],
                source["revision"],
                name,
                environment,
                source.get("folder", ""),
            )
            for source in sources
            for name in source["files"]
        ]
        for job in jobs:
            job.result()
    seconds = time.monotonic() - started
    print(f"Downloaded {needed / 1e9:.1f} GB in {seconds:.0f} s", flush=True)


def start_comfyui() -> None:
    options = [
        *("--listen", "127.0.0.1", "--port", str(COMFY_PORT), "--disable-auto-launch"),
        *("--disable-metadata", "--disable-all-custom-nodes", "--disable-partner-nodes"),
        *("--preview-method", "none"),
    ]
    with (ROOT / "comfyui.log").open("ab") as log:
        server = subprocess.Popen(
            [str(PYTHON), "main.py", *options],
            cwd=COMFY,
            stdout=log,
            stderr=log,
            start_new_session=True,
        )
    deadline = time.monotonic() + SERVER_START_SECONDS
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError("ComfyUI stopped while starting")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{COMFY_PORT}/system_stats", timeout=5).read()
        except (urllib.error.URLError, OSError):
            time.sleep(1)
        else:
            return
    raise RuntimeError("ComfyUI did not start in time")


def main() -> None:
    models = sys.argv[1:]
    # The Hugging Face token arrives on stdin so that it never shows in a process list.
    token = sys.stdin.readline().strip()
    try:
        report("running", "Installing ComfyUI")
        if shutil.which("uv") is None:
            run(sys.executable, "-m", "pip", "install", "--quiet", "uv")
        install_comfyui()
        report("running", f"Downloading {', '.join(models)}")
        download_models(models, token)
        report("running", "Starting ComfyUI")
        start_comfyui()
        report("ready", "Ready")
    except Exception as error:
        # Whatever it is: without this, the studio would pay for a VM that does nothing for the
        # 30 minutes it gives the setup.
        is_expected = isinstance(error, (subprocess.CalledProcessError, RuntimeError, OSError))
        report("failed", str(error) if is_expected else repr(error))
        raise


if __name__ == "__main__":
    main()
