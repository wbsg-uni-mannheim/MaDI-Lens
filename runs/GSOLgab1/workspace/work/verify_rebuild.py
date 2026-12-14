import hashlib,json,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
submission=ROOT/'submission'
expected=ROOT/'work/rebuild_verification_expected'
def hashes(directory):
 return {str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.rglob('*')) if p.is_file()}
assert not expected.exists(), 'Use a new verification location; do not overwrite a saved revision.'
before=hashes(submission)
assert before and not any(p.endswith('.tmp') for p in before)
submission.rename(expected)
try:
 with (ROOT/'work/rebuild_verification.log').open('w') as log:
  subprocess.run(['bash',str(ROOT/'work/rebuild.sh')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
except BaseException:
 if submission.exists():submission.rename(ROOT/'work/rebuild_verification_incomplete')
 expected.rename(submission)
 raise
after=hashes(submission)
differences=[p for p in sorted(set(before)|set(after)) if before.get(p)!=after.get(p)]
result={'fresh_submission_directory':True,'offline_rebuild_exit_code':0,'byte_identical':not differences,'files':len(before),'differences':differences,'sha256':after}
(ROOT/'work/rebuild_verification.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
assert not differences,'Rebuild differs from declared submission.'
