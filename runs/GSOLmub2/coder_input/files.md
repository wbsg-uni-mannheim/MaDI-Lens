The files of workspace/work/ and workspace/submission/ as the run left them (173 files; pylibs/, bin/ and __pycache__/ left out). 78 files follow in full, each line with its number; then one line of facts per other file (95).
<<<FILE work/rebuild.sh (9 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
   4 cd "$ROOT"
   5 PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   6 export OMP_NUM_THREADS=4 OPENBLAS_NUM_THREADS=4 MKL_NUM_THREADS=4
   7 "$PYTHON" -I work/pipeline.py
   8 "$PYTHON" -I scripts/self_check.py
   9 "$PYTHON" -I work/audit.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (137 lines)>>>
   1 #!/usr/bin/env python3
   2 """Label-free integration invariants, provenance and schema checks."""
   3 import csv
   4 from collections import Counter, defaultdict
   5 from datetime import date
   6 import json
   7 from pathlib import Path
   8 import sys
   9 sys.path.insert(0, str(Path(__file__).resolve().parent))
  10 from pipeline import ROOT, OUT, WORK, ATTRS, SOURCES, MAP, save_json, key
  11 
  12 
  13 def read(path):
  14     return list(csv.DictReader(Path(path).open(newline='')))
  15 
  16 
  17 def main():
  18     problems = []
  19     genres = {r['Genre Name'] for r in read(ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv')}
  20     normalized = {}
  21     for s in SOURCES:
  22         source = read(ROOT / 'task/input/data' / (s + '.csv'))
  23         native = next(c for c, t in MAP[s].items() if t == 'id')
  24         rows = read(OUT / 'normalization' / (s + '.csv'))
  25         if Counter(r[native] for r in source) != Counter(r['record_id'] for r in rows):
  26             problems.append(s + ': normalization coverage')
  27         for r in rows:
  28             normalized[r['record_id']] = r
  29             if r['id'] != r['record_id']:
  30                 problems.append('normalized ID changed')
  31     for mapping in read(OUT / 'sm_mapping.csv'):
  32         if mapping['source_column'] not in MAP[mapping['source_dataset']] or mapping['target_column'] not in ATTRS:
  33             problems.append('schema mapping invalid')
  34     membership = read(OUT / 'membership.csv')
  35     fused = read(OUT / 'fused.csv')
  36     if Counter(r['record_id'] for r in membership) != Counter({i: 1 for i in normalized}):
  37         problems.append('membership source-record coverage')
  38     fm = {r['_id']: r for r in fused}
  39     groups = defaultdict(list)
  40     ridcluster = {}
  41     for r in membership:
  42         groups[r['cluster_id']].append(r['record_id'])
  43         ridcluster[r['record_id']] = r['cluster_id']
  44     if set(groups) != set(fm) or len(fm) != len(fused):
  45         problems.append('fused/membership ID mismatch or repeated entity ID')
  46     source_by_id = {r['record_id']: r['source'] for r in membership}
  47     for cid, ids in groups.items():
  48         sources = [source_by_id[i] for i in ids]
  49         if len(sources) != len(set(sources)):
  50             problems.append('cluster has multiple records from one source')
  51         if len(ids) > 3:
  52             problems.append('cluster larger than source count')
  53     invalid = Counter()
  54     for r in list(normalized.values()) + fused:
  55         if r['duration'] and (not r['duration'].isdigit() or not 1 <= int(r['duration']) <= 86400):
  56             invalid['duration'] += 1
  57         if r['release-date']:
  58             try:
  59                 d = date.fromisoformat(r['release-date'])
  60                 assert len(r['release-date']) == 10
  61                 assert date(1900, 1, 1) <= d <= date(2016, 12, 31)
  62             except (ValueError, AssertionError):
  63                 invalid['release-date'] += 1
  64         if r['genre'] and r['genre'] not in genres:
  65             invalid['genre'] += 1
  66         if not r['id'] or not r['name']:
  67             invalid['required_attribute'] += 1
  68         if r['tracks']:
  69             try:
  70                 tracks = json.loads(r['tracks'])
  71                 assert isinstance(tracks, list) and 1 <= len(tracks) <= 500
  72                 assert all(isinstance(t, str) and 1 <= len(t) <= 500 for t in tracks)
  73             except (ValueError, AssertionError):
  74                 invalid['tracks'] += 1
  75     if invalid:
  76         problems.append('schema invalid: ' + str(invalid))
  77     candidates = set()
  78     for r in csv.DictReader((OUT / 'blocking/candidates.csv').open()):
  79         p = tuple(sorted((r['id1'], r['id2'])))
  80         if p in candidates:
  81             problems.append('duplicate candidate')
  82         candidates.add(p)
  83         if p[0] not in normalized or p[1] not in normalized:
  84             problems.append('candidate with unknown ID')
  85     scored = set()
  86     positive = set()
  87     for r in csv.DictReader((OUT / 'matching/scored_pairs.csv').open()):
  88         p = tuple(sorted((r['id1'], r['id2'])))
  89         scored.add(p)
  90         if not 0 <= float(r['score']) <= 1 or r['decision'] not in ['0', '1']:
  91             problems.append('invalid score or decision')
  92         if r['decision'] == '1':
  93             positive.add(p)
  94     if scored != candidates:
  95         problems.append('scored candidate set mismatch')
  96     correspondences = read(OUT / 'correspondences.csv')
  97     for r in correspondences:
  98         p = tuple(sorted((r['id1'], r['id2'])))
  99         if p not in positive:
 100             problems.append('correspondence absent from positive scores')
 101         if ridcluster[p[0]] != ridcluster[p[1]]:
 102             problems.append('correspondence crosses entity clusters')
 103     # Per-cell literal source support is checked in addition to provenance links.
 104     unsupported = Counter()
 105     for r in fused:
 106         for a in ATTRS:
 107             if not r[a]:
 108                 continue
 109             values = [normalized[i][a] for i in groups[r['_id']] if normalized[i][a]]
 110             if a == 'label':
 111                 supported = set(r[a].split('|')) <= {v for value in values for v in value.split('|')}
 112             else:
 113                 supported = r[a] in values
 114             if not supported:
 115                 unsupported[a] += 1
 116     if unsupported:
 117         problems.append('fused values absent from members: ' + str(unsupported))
 118     provenance = read(OUT / 'fusion/provenance.csv')
 119     for r in provenance:
 120         if not set(r['record_ids'].split('|')) <= set(groups[r['_id']]):
 121             problems.append('provenance points outside cluster')
 122     # Select a reproducible diagnostic sample of actual multi-source groups.
 123     multis = sorted(cid for cid, ids in groups.items() if len(ids) >= 2)
 124     sample = multis[::max(1, len(multis) // 24)][:24]
 125     save_json(WORK / 'sample_cluster_audit.json', [{'fused': fm[cid], 'members': [normalized[i] for i in groups[cid]]} for cid in sample])
 126     panel = {'problems': problems, 'normalized_records': len(normalized), 'membership_records': len(membership), 'fused_entities': len(fused),
 127              'candidates': len(candidates), 'scored_pairs': len(scored), 'precluster_positives': len(positive), 'accepted_edges': len(correspondences),
 128              'invalid_values': dict(invalid), 'unsupported_fused_values': dict(unsupported), 'cluster_sizes': dict(Counter(map(len, groups.values()))),
 129              'fused_attribute_nonempty_rates': {a: sum(bool(r[a]) for r in fused) / len(fused) for a in ATTRS},
 130              'provenance_values': len(provenance), 'sample_multisource_clusters_checked': len(sample)}
 131     save_json(WORK / 'audit_results.json', panel)
 132     print(json.dumps(panel, indent=2))
 133     return 1 if problems else 0
 134 
 135 
 136 if __name__ == '__main__':
 137     raise SystemExit(main())
<<<END FILE work/audit.py>>>
<<<FILE work/check_feature_cache.py (33 lines)>>>
   1 #!/usr/bin/env python3
   2 """Check cached features against fresh computation on reviewed edge cases."""
   3 from pathlib import Path
   4 import sys
   5 sys.path.insert(0, str(Path(__file__).resolve().parent))
   6 from pipeline import WORK, FEATURES, normalize, np, lexical_matrix, embedding_matrix, features, save_json
   7 
   8 records, by_source = normalize()
   9 ids = {r['id']: i for i, r in enumerate(records)}
  10 pairs = np.load(WORK / 'candidate_indices.npy')
  11 cache = np.load(WORK / 'features.npz')
  12 assert cache['features'].tolist() == FEATURES
  13 x = cache['x']
  14 examples = [('discogs_76197', 'lastFM_35433'), ('discogs_26337', 'lastFM_14101'),
  15             ('discogs_20083', 'lastFM_69792'), ('discogs_48213', 'lastFM_22709'),
  16             ('discogs_58596', 'mbrainz_12753'), ('discogs_10850', 'lastFM_27337'),
  17             ('discogs_194367', 'lastFM_63348'), ('lastFM_59417', 'mbrainz_23422')]
  18 indices = []
  19 for a, b in examples:
  20     i, j = sorted((ids[a], ids[b]))
  21     found = np.flatnonzero((pairs[:, 0] == i) & (pairs[:, 1] == j))
  22     assert len(found) == 1
  23     indices.append(int(found[0]))
  24 _, titlemat, artistmat = lexical_matrix(records)
  25 emb = embedding_matrix(by_source)
  26 fresh = features(records, pairs[indices], emb, titlemat, artistmat)
  27 assert np.allclose(x[indices], fresh, atol=1e-6)
  28 assert fresh[0, FEATURES.index('title_numeric_conflict')] == 1
  29 assert fresh[2, FEATURES.index('track_base_min_count')] == 7
  30 assert fresh[2, FEATURES.index('track_intersection')] == 0
  31 assert fresh[2, FEATURES.index('track_base_overlap')] == 1
  32 save_json(WORK / 'targeted_feature_cache_check.json', {'ok': True, 'reviewed_pairs_checked': len(indices), 'feature_count': len(FEATURES), 'maximum_absolute_difference': float(np.abs(x[indices] - fresh).max())})
  33 print('Targeted feature-cache consistency checks passed.')
<<<END FILE work/check_feature_cache.py>>>
<<<FILE work/extend_issue_features.py (32 lines)>>>
   1 #!/usr/bin/env python3
   2 """Append base-program size and explicit numeric issue contrasts to saved features."""
   3 import hashlib
   4 import json
   5 from pathlib import Path
   6 import sys
   7 sys.path.insert(0, str(Path(__file__).resolve().parent))
   8 from pipeline import WORK, ATTRS, FEATURES, normalize, np, lexical_matrix, embedding_matrix, features, save_json
   9 
  10 records, by_source = normalize()
  11 pairs = np.load(WORK / 'candidate_indices.npy')
  12 with np.load(WORK / 'features.npz') as previous:
  13     assert previous['features'].tolist() == FEATURES[:-2]
  14     xold = previous['x']
  15 counts = np.array([len(r['track_base_set']) for r in records])
  16 numbers = [r['title_numbers'] for r in records]
  17 numeric_conflict = np.fromiter((int(bool(numbers[i] and numbers[j] and not (numbers[i] & numbers[j]))) for i, j in pairs), dtype='float32', count=len(pairs))
  18 x = np.column_stack([xold, np.minimum(counts[pairs[:, 0]], counts[pairs[:, 1]]), numeric_conflict]).astype('float32')
  19 rng = np.random.default_rng(1971)
  20 selected = rng.choice(len(pairs), 64, replace=False)
  21 _, titlemat, artistmat = lexical_matrix(records)
  22 emb = embedding_matrix(by_source)
  23 fresh = features(records, pairs[selected], emb, titlemat, artistmat)
  24 assert np.allclose(x[selected], fresh, atol=1e-6)
  25 tmp = WORK / 'features.npz.tmp'
  26 with tmp.open('wb') as f:
  27     np.savez(f, x=x, features=np.array(FEATURES))
  28 tmp.replace(WORK / 'features.npz')
  29 fingerprint = hashlib.sha256(json.dumps({'records': [{k: r[k] for k in ATTRS + ['date_precision']} for r in records], 'features': FEATURES}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
  30 (WORK / 'feature_fingerprint.txt').write_text(fingerprint + '\n')
  31 save_json(WORK / 'issue_feature_extension_audit.json', {'appended_features': FEATURES[-2:], 'candidates': len(pairs), 'checked_against_full_feature_function': len(selected), 'maximum_absolute_difference': float(np.abs(x[selected] - fresh).max()), 'fingerprint': fingerprint})
  32 print('Extended and verified', x.shape, flush=True)
<<<END FILE work/extend_issue_features.py>>>
<<<FILE work/extend_variant_features.py (34 lines)>>>
   1 #!/usr/bin/env python3
   2 """Extend this run's cached pair matrix with deterministic issue-variant features."""
   3 import hashlib
   4 import json
   5 from pathlib import Path
   6 import sys
   7 sys.path.insert(0, str(Path(__file__).resolve().parent))
   8 from pipeline import WORK, ATTRS, FEATURES, normalize, np, lexical_matrix, embedding_matrix, features, save_json
   9 
  10 records, by_source = normalize()
  11 pairs = np.load(WORK / 'candidate_indices.npy')
  12 with np.load(WORK / 'features.npz') as previous:
  13     old_names = previous['features'].tolist()
  14     xold = previous['x']
  15 assert old_names == FEATURES[:-5]
  16 flags = np.array([r['title_flags'] for r in records])
  17 live = np.array([r['live_track_fraction'] for r in records])
  18 extra = np.column_stack([flags[pairs[:, 0]] != flags[pairs[:, 1]], np.abs(live[pairs[:, 0]] - live[pairs[:, 1]]) >= .7]).astype('float32')
  19 x = np.column_stack([xold, extra])
  20 # Verify the optimized extension against the ordinary full feature builder.
  21 rng = np.random.default_rng(971)
  22 selected = rng.choice(len(pairs), 64, replace=False)
  23 _, titlemat, artistmat = lexical_matrix(records)
  24 emb = embedding_matrix(by_source)
  25 fresh = features(records, pairs[selected], emb, titlemat, artistmat)
  26 assert np.allclose(x[selected], fresh, atol=1e-6)
  27 tmp = WORK / 'features.npz.tmp'
  28 with tmp.open('wb') as f:
  29     np.savez_compressed(f, x=x, features=np.array(FEATURES))
  30 tmp.replace(WORK / 'features.npz')
  31 fingerprint = hashlib.sha256(json.dumps({'records': [{k: r[k] for k in ATTRS + ['date_precision']} for r in records], 'features': FEATURES}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
  32 (WORK / 'feature_fingerprint.txt').write_text(fingerprint + '\n')
  33 save_json(WORK / 'feature_extension_audit.json', {'appended_features': FEATURES[-5:], 'candidates': len(pairs), 'checked_against_full_feature_function': len(selected), 'maximum_absolute_difference': float(np.abs(x[selected] - fresh).max()), 'fingerprint': fingerprint})
  34 print('Extended and verified', x.shape)
<<<END FILE work/extend_variant_features.py>>>
<<<FILE work/focus_labels.py (38 lines)>>>
   1 #!/usr/bin/env python3
   2 """Prepare source-rich, likely-overlap subsets for teacher label requests."""
   3 import csv
   4 import itertools
   5 from pathlib import Path
   6 import random
   7 import sys
   8 from collections import defaultdict
   9 import numpy as np
  10 from rapidfuzz import fuzz
  11 sys.path.insert(0, str(Path(__file__).resolve().parent))
  12 from pipeline import ROOT, WORK, SOURCES, MAP, key, artist_clean, title_clean, write_csv
  13 
  14 raw = {}
  15 comparable = {}
  16 for s in SOURCES:
  17     raw[s] = list(csv.DictReader((ROOT / 'task/input/data' / (s + '.csv')).open()))
  18     inv = {v: k for k, v in MAP[s].items()}
  19     comparable[s] = [(key(title_clean(r[inv['name']], artist_clean(r[inv['artist']], s), s)), key(artist_clean(r[inv['artist']], s))) for r in raw[s]]
  20 for left, right in [('musicbrainz', 'lastfm'), ('musicbrainz', 'discogs'), ('lastfm', 'discogs')]:
  21     titles = defaultdict(list)
  22     for n, (t, a) in enumerate(comparable[right]):
  23         titles[t].append((n, a))
  24     strong, moderate = [], []
  25     for n, (t, a) in enumerate(comparable[left]):
  26         matches = titles.get(t, [])
  27         similarity = max([fuzz.token_set_ratio(a, b) / 100 for _, b in matches], default=0)
  28         if similarity >= .8:
  29             strong.append(n)
  30         elif similarity >= .5:
  31             moderate.append(n)
  32     rng = random.Random(171)
  33     chosen = sorted(rng.sample(strong, min(800, len(strong))) + rng.sample(moderate, min(200, len(moderate))))
  34     path = WORK / 'label_inputs' / (left + '_for_' + right + '.csv')
  35     write_csv(path, list(raw[left][0]), [raw[left][i] for i in chosen])
  36     full = np.load(WORK / 'emb' / (left + '.npy'))
  37     np.save(WORK / 'emb' / (left + '_for_' + right + '.npy'), full[chosen])
  38     print(path.relative_to(ROOT), 'rows', len(chosen), 'strong_pool', len(strong), 'moderate_pool', len(moderate))
<<<END FILE work/focus_labels.py>>>
<<<FILE work/pipeline.py (640 lines)>>>
   1 #!/usr/bin/env python3
   2 """Deterministic, source-preserving music release integration."""
   3 import argparse
   4 import ast
   5 import csv
   6 import hashlib
   7 import itertools
   8 import json
   9 import math
  10 import os
  11 from pathlib import Path
  12 import re
  13 import unicodedata
  14 from collections import Counter, defaultdict
  15 import sys
  16 
  17 sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
  18 import numpy as np
  19 from rapidfuzz import fuzz
  20 from ftfy import fix_encoding
  21 
  22 ROOT = Path(__file__).resolve().parents[1]
  23 WORK = ROOT / 'work'
  24 OUT = ROOT / 'submission'
  25 DATA = ROOT / 'task/input/data'
  26 SOURCES = ['discogs', 'lastfm', 'musicbrainz']
  27 ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
  28 MAP = {
  29     'discogs': dict(zip(['rec_uid', 'title_str', 'performer', 'pub_dt', 'origin_loc', 'duration', 'imprint', 'category', 'tracks_track-name'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'label', 'genre', 'tracks'])),
  30     'lastfm': dict(zip(['item_code', 'album_title', 'band', 'album_length', 'tracks_track-name'], ['id', 'name', 'artist', 'duration', 'tracks'])),
  31     'musicbrainz': dict(zip(['Attribute_1', 'Attribute_2', 'Attribute_3', 'Attribute_4', 'Attribute_5', 'Attribute_6', 'Attribute_9'], ['id', 'name', 'artist', 'release-date', 'release-country', 'duration', 'tracks'])),
  32 }
  33 GENRES = {'Electronic': 'Electronic / Dance', 'Hip Hop': 'Hip Hop / Rap', 'Funk / Soul': 'R&B / Soul', 'Reggae': 'Reggae / Dub', 'Stage & Screen': 'Soundtrack / Score', 'Folk, World, & Country': 'Folk', 'Latin': 'World Music'}
  34 COUNTRIES = {'UK': 'United Kingdom of Great Britain and Northern Ireland', 'US': 'United States of America', 'USA': 'United States of America', 'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of', 'North Korea': "Korea, Democratic People's Republic of", 'Bolivia': 'Bolivia, Plurinational State of', 'Venezuela': 'Venezuela, Bolivarian Republic of', 'Bosnia & Herzegovina': 'Bosnia and Herzegovina', 'Trinidad & Tobago': 'Trinidad and Tobago', 'Reunion': 'Réunion'}
  35 
  36 
  37 EUROPEAN_COUNTRIES = {'United Kingdom of Great Britain and Northern Ireland', 'Germany', 'France', 'Italy', 'Spain', 'Portugal', 'Netherlands', 'Belgium', 'Luxembourg', 'Ireland', 'Austria', 'Switzerland', 'Denmark', 'Norway', 'Sweden', 'Finland', 'Iceland', 'Poland', 'Czech Republic', 'Slovakia', 'Slovenia', 'Croatia', 'Greece', 'Hungary', 'Romania', 'Bulgaria', 'Estonia', 'Latvia', 'Lithuania', 'Serbia', 'Ukraine', 'Belarus', 'Russian Federation'}
  38 MARKETS = {'Europe': EUROPEAN_COUNTRIES, 'UK & Europe': EUROPEAN_COUNTRIES, 'UK, Europe & US': EUROPEAN_COUNTRIES | {'United States of America'}, 'UK & US': {COUNTRIES['UK'], COUNTRIES['US']}, 'UK & France': {COUNTRIES['UK'], 'France'}, 'UK & Ireland': {COUNTRIES['UK'], 'Ireland'}, 'USA & Canada': {COUNTRIES['US'], 'Canada'}, 'USA, Canada & Europe': EUROPEAN_COUNTRIES | {COUNTRIES['US'], 'Canada'}, 'USA, Canada & UK': {COUNTRIES['UK'], COUNTRIES['US'], 'Canada'}, 'Australia & New Zealand': {'Australia', 'New Zealand'}, 'Australasia': {'Australia', 'New Zealand'}, 'Benelux': {'Belgium', 'Netherlands', 'Luxembourg'}, 'France & Benelux': {'France', 'Belgium', 'Netherlands', 'Luxembourg'}, 'Scandinavia': {'Sweden', 'Norway', 'Denmark', 'Finland', 'Iceland'}, 'Germany & Switzerland': {'Germany', 'Switzerland'}, 'Germany, Austria, & Switzerland': {'Germany', 'Austria', 'Switzerland'}, 'Singapore, Malaysia & Hong Kong': {'Singapore', 'Malaysia', 'Hong Kong'}}
  39 
  40 
  41 def country_compatible(a, b):
  42     if not a or not b:
  43         return False
  44     return bool(MARKETS.get(a, {a}) & MARKETS.get(b, {b}))
  45 
  46 
  47 def write_csv(path, fields, rows):
  48     path = Path(path)
  49     path.parent.mkdir(parents=True, exist_ok=True)
  50     tmp = path.with_name(path.name + '.tmp')
  51     with tmp.open('w', newline='') as f:
  52         writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
  53         writer.writeheader()
  54         writer.writerows(rows)
  55     tmp.replace(path)
  56 
  57 
  58 def save_json(path, obj):
  59     path = Path(path)
  60     path.parent.mkdir(parents=True, exist_ok=True)
  61     tmp = path.with_name(path.name + '.tmp')
  62     tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
  63     tmp.replace(path)
  64 
  65 
  66 def clean(value):
  67     value = unicodedata.normalize('NFC', str(value or ''))
  68     # Repair only reversible, suspicious UTF-8-as-Western-encoding sequences.
  69     for _ in range(3):
  70         if not any(c in value for c in ['Ã', 'Â', 'â€', 'ðŸ']):
  71             break
  72         before = value
  73         for enc in ['latin1', 'cp1252']:
  74             try:
  75                 candidate = value.encode(enc).decode('utf-8')
  76                 if candidate != value:
  77                     value = candidate
  78                     break
  79             except (UnicodeError, LookupError):
  80                 pass
  81         if value == before:
  82             break
  83     if any(c in value for c in ['Ã', 'Â', 'â', 'Ð', 'Ñ', 'ã']):
  84         fixed = fix_encoding(value, replace_lossy_sequences=False)
  85         if not any(c in fixed for c in ['Ã', 'Â', 'â€', 'Ð', 'Ñ', 'ð', 'ã‚', 'ãƒ', '�']):
  86             value = fixed
  87     return re.sub(r'\s+', ' ', value).strip()
  88 
  89 
  90 def key(value):
  91     value = unicodedata.normalize('NFKD', clean(value).casefold())
  92     value = ''.join(c for c in value if not unicodedata.combining(c))
  93     value = value.replace('&', ' and ').replace('’', "'").replace('ß', 'ss')
  94     return ' '.join(re.findall(r'[^\W_]+', value, re.UNICODE))
  95 
  96 
  97 def artist_clean(value, source):
  98     value = clean(value)
  99     value = re.sub(r'\s+feat\.?\s*$', '', value, flags=re.I)
 100     if source == 'musicbrainz':
 101         value = re.sub(r'\s*\(and others\)', '', value, flags=re.I)
 102         if re.search(r'(?<!\d),|,(?!\d)', value):
 103             # MusicBrainz sort names include given-name/surname band names.
 104             parts = [p.strip() for p in value.split(',')]
 105             article = 'The ' if len(parts) > 2 and 'The' in parts else ''
 106             parts = [p for p in parts if p != 'The'] if article else parts
 107             conjunction = re.search(r'\s+(and|&)\s+', parts[1]) if len(parts) >= 2 else None
 108             if conjunction:
 109                 rest = parts[1]
 110                 value = rest[:conjunction.start()] + ' ' + parts[0] + rest[conjunction.start():conjunction.end()] + article + rest[conjunction.end():]
 111                 article = ''
 112             elif len(parts) == 2:
 113                 value = parts[1] + ' ' + parts[0]
 114             elif len(parts) >= 3:
 115                 if parts[1] in ['von', 'van', 'de']:
 116                     value = ' '.join(parts[2:] + [parts[1], parts[0]])
 117                 else:
 118                     value = ' '.join([parts[1], parts[0]] + parts[2:])
 119             value = article + value
 120     value = re.sub(r'\s*\(\d+\)', '', value)
 121     value = re.sub(r'\s*\(\.\s*$', '', value)
 122     value = re.sub(r'^(.*),\s*(The|A|An)$', r'\2 \1', value)
 123     value = value.replace('*', '')
 124     return clean(value)
 125 
 126 
 127 def title_clean(value, artist, source):
 128     value = clean(value)
 129     if source == 'lastfm':
 130         value = re.sub(r'^(?:\[explicit\]\s*|-\s*new\s*-\s*|\*popular\*\s*|Album:\s*)+', '', value, flags=re.I)
 131         # The double-space separator is a source-added artist-prefix convention.
 132         raw = str(value)
 133         if ' - ' in raw:
 134             prefix, tail = raw.split(' - ', 1)
 135             if key(artist_clean(prefix, source)) == key(artist):
 136                 value = tail.strip()
 137     if source == 'musicbrainz':
 138         value = re.sub(r'\s*\((?:album|release|orig\.)\)$', '', value, flags=re.I)
 139     return clean(value)
 140 
 141 
 142 def parse_tracks(value):
 143     try:
 144         parsed = ast.literal_eval(value)
 145         if not isinstance(parsed, (list, tuple)):
 146             return []
 147         return [clean(t) for t in parsed if isinstance(t, str) and clean(t)]
 148     except (ValueError, SyntaxError, TypeError):
 149         return []
 150 
 151 
 152 def normalize():
 153     from datetime import date
 154     valid_genres = {r['Genre Name'] for r in csv.DictReader((ROOT / 'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
 155     records, by_source, coverage, stats = [], {}, [], {}
 156     write_csv(OUT / 'sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
 157               ({'source_dataset': s, 'source_column': c, 'target_dataset': 'music_release', 'target_column': t, 'score': 1} for s in SOURCES for c, t in MAP[s].items()))
 158     transforms = {'id': 'preserve native ID exactly', 'name': 'clean Unicode/whitespace; remove verified source-added title tags and matching artist prefix', 'artist': 'clean Unicode; reorder MusicBrainz sort names; remove technical disambiguators and dangling collaboration markers', 'release-date': 'validate ISO calendar date; complete missing month/day to first; retain original precision internally', 'release-country': 'explicit country alias dictionary; retain geographic release markets', 'duration': 'integer seconds; zero/out-of-range is missing', 'label': 'clean and deduplicate pipe-separated labels', 'genre': 'first source genre; explicit alias to exhaustive Genre Name vocabulary; unmapped is empty', 'tracks': 'parse literal list; clean nonempty strings; serialize JSON array'}
 159     write_csv(WORK / 'schema_mapping_inventory.csv', ['source_dataset', 'source_column', 'target_column', 'transformation', 'reason'],
 160               ({'source_dataset': s, 'source_column': c, 'target_column': t, 'transformation': transforms[t], 'reason': 'source metadata definition and inspected values agree with target semantics'} for s in SOURCES for c, t in MAP[s].items()))
 161     for source in SOURCES:
 162         by_source[source] = []
 163         source_stats = Counter()
 164         raw_genres, mapped_genres = Counter(), Counter()
 165         with (DATA / (source + '.csv')).open(newline='') as f:
 166             for raw in csv.DictReader(f):
 167                 r = {a: '' for a in ATTRS}
 168                 for c, t in MAP[source].items():
 169                     r[t] = raw[c] if t == 'id' else clean(raw[c])
 170                 r['artist'] = artist_clean(r['artist'], source)
 171                 r['name'] = title_clean(r['name'], r['artist'], source)
 172                 r['release-country'] = COUNTRIES.get(r['release-country'], r['release-country'])
 173                 original_date = r['release-date']
 174                 precision = len(original_date)
 175                 if original_date:
 176                     expanded = original_date + ('-01-01' if len(original_date) == 4 else '-01' if len(original_date) == 7 else '')
 177                     try:
 178                         parsed = date.fromisoformat(expanded)
 179                         r['release-date'] = parsed.isoformat() if date(1900, 1, 1) <= parsed <= date(2016, 12, 31) else ''
 180                     except ValueError:
 181                         r['release-date'] = ''
 182                         source_stats['invalid_dates'] += 1
 183                     if r['release-date'] and precision < 10:
 184                         source_stats['partial_dates_completed_to_first_day'] += 1
 185                 try:
 186                     dur = int(r['duration'])
 187                     r['duration'] = str(dur) if 0 < dur <= 86400 else ''
 188                     if dur > 86400:
 189                         source_stats['duration_out_of_range'] += 1
 190                     if dur == 0:
 191                         source_stats['zero_duration_missing'] += 1
 192                 except ValueError:
 193                     r['duration'] = ''
 194                 genre = r['genre']
 195                 if genre:
 196                     raw_genres[genre] += 1
 197                     primary = genre.split('|')[0].strip()
 198                     canon = GENRES.get(primary, primary)
 199                     r['genre'] = canon if canon in valid_genres else ''
 200                     if r['genre']:
 201                         mapped_genres[genre] += 1
 202                 tc = next(c for c, t in MAP[source].items() if t == 'tracks')
 203                 tracks = parse_tracks(raw[tc])
 204                 if raw[tc] not in ['', '[]'] and not tracks:
 205                     source_stats['empty_or_unparsed_track_lists'] += 1
 206                 r['tracks'] = json.dumps(tracks, ensure_ascii=False) if tracks else ''
 207                 r['label'] = '|'.join(dict.fromkeys(clean(v) for v in r['label'].split('|') if clean(v)))
 208                 r.update(source=source, record_id=r['id'], date_precision=precision, track_list=tracks,
 209                          raw_date=original_date)
 210                 records.append(r)
 211                 by_source[source].append(len(records) - 1)
 212         write_csv(OUT / 'normalization' / (source + '.csv'), ['record_id'] + ATTRS, (records[i] for i in by_source[source]))
 213         stats[source] = {'records': len(by_source[source]), **dict(source_stats)}
 214         coverage.append({'source': source, 'attribute': 'genre', 'non_null': sum(raw_genres.values()), 'canonical': sum(mapped_genres.values()), 'unmapped': sum(raw_genres.values()) - sum(mapped_genres.values()), 'canonical_rate': sum(mapped_genres.values()) / max(1, sum(raw_genres.values()))})
 215         stats[source]['unmapped_genres'] = dict(raw_genres - mapped_genres)
 216     write_csv(WORK / 'taxonomy_coverage.csv', ['source', 'attribute', 'non_null', 'canonical', 'unmapped', 'canonical_rate'], coverage)
 217     save_json(WORK / 'taxonomy_plan.json', {'taxonomy': 'task/input/schemamatching/Music_Genres_Taxonomy.csv', 'canonical_column': 'Genre Name', 'exhaustive': True, 'aliases': GENRES, 'primary_genre': 'first source-listed genre', 'unmapped_policy': 'empty; no unsupported mapping of Non-Music', 'tracks_serialization': 'JSON string array', 'countries': COUNTRIES, 'dates': 'ISO date; partial source dates completed to first day, precision retained internally', 'duration': 'integer seconds; zero and out-of-range values missing'})
 218     save_json(WORK / 'normalization_stats.json', stats)
 219     for r in records:
 220         r['tk'] = key(r['name'])
 221         r['ak'] = key(r['artist'])
 222         r['ab'] = ' '.join(t for t in r['ak'].split() if t not in ['the', 'and', 'a', 'an', 'feat', 'featuring'])
 223         r['tb'] = key(re.sub(r'\([^)]*\)|\[[^]]*\]', ' ', r['name']))
 224         r['ts'] = set(r['tk'].split())
 225         r['aset'] = set(r['ab'].split())
 226         r['tracks_k'] = [key(t) for t in r['track_list']]
 227         r['track_set'] = set(t for t in r['tracks_k'] if t)
 228         r['track_text'] = ' | '.join(r['tracks_k'])
 229         r['track_tokens'] = set(r['track_text'].replace('|', '').split())
 230         r['track_base_set'] = {key(re.sub(r'\([^)]*\)|\[[^]]*\]', ' ', t)) for t in r['track_list']}
 231         r['track_base_set'].discard('')
 232         r['non_title_tracks'] = r['track_set'] - {r['tk'], r['tb']}
 233         r['title_numbers'] = {int(n) for n in re.findall(r'\b\d+\b', r['tk'])}
 234         roman = {'i': 1, 'ii': 2, 'iii': 3, 'iv': 4, 'v': 5, 'vi': 6, 'vii': 7, 'viii': 8, 'ix': 9, 'x': 10}
 235         if r['tk'].split() and r['tk'].split()[-1] in roman:
 236             r['title_numbers'].add(roman[r['tk'].split()[-1]])
 237         r['title_flags'] = [bool(re.search(pattern, r['tk'])) for pattern in [r'\b(?:tribute|karaoke)\b', r'\blive(?:$| (?:at|in|from|on|19\d\d|20\d\d)\b)', r'\b(?:deluxe|expanded|anniversary|bonus|collectors)\b', r'\bremix(?:es|ed)?\b']]
 238         r['live_track_fraction'] = sum(bool(re.search(r'\blive\b', t)) for t in r['tracks_k']) / max(1, len(r['tracks_k']))
 239         r['dur'] = int(r['duration']) if r['duration'] else 0
 240         r['year'] = int(r['release-date'][:4]) if r['release-date'] else 0
 241     track_frequency = Counter(t for r in records for t in r['track_set'])
 242     for r in records:
 243         r['informative_tracks'] = {t for t in r['non_title_tracks'] if len(t) >= 8 and track_frequency[t] <= 30 and not re.fullmatch(r'(?:untitled|track|intro|introduction|outro|interlude|silence|side)(?: [a-z0-9]+)?', t)}
 244     return records, by_source
 245 
 246 
 247 def lexical_matrix(records):
 248     from sklearn.feature_extraction.text import TfidfVectorizer
 249     from scipy.sparse import hstack
 250     names = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 5), min_df=2, max_df=0.3, dtype=np.float32, sublinear_tf=True)
 251     artists = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 5), min_df=2, max_df=0.3, dtype=np.float32, sublinear_tf=True)
 252     a = names.fit_transform([r['tk'] for r in records])
 253     b = artists.fit_transform([r['ak'] for r in records])
 254     return hstack([a * np.sqrt(.65), b * np.sqrt(.35)], format='csr'), a, b
 255 
 256 
 257 def embedding_matrix(by_source):
 258     import faiss
 259     faiss.omp_set_num_threads(4)
 260     emb = np.vstack([np.load(WORK / 'emb' / (s + '.npy')) for s in SOURCES]).astype('float32')
 261     faiss.normalize_L2(emb)
 262     return emb
 263 
 264 
 265 def block(records, by_source, lex, emb):
 266     import faiss
 267     pairs = set()
 268     contribution = {}
 269     def add(i, j):
 270         if i != j and records[i]['source'] != records[j]['source']:
 271             pairs.add((min(i, j), max(i, j)))
 272     def exact(attribute, max_product, min_length=1):
 273         blocks = defaultdict(lambda: defaultdict(list))
 274         for i, r in enumerate(records):
 275             v = r[attribute]
 276             if v and len(v) >= min_length:
 277                 blocks[v][r['source']].append(i)
 278         for vals in blocks.values():
 279             for s1, s2 in itertools.combinations(SOURCES, 2):
 280                 if len(vals[s1]) * len(vals[s2]) <= max_product:
 281                     for i in vals[s1]:
 282                         for j in vals[s2]:
 283                             add(i, j)
 284     n = len(pairs)
 285     exact('tk', 20000, 2)
 286     contribution['exact_title'] = len(pairs) - n
 287     n = len(pairs)
 288     exact('ak', 8000, 3)
 289     contribution['exact_artist'] = len(pairs) - n
 290     n = len(pairs)
 291     tracks = defaultdict(lambda: defaultdict(list))
 292     for i, r in enumerate(records):
 293         for t in r['track_set']:
 294             if len(t) >= 9 and len(t.split()) >= 2:
 295                 tracks[t][r['source']].append(i)
 296     for vals in tracks.values():
 297         if sum(map(len, vals.values())) > 35:
 298             continue
 299         for s1, s2 in itertools.combinations(SOURCES, 2):
 300             for i in vals[s1]:
 301                 for j in vals[s2]:
 302                     add(i, j)
 303     contribution['rare_shared_tracks'] = len(pairs) - n
 304     n = len(pairs)
 305     # Sparse cosine neighbors complement exact title, artist and track blocks.
 306     for s1, s2 in itertools.combinations(SOURCES, 2):
 307         left, right = by_source[s1], by_source[s2]
 308         for ia, ib in [(left, right), (right, left)]:
 309             target = lex[ib].T.tocsr()
 310             for start in range(0, len(ia), 256):
 311                 ids = ia[start:start + 256]
 312                 mat = (lex[ids] @ target).tocsr()
 313                 for local, i in enumerate(ids):
 314                     lo, hi = mat.indptr[local:local + 2]
 315                     scores, js = mat.data[lo:hi], mat.indices[lo:hi]
 316                     k = min(15, len(scores))
 317                     if not k:
 318                         continue
 319                     use = np.argpartition(scores, -k)[-k:]
 320                     for pos in use:
 321                         if scores[pos] >= .07:
 322                             add(i, ib[js[pos]])
 323     contribution['lexical_neighbors'] = len(pairs) - n
 324     n = len(pairs)
 325     for s1, s2 in itertools.combinations(SOURCES, 2):
 326         for a, b in [(s1, s2), (s2, s1)]:
 327             ia, ib = by_source[a], by_source[b]
 328             index = faiss.IndexFlatIP(emb.shape[1])
 329             index.add(emb[ib])
 330             distances, neighbors = index.search(emb[ia], 25)
 331             for local, i in enumerate(ia):
 332                 for d, j in zip(distances[local], neighbors[local]):
 333                     if j >= 0 and d >= .15:
 334                         add(i, ib[j])
 335     contribution['embedding_neighbors'] = len(pairs) - n
 336     pairs = np.array(sorted(pairs), dtype=np.int32)
 337     counts = Counter()
 338     degrees = Counter()
 339     for i, j in pairs:
 340         counts[records[i]['source'] + ':' + records[j]['source']] += 1
 341         degrees[int(i)] += 1
 342         degrees[int(j)] += 1
 343     universe = sum(len(by_source[a]) * len(by_source[b]) for a, b in itertools.combinations(SOURCES, 2))
 344     stats = {'n_candidates': len(pairs), 'possible_cross_source_pairs': universe, 'reduction_ratio': 1 - len(pairs) / universe,
 345              'pair_counts': dict(counts), 'incremental_block_contributions': contribution,
 346              'degree_percentiles': {s: np.percentile([degrees[i] for i in by_source[s]], [0, 25, 50, 75, 95, 100]).tolist() for s in SOURCES},
 347              'zero_candidate_records': {s: sum(degrees[i] == 0 for i in by_source[s]) for s in SOURCES}}
 348     save_json(WORK / 'blocking_stats.json', stats)
 349     write_csv(OUT / 'blocking/candidates.csv', ['id1', 'id2'], ({'id1': records[i]['id'], 'id2': records[j]['id']} for i, j in pairs))
 350     print('Blocking', json.dumps(stats), flush=True)
 351     np.save(WORK / 'candidate_indices.npy', pairs)
 352     return pairs
 353 
 354 
 355 def jac(a, b):
 356     return len(a & b) / max(1, len(a | b))
 357 
 358 
 359 def overlap(a, b):
 360     return len(a & b) / max(1, min(len(a), len(b))) if a and b else 0.
 361 
 362 
 363 def artist_alignment(a, b):
 364     aa, bb = a.split(), b.split()
 365     if not aa or not bb:
 366         return 0.
 367     if len(aa) > len(bb):
 368         aa, bb = bb, aa
 369     def sim(x, y):
 370         if x == y:
 371             return 1.
 372         if x[0] == y[0] and (len(x) == 1 or len(y) == 1):
 373             return .95
 374         if len(x) >= 2 and len(y) >= 2 and (x.startswith(y) or y.startswith(x)):
 375             return .80
 376         return fuzz.ratio(x, y) / 100 * .5
 377     remaining = list(bb)
 378     matches = []
 379     for x in sorted(aa, key=len, reverse=True):
 380         sims = [sim(x, y) for y in remaining]
 381         k = int(np.argmax(sims))
 382         matches.append(sims[k])
 383         remaining.pop(k)
 384     return sum(matches) / max(len(aa), len(bb))
 385 
 386 
 387 FEATURES = ['title_ratio', 'title_token_sort', 'title_token_set', 'title_partial', 'title_exact', 'title_compact_exact', 'title_jaccard', 'title_overlap', 'title_base_ratio', 'title_base_exact', 'title_len_ratio', 'title_numbers_jaccard',
 388             'artist_ratio', 'artist_token_sort', 'artist_token_set', 'artist_partial', 'artist_exact', 'artist_base_exact', 'artist_jaccard', 'artist_overlap', 'artist_alignment', 'artist_len_ratio',
 389             'tracks_present', 'track_intersection', 'track_jaccard', 'track_overlap', 'track_f1', 'track_same_count', 'track_count_difference', 'track_min_count', 'track_max_count', 'track_text_ratio', 'track_text_token_set', 'track_token_jaccard', 'first_track_ratio', 'last_track_ratio', 'track_raw_set_exact', 'track_base_jaccard', 'track_base_overlap', 'track_base_f1', 'non_title_shared_tracks', 'informative_shared_tracks', 'single_track_title_redundancy',
 390             'duration_present', 'duration_diff', 'duration_relative_diff', 'duration_ratio', 'duration_within5', 'duration_within30',
 391             'dates_present', 'year_difference', 'year_equal', 'date_equal', 'month_equal', 'min_date_precision', 'country_present', 'country_equal', 'country_compatible',
 392             'embedding_cosine', 'title_cosine', 'artist_cosine', 'pair_dl', 'pair_dm', 'pair_lm', 'title_lfreq', 'title_rfreq', 'artist_lfreq', 'artist_rfreq', 'title_tribute_conflict', 'title_live_conflict', 'title_extended_conflict', 'title_remix_conflict', 'track_live_conflict', 'track_base_min_count', 'title_numeric_conflict']
 393 
 394 
 395 def features(records, pairs, emb, titlemat, artistmat):
 396     tf = Counter(r['tk'] for r in records)
 397     af = Counter(r['ak'] for r in records)
 398     x = np.empty((len(pairs), len(FEATURES)), dtype=np.float32)
 399     for n, (i, j) in enumerate(pairs):
 400         a, b = records[i], records[j]
 401         at, bt, aa, ba = a['tk'], b['tk'], a['ab'], b['ab']
 402         ts, us = a['track_set'], b['track_set']
 403         nt, nu = len(ts), len(us)
 404         inter = len(ts & us)
 405         dp = bool(a['dur'] and b['dur'])
 406         dd = abs(a['dur'] - b['dur']) if dp else -1
 407         dtp = bool(a['year'] and b['year'])
 408         cp = bool(a['release-country'] and b['release-country'])
 409         same_tracks = bool(ts and us and {clean(t).casefold() for t in a['track_list']} == {clean(t).casefold() for t in b['track_list']})
 410         pair = a['source'][0] + b['source'][0]
 411         x[n] = [fuzz.ratio(at, bt) / 100, fuzz.token_sort_ratio(at, bt) / 100, fuzz.token_set_ratio(at, bt) / 100, fuzz.partial_ratio(at, bt) / 100,
 412                 int(at == bt and bool(at)), int(at.replace(' ', '') == bt.replace(' ', '') and bool(at)), jac(a['ts'], b['ts']), overlap(a['ts'], b['ts']),
 413                 fuzz.ratio(a['tb'], b['tb']) / 100, int(bool(a['tb']) and a['tb'] == b['tb']), min(len(at), len(bt)) / max(1, len(at), len(bt)), jac(set(re.findall(r'\d+', at)), set(re.findall(r'\d+', bt))),
 414                 fuzz.ratio(aa, ba) / 100, fuzz.token_sort_ratio(aa, ba) / 100, fuzz.token_set_ratio(aa, ba) / 100, fuzz.partial_ratio(aa, ba) / 100,
 415                 int(a['ak'] == b['ak'] and bool(a['ak'])), int(aa == ba and bool(aa)), jac(a['aset'], b['aset']), overlap(a['aset'], b['aset']), artist_alignment(aa, ba), min(len(aa), len(ba)) / max(1, len(aa), len(ba)),
 416                 int(bool(nt and nu)), inter, jac(ts, us), overlap(ts, us), 2 * inter / max(1, nt + nu), int(nt == nu and nt > 0), abs(nt - nu), min(nt, nu), max(nt, nu),
 417                 fuzz.ratio(a['track_text'], b['track_text']) / 100 if nt and nu else -1, fuzz.token_set_ratio(a['track_text'], b['track_text']) / 100 if nt and nu else -1,
 418                 jac(a['track_tokens'], b['track_tokens']), fuzz.ratio(a['tracks_k'][0], b['tracks_k'][0]) / 100 if nt and nu else -1,
 419                 fuzz.ratio(a['tracks_k'][-1], b['tracks_k'][-1]) / 100 if nt and nu else -1, int(same_tracks),
 420                 jac(a['track_base_set'], b['track_base_set']), overlap(a['track_base_set'], b['track_base_set']), 2 * len(a['track_base_set'] & b['track_base_set']) / max(1, len(a['track_base_set']) + len(b['track_base_set'])),
 421                 len(a['non_title_tracks'] & b['non_title_tracks']), len(a['informative_tracks'] & b['informative_tracks']), int(nt == nu == 1 and not a['non_title_tracks'] and not b['non_title_tracks']),
 422                 int(dp), min(dd, 20000), dd / max(a['dur'], b['dur']) if dp else -1, min(a['dur'], b['dur']) / max(a['dur'], b['dur']) if dp else -1, int(dp and dd <= 5), int(dp and dd <= 30),
 423                 int(dtp), min(abs(a['year'] - b['year']), 100) if dtp else -1, int(dtp and a['year'] == b['year']), int(dtp and a['release-date'] == b['release-date']), int(dtp and a['release-date'][5:7] == b['release-date'][5:7]), min(a['date_precision'], b['date_precision']),
 424                 int(cp), int(cp and a['release-country'] == b['release-country']), int(country_compatible(a['release-country'], b['release-country'])), float(emb[i] @ emb[j]), 0, 0,
 425                 int(pair == 'dl'), int(pair == 'dm'), int(pair == 'lm'), math.log1p(tf[at]), math.log1p(tf[bt]), math.log1p(af[a['ak']]), math.log1p(af[b['ak']]),
 426                 *[int(u != v) for u, v in zip(a['title_flags'], b['title_flags'])], int(abs(a['live_track_fraction'] - b['live_track_fraction']) >= .7),
 427                 min(len(a['track_base_set']), len(b['track_base_set'])), int(bool(a['title_numbers'] and b['title_numbers'] and not (a['title_numbers'] & b['title_numbers'])))]
 428         if (n + 1) % 100000 == 0:
 429             print('Features', n + 1, '/', len(pairs), flush=True)
 430     for start in range(0, len(pairs), 10000):
 431         chunk = pairs[start:start + 10000]
 432         x[start:start + len(chunk), FEATURES.index('title_cosine')] = np.asarray(titlemat[chunk[:, 0]].multiply(titlemat[chunk[:, 1]]).sum(axis=1)).ravel()
 433         x[start:start + len(chunk), FEATURES.index('artist_cosine')] = np.asarray(artistmat[chunk[:, 0]].multiply(artistmat[chunk[:, 1]]).sum(axis=1)).ravel()
 434     return x
 435 
 436 
 437 _FEATURE_CONTEXT = None
 438 
 439 
 440 def _feature_worker(bounds):
 441     start, end = bounds
 442     records, pairs, emb, titlemat, artistmat = _FEATURE_CONTEXT
 443     return start, features(records, pairs[start:end], emb, titlemat, artistmat)
 444 
 445 
 446 def parallel_features(records, pairs, emb, titlemat, artistmat):
 447     import multiprocessing as mp
 448     global _FEATURE_CONTEXT
 449     _FEATURE_CONTEXT = records, pairs, emb, titlemat, artistmat
 450     x = np.empty((len(pairs), len(FEATURES)), dtype=np.float32)
 451     chunks = [(i, min(i + 100000, len(pairs))) for i in range(0, len(pairs), 100000)]
 452     with mp.get_context('fork').Pool(8) as pool:
 453         for start, chunk in pool.imap_unordered(_feature_worker, chunks):
 454             x[start:start + len(chunk)] = chunk
 455             print('Feature chunk completed', start, len(chunk), flush=True)
 456     _FEATURE_CONTEXT = None
 457     return x
 458 
 459 
 460 def initial_scores(x):
 461     col = {name: x[:, k] for k, name in enumerate(FEATURES)}
 462     title = np.maximum(col['title_ratio'], col['title_token_sort'])
 463     artist = np.maximum(col['artist_token_sort'], col['artist_alignment'])
 464     track = col['track_f1']
 465     strong = ((title >= .85) & (artist >= .8) & ((track >= .7) | (col['tracks_present'] == 0))) | ((title >= .65) & (artist >= .6) & (track >= .95) & (col['track_min_count'] >= 2))
 466     s = np.clip((title * .38 + artist * .32 + np.maximum(0, track) * .30), .001, .99)
 467     s = np.where(strong, np.maximum(.85, s), np.minimum(.49, s))
 468     # Explicit issue evidence on two catalog sources must not be ignored.
 469     conflict = (col['pair_dm'] == 1) & (col['country_present'] == 1) & (col['country_equal'] == 0)
 470     s[conflict] *= .4
 471     return s, .7
 472 
 473 
 474 def cluster_and_fuse(records, pairs, scores, thresholds):
 475     if np.isscalar(thresholds):
 476         thresholds = np.full(len(pairs), thresholds)
 477     decisions = scores >= thresholds
 478     write_csv(OUT / 'matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
 479               ({'id1': records[i]['id'], 'id2': records[j]['id'], 'score': f'{float(score):.8f}', 'decision': int(d)} for (i, j), score, d in zip(pairs, scores, decisions)))
 480     parent = list(range(len(records)))
 481     members = {i: [i] for i in parent}
 482     sources = {i: {r['source']} for i, r in enumerate(records)}
 483     def find(i):
 484         while parent[i] != i:
 485             parent[i] = parent[parent[i]]
 486             i = parent[i]
 487         return i
 488     accepted = []
 489     rejected = Counter()
 490     # Release databases have multiple neighboring issues. A record is assigned once,
 491     # using the strongest accepted edge first, rather than title-component closure.
 492     for ix in sorted(np.flatnonzero(decisions), key=lambda k: (-float(scores[k]), int(pairs[k, 0]), int(pairs[k, 1]))):
 493         i, j = map(int, pairs[ix])
 494         a, b = find(i), find(j)
 495         if a == b:
 496             accepted.append(ix)
 497             continue
 498         if sources[a] & sources[b]:
 499             rejected['same_source_alternative'] += 1
 500             continue
 501         # Check every catalog-to-catalog bridge, not just the edge causing a merge.
 502         contradiction = False
 503         for u in members[a]:
 504             for v in members[b]:
 505                 ru, rv = records[u], records[v]
 506                 if {ru['source'], rv['source']} != {'discogs', 'musicbrainz'}:
 507                     continue
 508                 if ru['release-country'] and rv['release-country'] and not country_compatible(ru['release-country'], rv['release-country']):
 509                     contradiction = True
 510                 if ru['year'] and rv['year'] and abs(ru['year'] - rv['year']) >= 2:
 511                     contradiction = True
 512         if contradiction:
 513             rejected['issue_conflict'] += 1
 514             continue
 515         if a > b:
 516             a, b = b, a
 517         parent[b] = a
 518         members[a].extend(members.pop(b))
 519         sources[a].update(sources.pop(b))
 520         accepted.append(ix)
 521     write_csv(OUT / 'correspondences.csv', ['id1', 'id2', 'score'],
 522               ({'id1': records[pairs[ix, 0]]['id'], 'id2': records[pairs[ix, 1]]['id'], 'score': f'{float(scores[ix]):.8f}'} for ix in sorted(accepted)))
 523     groups = defaultdict(list)
 524     for i in range(len(records)):
 525         groups[find(i)].append(i)
 526     membership, fused, provenance = [], [], []
 527     conflicts = Counter()
 528     for root, indices in sorted(groups.items()):
 529         cid = 'release_' + records[min(indices)]['id']
 530         rows = [records[i] for i in indices]
 531         for r in rows:
 532             membership.append({'record_id': r['id'], 'source': r['source'], 'cluster_id': cid})
 533         result = {'_id': cid}
 534         for attr in ATTRS:
 535             val, used = resolve(rows, attr)
 536             result[attr] = val
 537             if val:
 538                 provenance.append({'_id': cid, 'attribute': attr, 'record_ids': '|'.join(used)})
 539             values = {r[attr] for r in rows if r[attr]}
 540             if len(values) > 1:
 541                 conflicts[attr] += 1
 542         fused.append(result)
 543     write_csv(OUT / 'membership.csv', ['record_id', 'source', 'cluster_id'], membership)
 544     write_csv(OUT / 'fused.csv', ['_id'] + ATTRS, fused)
 545     write_csv(OUT / 'fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)
 546     stats = {'entities': len(groups), 'records': len(records), 'accepted_edges': len(accepted), 'pairwise_positive_decisions': int(decisions.sum()),
 547              'cluster_size_histogram': dict(Counter(len(v) for v in groups.values())), 'rejected_edges': dict(rejected), 'attribute_disagreement_clusters': dict(conflicts),
 548              'fused_nonempty': {a: sum(bool(r[a]) for r in fused) for a in ATTRS}, 'multi_source_records': {s: sum(records[i]['source'] == s for v in groups.values() if len(v) > 1 for i in v) for s in SOURCES}}
 549     save_json(WORK / 'integration_stats.json', stats)
 550     print('Integration', json.dumps(stats), flush=True)
 551 
 552 
 553 def resolve(rows, attr):
 554     available = [r for r in rows if r[attr]]
 555     if not available:
 556         return '', []
 557     pref = ['discogs', 'musicbrainz', 'lastfm']
 558     if attr in ['duration', 'release-date']:
 559         pref = ['musicbrainz', 'discogs', 'lastfm']
 560     available.sort(key=lambda r: pref.index(r['source']))
 561     if attr == 'label':
 562         values = list(dict.fromkeys(v for r in available for v in r[attr].split('|') if v))
 563         return '|'.join(values), [r['id'] for r in available]
 564     if attr == 'tracks':
 565         # Choose an observed whole list; a union would invent bonus tracks and typos.
 566         def rank(r):
 567             ts = {t.casefold() for t in r['track_list']}
 568             support = sum(ts == {t.casefold() for t in q['track_list']} for q in available)
 569             return (support, len(ts), -pref.index(r['source']))
 570         chosen = max(available, key=rank)
 571         return chosen[attr], [r['id'] for r in available if {t.casefold() for t in r['track_list']} == {t.casefold() for t in chosen['track_list']}]
 572     if attr == 'duration':
 573         def rank(r):
 574             return (sum(abs(int(r[attr]) - int(q[attr])) <= 5 for q in available), -pref.index(r['source']))
 575         chosen = max(available, key=rank)
 576         return chosen[attr], [r['id'] for r in available if r[attr] == chosen[attr]]
 577     if attr == 'release-date':
 578         def rank(r):
 579             exact = sum(r[attr] == q[attr] for q in available)
 580             # Some upstream full dates already contain first-day placeholders.
 581             # Prefer a more specific supported date when these compete.
 582             effective = min(r['date_precision'], 4 if r[attr].endswith('-01-01') else 7 if r[attr].endswith('-01') else 10)
 583             return (effective, r['date_precision'], exact, -pref.index(r['source']))
 584         chosen = max(available, key=rank)
 585         return chosen[attr], [r['id'] for r in available if r[attr] == chosen[attr]]
 586     if attr == 'id':
 587         return available[0][attr], [available[0]['id']]
 588     def norm(r):
 589         return ' '.join(sorted(key(r[attr]).split())) if attr in ['name', 'artist'] else r[attr]
 590     counts = Counter(norm(r) for r in available)
 591     chosen = max(available, key=lambda r: (counts[norm(r)], -pref.index(r['source'])))
 592     return chosen[attr], [r['id'] for r in available if norm(r) == norm(chosen)]
 593 
 594 
 595 def report():
 596     norm = json.loads((WORK / 'normalization_stats.json').read_text())
 597     blocking = json.loads((WORK / 'blocking_stats.json').read_text())
 598     integration = json.loads((WORK / 'integration_stats.json').read_text())
 599     model = json.loads((WORK / 'model_info.json').read_text()) if (WORK / 'model_info.json').exists() else {'method': 'provisional interpretable similarity rules, awaiting requested teacher labels'}
 600     text = f'''# Music release integration\n\n## Entity and schema mapping\nOne entity is a particular release issue, not an abstract album or recording. All native record IDs are preserved. Metadata and inspected column contents establish the mappings in `sm_mapping.csv`. There are {sum(v['records'] for v in norm.values()):,} input records. No external data, reference solutions, or evaluation artifacts were used.\n\n## Normalization\nWhitespace and Unicode are cleaned and conservative encoding repairs applied without introducing replacement characters. Verified MusicBrainz `(album)`, `(release)`, `(orig.)` suffixes and Last.fm `[explicit]`, `- new -`, `*popular*`, `Album:` tags and matching artist prefixes are removed. MusicBrainz sort names are reordered; dangling `feat.` and Discogs numeric disambiguators are removed. Artist initials are not expanded without source evidence. Tracks are parsed as Python literals and serialized as JSON arrays with source-supported spelling, preserving version annotations. Labels remain pipe-separated when multiple labels occur.\n\nDurations are integer seconds, with zero and values outside 1–86400 treated as missing. Countries use explicit aliases to the names observed in MusicBrainz; multi-country release markets are preserved. Dates use ISO calendar format. Bare years and year-month values are completed with January 1 or day 1; their original precision is retained for matching/fusion. This completion is an explicit uncertainty, not evidence of the exact historical date.\n\nThe exhaustive genre taxonomy uses only the `Genre Name` column. The first source-listed genre is primary and explicit aliases map Electronic, Hip Hop, Funk/Soul, Reggae and Stage/Screen to taxonomy headings. The broad Folk/World/Country source category is mapped to Folk, and Latin to World Music; Non-Music, Children's, and Brass & Military are left missing rather than forced into unrelated genres. Coverage and unmapped values are recorded in `work/taxonomy_coverage.csv`, `work/taxonomy_plan.json`, and `work/normalization_stats.json`.\n\n## Blocking\nCandidates are the deduplicated union of bounded exact title blocks, artist blocks, rare shared track titles, bidirectional character-TFIDF neighbors and bidirectional 256-dimensional embedding neighbors. Blank keys never form blocks. Embeddings were obtained from the permitted embeddings endpoint and cached; rebuild has no network calls.\n\nThere are {blocking['n_candidates']:,} candidates among {blocking['possible_cross_source_pairs']:,} possible cross-source pairs (reduction ratio {blocking['reduction_ratio']:.5f}). Counts and degrees are in `work/blocking_stats.json`. The full candidate set is submitted, not a sample. These diagnostics are not a measurement of pair completeness.\n\n## Matching\n{json.dumps(model, indent=2)}\n\nSix teacher-label requests were submitted (three broad, then three likely-overlap subsets after early queries yielded few positives); only completed returned labels and an explicitly saved snapshot of completed seed judgments from our own current requests enter training. The snapshot is joined from the broker's saved prefiltered-left row indices and requested right-table indices back to native IDs; positive examples were inspected to verify the alignment. Unfinished calls supply no labels, and the fitted model, labels and seed-snapshot metadata are frozen for offline rebuild. An explicit set of pairs was also manually reviewed from catalog conflicts, incomplete track lists, sparse records and title-discrepancy audits; ambiguous reviews were skipped. Counts of labels actually used are above, and the judgments and rationales are saved in `work/manual_labels.csv`. Low-weight deterministic judgments supply additional high-evidence positives and clear negatives, including explicit issue conflicts, the same artist with different album titles, different compilations with partial track overlap, tribute/live/expanded issues, explicitly different numbered parts, and the same generic single title by different artists. Accepted-edge discrepancy review motivated these contrast categories; generated-label validation remains a small selected sample, not independent evidence of generalization. These weak examples are training-only and excluded for held-out smaller-source record IDs; they are never validation truth. Manual and teacher labels are split before training. Manual review and weak-label rules are our own judgments, not independent ground truth. Features compare title and artist edit/token/character similarities, abbreviation-compatible artist tokens, exact and fuzzy track-list evidence, duration differences, date precision and differences, country agreement/market compatibility, and cached embedding cosine. Track comparison additionally uses parenthesis/bracket-stripped names to tolerate descriptive subtitles, while retaining the full version-specific features and original output names. Separate title flags distinguish tribute/karaoke, live, expanded/deluxe/anniversary, and remix annotations, and track-level live-annotation disagreement supplies performance evidence. A missing edition annotation alone is not sufficient for a rule-generated negative: changed programs or different credited performers provide the additional contrast. The number of distinct base track names prevents treating many remixes of one song as a multi-song program. Disjoint explicit title numbers (including terminal Roman numerals) supply a numbered-issue contrast. Shared tracks other than the release title and rare informative track counts distinguish independent track evidence from a single whose lone track simply repeats its title. Missing evidence is explicit, not treated as agreement. Every candidate's score and pre-cluster 0/1 decision is exported.\n\n## Refinement and clustering\nEdges are processed in descending score, with deterministic native-order tie breaks. At most one row per source is assigned to a cluster, to avoid bridging multiple neighboring Discogs issues through an underspecified Last.fm album. Two catalog records with disjoint known country/market sets or release years separated by at least two years cannot be merged, including through a third source. Multi-country markets and Europe are allowed to overlap their member countries; a broad market is not treated as a contradictory country. All unmatched records are retained as singleton entities. This conservative one-row-per-source policy can undermerge genuine duplicate source rows; some issue distinctions are unresolvable because format/catalog number are absent. Accepted edges, not transitive closure, are exported.\n\n## Fusion\nFusion operates on final memberships and normalized source values. Nonempty canonical votes are used for text/countries/genre, with deterministic Discogs, MusicBrainz, Last.fm tie order. Labels are set-unioned. Track lists are selected whole by exact case-insensitive list-set support, then completeness, then deterministic source order; they are not unioned. Duration is a source-supported value with most agreement within five seconds (MusicBrainz first on ties), never an average. Dates prefer effective precision (first-day/year placeholders are less specific when a more detailed date competes), then original precision and agreement, then MusicBrainz on ties. This placeholder heuristic can be wrong for genuine first-of-month releases. Identifiers are selected source-native values. Per-value provenance is included. Source priority is a transparent tie-break heuristic, not a measured source-accuracy claim.\n\n## Diagnostics and limitations\nFinal integration diagnostics:\n```json\n{json.dumps(integration, indent=2)}\n```\n\nSaved `work/match_review_summary.json` and `work/match_review.json` contain low-evidence accepted edges, plausible rejected pairs, random accepted samples and three-source bridge inspections. A subthreshold third pair is inspected rather than automatically severed: missing fields, abbreviated titles and transliterated credits can give asymmetric pair scores even in a coherent cluster. The contract checker validates IDs, format, joins and artifact consistency, not correctness. Teacher judgments, if used, are our own generated labels, not benchmark ground truth; their selection makes measured recall optimistic. No independent blocking recall or fusion accuracy is available. Partial track lists can be indistinguishable from bonus-track editions, and transliterated credits, regional issues and performance annotations remain sources of identity uncertainty. Validation has been reused during feature and contrast-category diagnosis, so its reported scores should not be read as an unbiased generalization estimate.\n\n## Reproduction\nRun `bash work/rebuild.sh` from the workspace. It regenerates all submission data and this report from supplied tables, saved embedding arrays and the saved matching model, with no network access or training.\n'''
 601     tmp = OUT / 'report.md.tmp'
 602     tmp.write_text(text)
 603     tmp.replace(OUT / 'report.md')
 604 
 605 
 606 def main():
 607     p = argparse.ArgumentParser()
 608     p.add_argument('--prepare', action='store_true', help='recompute candidates and feature cache')
 609     p.add_argument('--initial', action='store_true')
 610     args = p.parse_args()
 611     records, by_source = normalize()
 612     fingerprint = hashlib.sha256(json.dumps({'records': [{k: r[k] for k in ATTRS + ['date_precision']} for r in records], 'features': FEATURES}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
 613     fp_path = WORK / 'feature_fingerprint.txt'
 614     if args.prepare or not (WORK / 'features.npz').exists() or not fp_path.exists() or fp_path.read_text().strip() != fingerprint:
 615         lex, titlemat, artistmat = lexical_matrix(records)
 616         emb = embedding_matrix(by_source)
 617         pairs = block(records, by_source, lex, emb)
 618         x = parallel_features(records, pairs, emb, titlemat, artistmat)
 619         np.savez_compressed(WORK / 'features.npz', x=x, features=np.array(FEATURES))
 620         fp_path.write_text(fingerprint + '\n')
 621     else:
 622         pairs = np.load(WORK / 'candidate_indices.npy')
 623         x = np.load(WORK / 'features.npz')['x']
 624         write_csv(OUT / 'blocking/candidates.csv', ['id1', 'id2'], ({'id1': records[i]['id'], 'id2': records[j]['id']} for i, j in pairs))
 625     if not args.initial and (WORK / 'matcher.cbm').exists():
 626         from catboost import CatBoostClassifier
 627         model = CatBoostClassifier()
 628         model.load_model(str(WORK / 'matcher.cbm'))
 629         scores = model.predict_proba(x)[:, 1]
 630         settings = json.loads((WORK / 'model_info.json').read_text())
 631         thresholds = np.full(len(pairs), settings['threshold'])
 632     else:
 633         scores, thresholds = initial_scores(x)
 634     np.save(WORK / 'scores.npy', scores)
 635     cluster_and_fuse(records, pairs, scores, thresholds)
 636     report()
 637 
 638 
 639 if __name__ == '__main__':
 640     main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/review_matches.py (69 lines)>>>
   1 #!/usr/bin/env python3
   2 """Inspect saved matcher decisions; diagnostics are not benchmark accuracy."""
   3 import csv
   4 import itertools
   5 import json
   6 from collections import Counter, defaultdict
   7 from pathlib import Path
   8 import sys
   9 sys.path.insert(0, str(Path(__file__).resolve().parent))
  10 from pipeline import ROOT, WORK, OUT, FEATURES, normalize, save_json, np
  11 
  12 records, _ = normalize()
  13 ids = {r['id']: i for i, r in enumerate(records)}
  14 pairs = np.load(WORK / 'candidate_indices.npy')
  15 x = np.load(WORK / 'features.npz')['x']
  16 scores = np.load(WORK / 'scores.npy')
  17 threshold = json.loads((WORK / 'model_info.json').read_text())['threshold']
  18 lookup = {(int(i), int(j)): n for n, (i, j) in enumerate(pairs)}
  19 accepted = [lookup[tuple(sorted((ids[r['id1']], ids[r['id2']])))] for r in csv.DictReader((OUT / 'correspondences.csv').open())]
  20 accepted = np.array(accepted)
  21 col = {name: x[:, k] for k, name in enumerate(FEATURES)}
  22 
  23 def example(n):
  24     i, j = pairs[n]
  25     a, b = records[i], records[j]
  26     return {'ids': [a['id'], b['id']], 'score': float(scores[n]),
  27             'titles': [a['name'], b['name']], 'artists': [a['artist'], b['artist']],
  28             'dates': [a['release-date'], b['release-date']],
  29             'countries': [a['release-country'], b['release-country']],
  30             'durations': [a['duration'], b['duration']],
  31             'tracks': [a['track_list'], b['track_list']],
  32             'evidence': {k: float(col[k][n]) for k in ['title_token_sort', 'artist_token_sort', 'artist_alignment', 'track_f1', 'track_base_f1', 'non_title_shared_tracks', 'informative_shared_tracks']}}
  33 
  34 reviews = {}
  35 for k in ['title_token_sort', 'artist_token_sort']:
  36     ranked = accepted[np.argsort(col[k][accepted], kind='stable')[:20]]
  37     reviews['lowest_' + k] = [example(n) for n in ranked]
  38 reviews['lowest_score'] = [example(n) for n in accepted[np.argsort(scores[accepted], kind='stable')[:20]]]
  39 rng = np.random.default_rng(271)
  40 reviews['random_accepted'] = [example(n) for n in rng.choice(accepted, min(len(accepted), 30), replace=False)]
  41 rejected = np.flatnonzero(scores < threshold)
  42 plausible = rejected[(col['title_token_sort'][rejected] > .9) & (np.maximum(col['artist_token_sort'][rejected], col['artist_alignment'][rejected]) > .8)]
  43 reviews['plausible_rejected'] = [example(n) for n in plausible[np.argsort(-scores[plausible], kind='stable')[:20]]]
  44 groups = defaultdict(list)
  45 for r in csv.DictReader((OUT / 'membership.csv').open()):
  46     groups[r['cluster_id']].append(ids[r['record_id']])
  47 triangles = []
  48 for cid, members in groups.items():
  49     if len(members) != 3:
  50         continue
  51     links = [lookup.get(tuple(sorted(p))) for p in itertools.combinations(members, 2)]
  52     minimum = min((scores[n] if n is not None else 0.) for n in links)
  53     if minimum < threshold:
  54         triangles.append((minimum, cid, links))
  55 triangles.sort()
  56 reviews['weak_triangles'] = [{'cluster': cid, 'minimum_score': float(s), 'pairs': [example(n) if n is not None else None for n in ns]} for s, cid, ns in triangles[:20]]
  57 summary = {'accepted_edges': len(accepted), 'threshold': threshold,
  58            'accepted_score_percentiles': np.percentile(scores[accepted], [0, 1, 10, 25, 50, 75, 99, 100]).tolist(),
  59            'accepted_low_title_and_low_track': int(((col['title_token_sort'][accepted] < .5) & (col['track_f1'][accepted] < .5)).sum()),
  60            'accepted_low_artist_and_no_independent_tracks': int(((col['artist_token_sort'][accepted] < .5) & (col['non_title_shared_tracks'][accepted] == 0)).sum()),
  61            'three_member_clusters': sum(len(v) == 3 for v in groups.values()),
  62            'three_member_clusters_with_subthreshold_pair': len(triangles)}
  63 save_json(WORK / 'match_review.json', reviews)
  64 save_json(WORK / 'match_review_summary.json', summary)
  65 print(json.dumps(summary, indent=2))
  66 for kind in ['lowest_title_token_sort', 'lowest_artist_token_sort', 'lowest_score', 'plausible_rejected']:
  67     print('\n' + kind)
  68     for row in reviews[kind][:12]:
  69         print(row['ids'], round(row['score'], 5), row['titles'], row['artists'], row['evidence'])
<<<END FILE work/review_matches.py>>>
<<<FILE work/snapshot_teacher.py (48 lines)>>>
   1 #!/usr/bin/env python3
   2 """Freeze completed seed judgments from this run's own pending teacher requests.
   3 
   4 The broker's seed table uses row indices; join them to its saved prefiltered
   5 left CSV and the requested right CSV, and persist only source-native IDs.
   6 This is an explicit saved snapshot, never a dependency of offline rebuild.
   7 """
   8 import csv
   9 import json
  10 from pathlib import Path
  11 import sys
  12 sys.path.insert(0, str(Path(__file__).resolve().parent))
  13 from pipeline import ROOT, WORK, write_csv, save_json
  14 
  15 REQUESTS = ['a2d9c4720489', 'ca8cbc4293dd', 'bec35b1644c6', '37219b77ad10', 'd65c79256dd2', 'e7788e3e8f23']
  16 rows = []
  17 summary = {}
  18 for rid in REQUESTS:
  19     request = json.loads((WORK / 'adl/requests' / (rid + '.json')).read_text())
  20     run_dirs = list((WORK / 'adl/runs').glob('*-' + rid))
  21     if len(run_dirs) != 1:
  22         continue
  23     run_dir = run_dirs[0]
  24     seed = run_dir / 'seed_labels_internal.csv'
  25     if not seed.exists():
  26         continue
  27     left = list(csv.DictReader((run_dir / 'prefiltered_left.csv').open()))
  28     right_path = Path(request['right_csv'])
  29     if not right_path.is_absolute():
  30         right_path = ROOT / right_path
  31     right = list(csv.DictReader(right_path.open()))
  32     lid = request['left_schema_map']['id']
  33     ridcol = request['right_schema_map']['id']
  34     n, pos = 0, 0
  35     for r in csv.DictReader(seed.open()):
  36         if r.get('label') not in ['TRUE', 'FALSE', '1', '0']:
  37             continue
  38         i, j = int(r['id1'].split(':')[-1]), int(r['id2'].split(':')[-1])
  39         if not (0 <= i < len(left) and 0 <= j < len(right)):
  40             raise ValueError('Teacher seed row-index alignment failed')
  41         label = int(r['label'] in ['TRUE', '1'])
  42         rows.append({'id1': left[i][lid], 'id2': right[j][ridcol], 'label': label, 'request_id': rid})
  43         n += 1
  44         pos += label
  45     summary[rid] = {'seed_judgments_snapshotted': n, 'positive': pos, 'request_still_pending': not (WORK / 'adl/responses' / (rid + '.json')).exists(), 'index_join': 'prefiltered_left.csv row index; requested right CSV row index'}
  46 write_csv(WORK / 'teacher_seed_snapshot.csv', ['id1', 'id2', 'label', 'request_id'], rows)
  47 save_json(WORK / 'teacher_seed_snapshot_info.json', summary)
  48 print(json.dumps(summary, indent=2))
<<<END FILE work/snapshot_teacher.py>>>
<<<FILE work/train_matcher.py (171 lines)>>>
   1 #!/usr/bin/env python3
   2 """Fit a matcher from this run's requested teacher judgments, not benchmark labels."""
   3 import csv
   4 import hashlib
   5 import json
   6 from pathlib import Path
   7 import sys
   8 
   9 sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
  10 import numpy as np
  11 from catboost import CatBoostClassifier
  12 from sklearn.metrics import precision_recall_fscore_support, average_precision_score
  13 
  14 sys.path.insert(0, str(Path(__file__).resolve().parent))
  15 from pipeline import ROOT, WORK, FEATURES, normalize, features, lexical_matrix, embedding_matrix, save_json, write_csv
  16 
  17 REQUESTS = ['a2d9c4720489', 'ca8cbc4293dd', 'bec35b1644c6', '37219b77ad10', 'd65c79256dd2', 'e7788e3e8f23']
  18 
  19 
  20 def metrics(y, s, threshold):
  21     p, r, f, _ = precision_recall_fscore_support(y, s >= threshold, average='binary', zero_division=0)
  22     return {'threshold': float(threshold), 'precision': float(p), 'recall': float(r), 'f1': float(f), 'predicted_positive': int((s >= threshold).sum())}
  23 
  24 
  25 def main():
  26     records, by_source = normalize()
  27     ids = {r['id']: i for i, r in enumerate(records)}
  28     labels = {}
  29     origins = {}
  30     paths = []
  31     for request in REQUESTS:
  32         response = WORK / 'adl/responses' / (request + '.json')
  33         if not response.exists():
  34             continue
  35         res = json.loads(response.read_text())
  36         if not res.get('ok'):
  37             continue
  38         p = Path(res['labels_csv'])
  39         if not p.is_absolute():
  40             p = ROOT / p
  41         paths.append(str(p.relative_to(ROOT)))
  42         for r in csv.DictReader(p.open()):
  43             if r['id1'] not in ids or r['id2'] not in ids:
  44                 continue
  45             i, j = sorted((ids[r['id1']], ids[r['id2']]))
  46             label = int(str(r['label']).casefold() in ['true', '1', 'yes'])
  47             if (i, j) in labels and labels[(i, j)] != label:
  48                 raise ValueError('Contradictory repeated teacher label')
  49             labels[(i, j)] = label
  50             origins[(i, j)] = request
  51     seed_snapshot = WORK / 'teacher_seed_snapshot.csv'
  52     if seed_snapshot.exists():
  53         paths.append(str(seed_snapshot.relative_to(ROOT)))
  54         for r in csv.DictReader(seed_snapshot.open()):
  55             pair = tuple(sorted((ids[r['id1']], ids[r['id2']])))
  56             if pair not in labels:
  57                 labels[pair] = int(r['label'])
  58                 origins[pair] = r['request_id'] + ':completed_seed_snapshot'
  59     teacher_pairs = set(labels)
  60     manual_path = WORK / 'manual_labels.csv'
  61     if manual_path.exists():
  62         for r in csv.DictReader(manual_path.open()):
  63             pair = tuple(sorted((ids[r['id1']], ids[r['id2']])))
  64             if pair not in labels:
  65                 labels[pair] = int(r['label'])
  66                 origins[pair] = 'own_manual_review'
  67     if len(labels) < 50 or sum(labels.values()) < 10:
  68         raise RuntimeError(f'Insufficient generated labels yet: {len(labels)} total / {sum(labels.values())} positive')
  69     label_pairs = np.array(sorted(labels), dtype=np.int32)
  70     y = np.array([labels[tuple(p)] for p in label_pairs], dtype=np.int8)
  71     pairs = np.load(WORK / 'candidate_indices.npy')
  72     x = np.load(WORK / 'features.npz')['x']
  73     pair_lookup = {(int(i), int(j)): n for n, (i, j) in enumerate(pairs)}
  74     xlabels = np.empty((len(label_pairs), x.shape[1]), dtype=np.float32)
  75     extra, extra_indices = [], []
  76     for n, p in enumerate(label_pairs):
  77         if tuple(p) in pair_lookup:
  78             xlabels[n] = x[pair_lookup[tuple(p)]]
  79         else:
  80             extra.append(p)
  81             extra_indices.append(n)
  82     if extra:
  83         _, titlemat, artistmat = lexical_matrix(records)
  84         emb = embedding_matrix(by_source)
  85         xlabels[extra_indices] = features(records, np.array(extra), emb, titlemat, artistmat)
  86     np.savez_compressed(WORK / 'labeled_features.npz', x=xlabels, y=y, pairs=label_pairs)
  87     # Split by the smaller-source record, so its alternatives cannot leak across splits.
  88     def split_record(pair):
  89         i, j = pair
  90         if len(by_source[records[i]['source']]) <= len(by_source[records[j]['source']]):
  91             return records[i]['id']
  92         return records[j]['id']
  93     val = np.array([int(hashlib.sha256(('music-val-v1:' + split_record(p)).encode()).hexdigest()[:8], 16) % 5 == 0 for p in label_pairs])
  94     for name, mask in [('train', ~val), ('val', val)]:
  95         write_csv(WORK / ('labels_' + name + '.csv'), ['id1', 'id2', 'label'],
  96                   ({'id1': records[i]['id'], 'id2': records[j]['id'], 'label': int(l)} for (i, j), l in zip(label_pairs[mask], y[mask])))
  97     # Low-weight, explicitly self-judged examples cover easy regions which an
  98     # active-learning committee deliberately under-samples. They are not truth.
  99     rng = np.random.default_rng(171)
 100     col = {c: x[:, k] for k, c in enumerate(FEATURES)}
 101     artist = np.maximum(col['artist_token_sort'], col['artist_alignment'])
 102     title = np.maximum(col['title_ratio'], col['title_token_sort'])
 103     catalog_conflict = (col['pair_dm'] == 1) & (((col['country_present'] == 1) & (col['country_compatible'] == 0)) | ((col['dates_present'] == 1) & (col['year_difference'] >= 3)))
 104     strong_pos = ((title >= .93) & (artist >= .9) & (col['track_f1'] >= .85) & (col['track_min_count'] >= 2)) | ((title >= .8) & (artist >= .75) & (col['track_f1'] >= .95) & (col['track_min_count'] >= 3)) | ((title >= .98) & (artist >= .94) & (col['tracks_present'] == 0))
 105     strong_pos |= (title >= .93) & (artist >= .75) & (col['track_base_f1'] >= .75) & (col['track_base_overlap'] >= .9) & (col['track_base_min_count'] >= 4) & (col['title_live_conflict'] == 0) & (col['title_extended_conflict'] == 0) & (col['title_remix_conflict'] == 0)
 106     strong_pos |= (title >= .95) & (col['track_f1'] >= .95) & (col['informative_shared_tracks'] >= 3)
 107     performance_conflict = ((col['title_tribute_conflict'] == 1) & (artist < .75) & (col['track_base_f1'] >= .7)) | ((col['title_live_conflict'] == 1) & (artist >= .75) & (col['title_token_set'] >= .8) & ((col['track_live_conflict'] == 1) | ((col['track_base_min_count'] >= 3) & (col['track_f1'] < .8)))) | ((col['title_extended_conflict'] == 1) & (artist >= .75) & (col['title_token_set'] >= .8) & (col['tracks_present'] == 1) & (col['track_count_difference'] >= 3) & (col['track_f1'] < .8))
 108     numbered_issue_conflict = (col['title_numeric_conflict'] == 1) & (artist >= .8) & (title >= .8)
 109     different_compilation = (artist >= .8) & (title < .5) & (col['title_token_set'] < .65) & (col['track_intersection'] >= 2) & (col['track_f1'] < .8) & (col['track_base_f1'] < .9)
 110     redundant_single = (title >= .95) & (artist < .5) & (col['artist_token_set'] < .5) & (col['single_track_title_redundancy'] == 1)
 111     strong_pos &= ~(catalog_conflict | performance_conflict | different_compilation | redundant_single | numbered_issue_conflict)
 112     nonmatch = ((col['title_token_set'] < .3) & (col['artist_token_set'] < .3) & (col['track_intersection'] == 0))
 113     different_artist = (title >= .95) & (col['artist_token_set'] < .5) & (artist < .7) & (col['non_title_shared_tracks'] == 0)
 114     different_title = (artist >= .85) & (col['title_token_set'] < .5) & (title < .55) & (col['track_intersection'] == 0) & (col['track_base_overlap'] < .2)
 115     different_program = (title >= .85) & (artist >= .8) & (col['tracks_present'] == 1) & (col['track_overlap'] < .2) & (col['track_token_jaccard'] < .35) & (col['track_max_count'] >= 4)
 116     def held_out(pair):
 117         return int(hashlib.sha256(('music-val-v1:' + split_record(pair)).encode()).hexdigest()[:8], 16) % 5 == 0
 118     weak_rows, weak_labels, weak_categories = [], [], []
 119     weak_seen = set()
 120     for category, mask, label, count in [('high_evidence_positive', strong_pos, 1, 3200), ('catalog_issue_conflict', catalog_conflict & (title >= .7) & (artist >= .6), 0, 1000), ('different_performance_or_extended_issue', performance_conflict, 0, 700), ('different_numbered_issue', numbered_issue_conflict, 0, 400), ('different_compilation', different_compilation, 0, 400), ('same_single_title_different_artist', redundant_single, 0, 700), ('different_track_program', different_program, 0, 400), ('different_artist', different_artist, 0, 1000), ('same_artist_different_title', different_title, 0, 2400), ('obvious_lexical_nonmatch', nonmatch, 0, 1500)]:
 121         pool = np.flatnonzero(mask & (~strong_pos if label == 0 else True))
 122         pool = rng.choice(pool, min(len(pool), count * 3), replace=False)
 123         chosen = [int(n) for n in pool if int(n) not in weak_seen and tuple(pairs[n]) not in labels and not held_out(pairs[n])][:count]
 124         weak_seen.update(chosen)
 125         weak_rows.extend(chosen)
 126         weak_labels.extend([label] * len(chosen))
 127         weak_categories.extend([category] * len(chosen))
 128     weak_rows = np.array(weak_rows, dtype=np.int32)
 129     weak_labels = np.array(weak_labels, dtype=np.int8)
 130     write_csv(WORK / 'labels_weak_train.csv', ['id1', 'id2', 'label', 'category'], ({'id1': records[pairs[n, 0]]['id'], 'id2': records[pairs[n, 1]]['id'], 'label': int(l), 'category': c} for n, l, c in zip(weak_rows, weak_labels, weak_categories)))
 131     xtrain = np.vstack([xlabels[~val], x[weak_rows]])
 132     ytrain = np.concatenate([y[~val], weak_labels])
 133     label_weights = np.array([3. if origins[tuple(p)] == 'own_manual_review' else 1. for p in label_pairs])
 134     weights = np.concatenate([label_weights[~val], np.full(len(weak_rows), .15)])
 135     model = CatBoostClassifier(iterations=1400, depth=6, learning_rate=.035, l2_leaf_reg=7,
 136                                loss_function='Logloss', eval_metric='Logloss', random_seed=171,
 137                                thread_count=6, verbose=100, allow_writing_files=False)
 138     model.fit(xtrain, ytrain, sample_weight=weights, eval_set=(xlabels[val], y[val]), early_stopping_rounds=140)
 139     prob = model.predict_proba(xlabels[val])[:, 1]
 140     sweep = [metrics(y[val], prob, t) for t in np.arange(.10, .951, .025)]
 141     # Maximize validation F1; choose the more precise threshold when F1 is tied.
 142     best = max(sweep, key=lambda m: (m['f1'], m['precision'], -abs(m['threshold'] - .5)))
 143     threshold = best['threshold']
 144     model.save_model(str(WORK / 'matcher.cbm'))
 145     info = {'method': 'CatBoost classifier over interpretable pair features, CPU; fitted only on training split',
 146             'teacher_request_ids': REQUESTS, 'teacher_label_files': paths, 'teacher_labels': len(teacher_pairs), 'teacher_positives': sum(labels[p] for p in teacher_pairs),
 147             'own_manually_reviewed_labels_used': sum(origin == 'own_manual_review' for origin in origins.values()), 'all_nonweak_labels': len(y),
 148             'train_labels': int((~val).sum()), 'train_positives': int(y[~val].sum()), 'val_labels': int(val.sum()), 'val_positives': int(y[val].sum()),
 149             'split': 'deterministic 80/20 hash of smaller-source native record ID, separating alternatives',
 150             'self_judged_weak_training_examples': len(weak_rows), 'weak_training_positives': int(weak_labels.sum()), 'weak_example_weight': .15, 'manual_example_weight': 3.,
 151             'threshold': threshold, 'threshold_selection': 'maximize F1 on our generated-label validation split; precision then proximity to 0.5 break ties',
 152             'validation_metrics': best, 'validation_average_precision': float(average_precision_score(y[val], prob)),
 153             'iterations': model.tree_count_, 'feature_importance': {FEATURES[k]: float(v) for k, v in enumerate(model.feature_importances_)},
 154             'labeled_positive_block_retention': float(sum(tuple(p) in pair_lookup for p in label_pairs[y == 1]) / max(1, (y == 1).sum())),
 155             'caution': 'All labels are generated judgments, including our manual reviews and low-weight rule labels. Validation excludes weak labels but is selected and not independent benchmark ground truth; recall is optimistic.'}
 156     bypair = {}
 157     valpairs = label_pairs[val]
 158     for a, b in [('discogs', 'lastfm'), ('discogs', 'musicbrainz'), ('lastfm', 'musicbrainz')]:
 159         mask = np.array([records[i]['source'] == a and records[j]['source'] == b for i, j in valpairs])
 160         if mask.sum():
 161             bypair[a + ':' + b] = {'n': int(mask.sum()), 'positives': int(y[val][mask].sum()), **metrics(y[val][mask], prob[mask], threshold)}
 162     info['validation_by_source_pair'] = bypair
 163     save_json(WORK / 'model_info.json', info)
 164     save_json(WORK / 'threshold_sweep.json', sweep)
 165     write_csv(WORK / 'validation_predictions.csv', ['id1', 'id2', 'label', 'score', 'decision'],
 166               ({'id1': records[i]['id'], 'id2': records[j]['id'], 'label': int(l), 'score': f'{float(s):.8f}', 'decision': int(s >= threshold)} for (i, j), l, s in zip(valpairs, y[val], prob)))
 167     print(json.dumps(info, indent=2))
 168 
 169 
 170 if __name__ == '__main__':
 171     main()
<<<END FILE work/train_matcher.py>>>
<<<FILE work/verify_rebuild.py (47 lines)>>>
   1 #!/usr/bin/env python3
   2 """Verify exact offline regeneration with the submission directory absent."""
   3 import hashlib
   4 import json
   5 from pathlib import Path
   6 import subprocess
   7 
   8 ROOT = Path(__file__).resolve().parents[1]
   9 OUT = ROOT / 'submission'
  10 WORK = ROOT / 'work'
  11 
  12 def manifest(directory):
  13     result = {}
  14     for p in sorted(directory.rglob('*')):
  15         if p.is_file():
  16             digest = hashlib.sha256()
  17             with p.open('rb') as f:
  18                 while chunk := f.read(1024 * 1024):
  19                     digest.update(chunk)
  20             result[str(p.relative_to(directory))] = digest.hexdigest()
  21     return result
  22 
  23 before = manifest(OUT)
  24 assert before and not any(n.endswith('.tmp') for n in before)
  25 verification = WORK / 'rebuild_verification'
  26 verification.mkdir(exist_ok=True)
  27 backup = verification / 'original_submission'
  28 assert not backup.exists(), 'Preserve earlier verification; choose a new directory explicitly.'
  29 OUT.rename(backup)
  30 try:
  31     with (verification / 'rebuild.log').open('w') as log:
  32         subprocess.run(['bash', str(WORK / 'rebuild.sh')], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
  33 except BaseException:
  34     if OUT.exists():
  35         OUT.rename(verification / 'failed_submission')
  36     backup.rename(OUT)
  37     raise
  38 after = manifest(OUT)
  39 result = {'identical': before == after, 'verified_file_count': len(before), 'before_sha256': before, 'after_sha256': after,
  40           'missing': sorted(set(before) - set(after)), 'extra': sorted(set(after) - set(before)),
  41           'changed': sorted(k for k in set(before) & set(after) if before[k] != after[k]),
  42           'method': 'Move fully hashed existing submission to a safe backup, run offline rebuild with submission absent, compare every file byte-for-byte; checker and provenance audit run inside rebuild.'}
  43 tmp = verification / 'result.json.tmp'
  44 tmp.write_text(json.dumps(result, indent=2) + '\n')
  45 tmp.replace(verification / 'result.json')
  46 print(json.dumps({k: v for k, v in result.items() if not k.endswith('sha256')}, indent=2))
  47 assert before == after, 'Offline rebuild changed submitted artifacts'
<<<END FILE work/verify_rebuild.py>>>
<<<FILE work/rebuild_verification/original_submission/report.md (222 lines)>>>
   1 # Music release integration
   2 
   3 ## Entity and schema mapping
   4 One entity is a particular release issue, not an abstract album or recording. All native record IDs are preserved. Metadata and inspected column contents establish the mappings in `sm_mapping.csv`. There are 37,255 input records. No external data, reference solutions, or evaluation artifacts were used.
   5 
   6 ## Normalization
   7 Whitespace and Unicode are cleaned and conservative encoding repairs applied without introducing replacement characters. Verified MusicBrainz `(album)`, `(release)`, `(orig.)` suffixes and Last.fm `[explicit]`, `- new -`, `*popular*`, `Album:` tags and matching artist prefixes are removed. MusicBrainz sort names are reordered; dangling `feat.` and Discogs numeric disambiguators are removed. Artist initials are not expanded without source evidence. Tracks are parsed as Python literals and serialized as JSON arrays with source-supported spelling, preserving version annotations. Labels remain pipe-separated when multiple labels occur.
   8 
   9 Durations are integer seconds, with zero and values outside 1–86400 treated as missing. Countries use explicit aliases to the names observed in MusicBrainz; multi-country release markets are preserved. Dates use ISO calendar format. Bare years and year-month values are completed with January 1 or day 1; their original precision is retained for matching/fusion. This completion is an explicit uncertainty, not evidence of the exact historical date.
  10 
  11 The exhaustive genre taxonomy uses only the `Genre Name` column. The first source-listed genre is primary and explicit aliases map Electronic, Hip Hop, Funk/Soul, Reggae and Stage/Screen to taxonomy headings. The broad Folk/World/Country source category is mapped to Folk, and Latin to World Music; Non-Music, Children's, and Brass & Military are left missing rather than forced into unrelated genres. Coverage and unmapped values are recorded in `work/taxonomy_coverage.csv`, `work/taxonomy_plan.json`, and `work/normalization_stats.json`.
  12 
  13 ## Blocking
  14 Candidates are the deduplicated union of bounded exact title blocks, artist blocks, rare shared track titles, bidirectional character-TFIDF neighbors and bidirectional 256-dimensional embedding neighbors. Blank keys never form blocks. Embeddings were obtained from the permitted embeddings endpoint and cached; rebuild has no network calls.
  15 
  16 There are 2,432,970 candidates among 377,974,751 possible cross-source pairs (reduction ratio 0.99356). Counts and degrees are in `work/blocking_stats.json`. The full candidate set is submitted, not a sample. These diagnostics are not a measurement of pair completeness.
  17 
  18 ## Matching
  19 {
  20   "method": "CatBoost classifier over interpretable pair features, CPU; fitted only on training split",
  21   "teacher_request_ids": [
  22     "a2d9c4720489",
  23     "ca8cbc4293dd",
  24     "bec35b1644c6",
  25     "37219b77ad10",
  26     "d65c79256dd2",
  27     "e7788e3e8f23"
  28   ],
  29   "teacher_label_files": [
  30     "work/teacher_seed_snapshot.csv"
  31   ],
  32   "teacher_labels": 234,
  33   "teacher_positives": 30,
  34   "own_manually_reviewed_labels_used": 124,
  35   "all_nonweak_labels": 358,
  36   "train_labels": 281,
  37   "train_positives": 88,
  38   "val_labels": 77,
  39   "val_positives": 19,
  40   "split": "deterministic 80/20 hash of smaller-source native record ID, separating alternatives",
  41   "self_judged_weak_training_examples": 9930,
  42   "weak_training_positives": 3200,
  43   "weak_example_weight": 0.15,
  44   "manual_example_weight": 3.0,
  45   "threshold": 0.4999999999999999,
  46   "threshold_selection": "maximize F1 on our generated-label validation split; precision then proximity to 0.5 break ties",
  47   "validation_metrics": {
  48     "threshold": 0.4999999999999999,
  49     "precision": 1.0,
  50     "recall": 1.0,
  51     "f1": 1.0,
  52     "predicted_positive": 19
  53   },
  54   "validation_average_precision": 0.9999999999999998,
  55   "iterations": 486,
  56   "feature_importance": {
  57     "title_ratio": 1.203165783775208,
  58     "title_token_sort": 1.2296744332009666,
  59     "title_token_set": 1.1808961453585891,
  60     "title_partial": 0.10616716378412991,
  61     "title_exact": 0.2515867195412282,
  62     "title_compact_exact": 0.211513913316953,
  63     "title_jaccard": 9.62780829224142,
  64     "title_overlap": 2.989359828358185,
  65     "title_base_ratio": 0.1084457222036898,
  66     "title_base_exact": 0.06999312186827963,
  67     "title_len_ratio": 0.04214388356977895,
  68     "title_numbers_jaccard": 0.04480176210691558,
  69     "artist_ratio": 1.7626727088325644,
  70     "artist_token_sort": 0.7605209681071088,
  71     "artist_token_set": 3.808174742945262,
  72     "artist_partial": 1.5528640790660853,
  73     "artist_exact": 0.0,
  74     "artist_base_exact": 2.5174794099527002e-11,
  75     "artist_jaccard": 2.214257833196323,
  76     "artist_overlap": 2.153625284797967,
  77     "artist_alignment": 1.1741792915132472,
  78     "artist_len_ratio": 0.05460999153039276,
  79     "tracks_present": 1.6991990529145293,
  80     "track_intersection": 0.0909273407212029,
  81     "track_jaccard": 0.7922509228752042,
  82     "track_overlap": 0.9554729029307722,
  83     "track_f1": 0.9738520704606273,
  84     "track_same_count": 0.0,
  85     "track_count_difference": 0.016653829237159374,
  86     "track_min_count": 1.1919696953085714,
  87     "track_max_count": 0.09555805674986352,
  88     "track_text_ratio": 4.325244906577696,
  89     "track_text_token_set": 0.9249815964017751,
  90     "track_token_jaccard": 1.575136709109402,
  91     "first_track_ratio": 0.37757271395515524,
  92     "last_track_ratio": 2.7402318859903527,
  93     "track_raw_set_exact": 0.18190290061986583,
  94     "track_base_jaccard": 0.46786754507604533,
  95     "track_base_overlap": 0.1658201966753307,
  96     "track_base_f1": 0.5924969333197838,
  97     "non_title_shared_tracks": 0.1525182525844621,
  98     "informative_shared_tracks": 0.4545136148659957,
  99     "single_track_title_redundancy": 0.03779324842490877,
 100     "duration_present": 0.0,
 101     "duration_diff": 0.06968283588474536,
 102     "duration_relative_diff": 0.5310807271976755,
 103     "duration_ratio": 0.11032494272322098,
 104     "duration_within5": 8.41413045068826e-06,
 105     "duration_within30": 0.0,
 106     "dates_present": 0.06271815194710158,
 107     "year_difference": 5.157278181948525,
 108     "year_equal": 0.1048177113599735,
 109     "date_equal": 0.013901892422014216,
 110     "month_equal": 0.0,
 111     "min_date_precision": 0.08216890254188731,
 112     "country_present": 14.200794091026612,
 113     "country_equal": 0.7395964514802047,
 114     "country_compatible": 13.329111185355774,
 115     "embedding_cosine": 4.014478277865391,
 116     "title_cosine": 5.299945382276615,
 117     "artist_cosine": 0.5965907924965271,
 118     "pair_dl": 0.09733719364250036,
 119     "pair_dm": 2.8611922490636235,
 120     "pair_lm": 0.0,
 121     "title_lfreq": 0.42480392771932535,
 122     "title_rfreq": 0.4857014291416289,
 123     "artist_lfreq": 0.5353384757372186,
 124     "artist_rfreq": 1.0287992274643512,
 125     "title_tribute_conflict": 0.0027486061931616857,
 126     "title_live_conflict": 0.41104174856441045,
 127     "title_extended_conflict": 0.025698684996349207,
 128     "title_remix_conflict": 4.610631736680906e-05,
 129     "track_live_conflict": 0.09185480595943803,
 130     "track_base_min_count": 0.43428375727185903,
 131     "title_numeric_conflict": 0.9302298031338687
 132   },
 133   "labeled_positive_block_retention": 1.0,
 134   "caution": "All labels are generated judgments, including our manual reviews and low-weight rule labels. Validation excludes weak labels but is selected and not independent benchmark ground truth; recall is optimistic.",
 135   "validation_by_source_pair": {
 136     "discogs:lastfm": {
 137       "n": 13,
 138       "positives": 5,
 139       "threshold": 0.4999999999999999,
 140       "precision": 1.0,
 141       "recall": 1.0,
 142       "f1": 1.0,
 143       "predicted_positive": 5
 144     },
 145     "discogs:musicbrainz": {
 146       "n": 29,
 147       "positives": 7,
 148       "threshold": 0.4999999999999999,
 149       "precision": 1.0,
 150       "recall": 1.0,
 151       "f1": 1.0,
 152       "predicted_positive": 7
 153     },
 154     "lastfm:musicbrainz": {
 155       "n": 35,
 156       "positives": 7,
 157       "threshold": 0.4999999999999999,
 158       "precision": 1.0,
 159       "recall": 1.0,
 160       "f1": 1.0,
 161       "predicted_positive": 7
 162     }
 163   }
 164 }
 165 
 166 Six teacher-label requests were submitted (three broad, then three likely-overlap subsets after early queries yielded few positives); only completed returned labels and an explicitly saved snapshot of completed seed judgments from our own current requests enter training. The snapshot is joined from the broker's saved prefiltered-left row indices and requested right-table indices back to native IDs; positive examples were inspected to verify the alignment. Unfinished calls supply no labels, and the fitted model, labels and seed-snapshot metadata are frozen for offline rebuild. An explicit set of pairs was also manually reviewed from catalog conflicts, incomplete track lists, sparse records and title-discrepancy audits; ambiguous reviews were skipped. Counts of labels actually used are above, and the judgments and rationales are saved in `work/manual_labels.csv`. Low-weight deterministic judgments supply additional high-evidence positives and clear negatives, including explicit issue conflicts, the same artist with different album titles, different compilations with partial track overlap, tribute/live/expanded issues, explicitly different numbered parts, and the same generic single title by different artists. Accepted-edge discrepancy review motivated these contrast categories; generated-label validation remains a small selected sample, not independent evidence of generalization. These weak examples are training-only and excluded for held-out smaller-source record IDs; they are never validation truth. Manual and teacher labels are split before training. Manual review and weak-label rules are our own judgments, not independent ground truth. Features compare title and artist edit/token/character similarities, abbreviation-compatible artist tokens, exact and fuzzy track-list evidence, duration differences, date precision and differences, country agreement/market compatibility, and cached embedding cosine. Track comparison additionally uses parenthesis/bracket-stripped names to tolerate descriptive subtitles, while retaining the full version-specific features and original output names. Separate title flags distinguish tribute/karaoke, live, expanded/deluxe/anniversary, and remix annotations, and track-level live-annotation disagreement supplies performance evidence. A missing edition annotation alone is not sufficient for a rule-generated negative: changed programs or different credited performers provide the additional contrast. The number of distinct base track names prevents treating many remixes of one song as a multi-song program. Disjoint explicit title numbers (including terminal Roman numerals) supply a numbered-issue contrast. Shared tracks other than the release title and rare informative track counts distinguish independent track evidence from a single whose lone track simply repeats its title. Missing evidence is explicit, not treated as agreement. Every candidate's score and pre-cluster 0/1 decision is exported.
 167 
 168 ## Refinement and clustering
 169 Edges are processed in descending score, with deterministic native-order tie breaks. At most one row per source is assigned to a cluster, to avoid bridging multiple neighboring Discogs issues through an underspecified Last.fm album. Two catalog records with disjoint known country/market sets or release years separated by at least two years cannot be merged, including through a third source. Multi-country markets and Europe are allowed to overlap their member countries; a broad market is not treated as a contradictory country. All unmatched records are retained as singleton entities. This conservative one-row-per-source policy can undermerge genuine duplicate source rows; some issue distinctions are unresolvable because format/catalog number are absent. Accepted edges, not transitive closure, are exported.
 170 
 171 ## Fusion
 172 Fusion operates on final memberships and normalized source values. Nonempty canonical votes are used for text/countries/genre, with deterministic Discogs, MusicBrainz, Last.fm tie order. Labels are set-unioned. Track lists are selected whole by exact case-insensitive list-set support, then completeness, then deterministic source order; they are not unioned. Duration is a source-supported value with most agreement within five seconds (MusicBrainz first on ties), never an average. Dates prefer effective precision (first-day/year placeholders are less specific when a more detailed date competes), then original precision and agreement, then MusicBrainz on ties. This placeholder heuristic can be wrong for genuine first-of-month releases. Identifiers are selected source-native values. Per-value provenance is included. Source priority is a transparent tie-break heuristic, not a measured source-accuracy claim.
 173 
 174 ## Diagnostics and limitations
 175 Final integration diagnostics:
 176 ```json
 177 {
 178   "entities": 30135,
 179   "records": 37255,
 180   "accepted_edges": 8597,
 181   "pairwise_positive_decisions": 9947,
 182   "cluster_size_histogram": {
 183     "3": 1508,
 184     "2": 4104,
 185     "1": 24523
 186   },
 187   "rejected_edges": {
 188     "same_source_alternative": 1245,
 189     "issue_conflict": 105
 190   },
 191   "attribute_disagreement_clusters": {
 192     "id": 5612,
 193     "duration": 3064,
 194     "release-date": 801,
 195     "tracks": 4063,
 196     "name": 2199,
 197     "artist": 1954,
 198     "release-country": 86
 199   },
 200   "fused_nonempty": {
 201     "id": 30135,
 202     "name": 30135,
 203     "artist": 30135,
 204     "release-date": 22007,
 205     "release-country": 23417,
 206     "label": 22627,
 207     "genre": 22425,
 208     "tracks": 25850,
 209     "duration": 17002
 210   },
 211   "multi_source_records": {
 212     "discogs": 4122,
 213     "lastfm": 4203,
 214     "musicbrainz": 4407
 215   }
 216 }
 217 ```
 218 
 219 Saved `work/match_review_summary.json` and `work/match_review.json` contain low-evidence accepted edges, plausible rejected pairs, random accepted samples and three-source bridge inspections. A subthreshold third pair is inspected rather than automatically severed: missing fields, abbreviated titles and transliterated credits can give asymmetric pair scores even in a coherent cluster. The contract checker validates IDs, format, joins and artifact consistency, not correctness. Teacher judgments, if used, are our own generated labels, not benchmark ground truth; their selection makes measured recall optimistic. No independent blocking recall or fusion accuracy is available. Partial track lists can be indistinguishable from bonus-track editions, and transliterated credits, regional issues and performance annotations remain sources of identity uncertainty. Validation has been reused during feature and contrast-category diagnosis, so its reported scores should not be read as an unbiased generalization estimate.
 220 
 221 ## Reproduction
 222 Run `bash work/rebuild.sh` from the workspace. It regenerates all submission data and this report from supplied tables, saved embedding arrays and the saved matching model, with no network access or training.
<<<END FILE work/rebuild_verification/original_submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music_release,id,1
   3 discogs,title_str,music_release,name,1
   4 discogs,performer,music_release,artist,1
   5 discogs,pub_dt,music_release,release-date,1
   6 discogs,origin_loc,music_release,release-country,1
   7 discogs,duration,music_release,duration,1
   8 discogs,imprint,music_release,label,1
   9 discogs,category,music_release,genre,1
  10 discogs,tracks_track-name,music_release,tracks,1
  11 lastfm,item_code,music_release,id,1
  12 lastfm,album_title,music_release,name,1
  13 lastfm,band,music_release,artist,1
  14 lastfm,album_length,music_release,duration,1
  15 lastfm,tracks_track-name,music_release,tracks,1
  16 musicbrainz,Attribute_1,music_release,id,1
  17 musicbrainz,Attribute_2,music_release,name,1
  18 musicbrainz,Attribute_3,music_release,artist,1
  19 musicbrainz,Attribute_4,music_release,release-date,1
  20 musicbrainz,Attribute_5,music_release,release-country,1
  21 musicbrainz,Attribute_6,music_release,duration,1
  22 musicbrainz,Attribute_9,music_release,tracks,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 0,
   3  "invocations_left": 12,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 3,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.2296,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.7704
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/37219b77ad10.json (30 lines)>>>
   1 {
   2  "id": "37219b77ad10",
   3  "left_csv": "work/label_inputs/musicbrainz_for_lastfm.csv",
   4  "right_csv": "task/input/data/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz_for_lastfm.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "item_code",
  19   "title": "album_title",
  20   "artist": "band",
  21   "duration": "album_length",
  22   "tracks": "tracks_track-name"
  23  },
  24  "target_size": 1200,
  25  "target_positives": 250,
  26  "seed_size": 80,
  27  "seed_positives": 25,
  28  "faiss_k": 10,
  29  "run_name": "focused_mb_lfm"
  30 }
<<<END FILE work/adl/requests/37219b77ad10.json>>>
<<<FILE work/adl/requests/6ebe1dcde86f.json (30 lines)>>>
   1 {
   2  "id": "6ebe1dcde86f",
   3  "left_csv": "task/input/data/lastfm.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "duration": "album_length",
  13   "tracks": "tracks_track-name"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "date": "pub_dt",
  20   "country": "origin_loc",
  21   "duration": "duration",
  22   "label": "imprint",
  23   "genre": "category",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 2000,
  27  "target_positives": 500,
  28  "faiss_k": 30,
  29  "run_name": "lastfm_discogs"
  30 }
<<<END FILE work/adl/requests/6ebe1dcde86f.json>>>
<<<FILE work/adl/requests/a2d9c4720489.json (28 lines)>>>
   1 {
   2  "id": "a2d9c4720489",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "item_code",
  19   "title": "album_title",
  20   "artist": "band",
  21   "duration": "album_length",
  22   "tracks": "tracks_track-name"
  23  },
  24  "target_size": 1800,
  25  "target_positives": 450,
  26  "faiss_k": 30,
  27  "run_name": "musicbrainz_lastfm"
  28 }
<<<END FILE work/adl/requests/a2d9c4720489.json>>>
<<<FILE work/adl/requests/b6b467c51cd7.json (32 lines)>>>
   1 {
   2  "id": "b6b467c51cd7",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "date": "pub_dt",
  22   "country": "origin_loc",
  23   "duration": "duration",
  24   "label": "imprint",
  25   "genre": "category",
  26   "tracks": "tracks_track-name"
  27  },
  28  "target_size": 1800,
  29  "target_positives": 450,
  30  "faiss_k": 30,
  31  "run_name": "musicbrainz_discogs"
  32 }
<<<END FILE work/adl/requests/b6b467c51cd7.json>>>
<<<FILE work/adl/requests/bec35b1644c6.json (30 lines)>>>
   1 {
   2  "id": "bec35b1644c6",
   3  "left_csv": "task/input/data/lastfm.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "duration": "album_length",
  13   "tracks": "tracks_track-name"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "date": "pub_dt",
  20   "country": "origin_loc",
  21   "duration": "duration",
  22   "imprint": "imprint",
  23   "genre": "category",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 2000,
  27  "target_positives": 500,
  28  "faiss_k": 30,
  29  "run_name": "lastfm_discogs"
  30 }
<<<END FILE work/adl/requests/bec35b1644c6.json>>>
<<<FILE work/adl/requests/ca8cbc4293dd.json (32 lines)>>>
   1 {
   2  "id": "ca8cbc4293dd",
   3  "left_csv": "task/input/data/musicbrainz.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "date": "pub_dt",
  22   "country": "origin_loc",
  23   "duration": "duration",
  24   "imprint": "imprint",
  25   "genre": "category",
  26   "tracks": "tracks_track-name"
  27  },
  28  "target_size": 1800,
  29  "target_positives": 450,
  30  "faiss_k": 30,
  31  "run_name": "musicbrainz_discogs"
  32 }
<<<END FILE work/adl/requests/ca8cbc4293dd.json>>>
<<<FILE work/adl/requests/d65c79256dd2.json (34 lines)>>>
   1 {
   2  "id": "d65c79256dd2",
   3  "left_csv": "work/label_inputs/musicbrainz_for_discogs.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz_for_discogs.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "artist": "Attribute_3",
  12   "date": "Attribute_4",
  13   "country": "Attribute_5",
  14   "duration": "Attribute_6",
  15   "tracks": "Attribute_9"
  16  },
  17  "right_schema_map": {
  18   "id": "rec_uid",
  19   "title": "title_str",
  20   "artist": "performer",
  21   "date": "pub_dt",
  22   "country": "origin_loc",
  23   "duration": "duration",
  24   "imprint": "imprint",
  25   "genre": "category",
  26   "tracks": "tracks_track-name"
  27  },
  28  "target_size": 1200,
  29  "target_positives": 250,
  30  "seed_size": 80,
  31  "seed_positives": 25,
  32  "faiss_k": 10,
  33  "run_name": "focused_mb_dc"
  34 }
<<<END FILE work/adl/requests/d65c79256dd2.json>>>
<<<FILE work/adl/requests/e7788e3e8f23.json (32 lines)>>>
   1 {
   2  "id": "e7788e3e8f23",
   3  "left_csv": "work/label_inputs/lastfm_for_discogs.csv",
   4  "right_csv": "task/input/data/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm_for_discogs.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "item_code",
  10   "title": "album_title",
  11   "artist": "band",
  12   "duration": "album_length",
  13   "tracks": "tracks_track-name"
  14  },
  15  "right_schema_map": {
  16   "id": "rec_uid",
  17   "title": "title_str",
  18   "artist": "performer",
  19   "date": "pub_dt",
  20   "country": "origin_loc",
  21   "duration": "duration",
  22   "imprint": "imprint",
  23   "genre": "category",
  24   "tracks": "tracks_track-name"
  25  },
  26  "target_size": 1200,
  27  "target_positives": 250,
  28  "seed_size": 80,
  29  "seed_positives": 25,
  30  "faiss_k": 10,
  31  "run_name": "focused_lfm_dc"
  32 }
<<<END FILE work/adl/requests/e7788e3e8f23.json>>>
<<<FILE work/adl/responses/37219b77ad10.json (20 lines)>>>
   1 {
   2  "id": "37219b77ad10",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 1,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.0942,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.9058
  19  }
  20 }
<<<END FILE work/adl/responses/37219b77ad10.json>>>
<<<FILE work/adl/responses/6ebe1dcde86f.json (21 lines)>>>
   1 {
   2  "id": "6ebe1dcde86f",
   3  "ok": false,
   4  "error": "right_schema_map uses reserved target field 'label'",
   5  "cost_usd": 0.0,
   6  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": null,
  11  "quota": {
  12   "invocations_used": 1,
  13   "invocations_left": 11,
  14   "max_invocations": 12,
  15   "quota_refunds_used": 0,
  16   "max_quota_refunds": 3,
  17   "teacher_spend_usd": 0.0,
  18   "max_teacher_usd": 15.0,
  19   "teacher_usd_left": 15.0
  20  }
  21 }
<<<END FILE work/adl/responses/6ebe1dcde86f.json>>>
<<<FILE work/adl/responses/a2d9c4720489.json (35 lines)>>>
   1 {
   2  "id": "a2d9c4720489",
   3  "ok": false,
   4  "error": "ADL exit -9:  neg=128, neg_target=70, pos=23, pos_target=30]\nSeed labeling:  33%|\u2588\u2588\u2588\u258e      | 1323/4000 [1:20:32<1:53:30,  2.54s/call, accepted=151, calls=1301/4000, neg=128, neg_target=70, pos=23, pos_target=30]\nSeed labeling:  33%|\u2588\u2588\u2588\u258e      | 1324/4000 [1:20:36<2:03:57,  2.78s/call, accepted=151, calls=1301/4000, neg=128, neg_target=70, pos=23, pos_target=30]\nSeed labeling:  33%|\u2588\u2588\u2588\u258e      | 1325/4000 [1:20:39<2:11:39,  2.95s/call, accepted=151, calls=1301/4000, neg=128, neg_target=70, pos=23, pos_target=30]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/musicbrainz.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_lastfm-a2d9c4720489/left_full.npy",
  12    "n_rows": 4763,
  13    "id_column": "Attribute_1"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/lastfm.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_lastfm-a2d9c4720489/right_full.npy",
  18    "n_rows": 9865,
  19    "id_column": "item_code"
  20   }
  21  },
  22  "cost_usd": 0.094241,
  23  "quota_refunded": true,
  24  "invocation": 1,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0942,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.9058
  34  }
  35 }
<<<END FILE work/adl/responses/a2d9c4720489.json>>>
<<<FILE work/adl/responses/b6b467c51cd7.json (21 lines)>>>
   1 {
   2  "id": "b6b467c51cd7",
   3  "ok": false,
   4  "error": "right_schema_map uses reserved target field 'label'",
   5  "cost_usd": 0.0,
   6  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": null,
  11  "quota": {
  12   "invocations_used": 1,
  13   "invocations_left": 11,
  14   "max_invocations": 12,
  15   "quota_refunds_used": 0,
  16   "max_quota_refunds": 3,
  17   "teacher_spend_usd": 0.0,
  18   "max_teacher_usd": 15.0,
  19   "teacher_usd_left": 15.0
  20  }
  21 }
<<<END FILE work/adl/responses/b6b467c51cd7.json>>>
<<<FILE work/adl/responses/bec35b1644c6.json (35 lines)>>>
   1 {
   2  "id": "bec35b1644c6",
   3  "ok": false,
   4  "error": "ADL exit -9: s=1054/4000, neg=231, neg_target=70, pos=35, pos_target=30]\nSeed labeling:  26%|\u2588\u2588\u258b       | 1054/4000 [1:12:30<3:22:41,  4.13s/call, accepted=266, calls=1054/4000, neg=231, neg_target=70, pos=35, pos_target=30]\n\nAL features pool:   0%|          | 0/20000 [00:00<?, ?row/s]\nAL features pool:  34%|\u2588\u2588\u2588\u258d      | 6840/20000 [00:00<00:00, 68388.49row/s]\nAL features pool:  68%|\u2588\u2588\u2588\u2588\u2588\u2588\u258a   | 13679/20000 [00:00<00:00, 65121.30row/s]\n                                                                           \n",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/lastfm.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm_discogs-bec35b1644c6/left_full.npy",
  12    "n_rows": 9865,
  13    "id_column": "item_code"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/discogs.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lastfm_discogs-bec35b1644c6/right_full.npy",
  18    "n_rows": 22627,
  19    "id_column": "rec_uid"
  20   }
  21  },
  22  "cost_usd": 0.087972,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 0,
  27   "invocations_left": 12,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.2296,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.7704
  34  }
  35 }
