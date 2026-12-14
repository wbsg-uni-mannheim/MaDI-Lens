"""Bootstrap an offline matcher from explicitly self-judged bibliographic anchors.
These labels and their holdout are not independent ground truth.
"""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT/'work/pylibs'));sys.path.insert(0,str(ROOT/'work'))
import json
import numpy as np
from catboost import CatBoostClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import precision_recall_fscore_support
from retrieval import load
from features import NAMES
from pipeline import WORK,write_csv

def main():
 X=np.load(WORK/'features.npy',mmap_mode='r');pairs=np.load(WORK/'candidates.npy');rng=np.random.default_rng(719)
 c={n:X[:,i] for i,n in enumerate(NAMES)}
 conflict=(c['volume_conflict']>0)&((c['first_page_conflict']>0)|(c['issue_conflict']>0))
 positive=(((c['title_exact']>0)&(c['title_min_len']>=25)&(c['author_tokens_jaccard']>.5)&(c['year_diff']<=2))|((c['title_ratio']>.94)&(c['title_min_len']>=25)&(c['author_tokens_jaccard']>.65)&(c['year_diff']<=1))|((c['title_prefix']>0)&(c['title_min_len']>=15)&(c['author_name_containment']>.8)&(c['author_tokens_jaccard']>.75)&(c['year_diff']<=1)))&~conflict
 negative=((c['title_ratio']<.5)&(c['title_containment']<.7)&(c['title_min_len']>=15)&(c['author_tokens_jaccard']<.5))|((c['title_ratio']<.35)&(c['title_min_len']>=20))|((c['title_ratio']>.7)&(c['author_tokens_jaccard']<.06)&(c['surname_jaccard']<.05)&(c['author_missing']==0)&((c['volume_conflict']>0)|(c['first_page_conflict']>0)))
 hardnegative=(c['author_tokens_jaccard']>.7)&(c['title_ratio']<.72)&(c['title_containment']<.7)&(c['title_min_len']>=25)&((c['first_page_conflict']>0)|(c['volume_conflict']>0)|(c['year_diff']>0))
 def sample(mask,k):
  ix=np.flatnonzero(mask);return rng.choice(ix,min(k,len(ix)),replace=False)
 pos=sample(positive,22000);neg=sample(negative&~positive,42000);hard=sample(hardnegative&~positive,12000)
 indices=np.unique(np.concatenate([pos,neg,hard]));y=positive[indices].astype(np.int8)
 tr,va=train_test_split(np.arange(len(indices)),test_size=.2,stratify=y,random_state=719)
 xx=np.array(X[indices[tr]],copy=True); yy=y[tr].copy()
 # Training-only missing-field augmentation of trustworthy paired source evidence.
 pi=tr[y[tr]==1]; chosen=rng.choice(pi,min(5000,len(pi)),replace=False)
 aug=np.array(X[indices[chosen]],copy=True)
 for n in ['title_ratio','title_token_sort','title_token_set','title_jaccard','title_containment','title_exact','title_prefix','title_len_ratio','title_min_len']:aug[:,NAMES.index(n)]=0
 aug[:,NAMES.index('title_missing')]=1
 aug[:,NAMES.index('embedding_cosine')]=rng.uniform(.4,.95,len(aug))
 # Only retain missing-title positives with exact author lists and bibliographic support.
 good=(aug[:,NAMES.index('author_name_jaccard')]>.8)&(aug[:,NAMES.index('volume_equal')]>0)&(aug[:,NAMES.index('year_diff')]<=1)
 xx=np.concatenate([xx,aug[good]]);yy=np.concatenate([yy,np.ones(int(good.sum()),dtype=np.int8)])
 model=CatBoostClassifier(iterations=900,depth=6,learning_rate=.045,l2_leaf_reg=8,random_seed=719,thread_count=8,verbose=False,allow_writing_files=False,loss_function='Logloss')
 model.fit(xx,yy,eval_set=(X[indices[va]],y[va]),early_stopping_rounds=100)
 pred=model.predict_proba(X[indices[va]])[:,1]
 pr,rc,f,_=precision_recall_fscore_support(y[va],pred>=.5,average='binary',zero_division=0)
 model.save_model(str(WORK/'matcher.cbm'))
 rows,_=load()
 for name,split in [('train',tr),('val',va)]:
  write_csv(WORK/f'self_labels_{name}.csv',['id1','id2','label'],((rows[pairs[indices[k],0]]['id'],rows[pairs[indices[k],1]]['id'],int(y[k])) for k in split))
 config={'origin':'self_labeled_anchors','threshold':.5,'iterations':model.tree_count_,'train_n':len(tr),'validation_n':len(va),'training_only_missing_title_augmentations':int(good.sum()),'validation':{'precision':float(pr),'recall':float(rc),'f1':float(f)},'note':'These labels are our own conservative anchor judgments. Holdout metrics measure agreement with the anchor rules, not independent matching accuracy. Pending or failed teacher runs are not silently treated as labels.','features':NAMES}
 (WORK/'model_config.json').write_text(json.dumps(config,indent=2))
 (WORK/'feature_importance.json').write_text(json.dumps(sorted(zip(NAMES,model.feature_importances_.tolist()),key=lambda x:-x[1]),indent=2))
 print(json.dumps({k:v for k,v in config.items() if k!='features'},indent=2))
if __name__=='__main__':main()
