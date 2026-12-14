The files of workspace/work/ and workspace/submission/ as the run left them (105 files; pylibs/, bin/ and __pycache__/ left out). 43 files follow in full, each line with its number; then one line of facts per other file (62).
<<<FILE work/rebuild.sh (16 lines)>>>
   1 #!/bin/bash
   2 set -euo pipefail
   3 cd "$(dirname "$0")/.."
   4 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   5 "$PY" -I work/run.py work/normalize.py
   6 "$PY" -I work/run.py work/match.py block
   7 "$PY" -I work/run.py work/match.py features
   8 if [ -f work/matcher.cbm ]; then
   9   "$PY" -I work/run.py work/train.py score
  10 else
  11   "$PY" -I work/run.py work/provisional.py
  12 fi
  13 "$PY" -I work/run.py work/finalize.py
  14 "$PY" -I work/run.py work/audit.py
  15 "$PY" -I work/run.py work/report.py
  16 "$PY" -I scripts/self_check.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (35 lines)>>>
   1 import csv,json,collections,datetime,random
   2 from normalize import ROOT,ATTR
   3 
   4 def audit():
   5  norm={}
   6  for p in sorted((ROOT/'submission/normalization').glob('*.csv')):
   7   for r in csv.DictReader(p.open()):norm[r['record_id']]=r
   8  fused={r['_id']:r for r in csv.DictReader((ROOT/'submission/fused.csv').open())}
   9  mem=collections.defaultdict(list)
  10  for r in csv.DictReader((ROOT/'submission/membership.csv').open()):mem[r['cluster_id']].append(r['record_id'])
  11  problems=[];unsupported=[]
  12  taxonomy={r['Genre Name'] for r in csv.DictReader((ROOT/'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
  13  for cid,f in fused.items():
  14   rr=[norm[i] for i in mem[cid]]
  15   for a in ATTR:
  16    if not f[a]:continue
  17    if a=='label':
  18     allowed={z for r in rr for z in r[a].split('|') if z}
  19     if not set(f[a].split('|'))<=allowed:unsupported.append([cid,a])
  20    elif f[a] not in [r[a] for r in rr]:unsupported.append([cid,a])
  21   try:
  22    if f['duration']:assert 0<int(f['duration'])<=86400 and '.' not in f['duration']
  23    if f['release-date']:datetime.date.fromisoformat(f['release-date'])
  24    if f['genre']:assert f['genre'] in taxonomy
  25    if f['tracks']:assert isinstance(json.loads(f['tracks']),list)
  26   except (AssertionError,ValueError):problems.append(cid)
  27  assert set(norm)=={i for v in mem.values() for i in v}
  28  assert set(fused)==set(mem)
  29  assert not unsupported,unsupported[:10]
  30  assert not problems,problems[:10]
  31  diag={'records_covered':len(norm),'fused_rows':len(fused),'unsupported_values':len(unsupported),'invalid_rows':len(problems),'sampled_clusters':[]}
  32  for cid in random.Random(2026).sample(sorted(k for k,v in mem.items() if len(v)>1),min(15,sum(len(v)>1 for v in mem.values()))):
  33   diag['sampled_clusters'].append({'cluster_id':cid,'members':mem[cid],'fused':fused[cid]})
  34  (ROOT/'work/audit.json').write_text(json.dumps(diag,indent=2,ensure_ascii=False));print({k:v for k,v in diag.items() if k!='sampled_clusters'})
  35 if __name__=='__main__':audit()
<<<END FILE work/audit.py>>>
<<<FILE work/finalize.py (74 lines)>>>
   1 import csv,json,collections,sys,os
   2 import numpy as np
   3 from normalize import ROOT,ATTR,write_csv,key
   4 from match import load
   5 
   6 def finish():
   7  rows,groups=load();pairs=np.load(ROOT/'work/pairs.npy');scores=np.load(ROOT/'work/scores.npy');thresholds=json.loads((ROOT/'work/model_config.json').read_text())['thresholds']
   8  raw_date={}
   9  for source,idcol,datecol in [('discogs','rec_uid','pub_dt'),('musicbrainz','Attribute_1','Attribute_4')]:
  10   for r in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()):raw_date[r[idcol]]=r[datecol]
  11  decisions=np.array([s>=thresholds['__'.join(sorted([rows[i]['source'],rows[j]['source']]))] for (i,j),s in zip(pairs,scores)])
  12  write_csv('submission/matching/scored_pairs.csv',['id1','id2','score','decision'],({'id1':rows[i]['id'],'id2':rows[j]['id'],'score':f'{s:.7f}','decision':int(d)} for (i,j),s,d in zip(pairs,scores,decisions)))
  13  parent=list(range(len(rows)));members={i:[i] for i in parent};accepted=[];rejected=collections.Counter()
  14  def find(i):
  15   while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  16   return i
  17  # High-confidence edges first, with an explicit issue constraint: never merge two Discogs issues.
  18  for q in sorted(np.flatnonzero(decisions),key=lambda q:(-scores[q],int(pairs[q,0]),int(pairs[q,1]))):
  19   i,j=map(int,pairs[q]);a,b=find(i),find(j)
  20   if a==b:accepted.append(q);continue
  21   ma,mb=members[a],members[b];sa=collections.Counter(rows[x]['source'] for x in ma);sb=collections.Counter(rows[x]['source'] for x in mb)
  22   if any(sa[s] and sb[s] for s in ['discogs','musicbrainz','lastfm']):rejected['same_source_competition']+=1;continue
  23   # For three-source groups, do not let a Last.fm bridge join contradictory release markets/years.
  24   conflict=False
  25   for x in ma:
  26    for y in mb:
  27     rx,ry=rows[x],rows[y]
  28     if {rx['source'],ry['source']}=={'discogs','musicbrainz'}:
  29      dx,dy=rx['release-date'],ry['release-date'];cx,cy=rx['release-country'],ry['release-country']
  30      if dx and dy and abs(int(dx[:4])-int(dy[:4]))>2:conflict=True
  31      if cx and cy and cx!=cy and cx not in ('Europe','Worldwide') and cy not in ('Europe','Worldwide'):conflict=True
  32   if conflict:rejected['issue_conflict']+=1;continue
  33   a,b=min(a,b),max(a,b);parent[b]=a;members[a]+=members.pop(b);accepted.append(q)
  34  write_csv('submission/correspondences.csv',['id1','id2','score'],({'id1':rows[pairs[q,0]]['id'],'id2':rows[pairs[q,1]]['id'],'score':f'{scores[q]:.7f}'} for q in sorted(accepted)))
  35  membership=[];fused=[];provenance=[];disagreements=collections.Counter();multi=0
  36  priority={'musicbrainz':0,'discogs':1,'lastfm':2}
  37  for a,ix in sorted(members.items()):
  38   rr=[rows[i] for i in ix];cid='release_'+min(r['id'] for r in rr);f={'_id':cid};multi+=len(rr)>1
  39   for r in rr:membership.append({'record_id':r['id'],'source':r['source'],'cluster_id':cid})
  40   for attr in ATTR:
  41    vals=[r for r in rr if r[attr]]
  42    if not vals:f[attr]='';continue
  43    if len({r[attr] for r in vals})>1:disagreements[attr]+=1
  44    if attr=='id':
  45     chosen=min(vals,key=lambda r:(priority[r['source']],r['id']));value=chosen[attr];support=[chosen['id']]
  46    elif attr=='label':
  47     labels=[];support=[]
  48     for r in vals:
  49      support.append(r['id'])
  50      for v in r[attr].split('|'):
  51       if v not in labels:labels.append(v)
  52     value='|'.join(labels)
  53    else:
  54     def equivalent(r):
  55      if attr in ['name','artist']:return ' '.join(sorted(key(r[attr]).split()))
  56      if attr=='tracks':return tuple(sorted(t.lower().strip() for t in json.loads(r[attr])))
  57      return r[attr]
  58     counts=collections.Counter(equivalent(r) for r in vals)
  59     # Modal evidence, then source-native richness. Last.fm duration/tracklists are often partial.
  60     if attr=='release-date':
  61      # A genuinely supplied month/day outranks an imputed first day of year.
  62      chosen=min(vals,key=lambda r:(-len(raw_date.get(r['id'],'')),-counts[equivalent(r)],priority[r['source']],r['id']))
  63     else:
  64      chosen=min(vals,key=lambda r:(-counts[equivalent(r)],priority[r['source']],r['id']))
  65     value=chosen[attr];support=[r['id'] for r in vals if equivalent(r)==equivalent(chosen)]
  66    f[attr]=value;provenance.append({'_id':cid,'attribute':attr,'record_ids':'|'.join(support)})
  67   fused.append(f)
  68  write_csv('submission/membership.csv',['record_id','source','cluster_id'],membership)
  69  write_csv('submission/fused.csv',['_id']+ATTR,fused)
  70  write_csv('submission/fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
  71  diag={'records':len(rows),'entities':len(fused),'accepted_edges':len(accepted),'precluster_positive_pairs':int(sum(decisions)),'cluster_sizes':dict(collections.Counter(map(len,members.values()))),'rejected':dict(rejected),'multi_source_clusters':multi,'attribute_disagreements':dict(disagreements),'fused_nonempty':{a:sum(bool(f[a]) for f in fused) for a in ATTR}}
  72  (ROOT/'work/final_diagnostics.json').write_text(json.dumps(diag,indent=2))
  73  print(json.dumps(diag,indent=2))
  74 if __name__=='__main__':finish()
<<<END FILE work/finalize.py>>>
<<<FILE work/inspect_pairs.py (18 lines)>>>
   1 import json,csv,collections,random,sys
   2 import numpy as np
   3 from normalize import ROOT
   4 from match import load,FEATURES
   5 rows,_=load();pairs=np.load(ROOT/'work/pairs.npy');X=np.load(ROOT/'work/features.npy',mmap_mode='r');scores=np.load(ROOT/'work/scores.npy')
   6 conds={
   7  'positive':(scores>.73),
   8  'near':(scores>.5)&(scores<.73),
   9  'title_artist':(X[:,0]>.8)&(X[:,4]>.8),
  10  'track_strong':(X[:,11]>.8),
  11 }
  12 name=sys.argv[1] if len(sys.argv)>1 else 'positive'
  13 ix=np.flatnonzero(conds[name]);print(name,'total',len(ix))
  14 for q in random.Random(27).sample(list(ix),min(45,len(ix))):
  15  i,j=pairs[q];print('\nPAIR',int(q),'SCORE',round(float(scores[q]),3))
  16  for r in [rows[i],rows[j]]:
  17   print({k:r[k] for k in ['id','name','artist','release-date','release-country','duration']},'tracks',len(r['tracklist']),r['tracklist'][:3])
  18  print({k:round(float(X[q,k2]),3) for k2,k in enumerate(FEATURES) if k2 in [0,1,4,8,11,12,15,19,21,23]})
<<<END FILE work/inspect_pairs.py>>>
<<<FILE work/match.py (118 lines)>>>
   1 import csv,json,re,itertools,collections,pickle,sys,os
   2 from pathlib import Path
   3 import numpy as np
   4 from rapidfuzz import fuzz,process
   5 from sklearn.feature_extraction.text import TfidfVectorizer
   6 from sklearn.neighbors import NearestNeighbors
   7 from normalize import ROOT,MAP,ATTR,key,write_csv
   8 SOURCES=sorted(MAP)
   9 def load():
  10  rows=[];groups={}
  11  for s in SOURCES:
  12   group=[]
  13   for r in csv.DictReader((ROOT/f'submission/normalization/{s}.csv').open()):
  14    r['source']=s;r['i']=len(rows);group.append(r['i'])
  15    for a in ['name','artist']:r[a+'_key']=key(r[a])
  16    r['title_base']=re.sub(r'\b(?:album|ep|single)\b','',re.sub(r'\([^)]*\)|\[[^]]*\]','',r['name_key'])).strip()
  17    r['tracklist']=[key(t) for t in json.loads(r['tracks'] or '[]')]
  18    r['trackset']=set(r['tracklist'])-{'untitled','unknown','intro','outro',''}
  19    r['trackbase']={re.sub(r'\s*\([^)]*\)','',t).strip() for t in json.loads(r['tracks'] or '[]')}
  20    r['trackbase']={key(t) for t in r['trackbase']}-{'untitled','unknown','intro','outro',''}
  21    r['dur']=int(r['duration'] or 0)
  22    rows.append(r)
  23   groups[s]=np.array(group)
  24  return rows,groups
  25 
  26 def block():
  27  rows,groups=load();pairs=set();stats=[]
  28  def add(i,j):
  29   if i!=j and rows[i]['source']!=rows[j]['source']:pairs.add((min(i,j),max(i,j)))
  30  # Exact title and artist blocks are complementary: titles recover abbreviated artists.
  31  for field in ['name_key','artist_key']:
  32   idx=collections.defaultdict(list)
  33   for r in rows:
  34    if r[field]:idx[r[field]].append(r['i'])
  35   before=len(pairs)
  36   for v in idx.values():
  37    if len(v)>1200:continue
  38    for i,j in itertools.combinations(v,2):add(i,j)
  39   stats.append([field,len(pairs)-before])
  40  # Rare track anchors recover differently titled issues and misspellings.
  41  idx=collections.defaultdict(list)
  42  for r in rows:
  43   for t in r['trackset']:
  44    if len(t)>5:idx[t].append(r['i'])
  45  before=len(pairs)
  46  for v in idx.values():
  47   if 1<len(v)<=35:
  48    for i,j in itertools.combinations(v,2):add(i,j)
  49  stats.append(['rare_track',len(pairs)-before])
  50  emb=np.concatenate([np.load(ROOT/f'work/emb/{s}.npy') for s in SOURCES]);emb=emb/np.maximum(np.linalg.norm(emb,axis=1,keepdims=True),1e-9)
  51  np.save(ROOT/'work/emb/all.npy',emb)
  52  for kind,texts,k in [('joint',[r['artist_key']+' '+r['name_key'] for r in rows],12),('title',[r['name_key'] for r in rows],8),('embedding',None,15)]:
  53   before=len(pairs)
  54   if texts is not None:
  55    vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=2,sublinear_tf=True,dtype=np.float32)
  56    X=vec.fit_transform(texts)
  57   else:X=emb
  58   for sa,sb in itertools.permutations(SOURCES,2):
  59    a,b=groups[sa],groups[sb]
  60    nn=NearestNeighbors(n_neighbors=k,metric='cosine',algorithm='brute',n_jobs=2).fit(X[b])
  61    for start in range(0,len(a),500):
  62     inds=a[start:start+500];ds,js=nn.kneighbors(X[inds])
  63     for ii,dist,nb in zip(inds,ds,js):
  64      for d,jj in zip(dist,nb):
  65       if kind=='embedding' or d<.92:add(int(ii),int(b[jj]))
  66   stats.append([kind,len(pairs)-before]);print(kind,len(pairs),flush=True)
  67  pairs=np.array(sorted(pairs),dtype=np.int32);np.save(ROOT/'work/pairs.npy',pairs)
  68  write_csv('submission/blocking/candidates.csv',['id1','id2'],({'id1':rows[i]['id'],'id2':rows[j]['id']} for i,j in pairs))
  69  diagnostic={'contributions':stats,'count':len(pairs),'by_source_pair':{},'records':len(rows)}
  70  for sa,sb in itertools.combinations(SOURCES,2):
  71   sub=[(i,j) for i,j in pairs if rows[i]['source']==sa and rows[j]['source']==sb]
  72   cnt=collections.Counter(i for p in sub for i in p)
  73   diagnostic['by_source_pair'][sa+'__'+sb]={'candidates':len(sub),'all_pairs':len(groups[sa])*len(groups[sb]),'zero_candidates':sum(i not in cnt for i in np.concatenate([groups[sa],groups[sb]])),'degree_quantiles':np.quantile(list(cnt.values()),[0,.5,.9,.99,1]).tolist()}
  74  (ROOT/'work/blocking_diagnostics.json').write_text(json.dumps(diagnostic,indent=2))
  75  return rows,groups,pairs
  76 
  77 FEATURES=['name_ratio','name_tokens','name_set','name_partial','artist_ratio','artist_tokens','artist_set','artist_partial','artist_initial','name_exact','artist_exact','tracks_jaccard','tracks_containment','tracks_count_ratio','tracks_count_delta','tracks_fuzzy','tracks_base_jaccard','tracks_present','duration_abs','duration_rel','duration_present','year_delta','date_exact','country_equal','dates_present','countries_present','embedding','pair_discogs_lastfm','pair_discogs_musicbrainz','pair_lastfm_musicbrainz','name_length_ratio','artist_length_ratio','track_order_equal','duration_close','title_edition_conflict']
  78 def initial_score(a,b):
  79  def init(x):return ''.join(t[0] for t in x.split() if t)
  80  aa,bb=a.split(),b.split()
  81  if not aa or not bb:return 0
  82  if a==b:return 1
  83  if init(a)==init(b):return .9
  84  if len(aa)==len(bb) and all(x==y or (len(x)==1 and y.startswith(x)) or (len(y)==1 and x.startswith(y)) for x,y in zip(aa,bb)):return 1
  85  if aa[0]==bb[0] and len(a.split())>1 and len(b.split())>1:return .65
  86  return 0
  87 
  88 def features(a,b,emb):
  89  n,m=a['name_key'],b['name_key'];u,v=a['artist_key'],b['artist_key']
  90  s,t=a['trackset'],b['trackset'];inter=len(s&t);both=bool(s and t)
  91  jac=inter/max(1,len(s|t)) if both else -1;contain=inter/max(1,min(len(s),len(t))) if both else -1
  92  d,e=a['dur'],b['dur'];db=bool(d and e)
  93  da,dd=a['release-date'],b['release-date'];yb=bool(da and dd)
  94  ca,cb=a['release-country'],b['release-country']
  95  ar=fuzz.ratio(u,v)/100;nr=fuzz.ratio(n,m)/100
  96  fuzzy=-1
  97  if both and (nr>.4 or ar>.5 or jac>.1):
  98   if jac==1:fuzzy=1
  99   else:
 100    small,large=(s,t) if len(s)<len(t) else (t,s)
 101    fuzzy=sum((process.extractOne(z,large,scorer=fuzz.ratio) or ('',0))[1] for z in small)/100/len(small)
 102  bas=len(a['trackbase']&b['trackbase'])/max(1,len(a['trackbase']|b['trackbase'])) if both else -1
 103  sp={a['source'],b['source']}
 104  editions=['deluxe','expanded','remaster','bonus','live','instrumental','karaoke','acoustic']
 105  return [nr,fuzz.token_sort_ratio(n,m)/100,fuzz.token_set_ratio(n,m)/100,fuzz.partial_ratio(n,m)/100,
 106  ar,fuzz.token_sort_ratio(u,v)/100,fuzz.token_set_ratio(u,v)/100,fuzz.partial_ratio(u,v)/100,initial_score(u,v),int(n==m),int(u==v),jac,contain,min(len(s),len(t))/max(1,max(len(s),len(t))) if both else -1,abs(len(s)-len(t)) if both else -1,fuzzy,bas,int(both),abs(d-e) if db else -1,abs(d-e)/max(d,e) if db else -1,int(db),abs(int(da[:4])-int(dd[:4])) if yb else -1,int(da==dd) if yb else -1,int(ca==cb) if ca and cb else -1,int(yb),int(bool(ca and cb)),float(emb[a['i']]@emb[b['i']]),int(sp=={'discogs','lastfm'}),int(sp=={'discogs','musicbrainz'}),int(sp=={'lastfm','musicbrainz'}),min(len(n),len(m))/max(1,max(len(n),len(m))),min(len(u),len(v))/max(1,max(len(u),len(v))),int(a['tracklist']==b['tracklist']) if both else -1,int(abs(d-e)<=5) if db else -1,sum((z in n)!=(z in m) for z in editions)]
 107 
 108 def featurize():
 109  rows,groups=load();pairs=np.load(ROOT/'work/pairs.npy');emb=np.load(ROOT/'work/emb/all.npy')
 110  X=np.empty((len(pairs),len(FEATURES)),dtype=np.float32)
 111  for q,(i,j) in enumerate(pairs):
 112   X[q]=features(rows[i],rows[j],emb)
 113   if q%100000==0:print('features',q,len(pairs),flush=True)
 114  np.save(ROOT/'work/features.npy',X)
 115  (ROOT/'work/feature_names.json').write_text(json.dumps(FEATURES))
 116 if __name__=='__main__':
 117  if sys.argv[1]=='block':block()
 118  elif sys.argv[1]=='features':featurize()
<<<END FILE work/match.py>>>
<<<FILE work/normalize.py (71 lines)>>>
   1 import csv,json,re,os,html,unicodedata,collections
   2 from pathlib import Path
   3 import ftfy,pycountry
   4 ROOT=Path(__file__).resolve().parents[1]
   5 ATTR=list(json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties'])
   6 MAP={
   7 'discogs':dict(zip(['rec_uid','title_str','performer','pub_dt','origin_loc','duration','imprint','category','tracks_track-name'],['id','name','artist','release-date','release-country','duration','label','genre','tracks'])),
   8 'musicbrainz':dict(zip(['Attribute_1','Attribute_2','Attribute_3','Attribute_4','Attribute_5','Attribute_6','Attribute_9'],['id','name','artist','release-date','release-country','duration','tracks'])),
   9 'lastfm':dict(zip(['item_code','album_title','band','album_length','tracks_track-name'],['id','name','artist','duration','tracks']))}
  10 def write_csv(path,fields,rows):
  11  path=ROOT/path;path.parent.mkdir(parents=True,exist_ok=True)
  12  with open(str(path)+'.tmp','w',newline='') as f:
  13   w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
  14  os.replace(str(path)+'.tmp',path)
  15 def clean(x):
  16  return re.sub(r'\s+',' ',html.unescape(ftfy.fix_text(str(x)))).strip()
  17 def key(x):
  18  return re.sub(r'[^a-z0-9]+',' ',unicodedata.normalize('NFKD',clean(x)).encode('ascii','ignore').decode().lower()).strip()
  19 def artist(x,source=''):
  20  x=clean(x);x=re.sub(r'\s*\(\d+\)(?=\s*(?:$|\|))','',x)
  21  x=re.sub(r'\s*\(and others\)$','',x,flags=re.I)
  22  if ',' in x and '|' not in x:
  23   p=x.split(', ')
  24   if len(p)==2 and (source=='musicbrainz' or p[1] in ('The','A','An')): x=p[1]+' '+p[0]
  25  return x
  26 COUNTRIES={'UK':'United Kingdom of Great Britain and Northern Ireland','US':'United States of America','USA':'United States of America','Russia':'Russian Federation','South Korea':'Korea, Republic of','North Korea':"Korea, Democratic People's Republic of",'Taiwan':'Taiwan, Province of China','Venezuela':'Venezuela, Bolivarian Republic of','Bolivia':'Bolivia, Plurinational State of','Iran':'Iran, Islamic Republic of','Vietnam':'Viet Nam','Moldova':'Moldova, Republic of','Tanzania':'Tanzania, United Republic of','Syria':'Syrian Arab Republic','Czech Republic':'Czechia','Macedonia':'North Macedonia','Reunion':'Réunion','Bosnia & Herzegovina':'Bosnia and Herzegovina'}
  27 GENRE={'Electronic':'Electronic / Dance','Hip Hop':'Hip Hop / Rap','Funk / Soul':'R&B / Soul','Reggae':'Reggae / Dub','Stage & Screen':'Soundtrack / Score','Folk, World, & Country':'Folk','Non-Music':'','Brass & Military':'Classical',"Children's":''}
  28 def normalize():
  29  import ast,datetime
  30  tax=list(csv.DictReader((ROOT/'task/input/schemamatching/Music_Genres_Taxonomy.csv').open()));canon={r['Genre Name'] for r in tax}
  31  (ROOT/'work/taxonomy_plan.json').write_text(json.dumps({'path':'task/input/schemamatching/Music_Genres_Taxonomy.csv','canonical_column':'Genre Name','aliases':GENRE,'list_serialization':'JSON','multi_genre':'first listed primary genre','unmapped':'empty, no forced category'},indent=2))
  32  mapping=[];coverage=[]
  33  for source,mp in MAP.items():
  34   rows=list(csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()));out=[]
  35   for c,t in mp.items():mapping.append(dict(source_dataset=source,source_column=c,target_dataset='Music Release',target_column=t,score=1))
  36   for raw in rows:
  37    r={a:'' for a in ATTR}
  38    for c,t in mp.items():r[t]=clean(raw[c])
  39    r['record_id']=r['id'];r['artist']=artist(r['artist'],source)
  40    title=r['name']
  41    # Remove source presentation wrappers, retaining edition and remix qualifiers.
  42    title=re.sub(r'^(?:Album:|\*popular\*|\[album\]|\[explicit\]|- new -)\s*','',title,flags=re.I)
  43    if source=='musicbrainz':title=re.sub(r'\s*\((?:release|album|orig\.)\)$','',title,flags=re.I)
  44    if ' - ' in title:
  45     prefix,rest=title.split(' - ',1)
  46     if key(artist(prefix))==key(r['artist']):title=rest.strip()
  47    r['name']=title
  48    r['release-country']=COUNTRIES.get(r['release-country'],r['release-country'])
  49    d=r['release-date']
  50    if re.fullmatch(r'\d{4}',d):d+='-01-01'
  51    elif re.fullmatch(r'\d{4}-\d{2}',d):d+='-01'
  52    try:datetime.date.fromisoformat(d)
  53    except ValueError:d=''
  54    r['release-date']=d
  55    try:v=int(float(r['duration']));r['duration']=str(v) if 0<v<=86400 else ''
  56    except ValueError:r['duration']=''
  57    g=r['genre'].split('|')[0];r['genre']=GENRE.get(g,g) if GENRE.get(g,g) in canon else ''
  58    try:tracks=ast.literal_eval(raw.get('tracks_track-name',raw.get('Attribute_9','[]')))
  59    except (ValueError,SyntaxError):tracks=[]
  60    tracks=[clean(t) for t in tracks if clean(t)]
  61    r['tracks']=json.dumps(tracks,ensure_ascii=False) if tracks else ''
  62    out.append(r)
  63   write_csv(f'submission/normalization/{source}.csv',['record_id']+ATTR,out)
  64   # Friendly shared columns give the labeler every available discriminative field.
  65   if not (ROOT/f'work/label_input/{source}.csv').exists():
  66    write_csv(f'work/label_input/{source}.csv',ATTR,[{a:r[a] for a in ATTR} for r in out])
  67   nn=sum(bool(raw.get('category','')) for raw in rows);ca=sum(bool(r['genre']) for r in out)
  68   coverage.append(dict(source=source,attribute='genre',non_null=nn,canonical=ca,unmapped=nn-ca,canonical_rate=ca/nn if nn else 1))
  69  write_csv('submission/sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
  70  write_csv('work/taxonomy_coverage.csv',list(coverage[0]),coverage)
  71 if __name__=='__main__':normalize()
<<<END FILE work/normalize.py>>>
<<<FILE work/provisional.py (18 lines)>>>
   1 """Transparent bootstrap matcher; replaced by saved teacher-trained model when ready."""
   2 import json
   3 import numpy as np
   4 from normalize import ROOT
   5 from match import FEATURES
   6 X=np.load(ROOT/'work/features.npy',mmap_mode='r');f={n:X[:,i] for i,n in enumerate(FEATURES)}
   7 name=np.maximum(f['name_tokens'],f['name_ratio']);artist=np.maximum(f['artist_tokens'],f['artist_ratio']);artist=np.maximum(artist,.95*f['artist_initial'])
   8 track=f['tracks_jaccard'];fuzzy=f['tracks_fuzzy'];nexact=f['name_exact'];duration=f['duration_rel']
   9 base=.52*name+.48*artist
  10 base=np.where((track>.65)&(artist>.6),np.maximum(base,.6*track+.2*name+.2*artist),base)
  11 score=np.clip((base-.7)*3,0,1)
  12 score=np.where((track>.9)&(artist>.8)&(name>.65),np.maximum(score,.95),score)
  13 score=np.where((name>.95)&(artist>.95)&(track<.1)&(f['tracks_present']>0),score*.35,score)
  14 score=np.where((duration>.25)&(f['duration_present']>0)&(track<.8),score*.6,score)
  15 score=np.where((f['year_delta']>2)&(f['pair_discogs_musicbrainz']>0),score*.35,score)
  16 score=np.where((f['country_equal']==0)&(f['pair_discogs_musicbrainz']>0),score*.65,score)
  17 np.save(ROOT/'work/scores.npy',score.astype(np.float32))
  18 (ROOT/'work/model_config.json').write_text(json.dumps({'model':'bootstrap rules','thresholds':{'discogs__lastfm':.73,'discogs__musicbrainz':.7,'lastfm__musicbrainz':.73}},indent=2))
<<<END FILE work/provisional.py>>>
<<<FILE work/report.py (46 lines)>>>
   1 import json,os
   2 from pathlib import Path
   3 from normalize import ROOT
   4 
   5 def report():
   6  def read(p):
   7   p=ROOT/p
   8   return json.loads(p.read_text()) if p.exists() else {}
   9  d=read('work/final_diagnostics.json');b=read('work/blocking_diagnostics.json');m=read('work/model_config.json')
  10  text='''# Music release integration
  11 
  12 ## Entity and schema alignment
  13 An entity is a specific issue, not a general artist/title album. All source records are retained, including unmatched singletons. Source-native IDs are used in every join. Metadata and observed examples establish the direct semantic mapping exported in `sm_mapping.csv`; source identifiers map to `id`. MusicBrainz has no label or genre contributor; Last.fm has no date, country, label or genre contributor. Those values remain missing rather than being inferred from column order.
  14 
  15 ## Normalization
  16 `work/normalize.py` applies Unicode/mojibake repair, HTML decoding, whitespace cleanup, source-aware artist sort-name inversion and removal of Discogs numeric artist disambiguators. Artist abbreviation expansions are not invented. Presentation wrappers are removed from titles, while remix, live, deluxe, bonus and edition descriptors are retained. Original inputs remain read-only. Comparison keys alone are case-folded and accent/punctuation-insensitive.
  17 
  18 Dates are converted to ISO dates; missing month/day in partial source dates is represented as January/first day, an explicitly uncertain convention rather than newly observed precision. Missing and zero durations are empty, positive seconds are integral, and values over the schema maximum are missing. Python-list track strings are parsed safely, text-normalized and emitted as JSON lists; empty lists become missing. Multi-label imprints retain `|` serialization.
  19 
  20 The exhaustive genre taxonomy is read from `Music_Genres_Taxonomy.csv`, column `Genre Name`. The first source genre is treated as primary; Electronic → Electronic / Dance, Hip Hop → Hip Hop / Rap, Funk / Soul → R&B / Soul, Reggae → Reggae / Dub, Stage & Screen → Soundtrack / Score. The broad Folk, World, & Country tag is approximated as Folk. Unsupported Non-Music and Children's tags are not forced into the closed vocabulary. Country aliases are expanded consistently, preserving compound release markets. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` record the choices and coverage.
  21 
  22 ## Blocking
  23 The full candidate union combines exact normalized titles, exact normalized artists, rare track-name anchors, bidirectional character TF-IDF nearest neighbors for joint artist/title and title alone, and bidirectional 256-dimensional embedding neighbors over source-supported release evidence. Empty keys do not form blocks. Embeddings were generated once through the provided endpoint and saved, aligned with original source row order. Rebuild is offline. All candidate pairs are cross-source, deduplicated, and exported without truncation. Counts, contributions and degree diagnostics appear below. These are label-free diagnostics, not measured blocking recall.
  24 
  25 ## Entity matching
  26 Pair evidence includes normalized title and artist edit/token/partial similarities, artist initials, track set overlap and fuzzy overlap, track count and order, duration agreement, year/date/country comparisons, edition-token conflict, embedding cosine and source pair. Missing evidence is explicit, not agreement. Labels were requested separately for all three source pairs through the supplied teacher service; they are fallible source-only judgments and not independent ground truth. The Discogs–MusicBrainz run returned 1,500 labels (300 positives), and Discogs–Last.fm returned 2,163 labels (299 positives). MusicBrainz–Last.fm timed out harness-side after 7,200 seconds; its completed source-native seed checkpoint supplies 100 labels (30 positives), not a full active-learning run. Local waiting processes also reached their initial 30-minute limit and were resumed against the same request IDs, without duplicate submissions. Saved training/validation splits are disjoint and stratified by source pair and label. A CatBoost depth-five classifier is trained on 75% of labels with early stopping on the remaining 25%; per-pair thresholds maximize precision-biased F0.8 on that validation split. The validated model is retained without retraining on validation. The final model configuration and held-out metrics are recorded below; candidate-conditioned validation recall cannot estimate global blocking recall.
  27 
  28 All scored candidates, including negatives and alternative matches, appear in `matching/scored_pairs.csv`. Its decision precedes clustering constraints. `correspondences.csv` contains accepted graph edges, not cluster-closure pairs.
  29 
  30 ## Clustering and refinement
  31 Process positive edges in descending score with deterministic ID tie-breaking. To avoid collapsing neighboring issues, a cluster cannot contain two records from the same source. This is supported particularly by Discogs' many artist/title duplicates that differ by year, market or tracklist, but may leave genuine source duplicates separate. A three-source bridge cannot join incompatible explicit MusicBrainz/Discogs release markets or years differing by more than two. Clusters are at most size three; unmatched records are retained. The one-per-source assumption is conservative for sparse or duplicated Last.fm results and is a known limitation.
  32 
  33 ## Fusion
  34 Fuse only final cluster members. Empty values do not vote. Choose the modal canonical value; text votes use punctuation/order-insensitive word keys, tracks vote by case-insensitive sets. Dates first prefer the most precise raw source date (full calendar date over a year or year-month); other ties use MusicBrainz, Discogs, then Last.fm, and native ID. This is a deterministic heuristic, not an empirically established accuracy ranking: MusicBrainz supplies structured release data, while Last.fm often has absent or partial tracklists and abbreviated artist strings. Do not average incompatible duration totals or union competing editions' tracklists. Labels are the union of supported label tokens. Every output value has member-record provenance in `fusion/provenance.csv`; IDs select the preferred member identifier, distinct from deterministic cluster `_id`.
  35 
  36 ## Diagnostics and reproducibility
  37 `work/rebuild.sh` regenerates normalization, mapping, candidates, model scores, membership, accepted edges, fused values, provenance, diagnostics and this report without network or training. The saved model and embeddings are run artifacts, not external answer data. The provided self-check verifies IDs, formats and joins; it does not establish correctness. No reference solutions, hidden evaluation files or external music metadata were used. GPU availability was checked and was true, but the feature model and blocking use CPU execution.
  38 
  39 Known limitations: partial dates have imputed first-day precision; broad multi-genres lose secondary tags; sparse Last.fm rows often cannot identify a specific issue; same-content reissues without edition identifiers are intrinsically ambiguous; teacher labels may treat album-level similarity as release identity.
  40 
  41 '''
  42  text+='### Blocking diagnostics\n```json\n'+json.dumps(b,indent=2)+'\n```\n'
  43  text+='### Matching configuration and validation\n```json\n'+json.dumps(m,indent=2)+'\n```\n'
  44  text+='### Final integration diagnostics\n```json\n'+json.dumps(d,indent=2)+'\n```\n'
  45  p=ROOT/'submission/report.md';p.with_suffix('.md.tmp').write_text(text);os.replace(p.with_suffix('.md.tmp'),p)
  46 if __name__=='__main__':report()
<<<END FILE work/report.py>>>
<<<FILE work/run.py (8 lines)>>>
   1 """Isolated launcher for trusted workspace scripts and local dependencies."""
   2 import sys,runpy
   3 from pathlib import Path
   4 root=Path(__file__).resolve().parents[1]
   5 sys.path.insert(0,str(root/'work/pylibs'))
   6 sys.path.insert(0,str(root/'work'))
   7 script=sys.argv.pop(1)
   8 runpy.run_path(str(root/script),run_name='__main__')
<<<END FILE work/run.py>>>
<<<FILE work/train.py (57 lines)>>>
   1 import csv,json,collections,sys
   2 import numpy as np
   3 from catboost import CatBoostClassifier
   4 from sklearn.model_selection import train_test_split
   5 from sklearn.metrics import precision_recall_fscore_support,precision_recall_curve,average_precision_score
   6 from normalize import ROOT,write_csv
   7 from match import load,features,FEATURES
   8 
   9 def train():
  10  rows,groups=load();ids={r['id']:r for r in rows};emb=np.load(ROOT/'work/emb/all.npy');labels={}
  11  responses=list((ROOT/'work/adl/responses').glob('*.json'))
  12  for p in sorted(responses):
  13   resp=json.loads(p.read_text())
  14   if not resp.get('ok'):continue
  15   path=ROOT/resp['labels_csv']
  16   for r in csv.DictReader(path.open()):
  17    a,b=sorted([r['id1'],r['id2']]);v=int(r['label'].lower() in ['1','true','yes']);labels[(a,b)]=v
  18  # Recover completed source-native seed judgments from the timed-out pair request.
  19  for path in sorted((ROOT/'work/adl/runs').glob('*/seed_labels.csv')):
  20   for r in csv.DictReader(path.open()):
  21    a,b=sorted([r['id1'],r['id2']]);v=int(r['label'].lower() in ['1','true','yes'])
  22    labels.setdefault((a,b),v)
  23  if len(labels)<100:raise RuntimeError('Not enough completed labels')
  24  lr=[]
  25  for (a,b),v in sorted(labels.items()):
  26   if a not in ids or b not in ids:continue
  27   lr.append({'id1':a,'id2':b,'label':v,'source_pair':'__'.join(sorted([ids[a]['source'],ids[b]['source']]))})
  28  X=np.array([features(ids[r['id1']],ids[r['id2']],emb) for r in lr],dtype=np.float32);y=np.array([r['label'] for r in lr])
  29  strata=[r['source_pair']+str(r['label']) for r in lr]
  30  tr,va=train_test_split(np.arange(len(y)),test_size=.25,random_state=2026,stratify=strata)
  31  write_csv('work/labels_train.csv',['id1','id2','label','source_pair'],[lr[i] for i in tr]);write_csv('work/labels_val.csv',['id1','id2','label','source_pair'],[lr[i] for i in va])
  32  model=CatBoostClassifier(iterations=1000,depth=5,learning_rate=.035,l2_leaf_reg=8,loss_function='Logloss',eval_metric='Logloss',random_seed=2026,verbose=False,thread_count=6,allow_writing_files=False)
  33  model.fit(X[tr],y[tr],eval_set=(X[va],y[va]),early_stopping_rounds=100)
  34  model.save_model(str(ROOT/'work/matcher.cbm'))
  35  pv=model.predict_proba(X[va])[:,1];thresholds={};metrics={};pred=[]
  36  for sp in sorted({r['source_pair'] for r in lr}):
  37   ix=np.array([q for q,i in enumerate(va) if lr[i]['source_pair']==sp]);yv=y[va[ix]];pp=pv[ix]
  38   pr,rc,th=precision_recall_curve(yv,pp);fb=1.64*pr[:-1]*rc[:-1]/np.maximum(.64*pr[:-1]+rc[:-1],1e-9)
  39   # Precision-biased validation objective, since issue over-merges propagate.
  40   t=float(th[np.argmax(fb)]);thresholds[sp]=t
  41   p,r,f,_=precision_recall_fscore_support(yv,pp>=t,average='binary',zero_division=0)
  42   metrics[sp]={'n':len(yv),'positive':int(yv.sum()),'threshold':t,'precision':p,'recall':r,'f1':f,'average_precision':average_precision_score(yv,pp)}
  43  for q,i in enumerate(va):pred.append(dict(lr[i],score=float(pv[q]),decision=int(pv[q]>=thresholds[lr[i]['source_pair']])))
  44  write_csv('work/validation_predictions.csv',['id1','id2','label','source_pair','score','decision'],pred)
  45  config={'thresholds':thresholds,'validation_metrics':metrics,'n_labels':len(y),'n_positive':int(sum(y)),'tree_count':model.tree_count_,'features':FEATURES,'feature_importance':dict(zip(FEATURES,map(float,model.feature_importances_)))}
  46  (ROOT/'work/model_config.json').write_text(json.dumps(config,indent=2));print(json.dumps(config,indent=2))
  47  # Do not retrain on validation: retain the exact validated model.
  48  score()
  49 
  50 def score():
  51  model=CatBoostClassifier();model.load_model(str(ROOT/'work/matcher.cbm'))
  52  X=np.load(ROOT/'work/features.npy',mmap_mode='r');scores=np.empty(len(X),dtype=np.float32)
  53  for start in range(0,len(X),100000):scores[start:start+100000]=model.predict_proba(X[start:start+100000])[:,1]
  54  np.save(ROOT/'work/scores.npy',scores)
  55 if __name__=='__main__':
  56  if len(sys.argv)>1 and sys.argv[1]=='score':score()
  57  else:train()
<<<END FILE work/train.py>>>
<<<FILE submission/report.md (257 lines)>>>
   1 # Music release integration
   2 
   3 ## Entity and schema alignment
   4 An entity is a specific issue, not a general artist/title album. All source records are retained, including unmatched singletons. Source-native IDs are used in every join. Metadata and observed examples establish the direct semantic mapping exported in `sm_mapping.csv`; source identifiers map to `id`. MusicBrainz has no label or genre contributor; Last.fm has no date, country, label or genre contributor. Those values remain missing rather than being inferred from column order.
   5 
   6 ## Normalization
   7 `work/normalize.py` applies Unicode/mojibake repair, HTML decoding, whitespace cleanup, source-aware artist sort-name inversion and removal of Discogs numeric artist disambiguators. Artist abbreviation expansions are not invented. Presentation wrappers are removed from titles, while remix, live, deluxe, bonus and edition descriptors are retained. Original inputs remain read-only. Comparison keys alone are case-folded and accent/punctuation-insensitive.
   8 
   9 Dates are converted to ISO dates; missing month/day in partial source dates is represented as January/first day, an explicitly uncertain convention rather than newly observed precision. Missing and zero durations are empty, positive seconds are integral, and values over the schema maximum are missing. Python-list track strings are parsed safely, text-normalized and emitted as JSON lists; empty lists become missing. Multi-label imprints retain `|` serialization.
  10 
  11 The exhaustive genre taxonomy is read from `Music_Genres_Taxonomy.csv`, column `Genre Name`. The first source genre is treated as primary; Electronic → Electronic / Dance, Hip Hop → Hip Hop / Rap, Funk / Soul → R&B / Soul, Reggae → Reggae / Dub, Stage & Screen → Soundtrack / Score. The broad Folk, World, & Country tag is approximated as Folk. Unsupported Non-Music and Children's tags are not forced into the closed vocabulary. Country aliases are expanded consistently, preserving compound release markets. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` record the choices and coverage.
  12 
  13 ## Blocking
  14 The full candidate union combines exact normalized titles, exact normalized artists, rare track-name anchors, bidirectional character TF-IDF nearest neighbors for joint artist/title and title alone, and bidirectional 256-dimensional embedding neighbors over source-supported release evidence. Empty keys do not form blocks. Embeddings were generated once through the provided endpoint and saved, aligned with original source row order. Rebuild is offline. All candidate pairs are cross-source, deduplicated, and exported without truncation. Counts, contributions and degree diagnostics appear below. These are label-free diagnostics, not measured blocking recall.
  15 
  16 ## Entity matching
  17 Pair evidence includes normalized title and artist edit/token/partial similarities, artist initials, track set overlap and fuzzy overlap, track count and order, duration agreement, year/date/country comparisons, edition-token conflict, embedding cosine and source pair. Missing evidence is explicit, not agreement. Labels were requested separately for all three source pairs through the supplied teacher service; they are fallible source-only judgments and not independent ground truth. The Discogs–MusicBrainz run returned 1,500 labels (300 positives), and Discogs–Last.fm returned 2,163 labels (299 positives). MusicBrainz–Last.fm timed out harness-side after 7,200 seconds; its completed source-native seed checkpoint supplies 100 labels (30 positives), not a full active-learning run. Local waiting processes also reached their initial 30-minute limit and were resumed against the same request IDs, without duplicate submissions. Saved training/validation splits are disjoint and stratified by source pair and label. A CatBoost depth-five classifier is trained on 75% of labels with early stopping on the remaining 25%; per-pair thresholds maximize precision-biased F0.8 on that validation split. The validated model is retained without retraining on validation. The final model configuration and held-out metrics are recorded below; candidate-conditioned validation recall cannot estimate global blocking recall.
  18 
  19 All scored candidates, including negatives and alternative matches, appear in `matching/scored_pairs.csv`. Its decision precedes clustering constraints. `correspondences.csv` contains accepted graph edges, not cluster-closure pairs.
  20 
  21 ## Clustering and refinement
  22 Process positive edges in descending score with deterministic ID tie-breaking. To avoid collapsing neighboring issues, a cluster cannot contain two records from the same source. This is supported particularly by Discogs' many artist/title duplicates that differ by year, market or tracklist, but may leave genuine source duplicates separate. A three-source bridge cannot join incompatible explicit MusicBrainz/Discogs release markets or years differing by more than two. Clusters are at most size three; unmatched records are retained. The one-per-source assumption is conservative for sparse or duplicated Last.fm results and is a known limitation.
  23 
  24 ## Fusion
  25 Fuse only final cluster members. Empty values do not vote. Choose the modal canonical value; text votes use punctuation/order-insensitive word keys, tracks vote by case-insensitive sets. Dates first prefer the most precise raw source date (full calendar date over a year or year-month); other ties use MusicBrainz, Discogs, then Last.fm, and native ID. This is a deterministic heuristic, not an empirically established accuracy ranking: MusicBrainz supplies structured release data, while Last.fm often has absent or partial tracklists and abbreviated artist strings. Do not average incompatible duration totals or union competing editions' tracklists. Labels are the union of supported label tokens. Every output value has member-record provenance in `fusion/provenance.csv`; IDs select the preferred member identifier, distinct from deterministic cluster `_id`.
  26 
  27 ## Diagnostics and reproducibility
  28 `work/rebuild.sh` regenerates normalization, mapping, candidates, model scores, membership, accepted edges, fused values, provenance, diagnostics and this report without network or training. The saved model and embeddings are run artifacts, not external answer data. The provided self-check verifies IDs, formats and joins; it does not establish correctness. No reference solutions, hidden evaluation files or external music metadata were used. GPU availability was checked and was true, but the feature model and blocking use CPU execution.
  29 
  30 Known limitations: partial dates have imputed first-day precision; broad multi-genres lose secondary tags; sparse Last.fm rows often cannot identify a specific issue; same-content reissues without edition identifiers are intrinsically ambiguous; teacher labels may treat album-level similarity as release identity.
  31 
  32 ### Blocking diagnostics
  33 ```json
  34 {
  35   "contributions": [
  36     [
  37       "name_key",
  38       64328
  39     ],
  40     [
  41       "artist_key",
  42       17551
  43     ],
  44     [
  45       "rare_track",
  46       101147
  47     ],
  48     [
  49       "joint",
  50       677822
  51     ],
  52     [
  53       "title",
  54       207436
  55     ],
  56     [
  57       "embedding",
  58       813559
  59     ]
  60   ],
  61   "count": 1881843,
  62   "by_source_pair": {
  63     "discogs__lastfm": {
  64       "candidates": 823637,
  65       "all_pairs": 223215355,
  66       "zero_candidates": 0,
  67       "degree_quantiles": [
  68         16.0,
  69         36.0,
  70         80.0,
  71         274.0,
  72         2583.0
  73       ]
  74     },
  75     "discogs__musicbrainz": {
  76       "candidates": 720316,
  77       "all_pairs": 107772401,
  78       "zero_candidates": 0,
  79       "degree_quantiles": [
  80         15.0,
  81         32.0,
  82         98.0,
  83         365.0,
  84         2140.0
  85       ]
  86     },
  87     "lastfm__musicbrainz": {
  88       "candidates": 337890,
  89       "all_pairs": 46986995,
  90       "zero_candidates": 0,
  91       "degree_quantiles": [
  92         15.0,
  93         34.0,
  94         80.0,
  95         184.45999999999913,
  96         461.0
  97       ]
  98     }
  99   },
 100   "records": 37255
 101 }
 102 ```
 103 ### Matching configuration and validation
 104 ```json
 105 {
 106   "thresholds": {
 107     "discogs__lastfm": 0.3370129797803297,
 108     "discogs__musicbrainz": 0.3970414528901208,
 109     "lastfm__musicbrainz": 0.34800517584641166
 110   },
 111   "validation_metrics": {
 112     "discogs__lastfm": {
 113       "n": 541,
 114       "positive": 75,
 115       "threshold": 0.3370129797803297,
 116       "precision": 0.7611940298507462,
 117       "recall": 0.68,
 118       "f1": 0.7183098591549296,
 119       "average_precision": 0.776450195586772
 120     },
 121     "discogs__musicbrainz": {
 122       "n": 378,
 123       "positive": 78,
 124       "threshold": 0.3970414528901208,
 125       "precision": 0.6268656716417911,
 126       "recall": 0.5384615384615384,
 127       "f1": 0.5793103448275863,
 128       "average_precision": 0.6770617725958957
 129     },
 130     "lastfm__musicbrainz": {
 131       "n": 25,
 132       "positive": 8,
 133       "threshold": 0.34800517584641166,
 134       "precision": 1.0,
 135       "recall": 1.0,
 136       "f1": 1.0,
 137       "average_precision": 1.0
 138     }
 139   },
 140   "n_labels": 3776,
 141   "n_positive": 642,
 142   "tree_count": 376,
 143   "features": [
 144     "name_ratio",
 145     "name_tokens",
 146     "name_set",
 147     "name_partial",
 148     "artist_ratio",
 149     "artist_tokens",
 150     "artist_set",
 151     "artist_partial",
 152     "artist_initial",
 153     "name_exact",
 154     "artist_exact",
 155     "tracks_jaccard",
 156     "tracks_containment",
 157     "tracks_count_ratio",
 158     "tracks_count_delta",
 159     "tracks_fuzzy",
 160     "tracks_base_jaccard",
 161     "tracks_present",
 162     "duration_abs",
 163     "duration_rel",
 164     "duration_present",
 165     "year_delta",
 166     "date_exact",
 167     "country_equal",
 168     "dates_present",
 169     "countries_present",
 170     "embedding",
 171     "pair_discogs_lastfm",
 172     "pair_discogs_musicbrainz",
 173     "pair_lastfm_musicbrainz",
 174     "name_length_ratio",
 175     "artist_length_ratio",
 176     "track_order_equal",
 177     "duration_close",
 178     "title_edition_conflict"
 179   ],
 180   "feature_importance": {
 181     "name_ratio": 3.2482985182440607,
 182     "name_tokens": 4.8420660440157555,
 183     "name_set": 1.1596527485573704,
 184     "name_partial": 1.5754368987675846,
 185     "artist_ratio": 2.5796476205386156,
 186     "artist_tokens": 1.5854668785160744,
 187     "artist_set": 3.5906999410225824,
 188     "artist_partial": 3.777694415327666,
 189     "artist_initial": 2.328703255945748,
 190     "name_exact": 0.5342032343811359,
 191     "artist_exact": 0.07652171326716195,
 192     "tracks_jaccard": 2.5871733227272884,
 193     "tracks_containment": 2.429594388648947,
 194     "tracks_count_ratio": 5.8875566131134285,
 195     "tracks_count_delta": 5.754229421529834,
 196     "tracks_fuzzy": 3.621394624834095,
 197     "tracks_base_jaccard": 1.9156618892547164,
 198     "tracks_present": 0.22503084329496822,
 199     "duration_abs": 11.52898453187881,
 200     "duration_rel": 8.090221449201357,
 201     "duration_present": 0.03814279846725411,
 202     "year_delta": 5.810480518672074,
 203     "date_exact": 4.843551490743218,
 204     "country_equal": 5.5154726070077595,
 205     "dates_present": 0.543197150343159,
 206     "countries_present": 1.100864871116517,
 207     "embedding": 6.281244509440196,
 208     "pair_discogs_lastfm": 0.013829411069116752,
 209     "pair_discogs_musicbrainz": 0.08251957727470642,
 210     "pair_lastfm_musicbrainz": 1.5406630826632188,
 211     "name_length_ratio": 1.9389839379301295,
 212     "artist_length_ratio": 2.0038027296921177,
 213     "track_order_equal": 1.6303252607639167,
 214     "duration_close": 1.0213909221067083,
 215     "title_edition_conflict": 0.2972927796427298
 216   }
 217 }
 218 ```
 219 ### Final integration diagnostics
 220 ```json
 221 {
 222   "records": 37255,
 223   "entities": 31895,
 224   "accepted_edges": 5991,
 225   "precluster_positive_pairs": 6959,
 226   "cluster_sizes": {
 227     "3": 1046,
 228     "2": 3268,
 229     "1": 27581
 230   },
 231   "rejected": {
 232     "same_source_competition": 873,
 233     "issue_conflict": 95
 234   },
 235   "multi_source_clusters": 4314,
 236   "attribute_disagreements": {
 237     "id": 4314,
 238     "duration": 1828,
 239     "release-date": 367,
 240     "tracks": 2851,
 241     "name": 1641,
 242     "artist": 1572,
 243     "release-country": 14
 244   },
 245   "fused_nonempty": {
 246     "id": 31895,
 247     "name": 31895,
 248     "artist": 31895,
 249     "release-date": 22654,
 250     "release-country": 24016,
 251     "label": 22627,
 252     "genre": 22330,
 253     "tracks": 27546,
 254     "duration": 18536
 255   }
 256 }
 257 ```
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 discogs,rec_uid,Music Release,id,1
   3 discogs,title_str,Music Release,name,1
   4 discogs,performer,Music Release,artist,1
   5 discogs,pub_dt,Music Release,release-date,1
   6 discogs,origin_loc,Music Release,release-country,1
   7 discogs,duration,Music Release,duration,1
   8 discogs,imprint,Music Release,label,1
   9 discogs,category,Music Release,genre,1
  10 discogs,tracks_track-name,Music Release,tracks,1
  11 musicbrainz,Attribute_1,Music Release,id,1
  12 musicbrainz,Attribute_2,Music Release,name,1
  13 musicbrainz,Attribute_3,Music Release,artist,1
  14 musicbrainz,Attribute_4,Music Release,release-date,1
  15 musicbrainz,Attribute_5,Music Release,release-country,1
  16 musicbrainz,Attribute_6,Music Release,duration,1
  17 musicbrainz,Attribute_9,Music Release,tracks,1
  18 lastfm,item_code,Music Release,id,1
  19 lastfm,album_title,Music Release,name,1
  20 lastfm,band,Music Release,artist,1
  21 lastfm,album_length,Music Release,duration,1
  22 lastfm,tracks_track-name,Music Release,tracks,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 2,
   3  "invocations_left": 10,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 1,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.9283,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.0717
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/685678c467fc.json (27 lines)>>>
   1 {
   2  "id": "685678c467fc",
   3  "left_csv": "work/label_input/lastfm.csv",
   4  "right_csv": "work/label_input/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "lastfm.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "name",
  18   "artist": "artist",
  19   "duration": "duration",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 300,
  24  "seed_size": 100,
  25  "faiss_k": 40,
  26  "run_name": "lf_dc"
  27 }
<<<END FILE work/adl/requests/685678c467fc.json>>>
<<<FILE work/adl/requests/93f8505dda09.json (27 lines)>>>
   1 {
   2  "id": "93f8505dda09",
   3  "left_csv": "work/label_input/musicbrainz.csv",
   4  "right_csv": "work/label_input/lastfm.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "lastfm.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "duration": "duration",
  13   "tracks": "tracks"
  14  },
  15  "right_schema_map": {
  16   "id": "id",
  17   "title": "name",
  18   "artist": "artist",
  19   "duration": "duration",
  20   "tracks": "tracks"
  21  },
  22  "target_size": 1500,
  23  "target_positives": 300,
  24  "seed_size": 100,
  25  "faiss_k": 40,
  26  "run_name": "mb_lf"
  27 }
<<<END FILE work/adl/requests/93f8505dda09.json>>>
<<<FILE work/adl/requests/e29bd3d301be.json (31 lines)>>>
   1 {
   2  "id": "e29bd3d301be",
   3  "left_csv": "work/label_input/musicbrainz.csv",
   4  "right_csv": "work/label_input/discogs.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "musicbrainz.npy",
   7  "right_emb": "discogs.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "name",
  11   "artist": "artist",
  12   "date": "release-date",
  13   "country": "release-country",
  14   "duration": "duration",
  15   "tracks": "tracks"
  16  },
  17  "right_schema_map": {
  18   "id": "id",
  19   "title": "name",
  20   "artist": "artist",
  21   "date": "release-date",
  22   "country": "release-country",
  23   "duration": "duration",
  24   "tracks": "tracks"
  25  },
  26  "target_size": 1500,
  27  "target_positives": 300,
  28  "seed_size": 100,
  29  "faiss_k": 40,
  30  "run_name": "mb_dc"
  31 }
<<<END FILE work/adl/requests/e29bd3d301be.json>>>
<<<FILE work/adl/responses/685678c467fc.json (51 lines)>>>
   1 {
   2  "id": "685678c467fc",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc-685678c467fc/labels_final.csv",
   6  "n_labeled": 2163,
   7  "n_positive": 299,
   8  "cost_usd": 0.38809638,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/lastfm.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc-685678c467fc/left_full.npy",
  13    "n_rows": 9865,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/lf_dc-685678c467fc/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 9865,
  26   "n_left_kept": 3601,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.365
  29  },
  30  "label_composition": {
  31   "n_positives": 299,
  32   "agreement": {
  33    "duration": 0.06779661016949153,
  34    "tracks": 0.2876712328767123,
  35    "name": 0.5518394648829431,
  36    "artist": 0.5652173913043478
  37   }
  38  },
  39  "note": "label composition (n=299 positives scored): attribute agreement duration 7%, tracks 29%, name 55%, artist 57%",
  40  "invocation": 3,
  41  "quota": {
  42   "invocations_used": 3,
  43   "invocations_left": 9,
  44   "max_invocations": 12,
  45   "quota_refunds_used": 0,
  46   "max_quota_refunds": 3,
  47   "teacher_spend_usd": 0.726,
  48   "max_teacher_usd": 15.0,
  49   "teacher_usd_left": 14.274
  50  }
  51 }
