#!/usr/bin/env python
"""Stage 3: clustering of accepted edges + value fusion."""
import csv
import json
import os
import sys

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SUB = os.path.join(WS, 'submission')

ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label',
         'genre', 'tracks', 'duration']
# per-attribute source priority (best first)
PREF = {
    'name': ['musicbrainz', 'discogs', 'lastfm'],
    'artist': ['musicbrainz', 'discogs', 'lastfm'],
    'release-date': ['musicbrainz', 'discogs', 'lastfm'],
    'release-country': ['musicbrainz', 'discogs', 'lastfm'],
    'label': ['discogs'],
    'genre': ['discogs'],
    'tracks': ['musicbrainz', 'discogs', 'lastfm'],
    'duration': ['musicbrainz', 'lastfm', 'discogs'],
}


def fix_mojibake(s):
    if 'â' in s or 'Ã' in s or 'Â' in s:
        try:
            fixed = s.encode('latin-1', 'ignore').decode('utf-8', 'ignore')
            if fixed:
                s = fixed
        except Exception:
            pass
    return s


def load(src):
    with open(os.path.join(SUB, 'normalization', src + '.csv'),
              newline='', encoding='utf-8') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r['src'] = src
        try:
            r['trlist'] = json.loads(r['tracks'])
        except Exception:
            r['trlist'] = []
    return rows


def main():
    recs = []
    for src in ('discogs', 'lastfm', 'musicbrainz'):
        recs += load(src)
    by_id = {r['record_id']: r for r in recs}

    # ---- connected components over accepted edges
    parent = {r['record_id']: r['record_id'] for r in recs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    edges = []
    with open(os.path.join(SUB, 'correspondences.csv'), newline='',
              encoding='utf-8') as f:
        for a in csv.DictReader(f):
            if a['id1'] in parent and a['id2'] in parent:
                edges.append((float(a['score']), a['id1'], a['id2']))
    edges.sort(reverse=True)

    # constraint: an entity holds at most one discogs and one musicbrainz
    # record (different issues of the same title must not be chained via
    # a shared lastfm record); lastfm duplicates of one album are allowed.
    LIMIT = {'discogs': 1, 'musicbrainz': 1, 'lastfm': None}

    members_of = {rid: [rid] for rid in parent}

    def src_counts(root):
        c = {}
        for r in members_of[root]:
            s = by_id[r]['src']
            c[s] = c.get(s, 0) + 1
        return c

    n_edges = 0
    for sc, i, j in edges:
        ri, rj = find(i), find(j)
        if ri == rj:
            continue
        ci, cj = src_counts(ri), src_counts(rj)
        ok = True
        for s in set(ci) | set(cj):
            lim = LIMIT[s]
            if lim is not None and ci.get(s, 0) + cj.get(s, 0) > lim:
                ok = False
                break
        if ok:
            parent[ri] = rj
            members_of[rj].extend(members_of.pop(ri))
            n_edges += 1

    clusters = {}
    for rid in parent:
        clusters.setdefault(find(rid), []).append(rid)

    # ---- membership
    def write_csv(path, header, rows):
        tmp = path + '.tmp'
        with open(tmp, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(header)
            w.writerows(rows)
        os.replace(tmp, path)

    members = []
    fused_rows = []
    prov_rows = []
    for ci, root in enumerate(sorted(clusters)):
        cid = 'e%05d' % (ci + 1)
        rids = sorted(clusters[root])
        for rid in rids:
            members.append([rid, by_id[rid]['src'], cid])
        mem = [by_id[r] for r in rids]

        fused = {}
        for attr in ATTRS:
            val = ''
            used = []
            for src in PREF[attr]:
                cands = [m for m in mem if m['src'] == src and m[attr]]
                if attr == 'tracks':
                    # prefer the member with the longest tracklist
                    cands.sort(key=lambda m: -len(m['trlist']))
                if cands:
                    val = cands[0][attr]
                    used = [cands[0]['record_id']]
                    break
            if attr == 'tracks':
                val = json.dumps([fix_mojibake(t) for t in json.loads(val)],
                                 ensure_ascii=False) if val else ''
            elif attr == 'duration' and val:
                val = str(int(float(val)))
            else:
                val = fix_mojibake(val)
            fused[attr] = val
            if val:
                prov_rows.append([cid, attr, '|'.join(used)])
        fused_rows.append([cid] + [fused[a] for a in ATTRS])

    write_csv(os.path.join(SUB, 'membership.csv'),
              ['record_id', 'source', 'cluster_id'], members)
    write_csv(os.path.join(SUB, 'fused.csv'), ['_id'] + ATTRS, fused_rows)
    os.makedirs(os.path.join(SUB, 'fusion'), exist_ok=True)
    write_csv(os.path.join(SUB, 'fusion', 'provenance.csv'),
              ['_id', 'attribute', 'record_ids'], prov_rows)

    sizes = {}
    for root, rids in clusters.items():
        sizes[len(rids)] = sizes.get(len(rids), 0) + 1
    print('clusters:', len(clusters), 'size dist:', dict(sorted(sizes.items())),
          'edges merged:', n_edges)


if __name__ == '__main__':
    sys.exit(main())
