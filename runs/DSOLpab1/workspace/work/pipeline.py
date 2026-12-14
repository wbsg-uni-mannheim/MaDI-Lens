#!/usr/bin/env python3
"""Deterministic, workspace-only scholarly publication integration."""
import os
os.environ.setdefault('OMP_NUM_THREADS', '8')
os.environ.setdefault('OPENBLAS_NUM_THREADS', '8')
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / 'work/pylibs'))
import csv, json, re, html, unicodedata, collections, itertools, math, time
import numpy as np
from unidecode import unidecode
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sparse_dot_topn import sp_matmul_topn

OUT = ROOT / 'submission'
ATTRS = list(json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties'])
MAP = {
 'crossref': ['id','work_type','title_text','contributor_names','issued_year','container_title','volume_id','issue_id','page_first','page_last','reference_total','cited_total'],
 'dblp': ['id','entry_type','publication_title','author_list','pub_year','venue_name','volume_no','issue_no','page_start','page_finish',None,None],
 'open_alex': ['id','work_kind','display_title','authors_list','year_published','source_name','volume_tag','issue_tag','start_page','end_page','refs_count','citations_count']
}
SOURCES = list(MAP)
DASHES = str.maketrans({c:'-' for c in '‐‑‒–—−'})

def log(*args): print(time.strftime('%H:%M:%S'),*args,flush=True)

def write_csv(name, header, rows):
 p=OUT/name; p.parent.mkdir(parents=True,exist_ok=True)
 tmp=p.with_name(p.name+'.tmp')
 with tmp.open('w',newline='') as f:
  w=csv.writer(f); w.writerow(header); w.writerows(rows)
 os.replace(tmp,p)

def clean(x):
 if x is None:return ''
 x=html.unescape(str(x))
 # Inline styling must not concatenate surrounding prose words.
 x=re.sub(r'(?<=\w)</?(?:i|b|em|strong|scp)(?:\s[^>]*)?>(?=\w)',' ',x)
 x=re.sub(r'</?[A-Za-z][^>]*>','',x)
 x=re.sub(r'</?[A-Za-z][^>]*$','',x)
 x=unicodedata.normalize('NFKC',x).translate(DASHES)
 x=re.sub(r'\s+',' ',x).strip()
 return '' if x.casefold() in {'none','null','nan','n/a'} else x

def words(x): return re.sub(r'[^a-z0-9]+',' ',unidecode(x).lower()).strip()
def compact(x):return words(x).replace(' ','')

def normalize(src,r):
 n={a:clean(r.get(k)) if k else '' for a,k in zip(ATTRS,MAP[src])}
 a=r.get(MAP[src][3]) or []
 if isinstance(a,str): a=[a]
 a=[re.sub(r'\s+\d{4}$','',clean(s)).strip() for s in a]
 n['authors']=[s for s in a if s]
 # DBLP appends a bibliographic terminating period, unlike the other sources.
 if src=='dblp' and n['title'].endswith('.') and not n['title'].endswith('...'):
  n['title']=n['title'][:-1]
 n['type']={'journal-article':'article','proceedings-article':'inproceedings','book-section':'incollection'}.get(n['type'],n['type'])
 for k in ['publication_year','referenced_works_count','cited_by_count']:
  if n[k]:
   try:n[k]=str(int(float(n[k])))
   except ValueError:n[k]=''
 n['_match_year']=int(n['publication_year']) if n['publication_year'] else 0
 if n['_match_year'] and not 2018<=n['_match_year']<=2020:n['publication_year']=''
 for k in ['volume','issue','first_page','last_page']:
  n[k]=re.sub(r'^(\d+)\.0$',r'\1',n[k])
 for k in ['first_page','last_page']:
  n[k]=n[k].lstrip('#').replace(':','-')
 return n

def serial(x):return (json.dumps(x,ensure_ascii=False) if x else '') if isinstance(x,list) else x

def load():
 records=[]; spans={}
 for s in SOURCES:
  start=len(records)
  with (ROOT/f'task/input/data/{s}.jsonl').open() as f:
   for line in f:
    r=normalize(s,json.loads(line));r['_source']=s; records.append(r)
  spans[s]=(start,len(records))
  write_csv(Path('normalization')/(s+'.csv'),['record_id']+ATTRS,([r['id']]+[serial(r[a]) for a in ATTRS] for r in records[start:]))
 write_csv(Path('sm_mapping.csv'),['source_dataset','source_column','target_dataset','target_column','score'],([s,k,'papers',a,1] for s in SOURCES for a,k in zip(ATTRS,MAP[s]) if k))
 return records,spans

def prepare(rs):
 for r in rs:
  r['_title']=words(r['title']);r['_compact']=compact(r['title']);r['_tokens']=set(r['_title'].split())
  r['_authors']=[words(a) for a in r['authors']]
  r['_surnames']=[a.split()[-1] for a in r['_authors'] if a]
  r['_journal']=words(r['journal'])
  r['_year']=r.get('_match_year',int(r['publication_year']) if r['publication_year'] else 0)
  r['_main']=compact(r['title'].split(':')[0])
  r['_numbers']=set(re.findall(r'\d+',r['_title']))
  part=re.search(r'\bpart\s+(\d+|i{1,3}|iv|v)\b',r['_title'])
  r['_part']=part.group(1) if part else ''
  r['_asig']=tuple(sorted(' '.join(sorted(a.split())) for a in r['_authors']))
  j=r['_journal']
  serial=any(w in j for w in ['proceedings of the acm on','proceedings of acm on','proceedings of the vldb','proc acm','proc vldb'])
  r['_venue_kind']=('conference' if r['type']=='inproceedings' else 'journal' if serial or (r['_source']=='dblp' and j) else 'conference' if any(w in j for w in ['proceedings','conference','symposium','workshop']) else 'journal' if j else '')
 # Learn abbreviation equivalence from unambiguous exact-title anchors only.
 idx=collections.defaultdict(list)
 for i,r in enumerate(rs):
  if len(r['_compact'])>=35:idx[r['_compact']].append(i)
 votes=collections.defaultdict(collections.Counter)
 for ids in idx.values():
  counts=collections.Counter(rs[i]['_source'] for i in ids)
  if max(counts.values())>1:continue
  for i,j in itertools.combinations(ids,2):
   a,b=rs[i],rs[j]
   if a['_source']!='dblp':a,b=b,a
   if a['_source']!='dblp' or not a['_journal'] or not b['_journal']:continue
   if abs(a['_year']-b['_year'])>2:continue
   votes[a['_journal']][b['_journal']]+=1
 aliases={}
 for j,c in votes.items():
  key,n=c.most_common(1)[0]
  if n>=2 and n/sum(c.values())>=.8:aliases[j]=key
 for r in rs:
  if r['_source']=='dblp':r['_journal']=aliases.get(r['_journal'],r['_journal'])
 acount=collections.Counter((r['_source'],r['_year'],r['_asig']) for r in rs)
 for r in rs:r['_author_occurrences']=acount[r['_source'],r['_year'],r['_asig']]
 log('learned venue abbreviations',len(aliases))

def blocking(rs,spans):
 pairs=set()
 def add(a,b):
  if rs[a]['_source']!=rs[b]['_source']:
   pairs.add((min(a,b),max(a,b)))
 def block(keys,maxsize=100):
  idx=collections.defaultdict(list)
  for i,r in enumerate(rs):
   for k in set(keys(r)):
    if k:idx[k].append(i)
  ct=0
  for ids in idx.values():
   if 1<len(ids)<=maxsize:
    for a,b in itertools.combinations(ids,2):add(a,b)
  log('block',len(idx),'pairs',len(pairs))
 block(lambda r:[r['_compact']] if r['_compact'] else [],200)
 block(lambda r:[r['_compact'][:32]] if len(r['_compact'])>=32 else [],100)
 block(lambda r:[tuple(sorted(r['_surnames']))] if len(r['_surnames'])>=2 else [],90)
 block(lambda r:[(a,r['_year']+d) for a in r['_authors'][:2] if len(a)>5 for d in [0,1]],150)
 block(lambda r:[(a.split()[-1],a[0],r['_year']+d) for a in r['_authors'][:2] if len(a)>5 for d in [0,1]],150)
 block(lambda r:[(r['_journal'],r['volume'],r['first_page'])] if r['_journal'] and r['volume'] and r['first_page'] and r['first_page']!='1' else [],60)
 # Bidirectional top-k word retrieval recovers subtitles, missing words and markup damage.
 vec=TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True,dtype=np.float32,token_pattern=r'(?u)\b\w+\b')
 x=vec.fit_transform([r['_title'] for r in rs])
 for a,b in itertools.combinations(SOURCES,2):
  a0,a1=spans[a];b0,b1=spans[b]
  for st,en,ot,oe in [(a0,a1,b0,b1),(b0,b1,a0,a1)]:
   sim=sp_matmul_topn(x[st:en],x[ot:oe].T.tocsr(),top_n=6,threshold=.12,sort=True,n_threads=8)
   for i in range(en-st):
    for j in sim.indices[sim.indptr[i]:sim.indptr[i+1]]:add(st+i,ot+int(j))
  log('tfidf',a,b,'pairs',len(pairs))
 pairs=sorted(pairs)
 write_csv(Path('blocking/candidates.csv'),['id1','id2'],((rs[i]['id'],rs[j]['id']) for i,j in pairs))
 return pairs

