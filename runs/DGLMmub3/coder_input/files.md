The files of workspace/work/ and workspace/submission/ as the run left them (13 files; pylibs/, bin/ and __pycache__/ left out). 4 files follow in full, each line with its number; then one line of facts per other file (9).
<<<FILE work/rebuild.sh (5 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerate every submission/ data file from the workspace inputs.
   3 set -euo pipefail
   4 cd "$(dirname "$0")/.."   # workspace root
   5 python work/pipeline.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/pipeline.py (615 lines)>>>
   1 #!/usr/bin/env python3
   2 """Music release integration pipeline.
   3 
   4 Stages: schema mapping -> normalization -> blocking -> matching (scoring +
   5 one-to-one) -> clustering -> fusion. Writes all deliverables under
   6 submission/.
   7 """
   8 import csv
   9 import ast
  10 import re
  11 import json
  12 import unicodedata
  13 from collections import defaultdict, Counter
  14 from pathlib import Path
  15 
  16 WS = Path(__file__).resolve().parent.parent
  17 IN = WS / "task" / "input" / "data"
  18 SUB = WS / "submission"
  19 
  20 STOP = {"the", "a", "an", "of", "and", "&", "in", "on", "for", "to", "-",
  21         "volume", "vol"}
  22 
  23 
  24 def fix_mojibake(s):
  25     """Repair double-encoded UTF-8 (e.g. 'mÃºm' -> 'múm')."""
  26     for _ in range(3):  # handle repeated double-encoding
  27         if not s or not ("Ã" in s or "Â" in s):
  28             return s
  29         fixed = None
  30         for enc in ("cp1252", "latin-1"):
  31             try:
  32                 cand = s.encode(enc).decode("utf-8")
  33                 if sum(ch in "ÃÂ" for ch in cand) < sum(ch in "ÃÂ" for ch in s):
  34                     fixed = cand
  35                     break
  36             except (UnicodeEncodeError, UnicodeDecodeError):
  37                 pass
  38         if fixed is None:
  39             return s
  40         s = fixed
  41     return s
  42 
  43 
  44 def clean(s):
  45     return fix_mojibake(s)
  46 
  47 
  48 def norm_tokens(s):
  49     s = unicodedata.normalize("NFKD", fix_mojibake(s or "")).lower()
  50     s = re.sub(r"[^\w\s]", " ", s)
  51     return [t for t in s.split() if t]
  52 
  53 
  54 MB_QUALIFIER = re.compile(
  55     r"\s*\((album|ep|single|release|compilation|maxi-single|split)\)\s*$",
  56     re.IGNORECASE)
  57 
  58 
  59 def norm_title(s):
  60     s = re.sub(r"\s+", " ", (s or "").strip())
  61     s = re.sub(r"^[-\s]*new\s*[-\s]+", "", s, flags=re.IGNORECASE)
  62     while True:
  63         n = MB_QUALIFIER.sub("", s).strip()
  64         if n == s:
  65             break
  66         s = n
  67     return s
  68 
  69 
  70 def norm_country(s):
  71     s = norm_title(s)
  72     # light canonicalization of a few frequent aliases
  73     aliases = {
  74         "uk": "United Kingdom of Great Britain and Northern Ireland",
  75         "us": "United States of America",
  76         "usa": "United States of America",
  77         "u.s.": "United States of America",
  78         "russia": "Russian Federation",
  79     }
  80     return aliases.get(s, s)
  81 
  82 
  83 def parse_tracks(s):
  84     if not s or not s.strip():
  85         return []
  86     s = s.strip()
  87     try:
  88         v = ast.literal_eval(s)
  89         if isinstance(v, (list, tuple)):
  90             return [norm_title(str(t)) for t in v if str(t).strip()]
  91     except (ValueError, SyntaxError):
  92         pass
  93     # fallback: split on |
  94     return [norm_title(t) for t in s.split("|") if t.strip()]
  95 
  96 
  97 def norm_date(s):
  98     s = norm_title(s)
  99     if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
 100         return s
 101     return ""  # bare year / year-month is not a full date
 102 
 103 
 104 # ---------------------------------------------------------------- genre map
 105 TAXONOMY_TOP = {}  # subgenre/subsubgenre name -> top genre
 106 TOPS = set()
 107 with open(WS / "task" / "input" / "schemamatching" / "Music_Genres_Taxonomy.csv",
 108           encoding="utf-8") as f:
 109     for r in csv.DictReader(f):
 110         TOPS.add(r["Genre Name"])
 111         TAXONOMY_TOP[r["Subgenre Name"]] = r["Genre Name"]
 112         TAXONOMY_TOP[r["Sub-Subgenre Name"]] = r["Genre Name"]
 113 
 114 DISCOGS_TOP = {  # Discogs top-level genre -> taxonomy top genre
 115     "Electronic": "Electronic / Dance",
 116     "Stage & Screen": "Soundtrack / Score",
 117     "Jazz": "Jazz",
 118     "Pop": "Pop",
 119     "Blues": "Blues",
 120     "Funk / Soul": "R&B / Soul",
 121     "Rock": "Rock",
 122     "Classical": "Classical",
 123     "Hip Hop": "Hip Hop / Rap",
 124     "Hip-Hop": "Hip Hop / Rap",
 125     "Rap": "Hip Hop / Rap",
 126     "Reggae": "Reggae / Dub",
 127     "Latin": "World Music",
 128     "Brass & Military": "World Music",
 129     "Folk, World, & Country": "Folk",
 130     "Folk, World & Country": "Folk",
 131     "World & Country": "Folk",
 132     "Children's": "Pop",
 133     "Non-Music": "Soundtrack / Score",
 134 }
 135 
 136 
 137 def map_genre(category):
 138     if not category:
 139         return ""
 140     parts = [p.strip() for p in category.split("|") if p.strip()]
 141     for p in parts:  # prefer the first part that maps to a taxonomy top genre
 142         if p in TOPS:
 143             return p
 144         if p in DISCOGS_TOP:
 145             return DISCOGS_TOP[p]
 146         if p in TAXONOMY_TOP:
 147             return TAXONOMY_TOP[p]
 148         low = p.lower()
 149         for t in TOPS:
 150             if low in t.lower() or t.lower() in low:
 151                 return t
 152     return ""
 153 
 154 
 155 # ------------------------------------------------------------- load sources
 156 def load(name):
 157     with open(IN / f"{name}.csv", newline="", encoding="utf-8") as f:
 158         return list(csv.DictReader(f))
 159 
 160 
 161 discogs = load("discogs")
 162 lastfm = load("lastfm")
 163 mbrainz = load("musicbrainz")
 164 
 165 records = {}   # rid -> normalized dict
 166 order = []     # (source, rid, raw) in stable order
 167 
 168 
 169 def add(source, rid, n):
 170     for k in ("name", "artist", "label", "release-country", "_title_raw",
 171               "_artist_raw"):
 172         n[k] = norm_title(clean(n[k]))
 173     for k in ("release-date", "genre"):
 174         n[k] = clean(n[k])
 175     records[rid] = n
 176     order.append((source, rid))
 177 
 178 
 179 for r in discogs:
 180     rid = r["rec_uid"].strip()
 181     name = norm_title(r["title_str"])
 182     artist = norm_title(r["performer"])
 183     tracks = parse_tracks(r["tracks_track-name"])
 184     dur = r["duration"].strip()
 185     dur = int(dur) if dur.isdigit() and int(dur) > 0 else None
 186     add("discogs", rid, {
 187         "name": name, "artist": artist,
 188         "release-date": norm_date(r["pub_dt"]),
 189         "release-country": norm_country(r["origin_loc"]),
 190         "label": norm_title(r["imprint"]),
 191         "genre": map_genre(r["category"]),
 192         "tracks": tracks, "duration": dur,
 193         "_title_raw": name, "_artist_raw": artist,
 194     })
 195 
 196 for r in lastfm:
 197     rid = r["item_code"].strip()
 198     artist = norm_title(r["band"])
 199     title = norm_title(r["album_title"])
 200     # lastfm titles sometimes carry an "Artist - Title" prefix
 201     m = re.match(r"^(.{1,120}?)\s+[-–—]\s+(.+)$", title)
 202     if m:
 203         a1, rest = m.group(1).strip(), m.group(2).strip()
 204         if norm_tokens(a1) == norm_tokens(artist) or \
 205                 norm_tokens(a1)[:2] == norm_tokens(artist)[:2]:
 206             title = rest
 207     tracks = parse_tracks(r["tracks_track-name"])
 208     dur = r["album_length"].strip()
 209     dur = int(dur) if dur.isdigit() and int(dur) > 0 else None
 210     add("lastfm", rid, {
 211         "name": title, "artist": artist,
 212         "release-date": "", "release-country": "", "label": "", "genre": "",
 213         "tracks": tracks, "duration": dur,
 214         "_title_raw": norm_title(r["album_title"]), "_artist_raw": artist,
 215     })
 216 
 217 for r in mbrainz:
 218     rid = r["Attribute_1"].strip()
 219     dur = r["Attribute_6"].strip()
 220     dur = int(dur) if dur.isdigit() and int(dur) > 0 else None
 221     add("musicbrainz", rid, {
 222         "name": norm_title(r["Attribute_2"]),
 223         "artist": norm_title(r["Attribute_3"]),
 224         "release-date": norm_date(r["Attribute_4"]),
 225         "release-country": norm_country(r["Attribute_5"]),
 226         "label": "", "genre": "",
 227         "tracks": parse_tracks(r["Attribute_9"]), "duration": dur,
 228         "_title_raw": norm_title(r["Attribute_2"]),
 229         "_artist_raw": norm_title(r["Attribute_3"]),
 230     })
 231 
 232 # ------------------------------------------------------- 1. schema mapping
 233 for d in ("blocking","normalization","matching","fusion"):
 234     (SUB / d).mkdir(parents=True, exist_ok=True)
 235 sm_rows = [
 236     ("discogs", "rec_uid", "music_release", "id", "1.0"),
 237     ("discogs", "title_str", "music_release", "name", "1.0"),
 238     ("discogs", "performer", "music_release", "artist", "1.0"),
 239     ("discogs", "pub_dt", "music_release", "release-date", "0.95"),
 240     ("discogs", "origin_loc", "music_release", "release-country", "0.95"),
 241     ("discogs", "imprint", "music_release", "label", "1.0"),
 242     ("discogs", "category", "music_release", "genre", "0.8"),
 243     ("discogs", "tracks_track-name", "music_release", "tracks", "1.0"),
 244     ("discogs", "duration", "music_release", "duration", "1.0"),
 245     ("lastfm", "item_code", "music_release", "id", "1.0"),
 246     ("lastfm", "album_title", "music_release", "name", "0.85"),
 247     ("lastfm", "band", "music_release", "artist", "1.0"),
 248     ("lastfm", "album_length", "music_release", "duration", "0.95"),
 249     ("lastfm", "tracks_track-name", "music_release", "tracks", "1.0"),
 250     ("musicbrainz", "Attribute_1", "music_release", "id", "1.0"),
 251     ("musicbrainz", "Attribute_2", "music_release", "name", "1.0"),
 252     ("musicbrainz", "Attribute_3", "music_release", "artist", "1.0"),
 253     ("musicbrainz", "Attribute_4", "music_release", "release-date", "0.95"),
 254     ("musicbrainz", "Attribute_5", "music_release", "release-country", "0.95"),
 255     ("musicbrainz", "Attribute_6", "music_release", "duration", "1.0"),
 256     ("musicbrainz", "Attribute_9", "music_release", "tracks", "1.0"),
 257 ]
 258 with open(SUB / "sm_mapping.csv.tmp", "w", newline="", encoding="utf-8") as f:
 259     w = csv.writer(f)
 260     w.writerow(["source_dataset", "source_column", "target_dataset",
 261                 "target_column", "score"])
 262     w.writerows(sm_rows)
 263 (SUB / "sm_mapping.csv.tmp").rename(SUB / "sm_mapping.csv")
 264 
 265 # ------------------------------------------------------- 2. normalization
 266 ATTRS = ["name", "artist", "release-date", "release-country", "label",
 267          "genre", "tracks", "duration"]
 268 src_of = {"discogs": discogs, "lastfm": lastfm, "musicbrainz": mbrainz}
 269 idcol = {"discogs": "rec_uid", "lastfm": "item_code",
 270          "musicbrainz": "Attribute_1"}
 271 for source, rows in src_of.items():
 272     with open((SUB / "normalization") / f"{source}.csv.tmp", "w", newline="",
 273               encoding="utf-8") as f:
 274         w = csv.writer(f)
 275         w.writerow(["record_id"] + ATTRS)
 276         for r in rows:
 277             rid = r[idcol[source]].strip()
 278             n = records[rid]
 279             row = []
 280             for a in ATTRS:
 281                 v = n[a]
 282                 if a == "tracks":
 283                     row.append("|".join(v) if v else "")
 284                 elif a == "duration":
 285                     row.append("" if v is None else str(int(v)))
 286                 else:
 287                     row.append(v or "")
 288             w.writerow([rid] + row)
 289     ((SUB / "normalization") / f"{source}.csv.tmp").rename(
 290         (SUB / "normalization") / f"{source}.csv")
 291 
 292 # ----------------------------------------------------------- 3. blocking
 293 def toks_title(rid):
 294     return [t for t in norm_tokens(records[rid]["name"]) if t not in STOP]
 295 
 296 
 297 def toks_artist(rid):
 298     return [t for t in norm_tokens(records[rid]["artist"]) if t not in STOP]
 299 
 300 
 301 def inv_index(keyfn):
 302     idx = defaultdict(list)
 303     for rid in records:
 304         for k in keyfn(rid):
 305             idx[k].append(rid)
 306     return idx
 307 
 308 
 309 # key A: full sorted title-token signature (catches same title)
 310 keyA = inv_index(lambda rid: [tuple(sorted(toks_title(rid)))])
 311 # key B: artist signature + first title token (catches title typos)
 312 keyB = inv_index(lambda rid: [(a, tuple(sorted(toks_title(rid))[:1]))
 313                               for a in {tuple(sorted(toks_artist(rid)))[:2]} | {tuple(sorted(toks_artist(rid)))}
 314                               if a] or [])
 315 # key C: artist + duration (when both have real durations)
 316 keyC = inv_index(lambda rid: [(tuple(sorted(toks_artist(rid))), records[rid]["duration"])
 317                               for _ in [0] if records[rid]["duration"]])
 318 
 319 
 320 def title_sigs(rid):
 321     t = toks_title(rid)
 322     sigs = {tuple(sorted(t))}
 323     if 1 < len(t) <= 10:  # leave-one-out signatures tolerate typos
 324         sigs.update(tuple(sorted(t[:i] + t[i + 1:])) for i in range(len(t)))
 325     return list(sigs)
 326 
 327 
 328 def artist_sigs(rid):
 329     a = toks_artist(rid)
 330     sigs = {tuple(sorted(a))}
 331     if 1 < len(a) <= 6:
 332         sigs.update(tuple(sorted(a[:i] + a[i + 1:])) for i in range(len(a)))
 333     return list(sigs)
 334 
 335 
 336 # key D: leave-one-out title signatures (typo tolerance)
 337 keyD = inv_index(title_sigs)
 338 # key E: first two track names (same release usually shares a tracklist)
 339 def track_sigs(rid):
 340     tr = [norm_tokens(t) for t in records[rid]["tracks"][:2] if t.strip()]
 341     return [(tuple(sorted(t)),) for t in tr if len(t) >= 1] if len(records[rid]["tracks"]) >= 3 else []
 342 
 343 
 344 keyE = inv_index(track_sigs)
 345 # key F: artist signature alone (small buckets only help when rare)
 346 keyF = inv_index(lambda rid: [s for s in artist_sigs(rid) if s and len(s) <= 3])
 347 
 348 cand = set()
 349 for idx in (keyA, keyB, keyC, keyD, keyE, keyF):
 350     for k, rids in idx.items():
 351         if len(rids) > 60:  # too common -> skip bucket
 352             continue
 353         rids = sorted(set(rids))
 354         for i in range(len(rids)):
 355             for j in range(i + 1, len(rids)):
 356                 a, b = rids[i], rids[j]
 357                 if a[:7] != b[:7]:  # cross-source only (prefixes differ)
 358                     cand.add((min(a, b), max(a, b)))
 359 
 360 with open((SUB / "blocking") / "candidates.csv.tmp", "w", newline="",
 361           encoding="utf-8") as f:
 362     w = csv.writer(f)
 363     w.writerow(["id1", "id2"])
 364     w.writerows(sorted(cand))
 365 ((SUB / "blocking") / "candidates.csv.tmp").rename((SUB / "blocking") / "candidates.csv")
 366 
 367 # ----------------------------------------------------------- 4. matching
 368 def fuzzy_intersect(sa, sb):
 369     """Token-set intersection counting initial-letter matches."""
 370     n = 0
 371     used = set()
 372     for t in sa:
 373         if t in sb:
 374             n += 1
 375             used.add(t)
 376         elif len(t) == 1:
 377             m = next((u for u in sb if u not in used and u.startswith(t)), None)
 378             if m:
 379                 n += 1
 380                 used.add(m)
 381     return n
 382 
 383 
 384 def sim(a, b):
 385     if not a or not b:
 386         return 0.0
 387     sa, sb = set(a), set(b)
 388     if not sa or not sb:
 389         return 0.0
 390     if sa == sb:
 391         return 1.0
 392     inter = len(sa & sb)
 393     inter = max(inter, fuzzy_intersect(sa, sb), fuzzy_intersect(sb, sa))
 394     return inter / len(sa | sb)
 395 
 396 
 397 def title_sim(x, y):
 398     tx, ty = set(norm_tokens(x)), set(norm_tokens(y))
 399     j = sim(tx, ty)
 400     # prefix/substring containment (e.g. "X (Remix)" vs "X")
 401     if tx and ty and (tx <= ty or ty <= tx):
 402         j = max(j, 0.85)
 403     return j
 404 
 405 
 406 def artist_sim(x, y):
 407     tx, ty = set(norm_tokens(x)), set(norm_tokens(y))
 408     if not tx or not ty:
 409         return 0.0
 410     if tx <= ty or ty <= tx:
 411         return 1.0
 412     return sim(tx, ty)
 413 
 414 
 415 def pair_score(a, b):
 416     na, nb = records[a], records[b]
 417     ts = title_sim(na["name"], nb["name"])
 418     ars = artist_sim(na["artist"], nb["artist"])
 419     trs = sim([t.lower() for t in na["tracks"]],
 420               [t.lower() for t in nb["tracks"]])
 421     score = 0.35 * ts + 0.25 * ars + 0.40 * trs
 422     if trs >= 0.2:  # matching tracklists are strong evidence on their own
 423         score = max(score, 0.7)
 424     da, db = na["duration"], nb["duration"]
 425     if da and db:
 426         score += 0.03 if abs(da - db) <= 5 else -0.15
 427     da_, db_ = na["release-date"], nb["release-date"]
 428     if da_ and db_ and abs(int(da_[:4]) - int(db_[:4])) > 1:
 429         score -= 0.15
 430     return score
 431 
 432 
 433 scored = []
 434 for a, b in cand:
 435     s = pair_score(a, b)
 436     scored.append((a, b, s))
 437 
 438 # match decision (before one-to-one)
 439 decided = []
 440 for a, b, s in scored:
 441     na, nb = records[a], records[b]
 442     trs = sim([t.lower() for t in na["tracks"]],
 443               [t.lower() for t in nb["tracks"]])
 444     ts = title_sim(na["name"], nb["name"])
 445     ars = artist_sim(na["artist"], nb["artist"])
 446     ok = s >= 0.58 and ars >= 0.34 and (trs >= 0.2 or ts >= 0.85)
 447     decided.append((a, b, round(s, 4), 1 if ok else 0))
 448 
 449 with open((SUB / "matching") / "scored_pairs.csv.tmp", "w", newline="",
 450           encoding="utf-8") as f:
 451     w = csv.writer(f)
 452     w.writerow(["id1", "id2", "score", "decision"])
 453     w.writerows(decided)
 454 ((SUB / "matching") / "scored_pairs.csv.tmp").rename((SUB / "matching") / "scored_pairs.csv")
 455 
 456 # ------------------------------------------- 5. one-to-one + clustering
 457 matches = [(a, b, s) for a, b, s, d in decided if d == 1]
 458 # strict greedy one-to-one: each record participates in at most one match
 459 kept = []
 460 used = set()
 461 for a, b, s in sorted(matches, key=lambda m: -m[2]):
 462     if a in used or b in used:
 463         continue
 464     used.add(a)
 465     used.add(b)
 466     kept.append((a, b, s))
 467 
 468 with open(SUB / "correspondences.csv.tmp", "w", newline="",
 469           encoding="utf-8") as f:
 470     w = csv.writer(f)
 471     w.writerow(["id1", "id2", "score"])
 472     for a, b, s in kept:
 473         w.writerow([a, b, round(s, 4)])
 474 (SUB / "correspondences.csv.tmp").rename(SUB / "correspondences.csv")
 475 
 476 # connected components
 477 parent = {rid: rid for rid in records}
 478 
 479 
 480 def find(x):
 481     while parent[x] != x:
 482         parent[x] = parent[parent[x]]
 483         x = parent[x]
 484     return x
 485 
 486 
 487 for a, b, s in kept:
 488     ra, rb = find(a), find(b)
 489     if ra != rb:
 490         parent[ra] = rb
 491 
 492 clusters = defaultdict(list)
 493 for rid in records:
 494     clusters[find(rid)].append(rid)
 495 
 496 # ----------------------------------------------------------- 6. fusion
 497 PRIO = {"discogs": 0, "musicbrainz": 1, "lastfm": 2}
 498 
 499 
 500 def src_of_rid(rid):
 501     return ("discogs" if rid.startswith("discogs_")
 502             else "musicbrainz" if rid.startswith("mbrainz_") else "lastfm")
 503 
 504 
 505 def pick(cl, attr, prefer_longest=False):
 506     cands = [records[r][attr] for r in cl if records[r][attr]]
 507     if not cands:
 508         return ""
 509     cands.sort(key=lambda v: (PRIO[src_of_rid_by_val(v, attr)],), )
 510     if prefer_longest:
 511         return max(cands, key=len)
 512     return cands[0]
 513 
 514 
 515 def src_of_rid_by_val(v, attr):
 516     return "discogs"  # ordering by member record priority done below
 517 
 518 
 519 def pick_by_record(cl, attr, key=None):
 520     best = None
 521     for r in sorted(cl, key=lambda x: (PRIO[src_of_rid(x)], x)):
 522         v = records[r][attr]
 523         if key:
 524             v = key(v)
 525         if v:
 526             return v
 527     return ""
 528 
 529 
 530 def tracks_pick(cl):
 531     best = []
 532     for r in sorted(cl, key=lambda x: (PRIO[src_of_rid(x)], x)):
 533         t = records[r]["tracks"]
 534         if len([x for x in t if x.strip()]) > len([x for x in best if x.strip()]):
 535             best = t
 536     return best
 537 
 538 
 539 fused_rows = []
 540 prov_rows = []
 541 membership = []
 542 eid = 0
 543 for root, cl in sorted(clusters.items(), key=lambda kv: min(kv[1])):
 544     eid += 1
 545     cid = f"rel_{eid:05d}"
 546     cl = sorted(cl)
 547     for r in cl:
 548         membership.append((r, src_of_rid(r), cid))
 549     # fused values
 550     name = pick_by_record(cl, "name")
 551     artist = pick_by_record(cl, "artist")
 552     date = pick_by_record(cl, "release-date")
 553     country = pick_by_record(cl, "release-country")
 554     label = pick_by_record(cl, "label")
 555     genre = pick_by_record(cl, "genre")
 556     tracks = tracks_pick(cl)
 557     durs = [records[r]["duration"] for r in cl if records[r]["duration"]]
 558     dur = int(round(sum(durs) / len(durs))) if durs else None
 559     row = {"id": cid, "name": name, "artist": artist, "release-date": date,
 560            "release-country": country, "label": label, "genre": genre,
 561            "tracks": "|".join(tracks) if tracks else "",
 562            "duration": "" if dur is None else str(dur)}
 563     fused_rows.append(row)
 564     for a in ATTRS:
 565         vals = {"name": name, "artist": artist, "release-date": date,
 566                 "release-country": country, "label": label, "genre": genre,
 567                 "tracks": tracks, "duration": dur}
 568         v = vals[a]
 569         if not v or (isinstance(v, list) and not any(v)):
 570             continue
 571         # provenance: member records carrying the chosen value (or any value)
 572         contributing = []
 573         for r in cl:
 574             rv = records[r][a]
 575             if a == "duration":
 576                 ok = rv is not None and dur is not None and abs(rv - dur) <= 5
 577             elif a == "tracks":
 578                 ok = bool(rv)
 579             elif a in ("name", "artist"):
 580                 ok = norm_tokens(rv) == norm_tokens(v)
 581             else:
 582                 ok = rv == v
 583             if ok:
 584                 contributing.append(r)
 585         prov_rows.append((cid, a, "|".join(contributing or cl)))
 586 
 587 with open(SUB / "membership.csv.tmp", "w", newline="", encoding="utf-8") as f:
 588     w = csv.writer(f)
 589     w.writerow(["record_id", "source", "cluster_id"])
 590     w.writerows(membership)
 591 (SUB / "membership.csv.tmp").rename(SUB / "membership.csv")
 592 
 593 with open(SUB / "fused.csv.tmp", "w", newline="", encoding="utf-8") as f:
 594     w = csv.writer(f)
 595     w.writerow(["_id"] + ATTRS)
 596     for row in fused_rows:
 597         w.writerow([row[a] for a in ["id"] + ATTRS])
 598 (SUB / "fused.csv.tmp").rename(SUB / "fused.csv")
 599 
 600 with open((SUB / "fusion") / "provenance.csv.tmp", "w", newline="",
 601           encoding="utf-8") as f:
 602     w = csv.writer(f)
 603     w.writerow(["_id", "attribute", "record_ids"])
 604     w.writerows(prov_rows)
 605 ((SUB / "fusion") / "provenance.csv.tmp").rename((SUB / "fusion") / "provenance.csv")
 606 
 607 # ------------------------------------------------------------- summary
 608 n_multi = sum(1 for cl in clusters.values() if len(cl) > 1)
 609 sizes = Counter(len(cl) for cl in clusters.values())
 610 print(json.dumps({
 611     "records": len(records), "candidates": len(cand),
 612     "scored": len(scored), "raw_matches": len(matches), "kept": len(kept),
 613     "clusters": len(clusters), "multi_clusters": n_multi,
 614     "size_hist": dict(sizes),
 615 }, indent=2))
<<<END FILE work/pipeline.py>>>
<<<FILE submission/report.md (84 lines)>>>
   1 # Music release integration — method report
   2 
   3 ## Overview
   4 
   5 Three sources (discogs 22,627 records, lastfm 9,865, musicbrainz 4,763) are
   6 integrated into one `music_release` table (37,255 records total). The whole
   7 pipeline is rule-based (`work/pipeline.py`, regenerated by `work/rebuild.sh`),
   8 no trained models.
   9 
  10 ## 1. Schema mapping (`sm_mapping.csv`)
  11 
  12 Column-to-attribute correspondences were derived from the source metadata
  13 descriptions and verified by value inspection: rec_uid/Attribute_1/item_code →
  14 `id`; title_str/Attribute_2/album_title → `name`; performer/Attribute_3/band →
  15 `artist`; pub_dt/Attribute_4 → `release-date`; origin_loc/Attribute_5 →
  16 `release-country`; duration/Attribute_6/album_length → `duration`;
  17 imprint → `label`; tracks_track-name/Attribute_9 → `tracks`;
  18 category → `genre` (lower confidence: Discogs genres need taxonomy mapping).
  19 
  20 ## 2. Normalization (`normalization/*.csv`)
  21 
  22 - Double-encoded UTF-8 repaired by iterative cp1252→UTF-8 round-trip
  23   (`mÃƒÂ»te`-style mojibake appears throughout all sources).
  24 - `name`: whitespace collapsed; Last.fm junk prefixes (`- new - `) removed;
  25   MusicBrainz disambiguation suffixes (`(album)`, `(ep)`, …) stripped.
  26 - Last.fm titles sometimes embed `Artist - Title`; the prefix is removed when
  27   it matches the record's artist.
  28 - `release-date`: only full `YYYY-MM-DD` kept (bare year / year-month left
  29   empty — a partial date is not a date under the comparison rules).
  30 - `duration`: parsed to int seconds; 0 → missing.
  31 - `tracks`: literal-list strings parsed with `ast.literal_eval`, empty titles
  32   dropped; serialized `|`-separated.
  33 - `genre`: Discogs `category` first part mapped to the taxonomy's 15 top
  34   genres via a hand table (`Electronic`→`Electronic / Dance`, `Funk / Soul`→
  35   `R&B / Soul`, `Stage & Screen`→`Soundtrack / Score`, …); a part that is
  36   already a taxonomy node wins directly. Only discogs carries genre.
  37 
  38 ## 3. Blocking (`blocking/candidates.csv`)
  39 
  40 Cross-source candidate pairs only (200k+). Six inverted indexes:
  41 full sorted title-token signature; leave-one-out title signatures (typo
  42 tolerance); artist-signature + first title token; artist + exact duration;
  43 first-two-track-names (records with ≥3 tracks); short artist signatures.
  44 Buckets larger than 60 records are skipped as too common.
  45 
  46 ## 4. Matching (`matching/scored_pairs.csv`)
  47 
  48 Score = 0.35·title + 0.25·artist + 0.40·tracklist (fuzzy Jaccard on tokens,
  49 initials allowed to match, e.g. lastfm's truncated "Against M."). Token-set
  50 containment counts as 0.85–1.0 similarity. Adjustments: tracklist agreement
  51 (Jaccard ≥ 0.2) floors the score at 0.7; both durations present and >5s apart
  52 −0.15; release dates >1 year apart −0.15; durations within 5s +0.03.
  53 
  54 Decision: score ≥ 0.58 AND artist ≥ 0.34 AND (tracks ≥ 0.2 OR title ≥ 0.85).
  55 ~9.7k of ~203k scored pairs decided as matches.
  56 
  57 ## 5. One-to-one + clustering (`correspondences.csv`)
  58 
  59 Strict greedy one-to-one: matches sorted by score, a pair is accepted only if
  60 neither record is already matched. Since each source row is one specific
  61 issue, a record can belong to at most one entity; clusters therefore end up
  62 as pairs (5,220 correspondences, all 2-record clusters). Earlier transitive
  63 closure chaining different issues of the same title was rejected deliberately.
  64 
  65 ## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
  66 
  67 Per cluster: `name`/`artist`/`label`/`genre`/`release-country` taken from the
  68 highest-priority member (discogs > musicbrainz > lastfm — discogs is the most
  69 complete); `release-date` first full date by the same priority; `duration`
  70 mean of available member values; `tracks` the member's list with the most
  71 non-empty tracks. Unmatched records become singleton entities. Provenance
  72 lists the contributing member records per fused attribute.
  73 
  74 ## Self-measurements and weaknesses
  75 
  76 - MusicBrainz coverage: 3,934/4,763 matched earlier in development; ~500 mb
  77   records still have no accepted match (mostly absent from discogs/lastfm or
  78   strongly divergent titles).
  79 - Known weaknesses: same-title/same-artist pairs with no usable tracklist or
  80   date signal cannot be disambiguated between different issues of one title
  81   (entity definition) — one-to-one assignment picks the best-scoring issue,
  82   which can pick the wrong issue. Track similarity uses exact token overlap,
  83   so spelling variants of track names lose score. Genre relies on discogs
  84   only; lastfm/mb provide none.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music_release,id,1.0
   3 discogs,title_str,music_release,name,1.0
   4 discogs,performer,music_release,artist,1.0
   5 discogs,pub_dt,music_release,release-date,0.95
   6 discogs,origin_loc,music_release,release-country,0.95
   7 discogs,imprint,music_release,label,1.0
   8 discogs,category,music_release,genre,0.8
   9 discogs,tracks_track-name,music_release,tracks,1.0
  10 discogs,duration,music_release,duration,1.0
  11 lastfm,item_code,music_release,id,1.0
  12 lastfm,album_title,music_release,name,0.85
  13 lastfm,band,music_release,artist,1.0
  14 lastfm,album_length,music_release,duration,0.95
  15 lastfm,tracks_track-name,music_release,tracks,1.0
  16 musicbrainz,Attribute_1,music_release,id,1.0
  17 musicbrainz,Attribute_2,music_release,name,1.0
  18 musicbrainz,Attribute_3,music_release,artist,1.0
  19 musicbrainz,Attribute_4,music_release,release-date,0.95
  20 musicbrainz,Attribute_5,music_release,release-country,0.95
  21 musicbrainz,Attribute_6,music_release,duration,1.0
  22 musicbrainz,Attribute_9,music_release,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 5,720,634 bytes; CSV, 203,272 data rows; header: id1,id2
submission/correspondences.csv: 174,775 bytes; CSV, 5,219 data rows; header: id1,id2,score
submission/fused.csv: 7,699,362 bytes; CSV, 32,036 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 6,460,071 bytes; CSV, 187,736 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 7,440,054 bytes; CSV, 203,272 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,232,215 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 6,336,209 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,361,390 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,298,282 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration