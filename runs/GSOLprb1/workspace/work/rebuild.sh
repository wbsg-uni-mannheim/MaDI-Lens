#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
"$PY" -I work/prepare.py > work/source_profile.txt
"$PY" -I work/normalize.py
"$PY" -I work/matcher.py
"$PY" -I work/infer.py
"$PY" -I work/diagnose.py
"$PY" -I work/report.py
"$PY" -I scripts/self_check.py
