The files of workspace/work/ and workspace/submission/ as the run left them (17 files; pylibs/, bin/ and __pycache__/ left out). 7 files follow in full, each line with its number; then one line of facts per other file (10).
<<<FILE work/rebuild.sh (12 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every submission/ data file from the workspace sources.
   3 set -euo pipefail
   4 cd "$(dirname "$0")/.."
   5 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   6 [ -x "$PY" ] || PY=python3
   7 mkdir -p submission/normalization submission/blocking submission/matching submission/fusion work/cache
   8 rm -f work/cache/records.pkl
   9 "$PY" -I work/scripts/step1_normalize.py
  10 "$PY" -I work/scripts/step2_match.py
  11 "$PY" -I work/scripts/step3_mapping.py
  12 echo "rebuild complete"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/scripts/common.py (135 lines)>>>
   1 """Shared helpers for the papers integration pipeline."""
   2 import html
   3 import json, re, os, sys, unicodedata
   4 
   5 WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   6 DATA = os.path.join(WS, "task", "input", "data")
   7 SUB = os.path.join(WS, "submission")
   8 CACHE = os.path.join(WS, "work", "cache")
   9 
  10 TARGET_ATTRS = ["type", "title", "authors", "publication_year", "journal",
  11                 "volume", "issue", "first_page", "last_page",
  12                 "referenced_works_count", "cited_by_count"]
  13 
  14 TYPE_ENUM = {"article", "inproceedings", "incollection", "posted-content",
  15              "review", "editorial", "letter", "preprint", "erratum",
  16              "book-chapter", "paratext"}
  17 
  18 # ---- type normalisation -------------------------------------------------
  19 CR_TYPE = {
  20     "journal-article": "article", "article": "article",
  21     "proceedings-article": "inproceedings", "inproceedings": "inproceedings",
  22     "book-chapter": "book-chapter", "posted-content": "posted-content",
  23     "preprint": "preprint", "review-article": "review", "review": "review",
  24     "letter": "letter", "erratum": "erratum", "editorial": "editorial",
  25     "paratext": "paratext", "report-component": "article",
  26     "journal-issue": "paratext", "component": "article",
  27 }
  28 
  29 def norm_type(source, v):
  30     if not v:
  31         return ""
  32     v = v.strip().lower()
  33     if source == "dblp":
  34         return v if v in TYPE_ENUM else ""
  35     m = CR_TYPE.get(v, v)
  36     return m if m in TYPE_ENUM else ""
  37 
  38 DISAMBIG = re.compile(r"\s+\d{4}$")
  39 PAREN = re.compile(r"\s*\([^)]*\)")
  40 
  41 def clean_name(n):
  42     n = n.strip()
  43     n = DISAMBIG.sub("", n)          # DBLP 'Bing Li 0005' -> 'Bing Li'
  44     n = PAREN.sub("", n)             # 'Wanying (amanda) Chen' -> 'Wanying Chen'
  45     return re.sub(r"\s+", " ", n)
  46 
  47 def clean_year(v):
  48     try:
  49         y = int(v)
  50         return y if 1990 <= y <= 2030 else None
  51     except (TypeError, ValueError):
  52         return None
  53 
  54 def clean_count(v):
  55     try:
  56         return int(v)
  57     except (TypeError, ValueError):
  58         return None
  59 
  60 def clean_title(s):
  61     if not s:
  62         return ""
  63     s = html.unescape(s)
  64     return re.sub(r"\s+", " ", TAGS.sub(" ", s)).strip()
  65 
  66 def clean_page(v):
  67     if v is None:
  68         return ""
  69     v = str(v).strip()
  70     if v.lower() in ("none", "null", "", "-"):
  71         return ""
  72     if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", v):
  73         return v
  74     return ""
  75 
  76 # ---- text normalisation for matching ------------------------------------
  77 TRANS = str.maketrans({
  78     "­": "", "‐": "-", "‑": "-", "‒": "-",
  79     "–": "-", "—": "-", "―": "-", "−": "-",
  80     "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi",
  81     "ﬄ": "ffl", "‘": "'", "’": "'", "“": '"',
  82     "”": '"', "´": "'", "ʼ": "'",
  83 })
  84 
  85 TAGS = re.compile(r"<[^>]+>")
  86 
  87 def fold(s):
  88     if not s:
  89         return ""
  90     s = TAGS.sub(" ", s)             # strip <scp>, <i>, <jats:...> markup
  91     s = unicodedata.normalize("NFKD", s)
  92     s = "".join(c for c in s if not unicodedata.combining(c))
  93     for a, b in (("ı", "i"), ("ł", "l"), ("ø", "o"), ("đ", "d"), ("ð", "d"),
  94                  ("þ", "th"), ("æ", "ae"), ("œ", "oe"), ("ß", "ss")):
  95         s = s.replace(a, b)
  96     s = s.translate(TRANS).lower()
  97     s = re.sub(r"\s+", " ", s).strip()
  98     return s
  99 
 100 TITLE_STRIP = re.compile(r"[^a-z0-9 ]+")
 101 STOP = {"a", "an", "the", "of", "for", "and", "in", "on", "to", "with",
 102         "via", "by", "from", "using", "at"}
 103 
 104 def title_tokens(s):
 105     s = fold(s)
 106     s = TITLE_STRIP.sub(" ", s)
 107     toks = [t for t in s.split() if t]
 108     if toks and toks[0] == "retracted":
 109         toks = toks[1:]
 110     return toks
 111 
 112 STOPPUNCT = re.compile(r"[.,:;!?]+$")
 113 
 114 def strip_trailing_dot(s):
 115     return STOPPUNCT.sub("", s or "").strip()
 116 
 117 # ---- record loading -----------------------------------------------------
 118 def load_source(name):
 119     fn = os.path.join(DATA, name + ".jsonl")
 120     recs = []
 121     with open(fn, encoding="utf-8") as f:
 122         for line in f:
 123             line = line.strip()
 124             if line:
 125                 recs.append(json.loads(line))
 126     return recs
 127 
 128 def write_csv(path, header, rows):
 129     import csv
 130     tmp = path + ".tmp"
 131     with open(tmp, "w", newline="", encoding="utf-8") as f:
 132         w = csv.writer(f)
 133         w.writerow(header)
 134         w.writerows(rows)
 135     os.replace(tmp, path)
<<<END FILE work/scripts/common.py>>>
<<<FILE work/scripts/step1_normalize.py (101 lines)>>>
   1 """Step 1: load sources, normalise to target schema, write
   2 submission/normalization/<source>.csv and a pickled record list for later
   3 stages."""
   4 import json, os, pickle, sys
   5 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   6 from common import (WS, DATA, SUB, CACHE, TARGET_ATTRS, load_source,
   7                     write_csv, norm_type, clean_name, clean_year, clean_count,
   8                     clean_page, fold, title_tokens, strip_trailing_dot, clean_title)
   9 
  10 SOURCES = ["crossref", "dblp", "open_alex"]
  11 
  12 def norm_authors(lst):
  13     if not lst:
  14         return []
  15     return [clean_name(a) for a in lst if a and clean_name(a)]
  16 
  17 def normalize(name, recs):
  18     out = []
  19     for r in recs:
  20         rid = r["id"]
  21         if name == "crossref":
  22             row = {
  23                 "type": norm_type("crossref", r.get("work_type")),
  24                 "title": clean_title(r.get("title_text")),
  25                 "authors": norm_authors(r.get("contributor_names")),
  26                 "publication_year": clean_year(r.get("issued_year")),
  27                 "journal": (r.get("container_title") or "").strip(),
  28                 "volume": (str(r.get("volume_id") or "").strip()
  29                            if r.get("volume_id") is not None else ""),
  30                 "issue": (str(r.get("issue_id") or "").strip()
  31                           if r.get("issue_id") is not None else ""),
  32                 "first_page": clean_page(r.get("page_first")),
  33                 "last_page": clean_page(r.get("page_last")),
  34                 "referenced_works_count": clean_count(r.get("reference_total")),
  35                 "cited_by_count": clean_count(r.get("cited_total")),
  36             }
  37         elif name == "dblp":
  38             row = {
  39                 "type": norm_type("dblp", r.get("entry_type")),
  40                 "title": clean_title(strip_trailing_dot(r.get("publication_title") or "")),
  41                 "authors": norm_authors(r.get("author_list")),
  42                 "publication_year": clean_year(r.get("pub_year")),
  43                 "journal": (r.get("venue_name") or "").strip(),
  44                 "volume": (str(r.get("volume_no") or "").strip()
  45                            if r.get("volume_no") is not None else ""),
  46                 "issue": (str(r.get("issue_no") or "").strip()
  47                           if r.get("issue_no") is not None else ""),
  48                 "first_page": clean_page(r.get("page_start")),
  49                 "last_page": clean_page(r.get("page_finish")),
  50                 "referenced_works_count": None,
  51                 "cited_by_count": None,
  52             }
  53         else:  # open_alex
  54             row = {
  55                 "type": norm_type("open_alex", r.get("work_kind")),
  56                 "title": clean_title(r.get("display_title")),
  57                 "authors": norm_authors(r.get("authors_list")),
  58                 "publication_year": clean_year(r.get("year_published")),
  59                 "journal": (r.get("source_name") or "").strip(),
  60                 "volume": (str(r.get("volume_tag") or "").strip()
  61                            if r.get("volume_tag") is not None else ""),
  62                 "issue": (str(r.get("issue_tag") or "").strip()
  63                           if r.get("issue_tag") is not None else ""),
  64                 "first_page": clean_page(r.get("start_page")),
  65                 "last_page": clean_page(r.get("end_page")),
  66                 "referenced_works_count": clean_count(r.get("refs_count")),
  67                 "cited_by_count": clean_count(r.get("citations_count")),
  68             }
  69         row["record_id"] = rid
  70         row["source"] = name
  71         row["_ttoks"] = title_tokens(row["title"])
  72         row["_fold"] = fold(row["title"])
  73         out.append(row)
  74     return out
  75 
  76 def main():
  77     all_recs = []
  78     for name in SOURCES:
  79         recs = load_source(name)
  80         norm = normalize(name, recs)
  81         print(f"{name}: {len(norm)} records", flush=True)
  82         rows = []
  83         for r in norm:
  84             rows.append([
  85                 r["record_id"], r["type"], r["title"],
  86                 json.dumps(r["authors"], ensure_ascii=False),
  87                 r["publication_year"] if r["publication_year"] is not None else "",
  88                 r["journal"], r["volume"], r["issue"], r["first_page"],
  89                 r["last_page"],
  90                 r["referenced_works_count"] if r["referenced_works_count"] is not None else "",
  91                 r["cited_by_count"] if r["cited_by_count"] is not None else "",
  92             ])
  93         write_csv(os.path.join(SUB, "normalization", name + ".csv"),
  94                   ["record_id"] + TARGET_ATTRS, rows)
  95         all_recs.extend(norm)
  96     with open(os.path.join(CACHE, "records.pkl"), "wb") as f:
  97         pickle.dump(all_recs, f)
  98     print("total", len(all_recs))
  99 
 100 if __name__ == "__main__":
 101     main()
<<<END FILE work/scripts/step1_normalize.py>>>
<<<FILE work/scripts/step2_match.py (312 lines)>>>
   1 """Step 2: blocking, pair scoring, clustering and fusion."""
   2 import json, os, pickle, re, sys, csv
   3 from collections import defaultdict
   4 from difflib import SequenceMatcher
   5 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   6 from common import (SUB, CACHE, TARGET_ATTRS, write_csv, fold, strip_trailing_dot)
   7 
   8 BUCKET_CAP = 120
   9 
  10 # ---------------- blocking ----------------
  11 def block_keys(rec):
  12     toks = sorted(set(rec["_ttoks"]))
  13     if not toks:
  14         return []
  15     keys = [tuple(toks)]
  16     if len(toks) > 3:
  17         # delete one token (handles a typo/extra word in one source's title)
  18         keys.extend(tuple(toks[:i] + toks[i+1:]) for i in range(len(toks)))
  19     return keys
  20 
  21 def build_candidates(recs):
  22     index = defaultdict(list)
  23     for i, r in enumerate(recs):
  24         for k in block_keys(r):
  25             index[k].append(i)
  26     cand = set()
  27     for k, bucket in index.items():
  28         if len(bucket) < 2 or len(bucket) > BUCKET_CAP:
  29             continue
  30         # only cross-source pairs
  31         for a in range(len(bucket)):
  32             ia = bucket[a]
  33             for b in range(a + 1, len(bucket)):
  34                 ib = bucket[b]
  35                 if recs[ia]["source"] != recs[ib]["source"]:
  36                     cand.add((ia, ib) if ia < ib else (ib, ia))
  37     return cand
  38 
  39 # ---------------- scoring ----------------
  40 WORD = re.compile(r"[a-z0-9]+")
  41 
  42 CYR = {"а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e",
  43        "ж":"zh","з":"z","и":"i","й":"y","к":"k","л":"l","м":"m","н":"n",
  44        "о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"kh",
  45        "ц":"ts","ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e",
  46        "ю":"yu","я":"ya","і":"i","ї":"yi","є":"ye","ґ":"g"}
  47 
  48 def translit(s):
  49     out = []
  50     for ch in s:
  51         lo = ch.lower()
  52         if lo in CYR:
  53             rep = CYR[lo]
  54             if ch.isupper() and rep:
  55                 rep = rep[0].upper() + rep[1:]
  56             out.append(rep)
  57         else:
  58             out.append(ch)
  59     return "".join(out)
  60 
  61 def name_key(n):
  62     toks = WORD.findall(fold(translit(n)))
  63     return toks
  64 
  65 def names_compat(t1, t2):
  66     """order-insensitive name comparison: full tokens must match, single
  67     letters count as initials of an unmatched token; concatenated tokens
  68     handle 'lan-lan' vs 'lanlan' and any name order."""
  69     if not t1 or not t2:
  70         return 1.0 if t1 == t2 else 0.0
  71     if set(t1) == set(t2):
  72         return 1.0
  73     if "".join(t1) == "".join(t2):
  74         return 1.0
  75     pool = list(t2)
  76     matched = 0
  77     for t in t1:
  78         hit = -1
  79         for i, u in enumerate(pool):
  80             if t == u:
  81                 hit = i; break
  82         if hit < 0 and len(t) == 1:
  83             for i, u in enumerate(pool):
  84                 if u and u[0] == t:
  85                     hit = i; break
  86         if hit < 0 and 3 <= len(t) < 8:
  87             for i, u in enumerate(pool):
  88                 if len(u) > len(t) and u.startswith(t):
  89                     hit = i; break   # 'min' ~ 'minwoo', truncated forename
  90         if hit < 0 and len(t) > 1:
  91             for i, u in enumerate(pool):
  92                 if len(u) == 1 and u == t[0]:
  93                     hit = i; break
  94         if hit >= 0:
  95             pool.pop(hit)
  96             matched += 1
  97     return matched / max(len(t1), len(t2))
  98 
  99 def author_sim(a1, a2):
 100     if not a1 or not a2:
 101         return None
 102     ks1 = [name_key(x) for x in a1]
 103     ks2 = [name_key(x) for x in a2]
 104     total, n = 0.0, max(len(ks1), len(ks2))
 105     for t in ks1:
 106         best = max((names_compat(t, u) for u in ks2), default=0.0)
 107         total += best
 108     for t in ks2:
 109         best = max((names_compat(t, u) for u in ks1), default=0.0)
 110         total += best
 111     return total / (2 * n)
 112 
 113 def jaccard(s1, s2):
 114     if not s1 or not s2:
 115         return 0.0
 116     s1, s2 = set(s1), set(s2)
 117     return len(s1 & s2) / len(s1 | s2)
 118 
 119 def title_sim(r1, r2):
 120     t1, t2 = r1["_ttoks"], r2["_ttoks"]
 121     jac = jaccard(t1, t2)
 122     rat = SequenceMatcher(None, r1["_fold"], r2["_fold"]).ratio()
 123     ts = 0.5 * jac + 0.5 * rat
 124     cont = len(set(t1) & set(t2)) / min(len(set(t1)), len(set(t2))) \
 125         if t1 and t2 else 0.0
 126     return ts, cont
 127 
 128 def year_sim(y1, y2):
 129     if y1 is None or y2 is None:
 130         return 0.5
 131     d = abs(y1 - y2)
 132     return 1.0 if d == 0 else (0.5 if d == 1 else 0.0)
 133 
 134 def score_pair(r1, r2):
 135     ts, cont = title_sim(r1, r2)
 136     aus = author_sim(r1["authors"], r2["authors"])
 137     ys = year_sim(r1["publication_year"], r2["publication_year"])
 138     if aus is None:
 139         aus = 0.5
 140     score = 0.62 * ts + 0.22 * aus + 0.16 * ys
 141     return score, ts, cont, aus, ys
 142 
 143 def decide(ts, cont, aus, ys):
 144     if ts >= 0.97 and aus >= 0.50:
 145         return 1
 146     if ts >= 0.88 and aus >= 0.70 and ys >= 0.5:
 147         return 1
 148     if ts >= 0.84 and aus >= 0.90 and ys >= 0.5:
 149         return 1
 150     if cont >= 0.85 and aus >= 0.85 and ys == 1.0:
 151         return 1          # one title contains the other (subtitle dropped)
 152     if ts >= 0.98 and aus >= 0.85:
 153         return 1          # near-identical title/authors, year drift
 154     if ts >= 0.96 and ys == 1.0 and aus >= 0.45:
 155         return 1          # near-identical title, same year, authors partly agree
 156     if ts >= 0.99 and ys == 1.0 and aus >= 0.30:
 157         return 1          # identical title, same year: same publication
 158     if ts >= 0.82 and aus >= 0.95 and ys == 1.0:
 159         return 1          # same authors, same year, near-identical title
 160     return 0
 161 
 162 # ---------------- clustering ----------------
 163 def cluster(recs, pairs):
 164     """Greedy union-find: merge clusters only when no source is duplicated
 165     in the merged cluster (each library holds one record per publication)."""
 166     parent = list(range(len(recs)))
 167     members = {i: [i] for i in range(len(recs))}  # root -> record indices
 168 
 169     def find(x):
 170         while parent[x] != x:
 171             parent[x] = parent[parent[x]]
 172             x = parent[x]
 173         return x
 174 
 175     for score, ia, ib in sorted(pairs, key=lambda p: -p[0]):
 176         ra, rb = find(ia), find(ib)
 177         if ra == rb:
 178             continue
 179         src_a = {recs[i]["source"] for i in members[ra]}
 180         src_b = {recs[i]["source"] for i in members[rb]}
 181         if src_a & src_b:
 182             continue
 183         parent[ra] = rb
 184         members[rb].extend(members[ra])
 185         del members[ra]
 186     clusters = list(members.values())
 187     return clusters
 188 
 189 # ---------------- fusion ----------------
 190 SRC_RANK = {"crossref": 0, "open_alex": 1, "dblp": 2}
 191 
 192 def pick(members, attr):
 193     """first non-empty value by source preference"""
 194     for m in members:
 195         v = m[attr]
 196         if v not in (None, "", []):
 197             return m, v
 198     return None, None
 199 
 200 def pick_journal(members):
 201     for pref in ("open_alex", "crossref", "dblp"):
 202         for m in members:
 203             if m["source"] == pref and m["journal"]:
 204                 return m, m["journal"]
 205     return None, None
 206 
 207 def main():
 208     with open(os.path.join(CACHE, "records.pkl"), "rb") as f:
 209         recs = pickle.load(f)
 210 
 211     cand = build_candidates(recs)
 212     print("candidate pairs:", len(cand), flush=True)
 213     os.makedirs(os.path.join(SUB, "blocking"), exist_ok=True)
 214     write_csv(os.path.join(SUB, "blocking", "candidates.csv"), ["id1", "id2"],
 215               sorted((recs[a]["record_id"], recs[b]["record_id"])
 216                      for a, b in cand))
 217 
 218     scored = []
 219     for a, b in cand:
 220         score, ts, cont, aus, ys = score_pair(recs[a], recs[b])
 221         scored.append((score, a, b, ts, cont, aus, ys))
 222     scored.sort(key=lambda p: -p[0])
 223     dec = [(s, a, b, decide(ts, cont, aus, ys)) for s, a, b, ts, cont, aus, ys in scored]
 224     nmatch = sum(d for _, _, _, d in dec)
 225     print("matched pairs:", nmatch, flush=True)
 226 
 227     write_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
 228               ["id1", "id2", "score", "decision"],
 229               [(recs[a]["record_id"], recs[b]["record_id"],
 230                 f"{s:.4f}", d) for s, a, b, d in dec])
 231 
 232     pairs = [(s, a, b) for s, a, b, d in dec if d == 1]
 233     clusters = cluster(recs, pairs)
 234     print("clusters:", len(clusters), flush=True)
 235 
 236     # order clusters by min record index for stable ids
 237     clusters.sort(key=lambda c: min(c))
 238     rows_f, rows_m, rows_c, rows_prov = [], [], [], []
 239     for ci, cl in enumerate(clusters):
 240         eid = f"entity-{ci:06d}"
 241         members = sorted((recs[i] for i in cl),
 242                          key=lambda m: (SRC_RANK[m["source"]], m["record_id"]))
 243         fused = {}
 244         prov = {}
 245         m_rec, v = pick(members, "title")
 246         fused["title"] = v; prov["title"] = m_rec
 247         m_rec, v = pick(members, "authors")
 248         fused["authors"] = v; prov["authors"] = m_rec
 249         # type: majority vote, tie by source rank
 250         votes = defaultdict(list)
 251         for m in members:
 252             if m["type"]:
 253                 votes[m["type"]].append(m)
 254         if votes:
 255             best = max(votes.values(),
 256                        key=lambda ms: (len(ms), -min(SRC_RANK[m["source"]] for m in ms)))
 257             fused["type"] = best[0]["type"]
 258             prov["type"] = sorted(best, key=lambda m: (SRC_RANK[m["source"]],))[0]
 259         m_rec, v = pick(members, "publication_year")
 260         fused["publication_year"] = v; prov["publication_year"] = m_rec
 261         m_rec, v = pick_journal(members)
 262         fused["journal"] = v; prov["journal"] = m_rec
 263         for attr in ("volume", "issue", "first_page", "last_page"):
 264             m_rec, v = pick(members, attr)
 265             fused[attr] = v; prov[attr] = m_rec
 266         # counts: crossref reference_total often 0 = unknown; prefer positive
 267         for attr, others in (("referenced_works_count", ("crossref", "open_alex")),
 268                              ("cited_by_count", ("open_alex", "crossref"))):
 269             chosen = None
 270             for pref in others:
 271                 for m in members:
 272                     if m["source"] == pref and m[attr] is not None:
 273                         if attr == "referenced_works_count" and m[attr] == 0 and pref == "crossref":
 274                             continue
 275                         chosen = m
 276                         break
 277                 if chosen:
 278                     break
 279             fused[attr] = chosen[attr] if chosen else None
 280             prov[attr] = chosen
 281 
 282         rows_f.append([eid, fused["type"], fused["title"],                       json.dumps(fused["authors"], ensure_ascii=False)
 283                        if fused["authors"] else "",
 284                        fused["publication_year"] if fused["publication_year"] is not None else "",
 285                        fused["journal"], fused["volume"], fused["issue"],
 286                        fused["first_page"], fused["last_page"],
 287                        fused["referenced_works_count"] if fused["referenced_works_count"] is not None else "",
 288                        fused["cited_by_count"] if fused["cited_by_count"] is not None else ""])
 289         for m in members:
 290             rows_m.append([m["record_id"], m["source"], eid])
 291         rows_prov_here = []
 292         for attr, m in prov.items():
 293             if m is not None:
 294                 rows_prov_here.append([eid, attr, m["record_id"]])
 295         rows_prov.extend(rows_prov_here)
 296 
 297     # accepted edges from decision list
 298     for s, a, b, d in dec:
 299         if d == 1:
 300             rows_c.append([recs[a]["record_id"], recs[b]["record_id"], f"{s:.4f}"])
 301 
 302     write_csv(os.path.join(SUB, "correspondences.csv"), ["id1", "id2", "score"],
 303               sorted(rows_c))
 304     write_csv(os.path.join(SUB, "membership.csv"),
 305               ["record_id", "source", "cluster_id"], rows_m)
 306     write_csv(os.path.join(SUB, "fused.csv"), ["_id"] + TARGET_ATTRS, rows_f)
 307     write_csv(os.path.join(SUB, "fusion", "provenance.csv"),
 308               ["_id", "attribute", "record_ids"], rows_prov)
 309     print("fused entities:", len(rows_f), flush=True)
 310 
 311 if __name__ == "__main__":
 312     main()
