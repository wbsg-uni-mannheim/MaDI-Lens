"""Stage 3: blocking. Union of top-k neighbours under several TF-IDF views, per source pair."""
import json, os
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from common import *

K = 15


def load_norm():
    return {s: pd.read_csv(os.path.join(SUB, 'normalization', s + '.csv'), dtype=str, keep_default_na=False)
            for s in SOURCES}


def views(df):
    tr = df['tracks'].map(lambda s: ' '.join(key(t) for t in json.loads(s)) if s else '')
    return {
        'title': df['name'].map(key),
        'artist_title': (df['artist'] + ' ' + df['name']).map(key),
        'tracks': tr,
    }


def topk(a_txt, b_txt, analyzer, ngram, k):
    vec = TfidfVectorizer(analyzer=analyzer, ngram_range=ngram, min_df=1, sublinear_tf=True)
    vec.fit(pd.concat([a_txt, b_txt]))
    A, B = vec.transform(a_txt), vec.transform(b_txt)
    out = set()
    for i0 in range(0, A.shape[0], 2000):
        S = (A[i0:i0 + 2000] @ B.T).toarray()
        idx = np.argpartition(-S, min(k, S.shape[1] - 1), axis=1)[:, :k]
        for r in range(S.shape[0]):
            for c in idx[r]:
                if S[r, c] > 0.2:
                    out.add((i0 + r, c))
    return out


def block(norm):
    pairs = set()
    V = {s: views(norm[s]) for s in SOURCES}
    for s1, s2 in [('discogs', 'lastfm'), ('discogs', 'musicbrainz'), ('lastfm', 'musicbrainz')]:
        got = set()
        for v, an, ng in [('title', 'char_wb', (3, 3)), ('artist_title', 'char_wb', (3, 3)), ('tracks', 'word', (1, 2))]:
            a, b = V[s1][v], V[s2][v]
            ma, mb = a != '', b != ''
            ia, ib = np.where(ma)[0], np.where(mb)[0]
            # query from the smaller side and from the larger side
            for i, j in topk(a[ma].reset_index(drop=True), b[mb].reset_index(drop=True), an, ng, K):
                got.add((ia[i], ib[j]))
            for j, i in topk(b[mb].reset_index(drop=True), a[ma].reset_index(drop=True), an, ng, K):
                got.add((ia[i], ib[j]))
        ids1, ids2 = norm[s1]['record_id'].values, norm[s2]['record_id'].values
        print(s1, s2, len(got))
        pairs |= {(ids1[i], ids2[j]) for i, j in got}
    return pd.DataFrame(sorted(pairs), columns=['id1', 'id2'])


if __name__ == '__main__':
    cand = block(load_norm())
    write_csv(cand, os.path.join(SUB, 'blocking', 'candidates.csv'))
    print('candidates', len(cand))
