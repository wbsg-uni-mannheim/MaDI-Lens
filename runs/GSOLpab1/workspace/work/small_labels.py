"""Memory-bounded teacher requests drawn solely from this run's source records."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'work'))
import subprocess,json,csv
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from retrieval import load
from pipeline import SOURCES,WORK,ATTRS,write_csv

rows,offsets=load();pairs=np.load(WORK/'candidates.npy');X=np.load(WORK/'features.npy',mmap_mode='r')
from features import NAMES
nc={n:i for i,n in enumerate(NAMES)}
sm=json.dumps({a:a for a in ATTRS})
PY='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'

def prepare(a,b):
 seed=719+SOURCES.index(a)*10+SOURCES.index(b);rng=np.random.default_rng(seed)
 ai=np.array([i for i,r in enumerate(rows) if r['source']==a]);bi=np.array([i for i,r in enumerate(rows) if r['source']==b])
 sparse=np.array([i for i in ai if len(rows[i]['title'])<20])
 chosen=np.unique(np.concatenate([rng.choice(ai,min(2800,len(ai)),replace=False),rng.choice(sparse,min(180,len(sparse)),replace=False)]))
 mask=((np.isin(pairs[:,0],chosen)) & np.isin(pairs[:,1],bi)) | ((np.isin(pairs[:,1],chosen)) & np.isin(pairs[:,0],bi))
 idx=np.where(mask)[0]
 # Include complementary textual and embedding alternatives, not only easy matches.
 quality=X[idx,nc['title_ratio']]+.3*X[idx,nc['author_tokens_jaccard']]+.2*X[idx,nc['volume_equal']]
 embquality=X[idx,nc['embedding_cosine']]
 byleft={int(i):[] for i in chosen}
 for k in idx:
  i,j=map(int,pairs[k]);left=i if i in byleft else j;right=j if left==i else i
  byleft[left].append((int(k),right))
 qmap={int(k):(float(q),float(e)) for k,q,e in zip(idx,quality,embquality)}
 rightset=set()
 for alts in byleft.values():
  rightset.update(j for k,j in sorted(alts,key=lambda z:-qmap[z[0]][0])[:3])
  rightset.update(j for k,j in sorted(alts,key=lambda z:-qmap[z[0]][1])[:2])
 rightset.update(map(int,rng.choice(bi,500,replace=False)))
 right=np.array(sorted(rightset));name=a+'_'+b+'_small'
 outdir=WORK/'small_label_input';outdir.mkdir(exist_ok=True)
 for side,src,indices in [('left',a,chosen),('right',b,right)]:
  write_csv(outdir/f'{name}_{side}.csv',ATTRS,([rows[i][c] for c in ATTRS] for i in indices))
  em=np.load(WORK/f'emb/{src}.npy');np.save(WORK/f'emb/{name}_{side}.npy',em[indices-offsets[src]])
 print(name,len(chosen),len(right),flush=True)
 return name

def run(pair):
 a,b=pair
 # Reuse a successful full-table response, if present; retry failed jobs only.
 original={'dblp_crossref':'6aa6c8ff9564','dblp_open_alex':'eebf34c5d012','open_alex_crossref':'96b126f12794'}[a+'_'+b]
 response=WORK/f'adl/responses/{original}.json'
 if not response.exists():
  import time
  while not response.exists():time.sleep(15)
 if json.loads(response.read_text()).get('ok'):return 0
 name=prepare(a,b)
 cmd=[PY,'-I',str(ROOT/'scripts/adl_label.py'),'--left-csv',f'work/small_label_input/{name}_left.csv','--right-csv',f'work/small_label_input/{name}_right.csv','--embeddings-dir','work/emb','--left-emb',name+'_left.npy','--right-emb',name+'_right.npy','--left-schema-map',sm,'--right-schema-map',sm,'--target-size','1000','--target-positives','250','--faiss-k','15','--seed-size','100','--seed-positives','20','--run-name',name]
 with (WORK/f'{name}.log').open('w') as f:return subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT).returncode
if __name__=='__main__':
 with ThreadPoolExecutor(3) as ex:print(list(ex.map(run,[('dblp','crossref'),('dblp','open_alex'),('open_alex','crossref')])))
