"""Stage 1+2: schema mapping and per-source normalization."""
import ast, json, os, re, sys
import pandas as pd
import ftfy

WS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DATA = f'{WS}/task/input/data'
SUB = f'{WS}/submission'
CACHE = f'{WS}/work/cache'
ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']

MAPPING = {
    'discogs': {'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date', 'origin_loc': 'release-country',
                'duration': 'duration', 'imprint': 'label', 'category': 'genre', 'tracks_track-name': 'tracks'},
    'lastfm': {'album_title': 'name', 'band': 'artist', 'album_length': 'duration', 'tracks_track-name': 'tracks'},
    'musicbrainz': {'Attribute_2': 'name', 'Attribute_3': 'artist', 'Attribute_4': 'release-date',
                    'Attribute_5': 'release-country', 'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
}
ID_COL = {'discogs': 'rec_uid', 'lastfm': 'item_code', 'musicbrainz': 'Attribute_1'}

COUNTRY = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland',
    'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of",
    'Bolivia': 'Bolivia, Plurinational State of', 'Bosnia & Herzegovina': 'Bosnia and Herzegovina',
    'Venezuela': 'Venezuela, Bolivarian Republic of', 'Taiwan': 'Taiwan, Province of China', 'Iran': 'Iran, Islamic Republic of',
    'Macedonia': 'North Macedonia', 'Trinidad & Tobago': 'Trinidad and Tobago', 'Vietnam': 'Viet Nam',
    'Virgin Islands': 'Virgin Islands, U.S.', 'Reunion': 'Réunion', 'Czech Republic': 'Czech Republic',
}

GENRE = {
    'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Funk / Soul': 'R&B / Soul',
    'Folk, World, & Country': 'Folk', 'Jazz': 'Jazz', 'Hip Hop': 'Hip Hop / Rap', 'Classical': 'Classical',
    'Reggae': 'Reggae / Dub', 'Blues': 'Blues', 'Stage & Screen': 'Soundtrack / Score', 'Latin': 'World Music',
    "Children's": 'Pop', 'Brass & Military': 'Classical', 'Non-Music': 'Experimental / Avant-Garde',
}

LFM_PREFIX = re.compile(r'^(\*popular\*|\[explicit\]|- new -)\s+')


def fix(s):
    if not isinstance(s, str):
        return ''
    s = ftfy.fix_text(s, uncurl_quotes=False, fix_latin_ligatures=False, normalization='NFC')
    return re.sub(r'\s+', ' ', s).strip()


def parse_list(s):
    try:
        v = ast.literal_eval(s) if s else []
    except Exception:
        v = [s]
    return [fix(x) for x in v if isinstance(x, str) and fix(x)]


def norm_date(s):
    s = s.strip()
    if re.fullmatch(r'\d{4}', s):
        s += '-01-01'
    elif re.fullmatch(r'\d{4}-\d{2}', s):
        s += '-01'
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
        return ''
    if not ('1900-01-01' <= s <= '2016-12-31'):
        return ''
    return s


def norm_int(s):
    try:
        v = int(float(s))
    except Exception:
        return ''
    return str(v) if 1 <= v <= 86400 else ''


def norm_artist(s, src):
    s = fix(s)
    if src == 'discogs':
        s = '|'.join(re.sub(r'\*$', '', re.sub(r'\s*\(\d+\)$', '', p.strip())) for p in s.split('|'))
    if src in ('lastfm', 'discogs'):
        s = re.sub(r'\s*\((\d+|\.)\)?$', '', s) if re.search(r'\((\d+\)|\.)$', s) else s
    if src == 'musicbrainz':
        s = re.sub(r'\s*(\(and others\)|feat\.?)$', '', s).strip()
        m = re.fullmatch(r'([^,]+), (The|A|Los|Les|La|Le|Die|Das|El|Il)', s)
        if m:
            s = f'{m.group(2)} {m.group(1)}'
        else:
            m = re.fullmatch(r'([^,]+), ([^,]+)', s)
            if m and len(m.group(2).split()) <= 3 and len(m.group(1).split()) <= 3:
                s = f'{m.group(2)} {m.group(1)}'
    return s


def norm_name(s, src, artist_raw=''):
    s = fix(s)
    if src == 'lastfm':
        s = LFM_PREFIX.sub('', s)
        s = re.sub(r'^Album:\s*', '', s)
        a = fix(artist_raw)
        if a and s.startswith(a + ' - '):
            s = s[len(a) + 3:].strip()
    if src == 'musicbrainz':
        s = re.sub(r'\s*\((orig\.|album|release)\)$', '', s)
    return s


def normalize(src):
    df = pd.read_csv(f'{DATA}/{src}.csv', dtype=str, keep_default_na=False)
    inv = {v: k for k, v in MAPPING[src].items()}
    out = pd.DataFrame({'record_id': df[ID_COL[src]]})
    col = lambda a: df[inv[a]] if a in inv else pd.Series([''] * len(df))
    out['name'] = [norm_name(n, src, a) for n, a in zip(col('name'), col('artist'))]
    out['artist'] = [norm_artist(a, src) for a in col('artist')]
    out['release-date'] = [norm_date(x) for x in col('release-date')]
    out['release-country'] = [COUNTRY.get(fix(x), fix(x)) for x in col('release-country')]
    out['label'] = ['|'.join(dict.fromkeys(re.sub(r'\s*\(\d+\)$', '', fix(p)) for p in x.split('|') if fix(p))) for x in col('label')]
    out['genre'] = [GENRE.get(x.split('|')[0].strip(), '') if x else '' for x in col('genre')]
    tr = [parse_list(x) for x in col('tracks')]
    out['tracks'] = [json.dumps(t, ensure_ascii=False) if t else '' for t in tr]
    out['duration'] = [norm_int(x) for x in col('duration')]
    return out


def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path + '.tmp', index=False)
    os.replace(path + '.tmp', path)


if __name__ == '__main__':
    rows = []
    for src, m in MAPPING.items():
        for sc, tc in m.items():
            rows.append((src, sc, 'music_release', tc, 1.0))
        rows.append((src, ID_COL[src], 'music_release', 'id', 1.0))
    write_csv(pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score']),
              f'{SUB}/sm_mapping.csv')
    os.makedirs(CACHE, exist_ok=True)
    for src in MAPPING:
        n = normalize(src)
        write_csv(n, f'{SUB}/normalization/{src}.csv')
        n.to_pickle(f'{CACHE}/norm_{src}.pkl')
        print(src, len(n))
