"""Stage 1+2: schema mapping and per-source normalization into the target format."""
import json, os, re
import pandas as pd
from common import *

COUNTRY = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland',
    'US': 'United States of America', 'USA': 'United States of America',
    'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
    'North Korea': "Korea, Democratic People's Republic of",
    'Taiwan': 'Taiwan, Province of China', 'Venezuela': 'Venezuela, Bolivarian Republic of',
    'Bolivia': 'Bolivia, Plurinational State of', 'Macedonia': 'North Macedonia',
    'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Trinidad & Tobago': 'Trinidad and Tobago',
    'Reunion': 'Réunion',
}

GENRE = {
    'Rock': 'Rock', 'Electronic': 'Electronic / Dance', 'Pop': 'Pop', 'Jazz': 'Jazz',
    'Funk / Soul': 'R&B / Soul', 'Folk, World, & Country': 'Folk', 'Hip Hop': 'Hip Hop / Rap',
    'Reggae': 'Reggae / Dub', 'Classical': 'Classical', 'Blues': 'Blues',
    'Stage & Screen': 'Soundtrack / Score', 'Latin': 'World Music',
}


def norm_date(s):
    s = (s or '').strip()
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', s):
        return s
    if re.fullmatch(r'\d{4}-\d{2}', s):
        return s + '-01'
    if re.fullmatch(r'\d{4}', s):
        return s + '-01-01'
    return ''


def norm_dur(s):
    try:
        v = int(round(float(s)))
    except Exception:
        return ''
    return str(v) if 0 < v <= 86400 else ''


def norm_genre(s):
    for g in (s or '').split('|'):
        if g.strip() in GENRE:
            return GENRE[g.strip()]
    return ''


LFM_PREFIX = re.compile(r'^(\*popular\*|\[explicit\]|- new -|Album:)\s*', re.I)


def clean_lastfm_title(t):
    t = ftfy.fix_text(t or '').strip()
    while True:
        t2 = LFM_PREFIX.sub('', t)
        if t2 == t:
            break
        t = t2
    raw = ftfy.fix_text(t)
    if ' -  ' in raw:  # "Artist -  Title" (double space marks the injected prefix)
        raw = raw.split(' -  ', 1)[1]
    return fix(raw)


def uninvert(a):
    # MusicBrainz sort names: "Beatles, The" -> "The Beatles", "Swift, Taylor" -> "Taylor Swift"
    parts = a.split(', ')
    if len(parts) == 2 and '&' not in a and len(parts[1].split()) <= 3 and parts[1] and parts[0]:
        return parts[1] + ' ' + parts[0]
    return a


def normalize(src):
    raw = load_raw(src)
    cm = COLMAP[src]
    out = pd.DataFrame({'record_id': raw[[k for k, v in cm.items() if v == 'id'][0]]})
    r = {v: raw[k] for k, v in cm.items() if v != 'id'}
    for a in ATTRS:
        out[a] = ''
    if src == 'lastfm':
        out['name'] = r['name'].map(clean_lastfm_title)
        out['artist'] = r['artist'].map(fix)
    elif src == 'musicbrainz':
        out['name'] = r['name'].map(fix)
        out['artist'] = r['artist'].map(fix).map(uninvert)
    else:
        out['name'] = r['name'].map(fix)
        out['artist'] = r['artist'].map(fix)
    if 'release-date' in r:
        out['release-date'] = r['release-date'].map(norm_date)
    if 'release-country' in r:
        out['release-country'] = r['release-country'].map(lambda s: COUNTRY.get(fix(s), fix(s)))
    if 'label' in r:
        out['label'] = r['label'].map(fix)
    if 'genre' in r:
        out['genre'] = r['genre'].map(norm_genre)
    out['tracks'] = r['tracks'].map(lambda s: json.dumps(parse_list(s), ensure_ascii=False) if parse_list(s) else '')
    out['duration'] = r['duration'].map(norm_dur)
    return out


def sm_mapping():
    rows = []
    for src, cm in COLMAP.items():
        for k, v in cm.items():
            rows.append((src, k, 'music_release', v, 1.0))
    return pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'])


if __name__ == '__main__':
    write_csv(sm_mapping(), os.path.join(SUB, 'sm_mapping.csv'))
    os.makedirs(CACHE, exist_ok=True)
    for s in SOURCES:
        n = normalize(s)
        write_csv(n, os.path.join(SUB, 'normalization', s + '.csv'))
        print(s, len(n), (n != '').mean().round(3).to_dict())