<<<END FILE work/adl/responses/bec35b1644c6.json>>>
<<<FILE work/adl/responses/ca8cbc4293dd.json (35 lines)>>>
   1 {
   2  "id": "ca8cbc4293dd",
   3  "ok": false,
   4  "error": "ADL exit -9:            \n\nAL features train:   0%|          | 0/1100 [00:00<?, ?row/s]\n                                                            \n\nAL features pool:   0%|          | 0/20000 [00:00<?, ?row/s]\nAL features pool:  31%|\u2588\u2588\u2588       | 6196/20000 [00:00<00:00, 61947.80row/s]\nAL features pool:  62%|\u2588\u2588\u2588\u2588\u2588\u2588\u258f   | 12391/20000 [00:00<00:00, 58687.41row/s]\nAL features pool:  93%|\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u2588\u258e| 18586/20000 [00:00<00:00, 60130.03row/s]\n                                                                           \n",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/musicbrainz.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/left_full.npy",
  12    "n_rows": 4763,
  13    "id_column": "Attribute_1"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/task/input/data/discogs.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/right_full.npy",
  18    "n_rows": 22627,
  19    "id_column": "rec_uid"
  20   }
  21  },
  22  "cost_usd": 0.047415,
  23  "quota_refunded": true,
  24  "invocation": 2,
  25  "quota": {
  26   "invocations_used": 1,
  27   "invocations_left": 11,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 2,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.1417,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.8583
  34  }
  35 }
