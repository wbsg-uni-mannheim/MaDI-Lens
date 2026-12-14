#!/bin/bash
# Regenerates every data file in submission/ from task inputs + scripts in work/src.
set -euo pipefail
cd "$(dirname "$0")/src"
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$(cd ..; pwd)/pylibs:${PYTHONPATH:-}"
mkdir -p ../cache
$PY normalize.py     # sm_mapping.csv, normalization/*.csv
$PY block.py         # blocking/candidates.csv
$PY featurize.py     # work/cache/features.pkl
$PY match.py 0.80    # matching/scored_pairs.csv, correspondences.csv
$PY fuse.py          # membership.csv, fused.csv, fusion/provenance.csv
