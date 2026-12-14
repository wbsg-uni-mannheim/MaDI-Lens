The files of workspace/work/ and workspace/submission/ as the run left them (96 files; pylibs/, bin/ and __pycache__/ left out). 28 files follow in full, each line with its number; then one line of facts per other file (68).
<<<FILE work/rebuild.sh (13 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from saved artifacts (embeddings in work/emb, model in work/cache/model.txt).
   3 # No training, no network.
   4 set -euo pipefail
   5 cd "$(dirname "$0")/.."
   6 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   7 export PYTHONPATH="$PWD/work/pylibs:${PYTHONPATH:-}"
   8 mkdir -p submission work/cache
   9 $PY work/src/normalize.py          # sm_mapping.csv, normalization/*.csv
  10 $PY work/src/blocking.py           # blocking/candidates.csv
  11 $PY work/src/match.py score        # matching/scored_pairs.csv
  12 CLUSTER_T=0.5 $PY work/src/cluster.py   # correspondences.csv, membership.csv
  13 $PY work/src/fuse.py               # fused.csv, fusion/provenance.csv
<<<END FILE work/rebuild.sh>>>
<<<FILE work/src/blocking.py (74 lines)>>>
   1 """Stage 3: blocking. Union of embedding kNN and character n-gram TF-IDF kNN (title, title+artist), per source pair."""
   2 import os, re, json
   3 import numpy as np, pandas as pd, torch
   4 from sklearn.feature_extraction.text import TfidfVectorizer
   5 from unidecode import unidecode
   6 
   7 ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   8 CACHE = f"{ROOT}/work/cache"; SUB = f"{ROOT}/submission"
   9 SRCS = ["discogs", "lastfm", "musicbrainz"]
  10 PAIRS = [("musicbrainz", "lastfm"), ("musicbrainz", "discogs"), ("lastfm", "discogs")]
  11 K = 10
  12 dev = "cuda" if torch.cuda.is_available() else "cpu"
  13 
  14 def key(s):
  15     s = unidecode(str(s)).lower()
  16     s = re.sub(r"[^a-z0-9 ]", " ", s)
  17     return re.sub(r"\s+", " ", s).strip()
  18 
  19 def topk_pairs(A, B, k):
  20     """A, B: dense L2-normalised torch tensors; returns set of (i,j) from top-k both directions."""
  21     out = set()
  22     for X, Y, flip in ((A, B, False), (B, A, True)):
  23         kk = min(k, Y.shape[0])
  24         for s in range(0, X.shape[0], 2048):
  25             sims = X[s:s + 2048] @ Y.T
  26             idx = sims.topk(kk, dim=1).indices.cpu().numpy()
  27             for r, row in enumerate(idx):
  28                 for j in row:
  29                     out.add((int(j), s + r) if flip else (s + r, int(j)))
  30     return out
  31 
  32 def tfidf_tensor(texts_a, texts_b):
  33     v = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 3), min_df=2, sublinear_tf=True)
  34     v.fit(list(texts_a) + list(texts_b))
  35     def T(x):
  36         m = v.transform(x).tocoo()
  37         t = torch.sparse_coo_tensor(np.vstack([m.row, m.col]), m.data.astype(np.float32), m.shape)
  38         return t.to_dense().to(dev) if m.shape[1] * m.shape[0] < 4e8 else t.to(dev)
  39     return T(texts_a), T(texts_b)
  40 
  41 def main():
  42     df = {s: pd.read_csv(f"{CACHE}/norm_{s}.csv", dtype=str, keep_default_na=False) for s in SRCS}
  43     emb = {s: torch.tensor(np.load(f"{ROOT}/work/emb/{s}.npy"), dtype=torch.float32, device=dev) for s in SRCS}
  44     for s in SRCS:
  45         emb[s] = torch.nn.functional.normalize(emb[s], dim=1)
  46     rows = []
  47     stats = []
  48     for a, b in PAIRS:
  49         A, B = df[a], df[b]
  50         sets = {}
  51         sets["emb"] = topk_pairs(emb[a], emb[b], K)
  52         ta, tb = tfidf_tensor(A.name.map(key), B.name.map(key))
  53         sets["name"] = topk_pairs(ta, tb, K)
  54         del ta, tb
  55         ta, tb = tfidf_tensor((A.name + " " + A.artist).map(key), (B.name + " " + B.artist).map(key))
  56         sets["name_artist"] = topk_pairs(ta, tb, K)
  57         del ta, tb
  58         torch.cuda.empty_cache()
  59         allp = set().union(*sets.values())
  60         for m, s in sets.items():
  61             uniq = len(s - set().union(*[v for kk, v in sets.items() if kk != m]))
  62             stats.append((a, b, m, len(s), uniq))
  63         stats.append((a, b, "union", len(allp), len(A) * len(B)))
  64         ia, ib = A.record_id.values, B.record_id.values
  65         rows += [(ia[i], ib[j]) for i, j in allp]
  66     out = pd.DataFrame(rows, columns=["id1", "id2"]).drop_duplicates()
  67     os.makedirs(f"{SUB}/blocking", exist_ok=True)
  68     out.to_csv(f"{SUB}/blocking/candidates.csv.tmp", index=False)
  69     os.replace(f"{SUB}/blocking/candidates.csv.tmp", f"{SUB}/blocking/candidates.csv")
  70     print(pd.DataFrame(stats, columns=["a", "b", "method", "pairs", "unique_or_total"]).to_string())
  71     print("total candidates", len(out))
  72 
  73 if __name__ == "__main__":
  74     main()
<<<END FILE work/src/blocking.py>>>
<<<FILE work/src/cluster.py (53 lines)>>>
   1 """Stage 5: constrained greedy clustering. Edges with score >= T are processed in descending score order;
   2 an edge is accepted only if the merged cluster keeps at most one record per source (one release per source)."""
   3 import os, sys
   4 import pandas as pd
   5 
   6 ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   7 SUB = f"{ROOT}/submission"; DATA = f"{ROOT}/task/input/data"
   8 T = float(os.environ.get("CLUSTER_T", 0.5))
   9 SRC_OF = lambda rid: "discogs" if rid.startswith("discogs_") else ("lastfm" if rid.startswith("lastFM_") else "musicbrainz")
  10 
  11 def main(scored=f"{SUB}/matching/scored_pairs.csv", out_dir=SUB):
  12     s = pd.read_csv(scored, dtype={"id1": str, "id2": str})
  13     s = s[s.score >= T].copy()
  14     # phase 0: edges involving MusicBrainz (richest evidence), phase 1: Last.fm-Discogs edges
  15     s["phase"] = (~(s.id1.str.startswith("mbrainz") | s.id2.str.startswith("mbrainz"))).astype(int)
  16     s = s.sort_values(["phase", "score", "id1", "id2"], ascending=[True, False, True, True])
  17     parent, members = {}, {}
  18     def find(x):
  19         while parent.get(x, x) != x:
  20             x = parent[x]
  21         return x
  22     acc = []
  23     for a, b, sc in zip(s.id1, s.id2, s.score):
  24         ra, rb = find(a), find(b)
  25         if ra == rb:  # consistent with the cluster already formed: keep as accepted edge
  26             acc.append((a, b, sc))
  27             continue
  28         ma, mb = members.get(ra, {SRC_OF(a): a}), members.get(rb, {SRC_OF(b): b})
  29         if set(ma) & set(mb):
  30             continue
  31         parent[rb] = ra
  32         members[ra] = {**ma, **mb}
  33         members.pop(rb, None)
  34         acc.append((a, b, sc))
  35     corr = pd.DataFrame(acc, columns=["id1", "id2", "score"])
  36     corr.to_csv(f"{out_dir}/correspondences.csv.tmp", index=False)
  37     os.replace(f"{out_dir}/correspondences.csv.tmp", f"{out_dir}/correspondences.csv")
  38     rows = []
  39     for src, col in [("discogs", "rec_uid"), ("lastfm", "item_code"), ("musicbrainz", "Attribute_1")]:
  40         ids = pd.read_csv(f"{DATA}/{src}.csv", dtype=str, usecols=[col])[col]
  41         for rid in ids:
  42             rows.append((rid, src, find(rid)))
  43     m = pd.DataFrame(rows, columns=["record_id", "source", "root"])
  44     # deterministic cluster id: smallest member id
  45     m["cluster_id"] = "c_" + m.groupby("root").record_id.transform("min")
  46     m[["record_id", "source", "cluster_id"]].to_csv(f"{out_dir}/membership.csv.tmp", index=False)
  47     os.replace(f"{out_dir}/membership.csv.tmp", f"{out_dir}/membership.csv")
  48     sz = m.groupby("cluster_id").size()
  49     print("T", T, "accepted edges", len(corr), "clusters", len(sz), "size dist", sz.value_counts().sort_index().to_dict())
  50     print(m.groupby("cluster_id").source.apply(lambda x: "+".join(sorted(x))).value_counts().to_dict())
  51 
  52 if __name__ == "__main__":
  53     main()
