"""Pairwise similarity features for all candidate pairs -> work/cache/features.pkl"""
import pandas as pd, numpy as np, json, re, unicodedata, faiss, html
from rapidfuzz.distance import Levenshtein
from rapidfuzz import fuzz
from rapidfuzz.process import cpdist
SRC=['crossref','dblp','open_alex']
SPECIAL=str.maketrans({'ł':'l','Ł':'L','ı':'i','ø':'o','Ø':'O','đ':'d','Đ':'D','ß':'ss','æ':'ae','œ':'oe','þ':'th','ð':'d'})
def nt(t):
    t=html.unescape(str(t))
    t=re.sub(r'<[^>]+>',' ',t)  # MathML / HTML markup
    t=re.sub(r'^\s*retracted( article)?\s*:\s*','',t,flags=re.I)
    t=unicodedata.normalize('NFKD',t.translate(SPECIAL))
    t=''.join(ch for ch in t if not unicodedata.combining(ch)).lower()
    t=re.sub(r'[^a-z0-9]',' ',t.encode('ascii','ignore').decode() if False else t)
    t=re.sub(r'[^a-z0-9 ]',' ',t.encode('ascii','ignore').decode())
    return re.sub(r'\s+',' ',t).strip()
def nametoks(a):
    if not a: return set()
    return {w for x in json.loads(a) for w in nt(x).split() if len(w)>1}
def lastnames(a):
    if not a: return []
    out=[]
    for x in json.loads(a):
        t=nt(x).split()
        if t: out.append(t[-1])
    return out
N={}; E={}; ROW={}
for s in SRC:
    n=pd.read_csv(f'work/norm/{s}.csv',dtype=str).fillna('')
    n['nt']=n.title.map(nt); n['ln']=n.authors.map(lastnames); n['nv']=n.journal.map(nt); n['tk']=n.authors.map(nametoks); n['as']=n.authors.map(lambda a:' '.join(nt(x).replace(' ','') for x in json.loads(a)) if a else '')
    N[s]=n.set_index('record_id')
    e=np.load(f'work/emb/{s}.npy').astype('float32'); faiss.normalize_L2(e); E[s]=e
    ROW[s]={r:i for i,r in enumerate(n.record_id)}
def src(i): return i.rsplit('-',1)[0]
def feats(c):
    sa=src(c.id1.iloc[0]); sb=src(c.id2.iloc[0])
    A=N[sa].loc[c.id1.values]; B=N[sb].loc[c.id2.values]
    f=pd.DataFrame(index=c.index)
    ta=A.nt.tolist(); tb=B.nt.tolist()
    f['t_ratio']=cpdist(ta,tb,scorer=fuzz.ratio,workers=-1)/100
    f['t_tset']=cpdist(ta,tb,scorer=fuzz.token_set_ratio,workers=-1)/100
    f['t_partial']=cpdist(ta,tb,scorer=fuzz.partial_ratio,workers=-1)/100
    f['t_lenratio']=[min(len(x),len(y))/max(len(x),len(y),1) for x,y in zip(ta,tb)]
    f['t_exact']=(np.array(ta)==np.array(tb)).astype(int)
    f['t_prefix']=[int(len(x)>0 and len(y)>0 and (x.startswith(y) or y.startswith(x))) for x,y in zip(ta,tb)]
    ca=A.title.map(lambda t:nt(t.split(':')[0])).tolist(); cb=B.title.map(lambda t:nt(t.split(':')[0])).tolist()
    f['t_colon']=[int(len(x)>=3 and len(y)>=3 and (p==y or q==x)) for x,y,p,q in zip(ta,tb,ca,cb)]
    f['t_colon2']=[int(len(p)>=3 and p==q) for p,q in zip(ca,cb)]
    la=A.ln.tolist(); lb=B.ln.tolist()
    ov=[];jac=[];first=[];nd=[];miss=[]
    for x,y in zip(la,lb):
        if not x or not y: ov.append(-1);jac.append(-1);first.append(-1);nd.append(-1);miss.append(1);continue
        X=set(x);Y=set(y); i=len(X&Y)
        ov.append(i/min(len(X),len(Y))); jac.append(i/len(X|Y)); first.append(int(x[0]==y[0])); nd.append(abs(len(x)-len(y))); miss.append(0)
    f['a_tok']=[len(x&y)/max(1,min(len(x),len(y))) if x and y else -1 for x,y in zip(A.tk,B.tk)]
    sa_=A['as'].tolist(); sb_=B['as'].tolist()
    f['a_str']=np.where([not x or not y for x,y in zip(sa_,sb_)],-1,cpdist(sa_,sb_,scorer=fuzz.token_set_ratio,workers=-1)/100)
    f['a_ov']=ov;f['a_jac']=jac;f['a_first']=first;f['a_ndiff']=nd;f['a_miss']=miss
    ya=pd.to_numeric(A.publication_year.values,errors='coerce'); yb=pd.to_numeric(B.publication_year.values,errors='coerce')
    f['y_diff']=np.abs(ya-yb)
    va=A.nv.tolist(); vb=B.nv.tolist()
    vs=cpdist(va,vb,scorer=fuzz.token_set_ratio,workers=-1)/100
    f['v_sim']=np.where((np.array([len(x) for x in va])==0)|(np.array([len(x) for x in vb])==0),-1,vs)
    def eq(col):
        x=A[col].values; y=B[col].values
        return np.where((x=='')|(y==''),-1,(x==y).astype(int))
    for col in ['volume','issue','first_page','last_page']: f['eq_'+col]=eq(col)
    f['type_eq']=(A.type.values==B.type.values).astype(int)
    f['type_a_inproc']=(A.type.values=='inproceedings').astype(int)
    f['type_b_inproc']=(B.type.values=='inproceedings').astype(int)
    ia=np.array([ROW[sa][r] for r in c.id1]); ib=np.array([ROW[sb][r] for r in c.id2])
    f['emb_cos']=(E[sa][ia]*E[sb][ib]).sum(1)
    f['pair']=f'{sa}|{sb}'
    return f
if __name__=='__main__':
    c=pd.read_pickle('work/cache/candidates.pkl')
    c['pair']=c.id1.map(src)+'|'+c.id2.map(src)
    out=[]
    for p,g in c.groupby('pair'):
        f=feats(g.reset_index(drop=True)); f.insert(0,'id1',g.id1.values); f.insert(1,'id2',g.id2.values); out.append(f); print(p,len(f),flush=True)
    F=pd.concat(out,ignore_index=True)
    # rank features: is this the best title/emb candidate for each side within the pair
    for col in ['emb_cos','t_ratio']:
        F['rk1_'+col]=F.groupby(['pair','id1'])[col].rank(ascending=False,method='min')
        F['rk2_'+col]=F.groupby(['pair','id2'])[col].rank(ascending=False,method='min')
    F.to_pickle('work/cache/features.pkl'); print(F.describe().T)
