#!/bin/bash
# Regenerates every submission/ data file from saved artifacts. No network, no training.
set -e
WS="$(cd "$(dirname "$0")/.." && pwd)"
cd "$WS"
PY="${PYTHON:-python3}"
"$PY" -I work/pipeline.py
echo "rebuild complete"
