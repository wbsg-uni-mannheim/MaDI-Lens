The files of workspace/work/ and workspace/submission/ as the run left them (38 files; pylibs/, bin/ and __pycache__/ left out). 18 files follow in full, each line with its number; then one line of facts per other file (20).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from task inputs + saved artifacts in work/cache
   3 # (cached embeddings emb.npy/emb_texts.json, matcher coefficients matcher_lr.json/matcher_lr2.json).
   4 # No network, no training.
   5 set -euo pipefail
   6 cd "$(dirname "$0")/pipeline"
   7 PY=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   8 mkdir -p ../../submission
   9 $PY normalize.py     # sm_mapping.csv, normalization/*.csv
  10 $PY block.py         # blocking/candidates.csv
  11 $PY features.py >/dev/null
  12 $PY match.py         # matching/scored_pairs.csv
  13 $PY fuse.py          # correspondences.csv, membership.csv, fused.csv, fusion/provenance.csv
<<<END FILE work/rebuild.sh>>>
<<<FILE work/embed_cache.py (18 lines)>>>
   1 # One-off: cache embeddings (network). Not called by rebuild.sh.
   2 import pandas as pd, numpy as np, json, openai
   3 T='task/input/data/'
   4 c=openai.OpenAI()
   5 d=pd.read_csv(T+'dbpedia.csv',dtype=str);f=pd.read_csv(T+'forbes.csv',dtype=str);fc=pd.read_csv(T+'fullcontact.csv',dtype=str)
   6 g=pd.read_csv('task/input/schemamatching/GICS_Industry_Taxonomy.csv',dtype=str)
   7 texts=set(d.org_name)|set(f.company)|set(fc.Attribute_2)
   8 texts|=set(d.sector.dropna())|set(f.business_segment.dropna())
   9 ind=g.groupby('Industry Name')['Sub-Industry Name'].apply(lambda s:', '.join(s)).to_dict()
  10 gtexts=[f'{k}: {v}' for k,v in ind.items()]
  11 texts|=set(gtexts)|set(ind)
  12 texts=sorted(texts)
  13 E=[]
  14 for i in range(0,len(texts),500):
  15     r=c.embeddings.create(model='text-embedding-3-large',input=texts[i:i+500]); E+= [x.embedding for x in r.data]
  16 np.save('work/cache/emb.npy',np.array(E,dtype=np.float32))
  17 json.dump(texts,open('work/cache/emb_texts.json','w'))
  18 print(len(texts))
<<<END FILE work/embed_cache.py>>>
<<<FILE work/pipeline/block.py (50 lines)>>>
   1 """Stage 2: blocking. Union of (a) name-embedding kNN and (b) char-3gram TF-IDF kNN, per source pair."""
   2 import os, itertools
   3 import numpy as np, pandas as pd
   4 from sklearn.feature_extraction.text import TfidfVectorizer
   5 from common import *
   6 
   7 K = 10
   8 
   9 
  10 def topk_pairs(A, B, k):
  11     """indices (i,j) of the k most similar B rows for every A row and vice versa."""
  12     S = A @ B.T
  13     if hasattr(S, 'toarray'):
  14         S = S.toarray()
  15     out = set()
  16     ka, kb = min(k, S.shape[1]), min(k, S.shape[0])
  17     for i, js in enumerate(np.argpartition(-S, ka - 1, axis=1)[:, :ka]):
  18         out.update((i, int(j)) for j in js)
  19     for j, is_ in enumerate(np.argpartition(-S.T, kb - 1, axis=1)[:, :kb]):
  20         out.update((int(i), j) for i in is_)
  21     return out
  22 
  23 
  24 def main():
  25     N = {s: pd.read_pickle(os.path.join(CACHE, f'norm_{s}.pkl')) for s in SOURCES}
  26     R = {s: load(s) for s in SOURCES}
  27     rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
  28     keys = {s: N[s].name.map(key).replace('', 'x') for s in SOURCES}
  29     tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True).fit(pd.concat(keys.values()))
  30     T = {s: tf.transform(keys[s]) for s in SOURCES}
  31     E = {s: emb(list(R[s][rawname[s]])) for s in SOURCES}
  32     rows = []
  33     for a, b in itertools.combinations(SOURCES, 2):
  34         pairs = topk_pairs(E[a], E[b], K) | topk_pairs(T[a], T[b], K)
  35         # exact key matches (catches large equal-key groups)
  36         kb = {}
  37         for j, k in enumerate(keys[b]):
  38             kb.setdefault(k, []).append(j)
  39         for i, k in enumerate(keys[a]):
  40             pairs.update((i, j) for j in kb.get(k, []))
  41         ida, idb = N[a].record_id.values, N[b].record_id.values
  42         rows += [(ida[i], idb[j]) for i, j in pairs]
  43         print(a, b, len(pairs))
  44     df = pd.DataFrame(rows, columns=['id1', 'id2']).drop_duplicates()
  45     write_csv(df, os.path.join(SUB, 'blocking', 'candidates.csv'))
  46     print('total', len(df))
  47 
  48 
  49 if __name__ == '__main__':
  50     main()
<<<END FILE work/pipeline/block.py>>>
<<<FILE work/pipeline/common.py (77 lines)>>>
   1 import os, re, json, ast, unicodedata
   2 import numpy as np, pandas as pd
   3 
   4 ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
   5 DATA = os.path.join(ROOT, 'task/input/data')
   6 SM = os.path.join(ROOT, 'task/input/schemamatching')
   7 SUB = os.path.join(ROOT, 'submission')
   8 CACHE = os.path.join(ROOT, 'work/cache')
   9 ATTRS = ['name', 'founded', 'country', 'city', 'industry', 'assets', 'revenue', 'keypeople']
  10 SOURCES = ['dbpedia', 'forbes', 'fullcontact']
  11 IDCOL = {'dbpedia': 'entity_uri', 'forbes': 'forbes_url', 'fullcontact': 'Attribute_1'}
  12 
  13 
  14 def load(src):
  15     return pd.read_csv(os.path.join(DATA, src + '.csv'), dtype=str, keep_default_na=False)
  16 
  17 
  18 def write_csv(df, path):
  19     os.makedirs(os.path.dirname(path), exist_ok=True)
  20     df.to_csv(path + '.tmp', index=False)
  21     os.replace(path + '.tmp', path)
  22 
  23 
  24 def ascii_fold(s):
  25     return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()
  26 
  27 
  28 _emb = None
  29 def emb(texts):
  30     """Cached text-embedding-3-large vectors (L2 normalized)."""
  31     global _emb
  32     if _emb is None:
  33         E = np.load(os.path.join(CACHE, 'emb.npy'))
  34         E /= np.linalg.norm(E, axis=1, keepdims=True)
  35         T = json.load(open(os.path.join(CACHE, 'emb_texts.json')))
  36         _emb = (E, {t: i for i, t in enumerate(T)})
  37     E, ix = _emb
  38     return E[[ix[t] for t in texts]]
  39 
  40 
  41 LEGAL = r'(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|llc|l l c|lp|llp|sa|s a|ag|nv|n v|se|spa|s p a|ab|asa|as|a s|oyj|oy|bhd|berhad|gmbh|sarl|sas|bv|kk|k k|tbk|pt|pjsc|ojsc|jsc|oao|pao|sab de cv|sab|de cv|cv|nl|pty|holdings?|group)'
  42 
  43 
  44 def strip_legal(name):
  45     """Remove trailing legal-form suffixes (and '(DEL)' style tags) from a company name."""
  46     s = name.strip()
  47     s = re.sub(r'\s*\((?:DEL|DE|The)\)\s*$', '', s, flags=re.I)
  48     for _ in range(3):
  49         s2 = re.sub(r'[,\s]+(Inc|Incorporated|Corp|Corporation|Co|Cos|Company|Ltd|Limited|Plc|PLC|LLC|L\.L\.C|LP|LLP|S\.?A|AG|N\.?V|SE|S\.?p\.?A|AB|ASA|Oyj|Bhd|Berhad|GmbH|SARL|SAS|B\.?V|K\.?K|Tbk|PJSC|OJSC|JSC|SAB de CV|S\.A\.B\. de C\.V|Pty)\.?$', '', s, flags=re.I)
  50         s2 = re.sub(r'[,\s]+(&|and)\s*$', '', s2)
  51         if s2 == s or not s2:
  52             break
  53         s = s2
  54     return s.strip(' ,')
  55 
  56 
  57 def key(name):
  58     """Aggressive matching key: ascii, lowercase, no punctuation, no legal forms."""
  59     s = ascii_fold(name).lower().replace('&', ' and ')
  60     s = re.sub(r'\([^)]*\)', ' ', s)
  61     s = re.sub(r"[`'’]", '', s)
  62     s = re.sub(r'[^a-z0-9]+', ' ', s)
  63     s = re.sub(r'\b' + LEGAL + r'\b', ' ', s)
  64     s = re.sub(r'\bthe\b', ' ', s)
  65     return ' '.join(s.split())
  66 
  67 
  68 def parse_list(v):
  69     v = (v or '').strip()
  70     if not v:
  71         return []
  72     if v.startswith('['):
  73         try:
  74             return [str(x).strip() for x in ast.literal_eval(v) if str(x).strip()]
  75         except Exception:
  76             pass
  77     return [v]
