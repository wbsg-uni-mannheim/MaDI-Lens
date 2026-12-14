#!/usr/bin/env python3
"""Stage 3-4: blocking + pair scoring.

Blocking: cross-source candidates from (a) shared track names, (b) shared
rare title tokens, (c) shared (artist, title-token) keys. Features are
written for pair scoring; a heuristic score is computed, then (if labels
exist) a trained model refines scores and decisions.
"""
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

WS = Path(__file__).resolve().parent.parent
SUB = WS / "submission"
NORM = SUB / "normalization"
PAIRS = [("discogs", "lastfm"), ("discogs", "musicbrainz"), ("lastfm", "musicbrainz")]


def toks(s):
    return re.findall(r"[a-z0-9]+", str(s).lower())


def title_norm(s):
    return re.sub(r"[^a-z0-9 ]", "", str(s).lower()).strip()


def track_norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


UNTITLED = re.compile(r"^\W*untitled\W*$|^\W*-\W*$", re.I)


def is_untitled(t):
    return bool(UNTITLED.match(str(t).strip()))


def jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def load():
    out = {}
    for src in ["discogs", "lastfm", "musicbrainz"]:
        df = pd.read_csv(NORM / f"{src}.csv", dtype=str).fillna("")
        yrs = pd.read_csv(WS / "work" / f"years_{src}.csv", dtype=str).fillna("")
        df = df.merge(yrs, on="record_id", how="left")
        df["track_list"] = df["tracks"].map(lambda s: json.loads(s) if s else [])
        df["tset"] = df["track_list"].map(
            lambda xs: frozenset(track_norm(x) for x in xs if not is_untitled(x)))
        df["ttoks"] = df["name"].map(lambda s: frozenset(toks(s)))
        df["atok"] = df["artist"].map(lambda s: frozenset(toks(s)))
        out[src] = df
    return out


def emb_candidates(data, k=10):
    """Nearest-neighbour candidates over source embeddings."""
    from pathlib import Path as _P
    emb_dir = WS / "work" / "emb"
    try:
        embfile = {"discogs": "discogs.npy", "lastfm": "lastfm.npy",
                   "musicbrainz": "mbrainz.npy"}
        E = {src: np.load(emb_dir / embfile[src]) for src in data}
    except FileNotFoundError:
        return {p: set() for p in PAIRS}
    # map record_id -> row index (work/<src>.csv rows align with embeddings)
    rowid = {}
    wfile = {"discogs": "discogs.csv", "lastfm": "lastfm.csv",
             "musicbrainz": "mbrainz.csv"}
    for src in data:
        wdf = pd.read_csv(WS / "work" / wfile[src], dtype=str)
        rowid[src] = dict(enumerate(wdf.iloc[:, 0]))
    out = {p: set() for p in PAIRS}
    for a, b in PAIRS:
        A = E[a] / np.linalg.norm(E[a], axis=1, keepdims=True)
        B = E[b] / np.linalg.norm(E[b], axis=1, keepdims=True)
        sims = A @ B.T
        for start in range(0, B.shape[0], 500):
            end = min(start + 500, B.shape[0])
            sims = A @ B[start:end].T
            for jj in range(sims.shape[1]):
                js = np.argpartition(-sims[:, jj], min(k, sims.shape[0] - 1))[:k]
                for i in js:
                    out[(a, b)].add((rowid[a][int(i)], rowid[b][start + jj]))
    return out


def block(data):
    """Union of candidate generators per source pair."""
    cands = {p: set() for p in PAIRS}
    idx = {src: {} for src in data}  # track name -> record ids

    # (a) track signature: >=2 shared normalized track names
    for src, df in data.items():
        for i, s in zip(df["record_id"], df["tset"]):
            for t in s:
                idx[src].setdefault(t, set()).add(i)

    def by_tracks(a_ids, b_ids, b_tset, need=2):
        c = Counter()
        for t in b_tset:
            for i in idx[a].get(t, ()):  # a set below
                c[i] += 1
        return {i for i, n in c.items() if n >= need}

    for a, b in PAIRS:
        bdf = data[b]
        for bi, bset in zip(bdf["record_id"], bdf["tset"]):
            c = Counter()
            for t in bset:
                for i in idx[a].get(t, ()):
                    c[i] += 1
            need = 2 if len(bset) >= 4 else 1
            for i, n in c.items():
                if n >= need:
                    cands[(a, b)].add((i, bi))
    return cands


