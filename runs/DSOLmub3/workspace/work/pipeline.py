#!/usr/bin/env python3
"""Reproducible release-level integration using only the supplied music tables."""
import argparse
import ast
import collections
import csv
import datetime as dt
import functools
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import unicodedata
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
import ftfy
import numpy as np
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'submission'
WORK = ROOT / 'work'
SCHEMA = json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())
ATTRS = list(SCHEMA['properties'])
MAP = {
    'discogs': {'rec_uid': 'id', 'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date', 'origin_loc': 'release-country', 'duration': 'duration', 'imprint': 'label', 'category': 'genre', 'tracks_track-name': 'tracks'},
    'lastfm': {'item_code': 'id', 'album_title': 'name', 'band': 'artist', 'album_length': 'duration', 'tracks_track-name': 'tracks'},
    'musicbrainz': {'Attribute_1': 'id', 'Attribute_2': 'name', 'Attribute_3': 'artist', 'Attribute_4': 'release-date', 'Attribute_5': 'release-country', 'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
}


def write_csv(relative, fields, rows):
    path = OUT / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)
    os.replace(tmp, path)


@functools.lru_cache(maxsize=250000)
def clean(value):
    return re.sub(r'\s+', ' ', ftfy.fix_text(str(value))).strip()


@functools.lru_cache(maxsize=300000)
def key(value):
    value = unicodedata.normalize('NFKD', clean(value).casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    value = value.replace('&', ' and ').replace('ß', 'ss')
    return ' '.join(re.findall(r'[^\W_]+', value, re.UNICODE))


def title_key(value):
    return ' '.join(sorted(key(value).split()))


def base_title(value):
    value = re.sub(r'\([^)]*\)|\[[^]]*\]', '', value)
    return ' '.join(t for t in key(value).split() if t not in {'the', 'a', 'an'})


def artist_name(value, source):
    value = clean(value)
    if source == 'musicbrainz':
        value = re.sub(r'\s*\(and others\)', '', value, flags=re.I)
        value = re.sub(r'\bfeat\.\s*', '', value, flags=re.I).strip()
    if source == 'lastfm':
        value = re.sub(r'\s*\(\.$', '', value).strip()
    parts = []
    for part in value.split('|'):
        part = re.sub(r'\s*\(\d+\)', '', part).strip()
        if source == 'musicbrainz' and ', ' in part and not re.match(r'^\d{1,3},\d{3}', part):
            chunks = part.split(', ')
            if len(chunks) == 2 and chunks[1].lower() not in {'jr.', 'jr', 'sr.', 'sr', 'the creator'} and ' & ' not in chunks[1]:
                part = chunks[1] + ' ' + chunks[0]
            elif len(chunks) == 3 and chunks[-1] in {'II', 'III', 'IV'}:
                part = chunks[1] + ' ' + chunks[0] + ' ' + chunks[-1]
        part = re.sub(r'^(.*), (The|A|An)$', r'\2 \1', part, flags=re.I)
        parts.append(part)
    return ' | '.join(parts)


@functools.lru_cache(maxsize=100000)
def artist_tokens(value):
    return tuple(t for t in key(value).split() if t not in {'the', 'and'})


@functools.lru_cache(maxsize=500000)
def artist_similarity(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    aa, bb = artist_tokens(a), artist_tokens(b)
    if a.startswith('the ') and bb and bb[0] == 't' and len(bb) == len(aa) + 1:
        bb = bb[1:]
    if b.startswith('the ') and aa and aa[0] == 't' and len(aa) == len(bb) + 1:
        aa = aa[1:]
    if aa == bb:
        return 1.0
    for short, long in [(aa, bb), (bb, aa)]:
        if len(short) >= 2 and len(short) + 1 == len(long) and len(short[0]) == 1 and short[0] == long[0][0] and short[1:] == long[2:]:
            return .96
    if not aa or not bb:
        return 0.0
    if len(aa) == len(bb):
        vals = []
        for x, y in zip(aa, bb):
            if x == y:
                vals.append(1.0)
            elif x[0] == y[0] and min(len(x), len(y)) == 1:
                vals.append(.96)
            else:
                vals.append(fuzz.ratio(x, y) / 100)
        aligned = sum(vals) / len(vals)
        if min(vals) >= .95:
            return aligned
    else:
        aligned = 0
    return max(aligned, fuzz.ratio(a, b) / 100, .97 * fuzz.token_sort_ratio(a, b) / 100)


@functools.lru_cache(maxsize=500000)
def credit_similarity(a, b):
    full = artist_similarity(key(a), key(b))
    if '|' not in a and '|' not in b:
        return full
    component = max(artist_similarity(key(x), key(y)) for x in a.split('|') for y in b.split('|'))
    return max(full, .98 * component)


COUNTRY = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland',
    'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
    'US': 'United States of America', 'USA': 'United States of America',
    'United States': 'United States of America',
    'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
    'North Korea': "Korea, Democratic People's Republic of", 'Taiwan': 'Taiwan, Province of China',
    'Iran': 'Iran, Islamic Republic of', 'Venezuela': 'Venezuela, Bolivarian Republic of',
    'Bolivia': 'Bolivia, Plurinational State of', 'Tanzania': 'Tanzania, United Republic of',
    'Vietnam': 'Viet Nam', 'Moldova': 'Moldova, Republic of',
}
EUROPE = {'United Kingdom of Great Britain and Northern Ireland', 'Germany', 'France', 'Netherlands', 'Italy', 'Spain', 'Sweden', 'Poland', 'Belgium', 'Finland', 'Portugal', 'Denmark', 'Switzerland', 'Norway', 'Austria', 'Ireland', 'Greece', 'Hungary', 'Czech Republic', 'Romania', 'Bulgaria', 'Croatia', 'Slovenia', 'Slovakia', 'Lithuania', 'Latvia', 'Estonia', 'Luxembourg', 'Iceland', 'Malta'}
MARKETS = {
    'Europe': EUROPE,
    'Scandinavia': {'Sweden', 'Denmark', 'Norway', 'Finland', 'Iceland'},
    'Benelux': {'Belgium', 'Netherlands', 'Luxembourg'},
    'Australasia': {'Australia', 'New Zealand'},
}


@functools.lru_cache(maxsize=1000)
def market_members(value):
    if value in MARKETS:
        return frozenset(MARKETS[value])
    if ' & ' in value or ', ' in value and any(x in value for x in ['USA', 'UK', 'Germany, Austria']):
        parts = re.split(r'\s*&\s*|,\s*', value)
        return frozenset().union(*(market_members(COUNTRY.get(p, p)) for p in parts if p))
    return frozenset({COUNTRY.get(value, value)})


def country_similarity(a, b):
    if not a or not b:
        return 0
    if a == b:
        return 1
    aa, bb = market_members(a), market_members(b)
    if aa & bb:
        return .65 if aa <= bb or bb <= aa else .35
    return -1


GENRES = {
    'Electronic': 'Electronic / Dance', 'Hip Hop': 'Hip Hop / Rap',
    'Funk / Soul': 'R&B / Soul', 'Folk, World, & Country': 'Folk',
    'Reggae': 'Reggae / Dub', 'Stage & Screen': 'Soundtrack / Score',
    'Non-Music': 'Experimental / Avant-Garde', 'Latin': 'World Music',
    "Children's": 'Pop', 'Brass & Military': 'Classical',
}


def date_value(value):
    value = clean(value)
    if not value:
        return '', 0
    parts = value.split('-')
    precision = len(parts)
    try:
        year = int(parts[0]); month = int(parts[1]) if len(parts) >= 2 else 1
        day = int(parts[2]) if len(parts) >= 3 else 1
        if not month:
            month = 1; precision = 1
        if not day:
            day = 1; precision = min(precision, 2)
        result = dt.date(year, month, day)
        if not 1900 <= year <= 2016:
            return '', 0
        # January 1 commonly represents a year-only date in the source export.
        if month == day == 1:
            precision = 1
        elif day == 1:
            precision = min(precision, 2)
        return result.isoformat(), precision
    except (ValueError, IndexError):
        return '', 0


def normalize():
    write_csv('sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
              ((s, c, 'music_release', a, '1.0') for s, mapping in MAP.items() for c, a in mapping.items()))
    records = []
    for source, mapping in MAP.items():
        with (ROOT / f'task/input/data/{source}.csv').open(newline='') as f:
            for original in csv.DictReader(f):
                r = dict.fromkeys(ATTRS, '')
                for column, attribute in mapping.items():
                    r[attribute] = original[column] if attribute == 'tracks' else clean(original[column])
                r['source'] = source
                r['record_id'] = original[next(c for c, a in mapping.items() if a == 'id')]
                r['id'] = r['record_id']
                r['artist'] = artist_name(r['artist'], source)
                if source == 'lastfm':
                    r['name'] = re.sub(r'^(?:\[explicit\]|\*popular\*|Album:|- new -)\s*', '', r['name'], flags=re.I)
                    # The doubled-space delimiter is an observed source wrapper.
                    raw_name = ftfy.fix_text(original['album_title'])
                    if ' -  ' in raw_name:
                        r['name'] = clean(raw_name.split(' -  ', 1)[1])
                    else:
                        m = re.match(r'^(.*?)\s+-\s+(.*)$', r['name'])
                        if m and artist_similarity(key(m[1]), key(r['artist'])) >= .94:
                            r['name'] = m[2]
                if source == 'musicbrainz':
                    r['name'] = re.sub(r'\s*\((?:orig\.|album|release)\)$', '', r['name'], flags=re.I)
                r['name'] = clean(r['name'])
                r['release-date'], r['date_precision'] = date_value(r['release-date'])
                r['release-country'] = COUNTRY.get(r['release-country'], r['release-country'])
                try:
                    duration = round(float(r['duration']))
                    r['duration'] = str(duration) if 0 < duration <= 86400 else ''
                except ValueError:
                    r['duration'] = ''
                if r['genre']:
                    first = r['genre'].split('|')[0]
                    r['genre'] = GENRES.get(first, first)
                r['label'] = '|'.join(dict.fromkeys(clean(x) for x in r['label'].split('|') if clean(x)))
                try:
                    tracks = ast.literal_eval(original[next(c for c, a in mapping.items() if a == 'tracks')])
                except (SyntaxError, ValueError):
                    tracks = []
                r['track_list'] = [clean(t) for t in tracks if isinstance(t, str) and clean(t)]
                r['tracks'] = json.dumps(r['track_list'], ensure_ascii=False) if r['track_list'] else ''
                r['tk'] = key(r['name'])
                r['tb'] = base_title(r['name'])
                r['ak'] = key(r['artist'])
                r['track_keys'] = [key(t) for t in r['track_list']]
                r['track_set'] = set(r['track_keys']) - {'untitled', 'unknown', 'intro', 'outro', ''}
                r['dur'] = int(r['duration'] or 0)
                records.append(r)
    # Expand a shorthand only when the title/track context identifies one full credit.
    title_artists = collections.defaultdict(list)
    track_artists = collections.defaultdict(list)
    for r in records:
        if r['source'] != 'lastfm':
            title_artists[title_key(r['name'])].append(r)
            if len(r['track_set']) >= 2:
                track_artists[tuple(sorted(r['track_set']))].append(r)
    expanded = 0
    for r in records:
        if r['source'] != 'lastfm':
            continue
        refs = title_artists.get(title_key(r['name']), []) + track_artists.get(tuple(sorted(r['track_set'])), [])
        choices = {}
        for ref in refs:
            compatible = artist_similarity(r['ak'], ref['ak']) >= .94
            if r['artist'].endswith(' .') and len(artist_tokens(r['ak'])) >= 2:
                compatible |= ref['ak'].startswith(r['ak'] + ' ')
            if compatible:
                choices[ref['ak']] = ref['artist']
        if len(choices) == 1:
            ak, artist = next(iter(choices.items()))
            if len(artist) > len(r['artist']) and ak != r['ak']:
                r['artist'], r['ak'] = artist, ak
                expanded += 1
    print('Context-resolved Last.fm artist abbreviations', expanded, flush=True)
    for source in MAP:
        write_csv(f'normalization/{source}.csv', ['record_id'] + ATTRS,
                  ([r['record_id']] + [r[a] for a in ATTRS] for r in records if r['source'] == source))
    print('Normalized', collections.Counter(r['source'] for r in records), flush=True)
    return records


def make_candidates(records):
    from scipy.sparse import csr_matrix
    from sklearn.feature_extraction.text import TfidfVectorizer
    pairs = set()
    def add(i, j):
        if records[i]['source'] != records[j]['source']:
            pairs.add((min(i, j), max(i, j)))
    for field in ['tk', 'tb', 'ak']:
        blocks = collections.defaultdict(list)
        for i, r in enumerate(records):
            val = title_key(r[field]) if field != 'ak' else r[field]
            if val:
                blocks[val].append(i)
        for block in blocks.values():
            for i, j in itertools.combinations(block, 2):
                add(i, j)
        print('Blocking', field, len(pairs), flush=True)
    # Initial-compatible artists, including abbreviated Last.fm credits.
    blocks = collections.defaultdict(list)
    for i, r in enumerate(records):
        sig = ''.join(t[0] for t in artist_tokens(r['ak']))
        if sig:
            blocks[sig].append(i)
    for block in blocks.values():
        for i, j in itertools.combinations(block, 2):
            a, b = records[i], records[j]
            if a['source'] != b['source'] and fuzz.ratio(a['tb'], b['tb']) >= 48:
                add(i, j)
    print('Blocking initials', len(pairs), flush=True)
    # Track retrieval is independent of artist/title and tolerates bad album names.
    inverted = collections.defaultdict(list)
    for i, r in enumerate(records):
        for t in r['track_set']:
            inverted[t].append(i)
    for t, block in inverted.items():
        if len(t) >= 5 and len(block) <= 100:
            for i, j in itertools.combinations(block, 2):
                add(i, j)
    print('Blocking tracks', len(pairs), flush=True)
    # Character retrieval catches typos, omitted subtitles, and different punctuation.
    vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, dtype=np.float32)
    X = vectorizer.fit_transform(r['tk'] for r in records)
    by_source = {s: np.array([i for i, r in enumerate(records) if r['source'] == s]) for s in MAP}
    for s1, s2 in itertools.combinations(MAP, 2):
        ii, jj = by_source[s1], by_source[s2]
        for start in range(0, len(ii), 256):
            sim = (X[ii[start:start + 256]] @ X[jj].T).tocsr()
            for z in range(sim.shape[0]):
                lo, hi = sim.indptr[z:z+2]
                vals, idx = sim.data[lo:hi], sim.indices[lo:hi]
                if len(vals) > 14:
                    select = np.argpartition(vals, -14)[-14:]
                else:
                    select = range(len(vals))
                for p in select:
                    if vals[p] >= .30:
                        add(int(ii[start + z]), int(jj[idx[p]]))
        print('Blocking fuzzy', s1, s2, len(pairs), flush=True)
    pairs = sorted(pairs)
    write_csv('blocking/candidates.csv', ['id1', 'id2'],
              ((records[i]['id'], records[j]['id']) for i, j in pairs))
    return pairs


