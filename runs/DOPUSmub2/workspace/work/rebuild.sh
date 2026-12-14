#!/bin/bash
# Regenerates every data file in submission/ from the scripts in work/ and the saved matcher models
# (work/models/matcher_models.pkl). No training, no network.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$(pwd)/pylibs${PYTHONPATH:+:$PYTHONPATH}"
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
mkdir -p ../submission cache
$PY normalize.py      # sm_mapping.csv + normalization/*.csv
$PY blocking.py       # blocking/candidates.csv
$PY feat_run.py 1     # cache/features.pkl
$PY matching.py       # matching/scored_pairs.csv + correspondences.csv
$PY fusion.py         # membership.csv, fused.csv, fusion/provenance.csv
