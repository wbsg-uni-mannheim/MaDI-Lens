"""Stage 3: blocking. Title TF-IDF top-k neighbours per source pair + author/year block for short titles."""
import os, json, itertools
import numpy as np, pandas as pd, torch
from sklearn.feature_extraction.text import TfidfVectorizer
from common import *

TOPK = 8
MINSIM = 0.25

def author_key(name):
    t = tokens(name)
    if not t:
        return None
    return t[-1] + '_' + t[0][0]

def main():
    N = load_norm()
    allrec = pd.concat(N.values(), ignore_index=True)
    allrec['ttxt'] = allrec.title.map(lambda t: ' '.join(tokens(t)))
    vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), min_df=2, sublinear_tf=True, dtype=np.float32)
    X = vec.fit_transform(allrec.ttxt)
    idx = {s: np.where(allrec.source.values == s)[0] for s in SOURCES}
    ids = allrec.record_id.values
    pairs = set()
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    def topk(a, b):
        Bt = torch.tensor(X[idx[b]].T.toarray(), device=dev)
        out = []
        A = X[idx[a]]
        for st in range(0, A.shape[0], 2000):
            Ac = torch.tensor(A[st:st + 2000].toarray(), device=dev)
            S = Ac @ Bt
            v, j = torch.topk(S, TOPK, dim=1)
            v, j = v.cpu().numpy(), j.cpu().numpy()
            r = np.repeat(np.arange(st, st + v.shape[0]), TOPK)
            m = v.ravel() >= MINSIM
            out.append((idx[a][r[m]], idx[b][j.ravel()[m]]))
        return out
    for a, b in itertools.combinations(SOURCES, 2):
        for ia, ib in topk(a, b):
            pairs.update(zip(ids[ia], ids[ib]))
        for ib, ia in topk(b, a):
            pairs.update(zip(ids[ia], ids[ib]))
        print(a, b, len(pairs))
        torch.cuda.empty_cache()
    # author block for short / missing titles
    allrec['ntok'] = allrec.ttxt.str.split().map(len)
    allrec['fa'] = allrec.authors.map(lambda s: author_key(json.loads(s)[0]) if s else None)
    allrec['la'] = allrec.authors.map(lambda s: author_key(json.loads(s)[-1]) if s else None)
    allrec['yr'] = pd.to_numeric(allrec.publication_year, errors='coerce')
    short = allrec[allrec.ntok <= 3]
    order = {s: i for i, s in enumerate(SOURCES)}
    n0 = len(pairs)
    for key in ('fa', 'la'):
        full = allrec.dropna(subset=[key])[['record_id', 'source', 'yr', key]]
        sizes = full.groupby(key).size()
        full = full[full[key].isin(sizes[sizes <= 600].index)]
        m = short[['record_id', 'source', 'yr', key]].merge(full, on=key, suffixes=('', '_o'))
        m = m[(m.source != m.source_o) & ((m.yr - m.yr_o).abs() <= 1)]
        for r1, s1, r2, s2 in zip(m.record_id, m.source, m.record_id_o, m.source_o):
            pairs.add((r1, r2) if order[s1] < order[s2] else (r2, r1))
    print('author block added', len(pairs) - n0)
    df = pd.DataFrame(sorted(pairs), columns=['id1', 'id2'])
    write_csv(df, os.path.join(SUB, 'blocking', 'candidates.csv'))
    print('candidates', len(df))

if __name__ == '__main__':
    main()
