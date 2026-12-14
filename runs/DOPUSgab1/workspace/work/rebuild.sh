#!/usr/bin/env bash
# Regenerates every data file in submission/ from task inputs (deterministic, no network, no training).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
mkdir -p submission
PYTHONPATH=work/pylibs:${PYTHONPATH:-} "$PY" work/pipeline.py
