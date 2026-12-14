#!/bin/bash
# Regenerate every submission data file from saved artifacts (no network,
# no training: train_match.py reloads the cached model.joblib/threshold).
set -e
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python

$PY -I work/normalize.py
$PY -I work/block_match.py
$PY -I work/train_match.py
$PY -I work/fuse.py
$PY -I scripts/self_check.py || true
