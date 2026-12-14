The files of workspace/work/ and workspace/submission/ as the run left them (75 files; pylibs/, bin/ and __pycache__/ left out). 34 files follow in full, each line with its number; then one line of facts per other file (41).
<<<FILE work/rebuild.sh (17 lines)>>>
   1 #!/bin/bash
   2 # Regenerate every submission data file from saved artifacts (no network, no training).
   3 set -e
   4 cd "$(dirname "$0")/.."
   5 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   6 
   7 $PY work/normalize.py                       # sm_mapping.csv + normalization/*.csv
   8 $PY work/blocking.py                        # blocking/candidates.csv (lexical blocking)
   9 $PY work/block_emb.py                       # + embedding top-k candidates
  10 $PY work/features.py                        # work/pairs_features.npz
  11 $PY work/refine.py                          # refined author similarity
  12 if [ -f work/match_model.joblib ]; then
  13     $PY work/matching.py --model work/match_model.joblib
  14 else
  15     $PY work/matching.py --model heuristic
  16 fi
  17 $PY work/fuse.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/block_emb.py (76 lines)>>>
   1 #!/usr/bin/env python
   2 """Add embedding-based candidate pairs (top-k cosine, cross-source) to candidates."""
   3 import csv, json, os
   4 import numpy as np
   5 
   6 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   7 WORK = os.path.join(ROOT, "work")
   8 SUB = os.path.join(ROOT, "submission")
   9 
  10 # embeddings were built from work/labels/<src>.csv, whose rows match
  11 # submission/normalization/<src>.csv order (both derive from the same source order).
  12 
  13 def main():
  14     ids, srcs = [], []
  15     embs = {}
  16     for s in ["crossref", "dblp", "open_alex"]:
  17         E = np.load(os.path.join(WORK, "emb", s + ".npy"))
  18         embs[s] = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9)
  19         with open(os.path.join(SUB, "normalization", s + ".csv")) as f:
  20             r = csv.reader(f); next(r)
  21             for row in r:
  22                 ids.append(row[0]); srcs.append(s)
  23     srcs = np.array(srcs)
  24     n = len(ids)
  25     print("n", n)
  26     E = np.vstack([embs["crossref"], embs["dblp"], embs["open_alex"]])
  27 
  28     existing = set()
  29     with open(os.path.join(SUB, "blocking", "candidates.csv")) as f:
  30         r = csv.reader(f); next(r)
  31         for row in r:
  32             existing.add((row[0], row[1]))
  33     print("existing", len(existing))
  34 
  35     # only consider pairs with matching year within 1 to keep this tractable
  36     years = []
  37     for s in ["crossref", "dblp", "open_alex"]:
  38         with open(os.path.join(SUB, "normalization", s + ".csv")) as f:
  39             rd = csv.DictReader(f)
  40             for row in rd:
  41                 years.append(int(row["publication_year"]) if row["publication_year"] else -1)
  42     years = np.array(years)
  43 
  44     K = 5
  45     added = 0
  46     CHUNK = 20000
  47     for start in range(0, n, CHUNK):
  48         end = min(n, start + CHUNK)
  49         S = E[start:end] @ E.T
  50         for j in range(start, end):
  51             row = S[j - start]
  52             cand_idx = np.argpartition(-row, K + 1)[:K + 1]
  53             for i2 in cand_idx:
  54                 if i2 == j:
  55                     continue
  56                 if srcs[j] == srcs[i2]:
  57                     continue
  58                 if years[j] >= 0 and years[i2] >= 0 and abs(int(years[j]) - int(years[i2])) > 1:
  59                     continue
  60                 a, b = (ids[j], ids[i2]) if j < i2 else (ids[i2], ids[j])
  61                 if (a, b) not in existing:
  62                     existing.add((a, b)); added += 1
  63         print("chunk", start, "added", added)
  64     pairs = sorted(existing)
  65     out = os.path.join(SUB, "blocking", "candidates.csv")
  66     tmp = out + ".tmp"
  67     with open(tmp, "w", newline="") as f:
  68         w = csv.writer(f)
  69         w.writerow(["id1", "id2"])
  70         for p in pairs:
  71             w.writerow(p)
  72     os.rename(tmp, out)
  73     print("total candidates", len(pairs))
  74 
  75 if __name__ == "__main__":
  76     main()
<<<END FILE work/block_emb.py>>>
<<<FILE work/blocking.py (135 lines)>>>
   1 #!/usr/bin/env python
   2 """Blocking: candidate pairs across sources via title-token signatures."""
   3 import csv, json, os, re, sys, unicodedata
   4 from collections import defaultdict
   5 
   6 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   7 SUB = os.path.join(ROOT, "submission")
   8 WORK = os.path.join(ROOT, "work")
   9 
  10 STOP = set("a an the of on in for and or to with via using based study case new novel toward towards "
  11            "from by as at is are be we its their our your i ii iii iv v part".split())
  12 
  13 def fold(s):
  14     s = unicodedata.normalize("NFKD", s)
  15     s = "".join(c for c in s if not unicodedata.combining(c))
  16     s = s.replace("‐", "-").replace("‑", "-").replace("–", "-").replace("—", "-")
  17     return s.lower()
  18 
  19 def title_tokens(s):
  20     s = fold(s)
  21     toks = re.findall(r"[a-z0-9]+", s)
  22     return [t for t in toks if t not in STOP and len(t) > 1]
  23 
  24 def load_norm(src):
  25     rows = []
  26     with open(os.path.join(SUB, "normalization", src + ".csv")) as f:
  27         r = csv.DictReader(f)
  28         for row in r:
  29             try:
  30                 authors = json.loads(row["authors"])
  31             except Exception:
  32                 authors = []
  33             row["_authors"] = authors
  34             rows.append(row)
  35     return rows
  36 
  37 def main():
  38     sources = ["crossref", "dblp", "open_alex"]
  39     recs = []
  40     for src in sources:
  41         for r in load_norm(src):
  42             r["_src"] = src
  43             r["_toks"] = set(title_tokens(r["title"]))
  44             recs.append(r)
  45     print("records", len(recs))
  46 
  47     cand = set()
  48     # 1) blocks on title tokens: for each record pick its 3 rarest tokens as keys
  49     df = defaultdict(int)
  50     for r in recs:
  51         for t in r["_toks"]:
  52             df[t] += 1
  53     rare = {t: i for i, t in enumerate(sorted(df, key=lambda t: (df[t], t)))}
  54     inv = defaultdict(list)
  55     for i, r in enumerate(recs):
  56         toks = sorted(r["_toks"], key=lambda t: rare.get(t, 10**6))
  57         for t in toks[:3]:
  58             inv[t].append(i)
  59     n = 0
  60     for t, lst in inv.items():
  61         if len(lst) > 200:
  62             continue
  63         for a in range(len(lst)):
  64             ia = lst[a]
  65             for b in range(a + 1, len(lst)):
  66                 ib = lst[b]
  67                 if recs[ia]["_src"] == recs[ib]["_src"]:
  68                     continue
  69                 cand.add((ia, ib) if ia < ib else (ib, ia))
  70         n += 1
  71     print("after rare-token blocking", len(cand))
  72 
  73     # 2) blocks on normalized title prefix (first 40 folded alnum chars), cross-source
  74     inv2 = defaultdict(list)
  75     for i, r in enumerate(recs):
  76         key = re.sub(r"[^a-z0-9]", "", fold(r["title"]))[:40]
  77         if len(key) >= 15:
  78             inv2[key].append(i)
  79     for lst in inv2.values():
  80         for a in range(len(lst)):
  81             for b in range(a + 1, len(lst)):
  82                 ia, ib = lst[a], lst[b]
  83                 if recs[ia]["_src"] == recs[ib]["_src"]:
  84                     continue
  85                 cand.add((ia, ib) if ia < ib else (ib, ia))
  86     print("after title-prefix blocking", len(cand))
  87 
  88     # 3) author+year blocking (catches title variants)
  89     akey = defaultdict(list)
  90     for i, r in enumerate(recs):
  91         y = r["publication_year"]
  92         if not y or not r["_authors"]:
  93             continue
  94         first = re.sub(r"[^a-z]", "", fold(r["_authors"][0]))
  95         last = re.sub(r"[^a-z]", "", fold(r["_authors"][-1]))
  96         for k in {first[:6] + str(y), last[:6] + str(y)}:
  97             akey[k].append(i)
  98     for lst in akey.values():
  99         if len(lst) > 60:
 100             continue
 101         for a in range(len(lst)):
 102             for b in range(a + 1, len(lst)):
 103                 ia, ib = lst[a], lst[b]
 104                 if recs[ia]["_src"] == recs[ib]["_src"]:
 105                     continue
 106                 cand.add((ia, ib) if ia < ib else (ib, ia))
 107     print("after author-year blocking", len(cand))
 108 
 109     id_of = {i: recs[i]["record_id"] for i in range(len(recs))}
 110     out = os.path.join(SUB, "blocking", "candidates.csv")
 111     os.makedirs(os.path.dirname(out), exist_ok=True)
 112     tmp = out + ".tmp"
 113     with open(tmp, "w", newline="") as f:
 114         w = csv.writer(f)
 115         w.writerow(["id1", "id2"])
 116         for ia, ib in sorted(cand):
 117             w.writerow([id_of[ia], id_of[ib]])
 118     os.rename(tmp, out)
 119     print("candidates", len(cand))
 120 
 121     # also save a quick index map for later stages
 122     with open(os.path.join(WORK, "recs.json"), "w") as f:
 123         for i, r in enumerate(recs):
 124             f.write(json.dumps({"i": i, "id": r["record_id"], "src": r["_src"],
 125                                 "title": r["title"], "type": r["type"],
 126                                 "year": r["publication_year"],
 127                                 "authors": r["_authors"], "journal": r["journal"],
 128                                 "volume": r["volume"], "issue": r["issue"],
 129                                 "fp": r["first_page"], "lp": r["last_page"],
 130                                 "refs": r["referenced_works_count"],
 131                                 "cited": r["cited_by_count"],
 132                                 "toks": sorted(r["_toks"])}) + "\n")
 133 
 134 if __name__ == "__main__":
 135     main()
