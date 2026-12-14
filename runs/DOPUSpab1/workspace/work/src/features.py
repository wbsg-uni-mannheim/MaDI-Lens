"""Pair features for matching."""
import os, json, re
import numpy as np, pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein
from common import *

def name_keys(authors_json):
    if not authors_json:
        return [], set(), set()
    names = json.loads(authors_json)
    last, full = [], set()
    for n in names:
        t = tokens(n)
        if not t:
            continue
        last.append(t[-1])
        full.add(t[-1] + '_' + t[0][0])
    return last, set(last), full

def jac(a, b):
    if not a or not b:
        return np.nan
    return len(a & b) / len(a | b)

def num(x):
    try:
        return float(x)
    except Exception:
        return np.nan

PROC = re.compile(r'proceed|procedia|conference|symposium|workshop|papersonline|lecture notes|congress|meeting|'
                  r'companion|studies in health|multiconference|colloquium|summit|convention|medical imaging 20|'
                  r'notes in theoretical|eptcs|lipics|ceur', re.I)
# journals whose names look like proceedings
JOUR = re.compile(r'proceedings of the (acm on|national academy|ieee|royal society|vldb|institution|romanian)|'
                  r'proceedings on privacy|proc\. (acm|natl|vldb|ieee|r\. soc)', re.I)

RETR = re.compile(r'^\s*(\[retracted\]|retracted article:|retracted:|retraction:|withdrawn:)\s*', re.I)

def venue_kind(r):
    j = r['journal']
    if r['source'] == 'dblp':
        return 'C' if r['type'] in ('inproceedings', 'incollection') else 'J'
    if r['type'] in ('inproceedings', 'incollection', 'book-chapter'):
        return 'C'
    if j:
        return 'C' if PROC.search(j) and not JOUR.search(j) else 'J'
    return 'U'

def prefix_kind(ra, rb, sa, sb):
    # 2: shorter title is a prefix of the longer one ending at a separator (main title vs title+subtitle);
    # 3: shorter one is a dblp title cut elsewhere (dblp drops text after inline markup); 1: other prefix; 0: none
    a, b = fold(ra).strip(), fold(rb).strip()
    if not a or not b or a == b:
        return 0
    if len(a) > len(b):
        a, b, sa, sb = b, a, sb, sa
    ka, kb = re.sub(r'[^a-z0-9]+', '', a), re.sub(r'[^a-z0-9]+', '', b)
    if not ka or not kb.startswith(ka):
        return 0
    # find where the shorter one ends in the longer raw string
    n, i = 0, 0
    while i < len(b) and n < len(ka):
        if b[i].isalnum():
            n += 1
        i += 1
    rest = b[i:].lstrip()
    if not rest or rest[0] in ':.?!-–—(,;[':
        return 2
    return 3 if sa == 'dblp' else 1

def build_records():
    N = load_norm()
    R = pd.concat(N.values(), ignore_index=True).set_index('record_id')
    R['title'] = R.title.str.replace(RETR, '', regex=True)
    R['tk'] = R.title.map(title_key)
    R['ttok'] = R.title.map(lambda t: set(tokens(t)))
    R['ttxt'] = R.title.map(lambda t: ' '.join(tokens(t)))
    k = R.authors.map(name_keys)
    R['alast'] = k.map(lambda x: x[0])
    R['aset'] = k.map(lambda x: x[1])
    R['afull'] = k.map(lambda x: x[2])
    R['ntok'] = R.authors.map(lambda s: set(t for n in json.loads(s) for t in tokens(n) if len(t) > 1) if s else set())
    R['vnum'] = R.volume.map(lambda v: re.match(r'\d*', v).group())
    R['inum'] = R.issue.map(lambda v: re.sub(r'[^0-9]', '', v))
    R['jtok'] = R.journal.map(lambda t: set(tokens(t)))
    R['vkind'] = [venue_kind(r) for r in R[['journal', 'source', 'type']].to_dict('records')]
    R['yr'] = R.publication_year.map(num)
    return R

def eq(a, b):
    if a == '' or b == '':
        return np.nan
    return float(a.lower() == b.lower())

