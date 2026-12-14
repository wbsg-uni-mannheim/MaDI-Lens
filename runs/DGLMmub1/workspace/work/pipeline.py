#!/usr/bin/env python3
"""Music release integration pipeline.

Stages: schema mapping -> normalization -> blocking -> matching ->
one-to-one acceptance -> clustering -> fusion.
Outputs everything under submission/.
"""
import csv, json, os, re, ast, sys, unicodedata
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IN = os.path.join(ROOT, 'task', 'input')
OUT = os.path.join(ROOT, 'submission')

TARGET_ATTRS = ['name', 'artist', 'release-date', 'release-country',
                'label', 'genre', 'tracks', 'duration']


# ---------------------------------------------------------------- helpers
def norm_text(s):
    if not s:
        return ''
    s = unicodedata.normalize('NFKD', s)
    s = s.lower()
    s = re.sub(r'[^a-z0-9\s]', ' ', s)
    return ' '.join(s.split())


def token_set(s):
    t = norm_text(s)
    return set(t.split()) if t else set()


def jaccard(a, b):
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def parse_list(s):
    if not s:
        return []
    s = s.strip()
    if not s:
        return []
    try:
        v = ast.literal_eval(s)
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
    except Exception:
        pass
    return [s]


COUNTRY_MAP = {
    'uk': 'United Kingdom of Great Britain and Northern Ireland',
    'united kingdom': 'United Kingdom of Great Britain and Northern Ireland',
    'usa': 'United States of America',
    'us': 'United States of America',
    'united states': 'United States of America',
    'united states of america': 'United States of America',
    'europe': 'Europe',
}

# discogs genre component -> taxonomy top-level "Genre Name"
GENRE_MAP = {
    'electronic': 'Electronic / Dance',
    'rock': 'Rock',
    'pop': 'Pop',
    'jazz': 'Jazz',
    'blues': 'Blues',
    'classical': 'Classical',
    'hip hop': 'Hip Hop / Rap',
    'funk / soul': 'R&B / Soul',
    'reggae': 'Reggae / Dub',
    'folk, world, & country': 'Folk',
    'folk': 'Folk',
    'world': 'World Music',
    'latin': 'World Music',
    'stage & screen': 'Soundtrack / Score',
    'brass & military': 'World Music',
    "children's": 'Pop',
    'non-music': '',
    'country': 'Country',
    'gospel': 'Gospel / Christian',
    'experimental': 'Experimental / Avant-Garde',
}

DATE_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})$')


def norm_date(s):
    s = (s or '').strip()
    m = DATE_RE.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1900 <= y <= 2016 and 1 <= mo <= 12 and 1 <= d <= 31:
            return s
        return ''
    return ''


def norm_country(s):
    s = (s or '').strip()
    if not s:
        return ''
    key = s.lower().rstrip('.')
    if key in COUNTRY_MAP:
        return COUNTRY_MAP[key]
    return s


def norm_duration(s):
    try:
        v = int(float(s))
    except Exception:
        return ''
    if v <= 0:  # zero_as_missing
        return ''
    if v > 86400:
        return ''
    return str(v)


def strip_artist_prefix(title, artist):
    """lastfm album_title often looks like 'Artist -  Title'."""
    t = title.strip()
    a = artist.strip()
    if not a or not t:
        return t
    tn, an = norm_text(t), norm_text(a)
    sep = None
    for s in [' - ', ' – ', ' — ']:
        if s in t:
            sep = s
            break
    if sep:
        head, tail = t.split(sep, 1)
        if an and an in norm_text(head):
            return tail.strip()
    return t


def invert_name(s):
    """MusicBrainz uses 'Last, First' personal-name format."""
    s = (s or '').strip()
    m = re.match(r'^([^,]+),\s*(.+)$', s)
    if m and norm_text(m.group(1)) and norm_text(m.group(2)):
        # only invert when it looks like a person (short, no band words)
        if ',' in s and len(s.split()) <= 4:
            return f'{m.group(2)} {m.group(1)}'
    return s


# ---------------------------------------------------------------- load
def load_source(name):
    with open(os.path.join(IN, 'data', name + '.csv'), encoding='utf-8') as f:
        return list(csv.DictReader(f))


