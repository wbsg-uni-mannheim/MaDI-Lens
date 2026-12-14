import csv,json,re,itertools,collections,pickle,sys,os
from pathlib import Path
import numpy as np
from rapidfuzz import fuzz,process
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors
from normalize import ROOT,MAP,ATTR,key,write_csv
SOURCES=sorted(MAP)
def load():
 rows=[];groups={}
 for s in SOURCES:
  group=[]
  for r in csv.DictReader((ROOT/f'submission/normalization/{s}.csv').open()):
   r['source']=s;r['i']=len(rows);group.append(r['i'])
   for a in ['name','artist']:r[a+'_key']=key(r[a])
   r['title_base']=re.sub(r'\b(?:album|ep|single)\b','',re.sub(r'\([^)]*\)|\[[^]]*\]','',r['name_key'])).strip()
   r['tracklist']=[key(t) for t in json.loads(r['tracks'] or '[]')]
   r['trackset']=set(r['tracklist'])-{'untitled','unknown','intro','outro',''}
   r['trackbase']={re.sub(r'\s*\([^)]*\)','',t).strip() for t in json.loads(r['tracks'] or '[]')}
   r['trackbase']={key(t) for t in r['trackbase']}-{'untitled','unknown','intro','outro',''}
   r['dur']=int(r['duration'] or 0)
   rows.append(r)
  groups[s]=np.array(group)
 return rows,groups

def block():
 rows,groups=load();pairs=set();stats=[]
 def add(i,j):
  if i!=j and rows[i]['source']!=rows[j]['source']:pairs.add((min(i,j),max(i,j)))
 # Exact title and artist blocks are complementary: titles recover abbreviated artists.
 for field in ['name_key','artist_key']:
  idx=collections.defaultdict(list)
  for r in rows:
   if r[field]:idx[r[field]].append(r['i'])
  before=len(pairs)
  for v in idx.values():
   if len(v)>1200:continue
   for i,j in itertools.combinations(v,2):add(i,j)
  stats.append([field,len(pairs)-before])
 # Rare track anchors recover differently titled issues and misspellings.
 idx=collections.defaultdict(list)
 for r in rows:
  for t in r['trackset']:
   if len(t)>5:idx[t].append(r['i'])
 before=len(pairs)
 for v in idx.values():
  if 1<len(v)<=35:
   for i,j in itertools.combinations(v,2):add(i,j)
 stats.append(['rare_track',len(pairs)-before])
 emb=np.concatenate([np.load(ROOT/f'work/emb/{s}.npy') for s in SOURCES]);emb=emb/np.maximum(np.linalg.norm(emb,axis=1,keepdims=True),1e-9)
 np.save(ROOT/'work/emb/all.npy',emb)
 for kind,texts,k in [('joint',[r['artist_key']+' '+r['name_key'] for r in rows],12),('title',[r['name_key'] for r in rows],8),('embedding',None,15)]:
  before=len(pairs)
  if texts is not None:
   vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=2,sublinear_tf=True,dtype=np.float32)
   X=vec.fit_transform(texts)
  else:X=emb
  for sa,sb in itertools.permutations(SOURCES,2):
   a,b=groups[sa],groups[sb]
   nn=NearestNeighbors(n_neighbors=k,metric='cosine',algorithm='brute',n_jobs=2).fit(X[b])
   for start in range(0,len(a),500):
    inds=a[start:start+500];ds,js=nn.kneighbors(X[inds])
    for ii,dist,nb in zip(inds,ds,js):
     for d,jj in zip(dist,nb):
      if kind=='embedding' or d<.92:add(int(ii),int(b[jj]))
  stats.append([kind,len(pairs)-before]);print(kind,len(pairs),flush=True)
 pairs=np.array(sorted(pairs),dtype=np.int32);np.save(ROOT/'work/pairs.npy',pairs)
 write_csv('submission/blocking/candidates.csv',['id1','id2'],({'id1':rows[i]['id'],'id2':rows[j]['id']} for i,j in pairs))
 diagnostic={'contributions':stats,'count':len(pairs),'by_source_pair':{},'records':len(rows)}
 for sa,sb in itertools.combinations(SOURCES,2):
  sub=[(i,j) for i,j in pairs if rows[i]['source']==sa and rows[j]['source']==sb]
  cnt=collections.Counter(i for p in sub for i in p)
  diagnostic['by_source_pair'][sa+'__'+sb]={'candidates':len(sub),'all_pairs':len(groups[sa])*len(groups[sb]),'zero_candidates':sum(i not in cnt for i in np.concatenate([groups[sa],groups[sb]])),'degree_quantiles':np.quantile(list(cnt.values()),[0,.5,.9,.99,1]).tolist()}
 (ROOT/'work/blocking_diagnostics.json').write_text(json.dumps(diagnostic,indent=2))
 return rows,groups,pairs

