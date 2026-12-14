#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
"$PY" -I work/run.py work/normalize.py
"$PY" -I work/run.py work/match.py block
"$PY" -I work/run.py work/match.py features
if [ -f work/matcher.cbm ]; then
  "$PY" -I work/run.py work/train.py score
else
  "$PY" -I work/run.py work/provisional.py
fi
"$PY" -I work/run.py work/finalize.py
"$PY" -I work/run.py work/audit.py
"$PY" -I work/run.py work/report.py
"$PY" -I scripts/self_check.py
