#!/usr/bin/env python3
"""Deterministic, release-level integration of the supplied music tables."""
import argparse
import ast
import collections
import csv
import datetime as dt
import functools
import html
import itertools
import json
import math
import os
from pathlib import Path
import re
import sys
import time
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
import ftfy
import numpy as np
from rapidfuzz import fuzz, process
from scipy.optimize import linear_sum_assignment
from sklearn.feature_extraction.text import TfidfVectorizer
from unidecode import unidecode

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'submission'
WORK = ROOT / 'work'
ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
MAPPING = {
    'discogs': dict(zip(['rec_uid', 'title_str', 'performer', 'pub_dt', 'origin_loc', 'duration', 'imprint', 'category', 'tracks_track-name'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'label', 'genre', 'tracks'])),
    'lastfm': dict(zip(['item_code', 'album_title', 'band', 'album_length', 'tracks_track-name'], ['id', 'name', 'artist', 'duration', 'tracks'])),
    'musicbrainz': dict(zip(['Attribute_1', 'Attribute_2', 'Attribute_3', 'Attribute_4', 'Attribute_5', 'Attribute_6', 'Attribute_9'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'tracks'])),
}
COUNTRIES = {
    'UK': 'United Kingdom of Great Britain and Northern Ireland', 'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
    'US': 'United States of America', 'USA': 'United States of America', 'United States': 'United States of America',
    'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of",
    'Bolivia': 'Bolivia, Plurinational State of', 'Venezuela': 'Venezuela, Bolivarian Republic of',
    'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Taiwan': 'Taiwan, Province of China',
    'Macedonia': 'Macedonia, the former Yugoslav Republic of', 'Reunion': 'Réunion',
}
GENRES = {'Electronic': 'Electronic / Dance', 'Hip Hop': 'Hip Hop / Rap', 'Funk / Soul': 'R&B / Soul',
          'Reggae': 'Reggae / Dub', 'Folk, World, & Country': 'Folk', 'Stage & Screen': 'Soundtrack / Score',
          'Non-Music': 'Experimental / Avant-Garde', 'Latin': 'World Music', 'Brass & Military': 'World Music',
          "Children's": 'Pop'}
