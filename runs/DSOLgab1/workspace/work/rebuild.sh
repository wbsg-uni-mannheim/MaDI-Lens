#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py" --root "$ROOT"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/validate_outputs.py"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py" "$ROOT"
