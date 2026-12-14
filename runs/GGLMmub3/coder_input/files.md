The files of workspace/work/ and workspace/submission/ as the run left them (89 files; pylibs/, bin/ and __pycache__/ left out). 30 files follow in full, each line with its number; then one line of facts per other file (59).
<<<FILE work/rebuild.sh (12 lines)>>>
   1 #!/bin/bash
   2 # Regenerate every submission data file from saved artifacts (no network,
   3 # no training: train_match.py reloads the cached model.joblib/threshold).
   4 set -e
   5 cd "$(dirname "$0")/.."
   6 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   7 
   8 $PY -I work/normalize.py
   9 $PY -I work/block_match.py
  10 $PY -I work/train_match.py
  11 $PY -I work/fuse.py
  12 $PY -I scripts/self_check.py || true
<<<END FILE work/rebuild.sh>>>
<<<FILE work/block_match.py (321 lines)>>>
   1 #!/usr/bin/env python3
   2 """Stage 3-4: blocking + pair scoring.
   3 
   4 Blocking: cross-source candidates from (a) shared track names, (b) shared
   5 rare title tokens, (c) shared (artist, title-token) keys. Features are
   6 written for pair scoring; a heuristic score is computed, then (if labels
   7 exist) a trained model refines scores and decisions.
   8 """
   9 import json
  10 import re
  11 import sys
  12 from collections import Counter, defaultdict
  13 from pathlib import Path
  14 
  15 import numpy as np
  16 import pandas as pd
  17 
  18 WS = Path(__file__).resolve().parent.parent
  19 SUB = WS / "submission"
  20 NORM = SUB / "normalization"
  21 PAIRS = [("discogs", "lastfm"), ("discogs", "musicbrainz"), ("lastfm", "musicbrainz")]
  22 
  23 
  24 def toks(s):
  25     return re.findall(r"[a-z0-9]+", str(s).lower())
  26 
  27 
  28 def title_norm(s):
  29     return re.sub(r"[^a-z0-9 ]", "", str(s).lower()).strip()
  30 
  31 
  32 def track_norm(s):
  33     return re.sub(r"[^a-z0-9]", "", str(s).lower())
  34 
  35 
  36 UNTITLED = re.compile(r"^\W*untitled\W*$|^\W*-\W*$", re.I)
  37 
  38 
  39 def is_untitled(t):
  40     return bool(UNTITLED.match(str(t).strip()))
  41 
  42 
  43 def jaccard(a, b):
  44     if not a or not b:
  45         return 0.0
  46     return len(a & b) / len(a | b)
  47 
  48 
  49 def load():
  50     out = {}
  51     for src in ["discogs", "lastfm", "musicbrainz"]:
  52         df = pd.read_csv(NORM / f"{src}.csv", dtype=str).fillna("")
  53         yrs = pd.read_csv(WS / "work" / f"years_{src}.csv", dtype=str).fillna("")
  54         df = df.merge(yrs, on="record_id", how="left")
  55         df["track_list"] = df["tracks"].map(lambda s: json.loads(s) if s else [])
  56         df["tset"] = df["track_list"].map(
  57             lambda xs: frozenset(track_norm(x) for x in xs if not is_untitled(x)))
  58         df["ttoks"] = df["name"].map(lambda s: frozenset(toks(s)))
  59         df["atok"] = df["artist"].map(lambda s: frozenset(toks(s)))
  60         out[src] = df
  61     return out
  62 
  63 
  64 def emb_candidates(data, k=10):
  65     """Nearest-neighbour candidates over source embeddings."""
  66     from pathlib import Path as _P
  67     emb_dir = WS / "work" / "emb"
  68     try:
  69         embfile = {"discogs": "discogs.npy", "lastfm": "lastfm.npy",
  70                    "musicbrainz": "mbrainz.npy"}
  71         E = {src: np.load(emb_dir / embfile[src]) for src in data}
  72     except FileNotFoundError:
  73         return {p: set() for p in PAIRS}
  74     # map record_id -> row index (work/<src>.csv rows align with embeddings)
  75     rowid = {}
  76     wfile = {"discogs": "discogs.csv", "lastfm": "lastfm.csv",
  77              "musicbrainz": "mbrainz.csv"}
  78     for src in data:
  79         wdf = pd.read_csv(WS / "work" / wfile[src], dtype=str)
  80         rowid[src] = dict(enumerate(wdf.iloc[:, 0]))
  81     out = {p: set() for p in PAIRS}
  82     for a, b in PAIRS:
  83         A = E[a] / np.linalg.norm(E[a], axis=1, keepdims=True)
  84         B = E[b] / np.linalg.norm(E[b], axis=1, keepdims=True)
  85         sims = A @ B.T
  86         for start in range(0, B.shape[0], 500):
  87             end = min(start + 500, B.shape[0])
  88             sims = A @ B[start:end].T
  89             for jj in range(sims.shape[1]):
  90                 js = np.argpartition(-sims[:, jj], min(k, sims.shape[0] - 1))[:k]
  91                 for i in js:
  92                     out[(a, b)].add((rowid[a][int(i)], rowid[b][start + jj]))
  93     return out
  94 
  95 
  96 def block(data):
  97     """Union of candidate generators per source pair."""
  98     cands = {p: set() for p in PAIRS}
  99     idx = {src: {} for src in data}  # track name -> record ids
 100 
 101     # (a) track signature: >=2 shared normalized track names
 102     for src, df in data.items():
 103         for i, s in zip(df["record_id"], df["tset"]):
 104             for t in s:
 105                 idx[src].setdefault(t, set()).add(i)
 106 
 107     def by_tracks(a_ids, b_ids, b_tset, need=2):
 108         c = Counter()
 109         for t in b_tset:
 110             for i in idx[a].get(t, ()):  # a set below
 111                 c[i] += 1
 112         return {i for i, n in c.items() if n >= need}
 113 
 114     for a, b in PAIRS:
 115         bdf = data[b]
 116         for bi, bset in zip(bdf["record_id"], bdf["tset"]):
 117             c = Counter()
 118             for t in bset:
 119                 for i in idx[a].get(t, ()):
 120                     c[i] += 1
 121             need = 2 if len(bset) >= 4 else 1
 122             for i, n in c.items():
 123                 if n >= need:
 124                     cands[(a, b)].add((i, bi))
 125     return cands
 126 
 127 
 128 def build_title_index(data):
 129     idx = {src: defaultdict(set) for src in data}
 130     for src, df in data.items():
 131         for rid, toks_ in zip(df["record_id"], df["ttoks"]):
 132             for t in toks_:
 133                 idx[src][t].add(rid)
 134     return idx
 135 
 136 
 137 def features(data, a, b, ai, bi, rowa, rowb):
 138     """Pairwise similarity features."""
 139     f = {}
 140     f["emb_cos"] = EMB.get((a, b), {}).get((ai, bi), np.nan)
 141     ta_t, tb_t = rowa["ttoks"], rowb["ttoks"]
 142     f["title_jac"] = jaccard(ta_t, tb_t)
 143     f["title_contain"] = (len(ta_t & tb_t) / min(len(ta_t), len(tb_t))
 144                           if ta_t and tb_t else 0.0)
 145     aa_t, ab_t = rowa["atok"], rowb["atok"]
 146     f["artist_jac"] = jaccard(aa_t, ab_t)
 147     f["artist_contain"] = (len(aa_t & ab_t) / min(len(aa_t), len(ab_t))
 148                            if aa_t and ab_t else 0.0)
 149     ta, tb = rowa["tset"], rowb["tset"]
 150     f["track_jac"] = jaccard(ta, tb)
 151     inter = len(ta & tb)
 152     smaller = min(len(ta), len(tb)) or 1
 153     larger = max(len(ta), len(tb)) or 1
 154     f["track_contain"] = inter / smaller
 155     f["track_contain_big"] = inter / larger
 156     f["n_common_tracks"] = inter
 157     f["n_tracks_min"] = min(len(ta), len(tb))
 158     da, db = rowa["duration"], rowb["duration"]
 159     if da and db:
 160         f["dur_diff"] = min(abs(int(da) - int(db)), 600)
 161         f["dur_match"] = 1.0 if f["dur_diff"] <= 5 else 0.0
 162         f["dur_rel"] = abs(int(da) - int(db)) / max(int(da), int(db))
 163     else:
 164         f["dur_diff"] = np.nan
 165         f["dur_match"] = np.nan
 166         f["dur_rel"] = np.nan
 167     ya, yb = rowa["year"], rowb["year"]
 168     if ya and yb:
 169         f["year_diff"] = min(abs(int(ya[:4]) - int(yb[:4])), 50)
 170     else:
 171         f["year_diff"] = np.nan
 172     # issue-level compatibility: same title/artist/tracks but a different
 173     # full release date (or different release country) = a different issue
 174     da, db = rowa["release-date"], rowb["release-date"]
 175     if da and db:
 176         dd = abs((pd.Timestamp(da) - pd.Timestamp(db)).days)
 177         f["date_diff_days"] = min(dd, 3650)
 178         f["date_mismatch"] = 1.0 if dd > 0 else 0.0
 179     else:
 180         f["date_diff_days"] = np.nan
 181         f["date_mismatch"] = np.nan
 182     ca, cb = rowa["release-country"], rowb["release-country"]
 183     if ca and cb:
 184         f["country_match"] = 1.0 if ca == cb else 0.0
 185     else:
 186         f["country_match"] = np.nan
 187     f["title_exact"] = 1.0 if title_norm(rowa["name"]) == title_norm(rowb["name"]) and rowa["name"] else 0.0
 188     f["artist_exact"] = 1.0 if title_norm(rowa["artist"]) == title_norm(rowb["artist"]) and rowa["artist"] else 0.0
 189     f["artist_initial"] = initial_compat(rowa["artist"], rowb["artist"])
 190     return f
 191 
 192 
 193 def initial_compat(a, b):
 194     """True when one artist is an abbreviated form of the other
 195     (e.g. 'Camille J.' vs 'Jones, Camille' — inverted names, initials)."""
 196     ta, tb = toks(a), toks(b)
 197     if not ta or not tb:
 198         return np.nan
 199     short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
 200     if len(short) < 2:
 201         return np.nan
 202     joined = ",".join(long_)
 203     ok = 0
 204     for t in short:
 205         if t in long_:
 206             ok += 1
 207         elif len(t) == 1 and any(x.startswith(t) for x in long_):
 208             ok += 1
 209         elif f", {t[0]}" in joined or joined.startswith(f"{t[0]},"):
 210             ok += 1
 211     return 1.0 if ok == len(short) else 0.0
 212 
 213 
 214 EMB = {p: {} for p in PAIRS}
 215 
 216 
 217 def fill_emb_cos(data, cands):
 218     """Cosine of source embeddings for each candidate pair (feature)."""
 219     embfile = {"discogs": "discogs.npy", "lastfm": "lastfm.npy",
 220                "musicbrainz": "mbrainz.npy"}
 221     E = {src: np.load(WS / "work" / "emb" / embfile[src]) for src in data}
 222     rowid = {}
 223     wfile = {"discogs": "discogs.csv", "lastfm": "lastfm.csv",
 224              "musicbrainz": "mbrainz.csv"}
 225     for src in data:
 226         wdf = pd.read_csv(WS / "work" / wfile[src], dtype=str)
 227         rowid[src] = dict(enumerate(wdf.iloc[:, 0]))
 228     inv = {src: {v: k for k, v in rowid[src].items()} for src in data}
 229     for src in data:
 230         E[src] = E[src] / np.clip(np.linalg.norm(E[src], axis=1, keepdims=True), 1e-9, None)
 231     for a, b in PAIRS:
 232         for ai, bi in cands[(a, b)]:
 233             ia, ib = inv[a].get(ai), inv[b].get(bi)
 234             if ia is not None and ib is not None:
 235                 EMB[(a, b)][(ai, bi)] = float(E[a][ia] @ E[b][ib])
 236 
 237 
 238 def heuristic_score(f):
 239     s = 0.0
 240     s += 0.25 * f["title_jac"] + 0.10 * f["title_contain"]
 241     s += 0.15 * f["artist_jac"] + 0.05 * f["artist_contain"]
 242     s += 0.25 * f["track_jac"] + 0.10 * f["track_contain"]
 243     if not np.isnan(f.get("dur_match", np.nan)):
 244         s += 0.10 * f["dur_match"]
 245     # no agreement on either title or artist: identical untitled-style
 246     # tracklists are not identity evidence on their own
 247     if f["title_jac"] == 0 and f["artist_jac"] == 0:
 248         s -= 0.25
 249     return s
 250 
 251 
 252 def main():
 253     data = load()
 254     cands = block(data)
 255     title_idx = build_title_index(data)
 256     dfcount = {src: Counter() for src in data}
 257     for src, df in data.items():
 258         for s in df["ttoks"]:
 259             for t in s:
 260                 dfcount[src][t] += 1
 261     rare = {src: {t for t, n in dfcount[src].items() if n <= 8} for src in data}
 262     for a, b in PAIRS:
 263         bdf = data[b]
 264         for bi, btoks in zip(bdf["record_id"], bdf["ttoks"]):
 265             pool = set()
 266             for t in btoks & rare[a]:
 267                 pool |= title_idx[a][t]
 268             for i in pool:
 269                 cands[(a, b)].add((i, bi))
 270 
 271     # (c) embedding nearest neighbours
 272     for p, s in emb_candidates(data).items():
 273         cands[p] |= s
 274     fill_emb_cos(data, cands)
 275 
 276     rows = []
 277     for (a, b), pairs in cands.items():
 278         adf = data[a].set_index("record_id")
 279         bdf = data[b].set_index("record_id")
 280         for ai, bi in pairs:
 281             ra, rb = adf.loc[ai], bdf.loc[bi]
 282             f = features(data, a, b, ai, bi, ra, rb)
 283             rows.append({
 284                 "id1": ai, "id2": bi, "source_a": a, "source_b": b,
 285                 **f, "score": round(heuristic_score(f), 4),
 286             })
 287     out = pd.DataFrame(rows)
 288     tmp = WS / "work" / "pair_features.csv.tmp"
 289     out.to_csv(tmp, index=False)
 290     tmp.rename(WS / "work" / "pair_features.csv")
 291     print("candidates:", len(out), out.groupby(["source_a", "source_b"]).size().to_dict())
 292 
 293     # scored_pairs.csv: all scored candidates with heuristic decision
 294     dec = (out["score"] >= 0.55).astype(int)
 295     outp = pd.DataFrame({
 296         "id1": out["id1"], "id2": out["id2"],
 297         "score": out["score"], "decision": dec,
 298     }).sort_values(["id1", "id2"])
 299     tmp = SUB / "matching" / "scored_pairs.csv.tmp"
 300     tmp.parent.mkdir(exist_ok=True)
 301     outp.to_csv(tmp, index=False)
 302     tmp.rename(SUB / "matching" / "scored_pairs.csv")
 303 
 304     # candidates.csv (ordered pairs, deduplicated across directions)
 305     seen = set()
 306     lines = ["id1,id2"]
 307     for ai, bi in zip(out["id1"], out["id2"]):
 308         key = frozenset((ai, bi))
 309         if key in seen:
 310             continue
 311         seen.add(key)
 312         lines.append(f"{ai},{bi}")
 313     tmp = SUB / "blocking" / "candidates.csv.tmp"
 314     tmp.parent.mkdir(exist_ok=True)
 315     tmp.write_text("id1,id2\n" + "\n".join(sorted(lines[1:])) + "\n")
 316     tmp.rename(SUB / "blocking" / "candidates.csv")
 317     print("unique candidate pairs:", len(seen))
 318 
 319 
 320 if __name__ == "__main__":
 321     main()
