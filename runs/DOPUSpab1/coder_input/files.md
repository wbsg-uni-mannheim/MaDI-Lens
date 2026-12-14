The files of workspace/work/ and workspace/submission/ as the run left them (23 files; pylibs/, bin/ and __pycache__/ left out). 12 files follow in full, each line with its number; then one line of facts per other file (11).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from the source tables.
   3 set -euo pipefail
   4 cd "$(dirname "$0")/.."
   5 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 export PYTHONPATH="$PWD/work/pylibs${PYTHONPATH:+:$PYTHONPATH}"
   7 mkdir -p submission work/cache
   8 $PY work/src/normalize.py    # schema mapping + normalization
   9 $PY work/src/blocking.py     # candidates
  10 $PY work/src/featurize.py    # pair features (cache)
  11 $PY work/src/matching.py     # scored pairs
  12 $PY work/src/cluster.py      # correspondences + membership (cache)
  13 $PY work/src/fusion.py       # fused, membership, provenance
<<<END FILE work/rebuild.sh>>>
<<<FILE work/src/blocking.py (68 lines)>>>
   1 """Stage 3: blocking. Title TF-IDF top-k neighbours per source pair + author/year block for short titles."""
   2 import os, json, itertools
   3 import numpy as np, pandas as pd, torch
   4 from sklearn.feature_extraction.text import TfidfVectorizer
   5 from common import *
   6 
   7 TOPK = 8
   8 MINSIM = 0.25
   9 
  10 def author_key(name):
  11     t = tokens(name)
  12     if not t:
  13         return None
  14     return t[-1] + '_' + t[0][0]
  15 
  16 def main():
  17     N = load_norm()
  18     allrec = pd.concat(N.values(), ignore_index=True)
  19     allrec['ttxt'] = allrec.title.map(lambda t: ' '.join(tokens(t)))
  20     vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), min_df=2, sublinear_tf=True, dtype=np.float32)
  21     X = vec.fit_transform(allrec.ttxt)
  22     idx = {s: np.where(allrec.source.values == s)[0] for s in SOURCES}
  23     ids = allrec.record_id.values
  24     pairs = set()
  25     dev = 'cuda' if torch.cuda.is_available() else 'cpu'
  26     def topk(a, b):
  27         Bt = torch.tensor(X[idx[b]].T.toarray(), device=dev)
  28         out = []
  29         A = X[idx[a]]
  30         for st in range(0, A.shape[0], 2000):
  31             Ac = torch.tensor(A[st:st + 2000].toarray(), device=dev)
  32             S = Ac @ Bt
  33             v, j = torch.topk(S, TOPK, dim=1)
  34             v, j = v.cpu().numpy(), j.cpu().numpy()
  35             r = np.repeat(np.arange(st, st + v.shape[0]), TOPK)
  36             m = v.ravel() >= MINSIM
  37             out.append((idx[a][r[m]], idx[b][j.ravel()[m]]))
  38         return out
  39     for a, b in itertools.combinations(SOURCES, 2):
  40         for ia, ib in topk(a, b):
  41             pairs.update(zip(ids[ia], ids[ib]))
  42         for ib, ia in topk(b, a):
  43             pairs.update(zip(ids[ia], ids[ib]))
  44         print(a, b, len(pairs))
  45         torch.cuda.empty_cache()
  46     # author block for short / missing titles
  47     allrec['ntok'] = allrec.ttxt.str.split().map(len)
  48     allrec['fa'] = allrec.authors.map(lambda s: author_key(json.loads(s)[0]) if s else None)
  49     allrec['la'] = allrec.authors.map(lambda s: author_key(json.loads(s)[-1]) if s else None)
  50     allrec['yr'] = pd.to_numeric(allrec.publication_year, errors='coerce')
  51     short = allrec[allrec.ntok <= 3]
  52     order = {s: i for i, s in enumerate(SOURCES)}
  53     n0 = len(pairs)
  54     for key in ('fa', 'la'):
  55         full = allrec.dropna(subset=[key])[['record_id', 'source', 'yr', key]]
  56         sizes = full.groupby(key).size()
  57         full = full[full[key].isin(sizes[sizes <= 600].index)]
  58         m = short[['record_id', 'source', 'yr', key]].merge(full, on=key, suffixes=('', '_o'))
  59         m = m[(m.source != m.source_o) & ((m.yr - m.yr_o).abs() <= 1)]
  60         for r1, s1, r2, s2 in zip(m.record_id, m.source, m.record_id_o, m.source_o):
  61             pairs.add((r1, r2) if order[s1] < order[s2] else (r2, r1))
  62     print('author block added', len(pairs) - n0)
  63     df = pd.DataFrame(sorted(pairs), columns=['id1', 'id2'])
  64     write_csv(df, os.path.join(SUB, 'blocking', 'candidates.csv'))
  65     print('candidates', len(df))
  66 
  67 if __name__ == '__main__':
  68     main()
