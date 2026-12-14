#!/bin/bash
# Regenerates every data file in submission/ from the workspace.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
mkdir -p submission/blocking submission/matching submission/normalization submission/fusion
"$PY" work/pipeline.py
