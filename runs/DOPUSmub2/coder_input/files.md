The files of workspace/work/ and workspace/submission/ as the run left them (23 files; pylibs/, bin/ and __pycache__/ left out). 11 files follow in full, each line with its number; then one line of facts per other file (12).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from the scripts in work/ and the saved matcher models
   3 # (work/models/matcher_models.pkl). No training, no network.
   4 set -euo pipefail
   5 cd "$(dirname "$0")"
   6 export PYTHONPATH="$(pwd)/pylibs${PYTHONPATH:+:$PYTHONPATH}"
   7 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   8 mkdir -p ../submission cache
   9 $PY normalize.py      # sm_mapping.csv + normalization/*.csv
  10 $PY blocking.py       # blocking/candidates.csv
  11 $PY feat_run.py 1     # cache/features.pkl
  12 $PY matching.py       # matching/scored_pairs.csv + correspondences.csv
  13 $PY fusion.py         # membership.csv, fused.csv, fusion/provenance.csv
<<<END FILE work/rebuild.sh>>>
<<<FILE work/blocking.py (63 lines)>>>
   1 """Stage 3: blocking. Union of top-k neighbours under several TF-IDF views, per source pair."""
   2 import json, os
   3 import numpy as np
   4 import pandas as pd
   5 from sklearn.feature_extraction.text import TfidfVectorizer
   6 from common import *
   7 
   8 K = 15
   9 
  10 
  11 def load_norm():
  12     return {s: pd.read_csv(os.path.join(SUB, 'normalization', s + '.csv'), dtype=str, keep_default_na=False)
  13             for s in SOURCES}
  14 
  15 
  16 def views(df):
  17     tr = df['tracks'].map(lambda s: ' '.join(key(t) for t in json.loads(s)) if s else '')
  18     return {
  19         'title': df['name'].map(key),
  20         'artist_title': (df['artist'] + ' ' + df['name']).map(key),
  21         'tracks': tr,
  22     }
  23 
  24 
  25 def topk(a_txt, b_txt, analyzer, ngram, k):
  26     vec = TfidfVectorizer(analyzer=analyzer, ngram_range=ngram, min_df=1, sublinear_tf=True)
  27     vec.fit(pd.concat([a_txt, b_txt]))
  28     A, B = vec.transform(a_txt), vec.transform(b_txt)
  29     out = set()
  30     for i0 in range(0, A.shape[0], 2000):
  31         S = (A[i0:i0 + 2000] @ B.T).toarray()
  32         idx = np.argpartition(-S, min(k, S.shape[1] - 1), axis=1)[:, :k]
  33         for r in range(S.shape[0]):
  34             for c in idx[r]:
  35                 if S[r, c] > 0.2:
  36                     out.add((i0 + r, c))
  37     return out
  38 
  39 
  40 def block(norm):
  41     pairs = set()
  42     V = {s: views(norm[s]) for s in SOURCES}
  43     for s1, s2 in [('discogs', 'lastfm'), ('discogs', 'musicbrainz'), ('lastfm', 'musicbrainz')]:
  44         got = set()
  45         for v, an, ng in [('title', 'char_wb', (3, 3)), ('artist_title', 'char_wb', (3, 3)), ('tracks', 'word', (1, 2))]:
  46             a, b = V[s1][v], V[s2][v]
  47             ma, mb = a != '', b != ''
  48             ia, ib = np.where(ma)[0], np.where(mb)[0]
  49             # query from the smaller side and from the larger side
  50             for i, j in topk(a[ma].reset_index(drop=True), b[mb].reset_index(drop=True), an, ng, K):
  51                 got.add((ia[i], ib[j]))
  52             for j, i in topk(b[mb].reset_index(drop=True), a[ma].reset_index(drop=True), an, ng, K):
  53                 got.add((ia[i], ib[j]))
  54         ids1, ids2 = norm[s1]['record_id'].values, norm[s2]['record_id'].values
  55         print(s1, s2, len(got))
  56         pairs |= {(ids1[i], ids2[j]) for i, j in got}
  57     return pd.DataFrame(sorted(pairs), columns=['id1', 'id2'])
  58 
  59 
  60 if __name__ == '__main__':
  61     cand = block(load_norm())
  62     write_csv(cand, os.path.join(SUB, 'blocking', 'candidates.csv'))
  63     print('candidates', len(cand))
