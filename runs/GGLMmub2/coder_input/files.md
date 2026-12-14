The files of workspace/work/ and workspace/submission/ as the run left them (91 files; pylibs/, bin/ and __pycache__/ left out). 35 files follow in full, each line with its number; then one line of facts per other file (56).
<<<FILE work/rebuild.sh (19 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every submission data file from saved artifacts.
   3 # No network, no interactive steps; the trained matcher is rebuilt from the
   4 # saved ADL label CSVs under work/adl/runs/ and saved embeddings in work/emb2/.
   5 set -e
   6 cd "$(dirname "$0")/.."
   7 PY=${PY:-python3}
   8 mkdir -p submission/normalization submission/blocking submission/matching submission/fusion
   9 
  10 $PY work/prep.py
  11 $PY work/normalize.py
  12 $PY work/block.py
  13 $PY work/features.py
  14 $PY work/match.py \
  15     work/adl/runs/lf_dc2-665b81c523a7/labels_final.csv \
  16     work/adl/runs/mb_dc2-79b007cc1165/labels_final.csv \
  17     work/adl/runs/mb_lf-da9bf1bb4cb8/labels_final.csv
  18 $PY work/cluster_fuse.py
  19 echo "rebuild complete"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/block.py (129 lines)>>>
   1 import csv, re, os, numpy as np
   2 
   3 SRC = ['discogs','lastfm','musicbrainz']
   4 STOP = {'the','a','an','of','and','&','-',"'"}
   5 
   6 def load(source):
   7     rows = {}
   8     order = []
   9     with open(f'submission/normalization/{source}.csv', newline='', encoding='utf-8') as fh:
  10         for r in csv.DictReader(fh):
  11             rows[r['record_id']] = r
  12             order.append(r['record_id'])
  13     return rows, order
  14 
  15 def toks(s):
  16     return set(t for t in re.findall(r'[a-z0-9]+', s.lower()) if t not in STOP)
  17 
  18 def atoks(s):
  19     # artist tokens, keep first letters for abbreviation matching handled in features
  20     return set(t for t in re.findall(r'[a-z0-9]+', s.lower()) if t not in STOP)
  21 
  22 data, order = {}, {}
  23 for s in SRC:
  24     data[s], order[s] = load(s)
  25 
  26 emb = {s: np.load(f'work/emb2/{s}.npy') for s in SRC}
  27 emb_id = {}
  28 for s in SRC:
  29     emb_id[s] = {rid: i for i, rid in enumerate(order[s])}
  30     # emb matrices are row-aligned with work/{s}_flat.csv, which follows source order
  31     # verify same order as normalization
  32     with open(f'work/{s}_flat.csv', newline='', encoding='utf-8') as fh:
  33         flat_ids = [r['id'] for r in csv.DictReader(fh)]
  34     assert flat_ids == order[s], (s, 'order mismatch')
  35 
  36 def norm(sim):
  37     n = np.linalg.norm(sim, axis=1, keepdims=True)
  38     n[n == 0] = 1
  39     return sim / n
  40 
  41 E = {s: norm(emb[s]) for s in SRC}
  42 
  43 pairs = set()
  44 NN_K = 8
  45 COS_MIN = 0.55
  46 sides = [('discogs','lastfm'), ('discogs','musicbrainz'), ('lastfm','musicbrainz')]
  47 for a, b in sides:
  48     sim = E[a] @ E[b].T
  49     for i in range(sim.shape[0]):
  50         row = sim[i]
  51         idx = np.argpartition(-row, min(NN_K, len(row)-1))[:NN_K]
  52         for j in idx:
  53             if row[j] >= COS_MIN:
  54                 rid1, rid2 = order[a][i], order[b][j]
  55                 pairs.add((rid1, rid2) if rid1 < rid2 else (rid2, rid1))
  56     for j in range(sim.shape[1]):
  57         col = sim[:, j]
  58         idx = np.argpartition(-col, min(NN_K, len(col)-1))[:NN_K]
  59         for i in idx:
  60             if col[i] >= COS_MIN:
  61                 rid1, rid2 = order[a][i], order[b][j]
  62                 pairs.add((rid1, rid2) if rid1 < rid2 else (rid2, rid1))
  63     del sim
  64     print(f'emb NN {a}-{b}: cum {len(pairs)}', flush=True)
  65 
  66 # exact normalized title blocks
  67 title_map = {}
  68 for s in SRC:
  69     for rid, r in data[s].items():
  70         t = re.sub(r'[^a-z0-9]+', ' ', r['name'].lower()).strip()
  71         if t:
  72             title_map.setdefault(t, []).append((s, rid))
  73 n_blocks = 0
  74 for t, members in title_map.items():
  75     srcs = set(s for s, _ in members)
  76     if len(srcs) > 1:
  77         n_blocks += 1
  78         for i in range(len(members)):
  79             for j in range(i+1, len(members)):
  80                 (sa, ra), (sb, rb) = members[i], members[j]
  81                 if sa != sb:
  82                     pairs.add((ra, rb) if ra < rb else (rb, ra))
  83 print('exact title blocks:', n_blocks, 'cum', len(pairs), flush=True)
  84 
  85 # token-signature blocking: shared rare title tokens + artist first-letter compat
  86 inv = {}
  87 for s in SRC:
  88     for rid, r in data[s].items():
  89         tt = toks(r['name'])
  90         for t in tt:
  91             inv.setdefault(t, []).append((s, rid, tt))
  92 rare = {t: m for t, m in inv.items() if 2 <= len(m) <= 60}
  93 cand2 = set()
  94 for t, members in rare.items():
  95     for i in range(len(members)):
  96         (sa, ra, ta) = members[i]
  97         for j in range(i+1, len(members)):
  98             (sb, rb, tb) = members[j]
  99             if sa == sb: continue
 100             if len(ta & tb) >= 2:
 101                 # artist compat: share a token or one token is prefix of other
 102                 aa = atoks(data[sa][ra]['artist']); ab = atoks(data[sb][rb]['artist'])
 103                 ok = False
 104                 if aa and ab:
 105                     if aa & ab: ok = True
 106                     else:
 107                         for x in aa:
 108                             for y in ab:
 109                                 if len(x) >= 3 and len(y) >= 3 and (x.startswith(y) or y.startswith(x)):
 110                                     ok = True; break
 111                             if ok: break
 112                 if ok:
 113                     cand2.add((ra, rb) if ra < rb else (rb, ra))
 114 pairs |= cand2
 115 print('token blocking:', len(cand2), 'total', len(pairs), flush=True)
 116 
 117 by_pair = {p: 0 for p in sides}
 118 for r1, r2 in pairs:
 119     sa = 'discogs' if r1.startswith('discogs') else ('lastfm' if r1.startswith('lastFM') else 'musicbrainz')
 120     sb = 'discogs' if r2.startswith('discogs') else ('lastfm' if r2.startswith('lastFM') else 'musicbrainz')
 121     key = (sa, sb) if (sa, sb) in by_pair else (sb, sa)
 122     by_pair[key] += 1
 123 print(by_pair)
 124 
 125 with open('submission/blocking/candidates.csv.tmp','w',newline='',encoding='utf-8') as fh:
 126     w = csv.writer(fh); w.writerow(['id1','id2'])
 127     w.writerows(sorted(pairs))
 128 os.replace('submission/blocking/candidates.csv.tmp','submission/blocking/candidates.csv')
 129 print('candidates:', len(pairs))
<<<END FILE work/block.py>>>
<<<FILE work/cluster_fuse.py (198 lines)>>>
   1 import csv, re, os, sys
   2 from collections import Counter, defaultdict
   3 
   4 THRESH = float(open('work/threshold.txt').read().strip().strip())
   5 
   6 SRC = ['discogs','lastfm','musicbrainz']
   7 data = {}
   8 for s in SRC:
   9     data[s] = {}
  10     with open(f'submission/normalization/{s}.csv', newline='', encoding='utf-8') as fh:
  11         for r in csv.DictReader(fh):
  12             data[s][r['record_id']] = r
  13 
  14 def src(rid):
  15     return 'discogs' if rid.startswith('discogs') else ('lastfm' if rid.startswith('lastFM') else 'musicbrainz')
  16 
  17 # ---- one-to-one greedy per source pair above threshold ----
  18 cands = []
  19 with open('submission/matching/scored_pairs.csv', newline='') as fh:
  20     for r in csv.DictReader(fh):
  21         if r['decision'] == '1' and float(r['score']) >= THRESH:
  22             cands.append((r['id1'], r['id2'], float(r['score'])))
  23 cands.sort(key=lambda x: -x[2])
  24 # one-to-one PER SOURCE PAIR: a record may keep one partner per other source
  25 used = defaultdict(set)   # rid -> set of partner sources
  26 accepted = []
  27 for a, b, sc in cands:
  28     sa, sb = src(a), src(b)
  29     if sb in used[a] or sa in used[b]:
  30         continue
  31     used[a].add(sb); used[b].add(sa)
  32     accepted.append((a, b, sc))
  33 print('accepted one-to-one edges:', len(accepted))
  34 
  35 with open('submission/correspondences.csv.tmp','w',newline='') as fh:
  36     w = csv.writer(fh); w.writerow(['id1','id2','score'])
  37     for a, b, sc in accepted:
  38         w.writerow([a, b, f'{sc:.4f}'])
  39 os.replace('submission/correspondences.csv.tmp','submission/correspondences.csv')
  40 
  41 # ---- constrained union-find: refuse merges that put two same-source
  42 # records with conflicting evidence into one cluster ----
  43 parent = {}
  44 def find(x):
  45     while parent.setdefault(x, x) != x:
  46         parent[x] = parent[parent[x]]; x = parent[x]
  47     return x
  48 def group(x):
  49     return [k for k in parent if find(k) == x]
  50 
  51 def conflict(a, b):
  52     ra, rb = data[src(a)][a], data[src(b)][b]
  53     da, db = ra['duration'], rb['duration']
  54     if da and db:
  55         i, j = int(da), int(db)
  56         if abs(i-j) / max(i, j) > 0.15: return True
  57     ta = set(t.strip().lower() for t in ra['tracks'].split('|') if t.strip())
  58     tb = set(t.strip().lower() for t in rb['tracks'].split('|') if t.strip())
  59     if ta and tb and len(ta & tb) / len(ta | tb) < 0.5: return True
  60     ya, yb = ra['release-date'][:4], rb['release-date'][:4]
  61     if ya and yb and ya != yb and abs(int(ya)-int(yb)) >= 3: return True
  62     return False
  63 
  64 def clusters_conflict(ca, cb):
  65     for a in ca:
  66         for b in cb:
  67             if src(a) == src(b) and conflict(a, b):
  68                 return True
  69     return False
  70 
  71 kept_edges = []
  72 for a, b, sc in accepted:
  73     ra, rb = find(a), find(b)
  74     if ra == rb: continue
  75     if clusters_conflict(group(ra), group(rb)):
  76         continue
  77     parent[ra] = rb
  78     kept_edges.append((a, b, sc))
  79 accepted = kept_edges
  80 print('edges kept after conflict guard:', len(accepted))
  81 
  82 adj = defaultdict(set)
  83 for a, b, _ in accepted:
  84     adj[a].add(b); adj[b].add(a)
  85 seen = set()
  86 clusters = []
  87 for rid in adj:
  88     if rid in seen: continue
  89     stack = [rid]; comp = []
  90     seen.add(rid)
  91     while stack:
  92         x = stack.pop(); comp.append(x)
  93         for y in adj[x]:
  94             if y not in seen:
  95                 seen.add(y); stack.append(y)
  96     clusters.append(sorted(comp))
  97 print('multi-member clusters:', len(clusters))
  98 
  99 # singleton clusters for every unmatched record
 100 allids = []
 101 for s in SRC:
 102     allids.extend(data[s])
 103 cid = 0
 104 rows = []
 105 fused = []
 106 prov = []
 107 for comp in clusters:
 108     cid += 1
 109     e = f'e{cid:06d}'
 110     for rid in comp:
 111         rows.append((rid, src(rid), e))
 112     fused.append((e, comp))
 113 for rid in allids:
 114     if rid not in adj:
 115         cid += 1
 116         e = f'e{cid:06d}'
 117         rows.append((rid, src(rid), e))
 118         fused.append((e, [rid]))
 119 
 120 with open('submission/membership.csv.tmp','w',newline='') as fh:
 121     w = csv.writer(fh); w.writerow(['record_id','source','cluster_id'])
 122     w.writerows(rows)
 123 os.replace('submission/membership.csv.tmp','submission/membership.csv')
 124 
 125 # ---- fusion ----
 126 PRIO = {'musicbrainz':0,'discogs':1,'lastfm':2}
 127 def members(comp):
 128     return [(rid, data[src(rid)][rid]) for rid in comp]
 129 
 130 def pick(comp, attr, mode='prio'):
 131     vals = [(rid, r[attr]) for rid, r in members(comp) if r[attr]]
 132     if not vals: return '', []
 133     if mode == 'prio':
 134         vals.sort(key=lambda x: PRIO[src(x[0])])
 135         return vals[0][1], [vals[0][0]]
 136     if mode == 'majority':
 137         c = Counter(v for _, v in vals)
 138         top = c.most_common()
 139         bestn = top[0][1]
 140         cands = [v for v, n in top if n == bestn]
 141         cands.sort(key=lambda v: min(PRIO[src(rid)] for rid, vv in vals if vv == v))
 142         v = cands[0]
 143         return v, [rid for rid, vv in vals if vv == v]
 144 
 145 def fuse_name_artist(comp, attr):
 146     # token-based equality; pick value from highest-prio source, tie by longest
 147     vals = [(rid, r[attr]) for rid, r in members(comp) if r[attr]]
 148     if not vals: return '', []
 149     def key(v): return ' '.join(sorted(re.findall(r'[a-z0-9]+', v.lower())))
 150     groups = defaultdict(list)
 151     for rid, v in vals: groups[key(v)].append((rid, v))
 152     best = max(groups.values(), key=lambda g: len(g))
 153     best.sort(key=lambda x: (PRIO[src(x[0])], -len(x[1])))
 154     return best[0][1], [best[0][0]]
 155 
 156 def fuse_tracks(comp):
 157     sets = [(rid, set(t.strip().lower() for t in r['tracks'].split('|') if t.strip()))
 158             for rid, r in members(comp) if r['tracks']]
 159     if not sets: return '', []
 160     # prefer maximal sets: drop sets that are strict subsets of another
 161     maximal = [x for x in sets if not any(x[1] < y[1] for y in sets)]
 162     # most common among maximal, tie by size then prio
 163     def rank(x):
 164         same = sum(1 for y in sets if y[1] == x[1])
 165         return (-same, -len(x[1]), PRIO[src(x[0])])
 166     best = sorted(maximal, key=rank)[0]
 167     rid, s = best
 168     return data[src(rid)][rid]['tracks'], [rid]
 169 
 170 def fuse_duration(comp):
 171     vals = [int(r['duration']) for _, r in members(comp) if r['duration']]
 172     if not vals: return '', []
 173     vals.sort()
 174     n = len(vals)
 175     med = vals[n//2] if n % 2 else (vals[n//2-1]+vals[n//2])//2
 176     return str(med), [rid for rid, r in members(comp) if r['duration']]
 177 
 178 with open('submission/fused.csv.tmp','w',newline='',encoding='utf-8') as fh:
 179     w = csv.writer(fh)
 180     w.writerow(['_id','name','artist','release-date','release-country','label','genre','tracks','duration'])
 181     with open('submission/fusion/provenance.csv.tmp','w',newline='') as fp:
 182         pw = csv.writer(fp); pw.writerow(['_id','attribute','record_ids'])
 183         for e, comp in fused:
 184             name, rn = fuse_name_artist(comp, 'name')
 185             artist, ra = fuse_name_artist(comp, 'artist')
 186             date, rd_ = pick(comp, 'release-date', 'majority')
 187             country, rc = pick(comp, 'release-country', 'majority')
 188             label, rl = pick(comp, 'label', 'majority')
 189             genre, rg = pick(comp, 'genre', 'majority')
 190             tracks, rt = fuse_tracks(comp)
 191             dur, rdu = fuse_duration(comp)
 192             w.writerow([e, name, artist, date, country, label, genre, tracks, dur])
 193             for attr, rids in [('name',rn),('artist',ra),('release-date',rd_),('release-country',rc),
 194                                ('label',rl),('genre',rg),('tracks',rt),('duration',rdu)]:
 195                 if rids: pw.writerow([e, attr, '|'.join(rids)])
 196 os.replace('submission/fused.csv.tmp','submission/fused.csv')
 197 os.replace('submission/fusion/provenance.csv.tmp','submission/fusion/provenance.csv')
 198 print('entities:', len(fused))
<<<END FILE work/cluster_fuse.py>>>
<<<FILE work/features.py (105 lines)>>>
   1 import csv, re, os, numpy as np
   2 from difflib import SequenceMatcher
   3 
   4 SRC = ['discogs','lastfm','musicbrainz']
   5 STOP = {'the','a','an','of','and','&'}
   6 
   7 data, idmap = {}, {}
   8 for s in SRC:
   9     data[s] = {}
  10     with open(f'submission/normalization/{s}.csv', newline='', encoding='utf-8') as fh:
  11         for r in csv.DictReader(fh):
  12             data[s][r['record_id']] = r
  13     idmap[s] = {rid: i for i, rid in enumerate(data[s])}
  14 emb = {s: np.load(f'work/emb2/{s}.npy') for s in SRC}
  15 E = {}
  16 for s in SRC:
  17     e = emb[s]; n = np.linalg.norm(e, axis=1, keepdims=True); n[n==0]=1
  18     E[s] = e/n
  19 
  20 def toks(s): return set(t for t in re.findall(r'[a-z0-9]+', s.lower()) if t not in STOP)
  21 
  22 def track_set(r):
  23     t = r['tracks']
  24     return set(x.strip().lower() for x in t.split('|') if x.strip()) if t else set()
  25 
  26 prefix_cache = {}
  27 def artist_compat(a, b):
  28     aa, ab = toks(a), toks(b)
  29     if not aa or not ab: return -1.0
  30     if aa & ab: return 1.0
  31     best = 0.0
  32     for x in aa:
  33         for y in ab:
  34             if len(x) >= 2 and len(y) >= 2 and (x.startswith(y) or y.startswith(x)):
  35                 best = max(best, min(len(x),len(y))/max(len(x),len(y)))
  36     return best
  37 
  38 PREFIX_RE = re.compile(r'^([\W_]+|album|explicit|popular|new|single|ep)[\s_:-]+', re.I)
  39 def clean_name(n):
  40     x = n.lower()
  41     x = re.sub(r'^[\[\(]?\s*(explicit|popular|album|new|single|ep|remastered)[\]\)]?[:\s\-]*', '', x)
  42     x = re.sub(r'^[\W_]+', '', x)
  43     return x
  44 
  45 def feats(r1, r2, cos):
  46     n1, n2 = r1['name'].lower(), r2['name'].lower()
  47     t1, t2 = toks(r1['name']), toks(r2['name'])
  48     tj = len(t1&t2)/len(t1|t2) if t1|t2 else 0.0
  49     tr = SequenceMatcher(None, n1, n2).ratio() if n1 and n2 else -1.0
  50     a1, a2 = toks(r1['artist']), toks(r2['artist'])
  51     aj = len(a1&a2)/len(a1|a2) if a1|a2 else 0.0
  52     ar = SequenceMatcher(None, r1['artist'].lower(), r2['artist'].lower()).ratio() if r1['artist'] and r2['artist'] else -1.0
  53     ac = artist_compat(r1['artist'], r2['artist'])
  54     d1, d2 = r1['duration'], r2['duration']
  55     if d1 and d2:
  56         dv = abs(int(d1)-int(d2)); dd = dv/max(int(d1),int(d2),1); dboth=1
  57     else:
  58         dv=-1; dd=-1; dboth=0
  59     k1, k2 = track_set(r1), track_set(r2)
  60     if k1 and k2:
  61         tkj = len(k1&k2)/len(k1|k2); tkc = len(k1&k2)/min(len(k1),len(k2)); tex = 1.0 if k1==k2 else 0.0
  62     else:
  63         tkj=-1; tkc=-1; tex=-1
  64     cn1, cn2 = clean_name(n1), clean_name(n2)
  65     ct1, ct2 = toks(cn1), toks(cn2)
  66     cj = len(ct1&ct2)/len(ct1|ct2) if ct1|ct2 else 0.0
  67     ccont = len(ct1&ct2)/min(len(ct1),len(ct2)) if ct1 and ct2 else 0.0
  68     tcont = len(t1&t2)/min(len(t1),len(t2)) if t1 and t2 else 0.0
  69     ddiff = min(abs(int(d1)-int(d2)),5000)/500.0 if d1 and d2 else -1.0
  70     dclose = 1.0 if (d1 and d2 and abs(int(d1)-int(d2))<=30) else 0.0
  71     dmiss = 1.0 if not (d1 and d2) else 0.0
  72     tc1 = len(k1) if k1 else -1; tc2 = len(k2) if k2 else -1
  73     tcd = abs(tc1-tc2)/max(tc1,tc2,1) if tc1>=0 and tc2>=0 else -1.0
  74     nld = abs(len(n1)-len(n2))/max(len(n1),len(n2),1)
  75     acont = len(a1&a2)/min(len(a1),len(a2)) if a1 and a2 else 0.0
  76     y1 = r1['release-date'][:4]; y2 = r2['release-date'][:4]
  77     if y1 and y2:
  78         yd = abs(int(y1)-int(y2)); yboth=1
  79     else:
  80         yd=-1; yboth=0
  81     c1, c2 = r1['release-country'].lower(), r2['release-country'].lower()
  82     cs = 1.0 if c1 and c2 and c1==c2 else (0.0 if c1 and c2 else -1.0)
  83     return [tj, tr, aj, ar, ac, dd, dboth, tkj, tkc, tex, yd, yboth, cs, cos,
  84             cj, ccont, tcont, ddiff, dclose, dmiss, tcd, nld, acont]
  85 
  86 src_of = {}
  87 for s in SRC:
  88     for rid in data[s]: src_of[rid] = s
  89 
  90 cands = []
  91 with open('submission/blocking/candidates.csv', newline='') as fh:
  92     for r in csv.DictReader(fh):
  93         cands.append((r['id1'], r['id2']))
  94 print(len(cands), 'candidates')
  95 
  96 out = np.zeros((len(cands), 23), dtype=np.float32)
  97 for i, (r1, r2) in enumerate(cands):
  98     s1, s2 = src_of[r1], src_of[r2]
  99     cos = float(E[s1][idmap[s1][r1]] @ E[s2][idmap[s2][r2]])
 100     out[i] = feats(data[s1][r1], data[s2][r2], cos)
 101 np.save('work/pair_features.npy', out)
 102 with open('work/pair_ids.csv','w',newline='') as fh:
 103     w = csv.writer(fh); w.writerow(['id1','id2'])
 104     w.writerows(cands)
 105 print('done')
<<<END FILE work/features.py>>>
<<<FILE work/match.py (64 lines)>>>
   1 import csv, numpy as np, sys
   2 
   3 ids = []
   4 with open('work/pair_ids.csv', newline='') as fh:
   5     for r in csv.DictReader(fh):
   6         ids.append((r['id1'], r['id2']))
   7 X = np.load('work/pair_features.npy')
   8 assert len(ids) == len(X)
   9 
  10 # ---- train on labels (pooled across source pairs) ----
  11 import pandas as pd
  12 lab = pd.concat([pd.read_csv(p) for p in sys.argv[1:]], ignore_index=True)
  13 pos = lab[lab.label==True] if lab.label.dtype==bool else lab[lab.label.astype(str).str.lower().isin(['true','1','1.0'])]
  14 neg = lab[~lab.index.isin(pos.index)]
  15 print('labels total', len(lab), 'pos', len(pos))
  16 
  17 lid = {}
  18 for i, (a, b) in enumerate(ids):
  19     lid[(a, b)] = i
  20     lid[(b, a)] = i
  21 yi = []
  22 yl = []
  23 for _, r in lab.iterrows():
  24     k = (str(r.id1), str(r.id2))
  25     if k in lid:
  26         yi.append(lid[k]); yl.append(1 if str(r.label).lower() in ('true','1','1.0') else 0)
  27 yi = np.array(yi); yl = np.array(yl)
  28 print('matched to candidates:', len(yi))
  29 
  30 from sklearn.model_selection import train_test_split
  31 from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
  32 from sklearn.metrics import f1_score, precision_score, recall_score
  33 tr_x, va_x, tr_y, va_y = train_test_split(X[yi], yl, test_size=0.25, random_state=0, stratify=yl)
  34 clf = RandomForestClassifier(n_estimators=400, min_samples_leaf=3, random_state=0, n_jobs=-1)
  35 clf.fit(tr_x, tr_y)
  36 pv = clf.predict_proba(va_x)[:, 1]
  37 best = None
  38 for t in [i/20 for i in range(4,20)]:
  39     f1 = f1_score(va_y, pv >= t)
  40     print(f't={t} F1={f1:.3f} P={precision_score(va_y, pv>=t, zero_division=0):.3f} R={recall_score(va_y, pv>=t, zero_division=0):.3f}')
  41     if best is None or f1 > best[1]: best = (t, f1)
  42 t = best[0]
  43 print('threshold', t)
  44 
  45 # train final model on all labels
  46 clf.fit(X[yi], yl)
  47 proba = clf.predict_proba(X)[:, 1]
  48 dec = (proba >= t).astype(int)
  49 
  50 with open('submission/matching/scored_pairs.csv.tmp','w',newline='') as fh:
  51     w = csv.writer(fh); w.writerow(['id1','id2','score','decision'])
  52     for (a, b), p, d in zip(ids, proba, dec):
  53         w.writerow([a, b, f'{p:.4f}', d])
  54 import os
  55 os.replace('submission/matching/scored_pairs.csv.tmp','submission/matching/scored_pairs.csv')
  56 
  57 np.save('work/proba.npy', proba)
  58 with open('work/threshold.txt','w') as fh: fh.write(str(t))
  59 with open('work/pair_scores_all.csv.tmp','w',newline='') as fh:
  60     w = csv.writer(fh); w.writerow(['id1','id2','score'])
  61     for (a, b), p in zip(ids, proba):
  62         w.writerow([a, b, f'{p:.4f}'])
  63 os.replace('work/pair_scores_all.csv.tmp','work/pair_scores_all.csv')
  64 print('scored', len(ids), 'accepted', int(dec.sum()))
<<<END FILE work/match.py>>>
<<<FILE work/normalize.py (154 lines)>>>
   1 import csv, re, ast, sys
   2 
   3 DATA='task/input/data'
   4 
   5 def parse_tracks(s):
   6     if not s or not s.strip(): return []
   7     try:
   8         v=ast.literal_eval(s)
   9         if isinstance(v,list): return [str(x).strip() for x in v if str(x).strip()]
  10     except Exception: pass
  11     return [s.strip()] if s.strip() else []
  12 
  13 def mojibake(s):
  14     for _ in range(3):
  15         try:
  16             fixed = s.encode('cp1252','strict').decode('utf-8','strict')
  17         except Exception:
  18             break
  19         if fixed == s:
  20             break
  21         s = fixed
  22     return s
  23 
  24 def clean(s):
  25     if s is None: return ''
  26     return mojibake(s.strip())
  27 
  28 COUNTRY_MAP = {
  29     'UK': 'United Kingdom of Great Britain and Northern Ireland',
  30     'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
  31     'USA': 'United States of America',
  32     'US': 'United States of America',
  33     'United States': 'United States of America',
  34     'U.S.A.': 'United States of America',
  35 }
  36 
  37 GENRE_MAP = {
  38     'Electronic': 'Electronic / Dance',
  39     'Rock': 'Rock',
  40     'Pop': 'Pop',
  41     'Jazz': 'Jazz',
  42     'Funk / Soul': 'R&B / Soul',
  43     'Folk': 'Folk',
  44     'Hip Hop': 'Hip Hop / Rap',
  45     'Reggae': 'Reggae / Dub',
  46     'Classical': 'Classical',
  47     'Blues': 'Blues',
  48     'Stage & Screen': 'Soundtrack / Score',
  49     'Latin': 'World Music',
  50 }
  51 
  52 def norm_genre(raw):
  53     g = raw.strip()
  54     if not g: return ''
  55     first = re.split(r'[|/,]', g)[0].strip()
  56     if first in GENRE_MAP: return GENRE_MAP[first]
  57     if g in GENRE_MAP: return GENRE_MAP[g]
  58     return ''  # leave ambiguous (Non-Music, Children's, Brass & Military) unmapped
  59 
  60 def norm_date(s):
  61     d = s.strip()
  62     if re.match(r'^\d{4}-\d{2}-\d{2}$', d):
  63         y = int(d[:4])
  64         return d if 1900 <= y <= 2016 else ''
  65     return ''
  66 
  67 def norm_dur(s):
  68     s = s.strip()
  69     if not s: return ''
  70     try:
  71         v = float(s)
  72     except ValueError:
  73         return ''
  74     if v <= 0: return ''
  75     return str(int(round(v)))
  76 
  77 def norm_country(s):
  78     c = s.strip()
  79     if not c: return ''
  80     return COUNTRY_MAP.get(c, c)
  81 
  82 TARGET = ['name','artist','release-date','release-country','label','genre','tracks','duration']
  83 
  84 def write_norm(source, rows):
  85     with open(f'submission/normalization/{source}.csv.tmp','w',newline='',encoding='utf-8') as fh:
  86         w = csv.writer(fh)
  87         w.writerow(['record_id']+TARGET)
  88         for r in rows:
  89             w.writerow([r['rid'], r['name'], r['artist'], r['date'], r['country'],
  90                         r['label'], r['genre'], r['tracks'], r['duration']])
  91     import os
  92     os.replace(f'submission/normalization/{source}.csv.tmp', f'submission/normalization/{source}.csv')
  93 
  94 with open(f'{DATA}/discogs.csv', newline='', encoding='utf-8') as fh:
  95     rows=[]
  96     for r in csv.DictReader(fh):
  97         rows.append({'rid': r['rec_uid'].strip(), 'name': clean(r['title_str']),
  98                      'artist': clean(r['performer']), 'date': norm_date(r['pub_dt']),
  99                      'country': norm_country(r['origin_loc']), 'label': clean(r['imprint']),
 100                      'genre': norm_genre(r['category']), 'tracks': '|'.join(parse_tracks(r['tracks_track-name'])),
 101                      'duration': norm_dur(r['duration'])})
 102 write_norm('discogs', rows)
 103 
 104 with open(f'{DATA}/lastfm.csv', newline='', encoding='utf-8') as fh:
 105     rows=[]
 106     for r in csv.DictReader(fh):
 107         title = clean(r['album_title']); art = clean(r['band'])
 108         m = re.match(r'^(.*?)\s+[-–—]\s+(.*)$', title)
 109         if m and art and m.group(1).strip().lower().replace('.','') == art.lower().replace('.',''):
 110             title = m.group(2).strip()
 111         rows.append({'rid': r['item_code'].strip(), 'name': title, 'artist': art,
 112                      'date':'', 'country':'', 'label':'', 'genre':'',
 113                      'tracks': '|'.join(parse_tracks(r['tracks_track-name'])),
 114                      'duration': norm_dur(r['album_length'])})
 115 write_norm('lastfm', rows)
 116 
 117 with open(f'{DATA}/musicbrainz.csv', newline='', encoding='utf-8') as fh:
 118     rows=[]
 119     for r in csv.DictReader(fh):
 120         rows.append({'rid': r['Attribute_1'].strip(), 'name': clean(r['Attribute_2']),
 121                      'artist': clean(r['Attribute_3']), 'date': norm_date(r['Attribute_4']),
 122                      'country': norm_country(r['Attribute_5']), 'label':'', 'genre':'',
 123                      'tracks': '|'.join(parse_tracks(r['Attribute_9'])),
 124                      'duration': norm_dur(r['Attribute_6'])})
 125 write_norm('musicbrainz', rows)
 126 
 127 # schema mapping
 128 with open('submission/sm_mapping.csv.tmp','w',newline='',encoding='utf-8') as fh:
 129     w = csv.writer(fh)
 130     w.writerow(['source_dataset','source_column','target_dataset','target_column','score'])
 131     rows = [
 132         ('discogs','title_str','music_release','name',1.0),
 133         ('discogs','performer','music_release','artist',1.0),
 134         ('discogs','pub_dt','music_release','release-date',1.0),
 135         ('discogs','origin_loc','music_release','release-country',1.0),
 136         ('discogs','imprint','music_release','label',1.0),
 137         ('discogs','category','music_release','genre',0.9),
 138         ('discogs','tracks_track-name','music_release','tracks',1.0),
 139         ('discogs','duration','music_release','duration',1.0),
 140         ('lastfm','album_title','music_release','name',0.95),
 141         ('lastfm','band','music_release','artist',1.0),
 142         ('lastfm','album_length','music_release','duration',1.0),
 143         ('lastfm','tracks_track-name','music_release','tracks',1.0),
 144         ('musicbrainz','Attribute_2','music_release','name',1.0),
 145         ('musicbrainz','Attribute_3','music_release','artist',1.0),
 146         ('musicbrainz','Attribute_4','music_release','release-date',1.0),
 147         ('musicbrainz','Attribute_5','music_release','release-country',1.0),
 148         ('musicbrainz','Attribute_6','music_release','duration',1.0),
 149         ('musicbrainz','Attribute_9','music_release','tracks',1.0),
 150     ]
 151     w.writerows(rows)
 152 import os
 153 os.replace('submission/sm_mapping.csv.tmp','submission/sm_mapping.csv')
 154 print('normalization done')
<<<END FILE work/normalize.py>>>
<<<FILE work/prep.py (68 lines)>>>
   1 import csv, re, ast, json, sys
   2 
   3 DATA='task/input/data'
   4 def parse_tracks(s):
   5     if not s or not s.strip(): return []
   6     try:
   7         v=ast.literal_eval(s)
   8         if isinstance(v,list): return [str(x).strip() for x in v if str(x).strip()]
   9     except Exception: pass
  10     return [s.strip()] if s.strip() else []
  11 
  12 def mojibake(s):
  13     if not s: return s
  14     for _ in range(3):
  15         try:
  16             fixed = s.encode('cp1252','strict').decode('utf-8','strict')
  17         except Exception:
  18             break
  19         if fixed == s:
  20             break
  21             break
  22         s = fixed
  23     return s
  24 
  25 def clean(s):
  26     if s is None: return ''
  27     return mojibake(s.strip())
  28 
  29 def load(name, cols):
  30     rows=[]
  31     with open(f'{DATA}/{name}.csv',newline='',encoding='utf-8') as fh:
  32         for r in csv.DictReader(fh):
  33             rows.append({c: r[c] for c in cols})
  34     return rows
  35 
  36 d=load('discogs',['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'])
  37 out=[['id','name','artist','date','country','duration','label','genre','tracks']]
  38 for r in d:
  39     dur=r['duration'].strip()
  40     dur='' if dur in ('','0') else dur
  41     out.append([r['rec_uid'],clean(r['title_str']),clean(r['performer']),clean(r['pub_dt']),clean(r['origin_loc']),dur,clean(r['imprint']),clean(r['category']),'|'.join(parse_tracks(r['tracks_track-name']))])
  42 with open('work/discogs_flat.csv','w',newline='',encoding='utf-8') as fh:
  43     w=csv.writer(fh); w.writerows(out)
  44 
  45 l=load('lastfm',['item_code','album_title','band','album_length','tracks_track-name'])
  46 out=[['id','name','artist','date','country','duration','label','genre','tracks']]
  47 for r in l:
  48     dur=r['album_length'].strip()
  49     dur='' if dur in ('','0') else dur
  50     title=clean(r['album_title'])
  51     art=clean(r['band'])
  52     # strip "Artist - " prefix pattern like "John B -  Fermats Theorem"
  53     m=re.match(r'^(.*?)\s+[-–—]\s+(.*)$',title)
  54     if m and art and m.group(1).strip().lower().replace('.','')==art.lower().replace('.',''):
  55         title=m.group(2).strip()
  56     out.append([r['item_code'],title,art,'','',dur,'','', '|'.join(parse_tracks(r['tracks_track-name']))])
  57 with open('work/lastfm_flat.csv','w',newline='',encoding='utf-8') as fh:
  58     w=csv.writer(fh); w.writerows(out)
  59 
  60 m=load('musicbrainz',['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'])
  61 out=[['id','name','artist','date','country','duration','label','genre','tracks']]
  62 for r in m:
  63     dur=r['Attribute_6'].strip()
  64     dur='' if dur in ('','0') else dur
  65     out.append([r['Attribute_1'],clean(r['Attribute_2']),clean(r['Attribute_3']),clean(r['Attribute_4']),clean(r['Attribute_5']),dur,'','', '|'.join(parse_tracks(r['Attribute_9']))])
  66 with open('work/musicbrainz_flat.csv','w',newline='',encoding='utf-8') as fh:
  67     w=csv.writer(fh); w.writerows(out)
  68 print("done")
<<<END FILE work/prep.py>>>
<<<FILE submission/report.md (91 lines)>>>
   1 # Music release integration report
   2 
   3 ## Task
   4 Integrate discogs (22,627 releases), lastfm (9,865) and musicbrainz (4,763) into
   5 one consolidated table of music releases. Entity = one specific release issue
   6 (not the recording), so same title + artist with different issue evidence
   7 (duration, tracklist) are different entities.
   8 
   9 ## Schema matching (`sm_mapping.csv`)
  10 Direct column-name/semantic correspondence, confirmed against the metadata
  11 JSONs: discogs `title_str/performer/pub_dt/origin_loc/imprint/category/duration/
  12 tracks_track-name`, lastfm `album_title/band/album_length/tracks_track-name`,
  13 musicbrainz `Attribute_2/3/4/5/6/9`. lastfm has no date/country/label/genre;
  14 musicbrainz has no label/genre. `category` scored 0.9 (needs taxonomy
  15 normalization, see below).
  16 
  17 ## Normalization (`normalization/<source>.csv`)
  18 - Mojibake repair: iterated cp1252→utf-8 round-trip (lastfm text was double-
  19   encoded, e.g. `BjÃƒÂ¶rk` → `Björk`).
  20 - lastfm `album_title` values embed the artist (`John B - Fermats Theorem`);
  21   the `artist - ` prefix is stripped when it matches `band`.
  22 - Duration: `0` → missing (per schema `zero_as_missing`); ints written bare.
  23 - Dates: kept only full `YYYY-MM-DD` in 1900–2016.
  24 - Country: `UK`/`US` variants mapped to full names so they compare equal to
  25   musicbrainz's `United Kingdom of Great Britain and Northern Ireland`.
  26 - Genre: discogs first category token mapped to the taxonomy top level
  27   (`Electronic`→`Electronic / Dance`, `Funk / Soul`→`R&B / Soul`,
  28   `Stage & Screen`→`Soundtrack / Score`, `Latin`→`World Music`, …).
  29   Ambiguous categories (`Non-Music`, `Children's`, `Brass & Military`) left
  30   empty rather than guessed.
  31 
  32 ## Blocking (`blocking/candidates.csv`, 447,995 pairs)
  33 Union of three complementary methods over the 3 cross-source pairs:
  34 1. Embedding NN (text-embedding-3-small over name+artist+tracks, 256-d):
  35    top-8 per record in both directions, cosine ≥ 0.55 (~407k).
  36 2. Exact normalized-title blocks (~4.8k cross-source pairs).
  37 3. Shared-rare-token title signature (≥2 shared tokens) + artist
  38    token/prefix compatibility (~9.3k).
  39 Counts: discogs–lastfm 206k, discogs–musicbrainz 172k, lastfm–musicbrainz 69k.
  40 
  41 ## Entity matching (`matching/scored_pairs.csv`, `correspondences.csv`)
  42 The LLM labeling service (committee-guided ADL) produced ~4,600 teacher labels
  43 (~880 positives) over my candidates for the three source pairs (three runs;
  44 one initial request per pair was rejected by the harness for the reserved
  45 field name `label` and refiled — those two rejections consumed no quota).
  46 23 similarity features per pair: token/char similarity of title and artist,
  47 artist prefix-abbreviation compatibility, title-prefix-cleaned token
  48 containment, relative/absolute duration difference, track-set
  49 Jaccard/containment/equality, release-year difference, country equality,
  50 embedding cosine. Pooled RandomForest (400 trees) chosen over per-pair and
  51 gradient-boosting on a 25% validation split (F1 0.66, P 0.58, R 0.77 at
  52 t=0.35); final model refit on all labels.
  53 
  54 Validation F1 is capped by genuine label hardness: 226 teacher-FALSE pairs are
  55 indistinguishable from TRUE ones on every measurable feature (same title,
  56 artist, track overlap, duration within 30 s) — the teacher separates
  57 release *issues* on evidence not visible in the CSV columns. Precision at the
  58 operating point is deliberately moderate; downstream one-to-one assignment and
  59 the conflict guard absorb many of the residual false positives.
  60 
  61 ## Clustering
  62 Greedy per-source-pair one-to-one assignment (a record keeps at most one
  63 partner per other source, highest score first) — triples spanning all three
  64 sources are allowed, 828 formed. Then a merge-conflict guard on union-find:
  65 a merge is refused if it would place two same-source records with conflicting
  66 evidence (duration relative difference > 0.15, track-set Jaccard < 0.5, or
  67 release years ≥ 3 apart) in one cluster (4737/5230 edges kept). Components
  68 become clusters; unmatched records become singleton entities.
  69 
  70 ## Fusion (`fused.csv`, `fusion/provenance.csv`)
  71 Deterministic per attribute: name/artist by largest token-normalized group with
  72 source priority musicbrainz > discogs > lastfm; release-date/country/label/
  73 genre by majority with same priority; tracks by the maximal (non-subsumed)
  74 track set, majority then size then priority; duration by median. Provenance
  75 records the source record(s) behind every fused value.
  76 
  77 ## Measured results
  78 32,518 entities: 28,619 singletons, 3,066 pairs, 828 triples, 5 quadruples.
  79 Correspondences ⊆ candidates verified. Fused coverage: tracks 87%,
  80 country 74%, label 70%, genre 68%, duration 59%, date 29% (data-limited:
  81 discogs has dates for only 26% of its records).
  82 
  83 ## Known weaknesses
  84 - Matcher validation precision ~0.58 limits pair quality; the conflict guard
  85   and one-to-one assignment reduce but do not eliminate wrong merges.
  86 - Genre only exists in discogs and is a coarse first-token mapping; the
  87   sub-genre taxonomy is unused.
  88 - Mojibake heuristics may mis-decode rare legacy encodings.
  89 - Blocking recall is unmeasurable without labels beyond the ADL candidates
  90   (optimistic); embedding NN with cosine ≥ 0.55 is the main recall risk for
  91   noisy-title records.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (19 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,title_str,music_release,name,1.0
   3 discogs,performer,music_release,artist,1.0
   4 discogs,pub_dt,music_release,release-date,1.0
   5 discogs,origin_loc,music_release,release-country,1.0
   6 discogs,imprint,music_release,label,1.0
   7 discogs,category,music_release,genre,0.9
   8 discogs,tracks_track-name,music_release,tracks,1.0
   9 discogs,duration,music_release,duration,1.0
  10 lastfm,album_title,music_release,name,0.95
  11 lastfm,band,music_release,artist,1.0
  12 lastfm,album_length,music_release,duration,1.0
  13 lastfm,tracks_track-name,music_release,tracks,1.0
  14 musicbrainz,Attribute_2,music_release,name,1.0
  15 musicbrainz,Attribute_3,music_release,artist,1.0
  16 musicbrainz,Attribute_4,music_release,release-date,1.0
  17 musicbrainz,Attribute_5,music_release,release-country,1.0
  18 musicbrainz,Attribute_6,music_release,duration,1.0
  19 musicbrainz,Attribute_9,music_release,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 1.0638,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 13.9362
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/407182543ff4.json (27 lines)>>>
   1 {
   2  "id": "407182543ff4",
   3  "left_csv": "work/lastfm_flat.csv",
   4  "right_csv": "work/discogs_flat.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "name": "name",
  18   "artist": "artist",
  19   "duration": "duration",
  20   "label": "label",
  21   "genre": "genre",
  22   "tracks": "tracks"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 300,
  26  "run_name": "lf_dc"
  27 }
<<<END FILE work/adl/requests/407182543ff4.json>>>
<<<FILE work/adl/requests/665b81c523a7.json (27 lines)>>>
   1 {
   2  "id": "665b81c523a7",
   3  "left_csv": "work/lastfm_flat.csv",
   4  "right_csv": "work/discogs_flat.csv",
   5  "embeddings_dir": "work/emb2",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "name": "name",
  18   "artist": "artist",
  19   "duration": "duration",
  20   "label_col": "label",
  21   "genre_col": "genre",
  22   "tracks": "tracks"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 300,
  26  "run_name": "lf_dc2"
  27 }
<<<END FILE work/adl/requests/665b81c523a7.json>>>
<<<FILE work/adl/requests/79b007cc1165.json (31 lines)>>>
   1 {
   2  "id": "79b007cc1165",
   3  "left_csv": "work/musicbrainz_flat.csv",
   4  "right_csv": "work/discogs_flat.csv",
   5  "embeddings_dir": "work/emb2",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "artist": "artist",
  12   "date": "date",
  13   "country": "country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "name": "name",
  20   "artist": "artist",
  21   "date": "date",
  22   "country": "country",
  23   "duration": "duration",
  24   "label_col": "label",
  25   "genre_col": "genre",
  26   "tracks": "tracks"
  27  },
  28  "target_size": 1500,
  29  "target_positives": 300,
  30  "run_name": "mb_dc2"
  31 }
<<<END FILE work/adl/requests/79b007cc1165.json>>>
<<<FILE work/adl/requests/da9bf1bb4cb8.json (27 lines)>>>
   1 {
   2  "id": "da9bf1bb4cb8",
   3  "left_csv": "work/musicbrainz_flat.csv",
   4  "right_csv": "work/lastfm_flat.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "artist": "artist",
  12   "date": "date",
  13   "country": "country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "name": "name",
  20   "artist": "artist",
  21   "duration": "duration",
  22   "tracks": "tracks"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 300,
  26  "run_name": "mb_lf"
  27 }
<<<END FILE work/adl/requests/da9bf1bb4cb8.json>>>
<<<FILE work/adl/requests/f914ed44abe7.json (31 lines)>>>
   1 {
   2  "id": "f914ed44abe7",
   3  "left_csv": "work/musicbrainz_flat.csv",
   4  "right_csv": "work/discogs_flat.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "artist": "artist",
  12   "date": "date",
  13   "country": "country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "name": "name",
  20   "artist": "artist",
  21   "date": "date",
  22   "country": "country",
  23   "duration": "duration",
  24   "label": "label",
  25   "genre": "genre",
  26   "tracks": "tracks"
  27  },
  28  "target_size": 1500,
  29  "target_positives": 300,
  30  "run_name": "mb_dc"
  31 }
<<<END FILE work/adl/requests/f914ed44abe7.json>>>
<<<FILE work/adl/responses/407182543ff4.json (21 lines)>>>
   1 {
   2  "id": "407182543ff4",
   3  "ok": false,
   4  "error": "right_schema_map uses reserved target field 'label'",
   5  "cost_usd": 0.0,
   6  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": null,
  11  "quota": {
  12   "invocations_used": 0,
  13   "invocations_left": 12,
  14   "max_invocations": 12,
  15   "quota_refunds_used": 0,
  16   "max_quota_refunds": 3,
  17   "teacher_spend_usd": 0.0,
  18   "max_teacher_usd": 15.0,
  19   "teacher_usd_left": 15.0
  20  }
  21 }
<<<END FILE work/adl/responses/407182543ff4.json>>>
<<<FILE work/adl/responses/665b81c523a7.json (51 lines)>>>
   1 {
   2  "id": "665b81c523a7",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc2-665b81c523a7/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 300,
   8  "cost_usd": 0.30363046000000005,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lastfm_flat.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc2-665b81c523a7/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/discogs_flat.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc2-665b81c523a7/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 3921,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.397
  29  },
  30  "label_composition": {
  31   "n_positives": 300,
  32   "agreement": {
  33    "duration": 0.28,
  34    "tracks": 0.3542600896860987,
  35    "artist": 0.43,
  36    "name": 0.4633333333333333
  37   }
  38  },
  39  "note": "label composition (n=300 positives scored): attribute agreement duration 28%, tracks 35%, artist 43%, name 46%",
  40  "invocation": 2,
  41  "quota": {
  42   "invocations_used": 3,
  43   "invocations_left": 9,
  44   "max_invocations": 12,
  45   "quota_refunds_used": 0,
  46   "max_quota_refunds": 3,
  47   "teacher_spend_usd": 0.3036,
  48   "max_teacher_usd": 15.0,
  49   "teacher_usd_left": 14.6964
  50  }
  51 }
