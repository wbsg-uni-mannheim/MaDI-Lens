"""Pairwise similarity features for candidate pairs."""
import os, re, json
import numpy as np, pandas as pd
from rapidfuzz import fuzz
from rapidfuzz.distance import JaroWinkler
from unidecode import unidecode

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CACHE = f"{ROOT}/work/cache"
SRCS = ["discogs", "lastfm", "musicbrainz"]
SRC_OF = lambda rid: "discogs" if rid.startswith("discogs_") else ("lastfm" if rid.startswith("lastFM_") else "musicbrainz")

def key(s):
    s = unidecode(str(s)).lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()

def load_records():
    recs = {}
    embs = {}
    for s in SRCS:
        d = pd.read_csv(f"{CACHE}/norm_{s}.csv", dtype=str, keep_default_na=False)
        e = np.load(f"{ROOT}/work/emb/{s}.npy").astype(np.float32)
        e /= np.linalg.norm(e, axis=1, keepdims=True) + 1e-9
        for i, r in enumerate(d.to_dict("records")):
            tr = json.loads(r["tracks"]) if r["tracks"] else []
            tk = [key(t) for t in tr]
            tk = [t for t in tk if t]
            recs[r["record_id"]] = dict(
                src=s, name=key(r["name"]), core=key(re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", r["name"])),
                tlist=tk, artist=key(r["artist"]), date=r["release-date"],
                prec=int(r["_date_prec"]), country=r["release-country"], label=key(r["label"]),
                dur=int(r["duration"]) if r["duration"] else None,
                tracks=set(tk), ntr=len(tr), tstr=" ".join(tk), emb=e[i])
    return recs

def artist_sim(a, b):
    if not a or not b:
        return np.nan, np.nan
    ts = fuzz.token_set_ratio(a, b) / 100
    # abbreviation-aware: 'r trent' vs 'ron trent'
    ta, tb = a.split(), b.split()
    def abbr_eq(x, y):
        if len(x) != len(y):
            return False
        return all(p == q or (len(p) == 1 and q.startswith(p)) or (len(q) == 1 and p.startswith(q)) for p, q in zip(x, y))
    ab = 1.0 if abbr_eq(ta, tb) or abbr_eq(ta, tb[::-1]) else 0.0
    return ts, ab

def featurize(pairs, recs):
    F = []
    for id1, id2 in pairs:
        a, b = recs[id1], recs[id2]
        f = {}
        f["pair_type"] = {("musicbrainz", "lastfm"): 0, ("lastfm", "musicbrainz"): 0, ("musicbrainz", "discogs"): 1,
                          ("discogs", "musicbrainz"): 1}.get((a["src"], b["src"]), 2)
        na, nb = a["name"], b["name"]
        f["name_ratio"] = fuzz.ratio(na, nb) / 100
        f["name_tsr"] = fuzz.token_set_ratio(na, nb) / 100
        f["name_tsort"] = fuzz.token_sort_ratio(na, nb) / 100
        f["name_partial"] = fuzz.partial_ratio(na, nb) / 100 if na and nb else 0
        f["name_exact"] = float(na == nb)
        f["name_jw"] = JaroWinkler.similarity(na, nb)
        f["core_ratio"] = fuzz.ratio(a["core"], b["core"]) / 100
        sa, sb = set(na.split()), set(nb.split())
        f["name_jac"] = len(sa & sb) / max(1, len(sa | sb))
        f["name_len_diff"] = abs(len(na) - len(nb))
        f["artist_tsr"], f["artist_abbr"] = artist_sim(a["artist"], b["artist"])
        f["artist_ratio"] = fuzz.ratio(a["artist"], b["artist"]) / 100
        f["artist_various"] = float("various" in a["artist"] or "various" in b["artist"])
        f["emb_cos"] = float(a["emb"] @ b["emb"])
        # tracks
        if a["tracks"] and b["tracks"]:
            inter = len(a["tracks"] & b["tracks"])
            f["tr_jac"] = inter / len(a["tracks"] | b["tracks"])
            f["tr_cov_min"] = inter / min(len(a["tracks"]), len(b["tracks"]))
            f["tr_tsr"] = fuzz.token_set_ratio(a["tstr"][:2000], b["tstr"][:2000]) / 100
            f["tr_tsort"] = fuzz.token_sort_ratio(a["tstr"][:2000], b["tstr"][:2000]) / 100
            la, lb = a["tlist"][:60], b["tlist"][:60]
            if len(la) > len(lb):
                la, lb = lb, la
            hit = sum(1 for t in la if t in b["tracks"] or t in a["tracks"] and False or
                      max((fuzz.ratio(t, u) for u in lb), default=0) >= 85)
            f["tr_fuzzy_cov"] = hit / max(1, len(la))
            f["tr_fuzzy_cov_max"] = hit / max(1, len(lb))
        else:
            f["tr_jac"] = f["tr_cov_min"] = f["tr_tsr"] = f["tr_tsort"] = np.nan
            f["tr_fuzzy_cov"] = f["tr_fuzzy_cov_max"] = np.nan
        if a["ntr"] and b["ntr"]:
            f["ntr_diff"] = abs(a["ntr"] - b["ntr"])
            f["ntr_eq"] = float(a["ntr"] == b["ntr"])
        else:
            f["ntr_diff"] = f["ntr_eq"] = np.nan
        # duration
        if a["dur"] and b["dur"]:
            d = abs(a["dur"] - b["dur"])
            f["dur_diff"] = d
            f["dur_rel"] = d / max(a["dur"], b["dur"])
        else:
            f["dur_diff"] = f["dur_rel"] = np.nan
        # date
        if a["date"] and b["date"]:
            ya, yb = int(a["date"][:4]), int(b["date"][:4])
            f["year_diff"] = abs(ya - yb)
            both_full = a["prec"] == 3 and b["prec"] == 3
            f["date_exact"] = float(a["date"] == b["date"]) if both_full else np.nan
            f["month_eq"] = float(a["date"][:7] == b["date"][:7]) if min(a["prec"], b["prec"]) >= 2 else np.nan
        else:
            f["year_diff"] = f["date_exact"] = f["month_eq"] = np.nan
        if a["country"] and b["country"]:
            f["country_eq"] = float(a["country"] == b["country"])
        else:
            f["country_eq"] = np.nan
        F.append(f)
    return pd.DataFrame(F)
