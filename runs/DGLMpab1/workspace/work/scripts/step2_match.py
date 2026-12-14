"""Step 2: blocking, pair scoring, clustering and fusion."""
import json, os, pickle, re, sys, csv
from collections import defaultdict
from difflib import SequenceMatcher
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (SUB, CACHE, TARGET_ATTRS, write_csv, fold, strip_trailing_dot)

BUCKET_CAP = 120

# ---------------- blocking ----------------
def block_keys(rec):
    toks = sorted(set(rec["_ttoks"]))
    if not toks:
        return []
    keys = [tuple(toks)]
    if len(toks) > 3:
        # delete one token (handles a typo/extra word in one source's title)
        keys.extend(tuple(toks[:i] + toks[i+1:]) for i in range(len(toks)))
    return keys

def build_candidates(recs):
    index = defaultdict(list)
    for i, r in enumerate(recs):
        for k in block_keys(r):
            index[k].append(i)
    cand = set()
    for k, bucket in index.items():
        if len(bucket) < 2 or len(bucket) > BUCKET_CAP:
            continue
        # only cross-source pairs
        for a in range(len(bucket)):
            ia = bucket[a]
            for b in range(a + 1, len(bucket)):
                ib = bucket[b]
                if recs[ia]["source"] != recs[ib]["source"]:
                    cand.add((ia, ib) if ia < ib else (ib, ia))
    return cand

# ---------------- scoring ----------------
WORD = re.compile(r"[a-z0-9]+")

CYR = {"а":"a","б":"b","в":"v","г":"g","д":"d","е":"e","ё":"e",
       "ж":"zh","з":"z","и":"i","й":"y","к":"k","л":"l","м":"m","н":"n",
       "о":"o","п":"p","р":"r","с":"s","т":"t","у":"u","ф":"f","х":"kh",
       "ц":"ts","ч":"ch","ш":"sh","щ":"shch","ъ":"","ы":"y","ь":"","э":"e",
       "ю":"yu","я":"ya","і":"i","ї":"yi","є":"ye","ґ":"g"}

def translit(s):
    out = []
    for ch in s:
        lo = ch.lower()
        if lo in CYR:
            rep = CYR[lo]
            if ch.isupper() and rep:
                rep = rep[0].upper() + rep[1:]
            out.append(rep)
        else:
            out.append(ch)
    return "".join(out)

def name_key(n):
    toks = WORD.findall(fold(translit(n)))
    return toks

def names_compat(t1, t2):
    """order-insensitive name comparison: full tokens must match, single
    letters count as initials of an unmatched token; concatenated tokens
    handle 'lan-lan' vs 'lanlan' and any name order."""
    if not t1 or not t2:
        return 1.0 if t1 == t2 else 0.0
    if set(t1) == set(t2):
        return 1.0
    if "".join(t1) == "".join(t2):
        return 1.0
    pool = list(t2)
    matched = 0
    for t in t1:
        hit = -1
        for i, u in enumerate(pool):
            if t == u:
                hit = i; break
        if hit < 0 and len(t) == 1:
            for i, u in enumerate(pool):
                if u and u[0] == t:
                    hit = i; break
        if hit < 0 and 3 <= len(t) < 8:
            for i, u in enumerate(pool):
                if len(u) > len(t) and u.startswith(t):
                    hit = i; break   # 'min' ~ 'minwoo', truncated forename
        if hit < 0 and len(t) > 1:
            for i, u in enumerate(pool):
                if len(u) == 1 and u == t[0]:
                    hit = i; break
        if hit >= 0:
            pool.pop(hit)
            matched += 1
    return matched / max(len(t1), len(t2))

def author_sim(a1, a2):
    if not a1 or not a2:
        return None
    ks1 = [name_key(x) for x in a1]
    ks2 = [name_key(x) for x in a2]
    total, n = 0.0, max(len(ks1), len(ks2))
    for t in ks1:
        best = max((names_compat(t, u) for u in ks2), default=0.0)
        total += best
    for t in ks2:
        best = max((names_compat(t, u) for u in ks1), default=0.0)
        total += best
    return total / (2 * n)

