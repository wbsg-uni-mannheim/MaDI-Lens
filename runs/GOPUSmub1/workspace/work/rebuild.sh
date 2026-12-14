#!/usr/bin/env bash
# Regenerates every data file in submission/ from saved artifacts (embeddings in work/emb, model in work/cache/model.txt).
# No training, no network.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$PWD/work/pylibs:${PYTHONPATH:-}"
mkdir -p submission work/cache
$PY work/src/normalize.py          # sm_mapping.csv, normalization/*.csv
$PY work/src/blocking.py           # blocking/candidates.csv
$PY work/src/match.py score        # matching/scored_pairs.csv
CLUSTER_T=0.5 $PY work/src/cluster.py   # correspondences.csv, membership.csv
$PY work/src/fuse.py               # fused.csv, fusion/provenance.csv