<<<END FILE work/pipeline/common.py>>>
<<<FILE work/pipeline/features.py (125 lines)>>>
   1 """Pair features for matching."""
   2 import os, math
   3 import numpy as np, pandas as pd
   4 from rapidfuzz import fuzz
   5 from rapidfuzz.distance import JaroWinkler
   6 from sklearn.feature_extraction.text import TfidfVectorizer
   7 from common import *
   8 
   9 GEO = set('''europe asia america americas africa australia india china japan uk usa us canada france germany italy spain brazil mexico
  10 russia korea taiwan singapore malaysia thailand indonesia philippines vietnam turkey poland netherlands belgium sweden norway denmark
  11 finland switzerland austria ireland israel argentina chile colombia peru egypt nigeria kenya south north east west international
  12 global worldwide asean pacific emea middle srbija serbia hungary czech romania bulgaria greece portugal ukraine scotland wales england
  13 london ontario quebec texas california new york zealand hong kong dubai uae saudi arabia qatar kuwait pakistan bangladesh sri lanka
  14 latin nordic iberia benelux deutschland espana italia nederland polska alabama'''.split()) - {'international', 'global', 'worldwide', 'new'}
  15 # descriptive words: a name differing from another only by these is still plausibly the same company
  16 GENERIC = set('''international global worldwide industries industry industrial systems system technologies technology tech services
  17 service solutions corporation company companies group holding holdings enterprises enterprise and of the de da do des la le
  18 cos co brands brand products manufacturing worldwide intl partners inc financial bancorp bancshares'''.split())
  19 
  20 
  21 def tok_weights(keys):
  22     dfc = {}
  23     for k in keys:
  24         for t in set(k.split()):
  25             dfc[t] = dfc.get(t, 0) + 1
  26     n = len(keys)
  27     return {t: math.log(n / c) * (0.25 if t in GENERIC else 1.0) + 0.05 for t, c in dfc.items()}
  28 
  29 
  30 def align(ka, kb, W):
  31     """fuzzy token alignment; returns matched weight, weight a, weight b."""
  32     ta, tb = ka.split(), kb.split()
  33     wa = sum(W.get(t, 1) for t in ta); wb = sum(W.get(t, 1) for t in tb)
  34     used = set(); m = 0.0
  35     for t in ta:
  36         best, bj = 0, None
  37         for j, u in enumerate(tb):
  38             if j in used:
  39                 continue
  40             s = 1.0 if t == u else (JaroWinkler.similarity(t, u) if min(len(t), len(u)) >= 4 else 0)
  41             if s > best:
  42                 best, bj = s, j
  43         if best >= 0.9:
  44             used.add(bj); m += min(W.get(t, 1), W.get(tb[bj], 1))
  45     return m, wa, wb
  46 
  47 
  48 def acronym(ka, kb):
  49     """does the single-token name equal the initials of the other name (with or without stop words)?"""
  50     for x, y in ((ka, kb), (kb, ka)):
  51         if len(x.split()) == 1 and 2 <= len(x) <= 6 and len(y.split()) >= 2:
  52             ys = y.split()
  53             if x == ''.join(t[0] for t in ys) or x == ''.join(t[0] for t in ys if t not in ('and', 'of', 'the', 'de')):
  54                 return 1.0
  55     return 0.0
  56 
  57 
  58 def build(cands, N, R):
  59     rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
  60     src_of, row_of = {}, {}
  61     for s in SOURCES:
  62         for i, rid in enumerate(N[s].record_id):
  63             src_of[rid] = s; row_of[rid] = i
  64     keys = {s: N[s].name.map(key) for s in SOURCES}
  65     allkeys = pd.concat(keys.values())
  66     W = tok_weights(list(allkeys))
  67     E = {s: emb(list(R[s][rawname[s]])) for s in SOURCES}
  68     tf = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True).fit(allkeys.replace('', 'x'))
  69     T = {s: tf.transform(keys[s].replace('', 'x')) for s in SOURCES}
  70     out = []
  71     cands = cands.assign(sa=cands.id1.map(src_of), sb=cands.id2.map(src_of),
  72                          i=cands.id1.map(row_of), j=cands.id2.map(row_of))
  73     for (a, b), G in cands.groupby(['sa', 'sb'], sort=False):
  74         I, J = G.i.values, G.j.values
  75         g = pd.DataFrame({'id1': G.id1.values, 'id2': G.id2.values, 'sa': a, 'sb': b})
  76         g['emb'] = (E[a][I] * E[b][J]).sum(1)
  77         g['tfidf'] = np.asarray(T[a][I].multiply(T[b][J]).sum(1)).ravel()
  78         na, nb = N[a].iloc[I].reset_index(drop=True), N[b].iloc[J].reset_index(drop=True)
  79         ka, kb = keys[a].values[I], keys[b].values[J]
  80         rows = []
  81         for x, y in zip(ka, kb):
  82             m, wa, wb = align(x, y, W)
  83             xs, ys = x.replace(' ', ''), y.replace(' ', '')
  84             rows.append((float(x == y and x != ''), float(xs == ys and xs != ''),
  85                          JaroWinkler.similarity(x, y), fuzz.ratio(xs, ys) / 100,
  86                          m / max(min(wa, wb), 1e-9), m / max(wa, wb, 1e-9), acronym(x, y),
  87                          float(bool(xs) and bool(ys) and (xs.startswith(ys) or ys.startswith(xs))),
  88                          float(any(t in GEO for t in set(x.split()) ^ set(y.split())))))
  89         g[['key_eq', 'nospace_eq', 'jw', 'ratio', 'cov_small', 'cov_large', 'acro', 'prefix', 'extra_geo']] = rows
  90         res = []
  91         for x, y in zip(ka, kb):
  92             sx, sy = set(x.split()), set(y.split())
  93             rx = [t for t in sx - sy if t not in GENERIC and not any(JaroWinkler.similarity(t, u) >= 0.9 for u in sy)]
  94             ry = [t for t in sy - sx if t not in GENERIC and not any(JaroWinkler.similarity(t, u) >= 0.9 for u in sx)]
  95             res.append((max(len(rx), len(ry)), float(bool(rx) and bool(ry)), float(len(rx) + len(ry) == 0)))
  96         g[['res_n', 'res_both', 'res_none']] = res
  97         fin = []
  98         for att in ('revenue', 'assets'):
  99             va = pd.to_numeric(na[att], errors='coerce').values; vb = pd.to_numeric(nb[att], errors='coerce').values
 100             with np.errstate(all='ignore'):
 101                 lr = np.abs(np.log(va / vb))
 102             fin.append(np.where(np.isnan(lr), 0.0, np.where(lr < 0.3, 1.0, np.where(lr > 1.2, -1.0, 0.0))))
 103         g['fin'] = np.clip(fin[0] + fin[1], -1, 1)
 104         ca, cb = na.country.values, nb.country.values
 105         hk = lambda c: 'China' if c in ('Hong Kong SAR China', 'Macao SAR China') else c
 106         g['country'] = [0.0 if not (x and y) else (1.0 if x == y else (0.0 if hk(x) == hk(y) else -1.0)) for x, y in zip(ca, cb)]
 107         g['year'] = [0.0 if not (x and y) else (1.0 if abs(int(x[:4]) - int(y[:4])) <= 1 else -1.0)
 108                      for x, y in zip(na.founded.values, nb.founded.values)]
 109         cia, cib = na.city.map(key).values, nb.city.map(key).values
 110         g['city'] = [0.0 if not (x and y) else (1.0 if x == y or x in y or y in x else -1.0) for x, y in zip(cia, cib)]
 111         out.append(g)
 112     return pd.concat(out, ignore_index=True)
 113 
 114 
 115 def main():
 116     N = {s: pd.read_pickle(os.path.join(CACHE, f'norm_{s}.pkl')) for s in SOURCES}
 117     R = {s: load(s) for s in SOURCES}
 118     cands = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
 119     F = build(cands, N, R)
 120     F.to_pickle(os.path.join(CACHE, 'features.pkl'))
 121     print(F.describe().T)
 122 
 123 
 124 if __name__ == '__main__':
 125     main()