VALID_GENRES = {r['Genre Name'] for r in csv.DictReader((ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}


def log(*args):
    print(time.strftime('%H:%M:%S'), *args, flush=True)


def write_csv(rel, fields, rows):
    path = OUT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(fields)
        w.writerows(rows)
    os.replace(tmp, path)


@functools.lru_cache(maxsize=300000)
def clean(text):
    return re.sub(r'\s+', ' ', html.unescape(ftfy.fix_text(str(text or '')))).strip()


@functools.lru_cache(maxsize=300000)
def key(text):
    text = unidecode(clean(text)).lower().replace('&', ' and ')
    text = re.sub(r"['’`]", '', text)
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def artist_clean(text, source):
    text = clean(text)
    text = re.sub(r'\s*\(\d+\)(?=\s*(?:\||$))', '', text)
    if source == 'musicbrainz':
        text = re.sub(r'\s*(?:\(and others\)|feat\.)\s*$', '', text, flags=re.I)
    if source == 'musicbrainz' and text.count(',') == 1:
        a, b = (x.strip() for x in text.split(','))
        if b.lower() in ('the', 'a', 'an') or (len(b.split()) <= 2 and not re.search(r'\b(and|feat|with|orchestra|band|trio)\b', b, re.I)):
            text = b + ' ' + a
    return text


def date_clean(text):
    text = clean(text)
    if not text:
        return ''
    try:
        parts = [int(x) for x in text.split('-')]
        if not 1900 <= parts[0] <= 2016:
            return ''
        while len(parts) < 3:
            parts.append(1)
        parts[1:] = [max(1, x) for x in parts[1:]]
        return dt.date(*parts).isoformat()
    except (ValueError, TypeError):
        return ''


def duration_clean(text):
    try:
        value = round(float(text))
        return str(value) if 0 < value <= 86400 else ''
    except (TypeError, ValueError):
        return ''


def title_clean(text, artist, source):
    text = clean(text)
    if source == 'musicbrainz':
        text = re.sub(r'\s*\((?:orig\.|album|release)\)\s*$', '', text, flags=re.I)
    if source == 'lastfm':
        text = re.sub(r'^(?:\[explicit\]|\*popular\*|-\s*new\s*-|album\s*:)\s*', '', text, flags=re.I)
        if ' - ' in text:
            pre, post = text.split(' - ', 1)
            if key(pre) == key(artist):
                text = post.strip()
    return text


def parse_tracks(text):
    try:
        tracks = ast.literal_eval(text)
        if not isinstance(tracks, list):
            return []
        return list(dict.fromkeys(clean(t) for t in tracks if isinstance(t, str) and clean(t)))
    except (ValueError, SyntaxError):
        return []


@functools.lru_cache(maxsize=150000)
def artist_tokens(text):
    return tuple(key(text).split())


@functools.lru_cache(maxsize=300000)
def artist_similarity(a, b):
    if not a or not b:
        return 0.
    if a == b or a.replace(' ', '') == b.replace(' ', ''):
        return 1.
    at, bt = a.split(), b.split()
    exact = max(fuzz.ratio(a, b), fuzz.token_sort_ratio(a, b)) / 100
    a2 = ' '.join(t for t in at if t not in {'the', 'and', 'feat', 'featuring', 'presents', 'vs'})
    b2 = ' '.join(t for t in bt if t not in {'the', 'and', 'feat', 'featuring', 'presents', 'vs'})
    if a2 and b2:
        exact = max(exact, fuzz.token_sort_ratio(a2, b2) / 100)
    # Abbreviated tokens are aligned without assuming a surname order.
    if len(at) > len(bt):
        at, bt = bt, at
    if len(at) <= 12 and len(bt) <= 16:
        sims = np.zeros((len(at), len(bt)))
        for i, x in enumerate(at):
            for j, y in enumerate(bt):
                if x == y:
                    sims[i, j] = 1.
                elif min(len(x), len(y)) == 1 and x[0] == y[0]:
                    sims[i, j] = .94
                elif min(len(x), len(y)) >= 3:
                    z = fuzz.ratio(x, y) / 100
                    if z >= .72:
                        sims[i, j] = z
        ii, jj = linear_sum_assignment(-sims)
        matched = float(sims[ii, jj].sum())
        coverage = matched / max(len(at), len(bt))
        if matched >= len(at) * .9 and len(at) < len(bt):
            # Last.fm sometimes omits the end of a multi-part artist credit.
            coverage = max(coverage, .89 if len(at) >= 2 else .78)
        exact = max(exact, coverage)
    informative = any(len(x) >= 2 and len(y) >= 2 and fuzz.ratio(x, y) >= 82 for x in at for y in bt)
    if not informative:
        exact = min(exact, .74)
    return min(exact, 1.)


def load_normalize():
    records = []
    for source, mapping in MAPPING.items():
        rows = list(csv.DictReader((ROOT / f'task/input/data/{source}.csv').open()))
        for raw in rows:
            vals = {a: '' for a in ATTRS}
            for c, a in mapping.items():
                vals[a] = raw[c]
            vals['artist'] = artist_clean(vals['artist'], source)
            vals['name'] = title_clean(vals['name'], vals['artist'], source)
            vals['release-date'] = date_clean(vals['release-date'])
            vals['release-country'] = COUNTRIES.get(clean(vals['release-country']), clean(vals['release-country']))
            vals['duration'] = duration_clean(vals['duration'])
            vals['label'] = '|'.join(dict.fromkeys(clean(x) for x in vals['label'].split('|') if clean(x)))
            genres = [GENRES.get(x, x) for x in vals['genre'].split('|')]
            vals['genre'] = next((x for x in genres if x in VALID_GENRES), '')
            tracks = parse_tracks(vals['tracks'])
            vals['tracks'] = json.dumps(tracks, ensure_ascii=False) if tracks else ''
            records.append({'source': source, 'raw': raw, 'v': vals, 'tracks': tracks})
    for i, r in enumerate(records):
        v = r['v']
        r.update(index=i, rid=v['id'], nk=key(v['name']), ak=key(v['artist']),
                 tk={key(t) for t in r['tracks'] if key(t)}, dur=int(v['duration'] or 0),
                 year=int(v['release-date'][:4] or 0), country=v['release-country'])
    # A dictionary of unabridged artist credits is derived only from input records.
    title_artists = collections.defaultdict(set)
    for r in records:
        if r['source'] != 'lastfm':
            title_artists[r['nk']].add(r['v']['artist'])
    expanded = 0
    alias_votes = collections.defaultdict(collections.Counter)
    for r in records:
        if r['source'] != 'lastfm':
            continue
        options = title_artists.get(r['nk'], ())
        ranked = sorted(((artist_similarity(r['ak'], key(a)), a) for a in options), reverse=True)
        if ranked and ranked[0][0] >= .88:
            best = ranked[0]
            alternatives = [s for s, a in ranked[1:] if key(a) != key(best[1])]
            if not alternatives or best[0] - alternatives[0] >= .075:
                alias_votes[r['ak']][best[1]] += 1
                if r['ak'] != key(best[1]):
                    r['original_ak'] = r['ak']
                    r['v']['artist'] = best[1]
                    r['ak'] = key(best[1])
                    expanded += 1
    for r in records:
        if r['source'] != 'lastfm' or 'original_ak' in r:
            continue
        votes = alias_votes.get(r['ak'], {})
        if votes and len({key(a) for a in votes}) == 1:
            canonical = max(votes, key=lambda a: (votes[a], len(a), a))
            if r['ak'] != key(canonical):
                r['original_ak'] = r['ak']
                r['v']['artist'] = canonical
                r['ak'] = key(canonical)
                expanded += 1
    log('Normalized', len(records), 'records; expanded artist credits:', expanded)
    write_csv('sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
              ((s, c, 'music_release', a, '1.0') for s, m in MAPPING.items() for c, a in m.items()))
    for source in MAPPING:
        write_csv(f'normalization/{source}.csv', ['record_id'] + ATTRS,
                  ([r['rid']] + [r['v'][a] for a in ATTRS] for r in records if r['source'] == source))
    return records


def block(records):
    pairs = set()
    def add(a, b):
        if a != b and records[a]['source'] != records[b]['source']:
            pairs.add((min(a, b), max(a, b)))
    for field in ['nk', 'ak']:
        index = collections.defaultdict(list)
        for r in records:
            if r[field]:
                index[r[field]].append(r['index'])
        for k, inds in index.items():
            if field == 'ak' and (k in {'various', 'various artists', 'unknown artist'} or len(inds) > 180):
                continue
            for a, b in itertools.combinations(inds, 2):
                add(a, b)
    # Release-title cores and artist-initial signatures retain edition variants.
    signatures = collections.defaultdict(list)
    for r in records:
        toks = r['ak'].split()
        if toks:
            signatures[('initials', ''.join(t[0] for t in toks), r['nk'][:6])].append(r['index'])
        core = re.sub(r'\([^)]*\)|\[[^]]*\]', '', r['v']['name'])
        if key(core):
            signatures[('core', key(core))].append(r['index'])
    for k, inds in signatures.items():
        if len(inds) <= 250:
            for a, b in itertools.combinations(inds, 2):
                add(a, b)
    track_index = collections.defaultdict(list)
    for r in records:
        for t in r['tk']:
            if len(t) > 4 and t not in {'intro', 'outro', 'untitled', 'unknown', 'silence'}:
                track_index[t].append(r['index'])
    for t, inds in track_index.items():
        if 1 < len(inds) <= 45:
            for a, b in itertools.combinations(inds, 2):
                add(a, b)
    log('Exact and track blocking:', len(pairs))
    sources = {s: np.array([r['index'] for r in records if r['source'] == s], dtype=np.int32) for s in MAPPING}
    for field, topk, cutoff in [('nk', 18, .28), ('combined', 12, .30)]:
        texts = [r['nk'] if field == 'nk' else r['nk'] + '   ' + r['ak'] for r in records]
        vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, sublinear_tf=True, dtype=np.float32)
        mat = vectorizer.fit_transform(texts)
        for sa, sb in itertools.combinations(MAPPING, 2):
            for left, right in [(sources[sa], sources[sb]), (sources[sb], sources[sa])]:
                transposed = mat[right].T.tocsc()
                for start in range(0, len(left), 256):
                    batch = left[start:start + 256]
                    sim = (mat[batch] @ transposed).tocsr()
                    for j, a in enumerate(batch):
                        lo, hi = sim.indptr[j:j + 2]
                        vs, js = sim.data[lo:hi], sim.indices[lo:hi]
                        valid = np.flatnonzero(vs >= cutoff)
                        if len(valid) > topk:
                            valid = valid[np.argpartition(vs[valid], -topk)[-topk:]]
                        for z in valid:
                            add(int(a), int(right[js[z]]))
        log('Fuzzy blocking', field, len(pairs))
    pairs = sorted(pairs)
    write_csv('blocking/candidates.csv', ['id1', 'id2'], ((records[a]['rid'], records[b]['rid']) for a, b in pairs))
    return pairs


FEATURES = ['title', 'title_sort', 'title_subset', 'title_equal', 'artist', 'artist_equal',
            'track_jaccard', 'track_contain', 'track_dice', 'track_fuzzy', 'track_count_ratio', 'track_equal', 'track_both', 'track_nmin',
            'duration_close', 'duration_5', 'duration_30', 'duration_ratio', 'duration_both',
            'year_equal', 'year_delta', 'year_both', 'date_equal', 'date_specific_equal',
            'country_equal', 'country_conflict', 'country_both', 'title_length', 'artist_length',
            'title_word_dice', 'title_modifier_conflict', 'title_number_conflict', 'country_overlap', 'title_word_difference', 'source_pair']

EUROPE = {'United Kingdom of Great Britain and Northern Ireland', 'Ireland', 'Germany', 'France', 'Netherlands',
          'Italy', 'Spain', 'Sweden', 'Poland', 'Belgium', 'Greece', 'Finland', 'Portugal', 'Denmark', 'Switzerland',
          'Norway', 'Austria', 'Hungary', 'Czech Republic', 'Slovakia', 'Iceland', 'Luxembourg', 'Estonia', 'Latvia',
          'Lithuania', 'Slovenia', 'Croatia', 'Romania', 'Bulgaria'}


@functools.lru_cache(maxsize=200)
def market_set(country):
    country = COUNTRIES.get(country, country)
    if country == 'Europe':
        return EUROPE
    if country == 'Scandinavia':
        return {'Sweden', 'Denmark', 'Norway', 'Finland', 'Iceland'}
    if country == 'Benelux':
        return {'Belgium', 'Netherlands', 'Luxembourg'}
    if country == 'Australasia':
        return {'Australia', 'New Zealand'}
    if country == 'North America (inc Mexico)':
        return {'United States of America', 'Canada', 'Mexico'}
    if country == 'South America':
        return {'Chile', 'Argentina', 'Brazil', 'Peru', 'Colombia', 'Uruguay', 'Ecuador', 'Bolivia, Plurinational State of', 'Venezuela, Bolivarian Republic of'}
    if '&' in country or country.startswith(('USA,', 'UK,')):
        parts = re.split(r'\s*(?:&|,)\s*', country)
        out = set()
        for part in parts:
            if part:
                out.update(market_set(COUNTRIES.get(part, part)))
        return out
    return {country} if country else set()


def title_modifiers(tokens):
    groups = {'remixes': 'remix', 'mixes': 'remix', 'instrumentals': 'instrumental', 'demos': 'demo',
              'remastered': 'remaster', 'remasters': 'remaster', 'remastering': 'remaster'}
    vocab = {'live', 'remix', 'instrumental', 'karaoke', 'demo', 'unplugged', 'acoustic', 'deluxe', 'expanded', 'bonus', 'sampler', 'remaster'}
    return {groups.get(t, t) for t in tokens if groups.get(t, t) in vocab}


def features_for(a, b):
    an, bn = a['nk'], b['nk']
    title = fuzz.ratio(an, bn) / 100
    tsort = fuzz.token_sort_ratio(an, bn) / 100
    aset, bset = set(an.split()), set(bn.split())
    sub = len(aset & bset) / max(1, min(len(aset), len(bset)))
    ar = artist_similarity(a['ak'], b['ak'])
    at, bt = a['tk'], b['tk']
    tboth = bool(at and bt)
    inter = len(at & bt)
    nmin = min(len(at), len(bt))
    jacc = inter / max(1, len(at | bt))
    contain = inter / max(1, nmin)
    dice = 2 * inter / max(1, len(at) + len(bt))
    cratio = nmin / max(1, len(at), len(bt))
    tfuzzy = dice
    if tboth and (max(title, tsort) >= .44 and ar >= .44 or dice >= .25):
        if len(at) <= 100 and len(bt) <= 100:
            # Fuzzy, one-to-one alignment of titles, never reuse a track.
            aa, bb = list(sorted(at)), list(sorted(bt))
            sim = process.cdist(aa, bb, scorer=fuzz.ratio, dtype=np.uint8)
            ii, jj = linear_sum_assignment(-sim.astype(np.int16))
            vals = sim[ii, jj].astype(float) / 100
            vals[vals < .68] = 0
            tfuzzy = 2 * vals.sum() / max(1, len(at) + len(bt))
        else:
            tfuzzy = max(dice, fuzz.ratio(' '.join(sorted(at)), ' '.join(sorted(bt))) / 100)
    dboth = bool(a['dur'] and b['dur'])
    delta = abs(a['dur'] - b['dur']) if dboth else 1e6
    dratio = min(a['dur'], b['dur']) / max(1, a['dur'], b['dur']) if dboth else 0
    yboth = bool(a['year'] and b['year'])
    yd = min(30, abs(a['year'] - b['year'])) if yboth else 0
    da, db = a['v']['release-date'], b['v']['release-date']
    date_eq = bool(da and da == db)
    specific_eq = date_eq and not da.endswith('-01-01')
    cboth = bool(a['country'] and b['country'])
    ceq = cboth and a['country'] == b['country']
    source_pair = 0 if 'lastfm' not in (a['source'], b['source']) else (1 if 'discogs' in (a['source'], b['source']) else 2)
    return [title, tsort, sub, an == bn, ar, a['ak'] == b['ak'], jacc, contain, dice, tfuzzy,
            cratio, tboth and at == bt, tboth, nmin, math.exp(-delta / 45), delta <= 5, delta <= 30, dratio, dboth,
            yboth and yd == 0, yd, yboth, date_eq, specific_eq, ceq, cboth and not ceq, cboth,
            min(len(an), len(bn)), min(len(a['ak']), len(b['ak'])),
            2 * len(aset & bset) / max(1, len(aset) + len(bset)),
            len(title_modifiers(aset) ^ title_modifiers(bset)),
            bool({t for t in aset if t.isdigit()} and {t for t in bset if t.isdigit()} and
                 {t for t in aset if t.isdigit()} != {t for t in bset if t.isdigit()}),
            bool(market_set(a['country']) & market_set(b['country'])),
            len(aset ^ bset), source_pair]


def calculate_features(records, pairs):
    data = np.empty((len(pairs), len(FEATURES)), dtype=np.float32)
    for i, (a, b) in enumerate(pairs):
        data[i] = features_for(records[a], records[b])
        if i and i % 200000 == 0:
            log('Featured', i, '/', len(pairs))
    np.savez_compressed(WORK / 'features.npz', pairs=np.asarray(pairs, dtype=np.int32), features=data)
    log('Features complete', len(pairs))
    return data


def heuristic_scores(x):
    z = {name: x[:, i] for i, name in enumerate(FEATURES)}
    t = np.maximum(z['title'], z['title_sort'])
    a = z['artist']
    # Omitted words can be repaired as matching evidence, not invented output text.
    subset = ((z['title_subset'] >= .99) & (a >= .88) & (z['title_length'] >= 5)
              & (z['title_word_dice'] >= .65) & (z['title_word_difference'] <= 2)
              & (z['title_modifier_conflict'] == 0) & (z['title_number_conflict'] == 0))
    t = np.maximum(t, np.where(subset, .94, 0))
    tr = np.maximum(z['track_dice'], z['track_fuzzy'])
    # A substantial contained Last.fm tracklist can be incomplete rather than a different issue.
    tr = np.maximum(tr, np.where((z['source_pair'] > 0) & (z['track_nmin'] >= 4)
                    & (z['track_count_ratio'] >= .4), z['track_contain'] * .88, 0))
    score = -12.0 + 7.5 * t + 7.5 * a
    score += np.where(z['track_both'] > 0, 2.5 * (tr - .5) * np.minimum(1, z['track_nmin'] / 3), 0)
    score += .6 * (tr >= .97) * (z['track_nmin'] >= 3)
    score += .8 * z['duration_close'] + .4 * z['duration_5']
    score += 1.0 * z['year_equal'] + .6 * z['date_specific_equal'] + .7 * z['country_overlap']
    score -= 2.7 * z['country_conflict'] * (1 - z['country_overlap'])
    score -= np.minimum(6.0, z['year_delta'] * 1.05) * z['year_both']
    score -= np.where(z['duration_both'] > 0, np.clip((.88 - z['duration_ratio']) * 3.0, 0, 2.0), 0)
    score -= np.where(z['track_both'] > 0, np.maximum(0, .6 - tr) * 9.0, 0)
    score -= np.minimum(3, z['title_modifier_conflict']) * np.where(tr > .85, .6, 1.5)
    score -= z['title_number_conflict'] * np.where(tr > .90, .5, 2.0)
    # One coinciding initial is not evidence of a shared artist.
    score -= np.maximum(0, .88 - a) * np.where(tr < .75, 15, 6)
    score -= np.maximum(0, .65 - t) * 8 * (tr < .8)
    return 1 / (1 + np.exp(-np.clip(score.astype(np.float64), -35, 35)))


def contextual_scores(records, pairs, scores):
    """Penalize an issue when another issue has materially stronger evidence."""
    logits = np.log(np.clip(scores, 1e-12, 1 - 1e-12) / np.clip(1 - scores, 1e-12, 1))
    best = collections.defaultdict(lambda: -100.)
    for (a, b), value in zip(pairs, logits):
        best[a, records[b]['source']] = max(best[a, records[b]['source']], value)
        best[b, records[a]['source']] = max(best[b, records[a]['source']], value)
    adjusted = np.empty(len(pairs), dtype=np.float64)
    for i, ((a, b), value) in enumerate(zip(pairs, logits)):
        rival = max(best[a, records[b]['source']], best[b, records[a]['source']])
        adjusted[i] = value - 1.15 * max(0, rival - value - 1.0)
    return 1 / (1 + np.exp(-np.clip(adjusted, -35, 35)))


def maximum_weight_links(edges):
    """Bipartite maximum-weight assignment with a free unmatched option."""
    if not edges:
        return []
    neighbors = collections.defaultdict(set)
    weights = {}
    for a, b, w in edges:
        u, v = (0, a), (1, b)
        neighbors[u].add(v)
        neighbors[v].add(u)
        weights[a, b] = max(w, weights.get((a, b), -1e9))
    seen, chosen = set(), []
    for node in sorted(neighbors):
        if node in seen:
            continue
        stack, component = [node], []
        seen.add(node)
        while stack:
            u = stack.pop()
            component.append(u)
            for v in neighbors[u]:
                if v not in seen:
                    seen.add(v)
                    stack.append(v)
        left = sorted(u[1] for u in component if u[0] == 0)
        right = sorted(u[1] for u in component if u[0] == 1)
        li, ri = {u: i for i, u in enumerate(left)}, {v: i for i, v in enumerate(right)}
        matrix = np.zeros((len(left), len(right) + len(left)), dtype=np.float64)
        matrix[:, :len(right)] = -1e6
        for a in left:
            for _, b in neighbors[0, a]:
                matrix[li[a], ri[b]] = weights[a, b]
        ii, jj = linear_sum_assignment(matrix, maximize=True)
        for i, j in zip(ii, jj):
            if j < len(right) and matrix[i, j] > 0:
                chosen.append((left[i], right[j]))
    return chosen


def refine(records, pairs, scores, decisions):
    n = len(records)
    parent = list(range(n))
    members = {i: [i] for i in range(n)}
    lookup = {p: float(s) for p, s in zip(pairs, scores)}
    def weight(s):
        s = min(1 - 1e-12, max(1e-12, s))
        return math.log(s / (1 - s)) - math.log(.80 / .20) + .01
    # Releases with date/country information are linked before the less specific Last.fm records.
    dm_edges = [(a, b, weight(float(s))) for (a, b), s, d in zip(pairs, scores, decisions)
                if d and records[a]['source'] == 'discogs' and records[b]['source'] == 'musicbrainz']
    for a, b in maximum_weight_links(dm_edges):
        parent[b] = a
        members[a].append(b)
        del members[b]
    lf_options = collections.defaultdict(dict)
    for (a, b), s, d in zip(pairs, scores, decisions):
        if not d:
            continue
        if records[a]['source'] == 'lastfm':
            lf, other = a, b
        elif records[b]['source'] == 'lastfm':
            lf, other = b, a
        else:
            continue
        lf_options[lf, parent[other]][other] = float(s)
    lf_edges = []
    for (lf, entity), supports in lf_options.items():
        all_scores = [lookup.get((min(lf, m), max(lf, m)), 0) for m in members[entity]]
        if min(all_scores) < .22:
            continue
        ws = sorted((weight(s) for s in supports.values()), reverse=True)
        # Two agreeing source edges support a cluster, but do not double its reward.
        w = ws[0] + (.35 * ws[1] if len(ws) > 1 else 0)
        lf_edges.append((lf, entity, w))
    for lf, entity in maximum_weight_links(lf_edges):
        parent[lf] = entity
        members[entity].append(lf)
        del members[lf]
    clusters = sorted((sorted(v) for v in members.values()), key=lambda v: min(v))
    accepted = [(a, b, float(s)) for (a, b), s, d in zip(pairs, scores, decisions) if d and parent[a] == parent[b]]
    write_csv('matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
              ((records[a]['rid'], records[b]['rid'], f'{float(s):.8f}', int(d)) for (a, b), s, d in zip(pairs, scores, decisions)))
    write_csv('correspondences.csv', ['id1', 'id2', 'score'],
              ((records[a]['rid'], records[b]['rid'], f'{s:.8f}') for a, b, s in accepted))
    log('Accepted edges', len(accepted), 'clusters', len(clusters), 'sizes', dict(collections.Counter(map(len, clusters))))
    return clusters


def choose_duration(available, ranking):
    chosen = min(available, key=lambda r: ranking.index(r['source']))
    counts = {r['rid']: sum(abs(r['dur'] - q['dur']) <= 5 for q in available) for r in available}
    if max(counts.values()) >= 2:
        return max(available, key=lambda r: (counts[r['rid']], -ranking.index(r['source'])))
    by_source = {r['source']: r for r in available}
    if 'discogs' in by_source and 'musicbrainz' in by_source:
        d, m = by_source['discogs'], by_source['musicbrainz']
        nd, nm = len(d['tracks']), len(m['tracks'])
        # Some MusicBrainz totals cover only one disc although the list covers the set.
        if nd and nm and min(nd, nm) / max(nd, nm) >= .8 and m['dur'] < .67 * d['dur']:
            avg_d, avg_m = d['dur'] / nd, m['dur'] / nm
            if 100 <= avg_d <= 650 and (avg_m < 180 or nm >= 18 or .40 <= m['dur'] / d['dur'] <= .61):
                chosen = d
    return chosen


def fuse(records, clusters):
    fused, memberships, provenance = [], [], []
    priorities = {
        'name': ['discogs', 'musicbrainz', 'lastfm'],
        'artist': ['discogs', 'musicbrainz', 'lastfm'],
        'release-date': ['musicbrainz', 'discogs', 'lastfm'],
        'release-country': ['musicbrainz', 'discogs', 'lastfm'],
        'duration': ['musicbrainz', 'discogs', 'lastfm'],
        'tracks': ['musicbrainz', 'discogs', 'lastfm'],
        'label': ['discogs', 'musicbrainz', 'lastfm'],
        'genre': ['discogs', 'musicbrainz', 'lastfm'],
    }
    for inds in clusters:
        rows = [records[i] for i in inds]
        cid = 'release_' + min(r['rid'] for r in rows)
        vals = {'id': min(rows, key=lambda r: (['discogs', 'musicbrainz', 'lastfm'].index(r['source']), r['rid']))['rid']}
        provenance.append([cid, 'id', vals['id']])
        for attr in ATTRS:
            if attr == 'id':
                continue
            available = [r for r in rows if r['v'][attr]]
            if not available:
                vals[attr] = ''
                continue
            ranking = priorities[attr]
            chosen = min(available, key=lambda r: ranking.index(r['source']))
            if attr == 'release-date':
                specific = [r for r in available if not r['v'][attr].endswith('-01-01')]
                if specific:
                    chosen = min(specific, key=lambda r: ranking.index(r['source']))
            if attr == 'duration':
                chosen = choose_duration(available, ranking)
            vals[attr] = chosen['v'][attr]
            provenance.append([cid, attr, '|'.join(r['rid'] for r in available if r['v'][attr] == vals[attr])])
        fused.append([cid] + [vals[a] for a in ATTRS])
        memberships.extend([r['rid'], r['source'], cid] for r in rows)
    write_csv('membership.csv', ['record_id', 'source', 'cluster_id'], memberships)
    write_csv('fused.csv', ['_id'] + ATTRS, fused)
    write_csv('fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reuse-features', action='store_true')
    args = parser.parse_args()
    records = load_normalize()
    if args.reuse_features:
        saved = np.load(WORK / 'features.npz')
        pairs = list(map(tuple, saved['pairs'].tolist()))
        features = saved['features']
        write_csv('blocking/candidates.csv', ['id1', 'id2'], ((records[a]['rid'], records[b]['rid']) for a, b in pairs))
    else:
        pairs = block(records)
        features = calculate_features(records, pairs)
    scores = contextual_scores(records, pairs, heuristic_scores(features))
    decisions = scores >= .80
    clusters = refine(records, pairs, scores, decisions)
    fuse(records, clusters)
    with (OUT / 'correspondences.csv').open() as f:
        accepted_count = sum(1 for _ in csv.DictReader(f))
    stats = {'source_rows': dict(collections.Counter(r['source'] for r in records)),
             'normalization_rows': len(records), 'membership_rows': len(records),
             'candidates': len(pairs), 'scored_pairs': len(pairs), 'pair_decisions': int(decisions.sum()),
             'accepted_edges': accepted_count, 'clusters': len(clusters),
             'cluster_sizes': dict(collections.Counter(map(len, clusters))),
             'max_cluster_size': max(map(len, clusters)),
             'clusters_with_same_source_duplicates': sum(len({records[i]['source'] for i in inds}) < len(inds) for inds in clusters),
             'matched_records_by_source': dict(collections.Counter(records[i]['source'] for inds in clusters if len(inds) > 1 for i in inds))}
    (WORK / 'statistics.json').write_text(json.dumps(stats, indent=2) + '\n')
    # The method document is versioned with the implementation and regenerated as well.
    os.replace(_report_tmp(), OUT / 'report.md')
    log('Finished', stats)


def _report_tmp():
    path = OUT / 'report.md.tmp'
    text = (WORK / 'method.md').read_text()
    text += '\n## Final run counts\n\n```json\n' + (WORK / 'statistics.json').read_text().strip() + '\n```\n'
    path.write_text(text)
    return path


if __name__ == '__main__':
    main()
