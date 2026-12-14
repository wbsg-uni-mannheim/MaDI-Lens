import os, sys, numpy as np, pandas as pd
sys.path.insert(0, 'work')
from train_matcher import attach, FEATS
from sklearn.ensemble import HistGradientBoostingClassifier as H
from sklearn.model_selection import StratifiedKFold
from sklearn.metrics import precision_recall_fscore_support as prf
F = pd.read_pickle('work/feats.pkl')
tr = attach(pd.read_csv('work/labels_train.csv'), F).reset_index(drop=True)
va = attach(pd.read_csv('work/labels_val.csv'), F).reset_index(drop=True)
mk = lambda: H(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=10, l2_regularization=1.0, random_state=0)
m1 = mk().fit(tr[FEATS], tr.label)
F['p1'] = m1.predict_proba(F[FEATS])[:, 1]
def ctx(df):
    for side in ['id1', 'id2']:
        g = df.groupby(side)['p1']
        top = g.transform('max'); 
        df[f'c_rank_{side}'] = g.rank(ascending=False, method='first')
        # best rival = second best if I am the best, else the best
        second = g.transform(lambda s: s.nlargest(2).iloc[-1] if len(s) > 1 else 0)
        df[f'c_rival_{side}'] = np.where(df['p1'] >= top, second, top)
    return df
F = ctx(F)
C = ['p1', 'c_rank_id1', 'c_rival_id1', 'c_rank_id2', 'c_rival_id2']
def join(x):
    return x.drop(columns=[c for c in C if c in x]).merge(F[['id1', 'id2'] + C], on=['id1', 'id2'], how='left')
tr2, va2 = join(tr), join(va)
# OOF self-score for train
oof = np.zeros(len(tr))
for a, b in StratifiedKFold(5, shuffle=True, random_state=0).split(tr, tr.label):
    oof[b] = mk().fit(tr.loc[a, FEATS], tr.label[a]).predict_proba(tr.loc[b, FEATS])[:, 1]
tr2['p1'] = oof
for name, feats in [('stage1', FEATS), ('stage2', FEATS + C), ('stage2-ctxonly', ['pt'] + C)]:
    m = mk().fit(tr2[feats], tr2.label) if name != 'stage1' else m1
    p = m.predict_proba(va2[feats])[:, 1]
    best = max((prf(va2.label, p >= t, average='binary')[2], t) for t in np.arange(0.1, 0.9, 0.05))
    per = {k: round(prf(g.label, p[g.index] >= best[1], average='binary')[2], 3) for k, g in va2.groupby('pair')}
    print(name, 'F1 %.3f thr %.2f' % best, per)
