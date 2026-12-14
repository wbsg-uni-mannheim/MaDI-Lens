import csv,sys
from pathlib import Path
P=Path(__file__).resolve().parent
batch=P/'reviews'/f'{sys.argv[1]}.csv'
rows=list(csv.DictReader(batch.open()))
# Arguments: batch-name default-decision comma-separated-exceptions.
default=int(sys.argv[2]);exceptions=set()
for part in sys.argv[3:]:
 for v in part.split(','):
  if not v:continue
  if '-' in v:
   a,b=map(int,v.split('-'));exceptions.update(range(a,b+1))
  else:exceptions.add(int(v))
old={}
p=P/'pair_judgments.csv'
if p.exists():
 for r in csv.DictReader(p.open()):old[tuple(sorted((r['id1'],r['id2'])))]=r
for i,r in enumerate(rows):
 d=1-default if i in exceptions else default
 a,b=sorted((r['id1'],r['id2']))
 old[a,b]={'id1':a,'id2':b,'decision':d,'reason':f'Agent review of supplied records: {sys.argv[1]} row {i}; {r["name1"]} / {r["name2"]}'}
with p.open('w',newline='') as f:
 w=csv.DictWriter(f,fieldnames=['id1','id2','decision','reason']);w.writeheader();w.writerows(old[k] for k in sorted(old))
print('Saved',len(rows),'judgments; total',len(old))