<<<END FILE work/blocking.py>>>
<<<FILE work/features.py (157 lines)>>>
   1 #!/usr/bin/env python
   2 """Compute pair features for candidate pairs -> work/pairs_features.npz."""
   3 import csv, json, os, re, sys
   4 import numpy as np
   5 
   6 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   7 WORK = os.path.join(ROOT, "work")
   8 
   9 def name_tokens(name):
  10     return [re.sub(r"[^a-z]", "", t.lower()) for t in name.split()]
  11     # returns raw tokens lowercased alnum
  12 
  13 def auth_toks(authors):
  14     out = []
  15     for a in authors:
  16         ts = [t for t in re.findall(r"[a-zA-Z]+", a.lower()) if t]
  17         if ts:
  18             out.append(ts)
  19     return out
  20 
  21 def akey(ts):
  22     """canonical key: sorted set of tokens; initials expanded"""
  23     full = set()
  24     for t in ts:
  25         if len(t) == 1:
  26             continue
  27         full.add(t)
  28     return full
  29 
  30 JSTOP = {"of", "on", "in", "and", "for", "the", "a", "an", "to", "with"}
  31 
  32 def abbrev_compatible(A, B):
  33     """True if one token set is an abbreviation of the other (prefix matching)."""
  34     for X, Y in ((A, B), (B, A)):
  35         if len(X) > len(Y):
  36             continue
  37         y = list(Y)
  38         ok = True
  39         for t in sorted(X):
  40             m = None
  41             for u in y:
  42                 if (u.startswith(t) or (len(t) == 1 and u.startswith(t))) and t != u:
  43                     m = u
  44                     break
  45             if m is None:
  46                 ok = False
  47                 break
  48             y.remove(m)
  49         if ok and not [u for u in y if u not in JSTOP]:
  50             return True
  51     return False
  52 
  53 
  54 def main():
  55     recs = []
  56     with open(os.path.join(WORK, "recs.json")) as f:
  57         for line in f:
  58             recs.append(json.loads(line))
  59     toksets = [set(r["toks"]) for r in recs]
  60     atoks = [set(akey(ts) for ts in []) for _ in []]
  61     author_sets = []
  62     for r in recs:
  63         s = set()
  64         for name in r["authors"]:
  65             for t in re.findall(r"[a-zA-Z]+", name.lower()):
  66                 if len(t) > 1:
  67                     s.add(t)
  68         author_sets.append(s)
  69     years = [r["year"] for r in recs]
  70     pages = [(r["fp"] or "", r["lp"] or "") for r in recs]
  71     vols = [r["volume"] or "" for r in recs]
  72     iss = [r["issue"] or "" for r in recs]
  73     jrnl = [set(t for t in re.findall(r"[a-z0-9]+", r["journal"].lower())) for r in recs]
  74     types = [r["type"] for r in recs]
  75     type_c = None  # computed inline
  76 
  77     # load candidates
  78     pairs = []
  79     with open(os.path.join(ROOT, "submission", "blocking", "candidates.csv")) as f:
  80         r = csv.reader(f); next(r)
  81         idx = {rec["id"]: rec["i"] for rec in recs}
  82         for row in r:
  83             pairs.append((idx[row[0]], idx[row[1]]))
  84     print("pairs", len(pairs))
  85     P = np.array(pairs, dtype=np.int32)
  86     ia, ib = P[:, 0], P[:, 1]
  87 
  88     jt = np.zeros(len(pairs), dtype=np.float32)
  89     jac_a = np.zeros(len(pairs), dtype=np.float32)
  90     yr_eq = np.zeros(len(pairs), dtype=np.int8)
  91     yr_abs = np.zeros(len(pairs), dtype=np.int16)
  92     pg_eq = np.zeros(len(pairs), dtype=np.int8)
  93     vol_eq = np.zeros(len(pairs), dtype=np.int8)
  94     iss_eq = np.zeros(len(pairs), dtype=np.int8)
  95     jacc_j = np.zeros(len(pairs), dtype=np.float32)
  96     both_pages = np.zeros(len(pairs), dtype=np.int8)
  97     type_feat = np.full(len(pairs), -1, dtype=np.int8)
  98     jmatch = np.full(len(pairs), -1, dtype=np.int8)
  99     for k in range(len(pairs)):
 100         a, b = ia[k], ib[k]
 101         ta, tb = toksets[a], toksets[b]
 102         inter = len(ta & tb)
 103         uni = len(ta) + len(tb) - inter
 104         jt[k] = inter / uni if uni else 0.0
 105         aa, ab = author_sets[a], author_sets[b]
 106         intera = len(aa & ab)
 107         una = len(aa) + len(ab) - intera
 108         jac_a[k] = intera / una if una else 0.0
 109         ya, yb = years[a], years[b]
 110         if ya and yb:
 111             yr_abs[k] = abs(int(ya) - int(yb))
 112             yr_eq[k] = int(ya) == int(yb)
 113         pa, pb = pages[a], pages[b]
 114         if pa[0] and pb[0]:
 115             both_pages[k] = 1
 116             if pa[0] == pb[0]:
 117                 pg_eq[k] = 1
 118                 if pa[1] == pb[1]:
 119                     pg_eq[k] = 2
 120         va, vb = vols[a], vols[b]
 121         if va and vb and va == vb:
 122             vol_eq[k] = 1
 123         xa, xb = iss[a], iss[b]
 124         if xa and xb and xa == xb:
 125             iss_eq[k] = 1
 126         tc = -1
 127         if types[a] and types[b]:
 128             tc = 1 if types[a] == types[b] else 0
 129         type_feat[k] = tc
 130         # journal match: 2 = compatible (equal/abbrev), 0 = conflict, -1 = unknown
 131         ja_t, jb_t = jrnl[a], jrnl[b]
 132         if not ja_t or not jb_t:
 133             jmatch[k] = -1
 134         else:
 135             interj = len(ja_t & jb_t)
 136             unij = len(ja_t) + len(jb_t) - interj
 137             if unij and interj / unij >= 0.5:
 138                 jmatch[k] = 2
 139             elif abbrev_compatible(ja_t, jb_t):
 140                 jmatch[k] = 2
 141             else:
 142                 jmatch[k] = 0
 143         ja, jb = jrnl[a], jrnl[b]
 144         interj = len(ja & jb)
 145         unij = len(ja) + len(jb) - interj
 146         jacc_j[k] = interj / unij if unij else 0.0
 147     out = os.path.join(WORK, "pairs_features.npz.tmp")
 148     np.savez_compressed(out + ".npz", ia=ia, ib=ib, jt=jt, jac_a=jac_a,
 149                         yr_eq=yr_eq, yr_abs=yr_abs, pg_eq=pg_eq,
 150                         vol_eq=vol_eq, iss_eq=iss_eq, jacc_j=jacc_j,
 151                         both_pages=both_pages, type_c=type_feat, jmatch=jmatch)
 152     os.rename(out + ".npz", os.path.join(WORK, "pairs_features.npz"))
 153     print("features saved")
 154     print("jt>=0.8:", int((jt >= 0.8).sum()), "jt>=0.9:", int((jt >= 0.9).sum()))
 155 
 156 if __name__ == "__main__":
 157     main()
