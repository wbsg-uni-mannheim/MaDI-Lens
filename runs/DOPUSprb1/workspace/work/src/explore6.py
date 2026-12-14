import numpy as np, collections
from prep import prepare, STOP
from pairs import block, features, FEATS, hard
recs,E,strong,idf=prepare()
cands,S=block(recs,E,strong)
F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
def noev(f): return not (f['flag_conf'] or f['mv_conf'] or f['num_min'] or f['mod_mis'] or f['line_conf'] or f['color_conf'] or f['oc_mis'] or f['line_diff'])
for code in (2,-1,0):
    sel=[f for f in F if not hard(f) and f['code']==code]
    print(code,len(sel),'noev',sum(noev(f) for f in sel), 'uniq_min<2', sum(noev(f) and f['uniq_min']<2 for f in sel))
import random; random.seed(0)
sel=[(p,f) for p,f in zip(cands,F) if not hard(f) and f['code']==-1 and noev(f)]
for (i,j),f in random.sample(sel,20):
    print('%.2f um=%.1f'%(f['cos'],f['uniq_min']),recs[i].n['title'][:90],' || ',recs[j].n['title'][:90])
