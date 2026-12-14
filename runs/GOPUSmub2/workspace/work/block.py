"""Stage 3: blocking. Union of kNN candidates from (a) text embeddings,
(b) char-3gram TF-IDF over title+artist, (c) word TF-IDF over track lists.
Writes submission/blocking/candidates.csv and work/cand.csv (with source pair)."""
import json, os, re
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from unidecode import unidecode

W = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(W)
SUB = os.path.join(ROOT, 'submission')
SRCS = ['discogs', 'lastfm', 'musicbrainz']
PAIRS = [('musicbrainz', 'discogs'), ('lastfm', 'discogs'), ('musicbrainz', 'lastfm')]
K = {'emb': 10, 'title': 10, 'tracks': 5}


def key(s):
    s = unidecode(str(s)).lower()
    s = re.sub(r'\(\d+\)', ' ', s)
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def load():
    d = {}
    for s in SRCS:
        df = pd.read_csv(os.path.join(W, 'clean', s + '.csv'), dtype=str, keep_default_na=False)
        df['tkey'] = df['name'].map(key) + ' ' + df['artist'].map(key)
        df['trk'] = df['tracks'].map(lambda x: ' '.join(key(t) for t in json.loads(x)) if x else '')
        d[s] = df
    return d


def topk(A, B, k, dense=False):
    """Indices of top-k columns of A@B.T per row (both L2-normalised)."""
    out_i, out_j = [], []
    for st in range(0, A.shape[0], 2000):
        S = A[st:st + 2000] @ B.T
        S = S if dense else S.toarray()
        idx = np.argpartition(-S, k, axis=1)[:, :k]
        val = np.take_along_axis(S, idx, 1)
        for r in range(idx.shape[0]):
            for c, v in zip(idx[r], val[r]):
                if v > 0:
                    out_i.append(st + r); out_j.append(c)
    return out_i, out_j


def main():
    d = load()
    emb = {s: np.load(os.path.join(W, 'emb', s + '.npy')) for s in SRCS}
    rows = []
    for a, b in PAIRS:
        A, B = d[a], d[b]
        meth = []
        ea, eb = emb[a], emb[b]
        for (x, y, flip) in [(ea, eb, False), (eb, ea, True)]:
            i, j = topk(x, y, K['emb'], dense=True)
            meth.append(('emb', (j, i) if flip else (i, j)))
        for col, k, kw in [('tkey', K['title'], dict(analyzer='char_wb', ngram_range=(3, 3), min_df=2, sublinear_tf=True)),
                           ('trk', K['tracks'], dict(analyzer='word', min_df=1, sublinear_tf=True))]:
            v = TfidfVectorizer(**kw).fit(pd.concat([A[col], B[col]]))
            xa, xb = v.transform(A[col]), v.transform(B[col])
            for (x, y, flip) in [(xa, xb, False), (xb, xa, True)]:
                i, j = topk(x, y, k)
                meth.append((col, (j, i) if flip else (i, j)))
        for m, (i, j) in meth:
            rows.append(pd.DataFrame({'id1': A.record_id.values[i], 'id2': B.record_id.values[j], 'pair': f'{a}-{b}', 'm': m}))
    c = pd.concat(rows)
    stat = c.groupby(['pair', 'm']).apply(lambda g: g[['id1', 'id2']].drop_duplicates().shape[0])
    print(stat)
    c = c.drop_duplicates(['id1', 'id2'])[['id1', 'id2', 'pair']]
    print(c.pair.value_counts())
    c.to_csv(os.path.join(W, 'cand.csv'), index=False)
    os.makedirs(os.path.join(SUB, 'blocking'), exist_ok=True)
    p = os.path.join(SUB, 'blocking', 'candidates.csv')
    c[['id1', 'id2']].to_csv(p + '.tmp', index=False)
    os.replace(p + '.tmp', p)


if __name__ == '__main__':
    main()
