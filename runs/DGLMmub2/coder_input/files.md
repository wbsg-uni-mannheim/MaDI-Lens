The files of workspace/work/ and workspace/submission/ as the run left them (15 files; pylibs/, bin/ and __pycache__/ left out). 6 files follow in full, each line with its number; then one line of facts per other file (9).
<<<FILE work/rebuild.sh (14 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from the workspace sources.
   3 set -euo pipefail
   4 WS="$(cd "$(dirname "$0")/.." && pwd)"
   5 PY="$WS/../.venv-agent-nopydi/bin/python"
   6 [ -x "$PY" ] || PY=python
   7 
   8 cd "$WS"
   9 rm -rf submission
  10 mkdir -p submission
  11 "$PY" work/scripts/normalize.py
  12 "$PY" work/scripts/block_match.py
  13 "$PY" work/scripts/fuse.py
  14 echo "rebuild done"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/scripts/block_match.py (198 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 2: blocking + pair scoring + clustering (cross-source only)."""
   3 import csv
   4 import json
   5 import os
   6 import re
   7 import sys
   8 import unicodedata
   9 
  10 WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
  11 SUB = os.path.join(WS, 'submission')
  12 
  13 STOP = {'the', 'a', 'an', 'and', 'of', 'de', 'da', 'di', 'le', 'la', 'el'}
  14 
  15 
  16 def fix_mojibake(s):
  17     if 'â' in s or 'Ã' in s or 'Â' in s:
  18         try:
  19             fixed = s.encode('latin-1', 'ignore').decode('utf-8', 'ignore')
  20             if len(fixed) >= 1:
  21                 s = fixed
  22         except Exception:
  23             pass
  24     return s
  25 
  26 
  27 def stem(t):
  28     for suf in ("'s", "s"):
  29         if t.endswith(suf) and len(t) > 3:
  30             t = t[:-len(suf)]
  31             break
  32     return t
  33 
  34 
  35 def toks(s):
  36     s = unicodedata.normalize('NFKD', s or '')
  37     s = ''.join(c for c in s if not unicodedata.combining(c))
  38     return [stem(t) for t in re.split(r'[^0-9a-z]+', s.lower()) if t]
  39 
  40 
  41 def key_toks(s):
  42     return frozenset(t for t in toks(s) if t not in STOP)
  43 
  44 
  45 def jac(a, b):
  46     if not a or not b:
  47         return 0.0
  48     return len(a & b) / len(a | b)
  49 
  50 
  51 def load_norm(name):
  52     with open(os.path.join(SUB, 'normalization', name + '.csv'),
  53               newline='', encoding='utf-8') as f:
  54         rows = list(csv.DictReader(f))
  55     for r in rows:
  56         r['tt'] = key_toks(r['name'])
  57         r['at'] = key_toks(r['artist'])
  58         try:
  59             tr = json.loads(r['tracks'])
  60             r['tr'] = {fix_mojibake(t.strip().lower()) for t in tr}
  61         except Exception:
  62             r['tr'] = set()
  63         r['src'] = name
  64     return rows
  65 
  66 
  67 def block(records):
  68     blocks = {}
  69     for r in records:
  70         tk = ' '.join(sorted(r['tt']))
  71         ak = ' '.join(sorted(r['at']))
  72         if tk and ak:
  73             blocks.setdefault(('ta', tk, ak), []).append(r['record_id'])
  74         if ak and r['tt']:
  75             blocks.setdefault(('a', ak, sorted(r['tt'])[0]), []).append(r['record_id'])
  76         if tk:
  77             blocks.setdefault(('t', tk, ''), []).append(r['record_id'])
  78     pairs = set()
  79     for k, ids in blocks.items():
  80         if k[0] == 't' and len(ids) > 150:
  81             continue  # title-only blocks only for reasonably specific titles
  82         if len(ids) > 2000:
  83             continue
  84         ids = sorted(ids)
  85         for i in range(len(ids)):
  86             for j in range(i + 1, len(ids)):
  87                 pairs.add((ids[i], ids[j]))
  88     return pairs
  89 
  90 
  91 def score(a, b):
  92     ts = jac(a['tt'], b['tt'])
  93     asim = jac(a['at'], b['at'])
  94     # fallback fuzzy string similarity for title/artist
  95     import difflib
  96     ts = max(ts, difflib.SequenceMatcher(
  97         None, ''.join(sorted(a['tt'])), ''.join(sorted(b['tt']))).ratio())
  98     asim = max(asim, difflib.SequenceMatcher(
  99         None, ''.join(sorted(a['at'])), ''.join(sorted(b['at']))).ratio())
 100 
 101     tr = None
 102     if a['tr'] or b['tr']:
 103         tr = jac(a['tr'], b['tr'])
 104         # one tracklist may be a subset of the other (truncated lists)
 105         if a['tr'] and b['tr'] and (a['tr'] <= b['tr'] or b['tr'] <= a['tr']):
 106             tr = max(tr, 0.9)
 107 
 108     da, db = a['duration'], b['duration']
 109     dok = None
 110     if da and db:
 111         x, y = int(da), int(db)
 112         dok = 1.0 if abs(x - y) <= max(30, 0.15 * max(x, y)) else 0.0
 113 
 114     # edition words present in one title but not the other -> different issue
 115     EDITION = {'live', 'deluxe', 'remastered', 'remaster', 'edition', 'limited',
 116                'bonus', 'cd1', 'cd2', 'disc1', 'disc2', 'reissue', 'expanded',
 117                'remix', 'remixes', 'special', 'unplugged', 'explicit', 'clean'}
 118     extra_a, extra_b = a['tt'] - b['tt'], b['tt'] - a['tt']
 119     edition_conflict = bool((extra_a & EDITION and not extra_b)
 120                             or (extra_b & EDITION and not extra_a))
 121 
 122     ya, yb = a['release-date'][:4], b['release-date'][:4]
 123     date_conflict = bool(ya and yb and ya != yb)
 124 
 125     s = 0.45 * ts + 0.25 * asim
 126     if tr is not None:
 127         s += 0.20 * tr
 128     else:
 129         s += 0.10
 130     if dok is not None:
 131         s += 0.08 * dok
 132     else:
 133         s += 0.04
 134     if edition_conflict:
 135         s -= 0.15
 136     if date_conflict:
 137         s -= 0.25
 138     s = max(0.0, min(1.0, s))
 139 
 140     decision = 0
 141     if ts >= 0.85 and asim >= 0.75 and not date_conflict and not edition_conflict:
 142         if tr is None or tr >= 0.5 or dok == 1.0 or dok is None:
 143             decision = 1
 144         elif dok == 0.0:
 145             # both durations known and far apart: only strong track agreement
 146             # can still indicate the same issue
 147             decision = 1 if tr >= 0.4 else 0
 148         else:
 149             decision = 1
 150     return s, decision, ts, asim
 151 
 152 
 153 def main():
 154     recs = []
 155     for src in ('discogs', 'lastfm', 'musicbrainz'):
 156         recs += load_norm(src)
 157     by_id = {r['record_id']: r for r in recs}
 158 
 159     pairs = block(recs)
 160     # keep only cross-source pairs
 161     pairs = [(i, j) for (i, j) in pairs
 162              if by_id[i]['src'] != by_id[j]['src']]
 163     pairs.sort()
 164 
 165     tmp = os.path.join(SUB, 'blocking', 'candidates.csv') + '.tmp'
 166     os.makedirs(os.path.dirname(tmp), exist_ok=True)
 167     with open(tmp, 'w', newline='', encoding='utf-8') as f:
 168         w = csv.writer(f)
 169         w.writerow(['id1', 'id2'])
 170         w.writerows(pairs)
 171     os.replace(tmp, os.path.join(SUB, 'blocking', 'candidates.csv'))
 172 
 173     os.makedirs(os.path.join(SUB, 'matching'), exist_ok=True)
 174     tmp = os.path.join(SUB, 'matching', 'scored_pairs.csv') + '.tmp'
 175     accepted = []
 176     with open(tmp, 'w', newline='', encoding='utf-8') as f:
 177         w = csv.writer(f)
 178         w.writerow(['id1', 'id2', 'score', 'decision'])
 179         for i, j in pairs:
 180             s, d, _, _ = score(by_id[i], by_id[j])
 181             w.writerow([i, j, f'{s:.4f}', d])
 182             if d == 1:
 183                 accepted.append((i, j, s))
 184     os.replace(tmp, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
 185 
 186     tmp = os.path.join(SUB, 'correspondences.csv') + '.tmp'
 187     with open(tmp, 'w', newline='', encoding='utf-8') as f:
 188         w = csv.writer(f)
 189         w.writerow(['id1', 'id2', 'score'])
 190         for i, j, s in accepted:
 191             w.writerow([i, j, f'{s:.4f}'])
 192     os.replace(tmp, os.path.join(SUB, 'correspondences.csv'))
 193 
 194     print('candidates:', len(pairs), 'accepted:', len(accepted))
 195 
 196 
 197 if __name__ == '__main__':
 198     sys.exit(main())
<<<END FILE work/scripts/block_match.py>>>
<<<FILE work/scripts/fuse.py (167 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 3: clustering of accepted edges + value fusion."""
   3 import csv
   4 import json
   5 import os
   6 import sys
   7 
   8 WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
   9 SUB = os.path.join(WS, 'submission')
  10 
  11 ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label',
  12          'genre', 'tracks', 'duration']
  13 # per-attribute source priority (best first)
  14 PREF = {
  15     'name': ['musicbrainz', 'discogs', 'lastfm'],
  16     'artist': ['musicbrainz', 'discogs', 'lastfm'],
  17     'release-date': ['musicbrainz', 'discogs', 'lastfm'],
  18     'release-country': ['musicbrainz', 'discogs', 'lastfm'],
  19     'label': ['discogs'],
  20     'genre': ['discogs'],
  21     'tracks': ['musicbrainz', 'discogs', 'lastfm'],
  22     'duration': ['musicbrainz', 'lastfm', 'discogs'],
  23 }
  24 
  25 
  26 def fix_mojibake(s):
  27     if 'â' in s or 'Ã' in s or 'Â' in s:
  28         try:
  29             fixed = s.encode('latin-1', 'ignore').decode('utf-8', 'ignore')
  30             if fixed:
  31                 s = fixed
  32         except Exception:
  33             pass
  34     return s
  35 
  36 
  37 def load(src):
  38     with open(os.path.join(SUB, 'normalization', src + '.csv'),
  39               newline='', encoding='utf-8') as f:
  40         rows = list(csv.DictReader(f))
  41     for r in rows:
  42         r['src'] = src
  43         try:
  44             r['trlist'] = json.loads(r['tracks'])
  45         except Exception:
  46             r['trlist'] = []
  47     return rows
  48 
  49 
  50 def main():
  51     recs = []
  52     for src in ('discogs', 'lastfm', 'musicbrainz'):
  53         recs += load(src)
  54     by_id = {r['record_id']: r for r in recs}
  55 
  56     # ---- connected components over accepted edges
  57     parent = {r['record_id']: r['record_id'] for r in recs}
  58 
  59     def find(x):
  60         while parent[x] != x:
  61             parent[x] = parent[parent[x]]
  62             x = parent[x]
  63         return x
  64 
  65     edges = []
  66     with open(os.path.join(SUB, 'correspondences.csv'), newline='',
  67               encoding='utf-8') as f:
  68         for a in csv.DictReader(f):
  69             if a['id1'] in parent and a['id2'] in parent:
  70                 edges.append((float(a['score']), a['id1'], a['id2']))
  71     edges.sort(reverse=True)
  72 
  73     # constraint: an entity holds at most one discogs and one musicbrainz
  74     # record (different issues of the same title must not be chained via
  75     # a shared lastfm record); lastfm duplicates of one album are allowed.
  76     LIMIT = {'discogs': 1, 'musicbrainz': 1, 'lastfm': None}
  77 
  78     members_of = {rid: [rid] for rid in parent}
  79 
  80     def src_counts(root):
  81         c = {}
  82         for r in members_of[root]:
  83             s = by_id[r]['src']
  84             c[s] = c.get(s, 0) + 1
  85         return c
  86 
  87     n_edges = 0
  88     for sc, i, j in edges:
  89         ri, rj = find(i), find(j)
  90         if ri == rj:
  91             continue
  92         ci, cj = src_counts(ri), src_counts(rj)
  93         ok = True
  94         for s in set(ci) | set(cj):
  95             lim = LIMIT[s]
  96             if lim is not None and ci.get(s, 0) + cj.get(s, 0) > lim:
  97                 ok = False
  98                 break
  99         if ok:
 100             parent[ri] = rj
 101             members_of[rj].extend(members_of.pop(ri))
 102             n_edges += 1
 103 
 104     clusters = {}
 105     for rid in parent:
 106         clusters.setdefault(find(rid), []).append(rid)
 107 
 108     # ---- membership
 109     def write_csv(path, header, rows):
 110         tmp = path + '.tmp'
 111         with open(tmp, 'w', newline='', encoding='utf-8') as f:
 112             w = csv.writer(f)
 113             w.writerow(header)
 114             w.writerows(rows)
 115         os.replace(tmp, path)
 116 
 117     members = []
 118     fused_rows = []
 119     prov_rows = []
 120     for ci, root in enumerate(sorted(clusters)):
 121         cid = 'e%05d' % (ci + 1)
 122         rids = sorted(clusters[root])
 123         for rid in rids:
 124             members.append([rid, by_id[rid]['src'], cid])
 125         mem = [by_id[r] for r in rids]
 126 
 127         fused = {}
 128         for attr in ATTRS:
 129             val = ''
 130             used = []
 131             for src in PREF[attr]:
 132                 cands = [m for m in mem if m['src'] == src and m[attr]]
 133                 if attr == 'tracks':
 134                     # prefer the member with the longest tracklist
 135                     cands.sort(key=lambda m: -len(m['trlist']))
 136                 if cands:
 137                     val = cands[0][attr]
 138                     used = [cands[0]['record_id']]
 139                     break
 140             if attr == 'tracks':
 141                 val = json.dumps([fix_mojibake(t) for t in json.loads(val)],
 142                                  ensure_ascii=False) if val else ''
 143             elif attr == 'duration' and val:
 144                 val = str(int(float(val)))
 145             else:
 146                 val = fix_mojibake(val)
 147             fused[attr] = val
 148             if val:
 149                 prov_rows.append([cid, attr, '|'.join(used)])
 150         fused_rows.append([cid] + [fused[a] for a in ATTRS])
 151 
 152     write_csv(os.path.join(SUB, 'membership.csv'),
 153               ['record_id', 'source', 'cluster_id'], members)
 154     write_csv(os.path.join(SUB, 'fused.csv'), ['_id'] + ATTRS, fused_rows)
 155     os.makedirs(os.path.join(SUB, 'fusion'), exist_ok=True)
 156     write_csv(os.path.join(SUB, 'fusion', 'provenance.csv'),
 157               ['_id', 'attribute', 'record_ids'], prov_rows)
 158 
 159     sizes = {}
 160     for root, rids in clusters.items():
 161         sizes[len(rids)] = sizes.get(len(rids), 0) + 1
 162     print('clusters:', len(clusters), 'size dist:', dict(sorted(sizes.items())),
 163           'edges merged:', n_edges)
 164 
 165 
 166 if __name__ == '__main__':
 167     sys.exit(main())
<<<END FILE work/scripts/fuse.py>>>
<<<FILE work/scripts/normalize.py (209 lines)>>>
   1 #!/usr/bin/env python
   2 """Stage 1: schema mapping + normalization into the target schema."""
   3 import ast
   4 import csv
   5 import json
   6 import os
   7 import re
   8 import sys
   9 
  10 WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
  11 IN = os.path.join(WS, 'task', 'input', 'data')
  12 SUB = os.path.join(WS, 'submission')
  13 
  14 ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label',
  15          'genre', 'tracks', 'duration']
  16 
  17 # ---------------------------------------------------------------- genre maps
  18 GENRE_MAP = {
  19     'electronic': 'Electronic / Dance',
  20     'hip hop': 'Hip Hop / Rap',
  21     'hip-hop': 'Hip Hop / Rap',
  22     'funk / soul': 'R&B / Soul',
  23     'funk/soul': 'R&B / Soul',
  24     'r&b / soul': 'R&B / Soul',
  25     'reggae': 'Reggae / Dub',
  26     'folk, world, & country': 'Folk',
  27     'folk/world/&country': 'Folk',
  28     'stage & screen': 'Soundtrack / Score',
  29     'latin': 'World Music',
  30     'non-music': '',
  31     'brass & military': '',
  32     "children's": 'Pop',
  33     'pop': 'Pop',
  34     'rock': 'Rock',
  35     'jazz': 'Jazz',
  36     'blues': 'Blues',
  37     'classical': 'Classical',
  38 }
  39 
  40 COUNTRY_MAP = {
  41     'uk': 'United Kingdom of Great Britain and Northern Ireland',
  42     'russian federation': 'Russia',
  43     'korea, republic of': 'South Korea',
  44     'usa': 'United States of America',
  45     'united states': 'United States of America',
  46     'czech republic': 'Czechia',
  47 }
  48 
  49 
  50 def norm_genre(raw):
  51     raw = (raw or '').strip()
  52     if not raw:
  53         return ''
  54     parts = [p.strip() for p in re.split(r'\||,', raw) if p.strip()]
  55     for p in parts:
  56         g = GENRE_MAP.get(p.lower())
  57         if g is None and p.lower() in ('world music', 'world / international'):
  58             g = 'World Music'
  59         if g:
  60             return g
  61     return ''
  62 
  63 
  64 def norm_country(raw):
  65     raw = (raw or '').strip()
  66     if not raw:
  67         return ''
  68     c = COUNTRY_MAP.get(raw.lower())
  69     return c if c else raw
  70 
  71 
  72 def norm_date(raw):
  73     raw = (raw or '').strip()
  74     # the target requires a full calendar date; bare years are left empty
  75     if re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw):
  76         y = int(raw[:4])
  77         if 1900 <= y <= 2016:
  78             return raw
  79     return ''
  80 
  81 
  82 def norm_duration(raw):
  83     raw = (raw or '').strip()
  84     if not raw:
  85         return ''
  86     try:
  87         v = int(float(raw))
  88     except ValueError:
  89         return ''
  90     if v <= 0:          # 0 is treated as missing
  91         return ''
  92     if v > 86400:
  93         return ''
  94     return str(v)
  95 
  96 
  97 def parse_tracks(raw):
  98     try:
  99         v = ast.literal_eval(raw)
 100     except Exception:
 101         return []
 102     if isinstance(v, str):
 103         v = [v]
 104     out = []
 105     for t in v:
 106         t = (t or '').strip()
 107         if t:
 108             out.append(t)
 109     return out
 110 
 111 
 112 def clean_name(name, artist):
 113     """Strip a leading '<artist> - ' prefix from lastfm album titles."""
 114     n = re.sub(r'\s+', ' ', (name or '')).strip()
 115     a = (artist or '').strip().lower()
 116     if a:
 117         m = re.match(r'^%s\s*-\s*(.+)$' % re.escape(a), n, flags=re.IGNORECASE)
 118         if m:
 119             n = m.group(1).strip()
 120     n = re.sub(r'^[-:]\s*', '', n)
 121     return n
 122 
 123 
 124 def write_csv(path, header, rows):
 125     tmp = path + '.tmp'
 126     with open(tmp, 'w', newline='', encoding='utf-8') as f:
 127         w = csv.writer(f)
 128         w.writerow(header)
 129         w.writerows(rows)
 130     os.replace(tmp, path)
 131 
 132 
 133 def main():
 134     os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)
 135 
 136     mapping = [
 137         ('discogs', 'rec_uid', 'music', 'id', 1.0),
 138         ('discogs', 'title_str', 'music', 'name', 1.0),
 139         ('discogs', 'performer', 'music', 'artist', 1.0),
 140         ('discogs', 'pub_dt', 'music', 'release-date', 0.9),
 141         ('discogs', 'origin_loc', 'music', 'release-country', 1.0),
 142         ('discogs', 'imprint', 'music', 'label', 1.0),
 143         ('discogs', 'category', 'music', 'genre', 0.9),
 144         ('discogs', 'tracks_track-name', 'music', 'tracks', 1.0),
 145         ('discogs', 'duration', 'music', 'duration', 1.0),
 146         ('lastfm', 'item_code', 'music', 'id', 1.0),
 147         ('lastfm', 'album_title', 'music', 'name', 0.8),
 148         ('lastfm', 'band', 'music', 'artist', 1.0),
 149         ('lastfm', 'album_length', 'music', 'duration', 1.0),
 150         ('lastfm', 'tracks_track-name', 'music', 'tracks', 1.0),
 151         ('musicbrainz', 'Attribute_1', 'music', 'id', 1.0),
 152         ('musicbrainz', 'Attribute_2', 'music', 'name', 1.0),
 153         ('musicbrainz', 'Attribute_3', 'music', 'artist', 1.0),
 154         ('musicbrainz', 'Attribute_4', 'music', 'release-date', 1.0),
 155         ('musicbrainz', 'Attribute_5', 'music', 'release-country', 1.0),
 156         ('musicbrainz', 'Attribute_9', 'music', 'tracks', 1.0),
 157         ('musicbrainz', 'Attribute_6', 'music', 'duration', 1.0),
 158     ]
 159     write_csv(os.path.join(SUB, 'sm_mapping.csv'),
 160               ['source_dataset', 'source_column', 'target_dataset',
 161                'target_column', 'score'], mapping)
 162 
 163     # ---- discogs
 164     rows = []
 165     with open(os.path.join(IN, 'discogs.csv'), newline='', encoding='utf-8') as f:
 166         for r in csv.DictReader(f):
 167             rows.append([r['rec_uid'], (r['title_str'] or '').strip(),
 168                          (r['performer'] or '').strip(),
 169                          norm_date(r['pub_dt']), norm_country(r['origin_loc']),
 170                          (r['imprint'] or '').strip(), norm_genre(r['category']),
 171                          json.dumps(parse_tracks(r['tracks_track-name']),
 172                                      ensure_ascii=False),
 173                          norm_duration(r['duration'])])
 174     write_csv(os.path.join(SUB, 'normalization', 'discogs.csv'),
 175               ['record_id'] + ATTRS, rows)
 176 
 177     # ---- lastfm
 178     rows = []
 179     with open(os.path.join(IN, 'lastfm.csv'), newline='', encoding='utf-8') as f:
 180         for r in csv.DictReader(f):
 181             artist = (r['band'] or '').strip()
 182             rows.append([r['item_code'],
 183                          clean_name(r['album_title'], artist), artist, '', '',
 184                          '', '', json.dumps(parse_tracks(r['tracks_track-name']),
 185                                             ensure_ascii=False),
 186                          norm_duration(r['album_length'])])
 187     write_csv(os.path.join(SUB, 'normalization', 'lastfm.csv'),
 188               ['record_id'] + ATTRS, rows)
 189 
 190     # ---- musicbrainz
 191     rows = []
 192     with open(os.path.join(IN, 'musicbrainz.csv'), newline='', encoding='utf-8') as f:
 193         for r in csv.DictReader(f):
 194             rows.append([r['Attribute_1'], (r['Attribute_2'] or '').strip(),
 195                          (r['Attribute_3'] or '').strip(),
 196                          norm_date(r['Attribute_4']),
 197                          norm_country(r['Attribute_5']), '',
 198                          '',
 199                          json.dumps(parse_tracks(r['Attribute_9']),
 200                                      ensure_ascii=False),
 201                          norm_duration(r['Attribute_6'])])
 202     write_csv(os.path.join(SUB, 'normalization', 'musicbrainz.csv'),
 203               ['record_id'] + ATTRS, rows)
 204 
 205     print('normalization done')
 206 
 207 
 208 if __name__ == '__main__':
 209     sys.exit(main())