<<<END FILE work/pipeline/features.py>>>
<<<FILE work/pipeline/fuse.py (70 lines)>>>
   1 """Stage 4: clustering of accepted 1:1 edges (max one record per source per cluster) and attribute fusion."""
   2 import os, json
   3 import numpy as np, pandas as pd
   4 from common import *
   5 
   6 # source priority per attribute (first non-empty wins; agreeing members are recorded in provenance)
   7 PRIORITY = {
   8     'name': ['forbes', 'dbpedia', 'fullcontact'],
   9     'founded': ['dbpedia', 'fullcontact'],
  10     'country': ['forbes', 'dbpedia', 'fullcontact'],
  11     'city': ['dbpedia', 'fullcontact'],
  12     'industry': ['forbes', 'dbpedia'],
  13     'assets': ['forbes', 'dbpedia'],
  14     'revenue': ['forbes', 'dbpedia'],
  15     'keypeople': ['dbpedia', 'fullcontact'],
  16 }
  17 
  18 
  19 def cluster(M, recs):
  20     parent = {r: r for r in recs}
  21     srcs = {r: {s} for r, s in recs.items()}
  22 
  23     def find(x):
  24         while parent[x] != x:
  25             parent[x] = parent[parent[x]]
  26             x = parent[x]
  27         return x
  28     accepted = []
  29     for r in M.sort_values('score', ascending=False).itertuples():
  30         a, b = find(r.id1), find(r.id2)
  31         if a == b:
  32             accepted.append(r.Index); continue
  33         if srcs[a] & srcs[b]:
  34             continue  # would put two records of one source into one entity
  35         parent[b] = a; srcs[a] |= srcs[b]; accepted.append(r.Index)
  36     return {r: find(r) for r in recs}, M.loc[accepted]
  37 
  38 
  39 def main():
  40     N = {s: pd.read_pickle(os.path.join(CACHE, f'norm_{s}.pkl')) for s in SOURCES}
  41     M = pd.read_pickle(os.path.join(CACHE, 'matches_1to1.pkl'))
  42     recs = {rid: s for s in SOURCES for rid in N[s].record_id}
  43     root, acc = cluster(M, recs)
  44     write_csv(acc[['id1', 'id2', 'score']].round(6), os.path.join(SUB, 'correspondences.csv'))
  45     # stable cluster ids
  46     roots = sorted(set(root.values()), key=lambda r: (SOURCES.index(recs[r]), r))
  47     cid = {r: f'c{i:06d}' for i, r in enumerate(roots)}
  48     mem = pd.DataFrame({'record_id': list(root), 'source': [recs[r] for r in root], 'cluster_id': [cid[root[r]] for r in root]})
  49     write_csv(mem, os.path.join(SUB, 'membership.csv'))
  50     rows = {rid: (s, row) for s in SOURCES for rid, row in zip(N[s].record_id, N[s].to_dict('records'))}
  51     fused, prov = [], []
  52     for c, G in mem.groupby('cluster_id'):
  53         bysrc = {s: rows[r][1] for r, s in zip(G.record_id, G.source)}
  54         out = {'_id': c, 'id': c}
  55         for att in ATTRS:
  56             val = ''
  57             for s in PRIORITY[att]:
  58                 if s in bysrc and bysrc[s][att]:
  59                     val = bysrc[s][att]; break
  60             out[att] = val
  61             if val:
  62                 prov.append((c, att, '|'.join(bysrc[s]['record_id'] for s in bysrc if bysrc[s][att] == val)))
  63         fused.append(out)
  64     write_csv(pd.DataFrame(fused)[['_id', 'id'] + ATTRS], os.path.join(SUB, 'fused.csv'))
  65     write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
  66     print('clusters', len(fused), 'sizes', mem.groupby('cluster_id').size().value_counts().to_dict(), 'edges', len(acc))
  67 
  68 
  69 if __name__ == '__main__':
  70     main()
