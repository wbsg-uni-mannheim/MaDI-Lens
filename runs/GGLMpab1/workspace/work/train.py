#!/usr/bin/env python
"""Train a gradient-boosted matcher on ADL teacher labels.

Inputs: work/labels/<run>/labels csv (id1,id2,label) for each source pair,
work/pairs_features.npz, submission/blocking/candidates.csv.
Outputs: work/match_model.joblib (+ .meta.json with threshold), and a
validation report printed to stdout.
"""
import csv, glob, json, os, sys
import numpy as np
import joblib
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import precision_recall_curve

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")

FEATS = ["jt", "jac_a", "yr_eq", "yr_abs", "pg_eq", "vol_eq", "iss_eq",
         "jacc_j", "both_pages", "type_c", "jmatch"]


def main():
    # gather labels from adl runs
    label_files = glob.glob(os.path.join(WORK, "adl", "runs", "*", "labels.csv")) + \
                  glob.glob(os.path.join(WORK, "labels_", "*")) + \
                  glob.glob(os.path.join(WORK, "adl", "runs", "*", "*", "labels.csv"))
    pairs = {}
    for p in glob.glob(os.path.join(WORK, "adl", "runs", "*")):
        for f in glob.glob(os.path.join(p, "*.csv")) + glob.glob(os.path.join(p, "**", "*.csv")):
            base = os.path.basename(f)
            if "label" in base:
                label_files.append(f)
    label_files = sorted(set(label_files))
    print("label files:", label_files)
    labeled = {}
    for f in label_files:
        with open(f) as fh:
            r = csv.DictReader(fh)
            if not {"id1", "id2", "label"} <= set(r.fieldnames or []):
                continue
            for row in r:
                key = tuple(sorted((row["id1"], row["id2"])))
                try:
                    y = int(row["label"])
                except ValueError:
                    continue
                labeled[key] = y
    print("labeled pairs:", len(labeled), "positives:", sum(labeled.values()))

    F = np.load(os.path.join(WORK, "pairs_features.npz"))
    with open(os.path.join(ROOT, "submission", "blocking", "candidates.csv")) as f:
        r = csv.reader(f); next(r)
        ids = [(row[0], row[1]) for row in r]
    pos_of = {p: i for i, p in enumerate(ids)}
    X, y = [], []
    for key, lab in labeled.items():
        i = pos_of.get(key)
        if i is None:
            continue
        X.append([float(F[k][i]) for k in FEATS])
        y.append(lab)
    X = np.array(X, dtype=np.float32); y = np.array(y)
    print("trainable:", len(y), "pos:", int(y.sum()))
    rng = np.random.RandomState(0)
    perm = rng.permutation(len(y))
    n_val = max(1, len(y) // 4)
    va, tr = perm[:n_val], perm[n_val:]
    clf = HistGradientBoostingClassifier(random_state=0, max_iter=300)
    clf.fit(X[tr], y[tr])
    p = clf.predict_proba(X[va])[:, 1]
    prec, rec, thr = precision_recall_curve(y[va], p)
    # pick threshold maximizing F1
    f1 = 2 * prec[:-1] * rec[:-1] / np.maximum(prec[:-1] + rec[:-1], 1e-9)
    k = int(np.argmax(f1))
    t = float(thr[k])
    print(f"validation: precision={prec[k]:.3f} recall={rec[k]:.3f} f1={f1[k]:.3f} thr={t:.3f}")
    joblib.dump(clf, os.path.join(WORK, "match_model.joblib"))
    with open(os.path.join(WORK, "match_model.joblib.meta.json"), "w") as f:
        json.dump({"threshold": t, "features": FEATS}, f)
    print("saved work/match_model.joblib")


if __name__ == "__main__":
    main()