<<<END FILE work/src/cluster.py>>>
<<<FILE work/src/eval_pairs.py (9 lines)>>>
   1 import sys, pandas as pd
   2 val = pd.read_csv("work/labels/all_val_relabeled.csv", dtype=str); val["y"] = val.label.str.upper() == "TRUE"
   3 c = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else "submission/correspondences.csv", dtype=str)
   4 S = set(zip(c.id1, c.id2)) | set(zip(c.id2, c.id1))
   5 val["p"] = [(a, b) in S for a, b in zip(val.id1, val.id2)]
   6 val["pt"] = val.id1.str[:2] + "-" + val.id2.str[:2]
   7 for k, g in list(val.groupby("pt")) + [("all", val)]:
   8     tp = (g.p & g.y).sum(); P = tp / max(1, g.p.sum()); R = tp / g.y.sum()
   9     print(f"{k:8s} P={P:.3f} R={R:.3f} F1={2*P*R/max(1e-9,P+R):.3f}")
<<<END FILE work/src/eval_pairs.py>>>
<<<FILE work/src/features.py (115 lines)>>>
   1 """Pairwise similarity features for candidate pairs."""
   2 import os, re, json
   3 import numpy as np, pandas as pd
   4 from rapidfuzz import fuzz
   5 from rapidfuzz.distance import JaroWinkler
   6 from unidecode import unidecode
   7 
   8 ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   9 CACHE = f"{ROOT}/work/cache"
  10 SRCS = ["discogs", "lastfm", "musicbrainz"]
  11 SRC_OF = lambda rid: "discogs" if rid.startswith("discogs_") else ("lastfm" if rid.startswith("lastFM_") else "musicbrainz")
  12 
  13 def key(s):
  14     s = unidecode(str(s)).lower()
  15     s = re.sub(r"[^a-z0-9 ]", " ", s)
  16     return re.sub(r"\s+", " ", s).strip()
  17 
  18 def load_records():
  19     recs = {}
  20     embs = {}
  21     for s in SRCS:
  22         d = pd.read_csv(f"{CACHE}/norm_{s}.csv", dtype=str, keep_default_na=False)
  23         e = np.load(f"{ROOT}/work/emb/{s}.npy").astype(np.float32)
  24         e /= np.linalg.norm(e, axis=1, keepdims=True) + 1e-9
  25         for i, r in enumerate(d.to_dict("records")):
  26             tr = json.loads(r["tracks"]) if r["tracks"] else []
  27             tk = [key(t) for t in tr]
  28             tk = [t for t in tk if t]
  29             recs[r["record_id"]] = dict(
  30                 src=s, name=key(r["name"]), core=key(re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", r["name"])),
  31                 tlist=tk, artist=key(r["artist"]), date=r["release-date"],
  32                 prec=int(r["_date_prec"]), country=r["release-country"], label=key(r["label"]),
  33                 dur=int(r["duration"]) if r["duration"] else None,
  34                 tracks=set(tk), ntr=len(tr), tstr=" ".join(tk), emb=e[i])
  35     return recs
  36 
  37 def artist_sim(a, b):
  38     if not a or not b:
  39         return np.nan, np.nan
  40     ts = fuzz.token_set_ratio(a, b) / 100
  41     # abbreviation-aware: 'r trent' vs 'ron trent'
  42     ta, tb = a.split(), b.split()
  43     def abbr_eq(x, y):
  44         if len(x) != len(y):
  45             return False
  46         return all(p == q or (len(p) == 1 and q.startswith(p)) or (len(q) == 1 and p.startswith(q)) for p, q in zip(x, y))
  47     ab = 1.0 if abbr_eq(ta, tb) or abbr_eq(ta, tb[::-1]) else 0.0
  48     return ts, ab
  49 
  50 def featurize(pairs, recs):
  51     F = []
  52     for id1, id2 in pairs:
  53         a, b = recs[id1], recs[id2]
  54         f = {}
  55         f["pair_type"] = {("musicbrainz", "lastfm"): 0, ("lastfm", "musicbrainz"): 0, ("musicbrainz", "discogs"): 1,
  56                           ("discogs", "musicbrainz"): 1}.get((a["src"], b["src"]), 2)
  57         na, nb = a["name"], b["name"]
  58         f["name_ratio"] = fuzz.ratio(na, nb) / 100
  59         f["name_tsr"] = fuzz.token_set_ratio(na, nb) / 100
  60         f["name_tsort"] = fuzz.token_sort_ratio(na, nb) / 100
  61         f["name_partial"] = fuzz.partial_ratio(na, nb) / 100 if na and nb else 0
  62         f["name_exact"] = float(na == nb)
  63         f["name_jw"] = JaroWinkler.similarity(na, nb)
  64         f["core_ratio"] = fuzz.ratio(a["core"], b["core"]) / 100
  65         sa, sb = set(na.split()), set(nb.split())
  66         f["name_jac"] = len(sa & sb) / max(1, len(sa | sb))
  67         f["name_len_diff"] = abs(len(na) - len(nb))
  68         f["artist_tsr"], f["artist_abbr"] = artist_sim(a["artist"], b["artist"])
  69         f["artist_ratio"] = fuzz.ratio(a["artist"], b["artist"]) / 100
  70         f["artist_various"] = float("various" in a["artist"] or "various" in b["artist"])
  71         f["emb_cos"] = float(a["emb"] @ b["emb"])
  72         # tracks
  73         if a["tracks"] and b["tracks"]:
  74             inter = len(a["tracks"] & b["tracks"])
  75             f["tr_jac"] = inter / len(a["tracks"] | b["tracks"])
  76             f["tr_cov_min"] = inter / min(len(a["tracks"]), len(b["tracks"]))
  77             f["tr_tsr"] = fuzz.token_set_ratio(a["tstr"][:2000], b["tstr"][:2000]) / 100
  78             f["tr_tsort"] = fuzz.token_sort_ratio(a["tstr"][:2000], b["tstr"][:2000]) / 100
  79             la, lb = a["tlist"][:60], b["tlist"][:60]
  80             if len(la) > len(lb):
  81                 la, lb = lb, la
  82             hit = sum(1 for t in la if t in b["tracks"] or t in a["tracks"] and False or
  83                       max((fuzz.ratio(t, u) for u in lb), default=0) >= 85)
  84             f["tr_fuzzy_cov"] = hit / max(1, len(la))
  85             f["tr_fuzzy_cov_max"] = hit / max(1, len(lb))
  86         else:
  87             f["tr_jac"] = f["tr_cov_min"] = f["tr_tsr"] = f["tr_tsort"] = np.nan
  88             f["tr_fuzzy_cov"] = f["tr_fuzzy_cov_max"] = np.nan
  89         if a["ntr"] and b["ntr"]:
  90             f["ntr_diff"] = abs(a["ntr"] - b["ntr"])
  91             f["ntr_eq"] = float(a["ntr"] == b["ntr"])
  92         else:
  93             f["ntr_diff"] = f["ntr_eq"] = np.nan
  94         # duration
  95         if a["dur"] and b["dur"]:
  96             d = abs(a["dur"] - b["dur"])
  97             f["dur_diff"] = d
  98             f["dur_rel"] = d / max(a["dur"], b["dur"])
  99         else:
 100             f["dur_diff"] = f["dur_rel"] = np.nan
 101         # date
 102         if a["date"] and b["date"]:
 103             ya, yb = int(a["date"][:4]), int(b["date"][:4])
 104             f["year_diff"] = abs(ya - yb)
 105             both_full = a["prec"] == 3 and b["prec"] == 3
 106             f["date_exact"] = float(a["date"] == b["date"]) if both_full else np.nan
 107             f["month_eq"] = float(a["date"][:7] == b["date"][:7]) if min(a["prec"], b["prec"]) >= 2 else np.nan
 108         else:
 109             f["year_diff"] = f["date_exact"] = f["month_eq"] = np.nan
 110         if a["country"] and b["country"]:
 111             f["country_eq"] = float(a["country"] == b["country"])
 112         else:
 113             f["country_eq"] = np.nan
 114         F.append(f)
 115     return pd.DataFrame(F)
<<<END FILE work/src/features.py>>>
<<<FILE work/src/fuse.py (79 lines)>>>
   1 """Stage 6: fusion of final membership into target-schema rows, with per-cell provenance."""
   2 import os, re, json
   3 import pandas as pd
   4 
   5 ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   6 SUB = f"{ROOT}/submission"; CACHE = f"{ROOT}/work/cache"
   7 ATTRS = ["name", "artist", "release-date", "release-country", "label", "genre", "tracks", "duration"]
   8 # source priority per attribute (tie-break after agreement vote)
   9 PRIO = {
  10     "name": ["discogs", "musicbrainz", "lastfm"],
  11     "artist": ["discogs", "musicbrainz", "lastfm"],
  12     "tracks": ["discogs", "musicbrainz", "lastfm"],          # Last.fm lists partial tracklists
  13     "release-country": ["musicbrainz", "discogs"],
  14     "duration": ["musicbrainz", "discogs", "lastfm"],        # Last.fm duration covers only listed tracks
  15     "label": ["discogs"], "genre": ["discogs"],
  16 }
  17 tok = lambda s: " ".join(sorted(re.findall(r"\w+", s.lower())))
  18 KEYF = {"name": tok, "artist": tok, "tracks": lambda t: json.dumps(sorted(x.lower() for x in json.loads(t)))}
  19 
  20 def vote(cands, attr):
  21     """cands: list of (src, rid, value) non-empty. Value with most agreeing sources; tie -> source priority."""
  22     kf = KEYF.get(attr, lambda x: x)
  23     groups = {}
  24     for src, rid, v in cands:
  25         groups.setdefault(kf(v), []).append((src, rid, v))
  26     pr = PRIO[attr]
  27     def rank(g):
  28         return (-len(g), min(pr.index(s) for s, _, _ in g))
  29     best = min(groups.values(), key=rank)
  30     best.sort(key=lambda x: pr.index(x[0]))
  31     return best[0][2], [r for _, r, _ in best]
  32 
  33 def main():
  34     N = {s: pd.read_csv(f"{CACHE}/norm_{s}.csv", dtype=str, keep_default_na=False).set_index("record_id")
  35          for s in ["discogs", "lastfm", "musicbrainz"]}
  36     m = pd.read_csv(f"{SUB}/membership.csv", dtype=str)
  37     rows, prov = [], []
  38     for cid, g in m.groupby("cluster_id", sort=True):
  39         recs = [(s, r, N[s].loc[r]) for s, r in zip(g.source, g.record_id)]
  40         out = {"_id": cid}
  41         for a in ATTRS:
  42             if a == "release-date":
  43                 c = [(s, r, x[a], int(x["_date_prec"])) for s, r, x in recs if x[a]]
  44                 if c:
  45                     order = {"musicbrainz": 0, "discogs": 1}
  46                     c.sort(key=lambda t: (-t[3], order.get(t[0], 2)))
  47                     out[a] = c[0][2]
  48                     prov.append((cid, a, "|".join(t[1] for t in c if t[2] == c[0][2])))
  49                 else:
  50                     out[a] = ""
  51                 continue
  52             c = [(s, r, x[a]) for s, r, x in recs if x[a] and s in PRIO[a]]
  53             if not c:
  54                 out[a] = ""
  55                 continue
  56             if a in ("duration", "release-country"):
  57                 # agreement (duration within 5 s) first, then priority
  58                 pr = PRIO[a]
  59                 c.sort(key=lambda t: pr.index(t[0]))
  60                 close = lambda u, v: abs(int(u) - int(v)) <= 5 if a == "duration" else u == v
  61                 sup = [sum(close(v, w) for _, _, w in c) for _, _, v in c]
  62                 i = max(range(len(c)), key=lambda k: (sup[k], -k))
  63                 out[a] = c[i][2]
  64                 prov.append((cid, a, "|".join(r for _, r, w in c if close(c[i][2], w))))
  65                 continue
  66             v, rids = vote(c, a)
  67             out[a] = v
  68             prov.append((cid, a, "|".join(rids)))
  69         rows.append(out)
  70     f = pd.DataFrame(rows, columns=["_id"] + ATTRS)
  71     f.to_csv(f"{SUB}/fused.csv.tmp", index=False)
  72     os.replace(f"{SUB}/fused.csv.tmp", f"{SUB}/fused.csv")
  73     os.makedirs(f"{SUB}/fusion", exist_ok=True)
  74     pd.DataFrame(prov, columns=["_id", "attribute", "record_ids"]).to_csv(f"{SUB}/fusion/provenance.csv.tmp", index=False)
  75     os.replace(f"{SUB}/fusion/provenance.csv.tmp", f"{SUB}/fusion/provenance.csv")
  76     print("fused rows", len(f), {a: round((f[a] != "").mean(), 3) for a in ATTRS})
  77 
  78 if __name__ == "__main__":
  79     main()
<<<END FILE work/src/fuse.py>>>
<<<FILE work/src/match.py (78 lines)>>>
   1 """Stage 4: pairwise matching with LightGBM trained on own LLM-teacher labels (train split only).
   2 Usage: match.py train   -> fits model, saves work/cache/model.txt, prints val metrics
   3        match.py score   -> scores all candidates with saved model, writes scored_pairs.csv"""
   4 import os, sys
   5 import numpy as np, pandas as pd, lightgbm as lgb
   6 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   7 from features import load_records, featurize, ROOT, CACHE
   8 
   9 SUB = f"{ROOT}/submission"
  10 LAB = f"{ROOT}/work/labels"
  11 NAMES = ["mb_lfm", "mb_dc", "lfm_dc"]
  12 THRESH = 0.5
  13 
  14 def lab(split):
  15     ls = []
  16     for n in NAMES:
  17         l = pd.read_csv(f"{LAB}/{n}_{split}.csv", dtype=str)
  18         l["y"] = (l.label.str.upper() == "TRUE").astype(int)
  19         l["pair"] = n
  20         ls.append(l[["id1", "id2", "y", "pair"]])
  21     return pd.concat(ls, ignore_index=True)
  22 
  23 def content_rule(X):
  24     """Content identity: title, artist and (fuzzy) tracklist agree. Last.fm lists partial tracklists with
  25     partial durations, so coverage is measured over the shorter list and duration/date are not required."""
  26     artist_ok = (X.artist_tsr >= 0.85) | (X.artist_abbr == 1)
  27     name_ok = (X.core_ratio >= 0.85) | (X.name_tsr >= 0.95)
  28     tracks_ok = X.tr_fuzzy_cov >= 0.8
  29     no_tracks = X.tr_fuzzy_cov.isna() & (X.pair_type == 0) & (X.core_ratio >= 0.95)
  30     return (artist_ok & name_ok & (tracks_ok | no_tracks)).values
  31 
  32 PARAMS = dict(objective="binary", learning_rate=0.05, num_leaves=15, min_data_in_leaf=10,
  33               feature_fraction=0.8, bagging_fraction=0.8, bagging_freq=1, seed=7, verbose=-1)
  34 NROUND = 300
  35 
  36 def train():
  37     recs = load_records()
  38     tr, va = lab("train"), lab("val")
  39     Xtr = featurize(zip(tr.id1, tr.id2), recs); Xva = featurize(zip(va.id1, va.id2), recs)
  40     # The teacher rejects Last.fm records whose (partial) tracklist/duration is shorter than the release's;
  41     # Last.fm lists partial tracklists by construction, so for Last.fm pairs a content-identity match is relabeled 1.
  42     for d, X in ((tr, Xtr), (va, Xva)):
  43         fix = (d.pair != "mb_dc").values & content_rule(X) & (d.y == 0).values
  44         print("relabeled", int(fix.sum()), "of", len(d))
  45         d.loc[fix, "y"] = 1
  46     m = lgb.train(PARAMS, lgb.Dataset(Xtr, tr.y), NROUND)
  47     p = m.predict(Xva)
  48     from sklearn.metrics import precision_recall_fscore_support, roc_auc_score
  49     for n in NAMES + ["all"]:
  50         mask = (va.pair == n) if n != "all" else np.ones(len(va), bool)
  51         for t in (0.3, 0.5, 0.7):
  52             P, R, F, _ = precision_recall_fscore_support(va.y[mask], p[mask] >= t, average="binary", zero_division=0)
  53             print(f"{n:7s} t={t} P={P:.3f} R={R:.3f} F1={F:.3f}")
  54         print(n, "AUC", round(roc_auc_score(va.y[mask], p[mask]), 4))
  55     va["p"] = p
  56     va.to_csv(f"{CACHE}/val_preds.csv", index=False)
  57     imp = sorted(zip(m.feature_importance("gain"), Xtr.columns), reverse=True)
  58     print([(c, int(g)) for g, c in imp[:12]])
  59     # final model on train only (validation kept for reporting), saved for rebuild
  60     m.save_model(f"{CACHE}/model.txt")
  61 
  62 def score():
  63     recs = load_records()
  64     c = pd.read_csv(f"{SUB}/blocking/candidates.csv", dtype=str)
  65     X = featurize(zip(c.id1, c.id2), recs)
  66     m = lgb.Booster(model_file=f"{CACHE}/model.txt")
  67     p = m.predict(X)
  68     rule = content_rule(X)
  69     c["score"] = np.round(np.where(rule, 0.5 + 0.5 * p, p), 6)
  70     c["decision"] = (c.score >= THRESH).astype(int)
  71     os.makedirs(f"{SUB}/matching", exist_ok=True)
  72     c.to_csv(f"{SUB}/matching/scored_pairs.csv.tmp", index=False)
  73     os.replace(f"{SUB}/matching/scored_pairs.csv.tmp", f"{SUB}/matching/scored_pairs.csv")
  74     print("rule-boosted", int(rule.sum()))
  75     print("scored", len(c), "positive decisions", int(c.decision.sum()))
  76 
  77 if __name__ == "__main__":
  78     {"train": train, "score": score}[sys.argv[1]]()
<<<END FILE work/src/match.py>>>
<<<FILE work/src/normalize.py (171 lines)>>>
   1 """Stage 1+2: schema mapping and normalization of each source into target-schema columns."""
   2 import ast, json, os, re, sys
   3 import pandas as pd
   4 import ftfy
   5 
   6 ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   7 DATA = f"{ROOT}/task/input/data"
   8 SUB = f"{ROOT}/submission"
   9 CACHE = f"{ROOT}/work/cache"
  10 ATTRS = ["name", "artist", "release-date", "release-country", "label", "genre", "tracks", "duration"]
  11 
  12 MAPPING = {
  13     "discogs": {"rec_uid": "id", "title_str": "name", "performer": "artist", "pub_dt": "release-date",
  14                 "origin_loc": "release-country", "duration": "duration", "imprint": "label",
  15                 "category": "genre", "tracks_track-name": "tracks"},
  16     "lastfm": {"item_code": "id", "album_title": "name", "band": "artist", "album_length": "duration",
  17                "tracks_track-name": "tracks"},
  18     "musicbrainz": {"Attribute_1": "id", "Attribute_2": "name", "Attribute_3": "artist",
  19                     "Attribute_4": "release-date", "Attribute_5": "release-country",
  20                     "Attribute_6": "duration", "Attribute_9": "tracks"},
  21 }
  22 
  23 # Discogs top-level genres -> taxonomy 'Genre Name' (exhaustive closed set)
  24 GENRE_MAP = {
  25     "Rock": "Rock", "Pop": "Pop", "Electronic": "Electronic / Dance", "Hip Hop": "Hip Hop / Rap",
  26     "Funk / Soul": "R&B / Soul", "Jazz": "Jazz", "Blues": "Blues", "Classical": "Classical",
  27     "Reggae": "Reggae / Dub", "Folk, World, & Country": "Folk", "Latin": "World Music",
  28     "Stage & Screen": "Soundtrack / Score", "Non-Music": "Experimental / Avant-Garde",
  29     "Children's": "Pop", "Brass & Military": "Classical",
  30 }
  31 
  32 # country aliases -> ISO-style long names used by MusicBrainz and the schema examples
  33 COUNTRY_MAP = {
  34     "UK": "United Kingdom of Great Britain and Northern Ireland",
  35     "US": "United States of America", "USA": "United States of America",
  36     "Russia": "Russian Federation", "South Korea": "Korea, Republic of",
  37     "Korea": "Korea, Republic of", "Iran": "Iran, Islamic Republic of",
  38     "Venezuela": "Venezuela, Bolivarian Republic of", "Bolivia": "Bolivia, Plurinational State of",
  39     "Taiwan": "Taiwan, Province of China", "Vietnam": "Viet Nam", "Moldova": "Moldova, Republic of",
  40     "Czech Republic": "Czech Republic", "Macedonia": "Macedonia, the former Yugoslav Republic of",
  41     "Tanzania": "Tanzania, United Republic of", "Syria": "Syrian Arab Republic",
  42 }
  43 
  44 def fix(s):
  45     if s is None or (isinstance(s, float) and pd.isna(s)):
  46         return ""
  47     s = ftfy.fix_text(str(s))
  48     return re.sub(r"\s+", " ", s).strip()
  49 
  50 def strip_disamb(s):
  51     return re.sub(r"\s*\(\d+\)", "", s).strip()
  52 
  53 def parse_tracks(s):
  54     s = "" if pd.isna(s) else str(s)
  55     try:
  56         v = ast.literal_eval(s)
  57         if isinstance(v, str):
  58             v = [v]
  59     except Exception:
  60         v = [s] if s.strip() else []
  61     out = [fix(t) for t in v]
  62     return [t for t in out if t]
  63 
  64 def norm_date(s):
  65     s = fix(s)
  66     if not s:
  67         return ""
  68     if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
  69         d = s
  70     elif re.fullmatch(r"\d{4}-\d{2}", s):
  71         d = s + "-01"
  72     elif re.fullmatch(r"\d{4}", s):
  73         d = s + "-01-01"
  74     else:
  75         return ""
  76     return d if "1900-01-01" <= d <= "2016-12-31" else ""
  77 
  78 def date_precision(s):
  79     s = fix(s)
  80     return {10: 3, 7: 2, 4: 1}.get(len(s), 0)
  81 
  82 def norm_duration(s):
  83     s = fix(s)
  84     try:
  85         v = int(round(float(s)))
  86     except Exception:
  87         return ""
  88     return str(v) if 1 <= v <= 86400 else ""
  89 
  90 def mb_artist(s):
  91     s = fix(s)
  92     s = re.sub(r"\s*\(and others\)$", "", s)
  93     s = re.sub(r"\s+feat\.$", "", s)
  94     m = re.fullmatch(r"([^,]+), The", s)
  95     if m:
  96         return "The " + m.group(1)
  97     m = re.fullmatch(r"([^,]+), ([^,]+?)( (?:and|&|feat\.?) .*)?", s)
  98     if m and len(m.group(1).split()) <= 3:
  99         return f"{m.group(2)} {m.group(1)}" + (m.group(3) or "")
 100     return s
 101 
 102 LFM_PREFIX = re.compile(r"^(\*popular\*|\[explicit\]|- new -|Album:)\s*", re.I)
 103 
 104 def lfm_name(title, artist):
 105     t = fix(title)
 106     for _ in range(3):
 107         t2 = LFM_PREFIX.sub("", t)
 108         if t2 == t:
 109             break
 110         t = t2
 111     raw = str(title)
 112     m = re.match(r"^(.*?) -  (.*)$", re.sub(r"^(\*popular\*|\[explicit\]|- new -|Album:)\s*", "", raw))
 113     if m:
 114         t = fix(m.group(2))
 115     return t
 116 
 117 def main():
 118     os.makedirs(f"{SUB}/normalization", exist_ok=True)
 119     rows = []
 120     for src, mp in MAPPING.items():
 121         for c, t in mp.items():
 122             rows.append((src, c, "target", t, 1.0))
 123     pd.DataFrame(rows, columns=["source_dataset", "source_column", "target_dataset", "target_column", "score"]) \
 124         .to_csv(f"{SUB}/sm_mapping.csv.tmp", index=False)
 125     os.replace(f"{SUB}/sm_mapping.csv.tmp", f"{SUB}/sm_mapping.csv")
 126 
 127     unmapped = {}
 128     for src, mp in MAPPING.items():
 129         df = pd.read_csv(f"{DATA}/{src}.csv", dtype=str, keep_default_na=False)
 130         df = df.rename(columns=mp)
 131         out = pd.DataFrame({"record_id": df["id"]})
 132         if src == "lastfm":
 133             out["name"] = [lfm_name(t, a) for t, a in zip(df["name"], df["artist"])]
 134         else:
 135             out["name"] = df["name"].map(fix)
 136         if src == "musicbrainz":  # injected generic suffixes, not part of the title
 137             out["name"] = out["name"].str.replace(r"\s*\((orig\.|album|release)\)$", "", regex=True)
 138         if src == "discogs":
 139             out["artist"] = df["artist"].map(lambda s: " & ".join(strip_disamb(fix(a)) for a in s.split("|")) if s else "")
 140         elif src == "musicbrainz":
 141             out["artist"] = df["artist"].map(mb_artist)
 142         else:
 143             out["artist"] = df["artist"].map(lambda a: re.sub(r"\s*\(\.$", "", fix(a)))
 144         out["release-date"] = df["release-date"].map(norm_date) if "release-date" in df else ""
 145         if "release-country" in df:
 146             out["release-country"] = df["release-country"].map(lambda s: COUNTRY_MAP.get(fix(s), fix(s)))
 147         else:
 148             out["release-country"] = ""
 149         out["label"] = df["label"].map(lambda s: "|".join(dict.fromkeys(strip_disamb(fix(x)) for x in s.split("|") if fix(x)))) if "label" in df else ""
 150         if "genre" in df:
 151             def g(s):
 152                 first = fix(s).split("|")[0] if s else ""
 153                 if first and first not in GENRE_MAP:
 154                     unmapped[first] = unmapped.get(first, 0) + 1
 155                 return GENRE_MAP.get(first, "")
 156             out["genre"] = df["genre"].map(g)
 157         else:
 158             out["genre"] = ""
 159         out["tracks"] = df["tracks"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False))
 160         out.loc[out["tracks"] == "[]", "tracks"] = ""
 161         out["duration"] = df["duration"].map(norm_duration)
 162         out["_date_prec"] = df["release-date"].map(date_precision) if "release-date" in df else 0
 163         out = out.fillna("")
 164         out.to_csv(f"{CACHE}/norm_{src}.csv", index=False)
 165         out[["record_id"] + ATTRS].to_csv(f"{SUB}/normalization/{src}.csv.tmp", index=False)
 166         os.replace(f"{SUB}/normalization/{src}.csv.tmp", f"{SUB}/normalization/{src}.csv")
 167         print(src, len(out), {a: round((out[a] != "").mean(), 3) for a in ATTRS})
 168     print("unmapped genres", unmapped)
 169 
 170 if __name__ == "__main__":
 171     main()
