#!/bin/bash
# Regenerates every data file in submission/ from task inputs + saved models (work/models/*.pkl).
set -euo pipefail
cd "$(dirname "$0")/src"
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$(cd ../pylibs 2>/dev/null && pwd):${PYTHONPATH:-}"
$PY normalize.py
$PY block.py
$PY features.py
$PY match.py
$PY cluster_fuse.py
