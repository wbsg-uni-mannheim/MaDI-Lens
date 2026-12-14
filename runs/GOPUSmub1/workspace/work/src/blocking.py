"""Stage 3: blocking. Union of embedding kNN and character n-gram TF-IDF kNN (title, title+artist), per source pair."""
import os, re, json
import numpy as np, pandas as pd, torch
from sklearn.feature_extraction.text import TfidfVectorizer
from unidecode import unidecode

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE = f"{ROOT}/work/cache"; SUB = f"{ROOT}/submission"
SRCS = ["discogs", "lastfm", "musicbrainz"]
PAIRS = [("musicbrainz", "lastfm"), ("musicbrainz", "discogs"), ("lastfm", "discogs")]
K = 10
dev = "cuda" if torch.cuda.is_available() else "cpu"

def key(s):
    s = unidecode(str(s)).lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def topk_pairs(A, B, k):
    """A, B: dense L2-normalised torch tensors; returns set of (i,j) from top-k both directions."""
    out = set()
    for X, Y, flip in ((A, B, False), (B, A, True)):
        kk = min(k, Y.shape[0])
        for s in range(0, X.shape[0], 2048):
            sims = X[s:s + 2048] @ Y.T
            idx = sims.topk(kk, dim=1).indices.cpu().numpy()
            for r, row in enumerate(idx):
                for j in row:
                    out.add((int(j), s + r) if flip else (s + r, int(j)))
    return out

def tfidf_tensor(texts_a, texts_b):
    v = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 3), min_df=2, sublinear_tf=True)
    v.fit(list(texts_a) + list(texts_b))
    def T(x):
        m = v.transform(x).tocoo()
        t = torch.sparse_coo_tensor(np.vstack([m.row, m.col]), m.data.astype(np.float32), m.shape)
        return t.to_dense().to(dev) if m.shape[1] * m.shape[0] < 4e8 else t.to(dev)
    return T(texts_a), T(texts_b)

def main():
    df = {s: pd.read_csv(f"{CACHE}/norm_{s}.csv", dtype=str, keep_default_na=False) for s in SRCS}
    emb = {s: torch.tensor(np.load(f"{ROOT}/work/emb/{s}.npy"), dtype=torch.float32, device=dev) for s in SRCS}
    for s in SRCS:
        emb[s] = torch.nn.functional.normalize(emb[s], dim=1)
    rows = []
    stats = []
    for a, b in PAIRS:
        A, B = df[a], df[b]
        sets = {}
        sets["emb"] = topk_pairs(emb[a], emb[b], K)
        ta, tb = tfidf_tensor(A.name.map(key), B.name.map(key))
        sets["name"] = topk_pairs(ta, tb, K)
        del ta, tb
        ta, tb = tfidf_tensor((A.name + " " + A.artist).map(key), (B.name + " " + B.artist).map(key))
        sets["name_artist"] = topk_pairs(ta, tb, K)
        del ta, tb
        torch.cuda.empty_cache()
        allp = set().union(*sets.values())
        for m, s in sets.items():
            uniq = len(s - set().union(*[v for kk, v in sets.items() if kk != m]))
            stats.append((a, b, m, len(s), uniq))
        stats.append((a, b, "union", len(allp), len(A) * len(B)))
        ia, ib = A.record_id.values, B.record_id.values
        rows += [(ia[i], ib[j]) for i, j in allp]
    out = pd.DataFrame(rows, columns=["id1", "id2"]).drop_duplicates()
    os.makedirs(f"{SUB}/blocking", exist_ok=True)
    out.to_csv(f"{SUB}/blocking/candidates.csv.tmp", index=False)
    os.replace(f"{SUB}/blocking/candidates.csv.tmp", f"{SUB}/blocking/candidates.csv")
    print(pd.DataFrame(stats, columns=["a", "b", "method", "pairs", "unique_or_total"]).to_string())
    print("total candidates", len(out))

if __name__ == "__main__":
    main()