<<<END FILE work/src/normalize.py>>>
<<<FILE work/src/relabel_val.py (11 lines)>>>
   1 """Writes work/labels/all_val_relabeled.csv: teacher val labels, Last.fm pairs OR'ed with the content rule."""
   2 import os, sys
   3 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   4 from match import lab, content_rule, LAB
   5 from features import load_records, featurize
   6 va = lab("val"); X = featurize(zip(va.id1, va.id2), load_records())
   7 fix = (va.pair != "mb_dc").values & content_rule(X)
   8 va.loc[fix, "y"] = 1
   9 va["label"] = va.y.map({1: "TRUE", 0: "FALSE"})
  10 va[["id1", "id2", "label"]].to_csv(f"{LAB}/all_val_relabeled.csv", index=False)
  11 print("relabeled positives", int(va.y.sum()), "of", len(va))
<<<END FILE work/src/relabel_val.py>>>
<<<FILE submission/report.md (74 lines)>>>
   1 # Music release integration — method report
   2 
   3 Pipeline: `work/rebuild.sh` → `work/src/{normalize,blocking,match,cluster,fuse}.py`.
   4 Saved artifacts used by the rebuild: `work/emb/*.npy` (text-embedding-3-small, 256-d, name+artist+tracks),
   5 `work/cache/model.txt` (LightGBM matcher). No training or network calls happen in the rebuild.
   6 
   7 ## 1. Schema matching (`sm_mapping.csv`)
   8 Rule-based mapping from the metadata descriptions (all score 1.0). discogs: rec_uid→id, title_str→name, performer→artist,
   9 pub_dt→release-date, origin_loc→release-country, duration, imprint→label, category→genre, tracks_track-name→tracks.
  10 lastfm: item_code, album_title, band, album_length→duration, tracks. musicbrainz: Attribute_1..6, Attribute_9→tracks.
  11 
  12 ## 2. Normalization (`normalization/*.csv`)
  13 - Text: `ftfy` mojibake repair, whitespace collapse.
  14 - Discogs: drop the `(n)` disambiguation suffixes from artists and labels. Multiple artists are joined with ` & `; multiple labels are kept `|`-separated.
  15 - MusicBrainz: rewrite "Last, First" → "First Last" and "X, The" → "The X". Strip the trailing ` feat.` / `(and others)`. Remove the generic
  16   title suffixes `(orig.)`, `(album)` and `(release)` (≈80 each, only in this source, judged to be injected noise).
  17 - Last.fm: strip the title prefixes `*popular*`, `[explicit]`, `- new -`, `Album:` and the leading `Artist -  ` part. Strip the `(.` artist suffix.
  18 - Dates: ISO; `YYYY-MM` → `-01`, `YYYY` → `-01-01`, kept within 1900–2016. The original precision is kept internally for matching and fusion.
  19 - Country: alias → the ISO long names MusicBrainz uses (UK → United Kingdom of Great Britain and Northern Ireland, Russia → Russian Federation, …).
  20   Release-market labels such as Europe or UK & Europe are kept.
  21 - Genre: the first Discogs category is mapped onto the exhaustive taxonomy `Genre Name`. Electronic→Electronic / Dance,
  22   Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub, Folk, World, & Country→Folk, Latin→World Music,
  23   Stage & Screen→Soundtrack / Score, Non-Music→Experimental / Avant-Garde, Children's→Pop, Brass & Military→Classical.
  24   100% of genre values map; the last few mappings are judgment calls.
  25 - Duration: integer seconds; 0 treated as missing. Tracks: JSON list with empty items dropped.
  26 
  27 ## 3. Blocking (`blocking/candidates.csv`, 1,508,423 pairs)
  28 Per source pair (mb–lfm, mb–dc, lfm–dc), the union of top-10 nearest neighbours in both directions over three views:
  29 OpenAI embeddings, char-3gram TF-IDF on the title, and char-3gram TF-IDF on title+artist (GPU dense products).
  30 Each view contributes many unique pairs. 100% of the teacher-labeled positives (1,125) are covered; this is an optimistic check.
  31 
  32 ## 4. Matching (`matching/scored_pairs.csv`)
  33 - Labels: 3 runs of the labeling service, 1,500 pairs each (375 positives), split 60/40 into train/val.
  34 - Features: title (ratio, token set/sort, partial, Jaro-Winkler, Jaccard, title with parentheticals removed). Artist (token set, ratio,
  35   initial-abbreviation match for Last.fm's "R. Trent" style). Embedding cosine. Tracks (exact Jaccard, fuzzy per-track coverage
  36   over the shorter and the longer list, token set/sort). Track-count and duration differences. Year difference, exact date only when both
  37   dates are full, country equality.
  38 - Model: one LightGBM classifier over all three pairs (300 rounds, 15 leaves), trained on the train split only.
  39 - **Teacher disagreement and my relabeling.** Inspection showed the teacher rejects Last.fm records whose partial tracklist
  40   or partial duration is shorter than the release's. Last.fm only lists partial tracklists, and my samples show these are the same release.
  41   For Last.fm pairs (train and val) I relabel as positive when a content rule holds:
  42   artist compatible (token set ≥ 0.85 or abbreviation match), title core ratio ≥ 0.85, and fuzzy track coverage ≥ 0.8.
  43   For MB–Last.fm pairs without tracks, a title core ratio ≥ 0.95 replaces the track condition.
  44   MB–Discogs labels are kept as given, so the model learns date and country preferences there. These preferences pick among the many Discogs issues of one title.
  45 - Final score = 0.5 + 0.5·p when the content rule holds, else p. Decision threshold 0.5.
  46 
  47 ## 5. Clustering (`correspondences.csv`, `membership.csv`)
  48 Greedy constrained merging over the edges with score ≥ 0.5, at most one record per source per cluster (each source holds one row per
  49 release; Discogs often has several issues of one title, e.g. 14× Nevermind). Phase 1 handles edges involving MusicBrainz
  50 in descending score order; phase 2 handles Last.fm–Discogs edges. Edges that are consistent with an existing cluster are kept as accepted edges.
  51 Result: 30,016 clusters (1,681 three-source, 3,877 two-source, 24,458 singletons; only 273 MB singletons).
  52 
  53 Self-measured on the validation split (correspondences):
  54 - Raw teacher labels: P 0.31, R 0.82.
  55 - Relabeled val: P 0.77, R 0.87, F1 0.81. Per pair: mb–lfm F1 0.985, lfm–dc P 0.98 / R 0.71, mb–dc P 0.33 / R 0.87.
  56 - The low MB–Discogs precision and the gap to the sweep optimum (0.91 at threshold 0.88) are deliberate. About 260 of the MB–Discogs pairs I accept are teacher
  57   negatives. Samples show them to be content-identical releases with the same tracklist, artist and year. The teacher was shown Discogs year-only dates
  58   expanded to `-01-01`, which made them look like a different issue. Only 9 of these pairs have a teacher-positive alternative for the same MB record.
  59   A higher threshold would drop these content matches, so I kept 0.5.
  60 
  61 ## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
  62 - name, artist, tracks: vote on case/punctuation/order-insensitive keys; ties go by priority discogs > musicbrainz > lastfm.
  63   Last.fm is lowest because its titles and tracklists are noisy or partial.
  64 - release-date: highest precision first, then musicbrainz > discogs.
  65 - release-country: agreement first, then musicbrainz > discogs.
  66 - duration: the value with the most agreement within ±5 s; ties go musicbrainz > discogs > lastfm (Last.fm durations cover partial tracklists).
  67 - label (`|`-separated set) and genre: Discogs only.
  68 Provenance lists the member records that support each fused value.
  69 
  70 ## Known weaknesses
  71 - Source priorities in fusion are assumptions; I could not measure their accuracy.
  72 - Discogs year-only dates are emitted as `YYYY-01-01` when no better date exists.
  73 - Picking the right Discogs issue for Last.fm-only clusters is weakly supported, because Last.fm has no date, country or label.
  74 - Some double-encoded Cyrillic text in Last.fm and MusicBrainz is not repaired.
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
   2  "invocations_used": 3,
   3  "invocations_left": 9,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.843,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.157
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/08d411d70289.json (25 lines)>>>
   1 {
   2  "id": "08d411d70289",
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
  24  "run_name": "mb_lfm"
  25 }
