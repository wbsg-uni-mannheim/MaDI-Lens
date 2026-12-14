"""Train the pairwise matcher (NOT part of rebuild.sh). Uses the train split of
our LLM-teacher labels, picks the threshold on the validation split, and saves
work/model.pkl. Labels: work/labels_train.csv / work/labels_val.csv."""
import os, pickle, sys
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import precision_recall_fscore_support

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from block import load, SRCS, W
from features import feats_for

FEATS = ['pt', 'emb', 't_ratio', 't_tsr', 't_tsort', 't_part', 't_eq', 't_lev', 'a_ratio', 'a_tsr', 'a_abbr', 'a_eq',
         'date_eq', 'year_diff', 'md_eq', 'month_eq', 'day_diff', 'prec_min', 'cty_eq', 'cty_market', 'dur_abs', 'dur_rel', 'tr_jacc', 'tr_wjacc', 'tr_first',
         'ntr1', 'ntr2', 'ntr_diff', 'rk_id1', 'gap_id1', 'nexact_id1', 'rk_id2', 'gap_id2', 'nexact_id2']


def src_of(i):
    return 'discogs' if i.startswith('discogs_') else 'lastfm' if i.startswith('lastFM_') else 'musicbrainz'


ORDER = {'musicbrainz': 0, 'lastfm': 1, 'discogs': 2}


def orient(df):
    """id1 from the earlier source of (musicbrainz, lastfm, discogs)."""
    s1, s2 = df.id1.map(src_of), df.id2.map(src_of)
    sw = s1.map(ORDER) > s2.map(ORDER)
    df.loc[sw, ['id1', 'id2']] = df.loc[sw, ['id2', 'id1']].values
    df['pair'] = df.id1.map(src_of) + '-' + df.id2.map(src_of)
    return df


def attach(lab, F):
    """Features for labelled pairs: from the candidate feature table where
    available (keeps context features consistent), else computed directly."""
    lab = orient(lab.copy())
    m = lab.merge(F, on=['id1', 'id2', 'pair'], how='left', indicator=True)
    miss = m[m._merge == 'left_only'][['id1', 'id2', 'pair', 'label']]
    m = m[m._merge == 'both'].drop(columns='_merge')
    m['in_cand'] = 1
    if len(miss):
        d = load(); emb = {s: np.load(os.path.join(W, 'emb', s + '.npy')) for s in SRCS}
        fm = feats_for(miss[['id1', 'id2', 'pair']], d, emb)
        # context features for out-of-candidate pairs are unknown
        for c in ['rk_id1', 'gap_id1', 'nexact_id1', 'rk_id2', 'gap_id2', 'nexact_id2']:
            fm[c] = np.nan
        fm = fm.merge(miss, on=['id1', 'id2', 'pair'])
        fm['in_cand'] = 0
        m = pd.concat([m, fm], ignore_index=True)
    return m


def main():
    F = pd.read_pickle(os.path.join(W, 'feats.pkl'))
    tr = attach(pd.read_csv(os.path.join(W, 'labels_train.csv')), F)
    va = attach(pd.read_csv(os.path.join(W, 'labels_val.csv')), F)
    print('train', tr.label.value_counts().to_dict(), 'val', va.label.value_counts().to_dict())
    print('labelled positives inside candidates (optimistic):', tr[tr.label == 1].in_cand.mean(), va[va.label == 1].in_cand.mean())
    clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                         min_samples_leaf=10, l2_regularization=1.0, random_state=0)
    clf.fit(tr[FEATS], tr.label)
    va = va.reset_index(drop=True)
    va['p'] = clf.predict_proba(va[FEATS])[:, 1]
    best = None
    for t in np.arange(0.1, 0.95, 0.05):
        p, r, f, _ = precision_recall_fscore_support(va.label, va.p >= t, average='binary', zero_division=0)
        print(f'thr {t:.2f} P {p:.3f} R {r:.3f} F1 {f:.3f}')
        if best is None or f > best[1]:
            best = (t, f)
    for pair, g in va.groupby('pair'):
        p, r, f, _ = precision_recall_fscore_support(g.label, g.p >= best[0], average='binary', zero_division=0)
        print(pair, len(g), int(g.label.sum()), f'P {p:.3f} R {r:.3f} F1 {f:.3f}')
    va.to_csv(os.path.join(W, 'val_scored.csv'), index=False)
    # threshold after source-exclusive greedy clustering, judged on val labels
    from fuse import cluster
    F['score'] = clf.predict_proba(F[FEATS])[:, 1]
    vk = set(zip(va.id1, va.id2))
    best2 = None
    for t in [0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6]:
        acc, find, parent = cluster(F.assign(decision=(F.score >= t).astype(int)))
        same = [find(a) == find(b) if a in parent and b in parent else False for a, b in zip(va.id1, va.id2)]
        pr = np.array(same)
        p, r, f, _ = precision_recall_fscore_support(va.label, pr, average='binary', zero_division=0)
        per = {pair: round(precision_recall_fscore_support(g.label, pr[g.index], average='binary', zero_division=0)[2], 3)
               for pair, g in va.reset_index(drop=True).groupby('pair')}
        print(f'clustered thr {t:.2f} P {p:.3f} R {r:.3f} F1 {f:.3f}', per, 'edges', len(acc))
        if best2 is None or f > best2[1]:
            best2 = (t, f)
    best = best2
    pickle.dump({'model': clf, 'feats': FEATS, 'thr': float(best[0])}, open(os.path.join(W, 'model.pkl'), 'wb'))
    print('saved threshold', best)


if __name__ == '__main__':
    main()