<<<END FILE work/block_match.py>>>
<<<FILE work/fuse.py (200 lines)>>>
   1 #!/usr/bin/env python3
   2 """Stage 5-6: one-to-one matching per source pair, clustering, fusion.
   3 
   4 Accepted edges = correspondences.csv (after greedy one-to-one per source
   5 pair and cluster-level conflict resolution). Fused values resolved with
   6 deterministic rules and provenance.
   7 """
   8 import json
   9 import statistics
  10 import sys
  11 from collections import Counter, defaultdict
  12 from pathlib import Path
  13 
  14 import pandas as pd
  15 
  16 WS = Path(__file__).resolve().parent.parent
  17 SUB = WS / "submission"
  18 THRESH = 0.55
  19 SRC_PRIORITY = {"musicbrainz": 0, "discogs": 1, "lastfm": 2}
  20 
  21 
  22 def source_of(rid):
  23     for s in ("discogs", "lastfm", "musicbrainz"):
  24         if rid.startswith(s[:5]) and s[:5] in rid.lower():
  25             pass
  26     if rid.startswith("discogs"):
  27         return "discogs"
  28     if rid.startswith("lastFM"):
  29         return "lastfm"
  30     if rid.startswith("mbrainz"):
  31         return "musicbrainz"
  32     raise ValueError(rid)
  33 
  34 
  35 def main(thresh=THRESH):
  36     pairs = pd.read_csv(SUB / "matching" / "scored_pairs.csv", dtype=str)
  37     pairs["score"] = pairs["score"].astype(float)
  38     pairs = pairs[pairs["decision"] == "1"].copy()
  39     pairs = pairs.sort_values(["score", "id1", "id2"],
  40                               ascending=[False, True, True])
  41 
  42     # greedy one-to-one within each source pair
  43     used = defaultdict(set)
  44     edges = []
  45     for _, r in pairs.iterrows():
  46         a, b = source_of(r["id1"]), source_of(r["id2"])
  47         if a == b:
  48             continue
  49         if r["id1"] in used[(a, b)] or r["id2"] in used[(a, b)]:
  50             continue
  51         used[(a, b)].add(r["id1"])
  52         used[(a, b)].add(r["id2"])
  53         edges.append((r["id1"], r["id2"], r["score"]))
  54 
  55     # greedy agglomerative clustering with at-most-one-record-per-source
  56     root = {}
  57     members = {}  # root -> {source: record_id}
  58 
  59     def find(x):
  60         root.setdefault(x, x)
  61         while root[x] != x:
  62             root[x] = root[root[x]]
  63             x = root[x]
  64         return x
  65 
  66     accepted = []
  67     for a, b, s in edges:
  68         for r, src in ((a, source_of(a)), (b, source_of(b))):
  69             root.setdefault(r, r)
  70             members.setdefault(r, {})[src] = r
  71         ra, rb = find(a), find(b)
  72         if ra == rb:
  73             accepted.append((a, b, s))
  74             continue
  75         ma = members[ra]
  76         mb = members[rb]
  77         if ma.get("discogs") and mb.get("discogs"):
  78             continue
  79         if ma.get("lastfm") and mb.get("lastfm"):
  80             continue
  81         if ma.get("musicbrainz") and mb.get("musicbrainz"):
  82             continue
  83         # merge rb into ra
  84         ma.update(mb)
  85         root[rb] = ra
  86         del members[rb]
  87         accepted.append((a, b, s))
  88 
  89     # cluster assignment
  90     clusters = defaultdict(list)
  91     for k in list(root):
  92         clusters[find(k)].append(k)
  93 
  94     # write correspondences
  95     corr = pd.DataFrame(accepted, columns=["id1", "id2", "score"]).sort_values(["id1", "id2"])
  96     tmp = SUB / "correspondences.csv.tmp"
  97     corr.to_csv(tmp, index=False)
  98     tmp.rename(SUB / "correspondences.csv")
  99     print("correspondences:", len(corr))
 100 
 101     # singletons for every unmatched record
 102     norm = {}
 103     for src in ["discogs", "lastfm", "musicbrainz"]:
 104         df = pd.read_csv(SUB / "normalization" / f"{src}.csv", dtype=str).fillna("")
 105         norm[src] = df.set_index("record_id")
 106 
 107     cid_map = {}
 108     n = 0
 109     for root, mem in sorted(clusters.items(), key=lambda kv: min(kv[1])):
 110         n += 1
 111         cid = f"e_{n:06d}"
 112         for k in mem:
 113             cid_map[k] = cid
 114     all_ids = set()
 115     for src in norm:
 116         all_ids |= set(norm[src].index)
 117     memb_rows = []
 118     for rid in sorted(all_ids):
 119         cid = cid_map.get(rid)
 120         if cid is None:
 121             n += 1
 122             cid = f"e_{n:06d}"
 123             cid_map[rid] = cid
 124         src = source_of(rid)
 125         memb_rows.append({"record_id": rid, "source": src, "cluster_id": cid})
 126     memb = pd.DataFrame(memb_rows)
 127     tmp = SUB / "membership.csv.tmp"
 128     memb.to_csv(tmp, index=False)
 129     tmp.rename(SUB / "membership.csv")
 130     print("entities:", memb.cluster_id.nunique())
 131 
 132     fuse_clusters(cid_map, norm)
 133 
 134 
 135 def fuse_clusters(cid_map, norm):
 136     attrs = ["name", "artist", "release-date", "release-country", "label",
 137              "genre", "tracks", "duration"]
 138     clusters = defaultdict(list)
 139     for rid, cid in cid_map.items():
 140         src = source_of(rid)
 141         clusters[cid].append((src, rid))
 142 
 143     fused_rows = []
 144     prov_rows = []
 145     for cid in sorted(clusters):
 146         mem = clusters[cid]
 147         recs = [(s, rid, norm[s].loc[rid]) for s, rid in mem]
 148 
 149         def pick(attr, prefer="longest"):
 150             vals = [(s, rid, r[attr]) for s, rid, r in recs if r[attr]]
 151             if not vals:
 152                 return "", []
 153             if prefer == "longest":
 154                 vals.sort(key=lambda x: (-len(x[2]), SRC_PRIORITY.get(x[0], 9)))
 155             elif prefer == "priority":
 156                 vals.sort(key=lambda x: (SRC_PRIORITY.get(x[0], 9),))
 157             elif prefer == "mode":
 158                 c = Counter(v for _, _, v in vals)
 159                 best = max(c.values())
 160                 vals = [v for v in vals if c[v[2]] == best]
 161                 vals.sort(key=lambda x: (SRC_PRIORITY.get(x[0], 9),))
 162             return vals[0][2], [(v[1]) for v in vals]
 163 
 164         row = {"_id": cid}
 165         for attr in attrs:
 166             if attr == "release-date":
 167                 v, ids = pick(attr, "priority")
 168             elif attr in ("label", "genre"):
 169                 v, ids = pick(attr, "mode")
 170             elif attr == "duration":
 171                 vals = [int(r["duration"]) for _, _, r in recs if r["duration"]]
 172                 if not vals:
 173                     v, ids = "", []
 174                 else:
 175                     v, ids = str(int(round(statistics.median(vals)))), [rid for s, rid, r in recs if r["duration"]]
 176             elif attr == "tracks":
 177                 v, ids = pick(attr, "longest")
 178             else:
 179                 v, ids = pick(attr, "priority")
 180             row[attr] = v
 181             if ids:
 182                 prov_rows.append({"_id": cid, "attribute": attr,
 183                                   "record_ids": "|".join(ids)})
 184         fused_rows.append(row)
 185 
 186     fused = pd.DataFrame(fused_rows).sort_values("_id")
 187     tmp = SUB / "fused.csv.tmp"
 188     fused.to_csv(tmp, index=False)
 189     tmp.rename(SUB / "fused.csv")
 190 
 191     prov = pd.DataFrame(prov_rows).sort_values(["_id", "attribute"])
 192     tmp = SUB / "fusion" / "provenance.csv.tmp"
 193     tmp.parent.mkdir(exist_ok=True)
 194     prov.to_csv(tmp, index=False)
 195     tmp.rename(SUB / "fusion" / "provenance.csv")
 196     print("fused rows:", len(fused))
 197 
 198 
 199 if __name__ == "__main__":
 200     main(float(sys.argv[1]) if len(sys.argv) > 1 else THRESH)