<<<END FILE work/adl/responses/665b81c523a7.json>>>
<<<FILE work/adl/responses/79b007cc1165.json (53 lines)>>>
   1 {
   2  "id": "79b007cc1165",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc2-79b007cc1165/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 300,
   8  "cost_usd": 0.42682738,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/musicbrainz_flat.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc2-79b007cc1165/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/discogs_flat.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc2-79b007cc1165/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3689,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.775
  29  },
  30  "label_composition": {
  31   "n_positives": 300,
  32   "agreement": {
  33    "date": 0.09252669039145907,
  34    "tracks": 0.37,
  35    "duration": 0.3854166666666667,
  36    "country": 0.5307692307692308,
  37    "artist": 0.56,
  38    "name": 0.8733333333333333
  39   }
  40  },
  41  "note": "label composition (n=300 positives scored): attribute agreement date 9%, tracks 37%, duration 39%, country 53%, artist 56%, name 87%",
  42  "invocation": 3,
  43  "quota": {
  44   "invocations_used": 3,
  45   "invocations_left": 9,
  46   "max_invocations": 12,
  47   "quota_refunds_used": 0,
  48   "max_quota_refunds": 3,
  49   "teacher_spend_usd": 1.0638,
  50   "max_teacher_usd": 15.0,
  51   "teacher_usd_left": 13.9362
  52  }
  53 }
