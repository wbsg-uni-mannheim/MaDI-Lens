#!/usr/bin/env python3
"""Deterministic scholarly-publication integration pipeline."""
import csv
import html
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUB = ROOT / 'submission'
WORK = ROOT / 'work'
SOURCES = ['crossref', 'dblp', 'open_alex']
SCHEMA = json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
ATTRS = list(SCHEMA)
MAPS = {
 'crossref': ['id','work_type','title_text','contributor_names','issued_year','container_title','volume_id','issue_id','page_first','page_last','reference_total','cited_total'],
 'dblp': ['id','entry_type','publication_title','author_list','pub_year','venue_name','volume_no','issue_no','page_start','page_finish',None,None],
 'open_alex': ['id','work_kind','display_title','authors_list','year_published','source_name','volume_tag','issue_tag','start_page','end_page','refs_count','citations_count'],
}
TYPES = {'journal-article':'article','proceedings-article':'inproceedings','book-chapter':'book-chapter'}

def write_csv(path, header, rows):
 path.parent.mkdir(parents=True,exist_ok=True)
 tmp = path.with_suffix(path.suffix+'.tmp')
 with tmp.open('w',newline='') as f:
  w=csv.writer(f); w.writerow(header); w.writerows(rows)
 tmp.replace(path)

def clean(v):
 if v is None:return ''
 s=unicodedata.normalize('NFC',html.unescape(str(v)))
 if s.strip().lower() in ('none','null','nan','n/a'):return ''
 return re.sub(r'\s+',' ',s).strip()

def normalize_value(a,v):
 if a=='authors':
  if not v:return ''
  names=[re.sub(r'\s+\d{4}$','',clean(x)) for x in v]
  return json.dumps(list(dict.fromkeys(n for n in names if n)),ensure_ascii=False)
 s=clean(v)
 if a=='type':return TYPES.get(s,s)
 if a=='title':
  s=re.sub(r'</?(?:jats:)?(?:italic|bold|i|b|p|title|sub|sup)[^>]*>','',s)
 if a in ('publication_year','referenced_works_count','cited_by_count') and s:
  try:return str(int(float(s)))
  except ValueError:return ''
 return s

def normalize():
 rows=[]; coverage=[]; profile={}
 for src in SOURCES:
  raw=[json.loads(l) for l in (ROOT/f'task/input/data/{src}.jsonl').open()]
  norm=[{a:normalize_value(a,r.get(c)) if c else '' for a,c in zip(ATTRS,MAPS[src])} for r in raw]
  rows.extend((src,r) for r in norm)
  write_csv(SUB/f'normalization/{src}.csv',['record_id']+ATTRS,([r['id']]+[r[a] for a in ATTRS] for r in norm))
  write_csv(WORK/f'label_input/{src}.csv',ATTRS,([r[a] for a in ATTRS] for r in norm))
  profile[src]={k:{'missing':sum(not r.get(k) for r in raw),'types':dict(Counter(type(r.get(k)).__name__ for r in raw))} for k in raw[0]}
  for a in ATTRS:
   n=sum(bool(r[a]) for r in norm)
   valid=sum(bool(r[a]) and (a!='type' or r[a] in SCHEMA['type']['enum']) for r in norm)
   coverage.append([src,a,n,valid,n-valid,valid/n if n else ''])
 write_csv(SUB/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],([s,c,'papers',a,1] for s in SOURCES for a,c in zip(ATTRS,MAPS[s]) if c))
 write_csv(WORK/'taxonomy_coverage.csv',['source','attribute','non_null','canonical','unmapped','canonical_rate'],coverage)
 (WORK/'source_profile.json').write_text(json.dumps(profile,indent=2))
 (WORK/'taxonomy_plan.json').write_text(json.dumps({'references':'No external taxonomies; inline publication-type enum in target_schema.json','aliases':TYPES,'list_serialization':'JSON arrays','unmapped_policy':'Preserve unknown nonempty types for audit; none observed','text':'HTML entities and NFC, whitespace; remove presentational tags; remove DBLP author disambiguators','missing':'Null and literal None/null/nan/N/A become empty; numeric zero preserved'},indent=2))
 print('Normalized',len(rows),'records',flush=True)
 return rows

if __name__=='__main__':
 normalize()
