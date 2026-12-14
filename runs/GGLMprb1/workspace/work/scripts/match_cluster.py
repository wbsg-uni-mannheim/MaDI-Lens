"""Score all candidate pairs with the trained matcher, then constrained clustering.

Clustering: greedy union-find over edges sorted by score, with entity-consistency
vetoes (brand, product_type, capacity 2%, vram 2%, chipset, disjoint model
numbers). Rejected bridge edges stay out of correspondences.
"""
import csv, os, pickle, re, sys
from collections import defaultdict, Counter
import numpy as np
import pandas as pd

rows = list(csv.DictReader(open('work/norm.csv')))
BY = {r['record_id']: r for r in rows}

feats = pd.read_csv('work/pair_features.csv', dtype={'id1': str, 'id2': str})
FN = [c for c in feats.columns if c not in ('id1', 'id2')]
mdl = pickle.load(open('work/match_model.pkl', 'rb'))
model, thr = mdl['model'], mdl['threshold']
probs = model.predict_proba(feats[FN].values)[:, 1]

with open('submission/matching/scored_pairs.csv.tmp', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['id1', 'id2', 'score', 'decision'])
    for (a, b), p in zip(zip(feats['id1'], feats['id2']), probs):
        w.writerow([a, b, '%.4f' % p, 1 if p >= thr else 0])
os.rename('submission/matching/scored_pairs.csv.tmp', 'submission/matching/scored_pairs.csv')

# ---------------- clustering ----------------
edges = [(a, b, p) for (a, b), p in zip(zip(feats['id1'], feats['id2']), probs) if p >= thr]
edges.sort(key=lambda e: -e[2])

parent = {}
def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]; x = parent[x]
    return x

def rel_bad(r1, r2):
    a, b = r1['storage_gb'], r2['storage_gb']
    if a and b:
        x, y = float(a), float(b)
        if abs(x - y) / max(x, y) > 0.02: return True
    a, b = r1['vram_gb'], r2['vram_gb']
    if a and b:
        x, y = float(a), float(b)
        if abs(x - y) / max(x, y) > 0.02: return True
    return False

def chip_conflict(r1, r2):
    a = re.sub(r'[^a-z0-9]', '', r1['chipset_name'].lower())
    b = re.sub(r'[^a-z0-9]', '', r2['chipset_name'].lower())
    if a and b and a != b: return True
    return False

GENERIC = set('''ssd hdd hard disk drive drives portable external internal usb flash stick pendrive pen
memory gaming graphics card video gpu nas surveillance desktop enterprise capacity mb ps 3 5 2 35 25
2tb 4tb 1tb 8tb 16gb 32gb 64gb 128gb 256gb 512gb 1 2 4 8 16 32 64 128 256 512 tb gb inch sata nvme pcie
serial attached scsi sas gen1 gen2 sff lff'''.split())
def mpn_conflict(r1, r2):
    # stronger prefix-based SKU check
    ma = re.sub(r'[^a-z0-9]', '', r1['model_number'].lower())
    mb = re.sub(r'[^a-z0-9]', '', r2['model_number'].lower())
    if not ma or not mb: return False
    if ma == mb: return False
    cp = 0
    for x, y in zip(ma, mb):
        if x != y: break
        cp += 1
    return cp / min(len(ma), len(mb)) < 0.45

def model_conflict(r1, r2):
    ma, mb = r1['model'].lower(), r2['model'].lower()
    if not ma or not mb: return False
    ta = set(re.findall(r'[a-z0-9]+', ma)) - GENERIC
    tb = set(re.findall(r'[a-z0-9]+', mb)) - GENERIC
    da = {''.join(ch for ch in t if ch.isdigit()) for t in ta if any(c.isdigit() for c in t)}
    da.discard('')
    db = {''.join(ch for ch in t if ch.isdigit()) for t in tb if any(c.isdigit() for c in t)}
    db.discard('')
    if da and db and not (da & db): return True
    if ta and tb and not (ta & tb): return True
    return False

FF_FAM = {'2.5-inch':'2.5','3.5-inch':'3.5','M.2':'m2','M.2 2280':'m2','mSATA':'msata','Low Profile':'lp',
          'External':'ext','U.2':'u2','ATX':'atx'}
def ff_conflict(r1, r2):
    a, b = FF_FAM.get(r1['form_factor']), FF_FAM.get(r2['form_factor'])
    if a and b and a != b: return True
    return False