<<<END FILE work/adl/responses/ca8cbc4293dd.json>>>
<<<FILE work/adl/responses/d65c79256dd2.json (20 lines)>>>
   1 {
   2  "id": "d65c79256dd2",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 1,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.0942,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.9058
  19  }
  20 }
<<<END FILE work/adl/responses/d65c79256dd2.json>>>
<<<FILE work/adl/responses/e7788e3e8f23.json (20 lines)>>>
   1 {
   2  "id": "e7788e3e8f23",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 1,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.0942,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.9058
  19  }
  20 }
<<<END FILE work/adl/responses/e7788e3e8f23.json>>>
<<<FILE work/adl/runs/lastfm_discogs-bec35b1644c6/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lastfm_discogs-bec35b1644c6/entity_definition.txt>>>
<<<FILE work/adl/runs/lastfm_discogs-bec35b1644c6/left_schema_map.json (1 line)>>>
   1 {"id": "item_code", "title": "album_title", "artist": "band", "duration": "album_length", "tracks": "tracks_track-name"}
<<<END FILE work/adl/runs/lastfm_discogs-bec35b1644c6/left_schema_map.json>>>
<<<FILE work/adl/runs/lastfm_discogs-bec35b1644c6/right_schema_map.json (1 line)>>>
   1 {"id": "rec_uid", "title": "title_str", "artist": "performer", "date": "pub_dt", "country": "origin_loc", "duration": "duration", "imprint": "imprint", "genre": "category", "tracks": "tracks_track-name"}
