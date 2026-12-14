#!/bin/bash
# Regenerate every submission artifact from workspace sources.
set -e
cd "$(dirname "$0")/.."
PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
$PY work/stage1_normalize.py
$PY work/stage2_block.py
$PY work/stage3_match.py
$PY work/stage4_fuse.py
echo "rebuild complete"
