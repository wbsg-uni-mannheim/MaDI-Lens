The files of workspace/work/ and workspace/submission/ as the run left them (24 files; pylibs/, bin/ and __pycache__/ left out). 11 files follow in full, each line with its number; then one line of facts per other file (13).
<<<FILE work/rebuild.sh (12 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from task inputs + scripts in work/src.
   3 set -euo pipefail
   4 cd "$(dirname "$0")/src"
   5 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 export PYTHONPATH="$(cd ..; pwd)/pylibs:${PYTHONPATH:-}"
   7 mkdir -p ../cache
   8 $PY normalize.py     # sm_mapping.csv, normalization/*.csv
   9 $PY block.py         # blocking/candidates.csv
  10 $PY featurize.py     # work/cache/features.pkl
  11 $PY match.py 0.80    # matching/scored_pairs.csv, correspondences.csv
  12 $PY fuse.py          # membership.csv, fused.csv, fusion/provenance.csv
<<<END FILE work/rebuild.sh>>>
<<<FILE work/src/block.py (48 lines)>>>
   1 """Stage 3: blocking. Union of top-k TF-IDF neighbours on title, title+artist, and tracklist."""
   2 import numpy as np, pandas as pd
   3 from sklearn.feature_extraction.text import TfidfVectorizer
   4 from common import load, PAIRS, SUB, CACHE, write_csv
   5 
   6 K = {'title': 10, 'ta': 10, 'tracks': 5}
   7 
   8 
   9 def topk(A, B, k):
  10     """for each row in A, top-k rows of B by cosine (sparse)"""
  11     res = []
  12     for st in range(0, A.shape[0], 2000):
  13         S = (A[st:st + 2000] @ B.T).toarray()
  14         kk = min(k, S.shape[1])
  15         idx = np.argpartition(-S, kk - 1, axis=1)[:, :kk]
  16         for i in range(S.shape[0]):
  17             for j in idx[i]:
  18                 if S[i, j] > 0.1:
  19                     res.append((st + i, j))
  20     return res
  21 
  22 
  23 def main():
  24     D = load()
  25     texts = {
  26         'title': lambda d: d.n_s,
  27         'ta': lambda d: d.n_s + ' | ' + d.a_s,
  28         'tracks': lambda d: [' | '.join(t) for t in d.t_s],
  29     }
  30     allp = set()
  31     for a, b in PAIRS:
  32         da, db = D[a], D[b]
  33         for key, f in texts.items():
  34             ta, tb = list(f(da)), list(f(db))
  35             vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 3), sublinear_tf=True, min_df=1)
  36             vec.fit(ta + tb)
  37             A, B = vec.transform(ta), vec.transform(tb)
  38             p = topk(A, B, K[key]) + [(i, j) for j, i in topk(B, A, K[key])]
  39             for i, j in p:
  40                 allp.add((da.record_id[i], db.record_id[j]))
  41         print(a, b, len(allp))
  42     c = pd.DataFrame(sorted(allp), columns=['id1', 'id2'])
  43     write_csv(c, f'{SUB}/blocking/candidates.csv')
  44     print('candidates', len(c))
  45 
  46 
  47 if __name__ == '__main__':
  48     main()
<<<END FILE work/src/block.py>>>
<<<FILE work/src/common.py (29 lines)>>>
   1 import json, re, unicodedata
   2 import pandas as pd
   3 from normalize import CACHE, SUB, write_csv
   4 
   5 SOURCES = ['discogs', 'lastfm', 'musicbrainz']
   6 PAIRS = [('discogs', 'musicbrainz'), ('discogs', 'lastfm'), ('lastfm', 'musicbrainz')]
   7 
   8 
   9 def simp(s):
  10     s = unicodedata.normalize('NFKD', s.lower())
  11     s = ''.join(c for c in s if not unicodedata.combining(c))
  12     s = s.replace('&', ' and ')
  13     s = re.sub(r"[’'`]", '', s)
  14     s = re.sub(r'[^\w]+', ' ', s)
  15     return re.sub(r'\s+', ' ', s).strip()
  16 
  17 
  18 def load():
  19     out = {}
  20     for s in SOURCES:
  21         d = pd.read_pickle(f'{CACHE}/norm_{s}.pkl').reset_index(drop=True)
  22         d['src'] = s
  23         d['tlist'] = [json.loads(t) if t else [] for t in d.tracks]
  24         d['n_s'] = d.name.map(simp)
  25         d['a_s'] = d.artist.map(simp)
  26         d['a_parts'] = [[simp(p) for p in a.split('|')] if '|' in a else [] for a in d.artist]
  27         d['t_s'] = [[simp(x) for x in t] for t in d.tlist]
  28         out[s] = d
  29     return out
