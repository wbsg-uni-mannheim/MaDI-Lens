#!/bin/bash
# Regenerates every data file in submission/ from task inputs + scripts.
set -euo pipefail
cd "$(dirname "$0")"
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$(pwd)/pylibs:${PYTHONPATH:-}"
$PY s1_normalize.py
$PY s2_block.py
$PY s3_features.py > /dev/null
$PY s4_match.py
$PY s5_fuse.py
cp report.md ../submission/report.md
