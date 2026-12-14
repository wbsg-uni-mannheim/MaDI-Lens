The files of workspace/work/ and workspace/submission/ as the run left them (45 files; pylibs/, bin/ and __pycache__/ left out). 31 files follow in full, each line with its number; then one line of facts per other file (14).
<<<FILE work/rebuild.sh (10 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from the workspace scripts and cached artifacts
   3 # (work/cache: title embeddings + trained pair model). No network, no training.
   4 set -euo pipefail
   5 HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
   6 PY="${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}"
   7 mkdir -p "$HERE/../submission"
   8 cd "$HERE/src"
   9 "$PY" run.py
  10 cp "$HERE/report.md" "$HERE/../submission/report.md"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/src/band.py (10 lines)>>>
   1 import csv,json,random,sys
   2 WS='../..'
   3 t={}
   4 for s in ['dataset_1','dataset_2','dataset_3','dataset_4']:
   5   for r in json.load(open(f'{WS}/task/input/data/{s}.json')): t[str(r['id'])]=(s[-1],list(r.values())[2])
   6 lo,hi=float(sys.argv[1]),float(sys.argv[2]); random.seed(int(sys.argv[3]) if len(sys.argv)>3 else 0)
   7 rows=[r for r in csv.DictReader(open(f'{WS}/submission/matching/scored_pairs.csv')) if lo<=float(r['score'])<hi]
   8 print(len(rows))
   9 for r in random.sample(rows,min(30,len(rows))):
  10   print(r['score'],'|',t[r['id1']][1][:80],' || ',t[r['id2']][1][:80])
<<<END FILE work/src/band.py>>>
<<<FILE work/src/codes.py (59 lines)>>>
   1 import re
   2 GENERIC = re.compile(r'''^(
   3   \d+(\.\d+)?(tb|gb|mb|g|t|go|to|k|rpm|krpm|mm|cm|mhz|ghz|w|bit|bits|mbps|gbps|mb/s|gb/s|mbs|gbs|mo|x|p|hz|pcs|in|inch|nm|gen\d?|e|l|layer|layers|iops|tbw|hr|hrs|yr|yrs|year|years|v)?
   4  |(pcie?|pci-?e?|gen|usb|sata|sas|ddr|gddr|lpddr|nvme|m\.?2|hdmi|dp|dvi|x|hbm|v|mlc|tlc|qlc|rev|type|win|windows|ps|ps\d|xbox|ver|series|ultra|ie)\d.*
   5  |\d+x\d*|x\d+|\d+(\.\d+)?x\d*|\d+k\d*|\d+[a-z]{0,2}/\d+[a-z]{0,2}.*
   6  |(gtx|rtx|gt|rx|wx|gv|p|vega|hd|r)\d{2,4}(ti|xt|s|super)?|\d{3,4}(ti|xt|s)
   7  |\d{3,4}(mb|gb)/s.*|\d+bit|\d+-bit|\d+(gb|tb)\w*|4k\d*.*|8k|3d|2d|\d+g\w?
   8 )$''', re.X | re.I)
   9 
  10 BAD = re.compile(r'inch|sata|hdmi|year|mbps|mb/s|gb/s|gbps|^\d+x|dvi|displayport|^\d+(gb|tb|mb)|^r\d+w\d+|inno3d|^\d+-?(pin|bit|fan)', re.I)
  11 
  12 def norm_code(t):
  13     return re.sub(r'[^A-Z0-9]', '', t.upper())
  14 
  15 def codes_from(text):
  16     if not text:
  17         return set()
  18     t = text.replace('\\', ' ')
  19     t = re.sub(r'(\w) -(?=\w)', r'\1-', t)  # "Dual -RTX2070S" -> "Dual-RTX2070S"
  20     out = set()
  21     for tok in re.split(r'[\s,;|()\[\]{}"“”]+', t):
  22         tok = tok.strip('.:-_/#*!?+')
  23         if len(tok) < 5:
  24             continue
  25         if not (re.search(r'\d', tok) and re.search(r'[A-Za-z]', tok)):
  26             continue
  27         if GENERIC.match(tok) or BAD.search(tok):
  28             continue
  29         n = norm_code(tok)
  30         if len(n) < 5:
  31             continue
  32         out.add(n)
  33         # also add the part before region suffixes
  34         m = re.match(r'^(.+?)(/EU|/AM|/WW|-EU|-WW|-AM|-WESN|-WESE|-WEMEA|/EMEA)$', tok, re.I)
  35         if m and len(norm_code(m.group(1))) >= 6:
  36             out.add(norm_code(m.group(1)))
  37     return out
  38 
  39 def record_codes(n):
  40     c = codes_from(n.get('title')) | codes_from(n.get('model_number'))
  41     return c
  42 
  43 
  44 def strip_codes(text, codeset):
  45     """Remove part-number tokens (members of codeset) from a title."""
  46     if not text:
  47         return ''
  48     t = text.replace('\\', ' ')
  49     t = re.sub(r'(\w) -(?=\w)', r'\1-', t)
  50     out = []
  51     for tok in re.split(r'([\s,;|()\[\]{}"“”]+)', t):
  52         core = tok.strip('.:-_/#*!?+')
  53         n = norm_code(core)
  54         m = re.match(r'^(.+?)(/EU|/AM|/WW|-EU|-WW|-AM|-WESN|-WESE|-WEMEA|/EMEA)$', core, re.I)
  55         if n in codeset or (m and norm_code(m.group(1)) in codeset):
  56             out.append(' ')
  57         else:
  58             out.append(tok)
  59     return ''.join(out)
<<<END FILE work/src/codes.py>>>
<<<FILE work/src/dbg.py (13 lines)>>>
   1 import sys
   2 from prep import prepare, STOP
   3 from pairs import block, features
   4 import run
   5 recs,E,strong,idf=prepare()
   6 S=E@E.T
   7 sc=run.Scorer(recs,S,strong,idf)
   8 def find(sub): return [r for r in recs if sub in (r.n['title'] or '')]
   9 for a_s,b_s in [x.split('||') for x in sys.argv[1:]]:
  10     for a in find(a_s.strip()):
  11         for b in find(b_s.strip()):
  12             s,f=sc.score(a.idx,b.idx)
  13             print('%.3f'%s, {k:v for k,v in f.items() if v}, '\n  ',a.n['title'][:80],a.flags,a.mt,a.lines,'\n  ',b.n['title'][:80],b.flags,b.mt,b.lines)
<<<END FILE work/src/dbg.py>>>
<<<FILE work/src/embed.py (21 lines)>>>
   1 """Fetch title embeddings once and cache them (rebuild.sh uses the cache only)."""
   2 import json, os, numpy as np
   3 from openai import OpenAI
   4 from load import SOURCES, load
   5 from normalize import clean
   6 CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cache')
   7 def text_of(r):
   8     return ' '.join(x for x in [clean(r['brand']), clean(r['title'])] if x)[:2000]
   9 if __name__ == '__main__':
  10     c = OpenAI()
  11     keys, texts = [], []
  12     for s in SOURCES:
  13         for r in load(s):
  14             keys.append(f"{s}|{r['id']}"); texts.append(text_of(r))
  15     for model in ['text-embedding-3-large']:
  16         vecs = []
  17         for i in range(0, len(texts), 256):
  18             resp = c.embeddings.create(model=model, input=texts[i:i+256])
  19             vecs += [d.embedding for d in resp.data]
  20         np.save(os.path.join(CACHE, f'emb_{model}.npy'), np.array(vecs, dtype=np.float32))
  21     json.dump(keys, open(os.path.join(CACHE, 'emb_keys.json'), 'w'))
<<<END FILE work/src/embed.py>>>
<<<FILE work/src/explore.py (16 lines)>>>
   1 import json, numpy as np, random
   2 from load import SOURCES, load
   3 from normalize import normalize
   4 keys=json.load(open('../cache/emb_keys.json')); E=np.load('../cache/emb_text-embedding-3-large.npy')
   5 E/=np.linalg.norm(E,axis=1,keepdims=True)
   6 recs={}
   7 for s in SOURCES:
   8     for r in load(s): recs[f"{s}|{r['id']}"]=normalize(r)
   9 S=E@E.T; np.fill_diagonal(S,-1)
  10 random.seed(0)
  11 for i in random.sample(range(len(keys)),25):
  12     a=recs[keys[i]]
  13     print('###',keys[i],a['product_type'],a['storage_gb'] or a['vram_gb'],a['model_number'],'|',a['title'][:100])
  14     for j in np.argsort(-S[i])[:5]:
  15         b=recs[keys[j]]
  16         print('   %.3f'%S[i,j],keys[j][:9],b['product_type'],b['storage_gb'] or b['vram_gb'],b['model_number'],'|',b['title'][:100])
<<<END FILE work/src/explore.py>>>
<<<FILE work/src/explore2.py (14 lines)>>>
   1 import pickle, collections
   2 from prep import prepare, STOP
   3 from pairs import block, features
   4 recs,E,strong,idf=prepare()
   5 cands,S=block(recs,E,strong)
   6 print('cands',len(cands))
   7 F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
   8 pickle.dump((cands,F),open('/tmp/pf.pkl','wb'))
   9 c=collections.Counter((f['code'], f['cap']==1 or f['vram']==1 or f['chip']==1) for f in F)
  10 print(c)
  11 import numpy as np
  12 for code in (2,1,0,-1):
  13     cs=[f['cos'] for f in F if f['code']==code and not (f['cap']==1 or f['vram']==1 or f['chip']==1 or f['type_conf'] or f['brand']==-1)]
  14     print(code, len(cs), np.percentile(cs,[5,25,50,75,95]).round(3))
<<<END FILE work/src/explore2.py>>>
<<<FILE work/src/explore3.py (10 lines)>>>
   1 import pickle, random, sys
   2 from prep import prepare
   3 recs,E,strong,idf=prepare()
   4 cands,F=pickle.load(open('/tmp/pf.pkl','rb'))
   5 want=int(sys.argv[1]); random.seed(int(sys.argv[2]) if len(sys.argv)>2 else 0)
   6 sel=[(p,f) for p,f in zip(cands,F) if f['code']==want and not (f['cap']==1 or f['vram']==1 or f['chip']==1 or f['type_conf'] or f['brand']==-1)]
   7 for (i,j),f in random.sample(sel,min(30,len(sel))):
   8     a,b=recs[i],recs[j]
   9     print('%.3f wj=%.2f fl=%d oc=%d ld=%d'%(f['cos'],f['wj'],f['flag_conf'],f['oc_mis'],f['line_diff']), sorted(a.codes&strong), sorted(b.codes&strong))
  10     print('    ',a.n['title'][:110]); print('    ',b.n['title'][:110])
<<<END FILE work/src/explore3.py>>>
<<<FILE work/src/explore4.py (18 lines)>>>
   1 import pickle, numpy as np, xgboost as xgb
   2 from prep import prepare, STOP
   3 from pairs import block, features
   4 recs,E,strong,idf=prepare()
   5 cands,S=block(recs,E,strong)
   6 F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
   7 pickle.dump((cands,F),open('/tmp/pf.pkl','wb'))
   8 FEATS=['cos','brand','flag_conf','oc_mis','line_diff','line_shared','wj','wdiff','same_src','uniq_min','uniq_max','num_min','model_eq']
   9 def hard(f): return f['type_conf'] or f['brand']==-1 or f['cap']==1 or f['vram']==1 or f['chip']==1
  10 idx=[k for k,f in enumerate(F) if not hard(f) and f['code'] in (2,-1)]
  11 X=np.array([[F[k][c] for c in FEATS] for k in idx]); y=np.array([F[k]['code']==2 for k in idx]).astype(int)
  12 from sklearn.model_selection import cross_val_predict
  13 from sklearn.metrics import roc_auc_score
  14 m=xgb.XGBClassifier(n_estimators=200,max_depth=3,learning_rate=0.05,subsample=0.8)
  15 p=cross_val_predict(m,X,y,cv=5,method='predict_proba')[:,1]
  16 print('AUC',roc_auc_score(y,p), 'n',len(y), y.mean())
  17 for c in FEATS:
  18     k=FEATS.index(c); print(c, roc_auc_score(y,X[:,k]).round(3))
<<<END FILE work/src/explore4.py>>>
<<<FILE work/src/explore5.py (17 lines)>>>
   1 import pickle, numpy as np, xgboost as xgb, random, sys
   2 from prep import prepare
   3 recs,E,strong,idf=prepare()
   4 cands,F=pickle.load(open('/tmp/pf.pkl','rb'))
   5 FEATS=['cos','brand','flag_conf','oc_mis','line_diff','line_shared','wj','wdiff','same_src','uniq_min','uniq_max','num_min','model_eq']
   6 def hard(f): return f['type_conf'] or f['brand']==-1 or f['cap']==1 or f['vram']==1 or f['chip']==1
   7 idx=[k for k,f in enumerate(F) if not hard(f) and f['code'] in (2,-1)]
   8 X=np.array([[F[k][c] for c in FEATS] for k in idx]); y=np.array([F[k]['code']==2 for k in idx]).astype(int)
   9 m=xgb.XGBClassifier(n_estimators=200,max_depth=3,learning_rate=0.05,subsample=0.8).fit(X,y)
  10 U=[k for k,f in enumerate(F) if not hard(f) and f['code']==0]
  11 P=m.predict_proba(np.array([[F[k][c] for c in FEATS] for k in U]))[:,1]
  12 print(len(U), np.histogram(P,bins=10,range=(0,1))[0])
  13 lo,hi=float(sys.argv[1]),float(sys.argv[2]); random.seed(0)
  14 sel=[(U[t],P[t]) for t in range(len(U)) if lo<=P[t]<hi]
  15 for k,p in random.sample(sel,min(25,len(sel))):
  16     i,j=cands[k]; a,b=recs[i],recs[j]
  17     print('%.2f cos=%.3f'%(p,F[k]['cos'])); print('    ',a.n['title'][:110]); print('    ',b.n['title'][:110])
<<<END FILE work/src/explore5.py>>>
<<<FILE work/src/explore6.py (14 lines)>>>
   1 import numpy as np, collections
   2 from prep import prepare, STOP
   3 from pairs import block, features, FEATS, hard
   4 recs,E,strong,idf=prepare()
   5 cands,S=block(recs,E,strong)
   6 F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
   7 def noev(f): return not (f['flag_conf'] or f['mv_conf'] or f['num_min'] or f['mod_mis'] or f['line_conf'] or f['color_conf'] or f['oc_mis'] or f['line_diff'])
   8 for code in (2,-1,0):
   9     sel=[f for f in F if not hard(f) and f['code']==code]
  10     print(code,len(sel),'noev',sum(noev(f) for f in sel), 'uniq_min<2', sum(noev(f) and f['uniq_min']<2 for f in sel))
  11 import random; random.seed(0)
  12 sel=[(p,f) for p,f in zip(cands,F) if not hard(f) and f['code']==-1 and noev(f)]
  13 for (i,j),f in random.sample(sel,20):
  14     print('%.2f um=%.1f'%(f['cos'],f['uniq_min']),recs[i].n['title'][:90],' || ',recs[j].n['title'][:90])
<<<END FILE work/src/explore6.py>>>
<<<FILE work/src/explore7.py (13 lines)>>>
   1 import collections, random
   2 from prep import prepare, STOP
   3 from pairs import block, features, FEATS, hard
   4 recs,E,strong,idf=prepare()
   5 cands,S=block(recs,E,strong)
   6 F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
   7 for code in (2,1,-1,0):
   8     sel=[f for f in F if not hard(f) and f['code']==code]
   9     print(code,len(sel),'mt_conf',sum(f['mt_conf'] for f in sel),'mt_shared>0',sum(f['mt_shared']>0 for f in sel))
  10 random.seed(0)
  11 sel=[(p,f) for p,f in zip(cands,F) if not hard(f) and f['code']==2 and f['mt_conf']]
  12 for (i,j),f in sel[:15]:
  13     print(sorted(recs[i].mt),sorted(recs[j].mt),recs[i].n['title'][:70],' || ',recs[j].n['title'][:70])
<<<END FILE work/src/explore7.py>>>
<<<FILE work/src/explore8.py (13 lines)>>>
   1 import collections, sys
   2 from prep import prepare, STOP
   3 from pairs import block, features, FEATS, hard
   4 recs,E,strong,idf=prepare()
   5 cands,S=block(recs,E,strong)
   6 F=[features(recs[i],recs[j],S,strong,idf,STOP) for i,j in cands]
   7 feat=sys.argv[1]
   8 for code in (2,1,-1,0):
   9     sel=[f for f in F if not hard(f) and f['code']==code]
  10     print(code,len(sel),feat,sum(bool(f[feat]) for f in sel))
  11 sel=[(p,f) for p,f in zip(cands,F) if not hard(f) and f['code']==2 and f[feat]]
  12 for (i,j),f in sel[:12]:
  13     print(recs[i].flags if feat=='flag_conf' else '', recs[i].n['title'][:80],' || ',recs[j].n['title'][:80], recs[j].flags if feat=='flag_conf' else '')
<<<END FILE work/src/explore8.py>>>
<<<FILE work/src/gen.py (18 lines)>>>
   1 import numpy as np
   2 from prep import prepare, STOP
   3 from pairs import block, features, FEATS
   4 import xgboost as xgb, os
   5 recs,E,strong,idf=prepare()
   6 cands,S=block(recs,E,strong)
   7 m=xgb.XGBClassifier(); m.load_model('../cache/pair_model.json')
   8 out=[]
   9 for i,j in cands:
  10     a,b=recs[i],recs[j]
  11     if a.src==b.src: continue
  12     f=features(a,b,S,strong,idf,STOP)
  13     if f['generic'] and not f['type_conf']:
  14         p=m.predict_proba(np.array([[f[c] for c in FEATS]]))[0,1]
  15         out.append((p,f['cos'],a.n['title'][:70],b.n['title'][:70]))
  16 out.sort(reverse=True)
  17 print(len(out))
  18 for o in out[:40]: print('%.2f %.2f %s || %s'%o)
<<<END FILE work/src/gen.py>>>
<<<FILE work/src/holes.py (26 lines)>>>
   1 import csv, collections, random, sys
   2 from prep import prepare, STOP
   3 from pairs import block
   4 import run
   5 recs,E,strong,idf=prepare()
   6 S=E@E.T
   7 sc=run.Scorer(recs,S,strong,idf)
   8 key={r.id:r.idx for r in recs}
   9 mem=collections.defaultdict(list)
  10 for r in csv.DictReader(open('../../submission/membership.csv')): mem[r['cluster_id']].append(key[r['record_id']])
  11 lab={i:c for c,ms in mem.items() for i in ms}
  12 singles=[ms[0] for ms in mem.values() if len(ms)==1]
  13 random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 0)
  14 for i in random.sample(singles,20):
  15     r=recs[i]
  16     best=[]
  17     for c,ms in mem.items():
  18         if len(ms)<2 or any(recs[m].src==r.src for m in ms): continue
  19         sims=[S[i,m] for m in ms]
  20         if max(sims)<0.75: continue
  21         res=[sc.score(i,m) for m in ms]
  22         reasons=set(k for _,f in res for k in ('type_conf','cap','vram','chip','mem','code','color_conf','line_conf','mt_conf','series_conf','mod_conf','flag_conf','generic','half_generic','brand') if (f[k]==1 if k in ('cap','vram','chip') else (f[k]==-1 if k in ('code','brand') else f[k])))
  23         best.append((max(sims),[round(s,2) for s,_ in res],reasons,recs[ms[0]].n['title'][:60]))
  24     best.sort(reverse=True)
  25     print('###',r.src[-1],r.n['title'][:90])
  26     for b in best[:2]: print('    %.2f'%b[0],b[1],sorted(b[2]),b[3])
