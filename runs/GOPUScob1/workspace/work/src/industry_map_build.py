# One-time (network) build of source-industry -> GICS industry map via embeddings NN. Output cached in work/industry_map_auto.csv
import pandas as pd, numpy as np
from openai import OpenAI
cl=OpenAI()
def emb(txt):
    out=[]
    for i in range(0,len(txt),256):
        r=cl.embeddings.create(model='text-embedding-3-small',input=txt[i:i+256])
        out+= [x.embedding for x in r.data]
    a=np.array(out); return a/np.linalg.norm(a,axis=1,keepdims=True)
g=pd.read_csv('task/input/schemamatching/GICS_Industry_Taxonomy.csv')
anch=[]
for _,r in g.iterrows():
    anch.append((r['Industry Name'],r['Industry Name']))
    anch.append((r['Sub-Industry Name']+' ('+r['Industry Name']+')',r['Industry Name']))
anch=list(dict.fromkeys(anch))
A=emb([a for a,_ in anch])
vals=set(pd.read_csv('task/input/data/dbpedia.csv',dtype=str).sector.dropna())|set(pd.read_csv('task/input/data/forbes.csv',dtype=str).business_segment.dropna())
vals=sorted(vals)
V=emb(['Company industry: '+v for v in vals])
S=V@A.T
best=S.argmax(1)
pd.DataFrame({'value':vals,'industry':[anch[i][1] for i in best],'anchor':[anch[i][0] for i in best],'sim':S.max(1).round(3)}).to_csv('work/industry_map_auto.csv',index=False)
