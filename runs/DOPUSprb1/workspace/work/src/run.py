"""End-to-end pipeline: schema mapping -> normalization -> blocking -> matching -> clustering -> fusion.

Every stage writes its submission file(s) via <name>.tmp + rename. Uses only cached artifacts
(embeddings, trained pair model); no network, no training.
"""
import os, csv, json, re, collections, statistics
import numpy as np, xgboost as xgb
from load import SOURCES, TARGET, columns
from normalize import to_row, fmt_num, NUMERIC, norm_mem
from prep import prepare, STOP, CACHE
from pairs import block, features, FEATS, hard

WS = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
SUB = os.path.join(WS, 'submission')
ATTRS = TARGET[1:]
T_MATCH = 0.42     # pair decision threshold
T_LINK = 0.42
STRICT = os.environ.get('STRICT', '1') == '1'      # average-linkage threshold for merging clusters


def write_csv(rel, header, rows):
    path = os.path.join(SUB, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)


def stage_sm():
    rows = []
    for s in SOURCES:
        for c, t in zip(columns(s), TARGET):
            rows.append([s, c, 'target', t, '1.0'])
    write_csv('sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'], rows)


def stage_norm(recs):
    for s in SOURCES:
        rows = []
        for r in recs:
            if r.src == s:
                row = to_row(r.n)
                rows.append([row['record_id']] + [row[a] for a in ATTRS])
        write_csv(f'normalization/{s}.csv', ['record_id'] + ATTRS, rows)


class Scorer:
    def __init__(self, recs, S, strong, idf):
        self.recs, self.S, self.strong, self.idf = recs, S, strong, idf
        self.model = xgb.XGBClassifier()
        self.model.load_model(os.path.join(CACHE, 'pair_model.json'))
        self.cache = {}

    def score_many(self, pairs):
        todo = [p for p in pairs if p not in self.cache]
        if todo:
            F = [features(self.recs[i], self.recs[j], self.S, self.strong, self.idf, STOP) for i, j in todo]
            X = np.array([[f[c] for c in FEATS] for f in F], dtype=float)
            P = self.model.predict_proba(X)[:, 1]
            for p, f, prob in zip(todo, F, P):
                self.cache[p] = (combine(f, float(prob)), f)
        return [self.cache[p] for p in pairs]

    def score(self, i, j):
        return self.score_many([(min(i, j), max(i, j))])[0]


def combine(f, p):
    if hard(f):
        return 0.0
    if f['code'] == 2:
        p = max(p, 0.97)
    elif f['code'] == 1:
        p = max(p, 0.9)
    elif f['code'] == -1:
        p = min(p, 0.1)
    if f['color_conf']:
        p *= 0.5
    if f['mod_conf'] and f['code'] != 2:
        p *= 0.3
    elif f['mod_mis'] and f['code'] != 2:
        p *= 0.8
    if (f['generic'] or f['half_generic']) and f['code'] != 2:
        p = 0.0
    if f['line_conf'] and f['code'] != 2:
        p *= 0.3
    if (f['mt_conf'] or f['series_conf']) and f['code'] != 2:
        p *= 0.2
    return p


def cannot_link(f):
    if hard(f) or f['code'] == -1:
        return True
    if f['code'] == 2:
        return False
    return bool(f['generic'] or f['half_generic'] or (STRICT and (f['color_conf'] or f['line_conf'] or f['mt_conf'] or
                                                                f['series_conf'] or f['mod_conf'] or f['flag_hard'])))


def cluster(recs, scorer, scored):
    """Greedy average-linkage agglomeration over accepted edges with cannot-link constraints."""
    parent = list(range(len(recs)))
    members = {i: [i] for i in range(len(recs))}
    edges = sorted([(s, i, j) for (i, j), s in scored.items() if s >= T_MATCH], reverse=True)
    accepted = []

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for s, i, j in edges:
        a, b = find(i), find(j)
        if a == b:
            accepted.append((i, j, s))
            continue
        pairs = [(min(x, y), max(x, y)) for x in members[a] for y in members[b]]
        res = scorer.score_many(pairs)
        if any(cannot_link(f) for _, f in res):
            continue
        avg = sum(sc for sc, _ in res) / len(res)
        if avg < T_LINK:
            continue
        parent[b] = a
        members[a] += members.pop(b)
        accepted.append((i, j, s))
    return [find(i) for i in range(len(recs))], accepted


