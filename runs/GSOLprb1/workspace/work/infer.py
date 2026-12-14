import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
sys.path.append(str(pathlib.Path(__file__).resolve().parent/'pylibs'))
from normalize import *
from resolve import resolve
import numpy as np
from catboost import CatBoostClassifier

def main():
 config=json.load(open(ROOT/'work/model_config.json'));model=CatBoostClassifier();model.load_model(str(ROOT/'work/matcher.cbm'))
 d=np.load(ROOT/'work/candidate_features.npz');X=d['X'];pairs=d['pairs'];rows=json.load(open(ROOT/'work/normalized.json'))
 scores=model.predict_proba(X)[:,1]
 np.save(ROOT/'work/pair_scores.npy',scores)
 resolve(rows,pairs,scores,config['threshold'])
 # Review files are diagnostics, not independently labeled references.
 accepted=[];rejected=[]
 for i in np.argsort(scores):
  if .2<scores[i]<.9:
   a,b=map(int,pairs[i]);r,s=rows[a],rows[b]
   obj={'id1':r['id'],'id2':s['id'],'score':float(scores[i]),'title1':r['title'],'title2':s['title'],'mpn1':r['model_number'],'mpn2':s['model_number'],'cap1':r['storage_gb'],'cap2':s['storage_gb']}
   (accepted if scores[i]>=config['threshold'] else rejected).append(obj)
 fields=['id1','id2','score','title1','title2','mpn1','mpn2','cap1','cap2']
 write_csv(ROOT/'work/review_accepted.csv',fields,accepted[:150])
 write_csv(ROOT/'work/review_rejected.csv',fields,rejected[-150:])
if __name__=='__main__':main()