<<<END FILE work/src/holes.py>>>
<<<FILE work/src/hyp.py (29 lines)>>>
   1 import numpy as np, collections
   2 from scipy.optimize import linear_sum_assignment
   3 from prep import prepare, STOP
   4 from pairs import block, features, hard
   5 import run
   6 recs,E,strong,idf=prepare()
   7 cands,S=block(recs,E,strong)
   8 sc=run.Scorer(recs,S,strong,idf)
   9 res=sc.score_many(cands)
  10 score={p:s for p,(s,_) in zip(cands,res)}
  11 idx={s:[r.idx for r in recs if r.src==s] for s in ['dataset_1','dataset_2','dataset_3','dataset_4']}
  12 A,B=idx['dataset_1'],idx['dataset_2']
  13 M=np.zeros((len(A),len(B)))
  14 pos={i:k for k,i in enumerate(A)}; posb={j:k for k,j in enumerate(B)}
  15 for (i,j),s in score.items():
  16     if i in pos and j in posb: M[pos[i],posb[j]]=s
  17     elif j in pos and i in posb: M[pos[j],posb[i]]=s
  18 r,c=linear_sum_assignment(-M)
  19 v=M[r,c]
  20 print('assigned',len(v),'hist',np.histogram(v,bins=[0,0.001,0.1,0.2,0.3,0.42,0.6,0.8,1.01])[0])
  21 # for zero-score assignments, what's the best available ds2 for that ds1?
  22 z=[(A[a],B[b]) for a,b,s in zip(r,c,v) if s<0.1]
  23 import random; random.seed(0)
  24 for i,j in random.sample(z,15):
  25     print(recs[i].n['title'][:70],' || ',recs[j].n['title'][:70])
  26 print('=====')
  27 z=[(A[a],B[b],s) for a,b,s in zip(r,c,v) if 0.001<=s<0.42]
  28 for i,j,s in random.sample(z,30):
  29     print('%.2f'%s, recs[i].n['title'][:70],' || ',recs[j].n['title'][:70])
<<<END FILE work/src/hyp.py>>>
<<<FILE work/src/inspect_clusters.py (14 lines)>>>
   1 import csv,collections,json,random,sys,os
   2 WS='../..'
   3 t={}
   4 for s in ['dataset_1','dataset_2','dataset_3','dataset_4']:
   5   for r in json.load(open(f'{WS}/task/input/data/{s}.json')): t[str(r['id'])]=(s[-1],list(r.values())[2])
   6 m=collections.defaultdict(list)
   7 for r in csv.DictReader(open(f'{WS}/submission/membership.csv')): m[r['cluster_id']].append(r['record_id'])
   8 cl=list(m.values())
   9 lo,hi,n=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3])
  10 random.seed(int(sys.argv[4]) if len(sys.argv)>4 else 0)
  11 sel=[c for c in cl if lo<=len(c)<=hi]
  12 for c in random.sample(sel,min(n,len(sel))):
  13   print('-----',len(c))
  14   for i in c: print('  ',t[i][0],t[i][1][:120])
<<<END FILE work/src/inspect_clusters.py>>>
<<<FILE work/src/inspect_single.py (16 lines)>>>
   1 import csv,collections,json,random,sys
   2 WS='../..'
   3 t={}
   4 for s in ['dataset_1','dataset_2','dataset_3','dataset_4']:
   5   for r in json.load(open(f'{WS}/task/input/data/{s}.json')): t[str(r['id'])]=(s[-1],list(r.values())[2])
   6 mem={r['record_id']:r['cluster_id'] for r in csv.DictReader(open(f'{WS}/submission/membership.csv'))}
   7 size=collections.Counter(mem.values())
   8 nb=collections.defaultdict(list)
   9 for r in csv.DictReader(open(f'{WS}/submission/matching/scored_pairs.csv')):
  10   s=float(r['score']); nb[r['id1']].append((s,r['id2'])); nb[r['id2']].append((s,r['id1']))
  11 want=int(sys.argv[1]); random.seed(int(sys.argv[3]) if len(sys.argv)>3 else 0)
  12 sel=[i for i in mem if size[mem[i]]==want]
  13 for i in random.sample(sel,int(sys.argv[2])):
  14   print('###',t[i][0],t[i][1][:110])
  15   for s,j in sorted(nb[i],reverse=True)[:3]:
  16     print('   %.2f'%s, t[j][0], 'sz%d'%size[mem[j]], t[j][1][:100])
<<<END FILE work/src/inspect_single.py>>>
<<<FILE work/src/load.py (15 lines)>>>
   1 import json, os
   2 BASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'task', 'input')
   3 TARGET = ["id","brand","title","description","price","priceCurrency","url","model","model_number","product_type",
   4  "chipset_name","vram_gb","storage_gb","read_speed_mb_s","write_speed_mb_s","bus_type","interface_type",
   5  "width_mm","length_mm","height_mm","weight_g","storage_connection_type","memory_type","color","form_factor"]
   6 SOURCES = ["dataset_1","dataset_2","dataset_3","dataset_4"]
   7 def load_raw(src):
   8     return json.load(open(os.path.join(BASE,'data',src+'.json')))
   9 def columns(src):
  10     return list(load_raw(src)[0].keys())
  11 def mapping(src):
  12     return dict(zip(columns(src), TARGET))
  13 def load(src):
  14     m = mapping(src)
  15     return [{m[k]: v for k, v in r.items()} for r in load_raw(src)]
<<<END FILE work/src/load.py>>>
<<<FILE work/src/lowpairs.py (19 lines)>>>
   1 import csv, collections, random
   2 from prep import prepare
   3 import run
   4 recs,E,strong,idf=prepare()
   5 S=E@E.T
   6 sc=run.Scorer(recs,S,strong,idf)
   7 key={r.id:r.idx for r in recs}
   8 mem=collections.defaultdict(list)
   9 for r in csv.DictReader(open('../../submission/membership.csv')): mem[r['cluster_id']].append(key[r['record_id']])
  10 low=[]
  11 for c,ms in mem.items():
  12     a=[m for m in ms if recs[m].src=='dataset_1']; b=[m for m in ms if recs[m].src=='dataset_2']
  13     if len(a)==1 and len(b)==1:
  14         s=sc.score(a[0],b[0])[0]
  15         low.append((s,a[0],b[0]))
  16 low.sort()
  17 print(sum(1 for s,_,_ in low if s<0.1), sum(1 for s,_,_ in low if s<0.2), len(low))
  18 for s,i,j in low[:30]:
  19     print('%.3f'%s, recs[i].n['title'][:65],' || ',recs[j].n['title'][:65])
<<<END FILE work/src/lowpairs.py>>>
<<<FILE work/src/modeltok.py (35 lines)>>>
   1 import re
   2 from codes import norm_code
   3 
   4 JUNK = re.compile(r'''^(
   5   \d{1,2}|\d{5,}|19\d\d|20[0-2]\d|7200|5400|5900|10000|15000|2280|2242|2260|22110|1080|1440|2160|4320|7680
   6  |inno3d|\d+(gbps|gbs|mbs|mm|mhz|ghz|bit|bits|w|k|rpm|krpm|mb|gb|tb|g|t|go|to|mo|x|hz|e|n|kn|in|inch|pcs|dp|hdmi|fan|fans|yr|yrs|y|m|gen|tbw|layer|l|nm|v|s|pin|d|th|nd|st|rd|ms|ma|a|kg|cm|lanes?)
   7  |(x|gen|pcie|pci|usb|sata|sas|m|v|ddr|gddr|lpddr|ps|hdmi|dp|r|w|g|nvme|type|ver|rev|win|pc|e|hd|fhd|uhd|ie|dx|directx|opengl|vr|cl|ip|sv|ti|d|gv|x\d)\d{1,2}[a-z]?
   8  |3d\d?|\d+x\d+|\d+x|4k\d*|8k|\d+[a-z]?/\d+.*
   9 )$''', re.X | re.I)
  10 CHIP = re.compile(r'^(gtx|rtx|gt|rx|wx|gv|r|p|rx\d)?\d{3,4}(ti|xt|s|super)?$', re.I)
  11 
  12 
  13 def model_tokens(title, ptype, caps):
  14     """Short alphanumeric model designators in a title (P5, S4510, 860, X300, SN550, DT50, ...)."""
  15     t = (title or '').replace('\\', ' ')
  16     t = re.sub(r'(?i)\b(evo|qvo|pro)\+', r'\1 plus', t)
  17     t = re.sub(r'(?i)\d[\d,.]*\s*(/\s*[\d,.]+\s*)?(mb|gb)\s*/?\s*s\b|\d[\d,.]*\s*(mbps|mo/s)|sata\s*/?\s*600|\d+\s*mb\b|\d+\s*\*\s*\w+', ' ', t)
  18     out = set()
  19     for tok in re.split(r'[\s,;|()\[\]{}"“”/*]+', t):
  20         tok = tok.strip('.:-_#*!?+™®')
  21         if not tok or not re.search(r'\d', tok) or len(tok) > 8 or '.' in tok or ',' in tok:
  22             continue
  23         for part in tok.split('-'):
  24             low = part.lower().strip("'")
  25             if not low or not re.search(r'\d', low) or JUNK.match(low):
  26                 continue
  27             if re.match(r'^\d+(gb|tb|mb|go|to)', low):
  28                 continue
  29             if low in caps or re.sub(r'(gb|tb|g|t)$', '', low) in caps:
  30                 continue
  31             if ptype == 'GPU' and CHIP.match(low):
  32                 continue
  33             m = re.match(r'^(\d{3,4})(pro|plus|evo|qvo)$', low)
  34             out.add(norm_code(m.group(1) if m else low))
  35     return out
