The files of workspace/work/ and workspace/submission/ as the run left them (145 files; pylibs/, bin/ and __pycache__/ left out). 39 files follow in full, each line with its number; then one line of facts per other file (106).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from cached artifacts
   3 # (work/emb/*.npy embeddings, work/model.pkl matcher). No network, no training.
   4 set -euo pipefail
   5 cd "$(dirname "$0")/.."
   6 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   7 export PYTHONPATH="$(pwd)/work/pylibs:${PYTHONPATH:-}"
   8 mkdir -p submission
   9 $PY work/prep.py        # schema mapping + normalization
  10 $PY work/block.py       # candidates
  11 $PY work/features.py    # pair features
  12 $PY work/match.py       # scored pairs (saved model)
  13 $PY work/fuse.py        # clustering, correspondences, membership, fused, provenance
<<<END FILE work/rebuild.sh>>>
<<<FILE work/block.py (82 lines)>>>
   1 """Stage 3: blocking. Union of kNN candidates from (a) text embeddings,
   2 (b) char-3gram TF-IDF over title+artist, (c) word TF-IDF over track lists.
   3 Writes submission/blocking/candidates.csv and work/cand.csv (with source pair)."""
   4 import json, os, re
   5 import numpy as np
   6 import pandas as pd
   7 from sklearn.feature_extraction.text import TfidfVectorizer
   8 from unidecode import unidecode
   9 
  10 W = os.path.dirname(os.path.abspath(__file__))
  11 ROOT = os.path.dirname(W)
  12 SUB = os.path.join(ROOT, 'submission')
  13 SRCS = ['discogs', 'lastfm', 'musicbrainz']
  14 PAIRS = [('musicbrainz', 'discogs'), ('lastfm', 'discogs'), ('musicbrainz', 'lastfm')]
  15 K = {'emb': 10, 'title': 10, 'tracks': 5}
  16 
  17 
  18 def key(s):
  19     s = unidecode(str(s)).lower()
  20     s = re.sub(r'\(\d+\)', ' ', s)
  21     return re.sub(r'[^a-z0-9]+', ' ', s).strip()
  22 
  23 
  24 def load():
  25     d = {}
  26     for s in SRCS:
  27         df = pd.read_csv(os.path.join(W, 'clean', s + '.csv'), dtype=str, keep_default_na=False)
  28         df['tkey'] = df['name'].map(key) + ' ' + df['artist'].map(key)
  29         df['trk'] = df['tracks'].map(lambda x: ' '.join(key(t) for t in json.loads(x)) if x else '')
  30         d[s] = df
  31     return d
  32 
  33 
  34 def topk(A, B, k, dense=False):
  35     """Indices of top-k columns of A@B.T per row (both L2-normalised)."""
  36     out_i, out_j = [], []
  37     for st in range(0, A.shape[0], 2000):
  38         S = A[st:st + 2000] @ B.T
  39         S = S if dense else S.toarray()
  40         idx = np.argpartition(-S, k, axis=1)[:, :k]
  41         val = np.take_along_axis(S, idx, 1)
  42         for r in range(idx.shape[0]):
  43             for c, v in zip(idx[r], val[r]):
  44                 if v > 0:
  45                     out_i.append(st + r); out_j.append(c)
  46     return out_i, out_j
  47 
  48 
  49 def main():
  50     d = load()
  51     emb = {s: np.load(os.path.join(W, 'emb', s + '.npy')) for s in SRCS}
  52     rows = []
  53     for a, b in PAIRS:
  54         A, B = d[a], d[b]
  55         meth = []
  56         ea, eb = emb[a], emb[b]
  57         for (x, y, flip) in [(ea, eb, False), (eb, ea, True)]:
  58             i, j = topk(x, y, K['emb'], dense=True)
  59             meth.append(('emb', (j, i) if flip else (i, j)))
  60         for col, k, kw in [('tkey', K['title'], dict(analyzer='char_wb', ngram_range=(3, 3), min_df=2, sublinear_tf=True)),
  61                            ('trk', K['tracks'], dict(analyzer='word', min_df=1, sublinear_tf=True))]:
  62             v = TfidfVectorizer(**kw).fit(pd.concat([A[col], B[col]]))
  63             xa, xb = v.transform(A[col]), v.transform(B[col])
  64             for (x, y, flip) in [(xa, xb, False), (xb, xa, True)]:
  65                 i, j = topk(x, y, k)
  66                 meth.append((col, (j, i) if flip else (i, j)))
  67         for m, (i, j) in meth:
  68             rows.append(pd.DataFrame({'id1': A.record_id.values[i], 'id2': B.record_id.values[j], 'pair': f'{a}-{b}', 'm': m}))
  69     c = pd.concat(rows)
  70     stat = c.groupby(['pair', 'm']).apply(lambda g: g[['id1', 'id2']].drop_duplicates().shape[0])
  71     print(stat)
  72     c = c.drop_duplicates(['id1', 'id2'])[['id1', 'id2', 'pair']]
  73     print(c.pair.value_counts())
  74     c.to_csv(os.path.join(W, 'cand.csv'), index=False)
  75     os.makedirs(os.path.join(SUB, 'blocking'), exist_ok=True)
  76     p = os.path.join(SUB, 'blocking', 'candidates.csv')
  77     c[['id1', 'id2']].to_csv(p + '.tmp', index=False)
  78     os.replace(p + '.tmp', p)
  79 
  80 
  81 if __name__ == '__main__':
  82     main()
<<<END FILE work/block.py>>>
<<<FILE work/exp_stage2.py (37 lines)>>>
   1 import os, sys, numpy as np, pandas as pd
   2 sys.path.insert(0, 'work')
   3 from train_matcher import attach, FEATS
   4 from sklearn.ensemble import HistGradientBoostingClassifier as H
   5 from sklearn.model_selection import StratifiedKFold
   6 from sklearn.metrics import precision_recall_fscore_support as prf
   7 F = pd.read_pickle('work/feats.pkl')
   8 tr = attach(pd.read_csv('work/labels_train.csv'), F).reset_index(drop=True)
   9 va = attach(pd.read_csv('work/labels_val.csv'), F).reset_index(drop=True)
  10 mk = lambda: H(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=10, l2_regularization=1.0, random_state=0)
  11 m1 = mk().fit(tr[FEATS], tr.label)
  12 F['p1'] = m1.predict_proba(F[FEATS])[:, 1]
  13 def ctx(df):
  14     for side in ['id1', 'id2']:
  15         g = df.groupby(side)['p1']
  16         top = g.transform('max'); 
  17         df[f'c_rank_{side}'] = g.rank(ascending=False, method='first')
  18         # best rival = second best if I am the best, else the best
  19         second = g.transform(lambda s: s.nlargest(2).iloc[-1] if len(s) > 1 else 0)
  20         df[f'c_rival_{side}'] = np.where(df['p1'] >= top, second, top)
  21     return df
  22 F = ctx(F)
  23 C = ['p1', 'c_rank_id1', 'c_rival_id1', 'c_rank_id2', 'c_rival_id2']
  24 def join(x):
  25     return x.drop(columns=[c for c in C if c in x]).merge(F[['id1', 'id2'] + C], on=['id1', 'id2'], how='left')
  26 tr2, va2 = join(tr), join(va)
  27 # OOF self-score for train
  28 oof = np.zeros(len(tr))
  29 for a, b in StratifiedKFold(5, shuffle=True, random_state=0).split(tr, tr.label):
  30     oof[b] = mk().fit(tr.loc[a, FEATS], tr.label[a]).predict_proba(tr.loc[b, FEATS])[:, 1]
  31 tr2['p1'] = oof
  32 for name, feats in [('stage1', FEATS), ('stage2', FEATS + C), ('stage2-ctxonly', ['pt'] + C)]:
  33     m = mk().fit(tr2[feats], tr2.label) if name != 'stage1' else m1
  34     p = m.predict_proba(va2[feats])[:, 1]
  35     best = max((prf(va2.label, p >= t, average='binary')[2], t) for t in np.arange(0.1, 0.9, 0.05))
  36     per = {k: round(prf(g.label, p[g.index] >= best[1], average='binary')[2], 3) for k, g in va2.groupby('pair')}
  37     print(name, 'F1 %.3f thr %.2f' % best, per)
