"""Candidate generation across all source pairs: embedding kNN + TF-IDF kNN + shared code tokens."""
import os, re, itertools
import numpy as np, pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
SRC = [f'dataset_{i}' for i in range(1, 5)]
K_EMB, K_TF = 10, 10

def load():
    recs = []
    for i, s in enumerate(SRC):
        d = pd.read_pickle(f'{B}/work/norm/{s}.pkl')
        d['source'] = s
        d['row'] = np.arange(len(d))
        recs.append(d)
    return recs

def code_tokens(r):
    txt = ' '.join(str(r[c]) for c in ('title', 'model', 'model_number') if r[c])
    toks = set()
    for t in re.findall(r'[A-Za-z0-9\-]+', txt):
        t2 = t.replace('-', '').lower()
        if len(t2) >= 6 and re.search(r'\d', t2) and re.search(r'[a-z]', t2) and not re.fullmatch(r'\d+(gb|tb|mb|mhz|rpm|gbps|mbs)', t2):
            toks.add(t2)
    if r['model_number']:
        toks.add(re.sub(r'[^a-z0-9]', '', r['model_number'].lower()))
    return toks

def block_text(r):
    return ' '.join(str(r[c]) for c in ('brand', 'title', 'model', 'model_number') if r[c]).lower()

def main():
    recs = load()
    embs = [np.load(f'{B}/work/emb/d{i+1}.npy') for i in range(4)]
    embs = [e / np.linalg.norm(e, axis=1, keepdims=True) for e in embs]
    alltxt = pd.concat([d.apply(block_text, axis=1) for d in recs])
    vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, sublinear_tf=True).fit(alltxt)
    tf = [vec.transform(d.apply(block_text, axis=1)) for d in recs]
    toks = [d.apply(code_tokens, axis=1).tolist() for d in recs]
    pairs = {}
    for a, b in itertools.combinations(range(4), 2):
        A, Bd = recs[a], recs[b]
        ta = A.product_type.values; tb = Bd.product_type.values
        compat = (ta[:, None] == tb[None, :]) | pd.isna(ta)[:, None] | pd.isna(tb)[None, :]
        for name, S in (('emb', embs[a] @ embs[b].T), ('tfidf', (tf[a] @ tf[b].T).toarray())):
            S = np.where(compat, S, -1)
            k = K_EMB if name == 'emb' else K_TF
            for i in range(S.shape[0]):
                for j in np.argsort(-S[i])[:k]:
                    pairs.setdefault((a, i, b, j), set()).add(name)
            for j in range(S.shape[1]):
                for i in np.argsort(-S[:, j])[:k]:
                    pairs.setdefault((a, i, b, j), set()).add(name)
        inv = {}
        for j, ts in enumerate(toks[b]):
            for t in ts: inv.setdefault(t, []).append(j)
        for i, ts in enumerate(toks[a]):
            for t in ts:
                js = inv.get(t, [])
                if len(js) <= 5:
                    for j in js: pairs.setdefault((a, i, b, j), set()).add('code')
    rows = []
    for (a, i, b, j), m in pairs.items():
        rows.append((recs[a].id.iat[i], recs[b].id.iat[j], SRC[a], SRC[b], i, j, '|'.join(sorted(m))))
    cand = pd.DataFrame(rows, columns=['id1', 'id2', 's1', 's2', 'r1', 'r2', 'methods'])
    os.makedirs(f'{B}/work/state', exist_ok=True)
    cand.to_pickle(f'{B}/work/state/candidates.pkl')
    os.makedirs(f'{B}/submission/blocking', exist_ok=True)
    p = f'{B}/submission/blocking/candidates.csv'
    cand[['id1', 'id2']].to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
    print(len(cand), cand.groupby(['s1', 's2']).size().to_dict())
    print(cand.methods.value_counts().to_dict())

if __name__ == '__main__':
    main()
