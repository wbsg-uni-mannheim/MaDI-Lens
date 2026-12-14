import ast,csv,json,re,unicodedata,math,hashlib,os
from pathlib import Path
from collections import Counter,defaultdict
from decimal import Decimal,InvalidOperation
from urllib.parse import unquote
import numpy as np
from rapidfuzz import fuzz,process
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neighbors import NearestNeighbors

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'submission';WORK=ROOT/'work'
SCHEMA=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
ATTR=list(SCHEMA)
SOURCES=['dbpedia','forbes','fullcontact']
MAPPINGS={
 'dbpedia':{'entity_uri':'id','org_name':'name','established':'founded','nation':'country','headquarters':'city','sector':'industry','keypeople_name':'keypeople','total_assets_val':'assets','annual_income':'revenue'},
 'forbes':{'forbes_url':'id','company':'name','region':'country','business_segment':'industry','asset_value':'assets','sales_figure':'revenue'},
 'fullcontact':{'Attribute_1':'id','Attribute_2':'name','Attribute_3':'country','Attribute_4':'city','Attribute_5':'keypeople','Attribute_6':'founded'}}

def write_csv(path,fields,rows):
 path.parent.mkdir(parents=True,exist_ok=True)
 tmp=path.with_suffix(path.suffix+'.tmp')
 with tmp.open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
 os.replace(tmp,path)

def ascii_text(x):
 return ''.join(c for c in unicodedata.normalize('NFKD',x) if not unicodedata.combining(c)).casefold().replace('ı','i').replace('ł','l').replace('ø','o').replace('đ','d').replace('ß','ss')
def key(x):return ' '.join(re.findall(r'[a-z0-9]+',ascii_text(x).replace('&',' and ')))
def clean(x):
 x=unicodedata.normalize('NFC',x.strip())
 return '' if x.casefold() in {'','null','none','n/a','nan','unknown','-'} else x
LEGAL=r'(?:incorporated|corporation|limited|company|corp|inc|ltd|llc|llp|plc|gmbh|sarl|s\.?a\.?s\.?|s\.?a\.?|s\.?e\.?|a\.?g\.?|b\.?v\.?|n\.?v\.?|co\.?|pte|pty|bhd|berhad|sdn|s\.?r\.?l\.?|s\.?p\.?a\.?|oyj|oy|ab|asa|as|kgaa|kg|aps|kk|lp)'
def name_clean(s):
 s=clean(s)
 s=re.sub(r'\s*\((?:company|corporation|business|conglomerate|holding company|agency|automobile|clothing|brand|restaurant|retailer|supermarket|studio|department store|manufacturer|software|bicycles|sportswear|watchmaker|store|software company|watch|website|clothing retailer|bank|toy company|ISP|news agency|electronics company|hypermarket|car|law firm|art products|watches|brewery|construction firm|publishers|comics|shipping company|travel agency|footwear|paint|firearms|tailor|fashion|bakery|publisher|retail chain|film company|jewelry company|watchmakers|enterprise|supermarket chain|constructor|rail company|restaurant chain|car manufacturer|non-profit|lottery|beer|bookstore|internet company|record label|cutlery|carsharing|electronics retailer|marque|construction company|computer|production company|bicycle company|confectioner|tractor|harvesters|retail|chocolate maker|railway company|game developer|video game company|video game developer|media group|power company|drug store|mobile phone company|motorcycle manufacturer|travel guide|shoe company|utility|pen company|golf|portal|telecommunications company|fashion house|soft drink|game portal|comic shop|advertising agency|advertising company|telecom company|mining company|jeweler|motorcycle|weather service|publishing company)\)\s*$','',s,flags=re.I)
 old=None
 while old!=s:
  old=s;s=re.sub(r'(?:[,\s]+|^)(?:'+LEGAL+r')[.,\s]*$','',s,flags=re.I).rstrip(' ,.')
 return s.rstrip(' &,') or clean(old or '')