<<<END FILE work/src/blocking.py>>>
<<<FILE work/src/cluster.py (46 lines)>>>
   1 """Stage 5: greedy one-to-one + source-consistent clustering (at most one record per source per entity)."""
   2 import os
   3 import numpy as np, pandas as pd
   4 from common import *
   5 
   6 def main():
   7     S = pd.read_csv(os.path.join(SUB, 'matching', 'scored_pairs.csv'), dtype={'id1': str, 'id2': str})
   8     S = S[S.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
   9     N = load_norm()
  10     ids = [r for s in SOURCES for r in N[s].record_id]
  11     src = {r: r.rsplit('-', 1)[0] for r in ids}
  12     parent = {r: r for r in ids}
  13     members = {r: {src[r]: r} for r in ids}
  14     def find(x):
  15         while parent[x] != x:
  16             parent[x] = parent[parent[x]]
  17             x = parent[x]
  18         return x
  19     acc = []
  20     for a, b, sc in zip(S.id1, S.id2, S.score):
  21         ra, rb = find(a), find(b)
  22         if ra == rb:
  23             # already in same cluster through a third record: keep edge if consistent
  24             if members[ra].get(src[a]) == a and members[ra].get(src[b]) == b:
  25                 acc.append((a, b, sc))
  26             continue
  27         if set(members[ra]) & set(members[rb]):
  28             continue
  29         parent[rb] = ra
  30         members[ra].update(members.pop(rb))
  31         acc.append((a, b, sc))
  32     write_csv(pd.DataFrame(acc, columns=['id1', 'id2', 'score']), os.path.join(SUB, 'correspondences.csv'))
  33     rows = []
  34     for r in ids:
  35         root = find(r)
  36         rows.append((r, src[r], root))
  37     M = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
  38     # stable cluster id: smallest member id
  39     M['cluster_id'] = 'c_' + M.groupby('root').record_id.transform('min')
  40     M = M.drop(columns='root')
  41     M.to_csv(os.path.join(CACHE, 'membership.csv'), index=False)
  42     print('accepted edges', len(acc), 'clusters', M.cluster_id.nunique(),
  43           M.groupby('cluster_id').size().value_counts().sort_index().to_dict())
  44 
  45 if __name__ == '__main__':
  46     main()
<<<END FILE work/src/cluster.py>>>
<<<FILE work/src/common.py (37 lines)>>>
   1 import os, re, json, unicodedata
   2 import pandas as pd
   3 
   4 ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
   5 DATA = os.path.join(ROOT, 'task', 'input', 'data')
   6 SUB = os.path.join(ROOT, 'submission')
   7 CACHE = os.path.join(ROOT, 'work', 'cache')
   8 SOURCES = ['crossref', 'dblp', 'open_alex']
   9 ATTRS = ['type', 'title', 'authors', 'publication_year', 'journal', 'volume', 'issue',
  10          'first_page', 'last_page', 'referenced_works_count', 'cited_by_count']
  11 
  12 def write_csv(df, path):
  13     os.makedirs(os.path.dirname(path), exist_ok=True)
  14     tmp = path + '.tmp'
  15     df.to_csv(tmp, index=False)
  16     os.replace(tmp, path)
  17 
  18 def fold(t):
  19     if not isinstance(t, str):
  20         return ''
  21     t = unicodedata.normalize('NFKD', t)
  22     t = ''.join(c for c in t if not unicodedata.combining(c))
  23     return t.lower()
  24 
  25 def title_key(t):
  26     return re.sub(r'[^a-z0-9]+', '', fold(t))
  27 
  28 def tokens(t):
  29     return re.findall(r'[a-z0-9]+', fold(t))
  30 
  31 def load_norm():
  32     out = {}
  33     for s in SOURCES:
  34         df = pd.read_csv(os.path.join(SUB, 'normalization', s + '.csv'), dtype=str, keep_default_na=False)
  35         df['source'] = s
  36         out[s] = df
  37     return out
<<<END FILE work/src/common.py>>>
<<<FILE work/src/features.py (140 lines)>>>
   1 """Pair features for matching."""
   2 import os, json, re
   3 import numpy as np, pandas as pd
   4 from rapidfuzz import fuzz
   5 from rapidfuzz.distance import Levenshtein
   6 from common import *
   7 
   8 def name_keys(authors_json):
   9     if not authors_json:
  10         return [], set(), set()
  11     names = json.loads(authors_json)
  12     last, full = [], set()
  13     for n in names:
  14         t = tokens(n)
  15         if not t:
  16             continue
  17         last.append(t[-1])
  18         full.add(t[-1] + '_' + t[0][0])
  19     return last, set(last), full
  20 
  21 def jac(a, b):
  22     if not a or not b:
  23         return np.nan
  24     return len(a & b) / len(a | b)
  25 
  26 def num(x):
  27     try:
  28         return float(x)
  29     except Exception:
  30         return np.nan
  31 
  32 PROC = re.compile(r'proceed|procedia|conference|symposium|workshop|papersonline|lecture notes|congress|meeting|'
  33                   r'companion|studies in health|multiconference|colloquium|summit|convention|medical imaging 20|'
  34                   r'notes in theoretical|eptcs|lipics|ceur', re.I)
  35 # journals whose names look like proceedings
  36 JOUR = re.compile(r'proceedings of the (acm on|national academy|ieee|royal society|vldb|institution|romanian)|'
  37                   r'proceedings on privacy|proc\. (acm|natl|vldb|ieee|r\. soc)', re.I)
  38 
  39 RETR = re.compile(r'^\s*(\[retracted\]|retracted article:|retracted:|retraction:|withdrawn:)\s*', re.I)
  40 
  41 def venue_kind(r):
  42     j = r['journal']
  43     if r['source'] == 'dblp':
  44         return 'C' if r['type'] in ('inproceedings', 'incollection') else 'J'
  45     if r['type'] in ('inproceedings', 'incollection', 'book-chapter'):
  46         return 'C'
  47     if j:
  48         return 'C' if PROC.search(j) and not JOUR.search(j) else 'J'
  49     return 'U'
  50 
  51 def prefix_kind(ra, rb, sa, sb):
  52     # 2: shorter title is a prefix of the longer one ending at a separator (main title vs title+subtitle);
  53     # 3: shorter one is a dblp title cut elsewhere (dblp drops text after inline markup); 1: other prefix; 0: none
  54     a, b = fold(ra).strip(), fold(rb).strip()
  55     if not a or not b or a == b:
  56         return 0
  57     if len(a) > len(b):
  58         a, b, sa, sb = b, a, sb, sa
  59     ka, kb = re.sub(r'[^a-z0-9]+', '', a), re.sub(r'[^a-z0-9]+', '', b)
  60     if not ka or not kb.startswith(ka):
  61         return 0
  62     # find where the shorter one ends in the longer raw string
  63     n, i = 0, 0
  64     while i < len(b) and n < len(ka):
  65         if b[i].isalnum():
  66             n += 1
  67         i += 1
  68     rest = b[i:].lstrip()
  69     if not rest or rest[0] in ':.?!-–—(,;[':
  70         return 2
  71     return 3 if sa == 'dblp' else 1
  72 
  73 def build_records():
  74     N = load_norm()
  75     R = pd.concat(N.values(), ignore_index=True).set_index('record_id')
  76     R['title'] = R.title.str.replace(RETR, '', regex=True)
  77     R['tk'] = R.title.map(title_key)
  78     R['ttok'] = R.title.map(lambda t: set(tokens(t)))
  79     R['ttxt'] = R.title.map(lambda t: ' '.join(tokens(t)))
  80     k = R.authors.map(name_keys)
  81     R['alast'] = k.map(lambda x: x[0])
  82     R['aset'] = k.map(lambda x: x[1])
  83     R['afull'] = k.map(lambda x: x[2])
  84     R['ntok'] = R.authors.map(lambda s: set(t for n in json.loads(s) for t in tokens(n) if len(t) > 1) if s else set())
  85     R['vnum'] = R.volume.map(lambda v: re.match(r'\d*', v).group())
  86     R['inum'] = R.issue.map(lambda v: re.sub(r'[^0-9]', '', v))
  87     R['jtok'] = R.journal.map(lambda t: set(tokens(t)))
  88     R['vkind'] = [venue_kind(r) for r in R[['journal', 'source', 'type']].to_dict('records')]
  89     R['yr'] = R.publication_year.map(num)
  90     return R
  91 
  92 def eq(a, b):
  93     if a == '' or b == '':
  94         return np.nan
  95     return float(a.lower() == b.lower())
  96 
  97 def pair_features(R, pairs):
  98     a = R.loc[pairs.id1.values]
  99     b = R.loc[pairs.id2.values]
 100     F = {}
 101     sa, sb = a.source.values, b.source.values
 102     F['sp'] = np.array([{('crossref', 'dblp'): 0, ('crossref', 'open_alex'): 1, ('dblp', 'open_alex'): 2}[(x, y)] for x, y in zip(sa, sb)])
 103     ta, tb = a.ttxt.values, b.ttxt.values
 104     F['t_ratio'] = np.array([fuzz.ratio(x, y) for x, y in zip(ta, tb)]) / 100
 105     F['t_tsr'] = np.array([fuzz.token_set_ratio(x, y) for x, y in zip(ta, tb)]) / 100
 106     F['t_partial'] = np.array([fuzz.partial_ratio(x, y) if x and y else 0 for x, y in zip(ta, tb)]) / 100
 107     F['t_exact'] = (a.tk.values == b.tk.values) & (a.tk.values != '')
 108     ka, kb = a.tk.values, b.tk.values
 109     F['t_prefix'] = np.array([bool(x) and bool(y) and (x.startswith(y) or y.startswith(x)) for x, y in zip(ka, kb)])
 110     F['t_prefix2'] = np.array([prefix_kind(x, y, p, q) for x, y, p, q in zip(a.title.values, b.title.values, sa, sb)])
 111     va, vb = a.vkind.values, b.vkind.values
 112     F['kind_conflict'] = ((va == 'C') & (vb == 'J')) | ((va == 'J') & (vb == 'C'))
 113     F['t_jac'] = np.array([jac(x, y) for x, y in zip(a.ttok.values, b.ttok.values)])
 114     la, lb = a.tk.str.len().values, b.tk.str.len().values
 115     F['t_minlen'] = np.minimum(la, lb)
 116     F['t_lenratio'] = np.minimum(la, lb) / np.maximum(np.maximum(la, lb), 1)
 117     F['a_jac'] = np.array([jac(x, y) for x, y in zip(a.aset.values, b.aset.values)])
 118     F['a_fjac'] = np.array([jac(x, y) for x, y in zip(a.afull.values, b.afull.values)])
 119     F['a_tokjac'] = np.array([jac(x, y) for x, y in zip(a.ntok.values, b.ntok.values)])
 120     F['a_tokcont'] = np.array([len(x & y) / min(len(x), len(y)) if x and y else np.nan for x, y in zip(a.ntok.values, b.ntok.values)])
 121     F['vnum_eq'] = np.array([eq(x, y) for x, y in zip(a.vnum.values, b.vnum.values)], dtype=float)
 122     F['inum_eq'] = np.array([eq(x, y) for x, y in zip(a.inum.values, b.inum.values)], dtype=float)
 123     F['a_first'] = np.array([(x[0] == y[0]) if x and y else np.nan for x, y in zip(a.alast.values, b.alast.values)], dtype=float)
 124     na, nb = a.alast.map(len).values, b.alast.map(len).values
 125     F['a_ndiff'] = np.where((na > 0) & (nb > 0), np.abs(na - nb), np.nan)
 126     F['a_nmin'] = np.minimum(na, nb)
 127     F['yr_diff'] = (a.yr.values - b.yr.values)
 128     F['yr_absdiff'] = np.abs(F['yr_diff'])
 129     for c in ('volume', 'issue', 'first_page', 'last_page', 'type'):
 130         F[c + '_eq'] = np.array([eq(x, y) for x, y in zip(a[c].values, b[c].values)], dtype=float)
 131         F[c + '_pres'] = (a[c].values != '').astype(int) * 2 + (b[c].values != '').astype(int)
 132     F['type_a'] = a.type.map({'article': 0, 'inproceedings': 1, 'incollection': 2}).fillna(3).values
 133     F['type_b'] = b.type.map({'article': 0, 'inproceedings': 1, 'incollection': 2}).fillna(3).values
 134     F['j_jac'] = np.array([jac(x, y) for x, y in zip(a.jtok.values, b.jtok.values)])
 135     F['j_pres'] = (a.journal.values != '').astype(int) * 2 + (b.journal.values != '').astype(int)
 136     ca, cb = a.cited_by_count.map(num).values, b.cited_by_count.map(num).values
 137     F['cite_rel'] = np.abs(ca - cb) / np.maximum(np.maximum(ca, cb), 1)
 138     ra, rb = a.referenced_works_count.map(num).values, b.referenced_works_count.map(num).values
 139     F['ref_diff'] = np.abs(ra - rb)
 140     return pd.DataFrame({k: np.asarray(v, dtype=float) for k, v in F.items()})
<<<END FILE work/src/features.py>>>
<<<FILE work/src/featurize.py (11 lines)>>>
   1 import os, sys, time
   2 import pandas as pd
   3 from common import *
   4 from features import build_records, pair_features
   5 t = time.time()
   6 R = build_records()
   7 P = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
   8 F = pair_features(R, P)
   9 F.insert(0, 'id1', P.id1.values); F.insert(1, 'id2', P.id2.values)
  10 F.to_parquet(os.path.join(CACHE, 'features.parquet'))
  11 print(F.shape, time.time() - t)
<<<END FILE work/src/featurize.py>>>
<<<FILE work/src/fusion.py (91 lines)>>>
   1 """Stage 6: conflict resolution per attribute -> fused.csv, membership.csv, provenance.csv."""
   2 import os, json
   3 from collections import Counter
   4 import pandas as pd
   5 from common import *
   6 
   7 PRIO = {
   8     'type': ['dblp', 'crossref', 'open_alex'],
   9     'title': ['crossref', 'open_alex', 'dblp'],
  10     'authors': ['dblp', 'crossref', 'open_alex'],
  11     'publication_year': ['crossref', 'dblp', 'open_alex'],
  12     'volume': ['crossref', 'open_alex', 'dblp'],
  13     'issue': ['crossref', 'open_alex', 'dblp'],
  14     'first_page': ['crossref', 'open_alex', 'dblp'],
  15     'last_page': ['crossref', 'open_alex', 'dblp'],
  16 }
  17 FIRST = {  # first non-empty value by source priority
  18     'journal': ['crossref', 'open_alex', 'dblp'],
  19     'referenced_works_count': ['open_alex', 'crossref'],
  20     'cited_by_count': ['open_alex', 'crossref'],
  21 }
  22 
  23 def vote(cands, key, prio):
  24     """cands: list of (source, record_id, value). Majority over key(value); ties by source priority."""
  25     cands = [c for c in cands if c[2] != '']
  26     if not cands:
  27         return '', []
  28     cnt = Counter(key(v) for _, _, v in cands)
  29     rank = lambda c: (-cnt[key(c[2])], prio.index(c[0]))
  30     best = min(cands, key=rank)
  31     k = key(best[2])
  32     return best[2], [c[1] for c in cands if key(c[2]) == k]
  33 
  34 def name_key(n):
  35     t = tokens(n)
  36     return (t[-1], t[0][0]) if t else None
  37 
  38 def author_sim(a, b):
  39     ka = {name_key(n) for n in a} - {None}
  40     kb = {name_key(n) for n in b} - {None}
  41     if not ka or not kb:
  42         return 0.0
  43     return len(ka & kb) / max(len(ka), len(kb))
  44 
  45 def fuse_authors(cands):
  46     cands = [(s, r, json.loads(v)) for s, r, v in cands if v]
  47     if not cands:
  48         return '', []
  49     prio = PRIO['authors']
  50     def rank(c):
  51         sup = sum(author_sim(c[2], o[2]) for o in cands if o is not c)
  52         return (-round(sup, 6), prio.index(c[0]))
  53     best = min(cands, key=rank)
  54     same = [c[1] for c in cands if author_sim(best[2], c[2]) == 1.0 and len(best[2]) == len(c[2])]
  55     return json.dumps(best[2], ensure_ascii=False), same
  56 
  57 def main():
  58     N = load_norm()
  59     R = pd.concat(N.values(), ignore_index=True).set_index('record_id')
  60     M = pd.read_csv(os.path.join(CACHE, 'membership.csv'), dtype=str)
  61     fused, prov = [], []
  62     for cid, g in M.groupby('cluster_id', sort=True):
  63         recs = [(s, r, R.loc[r]) for r, s in zip(g.record_id, g.source)]
  64         row = {'_id': cid}
  65         for a in ATTRS:
  66             cands = [(s, r, x[a]) for s, r, x in recs]
  67             if a == 'authors':
  68                 v, src = fuse_authors(cands)
  69             elif a == 'title':
  70                 v, src = vote(cands, title_key, PRIO[a])
  71             elif a in PRIO:
  72                 v, src = vote(cands, lambda z: z.strip().lower(), PRIO[a])
  73             else:
  74                 v, src = '', []
  75                 for p in FIRST[a]:
  76                     hit = [(r, val) for s, r, val in cands if s == p and val != '']
  77                     if hit:
  78                         v = hit[0][1]
  79                         src = [r for _, r, val in cands if val == v]
  80                         break
  81             row[a] = v
  82             if v != '':
  83                 prov.append({'_id': cid, 'attribute': a, 'record_ids': '|'.join(src)})
  84         fused.append(row)
  85     write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), os.path.join(SUB, 'fused.csv'))
  86     write_csv(M[['record_id', 'source', 'cluster_id']], os.path.join(SUB, 'membership.csv'))
  87     write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
  88     print('fused', len(fused))
  89 
  90 if __name__ == '__main__':
  91     main()
