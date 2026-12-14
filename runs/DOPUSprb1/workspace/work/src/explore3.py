import pickle, random, sys
from prep import prepare
recs,E,strong,idf=prepare()
cands,F=pickle.load(open('/tmp/pf.pkl','rb'))
want=int(sys.argv[1]); random.seed(int(sys.argv[2]) if len(sys.argv)>2 else 0)
sel=[(p,f) for p,f in zip(cands,F) if f['code']==want and not (f['cap']==1 or f['vram']==1 or f['chip']==1 or f['type_conf'] or f['brand']==-1)]
for (i,j),f in random.sample(sel,min(30,len(sel))):
    a,b=recs[i],recs[j]
    print('%.3f wj=%.2f fl=%d oc=%d ld=%d'%(f['cos'],f['wj'],f['flag_conf'],f['oc_mis'],f['line_diff']), sorted(a.codes&strong), sorted(b.codes&strong))
    print('    ',a.n['title'][:110]); print('    ',b.n['title'][:110])