def nkey(s):
 s=name_clean(s)
 s=re.sub(r'^the\s+','',s,flags=re.I)
 s=re.sub(r"['’]s\b",'s',s,flags=re.I)
 return key(s)
def compact(s):return nkey(s).replace(' ','')
def people(s):
 s=clean(s)
 if not s:return ''
 if s.startswith('['):
  try:p=ast.literal_eval(s)
  except (ValueError,SyntaxError):p=[s]
 else:p=[s]
 if not isinstance(p,list):p=[str(p)]
 vals=[]
 for v in p:
  v=clean(str(v));v=re.sub(r'^(?:Dr\.?|Mr\.?|Mrs\.?|Sir)\s+','',v)
  v=re.sub(r'\s*\([^)]*\)\s*$','',v).strip()
  if v and key(v) not in {key(x) for x in vals}:vals.append(v)
 return json.dumps(vals,ensure_ascii=False) if vals else ''

def number(s):
 s=clean(s)
 if not s:return ''
 try:
  n=Decimal(s.replace(',',''))
  return str(int(n)) if n.is_finite() and n>=0 else ''
 except InvalidOperation:return ''

def country_map():
 d={}
 for row in csv.DictReader((ROOT/'task/input/schemamatching/CLDR_Country_Taxonomy.csv').open()):
  for v in row.values():
   if v:d[key(v)]=row['Country Name']
 aliases={'United States of America':'United States','USA':'United States','U.S.A.':'United States','United Kingdom of Great Britain and Northern Ireland':'United Kingdom','UK':'United Kingdom','England':'United Kingdom','Scotland':'United Kingdom','Wales':'United Kingdom','Northern Ireland':'United Kingdom','Korea (Republic of)':'South Korea','Republic of Korea':'South Korea','Russian Federation':'Russia','Viet Nam':'Vietnam','Iran (Islamic Republic of)':'Iran','Taiwan, Province of China':'Taiwan','Republic of China':'Taiwan','Hong Kong':'Hong Kong SAR China','Macedonia':'North Macedonia','Republic of Macedonia':'North Macedonia','Congo, the Democratic Republic of the':'Congo - Kinshasa','Democratic Republic of the Congo':'Congo - Kinshasa','Congo':'Congo - Brazzaville','Republic of the Congo':'Congo - Brazzaville','Venezuela (Bolivarian Republic of)':'Venezuela','Bolivia (Plurinational State of)':'Bolivia','Moldova, Republic of':'Moldova','Syrian Arab Republic':'Syria','Lao People’s Democratic Republic':'Laos','Tanzania, United Republic of':'Tanzania','Palestine, State of':'Palestinian Territories','Czech Republic':'Czechia','Swaziland':'Eswatini','Burma':'Myanmar (Burma)','Macau':'Macao SAR China','Republic of Ireland':'Ireland'}
 aliases.update({'Taiwan, Province of China[a]':'Taiwan','Georgia (country)':'Georgia','The Bahamas':'Bahamas','Korea, North':'North Korea','British Raj':'India','Kingdom of Portugal':'Portugal','Republic of China (1912–49)':'China','Portuguese Empire':'Portugal','Northern Cyprus':'Cyprus','Upper Canada':'Canada','Banking in the United States':'United States','Peerage of the United Kingdom':'United Kingdom','Dutch Republic':'Netherlands','Württemberg':'Germany','Kingdom of England':'United Kingdom','West Germany':'Germany','Empire of Japan':'Japan','Grand Duchy of Finland':'Finland','German Empire':'Germany','Republika Srpska':'Bosnia & Herzegovina','Spanish protectorate in Morocco':'Morocco','Svalbard':'Svalbard & Jan Mayen','Guanxi, Hsinchu':'Taiwan','Mailiao, Yunlin':'Taiwan','Canton Road':'Hong Kong SAR China'})
 for a,b in aliases.items():d[key(a)]=b
 return d