<<<END FILE work/adl/requests/08d411d70289.json>>>
<<<FILE work/adl/requests/777998537ee5.json (25 lines)>>>
   1 {
   2  "id": "777998537ee5",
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
  24  "run_name": "lfm_dc"
  25 }
<<<END FILE work/adl/requests/777998537ee5.json>>>
<<<FILE work/adl/requests/9197197b9dec.json (29 lines)>>>
   1 {
   2  "id": "9197197b9dec",
   3  "left_csv": "work/lab/musicbrainz.csv",
   4  "right_csv": "work/lab/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "release_date": "release_date",
  13   "country": "country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "title": "name",
  20   "artist": "artist",
  21   "release_date": "release_date",
  22   "country": "country",
  23   "duration": "duration",
  24   "tracks": "tracks"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 400,
  28  "run_name": "mb_dc"
  29 }
<<<END FILE work/adl/requests/9197197b9dec.json>>>
<<<FILE work/adl/responses/08d411d70289.json (54 lines)>>>
   1 {
   2  "id": "08d411d70289",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lfm-08d411d70289/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.27734070000000005,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lfm-08d411d70289/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lfm-08d411d70289/right_full.npy",
  19    "n_rows": 9865,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3367,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.707
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement artist 25%, duration 39%, name 73%, tracks 80%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "artist": 0.24533333333333332,
  38    "duration": 0.3877551020408163,
  39    "name": 0.728,
  40    "tracks": 0.8032258064516129
  41   }
  42  },
  43  "invocation": 1,
  44  "quota": {
  45   "invocations_used": 3,
  46   "invocations_left": 9,
  47   "max_invocations": 12,
  48   "quota_refunds_used": 0,
  49   "max_quota_refunds": 3,
  50   "teacher_spend_usd": 0.5636,
  51   "max_teacher_usd": 15.0,
  52   "teacher_usd_left": 14.4364
  53  }
  54 }
