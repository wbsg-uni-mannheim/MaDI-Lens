import csv,collections,json,random,sys,os
WS='../..'
t={}
for s in ['dataset_1','dataset_2','dataset_3','dataset_4']:
  for r in json.load(open(f'{WS}/task/input/data/{s}.json')): t[str(r['id'])]=(s[-1],list(r.values())[2])
m=collections.defaultdict(list)
for r in csv.DictReader(open(f'{WS}/submission/membership.csv')): m[r['cluster_id']].append(r['record_id'])
cl=list(m.values())
lo,hi,n=int(sys.argv[1]),int(sys.argv[2]),int(sys.argv[3])
random.seed(int(sys.argv[4]) if len(sys.argv)>4 else 0)
sel=[c for c in cl if lo<=len(c)<=hi]
for c in random.sample(sel,min(n,len(sel))):
  print('-----',len(c))
  for i in c: print('  ',t[i][0],t[i][1][:120])
