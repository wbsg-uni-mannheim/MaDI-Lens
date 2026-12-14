import csv, collections, random, sys
from prep import prepare, STOP
from pairs import block
import run
recs,E,strong,idf=prepare()
S=E@E.T
sc=run.Scorer(recs,S,strong,idf)
key={r.id:r.idx for r in recs}
mem=collections.defaultdict(list)
for r in csv.DictReader(open('../../submission/membership.csv')): mem[r['cluster_id']].append(key[r['record_id']])
lab={i:c for c,ms in mem.items() for i in ms}
singles=[ms[0] for ms in mem.values() if len(ms)==1]
random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 0)
for i in random.sample(singles,20):
    r=recs[i]
    best=[]
    for c,ms in mem.items():
        if len(ms)<2 or any(recs[m].src==r.src for m in ms): continue
        sims=[S[i,m] for m in ms]
        if max(sims)<0.75: continue
        res=[sc.score(i,m) for m in ms]
        reasons=set(k for _,f in res for k in ('type_conf','cap','vram','chip','mem','code','color_conf','line_conf','mt_conf','series_conf','mod_conf','flag_conf','generic','half_generic','brand') if (f[k]==1 if k in ('cap','vram','chip') else (f[k]==-1 if k in ('code','brand') else f[k])))
        best.append((max(sims),[round(s,2) for s,_ in res],reasons,recs[ms[0]].n['title'][:60]))
    best.sort(reverse=True)
    print('###',r.src[-1],r.n['title'][:90])
    for b in best[:2]: print('    %.2f'%b[0],b[1],sorted(b[2]),b[3])