COUNTRIES=country_map()
CITY_ALIASES={'new york city':'New York','nyc':'New York','city of london':'London','hong kong':'Hong Kong','saint petersburg':'St. Petersburg','bangalore':'Bengaluru','bombay':'Mumbai','peking':'Beijing'}
REGIONS={key(s) for s in '''Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming|Ontario|Quebec|Alberta|British Columbia|Manitoba|Saskatchewan|Nova Scotia|New Brunswick|Newfoundland|Prince Edward Island|Guangdong|Hubei|Hunan|Hebei|Henan|Fujian|Jiangsu|Jiangxi|Sichuan|Shaanxi|Shandong|Shanxi|Anhui|Hainan|Guangxi|Liaoning|Yunnan|Zhejiang|Gyeonggi Province|Sarawak|Selangor|Karnataka|Tamil Nadu|Kerala|Maharashtra|West Bengal|Gujarat|Piedmont|Minas Gerais|New South Wales|Victoria|Victoria (Australia)|Western Australia|Queensland|Tasmania|South Australia|North Rhine-Westphalia|North Holland|Shizuoka Prefecture|Chiba Prefecture|Stockholm County|Westphalia|Schleswig-Holstein|North Denmark Region|Thurgau|Württemberg|Province of Milan|Greater Manchester|Somerset|Hertfordshire|Wiltshire|Cheshire|Berkshire|Oxfordshire|Dorset|County Donegal|Gauteng|Islamabad Capital Territory'''.split('|')}
# City strings can concatenate several Wikipedia links. Learn city vocabulary from clean source locations.
def clean_city(s,source):
 s=clean(s)
 if not s:return ''
 s=unquote(s).replace('_',' ')
 s=re.sub(r'\s*\([^)]*\)','',s).strip()
 s=s.split(';')[0].split('|')[0].strip()
 if source=='dbpedia':
  # Separate common adjacent Wiki-link titles before selecting the city portion.
  s=re.sub(r'(?<=[a-zà-öø-ÿ])(?=[A-ZÀ-ÖØ-Þ])',' | ',s) if not s.startswith(('Mc','Mac','Rosh Ha','Migdal Ha')) else s
  s=re.sub(r'(?<=[a-zà-öø-ÿ])(?=\d)',' | ',s)
  rawparts=[x.strip() for x in s.split('|') if x.strip()]
  city_context={key(x.split(',')[0]) for x in rawparts if ',' in x}
  parts=[x.split(',')[0].strip() for x in rawparts]
  if len(parts)>1:
   usable=[x for x in parts if (key(x) not in REGIONS or key(x) in city_context) and not re.search(r'\b(?:province|county|prefecture|district|campus|towers?|plaza|building|street|avenue|road|region|center|centre)\b',x,re.I)]
   valid=[x for x in usable if key(x) in CITY_VOCAB]
   s=(valid[0] if valid else usable[0] if usable else parts[0])
   if len(parts)>1 and key(parts[0])=='new york' and key(parts[1]) not in {'new york','new york city'} and key(parts[1]) in CITY_VOCAB:s=parts[1]
 if source=='dbpedia' and key(s) in REGIONS and key(s) not in city_context:return ''
 s=s.split(',')[0].strip()
 if re.search(r'\barrondissement\b',s,re.I) and 'Paris' in s:s='Paris'
 if key(s) in {'exchange square','emirates towers','uk','usa','united states','united kingdom'}:return ''
 if re.match(r'^\d+\s+.*\b(?:ave|avenue|st|street|rd|road)\b',s,re.I):return ''
 if re.sub(r'(?: ku)$','',key(s)) in {'minato','chiyoda','shinjuku','shinagawa','taito','chuo','shibuya','bunkyo','yurakucho'}:s='Tokyo'
 return CITY_ALIASES.get(key(s),s)