def pair_features(R, pairs):
    a = R.loc[pairs.id1.values]
    b = R.loc[pairs.id2.values]
    F = {}
    sa, sb = a.source.values, b.source.values
    F['sp'] = np.array([{('crossref', 'dblp'): 0, ('crossref', 'open_alex'): 1, ('dblp', 'open_alex'): 2}[(x, y)] for x, y in zip(sa, sb)])
    ta, tb = a.ttxt.values, b.ttxt.values
    F['t_ratio'] = np.array([fuzz.ratio(x, y) for x, y in zip(ta, tb)]) / 100
    F['t_tsr'] = np.array([fuzz.token_set_ratio(x, y) for x, y in zip(ta, tb)]) / 100
    F['t_partial'] = np.array([fuzz.partial_ratio(x, y) if x and y else 0 for x, y in zip(ta, tb)]) / 100
    F['t_exact'] = (a.tk.values == b.tk.values) & (a.tk.values != '')
    ka, kb = a.tk.values, b.tk.values
    F['t_prefix'] = np.array([bool(x) and bool(y) and (x.startswith(y) or y.startswith(x)) for x, y in zip(ka, kb)])
    F['t_prefix2'] = np.array([prefix_kind(x, y, p, q) for x, y, p, q in zip(a.title.values, b.title.values, sa, sb)])
    va, vb = a.vkind.values, b.vkind.values
    F['kind_conflict'] = ((va == 'C') & (vb == 'J')) | ((va == 'J') & (vb == 'C'))
    F['t_jac'] = np.array([jac(x, y) for x, y in zip(a.ttok.values, b.ttok.values)])
    la, lb = a.tk.str.len().values, b.tk.str.len().values
    F['t_minlen'] = np.minimum(la, lb)
    F['t_lenratio'] = np.minimum(la, lb) / np.maximum(np.maximum(la, lb), 1)
    F['a_jac'] = np.array([jac(x, y) for x, y in zip(a.aset.values, b.aset.values)])
    F['a_fjac'] = np.array([jac(x, y) for x, y in zip(a.afull.values, b.afull.values)])
    F['a_tokjac'] = np.array([jac(x, y) for x, y in zip(a.ntok.values, b.ntok.values)])
    F['a_tokcont'] = np.array([len(x & y) / min(len(x), len(y)) if x and y else np.nan for x, y in zip(a.ntok.values, b.ntok.values)])
    F['vnum_eq'] = np.array([eq(x, y) for x, y in zip(a.vnum.values, b.vnum.values)], dtype=float)
    F['inum_eq'] = np.array([eq(x, y) for x, y in zip(a.inum.values, b.inum.values)], dtype=float)
    F['a_first'] = np.array([(x[0] == y[0]) if x and y else np.nan for x, y in zip(a.alast.values, b.alast.values)], dtype=float)
    na, nb = a.alast.map(len).values, b.alast.map(len).values
    F['a_ndiff'] = np.where((na > 0) & (nb > 0), np.abs(na - nb), np.nan)
    F['a_nmin'] = np.minimum(na, nb)
    F['yr_diff'] = (a.yr.values - b.yr.values)
    F['yr_absdiff'] = np.abs(F['yr_diff'])
    for c in ('volume', 'issue', 'first_page', 'last_page', 'type'):
        F[c + '_eq'] = np.array([eq(x, y) for x, y in zip(a[c].values, b[c].values)], dtype=float)
        F[c + '_pres'] = (a[c].values != '').astype(int) * 2 + (b[c].values != '').astype(int)
    F['type_a'] = a.type.map({'article': 0, 'inproceedings': 1, 'incollection': 2}).fillna(3).values
    F['type_b'] = b.type.map({'article': 0, 'inproceedings': 1, 'incollection': 2}).fillna(3).values
    F['j_jac'] = np.array([jac(x, y) for x, y in zip(a.jtok.values, b.jtok.values)])
    F['j_pres'] = (a.journal.values != '').astype(int) * 2 + (b.journal.values != '').astype(int)
    ca, cb = a.cited_by_count.map(num).values, b.cited_by_count.map(num).values
    F['cite_rel'] = np.abs(ca - cb) / np.maximum(np.maximum(ca, cb), 1)
    ra, rb = a.referenced_works_count.map(num).values, b.referenced_works_count.map(num).values
    F['ref_diff'] = np.abs(ra - rb)
    return pd.DataFrame({k: np.asarray(v, dtype=float) for k, v in F.items()})