<<<END FILE work/src/modeltok.py>>>
<<<FILE work/src/normalize.py (533 lines)>>>
   1 """Stage 2: value normalization of every source record into the target schema format."""
   2 import re, math
   3 from load import TARGET
   4 
   5 BRAND_ALIASES = [
   6     (r'^(wd|wd_black|western digital( corporation)?|wd western digital)$', 'Western Digital'),
   7     (r'^(kingston( technology| digital)?|hyperx)$', 'Kingston'),
   8     (r'^(a-?data|adata xpg|xpg)$', 'ADATA'),
   9     (r'^(hpe|hewlett packard enterprise|hp enterprise)$', 'HPE'),
  10     (r'^(hp|hewlett-packard|hewlett packard( hp)?)$', 'HP'),
  11     (r'^(seagate|seagate lacie|hikvision seagate|maxtor/seagate|barracuda|firecuda|ironwolf|exos|sg)$', 'Seagate'),
  12     (r'^(lacie|la cie)$', 'LaCie'),
  13     (r'^(samsung)$', 'Samsung'),
  14     (r'^(gigabyte|aorus)$', 'Gigabyte'),
  15     (r'^(asus|rog strix|华硕)$', 'ASUS'),
  16     (r'^(zotac( gaming)?)$', 'ZOTAC'),
  17     (r'^(sandisk)$', 'SanDisk'),
  18     (r'^(sapphire( technology)?)$', 'Sapphire'),
  19     (r'^(intel®?)$', 'Intel'),
  20     (r'^(patriot( memory)?)$', 'Patriot'),
  21     (r'^(team( ?group)?|teamgroup)$', 'Team Group'),
  22     (r'^(nvidia)$', 'NVIDIA'),
  23     (r'^(powercolor)$', 'PowerColor'),
  24     (r'^(corsair)$', 'Corsair'),
  25     (r'^(crucial)$', 'Crucial'),
  26     (r'^(palit)$', 'Palit'),
  27     (r'^(msi)$', 'MSI'),
  28     (r'^(pny)$', 'PNY'),
  29     (r'^(toshiba)$', 'Toshiba'),
  30     (r'^(fujitsu)$', 'Fujitsu'),
  31     (r'^(asrock)$', 'ASRock'),
  32     (r'^(dell( equallogic)?)$', 'Dell'),
  33     (r'^(radeon|amd)$', 'AMD'),
  34     (r'^(midline|memoria|cle|m&m|naruto)$', None),
  35 ]
  36 # brands detectable in titles (lowercase pattern -> canonical)
  37 TITLE_BRANDS = [
  38     ('western digital', 'Western Digital'), ('wd', 'Western Digital'), ('seagate', 'Seagate'), ('samsung', 'Samsung'),
  39     ('gigabyte', 'Gigabyte'), ('aorus', 'Gigabyte'), ('asus', 'ASUS'), ('kingston', 'Kingston'), ('hpe', 'HPE'),
  40     ('hp', 'HP'), ('msi', 'MSI'), ('toshiba', 'Toshiba'), ('intel', 'Intel'), ('sandisk', 'SanDisk'),
  41     ('zotac', 'ZOTAC'), ('crucial', 'Crucial'), ('adata', 'ADATA'), ('xpg', 'ADATA'), ('sapphire', 'Sapphire'),
  42     ('corsair', 'Corsair'), ('evga', 'EVGA'), ('pny', 'PNY'), ('palit', 'Palit'), ('patriot', 'Patriot'),
  43     ('lacie', 'LaCie'), ('silicon power', 'Silicon Power'), ('xfx', 'XFX'), ('micron', 'Micron'),
  44     ('transcend', 'Transcend'), ('powercolor', 'PowerColor'), ('dell', 'Dell'), ('intenso', 'Intenso'),
  45     ('lenovo', 'Lenovo'), ('sabrent', 'Sabrent'), ('inno3d', 'Inno3D'), ('asrock', 'ASRock'), ('lexar', 'Lexar'),
  46     ('barracuda', 'Seagate'), ('ironwolf', 'Seagate'), ('skyhawk', 'Seagate'), ('exos', 'Seagate'),
  47     ('my passport', 'Western Digital'), ('geforce', None), ('radeon', None),
  48 ]
  49 
  50 
  51 def clean(v):
  52     if v is None:
  53         return None
  54     if isinstance(v, float) and math.isnan(v):
  55         return None
  56     s = str(v).replace('\\"', '"').replace('\\', '').strip()
  57     s = re.sub(r'\s+', ' ', s)
  58     return s or None
  59 
  60 
  61 def fmt_num(x):
  62     if x is None:
  63         return ''
  64     x = round(float(x), 3)
  65     if abs(x - round(x)) < 1e-9:
  66         return str(int(round(x)))
  67     return ('%.3f' % x).rstrip('0').rstrip('.')
  68 
  69 
  70 def norm_brand(b, title):
  71     b = clean(b)
  72     if b:
  73         low = b.lower().strip()
  74         for pat, canon in BRAND_ALIASES:
  75             if re.match(pat, low):
  76                 if canon is None:
  77                     b = None
  78                 else:
  79                     return canon
  80                 break
  81         if b:
  82             return b
  83     t = ' ' + re.sub(r'[^a-z0-9 ]', ' ', (title or '').lower()) + ' '
  84     for pat, canon in TITLE_BRANDS:
  85         if ' ' + pat + ' ' in t:
  86             return canon
  87     return None
  88 
  89 
  90 def parse_float(v):
  91     if v is None:
  92         return None
  93     if isinstance(v, (int, float)):
  94         return None if (isinstance(v, float) and math.isnan(v)) else float(v)
  95     s = str(v).strip().replace(',', '')
  96     try:
  97         return float(s)
  98     except ValueError:
  99         m = re.search(r'\d+(\.\d+)?', s)
 100         return float(m.group()) if m else None
 101 
 102 
 103 CAP_RE = re.compile(r'(?<![\w.,])(\d+(?:[.,]\d{1,2})?)\s*-?\s*(TB|GB|To|Go|T|G)(?![a-z/])', re.I)
 104 
 105 
 106 def text_caps(text):
 107     out = []
 108     for x, u in CAP_RE.findall(text or ''):
 109         x = float(x.replace(',', '.'))
 110         u = u.upper()
 111         if u == 'G' and x < 16:
 112             continue
 113         out.append(x * 1000 if u.startswith('T') else x)
 114     return out
 115 
 116 
 117 def norm_storage(v, title, desc, ptype):
 118     v = parse_float(v)
 119     if ptype == 'GPU':
 120         return None
 121     tcaps = text_caps(title)
 122     dcaps = text_caps(desc)
 123     caps = tcaps + dcaps
 124     if v is None:
 125         if ptype in ('SSD', 'HDD') and tcaps:
 126             return tcaps[0]
 127         return None
 128     if v < 30:  # a TB figure stored as GB
 129         big_t = [c for c in tcaps if c >= 30]
 130         if v * 1000 in caps:
 131             v = v * 1000
 132         elif v not in tcaps and big_t and ptype in ('SSD', 'HDD'):
 133             v = big_t[0]
 134         elif ptype == 'HDD' or (ptype == 'SSD' and v <= 8):
 135             v = v * 1000
 136     # binary-TB conversions (2048 for "2TB")
 137     if v >= 1000 and abs(v / 1024 - round(v / 1024)) < 1e-6:
 138         k = round(v / 1024)
 139         if k * 1000 in caps or v not in caps:
 140             v = k * 1000.0
 141     # a single unambiguous capacity in the title overrides a conflicting extracted value
 142     ut = set(c for c in tcaps if c >= 1)
 143     if len(ut) == 1:
 144         c = ut.pop()
 145         if abs(c - v) > 0.03 * max(c, v) and abs(c * 1.024 - v) > 0.01 * v and abs(c / 1.024 - v) > 0.01 * v:
 146             v = c
 147     return v
 148 
 149 
 150 def norm_vram(v, title, desc):
 151     v = parse_float(v)
 152     if v is None:
 153         m = re.search(r'(?<![\d.])(\d{1,2})\s*GB?(?![a-z])', title or '', re.I)
 154         return float(m.group(1)) if m and 1 <= int(m.group(1)) <= 48 else None
 155     if v >= 256:
 156         v = v / 1024
 157     if 0.9 < v < 1.1:
 158         v = 1.0
 159     return round(v, 2)
 160 
 161 
 162 def norm_speed(v, text):
 163     v = parse_float(v)
 164     if v is None:
 165         return None
 166     if v < 15 and re.search(r'\d\s*GB/s', text or '', re.I) and not re.search(r'\d\s*MB/s', text or '', re.I):
 167         v = v * 1000
 168     return v
 169 
 170 
 171 def norm_chipset(c, title, ptype, _inner=False):
 172     c = clean(c)
 173     if ptype != 'GPU':
 174         return c if c else None
 175     if not _inner:
 176         a = norm_chipset(c, title, ptype, True)
 177         tc = extract_chipset(title or '')
 178         b = norm_chipset(tc, '', ptype, True) if tc else None
 179         # the title is the primary evidence; the extracted field is kept only when it is a more specific
 180         # form of the title's chipset (e.g. title 'RTX 2070', field 'RTX 2070 SUPER')
 181         if b:
 182             if a and a.lower().startswith(b.lower() + ' '):
 183                 return a
 184             return b
 185         return a
 186     src = c
 187     if not src or src.lower() in ('radeon', 'radeon rx', 'geforce gt', 'geforce gtx'):
 188         src = extract_chipset(title or '') or src
 189     if not src:
 190         return None
 191     s = re.sub(r'[®™]', '', src)
 192     s = re.sub(r'^(nvidia|amd)\s+', '', s, flags=re.I)
 193     s = re.sub(r'^gf\s+', 'GeForce ', s, flags=re.I)
 194     s = re.sub(r'(?i)\b(gtx|rtx|gt|rx|wx)(\d)', r'\1 \2', s)
 195     s = re.sub(r'(?i)(\d)(ti|xt|super|s)\b', r'\1 \2', s)
 196     toks = []
 197     for t in s.split():
 198         tl = t.lower()
 199         mp = {'geforce': 'GeForce', 'gtx': 'GTX', 'rtx': 'RTX', 'gt': 'GT', 'rx': 'RX', 'ti': 'Ti', 'super': 'SUPER',
 200               's': 'SUPER', 'xt': 'XT', 'radeon': 'Radeon', 'quadro': 'Quadro', 'pro': 'Pro', 'wx': 'WX',
 201               'vega': 'Vega'}
 202         toks.append(mp.get(tl, t.upper() if re.match(r'^[a-z]+\d+$', tl) else t))
 203     s = ' '.join(toks)
 204     if re.match(r'^(GTX|RTX|GT) ', s) or re.match(r'^\d{3}$', s):
 205         s = 'GeForce ' + s
 206     if re.match(r'^(RX|Pro WX) ', s):
 207         s = 'Radeon ' + s
 208     return s
 209 
 210 
 211 def extract_chipset(title):
 212     t = title
 213     m = re.search(r'(?i)\b(RTX|GTX|GT)\s?-?(\d{3,4})\s?(Ti|SUPER|S)?\b', t)
 214     if m:
 215         return ' '.join(x for x in m.groups() if x)
 216     m = re.search(r'(?i)\bRX\s?-?(\d{3,4})\s?(XT)?\b', t)
 217     if m:
 218         return 'RX ' + ' '.join(x for x in m.groups() if x)
 219     m = re.search(r'(?i)\bQuadro\s+(RTX\s?\d{4}|[A-Z]{1,2}\d{3,4})\b', t)
 220     if m:
 221         return 'Quadro ' + m.group(1)
 222     m = re.search(r'(?i)\bWX\s?(\d{4})\b', t)
 223     if m:
 224         return 'Radeon Pro WX ' + m.group(1)
 225     return None
 226 
 227 
 228 def norm_bus(b):
 229     b = clean(b)
 230     if not b:
 231         return None
 232     s = b.replace('×', 'x')
 233     low = s.lower()
 234     if 'thunderbolt' in low:
 235         m = re.search(r'thunderbolt\s*(\d)', low)
 236         return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
 237     if re.search(r'gen\.?\s?1\)', low) and 'sata' not in low:
 238         return 'USB 3.0'
 239     if re.search(r'pci|pcie|pc ex', low) or re.match(r'^gen', low):
 240         gen = None
 241         m = re.search(r'([2-5])\s?\.\s?[0o13]', low) or re.search(r'gen\.?\s*([2-5])', low) or re.search(r'pci-?e?x?\s?([2-5])\b', low)
 242         if m:
 243             gen = m.group(1)
 244         lanes = re.search(r'(?<![a-z])x\s?(16|8|4|2|1)\b', low) or re.search(r'\b(16|8|4|2|1)\s?x\b', low) or re.search(r'1x4', low)
 245         lane = None
 246         if lanes:
 247             lane = lanes.group(1) if lanes.re.pattern != '1x4' else '4'
 248         if 'uses x8' in low:
 249             lane = '16'
 250         out = 'PCIe'
 251         if gen:
 252             out += ' %s.0' % gen
 253         if lane:
 254             out += ' x%s' % lane
 255         return out
 256     if 'sas' in low or 'serial attached' in low:
 257         m = re.search(r'(12|6|3)(\.0)?\s?g', low)
 258         return 'SAS %sGb/s' % m.group(1) if m else 'SAS'
 259     if 'sata' in low or 'serial ata' in low or re.match(r'^\d', low) or 's-ata' in low:
 260         if re.search(r'(^|\D)6(\.0)?\s?(g|$)|600|iii|sata\s?-?3(?!\s?g)|3\.0(?!\s?g)|rev 3|gen 3|3\.3', low):
 261             return 'SATA 6Gb/s'
 262         if re.search(r'3(\.0)?\s?g|ii\b|sata 2', low):
 263             return 'SATA 3Gb/s'
 264         if re.search(r'sata 1', low):
 265             return 'SATA 1.5Gb/s'
 266         if re.search(r'8 ?gb', low):
 267             return 'SATA'
 268         return 'SATA' if 'sata' in low or 'ata' in low else None
 269     if 'usb' in low or 'firewire' in low:
 270         if '2x2' in low:
 271             return 'USB 3.2 Gen 2x2'
 272         if re.search(r'gen\.?\s?2|g2|10\s?gbps', low):
 273             return 'USB 3.2 Gen 2'
 274         if re.search(r'3\.[0-2]|usb\s?3\b|gen\.?\s?1', low):
 275             if re.search(r'usb\s?3\.1\b', low) and 'gen' not in low and '3.0' not in low:
 276                 return 'USB 3.1'
 277             if re.search(r'usb\s?3\.2\b', low) and 'gen' not in low:
 278                 return 'USB 3.2'
 279             return 'USB 3.0'
 280         if '2.0' in low:
 281             return 'USB 2.0'
 282         if 'type c' in low or 'usb-c' in low:
 283             return 'USB-C'
 284         return 'USB'
 285     return s
 286 
 287 
 288 def norm_interface(v):
 289     v = clean(v)
 290     if not v:
 291         return None
 292     low = v.lower()
 293     if 'nvme' in low:
 294         return 'NVMe'
 295     if low in ('m.2',):
 296         return 'M.2'
 297     if 'msata' in low:
 298         return 'mSATA'
 299     if 'sas' in low or 'serial attached' in low:
 300         return 'SAS'
 301     if 'sata' in low or 'serial ata' in low or 'série ata' in low:
 302         return 'SATA'
 303     if 'lightning' in low:
 304         return 'Lightning'
 305     if 'micro' in low and 'type c' not in low:
 306         return 'Micro USB'
 307     if re.search(r'type[ -]?c|usb-c|tip c', low):
 308         return 'USB-C'
 309     if re.search(r'type[ -]?a|usb-a|tipo a', low):
 310         return 'USB-A'
 311     if 'usb' in low or low in ('otg',):
 312         return 'USB'
 313     if 'pci' in low:
 314         return 'PCIe'
 315     if low == 'u.2':
 316         return 'U.2'
 317     return v
 318 
 319 
 320 def inch_size(low):
 321     m = re.search(r'(2|3)\s?[.,]\s?5', low)
 322     if m:
 323         return m.group(1) + '.5-inch'
 324     if 'lff' in low:
 325         return '3.5-inch'
 326     if 'sff' in low:
 327         return '2.5-inch'
 328     return None
 329 
 330 
 331 def norm_conn(v):
 332     v = clean(v)
 333     if not v:
 334         return None
 335     low = v.lower()
 336     if re.match(r'^m\.?2', low):
 337         return 'M.2'
 338     if low.startswith('u.2'):
 339         return 'U.2'
 340     if 'msata' in low:
 341         return 'mSATA'
 342     size = inch_size(low)
 343     if size:
 344         bus = 'SAS' if 'sas' in low else 'SATA' if 'sata' in low else None
 345         return size + (' ' + bus if bus else '')
 346     if re.search(r'type[ -]?c|usb-c', low):
 347         return 'USB-C'
 348     if re.search(r'type[ -]?a|usb-a|tipo a', low):
 349         return 'USB-A'
 350     if 'usb' in low:
 351         return 'USB'
 352     if 'aic' in low or 'hhhl' in low:
 353         return 'PCIe AIC'
 354     return v
 355 
 356 
 357 def norm_ff(v):
 358     v = clean(v)
 359     if not v:
 360         return None
 361     low = v.lower()
 362     if 'msata' in low:
 363         return 'mSATA'
 364     if re.search(r'm\.?2|2280|22x80', low):
 365         return 'M.2 2280' if re.search(r'2280|22x80', low) else 'M.2'
 366     if 'x 5.70' in low:
 367         return v
 368     size = inch_size(low)
 369     if size and not low.startswith('2.5" - 3.5'):
 370         return size
 371     if 'low' in low and 'profile' in low:
 372         return 'Low Profile'
 373     if 'atx' in low:
 374         return 'ATX'
 375     if 'portable' in low or 'external' in low:
 376         return 'External'
 377     if 'single' in low and 'slot' in low:
 378         return 'Single Slot'
 379     if 'dual' in low and 'slot' in low:
 380         return 'Dual Slot'
 381     if 'aic' in low or 'add-in' in low or 'hhhl' in low:
 382         return 'HHHL'
 383     return v
 384 
 385 
 386 def norm_mem(v, ptype):
 387     v = clean(v)
 388     if not v:
 389         return None
 390     s = re.sub(r'[™]', '', v)
 391     low = s.lower().replace(' ', '')
 392     m = re.search(r'(gddr|gdrr|hbm|lpddr|ddr)(\d)(x|e)?', low)
 393     if 'highbandwidthmemory2' in low:
 394         return 'HBM2'
 395     if m:
 396         fam = m.group(1).replace('gdrr', 'gddr').upper()
 397         if fam == 'DDR' and ptype == 'GPU' and m.group(2) in '56':
 398             fam = 'GDDR'
 399         suf = (m.group(3) or '').upper()
 400         if fam == 'HBM' and suf == 'E':
 401             suf = 'e'
 402         return fam + m.group(2) + suf
 403     if 'gdd' in low:
 404         return 'GDDR'
 405     if 'mlc' in low and 'nand' in low:
 406         return 'MLC NAND'
 407     if low == 'emlc':
 408         return 'MLC'
 409     if 'xpoint' in low:
 410         return '3D XPoint'
 411     if 'nand' in low:
 412         return 'NAND'
 413     return s
 414 
 415 
 416 COLOR_MAP = {
 417     'zwart': 'Black', 'negru': 'Black', 'noir': 'Black', 'sort': 'Black', 'nero': 'Black', 'czarny': 'Black',
 418     'svart': 'Black', 'siyah': 'Black', 'musta': 'Black', 'blk': 'Black', 'dyb sort': 'Black', 'black-on-black': 'Black',
 419     'zilver': 'Silver', 'argento': 'Silver', 'argintiu': 'Silver', 'silver colour': 'Silver',
 420     'alb': 'White', 'blanco': 'White', 'blanc': 'White',
 421     'albastru': 'Blue', 'rood': 'Red', 'rosu': 'Red', 'rød': 'Red', 'galben': 'Yellow', 'portocaliu': 'Orange',
 422     'colbolt': 'Cobalt', 'gray': 'Grey', 'titan gray': 'Titan Grey', 'titanium gray': 'Titanium Grey',
 423     'chromium-gray': 'Chromium Grey',
 424 }
 425 
 426 
 427 def norm_color(v):
 428     v = clean(v)
 429     if not v:
 430         return None
 431     low = v.lower().replace('i̇', 'i').replace('İ'.lower(), 'i')
 432     low = low.replace('ı', 'i')
 433     if low in COLOR_MAP:
 434         return COLOR_MAP[low]
 435     if low.startswith('siyah') or low.startswith('si̇yah'):
 436         return 'Black'
 437     return ' '.join(w.capitalize() if not w.isupper() or len(w) > 3 else w.capitalize() for w in v.split())
 438 
 439 
 440 def norm_dim(v):
 441     v = parse_float(v)
 442     return v if v and v > 0 else None
 443 
 444 
 445 def norm_weight(v, text):
 446     v = parse_float(v)
 447     if not v:
 448         return None
 449     if v < 5 and re.search(r'\d\s*kg', text or '', re.I):
 450         v = v * 1000
 451     return v
 452 
 453 
 454 def norm_ptype(v, title):
 455     v = clean(v)
 456     if v in ('GPU', 'SSD', 'HDD', 'USB_STICK'):
 457         return v
 458     t = (title or '').lower()
 459     if re.search(r'geforce|radeon|graphics|gtx|rtx|quadro', t):
 460         return 'GPU'
 461     if re.search(r'ssd|solid state|nvme', t):
 462         return 'SSD'
 463     if re.search(r'usb|flash|pen ?drive', t) and not re.search(r'hdd|hard', t):
 464         return 'USB_STICK'
 465     if re.search(r'hdd|hard', t):
 466         return 'HDD'
 467     return None
 468 
 469 
 470 def norm_currency(v):
 471     v = clean(v)
 472     if not v:
 473         return None
 474     v = v.upper()
 475     return v if re.match(r'^[A-Z]{3}$', v) else None
 476 
 477 
 478 def norm_model_number(v):
 479     v = clean(v)
 480     if not v:
 481         return None
 482     v = re.sub(r'[^A-Za-z0-9 ._\-/()]', '', v).strip()
 483     v = re.sub(r'^[^A-Za-z0-9]+', '', v)
 484     return v or None
 485 
 486 
 487 def normalize(r):
 488     title = clean(r['title'])
 489     desc = clean(r['description'])
 490     text = (title or '') + ' ' + (desc or '')
 491     pt = norm_ptype(r['product_type'], title)
 492     out = {
 493         'record_id': str(r['id']),
 494         'brand': norm_brand(r['brand'], title),
 495         'title': title,
 496         'description': desc,
 497         'price': parse_float(r['price']),
 498         'priceCurrency': norm_currency(r['priceCurrency']),
 499         'url': clean(r['url']),
 500         'model': clean(r['model']),
 501         'model_number': norm_model_number(r['model_number']),
 502         'product_type': pt,
 503         'chipset_name': norm_chipset(r['chipset_name'], title, pt),
 504         'vram_gb': norm_vram(r['vram_gb'], title, desc) if pt == 'GPU' else None,
 505         'storage_gb': norm_storage(r['storage_gb'], title, desc, pt),
 506         'read_speed_mb_s': norm_speed(r['read_speed_mb_s'], text) if pt != 'GPU' else None,
 507         'write_speed_mb_s': norm_speed(r['write_speed_mb_s'], text) if pt != 'GPU' else None,
 508         'bus_type': norm_bus(r['bus_type']),
 509         'interface_type': norm_interface(r['interface_type']),
 510         'width_mm': norm_dim(r['width_mm']),
 511         'length_mm': norm_dim(r['length_mm']),
 512         'height_mm': norm_dim(r['height_mm']),
 513         'weight_g': norm_weight(r['weight_g'], text),
 514         'storage_connection_type': norm_conn(r['storage_connection_type']) if pt != 'GPU' else None,
 515         'memory_type': norm_mem(r['memory_type'], pt),
 516         'color': norm_color(r['color']),
 517         'form_factor': norm_ff(r['form_factor']),
 518     }
 519     return out
 520 
 521 
 522 NUMERIC = ['price', 'vram_gb', 'storage_gb', 'read_speed_mb_s', 'write_speed_mb_s', 'width_mm', 'length_mm',
 523            'height_mm', 'weight_g']
 524 
 525 
 526 def to_row(n):
 527     row = {}
 528     for k, v in n.items():
 529         if k in NUMERIC:
 530             row[k] = fmt_num(v)
 531         else:
 532             row[k] = '' if v is None else str(v)
 533     return row