T_ASSIGN = 0.03    # minimum score for a pair / attachment chosen by the global assignment
BONUS4 = 0.05
LINK_TOP = 3
T_HOLE = 0.1
T_MERGE = 0.6      # average-linkage threshold for merging two assigned clusters (multi-offer entities)


def structured_cluster(recs, scorer, scored):
    """Source-structure-aware clustering.

    The four sources were observed to follow one construction: dataset_1 and dataset_2 contain exactly the
    same number of records per product type, and almost every confident dataset_1 record has a confident
    counterpart in dataset_2.  We therefore (1) solve a maximum-weight one-to-one assignment between
    dataset_1 and dataset_2, (2) assign dataset_3 and then dataset_4 records one-to-one to the resulting
    clusters, (3) attach leftovers greedily, and (4) merge clusters that are strongly linked (entities with
    several offers per source).  Pairs with hard conflicts / cannot-link evidence are never joined.
    """
    from scipy.optimize import linear_sum_assignment
    n = len(recs)
    nbrs = collections.defaultdict(set)
    for (i, j) in scored:
        nbrs[i].add(j)
        nbrs[j].add(i)
    by_src = collections.defaultdict(list)
    for r in recs:
        by_src[r.src].append(r.idx)
    label = list(range(n))
    members = {i: [i] for i in range(n)}
    accepted = []

    def pair(i, j):
        return scorer.score(i, j)

    def link(c, i):
        """Average score of record i to cluster c, None if any cannot-link."""
        res = [pair(i, m) for m in members[c]]
        if any(cannot_link(f) for _, f in res):
            return None
        top = sorted((s for s, _ in res), reverse=True)[:LINK_TOP]
        return sum(top) / len(top)

    def join(c, i, s):
        members[c].append(i)
        members.pop(label[i], None) if label[i] != c and members.get(label[i]) == [i] else None
        label[i] = c
        for m in members[c]:
            if m != i:
                sm, _ = pair(i, m)
                if sm >= T_ASSIGN:
                    accepted.append((min(i, m), max(i, m), sm))

    # (1) dataset_1 <-> dataset_2 one-to-one
    A, B = by_src['dataset_1'], by_src['dataset_2']
    pa = {i: k for k, i in enumerate(A)}
    pb = {j: k for k, j in enumerate(B)}
    W = np.zeros((len(A), len(B)))
    for (i, j), s in scored.items():
        if s < T_ASSIGN or cannot_link(scorer.score(i, j)[1]):
            continue
        if i in pa and j in pb:
            W[pa[i], pb[j]] = s
        elif j in pa and i in pb:
            W[pa[j], pb[i]] = s
    r_, c_ = linear_sum_assignment(-W)
    for a, b in zip(r_, c_):
        i, j = A[a], B[b]
        s, f = pair(i, j)
        if W[a, b] >= T_ASSIGN and not cannot_link(f):
            join(label[i], j, s)
    # (2) dataset_3, then dataset_4, one-to-one onto existing clusters
    seeded = lambda c: any(recs[m].src in ('dataset_1', 'dataset_2') for m in members[c])
    for src in ('dataset_3', 'dataset_4'):
        R = by_src[src]
        cand_c = {i: {label[m] for m in nbrs[i] if recs[m].src != src and seeded(label[m])} for i in R}
        cl = sorted(set().union(*cand_c.values()))
        pc = {c: k for k, c in enumerate(cl)}
        W = np.zeros((len(R), len(cl)))
        for a, i in enumerate(R):
            for c in cand_c[i]:
                v = link(c, i)
                if v is not None:
                    # round-robin prior: a dataset_4 offer comes with a dataset_3 offer of the same entity
                    if src == 'dataset_4' and any(recs[m].src == 'dataset_3' for m in members[c]):
                        v += BONUS4
                    W[a, pc[c]] = v
        r_, c_ = linear_sum_assignment(-W)
        for a, k in zip(r_, c_):
            if W[a, k] >= T_ASSIGN:
                join(cl[k], R[a], W[a, k])
    # (3) leftovers (still singletons): attach to the best compatible cluster; a cluster that has no record
    # of this source yet ("hole") needs only weak evidence, otherwise the normal match threshold applies
    for i in range(n):
        if len(members.get(label[i], [])) != 1:
            continue
        best, bc = 0.0, None
        for c in {label[m] for m in nbrs[i]} - {label[i]}:
            v = link(c, i)
            if v is None:
                continue
            hole = not any(recs[m].src == recs[i].src for m in members[c])
            need = T_HOLE if hole else T_MATCH
            if v >= need and v + (0.2 if hole else 0) > best:
                best, bc = v + (0.2 if hole else 0), c
        if bc is not None:
            join(bc, i, best)
    # (4) merge strongly linked clusters (several offers of one entity per source)
    merged = True
    while merged:
        merged = False
        cands = collections.Counter()
        for (i, j), s in scored.items():
            if label[i] != label[j] and s >= T_MERGE:
                cands[(min(label[i], label[j]), max(label[i], label[j]))] += 1
        for (a, b), _ in cands.most_common():
            if a not in members or b not in members:
                continue
            res = [pair(x, y) for x in members[a] for y in members[b]]
            if any(cannot_link(f) for _, f in res):
                continue
            if sum(sc for sc, _ in res) / len(res) < T_MERGE:
                continue
            for y in members[b]:
                label[y] = a
            members[a] += members.pop(b)
            for x, y in [(x, y) for x in members[a] for y in members[a] if x < y]:
                pass
            merged = True
    final = {}
    for c, ms in members.items():
        for m in ms:
            final[m] = c
    labels = [final[i] for i in range(n)]
    acc = {}
    for i, j, s in accepted:
        if labels[i] == labels[j]:
            acc[(i, j)] = s
    for (i, j), s in scored.items():  # edges confirmed inside final clusters
        if labels[i] == labels[j] and s >= T_MATCH:
            acc[(i, j)] = s
    return labels, [(i, j, s) for (i, j), s in sorted(acc.items())]