CITY_VOCAB=set()
for source,col in [('fullcontact','Attribute_4'),('dbpedia','headquarters')]:
 for r in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()):
  v=clean(r[col])
  if v and (source=='fullcontact' or not re.search('[a-z][A-Z]',v)):CITY_VOCAB.add(key(v.split(',')[0]))

def load_normalized():
 inds={r['raw']:r['industry'] for r in csv.DictReader((WORK/'industry_map.csv').open())}
 if (WORK/'industry_overrides.json').exists():inds.update(json.loads((WORK/'industry_overrides.json').read_text()))
 rows=[];mapping=[]
 for source in SOURCES:
  for col,target in MAPPINGS[source].items():mapping.append(dict(source_dataset=source,source_column=col,target_dataset='companies',target_column=target,score='1.0'))
  norm=[]
  for raw in csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()):
   rec={a:'' for a in ATTR}
   for col,a in MAPPINGS[source].items():rec[a]=clean(raw[col])
   rid=rec['id'];uri_name=unquote(rid.rsplit('/',1)[-1]).replace('_',' ') if source=='dbpedia' else ''
   if source=='dbpedia' and ('�' in rec['name'] or '�' in rec['name']):rec['name']=uri_name
   rec['name']=name_clean(rec['name'])
   rec['country']=COUNTRIES.get(key(rec['country']),'')
   rec['city']=clean_city(rec['city'],source)
   rec['industry']=inds.get(rec['industry'],'')
   for a in ['assets','revenue']:
    rec[a]=number(rec[a])
    if rec[a] and int(rec[a])>SCHEMA[a]['maximum']:rec[a]=''
   rec['keypeople']=people(rec['keypeople'])
   if rec['keypeople']:
    founders=[v for v in json.loads(rec['keypeople']) if nkey(v)!=nkey(rec['name'])]
    rec['keypeople']=json.dumps(founders,ensure_ascii=False) if founders else ''
   date=rec['founded'];m=re.search(r'(?<!\d)(1[0-9]{3}|20[0-9]{2})(?!\d)',date)
   rec['founded']=(m[0]+'-01-01') if m and int(m[0])<=2016 else ''
   if re.fullmatch(r'\d{4}-\d{2}-\d{2}',date) and m and int(m[0])<=2016:rec['founded']=date
   if source=='fullcontact' and rec['founded'].startswith('1000-'):rec['founded']=''
   norm.append(dict(record_id=rid,**rec))
   aliases={nkey(rec['name']),nkey(raw[next(c for c,a in MAPPINGS[source].items() if a=='name')])}
   if uri_name:aliases.add(nkey(uri_name))
   if source=='forbes':aliases.add(nkey(unquote(rid.rstrip('/').rsplit('/',1)[-1]).replace('-',' ')))
   # A website title may append a marketing slogan, not an organizational qualifier.
   original=raw[next(c for c,a in MAPPINGS[source].items() if a=='name')]
   if ' - ' in original:aliases.add(nkey(original.split(' - ')[0]))
   for alias in list(aliases):
    if alias.endswith(' com'):aliases.add(alias[:-4])
   aliases.discard('')
   rec.update(source=source,record_id=rid,raw=raw,aliases=sorted(aliases),nk=nkey(rec['name']),ck=compact(rec['name']))
   rows.append(rec)
  write_csv(OUT/'normalization'/f'{source}.csv',['record_id']+ATTR,norm)
 write_csv(OUT/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 return rows

def acronym(s):
 return ''.join(w[0] for w in s.split() if w not in {'the','and','of','for','de','la','a'})
def build_candidates(rows):
 candidates=set();by_source={s:[i for i,r in enumerate(rows) if r['source']==s] for s in SOURCES}
 def add(i,j):
  if i!=j and rows[i]['source']!=rows[j]['source']:candidates.add((min(i,j),max(i,j)))
 # Bidirectional nearest neighbors over character n-grams.
 texts=[' '.join(r['aliases']) for r in rows]
 vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,4),min_df=1,sublinear_tf=True,dtype=np.float32)
 x=vec.fit_transform(texts)
 for si,s in enumerate(SOURCES):
  for t in SOURCES[si+1:]:
   aa,bb=by_source[s],by_source[t]
   for left,right in [(aa,bb),(bb,aa)]:
    knn=NearestNeighbors(n_neighbors=min(12,len(right)),metric='cosine',algorithm='brute',n_jobs=4).fit(x[right])
    for start in range(0,len(left),512):
     block=left[start:start+512];dist,inds=knn.kneighbors(x[block])
     for i,ds,js in zip(block,dist,inds):
      for d,j in zip(ds,js):
       if d<0.94:add(i,right[j])
 # Lexical blocking recovers long aliases and uncommon shared words.
 index=defaultdict(set);full=defaultdict(set);acros=defaultdict(set)
 stop={'bank','group','international','holdings','holding','china','national','financial','services','industries','industrial','global','systems','energy','american','united','general','first','new','capital','insurance','technology'}
 for i,r in enumerate(rows):
  for alias in r['aliases']:
   full[alias.replace(' ','')].add(i)
   for w in alias.split():
    if len(w)>2 and w not in stop:index[w].add(i)
   ac=acronym(alias)
   if len(ac)>=3:acros[ac].add(i)
 for ids in list(index.values())+list(full.values()):
  if len(ids)>100:continue
  ids=sorted(ids)
  for n,i in enumerate(ids):
   for j in ids[n+1:]:add(i,j)
 for k,ids in full.items():
  if len(k)<3 or len(k)>8:continue
  for i in ids:
   for j in acros.get(k,[]):add(i,j)
 print('Candidates',len(candidates),flush=True)
 return sorted(candidates)

