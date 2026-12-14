import subprocess,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
ROOT=Path(__file__).resolve().parents[1]
PY='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
fields=['id','type','title','authors','publication_year','journal','volume','issue','first_page','last_page','referenced_works_count','cited_by_count']
sm=json.dumps({x:x for x in fields})
def run(pair):
 a,b=pair
 while not all((ROOT/f'work/emb/{x}.npy').exists() for x in pair):time.sleep(10)
 cmd=[PY,'-I',str(ROOT/'scripts/adl_label.py'),'--left-csv',f'work/label_input/{a}.csv','--right-csv',f'work/label_input/{b}.csv','--embeddings-dir','work/emb','--left-emb',a+'.npy','--right-emb',b+'.npy','--left-schema-map',sm,'--right-schema-map',sm,'--target-size','1000','--target-positives','300','--faiss-k','25','--seed-size','100','--seed-positives','20','--run-name',a+'_'+b]
 with (ROOT/f'work/labels_{a}_{b}.log').open('w') as f:
  return subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT).returncode
with ThreadPoolExecutor(3) as ex:print(list(ex.map(run,[('dblp','crossref'),('dblp','open_alex'),('open_alex','crossref')])))
