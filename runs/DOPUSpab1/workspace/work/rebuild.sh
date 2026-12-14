#!/usr/bin/env bash
# Regenerates every data file in submission/ from the source tables.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
export PYTHONPATH="$PWD/work/pylibs${PYTHONPATH:+:$PYTHONPATH}"
mkdir -p submission work/cache
$PY work/src/normalize.py    # schema mapping + normalization
$PY work/src/blocking.py     # candidates
$PY work/src/featurize.py    # pair features (cache)
$PY work/src/matching.py     # scored pairs
$PY work/src/cluster.py      # correspondences + membership (cache)
$PY work/src/fusion.py       # fused, membership, provenance
