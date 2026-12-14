#!/usr/bin/env bash
# Regenerates every data file in submission/ from task inputs + saved artifacts
# (work/emb/*.npy embeddings, work/model.txt LightGBM model). No training, no network.
set -euo pipefail
cd "$(dirname "$0")/.."
P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$PWD/work/pylibs:$PWD/work/scripts:${PYTHONPATH:-}"
mkdir -p submission
$P work/scripts/sm_mapping.py
$P work/scripts/normalize.py
$P work/scripts/block.py
$P work/scripts/features.py
$P work/scripts/match.py
$P work/scripts/fuse.py
