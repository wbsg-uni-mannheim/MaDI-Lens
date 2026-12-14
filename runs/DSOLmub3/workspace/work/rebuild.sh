#!/usr/bin/env bash
set -euo pipefail
ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
"$PYTHON" -I "$ROOT/work/pipeline.py"
"$PYTHON" -I "$ROOT/scripts/self_check.py" "$ROOT"
"$PYTHON" -I "$ROOT/work/audit.py"
