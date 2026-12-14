"""Stage 4+5: pairwise matching (two-view co-training, no external labels) and 1:1 / clustering.

View A = title / artist / date / country / duration features.
View B = tracklist features.
Model A is trained on labels derived from view B (distinctive tracklist overlap), model B is trained on
labels derived from model A's confident predictions. Scores are combined naive-Bayes style.
"""
import os
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import KFold
from common import *

FA = ['ts', 't_ratio', 't_set', 't_core', 't_exact', 't_numdiff', 'artist', 'dur_rel', 'date_eq', 'year_eq',
      'country_eq', 'p_dl', 'p_dm', 'p_lm']
FB = ['tr_min', 'tr_max', 'tr_exact', 'tr_wcov', 'tr_info', 'tr_n', 'ntr_eq', 'p_dl', 'p_dm', 'p_lm']
THRESH = 0.5


def src_of(i):
    return {'discogs': 'discogs', 'lastFM': 'lastfm', 'mbrainz': 'musicbrainz'}[i.split('_')[0]]


MODELS = {}
TRAIN = False


def oof_predict(X, y, mask, Xall, seed=0):
    """Fit on labelled rows (5-fold, out-of-fold for labelled rows), predict all rows.
    In rebuild mode the fold models are loaded from the cache instead of being trained."""
    pred = np.zeros(len(Xall))
    idx = np.where(mask)[0]
    kf = KFold(5, shuffle=True, random_state=seed)
    fold_of = np.full(len(Xall), -1)
    for f, (_, te) in enumerate(kf.split(idx)):
        fold_of[idx[te]] = f
    models = []
    for f in range(5):
        tr = idx[fold_of[idx] != f]
        if TRAIN:
            m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.1, max_leaf_nodes=31,
                                               l2_regularization=1.0, random_state=seed)
            m.fit(X[tr], y[tr])
            MODELS[(seed, f)] = m
        else:
            m = MODELS[(seed, f)]
        models.append(m)
        te = idx[fold_of[idx] == f]
        pred[te] = m.predict_proba(X[te])[:, 1]
    unl = np.where(~mask)[0]
    if len(unl):
        pred[unl] = np.mean([m.predict_proba(Xall[unl])[:, 1] for m in models], axis=0)
    return pred


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def score(F):
    F = F.copy()
    F['ts'] = np.maximum(F.t_ratio, F.t_core)
    p = F.id1.str.split('_').str[0] + '-' + F.id2.str.split('_').str[0]
    F['p_dl'] = (p == 'discogs-lastFM').astype(float)
    F['p_dm'] = (p == 'discogs-mbrainz').astype(float)
    F['p_lm'] = (p == 'lastFM-mbrainz').astype(float)
    XA, XB = F[FA].values, F[FB].values
    has_tr = F.tr_min.notna().values

    # labels from the track view: distinctive tracklists agree / clearly disagree
    posB = has_tr & (F.tr_wcov >= 0.9).values & (F.tr_info >= 12).values & (F.tr_n >= 2).values
    negB = has_tr & (F.tr_wcov <= 0.2).values & (F.tr_max < 0.5).values
    mA = posB | negB
    print('view-B labels: pos', posB.sum(), 'neg', negB.sum())
    pA = oof_predict(XA, posB.astype(int), mA, XA, seed=1)

    # labels from the title/artist view for the track model
    posA = has_tr & (pA >= 0.95)
    negA = has_tr & (pA <= 0.05)
    mB = posA | negA
    print('view-A labels: pos', posA.sum(), 'neg', negA.sum())
    pB = np.full(len(F), np.nan)
    sub = np.where(has_tr)[0]
    pB_sub = oof_predict(XB[sub], posA[sub].astype(int), mB[sub], XB[sub], seed=2)
    pB[sub] = pB_sub
    priorB = posA[mB].mean()
    llr = np.clip(logit(np.nan_to_num(pB, nan=0.5)) - logit(priorB), -8, 3)
    z = logit(pA) + np.where(has_tr, llr, 0.0)
    F['pA'], F['pB'] = pA, pB
    F['score'] = 1 / (1 + np.exp(-z))
    F['decision'] = (F.score >= THRESH).astype(int)
    return F


def one_to_one_and_cluster(S):
    """Greedy 1:1 per source pair, then union edges in score order while each cluster keeps at most one
    record per source."""
    S = S[S.decision == 1].sort_values('score', ascending=False)
    used = set()
    keep = []
    for r in S.itertuples(index=False):
        if (r.id1, src_of(r.id2)) in used or (r.id2, src_of(r.id1)) in used:
            continue
        used.add((r.id1, src_of(r.id2)))
        used.add((r.id2, src_of(r.id1)))
        keep.append(r)
    parent, members = {}, {}

    def find(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x
    acc = []
    for r in keep:
        a, b = find(r.id1), find(r.id2)
        ma = members.get(a, {src_of(r.id1): r.id1})
        mb = members.get(b, {src_of(r.id2): r.id2})
        if a == b:
            acc.append(r)
            continue
        if set(ma) & set(mb):
            continue
        parent[b] = a
        members[a] = {**ma, **mb}
        members.pop(b, None)
        acc.append(r)
    return pd.DataFrame(acc)[['id1', 'id2', 'score']]


if __name__ == '__main__':
    import pickle, sys
    TRAIN = '--train' in sys.argv
    mpath = os.path.join(WS, 'work', 'models', 'matcher_models.pkl')
    if not TRAIN:
        MODELS.update(pickle.load(open(mpath, 'rb')))
    F = pd.read_pickle(os.path.join(CACHE, 'features.pkl'))
    S = score(F)
    if TRAIN:
        os.makedirs(os.path.dirname(mpath), exist_ok=True)
        pickle.dump(MODELS, open(mpath, 'wb'))
    S[['id1', 'id2', 'score', 'pA', 'pB', 'decision'] + FA + FB].to_pickle(os.path.join(CACHE, 'scored.pkl'))
    out = S[['id1', 'id2', 'score', 'decision']].copy()
    out['score'] = out.score.round(6)
    write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
    C = one_to_one_and_cluster(S)
    C['score'] = C.score.round(6)
    write_csv(C, os.path.join(SUB, 'correspondences.csv'))
    pair = S.id1.str[:3] + '-' + S.id2.str[:3]
    print('decisions by pair', S[S.decision == 1].groupby(pair[S.decision == 1]).size().to_dict())
    print('correspondences', len(C), C.groupby(C.id1.str[:3] + '-' + C.id2.str[:3]).size().to_dict())