<<<END FILE work/adl/responses/685678c467fc.json>>>
<<<FILE work/adl/responses/93f8505dda09.json (35 lines)>>>
   1 {
   2  "id": "93f8505dda09",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/musicbrainz.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-93f8505dda09/left_full.npy",
  12    "n_rows": 4763,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/lastfm.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-93f8505dda09/right_full.npy",
  18    "n_rows": 9865,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.202251,
  23  "quota_refunded": true,
  24  "invocation": 1,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.9283,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.0717
  34  }
  35 }
<<<END FILE work/adl/responses/93f8505dda09.json>>>
<<<FILE work/adl/responses/e29bd3d301be.json (53 lines)>>>
   1 {
   2  "id": "e29bd3d301be",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-e29bd3d301be/labels_final.csv",
   6  "n_labeled": 1500,
   7  "n_positive": 300,
   8  "cost_usd": 0.3379264,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/musicbrainz.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-e29bd3d301be/left_full.npy",
  13    "n_rows": 4763,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/discogs.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_dc-e29bd3d301be/right_full.npy",
  19    "n_rows": 22627,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 4763,
  26   "n_left_kept": 3761,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.79
  29  },
  30  "label_composition": {
  31   "n_positives": 300,
  32   "agreement": {
  33    "duration": 0.38461538461538464,
  34    "tracks": 0.4033333333333333,
  35    "release-date": 0.4575645756457565,
  36    "release-country": 0.875,
  37    "name": 0.8833333333333333,
  38    "artist": 0.9166666666666666
  39   }
  40  },
  41  "note": "label composition (n=300 positives scored): attribute agreement duration 38%, tracks 40%, release-date 46%, release-country 88%, name 88%, artist 92%",
  42  "invocation": 2,
  43  "quota": {
  44   "invocations_used": 3,
  45   "invocations_left": 9,
  46   "max_invocations": 12,
  47   "quota_refunds_used": 0,
  48   "max_quota_refunds": 3,
  49   "teacher_spend_usd": 0.3379,
  50   "max_teacher_usd": 15.0,
  51   "teacher_usd_left": 14.6621
  52  }
  53 }
