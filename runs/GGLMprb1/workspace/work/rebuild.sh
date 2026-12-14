#!/bin/bash
# Regenerate every submission artifact from the workspace (no network, no training).
# Cached artifacts used: work/emb/*.npy (record embeddings) and
# work/match_model.pkl (trained RF matcher with its validation-chosen threshold).
set -e
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}

mkdir -p submission/normalization submission/blocking submission/matching submission/fusion

$PY work/scripts/prep.py           # work/unified.csv (4 source tables -> common column names)
$PY work/scripts/normalize.py      # submission/normalization/*.csv + submission/sm_mapping.csv + work/norm.csv
$PY work/scripts/blocking.py       # submission/blocking/candidates.csv
$PY work/scripts/build_features.py # work/pair_features.csv
$PY work/scripts/match_cluster.py  # submission/matching/scored_pairs.csv, submission/correspondences.csv, submission/membership.csv
$PY work/scripts/fusion.py         # submission/fused.csv + submission/fusion/provenance.csv
echo "rebuild done"