<<<END FILE work/pipeline/fuse.py>>>
<<<FILE work/pipeline/match.py (121 lines)>>>
   1 """Stage 3: pair scoring (hand-weighted logistic model over similarity features), 1:1 assignment."""
   2 import os, re, json
   3 import numpy as np, pandas as pd
   4 from common import *
   5 from features import GEO
   6 
   7 THRESH = 0.4
   8 GEO_PAREN = re.compile(r'\(([^)]*)\)')
   9 
  10 
  11 def paren_geo(name):
  12     for p in GEO_PAREN.findall(name):
  13         toks = set(re.sub(r'[^a-z ]', ' ', ascii_fold(p).lower()).split())
  14         if toks & GEO:
  15             return True
  16         from normalize import norm_country
  17         if norm_country(p):
  18             return True
  19     return False
  20 
  21 
  22 def design(F, R):
  23     rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
  24     pg = {}
  25     for s in SOURCES:
  26         for rid, n in zip(R[s][IDCOL[s]], R[s][rawname[s]]):
  27             pg[rid] = paren_geo(n)
  28     name_eq = np.maximum(F.key_eq, F.nospace_eq)
  29     has_fc = (F.sb == 'fullcontact').astype(float)
  30     X = pd.DataFrame({
  31         'emb': F.emb, 'tfidf': F.tfidf, 'name_eq': name_eq, 'jw': F.jw, 'ratio': F.ratio,
  32         'cov_small': np.maximum(F.cov_small, name_eq), 'cov_large': np.maximum(F.cov_large, name_eq),
  33         'acro': F.acro, 'prefix': F.prefix, 'extra_geo': F.extra_geo,
  34         'country_pos': (F.country > 0).astype(float), 'country_neg': (F.country < 0).astype(float),
  35         'country_neg_fc': ((F.country < 0) & (has_fc > 0)).astype(float),
  36         'year_pos': (F.year > 0).astype(float), 'year_neg': (F.year < 0).astype(float), 'city': F.city,
  37         'res_n': np.minimum(F.res_n, 3), 'res_both': F.res_both, 'res_none': F.res_none, 'fin': F.fin,
  38         'pgeo': (F.id1.map(pg) | F.id2.map(pg)).astype(float), 'has_fc': has_fc,
  39         'df': ((F.sa == 'dbpedia') & (F.sb == 'forbes')).astype(float)}, index=F.index)
  40     return X
  41 
  42 
  43 def _lr(X, m):
  44     z = m['intercept'] + sum(X[c] * w for c, w in m['coef'].items())
  45     return 1 / (1 + np.exp(-z))
  46 
  47 
  48 def context(F, s1):
  49     """stage-2 design: stage-1 logit plus rank context within each source pair."""
  50     G = F[['id1', 'id2', 'sa', 'sb']].copy()
  51     G['s1'] = s1
  52     best1 = G.groupby('id1').s1.transform('max'); best2 = G.groupby('id2').s1.transform('max')
  53     def second(col):
  54         r = G.groupby(col).s1.rank(ascending=False, method='first')
  55         sec = G.s1.where(r == 2).groupby(G[col]).transform('max')
  56         return sec.fillna(0)
  57     sec1, sec2 = second('id1'), second('id2')
  58     oth1 = np.where(G.s1 >= best1, sec1, best1)  # best competing score on id1's side
  59     oth2 = np.where(G.s1 >= best2, sec2, best2)
  60     lg = np.log(np.clip(s1, 1e-6, 1 - 1e-6) / (1 - np.clip(s1, 1e-6, 1 - 1e-6)))
  61     mutual = ((G.s1 >= best1) & (G.s1 >= best2)).astype(float)
  62     gap = G.s1 - np.maximum(oth1, oth2)
  63     fc = ((F.sa == 'forbes') & (F.sb == 'fullcontact')).astype(float)
  64     return pd.DataFrame({'logit1': lg, 'mutual': mutual, 'gap': gap, 'fc_mutual': fc * mutual,
  65                          'fc_gap': fc * gap, 'fc_logit1': fc * lg}, index=F.index)
  66 
  67 
  68 def score(F, R, stage=2):
  69     m = json.load(open(os.path.join(CACHE, 'matcher_lr.json')))
  70     s1 = _lr(design(F, R), m)
  71     if stage == 1:
  72         return s1
  73     m2 = json.load(open(os.path.join(CACHE, 'matcher_lr2.json')))
  74     return _lr(context(F, s1), m2)
  75 
  76 
  77 def score_hand(F, R):
  78     rawname = {'dbpedia': 'org_name', 'forbes': 'company', 'fullcontact': 'Attribute_2'}
  79     pg = {}
  80     for s in SOURCES:
  81         for rid, n in zip(R[s][IDCOL[s]], R[s][rawname[s]]):
  82             pg[rid] = paren_geo(n)
  83     pgeo = (F.id1.map(pg) | F.id2.map(pg)).astype(float)
  84     has_fc = (F.sb == 'fullcontact').astype(float)
  85     name_eq = np.maximum(F.key_eq, F.nospace_eq)
  86     cs, cl = np.maximum(F.cov_small, name_eq), np.maximum(F.cov_large, name_eq)
  87     z = (-7.5 + 3.0 * cs + 5.0 * cl + 1.5 * name_eq + 4.0 * F.acro + 3.0 * (F.emb - 0.5) + 1.0 * F.ratio
  88          + np.where(F.country > 0, 1.0, np.where(F.country < 0, -2.5 + 1.5 * has_fc, 0.0))
  89          + 1.2 * F.year + 0.6 * F.city
  90          - 1.5 * F.extra_geo - 3.0 * pgeo)
  91     return 1 / (1 + np.exp(-z))
  92 
  93 
  94 def one_to_one(P):
  95     """greedy max-score 1:1 within each source pair."""
  96     keep = []
  97     for (a, b), G in P.groupby(['sa', 'sb']):
  98         used1, used2 = set(), set()
  99         for r in G.sort_values('score', ascending=False).itertuples():
 100             if r.id1 in used1 or r.id2 in used2:
 101                 continue
 102             used1.add(r.id1); used2.add(r.id2); keep.append(r.Index)
 103     return P.loc[keep]
 104 
 105 
 106 def main():
 107     F = pd.read_pickle(os.path.join(CACHE, 'features.pkl'))
 108     R = {s: load(s) for s in SOURCES}
 109     F['score'] = score(F, R)
 110     F['decision'] = (F.score >= THRESH).astype(int)
 111     F.to_pickle(os.path.join(CACHE, 'scored.pkl'))
 112     out = F[['id1', 'id2', 'score', 'decision']].copy()
 113     out['score'] = out.score.round(6)
 114     write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
 115     M = one_to_one(F[F.decision == 1])
 116     M.to_pickle(os.path.join(CACHE, 'matches_1to1.pkl'))
 117     print(F.groupby(['sa', 'sb']).decision.sum().to_dict(), M.groupby(['sa', 'sb']).size().to_dict())
 118 
 119 
 120 if __name__ == '__main__':
 121     main()
