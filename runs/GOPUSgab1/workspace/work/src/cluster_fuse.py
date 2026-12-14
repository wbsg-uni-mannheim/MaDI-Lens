"""Stage: 1:1 assignment per source pair, union clustering with same-source conflict check, fusion."""
import json, pickle
from collections import Counter, defaultdict
import pandas as pd
from common import *

PRIO = {'metacritic': 0, 'sales': 1, 'dbpedia': 2}
ATTR_PRIO = {
    'name': ['metacritic', 'sales', 'dbpedia'],
    'releaseYear': ['sales', 'metacritic', 'dbpedia'],
    'developer': ['sales', 'metacritic', 'dbpedia'],  # sales: single clean studio; mc lists co-devs
    'criticScore': ['metacritic', 'sales'], 'userScore': ['metacritic', 'sales'],
    'ESRB': ['metacritic', 'sales'], 'publisher': ['sales'], 'platform': ['metacritic', 'sales', 'dbpedia'],
    'series': ['dbpedia'],
}


def one_to_one(sp):
    acc = sp[sp.decision == 1].sort_values('score', ascending=False)
    used1, used2, keep = set(), set(), []
    for r in acc.itertuples():
        if r.g1 in used1 or r.g2 in used2:
            continue
        used1.add(r.g1); used2.add(r.g2); keep.append(r)
    return pd.DataFrame(keep)


def cluster(G, edges):
    parent = {}
    src = {}
    for s in SOURCES:
        for rid in G[s].rid:
            parent[rid] = rid; src[rid] = s
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    comp_src = {r: {src[r]} for r in parent}
    kept = []
    for r in edges.sort_values('score', ascending=False).itertuples():
        a, b = find(r.g1), find(r.g2)
        if a == b:
            kept.append(r); continue
        if comp_src[a] & comp_src[b]:
            continue  # would put two groups of the same source in one entity
        parent[b] = a; comp_src[a] |= comp_src[b]; kept.append(r)
    comps = defaultdict(list)
    for r in parent:
        comps[find(r)].append(r)
    return comps, pd.DataFrame(kept)


def pick(vals, prio_order=True):
    """vals: list of (source, value). Majority over non-empty values, tie -> source priority."""
    vals = [(s, v) for s, v in vals if v != '']
    if not vals:
        return '', []
    c = Counter(v for _, v in vals)
    best = min(c, key=lambda v: (-c[v], min(PRIO[s] for s, x in vals if x == v)))
    return best, best


def main():
    G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
    sp = pd.read_csv(f'{STATE}/group_scored.csv', dtype={'g1': str, 'g2': str})
    gsrc = {rid: s for s in SOURCES for rid in G[s].rid}
    # step 1: sales<->metacritic one-to-one
    sm = one_to_one(sp[(sp.s1 == 'sales') & (sp.s2 == 'metacritic')])
    cl = {r: r for r in gsrc if gsrc[r] != 'dbpedia'}
    for r in sm.itertuples():
        cl[r.g1] = r.g2  # cluster key = metacritic id
    # step 2: attach each dbpedia record to at most one (sales/metacritic) cluster, greedy 1:1 on the
    # best member score; a cluster-dbpedia link needs at least one accepted member pair
    dp = sp[sp.s2 == 'dbpedia'].copy()
    dp['c'] = dp.g1.map(cl)
    # tie-break between near-identical dbpedia duplicates: the row's own year / developer agreement
    dp['adj'] = dp.score + 0.02 * (dp.ydiff_rec == 0) + 0.01 * dp.dev_rec.clip(lower=0)
    agg = dp.groupby(['c', 'g2']).agg(score=('adj', 'max'), dec=('decision', 'max')).reset_index()
    agg = agg[agg.dec == 1].sort_values('score', ascending=False)
    usedc, usedd, link = set(), set(), {}
    for r in agg.itertuples():
        if r.c in usedc or r.g2 in usedd:
            continue
        usedc.add(r.c); usedd.add(r.g2); link[r.g2] = r.c
    comps = defaultdict(list)
    for r, c in cl.items():
        comps[c].append(r)
    for d in G['dbpedia'].rid:
        comps[link.get(d, d)].append(d)
    mem = {rid: m for s in SOURCES for rid, m in zip(G[s].rid, G[s].members)}
    # correspondences: accepted edges (sm 1:1 edges + accepted member->dbpedia pairs of linked clusters)
    corr = [(r.g1, r.g2, r.score) for r in sm.itertuples()]
    acc = dp[(dp.decision == 1) & (dp.g2.map(link) == dp.c)]
    corr += [(a, b, sc) for a, b, sc in zip(acc.g1, acc.g2, acc.score)]
    corr = pd.DataFrame(corr, columns=['id1', 'id2', 'score'])
    corr['score'] = corr.score.round(6)
    write_csv(corr, f'{SUB}/correspondences.csv')

    N = {s: pd.read_csv(f'{STATE}/norm_{s}.csv', dtype=str, keep_default_na=False).set_index('record_id')
         for s in SOURCES}
    fused, members, prov = [], [], []
    for root, gids in comps.items():
        recs = [(gsrc[g], r) for g in gids for r in mem[g]]
        cid = sorted(gids, key=lambda g: (PRIO[gsrc[g]], g))[0]
        rows = [(s, N[s].loc[r]) for s, r in recs]
        out = {'_id': cid}
        for a in ATTRS:
            if a == 'genres':
                gs = []
                for s, row in sorted(rows, key=lambda x: PRIO[x[0]]):
                    if row['genres']:
                        for g in json.loads(row['genres']):
                            if g not in gs:
                                gs.append(g)
                out[a] = json.dumps(gs) if gs else ''
                used = [r for (s, r), (_, row) in zip(recs, rows) if row['genres']]
            elif a == 'releaseYear':
                # majority vote over member years; ties -> sales > metacritic > dbpedia
                # (sales agrees with dbpedia more often than metacritic does)
                ys = [(s, row[a]) for s, row in rows if row[a]]
                v = ''
                if ys:
                    c = Counter(y[:4] for _, y in ys)
                    yr = min(c, key=lambda y: (-c[y], min(ATTR_PRIO[a].index(s) for s, x in ys if x[:4] == y)))
                    v = sorted([(ATTR_PRIO[a].index(s), x) for s, x in ys if x[:4] == yr])[0][1]
                out[a] = v
                used = [r for (s, r), (_, row) in zip(recs, rows) if v and row[a][:4] == v[:4]]
            else:
                # first source in the attribute's priority order that has a value
                v = ''
                for s in ATTR_PRIO.get(a, ['metacritic', 'sales', 'dbpedia']):
                    v, _ = pick([(s2, row[a]) for s2, row in rows if s2 == s])
                    if v:
                        break
                out[a] = v
                used = [r for (s, r), (_, row) in zip(recs, rows) if v and row[a] == v]
            if out[a]:
                prov.append((cid, a, '|'.join(used)))
        fused.append(out)
        members += [(r, s, cid) for s, r in recs]
    write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), f'{SUB}/fused.csv')
    write_csv(pd.DataFrame(members, columns=['record_id', 'source', 'cluster_id']), f'{SUB}/membership.csv')
    write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), f'{SUB}/fusion/provenance.csv')
    sizes = Counter(tuple(sorted(set(gsrc[g] for g in gids))) for gids in comps.values())
    print('entities', len(fused), sizes.most_common())


if __name__ == '__main__':
    main()