def build_title_index(data):
    idx = {src: defaultdict(set) for src in data}
    for src, df in data.items():
        for rid, toks_ in zip(df["record_id"], df["ttoks"]):
            for t in toks_:
                idx[src][t].add(rid)
    return idx


def features(data, a, b, ai, bi, rowa, rowb):
    """Pairwise similarity features."""
    f = {}
    f["emb_cos"] = EMB.get((a, b), {}).get((ai, bi), np.nan)
    ta_t, tb_t = rowa["ttoks"], rowb["ttoks"]
    f["title_jac"] = jaccard(ta_t, tb_t)
    f["title_contain"] = (len(ta_t & tb_t) / min(len(ta_t), len(tb_t))
                          if ta_t and tb_t else 0.0)
    aa_t, ab_t = rowa["atok"], rowb["atok"]
    f["artist_jac"] = jaccard(aa_t, ab_t)
    f["artist_contain"] = (len(aa_t & ab_t) / min(len(aa_t), len(ab_t))
                           if aa_t and ab_t else 0.0)
    ta, tb = rowa["tset"], rowb["tset"]
    f["track_jac"] = jaccard(ta, tb)
    inter = len(ta & tb)
    smaller = min(len(ta), len(tb)) or 1
    larger = max(len(ta), len(tb)) or 1
    f["track_contain"] = inter / smaller
    f["track_contain_big"] = inter / larger
    f["n_common_tracks"] = inter
    f["n_tracks_min"] = min(len(ta), len(tb))
    da, db = rowa["duration"], rowb["duration"]
    if da and db:
        f["dur_diff"] = min(abs(int(da) - int(db)), 600)
        f["dur_match"] = 1.0 if f["dur_diff"] <= 5 else 0.0
        f["dur_rel"] = abs(int(da) - int(db)) / max(int(da), int(db))
    else:
        f["dur_diff"] = np.nan
        f["dur_match"] = np.nan
        f["dur_rel"] = np.nan
    ya, yb = rowa["year"], rowb["year"]
    if ya and yb:
        f["year_diff"] = min(abs(int(ya[:4]) - int(yb[:4])), 50)
    else:
        f["year_diff"] = np.nan
    # issue-level compatibility: same title/artist/tracks but a different
    # full release date (or different release country) = a different issue
    da, db = rowa["release-date"], rowb["release-date"]
    if da and db:
        dd = abs((pd.Timestamp(da) - pd.Timestamp(db)).days)
        f["date_diff_days"] = min(dd, 3650)
        f["date_mismatch"] = 1.0 if dd > 0 else 0.0
    else:
        f["date_diff_days"] = np.nan
        f["date_mismatch"] = np.nan
    ca, cb = rowa["release-country"], rowb["release-country"]
    if ca and cb:
        f["country_match"] = 1.0 if ca == cb else 0.0
    else:
        f["country_match"] = np.nan
    f["title_exact"] = 1.0 if title_norm(rowa["name"]) == title_norm(rowb["name"]) and rowa["name"] else 0.0
    f["artist_exact"] = 1.0 if title_norm(rowa["artist"]) == title_norm(rowb["artist"]) and rowa["artist"] else 0.0
    f["artist_initial"] = initial_compat(rowa["artist"], rowb["artist"])
    return f


def initial_compat(a, b):
    """True when one artist is an abbreviated form of the other
    (e.g. 'Camille J.' vs 'Jones, Camille' — inverted names, initials)."""
    ta, tb = toks(a), toks(b)
    if not ta or not tb:
        return np.nan
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)
    if len(short) < 2:
        return np.nan
    joined = ",".join(long_)
    ok = 0
    for t in short:
        if t in long_:
            ok += 1
        elif len(t) == 1 and any(x.startswith(t) for x in long_):
            ok += 1
        elif f", {t[0]}" in joined or joined.startswith(f"{t[0]},"):
            ok += 1
    return 1.0 if ok == len(short) else 0.0


EMB = {p: {} for p in PAIRS}


