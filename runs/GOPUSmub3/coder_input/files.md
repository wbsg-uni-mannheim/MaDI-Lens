The files of workspace/work/ and workspace/submission/ as the run left them (108 files; pylibs/, bin/ and __pycache__/ left out). 32 files follow in full, each line with its number; then one line of facts per other file (76).
<<<FILE work/rebuild.sh (14 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from task inputs + saved artifacts
   3 # (work/emb/*.npy embeddings, work/model.txt LightGBM model). No training, no network.
   4 set -euo pipefail
   5 cd "$(dirname "$0")/.."
   6 P=${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   7 export PYTHONPATH="$PWD/work/pylibs:$PWD/work/scripts:${PYTHONPATH:-}"
   8 mkdir -p submission
   9 $P work/scripts/sm_mapping.py
  10 $P work/scripts/normalize.py
  11 $P work/scripts/block.py
  12 $P work/scripts/features.py
  13 $P work/scripts/match.py
  14 $P work/scripts/fuse.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/scripts/block.py (83 lines)>>>
   1 """Stage: blocking. Union of top-k neighbours (both directions) over (a) record embeddings,
   2 (b) TF-IDF char-3gram on title, (c) TF-IDF word+char on artist+title. Per source pair."""
   3 import pandas as pd, numpy as np, re, os, torch, unicodedata
   4 from sklearn.feature_extraction.text import TfidfVectorizer
   5 SRC = ['discogs', 'lastfm', 'musicbrainz']
   6 PAIRS = [('musicbrainz', 'discogs'), ('musicbrainz', 'lastfm'), ('lastfm', 'discogs')]
   7 K = dict(emb=10, title=10, at=10)
   8 dev = 'cuda' if torch.cuda.is_available() else 'cpu'
   9 
  10 def key(s):
  11     s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
  12     return re.sub(r'[^a-z0-9 ]+', ' ', s)
  13 
  14 def det_topk(sim, k):
  15     """Deterministic top-k: fetch k+8, round scores, stable sort by (-score, column index)."""
  16     kk = min(k + 8, sim.shape[1])
  17     v, ix = sim.topk(kk, dim=1)
  18     v = np.round(v.cpu().numpy().astype(np.float64), 5); ix = ix.cpu().numpy()
  19     o = np.lexsort((ix, -v), axis=1) if False else np.array([np.lexsort((ix[r], -v[r])) for r in range(len(ix))])
  20     return np.take_along_axis(ix, o, 1)[:, :min(k, sim.shape[1])]
  21 
  22 def topk_pairs(A, B, k):
  23     """A,B row-normalised dense/sparse matrices -> set of (i,j) top-k in both directions."""
  24     out = set()
  25     A = torch.tensor(A, device=dev); B = torch.tensor(B, device=dev)
  26     for X, Y, flip in [(A, B, False), (B, A, True)]:
  27         for s in range(0, X.shape[0], 2048):
  28             sim = X[s:s + 2048] @ Y.T
  29             idx = det_topk(sim, k)
  30             for r, row in enumerate(idx):
  31                 for j in row:
  32                     out.add((j, s + r) if flip else (s + r, j))
  33     return out
  34 
  35 def tfidf(texts_a, texts_b, **kw):
  36     v = TfidfVectorizer(**kw).fit(list(texts_a) + list(texts_b))
  37     from sklearn.decomposition import TruncatedSVD
  38     Xa, Xb = v.transform(texts_a), v.transform(texts_b)
  39     return Xa, Xb
  40 
  41 def sparse_topk(Xa, Xb, k):
  42     out = set()
  43     for X, Y, flip in [(Xa, Xb, False), (Xb, Xa, True)]:
  44         Yt = torch.sparse_csr_tensor(torch.tensor(Y.indptr), torch.tensor(Y.indices), torch.tensor(Y.data, dtype=torch.float32), size=Y.shape, device=dev)
  45         for s in range(0, X.shape[0], 1024):
  46             xs = torch.tensor(X[s:s + 1024].toarray(), dtype=torch.float32, device=dev)
  47             sim = (Yt @ xs.T).T
  48             idx = det_topk(sim, k)
  49             for r, row in enumerate(idx):
  50                 for j in row:
  51                     out.add((j, s + r) if flip else (s + r, j))
  52     return out
  53 
  54 def main():
  55     N = {s: pd.read_pickle(f'work/norm/{s}.pkl') for s in SRC}
  56     E = {s: np.load(f'work/emb/{s}.npy') for s in SRC}
  57     for s in SRC: E[s] /= np.linalg.norm(E[s], axis=1, keepdims=True) + 1e-9
  58     rows = []
  59     for a, b in PAIRS:
  60         ta, tb = N[a]['name'].map(key), N[b]['name'].map(key)
  61         aa = (N[a]['artist'].map(key) + ' ' + ta); ab = (N[b]['artist'].map(key) + ' ' + tb)
  62         sets = {}
  63         sets['emb'] = topk_pairs(E[a], E[b], K['emb'])
  64         Xa, Xb = tfidf(ta, tb, analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True)
  65         sets['title'] = sparse_topk(Xa, Xb, K['title'])
  66         Xa, Xb = tfidf(aa, ab, analyzer='word', sublinear_tf=True)
  67         sets['at'] = sparse_topk(Xa, Xb, K['at'])
  68         allp = set().union(*sets.values())
  69         for nm, st in sets.items():
  70             uniq = len(st - set().union(*[v for k2, v in sets.items() if k2 != nm]))
  71             print(f'{a}-{b} {nm}: {len(st)} unique {uniq}')
  72         print(f'{a}-{b} union {len(allp)} of {len(ta) * len(tb)}')
  73         ia, ib = N[a]['record_id'].values, N[b]['record_id'].values
  74         rows += [(ia[i], ib[j], a, b) for i, j in allp]
  75     c = pd.DataFrame(rows, columns=['id1', 'id2', 's1', 's2'])
  76     c.to_pickle('work/candidates.pkl')
  77     os.makedirs('submission/blocking', exist_ok=True)
  78     c[['id1', 'id2']].to_csv('submission/blocking/candidates.csv.tmp', index=False)
  79     os.replace('submission/blocking/candidates.csv.tmp', 'submission/blocking/candidates.csv')
  80     print(len(c))
  81 
  82 if __name__ == '__main__':
  83     main()
<<<END FILE work/scripts/block.py>>>
<<<FILE work/scripts/eval_corr.py (8 lines)>>>
   1 import pandas as pd, sys
   2 V = pd.read_csv(sys.argv[1]); C = pd.read_csv('submission/correspondences.csv')
   3 S = set(zip(C.id1, C.id2))
   4 V['pred'] = [(a, b) in S for a, b in zip(V.id1, V.id2)]
   5 V['pair'] = V.id1.str[:3] + '-' + V.id2.str[:3]
   6 for p, g in V.groupby('pair'):
   7     tp = (g.pred & (g.label == 1)).sum(); P = tp / max(g.pred.sum(), 1); R = tp / max((g.label == 1).sum(), 1)
   8     print(f'{p} P {P:.3f} R {R:.3f} F {2*P*R/max(P+R,1e-9):.3f}')
<<<END FILE work/scripts/eval_corr.py>>>
<<<FILE work/scripts/features.py (112 lines)>>>
   1 """Pairwise similarity features for candidate pairs -> work/features.pkl"""
   2 import pandas as pd, numpy as np, json, re, unicodedata
   3 from rapidfuzz import fuzz
   4 from rapidfuzz.distance import Levenshtein
   5 SRC = ['discogs', 'lastfm', 'musicbrainz']
   6 
   7 def key(s):
   8     s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower()
   9     s = s.replace('&', ' and ')
  10     return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9 ]+', ' ', s)).strip()
  11 
  12 def tkey(t):  # track key: drop bracketed version info
  13     return key(re.sub(r'[\(\[].*?[\)\]]', ' ', t)) or key(t)
  14 
  15 def abbr_compat(x, y):
  16     """artist strings (keyed, but abbreviations kept as 'x.' tokens in raw) compatible allowing initials."""
  17     a, b = x.split(), y.split()
  18     if not a or not b: return 0.0
  19     if len(a) != len(b):
  20         return 0.0
  21     ok = 0
  22     for u, v in zip(a, b):
  23         if u == v: ok += 1
  24         elif u.endswith('.') and v.startswith(u[:-1]) and len(u) > 1: ok += 0.5
  25         elif v.endswith('.') and u.startswith(v[:-1]) and len(v) > 1: ok += 0.5
  26         else: return 0.0
  27     return ok / len(a)
  28 
  29 def akey(s):  # artist key keeping abbreviation dots
  30     s = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode().lower().replace('&', ' and ')
  31     return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9. ]+', ' ', s)).strip()
  32 
  33 def prep(df):
  34     d = {}
  35     d['name'] = df['name'].map(key).values
  36     d['artist'] = df['artist'].map(key).values
  37     d['akey'] = df['artist'].map(akey).values
  38     d['date'] = df['release-date'].fillna('').values
  39     d['rawdate'] = df['raw_date'].fillna('').values
  40     d['country'] = df['release-country'].fillna('').values
  41     d['dur'] = df['duration'].astype('float').values
  42     T = df['tracks'].map(lambda s: json.loads(s) if isinstance(s, str) else [])
  43     d['tracks'] = [set(tkey(t) for t in L) - {''} for L in T]
  44     d['ntr'] = np.array([len(L) for L in T], float)
  45     d['trtxt'] = [' '.join(sorted(tkey(t) for t in L)) for L in T]
  46     return d
  47 
  48 def build(cand):
  49     N = {s: pd.read_pickle(f'work/norm/{s}.pkl') for s in SRC}
  50     P = {s: prep(N[s]) for s in SRC}
  51     idx = {s: dict(zip(N[s]['record_id'], range(len(N[s])))) for s in SRC}
  52     E = {s: np.load(f'work/emb/{s}.npy') for s in SRC}
  53     for s in SRC: E[s] /= np.linalg.norm(E[s], axis=1, keepdims=True) + 1e-9
  54     out = []
  55     for (s1, s2), g in cand.groupby(['s1', 's2']):
  56         i = g['id1'].map(idx[s1]).values; j = g['id2'].map(idx[s2]).values
  57         A, B = P[s1], P[s2]
  58         f = pd.DataFrame(index=g.index)
  59         f['pair'] = {('musicbrainz', 'discogs'): 0, ('musicbrainz', 'lastfm'): 1, ('lastfm', 'discogs'): 2}[(s1, s2)]
  60         f['emb'] = np.einsum('ij,ij->i', E[s1][i], E[s2][j])
  61         nm = [(A['name'][a], B['name'][b]) for a, b in zip(i, j)]
  62         ar = [(A['artist'][a], B['artist'][b]) for a, b in zip(i, j)]
  63         f['n_eq'] = [x == y for x, y in nm]
  64         f['n_ratio'] = [fuzz.ratio(x, y) for x, y in nm]
  65         f['n_tset'] = [fuzz.token_set_ratio(x, y) for x, y in nm]
  66         f['n_tsort'] = [fuzz.token_sort_ratio(x, y) for x, y in nm]
  67         f['n_part'] = [fuzz.partial_ratio(x, y) for x, y in nm]
  68         f['n_lendiff'] = [abs(len(x) - len(y)) for x, y in nm]
  69         f['a_eq'] = [x == y for x, y in ar]
  70         f['a_tset'] = [fuzz.token_set_ratio(x, y) for x, y in ar]
  71         f['a_tsort'] = [fuzz.token_sort_ratio(x, y) for x, y in ar]
  72         f['a_part'] = [fuzz.partial_ratio(x, y) for x, y in ar]
  73         # last-token agreement (handles 'w montgomery' vs 'wes montgomery')
  74         f['a_last'] = [bool(x.split() and y.split()) and x.split()[-1] == y.split()[-1] for x, y in ar]
  75         f['a_abbr'] = [max(abbr_compat(A['akey'][a], B['akey'][b]), abbr_compat(' '.join(A['akey'][a].split()[::-1]), B['akey'][b])) for a, b in zip(i, j)]
  76         da = A['date'][i]; db = B['date'][j]
  77         has = (da != '') & (db != '')
  78         f['d_has'] = has
  79         f['d_eq'] = np.where(has, da == db, np.nan)
  80         ya = np.array([int(x[:4]) if x else -1 for x in da]); yb = np.array([int(x[:4]) if x else -1 for x in db])
  81         f['d_ydiff'] = np.where(has, np.abs(ya - yb), np.nan)
  82         f['d_full_a'] = [len(x) == 10 and not x.endswith('-01-01') for x in da]
  83         f['d_full_b'] = [len(x) == 10 and not x.endswith('-01-01') for x in db]
  84         ca = A['country'][i]; cb = B['country'][j]
  85         hc = (ca != '') & (cb != '')
  86         f['c_eq'] = np.where(hc, ca == cb, np.nan)
  87         dua = A['dur'][i]; dub = B['dur'][j]
  88         f['dur_diff'] = np.abs(dua - dub)
  89         f['dur_rel'] = f['dur_diff'] / np.maximum(np.fmax(dua, dub), 1)
  90         na = A['ntr'][i]; nb = B['ntr'][j]
  91         f['ntr_a'] = na; f['ntr_b'] = nb
  92         f['ntr_diff'] = np.where((na > 0) & (nb > 0), np.abs(na - nb), np.nan)
  93         ta = [A['tracks'][a] for a in i]; tb = [B['tracks'][b] for b in j]
  94         f['tr_jac'] = [len(x & y) / len(x | y) if x and y else np.nan for x, y in zip(ta, tb)]
  95         f['tr_cont'] = [len(x & y) / min(len(x), len(y)) if x and y else np.nan for x, y in zip(ta, tb)]
  96         f['tr_fuzz'] = [fuzz.token_set_ratio(A['trtxt'][a], B['trtxt'][b]) if A['trtxt'][a] and B['trtxt'][b] else np.nan for a, b in zip(i, j)]
  97         out.append(f)
  98     F = pd.concat(out).loc[cand.index]
  99     # rank features: rank of this pair among each side's candidates by emb and by name ratio
 100     tmp = pd.concat([cand[['id1', 'id2']], F[['emb', 'n_tsort', 'pair']]], axis=1)
 101     tmp['comb'] = tmp['emb'] * 100 + tmp['n_tsort']
 102     for side in ['id1', 'id2']:
 103         F[f'rk_{side}'] = tmp.groupby([side, 'pair'])['comb'].rank(ascending=False, method='min')
 104         F[f'gap_{side}'] = tmp['comb'] - tmp.groupby([side, 'pair'])['comb'].transform('max')
 105     return F.astype(float)
 106 
 107 if __name__ == '__main__':
 108     import time; t = time.time()
 109     cand = pd.read_pickle('work/candidates.pkl')
 110     F = build(cand)
 111     F.to_pickle('work/features.pkl'); print(F.shape, time.time() - t)
 112     print(F.describe().T.to_string())
