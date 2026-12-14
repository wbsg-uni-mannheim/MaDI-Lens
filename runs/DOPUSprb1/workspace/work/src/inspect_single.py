import csv,collections,json,random,sys
WS='../..'
t={}
for s in ['dataset_1','dataset_2','dataset_3','dataset_4']:
  for r in json.load(open(f'{WS}/task/input/data/{s}.json')): t[str(r['id'])]=(s[-1],list(r.values())[2])
mem={r['record_id']:r['cluster_id'] for r in csv.DictReader(open(f'{WS}/submission/membership.csv'))}
size=collections.Counter(mem.values())
nb=collections.defaultdict(list)
for r in csv.DictReader(open(f'{WS}/submission/matching/scored_pairs.csv')):
  s=float(r['score']); nb[r['id1']].append((s,r['id2'])); nb[r['id2']].append((s,r['id1']))
want=int(sys.argv[1]); random.seed(int(sys.argv[3]) if len(sys.argv)>3 else 0)
sel=[i for i in mem if size[mem[i]]==want]
for i in random.sample(sel,int(sys.argv[2])):
  print('###',t[i][0],t[i][1][:110])
  for s,j in sorted(nb[i],reverse=True)[:3]:
    print('   %.2f'%s, t[j][0], 'sz%d'%size[mem[j]], t[j][1][:100])
