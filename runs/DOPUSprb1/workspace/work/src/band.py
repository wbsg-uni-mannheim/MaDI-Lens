import csv,json,random,sys
WS='../..'
t={}
for s in ['dataset_1','dataset_2','dataset_3','dataset_4']:
  for r in json.load(open(f'{WS}/task/input/data/{s}.json')): t[str(r['id'])]=(s[-1],list(r.values())[2])
lo,hi=float(sys.argv[1]),float(sys.argv[2]); random.seed(int(sys.argv[3]) if len(sys.argv)>3 else 0)
rows=[r for r in csv.DictReader(open(f'{WS}/submission/matching/scored_pairs.csv')) if lo<=float(r['score'])<hi]
print(len(rows))
for r in random.sample(rows,min(30,len(rows))):
  print(r['score'],'|',t[r['id1']][1][:80],' || ',t[r['id2']][1][:80])
