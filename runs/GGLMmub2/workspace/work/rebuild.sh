#!/bin/bash
# Regenerates every submission data file from saved artifacts.
# No network, no interactive steps; the trained matcher is rebuilt from the
# saved ADL label CSVs under work/adl/runs/ and saved embeddings in work/emb2/.
set -e
cd "$(dirname "$0")/.."
PY=${PY:-python3}
mkdir -p submission/normalization submission/blocking submission/matching submission/fusion

$PY work/prep.py
$PY work/normalize.py
$PY work/block.py
$PY work/features.py
$PY work/match.py \
    work/adl/runs/lf_dc2-665b81c523a7/labels_final.csv \
    work/adl/runs/mb_dc2-79b007cc1165/labels_final.csv \
    work/adl/runs/mb_lf-da9bf1bb4cb8/labels_final.csv
$PY work/cluster_fuse.py
echo "rebuild complete"
