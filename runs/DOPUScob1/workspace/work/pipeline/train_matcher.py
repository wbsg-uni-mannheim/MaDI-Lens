"""Fit logistic-regression matcher on my own hand labels (work/labels/labels.csv). Saves coefficients; not run by rebuild."""
import os, json
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_predict, StratifiedKFold
from sklearn.metrics import roc_auc_score, f1_score, precision_score, recall_score
from common import *
import match

F = pd.read_pickle(os.path.join(CACHE, 'features.pkl'))
R = {s: load(s) for s in SOURCES}
X = match.design(F, R)
L = pd.read_csv(os.path.join(ROOT, 'work/labels/labels.csv'), dtype={'label': int})
D = F[['id1', 'id2']].join(X).merge(L, on=['id1', 'id2'])
cols = list(X.columns)
y = D.label.values
for C in [0.1, 0.3, 1, 3, 10]:
    lr = LogisticRegression(C=C, max_iter=5000)
    p = cross_val_predict(lr, D[cols], y, cv=StratifiedKFold(5, shuffle=True, random_state=0), method='predict_proba')[:, 1]
    print(C, 'auc %.3f' % roc_auc_score(y, p), ' '.join('t%.1f f1 %.3f p %.3f r %.3f' % (t, f1_score(y, p > t), precision_score(y, p > t), recall_score(y, p > t)) for t in (0.4, 0.5, 0.6)))
old = match.score_hand(F.merge(L, on=['id1', 'id2']), R)
print('hand score auc %.3f f1@.5 %.3f' % (roc_auc_score(y, old), f1_score(y, old > 0.5)))
lr = LogisticRegression(C=3, max_iter=5000).fit(D[cols], y)
json.dump({'intercept': float(lr.intercept_[0]), 'coef': dict(zip(cols, map(float, lr.coef_[0])))},
          open(os.path.join(CACHE, 'matcher_lr.json'), 'w'), indent=1)
print(json.dumps(dict(zip(cols, np.round(lr.coef_[0], 2))), indent=0))

# ---- stage 2 (rank context); out-of-fold stage-1 scores avoid leakage on labeled pairs
s1_all = match.score(F, R, stage=1)
oof = cross_val_predict(LogisticRegression(C=3, max_iter=5000), D[cols], y,
                        cv=StratifiedKFold(5, shuffle=True, random_state=0), method='predict_proba')[:, 1]
key_idx = F.reset_index().merge(L, on=['id1', 'id2'])['index'].values
s1_mix = s1_all.copy(); s1_mix.loc[key_idx] = oof
C2 = match.context(F, s1_mix.values)
D2 = C2.loc[key_idx]; cols2 = list(C2.columns)
for C in [0.3, 1, 3]:
    p = cross_val_predict(LogisticRegression(C=C, max_iter=5000), D2[cols2], y, cv=StratifiedKFold(5, shuffle=True, random_state=1), method='predict_proba')[:, 1]
    print('stage2', C, 'auc %.3f' % roc_auc_score(y, p), ' '.join('t%.1f f1 %.3f p %.3f r %.3f' % (t, f1_score(y, p > t), precision_score(y, p > t), recall_score(y, p > t)) for t in (0.4, 0.5, 0.6)))
lr2 = LogisticRegression(C=1, max_iter=5000).fit(D2[cols2], y)
json.dump({'intercept': float(lr2.intercept_[0]), 'coef': dict(zip(cols2, map(float, lr2.coef_[0])))},
          open(os.path.join(CACHE, 'matcher_lr2.json'), 'w'), indent=1)
print(dict(zip(cols2, np.round(lr2.coef_[0], 2))))
