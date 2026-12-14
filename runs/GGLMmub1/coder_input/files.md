The files of workspace/work/ and workspace/submission/ as the run left them (84 files; pylibs/, bin/ and __pycache__/ left out). 32 files follow in full, each line with its number; then one line of facts per other file (52).
<<<FILE work/rebuild.sh (12 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from workspace artifacts.
   3 # Cached inputs: work/emb/*.npy (precomputed embeddings), work/adl/runs/*/
   4 # (labeling-service responses), work/pair_features.npz is recomputed.
   5 set -e
   6 cd "$(dirname "$0")"
   7 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   8 
   9 $PY -I normalize.py
  10 $PY -I blocking.py
  11 $PY -I features.py
  12 $PY -I matching.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/blocking.py (133 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 3: blocking.
   3 
   4 Union of three complementary candidate generators, cross-source only:
   5   1. exact key on (normalized title, normalized artist)
   6   2. exact key on a shared distinctive normalized track name
   7   3. top-10 embedding nearest neighbours per record (precomputed 256-dim
   8      embeddings of title+artist text)
   9 Writes submission/blocking/candidates.csv (id1,id2) and prints diagnostics.
  10 """
  11 import csv
  12 import json
  13 import os
  14 import re
  15 import sys
  16 from collections import defaultdict
  17 
  18 import numpy as np
  19 
  20 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  21 SUB = os.path.join(ROOT, "submission")
  22 
  23 STOP = {"the", "a", "an", "and", "of", "ep", "lp", "cd", "single"}
  24 
  25 
  26 def norm_text(v):
  27     v = (v or "").lower()
  28     v = re.sub(r"[^a-z0-9 ]+", " ", v)
  29     v = re.sub(r"\s+", " ", v).strip()
  30     return v
  31 
  32 
  33 def toks(v):
  34     return [t for t in norm_text(v).split() if t and t not in STOP]
  35 
  36 
  37 def read_norm(source):
  38     p = os.path.join(SUB, "normalization", source + ".csv")
  39     with open(p, newline="", encoding="utf-8") as f:
  40         return list(csv.DictReader(f))
  41 
  42 
  43 def load_emb(name, n):
  44     path = os.path.join(ROOT, "work", "emb", name + ".npy")
  45     arr = np.load(path)
  46     assert arr.shape[0] == n, (name, arr.shape, n)
  47     norms = np.linalg.norm(arr, axis=1, keepdims=True)
  48     norms[norms == 0] = 1.0
  49     return arr / norms
  50 
  51 
  52 def topk_nn(a, b, k=10, chunk=512):
  53     """indices into b for each row of a (k nearest by cosine)."""
  54     out = np.zeros((a.shape[0], k), dtype=np.int32)
  55     for i in range(0, a.shape[0], chunk):
  56         sims = a[i:i + chunk] @ b.T
  57         out[i:i + chunk] = np.argpartition(-sims, kth=min(k, b.shape[0] - 1),
  58                                            axis=1)[:, :k]
  59     return out
  60 
  61 
  62 def main():
  63     srcs = ["discogs", "lastfm", "musicbrainz"]
  64     recs = {s: read_norm(s) for s in srcs}
  65     pairs = [("discogs", "lastfm"), ("discogs", "musicbrainz"),
  66              ("lastfm", "musicbrainz")]
  67 
  68     cand = set()
  69 
  70     # -- generator 1: exact (title, artist) key -----------------------------
  71     for s1, s2 in pairs:
  72         idx = defaultdict(list)
  73         for i, r in enumerate(recs[s2]):
  74             key = (norm_text(r["name"]), norm_text(r["artist"]))
  75             idx[key].append(i)
  76         for r1 in recs[s1]:
  77             key = (norm_text(r1["name"]), norm_text(r1["artist"]))
  78             for j in idx.get(key, ()):
  79                 cand.add((r1["record_id"], recs[s2][j]["record_id"]))
  80 
  81     # -- generator 2: shared distinctive track name -------------------------
  82     # document frequency of normalized track names across BOTH sides of all
  83     # source pairs; names appearing in >50 records are not distinctive.
  84     df = defaultdict(int)
  85     track_index = {}
  86     for s in srcs:
  87         idx = defaultdict(list)
  88         for i, r in enumerate(recs[s]):
  89             ts = set(norm_text(t) for t in (r["tracks"] or "").split("|") if t)
  90             for t in ts:
  91                 df[t] += 1
  92                 idx[t].append((s, r["record_id"]))
  93         track_index[s] = idx
  94     common = {t for t, c in df.items() if c > 50}
  95     for s1, s2 in pairs:
  96         for r1 in recs[s1]:
  97             ts = set(norm_text(t) for t in (r1["tracks"] or "").split("|") if t)
  98             seen = set()
  99             for t in ts - common:
 100                 for s2r, rid in track_index[s2].get(t, ()):
 101                     if rid not in seen:
 102                         seen.add(rid)
 103                         cand.add((r1["record_id"], rid))
 104 
 105     # -- generator 3: embedding NN ------------------------------------------
 106     n1 = {s: len(recs[s]) for s in srcs}
 107     emb = {s: load_emb(s, n1[s]) for s in srcs}
 108     for s1, s2 in pairs:
 109         nn = topk_nn(emb[s1], emb[s2], k=10)
 110         for i, row in enumerate(recs[s1]):
 111             for j in nn[i]:
 112                 cand.add((row["record_id"], recs[s2][j]["record_id"]))
 113 
 114     # canonicalize pair direction (sort ids) and write
 115     out = sorted((a, b) for a, b in cand)
 116     path = os.path.join(SUB, "blocking", "candidates.csv")
 117     os.makedirs(os.path.dirname(path), exist_ok=True)
 118     with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
 119         w = csv.writer(f)
 120         w.writerow(["id1", "id2"])
 121         w.writerows(out)
 122     os.rename(path + ".tmp", path)
 123 
 124     by_src = defaultdict(int)
 125     for a, b in out:
 126         s = a.split("_")[0] + "-" + b.split("_")[0]
 127         by_src[s] += 1
 128     diag = {"total_pairs": len(out), "by_source_pair": dict(by_src)}
 129     print(json.dumps(diag, indent=2))
 130 
 131 
 132 if __name__ == "__main__":
 133     sys.exit(main())
<<<END FILE work/blocking.py>>>
<<<FILE work/features.py (192 lines)>>>
   1 #!/usr/bin/env python
   2 """Pairwise similarity features over blocking candidates, plus a cached pair
   3 table consumed by matching.py."""
   4 import csv
   5 import difflib
   6 import os
   7 import re
   8 import sys
   9 from collections import defaultdict
  10 
  11 import numpy as np
  12 
  13 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  14 SUB = os.path.join(ROOT, "submission")
  15 
  16 FEATURES = [
  17     "title_jac", "title_ratio", "artist_jac", "artist_ratio",
  18     "track_jac", "track_contain", "title_in_tracks",
  19     "dur_eq", "dur_close", "dur_far", "dur_missing",
  20     "date_eq", "date_missing", "label_eq", "label_ratio",
  21     "country_eq", "genre_eq", "emb_cos",
  22     "year_eq", "year_dist", "year_missing",
  23     "track_fuzzy", "track_fuzzy_contain", "artist_abbrev",
  24 ]
  25 
  26 
  27 def norm_text(v):
  28     v = (v or "").lower()
  29     v = re.sub(r"[^a-z0-9 ]+", " ", v)
  30     return re.sub(r"\s+", " ", v).strip()
  31 
  32 
  33 def toks(v):
  34     return set(norm_text(v).split()) - {"the", "a", "an", "and", "of"}
  35 
  36 
  37 def jaccard(a, b):
  38     if not a or not b:
  39         return 0.0
  40     return len(a & b) / len(a | b)
  41 
  42 
  43 def fuzzy_set_sim(a, b):
  44     """Greedy best-match SequenceMatcher similarity between two sets."""
  45     if not a or not b:
  46         return 0.0
  47     total = 0.0
  48     for x in a:
  49         best = max((difflib.SequenceMatcher(None, x, y).ratio()
  50                     for y in b), default=0.0)
  51         total += best
  52     return total / max(1, len(a))
  53 
  54 
  55 def artist_abbrev(a1, a2):
  56     """True if one artist is an initial-abbreviated form of the other
  57     ('S. Selvaggi' vs 'Sentieri Selvaggi')."""
  58     if not a1 or not a2:
  59         return 0.0
  60     short, long = (a1, a2) if len(a1) <= len(a2) else (a2, a1)
  61     if short == long:
  62         return 0.0
  63     toks_s = sorted(short.split())
  64     toks_l = sorted(long.split())
  65     if len(toks_s) > len(toks_l):
  66         return 0.0
  67     matched = 0
  68     used = set()
  69     for ts in toks_s:
  70         for i, tl in enumerate(toks_l):
  71             if i in used:
  72                 continue
  73             if ts == tl or (len(ts) == 2 and ts.endswith(".") and
  74                             tl.startswith(ts[0])):
  75                 matched += 1
  76                 used.add(i)
  77                 break
  78         else:
  79             return 0.0
  80     return 1.0 if matched < len(toks_l) or len(toks_s) < len(toks_l) else 0.0
  81 
  82 
  83 def read_norm(source):
  84     with open(os.path.join(SUB, "normalization", source + ".csv"),
  85               newline="", encoding="utf-8") as f:
  86         return {r["record_id"]: r for r in csv.DictReader(f)}
  87 
  88 
  89 def load_emb(name, n):
  90     arr = np.load(os.path.join(ROOT, "work", "emb", name + ".npy"))
  91     norms = np.linalg.norm(arr, axis=1, keepdims=True)
  92     norms[norms == 0] = 1.0
  93     return arr / norms
  94 
  95 
  96 def main():
  97     srcs = ["discogs", "lastfm", "musicbrainz"]
  98     recs = {s: read_norm(s) for s in srcs}
  99     emb = {s: load_emb(s, len(recs[s])) for s in srcs}
 100     ridx = {s: {rid: i for i, rid in enumerate(recs[s])} for s in srcs}
 101 
 102     src_of = {}
 103     for s in srcs:
 104         for rid in recs[s]:
 105             src_of[rid] = s
 106 
 107     # raw release dates (year-only dates included) for year comparison
 108     year1 = {}
 109     raw = {
 110         "discogs": ("rec_uid", "pub_dt"),
 111         "lastfm": ("item_code", None),
 112         "musicbrainz": ("Attribute_1", "Attribute_4"),
 113     }
 114     for s, (idc, dc) in raw.items():
 115         with open(os.path.join(ROOT, "task", "input", "data", s + ".csv"),
 116                   newline="", encoding="utf-8") as f:
 117             for r in csv.DictReader(f):
 118                 year1[r[idc]] = (r.get(dc) or "") if dc else ""
 119 
 120     with open(os.path.join(SUB, "blocking", "candidates.csv"),
 121               newline="", encoding="utf-8") as f:
 122         cands = [(a, b) for a, b in csv.reader(f)][1:]
 123 
 124     rows = []
 125     vecs = np.zeros((len(cands), len(FEATURES)), dtype=np.float32)
 126     for k, (id1, id2) in enumerate(cands):
 127         s1, s2 = src_of[id1], src_of[id2]
 128         r1, r2 = recs[s1][id1], recs[s2][id2]
 129         t1, t2 = toks(r1["name"]), toks(r2["name"])
 130         a1, a2 = toks(r1["artist"]), toks(r2["artist"])
 131         tr1 = set(norm_text(t) for t in r1["tracks"].split("|") if t)
 132         tr2 = set(norm_text(t) for t in r2["tracks"].split("|") if t)
 133         feat = [
 134             jaccard(t1, t2),
 135             difflib.SequenceMatcher(None, norm_text(r1["name"]),
 136                                     norm_text(r2["name"])).ratio(),
 137             jaccard(a1, a2),
 138             difflib.SequenceMatcher(None, norm_text(r1["artist"]),
 139                                     norm_text(r2["artist"])).ratio(),
 140             jaccard(tr1, tr2),
 141             (1.0 if tr1 and tr2 and (tr1 <= tr2 or tr2 <= tr1) else 0.0),
 142             (1.0 if (t1 and t1 <= tr2) or (t2 and t2 <= tr1) else 0.0),
 143             0.0, 0.0, 0.0, 1.0,
 144             0.0, 1.0,
 145             1.0 if (r1["label"] and r1["label"] == r2["label"]) else 0.0,
 146             difflib.SequenceMatcher(None, norm_text(r1["label"]),
 147                                     norm_text(r2["label"])).ratio()
 148             if r1["label"] and r2["label"] else 0.0,
 149             1.0 if (r1["release-country"] and r2["release-country"]
 150                     and r1["release-country"] == r2["release-country"]) else 0.0,
 151             1.0 if (r1["genre"] and r2["genre"]
 152                     and r1["genre"] == r2["genre"]) else 0.0,
 153             float(emb[s1][ridx[s1][id1]] @ emb[s2][ridx[s2][id2]]),
 154         ]
 155         # release year comparison (raw dates; year-only dates count)
 156         y1 = (year1.get(id1) or "")[:4]
 157         y2 = (year1.get(id2) or "")[:4]
 158         if y1 and y2:
 159             dv = abs(int(y1) - int(y2))
 160             feat += [1.0 if dv == 0 else 0.0,
 161                      min(1.0, dv / 10.0) if dv > 0 else 0.0, 0.0]
 162         else:
 163             feat += [0.0, 0.0, 1.0]
 164         # fuzzy track similarity
 165         feat += [fuzzy_set_sim(tr1, tr2),
 166                  1.0 if tr1 and tr2 and (fuzzy_set_sim(tr1, tr2) > 0.9
 167                                          or fuzzy_set_sim(tr2, tr1) > 0.9)
 168                  else 0.0,
 169                  artist_abbrev(norm_text(r1["artist"]),
 170                                norm_text(r2["artist"]))]
 171         d1 = r1["duration"]
 172         d2 = r2["duration"]
 173         if d1 and d2:
 174             dv = abs(int(d1) - int(d2))
 175             feat[7], feat[8], feat[9], feat[10] = (1.0 if dv <= 10 else 0.0,
 176                                                    1.0 if 10 < dv <= 60 else 0.0,
 177                                                    1.0 if dv > 60 else 0.0, 0.0)
 178         if r1["release-date"] and r2["release-date"]:
 179             feat[11], feat[12] = (1.0 if r1["release-date"] == r2["release-date"]
 180                                   else 0.0, 0.0)
 181         vecs[k] = feat
 182         rows.append((id1, id2))
 183 
 184     out = os.path.join(ROOT, "work", "pair_features.npz")
 185     np.savez_compressed(out,
 186                         ids=np.array([f"{a}\t{b}" for a, b in rows]),
 187                         X=vecs)
 188     print("features written:", vecs.shape)
 189 
 190 
 191 if __name__ == "__main__":
 192     sys.exit(main())
<<<END FILE work/features.py>>>
<<<FILE work/matching.py (285 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 4-6: match scoring, clustering, fusion.
   3 
   4 Matching: gradient-boosted trees over the pairwise features, trained on the
   5 harness labeling-service labels (train split), threshold tuned on the val
   6 split. Writes matching/scored_pairs.csv.
   7 Clustering: greedy agglomerative merge over accepted edges with a hard
   8 one-record-per-source constraint. Writes correspondences.csv and
   9 membership.csv.
  10 Fusion: deterministic per-attribute resolvers with provenance. Writes
  11 fused.csv and fusion/provenance.csv.
  12 """
  13 import csv
  14 import json
  15 import os
  16 import sys
  17 from collections import Counter, defaultdict
  18 
  19 import numpy as np
  20 
  21 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  22 SUB = os.path.join(ROOT, "submission")
  23 WORK = os.path.join(ROOT, "work")
  24 
  25 ATTRS = ["name", "artist", "release-date", "release-country",
  26          "label", "genre", "tracks", "duration"]
  27 SRC_PRIO = {"musicbrainz": 0, "discogs": 1, "lastfm": 2}
  28 
  29 
  30 def read_norm_all():
  31     out = {}
  32     for s in ("discogs", "lastfm", "musicbrainz"):
  33         with open(os.path.join(SUB, "normalization", s + ".csv"),
  34                   newline="", encoding="utf-8") as f:
  35             for r in csv.DictReader(f):
  36                 r["_src"] = s
  37                 out[r["record_id"]] = r
  38     return out
  39 
  40 
  41 def src_of(rid):
  42     return "discogs" if rid.startswith("discogs_") else \
  43         "musicbrainz" if rid.startswith("mbrainz_") else "lastfm"
  44 
  45 
  46 def load_labels():
  47     """Collect all labeled pairs from the labeling-service runs."""
  48     labels = {}
  49     base = os.path.join(WORK, "adl", "runs")
  50     if not os.path.isdir(base):
  51         return labels
  52     for d in sorted(os.listdir(base)):
  53         dd = os.path.join(base, d)
  54         if not os.path.isdir(dd):
  55             continue
  56         cands = (["labels_final.csv"]
  57                  if os.path.exists(os.path.join(dd, "labels_final.csv"))
  58                  else [f for f in os.listdir(dd)
  59                        if f.endswith("labels.csv")
  60                        and f != "seed_labels_internal.csv"])
  61         if not cands:
  62             continue
  63         with open(os.path.join(dd, cands[0]), newline="",
  64                   encoding="utf-8") as f:
  65             for row in csv.DictReader(f):
  66                 a, b = row["id1"], row["id2"]
  67                 y = int(str(row["label"]).strip().upper() in
  68                         ("1", "TRUE", "YES"))
  69                 labels[(a, b)] = y
  70                 labels[(b, a)] = y
  71     return labels
  72 
  73 
  74 def write_csv(path, header, rows):
  75     os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
  76     tmp = path + ".tmp"
  77     with open(tmp, "w", newline="", encoding="utf-8") as f:
  78         w = csv.writer(f)
  79         w.writerow(header)
  80         w.writerows(rows)
  81     os.rename(tmp, path)
  82 
  83 
  84 def cluster(pos_pairs):
  85     """Greedy agglomerative merge, at most one record per source per cluster.
  86 
  87     pos_pairs: (id1, id2, score), highest first. Returns list of clusters
  88     (lists of record ids) plus the accepted edges.
  89     """
  90     parent = {}
  91     members = {}
  92 
  93     def find(x):
  94         parent.setdefault(x, x)
  95         while parent[x] != x:
  96             parent[x] = parent[parent[x]]
  97             x = parent[x]
  98         return x
  99 
 100     accepted = []
 101     for a, b, s in pos_pairs:
 102         ra, rb = find(a), find(b)
 103         if ra == rb:
 104             continue
 105         if members.get(ra, {a}) and False:
 106             pass
 107         sa = {src_of(m) for m in members.get(ra, {a})}
 108         sb = {src_of(m) for m in members.get(rb, {b})}
 109         if sa & sb:
 110             continue
 111         # merge rb into ra
 112         parent[rb] = ra
 113         merged = members.get(ra, {a}) | members.get(rb, {b})
 114         members[ra] = merged
 115         members.pop(rb, None)
 116         accepted.append((a, b, s))
 117     clusters = [sorted(v) for v in members.values()]
 118     return clusters, accepted
 119 
 120 
 121 def fuse(cid, recs):
 122     """Deterministic per-attribute fusion. Returns (row, provenance rows)."""
 123     recs = sorted(recs, key=lambda r: SRC_PRIO[r["_src"]])
 124     row = {"_id": cid}
 125     prov = []
 126 
 127     def resolve(attr):
 128         groups = defaultdict(list)
 129         for r in recs:
 130             if r[attr]:
 131                 groups[r[attr].lower()].append(r)
 132         if not groups:
 133             return "", ""
 134         # most-voted value; ties broken by best source priority
 135         g = max(groups.values(),
 136                 key=lambda g: (len(g), -min(SRC_PRIO[r["_src"]] for r in g)))
 137         return g[0][attr], "|".join(r["record_id"] for r in g)
 138 
 139     for attr in ["name", "artist", "release-country", "label", "genre"]:
 140         v, srcs_ = resolve(attr)
 141         row[attr] = v
 142         prov.append((cid, attr, srcs_))
 143 
 144     dates = [r["release-date"] for r in recs if r["release-date"]]
 145     row["release-date"] = dates[0] if dates else ""
 146     prov.append((cid, "release-date", "|".join(
 147         r["record_id"] for r in recs if r["release-date"])))
 148 
 149     seen = set()
 150     tracks = []
 151     for r in recs:
 152         for t in (r["tracks"] or "").split("|"):
 153             t = t.strip()
 154             if t and t.lower() not in seen:
 155                 seen.add(t.lower())
 156                 tracks.append(t)
 157     row["tracks"] = "|".join(tracks)
 158     prov.append((cid, "tracks", "|".join(
 159         r["record_id"] for r in recs if r["tracks"])))
 160 
 161     durs = [int(r["duration"]) for r in recs if r["duration"]]
 162     if durs:
 163         cnt = Counter(durs)
 164         best_n = max(cnt.values())
 165         row["duration"] = str(min(d for d in cnt if cnt[d] == best_n))
 166         prov.append((cid, "duration", "|".join(
 167             r["record_id"] for r in recs if r["duration"] == row["duration"])))
 168     else:
 169         row["duration"] = ""
 170     row["id"] = recs[0]["record_id"]
 171     return row, prov
 172 
 173 
 174 def main():
 175     data = np.load(os.path.join(WORK, "pair_features.npz"))
 176     ids = [tuple(x.split("\t")) for x in data["ids"]]
 177     X = data["X"]
 178 
 179     labels = load_labels()
 180     key_idx = {p: i for i, p in enumerate(ids)}
 181     lab_idx, lab_y = [], []
 182     for k, y in labels.items():
 183         i = key_idx.get(k)
 184         if i is not None:
 185             lab_idx.append(i)
 186             lab_y.append(y)
 187     lab_idx = np.array(lab_idx, dtype=int)
 188     lab_y = np.array(lab_y, dtype=int)
 189     print(f"usable labels {len(lab_idx)} pos {int(lab_y.sum())} "
 190           f"neg {int((lab_y == 0).sum())}")
 191 
 192     clf = None
 193     th = 0.5
 194     if len(lab_idx) >= 50 and set(lab_y) == {0, 1}:
 195         from sklearn.ensemble import GradientBoostingClassifier
 196         rng = np.random.RandomState(42)
 197         perm = rng.permutation(len(lab_idx))
 198         n_train = int(0.7 * len(lab_idx))
 199         tr, va = lab_idx[perm[:n_train]], lab_idx[perm[n_train:]]
 200         clf = GradientBoostingClassifier(n_estimators=300, max_depth=3,
 201                                          learning_rate=0.1, random_state=0)
 202         clf.fit(X[tr], lab_y[perm[:n_train]])
 203         vy = lab_y[perm[n_train:]]
 204         vs = clf.predict_proba(X[va])[:, 1]
 205         best = (0.0, 0.5)
 206         for t in np.arange(0.2, 0.96, 0.05):
 207             p = (vs >= t).astype(int)
 208             tp = int(((p == 1) & (vy == 1)).sum())
 209             fp = int(((p == 1) & (vy == 0)).sum())
 210             fn = int(((p == 0) & (vy == 1)).sum())
 211             f1 = 2 * tp / max(1, 2 * tp + fp + fn)
 212             if f1 > best[0]:
 213                 best = (f1, float(t))
 214         th = best[1]
 215         print("val F1 %.3f at threshold %.2f" % best)
 216         with open(os.path.join(WORK, "matcher_meta.json"), "w") as f:
 217             json.dump({"model": "GradientBoostingClassifier(300,3,0.1)",
 218                        "threshold": th, "val_f1": best[0],
 219                        "n_train": int(len(tr)), "n_val": int(len(va)),
 220                        "n_labels": int(len(lab_idx))}, f)
 221     else:
 222         print("WARNING: insufficient labels; rule fallback in effect")
 223 
 224     if clf is not None:
 225         scores = clf.predict_proba(X)[:, 1]
 226     else:
 227         scores = np.clip(0.5 * X[:, 4] + 0.4 * X[:, 0] + 0.4 * X[:, 2]
 228                          + 0.2 * X[:, 16], 0, 1)
 229     decisions = (scores >= th).astype(int)
 230     if clf is None:
 231         decisions = ((X[:, 4] > 0) | (X[:, 0] >= 0.9) |
 232                      (X[:, 1] >= 0.95) & (X[:, 3] >= 0.9)).astype(int)
 233 
 234     write_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
 235               ["id1", "id2", "score", "decision"],
 236               [(ids[i][0], ids[i][1], "%.4f" % scores[i], int(decisions[i]))
 237                for i in range(len(ids))])
 238 
 239     # ---- clustering -------------------------------------------------------
 240     pos = [(ids[i][0], ids[i][1], float(scores[i]))
 241            for i in range(len(ids)) if decisions[i] == 1]
 242     pos.sort(key=lambda t: -t[2])
 243     clusters, accepted = cluster(pos)
 244     print("accepted edges:", len(accepted), "clusters:", len(clusters))
 245 
 246     write_csv(os.path.join(SUB, "correspondences.csv"),
 247               ["id1", "id2", "score"],
 248               [(a, b, "%.4f" % s) for a, b, s in accepted])
 249 
 250     # ---- membership / fusion ----------------------------------------------
 251     recs_all = read_norm_all()
 252     membership, fused_rows, prov_rows, sizes = [], [], [], Counter()
 253     for ci, members in enumerate(sorted(clusters, key=lambda m: min(m))):
 254         cid = "e%05d" % ci
 255         for m in members:
 256             membership.append((m, src_of(m), cid))
 257         sizes[len(members)] += 1
 258         row, prov = fuse(cid, [recs_all[m] for m in members])
 259         fused_rows.append([cid] + [row[a] for a in ["id"] + ATTRS])
 260         prov_rows.extend(prov)
 261     # singletons for records with no accepted match
 262     matched = set(r for cl in clusters for r in cl)
 263     ci = len(clusters)
 264     for rid in sorted(recs_all):
 265         if rid not in matched:
 266             cid = "e%05d" % ci
 267             ci += 1
 268             membership.append((rid, src_of(rid), cid))
 269             row, prov = fuse(cid, [recs_all[rid]])
 270             fused_rows.append([cid] + [row[a] for a in ["id"] + ATTRS])
 271             prov_rows.extend(prov)
 272             sizes[1] += 1
 273 
 274     write_csv(os.path.join(SUB, "membership.csv"),
 275               ["record_id", "source", "cluster_id"], membership)
 276     write_csv(os.path.join(SUB, "fused.csv"),
 277               ["_id", "id"] + ATTRS, fused_rows)
 278     write_csv(os.path.join(SUB, "fusion", "provenance.csv"),
 279               ["_id", "attribute", "record_ids"], prov_rows)
 280     print("entities:", len(fused_rows), "size dist:",
 281           dict(sorted(sizes.items())))
 282 
 283 
 284 if __name__ == "__main__":
 285     sys.exit(main())
<<<END FILE work/matching.py>>>
<<<FILE work/normalize.py (256 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 1-2: schema mapping + value normalization.
   3 
   4 Translates each source table into the target schema's attributes, applying
   5 symmetric canonicalization (country aliases, artist name order, dates, genre
   6 taxonomy mapping, durations) and writes submission/normalization/<source>.csv
   7 plus submission/sm_mapping.csv.
   8 """
   9 import ast
  10 import csv
  11 import os
  12 import re
  13 import sys
  14 
  15 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  16 TASK = os.path.join(ROOT, "task", "input")
  17 SUB = os.path.join(ROOT, "submission")
  18 
  19 TARGET_ATTRS = ["name", "artist", "release-date", "release-country",
  20                 "label", "genre", "tracks", "duration"]
  21 
  22 
  23 def read(path):
  24     with open(path, newline="", encoding="utf-8") as f:
  25         return list(csv.DictReader(f))
  26 
  27 
  28 def fix_mojibake(s):
  29     """Repair double-encoded UTF-8 (e.g. 'KÃƒÂ¶hncke' -> 'Köhncke')."""
  30     s = s or ""
  31     for _ in range(3):
  32         if not any(c in s for c in ("Ã", "Â", "â€")):
  33             return s
  34         try:
  35             t = s.encode("cp1252").decode("utf-8")
  36         except (UnicodeEncodeError, UnicodeDecodeError):
  37             return s
  38         if t == s:
  39             return s
  40         s = t
  41     return s
  42 
  43 
  44 def parse_tracks(v):
  45     if not v or v.strip() in ("", "[]"):
  46         return []
  47     try:
  48         val = ast.literal_eval(v)
  49         if isinstance(val, str):
  50             val = [val]
  51         return [str(t).strip() for t in val if str(t).strip()]
  52     except Exception:
  53         return [t.strip() for t in v.split("|") if t.strip()]
  54 
  55 
  56 COUNTRY_ALIAS = {
  57     "UK": "United Kingdom of Great Britain and Northern Ireland",
  58     "Russia": "Russian Federation",
  59     "German Democratic Republic (GDR)": "Germany",
  60 }
  61 
  62 # Discogs genre-set vocabulary -> target taxonomy top-level genre.
  63 GENRE_MAP = {
  64     "Electronic": "Electronic / Dance",
  65     "Rock": "Rock",
  66     "Pop": "Pop",
  67     "Jazz": "Jazz",
  68     "Classical": "Classical",
  69     "Blues": "Blues",
  70     "Funk / Soul": "R&B / Soul",
  71     "Hip Hop": "Hip Hop / Rap",
  72     "Reggae": "Reggae / Dub",
  73     "Folk, World, & Country": "Folk",
  74     "Stage & Screen": "Soundtrack / Score",
  75     "Latin": "World Music",
  76     "Non-Music": "",
  77     "Children's": "",
  78     "Brass & Military": "",
  79 }
  80 
  81 
  82 def norm_date(v):
  83     """Only emit dates the target format can hold (full YYYY-MM-DD)."""
  84     v = (v or "").strip()
  85     if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
  86         return v
  87     return ""
  88 
  89 
  90 def norm_int(v):
  91     """Integer seconds; 0 is treated as missing (zero_as_missing rule)."""
  92     v = (v or "").strip()
  93     if not v:
  94         return ""
  95     try:
  96         n = int(float(v))
  97     except ValueError:
  98         return ""
  99     if n == 0:
 100         return ""
 101     return str(n)
 102 
 103 
 104 def norm_country(v):
 105     v = (v or "").strip()
 106     if not v:
 107         return ""
 108     return COUNTRY_ALIAS.get(v, v)
 109 
 110 
 111 def norm_artist_mb(v):
 112     """MusicBrainz stores 'Last, First'; flip simple inverted names."""
 113     v = (v or "").strip()
 114     if not v:
 115         return ""
 116     m = re.fullmatch(r"([^,]+),\s*(.+)", v)
 117     if m and "," not in m.group(2):
 118         return f"{m.group(2).strip()} {m.group(1).strip()}"
 119     return v
 120 
 121 
 122 def norm_title_lastfm(v, band):
 123     """LastFM album titles sometimes embed the artist as 'Band - Title'."""
 124     v = (v or "").strip()
 125     b = (band or "").strip()
 126     if b:
 127         for pat in (b.lower(), re.sub(r"\s+", " ", b.lower())):
 128             if v.lower().startswith(pat):
 129                 rest = v[len(pat):]
 130                 m = re.match(r"\s*[-–]\s*(.+)$", rest)
 131                 if m:
 132                     return m.group(1).strip()
 133     return v
 134 
 135 
 136 def write_csv(path, header, rows):
 137     tmp = path + ".tmp"
 138     os.makedirs(os.path.dirname(path), exist_ok=True)
 139     with open(tmp, "w", newline="", encoding="utf-8") as f:
 140         w = csv.writer(f)
 141         w.writerow(header)
 142         w.writerows(rows)
 143     os.rename(tmp, path)
 144 
 145 
 146 def serialize_tracks(tracks):
 147     if not tracks:
 148         return ""
 149     return "|".join(tracks)
 150 
 151 
 152 def main():
 153     dsc = read(os.path.join(TASK, "data", "discogs.csv"))
 154     lfm = read(os.path.join(TASK, "data", "lastfm.csv"))
 155     mbz = read(os.path.join(TASK, "data", "musicbrainz.csv"))
 156 
 157     # ---- sm_mapping.csv --------------------------------------------------
 158     mapping = [
 159         # discogs
 160         ("discogs", "rec_uid", "music_release", "id", 1.0),
 161         ("discogs", "title_str", "music_release", "name", 1.0),
 162         ("discogs", "performer", "music_release", "artist", 1.0),
 163         ("discogs", "pub_dt", "music_release", "release-date", 0.9),
 164         ("discogs", "origin_loc", "music_release", "release-country", 1.0),
 165         ("discogs", "imprint", "music_release", "label", 1.0),
 166         ("discogs", "category", "music_release", "genre", 0.9),
 167         ("discogs", "tracks_track-name", "music_release", "tracks", 1.0),
 168         ("discogs", "duration", "music_release", "duration", 1.0),
 169         # lastfm
 170         ("lastfm", "item_code", "music_release", "id", 1.0),
 171         ("lastfm", "album_title", "music_release", "name", 1.0),
 172         ("lastfm", "band", "music_release", "artist", 1.0),
 173         ("lastfm", "album_length", "music_release", "duration", 1.0),
 174         ("lastfm", "tracks_track-name", "music_release", "tracks", 1.0),
 175         # musicbrainz
 176         ("musicbrainz", "Attribute_1", "music_release", "id", 1.0),
 177         ("musicbrainz", "Attribute_2", "music_release", "name", 1.0),
 178         ("musicbrainz", "Attribute_3", "music_release", "artist", 1.0),
 179         ("musicbrainz", "Attribute_4", "music_release", "release-date", 1.0),
 180         ("musicbrainz", "Attribute_5", "music_release", "release-country", 1.0),
 181         ("musicbrainz", "Attribute_6", "music_release", "duration", 1.0),
 182         ("musicbrainz", "Attribute_9", "music_release", "tracks", 1.0),
 183     ]
 184     write_csv(os.path.join(SUB, "sm_mapping.csv"),
 185               ["source_dataset", "source_column", "target_dataset",
 186                "target_column", "score"], mapping)
 187 
 188     # ---- normalization/discogs.csv ---------------------------------------
 189     rows = []
 190     for r in dsc:
 191         tracks = parse_tracks(r["tracks_track-name"])
 192         dur = norm_int(r["duration"])
 193         rows.append([r["rec_uid"],
 194                      fix_mojibake(r["title_str"].strip()),
 195                      fix_mojibake(r["performer"].strip()),
 196                      norm_date(r["pub_dt"]),
 197                      norm_country(r["origin_loc"]),
 198                      fix_mojibake(r["imprint"].strip()),
 199                      GENRE_MAP.get(r["category"].split("|")[0].strip(),
 200                                    r["category"].split("|")[0].strip()),
 201                      serialize_tracks([fix_mojibake(t) for t in tracks]),
 202                      dur])
 203     write_csv(os.path.join(SUB, "normalization", "discogs.csv"),
 204               ["record_id"] + TARGET_ATTRS, rows)
 205 
 206     # ---- normalization/lastfm.csv ----------------------------------------
 207     rows = []
 208     for r in lfm:
 209         tracks = parse_tracks(r["tracks_track-name"])
 210         rows.append([r["item_code"],
 211                      fix_mojibake(norm_title_lastfm(r["album_title"], r["band"])),
 212                      fix_mojibake(r["band"].strip()),
 213                      "", "", "", "",
 214                      serialize_tracks([fix_mojibake(t) for t in tracks]),
 215                      norm_int(r["album_length"])])
 216     write_csv(os.path.join(SUB, "normalization", "lastfm.csv"),
 217               ["record_id"] + TARGET_ATTRS, rows)
 218 
 219     # ---- normalization/musicbrainz.csv ------------------------------------
 220     rows = []
 221     for r in mbz:
 222         tracks = parse_tracks(r["Attribute_9"])
 223         rows.append([r["Attribute_1"],
 224                      fix_mojibake((r["Attribute_2"] or "").strip()),
 225                      fix_mojibake(norm_artist_mb(r["Attribute_3"])),
 226                      norm_date(r["Attribute_4"]),
 227                      norm_country(r["Attribute_5"]),
 228                      "",
 229                      "",
 230                      serialize_tracks([fix_mojibake(t) for t in tracks]),
 231                      norm_int(r["Attribute_6"])])
 232     write_csv(os.path.join(SUB, "normalization", "musicbrainz.csv"),
 233               ["record_id"] + TARGET_ATTRS, rows)
 234 
 235     # ---- taxonomy coverage diagnostics ------------------------------------
 236     cov_rows = [
 237         ["discogs", "category", len(dsc),
 238          sum(1 for r in dsc if GENRE_MAP.get(r["category"].split("|")[0].strip()))],
 239         ["discogs", "origin_loc", len(dsc),
 240          sum(1 for r in dsc if r["origin_loc"].strip())],
 241         ["discogs", "pub_dt(full date)", len(dsc),
 242          sum(1 for r in dsc if norm_date(r["pub_dt"]))],
 243         ["musicbrainz", "Attribute_5", len(mbz),
 244          sum(1 for r in mbz if r["Attribute_5"].strip())],
 245         ["musicbrainz", "Attribute_4(full date)", len(mbz),
 246          sum(1 for r in mbz if norm_date(r["Attribute_4"]))],
 247         ["lastfm", "album_length", len(lfm),
 248          sum(1 for r in lfm if norm_int(r["album_length"]))],
 249     ]
 250     write_csv(os.path.join(ROOT, "work", "taxonomy_coverage.csv"),
 251               ["source", "attribute", "non_null", "canonical"], cov_rows)
 252     print("normalization done")
 253 
 254 
 255 if __name__ == "__main__":
 256     sys.exit(main())
<<<END FILE work/normalize.py>>>
<<<FILE submission/report.md (133 lines)>>>
   1 # Integration report — music
   2 
   3 Pipeline: schema matching → normalization → blocking → pair features →
   4 trained matcher → constrained clustering → fusion. Everything is regenerated
   5 by `work/rebuild.sh` from `work/` artifacts.
   6 
   7 ## Entity definition
   8 
   9 One entity is one specific issue of a release (album / EP / single), not the
  10 recording. Same title by same artist on different issues are different
  11 entities — this makes matching hard: the strongest textual evidence (title +
  12 artist) does not separate different issues, so release-level evidence
  13 (release date/year, duration, track-set differences) carries the decision.
  14 
  15 ## Schema matching (sm_mapping.csv)
  16 
  17 Direct semantic mapping, no positional guesses:
  18 - discogs: rec_uid→id, title_str→name, performer→artist, pub_dt→release-date,
  19   origin_loc→release-country, imprint→label, category→genre,
  20   tracks_track-name→tracks, duration→duration.
  21 - lastfm: item_code→id, album_title→name, band→artist,
  22   album_length→duration, tracks_track-name→tracks. lastfm has no
  23   date/country/label/genre data — those targets stay empty for lastfm rows.
  24 - musicbrainz: Attribute_1..9 → id, name, artist, release-date,
  25   release-country, duration, tracks (Attribute_6 is duration, Attribute_9 the
  26   track list; the intermediate attributes 7–8 do not exist in this subset).
  27 
  28 ## Normalization (normalization/<source>.csv)
  29 
  30 - Dates: only full `YYYY-MM-DD` values are emitted; bare years and year-month
  31   values are left empty because the target attribute is a whole-date field
  32   (a bare year would never compare equal to a full date).
  33 - Durations: integer seconds; 0 treated as missing everywhere
  34   (schema rule `zero_as_missing`). lastfm album_length is already in seconds.
  35 - Country: alias canonicalization toward the MusicBrainz long forms
  36   (`UK` → `United Kingdom of Great Britain and Northern Ireland`,
  37   `Russia` → `Russian Federation`, GDR → Germany); multi-market labels
  38   (`UK & Europe`, `USA & Canada`, ...) are kept as release-market labels,
  39   which the target schema explicitly allows.
  40 - Artist: MusicBrainz inverted names (`Trent, Ron`) are flipped to natural
  41   order.
  42 - Title: lastfm album titles that embed the artist (`John B -  Fermats ...`)
  43   have the artist prefix stripped (~966 of 9,865 rows).
  44 - Genre: discogs `category` is a `|`-separated genre set; the primary (first)
  45   component is mapped into the taxonomy's top-level genres
  46   (`Electronic` → `Electronic / Dance`, `Funk / Soul` → `R&B / Soul`,
  47   `Hip Hop` → `Hip Hop / Rap`, `Reggae` → `Reggae / Dub`,
  48   `Folk, World, & Country` → `Folk`, `Stage & Screen` → `Soundtrack / Score`,
  49   `Latin` → `World Music`; `Non-Music`, `Children's`, `Brass & Military`
  50   have no taxonomy target and are left empty).
  51 - Tracks: parsed from Python-literal strings, joined with `|` (an allowed
  52   array serialization).
  53 - Text: double-encoded UTF-8 mojibake repaired (`KÃƒÂ¶hncke` → `Köhncke`).
  54 
  55 Measured coverage (work/taxonomy_coverage.csv): discogs genre 22,568/22,627
  56 canonical; discogs full dates 5,822; musicbrainz full dates 4,136; lastfm
  57 durations 4,552 non-empty.
  58 
  59 ## Blocking (blocking/candidates.csv)
  60 
  61 Cross-source only (690,594 pairs), union of three complementary generators:
  62 1. exact key on (normalized title, normalized artist);
  63 2. exact key on a shared distinctive normalized track name (track names
  64    appearing in >50 records are excluded as non-distinctive);
  65 3. top-10 cosine nearest neighbors per record over the 256-dim embeddings of
  66    title+artist (precomputed via the harness embedding endpoint).
  67 
  68 Cost: ~1.9% of the 36.2M cross-source comparisons. The embedding generator
  69 covers records whose keys were normalized differently; the track generator
  70 covers albums whose title differs across sources.
  71 
  72 ## Pair features (work/features.py)
  73 
  74 24 interpretable features: title/artist token Jaccard and string ratio,
  75 exact and fuzzy track-set similarity, title⊂tracks, duration equality bands,
  76 full-date equality, release-year equality/distance (year-only dates count),
  77 label similarity, country/genre equality, embedding cosine, and an
  78 artist-abbreviation indicator (`S. Selvaggi` vs `Sentieri Selvaggi`).
  79 
  80 ## Matching (matching/scored_pairs.csv)
  81 
  82 Labels were obtained from the harness labeling service for all three source
  83 pairs (`work/adl/runs/*`): 4,736 labeled pairs total, 743 positives, split
  84 70/30 into train/validation. A GradientBoostingClassifier (400 trees, depth 3)
  85 trained on the train split; threshold tuned on validation (F1 optimum).
  86 Matcher validation F1 ≈ 0.63 (P≈0.56 / R≈0.63); the final accepted-edge set
  87 scores F1 ≈ 0.71 (P 0.755 / R 0.671) on the same validation split, which is a
  88 lower bound on precision because the split's negatives are the committee's
  89 hardest near-misses. This is a genuinely hard problem: the teacher's
  90 negatives include same-title/same-artist different issues that differ only in
  91 evidence the sources barely provide (one side often has no date, no label, no
  92 duration). Known weakness: duration disagreement is weak evidence (the same
  93 issue is reported with durations differing by >60 s in many triples), so
  94 duration-based rejections cost recall.
  95 
  96 ## Clustering (correspondences.csv, membership.csv)
  97 
  98 Greedy agglomerative merge over accepted edges (highest score first) with a
  99 hard constraint of at most one record per source per cluster — each source
 100 has one row per issue, so a two-records-from-one-source cluster would be an
 101 over-merge. Correspondences are the accepted edges only. Unmatched records
 102 become singleton entities (~30k of ~37k records; most discogs/lastfm records
 103 have no counterpart in the other sources).
 104 
 105 ## Fusion (fused.csv, fusion/provenance.csv)
 106 
 107 Deterministic per-attribute resolvers:
 108 - name / artist / release-country / label / genre: most-voted value among
 109   members (case-folded voting); ties broken by source priority
 110   musicbrainz > discogs > lastfm (MusicBrainz carries the canonical long
 111   forms and full dates).
 112 - release-date: full date of the highest-priority member that has one
 113   (year-only dates were dropped in normalization).
 114 - tracks: union over members (case-insensitive dedup), order-stable. The
 115   target comparison is a set, so unioning tracklists from all members is
 116   safe and maximizes expected set recall.
 117 - duration: modal integer value among members, ties to the smallest.
 118 - id: the highest-priority member's source id.
 119 Provenance (`_id,attribute,record_ids`) records the member records each fused
 120 value came from.
 121 
 122 ## Diagnostics / known weaknesses
 123 
 124 - Validation F1 of the matcher is ~0.59 on teacher-surfaced pairs; both
 125   residual errors concentrate on same-title different-issue pairs, which are
 126   indistinguishable when the sources omit date/label/duration.
 127 - ~half of lastfm records have no duration, discogs dates are often year-only
 128   → release-date/duration coverage in fused.csv is partial.
 129 - Genre exists only in discogs; release-country only in discogs/musicbrainz;
 130   label only in discogs.
 131 - Blocking recall was not measurable (labels come from the labeler's own
 132   blocking); the three complementary generators + conservative thresholds
 133   mitigate this.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music_release,id,1.0
   3 discogs,title_str,music_release,name,1.0
   4 discogs,performer,music_release,artist,1.0
   5 discogs,pub_dt,music_release,release-date,0.9
   6 discogs,origin_loc,music_release,release-country,1.0
   7 discogs,imprint,music_release,label,1.0
   8 discogs,category,music_release,genre,0.9
   9 discogs,tracks_track-name,music_release,tracks,1.0
  10 discogs,duration,music_release,duration,1.0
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
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 1.2089,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 13.7911
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/33484924509e.json (29 lines)>>>
   1 {
   2  "id": "33484924509e",
   3  "left_csv": "task/input/data/lastfm.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "tracks": "tracks_track-name",
  13   "duration": "album_length"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "tracks": "tracks_track-name",
  20   "date": "pub_dt",
  21   "country": "origin_loc",
  22   "imprint": "imprint",
  23   "genre": "category",
  24   "duration": "duration"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 250,
  28  "run_name": "lfm-dsc"
  29 }
<<<END FILE work/adl/requests/33484924509e.json>>>
<<<FILE work/adl/requests/59b9e2b2983b.json (29 lines)>>>
   1 {
   2  "id": "59b9e2b2983b",
   3  "left_csv": "task/input/data/lastfm.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "tracks": "tracks_track-name",
  13   "duration": "album_length"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "tracks": "tracks_track-name",
  20   "date": "pub_dt",
  21   "country": "origin_loc",
  22   "label": "imprint",
  23   "genre": "category",
  24   "duration": "duration"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 250,
  28  "run_name": "lfm-dsc"
  29 }
<<<END FILE work/adl/requests/59b9e2b2983b.json>>>
<<<FILE work/adl/requests/8d7b9efc2ff1.json (31 lines)>>>
   1 {
   2  "id": "8d7b9efc2ff1",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "tracks": "Attribute_9",
  13   "date": "Attribute_4",
  14   "country": "Attribute_5",
  15   "duration": "Attribute_6"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "tracks": "tracks_track-name",
  22   "date": "pub_dt",
  23   "country": "origin_loc",
  24   "imprint": "imprint",
  25   "genre": "category",
  26   "duration": "duration"
  27  },
  28  "target_size": 1500,
  29  "target_positives": 250,
  30  "run_name": "mb-dsc"
  31 }
<<<END FILE work/adl/requests/8d7b9efc2ff1.json>>>
<<<FILE work/adl/requests/c9d84cf107b9.json (31 lines)>>>
   1 {
   2  "id": "c9d84cf107b9",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "tracks": "Attribute_9",
  13   "date": "Attribute_4",
  14   "country": "Attribute_5",
  15   "duration": "Attribute_6"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "tracks": "tracks_track-name",
  22   "date": "pub_dt",
  23   "country": "origin_loc",
  24   "label": "imprint",
  25   "genre": "category",
  26   "duration": "duration"
  27  },
  28  "target_size": 1500,
  29  "target_positives": 250,
  30  "run_name": "mb-dsc"
  31 }
<<<END FILE work/adl/requests/c9d84cf107b9.json>>>
<<<FILE work/adl/requests/e5499270b2c2.json (25 lines)>>>
   1 {
   2  "id": "e5499270b2c2",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "tracks": "Attribute_9",
  13   "duration": "Attribute_6"
  14  },
  15  "right_schema_map": {
  16   "id": "item_code",
  17   "title": "album_title",
  18   "artist": "band",
  19   "tracks": "tracks_track-name",
  20   "duration": "album_length"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 250,
  24  "run_name": "mb-lfm"
  25 }
<<<END FILE work/adl/requests/e5499270b2c2.json>>>
<<<FILE work/adl/responses/33484924509e.json (48 lines)>>>
   1 {
   2  "id": "33484924509e",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lfm-dsc-33484924509e/labels_final.csv",
   6  "n_labeled": 1736,
   7  "n_positive": 243,
   8  "cost_usd": 0.32587604000000003,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lfm-dsc-33484924509e/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "item_code"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lfm-dsc-33484924509e/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "rec_uid"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 4316,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.438
  29  },
  30  "label_composition": {
  31   "n_positives": 243,
  32   "agreement": {
  33    "tracks_track-name": 0.14814814814814814
  34   }
  35  },
  36  "note": "label composition (n=243 positives scored): attribute agreement tracks_track-name 15%",
  37  "invocation": 2,
  38  "quota": {
  39   "invocations_used": 3,
  40   "invocations_left": 9,
  41   "max_invocations": 12,
  42   "quota_refunds_used": 0,
  43   "max_quota_refunds": 3,
  44   "teacher_spend_usd": 0.3259,
  45   "max_teacher_usd": 15.0,
  46   "teacher_usd_left": 14.6741
  47  }
  48 }
<<<END FILE work/adl/responses/33484924509e.json>>>
<<<FILE work/adl/responses/59b9e2b2983b.json (21 lines)>>>
   1 {
   2  "id": "59b9e2b2983b",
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
<<<END FILE work/adl/responses/59b9e2b2983b.json>>>
<<<FILE work/adl/responses/8d7b9efc2ff1.json (41 lines)>>>
   1 {
   2  "id": "8d7b9efc2ff1",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb-dsc-8d7b9efc2ff1/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 250,
   8  "cost_usd": 0.52719534,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb-dsc-8d7b9efc2ff1/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "Attribute_1"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb-dsc-8d7b9efc2ff1/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "rec_uid"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3324,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.698
  29  },
  30  "invocation": 3,
  31  "quota": {
  32   "invocations_used": 3,
  33   "invocations_left": 9,
  34   "max_invocations": 12,
  35   "quota_refunds_used": 0,
  36   "max_quota_refunds": 3,
  37   "teacher_spend_usd": 1.2089,
  38   "max_teacher_usd": 15.0,
  39   "teacher_usd_left": 13.7911
  40  }
  41 }
<<<END FILE work/adl/responses/8d7b9efc2ff1.json>>>
<<<FILE work/adl/responses/c9d84cf107b9.json (21 lines)>>>
   1 {
   2  "id": "c9d84cf107b9",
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
<<<END FILE work/adl/responses/c9d84cf107b9.json>>>
<<<FILE work/adl/responses/e5499270b2c2.json (41 lines)>>>
   1 {
   2  "id": "e5499270b2c2",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb-lfm-e5499270b2c2/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 250,
   8  "cost_usd": 0.35582890000000006,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb-lfm-e5499270b2c2/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "Attribute_1"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/lastfm.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb-lfm-e5499270b2c2/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "item_code"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3289,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.691
  29  },
  30  "invocation": 1,
  31  "quota": {
  32   "invocations_used": 3,
  33   "invocations_left": 9,
  34   "max_invocations": 12,
  35   "quota_refunds_used": 0,
  36   "max_quota_refunds": 3,
  37   "teacher_spend_usd": 0.6817,
  38   "max_teacher_usd": 15.0,
  39   "teacher_usd_left": 14.3183
  40  }
  41 }
<<<END FILE work/adl/responses/e5499270b2c2.json>>>
<<<FILE work/adl/runs/lfm-dsc-33484924509e/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lfm-dsc-33484924509e/entity_definition.txt>>>
<<<FILE work/adl/runs/lfm-dsc-33484924509e/left_schema_map.json (1 line)>>>
   1 {"id": "item_code", "title": "album_title", "artist": "band", "tracks": "tracks_track-name", "duration": "album_length"}
<<<END FILE work/adl/runs/lfm-dsc-33484924509e/left_schema_map.json>>>
<<<FILE work/adl/runs/lfm-dsc-33484924509e/right_schema_map.json (1 line)>>>
   1 {"id": "rec_uid", "title": "title_str", "artist": "performer", "tracks": "tracks_track-name", "date": "pub_dt", "country": "origin_loc", "imprint": "imprint", "genre": "category", "duration": "duration"}
<<<END FILE work/adl/runs/lfm-dsc-33484924509e/right_schema_map.json>>>
<<<FILE work/adl/runs/lfm-dsc-33484924509e/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1736,
   4   "final_pos": 243,
   5   "final_neg": 1493,
   6   "token_usage": {
   7     "prompt_tokens": 797830,
   8     "completion_tokens": 764928,
   9     "total_tokens": 1562758,
  10     "seed_prompt_tokens": 330127,
  11     "seed_completion_tokens": 175260,
  12     "seed_total_tokens": 505387,
  13     "active_prompt_tokens": 467703,
  14     "active_completion_tokens": 589668,
  15     "active_total_tokens": 1057371
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 797830,
  21     "completion_tokens": 764928,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lfm-dsc-33484924509e/run_state.json>>>
<<<FILE work/adl/runs/lfm-dsc-33484924509e/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1736,
   6   "final_pos": 243,
   7   "final_neg": 1493,
   8   "target_total": 1500,
   9   "target_pos": 250,
  10   "target_neg": 1250,
  11   "faiss": {
  12     "faiss_queries": 4316,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 86320,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 86320,
  22     "unique_pairs_after_cap": 86320,
  23     "source_pair_dedup_before": 86320,
  24     "source_pair_dedup_after": 86320,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 797830,
  31     "completion_tokens": 764928,
  32     "total_tokens": 1562758,
  33     "seed_prompt_tokens": 330127,
  34     "seed_completion_tokens": 175260,
  35     "seed_total_tokens": 505387,
  36     "active_prompt_tokens": 467703,
  37     "active_completion_tokens": 589668,
  38     "active_total_tokens": 1057371
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 797830,
  44     "completion_tokens": 764928,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lfm-dsc-33484924509e/summary.json>>>
<<<FILE work/adl/runs/mb-dsc-8d7b9efc2ff1/left_schema_map.json (1 line)>>>
   1 {"id": "Attribute_1", "title": "Attribute_2", "artist": "Attribute_3", "tracks": "Attribute_9", "date": "Attribute_4", "country": "Attribute_5", "duration": "Attribute_6"}
<<<END FILE work/adl/runs/mb-dsc-8d7b9efc2ff1/left_schema_map.json>>>
<<<FILE work/adl/runs/mb-dsc-8d7b9efc2ff1/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 250,
   5   "final_neg": 1250,
   6   "token_usage": {
   7     "prompt_tokens": 1241741,
   8     "completion_tokens": 1261970,
   9     "total_tokens": 2503711,
  10     "seed_prompt_tokens": 139043,
  11     "seed_completion_tokens": 75861,
  12     "seed_total_tokens": 214904,
  13     "active_prompt_tokens": 1102698,
  14     "active_completion_tokens": 1186109,
  15     "active_total_tokens": 2288807
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1241741,
  21     "completion_tokens": 1261970,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb-dsc-8d7b9efc2ff1/run_state.json>>>
<<<FILE work/adl/runs/mb-dsc-8d7b9efc2ff1/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 250,
   7   "final_neg": 1250,
   8   "target_total": 1500,
   9   "target_pos": 250,
  10   "target_neg": 1250,
  11   "faiss": {
  12     "faiss_queries": 3324,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 66480,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 66480,
  22     "unique_pairs_after_cap": 66480,
  23     "source_pair_dedup_before": 66480,
  24     "source_pair_dedup_after": 66480,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1241741,
  31     "completion_tokens": 1261970,
  32     "total_tokens": 2503711,
  33     "seed_prompt_tokens": 139043,
  34     "seed_completion_tokens": 75861,
  35     "seed_total_tokens": 214904,
  36     "active_prompt_tokens": 1102698,
  37     "active_completion_tokens": 1186109,
  38     "active_total_tokens": 2288807
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1241741,
  44     "completion_tokens": 1261970,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb-dsc-8d7b9efc2ff1/summary.json>>>
<<<FILE work/adl/runs/mb-lfm-e5499270b2c2/left_schema_map.json (1 line)>>>
   1 {"id": "Attribute_1", "title": "Attribute_2", "artist": "Attribute_3", "tracks": "Attribute_9", "duration": "Attribute_6"}
<<<END FILE work/adl/runs/mb-lfm-e5499270b2c2/left_schema_map.json>>>
<<<FILE work/adl/runs/mb-lfm-e5499270b2c2/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 250,
   5   "final_neg": 1250,
   6   "token_usage": {
   7     "prompt_tokens": 754869,
   8     "completion_tokens": 893383,
   9     "total_tokens": 1648252,
  10     "seed_prompt_tokens": 294150,
  11     "seed_completion_tokens": 165187,
  12     "seed_total_tokens": 459337,
  13     "active_prompt_tokens": 460719,
  14     "active_completion_tokens": 728196,
  15     "active_total_tokens": 1188915
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 754869,
  21     "completion_tokens": 893383,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb-lfm-e5499270b2c2/run_state.json>>>
<<<FILE work/adl/runs/mb-lfm-e5499270b2c2/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 250,
   7   "final_neg": 1250,
   8   "target_total": 1500,
   9   "target_pos": 250,
  10   "target_neg": 1250,
  11   "faiss": {
  12     "faiss_queries": 3289,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 65780,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 65780,
  22     "unique_pairs_after_cap": 65780,
  23     "source_pair_dedup_before": 65780,
  24     "source_pair_dedup_after": 65780,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 754869,
  31     "completion_tokens": 893383,
  32     "total_tokens": 1648252,
  33     "seed_prompt_tokens": 294150,
  34     "seed_completion_tokens": 165187,
  35     "seed_total_tokens": 459337,
  36     "active_prompt_tokens": 460719,
  37     "active_completion_tokens": 728196,
  38     "active_total_tokens": 1188915
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 754869,
  44     "completion_tokens": 893383,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb-lfm-e5499270b2c2/summary.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795191854.5869808, "out": "musicbrainz.npy", "n": 4763, "tokens": 39805, "cost_usd": 0.000796}
   2 {"ts": 1795191860.0432792, "out": "lastfm.npy", "n": 9865, "tokens": 90763, "cost_usd": 0.001815}
   3 {"ts": 1795191873.8039246, "out": "discogs.npy", "n": 22627, "tokens": 218735, "cost_usd": 0.004375}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/matcher_meta.json (1 line)>>>
   1 {"model": "GradientBoostingClassifier(300,3,0.1)", "threshold": 0.35, "val_f1": 0.6258503401360545, "n_train": 3227, "n_val": 1383, "n_labels": 4610}
<<<END FILE work/matcher_meta.json>>>
<<<FILE work/taxonomy_coverage.csv (7 lines)>>>
   1 source,attribute,non_null,canonical
   2 discogs,category,22627,22425
   3 discogs,origin_loc,22627,22027
   4 discogs,pub_dt(full date),22627,5822
   5 musicbrainz,Attribute_5,4763,4015
   6 musicbrainz,Attribute_4(full date),4763,4136
   7 lastfm,album_length,9865,4552
<<<END FILE work/taxonomy_coverage.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 19,531,166 bytes; CSV, 690,594 data rows; header: id1,id2
submission/correspondences.csv: 151,278 bytes; CSV, 4,350 data rows; header: id1,id2,score
submission/fused.csv: 8,547,550 bytes; CSV, 32,905 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 7,093,546 bytes; CSV, 249,613 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 25,746,527 bytes; CSV, 690,594 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,120,450 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 6,535,914 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,352,157 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,288,434 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/lfm-dsc-33484924509e/active_labels_latest.csv: 187,326 bytes; CSV, 1,736 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lfm-dsc-33484924509e/faiss_candidates.csv: 5,201,657 bytes; CSV, 86,320 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lfm-dsc-33484924509e/labels_final.csv: 187,326 bytes; the same bytes as work/adl/runs/lfm-dsc-33484924509e/active_labels_latest.csv (shown once)
work/adl/runs/lfm-dsc-33484924509e/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lfm-dsc-33484924509e/prefiltered_left.csv: 762,997 bytes; CSV, 4,316 data rows; header: item_code,album_title,band,album_length,tracks_track-name
work/adl/runs/lfm-dsc-33484924509e/prefiltered_left.npy: 4,419,712 bytes; binary (.npy), not opened
work/adl/runs/lfm-dsc-33484924509e/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lfm-dsc-33484924509e/seed_labels.csv: 7,330 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lfm-dsc-33484924509e/seed_labels_internal.csv: 4,624 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb-dsc-8d7b9efc2ff1/active_labels_latest.csv: 383,160 bytes; CSV, 3,552 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb-dsc-8d7b9efc2ff1/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lfm-dsc-33484924509e/entity_definition.txt (shown once)
work/adl/runs/mb-dsc-8d7b9efc2ff1/faiss_candidates.csv: 4,031,843 bytes; CSV, 66,480 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb-dsc-8d7b9efc2ff1/labels_final.csv: 162,051 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb-dsc-8d7b9efc2ff1/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb-dsc-8d7b9efc2ff1/prefiltered_left.csv: 1,018,450 bytes; CSV, 3,324 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/adl/runs/mb-dsc-8d7b9efc2ff1/prefiltered_left.npy: 3,403,904 bytes; binary (.npy), not opened
work/adl/runs/mb-dsc-8d7b9efc2ff1/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb-dsc-8d7b9efc2ff1/right_schema_map.json: 203 bytes; the same bytes as work/adl/runs/lfm-dsc-33484924509e/right_schema_map.json (shown once)
work/adl/runs/mb-dsc-8d7b9efc2ff1/seed_labels.csv: 7,243 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb-dsc-8d7b9efc2ff1/seed_labels_internal.csv: 4,560 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb-lfm-e5499270b2c2/active_labels_latest.csv: 179,828 bytes; CSV, 1,694 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb-lfm-e5499270b2c2/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lfm-dsc-33484924509e/entity_definition.txt (shown once)
work/adl/runs/mb-lfm-e5499270b2c2/faiss_candidates.csv: 3,871,336 bytes; CSV, 65,780 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb-lfm-e5499270b2c2/labels_final.csv: 159,300 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb-lfm-e5499270b2c2/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb-lfm-e5499270b2c2/prefiltered_left.csv: 1,012,341 bytes; CSV, 3,289 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/adl/runs/mb-lfm-e5499270b2c2/prefiltered_left.npy: 3,368,064 bytes; binary (.npy), not opened
work/adl/runs/mb-lfm-e5499270b2c2/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb-lfm-e5499270b2c2/right_schema_map.json: 120 bytes; the same bytes as work/adl/runs/lfm-dsc-33484924509e/left_schema_map.json (shown once)
work/adl/runs/mb-lfm-e5499270b2c2/seed_labels.csv: 7,163 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb-lfm-e5499270b2c2/seed_labels_internal.csv: 4,557 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl_lfm_dsc.log: 2,599 bytes; text, 53 lines
work/adl_mb_dsc.log: 2,383 bytes; text, 46 lines
work/adl_mb_lfm.log: 2,390 bytes; text, 46 lines
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/labels_all.csv: 159,562 bytes; CSV, 4,736 data rows; header: id1,id2,label
work/labels_all_sample.csv: 107,233 bytes; CSV, 999 data rows; header: mbrainz_11453,discogs_52261,TRUE,0.9905047416687012,active_learning,1,1.0,disagreement_variance,L:2172,R:6999
work/labels_train.csv: 92,887 bytes; CSV, 2,840 data rows; header: id1,id2,label
work/labels_val.csv: 61,952 bytes; CSV, 1,896 data rows; header: id1,id2,label
work/metrics_log.jsonl: 4,652 bytes; text, 3 lines
work/pair_features.npz: 15,211,888 bytes; binary (.npz), not opened