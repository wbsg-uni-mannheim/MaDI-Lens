"""Stage 3: pair scoring (hand-weighted logistic model over similarity features), 1:1 assignment."""
import os, re, json
import numpy as np, pandas as pd
from common import *
from features import GEO

THRESH = 0.4
GEO_PAREN = re.compile(r'\(([^)]*)\)')


def paren_geo(name):
    for p in GEO_PAREN.findall(name):
        toks = set(re.sub(r'[^a-z ]', ' ', ascii_fold(p).lower()).split())
        if toks & GEO:
            return True
        from normalize import norm_country
        if norm_country(p):
            return True
    return False


def design(F, R):
    rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
    pg = {}
    for s in SOURCES:
        for rid, n in zip(R[s][IDCOL[s]], R[s][rawname[s]]):
            pg[rid] = paren_geo(n)
    name_eq = np.maximum(F.key_eq, F.nospace_eq)
    has_fc = (F.sb == 'fullcontact').astype(float)
    X = pd.DataFrame({
        'emb': F.emb, 'tfidf': F.tfidf, 'name_eq': name_eq, 'jw': F.jw, 'ratio': F.ratio,
        'cov_small': np.maximum(F.cov_small, name_eq), 'cov_large': np.maximum(F.cov_large, name_eq),
        'acro': F.acro, 'prefix': F.prefix, 'extra_geo': F.extra_geo,
        'country_pos': (F.country > 0).astype(float), 'country_neg': (F.country < 0).astype(float),
        'country_neg_fc': ((F.country < 0) & (has_fc > 0)).astype(float),
        'year_pos': (F.year > 0).astype(float), 'year_neg': (F.year < 0).astype(float), 'city': F.city,
        'res_n': np.minimum(F.res_n, 3), 'res_both': F.res_both, 'res_none': F.res_none, 'fin': F.fin,
        'pgeo': (F.id1.map(pg) | F.id2.map(pg)).astype(float), 'has_fc': has_fc,
        'df': ((F.sa == 'dbpedia') & (F.sb == 'forbes')).astype(float)}, index=F.index)
    return X


def _lr(X, m):
    z = m['intercept'] + sum(X[c] * w for c, w in m['coef'].items())
    return 1 / (1 + np.exp(-z))


def context(F, s1):
    """stage-2 design: stage-1 logit plus rank context within each source pair."""
    G = F[['id1', 'id2', 'sa', 'sb']].copy()
    G['s1'] = s1
    best1 = G.groupby('id1').s1.transform('max'); best2 = G.groupby('id2').s1.transform('max')
    def second(col):
        r = G.groupby(col).s1.rank(ascending=False, method='first')
        sec = G.s1.where(r == 2).groupby(G[col]).transform('max')
        return sec.fillna(0)
    sec1, sec2 = second('id1'), second('id2')
    oth1 = np.where(G.s1 >= best1, sec1, best1)  # best competing score on id1's side
    oth2 = np.where(G.s1 >= best2, sec2, best2)
    lg = np.log(np.clip(s1, 1e-6, 1 - 1e-6) / (1 - np.clip(s1, 1e-6, 1 - 1e-6)))
    mutual = ((G.s1 >= best1) & (G.s1 >= best2)).astype(float)
    gap = G.s1 - np.maximum(oth1, oth2)
    fc = ((F.sa == 'forbes') & (F.sb == 'fullcontact')).astype(float)
    return pd.DataFrame({'logit1': lg, 'mutual': mutual, 'gap': gap, 'fc_mutual': fc * mutual,
                         'fc_gap': fc * gap, 'fc_logit1': fc * lg}, index=F.index)


def score(F, R, stage=2):
    m = json.load(open(os.path.join(CACHE, 'matcher_lr.json')))
    s1 = _lr(design(F, R), m)
    if stage == 1:
        return s1
    m2 = json.load(open(os.path.join(CACHE, 'matcher_lr2.json')))
    return _lr(context(F, s1), m2)


def score_hand(F, R):
    rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
    pg = {}
    for s in SOURCES:
        for rid, n in zip(R[s][IDCOL[s]], R[s][rawname[s]]):
            pg[rid] = paren_geo(n)
    pgeo = (F.id1.map(pg) | F.id2.map(pg)).astype(float)
    has_fc = (F.sb == 'fullcontact').astype(float)
    name_eq = np.maximum(F.key_eq, F.nospace_eq)
    cs, cl = np.maximum(F.cov_small, name_eq), np.maximum(F.cov_large, name_eq)
    z = (-7.5 + 3.0 * cs + 5.0 * cl + 1.5 * name_eq + 4.0 * F.acro + 3.0 * (F.emb - 0.5) + 1.0 * F.ratio
         + np.where(F.country > 0, 1.0, np.where(F.country < 0, -2.5 + 1.5 * has_fc, 0.0))
         + 1.2 * F.year + 0.6 * F.city
         - 1.5 * F.extra_geo - 3.0 * pgeo)
    return 1 / (1 + np.exp(-z))


def one_to_one(P):
    """greedy max-score 1:1 within each source pair."""
    keep = []
    for (a, b), G in P.groupby(['sa', 'sb']):
        used1, used2 = set(), set()
        for r in G.sort_values('score', ascending=False).itertuples():
            if r.id1 in used1 or r.id2 in used2:
                continue
            used1.add(r.id1); used2.add(r.id2); keep.append(r.Index)
    return P.loc[keep]


def main():
    F = pd.read_pickle(os.path.join(CACHE, 'features.pkl'))
    R = {s: load(s) for s in SOURCES}
    F['score'] = score(F, R)
    F['decision'] = (F.score >= THRESH).astype(int)
    F.to_pickle(os.path.join(CACHE, 'scored.pkl'))
    out = F[['id1', 'id2', 'score', 'decision']].copy()
    out['score'] = out.score.round(6)
    write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
    M = one_to_one(F[F.decision == 1])
    M.to_pickle(os.path.join(CACHE, 'matches_1to1.pkl'))
    print(F.groupby(['sa', 'sb']).decision.sum().to_dict(), M.groupby(['sa', 'sb']).size().to_dict())


if __name__ == '__main__':
    main()
