The files of workspace/work/ and workspace/submission/ as the run left them (126 files; pylibs/, bin/ and __pycache__/ left out). 48 files follow in full, each line with its number; then one line of facts per other file (78).
<<<FILE work/rebuild.sh (10 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 ROOT="$(cd "$(dirname "$0")/.." && pwd)"
   4 PYTHON=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   5 cd "$ROOT"
   6 export OPENBLAS_NUM_THREADS=4 OMP_NUM_THREADS=4 MKL_NUM_THREADS=4
   7 "$PYTHON" -I work/pipeline.py
   8 "$PYTHON" -I work/diagnose.py
   9 "$PYTHON" -I work/write_report.py
  10 "$PYTHON" -I scripts/self_check.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (43 lines)>>>
   1 #!/usr/bin/env python3
   2 import collections,csv,json,sys
   3 from pathlib import Path
   4 import numpy as np
   5 ROOT=Path(__file__).resolve().parent.parent
   6 sys.path.insert(0,str(ROOT/'work'))
   7 import pipeline as p
   8 rows=[]
   9 for s in p.SOURCES:
  10     rows += [dict(r,source=s) for r in csv.DictReader((p.SUB/'normalization'/f'{s}.csv').open())]
  11 lookup={r['id']:i for i,r in enumerate(rows)}
  12 c=np.load(p.WORK/'candidate_features.npz'); pairs=c['pairs']; X=c['X']
  13 if (p.WORK/'matcher.joblib').exists():
  14     import joblib
  15     m=joblib.load(p.WORK/'matcher.joblib'); scores=sum(w*model.predict_proba(X)[:,1] for w,model in m['models'])
  16 else:
  17     scores=np.maximum(X[:,3],X[:,10])*.55+X[:,26]*.2+X[:,27]*.1+(X[:,29]==1)*.075+(X[:,30]==1)*.075
  18 membership={r['record_id']:r['cluster_id'] for r in csv.DictReader((p.SUB/'membership.csv').open())}
  19 outputs=collections.defaultdict(list)
  20 for source in ['forbes','fullcontact']:
  21     for target in ['dbpedia','forbes']:
  22         if source==target: continue
  23         candidate=collections.defaultdict(list)
  24         for k,(i,j) in enumerate(pairs):
  25             if rows[i]['source']==target and rows[j]['source']==source: candidate[j].append((float(scores[k]),int(i),k))
  26         for i,vals in candidate.items():
  27             vals.sort(reverse=True)
  28             for rank,(score,j,k) in enumerate(vals[:3]):
  29                 r,s=rows[i],rows[j]
  30                 outputs[f'{source}_{target}'].append(dict(id1=r['id'],id2=s['id'],rank=rank+1,score=round(score,4),name1=r['name'],name2=s['name'],country1=r['country'],country2=s['country'],city1=r['city'],city2=s['city'],founded1=r['founded'],founded2=s['founded'],lexical=round(float(X[k,3]),3),core=round(float(X[k,10]),3),char=round(float(X[k,26]),3),embedding=round(float(X[k,27]),3),clustered=int(membership[r['id']]==membership[s['id']])))
  31 for name,data in outputs.items():
  32     data.sort(key=lambda r:(r['rank'],-r['score'],r['id1']))
  33     p.write_csv(p.WORK/f'review_{name}.csv',list(data[0]),data)
  34 # Accepted edges with nonexact source names.
  35 accepted=[]
  36 for edge in csv.DictReader((p.SUB/'correspondences.csv').open()):
  37     i,j=lookup[edge['id1']],lookup[edge['id2']]
  38     r,s=rows[i],rows[j]
  39     if p.namekey(r['name'])!=p.namekey(s['name']):
  40         accepted.append(dict(edge,name1=r['name'],name2=s['name'],country1=r['country'],country2=s['country'],city1=r['city'],city2=s['city']))
  41 accepted.sort(key=lambda r:float(r['score']))
  42 p.write_csv(p.WORK/'review_accepted.csv',list(accepted[0]) if accepted else ['id1','id2'],accepted)
  43 print('review files', {k:len(v) for k,v in outputs.items()},'nonexact accepted',len(accepted))
<<<END FILE work/audit.py>>>
<<<FILE work/diagnose.py (72 lines)>>>
   1 #!/usr/bin/env python3
   2 """Validate the emitted records, graph, categories and per-cell provenance."""
   3 import collections
   4 import csv
   5 import datetime
   6 import json
   7 from pathlib import Path
   8 import re
   9 import sys
  10 ROOT=Path(__file__).resolve().parent.parent
  11 sys.path.insert(0,str(ROOT/'work'))
  12 import pipeline as p
  13 
  14 def read(path):
  15     return list(csv.DictReader(path.open()))
  16 
  17 norm={s:read(p.SUB/'normalization'/f'{s}.csv') for s in p.SOURCES}
  18 records={r['record_id']:(s,r) for s,rs in norm.items() for r in rs}
  19 raw=p.load_sources()
  20 errors=[]
  21 for source,rs in norm.items():
  22     col=next(c for c,a in p.MAPPING[source].items() if a=='id')
  23     expected=[r[col] for r in raw[source]]
  24     if [r['record_id'] for r in rs]!=expected: errors.append(f'{source}: normalization id/row coverage')
  25 members=read(p.SUB/'membership.csv')
  26 fused=read(p.SUB/'fused.csv')
  27 fm={r['_id']:r for r in fused}
  28 mg=collections.defaultdict(list)
  29 for r in members:
  30     mg[r['cluster_id']].append(r['record_id'])
  31 if collections.Counter(r['record_id'] for r in members)!=collections.Counter(records.keys()): errors.append('membership coverage or duplicates')
  32 if set(mg)!=set(fm): errors.append('membership/fused entity ids do not join')
  33 countries={r['Country Name'] for r in read(p.TAX/'CLDR_Country_Taxonomy.csv')}
  34 industries={r['Industry Name'] for r in read(p.TAX/'GICS_Industry_Taxonomy.csv')}
  35 for dataset,rs in list(norm.items())+[('fused',fused)]:
  36     for r in rs:
  37         for attr,tax in [('country',countries),('industry',industries)]:
  38             if r[attr] and r[attr] not in tax: errors.append(f'{dataset}: invalid {attr} {r[attr]}')
  39         for attr in ['assets','revenue']:
  40             if r[attr] and not re.fullmatch(r'\d+',r[attr]): errors.append(f'{dataset}: noninteger {attr}')
  41         if r['founded']:
  42             try: datetime.date.fromisoformat(r['founded'])
  43             except ValueError: errors.append(f'{dataset}: invalid date')
  44         if r['keypeople']:
  45             people=json.loads(r['keypeople'])
  46             if not isinstance(people,list) or not all(isinstance(x,str) and x for x in people): errors.append(f'{dataset}: invalid founder array')
  47 provenance=read(p.SUB/'fusion/provenance.csv')
  48 for r in provenance:
  49     if r['_id'] not in fm: errors.append('provenance unknown entity'); continue
  50     chosen=fm[r['_id']][r['attribute']]
  51     for rid in r['record_ids'].split('|'):
  52         if rid not in mg[r['_id']]: errors.append('provenance value from nonmember')
  53         elif not records[rid][1][r['attribute']]: errors.append('provenance contributor missing value')
  54     if not any(records[rid][1][r['attribute']]==chosen for rid in r['record_ids'].split('|')): errors.append('fused value not found in normalized provenance')
  55 candidates={(r['id1'],r['id2']) for r in read(p.SUB/'blocking/candidates.csv')}
  56 scored=read(p.SUB/'matching/scored_pairs.csv')
  57 score_map={(r['id1'],r['id2']):r for r in scored}
  58 if set(score_map)!=candidates or len(scored)!=len(candidates): errors.append('candidates/scored pairs differ or duplicate')
  59 correspondences=read(p.SUB/'correspondences.csv')
  60 assignment={r['record_id']:r['cluster_id'] for r in members}
  61 edge_counts=collections.Counter()
  62 for edge in correspondences:
  63     a,b=edge['id1'],edge['id2']
  64     if (a,b) not in candidates: errors.append('correspondence missing from candidates')
  65     if score_map[(a,b)]['decision']!='1': errors.append('correspondence has negative pairwise decision')
  66     if records[a][0]==records[b][0]: errors.append('same-source correspondence')
  67     if assignment[a]!=assignment[b]: errors.append('accepted edge crosses clusters')
  68     edge_counts[':'.join(sorted([records[a][0],records[b][0]]))]+=1
  69 stats={'source_sizes':{s:len(rs) for s,rs in norm.items()},'membership_rows':len(members),'entities':len(fused),'candidates':len(candidates),'scored_pairs':len(scored),'pairwise_accepted':sum(r['decision']=='1' for r in scored),'accepted_edges':len(correspondences),'edges_by_source_pair':dict(edge_counts),'cluster_sizes':dict(collections.Counter(map(len,mg.values()))),'singletons':sum(len(v)==1 for v in mg.values()),'source_combinations':dict(collections.Counter('+'.join(sorted({records[rid][0] for rid in ids})) for ids in mg.values())),'within_source_multiplicity':sum(len({records[rid][0] for rid in ids})<len(ids) for ids in mg.values()),'provenance_cells':len(provenance),'errors':errors[:50]}
  70 p.write_json(p.WORK/'diagnostics.json',stats)
  71 print(json.dumps(stats,indent=2))
  72 if errors: raise SystemExit(1)
<<<END FILE work/diagnose.py>>>
<<<FILE work/make_judgments.py (86 lines)>>>
   1 #!/usr/bin/env python3
   2 """Save analyst judgments from the initial source-only candidate review.
   3 
   4 These are our own judgments, not external truth and not teacher validation labels.
   5 The review set consists of the strongest unmerged lexical candidate for a Forbes
   6 record in the initial baseline. Entity boundaries follow the task definition.
   7 """
   8 import csv
   9 from pathlib import Path
  10 ROOT=Path(__file__).resolve().parent.parent
  11 W=ROOT/'work'
  12 review=list(csv.DictReader((W/'initial_review_forbes_dbpedia.csv').open()))
  13 selected=[r for r in review if r['rank']=='1' and r['clustered']=='0' and float(r['score'])>.65]
  14 assert len(selected)==294, 'The initial review artifact must not be replaced before this script runs.'
  15 # Unambiguous spelling/abbreviation/official-name variants inspected by the analyst.
  16 positive={0,1,5,6,7,8,9,10,11,13,15,17,21,23,24,26,29,30,33,43,50,65,71,72,100,129,144,146,152,167,174,188,249}
  17 judgments=[]
  18 for i,r in enumerate(selected):
  19     y=int(i in positive)
  20     reason='Same company: transparent spelling, acronym expansion or official-name variant' if y else 'Different individually reported company, group member, subsidiary, brand or name lookalike'
  21     judgments.append(dict(id1=r['id1'],id2=r['id2'],label=y,reason=reason,name1=r['name1'],name2=r['name2']))
  22 # Additional clearly contradicted baseline merges, identified from all member fields.
  23 manual_negatives=[
  24  ('db:GE_Energy','fb:oge-energy','Different company name; energy lookalike'),
  25  ('db:REWE_Group','fb:rwe-group','Retail group versus electric utility'),
  26  ('db:S_Group','fc:1301','S Group versus S3 Group'),
  27  ('db:Alfa_Group','fb:alfa','Russian investment group versus Mexican industrial company'),
  28  ('db:Crown_International','fb:crown-holdings','Audio equipment versus packaging'),
  29  ('db:Crown_International','fc:241','Crown International is not Crown Holding'),
  30  ('db:China_Railway_Corporation','fb:china-railway-group','Railway operator versus separately reported construction group'),
  31  ('db:China_State_Construction_International_Holdings','fb:china-state-construction','International listed group member versus overall construction company'),
  32  ('db:Deutsch_Group','fc:1485','US advertising company versus French connector company'),
  33  ("db:K's_Holdings_Corporation",'fb:k-plus-s','Japanese retailer versus chemical company'),
  34  ('db:Metro_AG','fb:metro-inc','German retailer versus Canadian retailer'),
  35  ('db:Metro_Inc.','fb:metro-group','Canadian retailer versus German retailer'),
  36  ('db:Metro_Inc.','fc:507','Canadian Metro versus German Metro Group'),
  37  ('db:Orient_Group','fb:orient','Chinese conglomerate versus Japanese consumer finance'),
  38  ('db:Popular_Holdings','fb:popular','Singapore bookseller versus financial institution'),
  39  ('db:Sampo_Corporation','fb:sampo','Taiwanese corporation versus Finnish insurance company'),
  40  ('db:Sampo_Corporation','fc:641','Taiwanese Sampo Corporation is not Sampo plc'),
  41  ('db:Toho','fb:toho-holdings','Film company versus pharmaceutical company'),
  42  ('db:Viacom_International','fb:viacom','Group subsidiary is not listed Viacom parent'),
  43  ('db:Viacom_International','fc:794','Group subsidiary is not Viacom Inc.'),
  44  ('db:Viacom_International','fc:1295','Group subsidiary is not Viacom Inc.'),
  45  ('fb:merck-co','fc:923','US Merck versus separately reported German Merck'),
  46  ('fb:heineken-holding','fc:741','Listed holding company is not the operating company'),
  47  ('fb:itochu','fc:434','ITOCHU International is a regional group member'),
  48  ('db:Bayer_Corporation','fb:bayer','US subsidiary with 1954 founding is not global Bayer'),
  49  ('db:Bayer_Corporation','fc:139','1954 US subsidiary versus 1863 German company'),
  50  ('db:EDF_Incorporated','fb:edf','US EDF Incorporated versus French electric utility'),
  51  ('db:EDF_Incorporated','fc:281','US EDF Incorporated versus French electric utility'),
  52  ('db:Maxis','fb:maxis','US game company versus Malaysian telecom company'),
  53  ('fb:icbc','fc:408','Chinese bank versus Canadian ICBC'),
  54  ('db:BBMG','fc:1','Chinese company versus Brooklyn profile with a different founder'),
  55  ('fb:bbmg','fc:1','Chinese materials company versus Brooklyn profile'),
  56  ('db:CSR_Corporation_Limited','fc:242','Chinese railway company versus UK CSR'),
  57  ('fb:csr','fc:242','Chinese railway company versus UK CSR'),
  58  ('db:Novatek','fc:549','Russian oil and gas company versus US Provo profile'),
  59  ('fb:novatek','fc:549','Russian oil and gas company versus US Provo profile'),
  60  ('fb:industrial-bank','fc:415','Chinese bank versus Washington bank'),
  61  ('fb:pandora','fc:573','Danish consumer goods company versus Oakland profile'),
  62  ('db:Globus_(company)','fc:966','Swiss retailer versus German retailer'),
  63  ('fb:bae-systems','fc:127','US BAE Systems Inc. subsidiary versus UK global company')
  64 ]
  65 def resolve(x):
  66     prefix,value=x.split(':',1)
  67     return {'db':'http://dbpedia.org/resource/','fb':'http://www.forbes.com/companies/','fc':'fullcontact_'}[prefix]+value+('/' if prefix=='fb' else '')
  68 for a,b,reason in manual_negatives:
  69     judgments.append(dict(id1=resolve(a),id2=resolve(b),label=0,reason=reason,name1='',name2=''))
  70 ids={}
  71 for s,c in [('dbpedia','entity_uri'),('forbes','forbes_url'),('fullcontact','Attribute_1')]:
  72     for row in csv.DictReader((ROOT/'task/input/data'/f'{s}.csv').open()): ids[row[c]]=row
  73 for r in judgments:
  74     assert r['id1'] in ids,r['id1']
  75     assert r['id2'] in ids,r['id2']
  76 # A repeated pair must have one consistent judgment.
  77 unique={}
  78 for r in judgments:
  79     pair=tuple(sorted((r['id1'],r['id2'])))
  80     if pair in unique: assert unique[pair]['label']==r['label'],pair
  81     unique[pair]=r
  82 path=W/'analyst_judgments.csv'
  83 with path.open('w',newline='') as f:
  84     writer=csv.DictWriter(f,fieldnames=['id1','id2','label','reason','name1','name2'])
  85     writer.writeheader(); writer.writerows(unique.values())
  86 print('Saved',len(unique),'analyst judgments to',path)
<<<END FILE work/make_judgments.py>>>
<<<FILE work/pipeline.py (505 lines)>>>
   1 #!/usr/bin/env python3
   2 """Offline, deterministic company integration; training is a separate command."""
   3 import argparse
   4 import ast
   5 import collections
   6 import csv
   7 import datetime
   8 import hashlib
   9 import html
  10 import itertools
  11 import json
  12 import math
  13 import os
  14 from pathlib import Path
  15 import re
  16 import unicodedata
  17 from urllib.parse import unquote
  18 
  19 import joblib
  20 import numpy as np
  21 from rapidfuzz import fuzz
  22 from rapidfuzz.distance import JaroWinkler, Levenshtein
  23 from sklearn.feature_extraction.text import TfidfVectorizer
  24 
  25 ROOT = Path(__file__).resolve().parent.parent
  26 WORK = ROOT / 'work'
  27 SUB = ROOT / 'submission'
  28 DATA = ROOT / 'task/input/data'
  29 TAX = ROOT / 'task/input/schemamatching'
  30 SOURCES = ['dbpedia', 'forbes', 'fullcontact']
  31 MAPPING = {
  32     'dbpedia': {'entity_uri':'id','org_name':'name','established':'founded','nation':'country','headquarters':'city','sector':'industry','total_assets_val':'assets','annual_income':'revenue','keypeople_name':'keypeople'},
  33     'forbes': {'forbes_url':'id','company':'name','region':'country','business_segment':'industry','asset_value':'assets','sales_figure':'revenue'},
  34     'fullcontact': {'Attribute_1':'id','Attribute_2':'name','Attribute_3':'country','Attribute_4':'city','Attribute_5':'keypeople','Attribute_6':'founded'},
  35 }
  36 ATTRS = list(json.loads((TAX/'target_schema.json').read_text())['properties'])
  37 LEGAL = r'(?:incorporated|inc|corporation|corp|limited|ltd|llc|l\.?l\.?p|plc|p\.?l\.?c|gmbh|aktiengesellschaft|ag|sarl|sas|s\.?a\.?b?\.?\s+de\s+c\.?v\.?|s\.?p\.?a\.?|s\.?r\.?l\.?|s\.?a\.?|s\.?e\.?|n\.?v\.?|b\.?v\.?|pte|pty|co\.?|company|sdn\s+bhd|bhd|berhad|ab|a/s|a\.s\.|as|asa|oyj?|k\.?k\.?|kg|kgaa|pcl|tbk)'
  38 GENERIC = {'the','and','of','group','holdings','holding','international','company','companies','inc','corporation','corp','limited','ltd','plc','co','sa','ag','se','nv'}
  39 NULLS = {'', 'null', 'none', 'n/a', 'nan', 'unknown'}
  40 
  41 
  42 def write_csv(path, fields, rows):
  43     path = Path(path)
  44     path.parent.mkdir(parents=True, exist_ok=True)
  45     tmp = path.with_name(path.name+'.tmp')
  46     with tmp.open('w', newline='') as f:
  47         w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
  48         w.writeheader()
  49         w.writerows(rows)
  50     tmp.replace(path)
  51 
  52 
  53 def write_json(path, obj):
  54     path = Path(path)
  55     path.parent.mkdir(parents=True, exist_ok=True)
  56     tmp = path.with_name(path.name+'.tmp')
  57     tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False))
  58     tmp.replace(path)
  59 
  60 
  61 def text(s):
  62     return re.sub(r'\s+', ' ', html.unescape(str(s or '')).strip())
  63 
  64 
  65 def key(s):
  66     s = text(s).translate(str.maketrans({'ı':'i','Ł':'L','ł':'l','Ø':'O','ø':'o','Đ':'D','đ':'d','ß':'ss','Æ':'AE','æ':'ae','Œ':'OE','œ':'oe'}))
  67     s = unicodedata.normalize('NFKD', s).encode('ascii','ignore').decode().lower()
  68     s = s.replace("'", '').replace('’', '').replace('&',' and ').replace('+',' plus ')
  69     return ' '.join(re.findall('[a-z0-9]+', s))
  70 
  71 
  72 def strip_legal(s):
  73     s = text(s)
  74     s = re.sub(r'\s*\((?:the|DEL|company|software company|software|retailer|conglomerate|electronics company|film company|clothing line|brand|construction firm)\)$','',s,flags=re.I)
  75     old = None
  76     while old != s:
  77         old = s
  78         s = re.sub(r'(?:[,\s_]+|^)' + LEGAL + r'[.,\s]*$', '', s, flags=re.I).strip(' ,.&')
  79     return s or text(old)
  80 
  81 
  82 def namekey(s):
  83     return key(strip_legal(s))
  84 
  85 
  86 def core(s):
  87     return ' '.join(t for t in namekey(s).split() if t not in GENERIC)
  88 
  89 
  90 def load_sources():
  91     return {s:list(csv.DictReader((DATA/f'{s}.csv').open())) for s in SOURCES}
  92 
  93 
  94 def normalize(raw):
  95     countries = list(csv.DictReader((TAX/'CLDR_Country_Taxonomy.csv').open()))
  96     country_map = {key(v):r['Country Name'] for r in countries for v in r.values() if v}
  97     aliases = {
  98         'United States of America':'United States','USA':'United States','U.S.A.':'United States',
  99         'United Kingdom of Great Britain and Northern Ireland':'United Kingdom',
 100         'England':'United Kingdom','Scotland':'United Kingdom','Wales':'United Kingdom','Northern Ireland':'United Kingdom',
 101         'Republic of Ireland':'Ireland','Korea (Republic of)':'South Korea','Republic of Korea':'South Korea','Korea, North':'North Korea','Korea, South':'South Korea',
 102         'Taiwan, Province of China[a]':'Taiwan','Taiwan, Province of China':'Taiwan','Russian Federation':'Russia',
 103         'Venezuela (Bolivarian Republic of)':'Venezuela','Iran, Islamic Republic of':'Iran',
 104         'Georgia (country)':'Georgia','Republic of Macedonia':'North Macedonia','Macedonia':'North Macedonia',
 105         'Burma':'Myanmar (Burma)','The Bahamas':'Bahamas','Bosnia and Herzegovina':'Bosnia & Herzegovina',
 106         'Democratic Republic of the Congo':'Congo - Kinshasa','Republic of the Congo':'Congo - Brazzaville',
 107         'British Raj':'India','Kingdom of Portugal':'Portugal','Portuguese Empire':'Portugal',
 108         'Upper Canada':'Canada','Dutch Republic':'Netherlands','West Germany':'Germany','German Empire':'Germany',
 109         'Württemberg':'Germany','Kingdom of England':'United Kingdom','British Empire':'United Kingdom',
 110         'Empire of Japan':'Japan','Grand Duchy of Finland':'Finland','Soviet Union':'Russia',
 111         'Republic of China (1912–49)':'China','Republika Srpska':'Bosnia & Herzegovina',
 112         'Northern Cyprus':'Cyprus','Spanish protectorate in Morocco':'Morocco','Svalbard':'Svalbard & Jan Mayen',
 113         'Guanxi, Hsinchu':'Taiwan','Mailiao, Yunlin':'Taiwan','Canton Road':'Hong Kong SAR China',
 114         'Banking in the United States':'United States','Peerage of the United Kingdom':'United Kingdom',
 115     }
 116     country_map.update({key(a):b for a,b in aliases.items()})
 117     industry_rows = list(csv.DictReader((TAX/'GICS_Industry_Taxonomy.csv').open()))
 118     industry_map = {}
 119     for r in industry_rows:
 120         for c in ['Industry Name','Sub-Industry Name']:
 121             industry_map[key(r[c])] = r['Industry Name']
 122     for target, vals in json.loads((WORK/'industry_rules.json').read_text()).items():
 123         assert target in {r['Industry Name'] for r in industry_rows}, target
 124         for val in vals:
 125             industry_map[key(val)] = target
 126     if (WORK/'industry_extra.json').exists():
 127         industry_map.update({key(a):b for a,b in json.loads((WORK/'industry_extra.json').read_text()).items()})
 128     states = ('Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York State|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington State|West Virginia|Wisconsin|Wyoming|Ontario|Quebec|British Columbia|Alberta')
 129     city_alias = {'New York City':'New York','NYC':'New York','City of London':'London','Zürich':'Zurich','München':'Munich','Köln':'Cologne','København':'Copenhagen','Bengaluru':'Bangalore','Bombay':'Mumbai','Peking':'Beijing','Roma':'Rome','Milano':'Milan','St. Louis':'St Louis','Saint Louis':'St Louis'}
 130     city_map = {key(a):b for a,b in city_alias.items()}
 131     regions = states.split('|') + ['England','Scotland','Wales','Bavaria','Hesse','North Rhine-Westphalia','New South Wales','Victoria','Queensland','Western Australia','Northern Territory','South Australia','Tasmania','Auckland Region','Stockholm County','Osaka Prefecture','Tokyo Prefecture','Guangdong','Shandong','Zhejiang','Jiangsu','Fujian','Hubei','Hebei','Heilongjiang','Sichuan','Hunan','Henan','Liaoning','Shanxi','Shaanxi','Anhui','Jiangxi','Gyeonggi Province','South Gyeongsang Province','Maharashtra','Karnataka','Kerala','Tamil Nadu','Warwickshire','Merseyside','County Durham','West Midlands','Greater Manchester']
 132     regions += ['Washington','New York','Somerset','Hampshire','Dorset','Devon','Cornwall','Kent','Cambridgeshire','Hertfordshire','Bedfordshire','Buckinghamshire','Oxfordshire','Northamptonshire','Lincolnshire','North Lincolnshire','Yorkshire','North Yorkshire','West Yorkshire','South Yorkshire','Lancashire','Nottinghamshire','Derbyshire','Leicestershire','Worcestershire','Shropshire','Staffordshire','Surrey','Sussex','West Sussex','East Sussex','Gloucestershire','Wiltshire','Cumbria','Northumberland','Durham','Shizuoka Prefecture','Fukuoka Prefecture','Hyogo Prefecture','Kanagawa Prefecture','South Gyeongsang','Saskatchewan','Manitoba','Nova Scotia','New Brunswick','Prince Edward Island','Newfoundland and Labrador','Northwest Territories']
 133     regions += ['Moravia','Hatay Province','Orientale Province','Quintana Roo','Savoie','Berkshire','Gard','Languedoc-Roussillon','Veneto','Tuscany','Styria','Selangor','Arizona Territory','Inner Mongolia','Jutland','Punjab region','Punjab','Lower Saxony','Alsace','Sarawak','Yunnan','West Dunbartonshire','Essex','Isfahan Province','Piedmont','Schleswig-Holstein','Cagayan Valley','Renfrewshire','Catalonia','North Somerset','Thuringia','Orust Municipality','Mecklenburg-Vorpommern','Vale of Glamorgan','Haryana','Nunavut','Vaud','Jilin','Giza Governorate','Perak','Guizhou','Rhône-Alpes','Drôme','County Cavan','Guangxi','Terengganu','Värmland','Banten','Valencian Community','Emilia-Romagna','Dhofar Governorate','Qinghai','Andhra Pradesh','North Holland','Sicily','Kedah','Jalisco','Nakhon Pathom Province','County Donegal','Bashkortostan','Cundinamarca Department','Thurgau','Province of La Spezia','Quảng Ninh Province','Xinjiang']
 134     country_fragments = collections.defaultdict(set)
 135     for name, canonical in country_map.items():
 136         if len(name)>3:
 137             country_fragments[canonical].add(name)
 138     geographic_noise = {key(v) for v in regions + [r['Country Name'] for r in countries]} - {'new york','washington'}
 139     gazetteer = collections.defaultdict(collections.Counter)
 140     city_forms = {}
 141     for source, source_rows in raw.items():
 142         cols = {a:c for c,a in MAPPING[source].items()}
 143         if 'city' not in cols: continue
 144         for row in source_rows:
 145             v = text(row[cols['city']]).split(',')[0].strip()
 146             if not v or v.lower() in NULLS or len(v)>40 or re.search(r'[0-9()]|[a-z][A-Z]',v) or key(v) in geographic_noise: continue
 147             c = country_map.get(key(row[cols['country']]),'')
 148             gazetteer[c][v] += 1
 149             if not v.isupper(): city_forms.setdefault(key(v),v)
 150     city_patterns={c:re.compile('|'.join(re.escape(v) for v in sorted(vals,key=lambda v:(-len(v),v))),re.I) for c,vals in gazetteer.items() if vals}
 151     def city_norm(v, country):
 152         v = text(v)
 153         if v.lower() in NULLS:
 154             return ''
 155         original=v
 156         v = v.split(',')[0].strip()
 157         v = re.sub(r'^.*?\((?:district|state|Cairo suburb)\)(?=\S)', '', v)
 158         v = re.sub(r'^(?:Province|State|County) of [A-Z][a-z]+(?=[A-Z])', '', v)
 159         v = re.sub(r'\s*\([^)]*\)', '', v)
 160         for fragment in sorted(country_fragments[country],key=lambda word:-len(word)):
 161             if v[:len(fragment)].lower()==fragment and len(v)>len(fragment)+2 and v[len(fragment)].isupper():
 162                 v=v[len(fragment):].strip()
 163             if v[-len(fragment):].lower()==fragment and len(v)>len(fragment)+2:
 164                 v=v[:-len(fragment)].strip()
 165         for region in sorted(regions,key=lambda word:-len(word)):
 166             if v.startswith(region) and len(v)>len(region)+2 and v[len(region)].isupper() and not v[len(region):].startswith(' City'):
 167                 v=v[len(region):].strip()
 168             if v.endswith(region) and len(v)>len(region)+2:
 169                 v=v[:-len(region)].strip()
 170         suspicious = bool(re.search(r'[a-z][A-Z]|[0-9]',v))
 171         if suspicious and country in city_patterns:
 172             hits=[]
 173             for m in city_patterns[country].finditer(v):
 174                 before=v[m.start()-1:m.start()]
 175                 after=v[m.end():m.end()+1]
 176                 if before and before.islower() and m.group()[0].islower(): continue
 177                 if after and after.islower(): continue
 178                 form=city_forms.get(key(m.group()),m.group())
 179                 count=sum(n for word,n in gazetteer[country].items() if key(word)==key(form))
 180                 hits.append((4*math.log1p(count)+min(len(form),20)*0.2-m.start()*0.002,form))
 181             if hits: v=max(hits)[1]
 182         if v==original.split(',')[0].strip():
 183             v = re.sub(r'(?<=[a-z])(?:'+states+r'|United States|United Kingdom|England|Scotland|Wales|Canada|Germany|France|Japan|India|China|Australia)\b.*$', '', v)
 184         v = re.sub(r'\s*\([^)]*\)', '', v)
 185         v = re.sub(r'\s+(?:United States|United Kingdom|England|Canada)$','',v).strip()
 186         v = city_map.get(key(v),city_forms.get(key(v),v))
 187         if len(v)>3 and v.isupper(): v=v.title()
 188         return v[:128]
 189     def founder_norm(v):
 190         if text(v).lower() in NULLS:
 191             return ''
 192         try:
 193             vals = ast.literal_eval(v) if v.startswith('[') else [v]
 194         except (ValueError,SyntaxError):
 195             vals = [v]
 196         if not isinstance(vals, list): vals = [str(vals)]
 197         clean=[]
 198         for val in vals:
 199             val=re.sub(r'\s*\([^)]*\)', '', text(val))
 200             val=re.sub(r'^(?:Dr\.?|Mr\.?|Mrs\.?)\s+', '', val)
 201             if key(val) in {'chief executive officer','president','doctor of medicine','founder','ceo','chairman'}: continue
 202             if val and len(val)<=120 and key(val) not in {key(x) for x in clean}: clean.append(val)
 203         return json.dumps(clean[:20],ensure_ascii=False) if clean else ''
 204     normalized={}
 205     coverage=[]
 206     for source, rows in raw.items():
 207         normalized[source]=[]
 208         for original in rows:
 209             row={a:'' for a in ATTRS}
 210             for c,a in MAPPING[source].items(): row[a]=text(original[c])
 211             row['record_id']=original[next(c for c,a in MAPPING[source].items() if a=='id')]
 212             row['id']=row['record_id']
 213             if source=='dbpedia' and ('�' in row['name'] or '�?' in row['name']):
 214                 row['name']=re.sub(r'\s*\([^)]*\)$','',unquote(row['id'].rsplit('/',1)[-1]).replace('_',' '))
 215             row['name']=strip_legal(row['name'])
 216             row['country']=country_map.get(key(row['country']),'')
 217             row['industry']=industry_map.get(key(row['industry']),'')
 218             row['city']=city_norm(row['city'],row['country'])
 219             row['keypeople']=founder_norm(row['keypeople'])
 220             try:
 221                 d=datetime.date.fromisoformat(row['founded'])
 222                 row['founded']=d.isoformat() if datetime.date(1700,1,1)<=d<=datetime.date(2016,12,31) else ''
 223             except ValueError:
 224                 m=re.fullmatch(r'(\d{4})',row['founded'])
 225                 row['founded']=m[1]+'-01-01' if m and 1700<=int(m[1])<=2016 else ''
 226             for attr,bound in [('assets',4e12),('revenue',1e12)]:
 227                 try:
 228                     v=float(row[attr].replace(',',''))
 229                     row[attr]=str(round(v)) if math.isfinite(v) and 0<=v<=bound else ''
 230                 except ValueError: row[attr]=''
 231             normalized[source].append(row)
 232         write_csv(SUB/'normalization'/f'{source}.csv',['record_id']+ATTRS,normalized[source])
 233         for attr in ['country','industry']:
 234             col=next((c for c,a in MAPPING[source].items() if a==attr),None)
 235             nonnull=sum(bool(text(r[col])) for r in rows) if col else 0
 236             canonical=sum(bool(r[attr]) for r in normalized[source])
 237             coverage.append(dict(source=source,attribute=attr,non_null=nonnull,canonical=canonical,unmapped=nonnull-canonical,canonical_rate=canonical/nonnull if nonnull else ''))
 238     write_csv(SUB/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],[dict(source_dataset=s,source_column=c,target_dataset='companies',target_column=a,score=1) for s,m in MAPPING.items() for c,a in m.items()])
 239     write_csv(WORK/'taxonomy_coverage.csv',['source','attribute','non_null','canonical','unmapped','canonical_rate'],coverage)
 240     write_json(WORK/'taxonomy_plan.json',{'country':{'path':'task/input/schemamatching/CLDR_Country_Taxonomy.csv','canonical':'Country Name','aliases':['Country Short Name','Country Variant Name','Territory Code'],'exhaustive':True},'industry':{'path':'task/input/schemamatching/GICS_Industry_Taxonomy.csv','canonical':'Industry Name','aliases':['Sub-Industry Name'],'exhaustive':True},'unmapped':'empty; no forced category for semantically ambiguous values','list_serialization':'JSON','money':'Already in absolute dollars in both CSVs; do not multiply Forbes values by 1e9 despite metadata description.'})
 241     return normalized
 242 
 243 
 244 def prepare(normalized):
 245     records=[]
 246     offsets={}
 247     raw_sources=load_sources()
 248     for source, rows in normalized.items():
 249         offsets[source]=(len(records),len(records)+len(rows))
 250         cols={a:c for c,a in MAPPING[source].items()}
 251         for row,original in zip(rows,raw_sources[source]):
 252             records.append(dict(row,source=source,_raw_name=original[cols['name']],_raw_city=original.get(cols.get('city',''),'')))
 253     names=[r['name'] for r in records]
 254     nk=[namekey(n) for n in names]
 255     ck=[core(n) for n in names]
 256     aliases=[]
 257     for r in records:
 258         val=unquote(r['id'].rsplit('/',1)[-1]).replace('_',' ') if r['source']=='dbpedia' else r['name']
 259         aliases.append(namekey(re.sub(r'\s*\([^)]*\)$','',val)))
 260     vectorizer=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=1,sublinear_tf=True,dtype=np.float32)
 261     tf=vectorizer.fit_transform(nk)
 262     em=np.concatenate([np.load(WORK/'emb'/f'{s}.npy') for s in SOURCES])
 263     em/=np.maximum(np.linalg.norm(em,axis=1,keepdims=True),1e-8)
 264     df=collections.Counter(t for n in ck for t in set(n.split()))
 265     idf={t:math.log((len(records)+1)/(v+1)) for t,v in df.items()}
 266     return records, offsets,nk,ck,aliases,tf,em,idf
 267 
 268 
 269 def block(prepared):
 270     records,offsets,nk,ck,aliases,tf,em,idf=prepared
 271     pairs=set()
 272     stats={}
 273     def add_top(mat, a0,b0,k,threshold=0):
 274         if hasattr(mat,'toarray'): mat=mat.toarray()
 275         k=min(k,mat.shape[1])
 276         idx=np.argpartition(mat,-k,axis=1)[:,-k:]
 277         rr=np.repeat(np.arange(mat.shape[0]),k)
 278         cc=idx.ravel()
 279         for i,j in zip(rr,cc):
 280             if mat[i,j]>threshold: pairs.add((a0+int(i),b0+int(j)))
 281     for sa,sb in itertools.combinations(SOURCES,2):
 282         a0,a1=offsets[sa]; b0,b1=offsets[sb]
 283         before=len(pairs)
 284         for start in range(a0,a1,256):
 285             end=min(a1,start+256)
 286             add_top(tf[start:end]@tf[b0:b1].T,start,b0,12,0.08)
 287             add_top(em[start:end]@em[b0:b1].T,start,b0,15)
 288         for start in range(b0,b1,256):
 289             end=min(b1,start+256)
 290             local=set()
 291             # Reverse neighbors are reoriented into source order below.
 292             old=pairs; pairs=local
 293             add_top(tf[start:end]@tf[a0:a1].T,start,a0,12,0.08)
 294             add_top(em[start:end]@em[a0:a1].T,start,a0,20)
 295             pairs=old
 296             pairs.update((j,i) for i,j in local)
 297         for vals in [nk,ck,aliases]:
 298             index=collections.defaultdict(list)
 299             for j in range(b0,b1):
 300                 if vals[j]: index[vals[j].replace(' ','')].append(j)
 301             for i in range(a0,a1):
 302                 for j in index.get(vals[i].replace(' ',''),[]): pairs.add((i,j))
 303         ai=collections.defaultdict(list); bi=collections.defaultdict(list)
 304         for i in range(a0,a1):
 305             for t in set(ck[i].split()):
 306                 if len(t)>2: ai[t].append(i)
 307         for j in range(b0,b1):
 308             for t in set(ck[j].split()):
 309                 if len(t)>2: bi[t].append(j)
 310         for t in ai.keys()&bi.keys():
 311             if len(ai[t])*len(bi[t])<=1500:
 312                 pairs.update(itertools.product(ai[t],bi[t]))
 313         stats[f'{sa}:{sb}']={'possible':(a1-a0)*(b1-b0),'candidates':len(pairs)-before}
 314     arr=np.array(sorted(pairs),dtype=np.int32)
 315     counts=np.bincount(arr.ravel(),minlength=len(records))
 316     stats['per_record']={'min':int(counts.min()),'median':float(np.median(counts)),'p95':float(np.percentile(counts,95)),'max':int(counts.max()),'zero':int(sum(counts==0))}
 317     write_json(WORK/'blocking_metrics.json',stats)
 318     write_csv(SUB/'blocking/candidates.csv',['id1','id2'],({'id1':records[i]['id'],'id2':records[j]['id']} for i,j in arr))
 319     print('Blocking',len(arr),stats,flush=True)
 320     return arr
 321 
 322 
 323 def acronym(n):
 324     return ''.join(t[0] for t in n.split() if t not in {'the','and','of','for','de','a'} and t)
 325 
 326 
 327 def features(prepared,pairs):
 328     records,offsets,nk,ck,aliases,tf,em,idf=prepared
 329     toks=[set(n.split()) for n in ck]
 330     city=[key(r['city']) for r in records]
 331     country=[r['country'] for r in records]
 332     ac=[acronym(n) for n in ck]
 333     raw_names=[key(r['_raw_name']) for r in records]
 334     founders=[set(key(x) for x in json.loads(r['keypeople'])) if r['keypeople'] else set() for r in records]
 335     uri_names=[key(unquote(r['id'].rsplit('/',1)[-1]).replace('_',' ')) if r['source']=='dbpedia' else key(r['_raw_name']) for r in records]
 336     def compare(a,b):
 337         return float(a==b) if a and b else -1.
 338     sims=np.asarray(tf[pairs[:,0]].multiply(tf[pairs[:,1]]).sum(axis=1)).ravel()
 339     esims=np.einsum('ij,ij->i',em[pairs[:,0]],em[pairs[:,1]])
 340     vals=[]
 341     for p,(i,j) in enumerate(pairs):
 342         a,b=nk[i],nk[j]; x,y=ck[i],ck[j]
 343         ti,tj=toks[i],toks[j]; both=ti&tj; union=ti|tj
 344         wi=sum(idf[t] for t in ti); wj=sum(idf[t] for t in tj); wb=sum(idf[t] for t in both)
 345         ai,aj=ac[i],ac[j]
 346         extras=(ti^tj)
 347         v=[float(a==b),float(x==y),float(a.replace(' ','')==b.replace(' ','')),fuzz.ratio(a,b)/100,fuzz.WRatio(a,b)/100,fuzz.token_sort_ratio(a,b)/100,fuzz.token_set_ratio(a,b)/100,fuzz.partial_ratio(a,b)/100,JaroWinkler.normalized_similarity(a,b),Levenshtein.normalized_similarity(a,b),fuzz.ratio(x,y)/100,fuzz.token_sort_ratio(x,y)/100,fuzz.token_set_ratio(x,y)/100,len(both)/max(len(union),1),len(both)/max(min(len(ti),len(tj)),1),wb/max(wi+wj-wb,1e-6),wb/max(min(wi,wj),1e-6),max([idf[t] for t in both] or [0]),min(len(a),len(b))/max(len(a),len(b),1),min(len(ti),len(tj))/max(len(ti),len(tj),1),float(bool(x and y) and (x in y or y in x)),float(len(ai)>1 and ai==aj),float(len(ai)>1 and ai==y.replace(' ','')),float(len(aj)>1 and aj==x.replace(' ','')),float(len(ai)>1 and ai in tj),float(len(aj)>1 and aj in ti),sims[p],esims[p],max(fuzz.ratio(aliases[i],b),fuzz.ratio(a,aliases[j]))/100,compare(country[i],country[j]),compare(city[i],city[j]),fuzz.ratio(city[i],city[j])/100 if city[i] and city[j] else -1,compare(records[i]['industry'],records[j]['industry'])]
 348         for attr in ['founded','assets','revenue']:
 349             va,vb=records[i][attr],records[j][attr]
 350             if va and vb:
 351                 if attr=='founded':
 352                     diff=abs(int(va[:4])-int(vb[:4])); v.extend([float(diff==0),float(diff<=2),min(diff,100)/100])
 353                 else:
 354                     va,vb=float(va),float(vb); ratio=min(va,vb)/max(va,vb,1); v.extend([ratio,float(ratio>=0.95),min(abs(math.log1p(va)-math.log1p(vb)),20)/20])
 355             else: v.extend([-1,-1,-1])
 356         v += [float(records[i]['source']=='dbpedia' and records[j]['source']=='forbes'),float(records[i]['source']=='dbpedia' and records[j]['source']=='fullcontact'),float(records[i]['source']=='forbes' and records[j]['source']=='fullcontact'),float(any(t in extras for t in ['bank','insurance','securities','financial','holdings','group','pharmaceuticals','electronics','mobile','telecom','power','energy','resources','steel','mining','petroleum','capital','motor','motors','america','europe','asia','india','china','canada','uk','usa','australia'])),float('bank' in ti and 'bank' in tj),float(bool(ti-tj)),float(bool(tj-ti)),len(a),len(b)]
 357         fi,fj=founders[i],founders[j]
 358         full_extras=set(a.split())^set(b.split())
 359         regional={'america','americas','europe','asia','india','china','canada','uk','usa','australia','germany','france','singapore','japan','africa','east','west','north','south','regional','division','subsidiary'}
 360         v += [fuzz.ratio(raw_names[i],raw_names[j])/100,fuzz.token_sort_ratio(raw_names[i],raw_names[j])/100,fuzz.ratio(uri_names[i],b)/100,fuzz.ratio(a,uri_names[j])/100,float(bool(full_extras&regional)),float('international' in full_extras),float('holdings' in full_extras or 'holding' in full_extras),float('group' in full_extras),float(fi==fj) if fi and fj else -1,float(bool(fi&fj)) if fi and fj else -1,len(fi&fj)/len(fi|fj) if fi and fj else -1,max([fuzz.ratio(u,w)/100 for u in fi for w in fj] or [-1])]
 361         vals.append(v)
 362     return np.asarray(vals,dtype=np.float32)
 363 
 364 
 365 def score(prepared,pairs,X):
 366     path=WORK/'matcher.joblib'
 367     if path.exists():
 368         model=joblib.load(path)
 369         scores=sum(w*m.predict_proba(X)[:,1] for w,m in model['models'])
 370         threshold=model['threshold']
 371     else:
 372         scores=np.clip(0.04+0.93*X[:,0]+0.85*(X[:,3]>0.93)*(X[:,29]!=0)+0.9*X[:,1],0,0.995)
 373         threshold=0.8
 374     decisions=scores>=threshold
 375     records=prepared[0]
 376     overrides_path=WORK/'pair_overrides.csv'
 377     if overrides_path.exists():
 378         overrides={(r['id1'],r['id2']):int(r['label']) for r in csv.DictReader(overrides_path.open())}
 379         overrides.update({(b,a):v for (a,b),v in list(overrides.items())})
 380         for k,(i,j) in enumerate(pairs):
 381             v=overrides.get((records[i]['id'],records[j]['id']))
 382             if v is not None: scores[k]=0.9999 if v else 0.0001; decisions[k]=bool(v)
 383     write_csv(SUB/'matching/scored_pairs.csv',['id1','id2','score','decision'],({'id1':records[i]['id'],'id2':records[j]['id'],'score':f'{scores[k]:.7f}','decision':int(decisions[k])} for k,(i,j) in enumerate(pairs)))
 384     return scores,decisions
 385 
 386 
 387 def cluster(prepared,pairs,scores,decisions):
 388     records=prepared[0]
 389     parent=list(range(len(records)))
 390     members={i:[i] for i in parent}
 391     def root(i):
 392         while parent[i]!=i:
 393             parent[i]=parent[parent[i]]; i=parent[i]
 394         return i
 395     accepted=[]; rejected=[]
 396     index={r['id']:i for i,r in enumerate(records)}
 397     cannot_link=set()
 398     if (WORK/'pair_overrides.csv').exists():
 399         for row in csv.DictReader((WORK/'pair_overrides.csv').open()):
 400             if row['label']=='0': cannot_link.add(tuple(sorted((index[row['id1']],index[row['id2']]))))
 401     order=sorted(np.flatnonzero(decisions),key=lambda p:(-float(scores[p]),int(pairs[p,0]),int(pairs[p,1])))
 402     for p in order:
 403         i,j=map(int,pairs[p]); a,b=root(i),root(j)
 404         if a==b:
 405             accepted.append(p); continue
 406         # Duplicate FullContact profiles are real; DBpedia and Forbes are entity catalogs.
 407         overlap={records[k]['source'] for k in members[a]}&{records[k]['source'] for k in members[b]}
 408         conflict=bool(overlap-{'fullcontact'})
 409         if any(tuple(sorted((k,l))) in cannot_link for k in members[a] for l in members[b]): conflict=True
 410         if 'fullcontact' in overlap:
 411             left=[k for k in members[a] if records[k]['source']=='fullcontact']
 412             right=[k for k in members[b] if records[k]['source']=='fullcontact']
 413             if any(fuzz.ratio(core(records[k]['name']),core(records[l]['name']))<88 for k in left for l in right): conflict=True
 414         if conflict:
 415             rejected.append(p); continue
 416         parent[b]=a; members[a]+=members.pop(b); accepted.append(p)
 417     groups=collections.defaultdict(list)
 418     for i in range(len(records)): groups[root(i)].append(i)
 419     clusters=sorted(groups.values(),key=lambda group:min(records[i]['id'] for i in group))
 420     write_csv(SUB/'correspondences.csv',['id1','id2','score'],({'id1':records[pairs[p,0]]['id'],'id2':records[pairs[p,1]]['id'],'score':f'{scores[p]:.7f}'} for p in sorted(accepted)))
 421     write_csv(WORK/'clustering_rejected.csv',['id1','id2','score'],({'id1':records[pairs[p,0]]['id'],'id2':records[pairs[p,1]]['id'],'score':f'{scores[p]:.7f}'} for p in rejected))
 422     return clusters
 423 
 424 
 425 def fuse(prepared,clusters):
 426     records=prepared[0]
 427     membership=[]; fused=[]; provenance=[]
 428     conflicts=collections.Counter(); populated=collections.Counter()
 429     priority={'name':['forbes','dbpedia','fullcontact'],'founded':['dbpedia','fullcontact','forbes'],'country':['forbes','dbpedia','fullcontact'],'city':['dbpedia','fullcontact','forbes'],'industry':['forbes','dbpedia','fullcontact'],'assets':['forbes','dbpedia','fullcontact'],'revenue':['forbes','dbpedia','fullcontact'],'keypeople':['dbpedia','fullcontact','forbes']}
 430     for group in clusters:
 431         rows=[records[i] for i in group]
 432         cid='company_'+hashlib.sha1(min(r['id'] for r in rows).encode()).hexdigest()[:16]
 433         out={'_id':cid,'id':cid}
 434         for row in rows: membership.append({'record_id':row['id'],'source':row['source'],'cluster_id':cid})
 435         for attr in ATTRS:
 436             if attr=='id': continue
 437             candidates=[r for r in rows if r[attr]]
 438             if not candidates: out[attr]=''; continue
 439             populated[attr]+=1
 440             def equivalent(v):
 441                 if attr=='founded': return v[:4]
 442                 if attr=='keypeople': return tuple(sorted(key(x) for x in json.loads(v)))
 443                 if attr in ['name','city','country']: return key(v)
 444                 return v
 445             votes=collections.Counter(equivalent(r[attr]) for r in candidates)
 446             if len(votes)>1: conflicts[attr]+=1
 447             # For financial values use the complete, standardized Forbes reporting table;
 448             # averaging observations from different years/units creates an unsupported value.
 449             candidates.sort(key=lambda r:(-votes[equivalent(r[attr])] if attr in ['country','founded','city'] else 0,priority[attr].index(r['source']),r['id']))
 450             chosen=candidates[0]
 451             if attr=='keypeople':
 452                 # A source-supported strict superset can complete a partial founder list;
 453                 # conflicting lists are never blindly unioned.
 454                 base=set(equivalent(chosen[attr]))
 455                 supersets=[r for r in candidates if base < set(equivalent(r[attr]))]
 456                 if supersets:
 457                     supersets.sort(key=lambda r:(-len(equivalent(r[attr])),priority[attr].index(r['source']),r['id']))
 458                     chosen=supersets[0]
 459             if attr=='city':
 460                 # Prefer a clean profile city to a concatenated DBpedia location when both
 461                 # agree on country. Do not let a regional-office location override global HQ.
 462                 fc=[r for r in candidates if r['source']=='fullcontact' and r['country'] and r['country']==out.get('country')]
 463                 db=[r for r in candidates if r['source']=='dbpedia']
 464                 if fc and db and (key(fc[0]['city']) in key(db[0]['_raw_city']) or len(db[0]['city'])>45): chosen=fc[0]
 465             out[attr]=chosen[attr]
 466             supporters=[r['id'] for r in candidates if equivalent(r[attr])==equivalent(chosen[attr])]
 467             provenance.append({'_id':cid,'attribute':attr,'record_ids':'|'.join(sorted(supporters))})
 468         fused.append(out)
 469     write_csv(SUB/'membership.csv',['record_id','source','cluster_id'],membership)
 470     write_csv(SUB/'fused.csv',['_id']+ATTRS,fused)
 471     write_csv(SUB/'fusion/provenance.csv',['_id','attribute','record_ids'],provenance)
 472     stats={'records':len(records),'entities':len(clusters),'cluster_sizes':dict(collections.Counter(map(len,clusters))),'populated':dict(populated),'conflicting_clusters':dict(conflicts),'missing':{a:sum(not r.get(a) for r in fused) for a in ATTRS if a!='id'}}
 473     write_json(WORK/'fusion_metrics.json',stats)
 474     print('Fusion',stats,flush=True)
 475 
 476 
 477 def main():
 478     parser=argparse.ArgumentParser()
 479     parser.add_argument('--refresh',action='store_true')
 480     args=parser.parse_args()
 481     raw=load_sources()
 482     normalized=normalize(raw)
 483     prepared=prepare(normalized)
 484     # Cache keys include all evidence and configuration that influence candidates/features.
 485     signature=hashlib.sha256(json.dumps(normalized,sort_keys=True).encode()+b'features-v3-block-v1').hexdigest()
 486     cp=WORK/'candidate_features.npz'
 487     if cp.exists() and not args.refresh:
 488         cache=np.load(cp)
 489         if str(cache['signature'])==signature:
 490             pairs=cache['pairs']; X=cache['X']
 491             write_csv(SUB/'blocking/candidates.csv',['id1','id2'],({'id1':prepared[0][i]['id'],'id2':prepared[0][j]['id']} for i,j in pairs))
 492         else: cp=None
 493     else: cp=None
 494     if cp is None:
 495         pairs=block(prepared)
 496         X=features(prepared,pairs)
 497         np.savez_compressed(WORK/'candidate_features.npz',signature=signature,pairs=pairs,X=X)
 498     print('Features',X.shape,flush=True)
 499     scores,decisions=score(prepared,pairs,X)
 500     clusters=cluster(prepared,pairs,scores,decisions)
 501     fuse(prepared,clusters)
 502     if (WORK/'report.md').exists():
 503         tmp=SUB/'report.md.tmp'; tmp.write_text((WORK/'report.md').read_text()); tmp.replace(SUB/'report.md')
 504 
 505 if __name__=='__main__': main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/refine_judgments.py (95 lines)>>>
   1 #!/usr/bin/env python3
   2 """Apply source-only identity review of the saved refined-model candidates."""
   3 import csv
   4 import sys
   5 from pathlib import Path
   6 W=Path(__file__).resolve().parent
   7 sys.path.insert(0,str(W))
   8 import pipeline as p
   9 review={int(r['index']):r for r in csv.DictReader((W/'final_identity_review.csv').open())}
  10 rejected={
  11 0:'Discovery Digital Networks is a network division, not all Discovery Communications.',
  12 2:'Spencer retail chain and Spencer Gifts are different retailers; common first name is insufficient.',
  13 5:'Suntory Beverage and Food is a separately reported operating member, not the whole Suntory group.',
  14 10:'Individual email consultancy Jonathan Brambles is not the Brambles logistics company.',
  15 16:'Named Santander Consumer Finance regional business is not the parent Santander group.',
  16 17:'Citibank operating bank is not its Citigroup parent.',
  17 28:'Hyundai Development and Hyundai Engineering are different group companies.',
  18 32:'Disney Parks and Resorts is a business division, not the Walt Disney parent.',
  19 37:'Etisalat Egypt is the Egyptian subsidiary, not the UAE parent.',
  20 39:'Telstra 24x7 names a support service, not the company as a whole.',
  21 43:'Telstra 24x7 names a support service, not the company as a whole.',
  22 48:'Intesa Sanpaolo Help names the support operation rather than the whole bank.',
  23 53:'King Fook and Chow Tai Fook Jewellery have different identifying names; distinct jewelers.',
  24 57:'Lotte Department Store is one retail business, not all of Lotte Shopping.',
  25 61:'QNB and Doha Bank are distinct banks sharing a headquarters city.',
  26 70:'Teradata International is a qualified international entity; not interchangeable with the listed company.',
  27 75:'China Minmetals parent and Minmetals Development listed subsidiary are distinct entities.',
  28 77:'Sumitomo Mitsui Banking is not the Sumitomo trading corporation identified by the Forbes URI.',
  29 80:'Petronas Dagangan is a separately reported operating subsidiary, not the Petronas parent.',
  30 85:'Fuji Electric France explicitly identifies a regional company rather than the Japanese parent.',
  31 87:'Nidec-Shimpo America explicitly identifies a different regional operating company.',
  32 88:'Balfour Beatty Construction is the US construction business, not the UK parent.',
  33 93:'Aareal Estate is not the same individually reported business as Aareal Bank.',
  34 97:'Motorola Mobility founded 2011 is a spin-off business, not the Motorola profile founded 1928.',
  35 104:'Symphony Infospace India and Symphony Teleca have different identifying corporate names.',
  36 107:'The Eden Prairie store is a part of the wider Jerrys Foods company.',
  37 112:'Mizuho Trust and Banking is not the Mizuho Financial parent.',
  38 116:'Canada Bread Foodservice is a named division rather than the whole Canada Bread company.',
  39 117:'Wirsol Solar UK explicitly identifies a regional operation rather than the German parent.',
  40 119:'Linde Services Group is a named services business, not all of the Linde Group.',
  41 121:'Canadian Safeway operation is not the US parent company.',
  42 123:'Disney ABC Domestic Television is not the whole Disney ABC Television Group.',
  43 126:'Wheelock Properties Singapore is not its Hong Kong parent Wheelock and Co.',
  44 128:'South African General Motors profile is regional, not the US listed global parent.',
  45 129:'South African General Motors profile is regional, not the US listed global parent.',
  46 132:'GlaxoSmithKline Pharmaceuticals India is a separate company from the UK parent.',
  47 142:'Jordans cereal business is not the entire combined Jordans and Ryvita business.',
  48 143:'Gas Natural Fenosa Telecomunicaciones is a telecom subsidiary, not the energy company.',
  49 154:'Kirin Brewery operating company is distinct from Kirin Holdings.',
  50 163:'Southern California Edison utility is not the Edison International parent.',
  51 170:'Ericsson Mobile Platforms is a named division, not the whole Ericsson company.',
  52 171:'Kyocera Fineceramics is a qualified operating business, not the whole Kyocera parent.',
  53 172:'Siemens Mobile is a business division, not the whole Siemens company.',
  54 182:'Carlisle Building is a named building business, not all Carlisle Companies.',
  55 185:'DONG Energy UK explicitly identifies a regional operation rather than the Danish parent.',
  56 188:'UK Vertex profile is located in Abingdon, distinct from the listed US company; regional profile.',
  57 190:'New Gold and Goldcorp are different identifying corporate names, not aliases.',
  58 194:'Emirates Telecommunications and Emirates Integrated Telecom are distinct UAE operators.',
  59 197:'Walt Disney Studios Motion Pictures is a distribution operation within Walt Disney Studios.',
  60 199:'Historical Fenosa power company is not the entire later Gas Natural Fenosa combination.',
  61 209:'Sears retailer is not the Sears Holdings parent holding company.',
  62 210:'Named local LKQ Rt 16 used-parts operation is not the entire LKQ company.',
  63 212:'Essar Communications Holdings is one group member, not the whole Essar Group.',
  64 213:'Guangzhou Automobile Industry Group parent is distinct from Guangzhou Automobile Group listed company.',
  65 218:'Ansaldo STS Malaysia explicitly identifies a regional operation rather than the Italian company.',
  66 227:'Verizon New Jersey regional company founded 1904 is distinct from Verizon founded 1991.',
  67 234:'SoftBank Capital is an investment subsidiary rather than the whole Softbank parent.',
  68 247:'The explicitly original Viacom company is not the later listed Viacom company.',
  69 249:'Binani Zinc founded 1967 is a group member, not Binani Industries founded 1872.',
  70 254:'Fresenius Helios is one operating group member rather than all Fresenius.',
  71 270:'Carrefour Market is a retail format/brand, not the whole Carrefour company.',
  72 279:'Sany Heavy Industry listed operating company is not the entire Sany group.',
  73 281:'China National Materials Group parent is distinct from its listed China National Materials company.',
  74 300:'Duke Power is an operating utility rather than the whole Duke Energy company.',
  75 303:'BAE Electronics Intelligence and Support is a named division, not the BAE Systems profile.',
  76 312:'Gas Natural Fenosa Telecomunicaciones is a telecom subsidiary, not the energy parent.',
  77 317:'Duke Power is an operating utility rather than the whole Duke Energy company.',
  78 318:'The explicitly original Viacom company is not the later Viacom profile.',
  79 319:'The explicitly original Viacom company is not the later Viacom profile.',
  80 332:'Entel PCS mobile operating business is distinct from the Entel parent; founding dates differ.',
  81 448:'Umbro USA explicitly identifies a regional operation rather than the UK company.',
  82 }
  83 rows=list(csv.DictReader((W/'analyst_judgments.csv').open()))
  84 existing={tuple(sorted((r['id1'],r['id2']))):r for r in rows}
  85 for index,reason in rejected.items():
  86     r=review[index]
  87     pair=tuple(sorted((r['id1'],r['id2'])))
  88     if pair in existing:
  89         assert existing[pair]['label']=='0', (index,r)
  90         continue
  91     out={'id1':r['id1'],'id2':r['id2'],'label':'0','name1':r['name1'],'name2':r['name2'],'reason':reason}
  92     rows.append(out)
  93     existing[pair]=out
  94 p.write_csv(W/'pair_overrides.csv',['id1','id2','label','name1','name2','reason'],rows)
  95 print('Final analyst judgments',len(rows),'review additions',len(rows)-334)
