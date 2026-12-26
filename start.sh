#!/bin/sh
# Installs what is missing, then opens the studio.
set -eu
cd "$(dirname "$0")"

if ! command -v uv >/dev/null 2>&1 && [ ! -x "$HOME/.local/bin/uv" ]; then
  if ! command -v curl >/dev/null 2>&1; then
    echo "The first start needs curl. Install it, then run ./start.sh again." >&2
    exit 1
  fi
  echo "Installing uv, which manages Python for the studio (https://docs.astral.sh/uv/)..."
  if ! installer=$(curl -LsSf https://astral.sh/uv/install.sh); then
    echo "Could not download uv. Check your connection, then run ./start.sh again." >&2
    exit 1
  fi
  printf '%s\n' "$installer" | UV_INSTALL_DIR="$HOME/.local/bin" sh
  echo "Commands that start with \`uv run\` work in terminals opened from now on."
fi
# After the installer, which only adds this folder to the shell profile when it is not here yet.
PATH="$HOME/.local/bin:$PATH"

[ -d .venv ] || echo "Installing the studio (about 530 MB, once)..."
exec uv run --quiet --no-dev unspent start "$@"
