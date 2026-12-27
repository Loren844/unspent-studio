# Contributing

Bug reports and small, focused pull requests are welcome. For a new feature, open an issue first: the project prefers a few finished features over many partial ones.

## Setup

```bash
uv sync --all-packages
pnpm -C apps/web install
```

You also need Node.js 22+, pnpm, FFmpeg, and `sshd` for the Colab driver tests.

If your pnpm comes from Corepack, run `corepack prepare --activate` in `apps/web` first, so that it uses the version this project expects.

## Checks

```bash
uv run ruff format . && uv run ruff check . && uv run mypy
uv run pytest                    # add -m "not models" to skip the speech models
pnpm -C apps/web check
pnpm -C apps/web e2e             # drives a real browser with the simulated provider
```

The built interface is committed in `apps/web/out`, so that users do not need Node.js. After a change in `apps/web`, run `pnpm -C apps/web build` and commit the result. CI checks it.

No test uses a Colab account or spends units. Set `UNSPENT_PROVIDER=simulated` to develop the same way.

## Guidelines

- Error messages say what happened and what to do next.
- Anything that spends units goes through a quote and an approval.
- Whatever starts a VM must be able to prove that it stopped.
- Commits follow [Conventional Commits](https://www.conventionalcommits.org).
- Never commit model weights, voice samples or generated projects.
