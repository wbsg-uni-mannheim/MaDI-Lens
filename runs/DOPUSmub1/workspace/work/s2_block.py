"""Stage 2: blocking. TF-IDF top-k neighbours on several views, per source pair."""
import json
import os
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from common import SOURCES, SUB, CACHE, key, write_csv

N = {s: pd.read_pickle(os.path.join(CACHE, f"norm_{s}.pkl")) for s in SOURCES}


def tracks_text(t):
    return " ".join(key(x) for x in json.loads(t)) if t else ""


VIEWS = {
    "title": lambda df: df["name"].map(key),
    "title_artist": lambda df: (df["name"] + " " + df["artist"]).map(key),
    "tracks": lambda df: df["tracks"].map(tracks_text),
}
K = {"title": 10, "title_artist": 10, "tracks": 5}
PAIRS = [("discogs", "lastfm"), ("discogs", "musicbrainz"), ("lastfm", "musicbrainz")]


def topk(A, B, k, minsim=0.2):
    """for every row of B (smaller side) return top-k rows of A"""
    out = []
    for st in range(0, B.shape[0], 2000):
        S = (B[st:st + 2000] @ A.T).toarray()
        idx = np.argpartition(-S, k, axis=1)[:, :k]
        for r in range(S.shape[0]):
            for c in idx[r]:
                if S[r, c] >= minsim:
                    out.append((c, st + r))
    return out


cands = set()
for a, b in PAIRS:
    for v, f in VIEWS.items():
        ta, tb = f(N[a]), f(N[b])
        an = "char_wb" if v != "tracks" else "word"
        vec = TfidfVectorizer(analyzer=an, ngram_range=(3, 3) if an == "char_wb" else (1, 2),
                              min_df=1, sublinear_tf=True)
        vec.fit(pd.concat([ta, tb]))
        A, B = vec.transform(ta), vec.transform(tb)
        ida, idb = N[a].record_id.values, N[b].record_id.values
        empt_a = (ta == "").values; empt_b = (tb == "").values
        for i, j in topk(A, B, K[v]):
            if not empt_a[i] and not empt_b[j]:
                cands.add((ida[i], idb[j]))
        # also reverse direction for title view (small side neighbours of big side)
        if v == "title":
            for j, i in topk(B, A, 3, 0.5):
                cands.add((ida[i], idb[j]))
    print(a, b, sum(1 for x in cands if x[0].startswith(a[:4].replace('last','last')) ), flush=True)
c = pd.DataFrame(sorted(cands), columns=["id1", "id2"])
write_csv(c, os.path.join(SUB, "blocking", "candidates.csv"))
c.to_pickle(os.path.join(CACHE, "cands.pkl"))
print(len(c))