FEATURES=['name_ratio','name_tokens','name_set','name_partial','artist_ratio','artist_tokens','artist_set','artist_partial','artist_initial','name_exact','artist_exact','tracks_jaccard','tracks_containment','tracks_count_ratio','tracks_count_delta','tracks_fuzzy','tracks_base_jaccard','tracks_present','duration_abs','duration_rel','duration_present','year_delta','date_exact','country_equal','dates_present','countries_present','embedding','pair_discogs_lastfm','pair_discogs_musicbrainz','pair_lastfm_musicbrainz','name_length_ratio','artist_length_ratio','track_order_equal','duration_close','title_edition_conflict']
def initial_score(a,b):
 def init(x):return ''.join(t[0] for t in x.split() if t)
 aa,bb=a.split(),b.split()
 if not aa or not bb:return 0
 if a==b:return 1
 if init(a)==init(b):return .9
 if len(aa)==len(bb) and all(x==y or (len(x)==1 and y.startswith(x)) or (len(y)==1 and x.startswith(y)) for x,y in zip(aa,bb)):return 1
 if aa[0]==bb[0] and len(a.split())>1 and len(b.split())>1:return .65
 return 0

def features(a,b,emb):
 n,m=a['name_key'],b['name_key'];u,v=a['artist_key'],b['artist_key']
 s,t=a['trackset'],b['trackset'];inter=len(s&t);both=bool(s and t)
 jac=inter/max(1,len(s|t)) if both else -1;contain=inter/max(1,min(len(s),len(t))) if both else -1
 d,e=a['dur'],b['dur'];db=bool(d and e)
 da,dd=a['release-date'],b['release-date'];yb=bool(da and dd)
 ca,cb=a['release-country'],b['release-country']
 ar=fuzz.ratio(u,v)/100;nr=fuzz.ratio(n,m)/100
 fuzzy=-1
 if both and (nr>.4 or ar>.5 or jac>.1):
  if jac==1:fuzzy=1
  else:
   small,large=(s,t) if len(s)<len(t) else (t,s)
   fuzzy=sum((process.extractOne(z,large,scorer=fuzz.ratio) or ('',0))[1] for z in small)/100/len(small)
 bas=len(a['trackbase']&b['trackbase'])/max(1,len(a['trackbase']|b['trackbase'])) if both else -1
 sp={a['source'],b['source']}
 editions=['deluxe','expanded','remaster','bonus','live','instrumental','karaoke','acoustic']
 return [nr,fuzz.token_sort_ratio(n,m)/100,fuzz.token_set_ratio(n,m)/100,fuzz.partial_ratio(n,m)/100,
 ar,fuzz.token_sort_ratio(u,v)/100,fuzz.token_set_ratio(u,v)/100,fuzz.partial_ratio(u,v)/100,initial_score(u,v),int(n==m),int(u==v),jac,contain,min(len(s),len(t))/max(1,max(len(s),len(t))) if both else -1,abs(len(s)-len(t)) if both else -1,fuzzy,bas,int(both),abs(d-e) if db else -1,abs(d-e)/max(d,e) if db else -1,int(db),abs(int(da[:4])-int(dd[:4])) if yb else -1,int(da==dd) if yb else -1,int(ca==cb) if ca and cb else -1,int(yb),int(bool(ca and cb)),float(emb[a['i']]@emb[b['i']]),int(sp=={'discogs','lastfm'}),int(sp=={'discogs','musicbrainz'}),int(sp=={'lastfm','musicbrainz'}),min(len(n),len(m))/max(1,max(len(n),len(m))),min(len(u),len(v))/max(1,max(len(u),len(v))),int(a['tracklist']==b['tracklist']) if both else -1,int(abs(d-e)<=5) if db else -1,sum((z in n)!=(z in m) for z in editions)]

def featurize():
 rows,groups=load();pairs=np.load(ROOT/'work/pairs.npy');emb=np.load(ROOT/'work/emb/all.npy')
 X=np.empty((len(pairs),len(FEATURES)),dtype=np.float32)
 for q,(i,j) in enumerate(pairs):
  X[q]=features(rows[i],rows[j],emb)
  if q%100000==0:print('features',q,len(pairs),flush=True)
 np.save(ROOT/'work/features.npy',X)
 (ROOT/'work/feature_names.json').write_text(json.dumps(FEATURES))
if __name__=='__main__':
 if sys.argv[1]=='block':block()
 elif sys.argv[1]=='features':featurize()
