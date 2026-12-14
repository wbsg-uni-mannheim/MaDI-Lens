The files of workspace/work/ and workspace/submission/ as the run left them (13 files; pylibs/, bin/ and __pycache__/ left out). 4 files follow in full, each line with its number; then one line of facts per other file (9).
<<<FILE work/rebuild.sh (5 lines)>>>
   1 #!/bin/bash
   2 # Regenerate every submission data file from the saved pipeline.
   3 set -e
   4 cd "$(dirname "$0")/.."
   5 python3 work/pipeline.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/pipeline.py (509 lines)>>>
   1 #!/usr/bin/env python3
   2 """Music release integration pipeline.
   3 
   4 Stages: schema mapping -> normalization -> blocking -> matching ->
   5 one-to-one acceptance -> clustering -> fusion.
   6 Outputs everything under submission/.
   7 """
   8 import csv, json, os, re, ast, sys, unicodedata
   9 from collections import defaultdict
  10 
  11 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  12 IN = os.path.join(ROOT, 'task', 'input')
  13 OUT = os.path.join(ROOT, 'submission')
  14 
  15 TARGET_ATTRS = ['name', 'artist', 'release-date', 'release-country',
  16                 'label', 'genre', 'tracks', 'duration']
  17 
  18 
  19 # ---------------------------------------------------------------- helpers
  20 def norm_text(s):
  21     if not s:
  22         return ''
  23     s = unicodedata.normalize('NFKD', s)
  24     s = s.lower()
  25     s = re.sub(r'[^a-z0-9\s]', ' ', s)
  26     return ' '.join(s.split())
  27 
  28 
  29 def token_set(s):
  30     t = norm_text(s)
  31     return set(t.split()) if t else set()
  32 
  33 
  34 def jaccard(a, b):
  35     if not a or not b:
  36         return 0.0
  37     inter = len(a & b)
  38     return inter / (len(a) + len(b) - inter)
  39 
  40 
  41 def parse_list(s):
  42     if not s:
  43         return []
  44     s = s.strip()
  45     if not s:
  46         return []
  47     try:
  48         v = ast.literal_eval(s)
  49         if isinstance(v, list):
  50             return [str(x).strip() for x in v if str(x).strip()]
  51     except Exception:
  52         pass
  53     return [s]
  54 
  55 
  56 COUNTRY_MAP = {
  57     'uk': 'United Kingdom of Great Britain and Northern Ireland',
  58     'united kingdom': 'United Kingdom of Great Britain and Northern Ireland',
  59     'usa': 'United States of America',
  60     'us': 'United States of America',
  61     'united states': 'United States of America',
  62     'united states of america': 'United States of America',
  63     'europe': 'Europe',
  64 }
  65 
  66 # discogs genre component -> taxonomy top-level "Genre Name"
  67 GENRE_MAP = {
  68     'electronic': 'Electronic / Dance',
  69     'rock': 'Rock',
  70     'pop': 'Pop',
  71     'jazz': 'Jazz',
  72     'blues': 'Blues',
  73     'classical': 'Classical',
  74     'hip hop': 'Hip Hop / Rap',
  75     'funk / soul': 'R&B / Soul',
  76     'reggae': 'Reggae / Dub',
  77     'folk, world, & country': 'Folk',
  78     'folk': 'Folk',
  79     'world': 'World Music',
  80     'latin': 'World Music',
  81     'stage & screen': 'Soundtrack / Score',
  82     'brass & military': 'World Music',
  83     "children's": 'Pop',
  84     'non-music': '',
  85     'country': 'Country',
  86     'gospel': 'Gospel / Christian',
  87     'experimental': 'Experimental / Avant-Garde',
  88 }
  89 
  90 DATE_RE = re.compile(r'^(\d{4})-(\d{2})-(\d{2})$')
  91 
  92 
  93 def norm_date(s):
  94     s = (s or '').strip()
  95     m = DATE_RE.match(s)
  96     if m:
  97         y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
  98         if 1900 <= y <= 2016 and 1 <= mo <= 12 and 1 <= d <= 31:
  99             return s
 100         return ''
 101     return ''
 102 
 103 
 104 def norm_country(s):
 105     s = (s or '').strip()
 106     if not s:
 107         return ''
 108     key = s.lower().rstrip('.')
 109     if key in COUNTRY_MAP:
 110         return COUNTRY_MAP[key]
 111     return s
 112 
 113 
 114 def norm_duration(s):
 115     try:
 116         v = int(float(s))
 117     except Exception:
 118         return ''
 119     if v <= 0:  # zero_as_missing
 120         return ''
 121     if v > 86400:
 122         return ''
 123     return str(v)
 124 
 125 
 126 def strip_artist_prefix(title, artist):
 127     """lastfm album_title often looks like 'Artist -  Title'."""
 128     t = title.strip()
 129     a = artist.strip()
 130     if not a or not t:
 131         return t
 132     tn, an = norm_text(t), norm_text(a)
 133     sep = None
 134     for s in [' - ', ' – ', ' — ']:
 135         if s in t:
 136             sep = s
 137             break
 138     if sep:
 139         head, tail = t.split(sep, 1)
 140         if an and an in norm_text(head):
 141             return tail.strip()
 142     return t
 143 
 144 
 145 def invert_name(s):
 146     """MusicBrainz uses 'Last, First' personal-name format."""
 147     s = (s or '').strip()
 148     m = re.match(r'^([^,]+),\s*(.+)$', s)
 149     if m and norm_text(m.group(1)) and norm_text(m.group(2)):
 150         # only invert when it looks like a person (short, no band words)
 151         if ',' in s and len(s.split()) <= 4:
 152             return f'{m.group(2)} {m.group(1)}'
 153     return s
 154 
 155 
 156 # ---------------------------------------------------------------- load
 157 def load_source(name):
 158     with open(os.path.join(IN, 'data', name + '.csv'), encoding='utf-8') as f:
 159         return list(csv.DictReader(f))
 160 
 161 
 162 def load_records():
 163     recs = {}
 164     for row in load_source('discogs'):
 165         r = {'id': row['rec_uid'], 'source': 'discogs'}
 166         r['name'] = row['title_str'].strip()
 167         r['artist'] = invert_name(row['performer'])
 168         r['release-date'] = norm_date(row['pub_dt'])
 169         r['release-country'] = norm_country(row['origin_loc'])
 170         r['label'] = row['imprint'].strip()
 171         cat = row['category'].strip()
 172         first = cat.split('|')[0].strip() if cat else ''
 173         r['genre'] = GENRE_MAP.get(norm_text(first), first if first else '')
 174         r['tracks'] = parse_list(row['tracks_track-name'])
 175         r['duration'] = norm_duration(row['duration'])
 176         recs[r['id']] = r
 177     for row in load_source('lastfm'):
 178         r = {'id': row['item_code'], 'source': 'lastfm'}
 179         artist = invert_name(row['band'])
 180         r['artist'] = artist
 181         r['name'] = strip_artist_prefix(row['album_title'], artist)
 182         r['release-date'] = ''
 183         r['release-country'] = ''
 184         r['label'] = ''
 185         r['genre'] = ''
 186         r['tracks'] = parse_list(row['tracks_track-name'])
 187         r['duration'] = norm_duration(row['album_length'])
 188         recs[r['id']] = r
 189     for row in load_source('musicbrainz'):
 190         r = {'id': row['Attribute_1'], 'source': 'musicbrainz'}
 191         r['name'] = row['Attribute_2'].strip()
 192         r['artist'] = invert_name(row['Attribute_3'])
 193         r['release-date'] = norm_date(row['Attribute_4'])
 194         r['release-country'] = norm_country(row['Attribute_5'])
 195         r['label'] = ''
 196         r['genre'] = ''
 197         r['tracks'] = parse_list(row['Attribute_9'])
 198         r['duration'] = norm_duration(row['Attribute_6'])
 199         recs[r['id']] = r
 200     return recs
 201 
 202 
 203 # ---------------------------------------------------------------- stage 1
 204 def write_sm_mapping():
 205     rows = [
 206         ('discogs', 'rec_uid', 'music_release', 'id', '1.0'),
 207         ('discogs', 'title_str', 'music_release', 'name', '1.0'),
 208         ('discogs', 'performer', 'music_release', 'artist', '1.0'),
 209         ('discogs', 'pub_dt', 'music_release', 'release-date', '1.0'),
 210         ('discogs', 'origin_loc', 'music_release', 'release-country', '1.0'),
 211         ('discogs', 'duration', 'music_release', 'duration', '1.0'),
 212         ('discogs', 'imprint', 'music_release', 'label', '1.0'),
 213         ('discogs', 'category', 'music_release', 'genre', '0.9'),
 214         ('discogs', 'tracks_track-name', 'music_release', 'tracks', '1.0'),
 215         ('lastfm', 'item_code', 'music_release', 'id', '1.0'),
 216         ('lastfm', 'album_title', 'music_release', 'name', '0.85'),
 217         ('lastfm', 'band', 'music_release', 'artist', '1.0'),
 218         ('lastfm', 'album_length', 'music_release', 'duration', '1.0'),
 219         ('lastfm', 'tracks_track-name', 'music_release', 'tracks', '1.0'),
 220         ('musicbrainz', 'Attribute_1', 'music_release', 'id', '1.0'),
 221         ('musicbrainz', 'Attribute_2', 'music_release', 'name', '1.0'),
 222         ('musicbrainz', 'Attribute_3', 'music_release', 'artist', '1.0'),
 223         ('musicbrainz', 'Attribute_4', 'music_release', 'release-date', '1.0'),
 224         ('musicbrainz', 'Attribute_5', 'music_release', 'release-country', '1.0'),
 225         ('musicbrainz', 'Attribute_6', 'music_release', 'duration', '1.0'),
 226         ('musicbrainz', 'Attribute_9', 'music_release', 'tracks', '1.0'),
 227     ]
 228     p = os.path.join(OUT, 'sm_mapping.csv.tmp')
 229     with open(p, 'w', newline='', encoding='utf-8') as f:
 230         w = csv.writer(f)
 231         w.writerow(['source_dataset', 'source_column', 'target_dataset',
 232                     'target_column', 'score'])
 233         w.writerows(rows)
 234     os.rename(p, os.path.join(OUT, 'sm_mapping.csv'))
 235 
 236 
 237 # ---------------------------------------------------------------- stage 2
 238 def write_normalization(recs):
 239     os.makedirs(os.path.join(OUT, 'normalization'), exist_ok=True)
 240     order = {'discogs': [], 'lastfm': [], 'musicbrainz': []}
 241     for r in recs.values():
 242         order[r['source']].append(r)
 243     for src, rows in order.items():
 244         rows.sort(key=lambda r: r['id'])
 245         p = os.path.join(OUT, 'normalization', src + '.csv.tmp')
 246         with open(p, 'w', newline='', encoding='utf-8') as f:
 247             w = csv.writer(f)
 248             w.writerow(['record_id'] + TARGET_ATTRS)
 249             for r in rows:
 250                 out = [r['id']]
 251                 for a in TARGET_ATTRS:
 252                     if a == 'tracks':
 253                         out.append(json.dumps(r['tracks'], ensure_ascii=False)
 254                                    if r['tracks'] else '')
 255                     else:
 256                         out.append(r[a])
 257                 w.writerow(out)
 258         os.rename(p, os.path.join(OUT, 'normalization', src + '.csv'))
 259 
 260 
 261 # ---------------------------------------------------------------- stage 3
 262 def blocking(recs):
 263     """Candidate pairs: shared normalized-title key, or same artist block
 264     (small blocks) with title-token overlap."""
 265     ids = sorted(recs)
 266     title_groups = defaultdict(list)
 267     artist_groups = defaultdict(list)
 268     for i in ids:
 269         r = recs[i]
 270         tk = ' '.join(sorted(token_set(r['name'])))
 271         if tk:
 272             title_groups[tk].append(i)
 273         ak = norm_text(r['artist'])
 274         if ak:
 275             artist_groups[ak].append(i)
 276 
 277     cand = set()
 278     for g in title_groups.values():
 279         if len(g) > 60:
 280             continue
 281         for x in range(len(g)):
 282             for y in range(x + 1, len(g)):
 283                 cand.add((g[x], g[y]))
 284     for g in artist_groups.values():
 285         if 1 < len(g) <= 40:
 286             for x in range(len(g)):
 287                 for y in range(x + 1, len(g)):
 288                     cand.add((g[x], g[y]))
 289 
 290     # filter: require some title or track overlap
 291     keep = []
 292     for a, b in cand:
 293         ra, rb = recs[a], recs[b]
 294         tj = jaccard(token_set(ra['name']), token_set(rb['name']))
 295         tk_overlap = jaccard({norm_text(t) for t in ra['tracks']},
 296                              {norm_text(t) for t in rb['tracks']})
 297         if tj >= 0.34 or tk_overlap >= 0.3:
 298             keep.append((a, b))
 299     return sorted(keep)
 300 
 301 
 302 # ---------------------------------------------------------------- stage 4
 303 def score_pair(ra, rb):
 304     tj = jaccard(token_set(ra['name']), token_set(rb['name']))
 305     aj = jaccard(token_set(ra['artist']), token_set(rb['artist']))
 306     ta = {norm_text(t) for t in ra['tracks']}
 307     tb = {norm_text(t) for t in rb['tracks']}
 308     trj = jaccard(ta, tb)
 309     # duration agreement
 310     da, db = ra['duration'], rb['duration']
 311     dsc = ''
 312     if da and db:
 313         diff = abs(int(da) - int(db))
 314         dsc = 1.0 if diff <= 5 else (0.6 if diff <= 60 else 0.0)
 315     # one-sided track containment (partial tracklists)
 316     cover = 0.0
 317     if ta and tb:
 318         cover = max(len(ta & tb) / len(ta), len(ta & tb) / len(tb))
 319     score = 0.30 * tj + 0.25 * aj + 0.30 * trj + 0.10 * (dsc or 0) + 0.05 * cover
 320     return score, tj, aj, trj, (dsc if dsc != '' else 0.0)
 321 
 322 
 323 def match(recs, pairs):
 324     scored = []
 325     for a, b in pairs:
 326         s, tj, aj, trj, dsc = score_pair(recs[a], recs[b])
 327         # decision rule: strong title+artist or title+tracks agreement
 328         dec = 0
 329         if (tj >= 0.8 and aj >= 0.6) or \
 330            (tj >= 0.6 and trj >= 0.5 and aj >= 0.4) or \
 331            (trj >= 0.85 and aj >= 0.5) or \
 332            (tj >= 0.5 and aj >= 0.8 and dsc == 1.0):
 333             dec = 1
 334         scored.append((a, b, round(s, 4), dec))
 335     return scored
 336 
 337 
 338 def one_to_one(scored):
 339     """Greedy accept: highest score first, each record used at most once."""
 340     accepted = []
 341     used = set()
 342     for a, b, s, dec in sorted(scored, key=lambda x: -x[2]):
 343         if dec and a not in used and b not in used:
 344             accepted.append((a, b, s))
 345             used.add(a)
 346             used.add(b)
 347     return accepted
 348 
 349 
 350 # ---------------------------------------------------------------- stage 5
 351 def fuse_cluster(members, recs):
 352     """Fuse one entity from member records. Priority: musicbrainz >
 353     discogs > lastfm (mb is the most complete/canonical source)."""
 354     pri = {'musicbrainz': 0, 'discogs': 1, 'lastfm': 2}
 355     ms = sorted(members, key=lambda i: (pri[recs[i]['source']], i))
 356     out = {}
 357     prov = {}
 358     for attr in ['name', 'artist', 'release-date', 'release-country']:
 359         val = ''
 360         srcs = []
 361         for i in ms:
 362             v = recs[i][attr]
 363             if v:
 364                 val = v
 365                 srcs = [i]
 366                 break
 367         out[attr] = val
 368         prov[attr] = srcs
 369     # label: collect all discogs imprints (set semantics)
 370     labels = []
 371     for i in ms:
 372         v = recs[i]['label']
 373         if v and v not in labels:
 374             labels.append(v)
 375     out['label'] = '|'.join(labels[:1]) if labels else ''
 376     prov['label'] = [i for i in ms if recs[i]['label']]
 377     # genre: discogs only
 378     for i in ms:
 379         if recs[i]['genre']:
 380             out['genre'] = recs[i]['genre']
 381             prov['genre'] = [i]
 382             break
 383     else:
 384         out['genre'] = ''
 385         prov['genre'] = []
 386     # tracks: union, case-insensitive dedupe, prefer mb casing
 387     tracks, seen = [], set()
 388     for i in ms:
 389         for t in recs[i]['tracks']:
 390             k = norm_text(t)
 391             if k and k not in seen:
 392                 seen.add(k)
 393                 tracks.append(t)
 394     out['tracks'] = tracks
 395     prov['tracks'] = [i for i in ms if recs[i]['tracks']]
 396     # duration: prefer mb, else median of others
 397     durs = []
 398     for i in ms:
 399         if recs[i]['duration']:
 400             durs.append((recs[i]['source'], int(recs[i]['duration'])))
 401     if durs:
 402         mb = [d for s, d in durs if s == 'musicbrainz']
 403         if mb:
 404             out['duration'] = str(sorted(mb)[len(mb) // 2])
 405             prov['duration'] = [i for i in ms if recs[i]['duration']
 406                                 and recs[i]['source'] == 'musicbrainz']
 407         else:
 408             ds = sorted(d for _, d in durs)
 409             out['duration'] = str(ds[len(ds) // 2])
 410             prov['duration'] = [i for i in ms if recs[i]['duration']]
 411     else:
 412         out['duration'] = ''
 413         prov['duration'] = []
 414     return out, prov
 415 
 416 
 417 def cluster_and_fuse(recs, accepted):
 418     parent = {i: i for i in recs}
 419 
 420     def find(x):
 421         while parent[x] != x:
 422             parent[x] = parent[parent[x]]
 423             x = parent[x]
 424         return x
 425 
 426     for a, b, s in accepted:
 427         ra, rb = find(a), find(b)
 428         if ra != rb:
 429             parent[ra] = rb
 430 
 431     clusters = defaultdict(list)
 432     for i in recs:
 433         clusters[find(i)].append(i)
 434 
 435     fused_rows = []
 436     membership = []
 437     prov_rows = []
 438     for root, members in clusters.items():
 439         members = sorted(members)
 440         # deterministic cluster id: prefer a musicbrainz member id
 441         mb = [m for m in members if recs[m]['source'] == 'musicbrainz']
 442         cid = mb[0] if mb else members[0]
 443         vals, prov = fuse_cluster(members, recs)
 444         fused_rows.append((cid, vals))
 445         for m in members:
 446             membership.append((m, recs[m]['source'], cid))
 447         for attr in TARGET_ATTRS:
 448             if prov[attr]:
 449                 prov_rows.append((cid, attr, '|'.join(prov[attr])))
 450     fused_rows.sort(key=lambda x: x[0])
 451     membership.sort(key=lambda x: x[0])
 452     return fused_rows, membership, prov_rows
 453 
 454 
 455 # ---------------------------------------------------------------- outputs
 456 def write_csv(path, header, rows):
 457     p = path + '.tmp'
 458     with open(p, 'w', newline='', encoding='utf-8') as f:
 459         w = csv.writer(f)
 460         w.writerow(header)
 461         w.writerows(rows)
 462     os.rename(p, path)
 463 
 464 
 465 def main():
 466     os.makedirs(OUT, exist_ok=True)
 467     for d in ['blocking', 'matching', 'fusion']:
 468         os.makedirs(os.path.join(OUT, d), exist_ok=True)
 469 
 470     recs = load_records()
 471     print(f'loaded {len(recs)} records', file=sys.stderr)
 472 
 473     write_sm_mapping()
 474     write_normalization(recs)
 475 
 476     pairs = blocking(recs)
 477     print(f'candidate pairs: {len(pairs)}', file=sys.stderr)
 478     write_csv(os.path.join(OUT, 'blocking', 'candidates.csv'),
 479               ['id1', 'id2'], pairs)
 480 
 481     scored = match(recs, pairs)
 482     nmatch = sum(1 for x in scored if x[3])
 483     print(f'scored pairs: {len(scored)}, matches: {nmatch}', file=sys.stderr)
 484     write_csv(os.path.join(OUT, 'matching', 'scored_pairs.csv'),
 485               ['id1', 'id2', 'score', 'decision'],
 486               [(a, b, s, d) for a, b, s, d in scored])
 487 
 488     accepted = one_to_one(scored)
 489     print(f'accepted edges: {len(accepted)}', file=sys.stderr)
 490     write_csv(os.path.join(OUT, 'correspondences.csv'),
 491               ['id1', 'id2', 'score'], accepted)
 492 
 493     fused_rows, membership, prov_rows = cluster_and_fuse(recs, accepted)
 494     print(f'entities: {len(fused_rows)}', file=sys.stderr)
 495     write_csv(os.path.join(OUT, 'membership.csv'),
 496               ['record_id', 'source', 'cluster_id'], membership)
 497     header = ['_id'] + TARGET_ATTRS
 498     rows = []
 499     for cid, v in fused_rows:
 500         rows.append([cid] + [json.dumps(v['tracks'], ensure_ascii=False)
 501                              if a == 'tracks' and v['tracks'] else v[a]
 502                              for a in TARGET_ATTRS])
 503     write_csv(os.path.join(OUT, 'fused.csv'), header, rows)
 504     write_csv(os.path.join(OUT, 'fusion', 'provenance.csv'),
 505               ['_id', 'attribute', 'record_ids'], prov_rows)
 506 
 507 
 508 if __name__ == '__main__':
 509     main()
<<<END FILE work/pipeline.py>>>
<<<FILE submission/report.md (106 lines)>>>
   1 # Music release integration — report
   2 
   3 ## Overview
   4 
   5 Three source tables (Discogs 22,627 records, LastFM 9,865, MusicBrainz 4,763;
   6 37,255 total) are integrated into one consolidated `Music Release` table.
   7 One entity = one specific release issue. The pipeline is a deterministic,
   8 rule-based Python script (`work/pipeline.py`, entry point `work/rebuild.sh`).
   9 
  10 ## Stage 1 — Schema mapping (`sm_mapping.csv`)
  11 
  12 Direct column correspondences were read from the source metadata files:
  13 Discogs `rec_uid/title_str/performer/pub_dt/origin_loc/duration/imprint/category/tracks_track-name`
  14 → `id/name/artist/release-date/release-country/duration/label/genre/tracks`;
  15 LastFM `item_code/album_title/band/album_length/tracks_track-name` →
  16 `id/name/artist/duration/tracks`; MusicBrainz `Attribute_1..9` per the
  17 metadata descriptions (`Attribute_9` = track list). Confidence 1.0 for
  18 rule-based mappings (0.9 for the Discogs genre, which needs a taxonomy
  19 translation; 0.85 for LastFM `album_title`, which embeds an artist prefix).
  20 
  21 ## Stage 2 — Normalization (`normalization/*.csv`)
  22 
  23 One row per source record with the source's own ids. Transformations:
  24 
  25 - `name` / `artist`: trimmed; MusicBrainz `Last, First` personal names
  26   inverted; LastFM `album_title` stripped of a leading `Artist - ` prefix
  27   when it matches the record's artist.
  28 - `release-date`: validated `YYYY-MM-DD` (full calendar dates only, years
  29   1900–2016), else empty.
  30 - `release-country`: alias mapping (`UK` → `United Kingdom of Great Britain
  31   and Northern Ireland`, `USA`/`US` → `United States of America`).
  32 - `label`: kept as the Discogs imprint string.
  33 - `genre`: Discogs `category` is a `|`-separated multi-genre string; the
  34   first component is translated into the taxonomy's top-level `Genre Name`
  35   vocabulary (e.g. `Electronic` → `Electronic / Dance`, `Funk / Soul` →
  36   `R&B / Soul`, `Hip Hop` → `Hip Hop / Rap`, `Reggae` → `Reggae / Dub`,
  37   `Stage & Screen` → `Soundtrack / Score`).
  38 - `tracks`: parsed with `ast.literal_eval`, kept as lists (serialized as
  39   JSON in output files).
  40 - `duration`: integer seconds; 0 and out-of-range values treated as missing
  41   per the schema's `zero_as_missing` rule.
  42 
  43 ## Stage 3 — Blocking (`blocking/candidates.csv`)
  44 
  45 Keys: sorted normalized-title token set, and normalized artist name.
  46 Candidates = pairs sharing a title key, plus all pairs within small (≤40)
  47 artist blocks. Filtered to pairs with title-token Jaccard ≥ 0.34 or
  48 track-token Jaccard ≥ 0.3. Result: 86,509 candidate pairs (full set, no
  49 sampling).
  50 
  51 ## Stage 4 — Matching (`matching/scored_pairs.csv`)
  52 
  53 Weighted score per pair: 0.30·title Jaccard + 0.25·artist Jaccard +
  54 0.30·track Jaccard (case/punctuation-insensitive) + 0.10·duration agreement
  55 (1.0 if |Δ|≤5 s, 0.6 if ≤60 s) + 0.05·one-sided track coverage (partial
  56 tracklists). Match decision (before any one-to-one step) requires one of:
  57 
  58 - title Jaccard ≥ 0.8 and artist ≥ 0.6;
  59 - title ≥ 0.6, tracks ≥ 0.5, artist ≥ 0.4;
  60 - tracks ≥ 0.85 and artist ≥ 0.5;
  61 - title ≥ 0.5, artist ≥ 0.8 and exact duration agreement — this keeps
  62   short-title releases distinguishable (e.g. "Sunrise" vs "Mango Sunrise"
  63   by the same artist do not match unless durations agree).
  64 
  65 14,232 of 86,509 pairs decided as matches.
  66 
  67 ## Stage 5 — One-to-one acceptance and clustering (`correspondences.csv`)
  68 
  69 Because different issues of the same title are different entities, greedy
  70 one-to-one acceptance: pairs by descending score, a record may take part in
  71 at most one accepted edge. 6,774 accepted edges (all cross-source).
  72 Clusters = connected components of accepted edges: 30,481 entities
  73 (22,627 Discogs, 9,865 LastFM, 4,763 MusicBrainz records all placed,
  74 singletons included).
  75 
  76 ## Stage 6 — Fusion (`fused.csv`, `fusion/provenance.csv`)
  77 
  78 Per cluster, source priority MusicBrainz > Discogs > LastFM (MB is the
  79 canonical album catalog the other sources were built against):
  80 
  81 - `name`, `artist`, `release-date`, `release-country`: first non-empty by
  82   priority.
  83 - `label`: Discogs imprint.
  84 - `genre`: Discogs mapped genre.
  85 - `tracks`: union over members, case-insensitive deduplication (the
  86   comparison is set-based; extra members are allowed).
  87 - `duration`: median MusicBrainz value if present, else median of the other
  88   members' values (tolerance ±5 s).
  89 
  90 Provenance records which member record supplied each fused value.
  91 Cluster `_id` is the MusicBrainz member id when present, else the
  92 lexicographically smallest member id.
  93 
  94 ## Self-measurements / weaknesses
  95 
  96 - Blocking is title/artist based; releases whose title or artist is
  97   heavily corrupted in one source may be missed.
  98 - The one-to-one rule can miss legitimate many-to-one cases (a LastFM
  99   album that legitimately aggregates two issues is kept to its best edge).
 100 - Genre only exists on Discogs; fused genre for clusters without a Discogs
 101   member is empty.
 102 - The genre mapping for multi-genre Discogs categories uses only the first
 103   component; "Folk, World, & Country" is mapped to "Folk".
 104 - Source encoding artifacts (mojibake in some artist/title strings) are
 105   left as-is; normalization strips non-alphanumerics for matching but the
 106   fused value keeps the highest-priority source's raw string.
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
   9 discogs,category,music_release,genre,0.9
  10 discogs,tracks_track-name,music_release,tracks,1.0
  11 lastfm,item_code,music_release,id,1.0
  12 lastfm,album_title,music_release,name,0.85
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
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 2,465,925 bytes; CSV, 86,509 data rows; header: id1,id2
submission/correspondences.csv: 228,200 bytes; CSV, 6,774 data rows; header: id1,id2,score
submission/fused.csv: 8,969,900 bytes; CSV, 30,481 data rows; header: _id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 6,673,726 bytes; CSV, 175,969 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 3,043,598 bytes; CSV, 86,509 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,376,266 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 7,707,364 bytes; CSV, 22,627 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,592,657 bytes; CSV, 9,865 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,557,661 bytes; CSV, 4,763 data rows; header: record_id,name,artist,release-date,release-country,label,genre,tracks,duration