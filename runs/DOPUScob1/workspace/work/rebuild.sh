#!/usr/bin/env bash
# Regenerates every data file in submission/ from task inputs + saved artifacts in work/cache
# (cached embeddings emb.npy/emb_texts.json, matcher coefficients matcher_lr.json/matcher_lr2.json).
# No network, no training.
set -euo pipefail
cd "$(dirname "$0")/pipeline"
PY=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
mkdir -p ../../submission
$PY normalize.py     # sm_mapping.csv, normalization/*.csv
$PY block.py         # blocking/candidates.csv
$PY features.py >/dev/null
$PY match.py         # matching/scored_pairs.csv
$PY fuse.py          # correspondences.csv, membership.csv, fused.csv, fusion/provenance.csv