<<<END FILE work/adl/runs/lastfm_discogs-bec35b1644c6/right_schema_map.json>>>
<<<FILE work/adl/runs/lastfm_discogs-bec35b1644c6/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 1054,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 52,
  10   "queries_with_matches": 26,
  11   "token_usage": {
  12     "prompt_tokens": 316769,
  13     "completion_tokens": 155801,
  14     "total_tokens": 472570,
  15     "seed_prompt_tokens": 316769,
  16     "seed_completion_tokens": 155801,
  17     "seed_total_tokens": 472570,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/lastfm_discogs-bec35b1644c6/run_state.json>>>
<<<FILE work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/left_schema_map.json (1 line)>>>
   1 {"id": "Attribute_1", "title": "Attribute_2", "artist": "Attribute_3", "date": "Attribute_4", "country": "Attribute_5", "duration": "Attribute_6", "tracks": "Attribute_9"}
<<<END FILE work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/left_schema_map.json>>>
<<<FILE work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 540,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 41,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 173825,
  13     "completion_tokens": 82426,
  14     "total_tokens": 256251,
  15     "seed_prompt_tokens": 173825,
  16     "seed_completion_tokens": 82426,
  17     "seed_total_tokens": 256251,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/run_state.json>>>
<<<FILE work/adl/runs/musicbrainz_lastfm-a2d9c4720489/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 1220,
   4   "seed_pos": 20,
   5   "seed_neg": 116,
   6   "seed_total": 136,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 56,
  10   "queries_with_matches": 20,
  11   "token_usage": {
  12     "prompt_tokens": 352306,
  13     "completion_tokens": 160422,
  14     "total_tokens": 512728,
  15     "seed_prompt_tokens": 352306,
  16     "seed_completion_tokens": 160422,
  17     "seed_total_tokens": 512728,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/musicbrainz_lastfm-a2d9c4720489/run_state.json>>>
<<<FILE work/audit_results.json (30 lines)>>>
   1 {
   2   "problems": [],
   3   "normalized_records": 37255,
   4   "membership_records": 37255,
   5   "fused_entities": 30135,
   6   "candidates": 2432970,
   7   "scored_pairs": 2432970,
   8   "precluster_positives": 9947,
   9   "accepted_edges": 8597,
  10   "invalid_values": {},
  11   "unsupported_fused_values": {},
  12   "cluster_sizes": {
  13     "3": 1508,
  14     "2": 4104,
  15     "1": 24523
  16   },
  17   "fused_attribute_nonempty_rates": {
  18     "id": 1.0,
  19     "name": 1.0,
  20     "artist": 1.0,
  21     "release-date": 0.7302804048448648,
  22     "release-country": 0.7770698523311764,
  23     "label": 0.7508544881367181,
  24     "genre": 0.7441513190642111,
  25     "tracks": 0.857806537249046,
  26     "duration": 0.5641944582711134
  27   },
  28   "provenance_values": 223733,
  29   "sample_multisource_clusters_checked": 24
  30 }
<<<END FILE work/audit_results.json>>>
<<<FILE work/blocking_stats.json (48 lines)>>>
   1 {
   2   "n_candidates": 2432970,
   3   "possible_cross_source_pairs": 377974751,
   4   "reduction_ratio": 0.9935631414702618,
   5   "pair_counts": {
   6     "discogs:lastfm": 1055736,
   7     "discogs:musicbrainz": 925417,
   8     "lastfm:musicbrainz": 451817
   9   },
  10   "incremental_block_contributions": {
  11     "exact_title": 64208,
  12     "exact_artist": 17641,
  13     "rare_shared_tracks": 59469,
  14     "lexical_neighbors": 863972,
  15     "embedding_neighbors": 1427680
  16   },
  17   "degree_percentiles": {
  18     "discogs": [
  19       54.0,
  20       78.0,
  21       82.0,
  22       90.0,
  23       122.0,
  24       437.0
  25     ],
  26     "lastfm": [
  27       56.0,
  28       84.0,
  29       102.0,
  30       157.0,
  31       373.0,
  32       3524.0
  33     ],
  34     "musicbrainz": [
  35       61.0,
  36       153.0,
  37       218.0,
  38       340.0,
  39       694.8999999999996,
  40       2905.0
  41     ]
  42   },
  43   "zero_candidate_records": {
  44     "discogs": 0,
  45     "lastfm": 0,
  46     "musicbrainz": 0
  47   }
  48 }
<<<END FILE work/blocking_stats.json>>>
<<<FILE work/canonical_prepare_check.log (5 lines)>>>
   1 {
   2  "ok": true,
   3  "problems": [],
   4  "warnings": []
   5 }
<<<END FILE work/canonical_prepare_check.log>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795717621.551572, "out": "musicbrainz.npy", "n": 4763, "tokens": 423765, "cost_usd": 0.008475}
   2 {"ts": 1795717626.5395432, "out": "lastfm.npy", "n": 9865, "tokens": 415123, "cost_usd": 0.008302}
   3 {"ts": 1795717640.390651, "out": "discogs.npy", "n": 22627, "tokens": 2001420, "cost_usd": 0.040028}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/embed_lastfm.log (40 lines)>>>
   1   embedded 256/9865
   2   embedded 512/9865
   3   embedded 768/9865
   4   embedded 1024/9865
   5   embedded 1280/9865
   6   embedded 1536/9865
   7   embedded 1792/9865
   8   embedded 2048/9865
   9   embedded 2304/9865
  10   embedded 2560/9865
  11   embedded 2816/9865
  12   embedded 3072/9865
  13   embedded 3328/9865
  14   embedded 3584/9865
  15   embedded 3840/9865
  16   embedded 4096/9865
  17   embedded 4352/9865
  18   embedded 4608/9865
  19   embedded 4864/9865
  20   embedded 5120/9865
  21   embedded 5376/9865
  22   embedded 5632/9865
  23   embedded 5888/9865
  24   embedded 6144/9865
  25   embedded 6400/9865
  26   embedded 6656/9865
  27   embedded 6912/9865
  28   embedded 7168/9865
  29   embedded 7424/9865
  30   embedded 7680/9865
  31   embedded 7936/9865
  32   embedded 8192/9865
  33   embedded 8448/9865
  34   embedded 8704/9865
  35   embedded 8960/9865
  36   embedded 9216/9865
  37   embedded 9472/9865
  38   embedded 9728/9865
  39   embedded 9865/9865
  40 wrote work/emb/lastfm.npy  shape=(9865, 256)  tokens=415123  ~$0.0083
<<<END FILE work/embed_lastfm.log>>>
<<<FILE work/embed_musicbrainz.log (20 lines)>>>
   1   embedded 256/4763
   2   embedded 512/4763
   3   embedded 768/4763
   4   embedded 1024/4763
   5   embedded 1280/4763
   6   embedded 1536/4763
   7   embedded 1792/4763
   8   embedded 2048/4763
   9   embedded 2304/4763
  10   embedded 2560/4763
  11   embedded 2816/4763
  12   embedded 3072/4763
  13   embedded 3328/4763
  14   embedded 3584/4763
  15   embedded 3840/4763
  16   embedded 4096/4763
  17   embedded 4352/4763
  18   embedded 4608/4763
  19   embedded 4763/4763
  20 wrote work/emb/musicbrainz.npy  shape=(4763, 256)  tokens=423765  ~$0.0085
<<<END FILE work/embed_musicbrainz.log>>>
<<<FILE work/environment.json (15 lines)>>>
   1 {
   2   "python": "3.12.13",
   3   "cuda_available": true,
   4   "compute": "CPU character retrieval, feature construction and CatBoost; GPU not required",
   5   "packages": {
   6     "catboost": "1.2.10",
   7     "scikit-learn": "1.9.0",
   8     "rapidfuzz": "3.14.5",
   9     "ftfy": "6.3.1",
  10     "faiss": "1.14.3",
  11     "numpy": "2.5.5"
  12   },
  13   "embedding_model": "text-embedding-3-small",
  14   "embedding_dimensions": 256
  15 }
<<<END FILE work/environment.json>>>
<<<FILE work/feature_extension_audit.json (13 lines)>>>
   1 {
   2   "appended_features": [
   3     "title_tribute_conflict",
   4     "title_live_conflict",
   5     "title_extended_conflict",
   6     "title_remix_conflict",
   7     "track_live_conflict"
   8   ],
   9   "candidates": 2432970,
  10   "checked_against_full_feature_function": 64,
  11   "maximum_absolute_difference": 0.0,
  12   "fingerprint": "2ea85fc5019a951fdd01a146333a6a21d0599912bfb8ee12bb2fe3d77dc1d5e5"
  13 }
<<<END FILE work/feature_extension_audit.json>>>
<<<FILE work/feature_fingerprint.txt (1 line)>>>
   1 2b044dcda18ad563fe5ce7f5e257bc7dffebcf243e29b60dc46cbd40e1ec8496
<<<END FILE work/feature_fingerprint.txt>>>
<<<FILE work/final_feature_check.log (1 line)>>>
   1 Targeted feature-cache consistency checks passed.
<<<END FILE work/final_feature_check.log>>>
<<<FILE work/final_rebuild_verification.log (8 lines)>>>
   1 {
   2   "identical": true,
   3   "verified_file_count": 11,
   4   "missing": [],
   5   "extra": [],
   6   "changed": [],
   7   "method": "Move fully hashed existing submission to a safe backup, run offline rebuild with submission absent, compare every file byte-for-byte; checker and provenance audit run inside rebuild."
   8 }
<<<END FILE work/final_rebuild_verification.log>>>
<<<FILE work/initial_pipeline.log (26 lines)>>>
   1 Blocking {"n_candidates": 2433666, "possible_cross_source_pairs": 377974751, "reduction_ratio": 0.9935613000774224, "pair_counts": {"discogs:lastfm": 1056047, "discogs:musicbrainz": 925524, "lastfm:musicbrainz": 452095}, "incremental_block_contributions": {"exact_title": 60122, "exact_artist": 17986, "rare_shared_tracks": 59814, "lexical_neighbors": 867387, "embedding_neighbors": 1428357}, "degree_percentiles": {"discogs": [54.0, 78.0, 82.0, 90.0, 122.0, 436.0], "lastfm": [56.0, 84.0, 102.0, 157.0, 373.0, 3531.0], "musicbrainz": [61.0, 152.0, 218.0, 341.5, 696.8999999999996, 2906.0]}, "zero_candidate_records": {"discogs": 0, "lastfm": 0, "musicbrainz": 0}}
   2 Features 100000 / 2433666
   3 Features 200000 / 2433666
   4 Features 300000 / 2433666
   5 Features 400000 / 2433666
   6 Features 500000 / 2433666
   7 Features 600000 / 2433666
   8 Features 700000 / 2433666
   9 Features 800000 / 2433666
  10 Features 900000 / 2433666
  11 Features 1000000 / 2433666
  12 Features 1100000 / 2433666
  13 Features 1200000 / 2433666
  14 Features 1300000 / 2433666
  15 Features 1400000 / 2433666
  16 Features 1500000 / 2433666
  17 Features 1600000 / 2433666
  18 Features 1700000 / 2433666
  19 Features 1800000 / 2433666
  20 Features 1900000 / 2433666
  21 Features 2000000 / 2433666
  22 Features 2100000 / 2433666
  23 Features 2200000 / 2433666
  24 Features 2300000 / 2433666
  25 Features 2400000 / 2433666
  26 Integration {"entities": 31196, "records": 37255, "accepted_edges": 7155, "pairwise_positive_decisions": 8459, "cluster_size_histogram": {"3": 1172, "2": 3715, "1": 26309}, "rejected_edges": {"issue_conflict": 132, "same_source_alternative": 1172}, "attribute_disagreement_clusters": {"id": 4887, "duration": 2497, "release-date": 707, "tracks": 3423, "name": 2041, "artist": 1608}, "fused_nonempty": {"id": 31196, "name": 31196, "artist": 31196, "release-date": 22308, "release-country": 23695, "label": 22627, "genre": 22299, "tracks": 26808, "duration": 17794}, "multi_source_records": {"discogs": 3664, "lastfm": 3454, "musicbrainz": 3828}}
<<<END FILE work/initial_pipeline.log>>>
<<<FILE work/integration_stats.json (40 lines)>>>
   1 {
   2   "entities": 30135,
   3   "records": 37255,
   4   "accepted_edges": 8597,
   5   "pairwise_positive_decisions": 9947,
   6   "cluster_size_histogram": {
   7     "3": 1508,
   8     "2": 4104,
   9     "1": 24523
  10   },
  11   "rejected_edges": {
  12     "same_source_alternative": 1245,
  13     "issue_conflict": 105
  14   },
  15   "attribute_disagreement_clusters": {
  16     "id": 5612,
  17     "duration": 3064,
  18     "release-date": 801,
  19     "tracks": 4063,
  20     "name": 2199,
  21     "artist": 1954,
  22     "release-country": 86
  23   },
  24   "fused_nonempty": {
  25     "id": 30135,
  26     "name": 30135,
  27     "artist": 30135,
  28     "release-date": 22007,
  29     "release-country": 23417,
  30     "label": 22627,
  31     "genre": 22425,
  32     "tracks": 25850,
  33     "duration": 17002
  34   },
  35   "multi_source_records": {
  36     "discogs": 4122,
  37     "lastfm": 4203,
  38     "musicbrainz": 4407
  39   }
  40 }
<<<END FILE work/integration_stats.json>>>
<<<FILE work/issue_extension.log (1 line)>>>
   1 Extended and verified (2432970, 75)
<<<END FILE work/issue_extension.log>>>
<<<FILE work/issue_feature_extension_audit.json (10 lines)>>>
   1 {
   2   "appended_features": [
   3     "track_base_min_count",
   4     "title_numeric_conflict"
   5   ],
   6   "candidates": 2432970,
   7   "checked_against_full_feature_function": 64,
   8   "maximum_absolute_difference": 0.0,
   9   "fingerprint": "2b044dcda18ad563fe5ce7f5e257bc7dffebcf243e29b60dc46cbd40e1ec8496"
  10 }
<<<END FILE work/issue_feature_extension_audit.json>>>
<<<FILE work/label_focused_lfm_dc.log (1 line)>>>
   1 labeling request e7788e3e8f23 submitted; waiting for the harness…
<<<END FILE work/label_focused_lfm_dc.log>>>
<<<FILE work/label_focused_mb_dc.log (1 line)>>>
   1 labeling request d65c79256dd2 submitted; waiting for the harness…
<<<END FILE work/label_focused_mb_dc.log>>>
<<<FILE work/label_focused_mb_lfm.log (1 line)>>>
   1 labeling request 37219b77ad10 submitted; waiting for the harness…
<<<END FILE work/label_focused_mb_lfm.log>>>
<<<FILE work/label_lfm_discogs.log (24 lines)>>>
   1 labeling request 6ebe1dcde86f submitted; waiting for the harness…
   2 
   3 LABELING FAILED: right_schema_map uses reserved target field 'label'
   4 {
   5  "id": "6ebe1dcde86f",
   6  "ok": false,
   7  "error": "right_schema_map uses reserved target field 'label'",
   8  "cost_usd": 0.0,
   9  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
  10  "labels_csv": null,
  11  "n_labeled": 0,
  12  "n_positive": 0,
  13  "embeddings": null,
  14  "quota": {
  15   "invocations_used": 1,
  16   "invocations_left": 11,
  17   "max_invocations": 12,
  18   "quota_refunds_used": 0,
  19   "max_quota_refunds": 3,
  20   "teacher_spend_usd": 0.0,
  21   "max_teacher_usd": 15.0,
  22   "teacher_usd_left": 15.0
  23  }
  24 }
<<<END FILE work/label_lfm_discogs.log>>>
<<<FILE work/label_lfm_discogs_fixed.log (1 line)>>>
   1 labeling request bec35b1644c6 submitted; waiting for the harness…
<<<END FILE work/label_lfm_discogs_fixed.log>>>
<<<FILE work/label_mb_discogs.log (24 lines)>>>
   1 labeling request b6b467c51cd7 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: right_schema_map uses reserved target field 'label'
   4 {
   5  "id": "b6b467c51cd7",
   6  "ok": false,
   7  "error": "right_schema_map uses reserved target field 'label'",
   8  "cost_usd": 0.0,
   9  "note": "rejected before the quota counter: no invocation was consumed. Fix the field named in 'error' and refile \u2014 this check is quota-free.",
  10  "labels_csv": null,
  11  "n_labeled": 0,
  12  "n_positive": 0,
  13  "embeddings": null,
  14  "quota": {
  15   "invocations_used": 1,
  16   "invocations_left": 11,
  17   "max_invocations": 12,
  18   "quota_refunds_used": 0,
  19   "max_quota_refunds": 3,
  20   "teacher_spend_usd": 0.0,
  21   "max_teacher_usd": 15.0,
  22   "teacher_usd_left": 15.0
  23  }
  24 }
<<<END FILE work/label_mb_discogs.log>>>
<<<FILE work/label_mb_discogs_fixed.log (1 line)>>>
   1 labeling request ca8cbc4293dd submitted; waiting for the harness…
<<<END FILE work/label_mb_discogs_fixed.log>>>
<<<FILE work/label_mb_lfm.log (1 line)>>>
   1 labeling request a2d9c4720489 submitted; waiting for the harness…
<<<END FILE work/label_mb_lfm.log>>>
<<<FILE work/match_review_summary.json (18 lines)>>>
   1 {
   2   "accepted_edges": 8597,
   3   "threshold": 0.4999999999999999,
   4   "accepted_score_percentiles": [
   5     0.5010031014068931,
   6     0.6389499978941079,
   7     0.9803974104632377,
   8     0.9955406665727605,
   9     0.9984319920558623,
  10     0.9992083982490422,
  11     0.999757926076391,
  12     0.999838012366513
  13   ],
  14   "accepted_low_title_and_low_track": 0,
  15   "accepted_low_artist_and_no_independent_tracks": 39,
  16   "three_member_clusters": 1508,
  17   "three_member_clusters_with_subthreshold_pair": 31
  18 }
<<<END FILE work/match_review_summary.json>>>
<<<FILE work/normalization_stats.json (43 lines)>>>
   1 {
   2   "discogs": {
   3     "records": 22627,
   4     "zero_duration_missing": 9734,
   5     "partial_dates_completed_to_first_day": 14571,
   6     "duration_out_of_range": 1,
   7     "unmapped_genres": {
   8       "Non-Music": 116,
   9       "Non-Music|Hip Hop": 2,
  10       "Brass & Military|Jazz": 1,
  11       "Non-Music|Classical": 4,
  12       "Brass & Military|Electronic|Non-Music": 1,
  13       "Non-Music|Folk, World, & Country": 13,
  14       "Brass & Military": 14,
  15       "Children's": 22,
  16       "Children's|Non-Music": 8,
  17       "Brass & Military|Stage & Screen|Pop|Non-Music|Classical": 1,
  18       "Children's|Folk, World, & Country": 3,
  19       "Children's|Classical": 2,
  20       "Brass & Military|Folk, World, & Country": 3,
  21       "Children's|Non-Music|Folk, World, & Country": 1,
  22       "Brass & Military|Jazz|Classical": 1,
  23       "Brass & Military|Stage & Screen": 1,
  24       "Brass & Military|Funk / Soul|Classical": 1,
  25       "Brass & Military|Blues|Jazz|Funk / Soul": 1,
  26       "Brass & Military|Classical": 4,
  27       "Brass & Military|Non-Music": 1,
  28       "Brass & Military|Blues|Jazz": 1,
  29       "Brass & Military|Pop": 1
  30     }
  31   },
  32   "lastfm": {
  33     "records": 9865,
  34     "zero_duration_missing": 83,
  35     "unmapped_genres": {}
  36   },
  37   "musicbrainz": {
  38     "records": 4763,
  39     "partial_dates_completed_to_first_day": 314,
  40     "zero_duration_missing": 487,
  41     "unmapped_genres": {}
  42   }
  43 }
<<<END FILE work/normalization_stats.json>>>
<<<FILE work/rebuild_v2.log (36 lines)>>>
   1 Integration {"entities": 29954, "records": 37255, "accepted_edges": 8815, "pairwise_positive_decisions": 10630, "cluster_size_histogram": {"3": 1544, "2": 4213, "1": 24197}, "rejected_edges": {"same_source_alternative": 1704, "issue_conflict": 111}, "attribute_disagreement_clusters": {"id": 5757, "duration": 3100, "release-date": 797, "tracks": 4117, "name": 2353, "artist": 2027, "release-country": 88}, "fused_nonempty": {"id": 29954, "name": 29954, "artist": 29954, "release-date": 22005, "release-country": 23414, "label": 22627, "genre": 22425, "tracks": 25767, "duration": 16947}, "multi_source_records": {"discogs": 4258, "lastfm": 4375, "musicbrainz": 4425}}
   2 {
   3  "ok": true,
   4  "problems": [],
   5  "warnings": []
   6 }
   7 {
   8   "problems": [],
   9   "normalized_records": 37255,
  10   "membership_records": 37255,
  11   "fused_entities": 29954,
  12   "candidates": 2432970,
  13   "scored_pairs": 2432970,
  14   "precluster_positives": 10630,
  15   "accepted_edges": 8815,
  16   "invalid_values": {},
  17   "unsupported_fused_values": {},
  18   "cluster_sizes": {
  19     "3": 1544,
  20     "2": 4213,
  21     "1": 24197
  22   },
  23   "fused_attribute_nonempty_rates": {
  24     "id": 1.0,
  25     "name": 1.0,
  26     "artist": 1.0,
  27     "release-date": 0.7346264271883555,
  28     "release-country": 0.7816652200040062,
  29     "label": 0.7553916004540295,
  30     "genre": 0.7486479268211257,
  31     "tracks": 0.8602190024704547,
  32     "duration": 0.5657675101822794
  33   },
  34   "provenance_values": 223047,
  35   "sample_multisource_clusters_checked": 24
  36 }
<<<END FILE work/rebuild_v2.log>>>
<<<FILE work/rebuild_v3.log (36 lines)>>>
   1 Integration {"entities": 30147, "records": 37255, "accepted_edges": 8579, "pairwise_positive_decisions": 9985, "cluster_size_histogram": {"3": 1505, "2": 4098, "1": 24544}, "rejected_edges": {"same_source_alternative": 1306, "issue_conflict": 100}, "attribute_disagreement_clusters": {"id": 5603, "duration": 3056, "release-date": 795, "tracks": 4064, "name": 2185, "artist": 1956, "release-country": 87}, "fused_nonempty": {"id": 30147, "name": 30147, "artist": 30147, "release-date": 22009, "release-country": 23419, "label": 22627, "genre": 22425, "tracks": 25852, "duration": 17014}, "multi_source_records": {"discogs": 4126, "lastfm": 4192, "musicbrainz": 4393}}
   2 {
   3  "ok": true,
   4  "problems": [],
   5  "warnings": []
   6 }
   7 {
   8   "problems": [],
   9   "normalized_records": 37255,
  10   "membership_records": 37255,
  11   "fused_entities": 30147,
  12   "candidates": 2432970,
  13   "scored_pairs": 2432970,
  14   "precluster_positives": 9985,
  15   "accepted_edges": 8579,
  16   "invalid_values": {},
  17   "unsupported_fused_values": {},
  18   "cluster_sizes": {
  19     "3": 1505,
  20     "2": 4098,
  21     "1": 24544
  22   },
  23   "fused_attribute_nonempty_rates": {
  24     "id": 1.0,
  25     "name": 1.0,
  26     "artist": 1.0,
  27     "release-date": 0.7300560586459681,
  28     "release-country": 0.7768268816134275,
  29     "label": 0.7505556108402163,
  30     "genre": 0.7438551099611902,
  31     "tracks": 0.8575314293296182,
  32     "duration": 0.5643679304740107
  33   },
  34   "provenance_values": 223787,
  35   "sample_multisource_clusters_checked": 24
  36 }
<<<END FILE work/rebuild_v3.log>>>
<<<FILE work/rebuild_v4.log (36 lines)>>>
   1 Integration {"entities": 30135, "records": 37255, "accepted_edges": 8597, "pairwise_positive_decisions": 9947, "cluster_size_histogram": {"3": 1508, "2": 4104, "1": 24523}, "rejected_edges": {"same_source_alternative": 1245, "issue_conflict": 105}, "attribute_disagreement_clusters": {"id": 5612, "duration": 3064, "release-date": 801, "tracks": 4063, "name": 2199, "artist": 1954, "release-country": 86}, "fused_nonempty": {"id": 30135, "name": 30135, "artist": 30135, "release-date": 22007, "release-country": 23417, "label": 22627, "genre": 22425, "tracks": 25850, "duration": 17002}, "multi_source_records": {"discogs": 4122, "lastfm": 4203, "musicbrainz": 4407}}
   2 {
   3  "ok": true,
   4  "problems": [],
   5  "warnings": []
   6 }
   7 {
   8   "problems": [],
   9   "normalized_records": 37255,
  10   "membership_records": 37255,
  11   "fused_entities": 30135,
  12   "candidates": 2432970,
  13   "scored_pairs": 2432970,
  14   "precluster_positives": 9947,
  15   "accepted_edges": 8597,
  16   "invalid_values": {},
  17   "unsupported_fused_values": {},
  18   "cluster_sizes": {
  19     "3": 1508,
  20     "2": 4104,
  21     "1": 24523
  22   },
  23   "fused_attribute_nonempty_rates": {
  24     "id": 1.0,
  25     "name": 1.0,
  26     "artist": 1.0,
  27     "release-date": 0.7302804048448648,
  28     "release-country": 0.7770698523311764,
  29     "label": 0.7508544881367181,
  30     "genre": 0.7441513190642111,
  31     "tracks": 0.857806537249046,
  32     "duration": 0.5641944582711134
  33   },
  34   "provenance_values": 223733,
  35   "sample_multisource_clusters_checked": 24
  36 }
<<<END FILE work/rebuild_v4.log>>>
<<<FILE work/revised_audit.log (30 lines)>>>
   1 {
   2   "problems": [],
   3   "normalized_records": 37255,
   4   "membership_records": 37255,
   5   "fused_entities": 31108,
   6   "candidates": 2433436,
   7   "scored_pairs": 2433436,
   8   "precluster_positives": 8551,
   9   "accepted_edges": 7267,
  10   "invalid_values": {},
  11   "unsupported_fused_values": {},
  12   "cluster_sizes": {
  13     "3": 1213,
  14     "2": 3721,
  15     "1": 26174
  16   },
  17   "fused_attribute_nonempty_rates": {
  18     "id": 1.0,
  19     "name": 1.0,
  20     "artist": 1.0,
  21     "release-date": 0.7156037032274656,
  22     "release-country": 0.7601903047447602,
  23     "label": 0.7273691654879774,
  24     "genre": 0.7208756589944709,
  25     "tracks": 0.8592002057348592,
  26     "duration": 0.5696605374823197
  27   },
  28   "provenance_values": 228734,
  29   "sample_multisource_clusters_checked": 24
  30 }
<<<END FILE work/revised_audit.log>>>
<<<FILE work/revisions/v2/integration_stats.json (40 lines)>>>
   1 {
   2   "entities": 29954,
   3   "records": 37255,
   4   "accepted_edges": 8815,
   5   "pairwise_positive_decisions": 10630,
   6   "cluster_size_histogram": {
   7     "3": 1544,
   8     "2": 4213,
   9     "1": 24197
  10   },
  11   "rejected_edges": {
  12     "same_source_alternative": 1704,
  13     "issue_conflict": 111
  14   },
  15   "attribute_disagreement_clusters": {
  16     "id": 5757,
  17     "duration": 3100,
  18     "release-date": 797,
  19     "tracks": 4117,
  20     "name": 2353,
  21     "artist": 2027,
  22     "release-country": 88
  23   },
  24   "fused_nonempty": {
  25     "id": 29954,
  26     "name": 29954,
  27     "artist": 29954,
  28     "release-date": 22005,
  29     "release-country": 23414,
  30     "label": 22627,
  31     "genre": 22425,
  32     "tracks": 25767,
  33     "duration": 16947
  34   },
  35   "multi_source_records": {
  36     "discogs": 4258,
  37     "lastfm": 4375,
  38     "musicbrainz": 4425
  39   }
  40 }
<<<END FILE work/revisions/v2/integration_stats.json>>>
<<<FILE work/revisions/v2/match_review_summary.json (18 lines)>>>
   1 {
   2   "accepted_edges": 8815,
   3   "threshold": 0.4999999999999999,
   4   "accepted_score_percentiles": [
   5     0.5006470362786322,
   6     0.597146892780044,
   7     0.9801237045850584,
   8     0.9961786607865206,
   9     0.99856777746482,
  10     0.9991145173688534,
  11     0.9995248662053254,
  12     0.9996124123864637
  13   ],
  14   "accepted_low_title_and_low_track": 3,
  15   "accepted_low_artist_and_no_independent_tracks": 50,
  16   "three_member_clusters": 1544,
  17   "three_member_clusters_with_subthreshold_pair": 30
  18 }
<<<END FILE work/revisions/v2/match_review_summary.json>>>
<<<FILE work/revisions/v3/integration_stats.json (40 lines)>>>
   1 {
   2   "entities": 30147,
   3   "records": 37255,
   4   "accepted_edges": 8579,
   5   "pairwise_positive_decisions": 9985,
   6   "cluster_size_histogram": {
   7     "3": 1505,
   8     "2": 4098,
   9     "1": 24544
  10   },
  11   "rejected_edges": {
  12     "same_source_alternative": 1306,
  13     "issue_conflict": 100
  14   },
  15   "attribute_disagreement_clusters": {
  16     "id": 5603,
  17     "duration": 3056,
  18     "release-date": 795,
  19     "tracks": 4064,
  20     "name": 2185,
  21     "artist": 1956,
  22     "release-country": 87
  23   },
  24   "fused_nonempty": {
  25     "id": 30147,
  26     "name": 30147,
  27     "artist": 30147,
  28     "release-date": 22009,
  29     "release-country": 23419,
  30     "label": 22627,
  31     "genre": 22425,
  32     "tracks": 25852,
  33     "duration": 17014
  34   },
  35   "multi_source_records": {
  36     "discogs": 4126,
  37     "lastfm": 4192,
  38     "musicbrainz": 4393
  39   }
  40 }
<<<END FILE work/revisions/v3/integration_stats.json>>>
<<<FILE work/revisions/v3/match_review_summary.json (18 lines)>>>
   1 {
   2   "accepted_edges": 8579,
   3   "threshold": 0.4999999999999999,
   4   "accepted_score_percentiles": [
   5     0.5023021801879183,
   6     0.6522043329037344,
   7     0.9827348577966469,
   8     0.9964556220161352,
   9     0.9988041387617705,
  10     0.9993165678940337,
  11     0.9997199826215406,
  12     0.999813547530064
  13   ],
  14   "accepted_low_title_and_low_track": 0,
  15   "accepted_low_artist_and_no_independent_tracks": 41,
  16   "three_member_clusters": 1505,
  17   "three_member_clusters_with_subthreshold_pair": 34
  18 }
<<<END FILE work/revisions/v3/match_review_summary.json>>>
<<<FILE work/targeted_feature_cache_check.json (6 lines)>>>
   1 {
   2   "ok": true,
   3   "reviewed_pairs_checked": 8,
   4   "feature_count": 75,
   5   "maximum_absolute_difference": 0.0
   6 }
<<<END FILE work/targeted_feature_cache_check.json>>>
<<<FILE work/taxonomy_coverage.csv (4 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 discogs,genre,22627,22425,202,0.9910726123657577
   3 lastfm,genre,0,0,0,0.0
   4 musicbrainz,genre,0,0,0,0.0
<<<END FILE work/taxonomy_coverage.csv>>>
<<<FILE work/taxonomy_plan.json (32 lines)>>>
   1 {
   2   "taxonomy": "task/input/schemamatching/Music_Genres_Taxonomy.csv",
   3   "canonical_column": "Genre Name",
   4   "exhaustive": true,
   5   "aliases": {
   6     "Electronic": "Electronic / Dance",
   7     "Hip Hop": "Hip Hop / Rap",
   8     "Funk / Soul": "R&B / Soul",
   9     "Reggae": "Reggae / Dub",
  10     "Stage & Screen": "Soundtrack / Score",
  11     "Folk, World, & Country": "Folk",
  12     "Latin": "World Music"
  13   },
  14   "primary_genre": "first source-listed genre",
  15   "unmapped_policy": "empty; no unsupported mapping of Non-Music",
  16   "tracks_serialization": "JSON string array",
  17   "countries": {
  18     "UK": "United Kingdom of Great Britain and Northern Ireland",
  19     "US": "United States of America",
  20     "USA": "United States of America",
  21     "Russia": "Russian Federation",
  22     "South Korea": "Korea, Republic of",
  23     "North Korea": "Korea, Democratic People's Republic of",
  24     "Bolivia": "Bolivia, Plurinational State of",
  25     "Venezuela": "Venezuela, Bolivarian Republic of",
  26     "Bosnia & Herzegovina": "Bosnia and Herzegovina",
  27     "Trinidad & Tobago": "Trinidad and Tobago",
  28     "Reunion": "Réunion"
  29   },
  30   "dates": "ISO date; partial source dates completed to first day, precision retained internally",
  31   "duration": "integer seconds; zero and out-of-range values missing"
  32 }
<<<END FILE work/taxonomy_plan.json>>>
<<<FILE work/teacher_seed_snapshot_info.json (20 lines)>>>
   1 {
   2   "a2d9c4720489": {
   3     "seed_judgments_snapshotted": 86,
   4     "positive": 10,
   5     "request_still_pending": true,
   6     "index_join": "prefiltered_left.csv row index; requested right CSV row index"
   7   },
   8   "ca8cbc4293dd": {
   9     "seed_judgments_snapshotted": 120,
  10     "positive": 20,
  11     "request_still_pending": true,
  12     "index_join": "prefiltered_left.csv row index; requested right CSV row index"
  13   },
  14   "bec35b1644c6": {
  15     "seed_judgments_snapshotted": 28,
  16     "positive": 0,
  17     "request_still_pending": true,
  18     "index_join": "prefiltered_left.csv row index; requested right CSV row index"
  19   }
  20 }
<<<END FILE work/teacher_seed_snapshot_info.json>>>
<<<FILE work/teacher_snapshot_v2.log (20 lines)>>>
   1 {
   2   "a2d9c4720489": {
   3     "seed_judgments_snapshotted": 86,
   4     "positive": 10,
   5     "request_still_pending": true,
   6     "index_join": "prefiltered_left.csv row index; requested right CSV row index"
   7   },
   8   "ca8cbc4293dd": {
   9     "seed_judgments_snapshotted": 120,
  10     "positive": 20,
  11     "request_still_pending": true,
  12     "index_join": "prefiltered_left.csv row index; requested right CSV row index"
  13   },
  14   "bec35b1644c6": {
  15     "seed_judgments_snapshotted": 28,
  16     "positive": 0,
  17     "request_still_pending": true,
  18     "index_join": "prefiltered_left.csv row index; requested right CSV row index"
  19   }
  20 }
<<<END FILE work/teacher_snapshot_v2.log>>>
<<<FILE work/trained_audit_v1.log (30 lines)>>>
   1 {
   2   "problems": [],
   3   "normalized_records": 37255,
   4   "membership_records": 37255,
   5   "fused_entities": 28187,
   6   "candidates": 2432970,
   7   "scored_pairs": 2432970,
   8   "precluster_positives": 43265,
   9   "accepted_edges": 10845,
  10   "invalid_values": {},
  11   "unsupported_fused_values": {},
  12   "cluster_sizes": {
  13     "3": 1863,
  14     "2": 5342,
  15     "1": 20982
  16   },
  17   "fused_attribute_nonempty_rates": {
  18     "id": 1.0,
  19     "name": 1.0,
  20     "artist": 1.0,
  21     "release-date": 0.7792599425266967,
  22     "release-country": 0.829318480150424,
  23     "label": 0.8027459467130237,
  24     "genre": 0.7955795224748998,
  25     "tracks": 0.903217795437613,
  26     "duration": 0.5941391421577323
  27   },
  28   "provenance_values": 217160,
  29   "sample_multisource_clusters_checked": 24
  30 }
<<<END FILE work/trained_audit_v1.log>>>
<<<FILE work/trained_rebuild_v1.log (36 lines)>>>
   1 Integration {"entities": 28187, "records": 37255, "accepted_edges": 10845, "pairwise_positive_decisions": 43265, "cluster_size_histogram": {"3": 1863, "2": 5342, "1": 20982}, "rejected_edges": {"same_source_alternative": 31825, "issue_conflict": 595}, "attribute_disagreement_clusters": {"id": 7205, "duration": 3270, "release-date": 814, "tracks": 4364, "name": 3893, "artist": 3086, "release-country": 89}, "fused_nonempty": {"id": 28187, "name": 28187, "artist": 28187, "release-date": 21965, "release-country": 23376, "label": 22627, "genre": 22425, "tracks": 25459, "duration": 16747}, "multi_source_records": {"discogs": 5689, "lastfm": 6055, "musicbrainz": 4529}}
   2 {
   3  "ok": true,
   4  "problems": [],
   5  "warnings": []
   6 }
   7 {
   8   "problems": [],
   9   "normalized_records": 37255,
  10   "membership_records": 37255,
  11   "fused_entities": 28187,
  12   "candidates": 2432970,
  13   "scored_pairs": 2432970,
  14   "precluster_positives": 43265,
  15   "accepted_edges": 10845,
  16   "invalid_values": {},
  17   "unsupported_fused_values": {},
  18   "cluster_sizes": {
  19     "3": 1863,
  20     "2": 5342,
  21     "1": 20982
  22   },
  23   "fused_attribute_nonempty_rates": {
  24     "id": 1.0,
  25     "name": 1.0,
  26     "artist": 1.0,
  27     "release-date": 0.7792599425266967,
  28     "release-country": 0.829318480150424,
  29     "label": 0.8027459467130237,
  30     "genre": 0.7955795224748998,
  31     "tracks": 0.903217795437613,
  32     "duration": 0.5941391421577323
  33   },
  34   "provenance_values": 217160,
  35   "sample_multisource_clusters_checked": 24
  36 }
<<<END FILE work/trained_rebuild_v1.log>>>
<<<FILE work/variant_extension.log (1 line)>>>
   1 Extended and verified (2432970, 73)
<<<END FILE work/variant_extension.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 68,636,468 bytes; the same bytes as work/rebuild_verification/original_submission/blocking/candidates.csv (shown once)
submission/correspondences.csv: 332,095 bytes; the same bytes as work/rebuild_verification/original_submission/correspondences.csv (shown once)
submission/fused.csv: 9,732,866 bytes; the same bytes as work/rebuild_verification/original_submission/fused.csv (shown once)
submission/fusion/provenance.csv: 10,334,929 bytes; the same bytes as work/rebuild_verification/original_submission/fusion/provenance.csv (shown once)
submission/matching/scored_pairs.csv: 100,265,093 bytes; the same bytes as work/rebuild_verification/original_submission/matching/scored_pairs.csv (shown once)
submission/membership.csv: 1,677,394 bytes; the same bytes as work/rebuild_verification/original_submission/membership.csv (shown once)
submission/normalization/discogs.csv: 8,156,701 bytes; the same bytes as work/rebuild_verification/original_submission/normalization/discogs.csv (shown once)
submission/normalization/lastfm.csv: 1,692,665 bytes; the same bytes as work/rebuild_verification/original_submission/normalization/lastfm.csv (shown once)
submission/normalization/musicbrainz.csv: 1,611,385 bytes; the same bytes as work/rebuild_verification/original_submission/normalization/musicbrainz.csv (shown once)
submission/report.md: 14,832 bytes; the same bytes as work/rebuild_verification/original_submission/report.md (shown once)
work/adl/runs/lastfm_discogs-bec35b1644c6/faiss_candidates.csv: 6,160,907 bytes; CSV, 102,330 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lastfm_discogs-bec35b1644c6/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lastfm_discogs-bec35b1644c6/prefiltered_left.csv: 730,366 bytes; CSV, 3,411 data rows; header: item_code,album_title,band,album_length,tracks_track-name
work/adl/runs/lastfm_discogs-bec35b1644c6/prefiltered_left.npy: 3,492,992 bytes; binary (.npy), not opened
work/adl/runs/lastfm_discogs-bec35b1644c6/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lastfm_discogs-bec35b1644c6/seed_labels.csv: 7,364 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lastfm_discogs-bec35b1644c6/seed_labels_internal.csv: 4,640 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lastfm_discogs-bec35b1644c6/entity_definition.txt (shown once)
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/faiss_candidates.csv: 6,297,816 bytes; CSV, 104,010 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/prefiltered_left.csv: 1,078,839 bytes; CSV, 3,467 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/prefiltered_left.npy: 3,550,336 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/right_schema_map.json: 203 bytes; the same bytes as work/adl/runs/lastfm_discogs-bec35b1644c6/right_schema_map.json (shown once)
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/seed_labels.csv: 7,367 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/seed_labels_internal.csv: 4,622 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lastfm_discogs-bec35b1644c6/entity_definition.txt (shown once)
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/faiss_candidates.csv: 5,785,448 bytes; CSV, 98,490 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/left_schema_map.json: 171 bytes; the same bytes as work/adl/runs/musicbrainz_discogs-ca8cbc4293dd/left_schema_map.json (shown once)
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/prefiltered_left.csv: 1,024,154 bytes; CSV, 3,283 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/prefiltered_left.npy: 3,361,920 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/right_schema_map.json: 120 bytes; the same bytes as work/adl/runs/lastfm_discogs-bec35b1644c6/left_schema_map.json (shown once)
work/adl/runs/musicbrainz_lastfm-a2d9c4720489/seed_labels_internal.csv: 6,230 bytes; CSV, 136 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/candidate_indices.npy: 19,463,888 bytes; binary (.npy), not opened
work/canonical_prepare.log: 2,892 bytes; text, 51 lines
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/lastfm_for_discogs.npy: 1,006,720 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/emb/musicbrainz_for_discogs.npy: 882,816 bytes; binary (.npy), not opened
work/emb/musicbrainz_for_lastfm.npy: 868,480 bytes; binary (.npy), not opened
work/embed_discogs.log: 2,078 bytes; text, 90 lines
work/features.npz: 729,900,204 bytes; binary (.npz), not opened
work/final_prepare.log: 2,892 bytes; text, 51 lines
work/final_prepare_check.log: 50 bytes; the same bytes as work/canonical_prepare_check.log (shown once)
work/final_revision_manifest.json: 2,608 bytes; JSON object of 19 keys, the first key "work/pipeline.py", values object
work/initial_self_check.log: 50 bytes; the same bytes as work/canonical_prepare_check.log (shown once)
work/label_inputs/lastfm_for_discogs.csv: 167,961 bytes; CSV, 983 data rows; header: item_code,album_title,band,album_length,tracks_track-name
work/label_inputs/musicbrainz_for_discogs.csv: 259,466 bytes; CSV, 862 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/label_inputs/musicbrainz_for_lastfm.csv: 254,969 bytes; CSV, 848 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6,Attribute_9
work/labeled_features.npz: 25,527 bytes; binary (.npz), not opened
work/labels_train.csv: 8,443 bytes; CSV, 281 data rows; header: id1,id2,label
work/labels_val.csv: 2,310 bytes; CSV, 77 data rows; header: id1,id2,label
work/labels_weak_train.csv: 538,346 bytes; CSV, 9,930 data rows; header: id1,id2,label,category
work/manual_labels.csv: 16,615 bytes; CSV, 124 data rows; header: id1,id2,label,rationale
work/manual_review_samples.json: 59,873 bytes; JSON list of 84 items, the first an object
work/match_review.json: 258,692 bytes; JSON object of 6 keys, the first key "lowest_title_token_sort", values list
work/match_review_v2.log: 17,603 bytes; text, 74 lines
work/match_review_v3.log: 17,311 bytes; text, 74 lines
work/match_review_v4.log: 17,197 bytes; text, 74 lines
work/matcher.cbm: 574,744 bytes; not UTF-8 text, not shown
work/model_info.json: 5,313 bytes; JSON object of 25 keys, the first key "method", values list / number / object / string
work/prepare_v2.log: 2,892 bytes; text, 51 lines
work/rebuild_verification/original_submission/blocking/candidates.csv: 68,636,468 bytes; CSV, 2,432,970 data rows; header: id1,id2
work/rebuild_verification/original_submission/correspondences.csv: 332,095 bytes; CSV, 8,597 data rows; header: id1,id2,score
work/rebuild_verification/original_submission/fused.csv: 9,732,866 bytes; CSV, 30,135 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_verification/original_submission/fusion/provenance.csv: 10,334,929 bytes; CSV, 223,733 data rows; header: _id,attribute,record_ids
work/rebuild_verification/original_submission/matching/scored_pairs.csv: 100,265,093 bytes; CSV, 2,432,970 data rows; header: id1,id2,score,decision
work/rebuild_verification/original_submission/membership.csv: 1,677,394 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
work/rebuild_verification/original_submission/normalization/discogs.csv: 8,156,701 bytes; CSV, 22,627 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_verification/original_submission/normalization/lastfm.csv: 1,692,665 bytes; CSV, 9,865 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_verification/original_submission/normalization/musicbrainz.csv: 1,611,385 bytes; CSV, 4,763 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/rebuild_verification/original_submission/sm_mapping.csv: 1,008 bytes; the same bytes as submission/sm_mapping.csv (shown once)
work/rebuild_verification/rebuild.log: 1,454 bytes; the same bytes as work/rebuild_v4.log (shown once)
work/rebuild_verification/result.json: 2,445 bytes; JSON object of 8 keys, the first key "identical", values boolean / list / number / object / string
work/revised_pipeline.log: 2,892 bytes; text, 51 lines
work/revised_self_check.log: 50 bytes; the same bytes as work/canonical_prepare_check.log (shown once)
work/revisions/v2/matcher.cbm: 502,184 bytes; not UTF-8 text, not shown
work/revisions/v2/model_info.json: 4,924 bytes; JSON object of 25 keys, the first key "method", values list / number / object / string
work/revisions/v2/validation_predictions.csv: 3,284 bytes; CSV, 76 data rows; header: id1,id2,label,score,decision
work/revisions/v3/matcher.cbm: 324,184 bytes; not UTF-8 text, not shown
work/revisions/v3/model_info.json: 5,185 bytes; JSON object of 25 keys, the first key "method", values list / number / object / string
work/revisions/v3/validation_predictions.csv: 3,326 bytes; CSV, 77 data rows; header: id1,id2,label,score,decision
work/sample_cluster_audit.json: 83,010 bytes; JSON list of 24 items, the first an object
work/schema_mapping_inventory.csv: 3,780 bytes; CSV, 21 data rows; header: source_dataset,source_column,target_column,transformation,reason
work/scores.npy: 19,463,888 bytes; binary (.npy), not opened
work/teacher_seed_snapshot.csv: 10,078 bytes; CSV, 234 data rows; header: id1,id2,label,request_id
work/threshold_sweep.json: 4,933 bytes; JSON list of 35 items, the first an object
work/training_v1.log: 4,638 bytes; text, 141 lines
work/training_v2.log: 5,603 bytes; text, 151 lines
work/training_v3.log: 5,775 bytes; text, 155 lines
work/training_v4.log: 6,083 bytes; text, 159 lines
work/validation_predictions.csv: 3,326 bytes; CSV, 77 data rows; header: id1,id2,label,score,decision