<<<END FILE work/src/fusion.py>>>
<<<FILE work/src/inspect_pairs.py (20 lines)>>>
   1 import sys; sys.path.insert(0,'work/src')
   2 import pandas as pd, numpy as np
   3 from common import *
   4 S=pd.read_csv('submission/matching/scored_pairs.csv')
   5 N=load_norm(); R=pd.concat(N.values()).set_index('record_id')
   6 cols=['type','title','authors','publication_year','journal','volume','issue','first_page','last_page']
   7 def show(df,n=8,seed=0):
   8     for _,r in df.sample(min(n,len(df)),random_state=seed).iterrows():
   9         print('--- %.3f'%r.score)
  10         for i in (r.id1,r.id2): print('  ',i, '|'.join(str(R.loc[i][c])[:55] for c in cols))
  11 q=sys.argv[1]; n=int(sys.argv[2]) if len(sys.argv)>2 else 8
  12 if q=='rej':
  13     C=pd.read_csv('submission/correspondences.csv'); k=set(zip(C.id1,C.id2))
  14     d=S[S.decision==1]; d=d[[ (a,b) not in k for a,b in zip(d.id1,d.id2)]]; print(len(d)); show(d,n)
  15 elif q=='single':
  16     M=pd.read_csv('work/cache/membership.csv'); sz=M.groupby('cluster_id').size(); sg=set(M[M.cluster_id.isin(sz[sz==1].index)].record_id)
  17     d=S[S.id1.isin(sg)|S.id2.isin(sg)].sort_values('score').groupby('id1').tail(1); d=d[(d.id1.isin(sg))&(d.id2.isin(sg))]
  18     print(len(d)); print(pd.cut(d.score,[0,.01,.1,.3,.5,1]).value_counts().sort_index()); show(d[d.score>float(sys.argv[3])],n)
  19 else:
  20     lo,hi=map(float,q.split(':')); d=S[(S.score>=lo)&(S.score<hi)]; print(len(d)); show(d,n)