<<<END FILE work/src/common.py>>>
<<<FILE work/src/features.py (147 lines)>>>
   1 """Pairwise similarity features for candidate pairs."""
   2 import numpy as np, pandas as pd
   3 from rapidfuzz import fuzz, process
   4 from common import load, SUB, CACHE
   5 
   6 ART_STOP = {'the', 'and', 'feat', 'featuring', 'ft', 'vs', 'with', 'a'}
   7 ART_WEAK = {'orchestra', 'band', 'brothers', 'quartet', 'trio', 'cast', 'group', 'ensemble', 'sisters', 'boys', 'project',
   8             'philharmonic', 'symphony', 'dj', 'mc', 'his', 'de', 'los', 'la', 'le', 'el', 'experience', 'singers', 'choir',
   9             'quintet', 'all', 'stars', 'family', 'gang', 'crew', 'string', 'soundtrack', 'original', 'artists', 'various'}
  10 
  11 
  12 def art_sim(x, y):
  13     if not x or not y:
  14         return 0.0
  15     if x == y or x.replace(' ', '') == y.replace(' ', ''):
  16         return 1.0
  17     tx = [t for t in x.split() if t not in ART_STOP] or x.split()
  18     ty = [t for t in y.split() if t not in ART_STOP] or y.split()
  19     if len(tx) > len(ty):
  20         tx, ty = ty, tx
  21     m, full = 0, 0
  22     used = set()
  23     for t in tx:
  24         for k, u in enumerate(ty):
  25             if k in used:
  26                 continue
  27             if (t == u and len(t) > 1) or (len(t) > 3 and len(u) > 3 and fuzz.ratio(t, u) >= 85):
  28                 m += 1; full += (t not in ART_WEAK); used.add(k); break
  29             if (len(t) == 1 and u.startswith(t)) or (len(u) == 1 and t.startswith(u)):
  30                 m += 1; used.add(k); break
  31     if full == 0:
  32         return min(0.3, fuzz.ratio(x, y) / 100)
  33     cov = (full + 0.6 * (m - full)) / len(tx)
  34     return max(cov * (0.6 + 0.4 * len(tx) / len(ty)), fuzz.ratio(x, y) / 100)
  35 
  36 
  37 NUMW = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8',
  38         'nine': '9', 'ten': '10', 'i': '1', 'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7'}
  39 
  40 
  41 def nums(x):
  42     return {NUMW.get(t, t.lstrip('0') or '0') for t in x.split() if t.isdigit() or t in NUMW}
  43 
  44 
  45 def num_mismatch(x, y):
  46     a, b = nums(x), nums(y)
  47     if a == b:
  48         return 0.0
  49     return 1.0 if (a and b) else 0.5
  50 
  51 
  52 def title_sim(x, y):
  53     if not x or not y:
  54         return 0.0
  55     lx, ly = len(x.split()), len(y.split())
  56     lr = min(lx, ly) / max(lx, ly)
  57     return max(fuzz.token_sort_ratio(x, y), fuzz.token_set_ratio(x, y) * (0.6 + 0.4 * lr)) / 100
  58 
  59 
  60 def drop_sim(short, full):
  61     """lastfm titles have words dropped: score if short is an ordered subsequence of full"""
  62     a, b = short.split(), full.split()
  63     if not a or len(a) >= len(b):
  64         return 0.0
  65     k = 0
  66     for t in b:
  67         if k < len(a) and (t == a[k] or (len(t) > 3 and fuzz.ratio(t, a[k]) >= 85)):
  68             k += 1
  69     if k < len(a):
  70         return 0.0
  71     nd = len(b) - len(a)
  72     if nd > 3 or nd > len(a):
  73         return 0.0
  74     return 0.96 - 0.06 * nd
  75 
  76 
  77 def extra_tokens(short, full):
  78     b = full.split()
  79     n = 0
  80     for t in short.split():
  81         if not any(t == u or (len(t) > 3 and fuzz.ratio(t, u) >= 85) for u in b):
  82             n += 1
  83     return n
  84 
  85 
  86 def frac_found(a, b):
  87     if not a or not b:
  88         return np.nan
  89     S = np.maximum(process.cdist(a, b, scorer=fuzz.ratio), process.cdist(a, b, scorer=fuzz.token_set_ratio) - 5)
  90     return (S.max(axis=1) >= 80).mean()
  91 
  92 
  93 def track_feats(a, b):
  94     if not a or not b:
  95         return np.nan, np.nan
  96     if len(a) > len(b):
  97         a, b = b, a
  98     S = np.maximum(process.cdist(a, b, scorer=fuzz.ratio), process.cdist(a, b, scorer=fuzz.token_set_ratio) - 5)
  99     hit = (S.max(axis=1) >= 80).sum()
 100     return hit / len(a), hit / len(b)
 101 
 102 
 103 def compute(cands, D):
 104     idx = {}
 105     for s, d in D.items():
 106         for i, r in enumerate(d.record_id):
 107             idx[r] = (s, i)
 108     rows = []
 109     for id1, id2 in zip(cands.id1, cands.id2):
 110         s1, i1 = idx[id1]; s2, i2 = idx[id2]
 111         r1, r2 = D[s1].iloc[i1], D[s2].iloc[i2]
 112         ts = title_sim(r1.n_s, r2.n_s)
 113         ex = np.nan
 114         if s1 == 'lastfm':
 115             ts = max(ts, drop_sim(r1.n_s, r2.n_s)); ex = extra_tokens(r1.n_s, r2.n_s)
 116         elif s2 == 'lastfm':
 117             ts = max(ts, drop_sim(r2.n_s, r1.n_s)); ex = extra_tokens(r2.n_s, r1.n_s)
 118         asim = art_sim(r1.a_s, r2.a_s)
 119         for p1 in (r1.a_parts or [r1.a_s]):
 120             for p2 in (r2.a_parts or [r2.a_s]):
 121                 if r1.a_parts or r2.a_parts:
 122                     asim = max(asim, 0.95 * art_sim(p1, p2))
 123         trl = frac_found(r1.t_s, r2.t_s) if s1 == 'lastfm' else (frac_found(r2.t_s, r1.t_s) if s2 == 'lastfm' else np.nan)
 124         rows.append((s1 + '-' + s2, ts, ex, num_mismatch(r1.n_s, r2.n_s), asim,
 125                      *track_feats(r1.t_s, r2.t_s), trl, len(r1.t_s), len(r2.t_s)))
 126     f = pd.DataFrame(rows, columns=['pair', 'tsim', 'lfm_extra', 'nummis', 'asim', 'trk_min', 'trk_max', 'trk_l', 'n1', 'n2'])
 127     return f
 128 
 129 
 130 def extra(f, cands, D):
 131     cols = {}
 132     for c in ['duration', 'release-date', 'release-country']:
 133         m = pd.concat([D[s][['record_id', c]] for s in D]).set_index('record_id')[c]
 134         cols[c] = (cands.id1.map(m), cands.id2.map(m))
 135     d1 = pd.to_numeric(cols['duration'][0], errors='coerce'); d2 = pd.to_numeric(cols['duration'][1], errors='coerce')
 136     f['dur_rel'] = (d1 - d2).abs() / np.maximum(d1, d2)
 137     a, b = cols['release-date']
 138     has = (a != '') & (b != '')
 139     f['date_eq'] = np.where(has, (a == b).astype(float), np.nan)
 140     f['year_diff'] = np.where(has, (a.str[:4].replace('', np.nan).astype(float) - b.str[:4].replace('', np.nan).astype(float)).abs(), np.nan)
 141     a, b = cols['release-country']
 142     has = (a != '') & (b != '')
 143     f['ctry_eq'] = np.where(has, (a == b).astype(float), np.nan)
 144     REG = r'&|^(Europe|Scandinavia|Benelux|Asia|Africa|Australasia|South America|South East Asia|North America.*)$'
 145     region = a.str.contains(REG) | b.str.contains(REG)
 146     f.loc[region.values & (f.ctry_eq == 0).values, 'ctry_eq'] = np.nan
 147     return f
