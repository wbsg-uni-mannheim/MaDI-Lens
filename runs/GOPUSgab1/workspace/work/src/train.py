"""Train per-source-pair matchers on own LLM-teacher labels (train split only); saves models.
Run once (training is not part of rebuild)."""
import pickle, sys, os
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.metrics import precision_recall_fscore_support
from common import *

FEATS = ['exact', 'jac', 'contain', 'ratio', 'tsort', 'partial', 'lendiff', 'num_mismatch', 'num_conflict',
         'ydiff', 'dev', 'genre', 'csdiff', 'usdiff', 'emb', 'prefix', 'extra_a', 'extra_b', 'variant_extra', 'num_extra', 'rank_g1', 'gap_g1', 'rank_g2', 'gap_g2']
PAIRNAME = {('sales', 'metacritic'): 'sm', ('sales', 'dbpedia'): 'sd', ('metacritic', 'dbpedia'): 'md'}


def rec2group():
    G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
    return {m: rid for s in SOURCES for rid, ms in zip(G[s].rid, G[s].members) for m in ms}


def labeled(F, split, r2g):
    L = pd.read_csv(split, dtype=str)
    L['y'] = (L.label.str.upper() == 'TRUE').astype(int)
    L['g1'] = L.id1.map(r2g); L['g2'] = L.id2.map(r2g)
    L = L.groupby(['g1', 'g2'], as_index=False).y.max()
    J = L.merge(F, on=['g1', 'g2'], how='left')
    return J


LABELSETS = {'sm': ['sm'], 'db': ['sd', 'md', 'sd3', 'md3']}  # db model serves sales-dbpedia and metacritic-dbpedia
DBFEATS = [f for f in FEATS if f not in ('csdiff', 'usdiff')]


def load_split(F, names, part, r2g):
    fs = [f'{WS}/work/lab/{n}_{part}.csv' for n in names]
    fs = [f for f in fs if os.path.exists(f)]
    return pd.concat([labeled(F, f, r2g) for f in fs], ignore_index=True)


def main():
    F = pd.read_csv(f'{STATE}/features.csv', dtype={'g1': str, 'g2': str})
    r2g = rec2group()
    os.makedirs(f'{WS}/work/models', exist_ok=True)
    for pn, names in LABELSETS.items():
        Ftr = load_split(F, names, 'train', r2g); Fva = load_split(F, names, 'val', r2g)
        print(pn, 'train', len(Ftr), Ftr.y.sum(), 'unblocked', Ftr.exact.isna().sum(),
              'val', len(Fva), Fva.y.sum(), 'unblocked', Fva.exact.isna().sum())
        Ftr = Ftr.dropna(subset=['exact'])
        if pn == 'sm':
            feats = FEATS
            m = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                               l2_regularization=1.0, random_state=0)
        else:
            feats = DBFEATS
            m = RandomForestClassifier(500, min_samples_leaf=2, random_state=0, n_jobs=-1)
        m.fit(Ftr[feats], Ftr.y)
        vv = Fva.dropna(subset=['exact'])
        p = m.predict_proba(vv[feats])[:, 1]
        miss = Fva[Fva.exact.isna()].y.sum()
        best = None
        for t in np.arange(0.1, 0.95, 0.05):
            pr, rc, f1, _ = precision_recall_fscore_support(vv.y, p >= t, average='binary', zero_division=0)
            rc2 = rc * vv.y.sum() / (vv.y.sum() + miss)  # unblocked val positives count as misses
            f1b = 2 * pr * rc2 / (pr + rc2) if pr + rc2 else 0
            print(f'  t={t:.2f} P={pr:.3f} R={rc2:.3f} F1={f1b:.3f}')
            if best is None or f1b > best[1] + 1e-9:
                best = (t, f1b)
        print(pn, 'best', best)
        pickle.dump({'model': m, 'thr': float(best[0]), 'feats': feats},
                    open(f'{WS}/work/models/{pn}.pkl', 'wb'))


if __name__ == '__main__':
    main()
