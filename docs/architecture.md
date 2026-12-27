# Architecture

```mermaid
flowchart LR
  subgraph pc [Your computer]
    web[Web UI] --> api[FastAPI]
    cli[CLI] --> pipeline
    mcp[MCP server] --> pipeline
    api --> pipeline
    pipeline --> files[(project folder)]
    pipeline --> voice[Kokoro / Qwen3-TTS]
    pipeline --> ffmpeg[FFmpeg assembly]
  end
  subgraph vm [Temporary Colab VM]
    comfy[ComfyUI]
    dog[Watchdog]
  end
  pipeline -- private SSH tunnel --> comfy
  pipeline -- lease --> dog
```

| Folder | Role |
|---|---|
| `packages/core` | Project format, state rules, storage, compute provider contract, simulated provider |
| `packages/pipeline` | The use cases: jobs, cost approval, render batches, resume |
| `packages/voice` | Narration with Kokoro, local voice cloning with Qwen3-TTS |
| `packages/assembler` | Word timing, captions, loudness, final encode |
| `packages/colab-driver` | Colab sessions, tunnel, ComfyUI client, unit tracking |
| `worker` | What runs on the VM: setup, watchdog, ComfyUI workflows |
| `packages/cli`, `packages/mcp-server`, `apps/api`, `apps/web` | Four thin entry points over the same pipeline |

## Files are the shared state

There is no database. `project.json` and `jobs/*.json` are the truth, and every entry point reads and writes them. A render started from an assistant shows up live in the browser, because the API watches the files.

- Writes are atomic and locked. An edit carries the version it was based on, and is refused if someone else saved in between.
- You can edit `project.json` by hand, even from a copy opened a while ago. The studio keeps its earlier versions and merges your edit with whatever changed since.
- A job holds a lock while it runs. If the lock is free but the job says "running", its process died: the job is closed, and its VM is stopped.

## Nothing is rendered twice

Every generated file stores a fingerprint: a hash of the inputs that made it. Change one image prompt and only that keyframe, its approval and its clip become outdated. An approval is tied to the exact picture that was on screen. Each file is downloaded as soon as it exists, so a batch cut at scene 6 resumes at scene 6.

Correcting a typo in the narration re-records the line. The clip is only rendered again if its length in frames changed.

## Spending is approved, not assumed

An estimate has an id, which is a hash of the exact work. A paid call must send this id back with a unit limit. If the storyboard changed in between, the id no longer matches and nothing starts.

Keyframes and clips use separate Colab sessions. Reviewing pictures takes a person several minutes, and an idle GPU still costs units.

A whole video can also be approved at once. `production.py` then runs the same jobs one after the other in a process of its own, with one limit for all the machines together. Before each one, it checks that the estimate fits in what is left. The clip lengths are guessed from the text until the narration is recorded.

## The VM always stops

1. The batch stops the VM when it ends, fails, or is interrupted, then checks that `colab sessions` no longer lists it.
2. The session is written to disk before the VM is requested, under a name the studio chose, so another process can stop it after a crash, even one that happened while Colab was creating the VM. `unspent stop` does this by hand.
3. A watchdog **on the VM** holds a lease, renewed through the tunnel. After five minutes without news (ten until the connection to your computer is open), the VM releases itself. This covers a crashed or sleeping computer and a lost network. The units shown stop counting at that point. On a Mac, the studio also prevents sleep during a job, as long as the lid stays open.
4. The watchdog also has a hard limit, computed from the approved units and the hourly rate Colab reports. If other sessions are open, Colab only reports the total, and the studio uses that higher figure.
5. A stop that cannot be confirmed is shown as a failure, never as a success, and nothing else starts until the VM is accounted for.

A new VM sometimes never answers. The studio then releases it and asks for one other, only if what is left of the approved limits still covers the work. Both count towards those limits.

One gap remains: if your computer dies in the few minutes between the creation of the VM and the start of its watchdog, only Colab's own idle timeout applies. Run `unspent stop` when you are back.

## Network

ComfyUI and the watchdog listen on the VM's loopback address. The only way in is an SSH connection carried by the official `colab ssh` command. No public URL is created. The local API listens on `127.0.0.1` and refuses requests whose `Host` or `Origin` is another site.

## Adding a compute provider

Implement `ComputeProvider` in `packages/core/studio_core/compute/base.py` and return it from `packages/pipeline/studio_pipeline/factory.py`. `FakeProvider` is the smallest example, and the pipeline tests describe the behavior expected from failures.
