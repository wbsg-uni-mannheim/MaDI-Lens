import collections, sys
from prep import prepare, STOP
from pairs import block, features, FEATS, hard
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
feat=sys.argv[1]
for code in (2,1,-1,0):
    sel=[f for f in F if not hard(f) and f['code']==code]
    print(code,len(sel),feat,sum(bool(f[feat]) for f in sel))
sel=[(p,f) for p,f in zip(cands,F) if not hard(f) and f['code']==2 and f[feat]]
for (i,j),f in sel[:12]:
    print(recs[i].flags if feat=='flag_conf' else '', recs[i].n['title'][:80],' || ',recs[j].n['title'][:80], recs[j].flags if feat=='flag_conf' else '')
