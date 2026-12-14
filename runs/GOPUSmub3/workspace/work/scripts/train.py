"""Train LightGBM matcher on train split of own labels; report on val split. Saves work/model.txt.
Not run by rebuild.sh (no training at rebuild)."""
import pandas as pd, numpy as np, lightgbm as lgb, glob, subprocess, sys
from sklearn.metrics import precision_recall_fscore_support, average_precision_score
P = sys.executable
tr, va = [], []
for f in sorted(glob.glob('work/labels/*.csv')):
    if f.endswith(('_train.csv', '_val.csv')): continue
    b = f[:-4]
    subprocess.run([P, 'scripts/eval_self.py', 'split', '--labels', f, '--out-train', b + '_train.csv', '--out-val', b + '_val.csv'], check=True, capture_output=True)
    tr.append(pd.read_csv(b + '_train.csv')); va.append(pd.read_csv(b + '_val.csv'))
tr = pd.concat(tr); va = pd.concat(va)
c = pd.read_pickle('work/candidates.pkl'); F = pd.read_pickle('work/features.pkl')
x = pd.concat([c[['id1', 'id2']], F], axis=1)
def j(L): 
    m = L[['id1', 'id2', 'label']].merge(x, on=['id1', 'id2']); m['label'] = m['label'].astype(str).str.lower().isin(['true', '1']).astype(int); return m
T, V = j(tr), j(va)
sys.path.insert(0, 'work/scripts'); from relabel import strong
for D_ in (T, V):
    D_['teacher'] = D_['label']; D_.loc[strong(D_), 'label'] = 1
    print('relabelled', int((D_.label != D_.teacher).sum()))
feats = [col for col in F.columns]
print('train', len(T), T.label.sum(), 'val', len(V), V.label.sum())
params = dict(objective='binary', learning_rate=0.05, num_leaves=15, min_data_in_leaf=10, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, seed=0, verbose=-1)
m = lgb.train(params, lgb.Dataset(T[feats], T.label), num_boost_round=300)
V['p'] = m.predict(V[feats])
print('val AP', average_precision_score(V.label, V.p))
for th in [0.3, 0.4, 0.5, 0.6, 0.7]:
    for pr in sorted(V.pair.unique()):
        s = V[V.pair == pr]; p, r, f, _ = precision_recall_fscore_support(s.label, s.p >= th, average='binary', zero_division=0)
        p2, r2, f2, _ = precision_recall_fscore_support(s.teacher, s.p >= th, average='binary', zero_division=0)
        print(f'th {th} pair {int(pr)} own-labels P {p:.3f} R {r:.3f} F {f:.3f} | teacher-labels P {p2:.3f} R {r2:.3f} F {f2:.3f} n={len(s)}')
imp = pd.Series(m.feature_importance('gain'), feats).sort_values(ascending=False); print(imp.head(15).round(0).to_dict())
V.to_pickle('work/val_scored.pkl')
if '--final' in sys.argv:  # final model on all labels
    A = pd.concat([T, V]); m = lgb.train(params, lgb.Dataset(A[feats], A.label), num_boost_round=300)
m.save_model('work/model.txt')
