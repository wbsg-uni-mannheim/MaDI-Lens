#!/usr/bin/env bash
# Regenerates every data file in submission/ from the workspace scripts and cached artifacts
# (work/cache: title embeddings + trained pair model). No network, no training.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}"
mkdir -p "$HERE/../submission"
cd "$HERE/src"
"$PY" run.py
cp "$HERE/report.md" "$HERE/../submission/report.md"