<<<END FILE work/refine_judgments.py>>>
<<<FILE work/review_alternatives.py (55 lines)>>>
   1 #!/usr/bin/env python3
   2 """Save the final inspection of competing edges and exposed subsidiary matches."""
   3 import csv
   4 from pathlib import Path
   5 import sys
   6 W=Path(__file__).resolve().parent
   7 ROOT=W.parent
   8 sys.path.insert(0,str(W))
   9 import pipeline as p
  10 lookup={r['record_id']:r for path in (ROOT/'submission/normalization').glob('*.csv') for r in csv.DictReader(path.open())}
  11 rows=list(csv.DictReader((W/'pair_overrides.csv').open()))
  12 by_pair={tuple(sorted((r['id1'],r['id2']))):r for r in rows}
  13 added=[]
  14 def judge(a,b,label,reason):
  15     pair=tuple(sorted((a,b)))
  16     if pair in by_pair:
  17         assert by_pair[pair]['label']==str(label),pair
  18         return
  19     row={'id1':a,'id2':b,'label':str(label),'name1':lookup[a]['name'],'name2':lookup[b]['name'],'reason':reason}
  20     rows.append(row); added.append(row); by_pair[pair]=row
  21 
  22 skip={
  23     ('http://www.forbes.com/companies/merck-co/','fullcontact_504'),
  24     ("http://dbpedia.org/resource/Macy's",'http://www.forbes.com/companies/macys/'),
  25     ('http://dbpedia.org/resource/Royal_District_Nursing_Service_(South_Australia)','fullcontact_1690'),
  26     ('http://www.forbes.com/companies/holcim/','fullcontact_470'),
  27     ('http://dbpedia.org/resource/Katha_Books','fullcontact_1473'),
  28     ('http://www.forbes.com/companies/actavis/','fullcontact_74'),
  29     ('http://www.forbes.com/companies/actavis/','fullcontact_75'),
  30     ('http://dbpedia.org/resource/Philadelphia_Media_Network','fullcontact_1154'),
  31 }
  32 for r in csv.DictReader((W/'clustering_rejected.csv').open()):
  33     a,b=r['id1'],r['id2']
  34     if (a,b) not in skip:
  35         judge(a,b,0,'Inspected competing edge: distinct identifying company names, separately reported group member, or regional/business part rather than the parent company.')
  36 
  37 extra=[
  38 ('http://dbpedia.org/resource/ABC_Studios','fullcontact_1372','ABC Studios is one production studio, not the whole Disney ABC Television Group.'),
  39 ('http://dbpedia.org/resource/BAE_Systems_Electronics_Intelligence_&_Support','http://www.forbes.com/companies/bae-systems/','Named BAE business division is not the UK listed parent.'),
  40 ('http://dbpedia.org/resource/Carrefour_Express','http://www.forbes.com/companies/carrefour/','Carrefour Express is a retail format/brand, not the whole Carrefour company.'),
  41 ('http://dbpedia.org/resource/Ericsson_Mobile_Communications','http://www.forbes.com/companies/ericsson/','Ericsson Mobile Communications is a named business part, not the whole company.'),
  42 ('http://dbpedia.org/resource/Viacom_International_Media_Networks_The_Americas','http://www.forbes.com/companies/viacom/','Viacom international Americas media networks is a regional business, not the parent company.'),
  43 ('http://dbpedia.org/resource/Viacom_International_Media_Networks_The_Americas','fullcontact_794','Viacom international Americas media networks is a regional business, not the parent company.'),
  44 ('http://dbpedia.org/resource/Viacom_International_Media_Networks_The_Americas','fullcontact_1295','Viacom international Americas media networks is a regional business, not the parent company.'),
  45 ('http://dbpedia.org/resource/Walt_Disney_Studios_Motion_Pictures','fullcontact_846','Walt Disney Studios Motion Pictures distribution business is not the parent Walt Disney company.'),
  46 ('http://www.forbes.com/companies/merck/','fullcontact_504','German Merck Forbes identity is not US Merck and Company, Kenilworth, founded 1891; US parent has its own merck-co listing.'),
  47 ('fullcontact_504','fullcontact_923','US Merck and Company, Kenilworth, is distinct from German Merck Group, Darmstadt; cannot-link for duplicate-profile clustering.'),
  48 ('http://dbpedia.org/resource/Philadelphia_Media_Holdings','fullcontact_1154','Philadelphia Media Holdings (2006) and the explicitly named Philadelphia Media Network successor (2010) are distinct reported companies.'),
  49 ]
  50 for a,b,reason in extra:judge(a,b,0,reason)
  51 judge('http://www.forbes.com/companies/merck-co/','fullcontact_504',1,'Explicit US Merck and Company name, Kenilworth location and 1891 founding identify the US merck-co listing, not German Merck.')
  52 judge('http://dbpedia.org/resource/Philadelphia_Media_Network','fullcontact_1154',1,'Exact Philadelphia Media Network identifying name with appended publication brands; same Philadelphia location.')
  53 p.write_csv(W/'alternative_judgments.csv',['id1','id2','label','name1','name2','reason'],added)
  54 p.write_csv(W/'pair_overrides.csv',['id1','id2','label','name1','name2','reason'],rows)
  55 print('Added alternative judgments',len(added),'total',len(rows))
