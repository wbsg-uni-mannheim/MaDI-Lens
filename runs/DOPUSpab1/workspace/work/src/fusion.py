"""Stage 6: conflict resolution per attribute -> fused.csv, membership.csv, provenance.csv."""
import os, json
from collections import Counter
import pandas as pd
from common import *

PRIO = {
    'type': ['dblp', 'crossref', 'open_alex'],
    'title': ['crossref', 'open_alex', 'dblp'],
    'authors': ['dblp', 'crossref', 'open_alex'],
    'publication_year': ['crossref', 'dblp', 'open_alex'],
    'volume': ['crossref', 'open_alex', 'dblp'],
    'issue': ['crossref', 'open_alex', 'dblp'],
    'first_page': ['crossref', 'open_alex', 'dblp'],
    'last_page': ['crossref', 'open_alex', 'dblp'],
}
FIRST = {  # first non-empty value by source priority
    'journal': ['crossref', 'open_alex', 'dblp'],
    'referenced_works_count': ['open_alex', 'crossref'],
    'cited_by_count': ['open_alex', 'crossref'],
}

def vote(cands, key, prio):
    """cands: list of (source, record_id, value). Majority over key(value); ties by source priority."""
    cands = [c for c in cands if c[2] != '']
    if not cands:
        return '', []
    cnt = Counter(key(v) for _, _, v in cands)
    rank = lambda c: (-cnt[key(c[2])], prio.index(c[0]))
    best = min(cands, key=rank)
    k = key(best[2])
    return best[2], [c[1] for c in cands if key(c[2]) == k]

def name_key(n):
    t = tokens(n)
    return (t[-1], t[0][0]) if t else None

def author_sim(a, b):
    ka = {name_key(n) for n in a} - {None}
    kb = {name_key(n) for n in b} - {None}
    if not ka or not kb:
        return 0.0
    return len(ka & kb) / max(len(ka), len(kb))

def fuse_authors(cands):
    cands = [(s, r, json.loads(v)) for s, r, v in cands if v]
    if not cands:
        return '', []
    prio = PRIO['authors']
    def rank(c):
        sup = sum(author_sim(c[2], o[2]) for o in cands if o is not c)
        return (-round(sup, 6), prio.index(c[0]))
    best = min(cands, key=rank)
    same = [c[1] for c in cands if author_sim(best[2], c[2]) == 1.0 and len(best[2]) == len(c[2])]
    return json.dumps(best[2], ensure_ascii=False), same

def main():
    N = load_norm()
    R = pd.concat(N.values(), ignore_index=True).set_index('record_id')
    M = pd.read_csv(os.path.join(CACHE, 'membership.csv'), dtype=str)
    fused, prov = [], []
    for cid, g in M.groupby('cluster_id', sort=True):
        recs = [(s, r, R.loc[r]) for r, s in zip(g.record_id, g.source)]
        row = {'_id': cid}
        for a in ATTRS:
            cands = [(s, r, x[a]) for s, r, x in recs]
            if a == 'authors':
                v, src = fuse_authors(cands)
            elif a == 'title':
                v, src = vote(cands, title_key, PRIO[a])
            elif a in PRIO:
                v, src = vote(cands, lambda z: z.strip().lower(), PRIO[a])
            else:
                v, src = '', []
                for p in FIRST[a]:
                    hit = [(r, val) for s, r, val in cands if s == p and val != '']
                    if hit:
                        v = hit[0][1]
                        src = [r for _, r, val in cands if val == v]
                        break
            row[a] = v
            if v != '':
                prov.append({'_id': cid, 'attribute': a, 'record_ids': '|'.join(src)})
        fused.append(row)
    write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), os.path.join(SUB, 'fused.csv'))
    write_csv(M[['record_id', 'source', 'cluster_id']], os.path.join(SUB, 'membership.csv'))
    write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
    print('fused', len(fused))

if __name__ == '__main__':
    main()
