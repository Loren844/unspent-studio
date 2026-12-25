# Colab setup

Rendering uses Google Colab compute units. You need a paid Colab balance, for example from a Google AI plan that includes units. The free tier does not allow this kind of session, and the studio refuses to start without a positive balance.

## Sign in

```bash
uv run colab sessions    # opens the Google sign-in the first time
uv run unspent account   # shows your balance and running sessions
```

The studio uses the official `colab` command line tool, which keeps your sign-in in the keyring of your system. The studio never sees your password or that token.

A Linux server usually has no keyring. `colab` then warns that it could not save the token, and asks you to sign in again at every command, which the studio cannot do for you. Set up a keyring that works without a desktop session first; the [keyring documentation](https://keyring.readthedocs.io/en/latest/#using-keyring-on-headless-linux-systems) explains how.

## What a session does

1. Checks the balance, then asks for the GPU. If an A100 is refused, it falls back to an L4 with smaller clips, within the limit you approved.
2. Starts the watchdog before anything else.
3. Opens the private tunnel, installs ComfyUI and downloads the models from Hugging Face at pinned versions.
4. Renders one file at a time and downloads each one immediately.
5. Releases the VM and checks that it is gone.

| Model | Download on the VM | Default GPU |
|---|---|---|
| FLUX.2 klein 4B (keyframes) | 16 GB | L4 |
| Wan 2.2 I2V 14B (clips) | 38 GB | A100, or L4 at 480x832 |
| LTX-2.5 (clips) | 40 GB | L4 |

These downloads happen on Google's network, not yours, but the VM costs units while they run. Batching all your scenes in one render is cheaper than rendering them one by one.

## Other notebooks

You can keep your own Colab notebooks open: the studio only stops the VM it started, which it recognizes by name. There is one exception. When a request for a GPU times out, Colab may still create the VM, without a name. For the next 10 minutes, the studio stops any new unnamed session with that GPU, so do not open one meanwhile.

## Cost

Estimates start from reference values and are labeled as such. Google does not publish hourly rates, and they change. After your first session, the studio uses the rate and speeds it measured on your account.

You approve each render with a unit limit. The VM enforces it even if your computer is off.

## LTX-2.5

Its weights are behind a license you accept yourself:

1. Accept the terms on the [model page](https://huggingface.co/Lightricks/LTX-2.5).
2. Create a read-only Hugging Face token and set it in `HF_TOKEN` before starting the studio.

The token is sent to the VM through the tunnel and is never written to disk or logs. Read [the license notes](licenses.md) first.

## Google's rules

Colab forbids deepfakes, and restricts remote access and web interfaces to accounts with a positive balance. Voice cloning therefore never runs on Colab. Read the [Colab FAQ](https://research.google.com/colaboratory/faq.html): your account is your responsibility.

This project is not affiliated with Google.
