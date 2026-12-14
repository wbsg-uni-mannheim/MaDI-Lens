import collections, random
from prep import prepare, STOP
from pairs import block, features, FEATS, hard
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
for code in (2,1,-1,0):
    sel=[f for f in F if not hard(f) and f['code']==code]
    print(code,len(sel),'mt_conf',sum(f['mt_conf'] for f in sel),'mt_shared>0',sum(f['mt_shared']>0 for f in sel))
random.seed(0)
sel=[(p,f) for p,f in zip(cands,F) if not hard(f) and f['code']==2 and f['mt_conf']]
for (i,j),f in sel[:15]:
    print(sorted(recs[i].mt),sorted(recs[j].mt),recs[i].n['title'][:70],' || ',recs[j].n['title'][:70])