<<<END FILE work/review_alternatives.py>>>
<<<FILE work/train.py (124 lines)>>>
   1 #!/usr/bin/env python3
   2 """Train from requested teacher labels and documented own judgments; not in rebuild."""
   3 import csv
   4 import json
   5 from pathlib import Path
   6 import sys
   7 import time
   8 
   9 import joblib
  10 import numpy as np
  11 from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
  12 from sklearn.metrics import precision_recall_fscore_support, average_precision_score
  13 from sklearn.model_selection import train_test_split
  14 
  15 ROOT=Path(__file__).resolve().parent.parent
  16 WORK=ROOT/'work'
  17 sys.path.insert(0,str(WORK))
  18 import pipeline as p
  19 
  20 prepared=p.prepare(p.normalize(p.load_sources()))
  21 records=prepared[0]
  22 lookup={r['id']:i for i,r in enumerate(records)}
  23 labels={}
  24 origins={}
  25 label_sources=[]
  26 for response_file in sorted((WORK/'adl/responses').glob('*.json')):
  27     response=json.loads(response_file.read_text())
  28     if response.get('ok'):
  29         path=Path(response['labels_csv'])
  30         if not path.is_absolute(): path=ROOT/path
  31         status='completed'
  32     else:
  33         checkpoints=list((WORK/'adl/runs').glob(f'*{response["id"]}/seed_labels.csv'))
  34         if len(checkpoints)!=1: continue
  35         path=checkpoints[0]
  36         status='seed checkpoint after request timeout'
  37     label_sources.append({'request':response['id'],'status':status,'path':str(path.relative_to(ROOT))})
  38     for row in csv.DictReader(path.open()):
  39         a,b=lookup[row['id1']],lookup[row['id2']]
  40         pair=tuple(sorted((a,b)))
  41         value=int(row['label'].lower() in ['true','1','yes'])
  42         labels[pair]=value
  43         origins[pair]=path.name
  44 if not labels:
  45     raise RuntimeError('No completed label requests available')
  46 cache=np.load(WORK/'candidate_features.npz')
  47 cp=cache['pairs']; cx=cache['X']
  48 positions={tuple(pair):k for k,pair in enumerate(cp)}
  49 label_pairs=sorted(labels)
  50 missing=[pair for pair in label_pairs if pair not in positions]
  51 missing_x=p.features(prepared,np.array(missing,dtype=np.int32)) if missing else []
  52 extra={pair:x for pair,x in zip(missing,missing_x)}
  53 X=np.array([cx[positions[pair]] if pair in positions else extra[pair] for pair in label_pairs],dtype=np.float32)
  54 y=np.array([labels[pair] for pair in label_pairs],dtype=np.int8)
  55 strata=[f'{records[a]["source"]}:{records[b]["source"]}:{labels[(a,b)]}' for a,b in label_pairs]
  56 indices=np.arange(len(y))
  57 train,val=train_test_split(indices,test_size=0.25,random_state=1729,stratify=strata)
  58 for kind,ix in [('train',train),('val',val)]:
  59     p.write_csv(WORK/f'labels_{kind}.csv',['id1','id2','label'],[{'id1':records[label_pairs[i][0]]['id'],'id2':records[label_pairs[i][1]]['id'],'label':'TRUE' if y[i] else 'FALSE'} for i in ix])
  60 # Add only our own source-supported judgments to training, never holdout pairs.
  61 # The teacher's seed negatives are mostly easy; these cover unrelated names
  62 # within the actual blocking population and make sampling shift explicit.
  63 augmented={}
  64 for row in csv.DictReader((WORK/'pair_overrides.csv').open()):
  65     pair=tuple(sorted((lookup[row['id1']],lookup[row['id2']])))
  66     if pair not in labels:
  67         augmented[pair]=(int(row['label']),'analyst review')
  68 prior_scores=np.fromiter((float(r['score']) for r in csv.DictReader((ROOT/'submission/matching/scored_pairs.csv').open())),dtype=np.float64)
  69 assert len(prior_scores)==len(cp)
  70 no_acronym=(cx[:,21:26].max(axis=1)==0)
  71 unrelated=((cx[:,3]<0.65)&(cx[:,15]<0.15)&(cx[:,27]<0.72)&(cx[:,29]==0))|((cx[:,3]<0.45)&(cx[:,15]<0.05)&(cx[:,27]<0.65))
  72 mask=unrelated&no_acronym&(cx[:,53:55].max(axis=1)<0.8)
  73 rng=np.random.default_rng(1729)
  74 for col in [42,43,44]:
  75     pool=np.flatnonzero(mask&(cx[:,col]>0))
  76     pool=np.array([i for i in pool if tuple(cp[i]) not in labels and tuple(cp[i]) not in augmented],dtype=int)
  77     hardest=pool[np.argsort(prior_scores[pool],kind='stable')[-450:]]
  78     remaining=np.setdiff1d(pool,hardest)
  79     random=rng.choice(remaining,size=min(450,len(remaining)),replace=False)
  80     for i in np.concatenate([hardest,random]):
  81         augmented[tuple(cp[i])]=(0,'unrelated names with low profile similarity; conservative source-only pseudo-label')
  82 aug_pairs=sorted(augmented)
  83 aug_missing=[pair for pair in aug_pairs if pair not in positions]
  84 aug_extra={pair:x for pair,x in zip(aug_missing,p.features(prepared,np.array(aug_missing,dtype=np.int32)) if aug_missing else [])}
  85 aug_X=np.array([cx[positions[pair]] if pair in positions else aug_extra[pair] for pair in aug_pairs],dtype=np.float32)
  86 aug_y=np.array([augmented[pair][0] for pair in aug_pairs],dtype=np.int8)
  87 fit_X=np.concatenate([X[train],aug_X])
  88 fit_y=np.concatenate([y[train],aug_y])
  89 p.write_csv(WORK/'training_augmented.csv',['id1','id2','label','reason'],[{'id1':records[a]['id'],'id2':records[b]['id'],'label':augmented[(a,b)][0],'reason':augmented[(a,b)][1]} for a,b in aug_pairs])
  90 models=[('extra_trees',ExtraTreesClassifier(n_estimators=600,min_samples_leaf=2,max_features=0.85,class_weight=None,n_jobs=4,random_state=1729)),('hist_gradient',HistGradientBoostingClassifier(max_iter=300,max_leaf_nodes=15,max_depth=5,min_samples_leaf=12,l2_regularization=2,learning_rate=0.06,random_state=1729)),('random_forest',RandomForestClassifier(n_estimators=500,min_samples_leaf=2,max_features=0.8,n_jobs=4,random_state=1729))]
  91 predictions={}
  92 for name,m in models:
  93     m.fit(fit_X,fit_y)
  94     predictions[name]=m.predict_proba(X[val])[:,1]
  95     print('trained',name,'AP',average_precision_score(y[val],predictions[name]),flush=True)
  96 choices=[]
  97 for desc,weights in [('extra_trees',[1,0,0]),('hist_gradient',[0,1,0]),('random_forest',[0,0,1]),('et_hgb',[0.5,0.5,0]),('all',[0.35,0.45,0.2])]:
  98     probs=sum(w*predictions[n] for w,(n,m) in zip(weights,models))
  99     for threshold in np.arange(0.20,0.951,0.01):
 100         pr,re,f1,_=precision_recall_fscore_support(y[val],probs>=threshold,average='binary',zero_division=0)
 101         choices.append({'description':desc,'weights':weights,'threshold':float(round(threshold,3)),'precision':float(pr),'recall':float(re),'f1':float(f1)})
 102 choices.sort(key=lambda r:(-r['f1'],-r['precision'],abs(r['threshold']-0.5)))
 103 best=choices[0]
 104 print('BEST',best,flush=True)
 105 # Threshold and ensemble are chosen on a disjoint pair-level holdout only.
 106 joblib.dump({'models':[(w,m) for w,(n,m) in zip(best['weights'],models) if w],'threshold':best['threshold'],'description':best['description'],'feature_count':X.shape[1]},WORK/'matcher.joblib',compress=3)
 107 valprobs=sum(w*predictions[n] for w,(n,m) in zip(best['weights'],models))
 108 p.write_csv(WORK/'validation_predictions.csv',['id1','id2','label','score','decision'],[{'id1':records[label_pairs[i][0]]['id'],'id2':records[label_pairs[i][1]]['id'],'label':int(y[i]),'score':float(prob),'decision':int(prob>=best['threshold'])} for i,prob in zip(val,valprobs)])
 109 metrics={'labels':len(labels),'positives':int(y.sum(dtype=np.int64)),'train_pairs':len(train),'validation_pairs':len(val),'train_positives':int(y[train].sum(dtype=np.int64)),'validation_positives':int(y[val].sum(dtype=np.int64)),'seed':1729,'best':best,'top_choices':choices[:20],'blocking_labeled_pairs_retained':len(labels)-len(missing),'blocking_labeled_matches_retained':sum(labels[pair] for pair in labels if pair in positions),'labeled_matches':int(y.sum(dtype=np.int64)),'caveat':'Teacher judgments are not independent truth; actively surfaced labels make recall optimistic. Pair-level random split can share records across train and validation.'}
 110 metrics['label_sources']=label_sources
 111 metrics['additional_training_pairs']=len(aug_pairs)
 112 metrics['additional_training_positives']=int(aug_y.sum(dtype=np.int64))
 113 metrics['additional_training_analyst_pairs']=sum(v[1]=='analyst review' for v in augmented.values())
 114 metrics['additional_training_rule_negatives']=sum(v[1]!='analyst review' for v in augmented.values())
 115 metrics['total_fit_pairs']=len(fit_y)
 116 metrics['augmentation_caveat']='Additional labels are our own analyst and conservative rule judgments, not independent truth. All teacher-label pairs, including validation, are excluded from augmentation.'
 117 metrics['validation_by_source_pair']={}
 118 for source_pair in sorted(set(':'.join(s.split(':')[:2]) for s in strata)):
 119     take=np.array([k for k,i in enumerate(val) if strata[i].startswith(source_pair+':')])
 120     pr,re,f1,_=precision_recall_fscore_support(y[val[take]],valprobs[take]>=best['threshold'],average='binary',zero_division=0)
 121     metrics['validation_by_source_pair'][source_pair]={'pairs':len(take),'positives':int(sum(y[val[take]])),'precision':float(pr),'recall':float(re),'f1':float(f1)}
 122 p.write_json(WORK/'training_metrics.json',metrics)
 123 if hasattr(models[0][1],'feature_importances_'):
 124     p.write_json(WORK/'feature_importance.json',dict(sorted(enumerate(map(float,models[0][1].feature_importances_)),key=lambda z:-z[1])))
