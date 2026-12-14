"""Stage 5: clusters -> fused entities with source-priority + agreement rules."""
import json
import os
import pandas as pd
from common import SOURCES, SUB, CACHE, ATTRS, write_csv

N = {s: pd.read_pickle(os.path.join(CACHE, f"norm_{s}.pkl")) for s in SOURCES}
R = pd.concat([N[s].assign(_src=s) for s in SOURCES]).set_index("record_id")
C = pd.read_pickle(os.path.join(CACHE, "corr.pkl"))

parent = {}


def find(x):
    parent.setdefault(x, x)
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


for a, b in zip(C.id1, C.id2):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[max(ra, rb)] = min(ra, rb)
clusters = {}
for rid in R.index:
    clusters.setdefault(find(rid), []).append(rid)

PRIO = {"discogs": 0, "musicbrainz": 1, "lastfm": 2}


def specific(d):
    return d and not d.endswith("-01-01")


def pick(members, attr):
    """returns (value, [record ids it came from])"""
    vals = [(PRIO[R.at[m, "_src"]], m, R.at[m, attr]) for m in members]
    vals = sorted(v for v in vals if v[2] != "")
    if not vals:
        return "", []
    if attr == "release-date":
        sp = [v for v in vals if specific(v[2])]
        if sp:
            vals = sp
    if attr == "duration":
        best = max(vals, key=lambda v: (sum(abs(int(v[2]) - int(w[2])) <= 5 for w in vals), -v[0]))
        return best[2], [w[1] for w in vals if abs(int(best[2]) - int(w[2])) <= 5]
    v = vals[0][2]
    src = [w[1] for w in vals if w[2] == vals[0][2]]
    return v, src


rows, mem, prov = [], [], []
for cid, ms in clusters.items():
    ms = sorted(ms, key=lambda m: PRIO[R.at[m, "_src"]])
    _id = ms[0]
    row = {"_id": _id}
    for a in ATTRS:
        v, src = pick(ms, a)
        row[a] = v
        if v != "":
            prov.append((_id, a, "|".join(src)))
    rows.append(row)
    for m in ms:
        mem.append((m, R.at[m, "_src"], _id))
fused = pd.DataFrame(rows, columns=["_id"] + ATTRS)
write_csv(fused, os.path.join(SUB, "fused.csv"))
write_csv(pd.DataFrame(mem, columns=["record_id", "source", "cluster_id"]),
          os.path.join(SUB, "membership.csv"))
write_csv(pd.DataFrame(prov, columns=["_id", "attribute", "record_ids"]),
          os.path.join(SUB, "fusion", "provenance.csv"))
print("entities", len(fused), "multi-record", sum(len(v) > 1 for v in clusters.values()))
