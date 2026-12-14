"""Pairwise similarity features for candidate pairs."""
import numpy as np, pandas as pd
from rapidfuzz import fuzz, process
from common import load, SUB, CACHE

ART_STOP = {'the', 'and', 'feat', 'featuring', 'ft', 'vs', 'with', 'a'}
ART_WEAK = {'orchestra', 'band', 'brothers', 'quartet', 'trio', 'cast', 'group', 'ensemble', 'sisters', 'boys', 'project',
            'philharmonic', 'symphony', 'dj', 'mc', 'his', 'de', 'los', 'la', 'le', 'el', 'experience', 'singers', 'choir',
            'quintet', 'all', 'stars', 'family', 'gang', 'crew', 'string', 'soundtrack', 'original', 'artists', 'various'}


def art_sim(x, y):
    if not x or not y:
        return 0.0
    if x == y or x.replace(' ', '') == y.replace(' ', ''):
        return 1.0
    tx = [t for t in x.split() if t not in ART_STOP] or x.split()
    ty = [t for t in y.split() if t not in ART_STOP] or y.split()
    if len(tx) > len(ty):
        tx, ty = ty, tx
    m, full = 0, 0
    used = set()
    for t in tx:
        for k, u in enumerate(ty):
            if k in used:
                continue
            if (t == u and len(t) > 1) or (len(t) > 3 and len(u) > 3 and fuzz.ratio(t, u) >= 85):
                m += 1; full += (t not in ART_WEAK); used.add(k); break
            if (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)):
                m += 1; used.add(k); break
    if full == 0:
        return min(0.3, fuzz.ratio(x, y) / 100)
    cov = (full + 0.6 * (m - full)) / len(tx)
    return max(cov * (0.6 + 0.4 * len(tx) / len(ty)), fuzz.ratio(x, y) / 100)


NUMW = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8',
        'nine': '9', 'ten': '10', 'i': '1', 'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7'}


def nums(x):
    return {NUMW.get(t, t.lstrip('0') or '0') for t in x.split() if t.isdigit() or t in NUMW}


def num_mismatch(x, y):
    a, b = nums(x), nums(y)
    if a == b:
        return 0.0
    return 1.0 if (a and b) else 0.5


def title_sim(x, y):
    if not x or not y:
        return 0.0
    lx, ly = len(x.split()), len(y.split())
    lr = min(lx, ly) / max(lx, ly)
    return max(fuzz.token_sort_ratio(x, y), fuzz.token_set_ratio(x, y) * (0.6 + 0.4 * lr)) / 100


def drop_sim(short, full):
    """lastfm titles have words dropped: score if short is an ordered subsequence of full"""
    a, b = short.split(), full.split()
    if not a or len(a) >= len(b):
        return 0.0
    k = 0
    for t in b:
        if k < len(a) and (t == a[k] or (len(t) > 3 and fuzz.ratio(t, a[k]) >= 85)):
            k += 1
    if k < len(a):
        return 0.0
    nd = len(b) - len(a)
    if nd > 3 or nd > len(a):
        return 0.0
    return 0.96 - 0.06 * nd


def extra_tokens(short, full):
    b = full.split()
    n = 0
    for t in short.split():
        if not any(t == u or (len(t) > 3 and fuzz.ratio(t, u) >= 85) for u in b):
            n += 1
    return n


def frac_found(a, b):
    if not a or not b:
        return np.nan
    S = np.maximum(process.cdist(a, b, scorer=fuzz.ratio), process.cdist(a, b, scorer=fuzz.token_set_ratio) - 5)
    return (S.max(axis=1) >= 80).mean()


def track_feats(a, b):
    if not a or not b:
        return np.nan, np.nan
    if len(a) > len(b):
        a, b = b, a
    S = np.maximum(process.cdist(a, b, scorer=fuzz.ratio), process.cdist(a, b, scorer=fuzz.token_set_ratio) - 5)
    hit = (S.max(axis=1) >= 80).sum()
    return hit / len(a), hit / len(b)


def compute(cands, D):
    idx = {}
    for s, d in D.items():
        for i, r in enumerate(d.record_id):
            idx[r] = (s, i)
    rows = []
    for id1, id2 in zip(cands.id1, cands.id2):
        s1, i1 = idx[id1]; s2, i2 = idx[id2]
        r1, r2 = D[s1].iloc[i1], D[s2].iloc[i2]
        ts = title_sim(r1.n_s, r2.n_s)
        ex = np.nan
        if s1 == 'lastfm':
            ts = max(ts, drop_sim(r1.n_s, r2.n_s)); ex = extra_tokens(r1.n_s, r2.n_s)
        elif s2 == 'lastfm':
            ts = max(ts, drop_sim(r2.n_s, r1.n_s)); ex = extra_tokens(r2.n_s, r1.n_s)
        asim = art_sim(r1.a_s, r2.a_s)
        for p1 in (r1.a_parts or [r1.a_s]):
            for p2 in (r2.a_parts or [r2.a_s]):
                if r1.a_parts or r2.a_parts:
                    asim = max(asim, 0.95 * art_sim(p1, p2))
        trl = frac_found(r1.t_s, r2.t_s) if s1 == 'lastfm' else (frac_found(r2.t_s, r1.t_s) if s2 == 'lastfm' else np.nan)
        rows.append((s1 + '-' + s2, ts, ex, num_mismatch(r1.n_s, r2.n_s), asim,
                     *track_feats(r1.t_s, r2.t_s), trl, len(r1.t_s), len(r2.t_s)))
    f = pd.DataFrame(rows, columns=['pair', 'tsim', 'lfm_extra', 'nummis', 'asim', 'trk_min', 'trk_max', 'trk_l', 'n1', 'n2'])
    return f


def extra(f, cands, D):
    cols = {}
    for c in ['duration', 'release-date', 'release-country']:
        m = pd.concat([D[s][['record_id', c]] for s in D]).set_index('record_id')[c]
        cols[c] = (cands.id1.map(m), cands.id2.map(m))
    d1 = pd.to_numeric(cols['duration'][0], errors='coerce'); d2 = pd.to_numeric(cols['duration'][1], errors='coerce')
    f['dur_rel'] = (d1 - d2).abs() / np.maximum(d1, d2)
    a, b = cols['release-date']
    has = (a != '') & (b != '')
    f['date_eq'] = np.where(has, (a == b).astype(float), np.nan)
    f['year_diff'] = np.where(has, (a.str[:4].replace('', np.nan).astype(float) - b.str[:4].replace('', np.nan).astype(float)).abs(), np.nan)
    a, b = cols['release-country']
    has = (a != '') & (b != '')
    f['ctry_eq'] = np.where(has, (a == b).astype(float), np.nan)
    REG = r'&|^(Europe|Scandinavia|Benelux|Asia|Africa|Australasia|South America|South East Asia|North America.*)$'
    region = a.str.contains(REG) | b.str.contains(REG)
    f.loc[region.values & (f.ctry_eq == 0).values, 'ctry_eq'] = np.nan
    return f
