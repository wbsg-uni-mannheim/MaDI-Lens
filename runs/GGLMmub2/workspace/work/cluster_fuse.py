import csv, re, os, sys
from collections import Counter, defaultdict

THRESH = float(open('work/threshold.txt').read().strip().strip())

SRC = ['discogs','lastfm','musicbrainz']
data = {}
for s in SRC:
    data[s] = {}
    with open(f'submission/normalization/{s}.csv', newline='', encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            data[s][r['record_id']] = r

def src(rid):
    return 'discogs' if rid.startswith('discogs') else ('lastfm' if rid.startswith('lastFM') else 'musicbrainz')

# ---- one-to-one greedy per source pair above threshold ----
cands = []
with open('submission/matching/scored_pairs.csv', newline='') as fh:
    for r in csv.DictReader(fh):
        if r['decision'] == '1' and float(r['score']) >= THRESH:
            cands.append((r['id1'], r['id2'], float(r['score'])))
cands.sort(key=lambda x: -x[2])
# one-to-one PER SOURCE PAIR: a record may keep one partner per other source
used = defaultdict(set)   # rid -> set of partner sources
accepted = []
for a, b, sc in cands:
    sa, sb = src(a), src(b)
    if sb in used[a] or sa in used[b]:
        continue
    used[a].add(sb); used[b].add(sa)
    accepted.append((a, b, sc))
print('accepted one-to-one edges:', len(accepted))

with open('submission/correspondences.csv.tmp','w',newline='') as fh:
    w = csv.writer(fh); w.writerow(['id1','id2','score'])
    for a, b, sc in accepted:
        w.writerow([a, b, f'{sc:.4f}'])
os.replace('submission/correspondences.csv.tmp','submission/correspondences.csv')

# ---- constrained union-find: refuse merges that put two same-source
# records with conflicting evidence into one cluster ----
parent = {}
def find(x):
    while parent.setdefault(x, x) != x:
        parent[x] = parent[parent[x]]; x = parent[x]
    return x
def group(x):
    return [k for k in parent if find(k) == x]

def conflict(a, b):
    ra, rb = data[src(a)][a], data[src(b)][b]
    da, db = ra['duration'], rb['duration']
    if da and db:
        i, j = int(da), int(db)
        if abs(i-j) / max(i, j) > 0.15: return True
    ta = set(t.strip().lower() for t in ra['tracks'].split('|') if t.strip())
    tb = set(t.strip().lower() for t in rb['tracks'].split('|') if t.strip())
    if ta and tb and len(ta & tb) / len(ta | tb) < 0.5: return True
    ya, yb = ra['release-date'][:4], rb['release-date'][:4]
    if ya and yb and ya != yb and abs(int(ya)-int(yb)) >= 3: return True
    return False

def clusters_conflict(ca, cb):
    for a in ca:
        for b in cb:
            if src(a) == src(b) and conflict(a, b):
                return True
    return False

kept_edges = []
for a, b, sc in accepted:
    ra, rb = find(a), find(b)
    if ra == rb: continue
    if clusters_conflict(group(ra), group(rb)):
        continue
    parent[ra] = rb
    kept_edges.append((a, b, sc))
accepted = kept_edges
print('edges kept after conflict guard:', len(accepted))

adj = defaultdict(set)
for a, b, _ in accepted:
    adj[a].add(b); adj[b].add(a)
seen = set()
clusters = []
for rid in adj:
    if rid in seen: continue
    stack = [rid]; comp = []
    seen.add(rid)
    while stack:
        x = stack.pop(); comp.append(x)
        for y in adj[x]:
            if y not in seen:
                seen.add(y); stack.append(y)
    clusters.append(sorted(comp))
print('multi-member clusters:', len(clusters))

# singleton clusters for every unmatched record
allids = []
for s in SRC:
    allids.extend(data[s])
cid = 0
rows = []
fused = []
prov = []
for comp in clusters:
    cid += 1
    e = f'e{cid:06d}'
    for rid in comp:
        rows.append((rid, src(rid), e))
    fused.append((e, comp))
for rid in allids:
    if rid not in adj:
        cid += 1
        e = f'e{cid:06d}'
        rows.append((rid, src(rid), e))
        fused.append((e, [rid]))

with open('submission/membership.csv.tmp','w',newline='') as fh:
    w = csv.writer(fh); w.writerow(['record_id','source','cluster_id'])
    w.writerows(rows)
os.replace('submission/membership.csv.tmp','submission/membership.csv')

# ---- fusion ----
PRIO = {'musicbrainz':0,'discogs':1,'lastfm':2}
def members(comp):
    return [(rid, data[src(rid)][rid]) for rid in comp]

def pick(comp, attr, mode='prio'):
    vals = [(rid, r[attr]) for rid, r in members(comp) if r[attr]]
    if not vals: return '', []
    if mode == 'prio':
        vals.sort(key=lambda x: PRIO[src(x[0])])
        return vals[0][1], [vals[0][0]]
    if mode == 'majority':
        c = Counter(v for _, v in vals)
        top = c.most_common()
        bestn = top[0][1]
        cands = [v for v, n in top if n == bestn]
        cands.sort(key=lambda v: min(PRIO[src(rid)] for rid, vv in vals if vv == v))
        v = cands[0]
        return v, [rid for rid, vv in vals if vv == v]

def fuse_name_artist(comp, attr):
    # token-based equality; pick value from highest-prio source, tie by longest
    vals = [(rid, r[attr]) for rid, r in members(comp) if r[attr]]
    if not vals: return '', []
    def key(v): return ' '.join(sorted(re.findall(r'[a-z0-9]+', v.lower())))
    groups = defaultdict(list)
    for rid, v in vals: groups[key(v)].append((rid, v))
    best = max(groups.values(), key=lambda g: len(g))
    best.sort(key=lambda x: (PRIO[src(x[0])], -len(x[1])))
    return best[0][1], [best[0][0]]

def fuse_tracks(comp):
    sets = [(rid, set(t.strip().lower() for t in r['tracks'].split('|') if t.strip()))
            for rid, r in members(comp) if r['tracks']]
    if not sets: return '', []
    # prefer maximal sets: drop sets that are strict subsets of another
    maximal = [x for x in sets if not any(x[1] < y[1] for y in sets)]
    # most common among maximal, tie by size then prio
    def rank(x):
        same = sum(1 for y in sets if y[1] == x[1])
        return (-same, -len(x[1]), PRIO[src(x[0])])
    best = sorted(maximal, key=rank)[0]
    rid, s = best
    return data[src(rid)][rid]['tracks'], [rid]

def fuse_duration(comp):
    vals = [int(r['duration']) for _, r in members(comp) if r['duration']]
    if not vals: return '', []
    vals.sort()
    n = len(vals)
    med = vals[n//2] if n % 2 else (vals[n//2-1]+vals[n//2])//2
    return str(med), [rid for rid, r in members(comp) if r['duration']]

with open('submission/fused.csv.tmp','w',newline='',encoding='utf-8') as fh:
    w = csv.writer(fh)
    w.writerow(['_id','name','artist','release-date','release-country','label','genre','tracks','duration'])
    with open('submission/fusion/provenance.csv.tmp','w',newline='') as fp:
        pw = csv.writer(fp); pw.writerow(['_id','attribute','record_ids'])
        for e, comp in fused:
            name, rn = fuse_name_artist(comp, 'name')
            artist, ra = fuse_name_artist(comp, 'artist')
            date, rd_ = pick(comp, 'release-date', 'majority')
            country, rc = pick(comp, 'release-country', 'majority')
            label, rl = pick(comp, 'label', 'majority')
            genre, rg = pick(comp, 'genre', 'majority')
            tracks, rt = fuse_tracks(comp)
            dur, rdu = fuse_duration(comp)
            w.writerow([e, name, artist, date, country, label, genre, tracks, dur])
            for attr, rids in [('name',rn),('artist',ra),('release-date',rd_),('release-country',rc),
                               ('label',rl),('genre',rg),('tracks',rt),('duration',rdu)]:
                if rids: pw.writerow([e, attr, '|'.join(rids)])
os.replace('submission/fused.csv.tmp','submission/fused.csv')
os.replace('submission/fusion/provenance.csv.tmp','submission/fusion/provenance.csv')
print('entities:', len(fused))
