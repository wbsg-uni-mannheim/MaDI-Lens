"""Pairwise similarity features for all candidate pairs -> work/features.csv"""
import pandas as pd, numpy as np, re, json, unicodedata
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler
from sklearn.feature_extraction.text import TfidfVectorizer
SRC = ['dbpedia', 'forbes', 'fullcontact']
def src_of(i):
    return 'forbes' if 'forbes.com' in i else 'dbpedia' if 'dbpedia.org' in i else 'fullcontact'
def clean(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower().replace('&', ' and ')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]', ' ', s)).strip()
STOP = {'the','of','and','group','holdings','holding','international','company','corporation','inc','ltd','plc','co','sa','ag'}
def toks(s): return [t for t in clean(s).split() if t not in STOP]
def ppl(v):
    if not v: return set()
    return {clean(x) for x in json.loads(v)}
def main():
    N = {s: pd.read_csv(f'work/norm/{s}.csv', dtype=str, keep_default_na=False).set_index('record_id') for s in SRC}
    allrec = pd.concat([N[s].assign(src=s) for s in SRC])
    E = {}
    for s in SRC:
        e = np.load(f'work/emb/{s}.npy').astype(np.float32); e /= np.linalg.norm(e, axis=1, keepdims=True)
        E.update(dict(zip(N[s].index, e)))
    cand = pd.read_csv('work/candidates.csv', dtype=str)
    import sys, os; sys.path.insert(0, os.path.dirname(__file__)); from normalize import CMAP, REGIONS
    raw = {}
    for f_, idc, nc in [('dbpedia', 'entity_uri', 'org_name'), ('forbes', 'forbes_url', 'company'), ('fullcontact', 'Attribute_1', 'Attribute_2')]:
        r_ = pd.read_csv(f'task/input/data/{f_}.csv', dtype=str, keep_default_na=False); raw.update(dict(zip(r_[idc], r_[nc])))
    def paren(i):
        m = re.findall(r'\(([^)]*)\)', raw.get(i, ''))
        if not m: return 0
        q = m[-1].strip()
        return 2 if (q.lower() in CMAP or q in REGIONS or any(w.lower() in CMAP for w in q.split())) else 1
    geo = set(CMAP) | {x.lower() for x in REGIONS}
    def geo_tok(n): return {t for t in clean(n).split() if t in geo}
    names = allrec.name.to_dict()
    # idf over name tokens
    from collections import Counter
    df_ = Counter(t for n in allrec.name for t in set(toks(n))); Nn = len(allrec)
    idf = {t: np.log(Nn / (1 + c)) for t, c in df_.items()}
    tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 4)).fit(allrec.name)
    X1 = tf.transform(cand.id1.map(names)); X2 = tf.transform(cand.id2.map(names))
    tfcos = np.asarray(X1.multiply(X2).sum(1)).ravel()
    F = []
    for r in cand.itertuples():
        a, b = allrec.loc[r.id1], allrec.loc[r.id2]
        na, nb = a['name'], b['name']; ca, cb = clean(na), clean(nb)
        ta, tb = set(toks(na)), set(toks(nb))
        inter = ta & tb; uni = ta | tb
        wj = sum(idf.get(t, 10) for t in inter) / max(1e-9, sum(idf.get(t, 10) for t in uni))
        f = {
         'emb': float(E[r.id1] @ E[r.id2]), 'tfcos': 0,
         'jw': JaroWinkler.similarity(ca, cb), 'tsr': fuzz.token_set_ratio(ca, cb) / 100, 'tsort': fuzz.token_sort_ratio(ca, cb) / 100,
         'ratio': fuzz.ratio(ca, cb) / 100, 'partial': fuzz.partial_ratio(ca, cb) / 100,
         'exact': float(''.join(sorted(ta)) == ''.join(sorted(tb)) and len(ta) > 0), 'wjac': wj,
         'first_tok': float(bool(toks(na)) and bool(toks(nb)) and toks(na)[0] == toks(nb)[0]),
         'len_diff': abs(len(ta) - len(tb)), 'acr': float(''.join(t[0] for t in clean(na).split()) == cb.replace(' ', '') or ''.join(t[0] for t in clean(nb).split()) == ca.replace(' ', '')),
        }
        for att in ['country', 'city']:
            x, y = a[att], b[att]
            f[att] = -1 if not x or not y else float(clean(x) == clean(y))
        x, y = a['founded'], b['founded']
        f['year_diff'] = -1 if not x or not y else min(50, abs(int(x[:4]) - int(y[:4])))
        x, y = a['industry'], b['industry']
        f['industry'] = -1 if not x or not y else float(x == y)
        for att in ['assets', 'revenue']:
            x, y = a[att], b[att]
            f[att] = -1 if not x or not y else min(5, abs(np.log10((float(x) + 1) / (float(y) + 1))))
        pa, pb = ppl(a['keypeople']), ppl(b['keypeople'])
        f['people'] = -1 if not pa or not pb else len(pa & pb) / len(pa | pb)
        f['pair'] = {('forbes','dbpedia'):0, ('forbes','fullcontact'):1, ('fullcontact','dbpedia'):2}[(a['src'], b['src'])]
        pa_, pb_ = paren(r.id1), paren(r.id2)
        f['paren_geo'] = float(pa_ == 2 or pb_ == 2); f['paren_any'] = float(pa_ > 0 or pb_ > 0)
        ga, gb = geo_tok(raw.get(r.id1, '')), geo_tok(raw.get(r.id2, ''))
        f['geo_extra'] = float(ga != gb)
        F.append(f)
    F = pd.DataFrame(F); F['tfcos'] = tfcos
    out = pd.concat([cand, F], axis=1)
    # rank features: rank of tfcos/emb among candidates of id1 and id2
    for c in ['tfcos', 'emb', 'wjac']:
        out[c + '_r1'] = out.groupby('id1')[c].rank(ascending=False, method='min')
        out[c + '_r2'] = out.groupby('id2')[c].rank(ascending=False, method='min')
        out[c + '_gap1'] = out.groupby('id1')[c].transform('max') - out[c]
        out[c + '_gap2'] = out.groupby('id2')[c].transform('max') - out[c]
    out.to_pickle('work/features.pkl')
    print(out.shape)
if __name__ == '__main__': main()