<<<END FILE work/src/features.py>>>
<<<FILE work/src/featurize.py (22 lines)>>>
   1 """Compute pair features for all blocking candidates (parallel), cache to work/cache/features.pkl"""
   2 import numpy as np, pandas as pd
   3 from multiprocessing import Pool
   4 from features import load, compute, extra, SUB, CACHE
   5 
   6 D = None
   7 
   8 
   9 def work(chunk):
  10     return compute(chunk, D)
  11 
  12 
  13 if __name__ == '__main__':
  14     D = load()
  15     c = pd.read_csv(f'{SUB}/blocking/candidates.csv')
  16     chunks = np.array_split(c, 32)
  17     with Pool(16) as p:
  18         f = pd.concat(p.map(work, chunks), ignore_index=True)
  19     f = extra(f, c, D)
  20     f.insert(0, 'id1', c.id1.values); f.insert(1, 'id2', c.id2.values)
  21     f.to_pickle(f'{CACHE}/features.pkl')
  22     print(f.describe().T)
<<<END FILE work/src/featurize.py>>>
<<<FILE work/src/fuse.py (106 lines)>>>
   1 """Stage 6: clusters from correspondences (+ singletons) and attribute-wise fusion by source preference."""
   2 import collections, json, re
   3 import pandas as pd
   4 from common import SOURCES, SUB, CACHE, write_csv
   5 from normalize import DATA, ATTRS
   6 
   7 # source preference per attribute (first non-empty wins)
   8 PREF = {
   9     'name': ['discogs', 'musicbrainz', 'lastfm'],
  10     'artist': ['discogs', 'musicbrainz', 'lastfm'],
  11     'release-date': ['discogs_full', 'musicbrainz', 'discogs'],
  12     'release-country': ['discogs', 'musicbrainz'],
  13     'label': ['discogs'],
  14     'genre': ['discogs'],
  15     'tracks': ['discogs', 'musicbrainz', 'lastfm'],
  16     'duration': ['lastfm', 'discogs', 'musicbrainz'],
  17 }
  18 
  19 
  20 def ntracks(r):
  21     return len(json.loads(r['tracks'])) if r['tracks'] else 0
  22 
  23 
  24 def fuse_duration(bysrc):
  25     """lastfm durations are sums over often-partial tracklists: trust them only when the lastfm
  26     tracklist is as long as the others; values agreeing within 5s between two sources win."""
  27     nmax = max(ntracks(r) for r in bysrc.values())
  28     cand = []
  29     for s in ['lastfm', 'discogs', 'musicbrainz']:
  30         r = bysrc.get(s)
  31         if r is None or not r['duration']:
  32             continue
  33         if s == 'lastfm' and len(bysrc) > 1 and ntracks(r) < nmax:
  34             continue
  35         cand.append((s, int(r['duration']), r['record_id']))
  36     if not cand:
  37         return '', []
  38     for i, (s1, v1, id1) in enumerate(cand):
  39         agree = [id2 for s2, v2, id2 in cand[i + 1:] if abs(v1 - v2) <= 5]
  40         if agree:
  41             return str(v1), [id1] + agree
  42     return str(cand[0][1]), [cand[0][2]]
  43 
  44 
  45 def main():
  46     N = {s: pd.read_csv(f'{SUB}/normalization/{s}.csv', dtype=str, keep_default_na=False) for s in SOURCES}
  47     raw_d = pd.read_csv(f'{DATA}/discogs.csv', dtype=str, keep_default_na=False)
  48     full_date = set(raw_d.rec_uid[raw_d.pub_dt.str.fullmatch(r'\d{4}-\d{2}-\d{2}')])
  49     rec = {}
  50     for s, d in N.items():
  51         for r in d.to_dict('records'):
  52             r['_src'] = s
  53             rec[r['record_id']] = r
  54     corr = pd.read_csv(f'{SUB}/correspondences.csv', dtype=str)
  55     parent = {}
  56 
  57     def find(x):
  58         while parent.setdefault(x, x) != x:
  59             parent[x] = parent[parent[x]]
  60             x = parent[x]
  61         return x
  62     for a, b in zip(corr.id1, corr.id2):
  63         ra, rb = find(a), find(b)
  64         if ra != rb:
  65             parent[rb] = ra
  66     groups = collections.defaultdict(list)
  67     for s in SOURCES:
  68         for r in N[s].record_id:
  69             groups[find(r)].append(r)
  70     mem, fused, prov = [], [], []
  71     order = {s: i for i, s in enumerate(SOURCES)}
  72     for k, (root, ms) in enumerate(sorted(groups.items(), key=lambda kv: min(kv[1]))):
  73         cid = f'e{k:06d}'
  74         bysrc = {}
  75         for m in ms:
  76             bysrc[rec[m]['_src']] = rec[m]
  77             mem.append((m, rec[m]['_src'], cid))
  78         row = {'_id': cid}
  79         for a in ATTRS:
  80             row[a] = ''
  81             if a == 'duration':
  82                 v, ids = fuse_duration(bysrc)
  83                 row[a] = v
  84                 if v:
  85                     prov.append((cid, a, '|'.join(ids)))
  86                 continue
  87             for p in PREF[a]:
  88                 if p == 'discogs_full':
  89                     r = bysrc.get('discogs')
  90                     if r is None or r['record_id'] not in full_date:
  91                         continue
  92                 else:
  93                     r = bysrc.get(p)
  94                 if r is not None and r[a]:
  95                     row[a] = r[a]
  96                     prov.append((cid, a, '|'.join(x for x in ms if rec[x][a] == r[a])))
  97                     break
  98         fused.append(row)
  99     write_csv(pd.DataFrame(mem, columns=['record_id', 'source', 'cluster_id']), f'{SUB}/membership.csv')
 100     write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), f'{SUB}/fused.csv')
 101     write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), f'{SUB}/fusion/provenance.csv')
 102     print('entities', len(fused), collections.Counter(len(v) for v in groups.values()))
 103 
 104 
 105 if __name__ == '__main__':
 106     main()