<<<END FILE work/scripts/features.py>>>
<<<FILE work/scripts/fuse.py (70 lines)>>>
   1 """Stage: fusion. Per attribute: group member values by a comparison key, pick the group with most
   2 member support, tie-break by per-attribute source priority; representative value from the
   3 highest-priority source in the winning group. Writes membership, fused, provenance."""
   4 import pandas as pd, json, re, unicodedata, os
   5 SRC = ['discogs', 'lastfm', 'musicbrainz']
   6 TGT = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
   7 PRIO = {  # earlier = preferred on ties
   8     'name': ['discogs', 'musicbrainz', 'lastfm'], 'artist': ['discogs', 'musicbrainz', 'lastfm'],
   9     'release-date': ['musicbrainz', 'discogs'], 'release-country': ['musicbrainz', 'discogs'],
  10     'label': ['discogs'], 'genre': ['discogs'], 'tracks': ['musicbrainz', 'discogs', 'lastfm'],
  11     'duration': ['musicbrainz', 'discogs', 'lastfm'],
  12 }
  13 def tok(s):
  14     s = unicodedata.normalize('NFKD', str(s)).encode('ascii', 'ignore').decode().lower()
  15     return ' '.join(sorted(re.sub(r'[^a-z0-9 ]+', ' ', s).split()))
  16 def key(attr, v):
  17     if attr in ('name', 'artist', 'release-country'): return tok(v)
  18     if attr == 'tracks': return tuple(sorted(set(t.lower().strip() for t in json.loads(v))))
  19     if attr == 'label': return tuple(sorted(x.strip().lower() for x in v.split('|')))
  20     return v
  21 
  22 def resolve(attr, vals):
  23     """vals: list of (source, record_id, value) non-null."""
  24     vals = [v for v in vals if v[0] in PRIO[attr]]
  25     if not vals: return None, []
  26     pr = lambda s: PRIO[attr].index(s)
  27     groups = {}
  28     if attr == 'duration':
  29         for s, r, v in vals:
  30             sup = [x for x in vals if abs(int(x[2]) - int(v)) <= 5]
  31             groups[(s, r)] = sup
  32         best = max(groups.values(), key=lambda g: (len(g), -min(pr(x[0]) for x in g)))
  33     elif attr == 'release-date':
  34         # exact-date groups; specific dates (not -01-01 placeholders) win over year-only placeholders
  35         for x in vals: groups.setdefault(x[2], []).append(x)
  36         best = max(groups.values(), key=lambda g: (not g[0][2].endswith('-01-01'), len(g), -min(pr(x[0]) for x in g)))
  37     else:
  38         for x in vals: groups.setdefault(key(attr, x[2]), []).append(x)
  39         best = max(groups.values(), key=lambda g: (len(g), -min(pr(x[0]) for x in g)))
  40     rep = min(best, key=lambda x: (pr(x[0]), x[1]))
  41     return rep[2], sorted(x[1] for x in best)
  42 
  43 def main():
  44     N = pd.concat([pd.read_pickle(f'work/norm/{s}.pkl').assign(source=s) for s in SRC])
  45     mem = pd.read_pickle('work/membership.pkl')
  46     N = N.merge(mem[['record_id', 'cluster_id']], on='record_id')
  47     assert len(N) == len(mem)
  48     N['duration'] = N['duration'].astype(object).where(N['duration'].notna(), None)
  49     fused, prov = [], []
  50     groups = {}
  51     for r in N.to_dict('records'): groups.setdefault(r['cluster_id'], []).append(r)
  52     for cid in sorted(groups):
  53         g = groups[cid]; row = {'_id': cid}
  54         for a in TGT:
  55             vals = [(r['source'], r['record_id'], r[a]) for r in g if r[a] is not None and r[a] == r[a]]
  56             v, ids = resolve(a, vals)
  57             row[a] = v
  58             if v is not None: prov.append((cid, a, '|'.join(ids)))
  59         fused.append(row)
  60     f = pd.DataFrame(fused)
  61     f['duration'] = f['duration'].map(lambda x: '' if x is None or x != x else str(int(x)))
  62     def wr(df, p):
  63         os.makedirs(os.path.dirname(p) or '.', exist_ok=True); df.to_csv(p + '.tmp', index=False); os.replace(p + '.tmp', p)
  64     wr(f[['_id'] + TGT], 'submission/fused.csv')
  65     wr(mem[['record_id', 'source', 'cluster_id']], 'submission/membership.csv')
  66     wr(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), 'submission/fusion/provenance.csv')
  67     print('fused', len(f)); print(f[TGT].notna().mean().round(3).to_dict())
  68 
  69 if __name__ == '__main__':
  70     main()
