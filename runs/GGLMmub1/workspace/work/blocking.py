#!/usr/bin/env python
"""Stage 3: blocking.

Union of three complementary candidate generators, cross-source only:
  1. exact key on (normalized title, normalized artist)
  2. exact key on a shared distinctive normalized track name
  3. top-10 embedding nearest neighbours per record (precomputed 256-dim
     embeddings of title+artist text)
Writes submission/blocking/candidates.csv (id1,id2) and prints diagnostics.
"""
import csv
import json
import os
import re
import sys
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = os.path.join(ROOT, "submission")

STOP = {"the", "a", "an", "and", "of", "ep", "lp", "cd", "single"}


def norm_text(v):
    v = (v or "").lower()
    v = re.sub(r"[^a-z0-9 ]+", " ", v)
    v = re.sub(r"\s+", " ", v).strip()
    return v


def toks(v):
    return [t for t in norm_text(v).split() if t and t not in STOP]


def read_norm(source):
    p = os.path.join(SUB, "normalization", source + ".csv")
    with open(p, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_emb(name, n):
    path = os.path.join(ROOT, "work", "emb", name + ".npy")
    arr = np.load(path)
    assert arr.shape[0] == n, (name, arr.shape, n)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return arr / norms


def topk_nn(a, b, k=10, chunk=512):
    """indices into b for each row of a (k nearest by cosine)."""
    out = np.zeros((a.shape[0], k), dtype=np.int32)
    for i in range(0, a.shape[0], chunk):
        sims = a[i:i + chunk] @ b.T
        out[i:i + chunk] = np.argpartition(-sims, kth=min(k, b.shape[0] - 1),
                                           axis=1)[:, :k]
    return out


def main():
    srcs = ["discogs", "lastfm", "musicbrainz"]
    recs = {s: read_norm(s) for s in srcs}
    pairs = [("discogs", "lastfm"), ("discogs", "musicbrainz"),
             ("lastfm", "musicbrainz")]

    cand = set()

    # -- generator 1: exact (title, artist) key -----------------------------
    for s1, s2 in pairs:
        idx = defaultdict(list)
        for i, r in enumerate(recs[s2]):
            key = (norm_text(r["name"]), norm_text(r["artist"]))
            idx[key].append(i)
        for r1 in recs[s1]:
            key = (norm_text(r1["name"]), norm_text(r1["artist"]))
            for j in idx.get(key, ()):
                cand.add((r1["record_id"], recs[s2][j]["record_id"]))

    # -- generator 2: shared distinctive track name -------------------------
    # document frequency of normalized track names across BOTH sides of all
    # source pairs; names appearing in >50 records are not distinctive.
    df = defaultdict(int)
    track_index = {}
    for s in srcs:
        idx = defaultdict(list)
        for i, r in enumerate(recs[s]):
            ts = set(norm_text(t) for t in (r["tracks"] or "").split("|") if t)
            for t in ts:
                df[t] += 1
                idx[t].append((s, r["record_id"]))
        track_index[s] = idx
    common = {t for t, c in df.items() if c > 50}
    for s1, s2 in pairs:
        for r1 in recs[s1]:
            ts = set(norm_text(t) for t in (r1["tracks"] or "").split("|") if t)
            seen = set()
            for t in ts - common:
                for s2r, rid in track_index[s2].get(t, ()):
                    if rid not in seen:
                        seen.add(rid)
                        cand.add((r1["record_id"], rid))

    # -- generator 3: embedding NN ------------------------------------------
    n1 = {s: len(recs[s]) for s in srcs}
    emb = {s: load_emb(s, n1[s]) for s in srcs}
    for s1, s2 in pairs:
        nn = topk_nn(emb[s1], emb[s2], k=10)
        for i, row in enumerate(recs[s1]):
            for j in nn[i]:
                cand.add((row["record_id"], recs[s2][j]["record_id"]))

    # canonicalize pair direction (sort ids) and write
    out = sorted((a, b) for a, b in cand)
    path = os.path.join(SUB, "blocking", "candidates.csv")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id1", "id2"])
        w.writerows(out)
    os.rename(path + ".tmp", path)

    by_src = defaultdict(int)
    for a, b in out:
        s = a.split("_")[0] + "-" + b.split("_")[0]
        by_src[s] += 1
    diag = {"total_pairs": len(out), "by_source_pair": dict(by_src)}
    print(json.dumps(diag, indent=2))


if __name__ == "__main__":
    sys.exit(main())
