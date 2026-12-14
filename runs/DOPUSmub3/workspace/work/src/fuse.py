"""Stage 6: clusters from correspondences (+ singletons) and attribute-wise fusion by source preference."""
import collections, json, re
import pandas as pd
from common import SOURCES, SUB, CACHE, write_csv
from normalize import DATA, ATTRS

# source preference per attribute (first non-empty wins)
PREF = {
    'name': ['discogs', 'musicbrainz', 'lastfm'],
    'artist': ['discogs', 'musicbrainz', 'lastfm'],
    'release-date': ['discogs_full', 'musicbrainz', 'discogs'],
    'release-country': ['discogs', 'musicbrainz'],
    'label': ['discogs'],
    'genre': ['discogs'],
    'tracks': ['discogs', 'musicbrainz', 'lastfm'],
    'duration': ['lastfm', 'discogs', 'musicbrainz'],
}


def ntracks(r):
    return len(json.loads(r['tracks'])) if r['tracks'] else 0


def fuse_duration(bysrc):
    """lastfm durations are sums over often-partial tracklists: trust them only when the lastfm
    tracklist is as long as the others; values agreeing within 5s between two sources win."""
    nmax = max(ntracks(r) for r in bysrc.values())
    cand = []
    for s in ['lastfm', 'discogs', 'musicbrainz']:
        r = bysrc.get(s)
        if r is None or not r['duration']:
            continue
        if s == 'lastfm' and len(bysrc) > 1 and ntracks(r) < nmax:
            continue
        cand.append((s, int(r['duration']), r['record_id']))
    if not cand:
        return '', []
    for i, (s1, v1, id1) in enumerate(cand):
        agree = [id2 for s2, v2, id2 in cand[i + 1:] if abs(v1 - v2) <= 5]
        if agree:
            return str(v1), [id1] + agree
    return str(cand[0][1]), [cand[0][2]]


def main():
    N = {s: pd.read_csv(f'{SUB}/normalization/{s}.csv', dtype=str, keep_default_na=False) for s in SOURCES}
    raw_d = pd.read_csv(f'{DATA}/discogs.csv', dtype=str, keep_default_na=False)
    full_date = set(raw_d.rec_uid[raw_d.pub_dt.str.fullmatch(r'\d{4}-\d{2}-\d{2}')])
    rec = {}
    for s, d in N.items():
        for r in d.to_dict('records'):
            r['_src'] = s
            rec[r['record_id']] = r
    corr = pd.read_csv(f'{SUB}/correspondences.csv', dtype=str)
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for a, b in zip(corr.id1, corr.id2):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    groups = collections.defaultdict(list)
    for s in SOURCES:
        for r in N[s].record_id:
            groups[find(r)].append(r)
    mem, fused, prov = [], [], []
    order = {s: i for i, s in enumerate(SOURCES)}
    for k, (root, ms) in enumerate(sorted(groups.items(), key=lambda kv: min(kv[1]))):
        cid = f'e{k:06d}'
        bysrc = {}
        for m in ms:
            bysrc[rec[m]['_src']] = rec[m]
            mem.append((m, rec[m]['_src'], cid))
        row = {'_id': cid}
        for a in ATTRS:
            row[a] = ''
            if a == 'duration':
                v, ids = fuse_duration(bysrc)
                row[a] = v
                if v:
                    prov.append((cid, a, '|'.join(ids)))
                continue
            for p in PREF[a]:
                if p == 'discogs_full':
                    r = bysrc.get('discogs')
                    if r is None or r['record_id'] not in full_date:
                        continue
                else:
                    r = bysrc.get(p)
                if r is not None and r[a]:
                    row[a] = r[a]
                    prov.append((cid, a, '|'.join(x for x in ms if rec[x][a] == r[a])))
                    break
        fused.append(row)
    write_csv(pd.DataFrame(mem, columns=['record_id', 'source', 'cluster_id']), f'{SUB}/membership.csv')
    write_csv(pd.DataFrame(fused, columns=['_id'] + ATTRS), f'{SUB}/fused.csv')
    write_csv(pd.DataFrame(prov, columns=['_id', 'attribute', 'record_ids']), f'{SUB}/fusion/provenance.csv')
    print('entities', len(fused), collections.Counter(len(v) for v in groups.values()))


if __name__ == '__main__':
    main()