<<<END FILE work/pipeline/match.py>>>
<<<FILE work/pipeline/normalize.py (229 lines)>>>
   1 """Stage 1: schema mapping + value normalization into the target format."""
   2 import re, json, os
   3 import numpy as np, pandas as pd
   4 from common import *
   5 
   6 SM_ROWS = [
   7     ('dbpedia', 'org_name', 'name'), ('dbpedia', 'established', 'founded'), ('dbpedia', 'nation', 'country'),
   8     ('dbpedia', 'headquarters', 'city'), ('dbpedia', 'sector', 'industry'), ('dbpedia', 'keypeople_name', 'keypeople'),
   9     ('dbpedia', 'total_assets_val', 'assets'), ('dbpedia', 'annual_income', 'revenue'),
  10     ('forbes', 'company', 'name'), ('forbes', 'region', 'country'), ('forbes', 'business_segment', 'industry'),
  11     ('forbes', 'asset_value', 'assets'), ('forbes', 'sales_figure', 'revenue'),
  12     ('fullcontact', 'Attribute_2', 'name'), ('fullcontact', 'Attribute_3', 'country'), ('fullcontact', 'Attribute_4', 'city'),
  13     ('fullcontact', 'Attribute_5', 'keypeople'), ('fullcontact', 'Attribute_6', 'founded'),
  14 ]
  15 # id columns map to the target 'id'
  16 SM_ROWS += [(s, c, 'id') for s, c in IDCOL.items()]
  17 
  18 # ---------------- country ----------------
  19 cldr = pd.read_csv(os.path.join(SM, 'CLDR_Country_Taxonomy.csv'), dtype=str, keep_default_na=False)
  20 COUNTRY = {}
  21 for _, r in cldr.iterrows():
  22     for c in ['Country Name', 'Country Short Name', 'Country Variant Name']:
  23         if r[c]:
  24             COUNTRY[ascii_fold(r[c]).lower()] = r['Country Name']
  25 COUNTRY_EXTRA = {
  26     'england': 'United Kingdom', 'scotland': 'United Kingdom', 'wales': 'United Kingdom', 'northern ireland': 'United Kingdom',
  27     'kingdom of england': 'United Kingdom', 'british empire': 'United Kingdom', 'peerage of the united kingdom': 'United Kingdom',
  28     'united kingdom of great britain and northern ireland': 'United Kingdom', 'great britain': 'United Kingdom',
  29     'united states of america': 'United States', 'banking in the united states': 'United States', 'usa': 'United States',
  30     'korea (republic of)': 'South Korea', 'korea, south': 'South Korea', 'korea, north': 'North Korea', 'republic of korea': 'South Korea',
  31     'taiwan, province of china[a]': 'Taiwan', 'taiwan, province of china': 'Taiwan', 'republic of china (191249)': 'Taiwan',
  32     'guanxi, hsinchu': 'Taiwan', 'mailiao, yunlin': 'Taiwan', 'canton road': 'Hong Kong SAR China',
  33     'russian federation': 'Russia', 'soviet union': 'Russia', 'venezuela (bolivarian republic of)': 'Venezuela',
  34     'czech republic': 'Czechia', 'republic of ireland': 'Ireland', 'republic of macedonia': 'North Macedonia',
  35     'republic of the congo': 'Congo - Brazzaville', 'democratic republic of the congo': 'Congo - Kinshasa',
  36     'georgia (country)': 'Georgia', 'the bahamas': 'Bahamas', 'burma': 'Myanmar (Burma)',
  37     'west germany': 'Germany', 'german empire': 'Germany', 'wurttemberg': 'Germany', 'empire of japan': 'Japan',
  38     'kingdom of portugal': 'Portugal', 'portuguese empire': 'Portugal', 'dutch republic': 'Netherlands',
  39     'grand duchy of finland': 'Finland', 'upper canada': 'Canada', 'republika srpska': 'Bosnia & Herzegovina',
  40     'bosnia and herzegovina': 'Bosnia & Herzegovina', 'socialist federal republic of yugoslavia': 'Serbia',
  41     'british raj': 'India', 'spanish protectorate in morocco': 'Morocco', 'hong kong': 'Hong Kong SAR China',
  42     'macau': 'Macao SAR China', 'northern cyprus': 'Cyprus', 'svalbard': 'Svalbard & Jan Mayen',
  43     'vietnam': 'Vietnam', 'ivory coast': 'Côte d’Ivoire',
  44 }
  45 
  46 
  47 def norm_country(v):
  48     v = v.strip()
  49     if not v:
  50         return ''
  51     k = ascii_fold(v).lower().replace('–', '-')
  52     if k in COUNTRY_EXTRA:
  53         out = COUNTRY_EXTRA[k]
  54     else:
  55         out = COUNTRY.get(k, '')
  56     if out and out not in set(cldr['Country Name']):
  57         out = COUNTRY.get(ascii_fold(out).lower(), '')
  58     return out
  59 
  60 # ---------------- industry ----------------
  61 gics = pd.read_csv(os.path.join(SM, 'GICS_Industry_Taxonomy.csv'), dtype=str)
  62 IND_DESC = gics.groupby('Industry Name')['Sub-Industry Name'].apply(lambda s: ', '.join(s)).to_dict()
  63 IND_NAMES = list(IND_DESC)
  64 IND_OVERRIDE = {
  65     # forbes segments
  66     'Diversified Insurance': 'Insurance', 'Telecommunications services': 'Diversified Telecommunication Services',
  67     'Food Retail': 'Consumer Staples Distribution & Retail', 'Consumer Electronics': 'Household Durables',
  68     'Printing & Publishing': 'Media', 'Diversified Utilities': 'Multi-Utilities', 'Discount Stores': 'Consumer Staples Distribution & Retail',
  69     'Department Stores': 'Broadline Retail', 'Household Appliances': 'Household Durables', 'Thrifts & Mortgage Finance': 'Financial Services',
  70     'Internet & Catalog Retail': 'Broadline Retail', 'Drug Retail': 'Consumer Staples Distribution & Retail',
  71     'Security Systems': 'Commercial Services & Supplies', 'Environmental & Waste': 'Commercial Services & Supplies',
  72     'Apparel/Footwear Retail': 'Specialty Retail', 'Investment Services': 'Capital Markets', 'Other Industrial Equipment': 'Machinery',
  73     'Rental & Leasing': 'Commercial Services & Supplies', 'Broadcasting & Cable': 'Media',
  74     # dbpedia sectors
  75     'Telecommunication': 'Diversified Telecommunication Services', 'Health care': 'Health Care Providers & Services',
  76     'Shipbuilding': 'Machinery', 'Firearm': 'Aerospace & Defense', 'Weapon': 'Aerospace & Defense',
  77     'Watch': 'Textiles Apparel & Luxury Goods', 'Watchmaker': 'Textiles Apparel & Luxury Goods', 'Agriculture': 'Food Products',
  78     'Final good': 'Household Durables', 'Fast food': 'Hotels Restaurants & Leisure', 'Foodservice': 'Hotels Restaurants & Leisure',
  79     'Restaurant': 'Hotels Restaurants & Leisure', 'Education': 'Diversified Consumer Services', 'Mail': 'Air Freight & Logistics',
  80     'Pottery': 'Household Durables', 'Stationery': 'Commercial Services & Supplies', 'Collectable': 'Leisure Products',
  81     'Energy': 'Oil Gas & Consumable Fuels', 'Investment management': 'Capital Markets', 'Asset management': 'Capital Markets',
  82     'Mobile phone': 'Technology Hardware Storage & Peripherals', 'Computer': 'Technology Hardware Storage & Peripherals',
  83     'Computer security': 'Software', 'Internet security': 'Software', 'Research and development': 'Professional Services',
  84     'Research': 'Professional Services', 'Musical instrument': 'Leisure Products', 'PC game': 'Entertainment', 'Mobile game': 'Entertainment',
  85     'Video game': 'Entertainment', 'Video game industry': 'Entertainment', 'Grocery store': 'Consumer Staples Distribution & Retail',
  86     'Institutional investor': 'Capital Markets', 'Cable television': 'Media', 'Travel': 'Hotels Restaurants & Leisure',
  87     'Bicycle': 'Leisure Products', 'Finance': 'Financial Services', 'Department store': 'Broadline Retail', 'Marketing': 'Media',
  88     'Architecture': 'Professional Services', 'Technology': 'Technology Hardware Storage & Peripherals', 'Computer network': 'Communications Equipment',
  89     'Investment': 'Capital Markets', 'Glass': 'Building Products', 'Computer-generated imagery': 'Entertainment',
  90     'Convenience store': 'Consumer Staples Distribution & Retail', 'Supermarket': 'Consumer Staples Distribution & Retail',
  91     'Law': 'Professional Services', 'Brokerage firm': 'Capital Markets', 'Gambling': 'Hotels Restaurants & Leisure',
  92     'Toy': 'Leisure Products', 'Home appliance': 'Household Durables', 'Coal': 'Oil Gas & Consumable Fuels',
  93     'Coal mining': 'Oil Gas & Consumable Fuels', 'Water supply': 'Water Utilities', 'Waste management': 'Commercial Services & Supplies',
  94     'Nuclear power': 'Independent Power and Renewable Electricity Producers', 'Natural gas': 'Gas Utilities',
  95     'Fast-moving consumer goods': 'Household Products', 'Port': 'Transportation Infrastructure', 'Airline': 'Passenger Airlines',
  96     'Airport': 'Transportation Infrastructure', 'Banking': 'Banks', 'Bank': 'Banks', 'Steel': 'Metals & Mining',
  97     'Consumer electronics': 'Household Durables', 'Electronics': 'Electronic Equipment Instruments & Components',
  98     'Publishing': 'Media', 'Music industry': 'Entertainment', 'Music': 'Entertainment', 'Record label': 'Entertainment',
  99     'Cosmetics': 'Personal Care Products', 'Venture capital': 'Capital Markets', 'Private equity': 'Capital Markets',
 100     'Retail': 'Broadline Retail', 'Food': 'Food Products', 'Drink': 'Beverages', 'Automotive industry': 'Automobiles',
 101 }
 102 
 103 
 104 def build_industry_map(values):
 105     vals = sorted(set(v for v in values if v))
 106     G = emb(IND_NAMES) + emb([f'{k}: {v}' for k, v in IND_DESC.items()])
 107     G /= np.linalg.norm(G, axis=1, keepdims=True)
 108     S = emb(vals) @ G.T
 109     m = {}
 110     for v, row in zip(vals, S):
 111         m[v] = IND_OVERRIDE.get(v) or IND_NAMES[int(row.argmax())]
 112     return m
 113 
 114 # ---------------- city ----------------
 115 _REG = '''alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|ontario|quebec|alberta|british columbia|manitoba|saskatchewan|nova scotia|new brunswick|new south wales|victoria|queensland|western australia|south australia|tasmania|bavaria|baden-wurttemberg|north rhine-westphalia|hesse|lower saxony|saxony|thuringia|rhineland-palatinate|guangdong|fujian|sichuan|zhejiang|jiangsu|shandong|hubei|hunan|henan|hebei|anhui|liaoning|jilin|heilongjiang|yunnan|guangxi|shaanxi|shanxi|sarawak|sabah|selangor|essex|kent|surrey|england|scotland|wales|northern ireland|greater london|maharashtra|karnataka|tamil nadu|kerala|gujarat|punjab|haryana|telangana|andhra pradesh|west bengal|uttar pradesh|catalonia|andalusia|lombardy|piedmont|tuscany|veneto|hong kong island|gyeonggi province|neuchatel|canton of zurich|lazio|attica'''
 116 REGIONS = set(_REG.split('|'))
 117 
 118 
 119 def norm_city(v):
 120     v = v.strip()
 121     if not v:
 122         return ''
 123     # dbpedia concatenates several place values without separator: "TexasDallas", "LondonEngland"
 124     parts = re.split(r'(?<=[a-z\)\.])(?<!\bMc)(?<!\bMac)(?=[A-Z])', v)
 125     cands = []
 126     for p in parts:
 127         p = re.sub(r'\([^)]*\)', '', p).strip()
 128         p = p.split(',')[0].strip()
 129         if p:
 130             cands.append(p)
 131     if not cands:
 132         return ''
 133     for p in cands:
 134         k = ascii_fold(p).lower()
 135         if k in REGIONS or norm_country(p):
 136             continue
 137         if re.search(r'\d|\b(Building|Tower|Towers|Square|Street|Road|Centre|Center|Plaza|House|Park)\b', p):
 138             continue
 139         return p
 140     return cands[0]
 141 
 142 # ---------------- numbers / dates / people ----------------
 143 def fmt_int(x):
 144     return '' if x is None else str(int(round(x)))
 145 
 146 
 147 def money_dbpedia(v):
 148     """dbpedia values have inconsistent units: small values are billions, mid values millions."""
 149     v = v.strip()
 150     if not v:
 151         return None
 152     x = float(v)
 153     if x <= 0:
 154         return None
 155     if x < 100:
 156         x *= 1e9
 157     elif x < 100000:
 158         x *= 1e6
 159     return x
 160 
 161 
 162 def money_plain(v):
 163     v = v.strip()
 164     return float(v) if v else None
 165 
 166 
 167 def norm_date(v):
 168     v = v.strip()
 169     m = re.match(r'^(\d{4})(?:-(\d{2})-(\d{2}))?', v)
 170     if not m:
 171         return ''
 172     y = int(m.group(1))
 173     if y < 1700 or y > 2016:
 174         return ''
 175     return f'{y:04d}-{m.group(2) or "01"}-{m.group(3) or "01"}'
 176 
 177 
 178 def norm_people(v):
 179     ppl = []
 180     for p in parse_list(v):
 181         p = re.sub(r'\s+', ' ', p).strip()
 182         if p and p not in ppl:
 183             ppl.append(p)
 184     return json.dumps(ppl, ensure_ascii=False) if ppl else ''
 185 
 186 
 187 def main():
 188     os.makedirs(SUB, exist_ok=True)
 189     sm = pd.DataFrame(SM_ROWS, columns=['source_dataset', 'source_column', 'target_column'])
 190     sm.insert(2, 'target_dataset', 'companies')
 191     sm['score'] = 1.0
 192     write_csv(sm, os.path.join(SUB, 'sm_mapping.csv'))
 193 
 194     raw = {s: load(s) for s in SOURCES}
 195     imap = build_industry_map(list(raw['dbpedia'].sector) + list(raw['forbes'].business_segment))
 196     out = {}
 197     d = raw['dbpedia']
 198     out['dbpedia'] = pd.DataFrame({
 199         'record_id': d.entity_uri, 'name': d.org_name.map(lambda v: strip_legal(re.sub(r'\s*\([^)]*\)\s*$', '', v))), 'founded': d.established.map(norm_date),
 200         'country': d.nation.map(norm_country), 'city': d.headquarters.map(norm_city),
 201         'industry': d.sector.map(lambda v: imap.get(v, '')),
 202         'assets': d.total_assets_val.map(lambda v: fmt_int(money_dbpedia(v))),
 203         'revenue': d.annual_income.map(lambda v: fmt_int(money_dbpedia(v))),
 204         'keypeople': d.keypeople_name.map(norm_people)})
 205     f = raw['forbes']
 206     out['forbes'] = pd.DataFrame({
 207         'record_id': f.forbes_url, 'name': f.company.map(strip_legal), 'founded': '',
 208         'country': f.region.map(norm_country), 'city': '',
 209         'industry': f.business_segment.map(lambda v: imap.get(v, '')),
 210         'assets': f.asset_value.map(lambda v: fmt_int(money_plain(v))),
 211         'revenue': f.sales_figure.map(lambda v: fmt_int(money_plain(v))), 'keypeople': ''})
 212     c = raw['fullcontact']
 213     out['fullcontact'] = pd.DataFrame({
 214         'record_id': c.Attribute_1, 'name': c.Attribute_2.map(strip_legal), 'founded': c.Attribute_6.map(norm_date),
 215         'country': c.Attribute_3.map(norm_country), 'city': c.Attribute_4.map(lambda v: v.split(',')[0].strip()),
 216         'industry': '', 'assets': '', 'revenue': '', 'keypeople': c.Attribute_5.map(norm_people)})
 217     for s, df in out.items():
 218         df = df[['record_id'] + ATTRS]
 219         write_csv(df, os.path.join(SUB, 'normalization', s + '.csv'))
 220         df.to_pickle(os.path.join(CACHE, f'norm_{s}.pkl'))
 221         # report unmapped values
 222         rawcol = {'dbpedia': 'nation', 'forbes': 'region', 'fullcontact': 'Attribute_3'}[s]
 223         miss = raw[s][rawcol][(raw[s][rawcol] != '') & (df.country == '')].value_counts()
 224         if len(miss):
 225             print(s, 'unmapped countries:', dict(miss))
 226 
 227 
 228 if __name__ == '__main__':
 229     main()