def fill_emb_cos(data, cands):
    """Cosine of source embeddings for each candidate pair (feature)."""
    embfile = {"discogs": "discogs.npy", "lastfm": "lastfm.npy",
               "musicbrainz": "mbrainz.npy"}
    E = {src: np.load(WS / "work" / "emb" / embfile[src]) for src in data}
    rowid = {}
    wfile = {"discogs": "discogs.csv", "lastfm": "lastfm.csv",
             "musicbrainz": "mbrainz.csv"}
    for src in data:
        wdf = pd.read_csv(WS / "work" / wfile[src], dtype=str)
        rowid[src] = dict(enumerate(wdf.iloc[:, 0]))
    inv = {src: {v: k for k, v in rowid[src].items()} for src in data}
    for src in data:
        E[src] = E[src] / np.clip(np.linalg.norm(E[src], axis=1, keepdims=True), 1e-9, None)
    for a, b in PAIRS:
        for ai, bi in cands[(a, b)]:
            ia, ib = inv[a].get(ai), inv[b].get(bi)
            if ia is not None and ib is not None:
                EMB[(a, b)][(ai, bi)] = float(E[a][ia] @ E[b][ib])


def heuristic_score(f):
    s = 0.0
    s += 0.25 * f["title_jac"] + 0.10 * f["title_contain"]
    s += 0.15 * f["artist_jac"] + 0.05 * f["artist_contain"]
    s += 0.25 * f["track_jac"] + 0.10 * f["track_contain"]
    if not np.isnan(f.get("dur_match", np.nan)):
        s += 0.10 * f["dur_match"]
    # no agreement on either title or artist: identical untitled-style
    # tracklists are not identity evidence on their own
    if f["title_jac"] == 0 and f["artist_jac"] == 0:
        s -= 0.25
    return s


def main():
    data = load()
    cands = block(data)
    title_idx = build_title_index(data)
    dfcount = {src: Counter() for src in data}
    for src, df in data.items():
        for s in df["ttoks"]:
            for t in s:
                dfcount[src][t] += 1
    rare = {src: {t for t, n in dfcount[src].items() if n <= 8} for src in data}
    for a, b in PAIRS:
        bdf = data[b]
        for bi, btoks in zip(bdf["record_id"], bdf["ttoks"]):
            pool = set()
            for t in btoks & rare[a]:
                pool |= title_idx[a][t]
            for i in pool:
                cands[(a, b)].add((i, bi))

    # (c) embedding nearest neighbours
    for p, s in emb_candidates(data).items():
        cands[p] |= s
    fill_emb_cos(data, cands)

    rows = []
    for (a, b), pairs in cands.items():
        adf = data[a].set_index("record_id")
        bdf = data[b].set_index("record_id")
        for ai, bi in pairs:
            ra, rb = adf.loc[ai], bdf.loc[bi]
            f = features(data, a, b, ai, bi, ra, rb)
            rows.append({
                "id1": ai, "id2": bi, "source_a": a, "source_b": b,
                **f, "score": round(heuristic_score(f), 4),
            })
    out = pd.DataFrame(rows)
    tmp = WS / "work" / "pair_features.csv.tmp"
    out.to_csv(tmp, index=False)
    tmp.rename(WS / "work" / "pair_features.csv")
    print("candidates:", len(out), out.groupby(["source_a", "source_b"]).size().to_dict())

    # scored_pairs.csv: all scored candidates with heuristic decision
    dec = (out["score"] >= 0.55).astype(int)
    outp = pd.DataFrame({
        "id1": out["id1"], "id2": out["id2"],
        "score": out["score"], "decision": dec,
    }).sort_values(["id1", "id2"])
    tmp = SUB / "matching" / "scored_pairs.csv.tmp"
    tmp.parent.mkdir(exist_ok=True)
    outp.to_csv(tmp, index=False)
    tmp.rename(SUB / "matching" / "scored_pairs.csv")

    # candidates.csv (ordered pairs, deduplicated across directions)
    seen = set()
    lines = ["id1,id2"]
    for ai, bi in zip(out["id1"], out["id2"]):
        key = frozenset((ai, bi))
        if key in seen:
            continue
        seen.add(key)
        lines.append(f"{ai},{bi}")
    tmp = SUB / "blocking" / "candidates.csv.tmp"
    tmp.parent.mkdir(exist_ok=True)
    tmp.write_text("id1,id2\n" + "\n".join(sorted(lines[1:])) + "\n")
    tmp.rename(SUB / "blocking" / "candidates.csv")
    print("unique candidate pairs:", len(seen))


if __name__ == "__main__":
    main()