<<<END FILE work/src/fuse.py>>>
<<<FILE work/src/match.py (64 lines)>>>
   1 """Stage 4+5: scoring, thresholding, 1:1 assignment per source pair, conflict-free clustering."""
   2 import sys
   3 import numpy as np, pandas as pd
   4 from score import score
   5 from common import SUB, CACHE, write_csv
   6 
   7 T = float(sys.argv[1]) if len(sys.argv) > 1 else 0.80
   8 
   9 
  10 def src_of(r):
  11     return 'discogs' if r.startswith('discogs') else ('lastfm' if r.startswith('lastFM') else 'musicbrainz')
  12 
  13 
  14 def run(T, write=True):
  15     f = pd.read_pickle(f'{CACHE}/features.pkl')
  16     f['score'] = score(f).round(4)
  17     f['decision'] = (f.score >= T).astype(int)
  18     if write:
  19         write_csv(f[['id1', 'id2', 'score', 'decision']], f'{SUB}/matching/scored_pairs.csv')
  20     # greedy 1:1 per source pair
  21     acc = f[f.decision == 1].sort_values('score', ascending=False)
  22     used, keep = set(), []
  23     for i, a, b in zip(acc.index, acc.id1, acc.id2):
  24         if a in used or b in used:
  25             continue
  26         used.add(a); used.add(b)  # ids are globally unique, used per pair type below
  27         keep.append(i)
  28     # used must be per pair type: redo per pair
  29     keep = []
  30     for p, g in acc.groupby('pair'):
  31         u = set()
  32         for i, a, b in zip(g.index, g.id1, g.id2):
  33             if a in u or b in u:
  34                 continue
  35             u.add(a); u.add(b); keep.append(i)
  36     e = acc.loc[keep].sort_values('score', ascending=False)
  37     # union-find, no two records of same source in a cluster
  38     parent, members = {}, {}
  39 
  40     def find(x):
  41         while parent.setdefault(x, x) != x:
  42             parent[x] = parent[parent[x]]
  43             x = parent[x]
  44         return x
  45     final = []
  46     for i, a, b in zip(e.index, e.id1, e.id2):
  47         ra, rb = find(a), find(b)
  48         ma, mb = members.get(ra, {src_of(a)}), members.get(rb, {src_of(b)})
  49         if ra == rb:
  50             final.append(i); continue
  51         if ma & mb:
  52             continue
  53         parent[rb] = ra
  54         members[ra] = ma | mb
  55         final.append(i)
  56     corr = e.loc[final, ['id1', 'id2', 'score']]
  57     return f, corr, find
  58 
  59 
  60 if __name__ == '__main__':
  61     f, corr, find = run(T)
  62     write_csv(corr, f'{SUB}/correspondences.csv')
  63     print('accepted pairs', (f.decision == 1).sum(), 'correspondences', len(corr))
  64     print(corr.assign(p=f.loc[corr.index, 'pair']).p.value_counts())