<<<END FILE work/src/inspect_pairs.py>>>
<<<FILE work/src/matching.py (42 lines)>>>
   1 """Stage 4: rule-based additive log-odds matcher over the pair features; scores every candidate pair."""
   2 import os
   3 import numpy as np, pandas as pd
   4 from common import *
   5 
   6 THRESH = 2.5
   7 
   8 def score_pairs(F):
   9     g = lambda c: F[c].values
  10     tr = 0.5 * (g('t_ratio') + np.nan_to_num(g('t_jac')))
  11     T = np.clip((tr - 0.8) * 20, -8, 3.5)
  12     pk = g('t_prefix2')
  13     T = np.where((pk == 1) & (g('t_minlen') >= 20), np.maximum(T, 1.0), T)
  14     T = np.where(pk == 3, 1.0, T)
  15     T = np.where(pk == 2, np.where(g('t_minlen') >= 8, 2.5, 1.5), T)
  16     T = np.where(g('t_exact') == 1, np.where(g('t_minlen') >= 8, 4.0, 2.5), T)
  17     T = np.where(g('t_minlen') == 0, -1.0, T)
  18     A = np.where(np.isnan(g('a_tokcont')), 0.0, (np.nan_to_num(g('a_tokcont')) - 0.5) * 6)
  19     A = A + np.where(g('a_first') == 1, 0.5, 0.0)
  20     def tri(c, p, n):
  21         v = g(c)
  22         return np.where(v == 1, p, np.where(v == 0, -n, 0.0))
  23     B = tri('vnum_eq', 1.0, 2.0) + tri('first_page_eq', 1.5, 1.5) + tri('last_page_eq', 0.5, 0.5) + tri('inum_eq', 0.5, 1.0)
  24     yd = g('yr_absdiff')
  25     Y = np.select([yd == 0, yd == 1, yd == 2], [0.0, -0.5, -1.5], -4.0)
  26     # crossref and dblp both distinguish article / inproceedings
  27     Ty = np.where((g('sp') == 0) & (g('type_eq') == 0), -0.5, 0.0)
  28     # journal version vs proceedings version of the same paper are different entities
  29     Ty = Ty - 4.5 * g('kind_conflict')
  30     return T + A + B + Y + Ty
  31 
  32 def main():
  33     F = pd.read_parquet(os.path.join(CACHE, 'features.parquet'))
  34     s = score_pairs(F)
  35     prob = 1 / (1 + np.exp(-(s - THRESH)))
  36     out = pd.DataFrame({'id1': F.id1, 'id2': F.id2, 'score': np.round(prob, 5),
  37                         'decision': (s >= THRESH).astype(int)})
  38     write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
  39     print('decisions', out.decision.sum())
  40 
  41 if __name__ == '__main__':
  42     main()