<<<END FILE work/pipeline/normalize.py>>>
<<<FILE work/pipeline/train_matcher.py (42 lines)>>>
   1 """Fit logistic-regression matcher on my own hand labels (work/labels/labels.csv). Saves coefficients; not run by rebuild."""
   2 import os, json
   3 import numpy as np, pandas as pd
   4 from sklearn.linear_model import LogisticRegression
   5 from sklearn.model_selection import cross_val_predict, StratifiedKFold
   6 from sklearn.metrics import roc_auc_score, f1_score, precision_score, recall_score
   7 from common import *
   8 import match
   9 
  10 F = pd.read_pickle(os.path.join(CACHE, 'features.pkl'))
  11 R = {s: load(s) for s in SOURCES}
  12 X = match.design(F, R)
  13 L = pd.read_csv(os.path.join(ROOT, 'work/labels/labels.csv'), dtype={'label': int})
  14 D = F[['id1', 'id2']].join(X).merge(L, on=['id1', 'id2'])
  15 cols = list(X.columns)
  16 y = D.label.values
  17 for C in [0.1, 0.3, 1, 3, 10]:
  18     lr = LogisticRegression(C=C, max_iter=5000)
  19     p = cross_val_predict(lr, D[cols], y, cv=StratifiedKFold(5, shuffle=True, random_state=0), method='predict_proba')[:, 1]
  20     print(C, 'auc %.3f' % roc_auc_score(y, p), ' '.join('t%.1f f1 %.3f p %.3f r %.3f' % (t, f1_score(y, p > t), precision_score(y, p > t), recall_score(y, p > t)) for t in (0.4, 0.5, 0.6)))
  21 old = match.score_hand(F.merge(L, on=['id1', 'id2']), R)
  22 print('hand score auc %.3f f1@.5 %.3f' % (roc_auc_score(y, old), f1_score(y, old > 0.5)))
  23 lr = LogisticRegression(C=3, max_iter=5000).fit(D[cols], y)
  24 json.dump({'intercept': float(lr.intercept_[0]), 'coef': dict(zip(cols, map(float, lr.coef_[0])))},
  25           open(os.path.join(CACHE, 'matcher_lr.json'), 'w'), indent=1)
  26 print(json.dumps(dict(zip(cols, np.round(lr.coef_[0], 2))), indent=0))
  27 
  28 # ---- stage 2 (rank context); out-of-fold stage-1 scores avoid leakage on labeled pairs
  29 s1_all = match.score(F, R, stage=1)
  30 oof = cross_val_predict(LogisticRegression(C=3, max_iter=5000), D[cols], y,
  31                         cv=StratifiedKFold(5, shuffle=True, random_state=0), method='predict_proba')[:, 1]
  32 key_idx = F.reset_index().merge(L, on=['id1', 'id2'])['index'].values
  33 s1_mix = s1_all.copy(); s1_mix.loc[key_idx] = oof
  34 C2 = match.context(F, s1_mix.values)
  35 D2 = C2.loc[key_idx]; cols2 = list(C2.columns)
  36 for C in [0.3, 1, 3]:
  37     p = cross_val_predict(LogisticRegression(C=C, max_iter=5000), D2[cols2], y, cv=StratifiedKFold(5, shuffle=True, random_state=1), method='predict_proba')[:, 1]
  38     print('stage2', C, 'auc %.3f' % roc_auc_score(y, p), ' '.join('t%.1f f1 %.3f p %.3f r %.3f' % (t, f1_score(y, p > t), precision_score(y, p > t), recall_score(y, p > t)) for t in (0.4, 0.5, 0.6)))
  39 lr2 = LogisticRegression(C=1, max_iter=5000).fit(D2[cols2], y)
  40 json.dump({'intercept': float(lr2.intercept_[0]), 'coef': dict(zip(cols2, map(float, lr2.coef_[0])))},
  41           open(os.path.join(CACHE, 'matcher_lr2.json'), 'w'), indent=1)
  42 print(dict(zip(cols2, np.round(lr2.coef_[0], 2))))
