# Unspent Studio

Turn the Colab compute units you already pay for into captioned vertical videos.

[![CI](https://github.com/upoulin/unspent-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/upoulin/unspent-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

If you subscribe to a Google AI plan and feel a small sting every time its compute units go to waste, this is for you. You write the scenes, or let your assistant write them from a topic. You get a 1080x1920 short with a voice-over and word-by-word captions. Pictures and clips are rendered on a temporary Colab GPU; everything else runs on your computer.

<a href="examples/README.md"><img src="docs/media/shorts.webp" width="100%" alt="Four shorts made with the studio: an anime train at night, a lighthouse keeper, a morning on Mars and a horror hallway"></a>

<sub>Made with this studio, all prompts included: [examples](examples/README.md).</sub>

## Try it without an account

The demo makes a complete video with placeholder pictures. It needs [uv](https://docs.astral.sh/uv/) and FFmpeg, and downloads about 290 MB of speech models the first time.

```bash
git clone https://github.com/upoulin/unspent-studio.git
cd unspent-studio
uv sync
uv run unspent demo
```

The project stays in `projects/`. Once you are connected to Colab, its placeholder scenes are pending again, ready to be rendered for real.

## Make a real one

You need a Colab balance with compute units, and a Google Cloud project, which costs nothing. The free tier of Colab is not supported. [Colab setup](docs/colab.md) explains both.

```bash
pnpm -C apps/web install && pnpm -C apps/web build   # once, needs Node.js 22+ and pnpm
uv run colab sessions                                # signs in to Google
uv run unspent connect YOUR_GOOGLE_CLOUD_PROJECT     # lets the studio get GPUs on its own
uv run unspent doctor                                # checks your setup
uv run unspent ui                                    # opens the studio
```

Prefer an assistant? [Connect Claude Code, Antigravity or any MCP client](docs/mcp.md) and ask for a video. Prefer a terminal? `uv run unspent --help` covers every step.

![The storyboard editor, with a keyframe waiting for approval](docs/media/storyboard.jpg)

## What it costs

On a Colab L4, a short of 17 seconds with four scenes takes **0.7 to 1 unit** and 16 to 20 minutes, if you keep every first take. Clips use an A100 unless you choose the L4: they are sharper, and that short then takes about 2 units. Colab often has no A100, so the studio falls back to an L4. You see an estimate before each step, and [the measurements](docs/colab.md#cost) are detailed.

## How it works

```mermaid
flowchart LR
  A[Topic] --> B[Storyboard] --> C[Voice-over] --> D[Keyframes]
  D --> E{You approve} --> F[Clips] --> G[Captioned MP4]
  D -. Colab GPU .- F
```

- **You approve twice**: the cost before anything is spent, and each picture before it becomes a clip.
- **Nothing is rendered twice.** Cut the connection at scene 6 and it resumes at scene 6. Change one prompt and only that scene is made again.
- **The GPU does not stay on.** The VM is stopped after each batch and the stop is checked. If your computer disappears, a watchdog on the VM releases it and enforces your unit limit.
- **Nothing is exposed.** The connection is a private SSH tunnel. There is no public URL, no account and no telemetry.

The details are in [the architecture](docs/architecture.md).

## Limits

- Colab does not guarantee GPUs. When no A100 is available, clips are rendered on an L4 at a lower resolution.
- Each session starts by downloading 16 to 40 GB of models on the VM, which takes part of the units. Rendering all scenes in one batch is cheaper.
- Developed and tested on Linux. macOS, and Windows through WSL2, should work but have not been tested.
- Real renders were done with FLUX.2 klein, Wan 2.2 and Kokoro. LTX-2.5 and voice cloning are covered by automated tests only.
- Six languages: English, Spanish, French, Hindi, Italian and Portuguese.
- It does not publish videos for you.

## Models

FLUX.2 klein 4B for pictures, Wan 2.2 or LTX-2.5 for clips, Kokoro for voices, Qwen3-TTS for cloning your own voice locally. They are open-weight models with their own terms: read [the license notes](docs/licenses.md), especially for LTX-2.5.

## Documentation

[Architecture](docs/architecture.md) · [Project format](docs/project-format.md) · [Colab setup](docs/colab.md) · [MCP](docs/mcp.md) · [Troubleshooting](docs/troubleshooting.md) · [Contributing](CONTRIBUTING.md)

MIT license. Not affiliated with Google. Built by [@upoulin](https://github.com/upoulin).
