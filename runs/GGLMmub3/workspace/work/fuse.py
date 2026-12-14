#!/usr/bin/env python3
"""Stage 5-6: one-to-one matching per source pair, clustering, fusion.

Accepted edges = correspondences.csv (after greedy one-to-one per source
pair and cluster-level conflict resolution). Fused values resolved with
deterministic rules and provenance.
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd

WS = Path(__file__).resolve().parent.parent
SUB = WS / "submission"
THRESH = 0.55
SRC_PRIORITY = {"musicbrainz": 0, "discogs": 1, "lastfm": 2}


def source_of(rid):
    for s in ("discogs", "lastfm", "musicbrainz"):
        if rid.startswith(s[:5]) and s[:5] in rid.lower():
            pass
    if rid.startswith("discogs"):
        return "discogs"
    if rid.startswith("lastFM"):
        return "lastfm"
    if rid.startswith("mbrainz"):
        return "musicbrainz"
    raise ValueError(rid)


def main(thresh=THRESH):
    pairs = pd.read_csv(SUB / "matching" / "scored_pairs.csv", dtype=str)
    pairs["score"] = pairs["score"].astype(float)
    pairs = pairs[pairs["decision"] == "1"].copy()
    pairs = pairs.sort_values(["score", "id1", "id2"],
                              ascending=[False, True, True])

    # greedy one-to-one within each source pair
    used = defaultdict(set)
    edges = []
    for _, r in pairs.iterrows():
        a, b = source_of(r["id1"]), source_of(r["id2"])
        if a == b:
            continue
        if r["id1"] in used[(a, b)] or r["id2"] in used[(a, b)]:
            continue
        used[(a, b)].add(r["id1"])
        used[(a, b)].add(r["id2"])
        edges.append((r["id1"], r["id2"], r["score"]))

    # greedy agglomerative clustering with at-most-one-record-per-source
    root = {}
    members = {}  # root -> {source: record_id}

    def find(x):
        root.setdefault(x, x)
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x

    accepted = []
    for a, b, s in edges:
        for r, src in ((a, source_of(a)), (b, source_of(b))):
            root.setdefault(r, r)
            members.setdefault(r, {})[src] = r
        ra, rb = find(a), find(b)
        if ra == rb:
            accepted.append((a, b, s))
            continue
        ma = members[ra]
        mb = members[rb]
        if ma.get("discogs") and mb.get("discogs"):
            continue
        if ma.get("lastfm") and mb.get("lastfm"):
            continue
        if ma.get("musicbrainz") and mb.get("musicbrainz"):
            continue
        # merge rb into ra
        ma.update(mb)
        root[rb] = ra
        del members[rb]
        accepted.append((a, b, s))

    # cluster assignment
    clusters = defaultdict(list)
    for k in list(root):
        clusters[find(k)].append(k)

    # write correspondences
    corr = pd.DataFrame(accepted, columns=["id1", "id2", "score"]).sort_values(["id1", "id2"])
    tmp = SUB / "correspondences.csv.tmp"
    corr.to_csv(tmp, index=False)
    tmp.rename(SUB / "correspondences.csv")
    print("correspondences:", len(corr))

    # singletons for every unmatched record
    norm = {}
    for src in ["discogs", "lastfm", "musicbrainz"]:
        df = pd.read_csv(SUB / "normalization" / f"{src}.csv", dtype=str).fillna("")
        norm[src] = df.set_index("record_id")

    cid_map = {}
    n = 0
    for root, mem in sorted(clusters.items(), key=lambda kv: min(kv[1])):
        n += 1
        cid = f"e_{n:06d}"
        for k in mem:
            cid_map[k] = cid
    all_ids = set()
    for src in norm:
        all_ids |= set(norm[src].index)
    memb_rows = []
    for rid in sorted(all_ids):
        cid = cid_map.get(rid)
        if cid is None:
            n += 1
            cid = f"e_{n:06d}"
            cid_map[rid] = cid
        src = source_of(rid)
        memb_rows.append({"record_id": rid, "source": src, "cluster_id": cid})
    memb = pd.DataFrame(memb_rows)
    tmp = SUB / "membership.csv.tmp"
    memb.to_csv(tmp, index=False)
    tmp.rename(SUB / "membership.csv")
    print("entities:", memb.cluster_id.nunique())

    fuse_clusters(cid_map, norm)


def fuse_clusters(cid_map, norm):
    attrs = ["name", "artist", "release-date", "release-country", "label",
             "genre", "tracks", "duration"]
    clusters = defaultdict(list)
    for rid, cid in cid_map.items():
        src = source_of(rid)
        clusters[cid].append((src, rid))

    fused_rows = []
    prov_rows = []
    for cid in sorted(clusters):
        mem = clusters[cid]
        recs = [(s, rid, norm[s].loc[rid]) for s, rid in mem]

        def pick(attr, prefer="longest"):
            vals = [(s, rid, r[attr]) for s, rid, r in recs if r[attr]]
            if not vals:
                return "", []
            if prefer == "longest":
                vals.sort(key=lambda x: (-len(x[2]), SRC_PRIORITY.get(x[0], 9)))
            elif prefer == "priority":
                vals.sort(key=lambda x: (SRC_PRIORITY.get(x[0], 9),))
            elif prefer == "mode":
                c = Counter(v for _, _, v in vals)
                best = max(c.values())
                vals = [v for v in vals if c[v[2]] == best]
                vals.sort(key=lambda x: (SRC_PRIORITY.get(x[0], 9),))
            return vals[0][2], [(v[1]) for v in vals]

        row = {"_id": cid}
        for attr in attrs:
            if attr == "release-date":
                v, ids = pick(attr, "priority")
            elif attr in ("label", "genre"):
                v, ids = pick(attr, "mode")
            elif attr == "duration":
                vals = [int(r["duration"]) for _, _, r in recs if r["duration"]]
                if not vals:
                    v, ids = "", []
                else:
                    v, ids = str(int(round(statistics.median(vals)))), [rid for s, rid, r in recs if r["duration"]]
            elif attr == "tracks":
                v, ids = pick(attr, "longest")
            else:
                v, ids = pick(attr, "priority")
            row[attr] = v
            if ids:
                prov_rows.append({"_id": cid, "attribute": attr,
                                  "record_ids": "|".join(ids)})
        fused_rows.append(row)

    fused = pd.DataFrame(fused_rows).sort_values("_id")
    tmp = SUB / "fused.csv.tmp"
    fused.to_csv(tmp, index=False)
    tmp.rename(SUB / "fused.csv")

    prov = pd.DataFrame(prov_rows).sort_values(["_id", "attribute"])
    tmp = SUB / "fusion" / "provenance.csv.tmp"
    tmp.parent.mkdir(exist_ok=True)
    prov.to_csv(tmp, index=False)
    tmp.rename(SUB / "fusion" / "provenance.csv")
    print("fused rows:", len(fused))


if __name__ == "__main__":
    main(float(sys.argv[1]) if len(sys.argv) > 1 else THRESH)