<<<END FILE work/train.py>>>
<<<FILE work/verify_rebuild.py (42 lines)>>>
   1 #!/usr/bin/env python3
   2 """Verify an absent-submission rebuild, retaining both copies for inspection."""
   3 import hashlib
   4 import json
   5 from pathlib import Path
   6 import subprocess
   7 import tempfile
   8 
   9 ROOT=Path(__file__).resolve().parent.parent
  10 S=ROOT/'submission'
  11 W=ROOT/'work'
  12 
  13 def manifest(directory):
  14     return {str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest()
  15             for p in sorted(directory.rglob('*')) if p.is_file()}
  16 
  17 before=manifest(S)
  18 assert before, 'No current submission to compare'
  19 snapshot=Path(tempfile.mkdtemp(prefix='rebuild_check_',dir=W))
  20 saved=snapshot/'declared'
  21 S.rename(saved)
  22 try:
  23     subprocess.run(['bash',str(W/'rebuild.sh')],cwd=ROOT,check=True)
  24 except BaseException:
  25     if S.exists(): S.rename(snapshot/'incomplete_rebuild')
  26     saved.rename(S)
  27     raise
  28 
  29 after=manifest(S)
  30 result={'ok':before==after,'files':len(after),'snapshot':str(snapshot.relative_to(ROOT)),
  31         'missing':sorted(before.keys()-after.keys()),
  32         'extra':sorted(after.keys()-before.keys()),
  33         'changed':sorted(k for k in before.keys()&after.keys() if before[k]!=after[k]),
  34         'comparison':'Exact SHA256 byte equality, including report and every data artifact',
  35         'sha256':after}
  36 p=W/'rebuild_verification.json'
  37 tmp=p.with_name(p.name+'.tmp')
  38 tmp.write_text(json.dumps(result,indent=2))
  39 tmp.replace(p)
  40 print(json.dumps({k:v for k,v in result.items() if k!='sha256'},indent=2))
  41 if not result['ok']:
  42     raise SystemExit('Rebuild differs: inspect saved declared and rebuilt submissions')