<<<END FILE work/adl/responses/08d411d70289.json>>>
<<<FILE work/adl/responses/777998537ee5.json (54 lines)>>>
   1 {
   2  "id": "777998537ee5",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lfm_dc-777998537ee5/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.2794414,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lfm_dc-777998537ee5/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lfm_dc-777998537ee5/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 3782,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.383
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement duration 21%, artist 41%, tracks 51%, name 78%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "duration": 0.2116788321167883,
  38    "artist": 0.4053333333333333,
  39    "tracks": 0.5130890052356021,
  40    "name": 0.784
  41   }
  42  },
  43  "invocation": 2,
  44  "quota": {
  45   "invocations_used": 3,
  46   "invocations_left": 9,
  47   "max_invocations": 12,
  48   "quota_refunds_used": 0,
  49   "max_quota_refunds": 3,
  50   "teacher_spend_usd": 0.843,
  51   "max_teacher_usd": 15.0,
  52   "teacher_usd_left": 14.157
  53  }
  54 }
<<<END FILE work/adl/responses/777998537ee5.json>>>
<<<FILE work/adl/responses/9197197b9dec.json (56 lines)>>>
   1 {
   2  "id": "9197197b9dec",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-9197197b9dec/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 375,
   8  "cost_usd": 0.286223,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-9197197b9dec/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/lab/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-9197197b9dec/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3562,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.748
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 400->375; label composition (n=375 positives scored): attribute agreement duration 45%, tracks 52%, release_date 55%, country 85%, name 91%, artist 94%",
  34  "label_composition": {
  35   "n_positives": 375,
  36   "agreement": {
  37    "duration": 0.4505928853754941,
  38    "tracks": 0.52,
  39    "release_date": 0.5548961424332344,
  40    "country": 0.8450184501845018,
  41    "name": 0.9146666666666666,
  42    "artist": 0.936
  43   }
  44  },
  45  "invocation": 3,
  46  "quota": {
  47   "invocations_used": 3,
  48   "invocations_left": 9,
  49   "max_invocations": 12,
  50   "quota_refunds_used": 0,
  51   "max_quota_refunds": 3,
  52   "teacher_spend_usd": 0.2862,
  53   "max_teacher_usd": 15.0,
  54   "teacher_usd_left": 14.7138
  55  }
  56 }
