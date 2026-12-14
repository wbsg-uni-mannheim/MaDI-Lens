"""Stage 5: constrained greedy clustering. Edges with score >= T are processed in descending score order;
an edge is accepted only if the merged cluster keeps at most one record per source (one release per source)."""
import os, sys
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SUB = f"{ROOT}/submission"; DATA = f"{ROOT}/task/input/data"
T = float(os.environ.get("CLUSTER_T", 0.5))
SRC_OF = lambda rid: "discogs" if rid.startswith("discogs_") else ("lastfm" if rid.startswith("lastFM_") else "musicbrainz")

def main(scored=f"{SUB}/matching/scored_pairs.csv", out_dir=SUB):
    s = pd.read_csv(scored, dtype={"id1": str, "id2": str})
    s = s[s.score >= T].copy()
    # phase 0: edges involving MusicBrainz (richest evidence), phase 1: Last.fm-Discogs edges
    s["phase"] = (~(s.id1.str.startswith("mbrainz") | s.id2.str.startswith("mbrainz"))).astype(int)
    s = s.sort_values(["phase", "score", "id1", "id2"], ascending=[True, False, True, True])
    parent, members = {}, {}
    def find(x):
        while parent.get(x, x) != x:
            x = parent[x]
        return x
    acc = []
    for a, b, sc in zip(s.id1, s.id2, s.score):
        ra, rb = find(a), find(b)
        if ra == rb:  # consistent with the cluster already formed: keep as accepted edge
            acc.append((a, b, sc))
            continue
        ma, mb = members.get(ra, {SRC_OF(a): a}), members.get(rb, {SRC_OF(b): b})
        if set(ma) & set(mb):
            continue
        parent[rb] = ra
        members[ra] = {**ma, **mb}
        members.pop(rb, None)
        acc.append((a, b, sc))
    corr = pd.DataFrame(acc, columns=["id1", "id2", "score"])
    corr.to_csv(f"{out_dir}/correspondences.csv.tmp", index=False)
    os.replace(f"{out_dir}/correspondences.csv.tmp", f"{out_dir}/correspondences.csv")
    rows = []
    for src, col in [("discogs", "rec_uid"), ("lastfm", "item_code"), ("musicbrainz", "Attribute_1")]:
        ids = pd.read_csv(f"{DATA}/{src}.csv", dtype=str, usecols=[col])[col]
        for rid in ids:
            rows.append((rid, src, find(rid)))
    m = pd.DataFrame(rows, columns=["record_id", "source", "root"])
    # deterministic cluster id: smallest member id
    m["cluster_id"] = "c_" + m.groupby("root").record_id.transform("min")
    m[["record_id", "source", "cluster_id"]].to_csv(f"{out_dir}/membership.csv.tmp", index=False)
    os.replace(f"{out_dir}/membership.csv.tmp", f"{out_dir}/membership.csv")
    sz = m.groupby("cluster_id").size()
    print("T", T, "accepted edges", len(corr), "clusters", len(sz), "size dist", sz.value_counts().sort_index().to_dict())
    print(m.groupby("cluster_id").source.apply(lambda x: "+".join(sorted(x))).value_counts().to_dict())

if __name__ == "__main__":
    main()