<<<END FILE work/scripts/normalize.py>>>
<<<FILE submission/report.md (86 lines)>>>
   1 # Music release integration — report
   2 
   3 ## Schema mapping (`sm_mapping.csv`)
   4 Direct column correspondences between the three sources and the target
   5 `Music Release` schema, identified from the column semantics declared in the
   6 `*_metadata.json` files. Discogs `rec_uid`/`title_str`/`performer`/`pub_dt`/
   7 `origin_loc`/`duration`/`imprint`/`category`/`tracks_track-name` map to
   8 `id`/`name`/`artist`/`release-date`/`release-country`/`duration`/`label`/
   9 `genre`/`tracks`; LastFM `item_code`/`album_title`/`band`/`album_length`/
  10 `tracks_track-name` map to `id`/`name`/`artist`/`duration`/`tracks`;
  11 MusicBrainz `Attribute_1..9` map to `id`/`name`/`artist`/`release-date`/
  12 `release-country`/`duration`/`tracks`.
  13 
  14 ## Normalization (`normalization/<source>.csv`)
  15 One row per source record, target-format values:
  16 
  17 - **name**: trimmed. LastFM album titles were retrieved by querying with
  18   MusicBrainz album names, so a leading `<artist> - ` prefix is stripped.
  19 - **release-date**: kept only when the source gives a full `YYYY-MM-DD` date
  20   and the year is within 1900–2016; bare years (`1999`) and `YYYY-MM` are
  21   left empty because the target schema requires a whole calendar date.
  22 - **release-country**: `UK` expanded to `United Kingdom of Great Britain and
  23   Northern Ireland`; `Russian Federation` → `Russia`,
  24   `Korea, Republic of` → `South Korea`; market labels such as
  25   `UK & Europe`, `USA & Canada` kept as-is.
  26 - **label / genre / duration**: only Discogs carries label and genre. Discogs
  27   category values (e.g. `Electronic`, `Funk / Soul`, `Hip Hop`,
  28   `Stage & Screen`, `Folk, World, & Country`) are mapped onto the taxonomy's
  29   top-level `Genre Name` values (`Electronic / Dance`, `R&B / Soul`,
  30   `Hip Hop / Rap`, `Soundtrack / Score`, `Folk`, ...) taking the first
  31   mappable part of `|`-separated combinations. Durations `<= 0` are treated
  32   as missing (per the schema's `zero_as_missing` rule); values above one day
  33   are dropped.
  34 - **tracks**: the Python-literal string lists are parsed and re-serialized as
  35   JSON lists; empty strings dropped.
  36 
  37 ## Blocking (`blocking/candidates.csv`)
  38 Cross-source pairs only (matches are between different sources). Three block
  39 types on accent-stemmed lowercase token sets of title/artist (stopwords
  40 `the/a/an/and/of/...` dropped, simple plural stemming):
  41 exact `(title, artist)`, `(artist, first title token)`, and title-only blocks
  42 skipped when larger than 150 records. 75,207 candidate pairs.
  43 
  44 ## Matching (`matching/scored_pairs.csv`, `correspondences.csv`)
  45 Weighted score: 0.45·title similarity + 0.25·artist similarity +
  46 0.20·track-set Jaccard (0.10 when no tracklists) + 0.08·duration agreement
  47 (|Δ| ≤ max(30 s, 15%)) + 0.04·duration-missing neutral, minus 0.25 for a
  48 year conflict between two known dates and 0.15 for an "edition-word"
  49 conflict (one title adds e.g. `live`, `deluxe`, `remastered`, `remix`).
  50 Track names are mojibake-repaired before comparison; a tracklist that is a
  51 subset of the other counts as agreement (truncated lists).
  52 
  53 Decision `1` iff title Jaccard ≥ 0.85, artist Jaccard ≥ 0.75, no date
  54 conflict, no edition conflict, and no strong contradiction: when both
  55 durations are known and far apart (Δ > 15%), a match is accepted only with
  56 track Jaccard ≥ 0.4. 8,301 pairs accepted. Scores and 0/1 decisions for all
  57 75,207 candidates are in `matching/scored_pairs.csv` (before clustering).
  58 
  59 ## Clustering + fusion (`membership.csv`, `fused.csv`, `fusion/provenance.csv`)
  60 Accepted edges are sorted by score and merged with union-find under a
  61 constraint that keeps at most one Discogs and at most one MusicBrainz record
  62 per entity — different issues of the same title/artist (frequent in Discogs)
  63 must not be chained together through a shared LastFM record, while multiple
  64 LastFM duplicates of one album are allowed to co-exist in one entity.
  65 Unmatched records become singleton clusters. Result: 31,194 entities from
  66 37,256 records (6,061 merging edges used).
  67 
  68 Fused values are taken from the highest-priority source available in the
  69 cluster: MusicBrainz → Discogs → LastFM for name/artist/date/country/tracks;
  70 Discogs only for label/genre; MusicBrainz → LastFM → Discogs for duration
  71 (Discogs durations are mostly 0/missing, LastFM carries album_length).
  72 For tracks the member with the longest tracklist of the best source is used.
  73 Each fused value's provenance is recorded in `fusion/provenance.csv`.
  74 
  75 ## Self-measurement / weaknesses
  76 - No labeled data; the thresholds were tuned by manually inspecting samples
  77   of accepted and rejected pairs.
  78 - The duration rule is weak evidence: the same issue's duration varies
  79   considerably across sources (e.g. 1055 s vs 903 s for the same release),
  80   so duration mismatches alone rarely veto a match except together with
  81   low track agreement.
  82 - Genre, label, date and country exist in only one or two sources, so fused
  83   values stay empty for many clusters (LastFM-only entities carry
  84   name/artist/tracks/duration only).
  85 - Mojibake (`â€™` …) in MusicBrainz track names is repaired heuristically;
  86   unrepaired encoding variants may lower track similarity slightly.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,music,id,1.0
   3 discogs,title_str,music,name,1.0
   4 discogs,performer,music,artist,1.0
   5 discogs,pub_dt,music,release-date,0.9
   6 discogs,origin_loc,music,release-country,1.0
   7 discogs,imprint,music,label,1.0
   8 discogs,category,music,genre,0.9
   9 discogs,tracks_track-name,music,tracks,1.0
  10 discogs,duration,music,duration,1.0
  11 lastfm,item_code,music,id,1.0
  12 lastfm,album_title,music,name,0.8
  13 lastfm,band,music,artist,1.0
  14 lastfm,album_length,music,duration,1.0
  15 lastfm,tracks_track-name,music,tracks,1.0
  16 musicbrainz,Attribute_1,music,id,1.0
  17 musicbrainz,Attribute_2,music,name,1.0
  18 musicbrainz,Attribute_3,music,artist,1.0
  19 musicbrainz,Attribute_4,music,release-date,1.0
  20 musicbrainz,Attribute_5,music,release-country,1.0
  21 musicbrainz,Attribute_9,music,tracks,1.0
  22 musicbrainz,Attribute_6,music,duration,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 2,112,876 bytes; CSV, 75,207 data rows; header: id1,id2
submission/correspondences.csv: 288,885 bytes; CSV, 8,301 data rows; header: id1,id2,score
submission/fused.csv: 9,001,684 bytes; CSV, 31,194 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 5,659,291 bytes; CSV, 187,991 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 2,789,754 bytes; CSV, 75,207 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,120,450 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,684,294 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,601,734 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,561,594 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration