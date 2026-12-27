<div align="center">

# Unspent Studio

**Google AI Pro comes with 200 Colab compute units every month. Turn yours into videos.**

[![CI](https://github.com/upoulin/unspent-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/upoulin/unspent-studio/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

<a href="examples/README.md"><img src="docs/media/shorts.webp" width="100%" alt="Four shorts made with the studio: a stone giant waking up, a descent into the deep sea, an anime train at night and a lighthouse in a storm"></a>

<sub>Made with this studio, all prompts included: <a href="examples/README.md">examples</a>.</sub>

</div>

Give it a topic. The chatbot you already use writes the script, with no API key. The studio records the voice, renders pictures and clips on a temporary Colab GPU, and edits a 1080x1920 short with word-by-word captions. You approve every picture and every cost.

## Quick start

```bash
git clone https://github.com/upoulin/unspent-studio.git
cd unspent-studio
./start.sh
```

That is all. The first start installs what is missing, asks you to sign in to Google, and opens the studio in your browser. Once connected, it opens right away.

- **Just looking?** Answer no to the sign-in. The whole studio works in the browser, with placeholder pictures and nothing to pay.
- **For real videos,** you need a paid Google plan with Colab compute units, such as [Google AI Pro](https://support.google.com/googleone/answer/14534406). The free tier is not supported.
- **Systems:** tested on Linux and macOS. Windows through [WSL2](https://learn.microsoft.com/windows/wsl/install) should work but has not been tested yet.

![The storyboard editor, with a keyframe waiting for approval](docs/media/storyboard.jpg)

## From a topic to a script

**With any chatbot.** The studio prepares a request for your topic. Send it to Gemini, ChatGPT or Claude, paste the answer back, and the storyboard is filled. You can change every line.

**With Claude Code, which then does the rest.** Open this folder in it, accept the `unspent-studio` server it finds, and ask:

> Make a 30 second video about why tide pools are worth a second look.

It writes the script and tells you what the video will cost. Say yes once, and the rest happens in the background, up to the MP4. You can close the assistant meanwhile. [It also works on a server](docs/mcp.md#on-a-server). To choose the pictures yourself before the clips are paid for, just ask. Connect Google with `./start.sh` first, or [try it with placeholder pictures](docs/mcp.md). For Codex, Cursor, VS Code and [other MCP clients](docs/mcp.md), choose **Connect an AI** at the top of the studio. The terminal works as well: `uv run unspent --help`.

## What it costs

| | Clips on an L4 | Clips on an A100 |
|---|---|---|
| A 30-second short | 1.1 to 1.6 units | 3.0 to 3.6 units |
| **200 units, a month of Google AI Pro** | **125 to 180 shorts** (62 to 90 min) | **55 to 65 shorts** (28 to 33 min) |

Google AI Plus, the cheaper plan, comes with 50 units: enough for 30 to 45 of these shorts on an L4. The studio has not been tested with that plan yet.

These are estimates, computed from [speeds measured on real sessions](docs/colab.md#cost), for shorts where you keep every first take. Very short videos cost more per second: one of 12 seconds took 0.58 units and 15 minutes on an L4.

Clips use an A100 unless you choose the L4. They are sharper, but Colab often has no A100, and the studio then falls back to an L4. The home page shows how much video your balance covers, and you see an estimate before each step.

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
- Real renders were done with Qwen-Image, FLUX.2 klein, Wan 2.2 and Kokoro. LTX-2.5 and voice cloning are covered by automated tests only.
- Six languages: English, Spanish, French, Hindi, Italian and Portuguese.
- It does not publish videos for you.

## Models

Qwen-Image 2512 or FLUX.2 klein 4B for pictures, [depending on the look](docs/colab.md#picture-models), Wan 2.2 or LTX-2.5 for clips, Kokoro for voices, Qwen3-TTS for cloning your own voice locally. They are open-weight models with their own terms: read [the license notes](docs/licenses.md), especially for LTX-2.5.

## Documentation

[Architecture](docs/architecture.md) · [Project format](docs/project-format.md) · [Colab setup](docs/colab.md) · [MCP](docs/mcp.md) · [Troubleshooting](docs/troubleshooting.md) · [Contributing](CONTRIBUTING.md)

MIT license. Not affiliated with Google. Built by [@upoulin](https://github.com/upoulin).