<<<END FILE work/exp_stage2.py>>>
<<<FILE work/features.py (122 lines)>>>
   1 """Pairwise similarity features for every blocking candidate -> work/feats.parquet"""
   2 import json, os, re, sys
   3 import numpy as np
   4 import pandas as pd
   5 from rapidfuzz import fuzz
   6 from rapidfuzz.distance import Levenshtein
   7 
   8 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   9 from block import load, key, SRCS, W
  10 
  11 PT = {'musicbrainz-discogs': 0, 'lastfm-discogs': 1, 'musicbrainz-lastfm': 2}
  12 
  13 
  14 def abbr_sim(a, b):
  15     """Artist similarity that lets an initial ('r') match a full token ('ron')."""
  16     ta, tb = a.split(), b.split()
  17     if not ta or not tb:
  18         return np.nan
  19     if len(ta) > len(tb):
  20         ta, tb = tb, ta
  21     used, hit = set(), 0
  22     for t in ta:
  23         for j, u in enumerate(tb):
  24             if j in used:
  25                 continue
  26             if t == u or (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)):
  27                 used.add(j); hit += 1; break
  28     return hit / len(tb)
  29 
  30 
  31 def feats_for(c, d, emb):
  32     rec = {}
  33     for s in SRCS:
  34         df = d[s]
  35         tr = df['tracks'].map(lambda x: [key(t) for t in json.loads(x)] if x else [])
  36         rec[s] = pd.DataFrame({
  37             'n': df['name'].map(key).values, 'a': df['artist'].map(key).values,
  38             'date': df['release-date'].values, 'cty': df['release-country'].values,
  39             'prec': pd.to_numeric(df['date_prec'], errors='coerce').fillna(0).values,
  40             'dur': pd.to_numeric(df['duration'], errors='coerce').values,
  41             'tr': tr.values, 'idx': np.arange(len(df))}, index=df.record_id.values)
  42     out = []
  43     for pair, g in c.groupby('pair', sort=False):
  44         a, b = pair.split('-')
  45         A = rec[a].loc[g.id1.values].reset_index(drop=True)
  46         B = rec[b].loc[g.id2.values].reset_index(drop=True)
  47         f = pd.DataFrame({'id1': g.id1.values, 'id2': g.id2.values, 'pair': pair})
  48         f['pt'] = PT[pair]
  49         f['emb'] = np.einsum('ij,ij->i', emb[a][A.idx.values], emb[b][B.idx.values])
  50         n1, n2, a1, a2 = A.n.tolist(), B.n.tolist(), A.a.tolist(), B.a.tolist()
  51         f['t_ratio'] = [fuzz.ratio(x, y) for x, y in zip(n1, n2)]
  52         f['t_tsr'] = [fuzz.token_set_ratio(x, y) for x, y in zip(n1, n2)]
  53         f['t_tsort'] = [fuzz.token_sort_ratio(x, y) for x, y in zip(n1, n2)]
  54         f['t_part'] = [fuzz.partial_ratio(x, y) for x, y in zip(n1, n2)]
  55         f['t_eq'] = [float(x == y) for x, y in zip(n1, n2)]
  56         f['t_lev'] = [Levenshtein.distance(x, y) for x, y in zip(n1, n2)]
  57         f['a_ratio'] = [fuzz.ratio(x, y) for x, y in zip(a1, a2)]
  58         f['a_tsr'] = [fuzz.token_set_ratio(x, y) for x, y in zip(a1, a2)]
  59         f['a_abbr'] = [abbr_sim(x, y) for x, y in zip(a1, a2)]
  60         f['a_eq'] = [float(x == y) for x, y in zip(a1, a2)]
  61         d1, d2 = A.date.values, B.date.values
  62         both = (d1 != '') & (d2 != '')
  63         f['date_eq'] = np.where(both, (d1 == d2).astype(float), np.nan)
  64         y1 = pd.to_numeric(pd.Series(d1).str[:4], errors='coerce').values
  65         y2 = pd.to_numeric(pd.Series(d2).str[:4], errors='coerce').values
  66         f['year_diff'] = np.abs(y1 - y2)
  67         p1, p2 = A.prec.values, B.prec.values
  68         full = both & (p1 >= 10) & (p2 >= 10)
  69         mon = both & (p1 >= 7) & (p2 >= 7)
  70         f['date_eq'] = np.where(full, (d1 == d2).astype(float), np.nan)
  71         f['month_eq'] = np.where(mon, (pd.Series(d1).str[:7] == pd.Series(d2).str[:7]).values.astype(float), np.nan)
  72         f['md_eq'] = np.where(full, (pd.Series(d1).str[5:] == pd.Series(d2).str[5:]).values.astype(float), np.nan)
  73         dd = (pd.to_datetime(pd.Series(d1), errors='coerce') - pd.to_datetime(pd.Series(d2), errors='coerce')).dt.days.abs().values
  74         f['day_diff'] = np.where(full, dd, np.nan)
  75         f['prec_min'] = np.minimum(p1, p2)
  76         c1, c2 = A.cty.values, B.cty.values
  77         f['cty_eq'] = np.where((c1 != '') & (c2 != ''), (c1 == c2).astype(float), np.nan)
  78         du1, du2 = A.dur.values.astype(float), B.dur.values.astype(float)
  79         f['dur_abs'] = np.abs(du1 - du2)
  80         f['dur_rel'] = f['dur_abs'] / np.maximum(du1, du2)
  81         MARKET = {'Europe', 'UK & Europe', 'USA & Canada', 'UK, Europe & US', 'Scandinavia', 'Benelux', 'UK & US',
  82                   'Australasia', 'UK & Ireland', 'Australia & New Zealand', 'North America (inc Mexico)', 'Asia',
  83                   'South America', 'Africa', 'South East Asia', 'USA, Canada & UK', 'USA, Canada & Europe',
  84                   'France & Benelux', 'Germany, Austria, & Switzerland', 'Germany & Switzerland', 'UK & France',
  85                   'Singapore, Malaysia & Hong Kong'}
  86         f['cty_market'] = [float(x in MARKET or y in MARKET) for x, y in zip(c1, c2)]
  87         tj, tw, n1t, n2t, ft = [], [], [], [], []
  88         for x, y in zip(A.tr.values, B.tr.values):
  89             n1t.append(len(x)); n2t.append(len(y))
  90             if not x or not y:
  91                 tj.append(np.nan); tw.append(np.nan); ft.append(np.nan); continue
  92             sx, sy = set(x), set(y)
  93             tj.append(len(sx & sy) / len(sx | sy))
  94             wx, wy = set(' '.join(x).split()), set(' '.join(y).split())
  95             tw.append(len(wx & wy) / max(1, len(wx | wy)))
  96             ft.append(fuzz.ratio(x[0], y[0]))
  97         f['tr_jacc'] = tj; f['tr_wjacc'] = tw; f['tr_first'] = ft
  98         f['ntr1'] = n1t; f['ntr2'] = n2t
  99         f['ntr_diff'] = np.where((np.array(n1t) > 0) & (np.array(n2t) > 0), np.abs(np.array(n1t) - np.array(n2t)), np.nan)
 100         out.append(f)
 101     f = pd.concat(out, ignore_index=True)
 102     # context features: how this pair ranks among each record's candidates
 103     f['ta'] = f.t_tsr + f.a_tsr
 104     for side in ['id1', 'id2']:
 105         grp = f.groupby(side)
 106         f[f'rk_{side}'] = grp['ta'].rank(ascending=False, method='min')
 107         f[f'gap_{side}'] = grp['ta'].transform('max') - f['ta']
 108         f[f'nexact_{side}'] = grp['t_eq'].transform('sum')
 109     return f
 110 
 111 
 112 def main():
 113     d = load()
 114     emb = {s: np.load(os.path.join(W, 'emb', s + '.npy')) for s in SRCS}
 115     c = pd.read_csv(os.path.join(W, 'cand.csv'))
 116     f = feats_for(c, d, emb)
 117     f.to_pickle(os.path.join(W, 'feats.pkl'))
 118     print(f.shape)
 119 
 120 
 121 if __name__ == '__main__':
 122     main()
<<<END FILE work/features.py>>>
<<<FILE work/fuse.py (125 lines)>>>
   1 """Stage 5+6: clustering (source-exclusive greedy union) and fusion.
   2 Writes correspondences.csv, membership.csv, fused.csv, fusion/provenance.csv."""
   3 import json, os, sys
   4 import numpy as np
   5 import pandas as pd
   6 
   7 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   8 from block import W, SUB, SRCS, key
   9 
  10 ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
  11 PRIO = {'discogs': 0, 'musicbrainz': 1, 'lastfm': 2}   # least -> most noisy for text fields
  12 DUR_PRIO = {'discogs': 0, 'musicbrainz': 1, 'lastfm': 2}  # MB agrees with discogs far more often than lastfm
  13 
  14 
  15 def src_of(i):
  16     return 'discogs' if i.startswith('discogs_') else 'lastfm' if i.startswith('lastFM_') else 'musicbrainz'
  17 
  18 
  19 def write(df, rel):
  20     p = os.path.join(SUB, rel)
  21     os.makedirs(os.path.dirname(p), exist_ok=True)
  22     df.to_csv(p + '.tmp', index=False)
  23     os.replace(p + '.tmp', p)
  24 
  25 
  26 def cluster(S):
  27     """Greedy by descending score: accept an edge unless it would put two
  28     records of the same source into one cluster (each source lists one
  29     record per release)."""
  30     parent, srcs = {}, {}
  31 
  32     def find(x):
  33         while parent[x] != x:
  34             parent[x] = parent[parent[x]]; x = parent[x]
  35         return x
  36     acc = []
  37     E = S[S.decision == 1].sort_values(['score', 'id1', 'id2'], ascending=[False, True, True])
  38     for a, b, sc in zip(E.id1, E.id2, E.score):
  39         for x in (a, b):
  40             if x not in parent:
  41                 parent[x] = x; srcs[x] = {src_of(x)}
  42         ra, rb = find(a), find(b)
  43         if ra == rb:
  44             acc.append((a, b, sc)); continue
  45         if srcs[ra] & srcs[rb]:
  46             continue
  47         parent[rb] = ra; srcs[ra] |= srcs[rb]
  48         acc.append((a, b, sc))
  49     return pd.DataFrame(acc, columns=['id1', 'id2', 'score']), find, parent
  50 
  51 
  52 def pick(vals, prio):
  53     """vals: list of (source, record_id, value) with non-empty value."""
  54     vals = sorted(vals, key=lambda v: (prio[v[0]], v[1]))
  55     return vals[0] if vals else None
  56 
  57 
  58 def fuse_cluster(members, rec):
  59     out, prov = {}, {}
  60     for a in ['name', 'artist', 'release-country', 'label', 'genre', 'tracks']:
  61         v = pick([(s, r, rec[s].at[r, a]) for s, r in members if rec[s].at[r, a] != ''], PRIO)
  62         if v:
  63             out[a] = v[2]
  64             prov[a] = [r for s, r in members if rec[s].at[r, a] != '' and
  65                        (key(rec[s].at[r, a]) == key(v[2]) if a != 'tracks' else rec[s].at[r, a] == v[2])]
  66     # release-date: prefer a full-precision date that is not a Jan-01 year placeholder
  67     ds = [(s, r, rec[s].at[r, 'release-date'], int(rec[s].at[r, 'date_prec'] or 0)) for s, r in members
  68           if rec[s].at[r, 'release-date'] != '']
  69     if ds:
  70         def rank(x):
  71             s, r, d, pr = x
  72             full = pr == 10 and not d.endswith('-01-01')
  73             return (0 if full else 1 if pr == 10 else 2, PRIO[s], r)
  74         best = sorted(ds, key=rank)[0]
  75         out['release-date'] = best[2]
  76         prov['release-date'] = [x[1] for x in ds if x[2] == best[2]]
  77     # duration: value supported by two sources within 5 s, else source priority
  78     du = [(s, r, int(rec[s].at[r, 'duration'])) for s, r in members if rec[s].at[r, 'duration'] != '']
  79     if du:
  80         chosen = None
  81         for s, r, v in sorted(du, key=lambda x: (DUR_PRIO[x[0]], x[1])):
  82             if sum(abs(v - w) <= 5 for _, _, w in du) >= 2:
  83                 chosen = (s, r, v); break
  84         if chosen is None:
  85             chosen = sorted(du, key=lambda x: (DUR_PRIO[x[0]], x[1]))[0]
  86         out['duration'] = str(chosen[2])
  87         prov['duration'] = [r for s, r, w in du if abs(w - chosen[2]) <= 5]
  88     return out, prov
  89 
  90 
  91 def main():
  92     rec = {s: pd.read_csv(os.path.join(W, 'clean', s + '.csv'), dtype=str, keep_default_na=False).set_index('record_id', drop=False)
  93            for s in SRCS}
  94     S = pd.read_pickle(os.path.join(W, 'scored.pkl'))
  95     acc, find, parent = cluster(S)
  96     write(acc, 'correspondences.csv')
  97     groups = {}
  98     for s in SRCS:
  99         for r in rec[s].index:
 100             root = find(r) if r in parent else r
 101             groups.setdefault(root, []).append((s, r))
 102     mem, fused, prov = [], [], []
 103     for root, members in groups.items():
 104         members = sorted(members, key=lambda m: (PRIO[m[0]], m[1]))
 105         cid = members[0][1]
 106         for s, r in members:
 107             mem.append((r, s, cid))
 108         out, pv = fuse_cluster(members, rec)
 109         row = {'_id': cid}
 110         row.update({a: out.get(a, '') for a in ATTRS})
 111         fused.append(row)
 112         for a, ids in pv.items():
 113             prov.append((cid, a, '|'.join(ids)))
 114     mem = pd.DataFrame(mem, columns=['record_id', 'source', 'cluster_id'])
 115     fused = pd.DataFrame(fused, columns=['_id'] + ATTRS)
 116     sizes = mem.groupby('cluster_id').size()
 117     print('accepted edges', len(acc), 'clusters', len(fused), 'size dist', sizes.value_counts().sort_index().to_dict())
 118     print('source combos', mem.groupby('cluster_id').source.apply(lambda x: '+'.join(sorted(x))).value_counts().to_dict())
 119     write(mem, 'membership.csv')
 120     write(fused, 'fused.csv')
 121     write(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), 'fusion/provenance.csv')
 122 
 123 
 124 if __name__ == '__main__':
 125     main()
