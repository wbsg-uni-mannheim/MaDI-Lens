import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from normalize import *
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from rapidfuzz import fuzz
from itertools import combinations

def tokens(s):
 s=s.lower().replace('®','').replace('™','')
 s=re.sub(r'(\d)[,.](\d)',r'\1.\2',s)
 s=re.sub(r'(?<=\d)\s+(?=gb\b|tb\b|mb\b)', '',s)
 s=re.sub(r'\b(gtx|rtx|rx|gt)\s*(\d+)',r'\1\2',s)
 return re.findall(r'[a-z0-9]+(?:[.][0-9]+)?',s)
def code_tokens(s):
 return {x for x in tokens(s) if len(x)>=5 and re.search('[a-z]',x) and re.search('[0-9]',x) and not re.fullmatch(r'(?:\d+(?:gb|tb|mb|rpm|mhz|mm|bit|mbps)|[23456]d)',x)}
class Evidence:
 def __init__(self):
  self.rows=json.load(open(ROOT/'work/normalized.json'));self.ids={r['id']:i for i,r in enumerate(self.rows)};self.n=len(self.rows)
  self.sources=sorted({r['source'] for r in self.rows}); self.groups={s:np.array([i for i,r in enumerate(self.rows) if r['source']==s]) for s in self.sources}
  self.emb=np.concatenate([np.load(ROOT/f'work/emb/{s}.npy') for s in self.sources]);self.emb/=np.maximum(np.linalg.norm(self.emb,axis=1,keepdims=True),1e-9)
  self.embsim=self.emb@self.emb.T
  self.texts=[' '.join([r['brand'],r['title'],r['model'],r['model_number']]) for r in self.rows]
  self.word=TfidfVectorizer(tokenizer=tokens,token_pattern=None,lowercase=False,sublinear_tf=True).fit_transform(self.texts)
  self.char=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True).fit_transform([' '.join(tokens(t)) for t in self.texts])
  self.wordcos=(self.word@self.word.T).toarray().astype('float32');self.charcos=(self.char@self.char.T).toarray().astype('float32')
  self.tk=[];self.codes=[];self.k=[];self.num=[];self.title=[]
  counts=collections.Counter()
  for r in self.rows:
   ts={k:set(tokens(r[k])) for k in ['title','description','model','model_number','url','chipset_name']}
   self.tk.append(ts);counts.update(ts['title'])
   self.codes.append([code_tokens(r[k]) for k in ['model_number','title','url','description']])
   self.k.append({k:key(r[k]) for k in ATTRS})
   self.title.append(' '.join(tokens(r['title'])))
   self.num.append({k:set(re.findall(r'\d+',r[k])) for k in ['title','model','model_number','chipset_name']})
  self.idf={t:np.log((self.n+1)/(v+1)) for t,v in counts.items()};self.names=[]
  known={key(r['model_number']) for r in self.rows if len(key(r['model_number']))>=7 and re.search('[0-9]',r['model_number'])}
  self.identified=[]
  for k in self.k:
   blob=k['title']+' '+k['url']
   self.identified.append({code for code in known if code in blob})
 def candidates(self):
  pairs=set();stats={}
  for sa,sb in combinations(self.sources,2):
   aa,bb=self.groups[sa],self.groups[sb];start=len(pairs)
   for mat,top in [(self.wordcos,35),(self.charcos,35),(self.embsim,40)]:
    sim=mat[np.ix_(aa,bb)]
    for a,idx in zip(aa,np.argpartition(-sim,min(top,len(bb)-1),axis=1)[:,:top]):pairs.update((int(a),int(bb[j])) for j in idx)
    for b,idx in zip(bb,np.argpartition(-sim.T,min(top,len(aa)-1),axis=1)[:,:top]):pairs.update((int(aa[j]),int(b)) for j in idx)
   # Generous structured blocks complement all three nearest-neighbor methods.
   blocks=collections.defaultdict(list)
   for b in bb:
    r=self.rows[b];k=self.k[b]
    if k['model_number']:blocks[('mpn',k['model_number'])].append(b)
    if k['model']:blocks[('model',k['brand'],k['model'])].append(b)
    if r['brand']:
     spec=r['chipset_name'] if r['product_type']=='GPU' else r['storage_gb']
     if spec:blocks[('spec',k['brand'],r['product_type'],spec)].append(b)
   for a in aa:
    r=self.rows[a];k=self.k[a];spec=r['chipset_name'] if r['product_type']=='GPU' else r['storage_gb']
    keys=[('mpn',k['model_number']),('model',k['brand'],k['model']),('spec',k['brand'],r['product_type'],spec)]
    for bk in keys:
     if bk[-1]:pairs.update((int(a),int(b)) for b in blocks.get(bk,[]))
   stats[sa+'--'+sb]=len(pairs)-start
  ps=sorted(pairs)
  write_csv(ROOT/'submission/blocking/candidates.csv',['id1','id2'],[{'id1':self.rows[a]['id'],'id2':self.rows[b]['id']} for a,b in ps])
  count=collections.Counter(x for p in ps for x in p)
  full=sum(len(self.groups[a])*len(self.groups[b]) for a,b in combinations(self.sources,2))
  (ROOT/'work/blocking_diagnostics.json').write_text(json.dumps({'by_source_pair':stats,'full_pairs':full,'candidates':len(ps),'reduction_ratio':1-len(ps)/full,'zero_candidates':self.n-len(count),'candidates_per_record_quantiles':np.quantile(list(count.values()),[0,.25,.5,.75,.95,1]).tolist()},indent=2))
  return ps
 def features(self,a,b):
  r,s=self.rows[a],self.rows[b];ka,kb=self.k[a],self.k[b];ta,tb=self.tk[a],self.tk[b];f={}
  f['wordcos']=self.wordcos[a,b];f['charcos']=self.charcos[a,b];f['embcos']=self.embsim[a,b]
  ix,iy=self.identified[a],self.identified[b]
  f['identified_code_overlap']=int(bool(ix&iy)) if ix and iy else -1
  f['identified_code_jac']=len(ix&iy)/len(ix|iy) if ix or iy else -1
  f['identified_code_maxfuzz']=max((fuzz.ratio(u,v)/100 for u in ix for v in iy),default=-1)
  for field in ['brand','product_type','storage_gb','vram_gb','memory_type','interface_type','bus_type','form_factor','color','chipset_name']:
   x,y=ka[field],kb[field];f[field+'_eq']=int(x==y) if x and y else -1
   f[field+'_sim']=fuzz.ratio(x,y)/100 if x and y else -1
  for field in ['title','model','model_number','chipset_name','description','url']:
   x,y=ta[field],tb[field];inter=x&y;union=x|y
   f[field+'_jac']=len(inter)/len(union) if union else -1
   f[field+'_contain']=len(inter)/min(len(x),len(y)) if x and y else -1
   if field not in ['description','url']:
    x,y=ka[field],kb[field]
    f[field+'_ratio']=fuzz.ratio(x,y)/100 if x and y else -1
    f[field+'_partial']=fuzz.partial_ratio(x,y)/100 if x and y else -1
    f[field+'_eq']=int(x==y) if x and y else -1
    x,y=self.num[a][field],self.num[b][field]
    f[field+'_numeq']=int(x==y) if x and y else -1
    f[field+'_numjac']=len(x&y)/len(x|y) if x or y else -1
  for field in ['storage_gb','vram_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']:
   x,y=r[field],s[field]
   f[field+'_relative']=min(float(x),float(y))/max(float(x),float(y),.001) if x and y else -1
  for i,fa in enumerate(['mpn','title','url','desc']):
   for j,fb in enumerate(['mpn','title','url','desc']):
    if j<i:continue
    x,y=self.codes[a][i],self.codes[b][j];x2,y2=self.codes[b][i],self.codes[a][j]
    f['codes_'+fa+'_'+fb]=int(bool(x&y or x2&y2)) if (x and y) or (x2 and y2) else -1
    if i==j:
     f['code_'+fa+'_jaccard']=len(x&y)/len(x|y) if x or y else -1
     f['code_'+fa+'_maxfuzz']=max((fuzz.ratio(u,v)/100 for u in x for v in y),default=-1)
  for field in ['title','model']:
   x,y=ta[field],tb[field];common=sum(self.idf.get(t,1) for t in x&y)
   f[field+'_weighted_jac']=common/max(1,sum(self.idf.get(t,1) for t in x|y))
   f[field+'_weighted_contain']=common/max(1,min(sum(self.idf.get(t,1) for t in x),sum(self.idf.get(t,1) for t in y)))
   f[field+'_rare_shared']=max((self.idf.get(t,1) for t in x&y),default=0)
  for field in ['model','model_number']:
   x,y=ka[field],kb[field]
   f[field+'_in_other']=int(bool(x and x in kb['title']+kb['url'] or y and y in ka['title']+ka['url']))
  for field in ['title','description']:
   caps=[]
   for row in [r,s]:
    cap={round(float(v.replace(',','.'))*(1000 if u.lower()=='tb' else 1),3) for v,u in re.findall(r'(\d+(?:[.,]\d+)?)\s*(TB|GB)\b',row[field],re.I)}
    caps.append(cap)
   x,y=caps
   f[field+'_capacity_overlap']=int(bool(x&y)) if x and y else -1
   f[field+'_capacity_eq']=int(x==y) if x and y else -1
  # Variant markers provide explicit configuration evidence, without treating absent text as a contradiction.
  for tok in ['super','ti','xt','oc','pro','plus','evo','qvo','gaming','x','ultra','dual','mini','low','profile','lp','windforce','aorus','strix','rog','tuf','phoenix','ventus','armor','mech','nitro','pulse','touch','heatsink','rgb','v2','v3','sff','lff','sas','sata','nvme','portable','external','red','blue','black','white','silver','gold','purple']:
   x,y=tok in ta['title'],tok in tb['title'];f['marker_'+tok]=2 if x and y else -1 if x!=y else 0
  self.names=list(f)
  return list(f.values())
 def matrix(self,pairs):
  result=np.array([self.features(a,b) for a,b in pairs],dtype='float32')
  return result

def prepare():
 import pickle
 e=Evidence();pairs=e.candidates();print('Candidates',len(pairs),flush=True)
 X=e.matrix(pairs);np.savez_compressed(ROOT/'work/candidate_features.npz',X=X,pairs=np.array(pairs,dtype='int32'))
 (ROOT/'work/feature_names.json').write_text(json.dumps(e.names))
 with open(ROOT/'work/evidence.pkl','wb') as f:pickle.dump(e,f)
 print('Features',X.shape,flush=True)
if __name__=='__main__':prepare()
