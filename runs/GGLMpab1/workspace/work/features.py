#!/usr/bin/env python
"""Compute pair features for candidate pairs -> work/pairs_features.npz."""
import csv, json, os, re, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")

def name_tokens(name):
    return [re.sub(r"[^a-z]", "", t.lower()) for t in name.split()]
    # returns raw tokens lowercased alnum

def auth_toks(authors):
    out = []
    for a in authors:
        ts = [t for t in re.findall(r"[a-zA-Z]+", a.lower()) if t]
        if ts:
            out.append(ts)
    return out

def akey(ts):
    """canonical key: sorted set of tokens; initials expanded"""
    full = set()
    for t in ts:
        if len(t) == 1:
            continue
        full.add(t)
    return full

JSTOP = {"of", "on", "in", "and", "for", "the", "a", "an", "to", "with"}

def abbrev_compatible(A, B):
    """True if one token set is an abbreviation of the other (prefix matching)."""
    for X, Y in ((A, B), (B, A)):
        if len(X) > len(Y):
            continue
        y = list(Y)
        ok = True
        for t in sorted(X):
            m = None
            for u in y:
                if (u.startswith(t) or (len(t) == 1 and u.startswith(t))) and t != u:
                    m = u
                    break
            if m is None:
                ok = False
                break
            y.remove(m)
        if ok and not [u for u in y if u not in JSTOP]:
            return True
    return False


def main():
    recs = []
    with open(os.path.join(WORK, "recs.json")) as f:
        for line in f:
            recs.append(json.loads(line))
    toksets = [set(r["toks"]) for r in recs]
    atoks = [set(akey(ts) for ts in []) for _ in []]
    author_sets = []
    for r in recs:
        s = set()
        for name in r["authors"]:
            for t in re.findall(r"[a-zA-Z]+", name.lower()):
                if len(t) > 1:
                    s.add(t)
        author_sets.append(s)
    years = [r["year"] for r in recs]
    pages = [(r["fp"] or "", r["lp"] or "") for r in recs]
    vols = [r["volume"] or "" for r in recs]
    iss = [r["issue"] or "" for r in recs]
    jrnl = [set(t for t in re.findall(r"[a-z0-9]+", r["journal"].lower())) for r in recs]
    types = [r["type"] for r in recs]
    type_c = None  # computed inline

    # load candidates
    pairs = []
    with open(os.path.join(ROOT, "submission", "blocking", "candidates.csv")) as f:
        r = csv.reader(f); next(r)
        idx = {rec["id"]: rec["i"] for rec in recs}
        for row in r:
            pairs.append((idx[row[0]], idx[row[1]]))
    print("pairs", len(pairs))
    P = np.array(pairs, dtype=np.int32)
    ia, ib = P[:, 0], P[:, 1]

    jt = np.zeros(len(pairs), dtype=np.float32)
    jac_a = np.zeros(len(pairs), dtype=np.float32)
    yr_eq = np.zeros(len(pairs), dtype=np.int8)
    yr_abs = np.zeros(len(pairs), dtype=np.int16)
    pg_eq = np.zeros(len(pairs), dtype=np.int8)
    vol_eq = np.zeros(len(pairs), dtype=np.int8)
    iss_eq = np.zeros(len(pairs), dtype=np.int8)
    jacc_j = np.zeros(len(pairs), dtype=np.float32)
    both_pages = np.zeros(len(pairs), dtype=np.int8)
    type_feat = np.full(len(pairs), -1, dtype=np.int8)
    jmatch = np.full(len(pairs), -1, dtype=np.int8)
    for k in range(len(pairs)):
        a, b = ia[k], ib[k]
        ta, tb = toksets[a], toksets[b]
        inter = len(ta & tb)
        uni = len(ta) + len(tb) - inter
        jt[k] = inter / uni if uni else 0.0
        aa, ab = author_sets[a], author_sets[b]
        intera = len(aa & ab)
        una = len(aa) + len(ab) - intera
        jac_a[k] = intera / una if una else 0.0
        ya, yb = years[a], years[b]
        if ya and yb:
            yr_abs[k] = abs(int(ya) - int(yb))
            yr_eq[k] = int(ya) == int(yb)
        pa, pb = pages[a], pages[b]
        if pa[0] and pb[0]:
            both_pages[k] = 1
            if pa[0] == pb[0]:
                pg_eq[k] = 1
                if pa[1] == pb[1]:
                    pg_eq[k] = 2
        va, vb = vols[a], vols[b]
        if va and vb and va == vb:
            vol_eq[k] = 1
        xa, xb = iss[a], iss[b]
        if xa and xb and xa == xb:
            iss_eq[k] = 1
        tc = -1
        if types[a] and types[b]:
            tc = 1 if types[a] == types[b] else 0
        type_feat[k] = tc
        # journal match: 2 = compatible (equal/abbrev), 0 = conflict, -1 = unknown
        ja_t, jb_t = jrnl[a], jrnl[b]
        if not ja_t or not jb_t:
            jmatch[k] = -1
        else:
            interj = len(ja_t & jb_t)
            unij = len(ja_t) + len(jb_t) - interj
            if unij and interj / unij >= 0.5:
                jmatch[k] = 2
            elif abbrev_compatible(ja_t, jb_t):
                jmatch[k] = 2
            else:
                jmatch[k] = 0
        ja, jb = jrnl[a], jrnl[b]
        interj = len(ja & jb)
        unij = len(ja) + len(jb) - interj
        jacc_j[k] = interj / unij if unij else 0.0
    out = os.path.join(WORK, "pairs_features.npz.tmp")
    np.savez_compressed(out + ".npz", ia=ia, ib=ib, jt=jt, jac_a=jac_a,
                        yr_eq=yr_eq, yr_abs=yr_abs, pg_eq=pg_eq,
                        vol_eq=vol_eq, iss_eq=iss_eq, jacc_j=jacc_j,
                        both_pages=both_pages, type_c=type_feat, jmatch=jmatch)
    os.rename(out + ".npz", os.path.join(WORK, "pairs_features.npz"))
    print("features saved")
    print("jt>=0.8:", int((jt >= 0.8).sum()), "jt>=0.9:", int((jt >= 0.9).sum()))

if __name__ == "__main__":
    main()
