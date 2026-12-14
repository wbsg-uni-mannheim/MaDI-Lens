#!/usr/bin/env python3
"""Verify exact offline regeneration with the submission directory absent."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'submission'
WORK = ROOT / 'work'

def manifest(directory):
    result = {}
    for p in sorted(directory.rglob('*')):
        if p.is_file():
            digest = hashlib.sha256()
            with p.open('rb') as f:
                while chunk := f.read(1024 * 1024):
                    digest.update(chunk)
            result[str(p.relative_to(directory))] = digest.hexdigest()
    return result

before = manifest(OUT)
assert before and not any(n.endswith('.tmp') for n in before)
verification = WORK / 'rebuild_verification'
verification.mkdir(exist_ok=True)
backup = verification / 'original_submission'
assert not backup.exists(), 'Preserve earlier verification; choose a new directory explicitly.'
OUT.rename(backup)
try:
    with (verification / 'rebuild.log').open('w') as log:
        subprocess.run(['bash', str(WORK / 'rebuild.sh')], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
except BaseException:
    if OUT.exists():
        OUT.rename(verification / 'failed_submission')
    backup.rename(OUT)
    raise
after = manifest(OUT)
result = {'identical': before == after, 'verified_file_count': len(before), 'before_sha256': before, 'after_sha256': after,
          'missing': sorted(set(before) - set(after)), 'extra': sorted(set(after) - set(before)),
          'changed': sorted(k for k in set(before) & set(after) if before[k] != after[k]),
          'method': 'Move fully hashed existing submission to a safe backup, run offline rebuild with submission absent, compare every file byte-for-byte; checker and provenance audit run inside rebuild.'}
tmp = verification / 'result.json.tmp'
tmp.write_text(json.dumps(result, indent=2) + '\n')
tmp.replace(verification / 'result.json')
print(json.dumps({k: v for k, v in result.items() if not k.endswith('sha256')}, indent=2))
assert before == after, 'Offline rebuild changed submitted artifacts'