def load_records():
    recs = {}
    for row in load_source('discogs'):
        r = {'id': row['rec_uid'], 'source': 'discogs'}
        r['name'] = row['title_str'].strip()
        r['artist'] = invert_name(row['performer'])
        r['release-date'] = norm_date(row['pub_dt'])
        r['release-country'] = norm_country(row['origin_loc'])
        r['label'] = row['imprint'].strip()
        cat = row['category'].strip()
        first = cat.split('|')[0].strip() if cat else ''
        r['genre'] = GENRE_MAP.get(norm_text(first), first if first else '')
        r['tracks'] = parse_list(row['tracks_track-name'])
        r['duration'] = norm_duration(row['duration'])
        recs[r['id']] = r
    for row in load_source('lastfm'):
        r = {'id': row['item_code'], 'source': 'lastfm'}
        artist = invert_name(row['band'])
        r['artist'] = artist
        r['name'] = strip_artist_prefix(row['album_title'], artist)
        r['release-date'] = ''
        r['release-country'] = ''
        r['label'] = ''
        r['genre'] = ''
        r['tracks'] = parse_list(row['tracks_track-name'])
        r['duration'] = norm_duration(row['album_length'])
        recs[r['id']] = r
    for row in load_source('musicbrainz'):
        r = {'id': row['Attribute_1'], 'source': 'musicbrainz'}
        r['name'] = row['Attribute_2'].strip()
        r['artist'] = invert_name(row['Attribute_3'])
        r['release-date'] = norm_date(row['Attribute_4'])
        r['release-country'] = norm_country(row['Attribute_5'])
        r['label'] = ''
        r['genre'] = ''
        r['tracks'] = parse_list(row['Attribute_9'])
        r['duration'] = norm_duration(row['Attribute_6'])
        recs[r['id']] = r
    return recs


# ---------------------------------------------------------------- stage 1
def write_sm_mapping():
    rows = [
        ('discogs', 'rec_uid', 'music_release', 'id', '1.0'),
        ('discogs', 'title_str', 'music_release', 'name', '1.0'),
        ('discogs', 'performer', 'music_release', 'artist', '1.0'),
        ('discogs', 'pub_dt', 'music_release', 'release-date', '1.0'),
        ('discogs', 'origin_loc', 'music_release', 'release-country', '1.0'),
        ('discogs', 'duration', 'music_release', 'duration', '1.0'),
        ('discogs', 'imprint', 'music_release', 'label', '1.0'),
        ('discogs', 'category', 'music_release', 'genre', '0.9'),
        ('discogs', 'tracks_track-name', 'music_release', 'tracks', '1.0'),
        ('lastfm', 'item_code', 'music_release', 'id', '1.0'),
        ('lastfm', 'album_title', 'music_release', 'name', '0.85'),
        ('lastfm', 'band', 'music_release', 'artist', '1.0'),
        ('lastfm', 'album_length', 'music_release', 'duration', '1.0'),
        ('lastfm', 'tracks_track-name', 'music_release', 'tracks', '1.0'),
        ('musicbrainz', 'Attribute_1', 'music_release', 'id', '1.0'),
        ('musicbrainz', 'Attribute_2', 'music_release', 'name', '1.0'),
        ('musicbrainz', 'Attribute_3', 'music_release', 'artist', '1.0'),
        ('musicbrainz', 'Attribute_4', 'music_release', 'release-date', '1.0'),
        ('musicbrainz', 'Attribute_5', 'music_release', 'release-country', '1.0'),
        ('musicbrainz', 'Attribute_6', 'music_release', 'duration', '1.0'),
        ('musicbrainz', 'Attribute_9', 'music_release', 'tracks', '1.0'),
    ]
    p = os.path.join(OUT, 'sm_mapping.csv.tmp')
    with open(p, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['source_dataset', 'source_column', 'target_dataset',
                    'target_column', 'score'])
        w.writerows(rows)
    os.rename(p, os.path.join(OUT, 'sm_mapping.csv'))


# ---------------------------------------------------------------- stage 2
def write_normalization(recs):
    os.makedirs(os.path.join(OUT, 'normalization'), exist_ok=True)
    order = {'discogs': [], 'lastfm': [], 'musicbrainz': []}
    for r in recs.values():
        order[r['source']].append(r)
    for src, rows in order.items():
        rows.sort(key=lambda r: r['id'])
        p = os.path.join(OUT, 'normalization', src + '.csv.tmp')
        with open(p, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['record_id'] + TARGET_ATTRS)
            for r in rows:
                out = [r['id']]
                for a in TARGET_ATTRS:
                    if a == 'tracks':
                        out.append(json.dumps(r['tracks'], ensure_ascii=False)
                                   if r['tracks'] else '')
                    else:
                        out.append(r[a])
                w.writerow(out)
        os.rename(p, os.path.join(OUT, 'normalization', src + '.csv'))