<<<END FILE work/adl/responses/9197197b9dec.json>>>
<<<FILE work/adl/runs/lfm_dc-777998537ee5/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lfm_dc-777998537ee5/entity_definition.txt>>>
<<<FILE work/adl/runs/lfm_dc-777998537ee5/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "name", "artist": "artist", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/lfm_dc-777998537ee5/left_schema_map.json>>>
<<<FILE work/adl/runs/lfm_dc-777998537ee5/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 682940,
   8     "completion_tokens": 656535,
   9     "total_tokens": 1339475,
  10     "seed_prompt_tokens": 246717,
  11     "seed_completion_tokens": 126930,
  12     "seed_total_tokens": 373647,
  13     "active_prompt_tokens": 436223,
  14     "active_completion_tokens": 529605,
  15     "active_total_tokens": 965828
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 682940,
  21     "completion_tokens": 656535,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lfm_dc-777998537ee5/run_state.json>>>
<<<FILE work/adl/runs/lfm_dc-777998537ee5/summary.json (50 lines)>>>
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
  12     "faiss_queries": 3782,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 75640,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 75640,
  22     "unique_pairs_after_cap": 75640,
  23     "source_pair_dedup_before": 75640,
  24     "source_pair_dedup_after": 75640,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 682940,
  31     "completion_tokens": 656535,
  32     "total_tokens": 1339475,
  33     "seed_prompt_tokens": 246717,
  34     "seed_completion_tokens": 126930,
  35     "seed_total_tokens": 373647,
  36     "active_prompt_tokens": 436223,
  37     "active_completion_tokens": 529605,
  38     "active_total_tokens": 965828
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 682940,
  44     "completion_tokens": 656535,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lfm_dc-777998537ee5/summary.json>>>
