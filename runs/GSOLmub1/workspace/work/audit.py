import csv,json,collections,datetime,random
from normalize import ROOT,ATTR

def audit():
 norm={}
 for p in sorted((ROOT/'submission/normalization').glob('*.csv')):
  for r in csv.DictReader(p.open()):norm[r['record_id']]=r
 fused={r['_id']:r for r in csv.DictReader((ROOT/'submission/fused.csv').open())}
 mem=collections.defaultdict(list)
 for r in csv.DictReader((ROOT/'submission/membership.csv').open()):mem[r['cluster_id']].append(r['record_id'])
 problems=[];unsupported=[]
 taxonomy={r['Genre Name'] for r in csv.DictReader((ROOT/'task/input/schemamatching/Music_Genres_Taxonomy.csv').open())}
 for cid,f in fused.items():
  rr=[norm[i] for i in mem[cid]]
  for a in ATTR:
   if not f[a]:continue
   if a=='label':
    allowed={z for r in rr for z in r[a].split('|') if z}
    if not set(f[a].split('|'))<=allowed:unsupported.append([cid,a])
   elif f[a] not in [r[a] for r in rr]:unsupported.append([cid,a])
  try:
   if f['duration']:assert 0<int(f['duration'])<=86400 and '.' not in f['duration']
   if f['release-date']:datetime.date.fromisoformat(f['release-date'])
   if f['genre']:assert f['genre'] in taxonomy
   if f['tracks']:assert isinstance(json.loads(f['tracks']),list)
  except (AssertionError,ValueError):problems.append(cid)
 assert set(norm)=={i for v in mem.values() for i in v}
 assert set(fused)==set(mem)
 assert not unsupported,unsupported[:10]
 assert not problems,problems[:10]
 diag={'records_covered':len(norm),'fused_rows':len(fused),'unsupported_values':len(unsupported),'invalid_rows':len(problems),'sampled_clusters':[]}
 for cid in random.Random(2026).sample(sorted(k for k,v in mem.items() if len(v)>1),min(15,sum(len(v)>1 for v in mem.values()))):
  diag['sampled_clusters'].append({'cluster_id':cid,'members':mem[cid],'fused':fused[cid]})
 (ROOT/'work/audit.json').write_text(json.dumps(diag,indent=2,ensure_ascii=False));print({k:v for k,v in diag.items() if k!='sampled_clusters'})
if __name__=='__main__':audit()
