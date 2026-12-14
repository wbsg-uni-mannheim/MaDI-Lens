"""Compute pair features for every blocking candidate -> work/pair_features.csv"""
import csv, sys
sys.path.insert(0, 'work/scripts')
from features import fe

cands = list(csv.DictReader(open('submission/blocking/candidates.csv')))
out, fnames = [], None
for c in cands:
    f = fe(c['id1'], c['id2'])
    if fnames is None: fnames = list(f.keys())
    out.append([c['id1'], c['id2']] + [f[k] for k in fnames])
with open('work/pair_features.csv', 'w', newline='') as fo:
    w = csv.writer(fo); w.writerow(['id1', 'id2'] + fnames); w.writerows(out)
print('features for', len(out), 'pairs')