<<<END FILE work/fuse.py>>>
<<<FILE work/match.py (23 lines)>>>
   1 """Stage 4: score every candidate with the saved matcher -> submission/matching/scored_pairs.csv"""
   2 import os, pickle, sys
   3 import pandas as pd
   4 
   5 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   6 from block import W, SUB
   7 
   8 
   9 def main():
  10     M = pickle.load(open(os.path.join(W, 'model.pkl'), 'rb'))
  11     F = pd.read_pickle(os.path.join(W, 'feats.pkl'))
  12     F['score'] = M['model'].predict_proba(F[M['feats']])[:, 1].round(6)
  13     F['decision'] = (F.score >= M['thr']).astype(int)
  14     print('threshold', M['thr'], F.groupby('pair').decision.sum().to_dict())
  15     F[['id1', 'id2', 'pair', 'score', 'decision']].to_pickle(os.path.join(W, 'scored.pkl'))
  16     os.makedirs(os.path.join(SUB, 'matching'), exist_ok=True)
  17     p = os.path.join(SUB, 'matching', 'scored_pairs.csv')
  18     F[['id1', 'id2', 'score', 'decision']].to_csv(p + '.tmp', index=False)
  19     os.replace(p + '.tmp', p)
  20 
  21 
  22 if __name__ == '__main__':
  23     main()
<<<END FILE work/match.py>>>
<<<FILE work/prep.py (182 lines)>>>
   1 """Stage 1+2: schema mapping and normalization.
   2 
   3 Writes submission/sm_mapping.csv, submission/normalization/<source>.csv and
   4 work/clean/<source>.csv (normalized values + comparison helpers for matching).
   5 """
   6 import ast, json, os, re, sys
   7 import pandas as pd
   8 import ftfy
   9 
  10 W = os.path.dirname(os.path.abspath(__file__))
  11 ROOT = os.path.dirname(W)
  12 DATA = os.path.join(ROOT, 'task/input/data')
  13 SUB = os.path.join(ROOT, 'submission')
  14 ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
  15 
  16 MAPPING = {
  17     'discogs': {'rec_uid': 'id', 'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date',
  18                 'origin_loc': 'release-country', 'duration': 'duration', 'imprint': 'label',
  19                 'category': 'genre', 'tracks_track-name': 'tracks'},
  20     'lastfm': {'item_code': 'id', 'album_title': 'name', 'band': 'artist', 'album_length': 'duration',
  21                'tracks_track-name': 'tracks'},
  22     'musicbrainz': {'Attribute_1': 'id', 'Attribute_2': 'name', 'Attribute_3': 'artist',
  23                     'Attribute_4': 'release-date', 'Attribute_5': 'release-country',
  24                     'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
  25 }
  26 
  27 # discogs short country names -> the ISO-3166 long names musicbrainz (and the schema examples) use
  28 COUNTRY = {
  29     'UK': 'United Kingdom of Great Britain and Northern Ireland',
  30     'US': 'United States of America', 'USA': 'United States of America',
  31     'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
  32     'North Korea': "Korea, Democratic People's Republic of",
  33     'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Bolivia': 'Bolivia, Plurinational State of',
  34     'Venezuela': 'Venezuela, Bolivarian Republic of', 'Taiwan': 'Taiwan, Province of China',
  35     'Trinidad & Tobago': 'Trinidad and Tobago', 'Iran': 'Iran, Islamic Republic of',
  36     'Vietnam': 'Viet Nam', 'Syria': 'Syrian Arab Republic', 'Tanzania': 'Tanzania, United Republic of',
  37 }
  38 
  39 # discogs genres -> Genre Name of the (exhaustive) taxonomy
  40 GENRE = {
  41     'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Funk / Soul': 'R&B / Soul',
  42     'Hip Hop': 'Hip Hop / Rap', 'Folk, World, & Country': 'Folk', 'Jazz': 'Jazz', 'Classical': 'Classical',
  43     'Reggae': 'Reggae / Dub', 'Blues': 'Blues', 'Stage & Screen': 'Soundtrack / Score',
  44     'Latin': 'World Music', 'Brass & Military': 'Classical',
  45     # 'Non-Music', "Children's": no faithful taxonomy class -> left missing
  46 }
  47 
  48 
  49 def fix(s):
  50     if not isinstance(s, str):
  51         return ''
  52     s = ftfy.fix_text(s)
  53     return re.sub(r'\s+', ' ', s).strip()
  54 
  55 
  56 def parse_tracks(s):
  57     if not isinstance(s, str) or not s.strip():
  58         return []
  59     try:
  60         v = ast.literal_eval(s)
  61     except Exception:
  62         v = [s]
  63     out = []
  64     for t in v:
  65         t = fix(str(t))
  66         if t:
  67             out.append(t)
  68     return out
  69 
  70 
  71 def norm_date(s):
  72     s = fix(s)
  73     if re.fullmatch(r'\d{4}', s):
  74         s = s + '-01-01'
  75     elif re.fullmatch(r'\d{4}-\d{2}', s):
  76         s = s + '-01'
  77     if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
  78         return ''
  79     if not ('1900-01-01' <= s <= '2016-12-31'):
  80         return ''
  81     return s
  82 
  83 
  84 def norm_dur(s):
  85     try:
  86         v = int(float(s))
  87     except Exception:
  88         return ''
  89     return str(v) if 1 <= v <= 86400 else ''
  90 
  91 
  92 def clean_lastfm_name(name, band):
  93     n = fix(name)
  94     n = re.sub(r'\*popular\*|\[explicit\]|^- new -', ' ', n, flags=re.I)
  95     n = re.sub(r'\s+', ' ', n).strip()
  96     # "Artist - Title" prefix (raw has a double space after the dash)
  97     m = re.match(r'^(.{1,80}?) - (.+)$', n)
  98     if m and re.search(r' -  ', fix_keep(name)):
  99         n = m.group(2).strip()
 100     return n
 101 
 102 
 103 def fix_keep(s):
 104     return ftfy.fix_text(s) if isinstance(s, str) else ''
 105 
 106 
 107 def clean_mb_name(n):
 108     n = fix(n)
 109     return re.sub(r'\s*\((orig\.|album|release)\)\s*$', '', n, flags=re.I).strip()
 110 
 111 
 112 def clean_mb_artist(a):
 113     a = fix(a)
 114     a = re.sub(r'\s*\(and others\)', '', a)
 115     a = re.sub(r'\s+feat\.?\s*$', '', a).strip()
 116     the = False
 117     if re.search(r', The$', a):
 118         a = a[:-5].strip(); the = True
 119     parts = [p.strip() for p in a.split(',')]
 120     if len(parts) == 2 and parts[1] and len(parts[1].split()) <= 3:
 121         a = parts[1] + ' ' + parts[0]
 122     if the:
 123         a = 'The ' + a
 124     return a
 125 
 126 
 127 def primary_genre(c):
 128     for g in fix(c).split('|'):
 129         if g.strip() in GENRE:
 130             return GENRE[g.strip()]
 131     return ''
 132 
 133 
 134 def load(src):
 135     df = pd.read_csv(os.path.join(DATA, src + '.csv'), dtype=str, keep_default_na=False)
 136     m = MAPPING[src]
 137     out = pd.DataFrame({'record_id': df[[k for k, v in m.items() if v == 'id'][0]]})
 138     col = {v: k for k, v in m.items()}
 139     g = lambda a: df[col[a]] if a in col else pd.Series([''] * len(df))
 140     if src == 'lastfm':
 141         out['name'] = [clean_lastfm_name(n, b) for n, b in zip(df['album_title'], df['band'])]
 142         out['artist'] = g('artist').map(fix)
 143     elif src == 'musicbrainz':
 144         out['name'] = g('name').map(clean_mb_name)
 145         out['artist'] = g('artist').map(clean_mb_artist)
 146     else:
 147         out['name'] = g('name').map(fix)
 148         out['artist'] = g('artist').map(fix)
 149     out['release-date'] = g('release-date').map(norm_date)
 150     out['date_prec'] = g('release-date').map(lambda x: len(fix(x)))
 151     out['release-country'] = g('release-country').map(fix).map(lambda c: COUNTRY.get(c, c))
 152     out['label'] = g('label').map(fix)
 153     out['genre'] = g('genre').map(primary_genre)
 154     tr = g('tracks').map(parse_tracks)
 155     out['tracks'] = tr.map(lambda t: json.dumps(t, ensure_ascii=False) if t else '')
 156     out['duration'] = g('duration').map(norm_dur)
 157     return out
 158 
 159 
 160 def main():
 161     os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)
 162     os.makedirs(os.path.join(W, 'clean'), exist_ok=True)
 163     rows = []
 164     for src, m in MAPPING.items():
 165         for k, v in m.items():
 166             rows.append((src, k, 'target', v, 1.0))
 167     p = os.path.join(SUB, 'sm_mapping.csv')
 168     pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score']).to_csv(p + '.tmp', index=False)
 169     os.replace(p + '.tmp', p)
 170     cov = []
 171     for src in MAPPING:
 172         out = load(src)
 173         p = os.path.join(SUB, 'normalization', src + '.csv')
 174         out[['record_id'] + ATTRS].to_csv(p + '.tmp', index=False)
 175         os.replace(p + '.tmp', p)
 176         out.to_csv(os.path.join(W, 'clean', src + '.csv'), index=False)
 177         cov.append((src, 'genre', (out.genre != '').sum()))
 178         print(src, len(out), {a: int((out[a] != '').sum()) for a in ATTRS})
 179 
 180 
 181 if __name__ == '__main__':
 182     main()