def author_similarity(a,b):
 aa=a['_authors'];bb=b['_authors']
 if not aa or not bb:return -1
 # Surname + compatible given initial handles initials, accents and name ordering.
 def ns(x,y):
  if x==y:return 1.
  xx=x.split(); yy=y.split()
  if not xx or not yy:return 0.
  if sorted(xx)==sorted(yy):return 1.
  if xx[-1]==yy[-1]:
   if xx[0][0]==yy[0][0]:return .95
   if xx[0] in yy or yy[0] in xx:return .85
   return .7
  return .8 if fuzz.ratio(x,y)>88 else 0.
 if len(aa)>len(bb):aa,bb=bb,aa
 vals=[max(ns(x,y) for y in bb) for x in aa]
 # Lower weight on long-list omissions, while penalizing one-name collisions.
 return sum(vals)/len(aa) * (.75+.25*len(aa)/len(bb))

def feature(a,b):
 t1=a['_title'];t2=b['_title']; c1=a['_compact'];c2=b['_compact']
 exact=bool(c1 and c1==c2)
 tr=fuzz.ratio(t1,t2)/100 if t1 and t2 else 0.
 ts=fuzz.token_set_ratio(t1,t2)/100 if t1 and t2 else 0.
 short=min(len(c1),len(c2));long=max(len(c1),len(c2))
 prefix=bool(short>=12 and (c1.startswith(c2) or c2.startswith(c1)))
 au=author_similarity(a,b)
 yd=abs(a['_year']-b['_year'])
 j1=a['_journal'];j2=b['_journal'];jr=fuzz.ratio(j1,j2)/100 if j1 and j2 else -1
 eq=[];ne=[]
 for k in ['volume','issue','first_page','last_page']:
  if a[k] and b[k]:(eq if a[k]==b[k] else ne).append(k)
 main=bool(len(a['_main'])>=3 and a['_main']==b['_main'] and (c1==a['_main'] or c2==b['_main']))
 return dict(exact=exact,tr=tr,ts=ts,short=short,long=long,prefix=prefix,main=main,au=au,yd=yd,jr=jr,eq=eq,ne=ne)

