#!/usr/bin/env python
"""Fusion: clusters = connected components of correspondences (union-find),
then fuse attributes with deterministic source-priority rules.
Writes submission/membership.csv, submission/fused.csv, fusion/provenance.csv."""
import csv, json, os
from collections import defaultdict, Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = os.path.join(ROOT, "submission")

ATTRS = ["type", "title", "authors", "publication_year", "journal", "volume",
         "issue", "first_page", "last_page", "referenced_works_count",
         "cited_by_count"]
SRC_PRIO = {"crossref": 0, "dblp": 1, "open_alex": 2}


def load_norm(src):
    with open(os.path.join(SUB, "normalization", src + ".csv")) as f:
        return {row["record_id"]: row for row in csv.DictReader(f)}


def main():
    norm = {s: load_norm(s) for s in ["crossref", "dblp", "open_alex"]}

    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            if ra > rb:
                ra, rb = rb, ra
            parent[rb] = ra

    all_ids = list(norm["crossref"]) + list(norm["dblp"]) + list(norm["open_alex"])
    for r in all_ids:
        parent[r] = r
    with open(os.path.join(SUB, "correspondences.csv")) as f:
        for row in csv.DictReader(f):
            union(row["id1"], row["id2"])

    clusters = defaultdict(list)
    for r in all_ids:
        clusters[find(r)].append(r)
    keys = sorted(clusters, key=lambda k: min(clusters[k]))

    prov_rows = []
    tf = open(os.path.join(SUB, "fused.csv.tmp"), "w", newline="")
    w = csv.writer(tf)
    w.writerow(["_id"] + ATTRS)
    tm = open(os.path.join(SUB, "membership.csv.tmp"), "w", newline="")
    wm = csv.writer(tm)
    wm.writerow(["record_id", "source", "cluster_id"])

    def parse_authors(v):
        try:
            return json.loads(v)
        except Exception:
            return []

    for cid, key in enumerate(keys):
        members = clusters[key]
        fused_id = "ent-%06d" % cid
        rows = [dict(norm[m.rsplit("-", 1)[0]][m], src=m.rsplit("-", 1)[0], record_id=m) for m in members]
        vals = {}
        for attr in ATTRS:
            if attr == "authors":
                best = max(rows, key=lambda r: (len(parse_authors(r["authors"])), -SRC_PRIO[r["src"]]))
                lst = parse_authors(best["authors"])
                vals[attr] = json.dumps(lst, ensure_ascii=False)
                prov_rows.append((fused_id, attr, [r["record_id"] for r in rows
                                                   if parse_authors(r["authors"]) == lst and lst]))
            elif attr in ("referenced_works_count", "cited_by_count"):
                cands = [(int(r[attr]), r) for r in rows if r[attr] != ""]
                if cands:
                    mrow = max(cands, key=lambda t: (t[0], -SRC_PRIO[t[1]["src"]]))[1]
                    vals[attr] = str(mrow[attr])
                    prov_rows.append((fused_id, attr, [mrow["record_id"]]))
                else:
                    vals[attr] = ""
            elif attr == "publication_year":
                cands = [(r[attr], r) for r in rows if r[attr] != ""]
                if cands:
                    c = Counter(v for v, _ in cands)
                    bestv = min(c, key=lambda v: (-c[v], v))
                    mrow = next(r for v, r in cands if v == bestv)
                    vals[attr] = bestv
                    prov_rows.append((fused_id, attr, [mrow["record_id"]]))
                else:
                    vals[attr] = ""
            else:
                cands = [(r[attr], r) for r in rows if r[attr] != ""]
                if cands:
                    bestv, mrow = min(cands, key=lambda t: (SRC_PRIO[t[1]["src"]], len(t[0])))
                    vals[attr] = bestv
                    prov_rows.append((fused_id, attr, [mrow["record_id"]]))
                else:
                    vals[attr] = ""
        w.writerow([fused_id] + [vals[a] for a in ATTRS])
        for mid in members:
            wm.writerow([mid, mid.rsplit("-", 1)[0], fused_id])
    tf.close()
    os.rename(os.path.join(SUB, "fused.csv.tmp"), os.path.join(SUB, "fused.csv"))
    tm.close()
    os.rename(os.path.join(SUB, "membership.csv.tmp"), os.path.join(SUB, "membership.csv"))

    os.makedirs(os.path.join(SUB, "fusion"), exist_ok=True)
    tp = open(os.path.join(SUB, "fusion", "provenance.csv.tmp"), "w", newline="")
    wp = csv.writer(tp)
    wp.writerow(["_id", "attribute", "record_ids"])
    for eid, attr, ids in prov_rows:
        wp.writerow([eid, attr, "|".join(ids)])
    tp.close()
    os.rename(os.path.join(SUB, "fusion", "provenance.csv.tmp"),
              os.path.join(SUB, "fusion", "provenance.csv"))
    print("entities", len(keys))


if __name__ == "__main__":
    main()
