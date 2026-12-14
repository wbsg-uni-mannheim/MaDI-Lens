#!/usr/bin/env python
"""Blocking: candidate pairs across sources via title-token signatures."""
import csv, json, os, re, sys, unicodedata
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SUB = os.path.join(ROOT, "submission")
WORK = os.path.join(ROOT, "work")

STOP = set("a an the of on in for and or to with via using based study case new novel toward towards "
           "from by as at is are be we its their our your i ii iii iv v part".split())

def fold(s):
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = s.replace("‐", "-").replace("‑", "-").replace("–", "-").replace("—", "-")
    return s.lower()

def title_tokens(s):
    s = fold(s)
    toks = re.findall(r"[a-z0-9]+", s)
    return [t for t in toks if t not in STOP and len(t) > 1]

def load_norm(src):
    rows = []
    with open(os.path.join(SUB, "normalization", src + ".csv")) as f:
        r = csv.DictReader(f)
        for row in r:
            try:
                authors = json.loads(row["authors"])
            except Exception:
                authors = []
            row["_authors"] = authors
            rows.append(row)
    return rows

def main():
    sources = ["crossref", "dblp", "open_alex"]
    recs = []
    for src in sources:
        for r in load_norm(src):
            r["_src"] = src
            r["_toks"] = set(title_tokens(r["title"]))
            recs.append(r)
    print("records", len(recs))

    cand = set()
    # 1) blocks on title tokens: for each record pick its 3 rarest tokens as keys
    df = defaultdict(int)
    for r in recs:
        for t in r["_toks"]:
            df[t] += 1
    rare = {t: i for i, t in enumerate(sorted(df, key=lambda t: (df[t], t)))}
    inv = defaultdict(list)
    for i, r in enumerate(recs):
        toks = sorted(r["_toks"], key=lambda t: rare.get(t, 10**6))
        for t in toks[:3]:
            inv[t].append(i)
    n = 0
    for t, lst in inv.items():
        if len(lst) > 200:
            continue
        for a in range(len(lst)):
            ia = lst[a]
            for b in range(a + 1, len(lst)):
                ib = lst[b]
                if recs[ia]["_src"] == recs[ib]["_src"]:
                    continue
                cand.add((ia, ib) if ia < ib else (ib, ia))
        n += 1
    print("after rare-token blocking", len(cand))

    # 2) blocks on normalized title prefix (first 40 folded alnum chars), cross-source
    inv2 = defaultdict(list)
    for i, r in enumerate(recs):
        key = re.sub(r"[^a-z0-9]", "", fold(r["title"]))[:40]
        if len(key) >= 15:
            inv2[key].append(i)
    for lst in inv2.values():
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                ia, ib = lst[a], lst[b]
                if recs[ia]["_src"] == recs[ib]["_src"]:
                    continue
                cand.add((ia, ib) if ia < ib else (ib, ia))
    print("after title-prefix blocking", len(cand))

    # 3) author+year blocking (catches title variants)
    akey = defaultdict(list)
    for i, r in enumerate(recs):
        y = r["publication_year"]
        if not y or not r["_authors"]:
            continue
        first = re.sub(r"[^a-z]", "", fold(r["_authors"][0]))
        last = re.sub(r"[^a-z]", "", fold(r["_authors"][-1]))
        for k in {first[:6] + str(y), last[:6] + str(y)}:
            akey[k].append(i)
    for lst in akey.values():
        if len(lst) > 60:
            continue
        for a in range(len(lst)):
            for b in range(a + 1, len(lst)):
                ia, ib = lst[a], lst[b]
                if recs[ia]["_src"] == recs[ib]["_src"]:
                    continue
                cand.add((ia, ib) if ia < ib else (ib, ia))
    print("after author-year blocking", len(cand))

    id_of = {i: recs[i]["record_id"] for i in range(len(recs))}
    out = os.path.join(SUB, "blocking", "candidates.csv")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id1", "id2"])
        for ia, ib in sorted(cand):
            w.writerow([id_of[ia], id_of[ib]])
    os.rename(tmp, out)
    print("candidates", len(cand))

    # also save a quick index map for later stages
    with open(os.path.join(WORK, "recs.json"), "w") as f:
        for i, r in enumerate(recs):
            f.write(json.dumps({"i": i, "id": r["record_id"], "src": r["_src"],
                                "title": r["title"], "type": r["type"],
                                "year": r["publication_year"],
                                "authors": r["_authors"], "journal": r["journal"],
                                "volume": r["volume"], "issue": r["issue"],
                                "fp": r["first_page"], "lp": r["last_page"],
                                "refs": r["referenced_works_count"],
                                "cited": r["cited_by_count"],
                                "toks": sorted(r["_toks"])}) + "\n")

if __name__ == "__main__":
    main()
