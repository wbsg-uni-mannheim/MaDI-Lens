"""Pairwise similarity features for candidate pairs."""
import os, re
import numpy as np, pandas as pd
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
SRC = [f'dataset_{i}' for i in range(1, 5)]
VARIANT = ['super', 'ti', 'xt', 'oc', 'pro', 'evo', 'plus', 'qvo', 'max', 'mini', 'lite', 'gaming', 'ultra', 'portable',
           'external', 'nas', 'red', 'blue', 'black', 'green', 'purple', 'gold', 'nvme', 'sata', 'sas', 'dual', 'strix', 'tuf',
           'windforce', 'ventus', 'aorus', 'eagle', 'twin', 'phoenix', 'amp', 'xc', 'ftw3', 'ftw', 'sc', 'hybrid', 'low', 'profile']

from blocking import code_tokens

def ntok(s):
    return set(re.findall(r'[a-z0-9]+', (s or '').lower()))

def nums(s):
    return set(re.findall(r'\d+(?:\.\d+)?', (s or '').lower()))

def nk(x):
    return re.sub(r'[^a-z0-9]', '', x.lower()) if x else None

def rel(a, b):
    if a is None or b is None or (isinstance(a, float) and np.isnan(a)) or (isinstance(b, float) and np.isnan(b)): return -1.0
    return float(abs(a - b) / max(abs(a), abs(b), 1e-9))

def eq(a, b):
    if a is None or b is None or (isinstance(a, float) and np.isnan(a)) or (isinstance(b, float) and np.isnan(b)): return -1
    return int(str(a).lower() == str(b).lower())

GPU_RE = re.compile(r'\b(rtx|gtx|gt|rx|wx|quadro\s*[a-z]*|vega)\s*-?(\d{2,4})\s*(ti|super|xt|s\b)?', re.I)

def gpu_model(t):
    out = set()
    for m in GPU_RE.finditer(t or ''):
        suf = (m.group(3) or '').lower()
        suf = 'super' if suf == 's' else suf
        out.add(m.group(2) + suf)
    return out

def rpm(t):
    t = (t or '').lower()
    m = re.search(r'(\d{4,5})\s*rpm', t) or re.search(r'(\d{1,2}(?:\.\d)?)\s*k\s*(?:rpm)?\b', t)
    if not m: return None
    v = float(m.group(1))
    return v * 1000 if v < 100 else v

def cache(t):
    m = re.search(r'(\d{2,3})\s*mb\s*(?:cache|buffer)?', (t or '').lower())
    return float(m.group(1)) if m else None

def tcap(t):
    from normalize import caps_in
    c = caps_in(t)
    return c[0] if c else None

def setcmp(a, b):
    if not a or not b: return -1
    return int(bool(a & b)) * (1 + int(a == b))

def build(cand):
    recs = [pd.read_pickle(f'{B}/work/norm/{s}.pkl') for s in SRC]
    embs = [np.load(f'{B}/work/emb/d{i+1}.npy') for i in range(4)]
    embs = [e / np.linalg.norm(e, axis=1, keepdims=True) for e in embs]
    sidx = {s: i for i, s in enumerate(SRC)}
    alltitle = pd.concat([d.title.fillna('') for d in recs])
    vec = TfidfVectorizer(analyzer='word', token_pattern=r'[a-z0-9]+', lowercase=True, sublinear_tf=True).fit(alltitle)
    T = [vec.transform(d.title.fillna('')) for d in recs]
    full = [(d.title.fillna('') + ' ' + d.description.fillna('').str.slice(0, 500)) for d in recs]
    vd = TfidfVectorizer(analyzer='word', token_pattern=r'[a-z0-9]+', lowercase=True, sublinear_tf=True, min_df=2).fit(pd.concat(full))
    D = [vd.transform(f_) for f_ in full]
    R = [d.to_dict('records') for d in recs]
    toks = [[code_tokens(r) for r in rr] for rr in R]
    feats = []
    for c in cand.itertuples(index=False):
        a, b = sidx[c.s1], sidx[c.s2]
        x, y = R[a][c.r1], R[b][c.r2]
        tx, ty = x['title'] or '', y['title'] or ''
        f = {}
        f['emb'] = float(embs[a][c.r1] @ embs[b][c.r2])
        f['tfidf'] = float((T[a][c.r1] @ T[b][c.r2].T).toarray()[0, 0])
        f['tsr'] = fuzz.token_set_ratio(tx.lower(), ty.lower()) / 100
        f['tsort'] = fuzz.token_sort_ratio(tx.lower(), ty.lower()) / 100
        A, Bt = ntok(tx), ntok(ty)
        f['jac'] = len(A & Bt) / max(1, len(A | Bt))
        na, nb = nums(tx), nums(ty)
        f['num_jac'] = len(na & nb) / max(1, len(na | nb))
        f['num_diff'] = len(na ^ nb)
        va = {v for v in VARIANT if v in A}; vb = {v for v in VARIANT if v in Bt}
        f['var_diff'] = len(va ^ vb)
        ca, cb = toks[a][c.r1], toks[b][c.r2]
        f['code_shared'] = len(ca & cb)
        f['code_conflict'] = int(bool(ca) and bool(cb) and not (ca & cb))
        mx, my = nk(x['model_number']), nk(y['model_number'])
        f['mn_eq'] = -1 if not (mx and my) else int(mx == my)
        f['mn_in_title'] = int(bool(mx and mx in nk(ty))) + int(bool(my and my in nk(tx)))
        mdx, mdy = nk(x['model']), nk(y['model'])
        f['model_eq'] = -1 if not (mdx and mdy) else int(mdx == mdy)
        f['model_fz'] = -1 if not (mdx and mdy) else fuzz.ratio(mdx, mdy) / 100
        f['brand_eq'] = eq(x['brand'], y['brand'])
        f['type_eq'] = eq(x['product_type'], y['product_type'])
        f['cap_rel'] = rel(x['storage_gb'], y['storage_gb'])
        f['vram_rel'] = rel(x['vram_gb'], y['vram_gb'])
        f['read_rel'] = rel(x['read_speed_mb_s'], y['read_speed_mb_s'])
        f['write_rel'] = rel(x['write_speed_mb_s'], y['write_speed_mb_s'])
        f['chip_eq'] = eq(x['chipset_name'], y['chipset_name'])
        f['mem_eq'] = eq(x['memory_type'], y['memory_type'])
        f['iface_eq'] = eq(x['interface_type'], y['interface_type'])
        f['ff_eq'] = eq(x['form_factor'], y['form_factor'])
        f['bus_eq'] = eq(x['bus_type'], y['bus_type'])
        f['conn_eq'] = eq(x['storage_connection_type'], y['storage_connection_type'])
        f['gpu_m'] = setcmp(gpu_model(tx), gpu_model(ty))
        f['rpm_rel'] = rel(rpm(tx + ' ' + (x['description'] or '')[:300]), rpm(ty + ' ' + (y['description'] or '')[:300]))
        f['cache_rel'] = rel(cache(tx), cache(ty))
        f['tcap_rel'] = rel(tcap(tx), tcap(ty))
        f['tfidf_desc'] = float((D[a][c.r1] @ D[b][c.r2].T).toarray()[0, 0])
        feats.append(f)
    return pd.DataFrame(feats)
