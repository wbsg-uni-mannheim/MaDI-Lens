import sys, csv, json, collections, random, importlib.util
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('pipe',ROOT/'work/pipeline.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
rs=[]
for src in p.SOURCES:
 for r in csv.DictReader(open(ROOT/f'submission/normalization/{src}.csv')):
  r.pop('record_id');r['authors']=json.loads(r['authors']) if r['authors'] else [];r['_source']=src;rs.append(r)
p.prepare(rs);ix={r['id']:r for r in rs}
cs=collections.defaultdict(list)
for r in csv.DictReader(open(ROOT/'submission/membership.csv')):cs[r['cluster_id']].append(r['record_id'])
cluster={r:c for c,ids in cs.items() for r in ids}
print('SIZES',collections.Counter(map(len,cs.values())))
for a in p.ATTRS:
 agree=collections.Counter();examples=[]
 for ids in cs.values():
  rr=[ix[r] for r in ids]
  for x,y in __import__('itertools').combinations(rr,2):
   if not x[a] or not y[a]:continue
   if a=='authors': xx=set(map(p.words,x[a]));yy=set(map(p.words,y[a]))
   else:xx=p.words(x[a]);yy=p.words(y[a])
   key=(x['_source'],y['_source'],xx==yy)
   agree[key]+=1
 print('AGREEMENT',a,dict(agree))
random.seed(8)
low=[];rejected=[];singlebest={};paircounts=collections.Counter()
for row in csv.DictReader(open(ROOT/'submission/matching/scored_pairs.csv')):
 a,b=ix[row['id1']],ix[row['id2']];score=float(row['score'])
 if row['decision']=='1':
  paircounts[a['_source'],b['_source']]+=1
  f=p.feature(a,b)
  if f['tr']<.85 or (f['jr']>=0 and f['jr']<.35) or len(f['ne'])>=3:low.append((a['id'],b['id'],f))
 elif score>.7 and cluster[a['id']]!=cluster[b['id']]:
  f=p.feature(a,b)
  if f['au']>.7:rejected.append((a['id'],b['id'],f))
 for x,y in [(a,b),(b,a)]:
  if len(cs[cluster[x['id']]])==1 and score>singlebest.get(x['id'],(-1,None))[0]:singlebest[x['id']]=(score,y['id'])
print('PAIRCOUNTS',paircounts)
def show(a,b,f):
 print('\nPAIR',a,b,f)
 for r in [ix[a],ix[b]]:print({k:v for k,v in r.items() if not k.startswith('_')})
print('\nLOW ACCEPT',len(low))
for a,b,f in random.sample(low,min(65,len(low))):show(a,b,f)
print('\nHIGH REJECT',len(rejected))
for a,b,f in random.sample(rejected,min(65,len(rejected))):show(a,b,f)
print('\nSINGLETON BEST',len(singlebest))
for a,(s,b) in sorted(singlebest.items(),key=lambda v:-v[1][0])[:70]:show(a,b,p.feature(ix[a],ix[b]))
json.dump({'low':low,'rejected':rejected,'singlebest':singlebest},open(ROOT/'work/diagnostics.json','w'))