<<<END FILE work/pipeline/train_matcher.py>>>
<<<FILE submission/report.md (77 lines)>>>
   1 # Companies integration – method report
   2 
   3 Pipeline: `work/pipeline/{normalize,block,features,match,fuse}.py`, driven by `work/rebuild.sh`.
   4 Saved artifacts the rebuild uses: `work/cache/emb.npy` + `emb_texts.json` (text-embedding-3-large vectors for all
   5 names, sector labels and GICS industries, made once by `work/embed_cache.py`), and `work/cache/matcher_lr.json` /
   6 `matcher_lr2.json` (matcher coefficients fitted by `work/pipeline/train_matcher.py` on my own labels in `work/labels/`).
   7 
   8 ## 1. Schema matching (`sm_mapping.csv`)
   9 I mapped the columns by hand from the metadata and the values (all with confidence 1.0). dbpedia: org_name→name, established→founded,
  10 nation→country, headquarters→city, sector→industry, keypeople_name→keypeople, total_assets_val→assets,
  11 annual_income→revenue. forbes: company→name, region→country, business_segment→industry, asset_value→assets,
  12 sales_figure→revenue. fullcontact (anonymous Attribute_n): 2→name, 3→country, 4→city, 5→keypeople, 6→founded. The id
  13 columns map to `id`. forbes `url` duplicates `forbes_url` and is not mapped.
  14 
  15 ## 2. Normalization (`normalization/*.csv`)
  16 - name: legal-form suffixes stripped (Inc, Corp, Ltd, PLC, AG, SA, Cos, "(DEL)" …). For dbpedia, trailing
  17   disambiguation parentheticals are also removed ("Globus (company)" → "Globus").
  18 - country: mapped to the CLDR `Country Name` through the taxonomy names and aliases, plus a manual alias table
  19   (England/Scotland/Wales→United Kingdom, "Korea (Republic of)"→South Korea, "Taiwan, Province of China[a]"→Taiwan,
  20   Hong Kong→"Hong Kong SAR China", Czech Republic→Czechia, historical states → their successor state).
  21 - city: dbpedia headquarters strings join several place values without a separator ("TexasDallas",
  22   "LondonEngland"). I split them at camel-case boundaries, drop the ", State" suffix and parentheticals, and skip parts that are
  23   states, provinces, countries or street/building names.
  24 - industry: mapped to a GICS `Industry Name`. A manual override table covers all frequent Forbes segments and DBpedia
  25   sectors. The remaining values get the nearest GICS industry by embedding similarity (industry name plus its
  26   sub-industry list).
  27 - founded: ISO date, kept only in the range 1700–2016.
  28 - assets/revenue: integers in US$. Forbes values are already in US$. DBpedia values have mixed units, so I used a
  29   heuristic: values below 100 are treated as billions, values between 100 and 100,000 as millions, and larger values as-is.
  30 - keypeople: python-list strings parsed and written as a JSON list.
  31 
  32 ## 3. Blocking (`blocking/candidates.csv`, 437k pairs)
  33 For each source pair, the union of:
  34 - top-10 neighbours in both directions by name-embedding cosine;
  35 - top-10 neighbours in both directions by char-3-gram TF-IDF cosine on normalized name keys;
  36 - all pairs with exactly equal keys.
  37 
  38 ## 4. Matching (`matching/scored_pairs.csv`)
  39 Features: embedding cosine, TF-IDF cosine, key equality (with and without spaces), Jaro-Winkler, ratio,
  40 IDF-weighted fuzzy token coverage of the shorter and longer name (generic words such as group, holdings, international
  41 down-weighted), residual distinctive tokens on one or both sides, acronym match, geographic residual tokens or parentheticals
  42 (regional arms), agreement or conflict on country, founding year and city, and agreement of revenue/assets (DBpedia vs Forbes).
  43 - Stage 1 is a logistic regression over these features.
  44 - Stage 2 is a logistic regression over the stage-1 logit plus rank context: mutual-best within the source pair and the
  45   margin to the best competing candidate, with Forbes–FullContact interactions.
  46 - Training data: 672 pairs I labelled myself. 462 were stratified by score bin; 210 came from one active-learning round
  47   near the decision boundary. Each label follows the brief's entity definition: subsidiaries, regional arms, divisions and
  48   brands are non-matches, and separately listed group members are separate entities (e.g. Unilever NV vs Unilever PLC).
  49   Profile-page variants of the same company ("AstraZeneca Careers", "Acciona - English") are labelled as matches.
  50 - Decision threshold: 0.4.
  51 - Measured by 5-fold CV on my own labels, which are mostly hard, borderline pairs, so this is pessimistic:
  52   - stage 1: AUC 0.916, F1@0.5 0.76;
  53   - stage 2: AUC 0.926, F1@0.4 0.81 (P 0.78 / R 0.85);
  54   - the earlier hand-weighted score on the same labels: AUC 0.84.
  55 
  56 ## 5. One-to-one and clustering (`correspondences.csv`, `membership.csv`)
  57 - Greedy one-to-one assignment per source pair by descending score.
  58 - The accepted edges are then merged with union-find in score order. An edge is skipped if its merge would put two
  59   records of the same source into one entity.
  60 - Result: 1,817 accepted edges and 12,338 entities (10,828 singletons, 1,342 pairs, 168 triples).
  61 
  62 ## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
  63 Each attribute takes the first non-empty value in a fixed source order:
  64 - name: Forbes > DBpedia > FullContact
  65 - country: Forbes > DBpedia > FullContact
  66 - industry, assets, revenue: Forbes > DBpedia
  67 - founded, city, keypeople: DBpedia > FullContact
  68 
  69 FullContact countries are unreliable (they often name the country of the profile's office), so FullContact comes last
  70 for country. Provenance lists every member record that has the chosen value.
  71 
  72 ## Known weaknesses
  73 - Whether "X" and "X Something" are the same company (Costco vs Costco Wholesale, but Renault vs Renault Sport) is
  74   judged from names, and many such pairs are ambiguous. My labels are my own judgments, not ground truth.
  75 - The DBpedia money unit heuristic is a guess. Forbes figures are 2013/14 values, not 2016.
  76 - Some DBpedia names carry mojibake from the source (e.g. "�?guas de Portugal"), which I left as is.
  77 - Fallback industries from embeddings for rare DBpedia sectors are noisy.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,org_name,companies,name,1.0
   3 dbpedia,established,companies,founded,1.0
   4 dbpedia,nation,companies,country,1.0
   5 dbpedia,headquarters,companies,city,1.0
   6 dbpedia,sector,companies,industry,1.0
   7 dbpedia,keypeople_name,companies,keypeople,1.0
   8 dbpedia,total_assets_val,companies,assets,1.0
   9 dbpedia,annual_income,companies,revenue,1.0
  10 forbes,company,companies,name,1.0
  11 forbes,region,companies,country,1.0
  12 forbes,business_segment,companies,industry,1.0
  13 forbes,asset_value,companies,assets,1.0
  14 forbes,sales_figure,companies,revenue,1.0
  15 fullcontact,Attribute_2,companies,name,1.0
  16 fullcontact,Attribute_3,companies,country,1.0
  17 fullcontact,Attribute_4,companies,city,1.0
  18 fullcontact,Attribute_5,companies,keypeople,1.0
  19 fullcontact,Attribute_6,companies,founded,1.0
  20 dbpedia,entity_uri,companies,id,1.0
  21 forbes,forbes_url,companies,id,1.0
  22 fullcontact,Attribute_1,companies,id,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/cache/matcher_lr.json (28 lines)>>>
   1 {
   2  "intercept": -10.030706557621427,
   3  "coef": {
   4   "emb": 7.666458637277505,
   5   "tfidf": 1.215458474858849,
   6   "name_eq": 1.6928298131302966,
   7   "jw": -0.9423143701859894,
   8   "ratio": 1.3896961883994532,
   9   "cov_small": -0.2124847327880858,
  10   "cov_large": 2.092944516973954,
  11   "acro": 0.0,
  12   "prefix": 0.30352589429161503,
  13   "extra_geo": -0.3756930537233435,
  14   "country_pos": 0.4394980405545902,
  15   "country_neg": -3.4973702610127853,
  16   "country_neg_fc": 1.1367657319359288,
  17   "year_pos": 1.989688929075624,
  18   "year_neg": -1.0889545304281107,
  19   "city": 0.460898792205412,
  20   "res_n": 0.6415427906116171,
  21   "res_both": -0.9855628626440511,
  22   "res_none": 0.8981832252564831,
  23   "fin": 1.0550351045068906,
  24   "pgeo": -0.6523758203674039,
  25   "has_fc": 0.4361511765754396,
  26   "df": -0.5113596079166739
  27  }
  28 }
<<<END FILE work/cache/matcher_lr.json>>>
<<<FILE work/cache/matcher_lr2.json (11 lines)>>>
   1 {
   2  "intercept": -0.3209683050567704,
   3  "coef": {
   4   "logit1": 0.9201302024015886,
   5   "mutual": 0.7029938166421702,
   6   "gap": 1.1786860216470243,
   7   "fc_mutual": -0.7423290751972444,
   8   "fc_gap": 0.28990487530669046,
   9   "fc_logit1": -0.1417691579110061
  10  }
  11 }
<<<END FILE work/cache/matcher_lr2.json>>>
<<<FILE work/labels/pos2_0_104.txt (1 line)>>>
   1 3 5 7 11 12 13 14 17 18 21 23 25 31 32 33 37 40 41 43 44 47 48 49 51 55 56 57 58 59 60 62 63 65 67 68 69 70 73 74 75 77 80 81 84 85 96 97 98 100 101
<<<END FILE work/labels/pos2_0_104.txt>>>
<<<FILE work/labels/pos2_105_209.txt (1 line)>>>
   1 105 106 107 109 110 112 113 117 118 119 121 125 126 127 128 129 130 131 135 137 143 144 145 146 147 148 149 150 152 155 156 158 159 160 161 164 165 167 170 174 178 179 181 183 185 189 190 191 192 193 194 196 197 198 199 207 209
<<<END FILE work/labels/pos2_105_209.txt>>>
<<<FILE work/labels/pos_0_149.txt (1 line)>>>
   1 3 5 10 14 21 23 24 26 31 35 36 37 38 41 42 45 49 54 58 60 61 64 65 67 70 72 73 75 78 82 83 85 90 93 97 101 105 106 114 117 119 122 124 125 127 141 144 9
<<<END FILE work/labels/pos_0_149.txt>>>
<<<FILE work/labels/pos_150_309.txt (1 line)>>>
   1 155 160 161 167 171 174 175 176 177 179 182 185 186 187 198 199 200 201 202 203 207 208 209 212 215 216 217 218 228 236 238 239 245 246 248 252 253 258 268 275 282 283 284 296 298 301 302 303 306
<<<END FILE work/labels/pos_150_309.txt>>>
<<<FILE work/labels/pos_310_461.txt (1 line)>>>
   1 311 321 322 323 324 327 329 330 332 335 338 340 345 351 352 356 362 364 368 371 372 374 375 376 383 386 389 390 398 408 412 416 428 429 437 441 443 444 451 452 454 458
<<<END FILE work/labels/pos_310_461.txt>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 33,135,530 bytes; CSV, 437,160 data rows; header: id1,id2
submission/correspondences.csv: 139,193 bytes; CSV, 1,817 data rows; header: id1,id2,score
submission/fused.csv: 1,037,626 bytes; CSV, 12,338 data rows; header: _id,id,name,founded,country,city,industry,assets,revenue,keypeople
submission/fusion/provenance.csv: 3,721,928 bytes; CSV, 61,268 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 37,563,381 bytes; CSV, 437,160 data rows; header: id1,id2,score,decision
submission/membership.csv: 815,583 bytes; CSV, 14,016 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 1,142,943 bytes; CSV, 10,085 data rows; header: record_id,name,founded,country,city,industry,assets,revenue,keypeople
submission/normalization/forbes.csv: 234,289 bytes; CSV, 2,000 data rows; header: record_id,name,founded,country,city,industry,assets,revenue,keypeople
submission/normalization/fullcontact.csv: 118,747 bytes; CSV, 1,931 data rows; header: record_id,name,founded,country,city,industry,assets,revenue,keypeople
work/cache/emb.npy: 178,237,568 bytes; binary (.npy), not opened
work/cache/emb_texts.json: 297,260 bytes; JSON list of 14,505 items, the first a string
work/cache/features.pkl: 71,021,649 bytes; binary (.pkl), not opened
work/cache/matches_1to1.pkl: 445,795 bytes; binary (.pkl), not opened
work/cache/norm_dbpedia.pkl: 1,174,063 bytes; binary (.pkl), not opened
work/cache/norm_forbes.pkl: 238,538 bytes; binary (.pkl), not opened
work/cache/norm_fullcontact.pkl: 155,368 bytes; binary (.pkl), not opened
work/cache/scored.pkl: 78,016,472 bytes; binary (.pkl), not opened
work/labels/labels.csv: 49,758 bytes; CSV, 672 data rows; header: id1,id2,label
work/labels/sample_pairs.csv: 35,739 bytes; CSV, 462 data rows; header: n,id1,id2
work/labels/sample_pairs2.csv: 15,149 bytes; CSV, 210 data rows; header: n,id1,id2