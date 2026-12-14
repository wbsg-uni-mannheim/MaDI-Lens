"""Train the pair classifier on self-generated pseudo labels (NOT run by rebuild.sh; output is cached).

Pseudo labels come from manufacturer part numbers found in titles / MPN fields:
  positive = the two records share a strong part-number code (code rel == 2)
  negative = both carry strong codes of the same numbering scheme that differ (code rel == -1)
Pairs with hard specification conflicts are excluded (they are handled by rules).
The code relation itself is not a model feature.
"""
import os, json
import numpy as np, xgboost as xgb
from sklearn.model_selection import cross_val_predict
from sklearn.metrics import roc_auc_score
from prep import prepare, STOP, CACHE
from pairs import block, features, FEATS, hard, no_evidence

if __name__ == '__main__':
    recs, E, strong, idf = prepare()
    cands, S = block(recs, E, strong)
    F = [features(recs[i], recs[j], S, strong, idf, STOP) for i, j in cands]
    # negatives whose titles show no difference at all once part numbers are masked cannot be learned from titles;
    # they are dropped so the model does not learn to distrust indistinguishable pairs
    idx = [k for k, f in enumerate(F) if not hard(f) and (f['code'] == 2 or (f['code'] == -1 and not no_evidence(f)))]
    X = np.array([[F[k][c] for c in FEATS] for k in idx], dtype=float)
    y = np.array([F[k]['code'] == 2 for k in idx]).astype(int)
    params = dict(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
                  random_state=0)
    p = cross_val_predict(xgb.XGBClassifier(**params), X, y, cv=5, method='predict_proba')[:, 1]
    auc = roc_auc_score(y, p)
    acc = ((p >= 0.5) == y).mean()
    print('pseudo-label pairs', len(y), 'pos rate', y.mean(), 'cv AUC', round(auc, 4), 'cv acc', round(acc, 4))
    m = xgb.XGBClassifier(**params).fit(X, y)
    m.save_model(os.path.join(CACHE, 'pair_model.json'))
    json.dump({'n': int(len(y)), 'pos': int(y.sum()), 'cv_auc': auc, 'cv_acc': acc, 'feats': FEATS},
              open(os.path.join(CACHE, 'pair_model_meta.json'), 'w'), indent=1)
