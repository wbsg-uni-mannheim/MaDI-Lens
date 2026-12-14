The files of workspace/work/ and workspace/submission/ as the run left them (33 files; pylibs/, bin/ and __pycache__/ left out). 19 files follow in full, each line with its number; then one line of facts per other file (14).
<<<FILE work/rebuild.sh (6 lines)>>>
   1 #!/bin/sh
   2 set -eu
   3 ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
   4 cd "$ROOT"
   5 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
   6 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/diagnose.py (48 lines)>>>
   1 import sys, csv, json, collections, random, importlib.util
   2 from pathlib import Path
   3 ROOT=Path(__file__).resolve().parents[1]
   4 spec=importlib.util.spec_from_file_location('pipe',ROOT/'work/pipeline.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
   5 rs=[]
   6 for src in p.SOURCES:
   7  for r in csv.DictReader(open(ROOT/f'submission/normalization/{src}.csv')):
   8   r.pop('record_id');r['authors']=json.loads(r['authors']) if r['authors'] else [];r['_source']=src;rs.append(r)
   9 p.prepare(rs);ix={r['id']:r for r in rs}
  10 cs=collections.defaultdict(list)
  11 for r in csv.DictReader(open(ROOT/'submission/membership.csv')):cs[r['cluster_id']].append(r['record_id'])
  12 cluster={r:c for c,ids in cs.items() for r in ids}
  13 print('SIZES',collections.Counter(map(len,cs.values())))
  14 for a in p.ATTRS:
  15  agree=collections.Counter();examples=[]
  16  for ids in cs.values():
  17   rr=[ix[r] for r in ids]
  18   for x,y in __import__('itertools').combinations(rr,2):
  19    if not x[a] or not y[a]:continue
  20    if a=='authors': xx=set(map(p.words,x[a]));yy=set(map(p.words,y[a]))
  21    else:xx=p.words(x[a]);yy=p.words(y[a])
  22    key=(x['_source'],y['_source'],xx==yy)
  23    agree[key]+=1
  24  print('AGREEMENT',a,dict(agree))
  25 random.seed(8)
  26 low=[];rejected=[];singlebest={};paircounts=collections.Counter()
  27 for row in csv.DictReader(open(ROOT/'submission/matching/scored_pairs.csv')):
  28  a,b=ix[row['id1']],ix[row['id2']];score=float(row['score'])
  29  if row['decision']=='1':
  30   paircounts[a['_source'],b['_source']]+=1
  31   f=p.feature(a,b)
  32   if f['tr']<.85 or (f['jr']>=0 and f['jr']<.35) or len(f['ne'])>=3:low.append((a['id'],b['id'],f))
  33  elif score>.7 and cluster[a['id']]!=cluster[b['id']]:
  34   f=p.feature(a,b)
  35   if f['au']>.7:rejected.append((a['id'],b['id'],f))
  36  for x,y in [(a,b),(b,a)]:
  37   if len(cs[cluster[x['id']]])==1 and score>singlebest.get(x['id'],(-1,None))[0]:singlebest[x['id']]=(score,y['id'])
  38 print('PAIRCOUNTS',paircounts)
  39 def show(a,b,f):
  40  print('\nPAIR',a,b,f)
  41  for r in [ix[a],ix[b]]:print({k:v for k,v in r.items() if not k.startswith('_')})
  42 print('\nLOW ACCEPT',len(low))
  43 for a,b,f in random.sample(low,min(65,len(low))):show(a,b,f)
  44 print('\nHIGH REJECT',len(rejected))
  45 for a,b,f in random.sample(rejected,min(65,len(rejected))):show(a,b,f)
  46 print('\nSINGLETON BEST',len(singlebest))
  47 for a,(s,b) in sorted(singlebest.items(),key=lambda v:-v[1][0])[:70]:show(a,b,p.feature(ix[a],ix[b]))
  48 json.dump({'low':low,'rejected':rejected,'singlebest':singlebest},open(ROOT/'work/diagnostics.json','w'))
<<<END FILE work/diagnose.py>>>
<<<FILE work/final_verify.py (38 lines)>>>
   1 #!/usr/bin/env python3
   2 """Verify the final export and byte-for-byte regeneration."""
   3 import hashlib,json,subprocess,time
   4 from pathlib import Path
   5 ROOT=Path(__file__).resolve().parents[1]
   6 PY='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
   7 for attempt in range(120):
   8  p=ROOT/'work/final_sanity.log'
   9  txt=p.read_text() if p.exists() else ''
  10  if 'DISAGREEMENT' in txt:raise RuntimeError(txt)
  11  if 'Full structural audit passed:' in txt:
  12   print(txt,flush=True);break
  13  rp=ROOT/'work/final_run.log'
  14  if rp.exists() and 'Traceback (most recent call last)' in rp.read_text():raise RuntimeError(rp.read_text())
  15  time.sleep(5)
  16 else:raise TimeoutError('Final build did not finish within ten minutes')
  17 subprocess.run([PY,'-I',str(ROOT/'work/value_audit.py')],check=True,cwd=ROOT)
  18 def hashes():
  19  out={}
  20  for p in sorted((ROOT/'submission').rglob('*')):
  21   if p.is_file():
  22    assert not p.name.endswith('.tmp'),p
  23    h=hashlib.sha256()
  24    with p.open('rb') as f:
  25     for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
  26    out[str(p.relative_to(ROOT/'submission'))]=h.hexdigest()
  27  return out
  28 before=hashes()
  29 (ROOT/'work/final_hashes.json').write_text(json.dumps(before,indent=2))
  30 print('Rebuilding to test byte-for-byte reproducibility of',len(before),'submission files.',flush=True)
  31 with (ROOT/'work/repro_run.log').open('w') as f:
  32  subprocess.run([str(ROOT/'work/rebuild.sh')],check=True,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
  33 after=hashes()
  34 assert before==after,[(p,before.get(p),after.get(p)) for p in before.keys()|after.keys() if before.get(p)!=after.get(p)]
  35 print('REPRODUCIBILITY PASSED: all submission files regenerated byte-for-byte.',flush=True)
  36 subprocess.run([PY,'-I',str(ROOT/'work/sanity_check.py')],check=True,cwd=ROOT)
  37 subprocess.run([PY,'-I',str(ROOT/'scripts/self_check.py')],check=True,cwd=ROOT)
  38 print('FINAL VERIFICATION PASSED',flush=True)
<<<END FILE work/final_verify.py>>>
<<<FILE work/pipeline.py (361 lines)>>>
   1 #!/usr/bin/env python3
   2 """Deterministic, workspace-only scholarly publication integration."""
   3 import os
   4 os.environ.setdefault('OMP_NUM_THREADS', '8')
   5 os.environ.setdefault('OPENBLAS_NUM_THREADS', '8')
   6 import sys
   7 from pathlib import Path
   8 ROOT = Path(__file__).resolve().parents[1]
   9 sys.path.append(str(ROOT / 'work/pylibs'))
  10 import csv, json, re, html, unicodedata, collections, itertools, math, time
  11 import numpy as np
  12 from unidecode import unidecode
  13 from rapidfuzz import fuzz
  14 from sklearn.feature_extraction.text import TfidfVectorizer
  15 from sparse_dot_topn import sp_matmul_topn
  16 
  17 OUT = ROOT / 'submission'
  18 ATTRS = list(json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties'])
  19 MAP = {
  20  'crossref': ['id','work_type','title_text','contributor_names','issued_year','container_title','volume_id','issue_id','page_first','page_last','reference_total','cited_total'],
  21  'dblp': ['id','entry_type','publication_title','author_list','pub_year','venue_name','volume_no','issue_no','page_start','page_finish',None,None],
  22  'open_alex': ['id','work_kind','display_title','authors_list','year_published','source_name','volume_tag','issue_tag','start_page','end_page','refs_count','citations_count']
  23 }
  24 SOURCES = list(MAP)
  25 DASHES = str.maketrans({c:'-' for c in '‐‑‒–—−'})
  26 
  27 def log(*args): print(time.strftime('%H:%M:%S'),*args,flush=True)
  28 
  29 def write_csv(name, header, rows):
  30  p=OUT/name; p.parent.mkdir(parents=True,exist_ok=True)
  31  tmp=p.with_name(p.name+'.tmp')
  32  with tmp.open('w',newline='') as f:
  33   w=csv.writer(f); w.writerow(header); w.writerows(rows)
  34  os.replace(tmp,p)
  35 
  36 def clean(x):
  37  if x is None:return ''
  38  x=html.unescape(str(x))
  39  # Inline styling must not concatenate surrounding prose words.
  40  x=re.sub(r'(?<=\w)</?(?:i|b|em|strong|scp)(?:\s[^>]*)?>(?=\w)',' ',x)
  41  x=re.sub(r'</?[A-Za-z][^>]*>','',x)
  42  x=re.sub(r'</?[A-Za-z][^>]*$','',x)
  43  x=unicodedata.normalize('NFKC',x).translate(DASHES)
  44  x=re.sub(r'\s+',' ',x).strip()
  45  return '' if x.casefold() in {'none','null','nan','n/a'} else x
  46 
  47 def words(x): return re.sub(r'[^a-z0-9]+',' ',unidecode(x).lower()).strip()
  48 def compact(x):return words(x).replace(' ','')
  49 
  50 def normalize(src,r):
  51  n={a:clean(r.get(k)) if k else '' for a,k in zip(ATTRS,MAP[src])}
  52  a=r.get(MAP[src][3]) or []
  53  if isinstance(a,str): a=[a]
  54  a=[re.sub(r'\s+\d{4}$','',clean(s)).strip() for s in a]
  55  n['authors']=[s for s in a if s]
  56  # DBLP appends a bibliographic terminating period, unlike the other sources.
  57  if src=='dblp' and n['title'].endswith('.') and not n['title'].endswith('...'):
  58   n['title']=n['title'][:-1]
  59  n['type']={'journal-article':'article','proceedings-article':'inproceedings','book-section':'incollection'}.get(n['type'],n['type'])
  60  for k in ['publication_year','referenced_works_count','cited_by_count']:
  61   if n[k]:
  62    try:n[k]=str(int(float(n[k])))
  63    except ValueError:n[k]=''
  64  n['_match_year']=int(n['publication_year']) if n['publication_year'] else 0
  65  if n['_match_year'] and not 2018<=n['_match_year']<=2020:n['publication_year']=''
  66  for k in ['volume','issue','first_page','last_page']:
  67   n[k]=re.sub(r'^(\d+)\.0$',r'\1',n[k])
  68  for k in ['first_page','last_page']:
  69   n[k]=n[k].lstrip('#').replace(':','-')
  70  return n
  71 
  72 def serial(x):return (json.dumps(x,ensure_ascii=False) if x else '') if isinstance(x,list) else x
  73 
  74 def load():
  75  records=[]; spans={}
  76  for s in SOURCES:
  77   start=len(records)
  78   with (ROOT/f'task/input/data/{s}.jsonl').open() as f:
  79    for line in f:
  80     r=normalize(s,json.loads(line));r['_source']=s; records.append(r)
  81   spans[s]=(start,len(records))
  82   write_csv(Path('normalization')/(s+'.csv'),['record_id']+ATTRS,([r['id']]+[serial(r[a]) for a in ATTRS] for r in records[start:]))
  83  write_csv(Path('sm_mapping.csv'),['source_dataset','source_column','target_dataset','target_column','score'],([s,k,'papers',a,1] for s in SOURCES for a,k in zip(ATTRS,MAP[s]) if k))
  84  return records,spans
  85 
  86 def prepare(rs):
  87  for r in rs:
  88   r['_title']=words(r['title']);r['_compact']=compact(r['title']);r['_tokens']=set(r['_title'].split())
  89   r['_authors']=[words(a) for a in r['authors']]
  90   r['_surnames']=[a.split()[-1] for a in r['_authors'] if a]
  91   r['_journal']=words(r['journal'])
  92   r['_year']=r.get('_match_year',int(r['publication_year']) if r['publication_year'] else 0)
  93   r['_main']=compact(r['title'].split(':')[0])
  94   r['_numbers']=set(re.findall(r'\d+',r['_title']))
  95   part=re.search(r'\bpart\s+(\d+|i{1,3}|iv|v)\b',r['_title'])
  96   r['_part']=part.group(1) if part else ''
  97   r['_asig']=tuple(sorted(' '.join(sorted(a.split())) for a in r['_authors']))
  98   j=r['_journal']
  99   serial=any(w in j for w in ['proceedings of the acm on','proceedings of acm on','proceedings of the vldb','proc acm','proc vldb'])
 100   r['_venue_kind']=('conference' if r['type']=='inproceedings' else 'journal' if serial or (r['_source']=='dblp' and j) else 'conference' if any(w in j for w in ['proceedings','conference','symposium','workshop']) else 'journal' if j else '')
 101  # Learn abbreviation equivalence from unambiguous exact-title anchors only.
 102  idx=collections.defaultdict(list)
 103  for i,r in enumerate(rs):
 104   if len(r['_compact'])>=35:idx[r['_compact']].append(i)
 105  votes=collections.defaultdict(collections.Counter)
 106  for ids in idx.values():
 107   counts=collections.Counter(rs[i]['_source'] for i in ids)
 108   if max(counts.values())>1:continue
 109   for i,j in itertools.combinations(ids,2):
 110    a,b=rs[i],rs[j]
 111    if a['_source']!='dblp':a,b=b,a
 112    if a['_source']!='dblp' or not a['_journal'] or not b['_journal']:continue
 113    if abs(a['_year']-b['_year'])>2:continue
 114    votes[a['_journal']][b['_journal']]+=1
 115  aliases={}
 116  for j,c in votes.items():
 117   key,n=c.most_common(1)[0]
 118   if n>=2 and n/sum(c.values())>=.8:aliases[j]=key
 119  for r in rs:
 120   if r['_source']=='dblp':r['_journal']=aliases.get(r['_journal'],r['_journal'])
 121  acount=collections.Counter((r['_source'],r['_year'],r['_asig']) for r in rs)
 122  for r in rs:r['_author_occurrences']=acount[r['_source'],r['_year'],r['_asig']]
 123  log('learned venue abbreviations',len(aliases))
 124 
 125 def blocking(rs,spans):
 126  pairs=set()
 127  def add(a,b):
 128   if rs[a]['_source']!=rs[b]['_source']:
 129    pairs.add((min(a,b),max(a,b)))
 130  def block(keys,maxsize=100):
 131   idx=collections.defaultdict(list)
 132   for i,r in enumerate(rs):
 133    for k in set(keys(r)):
 134     if k:idx[k].append(i)
 135   ct=0
 136   for ids in idx.values():
 137    if 1<len(ids)<=maxsize:
 138     for a,b in itertools.combinations(ids,2):add(a,b)
 139   log('block',len(idx),'pairs',len(pairs))
 140  block(lambda r:[r['_compact']] if r['_compact'] else [],200)
 141  block(lambda r:[r['_compact'][:32]] if len(r['_compact'])>=32 else [],100)
 142  block(lambda r:[tuple(sorted(r['_surnames']))] if len(r['_surnames'])>=2 else [],90)
 143  block(lambda r:[(a,r['_year']+d) for a in r['_authors'][:2] if len(a)>5 for d in [0,1]],150)
 144  block(lambda r:[(a.split()[-1],a[0],r['_year']+d) for a in r['_authors'][:2] if len(a)>5 for d in [0,1]],150)
 145  block(lambda r:[(r['_journal'],r['volume'],r['first_page'])] if r['_journal'] and r['volume'] and r['first_page'] and r['first_page']!='1' else [],60)
 146  # Bidirectional top-k word retrieval recovers subtitles, missing words and markup damage.
 147  vec=TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True,dtype=np.float32,token_pattern=r'(?u)\b\w+\b')
 148  x=vec.fit_transform([r['_title'] for r in rs])
 149  for a,b in itertools.combinations(SOURCES,2):
 150   a0,a1=spans[a];b0,b1=spans[b]
 151   for st,en,ot,oe in [(a0,a1,b0,b1),(b0,b1,a0,a1)]:
 152    sim=sp_matmul_topn(x[st:en],x[ot:oe].T.tocsr(),top_n=6,threshold=.12,sort=True,n_threads=8)
 153    for i in range(en-st):
 154     for j in sim.indices[sim.indptr[i]:sim.indptr[i+1]]:add(st+i,ot+int(j))
 155   log('tfidf',a,b,'pairs',len(pairs))
 156  pairs=sorted(pairs)
 157  write_csv(Path('blocking/candidates.csv'),['id1','id2'],((rs[i]['id'],rs[j]['id']) for i,j in pairs))
 158  return pairs
 159 
 160 def author_similarity(a,b):
 161  aa=a['_authors'];bb=b['_authors']
 162  if not aa or not bb:return -1
 163  # Surname + compatible given initial handles initials, accents and name ordering.
 164  def ns(x,y):
 165   if x==y:return 1.
 166   xx=x.split(); yy=y.split()
 167   if not xx or not yy:return 0.
 168   if sorted(xx)==sorted(yy):return 1.
 169   if xx[-1]==yy[-1]:
 170    if xx[0][0]==yy[0][0]:return .95
 171    if xx[0] in yy or yy[0] in xx:return .85
 172    return .7
 173   return .8 if fuzz.ratio(x,y)>88 else 0.
 174  if len(aa)>len(bb):aa,bb=bb,aa
 175  vals=[max(ns(x,y) for y in bb) for x in aa]
 176  # Lower weight on long-list omissions, while penalizing one-name collisions.
 177  return sum(vals)/len(aa) * (.75+.25*len(aa)/len(bb))
 178 
 179 def feature(a,b):
 180  t1=a['_title'];t2=b['_title']; c1=a['_compact'];c2=b['_compact']
 181  exact=bool(c1 and c1==c2)
 182  tr=fuzz.ratio(t1,t2)/100 if t1 and t2 else 0.
 183  ts=fuzz.token_set_ratio(t1,t2)/100 if t1 and t2 else 0.
 184  short=min(len(c1),len(c2));long=max(len(c1),len(c2))
 185  prefix=bool(short>=12 and (c1.startswith(c2) or c2.startswith(c1)))
 186  au=author_similarity(a,b)
 187  yd=abs(a['_year']-b['_year'])
 188  j1=a['_journal'];j2=b['_journal'];jr=fuzz.ratio(j1,j2)/100 if j1 and j2 else -1
 189  eq=[];ne=[]
 190  for k in ['volume','issue','first_page','last_page']:
 191   if a[k] and b[k]:(eq if a[k]==b[k] else ne).append(k)
 192  main=bool(len(a['_main'])>=3 and a['_main']==b['_main'] and (c1==a['_main'] or c2==b['_main']))
 193  return dict(exact=exact,tr=tr,ts=ts,short=short,long=long,prefix=prefix,main=main,au=au,yd=yd,jr=jr,eq=eq,ne=ne)
 194 
 195 def hard_conflict(a,b,f):
 196  if f['jr']>=0 and f['jr']<.5:return True
 197  eq,ne=f['eq'],f['ne']
 198  if 'volume' in ne and not ('first_page' in eq and 'last_page' in eq):return True
 199  if 'first_page' in ne and 'last_page' in ne:
 200   local=False
 201   if 'dblp' in {a['_source'],b['_source']} and not a['journal'] and not b['journal']:
 202    try:local=(int(a['last_page'])-int(a['first_page'])==int(b['last_page'])-int(b['first_page']))
 203    except ValueError:pass
 204   if not local:return True
 205  ka,kb=a['_venue_kind'],b['_venue_kind']
 206  if ka and kb and ka!=kb:return True
 207  if (a['type']=='erratum')!=(b['type']=='erratum'):return True
 208  if (a['type'] in {'preprint','posted-content'})!=(b['type'] in {'preprint','posted-content'}):return True
 209  return False
 210 
 211 def decide(a,b,f):
 212  ex,tr,ts,au=f['exact'],f['tr'],f['ts'],f['au']
 213  yd,jr,eq,ne=f['yd'],f['jr'],f['eq'],f['ne']
 214  title_missing=not a['_title'] or not b['_title']
 215  unique_authors=(a['_author_occurrences']==b['_author_occurrences']==1 and min(len(a['_authors']),len(b['_authors']))>=2)
 216  short_prefix=(f['short']>=3 and (a['_compact'].startswith(b['_compact']) or b['_compact'].startswith(a['_compact'])))
 217  if ex:
 218   if f['short']>=25:
 219    accept=not(au>=0 and au<.2) and yd<=2
 220   else:accept=au>=.65 and yd<=1
 221   score=.98 if accept else .6
 222  elif (short_prefix or title_missing) and unique_authors and au>=.97 and yd==0:
 223   accept=True;score=.86
 224  elif f['main'] and au>=.88 and yd<=1:
 225   accept=True;score=.94
 226  elif tr>=.93 and au>=.45 and yd<=2:
 227   accept=True;score=.95
 228  elif tr>=.85 and au>=.78 and yd<=2:
 229   accept=True;score=.92
 230  elif ts>=.96 and au>=.8 and f['short']>=18 and yd<=2:
 231   accept=True;score=.9
 232  elif f['prefix'] and au>=.8 and yd<=2:
 233   accept=True;score=.88
 234  elif tr>=.97 and f['short']>=35 and yd<=1 and (jr>.75 or len(eq)>=2 or au<0):
 235   accept=True;score=.9
 236  elif (title_missing or f['short']<12) and au>=.93 and yd<=1 and 'volume' in eq and jr>.9 and not ne:
 237   accept=True;score=.86
 238  elif (title_missing or f['short']<12) and au>=.95 and yd<=1 and len(eq)>=2 and jr>.65:
 239   accept=True;score=.83
 240  else:
 241   accept=False
 242   score=min(.79, .55*max(tr,ts*.9)+.27*max(0,au)+.08*(yd==0)+.05*max(0,jr))
 243  # Venue, pagination, type and numbered-title contradictions identify versions.
 244  veto=hard_conflict(a,b,f)
 245  # A numbered part, annual editorial or extended abstract is not the same work.
 246  if not ex and not f['prefix'] and not f['main'] and a['_numbers'] and b['_numbers'] and a['_numbers']!=b['_numbers'] and f['short']/max(1,f['long'])>.75:
 247   veto=True
 248  ext={'extended abstract','short paper','demo paper','demonstration','poster abstract','correction to','corrigendum','erratum'}
 249  if any((s in a['_title'])!=(s in b['_title']) for s in ext) and not f['main']:veto=True
 250  if not ex and not f['main'] and not f['prefix'] and tr<.97 and yd>0 and not ('volume' in eq and jr>.8):veto=True
 251  truncated_support=(short_prefix or title_missing) and unique_authors and au>=.97 and yd==0
 252  if not ex and not f['main'] and not f['prefix'] and tr<.93 and jr<0 and not eq and not truncated_support:veto=True
 253  if a['_part'] and b['_part'] and a['_part']!=b['_part']:veto=True
 254  if 'issue' in ne and not ex and not f['main'] and not f['prefix'] and tr<.97 and 'first_page' not in eq:
 255   ia,ib=a['issue'].lower(),b['issue'].lower()
 256   if ia!='supplement' and ib!='supplement' and not (ia in ib or ib in ia):veto=True
 257  if accept and veto:accept=False;score=.61
 258  if accept:
 259   # Continuous evidence breaks ties among repeated identical titles.
 260   strength=(.016*max(au,0)+.012*(yd==0)+.016*max(jr,0)+.006*len(eq)-.008*len(ne))
 261   strength+=.006*(a['_authors']==b['_authors'])
 262   base=.915 if ex else .895 if f['main'] else .885 if tr>=.93 else .865
 263   score=min(.999,base+strength)
 264  return score,int(accept)
 265 
 266 def matching(rs,pairs):
 267  accepted=[];scored=[]
 268  for n,(i,j) in enumerate(pairs):
 269   a,b=rs[i],rs[j]; f=feature(a,b);score,d=decide(a,b,f)
 270   scored.append((a['id'],b['id'],f'{score:.6f}',d))
 271   if d:accepted.append((score,i,j))
 272   if n%300000==0:log('scored',n,'accepted',len(accepted))
 273  write_csv(Path('matching/scored_pairs.csv'),['id1','id2','score','decision'],scored)
 274  return accepted
 275 
 276 def cluster(rs,accepted):
 277  parent=list(range(len(rs)));members={i:{rs[i]['_source']:i} for i in range(len(rs))}
 278  def find(i):
 279   while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 280   return i
 281  edges=[]; rejected=[]
 282  for score,i,j in sorted(accepted,key=lambda z:(-z[0],z[1],z[2])):
 283   ri,rj=find(i),find(j)
 284   if ri==rj:edges.append((i,j,score));continue
 285   if set(members[ri])&set(members[rj]):rejected.append((i,j,score));continue
 286   conflict=False
 287   for u in members[ri].values():
 288    for v in members[rj].values():
 289     if hard_conflict(rs[u],rs[v],feature(rs[u],rs[v])):conflict=True;break
 290    if conflict:break
 291   if conflict:rejected.append((i,j,score));continue
 292   parent[rj]=ri;members[ri].update(members.pop(rj));edges.append((i,j,score))
 293  clusters=collections.defaultdict(list)
 294  for i in range(len(rs)):clusters[find(i)].append(i)
 295  clusters=sorted(clusters.values(),key=lambda v:rs[min(v)]['id'])
 296  write_csv(Path('correspondences.csv'),['id1','id2','score'],((rs[i]['id'],rs[j]['id'],f'{s:.6f}') for i,j,s in sorted(edges)))
 297  log('clusters',len(clusters),'sizes',dict(collections.Counter(map(len,clusters))),'edges',len(edges),'conflicting edges',len(rejected))
 298  return clusters,rejected
 299 
 300 PREFER={
 301  'id':['crossref','dblp','open_alex'],
 302  'type':['dblp','crossref','open_alex'],
 303  'title':['crossref','open_alex','dblp'],
 304  'authors':['dblp','crossref','open_alex'],
 305  'publication_year':['dblp','crossref','open_alex'],
 306  'journal':['crossref','open_alex','dblp'],
 307  'volume':['crossref','dblp','open_alex'],
 308  'issue':['crossref','dblp','open_alex'],
 309  'first_page':['crossref','open_alex','dblp'],
 310  'last_page':['crossref','open_alex','dblp'],
 311  'referenced_works_count':['open_alex','crossref','dblp'],
 312  'cited_by_count':['open_alex','crossref','dblp']}
 313 
 314 def fuse(rs,clusters):
 315  fused=[];membership=[];prov=[]
 316  for ids in clusters:
 317   cid=rs[min(ids)]['id'];row={'_id':cid}
 318   for i in ids:membership.append([rs[i]['id'],rs[i]['_source'],cid])
 319   for a in ATTRS:
 320    options=[rs[i] for i in ids if rs[i][a]]
 321    options.sort(key=lambda r:PREFER[a].index(r['_source']))
 322    chosen=options[0] if options else None
 323    if chosen and a=='title':
 324     for r in options:
 325      if len(r['_compact'])>len(chosen['_compact'])*1.15 and r['_compact'].startswith(chosen['_compact']):chosen=r
 326    if chosen and a=='authors':
 327     for r in options:
 328      if len(r['authors'])>len(chosen['authors']) and author_similarity(chosen,r)>=.82:chosen=r
 329    if chosen and a in {'volume','issue','first_page','last_page'} and len(options)>=3:
 330     counts=collections.Counter(r[a] for r in options)
 331     val,n=counts.most_common(1)[0]
 332     if n>=2:chosen=next(r for r in options if r[a]==val)
 333    if chosen and a=='referenced_works_count' and chosen[a]=='0':
 334     chosen=next((r for r in options if int(r[a])>0),chosen)
 335    val=chosen[a] if chosen else ''
 336    row[a]=serial(val)
 337    if options:prov.append([cid,a,'|'.join(r['id'] for r in options if r[a]==val)])
 338   fused.append([row['_id']]+[row[a] for a in ATTRS])
 339  write_csv(Path('membership.csv'),['record_id','source','cluster_id'],membership)
 340  write_csv(Path('fused.csv'),['_id']+ATTRS,fused)
 341  write_csv(Path('fusion/provenance.csv'),['_id','attribute','record_ids'],prov)
 342 
 343 def main():
 344  rs,spans=load();log('normalized',len(rs));prepare(rs)
 345  pairs=blocking(rs,spans);accepted=matching(rs,pairs);clusters,rejected=cluster(rs,accepted);fuse(rs,clusters)
 346  stats={'records':len(rs),'source_counts':{s:b-a for s,(a,b) in spans.items()},'candidates':len(pairs),'pair_decisions':len(accepted),'clusters':len(clusters),'cluster_sizes':dict(collections.Counter(map(len,clusters))),'source_conflicts':len(rejected)}
 347  (ROOT/'work/stats.json').write_text(json.dumps(stats,indent=2))
 348  sizes=collections.Counter(map(len,clusters))
 349  summary='\n'.join([
 350   f"- Input records: **{len(rs):,}** (Crossref {stats['source_counts']['crossref']:,}; DBLP {stats['source_counts']['dblp']:,}; OpenAlex {stats['source_counts']['open_alex']:,}).",
 351   f"- Exported and scored candidates: **{len(pairs):,}**.",
 352   f"- Initial positive pair decisions: **{len(accepted):,}**.",
 353   f"- Accepted correspondence edges: **{len(accepted)-len(rejected):,}**; edges excluded by component constraints: **{len(rejected):,}**.",
 354   f"- Fused entities: **{len(clusters):,}** ({sizes[3]:,} three-source, {sizes[2]:,} two-source, {sizes[1]:,} singleton).",
 355   f"- Entities with no available member title: **{sum(not any(rs[i]['title'] for i in ids) for ids in clusters):,}**."
 356  ])
 357  report=(ROOT/'work/report.md').read_text().replace('{{RUN_STATISTICS}}',summary)
 358  tmp=OUT/'report.md.tmp';tmp.write_text(report);os.replace(tmp,OUT/'report.md')
 359  log('done',stats)
 360 
 361 if __name__=='__main__':main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/sanity_check.py (55 lines)>>>
   1 #!/usr/bin/env python3
   2 """Engineering checks against explicitly author-created source judgments."""
   3 import csv, json
   4 from pathlib import Path
   5 ROOT=Path(__file__).resolve().parents[1]
   6 labels=json.load(open(ROOT/'work/manual_sanity.json'))['pairs']
   7 wanted={frozenset((a,b)):(a,b,y,reason) for a,b,y,reason in labels}
   8 found={}
   9 for r in csv.DictReader(open(ROOT/'submission/matching/scored_pairs.csv')):
  10  key=frozenset((r['id1'],r['id2']))
  11  if key in wanted:found[key]=int(r['decision'])
  12 errors=[]
  13 for key,(a,b,y,reason) in wanted.items():
  14  if found.get(key)!=y:errors.append((a,b,y,found.get(key),reason))
  15 print(f'Author-created sanity decisions: {len(labels)-len(errors)}/{len(labels)} agree; these are not independent labels.')
  16 for e in errors:print('DISAGREEMENT',e)
  17 # Structural checks cover the full exports, not just sampled IDs.
  18 sources={};norm_ids=set()
  19 for src in ['crossref','dblp','open_alex']:
  20  rows=list(csv.DictReader(open(ROOT/f'submission/normalization/{src}.csv')))
  21  ids=[r['record_id'] for r in rows]
  22  native={json.loads(line)['id'] for line in open(ROOT/f'task/input/data/{src}.jsonl')}
  23  assert len(ids)==len(native) and set(ids)==native
  24  for rid in ids:sources[rid]=src
  25  norm_ids.update(ids)
  26 members=list(csv.DictReader(open(ROOT/'submission/membership.csv')))
  27 assert len(members)==len(norm_ids) and {r['record_id'] for r in members}==norm_ids
  28 bycluster={}
  29 for r in members:
  30  assert sources[r['record_id']]==r['source']
  31  bycluster.setdefault(r['cluster_id'],[]).append(r['source'])
  32 assert all(len(v)==len(set(v)) for v in bycluster.values())
  33 fused=list(csv.DictReader(open(ROOT/'submission/fused.csv')))
  34 assert len(fused)==len(bycluster) and {r['_id'] for r in fused}==set(bycluster)
  35 # All accepted edges must be actual scored positives, cross-source and intra-cluster.
  36 cluster={r['record_id']:r['cluster_id'] for r in members}
  37 edges={frozenset((r['id1'],r['id2'])) for r in csv.DictReader(open(ROOT/'submission/correspondences.csv'))}
  38 for key in edges:
  39  a,b=tuple(key);assert sources[a]!=sources[b] and cluster[a]==cluster[b]
  40 remaining=set(edges)
  41 scored_count=0
  42 with open(ROOT/'submission/blocking/candidates.csv') as bf, open(ROOT/'submission/matching/scored_pairs.csv') as sf:
  43  br=csv.DictReader(bf);sr=csv.DictReader(sf)
  44  from itertools import zip_longest
  45  for b,s in zip_longest(br,sr):
  46   assert b is not None and s is not None
  47   assert (b['id1'],b['id2'])==(s['id1'],s['id2'])
  48   assert sources[b['id1']]!=sources[b['id2']]
  49   key=frozenset((s['id1'],s['id2']))
  50   if key in remaining:
  51    assert s['decision']=='1';remaining.remove(key)
  52   scored_count+=1
  53 assert not remaining
  54 print('Full structural audit passed:',len(norm_ids),'records,',len(fused),'entities,',scored_count,'candidates,',len(edges),'accepted edges.')
  55 if errors:raise SystemExit(1)
<<<END FILE work/sanity_check.py>>>
<<<FILE work/value_audit.py (52 lines)>>>
   1 #!/usr/bin/env python3
   2 """Validate populated target values and trace every fused value to its members."""
   3 import csv,json,re,collections
   4 from pathlib import Path
   5 ROOT=Path(__file__).resolve().parents[1]
   6 props=json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties']
   7 attrs=list(props)
   8 missing=collections.Counter()
   9 def validate(r,where):
  10  for a,p in props.items():
  11   s=r[a]
  12   if not s:
  13    missing[where,a]+=1;continue
  14   if p['type']=='integer':
  15    assert re.fullmatch(r'-?\d+',s),(where,a,s)
  16    assert p['minimum']<=int(s)<=p['maximum'],(where,a,s)
  17   elif p['type']=='array':
  18    v=json.loads(s)
  19    assert isinstance(v,list) and p['minItems']<=len(v)<=p['maxItems'],(where,a,s)
  20    assert all(isinstance(n,str) and p['items']['minLength']<=len(n)<=p['items']['maxLength'] for n in v),(where,a,s)
  21   else:
  22    assert p.get('minLength',0)<=len(s)<=p.get('maxLength',10**10),(where,a,s)
  23    if 'enum' in p:assert s in p['enum'],(where,a,s)
  24    if 'pattern' in p:assert re.fullmatch(p['pattern'],s),(where,a,s)
  25 normalized={}
  26 for src in ['crossref','dblp','open_alex']:
  27  with open(ROOT/f'submission/normalization/{src}.csv') as f:
  28   dr=csv.DictReader(f);assert dr.fieldnames==['record_id']+attrs
  29   for r in dr:
  30    assert r['record_id']==r['id'];validate(r,src);normalized[r['record_id']]=r
  31 members=collections.defaultdict(set)
  32 for r in csv.DictReader(open(ROOT/'submission/membership.csv')):members[r['cluster_id']].add(r['record_id'])
  33 fused={}
  34 with open(ROOT/'submission/fused.csv') as f:
  35  dr=csv.DictReader(f);assert dr.fieldnames==['_id']+attrs
  36  for r in dr:
  37   validate(r,'fused');assert r['id']==r['_id'] and r['id'] in members[r['_id']]
  38   fused[r['_id']]=r
  39 expected={(cid,a) for cid,r in fused.items() for a in attrs if r[a]}
  40 seen=set()
  41 for r in csv.DictReader(open(ROOT/'submission/fusion/provenance.csv')):
  42  cid,a=r['_id'],r['attribute'];key=cid,a
  43  assert key not in seen and key in expected;seen.add(key)
  44  ids=r['record_ids'].split('|');assert ids and set(ids)<=members[cid]
  45  for rid in ids:assert normalized[rid][a]==fused[cid][a],(cid,a,rid)
  46 assert seen==expected
  47 for cid,r in fused.items():
  48  if not r['title']:assert not any(normalized[rid]['title'] for rid in members[cid])
  49 print('Populated target values passed type, enum, pattern, length and integer-domain checks.')
  50 print('Every nonempty fused value is exactly traceable to its normalized member provenance:',len(seen),'values.')
  51 print('Unavoidable all-member-missing fused titles:',missing['fused','title'])
  52 print('Fused missing values:',{a:missing['fused',a] for a in attrs})
<<<END FILE work/value_audit.py>>>
<<<FILE work/report.md (56 lines)>>>
   1 # Scholarly publication integration
   2 
   3 ## Scope and reproduction
   4 Only the three supplied source tables, their metadata, and the target schema were used. No independent labels, reference answers, external bibliographic data, or correctness evaluator were available. `work/rebuild.sh` rebuilds every submission file deterministically, without network calls or training, and runs the supplied contract checker. Dependencies needed beyond the supplied Python environment are saved locally in `work/pylibs/`. All output files are written to temporary names and atomically renamed. CUDA was checked and is available, but this pipeline uses CPU sparse retrieval and string comparisons; it does not need a GPU, embeddings, or a pretrained model.
   5 
   6 ## Final run statistics
   7 
   8 {{RUN_STATISTICS}}
   9 
  10 ## 1. Schema matching
  11 Explicit, metadata-supported mappings connect source IDs, publication types, titles, author arrays, years, venues, volumes, issues, and page endpoints to their target attributes. Reference and citation counts map from Crossref and OpenAlex only. The target label is consistently `papers`. Publisher, abstract, and topic columns have no target counterparts and are not mapped. Mapping confidences are 1 because the correspondences are explicit in the supplied metadata.
  12 
  13 ## 2. Normalization
  14 Every source record appears exactly once in its source normalization CSV, with its unmodified native ID in `record_id` and all target attributes in schema order. Authors remain ordered arrays, serialized as JSON; absent arrays and scalar values are empty cells. Text normalization decodes HTML entities, removes complete and trailing incomplete XML/HTML tags, avoids concatenating prose around inline styling, applies Unicode compatibility normalization, unifies typographic dashes, and trims/collapses whitespace. DBLP numeric author-disambiguation suffixes and its terminal bibliographic title period are removed. Source publication-type terminology is translated where necessary. Target integer attributes are serialized without decimal suffixes. The 11 Crossref years outside the target's 2018–2020 domain are withheld from fusion, rather than silently changed to another year; their original years remain available as matching evidence. Page locators preserve their meaningful components: a leading hash is removed and colon separators become hyphens to fit the target's locator syntax. Large numeric article locators are retained rather than mistaken for invalid page counts.
  15 
  16 For matching only, additional folded/transliterated title and author representations are constructed. Full venue names are learned for DBLP abbreviations using unambiguous long exact-title anchors. An alias must have at least two supporting observations and at least 80% of its abbreviation's votes. These feature aliases do not rewrite the normalized source values.
  17 
  18 ## 3. Blocking
  19 The full deduplicated candidate set is the union of these cross-source blocks:
  20 
  21 - compact normalized title equality;
  22 - a 32-character compact title prefix;
  23 - sorted author-surname signatures;
  24 - either of the first two normalized full author names and overlapping year windows;
  25 - either of the first two author surname/initial keys and overlapping year windows;
  26 - normalized venue, volume, and a nontrivial first page;
  27 - bidirectional top-six TF-IDF unigram/bigram title neighbors, with cosine similarity at least 0.12, for every source pair.
  28 
  29 Title-equality blocks are capped at 200 records; prefix blocks at 100; surname-list blocks at 90; name/year blocks at 150; and venue-coordinate blocks at 60. These bounds avoid common-name/title combinatorial expansion. Each record's top-six retrieval is performed separately against each other source, in both directions, and all retrieved pairs above threshold are exported, not sampled. Source row order and numeric ID proximity are not identity features.
  30 
  31 ## 4. Pair matching
  32 Every candidate is scored once. Evidence includes compact-title equality, character similarity, title-token containment, title-prefix and main-title/subtitle agreement, surname/initial-compatible author-list agreement, year distance, canonicalized venue similarity, and volume/issue/page agreements and contradictions. Informative exact titles need less supporting evidence than short generic titles. Acronym-only titles can match their expanded main-title/subtitle forms when author evidence is strong. Severely truncated or absent titles require strong bibliographic evidence or a highly agreeing, non-repeated author group in the same year.
  33 
  34 Publication-kind, venue, volume, and pagination contradictions veto otherwise plausible pairs. DBLP's local versus proceedings-wide pagination is allowed when page spans agree. Different numbered parts, annual editorial identifiers, errata, preprints versus final publications, and explicitly different publication forms receive additional safeguards. Year differences up to two years accommodate online versus print dating when other evidence supports identity. Scores are deterministic heuristic confidence indicators, not calibrated probabilities. Continuous bibliographic evidence breaks ties between repeated identical titles. All initial decisions are exported before clustering.
  35 
  36 ## 5. Entity resolution
  37 Initial positive edges are processed by descending confidence with deterministic tie breaking. A component may contain at most one record from each source. Every proposed component merge also checks all cross-component member pairs for hard bibliographic contradictions; an ambiguous bridging record cannot override known incompatible venues, publication kinds, or pagination. Edges violating these constraints are omitted from correspondences. Already-connected positive edges remain actual accepted edges; no extra pairs are invented by transitive closure. Unmatched records become singletons, and every input record has exactly one membership. The representative native ID is used as both the stable fused `_id` and target `id`.
  38 
  39 ## 6. Fusion and provenance
  40 All fused values come from normalized records in the entity. Default source preferences are:
  41 
  42 | Attribute | Preferred source, followed by fallbacks |
  43 |---|---|
  44 | type, authors, publication_year | DBLP; Crossref; OpenAlex |
  45 | title | Crossref; OpenAlex; DBLP |
  46 | journal | Crossref; OpenAlex; DBLP |
  47 | volume, issue | Crossref; DBLP; OpenAlex |
  48 | first_page, last_page | Crossref; OpenAlex; DBLP |
  49 | referenced_works_count, cited_by_count | OpenAlex; Crossref |
  50 
  51 A longer member title can replace a strict-prefix truncated title, restoring missing subtitles. A longer compatible author list can replace an incomplete preferred list. For volume, issue, and page endpoints, agreement by two of three populated sources overrides a conflicting preference. A positive reference count is preferred to an otherwise preferred zero when another member supplies one. Publication-year preferences intentionally favor the bibliographic publication year over an earlier indexing/online date; citation-count preferences favor OpenAlex's citation coverage. Optional provenance lists exactly the contributing member records agreeing with each selected value. Missing values remain empty rather than being fabricated, including titles where every member is missing its title.
  52 
  53 ## 7. Validation and limitations
  54 `python scripts/self_check.py` checks formats and joins, not benchmark correctness. `work/sanity_check.py` additionally checks complete source-ID coverage, uniqueness and source consistency of membership, one-record-per-source components, the entity/membership join, every candidate-to-score row, and every accepted edge's scored-positive status and cluster membership. Forty explicitly author-created source-pair judgments cover acronym expansions, missing subtitles, truncated markup, related but different papers, numbered parts, publication versions, and errata. These judgments are engineering regression tests, not independent ground truth and not an unbiased accuracy estimate.
  55 
  56 Diagnostics also inspect cluster sizes, source disagreements, lower-confidence positives, high-scoring negatives, and singleton candidates. No benchmark precision, recall, or fusion accuracy is claimed. Limitations include ambiguous repeated publications with no discriminating metadata, simultaneously missing identifying fields, author-list differences, unresolved source errors, changing citation snapshots, and online/print year conflicts. The one-record-per-source constraint can split genuine within-library duplicates. Blocking caps can omit exceptionally common-name/title combinations. Source preferences remain judgments where the supplied records conflict. Contract validity and reproducibility do not establish semantic correctness.
<<<END FILE work/report.md>>>
<<<FILE submission/report.md (61 lines)>>>
   1 # Scholarly publication integration
   2 
   3 ## Scope and reproduction
   4 Only the three supplied source tables, their metadata, and the target schema were used. No independent labels, reference answers, external bibliographic data, or correctness evaluator were available. `work/rebuild.sh` rebuilds every submission file deterministically, without network calls or training, and runs the supplied contract checker. Dependencies needed beyond the supplied Python environment are saved locally in `work/pylibs/`. All output files are written to temporary names and atomically renamed. CUDA was checked and is available, but this pipeline uses CPU sparse retrieval and string comparisons; it does not need a GPU, embeddings, or a pretrained model.
   5 
   6 ## Final run statistics
   7 
   8 - Input records: **182,059** (Crossref 60,749; DBLP 60,591; OpenAlex 60,719).
   9 - Exported and scored candidates: **4,098,117**.
  10 - Initial positive pair decisions: **154,615**.
  11 - Accepted correspondence edges: **154,176**; edges excluded by component constraints: **439**.
  12 - Fused entities: **77,123** (49,406 three-source, 6,124 two-source, 21,593 singleton).
  13 - Entities with no available member title: **40**.
  14 
  15 ## 1. Schema matching
  16 Explicit, metadata-supported mappings connect source IDs, publication types, titles, author arrays, years, venues, volumes, issues, and page endpoints to their target attributes. Reference and citation counts map from Crossref and OpenAlex only. The target label is consistently `papers`. Publisher, abstract, and topic columns have no target counterparts and are not mapped. Mapping confidences are 1 because the correspondences are explicit in the supplied metadata.
  17 
  18 ## 2. Normalization
  19 Every source record appears exactly once in its source normalization CSV, with its unmodified native ID in `record_id` and all target attributes in schema order. Authors remain ordered arrays, serialized as JSON; absent arrays and scalar values are empty cells. Text normalization decodes HTML entities, removes complete and trailing incomplete XML/HTML tags, avoids concatenating prose around inline styling, applies Unicode compatibility normalization, unifies typographic dashes, and trims/collapses whitespace. DBLP numeric author-disambiguation suffixes and its terminal bibliographic title period are removed. Source publication-type terminology is translated where necessary. Target integer attributes are serialized without decimal suffixes. The 11 Crossref years outside the target's 2018–2020 domain are withheld from fusion, rather than silently changed to another year; their original years remain available as matching evidence. Page locators preserve their meaningful components: a leading hash is removed and colon separators become hyphens to fit the target's locator syntax. Large numeric article locators are retained rather than mistaken for invalid page counts.
  20 
  21 For matching only, additional folded/transliterated title and author representations are constructed. Full venue names are learned for DBLP abbreviations using unambiguous long exact-title anchors. An alias must have at least two supporting observations and at least 80% of its abbreviation's votes. These feature aliases do not rewrite the normalized source values.
  22 
  23 ## 3. Blocking
  24 The full deduplicated candidate set is the union of these cross-source blocks:
  25 
  26 - compact normalized title equality;
  27 - a 32-character compact title prefix;
  28 - sorted author-surname signatures;
  29 - either of the first two normalized full author names and overlapping year windows;
  30 - either of the first two author surname/initial keys and overlapping year windows;
  31 - normalized venue, volume, and a nontrivial first page;
  32 - bidirectional top-six TF-IDF unigram/bigram title neighbors, with cosine similarity at least 0.12, for every source pair.
  33 
  34 Title-equality blocks are capped at 200 records; prefix blocks at 100; surname-list blocks at 90; name/year blocks at 150; and venue-coordinate blocks at 60. These bounds avoid common-name/title combinatorial expansion. Each record's top-six retrieval is performed separately against each other source, in both directions, and all retrieved pairs above threshold are exported, not sampled. Source row order and numeric ID proximity are not identity features.
  35 
  36 ## 4. Pair matching
  37 Every candidate is scored once. Evidence includes compact-title equality, character similarity, title-token containment, title-prefix and main-title/subtitle agreement, surname/initial-compatible author-list agreement, year distance, canonicalized venue similarity, and volume/issue/page agreements and contradictions. Informative exact titles need less supporting evidence than short generic titles. Acronym-only titles can match their expanded main-title/subtitle forms when author evidence is strong. Severely truncated or absent titles require strong bibliographic evidence or a highly agreeing, non-repeated author group in the same year.
  38 
  39 Publication-kind, venue, volume, and pagination contradictions veto otherwise plausible pairs. DBLP's local versus proceedings-wide pagination is allowed when page spans agree. Different numbered parts, annual editorial identifiers, errata, preprints versus final publications, and explicitly different publication forms receive additional safeguards. Year differences up to two years accommodate online versus print dating when other evidence supports identity. Scores are deterministic heuristic confidence indicators, not calibrated probabilities. Continuous bibliographic evidence breaks ties between repeated identical titles. All initial decisions are exported before clustering.
  40 
  41 ## 5. Entity resolution
  42 Initial positive edges are processed by descending confidence with deterministic tie breaking. A component may contain at most one record from each source. Every proposed component merge also checks all cross-component member pairs for hard bibliographic contradictions; an ambiguous bridging record cannot override known incompatible venues, publication kinds, or pagination. Edges violating these constraints are omitted from correspondences. Already-connected positive edges remain actual accepted edges; no extra pairs are invented by transitive closure. Unmatched records become singletons, and every input record has exactly one membership. The representative native ID is used as both the stable fused `_id` and target `id`.
  43 
  44 ## 6. Fusion and provenance
  45 All fused values come from normalized records in the entity. Default source preferences are:
  46 
  47 | Attribute | Preferred source, followed by fallbacks |
  48 |---|---|
  49 | type, authors, publication_year | DBLP; Crossref; OpenAlex |
  50 | title | Crossref; OpenAlex; DBLP |
  51 | journal | Crossref; OpenAlex; DBLP |
  52 | volume, issue | Crossref; DBLP; OpenAlex |
  53 | first_page, last_page | Crossref; OpenAlex; DBLP |
  54 | referenced_works_count, cited_by_count | OpenAlex; Crossref |
  55 
  56 A longer member title can replace a strict-prefix truncated title, restoring missing subtitles. A longer compatible author list can replace an incomplete preferred list. For volume, issue, and page endpoints, agreement by two of three populated sources overrides a conflicting preference. A positive reference count is preferred to an otherwise preferred zero when another member supplies one. Publication-year preferences intentionally favor the bibliographic publication year over an earlier indexing/online date; citation-count preferences favor OpenAlex's citation coverage. Optional provenance lists exactly the contributing member records agreeing with each selected value. Missing values remain empty rather than being fabricated, including titles where every member is missing its title.
  57 
  58 ## 7. Validation and limitations
  59 `python scripts/self_check.py` checks formats and joins, not benchmark correctness. `work/sanity_check.py` additionally checks complete source-ID coverage, uniqueness and source consistency of membership, one-record-per-source components, the entity/membership join, every candidate-to-score row, and every accepted edge's scored-positive status and cluster membership. Forty explicitly author-created source-pair judgments cover acronym expansions, missing subtitles, truncated markup, related but different papers, numbered parts, publication versions, and errata. These judgments are engineering regression tests, not independent ground truth and not an unbiased accuracy estimate.
  60 
  61 Diagnostics also inspect cluster sizes, source disagreements, lower-confidence positives, high-scoring negatives, and singleton candidates. No benchmark precision, recall, or fusion accuracy is claimed. Limitations include ambiguous repeated publications with no discriminating metadata, simultaneously missing identifying fields, author-list differences, unresolved source errors, changing citation snapshots, and online/print year conflicts. The one-record-per-source constraint can split genuine within-library duplicates. Blocking caps can omit exceptionally common-name/title combinations. Source preferences remain judgments where the supplied records conflict. Contract validity and reproducibility do not establish semantic correctness.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (35 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 crossref,id,papers,id,1
   3 crossref,work_type,papers,type,1
   4 crossref,title_text,papers,title,1
   5 crossref,contributor_names,papers,authors,1
   6 crossref,issued_year,papers,publication_year,1
   7 crossref,container_title,papers,journal,1
   8 crossref,volume_id,papers,volume,1
   9 crossref,issue_id,papers,issue,1
  10 crossref,page_first,papers,first_page,1
  11 crossref,page_last,papers,last_page,1
  12 crossref,reference_total,papers,referenced_works_count,1
  13 crossref,cited_total,papers,cited_by_count,1
  14 dblp,id,papers,id,1
  15 dblp,entry_type,papers,type,1
  16 dblp,publication_title,papers,title,1
  17 dblp,author_list,papers,authors,1
  18 dblp,pub_year,papers,publication_year,1
  19 dblp,venue_name,papers,journal,1
  20 dblp,volume_no,papers,volume,1
  21 dblp,issue_no,papers,issue,1
  22 dblp,page_start,papers,first_page,1
  23 dblp,page_finish,papers,last_page,1
  24 open_alex,id,papers,id,1
  25 open_alex,work_kind,papers,type,1
  26 open_alex,display_title,papers,title,1
  27 open_alex,authors_list,papers,authors,1
  28 open_alex,year_published,papers,publication_year,1
  29 open_alex,source_name,papers,journal,1
  30 open_alex,volume_tag,papers,volume,1
  31 open_alex,issue_tag,papers,issue,1
  32 open_alex,start_page,papers,first_page,1
  33 open_alex,end_page,papers,last_page,1
  34 open_alex,refs_count,papers,referenced_works_count,1
  35 open_alex,citations_count,papers,cited_by_count,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/final_hashes.json (13 lines)>>>
   1 {
   2   "blocking/candidates.csv": "3a74337d19979945ca4c47597df560c6d724880e1310e1fe4dc1561a764b2206",
   3   "correspondences.csv": "46bace44a9f611e3aef0d5b78e379260e1a2d367bdcd7e6d798e50f385919d50",
   4   "fused.csv": "4a939a65799809c8dc0ce48e4f7a65a6335ed77e125499108932d0b241bab3db",
   5   "fusion/provenance.csv": "24eb7bc0c2ac4ad054ace318214d93157366d5c8bc6d0c4ef0373bbf82a14119",
   6   "matching/scored_pairs.csv": "64dfe05d5c51fcf464990bc8cf29358b92f2b8cdbf8d0b25910ea9681228a1fb",
   7   "membership.csv": "04c027df678cd3b96a8a01d567488dec550302e1b7f6f36ba4e9a3411266c11b",
   8   "normalization/crossref.csv": "e3c4a50025b3f4cb8bb794f3bcbc4190c7cdac7d4f21e06c5b23e6c93ebb2377",
   9   "normalization/dblp.csv": "eb9f24babeeeeaabd17da15eb05871f250cb2b9794b976f0ecbb1be556f861a0",
  10   "normalization/open_alex.csv": "e45df7202285f89f96bd43eb59472c5fe7ea0069cf28fe98c54fe4fd6ae0b710",
  11   "report.md": "0710d11232f73585c612ded71a93648aa79f2e35bce6af06694c920988ca81af",
  12   "sm_mapping.csv": "fc014b04bac43c2619e59eeb27320ae9710d31e610fb6ba4e1957a2f097b971e"
  13 }
<<<END FILE work/final_hashes.json>>>
<<<FILE work/final_run.log (32 lines)>>>
   1 17:54:49 normalized 182059
   2 17:55:00 learned venue abbreviations 903
   3 17:55:00 block 86535 pairs 135048
   4 17:55:00 block 73951 pairs 145608
   5 17:55:01 block 71219 pairs 195135
   6 17:55:03 block 259236 pairs 564353
   7 17:55:07 block 149709 pairs 2776054
   8 17:55:08 block 46400 pairs 2776358
   9 17:55:20 tfidf crossref dblp pairs 3226140
  10 17:55:27 tfidf crossref open_alex pairs 3659601
  11 17:55:35 tfidf dblp open_alex pairs 4098117
  12 17:55:48 scored 0 accepted 0
  13 17:56:01 scored 300000 accepted 11905
  14 17:56:15 scored 600000 accepted 23569
  15 17:56:28 scored 900000 accepted 34643
  16 17:56:42 scored 1200000 accepted 45704
  17 17:56:56 scored 1500000 accepted 56143
  18 17:57:09 scored 1800000 accepted 67280
  19 17:57:23 scored 2100000 accepted 77823
  20 17:57:37 scored 2400000 accepted 88708
  21 17:57:52 scored 2700000 accepted 99495
  22 17:58:06 scored 3000000 accepted 111726
  23 17:58:19 scored 3300000 accepted 124049
  24 17:58:33 scored 3600000 accepted 135956
  25 17:58:47 scored 3900000 accepted 147396
  26 17:59:08 clusters 77123 sizes {3: 49406, 1: 21593, 2: 6124} edges 154176 conflicting edges 439
  27 17:59:16 done {'records': 182059, 'source_counts': {'crossref': 60749, 'dblp': 60591, 'open_alex': 60719}, 'candidates': 4098117, 'pair_decisions': 154615, 'clusters': 77123, 'cluster_sizes': {3: 49406, 1: 21593, 2: 6124}, 'source_conflicts': 439}
  28 {
  29  "ok": true,
  30  "problems": [],
  31  "warnings": []
  32 }
<<<END FILE work/final_run.log>>>
<<<FILE work/final_sanity.log (2 lines)>>>
   1 Author-created sanity decisions: 40/40 agree; these are not independent labels.
   2 Full structural audit passed: 182059 records, 77123 entities, 4098117 candidates, 154176 accepted edges.
<<<END FILE work/final_sanity.log>>>
<<<FILE work/final_verification.log (17 lines)>>>
   1 Author-created sanity decisions: 40/40 agree; these are not independent labels.
   2 Full structural audit passed: 182059 records, 77123 entities, 4098117 candidates, 154176 accepted edges.
   3 
   4 Populated target values passed type, enum, pattern, length and integer-domain checks.
   5 Every nonempty fused value is exactly traceable to its normalized member provenance: 820070 values.
   6 Unavoidable all-member-missing fused titles: 40
   7 Fused missing values: {'id': 0, 'type': 0, 'title': 40, 'authors': 257, 'publication_year': 1, 'journal': 15050, 'volume': 16573, 'issue': 39617, 'first_page': 10909, 'last_page': 10909, 'referenced_works_count': 6025, 'cited_by_count': 6025}
   8 Rebuilding to test byte-for-byte reproducibility of 11 submission files.
   9 REPRODUCIBILITY PASSED: all submission files regenerated byte-for-byte.
  10 Author-created sanity decisions: 40/40 agree; these are not independent labels.
  11 Full structural audit passed: 182059 records, 77123 entities, 4098117 candidates, 154176 accepted edges.
  12 {
  13  "ok": true,
  14  "problems": [],
  15  "warnings": []
  16 }
  17 FINAL VERIFICATION PASSED
<<<END FILE work/final_verification.log>>>
<<<FILE work/repro_run.log (32 lines)>>>
   1 18:00:52 normalized 182059
   2 18:01:02 learned venue abbreviations 903
   3 18:01:02 block 86535 pairs 135048
   4 18:01:03 block 73951 pairs 145608
   5 18:01:04 block 71219 pairs 195135
   6 18:01:05 block 259236 pairs 564353
   7 18:01:10 block 149709 pairs 2776054
   8 18:01:10 block 46400 pairs 2776358
   9 18:01:22 tfidf crossref dblp pairs 3226140
  10 18:01:29 tfidf crossref open_alex pairs 3659601
  11 18:01:37 tfidf dblp open_alex pairs 4098117
  12 18:01:50 scored 0 accepted 0
  13 18:02:03 scored 300000 accepted 11905
  14 18:02:16 scored 600000 accepted 23569
  15 18:02:28 scored 900000 accepted 34643
  16 18:02:41 scored 1200000 accepted 45704
  17 18:02:54 scored 1500000 accepted 56143
  18 18:03:07 scored 1800000 accepted 67280
  19 18:03:20 scored 2100000 accepted 77823
  20 18:03:34 scored 2400000 accepted 88708
  21 18:03:47 scored 2700000 accepted 99495
  22 18:04:00 scored 3000000 accepted 111726
  23 18:04:13 scored 3300000 accepted 124049
  24 18:04:26 scored 3600000 accepted 135956
  25 18:04:39 scored 3900000 accepted 147396
  26 18:05:00 clusters 77123 sizes {3: 49406, 1: 21593, 2: 6124} edges 154176 conflicting edges 439
  27 18:05:08 done {'records': 182059, 'source_counts': {'crossref': 60749, 'dblp': 60591, 'open_alex': 60719}, 'candidates': 4098117, 'pair_decisions': 154615, 'clusters': 77123, 'cluster_sizes': {3: 49406, 1: 21593, 2: 6124}, 'source_conflicts': 439}
  28 {
  29  "ok": true,
  30  "problems": [],
  31  "warnings": []
  32 }
<<<END FILE work/repro_run.log>>>
<<<FILE work/run.log (23 lines)>>>
   1 17:37:37 normalized 182059
   2 17:37:44 block 86536 pairs 135046
   3 17:37:44 block 73953 pairs 145608
   4 17:37:45 block 71219 pairs 195135
   5 17:37:47 block 259236 pairs 564353
   6 17:37:48 block 46400 pairs 564657
   7 17:38:00 tfidf crossref dblp pairs 1014820
   8 17:38:07 tfidf crossref open_alex pairs 1448589
   9 17:38:15 tfidf dblp open_alex pairs 1887480
  10 17:38:21 scored 0 accepted 0
  11 17:38:31 scored 300000 accepted 24243
  12 17:38:42 scored 600000 accepted 47407
  13 17:38:53 scored 900000 accepted 70069
  14 17:39:04 scored 1200000 accepted 93593
  15 17:39:15 scored 1500000 accepted 116491
  16 17:39:26 scored 1800000 accepted 143001
  17 17:39:32 clusters 79802 sizes {3: 46677, 1: 24222, 2: 8903} edges 148788 conflicting edges 1253
  18 17:39:39 done {'records': 182059, 'source_counts': {'crossref': 60749, 'dblp': 60591, 'open_alex': 60719}, 'candidates': 1887480, 'pair_decisions': 150041, 'clusters': 79802, 'cluster_sizes': {3: 46677, 1: 24222, 2: 8903}, 'source_conflicts': 1253}
  19 {
  20  "ok": true,
  21  "problems": [],
  22  "warnings": []
  23 }
<<<END FILE work/run.log>>>
<<<FILE work/run2.log (24 lines)>>>
   1 17:43:21 normalized 182059
   2 17:43:30 learned venue abbreviations 903
   3 17:43:30 block 86536 pairs 135046
   4 17:43:31 block 73953 pairs 145608
   5 17:43:31 block 71219 pairs 195135
   6 17:43:33 block 259236 pairs 564353
   7 17:43:34 block 46400 pairs 564657
   8 17:43:45 tfidf crossref dblp pairs 1014820
   9 17:43:53 tfidf crossref open_alex pairs 1448589
  10 17:44:01 tfidf dblp open_alex pairs 1887480
  11 17:44:06 scored 0 accepted 0
  12 17:44:19 scored 300000 accepted 24843
  13 17:44:31 scored 600000 accepted 48552
  14 17:44:44 scored 900000 accepted 71724
  15 17:44:57 scored 1200000 accepted 95709
  16 17:45:10 scored 1500000 accepted 121235
  17 17:45:22 scored 1800000 accepted 147550
  18 17:45:29 clusters 77062 sizes {3: 49476, 1: 21541, 2: 6045} edges 154210 conflicting edges 378
  19 17:45:35 done {'records': 182059, 'source_counts': {'crossref': 60749, 'dblp': 60591, 'open_alex': 60719}, 'candidates': 1887480, 'pair_decisions': 154588, 'clusters': 77062, 'cluster_sizes': {3: 49476, 1: 21541, 2: 6045}, 'source_conflicts': 378}
  20 {
  21  "ok": true,
  22  "problems": [],
  23  "warnings": []
  24 }
<<<END FILE work/run2.log>>>
<<<FILE work/run3.log (24 lines)>>>
   1 17:50:29 normalized 182059
   2 17:50:39 learned venue abbreviations 903
   3 17:50:40 block 86535 pairs 135048
   4 17:50:40 block 73951 pairs 145608
   5 17:50:41 block 71219 pairs 195135
   6 17:50:43 block 259236 pairs 564353
   7 17:50:44 block 46400 pairs 564657
   8 17:50:56 tfidf crossref dblp pairs 1014797
   9 17:51:03 tfidf crossref open_alex pairs 1448588
  10 17:51:11 tfidf dblp open_alex pairs 1887510
  11 17:51:17 scored 0 accepted 0
  12 17:51:30 scored 300000 accepted 24853
  13 17:51:43 scored 600000 accepted 48591
  14 17:51:56 scored 900000 accepted 71760
  15 17:52:09 scored 1200000 accepted 95731
  16 17:52:23 scored 1500000 accepted 121297
  17 17:52:36 scored 1800000 accepted 147571
  18 17:52:49 clusters 77124 sizes {3: 49405, 1: 21594, 2: 6125} edges 154173 conflicting edges 439
  19 17:52:56 done {'records': 182059, 'source_counts': {'crossref': 60749, 'dblp': 60591, 'open_alex': 60719}, 'candidates': 1887510, 'pair_decisions': 154612, 'clusters': 77124, 'cluster_sizes': {3: 49405, 1: 21594, 2: 6125}, 'source_conflicts': 439}
  20 {
  21  "ok": true,
  22  "problems": [],
  23  "warnings": []
  24 }
<<<END FILE work/run3.log>>>
<<<FILE work/sanity3.log (2 lines)>>>
   1 Author-created sanity decisions: 40/40 agree; these are not independent labels.
   2 Full structural audit passed: 182059 records, 77124 entities, 1887510 candidates, 154173 accepted edges.
<<<END FILE work/sanity3.log>>>
<<<FILE work/stats.json (17 lines)>>>
   1 {
   2   "records": 182059,
   3   "source_counts": {
   4     "crossref": 60749,
   5     "dblp": 60591,
   6     "open_alex": 60719
   7   },
   8   "candidates": 4098117,
   9   "pair_decisions": 154615,
  10   "clusters": 77123,
  11   "cluster_sizes": {
  12     "3": 49406,
  13     "1": 21593,
  14     "2": 6124
  15   },
  16   "source_conflicts": 439
  17 }
<<<END FILE work/stats.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 118,785,137 bytes; CSV, 4,098,117 data rows; header: id1,id2
submission/correspondences.csv: 5,856,523 bytes; CSV, 154,176 data rows; header: id1,id2,score
submission/fused.csv: 19,909,106 bytes; CSV, 77,123 data rows; header: _id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/fusion/provenance.csv: 41,687,676 bytes; CSV, 820,070 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 163,864,439 bytes; CSV, 4,098,117 data rows; header: id1,id2,score,decision
submission/membership.csv: 6,860,060 bytes; CSV, 182,059 data rows; header: record_id,source,cluster_id
submission/normalization/crossref.csv: 15,182,534 bytes; CSV, 60,749 data rows; header: record_id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/dblp.csv: 13,970,842 bytes; CSV, 60,591 data rows; header: record_id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
submission/normalization/open_alex.csv: 15,324,797 bytes; CSV, 60,719 data rows; header: record_id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/diagnostics.json: 6,371,028 bytes; JSON object of 3 keys, the first key "low", values list / object
work/diagnostics.txt: 199,868 bytes; text, 820 lines
work/diagnostics2.txt: 202,030 bytes; text, 821 lines
work/diagnostics3.txt: 206,503 bytes; text, 821 lines
work/manual_sanity.json: 4,081 bytes; JSON object of 2 keys, the first key "description", values list / string