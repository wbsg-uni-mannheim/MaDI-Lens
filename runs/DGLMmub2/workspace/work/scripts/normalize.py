#!/usr/bin/env python
"""Stage 1: schema mapping + normalization into the target schema."""
import ast
import csv
import json
import os
import re
import sys

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
IN = os.path.join(WS, 'task', 'input', 'data')
SUB = os.path.join(WS, 'submission')

ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label',
         'genre', 'tracks', 'duration']

# ---------------------------------------------------------------- genre maps
GENRE_MAP = {
    'electronic': 'Electronic / Dance',
    'hip hop': 'Hip Hop / Rap',
    'hip-hop': 'Hip Hop / Rap',
    'funk / soul': 'R&B / Soul',
    'funk/soul': 'R&B / Soul',
    'r&b / soul': 'R&B / Soul',
    'reggae': 'Reggae / Dub',
    'folk, world, & country': 'Folk',
    'folk/world/&country': 'Folk',
    'stage & screen': 'Soundtrack / Score',
    'latin': 'World Music',
    'non-music': '',
    'brass & military': '',
    "children's": 'Pop',
    'pop': 'Pop',
    'rock': 'Rock',
    'jazz': 'Jazz',
    'blues': 'Blues',
    'classical': 'Classical',
}

COUNTRY_MAP = {
    'uk': 'United Kingdom of Great Britain and Northern Ireland',
    'russian federation': 'Russia',
    'korea, republic of': 'South Korea',
    'usa': 'United States of America',
    'united states': 'United States of America',
    'czech republic': 'Czechia',
}


def norm_genre(raw):
    raw = (raw or '').strip()
    if not raw:
        return ''
    parts = [p.strip() for p in re.split(r'\||,', raw) if p.strip()]
    for p in parts:
        g = GENRE_MAP.get(p.lower())
        if g is None and p.lower() in ('world music', 'world / international'):
            g = 'World Music'
        if g:
            return g
    return ''


def norm_country(raw):
    raw = (raw or '').strip()
    if not raw:
        return ''
    c = COUNTRY_MAP.get(raw.lower())
    return c if c else raw


def norm_date(raw):
    raw = (raw or '').strip()
    # the target requires a full calendar date; bare years are left empty
    if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
        y = int(raw[:4])
        if 1900 <= y <= 2016:
            return raw
    return ''


def norm_duration(raw):
    raw = (raw or '').strip()
    if not raw:
        return ''
    try:
        v = int(float(raw))
    except ValueError:
        return ''
    if v <= 0:          # 0 is treated as missing
        return ''
    if v > 86400:
        return ''
    return str(v)


def parse_tracks(raw):
    try:
        v = ast.literal_eval(raw)
    except Exception:
        return []
    if isinstance(v, str):
        v = [v]
    out = []
    for t in v:
        t = (t or '').strip()
        if t:
            out.append(t)
    return out


def clean_name(name, artist):
    """Strip a leading '<artist> - ' prefix from lastfm album titles."""
    n = re.sub(r'\s+', ' ', (name or '')).strip()
    a = (artist or '').strip().lower()
    if a:
        m = re.match(r'^%s\s*-\s*(.+)$' % re.escape(a), n, flags=re.IGNORECASE)
        if m:
            n = m.group(1).strip()
    n = re.sub(r'^[-:]\s*', '', n)
    return n


def write_csv(path, header, rows):
    tmp = path + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)


def main():
    os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)

    mapping = [
        ('discogs', 'rec_uid', 'music', 'id', 1.0),
        ('discogs', 'title_str', 'music', 'name', 1.0),
        ('discogs', 'performer', 'music', 'artist', 1.0),
        ('discogs', 'pub_dt', 'music', 'release-date', 0.9),
        ('discogs', 'origin_loc', 'music', 'release-country', 1.0),
        ('discogs', 'imprint', 'music', 'label', 1.0),
        ('discogs', 'category', 'music', 'genre', 0.9),
        ('discogs', 'tracks_track-name', 'music', 'tracks', 1.0),
        ('discogs', 'duration', 'music', 'duration', 1.0),
        ('lastfm', 'item_code', 'music', 'id', 1.0),
        ('lastfm', 'album_title', 'music', 'name', 0.8),
        ('lastfm', 'band', 'music', 'artist', 1.0),
        ('lastfm', 'album_length', 'music', 'duration', 1.0),
        ('lastfm', 'tracks_track-name', 'music', 'tracks', 1.0),
        ('musicbrainz', 'Attribute_1', 'music', 'id', 1.0),
        ('musicbrainz', 'Attribute_2', 'music', 'name', 1.0),
        ('musicbrainz', 'Attribute_3', 'music', 'artist', 1.0),
        ('musicbrainz', 'Attribute_4', 'music', 'release-date', 1.0),
        ('musicbrainz', 'Attribute_5', 'music', 'release-country', 1.0),
        ('musicbrainz', 'Attribute_9', 'music', 'tracks', 1.0),
        ('musicbrainz', 'Attribute_6', 'music', 'duration', 1.0),
    ]
    write_csv(os.path.join(SUB, 'sm_mapping.csv'),
              ['source_dataset', 'source_column', 'target_dataset',
               'target_column', 'score'], mapping)

    # ---- discogs
    rows = []
    with open(os.path.join(IN, 'discogs.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            rows.append([r['rec_uid'], (r['title_str'] or '').strip(),
                         (r['performer'] or '').strip(),
                         norm_date(r['pub_dt']), norm_country(r['origin_loc']),
                         (r['imprint'] or '').strip(), norm_genre(r['category']),
                         json.dumps(parse_tracks(r['tracks_track-name']),
                                     ensure_ascii=False),
                         norm_duration(r['duration'])])
    write_csv(os.path.join(SUB, 'normalization', 'discogs.csv'),
              ['record_id'] + ATTRS, rows)

    # ---- lastfm
    rows = []
    with open(os.path.join(IN, 'lastfm.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            artist = (r['band'] or '').strip()
            rows.append([r['item_code'],
                         clean_name(r['album_title'], artist), artist, '', '',
                         '', '', json.dumps(parse_tracks(r['tracks_track-name']),
                                            ensure_ascii=False),
                         norm_duration(r['album_length'])])
    write_csv(os.path.join(SUB, 'normalization', 'lastfm.csv'),
              ['record_id'] + ATTRS, rows)

    # ---- musicbrainz
    rows = []
    with open(os.path.join(IN, 'musicbrainz.csv'), newline='', encoding='utf-8') as f:
        for r in csv.DictReader(f):
            rows.append([r['Attribute_1'], (r['Attribute_2'] or '').strip(),
                         (r['Attribute_3'] or '').strip(),
                         norm_date(r['Attribute_4']),
                         norm_country(r['Attribute_5']), '',
                         '',
                         json.dumps(parse_tracks(r['Attribute_9']),
                                     ensure_ascii=False),
                         norm_duration(r['Attribute_6'])])
    write_csv(os.path.join(SUB, 'normalization', 'musicbrainz.csv'),
              ['record_id'] + ATTRS, rows)

    print('normalization done')


if __name__ == '__main__':
    sys.exit(main())
