#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
cd "$ROOT"
export OPENBLAS_NUM_THREADS=4 OMP_NUM_THREADS=4 MKL_NUM_THREADS=4
"$PYTHON" -I work/pipeline.py
"$PYTHON" -I work/diagnose.py
"$PYTHON" -I work/write_report.py
"$PYTHON" -I scripts/self_check.py