FEATURES = ['title', 'title_sort', 'title_base', 'title_partial', 'artist', 'artist_exact',
            'track_jaccard', 'track_contain', 'track_count_ratio', 'track_order', 'track_fuzzy',
            'track_intersection', 'track_n1', 'track_n2', 'duration_sim', 'duration_diff',
            'duration_ratio', 'year_diff', 'date_equal', 'date_precision', 'country', 'both_tracks',
            'both_duration', 'both_date', 'both_country', 'title_exact', 'artist_generic',
            'title_containment', 'title_token_ratio', 'version_conflict', 'country_compat', 'lastfm_pair']


def pair_features(a, b):
    sa, sb = a['track_set'], b['track_set']
    inter = len(sa & sb)
    both_tracks = bool(sa and sb)
    tj = inter / max(1, len(sa | sb))
    tc = inter / max(1, min(len(sa), len(sb))) if both_tracks else 0
    nr = min(len(sa), len(sb)) / max(1, len(sa), len(sb))
    order = sum(x == y for x, y in zip(a['track_keys'], b['track_keys'])) / max(1, len(a['track_keys']), len(b['track_keys'])) if both_tracks else 0
    tf = 0
    if both_tracks:
        # Relaxed token matching is used as supporting, never sole issue evidence.
        if tj == 1:
            tf = 1
        elif inter >= .85 * min(len(sa), len(sb)) and nr >= .85:
            tf = (tj + tc) / 2
        else:
            small, large = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
            available = sorted(large)
            total = 0
            for t in sorted(small):
                if not available:
                    break
                scores = [fuzz.ratio(t, u) / 100 for u in available]
                p = int(np.argmax(scores))
                if scores[p] >= .70:
                    total += scores[p]
                    available.pop(p)
            tf = total / max(len(sa), len(sb))
    da, db = a['dur'], b['dur']
    diff = abs(da - db) if da and db else -1
    dr = min(da, db) / max(da, db) if da and db else 0
    ds = math.exp(-diff / max(20, .03 * max(da, db))) if diff >= 0 else 0
    dates = bool(a['release-date'] and b['release-date'])
    yd = abs(int(a['release-date'][:4]) - int(b['release-date'][:4])) if dates else -1
    country = 0
    if a['release-country'] and b['release-country']:
        country = 1 if a['release-country'] == b['release-country'] else -1
    generic = int(a['ak'] in {'various', 'various artists', 'unknown artist'} or b['ak'] in {'various', 'various artists', 'unknown artist'})
    ta, tb = set(a['tk'].split()), set(b['tk'].split())
    title_containment = len(ta & tb) / max(1, min(len(ta), len(tb)))
    title_token_ratio = min(len(ta), len(tb)) / max(1, len(ta), len(tb))
    versions = {'live', 'remixes', 'remix', 'acoustic', 'instrumental', 'tour', 'deluxe', 'remastered'}
    version_conflict = int(bool((ta & versions) ^ (tb & versions)))
    return [fuzz.ratio(a['tk'], b['tk']) / 100,
            fuzz.token_sort_ratio(a['tk'], b['tk']) / 100,
            fuzz.ratio(a['tb'], b['tb']) / 100,
            fuzz.partial_ratio(a['tk'], b['tk']) / 100,
            credit_similarity(a['artist'], b['artist']), int(a['ak'] == b['ak']),
            tj, tc, nr, order, tf, inter, len(sa), len(sb), ds, diff, dr, yd,
            int(dates and a['release-date'] == b['release-date']),
            min(a['date_precision'], b['date_precision']) if dates else 0,
            country, int(both_tracks), int(bool(da and db)), int(dates),
            int(bool(a['release-country'] and b['release-country'])),
            int(a['tk'] == b['tk']), generic, title_containment, title_token_ratio,
            version_conflict, country_similarity(a['release-country'], b['release-country']),
            int('lastfm' in {a['source'], b['source']})]


