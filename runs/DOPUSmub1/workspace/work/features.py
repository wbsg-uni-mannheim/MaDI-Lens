"""Pairwise comparison features."""
import json
import re
import numpy as np
from rapidfuzz import fuzz
from unidecode import unidecode
from common import key, toks

STOP = {"the", "a", "an", "and", "of", "various"}


def title_core(s):
    s = re.sub(r"[\(\[][^\)\]]*[\)\]]", " ", s or "")
    return key(s)


def artist_sim(a, b):
    """symmetric token match allowing initials ('R.' ~ 'Ron', 'o.' ~ 'of')."""
    def tk(s):
        s = unidecode(s or "").replace("&", " and ")
        s = re.sub(r"\(\d+\)|\(and others\)", " ", s)
        return [t for t in re.findall(r"\w+\.?", s.lower()) if t not in ("and", "the")]
    ta, tb = tk(a), tk(b)
    la, lb = (a or "").lower(), (b or "").lower()
    if "the" in re.findall(r"\w+", lb):
        ta = [t for t in ta if t != "t."]
    if "the" in re.findall(r"\w+", la):
        tb = [t for t in tb if t != "t."]
    if not ta or not tb:
        return 0.0

    def cover(x, y):
        hit = full = 0
        for t in x:
            if t.endswith("."):
                p = t[:-1]
                ok = any(u.rstrip(".").startswith(p) for u in y)
            else:
                ex = any(not u.endswith(".") and (u == t or fuzz.ratio(t, u) >= 85) for u in y)
                ok = ex or any(u.endswith(".") and t.startswith(u[:-1]) for u in y)
                full += ex
            hit += ok
        return hit / len(x), full
    (ca, fa), (cb, fb) = cover(ta, tb), cover(tb, ta)
    sim = 0.5 * (ca + cb)
    has_full = any(not t.endswith(".") for t in ta) and any(not t.endswith(".") for t in tb)
    if has_full and fa == 0 and fb == 0:
        sim *= 0.3
    return sim


def track_keys(t):
    return [key(x) for x in json.loads(t)] if t else []


def track_sim(ka, kb):
    if not ka or not kb:
        return np.nan, np.nan, np.nan
    if len(ka) > len(kb):
        ka, kb = kb, ka
    sb = list(kb)
    hit = 0
    for x in ka:
        hit += any(fuzz.ratio(x, y) >= 85 or fuzz.token_set_ratio(x, y) >= 95 for y in sb)
    cnt = min(len(ka), len(kb)) / max(len(ka), len(kb))
    return hit / max(len(ka), len(kb)), cnt, hit / len(ka)


def num(x):
    return float(x) if x not in ("", None) else np.nan


def pair_features(r1, r2):
    t1, t2 = key(r1["name"]), key(r2["name"])
    c1, c2 = title_core(r1["name"]), title_core(r2["name"])
    f = {}
    f["t_ratio"] = fuzz.ratio(t1, t2) / 100
    f["t_tset"] = fuzz.token_set_ratio(t1, t2) / 100
    f["t_core"] = fuzz.ratio(c1, c2) / 100 if c1 and c2 else f["t_ratio"]
    f["t_eq"] = float(t1 == t2 or (c1 == c2 and c1 != ""))
    f["a_sim"] = artist_sim(r1["artist"], r2["artist"])
    f["a_ratio"] = fuzz.token_sort_ratio(key(unidecode(r1["artist"])), key(unidecode(r2["artist"]))) / 100
    f["tr_sim"], f["tr_cnt"], f["tr_cont"] = track_sim(r1["_tk"], r2["_tk"])
    f["tr_n1"], f["tr_n2"] = len(r1["_tk"]), len(r2["_tk"])
    d1, d2 = num(r1["duration"]), num(r2["duration"])
    f["dur_rel"] = abs(d1 - d2) / max(d1, d2) if d1 == d1 and d2 == d2 else np.nan
    y1, y2 = r1["release-date"], r2["release-date"]
    f["date_eq"] = float(y1 == y2) if y1 and y2 else np.nan
    f["year_diff"] = abs(int(y1[:4]) - int(y2[:4])) if y1 and y2 else np.nan
    k1, k2 = r1["release-country"], r2["release-country"]
    f["cty_eq"] = float(k1 == k2) if k1 and k2 else np.nan
    return f
