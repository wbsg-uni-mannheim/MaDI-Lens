import csv, re, os, numpy as np
from difflib import SequenceMatcher

SRC = ['discogs','lastfm','musicbrainz']
STOP = {'the','a','an','of','and','&'}

data, idmap = {}, {}
for s in SRC:
    data[s] = {}
    with open(f'submission/normalization/{s}.csv', newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            data[s][r['record_id']] = r
    idmap[s] = {rid: i for i, rid in enumerate(data[s])}
emb = {s: np.load(f'work/emb2/{s}.npy') for s in SRC}
E = {}
for s in SRC:
    e = emb[s]; n = np.linalg.norm(e, axis=1, keepdims=True); n[n==0]=1
    E[s] = e/n

def toks(s): return set(t for t in re.findall(r'[a-z0-9]+', s.lower()) if t not in STOP)

def track_set(r):
    t = r['tracks']
    return set(x.strip().lower() for x in t.split('|') if x.strip()) if t else set()

prefix_cache = {}
def artist_compat(a, b):
    aa, ab = toks(a), toks(b)
    if not aa or not ab: return -1.0
    if aa & ab: return 1.0
    best = 0.0
    for x in aa:
        for y in ab:
            if len(x) >= 2 and len(y) >= 2 and (x.startswith(y) or y.startswith(x)):
                best = max(best, min(len(x),len(y))/max(len(x),len(y)))
    return best

PREFIX_RE = re.compile(r'^([\W_]+|album|explicit|popular|new|single|ep)[\s_:-]+', re.I)
def clean_name(n):
    x = n.lower()
    x = re.sub(r'^[\[\(]?\s*(explicit|popular|album|new|single|ep|remastered)[\]\)]?[:\s\-]*', '', x)
    x = re.sub(r'^[\W_]+', '', x)
    return x

def feats(r1, r2, cos):
    n1, n2 = r1['name'].lower(), r2['name'].lower()
    t1, t2 = toks(r1['name']), toks(r2['name'])
    tj = len(t1&t2)/len(t1|t2) if t1|t2 else 0.0
    tr = SequenceMatcher(None, n1, n2).ratio() if n1 and n2 else -1.0
    a1, a2 = toks(r1['artist']), toks(r2['artist'])
    aj = len(a1&a2)/len(a1|a2) if a1|a2 else 0.0
    ar = SequenceMatcher(None, r1['artist'].lower(), r2['artist'].lower()).ratio() if r1['artist'] and r2['artist'] else -1.0
    ac = artist_compat(r1['artist'], r2['artist'])
    d1, d2 = r1['duration'], r2['duration']
    if d1 and d2:
        dv = abs(int(d1)-int(d2)); dd = dv/max(int(d1),int(d2),1); dboth=1
    else:
        dv=-1; dd=-1; dboth=0
    k1, k2 = track_set(r1), track_set(r2)
    if k1 and k2:
        tkj = len(k1&k2)/len(k1|k2); tkc = len(k1&k2)/min(len(k1),len(k2)); tex = 1.0 if k1==k2 else 0.0
    else:
        tkj=-1; tkc=-1; tex=-1
    cn1, cn2 = clean_name(n1), clean_name(n2)
    ct1, ct2 = toks(cn1), toks(cn2)
    cj = len(ct1&ct2)/len(ct1|ct2) if ct1|ct2 else 0.0
    ccont = len(ct1&ct2)/min(len(ct1),len(ct2)) if ct1 and ct2 else 0.0
    tcont = len(t1&t2)/min(len(t1),len(t2)) if t1 and t2 else 0.0
    ddiff = min(abs(int(d1)-int(d2)),5000)/500.0 if d1 and d2 else -1.0
    dclose = 1.0 if (d1 and d2 and abs(int(d1)-int(d2))<=30) else 0.0
    dmiss = 1.0 if not (d1 and d2) else 0.0
    tc1 = len(k1) if k1 else -1; tc2 = len(k2) if k2 else -1
    tcd = abs(tc1-tc2)/max(tc1,tc2,1) if tc1>=0 and tc2>=0 else -1.0
    nld = abs(len(n1)-len(n2))/max(len(n1),len(n2),1)
    acont = len(a1&a2)/min(len(a1),len(a2)) if a1 and a2 else 0.0
    y1 = r1['release-date'][:4]; y2 = r2['release-date'][:4]
    if y1 and y2:
        yd = abs(int(y1)-int(y2)); yboth=1
    else:
        yd=-1; yboth=0
    c1, c2 = r1['release-country'].lower(), r2['release-country'].lower()
    cs = 1.0 if c1 and c2 and c1==c2 else (0.0 if c1 and c2 else -1.0)
    return [tj, tr, aj, ar, ac, dd, dboth, tkj, tkc, tex, yd, yboth, cs, cos,
            cj, ccont, tcont, ddiff, dclose, dmiss, tcd, nld, acont]

src_of = {}
for s in SRC:
    for rid in data[s]: src_of[rid] = s

cands = []
with open('submission/blocking/candidates.csv', newline='') as fh:
    for r in csv.DictReader(fh):
        cands.append((r['id1'], r['id2']))
print(len(cands), 'candidates')

out = np.zeros((len(cands), 23), dtype=np.float32)
for i, (r1, r2) in enumerate(cands):
    s1, s2 = src_of[r1], src_of[r2]
    cos = float(E[s1][idmap[s1][r1]] @ E[s2][idmap[s2][r2]])
    out[i] = feats(data[s1][r1], data[s2][r2], cos)
np.save('work/pair_features.npy', out)
with open('work/pair_ids.csv','w',newline='') as fh:
    w = csv.writer(fh); w.writerow(['id1','id2'])
    w.writerows(cands)
print('done')