<<<END FILE work/adl/responses/79b007cc1165.json>>>
<<<FILE work/adl/responses/da9bf1bb4cb8.json (51 lines)>>>
   1 {
   2  "id": "da9bf1bb4cb8",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-da9bf1bb4cb8/labels_final.csv",
   6  "n_labeled": 1590,
   7  "n_positive": 280,
   8  "cost_usd": 0.33338032000000006,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/musicbrainz_flat.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-da9bf1bb4cb8/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lastfm_flat.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-da9bf1bb4cb8/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3470,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.729
  29  },
  30  "label_composition": {
  31   "n_positives": 280,
  32   "agreement": {
  33    "duration": 0.2198952879581152,
  34    "tracks": 0.4089068825910931,
  35    "artist": 0.44285714285714284,
  36    "name": 0.45357142857142857
  37   }
  38  },
  39  "note": "label composition (n=280 positives scored): attribute agreement duration 22%, tracks 41%, artist 44%, name 45%",
  40  "invocation": 1,
  41  "quota": {
  42   "invocations_used": 3,
  43   "invocations_left": 9,
  44   "max_invocations": 12,
  45   "quota_refunds_used": 0,
  46   "max_quota_refunds": 3,
  47   "teacher_spend_usd": 0.637,
  48   "max_teacher_usd": 15.0,
  49   "teacher_usd_left": 14.363
  50  }
  51 }
