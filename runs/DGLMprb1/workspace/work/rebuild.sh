#!/bin/bash
# Regenerates every data file in submission/ from the workspace sources.
set -e
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
command -v "$PY" >/dev/null 2>&1 || PY=$(command -v python3)
rm -rf submission
mkdir -p submission
"$PY" work/pipeline.py
cp work/report.md submission/report.md
