#!/usr/bin/env python
"""Pairwise similarity features over blocking candidates, plus a cached pair
table consumed by matching.py."""
import csv
import difflib
import os
import re
import sys
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = os.path.join(ROOT, "submission")

FEATURES = [
    "title_jac", "title_ratio", "artist_jac", "artist_ratio",
    "track_jac", "track_contain", "title_in_tracks",
    "dur_eq", "dur_close", "dur_far", "dur_missing",
    "date_eq", "date_missing", "label_eq", "label_ratio",
    "country_eq", "genre_eq", "emb_cos",
    "year_eq", "year_dist", "year_missing",
    "track_fuzzy", "track_fuzzy_contain", "artist_abbrev",
]


def norm_text(v):
    v = (v or "").lower()
    v = re.sub(r"[^a-z0-9 ]+", " ", v)
    return re.sub(r"\s+", " ", v).strip()


def toks(v):
    return set(norm_text(v).split()) - {"the", "a", "an", "and", "of"}


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def fuzzy_set_sim(a, b):
    """Greedy best-match SequenceMatcher similarity between two sets."""
    if not a or not b:
        return 0.0
    total = 0.0
    for x in a:
        best = max((difflib.SequenceMatcher(None, x, y).ratio()
                    for y in b), default=0.0)
        total += best
    return total / max(1, len(a))


def artist_abbrev(a1, a2):
    """True if one artist is an initial-abbreviated form of the other
    ('S. Selvaggi' vs 'Sentieri Selvaggi')."""
    if not a1 or not a2:
        return 0.0
    short, long = (a1, a2) if len(a1) <= len(a2) else (a2, a1)
    if short == long:
        return 0.0
    toks_s = sorted(short.split())
    toks_l = sorted(long.split())
    if len(toks_s) > len(toks_l):
        return 0.0
    matched = 0
    used = set()
    for ts in toks_s:
        for i, tl in enumerate(toks_l):
            if i in used:
                continue
            if ts == tl or (len(ts) == 2 and ts.endswith(".") and
                            tl.startswith(ts[0])):
                matched += 1
                used.add(i)
                break
        else:
            return 0.0
    return 1.0 if matched < len(toks_l) or len(toks_s) < len(toks_l) else 0.0


def read_norm(source):
    with open(os.path.join(SUB, "normalization", source + ".csv"),
              newline="", encoding="utf-8") as f:
        return {r["record_id"]: r for r in csv.DictReader(f)}


def load_emb(name, n):
    arr = np.load(os.path.join(ROOT, "work", "emb", name + ".npy"))
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


def main():
    srcs = ["discogs", "lastfm", "musicbrainz"]
    recs = {s: read_norm(s) for s in srcs}
    emb = {s: load_emb(s, len(recs[s])) for s in srcs}
    ridx = {s: {rid: i for i, rid in enumerate(recs[s])} for s in srcs}

    src_of = {}
    for s in srcs:
        for rid in recs[s]:
            src_of[rid] = s

    # raw release dates (year-only dates included) for year comparison
    year1 = {}
    raw = {
        "discogs": ("rec_uid", "pub_dt"),
        "lastfm": ("item_code", None),
        "musicbrainz": ("Attribute_1", "Attribute_4"),
    }
    for s, (idc, dc) in raw.items():
        with open(os.path.join(ROOT, "task", "input", "data", s + ".csv"),
                  newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                year1[r[idc]] = (r.get(dc) or "") if dc else ""

    with open(os.path.join(SUB, "blocking", "candidates.csv"),
              newline="", encoding="utf-8") as f:
        cands = [(a, b) for a, b in csv.reader(f)][1:]

    rows = []
    vecs = np.zeros((len(cands), len(FEATURES)), dtype=np.float32)
    for k, (id1, id2) in enumerate(cands):
        s1, s2 = src_of[id1], src_of[id2]
        r1, r2 = recs[s1][id1], recs[s2][id2]
        t1, t2 = toks(r1["name"]), toks(r2["name"])
        a1, a2 = toks(r1["artist"]), toks(r2["artist"])
        tr1 = set(norm_text(t) for t in r1["tracks"].split("|") if t)
        tr2 = set(norm_text(t) for t in r2["tracks"].split("|") if t)
        feat = [
            jaccard(t1, t2),
            difflib.SequenceMatcher(None, norm_text(r1["name"]),
                                    norm_text(r2["name"])).ratio(),
            jaccard(a1, a2),
            difflib.SequenceMatcher(None, norm_text(r1["artist"]),
                                    norm_text(r2["artist"])).ratio(),
            jaccard(tr1, tr2),
            (1.0 if tr1 and tr2 and (tr1 <= tr2 or tr2 <= tr1) else 0.0),
            (1.0 if (t1 and t1 <= tr2) or (t2 and t2 <= tr1) else 0.0),
            0.0, 0.0, 0.0, 1.0,
            0.0, 1.0,
            1.0 if (r1["label"] and r1["label"] == r2["label"]) else 0.0,
            difflib.SequenceMatcher(None, norm_text(r1["label"]),
                                    norm_text(r2["label"])).ratio()
            if r1["label"] and r2["label"] else 0.0,
            1.0 if (r1["release-country"] and r2["release-country"]
                    and r1["release-country"] == r2["release-country"]) else 0.0,
            1.0 if (r1["genre"] and r2["genre"]
                    and r1["genre"] == r2["genre"]) else 0.0,
            float(emb[s1][ridx[s1][id1]] @ emb[s2][ridx[s2][id2]]),
        ]
        # release year comparison (raw dates; year-only dates count)
        y1 = (year1.get(id1) or "")[:4]
        y2 = (year1.get(id2) or "")[:4]
        if y1 and y2:
            dv = abs(int(y1) - int(y2))
            feat += [1.0 if dv == 0 else 0.0,
                     min(1.0, dv / 10.0) if dv > 0 else 0.0, 0.0]
        else:
            feat += [0.0, 0.0, 1.0]
        # fuzzy track similarity
        feat += [fuzzy_set_sim(tr1, tr2),
                 1.0 if tr1 and tr2 and (fuzzy_set_sim(tr1, tr2) > 0.9
                                         or fuzzy_set_sim(tr2, tr1) > 0.9)
                 else 0.0,
                 artist_abbrev(norm_text(r1["artist"]),
                               norm_text(r2["artist"]))]
        d1 = r1["duration"]
        d2 = r2["duration"]
        if d1 and d2:
            dv = abs(int(d1) - int(d2))
            feat[7], feat[8], feat[9], feat[10] = (1.0 if dv <= 10 else 0.0,
                                                   1.0 if 10 < dv <= 60 else 0.0,
                                                   1.0 if dv > 60 else 0.0, 0.0)
        if r1["release-date"] and r2["release-date"]:
            feat[11], feat[12] = (1.0 if r1["release-date"] == r2["release-date"]
                                  else 0.0, 0.0)
        vecs[k] = feat
        rows.append((id1, id2))

    out = os.path.join(ROOT, "work", "pair_features.npz")
    np.savez_compressed(out,
                        ids=np.array([f"{a}\t{b}" for a, b in rows]),
                        X=vecs)
    print("features written:", vecs.shape)


if __name__ == "__main__":
    sys.exit(main())