def feature_matrix(records, pairs):
    cache = WORK / 'features.npz'
    ids = np.array([(i, j) for i, j in pairs], dtype=np.int32)
    payload = [[r[a] for a in ATTRS] + [r['date_precision']] for r in records]
    signature = hashlib.sha256((json.dumps(payload, ensure_ascii=False) + 'features-v3').encode()).hexdigest()
    if cache.exists():
        old = np.load(cache)
        if 'signature' in old and str(old['signature']) == signature and old['pairs'].shape == ids.shape and np.array_equal(old['pairs'], ids) and list(old['names']) == FEATURES:
            return old['X']
    X = np.zeros((len(pairs), len(FEATURES)), dtype=np.float32)
    for k, (i, j) in enumerate(pairs):
        X[k] = pair_features(records[i], records[j])
        if (k + 1) % 100000 == 0:
            print('Features', k + 1, '/', len(pairs), flush=True)
    np.savez_compressed(cache, pairs=ids, X=X, names=FEATURES, signature=signature)
    return X


def base_score(v):
    f = dict(zip(FEATURES, v))
    title = max(f['title'], .98 * f['title_sort'], .96 * f['title_base'])
    artist = f['artist']
    track = max(f['track_jaccard'], f['track_fuzzy'])
    nsmall = min(f['track_n1'], f['track_n2'])
    if f['lastfm_pair'] and nsmall >= 2 and f['track_contain'] >= .85 and f['track_count_ratio'] >= .3 and artist >= .8:
        track = max(track, .90 * f['track_contain'] + .10 * f['track_count_ratio'])
    if f['title_containment'] == 1 and f['title_token_ratio'] >= .4 and track >= .6:
        title = max(title, .94)
    elif f['title_containment'] == 1 and f['title_token_ratio'] >= .65 and artist >= .94:
        title = max(title, .94)
    if nsmall >= 4 and f['track_intersection'] >= 4 and track >= .8 and title >= .94:
        artist = max(artist, .65)
    logit = -12 + 6 * title + 6 * artist
    if f['both_tracks']:
        logit += 7 * track - 2.2
        if track < .3:
            logit -= 4
        if f['track_count_ratio'] < .35 and f['track_contain'] < .8:
            logit -= 2
    else:
        logit += 3.1 if title >= .97 and artist >= .94 else (2.0 if title >= .92 and artist >= .94 else 0)
    if f['both_duration']:
        logit += 1.7 * f['duration_sim']
        if f['duration_ratio'] < .65:
            logit -= 1.3
    if f['both_date']:
        if f['year_diff'] == 0:
            logit += 1.7
        elif f['year_diff'] <= 1:
            logit -= 1.8
        else:
            logit -= 3 + .5 * f['year_diff']
        if f['date_equal']:
            logit += 1.2
    logit += (1.4 if f['country_compat'] > 0 else 1.8) * f['country_compat']
    if f['version_conflict']:
        logit -= .8 if track >= .95 else 2.6
    if f['artist_generic']:
        logit -= 2 if nsmall < 3 else .5
    if artist < .60 and (nsmall < 3 or track < .8):
        logit = min(logit, -4)
    if title < .55 and not (track > .90 and nsmall >= 3 and artist > .8):
        logit = min(logit, -2)
    if f['both_date'] and f['year_diff'] > 2:
        logit = min(logit, -.8)
    if not f['lastfm_pair'] and f['both_tracks']:
        if f['track_count_ratio'] < .85:
            logit -= 1.0
            if f['both_duration'] and f['duration_ratio'] < .85 and (f['year_diff'] > 0 or f['country_compat'] < 0):
                logit = min(logit, -.8)
        if f['both_duration'] and f['duration_ratio'] < .65 and (f['track_jaccard'] < .95 or f['track_fuzzy'] < .97 or f['version_conflict']):
            logit = min(logit, -.8)
    return 1 / (1 + math.exp(-max(-40, min(40, logit))))


