#!/usr/bin/env python3
"""Deterministic, source-preserving music release integration."""
import argparse
import ast
import csv
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import unicodedata
from collections import Counter, defaultdict
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
import numpy as np
from rapidfuzz import fuzz
from ftfy import fix_encoding

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work'
OUT = ROOT / 'submission'
DATA = ROOT / 'task/input/data'
SOURCES = ['discogs', 'lastfm', 'musicbrainz']
ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
MAP = {
    'discogs': dict(zip(['rec_uid', 'title_str', 'performer', 'pub_dt', 'origin_loc', 'duration', 'imprint', 'category', 'tracks_track-name'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'label', 'genre', 'tracks'])),
    'lastfm': dict(zip(['item_code', 'album_title', 'band', 'album_length', 'tracks_track-name'], ['id', 'name', 'artist', 'duration', 'tracks'])),
    'musicbrainz': dict(zip(['Attribute_1', 'Attribute_2', 'Attribute_3', 'Attribute_4', 'Attribute_5', 'Attribute_6', 'Attribute_9'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'tracks'])),
}
GENRES = {'Electronic': 'Electronic / Dance', 'Hip Hop': 'Hip Hop / Rap', 'Funk / Soul': 'R&B / Soul', 'Reggae': 'Reggae / Dub', 'Stage & Screen': 'Soundtrack / Score', 'Folk, World, & Country': 'Folk', 'Latin': 'World Music'}
COUNTRIES = {'UK': 'United Kingdom of Great Britain and Northern Ireland', 'US': 'United States of America', 'USA': 'United States of America', 'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of", 'Bolivia': 'Bolivia, Plurinational State of', 'Venezuela': 'Venezuela, Bolivarian Republic of', 'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Trinidad & Tobago': 'Trinidad and Tobago', 'Reunion': 'Réunion'}


EUROPEAN_COUNTRIES = {'United Kingdom of Great Britain and Northern Ireland', 'Germany', 'France', 'Italy', 'Spain', 'Portugal', 'Netherlands', 'Belgium', 'Luxembourg', 'Ireland', 'Austria', 'Switzerland', 'Denmark', 'Norway', 'Sweden', 'Finland', 'Iceland', 'Poland', 'Czech Republic', 'Slovakia', 'Slovenia', 'Croatia', 'Greece', 'Hungary', 'Romania', 'Bulgaria', 'Estonia', 'Latvia', 'Lithuania', 'Serbia', 'Ukraine', 'Belarus', 'Russian Federation'}
MARKETS = {'Europe': EUROPEAN_COUNTRIES, 'UK & Europe': EUROPEAN_COUNTRIES, 'UK, Europe & US': EUROPEAN_COUNTRIES | {'United States of America'}, 'UK & US': {COUNTRIES['UK'], COUNTRIES['US']}, 'UK & France': {COUNTRIES['UK'], 'France'}, 'UK & Ireland': {COUNTRIES['UK'], 'Ireland'}, 'USA & Canada': {COUNTRIES['US'], 'Canada'}, 'USA, Canada & Europe': EUROPEAN_COUNTRIES | {COUNTRIES['US'], 'Canada'}, 'USA, Canada & UK': {COUNTRIES['UK'], COUNTRIES['US'], 'Canada'}, 'Australia & New Zealand': {'Australia', 'New Zealand'}, 'Australasia': {'Australia', 'New Zealand'}, 'Benelux': {'Belgium', 'Netherlands', 'Luxembourg'}, 'France & Benelux': {'France', 'Belgium', 'Netherlands', 'Luxembourg'}, 'Scandinavia': {'Sweden', 'Norway', 'Denmark', 'Finland', 'Iceland'}, 'Germany & Switzerland': {'Germany', 'Switzerland'}, 'Germany, Austria, & Switzerland': {'Germany', 'Austria', 'Switzerland'}, 'Singapore, Malaysia & Hong Kong': {'Singapore', 'Malaysia', 'Hong Kong'}}


def country_compatible(a, b):
    if not a or not b:
        return False
    return bool(MARKETS.get(a, {a}) & MARKETS.get(b, {b}))


def write_csv(path, fields, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def save_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
    tmp.replace(path)


def clean(value):
    value = unicodedata.normalize('NFC', str(value or ''))
    # Repair only reversible, suspicious UTF-8-as-Western-encoding sequences.
    for _ in range(3):
        if not any(c in value for c in ['Ã', 'Â', 'â€', 'ðŸ']):
            break
        before = value
        for enc in ['latin1', 'cp1252']:
            try:
                candidate = value.encode(enc).decode('utf-8')
                if candidate != value:
                    value = candidate
                    break
            except (UnicodeError, LookupError):
                pass
        if value == before:
            break
    if any(c in value for c in ['Ã', 'Â', 'â', 'Ð', 'Ñ', 'ã']):
        fixed = fix_encoding(value, replace_lossy_sequences=False)
        if not any(c in fixed for c in ['Ã', 'Â', 'â€', 'Ð', 'Ñ', 'ð', 'ã‚', 'ãƒ', '�']):
            value = fixed
    return re.sub(r'\s+', ' ', value).strip()


def key(value):
    value = unicodedata.normalize('NFKD', clean(value).casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    value = value.replace('&', ' and ').replace('’', "'").replace('ß', 'ss')
    return ' '.join(re.findall(r'[^\W_]+', value, re.UNICODE))


def artist_clean(value, source):
    value = clean(value)
    value = re.sub(r'\s+feat\.?\s*$', '', value, flags=re.I)
    if source == 'musicbrainz':
        value = re.sub(r'\s*\(and others\)', '', value, flags=re.I)
        if re.search(r'(?<!\d),|,(?!\d)', value):
            # MusicBrainz sort names include given-name/surname band names.
            parts = [p.strip() for p in value.split(',')]
            article = 'The ' if len(parts) > 2 and 'The' in parts else ''
            parts = [p for p in parts if p != 'The'] if article else parts
            conjunction = re.search(r'\s+(and|&)\s+', parts[1]) if len(parts) >= 2 else None
            if conjunction:
                rest = parts[1]
                value = rest[:conjunction.start()] + ' ' + parts[0] + rest[conjunction.start():conjunction.end()] + article + rest[conjunction.end():]
                article = ''
            elif len(parts) == 2:
                value = parts[1] + ' ' + parts[0]
            elif len(parts) >= 3:
                if parts[1] in ['von', 'van', 'de']:
                    value = ' '.join(parts[2:] + [parts[1], parts[0]])
                else:
                    value = ' '.join([parts[1], parts[0]] + parts[2:])
            value = article + value
    value = re.sub(r'\s*\(\d+\)', '', value)
    value = re.sub(r'\s*\(\.\s*$', '', value)
    value = re.sub(r'^(.*),\s*(The|A|An)$', r'\2 \1', value)
    value = value.replace('*', '')
    return clean(value)


def title_clean(value, artist, source):
    value = clean(value)
    if source == 'lastfm':
        value = re.sub(r'^(?:\[explicit\]\s*|-\s*new\s*-\s*|\*popular\*\s*|Album:\s*)+', '', value, flags=re.I)
        # The double-space separator is a source-added artist-prefix convention.
        raw = str(value)
        if ' - ' in raw:
            prefix, tail = raw.split(' - ', 1)
            if key(artist_clean(prefix, source)) == key(artist):
                value = tail.strip()
    if source == 'musicbrainz':
        value = re.sub(r'\s*\((?:album|release|orig\.)\)$', '', value, flags=re.I)
    return clean(value)


def parse_tracks(value):
    try:
        parsed = ast.literal_eval(value)
        if not isinstance(parsed, (list, tuple)):
            return []
        return [clean(t) for t in parsed if isinstance(t, str) and clean(t)]
    except (ValueError, SyntaxError, TypeError):
        return []


def normalize():
    from datetime import date
    valid_genres = {r['Genre Name'] for r in csv.DictReader((ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
    records, by_source, coverage, stats = [], {}, [], {}
    write_csv(OUT / 'sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
              ({'source_dataset': s, 'source_column': c, 'target_dataset': 'music_release', 'target_column': t, 'score': 1} for s in SOURCES for c, t in MAP[s].items()))
    transforms = {'id': 'preserve native ID exactly', 'name': 'clean Unicode/whitespace; remove verified source-added title tags and matching artist prefix', 'artist': 'clean Unicode; reorder MusicBrainz sort names; remove technical disambiguators and dangling collaboration markers', 'release-date': 'validate ISO calendar date; complete missing month/day to first; retain original precision internally', 'release-country': 'explicit country alias dictionary; retain geographic release markets', 'duration': 'integer seconds; zero/out-of-range is missing', 'label': 'clean and deduplicate pipe-separated labels', 'genre': 'first source genre; explicit alias to exhaustive Genre Name vocabulary; unmapped is empty', 'tracks': 'parse literal list; clean nonempty strings; serialize JSON array'}
    write_csv(WORK / 'schema_mapping_inventory.csv', ['source_dataset', 'source_column', 'target_column', 'transformation', 'reason'],
              ({'source_dataset': s, 'source_column': c, 'target_column': t, 'transformation': transforms[t], 'reason': 'source metadata definition and inspected values agree with target semantics'} for s in SOURCES for c, t in MAP[s].items()))
    for source in SOURCES:
        by_source[source] = []
        source_stats = Counter()
        raw_genres, mapped_genres = Counter(), Counter()
        with (DATA / (source + '.csv')).open(newline='') as f:
            for raw in csv.DictReader(f):
                r = {a: '' for a in ATTRS}
                for c, t in MAP[source].items():
                    r[t] = raw[c] if t == 'id' else clean(raw[c])
                r['artist'] = artist_clean(r['artist'], source)
                r['name'] = title_clean(r['name'], r['artist'], source)
                r['release-country'] = COUNTRIES.get(r['release-country'], r['release-country'])
                original_date = r['release-date']
                precision = len(original_date)
                if original_date:
                    expanded = original_date + ('-01-01' if len(original_date) == 4 else '-01' if len(original_date) == 7 else '')
                    try:
                        parsed = date.fromisoformat(expanded)
                        r['release-date'] = parsed.isoformat() if date(1900, 1, 1) <= parsed <= date(2016, 12, 31) else ''
                    except ValueError:
                        r['release-date'] = ''
                        source_stats['invalid_dates'] += 1
                    if r['release-date'] and precision < 10:
                        source_stats['partial_dates_completed_to_first_day'] += 1
                try:
                    dur = int(r['duration'])
                    r['duration'] = str(dur) if 0 < dur <= 86400 else ''
                    if dur > 86400:
                        source_stats['duration_out_of_range'] += 1
                    if dur == 0:
                        source_stats['zero_duration_missing'] += 1
                except ValueError:
                    r['duration'] = ''
                genre = r['genre']
                if genre:
                    raw_genres[genre] += 1
                    primary = genre.split('|')[0].strip()
                    canon = GENRES.get(primary, primary)
                    r['genre'] = canon if canon in valid_genres else ''
                    if r['genre']:
                        mapped_genres[genre] += 1
                tc = next(c for c, t in MAP[source].items() if t == 'tracks')
                tracks = parse_tracks(raw[tc])
                if raw[tc] not in ['', '[]'] and not tracks:
                    source_stats['empty_or_unparsed_track_lists'] += 1
                r['tracks'] = json.dumps(tracks, ensure_ascii=False) if tracks else ''
                r['label'] = '|'.join(dict.fromkeys(clean(v) for v in r['label'].split('|') if clean(v)))
                r.update(source=source, record_id=r['id'], date_precision=precision, track_list=tracks,
                         raw_date=original_date)
                records.append(r)
                by_source[source].append(len(records) - 1)
        write_csv(OUT / 'normalization' / (source + '.csv'), ['record_id'] + ATTRS, (records[i] for i in by_source[source]))
        stats[source] = {'records': len(by_source[source]), **dict(source_stats)}
        coverage.append({'source': source, 'attribute': 'genre', 'non_null': sum(raw_genres.values()), 'canonical': sum(mapped_genres.values()), 'unmapped': sum(raw_genres.values()) - sum(mapped_genres.values()), 'canonical_rate': sum(mapped_genres.values()) / max(1, sum(raw_genres.values()))})
        stats[source]['unmapped_genres'] = dict(raw_genres - mapped_genres)
    write_csv(WORK / 'taxonomy_coverage.csv', ['source', 'attribute', 'non_null', 'canonical', 'unmapped', 'canonical_rate'], coverage)
    save_json(WORK / 'taxonomy_plan.json', {'taxonomy': 'task/input/schemamatching/Music_Genres_Taxonomy.csv', 'canonical_column': 'Genre Name', 'exhaustive': True, 'aliases': GENRES, 'primary_genre': 'first source-listed genre', 'unmapped_policy': 'empty; no unsupported mapping of Non-Music', 'tracks_serialization': 'JSON string array', 'countries': COUNTRIES, 'dates': 'ISO date; partial source dates completed to first day, precision retained internally', 'duration': 'integer seconds; zero and out-of-range values missing'})
    save_json(WORK / 'normalization_stats.json', stats)
    for r in records:
        r['tk'] = key(r['name'])
        r['ak'] = key(r['artist'])
        r['ab'] = ' '.join(t for t in r['ak'].split() if t not in ['the', 'and', 'a', 'an', 'feat', 'featuring'])
        r['tb'] = key(re.sub(r'\([^)]*\)|\[[^]]*\]', ' ', r['name']))
        r['ts'] = set(r['tk'].split())
        r['aset'] = set(r['ab'].split())
        r['tracks_k'] = [key(t) for t in r['track_list']]
        r['track_set'] = set(t for t in r['tracks_k'] if t)
        r['track_text'] = ' | '.join(r['tracks_k'])
        r['track_tokens'] = set(r['track_text'].replace('|', '').split())
        r['track_base_set'] = {key(re.sub(r'\([^)]*\)|\[[^]]*\]', ' ', t)) for t in r['track_list']}
        r['track_base_set'].discard('')
        r['non_title_tracks'] = r['track_set'] - {r['tk'], r['tb']}
        r['title_numbers'] = {int(n) for n in re.findall(r'\b\d+\b', r['tk'])}
        roman = {'i': 1, 'ii': 2, 'iii': 3, 'iv': 4, 'v': 5, 'vi': 6, 'vii': 7, 'viii': 8, 'ix': 9, 'x': 10}
        if r['tk'].split() and r['tk'].split()[-1] in roman:
            r['title_numbers'].add(roman[r['tk'].split()[-1]])
        r['title_flags'] = [bool(re.search(pattern, r['tk'])) for pattern in [r'\b(?:tribute|karaoke)\b', r'\blive(?:$| (?:at|in|from|on|19\d\d|20\d\d)\b)', r'\b(?:deluxe|expanded|anniversary|bonus|collectors)\b', r'\bremix(?:es|ed)?\b']]
        r['live_track_fraction'] = sum(bool(re.search(r'\blive\b', t)) for t in r['tracks_k']) / max(1, len(r['tracks_k']))
        r['dur'] = int(r['duration']) if r['duration'] else 0
        r['year'] = int(r['release-date'][:4]) if r['release-date'] else 0
    track_frequency = Counter(t for r in records for t in r['track_set'])
    for r in records:
        r['informative_tracks'] = {t for t in r['non_title_tracks'] if len(t) >= 8 and track_frequency[t] <= 30 and not re.fullmatch(r'(?:untitled|track|intro|introduction|outro|interlude|silence|side)(?: [a-z0-9]+)?', t)}
    return records, by_source


def lexical_matrix(records):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from scipy.sparse import hstack
    names = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 5), min_df=2, max_df=0.3, dtype=np.float32, sublinear_tf=True)
    artists = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 5), min_df=2, max_df=0.3, dtype=np.float32, sublinear_tf=True)
    a = names.fit_transform([r['tk'] for r in records])
    b = artists.fit_transform([r['ak'] for r in records])
    return hstack([a * np.sqrt(.65), b * np.sqrt(.35)], format='csr'), a, b


def embedding_matrix(by_source):
    import faiss
    faiss.omp_set_num_threads(4)
    emb = np.vstack([np.load(WORK / 'emb' / (s + '.npy')) for s in SOURCES]).astype('float32')
    faiss.normalize_L2(emb)
    return emb


def block(records, by_source, lex, emb):
    import faiss
    pairs = set()
    contribution = {}
    def add(i, j):
        if i != j and records[i]['source'] != records[j]['source']:
            pairs.add((min(i, j), max(i, j)))
    def exact(attribute, max_product, min_length=1):
        blocks = defaultdict(lambda: defaultdict(list))
        for i, r in enumerate(records):
            v = r[attribute]
            if v and len(v) >= min_length:
                blocks[v][r['source']].append(i)
        for vals in blocks.values():
            for s1, s2 in itertools.combinations(SOURCES, 2):
                if len(vals[s1]) * len(vals[s2]) <= max_product:
                    for i in vals[s1]:
                        for j in vals[s2]:
                            add(i, j)
    n = len(pairs)
    exact('tk', 20000, 2)
    contribution['exact_title'] = len(pairs) - n
    n = len(pairs)
    exact('ak', 8000, 3)
    contribution['exact_artist'] = len(pairs) - n
    n = len(pairs)
    tracks = defaultdict(lambda: defaultdict(list))
    for i, r in enumerate(records):
        for t in r['track_set']:
            if len(t) >= 9 and len(t.split()) >= 2:
                tracks[t][r['source']].append(i)
    for vals in tracks.values():
        if sum(map(len, vals.values())) > 35:
            continue
        for s1, s2 in itertools.combinations(SOURCES, 2):
            for i in vals[s1]:
                for j in vals[s2]:
                    add(i, j)
    contribution['rare_shared_tracks'] = len(pairs) - n
    n = len(pairs)
    # Sparse cosine neighbors complement exact title, artist and track blocks.
    for s1, s2 in itertools.combinations(SOURCES, 2):
        left, right = by_source[s1], by_source[s2]
        for ia, ib in [(left, right), (right, left)]:
            target = lex[ib].T.tocsr()
            for start in range(0, len(ia), 256):
                ids = ia[start:start + 256]
                mat = (lex[ids] @ target).tocsr()
                for local, i in enumerate(ids):
                    lo, hi = mat.indptr[local:local + 2]
                    scores, js = mat.data[lo:hi], mat.indices[lo:hi]
                    k = min(15, len(scores))
                    if not k:
                        continue
                    use = np.argpartition(scores, -k)[-k:]
                    for pos in use:
                        if scores[pos] >= .07:
                            add(i, ib[js[pos]])
    contribution['lexical_neighbors'] = len(pairs) - n
    n = len(pairs)
    for s1, s2 in itertools.combinations(SOURCES, 2):
        for a, b in [(s1, s2), (s2, s1)]:
            ia, ib = by_source[a], by_source[b]
            index = faiss.IndexFlatIP(emb.shape[1])
            index.add(emb[ib])
            distances, neighbors = index.search(emb[ia], 25)
            for local, i in enumerate(ia):
                for d, j in zip(distances[local], neighbors[local]):
                    if j >= 0 and d >= .15:
                        add(i, ib[j])
    contribution['embedding_neighbors'] = len(pairs) - n
    pairs = np.array(sorted(pairs), dtype=np.int32)
    counts = Counter()
    degrees = Counter()
    for i, j in pairs:
        counts[records[i]['source'] + ':' + records[j]['source']] += 1
        degrees[int(i)] += 1
        degrees[int(j)] += 1
    universe = sum(len(by_source[a]) * len(by_source[b]) for a, b in itertools.combinations(SOURCES, 2))
    stats = {'n_candidates': len(pairs), 'possible_cross_source_pairs': universe, 'reduction_ratio': 1 - len(pairs) / universe,
             'pair_counts': dict(counts), 'incremental_block_contributions': contribution,
             'degree_percentiles': {s: np.percentile([degrees[i] for i in by_source[s]], [0, 25, 50, 75, 95, 100]).tolist() for s in SOURCES},
             'zero_candidate_records': {s: sum(degrees[i] == 0 for i in by_source[s]) for s in SOURCES}}
    save_json(WORK / 'blocking_stats.json', stats)
    write_csv(OUT / 'blocking/candidates.csv', ['id1', 'id2'], ({'id1': records[i]['id'], 'id2': records[j]['id']} for i, j in pairs))
    print('Blocking', json.dumps(stats), flush=True)
    np.save(WORK / 'candidate_indices.npy', pairs)
    return pairs


def jac(a, b):
    return len(a & b) / max(1, len(a | b))


def overlap(a, b):
    return len(a & b) / max(1, min(len(a), len(b))) if a and b else 0.


def artist_alignment(a, b):
    aa, bb = a.split(), b.split()
    if not aa or not bb:
        return 0.
    if len(aa) > len(bb):
        aa, bb = bb, aa
    def sim(x, y):
        if x == y:
            return 1.
        if x[0] == y[0] and (len(x) == 1 or len(y) == 1):
            return .95
        if len(x) >= 2 and len(y) >= 2 and (x.startswith(y) or y.startswith(x)):
            return .80
        return fuzz.ratio(x, y) / 100 * .5
    remaining = list(bb)
    matches = []
    for x in sorted(aa, key=len, reverse=True):
        sims = [sim(x, y) for y in remaining]
        k = int(np.argmax(sims))
        matches.append(sims[k])
        remaining.pop(k)
    return sum(matches) / max(len(aa), len(bb))


FEATURES = ['title_ratio', 'title_token_sort', 'title_token_set', 'title_partial', 'title_exact', 'title_compact_exact', 'title_jaccard', 'title_overlap', 'title_base_ratio', 'title_base_exact', 'title_len_ratio', 'title_numbers_jaccard',
            'artist_ratio', 'artist_token_sort', 'artist_token_set', 'artist_partial', 'artist_exact', 'artist_base_exact', 'artist_jaccard', 'artist_overlap', 'artist_alignment', 'artist_len_ratio',
            'tracks_present', 'track_intersection', 'track_jaccard', 'track_overlap', 'track_f1', 'track_same_count', 'track_count_difference', 'track_min_count', 'track_max_count', 'track_text_ratio', 'track_text_token_set', 'track_token_jaccard', 'first_track_ratio', 'last_track_ratio', 'track_raw_set_exact', 'track_base_jaccard', 'track_base_overlap', 'track_base_f1', 'non_title_shared_tracks', 'informative_shared_tracks', 'single_track_title_redundancy',
            'duration_present', 'duration_diff', 'duration_relative_diff', 'duration_ratio', 'duration_within5', 'duration_within30',
            'dates_present', 'year_difference', 'year_equal', 'date_equal', 'month_equal', 'min_date_precision', 'country_present', 'country_equal', 'country_compatible',
            'embedding_cosine', 'title_cosine', 'artist_cosine', 'pair_dl', 'pair_dm', 'pair_lm', 'title_lfreq', 'title_rfreq', 'artist_lfreq', 'artist_rfreq', 'title_tribute_conflict', 'title_live_conflict', 'title_extended_conflict', 'title_remix_conflict', 'track_live_conflict', 'track_base_min_count', 'title_numeric_conflict']


def features(records, pairs, emb, titlemat, artistmat):
    tf = Counter(r['tk'] for r in records)
    af = Counter(r['ak'] for r in records)
    x = np.empty((len(pairs), len(FEATURES)), dtype=np.float32)
    for n, (i, j) in enumerate(pairs):
        a, b = records[i], records[j]
        at, bt, aa, ba = a['tk'], b['tk'], a['ab'], b['ab']
        ts, us = a['track_set'], b['track_set']
        nt, nu = len(ts), len(us)
        inter = len(ts & us)
        dp = bool(a['dur'] and b['dur'])
        dd = abs(a['dur'] - b['dur']) if dp else -1
        dtp = bool(a['year'] and b['year'])
        cp = bool(a['release-country'] and b['release-country'])
        same_tracks = bool(ts and us and {clean(t).casefold() for t in a['track_list']} == {clean(t).casefold() for t in b['track_list']})
        pair = a['source'][0] + b['source'][0]
        x[n] = [fuzz.ratio(at, bt) / 100, fuzz.token_sort_ratio(at, bt) / 100, fuzz.token_set_ratio(at, bt) / 100, fuzz.partial_ratio(at, bt) / 100,
                int(at == bt and bool(at)), int(at.replace(' ', '') == bt.replace(' ', '') and bool(at)), jac(a['ts'], b['ts']), overlap(a['ts'], b['ts']),
                fuzz.ratio(a['tb'], b['tb']) / 100, int(bool(a['tb']) and a['tb'] == b['tb']), min(len(at), len(bt)) / max(1, len(at), len(bt)), jac(set(re.findall(r'\d+', at)), set(re.findall(r'\d+', bt))),
                fuzz.ratio(aa, ba) / 100, fuzz.token_sort_ratio(aa, ba) / 100, fuzz.token_set_ratio(aa, ba) / 100, fuzz.partial_ratio(aa, ba) / 100,
                int(a['ak'] == b['ak'] and bool(a['ak'])), int(aa == ba and bool(aa)), jac(a['aset'], b['aset']), overlap(a['aset'], b['aset']), artist_alignment(aa, ba), min(len(aa), len(ba)) / max(1, len(aa), len(ba)),
                int(bool(nt and nu)), inter, jac(ts, us), overlap(ts, us), 2 * inter / max(1, nt + nu), int(nt == nu and nt > 0), abs(nt - nu), min(nt, nu), max(nt, nu),
                fuzz.ratio(a['track_text'], b['track_text']) / 100 if nt and nu else -1, fuzz.token_set_ratio(a['track_text'], b['track_text']) / 100 if nt and nu else -1,
                jac(a['track_tokens'], b['track_tokens']), fuzz.ratio(a['tracks_k'][0], b['tracks_k'][0]) / 100 if nt and nu else -1,
                fuzz.ratio(a['tracks_k'][-1], b['tracks_k'][-1]) / 100 if nt and nu else -1, int(same_tracks),
                jac(a['track_base_set'], b['track_base_set']), overlap(a['track_base_set'], b['track_base_set']), 2 * len(a['track_base_set'] & b['track_base_set']) / max(1, len(a['track_base_set']) + len(b['track_base_set'])),
                len(a['non_title_tracks'] & b['non_title_tracks']), len(a['informative_tracks'] & b['informative_tracks']), int(nt == nu == 1 and not a['non_title_tracks'] and not b['non_title_tracks']),
                int(dp), min(dd, 20000), dd / max(a['dur'], b['dur']) if dp else -1, min(a['dur'], b['dur']) / max(a['dur'], b['dur']) if dp else -1, int(dp and dd <= 5), int(dp and dd <= 30),
                int(dtp), min(abs(a['year'] - b['year']), 100) if dtp else -1, int(dtp and a['year'] == b['year']), int(dtp and a['release-date'] == b['release-date']), int(dtp and a['release-date'][5:7] == b['release-date'][5:7]), min(a['date_precision'], b['date_precision']),
                int(cp), int(cp and a['release-country'] == b['release-country']), int(country_compatible(a['release-country'], b['release-country'])), float(emb[i] @ emb[j]), 0, 0,
                int(pair == 'dl'), int(pair == 'dm'), int(pair == 'lm'), math.log1p(tf[at]), math.log1p(tf[bt]), math.log1p(af[a['ak']]), math.log1p(af[b['ak']]),
                *[int(u != v) for u, v in zip(a['title_flags'], b['title_flags'])], int(abs(a['live_track_fraction'] - b['live_track_fraction']) >= .7),
                min(len(a['track_base_set']), len(b['track_base_set'])), int(bool(a['title_numbers'] and b['title_numbers'] and not (a['title_numbers'] & b['title_numbers'])))]
        if (n + 1) % 100000 == 0:
            print('Features', n + 1, '/', len(pairs), flush=True)
    for start in range(0, len(pairs), 10000):
        chunk = pairs[start:start + 10000]
        x[start:start + len(chunk), FEATURES.index('title_cosine')] = np.asarray(titlemat[chunk[:, 0]].multiply(titlemat[chunk[:, 1]]).sum(axis=1)).ravel()
        x[start:start + len(chunk), FEATURES.index('artist_cosine')] = np.asarray(artistmat[chunk[:, 0]].multiply(artistmat[chunk[:, 1]]).sum(axis=1)).ravel()
    return x


_FEATURE_CONTEXT = None


def _feature_worker(bounds):
    start, end = bounds
    records, pairs, emb, titlemat, artistmat = _FEATURE_CONTEXT
    return start, features(records, pairs[start:end], emb, titlemat, artistmat)


def parallel_features(records, pairs, emb, titlemat, artistmat):
    import multiprocessing as mp
    global _FEATURE_CONTEXT
    _FEATURE_CONTEXT = records, pairs, emb, titlemat, artistmat
    x = np.empty((len(pairs), len(FEATURES)), dtype=np.float32)
    chunks = [(i, min(i + 100000, len(pairs))) for i in range(0, len(pairs), 100000)]
    with mp.get_context('fork').Pool(8) as pool:
        for start, chunk in pool.imap_unordered(_feature_worker, chunks):
            x[start:start + len(chunk)] = chunk
            print('Feature chunk completed', start, len(chunk), flush=True)
    _FEATURE_CONTEXT = None
    return x


def initial_scores(x):
    col = {name: x[:, k] for k, name in enumerate(FEATURES)}
    title = np.maximum(col['title_ratio'], col['title_token_sort'])
    artist = np.maximum(col['artist_token_sort'], col['artist_alignment'])
    track = col['track_f1']
    strong = ((title >= .85) & (artist >= .8) & ((track >= .7) | (col['tracks_present'] == 0))) | ((title >= .65) & (artist >= .6) & (track >= .95) & (col['track_min_count'] >= 2))
    s = np.clip((title * .38 + artist * .32 + np.maximum(0, track) * .30), .001, .99)
    s = np.where(strong, np.maximum(.85, s), np.minimum(.49, s))
    # Explicit issue evidence on two catalog sources must not be ignored.
    conflict = (col['pair_dm'] == 1) & (col['country_present'] == 1) & (col['country_equal'] == 0)
    s[conflict] *= .4
    return s, .7


def cluster_and_fuse(records, pairs, scores, thresholds):
    if np.isscalar(thresholds):
        thresholds = np.full(len(pairs), thresholds)
    decisions = scores >= thresholds
    write_csv(OUT / 'matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
              ({'id1': records[i]['id'], 'id2': records[j]['id'], 'score': f'{float(score):.8f}', 'decision': int(d)} for (i, j), score, d in zip(pairs, scores, decisions)))
    parent = list(range(len(records)))
    members = {i: [i] for i in parent}
    sources = {i: {r['source']} for i, r in enumerate(records)}
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    accepted = []
    rejected = Counter()
    # Release databases have multiple neighboring issues. A record is assigned once,
    # using the strongest accepted edge first, rather than title-component closure.
    for ix in sorted(np.flatnonzero(decisions), key=lambda k: (-float(scores[k]), int(pairs[k, 0]), int(pairs[k, 1]))):
        i, j = map(int, pairs[ix])
        a, b = find(i), find(j)
        if a == b:
            accepted.append(ix)
            continue
        if sources[a] & sources[b]:
            rejected['same_source_alternative'] += 1
            continue
        # Check every catalog-to-catalog bridge, not just the edge causing a merge.
        contradiction = False
        for u in members[a]:
            for v in members[b]:
                ru, rv = records[u], records[v]
                if {ru['source'], rv['source']} != {'discogs', 'musicbrainz'}:
                    continue
                if ru['release-country'] and rv['release-country'] and not country_compatible(ru['release-country'], rv['release-country']):
                    contradiction = True
                if ru['year'] and rv['year'] and abs(ru['year'] - rv['year']) >= 2:
                    contradiction = True
        if contradiction:
            rejected['issue_conflict'] += 1
            continue
        if a > b:
            a, b = b, a
        parent[b] = a
        members[a].extend(members.pop(b))
        sources[a].update(sources.pop(b))
        accepted.append(ix)
    write_csv(OUT / 'correspondences.csv', ['id1', 'id2', 'score'],
              ({'id1': records[pairs[ix, 0]]['id'], 'id2': records[pairs[ix, 1]]['id'], 'score': f'{float(scores[ix]):.8f}'} for ix in sorted(accepted)))
    groups = defaultdict(list)
    for i in range(len(records)):
        groups[find(i)].append(i)
    membership, fused, provenance = [], [], []
    conflicts = Counter()
    for root, indices in sorted(groups.items()):
        cid = 'release_' + records[min(indices)]['id']
        rows = [records[i] for i in indices]
        for r in rows:
            membership.append({'record_id': r['id'], 'source': r['source'], 'cluster_id': cid})
        result = {'_id': cid}
        for attr in ATTRS:
            val, used = resolve(rows, attr)
            result[attr] = val
            if val:
                provenance.append({'_id': cid, 'attribute': attr, 'record_ids': '|'.join(used)})
            values = {r[attr] for r in rows if r[attr]}
            if len(values) > 1:
                conflicts[attr] += 1
        fused.append(result)
    write_csv(OUT / 'membership.csv', ['record_id', 'source', 'cluster_id'], membership)
    write_csv(OUT / 'fused.csv', ['_id'] + ATTRS, fused)
    write_csv(OUT / 'fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)
    stats = {'entities': len(groups), 'records': len(records), 'accepted_edges': len(accepted), 'pairwise_positive_decisions': int(decisions.sum()),
             'cluster_size_histogram': dict(Counter(len(v) for v in groups.values())), 'rejected_edges': dict(rejected), 'attribute_disagreement_clusters': dict(conflicts),
             'fused_nonempty': {a: sum(bool(r[a]) for r in fused) for a in ATTRS}, 'multi_source_records': {s: sum(records[i]['source'] == s for v in groups.values() if len(v) > 1 for i in v) for s in SOURCES}}
    save_json(WORK / 'integration_stats.json', stats)
    print('Integration', json.dumps(stats), flush=True)


def resolve(rows, attr):
    available = [r for r in rows if r[attr]]
    if not available:
        return '', []
    pref = ['discogs', 'musicbrainz', 'lastfm']
    if attr in ['duration', 'release-date']:
        pref = ['musicbrainz', 'discogs', 'lastfm']
    available.sort(key=lambda r: pref.index(r['source']))
    if attr == 'label':
        values = list(dict.fromkeys(v for r in available for v in r[attr].split('|') if v))
        return '|'.join(values), [r['id'] for r in available]
    if attr == 'tracks':
        # Choose an observed whole list; a union would invent bonus tracks and typos.
        def rank(r):
            ts = {t.casefold() for t in r['track_list']}
            support = sum(ts == {t.casefold() for t in q['track_list']} for q in available)
            return (support, len(ts), -pref.index(r['source']))
        chosen = max(available, key=rank)
        return chosen[attr], [r['id'] for r in available if {t.casefold() for t in r['track_list']} == {t.casefold() for t in chosen['track_list']}]
    if attr == 'duration':
        def rank(r):
            return (sum(abs(int(r[attr]) - int(q[attr])) <= 5 for q in available), -pref.index(r['source']))
        chosen = max(available, key=rank)
        return chosen[attr], [r['id'] for r in available if r[attr] == chosen[attr]]
    if attr == 'release-date':
        def rank(r):
            exact = sum(r[attr] == q[attr] for q in available)
            # Some upstream full dates already contain first-day placeholders.
            # Prefer a more specific supported date when these compete.
            effective = min(r['date_precision'], 4 if r[attr].endswith('-01-01') else 7 if r[attr].endswith('-01') else 10)
            return (effective, r['date_precision'], exact, -pref.index(r['source']))
        chosen = max(available, key=rank)
        return chosen[attr], [r['id'] for r in available if r[attr] == chosen[attr]]
    if attr == 'id':
        return available[0][attr], [available[0]['id']]
    def norm(r):
        return ' '.join(sorted(key(r[attr]).split())) if attr in ['name', 'artist'] else r[attr]
    counts = Counter(norm(r) for r in available)
    chosen = max(available, key=lambda r: (counts[norm(r)], -pref.index(r['source'])))
    return chosen[attr], [r['id'] for r in available if norm(r) == norm(chosen)]


def report():
    norm = json.loads((WORK / 'normalization_stats.json').read_text())
    blocking = json.loads((WORK / 'blocking_stats.json').read_text())
    integration = json.loads((WORK / 'integration_stats.json').read_text())
    model = json.loads((WORK / 'model_info.json').read_text()) if (WORK / 'model_info.json').exists() else {'method': 'provisional interpretable similarity rules, awaiting requested teacher labels'}
    text = f'''# Music release integration\n\n## Entity and schema mapping\nOne entity is a particular release issue, not an abstract album or recording. All native record IDs are preserved. Metadata and inspected column contents establish the mappings in `sm_mapping.csv`. There are {sum(v['records'] for v in norm.values()):,} input records. No external data, reference solutions, or evaluation artifacts were used.\n\n## Normalization\nWhitespace and Unicode are cleaned and conservative encoding repairs applied without introducing replacement characters. Verified MusicBrainz `(album)`, `(release)`, `(orig.)` suffixes and Last.fm `[explicit]`, `- new -`, `*popular*`, `Album:` tags and matching artist prefixes are removed. MusicBrainz sort names are reordered; dangling `feat.` and Discogs numeric disambiguators are removed. Artist initials are not expanded without source evidence. Tracks are parsed as Python literals and serialized as JSON arrays with source-supported spelling, preserving version annotations. Labels remain pipe-separated when multiple labels occur.\n\nDurations are integer seconds, with zero and values outside 1–86400 treated as missing. Countries use explicit aliases to the names observed in MusicBrainz; multi-country release markets are preserved. Dates use ISO calendar format. Bare years and year-month values are completed with January 1 or day 1; their original precision is retained for matching/fusion. This completion is an explicit uncertainty, not evidence of the exact historical date.\n\nThe exhaustive genre taxonomy uses only the `Genre Name` column. The first source-listed genre is primary and explicit aliases map Electronic, Hip Hop, Funk/Soul, Reggae and Stage/Screen to taxonomy headings. The broad Folk/World/Country source category is mapped to Folk, and Latin to World Music; Non-Music, Children's, and Brass & Military are left missing rather than forced into unrelated genres. Coverage and unmapped values are recorded in `work/taxonomy_coverage.csv`, `work/taxonomy_plan.json`, and `work/normalization_stats.json`.\n\n## Blocking\nCandidates are the deduplicated union of bounded exact title blocks, artist blocks, rare shared track titles, bidirectional character-TFIDF neighbors and bidirectional 256-dimensional embedding neighbors. Blank keys never form blocks. Embeddings were obtained from the permitted embeddings endpoint and cached; rebuild has no network calls.\n\nThere are {blocking['n_candidates']:,} candidates among {blocking['possible_cross_source_pairs']:,} possible cross-source pairs (reduction ratio {blocking['reduction_ratio']:.5f}). Counts and degrees are in `work/blocking_stats.json`. The full candidate set is submitted, not a sample. These diagnostics are not a measurement of pair completeness.\n\n## Matching\n{json.dumps(model, indent=2)}\n\nSix teacher-label requests were submitted (three broad, then three likely-overlap subsets after early queries yielded few positives); only completed returned labels and an explicitly saved snapshot of completed seed judgments from our own current requests enter training. The snapshot is joined from the broker's saved prefiltered-left row indices and requested right-table indices back to native IDs; positive examples were inspected to verify the alignment. Unfinished calls supply no labels, and the fitted model, labels and seed-snapshot metadata are frozen for offline rebuild. An explicit set of pairs was also manually reviewed from catalog conflicts, incomplete track lists, sparse records and title-discrepancy audits; ambiguous reviews were skipped. Counts of labels actually used are above, and the judgments and rationales are saved in `work/manual_labels.csv`. Low-weight deterministic judgments supply additional high-evidence positives and clear negatives, including explicit issue conflicts, the same artist with different album titles, different compilations with partial track overlap, tribute/live/expanded issues, explicitly different numbered parts, and the same generic single title by different artists. Accepted-edge discrepancy review motivated these contrast categories; generated-label validation remains a small selected sample, not independent evidence of generalization. These weak examples are training-only and excluded for held-out smaller-source record IDs; they are never validation truth. Manual and teacher labels are split before training. Manual review and weak-label rules are our own judgments, not independent ground truth. Features compare title and artist edit/token/character similarities, abbreviation-compatible artist tokens, exact and fuzzy track-list evidence, duration differences, date precision and differences, country agreement/market compatibility, and cached embedding cosine. Track comparison additionally uses parenthesis/bracket-stripped names to tolerate descriptive subtitles, while retaining the full version-specific features and original output names. Separate title flags distinguish tribute/karaoke, live, expanded/deluxe/anniversary, and remix annotations, and track-level live-annotation disagreement supplies performance evidence. A missing edition annotation alone is not sufficient for a rule-generated negative: changed programs or different credited performers provide the additional contrast. The number of distinct base track names prevents treating many remixes of one song as a multi-song program. Disjoint explicit title numbers (including terminal Roman numerals) supply a numbered-issue contrast. Shared tracks other than the release title and rare informative track counts distinguish independent track evidence from a single whose lone track simply repeats its title. Missing evidence is explicit, not treated as agreement. Every candidate's score and pre-cluster 0/1 decision is exported.\n\n## Refinement and clustering\nEdges are processed in descending score, with deterministic native-order tie breaks. At most one row per source is assigned to a cluster, to avoid bridging multiple neighboring Discogs issues through an underspecified Last.fm album. Two catalog records with disjoint known country/market sets or release years separated by at least two years cannot be merged, including through a third source. Multi-country markets and Europe are allowed to overlap their member countries; a broad market is not treated as a contradictory country. All unmatched records are retained as singleton entities. This conservative one-row-per-source policy can undermerge genuine duplicate source rows; some issue distinctions are unresolvable because format/catalog number are absent. Accepted edges, not transitive closure, are exported.\n\n## Fusion\nFusion operates on final memberships and normalized source values. Nonempty canonical votes are used for text/countries/genre, with deterministic Discogs, MusicBrainz, Last.fm tie order. Labels are set-unioned. Track lists are selected whole by exact case-insensitive list-set support, then completeness, then deterministic source order; they are not unioned. Duration is a source-supported value with most agreement within five seconds (MusicBrainz first on ties), never an average. Dates prefer effective precision (first-day/year placeholders are less specific when a more detailed date competes), then original precision and agreement, then MusicBrainz on ties. This placeholder heuristic can be wrong for genuine first-of-month releases. Identifiers are selected source-native values. Per-value provenance is included. Source priority is a transparent tie-break heuristic, not a measured source-accuracy claim.\n\n## Diagnostics and limitations\nFinal integration diagnostics:\n```json\n{json.dumps(integration, indent=2)}\n```\n\nSaved `work/match_review_summary.json` and `work/match_review.json` contain low-evidence accepted edges, plausible rejected pairs, random accepted samples and three-source bridge inspections. A subthreshold third pair is inspected rather than automatically severed: missing fields, abbreviated titles and transliterated credits can give asymmetric pair scores even in a coherent cluster. The contract checker validates IDs, format, joins and artifact consistency, not correctness. Teacher judgments, if used, are our own generated labels, not benchmark ground truth; their selection makes measured recall optimistic. No independent blocking recall or fusion accuracy is available. Partial track lists can be indistinguishable from bonus-track editions, and transliterated credits, regional issues and performance annotations remain sources of identity uncertainty. Validation has been reused during feature and contrast-category diagnosis, so its reported scores should not be read as an unbiased generalization estimate.\n\n## Reproduction\nRun `bash work/rebuild.sh` from the workspace. It regenerates all submission data and this report from supplied tables, saved embedding arrays and the saved matching model, with no network access or training.\n'''
    tmp = OUT / 'report.md.tmp'
    tmp.write_text(text)
    tmp.replace(OUT / 'report.md')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--prepare', action='store_true', help='recompute candidates and feature cache')
    p.add_argument('--initial', action='store_true')
    args = p.parse_args()
    records, by_source = normalize()
    fingerprint = hashlib.sha256(json.dumps({'records': [{k: r[k] for k in ATTRS + ['date_precision']} for r in records], 'features': FEATURES}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    fp_path = WORK / 'feature_fingerprint.txt'
    if args.prepare or not (WORK / 'features.npz').exists() or not fp_path.exists() or fp_path.read_text().strip() != fingerprint:
        lex, titlemat, artistmat = lexical_matrix(records)
        emb = embedding_matrix(by_source)
        pairs = block(records, by_source, lex, emb)
        x = parallel_features(records, pairs, emb, titlemat, artistmat)
        np.savez_compressed(WORK / 'features.npz', x=x, features=np.array(FEATURES))
        fp_path.write_text(fingerprint + '\n')
    else:
        pairs = np.load(WORK / 'candidate_indices.npy')
        x = np.load(WORK / 'features.npz')['x']
        write_csv(OUT / 'blocking/candidates.csv', ['id1', 'id2'], ({'id1': records[i]['id'], 'id2': records[j]['id']} for i, j in pairs))
    if not args.initial and (WORK / 'matcher.cbm').exists():
        from catboost import CatBoostClassifier
        model = CatBoostClassifier()
        model.load_model(str(WORK / 'matcher.cbm'))
        scores = model.predict_proba(x)[:, 1]
        settings = json.loads((WORK / 'model_info.json').read_text())
        thresholds = np.full(len(pairs), settings['threshold'])
    else:
        scores, thresholds = initial_scores(x)
    np.save(WORK / 'scores.npy', scores)
    cluster_and_fuse(records, pairs, scores, thresholds)
    report()


if __name__ == '__main__':
    main()
