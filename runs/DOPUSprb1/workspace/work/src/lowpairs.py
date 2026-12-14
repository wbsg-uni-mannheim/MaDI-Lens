import csv, collections, random
from prep import prepare
import run
recs,E,strong,idf=prepare()
S=E@E.T
sc=run.Scorer(recs,S,strong,idf)
key={r.id:r.idx for r in recs}
mem=collections.defaultdict(list)
for r in csv.DictReader(open('../../submission/membership.csv')): mem[r['cluster_id']].append(key[r['record_id']])
low=[]
for c,ms in mem.items():
    a=[m for m in ms if recs[m].src=='dataset_1']; b=[m for m in ms if recs[m].src=='dataset_2']
    if len(a)==1 and len(b)==1:
        s=sc.score(a[0],b[0])[0]
        low.append((s,a[0],b[0]))
low.sort()
print(sum(1 for s,_,_ in low if s<0.1), sum(1 for s,_,_ in low if s<0.2), len(low))
for s,i,j in low[:30]:
    print('%.3f'%s, recs[i].n['title'][:65],' || ',recs[j].n['title'][:65])