<<<END FILE work/src/match.py>>>
<<<FILE work/src/normalize.py (143 lines)>>>
   1 """Stage 1+2: schema mapping and per-source normalization."""
   2 import ast, json, os, re, sys
   3 import pandas as pd
   4 import ftfy
   5 
   6 WS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
   7 DATA = f'{WS}/task/input/data'
   8 SUB = f'{WS}/submission'
   9 CACHE = f'{WS}/work/cache'
  10 ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
  11 
  12 MAPPING = {
  13     'discogs': {'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date', 'origin_loc': 'release-country',
  14                 'duration': 'duration', 'imprint': 'label', 'category': 'genre', 'tracks_track-name': 'tracks'},
  15     'lastfm': {'album_title': 'name', 'band': 'artist', 'album_length': 'duration', 'tracks_track-name': 'tracks'},
  16     'musicbrainz': {'Attribute_2': 'name', 'Attribute_3': 'artist', 'Attribute_4': 'release-date',
  17                     'Attribute_5': 'release-country', 'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
  18 }
  19 ID_COL = {'discogs': 'rec_uid', 'lastfm': 'item_code', 'musicbrainz': 'Attribute_1'}
  20 
  21 COUNTRY = {
  22     'UK': 'United Kingdom of Great Britain and Northern Ireland',
  23     'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of",
  24     'Bolivia': 'Bolivia, Plurinational State of', 'Bosnia & Herzegovina': 'Bosnia and Herzegovina',
  25     'Venezuela': 'Venezuela, Bolivarian Republic of', 'Taiwan': 'Taiwan, Province of China', 'Iran': 'Iran, Islamic Republic of',
  26     'Macedonia': 'North Macedonia', 'Trinidad & Tobago': 'Trinidad and Tobago', 'Vietnam': 'Viet Nam',
  27     'Virgin Islands': 'Virgin Islands, U.S.', 'Reunion': 'Réunion', 'Czech Republic': 'Czech Republic',
  28 }
  29 
  30 GENRE = {
  31     'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Funk / Soul': 'R&B / Soul',
  32     'Folk, World, & Country': 'Folk', 'Jazz': 'Jazz', 'Hip Hop': 'Hip Hop / Rap', 'Classical': 'Classical',
  33     'Reggae': 'Reggae / Dub', 'Blues': 'Blues', 'Stage & Screen': 'Soundtrack / Score', 'Latin': 'World Music',
  34     "Children's": 'Pop', 'Brass & Military': 'Classical', 'Non-Music': 'Experimental / Avant-Garde',
  35 }
  36 
  37 LFM_PREFIX = re.compile(r'^(\*popular\*|\[explicit\]|- new -)\s+')
  38 
  39 
  40 def fix(s):
  41     if not isinstance(s, str):
  42         return ''
  43     s = ftfy.fix_text(s, uncurl_quotes=False, fix_latin_ligatures=False, normalization='NFC')
  44     return re.sub(r'\s+', ' ', s).strip()
  45 
  46 
  47 def parse_list(s):
  48     try:
  49         v = ast.literal_eval(s) if s else []
  50     except Exception:
  51         v = [s]
  52     return [fix(x) for x in v if isinstance(x, str) and fix(x)]
  53 
  54 
  55 def norm_date(s):
  56     s = s.strip()
  57     if re.fullmatch(r'\d{4}', s):
  58         s += '-01-01'
  59     elif re.fullmatch(r'\d{4}-\d{2}', s):
  60         s += '-01'
  61     if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
  62         return ''
  63     if not ('1900-01-01' <= s <= '2016-12-31'):
  64         return ''
  65     return s
  66 
  67 
  68 def norm_int(s):
  69     try:
  70         v = int(float(s))
  71     except Exception:
  72         return ''
  73     return str(v) if 1 <= v <= 86400 else ''
  74 
  75 
  76 def norm_artist(s, src):
  77     s = fix(s)
  78     if src == 'discogs':
  79         s = '|'.join(re.sub(r'\*$', '', re.sub(r'\s*\(\d+\)$', '', p.strip())) for p in s.split('|'))
  80     if src in ('lastfm', 'discogs'):
  81         s = re.sub(r'\s*\((\d+|\.)\)?$', '', s) if re.search(r'\((\d+\)|\.)$', s) else s
  82     if src == 'musicbrainz':
  83         s = re.sub(r'\s*(\(and others\)|feat\.?)$', '', s).strip()
  84         m = re.fullmatch(r'([^,]+), (The|A|Los|Les|La|Le|Die|Das|El|Il)', s)
  85         if m:
  86             s = f'{m.group(2)} {m.group(1)}'
  87         else:
  88             m = re.fullmatch(r'([^,]+), ([^,]+)', s)
  89             if m and len(m.group(2).split()) <= 3 and len(m.group(1).split()) <= 3:
  90                 s = f'{m.group(2)} {m.group(1)}'
  91     return s
  92 
  93 
  94 def norm_name(s, src, artist_raw=''):
  95     s = fix(s)
  96     if src == 'lastfm':
  97         s = LFM_PREFIX.sub('', s)
  98         s = re.sub(r'^Album:\s*', '', s)
  99         a = fix(artist_raw)
 100         if a and s.startswith(a + ' - '):
 101             s = s[len(a) + 3:].strip()
 102     if src == 'musicbrainz':
 103         s = re.sub(r'\s*\((orig\.|album|release)\)$', '', s)
 104     return s
 105 
 106 
 107 def normalize(src):
 108     df = pd.read_csv(f'{DATA}/{src}.csv', dtype=str, keep_default_na=False)
 109     inv = {v: k for k, v in MAPPING[src].items()}
 110     out = pd.DataFrame({'record_id': df[ID_COL[src]]})
 111     col = lambda a: df[inv[a]] if a in inv else pd.Series([''] * len(df))
 112     out['name'] = [norm_name(n, src, a) for n, a in zip(col('name'), col('artist'))]
 113     out['artist'] = [norm_artist(a, src) for a in col('artist')]
 114     out['release-date'] = [norm_date(x) for x in col('release-date')]
 115     out['release-country'] = [COUNTRY.get(fix(x), fix(x)) for x in col('release-country')]
 116     out['label'] = ['|'.join(dict.fromkeys(re.sub(r'\s*\(\d+\)$', '', fix(p)) for p in x.split('|') if fix(p))) for x in col('label')]
 117     out['genre'] = [GENRE.get(x.split('|')[0].strip(), '') if x else '' for x in col('genre')]
 118     tr = [parse_list(x) for x in col('tracks')]
 119     out['tracks'] = [json.dumps(t, ensure_ascii=False) if t else '' for t in tr]
 120     out['duration'] = [norm_int(x) for x in col('duration')]
 121     return out
 122 
 123 
 124 def write_csv(df, path):
 125     os.makedirs(os.path.dirname(path), exist_ok=True)
 126     df.to_csv(path + '.tmp', index=False)
 127     os.replace(path + '.tmp', path)
 128 
 129 
 130 if __name__ == '__main__':
 131     rows = []
 132     for src, m in MAPPING.items():
 133         for sc, tc in m.items():
 134             rows.append((src, sc, 'music_release', tc, 1.0))
 135         rows.append((src, ID_COL[src], 'music_release', 'id', 1.0))
 136     write_csv(pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score']),
 137               f'{SUB}/sm_mapping.csv')
 138     os.makedirs(CACHE, exist_ok=True)
 139     for src in MAPPING:
 140         n = normalize(src)
 141         write_csv(n, f'{SUB}/normalization/{src}.csv')
 142         n.to_pickle(f'{CACHE}/norm_{src}.pkl')
 143         print(src, len(n))
<<<END FILE work/src/normalize.py>>>
<<<FILE work/src/score.py (22 lines)>>>
   1 import numpy as np, pandas as pd
   2 
   3 
   4 def score(f):
   5     is_l = f.pair.str.contains('lastfm').values
   6     # lastfm tracklists are often partial: judge them by the share of lastfm tracks found in the other record
   7     trk = np.where(is_l, f.trk_l, 0.7 * f.trk_min + 0.3 * f.trk_max)
   8     trk = pd.Series(trk, index=f.index)
   9     has_t = trk.notna()
  10     n_min = np.minimum(f.n1, f.n2)
  11     s = np.where(has_t, 0.40 * f.tsim + 0.35 * f.asim + 0.25 * trk.fillna(0), 0.55 * f.tsim + 0.45 * f.asim)
  12     s = s - np.where(f.asim < 0.6, 0.25, 0) - np.where((f.tsim < 0.6) & ~(trk >= 0.7), 0.2, 0)
  13     s = s + np.where((trk >= 0.8) & (n_min >= 2), 0.05, 0) + np.where(has_t & (f.n1 == f.n2), 0.02, 0)
  14     dur_ok = f.dur_rel.notna() & ~(is_l & (f.n1 != f.n2))   # partial lastfm lists make durations incomparable
  15     s = s + np.where(dur_ok, np.where(f.dur_rel < 0.03, 0.05, np.where(f.dur_rel > 0.25, -0.05, 0)), 0)
  16     s = s - np.where(dur_ok & (f.dur_rel > 0.5), 0.06, 0)
  17     s = s + np.where(f.date_eq == 1, 0.05, 0) - np.where(f.year_diff > 1, 0.08, 0)
  18     s = s + np.where(f.ctry_eq == 1, 0.03, np.where(f.ctry_eq == 0, -0.05, 0))
  19     s = s - 0.1 * f.nummis
  20     s = s - np.where(f.lfm_extra.fillna(0) > 0, 0.06 + 0.06 * f.lfm_extra.fillna(0).clip(upper=3), 0)
  21     s = s - np.where((n_min >= 3) & (trk < 0.3), 0.12, 0)
  22     return np.clip(s, 0, 1)
<<<END FILE work/src/score.py>>>
<<<FILE submission/report.md (74 lines)>>>
   1 # Music release integration – method report
   2 
   3 Pipeline: `work/rebuild.sh` → `work/src/{normalize,block,featurize,match,fuse}.py`.
   4 It is fully rule-based: no training, no labels, no embeddings endpoint.
   5 
   6 ## 1. Schema matching (`sm_mapping.csv`)
   7 I mapped the columns by hand using the metadata descriptions (each source column has a one-to-one meaning), all with score 1.0.
   8 discogs: title_str→name, performer→artist, pub_dt→release-date, origin_loc→release-country,
   9 duration, imprint→label, category→genre, tracks_track-name→tracks. lastfm: album_title, band,
  10 album_length→duration, tracks. musicbrainz: Attribute_2..6, Attribute_9→tracks. The id columns map to `id`.
  11 
  12 ## 2. Normalization (`normalization/*.csv`)
  13 - Text: fixed mojibake with ftfy (lastfm and MB have single, double or triple UTF-8/latin-1 mis-decoding) and collapsed whitespace.
  14 - Names: removed the lastfm noise prefixes `*popular* `, `[explicit] `, `- new - ` and `Album: `, and the leading `Artist - `.
  15   Removed the MB disambiguation suffixes `(orig.)`, `(album)` and `(release)`.
  16 - Artists: removed the discogs `(n)` disambiguators and trailing `*`, for each `|`-separated artist. Removed the lastfm `(2)` and `(.` suffixes.
  17   Removed the MB `(and others)` and `feat.` suffixes, and reordered "Last, First" / "Name, The" → "First Last" / "The Name".
  18 - Dates: YYYY → YYYY-01-01 and YYYY-MM → YYYY-MM-01 (MB itself pads like this). Dates outside 1900–2016 are dropped.
  19 - Country: discogs short names are mapped to MB/ISO-style names (UK → United Kingdom of Great Britain and Northern Ireland,
  20   Russia → Russian Federation, …). Market labels such as Europe or UK & US are kept.
  21 - Genre (discogs only): the first discogs genre is mapped to the taxonomy's top-level `Genre Name`
  22   (Electronic→Electronic / Dance, Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub,
  23   Stage & Screen→Soundtrack / Score, Folk, World, & Country→Folk, Latin→World Music, …).
  24 - Tracks: parsed the Python list literal and wrote it as a JSON list. Duration: integer seconds, 0 → empty.
  25 - Labels: `|`-separated and de-duplicated, with `(n)` suffixes removed.
  26 
  27 ## 3. Blocking (`blocking/candidates.csv`, 1.2M pairs)
  28 For each of the 3 source pairs, both directions, I took the union of the top-k neighbours by TF-IDF char-3-gram cosine on:
  29 the title (k=10), the title plus artist (k=10), and the concatenated tracklist (k=5).
  30 
  31 ## 4. Matching (`matching/scored_pairs.csv`)
  32 Features: title similarity (token sort/set ratio, with the set ratio damped by length ratio) and artist similarity.
  33 The artist similarity uses token coverage with initials matching ("R. Trent" ~ "Ron Trent"), needs at least one full,
  34 non-generic token match, and takes the best score over the `|` parts of discogs multi-artist credits. Other features:
  35 - the share of tracks fuzzy-matched;
  36 - relative duration difference;
  37 - date equality and year difference;
  38 - country equality (ignored for market regions);
  39 - a number/roman-numeral mismatch in titles.
  40 
  41 lastfm-specific handling (observed corruption in lastfm):
  42 - lastfm titles drop words, so an ordered subsequence of the other title scores high. lastfm title words absent from the other title are penalised.
  43 - lastfm tracklists are often partial, so lastfm tracks are judged by the share of lastfm tracks found in the other record.
  44 - lastfm durations are only compared when the track counts are equal.
  45 
  46 The score is a hand-weighted linear combination plus penalties/bonuses (`work/src/score.py`). Decision: score ≥ 0.80.
  47 
  48 ## 5. Clustering (`correspondences.csv`, `membership.csv`)
  49 Greedy one-to-one assignment per source pair, in descending score order. Then union-find over the accepted edges in
  50 descending score order, refusing any edge that would put two records of the same source in one cluster.
  51 Within-source records are never merged: each one is a distinct release/issue.
  52 Unmatched records are singleton entities. Result: 29,563 entities (1,669 with 3 members, 4,354 with 2 members, 23,540 singletons); 9,322 accepted correspondences.
  53 
  54 ## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
  55 Source preference per attribute (first non-empty value wins):
  56 - name, artist, tracks: discogs > MB > lastfm (discogs is the cleanest).
  57 - release-date: a full discogs date > MB > a year-only discogs date.
  58 - country: discogs > MB.
  59 - label and genre: discogs only.
  60 - duration: a value on which two sources agree within 5 s wins. Otherwise the order is lastfm (only if its tracklist is
  61   complete) > discogs > MB.
  62 
  63 ## What I measured myself
  64 There is no ground truth. I eyeballed random samples of best-candidate pairs in several score bands and tuned rules on them.
  65 Above 0.85 the sampled pairs were nearly all correct. In the 0.70–0.80 band they were mostly wrong: related albums,
  66 compilations or lastfm search noise. I also checked that the cluster structure stays stable across thresholds 0.70–0.90
  67 (about 1,600 fully closed 3-source triangles).
  68 
  69 ## Known weaknesses
  70 - About half of lastfm has no tracks or duration, so those records rely on title and artist alone. With abbreviated
  71   artists and dropped title words, some false or missed matches are unavoidable (e.g. "California" vs "California Blue").
  72 - Telling apart re-issues of the same title (discogs has many) relies on date, country, duration and tracks. Year-only
  73   dates limit this.
  74 - The genre mapping to taxonomy top-level genres is my own judgment, and so are the fusion preferences.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,title_str,music_release,name,1.0
   3 discogs,performer,music_release,artist,1.0
   4 discogs,pub_dt,music_release,release-date,1.0
   5 discogs,origin_loc,music_release,release-country,1.0
   6 discogs,duration,music_release,duration,1.0
   7 discogs,imprint,music_release,label,1.0
   8 discogs,category,music_release,genre,1.0
   9 discogs,tracks_track-name,music_release,tracks,1.0
  10 discogs,rec_uid,music_release,id,1.0
  11 lastfm,album_title,music_release,name,1.0
  12 lastfm,band,music_release,artist,1.0
  13 lastfm,album_length,music_release,duration,1.0
  14 lastfm,tracks_track-name,music_release,tracks,1.0
  15 lastfm,item_code,music_release,id,1.0
  16 musicbrainz,Attribute_2,music_release,name,1.0
  17 musicbrainz,Attribute_3,music_release,artist,1.0
  18 musicbrainz,Attribute_4,music_release,release-date,1.0
  19 musicbrainz,Attribute_5,music_release,release-country,1.0
  20 musicbrainz,Attribute_6,music_release,duration,1.0
  21 musicbrainz,Attribute_9,music_release,tracks,1.0
  22 musicbrainz,Attribute_1,music_release,id,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 32,844,983 bytes; CSV, 1,206,752 data rows; header: id1,id2
submission/correspondences.csv: 289,926 bytes; CSV, 9,322 data rows; header: id1,id2,score
submission/fused.csv: 8,721,759 bytes; CSV, 29,563 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 6,097,506 bytes; CSV, 191,602 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 41,010,478 bytes; CSV, 1,206,752 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,120,449 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,807,177 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,550,109 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,539,619 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/cache/features.pkl: 162,236,457 bytes; binary (.pkl), not opened
work/cache/norm_discogs.pkl: 7,367,776 bytes; binary (.pkl), not opened
work/cache/norm_lastfm.pkl: 1,736,949 bytes; binary (.pkl), not opened
work/cache/norm_musicbrainz.pkl: 1,523,759 bytes; binary (.pkl), not opened