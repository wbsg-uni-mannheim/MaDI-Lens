#!/bin/bash
# Regenerates every data file in submission/ from saved artifacts (embeddings work/emb/*.npy, model work/cache/model_pooled.json).
set -euo pipefail
cd "$(dirname "$0")/.."
P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
mkdir -p submission/normalization submission/blocking submission/matching submission/fusion work/cache work/norm
$P work/normalize.py
$P work/blocking.py
$P work/features.py
PYTHONPATH=work $P work/match.py
$P work/cluster.py
$P work/fuse.py
