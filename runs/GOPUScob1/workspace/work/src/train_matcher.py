"""Train GBM matcher on own LLM-teacher labels (train splits only); report val metrics; save model."""
import pandas as pd, numpy as np, glob, pickle, sys
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score, precision_score, recall_score
F = pd.read_pickle('work/features.pkl')
FEATS = [c for c in F.columns if c not in ('id1', 'id2')]
def load(kind):
    out = []
    for f in sorted(glob.glob(f'work/labels/*_{kind}.csv')):
        l = pd.read_csv(f, dtype=str); l['label'] = (l.label.str.upper() == 'TRUE').astype(int); out.append(l)
    return pd.concat(out)
tr, va = load('train'), load('val')
Tr = tr.merge(F, on=['id1', 'id2']); Va = va.merge(F, on=['id1', 'id2'], how='left')
print('train', len(tr), 'in cand', len(Tr), 'pos', Tr.label.sum(), '| val', len(va), 'missing-from-cand pos', Va[Va.emb.isna()].label.sum())
m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, l2_regularization=1.0, random_state=0)
m.fit(Tr[FEATS], Tr.label)
Vi = Va[~Va.emb.isna()].copy(); Vi['p'] = m.predict_proba(Vi[FEATS])[:, 1]
Vm = Va[Va.emb.isna()]
for t in [0.3, 0.4, 0.5, 0.6, 0.7]:
    pred = np.r_[(Vi.p >= t).astype(int), np.zeros(len(Vm), int)]; y = np.r_[Vi.label, Vm.label]
    print(t, 'P %.3f R %.3f F1 %.3f' % (precision_score(y, pred), recall_score(y, pred), f1_score(y, pred)))
    for pr in sorted(Vi.pair.unique()):
        s = Vi.pair == pr
        print('   pair', int(pr), 'F1 %.3f' % f1_score(Vi.label[s], (Vi.p[s] >= t).astype(int)))
Vi.to_csv('work/val_pred.csv', index=False)
# final model on train only (val kept for threshold choice)
pickle.dump({'model': m, 'feats': FEATS}, open('work/matcher.pkl', 'wb'))
