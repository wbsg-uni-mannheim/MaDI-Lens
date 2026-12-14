#!/usr/bin/env python
"""Train a pair classifier from harness teacher labels and save matcher.pkl.

Label convention: entity = game on one platform, so teacher TRUE on a pair with
differing non-empty platforms is converted to FALSE (different entity).
"""
import csv, json, os, re, sys, pickle, difflib
import numpy as np
from collections import defaultdict
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pipeline import load_sources, norm_str, title_tokens, featurize, FEATNAMES

WS = os.path.dirname(BASE := os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(WS, 'work')
ADL = os.path.join(WORK, 'adl', 'runs')


def load_labels():
    pairs = []
    for run in sorted(os.listdir(ADL)):
        d = os.path.join(ADL, run)
        if not os.path.isdir(d):
            continue
        seen = set()
        for fn in ['labels_final.csv', 'labels.csv', 'active_labels_latest.csv',
                   'seed_labels.csv']:
            p = os.path.join(d, fn)
            if not os.path.exists(p):
                continue
            for r in csv.DictReader(open(p)):
                if r['label'] not in ('TRUE', 'FALSE', '1', '0'):
                    continue
                key = (r['id1'], r['id2'])
                if key in seen:
                    continue
                seen.add(key)
                y = 1 if r['label'] in ('TRUE', '1') else 0
                pairs.append((key[0], key[1], y, fn, run))
        if seen:
            print(run, '->', len(seen), 'labels')
    return pairs

def main():
    sources = load_sources()
    by_rid = {}
    for recs in sources.values():
        for r in recs:
            by_rid[r['rid']] = r
    labels = load_labels()
    X, Y, meta = [], [], []
    for a, b, y, fn, run in labels:
        r1, r2 = by_rid.get(a), by_rid.get(b)
        if not r1 or not r2:
            continue
        # entity definition: different platforms => different entity
        if r1['plat'] and r2['plat'] and r1['plat'] != r2['plat']:
            y = 0
        X.append(featurize(r1, r2)); Y.append(y); meta.append((a, b, y, fn, run))
    X, Y = np.array(X, float), np.array(Y)
    print('training set:', len(Y), 'positives:', int(Y.sum()))
    idx = np.arange(len(Y))
    tr, va = train_test_split(idx, test_size=0.3, random_state=42, stratify=Y)
    best = None
    for name, clf in [
        ('rf', RandomForestClassifier(n_estimators=400, min_samples_leaf=2,
                                      random_state=42, n_jobs=-1)),
        ('lr', LogisticRegression(max_iter=2000, C=1.0)),
    ]:
        clf.fit(X[tr], Y[tr])
        p = clf.predict_proba(X[va])[:, 1]
        # pick threshold: highest recall with precision >= 0.98 (false merges
        # corrupt fused values, so precision dominates)
        best_t, best_metric = 0.5, -1
        for t in np.arange(0.05, 0.95, 0.025):
            pred = (p >= t).astype(int)
            tp = ((pred == 1) & (Y[va] == 1)).sum()
            fp = ((pred == 1) & (Y[va] == 0)).sum()
            fn = ((pred == 0) & (Y[va] == 1)).sum()
            pr = tp / (tp + fp) if tp + fp else 1.0
            rc = tp / (tp + fn) if tp + fn else 0.0
            if pr >= 0.98 and rc > best_metric:
                best_t, best_metric = t, rc
        if best_metric < 0:  # no threshold reaches the target: use best F1
            for t in np.arange(0.05, 0.95, 0.025):
                pred = (p >= t).astype(int)
                tp = ((pred == 1) & (Y[va] == 1)).sum()
                fp = ((pred == 1) & (Y[va] == 0)).sum()
                fn = ((pred == 0) & (Y[va] == 1)).sum()
                f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0
                if f1 > best_metric:
                    best_t, best_metric = t, f1
        pred = (p >= best_t).astype(int)
        acc = (pred == Y[va]).mean()
        print(f'{name}: thr={best_t:.2f} val_acc={acc:.3f} metric={best_metric:.3f}')
        if best is None or best_metric > best[1]:
            best = (name, best_metric, best_t, clf)
    name, f1, thr, clf = best
    print('selected', name, 'F1', f1, 'threshold', thr)
    with open(os.path.join(WORK, 'matcher.pkl'), 'wb') as f:
        pickle.dump({'model': clf, 'threshold': float(thr),
                     'features': FEATNAMES, 'kind': name}, f)
    # dump labeled feature table for inspection
    with open(os.path.join(WORK, 'labeled_features.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'label', 'src'] + FEATNAMES)
        for (a, b, y, fn, run), x in zip(meta, X):
            w.writerow([a, b, y, run] + [round(float(v), 4) for v in x])

if __name__ == '__main__':
    main()
