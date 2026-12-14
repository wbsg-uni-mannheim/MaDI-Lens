#!/bin/bash
# Regenerates every data file in submission/ from the workspace sources.
set -euo pipefail
WS="$(cd "$(dirname "$0")/.." && pwd)"
PY="$WS/../.venv-agent-nopydi/bin/python"
[ -x "$PY" ] || PY=python

cd "$WS"
rm -rf submission
mkdir -p submission
"$PY" work/scripts/normalize.py
"$PY" work/scripts/block_match.py
"$PY" work/scripts/fuse.py
echo "rebuild done"
