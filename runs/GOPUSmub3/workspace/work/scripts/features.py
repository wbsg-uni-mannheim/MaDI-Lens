"""Pairwise similarity features for candidate pairs -> work/features.pkl"""
import pandas as pd, numpy as np, json, re, unicodedata
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
SRC = ['discogs', 'lastfm', 'musicbrainz']

def key(s):
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
    s = s.replace('&', ' and ')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]+', ' ', s)).strip()

def tkey(t):  # track key: drop bracketed version info
    return key(re.sub(r'[\(\[].*?[\)\]]', ' ', t)) or key(t)

def abbr_compat(x, y):
    """artist strings (keyed, but abbreviations kept as 'x.' tokens in raw) compatible allowing initials."""
    a, b = x.split(), y.split()
    if not a or not b: return 0.0
    if len(a) != len(b):
        return 0.0
    ok = 0
    for u, v in zip(a, b):
        if u == v: ok += 1
        elif u.endswith('.') and v.startswith(u[:-1]) and len(u) > 1: ok += 0.5
        elif v.endswith('.') and u.startswith(v[:-1]) and len(v) > 1: ok += 0.5
        else: return 0.0
    return ok / len(a)

def akey(s):  # artist key keeping abbreviation dots
    s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower().replace('&', ' and ')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9. ]+', ' ', s)).strip()

def prep(df):
    d = {}
    d['name'] = df['name'].map(key).values
    d['artist'] = df['artist'].map(key).values
    d['akey'] = df['artist'].map(akey).values
    d['date'] = df['release-date'].fillna('').values
    d['rawdate'] = df['raw_date'].fillna('').values
    d['country'] = df['release-country'].fillna('').values
    d['dur'] = df['duration'].astype('float').values
    T = df['tracks'].map(lambda s: json.loads(s) if isinstance(s, str) else [])
    d['tracks'] = [set(tkey(t) for t in L) - {''} for L in T]
    d['ntr'] = np.array([len(L) for L in T], float)
    d['trtxt'] = [' '.join(sorted(tkey(t) for t in L)) for L in T]
    return d

def build(cand):
    N = {s: pd.read_pickle(f'work/norm/{s}.pkl') for s in SRC}
    P = {s: prep(N[s]) for s in SRC}
    idx = {s: dict(zip(N[s]['record_id'], range(len(N[s])))) for s in SRC}
    E = {s: np.load(f'work/emb/{s}.npy') for s in SRC}
    for s in SRC: E[s] /= np.linalg.norm(E[s], axis=1, keepdims=True) + 1e-9
    out = []
    for (s1, s2), g in cand.groupby(['s1', 's2']):
        i = g['id1'].map(idx[s1]).values; j = g['id2'].map(idx[s2]).values
        A, B = P[s1], P[s2]
        f = pd.DataFrame(index=g.index)
        f['pair'] = {('musicbrainz', 'discogs'): 0, ('musicbrainz', 'lastfm'): 1, ('lastfm', 'discogs'): 2}[(s1, s2)]
        f['emb'] = np.einsum('ij,ij->i', E[s1][i], E[s2][j])
        nm = [(A['name'][a], B['name'][b]) for a, b in zip(i, j)]
        ar = [(A['artist'][a], B['artist'][b]) for a, b in zip(i, j)]
        f['n_eq'] = [x == y for x, y in nm]
        f['n_ratio'] = [fuzz.ratio(x, y) for x, y in nm]
        f['n_tset'] = [fuzz.token_set_ratio(x, y) for x, y in nm]
        f['n_tsort'] = [fuzz.token_sort_ratio(x, y) for x, y in nm]
        f['n_part'] = [fuzz.partial_ratio(x, y) for x, y in nm]
        f['n_lendiff'] = [abs(len(x) - len(y)) for x, y in nm]
        f['a_eq'] = [x == y for x, y in ar]
        f['a_tset'] = [fuzz.token_set_ratio(x, y) for x, y in ar]
        f['a_tsort'] = [fuzz.token_sort_ratio(x, y) for x, y in ar]
        f['a_part'] = [fuzz.partial_ratio(x, y) for x, y in ar]
        # last-token agreement (handles 'w montgomery' vs 'wes montgomery')
        f['a_last'] = [bool(x.split() and y.split()) and x.split()[-1] == y.split()[-1] for x, y in ar]
        f['a_abbr'] = [max(abbr_compat(A['akey'][a], B['akey'][b]), abbr_compat(' '.join(A['akey'][a].split()[::-1]), B['akey'][b])) for a, b in zip(i, j)]
        da = A['date'][i]; db = B['date'][j]
        has = (da != '') & (db != '')
        f['d_has'] = has
        f['d_eq'] = np.where(has, da == db, np.nan)
        ya = np.array([int(x[:4]) if x else -1 for x in da]); yb = np.array([int(x[:4]) if x else -1 for x in db])
        f['d_ydiff'] = np.where(has, np.abs(ya - yb), np.nan)
        f['d_full_a'] = [len(x) == 10 and not x.endswith('-01-01') for x in da]
        f['d_full_b'] = [len(x) == 10 and not x.endswith('-01-01') for x in db]
        ca = A['country'][i]; cb = B['country'][j]
        hc = (ca != '') & (cb != '')
        f['c_eq'] = np.where(hc, ca == cb, np.nan)
        dua = A['dur'][i]; dub = B['dur'][j]
        f['dur_diff'] = np.abs(dua - dub)
        f['dur_rel'] = f['dur_diff'] / np.maximum(np.fmax(dua, dub), 1)
        na = A['ntr'][i]; nb = B['ntr'][j]
        f['ntr_a'] = na; f['ntr_b'] = nb
        f['ntr_diff'] = np.where((na > 0) & (nb > 0), np.abs(na - nb), np.nan)
        ta = [A['tracks'][a] for a in i]; tb = [B['tracks'][b] for b in j]
        f['tr_jac'] = [len(x & y) / len(x | y) if x and y else np.nan for x, y in zip(ta, tb)]
        f['tr_cont'] = [len(x & y) / min(len(x), len(y)) if x and y else np.nan for x, y in zip(ta, tb)]
        f['tr_fuzz'] = [fuzz.token_set_ratio(A['trtxt'][a], B['trtxt'][b]) if A['trtxt'][a] and B['trtxt'][b] else np.nan for a, b in zip(i, j)]
        out.append(f)
    F = pd.concat(out).loc[cand.index]
    # rank features: rank of this pair among each side's candidates by emb and by name ratio
    tmp = pd.concat([cand[['id1', 'id2']], F[['emb', 'n_tsort', 'pair']]], axis=1)
    tmp['comb'] = tmp['emb'] * 100 + tmp['n_tsort']
    for side in ['id1', 'id2']:
        F[f'rk_{side}'] = tmp.groupby([side, 'pair'])['comb'].rank(ascending=False, method='min')
        F[f'gap_{side}'] = tmp['comb'] - tmp.groupby([side, 'pair'])['comb'].transform('max')
    return F.astype(float)

if __name__ == '__main__':
    import time; t = time.time()
    cand = pd.read_pickle('work/candidates.pkl')
    F = build(cand)
    F.to_pickle('work/features.pkl'); print(F.shape, time.time() - t)
    print(F.describe().T.to_string())
