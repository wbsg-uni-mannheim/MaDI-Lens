#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py"