BUS_FAM = lambda v: next((fam for fam, kws in
    [('PCIe', ('pcie','pci')), ('SATA', ('sata',)), ('SAS', ('sas',)), ('USB', ('usb',)),
     ('Thunderbolt', ('thunderbolt',)), ('FireWire', ('firewire','1394'))]
    if kws and any(k in v.lower() for k in kws)), None) if v else None
def bus_conflict(r1, r2):
    a, b = BUS_FAM(r1['bus_type']), BUS_FAM(r2['bus_type'])
    return bool(a and b and a != b)

IF_FAM = lambda v: next((fam for fam, kws in
    [('NVMe', ('nvme',)), ('SATA', ('sata',)), ('SAS', ('sas',)), ('USB', ('usb',)),
     ('Lightning', ('lightning',)), ('mSATA', ('msata',))]
    if kws and any(k in v.lower() for k in kws)), None) if v else None
def iface_conflict(r1, r2):
    a, b = IF_FAM(r1['interface_type']), IF_FAM(r2['interface_type'])
    return bool(a and b and a != b)

def color_conflict(r1, r2):
    a, b = r1['color'].lower(), r2['color'].lower()
    if not a or not b: return False
    ta, tb = set(re.findall(r'[a-z]+', a)), set(re.findall(r'[a-z]+', b))
    if ta and tb and not (ta & tb): return True
    return False

vetoed = []
for r0 in rows:
    parent[r0['record_id']] = r0['record_id']
for a, b, p in edges:
    ra, rb = BY[a], BY[b]
    ca, cb = find(a), find(b)
    if ca == cb: continue
    members = [k for k in parent if find(k) == ca] + [k for k in parent if find(k) == cb]
    ms = [BY[k] for k in members]
    ok = True
    for r in ms:
        for other in (ra, rb):
            if r['brand'] and other['brand'] and r['brand'].lower() != other['brand'].lower(): ok = False
            if r['product_type'] != other['product_type']: ok = False
            if rel_bad(r, other): ok = False
            if chip_conflict(r, other): ok = False
            if mpn_conflict(r, other): ok = False
            if p < 0.55 and model_conflict(r, other): ok = False
            if ff_conflict(r, other): ok = False
            if bus_conflict(r, other): ok = False
            if iface_conflict(r, other): ok = False
    if ok:
        parent.setdefault(a, a); parent.setdefault(b, b)
        parent[find(ca)] = find(cb)
    else:
        vetoed.append((a, b, p))

# membership
clusters = defaultdict(list)
for r in rows:
    rid = r['record_id']
    clusters[find(rid)].append(rid)

# canonical cluster ids: _id = E0001...
cid = {}
for i, (root, members) in enumerate(sorted(clusters.items(), key=lambda kv: min(kv[1])), 1):
    cid[root] = 'E%04d' % i

os.makedirs('submission', exist_ok=True)
with open('submission/membership.csv.tmp', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['record_id', 'source', 'cluster_id'])
    for r in rows:
        w.writerow([r['record_id'], r['source'], cid[find(r['record_id'])]])
os.rename('submission/membership.csv.tmp', 'submission/membership.csv')

with open('submission/correspondences.csv.tmp', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['id1', 'id2', 'score'])
    for a, b, p in edges:
        if find(a) == find(b) and (a, b, p) not in vetoed:
            w.writerow([a, b, '%.4f' % p])
os.rename('submission/correspondences.csv.tmp', 'submission/correspondences.csv')

# diagnostics
sizes = Counter(len(m) for m in clusters.values())
print('clusters:', len(clusters))
print('size dist:', sorted(sizes.items())[:15], 'max size', max(len(m) for m in clusters.values()))
print('edges accepted:', sum(1 for a, b, p in edges if find(a) == find(b) and (a, b, p) not in vetoed),
      'vetoed bridges:', len(vetoed))
multi = [m for m in clusters.values() if len(set(BY[k]['source'] for k in m)) > 1]
print('multi-source clusters:', len(multi))
srcdup = [m for m in clusters.values() if len(m) != len(set(BY[k]['source'] for k in m))]
print('clusters with within-source duplicates:', len(srcdup))
big = sorted(clusters.values(), key=len, reverse=True)[:3]
for m in big:
    print('--- cluster', len(m))
    for k in m[:12]:
        r = BY[k]
        print('  ', r['source'], k, r['brand'], r['product_type'], r['storage_gb'] or r['vram_gb'], '|', r['title'][:70])