SOFT={'group','holdings','holding','international','limited','companies','company'}
PART={'usa','uk','us','japan','china','canada','india','europe','asia','america','americas','north','south','east','west','australia','germany','france','mexico','manufacturing','telecommunications','commercial','securities','insurance','bank','financial','electronics','electric','power','capital','investment','investments','energy','pharmaceuticals','resources','motors','motor','chemicals','petroleum','steel','mining','retail','properties'}

def score_pair(a,b):
 best=0;rr=0;ts=0;cont=False;extra=set();exact=False;acro=False
 for x in a['aliases']:
  for y in b['aliases']:
   xc=x.replace(' ','');yc=y.replace(' ','')
   ratio=fuzz.ratio(xc,yc)/100;sort=fuzz.token_sort_ratio(x,y)/100
   sim=max(ratio,sort)
   sx,sy=set(x.split()),set(y.split())
   if sim>best:
    best=sim;rr=ratio;ts=sort
    cont=bool(sx<sy or sy<sx);extra=(sx^sy) if cont else set()
   if xc==yc and xc:exact=True
   if len(xc)>=3 and len(xc)<=8 and ' ' not in x and xc==acronym(y):acro=True
   if len(yc)>=3 and len(yc)<=8 and ' ' not in y and yc==acronym(x):acro=True
 country=bool(a['country'] and a['country']==b['country'])
 cconf=bool(a['country'] and b['country'] and a['country']!=b['country'])
 city=bool(a['city'] and b['city'] and key(a['city'])==key(b['city']))
 date=bool(a['founded'] and a['founded']==b['founded'])
 dconf=bool(a['founded'] and b['founded'] and a['founded'][:4]!=b['founded'][:4])
 ind=bool(a['industry'] and a['industry']==b['industry'])
 fin=any(a[v] and b[v] and max(float(a[v]),float(b[v]))>0 and abs(float(a[v])-float(b[v]))/max(float(a[v]),float(b[v]))<.03 for v in ['assets','revenue'])
 support=.025*country+.045*city+.045*date+.015*ind+.045*fin
 if exact:score=.985 + .003*country+.003*date
 elif acro:score=.82+support-.14*cconf-.025*dconf
 elif cont and extra<=SOFT:score=.91+support-.11*cconf-.03*dconf
 else:
  score=best*.9+support-.08*cconf-.025*dconf
  if cont and not extra<=SOFT:score-=.12
  if min(len(a['ck']),len(b['ck']))<=4 and best<.99:score-=.12
  if best<.64:score=min(score,.6)
 score=max(.001,min(.999,score))
 decision=int(score>=.895)
 if exact and cconf and dconf:decision=0;score=min(score,.84)
 return score,decision,dict(sim=best,exact=exact,acro=acro,contain=cont,extra=' '.join(sorted(extra)),country=country,country_conflict=cconf,city=city,date=date,date_conflict=dconf,industry=ind,finance=fin)

