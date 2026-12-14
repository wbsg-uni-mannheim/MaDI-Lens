import pandas as pd
sc=pd.read_csv('submission/matching/scored_pairs.csv')
co=pd.read_csv('submission/correspondences.csv'); acc=set(zip(co.id1,co.id2))
recs={}
for s in ['dbpedia','metacritic','sales']:
    d=pd.read_csv(f'submission/normalization/{s}.csv',dtype=str).fillna('')
    for r in d.itertuples(): recs[r.record_id]=(r.name,r.platform,r.releaseYear[:4])
sc['acc']=[ (a,b) in acc for a,b in zip(sc.id1,sc.id2)]
sc['n1']=sc.id1.map(lambda x:recs[x][0]); sc['n2']=sc.id2.map(lambda x:recs[x][0]); sc['p']=sc.id1.map(lambda x:recs[x][1])
sc['y2']=sc.id2.map(lambda x:recs[x][2]); sc['y1']=sc.id1.map(lambda x:recs[x][2])
u=sc.drop_duplicates(['n1','n2','p','y2'])
pd.set_option('display.width',250); pd.set_option('display.max_colwidth',50)
x=u[(u.n1!=u.n2)]
print(x[x.decision==1].sample(40,random_state=3)[['n1','n2','p','y1','y2','score','acc']].to_string())
print(x[(x.decision==0)&(x.score>0.7)].sample(30,random_state=3)[['n1','n2','p','y1','y2','score']].to_string())