<<<END FILE work/verify_rebuild.py>>>
<<<FILE work/write_report.py (106 lines)>>>
   1 #!/usr/bin/env python3
   2 """Build the method report from this revision's saved measurements."""
   3 import csv
   4 import json
   5 from pathlib import Path
   6 ROOT=Path(__file__).resolve().parent.parent
   7 W=ROOT/'work'
   8 S=ROOT/'submission'
   9 d=json.loads((W/'diagnostics.json').read_text())
  10 b=json.loads((W/'blocking_metrics.json').read_text())
  11 f=json.loads((W/'fusion_metrics.json').read_text())
  12 t=json.loads((W/'training_metrics.json').read_text()) if (W/'training_metrics.json').exists() else None
  13 coverage=list(csv.DictReader((W/'taxonomy_coverage.csv').open()))
  14 manual=list(csv.DictReader((W/'pair_overrides.csv').open())) if (W/'pair_overrides.csv').exists() else []
  15 possible=sum(v['possible'] for k,v in b.items() if 'possible' in v)
  16 blocking_table='\n'.join(f"| {k} | {v['possible']:,} | {v['candidates']:,} |" for k,v in b.items() if 'possible' in v)
  17 coverage_table='\n'.join(f"| {r['source']} | {r['attribute']} | {r['non_null']} | {r['canonical']} | {r['unmapped']} |" for r in coverage)
  18 missing_table='\n'.join(f"| {a} | {d['entities']-n:,} | {n:,} |" for a,n in f['missing'].items())
  19 if t:
  20     best=t['best']
  21     matching=f"""A saved **{best['description']}** classifier ensemble (Extra Trees / histogram gradient boosting / random forest weights: `{best['weights']}`) uses 63 evidence features: exact, compact, token and character name similarities; rare-token overlap; acronyms; source-URI/raw-name evidence; cached profile embedding similarity; geographic and industry agreement; founding-year differences; financial ratios; founder-list overlap; and regional/group/holding qualifiers. Missing values are unknown, not agreements. The candidate features are content-keyed and cached.
  22 
  23 The training script compared Extra Trees, histogram gradient boosting, random forests, and fixed-weight ensembles. Teacher labels were split into disjoint 75% training and 25% pair-level validation sets (seed 1729). It selected the ensemble and threshold **{best['threshold']:.2f}** on validation. The saved estimators are not retrained by rebuild.
  24 
  25 A first teacher-only model overgeneralized from easy DBpedia seed negatives to unrelated substring names in the candidate population. The final fit therefore adds **{t.get('additional_training_pairs',0):,} own training judgments**: {t.get('additional_training_analyst_pairs',0):,} reviewed analyst pairs and {t.get('additional_training_rule_negatives',0):,} conservative negative pseudo-labels (low full-name/token/URI/profile similarity without acronym support, usually conflicting countries). Half of these rule negatives are sampled randomly and half from the first model's highest-scoring eligible candidates, separately per source pair. Their labels come from our own explicit rules, not from a teacher or independent truth. Every teacher-labeled pair, including all validation pairs, is excluded from this augmentation. Exact added pairs and reasons are saved in `work/training_augmented.csv`. Total fit size: {t.get('total_fit_pairs',t['train_pairs']):,}. This trades sampling-shift errors for a risk of incorrectly rejecting rare aliases; the holdout is still not a population accuracy estimate.
  26 
  27 Requested teacher labels: **{t['labels']:,} pairs**, including **{t['positives']:,} positives**; train **{t['train_pairs']:,}**, validation **{t['validation_pairs']:,}**. The FullContact–Forbes request completed (2,016 labels); both DBpedia requests timed out after 7,200 seconds, and their saved 100-pair seed checkpoints were retained. No additional labels or successful completion are claimed for those two requests. Exact label sources are recorded in `work/training_metrics.json`.
  28 
  29 On that self-created teacher-label holdout, before analyst overrides and clustering: precision **{best['precision']:.4f}**, recall **{best['recall']:.4f}**, F1 **{best['f1']:.4f}**. These are not benchmark correctness estimates. Labels were actively surfaced by the labeling service; recall is optimistic, the teacher can be wrong, and records may occur on both sides of the pair-level split. The DBpedia source-pair validation samples are especially small. Per-pair validation results: `{json.dumps(t.get('validation_by_source_pair',{}),sort_keys=True)}`. Blocking retained {t['blocking_labeled_matches_retained']}/{t['labeled_matches']} labeled positives; this is only an optimistic label-retention diagnostic, not measured pair completeness.
  30 """
  31 else:
  32     matching='Teacher requests are still in progress. The interim lexical baseline accepts exact normalized names and selected high string similarities; no trained-matcher accuracy is claimed.\n'
  33 report=f"""# Companies integration — reproducible final pipeline
  34 
  35 ## Scope and evidence
  36 
  37 The pipeline integrates all **{d['membership_rows']:,}** supplied records: DBpedia 10,085; Forbes 2,000; FullContact 1,931. It retains unmatched records as singletons. One entity is one individually reported company; a parent, separately listed group member, regional subsidiary or brand is not automatically the same entity. All judgments and transformations use the supplied records, metadata and taxonomies. There is no independent correctness dataset or evaluator in this workspace.
  38 
  39 ## 1. Schema matching
  40 
  41 Source-native identifiers are `entity_uri`, `forbes_url`, and `Attribute_1`, preserved exactly in every join. Explicit field alignments are exported in `sm_mapping.csv`. DBpedia name, founding date, nation, headquarters, sector, assets, annual income and key people map to the corresponding target concepts. The observed `annual_income` magnitudes are annual revenue, not net profit. Forbes company, region, business segment, assets and sales map to name, country, industry, assets and revenue. Forbes `url` is a duplicate of `forbes_url`, not a separate target attribute. FullContact columns 2–6 are company name, country, city, founder evidence and founding date, inferred from types and representative values rather than column position alone. Missing attributes remain missing.
  42 
  43 ## 2. Normalization
  44 
  45 Every source record has a complete target-column row in `normalization/`. Name normalization removes terminal international legal forms and descriptive disambiguators, while preserving meaningful group, holding and geographic distinctions. Unicode comparison copies are transliterated; display names retain source spelling. Corrupt DBpedia display names are repaired only where their own percent-encoded resource URI supplies the spelling.
  46 
  47 Countries use the supplied CLDR canonical names, declared aliases, country codes and explicit saved variants. UK component countries are rolled up to the United Kingdom. Ambiguous or noncountry values remain empty. Industries use the supplied GICS **Industry Name**, with subindustry roll-ups and explicit semantic crosswalks in `work/industry_rules.json` and `work/industry_extra.json`. Broad terms such as Manufacturing, Technology and Final good are not forced into an unsupported GICS industry. `work/taxonomy_plan.json` states the closed-vocabulary policy.
  48 
  49 | Source | Attribute | Nonempty input | Canonical output | Unmapped |
  50 |---|---|---:|---:|---:|
  51 {coverage_table}
  52 
  53 Dates are ISO dates; year-only evidence uses January 1. Invalid or out-of-schema-range dates are empty rather than fabricated. Literal null strings are empty. Monetary CSV values are already absolute dollars, notwithstanding the Forbes metadata's description of billions: multiplying those numbers again would be wrong. Nonnegative numeric values are rounded to target integers; values outside target bounds are empty. Unspecified units in malformed small DBpedia financial amounts are not guessed.
  54 
  55 City cleanup removes state/country attachments and known aliases. Concatenated DBpedia locations are parsed using a country-conditioned gazetteer derived only from simple city observations in these same source tables; administrative regions are excluded. Multiple-location ambiguity is not fully resolvable. Founder strings are parsed safely into JSON arrays, with role-only entries, duplicate names and person-disambiguation parentheses removed. Predecessor-company names remain eligible under the schema.
  56 
  57 ## 3. Blocking
  58 
  59 The candidate set is a union of bidirectional character TF-IDF nearest neighbors (12 per direction), cached profile-embedding neighbors (15/20 by direction), exact normalized/compact/URI-derived names, and shared-token blocks capped at 1,500 pair products per token. Empty keys never create a block. The full union is exported, not sampled.
  60 
  61 | Source pair | Possible pairs | Candidates |
  62 |---|---:|---:|
  63 {blocking_table}
  64 
  65 Total: **{d['candidates']:,} / {possible:,}** possible cross-source pairs, a **{100*(1-d['candidates']/possible):.2f}%** reduction. Per-record candidates: minimum {b['per_record']['min']}, median {b['per_record']['median']:.0f}, 95th percentile {b['per_record']['p95']:.0f}, maximum {b['per_record']['max']}; **{b['per_record']['zero']} zero-candidate records**. The embeddings were obtained through the authorized embeddings-only endpoint and are cached row-aligned by source. No endpoint is used during rebuild. GPU availability was checked (`torch.cuda.is_available()` was true), but this pipeline uses CPU estimators and matrix operations.
  66 
  67 ## 4. Pairwise matching
  68 
  69 {matching}
  70 Separately, the analyst reviewed **{len(manual)}** source-only pairs ({sum(r['label']=='1' for r in manual)} accepted, {sum(r['label']=='0' for r in manual)} rejected), saved with reasons in `work/pair_overrides.csv`. These are our own judgments, not independent labels. Reviewed pairs outside the entire teacher-label set may also augment training as described above; no teacher validation pair is used for fitting. They address transparent aliases, lookalikes, acronyms, and parent/subsidiary boundaries. Examples include keeping Russian Alfa Group separate from Mexican ALFA, Chinese ICBC separate from the Canadian ICBC profile, US Bayer Corporation separate from German Bayer, and Heineken Holding separate from the operating-company profile. Analyst decisions replace pair scores with explicit high/low confidence values; manually rejected identities also act as clustering cannot-links. The reported classifier validation metrics precede these overrides.
  71 
  72 All **{d['scored_pairs']:,}** candidate pairs have a saved probability/evidence score and pre-clustering 0/1 decision. **{d['pairwise_accepted']:,}** pairwise decisions are positive. Scores are not asserted to be calibrated population probabilities under active-sampling shift.
  73 
  74 ## 5. Clustering and refinement
  75 
  76 Positive edges are processed in descending score order with deterministic ties. DBpedia and Forbes are individually reported company catalogs: DBpedia has no duplicate raw display names, and Forbes has one record per listed company, so each cluster permits at most one record from each of these sources. FullContact has observed duplicate names/profiles, so compatible duplicate FullContact records may share a cluster. FullContact multiplicity requires strong mutual name compatibility; manually rejected identities cannot be connected indirectly. Rejected competing edges are saved separately in `work/clustering_rejected.csv`. Unmatched records remain represented.
  77 
  78 Final accepted edges: **{d['accepted_edges']:,}**, by pair: `{json.dumps(d['edges_by_source_pair'],sort_keys=True)}`. These are actual accepted scored edges, not generated cluster closure. The final membership has **{d['entities']:,} entities**, including **{d['singletons']:,} singletons**. Cluster-size distribution: `{json.dumps(d['cluster_sizes'],sort_keys=True)}`. Clusters with within-source multiplicity: **{d['within_source_multiplicity']}**. Source-combination and coverage diagnostics are saved in `work/diagnostics.json`; no desired cluster count was used to tune decisions.
  79 
  80 ## 6. Attribute fusion and provenance
  81 
  82 Fusion reads the final normalized members, not a stale earlier clustering. It ignores empty values and preserves meaningful numeric zero. Nonempty agreement resolves country, founding year and city first, followed by deterministic source preference. Tie preferences are Forbes then DBpedia then FullContact for country/name/industry/finances, and DBpedia then FullContact for founding, city and founder evidence. A clean FullContact city may complete/replace a compound DBpedia location when the source location supports that city and the country agrees. A source-supported strict superset may complete a partial founder list; contradictory founder lists are not blindly unioned. Other unresolved founder conflicts prefer DBpedia. These source orders are documented heuristics, not measured accuracy weights.
  83 
  84 Forbes financial observations are preferred over DBpedia's heterogeneous monetary fields. Different reporting vintages are not averaged. The target's temporal goal is 2016; the supplied metadata describe older observations, so the pipeline uses the available source observations rather than inventing 2016 values or retrieving current profiles. This limits temporal accuracy.
  85 
  86 Every populated non-ID fused attribute has member-record provenance in `fusion/provenance.csv` (**{d['provenance_cells']:,} cells**). The audit verifies the chosen value exists in its own normalized member evidence, that every contributor is a member, and that membership joins match fused entity identifiers. Attribute disagreements and missingness are diagnostics, not fusion accuracy.
  87 
  88 | Attribute | Populated fused rows | Missing fused rows |
  89 |---|---:|---:|
  90 {missing_table}
  91 
  92 Disagreeing clusters by attribute: `{json.dumps(f['conflicting_clusters'],sort_keys=True)}`.
  93 
  94 ## 7. Validation, reproducibility and weaknesses
  95 
  96 Run `bash work/rebuild.sh`. It regenerates every submission data file and this report atomically, without network access, training or interactive steps. Code, crosswalks, cached embeddings/features, analyst judgments and saved model parameters are all in `work/`. The source files under `task/` are unchanged. Caches are invalidated when normalized evidence or feature revision changes. `work/verify_rebuild.py` performs an additional absent-`submission/` rebuild and exact SHA256 comparison of every generated file, including this report, recording the result in `work/rebuild_verification.json` and retaining a declared-output snapshot.
  97 
  98 The supplied self-label scorer also logs a post-override/clustering diagnostic in `work/metrics_log.jsonl`. This is not independent validation: analyst review overlaps some held-out pairs, and its result must not be substituted for the pre-override classifier metrics above. Its optional revision-snapshot helper was unavailable (`ModuleNotFoundError: revisions`); our own earlier revision snapshots are retained under `work/revisions/`.
  99 
 100 `work/diagnose.py` checks full native-ID coverage, candidate/score equality, accepted-edge containment, taxonomy membership, scalar/list/date formats, membership/fusion joins and per-cell provenance. Its current error count is **{len(d['errors'])}**. `scripts/self_check.py` is also run by the entrypoint; it validates the submission contract, not correctness.
 101 
 102 Known weaknesses are sparse or misleading FullContact profiles, acronyms and unrelated namesakes, unresolved parent/subsidiary cases without explicit evidence, noncurrent financial data, ambiguous headquarters versus registration countries, malformed monetary units, compound locations and incomplete founder sets. Label-based metrics cannot establish benchmark precision/recall, blocking completeness or fused-value correctness.
 103 """
 104 for path in [W/'report.md',S/'report.md']:
 105     tmp=path.with_name(path.name+'.tmp'); tmp.write_text(report); tmp.replace(path)
 106 print('Wrote method report')
<<<END FILE work/write_report.py>>>
<<<FILE work/report.md (93 lines)>>>
   1 # Companies integration — reproducible final pipeline
   2 
   3 ## Scope and evidence
   4 
   5 The pipeline integrates all **14,016** supplied records: DBpedia 10,085; Forbes 2,000; FullContact 1,931. It retains unmatched records as singletons. One entity is one individually reported company; a parent, separately listed group member, regional subsidiary or brand is not automatically the same entity. All judgments and transformations use the supplied records, metadata and taxonomies. There is no independent correctness dataset or evaluator in this workspace.
   6 
   7 ## 1. Schema matching
   8 
   9 Source-native identifiers are `entity_uri`, `forbes_url`, and `Attribute_1`, preserved exactly in every join. Explicit field alignments are exported in `sm_mapping.csv`. DBpedia name, founding date, nation, headquarters, sector, assets, annual income and key people map to the corresponding target concepts. The observed `annual_income` magnitudes are annual revenue, not net profit. Forbes company, region, business segment, assets and sales map to name, country, industry, assets and revenue. Forbes `url` is a duplicate of `forbes_url`, not a separate target attribute. FullContact columns 2–6 are company name, country, city, founder evidence and founding date, inferred from types and representative values rather than column position alone. Missing attributes remain missing.
  10 
  11 ## 2. Normalization
  12 
  13 Every source record has a complete target-column row in `normalization/`. Name normalization removes terminal international legal forms and descriptive disambiguators, while preserving meaningful group, holding and geographic distinctions. Unicode comparison copies are transliterated; display names retain source spelling. Corrupt DBpedia display names are repaired only where their own percent-encoded resource URI supplies the spelling.
  14 
  15 Countries use the supplied CLDR canonical names, declared aliases, country codes and explicit saved variants. UK component countries are rolled up to the United Kingdom. Ambiguous or noncountry values remain empty. Industries use the supplied GICS **Industry Name**, with subindustry roll-ups and explicit semantic crosswalks in `work/industry_rules.json` and `work/industry_extra.json`. Broad terms such as Manufacturing, Technology and Final good are not forced into an unsupported GICS industry. `work/taxonomy_plan.json` states the closed-vocabulary policy.
  16 
  17 | Source | Attribute | Nonempty input | Canonical output | Unmapped |
  18 |---|---|---:|---:|---:|
  19 | dbpedia | country | 10085 | 10082 | 3 |
  20 | dbpedia | industry | 6878 | 6589 | 289 |
  21 | forbes | country | 1929 | 1929 | 0 |
  22 | forbes | industry | 1957 | 1957 | 0 |
  23 | fullcontact | country | 1423 | 1421 | 2 |
  24 | fullcontact | industry | 0 | 0 | 0 |
  25 
  26 Dates are ISO dates; year-only evidence uses January 1. Invalid or out-of-schema-range dates are empty rather than fabricated. Literal null strings are empty. Monetary CSV values are already absolute dollars, notwithstanding the Forbes metadata's description of billions: multiplying those numbers again would be wrong. Nonnegative numeric values are rounded to target integers; values outside target bounds are empty. Unspecified units in malformed small DBpedia financial amounts are not guessed.
  27 
  28 City cleanup removes state/country attachments and known aliases. Concatenated DBpedia locations are parsed using a country-conditioned gazetteer derived only from simple city observations in these same source tables; administrative regions are excluded. Multiple-location ambiguity is not fully resolvable. Founder strings are parsed safely into JSON arrays, with role-only entries, duplicate names and person-disambiguation parentheses removed. Predecessor-company names remain eligible under the schema.
  29 
  30 ## 3. Blocking
  31 
  32 The candidate set is a union of bidirectional character TF-IDF nearest neighbors (12 per direction), cached profile-embedding neighbors (15/20 by direction), exact normalized/compact/URI-derived names, and shared-token blocks capped at 1,500 pair products per token. Empty keys never create a block. The full union is exported, not sampled.
  33 
  34 | Source pair | Possible pairs | Candidates |
  35 |---|---:|---:|
  36 | dbpedia:forbes | 20,170,000 | 257,193 |
  37 | dbpedia:fullcontact | 19,474,135 | 256,831 |
  38 | forbes:fullcontact | 3,862,000 | 77,509 |
  39 
  40 Total: **591,533 / 43,506,135** possible cross-source pairs, a **98.64%** reduction. Per-record candidates: minimum 30, median 54, 95th percentile 231, maximum 1022; **0 zero-candidate records**. The embeddings were obtained through the authorized embeddings-only endpoint and are cached row-aligned by source. No endpoint is used during rebuild. GPU availability was checked (`torch.cuda.is_available()` was true), but this pipeline uses CPU estimators and matrix operations.
  41 
  42 ## 4. Pairwise matching
  43 
  44 A saved **all** classifier ensemble (Extra Trees / histogram gradient boosting / random forest weights: `[0.35, 0.45, 0.2]`) uses 63 evidence features: exact, compact, token and character name similarities; rare-token overlap; acronyms; source-URI/raw-name evidence; cached profile embedding similarity; geographic and industry agreement; founding-year differences; financial ratios; founder-list overlap; and regional/group/holding qualifiers. Missing values are unknown, not agreements. The candidate features are content-keyed and cached.
  45 
  46 The training script compared Extra Trees, histogram gradient boosting, random forests, and fixed-weight ensembles. Teacher labels were split into disjoint 75% training and 25% pair-level validation sets (seed 1729). It selected the ensemble and threshold **0.21** on validation. The saved estimators are not retrained by rebuild.
  47 
  48 A first teacher-only model overgeneralized from easy DBpedia seed negatives to unrelated substring names in the candidate population. The final fit therefore adds **3,024 own training judgments**: 324 reviewed analyst pairs and 2,700 conservative negative pseudo-labels (low full-name/token/URI/profile similarity without acronym support, usually conflicting countries). Half of these rule negatives are sampled randomly and half from the first model's highest-scoring eligible candidates, separately per source pair. Their labels come from our own explicit rules, not from a teacher or independent truth. Every teacher-labeled pair, including all validation pairs, is excluded from this augmentation. Exact added pairs and reasons are saved in `work/training_augmented.csv`. Total fit size: 4,686. This trades sampling-shift errors for a risk of incorrectly rejecting rare aliases; the holdout is still not a population accuracy estimate.
  49 
  50 Requested teacher labels: **2,216 pairs**, including **394 positives**; train **1,662**, validation **554**. The FullContact–Forbes request completed (2,016 labels); both DBpedia requests timed out after 7,200 seconds, and their saved 100-pair seed checkpoints were retained. No additional labels or successful completion are claimed for those two requests. Exact label sources are recorded in `work/training_metrics.json`.
  51 
  52 On that self-created teacher-label holdout, before analyst overrides and clustering: precision **0.9151**, recall **0.9700**, F1 **0.9417**. These are not benchmark correctness estimates. Labels were actively surfaced by the labeling service; recall is optimistic, the teacher can be wrong, and records may occur on both sides of the pair-level split. The DBpedia source-pair validation samples are especially small. Per-pair validation results: `{"dbpedia:forbes": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "dbpedia:fullcontact": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "forbes:fullcontact": {"f1": 0.9310344827586207, "pairs": 504, "positives": 84, "precision": 0.9, "recall": 0.9642857142857143}}`. Blocking retained 394/394 labeled positives; this is only an optimistic label-retention diagnostic, not measured pair completeness.
  53 
  54 Separately, the analyst reviewed **480** source-only pairs (35 accepted, 445 rejected), saved with reasons in `work/pair_overrides.csv`. These are our own judgments, not independent labels. Reviewed pairs outside the entire teacher-label set may also augment training as described above; no teacher validation pair is used for fitting. They address transparent aliases, lookalikes, acronyms, and parent/subsidiary boundaries. Examples include keeping Russian Alfa Group separate from Mexican ALFA, Chinese ICBC separate from the Canadian ICBC profile, US Bayer Corporation separate from German Bayer, and Heineken Holding separate from the operating-company profile. Analyst decisions replace pair scores with explicit high/low confidence values; manually rejected identities also act as clustering cannot-links. The reported classifier validation metrics precede these overrides.
  55 
  56 All **591,533** candidate pairs have a saved probability/evidence score and pre-clustering 0/1 decision. **1,650** pairwise decisions are positive. Scores are not asserted to be calibrated population probabilities under active-sampling shift.
  57 
  58 ## 5. Clustering and refinement
  59 
  60 Positive edges are processed in descending score order with deterministic ties. DBpedia and Forbes are individually reported company catalogs: DBpedia has no duplicate raw display names, and Forbes has one record per listed company, so each cluster permits at most one record from each of these sources. FullContact has observed duplicate names/profiles, so compatible duplicate FullContact records may share a cluster. FullContact multiplicity requires strong mutual name compatibility; manually rejected identities cannot be connected indirectly. Rejected competing edges are saved separately in `work/clustering_rejected.csv`. Unmatched records remain represented.
  61 
  62 Final accepted edges: **1,644**, by pair: `{"dbpedia:forbes": 407, "dbpedia:fullcontact": 635, "forbes:fullcontact": 602}`. These are actual accepted scored edges, not generated cluster closure. The final membership has **12,501 entities**, including **11,151 singletons**. Cluster-size distribution: `{"1": 11151, "2": 1191, "3": 154, "4": 4, "5": 1}`. Clusters with within-source multiplicity: **16**. Source-combination and coverage diagnostics are saved in `work/diagnostics.json`; no desired cluster count was used to tune decisions.
  63 
  64 ## 6. Attribute fusion and provenance
  65 
  66 Fusion reads the final normalized members, not a stale earlier clustering. It ignores empty values and preserves meaningful numeric zero. Nonempty agreement resolves country, founding year and city first, followed by deterministic source preference. Tie preferences are Forbes then DBpedia then FullContact for country/name/industry/finances, and DBpedia then FullContact for founding, city and founder evidence. A clean FullContact city may complete/replace a compound DBpedia location when the source location supports that city and the country agrees. A source-supported strict superset may complete a partial founder list; contradictory founder lists are not blindly unioned. Other unresolved founder conflicts prefer DBpedia. These source orders are documented heuristics, not measured accuracy weights.
  67 
  68 Forbes financial observations are preferred over DBpedia's heterogeneous monetary fields. Different reporting vintages are not averaged. The target's temporal goal is 2016; the supplied metadata describe older observations, so the pipeline uses the available source observations rather than inventing 2016 values or retrieving current profiles. This limits temporal accuracy.
  69 
  70 Every populated non-ID fused attribute has member-record provenance in `fusion/provenance.csv` (**61,274 cells**). The audit verifies the chosen value exists in its own normalized member evidence, that every contributor is a member, and that membership joins match fused entity identifiers. Attribute disagreements and missingness are diagnostics, not fusion accuracy.
  71 
  72 | Attribute | Populated fused rows | Missing fused rows |
  73 |---|---:|---:|
  74 | name | 12,501 | 0 |
  75 | founded | 10,696 | 1,805 |
  76 | country | 12,177 | 324 |
  77 | city | 10,274 | 2,227 |
  78 | industry | 8,201 | 4,300 |
  79 | assets | 2,509 | 9,992 |
  80 | revenue | 3,812 | 8,689 |
  81 | keypeople | 1,104 | 11,397 |
  82 
  83 Disagreeing clusters by attribute: `{"assets": 143, "city": 113, "country": 54, "founded": 88, "industry": 122, "keypeople": 12, "name": 308, "revenue": 232}`.
  84 
  85 ## 7. Validation, reproducibility and weaknesses
  86 
  87 Run `bash work/rebuild.sh`. It regenerates every submission data file and this report atomically, without network access, training or interactive steps. Code, crosswalks, cached embeddings/features, analyst judgments and saved model parameters are all in `work/`. The source files under `task/` are unchanged. Caches are invalidated when normalized evidence or feature revision changes. `work/verify_rebuild.py` performs an additional absent-`submission/` rebuild and exact SHA256 comparison of every generated file, including this report, recording the result in `work/rebuild_verification.json` and retaining a declared-output snapshot.
  88 
  89 The supplied self-label scorer also logs a post-override/clustering diagnostic in `work/metrics_log.jsonl`. This is not independent validation: analyst review overlaps some held-out pairs, and its result must not be substituted for the pre-override classifier metrics above. Its optional revision-snapshot helper was unavailable (`ModuleNotFoundError: revisions`); our own earlier revision snapshots are retained under `work/revisions/`.
  90 
  91 `work/diagnose.py` checks full native-ID coverage, candidate/score equality, accepted-edge containment, taxonomy membership, scalar/list/date formats, membership/fusion joins and per-cell provenance. Its current error count is **0**. `scripts/self_check.py` is also run by the entrypoint; it validates the submission contract, not correctness.
  92 
  93 Known weaknesses are sparse or misleading FullContact profiles, acronyms and unrelated namesakes, unresolved parent/subsidiary cases without explicit evidence, noncurrent financial data, ambiguous headquarters versus registration countries, malformed monetary units, compound locations and incomplete founder sets. Label-based metrics cannot establish benchmark precision/recall, blocking completeness or fused-value correctness.