def hard_conflict(a,b,f):
 if f['jr']>=0 and f['jr']<.5:return True
 eq,ne=f['eq'],f['ne']
 if 'volume' in ne and not ('first_page' in eq and 'last_page' in eq):return True
 if 'first_page' in ne and 'last_page' in ne:
  local=False
  if 'dblp' in {a['_source'],b['_source']} and not a['journal'] and not b['journal']:
   try:local=(int(a['last_page'])-int(a['first_page'])==int(b['last_page'])-int(b['first_page']))
   except ValueError:pass
  if not local:return True
 ka,kb=a['_venue_kind'],b['_venue_kind']
 if ka and kb and ka!=kb:return True
 if (a['type']=='erratum')!=(b['type']=='erratum'):return True
 if (a['type'] in {'preprint','posted-content'})!=(b['type'] in {'preprint','posted-content'}):return True
 return False

def decide(a,b,f):
 ex,tr,ts,au=f['exact'],f['tr'],f['ts'],f['au']
 yd,jr,eq,ne=f['yd'],f['jr'],f['eq'],f['ne']
 title_missing=not a['_title'] or not b['_title']
 unique_authors=(a['_author_occurrences']==b['_author_occurrences']==1 and min(len(a['_authors']),len(b['_authors']))>=2)
 short_prefix=(f['short']>=3 and (a['_compact'].startswith(b['_compact']) or b['_compact'].startswith(a['_compact'])))
 if ex:
  if f['short']>=25:
   accept=not(au>=0 and au<.2) and yd<=2
  else:accept=au>=.65 and yd<=1
  score=.98 if accept else .6
 elif (short_prefix or title_missing) and unique_authors and au>=.97 and yd==0:
  accept=True;score=.86
 elif f['main'] and au>=.88 and yd<=1:
  accept=True;score=.94
 elif tr>=.93 and au>=.45 and yd<=2:
  accept=True;score=.95
 elif tr>=.85 and au>=.78 and yd<=2:
  accept=True;score=.92
 elif ts>=.96 and au>=.8 and f['short']>=18 and yd<=2:
  accept=True;score=.9
 elif f['prefix'] and au>=.8 and yd<=2:
  accept=True;score=.88
 elif tr>=.97 and f['short']>=35 and yd<=1 and (jr>.75 or len(eq)>=2 or au<0):
  accept=True;score=.9
 elif (title_missing or f['short']<12) and au>=.93 and yd<=1 and 'volume' in eq and jr>.9 and not ne:
  accept=True;score=.86
 elif (title_missing or f['short']<12) and au>=.95 and yd<=1 and len(eq)>=2 and jr>.65:
  accept=True;score=.83
 else:
  accept=False
  score=min(.79, .55*max(tr,ts*.9)+.27*max(0,au)+.08*(yd==0)+.05*max(0,jr))
 # Venue, pagination, type and numbered-title contradictions identify versions.
 veto=hard_conflict(a,b,f)
 # A numbered part, annual editorial or extended abstract is not the same work.
 if not ex and not f['prefix'] and not f['main'] and a['_numbers'] and b['_numbers'] and a['_numbers']!=b['_numbers'] and f['short']/max(1,f['long'])>.75:
  veto=True
 ext={'extended abstract','short paper','demo paper','demonstration','poster abstract','correction to','corrigendum','erratum'}
 if any((s in a['_title'])!=(s in b['_title']) for s in ext) and not f['main']:veto=True
 if not ex and not f['main'] and not f['prefix'] and tr<.97 and yd>0 and not ('volume' in eq and jr>.8):veto=True
 truncated_support=(short_prefix or title_missing) and unique_authors and au>=.97 and yd==0
 if not ex and not f['main'] and not f['prefix'] and tr<.93 and jr<0 and not eq and not truncated_support:veto=True
 if a['_part'] and b['_part'] and a['_part']!=b['_part']:veto=True
 if 'issue' in ne and not ex and not f['main'] and not f['prefix'] and tr<.97 and 'first_page' not in eq:
  ia,ib=a['issue'].lower(),b['issue'].lower()
  if ia!='supplement' and ib!='supplement' and not (ia in ib or ib in ia):veto=True
 if accept and veto:accept=False;score=.61
 if accept:
  # Continuous evidence breaks ties among repeated identical titles.
  strength=(.016*max(au,0)+.012*(yd==0)+.016*max(jr,0)+.006*len(eq)-.008*len(ne))
  strength+=.006*(a['_authors']==b['_authors'])
  base=.915 if ex else .895 if f['main'] else .885 if tr>=.93 else .865
  score=min(.999,base+strength)
 return score,int(accept)