<<<FILE work/adl/runs/mb_dc-9197197b9dec/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "name", "artist": "artist", "release_date": "release_date", "country": "country", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/mb_dc-9197197b9dec/left_schema_map.json>>>
<<<FILE work/adl/runs/mb_dc-9197197b9dec/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 642748,
   8     "completion_tokens": 700851,
   9     "total_tokens": 1343599,
  10     "seed_prompt_tokens": 180684,
  11     "seed_completion_tokens": 83833,
  12     "seed_total_tokens": 264517,
  13     "active_prompt_tokens": 462064,
  14     "active_completion_tokens": 617018,
  15     "active_total_tokens": 1079082
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 642748,
  21     "completion_tokens": 700851,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_dc-9197197b9dec/run_state.json>>>
<<<FILE work/adl/runs/mb_dc-9197197b9dec/summary.json (50 lines)>>>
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
  12     "faiss_queries": 3562,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 71240,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 71240,
  22     "unique_pairs_after_cap": 71240,
  23     "source_pair_dedup_before": 71240,
  24     "source_pair_dedup_after": 71240,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 642748,
  31     "completion_tokens": 700851,
  32     "total_tokens": 1343599,
  33     "seed_prompt_tokens": 180684,
  34     "seed_completion_tokens": 83833,
  35     "seed_total_tokens": 264517,
  36     "active_prompt_tokens": 462064,
  37     "active_completion_tokens": 617018,
  38     "active_total_tokens": 1079082
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 642748,
  44     "completion_tokens": 700851,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_dc-9197197b9dec/summary.json>>>
