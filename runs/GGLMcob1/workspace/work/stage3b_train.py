"""Stage 3b: train logistic-regression matcher on harness labels.

Reads labels from work/adl/runs/*/labels_final.csv, splits train/val with
scripts/eval_self.py, computes features for labeled pairs, trains, chooses
threshold on validation (max F1, subject to precision >= 0.9), caches
model.pkl + threshold.json for stage3.
"""
import glob, json, os, pickle, subprocess, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import read_csv

WORK = os.path.dirname(os.path.abspath(__file__))

def parse_label(v):
    if isinstance(v, int):
        return v
    v = str(v).strip().lower()
    if v in ('1', 'true', 'yes'):
        return 1
    if v in ('0', 'false', 'no', ''):
        return 0
    raise ValueError(v)

def main():
    labels = []
    for f in glob.glob(os.path.join(WORK, 'adl', 'runs', '*', 'labels_final.csv')):
        rows = read_csv(f)
        labels += [(r['id1'], r['id2'], parse_label(r['label'])) for r in rows]
        print(f, len(rows), 'positives:', sum(parse_label(r['label']) for r in rows))
    # split train/val disjoint
    tr_p = os.path.join(WORK, 'labels_train.csv')
    va_p = os.path.join(WORK, 'labels_val.csv')
    import csv as _csv
    with open(os.path.join(WORK, 'all_labels.csv'), 'w', newline='', encoding='utf-8') as fh:
        w = _csv.writer(fh)
        w.writerow(['id1', 'id2', 'label'])
        for a, b, y in labels:
            w.writerow([a, b, y])
    subprocess.run([sys.executable, 'scripts/eval_self.py', 'split',
                    '--labels', os.path.join(WORK, 'all_labels.csv'),
                    '--out-train', tr_p, '--out-val', va_p], check=True)
    X = np.load(os.path.join(WORK, 'pair_features.npy'))
    meta = [tuple(p) for p in json.load(open(os.path.join(WORK, 'pair_meta.json')))]
    idx = {p: i for i, p in enumerate(meta)}
    from sklearn.linear_model import LogisticRegression
    tr = read_csv(tr_p); va = read_csv(va_p)
    Xt, yt, missing_tr = [], [], 0
    for r in tr:
        i = idx.get((r['id1'], r['id2'])) or idx.get((r['id2'], r['id1']))
        if i is None:
            missing_tr += 1
            continue
        Xt.append(X[i]); yt.append(parse_label(r['label']))
    model = LogisticRegression(max_iter=2000, class_weight='balanced', C=1.0)
    model.fit(np.array(Xt), np.array(yt))
    print('train n=', len(yt), 'pos=', sum(yt), 'missing-from-candidates=', missing_tr)
    Xv, yv, miss = [], [], 0
    for r in va:
        i = idx.get((r['id1'], r['id2'])) or idx.get((r['id2'], r['id1']))
        if i is None:
            miss += 1
            continue
        Xv.append(X[i]); yv.append(parse_label(r['label']))
    Xv, yv = np.array(Xv), np.array(yv)
    prob = model.predict_proba(Xv)[:, 1]
    print('val n=', len(yv), 'pos=', int(yv.sum()), 'missing=', miss)
    best = None
    for thr in np.arange(0.05, 0.96, 0.01):
        pred = (prob >= thr).astype(int)
        tp = int(((pred == 1) & (yv == 1)).sum())
        fp = int(((pred == 1) & (yv == 0)).sum())
        fn = int(((pred == 0) & (yv == 1)).sum())
        p = tp / max(1, tp + fp); r = tp / max(1, tp + fn)
        f1 = 2 * p * r / max(1e-9, p + r)
        if p >= 0.9:
            if best is None or f1 > best[1]:
                best = (float(thr), f1, p, r)
    thr, f1, p, r = best if best else (0.5, 0, 0, 0)
    print(f'threshold={thr:.2f} val F1={f1:.3f} P={p:.3f} R={r:.3f}')
    with open(os.path.join(WORK, 'model.pkl'), 'wb') as fh:
        pickle.dump(model, fh)
    with open(os.path.join(WORK, 'threshold.json'), 'w') as fh:
        json.dump({'threshold': thr, 'val_f1': f1, 'val_p': p, 'val_r': r}, fh)
    # unthresholded diagnostics
    pred = (prob >= 0.5).astype(int)
    tp = int(((pred == 1) & (yv == 1)).sum())
    print('val@0.5 P=', tp / max(1, int(pred.sum())))

if __name__ == '__main__':
    main()