<<<END FILE work/report.md>>>
<<<FILE work/revisions/teacher_only/submission/report.md (89 lines)>>>
   1 # Companies integration — reproducible final pipeline
   2 
   3 ## Scope and evidence
   4 
   5 The pipeline integrates all **14,016** supplied records: DBpedia 10,085; Forbes 2,000; FullContact 1,931. It retains unmatched records as singletons. One entity is one individually reported company; a parent, separately listed group member, regional subsidiary or brand is not automatically the same entity. All judgments and transformations use the supplied records, metadata and taxonomies. There is no independent correctness dataset or evaluator in this workspace.
   6 
   7 ## 1. Schema matching
   8 
   9 Source-native identifiers are `entity_uri`, `forbes_url`, and `Attribute_1`, preserved exactly in every join. Explicit field alignments are exported in `sm_mapping.csv`. DBpedia name, founding date, nation, headquarters, sector, assets, annual income and key people map to the corresponding target concepts. The observed `annual_income` magnitudes are annual revenue, not net profit. Forbes company, region, business segment, assets and sales map to name, country, industry, assets and revenue. Forbes `url` is a duplicate of `forbes_url`, not a separate target attribute. FullContact columns 2–6 are company name, country, city, founder evidence and founding date, inferred from types and representative values rather than column position alone. Missing attributes remain missing.
  10 
  11 ## 2. Normalization
  12 
  13 Every source record has a complete target-column row in `normalization/`. Name normalization removes terminal international legal forms and descriptive disambiguators, while preserving meaningful group, holding and geographic distinctions. Unicode comparison copies are transliterated; display names retain source spelling. Corrupt DBpedia display names are repaired only where their own percent-encoded resource URI supplies the spelling.
  14 
  15 Countries use the supplied CLDR canonical names, declared aliases, country codes and explicit saved variants. UK component countries are rolled up to the United Kingdom. Ambiguous or noncountry values remain empty. Industries use the supplied GICS **Industry Name**, with subindustry roll-ups and explicit semantic crosswalks in `work/industry_rules.json` and `work/industry_extra.json`. Broad terms such as Manufacturing, Technology and Final good are not forced into an unsupported GICS industry. `work/taxonomy_plan.json` states the closed-vocabulary policy.
  16 
  17 | Source | Attribute | Nonempty input | Canonical output | Unmapped |
  18 |---|---|---:|---:|---:|
  19 | dbpedia | country | 10085 | 10082 | 3 |
  20 | dbpedia | industry | 6878 | 6589 | 289 |
  21 | forbes | country | 1929 | 1929 | 0 |
  22 | forbes | industry | 1957 | 1957 | 0 |
  23 | fullcontact | country | 1423 | 1421 | 2 |
  24 | fullcontact | industry | 0 | 0 | 0 |
  25 
  26 Dates are ISO dates; year-only evidence uses January 1. Invalid or out-of-schema-range dates are empty rather than fabricated. Literal null strings are empty. Monetary CSV values are already absolute dollars, notwithstanding the Forbes metadata's description of billions: multiplying those numbers again would be wrong. Nonnegative numeric values are rounded to target integers; values outside target bounds are empty. Unspecified units in malformed small DBpedia financial amounts are not guessed.
  27 
  28 City cleanup removes state/country attachments and known aliases. Concatenated DBpedia locations are parsed using a country-conditioned gazetteer derived only from simple city observations in these same source tables; administrative regions are excluded. Multiple-location ambiguity is not fully resolvable. Founder strings are parsed safely into JSON arrays, with role-only entries, duplicate names and person-disambiguation parentheses removed. Predecessor-company names remain eligible under the schema.
  29 
  30 ## 3. Blocking
  31 
  32 The candidate set is a union of bidirectional character TF-IDF nearest neighbors (12 per direction), cached profile-embedding neighbors (15/20 by direction), exact normalized/compact/URI-derived names, and shared-token blocks capped at 1,500 pair products per token. Empty keys never create a block. The full union is exported, not sampled.
  33 
  34 | Source pair | Possible pairs | Candidates |
  35 |---|---:|---:|
  36 | dbpedia:forbes | 20,170,000 | 257,193 |
  37 | dbpedia:fullcontact | 19,474,135 | 256,831 |
  38 | forbes:fullcontact | 3,862,000 | 77,509 |
  39 
  40 Total: **591,533 / 43,506,135** possible cross-source pairs, a **98.64%** reduction. Per-record candidates: minimum 30, median 54, 95th percentile 231, maximum 1022; **0 zero-candidate records**. The embeddings were obtained through the authorized embeddings-only endpoint and are cached row-aligned by source. No endpoint is used during rebuild. GPU availability was checked (`torch.cuda.is_available()` was true), but this pipeline uses CPU estimators and matrix operations.
  41 
  42 ## 4. Pairwise matching
  43 
  44 A saved **all** classifier ensemble uses 63 evidence features: exact, compact, token and character name similarities; rare-token overlap; acronyms; source-URI/raw-name evidence; cached profile embedding similarity; geographic and industry agreement; founding-year differences; financial ratios; founder-list overlap; and regional/group/holding qualifiers. Missing values are unknown, not agreements. The candidate features are content-keyed and cached.
  45 
  46 The training script compared Extra Trees, histogram gradient boosting, random forests, and fixed-weight ensembles. It trained only on a 75% split and selected the ensemble and threshold **0.27** on the disjoint 25% pair-level validation split (seed 1729). The saved estimators are not retrained by rebuild.
  47 
  48 Requested teacher labels: **2,216 pairs**, including **-118 positives**; train **1,662**, validation **554**. The FullContact–Forbes request completed (2,016 labels); both DBpedia requests timed out after 7,200 seconds, and their saved 100-pair seed checkpoints were retained. No additional labels or successful completion are claimed for those two requests. Exact label sources are recorded in `work/training_metrics.json`.
  49 
  50 On that self-created teacher-label holdout, before analyst overrides and clustering: precision **0.9143**, recall **0.9600**, F1 **0.9366**. These are not benchmark correctness estimates. Labels were actively surfaced by the labeling service; recall is optimistic, the teacher can be wrong, and records may occur on both sides of the pair-level split. The DBpedia source-pair validation samples are especially small. Per-pair validation results: `{"dbpedia:forbes": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "dbpedia:fullcontact": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "forbes:fullcontact": {"f1": 0.9248554913294798, "pairs": 504, "positives": 84, "precision": 0.898876404494382, "recall": 0.9523809523809523}}`. Blocking retained 394/-118 labeled positives; this is only an optimistic label-retention diagnostic, not measured pair completeness.
  51 
  52 Separately, the analyst reviewed **334** source-only pairs (33 accepted, 301 rejected), saved with reasons in `work/pair_overrides.csv`. These are our own judgments, not independent labels, and are not used to train the teacher-holdout models. They address transparent aliases, lookalikes, acronyms, and parent/subsidiary boundaries. Examples include keeping Russian Alfa Group separate from Mexican ALFA, Chinese ICBC separate from the Canadian ICBC profile, US Bayer Corporation separate from German Bayer, and Heineken Holding separate from the operating-company profile. Analyst decisions replace pair scores with explicit high/low confidence values; manually rejected identities also act as clustering cannot-links. The reported classifier validation metrics precede these overrides.
  53 
  54 All **591,533** candidate pairs have a saved probability/evidence score and pre-clustering 0/1 decision. **2,761** pairwise decisions are positive. Scores are not asserted to be calibrated population probabilities under active-sampling shift.
  55 
  56 ## 5. Clustering and refinement
  57 
  58 Positive edges are processed in descending score order with deterministic ties. DBpedia and Forbes are individually reported company catalogs: DBpedia has no duplicate raw display names, and Forbes has one record per listed company, so each cluster permits at most one record from each of these sources. FullContact has observed duplicate names/profiles, so compatible duplicate FullContact records may share a cluster. FullContact multiplicity requires strong mutual name compatibility; manually rejected identities cannot be connected indirectly. Rejected competing edges are saved separately in `work/clustering_rejected.csv`. Unmatched records remain represented.
  59 
  60 Final accepted edges: **2,033**, by pair: `{"dbpedia:forbes": 574, "dbpedia:fullcontact": 802, "forbes:fullcontact": 657}`. These are actual accepted scored edges, not generated cluster closure. The final membership has **12,162 entities**, including **10,562 singletons**. Cluster-size distribution: `{"1": 10562, "2": 1356, "3": 235, "4": 8, "5": 1}`. Clusters with within-source multiplicity: **16**. Source-combination and coverage diagnostics are saved in `work/diagnostics.json`; no desired cluster count was used to tune decisions.
  61 
  62 ## 6. Attribute fusion and provenance
  63 
  64 Fusion reads the final normalized members, not a stale earlier clustering. It ignores empty values and preserves meaningful numeric zero. Nonempty agreement resolves country, founding year and city first, followed by deterministic source preference. Tie preferences are Forbes then DBpedia then FullContact for country/name/industry/finances, and DBpedia then FullContact for founding, city and founder evidence. A clean FullContact city may complete/replace a compound DBpedia location when the source location supports that city and the country agrees. A source-supported strict superset may complete a partial founder list; contradictory founder lists are not blindly unioned. Other unresolved founder conflicts prefer DBpedia. These source orders are documented heuristics, not measured accuracy weights.
  65 
  66 Forbes financial observations are preferred over DBpedia's heterogeneous monetary fields. Different reporting vintages are not averaged. The target's temporal goal is 2016; the supplied metadata describe older observations, so the pipeline uses the available source observations rather than inventing 2016 values or retrieving current profiles. This limits temporal accuracy.
  67 
  68 Every populated non-ID fused attribute has member-record provenance in `fusion/provenance.csv` (**60,273 cells**). The audit verifies the chosen value exists in its own normalized member evidence, that every contributor is a member, and that membership joins match fused entity identifiers. Attribute disagreements and missingness are diagnostics, not fusion accuracy.
  69 
  70 | Attribute | Populated fused rows | Missing fused rows |
  71 |---|---:|---:|
  72 | name | 12,162 | 0 |
  73 | founded | 10,603 | 1,559 |
  74 | country | 11,903 | 259 |
  75 | city | 10,154 | 2,008 |
  76 | industry | 8,091 | 4,071 |
  77 | assets | 2,494 | 9,668 |
  78 | revenue | 3,764 | 8,398 |
  79 | keypeople | 1,102 | 11,060 |
  80 
  81 Disagreeing clusters by attribute: `{"assets": 158, "city": 199, "country": 207, "founded": 151, "industry": 203, "keypeople": 13, "name": 555, "revenue": 280}`.
  82 
  83 ## 7. Validation, reproducibility and weaknesses
  84 
  85 Run `bash work/rebuild.sh`. It regenerates every submission data file and this report atomically, without network access, training or interactive steps. Code, crosswalks, cached embeddings/features, analyst judgments and saved model parameters are all in `work/`. The source files under `task/` are unchanged. Caches are invalidated when normalized evidence or feature revision changes.
  86 
  87 `work/diagnose.py` checks full native-ID coverage, candidate/score equality, accepted-edge containment, taxonomy membership, scalar/list/date formats, membership/fusion joins and per-cell provenance. Its current error count is **0**. `scripts/self_check.py` is also run by the entrypoint; it validates the submission contract, not correctness.
  88 
  89 Known weaknesses are sparse or misleading FullContact profiles, acronyms and unrelated namesakes, unresolved parent/subsidiary cases without explicit evidence, noncurrent financial data, ambiguous headquarters versus registration countries, malformed monetary units, compound locations and incomplete founder sets. Label-based metrics cannot establish benchmark precision/recall, blocking completeness or fused-value correctness.
<<<END FILE work/revisions/teacher_only/submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,entity_uri,companies,id,1
   3 dbpedia,org_name,companies,name,1
   4 dbpedia,established,companies,founded,1
   5 dbpedia,nation,companies,country,1
   6 dbpedia,headquarters,companies,city,1
   7 dbpedia,sector,companies,industry,1
   8 dbpedia,total_assets_val,companies,assets,1
   9 dbpedia,annual_income,companies,revenue,1
  10 dbpedia,keypeople_name,companies,keypeople,1
  11 forbes,forbes_url,companies,id,1
  12 forbes,company,companies,name,1
  13 forbes,region,companies,country,1
  14 forbes,business_segment,companies,industry,1
  15 forbes,asset_value,companies,assets,1
  16 forbes,sales_figure,companies,revenue,1
  17 fullcontact,Attribute_1,companies,id,1
  18 fullcontact,Attribute_2,companies,name,1
  19 fullcontact,Attribute_3,companies,country,1
  20 fullcontact,Attribute_4,companies,city,1
  21 fullcontact,Attribute_5,companies,keypeople,1
  22 fullcontact,Attribute_6,companies,founded,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 1,
   3  "invocations_left": 11,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 2,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.2759,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.7241
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/5457538d1dab.json (31 lines)>>>
   1 {
   2  "id": "5457538d1dab",
   3  "left_csv": "task/input/data/forbes.csv",
   4  "right_csv": "task/input/data/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "forbes.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "forbes_url",
  10   "title": "company",
  11   "country": "region",
  12   "industry": "business_segment",
  13   "assets": "asset_value",
  14   "revenue": "sales_figure"
  15  },
  16  "right_schema_map": {
  17   "id": "entity_uri",
  18   "title": "org_name",
  19   "country": "nation",
  20   "city": "headquarters",
  21   "industry": "sector",
  22   "founded": "established",
  23   "founders": "keypeople_name",
  24   "assets": "total_assets_val",
  25   "revenue": "annual_income"
  26  },
  27  "target_size": 1800,
  28  "target_positives": 500,
  29  "faiss_k": 40,
  30  "run_name": "forbes_dbpedia"
  31 }
<<<END FILE work/adl/requests/5457538d1dab.json>>>
<<<FILE work/adl/requests/73051a10bedc.json (28 lines)>>>
   1 {
   2  "id": "73051a10bedc",
   3  "left_csv": "task/input/data/fullcontact.csv",
   4  "right_csv": "task/input/data/forbes.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "fullcontact.npy",
   7  "right_emb": "forbes.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "country": "Attribute_3",
  12   "city": "Attribute_4",
  13   "founders": "Attribute_5",
  14   "founded": "Attribute_6"
  15  },
  16  "right_schema_map": {
  17   "id": "forbes_url",
  18   "title": "company",
  19   "country": "region",
  20   "industry": "business_segment",
  21   "assets": "asset_value",
  22   "revenue": "sales_figure"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 450,
  26  "faiss_k": 40,
  27  "run_name": "fullcontact_forbes"
  28 }
<<<END FILE work/adl/requests/73051a10bedc.json>>>
<<<FILE work/adl/requests/f18a513e036c.json (31 lines)>>>
   1 {
   2  "id": "f18a513e036c",
   3  "left_csv": "task/input/data/fullcontact.csv",
   4  "right_csv": "task/input/data/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "fullcontact.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "Attribute_1",
  10   "title": "Attribute_2",
  11   "country": "Attribute_3",
  12   "city": "Attribute_4",
  13   "founders": "Attribute_5",
  14   "founded": "Attribute_6"
  15  },
  16  "right_schema_map": {
  17   "id": "entity_uri",
  18   "title": "org_name",
  19   "country": "nation",
  20   "city": "headquarters",
  21   "industry": "sector",
  22   "founded": "established",
  23   "founders": "keypeople_name",
  24   "assets": "total_assets_val",
  25   "revenue": "annual_income"
  26  },
  27  "target_size": 1800,
  28  "target_positives": 450,
  29  "faiss_k": 40,
  30  "run_name": "fullcontact_dbpedia"
  31 }
<<<END FILE work/adl/requests/f18a513e036c.json>>>
<<<FILE work/adl/responses/5457538d1dab.json (39 lines)>>>
   1 {
   2  "id": "5457538d1dab",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/task/input/data/forbes.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia-5457538d1dab/left_full.npy",
  12    "n_rows": 2000,
  13    "id_column": "forbes_url"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/task/input/data/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/forbes_dbpedia-5457538d1dab/right_full.npy",
  18    "n_rows": 10085,
  19    "id_column": "entity_uri"
  20   }
  21  },
  22  "cost_usd": 0.050891,
  23  "clamped": {
  24   "target_positives": 450
  25  },
  26  "note": "target_positives clamped 500->450",
  27  "quota_refunded": true,
  28  "invocation": 2,
  29  "quota": {
  30   "invocations_used": 2,
  31   "invocations_left": 10,
  32   "max_invocations": 12,
  33   "quota_refunds_used": 1,
  34   "max_quota_refunds": 3,
  35   "teacher_spend_usd": 0.196,
  36   "max_teacher_usd": 15.0,
  37   "teacher_usd_left": 14.804
  38  }
  39 }
<<<END FILE work/adl/responses/5457538d1dab.json>>>
<<<FILE work/adl/responses/73051a10bedc.json (45 lines)>>>
   1 {
   2  "id": "73051a10bedc",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_forbes-73051a10bedc/labels_final.csv",
   6  "n_labeled": 2016,
   7  "n_positive": 334,
   8  "cost_usd": 0.14513744000000003,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/task/input/data/fullcontact.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_forbes-73051a10bedc/left_full.npy",
  13    "n_rows": 1931,
  14    "id_column": "Attribute_1"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/task/input/data/forbes.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_forbes-73051a10bedc/right_full.npy",
  19    "n_rows": 2000,
  20    "id_column": "forbes_url"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 1931,
  26   "n_left_kept": 630,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.326
  29  },
  30  "clamped": {
  31   "target_positives": 375
  32  },
  33  "note": "target_positives clamped 450->375",
  34  "invocation": 1,
  35  "quota": {
  36   "invocations_used": 3,
  37   "invocations_left": 9,
  38   "max_invocations": 12,
  39   "quota_refunds_used": 0,
  40   "max_quota_refunds": 3,
  41   "teacher_spend_usd": 0.1451,
  42   "max_teacher_usd": 15.0,
  43   "teacher_usd_left": 14.8549
  44  }
  45 }
<<<END FILE work/adl/responses/73051a10bedc.json>>>
<<<FILE work/adl/responses/f18a513e036c.json (35 lines)>>>
   1 {
   2  "id": "f18a513e036c",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/task/input/data/fullcontact.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_dbpedia-f18a513e036c/left_full.npy",
  12    "n_rows": 1931,
  13    "id_column": "Attribute_1"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/task/input/data/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/companies/workspace/work/adl/runs/fullcontact_dbpedia-f18a513e036c/right_full.npy",
  18    "n_rows": 10085,
  19    "id_column": "entity_uri"
  20   }
  21  },
  22  "cost_usd": 0.079844,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 1,
  27   "invocations_left": 11,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 2,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.2759,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.7241
  34  }
  35 }