def jaccard(s1, s2):
    if not s1 or not s2:
        return 0.0
    s1, s2 = set(s1), set(s2)
    return len(s1 & s2) / len(s1 | s2)

def title_sim(r1, r2):
    t1, t2 = r1["_ttoks"], r2["_ttoks"]
    jac = jaccard(t1, t2)
    rat = SequenceMatcher(None, r1["_fold"], r2["_fold"]).ratio()
    ts = 0.5 * jac + 0.5 * rat
    cont = len(set(t1) & set(t2)) / min(len(set(t1)), len(set(t2))) \
        if t1 and t2 else 0.0
    return ts, cont

def year_sim(y1, y2):
    if y1 is None or y2 is None:
        return 0.5
    d = abs(y1 - y2)
    return 1.0 if d == 0 else (0.5 if d == 1 else 0.0)

def score_pair(r1, r2):
    ts, cont = title_sim(r1, r2)
    aus = author_sim(r1["authors"], r2["authors"])
    ys = year_sim(r1["publication_year"], r2["publication_year"])
    if aus is None:
        aus = 0.5
    score = 0.62 * ts + 0.22 * aus + 0.16 * ys
    return score, ts, cont, aus, ys

def decide(ts, cont, aus, ys):
    if ts >= 0.97 and aus >= 0.50:
        return 1
    if ts >= 0.88 and aus >= 0.70 and ys >= 0.5:
        return 1
    if ts >= 0.84 and aus >= 0.90 and ys >= 0.5:
        return 1
    if cont >= 0.85 and aus >= 0.85 and ys == 1.0:
        return 1          # one title contains the other (subtitle dropped)
    if ts >= 0.98 and aus >= 0.85:
        return 1          # near-identical title/authors, year drift
    if ts >= 0.96 and ys == 1.0 and aus >= 0.45:
        return 1          # near-identical title, same year, authors partly agree
    if ts >= 0.99 and ys == 1.0 and aus >= 0.30:
        return 1          # identical title, same year: same publication
    if ts >= 0.82 and aus >= 0.95 and ys == 1.0:
        return 1          # same authors, same year, near-identical title
    return 0

# ---------------- clustering ----------------
def cluster(recs, pairs):
    """Greedy union-find: merge clusters only when no source is duplicated
    in the merged cluster (each library holds one record per publication)."""
    parent = list(range(len(recs)))
    members = {i: [i] for i in range(len(recs))}  # root -> record indices

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for score, ia, ib in sorted(pairs, key=lambda p: -p[0]):
        ra, rb = find(ia), find(ib)
        if ra == rb:
            continue
        src_a = {recs[i]["source"] for i in members[ra]}
        src_b = {recs[i]["source"] for i in members[rb]}
        if src_a & src_b:
            continue
        parent[ra] = rb
        members[rb].extend(members[ra])
        del members[ra]
    clusters = list(members.values())
    return clusters

# ---------------- fusion ----------------
SRC_RANK = {"crossref": 0, "open_alex": 1, "dblp": 2}

def pick(members, attr):
    """first non-empty value by source preference"""
    for m in members:
        v = m[attr]
        if v not in (None, "", []):
            return m, v
    return None, None

def pick_journal(members):
    for pref in ("open_alex", "crossref", "dblp"):
        for m in members:
            if m["source"] == pref and m["journal"]:
                return m, m["journal"]
    return None, None

