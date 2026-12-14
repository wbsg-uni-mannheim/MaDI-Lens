import sys
from prep import prepare, STOP
from pairs import block, features
import run
recs,E,strong,idf=prepare()
S=E@E.T
sc=run.Scorer(recs,S,strong,idf)
def find(sub): return [r for r in recs if sub in (r.n['title'] or '')]
for a_s,b_s in [x.split('||') for x in sys.argv[1:]]:
    for a in find(a_s.strip()):
        for b in find(b_s.strip()):
            s,f=sc.score(a.idx,b.idx)
            print('%.3f'%s, {k:v for k,v in f.items() if v}, '\n  ',a.n['title'][:80],a.flags,a.mt,a.lines,'\n  ',b.n['title'][:80],b.flags,b.mt,b.lines)
