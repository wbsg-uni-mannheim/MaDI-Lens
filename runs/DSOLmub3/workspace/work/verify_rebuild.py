#!/usr/bin/env python3
"""Verify an offline rebuild with both submission and feature cache absent."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / 'work'
OUT = ROOT / 'submission'
backup = WORK / 'rebuild_reference'
cache = WORK / 'features.npz'
cache_backup = WORK / 'features_reference.npz'
assert not backup.exists() and not cache_backup.exists()

def manifest(directory):
    return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file()}

before = manifest(OUT)
assert before and all(not p.endswith('.tmp') for p in before)
(WORK / 'repro_manifest.json').write_text(json.dumps(before, indent=2, sort_keys=True) + '\n')
OUT.rename(backup)
if cache.exists():
    cache.rename(cache_backup)
with (WORK / 'clean_rebuild.log').open('w') as f:
    subprocess.run(['bash', str(WORK / 'rebuild.sh')], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, check=True)
after = manifest(OUT)
assert before == after, {
    'missing': sorted(before.keys() - after.keys()),
    'extra': sorted(after.keys() - before.keys()),
    'changed': sorted(k for k in before.keys() & after.keys() if before[k] != after[k]),
}
result = {'clean_rebuild': 'passed', 'files_compared': len(before),
          'comparison': 'SHA-256 exact bytes', 'submission_initially_absent': True,
          'feature_cache_initially_absent': True}
(WORK / 'repro_check.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result, indent=2))
