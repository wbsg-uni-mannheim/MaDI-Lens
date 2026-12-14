import pandas as pd, sys
sys.path.insert(0,'work'); import normalize as N
from rapidfuzz import process,fuzz
mem=pd.read_csv('submission/membership.csv')
sz=mem.groupby('cluster_id').source.agg(lambda x:'+'.join(sorted(set(x))))
s=pd.read_csv('submission/normalization/sales.csv',dtype=str).fillna(''); m=pd.read_csv('submission/normalization/metacritic.csv',dtype=str).fillna('')
single=set(mem[(mem.source=='sales')&(mem.cluster_id.map(sz)=='sales')].record_id)
x=s[s.record_id.isin(single)]
for r in x.sample(40,random_state=2).itertuples():
    mm=m[m.platform==r.platform]
    b=process.extractOne(N.key_title(r.name),mm.name.map(N.key_title).tolist(),scorer=fuzz.token_sort_ratio)
    q=mm.iloc[b[2]]
    print(r.name,'|',r.platform,r.releaseYear[:4],'||',q['name'],q.releaseYear[:4],round(b[1]), sz.get(mem.set_index('record_id').cluster_id.get(q.record_id)))
