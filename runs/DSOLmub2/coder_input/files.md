The files of workspace/work/ and workspace/submission/ as the run left them (24 files; pylibs/, bin/ and __pycache__/ left out). 14 files follow in full, each line with its number; then one line of facts per other file (10).
<<<FILE work/rebuild.sh (4 lines)>>>
   1 #!/bin/sh
   2 set -eu
   3 ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
   4 exec /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py" --reuse-features
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (74 lines)>>>
   1 #!/usr/bin/env python3
   2 """Inspect input-only pair evidence; no independent reference labels."""
   3 import argparse
   4 import collections
   5 import csv
   6 import importlib.util
   7 import json
   8 from pathlib import Path
   9 import random
  10 import sys
  11 import numpy as np
  12 
  13 ROOT = Path(__file__).resolve().parent.parent
  14 spec = importlib.util.spec_from_file_location('pipeline', ROOT / 'work/pipeline.py')
  15 p = importlib.util.module_from_spec(spec)
  16 spec.loader.exec_module(p)
  17 
  18 
  19 def load_records():
  20     records = []
  21     for source in p.MAPPING:
  22         for row in csv.DictReader((ROOT / f'submission/normalization/{source}.csv').open()):
  23             records.append({'rid': row.pop('record_id'), 'source': source, 'v': row})
  24     return records
  25 
  26 
  27 def main():
  28     parser = argparse.ArgumentParser()
  29     parser.add_argument('--bin', type=float, nargs=2, default=[0, 1])
  30     parser.add_argument('--n', type=int, default=30)
  31     parser.add_argument('--source', choices=['all', 'dm', 'dl', 'ml'], default='all')
  32     parser.add_argument('--missing-tracks', action='store_true')
  33     parser.add_argument('--seed', type=int, default=42)
  34     parser.add_argument('--best-only', action='store_true')
  35     args = parser.parse_args()
  36     recs = load_records()
  37     data = np.load(ROOT / 'work/features.npz')
  38     pairs, x = data['pairs'], data['features']
  39     scores = p.heuristic_scores(x)
  40     z = {f: x[:, i] for i, f in enumerate(p.FEATURES)}
  41     mask = (scores >= args.bin[0]) & (scores < args.bin[1])
  42     if args.source != 'all':
  43         mask &= z['source_pair'] == {'dm': 0, 'dl': 1, 'ml': 2}[args.source]
  44     if args.missing_tracks:
  45         mask &= z['track_both'] == 0
  46     if args.best_only:
  47         best = {}
  48         for i, (a, b) in enumerate(pairs):
  49             for rid, src in [(a, recs[b]['source']), (b, recs[a]['source'])]:
  50                 if (rid, src) not in best or scores[i] > scores[best[rid, src]]:
  51                     best[rid, src] = i
  52         bm = np.zeros(len(pairs), dtype=bool)
  53         bm[list(best.values())] = True
  54         mask &= bm
  55     inds = np.flatnonzero(mask).tolist()
  56     print('Eligible', len(inds))
  57     random.Random(args.seed).shuffle(inds)
  58     for i in inds[:args.n]:
  59         a, b = pairs[i]
  60         print('\nPAIR', i, recs[a]['rid'], recs[b]['rid'], 'SCORE', round(float(scores[i]), 4))
  61         for j in [a, b]:
  62             v = recs[j]['v']
  63             print(recs[j]['source'], '|', v['name'], '|', v['artist'], '|', v['release-date'], '|', v['release-country'], '|', v['duration'])
  64             tracks = json.loads(v['tracks'] or '[]')
  65             print('TRACKS',len(tracks),tracks[:25])
  66         print('FEATURES', {f: round(float(z[f][i]), 3) for f in p.FEATURES if f not in ['title_length', 'artist_length', 'source_pair']})
  67     print('\nSCORE DISTRIBUTION')
  68     for sp in [0, 1, 2]:
  69         smask = z['source_pair'] == sp
  70         print(sp, np.histogram(scores[smask], bins=[0, .1, .3, .5, .7, .8, .9, .95, .99, 1])[0].tolist())
  71 
  72 
  73 if __name__ == '__main__':
  74     main()