<<<END FILE work/scripts/fuse.py>>>
<<<FILE work/scripts/match.py (57 lines)>>>
   1 """Stage: matching + one-to-one + clustering.
   2 Scores every candidate with saved LightGBM (work/model.txt), writes scored_pairs (decision = p>=TH),
   3 then greedy one-to-one per source pair (score-descending, each record used once per partner source),
   4 then cluster merge with at most one record per source (score-descending union, conflicting merges skipped)."""
   5 import pandas as pd, numpy as np, lightgbm as lgb, os, json
   6 TH = float(os.environ.get('MATCH_TH', 0.3))
   7 SRC_OF = lambda i: 'discogs' if i.startswith('discogs_') else 'lastfm' if i.startswith('lastFM_') else 'musicbrainz'
   8 
   9 def wr(df, path):
  10     os.makedirs(os.path.dirname(path) or '.', exist_ok=True); df.to_csv(path + '.tmp', index=False); os.replace(path + '.tmp', path)
  11 
  12 def main():
  13     c = pd.read_pickle('work/candidates.pkl'); F = pd.read_pickle('work/features.pkl')
  14     m = lgb.Booster(model_file='work/model.txt')
  15     c['score'] = m.predict(F[m.feature_name()])
  16     c['decision'] = (c.score >= TH).astype(int)
  17     c['score'] = c['score'].round(6)
  18     wr(c[['id1', 'id2', 'score', 'decision']], 'submission/matching/scored_pairs.csv')
  19     # greedy one-to-one per source pair
  20     acc = c[c.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
  21     used = set(); keep = []
  22     for r in acc.itertuples():
  23         k1, k2 = (r.id1, r.s2), (r.id2, r.s1)
  24         if k1 in used or k2 in used: continue
  25         used.add(k1); used.add(k2); keep.append(r.Index)
  26     e = acc.loc[keep]
  27     # clustering: union-find with one-record-per-source constraint
  28     par = {}; members = {}
  29     def find(x):
  30         while par.get(x, x) != x: x = par[x]
  31         return x
  32     final = []
  33     for r in e.sort_values(['score', 'id1', 'id2'], ascending=[False, True, True]).itertuples():
  34         a, b = find(r.id1), find(r.id2)
  35         if a == b: final.append(r.Index); continue
  36         ma, mb = members.get(a, {r.id1}), members.get(b, {r.id2})
  37         if {SRC_OF(i) for i in ma} & {SRC_OF(i) for i in mb}: continue
  38         par[b] = a; members[a] = ma | mb; members.pop(b, None); final.append(r.Index)
  39     e = e.loc[final]
  40     wr(e[['id1', 'id2', 'score']], 'submission/correspondences.csv')
  41     e[['id1', 'id2', 'score']].to_pickle('work/edges.pkl')
  42     # membership
  43     rows = []
  44     for s in ['discogs', 'lastfm', 'musicbrainz']:
  45         for rid in pd.read_pickle(f'work/norm/{s}.pkl')['record_id']:
  46             rows.append((rid, s, find(rid)))
  47     mem = pd.DataFrame(rows, columns=['record_id', 'source', 'root'])
  48     roots = mem.groupby('root')['record_id'].transform(lambda x: sorted(x, key=lambda i: ('musicbrainz', 'discogs', 'lastfm').index(SRC_OF(i)))[0])
  49     mem['cluster_id'] = 'c_' + roots
  50     mem[['record_id', 'source', 'cluster_id']].to_pickle('work/membership.pkl')
  51     sz = mem.groupby('cluster_id').size()
  52     print('scored', len(c), 'decided', c.decision.sum(), '1:1', len(keep), 'final edges', len(e))
  53     print('by pair', e.assign(p=e.s1 + '-' + e.s2).p.value_counts().to_dict())
  54     print('cluster sizes', sz.value_counts().sort_index().to_dict())
  55 
  56 if __name__ == '__main__':
  57     main()
<<<END FILE work/scripts/match.py>>>
<<<FILE work/scripts/normalize.py (108 lines)>>>
   1 """Stage: normalization. Reads task sources, writes work/norm/<src>.parquet (with helper cols)
   2 and submission/normalization/<src>.csv (target attributes only)."""
   3 import pandas as pd, ftfy, ast, json, re, os
   4 D = 'task/input/data/'
   5 TGT = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
   6 MAP = {
   7     'discogs': dict(record_id='rec_uid', name='title_str', artist='performer', **{'release-date': 'pub_dt', 'release-country': 'origin_loc'},
   8                     duration='duration', label='imprint', genre='category', tracks='tracks_track-name'),
   9     'lastfm': dict(record_id='item_code', name='album_title', artist='band', duration='album_length', tracks='tracks_track-name'),
  10     'musicbrainz': dict(record_id='Attribute_1', name='Attribute_2', artist='Attribute_3', **{'release-date': 'Attribute_4', 'release-country': 'Attribute_5'},
  11                         duration='Attribute_6', tracks='Attribute_9'),
  12 }
  13 COUNTRY = {
  14     'UK': 'United Kingdom of Great Britain and Northern Ireland', 'Russia': 'Russian Federation',
  15     'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of",
  16     'Taiwan': 'Taiwan, Province of China', 'Venezuela': 'Venezuela, Bolivarian Republic of',
  17     'Bolivia': 'Bolivia, Plurinational State of', 'Bosnia & Herzegovina': 'Bosnia and Herzegovina',
  18     'Trinidad & Tobago': 'Trinidad and Tobago', 'Macedonia': 'North Macedonia', 'Reunion': 'Réunion',
  19     'US': 'United States of America', 'USA': 'United States of America',
  20 }
  21 # Discogs top-level genres -> taxonomy 'Genre Name' (exhaustive closed set)
  22 GENRE = {
  23     'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Funk / Soul': 'R&B / Soul',
  24     'Folk, World, & Country': 'Folk', 'Jazz': 'Jazz', 'Hip Hop': 'Hip Hop / Rap', 'Classical': 'Classical',
  25     'Reggae': 'Reggae / Dub', 'Blues': 'Blues', 'Stage & Screen': 'Soundtrack / Score', 'Latin': 'World Music',
  26 }
  27 
  28 def fx(s):
  29     if not isinstance(s, str): return None
  30     s = ftfy.fix_text(s).strip()
  31     return s or None
  32 
  33 def ws(s): return re.sub(r'\s+', ' ', s).strip() if s else s
  34 
  35 def tracks(s):
  36     try: L = ast.literal_eval(s)
  37     except Exception: return []
  38     return [ws(fx(t)) for t in L if fx(t)]
  39 
  40 def date(s):
  41     if not s: return None
  42     if re.fullmatch(r'\d{4}', s): s += '-01-01'
  43     elif re.fullmatch(r'\d{4}-\d{2}', s): s += '-01'
  44     if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s): return None
  45     if not ('1900-01-01' <= s <= '2016-12-31'): return None
  46     return s
  47 
  48 def artist(s, src):
  49     if not s: return None
  50     s = ws(s)
  51     if src == 'discogs':
  52         s = re.sub(r'\s*\(\d+\)', '', s); s = re.sub(r'\*(?=\s|$|,)', '', s)
  53     if src == 'musicbrainz':
  54         s = re.sub(r'\s*\(and others\)$', '', s); s = re.sub(r'\s+feat\.?$', '', s)
  55         parts = [p.strip() for p in s.split(',')]
  56         if len(parts) == 2 and parts[1]:  # sort-name form "Numan, Gary" / "CNK, The"
  57             s = parts[1] + ' ' + parts[0]
  58     return ws(s)
  59 
  60 def name(s, a, src):
  61     if not s: return None
  62     if src == 'lastfm' and a:
  63         pre = re.match(r'^(.*?) -  (.*)$', s)
  64         if pre: s = pre.group(2)
  65     if src == 'musicbrainz': s = re.sub(r'\s*\((album|orig\.|release)\)$', '', s)
  66     return ws(s)
  67 
  68 def dur(s):
  69     try: v = int(float(s))
  70     except Exception: return None
  71     return v if 1 <= v <= 86400 else None
  72 
  73 def genre(s):
  74     if not s: return None
  75     for g in s.split('|'):
  76         if g.strip() in GENRE: return GENRE[g.strip()]
  77     return None
  78 
  79 def main():
  80     os.makedirs('work/norm', exist_ok=True); os.makedirs('submission/normalization', exist_ok=True)
  81     cov = []
  82     for src, mp in MAP.items():
  83         raw = pd.read_csv(D + src + '.csv', dtype=str)
  84         o = pd.DataFrame({'record_id': raw[mp['record_id']]})
  85         get = lambda c: raw[mp[c]].map(fx) if c in mp else pd.Series([None] * len(raw))
  86         o['artist'] = [artist(a, src) for a in get('artist')]
  87         rawa = get('artist')
  88         o['name'] = [name(n, a, src) for n, a in zip(get('name'), rawa)]
  89         o['release-date'] = get('release-date').map(date)
  90         o['release-country'] = get('release-country').map(lambda c: COUNTRY.get(c, c) if c else None)
  91         o['label'] = get('label').map(lambda s: '|'.join(ws(x) for x in s.split('|')) if s else None)
  92         o['genre'] = get('genre').map(genre)
  93         tl = raw[mp['tracks']].map(tracks)
  94         o['tracks'] = tl.map(lambda L: json.dumps(L, ensure_ascii=False) if L else None)
  95         o['duration'] = raw[mp['duration']].map(dur).astype('Int64')
  96         o['raw_date'] = get('release-date')
  97         o['raw_genre'] = get('genre')
  98         o.to_pickle(f'work/norm/{src}.pkl')
  99         out = o[['record_id'] + TGT].copy()
 100         out['duration'] = out['duration'].astype(str).replace('<NA>', '')
 101         tmp = f'submission/normalization/{src}.csv.tmp'
 102         out.to_csv(tmp, index=False); os.replace(tmp, tmp[:-4])
 103         for c in TGT:
 104             if c in mp: cov.append(dict(source=src, attribute=c, raw_non_null=int(raw[mp[c]].notna().sum()), non_null=int(o[c].notna().sum())))
 105     g = pd.DataFrame(cov); g.to_csv('work/taxonomy_coverage.csv', index=False); print(g.to_string())
 106 
 107 if __name__ == '__main__':
 108     main()
