#!/usr/bin/env bash
# setup_env.sh - create the pinned Python toolchain in kiwi-tools/.venv (same as `uv sync --locked`) and check it.
# Needs uv (https://docs.astral.sh/uv/). uv downloads CPython 3.13.16 (.python-version) and installs the exact
# versions in uv.lock. check_env.py stops if any version differs from the one the disc checksums were made with.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO"
uv --version
uv sync --locked
.venv/bin/python pipelines/wa/steps/check_env.py
