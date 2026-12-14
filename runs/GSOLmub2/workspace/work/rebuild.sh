#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
"$PYTHON" -I work/pipeline.py
"$PYTHON" -I scripts/self_check.py
"$PYTHON" -I work/audit.py
