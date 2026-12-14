#!/usr/bin/env python
"""Stage 4-6: match scoring, clustering, fusion.

Matching: gradient-boosted trees over the pairwise features, trained on the
harness labeling-service labels (train split), threshold tuned on the val
split. Writes matching/scored_pairs.csv.
Clustering: greedy agglomerative merge over accepted edges with a hard
one-record-per-source constraint. Writes correspondences.csv and
membership.csv.
Fusion: deterministic per-attribute resolvers with provenance. Writes
fused.csv and fusion/provenance.csv.
"""
import csv
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = os.path.join(ROOT, "submission")
WORK = os.path.join(ROOT, "work")

ATTRS = ["name", "artist", "release-date", "release-country",
         "label", "genre", "tracks", "duration"]
SRC_PRIO = {"musicbrainz": 0, "discogs": 1, "lastfm": 2}


def read_norm_all():
    out = {}
    for s in ("discogs", "lastfm", "musicbrainz"):
        with open(os.path.join(SUB, "normalization", s + ".csv"),
                  newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                r["_src"] = s
                out[r["record_id"]] = r
    return out


def src_of(rid):
    return "discogs" if rid.startswith("discogs_") else \
        "musicbrainz" if rid.startswith("mbrainz_") else "lastfm"


def load_labels():
    """Collect all labeled pairs from the labeling-service runs."""
    labels = {}
    base = os.path.join(WORK, "adl", "runs")
    if not os.path.isdir(base):
        return labels
    for d in sorted(os.listdir(base)):
        dd = os.path.join(base, d)
        if not os.path.isdir(dd):
            continue
        cands = (["labels_final.csv"]
                 if os.path.exists(os.path.join(dd, "labels_final.csv"))
                 else [f for f in os.listdir(dd)
                       if f.endswith("labels.csv")
                       and f != "seed_labels_internal.csv"])
        if not cands:
            continue
        with open(os.path.join(dd, cands[0]), newline="",
                  encoding="utf-8") as f:
            for row in csv.DictReader(f):
                a, b = row["id1"], row["id2"]
                y = int(str(row["label"]).strip().upper() in
                        ("1", "TRUE", "YES"))
                labels[(a, b)] = y
                labels[(b, a)] = y
    return labels


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.rename(tmp, path)


def cluster(pos_pairs):
    """Greedy agglomerative merge, at most one record per source per cluster.

    pos_pairs: (id1, id2, score), highest first. Returns list of clusters
    (lists of record ids) plus the accepted edges.
    """
    parent = {}
    members = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    accepted = []
    for a, b, s in pos_pairs:
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        if members.get(ra, {a}) and False:
            pass
        sa = {src_of(m) for m in members.get(ra, {a})}
        sb = {src_of(m) for m in members.get(rb, {b})}
        if sa & sb:
            continue
        # merge rb into ra
        parent[rb] = ra
        merged = members.get(ra, {a}) | members.get(rb, {b})
        members[ra] = merged
        members.pop(rb, None)
        accepted.append((a, b, s))
    clusters = [sorted(v) for v in members.values()]
    return clusters, accepted


def fuse(cid, recs):
    """Deterministic per-attribute fusion. Returns (row, provenance rows)."""
    recs = sorted(recs, key=lambda r: SRC_PRIO[r["_src"]])
    row = {"_id": cid}
    prov = []

    def resolve(attr):
        groups = defaultdict(list)
        for r in recs:
            if r[attr]:
                groups[r[attr].lower()].append(r)
        if not groups:
            return "", ""
        # most-voted value; ties broken by best source priority
        g = max(groups.values(),
                key=lambda g: (len(g), -min(SRC_PRIO[r["_src"]] for r in g)))
        return g[0][attr], "|".join(r["record_id"] for r in g)

    for attr in ["name", "artist", "release-country", "label", "genre"]:
        v, srcs_ = resolve(attr)
        row[attr] = v
        prov.append((cid, attr, srcs_))

    dates = [r["release-date"] for r in recs if r["release-date"]]
    row["release-date"] = dates[0] if dates else ""
    prov.append((cid, "release-date", "|".join(
        r["record_id"] for r in recs if r["release-date"])))

    seen = set()
    tracks = []
    for r in recs:
        for t in (r["tracks"] or "").split("|"):
            t = t.strip()
            if t and t.lower() not in seen:
                seen.add(t.lower())
                tracks.append(t)
    row["tracks"] = "|".join(tracks)
    prov.append((cid, "tracks", "|".join(
        r["record_id"] for r in recs if r["tracks"])))

    durs = [int(r["duration"]) for r in recs if r["duration"]]
    if durs:
        cnt = Counter(durs)
        best_n = max(cnt.values())
        row["duration"] = str(min(d for d in cnt if cnt[d] == best_n))
        prov.append((cid, "duration", "|".join(
            r["record_id"] for r in recs if r["duration"] == row["duration"])))
    else:
        row["duration"] = ""
    row["id"] = recs[0]["record_id"]
    return row, prov


def main():
    data = np.load(os.path.join(WORK, "pair_features.npz"))
    ids = [tuple(x.split("\t")) for x in data["ids"]]
    X = data["X"]

    labels = load_labels()
    key_idx = {p: i for i, p in enumerate(ids)}
    lab_idx, lab_y = [], []
    for k, y in labels.items():
        i = key_idx.get(k)
        if i is not None:
            lab_idx.append(i)
            lab_y.append(y)
    lab_idx = np.array(lab_idx, dtype=int)
    lab_y = np.array(lab_y, dtype=int)
    print(f"usable labels {len(lab_idx)} pos {int(lab_y.sum())} "
          f"neg {int((lab_y == 0).sum())}")

    clf = None
    th = 0.5
    if len(lab_idx) >= 50 and set(lab_y) == {0, 1}:
        from sklearn.ensemble import GradientBoostingClassifier
        rng = np.random.RandomState(42)
        perm = rng.permutation(len(lab_idx))
        n_train = int(0.7 * len(lab_idx))
        tr, va = lab_idx[perm[:n_train]], lab_idx[perm[n_train:]]
        clf = GradientBoostingClassifier(n_estimators=300, max_depth=3,
                                         learning_rate=0.1, random_state=0)
        clf.fit(X[tr], lab_y[perm[:n_train]])
        vy = lab_y[perm[n_train:]]
        vs = clf.predict_proba(X[va])[:, 1]
        best = (0.0, 0.5)
        for t in np.arange(0.2, 0.96, 0.05):
            p = (vs >= t).astype(int)
            tp = int(((p == 1) & (vy == 1)).sum())
            fp = int(((p == 1) & (vy == 0)).sum())
            fn = int(((p == 0) & (vy == 1)).sum())
            f1 = 2 * tp / max(1, 2 * tp + fp + fn)
            if f1 > best[0]:
                best = (f1, float(t))
        th = best[1]
        print("val F1 %.3f at threshold %.2f" % best)
        with open(os.path.join(WORK, "matcher_meta.json"), "w") as f:
            json.dump({"model": "GradientBoostingClassifier(300,3,0.1)",
                       "threshold": th, "val_f1": best[0],
                       "n_train": int(len(tr)), "n_val": int(len(va)),
                       "n_labels": int(len(lab_idx))}, f)
    else:
        print("WARNING: insufficient labels; rule fallback in effect")

    if clf is not None:
        scores = clf.predict_proba(X)[:, 1]
    else:
        scores = np.clip(0.5 * X[:, 4] + 0.4 * X[:, 0] + 0.4 * X[:, 2]
                         + 0.2 * X[:, 16], 0, 1)
    decisions = (scores >= th).astype(int)
    if clf is None:
        decisions = ((X[:, 4] > 0) | (X[:, 0] >= 0.9) |
                     (X[:, 1] >= 0.95) & (X[:, 3] >= 0.9)).astype(int)

    write_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
              ["id1", "id2", "score", "decision"],
              [(ids[i][0], ids[i][1], "%.4f" % scores[i], int(decisions[i]))
               for i in range(len(ids))])

    # ---- clustering -------------------------------------------------------
    pos = [(ids[i][0], ids[i][1], float(scores[i]))
           for i in range(len(ids)) if decisions[i] == 1]
    pos.sort(key=lambda t: -t[2])
    clusters, accepted = cluster(pos)
    print("accepted edges:", len(accepted), "clusters:", len(clusters))

    write_csv(os.path.join(SUB, "correspondences.csv"),
              ["id1", "id2", "score"],
              [(a, b, "%.4f" % s) for a, b, s in accepted])

    # ---- membership / fusion ----------------------------------------------
    recs_all = read_norm_all()
    membership, fused_rows, prov_rows, sizes = [], [], [], Counter()
    for ci, members in enumerate(sorted(clusters, key=lambda m: min(m))):
        cid = "e%05d" % ci
        for m in members:
            membership.append((m, src_of(m), cid))
        sizes[len(members)] += 1
        row, prov = fuse(cid, [recs_all[m] for m in members])
        fused_rows.append([cid] + [row[a] for a in ["id"] + ATTRS])
        prov_rows.extend(prov)
    # singletons for records with no accepted match
    matched = set(r for cl in clusters for r in cl)
    ci = len(clusters)
    for rid in sorted(recs_all):
        if rid not in matched:
            cid = "e%05d" % ci
            ci += 1
            membership.append((rid, src_of(rid), cid))
            row, prov = fuse(cid, [recs_all[rid]])
            fused_rows.append([cid] + [row[a] for a in ["id"] + ATTRS])
            prov_rows.extend(prov)
            sizes[1] += 1

    write_csv(os.path.join(SUB, "membership.csv"),
              ["record_id", "source", "cluster_id"], membership)
    write_csv(os.path.join(SUB, "fused.csv"),
              ["_id", "id"] + ATTRS, fused_rows)
    write_csv(os.path.join(SUB, "fusion", "provenance.csv"),
              ["_id", "attribute", "record_ids"], prov_rows)
    print("entities:", len(fused_rows), "size dist:",
          dict(sorted(sizes.items())))


if __name__ == "__main__":
    sys.exit(main())
