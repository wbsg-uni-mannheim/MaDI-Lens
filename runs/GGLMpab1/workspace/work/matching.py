#!/usr/bin/env python
"""Matching: score all candidate pairs; heuristic or trained classifier.

Writes submission/matching/scored_pairs.csv (every scored pair, decision)
and submission/correspondences.csv (accepted edges after greedy 1-1 per pair).
"""
import argparse, csv, json, os
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
SUB = os.path.join(ROOT, "submission")

TYPES = {"article", "inproceedings", "incollection", "posted-content", "review",
         "editorial", "letter", "preprint", "erratum", "book-chapter", "paratext"}


def load_recs():
    recs = []
    with open(os.path.join(WORK, "recs.json")) as f:
        for line in f:
            recs.append(json.loads(line))
    return recs


def heuristic_scores(F):
    jt = F["jt"]; ja = F["jac_a"]; yreq = F["yr_eq"]; yrabs = F["yr_abs"]
    # refined author similarity (greedy name matching) where computed
    ref = os.path.join(WORK, "auth_refine.npz")
    if os.path.exists(ref):
        R = np.load(ref)
        ja = ja.copy(); ja[R["sel"]] = np.maximum(ja[R["sel"]], R["asim"])
    pg = F["pg_eq"]; vol = F["vol_eq"]; iss = F["iss_eq"]; jj = F["jacc_j"]; bp = F["both_pages"]
    year_missing = (yrabs == 0) & (yreq == 0)
    score = 0.45 * jt + 0.25 * ja + 0.12 * (yreq | year_missing) + \
            0.06 * jj + 0.04 * (pg > 0) + 0.04 * vol + 0.04 * iss
    # penalties
    score -= 0.15 * ((yrabs >= 2))                            # years differ by >=2
    score -= 0.15 * (bp & (pg == 0))                          # both pages, differ
    score -= 0.35 * (F["type_c"] == 0)                        # conflicting occasions
    score += 0.05 * (F["jmatch"] == 2) - 0.12 * (F["jmatch"] == 0)
    return np.clip(score, 0, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="heuristic", help="path to trained model joblib or 'heuristic'")
    args = ap.parse_args()

    F = np.load(os.path.join(WORK, "pairs_features.npz"))
    with open(os.path.join(SUB, "blocking", "candidates.csv")) as f:
        r = csv.reader(f); next(r)
        ids = [(row[0], row[1]) for row in r]
    assert len(ids) == len(F["jt"])

    if args.model == "heuristic":
        score = heuristic_scores(F)
        dec = (score >= 0.75) & (F["jt"] >= 0.7)
    else:
        import joblib
        model = joblib.load(args.model)
        X = np.column_stack([F[k] for k in ["jt", "jac_a", "yr_eq", "yr_abs", "pg_eq",
                                            "vol_eq", "iss_eq", "jacc_j", "both_pages",
                                            "type_c", "jmatch"]]).astype(np.float32)
        score = model.predict_proba(X)[:, 1]
        thr = json.load(open(args.model + ".meta.json"))["threshold"]
        dec = score >= thr

    out = os.path.join(SUB, "matching")
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, "scored_pairs.csv.tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id1", "id2", "score", "decision"])
        for i in range(len(ids)):
            w.writerow([ids[i][0], ids[i][1], f"{score[i]:.4f}", int(dec[i])])
    os.rename(tmp, os.path.join(out, "scored_pairs.csv"))
    print("scored pairs", len(ids), "decided match", int(dec.sum()))

    # greedy one-to-one accepted edges, cross-source only
    order = np.argsort(-score)
    used = set()
    acc = []
    for i in order:
        if not dec[i]:
            continue
        a, b = ids[i]
        if a in used or b in used:
            continue
        used.add(a); used.add(b)
        acc.append((a, b, score[i]))
    tmp = os.path.join(SUB, "correspondences.csv.tmp")
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id1", "id2", "score"])
        for a, b, s in acc:
            w.writerow([a, b, f"{s:.4f}"])
    os.rename(tmp, os.path.join(SUB, "correspondences.csv"))
    print("accepted edges", len(acc))


if __name__ == "__main__":
    main()