<<<END FILE work/scripts/normalize.py>>>
<<<FILE work/scripts/prep_lab.py (16 lines)>>>
   1 import pandas as pd, ftfy, ast
   2 D='task/input/data/'
   3 def fx(s): return ftfy.fix_text(s) if isinstance(s,str) else s
   4 def tr(s):
   5     try: return ' | '.join(ast.literal_eval(s))
   6     except Exception: return ''
   7 m={'discogs':dict(id='rec_uid',name='title_str',artist='performer',date='pub_dt',country='origin_loc',duration='duration',label='imprint',genre='category',tracks='tracks_track-name'),
   8    'lastfm':dict(id='item_code',name='album_title',artist='band',duration='album_length',tracks='tracks_track-name'),
   9    'musicbrainz':dict(id='Attribute_1',name='Attribute_2',artist='Attribute_3',date='Attribute_4',country='Attribute_5',duration='Attribute_6',tracks='Attribute_9')}
  10 for s,mp in m.items():
  11     d=pd.read_csv(D+s+'.csv',dtype=str)
  12     o=pd.DataFrame({k:d[v] for k,v in mp.items()})
  13     for c in o.columns:
  14         if c!='id': o[c]=o[c].map(fx)
  15     o['tracks']=o['tracks'].map(tr).str.slice(0,1500)
  16     o.to_csv(f'work/lab/{s}.csv',index=False)
