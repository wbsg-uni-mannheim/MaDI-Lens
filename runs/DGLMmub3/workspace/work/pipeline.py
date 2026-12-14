#!/usr/bin/env python3
"""Music release integration pipeline.

Stages: schema mapping -> normalization -> blocking -> matching (scoring +
one-to-one) -> clustering -> fusion. Writes all deliverables under
submission/.
"""
import csv
import ast
import re
import json
import unicodedata
from collections import defaultdict, Counter
from pathlib import Path

WS = Path(__file__).resolve().parent.parent
IN = WS / "task" / "input" / "data"
SUB = WS / "submission"

STOP = {"the", "a", "an", "of", "and", "&", "in", "on", "for", "to", "-",
        "volume", "vol"}


def fix_mojibake(s):
    """Repair double-encoded UTF-8 (e.g. 'mÃºm' -> 'múm')."""
    for _ in range(3):  # handle repeated double-encoding
        if not s or not ("Ã" in s or "Â" in s):
            return s
        fixed = None
        for enc in ("cp1252", "latin-1"):
            try:
                cand = s.encode(enc).decode("utf-8")
                if sum(ch in "ÃÂ" for ch in cand) < sum(ch in "ÃÂ" for ch in s):
                    fixed = cand
                    break
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
        if fixed is None:
            return s
        s = fixed
    return s


def clean(s):
    return fix_mojibake(s)


def norm_tokens(s):
    s = unicodedata.normalize("NFKD", fix_mojibake(s or "")).lower()
    s = re.sub(r"[^\w\s]", " ", s)
    return [t for t in s.split() if t]


MB_QUALIFIER = re.compile(
    r"\s*\((album|ep|single|release|compilation|maxi-single|split)\)\s*$",
    re.IGNORECASE)


def norm_title(s):
    s = re.sub(r"\s+", " ", (s or "").strip())
    s = re.sub(r"^[-\s]*new\s*[-\s]+", "", s, flags=re.IGNORECASE)
    while True:
        n = MB_QUALIFIER.sub("", s).strip()
        if n == s:
            break
        s = n
    return s


def norm_country(s):
    s = norm_title(s)
    # light canonicalization of a few frequent aliases
    aliases = {
        "uk": "United Kingdom of Great Britain and Northern Ireland",
        "us": "United States of America",
        "usa": "United States of America",
        "u.s.": "United States of America",
        "russia": "Russian Federation",
    }
    return aliases.get(s, s)


def parse_tracks(s):
    if not s or not s.strip():
        return []
    s = s.strip()
    try:
        v = ast.literal_eval(s)
        if isinstance(v, (list, tuple)):
            return [norm_title(str(t)) for t in v if str(t).strip()]
    except (ValueError, SyntaxError):
        pass
    # fallback: split on |
    return [norm_title(t) for t in s.split("|") if t.strip()]


def norm_date(s):
    s = norm_title(s)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return s
    return ""  # bare year / year-month is not a full date


# ---------------------------------------------------------------- genre map
TAXONOMY_TOP = {}  # subgenre/subsubgenre name -> top genre
TOPS = set()
with open(WS / "task" / "input" / "schemamatching" / "Music_Genres_Taxonomy.csv",
          encoding="utf-8") as f:
    for r in csv.DictReader(f):
        TOPS.add(r["Genre Name"])
        TAXONOMY_TOP[r["Subgenre Name"]] = r["Genre Name"]
        TAXONOMY_TOP[r["Sub-Subgenre Name"]] = r["Genre Name"]

DISCOGS_TOP = {  # Discogs top-level genre -> taxonomy top genre
    "Electronic": "Electronic / Dance",
    "Stage & Screen": "Soundtrack / Score",
    "Jazz": "Jazz",
    "Pop": "Pop",
    "Blues": "Blues",
    "Funk / Soul": "R&B / Soul",
    "Rock": "Rock",
    "Classical": "Classical",
    "Hip Hop": "Hip Hop / Rap",
    "Hip-Hop": "Hip Hop / Rap",
    "Rap": "Hip Hop / Rap",
    "Reggae": "Reggae / Dub",
    "Latin": "World Music",
    "Brass & Military": "World Music",
    "Folk, World, & Country": "Folk",
    "Folk, World & Country": "Folk",
    "World & Country": "Folk",
    "Children's": "Pop",
    "Non-Music": "Soundtrack / Score",
}


