#!/usr/bin/env python3
"""Exercise the declared rebuild with submission absent and API env unset."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'submission'
WORK=ROOT/'work'


def signature(folder):
    result={}
    for path in sorted(folder.rglob('*.csv')):
        h=hashlib.sha256()
        with path.open('rb') as f:
            for chunk in iter(lambda:f.read(8*1024*1024),b''):h.update(chunk)
        result[str(path.relative_to(folder))]=h.hexdigest()
    return result


def main():
    before=signature(OUT)
    assert len(before)>=9,'A complete submission must exist before this test.'
    staging=Path(tempfile.mkdtemp(prefix='repro-',dir=WORK))
    saved=staging/'submission'
    OUT.rename(saved)
    env=dict(os.environ)
    env.pop('OPENAI_API_KEY',None)
    env.pop('OPENAI_BASE_URL',None)
    try:
        subprocess.run([str(WORK/'rebuild.sh')],cwd=ROOT,env=env,check=True)
        after=signature(OUT)
        if before!=after:
            changed=[name for name in sorted(before.keys()|after.keys()) if before.get(name)!=after.get(name)]
            raise AssertionError('Rebuild differed: '+', '.join(changed))
    except BaseException:
        if OUT.exists():OUT.rename(staging/'failed_submission')
        saved.rename(OUT)
        raise
    proof={'missing_submission_rebuilt':True,'api_environment_unset':True,'all_csv_sha256_identical':True,'csv_files':len(before),'data_sha256':before,'pipeline_sha256':hashlib.sha256((WORK/'pipeline.py').read_bytes()).hexdigest(),'model_hashes':{path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(WORK.glob('matcher_*.cbm'))}}
    tmp=WORK/'reproducibility.json.tmp'
    tmp.write_text(json.dumps(proof,indent=2))
    tmp.replace(WORK/'reproducibility.json')
    # Only remove the temporary duplicate after proving every data file identical.
    shutil.rmtree(staging)
    print('Verified: a fresh submission rebuilt offline with identical SHA-256 for every CSV.')


if __name__=='__main__':main()