<<<END FILE work/src/matching.py>>>
<<<FILE work/src/normalize.py (109 lines)>>>
   1 """Stage 1+2: schema mapping and per-source normalization into target format."""
   2 import os, re, json, html
   3 import pandas as pd
   4 from common import *
   5 
   6 MAP = {
   7     'crossref': {'work_type': 'type', 'title_text': 'title', 'contributor_names': 'authors',
   8                  'issued_year': 'publication_year', 'container_title': 'journal', 'volume_id': 'volume',
   9                  'issue_id': 'issue', 'page_first': 'first_page', 'page_last': 'last_page',
  10                  'reference_total': 'referenced_works_count', 'cited_total': 'cited_by_count'},
  11     'dblp': {'entry_type': 'type', 'publication_title': 'title', 'author_list': 'authors',
  12              'pub_year': 'publication_year', 'venue_name': 'journal', 'volume_no': 'volume',
  13              'issue_no': 'issue', 'page_start': 'first_page', 'page_finish': 'last_page'},
  14     'open_alex': {'work_kind': 'type', 'display_title': 'title', 'authors_list': 'authors',
  15                   'year_published': 'publication_year', 'source_name': 'journal', 'volume_tag': 'volume',
  16                   'issue_tag': 'issue', 'start_page': 'first_page', 'end_page': 'last_page',
  17                   'refs_count': 'referenced_works_count', 'citations_count': 'cited_by_count'},
  18 }
  19 TYPES = {"article", "inproceedings", "incollection", "posted-content", "review", "editorial", "letter",
  20          "preprint", "erratum", "book-chapter", "paratext"}
  21 
  22 TAG = re.compile(r'<[^>]+>')
  23 
  24 def clean_text(v):
  25     if v is None or (isinstance(v, float) and pd.isna(v)):
  26         return ''
  27     v = str(v)
  28     if v.strip() in ('', 'None', 'null', 'nan'):
  29         return ''
  30     if '<' in v:
  31         # tag glued between two word characters -> space, otherwise drop
  32         v = re.sub(r'(?<=\w)<(?!/)[^>]+>(?=\w)', ' ', v)
  33         v = re.sub(r'(?<=\w)</[^>]+>(?=\w)', ' ', v)
  34         v = TAG.sub('', v)
  35     v = html.unescape(v)
  36     v = re.sub(r'\s+', ' ', v).strip()
  37     return v
  38 
  39 def norm_title(v, source):
  40     t = clean_text(v)
  41     if source == 'dblp' and t.endswith('.') and not t.endswith('..'):
  42         t = t[:-1].rstrip()
  43     return t
  44 
  45 def norm_authors(v, source):
  46     if not isinstance(v, list):
  47         return ''
  48     out = []
  49     for a in v:
  50         a = clean_text(a)
  51         if source == 'dblp':
  52             a = re.sub(r'\s+\d{4}$', '', a)
  53         if a:
  54             out.append(a)
  55     return json.dumps(out, ensure_ascii=False) if out else ''
  56 
  57 def norm_code(v):
  58     t = clean_text(v)
  59     if re.fullmatch(r'\d+\.0', t):
  60         t = t[:-2]
  61     return t
  62 
  63 def norm_int(v):
  64     t = clean_text(v)
  65     if not t:
  66         return ''
  67     try:
  68         return str(int(float(t)))
  69     except ValueError:
  70         return ''
  71 
  72 def main():
  73     rows = []
  74     for s in SOURCES:
  75         recs = [json.loads(l) for l in open(os.path.join(DATA, s + '.jsonl'), encoding='utf-8')]
  76         m = MAP[s]
  77         inv = {v: k for k, v in m.items()}
  78         out = []
  79         for r in recs:
  80             o = {'record_id': r['id']}
  81             for a in ATTRS:
  82                 c = inv.get(a)
  83                 v = r.get(c) if c else None
  84                 if a == 'type':
  85                     t = clean_text(v).lower()
  86                     o[a] = t if t in TYPES else ''
  87                 elif a == 'title':
  88                     o[a] = norm_title(v, s)
  89                 elif a == 'authors':
  90                     o[a] = norm_authors(v, s)
  91                 elif a in ('publication_year', 'referenced_works_count', 'cited_by_count'):
  92                     o[a] = norm_int(v)
  93                 elif a == 'journal':
  94                     o[a] = clean_text(v)
  95                 else:
  96                     o[a] = norm_code(v)
  97             out.append(o)
  98         df = pd.DataFrame(out, columns=['record_id'] + ATTRS)
  99         write_csv(df, os.path.join(SUB, 'normalization', s + '.csv'))
 100         for c, a in m.items():
 101             rows.append({'source_dataset': s, 'source_column': c, 'target_dataset': 'papers',
 102                          'target_column': a, 'score': 1.0})
 103         rows.append({'source_dataset': s, 'source_column': 'id', 'target_dataset': 'papers',
 104                      'target_column': 'id', 'score': 1.0})
 105         print(s, len(df))
 106     write_csv(pd.DataFrame(rows), os.path.join(SUB, 'sm_mapping.csv'))
 107 
 108 if __name__ == '__main__':
 109     main()
