"""Exercise rebuild with submission absent in a fresh, minimal workspace copy."""
from pathlib import Path
import shutil,subprocess,hashlib,json
ROOT=Path(__file__).resolve().parents[1]
fresh=ROOT/'work/rebuild_test'
if fresh.exists():raise RuntimeError('Fresh rebuild test directory already exists; inspect before reusing')
(fresh/'work').mkdir(parents=True);(fresh/'scripts').mkdir()
(fresh/'task').symlink_to(ROOT/'task',target_is_directory=True)
for name in ['pipeline.py','resolve.py','features.py','retrieval.py','report.py','audit.py','rebuild.sh']:
 shutil.copy2(ROOT/'work'/name,fresh/'work'/name)
shutil.copy2(ROOT/'scripts/self_check.py',fresh/'scripts/self_check.py')
for name in ['features.npy','candidates.npy','matcher.cbm','model_config.json','blocking_stats.json','pylibs']:
 (fresh/'work'/name).symlink_to(ROOT/'work'/name,target_is_directory=name=='pylibs')
assert not (fresh/'submission').exists()
with (ROOT/'work/rebuild_test.log').open('w') as log:
 result=subprocess.run(['bash',str(fresh/'work/rebuild.sh')],cwd=fresh,stdout=log,stderr=subprocess.STDOUT)
if result.returncode:raise RuntimeError('Fresh rebuild failed; see work/rebuild_test.log')
def digests(base):
 result={}
 for p in sorted(base.rglob('*')):
  if p.is_file():
   h=hashlib.sha256()
   with p.open('rb') as f:
    while chunk:=f.read(4*1024*1024):h.update(chunk)
   result[str(p.relative_to(base))]=h.hexdigest()
 return result
original=digests(ROOT/'submission');rebuilt=digests(fresh/'submission')
assert original==rebuilt,{'different':[k for k in set(original)|set(rebuilt) if original.get(k)!=rebuilt.get(k)]}
(ROOT/'work/rebuild_verification.json').write_text(json.dumps({'fresh_submission_absent':True,'identical_files':len(original),'sha256':original},indent=2))
print('Fresh offline rebuild is byte-for-byte identical:',len(original),'files')
