"""Stage 5: greedy one-to-one + source-consistent clustering (at most one record per source per entity)."""
import os
import numpy as np, pandas as pd
from common import *

def main():
    S = pd.read_csv(os.path.join(SUB, 'matching', 'scored_pairs.csv'), dtype={'id1': str, 'id2': str})
    S = S[S.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
    N = load_norm()
    ids = [r for s in SOURCES for r in N[s].record_id]
    src = {r: r.rsplit('-', 1)[0] for r in ids}
    parent = {r: r for r in ids}
    members = {r: {src[r]: r} for r in ids}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    acc = []
    for a, b, sc in zip(S.id1, S.id2, S.score):
        ra, rb = find(a), find(b)
        if ra == rb:
            # already in same cluster through a third record: keep edge if consistent
            if members[ra].get(src[a]) == a and members[ra].get(src[b]) == b:
                acc.append((a, b, sc))
            continue
        if set(members[ra]) & set(members[rb]):
            continue
        parent[rb] = ra
        members[ra].update(members.pop(rb))
        acc.append((a, b, sc))
    write_csv(pd.DataFrame(acc, columns=['id1', 'id2', 'score']), os.path.join(SUB, 'correspondences.csv'))
    rows = []
    for r in ids:
        root = find(r)
        rows.append((r, src[r], root))
    M = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
    # stable cluster id: smallest member id
    M['cluster_id'] = 'c_' + M.groupby('root').record_id.transform('min')
    M = M.drop(columns='root')
    M.to_csv(os.path.join(CACHE, 'membership.csv'), index=False)
    print('accepted edges', len(acc), 'clusters', M.cluster_id.nunique(),
          M.groupby('cluster_id').size().value_counts().sort_index().to_dict())

if __name__ == '__main__':
    main()
