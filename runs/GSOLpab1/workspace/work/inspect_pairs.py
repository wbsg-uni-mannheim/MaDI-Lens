"""Save interpretable uncertainty samples for review, without reference data."""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'work'))
import csv,json
import numpy as np
from retrieval import load
from features import NAMES
from pipeline import WORK,SUB

def main():
 rows,_=load();pairs=np.load(WORK/'candidates.npy');X=np.load(WORK/'features.npy',mmap_mode='r');scores=np.load(WORK/'scores.npy')
 nc={n:i for i,n in enumerate(NAMES)}
 membership={r['record_id']:r['cluster_id'] for r in csv.DictReader((SUB/'membership.csv').open())}
 pos=np.where(scores>=.8)[0]
 sets={
  'accepted_weak_title':pos[np.argsort(X[pos,nc['title_ratio']])[:30]],
  'high_title_rejected':np.where((scores<.8)&(X[:,nc['title_ratio']]>.94)&(X[:,nc['author_tokens_containment']]>.7))[0][:40],
  'missing_title_author_evidence':np.where((X[:,nc['title_missing']]>0)&(X[:,nc['author_tokens_jaccard']]>.9)&(X[:,nc['year_diff']]==0)&(X[:,nc['volume_equal']]>0))[0][:40],
 }
 out={}
 for name,indices in sets.items():
  out[name]=[{'left':{k:v for k,v in rows[pairs[i,0]].items() if k!='record_id'},'right':{k:v for k,v in rows[pairs[i,1]].items() if k!='record_id'},'score':float(scores[i]),'same_cluster':membership[rows[pairs[i,0]]['id']]==membership[rows[pairs[i,1]]['id']],'features':{n:float(X[i,j]) for j,n in enumerate(NAMES)}} for i in indices]
 (WORK/'review_samples.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
 for name,recs in out.items():
  print('\n',name)
  for r in recs[:15]:
   for side in ['left','right']:
    z=r[side];print(z['id'],repr(z['title']),z['authors'],z['publication_year'],z['journal'],z['volume'],z['issue'],z['first_page'],z['last_page'])
   print(r['score'],r['same_cluster'])
if __name__=='__main__':main()
