#!/usr/bin/env python
"""Add embedding-based candidate pairs (top-k cosine, cross-source) to candidates."""
import csv, json, os
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
SUB = os.path.join(ROOT, "submission")

# embeddings were built from work/labels/<src>.csv, whose rows match
# submission/normalization/<src>.csv order (both derive from the same source order).

def main():
    ids, srcs = [], []
    embs = {}
    for s in ["crossref", "dblp", "open_alex"]:
        E = np.load(os.path.join(WORK, "emb", s + ".npy"))
        embs[s] = E / (np.linalg.norm(E, axis=1, keepdims=True) + 1e-9)
        with open(os.path.join(SUB, "normalization", s + ".csv")) as f:
            r = csv.reader(f); next(r)
            for row in r:
                ids.append(row[0]); srcs.append(s)
    srcs = np.array(srcs)
    n = len(ids)
    print("n", n)
    E = np.vstack([embs["crossref"], embs["dblp"], embs["open_alex"]])

    existing = set()
    with open(os.path.join(SUB, "blocking", "candidates.csv")) as f:
        r = csv.reader(f); next(r)
        for row in r:
            existing.add((row[0], row[1]))
    print("existing", len(existing))

    # only consider pairs with matching year within 1 to keep this tractable
    years = []
    for s in ["crossref", "dblp", "open_alex"]:
        with open(os.path.join(SUB, "normalization", s + ".csv")) as f:
            rd = csv.DictReader(f)
            for row in rd:
                years.append(int(row["publication_year"]) if row["publication_year"] else -1)
    years = np.array(years)

    K = 5
    added = 0
    CHUNK = 20000
    for start in range(0, n, CHUNK):
        end = min(n, start + CHUNK)
        S = E[start:end] @ E.T
        for j in range(start, end):
            row = S[j - start]
            cand_idx = np.argpartition(-row, K + 1)[:K + 1]
            for i2 in cand_idx:
                if i2 == j:
                    continue
                if srcs[j] == srcs[i2]:
                    continue
                if years[j] >= 0 and years[i2] >= 0 and abs(int(years[j]) - int(years[i2])) > 1:
                    continue
                a, b = (ids[j], ids[i2]) if j < i2 else (ids[i2], ids[j])
                if (a, b) not in existing:
                    existing.add((a, b)); added += 1
        print("chunk", start, "added", added)
    pairs = sorted(existing)
    out = os.path.join(SUB, "blocking", "candidates.csv")
    tmp = out + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id1", "id2"])
        for p in pairs:
            w.writerow(p)
    os.rename(tmp, out)
    print("total candidates", len(pairs))

if __name__ == "__main__":
    main()