<<<END FILE work/scripts/prep_lab.py>>>
<<<FILE work/scripts/relabel.py (12 lines)>>>
   1 """Own label corrections on top of the teacher: a pair is forced to 1 when the evidence is
   2 overwhelming (same title tokens, compatible artist incl. initials, near-identical tracklist or
   3 duration, and for dated pairs no date/country conflict). Used for training only."""
   4 import pandas as pd, numpy as np
   5 def strong(x):
   6     name = x.n_tset >= 95
   7     art = (x.a_abbr > 0) | (x.a_tset >= 95)
   8     trk = (x.tr_cont >= 0.9) & (np.fmin(x.ntr_a, x.ntr_b) >= 2) & (x.ntr_diff <= 1)
   9     dur = (x.dur_diff <= 3)
  10     ok_date = ~((x.d_eq == 0) & x.d_full_a.astype(bool) & x.d_full_b.astype(bool)) & ~(x.d_ydiff > 0)
  11     ok_cty = ~(x.c_eq == 0)
  12     return name & art & (trk | dur) & (trk & dur | (x.pair == 1)) & ok_date & ok_cty
<<<END FILE work/scripts/relabel.py>>>
<<<FILE work/scripts/sm_mapping.py (8 lines)>>>
   1 """Stage: schema matching (rule-based from metadata descriptions + value inspection)."""
   2 import pandas as pd, os
   3 from normalize import MAP
   4 rows = [(s, col, 'target', t, 1.0) for s, mp in MAP.items() for t, col in mp.items() if t != 'record_id']
   5 rows += [(s, mp['record_id'], 'target', 'id', 1.0) for s, mp in MAP.items()]
   6 os.makedirs('submission', exist_ok=True)
   7 pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score']).to_csv('submission/sm_mapping.csv.tmp', index=False)
   8 os.replace('submission/sm_mapping.csv.tmp', 'submission/sm_mapping.csv')
<<<END FILE work/scripts/sm_mapping.py>>>
<<<FILE work/scripts/train.py (37 lines)>>>
   1 """Train LightGBM matcher on train split of own labels; report on val split. Saves work/model.txt.
   2 Not run by rebuild.sh (no training at rebuild)."""
   3 import pandas as pd, numpy as np, lightgbm as lgb, glob, subprocess, sys
   4 from sklearn.metrics import precision_recall_fscore_support, average_precision_score
   5 P = sys.executable
   6 tr, va = [], []
   7 for f in sorted(glob.glob('work/labels/*.csv')):
   8     if f.endswith(('_train.csv', '_val.csv')): continue
   9     b = f[:-4]
  10     subprocess.run([P, 'scripts/eval_self.py', 'split', '--labels', f, '--out-train', b + '_train.csv', '--out-val', b + '_val.csv'], check=True, capture_output=True)
  11     tr.append(pd.read_csv(b + '_train.csv')); va.append(pd.read_csv(b + '_val.csv'))
  12 tr = pd.concat(tr); va = pd.concat(va)
  13 c = pd.read_pickle('work/candidates.pkl'); F = pd.read_pickle('work/features.pkl')
  14 x = pd.concat([c[['id1', 'id2']], F], axis=1)
  15 def j(L): 
  16     m = L[['id1', 'id2', 'label']].merge(x, on=['id1', 'id2']); m['label'] = m['label'].astype(str).str.lower().isin(['true', '1']).astype(int); return m
  17 T, V = j(tr), j(va)
  18 sys.path.insert(0, 'work/scripts'); from relabel import strong
  19 for D_ in (T, V):
  20     D_['teacher'] = D_['label']; D_.loc[strong(D_), 'label'] = 1
  21     print('relabelled', int((D_.label != D_.teacher).sum()))
  22 feats = [col for col in F.columns]
  23 print('train', len(T), T.label.sum(), 'val', len(V), V.label.sum())
  24 params = dict(objective='binary', learning_rate=0.05, num_leaves=15, min_data_in_leaf=10, feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, seed=0, verbose=-1)
  25 m = lgb.train(params, lgb.Dataset(T[feats], T.label), num_boost_round=300)
  26 V['p'] = m.predict(V[feats])
  27 print('val AP', average_precision_score(V.label, V.p))
  28 for th in [0.3, 0.4, 0.5, 0.6, 0.7]:
  29     for pr in sorted(V.pair.unique()):
  30         s = V[V.pair == pr]; p, r, f, _ = precision_recall_fscore_support(s.label, s.p >= th, average='binary', zero_division=0)
  31         p2, r2, f2, _ = precision_recall_fscore_support(s.teacher, s.p >= th, average='binary', zero_division=0)
  32         print(f'th {th} pair {int(pr)} own-labels P {p:.3f} R {r:.3f} F {f:.3f} | teacher-labels P {p2:.3f} R {r2:.3f} F {f2:.3f} n={len(s)}')
  33 imp = pd.Series(m.feature_importance('gain'), feats).sort_values(ascending=False); print(imp.head(15).round(0).to_dict())
  34 V.to_pickle('work/val_scored.pkl')
  35 if '--final' in sys.argv:  # final model on all labels
  36     A = pd.concat([T, V]); m = lgb.train(params, lgb.Dataset(A[feats], A.label), num_boost_round=300)
  37 m.save_model('work/model.txt')
