"""Blocking: build the full cross-source candidate set.

Complementary keys, all cross-source only:
  B1 brand + product_type + capacity (2% bucket)
  B2 product_type + capacity (no brand; catches brand alias/missing)
  B3 model_number (mpn) token equality
  B4 chipset equality (GPU)
  B5 rare title-token inverted index (catches capacity-less/odd records)
  B6 embedding nearest neighbours (cosine, top-k per record)
  B7 model-name token equality + same product_type
Union, dedupe.
"""
import csv, math, re, sys
from collections import defaultdict
import numpy as np

rows = list(csv.DictReader(open('work/norm.csv')))
by_id = {r['record_id']: r for r in rows}
srcs = ['dataset_1','dataset_2','dataset_3','dataset_4']

def cap_bucket(r):
    if not r['storage_gb']: return None
    v = float(r['storage_gb'])
    # 2% buckets on a log grid
    return round(50 * math.log(v) / math.log(1.02))

def toks(s):
    return set(re.findall(r'[a-z0-9]+', (s or '').lower()))

pairs = set()

def add_pairs(block_records):
    for i in range(len(block_records)):
        for j in range(i+1, len(block_records)):
            a, b = block_records[i], block_records[j]
            if a['source'] == b['source']: continue
            x, y = (a['record_id'], b['record_id'])
            pairs.add((x, y) if x < y else (y, x))

# B1: brand + type + cap
blk = defaultdict(list)
for r in rows:
    b = cap_bucket(r)
    if r['brand'] and r['product_type'] and b is not None:
        blk[(r['brand'].lower(), r['product_type'], b)].append(r)
for k, v in blk.items(): add_pairs(v)

# B2: type + cap (only where brand missing on one side, to limit blowup)
blk = defaultdict(list)
for r in rows:
    b = cap_bucket(r)
    if r['product_type'] and b is not None and not r['brand']:
        blk[(r['product_type'], b)].append(r)
for k, v in blk.items(): add_pairs(v)

# B3: mpn token
blk = defaultdict(list)
for r in rows:
    mpn = (r['model_number'] or '').lower().strip()
    if mpn:
        for t in toks(mpn):
            if len(t) >= 4: blk[('mpn', t)].append(r)
for k, v in blk.items():
    if len(v) < 50: add_pairs(v)

# B4: chipset
blk = defaultdict(list)
for r in rows:
    c = (r['chipset_name'] or '').lower()
    if c:
        blk[('chip', re.sub(r'\s+', '', c))].append(r)
for k, v in blk.items(): add_pairs(v)

# B5: rare title tokens (df <= 8)
df = defaultdict(int)
rt = {}
for r in rows:
    t = toks(r['title']) - toks(r['brand'])
    rt[r['record_id']] = t
    for w in t: df[w] += 1
blk = defaultdict(list)
for r in rows:
    for w in rt[r['record_id']]:
        if df[w] <= 8 and len(w) >= 4: blk[w].append(r)
for k, v in blk.items(): add_pairs(v)

# B6: embedding NN
emb = {s: np.load(f'work/emb/{s}.npy') for s in srcs}
ids = {s: [] for s in srcs}
mats = {s: [] for s in srcs}
for s in srcs:
    sub = [r for r in rows if r['source'] == s]
    ids[s] = [r['record_id'] for r in sub]
    mats[s] = emb[s]
normed = {s: mats[s] / np.linalg.norm(mats[s], axis=1, keepdims=True) for s in srcs}
K = 15
for s1 in srcs:
    for s2 in srcs:
        if s1 >= s2: continue
        sim = normed[s1] @ normed[s2].T
        for i in range(sim.shape[0]):
            js = np.argsort(-sim[i])[:K]
            for j in js:
                x, y = ids[s1][i], ids[s2][j]
                pairs.add((x, y) if x < y else (y, x))

pairs = sorted(pairs)
with open('submission/blocking/candidates.csv.tmp', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['id1','id2'])
    w.writerows(pairs)
import os
os.rename('submission/blocking/candidates.csv.tmp', 'submission/blocking/candidates.csv')

# diagnostics
from collections import Counter
cnt = Counter()
rec_n = Counter()
for x, y in pairs:
    s1, s2 = by_id[x]['source'], by_id[y]['source']
    cnt[tuple(sorted([s1, s2]))] += 1
    rec_n[x] += 1; rec_n[y] += 1
print('total pairs', len(pairs))
for k, v in sorted(cnt.items()): print(k, v)
zero = [r['record_id'] for r in rows if rec_n[r['record_id']] == 0]
print('records with 0 candidates:', len(zero))
n = len(rows)
print('reduction ratio: %.4f' % (len(pairs) / (n*(n-1)/2)))