<<<END FILE work/audit.py>>>
<<<FILE work/pipeline.py (650 lines)>>>
   1 #!/usr/bin/env python3
   2 """Deterministic, release-level integration of the supplied music tables."""
   3 import argparse
   4 import ast
   5 import collections
   6 import csv
   7 import datetime as dt
   8 import functools
   9 import html
  10 import itertools
  11 import json
  12 import math
  13 import os
  14 from pathlib import Path
  15 import re
  16 import sys
  17 import time
  18 import unicodedata
  19 
  20 sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
  21 import ftfy
  22 import numpy as np
  23 from rapidfuzz import fuzz, process
  24 from scipy.optimize import linear_sum_assignment
  25 from sklearn.feature_extraction.text import TfidfVectorizer
  26 from unidecode import unidecode
  27 
  28 ROOT = Path(__file__).resolve().parent.parent
  29 OUT = ROOT / 'submission'
  30 WORK = ROOT / 'work'
  31 ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
  32 MAPPING = {
  33     'discogs': dict(zip(['rec_uid', 'title_str', 'performer', 'pub_dt', 'origin_loc', 'duration', 'imprint', 'category', 'tracks_track-name'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'label', 'genre', 'tracks'])),
  34     'lastfm': dict(zip(['item_code', 'album_title', 'band', 'album_length', 'tracks_track-name'], ['id', 'name', 'artist', 'duration', 'tracks'])),
  35     'musicbrainz': dict(zip(['Attribute_1', 'Attribute_2', 'Attribute_3', 'Attribute_4', 'Attribute_5', 'Attribute_6', 'Attribute_9'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'tracks'])),
  36 }
  37 COUNTRIES = {
  38     'UK': 'United Kingdom of Great Britain and Northern Ireland', 'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
  39     'US': 'United States of America', 'USA': 'United States of America', 'United States': 'United States of America',
  40     'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of",
  41     'Bolivia': 'Bolivia, Plurinational State of', 'Venezuela': 'Venezuela, Bolivarian Republic of',
  42     'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Taiwan': 'Taiwan, Province of China',
  43     'Macedonia': 'Macedonia, the former Yugoslav Republic of', 'Reunion': 'Réunion',
  44 }
  45 GENRES = {'Electronic': 'Electronic / Dance', 'Hip Hop': 'Hip Hop / Rap', 'Funk / Soul': 'R&B / Soul',
  46           'Reggae': 'Reggae / Dub', 'Folk, World, & Country': 'Folk', 'Stage & Screen': 'Soundtrack / Score',
  47           'Non-Music': 'Experimental / Avant-Garde', 'Latin': 'World Music', 'Brass & Military': 'World Music',
  48           "Children's": 'Pop'}
  49 VALID_GENRES = {r['Genre Name'] for r in csv.DictReader((ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
  50 
  51 
  52 def log(*args):
  53     print(time.strftime('%H:%M:%S'), *args, flush=True)
  54 
  55 
  56 def write_csv(rel, fields, rows):
  57     path = OUT / rel
  58     path.parent.mkdir(parents=True, exist_ok=True)
  59     tmp = path.with_name(path.name + '.tmp')
  60     with tmp.open('w', newline='', encoding='utf-8') as f:
  61         w = csv.writer(f)
  62         w.writerow(fields)
  63         w.writerows(rows)
  64     os.replace(tmp, path)
  65 
  66 
  67 @functools.lru_cache(maxsize=300000)
  68 def clean(text):
  69     return re.sub(r'\s+', ' ', html.unescape(ftfy.fix_text(str(text or '')))).strip()
  70 
  71 
  72 @functools.lru_cache(maxsize=300000)
  73 def key(text):
  74     text = unidecode(clean(text)).lower().replace('&', ' and ')
  75     text = re.sub(r"['’`]", '', text)
  76     return ' '.join(re.findall(r'[a-z0-9]+', text))
  77 
  78 
  79 def artist_clean(text, source):
  80     text = clean(text)
  81     text = re.sub(r'\s*\(\d+\)(?=\s*(?:\||$))', '', text)
  82     if source == 'musicbrainz':
  83         text = re.sub(r'\s*(?:\(and others\)|feat\.)\s*$', '', text, flags=re.I)
  84     if source == 'musicbrainz' and text.count(',') == 1:
  85         a, b = (x.strip() for x in text.split(','))
  86         if b.lower() in ('the', 'a', 'an') or (len(b.split()) <= 2 and not re.search(r'\b(and|feat|with|orchestra|band|trio)\b', b, re.I)):
  87             text = b + ' ' + a
  88     return text
  89 
  90 
  91 def date_clean(text):
  92     text = clean(text)
  93     if not text:
  94         return ''
  95     try:
  96         parts = [int(x) for x in text.split('-')]
  97         if not 1900 <= parts[0] <= 2016:
  98             return ''
  99         while len(parts) < 3:
 100             parts.append(1)
 101         parts[1:] = [max(1, x) for x in parts[1:]]
 102         return dt.date(*parts).isoformat()
 103     except (ValueError, TypeError):
 104         return ''
 105 
 106 
 107 def duration_clean(text):
 108     try:
 109         value = round(float(text))
 110         return str(value) if 0 < value <= 86400 else ''
 111     except (TypeError, ValueError):
 112         return ''
 113 
 114 
 115 def title_clean(text, artist, source):
 116     text = clean(text)
 117     if source == 'musicbrainz':
 118         text = re.sub(r'\s*\((?:orig\.|album|release)\)\s*$', '', text, flags=re.I)
 119     if source == 'lastfm':
 120         text = re.sub(r'^(?:\[explicit\]|\*popular\*|-\s*new\s*-|album\s*:)\s*', '', text, flags=re.I)
 121         if ' - ' in text:
 122             pre, post = text.split(' - ', 1)
 123             if key(pre) == key(artist):
 124                 text = post.strip()
 125     return text
 126 
 127 
 128 def parse_tracks(text):
 129     try:
 130         tracks = ast.literal_eval(text)
 131         if not isinstance(tracks, list):
 132             return []
 133         return list(dict.fromkeys(clean(t) for t in tracks if isinstance(t, str) and clean(t)))
 134     except (ValueError, SyntaxError):
 135         return []
 136 
 137 
 138 @functools.lru_cache(maxsize=150000)
 139 def artist_tokens(text):
 140     return tuple(key(text).split())
 141 
 142 
 143 @functools.lru_cache(maxsize=300000)
 144 def artist_similarity(a, b):
 145     if not a or not b:
 146         return 0.
 147     if a == b or a.replace(' ', '') == b.replace(' ', ''):
 148         return 1.
 149     at, bt = a.split(), b.split()
 150     exact = max(fuzz.ratio(a, b), fuzz.token_sort_ratio(a, b)) / 100
 151     a2 = ' '.join(t for t in at if t not in {'the', 'and', 'feat', 'featuring', 'presents', 'vs'})
 152     b2 = ' '.join(t for t in bt if t not in {'the', 'and', 'feat', 'featuring', 'presents', 'vs'})
 153     if a2 and b2:
 154         exact = max(exact, fuzz.token_sort_ratio(a2, b2) / 100)
 155     # Abbreviated tokens are aligned without assuming a surname order.
 156     if len(at) > len(bt):
 157         at, bt = bt, at
 158     if len(at) <= 12 and len(bt) <= 16:
 159         sims = np.zeros((len(at), len(bt)))
 160         for i, x in enumerate(at):
 161             for j, y in enumerate(bt):
 162                 if x == y:
 163                     sims[i, j] = 1.
 164                 elif min(len(x), len(y)) == 1 and x[0] == y[0]:
 165                     sims[i, j] = .94
 166                 elif min(len(x), len(y)) >= 3:
 167                     z = fuzz.ratio(x, y) / 100
 168                     if z >= .72:
 169                         sims[i, j] = z
 170         ii, jj = linear_sum_assignment(-sims)
 171         matched = float(sims[ii, jj].sum())
 172         coverage = matched / max(len(at), len(bt))
 173         if matched >= len(at) * .9 and len(at) < len(bt):
 174             # Last.fm sometimes omits the end of a multi-part artist credit.
 175             coverage = max(coverage, .89 if len(at) >= 2 else .78)
 176         exact = max(exact, coverage)
 177     informative = any(len(x) >= 2 and len(y) >= 2 and fuzz.ratio(x, y) >= 82 for x in at for y in bt)
 178     if not informative:
 179         exact = min(exact, .74)
 180     return min(exact, 1.)
 181 
 182 
 183 def load_normalize():
 184     records = []
 185     for source, mapping in MAPPING.items():
 186         rows = list(csv.DictReader((ROOT / f'task/input/data/{source}.csv').open()))
 187         for raw in rows:
 188             vals = {a: '' for a in ATTRS}
 189             for c, a in mapping.items():
 190                 vals[a] = raw[c]
 191             vals['artist'] = artist_clean(vals['artist'], source)
 192             vals['name'] = title_clean(vals['name'], vals['artist'], source)
 193             vals['release-date'] = date_clean(vals['release-date'])
 194             vals['release-country'] = COUNTRIES.get(clean(vals['release-country']), clean(vals['release-country']))
 195             vals['duration'] = duration_clean(vals['duration'])
 196             vals['label'] = '|'.join(dict.fromkeys(clean(x) for x in vals['label'].split('|') if clean(x)))
 197             genres = [GENRES.get(x, x) for x in vals['genre'].split('|')]
 198             vals['genre'] = next((x for x in genres if x in VALID_GENRES), '')
 199             tracks = parse_tracks(vals['tracks'])
 200             vals['tracks'] = json.dumps(tracks, ensure_ascii=False) if tracks else ''
 201             records.append({'source': source, 'raw': raw, 'v': vals, 'tracks': tracks})
 202     for i, r in enumerate(records):
 203         v = r['v']
 204         r.update(index=i, rid=v['id'], nk=key(v['name']), ak=key(v['artist']),
 205                  tk={key(t) for t in r['tracks'] if key(t)}, dur=int(v['duration'] or 0),
 206                  year=int(v['release-date'][:4] or 0), country=v['release-country'])
 207     # A dictionary of unabridged artist credits is derived only from input records.
 208     title_artists = collections.defaultdict(set)
 209     for r in records:
 210         if r['source'] != 'lastfm':
 211             title_artists[r['nk']].add(r['v']['artist'])
 212     expanded = 0
 213     alias_votes = collections.defaultdict(collections.Counter)
 214     for r in records:
 215         if r['source'] != 'lastfm':
 216             continue
 217         options = title_artists.get(r['nk'], ())
 218         ranked = sorted(((artist_similarity(r['ak'], key(a)), a) for a in options), reverse=True)
 219         if ranked and ranked[0][0] >= .88:
 220             best = ranked[0]
 221             alternatives = [s for s, a in ranked[1:] if key(a) != key(best[1])]
 222             if not alternatives or best[0] - alternatives[0] >= .075:
 223                 alias_votes[r['ak']][best[1]] += 1
 224                 if r['ak'] != key(best[1]):
 225                     r['original_ak'] = r['ak']
 226                     r['v']['artist'] = best[1]
 227                     r['ak'] = key(best[1])
 228                     expanded += 1
 229     for r in records:
 230         if r['source'] != 'lastfm' or 'original_ak' in r:
 231             continue
 232         votes = alias_votes.get(r['ak'], {})
 233         if votes and len({key(a) for a in votes}) == 1:
 234             canonical = max(votes, key=lambda a: (votes[a], len(a), a))
 235             if r['ak'] != key(canonical):
 236                 r['original_ak'] = r['ak']
 237                 r['v']['artist'] = canonical
 238                 r['ak'] = key(canonical)
 239                 expanded += 1
 240     log('Normalized', len(records), 'records; expanded artist credits:', expanded)
 241     write_csv('sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
 242               ((s, c, 'music_release', a, '1.0') for s, m in MAPPING.items() for c, a in m.items()))
 243     for source in MAPPING:
 244         write_csv(f'normalization/{source}.csv', ['record_id'] + ATTRS,
 245                   ([r['rid']] + [r['v'][a] for a in ATTRS] for r in records if r['source'] == source))
 246     return records
 247 
 248 
 249 def block(records):
 250     pairs = set()
 251     def add(a, b):
 252         if a != b and records[a]['source'] != records[b]['source']:
 253             pairs.add((min(a, b), max(a, b)))
 254     for field in ['nk', 'ak']:
 255         index = collections.defaultdict(list)
 256         for r in records:
 257             if r[field]:
 258                 index[r[field]].append(r['index'])
 259         for k, inds in index.items():
 260             if field == 'ak' and (k in {'various', 'various artists', 'unknown artist'} or len(inds) > 180):
 261                 continue
 262             for a, b in itertools.combinations(inds, 2):
 263                 add(a, b)
 264     # Release-title cores and artist-initial signatures retain edition variants.
 265     signatures = collections.defaultdict(list)
 266     for r in records:
 267         toks = r['ak'].split()
 268         if toks:
 269             signatures[('initials', ''.join(t[0] for t in toks), r['nk'][:6])].append(r['index'])
 270         core = re.sub(r'\([^)]*\)|\[[^]]*\]', '', r['v']['name'])
 271         if key(core):
 272             signatures[('core', key(core))].append(r['index'])
 273     for k, inds in signatures.items():
 274         if len(inds) <= 250:
 275             for a, b in itertools.combinations(inds, 2):
 276                 add(a, b)
 277     track_index = collections.defaultdict(list)
 278     for r in records:
 279         for t in r['tk']:
 280             if len(t) > 4 and t not in {'intro', 'outro', 'untitled', 'unknown', 'silence'}:
 281                 track_index[t].append(r['index'])
 282     for t, inds in track_index.items():
 283         if 1 < len(inds) <= 45:
 284             for a, b in itertools.combinations(inds, 2):
 285                 add(a, b)
 286     log('Exact and track blocking:', len(pairs))
 287     sources = {s: np.array([r['index'] for r in records if r['source'] == s], dtype=np.int32) for s in MAPPING}
 288     for field, topk, cutoff in [('nk', 18, .28), ('combined', 12, .30)]:
 289         texts = [r['nk'] if field == 'nk' else r['nk'] + '   ' + r['ak'] for r in records]
 290         vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, sublinear_tf=True, dtype=np.float32)
 291         mat = vectorizer.fit_transform(texts)
 292         for sa, sb in itertools.combinations(MAPPING, 2):
 293             for left, right in [(sources[sa], sources[sb]), (sources[sb], sources[sa])]:
 294                 transposed = mat[right].T.tocsc()
 295                 for start in range(0, len(left), 256):
 296                     batch = left[start:start + 256]
 297                     sim = (mat[batch] @ transposed).tocsr()
 298                     for j, a in enumerate(batch):
 299                         lo, hi = sim.indptr[j:j + 2]
 300                         vs, js = sim.data[lo:hi], sim.indices[lo:hi]
 301                         valid = np.flatnonzero(vs >= cutoff)
 302                         if len(valid) > topk:
 303                             valid = valid[np.argpartition(vs[valid], -topk)[-topk:]]
 304                         for z in valid:
 305                             add(int(a), int(right[js[z]]))
 306         log('Fuzzy blocking', field, len(pairs))
 307     pairs = sorted(pairs)
 308     write_csv('blocking/candidates.csv', ['id1', 'id2'], ((records[a]['rid'], records[b]['rid']) for a, b in pairs))
 309     return pairs
 310 
 311 
 312 FEATURES = ['title', 'title_sort', 'title_subset', 'title_equal', 'artist', 'artist_equal',
 313             'track_jaccard', 'track_contain', 'track_dice', 'track_fuzzy', 'track_count_ratio', 'track_equal', 'track_both', 'track_nmin',
 314             'duration_close', 'duration_5', 'duration_30', 'duration_ratio', 'duration_both',
 315             'year_equal', 'year_delta', 'year_both', 'date_equal', 'date_specific_equal',
 316             'country_equal', 'country_conflict', 'country_both', 'title_length', 'artist_length',
 317             'title_word_dice', 'title_modifier_conflict', 'title_number_conflict', 'country_overlap', 'title_word_difference', 'source_pair']
 318 
 319 EUROPE = {'United Kingdom of Great Britain and Northern Ireland', 'Ireland', 'Germany', 'France', 'Netherlands',
 320           'Italy', 'Spain', 'Sweden', 'Poland', 'Belgium', 'Greece', 'Finland', 'Portugal', 'Denmark', 'Switzerland',
 321           'Norway', 'Austria', 'Hungary', 'Czech Republic', 'Slovakia', 'Iceland', 'Luxembourg', 'Estonia', 'Latvia',
 322           'Lithuania', 'Slovenia', 'Croatia', 'Romania', 'Bulgaria'}
 323 
 324 
 325 @functools.lru_cache(maxsize=200)
 326 def market_set(country):
 327     country = COUNTRIES.get(country, country)
 328     if country == 'Europe':
 329         return EUROPE
 330     if country == 'Scandinavia':
 331         return {'Sweden', 'Denmark', 'Norway', 'Finland', 'Iceland'}
 332     if country == 'Benelux':
 333         return {'Belgium', 'Netherlands', 'Luxembourg'}
 334     if country == 'Australasia':
 335         return {'Australia', 'New Zealand'}
 336     if country == 'North America (inc Mexico)':
 337         return {'United States of America', 'Canada', 'Mexico'}
 338     if country == 'South America':
 339         return {'Chile', 'Argentina', 'Brazil', 'Peru', 'Colombia', 'Uruguay', 'Ecuador', 'Bolivia, Plurinational State of', 'Venezuela, Bolivarian Republic of'}
 340     if '&' in country or country.startswith(('USA,', 'UK,')):
 341         parts = re.split(r'\s*(?:&|,)\s*', country)
 342         out = set()
 343         for part in parts:
 344             if part:
 345                 out.update(market_set(COUNTRIES.get(part, part)))
 346         return out
 347     return {country} if country else set()
 348 
 349 
 350 def title_modifiers(tokens):
 351     groups = {'remixes': 'remix', 'mixes': 'remix', 'instrumentals': 'instrumental', 'demos': 'demo',
 352               'remastered': 'remaster', 'remasters': 'remaster', 'remastering': 'remaster'}
 353     vocab = {'live', 'remix', 'instrumental', 'karaoke', 'demo', 'unplugged', 'acoustic', 'deluxe', 'expanded', 'bonus', 'sampler', 'remaster'}
 354     return {groups.get(t, t) for t in tokens if groups.get(t, t) in vocab}
 355 
 356 
 357 def features_for(a, b):
 358     an, bn = a['nk'], b['nk']
 359     title = fuzz.ratio(an, bn) / 100
 360     tsort = fuzz.token_sort_ratio(an, bn) / 100
 361     aset, bset = set(an.split()), set(bn.split())
 362     sub = len(aset & bset) / max(1, min(len(aset), len(bset)))
 363     ar = artist_similarity(a['ak'], b['ak'])
 364     at, bt = a['tk'], b['tk']
 365     tboth = bool(at and bt)
 366     inter = len(at & bt)
 367     nmin = min(len(at), len(bt))
 368     jacc = inter / max(1, len(at | bt))
 369     contain = inter / max(1, nmin)
 370     dice = 2 * inter / max(1, len(at) + len(bt))
 371     cratio = nmin / max(1, len(at), len(bt))
 372     tfuzzy = dice
 373     if tboth and (max(title, tsort) >= .44 and ar >= .44 or dice >= .25):
 374         if len(at) <= 100 and len(bt) <= 100:
 375             # Fuzzy, one-to-one alignment of titles, never reuse a track.
 376             aa, bb = list(sorted(at)), list(sorted(bt))
 377             sim = process.cdist(aa, bb, scorer=fuzz.ratio, dtype=np.uint8)
 378             ii, jj = linear_sum_assignment(-sim.astype(np.int16))
 379             vals = sim[ii, jj].astype(float) / 100
 380             vals[vals < .68] = 0
 381             tfuzzy = 2 * vals.sum() / max(1, len(at) + len(bt))
 382         else:
 383             tfuzzy = max(dice, fuzz.ratio(' '.join(sorted(at)), ' '.join(sorted(bt))) / 100)
 384     dboth = bool(a['dur'] and b['dur'])
 385     delta = abs(a['dur'] - b['dur']) if dboth else 1e6
 386     dratio = min(a['dur'], b['dur']) / max(1, a['dur'], b['dur']) if dboth else 0
 387     yboth = bool(a['year'] and b['year'])
 388     yd = min(30, abs(a['year'] - b['year'])) if yboth else 0
 389     da, db = a['v']['release-date'], b['v']['release-date']
 390     date_eq = bool(da and da == db)
 391     specific_eq = date_eq and not da.endswith('-01-01')
 392     cboth = bool(a['country'] and b['country'])
 393     ceq = cboth and a['country'] == b['country']
 394     source_pair = 0 if 'lastfm' not in (a['source'], b['source']) else (1 if 'discogs' in (a['source'], b['source']) else 2)
 395     return [title, tsort, sub, an == bn, ar, a['ak'] == b['ak'], jacc, contain, dice, tfuzzy,
 396             cratio, tboth and at == bt, tboth, nmin, math.exp(-delta / 45), delta <= 5, delta <= 30, dratio, dboth,
 397             yboth and yd == 0, yd, yboth, date_eq, specific_eq, ceq, cboth and not ceq, cboth,
 398             min(len(an), len(bn)), min(len(a['ak']), len(b['ak'])),
 399             2 * len(aset & bset) / max(1, len(aset) + len(bset)),
 400             len(title_modifiers(aset) ^ title_modifiers(bset)),
 401             bool({t for t in aset if t.isdigit()} and {t for t in bset if t.isdigit()} and
 402                  {t for t in aset if t.isdigit()} != {t for t in bset if t.isdigit()}),
 403             bool(market_set(a['country']) & market_set(b['country'])),
 404             len(aset ^ bset), source_pair]
 405 
 406 
 407 def calculate_features(records, pairs):
 408     data = np.empty((len(pairs), len(FEATURES)), dtype=np.float32)
 409     for i, (a, b) in enumerate(pairs):
 410         data[i] = features_for(records[a], records[b])
 411         if i and i % 200000 == 0:
 412             log('Featured', i, '/', len(pairs))
 413     np.savez_compressed(WORK / 'features.npz', pairs=np.asarray(pairs, dtype=np.int32), features=data)
 414     log('Features complete', len(pairs))
 415     return data
 416 
 417 
 418 def heuristic_scores(x):
 419     z = {name: x[:, i] for i, name in enumerate(FEATURES)}
 420     t = np.maximum(z['title'], z['title_sort'])
 421     a = z['artist']
 422     # Omitted words can be repaired as matching evidence, not invented output text.
 423     subset = ((z['title_subset'] >= .99) & (a >= .88) & (z['title_length'] >= 5)
 424               & (z['title_word_dice'] >= .65) & (z['title_word_difference'] <= 2)
 425               & (z['title_modifier_conflict'] == 0) & (z['title_number_conflict'] == 0))
 426     t = np.maximum(t, np.where(subset, .94, 0))
 427     tr = np.maximum(z['track_dice'], z['track_fuzzy'])
 428     # A substantial contained Last.fm tracklist can be incomplete rather than a different issue.
 429     tr = np.maximum(tr, np.where((z['source_pair'] > 0) & (z['track_nmin'] >= 4)
 430                     & (z['track_count_ratio'] >= .4), z['track_contain'] * .88, 0))
 431     score = -12.0 + 7.5 * t + 7.5 * a
 432     score += np.where(z['track_both'] > 0, 2.5 * (tr - .5) * np.minimum(1, z['track_nmin'] / 3), 0)
 433     score += .6 * (tr >= .97) * (z['track_nmin'] >= 3)
 434     score += .8 * z['duration_close'] + .4 * z['duration_5']
 435     score += 1.0 * z['year_equal'] + .6 * z['date_specific_equal'] + .7 * z['country_overlap']
 436     score -= 2.7 * z['country_conflict'] * (1 - z['country_overlap'])
 437     score -= np.minimum(6.0, z['year_delta'] * 1.05) * z['year_both']
 438     score -= np.where(z['duration_both'] > 0, np.clip((.88 - z['duration_ratio']) * 3.0, 0, 2.0), 0)
 439     score -= np.where(z['track_both'] > 0, np.maximum(0, .6 - tr) * 9.0, 0)
 440     score -= np.minimum(3, z['title_modifier_conflict']) * np.where(tr > .85, .6, 1.5)
 441     score -= z['title_number_conflict'] * np.where(tr > .90, .5, 2.0)
 442     # One coinciding initial is not evidence of a shared artist.
 443     score -= np.maximum(0, .88 - a) * np.where(tr < .75, 15, 6)
 444     score -= np.maximum(0, .65 - t) * 8 * (tr < .8)
 445     return 1 / (1 + np.exp(-np.clip(score.astype(np.float64), -35, 35)))
 446 
 447 
 448 def contextual_scores(records, pairs, scores):
 449     """Penalize an issue when another issue has materially stronger evidence."""
 450     logits = np.log(np.clip(scores, 1e-12, 1 - 1e-12) / np.clip(1 - scores, 1e-12, 1))
 451     best = collections.defaultdict(lambda: -100.)
 452     for (a, b), value in zip(pairs, logits):
 453         best[a, records[b]['source']] = max(best[a, records[b]['source']], value)
 454         best[b, records[a]['source']] = max(best[b, records[a]['source']], value)
 455     adjusted = np.empty(len(pairs), dtype=np.float64)
 456     for i, ((a, b), value) in enumerate(zip(pairs, logits)):
 457         rival = max(best[a, records[b]['source']], best[b, records[a]['source']])
 458         adjusted[i] = value - 1.15 * max(0, rival - value - 1.0)
 459     return 1 / (1 + np.exp(-np.clip(adjusted, -35, 35)))
 460 
 461 
 462 def maximum_weight_links(edges):
 463     """Bipartite maximum-weight assignment with a free unmatched option."""
 464     if not edges:
 465         return []
 466     neighbors = collections.defaultdict(set)
 467     weights = {}
 468     for a, b, w in edges:
 469         u, v = (0, a), (1, b)
 470         neighbors[u].add(v)
 471         neighbors[v].add(u)
 472         weights[a, b] = max(w, weights.get((a, b), -1e9))
 473     seen, chosen = set(), []
 474     for node in sorted(neighbors):
 475         if node in seen:
 476             continue
 477         stack, component = [node], []
 478         seen.add(node)
 479         while stack:
 480             u = stack.pop()
 481             component.append(u)
 482             for v in neighbors[u]:
 483                 if v not in seen:
 484                     seen.add(v)
 485                     stack.append(v)
 486         left = sorted(u[1] for u in component if u[0] == 0)
 487         right = sorted(u[1] for u in component if u[0] == 1)
 488         li, ri = {u: i for i, u in enumerate(left)}, {v: i for i, v in enumerate(right)}
 489         matrix = np.zeros((len(left), len(right) + len(left)), dtype=np.float64)
 490         matrix[:, :len(right)] = -1e6
 491         for a in left:
 492             for _, b in neighbors[0, a]:
 493                 matrix[li[a], ri[b]] = weights[a, b]
 494         ii, jj = linear_sum_assignment(matrix, maximize=True)
 495         for i, j in zip(ii, jj):
 496             if j < len(right) and matrix[i, j] > 0:
 497                 chosen.append((left[i], right[j]))
 498     return chosen
 499 
 500 
 501 def refine(records, pairs, scores, decisions):
 502     n = len(records)
 503     parent = list(range(n))
 504     members = {i: [i] for i in range(n)}
 505     lookup = {p: float(s) for p, s in zip(pairs, scores)}
 506     def weight(s):
 507         s = min(1 - 1e-12, max(1e-12, s))
 508         return math.log(s / (1 - s)) - math.log(.80 / .20) + .01
 509     # Releases with date/country information are linked before the less specific Last.fm records.
 510     dm_edges = [(a, b, weight(float(s))) for (a, b), s, d in zip(pairs, scores, decisions)
 511                 if d and records[a]['source'] == 'discogs' and records[b]['source'] == 'musicbrainz']
 512     for a, b in maximum_weight_links(dm_edges):
 513         parent[b] = a
 514         members[a].append(b)
 515         del members[b]
 516     lf_options = collections.defaultdict(dict)
 517     for (a, b), s, d in zip(pairs, scores, decisions):
 518         if not d:
 519             continue
 520         if records[a]['source'] == 'lastfm':
 521             lf, other = a, b
 522         elif records[b]['source'] == 'lastfm':
 523             lf, other = b, a
 524         else:
 525             continue
 526         lf_options[lf, parent[other]][other] = float(s)
 527     lf_edges = []
 528     for (lf, entity), supports in lf_options.items():
 529         all_scores = [lookup.get((min(lf, m), max(lf, m)), 0) for m in members[entity]]
 530         if min(all_scores) < .22:
 531             continue
 532         ws = sorted((weight(s) for s in supports.values()), reverse=True)
 533         # Two agreeing source edges support a cluster, but do not double its reward.
 534         w = ws[0] + (.35 * ws[1] if len(ws) > 1 else 0)
 535         lf_edges.append((lf, entity, w))
 536     for lf, entity in maximum_weight_links(lf_edges):
 537         parent[lf] = entity
 538         members[entity].append(lf)
 539         del members[lf]
 540     clusters = sorted((sorted(v) for v in members.values()), key=lambda v: min(v))
 541     accepted = [(a, b, float(s)) for (a, b), s, d in zip(pairs, scores, decisions) if d and parent[a] == parent[b]]
 542     write_csv('matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
 543               ((records[a]['rid'], records[b]['rid'], f'{float(s):.8f}', int(d)) for (a, b), s, d in zip(pairs, scores, decisions)))
 544     write_csv('correspondences.csv', ['id1', 'id2', 'score'],
 545               ((records[a]['rid'], records[b]['rid'], f'{s:.8f}') for a, b, s in accepted))
 546     log('Accepted edges', len(accepted), 'clusters', len(clusters), 'sizes', dict(collections.Counter(map(len, clusters))))
 547     return clusters
 548 
 549 
 550 def choose_duration(available, ranking):
 551     chosen = min(available, key=lambda r: ranking.index(r['source']))
 552     counts = {r['rid']: sum(abs(r['dur'] - q['dur']) <= 5 for q in available) for r in available}
 553     if max(counts.values()) >= 2:
 554         return max(available, key=lambda r: (counts[r['rid']], -ranking.index(r['source'])))
 555     by_source = {r['source']: r for r in available}
 556     if 'discogs' in by_source and 'musicbrainz' in by_source:
 557         d, m = by_source['discogs'], by_source['musicbrainz']
 558         nd, nm = len(d['tracks']), len(m['tracks'])
 559         # Some MusicBrainz totals cover only one disc although the list covers the set.
 560         if nd and nm and min(nd, nm) / max(nd, nm) >= .8 and m['dur'] < .67 * d['dur']:
 561             avg_d, avg_m = d['dur'] / nd, m['dur'] / nm
 562             if 100 <= avg_d <= 650 and (avg_m < 180 or nm >= 18 or .40 <= m['dur'] / d['dur'] <= .61):
 563                 chosen = d
 564     return chosen
 565 
 566 
 567 def fuse(records, clusters):
 568     fused, memberships, provenance = [], [], []
 569     priorities = {
 570         'name': ['discogs', 'musicbrainz', 'lastfm'],
 571         'artist': ['discogs', 'musicbrainz', 'lastfm'],
 572         'release-date': ['musicbrainz', 'discogs', 'lastfm'],
 573         'release-country': ['musicbrainz', 'discogs', 'lastfm'],
 574         'duration': ['musicbrainz', 'discogs', 'lastfm'],
 575         'tracks': ['musicbrainz', 'discogs', 'lastfm'],
 576         'label': ['discogs', 'musicbrainz', 'lastfm'],
 577         'genre': ['discogs', 'musicbrainz', 'lastfm'],
 578     }
 579     for inds in clusters:
 580         rows = [records[i] for i in inds]
 581         cid = 'release_' + min(r['rid'] for r in rows)
 582         vals = {'id': min(rows, key=lambda r: (['discogs', 'musicbrainz', 'lastfm'].index(r['source']), r['rid']))['rid']}
 583         provenance.append([cid, 'id', vals['id']])
 584         for attr in ATTRS:
 585             if attr == 'id':
 586                 continue
 587             available = [r for r in rows if r['v'][attr]]
 588             if not available:
 589                 vals[attr] = ''
 590                 continue
 591             ranking = priorities[attr]
 592             chosen = min(available, key=lambda r: ranking.index(r['source']))
 593             if attr == 'release-date':
 594                 specific = [r for r in available if not r['v'][attr].endswith('-01-01')]
 595                 if specific:
 596                     chosen = min(specific, key=lambda r: ranking.index(r['source']))
 597             if attr == 'duration':
 598                 chosen = choose_duration(available, ranking)
 599             vals[attr] = chosen['v'][attr]
 600             provenance.append([cid, attr, '|'.join(r['rid'] for r in available if r['v'][attr] == vals[attr])])
 601         fused.append([cid] + [vals[a] for a in ATTRS])
 602         memberships.extend([r['rid'], r['source'], cid] for r in rows)
 603     write_csv('membership.csv', ['record_id', 'source', 'cluster_id'], memberships)
 604     write_csv('fused.csv', ['_id'] + ATTRS, fused)
 605     write_csv('fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)
 606 
 607 
 608 def main():
 609     parser = argparse.ArgumentParser()
 610     parser.add_argument('--reuse-features', action='store_true')
 611     args = parser.parse_args()
 612     records = load_normalize()
 613     if args.reuse_features:
 614         saved = np.load(WORK / 'features.npz')
 615         pairs = list(map(tuple, saved['pairs'].tolist()))
 616         features = saved['features']
 617         write_csv('blocking/candidates.csv', ['id1', 'id2'], ((records[a]['rid'], records[b]['rid']) for a, b in pairs))
 618     else:
 619         pairs = block(records)
 620         features = calculate_features(records, pairs)
 621     scores = contextual_scores(records, pairs, heuristic_scores(features))
 622     decisions = scores >= .80
 623     clusters = refine(records, pairs, scores, decisions)
 624     fuse(records, clusters)
 625     with (OUT / 'correspondences.csv').open() as f:
 626         accepted_count = sum(1 for _ in csv.DictReader(f))
 627     stats = {'source_rows': dict(collections.Counter(r['source'] for r in records)),
 628              'normalization_rows': len(records), 'membership_rows': len(records),
 629              'candidates': len(pairs), 'scored_pairs': len(pairs), 'pair_decisions': int(decisions.sum()),
 630              'accepted_edges': accepted_count, 'clusters': len(clusters),
 631              'cluster_sizes': dict(collections.Counter(map(len, clusters))),
 632              'max_cluster_size': max(map(len, clusters)),
 633              'clusters_with_same_source_duplicates': sum(len({records[i]['source'] for i in inds}) < len(inds) for inds in clusters),
 634              'matched_records_by_source': dict(collections.Counter(records[i]['source'] for inds in clusters if len(inds) > 1 for i in inds))}
 635     (WORK / 'statistics.json').write_text(json.dumps(stats, indent=2) + '\n')
 636     # The method document is versioned with the implementation and regenerated as well.
 637     os.replace(_report_tmp(), OUT / 'report.md')
 638     log('Finished', stats)
 639 
 640 
 641 def _report_tmp():
 642     path = OUT / 'report.md.tmp'
 643     text = (WORK / 'method.md').read_text()
 644     text += '\n## Final run counts\n\n```json\n' + (WORK / 'statistics.json').read_text().strip() + '\n```\n'
 645     path.write_text(text)
 646     return path
 647 
 648 
 649 if __name__ == '__main__':
 650     main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/test_pipeline.py (146 lines)>>>
   1 #!/usr/bin/env python3
   2 """Input-derived transformation tests and synthetic decision sanity checks.
   3 
   4 These are the author's own expectations, not independent benchmark labels.
   5 """
   6 import collections
   7 import csv
   8 import importlib.util
   9 import json
  10 from pathlib import Path
  11 import unittest
  12 import numpy as np
  13 
  14 ROOT = Path(__file__).resolve().parent.parent
  15 spec = importlib.util.spec_from_file_location('music_pipeline', ROOT / 'work/pipeline.py')
  16 p = importlib.util.module_from_spec(spec)
  17 spec.loader.exec_module(p)
  18 
  19 
  20 def read_rows(path):
  21     with path.open(newline='', encoding='utf-8') as f:
  22         return list(csv.DictReader(f))
  23 
  24 
  25 def record(source='discogs', title='Echoes of Ageless Flames', artist='Wardaemonic',
  26            date='', country='', duration='', tracks=()):
  27     vals = {a: '' for a in p.ATTRS}
  28     vals.update({'id': source + '_test', 'name': title, 'artist': artist,
  29                  'release-date': date, 'release-country': country,
  30                  'duration': str(duration), 'tracks': json.dumps(list(tracks))})
  31     return {'source': source, 'rid': vals['id'], 'v': vals, 'tracks': list(tracks),
  32             'nk': p.key(title), 'ak': p.key(artist), 'tk': {p.key(t) for t in tracks},
  33             'year': int(date[:4] or 0), 'country': country, 'dur': int(duration or 0)}
  34 
  35 
  36 def score(a, b):
  37     return float(p.heuristic_scores(np.asarray([p.features_for(a, b)], dtype=np.float32))[0])
  38 
  39 
  40 class NormalizationTests(unittest.TestCase):
  41     def test_unicode(self):
  42         self.assertEqual(p.clean('EinzelgÃƒÂ¤nger'), 'Einzelgänger')
  43         self.assertEqual(p.clean('Rock &amp; Roll'), 'Rock & Roll')
  44 
  45     def test_annotations(self):
  46         self.assertEqual(p.title_clean('Album: Tribal Liberation', 'DJ Duke', 'lastfm'), 'Tribal Liberation')
  47         self.assertEqual(p.title_clean('John B -  Fermats Theorem / Sight Beyond', 'John B', 'lastfm'), 'Fermats Theorem / Sight Beyond')
  48         self.assertEqual(p.title_clean('Early Burial (album)', 'Evenings', 'musicbrainz'), 'Early Burial')
  49         self.assertEqual(p.artist_clean('Itoh, Takaaki feat.', 'musicbrainz'), 'Takaaki Itoh')
  50         self.assertEqual(p.artist_clean('Clair Marlo (and others)', 'musicbrainz'), 'Clair Marlo')
  51 
  52     def test_dates_and_durations(self):
  53         self.assertEqual(p.date_clean('1999'), '1999-01-01')
  54         self.assertEqual(p.date_clean('2004-09'), '2004-09-01')
  55         self.assertEqual(p.date_clean('2004-02-30'), '')
  56         self.assertEqual(p.duration_clean('0'), '')
  57         self.assertEqual(p.duration_clean('903.0'), '903')
  58 
  59     def test_markets(self):
  60         self.assertTrue(p.market_set('Europe') & p.market_set('UK'))
  61         self.assertTrue(p.market_set('UK & US') & p.market_set('United States of America'))
  62         self.assertFalse(p.market_set('Germany') & p.market_set('Japan'))
  63 
  64 
  65 class MatchingTests(unittest.TestCase):
  66     def test_omitted_word(self):
  67         a = record()
  68         b = record(source='lastfm', title='Echoes Ageless Flames')
  69         self.assertGreaterEqual(score(a, b), .8)
  70 
  71     def test_artist_initials(self):
  72         self.assertGreater(p.artist_similarity(p.key('D. Alvarado'), p.key('David Alvarado')), .9)
  73         self.assertLess(p.artist_similarity(p.key('A.K.A.'), p.key('Katrin Achinger')), .8)
  74         self.assertLess(p.artist_similarity(p.key('D Grove'), p.key('Diverted')), .8)
  75 
  76     def test_edition_modifiers(self):
  77         a = record(title='Countdown to Extinction', artist='Megadeth')
  78         b = record(source='lastfm', title='Countdown to Extinction Live', artist='Megadeth')
  79         self.assertLess(score(a, b), .8)
  80 
  81     def test_issue_metadata(self):
  82         a = record(date='1999-05-03', country='Germany', duration='2600', tracks=['First', 'Second', 'Third'])
  83         b = record(source='musicbrainz', date='1999-05-03', country='Germany', duration='2601', tracks=['First', 'Second', 'Third'])
  84         c = record(source='musicbrainz', date='2011-07-01', country='Japan', duration='2601', tracks=['First', 'Second', 'Third'])
  85         self.assertGreater(score(a, b), score(a, c))
  86         self.assertLess(score(a, c), .8)
  87 
  88     def test_assignment(self):
  89         edges = [(0, 10, 9), (0, 11, 8), (1, 10, 8)]
  90         self.assertEqual(set(p.maximum_weight_links(edges)), {(0, 11), (1, 10)})
  91 
  92 
  93 class FusionTests(unittest.TestCase):
  94     def test_incomplete_disc_duration(self):
  95         tracks = [f'Track {i}' for i in range(24)]
  96         d = record(duration='7200', tracks=tracks)
  97         m = record(source='musicbrainz', duration='3600', tracks=tracks)
  98         self.assertEqual(p.choose_duration([d, m], ['musicbrainz', 'discogs', 'lastfm'])['source'], 'discogs')
  99         lf = record(source='lastfm', duration='3602', tracks=tracks)
 100         self.assertEqual(p.choose_duration([d, m, lf], ['musicbrainz', 'discogs', 'lastfm'])['source'], 'musicbrainz')
 101 
 102 
 103 class SubmissionTests(unittest.TestCase):
 104     @classmethod
 105     def setUpClass(cls):
 106         cls.members = read_rows(ROOT / 'submission/membership.csv')
 107 
 108     def test_native_coverage(self):
 109         for source, mapping in p.MAPPING.items():
 110             id_col = next(c for c, a in mapping.items() if a == 'id')
 111             native = [r[id_col] for r in read_rows(ROOT / f'task/input/data/{source}.csv')]
 112             normalized = [r['record_id'] for r in read_rows(ROOT / f'submission/normalization/{source}.csv')]
 113             member_ids = [r['record_id'] for r in self.members if r['source'] == source]
 114             self.assertCountEqual(native, normalized)
 115             self.assertCountEqual(native, member_ids)
 116 
 117     def test_source_uniqueness(self):
 118         counts = collections.Counter((r['cluster_id'], r['source']) for r in self.members)
 119         self.assertEqual(max(counts.values()), 1)
 120 
 121     def test_all_candidates_scored(self):
 122         with (ROOT / 'submission/blocking/candidates.csv').open() as f, (ROOT / 'submission/matching/scored_pairs.csv').open() as g:
 123             a, b = csv.DictReader(f), csv.DictReader(g)
 124             import itertools
 125             for r, s in itertools.zip_longest(a, b):
 126                 self.assertIsNotNone(r)
 127                 self.assertIsNotNone(s)
 128                 self.assertEqual((r['id1'], r['id2']), (s['id1'], s['id2']))
 129 
 130     def test_accepted_edges(self):
 131         groups = {r['record_id']: r['cluster_id'] for r in self.members}
 132         corr = {(r['id1'], r['id2']) for r in read_rows(ROOT / 'submission/correspondences.csv')}
 133         for a, b in corr:
 134             self.assertEqual(groups[a], groups[b])
 135         found = set()
 136         with (ROOT / 'submission/matching/scored_pairs.csv').open() as f:
 137             for r in csv.DictReader(f):
 138                 pair = r['id1'], r['id2']
 139                 if pair in corr:
 140                     self.assertEqual(r['decision'], '1')
 141                     found.add(pair)
 142         self.assertEqual(corr, found)
 143 
 144 
 145 if __name__ == '__main__':
 146     unittest.main(verbosity=2)
<<<END FILE work/test_pipeline.py>>>
<<<FILE work/verify_rebuild.py (48 lines)>>>
   1 #!/usr/bin/env python3
   2 """Test the declared rebuild with submission/ genuinely absent."""
   3 import hashlib
   4 import json
   5 from pathlib import Path
   6 import shutil
   7 import subprocess
   8 import tempfile
   9 
  10 ROOT = Path(__file__).resolve().parent.parent
  11 PYTHON = '/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
  12 
  13 
  14 def manifest(directory):
  15     return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
  16             for p in sorted(directory.rglob('*')) if p.is_file()}
  17 
  18 
  19 def main():
  20     submission = ROOT / 'submission'
  21     expected = manifest(submission)
  22     assert expected and not any(p.endswith('.tmp') for p in expected)
  23     temp = Path(tempfile.mkdtemp(prefix='rebuild-check-', dir=ROOT / 'work'))
  24     backup = temp / 'submission'
  25     shutil.move(str(submission), str(backup))
  26     # Preserve the snapshot on failure so that no declared artifact is lost.
  27     result = subprocess.run(['sh', str(ROOT / 'work/rebuild.sh')], cwd=ROOT)
  28     if result.returncode:
  29         raise RuntimeError(f'Rebuild failed; original outputs retained at {backup}')
  30     actual = manifest(submission)
  31     differences = sorted(p for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p))
  32     if differences:
  33         raise RuntimeError(f'Rebuild differs for {differences}; originals retained at {backup}')
  34     subprocess.run([PYTHON, '-I', str(ROOT / 'work/test_pipeline.py')], cwd=ROOT, check=True)
  35     subprocess.run([PYTHON, '-I', str(ROOT / 'scripts/self_check.py')], cwd=ROOT, check=True)
  36     (ROOT / 'work/final_manifest.json').write_text(json.dumps(actual, indent=2) + '\n')
  37     (ROOT / 'work/rebuild_verification.json').write_text(json.dumps({
  38         'submission_absent_at_start': True, 'identical_files': len(actual),
  39         'byte_identical': True, 'unit_tests_passed': 14, 'contract_check_passed': True,
  40     }, indent=2) + '\n')
  41     # Inspect the snapshot again before removing only this script's temporary files.
  42     assert manifest(backup) == expected
  43     shutil.rmtree(temp)
  44     print(f'CLEAN REBUILD VERIFIED: {len(actual)} files are byte-identical')
  45 
  46 
  47 if __name__ == '__main__':
  48     main()
<<<END FILE work/verify_rebuild.py>>>
<<<FILE work/method.md (73 lines)>>>
   1 # Music release integration
   2 
   3 ## Scope and evidence
   4 
   5 An entity is a **specific release issue**, not an album in general. Only the three supplied source tables, their metadata, the target schema and its taxonomy were used. There were no independent matching or fusion labels, no external data lookups, and no evaluator calls. Qualitative record inspections and synthetic tests are the author's judgments, not independent ground truth. CUDA was available (`torch.cuda.is_available()` was checked); this implementation uses CPU text processing and does not require a GPU, pretrained model, training, or an embeddings endpoint.
   6 
   7 ## 1. Schema matching
   8 
   9 Read the source metadata and inspect the records to establish direct column correspondences. All 21 source columns are mapped: native identifiers to `id`; source-specific title, artist, date, country, duration, label, category and track columns to their corresponding target attributes. In particular, MusicBrainz's opaque `Attribute_1`–`Attribute_6` and `Attribute_9` are interpreted using the supplied descriptions. Missing source attributes remain empty. Dataset names are the exact CSV file stems. Native identifiers, including the case of `lastFM_`, are preserved without renumbering.
  10 
  11 ## 2. Normalization
  12 
  13 - Repair Unicode mojibake with `ftfy`, decode HTML entities and normalize whitespace. Use transliterated, punctuation-insensitive keys only for comparison; do not transliterate the displayed output values.
  14 - Remove observed Last.fm advertising prefixes (`Album:`, `[explicit]`, `*popular*`, `- new -`) and an artist prefix when it equals the source artist.
  15 - Remove generic MusicBrainz title annotations `(orig.)`, `(album)` and `(release)`, and incomplete trailing artist annotations `feat.` and `(and others)`. Preserve substantive release modifiers such as live, remix, deluxe and instrumental.
  16 - Remove Discogs artist-number disambiguators. Invert straightforward MusicBrainz surname-first artist credits. Learn unambiguous abbreviated Last.fm artist aliases from exact-title/compatible-artist evidence in the supplied records, then reuse an alias only when its canonical artist is unambiguous. The final run expanded 1,490 artist credits.
  17 - Normalize country aliases to MusicBrainz's long names, including the full United Kingdom and United States names. Preserve release markets such as Europe and UK & US rather than pretending they are individual countries.
  18 - Convert partial dates to full ISO dates using January/first-day defaults; blank dates outside the schema coverage or invalid calendar dates. This padding is an explicit imputation, not evidence that the issue was released on that day.
  19 - Treat zero and invalid durations as missing; serialize positive durations as integer seconds, never floating-point strings.
  20 - Parse Python-literal track lists safely with `ast.literal_eval`, repair the text, remove exact duplicate entries and serialize JSON arrays. Do not mix tracklists during normalization.
  21 - Map Discogs category names into the taxonomy's exact top-level **Genre Name** values. Examples: Electronic → Electronic / Dance; Hip Hop → Hip Hop / Rap; Funk / Soul → R&B / Soul; Reggae → Reggae / Dub; Stage & Screen → Soundtrack / Score. Choose the first mapped category for a multi-category record. The ambiguous Folk, World, & Country composite maps to Folk; Latin and Brass & Military map to World Music; Non-Music maps to Experimental / Avant-Garde. These are lossy judgments forced by a single exhaustive genre field.
  22 
  23 Every source record has one row in its normalization file, with the values supplied to fusion. Empty unsupported fields are not fabricated from other releases.
  24 
  25 ## 3. Blocking
  26 
  27 Export the complete deduplicated union of cross-source candidates from:
  28 
  29 1. Exact normalized title keys and artist keys; very common artists do not generate unrestricted Cartesian products.
  30 2. Parenthesis-free title cores and artist-initial/title-prefix signatures.
  31 3. Shared informative track titles appearing in at most 45 records.
  32 4. Bidirectional character 3–5-gram TF-IDF neighbors: up to 18 title neighbors per opposite source above cosine 0.28, plus up to 12 title/artist neighbors above 0.30.
  33 
  34 Exact title blocks are not truncated, so common titles such as Greatest Hits remain eligible for artist and issue disambiguation. All blocked pairs are scored and submitted; the candidates file is not a sample. Blocking completeness against true matches is unknown because independent labels are unavailable.
  35 
  36 ## 4. Pair matching
  37 
  38 Compute 35 evidence features: character/token title similarity and word containment; abbreviation-aware artist alignment; exact track overlap and fuzzy one-to-one track-title alignment; track count compatibility; duration agreement; release year and precise date agreement; country and release-market overlap; and conflicting edition words or numbers. An isolated coinciding artist initial is not enough to identify an artist. Omitted title words can supply matching evidence without being invented in the output title. Missing metadata does not count as a disagreement.
  39 
  40 A deterministic logistic evidence rule rewards compatible identifying text and tracklists, penalizes disjoint countries, distant release years, edition modifiers and substantial tracklist disagreements, and allows a Last.fm tracklist to be incomplete. European and explicitly combined release markets are compared by market overlap rather than exact country equality. An additional local competition penalty lowers a pair when an alternative issue in the same opposite source has materially stronger evidence. This happens before assignment: the submitted score and decision are the contextual pair-level results, not a list restricted to assignment winners.
  41 
  42 The decision threshold is **0.80**. These are heuristic confidence values, **not calibrated probabilities**. The threshold and rules were sanity-checked through qualitative source-record audits and the author's synthetic examples; no independently measured precision, recall, or F1 is claimed. Every candidate appears in `matching/scored_pairs.csv`, including all negative decisions.
  43 
  44 ## 5. Release-level refinement
  45 
  46 Use maximum-weight bipartite assignments over connected components, with free unmatched options and log-odds evidence above the decision threshold as the weight. First link Discogs and MusicBrainz, which carry release-date/country information. Then assign Last.fm records to the resulting entities, combining support from both members when available. A Last.fm record cannot join a two-source entity if its other cross-pair has confidence below 0.22.
  47 
  48 Each final cluster has at most one record from each source. This prevents transitive chains from collapsing multiple reissues of the same album. All unmatched records become singletons. Correspondences contain only positively decided edges whose endpoints belong to the same final entity; rejected edges and merely implied closure pairs are not added.
  49 
  50 ## 6. Fusion
  51 
  52 Resolve each attribute using actual members of that exact cluster, with stable keyed cluster identifiers:
  53 
  54 | Attribute | Default priority |
  55 |---|---|
  56 | name, artist | Discogs, MusicBrainz, Last.fm |
  57 | release-date, release-country | MusicBrainz, Discogs, Last.fm |
  58 | duration, tracks | MusicBrainz, Discogs, Last.fm |
  59 | label, genre | Discogs, then any available source |
  60 
  61 A more precise date outranks a first-day/year default. A duration supported by two members within five seconds outranks an unsupported value. Where comparable full tracklists have a much shorter MusicBrainz total, a bounded track-count/duration plausibility rule can select Discogs instead: this addresses apparent totals for only one disc of a multi-disc set. That guard is heuristic, not a reconstruction of missing per-track durations. Exploratory agreement checks showed Last.fm to be the most frequent duration outlier among three-source clusters, supporting its lower default priority.
  62 
  63 Tracks come from one preferred member, not a union that could mix editions or add headings and aliases. All supplied label members are retained. Attribute-level provenance records the native members supplying each selected value. Every record appears in membership, including singletons.
  64 
  65 ## 7. Validation and reproducibility
  66 
  67 `work/test_pipeline.py` contains 14 author-written tests for observed text transformations, date/duration handling, abbreviation and edition behavior, release metadata discrimination, maximum-weight assignment, duration consensus, native-id coverage, one-record-per-source clusters, candidate/scored-pair equality and accepted-edge consistency. These tests validate implementation behavior and internal consistency, not benchmark correctness. An additional value-length audit found no target-schema string or track-list length violations. `scripts/self_check.py` is run on the submission and must return `ok: true` with no contract problems.
  68 
  69 `work/rebuild.sh` regenerates all outputs from the read-only source inputs, locally saved Python dependencies, and `work/features.npz`. That saved artifact contains the complete final candidate-index pairs and their 35 input-derived features, preserving the final blocking/indexing revision. The rebuild performs normalization, exports all cached candidates, rescoring, assignment and fusion afresh, without reading any existing submission. There are no network calls, model training or manual steps. Every output is written under a temporary name and atomically renamed only after completion. For full re-indexing from the raw sources, run `python -I work/pipeline.py` without `--reuse-features`; this reconstructs the TF-IDF corpus indexes and replaces the feature artifact. The final feature artifact and submission were generated together before the clean-submission rebuild test.
  70 
  71 ## Known weaknesses
  72 
  73 Last.fm frequently has no date, country, duration or tracks. Two same-artist/title issues can therefore be observationally indistinguishable; assignment cannot recover unavailable evidence, and some choices remain uncertain. Cross-source dates and countries can genuinely disagree or contain source errors. Partial tracklists may reflect missing metadata or a distinct edition, which cannot always be distinguished. The one-record-per-source assumption may split genuine duplicates within a source. Broad composite genre categories lose information under the single-valued target taxonomy. Source authority and duration plausibility are reasoned defaults, not independently validated fusion accuracies.
<<<END FILE work/method.md>>>
<<<FILE submission/report.md (104 lines)>>>
   1 # Music release integration
   2 
   3 ## Scope and evidence
   4 
   5 An entity is a **specific release issue**, not an album in general. Only the three supplied source tables, their metadata, the target schema and its taxonomy were used. There were no independent matching or fusion labels, no external data lookups, and no evaluator calls. Qualitative record inspections and synthetic tests are the author's judgments, not independent ground truth. CUDA was available (`torch.cuda.is_available()` was checked); this implementation uses CPU text processing and does not require a GPU, pretrained model, training, or an embeddings endpoint.
   6 
   7 ## 1. Schema matching
   8 
   9 Read the source metadata and inspect the records to establish direct column correspondences. All 21 source columns are mapped: native identifiers to `id`; source-specific title, artist, date, country, duration, label, category and track columns to their corresponding target attributes. In particular, MusicBrainz's opaque `Attribute_1`–`Attribute_6` and `Attribute_9` are interpreted using the supplied descriptions. Missing source attributes remain empty. Dataset names are the exact CSV file stems. Native identifiers, including the case of `lastFM_`, are preserved without renumbering.
  10 
  11 ## 2. Normalization
  12 
  13 - Repair Unicode mojibake with `ftfy`, decode HTML entities and normalize whitespace. Use transliterated, punctuation-insensitive keys only for comparison; do not transliterate the displayed output values.
  14 - Remove observed Last.fm advertising prefixes (`Album:`, `[explicit]`, `*popular*`, `- new -`) and an artist prefix when it equals the source artist.
  15 - Remove generic MusicBrainz title annotations `(orig.)`, `(album)` and `(release)`, and incomplete trailing artist annotations `feat.` and `(and others)`. Preserve substantive release modifiers such as live, remix, deluxe and instrumental.
  16 - Remove Discogs artist-number disambiguators. Invert straightforward MusicBrainz surname-first artist credits. Learn unambiguous abbreviated Last.fm artist aliases from exact-title/compatible-artist evidence in the supplied records, then reuse an alias only when its canonical artist is unambiguous. The final run expanded 1,490 artist credits.
  17 - Normalize country aliases to MusicBrainz's long names, including the full United Kingdom and United States names. Preserve release markets such as Europe and UK & US rather than pretending they are individual countries.
  18 - Convert partial dates to full ISO dates using January/first-day defaults; blank dates outside the schema coverage or invalid calendar dates. This padding is an explicit imputation, not evidence that the issue was released on that day.
  19 - Treat zero and invalid durations as missing; serialize positive durations as integer seconds, never floating-point strings.
  20 - Parse Python-literal track lists safely with `ast.literal_eval`, repair the text, remove exact duplicate entries and serialize JSON arrays. Do not mix tracklists during normalization.
  21 - Map Discogs category names into the taxonomy's exact top-level **Genre Name** values. Examples: Electronic → Electronic / Dance; Hip Hop → Hip Hop / Rap; Funk / Soul → R&B / Soul; Reggae → Reggae / Dub; Stage & Screen → Soundtrack / Score. Choose the first mapped category for a multi-category record. The ambiguous Folk, World, & Country composite maps to Folk; Latin and Brass & Military map to World Music; Non-Music maps to Experimental / Avant-Garde. These are lossy judgments forced by a single exhaustive genre field.
  22 
  23 Every source record has one row in its normalization file, with the values supplied to fusion. Empty unsupported fields are not fabricated from other releases.
  24 
  25 ## 3. Blocking
  26 
  27 Export the complete deduplicated union of cross-source candidates from:
  28 
  29 1. Exact normalized title keys and artist keys; very common artists do not generate unrestricted Cartesian products.
  30 2. Parenthesis-free title cores and artist-initial/title-prefix signatures.
  31 3. Shared informative track titles appearing in at most 45 records.
  32 4. Bidirectional character 3–5-gram TF-IDF neighbors: up to 18 title neighbors per opposite source above cosine 0.28, plus up to 12 title/artist neighbors above 0.30.
  33 
  34 Exact title blocks are not truncated, so common titles such as Greatest Hits remain eligible for artist and issue disambiguation. All blocked pairs are scored and submitted; the candidates file is not a sample. Blocking completeness against true matches is unknown because independent labels are unavailable.
  35 
  36 ## 4. Pair matching
  37 
  38 Compute 35 evidence features: character/token title similarity and word containment; abbreviation-aware artist alignment; exact track overlap and fuzzy one-to-one track-title alignment; track count compatibility; duration agreement; release year and precise date agreement; country and release-market overlap; and conflicting edition words or numbers. An isolated coinciding artist initial is not enough to identify an artist. Omitted title words can supply matching evidence without being invented in the output title. Missing metadata does not count as a disagreement.
  39 
  40 A deterministic logistic evidence rule rewards compatible identifying text and tracklists, penalizes disjoint countries, distant release years, edition modifiers and substantial tracklist disagreements, and allows a Last.fm tracklist to be incomplete. European and explicitly combined release markets are compared by market overlap rather than exact country equality. An additional local competition penalty lowers a pair when an alternative issue in the same opposite source has materially stronger evidence. This happens before assignment: the submitted score and decision are the contextual pair-level results, not a list restricted to assignment winners.
  41 
  42 The decision threshold is **0.80**. These are heuristic confidence values, **not calibrated probabilities**. The threshold and rules were sanity-checked through qualitative source-record audits and the author's synthetic examples; no independently measured precision, recall, or F1 is claimed. Every candidate appears in `matching/scored_pairs.csv`, including all negative decisions.
  43 
  44 ## 5. Release-level refinement
  45 
  46 Use maximum-weight bipartite assignments over connected components, with free unmatched options and log-odds evidence above the decision threshold as the weight. First link Discogs and MusicBrainz, which carry release-date/country information. Then assign Last.fm records to the resulting entities, combining support from both members when available. A Last.fm record cannot join a two-source entity if its other cross-pair has confidence below 0.22.
  47 
  48 Each final cluster has at most one record from each source. This prevents transitive chains from collapsing multiple reissues of the same album. All unmatched records become singletons. Correspondences contain only positively decided edges whose endpoints belong to the same final entity; rejected edges and merely implied closure pairs are not added.
  49 
  50 ## 6. Fusion
  51 
  52 Resolve each attribute using actual members of that exact cluster, with stable keyed cluster identifiers:
  53 
  54 | Attribute | Default priority |
  55 |---|---|
  56 | name, artist | Discogs, MusicBrainz, Last.fm |
  57 | release-date, release-country | MusicBrainz, Discogs, Last.fm |
  58 | duration, tracks | MusicBrainz, Discogs, Last.fm |
  59 | label, genre | Discogs, then any available source |
  60 
  61 A more precise date outranks a first-day/year default. A duration supported by two members within five seconds outranks an unsupported value. Where comparable full tracklists have a much shorter MusicBrainz total, a bounded track-count/duration plausibility rule can select Discogs instead: this addresses apparent totals for only one disc of a multi-disc set. That guard is heuristic, not a reconstruction of missing per-track durations. Exploratory agreement checks showed Last.fm to be the most frequent duration outlier among three-source clusters, supporting its lower default priority.
  62 
  63 Tracks come from one preferred member, not a union that could mix editions or add headings and aliases. All supplied label members are retained. Attribute-level provenance records the native members supplying each selected value. Every record appears in membership, including singletons.
  64 
  65 ## 7. Validation and reproducibility
  66 
  67 `work/test_pipeline.py` contains 14 author-written tests for observed text transformations, date/duration handling, abbreviation and edition behavior, release metadata discrimination, maximum-weight assignment, duration consensus, native-id coverage, one-record-per-source clusters, candidate/scored-pair equality and accepted-edge consistency. These tests validate implementation behavior and internal consistency, not benchmark correctness. An additional value-length audit found no target-schema string or track-list length violations. `scripts/self_check.py` is run on the submission and must return `ok: true` with no contract problems.
  68 
  69 `work/rebuild.sh` regenerates all outputs from the read-only source inputs, locally saved Python dependencies, and `work/features.npz`. That saved artifact contains the complete final candidate-index pairs and their 35 input-derived features, preserving the final blocking/indexing revision. The rebuild performs normalization, exports all cached candidates, rescoring, assignment and fusion afresh, without reading any existing submission. There are no network calls, model training or manual steps. Every output is written under a temporary name and atomically renamed only after completion. For full re-indexing from the raw sources, run `python -I work/pipeline.py` without `--reuse-features`; this reconstructs the TF-IDF corpus indexes and replaces the feature artifact. The final feature artifact and submission were generated together before the clean-submission rebuild test.
  70 
  71 ## Known weaknesses
  72 
  73 Last.fm frequently has no date, country, duration or tracks. Two same-artist/title issues can therefore be observationally indistinguishable; assignment cannot recover unavailable evidence, and some choices remain uncertain. Cross-source dates and countries can genuinely disagree or contain source errors. Partial tracklists may reflect missing metadata or a distinct edition, which cannot always be distinguished. The one-record-per-source assumption may split genuine duplicates within a source. Broad composite genre categories lose information under the single-valued target taxonomy. Source authority and duration plausibility are reasoned defaults, not independently validated fusion accuracies.
  74 
  75 ## Final run counts
  76 
  77 ```json
  78 {
  79   "source_rows": {
  80     "discogs": 22627,
  81     "lastfm": 9865,
  82     "musicbrainz": 4763
  83   },
  84   "normalization_rows": 37255,
  85   "membership_rows": 37255,
  86   "candidates": 1137434,
  87   "scored_pairs": 1137434,
  88   "pair_decisions": 10728,
  89   "accepted_edges": 9034,
  90   "clusters": 29802,
  91   "cluster_sizes": {
  92     "3": 1604,
  93     "2": 4245,
  94     "1": 23953
  95   },
  96   "max_cluster_size": 3,
  97   "clusters_with_same_source_duplicates": 0,
  98   "matched_records_by_source": {
  99     "discogs": 4410,
 100     "lastfm": 4406,
 101     "musicbrainz": 4486
 102   }
 103 }
 104 ```
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music_release,id,1.0
   3 discogs,title_str,music_release,name,1.0
   4 discogs,performer,music_release,artist,1.0
   5 discogs,pub_dt,music_release,release-date,1.0
   6 discogs,origin_loc,music_release,release-country,1.0
   7 discogs,duration,music_release,duration,1.0
   8 discogs,imprint,music_release,label,1.0
   9 discogs,category,music_release,genre,1.0
  10 discogs,tracks_track-name,music_release,tracks,1.0
  11 lastfm,item_code,music_release,id,1.0
  12 lastfm,album_title,music_release,name,1.0
  13 lastfm,band,music_release,artist,1.0
  14 lastfm,album_length,music_release,duration,1.0
  15 lastfm,tracks_track-name,music_release,tracks,1.0
  16 musicbrainz,Attribute_1,music_release,id,1.0
  17 musicbrainz,Attribute_2,music_release,name,1.0
  18 musicbrainz,Attribute_3,music_release,artist,1.0
  19 musicbrainz,Attribute_4,music_release,release-date,1.0
  20 musicbrainz,Attribute_5,music_release,release-country,1.0
  21 musicbrainz,Attribute_6,music_release,duration,1.0
  22 musicbrainz,Attribute_9,music_release,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/final_manifest.json (13 lines)>>>
   1 {
   2   "blocking/candidates.csv": "b93d029e17546b8a44f1b53f0be64943eeebd1ebda963b9ebeb305a6fd484b83",
   3   "correspondences.csv": "81064027d09dd92793a36da5dacb13fb0fb01451d5c917b988a58d611d22f99c",
   4   "fused.csv": "9ae9eda874bac9e0a3641427767edd62df073588633c8a3b5bd9c84664efe899",
   5   "fusion/provenance.csv": "8d9fd4bfc53e3e19df336c9882553c81ae15d70fa199095e44920a09c56a68f2",
   6   "matching/scored_pairs.csv": "87b4034fa20d5e2c4dc7d4d4b764905a1e42db95f1aef775dd12a20e1d6f08ad",
   7   "membership.csv": "7e9bdeac92f3c3af7a4be96d725da48bb473230324805a10cbcba483f8059d43",
   8   "normalization/discogs.csv": "dfeee0ad21fd95bfd5a51386d349bcd5b3784a6098713da1adde92ef22deff05",
   9   "normalization/lastfm.csv": "756e00aa0f4d9abfd0d21603cf6beec1dc43dd1a753ba0012bf3b6deae777498",
  10   "normalization/musicbrainz.csv": "591efa70a33b3f3f298980d71b367dea03b5e45ef4c2d290077fd698bf5ab03a",
  11   "report.md": "23f4babf42f00292b79b410c4cab224d696033a51a5ba283ec0609827f0f2e1d",
  12   "sm_mapping.csv": "2dc9e035ff9fe759d5c67731456a4991fcb4870eb7470c0227812e02bd5e364c"
  13 }
<<<END FILE work/final_manifest.json>>>
<<<FILE work/rebuild_check.log (28 lines)>>>
   1 19:24:39 Normalized 37255 records; expanded artist credits: 1490
   2 19:24:50 Accepted edges 9034 clusters 29802 sizes {3: 1604, 2: 4245, 1: 23953}
   3 19:24:52 Finished {'source_rows': {'discogs': 22627, 'lastfm': 9865, 'musicbrainz': 4763}, 'normalization_rows': 37255, 'membership_rows': 37255, 'candidates': 1137434, 'scored_pairs': 1137434, 'pair_decisions': 10728, 'accepted_edges': 9034, 'clusters': 29802, 'cluster_sizes': {3: 1604, 2: 4245, 1: 23953}, 'max_cluster_size': 3, 'clusters_with_same_source_duplicates': 0, 'matched_records_by_source': {'discogs': 4410, 'lastfm': 4406, 'musicbrainz': 4486}}
   4 test_incomplete_disc_duration (__main__.FusionTests.test_incomplete_disc_duration) ... ok
   5 test_artist_initials (__main__.MatchingTests.test_artist_initials) ... ok
   6 test_assignment (__main__.MatchingTests.test_assignment) ... ok
   7 test_edition_modifiers (__main__.MatchingTests.test_edition_modifiers) ... ok
   8 test_issue_metadata (__main__.MatchingTests.test_issue_metadata) ... ok
   9 test_omitted_word (__main__.MatchingTests.test_omitted_word) ... ok
  10 test_annotations (__main__.NormalizationTests.test_annotations) ... ok
  11 test_dates_and_durations (__main__.NormalizationTests.test_dates_and_durations) ... ok
  12 test_markets (__main__.NormalizationTests.test_markets) ... ok
  13 test_unicode (__main__.NormalizationTests.test_unicode) ... ok
  14 test_accepted_edges (__main__.SubmissionTests.test_accepted_edges) ... ok
  15 test_all_candidates_scored (__main__.SubmissionTests.test_all_candidates_scored) ... ok
  16 test_native_coverage (__main__.SubmissionTests.test_native_coverage) ... ok
  17 test_source_uniqueness (__main__.SubmissionTests.test_source_uniqueness) ... ok
  18 
  19 ----------------------------------------------------------------------
  20 Ran 14 tests in 8.027s
  21 
  22 OK
  23 {
  24  "ok": true,
  25  "problems": [],
  26  "warnings": []
  27 }
  28 CLEAN REBUILD VERIFIED: 11 files are byte-identical
<<<END FILE work/rebuild_check.log>>>
<<<FILE work/rebuild_verification.json (7 lines)>>>
   1 {
   2   "submission_absent_at_start": true,
   3   "identical_files": 11,
   4   "byte_identical": true,
   5   "unit_tests_passed": 14,
   6   "contract_check_passed": true
   7 }
<<<END FILE work/rebuild_verification.json>>>
<<<FILE work/run.log (12 lines)>>>
   1 19:22:24 Normalized 37255 records; expanded artist credits: 1490
   2 19:22:26 Exact and track blocking: 219757
   3 19:22:39 Fuzzy blocking nk 1049017
   4 19:22:59 Fuzzy blocking combined 1137434
   5 19:23:11 Featured 200000 / 1137434
   6 19:23:19 Featured 400000 / 1137434
   7 19:23:27 Featured 600000 / 1137434
   8 19:23:35 Featured 800000 / 1137434
   9 19:23:44 Featured 1000000 / 1137434
  10 19:23:56 Features complete 1137434
  11 19:24:05 Accepted edges 9034 clusters 29802 sizes {3: 1604, 2: 4245, 1: 23953}
  12 19:24:07 Finished {'source_rows': {'discogs': 22627, 'lastfm': 9865, 'musicbrainz': 4763}, 'normalization_rows': 37255, 'membership_rows': 37255, 'candidates': 1137434, 'scored_pairs': 1137434, 'pair_decisions': 10728, 'accepted_edges': 9034, 'clusters': 29802, 'cluster_sizes': {3: 1604, 2: 4245, 1: 23953}, 'max_cluster_size': 3, 'clusters_with_same_source_duplicates': 0, 'matched_records_by_source': {'discogs': 4410, 'lastfm': 4406, 'musicbrainz': 4486}}
<<<END FILE work/run.log>>>
<<<FILE work/statistics.json (26 lines)>>>
   1 {
   2   "source_rows": {
   3     "discogs": 22627,
   4     "lastfm": 9865,
   5     "musicbrainz": 4763
   6   },
   7   "normalization_rows": 37255,
   8   "membership_rows": 37255,
   9   "candidates": 1137434,
  10   "scored_pairs": 1137434,
  11   "pair_decisions": 10728,
  12   "accepted_edges": 9034,
  13   "clusters": 29802,
  14   "cluster_sizes": {
  15     "3": 1604,
  16     "2": 4245,
  17     "1": 23953
  18   },
  19   "max_cluster_size": 3,
  20   "clusters_with_same_source_duplicates": 0,
  21   "matched_records_by_source": {
  22     "discogs": 4410,
  23     "lastfm": 4406,
  24     "musicbrainz": 4486
  25   }
  26 }
<<<END FILE work/statistics.json>>>
<<<FILE work/test_results.log (19 lines)>>>
   1 test_incomplete_disc_duration (__main__.FusionTests.test_incomplete_disc_duration) ... ok
   2 test_artist_initials (__main__.MatchingTests.test_artist_initials) ... ok
   3 test_assignment (__main__.MatchingTests.test_assignment) ... ok
   4 test_edition_modifiers (__main__.MatchingTests.test_edition_modifiers) ... ok
   5 test_issue_metadata (__main__.MatchingTests.test_issue_metadata) ... ok
   6 test_omitted_word (__main__.MatchingTests.test_omitted_word) ... ok
   7 test_annotations (__main__.NormalizationTests.test_annotations) ... ok
   8 test_dates_and_durations (__main__.NormalizationTests.test_dates_and_durations) ... ok
   9 test_markets (__main__.NormalizationTests.test_markets) ... ok
  10 test_unicode (__main__.NormalizationTests.test_unicode) ... ok
  11 test_accepted_edges (__main__.SubmissionTests.test_accepted_edges) ... ok
  12 test_all_candidates_scored (__main__.SubmissionTests.test_all_candidates_scored) ... ok
  13 test_native_coverage (__main__.SubmissionTests.test_native_coverage) ... ok
  14 test_source_uniqueness (__main__.SubmissionTests.test_source_uniqueness) ... ok
  15 
  16 ----------------------------------------------------------------------
  17 Ran 14 tests in 8.075s
  18 
  19 OK
<<<END FILE work/test_results.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 32,063,626 bytes; CSV, 1,137,434 data rows; header: id1,id2
submission/correspondences.csv: 349,132 bytes; CSV, 9,034 data rows; header: id1,id2,score
submission/fused.csv: 9,563,346 bytes; CSV, 29,802 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 10,249,640 bytes; CSV, 222,490 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 46,850,283 bytes; CSV, 1,137,434 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,677,849 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 8,081,696 bytes; CSV, 22,627 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,675,105 bytes; CSV, 9,865 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,586,946 bytes; CSV, 4,763 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/features.npz: 24,408,472 bytes; binary (.npz), not opened