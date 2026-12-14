"""Stage: blocking. Same normalized platform is required (entity = game x platform).
Within a platform: exact title-key match + char-3gram TF-IDF top-k + token TF-IDF top-k.
Every record is its own group (dbpedia duplicates stay separate records)."""
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from common import *

TOPK = 20
MINSIM = 0.35


def load_groups():
    G = {}
    for s in SOURCES:
        d = pd.read_csv(f'{STATE}/norm_{s}.csv', dtype=str, keep_default_na=False)
        # one group per record: the contract allows one record per source per entity
        d['gkey'] = d['record_id']
        g = d.groupby('gkey', sort=False).agg(rid=('record_id', 'first'), members=('record_id', list),
                                              key=('key', 'first'), platform=('platform', 'first'),
                                              name=('name', 'first')).reset_index()
        g['source'] = s
        G[s] = g
    return G


def pair_block(L, R):
    out = set()
    for plat, lg in L.groupby('platform'):
        if not plat:
            continue
        rg = R[R.platform == plat]
        if len(rg) == 0:
            continue
        lk, rk = lg.key.tolist(), rg.key.tolist()
        lr, rr = lg.rid.tolist(), rg.rid.tolist()
        # exact
        idx = {}
        for j, k in enumerate(rk):
            idx.setdefault(k, []).append(j)
        for i, k in enumerate(lk):
            for j in idx.get(k, []):
                out.add((lr[i], rr[j]))
        for an, kw in [('char_wb', dict(ngram_range=(3, 3))), ('word', dict(ngram_range=(1, 1)))]:
            v = TfidfVectorizer(analyzer=an, sublinear_tf=True, **kw)
            try:
                v.fit(lk + rk)
            except ValueError:
                continue
            A, B = v.transform(lk), v.transform(rk)
            S = (A @ B.T).tocsr()
            for M, a, b, flip in [(S, lr, rr, False), (S.T.tocsr(), rr, lr, True)]:
                for i in range(M.shape[0]):
                    row = M.getrow(i)
                    if row.nnz == 0:
                        continue
                    o = np.argsort(-row.data)[:TOPK]
                    for jj in o:
                        if row.data[jj] >= MINSIM:
                            p = (b[row.indices[jj]], a[i]) if flip else (a[i], b[row.indices[jj]])
                            out.add(p)
    return out


PAIRS = [('sales', 'metacritic'), ('sales', 'dbpedia'), ('metacritic', 'dbpedia')]


def main():
    G = load_groups()
    rows = []
    for a, b in PAIRS:
        ps = pair_block(G[a], G[b])
        print(a, b, len(ps))
        rows += [(x, y, a, b) for x, y in ps]
    gp = pd.DataFrame(rows, columns=['g1', 'g2', 's1', 's2'])
    gp.to_csv(f'{STATE}/group_pairs.csv', index=False)
    mem = pd.concat([G[s][['rid', 'members']] for s in SOURCES]).set_index('rid')['members'].to_dict()
    import pickle
    pickle.dump({s: G[s] for s in SOURCES}, open(f'{STATE}/groups.pkl', 'wb'))
    exp = [(m1, m2) for g1, g2 in zip(gp.g1, gp.g2) for m1 in mem[g1] for m2 in mem[g2]]
    c = pd.DataFrame(exp, columns=['id1', 'id2']).drop_duplicates()
    print('expanded candidates', len(c))
    write_csv(c, f'{SUB}/blocking/candidates.csv')


if __name__ == '__main__':
    main()
