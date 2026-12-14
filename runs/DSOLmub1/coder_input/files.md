The files of workspace/work/ and workspace/submission/ as the run left them (31 files; pylibs/, bin/ and __pycache__/ left out). 11 files follow in full, each line with its number; then one line of facts per other file (20).
<<<FILE work/rebuild.sh (4 lines)>>>
   1 #!/bin/sh
   2 set -eu
   3 ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
   4 exec /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/alternatives.py (12 lines)>>>
   1 exec(open(__file__.replace('alternatives.py','audit.py')).read().split("print('MATCHED BY SOURCE'")[0])
   2 byrecord=collections.defaultdict(list)
   3 for n,(i,j) in enumerate(pairs):
   4  if float(sc[n]['score'])>=.75:
   5   byrecord[i].append(n);byrecord[j].append(n)
   6 random.seed(40)
   7 choices=[i for i,r in enumerate(records) if r['source']=='musicbrainz' and sum(records[int(pairs[n][0])]['source']=='discogs' for n in byrecord[i])>=2]
   8 for i in random.sample(choices,35):
   9  a=records[i];print('\nMB',a['r']['id'],a['r']['name'],a['r']['artist'],a['date'],a['country'],a['duration'],len(a['trackkeys']))
  10  for n in sorted(byrecord[i],key=lambda n:-float(sc[n]['score']))[:12]:
  11   x,y=map(int,pairs[n]);j=y if i==x else x;b=records[j]
  12   print(sc[n]['score'],'YES' if (x,y) in accepted else '   ',b['r']['id'],b['r']['name'],b['r']['artist'],b['date'],b['country'],b['duration'],len(b['trackkeys']),'track',round(float(ff[n][7]),3))
<<<END FILE work/alternatives.py>>>
<<<FILE work/audit.py (33 lines)>>>
   1 import importlib.util
   2 from pathlib import Path
   3 import csv,collections,random,json
   4 import numpy as np
   5 spec=importlib.util.spec_from_file_location('pipeline',Path(__file__).with_name('pipeline.py')); p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
   6 records=[]
   7 for s in p.SOURCES:
   8  for row in csv.DictReader((p.ROOT/f'task/input/data/{s}.csv').open()): records.append(p.prepare(p.normalize(s,row),s))
   9 byid={r['r']['id']:i for i,r in enumerate(records)}
  10 pairs=np.load(p.ROOT/'work/candidates.npz')['pairs'];ff=np.load(p.ROOT/'work/features.npz')['features']
  11 sc=list(csv.DictReader((p.OUT/'matching/scored_pairs.csv').open()))
  12 accepted={tuple(sorted([byid[r['id1']],byid[r['id2']]])) for r in csv.DictReader((p.OUT/'correspondences.csv').open())}
  13 matched=set(x for pair in accepted for x in pair)
  14 print('MATCHED BY SOURCE',collections.Counter(records[i]['source'] for i in matched))
  15 best={}
  16 for n,((i,j),s) in enumerate(zip(pairs,sc)):
  17  for a,b in [(int(i),int(j)),(int(j),int(i))]:
  18   k=(a,records[b]['source'])
  19   if k not in best or float(s['score'])>float(sc[best[k]]['score']): best[k]=n
  20 random.seed(34)
  21 def show(n):
  22  i,j=pairs[n];a,b=records[i],records[j]
  23  print('\n',sc[n]['score'],'ACCEPTED',tuple([i,j]) in accepted)
  24  for r in [a,b]: print(r['r']['id'],r['r']['name'],'::',r['r']['artist'],'::',r['date'],r['country'],r['duration'],'::',len(r['trackkeys']),r['trackkeys'][:5])
  25  print('F',np.round(ff[n],3))
  26 print('\nACCEPTED RANDOM')
  27 choices=[n for n,ij in enumerate(pairs) if tuple(ij) in accepted]
  28 for n in random.sample(choices,60):show(n)
  29 print('\nUNMATCHED BEST .65-.85')
  30 choices=sorted(set(n for (i,s),n in best.items() if i not in matched and .65<=float(sc[n]['score'])<.85))
  31 for n in random.sample(choices,min(80,len(choices))):show(n)
  32 print('\nLOWEST ACCEPTED')
  33 for n in sorted([n for n,ij in enumerate(pairs) if tuple(ij) in accepted],key=lambda n:float(sc[n]['score']))[:40]:show(n)
