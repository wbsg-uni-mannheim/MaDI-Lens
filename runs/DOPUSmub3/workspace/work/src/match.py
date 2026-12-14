"""Stage 4+5: scoring, thresholding, 1:1 assignment per source pair, conflict-free clustering."""
import sys
import numpy as np, pandas as pd
from score import score
from common import SUB, CACHE, write_csv

T = float(sys.argv[1]) if len(sys.argv) > 1 else 0.80


def src_of(r):
    return 'discogs' if r.startswith('discogs') else ('lastfm' if r.startswith('lastFM') else 'musicbrainz')


def run(T, write=True):
    f = pd.read_pickle(f'{CACHE}/features.pkl')
    f['score'] = score(f).round(4)
    f['decision'] = (f.score >= T).astype(int)
    if write:
        write_csv(f[['id1', 'id2', 'score', 'decision']], f'{SUB}/matching/scored_pairs.csv')
    # greedy 1:1 per source pair
    acc = f[f.decision == 1].sort_values('score', ascending=False)
    used, keep = set(), []
    for i, a, b in zip(acc.index, acc.id1, acc.id2):
        if a in used or b in used:
            continue
        used.add(a); used.add(b)  # ids are globally unique, used per pair type below
        keep.append(i)
    # used must be per pair type: redo per pair
    keep = []
    for p, g in acc.groupby('pair'):
        u = set()
        for i, a, b in zip(g.index, g.id1, g.id2):
            if a in u or b in u:
                continue
            u.add(a); u.add(b); keep.append(i)
    e = acc.loc[keep].sort_values('score', ascending=False)
    # union-find, no two records of same source in a cluster
    parent, members = {}, {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    final = []
    for i, a, b in zip(e.index, e.id1, e.id2):
        ra, rb = find(a), find(b)
        ma, mb = members.get(ra, {src_of(a)}), members.get(rb, {src_of(b)})
        if ra == rb:
            final.append(i); continue
        if ma & mb:
            continue
        parent[rb] = ra
        members[ra] = ma | mb
        final.append(i)
    corr = e.loc[final, ['id1', 'id2', 'score']]
    return f, corr, find


if __name__ == '__main__':
    f, corr, find = run(T)
    write_csv(corr, f'{SUB}/correspondences.csv')
    print('accepted pairs', (f.decision == 1).sum(), 'correspondences', len(corr))
    print(corr.assign(p=f.loc[corr.index, 'pair']).p.value_counts())