<<<END FILE work/fuse.py>>>
<<<FILE work/normalize.py (233 lines)>>>
   1 #!/usr/bin/env python3
   2 """Stage 1-2: schema mapping + normalization into target schema format."""
   3 import ast
   4 import json
   5 import re
   6 import sys
   7 from pathlib import Path
   8 
   9 import pandas as pd
  10 
  11 WS = Path(__file__).resolve().parent.parent
  12 DATA = WS / "task" / "input" / "data"
  13 SUB = WS / "submission"
  14 TAX = WS / "task" / "input" / "schemamatching" / "Music_Genres_Taxonomy.csv"
  15 
  16 ATTRS = ["name", "artist", "release-date", "release-country", "label",
  17          "genre", "tracks", "duration"]
  18 
  19 # --- genre mapping: discogs category token -> taxonomy top-level Genre Name
  20 GENRE_MAP = {
  21     "rock": "Rock",
  22     "pop": "Pop",
  23     "electronic": "Electronic / Dance",
  24     "hip hop": "Hip Hop / Rap",
  25     "funk / soul": "R&B / Soul",
  26     "jazz": "Jazz",
  27     "blues": "Blues",
  28     "classical": "Classical",
  29     "reggae": "Reggae / Dub",
  30     "folk, world, & country": "Folk",
  31     "latin": "World Music",
  32     "stage & screen": "Soundtrack / Score",
  33     "gospel / christian": "Gospel / Christian",
  34     "world music": "World Music",
  35     "country": "Country",
  36     "folk": "Folk",
  37     "soundtrack / score": "Soundtrack / Score",
  38     "r&b / soul": "R&B / Soul",
  39     "hip hop / rap": "Hip Hop / Rap",
  40     "electronic / dance": "Electronic / Dance",
  41     "experimental / avant-garde": "Experimental / Avant-Garde",
  42     "reggae / dub": "Reggae / Dub",
  43 }
  44 
  45 # --- country mapping: discogs value -> canonical country name (mbrainz style)
  46 COUNTRY_MAP = {
  47     "uk": "United Kingdom of Great Britain and Northern Ireland",
  48     "usa": "United States of America",
  49     "united states of america": "United States of America",
  50     "united states": "United States of America",
  51     "russia": "Russian Federation",
  52     "russian federation": "Russian Federation",
  53     "south korea": "Korea, Republic of",
  54     "korea, republic of": "Korea, Republic of",
  55     "bolivia": "Bolivia, Plurinational State of",
  56     "bosnia & herzegovina": "Bosnia and Herzegovina",
  57     "bosnia and herzegovina": "Bosnia and Herzegovina",
  58     "german democratic republic (gdr)": "Germany",
  59     "moldova, republic of": "Moldova",
  60     "czech republic": "Czech Republic",
  61     "europe": "Europe",
  62     "north america (inc mexico)": "North America",
  63     "ussr": "USSR",
  64 }
  65 
  66 
  67 def norm_country(v):
  68     if not isinstance(v, str) or not v.strip():
  69         return ""
  70     key = v.strip()
  71     return COUNTRY_MAP.get(key.lower(), key)
  72 
  73 
  74 def norm_genre(v):
  75     """First mapped top-level taxonomy genre from a (possibly |-separated) value."""
  76     if not isinstance(v, str) or not v.strip():
  77         return ""
  78     for part in [p.strip() for p in v.split("|")]:
  79         g = GENRE_MAP.get(part.lower().strip())
  80         if g:
  81             return g
  82     return ""
  83 
  84 
  85 def parse_tracks(s):
  86     if not isinstance(s, str) or not s.strip():
  87         return []
  88     try:
  89         v = ast.literal_eval(s)
  90         if isinstance(v, list):
  91             return [str(x).strip() for x in v if str(x).strip()]
  92     except Exception:
  93         pass
  94     return []
  95 
  96 
  97 def norm_date(v):
  98     """Return a full YYYY-MM-DD date or empty."""
  99     if not isinstance(v, str):
 100         return ""
 101     v = v.strip()
 102     if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
 103         return v
 104     return ""
 105 
 106 
 107 def norm_duration(v):
 108     if v is None or (isinstance(v, float) and pd.isna(v)):
 109         return ""
 110     try:
 111         d = float(v)
 112     except (TypeError, ValueError):
 113         return ""
 114     if d <= 0:  # zero_as_missing consistency rule
 115         return ""
 116     return str(int(round(d)))
 117 
 118 
 119 def clean_title(t, artist=""):
 120     """Strip a leading 'Artist - ' prefix (lastfm style)."""
 121     if not isinstance(t, str):
 122         return ""
 123     t = t.strip()
 124     if artist and isinstance(artist, str) and artist.strip():
 125         a = artist.strip().lower()
 126         low = t.lower()
 127         # tolerate 'Artist -  Title' with double spaces
 128         if low.startswith(a) and re.match(re.escape(a) + r"\s*-\s+", low):
 129             t = re.sub(re.escape(a) + r"\s*-\s+", "", t, count=1, flags=re.I).strip()
 130     return t
 131 
 132 
 133 def fmt_int(v):
 134     return "" if v == "" else v
 135 
 136 
 137 def main():
 138     SUB.mkdir(exist_ok=True)
 139     norm_dir = SUB / "normalization"
 140     norm_dir.mkdir(exist_ok=True)
 141 
 142     d = pd.read_csv(DATA / "discogs.csv", dtype=str)
 143     l = pd.read_csv(DATA / "lastfm.csv", dtype=str)
 144     m = pd.read_csv(DATA / "musicbrainz.csv", dtype=str)
 145 
 146     # discogs
 147     dnorm = pd.DataFrame({
 148         "record_id": d["rec_uid"],
 149         "name": d["title_str"].map(clean_title),
 150         "artist": d["performer"].fillna(""),
 151         "release-date": d["pub_dt"].map(norm_date),
 152         "release-country": d["origin_loc"].map(norm_country),
 153         "label": d["imprint"].fillna(""),
 154         "genre": d["category"].map(norm_genre),
 155         "tracks": d["tracks_track-name"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False)),
 156         "duration": d["duration"].map(norm_duration),
 157         "year": d["pub_dt"].fillna("").str.strip(),
 158     })
 159     # lastfm
 160     lnorm = pd.DataFrame({
 161         "record_id": l["item_code"],
 162         "name": [clean_title(t, a) for t, a in zip(l["album_title"], l["band"])],
 163         "artist": l["band"].fillna(""),
 164         "release-date": "",
 165         "release-country": "",
 166         "label": "",
 167         "genre": "",
 168         "tracks": l["tracks_track-name"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False)),
 169         "duration": l["album_length"].map(norm_duration),
 170         "year": "",
 171     })
 172     # musicbrainz
 173     def clean_mb_title(t):
 174         # drop MusicBrainz disambiguation suffixes, not part of the title
 175         if isinstance(t, str):
 176             t = re.sub(r"\s*\((album|single|EP|compilation|live|remix)\)\s*$", "", t, flags=re.I)
 177         return t or ""
 178 
 179     mnorm = pd.DataFrame({
 180         "record_id": m["Attribute_1"],
 181         "name": m["Attribute_2"].map(clean_mb_title),
 182         "artist": m["Attribute_3"].fillna(""),
 183         "release-date": m["Attribute_4"].map(norm_date),
 184         "release-country": m["Attribute_5"].map(norm_country),
 185         "label": "",
 186         "genre": "",
 187         "tracks": m["Attribute_9"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False)),
 188         "duration": m["Attribute_6"].map(norm_duration),
 189         "year": m["Attribute_4"].fillna("").str.strip(),
 190     })
 191 
 192     for name, df in [("discogs", dnorm), ("lastfm", lnorm), ("musicbrainz", mnorm)]:
 193         out_cols = ["record_id"] + ATTRS
 194         tmp = norm_dir / f"{name}.csv.tmp"
 195         df[out_cols].to_csv(tmp, index=False)
 196         tmp.rename(norm_dir / f"{name}.csv")
 197         # raw (possibly year-only) dates kept in work/ for blocking features
 198         ytmp = WS / "work" / f"years_{name}.csv.tmp"
 199         df[["record_id", "year"]].to_csv(ytmp, index=False)
 200         ytmp.rename(WS / "work" / f"years_{name}.csv")
 201         print(name, len(df), "normalized")
 202 
 203     # schema mapping
 204     rows = [
 205         ("discogs", "title_str", "music", "name", 1.0),
 206         ("discogs", "performer", "music", "artist", 1.0),
 207         ("discogs", "pub_dt", "music", "release-date", 1.0),
 208         ("discogs", "origin_loc", "music", "release-country", 1.0),
 209         ("discogs", "imprint", "music", "label", 1.0),
 210         ("discogs", "category", "music", "genre", 0.9),
 211         ("discogs", "tracks_track-name", "music", "tracks", 1.0),
 212         ("discogs", "duration", "music", "duration", 1.0),
 213         ("lastfm", "album_title", "music", "name", 1.0),
 214         ("lastfm", "band", "music", "artist", 1.0),
 215         ("lastfm", "album_length", "music", "duration", 1.0),
 216         ("lastfm", "tracks_track-name", "music", "tracks", 1.0),
 217         ("musicbrainz", "Attribute_2", "music", "name", 1.0),
 218         ("musicbrainz", "Attribute_3", "music", "artist", 1.0),
 219         ("musicbrainz", "Attribute_4", "music", "release-date", 1.0),
 220         ("musicbrainz", "Attribute_5", "music", "release-country", 1.0),
 221         ("musicbrainz", "Attribute_6", "music", "duration", 1.0),
 222         ("musicbrainz", "Attribute_9", "music", "tracks", 1.0),
 223     ]
 224     with open(SUB / "sm_mapping.csv", "w", newline="") as f:
 225         f.write("source_dataset,source_column,target_dataset,target_column,score\n")
 226         w = __import__("csv").writer(f)
 227         for r in rows:
 228             w.writerow(r)
 229     print("sm_mapping written")
 230 
 231 
 232 if __name__ == "__main__":
 233     main()
