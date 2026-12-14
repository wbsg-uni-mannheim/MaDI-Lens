"""Stage 6: fusion of final membership into target-schema rows, with per-cell provenance."""
import os, re, json
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SUB = f"{ROOT}/submission"; CACHE = f"{ROOT}/work/cache"
ATTRS = ["name", "artist", "release-date", "release-country", "label", "genre", "tracks", "duration"]
# source priority per attribute (tie-break after agreement vote)
PRIO = {
    "name": ["discogs", "musicbrainz", "lastfm"],
    "artist": ["discogs", "musicbrainz", "lastfm"],
    "tracks": ["discogs", "musicbrainz", "lastfm"],          # Last.fm lists partial tracklists
    "release-country": ["musicbrainz", "discogs"],
    "duration": ["musicbrainz", "discogs", "lastfm"],        # Last.fm duration covers only listed tracks
    "label": ["discogs"], "genre": ["discogs"],
}
tok = lambda s: " ".join(sorted(re.findall(r"\w+", s.lower())))
KEYF = {"name": tok, "artist": tok, "tracks": lambda t: json.dumps(sorted(x.lower() for x in json.loads(t)))}

def vote(cands, attr):
    """cands: list of (src, rid, value) non-empty. Value with most agreeing sources; tie -> source priority."""
    kf = KEYF.get(attr, lambda x: x)
    groups = {}
    for src, rid, v in cands:
        groups.setdefault(kf(v), []).append((src, rid, v))
    pr = PRIO[attr]
    def rank(g):
        return (-len(g), min(pr.index(s) for s, _, _ in g))
    best = min(groups.values(), key=rank)
    best.sort(key=lambda x: pr.index(x[0]))
    return best[0][2], [r for _, r, _ in best]

def main():
    N = {s: pd.read_csv(f"{CACHE}/norm_{s}.csv", dtype=str, keep_default_na=False).set_index("record_id")
         for s in ["discogs", "lastfm", "musicbrainz"]}
    m = pd.read_csv(f"{SUB}/membership.csv", dtype=str)
    rows, prov = [], []
    for cid, g in m.groupby("cluster_id", sort=True):
        recs = [(s, r, N[s].loc[r]) for s, r in zip(g.source, g.record_id)]
        out = {"_id": cid}
        for a in ATTRS:
            if a == "release-date":
                c = [(s, r, x[a], int(x["_date_prec"])) for s, r, x in recs if x[a]]
                if c:
                    order = {"musicbrainz": 0, "discogs": 1}
                    c.sort(key=lambda t: (-t[3], order.get(t[0], 2)))
                    out[a] = c[0][2]
                    prov.append((cid, a, "|".join(t[1] for t in c if t[2] == c[0][2])))
                else:
                    out[a] = ""
                continue
            c = [(s, r, x[a]) for s, r, x in recs if x[a] and s in PRIO[a]]
            if not c:
                out[a] = ""
                continue
            if a in ("duration", "release-country"):
                # agreement (duration within 5 s) first, then priority
                pr = PRIO[a]
                c.sort(key=lambda t: pr.index(t[0]))
                close = lambda u, v: abs(int(u) - int(v)) <= 5 if a == "duration" else u == v
                sup = [sum(close(v, w) for _, _, w in c) for _, _, v in c]
                i = max(range(len(c)), key=lambda k: (sup[k], -k))
                out[a] = c[i][2]
                prov.append((cid, a, "|".join(r for _, r, w in c if close(c[i][2], w))))
                continue
            v, rids = vote(c, a)
            out[a] = v
            prov.append((cid, a, "|".join(rids)))
        rows.append(out)
    f = pd.DataFrame(rows, columns=["_id"] + ATTRS)
    f.to_csv(f"{SUB}/fused.csv.tmp", index=False)
    os.replace(f"{SUB}/fused.csv.tmp", f"{SUB}/fused.csv")
    os.makedirs(f"{SUB}/fusion", exist_ok=True)
    pd.DataFrame(prov, columns=["_id", "attribute", "record_ids"]).to_csv(f"{SUB}/fusion/provenance.csv.tmp", index=False)
    os.replace(f"{SUB}/fusion/provenance.csv.tmp", f"{SUB}/fusion/provenance.csv")
    print("fused rows", len(f), {a: round((f[a] != "").mean(), 3) for a in ATTRS})

if __name__ == "__main__":
    main()
