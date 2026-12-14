"""Stage: blocking. Union of top-k neighbours (both directions) over (a) record embeddings,
(b) TF-IDF char-3gram on title, (c) TF-IDF word+char on artist+title. Per source pair."""
import pandas as pd, numpy as np, re, os, torch, unicodedata
from sklearn.feature_extraction.text import TfidfVectorizer
SRC = ['discogs', 'lastfm', 'musicbrainz']
PAIRS = [('musicbrainz', 'discogs'), ('musicbrainz', 'lastfm'), ('lastfm', 'discogs')]
K = dict(emb=10, title=10, at=10)
dev = 'cuda' if torch.cuda.is_available() else 'cpu'

def key(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9 ]+', ' ', s)

def det_topk(sim, k):
    """Deterministic top-k: fetch k+8, round scores, stable sort by (-score, column index)."""
    kk = min(k + 8, sim.shape[1])
    v, ix = sim.topk(kk, dim=1)
    v = np.round(v.cpu().numpy().astype(np.float64), 5); ix = ix.cpu().numpy()
    o = np.lexsort((ix, -v), axis=1) if False else np.array([np.lexsort((ix[r], -v[r])) for r in range(len(ix))])
    return np.take_along_axis(ix, o, 1)[:, :min(k, sim.shape[1])]

def topk_pairs(A, B, k):
    """A,B row-normalised dense/sparse matrices -> set of (i,j) top-k in both directions."""
    out = set()
    A = torch.tensor(A, device=dev); B = torch.tensor(B, device=dev)
    for X, Y, flip in [(A, B, False), (B, A, True)]:
        for s in range(0, X.shape[0], 2048):
            sim = X[s:s + 2048] @ Y.T
            idx = det_topk(sim, k)
            for r, row in enumerate(idx):
                for j in row:
                    out.add((j, s + r) if flip else (s + r, j))
    return out

def tfidf(texts_a, texts_b, **kw):
    v = TfidfVectorizer(**kw).fit(list(texts_a) + list(texts_b))
    from sklearn.decomposition import TruncatedSVD
    Xa, Xb = v.transform(texts_a), v.transform(texts_b)
    return Xa, Xb

def sparse_topk(Xa, Xb, k):
    out = set()
    for X, Y, flip in [(Xa, Xb, False), (Xb, Xa, True)]:
        Yt = torch.sparse_csr_tensor(torch.tensor(Y.indptr), torch.tensor(Y.indices), torch.tensor(Y.data, dtype=torch.float32), size=Y.shape, device=dev)
        for s in range(0, X.shape[0], 1024):
            xs = torch.tensor(X[s:s + 1024].toarray(), dtype=torch.float32, device=dev)
            sim = (Yt @ xs.T).T
            idx = det_topk(sim, k)
            for r, row in enumerate(idx):
                for j in row:
                    out.add((j, s + r) if flip else (s + r, j))
    return out

def main():
    N = {s: pd.read_pickle(f'work/norm/{s}.pkl') for s in SRC}
    E = {s: np.load(f'work/emb/{s}.npy') for s in SRC}
    for s in SRC: E[s] /= np.linalg.norm(E[s], axis=1, keepdims=True) + 1e-9
    rows = []
    for a, b in PAIRS:
        ta, tb = N[a]['name'].map(key), N[b]['name'].map(key)
        aa = (N[a]['artist'].map(key) + ' ' + ta); ab = (N[b]['artist'].map(key) + ' ' + tb)
        sets = {}
        sets['emb'] = topk_pairs(E[a], E[b], K['emb'])
        Xa, Xb = tfidf(ta, tb, analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True)
        sets['title'] = sparse_topk(Xa, Xb, K['title'])
        Xa, Xb = tfidf(aa, ab, analyzer='word', sublinear_tf=True)
        sets['at'] = sparse_topk(Xa, Xb, K['at'])
        allp = set().union(*sets.values())
        for nm, st in sets.items():
            uniq = len(st - set().union(*[v for k2, v in sets.items() if k2 != nm]))
            print(f'{a}-{b} {nm}: {len(st)} unique {uniq}')
        print(f'{a}-{b} union {len(allp)} of {len(ta) * len(tb)}')
        ia, ib = N[a]['record_id'].values, N[b]['record_id'].values
        rows += [(ia[i], ib[j], a, b) for i, j in allp]
    c = pd.DataFrame(rows, columns=['id1', 'id2', 's1', 's2'])
    c.to_pickle('work/candidates.pkl')
    os.makedirs('submission/blocking', exist_ok=True)
    c[['id1', 'id2']].to_csv('submission/blocking/candidates.csv.tmp', index=False)
    os.replace('submission/blocking/candidates.csv.tmp', 'submission/blocking/candidates.csv')
    print(len(c))

if __name__ == '__main__':
    main()