def vote(values, numeric=False):
    vals = [v for v in values if v not in (None, '')]
    if not vals:
        return None
    if numeric:
        groups = []
        for v in vals:
            for g in groups:
                if abs(g[0] - v) <= 0.02 * max(abs(g[0]), abs(v)):
                    g.append(v)
                    break
            else:
                groups.append([v])
        best = max(groups, key=len)
        return collections.Counter(best).most_common(1)[0][0]
    keyf = lambda v: re.sub(r'[^a-z0-9]', '', str(v).lower())
    c = collections.Counter(keyf(v) for v in vals)
    top = max(c.values())
    best_keys = [k for k in c if c[k] == top]
    # tie-break: longer (more specific) normalized value
    k = max(best_keys, key=lambda k: (len(k), k))
    forms = collections.Counter(v for v in vals if keyf(v) == k)
    return forms.most_common(1)[0][0]


def title_fill(r, a, strong):
    """Fallback value for attribute a extracted from the record title (used only when no member has a value)."""
    t = r.n['title'] or ''
    low = t.lower()
    pt = r.n['product_type']
    if a == 'storage_gb' and pt != 'GPU':
        return r.tcap
    if a == 'vram_gb' and pt == 'GPU':
        m = re.search(r'(?<![\d.])(1|2|3|4|6|8|10|11|12|16|24|32|48)\s*(gb|g|go)\b', low)
        return float(m.group(1)) if m else None
    if a == 'memory_type':
        m = re.search(r'\b(g?ddr\s?\d[x]?|hbm2e?|lpddr\d)', low)
        return norm_mem(m.group(1), pt) if m else None
    if a == 'interface_type' and pt in ('SSD', 'HDD'):
        if 'nvme' in low:
            return 'NVMe'
        if re.search(r'\bsas\b', low):
            return 'SAS'
        if re.search(r'sata|serial ata', low):
            return 'SATA'
        return None
    if a == 'form_factor' and pt in ('SSD', 'HDD'):
        ff = r.flags.get('ff')
        if ff == 'm2':
            return 'M.2 2280' if '2280' in low else 'M.2'
        if ff in ('2.5', '3.5'):
            return ff + '-inch'
        if ff == 'msata':
            return 'mSATA'
        return None
    if a == 'model_number':
        cs = [c for c in r.codes if c in strong and len(c) >= 7]
        if not cs:
            return None
        for tok in re.split(r'[\s,;|()\[\]{}"]+', t):
            tok = tok.strip('.:-_/#*!?+')
            if re.sub(r'[^A-Z0-9]', '', tok.upper()) in cs:
                return tok
        return None
    return None


