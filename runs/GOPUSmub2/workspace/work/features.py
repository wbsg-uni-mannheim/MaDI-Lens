"""Pairwise similarity features for every blocking candidate -> work/feats.parquet"""
import json, os, re, sys
import numpy as np
import pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from block import load, key, SRCS, W

PT = {'musicbrainz-discogs': 0, 'lastfm-discogs': 1, 'musicbrainz-lastfm': 2}


def abbr_sim(a, b):
    """Artist similarity that lets an initial ('r') match a full token ('ron')."""
    ta, tb = a.split(), b.split()
    if not ta or not tb:
        return np.nan
    if len(ta) > len(tb):
        ta, tb = tb, ta
    used, hit = set(), 0
    for t in ta:
        for j, u in enumerate(tb):
            if j in used:
                continue
            if t == u or (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)):
                used.add(j); hit += 1; break
    return hit / len(tb)


def feats_for(c, d, emb):
    rec = {}
    for s in SRCS:
        df = d[s]
        tr = df['tracks'].map(lambda x: [key(t) for t in json.loads(x)] if x else [])
        rec[s] = pd.DataFrame({
            'n': df['name'].map(key).values, 'a': df['artist'].map(key).values,
            'date': df['release-date'].values, 'cty': df['release-country'].values,
            'prec': pd.to_numeric(df['date_prec'], errors='coerce').fillna(0).values,
            'dur': pd.to_numeric(df['duration'], errors='coerce').values,
            'tr': tr.values, 'idx': np.arange(len(df))}, index=df.record_id.values)
    out = []
    for pair, g in c.groupby('pair', sort=False):
        a, b = pair.split('-')
        A = rec[a].loc[g.id1.values].reset_index(drop=True)
        B = rec[b].loc[g.id2.values].reset_index(drop=True)
        f = pd.DataFrame({'id1': g.id1.values, 'id2': g.id2.values, 'pair': pair})
        f['pt'] = PT[pair]
        f['emb'] = np.einsum('ij,ij->i', emb[a][A.idx.values], emb[b][B.idx.values])
        n1, n2, a1, a2 = A.n.tolist(), B.n.tolist(), A.a.tolist(), B.a.tolist()
        f['t_ratio'] = [fuzz.ratio(x, y) for x, y in zip(n1, n2)]
        f['t_tsr'] = [fuzz.token_set_ratio(x, y) for x, y in zip(n1, n2)]
        f['t_tsort'] = [fuzz.token_sort_ratio(x, y) for x, y in zip(n1, n2)]
        f['t_part'] = [fuzz.partial_ratio(x, y) for x, y in zip(n1, n2)]
        f['t_eq'] = [float(x == y) for x, y in zip(n1, n2)]
        f['t_lev'] = [Levenshtein.distance(x, y) for x, y in zip(n1, n2)]
        f['a_ratio'] = [fuzz.ratio(x, y) for x, y in zip(a1, a2)]
        f['a_tsr'] = [fuzz.token_set_ratio(x, y) for x, y in zip(a1, a2)]
        f['a_abbr'] = [abbr_sim(x, y) for x, y in zip(a1, a2)]
        f['a_eq'] = [float(x == y) for x, y in zip(a1, a2)]
        d1, d2 = A.date.values, B.date.values
        both = (d1 != '') & (d2 != '')
        f['date_eq'] = np.where(both, (d1 == d2).astype(float), np.nan)
        y1 = pd.to_numeric(pd.Series(d1).str[:4], errors='coerce').values
        y2 = pd.to_numeric(pd.Series(d2).str[:4], errors='coerce').values
        f['year_diff'] = np.abs(y1 - y2)
        p1, p2 = A.prec.values, B.prec.values
        full = both & (p1 >= 10) & (p2 >= 10)
        mon = both & (p1 >= 7) & (p2 >= 7)
        f['date_eq'] = np.where(full, (d1 == d2).astype(float), np.nan)
        f['month_eq'] = np.where(mon, (pd.Series(d1).str[:7] == pd.Series(d2).str[:7]).values.astype(float), np.nan)
        f['md_eq'] = np.where(full, (pd.Series(d1).str[5:] == pd.Series(d2).str[5:]).values.astype(float), np.nan)
        dd = (pd.to_datetime(pd.Series(d1), errors='coerce') - pd.to_datetime(pd.Series(d2), errors='coerce')).dt.days.abs().values
        f['day_diff'] = np.where(full, dd, np.nan)
        f['prec_min'] = np.minimum(p1, p2)
        c1, c2 = A.cty.values, B.cty.values
        f['cty_eq'] = np.where((c1 != '') & (c2 != ''), (c1 == c2).astype(float), np.nan)
        du1, du2 = A.dur.values.astype(float), B.dur.values.astype(float)
        f['dur_abs'] = np.abs(du1 - du2)
        f['dur_rel'] = f['dur_abs'] / np.maximum(du1, du2)
        MARKET = {'Europe', 'UK & Europe', 'USA & Canada', 'UK, Europe & US', 'Scandinavia', 'Benelux', 'UK & US',
                  'Australasia', 'UK & Ireland', 'Australia & New Zealand', 'North America (inc Mexico)', 'Asia',
                  'South America', 'Africa', 'South East Asia', 'USA, Canada & UK', 'USA, Canada & Europe',
                  'France & Benelux', 'Germany, Austria, & Switzerland', 'Germany & Switzerland', 'UK & France',
                  'Singapore, Malaysia & Hong Kong'}
        f['cty_market'] = [float(x in MARKET or y in MARKET) for x, y in zip(c1, c2)]
        tj, tw, n1t, n2t, ft = [], [], [], [], []
        for x, y in zip(A.tr.values, B.tr.values):
            n1t.append(len(x)); n2t.append(len(y))
            if not x or not y:
                tj.append(np.nan); tw.append(np.nan); ft.append(np.nan); continue
            sx, sy = set(x), set(y)
            tj.append(len(sx & sy) / len(sx | sy))
            wx, wy = set(' '.join(x).split()), set(' '.join(y).split())
            tw.append(len(wx & wy) / max(1, len(wx | wy)))
            ft.append(fuzz.ratio(x[0], y[0]))
        f['tr_jacc'] = tj; f['tr_wjacc'] = tw; f['tr_first'] = ft
        f['ntr1'] = n1t; f['ntr2'] = n2t
        f['ntr_diff'] = np.where((np.array(n1t) > 0) & (np.array(n2t) > 0), np.abs(np.array(n1t) - np.array(n2t)), np.nan)
        out.append(f)
    f = pd.concat(out, ignore_index=True)
    # context features: how this pair ranks among each record's candidates
    f['ta'] = f.t_tsr + f.a_tsr
    for side in ['id1', 'id2']:
        grp = f.groupby(side)
        f[f'rk_{side}'] = grp['ta'].rank(ascending=False, method='min')
        f[f'gap_{side}'] = grp['ta'].transform('max') - f['ta']
        f[f'nexact_{side}'] = grp['t_eq'].transform('sum')
    return f


def main():
    d = load()
    emb = {s: np.load(os.path.join(W, 'emb', s + '.npy')) for s in SRCS}
    c = pd.read_csv(os.path.join(W, 'cand.csv'))
    f = feats_for(c, d, emb)
    f.to_pickle(os.path.join(W, 'feats.pkl'))
    print(f.shape)


if __name__ == '__main__':
    main()