def map_genre(category):
    if not category:
        return ""
    parts = [p.strip() for p in category.split("|") if p.strip()]
    for p in parts:  # prefer the first part that maps to a taxonomy top genre
        if p in TOPS:
            return p
        if p in DISCOGS_TOP:
            return DISCOGS_TOP[p]
        if p in TAXONOMY_TOP:
            return TAXONOMY_TOP[p]
        low = p.lower()
        for t in TOPS:
            if low in t.lower() or t.lower() in low:
                return t
    return ""


# ------------------------------------------------------------- load sources
def load(name):
    with open(IN / f"{name}.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


discogs = load("discogs")
lastfm = load("lastfm")
mbrainz = load("musicbrainz")

records = {}   # rid -> normalized dict
order = []     # (source, rid, raw) in stable order


def add(source, rid, n):
    for k in ("name", "artist", "label", "release-country", "_title_raw",
              "_artist_raw"):
        n[k] = norm_title(clean(n[k]))
    for k in ("release-date", "genre"):
        n[k] = clean(n[k])
    records[rid] = n
    order.append((source, rid))


for r in discogs:
    rid = r["rec_uid"].strip()
    name = norm_title(r["title_str"])
    artist = norm_title(r["performer"])
    tracks = parse_tracks(r["tracks_track-name"])
    dur = r["duration"].strip()
    dur = int(dur) if dur.isdigit() and int(dur) > 0 else None
    add("discogs", rid, {
        "name": name, "artist": artist,
        "release-date": norm_date(r["pub_dt"]),
        "release-country": norm_country(r["origin_loc"]),
        "label": norm_title(r["imprint"]),
        "genre": map_genre(r["category"]),
        "tracks": tracks, "duration": dur,
        "_title_raw": name, "_artist_raw": artist,
    })

for r in lastfm:
    rid = r["item_code"].strip()
    artist = norm_title(r["band"])
    title = norm_title(r["album_title"])
    # lastfm titles sometimes carry an "Artist - Title" prefix
    m = re.match(r"^(.{1,120}?)\s+[-–—]\s+(.+)$", title)
    if m:
        a1, rest = m.group(1).strip(), m.group(2).strip()
        if norm_tokens(a1) == norm_tokens(artist) or \
                norm_tokens(a1)[:2] == norm_tokens(artist)[:2]:
            title = rest
    tracks = parse_tracks(r["tracks_track-name"])
    dur = r["album_length"].strip()
    dur = int(dur) if dur.isdigit() and int(dur) > 0 else None
    add("lastfm", rid, {
        "name": title, "artist": artist,
        "release-date": "", "release-country": "", "label": "", "genre": "",
        "tracks": tracks, "duration": dur,
        "_title_raw": norm_title(r["album_title"]), "_artist_raw": artist,
    })

for r in mbrainz:
    rid = r["Attribute_1"].strip()
    dur = r["Attribute_6"].strip()
    dur = int(dur) if dur.isdigit() and int(dur) > 0 else None
    add("musicbrainz", rid, {
        "name": norm_title(r["Attribute_2"]),
        "artist": norm_title(r["Attribute_3"]),
        "release-date": norm_date(r["Attribute_4"]),
        "release-country": norm_country(r["Attribute_5"]),
        "label": "", "genre": "",
        "tracks": parse_tracks(r["Attribute_9"]), "duration": dur,
        "_title_raw": norm_title(r["Attribute_2"]),
        "_artist_raw": norm_title(r["Attribute_3"]),
    })

# ------------------------------------------------------- 1. schema mapping
for d in ("blocking","normalization","matching","fusion"):
    (SUB / d).mkdir(parents=True, exist_ok=True)
sm_rows = [
    ("discogs", "rec_uid", "music_release", "id", "1.0"),
    ("discogs", "title_str", "music_release", "name", "1.0"),
    ("discogs", "performer", "music_release", "artist", "1.0"),
    ("discogs", "pub_dt", "music_release", "release-date", "0.95"),
    ("discogs", "origin_loc", "music_release", "release-country", "0.95"),
    ("discogs", "imprint", "music_release", "label", "1.0"),
    ("discogs", "category", "music_release", "genre", "0.8"),
    ("discogs", "tracks_track-name", "music_release", "tracks", "1.0"),
    ("discogs", "duration", "music_release", "duration", "1.0"),
    ("lastfm", "item_code", "music_release", "id", "1.0"),
    ("lastfm", "album_title", "music_release", "name", "0.85"),
    ("lastfm", "band", "music_release", "artist", "1.0"),
    ("lastfm", "album_length", "music_release", "duration", "0.95"),
    ("lastfm", "tracks_track-name", "music_release", "tracks", "1.0"),
    ("musicbrainz", "Attribute_1", "music_release", "id", "1.0"),
    ("musicbrainz", "Attribute_2", "music_release", "name", "1.0"),
    ("musicbrainz", "Attribute_3", "music_release", "artist", "1.0"),
    ("musicbrainz", "Attribute_4", "music_release", "release-date", "0.95"),
    ("musicbrainz", "Attribute_5", "music_release", "release-country", "0.95"),
    ("musicbrainz", "Attribute_6", "music_release", "duration", "1.0"),
    ("musicbrainz", "Attribute_9", "music_release", "tracks", "1.0"),
]
with open(SUB / "sm_mapping.csv.tmp", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["source_dataset", "source_column", "target_dataset",
                "target_column", "score"])
    w.writerows(sm_rows)
(SUB / "sm_mapping.csv.tmp").rename(SUB / "sm_mapping.csv")

# ------------------------------------------------------- 2. normalization
ATTRS = ["name", "artist", "release-date", "release-country", "label",
         "genre", "tracks", "duration"]
src_of = {"discogs": discogs, "lastfm": lastfm, "musicbrainz": mbrainz}
idcol = {"discogs": "rec_uid", "lastfm": "item_code",
         "musicbrainz": "Attribute_1"}
for source, rows in src_of.items():
    with open((SUB / "normalization") / f"{source}.csv.tmp", "w", newline="",
              encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["record_id"] + ATTRS)
        for r in rows:
            rid = r[idcol[source]].strip()
            n = records[rid]
            row = []
            for a in ATTRS:
                v = n[a]
                if a == "tracks":
                    row.append("|".join(v) if v else "")
                elif a == "duration":
                    row.append("" if v is None else str(int(v)))
                else:
                    row.append(v or "")
            w.writerow([rid] + row)
    ((SUB / "normalization") / f"{source}.csv.tmp").rename(
        (SUB / "normalization") / f"{source}.csv")

# ----------------------------------------------------------- 3. blocking
def toks_title(rid):
    return [t for t in norm_tokens(records[rid]["name"]) if t not in STOP]


def toks_artist(rid):
    return [t for t in norm_tokens(records[rid]["artist"]) if t not in STOP]


def inv_index(keyfn):
    idx = defaultdict(list)
    for rid in records:
        for k in keyfn(rid):
            idx[k].append(rid)
    return idx


# key A: full sorted title-token signature (catches same title)
keyA = inv_index(lambda rid: [tuple(sorted(toks_title(rid)))])
# key B: artist signature + first title token (catches title typos)
keyB = inv_index(lambda rid: [(a, tuple(sorted(toks_title(rid))[:1]))
                              for a in {tuple(sorted(toks_artist(rid)))[:2]} | {tuple(sorted(toks_artist(rid)))}
                              if a] or [])
# key C: artist + duration (when both have real durations)
keyC = inv_index(lambda rid: [(tuple(sorted(toks_artist(rid))), records[rid]["duration"])
                              for _ in [0] if records[rid]["duration"]])


def title_sigs(rid):
    t = toks_title(rid)
    sigs = {tuple(sorted(t))}
    if 1 < len(t) <= 10:  # leave-one-out signatures tolerate typos
        sigs.update(tuple(sorted(t[:i] + t[i + 1:])) for i in range(len(t)))
    return list(sigs)


def artist_sigs(rid):
    a = toks_artist(rid)
    sigs = {tuple(sorted(a))}
    if 1 < len(a) <= 6:
        sigs.update(tuple(sorted(a[:i] + a[i + 1:])) for i in range(len(a)))
    return list(sigs)


# key D: leave-one-out title signatures (typo tolerance)
keyD = inv_index(title_sigs)
# key E: first two track names (same release usually shares a tracklist)
def track_sigs(rid):
    tr = [norm_tokens(t) for t in records[rid]["tracks"][:2] if t.strip()]
    return [(tuple(sorted(t)),) for t in tr if len(t) >= 1] if len(records[rid]["tracks"]) >= 3 else []


keyE = inv_index(track_sigs)
# key F: artist signature alone (small buckets only help when rare)
keyF = inv_index(lambda rid: [s for s in artist_sigs(rid) if s and len(s) <= 3])

cand = set()
for idx in (keyA, keyB, keyC, keyD, keyE, keyF):
    for k, rids in idx.items():
        if len(rids) > 60:  # too common -> skip bucket
            continue
        rids = sorted(set(rids))
        for i in range(len(rids)):
            for j in range(i + 1, len(rids)):
                a, b = rids[i], rids[j]
                if a[:7] != b[:7]:  # cross-source only (prefixes differ)
                    cand.add((min(a, b), max(a, b)))

with open((SUB / "blocking") / "candidates.csv.tmp", "w", newline="",
          encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id1", "id2"])
    w.writerows(sorted(cand))
((SUB / "blocking") / "candidates.csv.tmp").rename((SUB / "blocking") / "candidates.csv")

# ----------------------------------------------------------- 4. matching
def fuzzy_intersect(sa, sb):
    """Token-set intersection counting initial-letter matches."""
    n = 0
    used = set()
    for t in sa:
        if t in sb:
            n += 1
            used.add(t)
        elif len(t) == 1:
            m = next((u for u in sb if u not in used and u.startswith(t)), None)
            if m:
                n += 1
                used.add(m)
    return n


def sim(a, b):
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    if sa == sb:
        return 1.0
    inter = len(sa & sb)
    inter = max(inter, fuzzy_intersect(sa, sb), fuzzy_intersect(sb, sa))
    return inter / len(sa | sb)


def title_sim(x, y):
    tx, ty = set(norm_tokens(x)), set(norm_tokens(y))
    j = sim(tx, ty)
    # prefix/substring containment (e.g. "X (Remix)" vs "X")
    if tx and ty and (tx <= ty or ty <= tx):
        j = max(j, 0.85)
    return j


def artist_sim(x, y):
    tx, ty = set(norm_tokens(x)), set(norm_tokens(y))
    if not tx or not ty:
        return 0.0
    if tx <= ty or ty <= tx:
        return 1.0
    return sim(tx, ty)


def pair_score(a, b):
    na, nb = records[a], records[b]
    ts = title_sim(na["name"], nb["name"])
    ars = artist_sim(na["artist"], nb["artist"])
    trs = sim([t.lower() for t in na["tracks"]],
              [t.lower() for t in nb["tracks"]])
    score = 0.35 * ts + 0.25 * ars + 0.40 * trs
    if trs >= 0.2:  # matching tracklists are strong evidence on their own
        score = max(score, 0.7)
    da, db = na["duration"], nb["duration"]
    if da and db:
        score += 0.03 if abs(da - db) <= 5 else -0.15
    da_, db_ = na["release-date"], nb["release-date"]
    if da_ and db_ and abs(int(da_[:4]) - int(db_[:4])) > 1:
        score -= 0.15
    return score


scored = []
for a, b in cand:
    s = pair_score(a, b)
    scored.append((a, b, s))

# match decision (before one-to-one)
decided = []
for a, b, s in scored:
    na, nb = records[a], records[b]
    trs = sim([t.lower() for t in na["tracks"]],
              [t.lower() for t in nb["tracks"]])
    ts = title_sim(na["name"], nb["name"])
    ars = artist_sim(na["artist"], nb["artist"])
    ok = s >= 0.58 and ars >= 0.34 and (trs >= 0.2 or ts >= 0.85)
    decided.append((a, b, round(s, 4), 1 if ok else 0))

with open((SUB / "matching") / "scored_pairs.csv.tmp", "w", newline="",
          encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id1", "id2", "score", "decision"])
    w.writerows(decided)
((SUB / "matching") / "scored_pairs.csv.tmp").rename((SUB / "matching") / "scored_pairs.csv")

# ------------------------------------------- 5. one-to-one + clustering
matches = [(a, b, s) for a, b, s, d in decided if d == 1]
# strict greedy one-to-one: each record participates in at most one match
kept = []
used = set()
for a, b, s in sorted(matches, key=lambda m: -m[2]):
    if a in used or b in used:
        continue
    used.add(a)
    used.add(b)
    kept.append((a, b, s))

with open(SUB / "correspondences.csv.tmp", "w", newline="",
          encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["id1", "id2", "score"])
    for a, b, s in kept:
        w.writerow([a, b, round(s, 4)])
(SUB / "correspondences.csv.tmp").rename(SUB / "correspondences.csv")

# connected components
parent = {rid: rid for rid in records}


def find(x):
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


for a, b, s in kept:
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[ra] = rb

clusters = defaultdict(list)
for rid in records:
    clusters[find(rid)].append(rid)

# ----------------------------------------------------------- 6. fusion
PRIO = {"discogs": 0, "musicbrainz": 1, "lastfm": 2}


def src_of_rid(rid):
    return ("discogs" if rid.startswith("discogs_")
            else "musicbrainz" if rid.startswith("mbrainz_") else "lastfm")


def pick(cl, attr, prefer_longest=False):
    cands = [records[r][attr] for r in cl if records[r][attr]]
    if not cands:
        return ""
    cands.sort(key=lambda v: (PRIO[src_of_rid_by_val(v, attr)],), )
    if prefer_longest:
        return max(cands, key=len)
    return cands[0]


def src_of_rid_by_val(v, attr):
    return "discogs"  # ordering by member record priority done below


def pick_by_record(cl, attr, key=None):
    best = None
    for r in sorted(cl, key=lambda x: (PRIO[src_of_rid(x)], x)):
        v = records[r][attr]
        if key:
            v = key(v)
        if v:
            return v
    return ""


def tracks_pick(cl):
    best = []
    for r in sorted(cl, key=lambda x: (PRIO[src_of_rid(x)], x)):
        t = records[r]["tracks"]
        if len([x for x in t if x.strip()]) > len([x for x in best if x.strip()]):
            best = t
    return best


fused_rows = []
prov_rows = []
membership = []
eid = 0
for root, cl in sorted(clusters.items(), key=lambda kv: min(kv[1])):
    eid += 1
    cid = f"rel_{eid:05d}"
    cl = sorted(cl)
    for r in cl:
        membership.append((r, src_of_rid(r), cid))
    # fused values
    name = pick_by_record(cl, "name")
    artist = pick_by_record(cl, "artist")
    date = pick_by_record(cl, "release-date")
    country = pick_by_record(cl, "release-country")
    label = pick_by_record(cl, "label")
    genre = pick_by_record(cl, "genre")
    tracks = tracks_pick(cl)
    durs = [records[r]["duration"] for r in cl if records[r]["duration"]]
    dur = int(round(sum(durs) / len(durs))) if durs else None
    row = {"id": cid, "name": name, "artist": artist, "release-date": date,
           "release-country": country, "label": label, "genre": genre,
           "tracks": "|".join(tracks) if tracks else "",
           "duration": "" if dur is None else str(dur)}
    fused_rows.append(row)
    for a in ATTRS:
        vals = {"name": name, "artist": artist, "release-date": date,
                "release-country": country, "label": label, "genre": genre,
                "tracks": tracks, "duration": dur}
        v = vals[a]
        if not v or (isinstance(v, list) and not any(v)):
            continue
        # provenance: member records carrying the chosen value (or any value)
        contributing = []
        for r in cl:
            rv = records[r][a]
            if a == "duration":
                ok = rv is not None and dur is not None and abs(rv - dur) <= 5
            elif a == "tracks":
                ok = bool(rv)
            elif a in ("name", "artist"):
                ok = norm_tokens(rv) == norm_tokens(v)
            else:
                ok = rv == v
            if ok:
                contributing.append(r)
        prov_rows.append((cid, a, "|".join(contributing or cl)))

with open(SUB / "membership.csv.tmp", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["record_id", "source", "cluster_id"])
    w.writerows(membership)
(SUB / "membership.csv.tmp").rename(SUB / "membership.csv")

with open(SUB / "fused.csv.tmp", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["_id"] + ATTRS)
    for row in fused_rows:
        w.writerow([row[a] for a in ["id"] + ATTRS])
(SUB / "fused.csv.tmp").rename(SUB / "fused.csv")

with open((SUB / "fusion") / "provenance.csv.tmp", "w", newline="",
          encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(["_id", "attribute", "record_ids"])
    w.writerows(prov_rows)
((SUB / "fusion") / "provenance.csv.tmp").rename((SUB / "fusion") / "provenance.csv")

# ------------------------------------------------------------- summary
n_multi = sum(1 for cl in clusters.values() if len(cl) > 1)
sizes = Counter(len(cl) for cl in clusters.values())
print(json.dumps({
    "records": len(records), "candidates": len(cand),
    "scored": len(scored), "raw_matches": len(matches), "kept": len(kept),
    "clusters": len(clusters), "multi_clusters": n_multi,
    "size_hist": dict(sizes),
}, indent=2))
