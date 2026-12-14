"""Candidate generation for the 3 source pairs: union of embedding kNN, char-ngram TF-IDF kNN on names, exact name key."""
import pandas as pd, numpy as np, re, os, unicodedata
from sklearn.feature_extraction.text import TfidfVectorizer
K_EMB, K_TF = 10, 10
SRC = ['dbpedia', 'forbes', 'fullcontact']
PAIRS = [('forbes', 'dbpedia'), ('forbes', 'fullcontact'), ('fullcontact', 'dbpedia')]
def key(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'\b(the|group|holdings?|international|of|and)\b', ' ', s.replace('&', ' and '))
    return re.sub(r'[^a-z0-9]', '', s)
def topk(S, k):
    k = min(k, S.shape[1]); idx = np.argpartition(-S, k-1, axis=1)[:, :k]; return idx
def main():
    N = {s: pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False) for s in SRC}
    E = {}
    for s in SRC:
        e = np.load(f'work/emb/{s}.npy').astype(np.float32); E[s] = e / np.linalg.norm(e, axis=1, keepdims=True)
    rows = []
    for a, b in PAIRS:
        A, B = N[a], N[b]; got = set()
        # embedding kNN both directions
        S = E[a] @ E[b].T
        for i, js in enumerate(topk(S, K_EMB)): got.update((i, j) for j in js)
        for j, is_ in enumerate(topk(S.T, K_EMB // 2)): got.update((i, j) for i in is_)
        # tfidf char ngrams on names
        tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4), min_df=1).fit(list(A.name) + list(B.name))
        X, Y = tf.transform(A.name), tf.transform(B.name)
        T = (X @ Y.T).toarray()
        for i, js in enumerate(topk(T, K_TF)): got.update((i, j) for j in js)
        for j, is_ in enumerate(topk(T.T, K_TF // 2)): got.update((i, j) for i in is_)
        # exact key
        kb = {}
        for j, n in enumerate(B.name): kb.setdefault(key(n), []).append(j)
        for i, n in enumerate(A.name):
            k = key(n)
            if k: got.update((i, j) for j in kb.get(k, []))
        print(a, b, len(got))
        for i, j in got: rows.append((A.record_id[i], B.record_id[j]))
    df = pd.DataFrame(rows, columns=['id1', 'id2']).drop_duplicates().sort_values(['id1', 'id2']).reset_index(drop=True)
    df.to_csv('work/candidates.csv', index=False)
    os.makedirs('submission/blocking', exist_ok=True)
    df.to_csv('submission/blocking/candidates.csv.tmp', index=False); os.replace('submission/blocking/candidates.csv.tmp', 'submission/blocking/candidates.csv')
    print('total', len(df))
if __name__ == '__main__': main()
