"""Pair features for matching."""
import os, math
import numpy as np, pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler
from sklearn.feature_extraction.text import TfidfVectorizer
from common import *

GEO = set('''europe asia america americas africa australia india china japan uk usa us canada france germany italy spain brazil mexico
russia korea taiwan singapore malaysia thailand indonesia philippines vietnam turkey poland netherlands belgium sweden norway denmark
finland switzerland austria ireland israel argentina chile colombia peru egypt nigeria kenya south north east west international
global worldwide asean pacific emea middle srbija serbia hungary czech romania bulgaria greece portugal ukraine scotland wales england
london ontario quebec texas california new york zealand hong kong dubai uae saudi arabia qatar kuwait pakistan bangladesh sri lanka
latin nordic iberia benelux deutschland espana italia nederland polska alabama'''.split()) - {'international', 'global', 'worldwide', 'new'}
# descriptive words: a name differing from another only by these is still plausibly the same company
GENERIC = set('''international global worldwide industries industry industrial systems system technologies technology tech services
service solutions corporation company companies group holding holdings enterprises enterprise and of the de da do des la le
cos co brands brand products manufacturing worldwide intl partners inc financial bancorp bancshares'''.split())


def tok_weights(keys):
    dfc = {}
    for k in keys:
        for t in set(k.split()):
            dfc[t] = dfc.get(t, 0) + 1
    n = len(keys)
    return {t: math.log(n / c) * (0.25 if t in GENERIC else 1.0) + 0.05 for t, c in dfc.items()}


def align(ka, kb, W):
    """fuzzy token alignment; returns matched weight, weight a, weight b."""
    ta, tb = ka.split(), kb.split()
    wa = sum(W.get(t, 1) for t in ta); wb = sum(W.get(t, 1) for t in tb)
    used = set(); m = 0.0
    for t in ta:
        best, bj = 0, None
        for j, u in enumerate(tb):
            if j in used:
                continue
            s = 1.0 if t == u else (JaroWinkler.similarity(t, u) if min(len(t), len(u)) >= 4 else 0)
            if s > best:
                best, bj = s, j
        if best >= 0.9:
            used.add(bj); m += min(W.get(t, 1), W.get(tb[bj], 1))
    return m, wa, wb


def acronym(ka, kb):
    """does the single-token name equal the initials of the other name (with or without stop words)?"""
    for x, y in ((ka, kb), (kb, ka)):
        if len(x.split()) == 1 and 2 <= len(x) <= 6 and len(y.split()) >= 2:
            ys = y.split()
            if x == ''.join(t[0] for t in ys) or x == ''.join(t[0] for t in ys if t not in ('and', 'of', 'the', 'de')):
                return 1.0
    return 0.0


def build(cands, N, R):
    rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
    src_of, row_of = {}, {}
    for s in SOURCES:
        for i, rid in enumerate(N[s].record_id):
            src_of[rid] = s; row_of[rid] = i
    keys = {s: N[s].name.map(key) for s in SOURCES}
    allkeys = pd.concat(keys.values())
    W = tok_weights(list(allkeys))
    E = {s: emb(list(R[s][rawname[s]])) for s in SOURCES}
    tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True).fit(allkeys.replace('', 'x'))
    T = {s: tf.transform(keys[s].replace('', 'x')) for s in SOURCES}
    out = []
    cands = cands.assign(sa=cands.id1.map(src_of), sb=cands.id2.map(src_of),
                         i=cands.id1.map(row_of), j=cands.id2.map(row_of))
    for (a, b), G in cands.groupby(['sa', 'sb'], sort=False):
        I, J = G.i.values, G.j.values
        g = pd.DataFrame({'id1': G.id1.values, 'id2': G.id2.values, 'sa': a, 'sb': b})
        g['emb'] = (E[a][I] * E[b][J]).sum(1)
        g['tfidf'] = np.asarray(T[a][I].multiply(T[b][J]).sum(1)).ravel()
        na, nb = N[a].iloc[I].reset_index(drop=True), N[b].iloc[J].reset_index(drop=True)
        ka, kb = keys[a].values[I], keys[b].values[J]
        rows = []
        for x, y in zip(ka, kb):
            m, wa, wb = align(x, y, W)
            xs, ys = x.replace(' ', ''), y.replace(' ', '')
            rows.append((float(x == y and x != ''), float(xs == ys and xs != ''),
                         JaroWinkler.similarity(x, y), fuzz.ratio(xs, ys) / 100,
                         m / max(min(wa, wb), 1e-9), m / max(wa, wb, 1e-9), acronym(x, y),
                         float(bool(xs) and bool(ys) and (xs.startswith(ys) or ys.startswith(xs))),
                         float(any(t in GEO for t in set(x.split()) ^ set(y.split())))))
        g[['key_eq', 'nospace_eq', 'jw', 'ratio', 'cov_small', 'cov_large', 'acro', 'prefix', 'extra_geo']] = rows
        res = []
        for x, y in zip(ka, kb):
            sx, sy = set(x.split()), set(y.split())
            rx = [t for t in sx - sy if t not in GENERIC and not any(JaroWinkler.similarity(t, u) >= 0.9 for u in sy)]
            ry = [t for t in sy - sx if t not in GENERIC and not any(JaroWinkler.similarity(t, u) >= 0.9 for u in sx)]
            res.append((max(len(rx), len(ry)), float(bool(rx) and bool(ry)), float(len(rx) + len(ry) == 0)))
        g[['res_n', 'res_both', 'res_none']] = res
        fin = []
        for att in ('revenue', 'assets'):
            va = pd.to_numeric(na[att], errors='coerce').values; vb = pd.to_numeric(nb[att], errors='coerce').values
            with np.errstate(all='ignore'):
                lr = np.abs(np.log(va / vb))
            fin.append(np.where(np.isnan(lr), 0.0, np.where(lr < 0.3, 1.0, np.where(lr > 1.2, -1.0, 0.0))))
        g['fin'] = np.clip(fin[0] + fin[1], -1, 1)
        ca, cb = na.country.values, nb.country.values
        hk = lambda c: 'China' if c in ('Hong Kong SAR China', 'Macao SAR China') else c
        g['country'] = [0.0 if not (x and y) else (1.0 if x == y else (0.0 if hk(x) == hk(y) else -1.0)) for x, y in zip(ca, cb)]
        g['year'] = [0.0 if not (x and y) else (1.0 if abs(int(x[:4]) - int(y[:4])) <= 1 else -1.0)
                     for x, y in zip(na.founded.values, nb.founded.values)]
        cia, cib = na.city.map(key).values, nb.city.map(key).values
        g['city'] = [0.0 if not (x and y) else (1.0 if x == y or x in y or y in x else -1.0) for x, y in zip(cia, cib)]
        out.append(g)
    return pd.concat(out, ignore_index=True)


def main():
    N = {s: pd.read_pickle(os.path.join(CACHE, f'norm_{s}.pkl')) for s in SOURCES}
    R = {s: load(s) for s in SOURCES}
    cands = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
    F = build(cands, N, R)
    F.to_pickle(os.path.join(CACHE, 'features.pkl'))
    print(F.describe().T)


if __name__ == '__main__':
    main()
