The files of workspace/work/ and workspace/submission/ as the run left them (37 files; pylibs/, bin/ and __pycache__/ left out). 13 files follow in full, each line with its number; then one line of facts per other file (24).
<<<FILE work/rebuild.sh (7 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
   4 PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   5 "$PYTHON" -I "$ROOT/work/pipeline.py"
   6 "$PYTHON" -I "$ROOT/scripts/self_check.py" "$ROOT"
   7 "$PYTHON" -I "$ROOT/work/audit.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (112 lines)>>>
   1 #!/usr/bin/env python3
   2 """Additional source-only invariants and target-schema checks."""
   3 import ast
   4 import collections
   5 import csv
   6 import datetime
   7 import json
   8 from pathlib import Path
   9 
  10 ROOT = Path(__file__).resolve().parent.parent
  11 OUT = ROOT / 'submission'
  12 schema = json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties']
  13 
  14 def rows(path):
  15     with path.open(newline='', encoding='utf-8') as f:
  16         yield from csv.DictReader(f)
  17 
  18 native, normalized = {}, {}
  19 source_columns = {
  20     'discogs': ('rec_uid', 'tracks_track-name'),
  21     'musicbrainz': ('Attribute_1', 'Attribute_9'),
  22     'lastfm': ('item_code', 'tracks_track-name'),
  23 }
  24 for source, (idcol, trackcol) in source_columns.items():
  25     original = list(rows(ROOT / f'task/input/data/{source}.csv'))
  26     norm = list(rows(OUT / f'normalization/{source}.csv'))
  27     assert len(original) == len(norm)
  28     assert {r[idcol] for r in original} == {r['record_id'] for r in norm}
  29     originals = {r[idcol]: r for r in original}
  30     for r in norm:
  31         rid = r['record_id']
  32         assert rid not in native
  33         native[rid] = source
  34         normalized[rid] = r
  35         expected = sum(bool(t.strip()) for t in ast.literal_eval(originals[rid][trackcol]))
  36         actual = len(json.loads(r['tracks'])) if r['tracks'] else 0
  37         assert actual == expected, (rid, actual, expected)
  38 
  39 membership = list(rows(OUT / 'membership.csv'))
  40 assert len(membership) == len(native)
  41 assert {r['record_id'] for r in membership} == set(native)
  42 member_cluster = {}
  43 clusters = collections.defaultdict(list)
  44 for r in membership:
  45     assert r['source'] == native[r['record_id']]
  46     member_cluster[r['record_id']] = r['cluster_id']
  47     clusters[r['cluster_id']].append(r['record_id'])
  48 for cluster in clusters.values():
  49     sources = collections.Counter(native[rid] for rid in cluster)
  50     assert sources['discogs'] <= 1 and sources['musicbrainz'] <= 1
  51 
  52 fused = {r['_id']: r for r in rows(OUT / 'fused.csv')}
  53 assert set(fused) == set(clusters)
  54 valid_genres = {r['Genre Name'] for r in rows(ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv')}
  55 for collection in [normalized, fused]:
  56     for rid, r in collection.items():
  57         assert r['id'] and r['name']
  58         for a, spec in schema.items():
  59             value = r[a]
  60             if not value:
  61                 continue
  62             if spec['type'] == 'string':
  63                 assert len(value) >= spec.get('minLength', 0), (rid, a)
  64                 assert len(value) <= spec.get('maxLength', 100000), (rid, a)
  65             elif spec['type'] == 'integer':
  66                 number = int(value)
  67                 assert str(number) == value
  68                 assert spec['minimum'] <= number <= spec['maximum']
  69             elif spec['type'] == 'array':
  70                 items = json.loads(value)
  71                 assert spec['minItems'] <= len(items) <= spec['maxItems']
  72                 assert all(isinstance(t, str) and 1 <= len(t) <= spec['items']['maxLength'] for t in items)
  73         if r['release-date']:
  74             d = datetime.date.fromisoformat(r['release-date'])
  75             assert datetime.date(1900, 1, 1) <= d <= datetime.date(2016, 12, 31)
  76         assert not r['genre'] or r['genre'] in valid_genres
  77 
  78 candidates = set()
  79 for r in rows(OUT / 'blocking/candidates.csv'):
  80     pair = tuple(sorted([r['id1'], r['id2']]))
  81     assert pair not in candidates
  82     assert native[pair[0]] != native[pair[1]]
  83     candidates.add(pair)
  84 scored = {}
  85 for r in rows(OUT / 'matching/scored_pairs.csv'):
  86     pair = tuple(sorted([r['id1'], r['id2']]))
  87     assert pair not in scored
  88     assert 0 <= float(r['score']) <= 1 and r['decision'] in {'0', '1'}
  89     scored[pair] = (r['score'], r['decision'])
  90 assert set(scored) == candidates
  91 accepted = set()
  92 for r in rows(OUT / 'correspondences.csv'):
  93     pair = tuple(sorted([r['id1'], r['id2']]))
  94     assert pair not in accepted
  95     accepted.add(pair)
  96     assert scored[pair] == (r['score'], '1')
  97     assert member_cluster[pair[0]] == member_cluster[pair[1]]
  98 
  99 provenance = {}
 100 for r in rows(OUT / 'fusion/provenance.csv'):
 101     cid, a = r['_id'], r['attribute']
 102     assert (cid, a) not in provenance
 103     provenance[(cid, a)] = r['record_ids']
 104     for rid in r['record_ids'].split('|'):
 105         assert member_cluster[rid] == cid
 106         assert normalized[rid][a] == fused[cid][a], (cid, a, rid)
 107 for cid, r in fused.items():
 108     for a in schema:
 109         assert bool(r[a]) == ((cid, a) in provenance)
 110 print(json.dumps({'source_records': len(native), 'candidate_pairs': len(candidates),
 111                   'scored_pairs': len(scored), 'accepted_edges': len(accepted),
 112                   'entities': len(fused), 'extra_invariants': 'passed'}, indent=2))
<<<END FILE work/audit.py>>>
<<<FILE work/diagnose.py (82 lines)>>>
   1 #!/usr/bin/env python3
   2 """Source-only diagnostic views; does not use independent labels."""
   3 import argparse
   4 import collections
   5 import csv
   6 import json
   7 from pathlib import Path
   8 import numpy as np
   9 
  10 ROOT = Path(__file__).resolve().parent.parent
  11 SOURCES = ['discogs', 'lastfm', 'musicbrainz']
  12 records = []
  13 for source in SOURCES:
  14     for r in csv.DictReader((ROOT / f'submission/normalization/{source}.csv').open()):
  15         r['source'] = source
  16         records.append(r)
  17 F = np.load(ROOT / 'work/features.npz')
  18 X, pairs, names = F['X'], F['pairs'], list(F['names'])
  19 col = {n: X[:, k] for k, n in enumerate(names)}
  20 M = np.load(ROOT / 'work/matching_state.npz')
  21 scores, decisions = M['scores'], M['decisions']
  22 accepted = set(M['accepted'])
  23 
  24 def display(k, tracks=False):
  25     i, j = pairs[k]
  26     print(f'PAIR {k} score={scores[k]:.5f} decision={int(decisions[k])} accepted={k in accepted}')
  27     for p in [i, j]:
  28         r = records[p]
  29         print(' | '.join(r[n] for n in ['record_id', 'name', 'artist', 'release-date', 'release-country', 'duration']))
  30         if tracks:
  31             print(r['tracks'])
  32     print(' '.join(f'{n}={X[k,z]:.3f}' for z,n in enumerate(names) if n in {'title','artist','track_jaccard','track_fuzzy','track_count_ratio','duration_diff','year_diff','country'}))
  33 
  34 p = argparse.ArgumentParser()
  35 p.add_argument('mode', nargs='?', default='summary')
  36 p.add_argument('--n', type=int, default=30)
  37 p.add_argument('--seed', type=int, default=21)
  38 p.add_argument('--ids', nargs='*')
  39 p.add_argument('--tracks', action='store_true')
  40 a = p.parse_args()
  41 rng = np.random.default_rng(a.seed)
  42 if a.mode == 'summary':
  43     print('Records', len(records), 'pairs', len(pairs), 'decisions', int(decisions.sum()), 'accepted', len(accepted))
  44     source_pairs = collections.defaultdict(list)
  45     for k, (i,j) in enumerate(pairs):
  46         source_pairs[(records[i]['source'], records[j]['source'])].append(k)
  47     for s, ks in source_pairs.items():
  48         v = np.array(ks)
  49         print(s,'pairs',len(v),'decisions',sum(decisions[v]),'accepted',sum(k in accepted for k in ks))
  50         for field in ['title','artist','track_jaccard','track_fuzzy','track_count_ratio','duration_ratio','year_diff','country']:
  51             print(field, np.quantile(col[field][v[decisions[v]]],[0,.1,.25,.5,.75,.9,1]))
  52 elif a.mode == 'ids':
  53     for rid in a.ids:
  54         idx = [i for i,r in enumerate(records) if r['record_id'] == rid]
  55         candidates = [k for k,(i,j) in enumerate(pairs) if i in idx or j in idx]
  56         for k in sorted(candidates, key=lambda k:-scores[k])[:a.n]:
  57             display(k,a.tracks)
  58 else:
  59     if a.mode == 'borderline':
  60         ks = np.flatnonzero((scores >= .4) & (scores < .9))
  61     elif a.mode == 'accepted':
  62         ks = np.array(sorted(accepted))
  63     elif a.mode == 'lowartist':
  64         ks = np.array([k for k in accepted if col['artist'][k]<.8])
  65     elif a.mode == 'lowtrack':
  66         ks = np.array([k for k in accepted if col['both_tracks'][k] and col['track_fuzzy'][k]<.7])
  67     elif a.mode == 'dateconflict':
  68         ks = np.array([k for k in accepted if col['year_diff'][k]>1 or col['country'][k]<0])
  69     elif a.mode == 'missed':
  70         used = set(int(p) for k in accepted for p in pairs[k])
  71         best = {}
  72         for k,(i,j) in enumerate(pairs):
  73             for p in [i,j]:
  74                 if p not in used and records[p]['source']!='discogs':
  75                     if p not in best or scores[k]>scores[best[p]]:
  76                         best[p]=k
  77         ks=np.array([k for k in set(best.values()) if scores[k]>.2])
  78     else:
  79         raise ValueError(a.mode)
  80     print('Selected pool:',len(ks))
  81     for k in rng.choice(ks,size=min(a.n,len(ks)),replace=False):
  82         display(k,a.tracks)
<<<END FILE work/diagnose.py>>>
<<<FILE work/pipeline.py (649 lines)>>>
   1 #!/usr/bin/env python3
   2 """Reproducible release-level integration using only the supplied music tables."""
   3 import argparse
   4 import ast
   5 import collections
   6 import csv
   7 import datetime as dt
   8 import functools
   9 import hashlib
  10 import itertools
  11 import json
  12 import math
  13 import os
  14 from pathlib import Path
  15 import re
  16 import unicodedata
  17 import sys
  18 
  19 sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
  20 import ftfy
  21 import numpy as np
  22 from rapidfuzz import fuzz
  23 
  24 ROOT = Path(__file__).resolve().parent.parent
  25 OUT = ROOT / 'submission'
  26 WORK = ROOT / 'work'
  27 SCHEMA = json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())
  28 ATTRS = list(SCHEMA['properties'])
  29 MAP = {
  30     'discogs': {'rec_uid': 'id', 'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date', 'origin_loc': 'release-country', 'duration': 'duration', 'imprint': 'label', 'category': 'genre', 'tracks_track-name': 'tracks'},
  31     'lastfm': {'item_code': 'id', 'album_title': 'name', 'band': 'artist', 'album_length': 'duration', 'tracks_track-name': 'tracks'},
  32     'musicbrainz': {'Attribute_1': 'id', 'Attribute_2': 'name', 'Attribute_3': 'artist', 'Attribute_4': 'release-date', 'Attribute_5': 'release-country', 'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
  33 }
  34 
  35 
  36 def write_csv(relative, fields, rows):
  37     path = OUT / relative
  38     path.parent.mkdir(parents=True, exist_ok=True)
  39     tmp = path.with_name(path.name + '.tmp')
  40     with tmp.open('w', newline='', encoding='utf-8') as f:
  41         w = csv.writer(f)
  42         w.writerow(fields)
  43         w.writerows(rows)
  44     os.replace(tmp, path)
  45 
  46 
  47 @functools.lru_cache(maxsize=250000)
  48 def clean(value):
  49     return re.sub(r'\s+', ' ', ftfy.fix_text(str(value))).strip()
  50 
  51 
  52 @functools.lru_cache(maxsize=300000)
  53 def key(value):
  54     value = unicodedata.normalize('NFKD', clean(value).casefold())
  55     value = ''.join(c for c in value if not unicodedata.combining(c))
  56     value = value.replace('&', ' and ').replace('ß', 'ss')
  57     return ' '.join(re.findall(r'[^\W_]+', value, re.UNICODE))
  58 
  59 
  60 def title_key(value):
  61     return ' '.join(sorted(key(value).split()))
  62 
  63 
  64 def base_title(value):
  65     value = re.sub(r'\([^)]*\)|\[[^]]*\]', '', value)
  66     return ' '.join(t for t in key(value).split() if t not in {'the', 'a', 'an'})
  67 
  68 
  69 def artist_name(value, source):
  70     value = clean(value)
  71     if source == 'musicbrainz':
  72         value = re.sub(r'\s*\(and others\)', '', value, flags=re.I)
  73         value = re.sub(r'\bfeat\.\s*', '', value, flags=re.I).strip()
  74     if source == 'lastfm':
  75         value = re.sub(r'\s*\(\.$', '', value).strip()
  76     parts = []
  77     for part in value.split('|'):
  78         part = re.sub(r'\s*\(\d+\)', '', part).strip()
  79         if source == 'musicbrainz' and ', ' in part and not re.match(r'^\d{1,3},\d{3}', part):
  80             chunks = part.split(', ')
  81             if len(chunks) == 2 and chunks[1].lower() not in {'jr.', 'jr', 'sr.', 'sr', 'the creator'} and ' & ' not in chunks[1]:
  82                 part = chunks[1] + ' ' + chunks[0]
  83             elif len(chunks) == 3 and chunks[-1] in {'II', 'III', 'IV'}:
  84                 part = chunks[1] + ' ' + chunks[0] + ' ' + chunks[-1]
  85         part = re.sub(r'^(.*), (The|A|An)$', r'\2 \1', part, flags=re.I)
  86         parts.append(part)
  87     return ' | '.join(parts)
  88 
  89 
  90 @functools.lru_cache(maxsize=100000)
  91 def artist_tokens(value):
  92     return tuple(t for t in key(value).split() if t not in {'the', 'and'})
  93 
  94 
  95 @functools.lru_cache(maxsize=500000)
  96 def artist_similarity(a, b):
  97     if not a or not b:
  98         return 0.0
  99     if a == b:
 100         return 1.0
 101     aa, bb = artist_tokens(a), artist_tokens(b)
 102     if a.startswith('the ') and bb and bb[0] == 't' and len(bb) == len(aa) + 1:
 103         bb = bb[1:]
 104     if b.startswith('the ') and aa and aa[0] == 't' and len(aa) == len(bb) + 1:
 105         aa = aa[1:]
 106     if aa == bb:
 107         return 1.0
 108     for short, long in [(aa, bb), (bb, aa)]:
 109         if len(short) >= 2 and len(short) + 1 == len(long) and len(short[0]) == 1 and short[0] == long[0][0] and short[1:] == long[2:]:
 110             return .96
 111     if not aa or not bb:
 112         return 0.0
 113     if len(aa) == len(bb):
 114         vals = []
 115         for x, y in zip(aa, bb):
 116             if x == y:
 117                 vals.append(1.0)
 118             elif x[0] == y[0] and min(len(x), len(y)) == 1:
 119                 vals.append(.96)
 120             else:
 121                 vals.append(fuzz.ratio(x, y) / 100)
 122         aligned = sum(vals) / len(vals)
 123         if min(vals) >= .95:
 124             return aligned
 125     else:
 126         aligned = 0
 127     return max(aligned, fuzz.ratio(a, b) / 100, .97 * fuzz.token_sort_ratio(a, b) / 100)
 128 
 129 
 130 @functools.lru_cache(maxsize=500000)
 131 def credit_similarity(a, b):
 132     full = artist_similarity(key(a), key(b))
 133     if '|' not in a and '|' not in b:
 134         return full
 135     component = max(artist_similarity(key(x), key(y)) for x in a.split('|') for y in b.split('|'))
 136     return max(full, .98 * component)
 137 
 138 
 139 COUNTRY = {
 140     'UK': 'United Kingdom of Great Britain and Northern Ireland',
 141     'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
 142     'US': 'United States of America', 'USA': 'United States of America',
 143     'United States': 'United States of America',
 144     'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
 145     'North Korea': "Korea, Democratic People's Republic of", 'Taiwan': 'Taiwan, Province of China',
 146     'Iran': 'Iran, Islamic Republic of', 'Venezuela': 'Venezuela, Bolivarian Republic of',
 147     'Bolivia': 'Bolivia, Plurinational State of', 'Tanzania': 'Tanzania, United Republic of',
 148     'Vietnam': 'Viet Nam', 'Moldova': 'Moldova, Republic of',
 149 }
 150 EUROPE = {'United Kingdom of Great Britain and Northern Ireland', 'Germany', 'France', 'Netherlands', 'Italy', 'Spain', 'Sweden', 'Poland', 'Belgium', 'Finland', 'Portugal', 'Denmark', 'Switzerland', 'Norway', 'Austria', 'Ireland', 'Greece', 'Hungary', 'Czech Republic', 'Romania', 'Bulgaria', 'Croatia', 'Slovenia', 'Slovakia', 'Lithuania', 'Latvia', 'Estonia', 'Luxembourg', 'Iceland', 'Malta'}
 151 MARKETS = {
 152     'Europe': EUROPE,
 153     'Scandinavia': {'Sweden', 'Denmark', 'Norway', 'Finland', 'Iceland'},
 154     'Benelux': {'Belgium', 'Netherlands', 'Luxembourg'},
 155     'Australasia': {'Australia', 'New Zealand'},
 156 }
 157 
 158 
 159 @functools.lru_cache(maxsize=1000)
 160 def market_members(value):
 161     if value in MARKETS:
 162         return frozenset(MARKETS[value])
 163     if ' & ' in value or ', ' in value and any(x in value for x in ['USA', 'UK', 'Germany, Austria']):
 164         parts = re.split(r'\s*&\s*|,\s*', value)
 165         return frozenset().union(*(market_members(COUNTRY.get(p, p)) for p in parts if p))
 166     return frozenset({COUNTRY.get(value, value)})
 167 
 168 
 169 def country_similarity(a, b):
 170     if not a or not b:
 171         return 0
 172     if a == b:
 173         return 1
 174     aa, bb = market_members(a), market_members(b)
 175     if aa & bb:
 176         return .65 if aa <= bb or bb <= aa else .35
 177     return -1
 178 
 179 
 180 GENRES = {
 181     'Electronic': 'Electronic / Dance', 'Hip Hop': 'Hip Hop / Rap',
 182     'Funk / Soul': 'R&B / Soul', 'Folk, World, & Country': 'Folk',
 183     'Reggae': 'Reggae / Dub', 'Stage & Screen': 'Soundtrack / Score',
 184     'Non-Music': 'Experimental / Avant-Garde', 'Latin': 'World Music',
 185     "Children's": 'Pop', 'Brass & Military': 'Classical',
 186 }
 187 
 188 
 189 def date_value(value):
 190     value = clean(value)
 191     if not value:
 192         return '', 0
 193     parts = value.split('-')
 194     precision = len(parts)
 195     try:
 196         year = int(parts[0]); month = int(parts[1]) if len(parts) >= 2 else 1
 197         day = int(parts[2]) if len(parts) >= 3 else 1
 198         if not month:
 199             month = 1; precision = 1
 200         if not day:
 201             day = 1; precision = min(precision, 2)
 202         result = dt.date(year, month, day)
 203         if not 1900 <= year <= 2016:
 204             return '', 0
 205         # January 1 commonly represents a year-only date in the source export.
 206         if month == day == 1:
 207             precision = 1
 208         elif day == 1:
 209             precision = min(precision, 2)
 210         return result.isoformat(), precision
 211     except (ValueError, IndexError):
 212         return '', 0
 213 
 214 
 215 def normalize():
 216     write_csv('sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
 217               ((s, c, 'music_release', a, '1.0') for s, mapping in MAP.items() for c, a in mapping.items()))
 218     records = []
 219     for source, mapping in MAP.items():
 220         with (ROOT / f'task/input/data/{source}.csv').open(newline='') as f:
 221             for original in csv.DictReader(f):
 222                 r = dict.fromkeys(ATTRS, '')
 223                 for column, attribute in mapping.items():
 224                     r[attribute] = original[column] if attribute == 'tracks' else clean(original[column])
 225                 r['source'] = source
 226                 r['record_id'] = original[next(c for c, a in mapping.items() if a == 'id')]
 227                 r['id'] = r['record_id']
 228                 r['artist'] = artist_name(r['artist'], source)
 229                 if source == 'lastfm':
 230                     r['name'] = re.sub(r'^(?:\[explicit\]|\*popular\*|Album:|- new -)\s*', '', r['name'], flags=re.I)
 231                     # The doubled-space delimiter is an observed source wrapper.
 232                     raw_name = ftfy.fix_text(original['album_title'])
 233                     if ' -  ' in raw_name:
 234                         r['name'] = clean(raw_name.split(' -  ', 1)[1])
 235                     else:
 236                         m = re.match(r'^(.*?)\s+-\s+(.*)$', r['name'])
 237                         if m and artist_similarity(key(m[1]), key(r['artist'])) >= .94:
 238                             r['name'] = m[2]
 239                 if source == 'musicbrainz':
 240                     r['name'] = re.sub(r'\s*\((?:orig\.|album|release)\)$', '', r['name'], flags=re.I)
 241                 r['name'] = clean(r['name'])
 242                 r['release-date'], r['date_precision'] = date_value(r['release-date'])
 243                 r['release-country'] = COUNTRY.get(r['release-country'], r['release-country'])
 244                 try:
 245                     duration = round(float(r['duration']))
 246                     r['duration'] = str(duration) if 0 < duration <= 86400 else ''
 247                 except ValueError:
 248                     r['duration'] = ''
 249                 if r['genre']:
 250                     first = r['genre'].split('|')[0]
 251                     r['genre'] = GENRES.get(first, first)
 252                 r['label'] = '|'.join(dict.fromkeys(clean(x) for x in r['label'].split('|') if clean(x)))
 253                 try:
 254                     tracks = ast.literal_eval(original[next(c for c, a in mapping.items() if a == 'tracks')])
 255                 except (SyntaxError, ValueError):
 256                     tracks = []
 257                 r['track_list'] = [clean(t) for t in tracks if isinstance(t, str) and clean(t)]
 258                 r['tracks'] = json.dumps(r['track_list'], ensure_ascii=False) if r['track_list'] else ''
 259                 r['tk'] = key(r['name'])
 260                 r['tb'] = base_title(r['name'])
 261                 r['ak'] = key(r['artist'])
 262                 r['track_keys'] = [key(t) for t in r['track_list']]
 263                 r['track_set'] = set(r['track_keys']) - {'untitled', 'unknown', 'intro', 'outro', ''}
 264                 r['dur'] = int(r['duration'] or 0)
 265                 records.append(r)
 266     # Expand a shorthand only when the title/track context identifies one full credit.
 267     title_artists = collections.defaultdict(list)
 268     track_artists = collections.defaultdict(list)
 269     for r in records:
 270         if r['source'] != 'lastfm':
 271             title_artists[title_key(r['name'])].append(r)
 272             if len(r['track_set']) >= 2:
 273                 track_artists[tuple(sorted(r['track_set']))].append(r)
 274     expanded = 0
 275     for r in records:
 276         if r['source'] != 'lastfm':
 277             continue
 278         refs = title_artists.get(title_key(r['name']), []) + track_artists.get(tuple(sorted(r['track_set'])), [])
 279         choices = {}
 280         for ref in refs:
 281             compatible = artist_similarity(r['ak'], ref['ak']) >= .94
 282             if r['artist'].endswith(' .') and len(artist_tokens(r['ak'])) >= 2:
 283                 compatible |= ref['ak'].startswith(r['ak'] + ' ')
 284             if compatible:
 285                 choices[ref['ak']] = ref['artist']
 286         if len(choices) == 1:
 287             ak, artist = next(iter(choices.items()))
 288             if len(artist) > len(r['artist']) and ak != r['ak']:
 289                 r['artist'], r['ak'] = artist, ak
 290                 expanded += 1
 291     print('Context-resolved Last.fm artist abbreviations', expanded, flush=True)
 292     for source in MAP:
 293         write_csv(f'normalization/{source}.csv', ['record_id'] + ATTRS,
 294                   ([r['record_id']] + [r[a] for a in ATTRS] for r in records if r['source'] == source))
 295     print('Normalized', collections.Counter(r['source'] for r in records), flush=True)
 296     return records
 297 
 298 
 299 def make_candidates(records):
 300     from scipy.sparse import csr_matrix
 301     from sklearn.feature_extraction.text import TfidfVectorizer
 302     pairs = set()
 303     def add(i, j):
 304         if records[i]['source'] != records[j]['source']:
 305             pairs.add((min(i, j), max(i, j)))
 306     for field in ['tk', 'tb', 'ak']:
 307         blocks = collections.defaultdict(list)
 308         for i, r in enumerate(records):
 309             val = title_key(r[field]) if field != 'ak' else r[field]
 310             if val:
 311                 blocks[val].append(i)
 312         for block in blocks.values():
 313             for i, j in itertools.combinations(block, 2):
 314                 add(i, j)
 315         print('Blocking', field, len(pairs), flush=True)
 316     # Initial-compatible artists, including abbreviated Last.fm credits.
 317     blocks = collections.defaultdict(list)
 318     for i, r in enumerate(records):
 319         sig = ''.join(t[0] for t in artist_tokens(r['ak']))
 320         if sig:
 321             blocks[sig].append(i)
 322     for block in blocks.values():
 323         for i, j in itertools.combinations(block, 2):
 324             a, b = records[i], records[j]
 325             if a['source'] != b['source'] and fuzz.ratio(a['tb'], b['tb']) >= 48:
 326                 add(i, j)
 327     print('Blocking initials', len(pairs), flush=True)
 328     # Track retrieval is independent of artist/title and tolerates bad album names.
 329     inverted = collections.defaultdict(list)
 330     for i, r in enumerate(records):
 331         for t in r['track_set']:
 332             inverted[t].append(i)
 333     for t, block in inverted.items():
 334         if len(t) >= 5 and len(block) <= 100:
 335             for i, j in itertools.combinations(block, 2):
 336                 add(i, j)
 337     print('Blocking tracks', len(pairs), flush=True)
 338     # Character retrieval catches typos, omitted subtitles, and different punctuation.
 339     vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), min_df=2, dtype=np.float32)
 340     X = vectorizer.fit_transform(r['tk'] for r in records)
 341     by_source = {s: np.array([i for i, r in enumerate(records) if r['source'] == s]) for s in MAP}
 342     for s1, s2 in itertools.combinations(MAP, 2):
 343         ii, jj = by_source[s1], by_source[s2]
 344         for start in range(0, len(ii), 256):
 345             sim = (X[ii[start:start + 256]] @ X[jj].T).tocsr()
 346             for z in range(sim.shape[0]):
 347                 lo, hi = sim.indptr[z:z+2]
 348                 vals, idx = sim.data[lo:hi], sim.indices[lo:hi]
 349                 if len(vals) > 14:
 350                     select = np.argpartition(vals, -14)[-14:]
 351                 else:
 352                     select = range(len(vals))
 353                 for p in select:
 354                     if vals[p] >= .30:
 355                         add(int(ii[start + z]), int(jj[idx[p]]))
 356         print('Blocking fuzzy', s1, s2, len(pairs), flush=True)
 357     pairs = sorted(pairs)
 358     write_csv('blocking/candidates.csv', ['id1', 'id2'],
 359               ((records[i]['id'], records[j]['id']) for i, j in pairs))
 360     return pairs
 361 
 362 
 363 FEATURES = ['title', 'title_sort', 'title_base', 'title_partial', 'artist', 'artist_exact',
 364             'track_jaccard', 'track_contain', 'track_count_ratio', 'track_order', 'track_fuzzy',
 365             'track_intersection', 'track_n1', 'track_n2', 'duration_sim', 'duration_diff',
 366             'duration_ratio', 'year_diff', 'date_equal', 'date_precision', 'country', 'both_tracks',
 367             'both_duration', 'both_date', 'both_country', 'title_exact', 'artist_generic',
 368             'title_containment', 'title_token_ratio', 'version_conflict', 'country_compat', 'lastfm_pair']
 369 
 370 
 371 def pair_features(a, b):
 372     sa, sb = a['track_set'], b['track_set']
 373     inter = len(sa & sb)
 374     both_tracks = bool(sa and sb)
 375     tj = inter / max(1, len(sa | sb))
 376     tc = inter / max(1, min(len(sa), len(sb))) if both_tracks else 0
 377     nr = min(len(sa), len(sb)) / max(1, len(sa), len(sb))
 378     order = sum(x == y for x, y in zip(a['track_keys'], b['track_keys'])) / max(1, len(a['track_keys']), len(b['track_keys'])) if both_tracks else 0
 379     tf = 0
 380     if both_tracks:
 381         # Relaxed token matching is used as supporting, never sole issue evidence.
 382         if tj == 1:
 383             tf = 1
 384         elif inter >= .85 * min(len(sa), len(sb)) and nr >= .85:
 385             tf = (tj + tc) / 2
 386         else:
 387             small, large = (sa, sb) if len(sa) <= len(sb) else (sb, sa)
 388             available = sorted(large)
 389             total = 0
 390             for t in sorted(small):
 391                 if not available:
 392                     break
 393                 scores = [fuzz.ratio(t, u) / 100 for u in available]
 394                 p = int(np.argmax(scores))
 395                 if scores[p] >= .70:
 396                     total += scores[p]
 397                     available.pop(p)
 398             tf = total / max(len(sa), len(sb))
 399     da, db = a['dur'], b['dur']
 400     diff = abs(da - db) if da and db else -1
 401     dr = min(da, db) / max(da, db) if da and db else 0
 402     ds = math.exp(-diff / max(20, .03 * max(da, db))) if diff >= 0 else 0
 403     dates = bool(a['release-date'] and b['release-date'])
 404     yd = abs(int(a['release-date'][:4]) - int(b['release-date'][:4])) if dates else -1
 405     country = 0
 406     if a['release-country'] and b['release-country']:
 407         country = 1 if a['release-country'] == b['release-country'] else -1
 408     generic = int(a['ak'] in {'various', 'various artists', 'unknown artist'} or b['ak'] in {'various', 'various artists', 'unknown artist'})
 409     ta, tb = set(a['tk'].split()), set(b['tk'].split())
 410     title_containment = len(ta & tb) / max(1, min(len(ta), len(tb)))
 411     title_token_ratio = min(len(ta), len(tb)) / max(1, len(ta), len(tb))
 412     versions = {'live', 'remixes', 'remix', 'acoustic', 'instrumental', 'tour', 'deluxe', 'remastered'}
 413     version_conflict = int(bool((ta & versions) ^ (tb & versions)))
 414     return [fuzz.ratio(a['tk'], b['tk']) / 100,
 415             fuzz.token_sort_ratio(a['tk'], b['tk']) / 100,
 416             fuzz.ratio(a['tb'], b['tb']) / 100,
 417             fuzz.partial_ratio(a['tk'], b['tk']) / 100,
 418             credit_similarity(a['artist'], b['artist']), int(a['ak'] == b['ak']),
 419             tj, tc, nr, order, tf, inter, len(sa), len(sb), ds, diff, dr, yd,
 420             int(dates and a['release-date'] == b['release-date']),
 421             min(a['date_precision'], b['date_precision']) if dates else 0,
 422             country, int(both_tracks), int(bool(da and db)), int(dates),
 423             int(bool(a['release-country'] and b['release-country'])),
 424             int(a['tk'] == b['tk']), generic, title_containment, title_token_ratio,
 425             version_conflict, country_similarity(a['release-country'], b['release-country']),
 426             int('lastfm' in {a['source'], b['source']})]
 427 
 428 
 429 def feature_matrix(records, pairs):
 430     cache = WORK / 'features.npz'
 431     ids = np.array([(i, j) for i, j in pairs], dtype=np.int32)
 432     payload = [[r[a] for a in ATTRS] + [r['date_precision']] for r in records]
 433     signature = hashlib.sha256((json.dumps(payload, ensure_ascii=False) + 'features-v3').encode()).hexdigest()
 434     if cache.exists():
 435         old = np.load(cache)
 436         if 'signature' in old and str(old['signature']) == signature and old['pairs'].shape == ids.shape and np.array_equal(old['pairs'], ids) and list(old['names']) == FEATURES:
 437             return old['X']
 438     X = np.zeros((len(pairs), len(FEATURES)), dtype=np.float32)
 439     for k, (i, j) in enumerate(pairs):
 440         X[k] = pair_features(records[i], records[j])
 441         if (k + 1) % 100000 == 0:
 442             print('Features', k + 1, '/', len(pairs), flush=True)
 443     np.savez_compressed(cache, pairs=ids, X=X, names=FEATURES, signature=signature)
 444     return X
 445 
 446 
 447 def base_score(v):
 448     f = dict(zip(FEATURES, v))
 449     title = max(f['title'], .98 * f['title_sort'], .96 * f['title_base'])
 450     artist = f['artist']
 451     track = max(f['track_jaccard'], f['track_fuzzy'])
 452     nsmall = min(f['track_n1'], f['track_n2'])
 453     if f['lastfm_pair'] and nsmall >= 2 and f['track_contain'] >= .85 and f['track_count_ratio'] >= .3 and artist >= .8:
 454         track = max(track, .90 * f['track_contain'] + .10 * f['track_count_ratio'])
 455     if f['title_containment'] == 1 and f['title_token_ratio'] >= .4 and track >= .6:
 456         title = max(title, .94)
 457     elif f['title_containment'] == 1 and f['title_token_ratio'] >= .65 and artist >= .94:
 458         title = max(title, .94)
 459     if nsmall >= 4 and f['track_intersection'] >= 4 and track >= .8 and title >= .94:
 460         artist = max(artist, .65)
 461     logit = -12 + 6 * title + 6 * artist
 462     if f['both_tracks']:
 463         logit += 7 * track - 2.2
 464         if track < .3:
 465             logit -= 4
 466         if f['track_count_ratio'] < .35 and f['track_contain'] < .8:
 467             logit -= 2
 468     else:
 469         logit += 3.1 if title >= .97 and artist >= .94 else (2.0 if title >= .92 and artist >= .94 else 0)
 470     if f['both_duration']:
 471         logit += 1.7 * f['duration_sim']
 472         if f['duration_ratio'] < .65:
 473             logit -= 1.3
 474     if f['both_date']:
 475         if f['year_diff'] == 0:
 476             logit += 1.7
 477         elif f['year_diff'] <= 1:
 478             logit -= 1.8
 479         else:
 480             logit -= 3 + .5 * f['year_diff']
 481         if f['date_equal']:
 482             logit += 1.2
 483     logit += (1.4 if f['country_compat'] > 0 else 1.8) * f['country_compat']
 484     if f['version_conflict']:
 485         logit -= .8 if track >= .95 else 2.6
 486     if f['artist_generic']:
 487         logit -= 2 if nsmall < 3 else .5
 488     if artist < .60 and (nsmall < 3 or track < .8):
 489         logit = min(logit, -4)
 490     if title < .55 and not (track > .90 and nsmall >= 3 and artist > .8):
 491         logit = min(logit, -2)
 492     if f['both_date'] and f['year_diff'] > 2:
 493         logit = min(logit, -.8)
 494     if not f['lastfm_pair'] and f['both_tracks']:
 495         if f['track_count_ratio'] < .85:
 496             logit -= 1.0
 497             if f['both_duration'] and f['duration_ratio'] < .85 and (f['year_diff'] > 0 or f['country_compat'] < 0):
 498                 logit = min(logit, -.8)
 499         if f['both_duration'] and f['duration_ratio'] < .65 and (f['track_jaccard'] < .95 or f['track_fuzzy'] < .97 or f['version_conflict']):
 500             logit = min(logit, -.8)
 501     return 1 / (1 + math.exp(-max(-40, min(40, logit))))
 502 
 503 
 504 def match(records, pairs, X):
 505     scores = np.array([base_score(v) for v in X])
 506     decisions = scores >= .82
 507     write_csv('matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
 508               ((records[i]['id'], records[j]['id'], f'{scores[k]:.8f}', int(decisions[k])) for k, (i, j) in enumerate(pairs)))
 509     # Resolve issue-bearing sources first. Last.fm can repeat an API result.
 510     parent = list(range(len(records)))
 511     sources = [{r['source']} for r in records]
 512     anchor_members = [{r['source']: i} if r['source'] != 'lastfm' else {} for i, r in enumerate(records)]
 513     pair_index = {pair: k for k, pair in enumerate(pairs)}
 514     def find(x):
 515         while parent[x] != x:
 516             parent[x] = parent[parent[x]]
 517             x = parent[x]
 518         return x
 519     accepted = []
 520     def accept(k):
 521         i, j = pairs[k]; a, b = find(i), find(j)
 522         if a == b:
 523             accepted.append(k)
 524         elif not ((sources[a] & sources[b]) - {'lastfm'}):
 525             anchors = {**anchor_members[a], **anchor_members[b]}
 526             if 'discogs' in anchors and 'musicbrainz' in anchors:
 527                 x, y = sorted([anchors['discogs'], anchors['musicbrainz']])
 528                 anchor_k = pair_index.get((x, y))
 529                 compatibility = scores[anchor_k] if anchor_k is not None else base_score(pair_features(records[x], records[y]))
 530                 if compatibility < .65:
 531                     return
 532             parent[b] = a
 533             sources[a] |= sources[b]
 534             anchor_members[a] = anchors
 535             accepted.append(k)
 536     positives = list(np.flatnonzero(decisions))
 537     issue_edges = [k for k in positives if not X[k, FEATURES.index('lastfm_pair')]]
 538     for k in sorted(issue_edges, key=lambda k: (-scores[k], pairs[k])):
 539         accept(k)
 540     # A Last.fm record supported by both issue-bearing sources gets consensus credit.
 541     groups = collections.defaultdict(list)
 542     for k in positives:
 543         if X[k, FEATURES.index('lastfm_pair')]:
 544             i, j = pairs[k]
 545             lf, other = (i, j) if records[i]['source'] == 'lastfm' else (j, i)
 546             groups[(lf, find(other))].append(k)
 547     def group_rank(item):
 548         group, ks = item
 549         logits = sorted((math.log(max(1e-9, scores[k]) / max(1e-9, 1 - scores[k])) for k in ks), reverse=True)
 550         rank = logits[0] + (.6 * max(0, logits[1]) if len(logits) > 1 else 0)
 551         return -rank, group
 552     for _, ks in sorted(groups.items(), key=group_rank):
 553         for k in sorted(ks, key=lambda k: (-scores[k], pairs[k])):
 554             accept(k)
 555     clusters = collections.defaultdict(list)
 556     for i in range(len(records)):
 557         clusters[find(i)].append(i)
 558     write_csv('correspondences.csv', ['id1', 'id2', 'score'],
 559               ((records[pairs[k][0]]['id'], records[pairs[k][1]]['id'], f'{scores[k]:.8f}') for k in sorted(accepted)))
 560     print('Matches', int(decisions.sum()), 'accepted edges', len(accepted), 'clusters', len(clusters),
 561           'sizes', collections.Counter(map(len, clusters.values())), flush=True)
 562     np.savez_compressed(WORK / 'matching_state.npz', scores=scores, decisions=decisions, accepted=np.array(accepted, dtype=np.int32))
 563     return list(clusters.values())
 564 
 565 
 566 def resolve_value(attribute, members):
 567     nonempty = [r for r in members if r[attribute]]
 568     if not nonempty:
 569         return '', []
 570     priority = {'discogs': 3, 'musicbrainz': 2, 'lastfm': 1}
 571     def votes(r, agrees):
 572         return len({q['source'] for q in nonempty if agrees(q, r)})
 573     if attribute == 'id':
 574         chosen = max(nonempty, key=lambda r: priority[r['source']])
 575     elif attribute == 'artist':
 576         chosen = max(nonempty, key=lambda r: (not bool(re.search(r'\b\w\.', r[attribute])), priority[r['source']], len(r[attribute])))
 577     elif attribute == 'release-date':
 578         chosen = max(nonempty, key=lambda r: (r['date_precision'], votes(r, lambda q, p: q[attribute] == p[attribute]), priority[r['source']] ))
 579     elif attribute == 'duration':
 580         chosen = max(nonempty, key=lambda r: (votes(r, lambda q, p: abs(q['dur'] - p['dur']) <= max(5, .005 * p['dur'])), priority[r['source']] ))
 581     elif attribute == 'tracks':
 582         chosen = max(nonempty, key=lambda r: (votes(r, lambda q, p: set(t.casefold() for t in q['track_list']) == set(t.casefold() for t in p['track_list'])), priority[r['source']] ))
 583     else:
 584         chosen = max(nonempty, key=lambda r: (votes(r, lambda q, p: key(q[attribute]) == key(p[attribute])), priority[r['source']] ))
 585     return chosen[attribute], [r['id'] for r in nonempty if r[attribute] == chosen[attribute]]
 586 
 587 
 588 def fuse(records, clusters):
 589     membership, fused, provenance = [], [], []
 590     for cluster in sorted(clusters, key=lambda c: min(c)):
 591         members = [records[i] for i in cluster]
 592         entity = min(members, key=lambda r: ({'discogs': 0, 'musicbrainz': 1, 'lastfm': 2}[r['source']], r['id']))['id']
 593         cid = 'release_' + entity
 594         for r in members:
 595             membership.append([r['id'], r['source'], cid])
 596         values = []
 597         for a in ATTRS:
 598             value, ids = resolve_value(a, members)
 599             values.append(value)
 600             if value:
 601                 provenance.append([cid, a, '|'.join(ids)])
 602         fused.append([cid] + values)
 603     write_csv('membership.csv', ['record_id', 'source', 'cluster_id'], membership)
 604     write_csv('fused.csv', ['_id'] + ATTRS, fused)
 605     write_csv('fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)
 606 
 607 
 608 def write_report(records, pairs, clusters):
 609     state = np.load(WORK / 'matching_state.npz')
 610     counts = collections.Counter(r['source'] for r in records)
 611     possible = sum(counts[a] * counts[b] for a, b in itertools.combinations(counts, 2))
 612     sizes = collections.Counter(map(len, clusters))
 613     linked = collections.Counter()
 614     multi_lastfm = 0
 615     for cluster in clusters:
 616         members = [records[i] for i in cluster]
 617         if len({r['source'] for r in members}) > 1:
 618             linked.update(r['source'] for r in members)
 619         multi_lastfm += sum(r['source'] == 'lastfm' for r in members) > 1
 620     lines = ['\n## Final run measurements (source-only)\n',
 621              '| Source | Records | Nonempty tracklists | Positive durations | Nonempty dates | Records in multisource entities |',
 622              '|---|---:|---:|---:|---:|---:|']
 623     for source in MAP:
 624         rr = [r for r in records if r['source'] == source]
 625         lines.append(f"| {source} | {len(rr):,} | {sum(bool(r['tracks']) for r in rr):,} | {sum(bool(r['duration']) for r in rr):,} | {sum(bool(r['release-date']) for r in rr):,} | {linked[source]:,} |")
 626     lines.extend(['', f'- Full candidate set / scored pairs: **{len(pairs):,}** of {possible:,} possible cross-source pairs ({100 * (1 - len(pairs) / possible):.3f}% pair reduction; not a recall estimate).',
 627                   f"- Positive pre-clustering decisions: **{int(state['decisions'].sum()):,}**.",
 628                   f"- Accepted scored edges: **{len(state['accepted']):,}**.",
 629                   f'- Fused entities: **{len(clusters):,}**, including **{sizes[1]:,}** singletons.',
 630                   f'- Entities with repeated Last.fm observations: **{multi_lastfm:,}**.',
 631                   '- Entity sizes (members → entities): ' + ', '.join(f'{n} → {count:,}' for n, count in sorted(sizes.items())) + '.',
 632                   '- These counts measure pipeline behavior and coverage, not correctness against unavailable reference labels.', ''])
 633     report_tmp = OUT / 'report.md.tmp'
 634     report_tmp.write_text((WORK / 'report.md').read_text() + '\n'.join(lines))
 635     os.replace(report_tmp, OUT / 'report.md')
 636 
 637 
 638 def main():
 639     OUT.mkdir(parents=True, exist_ok=True)
 640     records = normalize()
 641     pairs = make_candidates(records)
 642     X = feature_matrix(records, pairs)
 643     clusters = match(records, pairs, X)
 644     fuse(records, clusters)
 645     write_report(records, pairs, clusters)
 646 
 647 
 648 if __name__ == '__main__':
 649     main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/verify_rebuild.py (38 lines)>>>
   1 #!/usr/bin/env python3
   2 """Verify an offline rebuild with both submission and feature cache absent."""
   3 import hashlib
   4 import json
   5 from pathlib import Path
   6 import subprocess
   7 
   8 ROOT = Path(__file__).resolve().parent.parent
   9 WORK = ROOT / 'work'
  10 OUT = ROOT / 'submission'
  11 backup = WORK / 'rebuild_reference'
  12 cache = WORK / 'features.npz'
  13 cache_backup = WORK / 'features_reference.npz'
  14 assert not backup.exists() and not cache_backup.exists()
  15 
  16 def manifest(directory):
  17     return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
  18             for p in sorted(directory.rglob('*')) if p.is_file()}
  19 
  20 before = manifest(OUT)
  21 assert before and all(not p.endswith('.tmp') for p in before)
  22 (WORK / 'repro_manifest.json').write_text(json.dumps(before, indent=2, sort_keys=True) + '\n')
  23 OUT.rename(backup)
  24 if cache.exists():
  25     cache.rename(cache_backup)
  26 with (WORK / 'clean_rebuild.log').open('w') as f:
  27     subprocess.run(['bash', str(WORK / 'rebuild.sh')], cwd=ROOT, stdout=f, stderr=subprocess.STDOUT, check=True)
  28 after = manifest(OUT)
  29 assert before == after, {
  30     'missing': sorted(before.keys() - after.keys()),
  31     'extra': sorted(after.keys() - before.keys()),
  32     'changed': sorted(k for k in before.keys() & after.keys() if before[k] != after[k]),
  33 }
  34 result = {'clean_rebuild': 'passed', 'files_compared': len(before),
  35           'comparison': 'SHA-256 exact bytes', 'submission_initially_absent': True,
  36           'feature_cache_initially_absent': True}
  37 (WORK / 'repro_check.json').write_text(json.dumps(result, indent=2) + '\n')
  38 print(json.dumps(result, indent=2))
<<<END FILE work/verify_rebuild.py>>>
<<<FILE work/rebuild_reference/report.md (66 lines)>>>
   1 # Music release integration
   2 
   3 ## Scope and evidence
   4 An entity is a specific issue of an album, EP, or single, not an artist/title family. The pipeline uses only the three supplied CSVs, their metadata, and the supplied target schema/taxonomy. No reference answers, independent labels, external music lookups, or evaluation services were used. No model was trained. `torch.cuda.is_available()` returned true; the implemented method is CPU-based and does not need the GPU or embeddings endpoint.
   5 
   6 ## 1. Schema matching
   7 The source metadata explicitly identifies each column's semantics, including the opaque MusicBrainz column names. Every supplied column maps to its corresponding target attribute with confidence 1.0. Source IDs map to target `id`; the separate `record_id` column preserves the original ID byte-for-byte. MusicBrainz and Last.fm do not supply label or genre. Last.fm does not supply release date or country. These attributes remain empty in those sources' normalization files.
   8 
   9 ## 2. Normalization
  10 - Parse serialized Python track lists with `ast.literal_eval` **before** repairing their individual strings. This preserves list syntax even when encoding repair uncurls apostrophes. All source tracks are retained except empty strings, and mix/version annotations are preserved. Lists are serialized as JSON.
  11 - Repair repeated UTF-8 mojibake using the locally saved `ftfy` package; normalize whitespace without title-casing names.
  12 - Reorder MusicBrainz surname-first credits, including trailing articles, while preserving comma-separated band credits where identifiable. Remove Discogs numeric artist disambiguation suffixes. Remove the observed MusicBrainz `(and others)` and dangling `feat.` decorations.
  13 - Remove Last.fm artist-title wrappers and the observed leading `[explicit]`, `*popular*`, `Album:`, and `- new -` decorations. Remove MusicBrainz's observed terminal `(orig.)`, `(album)`, and `(release)` decorations. Genuine remix/live/edition subtitles remain.
  14 - Expand an abbreviated Last.fm artist only when an exact normalized title or a complete track signature and compatible artist initials identify one unique full credit among the supplied Discogs/MusicBrainz records. No missing dates, countries, labels, durations, or genres are copied into normalization from other sources.
  15 - Convert dates to valid `YYYY-MM-DD`, filling absent months/days with January/the first day. Retain inferred precision internally: January 1 is treated as potentially year-only, and other first-of-month dates as potentially month-only. Invalid/out-of-range dates are empty.
  16 - Treat zero and invalid/out-of-range durations as missing; serialize positive durations as integer seconds, without `.0`.
  17 - Expand country abbreviations and reconcile equivalent country names. Preserve regional/composite release markets. During matching, markets such as Europe, Scandinavia, Benelux, and USA & Canada can overlap a specific country without being identical to it.
  18 - Select the first source genre and map it to the taxonomy's **Genre Name** level. Examples: Electronic → Electronic / Dance; Hip Hop → Hip Hop / Rap; Funk / Soul → R&B / Soul; Reggae → Reggae / Dub. Ambiguous Folk, World, & Country maps to Folk; Latin maps to World Music; Stage & Screen maps to Soundtrack / Score; Non-Music maps to Experimental / Avant-Garde. These umbrella mappings are heuristic.
  19 
  20 ## 3. Blocking
  21 Take the union of cross-source pairs retrieved by:
  22 1. Exact punctuation/case/diacritic-normalized titles, ignoring word order.
  23 2. Subtitle-free titles, ignoring leading articles and word order.
  24 3. Exact normalized artists, including pairs with differing titles.
  25 4. Artist initial signatures and title edit similarity of at least 0.48.
  26 5. A shared non-generic track of at least five characters, occurring in at most 100 records.
  27 6. Character-TFIDF title retrieval (3–5 character boundary n-grams, minimum document frequency 2): top 14 neighbors above cosine 0.30 for each source pair.
  28 
  29 Every generated candidate is submitted and scored. No candidate sampling or truncation is used after these explicit retrieval rules. Edition stripping is a retrieval aid, not a declaration that editions are the same entity.
  30 
  31 ## 4. Pair matching
  32 A deterministic sigmoid evidence score combines title edit/token similarity, compatible artist initials, component credits, exact/fuzzy track overlap, track counts, duration proximity, release year/date, and country/market compatibility. Multiple distinctive tracks can support a transliterated or otherwise different artist credit. Last.fm tracklists can be incomplete, so sufficiently supported containment is accepted there; the same containment boost is not applied to Discogs–MusicBrainz pairs.
  33 
  34 Disagreeing tracklists, edition/live/remix qualifiers, low duration ratios, and release metadata contradictions reduce confidence. A release-year difference greater than two is rejected. For Discogs–MusicBrainz, simultaneous content-length disagreement and conflicting year/market evidence is rejected; a duration ratio below 0.65 together with a nonidentical tracklist or conflicting edition qualifier is also rejected. The decision threshold is 0.82. Scores are heuristic confidence/ranking scores, not probabilities calibrated against independent labels. `scored_pairs.csv` records **all** scores and threshold decisions before clustering.
  35 
  36 ## 5. Release clustering
  37 First process accepted Discogs–MusicBrainz edges by descending score, keeping at most one issue from each of these sources in an entity. Then attach Last.fm records to anchor entities, ranking support from both anchor sources above otherwise similar single-source support. Last.fm may repeat the same API result in multiple rows, so multiple Last.fm members are allowed. A bridge cannot merge two Discogs issues or two MusicBrainz issues, and its Discogs–MusicBrainz anchors must themselves score at least 0.65. Records without accepted links remain singleton entities. `correspondences.csv` contains only accepted scored cross-source edges, including accepted redundant edges; it does not expand clusters into unscored closure pairs.
  38 
  39 ## 6. Fusion and provenance
  40 Prefer agreement between **distinct sources**, not a raw member majority: repeated Last.fm observations receive at most one source vote. Tie-break by Discogs, then MusicBrainz, then Last.fm. Names remain complete source values. Artists prefer non-abbreviated credits. Dates prefer greater inferred precision before agreement and source priority. Durations vote within a small tolerance (at least five seconds). Tracklists vote by full case-insensitive set agreement and are selected as one observed list, rather than unioning incompatible issues or mixing track spellings. Labels and genres come from the supplying Discogs issue. Every nonempty fused attribute has submitted provenance identifying member records whose normalized value supplied it. Stable entity IDs are based on a native anchor ID.
  41 
  42 ## 7. Development checks and limitations
  43 Source-only reviews covered repeated Last.fm rows, missing-track subsets, artist abbreviations and collaborations, regional market disagreements, and competing issues with different years/content lengths. These reviews guided rules; they are not independent ground truth, and no benchmark precision/recall or fusion accuracy is claimed.
  44 
  45 `work/audit.py` additionally verifies complete native-ID coverage, lossless nonempty-track parsing, all target bounds and taxonomy values, every candidate being scored exactly once, accepted edges having positive decisions and consistent cluster membership, anchor cardinalities, and every fused value's provenance. `scripts/self_check.py` validates the required submission contract. Neither checker establishes semantic correctness.
  46 
  47 Known weaknesses include ambiguous same-title issues when Last.fm has neither track nor issue metadata; genuine metadata errors versus real reissues; aliases without shared track evidence; uncertain dates imputed to the first day; and coarse source genre umbrellas. Country/date contradictions are scored as evidence rather than assumed infallible, so some ambiguous issues may still merge or remain separate incorrectly. No catalog number or physical format is supplied to disambiguate them further.
  48 
  49 ## Reproduction
  50 Run `bash work/rebuild.sh`. It regenerates every submitted file, including this report and provenance, without network access, interactive steps, or training. Dependencies installed for this run are saved under `work/pylibs/`. A content-signed feature cache accelerates rebuilds; it is used only when normalized inputs, candidate IDs, and feature definitions agree. Matching, clustering, and fusion always rerun. Output CSVs and the report are written to temporary files and atomically renamed.
  51 
  52 ## Final run measurements (source-only)
  53 
  54 | Source | Records | Nonempty tracklists | Positive durations | Nonempty dates | Records in multisource entities |
  55 |---|---:|---:|---:|---:|---:|
  56 | discogs | 22,627 | 22,627 | 12,892 | 20,393 | 4,136 |
  57 | lastfm | 9,865 | 4,602 | 4,552 | 0 | 4,499 |
  58 | musicbrainz | 4,763 | 4,763 | 4,276 | 4,450 | 4,396 |
  59 
  60 - Full candidate set / scored pairs: **846,656** of 377,974,751 possible cross-source pairs (99.776% pair reduction; not a recall estimate).
  61 - Positive pre-clustering decisions: **10,561**.
  62 - Accepted scored edges: **8,998**.
  63 - Fused entities: **29,780**, including **24,224** singletons.
  64 - Entities with repeated Last.fm observations: **242**.
  65 - Entity sizes (members → entities): 1 → 24,224, 2 → 3,802, 3 → 1,663, 4 → 58, 5 → 13, 6 → 10, 7 → 5, 8 → 2, 9 → 2, 12 → 1.
  66 - These counts measure pipeline behavior and coverage, not correctness against unavailable reference labels.
<<<END FILE work/rebuild_reference/report.md>>>
<<<FILE work/report.md (50 lines)>>>
   1 # Music release integration
   2 
   3 ## Scope and evidence
   4 An entity is a specific issue of an album, EP, or single, not an artist/title family. The pipeline uses only the three supplied CSVs, their metadata, and the supplied target schema/taxonomy. No reference answers, independent labels, external music lookups, or evaluation services were used. No model was trained. `torch.cuda.is_available()` returned true; the implemented method is CPU-based and does not need the GPU or embeddings endpoint.
   5 
   6 ## 1. Schema matching
   7 The source metadata explicitly identifies each column's semantics, including the opaque MusicBrainz column names. Every supplied column maps to its corresponding target attribute with confidence 1.0. Source IDs map to target `id`; the separate `record_id` column preserves the original ID byte-for-byte. MusicBrainz and Last.fm do not supply label or genre. Last.fm does not supply release date or country. These attributes remain empty in those sources' normalization files.
   8 
   9 ## 2. Normalization
  10 - Parse serialized Python track lists with `ast.literal_eval` **before** repairing their individual strings. This preserves list syntax even when encoding repair uncurls apostrophes. All source tracks are retained except empty strings, and mix/version annotations are preserved. Lists are serialized as JSON.
  11 - Repair repeated UTF-8 mojibake using the locally saved `ftfy` package; normalize whitespace without title-casing names.
  12 - Reorder MusicBrainz surname-first credits, including trailing articles, while preserving comma-separated band credits where identifiable. Remove Discogs numeric artist disambiguation suffixes. Remove the observed MusicBrainz `(and others)` and dangling `feat.` decorations.
  13 - Remove Last.fm artist-title wrappers and the observed leading `[explicit]`, `*popular*`, `Album:`, and `- new -` decorations. Remove MusicBrainz's observed terminal `(orig.)`, `(album)`, and `(release)` decorations. Genuine remix/live/edition subtitles remain.
  14 - Expand an abbreviated Last.fm artist only when an exact normalized title or a complete track signature and compatible artist initials identify one unique full credit among the supplied Discogs/MusicBrainz records. No missing dates, countries, labels, durations, or genres are copied into normalization from other sources.
  15 - Convert dates to valid `YYYY-MM-DD`, filling absent months/days with January/the first day. Retain inferred precision internally: January 1 is treated as potentially year-only, and other first-of-month dates as potentially month-only. Invalid/out-of-range dates are empty.
  16 - Treat zero and invalid/out-of-range durations as missing; serialize positive durations as integer seconds, without `.0`.
  17 - Expand country abbreviations and reconcile equivalent country names. Preserve regional/composite release markets. During matching, markets such as Europe, Scandinavia, Benelux, and USA & Canada can overlap a specific country without being identical to it.
  18 - Select the first source genre and map it to the taxonomy's **Genre Name** level. Examples: Electronic → Electronic / Dance; Hip Hop → Hip Hop / Rap; Funk / Soul → R&B / Soul; Reggae → Reggae / Dub. Ambiguous Folk, World, & Country maps to Folk; Latin maps to World Music; Stage & Screen maps to Soundtrack / Score; Non-Music maps to Experimental / Avant-Garde. These umbrella mappings are heuristic.
  19 
  20 ## 3. Blocking
  21 Take the union of cross-source pairs retrieved by:
  22 1. Exact punctuation/case/diacritic-normalized titles, ignoring word order.
  23 2. Subtitle-free titles, ignoring leading articles and word order.
  24 3. Exact normalized artists, including pairs with differing titles.
  25 4. Artist initial signatures and title edit similarity of at least 0.48.
  26 5. A shared non-generic track of at least five characters, occurring in at most 100 records.
  27 6. Character-TFIDF title retrieval (3–5 character boundary n-grams, minimum document frequency 2): top 14 neighbors above cosine 0.30 for each source pair.
  28 
  29 Every generated candidate is submitted and scored. No candidate sampling or truncation is used after these explicit retrieval rules. Edition stripping is a retrieval aid, not a declaration that editions are the same entity.
  30 
  31 ## 4. Pair matching
  32 A deterministic sigmoid evidence score combines title edit/token similarity, compatible artist initials, component credits, exact/fuzzy track overlap, track counts, duration proximity, release year/date, and country/market compatibility. Multiple distinctive tracks can support a transliterated or otherwise different artist credit. Last.fm tracklists can be incomplete, so sufficiently supported containment is accepted there; the same containment boost is not applied to Discogs–MusicBrainz pairs.
  33 
  34 Disagreeing tracklists, edition/live/remix qualifiers, low duration ratios, and release metadata contradictions reduce confidence. A release-year difference greater than two is rejected. For Discogs–MusicBrainz, simultaneous content-length disagreement and conflicting year/market evidence is rejected; a duration ratio below 0.65 together with a nonidentical tracklist or conflicting edition qualifier is also rejected. The decision threshold is 0.82. Scores are heuristic confidence/ranking scores, not probabilities calibrated against independent labels. `scored_pairs.csv` records **all** scores and threshold decisions before clustering.
  35 
  36 ## 5. Release clustering
  37 First process accepted Discogs–MusicBrainz edges by descending score, keeping at most one issue from each of these sources in an entity. Then attach Last.fm records to anchor entities, ranking support from both anchor sources above otherwise similar single-source support. Last.fm may repeat the same API result in multiple rows, so multiple Last.fm members are allowed. A bridge cannot merge two Discogs issues or two MusicBrainz issues, and its Discogs–MusicBrainz anchors must themselves score at least 0.65. Records without accepted links remain singleton entities. `correspondences.csv` contains only accepted scored cross-source edges, including accepted redundant edges; it does not expand clusters into unscored closure pairs.
  38 
  39 ## 6. Fusion and provenance
  40 Prefer agreement between **distinct sources**, not a raw member majority: repeated Last.fm observations receive at most one source vote. Tie-break by Discogs, then MusicBrainz, then Last.fm. Names remain complete source values. Artists prefer non-abbreviated credits. Dates prefer greater inferred precision before agreement and source priority. Durations vote within a small tolerance (at least five seconds). Tracklists vote by full case-insensitive set agreement and are selected as one observed list, rather than unioning incompatible issues or mixing track spellings. Labels and genres come from the supplying Discogs issue. Every nonempty fused attribute has submitted provenance identifying member records whose normalized value supplied it. Stable entity IDs are based on a native anchor ID.
  41 
  42 ## 7. Development checks and limitations
  43 Source-only reviews covered repeated Last.fm rows, missing-track subsets, artist abbreviations and collaborations, regional market disagreements, and competing issues with different years/content lengths. These reviews guided rules; they are not independent ground truth, and no benchmark precision/recall or fusion accuracy is claimed.
  44 
  45 `work/audit.py` additionally verifies complete native-ID coverage, lossless nonempty-track parsing, all target bounds and taxonomy values, every candidate being scored exactly once, accepted edges having positive decisions and consistent cluster membership, anchor cardinalities, and every fused value's provenance. `scripts/self_check.py` validates the required submission contract. Neither checker establishes semantic correctness.
  46 
  47 Known weaknesses include ambiguous same-title issues when Last.fm has neither track nor issue metadata; genuine metadata errors versus real reissues; aliases without shared track evidence; uncertain dates imputed to the first day; and coarse source genre umbrellas. Country/date contradictions are scored as evidence rather than assumed infallible, so some ambiguous issues may still merge or remain separate incorrectly. No catalog number or physical format is supplied to disambiguate them further.
  48 
  49 ## Reproduction
  50 Run `bash work/rebuild.sh`. It regenerates every submitted file, including this report and provenance, without network access, interactive steps, or training. Dependencies installed for this run are saved under `work/pylibs/`. A content-signed feature cache accelerates rebuilds; it is used only when normalized inputs, candidate IDs, and feature definitions agree. Matching, clustering, and fusion always rerun. Output CSVs and the report are written to temporary files and atomically renamed.
<<<END FILE work/report.md>>>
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
<<<FILE work/clean_rebuild.log (32 lines)>>>
   1 Context-resolved Last.fm artist abbreviations 1159
   2 Normalized Counter({'discogs': 22627, 'lastfm': 9865, 'musicbrainz': 4763})
   3 Blocking tk 64394
   4 Blocking tb 77539
   5 Blocking ak 116237
   6 Blocking initials 151838
   7 Blocking tracks 301473
   8 Blocking fuzzy discogs lastfm 541341
   9 Blocking fuzzy discogs musicbrainz 753328
  10 Blocking fuzzy lastfm musicbrainz 846656
  11 Features 100000 / 846656
  12 Features 200000 / 846656
  13 Features 300000 / 846656
  14 Features 400000 / 846656
  15 Features 500000 / 846656
  16 Features 600000 / 846656
  17 Features 700000 / 846656
  18 Features 800000 / 846656
  19 Matches 10561 accepted edges 8998 clusters 29780 sizes Counter({1: 24224, 2: 3802, 3: 1663, 4: 58, 5: 13, 6: 10, 7: 5, 9: 2, 8: 2, 12: 1})
  20 {
  21  "ok": true,
  22  "problems": [],
  23  "warnings": []
  24 }
  25 {
  26   "source_records": 37255,
  27   "candidate_pairs": 846656,
  28   "scored_pairs": 846656,
  29   "accepted_edges": 8998,
  30   "entities": 29780,
  31   "extra_invariants": "passed"
  32 }
<<<END FILE work/clean_rebuild.log>>>
<<<FILE work/final_run.log (24 lines)>>>
   1 Context-resolved Last.fm artist abbreviations 1159
   2 Normalized Counter({'discogs': 22627, 'lastfm': 9865, 'musicbrainz': 4763})
   3 Blocking tk 64394
   4 Blocking tb 77539
   5 Blocking ak 116237
   6 Blocking initials 151838
   7 Blocking tracks 301473
   8 Blocking fuzzy discogs lastfm 541341
   9 Blocking fuzzy discogs musicbrainz 753328
  10 Blocking fuzzy lastfm musicbrainz 846656
  11 Matches 10561 accepted edges 8998 clusters 29780 sizes Counter({1: 24224, 2: 3802, 3: 1663, 4: 58, 5: 13, 6: 10, 7: 5, 9: 2, 8: 2, 12: 1})
  12 {
  13  "ok": true,
  14  "problems": [],
  15  "warnings": []
  16 }
  17 {
  18   "source_records": 37255,
  19   "candidate_pairs": 846656,
  20   "scored_pairs": 846656,
  21   "accepted_edges": 8998,
  22   "entities": 29780,
  23   "extra_invariants": "passed"
  24 }
<<<END FILE work/final_run.log>>>
<<<FILE work/repro_check.json (7 lines)>>>
   1 {
   2   "clean_rebuild": "passed",
   3   "files_compared": 11,
   4   "comparison": "SHA-256 exact bytes",
   5   "submission_initially_absent": true,
   6   "feature_cache_initially_absent": true
   7 }
<<<END FILE work/repro_check.json>>>
<<<FILE work/repro_manifest.json (13 lines)>>>
   1 {
   2   "blocking/candidates.csv": "6153946dc2ab35e4588324b663045ee6b175d06ad654999a2f96ca6676cba60b",
   3   "correspondences.csv": "adc4af65170eae553d09419f67a4eaebfb63fd234bf793ed9b53b7c13c4ee34a",
   4   "fused.csv": "08477a602aecf85b6e23b3e540e0dec9f35fe0deec55fa26f571ca431c259820",
   5   "fusion/provenance.csv": "9f936e30538f645336ab153ab94913da41df100a1e1138b8072684b568660863",
   6   "matching/scored_pairs.csv": "a7ced0a46891355c331ae7f2deef7c2826c8801d717ad601708b4909fd04b92b",
   7   "membership.csv": "5217e7311d4aaca7e5fac2a0d8a1e2b41300d80debef186b5544c0fc70b8c933",
   8   "normalization/discogs.csv": "70351fccb56d1bc9f81a8a3fc62553467a427d46b4e5d362c2ce164894fd973a",
   9   "normalization/lastfm.csv": "a127ca04f41ee240de4e1991a9d00721e2d0f37a847bcda05d51e8050b4b45bc",
  10   "normalization/musicbrainz.csv": "eda2d9646e5915a48e22b2efeaeca2ce7e1cf36b6c040be564d7c87445811b69",
  11   "report.md": "c9288587ef1aeb930df2807fe92eb43dc61bce332dd24ff1bcfff3c702a5a051",
  12   "sm_mapping.csv": "2dc9e035ff9fe759d5c67731456a4991fcb4870eb7470c0227812e02bd5e364c"
  13 }
<<<END FILE work/repro_manifest.json>>>
<<<FILE work/run.log (24 lines)>>>
   1 Context-resolved Last.fm artist abbreviations 1159
   2 Normalized Counter({'discogs': 22627, 'lastfm': 9865, 'musicbrainz': 4763})
   3 Blocking tk 64394
   4 Blocking tb 77539
   5 Blocking ak 116237
   6 Blocking initials 151838
   7 Blocking tracks 301473
   8 Blocking fuzzy discogs lastfm 541341
   9 Blocking fuzzy discogs musicbrainz 753328
  10 Blocking fuzzy lastfm musicbrainz 846656
  11 Matches 10643 accepted edges 9088 clusters 29714 sizes Counter({1: 24120, 2: 3812, 3: 1691, 4: 58, 5: 13, 6: 10, 7: 5, 9: 2, 8: 2, 12: 1})
  12 {
  13  "ok": true,
  14  "problems": [],
  15  "warnings": []
  16 }
  17 {
  18   "source_records": 37255,
  19   "candidate_pairs": 846656,
  20   "scored_pairs": 846656,
  21   "accepted_edges": 9088,
  22   "entities": 29714,
  23   "extra_invariants": "passed"
  24 }
<<<END FILE work/run.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 23,916,234 bytes; the same bytes as work/rebuild_reference/blocking/candidates.csv (shown once)
submission/correspondences.csv: 347,833 bytes; the same bytes as work/rebuild_reference/correspondences.csv (shown once)
submission/fused.csv: 9,716,198 bytes; the same bytes as work/rebuild_reference/fused.csv (shown once)
submission/fusion/provenance.csv: 10,265,448 bytes; the same bytes as work/rebuild_reference/fusion/provenance.csv (shown once)
submission/matching/scored_pairs.csv: 34,922,777 bytes; the same bytes as work/rebuild_reference/matching/scored_pairs.csv (shown once)
submission/membership.csv: 1,680,262 bytes; the same bytes as work/rebuild_reference/membership.csv (shown once)
submission/normalization/discogs.csv: 8,165,727 bytes; the same bytes as work/rebuild_reference/normalization/discogs.csv (shown once)
submission/normalization/lastfm.csv: 1,688,665 bytes; the same bytes as work/rebuild_reference/normalization/lastfm.csv (shown once)
submission/normalization/musicbrainz.csv: 1,606,002 bytes; the same bytes as work/rebuild_reference/normalization/musicbrainz.csv (shown once)
submission/report.md: 9,739 bytes; the same bytes as work/rebuild_reference/report.md (shown once)
work/features.npz: 20,201,167 bytes; binary (.npz), not opened
work/features_reference.npz: 20,201,167 bytes; binary (.npz), not opened
work/matching_state.npz: 6,079,764 bytes; binary (.npz), not opened
work/rebuild_reference/blocking/candidates.csv: 23,916,234 bytes; CSV, 846,656 data rows; header: id1,id2
work/rebuild_reference/correspondences.csv: 347,833 bytes; CSV, 8,998 data rows; header: id1,id2,score
work/rebuild_reference/fused.csv: 9,716,198 bytes; CSV, 29,780 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_reference/fusion/provenance.csv: 10,265,448 bytes; CSV, 222,642 data rows; header: _id,attribute,record_ids
work/rebuild_reference/matching/scored_pairs.csv: 34,922,777 bytes; CSV, 846,656 data rows; header: id1,id2,score,decision
work/rebuild_reference/membership.csv: 1,680,262 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
work/rebuild_reference/normalization/discogs.csv: 8,165,727 bytes; CSV, 22,627 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_reference/normalization/lastfm.csv: 1,688,665 bytes; CSV, 9,865 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_reference/normalization/musicbrainz.csv: 1,606,002 bytes; CSV, 4,763 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_reference/sm_mapping.csv: 1,050 bytes; the same bytes as submission/sm_mapping.csv (shown once)
work/repro_run.log: 176 bytes; the same bytes as work/repro_check.json (shown once)