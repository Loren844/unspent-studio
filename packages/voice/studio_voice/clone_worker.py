# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["qwen-tts==0.1.1", "torch", "torchaudio"]
#
# [tool.uv.sources]
# torch = { index = "pytorch-cpu" }
# torchaudio = { index = "pytorch-cpu" }
#
# [[tool.uv.index]]
# name = "pytorch-cpu"
# url = "https://download.pytorch.org/whl/cpu"
# explicit = true
# ///
"""Reads one JSON request per line on stdin and answers with one JSON line on stdout."""

import contextlib
import functools
import json
import sys

import soundfile
import torch
from qwen_tts import Qwen3TTSModel

MODEL = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"


@functools.cache
def load_model() -> Qwen3TTSModel:
    return Qwen3TTSModel.from_pretrained(MODEL, device_map="cpu", dtype=torch.bfloat16)


@functools.cache
def voice_prompt(sample: str, transcript: str) -> object:
    return load_model().create_voice_clone_prompt(ref_audio=sample, ref_text=transcript)


def speak(request: dict[str, str]) -> None:
    waveforms, rate = load_model().generate_voice_clone(
        text=request["text"],
        language=request["language"],
        voice_clone_prompt=voice_prompt(request["sample"], request["transcript"]),
    )
    soundfile.write(request["output"], waveforms[0], rate, subtype="PCM_16")


def main() -> None:
    replies = sys.stdout
    for line in sys.stdin:
        reply: dict[str, str] = {}
        try:
            # The library prints progress on stdout, which is reserved for replies.
            with contextlib.redirect_stdout(sys.stderr):
                speak(json.loads(line))
        except Exception as error:
            reply = {"error": str(error)}
        replies.write(json.dumps(reply) + "\n")
        replies.flush()


if __name__ == "__main__":
    main()
