"""Stage 2: blocking. Union of (a) name-embedding kNN and (b) char-3gram TF-IDF kNN, per source pair."""
import os, itertools
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from common import *

K = 10


def topk_pairs(A, B, k):
    """indices (i,j) of the k most similar B rows for every A row and vice versa."""
    S = A @ B.T
    if hasattr(S, 'toarray'):
        S = S.toarray()
    out = set()
    ka, kb = min(k, S.shape[1]), min(k, S.shape[0])
    for i, js in enumerate(np.argpartition(-S, ka - 1, axis=1)[:, :ka]):
        out.update((i, int(j)) for j in js)
    for j, is_ in enumerate(np.argpartition(-S.T, kb - 1, axis=1)[:, :kb]):
        out.update((int(i), j) for i in is_)
    return out


def main():
    N = {s: pd.read_pickle(os.path.join(CACHE, f'norm_{s}.pkl')) for s in SOURCES}
    R = {s: load(s) for s in SOURCES}
    rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
    keys = {s: N[s].name.map(key).replace('', 'x') for s in SOURCES}
    tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True).fit(pd.concat(keys.values()))
    T = {s: tf.transform(keys[s]) for s in SOURCES}
    E = {s: emb(list(R[s][rawname[s]])) for s in SOURCES}
    rows = []
    for a, b in itertools.combinations(SOURCES, 2):
        pairs = topk_pairs(E[a], E[b], K) | topk_pairs(T[a], T[b], K)
        # exact key matches (catches large equal-key groups)
        kb = {}
        for j, k in enumerate(keys[b]):
            kb.setdefault(k, []).append(j)
        for i, k in enumerate(keys[a]):
            pairs.update((i, j) for j in kb.get(k, []))
        ida, idb = N[a].record_id.values, N[b].record_id.values
        rows += [(ida[i], idb[j]) for i, j in pairs]
        print(a, b, len(pairs))
    df = pd.DataFrame(rows, columns=['id1', 'id2']).drop_duplicates()
    write_csv(df, os.path.join(SUB, 'blocking', 'candidates.csv'))
    print('total', len(df))


if __name__ == '__main__':
    main()