<<<END FILE work/src/normalize.py>>>
<<<FILE work/src/pairs.py (198 lines)>>>
   1 """Blocking and pairwise feature computation."""
   2 import collections, re
   3 import numpy as np
   4 
   5 K_SRC = 8
   6 K_CAP = 15
   7 BRAND_FAMILY = {'HPE': 'HP', 'HP': 'HP', 'XPG': 'ADATA', 'Micron': 'Crucial', 'HyperX': 'Kingston'}
   8 
   9 
  10 def block(recs, E, strong):
  11     """Candidate pairs: per-source embedding kNN within product type, kNN among records with the same
  12     capacity and brand family, plus all pairs sharing a strong part-number code."""
  13     n = len(recs)
  14     S = E @ E.T
  15     types = np.array([r.n['product_type'] or '?' for r in recs])
  16     srcs = np.array([r.src for r in recs])
  17     caps = np.array([round(r.n['storage_gb'] or r.tcap or 0) if r.n['product_type'] != 'GPU'
  18                      else round(r.n['vram_gb'] or 0) for r in recs])
  19     brands = np.array([(BRAND_FAMILY.get(r.n['brand'], r.n['brand']) or '?').lower() for r in recs])
  20     cands = set()
  21 
  22     def take(i, sims, mask, k):
  23         sims = np.where(mask, sims, -9)
  24         k = min(k, int(mask.sum()))
  25         if k <= 0:
  26             return
  27         for j in np.argpartition(-sims, k - 1)[:k]:
  28             if sims[j] > 0.5 and j != i:
  29                 cands.add((min(i, j), max(i, j)))
  30 
  31     for i in range(n):
  32         ok = (types == types[i]) | (types == '?') | (types[i] == '?')
  33         ok[i] = False
  34         for s in np.unique(srcs):
  35             take(i, S[i], ok & (srcs == s), K_SRC)
  36         if caps[i]:
  37             same = ok & (caps == caps[i]) & ((brands == brands[i]) | (brands == '?') | (brands[i] == '?'))
  38             take(i, S[i], same, K_CAP)
  39     by_code = collections.defaultdict(list)
  40     for r in recs:
  41         for c in r.codes & strong:
  42             by_code[c].append(r.idx)
  43     for c, ids in by_code.items():
  44         for a in ids:
  45             for b in ids:
  46                 if a < b:
  47                     cands.add((a, b))
  48     return sorted(cands), S
  49 
  50 
  51 def brand_rel(a, b):
  52     if not a or not b:
  53         return 0
  54     a = BRAND_FAMILY.get(a, a).lower()
  55     b = BRAND_FAMILY.get(b, b).lower()
  56     if a == b:
  57         return 1
  58     if a in ('nvidia', 'amd') or b in ('nvidia', 'amd'):  # chip maker named instead of board partner
  59         return 0
  60     return -1
  61 
  62 
  63 def num_conflict(x, y, tol=0.03):
  64     if x is None or y is None:
  65         return 0
  66     return 1 if abs(x - y) > tol * max(x, y) else -1
  67 
  68 
  69 def code_similar(c1, c2):
  70     """Two codes of the same shape (likely the same numbering scheme)."""
  71     shape = lambda c: re.sub(r'[A-Z]', 'A', re.sub(r'\d', '9', c))
  72     return (c1[:3] == c2[:3] and abs(len(c1) - len(c2)) <= 3) or (len(c1) >= 8 and shape(c1) == shape(c2))
  73 
  74 
  75 def code_rel(a, b, strong):
  76     ca, cb = a.codes, b.codes
  77     shared = ca & cb
  78     if shared & strong:
  79         return 2
  80     # prefix relation (regional suffixes), e.g. MZ76E500B vs MZ76E500BW
  81     for x in ca:
  82         for y in cb:
  83             if len(x) >= 7 and len(y) >= 7 and (x.startswith(y) or y.startswith(x)):
  84                 return 1
  85     sa, sb = ca & strong, cb & strong
  86     if sa and sb:
  87         for x in sa:
  88             for y in sb:
  89                 if code_similar(x, y):
  90                     return -1
  91     return 0
  92 
  93 
  94 def wjacc(a, b, idf, stop):
  95     A = set(a) - stop
  96     B = set(b) - stop
  97     if not A or not B:
  98         return 0.0, 0.0
  99     inter = sum(idf.get(t, 1) for t in A & B)
 100     uni = sum(idf.get(t, 1) for t in A | B)
 101     diff = sum(idf.get(t, 1) for t in A ^ B)
 102     return inter / uni, diff
 103 
 104 
 105 def features(a, b, S, strong, idf, stop):
 106     na, nb = a.n, b.n
 107     f = {}
 108     f['cos'] = float(S[a.idx, b.idx])
 109     f['type_conf'] = int(bool(na['product_type'] and nb['product_type'] and na['product_type'] != nb['product_type']))
 110     f['brand'] = brand_rel(na['brand'], nb['brand'])
 111     f['cap'] = num_conflict(na['storage_gb'] or a.tcap, nb['storage_gb'] or b.tcap) if na['product_type'] != 'GPU' else 0
 112     f['color_conf'] = int(bool(a.colors and b.colors and not (a.colors & b.colors)))
 113     f['vram'] = num_conflict(na['vram_gb'], nb['vram_gb'], 0.01)
 114     ca, cb = na['chipset_name'], nb['chipset_name']
 115     f['chip'] = 0 if not (ca and cb) else (1 if ca.lower() != cb.lower() else -1)
 116     f['code'] = code_rel(a, b, strong)
 117     fl = soft = 0
 118     for k in ('rpm', 'link', 'ff', 'proto', 'cache'):
 119         if k in a.flags and k in b.flags and a.flags[k] != b.flags[k]:
 120             if k in ('ff', 'proto'):
 121                 fl += 1
 122             else:
 123                 soft += 1
 124     f['flag_conf'] = fl + soft
 125     f['flag_hard'] = int(fl > 0 or soft > 1)
 126     sa, sb = a.flags['series'], b.flags['series']
 127     f['series_conf'] = int(bool(sa and sb and not (sa & sb)))
 128     ma_m, mb_m = a.flags['mods'], b.flags['mods']
 129     if na['product_type'] == 'GPU':
 130         ma_m, mb_m = set(), set()
 131     elif na['product_type'] == 'USB_STICK' or nb['product_type'] == 'USB_STICK':
 132         ma_m, mb_m = ma_m - {'ultra', 'mini'}, mb_m - {'ultra', 'mini'}
 133     f['mod_mis'] = len(ma_m ^ mb_m)
 134     gpu = na['product_type'] == 'GPU' or nb['product_type'] == 'GPU'
 135     both_cap = bool((na['storage_gb'] or a.tcap) and (nb['storage_gb'] or b.tcap))
 136     f['generic'] = int(not na['brand'] and not nb['brand'] and not gpu and not both_cap and f['cos'] < 0.95)
 137     f['oc_mis'] = int(na['product_type'] == 'GPU' and a.flags['oc'] != b.flags['oc'])
 138     f['line_diff'] = len(a.lines ^ b.lines)
 139     f['line_conf'] = int(na['product_type'] != 'GPU' and bool(a.lines - b.lines) and bool(b.lines - a.lines))
 140     f['half_generic'] = int(not gpu and f['cos'] < 0.95 and ((not na['brand'] and not (na['storage_gb'] or a.tcap)) or
 141                                                              (not nb['brand'] and not (nb['storage_gb'] or b.tcap))))
 142     ma, mb = na['memory_type'], nb['memory_type']
 143     f['mem'] = int(gpu and bool(ma and mb) and ma.lower() != mb.lower())
 144     f['line_shared'] = len(a.lines & b.lines)
 145     f['wj'], f['wdiff'] = wjacc(a.mtoks, b.mtoks, idf, stop)
 146     f['same_src'] = int(a.src == b.src)
 147     # one-sided distinctive words: both sides having unique words signals a variant conflict
 148     caps = set()
 149     for v in (na['storage_gb'], nb['storage_gb'], na['vram_gb'], nb['vram_gb']):
 150         if v:
 151             caps |= {fmt(v), fmt(v / 1000)}
 152     A = set(a.mtoks) - stop
 153     B = set(b.mtoks) - stop
 154     ua = [t for t in A - B if t not in caps]
 155     ub = [t for t in B - A if t not in caps]
 156     wa = sum(idf.get(t, 1) for t in ua if not t[0].isdigit())
 157     wb = sum(idf.get(t, 1) for t in ub if not t[0].isdigit())
 158     f['uniq_min'] = min(wa, wb)
 159     f['uniq_max'] = max(wa, wb)
 160     da = [t for t in ua if t[0].isdigit()]
 161     db = [t for t in ub if t[0].isdigit()]
 162     f['num_min'] = min(len(da), len(db))
 163     ma_, mb_ = a.mv - caps, b.mv - caps
 164     f['mv_conf'] = min(len(ma_ - mb_), len(mb_ - ma_))
 165     f['mv_shared'] = len(ma_ & mb_)
 166     ta, tb = a.mt - b.codes, b.mt - a.codes
 167     f['mt_conf'] = int(bool(ta and tb and not any(x in y or y in x for x in ta for y in tb)))
 168     f['mt_shared'] = len(ta & tb)
 169     btoks = set(re.findall(r'[a-z]+', ((na['brand'] or '') + ' ' + (nb['brand'] or '')).lower())) | {'wd', 'hpe', 'hp'}
 170     named = bool((a.lines & b.lines) or f['mt_shared'] or ((ma_ & mb_) - btoks))
 171     f['mod_conf'] = int(bool(f['mod_mis']) and named)
 172     ma, mb = mnorm(na['model']), mnorm(nb['model'])
 173     f['model_eq'] = 0 if not (ma and mb) else (1 if ma == mb or ma in mb or mb in ma else -1)
 174     return f
 175 
 176 
 177 def fmt(v):
 178     v = float(v)
 179     return str(int(v)) if v == int(v) else str(v)
 180 
 181 
 182 def mnorm(m):
 183     return re.sub(r'[^a-z0-9]', '', (m or '').lower())
 184 
 185 
 186 FEATS = ['cos', 'brand', 'flag_conf', 'oc_mis', 'line_diff', 'line_shared', 'wj', 'wdiff', 'same_src', 'uniq_min',
 187          'uniq_max', 'num_min', 'model_eq', 'color_conf', 'mv_conf', 'mv_shared', 'mt_conf', 'mt_shared']
 188 
 189 
 190 def hard(f):
 191     return bool(f['type_conf'] or (f['brand'] == -1 and f['code'] != 2) or f['cap'] == 1 or f['vram'] == 1 or
 192                 (f['chip'] == 1 and f['code'] != 2) or (f['mem'] and f['code'] != 2))
 193 
 194 
 195 def no_evidence(f):
 196     """No visible title/spec difference between the two records."""
 197     return not (f['flag_conf'] or f['mt_conf'] or f['series_conf'] or f['mod_conf'] or f['mv_conf'] or f['num_min'] or f['mod_mis'] or f['line_conf'] or f['color_conf']
 198                 or f['oc_mis'] or f['line_diff'] or f['uniq_min'] >= 2)
