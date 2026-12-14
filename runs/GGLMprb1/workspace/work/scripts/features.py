"""Pair features for entity matching."""
import csv, re
import numpy as np

rows = list(csv.DictReader(open('work/norm.csv')))
BY = {r['record_id']: r for r in rows}
SRC = ['dataset_1','dataset_2','dataset_3','dataset_4']
EMB = {s: np.load(f'work/emb/{s}.npy') for s in SRC}
EMB_ID = {}
for s in SRC:
    sub = [r for r in rows if r['source'] == s]
    EMB[s] = EMB[s] / np.linalg.norm(EMB[s], axis=1, keepdims=True)
    for i, r in enumerate(sub): EMB_ID[r['record_id']] = (s, i)

def toks(s):
    return set(re.findall(r'[a-z0-9]+', (s or '').lower()))

def rel(a, b):
    if a and b:
        x, y = float(a), float(b)
        if x <= 0 or y <= 0: return None
        return abs(x - y) / max(x, y)
    return None

def jacc(a, b):
    if not a or not b: return None
    return len(a & b) / len(a | b)

def ovl(a, b):
    if not a or not b: return None
    return len(a & b) / min(len(a), len(b))

def fe(x, y):
    a, b = BY[x], BY[y]
    f = {}
    # brand
    fa, fb = a['brand'].lower(), b['brand'].lower()
    f['brand_eq'] = 1.0 if (fa and fb and fa == fb) else 0.0
    f['brand_missing'] = 1.0 if (not fa or not fb) else 0.0
    f['brand_compat'] = 1.0 if (not fa or not fb or fa == fb) else 0.0
    f['type_eq'] = 1.0 if a['product_type'] == b['product_type'] else 0.0
    # capacity
    c = rel(a['storage_gb'], b['storage_gb'])
    f['cap_eq'] = 1.0 if (c is not None and c <= 0.02) else 0.0
    f['cap_close'] = (1.0 - min(c, 1.0)) if c is not None else 0.5
    f['cap_missing'] = 1.0 if c is None else 0.0
    c = rel(a['vram_gb'], b['vram_gb'])
    f['vram_eq'] = 1.0 if (c is not None and c <= 0.02) else 0.0
    f['vram_missing'] = 1.0 if c is None else 0.0
    c = rel(a['read_speed_mb_s'], b['read_speed_mb_s'])
    f['rd_eq'] = 1.0 if (c is not None and c <= 0.05) else 0.0
    f['rd_missing'] = 1.0 if c is None else 0.0
    c = rel(a['write_speed_mb_s'], b['write_speed_mb_s'])
    f['wr_eq'] = 1.0 if (c is not None and c <= 0.05) else 0.0
    f['wr_missing'] = 1.0 if c is None else 0.0
    # identifiers
    ma, mb = a['model_number'].lower().strip(), b['model_number'].lower().strip()
    f['mpn_eq'] = 1.0 if (ma and mb and ma == mb) else 0.0
    f['mpn_missing'] = 1.0 if (not ma or not mb) else 0.0
    ta, tb = toks(ma), toks(mb)
    f['mpn_jac'] = jacc(ta, tb) if (ta and tb) else 0.0
    ta, tb = toks(a['model']), toks(b['model'])
    f['model_jac'] = jacc(ta, tb) if (ta and tb) else 0.0
    f['model_ovl'] = ovl(ta, tb) if (ta and tb) else 0.0
    # text
    ta = toks(a['title']) - toks(a['brand']); tb = toks(b['title']) - toks(b['brand'])
    f['title_jac'] = jacc(ta, tb) if (ta and tb) else 0.0
    f['title_ovl'] = ovl(ta, tb) if (ta and tb) else 0.0
    da, db = toks(a['description']), toks(b['description'])
    f['desc_jac'] = jacc(da, db) if (da and db) else 0.0
    # gpu chipset
    f['chip_eq'] = 1.0 if (a['chipset_name'] and b['chipset_name'] and
                           a['chipset_name'].lower() == b['chipset_name'].lower()) else 0.0
    f['chip_missing'] = 1.0 if (not a['chipset_name'] or not b['chipset_name']) else 0.0
    # specs
    for k in ('bus_type','interface_type','memory_type','form_factor','color','storage_connection_type'):
        va, vb = a[k].lower().strip(), b[k].lower().strip()
        f[k + '_eq'] = 1.0 if (va and vb and va == vb) else 0.0
        f[k + '_conflict'] = 1.0 if (va and vb and va != vb) else 0.0
    (s1, i1), (s2, i2) = EMB_ID[x], EMB_ID[y]
    f['emb_cos'] = float(EMB[s1][i1] @ EMB[s2][i2])
    return f

FEATURES = None
def feature_names():
    global FEATURES
    if FEATURES is None:
        FEATURES = list(fe('0', '0').keys()) if False else None
    return FEATURES
