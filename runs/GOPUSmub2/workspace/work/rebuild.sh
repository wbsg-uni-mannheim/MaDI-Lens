#!/usr/bin/env bash
# Regenerates every data file in submission/ from cached artifacts
# (work/emb/*.npy embeddings, work/model.pkl matcher). No network, no training.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$(pwd)/work/pylibs:${PYTHONPATH:-}"
mkdir -p submission
$PY work/prep.py        # schema mapping + normalization
$PY work/block.py       # candidates
$PY work/features.py    # pair features
$PY work/match.py       # scored pairs (saved model)
$PY work/fuse.py        # clustering, correspondences, membership, fused, provenance