def matching(rs,pairs):
 accepted=[];scored=[]
 for n,(i,j) in enumerate(pairs):
  a,b=rs[i],rs[j]; f=feature(a,b);score,d=decide(a,b,f)
  scored.append((a['id'],b['id'],f'{score:.6f}',d))
  if d:accepted.append((score,i,j))
  if n%300000==0:log('scored',n,'accepted',len(accepted))
 write_csv(Path('matching/scored_pairs.csv'),['id1','id2','score','decision'],scored)
 return accepted

def cluster(rs,accepted):
 parent=list(range(len(rs)));members={i:{rs[i]['_source']:i} for i in range(len(rs))}
 def find(i):
  while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  return i
 edges=[]; rejected=[]
 for score,i,j in sorted(accepted,key=lambda z:(-z[0],z[1],z[2])):
  ri,rj=find(i),find(j)
  if ri==rj:edges.append((i,j,score));continue
  if set(members[ri])&set(members[rj]):rejected.append((i,j,score));continue
  conflict=False
  for u in members[ri].values():
   for v in members[rj].values():
    if hard_conflict(rs[u],rs[v],feature(rs[u],rs[v])):conflict=True;break
   if conflict:break
  if conflict:rejected.append((i,j,score));continue
  parent[rj]=ri;members[ri].update(members.pop(rj));edges.append((i,j,score))
 clusters=collections.defaultdict(list)
 for i in range(len(rs)):clusters[find(i)].append(i)
 clusters=sorted(clusters.values(),key=lambda v:rs[min(v)]['id'])
 write_csv(Path('correspondences.csv'),['id1','id2','score'],((rs[i]['id'],rs[j]['id'],f'{s:.6f}') for i,j,s in sorted(edges)))
 log('clusters',len(clusters),'sizes',dict(collections.Counter(map(len,clusters))),'edges',len(edges),'conflicting edges',len(rejected))
 return clusters,rejected