<<<END FILE work/src/normalize.py>>>
<<<FILE submission/report.md (56 lines)>>>
   1 # Papers integration: method per stage
   2 
   3 Pipeline: `work/rebuild.sh` runs `work/src/{normalize,blocking,featurize,matching,cluster,fusion}.py`, which takes about 6 minutes on a GPU. The output is deterministic: a rebuild in a fresh copy was byte-identical after sorting.
   4 
   5 ## Schema matching (`sm_mapping.csv`)
   6 Rule-based one-to-one mapping from source column to target attribute, using the column descriptions in the metadata files (score 1.0). Unmapped columns: crossref `publisher_name` and `abstract_text`, and open_alex `topic_terms`. dblp has no reference or citation counts.
   7 
   8 ## Normalization (`normalization/*.csv`)
   9 - Strings: HTML/MathML tags are stripped (a tag glued between two word characters becomes a space), entities are unescaped, and whitespace is collapsed. `None`, `null` and empty values become empty cells.
  10 - Titles: the trailing `.` that dblp adds is removed.
  11 - Authors: written as JSON lists, with names trimmed (crossref has leading spaces) and dblp homonym numbers (`Bing Li 0005`) removed.
  12 - Years and counts: integers. Volume, issue and pages are kept as strings, with float artefacts (`1.0` → `1`) removed.
  13 - Type: kept as the source reports it (all values are in the target enum).
  14 
  15 ## Blocking (`blocking/candidates.csv`, 2.65M pairs)
  16 - Title TF-IDF (char 3-grams over folded tokens). For every source pair and both directions, the top 8 cosine neighbours with similarity ≥ 0.25 are kept (computed on the GPU).
  17 - Second block for records with ≤ 3 title tokens (dblp loses titles at inline markup; crossref/ACM sometimes gives only the acronym): same first or last author key (surname + first initial), year within ±1, skipping blocks with more than 600 records.
  18 
  19 ## Matching (`matching/scored_pairs.csv`)
  20 A hand-built additive log-odds score; the decision is `score_raw ≥ 2.5`, and the reported score is `sigmoid(raw − 2.5)`.
  21 - **Title:** blend of char ratio and word Jaccard, scaled to [−8, 3.5].
  22   - Exact folded key: +4.
  23   - Shorter title is a prefix of the longer, ending at a separator (main title vs. title with subtitle): +2.5.
  24   - Shorter dblp title truncated elsewhere: +1.
  25   - Empty title: −1.
  26   - Leading `RETRACTED` and similar markers are ignored.
  27 - **Authors:** containment of name tokens, (c − 0.5)·6, plus 0.5 if the first author agrees.
  28 - **Bibliographic fields:** agreement or conflict on volume number, issue number, first and last page.
  29 - **Year:** difference penalty (0 / −0.5 / −1.5 / −4). OpenAlex years are often off by 1–2.
  30 - **Venue kind:** conflict penalty −4.5 when one record is a proceedings paper and the other a journal paper. dblp/crossref types and venue-name regexes are used, with exceptions for journals named "Proceedings of the ACM on…", PNAS, PVLDB and similar. This keeps conference and journal versions of the same paper as separate entities, as the brief requires.
  31 
  32 I first tried a LightGBM model trained on self-generated weak labels. It only reproduced the labeling rules: same-title-with-subtitle pairs scored 0. I dropped it in favour of the transparent score, which I tuned by reading samples in each score band, among rejected edges, and among the best candidates of singletons.
  33 
  34 ## Clustering (`correspondences.csv`, `membership.csv`)
  35 Accepted pairs are processed globally in descending score order and merged with union-find. A merge is refused if it would put two records from the same source into one cluster, so the result is one-to-one per source pair. Accepted edges: 156,240.
  36 
  37 Clusters: 76,130 in total.
  38 - 50,342 contain all three sources.
  39 - 5,073 are dblp+open_alex and 172 are other pairs.
  40 - 20,543 are singletons. Most of these are crossref records that have no counterpart.
  41 
  42 ## Fusion (`fused.csv`, `fusion/provenance.csv`)
  43 - **type, year, volume, issue, pages:** majority vote over non-empty values, ties broken by source priority.
  44   - type: dblp > crossref > open_alex.
  45   - year: crossref > dblp > open_alex.
  46   - volume, issue, pages: crossref > open_alex > dblp.
  47 - **title:** majority over the folded key, ties broken crossref > open_alex > dblp. dblp comes last because it truncates titles.
  48 - **authors:** the medoid list, i.e. the list with the highest name-key agreement with the other lists. Ties go to dblp, which has the cleanest full names.
  49 - **journal:** first non-empty of crossref > open_alex > dblp, because dblp uses abbreviations.
  50 - **referenced_works_count, cited_by_count:** open_alex first, then crossref. The target attribute names are OpenAlex's, and the two sources disagree in about 89% of reference counts.
  51 
  52 ## Known weaknesses
  53 - No ground truth was available. Thresholds and weights are hand-tuned on inspected samples only, and I did not measure precision or recall.
  54 - Records whose dblp title is empty are matched on authors and bibliographic fields alone.
  55 - When the crossref and OpenAlex titles lack the subtitle, the vote prefers the short title.
  56 - Which source each fused attribute should come from (counts, type) is a guess.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (35 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 crossref,work_type,papers,type,1.0
   3 crossref,title_text,papers,title,1.0
   4 crossref,contributor_names,papers,authors,1.0
   5 crossref,issued_year,papers,publication_year,1.0
   6 crossref,container_title,papers,journal,1.0
   7 crossref,volume_id,papers,volume,1.0
   8 crossref,issue_id,papers,issue,1.0
   9 crossref,page_first,papers,first_page,1.0
  10 crossref,page_last,papers,last_page,1.0
  11 crossref,reference_total,papers,referenced_works_count,1.0
  12 crossref,cited_total,papers,cited_by_count,1.0
  13 crossref,id,papers,id,1.0
  14 dblp,entry_type,papers,type,1.0
  15 dblp,publication_title,papers,title,1.0
  16 dblp,author_list,papers,authors,1.0
  17 dblp,pub_year,papers,publication_year,1.0
  18 dblp,venue_name,papers,journal,1.0
  19 dblp,volume_no,papers,volume,1.0
  20 dblp,issue_no,papers,issue,1.0
  21 dblp,page_start,papers,first_page,1.0
  22 dblp,page_finish,papers,last_page,1.0
  23 dblp,id,papers,id,1.0
  24 open_alex,work_kind,papers,type,1.0
  25 open_alex,display_title,papers,title,1.0
  26 open_alex,authors_list,papers,authors,1.0
  27 open_alex,year_published,papers,publication_year,1.0
  28 open_alex,source_name,papers,journal,1.0
  29 open_alex,volume_tag,papers,volume,1.0
  30 open_alex,issue_tag,papers,issue,1.0
  31 open_alex,start_page,papers,first_page,1.0
  32 open_alex,end_page,papers,last_page,1.0
  33 open_alex,refs_count,papers,referenced_works_count,1.0
  34 open_alex,citations_count,papers,cited_by_count,1.0
  35 open_alex,id,papers,id,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 74,481,941 bytes; CSV, 2,651,396 data rows; header: id1,id2
submission/correspondences.csv: 5,566,849 bytes; CSV, 156,240 data rows; header: id1,id2,score
submission/fused.csv: 18,118,533 bytes; CSV, 76,130 data rows; header: _id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/fusion/provenance.csv: 40,405,062 bytes; CSV, 737,197 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 91,329,281 bytes; CSV, 2,651,396 data rows; header: id1,id2,score,decision
submission/membership.csv: 7,045,051 bytes; the same bytes as work/cache/membership.csv (shown once)
submission/normalization/crossref.csv: 14,222,881 bytes; CSV, 60,749 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/dblp.csv: 13,243,862 bytes; CSV, 60,591 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/open_alex.csv: 14,317,891 bytes; CSV, 60,719 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/cache/features.parquet: 61,542,135 bytes; binary (.parquet), not opened
work/cache/membership.csv: 7,045,051 bytes; CSV, 182,059 data rows; header: record_id,source,cluster_id