<<<END FILE work/prep.py>>>
<<<FILE work/train_matcher.py (97 lines)>>>
   1 """Train the pairwise matcher (NOT part of rebuild.sh). Uses the train split of
   2 our LLM-teacher labels, picks the threshold on the validation split, and saves
   3 work/model.pkl. Labels: work/labels_train.csv / work/labels_val.csv."""
   4 import os, pickle, sys
   5 import numpy as np
   6 import pandas as pd
   7 from sklearn.ensemble import HistGradientBoostingClassifier
   8 from sklearn.metrics import precision_recall_fscore_support
   9 
  10 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  11 from block import load, SRCS, W
  12 from features import feats_for
  13 
  14 FEATS = ['pt', 'emb', 't_ratio', 't_tsr', 't_tsort', 't_part', 't_eq', 't_lev', 'a_ratio', 'a_tsr', 'a_abbr', 'a_eq',
  15          'date_eq', 'year_diff', 'md_eq', 'month_eq', 'day_diff', 'prec_min', 'cty_eq', 'cty_market', 'dur_abs', 'dur_rel', 'tr_jacc', 'tr_wjacc', 'tr_first',
  16          'ntr1', 'ntr2', 'ntr_diff', 'rk_id1', 'gap_id1', 'nexact_id1', 'rk_id2', 'gap_id2', 'nexact_id2']
  17 
  18 
  19 def src_of(i):
  20     return 'discogs' if i.startswith('discogs_') else 'lastfm' if i.startswith('lastFM_') else 'musicbrainz'
  21 
  22 
  23 ORDER = {'musicbrainz': 0, 'lastfm': 1, 'discogs': 2}
  24 
  25 
  26 def orient(df):
  27     """id1 from the earlier source of (musicbrainz, lastfm, discogs)."""
  28     s1, s2 = df.id1.map(src_of), df.id2.map(src_of)
  29     sw = s1.map(ORDER) > s2.map(ORDER)
  30     df.loc[sw, ['id1', 'id2']] = df.loc[sw, ['id2', 'id1']].values
  31     df['pair'] = df.id1.map(src_of) + '-' + df.id2.map(src_of)
  32     return df
  33 
  34 
  35 def attach(lab, F):
  36     """Features for labelled pairs: from the candidate feature table where
  37     available (keeps context features consistent), else computed directly."""
  38     lab = orient(lab.copy())
  39     m = lab.merge(F, on=['id1', 'id2', 'pair'], how='left', indicator=True)
  40     miss = m[m._merge == 'left_only'][['id1', 'id2', 'pair', 'label']]
  41     m = m[m._merge == 'both'].drop(columns='_merge')
  42     m['in_cand'] = 1
  43     if len(miss):
  44         d = load(); emb = {s: np.load(os.path.join(W, 'emb', s + '.npy')) for s in SRCS}
  45         fm = feats_for(miss[['id1', 'id2', 'pair']], d, emb)
  46         # context features for out-of-candidate pairs are unknown
  47         for c in ['rk_id1', 'gap_id1', 'nexact_id1', 'rk_id2', 'gap_id2', 'nexact_id2']:
  48             fm[c] = np.nan
  49         fm = fm.merge(miss, on=['id1', 'id2', 'pair'])
  50         fm['in_cand'] = 0
  51         m = pd.concat([m, fm], ignore_index=True)
  52     return m
  53 
  54 
  55 def main():
  56     F = pd.read_pickle(os.path.join(W, 'feats.pkl'))
  57     tr = attach(pd.read_csv(os.path.join(W, 'labels_train.csv')), F)
  58     va = attach(pd.read_csv(os.path.join(W, 'labels_val.csv')), F)
  59     print('train', tr.label.value_counts().to_dict(), 'val', va.label.value_counts().to_dict())
  60     print('labelled positives inside candidates (optimistic):', tr[tr.label == 1].in_cand.mean(), va[va.label == 1].in_cand.mean())
  61     clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
  62                                          min_samples_leaf=10, l2_regularization=1.0, random_state=0)
  63     clf.fit(tr[FEATS], tr.label)
  64     va = va.reset_index(drop=True)
  65     va['p'] = clf.predict_proba(va[FEATS])[:, 1]
  66     best = None
  67     for t in np.arange(0.1, 0.95, 0.05):
  68         p, r, f, _ = precision_recall_fscore_support(va.label, va.p >= t, average='binary', zero_division=0)
  69         print(f'thr {t:.2f} P {p:.3f} R {r:.3f} F1 {f:.3f}')
  70         if best is None or f > best[1]:
  71             best = (t, f)
  72     for pair, g in va.groupby('pair'):
  73         p, r, f, _ = precision_recall_fscore_support(g.label, g.p >= best[0], average='binary', zero_division=0)
  74         print(pair, len(g), int(g.label.sum()), f'P {p:.3f} R {r:.3f} F1 {f:.3f}')
  75     va.to_csv(os.path.join(W, 'val_scored.csv'), index=False)
  76     # threshold after source-exclusive greedy clustering, judged on val labels
  77     from fuse import cluster
  78     F['score'] = clf.predict_proba(F[FEATS])[:, 1]
  79     vk = set(zip(va.id1, va.id2))
  80     best2 = None
  81     for t in [0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6]:
  82         acc, find, parent = cluster(F.assign(decision=(F.score >= t).astype(int)))
  83         same = [find(a) == find(b) if a in parent and b in parent else False for a, b in zip(va.id1, va.id2)]
  84         pr = np.array(same)
  85         p, r, f, _ = precision_recall_fscore_support(va.label, pr, average='binary', zero_division=0)
  86         per = {pair: round(precision_recall_fscore_support(g.label, pr[g.index], average='binary', zero_division=0)[2], 3)
  87                for pair, g in va.reset_index(drop=True).groupby('pair')}
  88         print(f'clustered thr {t:.2f} P {p:.3f} R {r:.3f} F1 {f:.3f}', per, 'edges', len(acc))
  89         if best2 is None or f > best2[1]:
  90             best2 = (t, f)
  91     best = best2
  92     pickle.dump({'model': clf, 'feats': FEATS, 'thr': float(best[0])}, open(os.path.join(W, 'model.pkl'), 'wb'))
  93     print('saved threshold', best)
  94 
  95 
  96 if __name__ == '__main__':
  97     main()
