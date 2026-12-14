"""Stage 4: score candidates, decide, one-record-per-source greedy clustering."""
import os
import numpy as np
import pandas as pd
from common import SUB, CACHE, write_csv
from scoring import score

TH = float(os.environ.get("MATCH_TH", 0.8))
SRC = lambda i: i.split("_")[0]

F = pd.read_pickle(os.path.join(CACHE, "feats.pkl"))
F["base"] = score(F)

# transitive support through the third source
E = pd.concat([F[["id1", "id2", "base"]],
               F[["id2", "id1", "base"]].rename(columns={"id2": "id1", "id1": "id2"})])
E = E[E.base >= TH - 0.1]
J = E.merge(E, left_on="id2", right_on="id1", suffixes=("_a", "_b"))
J = J[(J.id1_a != J.id2_b) & (J.id1_a.map(SRC) != J.id2_b.map(SRC))]
J["sup"] = np.minimum(J.base_a, J.base_b)
sup = J.groupby(["id1_a", "id2_b"]).sup.max()
sup.index.names = ["id1", "id2"]
F = F.merge(sup.reset_index(), on=["id1", "id2"], how="left")
F["score"] = np.clip(F.base + np.where(F.sup >= TH, 0.05, 0), 0, 1).round(4)
F["decision"] = (F.score >= TH).astype(int)
write_csv(F[["id1", "id2", "score", "decision"]],
          os.path.join(SUB, "matching", "scored_pairs.csv"))

# greedy clustering: highest score first, never two records of one source
P = F[F.decision == 1].sort_values(["score", "id1", "id2"],
                                    ascending=[False, True, True])
parent, members = {}, {}


def find(x):
    parent.setdefault(x, x)
    members.setdefault(x, {SRC(x)})
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


acc = []
for a, b, s in zip(P.id1, P.id2, P.score):
    ra, rb = find(a), find(b)
    if ra == rb:
        acc.append((a, b, s))
        continue
    if members[ra] & members[rb]:
        continue
    parent[rb] = ra
    members[ra] |= members[rb]
    acc.append((a, b, s))
C = pd.DataFrame(acc, columns=["id1", "id2", "score"])
write_csv(C, os.path.join(SUB, "correspondences.csv"))
C.to_pickle(os.path.join(CACHE, "corr.pkl"))
F.to_pickle(os.path.join(CACHE, "scored.pkl"))
print("decided", F.decision.sum(), "accepted", len(C))
print((C.id1.str[:3] + "-" + C.id2.str[:3]).value_counts())