<<<END FILE work/blocking.py>>>
<<<FILE work/common.py (59 lines)>>>
   1 import ast, json, os, re, unicodedata
   2 import pandas as pd
   3 import ftfy
   4 from unidecode import unidecode
   5 
   6 WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   7 DATA = os.path.join(WS, 'task/input/data')
   8 SUB = os.path.join(WS, 'submission')
   9 CACHE = os.path.join(WS, 'work/cache')
  10 SOURCES = ['discogs', 'lastfm', 'musicbrainz']
  11 ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
  12 
  13 COLMAP = {
  14     'discogs': {'rec_uid': 'id', 'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date',
  15                 'origin_loc': 'release-country', 'duration': 'duration', 'imprint': 'label',
  16                 'category': 'genre', 'tracks_track-name': 'tracks'},
  17     'lastfm': {'item_code': 'id', 'album_title': 'name', 'band': 'artist', 'album_length': 'duration',
  18                'tracks_track-name': 'tracks'},
  19     'musicbrainz': {'Attribute_1': 'id', 'Attribute_2': 'name', 'Attribute_3': 'artist',
  20                     'Attribute_4': 'release-date', 'Attribute_5': 'release-country',
  21                     'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
  22 }
  23 
  24 
  25 def write_csv(df, path):
  26     os.makedirs(os.path.dirname(path), exist_ok=True)
  27     df.to_csv(path + '.tmp', index=False)
  28     os.replace(path + '.tmp', path)
  29 
  30 
  31 def load_raw(src):
  32     return pd.read_csv(os.path.join(DATA, src + '.csv'), dtype=str, keep_default_na=False)
  33 
  34 
  35 def fix(s):
  36     s = ftfy.fix_text(s or '')
  37     return re.sub(r'\s+', ' ', s).strip()
  38 
  39 
  40 def parse_list(s):
  41     if not s:
  42         return []
  43     try:
  44         v = ast.literal_eval(s)
  45         if isinstance(v, (list, tuple)):
  46             return [fix(str(x)) for x in v if str(x).strip()]
  47     except Exception:
  48         pass
  49     return [fix(s)]
  50 
  51 
  52 def key(s):
  53     """Loose comparison key: ascii, lowercase, alphanumeric tokens."""
  54     s = unidecode(ftfy.fix_text(s or '')).lower().replace('&', ' and ')
  55     return ' '.join(re.findall(r'[a-z0-9]+', s))
  56 
  57 
  58 def tokens(s):
  59     return key(s).split()
<<<END FILE work/common.py>>>
<<<FILE work/feat_run.py (17 lines)>>>
   1 import os, sys, time
   2 import pandas as pd
   3 from multiprocessing import Pool
   4 from common import *
   5 from blocking import load_norm
   6 import features
   7 norm = load_norm()
   8 def job(chunk):
   9     return features.compute(chunk, norm)
  10 if __name__ == '__main__':
  11     cand = pd.read_csv(os.path.join(SUB, 'blocking', 'candidates.csv'), dtype=str)
  12     chunks = [cand.iloc[i:i+20000] for i in range(0, len(cand), 20000)]
  13     with Pool(int(sys.argv[1]) if len(sys.argv) > 1 else 16) as p:
  14         F = pd.concat(p.map(job, chunks), ignore_index=True)
  15     os.makedirs(CACHE, exist_ok=True)
  16     F.to_pickle(os.path.join(CACHE, 'features.pkl'))
  17     print(F.shape)
<<<END FILE work/feat_run.py>>>
<<<FILE work/features.py (141 lines)>>>
   1 """Pairwise similarity features for candidate pairs."""
   2 import json, os, re
   3 import numpy as np
   4 import pandas as pd
   5 from rapidfuzz import fuzz, process
   6 from common import *
   7 
   8 ART_STOP = {'and', 'feat', 'featuring', 'ft', 'with', 'vs'}
   9 
  10 
  11 def art_tokens(s):
  12     s = re.sub(r'\(\d+\)', ' ', s or '')  # discogs disambiguation "(2)"
  13     raw = re.findall(r"[^\s|,/&]+", unidecode(s).lower())
  14     out = []
  15     for t in raw:
  16         abbr = t.endswith('.') and len(re.sub(r'\W', '', t)) == 1
  17         k = re.sub(r'[^a-z0-9]', '', t)
  18         if k and k not in ART_STOP:
  19             out.append((k, abbr))
  20     return out
  21 
  22 
  23 def _tok_match(x, y):
  24     (tx, ax), (ty, ay) = x, y
  25     if tx == ty:
  26         return 1.0
  27     if ax or ay:
  28         return 1.0 if tx[0] == ty[0] and not (ax and ay) else 0.0
  29     if min(len(tx), len(ty)) > 3:
  30         r = fuzz.ratio(tx, ty) / 100
  31         return r if r >= 0.8 else 0.0
  32     return 0.0
  33 
  34 
  35 def _dice(A, B):
  36     """Greedy token alignment; unmatched 'the' tokens are ignored."""
  37     if not A or not B:
  38         return 0.0
  39     cand = sorted(((_tok_match(x, y), i, j) for i, x in enumerate(A) for j, y in enumerate(B)), reverse=True)
  40     ua, ub, tot = set(), set(), 0.0
  41     for sc, i, j in cand:
  42         if sc <= 0:
  43             break
  44         if i in ua or j in ub:
  45             continue
  46         ua.add(i); ub.add(j); tot += sc
  47     na = len(A) - sum(1 for i, t in enumerate(A) if i not in ua and t[0] == 'the')
  48     nb = len(B) - sum(1 for j, t in enumerate(B) if j not in ub and t[0] == 'the')
  49     return 2 * tot / max(na + nb, 1)
  50 
  51 
  52 def artist_sim(a, b):
  53     va = [a] + (a.split('|') if '|' in a else [])
  54     vb = [b] + (b.split('|') if '|' in b else [])
  55     best = 0.0
  56     for x in va:
  57         for y in vb:
  58             best = max(best, _dice(art_tokens(x), art_tokens(y)))
  59     return best
  60 
  61 
  62 def strip_paren(s):
  63     return re.sub(r'\s*[\(\[].*?[\)\]]', '', s)
  64 
  65 
  66 def title_sims(a, b):
  67     ka, kb = key(a), key(b)
  68     pa, pb = key(strip_paren(a)), key(strip_paren(b))
  69     na, nb = set(re.findall(r'\d+', ka)), set(re.findall(r'\d+', kb))
  70     return (fuzz.ratio(ka, kb) / 100, fuzz.token_set_ratio(ka, kb) / 100,
  71             fuzz.ratio(pa, pb) / 100, float(ka == kb), float(bool(na ^ nb)))
  72 
  73 
  74 IDF = {}
  75 
  76 
  77 def build_idf(norm):
  78     from collections import Counter
  79     c = Counter()
  80     n = 0
  81     for s in SOURCES:
  82         for t in norm[s]['tracks']:
  83             if t:
  84                 n += 1
  85                 c.update({key(x) for x in json.loads(t)})
  86     IDF.clear()
  87     IDF.update({k: np.log(n / v) for k, v in c.items()})
  88     IDF['__max__'] = np.log(n)
  89 
  90 
  91 def track_sims(ta, tb):
  92     if not ta or not tb:
  93         return (np.nan,) * 6
  94     A, B = [key(t) for t in ta], [key(t) for t in tb]
  95     M = process.cdist(A, B, scorer=fuzz.ratio) / 100
  96     ra, rb = M.max(axis=1), M.max(axis=0)
  97     sa, sb = ra.mean(), rb.mean()
  98     exact = len(set(A) & set(B)) / max(len(set(A) | set(B)), 1)
  99     mx = IDF['__max__']
 100     wa = np.array([IDF.get(x, mx) for x in A]); wb = np.array([IDF.get(x, mx) for x in B])
 101     cov_a = (wa * (ra >= 0.85)).sum() / wa.sum() if wa.sum() > 0 else 0
 102     cov_b = (wb * (rb >= 0.85)).sum() / wb.sum() if wb.sum() > 0 else 0
 103     ua = {x: w for x, w, r in zip(A, wa, ra) if r >= 0.85}
 104     ub = {x: w for x, w, r in zip(B, wb, rb) if r >= 0.85}
 105     info = min(sum(ua.values()), sum(ub.values()))
 106     return (min(sa, sb), max(sa, sb), exact, min(cov_a, cov_b), info, min(len(A), len(B)))
 107 
 108 
 109 def compute(cand, norm):
 110     rec = {}
 111     for s in SOURCES:
 112         for d in norm[s].to_dict('records'):
 113             rec[d['record_id']] = {
 114                 'name': d['name'], 'artist': d['artist'], 'date': d['release-date'],
 115                 'country': d['release-country'],
 116                 'tracks': json.loads(d['tracks']) if d['tracks'] else [],
 117                 'dur': int(d['duration']) if d['duration'] else None}
 118     if not IDF:
 119         build_idf(norm)
 120     rows = []
 121     for i1, i2 in zip(cand.id1, cand.id2):
 122         a, b = rec[i1], rec[i2]
 123         t = title_sims(a['name'], b['name'])
 124         ar = artist_sim(a['artist'], b['artist'])
 125         tr = track_sims(a['tracks'], b['tracks'])
 126         ntr = (len(a['tracks']), len(b['tracks']))
 127         dd = abs(a['dur'] - b['dur']) if a['dur'] and b['dur'] else np.nan
 128         dr = dd / max(a['dur'], b['dur']) if dd == dd else np.nan
 129         if a['date'] and b['date']:
 130             de = float(a['date'] == b['date']); ye = float(a['date'][:4] == b['date'][:4])
 131         else:
 132             de = ye = np.nan
 133         ce = float(key(a['country']) == key(b['country'])) if a['country'] and b['country'] else np.nan
 134         rows.append((*t, ar, *tr, ntr[0] == ntr[1] if ntr[0] and ntr[1] else np.nan,
 135                      dd, dr, de, ye, ce))
 136     cols = ['t_ratio', 't_set', 't_core', 't_exact', 't_numdiff', 'artist', 'tr_min', 'tr_max', 'tr_exact',
 137             'tr_wcov', 'tr_info', 'tr_n',
 138             'ntr_eq', 'dur_diff', 'dur_rel', 'date_eq', 'year_eq', 'country_eq']
 139     F = pd.DataFrame(rows, columns=cols)
 140     F['ntr_eq'] = F['ntr_eq'].astype(float)
 141     return pd.concat([cand.reset_index(drop=True), F], axis=1)
<<<END FILE work/features.py>>>
<<<FILE work/fusion.py (110 lines)>>>
   1 """Stage 6: clustering into entities (connected components of accepted edges) and attribute fusion."""
   2 import json, os
   3 from collections import Counter
   4 import pandas as pd
   5 from common import *
   6 from blocking import load_norm
   7 
   8 # source preference per attribute (first non-empty wins unless a voting rule applies)
   9 PREF = {
  10     'name': ['discogs', 'musicbrainz', 'lastfm'],
  11     'artist': ['discogs', 'musicbrainz', 'lastfm'],
  12     'release-date': ['musicbrainz', 'discogs'],
  13     'release-country': ['discogs', 'musicbrainz'],
  14     'label': ['discogs'],
  15     'genre': ['discogs'],
  16     'tracks': ['discogs', 'musicbrainz', 'lastfm'],
  17     'duration': ['musicbrainz', 'discogs', 'lastfm'],
  18 }
  19 
  20 
  21 def is_placeholder_date(d):
  22     return d.endswith('-01-01')
  23 
  24 
  25 def fuse_date(vals):
  26     """vals: list of (src, rid, value). Prefer a specific day over a YYYY-01-01 placeholder."""
  27     vals = [v for v in vals if v[2]]
  28     if not vals:
  29         return '', []
  30     order = {s: i for i, s in enumerate(PREF['release-date'])}
  31     vals.sort(key=lambda v: (is_placeholder_date(v[2]), order.get(v[0], 9)))
  32     best = vals[0][2]
  33     return best, [v[1] for v in vals if v[2] == best]
  34 
  35 
  36 def fuse_duration(vals):
  37     vals = [(s, r, int(v)) for s, r, v in vals if v]
  38     if not vals:
  39         return '', []
  40     # values within 5 s of each other support each other; pick the best-supported, then by preference
  41     order = {s: i for i, s in enumerate(PREF['duration'])}
  42     best = max(vals, key=lambda v: (sum(abs(v[2] - w[2]) <= 5 for w in vals), -order[v[0]]))
  43     return str(best[2]), [r for s, r, v in vals if abs(v - best[2]) <= 5]
  44 
  45 
  46 def fuse_pref(attr, vals):
  47     vals = [v for v in vals if v[2]]
  48     if not vals:
  49         return '', []
  50     order = {s: i for i, s in enumerate(PREF[attr])}
  51     vals = [v for v in vals if v[0] in order]
  52     if not vals:
  53         return '', []
  54     vals.sort(key=lambda v: order[v[0]])
  55     best = vals[0][2]
  56     if attr in ('name', 'artist', 'release-country'):
  57         support = [v[1] for v in vals if key(v[2]) == key(best)]
  58     else:
  59         support = [v[1] for v in vals if v[2] == best]
  60     return best, support
  61 
  62 
  63 def main():
  64     norm = load_norm()
  65     rec = {}
  66     for s in SOURCES:
  67         for d in norm[s].to_dict('records'):
  68             rec[d['record_id']] = (s, d)
  69     C = pd.read_csv(os.path.join(SUB, 'correspondences.csv'), dtype=str)
  70     parent = {}
  71 
  72     def find(x):
  73         parent.setdefault(x, x)
  74         while parent[x] != x:
  75             parent[x] = parent[parent[x]]
  76             x = parent[x]
  77         return x
  78     for a, b in zip(C.id1, C.id2):
  79         parent[find(a)] = find(b)
  80     groups = {}
  81     for rid in rec:
  82         groups.setdefault(find(rid), []).append(rid)
  83     mem, fused, prov = [], [], []
  84     for n, (root, rids) in enumerate(sorted(groups.items(), key=lambda kv: sorted(kv[1])[0])):
  85         cid = 'e%06d' % n
  86         rids = sorted(rids)
  87         for r in rids:
  88             mem.append((r, rec[r][0], cid))
  89         row = {'_id': cid}
  90         for a in ATTRS:
  91             vals = [(rec[r][0], r, rec[r][1][a]) for r in rids]
  92             if a == 'release-date':
  93                 v, sup = fuse_date(vals)
  94             elif a == 'duration':
  95                 v, sup = fuse_duration(vals)
  96             else:
  97                 v, sup = fuse_pref(a, vals)
  98             row[a] = v
  99             if v:
 100                 prov.append((cid, a, '|'.join(sup)))
 101         fused.append(row)
 102     write_csv(pd.DataFrame(mem, columns=['record_id', 'source', 'cluster_id']), os.path.join(SUB, 'membership.csv'))
 103     write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), os.path.join(SUB, 'fused.csv'))
 104     write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
 105     sizes = Counter(len(v) for v in groups.values())
 106     print('entities', len(fused), 'cluster sizes', dict(sizes))
 107 
 108 
 109 if __name__ == '__main__':
 110     main()
