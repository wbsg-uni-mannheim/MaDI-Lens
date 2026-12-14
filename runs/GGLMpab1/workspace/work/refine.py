#!/usr/bin/env python
"""Refine author similarity for high-title-similarity candidate pairs.

Computes greedy pairwise name matching (token overlap with initials support)
between the two author lists, writes work/auth_refine.npz (indices into the
candidate file, restricted to pairs with title jaccard >= 0.5).
"""
import csv, json, os, re
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")


def name_tokens(name):
    return [t for t in re.findall(r"[a-zA-Z]+", name.lower()) if t]


def name_sim(a, b):
    ta, tb = set(name_tokens(a)), set(name_tokens(b))
    if not ta or not tb:
        return 0.0
    inter = len(ta & tb)
    # token containment both ways (handles initials/subsets poorly if empty)
    inter += sum(1 for x in ta if len(x) == 1 for y in tb if y.startswith(x) and x != y) * 0.5
    inter += sum(1 for x in tb if len(x) == 1 for y in ta if y.startswith(x) and x != y) * 0.5
    return inter / max(len(ta), len(tb))


def list_sim(A, B):
    """symmetric greedy match coverage in [0,1]"""
    if not A or not B:
        return -1.0
    used = [False] * len(B)
    scores = []
    for a in A:
        best, bi = 0.0, -1
        for j, b in enumerate(B):
            if used[j]:
                continue
            s = name_sim(a, b)
            if s > best:
                best, bi = s, j
        if bi >= 0 and best > 0.2:
            used[bi] = True
        scores.append(best)
    return sum(scores) / max(len(A), len(B))


def main():
    recs = [json.loads(l) for l in open(os.path.join(WORK, "recs.json"))]
    idx = {r["id"]: r["i"] for r in recs}
    F = np.load(os.path.join(WORK, "pairs_features.npz"))
    jt = F["jt"]
    with open(os.path.join(ROOT, "submission", "blocking", "candidates.csv")) as f:
        r = csv.reader(f); next(r)
        ids = [(row[0], row[1]) for row in r]
    sel = np.where(jt >= 0.5)[0]
    print("refining", len(sel), "pairs")
    asim = np.full(len(ids), -1.0, dtype=np.float32)
    for n, k in enumerate(sel):
        a, b = recs[idx[ids[k][0]]], recs[idx[ids[k][1]]]
        asim[k] = list_sim(a["authors"], b["authors"])
        if n % 20000 == 0:
            print(n, flush=True)
    np.savez_compressed(os.path.join(WORK, "auth_refine.npz.tmp.npz"),
                        sel=sel, asim=asim[sel])
    os.rename(os.path.join(WORK, "auth_refine.npz.tmp.npz"),
              os.path.join(WORK, "auth_refine.npz"))
    print("saved")


if __name__ == "__main__":
    main()
