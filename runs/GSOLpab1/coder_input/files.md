The files of workspace/work/ and workspace/submission/ as the run left them (174 files; pylibs/, bin/ and __pycache__/ left out). 60 files follow in full, each line with its number; then one line of facts per other file (114).
<<<FILE work/rebuild.sh (10 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
   4 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   5 export OMP_NUM_THREADS=8 OPENBLAS_NUM_THREADS=8
   6 "$PY" -I "$ROOT/work/pipeline.py"
   7 "$PY" -I "$ROOT/work/resolve.py"
   8 "$PY" -I "$ROOT/work/report.py"
   9 "$PY" -I "$ROOT/work/audit.py"
  10 "$PY" -I "$ROOT/scripts/self_check.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (56 lines)>>>
   1 """Label-free full-coverage, graph, provenance and scalar validity audits."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.insert(0,str(ROOT/'work'))
   6 import json,csv,re
   7 from collections import Counter,defaultdict
   8 import numpy as np
   9 from pipeline import WORK,SUB,ATTRS
  10 from retrieval import load
  11 
  12 def main():
  13  rows,_=load();byid={r['id']:r for r in rows};n=len(rows)
  14  memberships=list(csv.DictReader((SUB/'membership.csv').open()))
  15  assert len(memberships)==n
  16  assert Counter(r['record_id'] for r in memberships)==Counter(byid.keys())
  17  m={r['record_id']:r['cluster_id'] for r in memberships};groups=defaultdict(list)
  18  for r in memberships:
  19   assert r['source']==byid[r['record_id']]['source']
  20   groups[r['cluster_id']].append(r['record_id'])
  21  for ids in groups.values():assert len({byid[i]['source'] for i in ids})==len(ids)
  22  fused={r['_id']:r for r in csv.DictReader((SUB/'fused.csv').open())}
  23  assert set(groups)==set(fused)
  24  ididx={r['id']:i for i,r in enumerate(rows)};pairs=np.load(WORK/'candidates.npy');keys=pairs[:,0].astype(np.int64)*n+pairs[:,1]
  25  edges=0
  26  for r in csv.DictReader((SUB/'correspondences.csv').open()):
  27   a,b=r['id1'],r['id2'];i,j=sorted((ididx[a],ididx[b]));key=i*n+j;k=np.searchsorted(keys,key)
  28   assert k<len(keys) and keys[k]==key
  29   assert m[a]==m[b] and byid[a]['source']!=byid[b]['source'];edges+=1
  30  provcells=0
  31  for r in csv.DictReader((SUB/'fusion/provenance.csv').open()):
  32   cid,a=r['_id'],r['attribute'];ids=r['record_ids'].split('|');value=fused[cid][a]
  33   assert ids and set(ids)<=set(groups[cid])
  34   if a=='authors':
  35    evidence={x for i in groups[cid] for x in json.loads(byid[i]['authors'] or '[]')}
  36    assert set(json.loads(value))<=evidence
  37   elif a=='id':assert set(value.split('|'))==set(groups[cid])
  38   else:assert any(byid[i][a]==value for i in ids)
  39   provcells+=1
  40  schema=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
  41  violations=Counter()
  42  for row in fused.values():
  43   for a in ATTRS:
  44    v=row[a]
  45    if not v:continue
  46    spec=schema[a]
  47    if spec['type']=='integer':
  48     assert re.fullmatch(r'\d+',v)
  49     if not spec.get('minimum',0)<=int(v)<=spec.get('maximum',float('inf')):violations[a+':range']+=1
  50    if spec['type']=='array':assert isinstance(json.loads(v),list)
  51    if 'enum' in spec:assert v in spec['enum']
  52    if 'pattern' in spec and not re.fullmatch(spec['pattern'],v):violations[a+':pattern']+=1
  53    if 'maxLength' in spec and len(v)>spec['maxLength']:violations[a+':maxLength']+=1
  54  stats={'records':n,'entities':len(fused),'accepted_edges':edges,'provenance_cells':provcells,'checks':'All source IDs covered exactly once; graph/source constraints, candidate containment and cell provenance passed','source_supported_schema_exceptions':dict(violations)}
  55  (WORK/'audit_results.json').write_text(json.dumps(stats,indent=2));print(json.dumps(stats,indent=2))
  56 if __name__=='__main__':main()
<<<END FILE work/audit.py>>>
<<<FILE work/features.py (54 lines)>>>
   1 """Interpretable bibliographic pair features, shared by training and inference."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.insert(0,str(ROOT/'work'))
   6 import numpy as np
   7 import json,re
   8 from rapidfuzz import fuzz
   9 from retrieval import load,fold
  10 from pipeline import SOURCES,WORK
  11 
  12 def jacc(a,b):return len(a&b)/len(a|b) if a and b else 0.
  13 def contain(a,b):return len(a&b)/min(len(a),len(b)) if a and b else 0.
  14 def ratio(a,b):return fuzz.ratio(a,b)/100 if a and b else 0.
  15 
  16 def prepare(rows):
  17  out=[]
  18  for r in rows:
  19   t=fold(r['title']); names=[fold(a) for a in json.loads(r['authors'] or '[]')]; names=[a for a in names if a]
  20   surnames={a.split()[-1] for a in names}
  21   initials={a.split()[-1]+' '+a[0] for a in names}
  22   out.append({'t':t,'ts':set(t.split()),'tl':len(t),'names':set(names),'as':set(' '.join(names).split()),'astr':' '.join(sorted(names)),'surnames':surnames,'initials':initials,'year':int(r['publication_year'] or 0),'venue':fold(r['journal']),'vs':set(fold(r['journal']).split()),'type':r['type'],'src':SOURCES.index(r['source']),**{a:r[a].casefold() for a in ['volume','issue','first_page','last_page','referenced_works_count','cited_by_count']}})
  23  return out
  24 
  25 NAMES=['title_ratio','title_token_sort','title_token_set','title_jaccard','title_containment','title_exact','title_prefix','title_len_ratio','title_min_len','title_max_len','title_missing','author_name_jaccard','author_name_containment','author_tokens_jaccard','author_tokens_containment','author_string_ratio','surname_jaccard','surname_containment','initial_jaccard','author_min_count','author_max_count','author_missing','year_equal','year_diff','venue_ratio','venue_tokens','venue_containment','venue_missing','type_equal','left_source','right_source','embedding_cosine']
  26 for a in ['volume','issue','first_page','last_page']:
  27  NAMES += [a+'_equal',a+'_conflict',a+'_missing']
  28 for a in ['referenced_works_count','cited_by_count']:
  29  NAMES += [a+'_equal',a+'_reldiff',a+'_missing']
  30 
  31 def feature(a,b,emb=0):
  32  t,u=a['t'],b['t']; x,y=a['ts'],b['ts']; al,bl=a['tl'],b['tl']
  33  v=[ratio(t,u),fuzz.token_sort_ratio(t,u)/100 if t and u else 0,fuzz.token_set_ratio(t,u)/100 if t and u else 0,jacc(x,y),contain(x,y),int(t==u and bool(t)),int(bool(t and u) and (t.startswith(u) or u.startswith(t))),min(al,bl)/max(al,bl) if max(al,bl) else 0,min(al,bl),max(al,bl),int(not t or not u),jacc(a['names'],b['names']),contain(a['names'],b['names']),jacc(a['as'],b['as']),contain(a['as'],b['as']),ratio(a['astr'],b['astr']),jacc(a['surnames'],b['surnames']),contain(a['surnames'],b['surnames']),jacc(a['initials'],b['initials']),min(len(a['names']),len(b['names'])),max(len(a['names']),len(b['names'])),int(not a['names'] or not b['names']),int(a['year']==b['year']),min(abs(a['year']-b['year']),5),ratio(a['venue'],b['venue']),jacc(a['vs'],b['vs']),contain(a['vs'],b['vs']),int(not a['venue'] or not b['venue']),int(a['type']==b['type']),a['src'],b['src'],emb]
  34  for k in ['volume','issue','first_page','last_page']:
  35   missing=not a[k] or not b[k]
  36   v += [int(not missing and a[k]==b[k]),int(not missing and a[k]!=b[k]),int(missing)]
  37  for k in ['referenced_works_count','cited_by_count']:
  38   missing=not a[k] or not b[k]
  39   v += [int(not missing and a[k]==b[k]),abs(int(a[k])-int(b[k]))/max(int(a[k]),int(b[k]),1) if not missing else 1,int(missing)]
  40  return v
  41 
  42 def build():
  43  rows,_=load(); prep=prepare(rows); pairs=np.load(WORK/'candidates.npy')
  44  embs=np.concatenate([np.load(WORK/f'emb/{s}.npy') for s in SOURCES]);embs/=np.maximum(np.linalg.norm(embs,axis=1,keepdims=True),1e-8)
  45  X=np.lib.format.open_memmap(WORK/'features.npy.tmp',mode='w+',dtype=np.float32,shape=(len(pairs),len(NAMES)))
  46  for start in range(0,len(pairs),10000):
  47   pp=pairs[start:start+10000]; ee=np.einsum('ij,ij->i',embs[pp[:,0]],embs[pp[:,1]])
  48   for offset,((i,j),e) in enumerate(zip(pp,ee)):X[start+offset]=feature(prep[i],prep[j],float(e))
  49   if start%200000==0:print('Features',start,'/',len(pairs),flush=True)
  50  X.flush();del X
  51  (WORK/'features.npy.tmp').replace(WORK/'features.npy')
  52  (WORK/'feature_names.json').write_text(json.dumps(NAMES))
  53  print('Features complete',len(pairs),len(NAMES),flush=True)
  54 if __name__=='__main__':build()
<<<END FILE work/features.py>>>
<<<FILE work/inspect_pairs.py (32 lines)>>>
   1 """Save interpretable uncertainty samples for review, without reference data."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.insert(0,str(ROOT/'work'))
   6 import csv,json
   7 import numpy as np
   8 from retrieval import load
   9 from features import NAMES
  10 from pipeline import WORK,SUB
  11 
  12 def main():
  13  rows,_=load();pairs=np.load(WORK/'candidates.npy');X=np.load(WORK/'features.npy',mmap_mode='r');scores=np.load(WORK/'scores.npy')
  14  nc={n:i for i,n in enumerate(NAMES)}
  15  membership={r['record_id']:r['cluster_id'] for r in csv.DictReader((SUB/'membership.csv').open())}
  16  pos=np.where(scores>=.8)[0]
  17  sets={
  18   'accepted_weak_title':pos[np.argsort(X[pos,nc['title_ratio']])[:30]],
  19   'high_title_rejected':np.where((scores<.8)&(X[:,nc['title_ratio']]>.94)&(X[:,nc['author_tokens_containment']]>.7))[0][:40],
  20   'missing_title_author_evidence':np.where((X[:,nc['title_missing']]>0)&(X[:,nc['author_tokens_jaccard']]>.9)&(X[:,nc['year_diff']]==0)&(X[:,nc['volume_equal']]>0))[0][:40],
  21  }
  22  out={}
  23  for name,indices in sets.items():
  24   out[name]=[{'left':{k:v for k,v in rows[pairs[i,0]].items() if k!='record_id'},'right':{k:v for k,v in rows[pairs[i,1]].items() if k!='record_id'},'score':float(scores[i]),'same_cluster':membership[rows[pairs[i,0]]['id']]==membership[rows[pairs[i,1]]['id']],'features':{n:float(X[i,j]) for j,n in enumerate(NAMES)}} for i in indices]
  25  (WORK/'review_samples.json').write_text(json.dumps(out,ensure_ascii=False,indent=2))
  26  for name,recs in out.items():
  27   print('\n',name)
  28   for r in recs[:15]:
  29    for side in ['left','right']:
  30     z=r[side];print(z['id'],repr(z['title']),z['authors'],z['publication_year'],z['journal'],z['volume'],z['issue'],z['first_page'],z['last_page'])
  31    print(r['score'],r['same_cluster'])
  32 if __name__=='__main__':main()
<<<END FILE work/inspect_pairs.py>>>
<<<FILE work/pipeline.py (72 lines)>>>
   1 #!/usr/bin/env python3
   2 """Deterministic scholarly-publication integration pipeline."""
   3 import csv
   4 import html
   5 import json
   6 import re
   7 import unicodedata
   8 from collections import Counter, defaultdict
   9 from pathlib import Path
  10 
  11 ROOT = Path(__file__).resolve().parents[1]
  12 SUB = ROOT / 'submission'
  13 WORK = ROOT / 'work'
  14 SOURCES = ['crossref', 'dblp', 'open_alex']
  15 SCHEMA = json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
  16 ATTRS = list(SCHEMA)
  17 MAPS = {
  18  'crossref': ['id','work_type','title_text','contributor_names','issued_year','container_title','volume_id','issue_id','page_first','page_last','reference_total','cited_total'],
  19  'dblp': ['id','entry_type','publication_title','author_list','pub_year','venue_name','volume_no','issue_no','page_start','page_finish',None,None],
  20  'open_alex': ['id','work_kind','display_title','authors_list','year_published','source_name','volume_tag','issue_tag','start_page','end_page','refs_count','citations_count'],
  21 }
  22 TYPES = {'journal-article':'article','proceedings-article':'inproceedings','book-chapter':'book-chapter'}
  23 
  24 def write_csv(path, header, rows):
  25  path.parent.mkdir(parents=True,exist_ok=True)
  26  tmp = path.with_suffix(path.suffix+'.tmp')
  27  with tmp.open('w',newline='') as f:
  28   w=csv.writer(f); w.writerow(header); w.writerows(rows)
  29  tmp.replace(path)
  30 
  31 def clean(v):
  32  if v is None:return ''
  33  s=unicodedata.normalize('NFC',html.unescape(str(v)))
  34  if s.strip().lower() in ('none','null','nan','n/a'):return ''
  35  return re.sub(r'\s+',' ',s).strip()
  36 
  37 def normalize_value(a,v):
  38  if a=='authors':
  39   if not v:return ''
  40   names=[re.sub(r'\s+\d{4}$','',clean(x)) for x in v]
  41   return json.dumps(list(dict.fromkeys(n for n in names if n)),ensure_ascii=False)
  42  s=clean(v)
  43  if a=='type':return TYPES.get(s,s)
  44  if a=='title':
  45   s=re.sub(r'</?(?:jats:)?(?:italic|bold|i|b|p|title|sub|sup)[^>]*>','',s)
  46  if a in ('publication_year','referenced_works_count','cited_by_count') and s:
  47   try:return str(int(float(s)))
  48   except ValueError:return ''
  49  return s
  50 
  51 def normalize():
  52  rows=[]; coverage=[]; profile={}
  53  for src in SOURCES:
  54   raw=[json.loads(l) for l in (ROOT/f'task/input/data/{src}.jsonl').open()]
  55   norm=[{a:normalize_value(a,r.get(c)) if c else '' for a,c in zip(ATTRS,MAPS[src])} for r in raw]
  56   rows.extend((src,r) for r in norm)
  57   write_csv(SUB/f'normalization/{src}.csv',['record_id']+ATTRS,([r['id']]+[r[a] for a in ATTRS] for r in norm))
  58   write_csv(WORK/f'label_input/{src}.csv',ATTRS,([r[a] for a in ATTRS] for r in norm))
  59   profile[src]={k:{'missing':sum(not r.get(k) for r in raw),'types':dict(Counter(type(r.get(k)).__name__ for r in raw))} for k in raw[0]}
  60   for a in ATTRS:
  61    n=sum(bool(r[a]) for r in norm)
  62    valid=sum(bool(r[a]) and (a!='type' or r[a] in SCHEMA['type']['enum']) for r in norm)
  63    coverage.append([src,a,n,valid,n-valid,valid/n if n else ''])
  64  write_csv(SUB/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],([s,c,'papers',a,1] for s in SOURCES for a,c in zip(ATTRS,MAPS[s]) if c))
  65  write_csv(WORK/'taxonomy_coverage.csv',['source','attribute','non_null','canonical','unmapped','canonical_rate'],coverage)
  66  (WORK/'source_profile.json').write_text(json.dumps(profile,indent=2))
  67  (WORK/'taxonomy_plan.json').write_text(json.dumps({'references':'No external taxonomies; inline publication-type enum in target_schema.json','aliases':TYPES,'list_serialization':'JSON arrays','unmapped_policy':'Preserve unknown nonempty types for audit; none observed','text':'HTML entities and NFC, whitespace; remove presentational tags; remove DBLP author disambiguators','missing':'Null and literal None/null/nan/N/A become empty; numeric zero preserved'},indent=2))
  68  print('Normalized',len(rows),'records',flush=True)
  69  return rows
  70 
  71 if __name__=='__main__':
  72  normalize()
<<<END FILE work/pipeline.py>>>
<<<FILE work/rebuild_test/scripts/self_check.py (1232 lines)>>>
   1 #!/usr/bin/env python3
   2 """Gold-free submission contract validator (agent-runnable).
   3 
   4 Checks presence, headers, and internal consistency of submission/ files.
   5 Exit 0 = contract-valid; nonzero = problems (printed). Reads ONLY the
   6 workspace — it cannot and does not check correctness against any gold.
   7 """
   8 
   9 import csv
  10 import json
  11 import re
  12 import os
  13 import sys
  14 from pathlib import Path
  15 
  16 # Optional argv[1] = workspace root: lets the harness run its own pristine
  17 # copy of this script against any workspace (agent usage needs no argument).
  18 # The diagnostic half can be forced on regardless of the workspace marker:
  19 # an arm may be built without diagnostics, but OUR post-run report still
  20 # wants them. It is keyed off an environment variable rather than a CLI
  21 # switch so it is not part of the command surface this script advertises —
  22 # an ablation that withholds advice is not undone by reading --help.
  23 _ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
  24 WORKSPACE = (Path(_ARGS[0]).resolve() if _ARGS
  25              else Path(__file__).resolve().parent.parent)
  26 SUBMISSION = WORKSPACE / "submission"
  27 
  28 REQUIRED = {
  29     "sm_mapping.csv": ["source_dataset", "source_column", "target_dataset",
  30                        "target_column", "score"],
  31     "correspondences.csv": ["id1", "id2", "score"],
  32     "membership.csv": ["record_id", "source", "cluster_id"],
  33     "fused.csv": None,  # header checked separately (needs _id)
  34 }
  35 
  36 
  37 def read_header(path):
  38     with open(path, newline="") as f:
  39         return next(csv.reader(f), [])
  40 
  41 
  42 def _source_id_values():
  43     """Every value of every column of every visible source table — the only
  44     strings a submitted record id may be. (Cheap: sources are small.)"""
  45     values = set()
  46 
  47     def add_scalar(v):
  48         if isinstance(v, (str, int, float)) and not isinstance(v, bool):
  49             s = str(v).strip()
  50             if s:
  51                 values.add(s)
  52 
  53     def add_record(rec):
  54         if isinstance(rec, dict):
  55             for v in rec.values():
  56                 if isinstance(v, list):
  57                     for item in v:
  58                         add_scalar(item)
  59                 else:
  60                     add_scalar(v)
  61 
  62     data_dir = WORKSPACE / "task" / "input" / "data"
  63     for path in sorted(data_dir.glob("*.csv")):
  64         with open(path, newline="") as f:
  65             for row in csv.reader(f):
  66                 values.update(v.strip() for v in row if v and v.strip())
  67     # JSON-source tasks: records are dicts in a list
  68     for path in sorted(data_dir.glob("*.json")):
  69         if path.name.endswith("_metadata.json"):
  70             continue
  71         try:
  72             with open(path) as f:
  73                 blob = json.load(f)
  74         except (json.JSONDecodeError, OSError):
  75             continue
  76         for rec in blob if isinstance(blob, list) else [blob]:
  77             add_record(rec)
  78     for path in sorted(data_dir.glob("*.jsonl")):
  79         with open(path) as f:
  80             for line in f:
  81                 try:
  82                     add_record(json.loads(line))
  83                 except json.JSONDecodeError:
  84                     continue
  85     return values
  86 
  87 
  88 def check_record_ids(problems):
  89     """Submitted ids MUST be native source ids (values that literally appear
  90     in task/input/data). Loader-generated ids (alpha-02945, cluster-00000
  91     style) score ZERO downstream because nothing can join them back to the
  92     sources — this check catches that without any gold."""
  93     membership = SUBMISSION / "membership.csv"
  94     corr = SUBMISSION / "correspondences.csv"
  95     if not membership.is_file():
  96         return
  97     source_values = _source_id_values()
  98 
  99     def sample_unknown(path, columns, n=2000):
 100         unknown, total = [], 0
 101         with open(path, newline="") as f:
 102             for row in csv.DictReader(f):
 103                 for col in columns:
 104                     value = (row.get(col) or "").strip()
 105                     if not value:
 106                         continue
 107                     total += 1
 108                     if value not in source_values:
 109                         unknown.append(value)
 110                 if total >= n:
 111                     break
 112         return unknown, total
 113 
 114     unknown, total = sample_unknown(membership, ["record_id"])
 115     if total and len(unknown) > total * 0.02:
 116         problems.append(
 117             f"membership.csv: {len(unknown)}/{total} sampled record_id values "
 118             f"do not appear in any source table (e.g. {unknown[0]!r}). Use "
 119             f"the NATIVE ids from each source's id column, not "
 120             f"loader-generated ones."
 121         )
 122     if corr.is_file():
 123         unknown, total = sample_unknown(corr, ["id1", "id2"])
 124         if total and len(unknown) > total * 0.02:
 125             problems.append(
 126                 f"correspondences.csv: {len(unknown)}/{total} sampled ids do "
 127                 f"not appear in any source table (e.g. {unknown[0]!r}). Use "
 128                 f"NATIVE source ids."
 129             )
 130 
 131 
 132 _TOKEN = re.compile(r"[a-z0-9]+")
 133 
 134 # Identifying-attribute candidates, best first (target-schema/task-agnostic:
 135 # every MaDI domain names its human-readable key one of these or *name*/*title*)
 136 _IDENTIFYING = ("name", "title", "product_name", "company", "org_name")
 137 
 138 
 139 def _identifying_column(header):
 140     lowered = {c.strip().lower(): c for c in header}
 141     for cand in _IDENTIFYING:
 142         if cand in lowered:
 143             return lowered[cand]
 144     for c in header:
 145         lc = c.strip().lower()
 146         if lc != "_id" and ("name" in lc or "title" in lc):
 147             return c
 148     return None
 149 
 150 
 151 def _member_row_texts(wanted_ids):
 152     """record_id -> list of full-row texts for every source row/record that
 153     contains that id as a value (same literal-value semantics as
 154     check_record_ids; sources are small, one pass)."""
 155     texts = {}
 156 
 157     def scan(scalars):
 158         hits = [s for s in scalars if s in wanted_ids]
 159         if hits:
 160             blob = " ".join(scalars)
 161             for h in hits:
 162                 texts.setdefault(h, []).append(blob)
 163 
 164     data_dir = WORKSPACE / "task" / "input" / "data"
 165     for path in sorted(data_dir.glob("*.csv")):
 166         with open(path, newline="") as f:
 167             for row in csv.reader(f):
 168                 scan([v.strip() for v in row if v and v.strip()])
 169     for path in sorted(data_dir.glob("*.json")):
 170         if path.name.endswith("_metadata.json"):
 171             continue
 172         try:
 173             with open(path) as f:
 174                 blob = json.load(f)
 175         except (json.JSONDecodeError, OSError):
 176             continue
 177         for rec in blob if isinstance(blob, list) else [blob]:
 178             if isinstance(rec, dict):
 179                 scan(_record_scalars(rec))
 180     for path in sorted(data_dir.glob("*.jsonl")):
 181         with open(path) as f:
 182             for line in f:
 183                 try:
 184                     rec = json.loads(line)
 185                 except json.JSONDecodeError:
 186                     continue
 187                 if isinstance(rec, dict):
 188                     scan(_record_scalars(rec))
 189     return texts
 190 
 191 
 192 def _record_scalars(rec):
 193     scalars = []
 194     for v in rec.values():
 195         for item in v if isinstance(v, list) else [v]:
 196             if isinstance(item, (str, int, float)) and not isinstance(item, bool):
 197                 s = str(item).strip()
 198                 if s:
 199                     scalars.append(s)
 200     return scalars
 201 
 202 
 203 def check_fused_membership_alignment(problems, n_sample=20, min_resolved=5):
 204     """Semantic fused<->membership JOIN check (the permutation trap): id-SET
 205     checks pass a fully permuted mapping (every membership cluster_id exists
 206     in fused._id — just carrying another cluster's values). Sample up to
 207     n_sample multi-member clusters, join each fused row to its members'
 208     source records, and require the fused identifying attribute to share
 209     most of its tokens with AT LEAST ONE member record. A single mismatch is
 210     legitimate (fusion may canonicalize); a MAJORITY of mismatches is the
 211     permutation signature and fails the check."""
 212     fused_path = SUBMISSION / "fused.csv"
 213     membership_path = SUBMISSION / "membership.csv"
 214     if not fused_path.is_file() or not membership_path.is_file():
 215         return
 216     members = {}
 217     with open(membership_path, newline="") as f:
 218         for row in csv.DictReader(f):
 219             cid = (row.get("cluster_id") or "").strip()
 220             rid = (row.get("record_id") or "").strip()
 221             if cid and rid:
 222                 members.setdefault(cid, []).append(rid)
 223     multi = sorted(c for c, m in members.items() if len(m) >= 2)
 224     if len(multi) < min_resolved:
 225         return  # too few multi-member clusters to carry a signal
 226     step = max(1, len(multi) // n_sample)
 227     sample = multi[::step][:n_sample]
 228 
 229     with open(fused_path, newline="") as f:
 230         reader = csv.DictReader(f)
 231         column = _identifying_column(reader.fieldnames or [])
 232         if column is None:
 233             return
 234         need = set(sample)
 235         fused_values = {}
 236         for row in reader:
 237             fid = (row.get("_id") or "").strip()
 238             if fid in need:
 239                 fused_values[fid] = (row.get(column) or "").strip()
 240                 need.discard(fid)
 241                 if not need:
 242                     break
 243 
 244     texts = _member_row_texts({r for c in sample for r in members[c]})
 245     resolved, mismatched, example = 0, 0, None
 246     for cid in sample:
 247         fused_tokens = set(_TOKEN.findall(fused_values.get(cid, "").lower()))
 248         member_texts = [t for rid in members[cid] for t in texts.get(rid, ())]
 249         if not fused_tokens or not member_texts:
 250             continue  # unresolvable (empty value / foreign ids) — no signal
 251         resolved += 1
 252         best = max(
 253             len(fused_tokens & set(_TOKEN.findall(t.lower()))) / len(fused_tokens)
 254             for t in member_texts
 255         )
 256         if best < 0.5:
 257             mismatched += 1
 258             example = example or (cid, fused_values[cid])
 259     if resolved >= min_resolved and mismatched >= resolved * 0.5:
 260         problems.append(
 261             f"fused.csv looks PERMUTED against membership.csv: in "
 262             f"{mismatched}/{resolved} sampled multi-member clusters the fused "
 263             f"{column!r} value (e.g. cluster {example[0]!r} -> {example[1]!r}) "
 264             f"shares almost no tokens with ANY of that cluster's member "
 265             f"records in the source tables. This is the signature of "
 266             f"assigning _id positionally (engine/clusterer output order is "
 267             f"NOT your cluster order). Key each fused row BY the cluster_id "
 268             f"it was fused from (or rebuild membership.csv from the fusion "
 269             f"engine's per-row source-id column), then re-run this check."
 270         )
 271 
 272 
 273 def check_cluster_structure(problems, warnings, advice=True):
 274     """Transitive over-merge detector (label-free, structural). A real-world
 275     entity can only appear a handful of times per source, so a cluster far
 276     larger than a small multiple of the source count is chained garbage —
 277     fusion then votes inside wrong groups and every value it picks is
 278     suspect, no matter the resolver. Observed: a 517-record cluster on a
 279     4-source task zeroed fusion while pairwise matching was excellent."""
 280     membership = SUBMISSION / "membership.csv"
 281     if not membership.is_file():
 282         return
 283     sizes: dict = {}
 284     sources: set = set()
 285     with open(membership, newline="") as f:
 286         for row in csv.DictReader(f):
 287             cid = row.get("cluster_id")
 288             if cid:
 289                 sizes[cid] = sizes.get(cid, 0) + 1
 290             if row.get("source"):
 291                 sources.add(row["source"])
 292     if not sizes or not sources:
 293         return
 294     n_sources = len(sources)
 295     biggest = max(sizes.values())
 296     warn_at, fail_at = 5 * n_sources, 25 * n_sources
 297     n_large = sum(1 for s in sizes.values() if s > warn_at)
 298     # Detection is contract, the remedy is knowledge: without advice the
 299     # message states the facts and the consequence, never the method.
 300     tail = _remedy("cluster_structure") or (
 301         "a cluster this large merges records of distinct entities, and "
 302         "every fused value produced from it is suspect")
 303     if biggest > fail_at:
 304         problems.append(
 305             f"membership.csv: largest cluster has {biggest} records across "
 306             f"{n_sources} sources ({n_large} clusters are oversized"
 307             f") — {tail}"
 308         )
 309     elif biggest > warn_at:
 310         warnings.append(
 311             f"membership.csv: largest cluster has {biggest} records across "
 312             f"{n_sources} sources — {tail}"
 313         )
 314 
 315 
 316 # Membership completeness: the submission claims to integrate the given
 317 # sources, so every source record must be accounted for — records absent
 318 # from membership cannot appear in the fused output at all. The threshold
 319 # leaves slack only for malformed rows.
 320 COMPLETENESS_FAIL = 0.98
 321 
 322 
 323 def _source_row_counts():
 324     """Records per visible source table (csv rows / json list entries /
 325     jsonl lines), keyed by file stem — the dataset naming the spec mandates
 326     for membership.csv's source column."""
 327     counts = {}
 328     data_dir = WORKSPACE / "task" / "input" / "data"
 329     for path in sorted(data_dir.glob("*.csv")):
 330         with open(path, newline="") as f:
 331             counts[path.stem] = max(sum(1 for _ in csv.reader(f)) - 1, 0)
 332     for path in sorted(data_dir.glob("*.json")):
 333         if path.name.endswith("_metadata.json"):
 334             continue
 335         try:
 336             with open(path) as f:
 337                 blob = json.load(f)
 338         except (json.JSONDecodeError, OSError):
 339             continue
 340         counts[path.stem] = len(blob) if isinstance(blob, list) else 1
 341     for path in sorted(data_dir.glob("*.jsonl")):
 342         with open(path) as f:
 343             counts[path.stem] = sum(1 for line in f if line.strip())
 344     return counts
 345 
 346 
 347 def check_membership_completeness(problems, warnings):
 348     """EVERY source record must appear in membership — unmatched records as
 349     their own singleton cluster (SUBMISSION_SPEC; refinement skill). Count
 350     distinct record_ids per source label against the source table's rows."""
 351     path = SUBMISSION / "membership.csv"
 352     if not path.is_file():
 353         return
 354     seen = {}
 355     with open(path, newline="") as f:
 356         for row in csv.DictReader(f):
 357             src, rid = row.get("source"), row.get("record_id")
 358             if src is None or rid is None:
 359                 return  # malformed header — reported by the REQUIRED check
 360             seen.setdefault(src, set()).add(rid)
 361     for src, n_rows in sorted(_source_row_counts().items()):
 362         if not n_rows:
 363             continue
 364         if src not in seen:
 365             warnings.append(
 366                 f"membership.csv: source table '{src}' is never referenced "
 367                 f"— dropped entirely, or named differently from its file "
 368                 f"stem (the spec requires stem naming)."
 369             )
 370             continue
 371         coverage = len(seen[src]) / n_rows
 372         if coverage < COMPLETENESS_FAIL:
 373             problems.append(
 374                 f"membership.csv: only {len(seen[src])} of {n_rows} '{src}' "
 375                 f"records appear ({coverage:.1%}) — EVERY source record must "
 376                 f"be in membership, unmatched ones as their own singleton "
 377                 f"cluster (include_singletons=True downstream). Dropped "
 378                 f"records disappear from your fused output entirely."
 379             )
 380         elif coverage < 1.0:
 381             warnings.append(
 382                 f"membership.csv: {n_rows - len(seen[src])} '{src}' "
 383                 f"record(s) missing ({coverage:.1%} covered) — verify the "
 384                 f"drops are deliberate."
 385             )
 386 
 387 
 388 # Same-source over-merge detector: a cluster holding 2+ records from ONE
 389 # source keeps a single fused row, so every extra same-source member is an
 390 # entity that silently disappears from the output — a definitional output
 391 # loss, independent of any scoring. Low rates may be genuine intra-source
 392 # duplicates; high rates almost never are.
 393 
 394 
 395 def _input_dataset_names() -> set:
 396     """Dataset names as they appear in task/input/data (agent-visible)."""
 397     names = set()
 398     data_dir = WORKSPACE / "task" / "input" / "data"
 399     if not data_dir.is_dir():
 400         return names
 401     for path in data_dir.iterdir():
 402         if path.suffix.lower() not in (".csv", ".json", ".jsonl"):
 403             continue
 404         stem = path.stem
 405         if stem.endswith("_metadata"):
 406             continue
 407         names.add(stem)
 408     return names
 409 
 410 
 411 def check_sm_source_names(problems, warnings):
 412     """sm_mapping.source_dataset must name tables that actually exist.
 413 
 414     one archived run mapped every column from 'd1'..'d4' while the task
 415     ships dataset_1..dataset_4. Schema matching is scored by joining on those
 416     names, so the whole stage scored zero while every downstream stage worked
 417     perfectly and nothing else flagged it. Purely a name check against the
 418     agent's own input directory."""
 419     path = SUBMISSION / "sm_mapping.csv"
 420     if not path.is_file():
 421         return
 422     real = _input_dataset_names()
 423     if not real:
 424         return
 425     used = set()
 426     with open(path, newline="") as f:
 427         for row in csv.DictReader(f):
 428             value = (row.get("source_dataset") or "").strip()
 429             if value:
 430                 used.add(value)
 431     if not used:
 432         return
 433     unknown = sorted(used - real)
 434     if not unknown:
 435         return
 436     sample = ", ".join(repr(u) for u in unknown[:5])
 437     detail = (
 438         f"sm_mapping.csv: source_dataset value(s) {sample} do not match any "
 439         f"table in task/input/data ({', '.join(sorted(real))})"
 440     )
 441     if used.isdisjoint(real):
 442         problems.append(
 443             detail + " — NONE of your source_dataset values name a real "
 444             "input table, so this mapping cannot be joined to the data it "
 445             "describes. Use the dataset names exactly as the input files are "
 446             "named, not an alias you introduced while working."
 447         )
 448     else:
 449         warnings.append(detail + " — check these are not typos or aliases.")
 450 
 451 
 452 def _labelled_pairs() -> dict:
 453     """Positive pairs from the agent's OWN label sets, keyed by run dir.
 454     Reads work/adl/runs/*/labels_final.csv — self-made data, nothing else."""
 455     out = {}
 456     root = WORKSPACE / "work" / "adl" / "runs"
 457     if not root.is_dir():
 458         return out
 459     for run in sorted(root.iterdir()):
 460         labels = run / "labels_final.csv"
 461         if not labels.is_file():
 462             continue
 463         positives = set()
 464         try:
 465             with open(labels, newline="") as f:
 466                 for row in csv.DictReader(f):
 467                     if str(row.get("label", "")).strip().upper() in ("TRUE", "1"):
 468                         a, b = str(row.get("id1")), str(row.get("id2"))
 469                         positives.add(tuple(sorted((a, b))))
 470         except OSError:
 471             continue
 472         if positives:
 473             out[run.name] = positives
 474     return out
 475 
 476 
 477 BLOCK_RECALL_FAIL = 0.80
 478 
 479 
 480 CHAIN_SIZE_FACTOR = 3      # cluster size > this x n_sources is chain-shaped
 481 CHAIN_ABS_FLOOR = 8        # ...and at least this many records
 482 CHAIN_RECORD_SHARE_FAIL = 0.05   # share of ALL records sitting in such clusters
 483 
 484 
 485 def check_cluster_chaining(problems, warnings, advice=True):
 486     """Fail on transitive chaining — distinct from legitimate duplication.
 487 
 488     Same-source membership is reported, not gated: whether a source
 489     repeats entities is a property of that source. Chains are a different
 490     animal and always wrong — they merge records that were never pairwise
 491     matched at all."""
 492     path = SUBMISSION / "membership.csv"
 493     if not path.is_file():
 494         return
 495     sizes = {}
 496     sources = set()
 497     with open(path, newline="") as f:
 498         for row in csv.DictReader(f):
 499             cid, src = row.get("cluster_id"), row.get("source")
 500             if cid is None or src is None:
 501                 return
 502             sizes[cid] = sizes.get(cid, 0) + 1
 503             sources.add(src)
 504     if not sizes:
 505         return
 506     n_sources = max(len(sources), 1)
 507     limit = max(CHAIN_SIZE_FACTOR * n_sources, CHAIN_ABS_FLOOR)
 508     chained = {cid: n for cid, n in sizes.items() if n > limit}
 509     n_records = sum(sizes.values())
 510     share = sum(chained.values()) / n_records if n_records else 0.0
 511     if not chained:
 512         return
 513     biggest = sorted(chained.items(), key=lambda kv: -kv[1])[:5]
 514     detail = (
 515         # The exact limit is deliberately not quoted: capping cluster
 516         # size at the limit satisfies the arithmetic without fixing the
 517         # matching that chained them.
 518         f"membership.csv: {len(chained)} cluster(s) hold more records than "
 519         f"{n_sources} sources can contribute to one entity; the largest "
 520         f"are " + ", ".join(f"{c} ({n})" for c, n in biggest)
 521         + f" — together {share:.1%} of all clustered records"
 522     )
 523     guidance = _remedy("cluster_chaining") or (
 524         " — records of distinct entities are grouped together, and every "
 525         "fused value produced from these clusters is unreliable.")
 526     if share > CHAIN_RECORD_SHARE_FAIL:
 527         problems.append(detail + guidance)
 528     else:
 529         warnings.append(detail + guidance)
 530 
 531 
 532 def _load_diagnostics():
 533     """Load the advice half FROM THE WORKSPACE, never from beside this
 534     file.
 535 
 536     The harness runs its own pristine copy of this script against a
 537     workspace, so a plain import would resolve next to the pristine copy
 538     and hand every arm the advice — including the arms defined by not
 539     having it. Presence in the WORKSPACE is the policy, so the same
 540     question gets the same answer whoever runs the check.
 541     """
 542     path = WORKSPACE / "scripts" / "_self_check_diagnostics.py"
 543     if not path.is_file():
 544         return None
 545     try:
 546         import importlib.util as _ilu
 547         spec = _ilu.spec_from_file_location("_self_check_diagnostics", path)
 548         module = _ilu.module_from_spec(spec)
 549         spec.loader.exec_module(module)
 550         return module
 551     except Exception:      # noqa: BLE001 — a broken half is no half
 552         return None
 553 
 554 
 555 _diag = _load_diagnostics()
 556 
 557 
 558 def _bind_diagnostics() -> None:
 559     """Hand the diagnostic half the state and helpers it shares with the
 560     contract half. It holds no copy of its own, so the two can never
 561     disagree about what the workspace is."""
 562     if _diag is None:
 563         return
 564     _diag.bind(WORKSPACE=WORKSPACE, SUBMISSION=SUBMISSION,
 565                _input_dataset_names=_input_dataset_names,
 566                _labelled_pairs=_labelled_pairs,
 567                _membership_hash=_membership_hash,
 568                _target_schema_props=_target_schema_props,
 569                _usable_fusion_eval_exists=_usable_fusion_eval_exists,
 570                inspect_clusters=globals().get("inspect_clusters"))
 571 
 572 
 573 def _remedy(key: str) -> str:
 574     """The sentence saying what to DO about a structural finding, or ""
 575     when this arm ships no advice. The FACTS are reported either way."""
 576     if _diag is None:
 577         return ""
 578     return _diag.REMEDY.get(key, "")
 579 
 580 
 581 def _latest_stamped_row(kind: str, sha_field: str, path_field: str,
 582                         artifact) -> dict | None:
 583     """The newest stamped row that measured THIS artifact. Rows that
 584     scored a work-dir copy or a single pair's predictions do not bind —
 585     per-pair measurement plus concatenation is the normal EM flow, and
 586     binding those would flag every multi-pair run."""
 587     log = WORKSPACE / "work" / "metrics_log.jsonl"
 588     if not log.is_file():
 589         return None
 590     try:
 591         target = Path(artifact).resolve()
 592     except OSError:
 593         return None
 594     latest = None
 595     try:
 596         for line in log.read_text().splitlines():
 597             try:
 598                 row = json.loads(line)
 599             except ValueError:
 600                 continue
 601             if not isinstance(row, dict) or row.get("kind") != kind \
 602                     or not row.get(sha_field) or not row.get(path_field):
 603                 continue
 604             try:
 605                 measured = (WORKSPACE / str(row[path_field])).resolve() \
 606                     if not str(row[path_field]).startswith("/") \
 607                     else Path(str(row[path_field])).resolve()
 608             except OSError:
 609                 continue
 610             if measured != target:
 611                 continue
 612             if latest is None or float(row.get("ts") or 0) >= float(
 613                     latest.get("ts") or 0):
 614                 latest = row
 615     except OSError:
 616         return None
 617     return latest
 618 
 619 
 620 def check_measurement_binding(problems: list) -> None:
 621     """The latest measurement must DESCRIBE the shipped artifact.
 622 
 623     A row without a hash predates the stamping era and is skipped; once a
 624     stamped row exists, an artifact that changed since it was scored is a
 625     contract problem in every arm — the remedy costs seconds and cannot
 626     be satisfied by acknowledgment."""
 627     import hashlib
 628 
 629     for kind, sha_field, path_field, artifact, remedy in (
 630             ("em_self_eval", "pred_sha256", "pred",
 631              SUBMISSION / "correspondences.csv",
 632              "re-run scripts/eval_self.py score against it"),
 633             ("fusion_self_eval", "fused_sha256", "fused",
 634              SUBMISSION / "fused.csv",
 635              "re-run scripts/eval_self.py fusion against it")):
 636         row = _latest_stamped_row(kind, sha_field, path_field, artifact)
 637         if row is None or not artifact.is_file():
 638             continue
 639         try:
 640             shipped = hashlib.sha256(
 641                 artifact.read_bytes()).hexdigest()[:16]
 642         except OSError:
 643             continue
 644         if row[sha_field] != shipped:
 645             problems.append(
 646                 f"{artifact.relative_to(WORKSPACE)} changed since your "
 647                 f"last measurement of it (ledger row ts {row.get('ts')}) "
 648                 f"— the number you would act on describes a file that no "
 649                 f"longer exists. {remedy}, then re-run "
 650                 f"scripts/self_check.py.")
 651 
 652 
 653 def check_rebuild_entrypoint(warnings: list) -> None:
 654     """Contract fact, reported in every arm: acceptance re-executes
 655     work/rebuild.sh against a fresh workspace copy and compares what it
 656     produces to submission/. Missing here is a warning so you hear it
 657     early; at acceptance it is a refusal."""
 658     if not (WORKSPACE / "work" / "rebuild.sh").is_file():
 659         warnings.append(
 660             "work/rebuild.sh not found — the submission contract requires "
 661             "a rebuild entrypoint that regenerates submission/ from your "
 662             "workspace (refs/SUBMISSION_SPEC.md); acceptance re-runs it")
 663 
 664 
 665 def advice_expected() -> bool:
 666     """Whether THIS workspace's arm gets the diagnostic half of this script.
 667 
 668     The checks below split into two kinds. CONTRACT checks answer "is this
 669     submission well-formed" — missing files, bad headers, ids that join
 670     nowhere, records dropped from membership. DIAGNOSTIC checks answer "is
 671     this integration any good" — chained clusters, blocking recall, a
 672     fusion grid left unmeasured — and they carry real method advice in
 673     their text.
 674 
 675     That advice is scaffolding, and a workspace meant to show what gets
 676     worked out unaided must not receive it from the format checker on
 677     every submission update — so it is not shipped there at all.
 678     """
 679     # Presence IS the policy: the advice lives in a module that ships
 680     # only with an arm entitled to it, so there is no branch to read and
 681     # no flag to flip. kit.json still records the arm's intent for the
 682     # archive, and a mismatch between the two would be a build bug.
 683     return _diag is not None
 684 
 685 
 686 def action_log_expected() -> bool:
 687     """Whether THIS workspace's arm was ever told about the action log.
 688 
 689     refs/kit.json is written by the workspace builder. Absent -> True, so
 690     every workspace built before the marker existed keeps its old behaviour.
 691     """
 692     marker = WORKSPACE / "refs" / "kit.json"
 693     if not marker.is_file():
 694         return True
 695     try:
 696         return bool(json.loads(marker.read_text()).get("action_log", True))
 697     except (json.JSONDecodeError, OSError):
 698         return True
 699 
 700 
 701 def check_action_log(warnings):
 702     """SOFT protocol check: warn — never fail — when the
 703     agent's reasoning log is missing or structurally broken. The harness
 704     measures coverage separately; this is the agent-facing nudge.
 705 
 706     Silent for arms that never received the protocol (lean kits): a checker
 707     demanding a file no prompt asked for sends the agent chasing a rule it
 708     was never given — the same reason the brief withholds the broker clause.
 709     """
 710     if not action_log_expected():
 711         return
 712     path = WORKSPACE / "work" / "action_log.jsonl"
 713     if not path.is_file():
 714         warnings.append(
 715             "work/action_log.jsonl missing — the action-log protocol in "
 716             "your system prompt requires one JSON line per semantic action "
 717             "(what + why)")
 718         return
 719     entries, bad = [], 0
 720     with open(path) as f:
 721         for line in f:
 722             if not line.strip():
 723                 continue
 724             try:
 725                 entry = json.loads(line)
 726                 entries.append(entry if isinstance(entry, dict) else bad)
 727             except json.JSONDecodeError:
 728                 bad += 1
 729     if bad:
 730         warnings.append(f"action_log.jsonl: {bad} unparseable line(s)")
 731     missing = sum(1 for e in entries if isinstance(e, dict) and any(
 732         k not in e for k in ("seq", "action_type", "what", "why")))
 733     if missing:
 734         warnings.append(
 735             f"action_log.jsonl: {missing}/{len(entries)} entries lack a "
 736             f"required field (seq, action_type, what, why)")
 737     seqs = [e.get("seq") for e in entries
 738             if isinstance(e, dict) and isinstance(e.get("seq"), int)]
 739     if any(b <= a for a, b in zip(seqs, seqs[1:])):
 740         warnings.append("action_log.jsonl: seq not strictly increasing")
 741 
 742 
 743 def _data_rows(path):
 744     """Row count excluding the header."""
 745     with open(path, newline="") as handle:
 746         return sum(1 for _ in csv.DictReader(handle))
 747 
 748 
 749 def _membership_hash(path):
 750     """Same contract as scripts/fusion_experiments.py membership_hash():
 751     sha256 over sorted 'record_id|source|cluster_id' lines, first 12 hex.
 752     Kept dependency-free here because self_check also runs as a pristine
 753     copy outside the workspace."""
 754     import hashlib
 755 
 756     try:
 757         with open(path, newline="") as f:
 758             lines = sorted(f"{r['record_id']}|{r['source']}|{r['cluster_id']}"
 759                            for r in csv.DictReader(f))
 760     except (OSError, KeyError, TypeError):
 761         return None
 762     return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:12]
 763 
 764 
 765 def _provided_validation_mode() -> str:
 766     """Which official validation data this arm was BUILT with (refs/kit.json,
 767     written by the workspace builder). Absent key -> 'self_made', so every
 768     workspace built before the D4 arms existed keeps its old behaviour."""
 769     marker = WORKSPACE / "refs" / "kit.json"
 770     if not marker.is_file():
 771         return "self_made"
 772     try:
 773         return str(json.loads(marker.read_text())
 774                    .get("provided_validation", "self_made"))
 775     except (json.JSONDecodeError, OSError):
 776         return "self_made"
 777 
 778 
 779 def _usable_fusion_eval_exists():
 780     # Provided-validation arms (D4): the official split ships pre-converted
 781     # and IS the usable eval set — without this, the bake-off requirement
 782     # below would silently switch off in exactly the arms that get the best
 783     # validation data (no broker response ever exists there).
 784     if _provided_validation_mode() in ("fusion", "fusion_em") and (
 785             WORKSPACE / "refs" / "official_fusion_validation.csv").is_file():
 786         return True
 787     responses = WORKSPACE / "work" / "fusion_eval" / "responses"
 788     if not responses.is_dir():
 789         return False
 790     for resp in sorted(responses.glob("*.json")):
 791         try:
 792             payload = json.loads(resp.read_text())
 793         except (OSError, json.JSONDecodeError):
 794             continue
 795         if payload.get("ok") is True and payload.get("n_records", 0) > 0:
 796             return True
 797     return False
 798 
 799 
 800 # An operating point is a DECISION, and it is only defensible against the
 801 # sweep the agent itself ran. A hand-picked cutoff reliably lands far to the
 802 # precision side of that sweep, discarding pairs blocking had already
 803 # surfaced, and re-deriving it from the sweep is one of the largest cheap
 804 # gains available at this stage. Printing the curve does not prevent this, so
 805 # this refuses instead.
 806 
 807 
 808 def check_deliverables_non_empty(problems):
 809     """A header-only deliverable must fail loudly.
 810 
 811     Every other check here degrades to silence on an empty file: the native-id
 812     sampler sees total==0 and skips its threshold, and the fused<->membership
 813     alignment check returns early because it finds too few multi-member
 814     clusters to carry a signal. So a membership.csv containing nothing but its
 815     header passed self_check completely, and the episode submitted very many
 816     fused rows against zero membership rows — scoring died on
 817     'cannot derive fusion anchor' and the run produced no fusion result.
 818     """
 819     for name in ("correspondences.csv", "membership.csv", "fused.csv"):
 820         path = SUBMISSION / name
 821         if path.is_file() and _data_rows(path) == 0:
 822             problems.append(
 823                 f"{name}: header only, no data rows — this scores ZERO. "
 824                 f"Write the file from the artifact you actually produced."
 825             )
 826 
 827     fused_p, memb_p = SUBMISSION / "fused.csv", SUBMISSION / "membership.csv"
 828     if fused_p.is_file() and memb_p.is_file():
 829         n_fused, n_memb = _data_rows(fused_p), _data_rows(memb_p)
 830         # Membership names the members of each cluster, so it can never be
 831         # shorter than the number of clusters. Far fewer rows than fused rows
 832         # means it was written from the wrong object or only partially.
 833         if n_fused and n_memb < n_fused:
 834             problems.append(
 835                 f"membership.csv has {n_memb} rows for {n_fused} fused rows — "
 836                 f"every fused cluster needs at least one membership row "
 837                 f"(singletons included). Rebuild membership from the SAME "
 838                 f"grouping that produced fused.csv."
 839             )
 840 
 841 
 842 def cluster_report():
 843     """Informational cluster-shape report : the enforcement
 844     checks report EXTREMES (largest cluster, duplication rates); nobody ever
 845     handed the agent the size distribution or named which clusters to open.
 846     Evidence, not judgment — this never affects ok/problems."""
 847     path = SUBMISSION / "membership.csv"
 848     if not path.is_file():
 849         return None
 850     sizes: dict[str, int] = {}
 851     cluster_sources: dict[str, set] = {}
 852     per_source: dict[tuple, int] = {}
 853     all_sources: set = set()
 854     with open(path, newline="") as f:
 855         for row in csv.DictReader(f):
 856             cid, src = row.get("cluster_id"), row.get("source")
 857             if cid is None or src is None:
 858                 return None   # malformed header — the REQUIRED check reports it
 859             sizes[cid] = sizes.get(cid, 0) + 1
 860             cluster_sources.setdefault(cid, set()).add(src)
 861             per_source[(cid, src)] = per_source.get((cid, src), 0) + 1
 862             all_sources.add(src)
 863     if not sizes:
 864         return None
 865     n_sources = len(all_sources)
 866     histogram: dict[str, int] = {}
 867     for size in sizes.values():
 868         if size <= 10:
 869             key = str(size)
 870         elif size <= 25:
 871             key = "11-25"
 872         elif size <= 100:
 873             key = "26-100"
 874         else:
 875             key = ">100"
 876         histogram[key] = histogram.get(key, 0) + 1
 877     dup_by_cluster: dict[str, dict] = {}
 878     for (cid, src), count in per_source.items():
 879         if count > 1:
 880             dup_by_cluster.setdefault(cid, {})[src] = count
 881     suspects = [cid for cid in sizes
 882                 if cid in dup_by_cluster or sizes[cid] > n_sources]
 883     suspects.sort(key=lambda cid: (
 884         -max(dup_by_cluster.get(cid, {}).values(), default=1), -sizes[cid]))
 885     dubious = [{"cluster_id": cid, "size": sizes[cid],
 886                 "n_sources": len(cluster_sources[cid]),
 887                 "same_source": dup_by_cluster.get(cid, {})}
 888                for cid in suspects[:5]]
 889     return {
 890         "n_clusters": len(sizes),
 891         "n_sources": n_sources,
 892         "size_histogram": dict(sorted(
 893             histogram.items(), key=lambda kv: (len(kv[0]), kv[0]))),
 894         "max_cluster_size": max(sizes.values()),
 895         "n_clusters_larger_than_n_sources": sum(
 896             1 for s in sizes.values() if s > n_sources),
 897         "n_clusters_with_same_source_duplicates": len(dup_by_cluster),
 898         "dubious_clusters": dubious,
 899         "note": (
 900             "Open the dubious clusters record-by-record (join membership to "
 901             "your source tables) before trusting EM or fusion numbers: an "
 902             "oversized or same-source cluster usually merges DISTINCT "
 903             "entities. Trace the correspondences that connect its members — "
 904             "a high-score wrong match points at matching or the keys "
 905             "feeding it (normalization/blocking); a low-score transitive "
 906             "bridge is refinement's to cut."
 907         ) if dubious else None,
 908     }
 909 
 910 
 911 def _target_schema_props() -> set:
 912     """Declared property names of the target schema (the submission
 913     contract's vocabulary). Empty set when unreadable — checks depending on
 914     it then skip rather than misfire."""
 915     path = WORKSPACE / "task" / "input" / "schemamatching" / "target_schema.json"
 916     try:
 917         schema = json.loads(path.read_text())
 918     except (OSError, ValueError):
 919         return set()
 920     props = schema.get("properties")
 921     if isinstance(props, dict):
 922         return set(props)
 923     items = schema.get("items")
 924     if isinstance(items, dict) and isinstance(items.get("properties"), dict):
 925         return set(items["properties"])
 926     return set()
 927 
 928 
 929 def check_schema_contract(problems, warnings) -> None:
 930     """Mechanical contract checks against the target schema — zero labels.
 931 
 932     A single mis-spelled target name is expensive and invisible: writing
 933     ``release_date`` in sm_mapping.csv while your OWN fused.csv header
 934     correctly spells ``release-date`` costs real schema-matching score,
 935     because the mapping is scored against the schema's names and nothing
 936     else surfaces the typo. Both directions checked:
 937     sm_mapping target columns must be declared schema properties, and every
 938     schema property should appear in the fused.csv header (a missing column
 939     scores zero on that attribute — deliberate omission deserves a warning,
 940     not silence).
 941     """
 942     props = _target_schema_props()
 943     if not props:
 944         return
 945     sm_path = SUBMISSION / "sm_mapping.csv"
 946     if sm_path.is_file():
 947         with open(sm_path, newline="") as f:
 948             targets = {row.get("target_column", "").strip()
 949                        for row in csv.DictReader(f)}
 950         unknown = sorted(t for t in targets if t and t not in props)
 951         if unknown:
 952             problems.append(
 953                 f"sm_mapping.csv: target_column values {unknown} are not "
 954                 f"properties of target_schema.json — the mapping is scored "
 955                 f"against the schema's exact names (check spelling: "
 956                 f"hyphens vs underscores)."
 957             )
 958     fused_path = SUBMISSION / "fused.csv"
 959     if fused_path.is_file():
 960         header = set(read_header(fused_path))
 961         absent = sorted(p for p in props if p not in header)
 962         if absent:
 963             warnings.append(
 964                 f"fused.csv: target-schema attributes {absent} are missing "
 965                 f"from the header — each scores zero for every entity. If "
 966                 f"the sources genuinely carry no such values, note that in "
 967                 f"report.md; otherwise add the column."
 968             )
 969 
 970 
 971 def check_blocking_submitted(problems) -> None:
 972     """blocking/candidates.csv is a required deliverable: without it the
 973     blocking stage cannot be evaluated at all."""
 974     if not (SUBMISSION / "blocking" / "candidates.csv").is_file():
 975         problems.append(
 976             "missing: blocking/candidates.csv — submit your FULL candidate "
 977             "set (header id1,id2); blocking is scored over exactly this file."
 978         )
 979 
 980 
 981 def phase_contract_expected() -> bool:
 982     """Whether this workspace's brief asks for the per-phase files
 983     (normalization/, matching/scored_pairs.csv). Set by the workspace
 984     builder in refs/kit.json; absent means the older four-file contract."""
 985     marker = WORKSPACE / "refs" / "kit.json"
 986     try:
 987         return json.loads(marker.read_text()).get("contract") == "phases-v1"
 988     except (OSError, ValueError, AttributeError):
 989         return False
 990 
 991 
 992 _FLOAT_INT_RE = re.compile(r"^-?\d+\.0+$")
 993 
 994 
 995 def _integer_props() -> set:
 996     """Target-schema properties declared as integers."""
 997     path = WORKSPACE / "task" / "input" / "schemamatching" / "target_schema.json"
 998     try:
 999         schema = json.loads(path.read_text())
1000     except (OSError, ValueError):
1001         return set()
1002     props = schema.get("properties")
1003     if not isinstance(props, dict):
1004         props = (schema.get("items") or {}).get("properties") or {}
1005     out = set()
1006     for name, spec in props.items():
1007         kind = spec.get("type") if isinstance(spec, dict) else None
1008         if kind == "integer" or (isinstance(kind, list) and "integer" in kind):
1009             out.add(name)
1010     return out
1011 
1012 
1013 def check_phase_files(problems) -> None:
1014     """The per-phase files of the phases-v1 contract (refs/SUBMISSION_SPEC.md):
1015     present, with the required header, complete, and never left half-written."""
1016     leftovers = sorted(p.relative_to(SUBMISSION).as_posix()
1017                        for p in SUBMISSION.rglob("*.tmp"))
1018     if leftovers:
1019         problems.append(
1020             f"submission/ holds unfinished temporary files {leftovers[:5]} — "
1021             f"rename each to its final name once it is fully written.")
1022 
1023     props = _target_schema_props()
1024     integers = _integer_props()
1025     source_ids = None
1026     for stem, n_rows in sorted(_source_row_counts().items()):
1027         path = SUBMISSION / "normalization" / f"{stem}.csv"
1028         if not path.is_file():
1029             problems.append(f"missing: normalization/{stem}.csv")
1030             continue
1031         header = [c.strip() for c in read_header(path)]
1032         if not header or header[0] != "record_id":
1033             problems.append(f"normalization/{stem}.csv: first column must be "
1034                             f"record_id (header {header[:4]})")
1035             continue
1036         unknown = sorted(c for c in header[1:] if props and c not in props)
1037         if unknown:
1038             problems.append(f"normalization/{stem}.csv: columns {unknown} are "
1039                             f"not target-schema attributes")
1040         ids, float_ints = set(), set()
1041         with open(path, newline="") as f:
1042             for row in csv.DictReader(f):
1043                 ids.add((row.get("record_id") or "").strip())
1044                 for column, value in row.items():
1045                     if column in integers and value \
1046                             and _FLOAT_INT_RE.match(value.strip()):
1047                         float_ints.add(column)
1048         if n_rows and len(ids - {""}) < n_rows:
1049             problems.append(f"normalization/{stem}.csv: {len(ids - {''})} of "
1050                             f"{n_rows} records — every record of the source "
1051                             f"must have a row")
1052         if source_ids is None:
1053             source_ids = _source_id_values()
1054         foreign = [i for i in ids - {""} if i not in source_ids]
1055         if foreign:
1056             problems.append(f"normalization/{stem}.csv: record_id values "
1057                             f"{sorted(foreign)[:3]} do not appear in the "
1058                             f"source tables — use the source's own ids")
1059         if float_ints:
1060             problems.append(f"normalization/{stem}.csv: integers written with "
1061                             f"a decimal part in {sorted(float_ints)[:5]} — "
1062                             f"write 3, not 3.0 (values compare as strings)")
1063 
1064     path = SUBMISSION / "matching" / "scored_pairs.csv"
1065     if not path.is_file():
1066         problems.append("missing: matching/scored_pairs.csv")
1067     else:
1068         header = [c.strip() for c in read_header(path)]
1069         if header[:4] != ["id1", "id2", "score", "decision"]:
1070             problems.append(f"matching/scored_pairs.csv: header {header[:4]} "
1071                             f"!= required ['id1', 'id2', 'score', 'decision']")
1072         else:
1073             bad = 0
1074             with open(path, newline="") as f:
1075                 for row in csv.DictReader(f):
1076                     bad += (row.get("decision") or "").strip() not in ("0", "1")
1077             if bad:
1078                 problems.append(f"matching/scored_pairs.csv: {bad} rows with a "
1079                                 f"decision other than 0 or 1")
1080 
1081     path = SUBMISSION / "fusion" / "provenance.csv"
1082     if path.is_file():
1083         header = [c.strip() for c in read_header(path)]
1084         if header[:3] != ["_id", "attribute", "record_ids"]:
1085             problems.append(f"fusion/provenance.csv: header {header[:3]} != "
1086                             f"required ['_id', 'attribute', 'record_ids']")
1087 
1088 
1089 def main() -> int:
1090     problems = []
1091     warnings = []
1092     for name, columns in REQUIRED.items():
1093         path = SUBMISSION / name
1094         if not path.is_file():
1095             problems.append(f"missing: {name}")
1096             continue
1097         header = read_header(path)
1098         if columns and [c.strip() for c in header[:len(columns)]] != columns:
1099             problems.append(f"{name}: header {header} != required {columns}")
1100         if name == "fused.csv" and "_id" not in header:
1101             problems.append("fused.csv: no _id column")
1102 
1103     fused = SUBMISSION / "fused.csv"
1104     membership = SUBMISSION / "membership.csv"
1105     if fused.is_file() and membership.is_file():
1106         with open(fused, newline="") as f:
1107             reader = csv.DictReader(f)
1108             fused_ids = {row.get("_id") for row in reader}
1109         member_cluster_ids = set()
1110         orphan = 0
1111         with open(membership, newline="") as f:
1112             for row in csv.DictReader(f):
1113                 cid = row.get("cluster_id")
1114                 member_cluster_ids.add(cid)
1115                 if cid not in fused_ids:
1116                     orphan += 1
1117         if orphan:
1118             problems.append(
1119                 f"membership.csv: {orphan} rows whose cluster_id has no "
1120                 f"matching fused._id"
1121             )
1122         stale = fused_ids - member_cluster_ids - {None}
1123         if stale:
1124             problems.append(
1125                 f"fused.csv: {len(stale)} rows whose _id appears nowhere in "
1126                 f"membership.cluster_id (e.g. {sorted(stale)[:3]}) — stale or "
1127                 f"renumbered fusion output; regenerate membership.csv and "
1128                 f"fused.csv from the SAME final clustering."
1129             )
1130 
1131     advice = advice_expected()
1132 
1133     # Contract: is the submission well-formed and joinable? Always run.
1134     check_deliverables_non_empty(problems)
1135     check_record_ids(problems)
1136     check_fused_membership_alignment(problems)
1137     check_sm_source_names(problems, warnings)
1138     check_membership_completeness(problems, warnings)
1139     check_schema_contract(problems, warnings)
1140     check_blocking_submitted(problems)
1141     if phase_contract_expected():
1142         check_phase_files(problems)
1143 
1144     # Structural over-merge DETECTION is contract, not advice: the
1145     # advice-gated version silently disarmed the tripwire in no-advice
1146     # arms, which then shipped 100-300-record blob clusters with ok:true
1147     # and lost half their entity coverage. The two structural checks run
1148     # in EVERY arm; only their remedy text is knowledge, so the no-advice
1149     # rendering states facts and consequences without the method.
1150     # Diagnostic checks below stay advice-gated: they exist to hand out
1151     # method advice.
1152     check_cluster_structure(problems, warnings, advice=advice)
1153     check_cluster_chaining(problems, warnings, advice=advice)
1154     check_rebuild_entrypoint(warnings)
1155     check_measurement_binding(problems)
1156     if _diag is not None:
1157         _bind_diagnostics()
1158         for check in _diag.CHECKS:
1159             check(problems, warnings)
1160 
1161     # Deliverable coherence: you cannot have matched a pair you never
1162     # blocked — if submitted candidates exist, the submitted correspondences
1163     # must (mostly) be contained in them. Catches truncated/sampled
1164     # candidates files (a 5k-row sample cratered the blocking
1165     # deliverable while matching was fine).
1166     cand_path = SUBMISSION / "blocking" / "candidates.csv"
1167     corr_path = SUBMISSION / "correspondences.csv"
1168     if cand_path.is_file() and corr_path.is_file():
1169         # Only meaningful when the candidates file uses the id1/id2 contract —
1170         # a nonstandard header is a different problem, not "truncated"
1171         # (M4 review: DictReader None-keys made everything look missing).
1172         # Stream the candidate file and keep ONLY the pairs the correspondence
1173         # set asks about. Materializing it (plus its mirror) peaked at 4.7 GB
1174         # on a 367 MB file and was OOM-killed on a 1.4 GB one — and this runs
1175         # at EVERY segment boundary, so the cost is paid many times an episode.
1176         if {"id1", "id2"}.issubset(set(read_header(cand_path))):
1177             with open(corr_path, newline="") as f:
1178                 corr = [(r.get("id1"), r.get("id2")) for r in csv.DictReader(f)]
1179             wanted = {p for p in corr} | {(b, a) for a, b in corr}
1180             cand = set()
1181             with open(cand_path, newline="") as f:
1182                 for r in csv.DictReader(f):
1183                     pair = (r.get("id1"), r.get("id2"))
1184                     if pair in wanted:
1185                         cand.add(pair)
1186         else:
1187             cand = None
1188             with open(corr_path, newline="") as f:
1189                 corr = [(r.get("id1"), r.get("id2")) for r in csv.DictReader(f)]
1190         if cand is not None:
1191             cand |= {(b, a) for a, b in cand}
1192         if cand is not None and corr:
1193             missing = sum(1 for p in corr if p not in cand)
1194             if missing > len(corr) * 0.05:
1195                 problems.append(
1196                     f"blocking/candidates.csv looks truncated: {missing}/"
1197                     f"{len(corr)} correspondences are not in it — export "
1198                     f"your FULL candidate set, not a sample."
1199                 )
1200 
1201     if not (SUBMISSION / "report.md").is_file():
1202         problems.append("missing: report.md")
1203 
1204     if advice:
1205         check_action_log(warnings)
1206     output = {"ok": not problems, "problems": problems,
1207               "warnings": warnings if advice else []}
1208     # cluster_report is evidence rather than advice, but it is evidence about
1209     # integration QUALITY (cluster sizes, co-clustered same-source members) —
1210     # the same diagnosis the checks above spell out, just unlabelled. A
1211     # no-advice arm has to look at its own clusters.
1212     report = cluster_report() if advice else None
1213     if report is not None:
1214         output["cluster_report"] = report   # last: it is by far the largest
1215     print(json.dumps(output, indent=1))
1216     # Plain-text tail. The JSON already carries everything, but this script is
1217     # almost always run through a pipe (`| tail -40`, `| head -60`, `| grep`,
1218     # `| python -c ...`), and a warning sitting in the middle of a long JSON
1219     # object is exactly what those drop. Warnings are the diagnostics that
1220     # cost nothing to act on and everything to miss, so restate them briefly
1221     # where a tail-style pipe will still show them.
1222     # NO extra output on ANY stream. stdout is a machine contract: this is
1223     # commonly invoked as `... 2>&1 | python -c "json.load(sys.stdin)"`, and
1224     # anything printed to EITHER stream then lands inside the JSON and makes
1225     # the parse fail, costing the caller the whole report. The keys below are
1226     # ordered so ok/problems/warnings precede the bulky cluster_report and
1227     # survive a truncating pipe.
1228     return 0 if not problems else 1
1229 
1230 
1231 if __name__ == "__main__":
1232     sys.exit(main())
<<<END FILE work/rebuild_test/scripts/self_check.py>>>
<<<FILE work/rebuild_test/work/report.py (54 lines)>>>
   1 import sys,json,csv
   2 from pathlib import Path
   3 ROOT=Path(__file__).resolve().parents[1]
   4 sys.path.insert(0,str(ROOT/'work'))
   5 from pipeline import SUB,WORK
   6 
   7 def generate():
   8  integration=json.loads((WORK/'integration_stats.json').read_text())
   9  blocking=json.loads((WORK/'blocking_stats.json').read_text())
  10  config=json.loads((WORK/'model_config.json').read_text()) if (WORK/'model_config.json').exists() else None
  11  model=(f"A CatBoost binary classifier ({config['iterations']} trees, depth 5, learning rate 0.035, seed 719) uses 50 bibliographic features. "
  12         f"The labeling service supplied {config['label_coverage']['labels']:,} judgments, including {config['label_coverage']['positives']:,} positives, for all three source pairs. "
  13         f"A reproducible stratified 75/25 split yielded {config['train_n']:,} training and {config['validation_n']:,} validation pairs. "
  14         f"Threshold {config['threshold']:.3f} was selected by validation F1. On these teacher judgments, precision was {config['validation']['precision']:.4f}, recall {config['validation']['recall']:.4f}, and F1 {config['validation']['f1']:.4f}. "
  15         "These are this run's LLM-teacher labels on actively retrieved candidates, not independent benchmark ground truth. Full-table jobs that exited with code -9 returned no labels; memory-bounded retries used about 2,800 randomly sampled left records plus up to 180 sparse-title records, with complementary text/author/embedding right alternatives and 500 random right records. This concentrates labeling on plausible matches and ambiguities; it is not an unbiased population sample. Final blocking and inference still cover all records. No test/evaluation files or external answers were used.\n") if config and config.get('origin')!='self_labeled_anchors' else "Initial deterministic bibliographic matcher: exact/near-exact titles supported by authors, publication year and available issue/page evidence. Teacher-label requests are pending.\n"
  16  if config and config.get('origin')=='self_labeled_anchors':
  17   model=(f"CatBoost ({config['iterations']} trees, depth 6, seed 719) was trained on {config['train_n']:,} self-labeled bibliographic anchor pairs, with {config['training_only_missing_title_augmentations']:,} training-only missing-title augmentations. "
  18          f"A separate {config['validation_n']:,}-pair self-labeled holdout measures only agreement with these anchor judgments, not independent accuracy (precision {config['validation']['precision']:.4f}, recall {config['validation']['recall']:.4f}). "
  19          "Positive anchors require nearly identical informative titles and strong author agreement without conflicting publication metadata; negatives require strong title/author incompatibility, including difficult same-author different-publication examples. "
  20          "The supplied teacher was requested for all three source pairs. Two full-table runs failed with exit -9, and memory-bounded retries were requested. Inspection of available initial teacher seed judgments found negative labels for exact-title/exact-author/same-year conference pairs despite compatible evidence; OpenAlex's generic article classification is not sufficient evidence of a separate journal publication. These judgments were reviewed rather than accepted as independent truth. No completed usable teacher labeling set was used for this revision. "
  21          "Conservative bibliographic evidence rules rescue obvious matches and guard missing-title decisions. Threshold 0.5 is fixed rather than optimized against a hidden evaluator. Source data, self-created labels, model, and all scripts are saved; no benchmark correctness is claimed.\n")
  22  text=f'''# Scholarly publication integration
  23 
  24 ## Entity definition and reproducibility
  25 An entity is one publication in one venue on one occasion, not all versions of a work. All {integration['records']:,} input records are retained, including unmatched singletons. Native IDs are preserved exactly. `work/rebuild.sh` regenerates every submitted data file offline using supplied source records, cached candidate indices/features/embeddings, and the saved matcher; it does not train or call a service. CSVs are atomically replaced. The full candidate/feature construction and training code is also retained in `work/`.
  26 
  27 ## Schema matching
  28 Source metadata and examples identify explicit semantic correspondences. `sm_mapping.csv` maps the native IDs, publication type/title/author list/year/venue, volume/issue, page endpoints and available reference/citation counts. DBLP has no reference or citation counts. Crossref publisher/abstract and OpenAlex topic terms have no target attributes and are not misassigned. Attribute coverage/types are recorded in `work/source_profile.json`. One-to-one field maps are explicit in `work/pipeline.py`.
  29 
  30 ## Normalization
  31 Every source has a complete record-aligned normalization CSV, with the native `record_id` plus all target attributes. Apply NFC, decode HTML entities, collapse whitespace and recognize literal null sentinels. Author lists use JSON, trimmed names, source-order-preserving deduplication and removal of DBLP's non-name four-digit disambiguation suffixes. Presentational title tags are removed. Comparison copies additionally case-fold, fold accents, and tokenize punctuation; display values retain source-supported spelling and punctuation. Numeric scalars are integer strings without `.0`; meaningful zero is not treated as missing. Publication type aliases use the target's inline enum; no external taxonomy is declared. Coverage and policy are saved in `work/taxonomy_coverage.csv` and `work/taxonomy_plan.json`.
  32 
  33 ## Blocking
  34 Union of exact normalized titles; author-name blocks in overlapping adjacent-year windows (blocks over 80 records skipped); venue/volume/nontrivial-first-page keys; bidirectional word/bigram TF-IDF and character 3–4-gram TF-IDF top 8 retrieval; and bidirectional 256-dimensional title/author/venue/year embedding top 12 retrieval (cosine at least 0.45). Sparse text thresholds are 0.18 and 0.27, respectively. Null keys are omitted; exact-title and locator blocks above 150 records are skipped. Embeddings came from the explicitly supplied embeddings endpoint and are cached; GPU availability was checked before GPU retrieval.
  35 
  36 The complete deduplicated candidate set has {blocking['total']:,} pairs versus {blocking['all_possible']:,} possible cross-source pairs (reduction {1-blocking['total']/blocking['all_possible']:.6%}). Source-pair counts: `{json.dumps(blocking['source_pairs'],sort_keys=True)}`. Generator contributions, per-source zero-candidate counts and degree quantiles are in `work/blocking_stats.json`. This is not measured pair completeness; independent matching truth is unavailable.
  37 
  38 ## Entity matching
  39 {model}
  40 Features include title edit/token/exact/prefix/length evidence, full-name/token/surname/initial author overlap, year distance, venue similarity, source/type compatibility, volume/issue/page agreement and conflicts, reference/citation count differences, missingness, and embedding cosine. Missing evidence is never encoded as equality. Every candidate's pre-clustering score and binary decision is exported. Source-evidence review specifically checked that CluHTM and CluWords, the Thermorph paper and its separate demonstration, distinct shallow-water group-classification articles in volumes 89 and 90, and Requet's 2019 conference and 2020 journal publications remain in separate entities. These reviews are our judgments, not external test labels. Inspectable feature matrices, labeling splits and feature importance are saved in `work/` when the trained matcher is present.
  41 
  42 ## Refinement and clustering
  43 Rank positive edges by score plus small publication-coordinate agreement bonuses (volume +0.004, issue +0.002, page endpoints +0.004 each) and conflict penalties (volume -0.008, issue -0.002, page endpoints -0.004 each), with stable deterministic tie-breaks. The exported score remains the pre-clustering match score. Union only components with disjoint source sets, keeping at most one record per library in an entity. This conservative publication-level constraint prevents a weak bridge from merging multiple publications; it may split genuine within-library duplicates. Keep cycle-closing positive edges in the same valid component. Reject {integration['source_conflict_edges_rejected']:,} positive edges that would violate the source constraint. `correspondences.csv` contains only accepted scored edges, not generated transitive closure. There are {integration['accepted_edges']:,} accepted edges and {integration['entities']:,} entities. Cluster-size counts: `{json.dumps(integration['cluster_size'],sort_keys=True)}`. No entity has more than three members.
  44 
  45 ## Fusion
  46 Resolve only from actual normalized members. Prefer a sufficiently complete plain member title (at least 60% of the longest member's tag-stripped content length) over a visibly truncated acronym/prefix or one still containing raw MathML/XML markup; this does not manufacture new title text. Vote on equivalent values (comparison-folded title/venue); ignore missing values. Deterministic unresolved ties prefer Crossref, then OpenAlex, then DBLP rather than assuming an independently measured source-accuracy hierarchy. Publication type uses Crossref/DBLP when present because OpenAlex labels many conference papers as articles. Prefer an in-schema publication year when available. Counts are never averaged; prefer a nonzero reported count over a conflicting zero, then vote/tie-break. Citation-count ties specifically prefer OpenAlex's broad citation index; reference-count ties prefer Crossref's deposited bibliography count. As a diagnostic on the initial high-confidence matched subset, OpenAlex reported a higher citation count in 81.4% of 50,061 cross-library groups, while reference-count differences had median OpenAlex minus Crossref of -1. This motivates field-specific coverage preferences but does not establish numeric accuracy. Author lists first vote on equivalent surname/initial list signatures (so an affiliation mistakenly parsed as extra authors does not defeat agreement between libraries), then break ties by source-list completeness. Compatible initial forms are expanded from member evidence without unioning unrelated author lists or reusing an expanded name for two authors. Every chosen cell has member provenance. Integrated `id` contains the sorted native member IDs separated by `|`; `_id` is the stable cluster identifier. Source-supported article locators are preserved rather than incorrectly interpreted as page counts.
  47 
  48 Attribute disagreement counts across clusters: `{json.dumps(integration['attribute_disagreement_clusters'],sort_keys=True)}`. Fused missing-value counts: `{json.dumps(integration['missing_fused'],sort_keys=True)}`. These are coverage/conflict diagnostics, not fusion accuracy.
  49 
  50 ## Validation and limitations
  51 Run `python scripts/self_check.py` for format/native-ID/join checks. Additional local audits check full source coverage, unique memberships, candidate/correspondence containment, accepted-edge consistency, cluster source exclusivity and value provenance. No benchmark evaluator or judged fusion values are available. Truncated or generic titles, missing authors, transliterations and genuine republications remain difficult. Adjacent online/print publication-year differences are allowed in evidence; year alone never establishes identity. Citation snapshots differ by library. Numeric article identifiers are retained as locators rather than treated as ordinary page counts. Rare source values violating target regular expressions, nonpositive pages, or scalar bounds are excluded during fusion rather than replaced with fabricated values; the normalization files retain the source evidence.
  52 '''
  53  tmp=SUB/'report.md.tmp';tmp.write_text(text);tmp.replace(SUB/'report.md')
  54 if __name__=='__main__':generate()
<<<END FILE work/rebuild_test/work/report.py>>>
<<<FILE work/rebuild_test/work/resolve.py (161 lines)>>>
   1 """Offline scoring, constrained clustering, and provenance-preserving fusion."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.append(str(ROOT/'work/pylibs'))
   6 sys.path.insert(0,str(ROOT/'work'))
   7 import csv,json,re
   8 from collections import Counter,defaultdict
   9 import numpy as np
  10 from pipeline import ATTRS,SCHEMA,SUB,WORK,SOURCES,write_csv
  11 from retrieval import load,fold
  12 from features import NAMES
  13 
  14 def baseline(X):
  15  c={n:X[:,i] for i,n in enumerate(NAMES)}
  16  t=c['title_ratio'];auth=c['author_tokens_jaccard']; ac=c['author_tokens_containment'];year=c['year_diff']
  17  strong=(t>.94)&((auth>.25)|(c['author_missing']>0))&(c['title_min_len']>25)&(year<=1)
  18  exact=(c['title_exact']>0)&(c['title_min_len']>20)&(year<=1)
  19  fuzzy=(t>.82)&(auth>.65)&(year<=1)
  20  truncated=(c['title_containment']>.94)&(ac>.8)&(auth>.4)&(c['title_min_len']>=12)&(year<=1)
  21  missing=(c['title_min_len']<12)&(auth>.9)&(c['author_min_count']>=2)&(year==0)&(c['volume_equal']>0)&((c['issue_equal']>0)|(c['first_page_equal']>0))
  22  p=np.minimum(.48,.1+.25*t+.1*auth)
  23  p=np.where(truncated,.88+.06*t,p)
  24  p=np.where(fuzzy,.91+.05*t,p)
  25  p=np.where(strong,.96+.025*t,p)
  26  p=np.where(exact,.985+.01*auth,p)
  27  p=np.where(missing,.9,p)
  28  return p.astype(np.float32)
  29 
  30 def score():
  31  X=np.load(WORK/'features.npy',mmap_mode='r')
  32  model_path=WORK/'matcher.cbm'
  33  if model_path.exists():
  34   from catboost import CatBoostClassifier
  35   model=CatBoostClassifier();model.load_model(str(model_path))
  36   p=np.empty(len(X),dtype=np.float32)
  37   for start in range(0,len(X),100000):p[start:start+100000]=model.predict_proba(X[start:start+100000],thread_count=8)[:,1]
  38   config=json.loads((WORK/'model_config.json').read_text());threshold=config['threshold']
  39   if config.get('origin')=='self_labeled_anchors':
  40    c={name:X[:,i] for i,name in enumerate(NAMES)}
  41    p=np.maximum(p,baseline(X))
  42    # Online/print year gaps can exceed one year when the publication coordinates agree.
  43    year_rescue=(c['title_ratio']>.97)&(c['author_tokens_jaccard']>.35)&(c['volume_equal']>0)&(c['first_page_equal']>0)&(c['year_diff']<=2)
  44    short_rescue=(c['title_exact']>0)&(c['title_min_len']>=8)&(c['author_tokens_jaccard']>.45)&(c['year_diff']<=1)
  45    p=np.where(year_rescue|short_rescue,np.maximum(p,.97),p)
  46    sparse=c['title_min_len']<8
  47    sparse_ok=(c['author_tokens_jaccard']>.85)&(c['author_name_containment']>.8)&(c['year_diff']<=1)&(c['volume_equal']>0)&(c['issue_conflict']==0)&(((c['venue_missing']==0)&(c['venue_ratio']>.4))|((c['first_page_equal']>0)&(c['last_page_equal']>0)))
  48    # Exact short titles remain useful with strong publication-coordinate evidence.
  49    sparse_exact=(c['title_exact']>0)&(c['author_tokens_jaccard']>.35)&(c['year_diff']<=1)&(((c['volume_equal']>0)&(c['last_page_equal']>0))|((c['title_min_len']>=3)&(c['author_name_containment']>.5)&(c['author_min_count']>=2)))
  50    p=np.where(sparse&~(sparse_ok|sparse_exact),np.minimum(p,.49),p)
  51    misleading_short_title=(c['title_min_len']>=3)&(c['title_min_len']<25)&(c['title_len_ratio']<.65)&(c['title_prefix']==0)&(c['title_ratio']<.85)&~((c['volume_equal']>0)&(c['first_page_equal']>0)&(c['last_page_equal']>0))
  52    p=np.where(misleading_short_title,np.minimum(p,.49),p)
  53    publication_conflict=((c['volume_conflict']>0)&(c['first_page_conflict']>0)&(c['venue_ratio']>.7))|((c['issue_conflict']>0)&(c['first_page_conflict']>0)&(c['last_page_conflict']>0)&(c['venue_ratio']>.8))|((c['volume_conflict']>0)&(c['venue_ratio']>.4)&(c['title_ratio']<.97))
  54    year_unsupported=(c['year_diff']>1)&~((c['volume_equal']>0)&((c['first_page_equal']>0)|(c['venue_ratio']>.6)))
  55    unrelated=(c['title_min_len']>=15)&(c['title_ratio']<.45)&(c['title_containment']<.5)
  56    p=np.where(publication_conflict|year_unsupported|unrelated,np.minimum(p,.49),p)
  57  else:p=baseline(X);threshold=.8
  58  np.save(WORK/'scores.npy',p)
  59  return p,threshold
  60 
  61 def attr_key(a,v):
  62  if a in ('title','journal'):return fold(v.rstrip('.'))
  63  if a=='authors':return tuple(sorted(fold(n) for n in json.loads(v)))
  64  return v
  65 
  66 PRIORITY={'crossref':0,'open_alex':1,'dblp':2}
  67 def select(a,members):
  68  vals=[(r[a],r) for r in members if r[a]!='']
  69  spec=SCHEMA[a]
  70  if 'pattern' in spec:vals=[(v,r) for v,r in vals if re.fullmatch(spec['pattern'],v)]
  71  if spec['type']=='integer':vals=[(v,r) for v,r in vals if spec.get('minimum',0)<=int(v)<=spec.get('maximum',float('inf'))]
  72  if a in ('first_page','last_page'):vals=[(v,r) for v,r in vals if not v.isdigit() or int(v)>0]
  73  if not vals:return '',[]
  74  if a=='id':return '|'.join(sorted(r['id'] for r in members)),[r['id'] for r in members]
  75  if a=='authors':
  76   lists=[(json.loads(v),r) for v,r in vals]
  77   def author_signature(names):
  78    return tuple(sorted((t[-1],t[0][0]) for name in names if (t:=fold(name).split())))
  79   votes=Counter(author_signature(names) for names,r in lists)
  80   base,br=max(lists,key=lambda z:(votes[author_signature(z[0])],len(z[0]),sum(len(fold(n)) for n in z[0]),-PRIORITY[z[1]['source']]))
  81   chosen=[];used=[]
  82   for name in base:
  83    toks=fold(name).split(); candidates=[]
  84    for names,r in lists:
  85     for n in names:
  86      nt=fold(n).split()
  87      if toks and nt and toks[-1]==nt[-1] and toks[0][0]==nt[0][0]:
  88       # Compatible initials may be expanded, but conflicting full names cannot.
  89       if all(x==y or (min(len(x),len(y))==1 and x[0]==y[0]) for x,y in zip(toks[:-1],nt[:-1])):
  90        candidates.append((n,r))
  91    candidates=[(n,r) for n,r in candidates if n not in chosen]
  92    if candidates:
  93     n,r=max(candidates,key=lambda z:(len(fold(z[0])), -PRIORITY[z[1]['source']]))
  94     chosen.append(n);used.append(r['id'])
  95    else:chosen.append(name);used.append(br['id'])
  96   return json.dumps(list(dict.fromkeys(chosen)),ensure_ascii=False),sorted(set(used))
  97  if a=='title':
  98   content_length=max(len(re.sub(r'</?[A-Za-z][^>]*>','',v)) for v,r in vals)
  99   plain=[(v,r) for v,r in vals if not re.search(r'</?[A-Za-z][^>]*>',v) and len(v)>=.6*content_length]
 100   if plain:vals=plain
 101  if a=='type':
 102   # OpenAlex's article includes proceedings, unlike the two bibliographic types.
 103   specific=[(v,r) for v,r in vals if r['source']!='open_alex']
 104   if specific:vals=specific
 105  if a=='publication_year':
 106   valid=[(v,r) for v,r in vals if 2018<=int(v)<=2020]
 107   if valid:vals=valid
 108  if a in ('referenced_works_count','cited_by_count') and any(int(v)>0 for v,r in vals):
 109   vals=[(v,r) for v,r in vals if int(v)>0]
 110  counts=Counter(attr_key(a,v) for v,r in vals)
 111  # Agreement first, then a fixed, explicit source tie-break; no invented averaging.
 112  priorities={'open_alex':0,'crossref':1,'dblp':2} if a=='cited_by_count' else PRIORITY
 113  v,r=max(vals,key=lambda z:(counts[attr_key(a,z[0])],-priorities[z[1]['source']]))
 114  return v,[rr['id'] for vv,rr in vals if attr_key(a,vv)==attr_key(a,v)]
 115 
 116 def produce(p=None,threshold=None):
 117  rows,_=load();n=len(rows);pairs=np.load(WORK/'candidates.npy')
 118  if p is None:p,threshold=score()
 119  decisions=p>=threshold
 120  write_csv(SUB/'blocking/candidates.csv',['id1','id2'],((rows[i]['id'],rows[j]['id']) for i,j in pairs))
 121  write_csv(SUB/'matching/scored_pairs.csv',['id1','id2','score','decision'],((rows[i]['id'],rows[j]['id'],f'{float(s):.7f}',int(d)) for (i,j),s,d in zip(pairs,p,decisions)))
 122  parent=list(range(n)); masks=[1<<SOURCES.index(r['source']) for r in rows]
 123  def find(i):
 124   while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 125   return i
 126  accepted=[];rejected=[]
 127  idx=np.where(decisions)[0]
 128  evidence=np.load(WORK/'features.npy',mmap_mode='r')
 129  rank=p[idx].copy()
 130  for field,weight in [('volume_equal',.004),('issue_equal',.002),('first_page_equal',.004),('last_page_equal',.004),('volume_conflict',-.008),('issue_conflict',-.002),('first_page_conflict',-.004),('last_page_conflict',-.004)]:rank+=weight*evidence[idx,NAMES.index(field)]
 131  idx=idx[np.argsort(-rank,kind='stable')]
 132  for k in idx:
 133   i,j=map(int,pairs[k]);a,b=find(i),find(j)
 134   if a==b:accepted.append(k);continue
 135   if masks[a]&masks[b]:rejected.append(k);continue
 136   if a>b:a,b=b,a
 137   parent[b]=a;masks[a]|=masks[b];accepted.append(k)
 138  groups=defaultdict(list)
 139  for i,r in enumerate(rows):groups[find(i)].append(r)
 140  write_csv(SUB/'correspondences.csv',['id1','id2','score'],((rows[pairs[k,0]]['id'],rows[pairs[k,1]]['id'],f'{float(p[k]):.7f}') for k in sorted(accepted)))
 141  fused=[];membership=[];provenance=[];conflicts=Counter()
 142  for root,members in groups.items():
 143   cid='pub-'+min(r['id'] for r in members)
 144   record=[]
 145   for a in ATTRS:
 146    value,ids=select(a,members);record.append(value)
 147    if value:provenance.append((cid,a,'|'.join(ids)))
 148    if len({attr_key(a,r[a]) for r in members if r[a]})>1:conflicts[a]+=1
 149   first,last=record[ATTRS.index('first_page')],record[ATTRS.index('last_page')]
 150   if first.isdigit() and last.isdigit() and int(last)<int(first):
 151    record[ATTRS.index('last_page')]=''
 152    provenance=[p for p in provenance if p[:2]!=(cid,'last_page')]
 153   fused.append([cid]+record)
 154   membership.extend((r['id'],r['source'],cid) for r in members)
 155  write_csv(SUB/'membership.csv',['record_id','source','cluster_id'],membership)
 156  write_csv(SUB/'fused.csv',['_id']+ATTRS,fused)
 157  write_csv(SUB/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 158  stats={'records':n,'entities':len(groups),'candidate_pairs':len(pairs),'matcher_positive':int(decisions.sum()),'accepted_edges':len(accepted),'source_conflict_edges_rejected':len(rejected),'cluster_size':dict(Counter(len(m) for m in groups.values())),'attribute_disagreement_clusters':dict(conflicts),'threshold':threshold,'missing_fused':{a:sum(not r[i+1] for r in fused) for i,a in enumerate(ATTRS)}}
 159  (WORK/'integration_stats.json').write_text(json.dumps(stats,indent=2))
 160  print(json.dumps(stats,indent=2),flush=True)
 161 if __name__=='__main__':produce()
<<<END FILE work/rebuild_test/work/resolve.py>>>
<<<FILE work/rebuild_test/work/retrieval.py (91 lines)>>>
   1 """Complementary candidate generators, cached offline for deterministic rebuilds."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.append(str(ROOT/'work/pylibs'))
   6 sys.path.insert(0,str(ROOT/'work'))
   7 import csv,json,re,unicodedata
   8 from collections import defaultdict,Counter
   9 import numpy as np
  10 from pipeline import SOURCES,WORK,SUB,write_csv
  11 
  12 def fold(s):
  13  s=unicodedata.normalize('NFKD',s.casefold())
  14  s=''.join(c for c in s if not unicodedata.combining(c))
  15  return ' '.join(re.findall(r'[^\W_]+',s))
  16 
  17 def load():
  18  rows=[]; offsets={}
  19  for s in SOURCES:
  20   offsets[s]=len(rows)
  21   with (SUB/f'normalization/{s}.csv').open() as f:
  22    for r in csv.DictReader(f):r['source']=s;rows.append(r)
  23  return rows,offsets
  24 
  25 def build():
  26  from sklearn.feature_extraction.text import TfidfVectorizer
  27  from sparse_dot_topn import sp_matmul_topn
  28  import torch
  29  rows,offsets=load(); n=len(rows)
  30  texts=[fold(r['title']) for r in rows]
  31  spans={s:(offsets[s],offsets[SOURCES[i+1]] if i+1<len(SOURCES) else n) for i,s in enumerate(SOURCES)}
  32  pairs=set(); stats={}
  33  def add(i,j):
  34   if i>j:i,j=j,i
  35   if rows[i]['source']!=rows[j]['source']:pairs.add(i*n+j)
  36  def keypass(name,keyfunc,maxblock=150):
  37   before=len(pairs);blocks=defaultdict(list)
  38   for i,r in enumerate(rows):
  39    keys=keyfunc(r)
  40    for key in keys:
  41     if key:blocks[key].append(i)
  42   for ids in blocks.values():
  43    if len(ids)>maxblock:continue
  44    for x,i in enumerate(ids):
  45     for j in ids[x+1:]:add(i,j)
  46   stats[name]={'unique_additions':len(pairs)-before,'largest_block':max(map(len,blocks.values()),default=0)}
  47  keypass('exact_title',lambda r:[fold(r['title'])] if len(fold(r['title']))>=8 else [])
  48  keypass('author_name_near_year',lambda r:[(fold(a),y) for a in json.loads(r['authors'] or '[]') if len(fold(a))>=7 for y in (int(r['publication_year']),int(r['publication_year'])+1)],80)
  49  keypass('venue_volume_page',lambda r:[(fold(r['journal']),r['volume'],r['first_page'])] if r['journal'] and r['volume'] and r['first_page'] not in ('','1') else [])
  50  for mode in ['word','char']:
  51   before=len(pairs)
  52   vec=TfidfVectorizer(analyzer='word' if mode=='word' else 'char_wb',ngram_range=(1,2) if mode=='word' else (3,4),min_df=2,max_df=.2,max_features=250000,dtype=np.float32)
  53   mat=vec.fit_transform(texts).tocsr()
  54   for ai,a in enumerate(SOURCES):
  55    aa,ab=spans[a]
  56    for b in SOURCES[ai+1:]:
  57     ba,bb=spans[b]
  58     for x,y in [(a,b),(b,a)]:
  59      xa,xb=spans[x];ya,yb=spans[y]
  60      z=sp_matmul_topn(mat[xa:xb],mat[ya:yb].T.tocsr(),top_n=8,threshold=.18 if mode=='word' else .27,sort=True,n_threads=8).tocoo()
  61      vals=(z.row.astype(np.int64)+xa)*n+z.col.astype(np.int64)+ya
  62      for v in vals:
  63       i,j=divmod(int(v),n);add(i,j)
  64   stats[mode]={'unique_additions':len(pairs)-before}
  65   print(mode,len(pairs),flush=True)
  66  device='cuda' if torch.cuda.is_available() else 'cpu'
  67  emb={s:np.load(WORK/f'emb/{s}.npy').astype(np.float32) for s in SOURCES}
  68  for s in emb:emb[s]/=np.maximum(np.linalg.norm(emb[s],axis=1,keepdims=True),1e-8)
  69  before=len(pairs)
  70  with torch.inference_mode():
  71   tensors={s:torch.tensor(v,device=device) for s,v in emb.items()}
  72   for a in SOURCES:
  73    for b in SOURCES:
  74     if a==b:continue
  75     for start in range(0,len(emb[a]),1024):
  76      vals,inds=torch.topk(tensors[a][start:start+1024]@tensors[b].T,k=12,dim=1)
  77      vals=vals.cpu().numpy();inds=inds.cpu().numpy()
  78      for ii,jj in zip(*np.where(vals>=.45)):
  79       add(offsets[a]+start+int(ii),offsets[b]+int(inds[ii,jj]))
  80  stats['embedding']={'unique_additions':len(pairs)-before,'device':device}
  81  keys=np.array(sorted(pairs),dtype=np.int64)
  82  ij=np.stack([keys//n,keys%n],axis=1).astype(np.int32)
  83  np.save(WORK/'candidates.npy',ij)
  84  write_csv(SUB/'blocking/candidates.csv',['id1','id2'],((rows[i]['id'],rows[j]['id']) for i,j in ij))
  85  counts=np.bincount(ij.ravel(),minlength=n)
  86  stats['total']=len(ij);stats['all_possible']=sum((spans[a][1]-spans[a][0])*(spans[b][1]-spans[b][0]) for ai,a in enumerate(SOURCES) for b in SOURCES[ai+1:])
  87  stats['source_pairs']=dict(Counter(rows[i]['source']+'__'+rows[j]['source'] for i,j in ij))
  88  stats['per_source']={s:{'zero_candidate':int((counts[lo:hi]==0).sum()),'quantiles':np.quantile(counts[lo:hi],[0,.25,.5,.9,.99,1]).tolist()} for s,(lo,hi) in spans.items()}
  89  (WORK/'blocking_stats.json').write_text(json.dumps(stats,indent=2))
  90  print(json.dumps(stats,indent=2),flush=True)
  91 if __name__=='__main__':build()
<<<END FILE work/rebuild_test/work/retrieval.py>>>
<<<FILE work/request_labels.py (15 lines)>>>
   1 import subprocess,time
   2 from pathlib import Path
   3 from concurrent.futures import ThreadPoolExecutor
   4 import json
   5 ROOT=Path(__file__).resolve().parents[1]
   6 PY='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
   7 fields=['id','type','title','authors','publication_year','journal','volume','issue','first_page','last_page','referenced_works_count','cited_by_count']
   8 sm=json.dumps({x:x for x in fields})
   9 def run(pair):
  10  a,b=pair
  11  while not all((ROOT/f'work/emb/{x}.npy').exists() for x in pair):time.sleep(10)
  12  cmd=[PY,'-I',str(ROOT/'scripts/adl_label.py'),'--left-csv',f'work/label_input/{a}.csv','--right-csv',f'work/label_input/{b}.csv','--embeddings-dir','work/emb','--left-emb',a+'.npy','--right-emb',b+'.npy','--left-schema-map',sm,'--right-schema-map',sm,'--target-size','1000','--target-positives','300','--faiss-k','25','--seed-size','100','--seed-positives','20','--run-name',a+'_'+b]
  13  with (ROOT/f'work/labels_{a}_{b}.log').open('w') as f:
  14   return subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT).returncode
  15 with ThreadPoolExecutor(3) as ex:print(list(ex.map(run,[('dblp','crossref'),('dblp','open_alex'),('open_alex','crossref')])))
<<<END FILE work/request_labels.py>>>
<<<FILE work/small_labels.py (59 lines)>>>
   1 """Memory-bounded teacher requests drawn solely from this run's source records."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.insert(0,str(ROOT/'work'))
   6 import subprocess,json,csv
   7 from concurrent.futures import ThreadPoolExecutor
   8 import numpy as np
   9 from retrieval import load
  10 from pipeline import SOURCES,WORK,ATTRS,write_csv
  11 
  12 rows,offsets=load();pairs=np.load(WORK/'candidates.npy');X=np.load(WORK/'features.npy',mmap_mode='r')
  13 from features import NAMES
  14 nc={n:i for i,n in enumerate(NAMES)}
  15 sm=json.dumps({a:a for a in ATTRS})
  16 PY='/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
  17 
  18 def prepare(a,b):
  19  seed=719+SOURCES.index(a)*10+SOURCES.index(b);rng=np.random.default_rng(seed)
  20  ai=np.array([i for i,r in enumerate(rows) if r['source']==a]);bi=np.array([i for i,r in enumerate(rows) if r['source']==b])
  21  sparse=np.array([i for i in ai if len(rows[i]['title'])<20])
  22  chosen=np.unique(np.concatenate([rng.choice(ai,min(2800,len(ai)),replace=False),rng.choice(sparse,min(180,len(sparse)),replace=False)]))
  23  mask=((np.isin(pairs[:,0],chosen)) & np.isin(pairs[:,1],bi)) | ((np.isin(pairs[:,1],chosen)) & np.isin(pairs[:,0],bi))
  24  idx=np.where(mask)[0]
  25  # Include complementary textual and embedding alternatives, not only easy matches.
  26  quality=X[idx,nc['title_ratio']]+.3*X[idx,nc['author_tokens_jaccard']]+.2*X[idx,nc['volume_equal']]
  27  embquality=X[idx,nc['embedding_cosine']]
  28  byleft={int(i):[] for i in chosen}
  29  for k in idx:
  30   i,j=map(int,pairs[k]);left=i if i in byleft else j;right=j if left==i else i
  31   byleft[left].append((int(k),right))
  32  qmap={int(k):(float(q),float(e)) for k,q,e in zip(idx,quality,embquality)}
  33  rightset=set()
  34  for alts in byleft.values():
  35   rightset.update(j for k,j in sorted(alts,key=lambda z:-qmap[z[0]][0])[:3])
  36   rightset.update(j for k,j in sorted(alts,key=lambda z:-qmap[z[0]][1])[:2])
  37  rightset.update(map(int,rng.choice(bi,500,replace=False)))
  38  right=np.array(sorted(rightset));name=a+'_'+b+'_small'
  39  outdir=WORK/'small_label_input';outdir.mkdir(exist_ok=True)
  40  for side,src,indices in [('left',a,chosen),('right',b,right)]:
  41   write_csv(outdir/f'{name}_{side}.csv',ATTRS,([rows[i][c] for c in ATTRS] for i in indices))
  42   em=np.load(WORK/f'emb/{src}.npy');np.save(WORK/f'emb/{name}_{side}.npy',em[indices-offsets[src]])
  43  print(name,len(chosen),len(right),flush=True)
  44  return name
  45 
  46 def run(pair):
  47  a,b=pair
  48  # Reuse a successful full-table response, if present; retry failed jobs only.
  49  original={'dblp_crossref':'6aa6c8ff9564','dblp_open_alex':'eebf34c5d012','open_alex_crossref':'96b126f12794'}[a+'_'+b]
  50  response=WORK/f'adl/responses/{original}.json'
  51  if not response.exists():
  52   import time
  53   while not response.exists():time.sleep(15)
  54  if json.loads(response.read_text()).get('ok'):return 0
  55  name=prepare(a,b)
  56  cmd=[PY,'-I',str(ROOT/'scripts/adl_label.py'),'--left-csv',f'work/small_label_input/{name}_left.csv','--right-csv',f'work/small_label_input/{name}_right.csv','--embeddings-dir','work/emb','--left-emb',name+'_left.npy','--right-emb',name+'_right.npy','--left-schema-map',sm,'--right-schema-map',sm,'--target-size','1000','--target-positives','250','--faiss-k','15','--seed-size','100','--seed-positives','20','--run-name',name]
  57  with (WORK/f'{name}.log').open('w') as f:return subprocess.run(cmd,cwd=ROOT,stdout=f,stderr=subprocess.STDOUT).returncode
  58 if __name__=='__main__':
  59  with ThreadPoolExecutor(3) as ex:print(list(ex.map(run,[('dblp','crossref'),('dblp','open_alex'),('open_alex','crossref')])))
<<<END FILE work/small_labels.py>>>
<<<FILE work/test_rebuild.py (30 lines)>>>
   1 """Exercise rebuild with submission absent in a fresh, minimal workspace copy."""
   2 from pathlib import Path
   3 import shutil,subprocess,hashlib,json
   4 ROOT=Path(__file__).resolve().parents[1]
   5 fresh=ROOT/'work/rebuild_test'
   6 if fresh.exists():raise RuntimeError('Fresh rebuild test directory already exists; inspect before reusing')
   7 (fresh/'work').mkdir(parents=True);(fresh/'scripts').mkdir()
   8 (fresh/'task').symlink_to(ROOT/'task',target_is_directory=True)
   9 for name in ['pipeline.py','resolve.py','features.py','retrieval.py','report.py','audit.py','rebuild.sh']:
  10  shutil.copy2(ROOT/'work'/name,fresh/'work'/name)
  11 shutil.copy2(ROOT/'scripts/self_check.py',fresh/'scripts/self_check.py')
  12 for name in ['features.npy','candidates.npy','matcher.cbm','model_config.json','blocking_stats.json','pylibs']:
  13  (fresh/'work'/name).symlink_to(ROOT/'work'/name,target_is_directory=name=='pylibs')
  14 assert not (fresh/'submission').exists()
  15 with (ROOT/'work/rebuild_test.log').open('w') as log:
  16  result=subprocess.run(['bash',str(fresh/'work/rebuild.sh')],cwd=fresh,stdout=log,stderr=subprocess.STDOUT)
  17 if result.returncode:raise RuntimeError('Fresh rebuild failed; see work/rebuild_test.log')
  18 def digests(base):
  19  result={}
  20  for p in sorted(base.rglob('*')):
  21   if p.is_file():
  22    h=hashlib.sha256()
  23    with p.open('rb') as f:
  24     while chunk:=f.read(4*1024*1024):h.update(chunk)
  25    result[str(p.relative_to(base))]=h.hexdigest()
  26  return result
  27 original=digests(ROOT/'submission');rebuilt=digests(fresh/'submission')
  28 assert original==rebuilt,{'different':[k for k in set(original)|set(rebuilt) if original.get(k)!=rebuilt.get(k)]}
  29 (ROOT/'work/rebuild_verification.json').write_text(json.dumps({'fresh_submission_absent':True,'identical_files':len(original),'sha256':original},indent=2))
  30 print('Fresh offline rebuild is byte-for-byte identical:',len(original),'files')
<<<END FILE work/test_rebuild.py>>>
<<<FILE work/train_matcher.py (58 lines)>>>
   1 """Train on this run's teacher judgments; save an offline inference artifact."""
   2 import sys
   3 from pathlib import Path
   4 ROOT=Path(__file__).resolve().parents[1]
   5 sys.path.append(str(ROOT/'work/pylibs'))
   6 sys.path.insert(0,str(ROOT/'work'))
   7 import json,csv
   8 import numpy as np
   9 from sklearn.model_selection import train_test_split
  10 from sklearn.metrics import precision_recall_fscore_support,average_precision_score
  11 from catboost import CatBoostClassifier
  12 from pipeline import WORK,write_csv
  13 from retrieval import load
  14 from features import NAMES
  15 
  16 def main():
  17  rows,_=load();idmap={r['id']:i for i,r in enumerate(rows)};n=len(rows)
  18  pairs=np.load(WORK/'candidates.npy');keys=pairs[:,0].astype(np.int64)*n+pairs[:,1]
  19  labels={};sources={}
  20  for p in sorted((WORK/'adl/responses').glob('*.json')):
  21   response=json.loads(p.read_text())
  22   if not response.get('ok'):continue
  23   path=Path(response['labels_csv']);path=path if path.is_absolute() else ROOT/path
  24   with path.open() as f:
  25    for r in csv.DictReader(f):
  26     if r['id1'] not in idmap or r['id2'] not in idmap:continue
  27     i,j=sorted((idmap[r['id1']],idmap[r['id2']]))
  28     labels[i*n+j]=int(str(r['label']).lower() in ('true','1','yes'))
  29     sources[i*n+j]=str(p)
  30  if not labels:raise ValueError('No completed labels')
  31  kk=np.array(sorted(labels),dtype=np.int64);yy=np.array([labels[k] for k in kk]);loc=np.searchsorted(keys,kk)
  32  covered=(loc<len(keys))
  33  covered[covered]&=keys[loc[covered]]==kk[covered]
  34  report={'labels':len(labels),'positives':int(yy.sum()),'labeled_positive_candidates':int(yy[covered].sum()),'labeled_positive_not_candidates':int(yy[~covered].sum()),'labeled_negative_not_candidates':int((1-yy[~covered]).sum())}
  35  if not covered.all():
  36   write_csv(WORK/'labels_outside_candidates.csv',['id1','id2','label'],((rows[k//n]['id'],rows[k%n]['id'],labels[k]) for k in kk[~covered]))
  37  kk=kk[covered];yy=yy[covered];loc=loc[covered]
  38  X=np.load(WORK/'features.npy',mmap_mode='r')
  39  train,val=train_test_split(np.arange(len(yy)),test_size=.25,random_state=719,stratify=yy)
  40  write_csv(WORK/'labels_train.csv',['id1','id2','label'],((rows[kk[k]//n]['id'],rows[kk[k]%n]['id'],int(yy[k])) for k in train))
  41  write_csv(WORK/'labels_val.csv',['id1','id2','label'],((rows[kk[k]//n]['id'],rows[kk[k]%n]['id'],int(yy[k])) for k in val))
  42  model=CatBoostClassifier(iterations=1400,depth=5,learning_rate=.035,l2_leaf_reg=5,loss_function='Logloss',eval_metric='Logloss',random_seed=719,thread_count=8,verbose=False,allow_writing_files=False)
  43  model.fit(X[loc[train]],yy[train],eval_set=(X[loc[val]],yy[val]),early_stopping_rounds=120)
  44  prob=model.predict_proba(X[loc[val]])[:,1]
  45  sweep=[]
  46  for t in np.arange(.1,.951,.025):
  47   p,r,f,_=precision_recall_fscore_support(yy[val],prob>=t,average='binary',zero_division=0)
  48   sweep.append({'threshold':float(t),'precision':float(p),'recall':float(r),'f1':float(f)})
  49  best=max(sweep,key=lambda r:(r['f1'],r['precision'],-abs(r['threshold']-.5)))
  50  model.save_model(str(WORK/'matcher.cbm'))
  51  config={'threshold':best['threshold'],'validation':best,'validation_n':len(val),'train_n':len(train),'iterations':int(model.tree_count_),'features':NAMES,'label_coverage':report,'average_precision':float(average_precision_score(yy[val],prob)),'threshold_sweep':sweep,'note':'Teacher judgments on actively selected source pairs, not independent ground truth; no held-out labels used for fitting.'}
  52  (WORK/'model_config.json').write_text(json.dumps(config,indent=2))
  53  importance=sorted(zip(NAMES,model.feature_importances_.tolist()),key=lambda x:-x[1])
  54  (WORK/'feature_importance.json').write_text(json.dumps(importance,indent=2))
  55  write_csv(WORK/'validation_predictions.csv',['id1','id2','label','score'],((rows[kk[k]//n]['id'],rows[kk[k]%n]['id'],int(yy[k]),float(p)) for k,p in zip(val,prob)))
  56  print(json.dumps({k:v for k,v in config.items() if k not in ('features','threshold_sweep')},indent=2))
  57  print('Feature importance',importance)
  58 if __name__=='__main__':main()
<<<END FILE work/train_matcher.py>>>
<<<FILE work/train_self.py (51 lines)>>>
   1 """Bootstrap an offline matcher from explicitly self-judged bibliographic anchors.
   2 These labels and their holdout are not independent ground truth.
   3 """
   4 import sys
   5 from pathlib import Path
   6 ROOT=Path(__file__).resolve().parents[1]
   7 sys.path.append(str(ROOT/'work/pylibs'));sys.path.insert(0,str(ROOT/'work'))
   8 import json
   9 import numpy as np
  10 from catboost import CatBoostClassifier
  11 from sklearn.model_selection import train_test_split
  12 from sklearn.metrics import precision_recall_fscore_support
  13 from retrieval import load
  14 from features import NAMES
  15 from pipeline import WORK,write_csv
  16 
  17 def main():
  18  X=np.load(WORK/'features.npy',mmap_mode='r');pairs=np.load(WORK/'candidates.npy');rng=np.random.default_rng(719)
  19  c={n:X[:,i] for i,n in enumerate(NAMES)}
  20  conflict=(c['volume_conflict']>0)&((c['first_page_conflict']>0)|(c['issue_conflict']>0))
  21  positive=(((c['title_exact']>0)&(c['title_min_len']>=25)&(c['author_tokens_jaccard']>.5)&(c['year_diff']<=2))|((c['title_ratio']>.94)&(c['title_min_len']>=25)&(c['author_tokens_jaccard']>.65)&(c['year_diff']<=1))|((c['title_prefix']>0)&(c['title_min_len']>=15)&(c['author_name_containment']>.8)&(c['author_tokens_jaccard']>.75)&(c['year_diff']<=1)))&~conflict
  22  negative=((c['title_ratio']<.5)&(c['title_containment']<.7)&(c['title_min_len']>=15)&(c['author_tokens_jaccard']<.5))|((c['title_ratio']<.35)&(c['title_min_len']>=20))|((c['title_ratio']>.7)&(c['author_tokens_jaccard']<.06)&(c['surname_jaccard']<.05)&(c['author_missing']==0)&((c['volume_conflict']>0)|(c['first_page_conflict']>0)))
  23  hardnegative=(c['author_tokens_jaccard']>.7)&(c['title_ratio']<.72)&(c['title_containment']<.7)&(c['title_min_len']>=25)&((c['first_page_conflict']>0)|(c['volume_conflict']>0)|(c['year_diff']>0))
  24  def sample(mask,k):
  25   ix=np.flatnonzero(mask);return rng.choice(ix,min(k,len(ix)),replace=False)
  26  pos=sample(positive,22000);neg=sample(negative&~positive,42000);hard=sample(hardnegative&~positive,12000)
  27  indices=np.unique(np.concatenate([pos,neg,hard]));y=positive[indices].astype(np.int8)
  28  tr,va=train_test_split(np.arange(len(indices)),test_size=.2,stratify=y,random_state=719)
  29  xx=np.array(X[indices[tr]],copy=True); yy=y[tr].copy()
  30  # Training-only missing-field augmentation of trustworthy paired source evidence.
  31  pi=tr[y[tr]==1]; chosen=rng.choice(pi,min(5000,len(pi)),replace=False)
  32  aug=np.array(X[indices[chosen]],copy=True)
  33  for n in ['title_ratio','title_token_sort','title_token_set','title_jaccard','title_containment','title_exact','title_prefix','title_len_ratio','title_min_len']:aug[:,NAMES.index(n)]=0
  34  aug[:,NAMES.index('title_missing')]=1
  35  aug[:,NAMES.index('embedding_cosine')]=rng.uniform(.4,.95,len(aug))
  36  # Only retain missing-title positives with exact author lists and bibliographic support.
  37  good=(aug[:,NAMES.index('author_name_jaccard')]>.8)&(aug[:,NAMES.index('volume_equal')]>0)&(aug[:,NAMES.index('year_diff')]<=1)
  38  xx=np.concatenate([xx,aug[good]]);yy=np.concatenate([yy,np.ones(int(good.sum()),dtype=np.int8)])
  39  model=CatBoostClassifier(iterations=900,depth=6,learning_rate=.045,l2_leaf_reg=8,random_seed=719,thread_count=8,verbose=False,allow_writing_files=False,loss_function='Logloss')
  40  model.fit(xx,yy,eval_set=(X[indices[va]],y[va]),early_stopping_rounds=100)
  41  pred=model.predict_proba(X[indices[va]])[:,1]
  42  pr,rc,f,_=precision_recall_fscore_support(y[va],pred>=.5,average='binary',zero_division=0)
  43  model.save_model(str(WORK/'matcher.cbm'))
  44  rows,_=load()
  45  for name,split in [('train',tr),('val',va)]:
  46   write_csv(WORK/f'self_labels_{name}.csv',['id1','id2','label'],((rows[pairs[indices[k],0]]['id'],rows[pairs[indices[k],1]]['id'],int(y[k])) for k in split))
  47  config={'origin':'self_labeled_anchors','threshold':.5,'iterations':model.tree_count_,'train_n':len(tr),'validation_n':len(va),'training_only_missing_title_augmentations':int(good.sum()),'validation':{'precision':float(pr),'recall':float(rc),'f1':float(f)},'note':'These labels are our own conservative anchor judgments. Holdout metrics measure agreement with the anchor rules, not independent matching accuracy. Pending or failed teacher runs are not silently treated as labels.','features':NAMES}
  48  (WORK/'model_config.json').write_text(json.dumps(config,indent=2))
  49  (WORK/'feature_importance.json').write_text(json.dumps(sorted(zip(NAMES,model.feature_importances_.tolist()),key=lambda x:-x[1]),indent=2))
  50  print(json.dumps({k:v for k,v in config.items() if k!='features'},indent=2))
  51 if __name__=='__main__':main()
<<<END FILE work/train_self.py>>>
<<<FILE work/rebuild_test/submission/report.md (31 lines)>>>
   1 # Scholarly publication integration
   2 
   3 ## Entity definition and reproducibility
   4 An entity is one publication in one venue on one occasion, not all versions of a work. All 182,059 input records are retained, including unmatched singletons. Native IDs are preserved exactly. `work/rebuild.sh` regenerates every submitted data file offline using supplied source records, cached candidate indices/features/embeddings, and the saved matcher; it does not train or call a service. CSVs are atomically replaced. The full candidate/feature construction and training code is also retained in `work/`.
   5 
   6 ## Schema matching
   7 Source metadata and examples identify explicit semantic correspondences. `sm_mapping.csv` maps the native IDs, publication type/title/author list/year/venue, volume/issue, page endpoints and available reference/citation counts. DBLP has no reference or citation counts. Crossref publisher/abstract and OpenAlex topic terms have no target attributes and are not misassigned. Attribute coverage/types are recorded in `work/source_profile.json`. One-to-one field maps are explicit in `work/pipeline.py`.
   8 
   9 ## Normalization
  10 Every source has a complete record-aligned normalization CSV, with the native `record_id` plus all target attributes. Apply NFC, decode HTML entities, collapse whitespace and recognize literal null sentinels. Author lists use JSON, trimmed names, source-order-preserving deduplication and removal of DBLP's non-name four-digit disambiguation suffixes. Presentational title tags are removed. Comparison copies additionally case-fold, fold accents, and tokenize punctuation; display values retain source-supported spelling and punctuation. Numeric scalars are integer strings without `.0`; meaningful zero is not treated as missing. Publication type aliases use the target's inline enum; no external taxonomy is declared. Coverage and policy are saved in `work/taxonomy_coverage.csv` and `work/taxonomy_plan.json`.
  11 
  12 ## Blocking
  13 Union of exact normalized titles; author-name blocks in overlapping adjacent-year windows (blocks over 80 records skipped); venue/volume/nontrivial-first-page keys; bidirectional word/bigram TF-IDF and character 3–4-gram TF-IDF top 8 retrieval; and bidirectional 256-dimensional title/author/venue/year embedding top 12 retrieval (cosine at least 0.45). Sparse text thresholds are 0.18 and 0.27, respectively. Null keys are omitted; exact-title and locator blocks above 150 records are skipped. Embeddings came from the explicitly supplied embeddings endpoint and are cached; GPU availability was checked before GPU retrieval.
  14 
  15 The complete deduplicated candidate set has 6,525,695 pairs versus 11,048,486,119 possible cross-source pairs (reduction 99.940936%). Source-pair counts: `{"crossref__dblp": 2178459, "crossref__open_alex": 2171494, "dblp__open_alex": 2175742}`. Generator contributions, per-source zero-candidate counts and degree quantiles are in `work/blocking_stats.json`. This is not measured pair completeness; independent matching truth is unavailable.
  16 
  17 ## Entity matching
  18 CatBoost (488 trees, depth 6, seed 719) was trained on 60,796 self-labeled bibliographic anchor pairs, with 3,086 training-only missing-title augmentations. A separate 15,199-pair self-labeled holdout measures only agreement with these anchor judgments, not independent accuracy (precision 0.9998, recall 1.0000). Positive anchors require nearly identical informative titles and strong author agreement without conflicting publication metadata; negatives require strong title/author incompatibility, including difficult same-author different-publication examples. The supplied teacher was requested for all three source pairs. Two full-table runs failed with exit -9, and memory-bounded retries were requested. Inspection of available initial teacher seed judgments found negative labels for exact-title/exact-author/same-year conference pairs despite compatible evidence; OpenAlex's generic article classification is not sufficient evidence of a separate journal publication. These judgments were reviewed rather than accepted as independent truth. No completed usable teacher labeling set was used for this revision. Conservative bibliographic evidence rules rescue obvious matches and guard missing-title decisions. Threshold 0.5 is fixed rather than optimized against a hidden evaluator. Source data, self-created labels, model, and all scripts are saved; no benchmark correctness is claimed.
  19 
  20 Features include title edit/token/exact/prefix/length evidence, full-name/token/surname/initial author overlap, year distance, venue similarity, source/type compatibility, volume/issue/page agreement and conflicts, reference/citation count differences, missingness, and embedding cosine. Missing evidence is never encoded as equality. Every candidate's pre-clustering score and binary decision is exported. Source-evidence review specifically checked that CluHTM and CluWords, the Thermorph paper and its separate demonstration, distinct shallow-water group-classification articles in volumes 89 and 90, and Requet's 2019 conference and 2020 journal publications remain in separate entities. These reviews are our judgments, not external test labels. Inspectable feature matrices, labeling splits and feature importance are saved in `work/` when the trained matcher is present.
  21 
  22 ## Refinement and clustering
  23 Rank positive edges by score plus small publication-coordinate agreement bonuses (volume +0.004, issue +0.002, page endpoints +0.004 each) and conflict penalties (volume -0.008, issue -0.002, page endpoints -0.004 each), with stable deterministic tie-breaks. The exported score remains the pre-clustering match score. Union only components with disjoint source sets, keeping at most one record per library in an entity. This conservative publication-level constraint prevents a weak bridge from merging multiple publications; it may split genuine within-library duplicates. Keep cycle-closing positive edges in the same valid component. Reject 1,713 positive edges that would violate the source constraint. `correspondences.csv` contains only accepted scored edges, not generated transitive closure. There are 151,938 accepted edges and 78,186 entities. Cluster-size counts: `{"1": 22662, "2": 7175, "3": 48349}`. No entity has more than three members.
  24 
  25 ## Fusion
  26 Resolve only from actual normalized members. Prefer a sufficiently complete plain member title (at least 60% of the longest member's tag-stripped content length) over a visibly truncated acronym/prefix or one still containing raw MathML/XML markup; this does not manufacture new title text. Vote on equivalent values (comparison-folded title/venue); ignore missing values. Deterministic unresolved ties prefer Crossref, then OpenAlex, then DBLP rather than assuming an independently measured source-accuracy hierarchy. Publication type uses Crossref/DBLP when present because OpenAlex labels many conference papers as articles. Prefer an in-schema publication year when available. Counts are never averaged; prefer a nonzero reported count over a conflicting zero, then vote/tie-break. Citation-count ties specifically prefer OpenAlex's broad citation index; reference-count ties prefer Crossref's deposited bibliography count. As a diagnostic on the initial high-confidence matched subset, OpenAlex reported a higher citation count in 81.4% of 50,061 cross-library groups, while reference-count differences had median OpenAlex minus Crossref of -1. This motivates field-specific coverage preferences but does not establish numeric accuracy. Author lists first vote on equivalent surname/initial list signatures (so an affiliation mistakenly parsed as extra authors does not defeat agreement between libraries), then break ties by source-list completeness. Compatible initial forms are expanded from member evidence without unioning unrelated author lists or reusing an expanded name for two authors. Every chosen cell has member provenance. Integrated `id` contains the sorted native member IDs separated by `|`; `_id` is the stable cluster identifier. Source-supported article locators are preserved rather than incorrectly interpreted as page counts.
  27 
  28 Attribute disagreement counts across clusters: `{"authors": 17606, "cited_by_count": 45853, "first_page": 50, "id": 55524, "issue": 595, "journal": 34621, "last_page": 62, "publication_year": 9361, "referenced_works_count": 44685, "title": 9552, "type": 15686, "volume": 128}`. Fused missing-value counts: `{"authors": 221, "cited_by_count": 7172, "first_page": 11744, "id": 0, "issue": 40909, "journal": 16396, "last_page": 11747, "publication_year": 1, "referenced_works_count": 7172, "title": 107, "type": 0, "volume": 17923}`. These are coverage/conflict diagnostics, not fusion accuracy.
  29 
  30 ## Validation and limitations
  31 Run `python scripts/self_check.py` for format/native-ID/join checks. Additional local audits check full source coverage, unique memberships, candidate/correspondence containment, accepted-edge consistency, cluster source exclusivity and value provenance. No benchmark evaluator or judged fusion values are available. Truncated or generic titles, missing authors, transliterations and genuine republications remain difficult. Adjacent online/print publication-year differences are allowed in evidence; year alone never establishes identity. Citation snapshots differ by library. Numeric article identifiers are retained as locators rather than treated as ordinary page counts. Rare source values violating target regular expressions, nonpositive pages, or scalar bounds are excluded during fusion rather than replaced with fabricated values; the normalization files retain the source evidence.
<<<END FILE work/rebuild_test/submission/report.md>>>
<<<FILE submission/sm_mapping.csv (35 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 crossref,id,papers,id,1
   3 crossref,work_type,papers,type,1
   4 crossref,title_text,papers,title,1
   5 crossref,contributor_names,papers,authors,1
   6 crossref,issued_year,papers,publication_year,1
   7 crossref,container_title,papers,journal,1
   8 crossref,volume_id,papers,volume,1
   9 crossref,issue_id,papers,issue,1
  10 crossref,page_first,papers,first_page,1
  11 crossref,page_last,papers,last_page,1
  12 crossref,reference_total,papers,referenced_works_count,1
  13 crossref,cited_total,papers,cited_by_count,1
  14 dblp,id,papers,id,1
  15 dblp,entry_type,papers,type,1
  16 dblp,publication_title,papers,title,1
  17 dblp,author_list,papers,authors,1
  18 dblp,pub_year,papers,publication_year,1
  19 dblp,venue_name,papers,journal,1
  20 dblp,volume_no,papers,volume,1
  21 dblp,issue_no,papers,issue,1
  22 dblp,page_start,papers,first_page,1
  23 dblp,page_finish,papers,last_page,1
  24 open_alex,id,papers,id,1
  25 open_alex,work_kind,papers,type,1
  26 open_alex,display_title,papers,title,1
  27 open_alex,authors_list,papers,authors,1
  28 open_alex,year_published,papers,publication_year,1
  29 open_alex,source_name,papers,journal,1
  30 open_alex,volume_tag,papers,volume,1
  31 open_alex,issue_tag,papers,issue,1
  32 open_alex,start_page,papers,first_page,1
  33 open_alex,end_page,papers,last_page,1
  34 open_alex,refs_count,papers,referenced_works_count,1
  35 open_alex,citations_count,papers,cited_by_count,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 2,
   3  "invocations_left": 10,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 3,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.0416,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.9584
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/518353c88415.json (42 lines)>>>
   1 {
   2  "id": "518353c88415",
   3  "left_csv": "work/small_label_input/open_alex_crossref_small_left.csv",
   4  "right_csv": "work/small_label_input/open_alex_crossref_small_right.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "open_alex_crossref_small_left.npy",
   7  "right_emb": "open_alex_crossref_small_right.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "type": "type",
  11   "title": "title",
  12   "authors": "authors",
  13   "publication_year": "publication_year",
  14   "journal": "journal",
  15   "volume": "volume",
  16   "issue": "issue",
  17   "first_page": "first_page",
  18   "last_page": "last_page",
  19   "referenced_works_count": "referenced_works_count",
  20   "cited_by_count": "cited_by_count"
  21  },
  22  "right_schema_map": {
  23   "id": "id",
  24   "type": "type",
  25   "title": "title",
  26   "authors": "authors",
  27   "publication_year": "publication_year",
  28   "journal": "journal",
  29   "volume": "volume",
  30   "issue": "issue",
  31   "first_page": "first_page",
  32   "last_page": "last_page",
  33   "referenced_works_count": "referenced_works_count",
  34   "cited_by_count": "cited_by_count"
  35  },
  36  "target_size": 1000,
  37  "target_positives": 250,
  38  "seed_size": 100,
  39  "seed_positives": 20,
  40  "faiss_k": 15,
  41  "run_name": "open_alex_crossref_small"
  42 }
<<<END FILE work/adl/requests/518353c88415.json>>>
<<<FILE work/adl/requests/6aa6c8ff9564.json (42 lines)>>>
   1 {
   2  "id": "6aa6c8ff9564",
   3  "left_csv": "work/label_input/dblp.csv",
   4  "right_csv": "work/label_input/crossref.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "crossref.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "type": "type",
  11   "title": "title",
  12   "authors": "authors",
  13   "publication_year": "publication_year",
  14   "journal": "journal",
  15   "volume": "volume",
  16   "issue": "issue",
  17   "first_page": "first_page",
  18   "last_page": "last_page",
  19   "referenced_works_count": "referenced_works_count",
  20   "cited_by_count": "cited_by_count"
  21  },
  22  "right_schema_map": {
  23   "id": "id",
  24   "type": "type",
  25   "title": "title",
  26   "authors": "authors",
  27   "publication_year": "publication_year",
  28   "journal": "journal",
  29   "volume": "volume",
  30   "issue": "issue",
  31   "first_page": "first_page",
  32   "last_page": "last_page",
  33   "referenced_works_count": "referenced_works_count",
  34   "cited_by_count": "cited_by_count"
  35  },
  36  "target_size": 1000,
  37  "target_positives": 300,
  38  "seed_size": 100,
  39  "seed_positives": 20,
  40  "faiss_k": 25,
  41  "run_name": "dblp_crossref"
  42 }
<<<END FILE work/adl/requests/6aa6c8ff9564.json>>>
<<<FILE work/adl/requests/725776eff65c.json (38 lines)>>>
   1 {
   2  "id": "725776eff65c",
   3  "left_csv": "work/small_label_input/dblp_crossref_small_left.csv",
   4  "right_csv": "work/small_label_input/dblp_crossref_small_right.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp_crossref_small_left.npy",
   7  "right_emb": "dblp_crossref_small_right.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "title": "title",
  11   "authors": "authors",
  12   "publication_year": "publication_year",
  13   "journal": "journal",
  14   "volume": "volume",
  15   "issue": "issue",
  16   "first_page": "first_page",
  17   "last_page": "last_page",
  18   "type": "type"
  19  },
  20  "right_schema_map": {
  21   "id": "id",
  22   "title": "title",
  23   "authors": "authors",
  24   "publication_year": "publication_year",
  25   "journal": "journal",
  26   "volume": "volume",
  27   "issue": "issue",
  28   "first_page": "first_page",
  29   "last_page": "last_page",
  30   "type": "type"
  31  },
  32  "target_size": 800,
  33  "target_positives": 250,
  34  "seed_size": 100,
  35  "seed_positives": 20,
  36  "faiss_k": 15,
  37  "run_name": "dblp_crossref_small"
  38 }
<<<END FILE work/adl/requests/725776eff65c.json>>>
<<<FILE work/adl/requests/96b126f12794.json (42 lines)>>>
   1 {
   2  "id": "96b126f12794",
   3  "left_csv": "work/label_input/open_alex.csv",
   4  "right_csv": "work/label_input/crossref.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "open_alex.npy",
   7  "right_emb": "crossref.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "type": "type",
  11   "title": "title",
  12   "authors": "authors",
  13   "publication_year": "publication_year",
  14   "journal": "journal",
  15   "volume": "volume",
  16   "issue": "issue",
  17   "first_page": "first_page",
  18   "last_page": "last_page",
  19   "referenced_works_count": "referenced_works_count",
  20   "cited_by_count": "cited_by_count"
  21  },
  22  "right_schema_map": {
  23   "id": "id",
  24   "type": "type",
  25   "title": "title",
  26   "authors": "authors",
  27   "publication_year": "publication_year",
  28   "journal": "journal",
  29   "volume": "volume",
  30   "issue": "issue",
  31   "first_page": "first_page",
  32   "last_page": "last_page",
  33   "referenced_works_count": "referenced_works_count",
  34   "cited_by_count": "cited_by_count"
  35  },
  36  "target_size": 1000,
  37  "target_positives": 300,
  38  "seed_size": 100,
  39  "seed_positives": 20,
  40  "faiss_k": 25,
  41  "run_name": "open_alex_crossref"
  42 }
<<<END FILE work/adl/requests/96b126f12794.json>>>
<<<FILE work/adl/requests/ae4071e40485.json (42 lines)>>>
   1 {
   2  "id": "ae4071e40485",
   3  "left_csv": "work/small_label_input/dblp_open_alex_small_left.csv",
   4  "right_csv": "work/small_label_input/dblp_open_alex_small_right.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp_open_alex_small_left.npy",
   7  "right_emb": "dblp_open_alex_small_right.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "type": "type",
  11   "title": "title",
  12   "authors": "authors",
  13   "publication_year": "publication_year",
  14   "journal": "journal",
  15   "volume": "volume",
  16   "issue": "issue",
  17   "first_page": "first_page",
  18   "last_page": "last_page",
  19   "referenced_works_count": "referenced_works_count",
  20   "cited_by_count": "cited_by_count"
  21  },
  22  "right_schema_map": {
  23   "id": "id",
  24   "type": "type",
  25   "title": "title",
  26   "authors": "authors",
  27   "publication_year": "publication_year",
  28   "journal": "journal",
  29   "volume": "volume",
  30   "issue": "issue",
  31   "first_page": "first_page",
  32   "last_page": "last_page",
  33   "referenced_works_count": "referenced_works_count",
  34   "cited_by_count": "cited_by_count"
  35  },
  36  "target_size": 1000,
  37  "target_positives": 250,
  38  "seed_size": 100,
  39  "seed_positives": 20,
  40  "faiss_k": 15,
  41  "run_name": "dblp_open_alex_small"
  42 }
<<<END FILE work/adl/requests/ae4071e40485.json>>>
<<<FILE work/adl/requests/eebf34c5d012.json (42 lines)>>>
   1 {
   2  "id": "eebf34c5d012",
   3  "left_csv": "work/label_input/dblp.csv",
   4  "right_csv": "work/label_input/open_alex.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "dblp.npy",
   7  "right_emb": "open_alex.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "type": "type",
  11   "title": "title",
  12   "authors": "authors",
  13   "publication_year": "publication_year",
  14   "journal": "journal",
  15   "volume": "volume",
  16   "issue": "issue",
  17   "first_page": "first_page",
  18   "last_page": "last_page",
  19   "referenced_works_count": "referenced_works_count",
  20   "cited_by_count": "cited_by_count"
  21  },
  22  "right_schema_map": {
  23   "id": "id",
  24   "type": "type",
  25   "title": "title",
  26   "authors": "authors",
  27   "publication_year": "publication_year",
  28   "journal": "journal",
  29   "volume": "volume",
  30   "issue": "issue",
  31   "first_page": "first_page",
  32   "last_page": "last_page",
  33   "referenced_works_count": "referenced_works_count",
  34   "cited_by_count": "cited_by_count"
  35  },
  36  "target_size": 1000,
  37  "target_positives": 300,
  38  "seed_size": 100,
  39  "seed_positives": 20,
  40  "faiss_k": 25,
  41  "run_name": "dblp_open_alex"
  42 }
<<<END FILE work/adl/requests/eebf34c5d012.json>>>
<<<FILE work/adl/responses/518353c88415.json (35 lines)>>>
   1 {
   2  "id": "518353c88415",
   3  "ok": false,
   4  "error": "ADL exit -9: 5, calls=180/4000, neg=80, neg_target=80, pos=15, pos_target=20] \nSeed labeling:   5%|\u258d         | 183/4000 [28:52<7:45:52,  7.32s/call, accepted=95, calls=180/4000, neg=80, neg_target=80, pos=15, pos_target=20]\nSeed labeling:   5%|\u258d         | 184/4000 [29:01<8:08:06,  7.67s/call, accepted=95, calls=180/4000, neg=80, neg_target=80, pos=15, pos_target=20]\nSeed labeling:   5%|\u258d         | 185/4000 [29:06<7:30:28,  7.08s/call, accepted=95, calls=180/4000, neg=80, neg_target=80, pos=15, pos_target=20]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/small_label_input/open_alex_crossref_small_left.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/open_alex_crossref_small-518353c88415/left_full.npy",
  12    "n_rows": 2971,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/small_label_input/open_alex_crossref_small_right.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/open_alex_crossref_small-518353c88415/right_full.npy",
  18    "n_rows": 10666,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.016622,
  23  "note": "this failure was not caused by your request, but the refund cap (3/episode) is already spent, so the invocation slot stays consumed",
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0246,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.9754
  34  }
  35 }
<<<END FILE work/adl/responses/518353c88415.json>>>
<<<FILE work/adl/responses/6aa6c8ff9564.json (38 lines)>>>
   1 {
   2  "id": "6aa6c8ff9564",
   3  "ok": false,
   4  "error": "ADL exit -9:  calls=209/4000, neg=87, neg_target=80, pos=14, pos_target=20]\nSeed labeling:   6%|\u258c         | 234/4000 [43:51<6:09:20,  5.88s/call, accepted=101, calls=209/4000, neg=87, neg_target=80, pos=14, pos_target=20]\nSeed labeling:   6%|\u258c         | 234/4000 [43:51<6:09:20,  5.88s/call, accepted=101, calls=234/4000, neg=87, neg_target=80, pos=14, pos_target=20]\nSeed labeling:   6%|\u258c         | 235/4000 [44:00<7:04:53,  6.77s/call, accepted=101, calls=234/4000, neg=87, neg_target=80, pos=14, pos_target=20]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/dblp.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-6aa6c8ff9564/left_full.npy",
  12    "n_rows": 60591,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/crossref.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_crossref-6aa6c8ff9564/right_full.npy",
  18    "n_rows": 60749,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.017029,
  23  "clamped": {
  24   "target_positives": 250
  25  },
  26  "note": "target_positives clamped 300->250; this failure was not caused by your request, but the refund cap (3/episode) is already spent, so the invocation slot stays consumed",
  27  "invocation": 2,
  28  "quota": {
  29   "invocations_used": 2,
  30   "invocations_left": 10,
  31   "max_invocations": 12,
  32   "quota_refunds_used": 3,
  33   "max_quota_refunds": 3,
  34   "teacher_spend_usd": 0.0416,
  35   "max_teacher_usd": 15.0,
  36   "teacher_usd_left": 14.9584
  37  }
  38 }
<<<END FILE work/adl/responses/6aa6c8ff9564.json>>>
<<<FILE work/adl/responses/725776eff65c.json (20 lines)>>>
   1 {
   2  "id": "725776eff65c",
   3  "ok": false,
   4  "error": "episode ended before this request was serviced",
   5  "cost_usd": 0.0,
   6  "labels_csv": null,
   7  "n_labeled": 0,
   8  "n_positive": 0,
   9  "embeddings": null,
  10  "quota": {
  11   "invocations_used": 2,
  12   "invocations_left": 10,
  13   "max_invocations": 12,
  14   "quota_refunds_used": 3,
  15   "max_quota_refunds": 3,
  16   "teacher_spend_usd": 0.008,
  17   "max_teacher_usd": 15.0,
  18   "teacher_usd_left": 14.992
  19  }
  20 }
<<<END FILE work/adl/responses/725776eff65c.json>>>
<<<FILE work/adl/responses/96b126f12794.json (39 lines)>>>
   1 {
   2  "id": "96b126f12794",
   3  "ok": false,
   4  "error": "ADL exit -9: ",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/open_alex.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/open_alex_crossref-96b126f12794/left_full.npy",
  12    "n_rows": 60719,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/crossref.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/open_alex_crossref-96b126f12794/right_full.npy",
  18    "n_rows": 60749,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.0,
  23  "clamped": {
  24   "target_positives": 250
  25  },
  26  "note": "target_positives clamped 300->250",
  27  "quota_refunded": true,
  28  "invocation": 3,
  29  "quota": {
  30   "invocations_used": 2,
  31   "invocations_left": 10,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 1,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.0,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 15.0
  38  }
  39 }
<<<END FILE work/adl/responses/96b126f12794.json>>>
<<<FILE work/adl/responses/ae4071e40485.json (35 lines)>>>
   1 {
   2  "id": "ae4071e40485",
   3  "ok": false,
   4  "error": "ADL exit -9: ted=69, calls=153/4000, neg=60, neg_target=80, pos=9, pos_target=20]\nSeed labeling:   4%|\u258d         | 167/4000 [29:07<7:46:23,  7.30s/call, accepted=69, calls=153/4000, neg=60, neg_target=80, pos=9, pos_target=20]\nSeed labeling:   4%|\u258d         | 168/4000 [29:09<6:02:36,  5.68s/call, accepted=69, calls=153/4000, neg=60, neg_target=80, pos=9, pos_target=20]\nSeed labeling:   4%|\u258d         | 168/4000 [29:09<6:02:36,  5.68s/call, accepted=73, calls=168/4000, neg=64, neg_target=80, pos=9, pos_target=20]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/small_label_input/dblp_open_alex_small_left.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_open_alex_small-ae4071e40485/left_full.npy",
  12    "n_rows": 2972,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/small_label_input/dblp_open_alex_small_right.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_open_alex_small-ae4071e40485/right_full.npy",
  18    "n_rows": 10805,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.007985,
  23  "quota_refunded": true,
  24  "invocation": 2,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.008,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.992
  34  }
  35 }
<<<END FILE work/adl/responses/ae4071e40485.json>>>
<<<FILE work/adl/responses/eebf34c5d012.json (39 lines)>>>
   1 {
   2  "id": "eebf34c5d012",
   3  "ok": false,
   4  "error": "ADL exit -9: ",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/dblp.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_open_alex-eebf34c5d012/left_full.npy",
  12    "n_rows": 60591,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/open_alex.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_open_alex-eebf34c5d012/right_full.npy",
  18    "n_rows": 60719,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.0,
  23  "clamped": {
  24   "target_positives": 250
  25  },
  26  "note": "target_positives clamped 300->250",
  27  "quota_refunded": true,
  28  "invocation": 1,
  29  "quota": {
  30   "invocations_used": 1,
  31   "invocations_left": 11,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 2,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.0,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 15.0
  38  }
  39 }
<<<END FILE work/adl/responses/eebf34c5d012.json>>>
<<<FILE work/adl/runs/dblp_crossref-6aa6c8ff9564/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same publication of a paper, as it appeared in one venue on one occasion; a paper published again elsewhere, such as a conference paper and its later journal version, is a separate publication.
<<<END FILE work/adl/runs/dblp_crossref-6aa6c8ff9564/entity_definition.txt>>>
<<<FILE work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (1 line)>>>
   1 {"id": "id", "type": "type", "title": "title", "authors": "authors", "publication_year": "publication_year", "journal": "journal", "volume": "volume", "issue": "issue", "first_page": "first_page", "last_page": "last_page", "referenced_works_count": "referenced_works_count", "cited_by_count": "cited_by_count"}
<<<END FILE work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json>>>
<<<FILE work/adl/runs/dblp_crossref-6aa6c8ff9564/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 170,
   4   "seed_pos": 12,
   5   "seed_neg": 75,
   6   "seed_total": 87,
   7   "seed_target_pos": 20,
   8   "seed_target_neg": 80,
   9   "queries_processed": 14,
  10   "queries_with_matches": 11,
  11   "token_usage": {
  12     "prompt_tokens": 64991,
  13     "completion_tokens": 28324,
  14     "total_tokens": 93315,
  15     "seed_prompt_tokens": 64991,
  16     "seed_completion_tokens": 28324,
  17     "seed_total_tokens": 93315,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/dblp_crossref-6aa6c8ff9564/run_state.json>>>
<<<FILE work/adl/runs/dblp_open_alex-eebf34c5d012/run_state.json (65 lines)>>>
   1 {
   2   "stage": "init",
   3   "left_rows": 56739,
   4   "right_rows": 60719,
   5   "left_query_rows": 56739,
   6   "right_index_rows": 60719,
   7   "embedding_dim": 256,
   8   "left_schema_map": {
   9     "id": "id",
  10     "type": "type",
  11     "title": "title",
  12     "authors": "authors",
  13     "publication_year": "publication_year",
  14     "journal": "journal",
  15     "volume": "volume",
  16     "issue": "issue",
  17     "first_page": "first_page",
  18     "last_page": "last_page",
  19     "referenced_works_count": "referenced_works_count",
  20     "cited_by_count": "cited_by_count"
  21   },
  22   "right_schema_map": {
  23     "id": "id",
  24     "type": "type",
  25     "title": "title",
  26     "authors": "authors",
  27     "publication_year": "publication_year",
  28     "journal": "journal",
  29     "volume": "volume",
  30     "issue": "issue",
  31     "first_page": "first_page",
  32     "last_page": "last_page",
  33     "referenced_works_count": "referenced_works_count",
  34     "cited_by_count": "cited_by_count"
  35   },
  36   "feature_fields": [
  37     "title",
  38     "brand",
  39     "description",
  40     "price",
  41     "priceCurrency",
  42     "type",
  43     "authors",
  44     "publication_year",
  45     "journal",
  46     "volume",
  47     "issue",
  48     "first_page",
  49     "last_page",
  50     "referenced_works_count",
  51     "cited_by_count"
  52   ],
  53   "strict_schema": false,
  54   "token_usage": {
  55     "prompt_tokens": 0,
  56     "completion_tokens": 0,
  57     "total_tokens": 0,
  58     "seed_prompt_tokens": 0,
  59     "seed_completion_tokens": 0,
  60     "seed_total_tokens": 0,
  61     "active_prompt_tokens": 0,
  62     "active_completion_tokens": 0,
  63     "active_total_tokens": 0
  64   }
  65 }
<<<END FILE work/adl/runs/dblp_open_alex-eebf34c5d012/run_state.json>>>
<<<FILE work/adl/runs/dblp_open_alex_small-ae4071e40485/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 80,
   4   "seed_pos": 5,
   5   "seed_neg": 32,
   6   "seed_total": 37,
   7   "seed_target_pos": 20,
   8   "seed_target_neg": 80,
   9   "queries_processed": 8,
  10   "queries_with_matches": 5,
  11   "token_usage": {
  12     "prompt_tokens": 29999,
  13     "completion_tokens": 13517,
  14     "total_tokens": 43516,
  15     "seed_prompt_tokens": 29999,
  16     "seed_completion_tokens": 13517,
  17     "seed_total_tokens": 43516,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/dblp_open_alex_small-ae4071e40485/run_state.json>>>
<<<FILE work/adl/runs/dblp_open_alex_small-ae4071e40485/seed_labels_internal.csv (38 lines)>>>
   1 id1,id2,label,similarity,label_iteration,label_stage
   2 L:639,R:8154,FALSE,0.5129896998405457,0,seed
   3 L:639,R:7786,FALSE,0.5065556764602661,0,seed
   4 L:639,R:1490,FALSE,0.9631093144416809,0,seed
   5 L:639,R:1670,FALSE,0.13325534760951996,0,seed
   6 L:257,R:4028,FALSE,0.6664772629737854,0,seed
   7 L:257,R:83,FALSE,0.6639397740364075,0,seed
   8 L:257,R:637,FALSE,0.9932740926742554,0,seed
   9 L:257,R:2079,FALSE,0.30499178171157837,0,seed
  10 L:1718,R:4530,TRUE,0.9971565008163452,0,seed
  11 L:1718,R:3815,FALSE,0.7098990678787231,0,seed
  12 L:1718,R:5478,FALSE,0.6848829388618469,0,seed
  13 L:1718,R:2407,FALSE,0.25200530886650085,0,seed
  14 L:1718,R:10046,FALSE,0.6847925782203674,0,seed
  15 L:1953,R:6455,TRUE,0.9788592457771301,0,seed
  16 L:1953,R:5133,FALSE,0.6079199314117432,0,seed
  17 L:1953,R:660,FALSE,0.5850718021392822,0,seed
  18 L:1953,R:10051,FALSE,0.12300430983304977,0,seed
  19 L:1953,R:9233,FALSE,0.581095814704895,0,seed
  20 L:1981,R:7711,TRUE,0.9906702041625977,0,seed
  21 L:1981,R:6959,FALSE,0.6681668162345886,0,seed
  22 L:1981,R:241,FALSE,0.6224094033241272,0,seed
  23 L:1981,R:4300,FALSE,0.2666890025138855,0,seed
  24 L:1981,R:6702,FALSE,0.5941820740699768,0,seed
  25 L:1372,R:3302,TRUE,0.8883391618728638,0,seed
  26 L:1372,R:2081,FALSE,0.6950749158859253,0,seed
  27 L:1372,R:687,FALSE,0.6880590915679932,0,seed
  28 L:1372,R:5654,FALSE,0.22499778866767883,0,seed
  29 L:1372,R:10023,FALSE,0.6256218552589417,0,seed
  30 L:1184,R:4391,FALSE,0.5782603025436401,0,seed
  31 L:1184,R:4544,FALSE,0.5694208741188049,0,seed
  32 L:1184,R:221,FALSE,0.7477400898933411,0,seed
  33 L:1184,R:7454,FALSE,0.33474329113960266,0,seed
  34 L:1088,R:9139,TRUE,0.9810811281204224,0,seed
  35 L:1088,R:8233,FALSE,0.8147534132003784,0,seed
  36 L:1088,R:8804,FALSE,0.8129026889801025,0,seed
  37 L:1088,R:8178,FALSE,0.24738197028636932,0,seed
  38 L:1088,R:9246,FALSE,0.7909730672836304,0,seed
<<<END FILE work/adl/runs/dblp_open_alex_small-ae4071e40485/seed_labels_internal.csv>>>
<<<FILE work/adl/runs/open_alex_crossref-96b126f12794/run_state.json (65 lines)>>>
   1 {
   2   "stage": "init",
   3   "left_rows": 59761,
   4   "right_rows": 60749,
   5   "left_query_rows": 59761,
   6   "right_index_rows": 60749,
   7   "embedding_dim": 256,
   8   "left_schema_map": {
   9     "id": "id",
  10     "type": "type",
  11     "title": "title",
  12     "authors": "authors",
  13     "publication_year": "publication_year",
  14     "journal": "journal",
  15     "volume": "volume",
  16     "issue": "issue",
  17     "first_page": "first_page",
  18     "last_page": "last_page",
  19     "referenced_works_count": "referenced_works_count",
  20     "cited_by_count": "cited_by_count"
  21   },
  22   "right_schema_map": {
  23     "id": "id",
  24     "type": "type",
  25     "title": "title",
  26     "authors": "authors",
  27     "publication_year": "publication_year",
  28     "journal": "journal",
  29     "volume": "volume",
  30     "issue": "issue",
  31     "first_page": "first_page",
  32     "last_page": "last_page",
  33     "referenced_works_count": "referenced_works_count",
  34     "cited_by_count": "cited_by_count"
  35   },
  36   "feature_fields": [
  37     "title",
  38     "brand",
  39     "description",
  40     "price",
  41     "priceCurrency",
  42     "type",
  43     "authors",
  44     "publication_year",
  45     "journal",
  46     "volume",
  47     "issue",
  48     "first_page",
  49     "last_page",
  50     "referenced_works_count",
  51     "cited_by_count"
  52   ],
  53   "strict_schema": false,
  54   "token_usage": {
  55     "prompt_tokens": 0,
  56     "completion_tokens": 0,
  57     "total_tokens": 0,
  58     "seed_prompt_tokens": 0,
  59     "seed_completion_tokens": 0,
  60     "seed_total_tokens": 0,
  61     "active_prompt_tokens": 0,
  62     "active_completion_tokens": 0,
  63     "active_total_tokens": 0
  64   }
  65 }
<<<END FILE work/adl/runs/open_alex_crossref-96b126f12794/run_state.json>>>
<<<FILE work/adl/runs/open_alex_crossref_small-518353c88415/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 180,
   4   "seed_pos": 15,
   5   "seed_neg": 80,
   6   "seed_total": 95,
   7   "seed_target_pos": 20,
   8   "seed_target_neg": 80,
   9   "queries_processed": 20,
  10   "queries_with_matches": 15,
  11   "token_usage": {
  12     "prompt_tokens": 68130,
  13     "completion_tokens": 25299,
  14     "total_tokens": 93429,
  15     "seed_prompt_tokens": 68130,
  16     "seed_completion_tokens": 25299,
  17     "seed_total_tokens": 93429,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/open_alex_crossref_small-518353c88415/run_state.json>>>
<<<FILE work/audit_results.json (8 lines)>>>
   1 {
   2   "records": 182059,
   3   "entities": 78186,
   4   "accepted_edges": 151938,
   5   "provenance_cells": 824840,
   6   "checks": "All source IDs covered exactly once; graph/source constraints, candidate containment and cell provenance passed",
   7   "source_supported_schema_exceptions": {}
   8 }
<<<END FILE work/audit_results.json>>>
<<<FILE work/baseline_stats.json (42 lines)>>>
   1 {
   2   "records": 182059,
   3   "entities": 80339,
   4   "candidate_pairs": 6525695,
   5   "matcher_positive": 148904,
   6   "accepted_edges": 147642,
   7   "source_conflict_edges_rejected": 1262,
   8   "cluster_size": {
   9     "3": 46259,
  10     "1": 24878,
  11     "2": 9202
  12   },
  13   "attribute_disagreement_clusters": {
  14     "id": 55461,
  15     "type": 15693,
  16     "referenced_works_count": 44342,
  17     "cited_by_count": 45475,
  18     "authors": 17327,
  19     "journal": 34152,
  20     "title": 7940,
  21     "issue": 609,
  22     "first_page": 81,
  23     "last_page": 101,
  24     "publication_year": 8943,
  25     "volume": 145
  26   },
  27   "threshold": 0.8,
  28   "missing_fused": {
  29     "id": 0,
  30     "type": 0,
  31     "title": 215,
  32     "authors": 222,
  33     "publication_year": 0,
  34     "journal": 17585,
  35     "volume": 19112,
  36     "issue": 42521,
  37     "first_page": 13262,
  38     "last_page": 13262,
  39     "referenced_works_count": 8932,
  40     "cited_by_count": 8932
  41   }
  42 }
<<<END FILE work/baseline_stats.json>>>
<<<FILE work/blocking_stats.json (66 lines)>>>
   1 {
   2   "exact_title": {
   3     "unique_additions": 131291,
   4     "largest_block": 14
   5   },
   6   "author_name_near_year": {
   7     "unique_additions": 1279249,
   8     "largest_block": 286
   9   },
  10   "venue_volume_page": {
  11     "unique_additions": 312,
  12     "largest_block": 10
  13   },
  14   "word": {
  15     "unique_additions": 1088334
  16   },
  17   "char": {
  18     "unique_additions": 1404913
  19   },
  20   "embedding": {
  21     "unique_additions": 2621596,
  22     "device": "cuda"
  23   },
  24   "total": 6525695,
  25   "all_possible": 11048486119,
  26   "source_pairs": {
  27     "crossref__dblp": 2178459,
  28     "crossref__open_alex": 2171494,
  29     "dblp__open_alex": 2175742
  30   },
  31   "per_source": {
  32     "crossref": {
  33       "zero_candidate": 0,
  34       "quantiles": [
  35         17.0,
  36         47.0,
  37         61.0,
  38         118.0,
  39         205.0,
  40         1418.0
  41       ]
  42     },
  43     "dblp": {
  44       "zero_candidate": 0,
  45       "quantiles": [
  46         7.0,
  47         47.0,
  48         61.0,
  49         116.0,
  50         207.0,
  51         2872.0
  52       ]
  53     },
  54     "open_alex": {
  55       "zero_candidate": 0,
  56       "quantiles": [
  57         15.0,
  58         47.0,
  59         61.0,
  60         117.0,
  61         200.0,
  62         1403.0
  63       ]
  64     }
  65   }
  66 }
<<<END FILE work/blocking_stats.json>>>
<<<FILE work/dblp_crossref_small.log (1 line)>>>
   1 labeling request 725776eff65c submitted; waiting for the harness…
<<<END FILE work/dblp_crossref_small.log>>>
<<<FILE work/dblp_open_alex_small.log (1 line)>>>
   1 labeling request ae4071e40485 submitted; waiting for the harness…
<<<END FILE work/dblp_open_alex_small.log>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795712623.5978534, "out": "dblp.npy", "n": 60591, "tokens": 3130143, "cost_usd": 0.062603}
   2 {"ts": 1795712624.7705257, "out": "crossref.npy", "n": 60749, "tokens": 2976120, "cost_usd": 0.059522}
   3 {"ts": 1795712624.8485389, "out": "open_alex.npy", "n": 60719, "tokens": 2995052, "cost_usd": 0.059901}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/feature_names.json (1 line)>>>
   1 ["title_ratio", "title_token_sort", "title_token_set", "title_jaccard", "title_containment", "title_exact", "title_prefix", "title_len_ratio", "title_min_len", "title_max_len", "title_missing", "author_name_jaccard", "author_name_containment", "author_tokens_jaccard", "author_tokens_containment", "author_string_ratio", "surname_jaccard", "surname_containment", "initial_jaccard", "author_min_count", "author_max_count", "author_missing", "year_equal", "year_diff", "venue_ratio", "venue_tokens", "venue_containment", "venue_missing", "type_equal", "left_source", "right_source", "embedding_cosine", "volume_equal", "volume_conflict", "volume_missing", "issue_equal", "issue_conflict", "issue_missing", "first_page_equal", "first_page_conflict", "first_page_missing", "last_page_equal", "last_page_conflict", "last_page_missing", "referenced_works_count_equal", "referenced_works_count_reldiff", "referenced_works_count_missing", "cited_by_count_equal", "cited_by_count_reldiff", "cited_by_count_missing"]
<<<END FILE work/feature_names.json>>>
<<<FILE work/features.log (34 lines)>>>
   1 Features 0 / 6525695
   2 Features 200000 / 6525695
   3 Features 400000 / 6525695
   4 Features 600000 / 6525695
   5 Features 800000 / 6525695
   6 Features 1000000 / 6525695
   7 Features 1200000 / 6525695
   8 Features 1400000 / 6525695
   9 Features 1600000 / 6525695
  10 Features 1800000 / 6525695
  11 Features 2000000 / 6525695
  12 Features 2200000 / 6525695
  13 Features 2400000 / 6525695
  14 Features 2600000 / 6525695
  15 Features 2800000 / 6525695
  16 Features 3000000 / 6525695
  17 Features 3200000 / 6525695
  18 Features 3400000 / 6525695
  19 Features 3600000 / 6525695
  20 Features 3800000 / 6525695
  21 Features 4000000 / 6525695
  22 Features 4200000 / 6525695
  23 Features 4400000 / 6525695
  24 Features 4600000 / 6525695
  25 Features 4800000 / 6525695
  26 Features 5000000 / 6525695
  27 Features 5200000 / 6525695
  28 Features 5400000 / 6525695
  29 Features 5600000 / 6525695
  30 Features 5800000 / 6525695
  31 Features 6000000 / 6525695
  32 Features 6200000 / 6525695
  33 Features 6400000 / 6525695
  34 Features complete 6525695 50
<<<END FILE work/features.log>>>
<<<FILE work/integration_stats.json (42 lines)>>>
   1 {
   2   "records": 182059,
   3   "entities": 78186,
   4   "candidate_pairs": 6525695,
   5   "matcher_positive": 153651,
   6   "accepted_edges": 151938,
   7   "source_conflict_edges_rejected": 1713,
   8   "cluster_size": {
   9     "3": 48349,
  10     "1": 22662,
  11     "2": 7175
  12   },
  13   "attribute_disagreement_clusters": {
  14     "id": 55524,
  15     "type": 15686,
  16     "referenced_works_count": 44685,
  17     "cited_by_count": 45853,
  18     "authors": 17606,
  19     "journal": 34621,
  20     "title": 9552,
  21     "issue": 595,
  22     "first_page": 50,
  23     "last_page": 62,
  24     "publication_year": 9361,
  25     "volume": 128
  26   },
  27   "threshold": 0.5,
  28   "missing_fused": {
  29     "id": 0,
  30     "type": 0,
  31     "title": 107,
  32     "authors": 221,
  33     "publication_year": 1,
  34     "journal": 16396,
  35     "volume": 17923,
  36     "issue": 40909,
  37     "first_page": 11744,
  38     "last_page": 11747,
  39     "referenced_works_count": 7172,
  40     "cited_by_count": 7172
  41   }
  42 }
<<<END FILE work/integration_stats.json>>>
<<<FILE work/labels_dblp_crossref.log (1 line)>>>
   1 labeling request 6aa6c8ff9564 submitted; waiting for the harness…
<<<END FILE work/labels_dblp_crossref.log>>>
<<<FILE work/labels_dblp_open_alex.log (42 lines)>>>
   1 labeling request eebf34c5d012 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL exit -9: 
   4 {
   5  "id": "eebf34c5d012",
   6  "ok": false,
   7  "error": "ADL exit -9: ",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/dblp.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_open_alex-eebf34c5d012/left_full.npy",
  15    "n_rows": 60591,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/open_alex.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/dblp_open_alex-eebf34c5d012/right_full.npy",
  21    "n_rows": 60719,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.0,
  26  "clamped": {
  27   "target_positives": 250
  28  },
  29  "note": "target_positives clamped 300->250",
  30  "quota_refunded": true,
  31  "invocation": 1,
  32  "quota": {
  33   "invocations_used": 1,
  34   "invocations_left": 11,
  35   "max_invocations": 12,
  36   "quota_refunds_used": 2,
  37   "max_quota_refunds": 3,
  38   "teacher_spend_usd": 0.0,
  39   "max_teacher_usd": 15.0,
  40   "teacher_usd_left": 15.0
  41  }
  42 }
<<<END FILE work/labels_dblp_open_alex.log>>>
<<<FILE work/labels_open_alex_crossref.log (42 lines)>>>
   1 labeling request 96b126f12794 submitted; waiting for the harness…
   2 
   3 LABELING FAILED: ADL exit -9: 
   4 {
   5  "id": "96b126f12794",
   6  "ok": false,
   7  "error": "ADL exit -9: ",
   8  "labels_csv": null,
   9  "n_labeled": 0,
  10  "n_positive": 0,
  11  "embeddings": {
  12   "left": {
  13    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/open_alex.csv",
  14    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/open_alex_crossref-96b126f12794/left_full.npy",
  15    "n_rows": 60719,
  16    "id_column": "id"
  17   },
  18   "right": {
  19    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/label_input/crossref.csv",
  20    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/papers/workspace/work/adl/runs/open_alex_crossref-96b126f12794/right_full.npy",
  21    "n_rows": 60749,
  22    "id_column": "id"
  23   }
  24  },
  25  "cost_usd": 0.0,
  26  "clamped": {
  27   "target_positives": 250
  28  },
  29  "note": "target_positives clamped 300->250",
  30  "quota_refunded": true,
  31  "invocation": 3,
  32  "quota": {
  33   "invocations_used": 2,
  34   "invocations_left": 10,
  35   "max_invocations": 12,
  36   "quota_refunds_used": 1,
  37   "max_quota_refunds": 3,
  38   "teacher_spend_usd": 0.0,
  39   "max_teacher_usd": 15.0,
  40   "teacher_usd_left": 15.0
  41  }
  42 }
<<<END FILE work/labels_open_alex_crossref.log>>>
<<<FILE work/model_config.json (66 lines)>>>
   1 {
   2   "origin": "self_labeled_anchors",
   3   "threshold": 0.5,
   4   "iterations": 488,
   5   "train_n": 60796,
   6   "validation_n": 15199,
   7   "training_only_missing_title_augmentations": 3086,
   8   "validation": {
   9     "precision": 0.9997727789138832,
  10     "recall": 1.0,
  11     "f1": 0.9998863765481195
  12   },
  13   "note": "These labels are our own conservative anchor judgments. Holdout metrics measure agreement with the anchor rules, not independent matching accuracy. Pending or failed teacher runs are not silently treated as labels.",
  14   "features": [
  15     "title_ratio",
  16     "title_token_sort",
  17     "title_token_set",
  18     "title_jaccard",
  19     "title_containment",
  20     "title_exact",
  21     "title_prefix",
  22     "title_len_ratio",
  23     "title_min_len",
  24     "title_max_len",
  25     "title_missing",
  26     "author_name_jaccard",
  27     "author_name_containment",
  28     "author_tokens_jaccard",
  29     "author_tokens_containment",
  30     "author_string_ratio",
  31     "surname_jaccard",
  32     "surname_containment",
  33     "initial_jaccard",
  34     "author_min_count",
  35     "author_max_count",
  36     "author_missing",
  37     "year_equal",
  38     "year_diff",
  39     "venue_ratio",
  40     "venue_tokens",
  41     "venue_containment",
  42     "venue_missing",
  43     "type_equal",
  44     "left_source",
  45     "right_source",
  46     "embedding_cosine",
  47     "volume_equal",
  48     "volume_conflict",
  49     "volume_missing",
  50     "issue_equal",
  51     "issue_conflict",
  52     "issue_missing",
  53     "first_page_equal",
  54     "first_page_conflict",
  55     "first_page_missing",
  56     "last_page_equal",
  57     "last_page_conflict",
  58     "last_page_missing",
  59     "referenced_works_count_equal",
  60     "referenced_works_count_reldiff",
  61     "referenced_works_count_missing",
  62     "cited_by_count_equal",
  63     "cited_by_count_reldiff",
  64     "cited_by_count_missing"
  65   ]
  66 }
<<<END FILE work/model_config.json>>>
<<<FILE work/open_alex_crossref_small.log (1 line)>>>
   1 labeling request 518353c88415 submitted; waiting for the harness…
<<<END FILE work/open_alex_crossref_small.log>>>
<<<FILE work/rebuild_baseline.log (56 lines)>>>
   1 Normalized 182059 records
   2 {
   3   "records": 182059,
   4   "entities": 80339,
   5   "candidate_pairs": 6525695,
   6   "matcher_positive": 148904,
   7   "accepted_edges": 147642,
   8   "source_conflict_edges_rejected": 1262,
   9   "cluster_size": {
  10     "3": 46259,
  11     "1": 24878,
  12     "2": 9202
  13   },
  14   "attribute_disagreement_clusters": {
  15     "id": 55461,
  16     "type": 15693,
  17     "referenced_works_count": 44342,
  18     "cited_by_count": 45475,
  19     "authors": 17327,
  20     "journal": 34152,
  21     "title": 7940,
  22     "issue": 609,
  23     "first_page": 81,
  24     "last_page": 101,
  25     "publication_year": 8943,
  26     "volume": 145
  27   },
  28   "threshold": 0.8,
  29   "missing_fused": {
  30     "id": 0,
  31     "type": 0,
  32     "title": 215,
  33     "authors": 222,
  34     "publication_year": 1,
  35     "journal": 17585,
  36     "volume": 19112,
  37     "issue": 42522,
  38     "first_page": 13272,
  39     "last_page": 13275,
  40     "referenced_works_count": 8932,
  41     "cited_by_count": 8932
  42   }
  43 }
  44 {
  45   "records": 182059,
  46   "entities": 80339,
  47   "accepted_edges": 147642,
  48   "provenance_cells": 840000,
  49   "checks": "All source IDs covered exactly once; graph/source constraints, candidate containment and cell provenance passed",
  50   "source_supported_schema_exceptions": {}
  51 }
  52 {
  53  "ok": true,
  54  "problems": [],
  55  "warnings": []
  56 }
<<<END FILE work/rebuild_baseline.log>>>
<<<FILE work/rebuild_final.log (56 lines)>>>
   1 Normalized 182059 records
   2 {
   3   "records": 182059,
   4   "entities": 78186,
   5   "candidate_pairs": 6525695,
   6   "matcher_positive": 153651,
   7   "accepted_edges": 151938,
   8   "source_conflict_edges_rejected": 1713,
   9   "cluster_size": {
  10     "3": 48349,
  11     "1": 22662,
  12     "2": 7175
  13   },
  14   "attribute_disagreement_clusters": {
  15     "id": 55524,
  16     "type": 15686,
  17     "referenced_works_count": 44685,
  18     "cited_by_count": 45853,
  19     "authors": 17606,
  20     "journal": 34621,
  21     "title": 9552,
  22     "issue": 595,
  23     "first_page": 50,
  24     "last_page": 62,
  25     "publication_year": 9361,
  26     "volume": 128
  27   },
  28   "threshold": 0.5,
  29   "missing_fused": {
  30     "id": 0,
  31     "type": 0,
  32     "title": 107,
  33     "authors": 221,
  34     "publication_year": 1,
  35     "journal": 16396,
  36     "volume": 17923,
  37     "issue": 40909,
  38     "first_page": 11744,
  39     "last_page": 11747,
  40     "referenced_works_count": 7172,
  41     "cited_by_count": 7172
  42   }
  43 }
  44 {
  45   "records": 182059,
  46   "entities": 78186,
  47   "accepted_edges": 151938,
  48   "provenance_cells": 824840,
  49   "checks": "All source IDs covered exactly once; graph/source constraints, candidate containment and cell provenance passed",
  50   "source_supported_schema_exceptions": {}
  51 }
  52 {
  53  "ok": true,
  54  "problems": [],
  55  "warnings": []
  56 }
<<<END FILE work/rebuild_final.log>>>
<<<FILE work/rebuild_test/work/taxonomy_coverage.csv (37 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 crossref,id,60749,60749,0,1.0
   3 crossref,type,60749,60749,0,1.0
   4 crossref,title,60716,60716,0,1.0
   5 crossref,authors,60709,60709,0,1.0
   6 crossref,publication_year,60749,60749,0,1.0
   7 crossref,journal,46705,46705,0,1.0
   8 crossref,volume,46558,46558,0,1.0
   9 crossref,issue,29620,29620,0,1.0
  10 crossref,first_page,55956,55956,0,1.0
  11 crossref,last_page,55956,55956,0,1.0
  12 crossref,referenced_works_count,60749,60749,0,1.0
  13 crossref,cited_by_count,60749,60749,0,1.0
  14 dblp,id,60591,60591,0,1.0
  15 dblp,type,60591,60591,0,1.0
  16 dblp,title,60386,60386,0,1.0
  17 dblp,authors,60254,60254,0,1.0
  18 dblp,publication_year,60591,60591,0,1.0
  19 dblp,journal,45093,45093,0,1.0
  20 dblp,volume,45094,45094,0,1.0
  21 dblp,issue,27789,27789,0,1.0
  22 dblp,first_page,5780,5780,0,1.0
  23 dblp,last_page,5780,5780,0,1.0
  24 dblp,referenced_works_count,0,0,0,
  25 dblp,cited_by_count,0,0,0,
  26 open_alex,id,60719,60719,0,1.0
  27 open_alex,type,60719,60719,0,1.0
  28 open_alex,title,60697,60697,0,1.0
  29 open_alex,authors,60713,60713,0,1.0
  30 open_alex,publication_year,60719,60719,0,1.0
  31 open_alex,journal,48590,48590,0,1.0
  32 open_alex,volume,46946,46946,0,1.0
  33 open_alex,issue,29412,29412,0,1.0
  34 open_alex,first_page,52232,52232,0,1.0
  35 open_alex,last_page,52232,52232,0,1.0
  36 open_alex,referenced_works_count,60719,60719,0,1.0
  37 open_alex,cited_by_count,60719,60719,0,1.0
<<<END FILE work/rebuild_test/work/taxonomy_coverage.csv>>>
<<<FILE work/rebuild_test/work/taxonomy_plan.json (12 lines)>>>
   1 {
   2   "references": "No external taxonomies; inline publication-type enum in target_schema.json",
   3   "aliases": {
   4     "journal-article": "article",
   5     "proceedings-article": "inproceedings",
   6     "book-chapter": "book-chapter"
   7   },
   8   "list_serialization": "JSON arrays",
   9   "unmapped_policy": "Preserve unknown nonempty types for audit; none observed",
  10   "text": "HTML entities and NFC, whitespace; remove presentational tags; remove DBLP author disambiguators",
  11   "missing": "Null and literal None/null/nan/N/A become empty; numeric zero preserved"
  12 }
<<<END FILE work/rebuild_test/work/taxonomy_plan.json>>>
<<<FILE work/rebuild_verification.json (17 lines)>>>
   1 {
   2   "fresh_submission_absent": true,
   3   "identical_files": 11,
   4   "sha256": {
   5     "blocking/candidates.csv": "bd3025ee8f749495bf91d2f2e7a5d1d0a60a6d30c293fef8de3b21ea58e77b7f",
   6     "correspondences.csv": "6ac94b5b2f17185757b043f06464d08bac2ec6bf36568faae673a88890c5f17a",
   7     "fused.csv": "4bfff33653a2f151be6c4d9e850e72060f846af0ac731efe030661e2e7feb02e",
   8     "fusion/provenance.csv": "05561a7e2b1f1bff2de58e601f06e4e81bd45fe3f45b82d5847114f248307189",
   9     "matching/scored_pairs.csv": "44ec60542e3f0b58a8fc2d49ac29971f6d2886cafe481601fb17c617775db5e3",
  10     "membership.csv": "2fc71e98d559e4d395f567853cf375a01ce5638328e15adbfab46815ac33f23a",
  11     "normalization/crossref.csv": "12e65e21fbf601d19b1dd520a41987ee450e22cc1be4eb1f73c4e2a78f02b83b",
  12     "normalization/dblp.csv": "0f0b4a9c5429a2e2c2ad02295c930f8d438843e74500e73486de4177e71b6fd6",
  13     "normalization/open_alex.csv": "f036e6c042cada85391c24fdceb3257e3667748daac29bf3dbee8edeeb73fdba",
  14     "report.md": "668bf54d15324a96cb562ef32e55d7b8b69aabefdacab2e6945cde2709876b1e",
  15     "sm_mapping.csv": "fc014b04bac43c2619e59eeb27320ae9710d31e610fb6ba4e1957a2f097b971e"
  16   }
  17 }
<<<END FILE work/rebuild_verification.json>>>
<<<FILE work/resolve.log (42 lines)>>>
   1 {
   2   "records": 182059,
   3   "entities": 80339,
   4   "candidate_pairs": 6525695,
   5   "matcher_positive": 148904,
   6   "accepted_edges": 147642,
   7   "source_conflict_edges_rejected": 1262,
   8   "cluster_size": {
   9     "3": 46259,
  10     "1": 24878,
  11     "2": 9202
  12   },
  13   "attribute_disagreement_clusters": {
  14     "id": 55461,
  15     "type": 15693,
  16     "referenced_works_count": 44342,
  17     "cited_by_count": 45475,
  18     "authors": 17327,
  19     "journal": 34152,
  20     "title": 7940,
  21     "issue": 609,
  22     "first_page": 81,
  23     "last_page": 101,
  24     "publication_year": 8943,
  25     "volume": 145
  26   },
  27   "threshold": 0.8,
  28   "missing_fused": {
  29     "id": 0,
  30     "type": 0,
  31     "title": 215,
  32     "authors": 222,
  33     "publication_year": 0,
  34     "journal": 17585,
  35     "volume": 19112,
  36     "issue": 42521,
  37     "first_page": 13262,
  38     "last_page": 13262,
  39     "referenced_works_count": 8932,
  40     "cited_by_count": 8932
  41   }
  42 }
<<<END FILE work/resolve.log>>>
<<<FILE work/retrieval.log (68 lines)>>>
   1 word 2499186
   2 char 3904099
   3 {
   4   "exact_title": {
   5     "unique_additions": 131291,
   6     "largest_block": 14
   7   },
   8   "author_name_near_year": {
   9     "unique_additions": 1279249,
  10     "largest_block": 286
  11   },
  12   "venue_volume_page": {
  13     "unique_additions": 312,
  14     "largest_block": 10
  15   },
  16   "word": {
  17     "unique_additions": 1088334
  18   },
  19   "char": {
  20     "unique_additions": 1404913
  21   },
  22   "embedding": {
  23     "unique_additions": 2621596,
  24     "device": "cuda"
  25   },
  26   "total": 6525695,
  27   "all_possible": 11048486119,
  28   "source_pairs": {
  29     "crossref__dblp": 2178459,
  30     "crossref__open_alex": 2171494,
  31     "dblp__open_alex": 2175742
  32   },
  33   "per_source": {
  34     "crossref": {
  35       "zero_candidate": 0,
  36       "quantiles": [
  37         17.0,
  38         47.0,
  39         61.0,
  40         118.0,
  41         205.0,
  42         1418.0
  43       ]
  44     },
  45     "dblp": {
  46       "zero_candidate": 0,
  47       "quantiles": [
  48         7.0,
  49         47.0,
  50         61.0,
  51         116.0,
  52         207.0,
  53         2872.0
  54       ]
  55     },
  56     "open_alex": {
  57       "zero_candidate": 0,
  58       "quantiles": [
  59         15.0,
  60         47.0,
  61         61.0,
  62         117.0,
  63         200.0,
  64         1403.0
  65       ]
  66     }
  67   }
  68 }
<<<END FILE work/retrieval.log>>>
<<<FILE work/small_labels.log (2 lines)>>>
   1 dblp_open_alex_small 2972 10805
   2 open_alex_crossref_small 2971 10666
<<<END FILE work/small_labels.log>>>
<<<FILE work/train_self.log (14 lines)>>>
   1 {
   2   "origin": "self_labeled_anchors",
   3   "threshold": 0.5,
   4   "iterations": 488,
   5   "train_n": 60796,
   6   "validation_n": 15199,
   7   "training_only_missing_title_augmentations": 3086,
   8   "validation": {
   9     "precision": 0.9997727789138832,
  10     "recall": 1.0,
  11     "f1": 0.9998863765481195
  12   },
  13   "note": "These labels are our own conservative anchor judgments. Holdout metrics measure agreement with the anchor rules, not independent matching accuracy. Pending or failed teacher runs are not silently treated as labels."
  14 }
<<<END FILE work/train_self.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 189,226,986 bytes; the same bytes as work/rebuild_test/submission/blocking/candidates.csv (shown once)
submission/correspondences.csv: 5,927,197 bytes; the same bytes as work/rebuild_test/submission/correspondences.csv (shown once)
submission/fused.csv: 21,760,030 bytes; the same bytes as work/rebuild_test/submission/fused.csv (shown once)
submission/fusion/provenance.csv: 45,198,543 bytes; the same bytes as work/rebuild_test/submission/fusion/provenance.csv (shown once)
submission/matching/scored_pairs.csv: 267,535,341 bytes; the same bytes as work/rebuild_test/submission/matching/scored_pairs.csv (shown once)
submission/membership.csv: 7,583,345 bytes; the same bytes as work/rebuild_test/submission/membership.csv (shown once)
submission/normalization/crossref.csv: 15,283,718 bytes; the same bytes as work/rebuild_test/submission/normalization/crossref.csv (shown once)
submission/normalization/dblp.csv: 14,028,920 bytes; the same bytes as work/rebuild_test/submission/normalization/dblp.csv (shown once)
submission/normalization/open_alex.csv: 15,437,121 bytes; the same bytes as work/rebuild_test/submission/normalization/open_alex.csv (shown once)
submission/report.md: 9,688 bytes; the same bytes as work/rebuild_test/submission/report.md (shown once)
work/adl/runs/dblp_crossref-6aa6c8ff9564/faiss_candidates.csv: 84,855,249 bytes; CSV, 1,401,225 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/dblp_crossref-6aa6c8ff9564/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-6aa6c8ff9564/prefiltered_left.csv: 12,352,465 bytes; CSV, 56,049 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/adl/runs/dblp_crossref-6aa6c8ff9564/prefiltered_left.npy: 57,394,304 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-6aa6c8ff9564/right_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/dblp_crossref-6aa6c8ff9564/right_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/dblp_crossref-6aa6c8ff9564/seed_labels_internal.csv: 4,199 bytes; CSV, 87 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/dblp_open_alex-eebf34c5d012/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/entity_definition.txt (shown once)
work/adl/runs/dblp_open_alex-eebf34c5d012/left_full.npy: 62,045,312 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex-eebf34c5d012/left_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/dblp_open_alex-eebf34c5d012/prefiltered_left.csv: 12,498,983 bytes; CSV, 56,739 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/adl/runs/dblp_open_alex-eebf34c5d012/prefiltered_left.npy: 58,100,864 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex-eebf34c5d012/right_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex-eebf34c5d012/right_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/dblp_open_alex_small-ae4071e40485/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/entity_definition.txt (shown once)
work/adl/runs/dblp_open_alex_small-ae4071e40485/faiss_candidates.csv: 2,417,572 bytes; CSV, 40,620 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/dblp_open_alex_small-ae4071e40485/left_full.npy: 3,043,456 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex_small-ae4071e40485/left_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/dblp_open_alex_small-ae4071e40485/prefiltered_left.csv: 587,758 bytes; CSV, 2,708 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/adl/runs/dblp_open_alex_small-ae4071e40485/prefiltered_left.npy: 2,773,120 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex_small-ae4071e40485/right_full.npy: 11,064,448 bytes; binary (.npy), not opened
work/adl/runs/dblp_open_alex_small-ae4071e40485/right_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/open_alex_crossref-96b126f12794/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/entity_definition.txt (shown once)
work/adl/runs/open_alex_crossref-96b126f12794/left_full.npy: 62,176,384 bytes; binary (.npy), not opened
work/adl/runs/open_alex_crossref-96b126f12794/left_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/open_alex_crossref-96b126f12794/prefiltered_left.csv: 14,179,886 bytes; CSV, 59,761 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/adl/runs/open_alex_crossref-96b126f12794/prefiltered_left.npy: 61,195,392 bytes; binary (.npy), not opened
work/adl/runs/open_alex_crossref-96b126f12794/right_full.npy: 62,207,104 bytes; binary (.npy), not opened
work/adl/runs/open_alex_crossref-96b126f12794/right_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/open_alex_crossref_small-518353c88415/entity_definition.txt: 257 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/entity_definition.txt (shown once)
work/adl/runs/open_alex_crossref_small-518353c88415/faiss_candidates.csv: 2,790,769 bytes; CSV, 43,935 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/open_alex_crossref_small-518353c88415/left_full.npy: 3,042,432 bytes; binary (.npy), not opened
work/adl/runs/open_alex_crossref_small-518353c88415/left_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/open_alex_crossref_small-518353c88415/prefiltered_left.csv: 689,166 bytes; CSV, 2,929 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/adl/runs/open_alex_crossref_small-518353c88415/prefiltered_left.npy: 2,999,424 bytes; binary (.npy), not opened
work/adl/runs/open_alex_crossref_small-518353c88415/right_full.npy: 10,922,112 bytes; binary (.npy), not opened
work/adl/runs/open_alex_crossref_small-518353c88415/right_schema_map.json: 310 bytes; the same bytes as work/adl/runs/dblp_crossref-6aa6c8ff9564/left_schema_map.json (shown once)
work/adl/runs/open_alex_crossref_small-518353c88415/seed_labels_internal.csv: 4,364 bytes; CSV, 95 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/baseline_scores.npy: 26,102,908 bytes; binary (.npy), not opened
work/candidates.npy: 52,205,688 bytes; binary (.npy), not opened
work/emb/crossref.npy: 62,207,104 bytes; binary (.npy), not opened
work/emb/dblp.npy: 62,045,312 bytes; binary (.npy), not opened
work/emb/dblp_crossref_small_left.npy: 3,044,480 bytes; binary (.npy), not opened
work/emb/dblp_crossref_small_right.npy: 11,153,536 bytes; binary (.npy), not opened
work/emb/dblp_open_alex_small_left.npy: 3,043,456 bytes; binary (.npy), not opened
work/emb/dblp_open_alex_small_right.npy: 11,064,448 bytes; binary (.npy), not opened
work/emb/open_alex.npy: 62,176,384 bytes; binary (.npy), not opened
work/emb/open_alex_crossref_small_left.npy: 3,042,432 bytes; binary (.npy), not opened
work/emb/open_alex_crossref_small_right.npy: 10,922,112 bytes; binary (.npy), not opened
work/embed_crossref.log: 5,506 bytes; text, 239 lines
work/embed_dblp.log: 5,479 bytes; text, 238 lines
work/embed_open_alex.log: 5,507 bytes; text, 239 lines
work/feature_importance.json: 2,566 bytes; JSON list of 50 items, the first a list
work/features.npy: 1,305,139,128 bytes; binary (.npy), not opened
work/label_input/crossref.csv: 14,372,473 bytes; CSV, 60,749 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/label_input/dblp.csv: 13,362,409 bytes; CSV, 60,591 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/label_input/open_alex.csv: 14,465,607 bytes; CSV, 60,719 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/matcher.cbm: 574,584 bytes; not UTF-8 text, not shown
work/rebuild_final_verified.log: 1,228 bytes; the same bytes as work/rebuild_final.log (shown once)
work/rebuild_test.log: 1,228 bytes; the same bytes as work/rebuild_final.log (shown once)
work/rebuild_test/submission/blocking/candidates.csv: 189,226,986 bytes; CSV, 6,525,695 data rows; header: id1,id2
work/rebuild_test/submission/correspondences.csv: 5,927,197 bytes; CSV, 151,938 data rows; header: id1,id2,score
work/rebuild_test/submission/fused.csv: 21,760,030 bytes; CSV, 78,186 data rows; header: _id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/rebuild_test/submission/fusion/provenance.csv: 45,198,543 bytes; CSV, 824,840 data rows; header: _id,attribute,record_ids
work/rebuild_test/submission/matching/scored_pairs.csv: 267,535,341 bytes; CSV, 6,525,695 data rows; header: id1,id2,score,decision
work/rebuild_test/submission/membership.csv: 7,583,345 bytes; CSV, 182,059 data rows; header: record_id,source,cluster_id
work/rebuild_test/submission/normalization/crossref.csv: 15,283,718 bytes; CSV, 60,749 data rows; header: record_id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/rebuild_test/submission/normalization/dblp.csv: 14,028,920 bytes; CSV, 60,591 data rows; header: record_id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/rebuild_test/submission/normalization/open_alex.csv: 15,437,121 bytes; CSV, 60,719 data rows; header: record_id,id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/rebuild_test/submission/sm_mapping.csv: 1,381 bytes; the same bytes as submission/sm_mapping.csv (shown once)
work/rebuild_test/task: a symbolic link, not followed
work/rebuild_test/work/audit.py: 2,926 bytes; the same bytes as work/audit.py (shown once)
work/rebuild_test/work/audit_results.json: 273 bytes; the same bytes as work/audit_results.json (shown once)
work/rebuild_test/work/blocking_stats.json: a symbolic link, not followed
work/rebuild_test/work/candidates.npy: a symbolic link, not followed
work/rebuild_test/work/features.npy: a symbolic link, not followed
work/rebuild_test/work/features.py: 4,215 bytes; the same bytes as work/features.py (shown once)
work/rebuild_test/work/integration_stats.json: 877 bytes; the same bytes as work/integration_stats.json (shown once)
work/rebuild_test/work/label_input/crossref.csv: 14,372,473 bytes; the same bytes as work/label_input/crossref.csv (shown once)
work/rebuild_test/work/label_input/dblp.csv: 13,362,409 bytes; the same bytes as work/label_input/dblp.csv (shown once)
work/rebuild_test/work/label_input/open_alex.csv: 14,465,607 bytes; the same bytes as work/label_input/open_alex.csv (shown once)
work/rebuild_test/work/matcher.cbm: a symbolic link, not followed
work/rebuild_test/work/model_config.json: a symbolic link, not followed
work/rebuild_test/work/pipeline.py: 3,805 bytes; the same bytes as work/pipeline.py (shown once)
work/rebuild_test/work/rebuild.sh: 368 bytes; the same bytes as work/rebuild.sh (shown once)
work/rebuild_test/work/scores.npy: 26,102,908 bytes; binary (.npy), not opened
work/rebuild_test/work/source_profile.json: 4,056 bytes; JSON object of 3 keys, the first key "crossref", values object
work/report.py: 11,928 bytes; the same bytes as work/rebuild_test/work/report.py (shown once)
work/resolve.py: 9,669 bytes; the same bytes as work/rebuild_test/work/resolve.py (shown once)
work/retrieval.py: 4,406 bytes; the same bytes as work/rebuild_test/work/retrieval.py (shown once)
work/review_samples.json: 316,799 bytes; JSON object of 3 keys, the first key "accepted_weak_title", values list
work/review_samples.txt: 17,075 bytes; text, 141 lines
work/scores.npy: 26,102,908 bytes; binary (.npy), not opened
work/self_labels_train.csv: 1,883,361 bytes; CSV, 60,796 data rows; header: id1,id2,label
work/self_labels_val.csv: 471,247 bytes; CSV, 15,199 data rows; header: id1,id2,label
work/small_label_input/dblp_crossref_small_left.csv: 639,656 bytes; CSV, 2,973 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/small_label_input/dblp_crossref_small_right.csv: 2,578,496 bytes; CSV, 10,892 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/small_label_input/dblp_open_alex_small_left.csv: 637,966 bytes; CSV, 2,972 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/small_label_input/dblp_open_alex_small_right.csv: 2,569,478 bytes; CSV, 10,805 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/small_label_input/open_alex_crossref_small_left.csv: 702,939 bytes; CSV, 2,971 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/small_label_input/open_alex_crossref_small_right.csv: 2,501,813 bytes; CSV, 10,666 data rows; header: id,type,title,authors,publication_year,journal,volume,issue,first_page,last_page,referenced_works_count,cited_by_count
work/source_profile.json: 4,056 bytes; the same bytes as work/rebuild_test/work/source_profile.json (shown once)
work/taxonomy_coverage.csv: 1,364 bytes; the same bytes as work/rebuild_test/work/taxonomy_coverage.csv (shown once)
work/taxonomy_plan.json: 547 bytes; the same bytes as work/rebuild_test/work/taxonomy_plan.json (shown once)