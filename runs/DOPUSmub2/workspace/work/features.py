"""Pairwise similarity features for candidate pairs."""
import json, os, re
import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process
from common import *

ART_STOP = {'and', 'feat', 'featuring', 'ft', 'with', 'vs'}


def art_tokens(s):
    s = re.sub(r'\(\d+\)', ' ', s or '')  # discogs disambiguation "(2)"
    raw = re.findall(r"[^\s|,/&]+", unidecode(s).lower())
    out = []
    for t in raw:
        abbr = t.endswith('.') and len(re.sub(r'\W', '', t)) == 1
        k = re.sub(r'[^a-z0-9]', '', t)
        if k and k not in ART_STOP:
            out.append((k, abbr))
    return out


def _tok_match(x, y):
    (tx, ax), (ty, ay) = x, y
    if tx == ty:
        return 1.0
    if ax or ay:
        return 1.0 if tx[0] == ty[0] and not (ax and ay) else 0.0
    if min(len(tx), len(ty)) > 3:
        r = fuzz.ratio(tx, ty) / 100
        return r if r >= 0.8 else 0.0
    return 0.0


def _dice(A, B):
    """Greedy token alignment; unmatched 'the' tokens are ignored."""
    if not A or not B:
        return 0.0
    cand = sorted(((_tok_match(x, y), i, j) for i, x in enumerate(A) for j, y in enumerate(B)), reverse=True)
    ua, ub, tot = set(), set(), 0.0
    for sc, i, j in cand:
        if sc <= 0:
            break
        if i in ua or j in ub:
            continue
        ua.add(i); ub.add(j); tot += sc
    na = len(A) - sum(1 for i, t in enumerate(A) if i not in ua and t[0] == 'the')
    nb = len(B) - sum(1 for j, t in enumerate(B) if j not in ub and t[0] == 'the')
    return 2 * tot / max(na + nb, 1)


def artist_sim(a, b):
    va = [a] + (a.split('|') if '|' in a else [])
    vb = [b] + (b.split('|') if '|' in b else [])
    best = 0.0
    for x in va:
        for y in vb:
            best = max(best, _dice(art_tokens(x), art_tokens(y)))
    return best


def strip_paren(s):
    return re.sub(r'\s*[\(\[].*?[\)\]]', '', s)


def title_sims(a, b):
    ka, kb = key(a), key(b)
    pa, pb = key(strip_paren(a)), key(strip_paren(b))
    na, nb = set(re.findall(r'\d+', ka)), set(re.findall(r'\d+', kb))
    return (fuzz.ratio(ka, kb) / 100, fuzz.token_set_ratio(ka, kb) / 100,
            fuzz.ratio(pa, pb) / 100, float(ka == kb), float(bool(na ^ nb)))


IDF = {}


def build_idf(norm):
    from collections import Counter
    c = Counter()
    n = 0
    for s in SOURCES:
        for t in norm[s]['tracks']:
            if t:
                n += 1
                c.update({key(x) for x in json.loads(t)})
    IDF.clear()
    IDF.update({k: np.log(n / v) for k, v in c.items()})
    IDF['__max__'] = np.log(n)


def track_sims(ta, tb):
    if not ta or not tb:
        return (np.nan,) * 6
    A, B = [key(t) for t in ta], [key(t) for t in tb]
    M = process.cdist(A, B, scorer=fuzz.ratio) / 100
    ra, rb = M.max(axis=1), M.max(axis=0)
    sa, sb = ra.mean(), rb.mean()
    exact = len(set(A) & set(B)) / max(len(set(A) | set(B)), 1)
    mx = IDF['__max__']
    wa = np.array([IDF.get(x, mx) for x in A]); wb = np.array([IDF.get(x, mx) for x in B])
    cov_a = (wa * (ra >= 0.85)).sum() / wa.sum() if wa.sum() > 0 else 0
    cov_b = (wb * (rb >= 0.85)).sum() / wb.sum() if wb.sum() > 0 else 0
    ua = {x: w for x, w, r in zip(A, wa, ra) if r >= 0.85}
    ub = {x: w for x, w, r in zip(B, wb, rb) if r >= 0.85}
    info = min(sum(ua.values()), sum(ub.values()))
    return (min(sa, sb), max(sa, sb), exact, min(cov_a, cov_b), info, min(len(A), len(B)))


def compute(cand, norm):
    rec = {}
    for s in SOURCES:
        for d in norm[s].to_dict('records'):
            rec[d['record_id']] = {
                'name': d['name'], 'artist': d['artist'], 'date': d['release-date'],
                'country': d['release-country'],
                'tracks': json.loads(d['tracks']) if d['tracks'] else [],
                'dur': int(d['duration']) if d['duration'] else None}
    if not IDF:
        build_idf(norm)
    rows = []
    for i1, i2 in zip(cand.id1, cand.id2):
        a, b = rec[i1], rec[i2]
        t = title_sims(a['name'], b['name'])
        ar = artist_sim(a['artist'], b['artist'])
        tr = track_sims(a['tracks'], b['tracks'])
        ntr = (len(a['tracks']), len(b['tracks']))
        dd = abs(a['dur'] - b['dur']) if a['dur'] and b['dur'] else np.nan
        dr = dd / max(a['dur'], b['dur']) if dd == dd else np.nan
        if a['date'] and b['date']:
            de = float(a['date'] == b['date']); ye = float(a['date'][:4] == b['date'][:4])
        else:
            de = ye = np.nan
        ce = float(key(a['country']) == key(b['country'])) if a['country'] and b['country'] else np.nan
        rows.append((*t, ar, *tr, ntr[0] == ntr[1] if ntr[0] and ntr[1] else np.nan,
                     dd, dr, de, ye, ce))
    cols = ['t_ratio', 't_set', 't_core', 't_exact', 't_numdiff', 'artist', 'tr_min', 'tr_max', 'tr_exact',
            'tr_wcov', 'tr_info', 'tr_n',
            'ntr_eq', 'dur_diff', 'dur_rel', 'date_eq', 'year_eq', 'country_eq']
    F = pd.DataFrame(rows, columns=cols)
    F['ntr_eq'] = F['ntr_eq'].astype(float)
    return pd.concat([cand.reset_index(drop=True), F], axis=1)