<<<END FILE work/scripts/train.py>>>
<<<FILE submission/report.md (84 lines)>>>
   1 # Music release integration — method report
   2 
   3 Pipeline: `work/rebuild.sh` → `sm_mapping.py`, `normalize.py`, `block.py`, `features.py`, `match.py`, `fuse.py`
   4 (all in `work/scripts/`). Saved artifacts used at rebuild: `work/emb/*.npy` (text-embedding-3-small, 256-d, of
   5 name+artist+tracks), `work/model.txt` (LightGBM). Training (`train.py`, `relabel.py`) is not part of rebuild.
   6 
   7 ## Schema matching
   8 Rule-based, from the metadata descriptions plus value inspection (all three sources have self-describing metadata).
   9 discogs: title_str→name, performer→artist, pub_dt→release-date, origin_loc→release-country, duration, imprint→label,
  10 category→genre, tracks_track-name→tracks. lastfm: album_title, band, album_length, tracks. musicbrainz: Attribute_2..6, 9.
  11 Id columns → id. Score 1.0 for all of them.
  12 
  13 ## Normalization (symmetric across sources)
  14 - Text: mojibake repaired with ftfy (MusicBrainz has "Ã©"-style errors), whitespace collapsed.
  15 - name: lastfm "Artist -  Title" prefix removed. Injected MusicBrainz suffixes `(album)`, `(orig.)` and `(release)` removed.
  16 - artist: Discogs disambiguators ` (n)` and `*` removed. MusicBrainz sort-names ("Numan, Gary", "CNK, The") reordered
  17   when there are exactly two comma parts. MusicBrainz ` (and others)` and trailing ` feat.` removed.
  18 - release-date: YYYY → YYYY-01-01 and YYYY-MM → YYYY-MM-01 (the sources already use the -01-01 convention). Dates
  19   outside 1900-01-01..2016-12-31 are dropped.
  20 - release-country: Discogs short names mapped to the ISO-style names MusicBrainz uses (UK, Russia, South Korea, …).
  21   Market labels (Europe, UK & Europe, …) kept as they are; the schema allows them.
  22 - genre (exhaustive taxonomy, column "Genre Name"): the first Discogs genre that maps is used. Rock, Pop, Jazz, Blues and
  23   Classical map to themselves; Electronic→Electronic / Dance, Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap,
  24   Reggae→Reggae / Dub, Stage & Screen→Soundtrack / Score, Latin→World Music, and Folk, World, & Country→Folk (a judgment call).
  25   Non-Music, Children's and Brass & Military are left unmapped (empty if nothing else maps). About 99.3% of Discogs records get a genre.
  26 - duration: integer seconds; 0 and out-of-range values become missing. tracks: JSON list. label: Discogs `|` list kept as is.
  27 - Coverage is written to `work/taxonomy_coverage.csv`.
  28 
  29 ## Blocking
  30 Run per source pair (mb–discogs, mb–lastfm, lastfm–discogs). The candidate set is the union of top-10 neighbours in both
  31 directions from three methods: embedding cosine, TF-IDF char-3gram on the title, and TF-IDF words on artist+title (GPU
  32 matrix products). That gives 1.57M candidates out of about 378M possible pairs. All teacher-labelled positives from the
  33 three labeling runs (1,124 pairs) are in the candidate set, and their candidate rank is ≤ 15 (this measure is optimistic).
  34 
  35 ## Matching
  36 - Labels come from three committee-guided labeling runs, one per source pair (about 1.5k pairs each, about 375 positives each).
  37 - Inspection showed systematic teacher errors. The teacher rejects lastfm copies that have abbreviated artists ("Linkin P.")
  38   or dropped title words even when tracklists and durations are identical, and it rejects Discogs issues whose dates differ
  39   only by placeholder precision.
  40 - I therefore apply my own correction (`relabel.py`): a pair is forced positive when titles match (token-set ≥ 95), the
  41   artists are compatible (including initials), the tracklist and/or duration agree, and there is no date or country conflict.
  42   This flipped 485 of 4.7k labels, almost all of them mb–lastfm. Those are my judgments, not ground truth.
  43 - Matcher: LightGBM over 32 features. These cover title and artist fuzzy similarity, artist initial compatibility, date
  44   equality and year difference, country equality, duration absolute and relative difference, track count difference,
  45   tracklist Jaccard/containment/fuzzy similarity, embedding cosine, and per-record rank and gap of the candidate.
  46 - Hash-based disjoint train/val split. Results on val with the model trained on the train split only, before 1:1:
  47   - Against my corrected labels: mb–dg F1 0.78, mb–lf 0.96, lf–dg 0.80.
  48   - Against the raw teacher labels: mb–dg 0.72, mb–lf 0.60, lf–dg 0.77.
  49 - Final model retrained on all labels. Decision threshold 0.3, chosen after 1:1: lower thresholds gain mb–dg recall, and
  50   precision on these hard, committee-selected negatives is a lower bound.
  51 - `scored_pairs.csv` holds every candidate with its score and the pre-1:1 decision.
  52 
  53 ## Clustering
  54 - Greedy one-to-one per source pair (score-descending). Then union-find over the accepted edges, allowing at most one
  55   record per source in a cluster; a merge that would put two records of one source together is skipped.
  56 - Reason: the entity is a specific release. Discogs contains many issues of the same title, and lastfm cannot tell them
  57   apart (no date or country), so the lastfm–discogs teacher labels are many-to-many. 1:1 keeps only the best-supported issue.
  58 - Result: 6,714 accepted edges (mb–dg 2,619; mb–lf 2,226; lf–dg 1,869). 31,292 entities: 1,198 three-source clusters,
  59   3,567 pairs, 26,527 singletons.
  60 - Validation after 1:1 and clustering (final model, which also saw val, so optimistic): P 0.90 / R 0.88 against my
  61   corrected labels; P 0.61 / R 0.83 against the raw teacher labels.
  62 
  63 ## Fusion
  64 Per attribute, member values are grouped by the comparison key (token-sorted text, case-insensitive track set, label set,
  65 duration within ±5 s). The group with the most member support wins. Ties are broken by source priority, and the
  66 representative value comes from the highest-priority source in the winning group.
  67 - Priorities: name and artist discogs > musicbrainz > lastfm (lastfm has abbreviations and dropped words).
  68   Date and country musicbrainz > discogs. Tracks and duration musicbrainz > discogs > lastfm (lastfm durations disagree
  69   with the other sources by a median of about 180 s on exact title matches). Label and genre come from discogs only.
  70 - release-date: specific dates (not -01-01 placeholders) are preferred over year-only placeholders.
  71 - Provenance is in `fusion/provenance.csv`.
  72 
  73 ## Known weaknesses
  74 - Teacher labels are noisy; my corrections are rule-based, so the "own labels" scores are partly circular.
  75 - Choosing between Discogs issues with the same title (date, country or label differences) remains the main error source for mb–dg.
  76 - The genre mapping for "Folk, World, & Country" is a judgment call. Year-only dates are emitted as YYYY-01-01.
  77 - lastfm-only records keep their noisy titles and abbreviated artists, because there is no other evidence to fix them.
  78 
  79 ## Note on the shipped vs. sweep-best gap
  80 `eval_self.py sweep` reports a higher F1 for the raw pre-1:1 decisions at about the same threshold (0.318). The gap
  81 (shipped R 0.83–0.88 vs 0.98) comes entirely from the one-to-one and one-record-per-source steps. They drop the extra
  82 positives of the many-to-many lastfm–discogs and multi-issue mb–discogs labels. This is deliberate: under the entity
  83 definition (one specific issue), a lastfm or MusicBrainz record can correspond to only one Discogs issue, and a
  84 labeling-sample F1 that rewards linking every issue does not reflect the target.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,title_str,target,name,1.0
   3 discogs,performer,target,artist,1.0
   4 discogs,pub_dt,target,release-date,1.0
   5 discogs,origin_loc,target,release-country,1.0
   6 discogs,duration,target,duration,1.0
   7 discogs,imprint,target,label,1.0
   8 discogs,category,target,genre,1.0
   9 discogs,tracks_track-name,target,tracks,1.0
  10 lastfm,album_title,target,name,1.0
  11 lastfm,band,target,artist,1.0
  12 lastfm,album_length,target,duration,1.0
  13 lastfm,tracks_track-name,target,tracks,1.0
  14 musicbrainz,Attribute_2,target,name,1.0
  15 musicbrainz,Attribute_3,target,artist,1.0
  16 musicbrainz,Attribute_4,target,release-date,1.0
  17 musicbrainz,Attribute_5,target,release-country,1.0
  18 musicbrainz,Attribute_6,target,duration,1.0
  19 musicbrainz,Attribute_9,target,tracks,1.0
  20 discogs,rec_uid,target,id,1.0
  21 lastfm,item_code,target,id,1.0
  22 musicbrainz,Attribute_1,target,id,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.8989,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.1011
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/24e88214846e.json (25 lines)>>>
   1 {
   2  "id": "24e88214846e",
   3  "left_csv": "work/lab/musicbrainz.csv",
   4  "right_csv": "work/lab/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "name",
  18   "artist": "artist",
  19   "duration": "duration",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 400,
  24  "run_name": "mb_lf"
  25 }
<<<END FILE work/adl/requests/24e88214846e.json>>>
<<<FILE work/adl/requests/6f14bbfc9a34.json (29 lines)>>>
   1 {
   2  "id": "6f14bbfc9a34",
   3  "left_csv": "work/lab/musicbrainz.csv",
   4  "right_csv": "work/lab/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "date": "date",
  13   "country": "country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "title": "name",
  20   "artist": "artist",
  21   "date": "date",
  22   "country": "country",
  23   "duration": "duration",
  24   "tracks": "tracks"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 400,
  28  "run_name": "mb_dg"
  29 }
<<<END FILE work/adl/requests/6f14bbfc9a34.json>>>
<<<FILE work/adl/requests/8b562e90b22d.json (25 lines)>>>
   1 {
   2  "id": "8b562e90b22d",
   3  "left_csv": "work/lab/lastfm.csv",
   4  "right_csv": "work/lab/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "name",
  18   "artist": "artist",
  19   "duration": "duration",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 400,
  24  "run_name": "lf_dg"
  25 }
<<<END FILE work/adl/requests/8b562e90b22d.json>>>
<<<FILE work/adl/responses/24e88214846e.json (54 lines)>>>
   1 {
   2  "id": "24e88214846e",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-24e88214846e/labels_final.csv",
   6  "n_labeled": 1791,
   7  "n_positive": 374,
   8  "cost_usd": 0.31508736000000004,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-24e88214846e/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-24e88214846e/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3295,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.692
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=374 positives scored): attribute agreement duration 28%, artist 36%, name 53%, tracks 67%",
  34  "label_composition": {
  35   "n_positives": 374,
  36   "agreement": {
  37    "duration": 0.27522935779816515,
  38    "artist": 0.36363636363636365,
  39    "name": 0.5320855614973262,
  40    "tracks": 0.6722972972972973
  41   }
  42  },
  43  "invocation": 1,
  44  "quota": {
  45   "invocations_used": 3,
  46   "invocations_left": 9,
  47   "max_invocations": 12,
  48   "quota_refunds_used": 0,
  49   "max_quota_refunds": 3,
  50   "teacher_spend_usd": 0.8989,
  51   "max_teacher_usd": 15.0,
  52   "teacher_usd_left": 14.1011
  53  }
  54 }
