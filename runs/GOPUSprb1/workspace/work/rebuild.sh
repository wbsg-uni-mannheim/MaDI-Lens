#!/bin/bash
# Regenerates every data file in submission/ from cached artifacts (embeddings, trained matcher).
set -euo pipefail
cd "$(dirname "$0")"
P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$(pwd)/pylibs:${PYTHONPATH:-}"
mkdir -p ../submission
$P sm.py
$P normalize.py
$P blocking.py
$P -c "import pandas as pd, features; c=pd.read_pickle('state/candidates.pkl'); features.build(c).to_pickle('state/features.pkl')"
$P match.py
$P fusion.py