<<<END FILE work/src/pairs.py>>>
<<<FILE work/src/patterns.py (5 lines)>>>
   1 import csv,collections,sys
   2 m=collections.defaultdict(collections.Counter)
   3 for r in csv.DictReader(open('submission/membership.csv')): m[r['cluster_id']][r['source'][-1]]+=1
   4 c=collections.Counter(tuple(v.get(s,0) for s in '1234') for v in m.values())
   5 for k,n in c.most_common(25): print(k,n)
<<<END FILE work/src/patterns.py>>>
<<<FILE work/src/prep.py (220 lines)>>>
   1 """Record preparation shared by blocking / matching: normalized values, codes, tokens, embeddings."""
   2 import json, os, re, math, collections
   3 import numpy as np
   4 from load import SOURCES, load
   5 from normalize import normalize, text_caps
   6 from codes import record_codes, strip_codes
   7 from modeltok import model_tokens
   8 
   9 HERE = os.path.dirname(os.path.abspath(__file__))
  10 CACHE = os.path.join(HERE, '..', 'cache')
  11 
  12 STOP = set('''graphics graphic card video gpu vga placa scheda tarjeta grafikkort de di la le el para for with and the a
  13  hard drive disk disco dysk duro hdd ssd solid state internal interno interne external extern externe portable
  14  gb tb mb g t go to new retail oem bulk box pack buy price best deal review free shipping fast nvidia amd geforce radeon
  15  sata pcie pci express pci-e nvme m.2 usb flash pen stick memory memoria pendrive drive drives in inch
  16  up rpm cache mb/s gb/s gddr6 gddr5 gddr6x bit ti super xt rtx gtx gt rx'''.split())
  17 
  18 GPU_LINE = set('''dual strix rog tuf phoenix turbo ventus gaming trio armor mech windforce eagle aorus master xtreme vision
  19  amp twin mini ftw3 ftw xc sc ko ultra pulse nitro devil thicc stormx jetstream gamerock gamingpro waterforce extreme
  20  holo aero itx lp silent sl blower founders challenger fighter hof ichill x2 x3 plus core evo oc d6 d5 trinity
  21  apex black red dragon ex fe xlr8 epic hybrid kingpin gp xs v2 lp advanced gamingx'''.split())
  22 
  23 
  24 def title_tokens(t):
  25     t = (t or '').lower()
  26     t = re.sub(r'[®™]', ' ', t)
  27     t = re.sub(r'\bg?ddr\s?\d\w*', ' ', t)
  28     t = re.sub(r'gaming\s?pro', 'gamingpro', t)
  29     t = re.sub(r'gaming\s?x\b', 'gamingx', t)
  30     t = re.sub(r'low[ -]?profile', 'lp', t)
  31     t = re.sub(r'overclock\w*|o\.c\.', 'oc', t)
  32     t = re.sub(r'([a-z])(\d)', r'\1 \2', t)
  33     t = re.sub(r'(\d)([a-z])', r'\1 \2', t)
  34     toks = re.findall(r'[a-z]+|\d+(?:\.\d+)?', t)
  35     return toks
  36 
  37 
  38 def spec_flags(title, desc):
  39     """Discrete specification signals found in title text."""
  40     t = (title or '').lower()
  41     f = {}
  42     m = re.search(r'(?<![\w.])(5400|5900|7200|10000|15000|10\s?k|15\s?k|7\.2\s?k|5\.4\s?k)\s*(rpm|k\b|ot|u/min)?', t)
  43     if m and not (m.group(1).isdigit() and not m.group(2) and m.group(1) in ('10000', '15000')):
  44         v = m.group(1)
  45         v = v.replace(' ', '')
  46         f['rpm'] = {'10k': '10000', '15k': '15000', '7.2k': '7200', '5.4k': '5400'}.get(v, v)
  47     m = re.search(r'(?<![\d.])(8|16|32|64|128|256|512)\s?mb\b', t)
  48     if m and not re.search(r'mb/s|mbps', t[m.start():m.end() + 2]):
  49         f['cache'] = m.group(1)
  50     m = re.search(r'(?<![\d.])(12|6|3)\s?(g\b|gb/s|gbps|gbit|gb\b)', t)
  51     if m and ('sas' in t or 'sata' in t or re.search(r'\b(12|6|3)g\b', t)):
  52         f['link'] = m.group(1)
  53     if re.search(r'\bm\.?2\b|\bm\.2|2280|msata', t):
  54         f['ff'] = 'm2' if 'msata' not in t else 'msata'
  55     elif re.search(r'\b(lff|3[.,]5)', t):
  56         f['ff'] = '3.5'
  57     elif re.search(r'\b(sff|2[.,]5)', t):
  58         f['ff'] = '2.5'
  59     if re.search(r'usb|portable|external|extern|passport|thunderbolt|game drive|rugged', t):
  60         f['proto'] = 'usb'
  61     elif re.search(r'nvme|pcie|pci-e|pci express', t):
  62         f['proto'] = 'nvme'
  63     elif re.search(r'\bsas\b', t):
  64         f['proto'] = 'sas'
  65     elif re.search(r'sata|serial ata', t):
  66         f['proto'] = 'sata'
  67     mods = set()
  68     tt = re.sub(r'(evo|qvo)\s?\+', r'\1 plus', t)
  69     tt = re.sub(r'(\d)(pro|plus|evo|qvo)\b', r'\1 \2', tt)
  70     tt = re.sub(r'backup plus', 'backup', tt)
  71     tt = ' '.join(re.split(r'[\s,;|]+', tt)[:12])  # modifiers belong to the product name at the start
  72     tt = re.sub(r'passport go', 'passport gomod', tt)
  73     for w in ('plus', 'pro', 'max', 'ultra', 'se', 'lite', 'slim', 'touch', 'extreme', 'elite', 'mini', 'hub', 'fast',
  74               'qvo', 'evo', 'gomod', 'nano', 'turbo', 'gold', 'v2'):
  75         if re.search(r'\b' + w + r'\b', tt):
  76             mods.add(w)
  77     f['mods'] = mods
  78     f['oc'] = bool(re.search(r'\boc\b|\bo\d{1,2}g|overclock|-oc-|\boc\d', t))
  79     return f
  80 
  81 
  82 BASE_COLORS = {'black': 'black', 'white': 'white', 'red': 'red', 'blue': 'blue', 'silver': 'silver', 'grey': 'grey',
  83                'gray': 'grey', 'orange': 'orange', 'gold': 'gold', 'purple': 'purple', 'green': 'green',
  84                'yellow': 'yellow', 'pink': 'pink', 'titan': 'grey', 'titanium': 'grey', 'cobalt': 'blue',
  85                'indigo': 'blue', 'zwart': 'black', 'zilver': 'silver', 'noir': 'black', 'negru': 'black',
  86                'sort': 'black', 'svart': 'black', 'rose': 'pink', 'blauw': 'blue', 'blau': 'blue', 'bleu': 'blue',
  87                'azul': 'blue', 'rouge': 'red', 'rojo': 'red', 'rot': 'red', 'rood': 'red', 'weiss': 'white',
  88                'blanc': 'white', 'wit': 'white', 'blanco': 'white', 'schwarz': 'black', 'negro': 'black',
  89                'nero': 'black', 'musta': 'black', 'grau': 'grey', 'gris': 'grey', 'grijs': 'grey', 'silber': 'silver',
  90                'zilver': 'silver', 'argento': 'silver', 'plata': 'silver', 'roz': 'pink', 'rosa': 'pink',
  91                'colbolt': 'blue', 'amber': 'orange', 'yellow': 'yellow', 'galben': 'yellow'}
  92 
  93 
  94 def colors_of(n, toks):
  95     out = set()
  96     if n['color']:
  97         out |= {BASE_COLORS[w] for w in re.findall(r'[a-z]+', n['color'].lower()) if w in BASE_COLORS}
  98     t = (n['title'] or '').lower()
  99     external = n['product_type'] == 'USB_STICK' or re.search(r'portable|external|extern|passport|\bt[57]\b|usb|game drive|rugged', t)
 100     if external and n['product_type'] != 'GPU':
 101         out |= {BASE_COLORS[w] for w in toks if w in BASE_COLORS}
 102         if 'wd' in toks and 'black' in toks:
 103             out.discard('black')  # WD_BLACK product line
 104     return out
 105 
 106 
 107 STORAGE_LINE = set('''red blue black purple green gold ironwolf barracuda skyhawk exos firecuda constellation cheetah
 108  nytro passport elements expansion backup basic rugged canvio gammix spectrix force viper burst savage cruzer glide blade
 109  flair dashdrive ixpand microduo fit voyager slider jumpdrive locker vault spectrix kc a2000 sx pm mx bx p1 p2 p5
 110  a400 uv uv500 sn optane'''.split())
 111 
 112 
 113 GPU_SERIES = set('''dual strix tuf phoenix turbo ventus trio armor mech windforce eagle aorus amp twin mini ftw3 xc sc ko
 114  pulse nitro devil dragon thicc stormx gamingpro jetstream gamerock xlr8 waterforce xtreme master vision blower
 115  founders challenger fighter hof ichill kingpin hybrid epic aero itx sl lp silent evoke'''.split())
 116 
 117 
 118 class Rec:
 119     __slots__ = ('key', 'src', 'id', 'n', 'codes', 'toks', 'flags', 'lines', 'idx', 'colors', 'tcap', 'mtoks', 'mv', 'mt')
 120 
 121 
 122 def prepare():
 123     recs = []
 124     for s in SOURCES:
 125         for r in load(s):
 126             x = Rec()
 127             x.src = s
 128             x.id = str(r['id'])
 129             x.key = f'{s}|{x.id}'
 130             x.n = normalize(r)
 131             x.codes = record_codes(x.n)
 132             x.toks = title_tokens(x.n['title'])
 133             x.flags = spec_flags(x.n['title'], x.n['description'])
 134             if x.n['product_type'] == 'GPU':
 135                 tl = (x.n['title'] or '').lower()
 136                 ser = set(x.toks) & GPU_SERIES
 137                 if re.search(r'gaming\s?pro', tl):
 138                     ser.add('gamingpro')
 139                 if re.search(r'gaming\s?x\b', tl):
 140                     ser.add('gamingx')
 141                 if re.search(r'low[ -]?profile|\blp\b', tl):
 142                     ser.add('lp')
 143                 ser.discard('sl') if 'sl' in ser and 'lp' in ser else None
 144                 x.flags['series'] = ser
 145             else:
 146                 x.flags['series'] = set()
 147             x.lines = set(x.toks) & (GPU_LINE if x.n['product_type'] == 'GPU' else STORAGE_LINE)
 148             x.colors = colors_of(x.n, x.toks)
 149             tc = set(text_caps(x.n['title']))
 150             x.tcap = tc.pop() if len(tc) == 1 else None
 151             caps = set()
 152             for v in (x.n['storage_gb'], x.n['vram_gb'], x.tcap):
 153                 if v:
 154                     caps.add(str(int(v)) if v == int(v) else str(v))
 155                     if v >= 1000 and v % 1000 == 0:
 156                         caps.add(str(int(v // 1000)))
 157             x.mt = model_tokens(x.n['title'], x.n['product_type'], caps)
 158             recs.append(x)
 159     keys = json.load(open(os.path.join(CACHE, 'emb_keys.json')))
 160     E = np.load(os.path.join(CACHE, 'emb_text-embedding-3-large.npy'))
 161     E = E / np.linalg.norm(E, axis=1, keepdims=True)
 162     pos = {k: i for i, k in enumerate(keys)}
 163     order = [pos[x.key] for x in recs]
 164     E = E[order]
 165     for i, x in enumerate(recs):
 166         x.idx = i
 167     # code statistics: a code shared by records of different capacities is a family/model name, not an MPN
 168     code_caps = collections.defaultdict(set)
 169     code_cnt = collections.Counter()
 170     for x in recs:
 171         cap = x.n['storage_gb'] or x.n['vram_gb']
 172         for c in x.codes:
 173             code_cnt[c] += 1
 174             if cap:
 175                 code_caps[c].add(round(cap))
 176     strong = {c for c in code_cnt if len(code_caps[c]) <= 1 and len(c) >= 6 and code_cnt[c] <= 12}
 177     for x in recs:
 178         drop = {c for c in x.codes if c in strong or len(c) >= 8}
 179         x.mtoks = title_tokens(strip_codes(x.n['title'], drop))
 180     # brand-specific model vocabulary: tokens concentrated in one brand's titles
 181     fam = {'HPE': 'HP', 'XPG': 'ADATA', 'Micron': 'Crucial', 'HyperX': 'Kingston'}
 182     bc = collections.defaultdict(collections.Counter)
 183     tot = collections.Counter()
 184     for x in recs:
 185         b = fam.get(x.n['brand'], x.n['brand'])
 186         for t in set(x.mtoks) - STOP:
 187             tot[t] += 1
 188             if b:
 189                 bc[t][b] += 1
 190     V = collections.defaultdict(set)
 191     for t, c in bc.items():
 192         b, k = c.most_common(1)[0]
 193         if k >= 2 and k / tot[t] >= 0.6 and len(t) > 1:
 194             V[b].add(t)
 195     # brand inference for brandless records from strongly brand-specific title tokens
 196     strong_tok = {}
 197     for t, c in bc.items():
 198         b, k = c.most_common(1)[0]
 199         if k >= 3 and k / tot[t] >= 0.9 and len(t) > 2 and not t.isdigit():
 200             strong_tok[t] = b
 201     canon = {}
 202     for x in recs:
 203         if x.n['brand']:
 204             canon.setdefault(fam.get(x.n['brand'], x.n['brand']), x.n['brand'])
 205     for x in recs:
 206         if not x.n['brand']:
 207             votes = collections.Counter(strong_tok[t] for t in set(x.mtoks) if t in strong_tok)
 208             if votes:
 209                 b, k = votes.most_common(1)[0]
 210                 if k >= 1 and (len(votes) == 1 or k > votes.most_common(2)[1][1]):
 211                     x.n['brand'] = canon.get(b, b)
 212     for x in recs:
 213         b = fam.get(x.n['brand'], x.n['brand'])
 214         x.mv = set(x.mtoks) & V[b] if b else set()
 215     df = collections.Counter()
 216     for x in recs:
 217         df.update(set(x.toks))
 218     N = len(recs)
 219     idf = {t: math.log(N / (1 + c)) for t, c in df.items()}
 220     return recs, E, strong, idf
<<<END FILE work/src/prep.py>>>
<<<FILE work/src/run.py (427 lines)>>>
   1 """End-to-end pipeline: schema mapping -> normalization -> blocking -> matching -> clustering -> fusion.
   2 
   3 Every stage writes its submission file(s) via <name>.tmp + rename. Uses only cached artifacts
   4 (embeddings, trained pair model); no network, no training.
   5 """
   6 import os, csv, json, re, collections, statistics
   7 import numpy as np, xgboost as xgb
   8 from load import SOURCES, TARGET, columns
   9 from normalize import to_row, fmt_num, NUMERIC, norm_mem
  10 from prep import prepare, STOP, CACHE
  11 from pairs import block, features, FEATS, hard
  12 
  13 WS = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
  14 SUB = os.path.join(WS, 'submission')
  15 ATTRS = TARGET[1:]
  16 T_MATCH = 0.42     # pair decision threshold
  17 T_LINK = 0.42
  18 STRICT = os.environ.get('STRICT', '1') == '1'      # average-linkage threshold for merging clusters
  19 
  20 
  21 def write_csv(rel, header, rows):
  22     path = os.path.join(SUB, rel)
  23     os.makedirs(os.path.dirname(path), exist_ok=True)
  24     tmp = path + '.tmp'
  25     with open(tmp, 'w', newline='') as f:
  26         w = csv.writer(f)
  27         w.writerow(header)
  28         w.writerows(rows)
  29     os.replace(tmp, path)
  30 
  31 
  32 def stage_sm():
  33     rows = []
  34     for s in SOURCES:
  35         for c, t in zip(columns(s), TARGET):
  36             rows.append([s, c, 'target', t, '1.0'])
  37     write_csv('sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'], rows)
  38 
  39 
  40 def stage_norm(recs):
  41     for s in SOURCES:
  42         rows = []
  43         for r in recs:
  44             if r.src == s:
  45                 row = to_row(r.n)
  46                 rows.append([row['record_id']] + [row[a] for a in ATTRS])
  47         write_csv(f'normalization/{s}.csv', ['record_id'] + ATTRS, rows)
  48 
  49 
  50 class Scorer:
  51     def __init__(self, recs, S, strong, idf):
  52         self.recs, self.S, self.strong, self.idf = recs, S, strong, idf
  53         self.model = xgb.XGBClassifier()
  54         self.model.load_model(os.path.join(CACHE, 'pair_model.json'))
  55         self.cache = {}
  56 
  57     def score_many(self, pairs):
  58         todo = [p for p in pairs if p not in self.cache]
  59         if todo:
  60             F = [features(self.recs[i], self.recs[j], self.S, self.strong, self.idf, STOP) for i, j in todo]
  61             X = np.array([[f[c] for c in FEATS] for f in F], dtype=float)
  62             P = self.model.predict_proba(X)[:, 1]
  63             for p, f, prob in zip(todo, F, P):
  64                 self.cache[p] = (combine(f, float(prob)), f)
  65         return [self.cache[p] for p in pairs]
  66 
  67     def score(self, i, j):
  68         return self.score_many([(min(i, j), max(i, j))])[0]
  69 
  70 
  71 def combine(f, p):
  72     if hard(f):
  73         return 0.0
  74     if f['code'] == 2:
  75         p = max(p, 0.97)
  76     elif f['code'] == 1:
  77         p = max(p, 0.9)
  78     elif f['code'] == -1:
  79         p = min(p, 0.1)
  80     if f['color_conf']:
  81         p *= 0.5
  82     if f['mod_conf'] and f['code'] != 2:
  83         p *= 0.3
  84     elif f['mod_mis'] and f['code'] != 2:
  85         p *= 0.8
  86     if (f['generic'] or f['half_generic']) and f['code'] != 2:
  87         p = 0.0
  88     if f['line_conf'] and f['code'] != 2:
  89         p *= 0.3
  90     if (f['mt_conf'] or f['series_conf']) and f['code'] != 2:
  91         p *= 0.2
  92     return p
  93 
  94 
  95 def cannot_link(f):
  96     if hard(f) or f['code'] == -1:
  97         return True
  98     if f['code'] == 2:
  99         return False
 100     return bool(f['generic'] or f['half_generic'] or (STRICT and (f['color_conf'] or f['line_conf'] or f['mt_conf'] or
 101                                                                 f['series_conf'] or f['mod_conf'] or f['flag_hard'])))
 102 
 103 
 104 def cluster(recs, scorer, scored):
 105     """Greedy average-linkage agglomeration over accepted edges with cannot-link constraints."""
 106     parent = list(range(len(recs)))
 107     members = {i: [i] for i in range(len(recs))}
 108     edges = sorted([(s, i, j) for (i, j), s in scored.items() if s >= T_MATCH], reverse=True)
 109     accepted = []
 110 
 111     def find(x):
 112         while parent[x] != x:
 113             parent[x] = parent[parent[x]]
 114             x = parent[x]
 115         return x
 116 
 117     for s, i, j in edges:
 118         a, b = find(i), find(j)
 119         if a == b:
 120             accepted.append((i, j, s))
 121             continue
 122         pairs = [(min(x, y), max(x, y)) for x in members[a] for y in members[b]]
 123         res = scorer.score_many(pairs)
 124         if any(cannot_link(f) for _, f in res):
 125             continue
 126         avg = sum(sc for sc, _ in res) / len(res)
 127         if avg < T_LINK:
 128             continue
 129         parent[b] = a
 130         members[a] += members.pop(b)
 131         accepted.append((i, j, s))
 132     return [find(i) for i in range(len(recs))], accepted
 133 
 134 
 135 T_ASSIGN = 0.03    # minimum score for a pair / attachment chosen by the global assignment
 136 BONUS4 = 0.05
 137 LINK_TOP = 3
 138 T_HOLE = 0.1
 139 T_MERGE = 0.6      # average-linkage threshold for merging two assigned clusters (multi-offer entities)
 140 
 141 
 142 def structured_cluster(recs, scorer, scored):
 143     """Source-structure-aware clustering.
 144 
 145     The four sources were observed to follow one construction: dataset_1 and dataset_2 contain exactly the
 146     same number of records per product type, and almost every confident dataset_1 record has a confident
 147     counterpart in dataset_2.  We therefore (1) solve a maximum-weight one-to-one assignment between
 148     dataset_1 and dataset_2, (2) assign dataset_3 and then dataset_4 records one-to-one to the resulting
 149     clusters, (3) attach leftovers greedily, and (4) merge clusters that are strongly linked (entities with
 150     several offers per source).  Pairs with hard conflicts / cannot-link evidence are never joined.
 151     """
 152     from scipy.optimize import linear_sum_assignment
 153     n = len(recs)
 154     nbrs = collections.defaultdict(set)
 155     for (i, j) in scored:
 156         nbrs[i].add(j)
 157         nbrs[j].add(i)
 158     by_src = collections.defaultdict(list)
 159     for r in recs:
 160         by_src[r.src].append(r.idx)
 161     label = list(range(n))
 162     members = {i: [i] for i in range(n)}
 163     accepted = []
 164 
 165     def pair(i, j):
 166         return scorer.score(i, j)
 167 
 168     def link(c, i):
 169         """Average score of record i to cluster c, None if any cannot-link."""
 170         res = [pair(i, m) for m in members[c]]
 171         if any(cannot_link(f) for _, f in res):
 172             return None
 173         top = sorted((s for s, _ in res), reverse=True)[:LINK_TOP]
 174         return sum(top) / len(top)
 175 
 176     def join(c, i, s):
 177         members[c].append(i)
 178         members.pop(label[i], None) if label[i] != c and members.get(label[i]) == [i] else None
 179         label[i] = c
 180         for m in members[c]:
 181             if m != i:
 182                 sm, _ = pair(i, m)
 183                 if sm >= T_ASSIGN:
 184                     accepted.append((min(i, m), max(i, m), sm))
 185 
 186     # (1) dataset_1 <-> dataset_2 one-to-one
 187     A, B = by_src['dataset_1'], by_src['dataset_2']
 188     pa = {i: k for k, i in enumerate(A)}
 189     pb = {j: k for k, j in enumerate(B)}
 190     W = np.zeros((len(A), len(B)))
 191     for (i, j), s in scored.items():
 192         if s < T_ASSIGN or cannot_link(scorer.score(i, j)[1]):
 193             continue
 194         if i in pa and j in pb:
 195             W[pa[i], pb[j]] = s
 196         elif j in pa and i in pb:
 197             W[pa[j], pb[i]] = s
 198     r_, c_ = linear_sum_assignment(-W)
 199     for a, b in zip(r_, c_):
 200         i, j = A[a], B[b]
 201         s, f = pair(i, j)
 202         if W[a, b] >= T_ASSIGN and not cannot_link(f):
 203             join(label[i], j, s)
 204     # (2) dataset_3, then dataset_4, one-to-one onto existing clusters
 205     seeded = lambda c: any(recs[m].src in ('dataset_1', 'dataset_2') for m in members[c])
 206     for src in ('dataset_3', 'dataset_4'):
 207         R = by_src[src]
 208         cand_c = {i: {label[m] for m in nbrs[i] if recs[m].src != src and seeded(label[m])} for i in R}
 209         cl = sorted(set().union(*cand_c.values()))
 210         pc = {c: k for k, c in enumerate(cl)}
 211         W = np.zeros((len(R), len(cl)))
 212         for a, i in enumerate(R):
 213             for c in cand_c[i]:
 214                 v = link(c, i)
 215                 if v is not None:
 216                     # round-robin prior: a dataset_4 offer comes with a dataset_3 offer of the same entity
 217                     if src == 'dataset_4' and any(recs[m].src == 'dataset_3' for m in members[c]):
 218                         v += BONUS4
 219                     W[a, pc[c]] = v
 220         r_, c_ = linear_sum_assignment(-W)
 221         for a, k in zip(r_, c_):
 222             if W[a, k] >= T_ASSIGN:
 223                 join(cl[k], R[a], W[a, k])
 224     # (3) leftovers (still singletons): attach to the best compatible cluster; a cluster that has no record
 225     # of this source yet ("hole") needs only weak evidence, otherwise the normal match threshold applies
 226     for i in range(n):
 227         if len(members.get(label[i], [])) != 1:
 228             continue
 229         best, bc = 0.0, None
 230         for c in {label[m] for m in nbrs[i]} - {label[i]}:
 231             v = link(c, i)
 232             if v is None:
 233                 continue
 234             hole = not any(recs[m].src == recs[i].src for m in members[c])
 235             need = T_HOLE if hole else T_MATCH
 236             if v >= need and v + (0.2 if hole else 0) > best:
 237                 best, bc = v + (0.2 if hole else 0), c
 238         if bc is not None:
 239             join(bc, i, best)
 240     # (4) merge strongly linked clusters (several offers of one entity per source)
 241     merged = True
 242     while merged:
 243         merged = False
 244         cands = collections.Counter()
 245         for (i, j), s in scored.items():
 246             if label[i] != label[j] and s >= T_MERGE:
 247                 cands[(min(label[i], label[j]), max(label[i], label[j]))] += 1
 248         for (a, b), _ in cands.most_common():
 249             if a not in members or b not in members:
 250                 continue
 251             res = [pair(x, y) for x in members[a] for y in members[b]]
 252             if any(cannot_link(f) for _, f in res):
 253                 continue
 254             if sum(sc for sc, _ in res) / len(res) < T_MERGE:
 255                 continue
 256             for y in members[b]:
 257                 label[y] = a
 258             members[a] += members.pop(b)
 259             for x, y in [(x, y) for x in members[a] for y in members[a] if x < y]:
 260                 pass
 261             merged = True
 262     final = {}
 263     for c, ms in members.items():
 264         for m in ms:
 265             final[m] = c
 266     labels = [final[i] for i in range(n)]
 267     acc = {}
 268     for i, j, s in accepted:
 269         if labels[i] == labels[j]:
 270             acc[(i, j)] = s
 271     for (i, j), s in scored.items():  # edges confirmed inside final clusters
 272         if labels[i] == labels[j] and s >= T_MATCH:
 273             acc[(i, j)] = s
 274     return labels, [(i, j, s) for (i, j), s in sorted(acc.items())]
 275 
 276 
 277 def vote(values, numeric=False):
 278     vals = [v for v in values if v not in (None, '')]
 279     if not vals:
 280         return None
 281     if numeric:
 282         groups = []
 283         for v in vals:
 284             for g in groups:
 285                 if abs(g[0] - v) <= 0.02 * max(abs(g[0]), abs(v)):
 286                     g.append(v)
 287                     break
 288             else:
 289                 groups.append([v])
 290         best = max(groups, key=len)
 291         return collections.Counter(best).most_common(1)[0][0]
 292     keyf = lambda v: re.sub(r'[^a-z0-9]', '', str(v).lower())
 293     c = collections.Counter(keyf(v) for v in vals)
 294     top = max(c.values())
 295     best_keys = [k for k in c if c[k] == top]
 296     # tie-break: longer (more specific) normalized value
 297     k = max(best_keys, key=lambda k: (len(k), k))
 298     forms = collections.Counter(v for v in vals if keyf(v) == k)
 299     return forms.most_common(1)[0][0]
 300 
 301 
 302 def title_fill(r, a, strong):
 303     """Fallback value for attribute a extracted from the record title (used only when no member has a value)."""
 304     t = r.n['title'] or ''
 305     low = t.lower()
 306     pt = r.n['product_type']
 307     if a == 'storage_gb' and pt != 'GPU':
 308         return r.tcap
 309     if a == 'vram_gb' and pt == 'GPU':
 310         m = re.search(r'(?<![\d.])(1|2|3|4|6|8|10|11|12|16|24|32|48)\s*(gb|g|go)\b', low)
 311         return float(m.group(1)) if m else None
 312     if a == 'memory_type':
 313         m = re.search(r'\b(g?ddr\s?\d[x]?|hbm2e?|lpddr\d)', low)
 314         return norm_mem(m.group(1), pt) if m else None
 315     if a == 'interface_type' and pt in ('SSD', 'HDD'):
 316         if 'nvme' in low:
 317             return 'NVMe'
 318         if re.search(r'\bsas\b', low):
 319             return 'SAS'
 320         if re.search(r'sata|serial ata', low):
 321             return 'SATA'
 322         return None
 323     if a == 'form_factor' and pt in ('SSD', 'HDD'):
 324         ff = r.flags.get('ff')
 325         if ff == 'm2':
 326             return 'M.2 2280' if '2280' in low else 'M.2'
 327         if ff in ('2.5', '3.5'):
 328             return ff + '-inch'
 329         if ff == 'msata':
 330             return 'mSATA'
 331         return None
 332     if a == 'model_number':
 333         cs = [c for c in r.codes if c in strong and len(c) >= 7]
 334         if not cs:
 335             return None
 336         for tok in re.split(r'[\s,;|()\[\]{}"]+', t):
 337             tok = tok.strip('.:-_/#*!?+')
 338             if re.sub(r'[^A-Z0-9]', '', tok.upper()) in cs:
 339                 return tok
 340         return None
 341     return None
 342 
 343 
 344 FILL = ('storage_gb', 'vram_gb', 'memory_type', 'interface_type', 'form_factor', 'model_number')
 345 
 346 
 347 def fuse(recs, labels, strong):
 348     clusters = collections.defaultdict(list)
 349     for i, l in enumerate(labels):
 350         clusters[l].append(i)
 351     fused, membership, prov = [], [], []
 352     for l in sorted(clusters, key=lambda l: min(recs[i].id for i in clusters[l])):
 353         mem = clusters[l]
 354         cid = 'e_' + min(recs[i].id for i in mem)
 355         row = {'_id': cid}
 356         for a in ATTRS:
 357             numeric = a in NUMERIC
 358             vals = [recs[i].n[a] for i in mem]
 359             if a == 'title' or a == 'description' or a == 'url':
 360                 cand = [v for v in vals if v]
 361                 v = sorted(cand, key=lambda x: (-len(x), x))[0] if cand and a != 'url' else (cand[0] if cand else None)
 362                 if a == 'title' and cand:
 363                     v = max(cand, key=lambda x: (sum(x.lower() in y.lower() or 0 for y in cand), -abs(len(x) - 60)))
 364             elif a in ('price', 'priceCurrency'):
 365                 v = vals[0] if vals[0] is not None else vote(vals, numeric)
 366             else:
 367                 v = vote(vals, numeric)
 368             if v is None and a in FILL:
 369                 fills = [(i, title_fill(recs[i], a, strong)) for i in mem]
 370                 fv = vote([x for _, x in fills], numeric)
 371                 if fv is not None:
 372                     v = fv
 373                     ids = [recs[i].id for i, x in fills if x is not None]
 374                     prov.append([cid, a, '|'.join(ids)])
 375                     row[a] = fmt_num(v) if numeric else str(v)
 376                     continue
 377             src_ids = [recs[i].id for i in mem if recs[i].n[a] is not None and (
 378                 (numeric and v is not None and abs(recs[i].n[a] - v) <= 0.02 * max(abs(v), 1e-9)) or
 379                 (not numeric and str(recs[i].n[a]).lower() == str(v).lower()))]
 380             if v is not None and src_ids:
 381                 prov.append([cid, a, '|'.join(src_ids)])
 382             row[a] = fmt_num(v) if numeric else ('' if v is None else str(v))
 383         # product-type applicability
 384         pt = row['product_type']
 385         if pt == 'GPU':
 386             for a in ('storage_gb', 'read_speed_mb_s', 'write_speed_mb_s', 'storage_connection_type'):
 387                 row[a] = ''
 388         elif pt:
 389             for a in ('chipset_name', 'vram_gb'):
 390                 row[a] = ''
 391         fused.append([row['_id']] + [row[a] for a in ATTRS])
 392         for i in mem:
 393             membership.append([recs[i].id, recs[i].src, cid])
 394     return fused, membership, prov
 395 
 396 
 397 def main():
 398     stage_sm()
 399     recs, E, strong, idf = prepare()
 400     stage_norm(recs)
 401     cands, S = block(recs, E, strong)
 402     rid = lambda i: recs[i].id
 403     scorer = Scorer(recs, S, strong, idf)
 404     res = scorer.score_many(cands)
 405     scored = {p: s for p, (s, _) in zip(cands, res)}
 406     labels, accepted = structured_cluster(recs, scorer, scored)
 407     # every pair the matcher scored (blocking candidates + pairs examined while assigning records to clusters)
 408     allp = sorted(p for p in scorer.cache if recs[p[0]].src != recs[p[1]].src)
 409     write_csv('blocking/candidates.csv', ['id1', 'id2'], [[rid(i), rid(j)] for i, j in allp])
 410     write_csv('matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'],
 411               [[rid(i), rid(j), '%.4f' % scorer.cache[(i, j)][0], int(scorer.cache[(i, j)][0] >= T_MATCH)]
 412                for i, j in allp])
 413     write_csv('correspondences.csv', ['id1', 'id2', 'score'],
 414               [[rid(i), rid(j), '%.4f' % s] for i, j, s in accepted if recs[i].src != recs[j].src])
 415     cross = allp
 416     fused, membership, prov = fuse(recs, labels, strong)
 417     write_csv('membership.csv', ['record_id', 'source', 'cluster_id'], membership)
 418     write_csv('fused.csv', ['_id'] + ATTRS, fused)
 419     write_csv('fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], prov)
 420     sizes = collections.Counter(collections.Counter(labels).values())
 421     print('records', len(recs), 'candidates', len(cands), 'cross', len(cross),
 422           'pos decisions', sum(1 for s in scored.values() if s >= T_MATCH), 'accepted', len(accepted),
 423           'clusters', len(set(labels)), 'size dist', sorted(sizes.items()))
 424 
 425 
 426 if __name__ == '__main__':
 427     main()
<<<END FILE work/src/run.py>>>
<<<FILE work/src/train.py (34 lines)>>>
   1 """Train the pair classifier on self-generated pseudo labels (NOT run by rebuild.sh; output is cached).
   2 
   3 Pseudo labels come from manufacturer part numbers found in titles / MPN fields:
   4   positive = the two records share a strong part-number code (code rel == 2)
   5   negative = both carry strong codes of the same numbering scheme that differ (code rel == -1)
   6 Pairs with hard specification conflicts are excluded (they are handled by rules).
   7 The code relation itself is not a model feature.
   8 """
   9 import os, json
  10 import numpy as np, xgboost as xgb
  11 from sklearn.model_selection import cross_val_predict
  12 from sklearn.metrics import roc_auc_score
  13 from prep import prepare, STOP, CACHE
  14 from pairs import block, features, FEATS, hard, no_evidence
  15 
  16 if __name__ == '__main__':
  17     recs, E, strong, idf = prepare()
  18     cands, S = block(recs, E, strong)
  19     F = [features(recs[i], recs[j], S, strong, idf, STOP) for i, j in cands]
  20     # negatives whose titles show no difference at all once part numbers are masked cannot be learned from titles;
  21     # they are dropped so the model does not learn to distrust indistinguishable pairs
  22     idx = [k for k, f in enumerate(F) if not hard(f) and (f['code'] == 2 or (f['code'] == -1 and not no_evidence(f)))]
  23     X = np.array([[F[k][c] for c in FEATS] for k in idx], dtype=float)
  24     y = np.array([F[k]['code'] == 2 for k in idx]).astype(int)
  25     params = dict(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8,
  26                   random_state=0)
  27     p = cross_val_predict(xgb.XGBClassifier(**params), X, y, cv=5, method='predict_proba')[:, 1]
  28     auc = roc_auc_score(y, p)
  29     acc = ((p >= 0.5) == y).mean()
  30     print('pseudo-label pairs', len(y), 'pos rate', y.mean(), 'cv AUC', round(auc, 4), 'cv acc', round(acc, 4))
  31     m = xgb.XGBClassifier(**params).fit(X, y)
  32     m.save_model(os.path.join(CACHE, 'pair_model.json'))
  33     json.dump({'n': int(len(y)), 'pos': int(y.sum()), 'cv_auc': auc, 'cv_acc': acc, 'feats': FEATS},
  34               open(os.path.join(CACHE, 'pair_model_meta.json'), 'w'), indent=1)
<<<END FILE work/src/train.py>>>
<<<FILE work/src/weak.py (24 lines)>>>
   1 import csv, collections, random, sys
   2 from prep import prepare
   3 import run
   4 recs,E,strong,idf=prepare()
   5 S=E@E.T
   6 sc=run.Scorer(recs,S,strong,idf)
   7 key={r.id:r.idx for r in recs}
   8 mem=collections.defaultdict(list)
   9 for r in csv.DictReader(open('../../submission/membership.csv')): mem[r['cluster_id']].append(key[r['record_id']])
  10 rows=[]
  11 for c,ms in mem.items():
  12     if len(ms)<2: continue
  13     # for each member, its mean score to the rest
  14     for m in ms:
  15         v=sum(sc.score(m,o)[0] for o in ms if o!=m)/(len(ms)-1)
  16         rows.append((v,m,c))
  17 rows.sort()
  18 print('members with mean<0.1:',sum(1 for v,_,_ in rows if v<0.1),'<0.25:',sum(1 for v,_,_ in rows if v<0.25), 'of',len(rows))
  19 random.seed(int(sys.argv[1]) if len(sys.argv)>1 else 0)
  20 lo=[x for x in rows if x[0]<0.15]
  21 for v,m,c in random.sample(lo,15):
  22     print('%.2f'%v, recs[m].src[-1], recs[m].n['title'][:80])
  23     for o in mem[c]:
  24         if o!=m: print('        %.2f'%sc.score(m,o)[0], recs[o].src[-1], recs[o].n['title'][:80])
<<<END FILE work/src/weak.py>>>
<<<FILE work/report.md (107 lines)>>>
   1 # Products integration: method report
   2 
   3 All code is in `work/src/`. `work/rebuild.sh` runs `run.py`, which rebuilds every data file in
   4 `submission/` from the scripts and the cached artifacts in `work/cache/` (title embeddings and the
   5 trained pair model). The rebuild makes no network calls and does no training. `embed.py` (fetches
   6 embeddings) and `train.py` (trains the pair model) were each run once, and their outputs are cached.
   7 
   8 ## 1. Schema matching (`sm_mapping.csv`)
   9 The four source tables each have the same 25 columns in the same order, under different names
  10 (snake_case, camelCase, PascalCase, abbreviations). I matched each column by name and description,
  11 using the metadata files, and confirmed the matches against the value distributions
  12 (for example `depthMm`/`LengthMM`/`l_mm` → `length_mm`, and `connector`/`conn` → `storage_connection_type`).
  13 This is a 1:1 mapping for every source, and every score is 1.0.
  14 
  15 ## 2. Normalization (`normalization/<source>.csv`, `normalize.py`)
  16 - **brand**: an alias table maps variants to one name (WD/Western Digital → `Western Digital`,
  17   Kingston Technology → `Kingston`, A-DATA/XPG → `ADATA`, Hewlett Packard Enterprise → `HPE`, and so on). If the
  18   brand is missing, it is taken from known brand words in the title. If that also fails, it is taken from
  19   title tokens that occur almost only under one brand (≥3 occurrences, ≥90% under that brand).
  20 - **storage_gb**: TB→GB uses ×1000. Values under 30 that are really TB figures are corrected using the
  21   title and description and the product type. Binary sizes are mapped back (2048 → 2000 when the title
  22   says 2 TB). When the title contains exactly one capacity and it contradicts the extracted value, the
  23   title wins.
  24 - **vram_gb**: MB→GB (8192 → 8). **Speeds**: GB/s→MB/s when only GB/s appears in the text.
  25 - **chipset_name**: one canonical form (`GeForce RTX 2070 SUPER`, `Radeon RX 5700 XT`,
  26   `Quadro P1000`, `Radeon Pro WX 7100`). The chipset parsed from the title takes precedence over the
  27   extracted field, unless the field is a more specific form of it.
  28 - **bus_type**: taxonomy-style values (`SATA 6Gb/s`, `SAS 12Gb/s`, `PCIe 3.0 x4`, `USB 3.0`,
  29   `USB 3.2 Gen 2`, `Thunderbolt 3`). **interface_type**: SATA/NVMe/SAS/USB/USB-C/USB-A/Micro USB/Lightning/mSATA.
  30 - **storage_connection_type** / **form_factor**: `2.5-inch`, `3.5-inch` (with SATA/SAS where given),
  31   `M.2`, `M.2 2280`, `mSATA`, `Low Profile`, `External`, …
  32 - **memory_type**: GDDR/HBM/DDR generations (a GPU listed as `DDR6` becomes `GDDR6`).
  33   **color**: foreign colour names translated (Zwart → Black, Negru → Black, Zilver → Silver, …).
  34 - Numbers are written without a trailing `.0`. Record ids are exactly the source ids.
  35 
  36 ## 3. Blocking (`blocking/candidates.csv`)
  37 - Title embeddings (`text-embedding-3-large`, brand + title), computed once and cached.
  38 - For each record and each source: the 8 nearest neighbours of a compatible product type. Also the
  39   15 nearest neighbours among records with the same capacity and brand family. Also every pair sharing
  40   a "strong" part-number code: an alphanumeric token from the title or MPN field that appears only with
  41   one capacity.
  42 - The file lists every cross-source pair the matcher scored. That is these candidates plus the pairs
  43   examined while records were assigned to clusters: 73,588 pairs.
  44 
  45 ## 4. Matching (`matching/scored_pairs.csv`, `pairs.py`, `train.py`)
  46 - **Hard rules** (score 0): different product type; different brand family (overridden by a shared
  47   strong code); capacity differs by >3%; VRAM, chipset or GPU memory type differ.
  48 - **Features**: embedding cosine; IDF-weighted Jaccard and one-sided distinctive-word mass on titles with
  49   part numbers masked out; conflicts in RPM, link speed, form factor, protocol (USB/NVMe/SAS/SATA) and
  50   cache; product-line conflicts (WD Red vs Blue, IronWolf vs BarraCuda); model-designator conflicts
  51   (P1 vs P5, S4510 vs S4610, 860 vs 870, X300 vs P300); modifier mismatches (EVO vs EVO Plus, Pro);
  52   GPU board-series conflicts (Dual/TUF/Strix/Phoenix/Ventus/…); OC mismatch; colour conflicts;
  53   conflicts in the brand-specific vocabulary.
  54 - **Classifier**: XGBoost trained on my own pseudo-labels, which are not ground truth. Positives are
  55   pairs that share a strong part-number code. Negatives are pairs whose codes follow the same numbering
  56   scheme but differ. I dropped negatives with no visible title difference once codes are masked
  57   (3,100 pairs, 25% positive). The code relation itself is not a feature. The 5-fold CV AUC on these
  58   pseudo-labels is 0.94 (accuracy 0.89). That measures agreement with my own labels, not correctness.
  59 - **Final score**: the classifier probability, raised to ≥0.97 by a shared strong code and capped at
  60   ≤0.1 by conflicting codes, then reduced for line, model, series, modifier and colour conflicts.
  61   Decision = score ≥ 0.42.
  62 
  63 ## 5. Clustering (`correspondences.csv`, `membership.csv`)
  64 - **Structural finding**: dataset_1 and dataset_2 have exactly the same record count for every product
  65   type (HDD 253, SSD 246, GPU 231, USB_STICK 82). dataset_3 has 762 records and dataset_4 has 626.
  66   Taken together, this fits offers being dealt round-robin to the sources: every entity has a dataset_1
  67   and a dataset_2 offer, entities with ≥3 offers have a dataset_3 offer, and entities with ≥4 have a
  68   dataset_4 offer. A maximum-weight dataset_1↔dataset_2 assignment gave 591 of 812 pairs a score ≥ 0.6.
  69   The cluster shape counts that came out of the pipeline also fit this: 53 entities of shape (1,1,0,0)
  70   and 140 of shape (1,1,1,0), against the 50 and 136 that the record counts imply.
  71 - **Algorithm**:
  72   1. Hungarian assignment dataset_1↔dataset_2. A pair is accepted if its score is ≥ 0.03 and it has no
  73      cannot-link.
  74   2. Hungarian assignment of dataset_3, then dataset_4, onto clusters that contain a dataset_1/2 record.
  75      The weight is the mean of the top-3 member scores. dataset_4 gets a small bonus for clusters that
  76      already have a dataset_3 record.
  77   3. Leftover singletons attach to the best compatible cluster. The threshold is 0.1 if that cluster
  78      has no record from the singleton's source, and 0.42 otherwise.
  79   4. Clusters are merged by average linkage ≥ 0.6, for entities with several offers per source.
  80   - Cannot-link (never joined): hard conflicts, conflicting codes, generic/brandless pairs with
  81     dissimilar titles, and line, model, series, modifier, colour or form-factor/protocol conflicts.
  82     A shared strong code overrides these soft cannot-links.
  83 - `correspondences.csv` holds the accepted edges inside the final clusters: assignment edges ≥ 0.03
  84   plus scored pairs ≥ 0.42. Result: 903 clusters, of which 500 are (1,1,1,1) and 109 are singletons.
  85 
  86 ## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
  87 - For each attribute, a majority vote over the members' normalized values. Ties go to the longer
  88   (more specific) value. Numbers are grouped within 2% and the most common value of the largest group
  89   is used.
  90 - If no member has a value, it is filled from the titles: capacity, VRAM, memory type,
  91   interface (NVMe/SAS/SATA), form factor (2.5/3.5-inch, M.2), and model number (strong code).
  92 - Attributes that do not apply to the product type are blanked (no storage fields for GPUs, no
  93   chipset or VRAM for storage). `_id` = `e_<smallest member id>`. Provenance lists the members that
  94   supplied each value.
  95 
  96 ## What I measured
  97 I have no labels. The only quantitative checks are the pseudo-label CV above and the agreement of the
  98 cluster shapes with the source-structure prior. Everything else is manual inspection of random samples
  99 by score band, cluster size, and the singletons left over.
 100 
 101 ## Known weaknesses
 102 - GPU variants (OC vs non-OC, EVO, Advanced) are hard to tell apart from titles alone. The model
 103   under-scores many true GPU matches, so the clustering relies on the assignment structure for them.
 104 - Offers that are the same apart from the MPN generation (WD20PURZ vs WD20PURX, ST3000VX009 vs VX010)
 105   may be merged or split differently from the gold standard.
 106 - Generic unbranded USB-stick listings are matched only when their titles are almost identical.
 107 - The canonical brand, form-factor and bus-type spellings are guesses at the target conventions.
<<<END FILE work/report.md>>>
<<<FILE submission/sm_mapping.csv (101 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dataset_1,id,target,id,1.0
   3 dataset_1,manufacturer,target,brand,1.0
   4 dataset_1,product_name,target,title,1.0
   5 dataset_1,product_description,target,description,1.0
   6 dataset_1,list_price,target,price,1.0
   7 dataset_1,currency_code,target,priceCurrency,1.0
   8 dataset_1,product_url,target,url,1.0
   9 dataset_1,model_name,target,model,1.0
  10 dataset_1,manufacturer_part_number,target,model_number,1.0
  11 dataset_1,category,target,product_type,1.0
  12 dataset_1,gpu_chipset,target,chipset_name,1.0
  13 dataset_1,video_memory_gb,target,vram_gb,1.0
  14 dataset_1,capacity_gb,target,storage_gb,1.0
  15 dataset_1,sequential_read_mb_s,target,read_speed_mb_s,1.0
  16 dataset_1,sequential_write_mb_s,target,write_speed_mb_s,1.0
  17 dataset_1,bus_standard,target,bus_type,1.0
  18 dataset_1,interface,target,interface_type,1.0
  19 dataset_1,width_millimeters,target,width_mm,1.0
  20 dataset_1,length_millimeters,target,length_mm,1.0
  21 dataset_1,height_millimeters,target,height_mm,1.0
  22 dataset_1,weight_grams,target,weight_g,1.0
  23 dataset_1,connector,target,storage_connection_type,1.0
  24 dataset_1,memory_technology,target,memory_type,1.0
  25 dataset_1,colour,target,color,1.0
  26 dataset_1,form_factor,target,form_factor,1.0
  27 dataset_2,id,target,id,1.0
  28 dataset_2,brandName,target,brand,1.0
  29 dataset_2,name,target,title,1.0
  30 dataset_2,descriptionText,target,description,1.0
  31 dataset_2,priceAmount,target,price,1.0
  32 dataset_2,currency,target,priceCurrency,1.0
  33 dataset_2,productUrl,target,url,1.0
  34 dataset_2,modelName,target,model,1.0
  35 dataset_2,mpn,target,model_number,1.0
  36 dataset_2,productCategory,target,product_type,1.0
  37 dataset_2,chipset,target,chipset_name,1.0
  38 dataset_2,vramGb,target,vram_gb,1.0
  39 dataset_2,capacityGb,target,storage_gb,1.0
  40 dataset_2,readSpeedMbps,target,read_speed_mb_s,1.0
  41 dataset_2,writeSpeedMbps,target,write_speed_mb_s,1.0
  42 dataset_2,busType,target,bus_type,1.0
  43 dataset_2,interfaceType,target,interface_type,1.0
  44 dataset_2,widthMm,target,width_mm,1.0
  45 dataset_2,depthMm,target,length_mm,1.0
  46 dataset_2,heightMm,target,height_mm,1.0
  47 dataset_2,weightG,target,weight_g,1.0
  48 dataset_2,connectionType,target,storage_connection_type,1.0
  49 dataset_2,memoryType,target,memory_type,1.0
  50 dataset_2,color,target,color,1.0
  51 dataset_2,formFactor,target,form_factor,1.0
  52 dataset_3,id,target,id,1.0
  53 dataset_3,Brand,target,brand,1.0
  54 dataset_3,ProductTitle,target,title,1.0
  55 dataset_3,Details,target,description,1.0
  56 dataset_3,Price,target,price,1.0
  57 dataset_3,Currency,target,priceCurrency,1.0
  58 dataset_3,Link,target,url,1.0
  59 dataset_3,Model,target,model,1.0
  60 dataset_3,PartNo,target,model_number,1.0
  61 dataset_3,Type,target,product_type,1.0
  62 dataset_3,Chipset,target,chipset_name,1.0
  63 dataset_3,MemorySizeGB,target,vram_gb,1.0
  64 dataset_3,CapacityGB,target,storage_gb,1.0
  65 dataset_3,ReadMBs,target,read_speed_mb_s,1.0
  66 dataset_3,WriteMBs,target,write_speed_mb_s,1.0
  67 dataset_3,Bus,target,bus_type,1.0
  68 dataset_3,Interface,target,interface_type,1.0
  69 dataset_3,WidthMM,target,width_mm,1.0
  70 dataset_3,LengthMM,target,length_mm,1.0
  71 dataset_3,HeightMM,target,height_mm,1.0
  72 dataset_3,WeightG,target,weight_g,1.0
  73 dataset_3,Connector,target,storage_connection_type,1.0
  74 dataset_3,MemoryType,target,memory_type,1.0
  75 dataset_3,Colour,target,color,1.0
  76 dataset_3,FormFactor,target,form_factor,1.0
  77 dataset_4,id,target,id,1.0
  78 dataset_4,mfr,target,brand,1.0
  79 dataset_4,name,target,title,1.0
  80 dataset_4,desc,target,description,1.0
  81 dataset_4,amt,target,price,1.0
  82 dataset_4,cur,target,priceCurrency,1.0
  83 dataset_4,link,target,url,1.0
  84 dataset_4,mdl,target,model,1.0
  85 dataset_4,pn,target,model_number,1.0
  86 dataset_4,cat,target,product_type,1.0
  87 dataset_4,chip,target,chipset_name,1.0
  88 dataset_4,vram,target,vram_gb,1.0
  89 dataset_4,cap_gb,target,storage_gb,1.0
  90 dataset_4,rd_mbs,target,read_speed_mb_s,1.0
  91 dataset_4,wr_mbs,target,write_speed_mb_s,1.0
  92 dataset_4,bus,target,bus_type,1.0
  93 dataset_4,iface,target,interface_type,1.0
  94 dataset_4,w_mm,target,width_mm,1.0
  95 dataset_4,l_mm,target,length_mm,1.0
  96 dataset_4,h_mm,target,height_mm,1.0
  97 dataset_4,wt_g,target,weight_g,1.0
  98 dataset_4,conn,target,storage_connection_type,1.0
  99 dataset_4,mem,target,memory_type,1.0
 100 dataset_4,clr,target,color,1.0
 101 dataset_4,ff,target,form_factor,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/cache/pair_model_meta.json (26 lines)>>>
   1 {
   2  "n": 3100,
   3  "pos": 782,
   4  "cv_auc": 0.943062632263019,
   5  "cv_acc": 0.8887096774193548,
   6  "feats": [
   7   "cos",
   8   "brand",
   9   "flag_conf",
  10   "oc_mis",
  11   "line_diff",
  12   "line_shared",
  13   "wj",
  14   "wdiff",
  15   "same_src",
  16   "uniq_min",
  17   "uniq_max",
  18   "num_min",
  19   "model_eq",
  20   "color_conf",
  21   "mv_conf",
  22   "mv_shared",
  23   "mt_conf",
  24   "mt_shared"
  25  ]
  26 }
<<<END FILE work/cache/pair_model_meta.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 1,376,965 bytes; CSV, 73,588 data rows; header: id1,id2
submission/correspondences.csv: 105,733 bytes; CSV, 4,113 data rows; header: id1,id2,score
submission/fused.csv: 791,311 bytes; CSV, 903 data rows; header: _id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/fusion/provenance.csv: 514,324 bytes; CSV, 12,722 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 2,039,272 bytes; CSV, 73,588 data rows; header: id1,id2,score,decision
submission/membership.csv: 92,524 bytes; CSV, 3,012 data rows; header: record_id,source,cluster_id
submission/normalization/dataset_1.csv: 528,325 bytes; CSV, 812 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_2.csv: 452,051 bytes; CSV, 812 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_3.csv: 387,509 bytes; CSV, 762 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_4.csv: 295,042 bytes; CSV, 626 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/report.md: 8,305 bytes; the same bytes as work/report.md (shown once)
work/cache/emb_keys.json: 65,821 bytes; JSON list of 3,012 items, the first a string
work/cache/emb_text-embedding-3-large.npy: 37,011,584 bytes; binary (.npy), not opened
work/cache/pair_model.json: 336,505 bytes; JSON object of 2 keys, the first key "learner", values list / object