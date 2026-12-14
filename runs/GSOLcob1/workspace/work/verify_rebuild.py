#!/usr/bin/env python3
"""Verify an absent-submission rebuild, retaining both copies for inspection."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parent.parent
S=ROOT/'submission'
W=ROOT/'work'

def manifest(directory):
    return {str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file()}

before=manifest(S)
assert before, 'No current submission to compare'
snapshot=Path(tempfile.mkdtemp(prefix='rebuild_check_',dir=W))
saved=snapshot/'declared'
S.rename(saved)
try:
    subprocess.run(['bash',str(W/'rebuild.sh')],cwd=ROOT,check=True)
except BaseException:
    if S.exists(): S.rename(snapshot/'incomplete_rebuild')
    saved.rename(S)
    raise

after=manifest(S)
result={'ok':before==after,'files':len(after),'snapshot':str(snapshot.relative_to(ROOT)),
        'missing':sorted(before.keys()-after.keys()),
        'extra':sorted(after.keys()-before.keys()),
        'changed':sorted(k for k in before.keys()&after.keys() if before[k]!=after[k]),
        'comparison':'Exact SHA256 byte equality, including report and every data artifact',
        'sha256':after}
p=W/'rebuild_verification.json'
tmp=p.with_name(p.name+'.tmp')
tmp.write_text(json.dumps(result,indent=2))
tmp.replace(p)
print(json.dumps({k:v for k,v in result.items() if k!='sha256'},indent=2))
if not result['ok']:
    raise SystemExit('Rebuild differs: inspect saved declared and rebuilt submissions')
