"""Score candidates (trained GBM if a saved model exists, else heuristic), decide, cluster under
one-record-per-source constraint, write scored_pairs / correspondences / membership."""
import os, sys, json, pickle
import numpy as np, pandas as pd

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
SRC = [f'dataset_{i}' for i in range(1, 5)]
MODEL = f'{B}/work/state/matcher.pkl'

def heuristic(F):
    s = 0.4 * F.tfidf + 0.3 * F.emb + 0.3 * F.tsr
    s += 0.3 * (F.mn_eq == 1) + 0.15 * (F.code_shared > 0) - 0.2 * F.code_conflict
    s -= 0.3 * (F.cap_rel > 0.02) + 0.3 * (F.vram_rel > 0.02) + 0.2 * (F.chip_eq == 0) + 0.3 * (F.brand_eq == 0)
    return s.clip(0, 1.5) / 1.5

def score(F, cand):
    if os.path.exists(MODEL):
        m = pickle.load(open(MODEL, 'rb'))
        p = m['model'].predict_proba(F[m['cols']])[:, 1]
        w = m.get('ce_weight', 0.0)
        if w > 0:
            ce = pd.read_pickle(f'{B}/work/state/{m["ce_tag"]}_scores.pkl')
            ce = dict(zip(zip(ce.id1.astype(str), ce.id2.astype(str)), ce.ce))
            c = np.array([ce[(a, b)] for a, b in zip(cand.id1, cand.id2)])
            p = w * c + (1 - w) * p
        return p, m['threshold'], m.get('name', 'gbm') + f'+ce{w}'
    return heuristic(F).values, 0.62, 'heuristic'

def cluster(c, ids_by_src):
    """Greedy: accept decided edges in descending score; merge only if no source appears twice."""
    parent = {}
    srcs = {}
    for s, ids in ids_by_src.items():
        for r in ids:
            parent[r] = r; srcs[r] = {s}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    acc = []
    for e in c[c.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True]).itertuples(index=False):
        a, b = find(e.id1), find(e.id2)
        if a == b:
            acc.append(e); continue
        if srcs[a] & srcs[b]: continue
        parent[b] = a; srcs[a] |= srcs[b]
        acc.append(e)
    return find, acc

ASSIGN_MIN = float(os.environ.get('ASSIGN_MIN', 0.3))
EDGE_MIN = float(os.environ.get('EDGE_MIN', 0.0))
ROUNDS = 2

def assign_clusters(cand, ids_by_src):
    """Multi-partite one-to-one assignment: sources are added one at a time and each record is assigned
    (Hungarian, maximizing mean pairwise score to the cluster's members) to at most one existing cluster;
    then each source is re-assigned against the clusters formed by the other sources (ROUNDS passes)."""
    from scipy.optimize import linear_sum_assignment
    P = {}
    for a, b, s in zip(cand.id1, cand.id2, cand.score):
        P[(a, b)] = s; P[(b, a)] = s
    nbr = {}
    for a, b in zip(cand.id1, cand.id2):
        nbr.setdefault(a, set()).add(b); nbr.setdefault(b, set()).add(a)
    order = sorted(ids_by_src, key=lambda s: -len(ids_by_src[s]))
    clusters = {}   # cid -> {source: rid}
    where = {}      # rid -> cid
    seq = []
    def place(s):
        recs = ids_by_src[s]
        cids = sorted({where[m] for r in recs for m in nbr.get(r, ()) if m in where and s not in clusters[where[m]]})
        cix = {c: j for j, c in enumerate(cids)}
        M = np.zeros((len(recs), len(cids)))
        for i, r in enumerate(recs):
            for c in {where[m] for m in nbr.get(r, ()) if m in where and where[m] in cix}:
                mem = [m for ss, m in clusters[c].items() if ss != s]
                M[i, cix[c]] = sum(P.get((r, m), 0.0) for m in mem) / len(mem)
        M[M < ASSIGN_MIN] = 0
        ri, ci = linear_sum_assignment(M, maximize=True) if len(cids) else ([], [])
        got = set()
        for i, j in zip(ri, ci):
            if M[i, j] > 0:
                clusters[cids[j]][s] = recs[i]; where[recs[i]] = cids[j]; got.add(i)
        for i, r in enumerate(recs):
            if i not in got:
                c = f'c{len(seq)}'; seq.append(c); clusters[c] = {s: r}; where[r] = c
    for s in order:
        place(s)
    for _ in range(ROUNDS):
        for s in order:
            for r in ids_by_src[s]:
                c = where.pop(r); del clusters[c][s]
                if not clusters[c]: del clusters[c]
            place(s)
    return where, P

AVG_MIN = float(os.environ.get('AVG_MIN', 0.3))
CLUSTER = os.environ.get('CLUSTER', 'avg')

VETO = float(os.environ.get('VETO', 0.0))
ATTR_VETO = int(os.environ.get('ATTR_VETO', 1))
COLORS = ['rose gold', 'black', 'red', 'blue', 'orange', 'gold', 'white', 'silver', 'grey', 'gray', 'purple', 'yellow', 'green', 'pink', 'titan', 'indigo', 'cobalt', 'colbolt']
SIG = {}