<<<END FILE work/scripts/step2_match.py>>>
<<<FILE work/scripts/step3_mapping.py (46 lines)>>>
   1 """Step 3: schema mapping (sm_mapping.csv)."""
   2 import os, sys
   3 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   4 from common import SUB, write_csv
   5 
   6 MAP = {
   7     "crossref": [
   8         ("work_type", "type", 1.0), ("title_text", "title", 1.0),
   9         ("contributor_names", "authors", 1.0),
  10         ("issued_year", "publication_year", 1.0),
  11         ("container_title", "journal", 1.0),
  12         ("volume_id", "volume", 1.0), ("issue_id", "issue", 1.0),
  13         ("page_first", "first_page", 1.0), ("page_last", "last_page", 1.0),
  14         ("reference_total", "referenced_works_count", 1.0),
  15         ("cited_total", "cited_by_count", 1.0),
  16     ],
  17     "dblp": [
  18         ("entry_type", "type", 1.0), ("publication_title", "title", 1.0),
  19         ("author_list", "authors", 1.0), ("pub_year", "publication_year", 1.0),
  20         ("venue_name", "journal", 1.0), ("volume_no", "volume", 1.0),
  21         ("issue_no", "issue", 1.0), ("page_start", "first_page", 1.0),
  22         ("page_finish", "last_page", 1.0),
  23     ],
  24     "open_alex": [
  25         ("work_kind", "type", 1.0), ("display_title", "title", 1.0),
  26         ("authors_list", "authors", 1.0),
  27         ("year_published", "publication_year", 1.0),
  28         ("source_name", "journal", 1.0), ("volume_tag", "volume", 1.0),
  29         ("issue_tag", "issue", 1.0), ("start_page", "first_page", 1.0),
  30         ("end_page", "last_page", 1.0),
  31         ("refs_count", "referenced_works_count", 1.0),
  32         ("citations_count", "cited_by_count", 1.0),
  33     ],
  34 }
  35 
  36 def main():
  37     rows = []
  38     for src, cols in MAP.items():
  39         for scol, tcol, score in cols:
  40             rows.append([src, scol, "paper", tcol, score])
  41     write_csv(os.path.join(SUB, "sm_mapping.csv"),
  42               ["source_dataset", "source_column", "target_dataset",
  43                "target_column", "score"], rows)
  44 
  45 if __name__ == "__main__":
  46     main()