def match(records, pairs, X):
    scores = np.array([base_score(v) for v in X])
    decisions = scores >= .82
    write_csv('matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
              ((records[i]['id'], records[j]['id'], f'{scores[k]:.8f}', int(decisions[k])) for k, (i, j) in enumerate(pairs)))
    # Resolve issue-bearing sources first. Last.fm can repeat an API result.
    parent = list(range(len(records)))
    sources = [{r['source']} for r in records]
    anchor_members = [{r['source']: i} if r['source'] != 'lastfm' else {} for i, r in enumerate(records)]
    pair_index = {pair: k for k, pair in enumerate(pairs)}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    accepted = []
    def accept(k):
        i, j = pairs[k]; a, b = find(i), find(j)
        if a == b:
            accepted.append(k)
        elif not ((sources[a] & sources[b]) - {'lastfm'}):
            anchors = {**anchor_members[a], **anchor_members[b]}
            if 'discogs' in anchors and 'musicbrainz' in anchors:
                x, y = sorted([anchors['discogs'], anchors['musicbrainz']])
                anchor_k = pair_index.get((x, y))
                compatibility = scores[anchor_k] if anchor_k is not None else base_score(pair_features(records[x], records[y]))
                if compatibility < .65:
                    return
            parent[b] = a
            sources[a] |= sources[b]
            anchor_members[a] = anchors
            accepted.append(k)
    positives = list(np.flatnonzero(decisions))
    issue_edges = [k for k in positives if not X[k, FEATURES.index('lastfm_pair')]]
    for k in sorted(issue_edges, key=lambda k: (-scores[k], pairs[k])):
        accept(k)
    # A Last.fm record supported by both issue-bearing sources gets consensus credit.
    groups = collections.defaultdict(list)
    for k in positives:
        if X[k, FEATURES.index('lastfm_pair')]:
            i, j = pairs[k]
            lf, other = (i, j) if records[i]['source'] == 'lastfm' else (j, i)
            groups[(lf, find(other))].append(k)
    def group_rank(item):
        group, ks = item
        logits = sorted((math.log(max(1e-9, scores[k]) / max(1e-9, 1 - scores[k])) for k in ks), reverse=True)
        rank = logits[0] + (.6 * max(0, logits[1]) if len(logits) > 1 else 0)
        return -rank, group
    for _, ks in sorted(groups.items(), key=group_rank):
        for k in sorted(ks, key=lambda k: (-scores[k], pairs[k])):
            accept(k)
    clusters = collections.defaultdict(list)
    for i in range(len(records)):
        clusters[find(i)].append(i)
    write_csv('correspondences.csv', ['id1', 'id2', 'score'],
              ((records[pairs[k][0]]['id'], records[pairs[k][1]]['id'], f'{scores[k]:.8f}') for k in sorted(accepted)))
    print('Matches', int(decisions.sum()), 'accepted edges', len(accepted), 'clusters', len(clusters),
          'sizes', collections.Counter(map(len, clusters.values())), flush=True)
    np.savez_compressed(WORK / 'matching_state.npz', scores=scores, decisions=decisions, accepted=np.array(accepted, dtype=np.int32))
    return list(clusters.values())