# ---------------------------------------------------------------- stage 3
def blocking(recs):
    """Candidate pairs: shared normalized-title key, or same artist block
    (small blocks) with title-token overlap."""
    ids = sorted(recs)
    title_groups = defaultdict(list)
    artist_groups = defaultdict(list)
    for i in ids:
        r = recs[i]
        tk = ' '.join(sorted(token_set(r['name'])))
        if tk:
            title_groups[tk].append(i)
        ak = norm_text(r['artist'])
        if ak:
            artist_groups[ak].append(i)

    cand = set()
    for g in title_groups.values():
        if len(g) > 60:
            continue
        for x in range(len(g)):
            for y in range(x + 1, len(g)):
                cand.add((g[x], g[y]))
    for g in artist_groups.values():
        if 1 < len(g) <= 40:
            for x in range(len(g)):
                for y in range(x + 1, len(g)):
                    cand.add((g[x], g[y]))

    # filter: require some title or track overlap
    keep = []
    for a, b in cand:
        ra, rb = recs[a], recs[b]
        tj = jaccard(token_set(ra['name']), token_set(rb['name']))
        tk_overlap = jaccard({norm_text(t) for t in ra['tracks']},
                             {norm_text(t) for t in rb['tracks']})
        if tj >= 0.34 or tk_overlap >= 0.3:
            keep.append((a, b))
    return sorted(keep)


# ---------------------------------------------------------------- stage 4
def score_pair(ra, rb):
    tj = jaccard(token_set(ra['name']), token_set(rb['name']))
    aj = jaccard(token_set(ra['artist']), token_set(rb['artist']))
    ta = {norm_text(t) for t in ra['tracks']}
    tb = {norm_text(t) for t in rb['tracks']}
    trj = jaccard(ta, tb)
    # duration agreement
    da, db = ra['duration'], rb['duration']
    dsc = ''
    if da and db:
        diff = abs(int(da) - int(db))
        dsc = 1.0 if diff <= 5 else (0.6 if diff <= 60 else 0.0)
    # one-sided track containment (partial tracklists)
    cover = 0.0
    if ta and tb:
        cover = max(len(ta & tb) / len(ta), len(ta & tb) / len(tb))
    score = 0.30 * tj + 0.25 * aj + 0.30 * trj + 0.10 * (dsc or 0) + 0.05 * cover
    return score, tj, aj, trj, (dsc if dsc != '' else 0.0)


def match(recs, pairs):
    scored = []
    for a, b in pairs:
        s, tj, aj, trj, dsc = score_pair(recs[a], recs[b])
        # decision rule: strong title+artist or title+tracks agreement
        dec = 0
        if (tj >= 0.8 and aj >= 0.6) or \
           (tj >= 0.6 and trj >= 0.5 and aj >= 0.4) or \
           (trj >= 0.85 and aj >= 0.5) or \
           (tj >= 0.5 and aj >= 0.8 and dsc == 1.0):
            dec = 1
        scored.append((a, b, round(s, 4), dec))
    return scored


def one_to_one(scored):
    """Greedy accept: highest score first, each record used at most once."""
    accepted = []
    used = set()
    for a, b, s, dec in sorted(scored, key=lambda x: -x[2]):
        if dec and a not in used and b not in used:
            accepted.append((a, b, s))
            used.add(a)
            used.add(b)
    return accepted


