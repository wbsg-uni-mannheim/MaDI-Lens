"""End-to-end pipeline: schema mapping, normalization, blocking, matching, clustering, fusion."""
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import normalize as N  # noqa: E402

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(WS, "task/input/data")
SUB = os.path.join(WS, "submission")
ATTRS = ["name", "releaseYear", "developer", "genres", "publisher", "platform", "criticScore", "userScore",
         "ESRB", "series"]


def write_csv(df, rel):
    path = os.path.join(SUB, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path + ".tmp", index=False)
    os.replace(path + ".tmp", path)


# ------------------------------------------------------------------ schema mapping
SM = {
    "dbpedia": {"wiki_ref": "id", "title": "name", "launch_yr": "releaseYear", "studio": "developer",
                "system": "platform", "genre": "genres", "franchise": "series"},
    "metacritic": {"mc_id": "id", "game_title": "name", "year_published": "releaseYear", "made_by": "developer",
                   "console": "platform", "genres": "genres", "press_rating": "criticScore",
                   "player_rating": "userScore", "age_rating": "ESRB"},
    "sales": {"rec_id": "id", "prod_title": "name", "launch_dt": "releaseYear", "studio": "developer",
              "dist": "publisher", "hw": "platform", "genre": "genres", "press_score": "criticScore",
              "comm_rating": "userScore", "age_classification": "ESRB"},
}
IDCOL = {"dbpedia": "wiki_ref", "metacritic": "mc_id", "sales": "rec_id"}


def stage_sm():
    rows = [(s, c, "videogames", t, 1.0) for s, m in SM.items() for c, t in m.items()]
    write_csv(pd.DataFrame(rows, columns=["source_dataset", "source_column", "target_dataset", "target_column",
                                          "score"]), "sm_mapping.csv")


# ------------------------------------------------------------------ normalization
def stage_norm():
    raw = {s: pd.read_csv(os.path.join(DATA, f"{s}.csv"), dtype=str, keep_default_na=False) for s in SM}
    out = {}
    for s, df in raw.items():
        m = SM[s]
        inv = {t: c for c, t in m.items()}
        recs = []
        for r in df.to_dict("records"):
            g = lambda a: r.get(inv[a], "") if a in inv else ""  # noqa: E731
            d = {"record_id": r[IDCOL[s]]}
            d["name"] = N.clean_title(g("name"))
            d["releaseYear"] = N.date_str(g("releaseYear"))
            if s == "metacritic":
                d["developer"] = N.mc_dev(g("developer"))
            else:
                dev = N.clean_company(g("developer"))
                if s == "dbpedia" and dev.lower() in N._P:  # misaligned platform value in studio column
                    dev = ""
                d["developer"] = dev
            graw = g("genres")
            if s == "metacritic":
                labels = list(dict.fromkeys(x.strip() for x in graw.split(",") if x.strip()))
                d["genres"] = N.norm_genres(labels, context=graw)
            else:
                d["genres"] = N.norm_genres([graw.strip()] if graw.strip() else [])
            d["publisher"] = N.clean_company(g("publisher"))
            d["platform"] = N.norm_platform(g("platform"))
            d["criticScore"] = N.int_str(g("criticScore"))
            d["userScore"] = N.float_str(g("userScore"))
            d["ESRB"] = N.esrb(g("ESRB"))
            d["series"] = N.clean_series(g("series"))
            d["_key"] = N.key_title(g("name"))
            recs.append(d)
        nd = pd.DataFrame(recs)
        o = nd[["record_id"] + ATTRS].copy()
        o["genres"] = o["genres"].map(lambda l: json.dumps(l, ensure_ascii=False) if l else "")
        write_csv(o, f"normalization/{s}.csv")
        out[s] = nd
    return out


# ------------------------------------------------------------------ units
def build_units(nd):
    """Blocking units. dbpedia is a cartesian explosion (one row per date x platform x genre x ...), so for
    blocking all dbpedia rows with the same title key and platform form one group; matching then picks
    single rows (one record per source per entity)."""
    units = []
    for s, df in nd.items():
        if s == "dbpedia":
            for (k, p), grp in df.groupby(["_key", "platform"], sort=False):
                years = sorted({int(y[:4]) for y in grp.releaseYear if y})
                units.append(dict(src=s, ids=list(grp.record_id), key=k, platform=p, years=years))
        else:
            for r in df.rename(columns={"_key": "key"}).itertuples():
                years = [int(r.releaseYear[:4])] if r.releaseYear else []
                units.append(dict(src=s, ids=[r.record_id], key=r.key, platform=r.platform, years=years))
    return units


def record_units(nd):
    units, idx = [], {}
    for s, df in nd.items():
        for r in df.rename(columns={"_key": "key"}).itertuples():
            idx[r.record_id] = len(units)
            units.append(dict(src=s, ids=[r.record_id], key=r.key, platform=r.platform,
                              years=[int(r.releaseYear[:4])] if r.releaseYear else [], gen=set(r.genres)))
    return units, idx


def year_gap(a, b):
    if not a or not b:
        return None
    return min(abs(x - y) for x in a for y in b)


