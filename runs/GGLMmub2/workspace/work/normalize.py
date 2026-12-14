import csv, re, ast, sys

DATA='task/input/data'

def parse_tracks(s):
    if not s or not s.strip(): return []
    try:
        v=ast.literal_eval(s)
        if isinstance(v,list): return [str(x).strip() for x in v if str(x).strip()]
    except Exception: pass
    return [s.strip()] if s.strip() else []

def mojibake(s):
    for _ in range(3):
        try:
            fixed = s.encode('cp1252','strict').decode('utf-8','strict')
        except Exception:
            break
        if fixed == s:
            break
        s = fixed
    return s

def clean(s):
    if s is None: return ''
    return mojibake(s.strip())

COUNTRY_MAP = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland',
    'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
    'USA': 'United States of America',
    'US': 'United States of America',
    'United States': 'United States of America',
    'U.S.A.': 'United States of America',
}

GENRE_MAP = {
    'Electronic': 'Electronic / Dance',
    'Rock': 'Rock',
    'Pop': 'Pop',
    'Jazz': 'Jazz',
    'Funk / Soul': 'R&B / Soul',
    'Folk': 'Folk',
    'Hip Hop': 'Hip Hop / Rap',
    'Reggae': 'Reggae / Dub',
    'Classical': 'Classical',
    'Blues': 'Blues',
    'Stage & Screen': 'Soundtrack / Score',
    'Latin': 'World Music',
}

def norm_genre(raw):
    g = raw.strip()
    if not g: return ''
    first = re.split(r'[|/,]', g)[0].strip()
    if first in GENRE_MAP: return GENRE_MAP[first]
    if g in GENRE_MAP: return GENRE_MAP[g]
    return ''  # leave ambiguous (Non-Music, Children's, Brass & Military) unmapped

def norm_date(s):
    d = s.strip()
    if re.match(r'^\d{4}-\d{2}-\d{2}$', d):
        y = int(d[:4])
        return d if 1900 <= y <= 2016 else ''
    return ''

def norm_dur(s):
    s = s.strip()
    if not s: return ''
    try:
        v = float(s)
    except ValueError:
        return ''
    if v <= 0: return ''
    return str(int(round(v)))

def norm_country(s):
    c = s.strip()
    if not c: return ''
    return COUNTRY_MAP.get(c, c)

TARGET = ['name','artist','release-date','release-country','label','genre','tracks','duration']

def write_norm(source, rows):
    with open(f'submission/normalization/{source}.csv.tmp','w',newline='',encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['record_id']+TARGET)
        for r in rows:
            w.writerow([r['rid'], r['name'], r['artist'], r['date'], r['country'],
                        r['label'], r['genre'], r['tracks'], r['duration']])
    import os
    os.replace(f'submission/normalization/{source}.csv.tmp', f'submission/normalization/{source}.csv')

with open(f'{DATA}/discogs.csv', newline='', encoding='utf-8') as fh:
    rows=[]
    for r in csv.DictReader(fh):
        rows.append({'rid': r['rec_uid'].strip(), 'name': clean(r['title_str']),
                     'artist': clean(r['performer']), 'date': norm_date(r['pub_dt']),
                     'country': norm_country(r['origin_loc']), 'label': clean(r['imprint']),
                     'genre': norm_genre(r['category']), 'tracks': '|'.join(parse_tracks(r['tracks_track-name'])),
                     'duration': norm_dur(r['duration'])})
write_norm('discogs', rows)

with open(f'{DATA}/lastfm.csv', newline='', encoding='utf-8') as fh:
    rows=[]
    for r in csv.DictReader(fh):
        title = clean(r['album_title']); art = clean(r['band'])
        m = re.match(r'^(.*?)\s+[-–—]\s+(.*)$', title)
        if m and art and m.group(1).strip().lower().replace('.','') == art.lower().replace('.',''):
            title = m.group(2).strip()
        rows.append({'rid': r['item_code'].strip(), 'name': title, 'artist': art,
                     'date':'', 'country':'', 'label':'', 'genre':'',
                     'tracks': '|'.join(parse_tracks(r['tracks_track-name'])),
                     'duration': norm_dur(r['album_length'])})
write_norm('lastfm', rows)

with open(f'{DATA}/musicbrainz.csv', newline='', encoding='utf-8') as fh:
    rows=[]
    for r in csv.DictReader(fh):
        rows.append({'rid': r['Attribute_1'].strip(), 'name': clean(r['Attribute_2']),
                     'artist': clean(r['Attribute_3']), 'date': norm_date(r['Attribute_4']),
                     'country': norm_country(r['Attribute_5']), 'label':'', 'genre':'',
                     'tracks': '|'.join(parse_tracks(r['Attribute_9'])),
                     'duration': norm_dur(r['Attribute_6'])})
write_norm('musicbrainz', rows)

# schema mapping
with open('submission/sm_mapping.csv.tmp','w',newline='',encoding='utf-8') as fh:
    w = csv.writer(fh)
    w.writerow(['source_dataset','source_column','target_dataset','target_column','score'])
    rows = [
        ('discogs','title_str','music_release','name',1.0),
        ('discogs','performer','music_release','artist',1.0),
        ('discogs','pub_dt','music_release','release-date',1.0),
        ('discogs','origin_loc','music_release','release-country',1.0),
        ('discogs','imprint','music_release','label',1.0),
        ('discogs','category','music_release','genre',0.9),
        ('discogs','tracks_track-name','music_release','tracks',1.0),
        ('discogs','duration','music_release','duration',1.0),
        ('lastfm','album_title','music_release','name',0.95),
        ('lastfm','band','music_release','artist',1.0),
        ('lastfm','album_length','music_release','duration',1.0),
        ('lastfm','tracks_track-name','music_release','tracks',1.0),
        ('musicbrainz','Attribute_2','music_release','name',1.0),
        ('musicbrainz','Attribute_3','music_release','artist',1.0),
        ('musicbrainz','Attribute_4','music_release','release-date',1.0),
        ('musicbrainz','Attribute_5','music_release','release-country',1.0),
        ('musicbrainz','Attribute_6','music_release','duration',1.0),
        ('musicbrainz','Attribute_9','music_release','tracks',1.0),
    ]
    w.writerows(rows)
import os
os.replace('submission/sm_mapping.csv.tmp','submission/sm_mapping.csv')
print('normalization done')
