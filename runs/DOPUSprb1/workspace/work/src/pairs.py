"""Blocking and pairwise feature computation."""
import collections, re
import numpy as np

K_SRC = 8
K_CAP = 15
BRAND_FAMILY = {'HPE': 'HP', 'HP': 'HP', 'XPG': 'ADATA', 'Micron': 'Crucial', 'HyperX': 'Kingston'}


def block(recs, E, strong):
    """Candidate pairs: per-source embedding kNN within product type, kNN among records with the same
    capacity and brand family, plus all pairs sharing a strong part-number code."""
    n = len(recs)
    S = E @ E.T
    types = np.array([r.n['product_type'] or '?' for r in recs])
    srcs = np.array([r.src for r in recs])
    caps = np.array([round(r.n['storage_gb'] or r.tcap or 0) if r.n['product_type'] != 'GPU'
                     else round(r.n['vram_gb'] or 0) for r in recs])
    brands = np.array([(BRAND_FAMILY.get(r.n['brand'], r.n['brand']) or '?').lower() for r in recs])
    cands = set()

    def take(i, sims, mask, k):
        sims = np.where(mask, sims, -9)
        k = min(k, int(mask.sum()))
        if k <= 0:
            return
        for j in np.argpartition(-sims, k - 1)[:k]:
            if sims[j] > 0.5 and j != i:
                cands.add((min(i, j), max(i, j)))

    for i in range(n):
        ok = (types == types[i]) | (types == '?') | (types[i] == '?')
        ok[i] = False
        for s in np.unique(srcs):
            take(i, S[i], ok & (srcs == s), K_SRC)
        if caps[i]:
            same = ok & (caps == caps[i]) & ((brands == brands[i]) | (brands == '?') | (brands[i] == '?'))
            take(i, S[i], same, K_CAP)
    by_code = collections.defaultdict(list)
    for r in recs:
        for c in r.codes & strong:
            by_code[c].append(r.idx)
    for c, ids in by_code.items():
        for a in ids:
            for b in ids:
                if a < b:
                    cands.add((a, b))
    return sorted(cands), S


def brand_rel(a, b):
    if not a or not b:
        return 0
    a = BRAND_FAMILY.get(a, a).lower()
    b = BRAND_FAMILY.get(b, b).lower()
    if a == b:
        return 1
    if a in ('nvidia', 'amd') or b in ('nvidia', 'amd'):  # chip maker named instead of board partner
        return 0
    return -1


def num_conflict(x, y, tol=0.03):
    if x is None or y is None:
        return 0
    return 1 if abs(x - y) > tol * max(x, y) else -1


def code_similar(c1, c2):
    """Two codes of the same shape (likely the same numbering scheme)."""
    shape = lambda c: re.sub(r'[A-Z]', 'A', re.sub(r'\d', '9', c))
    return (c1[:3] == c2[:3] and abs(len(c1) - len(c2)) <= 3) or (len(c1) >= 8 and shape(c1) == shape(c2))


def code_rel(a, b, strong):
    ca, cb = a.codes, b.codes
    shared = ca & cb
    if shared & strong:
        return 2
    # prefix relation (regional suffixes), e.g. MZ76E500B vs MZ76E500BW
    for x in ca:
        for y in cb:
            if len(x) >= 7 and len(y) >= 7 and (x.startswith(y) or y.startswith(x)):
                return 1
    sa, sb = ca & strong, cb & strong
    if sa and sb:
        for x in sa:
            for y in sb:
                if code_similar(x, y):
                    return -1
    return 0


def wjacc(a, b, idf, stop):
    A = set(a) - stop
    B = set(b) - stop
    if not A or not B:
        return 0.0, 0.0
    inter = sum(idf.get(t, 1) for t in A & B)
    uni = sum(idf.get(t, 1) for t in A | B)
    diff = sum(idf.get(t, 1) for t in A ^ B)
    return inter / uni, diff