import re as _re
_NUM = _re.compile(r"\d")
_VARIANT = {"episode", "season", "dlc", "expansion", "pack", "edition", "legends", "empires", "remastered", "hd",
            "collection", "2nd", "3rd", "encore", "deluxe", "gold", "goty", "complete", "trilogy", "chapter",
            "part", "all", "play", "allplay", "extreme", "returns", "reloaded", "redux", "definitive", "remake",
            "portable", "advance", "ds", "3d", "online", "black", "plus", "ultimate", "anniversary", "special",
            "xl", "vs", "rearmed", "revelations", "origins", "evolution", "party", "unleashed",
            "rising", "revolution", "zero", "chronicles", "director", "directors", "cut", "royal", 
            "mix", "jr", "kids", "junior", "mobile", "tactics", 
            "f", "s", "x", "z", "ex", "dx", "ii", "next", "new", "super", "mini", "lite", "pocket"}


def title_score(ka, kb, tsim):
    if ka == kb:
        return 1.0
    ta, tb = ka.split(), kb.split()
    na = sorted(t for t in ta if _NUM.search(t))
    nb = sorted(t for t in tb if _NUM.search(t))
    if na != nb:
        return min(0.5, tsim / 100.0)
    sa, sb = set(ta), set(tb)
    if sa == sb:
        return 0.97
    if sa < sb or sb < sa:
        extra = (sb - sa) if sa < sb else (sa - sb)
        if extra & _VARIANT:
            return 0.6
        short, long_ = (ta, tb) if len(sa) < len(sb) else (tb, ta)
        if len(set(short)) < 2:
            return 0.8
        # extra words only at the end = subtitle/DLC-like suffix -> weak; prefix/infix (brand) -> strong
        if long_[:len(short)] == short:
            return 0.86
        if long_[len(long_) - len(short):] == short:
            return 0.92
        return 0.86
    r = tsim / 100.0
    return r if r >= 0.9 else r - 0.1


def score_pair(u, v, tsim):
    t = title_score(u["key"], v["key"], tsim)
    gap = year_gap(u["years"], v["years"])
    db = "dbpedia" in (u["src"], v["src"])
    if gap is None:
        pen = 0.02
    elif gap == 0:
        pen = 0.0
    elif gap == 1:
        pen = 0.01 if db else 0.05
    elif gap <= 3:
        pen = 0.05 if db else 0.08
    else:
        pen = 0.1 if db else 0.4
    return round(max(0.0, min(1.0, t - pen)), 4)


THRESH = 0.88
WEAK = 0.84


def block(units):
    by = defaultdict(lambda: defaultdict(list))
    for i, u in enumerate(units):
        if u["platform"]:
            by[u["platform"]][u["src"]].append(i)
    cand = {}
    srcs = ["dbpedia", "metacritic", "sales"]
    for p, d in by.items():
        for a_i in range(3):
            for b_i in range(a_i + 1, 3):
                A, B = d.get(srcs[a_i], []), d.get(srcs[b_i], [])
                if not A or not B:
                    continue
                ka = [units[i]["key"] for i in A]
                kb = [units[i]["key"] for i in B]
                M = process.cdist(ka, kb, scorer=fuzz.token_sort_ratio, workers=-1, score_cutoff=75)
                M2 = process.cdist(ka, kb, scorer=fuzz.token_set_ratio, workers=-1, score_cutoff=90)
                ii, jj = np.nonzero((M > 0) | (M2 > 0))
                for x, y in zip(ii, jj):
                    ts = float(M[x, y])
                    # token_set credit only for short subtitle differences
                    if M2[x, y] > 0 and ts < 85:
                        ts = max(ts, float(M2[x, y]) - 12)
                    cand[(A[x], B[y])] = ts
    return cand


def score_records(gunits, cand, runits, ridx):
    """Score each (dbpedia row | record) x record pair inside the group-level candidates."""
    scored = []
    for (gi, gj), ts in cand.items():
        for a in gunits[gi]["ids"]:
            for b in gunits[gj]["ids"]:
                i, j = ridx[a], ridx[b]
                u, v = runits[i], runits[j]
                sc = score_pair(u, v, ts)
                if "dbpedia" in (u["src"], v["src"]) and u["gen"] & v["gen"]:
                    sc = round(min(1.0, sc + 0.003), 4)  # tie-break among exploded dbpedia rows
                scored.append([i, j, sc, int(sc >= THRESH)])
    units = runits
    # second pass: weak pairs (>= WEAK) become matches when mutually best for a source pair and
    # neither side has any strong candidate from that other source
    best, strong = {}, set()
    for i, j, sc, dec in scored:
        for a, b in ((i, j), (j, i)):
            k = (a, units[b]["src"])
            if dec:
                strong.add(k)
            if sc > best.get(k, (-1, None))[0]:
                best[k] = (sc, b)
    for t in scored:
        i, j, sc, dec = t
        if dec or sc < WEAK:
            continue
        ki, kj = (i, units[j]["src"]), (j, units[i]["src"])
        if ki in strong or kj in strong:
            continue
        if best[ki] == (sc, j) and best[kj] == (sc, i):
            t[3] = 1
    return [tuple(t) for t in scored]


