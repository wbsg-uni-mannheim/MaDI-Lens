"""Stage 4: clustering of accepted 1:1 edges (max one record per source per cluster) and attribute fusion."""
import os, json
import numpy as np, pandas as pd
from common import *

# source priority per attribute (first non-empty wins; agreeing members are recorded in provenance)
PRIORITY = {
    'name': ['forbes', 'dbpedia', 'fullcontact'],
    'founded': ['dbpedia', 'fullcontact'],
    'country': ['forbes', 'dbpedia', 'fullcontact'],
    'city': ['dbpedia', 'fullcontact'],
    'industry': ['forbes', 'dbpedia'],
    'assets': ['forbes', 'dbpedia'],
    'revenue': ['forbes', 'dbpedia'],
    'keypeople': ['dbpedia', 'fullcontact'],
}


def cluster(M, recs):
    parent = {r: r for r in recs}
    srcs = {r: {s} for r, s in recs.items()}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    accepted = []
    for r in M.sort_values('score', ascending=False).itertuples():
        a, b = find(r.id1), find(r.id2)
        if a == b:
            accepted.append(r.Index); continue
        if srcs[a] & srcs[b]:
            continue  # would put two records of one source into one entity
        parent[b] = a; srcs[a] |= srcs[b]; accepted.append(r.Index)
    return {r: find(r) for r in recs}, M.loc[accepted]


def main():
    N = {s: pd.read_pickle(os.path.join(CACHE, f'norm_{s}.pkl')) for s in SOURCES}
    M = pd.read_pickle(os.path.join(CACHE, 'matches_1to1.pkl'))
    recs = {rid: s for s in SOURCES for rid in N[s].record_id}
    root, acc = cluster(M, recs)
    write_csv(acc[['id1', 'id2', 'score']].round(6), os.path.join(SUB, 'correspondences.csv'))
    # stable cluster ids
    roots = sorted(set(root.values()), key=lambda r: (SOURCES.index(recs[r]), r))
    cid = {r: f'c{i:06d}' for i, r in enumerate(roots)}
    mem = pd.DataFrame({'record_id': list(root), 'source': [recs[r] for r in root], 'cluster_id': [cid[root[r]] for r in root]})
    write_csv(mem, os.path.join(SUB, 'membership.csv'))
    rows = {rid: (s, row) for s in SOURCES for rid, row in zip(N[s].record_id, N[s].to_dict('records'))}
    fused, prov = [], []
    for c, G in mem.groupby('cluster_id'):
        bysrc = {s: rows[r][1] for r, s in zip(G.record_id, G.source)}
        out = {'_id': c, 'id': c}
        for att in ATTRS:
            val = ''
            for s in PRIORITY[att]:
                if s in bysrc and bysrc[s][att]:
                    val = bysrc[s][att]; break
            out[att] = val
            if val:
                prov.append((c, att, '|'.join(bysrc[s]['record_id'] for s in bysrc if bysrc[s][att] == val)))
        fused.append(out)
    write_csv(pd.DataFrame(fused)[['_id', 'id'] + ATTRS], os.path.join(SUB, 'fused.csv'))
    write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
    print('clusters', len(fused), 'sizes', mem.groupby('cluster_id').size().value_counts().to_dict(), 'edges', len(acc))


if __name__ == '__main__':
    main()
