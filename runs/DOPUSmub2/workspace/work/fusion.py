"""Stage 6: clustering into entities (connected components of accepted edges) and attribute fusion."""
import json, os
from collections import Counter
import pandas as pd
from common import *
from blocking import load_norm

# source preference per attribute (first non-empty wins unless a voting rule applies)
PREF = {
    'name': ['discogs', 'musicbrainz', 'lastfm'],
    'artist': ['discogs', 'musicbrainz', 'lastfm'],
    'release-date': ['musicbrainz', 'discogs'],
    'release-country': ['discogs', 'musicbrainz'],
    'label': ['discogs'],
    'genre': ['discogs'],
    'tracks': ['discogs', 'musicbrainz', 'lastfm'],
    'duration': ['musicbrainz', 'discogs', 'lastfm'],
}


def is_placeholder_date(d):
    return d.endswith('-01-01')


def fuse_date(vals):
    """vals: list of (src, rid, value). Prefer a specific day over a YYYY-01-01 placeholder."""
    vals = [v for v in vals if v[2]]
    if not vals:
        return '', []
    order = {s: i for i, s in enumerate(PREF['release-date'])}
    vals.sort(key=lambda v: (is_placeholder_date(v[2]), order.get(v[0], 9)))
    best = vals[0][2]
    return best, [v[1] for v in vals if v[2] == best]


def fuse_duration(vals):
    vals = [(s, r, int(v)) for s, r, v in vals if v]
    if not vals:
        return '', []
    # values within 5 s of each other support each other; pick the best-supported, then by preference
    order = {s: i for i, s in enumerate(PREF['duration'])}
    best = max(vals, key=lambda v: (sum(abs(v[2] - w[2]) <= 5 for w in vals), -order[v[0]]))
    return str(best[2]), [r for s, r, v in vals if abs(v - best[2]) <= 5]


def fuse_pref(attr, vals):
    vals = [v for v in vals if v[2]]
    if not vals:
        return '', []
    order = {s: i for i, s in enumerate(PREF[attr])}
    vals = [v for v in vals if v[0] in order]
    if not vals:
        return '', []
    vals.sort(key=lambda v: order[v[0]])
    best = vals[0][2]
    if attr in ('name', 'artist', 'release-country'):
        support = [v[1] for v in vals if key(v[2]) == key(best)]
    else:
        support = [v[1] for v in vals if v[2] == best]
    return best, support


def main():
    norm = load_norm()
    rec = {}
    for s in SOURCES:
        for d in norm[s].to_dict('records'):
            rec[d['record_id']] = (s, d)
    C = pd.read_csv(os.path.join(SUB, 'correspondences.csv'), dtype=str)
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in zip(C.id1, C.id2):
        parent[find(a)] = find(b)
    groups = {}
    for rid in rec:
        groups.setdefault(find(rid), []).append(rid)
    mem, fused, prov = [], [], []
    for n, (root, rids) in enumerate(sorted(groups.items(), key=lambda kv: sorted(kv[1])[0])):
        cid = 'e%06d' % n
        rids = sorted(rids)
        for r in rids:
            mem.append((r, rec[r][0], cid))
        row = {'_id': cid}
        for a in ATTRS:
            vals = [(rec[r][0], r, rec[r][1][a]) for r in rids]
            if a == 'release-date':
                v, sup = fuse_date(vals)
            elif a == 'duration':
                v, sup = fuse_duration(vals)
            else:
                v, sup = fuse_pref(a, vals)
            row[a] = v
            if v:
                prov.append((cid, a, '|'.join(sup)))
        fused.append(row)
    write_csv(pd.DataFrame(mem, columns=['record_id', 'source', 'cluster_id']), os.path.join(SUB, 'membership.csv'))
    write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), os.path.join(SUB, 'fused.csv'))
    write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), os.path.join(SUB, 'fusion', 'provenance.csv'))
    sizes = Counter(len(v) for v in groups.values())
    print('entities', len(fused), 'cluster sizes', dict(sizes))


if __name__ == '__main__':
    main()