def expand(units, pairs, with_dec=True):
    rows = []
    for t in pairs:
        i, j, sc = t[0], t[1], t[2]
        for a in units[i]["ids"]:
            for b in units[j]["ids"]:
                rows.append((a, b, round(sc, 4)) + ((t[3],) if with_dec else ()))
    return rows


def cluster(units, scored):
    """Greedy best-first merge: accept an edge only if the merged cluster keeps at most one unit per source."""
    parent = list(range(len(units)))
    members = {i: {units[i]["src"]: i} for i in range(len(units))}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    accepted = []
    # metacritic-sales edges first (one row each per entity), then dbpedia edges, each best-first
    order = sorted(scored, key=lambda t: ("dbpedia" in (units[t[0]]["src"], units[t[1]]["src"]), -t[2]))
    for i, j, sc, dec in order:
        if not dec:
            continue
        ri, rj = find(i), find(j)
        if ri == rj:
            accepted.append((i, j, sc))  # consistent triangle edge
            continue
        if set(members[ri]) & set(members[rj]):
            continue
        parent[rj] = ri
        members[ri].update(members.pop(rj))
        accepted.append((i, j, sc))
    clusters = defaultdict(list)
    for i in range(len(units)):
        clusters[find(i)].append(i)
    return accepted, list(clusters.values())


# ------------------------------------------------------------------ fusion
PRI = {"name": ["metacritic", "sales", "dbpedia"],
       "releaseYear": ["metacritic", "sales", "dbpedia"],
       "developer": ["sales", "metacritic", "dbpedia"],
       "publisher": ["sales"],
       "criticScore": ["metacritic", "sales"],
       "userScore": ["metacritic", "sales"],
       "ESRB": ["metacritic", "sales"],
       "series": ["dbpedia"],
       "platform": ["metacritic", "sales", "dbpedia"]}


def fuse(units, clusters, nd):
    rec = {}
    for s, df in nd.items():
        for r in df.to_dict("records"):
            r["_src"] = s
            rec[r["record_id"]] = r
    fused, mem, prov = [], [], []
    for cl in clusters:
        ids_by_src = defaultdict(list)
        for ui in cl:
            ids_by_src[units[ui]["src"]].extend(units[ui]["ids"])
        all_ids = [x for s in ("metacritic", "sales", "dbpedia") for x in ids_by_src.get(s, [])]
        cid = all_ids[0]
        row = {"_id": cid}
        for a in ATTRS:
            if a == "genres":
                g, used = [], []
                for x in all_ids:
                    gl = rec[x]["genres"]
                    if gl:
                        used.append(x)
                        for v in gl:
                            if v not in g:
                                g.append(v)
                row[a] = json.dumps(g, ensure_ascii=False) if g else ""
                if g:
                    prov.append((cid, a, "|".join(used)))
                continue
            val, used = "", []
            for s in PRI[a]:
                ids = ids_by_src.get(s, [])
                vals = [rec[x][a] for x in ids if rec[x][a]]
                if not vals:
                    continue
                if s == "dbpedia" and a == "releaseYear":
                    val = min(vals)
                elif s == "dbpedia":
                    val = Counter(vals).most_common(1)[0][0]
                else:
                    val = vals[0]
                used = [x for x in ids if rec[x][a] == val]
                break
            row[a] = val
            if val:
                prov.append((cid, a, "|".join(used)))
        fused.append(row)
        for x in all_ids:
            mem.append((x, rec[x]["_src"], cid))
    return (pd.DataFrame(fused, columns=["_id"] + ATTRS),
            pd.DataFrame(mem, columns=["record_id", "source", "cluster_id"]),
            pd.DataFrame(prov, columns=["_id", "attribute", "record_ids"]))


def main():
    stage_sm()
    nd = stage_norm()
    gunits = build_units(nd)
    cand = block(gunits)
    units, ridx = record_units(nd)
    scored = score_records(gunits, cand, units, ridx)
    cands = sorted({(units[i]["ids"][0], units[j]["ids"][0]) for i, j, _, _ in scored})
    write_csv(pd.DataFrame(cands, columns=["id1", "id2"]), "blocking/candidates.csv")
    write_csv(pd.DataFrame(expand(units, scored), columns=["id1", "id2", "score", "decision"]),
              "matching/scored_pairs.csv")
    accepted, clusters = cluster(units, scored)
    write_csv(pd.DataFrame(expand(units, accepted, False), columns=["id1", "id2", "score"]), "correspondences.csv")
    fused, mem, prov = fuse(units, clusters, nd)
    write_csv(mem, "membership.csv")
    write_csv(fused, "fused.csv")
    write_csv(prov, "fusion/provenance.csv")
    print("units", len(units), "scored", len(scored), "accepted", len(accepted), "clusters", len(clusters))
    print("cluster source combos", Counter(tuple(sorted({units[u]['src'] for u in c})) for c in clusters))


if __name__ == "__main__":
    main()
