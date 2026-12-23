"""Qwen3-TTS voice cloning, on this machine only.

Qwen3-TTS pins its own versions of PyTorch and Transformers. It runs in a separate process with
its own environment, so people who never clone a voice never download two gigabytes of libraries.
"""

import json
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import IO

from studio_core.errors import MissingToolError, StudioError
from studio_core.media import ffmpeg
from studio_core.schema import Language, VoiceConfig

from studio_voice.library import VoiceLibrary

WORKER = Path(__file__).with_name("clone_worker.py")
LANGUAGES = {
    Language.ENGLISH: "English",
    Language.SPANISH: "Spanish",
    Language.FRENCH: "French",
    Language.ITALIAN: "Italian",
    Language.PORTUGUESE: "Portuguese",
}


class CloneEngine:
    def __init__(self, library: VoiceLibrary) -> None:
        self._library = library
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def synthesize(self, text: str, language: Language, voice: VoiceConfig, output: Path) -> None:
        if language not in LANGUAGES:
            raise StudioError(
                f"Qwen3-TTS does not speak '{language.value}'.", hint="Use a Kokoro voice."
            )
        profile = self._library.get(voice.voice)
        with tempfile.TemporaryDirectory(prefix="studio-") as work:
            raw = Path(work) / "raw.wav"
            self._ask(
                {
                    "text": text,
                    "language": LANGUAGES[language],
                    "sample": str(self._library.sample(profile.id)),
                    "transcript": profile.transcript,
                    "output": str(raw),
                }
            )
            ffmpeg(["-i", str(raw), "-af", f"atempo={voice.speed}", str(output)])

    def _ask(self, request: dict[str, str]) -> None:
        with self._lock:
            process = self._running_process()
            stdin, stdout = _pipes(process)
            try:
                stdin.write(json.dumps(request) + "\n")
                stdin.flush()
                reply = stdout.readline()
            except BrokenPipeError:
                reply = ""
            if not reply:
                self._process = None
                raise StudioError(
                    "The voice cloning process stopped unexpectedly.",
                    hint="It needs about 4 GB of free memory. Close other programs and try again.",
                )
        error = json.loads(reply).get("error")
        if error:
            raise StudioError(f"Voice cloning failed: {error}")

    def _running_process(self) -> subprocess.Popen[str]:
        if self._process is not None and self._process.poll() is None:
            return self._process
        if shutil.which("uv") is None:
            raise MissingToolError("Voice cloning needs uv.", hint="See https://docs.astral.sh/uv/")
        self._process = subprocess.Popen(
            ["uv", "run", "--quiet", "--no-project", "--script", str(WORKER)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        return self._process

    def close(self) -> None:
        with self._lock:
            if self._process is not None:
                self._process.terminate()
                self._process.wait(timeout=10)
                self._process = None


def _pipes(process: subprocess.Popen[str]) -> tuple[IO[str], IO[str]]:
    if process.stdin is None or process.stdout is None:
        raise RuntimeError("the worker process was started without pipes")
    return process.stdin, process.stdout
