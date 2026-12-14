import csv, numpy as np, sys

ids = []
with open('work/pair_ids.csv', newline='') as fh:
    for r in csv.DictReader(fh):
        ids.append((r['id1'], r['id2']))
X = np.load('work/pair_features.npy')
assert len(ids) == len(X)

# ---- train on labels (pooled across source pairs) ----
import pandas as pd
lab = pd.concat([pd.read_csv(p) for p in sys.argv[1:]], ignore_index=True)
pos = lab[lab.label==True] if lab.label.dtype==bool else lab[lab.label.astype(str).str.lower().isin(['true','1','1.0'])]
neg = lab[~lab.index.isin(pos.index)]
print('labels total', len(lab), 'pos', len(pos))

lid = {}
for i, (a, b) in enumerate(ids):
    lid[(a, b)] = i
    lid[(b, a)] = i
yi = []
yl = []
for _, r in lab.iterrows():
    k = (str(r.id1), str(r.id2))
    if k in lid:
        yi.append(lid[k]); yl.append(1 if str(r.label).lower() in ('true','1','1.0') else 0)
yi = np.array(yi); yl = np.array(yl)
print('matched to candidates:', len(yi))

from sklearn.model_selection import train_test_split
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import f1_score, precision_score, recall_score
tr_x, va_x, tr_y, va_y = train_test_split(X[yi], yl, test_size=0.25, random_state=0, stratify=yl)
clf = RandomForestClassifier(n_estimators=400, min_samples_leaf=3, random_state=0, n_jobs=-1)
clf.fit(tr_x, tr_y)
pv = clf.predict_proba(va_x)[:, 1]
best = None
for t in [i/20 for i in range(4,20)]:
    f1 = f1_score(va_y, pv >= t)
    print(f't={t} F1={f1:.3f} P={precision_score(va_y, pv>=t, zero_division=0):.3f} R={recall_score(va_y, pv>=t, zero_division=0):.3f}')
    if best is None or f1 > best[1]: best = (t, f1)
t = best[0]
print('threshold', t)

# train final model on all labels
clf.fit(X[yi], yl)
proba = clf.predict_proba(X)[:, 1]
dec = (proba >= t).astype(int)

with open('submission/matching/scored_pairs.csv.tmp','w',newline='') as fh:
    w = csv.writer(fh); w.writerow(['id1','id2','score','decision'])
    for (a, b), p, d in zip(ids, proba, dec):
        w.writerow([a, b, f'{p:.4f}', d])
import os
os.replace('submission/matching/scored_pairs.csv.tmp','submission/matching/scored_pairs.csv')

np.save('work/proba.npy', proba)
with open('work/threshold.txt','w') as fh: fh.write(str(t))
with open('work/pair_scores_all.csv.tmp','w',newline='') as fh:
    w = csv.writer(fh); w.writerow(['id1','id2','score'])
    for (a, b), p in zip(ids, proba):
        w.writerow([a, b, f'{p:.4f}'])
os.replace('work/pair_scores_all.csv.tmp','work/pair_scores_all.csv')
print('scored', len(ids), 'accepted', int(dec.sum()))
