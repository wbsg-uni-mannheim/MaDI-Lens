"""Pairwise similarity features over blocked group pairs."""
import re, json, pickle
import numpy as np, pandas as pd
from rapidfuzz import fuzz
from common import *

ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7', 'viii': '8', 'ix': '9', 'x': '10'}


VARIANT = set('''remastered remaster hd ultimate edition special collection deluxe complete extended definitive
portable gold ultra ace extend remix redux plus goty directors cut empires anniversary reloaded enhanced
trilogy pack bundle dlc expansion episode chapter returns revolution evolution legends unleashed online
vr 3d deluxe world tour party advance ds dx neo international royal golden premium edition rivals'''.split())


def toks(k):
    return [ROMAN.get(t, t) for t in k.split()]


def nums(k):
    return set(t for t in toks(k) if t.isdigit())


def dev_key(s):
    s = norm_key(s)
    s = re.sub(r'\b(inc|ltd|co|corp|corporation|entertainment|studios?|games|software|interactive|llc|the)\b', ' ', s)
    return ' '.join(s.split())


def group_attrs():
    """Per record attributes. For dbpedia, years/devs are aggregated over all rows with the same raw
    title + platform (the SPARQL cross-product duplicates), as the labeling teacher saw them; the
    record's own year/dev are kept as ryears/rdevs for tie-breaking between duplicates."""
    G = pickle.load(open(f'{STATE}/groups.pkl', 'rb'))
    info = {}
    for s in SOURCES:
        d = pd.read_csv(f'{STATE}/norm_{s}.csv', dtype=str, keep_default_na=False)
        if s == 'dbpedia':
            raw = pd.read_csv(f'{DATA}/dbpedia.csv', dtype=str, keep_default_na=False)
            d['dk'] = raw['title'].values + '||' + d['platform'].values
        else:
            d['dk'] = d['record_id']
        dkm = d.groupby('dk').record_id.apply(list).to_dict()
        rec_dk = dict(zip(d.record_id, d.dk))
        emb = np.load(f'{WS}/work/emb/{s}.npy')
        emb = emb / np.linalg.norm(emb, axis=1, keepdims=True)
        pos = {r: i for i, r in enumerate(d.record_id)}
        d = d.set_index('record_id')
        for rid, members in zip(G[s].rid, G[s].members):
            sub = d.loc[dkm[rec_dk[rid]]]
            own = d.loc[[rid]]
            years = sorted(set(int(y[:4]) for y in sub.releaseYear if y))
            devs = sorted(set(dev_key(x) for x in sub.developer if x) | set(dev_key(x) for x in sub.publisher if x))
            gen = set(g for x in sub.genres if x for g in json.loads(x))
            r = sub.iloc[0]
            r = own.iloc[0]
            ry = sorted(set(int(y[:4]) for y in own.releaseYear if y))
            rd = sorted(set(dev_key(x) for x in own.developer if x))
            info[rid] = dict(key=r.key, years=years, devs=devs, genres=gen, ryears=ry, rdevs=rd,
                             emb=emb[pos[rid]],
                             cs=float(r.criticScore) if r.criticScore else None,
                             us=float(r.userScore) if r.userScore else None, src=s)
    return info


def feats(a, b):
    ka, kb = a['key'], b['key']
    ta, tb = toks(ka), toks(kb)
    sa, sb = set(ta), set(tb)
    f = {}
    f['exact'] = float(' '.join(ta) == ' '.join(tb))
    f['jac'] = len(sa & sb) / max(1, len(sa | sb))
    f['contain'] = len(sa & sb) / max(1, min(len(sa), len(sb)))
    f['ratio'] = fuzz.ratio(ka, kb) / 100
    f['tsort'] = fuzz.token_sort_ratio(ka, kb) / 100
    f['partial'] = fuzz.partial_ratio(ka, kb) / 100
    f['lendiff'] = abs(len(ta) - len(tb))
    na, nb = nums(ka), nums(kb)
    f['num_mismatch'] = float(na != nb)
    f['num_conflict'] = float(bool(na) and bool(nb) and na != nb)
    ya, yb = a['years'], b['years']
    if ya and yb:
        dy = min(abs(x - y) for x in ya for y in yb)
        f['ydiff'] = min(dy, 10)
    else:
        f['ydiff'] = -1
    da, db = a['devs'], b['devs']
    if da and db:
        f['dev'] = max(fuzz.token_set_ratio(x, y) / 100 for x in da for y in db)
    else:
        f['dev'] = -1
    if a['genres'] and b['genres']:
        f['genre'] = len(a['genres'] & b['genres']) / len(a['genres'] | b['genres'])
    else:
        f['genre'] = -1
    if a['ryears'] and b['ryears']:
        f['ydiff_rec'] = min(min(abs(x - y) for x in a['ryears'] for y in b['ryears']), 10)
    else:
        f['ydiff_rec'] = -1
    if a['rdevs'] and b['rdevs']:
        f['dev_rec'] = max(fuzz.token_set_ratio(x, y) / 100 for x in a['rdevs'] for y in b['rdevs'])
    else:
        f['dev_rec'] = -1
    f['emb'] = float(a['emb'] @ b['emb'])
    ja, jb = ' '.join(ta), ' '.join(tb)
    f['prefix'] = float(ja.startswith(jb) or jb.startswith(ja))
    f['extra_a'] = len(sa - sb)
    f['extra_b'] = len(sb - sa)
    xa, xb = sa - sb, sb - sa
    f['variant_extra'] = float(bool((xa | xb) & VARIANT))
    f['num_extra'] = float(bool(na ^ nb))
    f['csdiff'] = abs(a['cs'] - b['cs']) if a['cs'] is not None and b['cs'] is not None else -1
    f['usdiff'] = abs(a['us'] - b['us']) if a['us'] is not None and b['us'] is not None else -1
    return f


def main():
    info = group_attrs()
    gp = pd.read_csv(f'{STATE}/group_pairs.csv', dtype=str)
    F = pd.DataFrame([feats(info[x], info[y]) for x, y in zip(gp.g1, gp.g2)])
    F = pd.concat([gp, F], axis=1)
    # rank features: how this candidate's title sim ranks among alternatives of each side
    for side in ['g1', 'g2']:
        F[f'rank_{side}'] = F.groupby(side)['tsort'].rank(ascending=False, method='min')
        F[f'gap_{side}'] = F.groupby(side)['tsort'].transform('max') - F['tsort']
    F.to_csv(f'{STATE}/features.csv', index=False)
    print(F.shape)


if __name__ == '__main__':
    main()
