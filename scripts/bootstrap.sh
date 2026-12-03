#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi

uv sync --frozen
if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Copied .env.example to .env. Add a model only when you want live mode."
fi
uv run python -m atlas_lab doctor
