import csv, collections, random, sys
from prep import prepare
import run
recs,E,strong,idf=prepare()
S=E@E.T
sc=run.Scorer(recs,S,strong,idf)
key={r.id:r.idx for r in recs}
mem=collections.defaultdict(list)
for r in csv.DictReader(open('../../submission/membership.csv')): mem[r['cluster_id']].append(key[r['record_id']])
rows=[]
for c,ms in mem.items():
    if len(ms)<2: continue
    # for each member, its mean score to the rest
    for m in ms:
        v=sum(sc.score(m,o)[0] for o in ms if o!=m)/(len(ms)-1)
        rows.append((v,m,c))
rows.sort()
print('members with mean<0.1:',sum(1 for v,_,_ in rows if v<0.1),'<0.25:',sum(1 for v,_,_ in rows if v<0.25), 'of',len(rows))
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 0)
lo=[x for x in rows if x[0]<0.15]
for v,m,c in random.sample(lo,15):
    print('%.2f'%v, recs[m].src[-1], recs[m].n['title'][:80])
    for o in mem[c]:
        if o!=m: print('        %.2f'%sc.score(m,o)[0], recs[o].src[-1], recs[o].n['title'][:80])
