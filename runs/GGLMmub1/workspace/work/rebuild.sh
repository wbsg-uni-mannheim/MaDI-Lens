#!/usr/bin/env bash
# Regenerates every data file in submission/ from workspace artifacts.
# Cached inputs: work/emb/*.npy (precomputed embeddings), work/adl/runs/*/
# (labeling-service responses), work/pair_features.npz is recomputed.
set -e
cd "$(dirname "$0")"
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python

$PY -I normalize.py
$PY -I blocking.py
$PY -I features.py
$PY -I matching.py
