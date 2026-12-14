"""Train a matcher on pooled ADL labels; pick threshold on validation."""
import csv, glob, json, sys
import numpy as np

import pandas as pd
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression

feats = pd.read_csv('work/pair_features.csv', dtype={'id1': str, 'id2': str})
feat_index = {(a, b): i for i, (a, b) in enumerate(zip(feats['id1'], feats['id2']))}
FN = [c for c in feats.columns if c not in ('id1', 'id2')]
X_all = feats[FN].values

# pool labels
lab = []
for f in glob.glob('work/adl/runs/*/labels_final.csv'):
    df = pd.read_csv(f, dtype=str)
    lab.append(df[['id1', 'id2', 'label']])
lab = pd.concat(lab, ignore_index=True)
lab['y'] = (lab['label'] == 'TRUE').astype(int)
# dedupe (a pair may appear in multiple runs)
key = [tuple(sorted([a, b])) for a, b in zip(lab['id1'], lab['id2'])]
lab['key'] = key
lab = lab.drop_duplicates('key')
# align with features
idx, y = [], []
for i, (a, b) in enumerate(lab['key']):
    if (a, b) in feat_index:
        idx.append(feat_index[(a, b)]); y.append(lab['y'].iloc[i])
idx = np.array(idx); y = np.array(y)
X = X_all[idx]
print('labeled pairs matched to features:', len(y), 'positives:', y.sum())

rng = np.random.RandomState(42)
perm = rng.permutation(len(y))
n_tr = int(0.7 * len(y))
tr, va = perm[:n_tr], perm[n_tr:]
Xtr, ytr = X[tr], y[tr]
Xva, yva = X[va], y[va]
print('train', len(ytr), ytr.sum(), 'val', len(yva), yva.sum())

models = {
    'gbm': GradientBoostingClassifier(n_estimators=300, max_depth=3, learning_rate=0.08, random_state=0),
    'rf': RandomForestClassifier(n_estimators=500, min_samples_leaf=2, random_state=0, n_jobs=-1),
    'lr': LogisticRegression(max_iter=2000),
}
best = None
for name, m in models.items():
    m.fit(Xtr, ytr)
    p = m.predict_proba(Xva)[:, 1]
    # best F1 over thresholds
    order = np.argsort(-p)
    tp = cum = 0
    bestf1 = 0; bt = 0.5
    ys = yva[order]
    for k in range(1, len(ys) + 1):
        tp += ys[k-1]
        fp = k - tp
        f1 = 2 * tp / (k + ys.sum() if (k + ys.sum()) else 1)
        prec = tp / k; rec = tp / ys.sum()
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0
        if f1 > bestf1: bestf1, bt = f1, p[order][k-1]
    acc = ((p > bt).astype(int) == yva).mean()
    print(f'{name}: val F1={bestf1:.4f} thr={bt:.3f} acc@thr={acc:.4f}')
    if best is None or bestf1 > best[1]: best = (name, bestf1, bt, m)
print('best:', best[0], best[1], best[2])

name, f1, thr, model = best
model.fit(X, y)  # refit on all labeled pairs for final use
import pickle
pickle.dump({'model': model, 'features': FN, 'threshold': float(thr), 'name': name},
            open('work/match_model.pkl', 'wb'))
print('saved work/match_model.pkl')
imp = getattr(model, 'feature_importances_', None)
if imp is not None:
    for i in np.argsort(-imp)[:12]: print('  ', FN[i], round(float(imp[i]), 3))
