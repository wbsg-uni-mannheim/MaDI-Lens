"""Blocking: union of (a) embedding kNN, (b) title TF-IDF kNN, (c) exact normalized title key, per source pair."""
import pandas as pd, numpy as np, faiss, re, unicodedata, os, sys
from sklearn.feature_extraction.text import TfidfVectorizer
SRC=['crossref','dblp','open_alex']; PAIRS=[('dblp','crossref'),('dblp','open_alex'),('crossref','open_alex')]
K_EMB=int(os.environ.get('K_EMB',10)); K_TF=int(os.environ.get('K_TF',10))
def nt(t):
    t=unicodedata.normalize('NFKD',str(t)).encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z0-9 ]',' ',t)
N={s:pd.read_csv(f'work/norm/{s}.csv',dtype=str).fillna('') for s in SRC}
E={}
for s in SRC:
    e=np.load(f'work/emb/{s}.npy').astype('float32'); faiss.normalize_L2(e); E[s]=e
def knn_emb(a,b,k):
    idx=faiss.IndexFlatIP(E[b].shape[1]); idx.add(E[b]); _,I=idx.search(E[a],k)
    return {(i,j) for i in range(len(I)) for j in I[i]}
def knn_tfidf(a,b,k):
    vec=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,3),min_df=2,sublinear_tf=True)
    vec.fit(pd.concat([N[a].title,N[b].title]).map(nt))
    A=vec.transform(N[a].title.map(nt)); B=vec.transform(N[b].title.map(nt)).T.tocsr()
    out=set()
    for st in range(0,A.shape[0],2000):
        S=(A[st:st+2000]@B).toarray()
        top=np.argpartition(-S,k,axis=1)[:,:k]
        for r in range(top.shape[0]):
            for j in top[r]:
                if S[r,j]>0: out.add((st+r,j))
    return out
def exact(a,b):
    ka=N[a].title.map(lambda t:re.sub(' ','',nt(t))); kb=N[b].title.map(lambda t:re.sub(' ','',nt(t)))
    d={}
    for j,k in enumerate(kb):
        if len(k)>=10: d.setdefault(k,[]).append(j)
    return {(i,j) for i,k in enumerate(ka) if len(k)>=10 and len(d.get(k,[]))<=5 for j in d.get(k,[])}
allp=[]
for a,b in PAIRS:
    s1=knn_emb(a,b,K_EMB)|{(i,j) for j,i in knn_emb(b,a,K_EMB)}
    s2=knn_tfidf(a,b,K_TF)|{(i,j) for j,i in knn_tfidf(b,a,K_TF)}
    s3=exact(a,b)
    u=s1|s2|s3
    print(a,b,'emb',len(s1),'tfidf',len(s2),'exact',len(s3),'union',len(u),'exact-not-emb',len(s3-s1),'exact-not-tf',len(s3-s2),flush=True)
    ia=N[a].record_id.values; ib=N[b].record_id.values
    allp.append(pd.DataFrame([(ia[i],ib[j]) for i,j in u],columns=['id1','id2']))
c=pd.concat(allp,ignore_index=True)
c.to_pickle('work/cache/candidates.pkl')
c.to_csv('submission/blocking/candidates.csv.tmp',index=False); os.replace('submission/blocking/candidates.csv.tmp','submission/blocking/candidates.csv')
print('total',len(c))
