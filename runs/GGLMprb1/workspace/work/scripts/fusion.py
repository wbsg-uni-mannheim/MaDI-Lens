"""Fuse cluster members into target-schema rows with provenance.

Categorical attributes: majority vote (tie -> value present in more distinct
sources, tie -> most frequent value across the whole corpus, tie -> smallest
record id). Numeric attributes: median. Text: most common (title) / longest
(description). Provenance records the member records each fused value came from.
"""
import csv, os, statistics
from collections import Counter, defaultdict

rows = list(csv.DictReader(open('work/norm.csv')))
BY = {r['record_id']: r for r in rows}
members = defaultdict(list)
# membership comes from submission/membership.csv
mem = list(csv.DictReader(open('submission/membership.csv')))
for m in mem:
    members[m['cluster_id']].append(m['record_id'])

TARGET_ATTRS = ['id','brand','title','description','price','priceCurrency','url','model',
                'model_number','product_type','chipset_name','vram_gb','storage_gb',
                'read_speed_mb_s','write_speed_mb_s','bus_type','interface_type',
                'width_mm','length_mm','height_mm','weight_g','storage_connection_type',
                'memory_type','color','form_factor']
NUMERIC = {'price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s',
           'width_mm','length_mm','height_mm','weight_g'}
VOTE = {'brand','product_type','chipset_name','bus_type','interface_type','memory_type',
        'color','form_factor','storage_connection_type','model','model_number','priceCurrency'}

glob_freq = {a: Counter(r[a] for r in rows if r[a]) for a in TARGET_ATTRS}

def fmt(x):
    if x is None: return ''
    if isinstance(x, float) and x == int(x): return str(int(x))
    return ('%g' % x) if isinstance(x, float) else str(x)

def fuse_attr(attr, recs):
    vals = [(r[attr], r) for r in recs if r[attr] != '']
    if not vals: return '', []
    if attr in NUMERIC:
        nums = [float(v) for v, _ in vals]
        med = statistics.median(nums)
        prov = [r['record_id'] for v, r in vals if abs(float(v) - med) < 1e-9]
        return fmt(med), prov
    cnt = Counter(v for v, _ in vals)
    best = max(cnt.values())
    cands = [v for v, c in cnt.items() if c == best]
    if len(cands) == 1:
        val = cands[0]
    else:
        # prefer value from more distinct sources
        srcs = {v: len(set(r['source'] for _, r in vals if v == r[attr])) for v in cands}
        mx = max(srcs.values())
        cands = [v for v in cands if srcs[v] == mx]
        if len(cands) > 1:
            mx = max(glob_freq[attr][v] for v in cands)
            cands = [v for v in cands if glob_freq[attr][v] == mx]
            val = sorted(cands)[0]
        else:
            val = cands[0]
    prov = [r['record_id'] for v, r in vals if v == val]
    return val, prov

fused = []
prov_rows = []
for cid, recs in sorted(members.items()):
    recs = sorted(recs, key=lambda x: int(x) if x.isdigit() else 0)
    row = {'_id': cid}
    for a in TARGET_ATTRS:
        val, prov = fuse_attr(a, [BY[r] for r in recs])
        row[a] = val
        if prov:
            prov_rows.append([cid, a, '|'.join(prov)])
    if not row['id']:
        row['id'] = recs[0]
    fused.append(row)

with open('submission/fused.csv.tmp', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=['_id'] + TARGET_ATTRS)
    w.writeheader(); w.writerows(fused)
os.rename('submission/fused.csv.tmp', 'submission/fused.csv')

os.makedirs('submission/fusion', exist_ok=True)
with open('submission/fusion/provenance.csv.tmp', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['_id', 'attribute', 'record_ids'])
    w.writerows(prov_rows)
os.rename('submission/fusion/provenance.csv.tmp', 'submission/fusion/provenance.csv')

# diagnostics
multi = [c for c, rs in members.items() if len(set(BY[r]['source'] for r in rs)) > 1]
dis = Counter(); missing = Counter()
for cid, recs in members.items():
    rs = [BY[r] for r in recs]
    for a in VOTE:
        vals = set(r[a] for r in rs if r[a])
        if len(vals) > 1: dis[a] += 1
    for a in TARGET_ATTRS:
        if not any(r[a] for r in rs): missing[a] += 1
print('fused rows:', len(fused))
print('multi-source entities:', len(multi))
print('vote disagreement by attr:', dict(dis))
print('attributes fully missing:', dict(missing))
