The files of workspace/work/ and workspace/submission/ as the run left them (29 files; pylibs/, bin/ and __pycache__/ left out). 12 files follow in full, each line with its number; then one line of facts per other file (17).
<<<FILE work/rebuild.sh (12 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from task inputs + scripts.
   3 set -euo pipefail
   4 cd "$(dirname "$0")"
   5 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 export PYTHONPATH="$(pwd)/pylibs:${PYTHONPATH:-}"
   7 $PY s1_normalize.py
   8 $PY s2_block.py
   9 $PY s3_features.py > /dev/null
  10 $PY s4_match.py
  11 $PY s5_fuse.py
  12 cp report.md ../submission/report.md
<<<END FILE work/rebuild.sh>>>
<<<FILE work/common.py (181 lines)>>>
   1 """Shared helpers: paths, loading, normalization rules, string keys."""
   2 import ast
   3 import json
   4 import os
   5 import re
   6 import unicodedata
   7 
   8 import ftfy
   9 import pandas as pd
  10 
  11 WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  12 DATA = os.path.join(WS, "task", "input", "data")
  13 SUB = os.path.join(WS, "submission")
  14 CACHE = os.path.join(WS, "work", "cache")
  15 SOURCES = ["discogs", "lastfm", "musicbrainz"]
  16 ATTRS = ["name", "artist", "release-date", "release-country", "label",
  17          "genre", "tracks", "duration"]
  18 
  19 COLMAP = {
  20     "discogs": {"rec_uid": "id", "title_str": "name", "performer": "artist",
  21                 "pub_dt": "release-date", "origin_loc": "release-country",
  22                 "duration": "duration", "imprint": "label", "category": "genre",
  23                 "tracks_track-name": "tracks"},
  24     "lastfm": {"item_code": "id", "album_title": "name", "band": "artist",
  25                "album_length": "duration", "tracks_track-name": "tracks"},
  26     "musicbrainz": {"Attribute_1": "id", "Attribute_2": "name",
  27                     "Attribute_3": "artist", "Attribute_4": "release-date",
  28                     "Attribute_5": "release-country", "Attribute_6": "duration",
  29                     "Attribute_9": "tracks"},
  30 }
  31 
  32 
  33 def write_csv(df, path):
  34     os.makedirs(os.path.dirname(path), exist_ok=True)
  35     df.to_csv(path + ".tmp", index=False)
  36     os.replace(path + ".tmp", path)
  37 
  38 
  39 def load_raw(src):
  40     return pd.read_csv(os.path.join(DATA, src + ".csv"), dtype=str,
  41                        keep_default_na=False)
  42 
  43 
  44 def fix(s):
  45     s = ftfy.fix_text(s or "")
  46     return re.sub(r"\s+", " ", s).strip()
  47 
  48 
  49 # ---------------------------------------------------------------- countries
  50 COUNTRY = {
  51     "UK": "United Kingdom of Great Britain and Northern Ireland",
  52     "Russia": "Russian Federation",
  53     "South Korea": "Korea, Republic of",
  54     "Bosnia & Herzegovina": "Bosnia and Herzegovina",
  55     "Bolivia": "Bolivia, Plurinational State of",
  56 }
  57 
  58 # ---------------------------------------------------------------- genres
  59 GENRE = {
  60     "Rock": "Rock", "Electronic": "Electronic / Dance", "Pop": "Pop",
  61     "Funk / Soul": "R&B / Soul", "Folk, World, & Country": "Folk",
  62     "Hip Hop": "Hip Hop / Rap", "Jazz": "Jazz", "Reggae": "Reggae / Dub",
  63     "Classical": "Classical", "Stage & Screen": "Soundtrack / Score",
  64     "Blues": "Blues", "Latin": "World Music", "Children's": "Pop",
  65     "Brass & Military": "Classical", "Non-Music": "",
  66 }
  67 
  68 
  69 def norm_genre(cat):
  70     for g in (cat or "").split("|"):
  71         g = GENRE.get(g.strip(), "")
  72         if g:
  73             return g
  74     return ""
  75 
  76 
  77 def norm_date(s):
  78     s = (s or "").strip()
  79     if re.fullmatch(r"\d{4}", s):
  80         s = s + "-01-01"
  81     elif re.fullmatch(r"\d{4}-\d{2}", s):
  82         s = s + "-01"
  83     if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
  84         return ""
  85     if not ("1900-01-01" <= s <= "2016-12-31"):
  86         return ""
  87     return s
  88 
  89 
  90 def norm_duration(s):
  91     try:
  92         v = int(float(s))
  93     except (TypeError, ValueError):
  94         return ""
  95     return str(v) if 1 <= v <= 86400 else ""
  96 
  97 
  98 def parse_tracks(s):
  99     try:
 100         t = ast.literal_eval(s) if s else []
 101     except (ValueError, SyntaxError):
 102         t = []
 103     return [fix(str(x)) for x in t if str(x).strip()]
 104 
 105 
 106 DISC_SUFFIX = re.compile(r"\s*\(\d+\)$")
 107 
 108 
 109 def norm_artist_discogs(s):
 110     parts = [DISC_SUFFIX.sub("", fix(p)) for p in (s or "").split("|")]
 111     return ", ".join(p for p in parts if p)
 112 
 113 
 114 def norm_artist_mb(s):
 115     s = fix(s)
 116     s = re.sub(r"\s*\(and others\)$", "", s)
 117     m = re.fullmatch(r"([^,]+), (The|A|An|Die|Les|Le|La|Los|El|Il)", s)
 118     if m:
 119         return f"{m.group(2)} {m.group(1)}"
 120     m = re.fullmatch(r"([^,]+), ([^,]+)", s)
 121     if m:  # "Garnier, Laurent" -> "Laurent Garnier"
 122         return f"{m.group(2)} {m.group(1)}"
 123     return s
 124 
 125 
 126 LFM_PREFIX = re.compile(r"^(album:\s*|\*popular\*\s*|\[explicit\]\s*|- new -\s*)",
 127                         re.I)
 128 
 129 
 130 def norm_title_lastfm(title, artist):
 131     t = fix(title)
 132     for _ in range(3):
 133         t = LFM_PREFIX.sub("", t).strip()
 134     a = fix(artist)
 135     if a and t.lower().startswith(a.lower() + " - "):
 136         t = t[len(a) + 3:].strip()
 137     return t
 138 
 139 
 140 def normalize(src):
 141     raw = load_raw(src).rename(columns=COLMAP[src])
 142     out = pd.DataFrame({"record_id": raw["id"]})
 143     if src == "discogs":
 144         out["name"] = raw["name"].map(fix)
 145         out["artist"] = raw["artist"].map(norm_artist_discogs)
 146     elif src == "musicbrainz":
 147         out["name"] = raw["name"].map(
 148             lambda t: re.sub(r"\s*\((orig\.|album|release)\)$", "", fix(t)))
 149         out["artist"] = raw["artist"].map(norm_artist_mb)
 150     else:
 151         out["name"] = [norm_title_lastfm(t, a) for t, a in
 152                        zip(raw["name"], raw["artist"])]
 153         out["artist"] = raw["artist"].map(fix)
 154     out["release-date"] = raw["release-date"].map(norm_date) \
 155         if "release-date" in raw else ""
 156     out["release-country"] = raw["release-country"].map(
 157         lambda c: COUNTRY.get(fix(c), fix(c))) if "release-country" in raw else ""
 158     out["label"] = raw["label"].map(
 159         lambda s: "|".join(fix(x) for x in s.split("|") if fix(x))) \
 160         if "label" in raw else ""
 161     out["genre"] = raw["genre"].map(norm_genre) if "genre" in raw else ""
 162     tr = raw["tracks"].map(parse_tracks)
 163     out["tracks"] = [json.dumps(t, ensure_ascii=False) if t else "" for t in tr]
 164     out["duration"] = raw["duration"].map(norm_duration)
 165     return out
 166 
 167 
 168 # ---------------------------------------------------------------- keys
 169 def strip_acc(s):
 170     return "".join(c for c in unicodedata.normalize("NFKD", s)
 171                    if not unicodedata.combining(c))
 172 
 173 
 174 def key(s):
 175     s = strip_acc((s or "").lower()).replace("&", " and ")
 176     s = re.sub(r"[^\w\s]", " ", s)
 177     return re.sub(r"\s+", " ", s).strip()
 178 
 179 
 180 def toks(s):
 181     return key(s).split()
<<<END FILE work/common.py>>>
<<<FILE work/features.py (92 lines)>>>
   1 """Pairwise comparison features."""
   2 import json
   3 import re
   4 import numpy as np
   5 from rapidfuzz import fuzz
   6 from unidecode import unidecode
   7 from common import key, toks
   8 
   9 STOP = {"the", "a", "an", "and", "of", "various"}
  10 
  11 
  12 def title_core(s):
  13     s = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", s or "")
  14     return key(s)
  15 
  16 
  17 def artist_sim(a, b):
  18     """symmetric token match allowing initials ('R.' ~ 'Ron', 'o.' ~ 'of')."""
  19     def tk(s):
  20         s = unidecode(s or "").replace("&", " and ")
  21         s = re.sub(r"\(\d+\)|\(and others\)", " ", s)
  22         return [t for t in re.findall(r"\w+\.?", s.lower()) if t not in ("and", "the")]
  23     ta, tb = tk(a), tk(b)
  24     la, lb = (a or "").lower(), (b or "").lower()
  25     if "the" in re.findall(r"\w+", lb):
  26         ta = [t for t in ta if t != "t."]
  27     if "the" in re.findall(r"\w+", la):
  28         tb = [t for t in tb if t != "t."]
  29     if not ta or not tb:
  30         return 0.0
  31 
  32     def cover(x, y):
  33         hit = full = 0
  34         for t in x:
  35             if t.endswith("."):
  36                 p = t[:-1]
  37                 ok = any(u.rstrip(".").startswith(p) for u in y)
  38             else:
  39                 ex = any(not u.endswith(".") and (u == t or fuzz.ratio(t, u) >= 85) for u in y)
  40                 ok = ex or any(u.endswith(".") and t.startswith(u[:-1]) for u in y)
  41                 full += ex
  42             hit += ok
  43         return hit / len(x), full
  44     (ca, fa), (cb, fb) = cover(ta, tb), cover(tb, ta)
  45     sim = 0.5 * (ca + cb)
  46     has_full = any(not t.endswith(".") for t in ta) and any(not t.endswith(".") for t in tb)
  47     if has_full and fa == 0 and fb == 0:
  48         sim *= 0.3
  49     return sim
  50 
  51 
  52 def track_keys(t):
  53     return [key(x) for x in json.loads(t)] if t else []
  54 
  55 
  56 def track_sim(ka, kb):
  57     if not ka or not kb:
  58         return np.nan, np.nan, np.nan
  59     if len(ka) > len(kb):
  60         ka, kb = kb, ka
  61     sb = list(kb)
  62     hit = 0
  63     for x in ka:
  64         hit += any(fuzz.ratio(x, y) >= 85 or fuzz.token_set_ratio(x, y) >= 95 for y in sb)
  65     cnt = min(len(ka), len(kb)) / max(len(ka), len(kb))
  66     return hit / max(len(ka), len(kb)), cnt, hit / len(ka)
  67 
  68 
  69 def num(x):
  70     return float(x) if x not in ("", None) else np.nan
  71 
  72 
  73 def pair_features(r1, r2):
  74     t1, t2 = key(r1["name"]), key(r2["name"])
  75     c1, c2 = title_core(r1["name"]), title_core(r2["name"])
  76     f = {}
  77     f["t_ratio"] = fuzz.ratio(t1, t2) / 100
  78     f["t_tset"] = fuzz.token_set_ratio(t1, t2) / 100
  79     f["t_core"] = fuzz.ratio(c1, c2) / 100 if c1 and c2 else f["t_ratio"]
  80     f["t_eq"] = float(t1 == t2 or (c1 == c2 and c1 != ""))
  81     f["a_sim"] = artist_sim(r1["artist"], r2["artist"])
  82     f["a_ratio"] = fuzz.token_sort_ratio(key(unidecode(r1["artist"])), key(unidecode(r2["artist"]))) / 100
  83     f["tr_sim"], f["tr_cnt"], f["tr_cont"] = track_sim(r1["_tk"], r2["_tk"])
  84     f["tr_n1"], f["tr_n2"] = len(r1["_tk"]), len(r2["_tk"])
  85     d1, d2 = num(r1["duration"]), num(r2["duration"])
  86     f["dur_rel"] = abs(d1 - d2) / max(d1, d2) if d1 == d1 and d2 == d2 else np.nan
  87     y1, y2 = r1["release-date"], r2["release-date"]
  88     f["date_eq"] = float(y1 == y2) if y1 and y2 else np.nan
  89     f["year_diff"] = abs(int(y1[:4]) - int(y2[:4])) if y1 and y2 else np.nan
  90     k1, k2 = r1["release-country"], r2["release-country"]
  91     f["cty_eq"] = float(k1 == k2) if k1 and k2 else np.nan
  92     return f
<<<END FILE work/features.py>>>
<<<FILE work/inspect_pairs.py (9 lines)>>>
   1 import sys, pandas as pd
   2 R = pd.concat([pd.read_pickle(f'cache/norm_{s}.pkl').set_index('record_id') for s in ['discogs','lastfm','musicbrainz']])
   3 F = pd.read_pickle('cache/scored.pkl')
   4 lo, hi, n, seed = float(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
   5 x = F[(F.score >= lo) & (F.score < hi)]
   6 if len(sys.argv) > 5: x = x[x.id1.str[:3] + '-' + x.id2.str[:3] == sys.argv[5]]
   7 for _, r in x.sample(min(n, len(x)), random_state=seed).iterrows():
   8     a, b = R.loc[r.id1], R.loc[r.id2]
   9     print(f"{r.score:.2f} {a['name'][:38]} / {a.artist[:18]} || {b['name'][:38]} / {b.artist[:18]} | tr {r.tr_sim:.2f} {r.tr_cont:.2f} n{r.tr_n1}/{r.tr_n2} d{r.dur_rel:.2f} {a['release-date']} {b['release-date']}")
<<<END FILE work/inspect_pairs.py>>>
<<<FILE work/s1_normalize.py (18 lines)>>>
   1 """Stage 1: schema mapping + per-source normalization."""
   2 import os
   3 import pandas as pd
   4 from common import COLMAP, SOURCES, SUB, CACHE, ATTRS, normalize, write_csv
   5 
   6 rows = []
   7 for src, cm in COLMAP.items():
   8     for col, tgt in cm.items():
   9         rows.append((src, col, "music_release", tgt, 1.0))
  10 write_csv(pd.DataFrame(rows, columns=["source_dataset", "source_column",
  11                                       "target_dataset", "target_column", "score"]),
  12           os.path.join(SUB, "sm_mapping.csv"))
  13 os.makedirs(CACHE, exist_ok=True)
  14 for src in SOURCES:
  15     n = normalize(src)[["record_id"] + ATTRS]
  16     write_csv(n, os.path.join(SUB, "normalization", src + ".csv"))
  17     n.to_pickle(os.path.join(CACHE, f"norm_{src}.pkl"))
  18     print(src, len(n), (n != "").mean().round(3).to_dict())
<<<END FILE work/s1_normalize.py>>>
<<<FILE work/s2_block.py (60 lines)>>>
   1 """Stage 2: blocking. TF-IDF top-k neighbours on several views, per source pair."""
   2 import json
   3 import os
   4 import numpy as np
   5 import pandas as pd
   6 from sklearn.feature_extraction.text import TfidfVectorizer
   7 from common import SOURCES, SUB, CACHE, key, write_csv
   8 
   9 N = {s: pd.read_pickle(os.path.join(CACHE, f"norm_{s}.pkl")) for s in SOURCES}
  10 
  11 
  12 def tracks_text(t):
  13     return " ".join(key(x) for x in json.loads(t)) if t else ""
  14 
  15 
  16 VIEWS = {
  17     "title": lambda df: df["name"].map(key),
  18     "title_artist": lambda df: (df["name"] + " " + df["artist"]).map(key),
  19     "tracks": lambda df: df["tracks"].map(tracks_text),
  20 }
  21 K = {"title": 10, "title_artist": 10, "tracks": 5}
  22 PAIRS = [("discogs", "lastfm"), ("discogs", "musicbrainz"), ("lastfm", "musicbrainz")]
  23 
  24 
  25 def topk(A, B, k, minsim=0.2):
  26     """for every row of B (smaller side) return top-k rows of A"""
  27     out = []
  28     for st in range(0, B.shape[0], 2000):
  29         S = (B[st:st + 2000] @ A.T).toarray()
  30         idx = np.argpartition(-S, k, axis=1)[:, :k]
  31         for r in range(S.shape[0]):
  32             for c in idx[r]:
  33                 if S[r, c] >= minsim:
  34                     out.append((c, st + r))
  35     return out
  36 
  37 
  38 cands = set()
  39 for a, b in PAIRS:
  40     for v, f in VIEWS.items():
  41         ta, tb = f(N[a]), f(N[b])
  42         an = "char_wb" if v != "tracks" else "word"
  43         vec = TfidfVectorizer(analyzer=an, ngram_range=(3, 3) if an == "char_wb" else (1, 2),
  44                               min_df=1, sublinear_tf=True)
  45         vec.fit(pd.concat([ta, tb]))
  46         A, B = vec.transform(ta), vec.transform(tb)
  47         ida, idb = N[a].record_id.values, N[b].record_id.values
  48         empt_a = (ta == "").values; empt_b = (tb == "").values
  49         for i, j in topk(A, B, K[v]):
  50             if not empt_a[i] and not empt_b[j]:
  51                 cands.add((ida[i], idb[j]))
  52         # also reverse direction for title view (small side neighbours of big side)
  53         if v == "title":
  54             for j, i in topk(B, A, 3, 0.5):
  55                 cands.add((ida[i], idb[j]))
  56     print(a, b, sum(1 for x in cands if x[0].startswith(a[:4].replace('last','last')) ), flush=True)
  57 c = pd.DataFrame(sorted(cands), columns=["id1", "id2"])
  58 write_csv(c, os.path.join(SUB, "blocking", "candidates.csv"))
  59 c.to_pickle(os.path.join(CACHE, "cands.pkl"))
  60 print(len(c))
<<<END FILE work/s2_block.py>>>
<<<FILE work/s3_features.py (14 lines)>>>
   1 import os, pandas as pd
   2 from common import SOURCES, CACHE
   3 from features import pair_features, track_keys
   4 N = {}
   5 for s in SOURCES:
   6     d = pd.read_pickle(os.path.join(CACHE, f"norm_{s}.pkl"))
   7     d["_tk"] = d["tracks"].map(track_keys)
   8     N[s] = d.set_index("record_id").to_dict("index")
   9 rec = {k: v for s in SOURCES for k, v in N[s].items()}
  10 c = pd.read_pickle(os.path.join(CACHE, "cands.pkl"))
  11 F = pd.DataFrame([pair_features(rec[a], rec[b]) for a, b in zip(c.id1, c.id2)])
  12 F = pd.concat([c.reset_index(drop=True), F], axis=1)
  13 F.to_pickle(os.path.join(CACHE, "feats.pkl"))
  14 print(F.describe().T)
<<<END FILE work/s3_features.py>>>
<<<FILE work/s4_match.py (60 lines)>>>
   1 """Stage 4: score candidates, decide, one-record-per-source greedy clustering."""
   2 import os
   3 import numpy as np
   4 import pandas as pd
   5 from common import SUB, CACHE, write_csv
   6 from scoring import score
   7 
   8 TH = float(os.environ.get("MATCH_TH", 0.8))
   9 SRC = lambda i: i.split("_")[0]
  10 
  11 F = pd.read_pickle(os.path.join(CACHE, "feats.pkl"))
  12 F["base"] = score(F)
  13 
  14 # transitive support through the third source
  15 E = pd.concat([F[["id1", "id2", "base"]],
  16                F[["id2", "id1", "base"]].rename(columns={"id2": "id1", "id1": "id2"})])
  17 E = E[E.base >= TH - 0.1]
  18 J = E.merge(E, left_on="id2", right_on="id1", suffixes=("_a", "_b"))
  19 J = J[(J.id1_a != J.id2_b) & (J.id1_a.map(SRC) != J.id2_b.map(SRC))]
  20 J["sup"] = np.minimum(J.base_a, J.base_b)
  21 sup = J.groupby(["id1_a", "id2_b"]).sup.max()
  22 sup.index.names = ["id1", "id2"]
  23 F = F.merge(sup.reset_index(), on=["id1", "id2"], how="left")
  24 F["score"] = np.clip(F.base + np.where(F.sup >= TH, 0.05, 0), 0, 1).round(4)
  25 F["decision"] = (F.score >= TH).astype(int)
  26 write_csv(F[["id1", "id2", "score", "decision"]],
  27           os.path.join(SUB, "matching", "scored_pairs.csv"))
  28 
  29 # greedy clustering: highest score first, never two records of one source
  30 P = F[F.decision == 1].sort_values(["score", "id1", "id2"],
  31                                     ascending=[False, True, True])
  32 parent, members = {}, {}
  33 
  34 
  35 def find(x):
  36     parent.setdefault(x, x)
  37     members.setdefault(x, {SRC(x)})
  38     while parent[x] != x:
  39         parent[x] = parent[parent[x]]
  40         x = parent[x]
  41     return x
  42 
  43 
  44 acc = []
  45 for a, b, s in zip(P.id1, P.id2, P.score):
  46     ra, rb = find(a), find(b)
  47     if ra == rb:
  48         acc.append((a, b, s))
  49         continue
  50     if members[ra] & members[rb]:
  51         continue
  52     parent[rb] = ra
  53     members[ra] |= members[rb]
  54     acc.append((a, b, s))
  55 C = pd.DataFrame(acc, columns=["id1", "id2", "score"])
  56 write_csv(C, os.path.join(SUB, "correspondences.csv"))
  57 C.to_pickle(os.path.join(CACHE, "corr.pkl"))
  58 F.to_pickle(os.path.join(CACHE, "scored.pkl"))
  59 print("decided", F.decision.sum(), "accepted", len(C))
  60 print((C.id1.str[:3] + "-" + C.id2.str[:3]).value_counts())
<<<END FILE work/s4_match.py>>>
<<<FILE work/s5_fuse.py (74 lines)>>>
   1 """Stage 5: clusters -> fused entities with source-priority + agreement rules."""
   2 import json
   3 import os
   4 import pandas as pd
   5 from common import SOURCES, SUB, CACHE, ATTRS, write_csv
   6 
   7 N = {s: pd.read_pickle(os.path.join(CACHE, f"norm_{s}.pkl")) for s in SOURCES}
   8 R = pd.concat([N[s].assign(_src=s) for s in SOURCES]).set_index("record_id")
   9 C = pd.read_pickle(os.path.join(CACHE, "corr.pkl"))
  10 
  11 parent = {}
  12 
  13 
  14 def find(x):
  15     parent.setdefault(x, x)
  16     while parent[x] != x:
  17         parent[x] = parent[parent[x]]
  18         x = parent[x]
  19     return x
  20 
  21 
  22 for a, b in zip(C.id1, C.id2):
  23     ra, rb = find(a), find(b)
  24     if ra != rb:
  25         parent[max(ra, rb)] = min(ra, rb)
  26 clusters = {}
  27 for rid in R.index:
  28     clusters.setdefault(find(rid), []).append(rid)
  29 
  30 PRIO = {"discogs": 0, "musicbrainz": 1, "lastfm": 2}
  31 
  32 
  33 def specific(d):
  34     return d and not d.endswith("-01-01")
  35 
  36 
  37 def pick(members, attr):
  38     """returns (value, [record ids it came from])"""
  39     vals = [(PRIO[R.at[m, "_src"]], m, R.at[m, attr]) for m in members]
  40     vals = sorted(v for v in vals if v[2] != "")
  41     if not vals:
  42         return "", []
  43     if attr == "release-date":
  44         sp = [v for v in vals if specific(v[2])]
  45         if sp:
  46             vals = sp
  47     if attr == "duration":
  48         best = max(vals, key=lambda v: (sum(abs(int(v[2]) - int(w[2])) <= 5 for w in vals), -v[0]))
  49         return best[2], [w[1] for w in vals if abs(int(best[2]) - int(w[2])) <= 5]
  50     v = vals[0][2]
  51     src = [w[1] for w in vals if w[2] == vals[0][2]]
  52     return v, src
  53 
  54 
  55 rows, mem, prov = [], [], []
  56 for cid, ms in clusters.items():
  57     ms = sorted(ms, key=lambda m: PRIO[R.at[m, "_src"]])
  58     _id = ms[0]
  59     row = {"_id": _id}
  60     for a in ATTRS:
  61         v, src = pick(ms, a)
  62         row[a] = v
  63         if v != "":
  64             prov.append((_id, a, "|".join(src)))
  65     rows.append(row)
  66     for m in ms:
  67         mem.append((m, R.at[m, "_src"], _id))
  68 fused = pd.DataFrame(rows, columns=["_id"] + ATTRS)
  69 write_csv(fused, os.path.join(SUB, "fused.csv"))
  70 write_csv(pd.DataFrame(mem, columns=["record_id", "source", "cluster_id"]),
  71           os.path.join(SUB, "membership.csv"))
  72 write_csv(pd.DataFrame(prov, columns=["_id", "attribute", "record_ids"]),
  73           os.path.join(SUB, "fusion", "provenance.csv"))
  74 print("entities", len(fused), "multi-record", sum(len(v) > 1 for v in clusters.values()))
<<<END FILE work/s5_fuse.py>>>
<<<FILE work/scoring.py (24 lines)>>>
   1 import numpy as np
   2 import pandas as pd
   3 
   4 
   5 def score(F):
   6     lfm = F.id1.str.startswith("lastFM") | F.id2.str.startswith("lastFM")
   7     t = np.maximum(F.t_ratio, F.t_core)
   8     a = np.where(F.a_ratio > 0.9, np.maximum(F.a_sim, F.a_ratio), F.a_sim)
   9     has = F.tr_sim.notna() & (F.tr_n1 > 0) & (F.tr_n2 > 0)
  10     # last.fm tracklists are often partial: use containment there
  11     tr = np.where(lfm, F.tr_cont, F.tr_sim)
  12     tr = np.nan_to_num(tr)
  13     s = np.where(has, 0.4 * t + 0.35 * a + 0.25 * tr, 0.5 * t + 0.5 * a)
  14     # artist disagreement is decisive
  15     s = s - np.where(a < 0.6, 0.6 * (0.6 - a), 0)
  16     t2 = np.maximum(t, 0.85 * F.t_tset)
  17     s = s - np.where(t2 < 0.8, 0.8 * (0.8 - t2), 0)
  18     # disjoint tracklists
  19     s = s - np.where(has & (tr < 0.2) & (np.minimum(F.tr_n1, F.tr_n2) >= 2), 0.15, 0)
  20     s = s - np.where(has & ~lfm & (F.tr_cnt < 0.5), 0.1, 0)
  21     s = s + np.where(F.date_eq == 1, 0.05, 0) - np.where(F.year_diff > 2, 0.1, 0)
  22     s = s + np.where(F.cty_eq == 1, 0.03, 0)
  23     s = s + np.where(F.dur_rel < 0.01, 0.05, 0) - np.where(~lfm & (F.dur_rel > 0.3), 0.05, 0)
  24     return pd.Series(np.clip(s, 0, 1), index=F.index)
<<<END FILE work/scoring.py>>>
<<<FILE work/report.md (56 lines)>>>
   1 # Music release integration – method
   2 
   3 Pipeline: `work/rebuild.sh` runs `s1_normalize.py` → `s2_block.py` → `s3_features.py` → `s4_match.py` → `s5_fuse.py`
   4 (shared code in `common.py`, `features.py`, `scoring.py`). Everything is rule-based: no training, no network, no labels.
   5 
   6 ## 1. Schema matching (`sm_mapping.csv`)
   7 I mapped the columns by hand using the metadata descriptions. All three sources map 1:1 onto target attributes,
   8 so every mapping has score 1.0. Last.fm only has name, artist, duration and tracks. MusicBrainz has no label or genre.
   9 
  10 ## 2. Normalization (`normalization/*.csv`)
  11 - Text is repaired with ftfy (mojibake such as `Ãœber`) and whitespace is collapsed.
  12 - Discogs artist: the disambiguation suffix ` (n)` is removed and `|`-joined artists are written as `A, B`.
  13 - MusicBrainz artist: `Last, First` / `Name, The` is turned back into `First Last` / `The Name`, and `(and others)` is removed.
  14 - MusicBrainz name: the injected suffixes `(orig.)`, `(album)` and `(release)` are removed.
  15 - Last.fm name: the noise prefixes `Album:`, `*popular*`, `[explicit]`, `- new -` and a leading `Artist -  ` are removed.
  16 - Dates are written as `YYYY-MM-DD`. A bare year becomes `YYYY-01-01` and year-month becomes `YYYY-MM-01`. Dates outside 1900–2016 are dropped.
  17 - Countries use the ISO-style names that MusicBrainz and the target examples use (`UK` → `United Kingdom of Great Britain and Northern Ireland`, `Russia` → `Russian Federation`, …). Market labels such as `Europe` are kept.
  18 - Genre: the first Discogs category that maps onto a top-level taxonomy `Genre Name` is used (Electronic→Electronic / Dance, Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Folk, World, & Country→Folk, Stage & Screen→Soundtrack / Score, Reggae→Reggae / Dub, Latin→World Music). Non-Music is left empty.
  19 - Label: Discogs imprint as is, `|`-separated when there are several.
  20 - Duration: 0 is treated as missing.
  21 - Tracks: JSON list.
  22 
  23 ## 3. Blocking (`blocking/candidates.csv`, 367,896 pairs)
  24 For each source pair I take TF-IDF top-k neighbours on three views:
  25 - title, character 3-grams, k=10, plus k=3 in the reverse direction;
  26 - title + artist, character 3-grams, k=10;
  27 - tracklist words, k=5.
  28 
  29 Sanity check: every cross-source pair whose normalized title+artist keys are equal is in the candidate set (no misses).
  30 
  31 ## 4. Matching (`matching/scored_pairs.csv`, `correspondences.csv`)
  32 Features:
  33 - title ratio, core title (brackets removed) and token-set similarity;
  34 - artist token coverage that accepts Last.fm initials (`R. Trent` ~ `Ron Trent`, `T.` ~ `The`) but requires at least one full token to match;
  35 - fuzzy tracklist overlap (relative to the longer list, and containment relative to the shorter list because Last.fm tracklists are partial);
  36 - relative duration difference, date and year agreement, and country agreement.
  37 
  38 The score is a hand-weighted mix (title 0.4, artist 0.35, tracks 0.25), with:
  39 - penalties for disagreeing artist or title, disjoint tracklists, very different track counts and dates more than 2 years apart;
  40 - small bonuses for equal date, country and duration (within 1%);
  41 - +0.05 when the pair is also supported through the third source.
  42 
  43 Decision: score ≥ 0.80. One-to-one / clustering: greedy, highest score first. Two clusters are merged only if they share no source, so each entity has at most one record per source. The accepted edges are written to `correspondences.csv` (9.5k edges, about 6.1k multi-record entities).
  44 
  45 ## 5. Fusion (`fused.csv`, `membership.csv`, `fusion/provenance.csv`)
  46 - Every record belongs to exactly one cluster; unmatched records are singletons. The cluster `_id` is the id of its highest-priority member.
  47 - Source priority is discogs > musicbrainz > lastfm. MusicBrainz and Discogs agree well, and Last.fm has abbreviated artists, truncated titles and partial tracklists.
  48 - release-date: a specific date (not `-01-01`) is preferred over a year padded to `-01-01`. When both sources had a specific date they agreed 81% of the time; when Discogs had only a year, MusicBrainz's full date had the same year 91% of the time.
  49 - duration: the value with the most agreeing members (±5 s) wins, ties go to source priority.
  50 - All other attributes take the first non-empty value by priority.
  51 
  52 ## Self-measurements / known weaknesses
  53 - I had no ground truth, only manual inspection of sampled pairs per score band. Discogs–MusicBrainz pairs above the threshold look almost all correct.
  54 - For Last.fm pairs, precision in the 0.80–0.87 band looks to be about 55–65% by eye, and about 85–90% in the 0.87–0.94 band.
  55 - Last.fm records with no tracklist and a generic title, and Discogs releases with several identical issues, remain ambiguous. When duplicates are identical, the pick between them is effectively arbitrary.
  56 - The genre mapping for multi-genre Discogs releases takes the first category. Mapping of the Discogs categories onto the taxonomy is my own judgment.
<<<END FILE work/report.md>>>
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
submission/blocking/candidates.csv: 9,955,038 bytes; CSV, 367,896 data rows; header: id1,id2
submission/correspondences.csv: 296,644 bytes; CSV, 9,513 data rows; header: id1,id2,score
submission/fused.csv: 8,882,960 bytes; CSV, 29,426 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 7,282,944 bytes; CSV, 191,342 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 12,310,423 bytes; CSV, 367,896 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,345,649 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,813,974 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,550,041 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,538,137 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/report.md: 4,962 bytes; the same bytes as work/report.md (shown once)
work/cache/cands.pkl: 4,060,811 bytes; binary (.pkl), not opened
work/cache/corr.pkl: 316,909 bytes; binary (.pkl), not opened
work/cache/feats.pkl: 48,208,867 bytes; binary (.pkl), not opened
work/cache/norm_discogs.pkl: 7,376,782 bytes; binary (.pkl), not opened
work/cache/norm_lastfm.pkl: 1,736,878 bytes; binary (.pkl), not opened
work/cache/norm_musicbrainz.pkl: 1,522,324 bytes; binary (.pkl), not opened
work/cache/scored.pkl: 59,983,195 bytes; binary (.pkl), not opened