FILL = ('storage_gb', 'vram_gb', 'memory_type', 'interface_type', 'form_factor', 'model_number')


def fuse(recs, labels, strong):
    clusters = collections.defaultdict(list)
    for i, l in enumerate(labels):
        clusters[l].append(i)
    fused, membership, prov = [], [], []
    for l in sorted(clusters, key=lambda l: min(recs[i].id for i in clusters[l])):
        mem = clusters[l]
        cid = 'e_' + min(recs[i].id for i in mem)
        row = {'_id': cid}
        for a in ATTRS:
            numeric = a in NUMERIC
            vals = [recs[i].n[a] for i in mem]
            if a == 'title' or a == 'description' or a == 'url':
                cand = [v for v in vals if v]
                v = sorted(cand, key=lambda x: (-len(x), x))[0] if cand and a != 'url' else (cand[0] if cand else None)
                if a == 'title' and cand:
                    v = max(cand, key=lambda x: (sum(x.lower() in y.lower() or 0 for y in cand), -abs(len(x) - 60)))
            elif a in ('price', 'priceCurrency'):
                v = vals[0] if vals[0] is not None else vote(vals, numeric)
            else:
                v = vote(vals, numeric)
            if v is None and a in FILL:
                fills = [(i, title_fill(recs[i], a, strong)) for i in mem]
                fv = vote([x for _, x in fills], numeric)
                if fv is not None:
                    v = fv
                    ids = [recs[i].id for i, x in fills if x is not None]
                    prov.append([cid, a, '|'.join(ids)])
                    row[a] = fmt_num(v) if numeric else str(v)
                    continue
            src_ids = [recs[i].id for i in mem if recs[i].n[a] is not None and (
                (numeric and v is not None and abs(recs[i].n[a] - v) <= 0.02 * max(abs(v), 1e-9)) or
                (not numeric and str(recs[i].n[a]).lower() == str(v).lower()))]
            if v is not None and src_ids:
                prov.append([cid, a, '|'.join(src_ids)])
            row[a] = fmt_num(v) if numeric else ('' if v is None else str(v))
        # product-type applicability
        pt = row['product_type']
        if pt == 'GPU':
            for a in ('storage_gb', 'read_speed_mb_s', 'write_speed_mb_s', 'storage_connection_type'):
                row[a] = ''
        elif pt:
            for a in ('chipset_name', 'vram_gb'):
                row[a] = ''
        fused.append([row['_id']] + [row[a] for a in ATTRS])
        for i in mem:
            membership.append([recs[i].id, recs[i].src, cid])
    return fused, membership, prov


def main():
    stage_sm()
    recs, E, strong, idf = prepare()
    stage_norm(recs)
    cands, S = block(recs, E, strong)
    rid = lambda i: recs[i].id
    scorer = Scorer(recs, S, strong, idf)
    res = scorer.score_many(cands)
    scored = {p: s for p, (s, _) in zip(cands, res)}
    labels, accepted = structured_cluster(recs, scorer, scored)
    # every pair the matcher scored (blocking candidates + pairs examined while assigning records to clusters)
    allp = sorted(p for p in scorer.cache if recs[p[0]].src != recs[p[1]].src)
    write_csv('blocking/candidates.csv', ['id1', 'id2'], [[rid(i), rid(j)] for i, j in allp])
    write_csv('matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
              [[rid(i), rid(j), '%.4f' % scorer.cache[(i, j)][0], int(scorer.cache[(i, j)][0] >= T_MATCH)]
               for i, j in allp])
    write_csv('correspondences.csv', ['id1', 'id2', 'score'],
              [[rid(i), rid(j), '%.4f' % s] for i, j, s in accepted if recs[i].src != recs[j].src])
    cross = allp
    fused, membership, prov = fuse(recs, labels, strong)
    write_csv('membership.csv', ['record_id', 'source', 'cluster_id'], membership)
    write_csv('fused.csv', ['_id'] + ATTRS, fused)
    write_csv('fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], prov)
    sizes = collections.Counter(collections.Counter(labels).values())
    print('records', len(recs), 'candidates', len(cands), 'cross', len(cross),
          'pos decisions', sum(1 for s in scored.values() if s >= T_MATCH), 'accepted', len(accepted),
          'clusters', len(set(labels)), 'size dist', sorted(sizes.items()))


if __name__ == '__main__':
    main()