<<<END FILE work/train_matcher.py>>>
<<<FILE submission/report.md (110 lines)>>>
   1 # Music release integration — method report
   2 
   3 Sources: discogs (22,627), lastfm (9,865), musicbrainz (4,763). Entity = one specific
   4 issue of a release. `work/rebuild.sh` regenerates every file from cached embeddings
   5 (`work/emb/*.npy`) and the saved matcher (`work/model.pkl`):
   6 `prep.py → block.py → features.py → match.py → fuse.py`.
   7 
   8 ## 1. Schema matching (`work/prep.py`)
   9 Rule-based, using the source metadata descriptions plus inspected values (score 1.0).
  10 discogs: rec_uid→id, title_str→name, performer→artist, pub_dt→release-date,
  11 origin_loc→release-country, duration, imprint→label, category→genre,
  12 tracks_track-name→tracks. lastfm: item_code, album_title, band, album_length→duration,
  13 tracks. musicbrainz: Attribute_1..6, 9 (id, name, artist, date, country, duration, tracks).
  14 
  15 ## 2. Normalization (`work/prep.py`)
  16 - All text: mojibake repair with `ftfy`, whitespace collapsed.
  17 - lastfm names: removed the injected tags `*popular*`, `[explicit]`, leading `- new -`,
  18   and the `Artist -  ` prefix. MusicBrainz names: removed the trailing `(orig.)`, `(album)`
  19   and `(release)` tags. MusicBrainz artists: `Beatles, The`→`The Beatles`,
  20   `Garnier, Laurent`→`Laurent Garnier`, and dropped `(and others)` and a trailing `feat.`.
  21   Discogs `(n)` disambiguators are kept: they are native Discogs values.
  22 - Dates: `YYYY`→`YYYY-01-01` and `YYYY-MM`→`YYYY-MM-01`. Dates outside 1900–2016 are
  23   dropped. The original precision is kept separately (`date_prec`) for matching and fusion.
  24 - Country: Discogs short names are mapped to the ISO long names used by MusicBrainz and the
  25   schema (UK→United Kingdom of Great Britain and Northern Ireland, Russia→Russian
  26   Federation, South Korea→Korea, Republic of, …). Release-market labels (Europe,
  27   UK & Europe, …) are kept as they are.
  28 - Genre (exhaustive taxonomy, column `Genre Name`): the first Discogs genre that has a
  29   taxonomy equivalent is used: Electronic→Electronic / Dance, Funk / Soul→R&B / Soul,
  30   Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub, Stage & Screen→Soundtrack / Score,
  31   Folk, World, & Country→Folk, Latin→World Music, Brass & Military→Classical, and
  32   Rock, Pop, Jazz, Blues and Classical map to themselves. Non-Music and Children's are left
  33   empty because no taxonomy class fits. 146 records get no genre.
  34 - Duration: integer seconds; 0 is treated as missing. Tracks: a JSON list with empty
  35   entries removed.
  36 
  37 ## 3. Blocking (`work/block.py`)
  38 Within each source pair, the union of k-nearest neighbours in both directions over three
  39 representations:
  40 - OpenAI text-embedding-3-small (title, artist, tracks), k=10;
  41 - character 3-gram TF-IDF of title+artist, k=10;
  42 - word TF-IDF of the track list, k=5.
  43 
  44 Candidates: 1,410,790 (mb–dc 547,710; lf–dc 611,944; mb–lf 251,136). Every
  45 teacher-labelled positive (1,742) falls inside the candidate set. This is an optimistic
  46 check, not pair completeness.
  47 
  48 ## 4. Matching (`work/features.py`, `work/train_matcher.py`, `work/match.py`)
  49 - **Labels:** from the LLM labelling service, five runs over all three source pairs. A
  50   first MB–Discogs run was **discarded**: its CSV showed year-only Discogs dates as
  51   `YYYY-01-01`, and that misled the teacher into "different issue" verdicts. It was
  52   re-run with the raw dates. After removing 133 conflicting duplicates, 8,486 labelled
  53   pairs remain (1,742 positive), split into disjoint train and validation sets
  54   (`scripts/eval_self.py split`).
  55 - **Features:**
  56   - title: fuzzy ratio, token-set, token-sort, partial, exact and Levenshtein;
  57   - artist: fuzzy scores plus an initial-aware match for lastfm's `R. Trent` style;
  58   - embedding cosine;
  59   - dates, aware of precision: full-date equality, month equality, day difference, year
  60     difference, minimum precision;
  61   - country: equality and a release-market flag;
  62   - duration: absolute and relative difference;
  63   - tracks: exact-set Jaccard, word Jaccard, first-track similarity, counts;
  64   - candidate context: rank and gap of title+artist similarity, number of exact-title
  65     candidates per record.
  66 - **Model:** sklearn HistGradientBoosting. The threshold (0.45) was chosen on the
  67   validation split after clustering. Pairwise validation F1: lf–dc 0.76, mb–dc 0.81,
  68   mb–lf 0.80. Accepted correspondences on validation: P 0.79, R 0.68, F1 0.73. These
  69   are committee-selected hard pairs, so precision is a lower bound and recall is
  70   optimistic.
  71 - **Tried and rejected:**
  72   - A second-stage model using the best rival candidate's score: no gain.
  73   - A rule rescuing mutual-best pairs that agree on content but disagree slightly on date:
  74     the teacher had rejected 95% of the 372 such pairs it labelled. This is consistent with
  75     the issue-level entity definition, so the rule was dropped.
  76 
  77 ## 5. Clustering (`work/fuse.py`)
  78 Accepted pairs (decision = 1) are processed by score, highest first. An edge is accepted
  79 unless it would put two records of the same source into one cluster, because each source
  80 lists one record per issue. Result: 5,107 accepted edges and 32,668 entities:
  81 
  82 | entities | count |
  83 |---|---|
  84 | singletons | 28,827 |
  85 | two-source | 3,095 |
  86 | three-source | 746 |
  87 
  88 `correspondences.csv` holds exactly the accepted edges.
  89 
  90 ## 6. Fusion (`work/fuse.py`)
  91 - name, artist, country, label, genre, tracks: source priority discogs > musicbrainz >
  92   lastfm. This order reflects the noise observed in each source: lastfm abbreviates
  93   artists and drops title words, MusicBrainz injects tags and has wrong values. Label and
  94   genre exist only in Discogs.
  95 - release-date: a full-precision date that is not a Jan-01 placeholder is preferred. After
  96   that, a full date, then a year-only date, each tie broken by source priority.
  97 - duration: a value supported within ±5 s by another member wins. Otherwise the priority
  98   is discogs > musicbrainz > lastfm, because on unambiguous pairs MusicBrainz agrees with
  99   Discogs far more often than lastfm does.
 100 - `fusion/provenance.csv` lists, for each fused value, the member records that support it.
 101 
 102 ## Known weaknesses
 103 - Teacher labels are noisy, especially for lastfm, which has no date or country. Different
 104   issues of an album often cannot be told apart from lastfm data, and the one-to-one
 105   constraint drops lastfm↔discogs pairs the teacher accepted for several issues.
 106 - The genre mapping of `Folk, World, & Country`→Folk and the choice of the first-listed
 107   genre as primary are judgement calls.
 108 - Year-only dates become `YYYY-01-01`, which may not equal the true calendar date.
 109 - No accuracy figure is available for fusion. Fill rates of fused.csv: release-date 69%,
 110   release-country 73%, label 69%, genre 69%, tracks 87%, duration 58%.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,target,id,1.0
   3 discogs,title_str,target,name,1.0
   4 discogs,performer,target,artist,1.0
   5 discogs,pub_dt,target,release-date,1.0
   6 discogs,origin_loc,target,release-country,1.0
   7 discogs,duration,target,duration,1.0
   8 discogs,imprint,target,label,1.0
   9 discogs,category,target,genre,1.0
  10 discogs,tracks_track-name,target,tracks,1.0
  11 lastfm,item_code,target,id,1.0
  12 lastfm,album_title,target,name,1.0
  13 lastfm,band,target,artist,1.0
  14 lastfm,album_length,target,duration,1.0
  15 lastfm,tracks_track-name,target,tracks,1.0
  16 musicbrainz,Attribute_1,target,id,1.0
  17 musicbrainz,Attribute_2,target,name,1.0
  18 musicbrainz,Attribute_3,target,artist,1.0
  19 musicbrainz,Attribute_4,target,release-date,1.0
  20 musicbrainz,Attribute_5,target,release-country,1.0
  21 musicbrainz,Attribute_6,target,duration,1.0
  22 musicbrainz,Attribute_9,target,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 6,
   3  "invocations_left": 6,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 2.3795,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 12.6205
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/27bd2b73c427.json (29 lines)>>>
   1 {
   2  "id": "27bd2b73c427",
   3  "left_csv": "work/lab/musicbrainz.csv",
   4  "right_csv": "work/lab/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "artist": "artist",
  12   "release_date": "release_date",
  13   "country": "country",
  14   "duration_s": "duration_s",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "title": "title",
  20   "artist": "artist",
  21   "release_date": "release_date",
  22   "country": "country",
  23   "duration_s": "duration_s",
  24   "tracks": "tracks"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 400,
  28  "run_name": "mb_dc"
  29 }
<<<END FILE work/adl/requests/27bd2b73c427.json>>>
<<<FILE work/adl/requests/32e2ab09a583.json (30 lines)>>>
   1 {
   2  "id": "32e2ab09a583",
   3  "left_csv": "work/lab2/musicbrainz.csv",
   4  "right_csv": "work/lab2/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "artist": "artist",
  12   "release_date": "release_date",
  13   "country": "country",
  14   "duration_s": "duration_s",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "title": "title",
  20   "artist": "artist",
  21   "release_date": "release_date",
  22   "country": "country",
  23   "duration_s": "duration_s",
  24   "tracks": "tracks"
  25  },
  26  "target_size": 2000,
  27  "target_positives": 600,
  28  "faiss_k": 30,
  29  "run_name": "mb_dc2"
  30 }
<<<END FILE work/adl/requests/32e2ab09a583.json>>>
<<<FILE work/adl/requests/4bcf8a5692fa.json (26 lines)>>>
   1 {
   2  "id": "4bcf8a5692fa",
   3  "left_csv": "work/lab/lastfm.csv",
   4  "right_csv": "work/lab2/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "artist": "artist",
  12   "duration_s": "duration_s",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "title",
  18   "artist": "artist",
  19   "duration_s": "duration_s",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 2000,
  23  "target_positives": 500,
  24  "faiss_k": 30,
  25  "run_name": "lf_dc2"
  26 }