<<<END FILE work/adl/responses/da9bf1bb4cb8.json>>>
<<<FILE work/adl/responses/f914ed44abe7.json (21 lines)>>>
   1 {
   2  "id": "f914ed44abe7",
   3  "ok": false,
   4  "error": "right_schema_map uses reserved target field 'label'",
   5  "cost_usd": 0.0,
   6  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": null,
  11  "quota": {
  12   "invocations_used": 0,
  13   "invocations_left": 12,
  14   "max_invocations": 12,
  15   "quota_refunds_used": 0,
  16   "max_quota_refunds": 3,
  17   "teacher_spend_usd": 0.0,
  18   "max_teacher_usd": 15.0,
  19   "teacher_usd_left": 15.0
  20  }
  21 }
<<<END FILE work/adl/responses/f914ed44abe7.json>>>
<<<FILE work/adl/runs/lf_dc2-665b81c523a7/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lf_dc2-665b81c523a7/entity_definition.txt>>>
<<<FILE work/adl/runs/lf_dc2-665b81c523a7/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "artist": "artist", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/lf_dc2-665b81c523a7/left_schema_map.json>>>
<<<FILE work/adl/runs/lf_dc2-665b81c523a7/right_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "artist": "artist", "duration": "duration", "label_col": "label", "genre_col": "genre", "tracks": "tracks"}
<<<END FILE work/adl/runs/lf_dc2-665b81c523a7/right_schema_map.json>>>
<<<FILE work/adl/runs/lf_dc2-665b81c523a7/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 680297,
   8     "completion_tokens": 744246,
   9     "total_tokens": 1424543,
  10     "seed_prompt_tokens": 246142,
  11     "seed_completion_tokens": 136164,
  12     "seed_total_tokens": 382306,
  13     "active_prompt_tokens": 434155,
  14     "active_completion_tokens": 608082,
  15     "active_total_tokens": 1042237
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 680297,
  21     "completion_tokens": 744246,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lf_dc2-665b81c523a7/run_state.json>>>
