#!/usr/bin/env python3
"""Validate populated target values and trace every fused value to its members."""
import csv,json,re,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
props=json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties']
attrs=list(props)
missing=collections.Counter()
def validate(r,where):
 for a,p in props.items():
  s=r[a]
  if not s:
   missing[where,a]+=1;continue
  if p['type']=='integer':
   assert re.fullmatch(r'-?\d+',s),(where,a,s)
   assert p['minimum']<=int(s)<=p['maximum'],(where,a,s)
  elif p['type']=='array':
   v=json.loads(s)
   assert isinstance(v,list) and p['minItems']<=len(v)<=p['maxItems'],(where,a,s)
   assert all(isinstance(n,str) and p['items']['minLength']<=len(n)<=p['items']['maxLength'] for n in v),(where,a,s)
  else:
   assert p.get('minLength',0)<=len(s)<=p.get('maxLength',10**10),(where,a,s)
   if 'enum' in p:assert s in p['enum'],(where,a,s)
   if 'pattern' in p:assert re.fullmatch(p['pattern'],s),(where,a,s)
normalized={}
for src in ['crossref','dblp','open_alex']:
 with open(ROOT/f'submission/normalization/{src}.csv') as f:
  dr=csv.DictReader(f);assert dr.fieldnames==['record_id']+attrs
  for r in dr:
   assert r['record_id']==r['id'];validate(r,src);normalized[r['record_id']]=r
members=collections.defaultdict(set)
for r in csv.DictReader(open(ROOT/'submission/membership.csv')):members[r['cluster_id']].add(r['record_id'])
fused={}
with open(ROOT/'submission/fused.csv') as f:
 dr=csv.DictReader(f);assert dr.fieldnames==['_id']+attrs
 for r in dr:
  validate(r,'fused');assert r['id']==r['_id'] and r['id'] in members[r['_id']]
  fused[r['_id']]=r
expected={(cid,a) for cid,r in fused.items() for a in attrs if r[a]}
seen=set()
for r in csv.DictReader(open(ROOT/'submission/fusion/provenance.csv')):
 cid,a=r['_id'],r['attribute'];key=cid,a
 assert key not in seen and key in expected;seen.add(key)
 ids=r['record_ids'].split('|');assert ids and set(ids)<=members[cid]
 for rid in ids:assert normalized[rid][a]==fused[cid][a],(cid,a,rid)
assert seen==expected
for cid,r in fused.items():
 if not r['title']:assert not any(normalized[rid]['title'] for rid in members[cid])
print('Populated target values passed type, enum, pattern, length and integer-domain checks.')
print('Every nonempty fused value is exactly traceable to its normalized member provenance:',len(seen),'values.')
print('Unavoidable all-member-missing fused titles:',missing['fused','title'])
print('Fused missing values:',{a:missing['fused',a] for a in attrs})