<<<END FILE work/adl/responses/f18a513e036c.json>>>
<<<FILE work/adl/runs/forbes_dbpedia-5457538d1dab/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same individually listed company, not to a group member, part, subsidiary, or brand of it.
<<<END FILE work/adl/runs/forbes_dbpedia-5457538d1dab/entity_definition.txt>>>
<<<FILE work/adl/runs/forbes_dbpedia-5457538d1dab/left_schema_map.json (1 line)>>>
   1 {"id": "forbes_url", "title": "company", "country": "region", "industry": "business_segment", "assets": "asset_value", "revenue": "sales_figure"}
<<<END FILE work/adl/runs/forbes_dbpedia-5457538d1dab/left_schema_map.json>>>
<<<FILE work/adl/runs/forbes_dbpedia-5457538d1dab/right_schema_map.json (1 line)>>>
   1 {"id": "entity_uri", "title": "org_name", "country": "nation", "city": "headquarters", "industry": "sector", "founded": "established", "founders": "keypeople_name", "assets": "total_assets_val", "revenue": "annual_income"}
<<<END FILE work/adl/runs/forbes_dbpedia-5457538d1dab/right_schema_map.json>>>
<<<FILE work/adl/runs/forbes_dbpedia-5457538d1dab/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 756,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 42,
  10   "queries_with_matches": 29,
  11   "token_usage": {
  12     "prompt_tokens": 189935,
  13     "completion_tokens": 86786,
  14     "total_tokens": 276721,
  15     "seed_prompt_tokens": 189935,
  16     "seed_completion_tokens": 86786,
  17     "seed_total_tokens": 276721,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/forbes_dbpedia-5457538d1dab/run_state.json>>>
<<<FILE work/adl/runs/fullcontact_dbpedia-f18a513e036c/left_schema_map.json (1 line)>>>
   1 {"id": "Attribute_1", "title": "Attribute_2", "country": "Attribute_3", "city": "Attribute_4", "founders": "Attribute_5", "founded": "Attribute_6"}
<<<END FILE work/adl/runs/fullcontact_dbpedia-f18a513e036c/left_schema_map.json>>>
<<<FILE work/adl/runs/fullcontact_dbpedia-f18a513e036c/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 1250,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 56,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 285815,
  13     "completion_tokens": 142248,
  14     "total_tokens": 428063,
  15     "seed_prompt_tokens": 285815,
  16     "seed_completion_tokens": 142248,
  17     "seed_total_tokens": 428063,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/fullcontact_dbpedia-f18a513e036c/run_state.json>>>
<<<FILE work/adl/runs/fullcontact_forbes-73051a10bedc/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2016,
   4   "final_pos": 334,
   5   "final_neg": 1682,
   6   "token_usage": {
   7     "prompt_tokens": 506190,
   8     "completion_tokens": 265253,
   9     "total_tokens": 771443,
  10     "seed_prompt_tokens": 74895,
  11     "seed_completion_tokens": 35795,
  12     "seed_total_tokens": 110690,
  13     "active_prompt_tokens": 431295,
  14     "active_completion_tokens": 229458,
  15     "active_total_tokens": 660753
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 506190,
  21     "completion_tokens": 265253,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/fullcontact_forbes-73051a10bedc/run_state.json>>>
<<<FILE work/adl/runs/fullcontact_forbes-73051a10bedc/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2016,
   6   "final_pos": 334,
   7   "final_neg": 1682,
   8   "target_total": 1500,
   9   "target_pos": 375,
  10   "target_neg": 1125,
  11   "faiss": {
  12     "faiss_queries": 630,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 40,
  16     "faiss_top_k": 38,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 25200,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 25200,
  22     "unique_pairs_after_cap": 25200,
  23     "source_pair_dedup_before": 25200,
  24     "source_pair_dedup_after": 25200,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 506190,
  31     "completion_tokens": 265253,
  32     "total_tokens": 771443,
  33     "seed_prompt_tokens": 74895,
  34     "seed_completion_tokens": 35795,
  35     "seed_total_tokens": 110690,
  36     "active_prompt_tokens": 431295,
  37     "active_completion_tokens": 229458,
  38     "active_total_tokens": 660753
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 506190,
  44     "completion_tokens": 265253,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/fullcontact_forbes-73051a10bedc/summary.json>>>
<<<FILE work/audit.log (1 line)>>>
   1 review files {'forbes_dbpedia': 6000, 'fullcontact_dbpedia': 5793, 'fullcontact_forbes': 5793} nonexact accepted 640
<<<END FILE work/audit.log>>>
<<<FILE work/blocking_metrics.json (21 lines)>>>
   1 {
   2   "dbpedia:forbes": {
   3     "possible": 20170000,
   4     "candidates": 257193
   5   },
   6   "dbpedia:fullcontact": {
   7     "possible": 19474135,
   8     "candidates": 256831
   9   },
  10   "forbes:fullcontact": {
  11     "possible": 3862000,
  12     "candidates": 77509
  13   },
  14   "per_record": {
  15     "min": 30,
  16     "median": 54.0,
  17     "p95": 231.0,
  18     "max": 1022,
  19     "zero": 0
  20   }
  21 }
<<<END FILE work/blocking_metrics.json>>>
<<<FILE work/clustering_rejected.csv (7 lines)>>>
   1 id1,id2,score
   2 http://dbpedia.org/resource/Macy's,http://www.forbes.com/companies/macys/,0.9689412
   3 http://dbpedia.org/resource/Royal_District_Nursing_Service_(South_Australia),fullcontact_1690,0.7544712
   4 http://www.forbes.com/companies/holcim/,fullcontact_470,0.7460062
   5 http://dbpedia.org/resource/Katha_Books,fullcontact_1473,0.6224911
   6 http://www.forbes.com/companies/actavis/,fullcontact_74,0.4604414
   7 http://www.forbes.com/companies/actavis/,fullcontact_75,0.4604414
<<<END FILE work/clustering_rejected.csv>>>
<<<FILE work/diagnostics.json (38 lines)>>>
   1 {
   2   "source_sizes": {
   3     "dbpedia": 10085,
   4     "forbes": 2000,
   5     "fullcontact": 1931
   6   },
   7   "membership_rows": 14016,
   8   "entities": 12501,
   9   "candidates": 591533,
  10   "scored_pairs": 591533,
  11   "pairwise_accepted": 1650,
  12   "accepted_edges": 1644,
  13   "edges_by_source_pair": {
  14     "dbpedia:forbes": 407,
  15     "dbpedia:fullcontact": 635,
  16     "forbes:fullcontact": 602
  17   },
  18   "cluster_sizes": {
  19     "1": 11151,
  20     "2": 1191,
  21     "3": 154,
  22     "5": 1,
  23     "4": 4
  24   },
  25   "singletons": 11151,
  26   "source_combinations": {
  27     "fullcontact": 826,
  28     "dbpedia+fullcontact": 487,
  29     "forbes+fullcontact": 453,
  30     "dbpedia+forbes+fullcontact": 146,
  31     "dbpedia": 9188,
  32     "dbpedia+forbes": 264,
  33     "forbes": 1137
  34   },
  35   "within_source_multiplicity": 16,
  36   "provenance_cells": 61274,
  37   "errors": []
  38 }
<<<END FILE work/diagnostics.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795707468.130086, "out": "forbes.npy", "n": 2000, "tokens": 17437, "cost_usd": 0.000349}
   2 {"ts": 1795707468.2478883, "out": "fullcontact.npy", "n": 1931, "tokens": 12957, "cost_usd": 0.000259}
   3 {"ts": 1795707476.696397, "out": "dbpedia.npy", "n": 10085, "tokens": 100187, "cost_usd": 0.002004}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/feature_importance.json (65 lines)>>>
   1 {
   2   "1": 0.21726665239919707,
   3   "15": 0.19932711981799045,
   4   "13": 0.1494488249173219,
   5   "27": 0.08213290959628784,
   6   "10": 0.04229324492554161,
   7   "11": 0.03698776487901486,
   8   "2": 0.03514606213435093,
   9   "26": 0.03361778888644396,
  10   "17": 0.019430030556770513,
  11   "44": 0.016084423118637066,
  12   "29": 0.01476735631359053,
  13   "16": 0.013149276980497645,
  14   "28": 0.010294666531455323,
  15   "53": 0.009685332719592706,
  16   "14": 0.00955122363341278,
  17   "6": 0.007596473852388911,
  18   "49": 0.00695758698059498,
  19   "32": 0.006799432541567807,
  20   "12": 0.006157200431078814,
  21   "50": 0.005951214856371087,
  22   "52": 0.00549902481212862,
  23   "47": 0.005269654948529165,
  24   "51": 0.0047332613007715916,
  25   "36": 0.00451776380318066,
  26   "19": 0.0043712242834286555,
  27   "56": 0.003768932183501983,
  28   "42": 0.0033173334821211993,
  29   "5": 0.003050557929384596,
  30   "3": 0.0030075622638433015,
  31   "18": 0.002976672498030837,
  32   "8": 0.0028612500167576583,
  33   "20": 0.0027465716826555464,
  34   "9": 0.002598920360834664,
  35   "4": 0.002560925127232859,
  36   "7": 0.0024045082295892127,
  37   "54": 0.0023883222426428043,
  38   "45": 0.0022227861414268668,
  39   "39": 0.0022219835582251023,
  40   "37": 0.001976550227451119,
  41   "0": 0.0018428074513982173,
  42   "55": 0.0018072332104028795,
  43   "58": 0.0016359888187020104,
  44   "21": 0.0015816517573474078,
  45   "48": 0.00152131223946964,
  46   "38": 0.0013165844716466315,
  47   "46": 0.0012587753279415773,
  48   "40": 0.0007035689425889569,
  49   "35": 0.0006311987887162572,
  50   "41": 0.0005792610343428696,
  51   "57": 0.0004441043130344219,
  52   "30": 0.00044372894809314143,
  53   "31": 0.0004077660256512177,
  54   "43": 0.0003148349030317523,
  55   "33": 0.00019474009839260366,
  56   "34": 0.00017805250539734333,
  57   "22": 0.0,
  58   "23": 0.0,
  59   "24": 0.0,
  60   "25": 0.0,
  61   "59": 0.0,
  62   "60": 0.0,
  63   "61": 0.0,
  64   "62": 0.0
  65 }
<<<END FILE work/feature_importance.json>>>
<<<FILE work/final_revision.log (48 lines)>>>
   1 Features (591533, 63)
   2 Fusion {'records': 14016, 'entities': 12501, 'cluster_sizes': {1: 11151, 2: 1191, 3: 154, 5: 1, 4: 4}, 'populated': {'name': 12501, 'country': 12177, 'city': 10274, 'keypeople': 1104, 'founded': 10696, 'industry': 8201, 'assets': 2509, 'revenue': 3812}, 'conflicting_clusters': {'name': 308, 'founded': 88, 'city': 113, 'assets': 143, 'revenue': 232, 'country': 54, 'industry': 122, 'keypeople': 12}, 'missing': {'name': 0, 'founded': 1805, 'country': 324, 'city': 2227, 'industry': 4300, 'assets': 9992, 'revenue': 8689, 'keypeople': 11397}}
   3 {
   4   "source_sizes": {
   5     "dbpedia": 10085,
   6     "forbes": 2000,
   7     "fullcontact": 1931
   8   },
   9   "membership_rows": 14016,
  10   "entities": 12501,
  11   "candidates": 591533,
  12   "scored_pairs": 591533,
  13   "pairwise_accepted": 1650,
  14   "accepted_edges": 1644,
  15   "edges_by_source_pair": {
  16     "dbpedia:forbes": 407,
  17     "dbpedia:fullcontact": 635,
  18     "forbes:fullcontact": 602
  19   },
  20   "cluster_sizes": {
  21     "1": 11151,
  22     "2": 1191,
  23     "3": 154,
  24     "5": 1,
  25     "4": 4
  26   },
  27   "singletons": 11151,
  28   "source_combinations": {
  29     "fullcontact": 826,
  30     "dbpedia+fullcontact": 487,
  31     "forbes+fullcontact": 453,
  32     "dbpedia+forbes+fullcontact": 146,
  33     "dbpedia": 9188,
  34     "dbpedia+forbes": 264,
  35     "forbes": 1137
  36   },
  37   "within_source_multiplicity": 16,
  38   "provenance_cells": 61274,
  39   "errors": []
  40 }
  41 Wrote method report
  42 {
  43  "ok": false,
  44  "problems": [
  45   "submission/correspondences.csv changed since your last measurement of it (ledger row ts 1795715877.0680127) \u2014 the number you would act on describes a file that no longer exists. re-run scripts/eval_self.py score against it, then re-run scripts/self_check.py."
  46  ],
  47  "warnings": []
  48 }
<<<END FILE work/final_revision.log>>>
<<<FILE work/fusion_metrics.json (41 lines)>>>
   1 {
   2   "records": 14016,
   3   "entities": 12501,
   4   "cluster_sizes": {
   5     "1": 11151,
   6     "2": 1191,
   7     "3": 154,
   8     "5": 1,
   9     "4": 4
  10   },
  11   "populated": {
  12     "name": 12501,
  13     "country": 12177,
  14     "city": 10274,
  15     "keypeople": 1104,
  16     "founded": 10696,
  17     "industry": 8201,
  18     "assets": 2509,
  19     "revenue": 3812
  20   },
  21   "conflicting_clusters": {
  22     "name": 308,
  23     "founded": 88,
  24     "city": 113,
  25     "assets": 143,
  26     "revenue": 232,
  27     "country": 54,
  28     "industry": 122,
  29     "keypeople": 12
  30   },
  31   "missing": {
  32     "name": 0,
  33     "founded": 1805,
  34     "country": 324,
  35     "city": 2227,
  36     "industry": 4300,
  37     "assets": 9992,
  38     "revenue": 8689,
  39     "keypeople": 11397
  40   }
  41 }
<<<END FILE work/fusion_metrics.json>>>
<<<FILE work/location_revision.log (46 lines)>>>
   1 Blocking 591533 {'dbpedia:forbes': {'possible': 20170000, 'candidates': 257193}, 'dbpedia:fullcontact': {'possible': 19474135, 'candidates': 256831}, 'forbes:fullcontact': {'possible': 3862000, 'candidates': 77509}, 'per_record': {'min': 30, 'median': 54.0, 'p95': 231.0, 'max': 1022, 'zero': 0}}
   2 Features (591533, 63)
   3 Fusion {'records': 14016, 'entities': 12592, 'cluster_sizes': {1: 11320, 2: 1124, 3: 144, 4: 4}, 'populated': {'name': 12592, 'country': 12270, 'city': 10341, 'keypeople': 1105, 'founded': 10747, 'industry': 8220, 'assets': 2510, 'revenue': 3823}, 'conflicting_clusters': {'city': 106, 'founded': 76, 'assets': 142, 'revenue': 221, 'country': 76, 'industry': 121, 'name': 148, 'keypeople': 10}, 'missing': {'name': 0, 'founded': 1845, 'country': 322, 'city': 2251, 'industry': 4372, 'assets': 10082, 'revenue': 8769, 'keypeople': 11487}}
   4 {
   5   "source_sizes": {
   6     "dbpedia": 10085,
   7     "forbes": 2000,
   8     "fullcontact": 1931
   9   },
  10   "membership_rows": 14016,
  11   "entities": 12592,
  12   "candidates": 591533,
  13   "scored_pairs": 591533,
  14   "pairwise_accepted": 1566,
  15   "accepted_edges": 1557,
  16   "edges_by_source_pair": {
  17     "dbpedia:forbes": 390,
  18     "dbpedia:fullcontact": 563,
  19     "forbes:fullcontact": 604
  20   },
  21   "cluster_sizes": {
  22     "1": 11320,
  23     "2": 1124,
  24     "3": 144,
  25     "4": 4
  26   },
  27   "singletons": 11320,
  28   "source_combinations": {
  29     "fullcontact": 897,
  30     "dbpedia+fullcontact": 427,
  31     "forbes+fullcontact": 455,
  32     "dbpedia+forbes+fullcontact": 134,
  33     "dbpedia": 9268,
  34     "dbpedia+forbes": 256,
  35     "forbes": 1155
  36   },
  37   "within_source_multiplicity": 16,
  38   "provenance_cells": 61608,
  39   "errors": []
  40 }
  41 Wrote method report
  42 {
  43  "ok": true,
  44  "problems": [],
  45  "warnings": []
  46 }
<<<END FILE work/location_revision.log>>>
<<<FILE work/rebuild_verification.json (22 lines)>>>
   1 {
   2   "ok": true,
   3   "files": 11,
   4   "snapshot": "work/rebuild_check_cun6472c",
   5   "missing": [],
   6   "extra": [],
   7   "changed": [],
   8   "comparison": "Exact SHA256 byte equality, including report and every data artifact",
   9   "sha256": {
  10     "blocking/candidates.csv": "e403db0a31a2f6ad2daee2b973232ef6056adb4e864ed6c9bead68993e9a0f3f",
  11     "correspondences.csv": "a06060172bbae3ff695eab8c645804bb516c2eacad042b622d3f995a1cf839e9",
  12     "fused.csv": "be2c7bb33b7f9532163190eb9bf80ff2af07e2aba71d4f0c207d5e042dd2c738",
  13     "fusion/provenance.csv": "850c47668e243c9719148c978d7daca6b835234184f2a28aba1e45fec8c368bd",
  14     "matching/scored_pairs.csv": "25f5b1e3c8faf7f7f030e3270148dac608c6426c0a8d53186f8b1e79fbd82a58",
  15     "membership.csv": "fc150689f18749b542264fb844f366e8e6c5f1eec165db477b1d634655a00103",
  16     "normalization/dbpedia.csv": "e05da105727407bb9b3336cdd5a1b746c95804516c1cc3626ddfa2725de895c7",
  17     "normalization/forbes.csv": "fb7344068577715112b0492bb7eea970b18b0b65691069523fbabb6634c564ed",
  18     "normalization/fullcontact.csv": "e5c919c3fe2f6b0dfa1f5bd649cd707825635df817bf41ea995eafba8e0b989a",
  19     "report.md": "05e408c6a66034a49d91996d5b4fd33cebe1b987829b22ef8c8b970dc124b744",
  20     "sm_mapping.csv": "ea9e530b1fee8c830743dc1299f3de3957c168d45b262e48a21c525dee31d388"
  21   }
  22 }
<<<END FILE work/rebuild_verification.json>>>
<<<FILE work/rebuild_verification.log (55 lines)>>>
   1 Features (591533, 63)
   2 Fusion {'records': 14016, 'entities': 12501, 'cluster_sizes': {1: 11151, 2: 1191, 3: 154, 5: 1, 4: 4}, 'populated': {'name': 12501, 'country': 12177, 'city': 10274, 'keypeople': 1104, 'founded': 10696, 'industry': 8201, 'assets': 2509, 'revenue': 3812}, 'conflicting_clusters': {'name': 308, 'founded': 88, 'city': 113, 'assets': 143, 'revenue': 232, 'country': 54, 'industry': 122, 'keypeople': 12}, 'missing': {'name': 0, 'founded': 1805, 'country': 324, 'city': 2227, 'industry': 4300, 'assets': 9992, 'revenue': 8689, 'keypeople': 11397}}
   3 {
   4   "source_sizes": {
   5     "dbpedia": 10085,
   6     "forbes": 2000,
   7     "fullcontact": 1931
   8   },
   9   "membership_rows": 14016,
  10   "entities": 12501,
  11   "candidates": 591533,
  12   "scored_pairs": 591533,
  13   "pairwise_accepted": 1650,
  14   "accepted_edges": 1644,
  15   "edges_by_source_pair": {
  16     "dbpedia:forbes": 407,
  17     "dbpedia:fullcontact": 635,
  18     "forbes:fullcontact": 602
  19   },
  20   "cluster_sizes": {
  21     "1": 11151,
  22     "2": 1191,
  23     "3": 154,
  24     "5": 1,
  25     "4": 4
  26   },
  27   "singletons": 11151,
  28   "source_combinations": {
  29     "fullcontact": 826,
  30     "dbpedia+fullcontact": 487,
  31     "forbes+fullcontact": 453,
  32     "dbpedia+forbes+fullcontact": 146,
  33     "dbpedia": 9188,
  34     "dbpedia+forbes": 264,
  35     "forbes": 1137
  36   },
  37   "within_source_multiplicity": 16,
  38   "provenance_cells": 61274,
  39   "errors": []
  40 }
  41 Wrote method report
  42 {
  43  "ok": true,
  44  "problems": [],
  45  "warnings": []
  46 }
  47 {
  48   "ok": true,
  49   "files": 11,
  50   "snapshot": "work/rebuild_check_cun6472c",
  51   "missing": [],
  52   "extra": [],
  53   "changed": [],
  54   "comparison": "Exact SHA256 byte equality, including report and every data artifact"
  55 }
<<<END FILE work/rebuild_verification.log>>>
<<<FILE work/refined_revision.log (46 lines)>>>
   1 Features (591533, 63)
   2 Fusion {'records': 14016, 'entities': 12435, 'cluster_sizes': {1: 11038, 2: 1221, 3: 169, 4: 6, 5: 1}, 'populated': {'name': 12435, 'country': 12118, 'city': 10243, 'keypeople': 1103, 'founded': 10680, 'industry': 8181, 'assets': 2504, 'revenue': 3802}, 'conflicting_clusters': {'name': 366, 'founded': 99, 'city': 124, 'assets': 148, 'revenue': 242, 'country': 63, 'industry': 128, 'keypeople': 13}, 'missing': {'name': 0, 'founded': 1755, 'country': 317, 'city': 2192, 'industry': 4254, 'assets': 9931, 'revenue': 8633, 'keypeople': 11332}}
   3 {
   4   "source_sizes": {
   5     "dbpedia": 10085,
   6     "forbes": 2000,
   7     "fullcontact": 1931
   8   },
   9   "membership_rows": 14016,
  10   "entities": 12435,
  11   "candidates": 591533,
  12   "scored_pairs": 591533,
  13   "pairwise_accepted": 1793,
  14   "accepted_edges": 1715,
  15   "edges_by_source_pair": {
  16     "dbpedia:forbes": 431,
  17     "dbpedia:fullcontact": 668,
  18     "forbes:fullcontact": 616
  19   },
  20   "cluster_sizes": {
  21     "1": 11038,
  22     "2": 1221,
  23     "3": 169,
  24     "4": 6,
  25     "5": 1
  26   },
  27   "singletons": 11038,
  28   "source_combinations": {
  29     "fullcontact": 790,
  30     "dbpedia+fullcontact": 505,
  31     "forbes+fullcontact": 452,
  32     "dbpedia+forbes+fullcontact": 163,
  33     "dbpedia": 9140,
  34     "dbpedia+forbes": 277,
  35     "forbes": 1108
  36   },
  37   "within_source_multiplicity": 18,
  38   "provenance_cells": 61066,
  39   "errors": []
  40 }
  41 Wrote method report
  42 {
  43  "ok": true,
  44  "problems": [],
  45  "warnings": []
  46 }
<<<END FILE work/refined_revision.log>>>
<<<FILE work/reviewed_revision.log (46 lines)>>>
   1 Features (591533, 63)
   2 Fusion {'records': 14016, 'entities': 12495, 'cluster_sizes': {1: 11143, 2: 1190, 3: 156, 4: 5, 5: 1}, 'populated': {'name': 12495, 'country': 12171, 'city': 10270, 'keypeople': 1103, 'founded': 10694, 'industry': 8197, 'assets': 2509, 'revenue': 3811}, 'conflicting_clusters': {'name': 313, 'founded': 90, 'city': 115, 'assets': 143, 'revenue': 233, 'country': 56, 'industry': 125, 'keypeople': 13}, 'missing': {'name': 0, 'founded': 1801, 'country': 324, 'city': 2225, 'industry': 4298, 'assets': 9986, 'revenue': 8684, 'keypeople': 11392}}
   3 {
   4   "source_sizes": {
   5     "dbpedia": 10085,
   6     "forbes": 2000,
   7     "fullcontact": 1931
   8   },
   9   "membership_rows": 14016,
  10   "entities": 12495,
  11   "candidates": 591533,
  12   "scored_pairs": 591533,
  13   "pairwise_accepted": 1722,
  14   "accepted_edges": 1652,
  15   "edges_by_source_pair": {
  16     "dbpedia:forbes": 411,
  17     "dbpedia:fullcontact": 639,
  18     "forbes:fullcontact": 602
  19   },
  20   "cluster_sizes": {
  21     "1": 11143,
  22     "2": 1190,
  23     "3": 156,
  24     "4": 5,
  25     "5": 1
  26   },
  27   "singletons": 11143,
  28   "source_combinations": {
  29     "fullcontact": 825,
  30     "dbpedia+fullcontact": 488,
  31     "forbes+fullcontact": 449,
  32     "dbpedia+forbes+fullcontact": 149,
  33     "dbpedia": 9182,
  34     "dbpedia+forbes": 266,
  35     "forbes": 1136
  36   },
  37   "within_source_multiplicity": 17,
  38   "provenance_cells": 61250,
  39   "errors": []
  40 }
  41 Wrote method report
  42 {
  43  "ok": true,
  44  "problems": [],
  45  "warnings": []
  46 }
<<<END FILE work/reviewed_revision.log>>>
<<<FILE work/revisions/baseline/blocking_metrics.json (21 lines)>>>
   1 {
   2   "dbpedia:forbes": {
   3     "possible": 20170000,
   4     "candidates": 257889
   5   },
   6   "dbpedia:fullcontact": {
   7     "possible": 19474135,
   8     "candidates": 257817
   9   },
  10   "forbes:fullcontact": {
  11     "possible": 3862000,
  12     "candidates": 77566
  13   },
  14   "per_record": {
  15     "min": 30,
  16     "median": 54.0,
  17     "p95": 232.0,
  18     "max": 1019,
  19     "zero": 0
  20   }
  21 }
<<<END FILE work/revisions/baseline/blocking_metrics.json>>>
<<<FILE work/revisions/baseline/fusion_metrics.json (40 lines)>>>
   1 {
   2   "records": 14016,
   3   "entities": 12612,
   4   "cluster_sizes": {
   5     "3": 149,
   6     "1": 11367,
   7     "2": 1091,
   8     "4": 5
   9   },
  10   "populated": {
  11     "name": 12612,
  12     "founded": 10753,
  13     "country": 12293,
  14     "city": 10341,
  15     "industry": 8157,
  16     "assets": 2523,
  17     "revenue": 3835,
  18     "keypeople": 1105
  19   },
  20   "conflicting_clusters": {
  21     "country": 88,
  22     "city": 193,
  23     "industry": 119,
  24     "name": 158,
  25     "founded": 76,
  26     "assets": 129,
  27     "revenue": 210,
  28     "keypeople": 10
  29   },
  30   "missing": {
  31     "name": 0,
  32     "founded": 1859,
  33     "country": 319,
  34     "city": 2271,
  35     "industry": 4455,
  36     "assets": 10089,
  37     "revenue": 8777,
  38     "keypeople": 11507
  39   }
  40 }
<<<END FILE work/revisions/baseline/fusion_metrics.json>>>
<<<FILE work/taxonomy_coverage.csv (7 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 dbpedia,country,10085,10082,3,0.9997025285076847
   3 dbpedia,industry,6878,6589,289,0.957981971503344
   4 forbes,country,1929,1929,0,1.0
   5 forbes,industry,1957,1957,0,1.0
   6 fullcontact,country,1423,1421,2,0.9985945186226283
   7 fullcontact,industry,0,0,0,
<<<END FILE work/taxonomy_coverage.csv>>>
<<<FILE work/taxonomy_plan.json (23 lines)>>>
   1 {
   2   "country": {
   3     "path": "task/input/schemamatching/CLDR_Country_Taxonomy.csv",
   4     "canonical": "Country Name",
   5     "aliases": [
   6       "Country Short Name",
   7       "Country Variant Name",
   8       "Territory Code"
   9     ],
  10     "exhaustive": true
  11   },
  12   "industry": {
  13     "path": "task/input/schemamatching/GICS_Industry_Taxonomy.csv",
  14     "canonical": "Industry Name",
  15     "aliases": [
  16       "Sub-Industry Name"
  17     ],
  18     "exhaustive": true
  19   },
  20   "unmapped": "empty; no forced category for semantically ambiguous values",
  21   "list_serialization": "JSON",
  22   "money": "Already in absolute dollars in both CSVs; do not multiply Forbes values by 1e9 despite metadata description."
  23 }
<<<END FILE work/taxonomy_plan.json>>>
<<<FILE work/trained_revision.log (46 lines)>>>
   1 Features (591533, 63)
   2 Fusion {'records': 14016, 'entities': 12162, 'cluster_sizes': {1: 10562, 2: 1356, 3: 235, 4: 8, 5: 1}, 'populated': {'name': 12162, 'country': 11903, 'city': 10154, 'keypeople': 1102, 'founded': 10603, 'industry': 8091, 'assets': 2494, 'revenue': 3764}, 'conflicting_clusters': {'name': 555, 'founded': 151, 'city': 199, 'country': 207, 'industry': 203, 'assets': 158, 'revenue': 280, 'keypeople': 13}, 'missing': {'name': 0, 'founded': 1559, 'country': 259, 'city': 2008, 'industry': 4071, 'assets': 9668, 'revenue': 8398, 'keypeople': 11060}}
   3 {
   4   "source_sizes": {
   5     "dbpedia": 10085,
   6     "forbes": 2000,
   7     "fullcontact": 1931
   8   },
   9   "membership_rows": 14016,
  10   "entities": 12162,
  11   "candidates": 591533,
  12   "scored_pairs": 591533,
  13   "pairwise_accepted": 2761,
  14   "accepted_edges": 2033,
  15   "edges_by_source_pair": {
  16     "dbpedia:forbes": 574,
  17     "dbpedia:fullcontact": 802,
  18     "forbes:fullcontact": 657
  19   },
  20   "cluster_sizes": {
  21     "1": 10562,
  22     "2": 1356,
  23     "3": 235,
  24     "4": 8,
  25     "5": 1
  26   },
  27   "singletons": 10562,
  28   "source_combinations": {
  29     "fullcontact": 659,
  30     "dbpedia+fullcontact": 580,
  31     "forbes+fullcontact": 438,
  32     "dbpedia+forbes+fullcontact": 235,
  33     "dbpedia": 8923,
  34     "dbpedia+forbes": 347,
  35     "forbes": 980
  36   },
  37   "within_source_multiplicity": 16,
  38   "provenance_cells": 60273,
  39   "errors": []
  40 }
  41 Wrote method report
  42 {
  43  "ok": true,
  44  "problems": [],
  45  "warnings": []
  46 }
<<<END FILE work/trained_revision.log>>>
<<<FILE work/training.log (4 lines)>>>
   1 trained extra_trees AP 0.9824823104120214
   2 trained hist_gradient AP 0.9868457746985386
   3 trained random_forest AP 0.9822076850107586
   4 BEST {'description': 'all', 'weights': [0.35, 0.45, 0.2], 'threshold': 0.27, 'precision': 0.9142857142857143, 'recall': 0.96, 'f1': 0.9365853658536586}
<<<END FILE work/training.log>>>
<<<FILE work/training_refined.log (4 lines)>>>
   1 trained extra_trees AP 0.9861771117267953
   2 trained hist_gradient AP 0.9886106486126985
   3 trained random_forest AP 0.9842438498263634
   4 BEST {'description': 'all', 'weights': [0.35, 0.45, 0.2], 'threshold': 0.21, 'precision': 0.9150943396226415, 'recall': 0.97, 'f1': 0.941747572815534}
<<<END FILE work/training_refined.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 45,572,877 bytes; the same bytes as work/revisions/teacher_only/submission/blocking/candidates.csv (shown once)
submission/correspondences.csv: 130,401 bytes; CSV, 1,644 data rows; header: id1,id2,score
submission/fused.csv: 1,479,924 bytes; CSV, 12,501 data rows; header: _id,id,name,founded,country,city,industry,assets,revenue,keypeople
submission/fusion/provenance.csv: 4,816,988 bytes; CSV, 61,274 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 52,671,288 bytes; CSV, 591,533 data rows; header: id1,id2,score,decision
submission/membership.csv: 1,067,872 bytes; CSV, 14,016 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 1,609,311 bytes; the same bytes as work/revisions/teacher_only/submission/normalization/dbpedia.csv (shown once)
submission/normalization/forbes.csv: 330,806 bytes; the same bytes as work/revisions/teacher_only/submission/normalization/forbes.csv (shown once)
submission/normalization/fullcontact.csv: 151,883 bytes; the same bytes as work/revisions/teacher_only/submission/normalization/fullcontact.csv (shown once)
submission/report.md: 14,259 bytes; the same bytes as work/report.md (shown once)
work/adl/runs/forbes_dbpedia-5457538d1dab/faiss_candidates.csv: 3,462,539 bytes; CSV, 27,360 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/forbes_dbpedia-5457538d1dab/left_full.npy: 2,048,128 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia-5457538d1dab/prefiltered_left.csv: 115,224 bytes; CSV, 684 data rows; header: forbes_url,company,url,region,business_segment,asset_value,sales_figure
work/adl/runs/forbes_dbpedia-5457538d1dab/prefiltered_left.npy: 700,544 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia-5457538d1dab/right_full.npy: 10,327,168 bytes; binary (.npy), not opened
work/adl/runs/forbes_dbpedia-5457538d1dab/seed_labels.csv: 13,952 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/forbes_dbpedia-5457538d1dab/seed_labels_internal.csv: 4,497 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/fullcontact_dbpedia-f18a513e036c/entity_definition.txt: 154 bytes; the same bytes as work/adl/runs/forbes_dbpedia-5457538d1dab/entity_definition.txt (shown once)
work/adl/runs/fullcontact_dbpedia-f18a513e036c/faiss_candidates.csv: 3,110,949 bytes; CSV, 33,720 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/fullcontact_dbpedia-f18a513e036c/left_full.npy: 1,977,472 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_dbpedia-f18a513e036c/prefiltered_left.csv: 52,846 bytes; CSV, 843 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6
work/adl/runs/fullcontact_dbpedia-f18a513e036c/prefiltered_left.npy: 863,360 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_dbpedia-f18a513e036c/right_full.npy: 10,327,168 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_dbpedia-f18a513e036c/right_schema_map.json: 222 bytes; the same bytes as work/adl/runs/forbes_dbpedia-5457538d1dab/right_schema_map.json (shown once)
work/adl/runs/fullcontact_dbpedia-f18a513e036c/seed_labels.csv: 10,486 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/fullcontact_dbpedia-f18a513e036c/seed_labels_internal.csv: 4,475 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/fullcontact_forbes-73051a10bedc/active_labels_latest.csv: 287,352 bytes; CSV, 2,016 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/fullcontact_forbes-73051a10bedc/entity_definition.txt: 154 bytes; the same bytes as work/adl/runs/forbes_dbpedia-5457538d1dab/entity_definition.txt (shown once)
work/adl/runs/fullcontact_forbes-73051a10bedc/faiss_candidates.csv: 2,362,678 bytes; CSV, 25,200 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/fullcontact_forbes-73051a10bedc/labels_final.csv: 287,352 bytes; the same bytes as work/adl/runs/fullcontact_forbes-73051a10bedc/active_labels_latest.csv (shown once)
work/adl/runs/fullcontact_forbes-73051a10bedc/left_full.npy: 1,977,472 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_forbes-73051a10bedc/left_schema_map.json: 147 bytes; the same bytes as work/adl/runs/fullcontact_dbpedia-f18a513e036c/left_schema_map.json (shown once)
work/adl/runs/fullcontact_forbes-73051a10bedc/prefiltered_left.csv: 36,858 bytes; CSV, 630 data rows; header: Attribute_1,Attribute_2,Attribute_3,Attribute_4,Attribute_5,Attribute_6
work/adl/runs/fullcontact_forbes-73051a10bedc/prefiltered_left.npy: 645,248 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_forbes-73051a10bedc/right_full.npy: 2,048,128 bytes; binary (.npy), not opened
work/adl/runs/fullcontact_forbes-73051a10bedc/right_schema_map.json: 145 bytes; the same bytes as work/adl/runs/forbes_dbpedia-5457538d1dab/left_schema_map.json (shown once)
work/adl/runs/fullcontact_forbes-73051a10bedc/seed_labels.csv: 10,677 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/fullcontact_forbes-73051a10bedc/seed_labels_internal.csv: 4,445 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/alternative_judgments.csv: 20,214 bytes; CSV, 75 data rows; header: id1,id2,label,name1,name2,reason
work/analyst_judgments.csv: 72,331 bytes; CSV, 334 data rows; header: id1,id2,label,reason,name1,name2
work/candidate_features.npz: 26,862,553 bytes; binary (.npz), not opened
work/emb/dbpedia.npy: 10,327,168 bytes; binary (.npy), not opened
work/emb/forbes.npy: 2,048,128 bytes; binary (.npy), not opened
work/emb/fullcontact.npy: 1,977,472 bytes; binary (.npy), not opened
work/final_identity_review.csv: 84,127 bytes; CSV, 449 data rows; header: index,id1,id2,score,name1,name2,country1,country2,founded1,founded2,city1,city2,source1,source2
work/final_self_eval.log: 3,784 bytes; text, 129 lines
work/industry_extra.json: 2,838 bytes; JSON object of 65 keys, the first key "Computer-aided audit tools", values string
work/industry_rules.json: 21,533 bytes; JSON object of 66 keys, the first key "Banks", values list
work/initial_review_forbes_dbpedia.csv: 1,197,616 bytes; CSV, 6,000 data rows; header: id1,id2,rank,score,name1,name2,country1,country2,city1,city2,founded1,founded2,lexical,core,char,embedding,clustered
work/labels_train.csv: 118,873 bytes; CSV, 1,662 data rows; header: id1,id2,label
work/labels_val.csv: 39,415 bytes; CSV, 554 data rows; header: id1,id2,label
work/matcher.joblib: 2,600,862 bytes; binary (.joblib), not opened
work/metrics_log.jsonl: 3,582 bytes; text, 2 lines
work/pair_overrides.csv: 106,350 bytes; CSV, 480 data rows; header: id1,id2,label,name1,name2,reason
work/review_accepted.csv: 95,677 bytes; CSV, 640 data rows; header: id1,id2,score,name1,name2,country1,country2,city1,city2
work/review_forbes_dbpedia.csv: 1,349,976 bytes; CSV, 6,000 data rows; header: id1,id2,rank,score,name1,name2,country1,country2,city1,city2,founded1,founded2,lexical,core,char,embedding,clustered
work/review_fullcontact_dbpedia.csv: 1,173,245 bytes; CSV, 5,793 data rows; header: id1,id2,rank,score,name1,name2,country1,country2,city1,city2,founded1,founded2,lexical,core,char,embedding,clustered
work/review_fullcontact_forbes.csv: 936,156 bytes; CSV, 5,793 data rows; header: id1,id2,rank,score,name1,name2,country1,country2,city1,city2,founded1,founded2,lexical,core,char,embedding,clustered
work/revisions/baseline/correspondences.csv: 120,976 bytes; CSV, 1,546 data rows; header: id1,id2,score
work/revisions/baseline/normalization/dbpedia.csv: 1,625,089 bytes; CSV, 10,085 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/baseline/normalization/forbes.csv: 330,826 bytes; CSV, 2,000 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/baseline/normalization/fullcontact.csv: 152,036 bytes; CSV, 1,931 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/teacher_only/matcher.joblib: 1,759,014 bytes; binary (.joblib), not opened
work/revisions/teacher_only/submission/blocking/candidates.csv: 45,572,877 bytes; CSV, 591,533 data rows; header: id1,id2
work/revisions/teacher_only/submission/correspondences.csv: 162,561 bytes; CSV, 2,033 data rows; header: id1,id2,score
work/revisions/teacher_only/submission/fused.csv: 1,448,084 bytes; CSV, 12,162 data rows; header: _id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/teacher_only/submission/fusion/provenance.csv: 4,760,181 bytes; CSV, 60,273 data rows; header: _id,attribute,record_ids
work/revisions/teacher_only/submission/matching/scored_pairs.csv: 52,671,288 bytes; CSV, 591,533 data rows; header: id1,id2,score,decision
work/revisions/teacher_only/submission/membership.csv: 1,067,872 bytes; CSV, 14,016 data rows; header: record_id,source,cluster_id
work/revisions/teacher_only/submission/normalization/dbpedia.csv: 1,609,311 bytes; CSV, 10,085 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/teacher_only/submission/normalization/forbes.csv: 330,806 bytes; CSV, 2,000 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/teacher_only/submission/normalization/fullcontact.csv: 151,883 bytes; CSV, 1,931 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
work/revisions/teacher_only/submission/sm_mapping.csv: 911 bytes; the same bytes as submission/sm_mapping.csv (shown once)
work/revisions/teacher_only/training_metrics.json: 6,229 bytes; JSON object of 15 keys, the first key "labels", values list / number / object / string
work/source_profile.txt: 81,768 bytes; text, 2,599 lines
work/training_augmented.csv: 459,438 bytes; CSV, 3,024 data rows; header: id1,id2,label,reason
work/training_metrics.json: 6,603 bytes; JSON object of 21 keys, the first key "labels", values list / number / object / string
work/validation_predictions.csv: 50,361 bytes; CSV, 554 data rows; header: id1,id2,label,score,decision