PREFER={
 'id':['crossref','dblp','open_alex'],
 'type':['dblp','crossref','open_alex'],
 'title':['crossref','open_alex','dblp'],
 'authors':['dblp','crossref','open_alex'],
 'publication_year':['dblp','crossref','open_alex'],
 'journal':['crossref','open_alex','dblp'],
 'volume':['crossref','dblp','open_alex'],
 'issue':['crossref','dblp','open_alex'],
 'first_page':['crossref','open_alex','dblp'],
 'last_page':['crossref','open_alex','dblp'],
 'referenced_works_count':['open_alex','crossref','dblp'],
 'cited_by_count':['open_alex','crossref','dblp']}

def fuse(rs,clusters):
 fused=[];membership=[];prov=[]
 for ids in clusters:
  cid=rs[min(ids)]['id'];row={'_id':cid}
  for i in ids:membership.append([rs[i]['id'],rs[i]['_source'],cid])
  for a in ATTRS:
   options=[rs[i] for i in ids if rs[i][a]]
   options.sort(key=lambda r:PREFER[a].index(r['_source']))
   chosen=options[0] if options else None
   if chosen and a=='title':
    for r in options:
     if len(r['_compact'])>len(chosen['_compact'])*1.15 and r['_compact'].startswith(chosen['_compact']):chosen=r
   if chosen and a=='authors':
    for r in options:
     if len(r['authors'])>len(chosen['authors']) and author_similarity(chosen,r)>=.82:chosen=r
   if chosen and a in {'volume','issue','first_page','last_page'} and len(options)>=3:
    counts=collections.Counter(r[a] for r in options)
    val,n=counts.most_common(1)[0]
    if n>=2:chosen=next(r for r in options if r[a]==val)
   if chosen and a=='referenced_works_count' and chosen[a]=='0':
    chosen=next((r for r in options if int(r[a])>0),chosen)
   val=chosen[a] if chosen else ''
   row[a]=serial(val)
   if options:prov.append([cid,a,'|'.join(r['id'] for r in options if r[a]==val)])
  fused.append([row['_id']]+[row[a] for a in ATTRS])
 write_csv(Path('membership.csv'),['record_id','source','cluster_id'],membership)
 write_csv(Path('fused.csv'),['_id']+ATTRS,fused)
 write_csv(Path('fusion/provenance.csv'),['_id','attribute','record_ids'],prov)

def main():
 rs,spans=load();log('normalized',len(rs));prepare(rs)
 pairs=blocking(rs,spans);accepted=matching(rs,pairs);clusters,rejected=cluster(rs,accepted);fuse(rs,clusters)
 stats={'records':len(rs),'source_counts':{s:b-a for s,(a,b) in spans.items()},'candidates':len(pairs),'pair_decisions':len(accepted),'clusters':len(clusters),'cluster_sizes':dict(collections.Counter(map(len,clusters))),'source_conflicts':len(rejected)}
 (ROOT/'work/stats.json').write_text(json.dumps(stats,indent=2))
 sizes=collections.Counter(map(len,clusters))
 summary='\n'.join([
  f"- Input records: **{len(rs):,}** (Crossref {stats['source_counts']['crossref']:,}; DBLP {stats['source_counts']['dblp']:,}; OpenAlex {stats['source_counts']['open_alex']:,}).",
  f"- Exported and scored candidates: **{len(pairs):,}**.",
  f"- Initial positive pair decisions: **{len(accepted):,}**.",
  f"- Accepted correspondence edges: **{len(accepted)-len(rejected):,}**; edges excluded by component constraints: **{len(rejected):,}**.",
  f"- Fused entities: **{len(clusters):,}** ({sizes[3]:,} three-source, {sizes[2]:,} two-source, {sizes[1]:,} singleton).",
  f"- Entities with no available member title: **{sum(not any(rs[i]['title'] for i in ids) for ids in clusters):,}**."
 ])
 report=(ROOT/'work/report.md').read_text().replace('{{RUN_STATISTICS}}',summary)
 tmp=OUT/'report.md.tmp';tmp.write_text(report);os.replace(tmp,OUT/'report.md')
 log('done',stats)

if __name__=='__main__':main()