<<<END FILE work/features.py>>>
<<<FILE work/fuse.py (125 lines)>>>
   1 #!/usr/bin/env python
   2 """Fusion: clusters = connected components of correspondences (union-find),
   3 then fuse attributes with deterministic source-priority rules.
   4 Writes submission/membership.csv, submission/fused.csv, fusion/provenance.csv."""
   5 import csv, json, os
   6 from collections import defaultdict, Counter
   7 
   8 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   9 SUB = os.path.join(ROOT, "submission")
  10 
  11 ATTRS = ["type", "title", "authors", "publication_year", "journal", "volume",
  12          "issue", "first_page", "last_page", "referenced_works_count",
  13          "cited_by_count"]
  14 SRC_PRIO = {"crossref": 0, "dblp": 1, "open_alex": 2}
  15 
  16 
  17 def load_norm(src):
  18     with open(os.path.join(SUB, "normalization", src + ".csv")) as f:
  19         return {row["record_id"]: row for row in csv.DictReader(f)}
  20 
  21 
  22 def main():
  23     norm = {s: load_norm(s) for s in ["crossref", "dblp", "open_alex"]}
  24 
  25     parent = {}
  26 
  27     def find(x):
  28         while parent[x] != x:
  29             parent[x] = parent[parent[x]]
  30             x = parent[x]
  31         return x
  32 
  33     def union(a, b):
  34         ra, rb = find(a), find(b)
  35         if ra != rb:
  36             if ra > rb:
  37                 ra, rb = rb, ra
  38             parent[rb] = ra
  39 
  40     all_ids = list(norm["crossref"]) + list(norm["dblp"]) + list(norm["open_alex"])
  41     for r in all_ids:
  42         parent[r] = r
  43     with open(os.path.join(SUB, "correspondences.csv")) as f:
  44         for row in csv.DictReader(f):
  45             union(row["id1"], row["id2"])
  46 
  47     clusters = defaultdict(list)
  48     for r in all_ids:
  49         clusters[find(r)].append(r)
  50     keys = sorted(clusters, key=lambda k: min(clusters[k]))
  51 
  52     prov_rows = []
  53     tf = open(os.path.join(SUB, "fused.csv.tmp"), "w", newline="")
  54     w = csv.writer(tf)
  55     w.writerow(["_id"] + ATTRS)
  56     tm = open(os.path.join(SUB, "membership.csv.tmp"), "w", newline="")
  57     wm = csv.writer(tm)
  58     wm.writerow(["record_id", "source", "cluster_id"])
  59 
  60     def parse_authors(v):
  61         try:
  62             return json.loads(v)
  63         except Exception:
  64             return []
  65 
  66     for cid, key in enumerate(keys):
  67         members = clusters[key]
  68         fused_id = "ent-%06d" % cid
  69         rows = [dict(norm[m.rsplit("-", 1)[0]][m], src=m.rsplit("-", 1)[0], record_id=m) for m in members]
  70         vals = {}
  71         for attr in ATTRS:
  72             if attr == "authors":
  73                 best = max(rows, key=lambda r: (len(parse_authors(r["authors"])), -SRC_PRIO[r["src"]]))
  74                 lst = parse_authors(best["authors"])
  75                 vals[attr] = json.dumps(lst, ensure_ascii=False)
  76                 prov_rows.append((fused_id, attr, [r["record_id"] for r in rows
  77                                                    if parse_authors(r["authors"]) == lst and lst]))
  78             elif attr in ("referenced_works_count", "cited_by_count"):
  79                 cands = [(int(r[attr]), r) for r in rows if r[attr] != ""]
  80                 if cands:
  81                     mrow = max(cands, key=lambda t: (t[0], -SRC_PRIO[t[1]["src"]]))[1]
  82                     vals[attr] = str(mrow[attr])
  83                     prov_rows.append((fused_id, attr, [mrow["record_id"]]))
  84                 else:
  85                     vals[attr] = ""
  86             elif attr == "publication_year":
  87                 cands = [(r[attr], r) for r in rows if r[attr] != ""]
  88                 if cands:
  89                     c = Counter(v for v, _ in cands)
  90                     bestv = min(c, key=lambda v: (-c[v], v))
  91                     mrow = next(r for v, r in cands if v == bestv)
  92                     vals[attr] = bestv
  93                     prov_rows.append((fused_id, attr, [mrow["record_id"]]))
  94                 else:
  95                     vals[attr] = ""
  96             else:
  97                 cands = [(r[attr], r) for r in rows if r[attr] != ""]
  98                 if cands:
  99                     bestv, mrow = min(cands, key=lambda t: (SRC_PRIO[t[1]["src"]], len(t[0])))
 100                     vals[attr] = bestv
 101                     prov_rows.append((fused_id, attr, [mrow["record_id"]]))
 102                 else:
 103                     vals[attr] = ""
 104         w.writerow([fused_id] + [vals[a] for a in ATTRS])
 105         for mid in members:
 106             wm.writerow([mid, mid.rsplit("-", 1)[0], fused_id])
 107     tf.close()
 108     os.rename(os.path.join(SUB, "fused.csv.tmp"), os.path.join(SUB, "fused.csv"))
 109     tm.close()
 110     os.rename(os.path.join(SUB, "membership.csv.tmp"), os.path.join(SUB, "membership.csv"))
 111 
 112     os.makedirs(os.path.join(SUB, "fusion"), exist_ok=True)
 113     tp = open(os.path.join(SUB, "fusion", "provenance.csv.tmp"), "w", newline="")
 114     wp = csv.writer(tp)
 115     wp.writerow(["_id", "attribute", "record_ids"])
 116     for eid, attr, ids in prov_rows:
 117         wp.writerow([eid, attr, "|".join(ids)])
 118     tp.close()
 119     os.rename(os.path.join(SUB, "fusion", "provenance.csv.tmp"),
 120               os.path.join(SUB, "fusion", "provenance.csv"))
 121     print("entities", len(keys))
 122 
 123 
 124 if __name__ == "__main__":
 125     main()
<<<END FILE work/fuse.py>>>
<<<FILE work/matching.py (103 lines)>>>
   1 #!/usr/bin/env python
   2 """Matching: score all candidate pairs; heuristic or trained classifier.
   3 
   4 Writes submission/matching/scored_pairs.csv (every scored pair, decision)
   5 and submission/correspondences.csv (accepted edges after greedy 1-1 per pair).
   6 """
   7 import argparse, csv, json, os
   8 import numpy as np
   9 
  10 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  11 WORK = os.path.join(ROOT, "work")
  12 SUB = os.path.join(ROOT, "submission")
  13 
  14 TYPES = {"article", "inproceedings", "incollection", "posted-content", "review",
  15          "editorial", "letter", "preprint", "erratum", "book-chapter", "paratext"}
  16 
  17 
  18 def load_recs():
  19     recs = []
  20     with open(os.path.join(WORK, "recs.json")) as f:
  21         for line in f:
  22             recs.append(json.loads(line))
  23     return recs
  24 
  25 
  26 def heuristic_scores(F):
  27     jt = F["jt"]; ja = F["jac_a"]; yreq = F["yr_eq"]; yrabs = F["yr_abs"]
  28     # refined author similarity (greedy name matching) where computed
  29     ref = os.path.join(WORK, "auth_refine.npz")
  30     if os.path.exists(ref):
  31         R = np.load(ref)
  32         ja = ja.copy(); ja[R["sel"]] = np.maximum(ja[R["sel"]], R["asim"])
  33     pg = F["pg_eq"]; vol = F["vol_eq"]; iss = F["iss_eq"]; jj = F["jacc_j"]; bp = F["both_pages"]
  34     year_missing = (yrabs == 0) & (yreq == 0)
  35     score = 0.45 * jt + 0.25 * ja + 0.12 * (yreq | year_missing) + \
  36             0.06 * jj + 0.04 * (pg > 0) + 0.04 * vol + 0.04 * iss
  37     # penalties
  38     score -= 0.15 * ((yrabs >= 2))                            # years differ by >=2
  39     score -= 0.15 * (bp & (pg == 0))                          # both pages, differ
  40     score -= 0.35 * (F["type_c"] == 0)                        # conflicting occasions
  41     score += 0.05 * (F["jmatch"] == 2) - 0.12 * (F["jmatch"] == 0)
  42     return np.clip(score, 0, 1)
  43 
  44 
  45 def main():
  46     ap = argparse.ArgumentParser()
  47     ap.add_argument("--model", default="heuristic", help="path to trained model joblib or 'heuristic'")
  48     args = ap.parse_args()
  49 
  50     F = np.load(os.path.join(WORK, "pairs_features.npz"))
  51     with open(os.path.join(SUB, "blocking", "candidates.csv")) as f:
  52         r = csv.reader(f); next(r)
  53         ids = [(row[0], row[1]) for row in r]
  54     assert len(ids) == len(F["jt"])
  55 
  56     if args.model == "heuristic":
  57         score = heuristic_scores(F)
  58         dec = (score >= 0.75) & (F["jt"] >= 0.7)
  59     else:
  60         import joblib
  61         model = joblib.load(args.model)
  62         X = np.column_stack([F[k] for k in ["jt", "jac_a", "yr_eq", "yr_abs", "pg_eq",
  63                                             "vol_eq", "iss_eq", "jacc_j", "both_pages",
  64                                             "type_c", "jmatch"]]).astype(np.float32)
  65         score = model.predict_proba(X)[:, 1]
  66         thr = json.load(open(args.model + ".meta.json"))["threshold"]
  67         dec = score >= thr
  68 
  69     out = os.path.join(SUB, "matching")
  70     os.makedirs(out, exist_ok=True)
  71     tmp = os.path.join(out, "scored_pairs.csv.tmp")
  72     with open(tmp, "w", newline="") as f:
  73         w = csv.writer(f)
  74         w.writerow(["id1", "id2", "score", "decision"])
  75         for i in range(len(ids)):
  76             w.writerow([ids[i][0], ids[i][1], f"{score[i]:.4f}", int(dec[i])])
  77     os.rename(tmp, os.path.join(out, "scored_pairs.csv"))
  78     print("scored pairs", len(ids), "decided match", int(dec.sum()))
  79 
  80     # greedy one-to-one accepted edges, cross-source only
  81     order = np.argsort(-score)
  82     used = set()
  83     acc = []
  84     for i in order:
  85         if not dec[i]:
  86             continue
  87         a, b = ids[i]
  88         if a in used or b in used:
  89             continue
  90         used.add(a); used.add(b)
  91         acc.append((a, b, score[i]))
  92     tmp = os.path.join(SUB, "correspondences.csv.tmp")
  93     with open(tmp, "w", newline="") as f:
  94         w = csv.writer(f)
  95         w.writerow(["id1", "id2", "score"])
  96         for a, b, s in acc:
  97             w.writerow([a, b, f"{s:.4f}"])
  98     os.rename(tmp, os.path.join(SUB, "correspondences.csv"))
  99     print("accepted edges", len(acc))
 100 
 101 
 102 if __name__ == "__main__":
 103     main()