<<<END FILE work/adl/responses/24e88214846e.json>>>
<<<FILE work/adl/responses/6f14bbfc9a34.json (56 lines)>>>
   1 {
   2  "id": "6f14bbfc9a34",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dg-6f14bbfc9a34/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.31280410000000003,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dg-6f14bbfc9a34/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dg-6f14bbfc9a34/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3414,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.717
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement date 19%, duration 27%, tracks 47%, artist 56%, country 57%, name 83%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "date": 0.1924198250728863,
  38    "duration": 0.27466666666666667,
  39    "tracks": 0.4668769716088328,
  40    "artist": 0.5573333333333333,
  41    "country": 0.5654952076677316,
  42    "name": 0.8293333333333334
  43   }
  44  },
  45  "invocation": 2,
  46  "quota": {
  47   "invocations_used": 3,
  48   "invocations_left": 9,
  49   "max_invocations": 12,
  50   "quota_refunds_used": 0,
  51   "max_quota_refunds": 3,
  52   "teacher_spend_usd": 0.3128,
  53   "max_teacher_usd": 15.0,
  54   "teacher_usd_left": 14.6872
  55  }
  56 }
<<<END FILE work/adl/responses/6f14bbfc9a34.json>>>
<<<FILE work/adl/responses/8b562e90b22d.json (54 lines)>>>
   1 {
   2  "id": "8b562e90b22d",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dg-8b562e90b22d/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.27101872000000005,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dg-8b562e90b22d/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dg-8b562e90b22d/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 3744,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.38
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement duration 21%, name 40%, tracks 43%, artist 45%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "duration": 0.2094240837696335,
  38    "name": 0.4026666666666667,
  39    "tracks": 0.43169398907103823,
  40    "artist": 0.45066666666666666
  41   }
  42  },
  43  "invocation": 3,
  44  "quota": {
  45   "invocations_used": 3,
  46   "invocations_left": 9,
  47   "max_invocations": 12,
  48   "quota_refunds_used": 0,
  49   "max_quota_refunds": 3,
  50   "teacher_spend_usd": 0.5838,
  51   "max_teacher_usd": 15.0,
  52   "teacher_usd_left": 14.4162
  53  }
  54 }
<<<END FILE work/adl/responses/8b562e90b22d.json>>>
<<<FILE work/adl/runs/lf_dg-8b562e90b22d/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lf_dg-8b562e90b22d/entity_definition.txt>>>
<<<FILE work/adl/runs/lf_dg-8b562e90b22d/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "name", "artist": "artist", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/lf_dg-8b562e90b22d/left_schema_map.json>>>
<<<FILE work/adl/runs/lf_dg-8b562e90b22d/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 615700,
   8     "completion_tokens": 660074,
   9     "total_tokens": 1275774,
  10     "seed_prompt_tokens": 243900,
  11     "seed_completion_tokens": 148537,
  12     "seed_total_tokens": 392437,
  13     "active_prompt_tokens": 371800,
  14     "active_completion_tokens": 511537,
  15     "active_total_tokens": 883337
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 615700,
  21     "completion_tokens": 660074,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lf_dg-8b562e90b22d/run_state.json>>>