<<<END FILE work/audit.py>>>
<<<FILE work/pipeline.py (434 lines)>>>
   1 #!/usr/bin/env python3
   2 """Offline, deterministic music-release integration."""
   3 import ast
   4 import csv
   5 import json
   6 import math
   7 import re
   8 import unicodedata
   9 from collections import Counter, defaultdict
  10 from pathlib import Path
  11 import sys
  12 sys.path.insert(0, str(Path(__file__).resolve().parent / 'pylibs'))
  13 
  14 import ftfy
  15 import numpy as np
  16 import pycountry
  17 from rapidfuzz import fuzz
  18 from sklearn.feature_extraction.text import TfidfVectorizer
  19 from sklearn.neighbors import NearestNeighbors
  20 from unidecode import unidecode
  21 
  22 ROOT = Path(__file__).resolve().parent.parent
  23 OUT = ROOT / 'submission'
  24 ATTRS = list(json.loads((ROOT / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
  25 MAP = {
  26     'discogs': dict(zip(['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'], ['id','name','artist','release-date','release-country','duration','label','genre','tracks'])),
  27     'musicbrainz': dict(zip(['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'], ['id','name','artist','release-date','release-country','duration','tracks'])),
  28     'lastfm': dict(zip(['item_code','album_title','band','album_length','tracks_track-name'], ['id','name','artist','duration','tracks'])),
  29 }
  30 SOURCES = list(MAP)
  31 
  32 
  33 def write_csv(path, columns, rows):
  34     path = OUT / path
  35     path.parent.mkdir(parents=True, exist_ok=True)
  36     temp = path.with_suffix(path.suffix + '.tmp')
  37     with temp.open('w', newline='') as f:
  38         writer = csv.DictWriter(f, fieldnames=columns)
  39         writer.writeheader()
  40         writer.writerows(rows)
  41     temp.replace(path)
  42 
  43 
  44 def clean(s):
  45     return re.sub(r'\s+', ' ', ftfy.fix_text(s or '')).strip()
  46 
  47 
  48 def key(s):
  49     s = unidecode(clean(s)).lower().replace('&', ' and ')
  50     return ' '.join(re.findall(r'[a-z0-9]+', s))
  51 
  52 
  53 def artist_key(s):
  54     return ' '.join(sorted(t for t in key(s).split() if t not in ('the','and','a','others','various','artist','artists')))
  55 
  56 
  57 COUNTRIES = {
  58     'UK': 'United Kingdom of Great Britain and Northern Ireland',
  59     'United Kingdom': 'United Kingdom of Great Britain and Northern Ireland',
  60     'US': 'United States of America', 'USA': 'United States of America',
  61     'Russia': 'Russian Federation', 'South Korea': 'Korea, Republic of',
  62     'North Korea': "Korea, Democratic People’s Republic of",
  63     'Bolivia': 'Bolivia, Plurinational State of', 'Venezuela': 'Venezuela, Bolivarian Republic of',
  64     'Taiwan': 'Taiwan, Province of China', 'Iran': 'Iran, Islamic Republic of',
  65     'Moldova': 'Moldova, Republic of', 'Syria': 'Syrian Arab Republic',
  66     'Tanzania': 'Tanzania, United Republic of', 'Viet Nam': 'Viet Nam',
  67     'Macedonia': 'Macedonia, the former Yugoslav Republic of',
  68     'Bosnia & Herzegovina': 'Bosnia and Herzegovina',
  69 }
  70 GENRES = {
  71     'Electronic': 'Electronic / Dance', 'Funk / Soul': 'R&B / Soul',
  72     'Hip Hop': 'Hip Hop / Rap', 'Folk, World, & Country': 'Folk',
  73     'Reggae': 'Reggae / Dub', 'Stage & Screen': 'Soundtrack / Score',
  74     'Latin': 'World Music', 'Non-Music': 'Experimental / Avant-Garde',
  75     "Children's": 'Pop', 'Brass & Military': 'Classical',
  76 }
  77 
  78 
  79 def normalize(source, raw):
  80     r = {a: '' for a in ATTRS}
  81     for src, dst in MAP[source].items():
  82         r[dst] = clean(raw[src])
  83     r['artist'] = re.sub(r'\s*\(\d+\)', '', r['artist'])
  84     r['artist'] = re.sub(r'\s*\(and others\)', '', r['artist'])
  85     r['artist'] = re.sub(r'\s+feat\.$', '', r['artist'])
  86     if source == 'musicbrainz' and ', ' in r['artist']:
  87         parts = r['artist'].split(', ')
  88         if len(parts) == 2:
  89             r['artist'] = parts[1] + ' ' + parts[0]
  90         else:
  91             article = 'The ' if 'The' in parts[2:] else ''
  92             suffix = [v for v in parts[2:] if v != 'The']
  93             r['artist'] = article + parts[1] + ' ' + parts[0] + (' ' + ' '.join(suffix) if suffix else '')
  94     if source == 'lastfm':
  95         r['name'] = re.sub(r'^(?:\*popular\*|\[explicit\]|- new -|Album:)\s*', '', r['name'], flags=re.I)
  96         # Retrieval sometimes prepends the artist to an album title.
  97         if ' - ' in r['name']:
  98             prefix, rest = r['name'].split(' - ', 1)
  99             if artist_similarity(artist_key(prefix), artist_key(r['artist'])) >= .9:
 100                 r['name'] = rest.strip()
 101     if source == 'musicbrainz':
 102         r['name'] = re.sub(r'\s*\((?:orig\.|album|release)\)\s*$', '', r['name'], flags=re.I)
 103     d = r['release-date']
 104     if re.fullmatch(r'\d{4}', d):
 105         d += '-01-01'
 106     elif re.fullmatch(r'\d{4}-\d{2}', d):
 107         d += '-01'
 108     if d:
 109         try:
 110             from datetime import date
 111             dt = date.fromisoformat(d)
 112             if not 1900 <= dt.year <= 2016:
 113                 d = ''
 114         except ValueError:
 115             d = ''
 116     r['release-date'] = d
 117     r['release-country'] = COUNTRIES.get(r['release-country'], r['release-country'])
 118     r['genre'] = GENRES.get(r['genre'].split('|')[0], r['genre'].split('|')[0])
 119     dur = r['duration']
 120     r['duration'] = str(int(dur)) if dur and dur.isdigit() and 0 < int(dur) <= 86400 else ''
 121     tracks = ast.literal_eval(raw.get('tracks_track-name', raw.get('Attribute_9', '[]')))
 122     tracks = [clean(str(t)) for t in tracks if str(t).strip() and str(t).strip() != '0']
 123     r['tracks'] = json.dumps(tracks, ensure_ascii=False) if tracks else ''
 124     return r
 125 
 126 
 127 def artist_similarity(a, b):
 128     if a == b and a:
 129         return 1.
 130     if not a or not b:
 131         return 0.
 132     aa, bb = a.split(), b.split()
 133     # Initials in either the first or last position are common in Last.fm.
 134     if len(aa) == len(bb):
 135         used = set()
 136         match = 0
 137         for x in sorted(aa, key=lambda x: -len(x)):
 138             opts = [(1. if x == y else .94 if (len(x) == 1 or len(y) == 1) and x[0] == y[0] else fuzz.ratio(x,y)/100, j) for j,y in enumerate(bb) if j not in used]
 139             if opts:
 140                 v,j = max(opts)
 141                 used.add(j)
 142                 match += v
 143         abbr = match / len(aa)
 144     else:
 145         abbr = 0
 146     base = max(fuzz.ratio(a,b), fuzz.ratio(a.replace(' ',''),b.replace(' ','')))/100
 147     subset = 0
 148     aset, bset = set(aa), set(bb)
 149     if min(len(aset),len(bset)) and (aset <= bset or bset <= aset):
 150         subset = .9 if min(len(a),len(b)) >= 5 else .75
 151     return max(base, abbr, subset)
 152 
 153 
 154 def track_key(s):
 155     s = key(s)
 156     s = re.sub(r'\b(?:digitally )?remaster(?:ed)?(?: version)?(?: \d{4})?\b', '', s)
 157     s = re.sub(r'\b(?:album version|album explicit|explicit version|explicit|original album version)\b', '', s)
 158     s = re.sub(r'\b(?:feat|featuring|ft)\b.*$', '', s)
 159     return ' '.join(s.split())
 160 
 161 
 162 def prepare(r, source):
 163     tracks = json.loads(r['tracks']) if r['tracks'] else []
 164     tk = [key(t) for t in tracks]
 165     informative = {t for t in tk if t not in ('untitled','intro','outro','introduction','0','silence','')}
 166     components = [artist_key(c) for c in r['artist'].split('|')]
 167     return dict(r=r, source=source, title=key(r['name']), artist=artist_key(r['artist']),
 168                 artist_parts=components, softtracks=[track_key(t) for t in tracks],
 169                 trackkeys=tk, trackset=informative, duration=int(r['duration'] or 0),
 170                 date=r['release-date'], country=r['release-country'])
 171 
 172 
 173 def candidates(records, source_indices):
 174     pairs = set()
 175     def add(a,b):
 176         if records[a]['source'] != records[b]['source']:
 177             pairs.add((min(a,b),max(a,b)))
 178     for field in ('title','artist'):
 179         idx = defaultdict(list)
 180         for i,r in enumerate(records):
 181             if r[field]: idx[r[field]].append(i)
 182         for v in idx.values():
 183             if len(v) > (800 if field=='title' else 180): continue
 184             for n,a in enumerate(v):
 185                 for b in v[n+1:]: add(a,b)
 186     ti = defaultdict(list)
 187     for i,r in enumerate(records):
 188         for t in r['trackset']:
 189             if len(t)>=5: ti[t].append(i)
 190     counts = Counter()
 191     for ids in ti.values():
 192         if len(ids) > 90: continue
 193         for n,a in enumerate(ids):
 194             for b in ids[n+1:]:
 195                 if records[a]['source'] != records[b]['source']:
 196                     counts[(min(a,b),max(a,b))] += 1
 197     pairs.update(p for p,n in counts.items() if n>=2)
 198     # Sparse character retrieval recovers typos, missing words and abbreviated artists.
 199     texts = [r['title'] + ' ' + r['artist'] for r in records]
 200     vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(2,5), min_df=2, sublinear_tf=True, dtype=np.float32)
 201     matrix = vec.fit_transform(texts)
 202     for source, ids in source_indices.items():
 203         ids = np.array(ids)
 204         other = np.array([i for i,r in enumerate(records) if r['source'] != source])
 205         nn = NearestNeighbors(n_neighbors=12, metric='cosine', algorithm='brute', n_jobs=4).fit(matrix[ids])
 206         for start in range(0,len(other),700):
 207             q = other[start:start+700]
 208             ds, js = nn.kneighbors(matrix[q])
 209             for i,drow,jrow in zip(q,ds,js):
 210                 for d,j in zip(drow,jrow):
 211                     if d <= .83: add(int(i),int(ids[j]))
 212     return sorted(pairs)
 213 
 214 
 215 def features(a,b):
 216     title = fuzz.ratio(a['title'],b['title'])/100
 217     title_sort = fuzz.token_sort_ratio(a['title'],b['title'])/100
 218     title_set = fuzz.token_set_ratio(a['title'],b['title'])/100
 219     artist = artist_similarity(a['artist'],b['artist'])
 220     sa,sb = a['trackset'],b['trackset']
 221     inter = len(sa&sb)
 222     union = len(sa|sb)
 223     jac = inter/union if union else 0
 224     cover = inter/min(len(sa),len(sb)) if sa and sb else 0
 225     size = min(len(sa),len(sb))/max(len(sa),len(sb)) if sa and sb else 0
 226     track = 2*inter/(len(sa)+len(sb)) if sa and sb else 0
 227     da,db = a['duration'],b['duration']
 228     dd = abs(da-db) if da and db else -1
 229     dr = min(da,db)/max(da,db) if da and db else -1
 230     date = int(a['date']==b['date']) if a['date'] and b['date'] else -1
 231     year = abs(int(a['date'][:4])-int(b['date'][:4])) if a['date'] and b['date'] else -1
 232     country = int(a['country']==b['country']) if a['country'] and b['country'] else -1
 233     return [title,title_sort,title_set,artist,jac,cover,size,track,inter,dd,dr,date,year,country]
 234 
 235 
 236 def soft_track_similarity(a,b):
 237     aa=list(dict.fromkeys(t for t in a['softtracks'] if t not in ('untitled','intro','outro','silence','')))
 238     bb=list(dict.fromkeys(t for t in b['softtracks'] if t not in ('untitled','intro','outro','silence','')))
 239     if not aa or not bb: return 0.
 240     options=[]
 241     for i,x in enumerate(aa):
 242         for j,y in enumerate(bb):
 243             sim=max(fuzz.ratio(x,y),fuzz.token_sort_ratio(x,y))/100
 244             if x==y: sim=1.
 245             elif min(len(x),len(y))>=5 and (x in y or y in x):
 246                 sim=max(sim,.90)
 247             version = lambda z: {w for w in ('live','remix','instrumental','acoustic','dub','acappella') if w in z.split()}
 248             if version(x) != version(y): sim *= .68
 249             if sim>=.80: options.append((sim,i,j))
 250     useda=set(); usedb=set(); total=0
 251     for sim,i,j in sorted(options,reverse=True):
 252         if i not in useda and j not in usedb:
 253             useda.add(i);usedb.add(j);total+=sim
 254     return 2*total/(len(aa)+len(bb))
 255 
 256 
 257 def score_pair(a,b,f):
 258     t,ts,tset,ar,jac,cov,size,tr,inter,dd,dr,de,yr,co = map(float,f)
 259     component_ar=max(artist_similarity(x,y) for x in a['artist_parts'] for y in b['artist_parts'])
 260     ar=max(ar,component_ar*.98 if len(a['artist_parts'])+len(b['artist_parts'])>2 else component_ar)
 261     if (t>.55 or ts>.65 or tr>.3) and ar>.35 and a['trackset'] and b['trackset']:
 262         tr=max(tr,soft_track_similarity(a,b))
 263     title = max(t,ts*.98)
 264     # Token containment covers omitted words without confusing unrelated short titles.
 265     if tset == 1 and (title >= .55 or (ar>=.9 and tr>=.55)):
 266         title = max(title,.86)
 267     track = tr
 268     if inter >= 2 and cov >= .8: track = max(track, .8 * cov + .2 * tr)
 269     if ar < .48 and not (inter>=3 and cov>=.7):
 270         return min(.4, .25*title+.15*ar)
 271     evidence = .55*title+.45*ar
 272     if inter:
 273         evidence = max(evidence, .3*title+.25*ar+.45*track)
 274     if dd>=0:
 275         if dd<=5: evidence += .035
 276         elif dd<=20: evidence += .02
 277         elif dr < .7: evidence -= .07
 278     if a['trackset'] and b['trackset']:
 279         if tr < .15: evidence -= .22
 280         elif tr < .4: evidence -= .09
 281         evidence += .06*(tr-.5)
 282     if de == 1: evidence += .035
 283     if co == 1: evidence += .035
 284     elif co == 0: evidence -= .065
 285     if yr > 1: evidence -= min(.18,.04+.015*yr)
 286     elif yr == 1: evidence -= .025
 287     if ar < .78 and tr < .4: evidence -= .07
 288     # Distinguish edition/volume numbers, but not track titles with missing numbers.
 289     nums_a=set(re.findall(r'\b(?:[0-9]+|ii|iii|iv|vi|vii|viii|ix)\b',a['title']))
 290     nums_b=set(re.findall(r'\b(?:[0-9]+|ii|iii|iv|vi|vii|viii|ix)\b',b['title']))
 291     if nums_a and nums_b and nums_a!=nums_b: evidence -= .16
 292     # Explicit edition descriptors are not interchangeable, even with shared recordings.
 293     def edition_words(title):
 294         words=set(title.split())
 295         return {w for w in ('live','tour','remix','remixes','instrumental','instrumentals','sampler','demo','acoustic') if w in words}
 296     ea,eb=edition_words(a['title']),edition_words(b['title'])
 297     if ea!=eb:
 298         evidence -= .18 if tr<.9 else .07
 299     core=a['source']!='lastfm' and b['source']!='lastfm'
 300     if core:
 301         if yr>=2: evidence-=.13
 302         elif co==0 and size<.6: evidence-=.08
 303     elif ar<.9 and tr<.4: evidence-=.07
 304     if title<.9 and tr<.4: evidence-=.04
 305     # Preserve ranking even for overwhelming title evidence; no saturation ties.
 306     return max(0.,min(.9999,.85+.48*(evidence-.85)))
 307 
 308 
 309 def cluster(records, scored):
 310     parent = list(range(len(records)))
 311     members = {i:[i] for i in range(len(records))}
 312     def root(i):
 313         while parent[i]!=i:
 314             parent[i]=parent[parent[i]]; i=parent[i]
 315         return i
 316     def merge(i,j):
 317         a,b=root(i),root(j)
 318         if a==b: return
 319         if {records[x]['source'] for x in members[a]} & {records[x]['source'] for x in members[b]}: return
 320         parent[b]=a
 321         members[a]+=members.pop(b)
 322     core=[]; other=[]
 323     for edge in scored:
 324         i,j,s,d=edge
 325         if not d: continue
 326         if records[i]['source']!='lastfm' and records[j]['source']!='lastfm': core.append(edge)
 327         else: other.append(edge)
 328     # First resolve issue-bearing catalogues, then attach the less specific Last.fm rows.
 329     for i,j,s,d in sorted(core,key=lambda x:(-x[2],x[0],x[1])): merge(i,j)
 330     edge_scores={(i,j):s for i,j,s,d in scored}
 331     def attachment_rank(edge):
 332         i,j,s,d=edge
 333         lf=i if records[i]['source']=='lastfm' else j
 334         target=j if lf==i else i
 335         group=members[root(target)]
 336         vals=[edge_scores.get((min(lf,k),max(lf,k)),0.) for k in group]
 337         return .6*max(vals)+.4*sum(vals)/len(vals)
 338     for i,j,s,d in sorted(other,key=lambda x:(-attachment_rank(x),x[0],x[1])): merge(i,j)
 339     accepted=[(i,j,s) for i,j,s,d in scored if d and root(i)==root(j)]
 340     groups=sorted(members.values(),key=lambda ids:min(ids))
 341     return groups,accepted
 342 
 343 
 344 def fuse(records,groups):
 345     fused=[]; membership=[]; provenance=[]
 346     pref={'musicbrainz':3,'discogs':2,'lastfm':1}
 347     for ids in groups:
 348         cid='release_' + records[min(ids)]['r']['id']
 349         out={'_id':cid}
 350         for i in ids:
 351             membership.append(dict(record_id=records[i]['r']['id'],source=records[i]['source'],cluster_id=cid))
 352         for attr in ATTRS:
 353             choices=[i for i in ids if records[i]['r'][attr]]
 354             if not choices:
 355                 out[attr]=''; continue
 356             if attr=='id':
 357                 chosen=min(ids)
 358             elif attr in ('label','genre'):
 359                 chosen=max(choices,key=lambda i:(records[i]['source']=='discogs',pref[records[i]['source']]))
 360             elif attr=='tracks':
 361                 chosen=max(choices,key=lambda i:(pref[records[i]['source']],len(records[i]['trackkeys'])))
 362             elif attr=='duration':
 363                 def duration_quality(i):
 364                     d=records[i]['duration']
 365                     support=sum(abs(d-records[j]['duration'])<=5 for j in choices)
 366                     return support,pref[records[i]['source']]
 367                 chosen=max(choices,key=duration_quality)
 368             elif attr=='release-date':
 369                 chosen=max(choices,key=lambda i:(not records[i]['date'].endswith('-01-01'),pref[records[i]['source']] ))
 370             else:
 371                 chosen=max(choices,key=lambda i:pref[records[i]['source']])
 372             out[attr]=records[chosen]['r'][attr]
 373             provenance.append(dict(_id=cid,attribute=attr,record_ids=records[chosen]['r']['id']))
 374         fused.append(out)
 375     return fused,membership,provenance
 376 
 377 
 378 def main():
 379     OUT.mkdir(exist_ok=True)
 380     write_csv('sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],
 381               [dict(source_dataset=s,source_column=c,target_dataset='music_release',target_column=t,score='1.0') for s,mp in MAP.items() for c,t in mp.items()])
 382     records=[]; source_indices=defaultdict(list)
 383     normalized_sources={}
 384     for s in SOURCES:
 385         normalized_sources[s]=[normalize(s,raw) for raw in csv.DictReader((ROOT/f'task/input/data/{s}.csv').open())]
 386     # Expand abbreviated artist credits only when the supplied catalogue and title agree.
 387     title_artists=defaultdict(set)
 388     for s in ('discogs','musicbrainz'):
 389         for r in normalized_sources[s]:
 390             if '|' not in r['artist']: title_artists[key(r['name'])].add(r['artist'])
 391     for r in normalized_sources['lastfm']:
 392         ak=artist_key(r['artist'])
 393         if re.search(r'\b\w\.',r['artist']):
 394             opts=[a for a in title_artists[key(r['name'])] if artist_similarity(ak,artist_key(a))>=.92]
 395             distinct={artist_key(a) for a in opts}
 396             if len(distinct)==1:
 397                 r['artist']=max(opts,key=lambda a:(len(a),a))
 398     for s in SOURCES:
 399         for r in normalized_sources[s]:
 400             source_indices[s].append(len(records)); records.append(prepare(r,s))
 401         write_csv(f'normalization/{s}.csv',['record_id']+ATTRS,[dict(record_id=r['id'],**r) for r in normalized_sources[s]])
 402     print('Normalized',len(records),flush=True)
 403     cache=ROOT/'work/candidates_final.npz'
 404     if cache.exists(): pairs=np.load(cache)['pairs'].tolist()
 405     else:
 406         pairs=candidates(records,source_indices)
 407         np.savez_compressed(cache,pairs=np.array(pairs,dtype=np.int32))
 408     write_csv('blocking/candidates.csv',['id1','id2'],(dict(id1=records[i]['r']['id'],id2=records[j]['r']['id']) for i,j in pairs))
 409     print('Candidates',len(pairs),flush=True)
 410     feature_cache=ROOT/'work/features_final.npz'
 411     if feature_cache.exists(): ff=np.load(feature_cache)['features']
 412     else:
 413         ff=np.array([features(records[i],records[j]) for i,j in pairs],dtype=np.float32)
 414         np.savez_compressed(feature_cache,features=ff)
 415     scored=[]
 416     for (i,j),f in zip(pairs,ff):
 417         score=round(score_pair(records[i],records[j],f),6)
 418         scored.append((i,j,score,int(score>=.85)))
 419     write_csv('matching/scored_pairs.csv',['id1','id2','score','decision'],(dict(id1=records[i]['r']['id'],id2=records[j]['r']['id'],score=s,decision=d) for i,j,s,d in scored))
 420     groups,accepted=cluster(records,scored)
 421     write_csv('correspondences.csv',['id1','id2','score'],(dict(id1=records[i]['r']['id'],id2=records[j]['r']['id'],score=s) for i,j,s in accepted))
 422     fused,membership,provenance=fuse(records,groups)
 423     write_csv('fused.csv',['_id']+ATTRS,fused)
 424     write_csv('membership.csv',['record_id','source','cluster_id'],membership)
 425     write_csv('fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 426     stats={'records':len(records),'candidates':len(pairs),'decisions':sum(x[3] for x in scored),'accepted_edges':len(accepted),'entities':len(groups),'cluster_sizes':dict(Counter(map(len,groups)))}
 427     (ROOT/'work/stats.json').write_text(json.dumps(stats,indent=2))
 428     print(stats,flush=True)
 429     report=ROOT/'work/report.md'
 430     if report.exists():
 431         temp=OUT/'report.md.tmp'; temp.write_text(report.read_text()+'\n\n## Final run counts\n\n```json\n'+json.dumps(stats,indent=2)+'\n```\n'); temp.replace(OUT/'report.md')
 432 
 433 
 434 if __name__=='__main__': main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/review.py (28 lines)>>>
   1 import importlib.util
   2 from pathlib import Path
   3 import csv,collections,random
   4 import numpy as np
   5 spec=importlib.util.spec_from_file_location('pipeline',Path(__file__).with_name('pipeline.py'));p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
   6 records=[]
   7 for s in p.SOURCES:
   8  for r in csv.DictReader((p.OUT/f'normalization/{s}.csv').open()):records.append(p.prepare(r,s))
   9 byid={r['r']['id']:i for i,r in enumerate(records)}
  10 pairs=np.load(p.ROOT/'work/candidates_v2.npz')['pairs']; ff=np.load(p.ROOT/'work/features_v2.npz')['features']
  11 sc=list(csv.DictReader((p.OUT/'matching/scored_pairs.csv').open()))
  12 accepted={tuple(sorted([byid[r['id1']],byid[r['id2']]])) for r in csv.DictReader((p.OUT/'correspondences.csv').open())}
  13 matched=set(x for pair in accepted for x in pair)
  14 print('MATCHED',collections.Counter(records[i]['source'] for i in matched))
  15 def show(n):
  16  i,j=pairs[n];print('\n',sc[n]['score'],'accepted',tuple([i,j]) in accepted)
  17  for r in (records[i],records[j]):print(r['r']['id'],r['r']['name'],'::',r['r']['artist'],r['date'],r['country'],r['duration'],'TRACKS',len(r['trackkeys']),r['trackkeys'][:5])
  18  print('F',np.round(ff[n],3))
  19 random.seed(837)
  20 for label,choices,num in [('CORE LOW', [n for n,(i,j) in enumerate(pairs) if tuple([i,j]) in accepted and records[i]['source']!='lastfm' and records[j]['source']!='lastfm'],35),('LF LOW',[n for n,(i,j) in enumerate(pairs) if tuple([i,j]) in accepted and 'lastfm' in (records[i]['source'],records[j]['source'])],35)]:
  21  print('\n',label)
  22  for n in sorted(choices,key=lambda n:float(sc[n]['score']))[:num]: show(n)
  23 print('\nUNMATCHED MB BEST')
  24 best={}
  25 for n,((i,j),s) in enumerate(zip(pairs,sc)):
  26  if records[i]['source']=='discogs' and records[j]['source']=='musicbrainz' and j not in matched:
  27   if j not in best or float(s['score'])>float(sc[best[j]]['score']):best[j]=n
  28 for n in sorted(best.values(),key=lambda n:-float(sc[n]['score']))[:45]:show(n)
<<<END FILE work/review.py>>>
<<<FILE work/validate.py (47 lines)>>>
   1 """Additional gold-free coverage, schema and graph invariants."""
   2 import csv
   3 import json
   4 from collections import defaultdict
   5 from pathlib import Path
   6 
   7 root=Path(__file__).resolve().parent.parent
   8 out=root/'submission'
   9 attrs=list(json.loads((root/'task/input/schemamatching/target_schema.json').read_text())['properties'])
  10 native={}
  11 for source,idcol in [('discogs','rec_uid'),('musicbrainz','Attribute_1'),('lastfm','item_code')]:
  12     ids={r[idcol] for r in csv.DictReader((root/f'task/input/data/{source}.csv').open())}
  13     rows=list(csv.DictReader((out/f'normalization/{source}.csv').open()))
  14     assert len(rows)==len(ids)
  15     assert {r['record_id'] for r in rows}==ids
  16     assert all(r['id']==r['record_id'] for r in rows)
  17     native.update({i:source for i in ids})
  18 fused={r['_id']:r for r in csv.DictReader((out/'fused.csv').open())}
  19 members=list(csv.DictReader((out/'membership.csv').open()))
  20 assert len(members)==len(native)
  21 assert {r['record_id'] for r in members}==set(native)
  22 assert all(r['source']==native[r['record_id']] and r['cluster_id'] in fused for r in members)
  23 cluster_of={r['record_id']:r['cluster_id'] for r in members}
  24 groups=defaultdict(list)
  25 for r in members:groups[r['cluster_id']].append(r)
  26 assert set(groups)==set(fused)
  27 assert all(len({r['source'] for r in group})==len(group) for group in groups.values())
  28 genres={r['Genre Name'] for r in csv.DictReader((root/'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
  29 for r in fused.values():
  30     assert set(r)=={'_id',*attrs}
  31     assert not r['genre'] or r['genre'] in genres
  32     assert not r['duration'] or (r['duration'].isdigit() and 1<=int(r['duration'])<=86400)
  33     assert not r['tracks'] or isinstance(json.loads(r['tracks']),list)
  34 
  35 def pair(r):return tuple(sorted((r['id1'],r['id2'])))
  36 candidates={pair(r) for r in csv.DictReader((out/'blocking/candidates.csv').open())}
  37 scored={pair(r):r for r in csv.DictReader((out/'matching/scored_pairs.csv').open())}
  38 assert candidates==set(scored)
  39 assert all(native[a]!=native[b] for a,b in candidates)
  40 correspondences=list(csv.DictReader((out/'correspondences.csv').open()))
  41 assert len({pair(r) for r in correspondences})==len(correspondences)
  42 for r in correspondences:
  43     assert pair(r) in candidates
  44     assert scored[pair(r)]['decision']=='1'
  45     assert scored[pair(r)]['score']==r['score']
  46     assert cluster_of[r['id1']]==cluster_of[r['id2']]
  47 print('Additional invariants passed:',len(native),'source records;',len(candidates),'unique scored candidates;',len(fused),'entities.')
<<<END FILE work/validate.py>>>
<<<FILE work/report.md (22 lines)>>>
   1 # Music release integration
   2 
   3 ## Schema matching
   4 Source metadata and observed CSV values establish the column mappings. The mapping includes each native record identifier and all available target attributes. No external records or reference labels are used.
   5 
   6 ## Normalization
   7 Retain native record ids exactly. Repair Unicode mojibake, normalize whitespace, remove Discogs numeric artist disambiguators and MusicBrainz retrieval-only title suffixes. Reorder MusicBrainz sort-name artists and remove dangling `feat.` artifacts. Strip Last.fm promotional and `Album:` prefixes and redundant artist-title prefixes. Expand abbreviated Last.fm artists only where the supplied catalogues contain a unique compatible full artist key under the exact normalized title. Normalize country aliases to full names and source genres to the supplied top-level Genre Name taxonomy (the first listed source genre is primary). Parse Python-list track strings into JSON arrays, preserving title order. Treat zero durations and empty lists as missing. Convert durations to integer seconds. Represent partial dates by the first day of the available period; these are imputations rather than independently verified days. All normalization outputs contain every source record.
   8 
   9 ## Blocking
  10 Union exact normalized title blocks, exact artist blocks, pairs sharing at least two informative track names, and top-12 character-TFIDF neighbors from each other source. Ignore generic tracks and oversized artist/track blocks; retain title retrieval to avoid losing those records. No candidate samples are substituted for the full set. Saved candidate indices and feature arrays are deterministic intermediate artifacts in source row order.
  11 
  12 ## Matching
  13 The matcher combines title character and token similarity, artist similarity with initial-expansion and component-credit compatibility, track intersection/Jaccard/coverage and count balance, duration differences, date/year agreement, and country agreement. For plausibly related candidates, a one-to-one fuzzy alignment of track names handles spelling, reordered tokens, and boilerplate remaster/album-version suffixes; it preserves distinctions between live, remix, instrumental and other versions. Country, year, duration and track contradictions reduce confidence. Explicit edition descriptors and conflicting volume numbers receive penalties; date conflicts receive extra weight between the two issue-bearing catalogues. Every candidate receives a score and a threshold decision at 0.85 before clustering. Scores preserve fine ranking rather than clipping all strong matches to a common maximum. They are heuristic evidence scores, not externally calibrated probabilities.
  14 
  15 ## Clustering
  16 First resolve Discogs–MusicBrainz issues in descending score order, then attach Last.fm records using combined scores to the catalogued members. Greedy assignment enforces at most one record from each source per entity, protecting different issues with identical album titles from indiscriminate transitive merging. All directly scored, threshold-positive edges internal to the final assignments are accepted and submitted (including supported triangles), not unscored or threshold-negative closure pairs. Unmatched records remain singletons.
  17 
  18 ## Fusion
  19 Resolve fields independently. Prefer MusicBrainz for descriptive fields, tracklists and durations; prefer Discogs for labels and genre. Duration agreement among members overrides source preference. Prefer dates more precise than a January 1 default, then MusicBrainz. Retain the chosen member's full tracklist rather than combining incompatible editions. Each fused field has member provenance.
  20 
  21 ## Validation and limitations
  22 No labeled data or independent evaluator is available, so accuracy cannot be measured internally. Source profiling and direct inspection guide the rules. The supplied sources contain 22,627 Discogs, 4,763 MusicBrainz and 9,865 Last.fm records. Last.fm has 5,263 empty tracklists and 5,230 missing duration cells; MusicBrainz has 487 zero durations and Discogs has 9,734. Manual audits sampled accepted pairs, weakest accepted pairs, high-scoring unmatched alternatives, and competing issues under a shared artist/title. These are qualitative engineering inspections, not independent accuracy estimates. They motivated unsaturated ranking, track-version checks and stronger issue-date conflict handling. Duration disagreements remain especially hard: MusicBrainz sometimes appears to have a partial multi-disc total, while Last.fm frequently has partial tracklists. The contract checker validates formats and internal joins only. Last.fm records with no tracklist or issue information are inherently ambiguous; release dates and countries can conflict across sources. One-record-per-source assignment is a conservative assumption rather than evidence that within-source duplicates are impossible. The GPU was detected but is not needed for this CPU sparse-retrieval pipeline. Rebuild uses only local scripts and cached intermediates, with no network or training.
<<<END FILE work/report.md>>>
<<<FILE submission/report.md (40 lines)>>>
   1 # Music release integration
   2 
   3 ## Schema matching
   4 Source metadata and observed CSV values establish the column mappings. The mapping includes each native record identifier and all available target attributes. No external records or reference labels are used.
   5 
   6 ## Normalization
   7 Retain native record ids exactly. Repair Unicode mojibake, normalize whitespace, remove Discogs numeric artist disambiguators and MusicBrainz retrieval-only title suffixes. Reorder MusicBrainz sort-name artists and remove dangling `feat.` artifacts. Strip Last.fm promotional and `Album:` prefixes and redundant artist-title prefixes. Expand abbreviated Last.fm artists only where the supplied catalogues contain a unique compatible full artist key under the exact normalized title. Normalize country aliases to full names and source genres to the supplied top-level Genre Name taxonomy (the first listed source genre is primary). Parse Python-list track strings into JSON arrays, preserving title order. Treat zero durations and empty lists as missing. Convert durations to integer seconds. Represent partial dates by the first day of the available period; these are imputations rather than independently verified days. All normalization outputs contain every source record.
   8 
   9 ## Blocking
  10 Union exact normalized title blocks, exact artist blocks, pairs sharing at least two informative track names, and top-12 character-TFIDF neighbors from each other source. Ignore generic tracks and oversized artist/track blocks; retain title retrieval to avoid losing those records. No candidate samples are substituted for the full set. Saved candidate indices and feature arrays are deterministic intermediate artifacts in source row order.
  11 
  12 ## Matching
  13 The matcher combines title character and token similarity, artist similarity with initial-expansion and component-credit compatibility, track intersection/Jaccard/coverage and count balance, duration differences, date/year agreement, and country agreement. For plausibly related candidates, a one-to-one fuzzy alignment of track names handles spelling, reordered tokens, and boilerplate remaster/album-version suffixes; it preserves distinctions between live, remix, instrumental and other versions. Country, year, duration and track contradictions reduce confidence. Explicit edition descriptors and conflicting volume numbers receive penalties; date conflicts receive extra weight between the two issue-bearing catalogues. Every candidate receives a score and a threshold decision at 0.85 before clustering. Scores preserve fine ranking rather than clipping all strong matches to a common maximum. They are heuristic evidence scores, not externally calibrated probabilities.
  14 
  15 ## Clustering
  16 First resolve Discogs–MusicBrainz issues in descending score order, then attach Last.fm records using combined scores to the catalogued members. Greedy assignment enforces at most one record from each source per entity, protecting different issues with identical album titles from indiscriminate transitive merging. All directly scored, threshold-positive edges internal to the final assignments are accepted and submitted (including supported triangles), not unscored or threshold-negative closure pairs. Unmatched records remain singletons.
  17 
  18 ## Fusion
  19 Resolve fields independently. Prefer MusicBrainz for descriptive fields, tracklists and durations; prefer Discogs for labels and genre. Duration agreement among members overrides source preference. Prefer dates more precise than a January 1 default, then MusicBrainz. Retain the chosen member's full tracklist rather than combining incompatible editions. Each fused field has member provenance.
  20 
  21 ## Validation and limitations
  22 No labeled data or independent evaluator is available, so accuracy cannot be measured internally. Source profiling and direct inspection guide the rules. The supplied sources contain 22,627 Discogs, 4,763 MusicBrainz and 9,865 Last.fm records. Last.fm has 5,263 empty tracklists and 5,230 missing duration cells; MusicBrainz has 487 zero durations and Discogs has 9,734. Manual audits sampled accepted pairs, weakest accepted pairs, high-scoring unmatched alternatives, and competing issues under a shared artist/title. These are qualitative engineering inspections, not independent accuracy estimates. They motivated unsaturated ranking, track-version checks and stronger issue-date conflict handling. Duration disagreements remain especially hard: MusicBrainz sometimes appears to have a partial multi-disc total, while Last.fm frequently has partial tracklists. The contract checker validates formats and internal joins only. Last.fm records with no tracklist or issue information are inherently ambiguous; release dates and countries can conflict across sources. One-record-per-source assignment is a conservative assumption rather than evidence that within-source duplicates are impossible. The GPU was detected but is not needed for this CPU sparse-retrieval pipeline. Rebuild uses only local scripts and cached intermediates, with no network or training.
  23 
  24 
  25 ## Final run counts
  26 
  27 ```json
  28 {
  29   "records": 37255,
  30   "candidates": 713313,
  31   "decisions": 11664,
  32   "accepted_edges": 9313,
  33   "entities": 29562,
  34   "cluster_sizes": {
  35     "3": 1662,
  36     "2": 4369,
  37     "1": 23531
  38   }
  39 }
  40 ```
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
  11 musicbrainz,Attribute_1,music_release,id,1.0
  12 musicbrainz,Attribute_2,music_release,name,1.0
  13 musicbrainz,Attribute_3,music_release,artist,1.0
  14 musicbrainz,Attribute_4,music_release,release-date,1.0
  15 musicbrainz,Attribute_5,music_release,release-country,1.0
  16 musicbrainz,Attribute_6,music_release,duration,1.0
  17 musicbrainz,Attribute_9,music_release,tracks,1.0
  18 lastfm,item_code,music_release,id,1.0
  19 lastfm,album_title,music_release,name,1.0
  20 lastfm,band,music_release,artist,1.0
  21 lastfm,album_length,music_release,duration,1.0
  22 lastfm,tracks_track-name,music_release,tracks,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/final_hashes.json (13 lines)>>>
   1 {
   2   "membership.csv": "bbbad9a9dbf724db23fede7febbbc4c8d7a56b263a795116f4b09e04f935e479",
   3   "report.md": "f40f60e3a3919378f04f2142b99a9e1d1b2b8d4502164155e90cf276ca7a426b",
   4   "correspondences.csv": "fade57eee0a6b30682ac4ae71e053961bf71770702c975b543b93906d373ae64",
   5   "sm_mapping.csv": "9a625c005c55b18f6d3309da3b3e43b943b131e4f0a3a2644ce2bcb41d09cc48",
   6   "fused.csv": "682fec88422718e3da13d2d6d3af2c6621483356116aea44375c240a4ad36481",
   7   "matching/scored_pairs.csv": "cf942358890d15a1d42b7c50480834801ecd731f0eb8e42f82fa8f2aab0fb1b5",
   8   "normalization/musicbrainz.csv": "024c02c94860cd292f2d5e6c4f04df6569fab6710d87a29846622cc846dccad6",
   9   "normalization/discogs.csv": "8f5f12313bc24a0937d2e58c3007e5b1d63fa3047d696d65c49da4dca5902a26",
  10   "normalization/lastfm.csv": "2d582edfdfd41c3af63abc4dfac45add1ed806ce24152f3bcac0c15705d7c805",
  11   "fusion/provenance.csv": "31a131d49806649bd90ae5fbd2750ca4b6664f096a32c38b63b8b51ea067912c",
  12   "blocking/candidates.csv": "58e08bf2e0177ec61672fd2e5eab682748dedcaba6bb78b6fc7d6ab1d7f07a47"
  13 }
<<<END FILE work/final_hashes.json>>>
<<<FILE work/stats.json (12 lines)>>>
   1 {
   2   "records": 37255,
   3   "candidates": 713313,
   4   "decisions": 11664,
   5   "accepted_edges": 9313,
   6   "entities": 29562,
   7   "cluster_sizes": {
   8     "3": 1662,
   9     "2": 4369,
  10     "1": 23531
  11   }
  12 }
<<<END FILE work/stats.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 20,091,984 bytes; CSV, 713,313 data rows; header: id1,id2
submission/correspondences.csv: 327,270 bytes; CSV, 9,313 data rows; header: id1,id2,score
submission/fused.csv: 9,583,411 bytes; CSV, 29,562 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 9,971,693 bytes; CSV, 221,411 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 27,555,193 bytes; CSV, 713,313 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,680,513 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 8,160,900 bytes; CSV, 22,627 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,688,247 bytes; CSV, 9,865 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,605,940 bytes; CSV, 4,763 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/alternatives.txt: 15,407 bytes; text, 188 lines
work/audit.txt: 81,415 bytes; text, 1,091 lines
work/candidates.npz: 1,884,910 bytes; binary (.npz), not opened
work/candidates_final.npz: 1,886,765 bytes; binary (.npz), not opened
work/candidates_v2.npz: 1,886,071 bytes; binary (.npz), not opened
work/candidates_v3.npz: 1,886,765 bytes; binary (.npz), not opened
work/features.npz: 8,343,258 bytes; binary (.npz), not opened
work/features_final.npz: 8,238,830 bytes; binary (.npz), not opened
work/features_v2.npz: 8,262,148 bytes; binary (.npz), not opened
work/features_v3.npz: 8,238,828 bytes; binary (.npz), not opened
work/review.txt: 56,856 bytes; text, 706 lines