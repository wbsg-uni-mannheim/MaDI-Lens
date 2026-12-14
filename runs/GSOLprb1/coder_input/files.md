The files of workspace/work/ and workspace/submission/ as the run left them (166 files; pylibs/, bin/ and __pycache__/ left out). 43 files follow in full, each line with its number; then one line of facts per other file (123).
<<<FILE work/rebuild.sh (11 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 cd "$(dirname "$0")/.."
   4 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   5 "$PY" -I work/prepare.py > work/source_profile.txt
   6 "$PY" -I work/normalize.py
   7 "$PY" -I work/matcher.py
   8 "$PY" -I work/infer.py
   9 "$PY" -I work/diagnose.py
  10 "$PY" -I work/report.py
  11 "$PY" -I scripts/self_check.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/baseline.py (14 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 from resolve import *
   4 names=json.load(open(ROOT/'work/feature_names.json'));d=np.load(ROOT/'work/candidate_features.npz');X=d['X'];pairs=d['pairs'];rows=json.load(open(ROOT/'work/normalized.json'))
   5 def col(k):return X[:,names.index(k)]
   6 score=np.minimum(.9,np.maximum(col('wordcos'),col('charcos'))*.85)
   7 strong=(col('model_number_eq')==1)|(col('codes_mpn_title')==1)|(col('codes_mpn_url')==1)
   8 score[strong]=.98
   9 exact=(col('title_eq')==1)&(col('storage_gb_eq')!=0)&(col('vram_gb_eq')!=0)
  10 score[exact]=.99
  11 for k in ['product_type','storage_gb','vram_gb','chipset_name']:
  12  score[col(k+'_eq')==0]*=.1
  13 resolve(rows,pairs,score,.95)
  14 (ROOT/'submission/report.md').write_text('# Product integration — interim revision\n\nSchema: explicit semantic field maps. Normalization: canonical brands, taxonomies, unit conversions. Blocking: union of word, character, embedding neighbors and structured keys. Matching: conservative exact-identifier baseline while six teacher labeling jobs run. Clustering: specification-constrained graph merges; all unmatched records retained. Fusion: deterministic supported-value votes with cell provenance. This report and all artifacts will be replaced by the final trained revision.\n')
<<<END FILE work/baseline.py>>>
<<<FILE work/diagnose.py (38 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 from normalize import *
   4 def main():
   5  schema=json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties']
   6  norms={};sourcecounts={};violations=[]
   7  for p in sorted((ROOT/'submission/normalization').glob('*.csv')):
   8   records=list(csv.DictReader(open(p)));sourcecounts[p.stem]=len(records)
   9   for r in records:
  10    norms[r['record_id']]=r
  11    for k,definition in schema.items():
  12     v=r[k]
  13     if not v:continue
  14     if definition['type']=='number':
  15      n=float(v)
  16      if n<definition.get('minimum',-1e30) or n>definition.get('maximum',1e30):violations.append([r['record_id'],k,v,'range'])
  17     if 'enum' in definition and v not in definition['enum']:violations.append([r['record_id'],k,v,'enum'])
  18  membership=list(csv.DictReader(open(ROOT/'submission/membership.csv')));fused={r['_id']:r for r in csv.DictReader(open(ROOT/'submission/fused.csv'))}
  19  members=collections.defaultdict(set)
  20  for r in membership:members[r['cluster_id']].add(r['record_id'])
  21  provenance_errors=[]
  22  for p in csv.DictReader(open(ROOT/'submission/fusion/provenance.csv')):
  23   if p['attribute']=='id':continue
  24   for rid in p['record_ids'].split('|'):
  25    if rid not in members[p['_id']] or norms[rid][p['attribute']]!=fused[p['_id']][p['attribute']]:provenance_errors.append(p)
  26  candidate_set={tuple(sorted((r['id1'],r['id2']))) for r in csv.DictReader(open(ROOT/'submission/blocking/candidates.csv'))}
  27  unknown_edges=[r for r in csv.DictReader(open(ROOT/'submission/correspondences.csv')) if tuple(sorted((r['id1'],r['id2']))) not in candidate_set]
  28  maps=json.load(open(ROOT/'work/field_maps.json'));inventory=[]
  29  numeric={'vram_gb','storage_gb','width_mm','height_mm','length_mm','weight_g','read_speed_mb_s','write_speed_mb_s','price'}
  30  for source,m in maps.items():
  31   for sourcecol,target in m.items():
  32    transform='Unit-aware numeric parser; compact decimal formatting' if target in numeric else 'Canonical alias mapping; retain unsupported open categories' if target in ['brand','product_type','bus_type','interface_type','chipset_name','color','form_factor','memory_type','storage_connection_type'] else 'Whitespace and HTML-entity cleanup; preserve semantic content'
  33    inventory.append(dict(source=source,column=sourcecol,target=target,transformation=transform,reason='Metadata meaning and observed values agree with target attribute'))
  34  write_csv(ROOT/'work/mapping_inventory.csv',['source','column','target','transformation','reason'],inventory)
  35  out={'normalization_source_counts':sourcecounts,'membership_records':len(membership),'unique_members':len({r['record_id'] for r in membership}),'fused_rows':len(fused),'schema_range_violations':violations,'provenance_errors':provenance_errors[:30],'correspondences_outside_candidates':unknown_edges[:30]}
  36  (ROOT/'work/audit.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
  37  assert not provenance_errors and not unknown_edges
  38 if __name__=='__main__':main()
<<<END FILE work/diagnose.py>>>
<<<FILE work/infer.py (25 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 sys.path.append(str(pathlib.Path(__file__).resolve().parent/'pylibs'))
   4 from normalize import *
   5 from resolve import resolve
   6 import numpy as np
   7 from catboost import CatBoostClassifier
   8 
   9 def main():
  10  config=json.load(open(ROOT/'work/model_config.json'));model=CatBoostClassifier();model.load_model(str(ROOT/'work/matcher.cbm'))
  11  d=np.load(ROOT/'work/candidate_features.npz');X=d['X'];pairs=d['pairs'];rows=json.load(open(ROOT/'work/normalized.json'))
  12  scores=model.predict_proba(X)[:,1]
  13  np.save(ROOT/'work/pair_scores.npy',scores)
  14  resolve(rows,pairs,scores,config['threshold'])
  15  # Review files are diagnostics, not independently labeled references.
  16  accepted=[];rejected=[]
  17  for i in np.argsort(scores):
  18   if .2<scores[i]<.9:
  19    a,b=map(int,pairs[i]);r,s=rows[a],rows[b]
  20    obj={'id1':r['id'],'id2':s['id'],'score':float(scores[i]),'title1':r['title'],'title2':s['title'],'mpn1':r['model_number'],'mpn2':s['model_number'],'cap1':r['storage_gb'],'cap2':s['storage_gb']}
  21    (accepted if scores[i]>=config['threshold'] else rejected).append(obj)
  22  fields=['id1','id2','score','title1','title2','mpn1','mpn2','cap1','cap2']
  23  write_csv(ROOT/'work/review_accepted.csv',fields,accepted[:150])
  24  write_csv(ROOT/'work/review_rejected.csv',fields,rejected[-150:])
  25 if __name__=='__main__':main()
<<<END FILE work/infer.py>>>
<<<FILE work/matcher.py (136 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 from normalize import *
   4 import numpy as np
   5 from sklearn.feature_extraction.text import TfidfVectorizer
   6 from rapidfuzz import fuzz
   7 from itertools import combinations
   8 
   9 def tokens(s):
  10  s=s.lower().replace('®','').replace('™','')
  11  s=re.sub(r'(\d)[,.](\d)',r'\1.\2',s)
  12  s=re.sub(r'(?<=\d)\s+(?=gb\b|tb\b|mb\b)', '',s)
  13  s=re.sub(r'\b(gtx|rtx|rx|gt)\s*(\d+)',r'\1\2',s)
  14  return re.findall(r'[a-z0-9]+(?:[.][0-9]+)?',s)
  15 def code_tokens(s):
  16  return {x for x in tokens(s) if len(x)>=5 and re.search('[a-z]',x) and re.search('[0-9]',x) and not re.fullmatch(r'(?:\d+(?:gb|tb|mb|rpm|mhz|mm|bit|mbps)|[23456]d)',x)}
  17 class Evidence:
  18  def __init__(self):
  19   self.rows=json.load(open(ROOT/'work/normalized.json'));self.ids={r['id']:i for i,r in enumerate(self.rows)};self.n=len(self.rows)
  20   self.sources=sorted({r['source'] for r in self.rows}); self.groups={s:np.array([i for i,r in enumerate(self.rows) if r['source']==s]) for s in self.sources}
  21   self.emb=np.concatenate([np.load(ROOT/f'work/emb/{s}.npy') for s in self.sources]);self.emb/=np.maximum(np.linalg.norm(self.emb,axis=1,keepdims=True),1e-9)
  22   self.embsim=self.emb@self.emb.T
  23   self.texts=[' '.join([r['brand'],r['title'],r['model'],r['model_number']]) for r in self.rows]
  24   self.word=TfidfVectorizer(tokenizer=tokens,token_pattern=None,lowercase=False,sublinear_tf=True).fit_transform(self.texts)
  25   self.char=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True).fit_transform([' '.join(tokens(t)) for t in self.texts])
  26   self.wordcos=(self.word@self.word.T).toarray().astype('float32');self.charcos=(self.char@self.char.T).toarray().astype('float32')
  27   self.tk=[];self.codes=[];self.k=[];self.num=[];self.title=[]
  28   counts=collections.Counter()
  29   for r in self.rows:
  30    ts={k:set(tokens(r[k])) for k in ['title','description','model','model_number','url','chipset_name']}
  31    self.tk.append(ts);counts.update(ts['title'])
  32    self.codes.append([code_tokens(r[k]) for k in ['model_number','title','url','description']])
  33    self.k.append({k:key(r[k]) for k in ATTRS})
  34    self.title.append(' '.join(tokens(r['title'])))
  35    self.num.append({k:set(re.findall(r'\d+',r[k])) for k in ['title','model','model_number','chipset_name']})
  36   self.idf={t:np.log((self.n+1)/(v+1)) for t,v in counts.items()};self.names=[]
  37   known={key(r['model_number']) for r in self.rows if len(key(r['model_number']))>=7 and re.search('[0-9]',r['model_number'])}
  38   self.identified=[]
  39   for k in self.k:
  40    blob=k['title']+' '+k['url']
  41    self.identified.append({code for code in known if code in blob})
  42  def candidates(self):
  43   pairs=set();stats={}
  44   for sa,sb in combinations(self.sources,2):
  45    aa,bb=self.groups[sa],self.groups[sb];start=len(pairs)
  46    for mat,top in [(self.wordcos,35),(self.charcos,35),(self.embsim,40)]:
  47     sim=mat[np.ix_(aa,bb)]
  48     for a,idx in zip(aa,np.argpartition(-sim,min(top,len(bb)-1),axis=1)[:,:top]):pairs.update((int(a),int(bb[j])) for j in idx)
  49     for b,idx in zip(bb,np.argpartition(-sim.T,min(top,len(aa)-1),axis=1)[:,:top]):pairs.update((int(aa[j]),int(b)) for j in idx)
  50    # Generous structured blocks complement all three nearest-neighbor methods.
  51    blocks=collections.defaultdict(list)
  52    for b in bb:
  53     r=self.rows[b];k=self.k[b]
  54     if k['model_number']:blocks[('mpn',k['model_number'])].append(b)
  55     if k['model']:blocks[('model',k['brand'],k['model'])].append(b)
  56     if r['brand']:
  57      spec=r['chipset_name'] if r['product_type']=='GPU' else r['storage_gb']
  58      if spec:blocks[('spec',k['brand'],r['product_type'],spec)].append(b)
  59    for a in aa:
  60     r=self.rows[a];k=self.k[a];spec=r['chipset_name'] if r['product_type']=='GPU' else r['storage_gb']
  61     keys=[('mpn',k['model_number']),('model',k['brand'],k['model']),('spec',k['brand'],r['product_type'],spec)]
  62     for bk in keys:
  63      if bk[-1]:pairs.update((int(a),int(b)) for b in blocks.get(bk,[]))
  64    stats[sa+'--'+sb]=len(pairs)-start
  65   ps=sorted(pairs)
  66   write_csv(ROOT/'submission/blocking/candidates.csv',['id1','id2'],[{'id1':self.rows[a]['id'],'id2':self.rows[b]['id']} for a,b in ps])
  67   count=collections.Counter(x for p in ps for x in p)
  68   full=sum(len(self.groups[a])*len(self.groups[b]) for a,b in combinations(self.sources,2))
  69   (ROOT/'work/blocking_diagnostics.json').write_text(json.dumps({'by_source_pair':stats,'full_pairs':full,'candidates':len(ps),'reduction_ratio':1-len(ps)/full,'zero_candidates':self.n-len(count),'candidates_per_record_quantiles':np.quantile(list(count.values()),[0,.25,.5,.75,.95,1]).tolist()},indent=2))
  70   return ps
  71  def features(self,a,b):
  72   r,s=self.rows[a],self.rows[b];ka,kb=self.k[a],self.k[b];ta,tb=self.tk[a],self.tk[b];f={}
  73   f['wordcos']=self.wordcos[a,b];f['charcos']=self.charcos[a,b];f['embcos']=self.embsim[a,b]
  74   ix,iy=self.identified[a],self.identified[b]
  75   f['identified_code_overlap']=int(bool(ix&iy)) if ix and iy else -1
  76   f['identified_code_jac']=len(ix&iy)/len(ix|iy) if ix or iy else -1
  77   f['identified_code_maxfuzz']=max((fuzz.ratio(u,v)/100 for u in ix for v in iy),default=-1)
  78   for field in ['brand','product_type','storage_gb','vram_gb','memory_type','interface_type','bus_type','form_factor','color','chipset_name']:
  79    x,y=ka[field],kb[field];f[field+'_eq']=int(x==y) if x and y else -1
  80    f[field+'_sim']=fuzz.ratio(x,y)/100 if x and y else -1
  81   for field in ['title','model','model_number','chipset_name','description','url']:
  82    x,y=ta[field],tb[field];inter=x&y;union=x|y
  83    f[field+'_jac']=len(inter)/len(union) if union else -1
  84    f[field+'_contain']=len(inter)/min(len(x),len(y)) if x and y else -1
  85    if field not in ['description','url']:
  86     x,y=ka[field],kb[field]
  87     f[field+'_ratio']=fuzz.ratio(x,y)/100 if x and y else -1
  88     f[field+'_partial']=fuzz.partial_ratio(x,y)/100 if x and y else -1
  89     f[field+'_eq']=int(x==y) if x and y else -1
  90     x,y=self.num[a][field],self.num[b][field]
  91     f[field+'_numeq']=int(x==y) if x and y else -1
  92     f[field+'_numjac']=len(x&y)/len(x|y) if x or y else -1
  93   for field in ['storage_gb','vram_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']:
  94    x,y=r[field],s[field]
  95    f[field+'_relative']=min(float(x),float(y))/max(float(x),float(y),.001) if x and y else -1
  96   for i,fa in enumerate(['mpn','title','url','desc']):
  97    for j,fb in enumerate(['mpn','title','url','desc']):
  98     if j<i:continue
  99     x,y=self.codes[a][i],self.codes[b][j];x2,y2=self.codes[b][i],self.codes[a][j]
 100     f['codes_'+fa+'_'+fb]=int(bool(x&y or x2&y2)) if (x and y) or (x2 and y2) else -1
 101     if i==j:
 102      f['code_'+fa+'_jaccard']=len(x&y)/len(x|y) if x or y else -1
 103      f['code_'+fa+'_maxfuzz']=max((fuzz.ratio(u,v)/100 for u in x for v in y),default=-1)
 104   for field in ['title','model']:
 105    x,y=ta[field],tb[field];common=sum(self.idf.get(t,1) for t in x&y)
 106    f[field+'_weighted_jac']=common/max(1,sum(self.idf.get(t,1) for t in x|y))
 107    f[field+'_weighted_contain']=common/max(1,min(sum(self.idf.get(t,1) for t in x),sum(self.idf.get(t,1) for t in y)))
 108    f[field+'_rare_shared']=max((self.idf.get(t,1) for t in x&y),default=0)
 109   for field in ['model','model_number']:
 110    x,y=ka[field],kb[field]
 111    f[field+'_in_other']=int(bool(x and x in kb['title']+kb['url'] or y and y in ka['title']+ka['url']))
 112   for field in ['title','description']:
 113    caps=[]
 114    for row in [r,s]:
 115     cap={round(float(v.replace(',','.'))*(1000 if u.lower()=='tb' else 1),3) for v,u in re.findall(r'(\d+(?:[.,]\d+)?)\s*(TB|GB)\b',row[field],re.I)}
 116     caps.append(cap)
 117    x,y=caps
 118    f[field+'_capacity_overlap']=int(bool(x&y)) if x and y else -1
 119    f[field+'_capacity_eq']=int(x==y) if x and y else -1
 120   # Variant markers provide explicit configuration evidence, without treating absent text as a contradiction.
 121   for tok in ['super','ti','xt','oc','pro','plus','evo','qvo','gaming','x','ultra','dual','mini','low','profile','lp','windforce','aorus','strix','rog','tuf','phoenix','ventus','armor','mech','nitro','pulse','touch','heatsink','rgb','v2','v3','sff','lff','sas','sata','nvme','portable','external','red','blue','black','white','silver','gold','purple']:
 122    x,y=tok in ta['title'],tok in tb['title'];f['marker_'+tok]=2 if x and y else -1 if x!=y else 0
 123   self.names=list(f)
 124   return list(f.values())
 125  def matrix(self,pairs):
 126   result=np.array([self.features(a,b) for a,b in pairs],dtype='float32')
 127   return result
 128 
 129 def prepare():
 130  import pickle
 131  e=Evidence();pairs=e.candidates();print('Candidates',len(pairs),flush=True)
 132  X=e.matrix(pairs);np.savez_compressed(ROOT/'work/candidate_features.npz',X=X,pairs=np.array(pairs,dtype='int32'))
 133  (ROOT/'work/feature_names.json').write_text(json.dumps(e.names))
 134  with open(ROOT/'work/evidence.pkl','wb') as f:pickle.dump(e,f)
 135  print('Features',X.shape,flush=True)
 136 if __name__=='__main__':prepare()
<<<END FILE work/matcher.py>>>
<<<FILE work/normalize.py (233 lines)>>>
   1 import csv,json,pathlib,re,collections,html,unicodedata
   2 ROOT=pathlib.Path(__file__).resolve().parents[1]
   3 ATTRS=list(json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties'])
   4 def write_csv(path,fields,rows):
   5     path=pathlib.Path(path);path.parent.mkdir(parents=True,exist_ok=True)
   6     tmp=path.with_name(path.name+'.tmp')
   7     with open(tmp,'w',newline='') as f:
   8         w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
   9     tmp.replace(path)
  10 def clean(v):
  11     if v is None:return ''
  12     return re.sub(r'\s+',' ',html.unescape(str(v)).replace('\\"','"')).strip()
  13 def key(s):return re.sub('[^a-z0-9]','',str(s).lower())
  14 def fmt(n):return str(int(round(n))) if abs(n-round(n))<0.000001 else ('%.6f'%n).rstrip('0').rstrip('.')
  15 BRANDS={}
  16 for canonical,aliases in {
  17  'Western Digital':['WD','WD_BLACK','WD Western Digital','Western Digital Corporation'],
  18  'ASUS':['华硕','ROG Strix'], 'Gigabyte':['Aorus'], 'ADATA':['A-DATA','ADATA XPG','XPG'],
  19  'Kingston':['Kingston Technology','Kingston Digital'], 'Seagate':['BarraCuda','FireCuda','IronWolf','Exos','Hikvision Seagate','SG','Maxtor/Seagate'],
  20  'HPE':['Hewlett Packard Enterprise','HP Enterprise','Midline'], 'HP':['Hewlett-Packard','HEWLETT PACKARD HP','HEWLETT PACKARD'],
  21  'Patriot':['Patriot Memory'],'Sapphire':['Sapphire Technology'],'Dell':['Dell EqualLogic'],'LaCie':['La Cie','Seagate LaCie'],
  22  'Team Group':['TEAMGROUP','Team'],'Zotac':['ZOTAC GAMING'],'Intel':['Intel®'],
  23  'Samsung':[],'MSI':[],'Toshiba':[],'SanDisk':[],'Crucial':[],'Corsair':[],'EVGA':[],'PNY':[], 'Palit':[],'PowerColor':[],'ASRock':[],'Fujitsu':[], 'Silicon Power':[],'XFX':[], 'NVIDIA':[], 'AMD':[]
  24 }.items():
  25  for a in [canonical]+aliases:
  26   if key(a):BRANDS[key(a)]=canonical
  27 def chipset(v):
  28  s=clean(v).replace('®','').replace('™','');s=re.sub(r'^(?:NVIDIA|AMD|GF)\s*','',s,flags=re.I)
  29  s=re.sub(r'(GTX|RTX|GT|RX|WX)\s*(\d+)',r'\1 \2',s,flags=re.I)
  30  s=re.sub(r'(\d)(ti|xt|super|s)\b',lambda m:m[1]+' '+('SUPER' if m[2].lower()=='s' else m[2]),s,flags=re.I)
  31  if re.match(r'^(?:GTX|RTX|GT)\s',s,re.I):s='GeForce '+s
  32  if re.match(r'^RX\s',s,re.I):s='Radeon '+s
  33  s=s.title().replace('Geforce','GeForce').replace('Quadro','Quadro')
  34  for a,b in [('Gtx','GTX'),('Rtx','RTX'),(' Gt ',' GT '),(' Rx ',' RX '),(' Wx ',' WX '),(' Xt',' XT'),(' Super',' SUPER'),(' Ti',' Ti'),('Gv100','GV100')]:s=s.replace(a,b)
  35  s=re.sub(r'\bP(\d+)',r'P\1',s,flags=re.I)
  36  return s
  37 
  38 def bus(v,iface=''):
  39  s=clean(v);l=s.lower().replace('×','x'); compact=key(s)
  40  if not s:return ''
  41  if 'sata' in compact or 'serialata' in compact:
  42   if re.search(r'1[.,]5\s*g|\bi\b',l):return 'SATA 1.5Gb/s'
  43   if re.search(r'(?<!\d)3(?:\.0)?\s*g|\bii\b|300',l):return 'SATA 3Gb/s'
  44   if re.search(r'iii|600|6\s*(?:[.,]0)?\s*g|sata\s*[- ]?(?:3|gen\s*3)|rev\s*3',l):return 'SATA 6Gb/s'
  45   return 'SATA'
  46  if 'sas' in compact or 'attachedscsi' in compact:
  47   m=re.search(r'(12|6|3)(?:\.0)?\s*g',l)
  48   return 'SAS'+(' '+m[1]+'Gb/s' if m else '')
  49  if 'pci' in l or re.fullmatch(r'gen\.?\s*[34]',l):
  50   m=re.search(r'([2345])\s*\.\s*([013])',l)
  51   if m:gen=m[1]+'.'+m[2]
  52   else:
  53    m=re.search(r'gen\.?\s*([2345])|\bg([2345])\b|express\s*([2345])\b',l);gen=(next(g for g in m.groups() if g)+'.0') if m else ''
  54   lane=re.search(r'x\s*(16|8|4|2|1)\b|(?<![\d.])(16|8|4|2|1)\s*x',l)
  55   lanes=next(g for g in lane.groups() if g) if lane else ('4' if '4 lanes' in l else '')
  56   return 'PCIe'+(' '+gen if gen else '')+(' x'+lanes if lanes else '')
  57  if 'usb' in l or re.match(r'3\.0\s*\(3\.1',l):
  58   if 'thunderbolt' in l or 'firewire' in l:return s
  59   if re.search(r'gen\.?\s*2\s*x\s*2',l):return 'USB 3.2 Gen 2x2'
  60   if re.search(r'gen\.?\s*2|\bg2\b',l):return 'USB 3.1 Gen 2'
  61   if re.search(r'gen\.?\s*1',l):return 'USB 3.0'
  62   m=re.search(r'([23])\.([0125])',l)
  63   if m:return 'USB '+m[1]+'.'+m[2]
  64   if re.search(r'usb\s*3',l):return 'USB 3.0'
  65   if 'type c' in l or 'usb-c' in l:return 'USB Type-C'
  66   return 'USB'
  67  if re.fullmatch(r'(?:3|6|12)\s*g(?:b(?:it)?/?s|bps)?',l):
  68   family='SAS' if 'sas' in iface.lower() else 'SATA'
  69   return family+' '+re.search(r'\d+',l)[0]+'Gb/s'
  70  return s
  71 
  72 def interface(v):
  73  s=clean(v);k=key(s)
  74  if 'nvme' in k:
  75   m=re.search(r'1\.[234]',s);return 'NVMe'+(' '+m[0] if m else '')
  76  if k=='msata':return 'mSATA'
  77  if 'sata' in k or 'serialata' in k or 'srieata' in k:return 'SATA'
  78  if 'sas' in k or 'attachedscsi' in k:return 'SAS'
  79  if k in ['m2']:return 'M.2'
  80  if 'type' in k or 'usb' in k or k in ['microb','typecc']:
  81   if ('typea' in k and 'typec' in k) or k in ['usbc/a','usbc a','usbca','typeca']:return 'USB Type-A / USB Type-C'
  82   if 'lightning' in k:return 'USB Type-A / Lightning'
  83   if 'micro' in k:return 'Micro USB'
  84   if 'typec' in k or 'usbc' in k:return 'USB Type-C'
  85   if 'typea' in k or k=='usba' or 'tipoa' in k:return 'USB Type-A'
  86   return bus(s)
  87  if k in ['pcie','pciexpress']:return 'PCIe'
  88  return s.replace('™','')
  89 def form(v):
  90  s=clean(v);l=s.lower().replace(',','.');k=key(l)
  91  if 'msata' in k:return 'mSATA'
  92  if '2280' in k or '22x80' in k:return 'M.2 2280'
  93  if 'm2' in k:return 'M.2'
  94  if '2.5' in l or 'sff' in l:return '2.5-inch'
  95  if '3.5' in l or '3 5' in l or 'lff' in l:return '3.5-inch'
  96  if 'low' in l and 'profile' in l:return 'Low Profile'
  97  if 'single' in l and 'slot' in l:return 'Single Slot'
  98  if 'dual' in l and 'slot' in l:return 'Dual Slot'
  99  if 'portable' in l or 'external' in l:return 'External'
 100  if 'atx' in l:return 'ATX'
 101  if 'mini' in l and 'itx' in l:return 'Mini ITX'
 102  if k in ['aic','pcieaddincard']:return 'AIC'
 103  return s
 104 
 105 def connection(v):
 106  s=clean(v);l=s.lower().replace(',','.');k=key(l)
 107  if 'msata' in k:return 'mSATA'
 108  if k=='m2':return 'M.2'
 109  if 'usb' in k or 'type' in k:return interface(s)
 110  size='2.5' if '2.5' in l or 'sff' in l else ('3.5' if '3.5' in l or '3. 5' in l or 'lff' in l else '')
 111  if size:return size+'-inch'+(' SATA' if 'sata' in l else ' SAS' if 'sas' in l else '')
 112  if k in ['aic','pcieaic','pciekaarthhhl']:return 'PCIe AIC'
 113  return s
 114 COLOR_ALIASES={'negru':'black','zwart':'black','sort':'black','dyb sort':'black','black-on-black':'black','noir':'black','blk':'black','nero':'black','musta':'black','czarny':'black','siyah':'black','zilver':'silver','silver colour':'silver','argintiu':'silver','argento':'silver','rood':'red','rosu':'red','rød':'red','blanco':'white','alb':'white','albastru':'blue','bl.':'blue','portocaliu':'orange','galben':'yellow','colbolt':'cobalt','cobalt trim':'cobalt','amber trim':'amber','titan grey':'titanium gray','titan gray':'titanium gray','titanium grey':'titanium gray','grey':'gray','chromium-gray':'chromium gray','chromium grey':'chromium gray','albastru deschis':'light blue','oceanblå':'ocean blue','bianco blu':'white/blue','alb-verde':'white/green','alb-galben':'white/yellow','zwart, blauw':'black/blue','svart/blå':'black/blue','svart / silver':'black/silver','zwart, zilver':'black/silver','siyah,metalk gr':'black/metallic gray','violet, blanc':'purple/white'}
 115 def color(v):
 116  s=clean(v).lower().replace('i̇','i');s=COLOR_ALIASES.get(s,s)
 117  s=s.replace('black with red accent','black/red').replace('metal casing with ','silver/').replace('metal/','silver/').replace('black w/amber','black/amber')
 118  s=re.sub(r'\s*(?:/|\+|,|\band\b)\s*','/',s)
 119  return '/'.join(COLOR_ALIASES.get(x,x).title() for x in s.split('/'))
 120 def number(v):
 121  s=clean(v).replace(' ','').replace(' ','')
 122  if not s:return None
 123  try:return float(s)
 124  except ValueError:
 125   if ',' in s and '.' in s:s=s.replace(',','') if s.rfind('.')>s.rfind(',') else s.replace('.','').replace(',','.')
 126   else:s=s.replace(',','.')
 127   m=re.search(r'-?\d+(?:\.\d+)?',s)
 128   return float(m[0]) if m else None
 129 
 130 def normalize(r):
 131  o={k:clean(r.get(k)) for k in ATTRS};o['brand']=BRANDS.get(key(o['brand']),o['brand'])
 132  text=o['title']+' '+o['description'];low=text.lower()
 133  if not o['brand']:
 134   for alias,canonical in sorted(BRANDS.items(),key=lambda x:-len(x[0])):
 135    if len(alias)>=3 and re.search(r'(?<![a-z])'+re.escape(alias)+r'(?![a-z])',re.sub(r'[^a-z0-9 ]','',o['title'].lower())):
 136     o['brand']=canonical;break
 137  if not o['brand']:
 138   families=[(r'\b(?:my passport|red ssd|blue 7mm)', 'Western Digital'),(r'\b(?:t[57](?: touch)? portable|portable ssd t[57]|8[567]0 (?:evo|pro)|970 (?:evo|pro))','Samsung'),(r'\b(?:nytro|skyhawk|constellation|archive hdd|enterprise capacity|enterprise performance|backup plus|ps4 portable game)', 'Seagate'),(r'\b(?:kc2000|kc2500|dc500[rmi])\b','Kingston'),(r'\b(?:dc s4500|dc p4800x)\b','Intel'),(r'\b(?:ventus|4gt oc|gaming x 6g)\b','MSI'),(r'\b(?:xc black|gt 1030 sc)\b','EVGA'),(r'\b(?:ph-gtx|gt710-sl)\b','ASUS'),(r'\bsx6000np\b','ADATA')]
 139   for pattern,brand in families:
 140    if re.search(pattern,low):o['brand']=brand;break
 141  o['chipset_name']=chipset(o['chipset_name'])
 142  o['product_type']=o['product_type'].upper()
 143  if not o['product_type']:
 144   o['product_type']='GPU' if o['chipset_name'] or re.search(r'geforce|radeon|quadro',low) else 'SSD' if 'ssd' in low or 'solid state' in low else 'USB_STICK' if re.search('flash drive|usb stick|memory stick',low) else 'HDD'
 145  for k in ['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']:
 146   n=number(o[k]);o[k]=fmt(n) if n is not None else ''
 147  # Capacity values are often raw TB even though the field is named GB.
 148  if o['storage_gb']:
 149   n=float(o['storage_gb']);context=o['title'] if re.search(r'\d[\d.,]*\s*[TG]B\b',o['title'],re.I) else text
 150   caps=[(float(a.replace(',','.')),u.upper()) for a,u in re.findall(r'(\d+(?:[.,]\d+)?)\s*(TB|GB)\b',context,re.I)]
 151   matching=[(a,u) for a,u in caps if abs(a-n)<max(.01,n*.005)]
 152   if any(u=='TB' for a,u in matching):n*=1000
 153   elif n<16 and o['product_type'] in ['HDD','SSD']:n*=1000
 154   elif n<16 and any(abs(a-n*1000)<max(1,a*.005) and u=='GB' for a,u in caps):n*=1000
 155   glued=re.search(r'USB\s*3\.[012](\d+)\s*GB\b',o['title'],re.I)
 156   if glued and len(glued[1])>=2 and n>float(glued[1]):n=float(glued[1])
 157   o['storage_gb']=fmt(n)
 158  if o['vram_gb']:
 159   n=float(o['vram_gb']);n=n/1024 if n>=1024 else 1 if n==1.024 else n;o['vram_gb']=fmt(n)
 160  # Infer measurement scale from explicit units matching the raw numeral, then physical geometry.
 161  dims=[float(o[k]) if o[k] else None for k in ['width_mm','length_mm','height_mm']]
 162  scale=1
 163  if dims[0] is not None and dims[1] is not None and dims[0]<15 and dims[1]<25:
 164   if re.search(r'\bcm\b',low):scale=10
 165   elif dims[0]>=2.5 and dims[0]<=4.5 and dims[1]>=4 and dims[1]<=8:scale=25.4
 166   elif o['product_type']=='GPU':scale=25.4
 167   elif dims[0]<1 or (dims[0]<5 and dims[1]<4):scale=25.4
 168   else:scale=10
 169  elif dims[0] is not None and dims[0]<=4 and o['product_type']=='HDD':scale=25.4
 170  elif dims[0] is not None and dims[0]<15 and o['product_type']=='GPU':scale=10
 171  elif dims[1] is not None and dims[1]<8 and o['product_type']=='GPU':scale=25.4
 172  elif dims[0] is not None and 5<dims[0]<10 and o['product_type']=='HDD':scale=10
 173  for k,n in zip(['width_mm','length_mm','height_mm'],dims):
 174   if n is None:continue
 175   unit_scale=scale
 176   value_pattern=re.escape(fmt(n))+r'(?:\.0+)?'
 177   # An explicit measurement unit attached to this value outranks geometry.
 178   # Exclude form-factor mentions by requiring a dimension label or a multi-axis expression.
 179   labeled=re.search(r'(?:'+{'width_mm':'width|w','length_mm':'length|depth|d|l','height_mm':'height|h'}[k]+r')\s*[:(]?\s*'+value_pattern+r'\s*(mm|cm|inches|inch|in\b|["”″])',low)
 180   if labeled:
 181    unit=labeled[1];unit_scale=1 if unit=='mm' else 10 if unit=='cm' else 25.4
 182   elif scale==1 and dims[0] is not None and dims[0]<=4 and o['product_type']=='HDD':unit_scale=25.4
 183   elif scale==10 and re.search(r'\binches\b',low) and re.search(value_pattern+r'\s*(?:x|inches)',low):unit_scale=25.4
 184   o[k]=fmt(n*unit_scale)
 185  if o['weight_g']:
 186   n=float(o['weight_g']);sc=1
 187   hits=[]
 188   for m in re.finditer(r'(\d+(?:[.,]\d+)?)\s*(kg|oz|lbs?|grams?|g)\b',low):
 189    v=float(m[1].replace(',','.'))
 190    if abs(v-n)<max(.0001,n*.001):hits.append(m[2])
 191   if 'kg' in hits:sc=1000
 192   elif 'oz' in hits:sc=28.349523125
 193   elif any(x in hits for x in ['lb','lbs']):sc=453.59237
 194   elif n<3:sc=453.59237 if (scale==25.4 or n in [2,1.43,1.36]) else 1000
 195   elif n==23.98 and o['product_type']=='HDD':sc=28.349523125
 196   o['weight_g']=fmt(n*sc)
 197  for k in ['read_speed_mb_s','write_speed_mb_s']:
 198   if o[k]:
 199    n=float(o[k])
 200    if n<20 and re.search(r'\b'+re.escape(fmt(n))+r'\s*GB/s',text,re.I):n*=1000
 201    o[k]=fmt(n)
 202  o['bus_type']=bus(o['bus_type'],o['interface_type']);o['interface_type']=interface(o['interface_type'])
 203  o['form_factor']=form(o['form_factor']);o['storage_connection_type']=connection(o['storage_connection_type'])
 204  m=o['memory_type'];mk=key(m)
 205  mm=re.search(r'(lpddr\s*\d+x?|gddr\s*\d+x?|hbm\s*\d*e?|ddr\s*\d+)',m,re.I)
 206  if mm:o['memory_type']=re.sub(r'\s+','',mm[0]).upper().replace('HBM2E','HBM2e')
 207  elif mk=='gdrr5':o['memory_type']='GDDR5'
 208  else:o['memory_type']=m.replace('™','')
 209  o['color']=color(o['color'])
 210  cur=o['priceCurrency'].upper();o['priceCurrency']={'ЛВ.':'BGN','LEI':'RON','KČ':'CZK','RM':'MYR','TL':'TRY','OR':'OMR'}.get(cur,cur)
 211  if o['priceCurrency'] and not re.fullmatch('[A-Z]{3}',o['priceCurrency']):o['priceCurrency']=''
 212  return o
 213 
 214 def main():
 215  maps=json.load(open(ROOT/'work/field_maps.json'));rows=[];mapping=[];coverage=[]
 216  for source,mp in maps.items():
 217   data=json.load(open(ROOT/f'task/input/data/{source}.json'));norm=[]
 218   for raw in data:
 219    r={mp[k]:v for k,v in raw.items()};o=normalize(r);norm.append(o);rows.append(dict(o,source=source))
 220   write_csv(ROOT/f'submission/normalization/{source}.csv',['record_id']+ATTRS,[dict(record_id=o['id'],**o) for o in norm])
 221   mapping.extend(dict(source_dataset=source,source_column=s,target_dataset='hardware_product',target_column=t,score='1') for s,t in mp.items())
 222   for k in ['product_type','memory_type','interface_type','bus_type','form_factor','brand','color']:
 223    n=sum(bool(o[k]) for o in norm)
 224    known={'product_type':lambda v:v in ['GPU','SSD','HDD','USB_STICK'], 'memory_type':lambda v:bool(re.fullmatch(r'(?:GDDR[3-7]X?|DDR[3-5]L?|LPDDR[45]X?|HBM[123]?[eE]?|TLC)',v)), 'interface_type':lambda v:bool(re.match(r'^(SATA|SAS|NVMe|USB|Micro USB|Lightning|PCIe|M\.2|mSATA|U\.2)',v)), 'bus_type':lambda v:bool(re.match(r'^(SATA|SAS|PCIe|USB|Thunderbolt|FireWire)',v)), 'form_factor':lambda v:v in ['2.5-inch','3.5-inch','M.2','M.2 2280','mSATA','Low Profile','External','ATX','AIC','HHHL','Single Slot','Dual Slot','Mini ITX'], 'brand':lambda v:v in set(BRANDS.values()), 'color':lambda v:all(t in ['Black','White','Blue','Red','Silver','Gray','Green','Yellow','Orange','Purple','Gold','Rose Gold','Cobalt','Amber','Indigo Blue','Titanium','Titanium Gray','Titanium Blue','Metallic Red','Chromium Gray','Light Blue','Ocean Blue','Teal'] for t in v.split('/'))}[k]
 225    canonical=sum(bool(o[k]) and known(o[k]) for o in norm)
 226    coverage.append(dict(source=source,attribute=k,non_null=n,canonical=canonical,unmapped=n-canonical,canonical_rate=canonical/n if n else 0))
 227  write_csv(ROOT/'submission/sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 228  write_csv(ROOT/'work/taxonomy_coverage.csv',['source','attribute','non_null','canonical','unmapped','canonical_rate'],coverage)
 229  (ROOT/'work/normalized.json').write_text(json.dumps(rows,ensure_ascii=False))
 230  plan={'references':{'GPU_Memory_Taxonomy.csv':'Variant','Storage_Interface_Taxonomy.csv':'Variant','Product_Type_Taxonomy.csv':'Subcategory / target enum'},'closed_sets':{'product_type':['GPU','SSD','HDD','USB_STICK']},'open_taxonomies':['memory_type','bus_type','interface_type','form_factor'],'aliases':'See normalize.py: BRANDS, COLOR_ALIASES, bus, interface, form, chipset. Open values are retained, not forced into the reference subset.','arrays':'No array attributes in this schema.','unmapped_policy':'Retain unknown open-category values; report them separately from known aliases.'}
 231  (ROOT/'work/taxonomy_plan.json').write_text(json.dumps(plan,indent=2))
 232  print('Normalized',len(rows),'records')
 233 if __name__=='__main__':main()
<<<END FILE work/normalize.py>>>
<<<FILE work/prepare.py (14 lines)>>>
   1 import json,csv,pathlib,collections
   2 ROOT=pathlib.Path(__file__).resolve().parents[1]
   3 attrs=list(json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties'])
   4 for p in sorted((ROOT/'task/input/data').glob('dataset_?.json')):
   5     data=json.load(open(p)); keys=list(data[0]); out=ROOT/'work'/f'{p.stem}_raw.csv'
   6     with open(out,'w') as f:
   7         w=csv.DictWriter(f,fieldnames=attrs);w.writeheader()
   8         w.writerows({t:r[s] for t,s in zip(attrs,keys)} for r in data)
   9     print(p.stem,len(data))
  10     for t,k in zip(attrs,keys):
  11         counts=collections.Counter(str(r[k]) for r in data if r[k] is not None)
  12         print(t,'nonnull',sum(counts.values()),'unique',len(counts),'common',counts.most_common(12))
  13     print()
  14 (ROOT/'work/field_maps.json').write_text(json.dumps({p.stem:dict(zip(list(json.load(open(p))[0]),attrs)) for p in sorted((ROOT/'task/input/data').glob('dataset_?.json'))},indent=2))
<<<END FILE work/prepare.py>>>
<<<FILE work/report.py (50 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 from normalize import *
   4 def main():
   5  model=json.load(open(ROOT/'work/model_config.json'));block=json.load(open(ROOT/'work/blocking_diagnostics.json'));diag=json.load(open(ROOT/'work/final_diagnostics.json'));audit=json.load(open(ROOT/'work/audit.json'))
   6  coverage=list(csv.DictReader(open(ROOT/'work/taxonomy_coverage.csv')))
   7  totals=collections.defaultdict(lambda:[0,0])
   8  for r in coverage:totals[r['attribute']][0]+=int(r['canonical']);totals[r['attribute']][1]+=int(r['non_null'])
   9  text=f'''# Product integration
  10 
  11 ## Entity and data
  12 One entity is one manufacturer's specific hardware configuration, not a family or an offer. All 3,012 source records are retained, using their original ids. Source sizes are 812, 812, 762, and 626. No external product data, benchmark labels, or correctness evaluator was used.
  13 
  14 ## Schema matching
  15 The source metadata and actual examples establish 25 direct semantic mappings per source. Depth maps to length, video memory is distinct from disk capacity, and model is distinct from manufacturer part number. `sm_mapping.csv` contains all 100 mappings. `work/mapping_inventory.csv` documents transformations. Native identifiers never serve as identity evidence.
  16 
  17 ## Normalization
  18 The exact per-record inputs to fusion are exported in all four normalization tables. Shared functions canonicalize brand aliases, category names, GPU chipset spelling, PCIe and SATA conventions, USB-IF aliases, memory technology, connector names, colors (including observed multilingual aliases), and form factors. Part-number suffixes remain intact. Numeric values use compact decimal strings without integer `.0` suffixes. Raw TB capacities convert with 1 TB = 1,000 GB; raw GPU MB values convert with 1 GB = 1,024 MB. Dimensions and weight use explicit source unit evidence when available and conservative geometry-based scale heuristics otherwise. Conversions include inches to mm, cm to mm, kg to grams, ounces and pounds to grams. Attached USB-version/capacity text is handled separately. Missing values remain empty. Product type and brand are inferred from source text only when supported.
  19 
  20 All three supplied taxonomy files were read. Product type is the schema's closed four-value enum; the other references are partial vocabularies and do not invalidate unlisted hardware terms. `work/taxonomy_plan.json` records policies and `work/taxonomy_coverage.csv` counts recognized versus retained open values. Recognized/nonempty values: {dict((k,f'{v[0]}/{v[1]}') for k,v in totals.items())}. Recognition rates measure coverage, not correctness. Original conflicting title/description extractions are not silently replaced with outside facts.
  21 
  22 ## Blocking
  23 The complete candidate union combines bidirectional top-35 word-TFIDF neighbors, top-35 character-TFIDF neighbors, top-40 embedding neighbors, exact model numbers, brand/model keys, and brand/type/capacity or chipset blocks. Embeddings are cached 256-dimensional text-embedding-3-small vectors made from supplied product fields. No embeddings or network calls are needed on rebuild.
  24 
  25 Full cross-source Cartesian size: {block['full_pairs']:,}. Exported candidates: {block['candidates']:,}. Reduction ratio: {block['reduction_ratio']:.4%}. Zero-candidate records: {block['zero_candidates']}. Per-record candidate quantiles (min, 25%, median, 75%, 95%, max): {block['candidates_per_record_quantiles']}. Per-source-pair counts: {block['by_source_pair']}. No correctness claim about blocking completeness is possible without independent labels.
  26 
  27 ## Matching
  28 Requested LLM-teacher committee-guided active-learning labels for all six source pairs. Labels are judgments of the service, not independent ground truth. The saved disjoint stratified split uses seed {model['seed']}: {model['train_size']} training pairs ({model['train_positive']} positive) and {model['val_size']} validation pairs ({model['val_positive']} positive). All comparable raw source fields were supplied to the teacher. Validation sampling is candidate-biased, so its recall is optimistic.
  29 
  30 The saved CPU CatBoost binary classifier uses {len(model['features'])} interpretable similarity features: TFIDF and embedding cosine, edit and token agreement, identifier overlap (including source-observed part numbers in titles/URLs), numeric tolerances, capacity evidence, and configuration markers. Missing evidence is distinct from agreement. Native record ids are excluded. GPU availability was checked (`True`), but this small classifier does not require GPU execution. Training used early stopping; saved trees: {model['iterations']}. Validation-selected threshold: {model['threshold']}. Validation precision: {model['validation']['precision']:.4f}; recall: {model['validation']['recall']:.4f}; F1: {model['validation']['f1']:.4f}; average precision: {model['average_precision']:.4f}. These are measurements on our teacher-label split only. The rebuild loads the saved model and never trains.
  31 
  32 Every candidate receives a score and pre-clustering binary decision in `matching/scored_pairs.csv`. Pairwise positive decisions: {diag['pairwise_positive']:,}.
  33 
  34 ## Refinement and clustering
  35 Merge candidate edges in descending score with deterministic tie-breaking, checking configuration consistency throughout each proposed merge. Observed nearly identical category inventories across sources support a one-record-per-source refinement constraint for these sampled tables; this is not asserted as a universal offer-identity rule. Contradictory capacities (2% tolerance), VRAM, categories, chipset variants, explicit physical form factors, or brands (except the observed HP/HPE alias relationship) cannot be joined through a weak transitive bridge. Unmatched records are singleton entities. `correspondences.csv` contains only accepted scored edges, not cluster-closure pairs.
  36 
  37 Final entities: {diag['entities']:,}. Accepted edges: {diag['accepted_edges']:,}. Proposed merges excluded by source multiplicity or configuration checks: {diag['contradictory_merges_rejected']:,}. Cluster size distribution: {diag['size_distribution']}. Clusters with within-source multiplicity: {diag['within_source_multiplicity_clusters']}.
  38 
  39 ## Fusion
  40 Fuse only the final membership, using exported normalized values. Ignore empties, vote on canonical values, and retain member-supported representatives. Numeric vote groups use 2% relative tolerance; incompatible numeric values are never averaged. Ties use support count, informativeness, and deterministic record/value ordering rather than assumed source accuracy. Model identifiers remain whole strings. Titles and descriptions use informative member representatives; offer-level URL/price/currency use deterministic source-supported values. Every fused attribute has optional cell-level provenance. Entity ids are stable functions of member native ids. `id` in the fused row is its entity id.
  41 
  42 Attribute disagreement rates among entities with nonempty evidence are recorded in `work/final_diagnostics.json`; they are diagnostics, not accuracy. No independent fusion labels exist. Known limitations include raw extraction errors, title/description conflicts, incomplete model identifiers, unobserved color or revision distinctions, ambiguous physical dimensions, and the source uniqueness assumption. Fusion may retain an incorrect but supported extraction where member evidence cannot resolve a conflict.
  43 
  44 ## Validation and reproducibility
  45 `work/audit.json` checks normalized record counts, numeric bounds, category enum, membership coverage, accepted-edge inclusion in candidates, and cell provenance. It found {len(audit['schema_range_violations'])} numeric/category violations, {len(audit['provenance_errors'])} provenance problems, and {len(audit['correspondences_outside_candidates'])} out-of-candidate correspondences. Every one of the {audit['membership_records']} membership records is unique and resolves to a native source id. `scripts/self_check.py` is run after the final revision. It checks contracts and joins, not benchmark correctness.
  46 
  47 Run `bash work/rebuild.sh` to regenerate every submission data file and this report with no network, labels request, or training. Writes are atomic via temporary files and rename. Cached embeddings and the saved classifier are included in the workspace.
  48 '''
  49  tmp=ROOT/'submission/report.md.tmp';tmp.write_text(text);tmp.replace(ROOT/'submission/report.md')
  50 if __name__=='__main__':main()
<<<END FILE work/report.py>>>
<<<FILE work/request_labels.py (11 lines)>>>
   1 import subprocess,concurrent.futures,json,pathlib,time
   2 P='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
   3 root=pathlib.Path(__file__).resolve().parents[1]
   4 cols=list(json.load(open(root/'task/input/schemamatching/target_schema.json'))['properties'])
   5 sm=json.dumps({x:x for x in cols})
   6 def run(pair):
   7  a,b=pair
   8  while not (root/f'work/emb/dataset_{b}.npy').exists():time.sleep(3)
   9  cmd=[P,'-I','scripts/adl_label.py','--left-csv',f'work/dataset_{a}_raw.csv','--right-csv',f'work/dataset_{b}_raw.csv','--embeddings-dir','work/emb','--left-emb',f'dataset_{a}.npy','--right-emb',f'dataset_{b}.npy','--left-schema-map',sm,'--right-schema-map',sm,'--target-size','1500','--target-positives','300','--faiss-k','50','--seed-size','150','--seed-positives','30','--run-name',f'products_{a}_{b}']
  10  with open(root/f'work/labels_{a}_{b}.log','w') as f: return subprocess.run(cmd,cwd=root,stdout=f,stderr=subprocess.STDOUT).returncode
  11 with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:print(list(ex.map(run,[(2,1),(3,1),(4,1),(3,2),(4,2),(4,3)])))
<<<END FILE work/request_labels.py>>>
<<<FILE work/resolve.py (77 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 from normalize import *
   4 import numpy as np
   5 NUMERIC=['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']
   6 def compatible(r,s):
   7  for k in ['product_type','vram_gb','chipset_name']:
   8   if r[k] and s[k] and key(r[k])!=key(s[k]):return False
   9  if r['storage_gb'] and s['storage_gb']:
  10   a,b=float(r['storage_gb']),float(s['storage_gb'])
  11   if abs(a-b)>.02*max(a,b):return False
  12  if r['brand'] and s['brand'] and r['brand']!=s['brand'] and {r['brand'],s['brand']}!={'HP','HPE'}:return False
  13  a,b=r['form_factor'],s['form_factor']
  14  physical={'2.5-inch','3.5-inch','M.2','M.2 2280','mSATA','AIC'}
  15  if a in physical and b in physical and a!=b and {a,b}!={'M.2','M.2 2280'}:return False
  16  return True
  17 
  18 def resolve(rows,pairs,scores,threshold):
  19  decisions=scores>=threshold
  20  write_csv(ROOT/'submission/matching/scored_pairs.csv',['id1','id2','score','decision'],[dict(id1=rows[a]['id'],id2=rows[b]['id'],score='%.7f'%v,decision=int(d)) for (a,b),v,d in zip(pairs,scores,decisions)])
  21  parent=list(range(len(rows)));members={i:[i] for i in range(len(rows))}
  22  def find(a):
  23   while a!=parent[a]:parent[a]=parent[parent[a]];a=parent[a]
  24   return a
  25  accepted=[];rejected=[]
  26  for ix in sorted(np.flatnonzero(decisions),key=lambda i:(-scores[i],tuple(pairs[i]))):
  27   a,b=map(int,pairs[ix]);ra,rb=find(a),find(b)
  28   if ra!=rb:
  29    # These source samples have near-identical per-category inventories; resolve alternative offers one per source.
  30    duplicate_sources=bool({rows[x]['source'] for x in members[ra]} & {rows[y]['source'] for y in members[rb]})
  31    if duplicate_sources or any(not compatible(rows[x],rows[y]) for x in members[ra] for y in members[rb]):
  32     rejected.append((a,b,float(scores[ix])));continue
  33    parent[rb]=ra;members[ra]+=members.pop(rb)
  34   accepted.append(dict(id1=rows[a]['id'],id2=rows[b]['id'],score='%.7f'%scores[ix]))
  35  write_csv(ROOT/'submission/correspondences.csv',['id1','id2','score'],accepted)
  36  membership=[];fused=[];prov=[];conflicts=collections.Counter();nonempty=collections.Counter()
  37  for inds in sorted(members.values(),key=lambda inds:min(rows[i]['id'] for i in inds)):
  38   rs=[rows[i] for i in sorted(inds,key=lambda i:rows[i]['id'])];cid='product_'+min(r['id'] for r in rs)
  39   membership.extend(dict(record_id=r['id'],source=r['source'],cluster_id=cid) for r in rs)
  40   result={'_id':cid}
  41   anchor=next((r for r in rs if r['url']),rs[0])
  42   for k in ATTRS:
  43    vs=[r[k] for r in rs if r[k]]
  44    if not vs:result[k]='';continue
  45    nonempty[k]+=1
  46    buckets=collections.defaultdict(list)
  47    for r in rs:
  48     if not r[k]:continue
  49     v=r[k]
  50     if k in NUMERIC:
  51      # Numeric votes are tolerance buckets; retain a member's value rather than average.
  52      same=next((q for q in buckets if abs(float(q)-float(v))<=.02*max(abs(float(q)),abs(float(v)),.001)),v)
  53     elif k in ['title','description','url']:same=v
  54     else:same=key(v)
  55     buckets[same].append(r)
  56    if len(buckets)>1:conflicts[k]+=1
  57    if k in ['title','description']:
  58     # Choose a supported, informative representative with moderate text length.
  59     chosen=max(vs,key=lambda v:(min(len(v),250 if k=='title' else 2000),v))
  60     support=[r for r in rs if r[k]==chosen]
  61    elif k in ['url','price','priceCurrency']:
  62     chosen=anchor[k];support=[r for r in rs if r[k]==chosen] if chosen else []
  63    else:
  64     winning=max(buckets.values(),key=lambda group:(len(group),max(len(r[k]) for r in group),min(r['id'] for r in group)))
  65     counts=collections.Counter(r[k] for r in winning);chosen=max(counts,key=lambda v:(counts[v],len(v),v));support=[r for r in winning if r[k]==chosen]
  66    result[k]=chosen
  67    if chosen:prov.append(dict(_id=cid,attribute=k,record_ids='|'.join(r['id'] for r in support)))
  68   result['id']=cid
  69   fused.append(result)
  70  write_csv(ROOT/'submission/membership.csv',['record_id','source','cluster_id'],membership)
  71  write_csv(ROOT/'submission/fused.csv',['_id']+ATTRS,fused)
  72  write_csv(ROOT/'submission/fusion/provenance.csv',['_id','attribute','record_ids'],prov)
  73  sizes=collections.Counter(len(x) for x in members.values());multiplicity=sum(len({rows[i]['source'] for i in ids})<len(ids) for ids in members.values())
  74  diag={'entities':len(members),'size_distribution':dict(sizes),'within_source_multiplicity_clusters':multiplicity,'pairwise_positive':int(decisions.sum()),'accepted_edges':len(accepted),'contradictory_merges_rejected':len(rejected),'disagreement_rate':{k:conflicts[k]/nonempty[k] for k in nonempty},'fused_missing':{k:sum(not r[k] for r in fused) for k in ATTRS}}
  75  (ROOT/'work/final_diagnostics.json').write_text(json.dumps(diag,indent=2))
  76  (ROOT/'work/rejected_merges.json').write_text(json.dumps(rejected))
  77  print(json.dumps(diag,indent=2))
<<<END FILE work/resolve.py>>>
<<<FILE work/train.py (58 lines)>>>
   1 import sys,pathlib
   2 sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
   3 sys.path.append(str(pathlib.Path(__file__).resolve().parent/'pylibs'))
   4 from matcher import Evidence
   5 from normalize import *
   6 import numpy as np,pickle
   7 from catboost import CatBoostClassifier
   8 from sklearn.model_selection import train_test_split
   9 from sklearn.metrics import precision_recall_fscore_support,average_precision_score
  10 
  11 def labels_from_responses():
  12  labels={};responses=[]
  13  for p in sorted((ROOT/'work/adl/responses').glob('*.json')):
  14   response=json.load(open(p))
  15   if not response.get('ok'):continue
  16   responses.append(response)
  17   label_path=pathlib.Path(response['labels_csv'])
  18   if not label_path.is_absolute():label_path=ROOT/label_path
  19   for r in csv.DictReader(open(label_path)):
  20    a,b=sorted((r['id1'],r['id2']));labels[(a,b)]=int(r['label'].lower() in ['true','1','yes'])
  21  if not responses:
  22   # Completed seed phases are usable teacher judgments even before the active phase returns.
  23   for run in sorted((ROOT/'work/adl/runs').glob('*')):
  24    state=run/'run_state.json';lp=run/'seed_labels_internal.csv'
  25    if not state.exists() or not lp.exists() or json.load(open(state)).get('stage')!='seed_done':continue
  26    req=json.load(open(ROOT/'work/adl/requests'/f'{run.name.split("-")[-1]}.json'))
  27    left=list(csv.DictReader(open(run/'prefiltered_left.csv')));right=list(csv.DictReader(open(ROOT/req['right_csv'])))
  28    for r in csv.DictReader(open(lp)):
  29     a=left[int(r['id1'].split(':')[-1])]['id'];b=right[int(r['id2'].split(':')[-1])]['id']
  30     labels[tuple(sorted((a,b)))]=int(r['label'].lower() in ['true','1','yes'])
  31    responses.append({'seed_run':run.name})
  32  return labels,responses
  33 
  34 def main():
  35  e=Evidence();labels,responses=labels_from_responses()
  36  assert len(responses)>=2, f'Only {len(responses)} labeling responses ready'
  37  (ROOT/'work/training_label_sources.json').write_text(json.dumps(responses,indent=2))
  38  pairs=[];y=[];native=[]
  39  for (a,b),label in sorted(labels.items()):
  40   if a not in e.ids or b not in e.ids:raise ValueError((a,b))
  41   i,j=sorted((e.ids[a],e.ids[b]));pairs.append((i,j));y.append(label);native.append((a,b,label))
  42  X=e.matrix(pairs);y=np.array(y);indices=np.arange(len(y));tr,va=train_test_split(indices,test_size=.25,random_state=8723,stratify=y)
  43  write_csv(ROOT/'work/labels_train.csv',['id1','id2','label'],[dict(id1=native[i][0],id2=native[i][1],label=native[i][2]) for i in tr])
  44  write_csv(ROOT/'work/labels_val.csv',['id1','id2','label'],[dict(id1=native[i][0],id2=native[i][1],label=native[i][2]) for i in va])
  45  model=CatBoostClassifier(iterations=1800,depth=6,learning_rate=.035,l2_leaf_reg=5,loss_function='Logloss',eval_metric='PRAUC',random_seed=8723,thread_count=8,verbose=200,allow_writing_files=False)
  46  model.fit(X[tr],y[tr],eval_set=(X[va],y[va]),early_stopping_rounds=180)
  47  model.save_model(str(ROOT/'work/matcher.cbm'))
  48  scores=model.predict_proba(X[va])[:,1];sweep=[]
  49  for threshold in np.arange(.1,.951,.025):
  50   p,r,f,_=precision_recall_fscore_support(y[va],scores>=threshold,average='binary',zero_division=0)
  51   sweep.append(dict(threshold=round(float(threshold),4),precision=p,recall=r,f1=f))
  52  best=max(sweep,key=lambda d:(d['f1'],d['precision'],d['threshold']))
  53  (ROOT/'work/model_config.json').write_text(json.dumps({'threshold':best['threshold'],'train_size':len(tr),'val_size':len(va),'train_positive':int(y[tr].sum()),'val_positive':int(y[va].sum()),'validation':best,'average_precision':average_precision_score(y[va],scores),'iterations':model.tree_count_,'seed':8723,'features':e.names},indent=2))
  54  write_csv(ROOT/'work/threshold_sweep.csv',['threshold','precision','recall','f1'],sweep)
  55  write_csv(ROOT/'work/validation_predictions.csv',['id1','id2','label','score'],[dict(id1=native[i][0],id2=native[i][1],label=int(y[i]),score=float(s)) for i,s in zip(va,scores)])
  56  write_csv(ROOT/'work/feature_importance.csv',['feature','importance'],[dict(feature=n,importance=float(v)) for n,v in sorted(zip(e.names,model.feature_importances_),key=lambda x:-x[1])])
  57  print('SAVED',best)
  58 if __name__=='__main__':main()
<<<END FILE work/train.py>>>
<<<FILE submission/report.md (39 lines)>>>
   1 # Product integration
   2 
   3 ## Entity and data
   4 One entity is one manufacturer's specific hardware configuration, not a family or an offer. All 3,012 source records are retained, using their original ids. Source sizes are 812, 812, 762, and 626. No external product data, benchmark labels, or correctness evaluator was used.
   5 
   6 ## Schema matching
   7 The source metadata and actual examples establish 25 direct semantic mappings per source. Depth maps to length, video memory is distinct from disk capacity, and model is distinct from manufacturer part number. `sm_mapping.csv` contains all 100 mappings. `work/mapping_inventory.csv` documents transformations. Native identifiers never serve as identity evidence.
   8 
   9 ## Normalization
  10 The exact per-record inputs to fusion are exported in all four normalization tables. Shared functions canonicalize brand aliases, category names, GPU chipset spelling, PCIe and SATA conventions, USB-IF aliases, memory technology, connector names, colors (including observed multilingual aliases), and form factors. Part-number suffixes remain intact. Numeric values use compact decimal strings without integer `.0` suffixes. Raw TB capacities convert with 1 TB = 1,000 GB; raw GPU MB values convert with 1 GB = 1,024 MB. Dimensions and weight use explicit source unit evidence when available and conservative geometry-based scale heuristics otherwise. Conversions include inches to mm, cm to mm, kg to grams, ounces and pounds to grams. Attached USB-version/capacity text is handled separately. Missing values remain empty. Product type and brand are inferred from source text only when supported.
  11 
  12 All three supplied taxonomy files were read. Product type is the schema's closed four-value enum; the other references are partial vocabularies and do not invalidate unlisted hardware terms. `work/taxonomy_plan.json` records policies and `work/taxonomy_coverage.csv` counts recognized versus retained open values. Recognized/nonempty values: {'product_type': '3012/3012', 'memory_type': '761/774', 'interface_type': '1569/1574', 'bus_type': '2285/2286', 'form_factor': '1520/1527', 'brand': '2882/2958', 'color': '359/365'}. Recognition rates measure coverage, not correctness. Original conflicting title/description extractions are not silently replaced with outside facts.
  13 
  14 ## Blocking
  15 The complete candidate union combines bidirectional top-35 word-TFIDF neighbors, top-35 character-TFIDF neighbors, top-40 embedding neighbors, exact model numbers, brand/model keys, and brand/type/capacity or chipset blocks. Embeddings are cached 256-dimensional text-embedding-3-small vectors made from supplied product fields. No embeddings or network calls are needed on rebuild.
  16 
  17 Full cross-source Cartesian size: 3,390,468. Exported candidates: 344,595. Reduction ratio: 89.8364%. Zero-candidate records: 0. Per-record candidate quantiles (min, 25%, median, 75%, 95%, max): [134.0, 191.75, 215.0, 252.25, 334.4499999999998, 545.0]. Per-source-pair counts: {'dataset_1--dataset_2': 61136, 'dataset_1--dataset_3': 60064, 'dataset_1--dataset_4': 55087, 'dataset_2--dataset_3': 60033, 'dataset_2--dataset_4': 55290, 'dataset_3--dataset_4': 52985}. No correctness claim about blocking completeness is possible without independent labels.
  18 
  19 ## Matching
  20 Requested LLM-teacher committee-guided active-learning labels for all six source pairs. Labels are judgments of the service, not independent ground truth. The saved disjoint stratified split uses seed 8723: 7880 training pairs (1321 positive) and 2627 validation pairs (441 positive). All comparable raw source fields were supplied to the teacher. Validation sampling is candidate-biased, so its recall is optimistic.
  21 
  22 The saved CPU CatBoost binary classifier uses 141 interpretable similarity features: TFIDF and embedding cosine, edit and token agreement, identifier overlap (including source-observed part numbers in titles/URLs), numeric tolerances, capacity evidence, and configuration markers. Missing evidence is distinct from agreement. Native record ids are excluded. GPU availability was checked (`True`), but this small classifier does not require GPU execution. Training used early stopping; saved trees: 1781. Validation-selected threshold: 0.45. Validation precision: 0.8881; recall: 0.8639; F1: 0.8759; average precision: 0.9422. These are measurements on our teacher-label split only. The rebuild loads the saved model and never trains.
  23 
  24 Every candidate receives a score and pre-clustering binary decision in `matching/scored_pairs.csv`. Pairwise positive decisions: 4,053.
  25 
  26 ## Refinement and clustering
  27 Merge candidate edges in descending score with deterministic tie-breaking, checking configuration consistency throughout each proposed merge. Observed nearly identical category inventories across sources support a one-record-per-source refinement constraint for these sampled tables; this is not asserted as a universal offer-identity rule. Contradictory capacities (2% tolerance), VRAM, categories, chipset variants, explicit physical form factors, or brands (except the observed HP/HPE alias relationship) cannot be joined through a weak transitive bridge. Unmatched records are singleton entities. `correspondences.csv` contains only accepted scored edges, not cluster-closure pairs.
  28 
  29 Final entities: 1,066. Accepted edges: 3,261. Proposed merges excluded by source multiplicity or configuration checks: 792. Cluster size distribution: {'4': 451, '2': 119, '3': 237, '1': 259}. Clusters with within-source multiplicity: 0.
  30 
  31 ## Fusion
  32 Fuse only the final membership, using exported normalized values. Ignore empties, vote on canonical values, and retain member-supported representatives. Numeric vote groups use 2% relative tolerance; incompatible numeric values are never averaged. Ties use support count, informativeness, and deterministic record/value ordering rather than assumed source accuracy. Model identifiers remain whole strings. Titles and descriptions use informative member representatives; offer-level URL/price/currency use deterministic source-supported values. Every fused attribute has optional cell-level provenance. Entity ids are stable functions of member native ids. `id` in the fused row is its entity id.
  33 
  34 Attribute disagreement rates among entities with nonempty evidence are recorded in `work/final_diagnostics.json`; they are diagnostics, not accuracy. No independent fusion labels exist. Known limitations include raw extraction errors, title/description conflicts, incomplete model identifiers, unobserved color or revision distinctions, ambiguous physical dimensions, and the source uniqueness assumption. Fusion may retain an incorrect but supported extraction where member evidence cannot resolve a conflict.
  35 
  36 ## Validation and reproducibility
  37 `work/audit.json` checks normalized record counts, numeric bounds, category enum, membership coverage, accepted-edge inclusion in candidates, and cell provenance. It found 0 numeric/category violations, 0 provenance problems, and 0 out-of-candidate correspondences. Every one of the 3012 membership records is unique and resolves to a native source id. `scripts/self_check.py` is run after the final revision. It checks contracts and joins, not benchmark correctness.
  38 
  39 Run `bash work/rebuild.sh` to regenerate every submission data file and this report with no network, labels request, or training. Writes are atomic via temporary files and rename. Cached embeddings and the saved classifier are included in the workspace.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (101 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dataset_1,id,hardware_product,id,1
   3 dataset_1,manufacturer,hardware_product,brand,1
   4 dataset_1,product_name,hardware_product,title,1
   5 dataset_1,product_description,hardware_product,description,1
   6 dataset_1,list_price,hardware_product,price,1
   7 dataset_1,currency_code,hardware_product,priceCurrency,1
   8 dataset_1,product_url,hardware_product,url,1
   9 dataset_1,model_name,hardware_product,model,1
  10 dataset_1,manufacturer_part_number,hardware_product,model_number,1
  11 dataset_1,category,hardware_product,product_type,1
  12 dataset_1,gpu_chipset,hardware_product,chipset_name,1
  13 dataset_1,video_memory_gb,hardware_product,vram_gb,1
  14 dataset_1,capacity_gb,hardware_product,storage_gb,1
  15 dataset_1,sequential_read_mb_s,hardware_product,read_speed_mb_s,1
  16 dataset_1,sequential_write_mb_s,hardware_product,write_speed_mb_s,1
  17 dataset_1,bus_standard,hardware_product,bus_type,1
  18 dataset_1,interface,hardware_product,interface_type,1
  19 dataset_1,width_millimeters,hardware_product,width_mm,1
  20 dataset_1,length_millimeters,hardware_product,length_mm,1
  21 dataset_1,height_millimeters,hardware_product,height_mm,1
  22 dataset_1,weight_grams,hardware_product,weight_g,1
  23 dataset_1,connector,hardware_product,storage_connection_type,1
  24 dataset_1,memory_technology,hardware_product,memory_type,1
  25 dataset_1,colour,hardware_product,color,1
  26 dataset_1,form_factor,hardware_product,form_factor,1
  27 dataset_2,id,hardware_product,id,1
  28 dataset_2,brandName,hardware_product,brand,1
  29 dataset_2,name,hardware_product,title,1
  30 dataset_2,descriptionText,hardware_product,description,1
  31 dataset_2,priceAmount,hardware_product,price,1
  32 dataset_2,currency,hardware_product,priceCurrency,1
  33 dataset_2,productUrl,hardware_product,url,1
  34 dataset_2,modelName,hardware_product,model,1
  35 dataset_2,mpn,hardware_product,model_number,1
  36 dataset_2,productCategory,hardware_product,product_type,1
  37 dataset_2,chipset,hardware_product,chipset_name,1
  38 dataset_2,vramGb,hardware_product,vram_gb,1
  39 dataset_2,capacityGb,hardware_product,storage_gb,1
  40 dataset_2,readSpeedMbps,hardware_product,read_speed_mb_s,1
  41 dataset_2,writeSpeedMbps,hardware_product,write_speed_mb_s,1
  42 dataset_2,busType,hardware_product,bus_type,1
  43 dataset_2,interfaceType,hardware_product,interface_type,1
  44 dataset_2,widthMm,hardware_product,width_mm,1
  45 dataset_2,depthMm,hardware_product,length_mm,1
  46 dataset_2,heightMm,hardware_product,height_mm,1
  47 dataset_2,weightG,hardware_product,weight_g,1
  48 dataset_2,connectionType,hardware_product,storage_connection_type,1
  49 dataset_2,memoryType,hardware_product,memory_type,1
  50 dataset_2,color,hardware_product,color,1
  51 dataset_2,formFactor,hardware_product,form_factor,1
  52 dataset_3,id,hardware_product,id,1
  53 dataset_3,Brand,hardware_product,brand,1
  54 dataset_3,ProductTitle,hardware_product,title,1
  55 dataset_3,Details,hardware_product,description,1
  56 dataset_3,Price,hardware_product,price,1
  57 dataset_3,Currency,hardware_product,priceCurrency,1
  58 dataset_3,Link,hardware_product,url,1
  59 dataset_3,Model,hardware_product,model,1
  60 dataset_3,PartNo,hardware_product,model_number,1
  61 dataset_3,Type,hardware_product,product_type,1
  62 dataset_3,Chipset,hardware_product,chipset_name,1
  63 dataset_3,MemorySizeGB,hardware_product,vram_gb,1
  64 dataset_3,CapacityGB,hardware_product,storage_gb,1
  65 dataset_3,ReadMBs,hardware_product,read_speed_mb_s,1
  66 dataset_3,WriteMBs,hardware_product,write_speed_mb_s,1
  67 dataset_3,Bus,hardware_product,bus_type,1
  68 dataset_3,Interface,hardware_product,interface_type,1
  69 dataset_3,WidthMM,hardware_product,width_mm,1
  70 dataset_3,LengthMM,hardware_product,length_mm,1
  71 dataset_3,HeightMM,hardware_product,height_mm,1
  72 dataset_3,WeightG,hardware_product,weight_g,1
  73 dataset_3,Connector,hardware_product,storage_connection_type,1
  74 dataset_3,MemoryType,hardware_product,memory_type,1
  75 dataset_3,Colour,hardware_product,color,1
  76 dataset_3,FormFactor,hardware_product,form_factor,1
  77 dataset_4,id,hardware_product,id,1
  78 dataset_4,mfr,hardware_product,brand,1
  79 dataset_4,name,hardware_product,title,1
  80 dataset_4,desc,hardware_product,description,1
  81 dataset_4,amt,hardware_product,price,1
  82 dataset_4,cur,hardware_product,priceCurrency,1
  83 dataset_4,link,hardware_product,url,1
  84 dataset_4,mdl,hardware_product,model,1
  85 dataset_4,pn,hardware_product,model_number,1
  86 dataset_4,cat,hardware_product,product_type,1
  87 dataset_4,chip,hardware_product,chipset_name,1
  88 dataset_4,vram,hardware_product,vram_gb,1
  89 dataset_4,cap_gb,hardware_product,storage_gb,1
  90 dataset_4,rd_mbs,hardware_product,read_speed_mb_s,1
  91 dataset_4,wr_mbs,hardware_product,write_speed_mb_s,1
  92 dataset_4,bus,hardware_product,bus_type,1
  93 dataset_4,iface,hardware_product,interface_type,1
  94 dataset_4,w_mm,hardware_product,width_mm,1
  95 dataset_4,l_mm,hardware_product,length_mm,1
  96 dataset_4,h_mm,hardware_product,height_mm,1
  97 dataset_4,wt_g,hardware_product,weight_g,1
  98 dataset_4,conn,hardware_product,storage_connection_type,1
  99 dataset_4,mem,hardware_product,memory_type,1
 100 dataset_4,clr,hardware_product,color,1
 101 dataset_4,ff,hardware_product,form_factor,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 6,
   3  "invocations_left": 6,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 0,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 2.0689,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 12.9311
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/1e87830d7323.json (68 lines)>>>
   1 {
   2  "id": "1e87830d7323",
   3  "left_csv": "work/dataset_4_raw.csv",
   4  "right_csv": "work/dataset_1_raw.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dataset_4.npy",
   7  "right_emb": "dataset_1.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "price": "price",
  14   "priceCurrency": "priceCurrency",
  15   "url": "url",
  16   "model": "model",
  17   "model_number": "model_number",
  18   "product_type": "product_type",
  19   "chipset_name": "chipset_name",
  20   "vram_gb": "vram_gb",
  21   "storage_gb": "storage_gb",
  22   "read_speed_mb_s": "read_speed_mb_s",
  23   "write_speed_mb_s": "write_speed_mb_s",
  24   "bus_type": "bus_type",
  25   "interface_type": "interface_type",
  26   "width_mm": "width_mm",
  27   "length_mm": "length_mm",
  28   "height_mm": "height_mm",
  29   "weight_g": "weight_g",
  30   "storage_connection_type": "storage_connection_type",
  31   "memory_type": "memory_type",
  32   "color": "color",
  33   "form_factor": "form_factor"
  34  },
  35  "right_schema_map": {
  36   "id": "id",
  37   "brand": "brand",
  38   "title": "title",
  39   "description": "description",
  40   "price": "price",
  41   "priceCurrency": "priceCurrency",
  42   "url": "url",
  43   "model": "model",
  44   "model_number": "model_number",
  45   "product_type": "product_type",
  46   "chipset_name": "chipset_name",
  47   "vram_gb": "vram_gb",
  48   "storage_gb": "storage_gb",
  49   "read_speed_mb_s": "read_speed_mb_s",
  50   "write_speed_mb_s": "write_speed_mb_s",
  51   "bus_type": "bus_type",
  52   "interface_type": "interface_type",
  53   "width_mm": "width_mm",
  54   "length_mm": "length_mm",
  55   "height_mm": "height_mm",
  56   "weight_g": "weight_g",
  57   "storage_connection_type": "storage_connection_type",
  58   "memory_type": "memory_type",
  59   "color": "color",
  60   "form_factor": "form_factor"
  61  },
  62  "target_size": 1500,
  63  "target_positives": 300,
  64  "seed_size": 150,
  65  "seed_positives": 30,
  66  "faiss_k": 50,
  67  "run_name": "products_4_1"
  68 }
<<<END FILE work/adl/requests/1e87830d7323.json>>>
<<<FILE work/adl/requests/3858da121972.json (68 lines)>>>
   1 {
   2  "id": "3858da121972",
   3  "left_csv": "work/dataset_3_raw.csv",
   4  "right_csv": "work/dataset_1_raw.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dataset_3.npy",
   7  "right_emb": "dataset_1.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "price": "price",
  14   "priceCurrency": "priceCurrency",
  15   "url": "url",
  16   "model": "model",
  17   "model_number": "model_number",
  18   "product_type": "product_type",
  19   "chipset_name": "chipset_name",
  20   "vram_gb": "vram_gb",
  21   "storage_gb": "storage_gb",
  22   "read_speed_mb_s": "read_speed_mb_s",
  23   "write_speed_mb_s": "write_speed_mb_s",
  24   "bus_type": "bus_type",
  25   "interface_type": "interface_type",
  26   "width_mm": "width_mm",
  27   "length_mm": "length_mm",
  28   "height_mm": "height_mm",
  29   "weight_g": "weight_g",
  30   "storage_connection_type": "storage_connection_type",
  31   "memory_type": "memory_type",
  32   "color": "color",
  33   "form_factor": "form_factor"
  34  },
  35  "right_schema_map": {
  36   "id": "id",
  37   "brand": "brand",
  38   "title": "title",
  39   "description": "description",
  40   "price": "price",
  41   "priceCurrency": "priceCurrency",
  42   "url": "url",
  43   "model": "model",
  44   "model_number": "model_number",
  45   "product_type": "product_type",
  46   "chipset_name": "chipset_name",
  47   "vram_gb": "vram_gb",
  48   "storage_gb": "storage_gb",
  49   "read_speed_mb_s": "read_speed_mb_s",
  50   "write_speed_mb_s": "write_speed_mb_s",
  51   "bus_type": "bus_type",
  52   "interface_type": "interface_type",
  53   "width_mm": "width_mm",
  54   "length_mm": "length_mm",
  55   "height_mm": "height_mm",
  56   "weight_g": "weight_g",
  57   "storage_connection_type": "storage_connection_type",
  58   "memory_type": "memory_type",
  59   "color": "color",
  60   "form_factor": "form_factor"
  61  },
  62  "target_size": 1500,
  63  "target_positives": 300,
  64  "seed_size": 150,
  65  "seed_positives": 30,
  66  "faiss_k": 50,
  67  "run_name": "products_3_1"
  68 }
<<<END FILE work/adl/requests/3858da121972.json>>>
<<<FILE work/adl/requests/97329a2db9cb.json (68 lines)>>>
   1 {
   2  "id": "97329a2db9cb",
   3  "left_csv": "work/dataset_4_raw.csv",
   4  "right_csv": "work/dataset_3_raw.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dataset_4.npy",
   7  "right_emb": "dataset_3.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "price": "price",
  14   "priceCurrency": "priceCurrency",
  15   "url": "url",
  16   "model": "model",
  17   "model_number": "model_number",
  18   "product_type": "product_type",
  19   "chipset_name": "chipset_name",
  20   "vram_gb": "vram_gb",
  21   "storage_gb": "storage_gb",
  22   "read_speed_mb_s": "read_speed_mb_s",
  23   "write_speed_mb_s": "write_speed_mb_s",
  24   "bus_type": "bus_type",
  25   "interface_type": "interface_type",
  26   "width_mm": "width_mm",
  27   "length_mm": "length_mm",
  28   "height_mm": "height_mm",
  29   "weight_g": "weight_g",
  30   "storage_connection_type": "storage_connection_type",
  31   "memory_type": "memory_type",
  32   "color": "color",
  33   "form_factor": "form_factor"
  34  },
  35  "right_schema_map": {
  36   "id": "id",
  37   "brand": "brand",
  38   "title": "title",
  39   "description": "description",
  40   "price": "price",
  41   "priceCurrency": "priceCurrency",
  42   "url": "url",
  43   "model": "model",
  44   "model_number": "model_number",
  45   "product_type": "product_type",
  46   "chipset_name": "chipset_name",
  47   "vram_gb": "vram_gb",
  48   "storage_gb": "storage_gb",
  49   "read_speed_mb_s": "read_speed_mb_s",
  50   "write_speed_mb_s": "write_speed_mb_s",
  51   "bus_type": "bus_type",
  52   "interface_type": "interface_type",
  53   "width_mm": "width_mm",
  54   "length_mm": "length_mm",
  55   "height_mm": "height_mm",
  56   "weight_g": "weight_g",
  57   "storage_connection_type": "storage_connection_type",
  58   "memory_type": "memory_type",
  59   "color": "color",
  60   "form_factor": "form_factor"
  61  },
  62  "target_size": 1500,
  63  "target_positives": 300,
  64  "seed_size": 150,
  65  "seed_positives": 30,
  66  "faiss_k": 50,
  67  "run_name": "products_4_3"
  68 }
<<<END FILE work/adl/requests/97329a2db9cb.json>>>
<<<FILE work/adl/requests/b6dd88712d5a.json (68 lines)>>>
   1 {
   2  "id": "b6dd88712d5a",
   3  "left_csv": "work/dataset_2_raw.csv",
   4  "right_csv": "work/dataset_1_raw.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dataset_2.npy",
   7  "right_emb": "dataset_1.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "price": "price",
  14   "priceCurrency": "priceCurrency",
  15   "url": "url",
  16   "model": "model",
  17   "model_number": "model_number",
  18   "product_type": "product_type",
  19   "chipset_name": "chipset_name",
  20   "vram_gb": "vram_gb",
  21   "storage_gb": "storage_gb",
  22   "read_speed_mb_s": "read_speed_mb_s",
  23   "write_speed_mb_s": "write_speed_mb_s",
  24   "bus_type": "bus_type",
  25   "interface_type": "interface_type",
  26   "width_mm": "width_mm",
  27   "length_mm": "length_mm",
  28   "height_mm": "height_mm",
  29   "weight_g": "weight_g",
  30   "storage_connection_type": "storage_connection_type",
  31   "memory_type": "memory_type",
  32   "color": "color",
  33   "form_factor": "form_factor"
  34  },
  35  "right_schema_map": {
  36   "id": "id",
  37   "brand": "brand",
  38   "title": "title",
  39   "description": "description",
  40   "price": "price",
  41   "priceCurrency": "priceCurrency",
  42   "url": "url",
  43   "model": "model",
  44   "model_number": "model_number",
  45   "product_type": "product_type",
  46   "chipset_name": "chipset_name",
  47   "vram_gb": "vram_gb",
  48   "storage_gb": "storage_gb",
  49   "read_speed_mb_s": "read_speed_mb_s",
  50   "write_speed_mb_s": "write_speed_mb_s",
  51   "bus_type": "bus_type",
  52   "interface_type": "interface_type",
  53   "width_mm": "width_mm",
  54   "length_mm": "length_mm",
  55   "height_mm": "height_mm",
  56   "weight_g": "weight_g",
  57   "storage_connection_type": "storage_connection_type",
  58   "memory_type": "memory_type",
  59   "color": "color",
  60   "form_factor": "form_factor"
  61  },
  62  "target_size": 1500,
  63  "target_positives": 300,
  64  "seed_size": 150,
  65  "seed_positives": 30,
  66  "faiss_k": 50,
  67  "run_name": "products_2_1"
  68 }
<<<END FILE work/adl/requests/b6dd88712d5a.json>>>
<<<FILE work/adl/requests/b90d87e5f5c7.json (68 lines)>>>
   1 {
   2  "id": "b90d87e5f5c7",
   3  "left_csv": "work/dataset_4_raw.csv",
   4  "right_csv": "work/dataset_2_raw.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dataset_4.npy",
   7  "right_emb": "dataset_2.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "price": "price",
  14   "priceCurrency": "priceCurrency",
  15   "url": "url",
  16   "model": "model",
  17   "model_number": "model_number",
  18   "product_type": "product_type",
  19   "chipset_name": "chipset_name",
  20   "vram_gb": "vram_gb",
  21   "storage_gb": "storage_gb",
  22   "read_speed_mb_s": "read_speed_mb_s",
  23   "write_speed_mb_s": "write_speed_mb_s",
  24   "bus_type": "bus_type",
  25   "interface_type": "interface_type",
  26   "width_mm": "width_mm",
  27   "length_mm": "length_mm",
  28   "height_mm": "height_mm",
  29   "weight_g": "weight_g",
  30   "storage_connection_type": "storage_connection_type",
  31   "memory_type": "memory_type",
  32   "color": "color",
  33   "form_factor": "form_factor"
  34  },
  35  "right_schema_map": {
  36   "id": "id",
  37   "brand": "brand",
  38   "title": "title",
  39   "description": "description",
  40   "price": "price",
  41   "priceCurrency": "priceCurrency",
  42   "url": "url",
  43   "model": "model",
  44   "model_number": "model_number",
  45   "product_type": "product_type",
  46   "chipset_name": "chipset_name",
  47   "vram_gb": "vram_gb",
  48   "storage_gb": "storage_gb",
  49   "read_speed_mb_s": "read_speed_mb_s",
  50   "write_speed_mb_s": "write_speed_mb_s",
  51   "bus_type": "bus_type",
  52   "interface_type": "interface_type",
  53   "width_mm": "width_mm",
  54   "length_mm": "length_mm",
  55   "height_mm": "height_mm",
  56   "weight_g": "weight_g",
  57   "storage_connection_type": "storage_connection_type",
  58   "memory_type": "memory_type",
  59   "color": "color",
  60   "form_factor": "form_factor"
  61  },
  62  "target_size": 1500,
  63  "target_positives": 300,
  64  "seed_size": 150,
  65  "seed_positives": 30,
  66  "faiss_k": 50,
  67  "run_name": "products_4_2"
  68 }
<<<END FILE work/adl/requests/b90d87e5f5c7.json>>>
<<<FILE work/adl/requests/f80c4d6d793c.json (68 lines)>>>
   1 {
   2  "id": "f80c4d6d793c",
   3  "left_csv": "work/dataset_3_raw.csv",
   4  "right_csv": "work/dataset_2_raw.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dataset_3.npy",
   7  "right_emb": "dataset_2.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "brand": "brand",
  11   "title": "title",
  12   "description": "description",
  13   "price": "price",
  14   "priceCurrency": "priceCurrency",
  15   "url": "url",
  16   "model": "model",
  17   "model_number": "model_number",
  18   "product_type": "product_type",
  19   "chipset_name": "chipset_name",
  20   "vram_gb": "vram_gb",
  21   "storage_gb": "storage_gb",
  22   "read_speed_mb_s": "read_speed_mb_s",
  23   "write_speed_mb_s": "write_speed_mb_s",
  24   "bus_type": "bus_type",
  25   "interface_type": "interface_type",
  26   "width_mm": "width_mm",
  27   "length_mm": "length_mm",
  28   "height_mm": "height_mm",
  29   "weight_g": "weight_g",
  30   "storage_connection_type": "storage_connection_type",
  31   "memory_type": "memory_type",
  32   "color": "color",
  33   "form_factor": "form_factor"
  34  },
  35  "right_schema_map": {
  36   "id": "id",
  37   "brand": "brand",
  38   "title": "title",
  39   "description": "description",
  40   "price": "price",
  41   "priceCurrency": "priceCurrency",
  42   "url": "url",
  43   "model": "model",
  44   "model_number": "model_number",
  45   "product_type": "product_type",
  46   "chipset_name": "chipset_name",
  47   "vram_gb": "vram_gb",
  48   "storage_gb": "storage_gb",
  49   "read_speed_mb_s": "read_speed_mb_s",
  50   "write_speed_mb_s": "write_speed_mb_s",
  51   "bus_type": "bus_type",
  52   "interface_type": "interface_type",
  53   "width_mm": "width_mm",
  54   "length_mm": "length_mm",
  55   "height_mm": "height_mm",
  56   "weight_g": "weight_g",
  57   "storage_connection_type": "storage_connection_type",
  58   "memory_type": "memory_type",
  59   "color": "color",
  60   "form_factor": "form_factor"
  61  },
  62  "target_size": 1500,
  63  "target_positives": 300,
  64  "seed_size": 150,
  65  "seed_positives": 30,
  66  "faiss_k": 50,
  67  "run_name": "products_3_2"
  68 }
<<<END FILE work/adl/requests/f80c4d6d793c.json>>>
<<<FILE work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they are offers of the same product configuration as sold by its manufacturer.
<<<END FILE work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt>>>
<<<FILE work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (1 line)>>>
   1 {"id": "id", "brand": "brand", "title": "title", "description": "description", "price": "price", "priceCurrency": "priceCurrency", "url": "url", "model": "model", "model_number": "model_number", "product_type": "product_type", "chipset_name": "chipset_name", "vram_gb": "vram_gb", "storage_gb": "storage_gb", "read_speed_mb_s": "read_speed_mb_s", "write_speed_mb_s": "write_speed_mb_s", "bus_type": "bus_type", "interface_type": "interface_type", "width_mm": "width_mm", "length_mm": "length_mm", "height_mm": "height_mm", "weight_g": "weight_g", "storage_connection_type": "storage_connection_type", "memory_type": "memory_type", "color": "color", "form_factor": "form_factor"}
<<<END FILE work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json>>>
<<<FILE work/adl/runs/products_2_1-b6dd88712d5a/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 1597924,
   8     "completion_tokens": 417925,
   9     "total_tokens": 2015849,
  10     "seed_prompt_tokens": 391492,
  11     "seed_completion_tokens": 94801,
  12     "seed_total_tokens": 486293,
  13     "active_prompt_tokens": 1206432,
  14     "active_completion_tokens": 323124,
  15     "active_total_tokens": 1529556
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1597924,
  21     "completion_tokens": 417925,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/products_2_1-b6dd88712d5a/run_state.json>>>
<<<FILE work/adl/runs/products_2_1-b6dd88712d5a/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 150,
   3   "seed_pos": 30,
   4   "seed_neg": 120,
   5   "final_total": 1500,
   6   "final_pos": 300,
   7   "final_neg": 1200,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 812,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 50,
  16     "faiss_top_k": 48,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 40600,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 40600,
  22     "unique_pairs_after_cap": 40600,
  23     "source_pair_dedup_before": 40600,
  24     "source_pair_dedup_after": 40600,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1597924,
  31     "completion_tokens": 417925,
  32     "total_tokens": 2015849,
  33     "seed_prompt_tokens": 391492,
  34     "seed_completion_tokens": 94801,
  35     "seed_total_tokens": 486293,
  36     "active_prompt_tokens": 1206432,
  37     "active_completion_tokens": 323124,
  38     "active_total_tokens": 1529556
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1597924,
  44     "completion_tokens": 417925,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/products_2_1-b6dd88712d5a/summary.json>>>
<<<FILE work/adl/runs/products_3_1-3858da121972/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2098,
   4   "final_pos": 299,
   5   "final_neg": 1799,
   6   "token_usage": {
   7     "prompt_tokens": 1802949,
   8     "completion_tokens": 438349,
   9     "total_tokens": 2241298,
  10     "seed_prompt_tokens": 364794,
  11     "seed_completion_tokens": 79797,
  12     "seed_total_tokens": 444591,
  13     "active_prompt_tokens": 1438155,
  14     "active_completion_tokens": 358552,
  15     "active_total_tokens": 1796707
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1802949,
  21     "completion_tokens": 438349,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/products_3_1-3858da121972/run_state.json>>>
<<<FILE work/adl/runs/products_3_1-3858da121972/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 150,
   3   "seed_pos": 30,
   4   "seed_neg": 120,
   5   "final_total": 2098,
   6   "final_pos": 299,
   7   "final_neg": 1799,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 762,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 50,
  16     "faiss_top_k": 48,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 38100,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 38100,
  22     "unique_pairs_after_cap": 38100,
  23     "source_pair_dedup_before": 38100,
  24     "source_pair_dedup_after": 38100,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1802949,
  31     "completion_tokens": 438349,
  32     "total_tokens": 2241298,
  33     "seed_prompt_tokens": 364794,
  34     "seed_completion_tokens": 79797,
  35     "seed_total_tokens": 444591,
  36     "active_prompt_tokens": 1438155,
  37     "active_completion_tokens": 358552,
  38     "active_total_tokens": 1796707
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1802949,
  44     "completion_tokens": 438349,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/products_3_1-3858da121972/summary.json>>>
<<<FILE work/adl/runs/products_3_2-f80c4d6d793c/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1813,
   4   "final_pos": 296,
   5   "final_neg": 1517,
   6   "token_usage": {
   7     "prompt_tokens": 1638190,
   8     "completion_tokens": 414141,
   9     "total_tokens": 2052331,
  10     "seed_prompt_tokens": 421739,
  11     "seed_completion_tokens": 95695,
  12     "seed_total_tokens": 517434,
  13     "active_prompt_tokens": 1216451,
  14     "active_completion_tokens": 318446,
  15     "active_total_tokens": 1534897
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1638190,
  21     "completion_tokens": 414141,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/products_3_2-f80c4d6d793c/run_state.json>>>
<<<FILE work/adl/runs/products_3_2-f80c4d6d793c/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 150,
   3   "seed_pos": 30,
   4   "seed_neg": 120,
   5   "final_total": 1813,
   6   "final_pos": 296,
   7   "final_neg": 1517,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 761,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 50,
  16     "faiss_top_k": 48,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 38050,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 38050,
  22     "unique_pairs_after_cap": 38050,
  23     "source_pair_dedup_before": 38050,
  24     "source_pair_dedup_after": 38050,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1638190,
  31     "completion_tokens": 414141,
  32     "total_tokens": 2052331,
  33     "seed_prompt_tokens": 421739,
  34     "seed_completion_tokens": 95695,
  35     "seed_total_tokens": 517434,
  36     "active_prompt_tokens": 1216451,
  37     "active_completion_tokens": 318446,
  38     "active_total_tokens": 1534897
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1638190,
  44     "completion_tokens": 414141,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/products_3_2-f80c4d6d793c/summary.json>>>
<<<FILE work/adl/runs/products_4_1-1e87830d7323/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1995,
   4   "final_pos": 280,
   5   "final_neg": 1715,
   6   "token_usage": {
   7     "prompt_tokens": 1620390,
   8     "completion_tokens": 410673,
   9     "total_tokens": 2031063,
  10     "seed_prompt_tokens": 274799,
  11     "seed_completion_tokens": 59261,
  12     "seed_total_tokens": 334060,
  13     "active_prompt_tokens": 1345591,
  14     "active_completion_tokens": 351412,
  15     "active_total_tokens": 1697003
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1620390,
  21     "completion_tokens": 410673,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/products_4_1-1e87830d7323/run_state.json>>>
<<<FILE work/adl/runs/products_4_1-1e87830d7323/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 150,
   3   "seed_pos": 30,
   4   "seed_neg": 120,
   5   "final_total": 1995,
   6   "final_pos": 280,
   7   "final_neg": 1715,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 625,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 50,
  16     "faiss_top_k": 48,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 31250,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 31250,
  22     "unique_pairs_after_cap": 31250,
  23     "source_pair_dedup_before": 31250,
  24     "source_pair_dedup_after": 31250,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1620390,
  31     "completion_tokens": 410673,
  32     "total_tokens": 2031063,
  33     "seed_prompt_tokens": 274799,
  34     "seed_completion_tokens": 59261,
  35     "seed_total_tokens": 334060,
  36     "active_prompt_tokens": 1345591,
  37     "active_completion_tokens": 351412,
  38     "active_total_tokens": 1697003
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1620390,
  44     "completion_tokens": 410673,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/products_4_1-1e87830d7323/summary.json>>>
<<<FILE work/adl/runs/products_4_2-b90d87e5f5c7/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1500,
   4   "final_pos": 300,
   5   "final_neg": 1200,
   6   "token_usage": {
   7     "prompt_tokens": 1686039,
   8     "completion_tokens": 442865,
   9     "total_tokens": 2128904,
  10     "seed_prompt_tokens": 311702,
  11     "seed_completion_tokens": 72634,
  12     "seed_total_tokens": 384336,
  13     "active_prompt_tokens": 1374337,
  14     "active_completion_tokens": 370231,
  15     "active_total_tokens": 1744568
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1686039,
  21     "completion_tokens": 442865,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/products_4_2-b90d87e5f5c7/run_state.json>>>
<<<FILE work/adl/runs/products_4_2-b90d87e5f5c7/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 150,
   3   "seed_pos": 30,
   4   "seed_neg": 120,
   5   "final_total": 1500,
   6   "final_pos": 300,
   7   "final_neg": 1200,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 625,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 50,
  16     "faiss_top_k": 48,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 31250,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 31250,
  22     "unique_pairs_after_cap": 31250,
  23     "source_pair_dedup_before": 31250,
  24     "source_pair_dedup_after": 31250,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1686039,
  31     "completion_tokens": 442865,
  32     "total_tokens": 2128904,
  33     "seed_prompt_tokens": 311702,
  34     "seed_completion_tokens": 72634,
  35     "seed_total_tokens": 384336,
  36     "active_prompt_tokens": 1374337,
  37     "active_completion_tokens": 370231,
  38     "active_total_tokens": 1744568
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1686039,
  44     "completion_tokens": 442865,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/products_4_2-b90d87e5f5c7/summary.json>>>
<<<FILE work/adl/runs/products_4_3-97329a2db9cb/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1601,
   4   "final_pos": 287,
   5   "final_neg": 1314,
   6   "token_usage": {
   7     "prompt_tokens": 1419875,
   8     "completion_tokens": 382141,
   9     "total_tokens": 1802016,
  10     "seed_prompt_tokens": 370271,
  11     "seed_completion_tokens": 81941,
  12     "seed_total_tokens": 452212,
  13     "active_prompt_tokens": 1049604,
  14     "active_completion_tokens": 300200,
  15     "active_total_tokens": 1349804
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 1419875,
  21     "completion_tokens": 382141,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/products_4_3-97329a2db9cb/run_state.json>>>
<<<FILE work/adl/runs/products_4_3-97329a2db9cb/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 150,
   3   "seed_pos": 30,
   4   "seed_neg": 120,
   5   "final_total": 1601,
   6   "final_pos": 287,
   7   "final_neg": 1314,
   8   "target_total": 1500,
   9   "target_pos": 300,
  10   "target_neg": 1200,
  11   "faiss": {
  12     "faiss_queries": 625,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 50,
  16     "faiss_top_k": 48,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 31250,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 31250,
  22     "unique_pairs_after_cap": 31250,
  23     "source_pair_dedup_before": 31250,
  24     "source_pair_dedup_after": 31250,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 1419875,
  31     "completion_tokens": 382141,
  32     "total_tokens": 1802016,
  33     "seed_prompt_tokens": 370271,
  34     "seed_completion_tokens": 81941,
  35     "seed_total_tokens": 452212,
  36     "active_prompt_tokens": 1049604,
  37     "active_completion_tokens": 300200,
  38     "active_total_tokens": 1349804
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 1419875,
  44     "completion_tokens": 382141,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/products_4_3-97329a2db9cb/summary.json>>>
<<<FILE work/audit.json (14 lines)>>>
   1 {
   2   "normalization_source_counts": {
   3     "dataset_1": 812,
   4     "dataset_2": 812,
   5     "dataset_3": 762,
   6     "dataset_4": 626
   7   },
   8   "membership_records": 3012,
   9   "unique_members": 3012,
  10   "fused_rows": 1066,
  11   "schema_range_violations": [],
  12   "provenance_errors": [],
  13   "correspondences_outside_candidates": []
  14 }
<<<END FILE work/audit.json>>>
<<<FILE work/baseline_diagnostics.log (67 lines)>>>
   1 {
   2   "entities": 2112,
   3   "size_distribution": {
   4     "4": 113,
   5     "1": 1600,
   6     "3": 162,
   7     "2": 237
   8   },
   9   "within_source_multiplicity_clusters": 0,
  10   "pairwise_positive": 2453,
  11   "accepted_edges": 1266,
  12   "contradictory_merges_rejected": 1187,
  13   "disagreement_rate": {
  14     "id": 0.24242424242424243,
  15     "brand": 0.025235032162295893,
  16     "title": 0.21732954545454544,
  17     "description": 0.23910984848484848,
  18     "price": 0.22998046875,
  19     "priceCurrency": 0.2035485460818137,
  20     "url": 0.24242424242424243,
  21     "model": 0.15071283095723015,
  22     "model_number": 0.1130690161527166,
  23     "product_type": 0.0,
  24     "storage_gb": 0.0,
  25     "read_speed_mb_s": 0.014767932489451477,
  26     "write_speed_mb_s": 0.02072538860103627,
  27     "bus_type": 0.07533414337788578,
  28     "interface_type": 0.017905102954341987,
  29     "storage_connection_type": 0.10596026490066225,
  30     "form_factor": 0.024163568773234202,
  31     "width_mm": 0.007246376811594203,
  32     "height_mm": 0.017241379310344827,
  33     "weight_g": 0.0,
  34     "chipset_name": 0.0,
  35     "vram_gb": 0.0,
  36     "length_mm": 0.022058823529411766,
  37     "memory_type": 0.020036429872495445,
  38     "color": 0.04560260586319218
  39   },
  40   "fused_missing": {
  41     "id": 0,
  42     "brand": 91,
  43     "title": 0,
  44     "description": 0,
  45     "price": 64,
  46     "priceCurrency": 83,
  47     "url": 0,
  48     "model": 148,
  49     "model_number": 1431,
  50     "product_type": 0,
  51     "chipset_name": 1511,
  52     "vram_gb": 1522,
  53     "storage_gb": 644,
  54     "read_speed_mb_s": 1638,
  55     "write_speed_mb_s": 1726,
  56     "bus_type": 466,
  57     "interface_type": 995,
  58     "width_mm": 1974,
  59     "length_mm": 1976,
  60     "height_mm": 1938,
  61     "weight_g": 2017,
  62     "storage_connection_type": 1055,
  63     "memory_type": 1563,
  64     "color": 1805,
  65     "form_factor": 1036
  66   }
  67 }
<<<END FILE work/baseline_diagnostics.log>>>
<<<FILE work/blocking_diagnostics.json (22 lines)>>>
   1 {
   2   "by_source_pair": {
   3     "dataset_1--dataset_2": 61136,
   4     "dataset_1--dataset_3": 60064,
   5     "dataset_1--dataset_4": 55087,
   6     "dataset_2--dataset_3": 60033,
   7     "dataset_2--dataset_4": 55290,
   8     "dataset_3--dataset_4": 52985
   9   },
  10   "full_pairs": 3390468,
  11   "candidates": 344595,
  12   "reduction_ratio": 0.8983635887435009,
  13   "zero_candidates": 0,
  14   "candidates_per_record_quantiles": [
  15     134.0,
  16     191.75,
  17     215.0,
  18     252.25,
  19     334.4499999999998,
  20     545.0
  21   ]
  22 }
<<<END FILE work/blocking_diagnostics.json>>>
<<<FILE work/embed_cost.jsonl (4 lines)>>>
   1 {"ts": 1795184892.9723759, "out": "dataset_1.npy", "n": 812, "tokens": 33478, "cost_usd": 0.00067}
   2 {"ts": 1795184895.887374, "out": "dataset_2.npy", "n": 812, "tokens": 33583, "cost_usd": 0.000672}
   3 {"ts": 1795184898.2224567, "out": "dataset_3.npy", "n": 762, "tokens": 30333, "cost_usd": 0.000607}
   4 {"ts": 1795184900.7073138, "out": "dataset_4.npy", "n": 626, "tokens": 24566, "cost_usd": 0.000491}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/final_diagnostics.json (67 lines)>>>
   1 {
   2   "entities": 1066,
   3   "size_distribution": {
   4     "4": 451,
   5     "2": 119,
   6     "3": 237,
   7     "1": 259
   8   },
   9   "within_source_multiplicity_clusters": 0,
  10   "pairwise_positive": 4053,
  11   "accepted_edges": 3261,
  12   "contradictory_merges_rejected": 792,
  13   "disagreement_rate": {
  14     "id": 0.7570356472795498,
  15     "brand": 0.025193798449612403,
  16     "title": 0.7410881801125704,
  17     "description": 0.7532833020637899,
  18     "price": 0.7365439093484419,
  19     "priceCurrency": 0.6868495742667928,
  20     "url": 0.7570356472795498,
  21     "model": 0.5614213197969543,
  22     "model_number": 0.09538002980625931,
  23     "product_type": 0.0,
  24     "storage_gb": 0.0,
  25     "read_speed_mb_s": 0.04054054054054054,
  26     "write_speed_mb_s": 0.12554112554112554,
  27     "bus_type": 0.2758985200845666,
  28     "interface_type": 0.08361204013377926,
  29     "storage_connection_type": 0.30656934306569344,
  30     "form_factor": 0.1232638888888889,
  31     "width_mm": 0.015384615384615385,
  32     "height_mm": 0.049689440993788817,
  33     "weight_g": 0.011111111111111112,
  34     "chipset_name": 0.0,
  35     "vram_gb": 0.0,
  36     "length_mm": 0.023255813953488372,
  37     "memory_type": 0.04113924050632911,
  38     "color": 0.16243654822335024
  39   },
  40   "fused_missing": {
  41     "id": 0,
  42     "brand": 34,
  43     "title": 0,
  44     "description": 0,
  45     "price": 48,
  46     "priceCurrency": 59,
  47     "url": 0,
  48     "model": 81,
  49     "model_number": 395,
  50     "product_type": 0,
  51     "chipset_name": 757,
  52     "vram_gb": 761,
  53     "storage_gb": 352,
  54     "read_speed_mb_s": 770,
  55     "write_speed_mb_s": 835,
  56     "bus_type": 120,
  57     "interface_type": 468,
  58     "width_mm": 936,
  59     "length_mm": 937,
  60     "height_mm": 905,
  61     "weight_g": 976,
  62     "storage_connection_type": 518,
  63     "memory_type": 750,
  64     "color": 869,
  65     "form_factor": 490
  66   }
  67 }
<<<END FILE work/final_diagnostics.json>>>
<<<FILE work/inference_diagnostics.log (67 lines)>>>
   1 {
   2   "entities": 1066,
   3   "size_distribution": {
   4     "4": 451,
   5     "2": 119,
   6     "3": 237,
   7     "1": 259
   8   },
   9   "within_source_multiplicity_clusters": 0,
  10   "pairwise_positive": 4053,
  11   "accepted_edges": 3261,
  12   "contradictory_merges_rejected": 792,
  13   "disagreement_rate": {
  14     "id": 0.7570356472795498,
  15     "brand": 0.025193798449612403,
  16     "title": 0.7410881801125704,
  17     "description": 0.7532833020637899,
  18     "price": 0.7365439093484419,
  19     "priceCurrency": 0.6868495742667928,
  20     "url": 0.7570356472795498,
  21     "model": 0.5614213197969543,
  22     "model_number": 0.09538002980625931,
  23     "product_type": 0.0,
  24     "storage_gb": 0.0,
  25     "read_speed_mb_s": 0.04054054054054054,
  26     "write_speed_mb_s": 0.12554112554112554,
  27     "bus_type": 0.2758985200845666,
  28     "interface_type": 0.08361204013377926,
  29     "storage_connection_type": 0.30656934306569344,
  30     "form_factor": 0.1232638888888889,
  31     "width_mm": 0.015384615384615385,
  32     "height_mm": 0.049689440993788817,
  33     "weight_g": 0.011111111111111112,
  34     "chipset_name": 0.0,
  35     "vram_gb": 0.0,
  36     "length_mm": 0.023255813953488372,
  37     "memory_type": 0.04113924050632911,
  38     "color": 0.16243654822335024
  39   },
  40   "fused_missing": {
  41     "id": 0,
  42     "brand": 34,
  43     "title": 0,
  44     "description": 0,
  45     "price": 48,
  46     "priceCurrency": 59,
  47     "url": 0,
  48     "model": 81,
  49     "model_number": 395,
  50     "product_type": 0,
  51     "chipset_name": 757,
  52     "vram_gb": 761,
  53     "storage_gb": 352,
  54     "read_speed_mb_s": 770,
  55     "write_speed_mb_s": 835,
  56     "bus_type": 120,
  57     "interface_type": 468,
  58     "width_mm": 936,
  59     "length_mm": 937,
  60     "height_mm": 905,
  61     "weight_g": 976,
  62     "storage_connection_type": 518,
  63     "memory_type": 750,
  64     "color": 869,
  65     "form_factor": 490
  66   }
  67 }
<<<END FILE work/inference_diagnostics.log>>>
<<<FILE work/submission_manifest.json (14 lines)>>>
   1 {
   2   "membership.csv": "fa69c279a383f377366c6d53a32e5b7d68e06b215bad688002bf2032dcdcb007",
   3   "report.md": "44e5ef00e182814aad33d8be1288241e3715a5115be2df23317407e9241d84f9",
   4   "correspondences.csv": "332edfe807644a2a57d4a7d10ac3b480d03cc8ac1e657e1ae3fd5feeaf4122d3",
   5   "sm_mapping.csv": "3f47e486cab04b6c4ee651376a5c4cd8aeb6bd51c0d3e052db2c67d6a8b90887",
   6   "fused.csv": "de2c9c4fe716bc04e67a34bd8f74aa9ad4e57d1ae05a3ee2aa71d5c4c07d71cf",
   7   "matching/scored_pairs.csv": "76611371db433e6f1396a4039254acc468d993cbd1e02308c56a36c1fc63d28f",
   8   "normalization/dataset_1.csv": "4155246c83835ded15f53665effca222cdd5f2014a1e87eb61d1a8c1c96b1361",
   9   "normalization/dataset_3.csv": "89c5325e886275e24a7ed5d323d602e8f023c036f85a451951fe2eaf4357f613",
  10   "normalization/dataset_4.csv": "55c7061c0b1363917f4401014818654028fe0f32862776f8828f48b5f200f8d3",
  11   "normalization/dataset_2.csv": "d113ffb3ba6d4039988b8506694a1b0f88e519eecca5c57ff8516af2e7f08a3a",
  12   "fusion/provenance.csv": "2b5132c45754e400ade6f447172ae72e7a1f9e9c840f04bee00458f38b8a8508",
  13   "blocking/candidates.csv": "5af29b93eb61f0780ac9a60af949c9bab5bed1420cf14f64613d64aaea0011dd"
  14 }
<<<END FILE work/submission_manifest.json>>>
<<<FILE work/taxonomy_coverage.csv (29 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 dataset_1,product_type,812,812,0,1.0
   3 dataset_1,memory_type,210,205,5,0.9761904761904762
   4 dataset_1,interface_type,436,436,0,1.0
   5 dataset_1,bus_type,628,628,0,1.0
   6 dataset_1,form_factor,417,414,3,0.9928057553956835
   7 dataset_1,brand,797,774,23,0.9711417816813049
   8 dataset_1,color,120,119,1,0.9916666666666667
   9 dataset_2,product_type,812,812,0,1.0
  10 dataset_2,memory_type,204,200,4,0.9803921568627451
  11 dataset_2,interface_type,424,421,3,0.9929245283018868
  12 dataset_2,bus_type,598,598,0,1.0
  13 dataset_2,form_factor,410,408,2,0.9951219512195122
  14 dataset_2,brand,802,775,27,0.9663341645885287
  15 dataset_2,color,112,111,1,0.9910714285714286
  16 dataset_3,product_type,762,762,0,1.0
  17 dataset_3,memory_type,198,194,4,0.9797979797979798
  18 dataset_3,interface_type,381,379,2,0.994750656167979
  19 dataset_3,bus_type,573,573,0,1.0
  20 dataset_3,form_factor,374,373,1,0.9973262032085561
  21 dataset_3,brand,745,732,13,0.9825503355704698
  22 dataset_3,color,81,79,2,0.9753086419753086
  23 dataset_4,product_type,626,626,0,1.0
  24 dataset_4,memory_type,162,162,0,1.0
  25 dataset_4,interface_type,333,333,0,1.0
  26 dataset_4,bus_type,487,486,1,0.997946611909651
  27 dataset_4,form_factor,326,325,1,0.9969325153374233
  28 dataset_4,brand,614,601,13,0.9788273615635179
  29 dataset_4,color,52,50,2,0.9615384615384616
<<<END FILE work/taxonomy_coverage.csv>>>
<<<FILE work/taxonomy_plan.json (24 lines)>>>
   1 {
   2   "references": {
   3     "GPU_Memory_Taxonomy.csv": "Variant",
   4     "Storage_Interface_Taxonomy.csv": "Variant",
   5     "Product_Type_Taxonomy.csv": "Subcategory / target enum"
   6   },
   7   "closed_sets": {
   8     "product_type": [
   9       "GPU",
  10       "SSD",
  11       "HDD",
  12       "USB_STICK"
  13     ]
  14   },
  15   "open_taxonomies": [
  16     "memory_type",
  17     "bus_type",
  18     "interface_type",
  19     "form_factor"
  20   ],
  21   "aliases": "See normalize.py: BRANDS, COLOR_ALIASES, bus, interface, form, chipset. Open values are retained, not forced into the reference subset.",
  22   "arrays": "No array attributes in this schema.",
  23   "unmapped_policy": "Retain unknown open-category values; report them separately from known aliases."
  24 }
<<<END FILE work/taxonomy_plan.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 6,448,167 bytes; CSV, 344,595 data rows; header: id1,id2
submission/correspondences.csv: 93,629 bytes; CSV, 3,261 data rows; header: id1,id2,score
submission/fused.csv: 906,307 bytes; CSV, 1,066 data rows; header: _id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/fusion/provenance.csv: 678,178 bytes; CSV, 15,589 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 10,583,322 bytes; CSV, 344,595 data rows; header: id1,id2,score,decision
submission/membership.csv: 110,614 bytes; CSV, 3,012 data rows; header: record_id,source,cluster_id
submission/normalization/dataset_1.csv: 535,852 bytes; CSV, 812 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_2.csv: 459,792 bytes; CSV, 812 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_3.csv: 394,766 bytes; CSV, 762 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_4.csv: 300,961 bytes; CSV, 626 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/adl/responses/1e87830d7323.json: 2,542 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/3858da121972.json: 2,513 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/97329a2db9cb.json: 2,497 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/b6dd88712d5a.json: 2,503 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/b90d87e5f5c7.json: 2,541 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/responses/f80c4d6d793c.json: 2,526 bytes; JSON object of 13 keys, the first key "id", values boolean / null / number / object / string
work/adl/runs/products_2_1-b6dd88712d5a/active_labels_latest.csv: 169,238 bytes; CSV, 1,778 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_2_1-b6dd88712d5a/faiss_candidates.csv: 1,959,943 bytes; CSV, 40,600 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/products_2_1-b6dd88712d5a/labels_final.csv: 142,501 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_2_1-b6dd88712d5a/left_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_2_1-b6dd88712d5a/prefiltered_left.csv: 455,132 bytes; CSV, 812 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/adl/runs/products_2_1-b6dd88712d5a/prefiltered_left.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_2_1-b6dd88712d5a/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_2_1-b6dd88712d5a/right_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_2_1-b6dd88712d5a/seed_labels.csv: 9,240 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/products_2_1-b6dd88712d5a/seed_labels_internal.csv: 6,583 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/products_3_1-3858da121972/active_labels_latest.csv: 200,655 bytes; CSV, 2,098 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_3_1-3858da121972/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt (shown once)
work/adl/runs/products_3_1-3858da121972/faiss_candidates.csv: 1,839,551 bytes; CSV, 38,100 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/products_3_1-3858da121972/labels_final.csv: 200,655 bytes; the same bytes as work/adl/runs/products_3_1-3858da121972/active_labels_latest.csv (shown once)
work/adl/runs/products_3_1-3858da121972/left_full.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/products_3_1-3858da121972/left_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_3_1-3858da121972/prefiltered_left.csv: 390,400 bytes; CSV, 762 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/adl/runs/products_3_1-3858da121972/prefiltered_left.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/products_3_1-3858da121972/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_3_1-3858da121972/right_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_3_1-3858da121972/seed_labels.csv: 9,219 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/products_3_1-3858da121972/seed_labels_internal.csv: 6,538 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/products_3_2-f80c4d6d793c/active_labels_latest.csv: 172,814 bytes; CSV, 1,813 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_3_2-f80c4d6d793c/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt (shown once)
work/adl/runs/products_3_2-f80c4d6d793c/faiss_candidates.csv: 1,840,267 bytes; CSV, 38,050 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/products_3_2-f80c4d6d793c/labels_final.csv: 172,814 bytes; the same bytes as work/adl/runs/products_3_2-f80c4d6d793c/active_labels_latest.csv (shown once)
work/adl/runs/products_3_2-f80c4d6d793c/left_full.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/products_3_2-f80c4d6d793c/left_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_3_2-f80c4d6d793c/prefiltered_left.csv: 390,048 bytes; CSV, 761 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/adl/runs/products_3_2-f80c4d6d793c/prefiltered_left.npy: 779,392 bytes; binary (.npy), not opened
work/adl/runs/products_3_2-f80c4d6d793c/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_3_2-f80c4d6d793c/right_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_3_2-f80c4d6d793c/seed_labels.csv: 9,236 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/products_3_2-f80c4d6d793c/seed_labels_internal.csv: 6,544 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/products_4_1-1e87830d7323/active_labels_latest.csv: 190,468 bytes; CSV, 1,995 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_4_1-1e87830d7323/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt (shown once)
work/adl/runs/products_4_1-1e87830d7323/faiss_candidates.csv: 1,508,031 bytes; CSV, 31,250 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/products_4_1-1e87830d7323/labels_final.csv: 190,468 bytes; the same bytes as work/adl/runs/products_4_1-1e87830d7323/active_labels_latest.csv (shown once)
work/adl/runs/products_4_1-1e87830d7323/left_full.npy: 641,152 bytes; binary (.npy), not opened
work/adl/runs/products_4_1-1e87830d7323/left_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_4_1-1e87830d7323/prefiltered_left.csv: 296,781 bytes; CSV, 625 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/adl/runs/products_4_1-1e87830d7323/prefiltered_left.npy: 640,128 bytes; binary (.npy), not opened
work/adl/runs/products_4_1-1e87830d7323/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_4_1-1e87830d7323/right_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_4_1-1e87830d7323/seed_labels.csv: 9,236 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/products_4_1-1e87830d7323/seed_labels_internal.csv: 6,576 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/products_4_2-b90d87e5f5c7/active_labels_latest.csv: 193,962 bytes; CSV, 2,028 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_4_2-b90d87e5f5c7/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt (shown once)
work/adl/runs/products_4_2-b90d87e5f5c7/faiss_candidates.csv: 1,510,335 bytes; CSV, 31,250 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/products_4_2-b90d87e5f5c7/labels_final.csv: 143,108 bytes; CSV, 1,500 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_4_2-b90d87e5f5c7/left_full.npy: 641,152 bytes; binary (.npy), not opened
work/adl/runs/products_4_2-b90d87e5f5c7/left_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_4_2-b90d87e5f5c7/prefiltered_left.csv: 296,781 bytes; the same bytes as work/adl/runs/products_4_1-1e87830d7323/prefiltered_left.csv (shown once)
work/adl/runs/products_4_2-b90d87e5f5c7/prefiltered_left.npy: 640,128 bytes; binary (.npy), not opened
work/adl/runs/products_4_2-b90d87e5f5c7/right_full.npy: 831,616 bytes; binary (.npy), not opened
work/adl/runs/products_4_2-b90d87e5f5c7/right_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_4_2-b90d87e5f5c7/seed_labels.csv: 9,249 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/products_4_2-b90d87e5f5c7/seed_labels_internal.csv: 6,568 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/products_4_3-97329a2db9cb/active_labels_latest.csv: 151,951 bytes; CSV, 1,601 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/products_4_3-97329a2db9cb/entity_definition.txt: 124 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/entity_definition.txt (shown once)
work/adl/runs/products_4_3-97329a2db9cb/faiss_candidates.csv: 1,510,301 bytes; CSV, 31,250 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/products_4_3-97329a2db9cb/labels_final.csv: 151,951 bytes; the same bytes as work/adl/runs/products_4_3-97329a2db9cb/active_labels_latest.csv (shown once)
work/adl/runs/products_4_3-97329a2db9cb/left_full.npy: 641,152 bytes; binary (.npy), not opened
work/adl/runs/products_4_3-97329a2db9cb/left_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_4_3-97329a2db9cb/prefiltered_left.csv: 296,781 bytes; the same bytes as work/adl/runs/products_4_1-1e87830d7323/prefiltered_left.csv (shown once)
work/adl/runs/products_4_3-97329a2db9cb/prefiltered_left.npy: 640,128 bytes; binary (.npy), not opened
work/adl/runs/products_4_3-97329a2db9cb/right_full.npy: 780,416 bytes; binary (.npy), not opened
work/adl/runs/products_4_3-97329a2db9cb/right_schema_map.json: 678 bytes; the same bytes as work/adl/runs/products_2_1-b6dd88712d5a/left_schema_map.json (shown once)
work/adl/runs/products_4_3-97329a2db9cb/seed_labels.csv: 9,242 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/products_4_3-97329a2db9cb/seed_labels_internal.csv: 6,568 bytes; CSV, 150 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/candidate_features.npz: 25,590,608 bytes; binary (.npz), not opened
work/dataset_1_raw.csv: 532,114 bytes; CSV, 812 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/dataset_2_raw.csv: 455,945 bytes; CSV, 812 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/dataset_3_raw.csv: 391,163 bytes; CSV, 762 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/dataset_4_raw.csv: 297,716 bytes; CSV, 626 data rows; header: id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/emb/dataset_1.npy: 831,616 bytes; binary (.npy), not opened
work/emb/dataset_2.npy: 831,616 bytes; binary (.npy), not opened
work/emb/dataset_3.npy: 780,416 bytes; binary (.npy), not opened
work/emb/dataset_4.npy: 641,152 bytes; binary (.npy), not opened
work/evidence.pkl: 123,368,530 bytes; binary (.pkl), not opened
work/feature_importance.csv: 4,974 bytes; CSV, 141 data rows; header: feature,importance
work/feature_names.json: 2,545 bytes; JSON list of 141 items, the first a string
work/field_maps.json: 3,066 bytes; JSON object of 4 keys, the first key "dataset_1", values object
work/final_rebuild.log: 2,174 bytes; text, 89 lines
work/labels_2_1.log: 3,475 bytes; text, 76 lines
work/labels_3_1.log: 3,485 bytes; text, 76 lines
work/labels_3_2.log: 3,498 bytes; text, 76 lines
work/labels_4_1.log: 3,514 bytes; text, 76 lines
work/labels_4_2.log: 3,513 bytes; text, 76 lines
work/labels_4_3.log: 3,469 bytes; text, 76 lines
work/labels_train.csv: 163,141 bytes; CSV, 7,880 data rows; header: id1,id2,label
work/labels_val.csv: 54,450 bytes; CSV, 2,627 data rows; header: id1,id2,label
work/mapping_inventory.csv: 15,464 bytes; CSV, 100 data rows; header: source,column,target,transformation,reason
work/matcher.cbm: 2,157,072 bytes; not UTF-8 text, not shown
work/model_config.json: 3,470 bytes; JSON object of 10 keys, the first key "threshold", values list / number / object
work/normalized.json: 2,977,072 bytes; JSON list of 3,012 items, the first an object
work/pair_scores.npy: 2,756,888 bytes; binary (.npy), not opened
work/rejected_merges.json: 26,285 bytes; JSON list of 792 items, the first a list
work/reproducibility_rebuild.log: 2,174 bytes; the same bytes as work/final_rebuild.log (shown once)
work/review_accepted.csv: 27,189 bytes; CSV, 150 data rows; header: id1,id2,score,title1,title2,mpn1,mpn2,cap1,cap2
work/review_rejected.csv: 28,007 bytes; CSV, 150 data rows; header: id1,id2,score,title1,title2,mpn1,mpn2,cap1,cap2
work/source_profile.txt: 34,567 bytes; text, 108 lines
work/threshold_sweep.csv: 2,205 bytes; CSV, 35 data rows; header: threshold,precision,recall,f1
work/training_label_sources.json: 16,906 bytes; JSON list of 6 items, the first an object
work/unit_examples.txt: 599,653 bytes; text, 1,124 lines
work/validation_predictions.csv: 109,926 bytes; CSV, 2,627 data rows; header: id1,id2,label,score
work/value_inventory.txt: 23,972 bytes; text, 27 lines