<<<END FILE work/normalize.py>>>
<<<FILE work/train_match.py (145 lines)>>>
   1 #!/usr/bin/env python3
   2 """Stage 4b: train a pair classifier on ADL labels, score all candidates.
   3 
   4 Trains a random forest on pair features with a source-pair indicator,
   5 picks the decision threshold on the held-out validation split, and writes
   6 work/pair_scores_final.csv + submission/matching/scored_pairs.csv.
   7 The fitted model is cached to work/model.joblib; rebuild.sh reloads it
   8 (no training at rebuild time).
   9 """
  10 import json
  11 import sys
  12 from pathlib import Path
  13 
  14 import numpy as np
  15 import pandas as pd
  16 
  17 WS = Path(__file__).resolve().parent.parent
  18 SUB = WS / "submission"
  19 RUNS = WS / "work" / "adl" / "runs"
  20 
  21 PAIR_ORDER = [("discogs", "lastfm"), ("discogs", "musicbrainz"),
  22               ("lastfm", "musicbrainz")]
  23 
  24 
  25 def pair_of(a, b):
  26     sa = "discogs" if "discogs" in a.lower() else \
  27          "lastfm" if "lastfm" in a.lower() else "musicbrainz"
  28     sb = "discogs" if "discogs" in b.lower() else \
  29          "lastfm" if "lastfm" in b.lower() else "musicbrainz"
  30     for x, y in PAIR_ORDER:
  31         if {sa, sb} == {x, y}:
  32             return x, y
  33     raise ValueError((a, b))
  34 
  35 
  36 def load_labels():
  37     frames = []
  38     for d in sorted(RUNS.iterdir()):
  39         lab = d / "labels_final.csv"
  40         if lab.exists():
  41             df = pd.read_csv(lab, dtype=str)
  42             df = df[["id1", "id2", "label"]]
  43             df["label"] = df["label"].str.upper().isin(("TRUE", "1", "1.0")).astype(int)
  44             frames.append(df)
  45     return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(
  46         columns=["id1", "id2", "label"])
  47 
  48 
  49 def issue_veto(df):
  50     """Hard veto from issue-level evidence (measured on ADL labels):
  51     a different release year, a different full release date, or a different
  52     release country makes two records different issues of the same title
  53     (<4% of labeled positives among such pairs)."""
  54     v = ((df["country_match"] == 0)
  55          | (df["date_mismatch"] == 1)
  56          | (df["year_diff"] >= 1))
  57     return v.fillna(False).astype(bool)
  58 
  59 
  60 def main():
  61     from sklearn.ensemble import RandomForestClassifier
  62 
  63     feats_df = pd.read_csv(WS / "work" / "pair_features.csv", dtype=str)
  64     num_cols = [c for c in feats_df.columns
  65                 if c not in ("id1", "id2", "source_a", "source_b", "score")]
  66     feats_df[num_cols] = feats_df[num_cols].apply(pd.to_numeric, errors="coerce")
  67     # source-pair indicator
  68     pk = feats_df["source_a"] + "#" + feats_df["source_b"]
  69     pair_dummies = pd.get_dummies(pk, prefix="pair")
  70 
  71     labels = load_labels()
  72     model_path = WS / "work" / "model.joblib"
  73     if len(labels):
  74         # canonical pair key so label direction need not match features
  75         labels["pkey"] = labels.apply(lambda r: "||".join(sorted([r.id1, r.id2])), axis=1)
  76         labels = labels.drop_duplicates("pkey")
  77     if len(labels) == 0:
  78         print("no labels yet; heuristic only", file=sys.stderr)
  79         feats_df["decision"] = (feats_df["score"] >= 0.55).astype(int)
  80         feats_df.loc[issue_veto(feats_df), "decision"] = 0
  81         out = feats_df[["id1", "id2", "score", "decision"]]
  82     elif model_path.exists():
  83         import joblib
  84         rf, cols = joblib.load(model_path)
  85         X = pd.concat([feats_df[num_cols], pair_dummies], axis=1).reindex(columns=cols, fill_value=0)
  86         proba = rf.predict_proba(X)[:, 1]
  87         feats_df["score"] = proba
  88         thr = json.loads((WS / "work" / "threshold.json").read_text())["threshold"]
  89         feats_df["decision"] = (proba >= thr).astype(int)
  90         feats_df.loc[issue_veto(feats_df), "decision"] = 0
  91         out = feats_df[["id1", "id2", "score", "decision"]]
  92     else:
  93         feats_df["pkey"] = feats_df.apply(lambda r: "||".join(sorted([r.id1, r.id2])), axis=1)
  94         m = labels[["pkey", "label"]].merge(feats_df, on=["pkey"], how="inner")
  95         X = pd.concat([m[num_cols], pd.get_dummies(m["source_a"] + "#" + m["source_b"], prefix="pair")], axis=1)
  96         y = m["label"].astype(int)
  97         # deterministic 60/40 split by pair-key hash (same rule as eval_self)
  98         import hashlib
  99         key = m.apply(lambda r: "||".join(sorted([r.id1, r.id2])), axis=1)
 100         rank = key.map(lambda k: hashlib.sha256(k.encode()).hexdigest())
 101         is_val = rank.rank(pct=True) <= 0.4
 102         rf = RandomForestClassifier(n_estimators=400, min_samples_leaf=3,
 103                                     random_state=0, class_weight="balanced")
 104         rf.fit(X[~is_val], y[~is_val])
 105         proba = rf.predict_proba(X[is_val])[:, 1]
 106         yv = y[is_val]
 107         best, best_thr = -1, 0.5
 108         curve = []
 109         for t in np.arange(0.05, 0.96, 0.05):
 110             p = (proba >= t)
 111             tp = (p & (yv == 1)).sum()
 112             prec = tp / max(p.sum(), 1)
 113             rec = tp / max((yv == 1).sum(), 1)
 114             f1 = 2 * prec * rec / max(prec + rec, 1e-9)
 115             curve.append((t, f1))
 116             if f1 > best:
 117                 best = f1
 118         # lowest threshold within the 0.02 F1 tie band (hard-negative val
 119         # precision is pessimistic; the cheap side of a tie is recall)
 120         best_thr = next(t for t, f1 in curve if f1 >= best - 0.02)
 121         print(f"train n={len(m)} val n={is_val.sum()} best F1={best:.3f} thr={best_thr:.2f}")
 122         import joblib
 123         cols = list(X.columns)
 124         joblib.dump((rf, cols), model_path)
 125         (WS / "work" / "threshold.json").write_text(json.dumps({"threshold": float(best_thr)}))
 126         # score all candidates
 127         Xall = pd.concat([feats_df[num_cols], pair_dummies], axis=1).reindex(columns=cols, fill_value=0)
 128         proba_all = rf.predict_proba(Xall)[:, 1]
 129         feats_df["score"] = proba_all
 130         feats_df["decision"] = (proba_all >= best_thr).astype(int)
 131         feats_df.loc[issue_veto(feats_df), "decision"] = 0
 132         out = feats_df[["id1", "id2", "score", "decision"]]
 133 
 134     out = out.sort_values(["id1", "id2"])
 135     tmp = WS / "work" / "pair_scores_final.csv.tmp"
 136     out.to_csv(tmp, index=False)
 137     tmp.rename(WS / "work" / "pair_scores_final.csv")
 138     tmp = SUB / "matching" / "scored_pairs.csv.tmp"
 139     out.to_csv(tmp, index=False)
 140     tmp.rename(SUB / "matching" / "scored_pairs.csv")
 141     print("scored pairs:", len(out), "matches:", int(out.decision.sum()))
 142 
 143 
 144 if __name__ == "__main__":
 145     main()
