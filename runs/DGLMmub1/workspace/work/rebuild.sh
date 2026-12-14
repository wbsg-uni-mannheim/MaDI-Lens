#!/bin/bash
# Regenerate every submission data file from the saved pipeline.
set -e
cd "$(dirname "$0")/.."
python3 work/pipeline.py
