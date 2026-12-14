"""Stage 3: blocking. Union of top-k TF-IDF neighbours on title, title+artist, and tracklist."""
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from common import load, PAIRS, SUB, CACHE, write_csv

K = {'title': 10, 'ta': 10, 'tracks': 5}


def topk(A, B, k):
    """for each row in A, top-k rows of B by cosine (sparse)"""
    res = []
    for st in range(0, A.shape[0], 2000):
        S = (A[st:st + 2000] @ B.T).toarray()
        kk = min(k, S.shape[1])
        idx = np.argpartition(-S, kk - 1, axis=1)[:, :kk]
        for i in range(S.shape[0]):
            for j in idx[i]:
                if S[i, j] > 0.1:
                    res.append((st + i, j))
    return res


def main():
    D = load()
    texts = {
        'title': lambda d: d.n_s,
        'ta': lambda d: d.n_s + ' | ' + d.a_s,
        'tracks': lambda d: [' | '.join(t) for t in d.t_s],
    }
    allp = set()
    for a, b in PAIRS:
        da, db = D[a], D[b]
        for key, f in texts.items():
            ta, tb = list(f(da)), list(f(db))
            vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True, min_df=1)
            vec.fit(ta + tb)
            A, B = vec.transform(ta), vec.transform(tb)
            p = topk(A, B, K[key]) + [(i, j) for j, i in topk(B, A, K[key])]
            for i, j in p:
                allp.add((da.record_id[i], db.record_id[j]))
        print(a, b, len(allp))
    c = pd.DataFrame(sorted(allp), columns=['id1', 'id2'])
    write_csv(c, f'{SUB}/blocking/candidates.csv')
    print('candidates', len(c))


if __name__ == '__main__':
    main()
