#!/usr/bin/env bash
# Regenerate every submission/ data file from the workspace inputs.
set -euo pipefail
cd "$(dirname "$0")/.."   # workspace root
python work/pipeline.py
