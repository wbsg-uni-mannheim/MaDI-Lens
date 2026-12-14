"""Stage: normalization. Reads task sources, writes work/norm/<src>.parquet (with helper cols)
and submission/normalization/<src>.csv (target attributes only)."""
import pandas as pd, ftfy, ast, json, re, os
D = 'task/input/data/'
TGT = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']
MAP = {
    'discogs': dict(record_id='rec_uid', name='title_str', artist='performer', **{'release-date': 'pub_dt', 'release-country': 'origin_loc'},
                    duration='duration', label='imprint', genre='category', tracks='tracks_track-name'),
    'lastfm': dict(record_id='item_code', name='album_title', artist='band', duration='album_length', tracks='tracks_track-name'),
    'musicbrainz': dict(record_id='Attribute_1', name='Attribute_2', artist='Attribute_3', **{'release-date': 'Attribute_4', 'release-country': 'Attribute_5'},
                        duration='Attribute_6', tracks='Attribute_9'),
}
COUNTRY = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland', 'Russia': 'Russian Federation',
    'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of",
    'Taiwan': 'Taiwan, Province of China', 'Venezuela': 'Venezuela, Bolivarian Republic of',
    'Bolivia': 'Bolivia, Plurinational State of', 'Bosnia & Herzegovina': 'Bosnia and Herzegovina',
    'Trinidad & Tobago': 'Trinidad and Tobago', 'Macedonia': 'North Macedonia', 'Reunion': 'Réunion',
    'US': 'United States of America', 'USA': 'United States of America',
}
# Discogs top-level genres -> taxonomy 'Genre Name' (exhaustive closed set)
GENRE = {
    'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Funk / Soul': 'R&B / Soul',
    'Folk, World, & Country': 'Folk', 'Jazz': 'Jazz', 'Hip Hop': 'Hip Hop / Rap', 'Classical': 'Classical',
    'Reggae': 'Reggae / Dub', 'Blues': 'Blues', 'Stage & Screen': 'Soundtrack / Score', 'Latin': 'World Music',
}

def fx(s):
    if not isinstance(s, str): return None
    s = ftfy.fix_text(s).strip()
    return s or None

def ws(s): return re.sub(r'\s+', ' ', s).strip() if s else s

def tracks(s):
    try: L = ast.literal_eval(s)
    except Exception: return []
    return [ws(fx(t)) for t in L if fx(t)]

def date(s):
    if not s: return None
    if re.fullmatch(r'\d{4}', s): s += '-01-01'
    elif re.fullmatch(r'\d{4}-\d{2}', s): s += '-01'
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s): return None
    if not ('1900-01-01' <= s <= '2016-12-31'): return None
    return s

def artist(s, src):
    if not s: return None
    s = ws(s)
    if src == 'discogs':
        s = re.sub(r'\s*\(\d+\)', '', s); s = re.sub(r'\*(?=\s|$|,)', '', s)
    if src == 'musicbrainz':
        s = re.sub(r'\s*\(and others\)$', '', s); s = re.sub(r'\s+feat\.?$', '', s)
        parts = [p.strip() for p in s.split(',')]
        if len(parts) == 2 and parts[1]:  # sort-name form "Numan, Gary" / "CNK, The"
            s = parts[1] + ' ' + parts[0]
    return ws(s)

def name(s, a, src):
    if not s: return None
    if src == 'lastfm' and a:
        pre = re.match(r'^(.*?) -  (.*)$', s)
        if pre: s = pre.group(2)
    if src == 'musicbrainz': s = re.sub(r'\s*\((album|orig\.|release)\)$', '', s)
    return ws(s)

def dur(s):
    try: v = int(float(s))
    except Exception: return None
    return v if 1 <= v <= 86400 else None

def genre(s):
    if not s: return None
    for g in s.split('|'):
        if g.strip() in GENRE: return GENRE[g.strip()]
    return None

def main():
    os.makedirs('work/norm', exist_ok=True); os.makedirs('submission/normalization', exist_ok=True)
    cov = []
    for src, mp in MAP.items():
        raw = pd.read_csv(D + src + '.csv', dtype=str)
        o = pd.DataFrame({'record_id': raw[mp['record_id']]})
        get = lambda c: raw[mp[c]].map(fx) if c in mp else pd.Series([None] * len(raw))
        o['artist'] = [artist(a, src) for a in get('artist')]
        rawa = get('artist')
        o['name'] = [name(n, a, src) for n, a in zip(get('name'), rawa)]
        o['release-date'] = get('release-date').map(date)
        o['release-country'] = get('release-country').map(lambda c: COUNTRY.get(c, c) if c else None)
        o['label'] = get('label').map(lambda s: '|'.join(ws(x) for x in s.split('|')) if s else None)
        o['genre'] = get('genre').map(genre)
        tl = raw[mp['tracks']].map(tracks)
        o['tracks'] = tl.map(lambda L: json.dumps(L, ensure_ascii=False) if L else None)
        o['duration'] = raw[mp['duration']].map(dur).astype('Int64')
        o['raw_date'] = get('release-date')
        o['raw_genre'] = get('genre')
        o.to_pickle(f'work/norm/{src}.pkl')
        out = o[['record_id'] + TGT].copy()
        out['duration'] = out['duration'].astype(str).replace('<NA>', '')
        tmp = f'submission/normalization/{src}.csv.tmp'
        out.to_csv(tmp, index=False); os.replace(tmp, tmp[:-4])
        for c in TGT:
            if c in mp: cov.append(dict(source=src, attribute=c, raw_non_null=int(raw[mp[c]].notna().sum()), non_null=int(o[c].notna().sum())))
    g = pd.DataFrame(cov); g.to_csv('work/taxonomy_coverage.csv', index=False); print(g.to_string())

if __name__ == '__main__':
    main()