def resolve_value(attribute, members):
    nonempty = [r for r in members if r[attribute]]
    if not nonempty:
        return '', []
    priority = {'discogs': 3, 'musicbrainz': 2, 'lastfm': 1}
    def votes(r, agrees):
        return len({q['source'] for q in nonempty if agrees(q, r)})
    if attribute == 'id':
        chosen = max(nonempty, key=lambda r: priority[r['source']])
    elif attribute == 'artist':
        chosen = max(nonempty, key=lambda r: (not bool(re.search(r'\b\w\.', r[attribute])), priority[r['source']], len(r[attribute])))
    elif attribute == 'release-date':
        chosen = max(nonempty, key=lambda r: (r['date_precision'], votes(r, lambda q, p: q[attribute] == p[attribute]), priority[r['source']] ))
    elif attribute == 'duration':
        chosen = max(nonempty, key=lambda r: (votes(r, lambda q, p: abs(q['dur'] - p['dur']) <= max(5, .005 * p['dur'])), priority[r['source']] ))
    elif attribute == 'tracks':
        chosen = max(nonempty, key=lambda r: (votes(r, lambda q, p: set(t.casefold() for t in q['track_list']) == set(t.casefold() for t in p['track_list'])), priority[r['source']] ))
    else:
        chosen = max(nonempty, key=lambda r: (votes(r, lambda q, p: key(q[attribute]) == key(p[attribute])), priority[r['source']] ))
    return chosen[attribute], [r['id'] for r in nonempty if r[attribute] == chosen[attribute]]