<<<FILE work/adl/runs/lf_dc2-665b81c523a7/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 300,
   7   "final_neg": 1200,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 3921,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 78420,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 78420,
  22     "unique_pairs_after_cap": 78420,
  23     "source_pair_dedup_before": 78420,
  24     "source_pair_dedup_after": 78420,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 680297,
  31     "completion_tokens": 744246,
  32     "total_tokens": 1424543,
  33     "seed_prompt_tokens": 246142,
  34     "seed_completion_tokens": 136164,
  35     "seed_total_tokens": 382306,
  36     "active_prompt_tokens": 434155,
  37     "active_completion_tokens": 608082,
  38     "active_total_tokens": 1042237
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 680297,
  44     "completion_tokens": 744246,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lf_dc2-665b81c523a7/summary.json>>>
<<<FILE work/adl/runs/mb_dc2-79b007cc1165/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "artist": "artist", "date": "date", "country": "country", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/mb_dc2-79b007cc1165/left_schema_map.json>>>
<<<FILE work/adl/runs/mb_dc2-79b007cc1165/right_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "artist": "artist", "date": "date", "country": "country", "duration": "duration", "label_col": "label", "genre_col": "genre", "tracks": "tracks"}
<<<END FILE work/adl/runs/mb_dc2-79b007cc1165/right_schema_map.json>>>
<<<FILE work/adl/runs/mb_dc2-79b007cc1165/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 889173,
   8     "completion_tokens": 1079797,
   9     "total_tokens": 1968970,
  10     "seed_prompt_tokens": 94162,
  11     "seed_completion_tokens": 54583,
  12     "seed_total_tokens": 148745,
  13     "active_prompt_tokens": 795011,
  14     "active_completion_tokens": 1025214,
  15     "active_total_tokens": 1820225
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 889173,
  21     "completion_tokens": 1079797,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_dc2-79b007cc1165/run_state.json>>>