<<<END FILE work/adl/requests/4bcf8a5692fa.json>>>
<<<FILE work/adl/requests/8983e0678ec9.json (26 lines)>>>
   1 {
   2  "id": "8983e0678ec9",
   3  "left_csv": "work/lab2/musicbrainz.csv",
   4  "right_csv": "work/lab/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "artist": "artist",
  12   "duration_s": "duration_s",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "title",
  18   "artist": "artist",
  19   "duration_s": "duration_s",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 2000,
  23  "target_positives": 500,
  24  "faiss_k": 30,
  25  "run_name": "mb_lf2"
  26 }
<<<END FILE work/adl/requests/8983e0678ec9.json>>>
<<<FILE work/adl/requests/abb27acae25b.json (25 lines)>>>
   1 {
   2  "id": "abb27acae25b",
   3  "left_csv": "work/lab/musicbrainz.csv",
   4  "right_csv": "work/lab/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "artist": "artist",
  12   "duration_s": "duration_s",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "title",
  18   "artist": "artist",
  19   "duration_s": "duration_s",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 400,
  24  "run_name": "mb_lf"
  25 }
<<<END FILE work/adl/requests/abb27acae25b.json>>>
<<<FILE work/adl/requests/cedfae658306.json (25 lines)>>>
   1 {
   2  "id": "cedfae658306",
   3  "left_csv": "work/lab/lastfm.csv",
   4  "right_csv": "work/lab/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "artist": "artist",
  12   "duration_s": "duration_s",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "title",
  18   "artist": "artist",
  19   "duration_s": "duration_s",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 400,
  24  "run_name": "lf_dc"
  25 }
<<<END FILE work/adl/requests/cedfae658306.json>>>
<<<FILE work/adl/responses/27bd2b73c427.json (56 lines)>>>
   1 {
   2  "id": "27bd2b73c427",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-27bd2b73c427/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.29687462000000003,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-27bd2b73c427/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-27bd2b73c427/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3537,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.743
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement duration_s 36%, tracks 58%, release_date 76%, country 88%, artist 96%, title 97%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "duration_s": 0.3624454148471616,
  38    "tracks": 0.584,
  39    "release_date": 0.7557471264367817,
  40    "country": 0.8805970149253731,
  41    "artist": 0.9573333333333334,
  42    "title": 0.9733333333333334
  43   }
  44  },
  45  "invocation": 2,
  46  "quota": {
  47   "invocations_used": 3,
  48   "invocations_left": 9,
  49   "max_invocations": 12,
  50   "quota_refunds_used": 0,
  51   "max_quota_refunds": 3,
  52   "teacher_spend_usd": 0.2969,
  53   "max_teacher_usd": 15.0,
  54   "teacher_usd_left": 14.7031
  55  }
  56 }
<<<END FILE work/adl/responses/27bd2b73c427.json>>>
<<<FILE work/adl/responses/32e2ab09a583.json (56 lines)>>>
   1 {
   2  "id": "32e2ab09a583",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc2-32e2ab09a583/labels_final.csv",
   6  "n_labeled": 2000,
   7  "n_positive": 500,
   8  "cost_usd": 0.5771642800000001,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab2/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc2-32e2ab09a583/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab2/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc2-32e2ab09a583/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3537,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.743
  29  },
  30  "clamped": {
  31   "target_positives": 500
  32  },
  33  "note": "target_positives clamped 600->500; label composition (n=500 positives scored): attribute agreement release_date 29%, duration_s 45%, tracks 62%, country 93%, title 96%, artist 98%",
  34  "label_composition": {
  35   "n_positives": 500,
  36   "agreement": {
  37    "release_date": 0.29375,
  38    "duration_s": 0.4492307692307692,
  39    "tracks": 0.618,
  40    "country": 0.9314159292035398,
  41    "title": 0.964,
  42    "artist": 0.976
  43   }
  44  },
  45  "invocation": 4,
  46  "quota": {
  47   "invocations_used": 4,
  48   "invocations_left": 8,
  49   "max_invocations": 12,
  50   "quota_refunds_used": 0,
  51   "max_quota_refunds": 3,
  52   "teacher_spend_usd": 1.4515,
  53   "max_teacher_usd": 15.0,
  54   "teacher_usd_left": 13.5485
  55  }
  56 }
<<<END FILE work/adl/responses/32e2ab09a583.json>>>
<<<FILE work/adl/responses/4bcf8a5692fa.json (51 lines)>>>
   1 {
   2  "id": "4bcf8a5692fa",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc2-4bcf8a5692fa/labels_final.csv",
   6  "n_labeled": 2940,
   7  "n_positive": 496,
   8  "cost_usd": 0.4794385400000001,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc2-4bcf8a5692fa/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab2/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc2-4bcf8a5692fa/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 3791,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.384
  29  },
  30  "label_composition": {
  31   "n_positives": 496,
  32   "agreement": {
  33    "duration_s": 0.1951219512195122,
  34    "tracks": 0.3438735177865613,
  35    "artist": 0.48588709677419356,
  36    "title": 0.7116935483870968
  37   }
  38  },
  39  "note": "label composition (n=496 positives scored): attribute agreement duration_s 20%, tracks 34%, artist 49%, title 71%",
  40  "invocation": 5,
  41  "quota": {
  42   "invocations_used": 6,
  43   "invocations_left": 6,
  44   "max_invocations": 12,
  45   "quota_refunds_used": 0,
  46   "max_quota_refunds": 3,
  47   "teacher_spend_usd": 2.3795,
  48   "max_teacher_usd": 15.0,
  49   "teacher_usd_left": 12.6205
  50  }
  51 }
<<<END FILE work/adl/responses/4bcf8a5692fa.json>>>
<<<FILE work/adl/responses/8983e0678ec9.json (51 lines)>>>
   1 {
   2  "id": "8983e0678ec9",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf2-8983e0678ec9/labels_final.csv",
   6  "n_labeled": 2731,
   7  "n_positive": 497,
   8  "cost_usd": 0.44865478000000003,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab2/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf2-8983e0678ec9/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf2-8983e0678ec9/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3359,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.705
  29  },
  30  "label_composition": {
  31   "n_positives": 497,
  32   "agreement": {
  33    "duration_s": 0.2779291553133515,
  34    "artist": 0.38028169014084506,
  35    "tracks": 0.6285714285714286,
  36    "title": 0.6800804828973843
  37   }
  38  },
  39  "note": "label composition (n=497 positives scored): attribute agreement duration_s 28%, artist 38%, tracks 63%, title 68%",
  40  "invocation": 6,
  41  "quota": {
  42   "invocations_used": 6,
  43   "invocations_left": 6,
  44   "max_invocations": 12,
  45   "quota_refunds_used": 0,
  46   "max_quota_refunds": 3,
  47   "teacher_spend_usd": 1.9001,
  48   "max_teacher_usd": 15.0,
  49   "teacher_usd_left": 13.0999
  50  }
  51 }
<<<END FILE work/adl/responses/8983e0678ec9.json>>>
<<<FILE work/adl/responses/abb27acae25b.json (54 lines)>>>
   1 {
   2  "id": "abb27acae25b",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-abb27acae25b/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.28180950000000005,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-abb27acae25b/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-abb27acae25b/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3359,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.705
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement artist 22%, duration_s 37%, title 77%, tracks 78%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "artist": 0.21866666666666668,
  38    "duration_s": 0.3745704467353952,
  39    "title": 0.768,
  40    "tracks": 0.7821782178217822
  41   }
  42  },
  43  "invocation": 1,
  44  "quota": {
  45   "invocations_used": 4,
  46   "invocations_left": 8,
  47   "max_invocations": 12,
  48   "quota_refunds_used": 0,
  49   "max_quota_refunds": 3,
  50   "teacher_spend_usd": 0.5787,
  51   "max_teacher_usd": 15.0,
  52   "teacher_usd_left": 14.4213
  53  }
  54 }
<<<END FILE work/adl/responses/abb27acae25b.json>>>
<<<FILE work/adl/responses/cedfae658306.json (54 lines)>>>
   1 {
   2  "id": "cedfae658306",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc-cedfae658306/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.29560216000000006,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc-cedfae658306/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc-cedfae658306/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 3791,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.384
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement duration_s 26%, artist 66%, tracks 66%, title 77%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "duration_s": 0.2625482625482625,
  38    "artist": 0.6586666666666666,
  39    "tracks": 0.6643598615916955,
  40    "title": 0.7653333333333333
  41   }
  42  },
  43  "invocation": 3,
  44  "quota": {
  45   "invocations_used": 4,
  46   "invocations_left": 8,
  47   "max_invocations": 12,
  48   "quota_refunds_used": 0,
  49   "max_quota_refunds": 3,
  50   "teacher_spend_usd": 0.8743,
  51   "max_teacher_usd": 15.0,
  52   "teacher_usd_left": 14.1257
  53  }
  54 }
<<<END FILE work/adl/responses/cedfae658306.json>>>
<<<FILE work/adl/runs/lf_dc-cedfae658306/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lf_dc-cedfae658306/entity_definition.txt>>>
<<<FILE work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "title", "artist": "artist", "duration_s": "duration_s", "tracks": "tracks"}
<<<END FILE work/adl/runs/lf_dc-cedfae658306/left_schema_map.json>>>
<<<FILE work/adl/runs/lf_dc-cedfae658306/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 718520,
   8     "completion_tokens": 696462,
   9     "total_tokens": 1414982,
  10     "seed_prompt_tokens": 285430,
  11     "seed_completion_tokens": 148368,
  12     "seed_total_tokens": 433798,
  13     "active_prompt_tokens": 433090,
  14     "active_completion_tokens": 548094,
  15     "active_total_tokens": 981184
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 718520,
  21     "completion_tokens": 696462,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lf_dc-cedfae658306/run_state.json>>>
