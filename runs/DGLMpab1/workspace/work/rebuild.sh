#!/bin/bash
# Regenerates every submission/ data file from the workspace sources.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
[ -x "$PY" ] || PY=python3
mkdir -p submission/normalization submission/blocking submission/matching submission/fusion work/cache
rm -f work/cache/records.pkl
"$PY" -I work/scripts/step1_normalize.py
"$PY" -I work/scripts/step2_match.py
"$PY" -I work/scripts/step3_mapping.py
echo "rebuild complete"