<<<END FILE work/train_match.py>>>
<<<FILE submission/report.md (105 lines)>>>
   1 # Music release integration — method report
   2 
   3 ## Task
   4 Integrate `discogs` (22,627 rows), `lastfm` (9,865), `musicbrainz` (4,763)
   5 into the Music Release target schema. One entity = one specific issue of a
   6 release; cross-source duplicates of the same title/artist may still be
   7 different entities (different tracklists/dates).
   8 
   9 ## Schema matching (sm_mapping.csv)
  10 Direct column-level correspondence by metadata descriptions and value
  11 inspection. `lastfm.album_title` often embeds "Artist - Title"; `band`
  12 maps to `artist`. All source columns that hold a target attribute are
  13 mapped (18 rows). `discogs.category` → `genre` with score 0.9 because it
  14 holds Discogs-style categories, not the taxonomy's top-level genre names.
  15 
  16 ## Normalization (normalization/<source>.csv)
  17 - `tracks`: parse the stringified Python list; kept as JSON list.
  18 - `duration`: integer seconds; 0 and missing → empty (schema's
  19   `zero_as_missing` rule).
  20 - `release-date`: only full `YYYY-MM-DD` dates are emitted (a bare year is
  21   not a date under the target format); discogs year-only values are kept
  22   in `work/years_*.csv` and used only as a matching feature (year_diff).
  23 - `release-country`: mapped to canonical country names (UK → United Kingdom
  24   of Great Britain and Northern Ireland, Russia → Russian Federation,
  25   etc.), matching musicbrainz's ISO style. Market labels (Europe, UK & US)
  26   are kept verbatim.
  27 - `genre`: discogs category tokens mapped onto the taxonomy's top-level
  28   `Genre Name` values (Electronic → Electronic / Dance, Funk / Soul →
  29   R&B / Soul, ...); first mapped token of `|`-separated categories wins.
  30 - `name` (lastfm): strip a leading `Artist - ` prefix when it matches `band`.
  31 
  32 ## Blocking (blocking/candidates.csv)
  33 Cross-source only (three source pairs). Union of three generators:
  34 1. shared normalized track names (≥2 shared, or 1 when the record has <4
  35    tracks) — "Untitled"-style track names are excluded from signatures;
  36 2. rare title-token sharing (tokens with ≤8 records per source);
  37 3. embedding nearest neighbours (k=10 cosine, text-embedding-3-small
  38    row-aligned embeddings of each source).
  39 Result: 242,611 candidate pairs. Coverage check: all 300 labeled positives
  40 of the lastfm×musicbrainz labeling run are contained in the candidate set
  41 (optimistic — labels came from embedding-based candidate generation too).
  42 
  43 ## Matching (matching/scored_pairs.csv, correspondences.csv)
  44 Features per pair: title/artist token Jaccard + containment, exact-match
  45 indicators, artist-initials compatibility ("Camille J." vs "Jones,
  46 Camille"), track-set Jaccard/containments, common-track count, duration
  47 absolute/relative difference (capped), year difference, full-date
  48 difference, country compatibility, embedding cosine, source-pair one-hots.
  49 
  50 Labels: LLM committee labeling (harness ADL service) for all three source
  51 pairs, ~1500 pairs and ~300 positives each (4,173 labeled pairs total
  52 after dedup). Random forest (400 trees, min_samples_leaf=3,
  53 class_weight=balanced), deterministic hash-based 60/40 train/val split.
  54 Threshold: lowest cutoff within 0.02 F1 of the validation optimum
  55 (precision on committee-selected hard negatives is a lower bound, so the
  56 recall-friendly side of a tie is preferred). Final threshold 0.45.
  57 
  58 Key insight from the labels: the entity definition makes a different
  59 release year, a different full release date, or a different release
  60 country evidence of a *different issue* even when title, artist and
  61 tracklist are identical (only 2-4% of labeled positives show such a
  62 mismatch, and 0% for year_diff ≥ 2). A hard veto on those three
  63 conditions is applied to the model decision. With this, the pairs
  64 discogs_47917/mbrainz_9882 ("Oh Please! / Brothers", 2010-03-25 vs
  65 2010-01-14) and the Beatles "Yellow Submarine / Eleanor Rigby" (NZ vs US
  66 pressing) are correctly rejected.
  67 
  68 Measured on the eval_self lastfm×mbrainz validation split (hard
  69 AL-selected negatives): shipped F1 = 0.725 (R = 0.800) vs sweep best
  70 F1 = 0.738 at threshold 0.6074 — the 0.013 F1 given up buys +0.108
  71 recall, deliberate per the tie-band rule. Note validation recall is
  72 optimistic (labeler shares my embedding blocker) and validation precision
  73 is pessimistic (hard negatives).
  74 
  75 Acceptance: model threshold + veto on scored pairs (before any
  76 clustering), then greedy agglomeration by descending score with a
  77 one-record-per-source constraint per cluster (each source lists each
  78 issue at most once).
  79 
  80 ## Fusion (fused.csv, membership.csv, fusion/provenance.csv)
  81 Deterministic per-cluster rules:
  82 - `name`, `artist`: musicbrainz > discogs > lastfm (source priority);
  83 - `release-date`: source priority (musicbrainz has full dates; lastfm none);
  84 - `release-country`: musicbrainz > discogs;
  85 - `label`, `genre`: majority vote (discogs-only sources);
  86 - `tracks`: the member with the longest tracklist (avoids union noise);
  87 - `duration`: median of available member values.
  88 Singleton clusters are kept for unmatched records (~31.8k entities in
  89 this revision, of which ~4.4k are multi-record clusters).
  90 
  91 ## Self-measurement and known weaknesses
  92 - Blocking pair completeness is not measurable from my own labels (they
  93   share the embedding blocker); measured recall on labeled positives = 1.0
  94   for all three pairs after adding embedding NN blocking, optimistic.
  95 - lastfm×mbrainz is the hardest pair (no date/country evidence, partial
  96   tracklists and unreliable album durations); shipped val F1 0.725 means
  97   some wrong merges remain at the chosen operating point.
  98 - Genre exists only in discogs; clusters without a discogs member have no
  99   genre (taxonomy is treated as exhaustive so no invention). Discogs
 100   categories with no clear taxonomy parent (Children's, Brass & Military,
 101   Non-Music) are left empty rather than guessed.
 102 - The issue-veto is a hard rule measured at 2-4% false-rejection risk on
 103   labeled pairs; rare same-issue pairs with mislisted years/countries are
 104   lost by design in exchange for removing a systematic different-issue
 105   false-match family.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (19 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,title_str,music,name,1.0
   3 discogs,performer,music,artist,1.0
   4 discogs,pub_dt,music,release-date,1.0
   5 discogs,origin_loc,music,release-country,1.0
   6 discogs,imprint,music,label,1.0
   7 discogs,category,music,genre,0.9
   8 discogs,tracks_track-name,music,tracks,1.0
   9 discogs,duration,music,duration,1.0
  10 lastfm,album_title,music,name,1.0
  11 lastfm,band,music,artist,1.0
  12 lastfm,album_length,music,duration,1.0
  13 lastfm,tracks_track-name,music,tracks,1.0
  14 musicbrainz,Attribute_2,music,name,1.0
  15 musicbrainz,Attribute_3,music,artist,1.0
  16 musicbrainz,Attribute_4,music,release-date,1.0
  17 musicbrainz,Attribute_5,music,release-country,1.0
  18 musicbrainz,Attribute_6,music,duration,1.0
  19 musicbrainz,Attribute_9,music,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.9762,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.0238
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/0951d01b9135.json (27 lines)>>>
   1 {
   2  "id": "0951d01b9135",
   3  "left_csv": "work/lastfm.csv",
   4  "right_csv": "work/mbrainz.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "mbrainz.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "duration": "album_length",
  13   "tracks": "tracks_track-name"
  14  },
  15  "right_schema_map": {
  16   "id": "Attribute_1",
  17   "title": "Attribute_2",
  18   "artist": "Attribute_3",
  19   "date": "Attribute_4",
  20   "country": "Attribute_5",
  21   "duration": "Attribute_6",
  22   "tracks": "Attribute_9"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 300,
  26  "run_name": "lastfm-mbrainz"
  27 }
<<<END FILE work/adl/requests/0951d01b9135.json>>>
<<<FILE work/adl/requests/548387000d3a.json (31 lines)>>>
   1 {
   2  "id": "548387000d3a",
   3  "left_csv": "work/discogs.csv",
   4  "right_csv": "work/mbrainz.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "discogs.npy",
   7  "right_emb": "mbrainz.npy",
   8  "left_schema_map": {
   9   "id": "rec_uid",
  10   "title": "title_str",
  11   "artist": "performer",
  12   "date": "pub_dt",
  13   "country": "origin_loc",
  14   "duration": "duration",
  15   "imprint": "imprint",
  16   "genre": "category",
  17   "tracks": "tracks_track-name"
  18  },
  19  "right_schema_map": {
  20   "id": "Attribute_1",
  21   "title": "Attribute_2",
  22   "artist": "Attribute_3",
  23   "date": "Attribute_4",
  24   "country": "Attribute_5",
  25   "duration": "Attribute_6",
  26   "tracks": "Attribute_9"
  27  },
  28  "target_size": 1500,
  29  "target_positives": 300,
  30  "run_name": "discogs-mbrainz2"
  31 }
<<<END FILE work/adl/requests/548387000d3a.json>>>
<<<FILE work/adl/requests/88fe789c77db.json (31 lines)>>>
   1 {
   2  "id": "88fe789c77db",
   3  "left_csv": "work/discogs.csv",
   4  "right_csv": "work/mbrainz.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "discogs.npy",
   7  "right_emb": "mbrainz.npy",
   8  "left_schema_map": {
   9   "id": "rec_uid",
  10   "title": "title_str",
  11   "artist": "performer",
  12   "date": "pub_dt",
  13   "country": "origin_loc",
  14   "duration": "duration",
  15   "label": "imprint",
  16   "genre": "category",
  17   "tracks": "tracks_track-name"
  18  },
  19  "right_schema_map": {
  20   "id": "Attribute_1",
  21   "title": "Attribute_2",
  22   "artist": "Attribute_3",
  23   "date": "Attribute_4",
  24   "country": "Attribute_5",
  25   "duration": "Attribute_6",
  26   "tracks": "Attribute_9"
  27  },
  28  "target_size": 1500,
  29  "target_positives": 300,
  30  "run_name": "discogs-mbrainz"
  31 }
<<<END FILE work/adl/requests/88fe789c77db.json>>>
<<<FILE work/adl/requests/a774157bb649.json (29 lines)>>>
   1 {
   2  "id": "a774157bb649",
   3  "left_csv": "work/discogs.csv",
   4  "right_csv": "work/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "discogs.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "rec_uid",
  10   "title": "title_str",
  11   "artist": "performer",
  12   "date": "pub_dt",
  13   "country": "origin_loc",
  14   "duration": "duration",
  15   "label": "imprint",
  16   "genre": "category",
  17   "tracks": "tracks_track-name"
  18  },
  19  "right_schema_map": {
  20   "id": "item_code",
  21   "title": "album_title",
  22   "artist": "band",
  23   "duration": "album_length",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 300,
  28  "run_name": "discogs-lastfm"
  29 }
<<<END FILE work/adl/requests/a774157bb649.json>>>
<<<FILE work/adl/requests/b91ed3869355.json (29 lines)>>>
   1 {
   2  "id": "b91ed3869355",
   3  "left_csv": "work/discogs.csv",
   4  "right_csv": "work/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "discogs.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "rec_uid",
  10   "title": "title_str",
  11   "artist": "performer",
  12   "date": "pub_dt",
  13   "country": "origin_loc",
  14   "duration": "duration",
  15   "imprint": "imprint",
  16   "genre": "category",
  17   "tracks": "tracks_track-name"
  18  },
  19  "right_schema_map": {
  20   "id": "item_code",
  21   "title": "album_title",
  22   "artist": "band",
  23   "duration": "album_length",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 300,
  28  "run_name": "discogs-lastfm2"
  29 }
<<<END FILE work/adl/requests/b91ed3869355.json>>>
<<<FILE work/adl/responses/0951d01b9135.json (41 lines)>>>
   1 {
   2  "id": "0951d01b9135",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm-mbrainz-0951d01b9135/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 300,
   8  "cost_usd": 0.27935544,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm-mbrainz-0951d01b9135/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "item_code"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/mbrainz.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm-mbrainz-0951d01b9135/right_full.npy",
  19    "n_rows": 4763,
  20    "id_column": "Attribute_1"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 2791,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.283
  29  },
  30  "invocation": 1,
  31  "quota": {
  32   "invocations_used": 3,
  33   "invocations_left": 9,
  34   "max_invocations": 12,
  35   "quota_refunds_used": 0,
  36   "max_quota_refunds": 3,
  37   "teacher_spend_usd": 0.2794,
  38   "max_teacher_usd": 15.0,
  39   "teacher_usd_left": 14.7206
  40  }
  41 }
<<<END FILE work/adl/responses/0951d01b9135.json>>>
<<<FILE work/adl/responses/548387000d3a.json (41 lines)>>>
   1 {
   2  "id": "548387000d3a",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/discogs-mbrainz2-548387000d3a/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 300,
   8  "cost_usd": 0.4201113000000001,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/discogs.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/discogs-mbrainz2-548387000d3a/left_full.npy",
  13    "n_rows": 22627,
  14    "id_column": "rec_uid"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/mbrainz.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/discogs-mbrainz2-548387000d3a/right_full.npy",
  19    "n_rows": 4763,
  20    "id_column": "Attribute_1"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 22627,
  26   "n_left_kept": 2619,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.116
  29  },
  30  "invocation": 2,
  31  "quota": {
  32   "invocations_used": 3,
  33   "invocations_left": 9,
  34   "max_invocations": 12,
  35   "quota_refunds_used": 0,
  36   "max_quota_refunds": 3,
  37   "teacher_spend_usd": 0.9762,
  38   "max_teacher_usd": 15.0,
  39   "teacher_usd_left": 14.0238
  40  }
  41 }