# ---------------------------------------------------------------- stage 5
def fuse_cluster(members, recs):
    """Fuse one entity from member records. Priority: musicbrainz >
    discogs > lastfm (mb is the most complete/canonical source)."""
    pri = {'musicbrainz': 0, 'discogs': 1, 'lastfm': 2}
    ms = sorted(members, key=lambda i: (pri[recs[i]['source']], i))
    out = {}
    prov = {}
    for attr in ['name', 'artist', 'release-date', 'release-country']:
        val = ''
        srcs = []
        for i in ms:
            v = recs[i][attr]
            if v:
                val = v
                srcs = [i]
                break
        out[attr] = val
        prov[attr] = srcs
    # label: collect all discogs imprints (set semantics)
    labels = []
    for i in ms:
        v = recs[i]['label']
        if v and v not in labels:
            labels.append(v)
    out['label'] = '|'.join(labels[:1]) if labels else ''
    prov['label'] = [i for i in ms if recs[i]['label']]
    # genre: discogs only
    for i in ms:
        if recs[i]['genre']:
            out['genre'] = recs[i]['genre']
            prov['genre'] = [i]
            break
    else:
        out['genre'] = ''
        prov['genre'] = []
    # tracks: union, case-insensitive dedupe, prefer mb casing
    tracks, seen = [], set()
    for i in ms:
        for t in recs[i]['tracks']:
            k = norm_text(t)
            if k and k not in seen:
                seen.add(k)
                tracks.append(t)
    out['tracks'] = tracks
    prov['tracks'] = [i for i in ms if recs[i]['tracks']]
    # duration: prefer mb, else median of others
    durs = []
    for i in ms:
        if recs[i]['duration']:
            durs.append((recs[i]['source'], int(recs[i]['duration'])))
    if durs:
        mb = [d for s, d in durs if s == 'musicbrainz']
        if mb:
            out['duration'] = str(sorted(mb)[len(mb) // 2])
            prov['duration'] = [i for i in ms if recs[i]['duration']
                                and recs[i]['source'] == 'musicbrainz']
        else:
            ds = sorted(d for _, d in durs)
            out['duration'] = str(ds[len(ds) // 2])
            prov['duration'] = [i for i in ms if recs[i]['duration']]
    else:
        out['duration'] = ''
        prov['duration'] = []
    return out, prov


def cluster_and_fuse(recs, accepted):
    parent = {i: i for i in recs}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b, s in accepted:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    clusters = defaultdict(list)
    for i in recs:
        clusters[find(i)].append(i)

    fused_rows = []
    membership = []
    prov_rows = []
    for root, members in clusters.items():
        members = sorted(members)
        # deterministic cluster id: prefer a musicbrainz member id
        mb = [m for m in members if recs[m]['source'] == 'musicbrainz']
        cid = mb[0] if mb else members[0]
        vals, prov = fuse_cluster(members, recs)
        fused_rows.append((cid, vals))
        for m in members:
            membership.append((m, recs[m]['source'], cid))
        for attr in TARGET_ATTRS:
            if prov[attr]:
                prov_rows.append((cid, attr, '|'.join(prov[attr])))
    fused_rows.sort(key=lambda x: x[0])
    membership.sort(key=lambda x: x[0])
    return fused_rows, membership, prov_rows


# ---------------------------------------------------------------- outputs
def write_csv(path, header, rows):
    p = path + '.tmp'
    with open(p, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.rename(p, path)


def main():
    os.makedirs(OUT, exist_ok=True)
    for d in ['blocking', 'matching', 'fusion']:
        os.makedirs(os.path.join(OUT, d), exist_ok=True)

    recs = load_records()
    print(f'loaded {len(recs)} records', file=sys.stderr)

    write_sm_mapping()
    write_normalization(recs)

    pairs = blocking(recs)
    print(f'candidate pairs: {len(pairs)}', file=sys.stderr)
    write_csv(os.path.join(OUT, 'blocking', 'candidates.csv'),
              ['id1', 'id2'], pairs)

    scored = match(recs, pairs)
    nmatch = sum(1 for x in scored if x[3])
    print(f'scored pairs: {len(scored)}, matches: {nmatch}', file=sys.stderr)
    write_csv(os.path.join(OUT, 'matching', 'scored_pairs.csv'),
              ['id1', 'id2', 'score', 'decision'],
              [(a, b, s, d) for a, b, s, d in scored])

    accepted = one_to_one(scored)
    print(f'accepted edges: {len(accepted)}', file=sys.stderr)
    write_csv(os.path.join(OUT, 'correspondences.csv'),
              ['id1', 'id2', 'score'], accepted)

    fused_rows, membership, prov_rows = cluster_and_fuse(recs, accepted)
    print(f'entities: {len(fused_rows)}', file=sys.stderr)
    write_csv(os.path.join(OUT, 'membership.csv'),
              ['record_id', 'source', 'cluster_id'], membership)
    header = ['_id'] + TARGET_ATTRS
    rows = []
    for cid, v in fused_rows:
        rows.append([cid] + [json.dumps(v['tracks'], ensure_ascii=False)
                             if a == 'tracks' and v['tracks'] else v[a]
                             for a in TARGET_ATTRS])
    write_csv(os.path.join(OUT, 'fused.csv'), header, rows)
    write_csv(os.path.join(OUT, 'fusion', 'provenance.csv'),
              ['_id', 'attribute', 'record_ids'], prov_rows)


if __name__ == '__main__':
    main()
