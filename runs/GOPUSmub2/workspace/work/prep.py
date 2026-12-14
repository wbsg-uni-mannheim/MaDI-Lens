"""Stage 1+2: schema mapping and normalization.

Writes submission/sm_mapping.csv, submission/normalization/<source>.csv and
work/clean/<source>.csv (normalized values + comparison helpers for matching).
"""
import ast, json, os, re, sys
import pandas as pd
import ftfy

W = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(W)
DATA = os.path.join(ROOT, 'task/input/data')
SUB = os.path.join(ROOT, 'submission')
ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']

MAPPING = {
    'discogs': {'rec_uid': 'id', 'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date',
                'origin_loc': 'release-country', 'duration': 'duration', 'imprint': 'label',
                'category': 'genre', 'tracks_track-name': 'tracks'},
    'lastfm': {'item_code': 'id', 'album_title': 'name', 'band': 'artist', 'album_length': 'duration',
               'tracks_track-name': 'tracks'},
    'musicbrainz': {'Attribute_1': 'id', 'Attribute_2': 'name', 'Attribute_3': 'artist',
                    'Attribute_4': 'release-date', 'Attribute_5': 'release-country',
                    'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
}

# discogs short country names -> the ISO-3166 long names musicbrainz (and the schema examples) use
COUNTRY = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland',
    'US': 'United States of America', 'USA': 'United States of America',
    'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
    'North Korea': "Korea, Democratic People's Republic of",
    'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Bolivia': 'Bolivia, Plurinational State of',
    'Venezuela': 'Venezuela, Bolivarian Republic of', 'Taiwan': 'Taiwan, Province of China',
    'Trinidad & Tobago': 'Trinidad and Tobago', 'Iran': 'Iran, Islamic Republic of',
    'Vietnam': 'Viet Nam', 'Syria': 'Syrian Arab Republic', 'Tanzania': 'Tanzania, United Republic of',
}

# discogs genres -> Genre Name of the (exhaustive) taxonomy
GENRE = {
    'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Funk / Soul': 'R&B / Soul',
    'Hip Hop': 'Hip Hop / Rap', 'Folk, World, & Country': 'Folk', 'Jazz': 'Jazz', 'Classical': 'Classical',
    'Reggae': 'Reggae / Dub', 'Blues': 'Blues', 'Stage & Screen': 'Soundtrack / Score',
    'Latin': 'World Music', 'Brass & Military': 'Classical',
    # 'Non-Music', "Children's": no faithful taxonomy class -> left missing
}


def fix(s):
    if not isinstance(s, str):
        return ''
    s = ftfy.fix_text(s)
    return re.sub(r'\s+', ' ', s).strip()


def parse_tracks(s):
    if not isinstance(s, str) or not s.strip():
        return []
    try:
        v = ast.literal_eval(s)
    except Exception:
        v = [s]
    out = []
    for t in v:
        t = fix(str(t))
        if t:
            out.append(t)
    return out


def norm_date(s):
    s = fix(s)
    if re.fullmatch(r'\d{4}', s):
        s = s + '-01-01'
    elif re.fullmatch(r'\d{4}-\d{2}', s):
        s = s + '-01'
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
        return ''
    if not ('1900-01-01' <= s <= '2016-12-31'):
        return ''
    return s


def norm_dur(s):
    try:
        v = int(float(s))
    except Exception:
        return ''
    return str(v) if 1 <= v <= 86400 else ''


def clean_lastfm_name(name, band):
    n = fix(name)
    n = re.sub(r'\*popular\*|\[explicit\]|^- new -', ' ', n, flags=re.I)
    n = re.sub(r'\s+', ' ', n).strip()
    # "Artist - Title" prefix (raw has a double space after the dash)
    m = re.match(r'^(.{1,80}?) - (.+)$', n)
    if m and re.search(r' -  ', fix_keep(name)):
        n = m.group(2).strip()
    return n


def fix_keep(s):
    return ftfy.fix_text(s) if isinstance(s, str) else ''


def clean_mb_name(n):
    n = fix(n)
    return re.sub(r'\s*\((orig\.|album|release)\)\s*$', '', n, flags=re.I).strip()


def clean_mb_artist(a):
    a = fix(a)
    a = re.sub(r'\s*\(and others\)', '', a)
    a = re.sub(r'\s+feat\.?\s*$', '', a).strip()
    the = False
    if re.search(r', The$', a):
        a = a[:-5].strip(); the = True
    parts = [p.strip() for p in a.split(',')]
    if len(parts) == 2 and parts[1] and len(parts[1].split()) <= 3:
        a = parts[1] + ' ' + parts[0]
    if the:
        a = 'The ' + a
    return a


def primary_genre(c):
    for g in fix(c).split('|'):
        if g.strip() in GENRE:
            return GENRE[g.strip()]
    return ''


def load(src):
    df = pd.read_csv(os.path.join(DATA, src + '.csv'), dtype=str, keep_default_na=False)
    m = MAPPING[src]
    out = pd.DataFrame({'record_id': df[[k for k, v in m.items() if v == 'id'][0]]})
    col = {v: k for k, v in m.items()}
    g = lambda a: df[col[a]] if a in col else pd.Series([''] * len(df))
    if src == 'lastfm':
        out['name'] = [clean_lastfm_name(n, b) for n, b in zip(df['album_title'], df['band'])]
        out['artist'] = g('artist').map(fix)
    elif src == 'musicbrainz':
        out['name'] = g('name').map(clean_mb_name)
        out['artist'] = g('artist').map(clean_mb_artist)
    else:
        out['name'] = g('name').map(fix)
        out['artist'] = g('artist').map(fix)
    out['release-date'] = g('release-date').map(norm_date)
    out['date_prec'] = g('release-date').map(lambda x: len(fix(x)))
    out['release-country'] = g('release-country').map(fix).map(lambda c: COUNTRY.get(c, c))
    out['label'] = g('label').map(fix)
    out['genre'] = g('genre').map(primary_genre)
    tr = g('tracks').map(parse_tracks)
    out['tracks'] = tr.map(lambda t: json.dumps(t, ensure_ascii=False) if t else '')
    out['duration'] = g('duration').map(norm_dur)
    return out


def main():
    os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)
    os.makedirs(os.path.join(W, 'clean'), exist_ok=True)
    rows = []
    for src, m in MAPPING.items():
        for k, v in m.items():
            rows.append((src, k, 'target', v, 1.0))
    p = os.path.join(SUB, 'sm_mapping.csv')
    pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score']).to_csv(p + '.tmp', index=False)
    os.replace(p + '.tmp', p)
    cov = []
    for src in MAPPING:
        out = load(src)
        p = os.path.join(SUB, 'normalization', src + '.csv')
        out[['record_id'] + ATTRS].to_csv(p + '.tmp', index=False)
        os.replace(p + '.tmp', p)
        out.to_csv(os.path.join(W, 'clean', src + '.csv'), index=False)
        cov.append((src, 'genre', (out.genre != '').sum()))
        print(src, len(out), {a: int((out[a] != '').sum()) for a in ATTRS})


if __name__ == '__main__':
    main()
