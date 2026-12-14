#!/bin/bash
# Regenerates every data file in submission/ from cached artifacts (embeddings, industry map, trained matcher). No network, no training.
set -e
export PYTHONHASHSEED=0
cd "$(dirname "$0")/.."
P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
mkdir -p submission
$P work/src/sm_mapping.py
$P work/src/normalize.py
$P work/src/blocking.py
$P work/src/features.py
$P work/src/match_cluster.py
$P work/src/fuse.py
