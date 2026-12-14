"""Stage 5+6: clustering (source-exclusive greedy union) and fusion.
Writes correspondences.csv, membership.csv, fused.csv, fusion/provenance.csv."""
import json, os, sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from block import W, SUB, SRCS, key

ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
PRIO = {'discogs': 0, 'musicbrainz': 1, 'lastfm': 2}   # least -> most noisy for text fields
DUR_PRIO = {'discogs': 0, 'musicbrainz': 1, 'lastfm': 2}  # MB agrees with discogs far more often than lastfm


def src_of(i):
    return 'discogs' if i.startswith('discogs_') else 'lastfm' if i.startswith('lastFM_') else 'musicbrainz'


def write(df, rel):
    p = os.path.join(SUB, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    df.to_csv(p + '.tmp', index=False)
    os.replace(p + '.tmp', p)


def cluster(S):
    """Greedy by descending score: accept an edge unless it would put two
    records of the same source into one cluster (each source lists one
    record per release)."""
    parent, srcs = {}, {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    acc = []
    E = S[S.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
    for a, b, sc in zip(E.id1, E.id2, E.score):
        for x in (a, b):
            if x not in parent:
                parent[x] = x; srcs[x] = {src_of(x)}
        ra, rb = find(a), find(b)
        if ra == rb:
            acc.append((a, b, sc)); continue
        if srcs[ra] & srcs[rb]:
            continue
        parent[rb] = ra; srcs[ra] |= srcs[rb]
        acc.append((a, b, sc))
    return pd.DataFrame(acc, columns=['id1', 'id2', 'score']), find, parent


def pick(vals, prio):
    """vals: list of (source, record_id, value) with non-empty value."""
    vals = sorted(vals, key=lambda v: (prio[v[0]], v[1]))
    return vals[0] if vals else None


def fuse_cluster(members, rec):
    out, prov = {}, {}
    for a in ['name', 'artist', 'release-country', 'label', 'genre', 'tracks']:
        v = pick([(s, r, rec[s].at[r, a]) for s, r in members if rec[s].at[r, a] != ''], PRIO)
        if v:
            out[a] = v[2]
            prov[a] = [r for s, r in members if rec[s].at[r, a] != '' and
                       (key(rec[s].at[r, a]) == key(v[2]) if a != 'tracks' else rec[s].at[r, a] == v[2])]
    # release-date: prefer a full-precision date that is not a Jan-01 year placeholder
    ds = [(s, r, rec[s].at[r, 'release-date'], int(rec[s].at[r, 'date_prec'] or 0)) for s, r in members
          if rec[s].at[r, 'release-date'] != '']
    if ds:
        def rank(x):
            s, r, d, pr = x
            full = pr == 10 and not d.endswith('-01-01')
            return (0 if full else 1 if pr == 10 else 2, PRIO[s], r)
        best = sorted(ds, key=rank)[0]
        out['release-date'] = best[2]
        prov['release-date'] = [x[1] for x in ds if x[2] == best[2]]
    # duration: value supported by two sources within 5 s, else source priority
    du = [(s, r, int(rec[s].at[r, 'duration'])) for s, r in members if rec[s].at[r, 'duration'] != '']
    if du:
        chosen = None
        for s, r, v in sorted(du, key=lambda x: (DUR_PRIO[x[0]], x[1])):
            if sum(abs(v - w) <= 5 for _, _, w in du) >= 2:
                chosen = (s, r, v); break
        if chosen is None:
            chosen = sorted(du, key=lambda x: (DUR_PRIO[x[0]], x[1]))[0]
        out['duration'] = str(chosen[2])
        prov['duration'] = [r for s, r, w in du if abs(w - chosen[2]) <= 5]
    return out, prov


def main():
    rec = {s: pd.read_csv(os.path.join(W, 'clean', s + '.csv'), dtype=str, keep_default_na=False).set_index('record_id', drop=False)
           for s in SRCS}
    S = pd.read_pickle(os.path.join(W, 'scored.pkl'))
    acc, find, parent = cluster(S)
    write(acc, 'correspondences.csv')
    groups = {}
    for s in SRCS:
        for r in rec[s].index:
            root = find(r) if r in parent else r
            groups.setdefault(root, []).append((s, r))
    mem, fused, prov = [], [], []
    for root, members in groups.items():
        members = sorted(members, key=lambda m: (PRIO[m[0]], m[1]))
        cid = members[0][1]
        for s, r in members:
            mem.append((r, s, cid))
        out, pv = fuse_cluster(members, rec)
        row = {'_id': cid}
        row.update({a: out.get(a, '') for a in ATTRS})
        fused.append(row)
        for a, ids in pv.items():
            prov.append((cid, a, '|'.join(ids)))
    mem = pd.DataFrame(mem, columns=['record_id', 'source', 'cluster_id'])
    fused = pd.DataFrame(fused, columns=['_id'] + ATTRS)
    sizes = mem.groupby('cluster_id').size()
    print('accepted edges', len(acc), 'clusters', len(fused), 'size dist', sizes.value_counts().sort_index().to_dict())
    print('source combos', mem.groupby('cluster_id').source.apply(lambda x: '+'.join(sorted(x))).value_counts().to_dict())
    write(mem, 'membership.csv')
    write(fused, 'fused.csv')
    write(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), 'fusion/provenance.csv')


if __name__ == '__main__':
    main()