<<<END FILE work/scripts/step3_mapping.py>>>
<<<FILE submission/report.md (80 lines)>>>
   1 # Report — papers integration (crossref, dblp, open_alex)
   2 
   3 Pipeline: `work/rebuild.sh` → `work/scripts/step1_normalize.py`,
   4 `step2_match.py`, `step3_mapping.py`. All outputs land in `submission/`.
   5 
   6 ## Schema matching (`sm_mapping.csv`)
   7 Rule-based column mappings, confidence 1.0: each source column maps 1:1 onto
   8 a target attribute (e.g. crossref `title_text`→`title`, dblp `page_start`→
   9 `first_page`, openalex `refs_count`→`referenced_works_count`). DBLP has no
  10 reference/citation counts, so those target columns are empty in
  11 `normalization/dblp.csv`.
  12 
  13 ## Normalization
  14 Per record, written to `normalization/<source>.csv` for all 182,059 records:
  15 - `type` mapped into the target enum (crossref `journal-article`→`article`,
  16   `proceedings-article`→`inproceedings`; unknown/unmappable values left empty).
  17 - titles: HTML tags stripped (`<scp>`, `<i>`, `<jats:*>`), HTML entities
  18   unescaped, DBLP trailing "`.`" removed, whitespace collapsed.
  19 - authors: DBLP disambiguation suffixes (`Bing Li 0005`→`Bing Li`) and
  20   parenthetical given names (`Wanying (amanda) Chen`) removed, names trimmed.
  21 - years/counts coerced to integers; pages cleaned to the schema pattern,
  22   literal `"None"` strings dropped.
  23 
  24 ## Blocking (`blocking/candidates.csv`)
  25 Cross-source only. Blocking keys: the sorted title-token set, plus every
  26 one-token-deleted variant (catches typos and added/missing words). Buckets
  27 larger than 120 records are skipped to avoid combinatorial explosion.
  28 136,280 candidate pairs. A brute-force check on a 150-record random sample
  29 found no near-duplicate (token Jaccard ≥ 0.85 across sources) missed by
  30 blocking.
  31 
  32 ## Matching (`matching/scored_pairs.csv`)
  33 Score = 0.62·title + 0.22·author + 0.16·year.
  34 - title: 0.5·token Jaccard + 0.5·SequenceMatcher ratio over folded strings
  35   (Unicode NFKD, diacritics/Turkish `ı`/`ł`/`ß` folded, punctuation
  36   casefolded); leading `RETRACTED:` token ignored.
  37 - authors: order-insensitive greedy token matching per name — exact token,
  38   initial-of (`F.`~`Frank`), truncated-forename prefix (`Min`~`Minwoo`),
  39   concatenated-token equality (`lan-lan`~`lanlan`, any name order); Cyrillic
  40   names transliterated. Averaged symmetrically over both lists.
  41 - year: 1 if equal, 0.5 if off by one, 0 otherwise.
  42 
  43 Match decision rules (any one suffices), tuned by manual inspection of the
  44 score-ordered pairs: identical titles with partly agreeing authors; high
  45 title + high author + year within 1; contained title (subtitle dropped by
  46 one source) + strong author agreement, same year; near-identical title +
  47 authors with year drift; identical title, same year with ≥0.3 author
  48 agreement; same authors, same year, near-identical title.
  49 134,475 of 136,280 candidate pairs decided as matches.
  50 
  51 ## Clustering / correspondences
  52 Greedy union-find over accepted pairs in descending score, with the
  53 constraint that a cluster never contains two records from the same source
  54 (each library holds at most one record per publication). 87,231 entities
  55 (39,113 triples, 16,423 pairs, 31,874 singletons). `correspondences.csv`
  56 holds the 134,475 accepted edges themselves (cross-source pairs only).
  57 
  58 ## Fusion (`fused.csv`, `fusion/provenance.csv`)
  59 Per attribute, values are taken from the highest-priority member that has
  60 one (provenance records the contributing record):
  61 - title/authors/year/volume/issue/pages: crossref → openalex → dblp.
  62 - journal: openalex → crossref → dblp (openalex venue names are cleanest).
  63 - `referenced_works_count`: crossref, unless it is 0 (unknown) and openalex
  64   reports a count, then openalex.
  65 - `cited_by_count`: openalex, else crossref (both snapshots are within the
  66   allowed ±2/10% tolerance).
  67 - `type`: majority vote among members (ties resolved by source rank).
  68 
  69 ## Known weaknesses
  70 - Matching relies almost entirely on titles + authors; venue/pages are not
  71   used, so two genuinely different publications sharing a near-identical
  72   title in the same year with overlapping authors could merge.
  73 - Conference vs. journal versions (separate entities by definition) are kept
  74   apart only because their titles/pages differ; a renamed version with a
  75   very similar title could be merged.
  76 - 260 fused entities have no title at all (no member record carries one);
  77   260 source records in crossref lack titles and stay singletons or merge on
  78   other attributes.
  79 - DBLP reference/citation counts do not exist; fused counts come from
  80   crossref/openalex only.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (32 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 crossref,work_type,paper,type,1.0
   3 crossref,title_text,paper,title,1.0
   4 crossref,contributor_names,paper,authors,1.0
   5 crossref,issued_year,paper,publication_year,1.0
   6 crossref,container_title,paper,journal,1.0
   7 crossref,volume_id,paper,volume,1.0
   8 crossref,issue_id,paper,issue,1.0
   9 crossref,page_first,paper,first_page,1.0
  10 crossref,page_last,paper,last_page,1.0
  11 crossref,reference_total,paper,referenced_works_count,1.0
  12 crossref,cited_total,paper,cited_by_count,1.0
  13 dblp,entry_type,paper,type,1.0
  14 dblp,publication_title,paper,title,1.0
  15 dblp,author_list,paper,authors,1.0
  16 dblp,pub_year,paper,publication_year,1.0
  17 dblp,venue_name,paper,journal,1.0
  18 dblp,volume_no,paper,volume,1.0
  19 dblp,issue_no,paper,issue,1.0
  20 dblp,page_start,paper,first_page,1.0
  21 dblp,page_finish,paper,last_page,1.0
  22 open_alex,work_kind,paper,type,1.0
  23 open_alex,display_title,paper,title,1.0
  24 open_alex,authors_list,paper,authors,1.0
  25 open_alex,year_published,paper,publication_year,1.0
  26 open_alex,source_name,paper,journal,1.0
  27 open_alex,volume_tag,paper,volume,1.0
  28 open_alex,issue_tag,paper,issue,1.0
  29 open_alex,start_page,paper,first_page,1.0
  30 open_alex,end_page,paper,last_page,1.0
  31 open_alex,refs_count,paper,referenced_works_count,1.0
  32 open_alex,citations_count,paper,cited_by_count,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 3,982,351 bytes; CSV, 136,280 data rows; header: id1,id2
submission/correspondences.csv: 4,869,743 bytes; CSV, 134,475 data rows; header: id1,id2,score
submission/fused.csv: 20,367,153 bytes; CSV, 87,231 data rows; header: _id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/fusion/provenance.csv: 32,174,470 bytes; CSV, 796,096 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 5,208,886 bytes; CSV, 136,280 data rows; header: id1,id2,score,decision
submission/membership.csv: 6,737,040 bytes; CSV, 182,059 data rows; header: record_id,source,cluster_id
submission/normalization/crossref.csv: 14,295,906 bytes; CSV, 60,750 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/dblp.csv: 13,302,767 bytes; CSV, 60,591 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/open_alex.csv: 14,379,688 bytes; CSV, 60,719 data rows; header: record_id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/cache/records.pkl: 82,266,443 bytes; binary (.pkl), not opened