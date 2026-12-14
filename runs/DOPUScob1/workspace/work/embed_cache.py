# One-off: cache embeddings (network). Not called by rebuild.sh.
import pandas as pd, numpy as np, json, openai
T='task/input/data/'
c=openai.OpenAI()
d=pd.read_csv(T+'dbpedia.csv',dtype=str);f=pd.read_csv(T+'forbes.csv',dtype=str);fc=pd.read_csv(T+'fullcontact.csv',dtype=str)
g=pd.read_csv('task/input/schemamatching/GICS_Industry_Taxonomy.csv',dtype=str)
texts=set(d.org_name)|set(f.company)|set(fc.Attribute_2)
texts|=set(d.sector.dropna())|set(f.business_segment.dropna())
ind=g.groupby('Industry Name')['Sub-Industry Name'].apply(lambda s:', '.join(s)).to_dict()
gtexts=[f'{k}: {v}' for k,v in ind.items()]
texts|=set(gtexts)|set(ind)
texts=sorted(texts)
E=[]
for i in range(0,len(texts),500):
    r=c.embeddings.create(model='text-embedding-3-large',input=texts[i:i+500]); E+= [x.embedding for x in r.data]
np.save('work/cache/emb.npy',np.array(E,dtype=np.float32))
json.dump(texts,open('work/cache/emb_texts.json','w'))
print(len(texts))
