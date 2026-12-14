import csv, re, os, numpy as np

SRC = ['discogs','lastfm','musicbrainz']
STOP = {'the','a','an','of','and','&','-',"'"}

def load(source):
    rows = {}
    order = []
    with open(f'submission/normalization/{source}.csv', newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            rows[r['record_id']] = r
            order.append(r['record_id'])
    return rows, order

def toks(s):
    return set(t for t in re.findall(r'[a-z0-9]+', s.lower()) if t not in STOP)

def atoks(s):
    # artist tokens, keep first letters for abbreviation matching handled in features
    return set(t for t in re.findall(r'[a-z0-9]+', s.lower()) if t not in STOP)

data, order = {}, {}
for s in SRC:
    data[s], order[s] = load(s)

emb = {s: np.load(f'work/emb2/{s}.npy') for s in SRC}
emb_id = {}
for s in SRC:
    emb_id[s] = {rid: i for i, rid in enumerate(order[s])}
    # emb matrices are row-aligned with work/{s}_flat.csv, which follows source order
    # verify same order as normalization
    with open(f'work/{s}_flat.csv', newline='', encoding='utf-8') as fh:
        flat_ids = [r['id'] for r in csv.DictReader(fh)]
    assert flat_ids == order[s], (s, 'order mismatch')

def norm(sim):
    n = np.linalg.norm(sim, axis=1, keepdims=True)
    n[n == 0] = 1
    return sim / n

E = {s: norm(emb[s]) for s in SRC}

pairs = set()
NN_K = 8
COS_MIN = 0.55
sides = [('discogs','lastfm'), ('discogs','musicbrainz'), ('lastfm','musicbrainz')]
for a, b in sides:
    sim = E[a] @ E[b].T
    for i in range(sim.shape[0]):
        row = sim[i]
        idx = np.argpartition(-row, min(NN_K, len(row)-1))[:NN_K]
        for j in idx:
            if row[j] >= COS_MIN:
                rid1, rid2 = order[a][i], order[b][j]
                pairs.add((rid1, rid2) if rid1 < rid2 else (rid2, rid1))
    for j in range(sim.shape[1]):
        col = sim[:, j]
        idx = np.argpartition(-col, min(NN_K, len(col)-1))[:NN_K]
        for i in idx:
            if col[i] >= COS_MIN:
                rid1, rid2 = order[a][i], order[b][j]
                pairs.add((rid1, rid2) if rid1 < rid2 else (rid2, rid1))
    del sim
    print(f'emb NN {a}-{b}: cum {len(pairs)}', flush=True)

# exact normalized title blocks
title_map = {}
for s in SRC:
    for rid, r in data[s].items():
        t = re.sub(r'[^a-z0-9]+', ' ', r['name'].lower()).strip()
        if t:
            title_map.setdefault(t, []).append((s, rid))
n_blocks = 0
for t, members in title_map.items():
    srcs = set(s for s, _ in members)
    if len(srcs) > 1:
        n_blocks += 1
        for i in range(len(members)):
            for j in range(i+1, len(members)):
                (sa, ra), (sb, rb) = members[i], members[j]
                if sa != sb:
                    pairs.add((ra, rb) if ra < rb else (rb, ra))
print('exact title blocks:', n_blocks, 'cum', len(pairs), flush=True)

# token-signature blocking: shared rare title tokens + artist first-letter compat
inv = {}
for s in SRC:
    for rid, r in data[s].items():
        tt = toks(r['name'])
        for t in tt:
            inv.setdefault(t, []).append((s, rid, tt))
rare = {t: m for t, m in inv.items() if 2 <= len(m) <= 60}
cand2 = set()
for t, members in rare.items():
    for i in range(len(members)):
        (sa, ra, ta) = members[i]
        for j in range(i+1, len(members)):
            (sb, rb, tb) = members[j]
            if sa == sb: continue
            if len(ta & tb) >= 2:
                # artist compat: share a token or one token is prefix of other
                aa = atoks(data[sa][ra]['artist']); ab = atoks(data[sb][rb]['artist'])
                ok = False
                if aa and ab:
                    if aa & ab: ok = True
                    else:
                        for x in aa:
                            for y in ab:
                                if len(x) >= 3 and len(y) >= 3 and (x.startswith(y) or y.startswith(x)):
                                    ok = True; break
                            if ok: break
                if ok:
                    cand2.add((ra, rb) if ra < rb else (rb, ra))
pairs |= cand2
print('token blocking:', len(cand2), 'total', len(pairs), flush=True)

by_pair = {p: 0 for p in sides}
for r1, r2 in pairs:
    sa = 'discogs' if r1.startswith('discogs') else ('lastfm' if r1.startswith('lastFM') else 'musicbrainz')
    sb = 'discogs' if r2.startswith('discogs') else ('lastfm' if r2.startswith('lastFM') else 'musicbrainz')
    key = (sa, sb) if (sa, sb) in by_pair else (sb, sa)
    by_pair[key] += 1
print(by_pair)

with open('submission/blocking/candidates.csv.tmp','w',newline='',encoding='utf-8') as fh:
    w = csv.writer(fh); w.writerow(['id1','id2'])
    w.writerows(sorted(pairs))
os.replace('submission/blocking/candidates.csv.tmp','submission/blocking/candidates.csv')
print('candidates:', len(pairs))