def main():
    with open(os.path.join(CACHE, "records.pkl"), "rb") as f:
        recs = pickle.load(f)

    cand = build_candidates(recs)
    print("candidate pairs:", len(cand), flush=True)
    os.makedirs(os.path.join(SUB, "blocking"), exist_ok=True)
    write_csv(os.path.join(SUB, "blocking", "candidates.csv"), ["id1", "id2"],
              sorted((recs[a]["record_id"], recs[b]["record_id"])
                     for a, b in cand))

    scored = []
    for a, b in cand:
        score, ts, cont, aus, ys = score_pair(recs[a], recs[b])
        scored.append((score, a, b, ts, cont, aus, ys))
    scored.sort(key=lambda p: -p[0])
    dec = [(s, a, b, decide(ts, cont, aus, ys)) for s, a, b, ts, cont, aus, ys in scored]
    nmatch = sum(d for _, _, _, d in dec)
    print("matched pairs:", nmatch, flush=True)

    write_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
              ["id1", "id2", "score", "decision"],
              [(recs[a]["record_id"], recs[b]["record_id"],
                f"{s:.4f}", d) for s, a, b, d in dec])

    pairs = [(s, a, b) for s, a, b, d in dec if d == 1]
    clusters = cluster(recs, pairs)
    print("clusters:", len(clusters), flush=True)

    # order clusters by min record index for stable ids
    clusters.sort(key=lambda c: min(c))
    rows_f, rows_m, rows_c, rows_prov = [], [], [], []
    for ci, cl in enumerate(clusters):
        eid = f"entity-{ci:06d}"
        members = sorted((recs[i] for i in cl),
                         key=lambda m: (SRC_RANK[m["source"]], m["record_id"]))
        fused = {}
        prov = {}
        m_rec, v = pick(members, "title")
        fused["title"] = v; prov["title"] = m_rec
        m_rec, v = pick(members, "authors")
        fused["authors"] = v; prov["authors"] = m_rec
        # type: majority vote, tie by source rank
        votes = defaultdict(list)
        for m in members:
            if m["type"]:
                votes[m["type"]].append(m)
        if votes:
            best = max(votes.values(),
                       key=lambda ms: (len(ms), -min(SRC_RANK[m["source"]] for m in ms)))
            fused["type"] = best[0]["type"]
            prov["type"] = sorted(best, key=lambda m: (SRC_RANK[m["source"]],))[0]
        m_rec, v = pick(members, "publication_year")
        fused["publication_year"] = v; prov["publication_year"] = m_rec
        m_rec, v = pick_journal(members)
        fused["journal"] = v; prov["journal"] = m_rec
        for attr in ("volume", "issue", "first_page", "last_page"):
            m_rec, v = pick(members, attr)
            fused[attr] = v; prov[attr] = m_rec
        # counts: crossref reference_total often 0 = unknown; prefer positive
        for attr, others in (("referenced_works_count", ("crossref", "open_alex")),
                             ("cited_by_count", ("open_alex", "crossref"))):
            chosen = None
            for pref in others:
                for m in members:
                    if m["source"] == pref and m[attr] is not None:
                        if attr == "referenced_works_count" and m[attr] == 0 and pref == "crossref":
                            continue
                        chosen = m
                        break
                if chosen:
                    break
            fused[attr] = chosen[attr] if chosen else None
            prov[attr] = chosen

        rows_f.append([eid, fused["type"], fused["title"],                       json.dumps(fused["authors"], ensure_ascii=False)
                       if fused["authors"] else "",
                       fused["publication_year"] if fused["publication_year"] is not None else "",
                       fused["journal"], fused["volume"], fused["issue"],
                       fused["first_page"], fused["last_page"],
                       fused["referenced_works_count"] if fused["referenced_works_count"] is not None else "",
                       fused["cited_by_count"] if fused["cited_by_count"] is not None else ""])
        for m in members:
            rows_m.append([m["record_id"], m["source"], eid])
        rows_prov_here = []
        for attr, m in prov.items():
            if m is not None:
                rows_prov_here.append([eid, attr, m["record_id"]])
        rows_prov.extend(rows_prov_here)

    # accepted edges from decision list
    for s, a, b, d in dec:
        if d == 1:
            rows_c.append([recs[a]["record_id"], recs[b]["record_id"], f"{s:.4f}"])

    write_csv(os.path.join(SUB, "correspondences.csv"), ["id1", "id2", "score"],
              sorted(rows_c))
    write_csv(os.path.join(SUB, "membership.csv"),
              ["record_id", "source", "cluster_id"], rows_m)
    write_csv(os.path.join(SUB, "fused.csv"), ["_id"] + TARGET_ATTRS, rows_f)
    write_csv(os.path.join(SUB, "fusion", "provenance.csv"),
              ["_id", "attribute", "record_ids"], rows_prov)
    print("fused entities:", len(rows_f), flush=True)

if __name__ == "__main__":
    main()