<<<END FILE work/adl/responses/548387000d3a.json>>>
<<<FILE work/adl/responses/88fe789c77db.json (21 lines)>>>
   1 {
   2  "id": "88fe789c77db",
   3  "ok": false,
   4  "error": "left_schema_map uses reserved target field 'label'",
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
<<<END FILE work/adl/responses/88fe789c77db.json>>>
<<<FILE work/adl/responses/a774157bb649.json (21 lines)>>>
   1 {
   2  "id": "a774157bb649",
   3  "ok": false,
   4  "error": "left_schema_map uses reserved target field 'label'",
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
<<<END FILE work/adl/responses/a774157bb649.json>>>
<<<FILE work/adl/responses/b91ed3869355.json (48 lines)>>>
   1 {
   2  "id": "b91ed3869355",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/discogs-lastfm2-b91ed3869355/labels_final.csv",
   6  "n_labeled": 1542,
   7  "n_positive": 298,
   8  "cost_usd": 0.27668466,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/discogs.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/discogs-lastfm2-b91ed3869355/left_full.npy",
  13    "n_rows": 22627,
  14    "id_column": "rec_uid"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lastfm.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/discogs-lastfm2-b91ed3869355/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "item_code"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 22627,
  26   "n_left_kept": 3577,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.158
  29  },
  30  "label_composition": {
  31   "n_positives": 298,
  32   "agreement": {
  33    "tracks_track-name": 0.14093959731543623
  34   }
  35  },
  36  "note": "label composition (n=298 positives scored): attribute agreement tracks_track-name 14%",
  37  "invocation": 3,
  38  "quota": {
  39   "invocations_used": 3,
  40   "invocations_left": 9,
  41   "max_invocations": 12,
  42   "quota_refunds_used": 0,
  43   "max_quota_refunds": 3,
  44   "teacher_spend_usd": 0.556,
  45   "max_teacher_usd": 15.0,
  46   "teacher_usd_left": 14.444
  47  }
  48 }
<<<END FILE work/adl/responses/b91ed3869355.json>>>
<<<FILE work/adl/runs/discogs-lastfm2-b91ed3869355/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/discogs-lastfm2-b91ed3869355/entity_definition.txt>>>
<<<FILE work/adl/runs/discogs-lastfm2-b91ed3869355/left_schema_map.json (1 line)>>>
   1 {"id": "rec_uid", "title": "title_str", "artist": "performer", "date": "pub_dt", "country": "origin_loc", "duration": "duration", "imprint": "imprint", "genre": "category", "tracks": "tracks_track-name"}
<<<END FILE work/adl/runs/discogs-lastfm2-b91ed3869355/left_schema_map.json>>>
<<<FILE work/adl/runs/discogs-lastfm2-b91ed3869355/right_schema_map.json (1 line)>>>
   1 {"id": "item_code", "title": "album_title", "artist": "band", "duration": "album_length", "tracks": "tracks_track-name"}
<<<END FILE work/adl/runs/discogs-lastfm2-b91ed3869355/right_schema_map.json>>>
<<<FILE work/adl/runs/discogs-lastfm2-b91ed3869355/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1542,
   4   "final_pos": 298,
   5   "final_neg": 1244,
   6   "token_usage": {
   7     "prompt_tokens": 649907,
   8     "completion_tokens": 663206,
   9     "total_tokens": 1313113,
  10     "seed_prompt_tokens": 264000,
  11     "seed_completion_tokens": 150878,
  12     "seed_total_tokens": 414878,
  13     "active_prompt_tokens": 385907,
  14     "active_completion_tokens": 512328,
  15     "active_total_tokens": 898235
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 649907,
  21     "completion_tokens": 663206,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/discogs-lastfm2-b91ed3869355/run_state.json>>>
<<<FILE work/adl/runs/discogs-lastfm2-b91ed3869355/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1542,
   6   "final_pos": 298,
   7   "final_neg": 1244,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 3577,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 71540,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 71540,
  22     "unique_pairs_after_cap": 71540,
  23     "source_pair_dedup_before": 71540,
  24     "source_pair_dedup_after": 71540,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 649907,
  31     "completion_tokens": 663206,
  32     "total_tokens": 1313113,
  33     "seed_prompt_tokens": 264000,
  34     "seed_completion_tokens": 150878,
  35     "seed_total_tokens": 414878,
  36     "active_prompt_tokens": 385907,
  37     "active_completion_tokens": 512328,
  38     "active_total_tokens": 898235
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 649907,
  44     "completion_tokens": 663206,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/discogs-lastfm2-b91ed3869355/summary.json>>>
<<<FILE work/adl/runs/discogs-mbrainz2-548387000d3a/right_schema_map.json (1 line)>>>
   1 {"id": "Attribute_1", "title": "Attribute_2", "artist": "Attribute_3", "date": "Attribute_4", "country": "Attribute_5", "duration": "Attribute_6", "tracks": "Attribute_9"}
<<<END FILE work/adl/runs/discogs-mbrainz2-548387000d3a/right_schema_map.json>>>
<<<FILE work/adl/runs/discogs-mbrainz2-548387000d3a/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 994723,
   8     "completion_tokens": 1003036,
   9     "total_tokens": 1997759,
  10     "seed_prompt_tokens": 153331,
  11     "seed_completion_tokens": 73034,
  12     "seed_total_tokens": 226365,
  13     "active_prompt_tokens": 841392,
  14     "active_completion_tokens": 930002,
  15     "active_total_tokens": 1771394
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 994723,
  21     "completion_tokens": 1003036,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/discogs-mbrainz2-548387000d3a/run_state.json>>>
<<<FILE work/adl/runs/discogs-mbrainz2-548387000d3a/summary.json (50 lines)>>>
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
  12     "faiss_queries": 2619,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 52380,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 52380,
  22     "unique_pairs_after_cap": 52380,
  23     "source_pair_dedup_before": 52380,
  24     "source_pair_dedup_after": 52380,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 994723,
  31     "completion_tokens": 1003036,
  32     "total_tokens": 1997759,
  33     "seed_prompt_tokens": 153331,
  34     "seed_completion_tokens": 73034,
  35     "seed_total_tokens": 226365,
  36     "active_prompt_tokens": 841392,
  37     "active_completion_tokens": 930002,
  38     "active_total_tokens": 1771394
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 994723,
  44     "completion_tokens": 1003036,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/discogs-mbrainz2-548387000d3a/summary.json>>>
<<<FILE work/adl/runs/lastfm-mbrainz-0951d01b9135/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 670774,
   8     "completion_tokens": 662311,
   9     "total_tokens": 1333085,
  10     "seed_prompt_tokens": 253487,
  11     "seed_completion_tokens": 126834,
  12     "seed_total_tokens": 380321,
  13     "active_prompt_tokens": 417287,
  14     "active_completion_tokens": 535477,
  15     "active_total_tokens": 952764
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 670774,
  21     "completion_tokens": 662311,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lastfm-mbrainz-0951d01b9135/run_state.json>>>
<<<FILE work/adl/runs/lastfm-mbrainz-0951d01b9135/summary.json (50 lines)>>>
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
  12     "faiss_queries": 2791,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 55820,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 55820,
  22     "unique_pairs_after_cap": 55820,
  23     "source_pair_dedup_before": 55820,
  24     "source_pair_dedup_after": 55820,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 670774,
  31     "completion_tokens": 662311,
  32     "total_tokens": 1333085,
  33     "seed_prompt_tokens": 253487,
  34     "seed_completion_tokens": 126834,
  35     "seed_total_tokens": 380321,
  36     "active_prompt_tokens": 417287,
  37     "active_completion_tokens": 535477,
  38     "active_total_tokens": 952764
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 670774,
  44     "completion_tokens": 662311,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lastfm-mbrainz-0951d01b9135/summary.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795727930.163516, "out": "discogs.npy", "n": 22627, "tokens": 352482, "cost_usd": 0.00705}
   2 {"ts": 1795728543.7752743, "out": "lastfm.npy", "n": 9865, "tokens": 90763, "cost_usd": 0.001815}
   3 {"ts": 1795728550.5988345, "out": "mbrainz.npy", "n": 4763, "tokens": 54928, "cost_usd": 0.001099}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/threshold.json (1 line)>>>
   1 {"threshold": 0.45}
<<<END FILE work/threshold.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 6,560,393 bytes; CSV, 242,611 data rows; header: id1,id2
submission/correspondences.csv: 279,433 bytes; CSV, 6,132 data rows; header: id1,id2,score
submission/fused.csv: 9,352,533 bytes; CSV, 31,821 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 6,272,133 bytes; CSV, 192,048 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 11,826,166 bytes; the same bytes as work/pair_scores_final.csv (shown once)
submission/membership.csv: 1,157,704 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,670,857 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,593,375 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,556,816 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/discogs-lastfm2-b91ed3869355/active_labels_latest.csv: 165,133 bytes; CSV, 1,542 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/discogs-lastfm2-b91ed3869355/faiss_candidates.csv: 4,262,131 bytes; CSV, 71,540 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/discogs-lastfm2-b91ed3869355/labels_final.csv: 165,133 bytes; the same bytes as work/adl/runs/discogs-lastfm2-b91ed3869355/active_labels_latest.csv (shown once)
work/adl/runs/discogs-lastfm2-b91ed3869355/left_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/discogs-lastfm2-b91ed3869355/prefiltered_left.csv: 1,167,069 bytes; CSV, 3,577 data rows; header: rec_uid,title_str,performer,pub_dt,origin_loc,duration,imprint,category,tracks_track-name
work/adl/runs/discogs-lastfm2-b91ed3869355/prefiltered_left.npy: 3,662,976 bytes; binary (.npy), not opened
work/adl/runs/discogs-lastfm2-b91ed3869355/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/discogs-lastfm2-b91ed3869355/seed_labels.csv: 7,286 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/discogs-lastfm2-b91ed3869355/seed_labels_internal.csv: 4,569 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/discogs-mbrainz2-548387000d3a/active_labels_latest.csv: 300,197 bytes; CSV, 2,792 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/discogs-mbrainz2-548387000d3a/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/discogs-lastfm2-b91ed3869355/entity_definition.txt (shown once)
work/adl/runs/discogs-mbrainz2-548387000d3a/faiss_candidates.csv: 3,132,113 bytes; CSV, 52,380 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/discogs-mbrainz2-548387000d3a/labels_final.csv: 161,331 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/discogs-mbrainz2-548387000d3a/left_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/discogs-mbrainz2-548387000d3a/left_schema_map.json: 203 bytes; the same bytes as work/adl/runs/discogs-lastfm2-b91ed3869355/left_schema_map.json (shown once)
work/adl/runs/discogs-mbrainz2-548387000d3a/prefiltered_left.csv: 859,724 bytes; CSV, 2,619 data rows; header: rec_uid,title_str,performer,pub_dt,origin_loc,duration,imprint,category,tracks_track-name
work/adl/runs/discogs-mbrainz2-548387000d3a/prefiltered_left.npy: 2,681,984 bytes; binary (.npy), not opened
work/adl/runs/discogs-mbrainz2-548387000d3a/right_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/discogs-mbrainz2-548387000d3a/seed_labels.csv: 7,325 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/discogs-mbrainz2-548387000d3a/seed_labels_internal.csv: 4,568 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/lastfm-mbrainz-0951d01b9135/active_labels_latest.csv: 168,350 bytes; CSV, 1,585 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lastfm-mbrainz-0951d01b9135/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/discogs-lastfm2-b91ed3869355/entity_definition.txt (shown once)
work/adl/runs/lastfm-mbrainz-0951d01b9135/faiss_candidates.csv: 3,281,928 bytes; CSV, 55,820 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lastfm-mbrainz-0951d01b9135/labels_final.csv: 159,265 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lastfm-mbrainz-0951d01b9135/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lastfm-mbrainz-0951d01b9135/left_schema_map.json: 120 bytes; the same bytes as work/adl/runs/discogs-lastfm2-b91ed3869355/right_schema_map.json (shown once)
work/adl/runs/lastfm-mbrainz-0951d01b9135/prefiltered_left.csv: 691,916 bytes; CSV, 2,791 data rows; header: item_code,album_title,band,album_length,tracks_track-name
work/adl/runs/lastfm-mbrainz-0951d01b9135/prefiltered_left.npy: 2,858,112 bytes; binary (.npy), not opened
work/adl/runs/lastfm-mbrainz-0951d01b9135/right_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/lastfm-mbrainz-0951d01b9135/right_schema_map.json: 171 bytes; the same bytes as work/adl/runs/discogs-mbrainz2-548387000d3a/right_schema_map.json (shown once)
work/adl/runs/lastfm-mbrainz-0951d01b9135/seed_labels.csv: 7,143 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lastfm-mbrainz-0951d01b9135/seed_labels_internal.csv: 4,544 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl_discogs_lastfm.log: 2,593 bytes; text, 53 lines
work/adl_discogs_mb.log: 2,400 bytes; text, 46 lines
work/adl_lastfm_mb.log: 2,377 bytes; text, 46 lines
work/discogs.csv: 7,173,904 bytes; CSV, 22,627 data rows; header: rec_uid,title_str,performer,pub_dt,origin_loc,duration,imprint,category,tracks_track-name
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/mbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/labels_train.csv: 95,623 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels_val.csv: 63,725 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/lastfm.csv: 1,500,419 bytes; CSV, 9,865 data rows; header: item_code,album_title,band,album_length,tracks_track-name
work/mbrainz.csv: 1,462,268 bytes; CSV, 4,763 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/metrics_log.jsonl: 13,778 bytes; text, 8 lines
work/model.joblib: 10,967,851 bytes; binary (.joblib), not opened
work/pair_features.csv: 34,397,071 bytes; CSV, 242,611 data rows; header: id1,id2,source_a,source_b,emb_cos,title_jac,title_contain,artist_jac,artist_contain,track_jac,track_contain,track_contain_big,n_common_tracks,n_tracks_min,dur_diff,dur_match,dur_rel,year_diff,date_diff_days,date_mismatch,country_match,title_exact,artist_exact,artist_initial,score
work/pair_scores_final.csv: 11,826,166 bytes; CSV, 242,611 data rows; header: id1,id2,score,decision
work/years_discogs.csv: 464,255 bytes; CSV, 22,627 data rows; header: record_id,year
work/years_lastfm.csv: 136,229 bytes; CSV, 9,865 data rows; header: record_id,year
work/years_musicbrainz.csv: 112,035 bytes; CSV, 4,763 data rows; header: record_id,year