<<<END FILE work/matching.py>>>
<<<FILE work/normalize.py (183 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 1-2: schema matching (sm_mapping.csv) + normalization."""
   3 import csv, json, os, re
   4 
   5 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   6 TASK = os.path.join(ROOT, "task", "input", "data")
   7 SUB = os.path.join(ROOT, "submission")
   8 
   9 ATTRS = ["type", "title", "authors", "publication_year", "journal", "volume",
  10          "issue", "first_page", "last_page", "referenced_works_count",
  11          "cited_by_count"]
  12 
  13 TYPE_MAP = {
  14     "article": "article", "journal-article": "article", "proceedings-article": "inproceedings",
  15     "inproceedings": "inproceedings", "proceedings-article": "inproceedings",
  16     "paper-conference": "inproceedings", "conference-paper": "inproceedings",
  17     "incollection": "incollection", "book-chapter": "book-chapter",
  18     "chapter": "book-chapter", "posted-content": "posted-content",
  19     "review": "review", "review-article": "review",
  20     "editorial": "editorial", "letter": "letter",
  21     "preprint": "preprint", "erratum": "erratum", "paratext": "paratext",
  22     "note": "editorial",
  23 }
  24 # OpenAlex kinds that don't exist in the target enum drop out (-> empty).
  25 COUNT_KEYS = {}  # not needed
  26 
  27 
  28 def clean_str(v):
  29     if v is None:
  30         return ""
  31     s = str(v).strip()
  32     if s.lower() in {"none", "null", "n/a", "na"}:
  33         return ""
  34     return s
  35 
  36 
  37 def norm_authors(lst):
  38     out = []
  39     for a in lst or []:
  40         a = clean_str(a)
  41         if a:
  42             out.append(a)
  43     return out
  44 
  45 
  46 def load(src):
  47     rows = []
  48     with open(os.path.join(TASK, src + ".jsonl")) as f:
  49         for line in f:
  50             line = line.strip()
  51             if line:
  52                 rows.append(json.loads(line))
  53     return rows
  54 
  55 
  56 def map_type(v):
  57     v = clean_str(v).lower()
  58     return TYPE_MAP.get(v, "")
  59 
  60 
  61 def write_norm(source, rows, fn):
  62     os.makedirs(os.path.join(SUB, "normalization"), exist_ok=True)
  63     out = os.path.join(SUB, "normalization", source + ".csv")
  64     tmp = out + ".tmp"
  65     with open(tmp, "w", newline="") as f:
  66         w = csv.writer(f)
  67         w.writerow(["record_id"] + ATTRS)
  68         for r in rows:
  69             vals = fn(r)
  70             w.writerow([r["id"]] + [vals[a] for a in ATTRS])
  71     os.rename(tmp, out)
  72 
  73 
  74 def norm_crossref(r):
  75     return {
  76         "type": map_type(r.get("work_type")),
  77         "title": clean_str(r.get("title_text")),
  78         "authors": json.dumps(norm_authors(r.get("contributor_names")), ensure_ascii=False),
  79         "publication_year": r.get("issued_year") if r.get("issued_year") is not None else "",
  80         "journal": clean_str(r.get("container_title")) or clean_str(r.get("publisher_name")),
  81         "volume": clean_str(r.get("volume_id")),
  82         "issue": clean_str(r.get("issue_id")),
  83         "first_page": clean_str(r.get("page_first")),
  84         "last_page": clean_str(r.get("page_last")),
  85         "referenced_works_count": r.get("reference_total") if r.get("reference_total") is not None else "",
  86         "cited_by_count": r.get("cited_total") if r.get("cited_total") is not None else "",
  87     }
  88 
  89 
  90 def norm_dblp(r):
  91     return {
  92         "type": map_type(r.get("entry_type")),
  93         "title": clean_str(r.get("publication_title")),
  94         "authors": json.dumps(norm_authors(r.get("author_list")), ensure_ascii=False),
  95         "publication_year": r.get("pub_year") if r.get("pub_year") is not None else "",
  96         "journal": clean_str(r.get("venue_name")),
  97         "volume": clean_str(r.get("volume_no")),
  98         "issue": clean_str(r.get("issue_no")),
  99         "first_page": clean_str(r.get("page_start")),
 100         "last_page": clean_str(r.get("page_finish")),
 101         "referenced_works_count": "",
 102         "cited_by_count": "",
 103     }
 104 
 105 
 106 def norm_openalex(r):
 107     return {
 108         "type": map_type(r.get("work_kind")),
 109         "title": clean_str(r.get("display_title")),
 110         "authors": json.dumps(norm_authors(r.get("authors_list")), ensure_ascii=False),
 111         "publication_year": r.get("year_published") if r.get("year_published") is not None else "",
 112         "journal": clean_str(r.get("source_name")),
 113         "volume": clean_str(r.get("volume_tag")),
 114         "issue": clean_str(r.get("issue_tag")),
 115         "first_page": clean_str(r.get("start_page")),
 116         "last_page": clean_str(r.get("end_page")),
 117         "referenced_works_count": r.get("refs_count") if r.get("refs_count") is not None else "",
 118         "cited_by_count": r.get("citations_count") if r.get("citations_count") is not None else "",
 119     }
 120 
 121 
 122 SOURCES = {
 123     "crossref": norm_crossref,
 124     "dblp": norm_dblp,
 125     "open_alex": norm_openalex,
 126 }
 127 
 128 
 129 def main():
 130     for src, fn in SOURCES.items():
 131         rows = load(src)
 132         write_norm(src, rows, fn)
 133         print(src, len(rows))
 134 
 135     # sm_mapping.csv
 136     mapping = [
 137         ("crossref", "work_type", "type", 1.0),
 138         ("crossref", "title_text", "title", 1.0),
 139         ("crossref", "contributor_names", "authors", 1.0),
 140         ("crossref", "issued_year", "publication_year", 1.0),
 141         ("crossref", "container_title", "journal", 1.0),
 142         ("crossref", "publisher_name", "journal", 0.5),
 143         ("crossref", "volume_id", "volume", 1.0),
 144         ("crossref", "issue_id", "issue", 1.0),
 145         ("crossref", "page_first", "first_page", 1.0),
 146         ("crossref", "page_last", "last_page", 1.0),
 147         ("crossref", "reference_total", "referenced_works_count", 1.0),
 148         ("crossref", "cited_total", "cited_by_count", 1.0),
 149         ("dblp", "entry_type", "type", 1.0),
 150         ("dblp", "publication_title", "title", 1.0),
 151         ("dblp", "author_list", "authors", 1.0),
 152         ("dblp", "pub_year", "publication_year", 1.0),
 153         ("dblp", "venue_name", "journal", 1.0),
 154         ("dblp", "volume_no", "volume", 1.0),
 155         ("dblp", "issue_no", "issue", 1.0),
 156         ("dblp", "page_start", "first_page", 1.0),
 157         ("dblp", "page_finish", "last_page", 1.0),
 158         ("open_alex", "work_kind", "type", 1.0),
 159         ("open_alex", "display_title", "title", 1.0),
 160         ("open_alex", "authors_list", "authors", 1.0),
 161         ("open_alex", "year_published", "publication_year", 1.0),
 162         ("open_alex", "source_name", "journal", 1.0),
 163         ("open_alex", "volume_tag", "volume", 1.0),
 164         ("open_alex", "issue_tag", "issue", 1.0),
 165         ("open_alex", "start_page", "first_page", 1.0),
 166         ("open_alex", "end_page", "last_page", 1.0),
 167         ("open_alex", "refs_count", "referenced_works_count", 1.0),
 168         ("open_alex", "citations_count", "cited_by_count", 1.0),
 169     ]
 170     os.makedirs(SUB, exist_ok=True)
 171     out = os.path.join(SUB, "sm_mapping.csv")
 172     tmp = out + ".tmp"
 173     with open(tmp, "w", newline="") as f:
 174         w = csv.writer(f)
 175         w.writerow(["source_dataset", "source_column", "target_dataset", "target_column", "score"])
 176         for s, c, t, sc in mapping:
 177             w.writerow([s, c, "scholarly_paper", t, sc])
 178     os.rename(tmp, out)
 179     print("sm_mapping done")
 180 
 181 
 182 if __name__ == "__main__":
 183     main()
<<<END FILE work/normalize.py>>>
<<<FILE work/refine.py (74 lines)>>>
   1 #!/usr/bin/env python
   2 """Refine author similarity for high-title-similarity candidate pairs.
   3 
   4 Computes greedy pairwise name matching (token overlap with initials support)
   5 between the two author lists, writes work/auth_refine.npz (indices into the
   6 candidate file, restricted to pairs with title jaccard >= 0.5).
   7 """
   8 import csv, json, os, re
   9 import numpy as np
  10 
  11 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  12 WORK = os.path.join(ROOT, "work")
  13 
  14 
  15 def name_tokens(name):
  16     return [t for t in re.findall(r"[a-zA-Z]+", name.lower()) if t]
  17 
  18 
  19 def name_sim(a, b):
  20     ta, tb = set(name_tokens(a)), set(name_tokens(b))
  21     if not ta or not tb:
  22         return 0.0
  23     inter = len(ta & tb)
  24     # token containment both ways (handles initials/subsets poorly if empty)
  25     inter += sum(1 for x in ta if len(x) == 1 for y in tb if y.startswith(x) and x != y) * 0.5
  26     inter += sum(1 for x in tb if len(x) == 1 for y in ta if y.startswith(x) and x != y) * 0.5
  27     return inter / max(len(ta), len(tb))
  28 
  29 
  30 def list_sim(A, B):
  31     """symmetric greedy match coverage in [0,1]"""
  32     if not A or not B:
  33         return -1.0
  34     used = [False] * len(B)
  35     scores = []
  36     for a in A:
  37         best, bi = 0.0, -1
  38         for j, b in enumerate(B):
  39             if used[j]:
  40                 continue
  41             s = name_sim(a, b)
  42             if s > best:
  43                 best, bi = s, j
  44         if bi >= 0 and best > 0.2:
  45             used[bi] = True
  46         scores.append(best)
  47     return sum(scores) / max(len(A), len(B))
  48 
  49 
  50 def main():
  51     recs = [json.loads(l) for l in open(os.path.join(WORK, "recs.json"))]
  52     idx = {r["id"]: r["i"] for r in recs}
  53     F = np.load(os.path.join(WORK, "pairs_features.npz"))
  54     jt = F["jt"]
  55     with open(os.path.join(ROOT, "submission", "blocking", "candidates.csv")) as f:
  56         r = csv.reader(f); next(r)
  57         ids = [(row[0], row[1]) for row in r]
  58     sel = np.where(jt >= 0.5)[0]
  59     print("refining", len(sel), "pairs")
  60     asim = np.full(len(ids), -1.0, dtype=np.float32)
  61     for n, k in enumerate(sel):
  62         a, b = recs[idx[ids[k][0]]], recs[idx[ids[k][1]]]
  63         asim[k] = list_sim(a["authors"], b["authors"])
  64         if n % 20000 == 0:
  65             print(n, flush=True)
  66     np.savez_compressed(os.path.join(WORK, "auth_refine.npz.tmp.npz"),
  67                         sel=sel, asim=asim[sel])
  68     os.rename(os.path.join(WORK, "auth_refine.npz.tmp.npz"),
  69               os.path.join(WORK, "auth_refine.npz"))
  70     print("saved")
  71 
  72 
  73 if __name__ == "__main__":
  74     main()
<<<END FILE work/refine.py>>>
<<<FILE work/train.py (84 lines)>>>
   1 #!/usr/bin/env python
   2 """Train a gradient-boosted matcher on ADL teacher labels.
   3 
   4 Inputs: work/labels/<run>/labels csv (id1,id2,label) for each source pair,
   5 work/pairs_features.npz, submission/blocking/candidates.csv.
   6 Outputs: work/match_model.joblib (+ .meta.json with threshold), and a
   7 validation report printed to stdout.
   8 """
   9 import csv, glob, json, os, sys
  10 import numpy as np
  11 import joblib
  12 from sklearn.ensemble import HistGradientBoostingClassifier
  13 from sklearn.metrics import precision_recall_curve
  14 
  15 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  16 WORK = os.path.join(ROOT, "work")
  17 
  18 FEATS = ["jt", "jac_a", "yr_eq", "yr_abs", "pg_eq", "vol_eq", "iss_eq",
  19          "jacc_j", "both_pages", "type_c", "jmatch"]
  20 
  21 
  22 def main():
  23     # gather labels from adl runs
  24     label_files = glob.glob(os.path.join(WORK, "adl", "runs", "*", "labels.csv")) + \
  25                   glob.glob(os.path.join(WORK, "labels_", "*")) + \
  26                   glob.glob(os.path.join(WORK, "adl", "runs", "*", "*", "labels.csv"))
  27     pairs = {}
  28     for p in glob.glob(os.path.join(WORK, "adl", "runs", "*")):
  29         for f in glob.glob(os.path.join(p, "*.csv")) + glob.glob(os.path.join(p, "**", "*.csv")):
  30             base = os.path.basename(f)
  31             if "label" in base:
  32                 label_files.append(f)
  33     label_files = sorted(set(label_files))
  34     print("label files:", label_files)
  35     labeled = {}
  36     for f in label_files:
  37         with open(f) as fh:
  38             r = csv.DictReader(fh)
  39             if not {"id1", "id2", "label"} <= set(r.fieldnames or []):
  40                 continue
  41             for row in r:
  42                 key = tuple(sorted((row["id1"], row["id2"])))
  43                 try:
  44                     y = int(row["label"])
  45                 except ValueError:
  46                     continue
  47                 labeled[key] = y
  48     print("labeled pairs:", len(labeled), "positives:", sum(labeled.values()))
  49 
  50     F = np.load(os.path.join(WORK, "pairs_features.npz"))
  51     with open(os.path.join(ROOT, "submission", "blocking", "candidates.csv")) as f:
  52         r = csv.reader(f); next(r)
  53         ids = [(row[0], row[1]) for row in r]
  54     pos_of = {p: i for i, p in enumerate(ids)}
  55     X, y = [], []
  56     for key, lab in labeled.items():
  57         i = pos_of.get(key)
  58         if i is None:
  59             continue
  60         X.append([float(F[k][i]) for k in FEATS])
  61         y.append(lab)
  62     X = np.array(X, dtype=np.float32); y = np.array(y)
  63     print("trainable:", len(y), "pos:", int(y.sum()))
  64     rng = np.random.RandomState(0)
  65     perm = rng.permutation(len(y))
  66     n_val = max(1, len(y) // 4)
  67     va, tr = perm[:n_val], perm[n_val:]
  68     clf = HistGradientBoostingClassifier(random_state=0, max_iter=300)
  69     clf.fit(X[tr], y[tr])
  70     p = clf.predict_proba(X[va])[:, 1]
  71     prec, rec, thr = precision_recall_curve(y[va], p)
  72     # pick threshold maximizing F1
  73     f1 = 2 * prec[:-1] * rec[:-1] / np.maximum(prec[:-1] + rec[:-1], 1e-9)
  74     k = int(np.argmax(f1))
  75     t = float(thr[k])
  76     print(f"validation: precision={prec[k]:.3f} recall={rec[k]:.3f} f1={f1[k]:.3f} thr={t:.3f}")
  77     joblib.dump(clf, os.path.join(WORK, "match_model.joblib"))
  78     with open(os.path.join(WORK, "match_model.joblib.meta.json"), "w") as f:
  79         json.dump({"threshold": t, "features": FEATS}, f)
  80     print("saved work/match_model.joblib")
  81 
  82 
  83 if __name__ == "__main__":
  84     main()
<<<END FILE work/train.py>>>
<<<FILE submission/report.md (64 lines)>>>
   1 # Report — papers integration (DBLP + Crossref + OpenAlex)
   2 
   3 ## Entity definition
   4 One entity = one publication as it appeared in one venue on one occasion.
   5 Cross-library duplicates merge; conference/journal versions stay separate.
   6 
   7 ## Schema matching (`sm_mapping.csv`)
   8 Rule-based column correspondences, one per source column to the target attribute
   9 (`journal-article→article`, `proceedings-article→inproceedings`, etc. for types).
  10 Crossref `publisher_name` is a weak fallback for `container_title` into `journal`
  11 (score 0.5). All other mappings 1:1 with confidence 1.0.
  12 
  13 ## Normalization
  14 `submission/normalization/<source>.csv` covers every source record. Types are
  15 mapped into the target enum (unmappable source types are left empty). Authors are
  16 kept as ordered JSON lists of display names; counts and years are integers
  17 (written without `.0`); cells are empty where the source has no value.
  18 
  19 ## Blocking
  20 Complementary cross-source candidate blocks:
  21 1. rare-title-token blocks (3 rarest title tokens per record, block ≤200),
  22 2. folded-title-prefix blocks (first 40 alnum chars),
  23 3. author+year blocks (first/last author surname prefix + year, ≤60),
  24 4. embedding top-5 cosine blocks over 256-dim source embeddings (|Δyear| ≤ 1).
  25 Result: 11,615,602 candidate pairs (`blocking/candidates.csv`).
  26 
  27 ## Matching
  28 Features per pair: title-token Jaccard; two author signals (flat token Jaccard
  29 plus a refined greedy name-to-name matching over token sets with initials
  30 support, computed for all pairs with title Jaccard ≥ 0.5); year equality /
  31 |Δyear|; page equality when both present; volume/issue equality; journal
  32 compatibility (token Jaccard ≥ 0.5 or abbreviation-compatible = match,
  33 both present and incompatible = conflict); type compatibility.
  34 Decision rule (validated on 99 LLM-teacher seed labels for the
  35 crossref↔openalex pair): weighted score ≥ 0.75 AND title Jaccard ≥ 0.7.
  36 Penalties: |Δyear| ≥ 2 (−0.15), differing both-present pages (−0.15),
  37 conflicting publication types (−0.35; sources classify the same venue
  38 differently often enough that conflict is only partial evidence, but on the
  39 seed labels every type-conflict pair with identical other metadata that the
  40 teacher rejected had this signature), journal conflict (−0.12).
  41 Validation on the seed labels: precision 1.00 (0 FP), recall 0.93 (2 FN, both
  42 type-conflict cases; 38 additional labeled pairs were all negatives not in the
  43 candidate set — all seed positives are covered by my blocking).
  44 The labeling service stalled mid-run (only one of three source pairs returned
  45 its 99 seed labels; active-learning iterations never started), so the final
  46 matcher is the tuned heuristic rather than a trained classifier.
  47 All 11.6M candidate pairs with scores/decisions are in `matching/scored_pairs.csv`
  48 (before any one-to-one step). `correspondences.csv` holds 45,920 accepted edges
  49 after greedy one-to-one assignment (highest score first, each record used once).
  50 
  51 ## Fusion
  52 Clusters = connected components of accepted edges → 136,139 entities.
  53 Deterministic rules: longest ordered author list wins (ties by source priority
  54 crossref > dblp > open_alex); reference/citation counts take the max across
  55 members; publication year by majority vote; other attributes by source priority.
  56 `fusion/provenance.csv` records which member record supplied each value.
  57 
  58 ## Known weaknesses
  59 - Lexical+embedding blocking may still miss heavily rewritten titles.
  60 - Conference/journal twins with equal titles but no page/volume/venue evidence
  61   remain hard; type-conflict pairs are the main residual error source (both FP
  62   and FN per the teacher's own inconsistent judgments).
  63 - OpenAlex/Crossref citation counts differ by crawl date; fusion takes the max.
  64 - Self-measured recall on teacher labels is optimistic (candidates overlap).
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (33 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 crossref,work_type,scholarly_paper,type,1.0
   3 crossref,title_text,scholarly_paper,title,1.0
   4 crossref,contributor_names,scholarly_paper,authors,1.0
   5 crossref,issued_year,scholarly_paper,publication_year,1.0
   6 crossref,container_title,scholarly_paper,journal,1.0
   7 crossref,publisher_name,scholarly_paper,journal,0.5
   8 crossref,volume_id,scholarly_paper,volume,1.0
   9 crossref,issue_id,scholarly_paper,issue,1.0
  10 crossref,page_first,scholarly_paper,first_page,1.0
  11 crossref,page_last,scholarly_paper,last_page,1.0
  12 crossref,reference_total,scholarly_paper,referenced_works_count,1.0
  13 crossref,cited_total,scholarly_paper,cited_by_count,1.0
  14 dblp,entry_type,scholarly_paper,type,1.0
  15 dblp,publication_title,scholarly_paper,title,1.0
  16 dblp,author_list,scholarly_paper,authors,1.0
  17 dblp,pub_year,scholarly_paper,publication_year,1.0
  18 dblp,venue_name,scholarly_paper,journal,1.0
  19 dblp,volume_no,scholarly_paper,volume,1.0
  20 dblp,issue_no,scholarly_paper,issue,1.0
  21 dblp,page_start,scholarly_paper,first_page,1.0
  22 dblp,page_finish,scholarly_paper,last_page,1.0
  23 open_alex,work_kind,scholarly_paper,type,1.0
  24 open_alex,display_title,scholarly_paper,title,1.0
  25 open_alex,authors_list,scholarly_paper,authors,1.0
  26 open_alex,year_published,scholarly_paper,publication_year,1.0
  27 open_alex,source_name,scholarly_paper,journal,1.0
  28 open_alex,volume_tag,scholarly_paper,volume,1.0
  29 open_alex,issue_tag,scholarly_paper,issue,1.0
  30 open_alex,start_page,scholarly_paper,first_page,1.0
  31 open_alex,end_page,scholarly_paper,last_page,1.0
  32 open_alex,refs_count,scholarly_paper,referenced_works_count,1.0
  33 open_alex,citations_count,scholarly_paper,cited_by_count,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 0,
   3  "invocations_left": 12,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 3,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.0444,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.9556
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/424bee884b7c.json (37 lines)>>>
   1 {
   2  "id": "424bee884b7c",
   3  "left_csv": "work/labels/crossref.csv",
   4  "right_csv": "work/labels/open_alex.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "crossref.npy",
   7  "right_emb": "open_alex.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "journal": "journal",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "rtype",
  18   "refs": "refs",
  19   "cited": "cited"
  20  },
  21  "right_schema_map": {
  22   "id": "id",
  23   "title": "title",
  24   "authors": "authors",
  25   "year": "year",
  26   "journal": "journal",
  27   "volume": "volume",
  28   "issue": "issue",
  29   "pages": "pages",
  30   "type": "rtype",
  31   "refs": "refs",
  32   "cited": "cited"
  33  },
  34  "target_size": 1500,
  35  "target_positives": 250,
  36  "run_name": "crossref_openalex"
  37 }
<<<END FILE work/adl/requests/424bee884b7c.json>>>
<<<FILE work/adl/requests/cd01357855e0.json (37 lines)>>>
   1 {
   2  "id": "cd01357855e0",
   3  "left_csv": "work/labels/dblp.csv",
   4  "right_csv": "work/labels/crossref.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "crossref.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "journal": "journal",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "rtype",
  18   "refs": "refs",
  19   "cited": "cited"
  20  },
  21  "right_schema_map": {
  22   "id": "id",
  23   "title": "title",
  24   "authors": "authors",
  25   "year": "year",
  26   "journal": "journal",
  27   "volume": "volume",
  28   "issue": "issue",
  29   "pages": "pages",
  30   "type": "rtype",
  31   "refs": "refs",
  32   "cited": "cited"
  33  },
  34  "target_size": 1500,
  35  "target_positives": 250,
  36  "run_name": "dblp_crossref"
  37 }
<<<END FILE work/adl/requests/cd01357855e0.json>>>
<<<FILE work/adl/requests/e7d41c0a3fe4.json (37 lines)>>>
   1 {
   2  "id": "e7d41c0a3fe4",
   3  "left_csv": "work/labels/dblp.csv",
   4  "right_csv": "work/labels/open_alex.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "open_alex.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "year": "year",
  13   "journal": "journal",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "pages": "pages",
  17   "type": "rtype",
  18   "refs": "refs",
  19   "cited": "cited"
  20  },
  21  "right_schema_map": {
  22   "id": "id",
  23   "title": "title",
  24   "authors": "authors",
  25   "year": "year",
  26   "journal": "journal",
  27   "volume": "volume",
  28   "issue": "issue",
  29   "pages": "pages",
  30   "type": "rtype",
  31   "refs": "refs",
  32   "cited": "cited"
  33  },
  34  "target_size": 1500,
  35  "target_positives": 250,
  36  "run_name": "dblp_openalex"
  37 }
<<<END FILE work/adl/requests/e7d41c0a3fe4.json>>>
<<<FILE work/adl/responses/424bee884b7c.json (35 lines)>>>
   1 {
   2  "id": "424bee884b7c",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/crossref.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_openalex-424bee884b7c/left_full.npy",
  12    "n_rows": 60749,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/open_alex.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_openalex-424bee884b7c/right_full.npy",
  18    "n_rows": 60719,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.04437,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 0,
  27   "invocations_left": 12,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0444,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.9556
  34  }
  35 }
<<<END FILE work/adl/responses/424bee884b7c.json>>>
<<<FILE work/adl/responses/cd01357855e0.json (35 lines)>>>
   1 {
   2  "id": "cd01357855e0",
   3  "ok": false,
   4  "error": "ADL exit -9: ",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/dblp.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-cd01357855e0/left_full.npy",
  12    "n_rows": 60591,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/crossref.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-cd01357855e0/right_full.npy",
  18    "n_rows": 60749,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.0,
  23  "quota_refunded": true,
  24  "invocation": 1,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 15.0
  34  }
  35 }
<<<END FILE work/adl/responses/cd01357855e0.json>>>
<<<FILE work/adl/responses/e7d41c0a3fe4.json (35 lines)>>>
   1 {
   2  "id": "e7d41c0a3fe4",
   3  "ok": false,
   4  "error": "ADL exit -9: ",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/dblp.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_openalex-e7d41c0a3fe4/left_full.npy",
  12    "n_rows": 60591,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/open_alex.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_openalex-e7d41c0a3fe4/right_full.npy",
  18    "n_rows": 60719,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.0,
  23  "quota_refunded": true,
  24  "invocation": 2,
  25  "quota": {
  26   "invocations_used": 1,
  27   "invocations_left": 11,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 2,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 15.0
  34  }
  35 }
<<<END FILE work/adl/responses/e7d41c0a3fe4.json>>>
<<<FILE work/adl/runs/crossref_openalex-424bee884b7c/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same publication of a paper, as it appeared in one venue on one occasion; a paper published again elsewhere, such as a conference paper and its later journal version, is a separate publication.
<<<END FILE work/adl/runs/crossref_openalex-424bee884b7c/entity_definition.txt>>>
<<<FILE work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "title", "authors": "authors", "year": "year", "journal": "journal", "volume": "volume", "issue": "issue", "pages": "pages", "type": "rtype", "refs": "refs", "cited": "cited"}
<<<END FILE work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json>>>
<<<FILE work/adl/runs/crossref_openalex-424bee884b7c/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 530,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 46,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 177205,
  13     "completion_tokens": 69863,
  14     "total_tokens": 247068,
  15     "seed_prompt_tokens": 177205,
  16     "seed_completion_tokens": 69863,
  17     "seed_total_tokens": 247068,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/crossref_openalex-424bee884b7c/run_state.json>>>
<<<FILE work/adl/runs/dblp_crossref-cd01357855e0/run_state.json (62 lines)>>>
   1 {
   2   "stage": "init",
   3   "left_rows": 54745,
   4   "right_rows": 60749,
   5   "left_query_rows": 54745,
   6   "right_index_rows": 60749,
   7   "embedding_dim": 256,
   8   "left_schema_map": {
   9     "id": "id",
  10     "title": "title",
  11     "authors": "authors",
  12     "year": "year",
  13     "journal": "journal",
  14     "volume": "volume",
  15     "issue": "issue",
  16     "pages": "pages",
  17     "type": "rtype",
  18     "refs": "refs",
  19     "cited": "cited"
  20   },
  21   "right_schema_map": {
  22     "id": "id",
  23     "title": "title",
  24     "authors": "authors",
  25     "year": "year",
  26     "journal": "journal",
  27     "volume": "volume",
  28     "issue": "issue",
  29     "pages": "pages",
  30     "type": "rtype",
  31     "refs": "refs",
  32     "cited": "cited"
  33   },
  34   "feature_fields": [
  35     "title",
  36     "brand",
  37     "description",
  38     "price",
  39     "priceCurrency",
  40     "authors",
  41     "year",
  42     "journal",
  43     "volume",
  44     "issue",
  45     "pages",
  46     "type",
  47     "refs",
  48     "cited"
  49   ],
  50   "strict_schema": false,
  51   "token_usage": {
  52     "prompt_tokens": 0,
  53     "completion_tokens": 0,
  54     "total_tokens": 0,
  55     "seed_prompt_tokens": 0,
  56     "seed_completion_tokens": 0,
  57     "seed_total_tokens": 0,
  58     "active_prompt_tokens": 0,
  59     "active_completion_tokens": 0,
  60     "active_total_tokens": 0
  61   }
  62 }
<<<END FILE work/adl/runs/dblp_crossref-cd01357855e0/run_state.json>>>
<<<FILE work/adl/runs/dblp_openalex-e7d41c0a3fe4/run_state.json (62 lines)>>>
   1 {
   2   "stage": "init",
   3   "left_rows": 55457,
   4   "right_rows": 60719,
   5   "left_query_rows": 55457,
   6   "right_index_rows": 60719,
   7   "embedding_dim": 256,
   8   "left_schema_map": {
   9     "id": "id",
  10     "title": "title",
  11     "authors": "authors",
  12     "year": "year",
  13     "journal": "journal",
  14     "volume": "volume",
  15     "issue": "issue",
  16     "pages": "pages",
  17     "type": "rtype",
  18     "refs": "refs",
  19     "cited": "cited"
  20   },
  21   "right_schema_map": {
  22     "id": "id",
  23     "title": "title",
  24     "authors": "authors",
  25     "year": "year",
  26     "journal": "journal",
  27     "volume": "volume",
  28     "issue": "issue",
  29     "pages": "pages",
  30     "type": "rtype",
  31     "refs": "refs",
  32     "cited": "cited"
  33   },
  34   "feature_fields": [
  35     "title",
  36     "brand",
  37     "description",
  38     "price",
  39     "priceCurrency",
  40     "authors",
  41     "year",
  42     "journal",
  43     "volume",
  44     "issue",
  45     "pages",
  46     "type",
  47     "refs",
  48     "cited"
  49   ],
  50   "strict_schema": false,
  51   "token_usage": {
  52     "prompt_tokens": 0,
  53     "completion_tokens": 0,
  54     "total_tokens": 0,
  55     "seed_prompt_tokens": 0,
  56     "seed_completion_tokens": 0,
  57     "seed_total_tokens": 0,
  58     "active_prompt_tokens": 0,
  59     "active_completion_tokens": 0,
  60     "active_total_tokens": 0
  61   }
  62 }
<<<END FILE work/adl/runs/dblp_openalex-e7d41c0a3fe4/run_state.json>>>
<<<FILE work/adl_co.log (38 lines)>>>
   1 labeling request 424bee884b7c submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL timed out after 7200s (spend below is from its checkpoint)
   4 {
   5  "id": "424bee884b7c",
   6  "ok": false,
   7  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/crossref.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_openalex-424bee884b7c/left_full.npy",
  15    "n_rows": 60749,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/open_alex.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/crossref_openalex-424bee884b7c/right_full.npy",
  21    "n_rows": 60719,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.04437,
  26  "quota_refunded": true,
  27  "invocation": 3,
  28  "quota": {
  29   "invocations_used": 0,
  30   "invocations_left": 12,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 3,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.0444,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 14.9556
  37  }
  38 }
<<<END FILE work/adl_co.log>>>
<<<FILE work/adl_dc.log (38 lines)>>>
   1 labeling request cd01357855e0 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL exit -9: 
   4 {
   5  "id": "cd01357855e0",
   6  "ok": false,
   7  "error": "ADL exit -9: ",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/dblp.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-cd01357855e0/left_full.npy",
  15    "n_rows": 60591,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/crossref.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-cd01357855e0/right_full.npy",
  21    "n_rows": 60749,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.0,
  26  "quota_refunded": true,
  27  "invocation": 1,
  28  "quota": {
  29   "invocations_used": 2,
  30   "invocations_left": 10,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 1,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.0,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 15.0
  37  }
  38 }
<<<END FILE work/adl_dc.log>>>
<<<FILE work/adl_do.log (38 lines)>>>
   1 labeling request e7d41c0a3fe4 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL exit -9: 
   4 {
   5  "id": "e7d41c0a3fe4",
   6  "ok": false,
   7  "error": "ADL exit -9: ",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/dblp.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_openalex-e7d41c0a3fe4/left_full.npy",
  15    "n_rows": 60591,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/labels/open_alex.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_openalex-e7d41c0a3fe4/right_full.npy",
  21    "n_rows": 60719,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.0,
  26  "quota_refunded": true,
  27  "invocation": 2,
  28  "quota": {
  29   "invocations_used": 1,
  30   "invocations_left": 11,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 2,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.0,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 15.0
  37  }
  38 }
<<<END FILE work/adl_do.log>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795714828.0682974, "out": "crossref.npy", "n": 60749, "tokens": 2408925, "cost_usd": 0.048178}
   2 {"ts": 1795714890.9659886, "out": "dblp.npy", "n": 60591, "tokens": 2624812, "cost_usd": 0.052496}
   3 {"ts": 1795714955.4469032, "out": "open_alex.npy", "n": 60719, "tokens": 2395884, "cost_usd": 0.047918}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/rebuild.log (39 lines)>>>
   1 crossref 60749
   2 dblp 60591
   3 open_alex 60719
   4 sm_mapping done
   5 records 182059
   6 after rare-token blocking 10550228
   7 after title-prefix blocking 10553135
   8 after author-year blocking 11466963
   9 candidates 11466963
  10 n 182059
  11 existing 11466963
  12 chunk 0 added 16771
  13 chunk 20000 added 39579
  14 chunk 40000 added 57327
  15 chunk 60000 added 73271
  16 chunk 80000 added 88565
  17 chunk 100000 added 103408
  18 chunk 120000 added 115156
  19 chunk 140000 added 132008
  20 chunk 160000 added 147149
  21 chunk 180000 added 148639
  22 total candidates 11615602
  23 pairs 11615602
  24 features saved
  25 jt>=0.8: 136506 jt>=0.9: 134274
  26 refining 165587 pairs
  27 0
  28 20000
  29 40000
  30 60000
  31 80000
  32 100000
  33 120000
  34 140000
  35 160000
  36 saved
  37 scored pairs 11615602 decided match 98037
  38 accepted edges 45906
  39 entities 136153
<<<END FILE work/rebuild.log>>>
<<<FILE work/rebuild2.log (39 lines)>>>
   1 crossref 60749
   2 dblp 60591
   3 open_alex 60719
   4 sm_mapping done
   5 records 182059
   6 after rare-token blocking 10550228
   7 after title-prefix blocking 10553135
   8 after author-year blocking 11466963
   9 candidates 11466963
  10 n 182059
  11 existing 11466963
  12 chunk 0 added 16771
  13 chunk 20000 added 39579
  14 chunk 40000 added 57327
  15 chunk 60000 added 73271
  16 chunk 80000 added 88565
  17 chunk 100000 added 103408
  18 chunk 120000 added 115156
  19 chunk 140000 added 132008
  20 chunk 160000 added 147149
  21 chunk 180000 added 148639
  22 total candidates 11615602
  23 pairs 11615602
  24 features saved
  25 jt>=0.8: 136506 jt>=0.9: 134274
  26 refining 165587 pairs
  27 0
  28 20000
  29 40000
  30 60000
  31 80000
  32 100000
  33 120000
  34 140000
  35 160000
  36 saved
  37 scored pairs 11615602 decided match 98350
  38 accepted edges 45920
  39 entities 136139
<<<END FILE work/rebuild2.log>>>
<<<FILE work/refine.log (11 lines)>>>
   1 refining 165587 pairs
   2 0
   3 20000
   4 40000
   5 60000
   6 80000
   7 100000
   8 120000
   9 140000
  10 160000
  11 saved
<<<END FILE work/refine.log>>>
<<<FILE work/wait2_co.log (1 line)>>>
   1 
<<<END FILE work/wait2_co.log>>>
<<<FILE work/wait_co.log (1 line)>>>
   1 request crossref_openalex-424bee884b7c is still running harness-side. Wait again with `python scripts/adl_label.py --wait crossref_openalex-424bee884b7c`; the response will appear at work/adl/responses/crossref_openalex-424bee884b7c.json. Do NOT resubmit: a new request starts and charges a second labeling run.
<<<END FILE work/wait_co.log>>>
<<<FILE work/wait_dc.log (1 line)>>>
   1 request dblp_crossref-cd01357855e0 is still running harness-side. Wait again with `python scripts/adl_label.py --wait dblp_crossref-cd01357855e0`; the response will appear at work/adl/responses/dblp_crossref-cd01357855e0.json. Do NOT resubmit: a new request starts and charges a second labeling run.
<<<END FILE work/wait_dc.log>>>
<<<FILE work/wait_do.log (1 line)>>>
   1 request dblp_openalex-e7d41c0a3fe4 is still running harness-side. Wait again with `python scripts/adl_label.py --wait dblp_openalex-e7d41c0a3fe4`; the response will appear at work/adl/responses/dblp_openalex-e7d41c0a3fe4.json. Do NOT resubmit: a new request starts and charges a second labeling run.
<<<END FILE work/wait_do.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 336,788,101 bytes; CSV, 11,615,602 data rows; header: id1,id2
submission/correspondences.csv: 1,719,950 bytes; CSV, 45,920 data rows; header: id1,id2,score
submission/fused.csv: 31,004,467 bytes; CSV, 137,048 data rows; header: _id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/fusion/provenance.csv: 43,060,641 bytes; CSV, 1,168,664 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 441,328,534 bytes; CSV, 11,615,602 data rows; header: id1,id2,score,decision
submission/membership.csv: 6,190,863 bytes; CSV, 182,059 data rows; header: record_id,source,cluster_id
submission/normalization/crossref.csv: 14,561,498 bytes; CSV, 61,658 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/dblp.csv: 13,530,443 bytes; CSV, 60,591 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/open_alex.csv: 14,473,950 bytes; CSV, 60,719 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/adl/runs/crossref_openalex-424bee884b7c/faiss_candidates.csv: 74,654,373 bytes; CSV, 1,139,160 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/crossref_openalex-424bee884b7c/left_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/crossref_openalex-424bee884b7c/prefiltered_left.csv: 12,445,686 bytes; CSV, 57,861 data rows; header: id,title,authors,year,journal,volume,issue,pages,rtype,refs,cited
work/adl/runs/crossref_openalex-424bee884b7c/prefiltered_left.npy: 58,325,120 bytes; binary (.npy), not opened
work/adl/runs/crossref_openalex-424bee884b7c/right_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/crossref_openalex-424bee884b7c/right_schema_map.json: 197 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json (shown once)
work/adl/runs/crossref_openalex-424bee884b7c/seed_labels.csv: 7,880 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/crossref_openalex-424bee884b7c/seed_labels_internal.csv: 4,770 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/dblp_crossref-cd01357855e0/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/entity_definition.txt (shown once)
work/adl/runs/dblp_crossref-cd01357855e0/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-cd01357855e0/left_schema_map.json: 197 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref-cd01357855e0/prefiltered_left.csv: 11,070,450 bytes; CSV, 54,745 data rows; header: id,title,authors,year,journal,volume,issue,pages,rtype,refs,cited
work/adl/runs/dblp_crossref-cd01357855e0/prefiltered_left.npy: 56,059,008 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-cd01357855e0/right_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-cd01357855e0/right_schema_map.json: 197 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json (shown once)
work/adl/runs/dblp_openalex-e7d41c0a3fe4/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/entity_definition.txt (shown once)
work/adl/runs/dblp_openalex-e7d41c0a3fe4/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_openalex-e7d41c0a3fe4/left_schema_map.json: 197 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json (shown once)
work/adl/runs/dblp_openalex-e7d41c0a3fe4/prefiltered_left.csv: 11,208,005 bytes; CSV, 55,457 data rows; header: id,title,authors,year,journal,volume,issue,pages,rtype,refs,cited
work/adl/runs/dblp_openalex-e7d41c0a3fe4/prefiltered_left.npy: 56,788,096 bytes; binary (.npy), not opened
work/adl/runs/dblp_openalex-e7d41c0a3fe4/right_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/dblp_openalex-e7d41c0a3fe4/right_schema_map.json: 197 bytes; the same bytes as work/adl/runs/crossref_openalex-424bee884b7c/left_schema_map.json (shown once)
work/auth_refine.npz: 443,006 bytes; binary (.npz), not opened
work/emb/crossref.npy: 62,207,104 bytes; binary (.npy), not opened
work/emb/dblp.npy: 62,045,312 bytes; binary (.npy), not opened
work/emb/open_alex.npy: 62,176,384 bytes; binary (.npy), not opened
work/labels/crossref.csv: 13,351,405 bytes; CSV, 61,658 data rows; header: id,title,authors,year,journal,volume,issue,pages,rtype,refs,cited
work/labels/dblp.csv: 12,239,770 bytes; CSV, 60,591 data rows; header: id,title,authors,year,journal,volume,issue,pages,rtype,refs,cited
work/labels/open_alex.csv: 13,220,743 bytes; CSV, 60,719 data rows; header: id,title,authors,year,journal,volume,issue,pages,rtype,refs,cited
work/pairs_features.npz: 53,427,891 bytes; binary (.npz), not opened
work/recs.json: 90,261,311 bytes; JSON that does not parse
work/wait2_dc.log: 0 bytes; the same bytes as work/wait2_co.log (shown once)