<<<FILE work/adl/runs/lf_dg-8b562e90b22d/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 375,
   7   "final_neg": 1125,
   8   "target_total": 1500,
   9   "target_pos": 375,
  10   "target_neg": 1125,
  11   "faiss": {
  12     "faiss_queries": 3744,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 74880,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 74880,
  22     "unique_pairs_after_cap": 74880,
  23     "source_pair_dedup_before": 74880,
  24     "source_pair_dedup_after": 74880,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 615700,
  31     "completion_tokens": 660074,
  32     "total_tokens": 1275774,
  33     "seed_prompt_tokens": 243900,
  34     "seed_completion_tokens": 148537,
  35     "seed_total_tokens": 392437,
  36     "active_prompt_tokens": 371800,
  37     "active_completion_tokens": 511537,
  38     "active_total_tokens": 883337
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 615700,
  44     "completion_tokens": 660074,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lf_dg-8b562e90b22d/summary.json>>>
<<<FILE work/adl/runs/mb_dg-6f14bbfc9a34/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "name", "artist": "artist", "date": "date", "country": "country", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/mb_dg-6f14bbfc9a34/left_schema_map.json>>>
<<<FILE work/adl/runs/mb_dg-6f14bbfc9a34/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 670671,
   8     "completion_tokens": 781822,
   9     "total_tokens": 1452493,
  10     "seed_prompt_tokens": 174773,
  11     "seed_completion_tokens": 106280,
  12     "seed_total_tokens": 281053,
  13     "active_prompt_tokens": 495898,
  14     "active_completion_tokens": 675542,
  15     "active_total_tokens": 1171440
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 670671,
  21     "completion_tokens": 781822,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_dg-6f14bbfc9a34/run_state.json>>>
<<<FILE work/adl/runs/mb_dg-6f14bbfc9a34/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 375,
   7   "final_neg": 1125,
   8   "target_total": 1500,
   9   "target_pos": 375,
  10   "target_neg": 1125,
  11   "faiss": {
  12     "faiss_queries": 3414,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 68280,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 68280,
  22     "unique_pairs_after_cap": 68280,
  23     "source_pair_dedup_before": 68280,
  24     "source_pair_dedup_after": 68280,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 670671,
  31     "completion_tokens": 781822,
  32     "total_tokens": 1452493,
  33     "seed_prompt_tokens": 174773,
  34     "seed_completion_tokens": 106280,
  35     "seed_total_tokens": 281053,
  36     "active_prompt_tokens": 495898,
  37     "active_completion_tokens": 675542,
  38     "active_total_tokens": 1171440
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 670671,
  44     "completion_tokens": 781822,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_dg-6f14bbfc9a34/summary.json>>>
<<<FILE work/adl/runs/mb_lf-24e88214846e/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1791,
   4   "final_pos": 374,
   5   "final_neg": 1417,
   6   "token_usage": {
   7     "prompt_tokens": 687192,
   8     "completion_tokens": 781716,
   9     "total_tokens": 1468908,
  10     "seed_prompt_tokens": 253031,
  11     "seed_completion_tokens": 146406,
  12     "seed_total_tokens": 399437,
  13     "active_prompt_tokens": 434161,
  14     "active_completion_tokens": 635310,
  15     "active_total_tokens": 1069471
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 687192,
  21     "completion_tokens": 781716,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_lf-24e88214846e/run_state.json>>>
<<<FILE work/adl/runs/mb_lf-24e88214846e/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1791,
   6   "final_pos": 374,
   7   "final_neg": 1417,
   8   "target_total": 1500,
   9   "target_pos": 375,
  10   "target_neg": 1125,
  11   "faiss": {
  12     "faiss_queries": 3295,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 65900,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 65900,
  22     "unique_pairs_after_cap": 65900,
  23     "source_pair_dedup_before": 65900,
  24     "source_pair_dedup_after": 65900,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 687192,
  31     "completion_tokens": 781716,
  32     "total_tokens": 1468908,
  33     "seed_prompt_tokens": 253031,
  34     "seed_completion_tokens": 146406,
  35     "seed_total_tokens": 399437,
  36     "active_prompt_tokens": 434161,
  37     "active_completion_tokens": 635310,
  38     "active_total_tokens": 1069471
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 687192,
  44     "completion_tokens": 781716,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_lf-24e88214846e/summary.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795758538.0018253, "out": "discogs.npy", "n": 22627, "tokens": 1391755, "cost_usd": 0.027835}
   2 {"ts": 1795758550.2585576, "out": "lastfm.npy", "n": 9865, "tokens": 317565, "cost_usd": 0.006351}
   3 {"ts": 1795758557.6651456, "out": "musicbrainz.npy", "n": 4763, "tokens": 258411, "cost_usd": 0.005168}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/logs/sc.txt (5 lines)>>>
   1 {
   2  "ok": true,
   3  "problems": [],
   4  "warnings": []
   5 }
<<<END FILE work/logs/sc.txt>>>
<<<FILE work/taxonomy_coverage.csv (19 lines)>>>
   1 source,attribute,raw_non_null,non_null
   2 discogs,name,22627,22627
   3 discogs,artist,22627,22627
   4 discogs,release-date,20393,20393
   5 discogs,release-country,22027,22027
   6 discogs,label,22627,22627
   7 discogs,genre,22627,22466
   8 discogs,tracks,22627,22627
   9 discogs,duration,22627,12892
  10 lastfm,name,9865,9865
  11 lastfm,artist,9865,9865
  12 lastfm,tracks,9865,4602
  13 lastfm,duration,4635,4552
  14 musicbrainz,name,4763,4763
  15 musicbrainz,artist,4763,4763
  16 musicbrainz,release-date,4450,4450
  17 musicbrainz,release-country,4015,4015
  18 musicbrainz,tracks,4763,4763
  19 musicbrainz,duration,4763,4276
<<<END FILE work/taxonomy_coverage.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 42,519,424 bytes; CSV, 1,567,756 data rows; header: id1,id2
submission/correspondences.csv: 238,571 bytes; CSV, 6,714 data rows; header: id1,id2,score
submission/fused.csv: 9,469,290 bytes; CSV, 31,292 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 7,923,393 bytes; CSV, 198,592 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 59,317,629 bytes; CSV, 1,567,756 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,413,618 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,809,459 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,558,542 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,537,551 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/lf_dg-8b562e90b22d/active_labels_latest.csv: 170,253 bytes; CSV, 1,586 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dg-8b562e90b22d/faiss_candidates.csv: 4,506,211 bytes; CSV, 74,880 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lf_dg-8b562e90b22d/labels_final.csv: 161,008 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dg-8b562e90b22d/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lf_dg-8b562e90b22d/prefiltered_left.csv: 737,982 bytes; CSV, 3,744 data rows; header: id,name,artist,duration,tracks
work/adl/runs/lf_dg-8b562e90b22d/prefiltered_left.npy: 3,833,984 bytes; binary (.npy), not opened
work/adl/runs/lf_dg-8b562e90b22d/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lf_dg-8b562e90b22d/right_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lf_dg-8b562e90b22d/left_schema_map.json (shown once)
work/adl/runs/lf_dg-8b562e90b22d/seed_labels.csv: 7,358 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lf_dg-8b562e90b22d/seed_labels_internal.csv: 4,642 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_dg-6f14bbfc9a34/active_labels_latest.csv: 199,678 bytes; CSV, 1,853 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dg-6f14bbfc9a34/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dg-8b562e90b22d/entity_definition.txt (shown once)
work/adl/runs/mb_dg-6f14bbfc9a34/faiss_candidates.csv: 4,140,157 bytes; CSV, 68,280 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_dg-6f14bbfc9a34/labels_final.csv: 161,795 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dg-6f14bbfc9a34/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_dg-6f14bbfc9a34/prefiltered_left.csv: 905,782 bytes; CSV, 3,414 data rows; header: id,name,artist,date,country,duration,tracks
work/adl/runs/mb_dg-6f14bbfc9a34/prefiltered_left.npy: 3,496,064 bytes; binary (.npy), not opened
work/adl/runs/mb_dg-6f14bbfc9a34/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb_dg-6f14bbfc9a34/right_schema_map.json: 131 bytes; the same bytes as work/adl/runs/mb_dg-6f14bbfc9a34/left_schema_map.json (shown once)
work/adl/runs/mb_dg-6f14bbfc9a34/seed_labels.csv: 7,307 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_dg-6f14bbfc9a34/seed_labels_internal.csv: 4,585 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_lf-24e88214846e/active_labels_latest.csv: 190,565 bytes; CSV, 1,791 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lf-24e88214846e/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dg-8b562e90b22d/entity_definition.txt (shown once)
work/adl/runs/mb_lf-24e88214846e/faiss_candidates.csv: 3,869,700 bytes; CSV, 65,900 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_lf-24e88214846e/labels_final.csv: 190,565 bytes; the same bytes as work/adl/runs/mb_lf-24e88214846e/active_labels_latest.csv (shown once)
work/adl/runs/mb_lf-24e88214846e/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-24e88214846e/left_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lf_dg-8b562e90b22d/left_schema_map.json (shown once)
work/adl/runs/mb_lf-24e88214846e/prefiltered_left.csv: 873,708 bytes; CSV, 3,295 data rows; header: id,name,artist,date,country,duration,tracks
work/adl/runs/mb_lf-24e88214846e/prefiltered_left.npy: 3,374,208 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-24e88214846e/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-24e88214846e/right_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lf_dg-8b562e90b22d/left_schema_map.json (shown once)
work/adl/runs/mb_lf-24e88214846e/seed_labels.csv: 7,086 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_lf-24e88214846e/seed_labels_internal.csv: 4,522 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/candidates.pkl: 31,546,965 bytes; binary (.pkl), not opened
work/edges.pkl: 286,293 bytes; binary (.pkl), not opened
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/features.pkl: 413,890,421 bytes; binary (.pkl), not opened
work/lab/discogs.csv: 6,647,776 bytes; CSV, 22,627 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/lab/lastfm.csv: 1,340,542 bytes; CSV, 9,865 data rows; header: id,name,artist,duration,tracks
work/lab/musicbrainz.csv: 1,215,627 bytes; CSV, 4,763 data rows; header: id,name,artist,date,country,duration,tracks
work/labels/lf_dg.csv: 161,008 bytes; the same bytes as work/adl/runs/lf_dg-8b562e90b22d/labels_final.csv (shown once)
work/labels/lf_dg_train.csv: 96,541 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/lf_dg_val.csv: 64,550 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_dg.csv: 161,795 bytes; the same bytes as work/adl/runs/mb_dg-6f14bbfc9a34/labels_final.csv (shown once)
work/labels/mb_dg_train.csv: 97,257 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_dg_val.csv: 64,621 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_lf.csv: 190,565 bytes; the same bytes as work/adl/runs/mb_lf-24e88214846e/active_labels_latest.csv (shown once)
work/labels/mb_lf_train.csv: 113,950 bytes; CSV, 1,074 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_lf_val.csv: 76,698 bytes; CSV, 717 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/own_val.csv: 61,413 bytes; CSV, 1,894 data rows; header: id1,id2,label
work/labels/teacher_val.csv: 61,596 bytes; CSV, 1,894 data rows; header: id1,id2,label
work/logs/eval_final.txt: 3,541 bytes; text, 126 lines
work/logs/eval_own.txt: 3,992 bytes; text, 130 lines
work/logs/eval_teacher.txt: 4,004 bytes; text, 130 lines
work/logs/lf_dg.log: 2,749 bytes; text, 59 lines
work/logs/mb_dg.log: 2,847 bytes; text, 61 lines
work/logs/mb_lf.log: 2,756 bytes; text, 59 lines
work/membership.pkl: 1,442,814 bytes; binary (.pkl), not opened
work/metrics_log.jsonl: 18,048 bytes; text, 11 lines
work/model.txt: 525,853 bytes; text, 5,873 lines
work/norm/discogs.pkl: 7,922,106 bytes; binary (.pkl), not opened
work/norm/lastfm.pkl: 1,617,899 bytes; binary (.pkl), not opened
work/norm/musicbrainz.pkl: 1,572,170 bytes; binary (.pkl), not opened
work/pair_scores.csv: 56,182,108 bytes; CSV, 1,567,756 data rows; header: id1,id2,score
work/val_scored.pkl: 586,870 bytes; binary (.pkl), not opened