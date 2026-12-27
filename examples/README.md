# Examples

![Four shorts made with Unspent Studio](../docs/media/shorts.webp)

Made with this studio: open models on Colab, a local voice, no editing by hand. The published videos are reduced to 720x1280 to keep the repository small; the studio exports 1080x1920.

| Video | Look | Length | Models & GPU | Prompts |
|---|---|---|---|---|
| [The Sleeping Giant](the-sleeping-giant/the-sleeping-giant.mp4) | Cinematic | 17.3 s | Qwen-Image (L4), Wan 2.2 (A100) | [project.json](the-sleeping-giant/project.json) |
| [The Night Shift](the-night-shift/the-night-shift.mp4) | Cinematic | 20.0 s | FLUX.2 klein (L4), Wan 2.2 (A100) | [project.json](the-night-shift/project.json) |
| [The Way Down](the-way-down/the-way-down.mp4) | Cinematic | 23.1 s | FLUX.2 klein (L4), Wan 2.2 (L4) | [project.json](the-way-down/project.json) |
| [The Last Lighthouse](the-last-lighthouse/the-last-lighthouse.mp4) | Cinematic | 30.8 s | FLUX.2 klein (L4), Wan 2.2 (A100 + L4) | [project.json](the-last-lighthouse/project.json) |
| [The Midnight Train](the-midnight-train/the-midnight-train.mp4) | Anime | 17.6 s | FLUX.2 klein (L4), Wan 2.2 (L4) | [project.json](the-midnight-train/project.json) |
| [Morning on Mars](morning-on-mars/morning-on-mars.mp4) | Immersive POV | 14.9 s | FLUX.2 klein (L4), Wan 2.2 (L4) | [project.json](morning-on-mars/project.json) |
| [Tenth Floor](tenth-floor/tenth-floor.mp4) | Horror | 17.2 s | FLUX.2 klein (L4), Wan 2.2 (L4) | [project.json](tenth-floor/project.json) |

Each `project.json` holds every prompt, seed and the compute time behind each file.

## Real costs and takes

- **The Sleeping Giant** used 2.04 units for its final version (0.27 for Qwen-Image pictures on an L4, 1.77 for clips on an A100), after trials on other models that are not counted. The giant was meant to sleep through the second scene, but opened his eyes — the clip was too good to throw away, so the line was rewritten around it.
- **The Way Down** used 1.1 units on an L4, with two pictures made again.
- **The Night Shift** was made twice and used 5.4 units in all: 1.6 for the pictures and clips you see, the rest for first versions, discarded takes and machine start-up. In the first version the chocolate came out of the foot of a crane.

## Start from one

```bash
mkdir -p projects
cp -r examples/the-midnight-train projects/
uv run unspent show the-midnight-train
```

The generated files are not in the repository, so every scene starts as pending. Change what you like, then record the voice and render.

Some scenes took more than one try: a passer-by appeared in front of the empty train, the first fox had a human body, and the man in the old photograph started to move. That is what the review step is for.
