#!/usr/bin/env bash
# setup_env.sh - create the pinned Python toolchain at $PRADO/.venv-kiwi (see REPRODUCE.md).
# Needs uv 0.13.4 (https://docs.astral.sh/uv/). uv downloads CPython 3.13.16 (python-build-standalone)
# and installs the exact wheels listed, with sha256 hashes, in pipelines/wa/requirements.lock.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PRADO="${PRADO:-$(cd "$REPO/.." && pwd)}"
VENV="${VENV:-$PRADO/.venv-kiwi}"
uv --version
uv python install 3.13.16
uv venv --clear --managed-python --python 3.13.16 "$VENV"
VIRTUAL_ENV="$VENV" uv pip install --require-hashes -r "$REPO/pipelines/wa/requirements.lock"
"$VENV/bin/python" "$REPO/pipelines/wa/steps/check_env.py"
