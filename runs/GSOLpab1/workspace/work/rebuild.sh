#!/usr/bin/env bash
set -euo pipefail
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8
"$PY" -I "$ROOT/work/pipeline.py"
"$PY" -I "$ROOT/work/resolve.py"
"$PY" -I "$ROOT/work/report.py"
"$PY" -I "$ROOT/work/audit.py"
"$PY" -I "$ROOT/scripts/self_check.py"