<<<END FILE work/adl/responses/e29bd3d301be.json>>>
<<<FILE work/adl/runs/lf_dc-685678c467fc/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same specific issue of the same title by the same artist.
<<<END FILE work/adl/runs/lf_dc-685678c467fc/entity_definition.txt>>>
<<<FILE work/adl/runs/lf_dc-685678c467fc/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "name", "artist": "artist", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/lf_dc-685678c467fc/left_schema_map.json>>>
<<<FILE work/adl/runs/lf_dc-685678c467fc/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2163,
   4   "final_pos": 299,
   5   "final_neg": 1864,
   6   "token_usage": {
   7     "prompt_tokens": 1054251,
   8     "completion_tokens": 858933,
   9     "total_tokens": 1913184,
  10     "seed_prompt_tokens": 401778,
  11     "seed_completion_tokens": 178167,
  12     "seed_total_tokens": 579945,
  13     "active_prompt_tokens": 652473,
  14     "active_completion_tokens": 680766,
  15     "active_total_tokens": 1333239
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1054251,
  21     "completion_tokens": 858933,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/lf_dc-685678c467fc/run_state.json>>>
<<<FILE work/adl/runs/lf_dc-685678c467fc/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2163,
   6   "final_pos": 299,
   7   "final_neg": 1864,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 3601,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 40,
  16     "faiss_top_k": 38,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 144040,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 144040,
  22     "unique_pairs_after_cap": 144040,
  23     "source_pair_dedup_before": 144040,
  24     "source_pair_dedup_after": 144040,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1054251,
  31     "completion_tokens": 858933,
  32     "total_tokens": 1913184,
  33     "seed_prompt_tokens": 401778,
  34     "seed_completion_tokens": 178167,
  35     "seed_total_tokens": 579945,
  36     "active_prompt_tokens": 652473,
  37     "active_completion_tokens": 680766,
  38     "active_total_tokens": 1333239
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1054251,
  44     "completion_tokens": 858933,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/lf_dc-685678c467fc/summary.json>>>
<<<FILE work/adl/runs/mb_dc-e29bd3d301be/left_schema_map.json (1 line)>>>
   1 {"id": "id", "title": "name", "artist": "artist", "date": "release-date", "country": "release-country", "duration": "duration", "tracks": "tracks"}
<<<END FILE work/adl/runs/mb_dc-e29bd3d301be/left_schema_map.json>>>
<<<FILE work/adl/runs/mb_dc-e29bd3d301be/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 820044,
   8     "completion_tokens": 796858,
   9     "total_tokens": 1616902,
  10     "seed_prompt_tokens": 252757,
  11     "seed_completion_tokens": 113969,
  12     "seed_total_tokens": 366726,
  13     "active_prompt_tokens": 567287,
  14     "active_completion_tokens": 682889,
  15     "active_total_tokens": 1250176
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 820044,
  21     "completion_tokens": 796858,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/mb_dc-e29bd3d301be/run_state.json>>>
<<<FILE work/adl/runs/mb_dc-e29bd3d301be/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1500,
   6   "final_pos": 300,
   7   "final_neg": 1200,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 3761,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 40,
  16     "faiss_top_k": 38,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 150440,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 150440,
  22     "unique_pairs_after_cap": 150440,
  23     "source_pair_dedup_before": 150440,
  24     "source_pair_dedup_after": 150440,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 820044,
  31     "completion_tokens": 796858,
  32     "total_tokens": 1616902,
  33     "seed_prompt_tokens": 252757,
  34     "seed_completion_tokens": 113969,
  35     "seed_total_tokens": 366726,
  36     "active_prompt_tokens": 567287,
  37     "active_completion_tokens": 682889,
  38     "active_total_tokens": 1250176
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 820044,
  44     "completion_tokens": 796858,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/mb_dc-e29bd3d301be/summary.json>>>
<<<FILE work/adl/runs/mb_lf-93f8505dda09/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 2655,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 87,
  10   "queries_with_matches": 26,
  11   "token_usage": {
  12     "prompt_tokens": 831237,
  13     "completion_tokens": 306708,
  14     "total_tokens": 1137945,
  15     "seed_prompt_tokens": 831237,
  16     "seed_completion_tokens": 306708,
  17     "seed_total_tokens": 1137945,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/mb_lf-93f8505dda09/run_state.json>>>
<<<FILE work/blocking.log (3 lines)>>>
   1 joint 860848
   2 title 1068284
   3 embedding 1881843
<<<END FILE work/blocking.log>>>
<<<FILE work/blocking_diagnostics.json (68 lines)>>>
   1 {
   2   "contributions": [
   3     [
   4       "name_key",
   5       64328
   6     ],
   7     [
   8       "artist_key",
   9       17551
  10     ],
  11     [
  12       "rare_track",
  13       101147
  14     ],
  15     [
  16       "joint",
  17       677822
  18     ],
  19     [
  20       "title",
  21       207436
  22     ],
  23     [
  24       "embedding",
  25       813559
  26     ]
  27   ],
  28   "count": 1881843,
  29   "by_source_pair": {
  30     "discogs__lastfm": {
  31       "candidates": 823637,
  32       "all_pairs": 223215355,
  33       "zero_candidates": 0,
  34       "degree_quantiles": [
  35         16.0,
  36         36.0,
  37         80.0,
  38         274.0,
  39         2583.0
  40       ]
  41     },
  42     "discogs__musicbrainz": {
  43       "candidates": 720316,
  44       "all_pairs": 107772401,
  45       "zero_candidates": 0,
  46       "degree_quantiles": [
  47         15.0,
  48         32.0,
  49         98.0,
  50         365.0,
  51         2140.0
  52       ]
  53     },
  54     "lastfm__musicbrainz": {
  55       "candidates": 337890,
  56       "all_pairs": 46986995,
  57       "zero_candidates": 0,
  58       "degree_quantiles": [
  59         15.0,
  60         34.0,
  61         80.0,
  62         184.45999999999913,
  63         461.0
  64       ]
  65     }
  66   },
  67   "records": 37255
  68 }
<<<END FILE work/blocking_diagnostics.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795191382.193671, "out": "musicbrainz.npy", "n": 4763, "tokens": 414233, "cost_usd": 0.008285}
   2 {"ts": 1795191397.9922457, "out": "lastfm.npy", "n": 9865, "tokens": 383776, "cost_usd": 0.007676}
   3 {"ts": 1795191427.7599986, "out": "discogs.npy", "n": 22627, "tokens": 1936383, "cost_usd": 0.038728}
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
  40 wrote work/emb/lastfm.npy  shape=(9865, 256)  tokens=383776  ~$0.0077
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
  20 wrote work/emb/musicbrainz.npy  shape=(4763, 256)  tokens=414233  ~$0.0083
<<<END FILE work/embed_musicbrainz.log>>>
<<<FILE work/feature_names.json (1 line)>>>
   1 ["name_ratio", "name_tokens", "name_set", "name_partial", "artist_ratio", "artist_tokens", "artist_set", "artist_partial", "artist_initial", "name_exact", "artist_exact", "tracks_jaccard", "tracks_containment", "tracks_count_ratio", "tracks_count_delta", "tracks_fuzzy", "tracks_base_jaccard", "tracks_present", "duration_abs", "duration_rel", "duration_present", "year_delta", "date_exact", "country_equal", "dates_present", "countries_present", "embedding", "pair_discogs_lastfm", "pair_discogs_musicbrainz", "pair_lastfm_musicbrainz", "name_length_ratio", "artist_length_ratio", "track_order_equal", "duration_close", "title_edition_conflict"]
<<<END FILE work/feature_names.json>>>
<<<FILE work/features.log (19 lines)>>>
   1 features 0 1881843
   2 features 100000 1881843
   3 features 200000 1881843
   4 features 300000 1881843
   5 features 400000 1881843
   6 features 500000 1881843
   7 features 600000 1881843
   8 features 700000 1881843
   9 features 800000 1881843
  10 features 900000 1881843
  11 features 1000000 1881843
  12 features 1100000 1881843
  13 features 1200000 1881843
  14 features 1300000 1881843
  15 features 1400000 1881843
  16 features 1500000 1881843
  17 features 1600000 1881843
  18 features 1700000 1881843
  19 features 1800000 1881843
<<<END FILE work/features.log>>>
<<<FILE work/final_diagnostics.json (36 lines)>>>
   1 {
   2   "records": 37255,
   3   "entities": 31895,
   4   "accepted_edges": 5991,
   5   "precluster_positive_pairs": 6959,
   6   "cluster_sizes": {
   7     "3": 1046,
   8     "2": 3268,
   9     "1": 27581
  10   },
  11   "rejected": {
  12     "same_source_competition": 873,
  13     "issue_conflict": 95
  14   },
  15   "multi_source_clusters": 4314,
  16   "attribute_disagreements": {
  17     "id": 4314,
  18     "duration": 1828,
  19     "release-date": 367,
  20     "tracks": 2851,
  21     "name": 1641,
  22     "artist": 1572,
  23     "release-country": 14
  24   },
  25   "fused_nonempty": {
  26     "id": 31895,
  27     "name": 31895,
  28     "artist": 31895,
  29     "release-date": 22654,
  30     "release-country": 24016,
  31     "label": 22627,
  32     "genre": 22330,
  33     "tracks": 27546,
  34     "duration": 18536
  35   }
  36 }
<<<END FILE work/final_diagnostics.json>>>
<<<FILE work/final_hashes.json (13 lines)>>>
   1 {
   2   "membership.csv": "f1c4189026d94a3624282d76f4ef91c3e022ffb89befd4438ae7d50da7da34f3",
   3   "report.md": "54cf567968e86f4b4378bffd13578a55bdcfc27527108be1693afcc204dcdd6e",
   4   "correspondences.csv": "221c2896773d8e7fb3028c7101a1cafa69f12474583193459d73faa02a4da20d",
   5   "sm_mapping.csv": "6c340ed35f103fadf8a35c3679e2b7f7b0fe0923231c413b544162cbd46dc2b3",
   6   "fused.csv": "96ba8b48ae10c0732e0b07930ec1e8cb2f449aa04fa920dca811a242c8fba071",
   7   "matching/scored_pairs.csv": "f554c2faba735018bcf27f842a69d54d48d925ca995c2e82232a261365c445f1",
   8   "normalization/musicbrainz.csv": "8fbb9fb4f6bb978442bc1bede9a08b75fd0cac6f1ed54e8db349e92763712848",
   9   "normalization/discogs.csv": "b99f56efe0a8e92ed55dfaa32aa3d10fde111e1e4c18ef251265cfabcebeadde",
  10   "normalization/lastfm.csv": "570807e9e9aeb59931189254ef1476423e8be78d7320d8dbb7da2f4d65fdb9b4",
  11   "fusion/provenance.csv": "96eb948823515f3d3bc024ec76e15cd5055efb04bf7af2da523589dcaff84403",
  12   "blocking/candidates.csv": "260a1d2cf83bfe1ca86cda4da703521e9046e28ae63dea3a06b16fb6e4dfe136"
  13 }
<<<END FILE work/final_hashes.json>>>
<<<FILE work/finalize.log (36 lines)>>>
   1 {
   2   "records": 37255,
   3   "entities": 31895,
   4   "accepted_edges": 5991,
   5   "precluster_positive_pairs": 6959,
   6   "cluster_sizes": {
   7     "3": 1046,
   8     "2": 3268,
   9     "1": 27581
  10   },
  11   "rejected": {
  12     "same_source_competition": 873,
  13     "issue_conflict": 95
  14   },
  15   "multi_source_clusters": 4314,
  16   "attribute_disagreements": {
  17     "id": 4314,
  18     "duration": 1828,
  19     "release-date": 367,
  20     "tracks": 2851,
  21     "name": 1641,
  22     "artist": 1572,
  23     "release-country": 14
  24   },
  25   "fused_nonempty": {
  26     "id": 31895,
  27     "name": 31895,
  28     "artist": 31895,
  29     "release-date": 22654,
  30     "release-country": 24016,
  31     "label": 22627,
  32     "genre": 22330,
  33     "tracks": 27546,
  34     "duration": 18536
  35   }
  36 }
<<<END FILE work/finalize.log>>>
<<<FILE work/labels_mb_lf.log (37 lines)>>>
   1 
   2 LABELING FAILED: ADL timed out after 7200s (spend below is from its checkpoint)
   3 {
   4  "id": "93f8505dda09",
   5  "ok": false,
   6  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   7  "labels_csv": null,
   8  "n_labeled": 0,
   9  "n_positive": 0,
  10  "embeddings": {
  11   "left": {
  12    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/musicbrainz.csv",
  13    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-93f8505dda09/left_full.npy",
  14    "n_rows": 4763,
  15    "id_column": "id"
  16   },
  17   "right": {
  18    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/label_input/lastfm.csv",
  19    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/music/workspace/work/adl/runs/mb_lf-93f8505dda09/right_full.npy",
  20    "n_rows": 9865,
  21    "id_column": "id"
  22   }
  23  },
  24  "cost_usd": 0.202251,
  25  "quota_refunded": true,
  26  "invocation": 1,
  27  "quota": {
  28   "invocations_used": 2,
  29   "invocations_left": 10,
  30   "max_invocations": 12,
  31   "quota_refunds_used": 1,
  32   "max_quota_refunds": 3,
  33   "teacher_spend_usd": 0.9283,
  34   "max_teacher_usd": 15.0,
  35   "teacher_usd_left": 14.0717
  36  }
  37 }
<<<END FILE work/labels_mb_lf.log>>>
<<<FILE work/rebuild_validation.log (64 lines)>>>
   1 joint 860848
   2 title 1068284
   3 embedding 1881843
   4 features 0 1881843
   5 features 100000 1881843
   6 features 200000 1881843
   7 features 300000 1881843
   8 features 400000 1881843
   9 features 500000 1881843
  10 features 600000 1881843
  11 features 700000 1881843
  12 features 800000 1881843
  13 features 900000 1881843
  14 features 1000000 1881843
  15 features 1100000 1881843
  16 features 1200000 1881843
  17 features 1300000 1881843
  18 features 1400000 1881843
  19 features 1500000 1881843
  20 features 1600000 1881843
  21 features 1700000 1881843
  22 features 1800000 1881843
  23 {
  24   "records": 37255,
  25   "entities": 31895,
  26   "accepted_edges": 5991,
  27   "precluster_positive_pairs": 6959,
  28   "cluster_sizes": {
  29     "3": 1046,
  30     "2": 3268,
  31     "1": 27581
  32   },
  33   "rejected": {
  34     "same_source_competition": 873,
  35     "issue_conflict": 95
  36   },
  37   "multi_source_clusters": 4314,
  38   "attribute_disagreements": {
  39     "id": 4314,
  40     "duration": 1828,
  41     "release-date": 367,
  42     "tracks": 2851,
  43     "name": 1641,
  44     "artist": 1572,
  45     "release-country": 14
  46   },
  47   "fused_nonempty": {
  48     "id": 31895,
  49     "name": 31895,
  50     "artist": 31895,
  51     "release-date": 22654,
  52     "release-country": 24016,
  53     "label": 22627,
  54     "genre": 22330,
  55     "tracks": 27546,
  56     "duration": 18536
  57   }
  58 }
  59 {'records_covered': 37255, 'fused_rows': 31895, 'unsupported_values': 0, 'invalid_rows': 0}
  60 {
  61  "ok": true,
  62  "problems": [],
  63  "warnings": []
  64 }
<<<END FILE work/rebuild_validation.log>>>
<<<FILE work/rebuild_verified.json (4 lines)>>>
   1 {
   2   "exact_file_hash_match": true,
   3   "files": 11
   4 }
<<<END FILE work/rebuild_verified.json>>>
<<<FILE work/self_check.json (5 lines)>>>
   1 {
   2  "ok": true,
   3  "problems": [],
   4  "warnings": []
   5 }
<<<END FILE work/self_check.json>>>
<<<FILE work/taxonomy_coverage.csv (4 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 discogs,genre,22627,22330,297,0.9868740884783666
   3 musicbrainz,genre,0,0,0,1
   4 lastfm,genre,0,0,0,1
<<<END FILE work/taxonomy_coverage.csv>>>
<<<FILE work/taxonomy_plan.json (18 lines)>>>
   1 {
   2   "path": "task/input/schemamatching/Music_Genres_Taxonomy.csv",
   3   "canonical_column": "Genre Name",
   4   "aliases": {
   5     "Electronic": "Electronic / Dance",
   6     "Hip Hop": "Hip Hop / Rap",
   7     "Funk / Soul": "R&B / Soul",
   8     "Reggae": "Reggae / Dub",
   9     "Stage & Screen": "Soundtrack / Score",
  10     "Folk, World, & Country": "Folk",
  11     "Non-Music": "",
  12     "Brass & Military": "Classical",
  13     "Children's": ""
  14   },
  15   "list_serialization": "JSON",
  16   "multi_genre": "first listed primary genre",
  17   "unmapped": "empty, no forced category"
  18 }
<<<END FILE work/taxonomy_plan.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 53,106,000 bytes; CSV, 1,881,843 data rows; header: id1,id2
submission/correspondences.csv: 225,112 bytes; CSV, 5,991 data rows; header: id1,id2,score
submission/fused.csv: 10,325,802 bytes; CSV, 31,895 data rows; header: _id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/fusion/provenance.csv: 10,691,575 bytes; CSV, 233,394 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 75,688,131 bytes; CSV, 1,881,843 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,676,080 bytes; CSV, 37,255 data rows; header: record_id,source,cluster_id
submission/normalization/discogs.csv: 8,155,485 bytes; CSV, 22,627 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/lastfm.csv: 1,686,078 bytes; CSV, 9,865 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
submission/normalization/musicbrainz.csv: 1,606,541 bytes; CSV, 4,763 data rows; header: record_id,id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/lf_dc-685678c467fc/active_labels_latest.csv: 234,369 bytes; CSV, 2,163 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/lf_dc-685678c467fc/faiss_candidates.csv: 8,681,155 bytes; CSV, 144,040 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/lf_dc-685678c467fc/labels_final.csv: 234,369 bytes; the same bytes as work/adl/runs/lf_dc-685678c467fc/active_labels_latest.csv (shown once)
work/adl/runs/lf_dc-685678c467fc/left_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/lf_dc-685678c467fc/prefiltered_left.csv: 817,387 bytes; CSV, 3,601 data rows; header: id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/lf_dc-685678c467fc/prefiltered_left.npy: 3,687,552 bytes; binary (.npy), not opened
work/adl/runs/lf_dc-685678c467fc/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/lf_dc-685678c467fc/right_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lf_dc-685678c467fc/left_schema_map.json (shown once)
work/adl/runs/lf_dc-685678c467fc/seed_labels.csv: 7,419 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/lf_dc-685678c467fc/seed_labels_internal.csv: 4,671 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_dc-e29bd3d301be/active_labels_latest.csv: 198,887 bytes; CSV, 1,842 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc-e29bd3d301be/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-685678c467fc/entity_definition.txt (shown once)
work/adl/runs/mb_dc-e29bd3d301be/faiss_candidates.csv: 9,116,454 bytes; CSV, 150,440 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_dc-e29bd3d301be/labels_final.csv: 162,012 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/mb_dc-e29bd3d301be/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-e29bd3d301be/prefiltered_left.csv: 1,237,063 bytes; CSV, 3,761 data rows; header: id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/mb_dc-e29bd3d301be/prefiltered_left.npy: 3,851,392 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-e29bd3d301be/right_full.npy: 23,170,176 bytes; binary (.npy), not opened
work/adl/runs/mb_dc-e29bd3d301be/right_schema_map.json: 147 bytes; the same bytes as work/adl/runs/mb_dc-e29bd3d301be/left_schema_map.json (shown once)
work/adl/runs/mb_dc-e29bd3d301be/seed_labels.csv: 7,427 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_dc-e29bd3d301be/seed_labels_internal.csv: 4,637 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/mb_lf-93f8505dda09/entity_definition.txt: 121 bytes; the same bytes as work/adl/runs/lf_dc-685678c467fc/entity_definition.txt (shown once)
work/adl/runs/mb_lf-93f8505dda09/faiss_candidates.csv: 7,761,014 bytes; CSV, 132,160 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mb_lf-93f8505dda09/left_full.npy: 4,877,440 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-93f8505dda09/left_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lf_dc-685678c467fc/left_schema_map.json (shown once)
work/adl/runs/mb_lf-93f8505dda09/prefiltered_left.csv: 1,089,566 bytes; CSV, 3,304 data rows; header: id,name,artist,release-date,release-country,label,genre,tracks,duration
work/adl/runs/mb_lf-93f8505dda09/prefiltered_left.npy: 3,383,424 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-93f8505dda09/right_full.npy: 10,101,888 bytes; binary (.npy), not opened
work/adl/runs/mb_lf-93f8505dda09/right_schema_map.json: 93 bytes; the same bytes as work/adl/runs/lf_dc-685678c467fc/left_schema_map.json (shown once)
work/adl/runs/mb_lf-93f8505dda09/seed_labels.csv: 7,204 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mb_lf-93f8505dda09/seed_labels_internal.csv: 4,570 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/audit.json: 10,729 bytes; JSON object of 5 keys, the first key "records_covered", values list / number
work/emb/all.npy: 38,149,248 bytes; binary (.npy), not opened
work/emb/discogs.npy: 23,170,176 bytes; binary (.npy), not opened
work/emb/lastfm.npy: 10,101,888 bytes; binary (.npy), not opened
work/emb/musicbrainz.npy: 4,877,440 bytes; binary (.npy), not opened
work/embed_discogs.log: 2,078 bytes; text, 90 lines
work/features.npy: 263,458,148 bytes; binary (.npy), not opened
work/inspect_positive.txt: 31,544 bytes; text, 226 lines
work/inspect_trained.txt: 31,513 bytes; text, 226 lines
work/label_input/discogs.csv: 7,830,201 bytes; CSV, 22,627 data rows; header: id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_input/lastfm.csv: 1,564,094 bytes; CSV, 9,865 data rows; header: id,name,artist,release-date,release-country,label,genre,tracks,duration
work/label_input/musicbrainz.csv: 1,544,152 bytes; CSV, 4,763 data rows; header: id,name,artist,release-date,release-country,label,genre,tracks,duration
work/labels_lf_dc.log: 2,612 bytes; text, 55 lines
work/labels_mb_dc.log: 2,730 bytes; text, 57 lines
work/labels_train.csv: 136,606 bytes; CSV, 2,832 data rows; header: id1,id2,label,source_pair
work/labels_val.csv: 45,645 bytes; CSV, 944 data rows; header: id1,id2,label,source_pair
work/matcher.cbm: 251,736 bytes; not UTF-8 text, not shown
work/model_config.json: 3,290 bytes; JSON object of 7 keys, the first key "thresholds", values list / number / object
work/pairs.npy: 15,054,872 bytes; binary (.npy), not opened
work/scores.npy: 7,527,500 bytes; binary (.npy), not opened
work/training.log: 3,291 bytes; text, 113 lines
work/validation_predictions.csv: 66,785 bytes; CSV, 944 data rows; header: id1,id2,label,source_pair,score,decision