def fuse(records, clusters):
    membership, fused, provenance = [], [], []
    for cluster in sorted(clusters, key=lambda c: min(c)):
        members = [records[i] for i in cluster]
        entity = min(members, key=lambda r: ({'discogs': 0, 'musicbrainz': 1, 'lastfm': 2}[r['source']], r['id']))['id']
        cid = 'release_' + entity
        for r in members:
            membership.append([r['id'], r['source'], cid])
        values = []
        for a in ATTRS:
            value, ids = resolve_value(a, members)
            values.append(value)
            if value:
                provenance.append([cid, a, '|'.join(ids)])
        fused.append([cid] + values)
    write_csv('membership.csv', ['record_id', 'source', 'cluster_id'], membership)
    write_csv('fused.csv', ['_id'] + ATTRS, fused)
    write_csv('fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)


def write_report(records, pairs, clusters):
    state = np.load(WORK / 'matching_state.npz')
    counts = collections.Counter(r['source'] for r in records)
    possible = sum(counts[a] * counts[b] for a, b in itertools.combinations(counts, 2))
    sizes = collections.Counter(map(len, clusters))
    linked = collections.Counter()
    multi_lastfm = 0
    for cluster in clusters:
        members = [records[i] for i in cluster]
        if len({r['source'] for r in members}) > 1:
            linked.update(r['source'] for r in members)
        multi_lastfm += sum(r['source'] == 'lastfm' for r in members) > 1
    lines = ['\n## Final run measurements (source-only)\n',
             '| Source | Records | Nonempty tracklists | Positive durations | Nonempty dates | Records in multisource entities |',
             '|---|---:|---:|---:|---:|---:|']
    for source in MAP:
        rr = [r for r in records if r['source'] == source]
        lines.append(f"| {source} | {len(rr):,} | {sum(bool(r['tracks']) for r in rr):,} | {sum(bool(r['duration']) for r in rr):,} | {sum(bool(r['release-date']) for r in rr):,} | {linked[source]:,} |")
    lines.extend(['', f'- Full candidate set / scored pairs: **{len(pairs):,}** of {possible:,} possible cross-source pairs ({100 * (1 - len(pairs) / possible):.3f}% pair reduction; not a recall estimate).',
                  f"- Positive pre-clustering decisions: **{int(state['decisions'].sum()):,}**.",
                  f"- Accepted scored edges: **{len(state['accepted']):,}**.",
                  f'- Fused entities: **{len(clusters):,}**, including **{sizes[1]:,}** singletons.',
                  f'- Entities with repeated Last.fm observations: **{multi_lastfm:,}**.',
                  '- Entity sizes (members → entities): ' + ', '.join(f'{n} → {count:,}' for n, count in sorted(sizes.items())) + '.',
                  '- These counts measure pipeline behavior and coverage, not correctness against unavailable reference labels.', ''])
    report_tmp = OUT / 'report.md.tmp'
    report_tmp.write_text((WORK / 'report.md').read_text() + '\n'.join(lines))
    os.replace(report_tmp, OUT / 'report.md')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    records = normalize()
    pairs = make_candidates(records)
    X = feature_matrix(records, pairs)
    clusters = match(records, pairs, X)
    fuse(records, clusters)
    write_report(records, pairs, clusters)


if __name__ == '__main__':
    main()