<<<END FILE work/fusion.py>>>
<<<FILE work/matching.py (152 lines)>>>
   1 """Stage 4+5: pairwise matching (two-view co-training, no external labels) and 1:1 / clustering.
   2 
   3 View A = title / artist / date / country / duration features.
   4 View B = tracklist features.
   5 Model A is trained on labels derived from view B (distinctive tracklist overlap), model B is trained on
   6 labels derived from model A's confident predictions. Scores are combined naive-Bayes style.
   7 """
   8 import os
   9 import numpy as np
  10 import pandas as pd
  11 from sklearn.ensemble import HistGradientBoostingClassifier
  12 from sklearn.model_selection import KFold
  13 from common import *
  14 
  15 FA = ['ts', 't_ratio', 't_set', 't_core', 't_exact', 't_numdiff', 'artist', 'dur_rel', 'date_eq', 'year_eq',
  16       'country_eq', 'p_dl', 'p_dm', 'p_lm']
  17 FB = ['tr_min', 'tr_max', 'tr_exact', 'tr_wcov', 'tr_info', 'tr_n', 'ntr_eq', 'p_dl', 'p_dm', 'p_lm']
  18 THRESH = 0.5
  19 
  20 
  21 def src_of(i):
  22     return {'discogs': 'discogs', 'lastFM': 'lastfm', 'mbrainz': 'musicbrainz'}[i.split('_')[0]]
  23 
  24 
  25 MODELS = {}
  26 TRAIN = False
  27 
  28 
  29 def oof_predict(X, y, mask, Xall, seed=0):
  30     """Fit on labelled rows (5-fold, out-of-fold for labelled rows), predict all rows.
  31     In rebuild mode the fold models are loaded from the cache instead of being trained."""
  32     pred = np.zeros(len(Xall))
  33     idx = np.where(mask)[0]
  34     kf = KFold(5, shuffle=True, random_state=seed)
  35     fold_of = np.full(len(Xall), -1)
  36     for f, (_, te) in enumerate(kf.split(idx)):
  37         fold_of[idx[te]] = f
  38     models = []
  39     for f in range(5):
  40         tr = idx[fold_of[idx] != f]
  41         if TRAIN:
  42             m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.1, max_leaf_nodes=31,
  43                                                l2_regularization=1.0, random_state=seed)
  44             m.fit(X[tr], y[tr])
  45             MODELS[(seed, f)] = m
  46         else:
  47             m = MODELS[(seed, f)]
  48         models.append(m)
  49         te = idx[fold_of[idx] == f]
  50         pred[te] = m.predict_proba(X[te])[:, 1]
  51     unl = np.where(~mask)[0]
  52     if len(unl):
  53         pred[unl] = np.mean([m.predict_proba(Xall[unl])[:, 1] for m in models], axis=0)
  54     return pred
  55 
  56 
  57 def logit(p):
  58     p = np.clip(p, 1e-4, 1 - 1e-4)
  59     return np.log(p / (1 - p))
  60 
  61 
  62 def score(F):
  63     F = F.copy()
  64     F['ts'] = np.maximum(F.t_ratio, F.t_core)
  65     p = F.id1.str.split('_').str[0] + '-' + F.id2.str.split('_').str[0]
  66     F['p_dl'] = (p == 'discogs-lastFM').astype(float)
  67     F['p_dm'] = (p == 'discogs-mbrainz').astype(float)
  68     F['p_lm'] = (p == 'lastFM-mbrainz').astype(float)
  69     XA, XB = F[FA].values, F[FB].values
  70     has_tr = F.tr_min.notna().values
  71 
  72     # labels from the track view: distinctive tracklists agree / clearly disagree
  73     posB = has_tr & (F.tr_wcov >= 0.9).values & (F.tr_info >= 12).values & (F.tr_n >= 2).values
  74     negB = has_tr & (F.tr_wcov <= 0.2).values & (F.tr_max < 0.5).values
  75     mA = posB | negB
  76     print('view-B labels: pos', posB.sum(), 'neg', negB.sum())
  77     pA = oof_predict(XA, posB.astype(int), mA, XA, seed=1)
  78 
  79     # labels from the title/artist view for the track model
  80     posA = has_tr & (pA >= 0.95)
  81     negA = has_tr & (pA <= 0.05)
  82     mB = posA | negA
  83     print('view-A labels: pos', posA.sum(), 'neg', negA.sum())
  84     pB = np.full(len(F), np.nan)
  85     sub = np.where(has_tr)[0]
  86     pB_sub = oof_predict(XB[sub], posA[sub].astype(int), mB[sub], XB[sub], seed=2)
  87     pB[sub] = pB_sub
  88     priorB = posA[mB].mean()
  89     llr = np.clip(logit(np.nan_to_num(pB, nan=0.5)) - logit(priorB), -8, 3)
  90     z = logit(pA) + np.where(has_tr, llr, 0.0)
  91     F['pA'], F['pB'] = pA, pB
  92     F['score'] = 1 / (1 + np.exp(-z))
  93     F['decision'] = (F.score >= THRESH).astype(int)
  94     return F
  95 
  96 
  97 def one_to_one_and_cluster(S):
  98     """Greedy 1:1 per source pair, then union edges in score order while each cluster keeps at most one
  99     record per source."""
 100     S = S[S.decision == 1].sort_values('score', ascending=False)
 101     used = set()
 102     keep = []
 103     for r in S.itertuples(index=False):
 104         if (r.id1, src_of(r.id2)) in used or (r.id2, src_of(r.id1)) in used:
 105             continue
 106         used.add((r.id1, src_of(r.id2)))
 107         used.add((r.id2, src_of(r.id1)))
 108         keep.append(r)
 109     parent, members = {}, {}
 110 
 111     def find(x):
 112         while parent.get(x, x) != x:
 113             x = parent[x]
 114         return x
 115     acc = []
 116     for r in keep:
 117         a, b = find(r.id1), find(r.id2)
 118         ma = members.get(a, {src_of(r.id1): r.id1})
 119         mb = members.get(b, {src_of(r.id2): r.id2})
 120         if a == b:
 121             acc.append(r)
 122             continue
 123         if set(ma) & set(mb):
 124             continue
 125         parent[b] = a
 126         members[a] = {**ma, **mb}
 127         members.pop(b, None)
 128         acc.append(r)
 129     return pd.DataFrame(acc)[['id1', 'id2', 'score']]
 130 
 131 
 132 if __name__ == '__main__':
 133     import pickle, sys
 134     TRAIN = '--train' in sys.argv
 135     mpath = os.path.join(WS, 'work', 'models', 'matcher_models.pkl')
 136     if not TRAIN:
 137         MODELS.update(pickle.load(open(mpath, 'rb')))
 138     F = pd.read_pickle(os.path.join(CACHE, 'features.pkl'))
 139     S = score(F)
 140     if TRAIN:
 141         os.makedirs(os.path.dirname(mpath), exist_ok=True)
 142         pickle.dump(MODELS, open(mpath, 'wb'))
 143     S[['id1', 'id2', 'score', 'pA', 'pB', 'decision'] + FA + FB].to_pickle(os.path.join(CACHE, 'scored.pkl'))
 144     out = S[['id1', 'id2', 'score', 'decision']].copy()
 145     out['score'] = out.score.round(6)
 146     write_csv(out, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
 147     C = one_to_one_and_cluster(S)
 148     C['score'] = C.score.round(6)
 149     write_csv(C, os.path.join(SUB, 'correspondences.csv'))
 150     pair = S.id1.str[:3] + '-' + S.id2.str[:3]
 151     print('decisions by pair', S[S.decision == 1].groupby(pair[S.decision == 1]).size().to_dict())
 152     print('correspondences', len(C), C.groupby(C.id1.str[:3] + '-' + C.id2.str[:3]).size().to_dict())
<<<END FILE work/matching.py>>>
<<<FILE work/normalize.py (118 lines)>>>
   1 """Stage 1+2: schema mapping and per-source normalization into the target format."""
   2 import json, os, re
   3 import pandas as pd
   4 from common import *
   5 
   6 COUNTRY = {
   7     'UK': 'United Kingdom of Great Britain and Northern Ireland',
   8     'US': 'United States of America', 'USA': 'United States of America',
   9     'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
  10     'North Korea': "Korea, Democratic People's Republic of",
  11     'Taiwan': 'Taiwan, Province of China', 'Venezuela': 'Venezuela, Bolivarian Republic of',
  12     'Bolivia': 'Bolivia, Plurinational State of', 'Macedonia': 'North Macedonia',
  13     'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Trinidad & Tobago': 'Trinidad and Tobago',
  14     'Reunion': 'Réunion',
  15 }
  16 
  17 GENRE = {
  18     'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Jazz': 'Jazz',
  19     'Funk / Soul': 'R&B / Soul', 'Folk, World, & Country': 'Folk', 'Hip Hop': 'Hip Hop / Rap',
  20     'Reggae': 'Reggae / Dub', 'Classical': 'Classical', 'Blues': 'Blues',
  21     'Stage & Screen': 'Soundtrack / Score', 'Latin': 'World Music',
  22 }
  23 
  24 
  25 def norm_date(s):
  26     s = (s or '').strip()
  27     if re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
  28         return s
  29     if re.fullmatch(r'\d{4}-\d{2}', s):
  30         return s + '-01'
  31     if re.fullmatch(r'\d{4}', s):
  32         return s + '-01-01'
  33     return ''
  34 
  35 
  36 def norm_dur(s):
  37     try:
  38         v = int(round(float(s)))
  39     except Exception:
  40         return ''
  41     return str(v) if 0 < v <= 86400 else ''
  42 
  43 
  44 def norm_genre(s):
  45     for g in (s or '').split('|'):
  46         if g.strip() in GENRE:
  47             return GENRE[g.strip()]
  48     return ''
  49 
  50 
  51 LFM_PREFIX = re.compile(r'^(\*popular\*|\[explicit\]|- new -|Album:)\s*', re.I)
  52 
  53 
  54 def clean_lastfm_title(t):
  55     t = ftfy.fix_text(t or '').strip()
  56     while True:
  57         t2 = LFM_PREFIX.sub('', t)
  58         if t2 == t:
  59             break
  60         t = t2
  61     raw = ftfy.fix_text(t)
  62     if ' -  ' in raw:  # "Artist -  Title" (double space marks the injected prefix)
  63         raw = raw.split(' -  ', 1)[1]
  64     return fix(raw)
  65 
  66 
  67 def uninvert(a):
  68     # MusicBrainz sort names: "Beatles, The" -> "The Beatles", "Swift, Taylor" -> "Taylor Swift"
  69     parts = a.split(', ')
  70     if len(parts) == 2 and '&' not in a and len(parts[1].split()) <= 3 and parts[1] and parts[0]:
  71         return parts[1] + ' ' + parts[0]
  72     return a
  73 
  74 
  75 def normalize(src):
  76     raw = load_raw(src)
  77     cm = COLMAP[src]
  78     out = pd.DataFrame({'record_id': raw[[k for k, v in cm.items() if v == 'id'][0]]})
  79     r = {v: raw[k] for k, v in cm.items() if v != 'id'}
  80     for a in ATTRS:
  81         out[a] = ''
  82     if src == 'lastfm':
  83         out['name'] = r['name'].map(clean_lastfm_title)
  84         out['artist'] = r['artist'].map(fix)
  85     elif src == 'musicbrainz':
  86         out['name'] = r['name'].map(fix)
  87         out['artist'] = r['artist'].map(fix).map(uninvert)
  88     else:
  89         out['name'] = r['name'].map(fix)
  90         out['artist'] = r['artist'].map(fix)
  91     if 'release-date' in r:
  92         out['release-date'] = r['release-date'].map(norm_date)
  93     if 'release-country' in r:
  94         out['release-country'] = r['release-country'].map(lambda s: COUNTRY.get(fix(s), fix(s)))
  95     if 'label' in r:
  96         out['label'] = r['label'].map(fix)
  97     if 'genre' in r:
  98         out['genre'] = r['genre'].map(norm_genre)
  99     out['tracks'] = r['tracks'].map(lambda s: json.dumps(parse_list(s), ensure_ascii=False) if parse_list(s) else '')
 100     out['duration'] = r['duration'].map(norm_dur)
 101     return out
 102 
 103 
 104 def sm_mapping():
 105     rows = []
 106     for src, cm in COLMAP.items():
 107         for k, v in cm.items():
 108             rows.append((src, k, 'music_release', v, 1.0))
 109     return pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'])
 110 
 111 
 112 if __name__ == '__main__':
 113     write_csv(sm_mapping(), os.path.join(SUB, 'sm_mapping.csv'))
 114     os.makedirs(CACHE, exist_ok=True)
 115     for s in SOURCES:
 116         n = normalize(s)
 117         write_csv(n, os.path.join(SUB, 'normalization', s + '.csv'))
 118         print(s, len(n), (n != '').mean().round(3).to_dict())
<<<END FILE work/normalize.py>>>
<<<FILE work/peek.py (9 lines)>>>
   1 import pandas as pd, numpy as np, sys
   2 F=pd.read_pickle('cache/features.pkl')
   3 N=pd.concat([pd.read_csv('../submission/normalization/%s.csv'%s,dtype=str,keep_default_na=False) for s in ['discogs','lastfm','musicbrainz']]).set_index('record_id')
   4 F['pair']=F.id1.str[:2]+'-'+F.id2.str[:2]
   5 F['ts']=np.maximum(F.t_ratio,F.t_core)
   6 def show(x,n=20):
   7     for r in x.sample(min(n,len(x)),random_state=1).itertuples():
   8         a,b=N.loc[r.id1],N.loc[r.id2]
   9         print(f'{r.ts:.2f} {r.artist:.2f} {r.tr_min:.2f} {r.dur_rel:.2f}|', a['name'][:35],'/',a.artist[:22],'||',b['name'][:35],'/',b.artist[:22], '|', a.tracks[:40],'||',b.tracks[:40])
<<<END FILE work/peek.py>>>
<<<FILE submission/report.md (81 lines)>>>
   1 # Music release integration — method report
   2 
   3 Pipeline: `work/rebuild.sh` → `normalize.py` → `blocking.py` → `feat_run.py` (features.py) → `matching.py` → `fusion.py`.
   4 No external labels were used. All the numbers below are my own diagnostics; none of them is a benchmark score.
   5 
   6 ## 1. Schema matching (`sm_mapping.csv`)
   7 I mapped the columns by hand using the source metadata descriptions, each with score 1.0. Discogs:
   8 title_str→name, performer→artist, pub_dt→release-date, origin_loc→release-country, imprint→label,
   9 category→genre, tracks_track-name→tracks, duration→duration. Last.fm: album_title, band, album_length,
  10 tracks. MusicBrainz: Attribute_2/3/4/5/6/9. The id columns map to `id`.
  11 
  12 ## 2. Normalization (`normalization/*.csv`)
  13 - Text: ftfy repairs mojibake (`BjÃƒÂ¶rk`→`Björk`), and repeated whitespace is collapsed.
  14 - Last.fm titles: I strip the injected prefixes `*popular*`, `[explicit]`, `- new -` and `Album:`, plus the
  15   `Artist -  Title` prefix (the double space marks it).
  16 - MusicBrainz artists: sort names are un-inverted when there is one comma (`Beatles, The`→`The Beatles`).
  17 - Dates: written as YYYY-MM-DD. A bare year becomes YYYY-01-01 and a year-month becomes YYYY-MM-01;
  18   MusicBrainz already uses YYYY-01-01 for most year-only releases.
  19 - Countries: Discogs short names are mapped to the ISO names MusicBrainz uses (UK→United Kingdom of Great
  20   Britain and Northern Ireland, Russia→Russian Federation, South Korea→Korea, Republic of, …). Market
  21   labels such as Europe, UK & Europe and USA & Canada are kept.
  22 - Genre: the first Discogs category that maps to a taxonomy Genre Name (Electronic→Electronic / Dance,
  23   Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub, Stage & Screen→Soundtrack / Score,
  24   Folk, World, & Country→Folk, Latin→World Music, others identical). Non-Music, Children's and
  25   Brass & Military are left empty.
  26 - Duration: an integer number of seconds; 0 is treated as missing. Tracks: a JSON list. Label: the raw
  27   Discogs value (multiple labels stay `|`-separated).
  28 
  29 ## 3. Blocking (`blocking/candidates.csv`)
  30 For each source pair (D–L, D–M, L–M) I take the union of the TF-IDF cosine top-15 neighbours, queried in
  31 both directions, over three views: title (char 3-grams), artist+title (char 3-grams) and the concatenated
  32 tracklist (word 1–2-grams), with a cosine floor of 0.2. This gives 1.31M candidate pairs. I kept recall
  33 high on purpose.
  34 
  35 ## 4. Matching (`matching/scored_pairs.csv`)
  36 - Features:
  37   - title: fuzzy ratio, token-set ratio, ratio without parentheticals, exact match, number mismatch;
  38   - artist: a Dice-style token alignment that understands the Last.fm abbreviations (`D. Bowie`) and
  39     multi-artist Discogs credits;
  40   - tracklist: fuzzy coverage in both directions, Jaccard, and IDF-weighted coverage and information mass
  41     over unique track keys, so generic tracks such as "Untitled" or "Intro" carry little weight;
  42   - duration relative difference, date and year equality, country equality.
  43 - Two-view self-training, with no manual labels:
  44   - View A (title, artist, date, country, duration) is a gradient-boosted model. Its training labels come
  45     from the track view: a positive is distinctive tracklist agreement (IDF-weighted coverage ≥ 0.9 and
  46     information ≥ 12); a negative is clear disagreement.
  47   - View B (tracklist features) is trained on view A's confident predictions (≥ 0.95 / ≤ 0.05).
  48   - Both use 5-fold out-of-fold predictions. The views are combined naive-Bayes style:
  49     logit(pA) + clip(LLR_B, −8, 3).
  50   - decision = score ≥ 0.5. The fitted fold models are saved in `work/models/`, so the rebuild does not
  51     retrain.
  52 
  53 ## 5. One-to-one and clustering (`correspondences.csv`)
  54 - Greedy one-to-one per source pair by descending score: each record gets at most one partner per other
  55   source, because the entity is a specific issue.
  56 - Edges are then added in score order, and an edge is skipped if it would put two records of the same
  57   source in one cluster.
  58 - Result: 9,330 accepted edges (D–L 3,068, D–M 3,098, L–M 3,164).
  59 - Consistency check: of the 1,702 three-source clusters, 1,622 have all three edges accepted
  60   (closed triangles).
  61 
  62 ## 6. Fusion (`membership.csv`, `fused.csv`, `fusion/provenance.csv`)
  63 Entities are the connected components of the accepted edges, with singletons kept: 29,547 entities.
  64 - name, artist, tracks: Discogs first, then MusicBrainz, then Last.fm. Discogs is the cleanest:
  65   MusicBrainz tracks are lowercased and contain typos, and Last.fm abbreviates artists.
  66 - release-date: a specific day is preferred over a YYYY-01-01 placeholder, then MusicBrainz over Discogs.
  67 - release-country, label, genre: Discogs first (it is issue-level and the only source of label and genre).
  68 - duration: the value with the most support within ±5 s across members wins, with ties broken
  69   MusicBrainz > Discogs > Last.fm. Last.fm durations agree with the other sources only ~25% of the time,
  70   while Discogs and MusicBrainz agree within 5 s 65% of the time.
  71 
  72 ## Known weaknesses
  73 - Different issues of the same album with identical tracklists (for example several 2Pac pressings)
  74   cannot be told apart from Last.fm, which has no date, country or label. In those cases the one-to-one
  75   step's pick among issues is close to arbitrary.
  76 - About half of the Last.fm records have no tracks. Their matches rest on title and artist alone, and the
  77   Last.fm word insertions and deletions make many of those decisions borderline (scores 0.3–0.7).
  78 - Date and country conflicts between Discogs and MusicBrainz are resolved by fixed source preference, not
  79   by evidence.
  80 - The self-training labels are my own heuristics; precision and recall have not been measured against
  81   ground truth.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music_release,id,1.0
   3 discogs,title_str,music_release,name,1.0
   4 discogs,performer,music_release,artist,1.0
   5 discogs,pub_dt,music_release,release-date,1.0
   6 discogs,origin_loc,music_release,release-country,1.0
   7 discogs,duration,music_release,duration,1.0
   8 discogs,imprint,music_release,label,1.0
   9 discogs,category,music_release,genre,1.0
  10 discogs,tracks_track-name,music_release,tracks,1.0
  11 lastfm,item_code,music_release,id,1.0
  12 lastfm,album_title,music_release,name,1.0
  13 lastfm,band,music_release,artist,1.0
  14 lastfm,album_length,music_release,duration,1.0
  15 lastfm,tracks_track-name,music_release,tracks,1.0
  16 musicbrainz,Attribute_1,music_release,id,1.0
  17 musicbrainz,Attribute_2,music_release,name,1.0
  18 musicbrainz,Attribute_3,music_release,artist,1.0
  19 musicbrainz,Attribute_4,music_release,release-date,1.0
  20 musicbrainz,Attribute_5,music_release,release-country,1.0
  21 musicbrainz,Attribute_6,music_release,duration,1.0
  22 musicbrainz,Attribute_9,music_release,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 35,663,562 bytes; CSV, 1,312,181 data rows; header: id1,id2
submission/correspondences.csv: 331,732 bytes; CSV, 9,330 data rows; header: id1,id2,score
submission/fused.csv: 8,712,110 bytes; CSV, 29,547 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 6,117,766 bytes; CSV, 191,497 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 46,803,342 bytes; CSV, 1,312,181 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,120,449 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,817,611 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,549,918 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,541,668 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/cache/features.pkl: 203,505,547 bytes; binary (.pkl), not opened
work/cache/scored.pkl: 308,480,912 bytes; binary (.pkl), not opened
work/models/matcher_models.pkl: 3,587,736 bytes; binary (.pkl), not opened