#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py"
/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/verify.py"