<<<FILE work/adl/runs/lf_dc-cedfae658306/summary.json (50 lines)>>>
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
  12     "faiss_queries": 3791,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 75820,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 75820,
  22     "unique_pairs_after_cap": 75820,
  23     "source_pair_dedup_before": 75820,
  24     "source_pair_dedup_after": 75820,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 718520,
  31     "completion_tokens": 696462,
  32     "total_tokens": 1414982,
  33     "seed_prompt_tokens": 285430,
  34     "seed_completion_tokens": 148368,
  35     "seed_total_tokens": 433798,
  36     "active_prompt_tokens": 433090,
  37     "active_completion_tokens": 548094,
  38     "active_total_tokens": 981184
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 718520,
  44     "completion_tokens": 696462,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lf_dc-cedfae658306/summary.json>>>
<<<FILE work/adl/runs/lf_dc2-4bcf8a5692fa/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2940,
   4   "final_pos": 496,
   5   "final_neg": 2444,
   6   "token_usage": {
   7     "prompt_tokens": 1199183,
   8     "completion_tokens": 1112689,
   9     "total_tokens": 2311872,
  10     "seed_prompt_tokens": 420086,
  11     "seed_completion_tokens": 212742,
  12     "seed_total_tokens": 632828,
  13     "active_prompt_tokens": 779097,
  14     "active_completion_tokens": 899947,
  15     "active_total_tokens": 1679044
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1199183,
  21     "completion_tokens": 1112689,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lf_dc2-4bcf8a5692fa/run_state.json>>>
<<<FILE work/adl/runs/lf_dc2-4bcf8a5692fa/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2940,
   6   "final_pos": 496,
   7   "final_neg": 2444,
   8   "target_total": 2000,
   9   "target_pos": 500,
  10   "target_neg": 1500,
  11   "faiss": {
  12     "faiss_queries": 3791,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 30,
  16     "faiss_top_k": 28,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 113730,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 113730,
  22     "unique_pairs_after_cap": 113730,
  23     "source_pair_dedup_before": 113730,
  24     "source_pair_dedup_after": 113730,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1199183,
  31     "completion_tokens": 1112689,
  32     "total_tokens": 2311872,
  33     "seed_prompt_tokens": 420086,
  34     "seed_completion_tokens": 212742,
  35     "seed_total_tokens": 632828,
  36     "active_prompt_tokens": 779097,
  37     "active_completion_tokens": 899947,
  38     "active_total_tokens": 1679044
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1199183,
  44     "completion_tokens": 1112689,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lf_dc2-4bcf8a5692fa/summary.json>>>
<<<FILE work/adl/runs/mb_dc-27bd2b73c427/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "title", "artist": "artist", "release_date": "release_date", "country": "country", "duration_s": "duration_s", "tracks": "tracks"}
<<<END FILE work/adl/runs/mb_dc-27bd2b73c427/left_schema_map.json>>>
<<<FILE work/adl/runs/mb_dc-27bd2b73c427/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 658493,
   8     "completion_tokens": 731020,
   9     "total_tokens": 1389513,
  10     "seed_prompt_tokens": 168475,
  11     "seed_completion_tokens": 80486,
  12     "seed_total_tokens": 248961,
  13     "active_prompt_tokens": 490018,
  14     "active_completion_tokens": 650534,
  15     "active_total_tokens": 1140552
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 658493,
  21     "completion_tokens": 731020,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_dc-27bd2b73c427/run_state.json>>>
<<<FILE work/adl/runs/mb_dc-27bd2b73c427/summary.json (50 lines)>>>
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
  12     "faiss_queries": 3537,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 70740,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 70740,
  22     "unique_pairs_after_cap": 70740,
  23     "source_pair_dedup_before": 70740,
  24     "source_pair_dedup_after": 70740,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 658493,
  31     "completion_tokens": 731020,
  32     "total_tokens": 1389513,
  33     "seed_prompt_tokens": 168475,
  34     "seed_completion_tokens": 80486,
  35     "seed_total_tokens": 248961,
  36     "active_prompt_tokens": 490018,
  37     "active_completion_tokens": 650534,
  38     "active_total_tokens": 1140552
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 658493,
  44     "completion_tokens": 731020,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_dc-27bd2b73c427/summary.json>>>
<<<FILE work/adl/runs/mb_dc2-32e2ab09a583/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2000,
   4   "final_pos": 500,
   5   "final_neg": 1500,
   6   "token_usage": {
   7     "prompt_tokens": 1311156,
   8     "completion_tokens": 1405723,
   9     "total_tokens": 2716879,
  10     "seed_prompt_tokens": 141195,
  11     "seed_completion_tokens": 76088,
  12     "seed_total_tokens": 217283,
  13     "active_prompt_tokens": 1169961,
  14     "active_completion_tokens": 1329635,
  15     "active_total_tokens": 2499596
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1311156,
  21     "completion_tokens": 1405723,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_dc2-32e2ab09a583/run_state.json>>>
<<<FILE work/adl/runs/mb_dc2-32e2ab09a583/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2000,
   6   "final_pos": 500,
   7   "final_neg": 1500,
   8   "target_total": 2000,
   9   "target_pos": 500,
  10   "target_neg": 1500,
  11   "faiss": {
  12     "faiss_queries": 3537,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 30,
  16     "faiss_top_k": 28,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 106110,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 106110,
  22     "unique_pairs_after_cap": 106110,
  23     "source_pair_dedup_before": 106110,
  24     "source_pair_dedup_after": 106110,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1311156,
  31     "completion_tokens": 1405723,
  32     "total_tokens": 2716879,
  33     "seed_prompt_tokens": 141195,
  34     "seed_completion_tokens": 76088,
  35     "seed_total_tokens": 217283,
  36     "active_prompt_tokens": 1169961,
  37     "active_completion_tokens": 1329635,
  38     "active_total_tokens": 2499596
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1311156,
  44     "completion_tokens": 1405723,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_dc2-32e2ab09a583/summary.json>>>
<<<FILE work/adl/runs/mb_lf-abb27acae25b/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 751733,
   8     "completion_tokens": 630596,
   9     "total_tokens": 1382329,
  10     "seed_prompt_tokens": 373730,
  11     "seed_completion_tokens": 178864,
  12     "seed_total_tokens": 552594,
  13     "active_prompt_tokens": 378003,
  14     "active_completion_tokens": 451732,
  15     "active_total_tokens": 829735
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 751733,
  21     "completion_tokens": 630596,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_lf-abb27acae25b/run_state.json>>>
<<<FILE work/adl/runs/mb_lf-abb27acae25b/summary.json (50 lines)>>>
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
  12     "faiss_queries": 3359,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 67180,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 67180,
  22     "unique_pairs_after_cap": 67180,
  23     "source_pair_dedup_before": 67180,
  24     "source_pair_dedup_after": 67180,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 751733,
  31     "completion_tokens": 630596,
  32     "total_tokens": 1382329,
  33     "seed_prompt_tokens": 373730,
  34     "seed_completion_tokens": 178864,
  35     "seed_total_tokens": 552594,
  36     "active_prompt_tokens": 378003,
  37     "active_completion_tokens": 451732,
  38     "active_total_tokens": 829735
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 751733,
  44     "completion_tokens": 630596,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_lf-abb27acae25b/summary.json>>>
<<<FILE work/adl/runs/mb_lf2-8983e0678ec9/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2731,
   4   "final_pos": 497,
   5   "final_neg": 2234,
   6   "token_usage": {
   7     "prompt_tokens": 1134517,
   8     "completion_tokens": 1035080,
   9     "total_tokens": 2169597,
  10     "seed_prompt_tokens": 412718,
  11     "seed_completion_tokens": 189984,
  12     "seed_total_tokens": 602702,
  13     "active_prompt_tokens": 721799,
  14     "active_completion_tokens": 845096,
  15     "active_total_tokens": 1566895
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1134517,
  21     "completion_tokens": 1035080,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_lf2-8983e0678ec9/run_state.json>>>
<<<FILE work/adl/runs/mb_lf2-8983e0678ec9/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2731,
   6   "final_pos": 497,
   7   "final_neg": 2234,
   8   "target_total": 2000,
   9   "target_pos": 500,
  10   "target_neg": 1500,
  11   "faiss": {
  12     "faiss_queries": 3359,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 30,
  16     "faiss_top_k": 28,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 100770,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 100770,
  22     "unique_pairs_after_cap": 100770,
  23     "source_pair_dedup_before": 100770,
  24     "source_pair_dedup_after": 100770,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1134517,
  31     "completion_tokens": 1035080,
  32     "total_tokens": 2169597,
  33     "seed_prompt_tokens": 412718,
  34     "seed_completion_tokens": 189984,
  35     "seed_total_tokens": 602702,
  36     "active_prompt_tokens": 721799,
  37     "active_completion_tokens": 845096,
  38     "active_total_tokens": 1566895
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1134517,
  44     "completion_tokens": 1035080,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_lf2-8983e0678ec9/summary.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795737130.360716, "out": "discogs.npy", "n": 22627, "tokens": 1218133, "cost_usd": 0.024363}
   2 {"ts": 1795737142.6256359, "out": "lastfm.npy", "n": 9865, "tokens": 282566, "cost_usd": 0.005651}
   3 {"ts": 1795737149.718778, "out": "musicbrainz.npy", "n": 4763, "tokens": 256914, "cost_usd": 0.005138}
<<<END FILE work/embed_cost.jsonl>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 38,380,375 bytes; CSV, 1,410,790 data rows; header: id1,id2
submission/correspondences.csv: 181,758 bytes; CSV, 5,107 data rows; header: id1,id2,score
submission/fused.csv: 9,791,876 bytes; CSV, 32,668 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 7,675,415 bytes; CSV, 204,353 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 53,614,316 bytes; CSV, 1,410,790 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,341,945 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,817,737 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,551,673 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,537,557 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/lf_dc-cedfae658306/active_labels_latest.csv: 182,764 bytes; CSV, 1,704 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dc-cedfae658306/faiss_candidates.csv: 4,563,474 bytes; CSV, 75,820 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lf_dc-cedfae658306/labels_final.csv: 161,057 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dc-cedfae658306/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lf_dc-cedfae658306/prefiltered_left.csv: 637,849 bytes; CSV, 3,791 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/adl/runs/lf_dc-cedfae658306/prefiltered_left.npy: 3,882,112 bytes; binary (.npy), not opened
work/adl/runs/lf_dc-cedfae658306/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lf_dc-cedfae658306/right_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/lf_dc-cedfae658306/seed_labels.csv: 7,387 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lf_dc-cedfae658306/seed_labels_internal.csv: 4,648 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/lf_dc2-4bcf8a5692fa/active_labels_latest.csv: 319,716 bytes; CSV, 2,940 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dc2-4bcf8a5692fa/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/entity_definition.txt (shown once)
work/adl/runs/lf_dc2-4bcf8a5692fa/faiss_candidates.csv: 6,844,077 bytes; CSV, 113,730 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lf_dc2-4bcf8a5692fa/labels_final.csv: 319,716 bytes; the same bytes as work/adl/runs/lf_dc2-4bcf8a5692fa/active_labels_latest.csv (shown once)
work/adl/runs/lf_dc2-4bcf8a5692fa/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lf_dc2-4bcf8a5692fa/left_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/lf_dc2-4bcf8a5692fa/prefiltered_left.csv: 637,849 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/prefiltered_left.csv (shown once)
work/adl/runs/lf_dc2-4bcf8a5692fa/prefiltered_left.npy: 3,882,112 bytes; binary (.npy), not opened
work/adl/runs/lf_dc2-4bcf8a5692fa/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lf_dc2-4bcf8a5692fa/right_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/lf_dc2-4bcf8a5692fa/seed_labels.csv: 7,390 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lf_dc2-4bcf8a5692fa/seed_labels_internal.csv: 4,651 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_dc-27bd2b73c427/active_labels_latest.csv: 192,826 bytes; CSV, 1,791 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc-27bd2b73c427/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/entity_definition.txt (shown once)
work/adl/runs/mb_dc-27bd2b73c427/faiss_candidates.csv: 4,290,881 bytes; CSV, 70,740 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_dc-27bd2b73c427/labels_final.csv: 161,398 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc-27bd2b73c427/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-27bd2b73c427/prefiltered_left.csv: 890,042 bytes; CSV, 3,537 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/adl/runs/mb_dc-27bd2b73c427/prefiltered_left.npy: 3,622,016 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-27bd2b73c427/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-27bd2b73c427/right_schema_map.json: 152 bytes; the same bytes as work/adl/runs/mb_dc-27bd2b73c427/left_schema_map.json (shown once)
work/adl/runs/mb_dc-27bd2b73c427/seed_labels.csv: 7,332 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_dc-27bd2b73c427/seed_labels_internal.csv: 4,592 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_dc2-32e2ab09a583/active_labels_latest.csv: 445,050 bytes; CSV, 4,112 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc2-32e2ab09a583/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/entity_definition.txt (shown once)
work/adl/runs/mb_dc2-32e2ab09a583/faiss_candidates.csv: 6,436,265 bytes; CSV, 106,110 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_dc2-32e2ab09a583/labels_final.csv: 216,957 bytes; CSV, 2,000 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc2-32e2ab09a583/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_dc2-32e2ab09a583/left_schema_map.json: 152 bytes; the same bytes as work/adl/runs/mb_dc-27bd2b73c427/left_schema_map.json (shown once)
work/adl/runs/mb_dc2-32e2ab09a583/prefiltered_left.csv: 889,316 bytes; CSV, 3,537 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/adl/runs/mb_dc2-32e2ab09a583/prefiltered_left.npy: 3,622,016 bytes; binary (.npy), not opened
work/adl/runs/mb_dc2-32e2ab09a583/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb_dc2-32e2ab09a583/right_schema_map.json: 152 bytes; the same bytes as work/adl/runs/mb_dc-27bd2b73c427/left_schema_map.json (shown once)
work/adl/runs/mb_dc2-32e2ab09a583/seed_labels.csv: 7,348 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_dc2-32e2ab09a583/seed_labels_internal.csv: 4,603 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_lf-abb27acae25b/active_labels_latest.csv: 159,649 bytes; CSV, 1,505 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lf-abb27acae25b/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/entity_definition.txt (shown once)
work/adl/runs/mb_lf-abb27acae25b/faiss_candidates.csv: 3,946,151 bytes; CSV, 67,180 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_lf-abb27acae25b/labels_final.csv: 159,106 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lf-abb27acae25b/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-abb27acae25b/left_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/mb_lf-abb27acae25b/prefiltered_left.csv: 832,168 bytes; CSV, 3,359 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/adl/runs/mb_lf-abb27acae25b/prefiltered_left.npy: 3,439,744 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-abb27acae25b/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-abb27acae25b/right_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/mb_lf-abb27acae25b/seed_labels.csv: 7,158 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_lf-abb27acae25b/seed_labels_internal.csv: 4,539 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_lf2-8983e0678ec9/active_labels_latest.csv: 292,614 bytes; CSV, 2,731 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lf2-8983e0678ec9/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/entity_definition.txt (shown once)
work/adl/runs/mb_lf2-8983e0678ec9/faiss_candidates.csv: 5,918,310 bytes; CSV, 100,770 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_lf2-8983e0678ec9/labels_final.csv: 292,614 bytes; the same bytes as work/adl/runs/mb_lf2-8983e0678ec9/active_labels_latest.csv (shown once)
work/adl/runs/mb_lf2-8983e0678ec9/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_lf2-8983e0678ec9/left_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/mb_lf2-8983e0678ec9/prefiltered_left.csv: 831,448 bytes; CSV, 3,359 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/adl/runs/mb_lf2-8983e0678ec9/prefiltered_left.npy: 3,439,744 bytes; binary (.npy), not opened
work/adl/runs/mb_lf2-8983e0678ec9/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb_lf2-8983e0678ec9/right_schema_map.json: 98 bytes; the same bytes as work/adl/runs/lf_dc-cedfae658306/left_schema_map.json (shown once)
work/adl/runs/mb_lf2-8983e0678ec9/seed_labels.csv: 7,168 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_lf2-8983e0678ec9/seed_labels_internal.csv: 4,542 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/cand.csv: 63,285,324 bytes; CSV, 1,410,790 data rows; header: id1,id2,pair
work/clean/discogs.csv: 7,868,823 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,date_prec,release-country,label,genre,tracks,duration
work/clean/lastfm.csv: 1,571,413 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,date_prec,release-country,label,genre,tracks,duration
work/clean/musicbrainz.csv: 1,551,229 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,date_prec,release-country,label,genre,tracks,duration
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/feats.pkl: 412,489,385 bytes; binary (.pkl), not opened
work/lab/discogs.csv: 5,959,914 bytes; CSV, 22,627 data rows; header: id,title,artist,release_date,country,duration_s,tracks,label
work/lab/lastfm.csv: 1,225,957 bytes; CSV, 9,865 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/lab/lf_dc.log: 2,754 bytes; text, 59 lines
work/lab/mb_dc.log: 2,855 bytes; text, 61 lines
work/lab/mb_lf.log: 2,748 bytes; text, 59 lines
work/lab/musicbrainz.csv: 1,190,236 bytes; CSV, 4,763 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/lab2/discogs.csv: 6,121,033 bytes; CSV, 22,627 data rows; header: id,title,artist,release_date,country,duration_s,tracks,label,genre
work/lab2/lf_dc2.log: 2,683 bytes; text, 56 lines
work/lab2/mb_dc2.log: 2,827 bytes; text, 61 lines
work/lab2/mb_lf2.log: 2,690 bytes; text, 56 lines
work/lab2/musicbrainz.csv: 1,189,294 bytes; CSV, 4,763 data rows; header: id,title,artist,release_date,country,duration_s,tracks
work/labels_all.csv: 244,232 bytes; CSV, 8,486 data rows; header: id1,id2,label
work/labels_train.csv: 146,616 bytes; CSV, 5,091 data rows; header: id1,id2,label
work/labels_val.csv: 97,630 bytes; CSV, 3,395 data rows; header: id1,id2,label
work/labels_val_tf.csv: 110,513 bytes; CSV, 3,395 data rows; header: id1,id2,label
work/metrics_log.jsonl: 4,756 bytes; text, 3 lines
work/model.pkl: 555,202 bytes; binary (.pkl), not opened
work/pair_scores.csv: 50,792,727 bytes; CSV, 1,410,790 data rows; header: id1,id2,score
work/scored.pkl: 45,681,332 bytes; binary (.pkl), not opened
work/val_scored.csv: 909,164 bytes; CSV, 3,395 data rows; header: id1,id2,label,pair,pt,emb,t_ratio,t_tsr,t_tsort,t_part,t_eq,t_lev,a_ratio,a_tsr,a_abbr,a_eq,date_eq,year_diff,month_eq,md_eq,day_diff,prec_min,cty_eq,dur_abs,dur_rel,cty_market,tr_jacc,tr_wjacc,tr_first,ntr1,ntr2,ntr_diff,ta,rk_id1,gap_id1,nexact_id1,rk_id2,gap_id2,nexact_id2,in_cand,p