def features(a, b, S, strong, idf, stop):
    na, nb = a.n, b.n
    f = {}
    f['cos'] = float(S[a.idx, b.idx])
    f['type_conf'] = int(bool(na['product_type'] and nb['product_type'] and na['product_type'] != nb['product_type']))
    f['brand'] = brand_rel(na['brand'], nb['brand'])
    f['cap'] = num_conflict(na['storage_gb'] or a.tcap, nb['storage_gb'] or b.tcap) if na['product_type'] != 'GPU' else 0
    f['color_conf'] = int(bool(a.colors and b.colors and not (a.colors & b.colors)))
    f['vram'] = num_conflict(na['vram_gb'], nb['vram_gb'], 0.01)
    ca, cb = na['chipset_name'], nb['chipset_name']
    f['chip'] = 0 if not (ca and cb) else (1 if ca.lower() != cb.lower() else -1)
    f['code'] = code_rel(a, b, strong)
    fl = soft = 0
    for k in ('rpm', 'link', 'ff', 'proto', 'cache'):
        if k in a.flags and k in b.flags and a.flags[k] != b.flags[k]:
            if k in ('ff', 'proto'):
                fl += 1
            else:
                soft += 1
    f['flag_conf'] = fl + soft
    f['flag_hard'] = int(fl > 0 or soft > 1)
    sa, sb = a.flags['series'], b.flags['series']
    f['series_conf'] = int(bool(sa and sb and not (sa & sb)))
    ma_m, mb_m = a.flags['mods'], b.flags['mods']
    if na['product_type'] == 'GPU':
        ma_m, mb_m = set(), set()
    elif na['product_type'] == 'USB_STICK' or nb['product_type'] == 'USB_STICK':
        ma_m, mb_m = ma_m - {'ultra', 'mini'}, mb_m - {'ultra', 'mini'}
    f['mod_mis'] = len(ma_m ^ mb_m)
    gpu = na['product_type'] == 'GPU' or nb['product_type'] == 'GPU'
    both_cap = bool((na['storage_gb'] or a.tcap) and (nb['storage_gb'] or b.tcap))
    f['generic'] = int(not na['brand'] and not nb['brand'] and not gpu and not both_cap and f['cos'] < 0.95)
    f['oc_mis'] = int(na['product_type'] == 'GPU' and a.flags['oc'] != b.flags['oc'])
    f['line_diff'] = len(a.lines ^ b.lines)
    f['line_conf'] = int(na['product_type'] != 'GPU' and bool(a.lines - b.lines) and bool(b.lines - a.lines))
    f['half_generic'] = int(not gpu and f['cos'] < 0.95 and ((not na['brand'] and not (na['storage_gb'] or a.tcap)) or
                                                             (not nb['brand'] and not (nb['storage_gb'] or b.tcap))))
    ma, mb = na['memory_type'], nb['memory_type']
    f['mem'] = int(gpu and bool(ma and mb) and ma.lower() != mb.lower())
    f['line_shared'] = len(a.lines & b.lines)
    f['wj'], f['wdiff'] = wjacc(a.mtoks, b.mtoks, idf, stop)
    f['same_src'] = int(a.src == b.src)
    # one-sided distinctive words: both sides having unique words signals a variant conflict
    caps = set()
    for v in (na['storage_gb'], nb['storage_gb'], na['vram_gb'], nb['vram_gb']):
        if v:
            caps |= {fmt(v), fmt(v / 1000)}
    A = set(a.mtoks) - stop
    B = set(b.mtoks) - stop
    ua = [t for t in A - B if t not in caps]
    ub = [t for t in B - A if t not in caps]
    wa = sum(idf.get(t, 1) for t in ua if not t[0].isdigit())
    wb = sum(idf.get(t, 1) for t in ub if not t[0].isdigit())
    f['uniq_min'] = min(wa, wb)
    f['uniq_max'] = max(wa, wb)
    da = [t for t in ua if t[0].isdigit()]
    db = [t for t in ub if t[0].isdigit()]
    f['num_min'] = min(len(da), len(db))
    ma_, mb_ = a.mv - caps, b.mv - caps
    f['mv_conf'] = min(len(ma_ - mb_), len(mb_ - ma_))
    f['mv_shared'] = len(ma_ & mb_)
    ta, tb = a.mt - b.codes, b.mt - a.codes
    f['mt_conf'] = int(bool(ta and tb and not any(x in y or y in x for x in ta for y in tb)))
    f['mt_shared'] = len(ta & tb)
    btoks = set(re.findall(r'[a-z]+', ((na['brand'] or '') + ' ' + (nb['brand'] or '')).lower())) | {'wd', 'hpe', 'hp'}
    named = bool((a.lines & b.lines) or f['mt_shared'] or ((ma_ & mb_) - btoks))
    f['mod_conf'] = int(bool(f['mod_mis']) and named)
    ma, mb = mnorm(na['model']), mnorm(nb['model'])
    f['model_eq'] = 0 if not (ma and mb) else (1 if ma == mb or ma in mb or mb in ma else -1)
    return f


def fmt(v):
    v = float(v)
    return str(int(v)) if v == int(v) else str(v)


def mnorm(m):
    return re.sub(r'[^a-z0-9]', '', (m or '').lower())


FEATS = ['cos', 'brand', 'flag_conf', 'oc_mis', 'line_diff', 'line_shared', 'wj', 'wdiff', 'same_src', 'uniq_min',
         'uniq_max', 'num_min', 'model_eq', 'color_conf', 'mv_conf', 'mv_shared', 'mt_conf', 'mt_shared']


def hard(f):
    return bool(f['type_conf'] or (f['brand'] == -1 and f['code'] != 2) or f['cap'] == 1 or f['vram'] == 1 or
                (f['chip'] == 1 and f['code'] != 2) or (f['mem'] and f['code'] != 2))


def no_evidence(f):
    """No visible title/spec difference between the two records."""
    return not (f['flag_conf'] or f['mt_conf'] or f['series_conf'] or f['mod_conf'] or f['mv_conf'] or f['num_min'] or f['mod_mis'] or f['line_conf'] or f['color_conf']
                or f['oc_mis'] or f['line_diff'] or f['uniq_min'] >= 2)