def signature(r):
    import re
    t = (r['title'] or '').lower()
    col = set()
    for c in COLORS:
        if re.search(r'\b' + c + r'\b', t):
            col.add({'gray': 'grey', 'colbolt': 'cobalt'}.get(c, c)); t = t.replace(c, ' ')
    if r['color']:
        cc = str(r['color']).lower()
        for c in COLORS:
            if c in cc: col.add({'gray': 'grey', 'colbolt': 'cobalt'}.get(c, c))
    col -= {'black'} if 'wd' in (r['brand'] or '').lower() and 'black' in t else set()
    mn = r['model_number']
    core = None
    if mn:
        core = re.sub(r'[^a-z0-9]', '', re.split(r'[/ ]', mn.lower())[0])
        core = re.sub(r'(wesn|wes|ww|eu|am|wrty)$', '', core)
        if len(core) < 6: core = None
    return frozenset(col), core

def conflict(A, B):
    for x in A:
        cx, mx = SIG[x]
        for y in B:
            cy, my = SIG[y]
            if ATTR_VETO & 1 and cx and cy and not (cx & cy): return True
            if ATTR_VETO & 2 and mx and my and mx != my and not (mx in my or my in mx): return True
    return False

def avg_link(cand, ids_by_src, thr):
    """Greedy average-linkage: process decided edges by descending score; merge two clusters only if the
    mean score over all their cross-source record pairs (non-candidate pairs count as 0) is >= AVG_MIN."""
    P = {}
    for a, b, s in zip(cand.id1, cand.id2, cand.score):
        P[(a, b)] = s; P[(b, a)] = s
    src = {r: s for s, ids in ids_by_src.items() for r in ids}
    members = {r: [r] for r in src}
    where = {r: r for r in src}
    E = cand[cand.score >= thr].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
    for a, b in zip(E.id1, E.id2):
        ca, cb = where[a], where[b]
        if ca == cb: continue
        tot, n = 0.0, 0
        for x in members[ca]:
            for y in members[cb]:
                if src[x] != src[y]:
                    tot += P.get((x, y), 0.0); n += 1
        if VETO > 0 and any(P.get((x, y), 1.0) < VETO for x in members[ca] for y in members[cb]):
            continue
        if ATTR_VETO and conflict(members[ca], members[cb]):
            continue
        if n and tot / n >= AVG_MIN:
            if len(members[ca]) < len(members[cb]): ca, cb = cb, ca
            for y in members[cb]: where[y] = ca
            members[ca] += members.pop(cb)
    return where, P

def main():
    cand = pd.read_pickle(f'{B}/work/state/candidates.pkl')
    F = pd.read_pickle(f'{B}/work/state/features.pkl')
    cand['id1'] = cand.id1.astype(str); cand['id2'] = cand.id2.astype(str)
    sc, thr, name = score(F, cand)
    cand['score'] = np.round(sc, 6)
    cand['decision'] = (cand.score >= thr).astype(int)
    cand[['id1', 'id2', 'score', 'decision', 's1', 's2']].to_pickle(f'{B}/work/state/pair_scores.pkl')
    os.makedirs(f'{B}/submission/matching', exist_ok=True)
    p = f'{B}/submission/matching/scored_pairs.csv'
    cand[['id1', 'id2', 'score', 'decision']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    cand[['id1', 'id2', 'score']].to_csv(f'{B}/work/state/pair_scores.csv', index=False)
    ids_by_src = {s: pd.read_pickle(f'{B}/work/norm/{s}.pkl').id.astype(str).tolist() for s in SRC}
    for s in SRC:
        for r in pd.read_pickle(f'{B}/work/norm/{s}.pkl').to_dict('records'): SIG[str(r['id'])] = signature(r)
    where, P = assign_clusters(cand, ids_by_src) if CLUSTER == 'assign' else avg_link(cand, ids_by_src, thr)
    find = where.get
    acc = cand[[where[a] == where[b] and s >= max(EDGE_MIN, thr if CLUSTER == 'avg' else 0) for a, b, s in zip(cand.id1, cand.id2, cand.score)]]
    p = f'{B}/submission/correspondences.csv'
    acc[['id1', 'id2', 'score']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    rows = []
    for s, ids in ids_by_src.items():
        for r in ids: rows.append((r, s, find(r)))
    mem = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
    roots = sorted(mem.root.unique())
    cid = {r: f'e{k:05d}' for k, r in enumerate(roots)}
    mem['cluster_id'] = mem.root.map(cid)
    p = f'{B}/submission/membership.csv'
    mem[['record_id', 'source', 'cluster_id']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    sizes = mem.cluster_id.value_counts().value_counts().sort_index()
    print(name, 'thr', thr, 'decided', int(cand.decision.sum()), 'accepted', len(acc), 'clusters', len(roots), 'sizes', sizes.to_dict())

if __name__ == '__main__':
    main()
