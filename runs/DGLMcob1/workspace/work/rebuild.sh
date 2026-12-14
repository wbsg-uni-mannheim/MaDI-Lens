#!/bin/sh
# Regenerates every data file in submission/ from the workspace.
set -e
cd "$(dirname "$0")/.."
PY="${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}"
"$PY" -I work/pipeline.py