<<<FILE work/adl/runs/mb_dc2-79b007cc1165/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 300,
   7   "final_neg": 1200,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 3689,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 73780,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 73780,
  22     "unique_pairs_after_cap": 73780,
  23     "source_pair_dedup_before": 73780,
  24     "source_pair_dedup_after": 73780,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 889173,
  31     "completion_tokens": 1079797,
  32     "total_tokens": 1968970,
  33     "seed_prompt_tokens": 94162,
  34     "seed_completion_tokens": 54583,
  35     "seed_total_tokens": 148745,
  36     "active_prompt_tokens": 795011,
  37     "active_completion_tokens": 1025214,
  38     "active_total_tokens": 1820225
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 889173,
  44     "completion_tokens": 1079797,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_dc2-79b007cc1165/summary.json>>>
<<<FILE work/adl/runs/mb_lf-da9bf1bb4cb8/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1590,
   4   "final_pos": 280,
   5   "final_neg": 1310,
   6   "token_usage": {
   7     "prompt_tokens": 793552,
   8     "completion_tokens": 793868,
   9     "total_tokens": 1587420,
  10     "seed_prompt_tokens": 343899,
  11     "seed_completion_tokens": 167253,
  12     "seed_total_tokens": 511152,
  13     "active_prompt_tokens": 449653,
  14     "active_completion_tokens": 626615,
  15     "active_total_tokens": 1076268
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 793552,
  21     "completion_tokens": 793868,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_lf-da9bf1bb4cb8/run_state.json>>>
<<<FILE work/adl/runs/mb_lf-da9bf1bb4cb8/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1590,
   6   "final_pos": 280,
   7   "final_neg": 1310,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 3470,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 69400,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 69400,
  22     "unique_pairs_after_cap": 69400,
  23     "source_pair_dedup_before": 69400,
  24     "source_pair_dedup_after": 69400,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 793552,
  31     "completion_tokens": 793868,
  32     "total_tokens": 1587420,
  33     "seed_prompt_tokens": 343899,
  34     "seed_completion_tokens": 167253,
  35     "seed_total_tokens": 511152,
  36     "active_prompt_tokens": 449653,
  37     "active_completion_tokens": 626615,
  38     "active_total_tokens": 1076268
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 793552,
  44     "completion_tokens": 793868,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_lf-da9bf1bb4cb8/summary.json>>>
<<<FILE work/adl_lf_dc.log (24 lines)>>>
   1 labeling request 407182543ff4 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: right_schema_map uses reserved target field 'label'
   4 {
   5  "id": "407182543ff4",
   6  "ok": false,
   7  "error": "right_schema_map uses reserved target field 'label'",
   8  "cost_usd": 0.0,
   9  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
  10  "labels_csv": null,
  11  "n_labeled": 0,
  12  "n_positive": 0,
  13  "embeddings": null,
  14  "quota": {
  15   "invocations_used": 0,
  16   "invocations_left": 12,
  17   "max_invocations": 12,
  18   "quota_refunds_used": 0,
  19   "max_quota_refunds": 3,
  20   "teacher_spend_usd": 0.0,
  21   "max_teacher_usd": 15.0,
  22   "teacher_usd_left": 15.0
  23  }
  24 }
<<<END FILE work/adl_lf_dc.log>>>
<<<FILE work/adl_mb_dc.log (24 lines)>>>
   1 labeling request f914ed44abe7 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: right_schema_map uses reserved target field 'label'
   4 {
   5  "id": "f914ed44abe7",
   6  "ok": false,
   7  "error": "right_schema_map uses reserved target field 'label'",
   8  "cost_usd": 0.0,
   9  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
  10  "labels_csv": null,
  11  "n_labeled": 0,
  12  "n_positive": 0,
  13  "embeddings": null,
  14  "quota": {
  15   "invocations_used": 0,
  16   "invocations_left": 12,
  17   "max_invocations": 12,
  18   "quota_refunds_used": 0,
  19   "max_quota_refunds": 3,
  20   "teacher_spend_usd": 0.0,
  21   "max_teacher_usd": 15.0,
  22   "teacher_usd_left": 15.0
  23  }
  24 }
<<<END FILE work/adl_mb_dc.log>>>
<<<FILE work/embed_cost.jsonl (6 lines)>>>
   1 {"ts": 1795723252.4178488, "out": "discogs.npy", "n": 22627, "tokens": 1434799, "cost_usd": 0.028696}
   2 {"ts": 1795723267.439541, "out": "lastfm.npy", "n": 9865, "tokens": 336570, "cost_usd": 0.006731}
   3 {"ts": 1795723275.729494, "out": "musicbrainz.npy", "n": 4763, "tokens": 308103, "cost_usd": 0.006162}
   4 {"ts": 1795723602.3583362, "out": "discogs.npy", "n": 22627, "tokens": 1434799, "cost_usd": 0.028696}
   5 {"ts": 1795723615.0163307, "out": "lastfm.npy", "n": 9865, "tokens": 336542, "cost_usd": 0.006731}
   6 {"ts": 1795723622.6125872, "out": "musicbrainz.npy", "n": 4763, "tokens": 308093, "cost_usd": 0.006162}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/threshold.txt (1 line)>>>
   1 0.35
<<<END FILE work/threshold.txt>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 12,658,676 bytes; the same bytes as work/pair_ids.csv (shown once)
submission/correspondences.csv: 181,367 bytes; CSV, 5,230 data rows; header: id1,id2,score
submission/fused.csv: 8,071,120 bytes; CSV, 32,518 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 6,009,022 bytes; CSV, 190,873 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 16,690,646 bytes; CSV, 447,995 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,157,705 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 6,529,013 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,364,480 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,300,155 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/lf_dc2-665b81c523a7/active_labels_latest.csv: 168,859 bytes; CSV, 1,572 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dc2-665b81c523a7/faiss_candidates.csv: 4,720,908 bytes; CSV, 78,420 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lf_dc2-665b81c523a7/labels_final.csv: 161,154 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dc2-665b81c523a7/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lf_dc2-665b81c523a7/prefiltered_left.csv: 773,282 bytes; CSV, 3,921 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/adl/runs/lf_dc2-665b81c523a7/prefiltered_left.npy: 4,015,232 bytes; binary (.npy), not opened
work/adl/runs/lf_dc2-665b81c523a7/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lf_dc2-665b81c523a7/seed_labels.csv: 7,360 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lf_dc2-665b81c523a7/seed_labels_internal.csv: 4,638 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_dc2-79b007cc1165/active_labels_latest.csv: 278,841 bytes; CSV, 2,580 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc2-79b007cc1165/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc2-665b81c523a7/entity_definition.txt (shown once)
work/adl/runs/mb_dc2-79b007cc1165/faiss_candidates.csv: 4,477,704 bytes; CSV, 73,780 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_dc2-79b007cc1165/labels_final.csv: 162,515 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc2-79b007cc1165/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_dc2-79b007cc1165/prefiltered_left.csv: 1,031,655 bytes; CSV, 3,689 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/adl/runs/mb_dc2-79b007cc1165/prefiltered_left.npy: 3,777,664 bytes; binary (.npy), not opened
work/adl/runs/mb_dc2-79b007cc1165/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb_dc2-79b007cc1165/seed_labels.csv: 7,351 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_dc2-79b007cc1165/seed_labels_internal.csv: 4,603 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_lf-da9bf1bb4cb8/active_labels_latest.csv: 168,828 bytes; CSV, 1,590 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lf-da9bf1bb4cb8/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc2-665b81c523a7/entity_definition.txt (shown once)
work/adl/runs/mb_lf-da9bf1bb4cb8/faiss_candidates.csv: 4,077,279 bytes; CSV, 69,400 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_lf-da9bf1bb4cb8/labels_final.csv: 168,828 bytes; the same bytes as work/adl/runs/mb_lf-da9bf1bb4cb8/active_labels_latest.csv (shown once)
work/adl/runs/mb_lf-da9bf1bb4cb8/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-da9bf1bb4cb8/left_schema_map.json: 130 bytes; the same bytes as work/adl/runs/mb_dc2-79b007cc1165/left_schema_map.json (shown once)
work/adl/runs/mb_lf-da9bf1bb4cb8/prefiltered_left.csv: 963,434 bytes; CSV, 3,470 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/adl/runs/mb_lf-da9bf1bb4cb8/prefiltered_left.npy: 3,553,408 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-da9bf1bb4cb8/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-da9bf1bb4cb8/right_schema_map.json: 92 bytes; the same bytes as work/adl/runs/lf_dc2-665b81c523a7/left_schema_map.json (shown once)
work/adl/runs/mb_lf-da9bf1bb4cb8/seed_labels.csv: 7,201 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_lf-da9bf1bb4cb8/seed_labels_internal.csv: 4,572 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl_lf_dc2.log: 2,641 bytes; text, 56 lines
work/adl_mb_dc2.log: 2,730 bytes; text, 58 lines
work/adl_mb_lf.log: 2,669 bytes; text, 56 lines
work/discogs_flat.csv: 6,400,045 bytes; CSV, 22,627 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/emb2/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb2/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb2/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/lastfm_flat.csv: 1,364,457 bytes; CSV, 9,865 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/musicbrainz_flat.csv: 1,302,330 bytes; CSV, 4,763 data rows; header: id,name,artist,date,country,duration,label,genre,tracks
work/pair_features.npy: 41,215,668 bytes; binary (.npy), not opened
work/pair_ids.csv: 12,658,676 bytes; CSV, 447,995 data rows; header: id1,id2
work/pair_scores_all.csv: 15,794,647 bytes; CSV, 447,995 data rows; header: id1,id2,score
work/proba.npy: 3,584,088 bytes; binary (.npy), not opened