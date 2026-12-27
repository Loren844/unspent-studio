# Model and component licenses

The code of this repository is MIT. It contains no model weights: they are downloaded from their publishers and keep their own licenses.

| Component | Used for | License |
|---|---|---|
| [FLUX.2 klein 4B](https://huggingface.co/black-forest-labs/FLUX.2-klein-4B) | Keyframes | Apache-2.0 |
| [Qwen-Image 2512](https://huggingface.co/Qwen/Qwen-Image-2512) and [4-step LoRA](https://huggingface.co/lightx2v/Qwen-Image-2512-Lightning) | Keyframes | Apache-2.0 |
| [Wan 2.2 I2V 14B](https://huggingface.co/Comfy-Org/Wan-2.2) and [4-step LoRAs](https://huggingface.co/lightx2v/Wan2.2-Lightning) | Clips | Apache-2.0 |
| [LTX-2.5](https://huggingface.co/Lightricks/LTX-2.5) | Clips, optional | [LTX-2.x Community License](https://github.com/Lightricks/LTX-2/blob/main/LICENSE-2_x) |
| [RIFE 4.26](https://huggingface.co/Comfy-Org/Frame-Interpolation) | Smoother Wan clips | MIT and Apache-2.0 |
| [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) | Narration | Apache-2.0 |
| [Qwen3-TTS 0.6B](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base) | Cloned voices | Apache-2.0 |
| [faster-whisper base](https://huggingface.co/Systran/faster-whisper-base) | Caption timing | MIT |
| [ComfyUI](https://github.com/Comfy-Org/ComfyUI) | Runs the image and video models on the VM | GPL-3.0 |
| eSpeak NG, through kokoro-onnx | Pronunciation | GPL-3.0 |
| FFmpeg | Assembly | LGPL or GPL, depending on your build. The one `start.sh` downloads when needed is GPL-3.0 |
| Poppins | Captions | SIL Open Font License 1.1, bundled with its license |
| Archivo | Web interface | SIL Open Font License 1.1, bundled with its license |
| React, Next.js, Radix UI and others | Web interface | Mostly MIT, listed in [third-party-licenses.txt](../apps/web/out/third-party-licenses.txt) |

ComfyUI, FFmpeg and eSpeak NG are installed separately and are not redistributed here.

## LTX-2.5

This is not an open source license. In short, and not as legal advice:

- An entity with annual revenues of 10 million US dollars or more needs a paid license.
- Content you publish must be clearly labeled as machine-generated.
- Watermarks, provenance data and other disclosures must not be removed.
- Products that compete with the publisher's own need a separate license.

Read the full text before using it. The default model, Wan 2.2, has none of these conditions.

## Your videos

Every export carries the metadata comment "AI-generated video, made with Unspent Studio." Many platforms and laws also require a visible label. Applying it is up to you.

Only use music you have the rights to, and only clone your own voice or that of someone who explicitly agreed.
