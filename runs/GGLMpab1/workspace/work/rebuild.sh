#!/bin/bash
# Regenerate every submission data file from saved artifacts (no network, no training).
set -e
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python

$PY work/normalize.py                       # sm_mapping.csv + normalization/*.csv
$PY work/blocking.py                        # blocking/candidates.csv (lexical blocking)
$PY work/block_emb.py                       # + embedding top-k candidates
$PY work/features.py                        # work/pairs_features.npz
$PY work/refine.py                          # refined author similarity
if [ -f work/match_model.joblib ]; then
    $PY work/matching.py --model work/match_model.joblib
else
    $PY work/matching.py --model heuristic
fi
$PY work/fuse.py
