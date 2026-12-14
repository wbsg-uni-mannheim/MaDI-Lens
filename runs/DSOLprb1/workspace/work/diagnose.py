import sys,json,csv,collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import pipeline as p
R=p.load();p.identities(R)
M={r['record_id']:r['cluster_id'] for r in csv.DictReader(open(p.OUT/'membership.csv'))}
from sklearn.feature_extraction.text import TfidfVectorizer
X=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True).fit_transform([r['title'].lower()+' '+r['model'].lower() for r in R]);S=(X@X.T).toarray()
with open(p.ROOT/'work/near_misses.txt','w') as f:
 for i,a in enumerate(R):
  candidates=[(float(S[i,j]),j) for j,b in enumerate(R) if M[a['id']]!=M[b['id']] and p.compatible(a,b) and a['source']!=b['source']]
  if not candidates:continue
  sim,j=max(candidates);b=R[j]
  if sim<.4:continue
  f.write(f"{sim:.3f} score {p.matchscore(a,b,sim):.3f}\n")
  for r in [a,b]:f.write(f"{r['id']} | {r['brand']} | {r['_cap']} | {r['chipset_name']} | {r['_family']} | {r['_gpu']} | {r['_ff']} | {','.join(sorted(r['_pns']))} | {r['title']}\n")