def match(rows,candidates):
 overrides={}
 path=WORK/'pair_judgments.csv'
 if path.exists():
  for r in csv.DictReader(path.open()):overrides[tuple(sorted((r['id1'],r['id2'])))]=int(r['decision'])
 scored=[];debug=[]
 for i,j in candidates:
  a,b=rows[i],rows[j];score,dec,features=score_pair(a,b)
  override=overrides.get(tuple(sorted((a['record_id'],b['record_id']))))
  if override is not None:dec=override;score=.998 if dec else .002
  scored.append([i,j,score,dec])
  if score>.57 or override is not None:
   debug.append(dict(i=i,j=j,id1=a['record_id'],id2=b['record_id'],source1=a['source'],source2=b['source'],name1=a['name'],name2=b['name'],country1=a['country'],country2=b['country'],city1=a['city'],city2=b['city'],date1=a['founded'],date2=b['founded'],score=round(score,5),decision=dec,**features))
 write_csv(WORK/'pair_debug.csv',list(debug[0]),debug)
 write_csv(OUT/'matching/scored_pairs.csv',['id1','id2','score','decision'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id'],score=f'{s:.6f}',decision=d) for i,j,s,d in scored])
 return scored

def refine(rows,scored):
 parent=list(range(len(rows)));members={i:{i} for i in range(len(rows))}
 forbidden=defaultdict(set);lookup={r['record_id']:i for i,r in enumerate(rows)}
 if (WORK/'pair_judgments.csv').exists():
  for r in csv.DictReader((WORK/'pair_judgments.csv').open()):
   if r['decision']=='0':
    i,j=lookup[r['id1']],lookup[r['id2']]
    forbidden[i].add(j);forbidden[j].add(i)
 def find(i):
  while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  return i
 accepted=[];rejected=[]
 for i,j,s,d in sorted(scored,key=lambda v:(-v[2],v[0],v[1])):
  if not d:continue
  p,q=find(i),find(j)
  if p==q:accepted.append((i,j,s));continue
  # The primary listings are unique within each source. Profile duplicates are allowed.
  srcp={rows[k]['source'] for k in members[p]};srcq={rows[k]['source'] for k in members[q]}
  if (srcp&srcq)-{'fullcontact'}:
   rejected.append((i,j,s));continue
  if len(members[p])+len(members[q])>9 or any(forbidden[k]&members[q] for k in members[p]):
   rejected.append((i,j,s));continue
  parent[q]=p;members[p]|=members.pop(q);accepted.append((i,j,s))
 clusters=defaultdict(list)
 for i in range(len(rows)):clusters[find(i)].append(i)
 groups=sorted(clusters.values(),key=lambda ids:min(rows[i]['record_id'] for i in ids))
 print('Accepted edges',len(accepted),'refinement rejected',len(rejected),'entities',len(groups),'cluster sizes',dict(Counter(map(len,groups))),flush=True)
 write_csv(WORK/'refinement_rejected.csv',['id1','id2','score'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id'],score=s) for i,j,s in rejected])
 write_csv(OUT/'correspondences.csv',['id1','id2','score'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id'],score=f'{s:.6f}') for i,j,s in accepted])
 return groups

def fuse(rows,groups):
 fused=[];membership=[];provenance=[]
 rules=json.loads((WORK/'fusion_rules.json').read_text()) if (WORK/'fusion_rules.json').exists() else {}
 preferred={a:set(ids) for a,ids in rules.get('preferred_records',{}).items()}
 union_founders=set(rules.get('union_founders_for',[]))
 priorities={
  'name':['forbes','dbpedia','fullcontact'],
  'country':['forbes','dbpedia','fullcontact'],
  'city':['dbpedia','fullcontact','forbes'],
  'founded':['dbpedia','fullcontact','forbes'],
  'industry':['forbes','dbpedia','fullcontact'],
  'assets':['forbes','dbpedia','fullcontact'],
  'revenue':['forbes','dbpedia','fullcontact'],
  'keypeople':['dbpedia','fullcontact','forbes'],
  'id':['forbes','dbpedia','fullcontact']}
 for ids in groups:
  cid='company-'+hashlib.sha256('\n'.join(sorted(rows[i]['record_id'] for i in ids)).encode()).hexdigest()[:16]
  f={'_id':cid}
  for i in ids:membership.append(dict(record_id=rows[i]['record_id'],source=rows[i]['source'],cluster_id=cid))
  for attr in ATTR:
   vals=[rows[i] for i in ids if rows[i][attr]]
   vals.sort(key=lambda r:(r['record_id'] not in preferred.get(attr,set()),priorities[attr].index(r['source']),r['record_id']))
   f[attr]=vals[0][attr] if vals else ''
   contributors=[r['record_id'] for r in vals if r[attr]==f[attr]]
   if attr=='keypeople' and any(rows[i]['record_id'] in union_founders for i in ids):
    names={}
    for r in vals:
     for name in json.loads(r[attr]):names.setdefault(key(name),name)
    if names:
     f[attr]=json.dumps(list(names.values()),ensure_ascii=False)
     contributors=[r['record_id'] for r in vals]
   if vals:provenance.append(dict(_id=cid,attribute=attr,record_ids='|'.join(contributors)))
  fused.append(f)
 write_csv(OUT/'membership.csv',['record_id','source','cluster_id'],membership)
 write_csv(OUT/'fused.csv',['_id']+ATTR,fused)
 write_csv(OUT/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 return fused

def main():
 rows=load_normalized();print('Normalized',len(rows),'records',flush=True)
 candidates=build_candidates(rows)
 write_csv(OUT/'blocking/candidates.csv',['id1','id2'],[dict(id1=rows[i]['record_id'],id2=rows[j]['record_id']) for i,j in candidates])
 scored=match(rows,candidates);groups=refine(rows,scored);fused=fuse(rows,groups)
 stats={'source_records':dict(Counter(r['source'] for r in rows)),'candidates':len(candidates),'pre_refinement_matches':sum(s[3] for s in scored),'accepted_edges':sum(1 for r in csv.DictReader((OUT/'correspondences.csv').open())),'review_judgments':dict(Counter(r['decision'] for r in csv.DictReader((WORK/'pair_judgments.csv').open()))),'entities':len(fused),'cluster_sizes':dict(Counter(map(len,groups))),'fused_nonempty':{a:sum(bool(r[a]) for r in fused) for a in ATTR}}
 (WORK/'pipeline_stats.json').write_text(json.dumps(stats,indent=2))
 report=WORK/'report_template.md'
 if report.exists():
  p=OUT/'report.md';tmp=p.with_suffix('.md.tmp');tmp.write_text(report.read_text()+'\n## Final run statistics\n\n```json\n'+json.dumps(stats,indent=2)+'\n```\n');os.replace(tmp,p)
if __name__=='__main__':main()