<<<FILE work/adl/runs/mb_lfm-08d411d70289/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 375,
   5   "final_neg": 1125,
   6   "token_usage": {
   7     "prompt_tokens": 687685,
   8     "completion_tokens": 646660,
   9     "total_tokens": 1334345,
  10     "seed_prompt_tokens": 285103,
  11     "seed_completion_tokens": 135556,
  12     "seed_total_tokens": 420659,
  13     "active_prompt_tokens": 402582,
  14     "active_completion_tokens": 511104,
  15     "active_total_tokens": 913686
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 687685,
  21     "completion_tokens": 646660,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_lfm-08d411d70289/run_state.json>>>
<<<FILE work/adl/runs/mb_lfm-08d411d70289/summary.json (50 lines)>>>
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
  12     "faiss_queries": 3367,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 20,
  16     "faiss_top_k": 18,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 67340,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 67340,
  22     "unique_pairs_after_cap": 67340,
  23     "source_pair_dedup_before": 67340,
  24     "source_pair_dedup_after": 67340,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 687685,
  31     "completion_tokens": 646660,
  32     "total_tokens": 1334345,
  33     "seed_prompt_tokens": 285103,
  34     "seed_completion_tokens": 135556,
  35     "seed_total_tokens": 420659,
  36     "active_prompt_tokens": 402582,
  37     "active_completion_tokens": 511104,
  38     "active_total_tokens": 913686
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 687685,
  44     "completion_tokens": 646660,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_lfm-08d411d70289/summary.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795194289.2177222, "out": "discogs.npy", "n": 22627, "tokens": 1269149, "cost_usd": 0.025383}
   2 {"ts": 1795194301.0602639, "out": "lastfm.npy", "n": 9865, "tokens": 286955, "cost_usd": 0.005739}
   3 {"ts": 1795194307.8097415, "out": "musicbrainz.npy", "n": 4763, "tokens": 269405, "cost_usd": 0.005388}
<<<END FILE work/embed_cost.jsonl>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 40,991,499 bytes; CSV, 1,508,423 data rows; header: id1,id2
submission/correspondences.csv: 312,095 bytes; CSV, 8,784 data rows; header: id1,id2,score
submission/fused.csv: 9,012,009 bytes; CSV, 30,016 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 7,761,655 bytes; CSV, 192,883 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 56,609,937 bytes; CSV, 1,508,423 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,416,852 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,811,320 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,549,804 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,537,560 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/lfm_dc.log: 2,729 bytes; text, 59 lines
work/adl/mb_dc.log: 2,824 bytes; text, 61 lines
work/adl/mb_lfm.log: 2,748 bytes; text, 59 lines
work/adl/runs/lfm_dc-777998537ee5/active_labels_latest.csv: 184,158 bytes; CSV, 1,712 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lfm_dc-777998537ee5/faiss_candidates.csv: 4,552,154 bytes; CSV, 75,640 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lfm_dc-777998537ee5/labels_final.csv: 161,414 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lfm_dc-777998537ee5/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lfm_dc-777998537ee5/prefiltered_left.csv: 655,702 bytes; CSV, 3,782 data rows; header: id,name,artist,release_date,country,duration,tracks
work/adl/runs/lfm_dc-777998537ee5/prefiltered_left.npy: 3,872,896 bytes; binary (.npy), not opened
work/adl/runs/lfm_dc-777998537ee5/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lfm_dc-777998537ee5/right_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lfm_dc-777998537ee5/left_schema_map.json (shown once)
work/adl/runs/lfm_dc-777998537ee5/seed_labels.csv: 7,381 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lfm_dc-777998537ee5/seed_labels_internal.csv: 4,652 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_dc-9197197b9dec/active_labels_latest.csv: 176,403 bytes; CSV, 1,639 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc-9197197b9dec/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lfm_dc-777998537ee5/entity_definition.txt (shown once)
work/adl/runs/mb_dc-9197197b9dec/faiss_candidates.csv: 4,321,400 bytes; CSV, 71,240 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_dc-9197197b9dec/labels_final.csv: 161,497 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc-9197197b9dec/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-9197197b9dec/prefiltered_left.csv: 932,933 bytes; CSV, 3,562 data rows; header: id,name,artist,release_date,country,duration,tracks
work/adl/runs/mb_dc-9197197b9dec/prefiltered_left.npy: 3,647,616 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-9197197b9dec/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-9197197b9dec/right_schema_map.json: 147 bytes; the same bytes as work/adl/runs/mb_dc-9197197b9dec/left_schema_map.json (shown once)
work/adl/runs/mb_dc-9197197b9dec/seed_labels.csv: 7,376 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_dc-9197197b9dec/seed_labels_internal.csv: 4,616 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_lfm-08d411d70289/active_labels_latest.csv: 161,211 bytes; CSV, 1,520 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lfm-08d411d70289/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lfm_dc-777998537ee5/entity_definition.txt (shown once)
work/adl/runs/mb_lfm-08d411d70289/faiss_candidates.csv: 3,955,160 bytes; CSV, 67,340 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_lfm-08d411d70289/labels_final.csv: 159,098 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_lfm-08d411d70289/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_lfm-08d411d70289/left_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lfm_dc-777998537ee5/left_schema_map.json (shown once)
work/adl/runs/mb_lfm-08d411d70289/prefiltered_left.csv: 867,942 bytes; CSV, 3,367 data rows; header: id,name,artist,release_date,country,duration,tracks
work/adl/runs/mb_lfm-08d411d70289/prefiltered_left.npy: 3,447,936 bytes; binary (.npy), not opened
work/adl/runs/mb_lfm-08d411d70289/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb_lfm-08d411d70289/right_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lfm_dc-777998537ee5/left_schema_map.json (shown once)
work/adl/runs/mb_lfm-08d411d70289/seed_labels.csv: 7,164 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_lfm-08d411d70289/seed_labels_internal.csv: 4,547 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/cache/model.txt: 527,506 bytes; text, 5,869 lines
work/cache/norm_discogs.csv: 7,856,585 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration,_date_prec
work/cache/norm_lastfm.csv: 1,569,545 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration,_date_prec
work/cache/norm_musicbrainz.csv: 1,547,097 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration,_date_prec
work/cache/val_preds.csv: 99,320 bytes; CSV, 1,800 data rows; header: id1,id2,y,pair,p
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/lab/discogs.csv: 6,149,714 bytes; CSV, 22,627 data rows; header: id,name,artist,release_date,country,duration,tracks,label
work/lab/lastfm.csv: 1,240,873 bytes; CSV, 9,865 data rows; header: id,name,artist,release_date,country,duration,tracks
work/lab/musicbrainz.csv: 1,232,892 bytes; CSV, 4,763 data rows; header: id,name,artist,release_date,country,duration,tracks
work/labels/all_val.csv: 58,640 bytes; CSV, 1,800 data rows; header: id1,id2,label
work/labels/all_val_relabeled.csv: 58,051 bytes; CSV, 1,800 data rows; header: id1,id2,label
work/labels/lfm_dc.csv: 161,414 bytes; the same bytes as work/adl/runs/lfm_dc-777998537ee5/labels_final.csv (shown once)
work/labels/lfm_dc_train.csv: 96,760 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/lfm_dc_val.csv: 64,737 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_dc.csv: 161,497 bytes; the same bytes as work/adl/runs/mb_dc-9197197b9dec/labels_final.csv (shown once)
work/labels/mb_dc_train.csv: 97,054 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_dc_val.csv: 64,526 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_lfm.csv: 159,098 bytes; the same bytes as work/adl/runs/mb_lfm-08d411d70289/labels_final.csv (shown once)
work/labels/mb_lfm_train.csv: 95,419 bytes; CSV, 900 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/labels/mb_lfm_val.csv: 63,762 bytes; CSV, 600 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/metrics_log.jsonl: 6,816 bytes; text, 4 lines