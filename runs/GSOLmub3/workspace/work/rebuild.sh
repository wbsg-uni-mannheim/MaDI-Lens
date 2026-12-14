#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
export OMP_NUM_THREADS=6 OPENBLAS_NUM_THREADS=6
"$PYTHON" -I "$ROOT/work/pipeline.py" --stage cached
"$PYTHON" -I "$ROOT/work/test_pipeline.py"
"$PYTHON" -I "$ROOT/work/audit.py"
"$PYTHON" -I "$ROOT/work/evaluate_final.py"
"$PYTHON" -I "$ROOT/work/make_report.py"
"$PYTHON" -I "$ROOT/scripts/self_check.py"
