The files of workspace/work/ and workspace/submission/ as the run left them (115 files; pylibs/, bin/ and __pycache__/ left out). 42 files follow in full, each line with its number; then one line of facts per other file (73).
<<<FILE work/rebuild.sh (7 lines)>>>
   1 #!/usr/bin/env bash
   2 set -euo pipefail
   3 ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
   4 export OPENBLAS_NUM_THREADS=4
   5 export OMP_NUM_THREADS=4
   6 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
   7 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/audit.py (52 lines)>>>
   1 import csv,json,re
   2 from pathlib import Path
   3 from collections import defaultdict,Counter
   4 ROOT=Path(__file__).resolve().parents[1]
   5 def read(p):return list(csv.DictReader((ROOT/p).open()))
   6 def main():
   7  schema=json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties']
   8  norm={}; sources={}
   9  for source,idcol in [('dbpedia','wiki_ref'),('metacritic','mc_id'),('sales','rec_id')]:
  10   raw=read(f'task/input/data/{source}.csv');rows=read(f'submission/normalization/{source}.csv')
  11   assert len(raw)==len(rows)
  12   assert {r[idcol] for r in raw}=={r['record_id'] for r in rows}
  13   for r in rows:norm[r['record_id']]=r;sources[r['record_id']]=source
  14  members=read('submission/membership.csv');fused=read('submission/fused.csv');group=defaultdict(list)
  15  assert len(members)==len(norm)==len({r['record_id'] for r in members})
  16  assignment={r['record_id']:r['cluster_id'] for r in members}
  17  for r in members:
  18   assert sources[r['record_id']]==r['source'];group[r['cluster_id']].append(r['record_id'])
  19  assert set(group)=={r['_id'] for r in fused}
  20  parents={r[c]:r['Genre Name'] for r in read('task/input/schemamatching/Video_Game_Genres_Taxonomy.csv') for c in ['Genre Name','Subgenre Name','Sub-Subgenre Name']}
  21  for r in fused:
  22   ids=group[r['_id']]
  23   assert len({norm[i]['platform'] for i in ids if norm[i]['platform']})<=1
  24   for a,spec in schema.items():
  25    value=r[a]
  26    if not value:continue
  27    if spec['type']=='integer': assert re.fullmatch(r'\d+',value),(a,value)
  28    if spec['type'] in ['number','integer']:assert spec.get('minimum',float('-inf'))<=float(value)<=spec.get('maximum',float('inf'))
  29    if a=='releaseYear': assert re.fullmatch(r'\d{4}-\d{2}-\d{2}',value)
  30    if a=='ESRB':assert value in {'E','E10+','T','M','AO','RP','RP-LM17'}
  31    if 'maxLength' in spec:assert len(value)<=spec['maxLength']
  32    if a=='genres':
  33     vals=set(json.loads(value));assert len(vals)<=10
  34     supported={g for i in ids for g in (json.loads(norm[i]['genres']) if norm[i]['genres'] else [])}
  35     supported|={parents[g] for g in list(supported) if g in parents}
  36     assert vals<=supported
  37    elif a!='id':assert value in {norm[i][a] for i in ids},(r['_id'],a,value)
  38  provenance=read('submission/fusion/provenance.csv')
  39  for p in provenance:
  40   assert set(p['record_ids'].split('|'))<=set(group[p['_id']])
  41  candidates={tuple(sorted((r['id1'],r['id2']))) for r in read('submission/blocking/candidates.csv')}
  42  decision={tuple(sorted((r['id1'],r['id2']))):r['decision'] for r in read('submission/matching/scored_pairs.csv')}
  43  assert candidates==set(decision)
  44  corr=read('submission/correspondences.csv')
  45  for r in corr:
  46   pair=tuple(sorted((r['id1'],r['id2'])))
  47   assert pair in candidates and decision[pair]=='1'
  48   assert sources[r['id1']]!=sources[r['id2']]
  49   assert assignment[r['id1']]==assignment[r['id2']]
  50  out={'native_record_coverage':len(norm),'fused_entities':len(fused),'membership_complete_unique':True,'candidate_pairs':len(candidates),'scored_pairs_cover_candidates':True,'accepted_edges':len(corr),'all_edges_within_final_clusters':True,'all_platforms_coherent':True,'all_scalar_fused_values_member_supported':True,'provenance_rows':len(provenance),'provenance_member_resolution':True,'populated_value_schema_checks':'passed; missing values retained rather than fabricated','max_cluster_size':max(map(len,group.values()))}
  51  (ROOT/'work/audit.json').write_text(json.dumps(out,indent=2));print(json.dumps(out,indent=2))
  52 if __name__=='__main__':main()
<<<END FILE work/audit.py>>>
<<<FILE work/normalize.py (141 lines)>>>
   1 import csv, json, re, unicodedata
   2 from pathlib import Path
   3 from collections import Counter
   4 ROOT = Path(__file__).resolve().parents[1]
   5 OUT = ROOT / 'submission'
   6 ATTRS = list(json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties'])
   7 MAP = {
   8  'dbpedia': {'wiki_ref':'id','title':'name','launch_yr':'releaseYear','studio':'developer','system':'platform','genre':'genres','franchise':'series'},
   9  'metacritic': {'mc_id':'id','game_title':'name','year_published':'releaseYear','made_by':'developer','console':'platform','genres':'genres','press_rating':'criticScore','player_rating':'userScore','age_rating':'ESRB'},
  10  'sales': {'rec_id':'id','prod_title':'name','launch_dt':'releaseYear','studio':'developer','dist':'publisher','hw':'platform','genre':'genres','press_score':'criticScore','comm_rating':'userScore','age_classification':'ESRB'}
  11 }
  12 def write_csv(path, fields, rows):
  13  path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
  14  tmp = path.with_name(path.name+'.tmp')
  15  with tmp.open('w', newline='') as f:
  16   w=csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
  17  tmp.replace(path)
  18 def key(x):
  19  return re.sub(r'[^a-z0-9]+','',unicodedata.normalize('NFKD',x).encode('ascii','ignore').decode().lower())
  20 def clean(x):
  21  return re.sub(r'\s+', ' ',unicodedata.normalize('NFC', x)).strip()
  22 PLAT = {}
  23 def pa(canonical, *aliases):
  24  for a in (canonical,)+aliases: PLAT[key(a)]=canonical
  25 for r in csv.DictReader((ROOT/'task/input/schemamatching/Gaming_Platforms_Taxonomy.csv').open()): pa(r['Platform Name'])
  26 pa('Windows PC','PC','Microsoft Windows','Windows','Personal computer','Windows 95','Windows 98','Windows XP','Windows Vista','Windows 7','Windows 8','Windows 10','IBM PC compatible','IBM PC','Win')
  27 pa('macOS','Mac OS X','MacOS','OS X','Mac OS','Macintosh','Classic Mac OS','Mac')
  28 pa('Linux / SteamOS','Linux','SteamOS')
  29 pa('PlayStation','Playstation','PS','PS1','PSX')
  30 for n in range(2,6): pa(f'PlayStation {n}',f'PS{n}',f'Playstation {n}')
  31 pa('PlayStation Portable (PSP)','Playstation Portable','PSP')
  32 pa('PlayStation Vita','PS Vita','PSV','PSVita')
  33 pa('Nintendo DS','DS','NDS'); pa('Nintendo 3DS','3DS'); pa('Nintendo DSi','DSi')
  34 pa('Nintendo GameCube','GameCube','GC','NGC'); pa('Nintendo Switch','Switch','NS')
  35 pa('Wii U','WiiU'); pa('Xbox One','XOne','Xbone'); pa('Xbox 360','X360','XBox360')
  36 pa('Xbox Series X','Xbox Series X/S','Xbox Series X and Series S','Xbox Series XS')
  37 pa('Sega Dreamcast','Dreamcast','DC'); pa('Sega Genesis / Mega Drive','Sega Genesis','Mega Drive','Sega Mega Drive','Genesis')
  38 pa('Sega Master System','Master System'); pa('Sega Game Gear','Game Gear')
  39 pa('Nintendo Entertainment System (NES)','Nintendo Entertainment System','NES','Famicom','Family Computer','Famicom/Nintendo Entertainment System')
  40 pa('Super Nintendo (SNES)','Super Nintendo','Super Nintendo Entertainment System','SNintendo Entertainment System','Super Famicom','SNES')
  41 pa('Arcade Cabinet','Arcade','Arcade game','Arcade video game','Arcade Game')
  42 pa('iOS (iPhone)','IOS','IOS (Apple)','IPhone','IPhone OS','iOS')
  43 pa('iPadOS (iPad)','IPadOS','IPad','IPad 2'); pa('Android','Android (operating system)')
  44 pa('Google Stadia','Stadia'); pa('Game Boy Advance','GBA'); pa('Game Boy Color','GBC'); pa('Game Boy','GB')
  45 pa('DOS','MS-DOS'); pa('TurboGrafx-16','PC Engine'); pa('PC-98','PC-9801','NEC PC-9801','PC-9800 series')
  46 pa('PC-88','PC-8801','NEC PC-8801'); pa('Sharp X68000','X68000'); pa('Sharp X1','X1 (computer)')
  47 pa('3DO','3DO Interactive Multiplayer'); pa('Sega 32X','32X'); pa('Amiga','AmigaOS')
  48 pa('Neo Geo','Neo Geo (system)'); pa('N-Gage','N-Gage (device)')
  49 pa('Java ME','Java Platform, Micro Edition','J2ME'); pa('Web Browser','Browser game','Web browser')
  50 pa('Apple II','Apple II series'); pa('Famicom Disk System','Family Computer Disk System')
  51 pa('Windows PC','Microsoft Windows 95','Microsoft Windows 98','Microsoft Windows 2000','Windows 2000','Windows 3.1x','IBM Personal Computer')
  52 pa('macOS','Apple Macintosh'); pa('Android','Android (OS)')
  53 pa('Sega Genesis / Mega Drive','Mega Drive/Genesis','Sega Mega Drive/Genesis')
  54 pa('Wii','WiiWare','Wii Virtual Console'); pa('Xbox 360','Xbox Live Arcade')
  55 pa('Nintendo DSi','DSiWare'); pa('New Nintendo 3DS','New 3DS')
  56 pa('Sega CD','Sega Mega-CD','Mega CD'); pa('TurboGrafx-CD','PC Engine CD','PC Engine CD-ROM²')
  57 pa('Mobile phone','Mobile phones','Mobile Phones','Mobile Phone')
  58 pa('Amiga','Commodore Amiga'); pa('FM Towns','FM-Towns'); pa('PC-88','PC-8800 series')
  59 pa('Philips CD-i','CD-i'); pa('Commodore VIC-20','VIC-20')
  60 pa('Windows Phone','Windows Phone 7','Windows Phone 8')
  61 pa('Game & Watch','Game and Watch'); pa('iOS (iPhone)','IPod Touch')
  62 GEN = {}; PARENTS = {}
  63 for r in csv.DictReader((ROOT/'task/input/schemamatching/Video_Game_Genres_Taxonomy.csv').open()):
  64  for c in ['Genre Name','Subgenre Name','Sub-Subgenre Name']:
  65   GEN[key(r[c])] = r[c]; PARENTS[r[c]]=r['Genre Name']
  66 def ga(canonical,*aliases):
  67  for a in (canonical,)+aliases: GEN[key(a)]=canonical
  68 # A non-exhaustive taxonomy: retain supported descriptors rather than force categories.
  69 ga('Role-Playing Game (RPG)','Role-Playing','Role-playing video game','Role-playing game','Roleplaying game','RPG')
  70 ga('Action-Adventure','Action Adventure','Action-adventure game')
  71 ga('Platformer','Platform','Platform game','Platform video game')
  72 ga('Racing','Racing video game','Racing game')
  73 ga('Action','Action game','Action video game'); ga('Adventure','Adventure game','Adventure video game')
  74 ga('Sports','Sports game','Sports video game'); ga('Puzzle','Puzzle game','Puzzle video game','Computer puzzle game')
  75 ga('Strategy','Strategy game','Strategy video game'); ga('Simulation','Simulation game','Simulation video game')
  76 ga('Fighting','Fighting game','Fighting video game','Versus fighting game')
  77 ga('Shooter','Shooter game'); ga('First-Person Shooter (FPS)','First-person shooter')
  78 ga('Third-Person Shooter (TPS)','Third-person shooter')
  79 ga("Shoot 'em Up (Shmup)","Shoot 'em up","Shoot'em up","Shoot-'Em-Up",'Scrolling shooter')
  80 ga("Beat 'em Up / Hack and Slash","Beat 'em up","Beat-'Em-Up",'Hack and slash')
  81 ga('Action RPG','Action role-playing game','Action role-playing video game','Action role-playing')
  82 ga('Tactical RPG','Tactical role-playing game','Tactical role-playing','Strategy role-playing game')
  83 ga('Real-Time Strategy (RTS)','Real-time strategy'); ga('Turn-Based Strategy (TBS)','Turn-based strategy')
  84 ga('Real-Time Tactics (RTT)','Real-time tactics'); ga('Turn-Based Tactics','Turn-based tactics')
  85 ga('MMORPG','Massively multiplayer online role-playing game')
  86 ga('Rhythm / Music','Music video game','Music','Rhythm','Rhythm game')
  87 ga('Party / Social','Party game','Party video game'); ga('Educational','Educational game','Educational video game')
  88 ga('Card & Board','Card game','Board game'); ga('Miscellaneous','Misc')
  89 ga('Life Simulation','Life simulation game'); ga('Social Simulation','Social simulation game')
  90 ga('Business Simulation','Business simulation game'); ga('Construction & Management','Construction and management simulation','Construction and management simulation game')
  91 ga('City Builder','City-building game'); ga('Graphic Adventure','Graphic adventure game')
  92 ga('Point-and-Click','Point-and-click adventure','Point-and-click adventure game')
  93 ga('Visual Novel','Visual novel'); ga('Puzzle Platformer','Puzzle-platform game','Puzzle-platform')
  94 ga('Stealth','Stealth game'); ga('Survival','Survival game'); ga('Horror','Horror game')
  95 ga('Racing Simulation','Sim racing'); ga('Kart Racing','Kart racing game'); ga('Dating Simulation','Dating sim')
  96 def norm_gen(x):
  97  parts = [clean(p) for p in re.split(r'[,|;]',x) if clean(p)]
  98  return list(dict.fromkeys(GEN.get(key(p),p) for p in parts))
  99 def normalize():
 100  mappings=[]; coverage=[]; profiles={}
 101  for source, mp in MAP.items():
 102   raw=list(csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()))
 103   rows=[]
 104   for r in raw:
 105    n={a:'' for a in ATTRS}
 106    for c,a in mp.items(): n[a]=clean(r[c])
 107    if n['publisher'].casefold() in {'unknown','n/a','null','none'}: n['publisher']=''
 108    n['platform']=PLAT.get(key(n['platform']),n['platform'])
 109    n['name']=re.sub(r'\s*\([^)]*\bvideo game\)\s*',' ',n['name'],flags=re.I).strip()
 110    n['name']=re.sub(r'\s*\(\d{4}\)\s*$','',n['name']).strip()
 111    suffix=re.search(r'\s*\(([^()]+)\)\s*$',n['name'])
 112    if suffix and PLAT.get(key(suffix[1]))==n['platform']: n['name']=n['name'][:suffix.start()].strip()
 113    n['developer']=re.sub(r'\s*\((?:company|video game company|game developer)\)$','',n['developer'])
 114    # Some extracted studio cells are actually operating systems or consoles.
 115    if key(n['developer']) in PLAT or n['developer'] in {'BlackBerry','Ouya','OnLive','Symbian','Windows Mobile','Windows Phone'}: n['developer']=''
 116    n['genres']=json.dumps(norm_gen(n['genres']),ensure_ascii=False) if n['genres'] else ''
 117    n['ESRB']={'K-A':'E'}.get(n['ESRB'],n['ESRB'])
 118    if n['ESRB'] not in ['E','E10+','T','M','AO','RP','RP-LM17']: n['ESRB']=''
 119    for a,maxv in [('criticScore',100),('userScore',10)]:
 120     if n[a]:
 121      try:
 122       v=float(n[a]); n[a]=format(v,'.15g') if 0<=v<=maxv else ''
 123      except ValueError: n[a]=''
 124    if n['releaseYear']:
 125     m=re.match(r'(\d{4})',n['releaseYear']); n['releaseYear']=m[1]+'-01-01' if m and 1960<=int(m[1])<=2024 else ''
 126    rows.append({'record_id':n['id'],**n})
 127   write_csv(OUT/f'normalization/{source}.csv',['record_id']+ATTRS,rows)
 128   label_path=ROOT/f'work/label_input/{source}.csv'
 129   if not label_path.exists(): write_csv(label_path,['record_id']+ATTRS,rows)
 130   for c,a in mp.items(): mappings.append(dict(source_dataset=source,source_column=c,target_dataset='games',target_column=a,score='1'))
 131   profiles[source]={'rows':len(raw),'columns':{c:{'non_null':sum(bool(r[c]) for r in raw),'unique':len(set(r[c] for r in raw))} for c in raw[0]}}
 132   for a,vocab in [('platform',set(PLAT.values())),('genres',set(GEN.values())),('ESRB',{'E','E10+','T','M','AO','RP','RP-LM17'})]:
 133    vals=[v for r in rows for v in (json.loads(r[a]) if a=='genres' and r[a] else [r[a]]) if v]
 134    can=sum(v in vocab for v in vals)
 135    coverage.append(dict(source=source,attribute=a,non_null=len(vals),canonical=can,unmapped=len(vals)-can,canonical_rate=round(can/len(vals),6) if vals else 0))
 136  write_csv(OUT/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mappings)
 137  write_csv(ROOT/'work/taxonomy_coverage.csv',list(coverage[0]),coverage)
 138  (ROOT/'work/source_profile.json').write_text(json.dumps(profiles,indent=2))
 139  (ROOT/'work/taxonomy_plan.json').write_text(json.dumps({'paths':{'platform':'task/input/schemamatching/Gaming_Platforms_Taxonomy.csv:Platform Name','genres':'task/input/schemamatching/Video_Game_Genres_Taxonomy.csv:Genre Name and specific subgenres','ESRB':'task/input/schemamatching/ESRB_Rating_Taxonomy.csv:Rating Code'},'platform_aliases':PLAT,'genre_aliases':GEN,'ESRB_aliases':{'K-A':'E'},'list_serialization':'JSON arrays; stable deduplication','unmapped_policy':'Preserve non-exhaustive platforms and genres; blank invalid ESRB; do not infer absent attributes.'},indent=2))
 140  print('Normalized:', {s:p['rows'] for s,p in profiles.items()})
 141 if __name__=='__main__': normalize()
<<<END FILE work/normalize.py>>>
<<<FILE work/pipeline.py (266 lines)>>>
   1 import sys
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 from normalize import ROOT, OUT, ATTRS, MAP, key, write_csv, normalize, PARENTS
   5 import csv, json, re, itertools, math, hashlib, collections
   6 import numpy as np
   7 from rapidfuzz import fuzz
   8 from sklearn.feature_extraction.text import TfidfVectorizer
   9 import joblib
  10 
  11 def title_text(t):
  12  t=t.casefold().replace('&',' and ')
  13  t=re.sub(r'\((?:[^)]*video game[^)]*|[^)]*computer game[^)]*)\)',' ',t)
  14  t=re.sub(r'[^\w\s]',' ',t)
  15  roman={'ii':'2','iii':'3','iv':'4','v':'5','vi':'6','vii':'7','viii':'8','ix':'9','x':'10','xi':'11','xii':'12','xiii':'13','xiv':'14','xv':'15','xvi':'16'}
  16  t=re.sub(r'^(?:disney(?: s)?(?: pixar)?|dreamworks|tom clancy s)\s+','',t)
  17  ts=[roman.get(w,w) for w in t.split() if w not in ['the','a','an']]
  18  return ' '.join(ts)
  19 def load():
  20  records=[]
  21  for source in MAP:
  22   raw=list(csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()))
  23   emb=np.load(ROOT/f'work/emb/{source}.npy')
  24   emb=emb/np.maximum(np.linalg.norm(emb,axis=1,keepdims=True),1e-12)
  25   for row_index,(n,r) in enumerate(zip(csv.DictReader((OUT/f'normalization/{source}.csv').open()),raw)):
  26    n['_embedding']=emb[row_index]
  27    n['_source']=source
  28    n['_rawtitle']=r[next(c for c,a in MAP[source].items() if a=='name')]
  29    n['_identity']=key(n['_rawtitle'])
  30    n['_title']=title_text(n['name']); n['_compact']=key(n['_title'])
  31    n['_dev']=key(n['developer']); n['_tokens']=set(n['_title'].split())
  32    n['_nums']=set(re.findall(r'\d+',n['_title']))
  33    n['_number_ids']={int(v)%100 if int(v)>=1900 else int(v) for v in n['_nums']}
  34    n['_alpha']=key(re.sub(r'\d+','',n['_title']))
  35    n['_episode']=bool(n['_tokens']&{'episode','chapter'})
  36    n['_collection']=bool(n['_tokens']&{'collection','trilogy','anthology','compilation'})
  37    n['_genres']=set(json.loads(n['genres'])) if n['genres'] else set()
  38    n['_year']=int(n['releaseYear'][:4]) if n['releaseYear'] else 0
  39    n['_wiki_year']=int(m[1]) if (m:=re.search(r'\((\d{4})(?: video game)?\)',n['_rawtitle'])) else 0
  40    n['_aggregate']=bool(re.search(r'^List of |\((?:video game |game )?series\)|video game collections$',n['_rawtitle'],re.I))
  41    records.append(n)
  42  return records
  43 
  44 def block(records):
  45  cache=ROOT/'work/candidate_indices.npy'
  46  # Rebuild all blocks deterministically; cache is only for diagnosis, never a hidden input.
  47  groups=collections.defaultdict(list)
  48  for i,r in enumerate(records): groups[(r['_source'],r['platform'],r['_title'])].append(i)
  49  pairs=set(); methods=collections.Counter()
  50  def add(gs,hs,method):
  51   before=len(pairs)
  52   for a in gs:
  53    for b in hs:
  54     if records[a]['_source']!=records[b]['_source']: pairs.add((min(a,b),max(a,b)))
  55   methods[method]+=len(pairs)-before
  56  exact=collections.defaultdict(list)
  57  for i,r in enumerate(records):
  58   if r['_compact']: exact[r['_compact']].append(i)
  59  for vals in exact.values():
  60   by=collections.defaultdict(list)
  61   for i in vals: by[records[i]['_source']].append(i)
  62   for s,t in itertools.combinations(sorted(by),2): add(by[s],by[t],'exact_title_any_platform')
  63  titles=sorted({r['_title'] for r in records if r['_title']}); ti={t:i for i,t in enumerate(titles)}
  64  vectorizer=TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=1,sublinear_tf=True,dtype=np.float32)
  65  matrix=vectorizer.fit_transform(titles)
  66  bysp=collections.defaultdict(list)
  67  for g in groups:
  68   if g[1] and g[2]: bysp[g[:2]].append(g)
  69  platforms=sorted({r['platform'] for r in records if r['platform']})
  70  for s,t in itertools.combinations(MAP,2):
  71   print('Blocking',s,t,flush=True)
  72   for p in platforms:
  73    lg=bysp.get((s,p),[]); rg=bysp.get((t,p),[])
  74    if not lg or not rg: continue
  75    lm=matrix[[ti[g[2]] for g in lg]]; rm=matrix[[ti[g[2]] for g in rg]]
  76    # Symmetric top-12 character neighbors within each exact canonical platform.
  77    for left,right,mat in [(lg,rg,lm@rm.T),(rg,lg,rm@lm.T)]:
  78     mat=mat.tocsr()
  79     for j,g in enumerate(left):
  80      start,end=mat.indptr[j:j+2]; data=mat.data[start:end]; ids=mat.indices[start:end]
  81      sel=np.argsort(-data,kind='stable')[:12]
  82      for k in sel:
  83       if data[k]>=.12: add(groups[g],groups[right[int(ids[k])]],'platform_char_neighbors')
  84  # Independent semantic route, using cached row-aligned embeddings only.
  85  import faiss
  86  faiss.omp_set_num_threads(4)
  87  for s,t in itertools.combinations(MAP,2):
  88   for p in platforms:
  89    left=[i for g in bysp.get((s,p),[]) for i in groups[g]]
  90    right=[i for g in bysp.get((t,p),[]) for i in groups[g]]
  91    if not left or not right:continue
  92    lm=np.stack([records[i]['_embedding'] for i in left]); rm=np.stack([records[i]['_embedding'] for i in right])
  93    for li,ri,lmat,rmat in [(left,right,lm,rm),(right,left,rm,lm)]:
  94     index=faiss.IndexFlatIP(256);index.add(rmat)
  95     distances,neighbors=index.search(lmat,min(8,len(ri)))
  96     for q,i in enumerate(li):
  97      for d,j in zip(distances[q],neighbors[q]):
  98       if d>=.45:add([i],[ri[int(j)]],'platform_embedding_neighbors')
  99  # Extra lexical route ignoring platform for records with no platform.
 100  missing=[i for i,r in enumerate(records) if not r['platform'] and r['_title']]
 101  for i in missing:
 102   sim=(matrix[ti[records[i]['_title']]]@matrix.T).tocsr()
 103   chosen=np.argsort(-sim.data)[:8]
 104   for j in chosen:
 105    if sim.data[j]>=.45:
 106     title=titles[int(sim.indices[j])]
 107     for g, vals in groups.items():
 108      if g[0]!=records[i]['_source'] and g[2]==title: add([i],vals,'missing_platform_title')
 109  pairs=np.array(sorted(pairs),dtype=np.int32)
 110  np.save(cache,pairs)
 111  print('Candidates',len(pairs),methods,flush=True)
 112  write_csv(OUT/'blocking/candidates.csv',['id1','id2'],({'id1':records[a]['record_id'],'id2':records[b]['record_id']} for a,b in pairs))
 113  counts=collections.Counter(i for pair in pairs for i in pair)
 114  universe=sum(sum(r['_source']==s for r in records)*sum(r['_source']==t for r in records) for s,t in itertools.combinations(MAP,2))
 115  stats={'count':len(pairs),'full_cross_source_universe':universe,'reduction_ratio':1-len(pairs)/universe,'method_unique_additions':dict(methods),'per_source':{s:{'zero_candidates':sum(i not in counts for i,r in enumerate(records) if r['_source']==s),'candidate_count_quantiles':np.quantile([counts[i] for i,r in enumerate(records) if r['_source']==s],[0,.5,.9,.99,1]).tolist()} for s in MAP},'by_source_pair':dict(collections.Counter(records[a]['_source']+'--'+records[b]['_source'] for a,b in pairs))}
 116  (ROOT/'work/blocking_diagnostics.json').write_text(json.dumps(stats,indent=2))
 117  return pairs
 118 
 119 FEATURES=['title_exact','compact_exact','ratio','wratio','token_sort','token_set','jaccard','containment','length_ratio','number_equal','number_conflict','year_equal','year_close','year_diff','year_missing','developer_equal','developer_ratio','developer_token','developer_missing','platform_equal','platform_conflict','platform_missing','genre_jaccard','critic_diff','user_diff','esrb_equal','wiki_year_diff','dbpedia_pair','sales_metacritic','embedding_cosine','alpha_stem_exact','numeric_identity_equal','episode_mismatch','collection_mismatch','tail_ratio']
 120 def features(a,b):
 121  ta,tb=a['_title'],b['_title']; sa,sb=a['_tokens'],b['_tokens']; inter=len(sa&sb)
 122  ya,yb=a['_year'],b['_year']; yd=abs(ya-yb) if ya and yb else 0
 123  da,db=a['_dev'],b['_dev']; pa,pb=a['platform'],b['platform']
 124  ga,gb=a['_genres'],b['_genres']
 125  def diff(c,scale):
 126   return abs(float(a[c])-float(b[c]))/scale if a[c] and b[c] else -1
 127  wy=max(abs(a['_wiki_year']-yb) if a['_wiki_year'] and yb else 0,abs(b['_wiki_year']-ya) if b['_wiki_year'] and ya else 0)
 128  return [ta==tb,a['_compact']==b['_compact'],fuzz.ratio(ta,tb)/100,fuzz.WRatio(ta,tb)/100,fuzz.token_sort_ratio(ta,tb)/100,fuzz.token_set_ratio(ta,tb)/100,inter/max(1,len(sa|sb)),inter/max(1,min(len(sa),len(sb))),min(len(ta),len(tb))/max(1,len(ta),len(tb)),a['_nums']==b['_nums'],bool(a['_nums']!=b['_nums'] and (a['_nums'] or b['_nums'])),bool(ya and yb and yd==0),bool(ya and yb and yd<=1),min(yd,30)/30,not(ya and yb),bool(da and db and da==db),fuzz.ratio(da,db)/100 if da and db else 0,fuzz.token_set_ratio(a['developer'],b['developer'])/100 if da and db else 0,not(da and db),bool(pa and pb and pa==pb),bool(pa and pb and pa!=pb),not(pa and pb),len(ga&gb)/max(1,len(ga|gb)),diff('criticScore',100),diff('userScore',10),bool(a['ESRB'] and a['ESRB']==b['ESRB']),min(wy,30)/30,'dbpedia' in (a['_source'],b['_source']),set([a['_source'],b['_source']])=={'sales','metacritic'},float(np.dot(a['_embedding'],b['_embedding'])),a['_alpha']==b['_alpha'],a['_number_ids']==b['_number_ids'],a['_episode']!=b['_episode'],a['_collection']!=b['_collection'],fuzz.ratio(' '.join(ta.split()[-2:]),' '.join(tb.split()[-2:]))/100]
 129 
 130 def score(records,pairs):
 131  xs=[]
 132  for j,(a,b) in enumerate(pairs):
 133   xs.append(features(records[a],records[b]))
 134   if j and j%300000==0: print('Features',j,flush=True)
 135  x=np.asarray(xs,dtype=np.float32); del xs
 136  np.save(ROOT/'work/candidate_features.npy',x)
 137  modelpath=ROOT/'work/matcher.joblib'
 138  if modelpath.exists():
 139   saved=joblib.load(modelpath); scores=saved['model'].predict_proba(x)[:,1]; threshold=saved['threshold']
 140  else:
 141   scores=np.clip(.06+.65*x[:,0]+.1*x[:,15]+.1*x[:,11]+.08*x[:,2],0,.999)
 142   scores=np.where((x[:,2]>.87)&(x[:,16]>.7)&(x[:,12]>0),np.maximum(scores,.91),scores)
 143   threshold=.85
 144  scores=constrain(records,pairs,x,scores)
 145  decisions=scores>=threshold
 146  np.savez(ROOT/'work/final_pair_scores.npz',scores=scores,decisions=decisions)
 147  write_csv(OUT/'matching/scored_pairs.csv',['id1','id2','score','decision'],({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'score':f'{scores[j]:.8f}','decision':int(decisions[j])} for j,(a,b) in enumerate(pairs)))
 148  print('Matches before clustering',int(decisions.sum()),'threshold',threshold,flush=True)
 149  return scores,decisions
 150 
 151 def constrain(records,pairs,x,scores):
 152  # Different actual platforms are different entities, regardless of a learned score.
 153  scores=np.where((x[:,20]>0)|(x[:,21]>0),np.minimum(scores,.001),scores)
 154  # Compact-exact names with platform agreement are strong identity evidence;
 155  # source dates/studios can be Cartesian DBpedia noise, not distinct games.
 156  exact=(x[:,1]>0)&(x[:,19]>0)
 157  # Do not allow this bypass when the same source contains homonymous games.
 158  amb=collections.defaultdict(set)
 159  for r in records: amb[(r['_source'],r['platform'],r['_compact'])].add(r['_identity'])
 160  for j,(a,b) in enumerate(pairs):
 161   if exact[j] and any(len(amb[(records[k]['_source'],records[k]['platform'],records[k]['_compact'])])>1 for k in [a,b]):
 162    exact[j]=False
 163  scores=np.where(exact,1.0,np.minimum(scores,.999))
 164  # Reviewed optional franchise numbering is an exception to the otherwise
 165  # discriminative same-stem sequel rule, not an automatic positive label.
 166  reviewed=set(); byid={r['record_id']:r for r in records}
 167  for row in csv.DictReader((ROOT/'work/matching_aliases.csv').open()):
 168   if row['label']=='1':
 169    a,b=byid[row['id1']],byid[row['id2']]
 170    reviewed.add((a['platform'],tuple(sorted([a['_compact'],b['_compact']]))))
 171  for j,(a,b) in enumerate(pairs):
 172   ra,rb=records[a],records[b]
 173   bad_number=bool(x[j,30] and not x[j,31])
 174   variant_mismatch=bool(x[j,32] or x[j,33])
 175   exception=(ra['platform'],tuple(sorted([ra['_compact'],rb['_compact']]))) in reviewed
 176   if ra['_aggregate'] or rb['_aggregate'] or ((bad_number or variant_mismatch) and not exception):
 177    scores[j]=min(scores[j],.001)
 178  return scores
 179 
 180 def cluster_and_fuse(records,pairs,scores,decisions):
 181  parent=list(range(len(records))); members={i:[i] for i in parent}
 182  def find(i):
 183   while parent[i]!=i: parent[i]=parent[parent[i]]; i=parent[i]
 184   return i
 185  def merge(a,b):
 186   a,b=find(a),find(b)
 187   if a==b:return True
 188   if len(members[a])<len(members[b]):a,b=b,a
 189   parent[b]=a; members[a].extend(members.pop(b)); return True
 190  # DBpedia has repeated projections of the same title-platform entity.
 191  same=collections.defaultdict(list)
 192  for i,r in enumerate(records):
 193   if r['platform'] and not r['_aggregate']: same[(r['_source'],r['platform'],r['_identity'])].append(i)
 194  for vals in same.values():
 195   for i in vals[1:]:merge(vals[0],i)
 196  accepted=[]; blocked=collections.Counter()
 197  for j in sorted(np.flatnonzero(decisions),key=lambda j:(-scores[j],int(pairs[j,0]),int(pairs[j,1]))):
 198   a,b=map(int,pairs[j]); ra,rb=find(a),find(b)
 199   if ra!=rb:
 200    # Permit duplicate source projections, but never join two distinct titles
 201    # from one source by a weak transitive bridge.
 202    by=collections.defaultdict(set)
 203    for i in members[ra]+members[rb]: by[records[i]['_source']].add(records[i]['_identity'])
 204    if any(len(v)>1 for v in by.values()):blocked['same_source_distinct_title']+=1; continue
 205    platforms={records[i]['platform'] for i in members[ra]+members[rb] if records[i]['platform']}
 206    if len(platforms)>1: blocked['platform_conflict']+=1; continue
 207    merge(ra,rb)
 208   accepted.append({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'score':f'{scores[j]:.8f}'})
 209  write_csv(OUT/'correspondences.csv',['id1','id2','score'],accepted)
 210  # Voting is source-balanced so repeated DBpedia projections do not overwhelm
 211  # agreement between independent tables. Tie order is explicit, not inferred accuracy.
 212  priority={'metacritic':0,'sales':1,'dbpedia':2}
 213  def resolve(rs,attr):
 214   vals=collections.defaultdict(list)
 215   for r in rs:
 216    if r[attr]:vals[r[attr]].append(r)
 217   if not vals:return '',[]
 218   value=min(vals,key=lambda v:(-len({r['_source'] for r in vals[v]}),min(priority[r['_source']] for r in vals[v]),-len(vals[v]),v))
 219   return value,[r['record_id'] for r in vals[value]]
 220  membership=[]; fused=[]; prov=[]; conflicts=collections.Counter()
 221  for inds in sorted(members.values(),key=lambda v:min(v)):
 222   rs=[records[i] for i in inds]; cid='game_'+hashlib.sha1('|'.join(sorted(r['record_id'] for r in rs)).encode()).hexdigest()[:16]
 223   row={'_id':cid}
 224   for attr in ATTRS:
 225    if attr=='id': val=cid; ids=[r['record_id'] for r in rs]
 226    elif attr=='genres':
 227     vals=sorted(set().union(*(r['_genres'] for r in rs)))
 228     # Broad parent categories add supported taxonomy context without losing subgenres.
 229     vals=sorted(set(vals)|{PARENTS[v] for v in vals if v in PARENTS})
 230     for generic in ['General','Miscellaneous','Vehicle','Modern','Historic','First-Person','Third-Person','2D','3D','Tactics','Arcade']:
 231      if len(vals)>10 and generic in vals: vals.remove(generic)
 232     vals=vals[:10]
 233     val=json.dumps(vals,ensure_ascii=False) if vals else ''; ids=[r['record_id'] for r in rs if r['genres']]
 234    else: val,ids=resolve(rs,attr)
 235    row[attr]=val
 236    if val:prov.append({'_id':cid,'attribute':attr,'record_ids':'|'.join(ids)})
 237    if len({r[attr] for r in rs if r[attr]})>1:conflicts[attr]+=1
 238   fused.append(row)
 239   membership.extend({'record_id':r['record_id'],'source':r['_source'],'cluster_id':cid} for r in rs)
 240  write_csv(OUT/'membership.csv',['record_id','source','cluster_id'],membership)
 241  write_csv(OUT/'fused.csv',['_id']+ATTRS,fused)
 242  write_csv(OUT/'fusion/provenance.csv',['_id','attribute','record_ids'],prov)
 243  diag={'records':len(records),'entities':len(fused),'accepted_edges':len(accepted),'blocked_merges':dict(blocked),'cluster_sizes':dict(collections.Counter(map(len,members.values()))),'attribute_conflicts':dict(conflicts),'missing_fused':{a:sum(not r[a] for r in fused) for a in ATTRS},'multisource_entities':sum(len({records[i]['_source'] for i in v})>1 for v in members.values()),'platform_conflicting_clusters':sum(len({records[i]['platform'] for i in v if records[i]['platform']})>1 for v in members.values())}
 244  (ROOT/'work/final_diagnostics.json').write_text(json.dumps(diag,indent=2))
 245  print(json.dumps(diag,indent=2),flush=True)
 246 
 247 def report():
 248  block=json.loads((ROOT/'work/blocking_diagnostics.json').read_text()); diag=json.loads((ROOT/'work/final_diagnostics.json').read_text())
 249  validation=json.loads((ROOT/'work/model_validation.json').read_text()) if (ROOT/'work/model_validation.json').exists() else {'status':'Initial deterministic matcher; teacher labels pending.'}
 250  text='''# Video game integration\n\n## Entity definition and schema alignment\nAn entity is one game on one canonical platform. All native record ids are preserved. Source metadata and value profiles establish explicit semantic mappings (in `sm_mapping.csv`); sales `units_sold_mm` is intentionally unmapped because the target has no sales attribute. Source ids map to target `id`, while fused ids are stable hashes of member ids. Profiles are in `work/source_profile.json`.\n\n## Normalization\nDates are ISO year-start dates because these inputs provide year precision. Critic scores become integers and user scores remain on 0–10. No unit scaling is needed. Platform aliases are applied symmetrically using the supplied taxonomy (PC/Windows to Windows PC, console abbreviations, Mac and Linux aliases). ESRB K-A maps to E and invalid closed-vocabulary values become missing. Genre aliases use canonical taxonomy labels at appropriate levels; unsupported descriptors are retained because the vocabulary is non-exhaustive. Lists are JSON arrays with stable deduplication. Wikipedia video-game disambiguation suffixes are removed from display titles but original titles and disambiguating years remain matching evidence. Developer company disambiguators are removed, not corporate names. Extracted studio cells that exactly name a known console/OS are treated as missing rather than as developers. Missing fields remain missing. `work/taxonomy_plan.json` records aliases and policy; `work/taxonomy_coverage.csv` measures canonical coverage.\n\n## Blocking\nThe union contains all cross-source compact-exact titles regardless of platform, symmetric top-12 character TF-IDF title neighbors within platform (2–5 character word-boundary ngrams, minimum cosine .12), symmetric top-8 cached embedding neighbors per platform (minimum cosine .45), and a title fallback for absent platforms. The 256-dimensional embeddings were generated once from a saved normalized source snapshot and are reused without network calls. The full candidate set, not a sample, is exported. Different-platform exact-title candidates remain visible negatives. Diagnostics below are label-free and do not estimate true pair completeness.\n\n## Matching\nInterpretable features include normalized title, edit/token similarities, title numbers, alphabetic stems, title-tail similarity, episode/collection markers, year, studio, platform, genres, ESRB and score differences. Comparison titles additionally remove leading Disney, DreamWorks, and Tom Clancy branding without changing the normalized display values. Missing values are unknown, not agreement. LLM-teacher labels are requested for all three source pairs using record-rich inputs and 256-dimensional embeddings; these judgments are not independent ground truth. Available teacher judgments are supplemented by manually reviewed title aliases/sequels and explicit weak-label rules: unambiguous exact-title/platform/date agreement, very different titles, incompatible platforms, and same-title-stem conflicting sequel numbers. Teacher and manually reviewed labels are split together into 25% held-out query-title groups across platforms; rule-derived labels are train-only and exclude titles from both held-out endpoints. This replaces a provisional teacher-only split whose 31 easy seed pairs concealed fuzzy-title errors. Extra Trees, random forest and XGBoost models are compared on that held-out split, with threshold selected by F1 and precision tie-break. The validation JSON identifies partial versus completed teacher artifacts and sample sizes; small seed-only validation is especially optimistic. A saved train-only fitted model is loaded without retraining by rebuild. Platform conflicts and missing platforms are conservative nonmatches. Compact-exact title/platform evidence has a deterministic positive rule unless homonymous source titles exist; these anchors score 1.0 and precede fuzzy edges capped at .999. Same alphabetic title stems with different numeric identities, collection/member mismatches, and individual episode/chapter versus complete-game mismatches are conservative negatives. Year-number aliases such as 2007/07 agree. Manually reviewed optional-number/port exceptions are frozen in work/matching_aliases.csv using train-only examples outside held-out title groups; an exception removes only that veto and never forces a match. Additional manual reviews of weak accepted links supplied clear sequel/expansion/compilation and unrelated-title negatives, and port/branding/regional positives. Their later inclusion in the grouped split makes this an internal development validation set, not a pristine external test. All scores and pre-clustering decisions are exported. Validation details below describe only our own judged sample.\n\n## Refinement and clustering\nRepeated same-source DBpedia title/platform projections are consolidated directly, preserving raw disambiguating years; this is important because DBpedia has many Cartesian combinations of developers, dates and genres. Sales duplicates are treated similarly. Accepted cross-source edges are processed by descending confidence. Distinct titles within one source and conflicting platforms block transitive merges. Multiple DBpedia rows for one title are permitted, not arbitrarily discarded by one-to-one matching. Explicit list/series/collection-page records lack individual-game identity and remain singletons rather than being merged across unrelated releases. All records, including unmatched records, receive membership. Correspondences are accepted scored edges, not transitive closure pairs.\n\n## Fusion\nFusion reads the exact normalized cluster members. Scalar values use a source-balanced vote; duplicate projections cannot outvote independent sources. Ties resolve deterministically in Metacritic, sales, DBpedia order, then frequency and lexical value. This is a tie convention, not a claim of measured source accuracy. Genres use set union and supported taxonomy parents. To honor the schema limit of 10 genres, rare overflow lists first drop generic viewpoint/setting descriptors, then use a stable lexical limit. Absent values are not invented, nor are records enriched from other platforms. Provenance identifies supporting members; derived genre parents are supported by their child taxonomy categories. No fusion correctness labels exist.\n\n## Limitations and reproducibility\nDBpedia includes aggregate series/list pages, erroneous studios and release-year projections. These cannot always be resolved to individual releases; conservative unmatched groups are retained. Exact-title homonyms and regional naming variants remain difficult. Platforms absent from the non-exhaustive taxonomy remain source-supported strings. The three teacher request commands reached their time limits without final label files, so only the preserved partial seed labels are used; no request was resubmitted. Teacher validation is tiny, candidate-biased and can overstate recall. Manual review and weak-label rules provide development coverage, not independent validation. Some manual examples were selected after inspecting earlier models, so reported held-out metrics remain development estimates. Conservative episode and collection distinctions can miss ambiguous catalog conventions. Genre union can preserve noisy source descriptors. All scripts and frozen model artifacts are local; `work/rebuild.sh` regenerates every submission data file without network or training.\n\n'''
 251  text+='## Blocking diagnostics\n```json\n'+json.dumps(block,indent=2)+'\n```\n\n## Matching validation\n```json\n'+json.dumps(validation,indent=2)+'\n```\n\n## Final diagnostics\n```json\n'+json.dumps(diag,indent=2)+'\n```\n'
 252  audit=json.loads((ROOT/'work/audit.json').read_text())
 253  text+='\n## Exhaustive internal audit\nThese are format, source-coverage, graph-coherence and provenance checks, not benchmark accuracy measurements. The offline rebuild also runs scripts/self_check.py.\n```json\n'+json.dumps(audit,indent=2)+'\n```\n'
 254  artifacts=['work/pipeline.py','work/normalize.py','work/audit.py','work/rebuild.sh','work/matcher.joblib','work/matching_aliases.csv']+[f'work/emb/{s}.npy' for s in MAP]
 255  text+='\n## Frozen artifact SHA-256\n```json\n'+json.dumps({p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in artifacts},indent=2)+'\n```\n'
 256  path=OUT/'report.md'; tmp=path.with_suffix('.md.tmp'); tmp.write_text(text); tmp.replace(path)
 257 
 258 def main():
 259  normalize(); records=load()
 260  if '--reuse-blocks' in sys.argv:
 261   pairs=np.load(ROOT/'work/candidate_indices.npy')
 262  else:pairs=block(records)
 263  scores,decisions=score(records,pairs); cluster_and_fuse(records,pairs,scores,decisions)
 264  from audit import main as audit_main
 265  audit_main();report()
 266 if __name__=='__main__':main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/prepare_matcher.py (10 lines)>>>
   1 import sys
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 from pipeline import *
   5 normalize()
   6 records=load()
   7 pairs=block(records)
   8 x=np.asarray([features(records[a],records[b]) for a,b in pairs],dtype=np.float32)
   9 np.save(ROOT/'work/candidate_features.npy',x)
  10 print('Prepared',len(pairs),'pairs and',len(FEATURES),'features',flush=True)
<<<END FILE work/prepare_matcher.py>>>
<<<FILE work/save_manual_labels.py (27 lines)>>>
   1 import json,csv
   2 from pathlib import Path
   3 root=Path(__file__).resolve().parents[1]
   4 review=json.loads((root/'work/review_pairs.json').read_text())
   5 aliases=json.loads((root/'work/review_aliases.json').read_text())
   6 positive_ids={1214501,796153,792059,187087,187952,650289,1184411,196779,568845,270954,440769}
   7 labels={}
   8 for row in review[:270]:
   9  labels[(row[1],row[2])]=int(row[0] in positive_ids)
  10 positive_aliases=[1,2,3,4,15,17,18,19,20,23,27,28,33,34,40,41,43,48,51,53,59,60,61,67,71,85,87,89,93,94,95,96,98,100,101,104,105,107,108,113,129,130,134,137,143,144,145,146]
  11 for i in positive_aliases:
  12  row=aliases[i];labels[(row[1],row[2])]=1
  13 accepted=json.loads((root/'work/accepted_review.json').read_text())
  14 negative_rows=[0,2,4,5,6,11,16,18,19,22,25,31,32,33,42,47,49,50,54,57,58,60,63,64,69,72,73,74,83,84,85,86,87,88,92,99,104,106,110,115,116,118,119,131,139,143,144]
  15 positive_rows=[1,3,7,9,10,12,13,14,15,20,21,23,24,26,27,28,29,30,34,35,36,37,40,41,43,44,45,46,48,51,52,55,56,59,61,62,65,66,68,70,71,75,76,77,78,79,81,82,89,90,91,93,94,95,96,97,98,100,101,102,105,108,109,111,112,113,114,117,121,122,123,125,126,127,128,129,130,132,133,134,135,136,137,138,140,141,142,145,146,148,149]
  16 for judgment,indices in [(0,negative_rows),(1,positive_rows)]:
  17  for i in indices:
  18   row=accepted[i];labels[(row[0],row[1])]=judgment
  19 boundary=json.loads((root/'work/boundary_review.json').read_text())
  20 for judgment,indices in [(0,[2,4,5,6,9,13,15,17,20,21,25,26,30,31,33,36,43,44,46,47,50,54,59,62,63,64]),(1,[0,1,3,7,8,10,11,12,14,16,18,19,22,23,27,28,29,32,34,35,37,38,39,40,41,42,45,48,51,52,53,55,56,57,58,60,61])]:
  21  for i in indices:
  22   row=boundary[i];labels[(row[0],row[1])]=judgment
  23 p=root/'work/manual_labels.csv'
  24 with p.open('w',newline='') as f:
  25  w=csv.writer(f);w.writerow(['id1','id2','label']);w.writerows((a,b,y) for (a,b),y in labels.items())
  26 (root/'work/manual_label_notes.md').write_text('These labels are our own manual judgments, not ground truth. We reviewed the first 270 unique high-title-similarity, compatible-platform, close-year/studio candidates shown in review_pairs.json; nearly all are distinct numeric sequels/annual releases. Positive exceptions have spelling differences, optional series numbering, or platform-specific port naming. We additionally selected clear spelling/branding/port aliases from review_aliases.json. Ambiguous expansion and same-platform special-edition pairs were not added from the alias review. A second review inspected the first 150 weakest accepted title pairs in accepted_review.json, adding clear ports/branding/regional aliases as positives and sequels, expansions, compilations, and individual episodes versus complete seasons as negatives; uncertain special editions and combined-version articles were left unlabeled. A further 65-pair boundary review in boundary_review.json added clear regional/port positives and unrelated-title, expansion, and sequel negatives; the two uncertain cases were left unlabeled. The final training script splits teacher and manual labels together into disjoint query-title groups; weak labels enter training only, and reviewed exceptions exclude held-out titles.\n')
  27 print('Saved',len(labels),'own manually reviewed labels, positives',sum(labels.values()))
<<<END FILE work/save_manual_labels.py>>>
<<<FILE work/train_matcher.py (107 lines)>>>
   1 import sys
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 from pipeline import *
   5 from sklearn.model_selection import GroupShuffleSplit
   6 from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
   7 from sklearn.metrics import precision_recall_fscore_support, average_precision_score, confusion_matrix
   8 from xgboost import XGBClassifier
   9 
  10 def main():
  11  records=load(); byid={r['record_id']:i for i,r in enumerate(records)}
  12  labels={}; origins={}; label_sources=[]
  13  for run in sorted((ROOT/'work/adl/runs').iterdir()):
  14   path=run/'labels_final.csv'; partial=False
  15   if not path.exists():path=run/'seed_labels_internal.csv';partial=True
  16   if not path.exists():continue
  17   left_rows=[];right_rows=[]
  18   if partial:
  19    request=json.loads((ROOT/f'work/adl/requests/{run.name.rsplit("-",1)[-1]}.json').read_text())
  20    left_rows=list(csv.DictReader((run/'prefiltered_left.csv').open()))
  21    right_rows=list(csv.DictReader((ROOT/request['right_csv']).open()))
  22   label_sources.append({'run':run.name,'artifact':path.name,'partial':partial})
  23   for r in csv.DictReader(path.open()):
  24    a,b=r['id1'],r['id2']
  25    if partial:
  26     a=left_rows[int(a.split(':')[-1])]['record_id'];b=right_rows[int(b.split(':')[-1])]['record_id']
  27    if a not in byid or b not in byid:continue
  28    pair=tuple(sorted([byid[a],byid[b]])); label=int(r['label'].strip().lower() in ['true','1','yes'])
  29    if pair in labels and labels[pair]!=label:
  30     print('Conflicting teacher label',a,b);continue
  31    labels[pair]=label; origins[pair]='teacher'
  32  teacher_count=len(labels)
  33  for row in csv.DictReader((ROOT/'work/manual_labels.csv').open()):
  34   pair=tuple(sorted([byid[row['id1']],byid[row['id2']]]))
  35   if pair in labels:continue
  36   labels[pair]=int(row['label']);origins[pair]='manual'
  37  pairs=np.array(sorted(labels),dtype=np.int32)
  38  y=np.array([labels[tuple(p)] for p in pairs]);x=np.array([features(records[a],records[b]) for a,b in pairs],dtype=np.float32)
  39  # Query-side game titles are grouped across all platforms before weak labeling.
  40  def query_group(a,b):
  41   return records[b if records[b]['_source']=='sales' else a if records[a]['_source']!='dbpedia' else b]['_compact']
  42  groups=[query_group(a,b) for a,b in pairs]
  43  train,val=next(GroupShuffleSplit(n_splits=1,test_size=.25,random_state=42).split(x,y,groups))
  44  judged_count=len(y);manual_count=judged_count-teacher_count
  45  val_groups={records[k]['_compact'] for i in val for k in pairs[i]}
  46  aliases=[(a,b) for i in train for a,b in [pairs[i]] if y[i] and origins[tuple(pairs[i])]=='manual' and records[a]['_compact'] not in val_groups and records[b]['_compact'] not in val_groups]
  47  write_csv(ROOT/'work/matching_aliases.csv',['id1','id2','label'],({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'label':1} for a,b in aliases))
  48  # Rule-derived labels are fallible coverage aids and are train-only.
  49  weights=np.ones(len(y),dtype=np.float32)*4
  50  cp=np.load(ROOT/'work/candidate_indices.npy');cx=np.load(ROOT/'work/candidate_features.npy')
  51  rng=np.random.default_rng(42);existing={tuple(p) for p in pairs}
  52  amb=collections.defaultdict(set)
  53  for r in records:amb[(r['_source'],r['platform'],r['_compact'])].add(r['_identity'])
  54  pos=np.flatnonzero((cx[:,1]>0)&(cx[:,19]>0)&(cx[:,12]>0))
  55  easy=np.flatnonzero((cx[:,19]>0)&(cx[:,2]<.45)&(cx[:,6]<.25))
  56  cross=np.flatnonzero(cx[:,20]>0)
  57  hard=[]
  58  for j in np.flatnonzero((cx[:,19]>0)&(cx[:,10]>0)):
  59   a,b=cp[j];ra,rb=records[a],records[b]
  60   if ra['_nums'] and rb['_nums'] and ra['_alpha']==rb['_alpha'] and ra['_number_ids']!=rb['_number_ids']:hard.append(j)
  61  auto_pairs=[];auto_y=[]
  62  for candidates,label,limit in [(pos,1,4000),(easy,0,7000),(cross,0,1000),(np.array(hard,dtype=int),0,2500)]:
  63   count=0
  64   for j in rng.permutation(candidates):
  65    a,b=map(int,cp[j]);ra,rb=records[a],records[b]
  66    if (a,b) in existing or ra['_aggregate'] or rb['_aggregate']:continue
  67    if ra['_compact'] in val_groups or rb['_compact'] in val_groups:continue
  68    if label and any(len(amb[(r['_source'],r['platform'],r['_compact'])])>1 for r in [ra,rb]):continue
  69    auto_pairs.append((a,b));auto_y.append(label);existing.add((a,b));count+=1
  70    if count>=limit:break
  71  auto_count=len(auto_pairs)
  72  if auto_pairs:
  73   start=len(y)
  74   x=np.concatenate([x,np.array([features(records[a],records[b]) for a,b in auto_pairs],dtype=np.float32)])
  75   y=np.concatenate([y,np.array(auto_y)]);pairs=np.concatenate([pairs,np.array(auto_pairs,dtype=np.int32)])
  76   train=np.concatenate([train,np.arange(start,len(y))]);weights=np.concatenate([weights,np.ones(auto_count,dtype=np.float32)])
  77  for name,indices in [('train',train),('val',val)]:
  78   write_csv(ROOT/f'work/labels_{name}.csv',['id1','id2','label'],({'id1':records[pairs[i,0]]['record_id'],'id2':records[pairs[i,1]]['record_id'],'label':int(y[i])} for i in indices))
  79  models={
  80   'extra_trees':ExtraTreesClassifier(n_estimators=700,min_samples_leaf=2,max_features=.9,class_weight='balanced',random_state=42,n_jobs=4),
  81   'random_forest':RandomForestClassifier(n_estimators=500,min_samples_leaf=2,max_features=.8,class_weight='balanced',random_state=42,n_jobs=4),
  82   'xgboost':XGBClassifier(n_estimators=500,max_depth=4,learning_rate=.035,subsample=.9,colsample_bytree=.9,min_child_weight=3,reg_lambda=5,n_jobs=4,random_state=42,eval_metric='logloss')
  83  }
  84  results={};best=None;bestkey=(-1,-1,-1)
  85  for name,model in models.items():
  86   model.fit(x[train],y[train],sample_weight=weights[train]);score=constrain(records,pairs[val],x[val],model.predict_proba(x[val])[:,1])
  87   sweep=[]
  88   for threshold in np.arange(.15,.951,.01):
  89    pred=score>=threshold;p,r,f,_=precision_recall_fscore_support(y[val],pred,average='binary',zero_division=0)
  90    sweep.append((f,p,r,float(threshold)))
  91   f,p,r,threshold=max(sweep,key=lambda v:(v[0],v[1],-abs(v[3]-.5)))
  92   results[name]={'threshold':threshold,'precision':p,'recall':r,'f1':f,'average_precision':average_precision_score(y[val],score),'confusion_matrix':confusion_matrix(y[val],score>=threshold).tolist()}
  93   print(name,results[name],flush=True)
  94   key_=(f,p,results[name]['average_precision'])
  95   if key_>bestkey:bestkey=key_;best=(name,model,threshold,score)
  96  name,model,threshold,scores=best
  97  joblib.dump({'model':model,'threshold':threshold,'features':FEATURES,'name':name},ROOT/'work/matcher.joblib')
  98  details={'label_sources':label_sources,'labels':len(y),'teacher_labels':teacher_count,'own_manual_labels':manual_count,'rule_derived_train_only_labels':auto_count,'positive_labels':int(y.sum()),'train':len(train),'validation':len(val),'validation_positives':int(y[val].sum()),'validation_label_origins':dict(collections.Counter(origins[tuple(pairs[i])] for i in val)),'split':'25% held-out query-title groups from teacher and manual judgments, seed 42; weak labels train-only and exclude both held-out endpoint titles; model fitted on train only','selected_model':name,'models':results,'warning':'All labels are own judgments, candidate-biased, not independent ground truth. Manual labels include reviewed model errors and aliases. Metrics include platform/exact-title/variant rules and must not be interpreted as benchmark accuracy.'}
  99  write_csv(ROOT/'work/validation_predictions.csv',['id1','id2','score','label','prediction'],({'id1':records[pairs[i,0]]['record_id'],'id2':records[pairs[i,1]]['record_id'],'score':f'{s:.8f}','label':int(y[i]),'prediction':int(s>=threshold)} for i,s in zip(val,scores)))
 100  issues=[]
 101  for i,s in zip(val,scores):
 102   if (s>=threshold)!=bool(y[i]):
 103    a,b=pairs[i];issues.append({'id1':records[a]['record_id'],'id2':records[b]['record_id'],'title1':records[a]['_rawtitle'],'title2':records[b]['_rawtitle'],'platform1':records[a]['platform'],'platform2':records[b]['platform'],'year1':records[a]['releaseYear'],'year2':records[b]['releaseYear'],'score':float(s),'label':int(y[i])})
 104  (ROOT/'work/validation_errors.json').write_text(json.dumps(issues,indent=2))
 105  (ROOT/'work/model_validation.json').write_text(json.dumps(details,indent=2))
 106  print(json.dumps(details,indent=2))
 107 if __name__=='__main__':main()
<<<END FILE work/train_matcher.py>>>
<<<FILE work/verify_rebuild.py (24 lines)>>>
   1 import hashlib,json,subprocess
   2 from pathlib import Path
   3 ROOT=Path(__file__).resolve().parents[1]
   4 submission=ROOT/'submission'
   5 expected=ROOT/'work/rebuild_verification_expected'
   6 def hashes(directory):
   7  return {str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(directory.rglob('*')) if p.is_file()}
   8 assert not expected.exists(), 'Use a new verification location; do not overwrite a saved revision.'
   9 before=hashes(submission)
  10 assert before and not any(p.endswith('.tmp') for p in before)
  11 submission.rename(expected)
  12 try:
  13  with (ROOT/'work/rebuild_verification.log').open('w') as log:
  14   subprocess.run(['bash',str(ROOT/'work/rebuild.sh')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,check=True)
  15 except BaseException:
  16  if submission.exists():submission.rename(ROOT/'work/rebuild_verification_incomplete')
  17  expected.rename(submission)
  18  raise
  19 after=hashes(submission)
  20 differences=[p for p in sorted(set(before)|set(after)) if before.get(p)!=after.get(p)]
  21 result={'fresh_submission_directory':True,'offline_rebuild_exit_code':0,'byte_identical':not differences,'files':len(before),'differences':differences,'sha256':after}
  22 (ROOT/'work/rebuild_verification.json').write_text(json.dumps(result,indent=2))
  23 print(json.dumps(result,indent=2))
  24 assert not differences,'Rebuild differs from declared submission.'
<<<END FILE work/verify_rebuild.py>>>
<<<FILE work/manual_label_notes.md (1 line)>>>
   1 These labels are our own manual judgments, not ground truth. We reviewed the first 270 unique high-title-similarity, compatible-platform, close-year/studio candidates shown in review_pairs.json; nearly all are distinct numeric sequels/annual releases. Positive exceptions have spelling differences, optional series numbering, or platform-specific port naming. We additionally selected clear spelling/branding/port aliases from review_aliases.json. Ambiguous expansion and same-platform special-edition pairs were not added from the alias review. A second review inspected the first 150 weakest accepted title pairs in accepted_review.json, adding clear ports/branding/regional aliases as positives and sequels, expansions, compilations, and individual episodes versus complete seasons as negatives; uncertain special editions and combined-version articles were left unlabeled. A further 65-pair boundary review in boundary_review.json added clear regional/port positives and unrelated-title, expansion, and sequel negatives; the two uncertain cases were left unlabeled. The final training script splits teacher and manual labels together into disjoint query-title groups; weak labels enter training only, and reviewed exceptions exclude held-out titles.
<<<END FILE work/manual_label_notes.md>>>
<<<FILE work/rebuild_verification_expected/report.md (280 lines)>>>
   1 # Video game integration
   2 
   3 ## Entity definition and schema alignment
   4 An entity is one game on one canonical platform. All native record ids are preserved. Source metadata and value profiles establish explicit semantic mappings (in `sm_mapping.csv`); sales `units_sold_mm` is intentionally unmapped because the target has no sales attribute. Source ids map to target `id`, while fused ids are stable hashes of member ids. Profiles are in `work/source_profile.json`.
   5 
   6 ## Normalization
   7 Dates are ISO year-start dates because these inputs provide year precision. Critic scores become integers and user scores remain on 0–10. No unit scaling is needed. Platform aliases are applied symmetrically using the supplied taxonomy (PC/Windows to Windows PC, console abbreviations, Mac and Linux aliases). ESRB K-A maps to E and invalid closed-vocabulary values become missing. Genre aliases use canonical taxonomy labels at appropriate levels; unsupported descriptors are retained because the vocabulary is non-exhaustive. Lists are JSON arrays with stable deduplication. Wikipedia video-game disambiguation suffixes are removed from display titles but original titles and disambiguating years remain matching evidence. Developer company disambiguators are removed, not corporate names. Extracted studio cells that exactly name a known console/OS are treated as missing rather than as developers. Missing fields remain missing. `work/taxonomy_plan.json` records aliases and policy; `work/taxonomy_coverage.csv` measures canonical coverage.
   8 
   9 ## Blocking
  10 The union contains all cross-source compact-exact titles regardless of platform, symmetric top-12 character TF-IDF title neighbors within platform (2–5 character word-boundary ngrams, minimum cosine .12), symmetric top-8 cached embedding neighbors per platform (minimum cosine .45), and a title fallback for absent platforms. The 256-dimensional embeddings were generated once from a saved normalized source snapshot and are reused without network calls. The full candidate set, not a sample, is exported. Different-platform exact-title candidates remain visible negatives. Diagnostics below are label-free and do not estimate true pair completeness.
  11 
  12 ## Matching
  13 Interpretable features include normalized title, edit/token similarities, title numbers, alphabetic stems, title-tail similarity, episode/collection markers, year, studio, platform, genres, ESRB and score differences. Comparison titles additionally remove leading Disney, DreamWorks, and Tom Clancy branding without changing the normalized display values. Missing values are unknown, not agreement. LLM-teacher labels are requested for all three source pairs using record-rich inputs and 256-dimensional embeddings; these judgments are not independent ground truth. Available teacher judgments are supplemented by manually reviewed title aliases/sequels and explicit weak-label rules: unambiguous exact-title/platform/date agreement, very different titles, incompatible platforms, and same-title-stem conflicting sequel numbers. Teacher and manually reviewed labels are split together into 25% held-out query-title groups across platforms; rule-derived labels are train-only and exclude titles from both held-out endpoints. This replaces a provisional teacher-only split whose 31 easy seed pairs concealed fuzzy-title errors. Extra Trees, random forest and XGBoost models are compared on that held-out split, with threshold selected by F1 and precision tie-break. The validation JSON identifies partial versus completed teacher artifacts and sample sizes; small seed-only validation is especially optimistic. A saved train-only fitted model is loaded without retraining by rebuild. Platform conflicts and missing platforms are conservative nonmatches. Compact-exact title/platform evidence has a deterministic positive rule unless homonymous source titles exist; these anchors score 1.0 and precede fuzzy edges capped at .999. Same alphabetic title stems with different numeric identities, collection/member mismatches, and individual episode/chapter versus complete-game mismatches are conservative negatives. Year-number aliases such as 2007/07 agree. Manually reviewed optional-number/port exceptions are frozen in work/matching_aliases.csv using train-only examples outside held-out title groups; an exception removes only that veto and never forces a match. Additional manual reviews of weak accepted links supplied clear sequel/expansion/compilation and unrelated-title negatives, and port/branding/regional positives. Their later inclusion in the grouped split makes this an internal development validation set, not a pristine external test. All scores and pre-clustering decisions are exported. Validation details below describe only our own judged sample.
  14 
  15 ## Refinement and clustering
  16 Repeated same-source DBpedia title/platform projections are consolidated directly, preserving raw disambiguating years; this is important because DBpedia has many Cartesian combinations of developers, dates and genres. Sales duplicates are treated similarly. Accepted cross-source edges are processed by descending confidence. Distinct titles within one source and conflicting platforms block transitive merges. Multiple DBpedia rows for one title are permitted, not arbitrarily discarded by one-to-one matching. Explicit list/series/collection-page records lack individual-game identity and remain singletons rather than being merged across unrelated releases. All records, including unmatched records, receive membership. Correspondences are accepted scored edges, not transitive closure pairs.
  17 
  18 ## Fusion
  19 Fusion reads the exact normalized cluster members. Scalar values use a source-balanced vote; duplicate projections cannot outvote independent sources. Ties resolve deterministically in Metacritic, sales, DBpedia order, then frequency and lexical value. This is a tie convention, not a claim of measured source accuracy. Genres use set union and supported taxonomy parents. To honor the schema limit of 10 genres, rare overflow lists first drop generic viewpoint/setting descriptors, then use a stable lexical limit. Absent values are not invented, nor are records enriched from other platforms. Provenance identifies supporting members; derived genre parents are supported by their child taxonomy categories. No fusion correctness labels exist.
  20 
  21 ## Limitations and reproducibility
  22 DBpedia includes aggregate series/list pages, erroneous studios and release-year projections. These cannot always be resolved to individual releases; conservative unmatched groups are retained. Exact-title homonyms and regional naming variants remain difficult. Platforms absent from the non-exhaustive taxonomy remain source-supported strings. The three teacher request commands reached their time limits without final label files, so only the preserved partial seed labels are used; no request was resubmitted. Teacher validation is tiny, candidate-biased and can overstate recall. Manual review and weak-label rules provide development coverage, not independent validation. Some manual examples were selected after inspecting earlier models, so reported held-out metrics remain development estimates. Conservative episode and collection distinctions can miss ambiguous catalog conventions. Genre union can preserve noisy source descriptors. All scripts and frozen model artifacts are local; `work/rebuild.sh` regenerates every submission data file without network or training.
  23 
  24 ## Blocking diagnostics
  25 ```json
  26 {
  27   "count": 1231067,
  28   "full_cross_source_universe": 1482952418,
  29   "reduction_ratio": 0.9991698540121332,
  30   "method_unique_additions": {
  31     "exact_title_any_platform": 110563,
  32     "platform_char_neighbors": 584323,
  33     "platform_embedding_neighbors": 530973,
  34     "missing_platform_title": 5208
  35   },
  36   "per_source": {
  37     "dbpedia": {
  38       "zero_candidates": 12093,
  39       "candidate_count_quantiles": [
  40         0.0,
  41         19.0,
  42         48.0,
  43         79.0,
  44         336.0
  45       ]
  46     },
  47     "metacritic": {
  48       "zero_candidates": 1,
  49       "candidate_count_quantiles": [
  50         0.0,
  51         38.0,
  52         69.0,
  53         132.0,
  54         587.0
  55       ]
  56     },
  57     "sales": {
  58       "zero_candidates": 0,
  59       "candidate_count_quantiles": [
  60         16.0,
  61         56.0,
  62         145.0,
  63         425.2399999999998,
  64         1304.0
  65       ]
  66     }
  67   },
  68   "by_source_pair": {
  69     "dbpedia--metacritic": 609291,
  70     "dbpedia--sales": 365878,
  71     "metacritic--sales": 255898
  72   }
  73 }
  74 ```
  75 
  76 ## Matching validation
  77 ```json
  78 {
  79   "label_sources": [
  80     {
  81       "run": "metacritic_dbpedia-6ddddfa6d699",
  82       "artifact": "seed_labels_internal.csv",
  83       "partial": true
  84     },
  85     {
  86       "run": "sales_dbpedia-03320e64e108",
  87       "artifact": "seed_labels_internal.csv",
  88       "partial": true
  89     },
  90     {
  91       "run": "sales_metacritic-8f2e5b0e522f",
  92       "artifact": "seed_labels_internal.csv",
  93       "partial": true
  94     }
  95   ],
  96   "labels": 15125,
  97   "teacher_labels": 112,
  98   "own_manual_labels": 513,
  99   "rule_derived_train_only_labels": 14500,
 100   "positive_labels": 4213,
 101   "train": 14982,
 102   "validation": 143,
 103   "validation_positives": 64,
 104   "validation_label_origins": {
 105     "manual": 132,
 106     "teacher": 11
 107   },
 108   "split": "25% held-out query-title groups from teacher and manual judgments, seed 42; weak labels train-only and exclude both held-out endpoint titles; model fitted on train only",
 109   "selected_model": "extra_trees",
 110   "models": {
 111     "extra_trees": {
 112       "threshold": 0.4700000000000003,
 113       "precision": 0.90625,
 114       "recall": 0.90625,
 115       "f1": 0.90625,
 116       "average_precision": 0.9674420918906812,
 117       "confusion_matrix": [
 118         [
 119           73,
 120           6
 121         ],
 122         [
 123           6,
 124           58
 125         ]
 126       ]
 127     },
 128     "random_forest": {
 129       "threshold": 0.5200000000000004,
 130       "precision": 0.9166666666666666,
 131       "recall": 0.859375,
 132       "f1": 0.8870967741935484,
 133       "average_precision": 0.9562455230228665,
 134       "confusion_matrix": [
 135         [
 136           74,
 137           5
 138         ],
 139         [
 140           9,
 141           55
 142         ]
 143       ]
 144     },
 145     "xgboost": {
 146       "threshold": 0.21000000000000005,
 147       "precision": 0.9193548387096774,
 148       "recall": 0.890625,
 149       "f1": 0.9047619047619048,
 150       "average_precision": 0.9716035360722847,
 151       "confusion_matrix": [
 152         [
 153           74,
 154           5
 155         ],
 156         [
 157           7,
 158           57
 159         ]
 160       ]
 161     }
 162   },
 163   "warning": "All labels are own judgments, candidate-biased, not independent ground truth. Manual labels include reviewed model errors and aliases. Metrics include platform/exact-title/variant rules and must not be interpreted as benchmark accuracy."
 164 }
 165 ```
 166 
 167 ## Final diagnostics
 168 ```json
 169 {
 170   "records": 74951,
 171   "entities": 40278,
 172   "accepted_edges": 27358,
 173   "blocked_merges": {
 174     "same_source_distinct_title": 5208
 175   },
 176   "cluster_sizes": {
 177     "3": 4754,
 178     "4": 1599,
 179     "7": 246,
 180     "1": 23157,
 181     "10": 70,
 182     "6": 386,
 183     "8": 143,
 184     "2": 8955,
 185     "14": 10,
 186     "5": 710,
 187     "13": 23,
 188     "15": 19,
 189     "35": 2,
 190     "47": 2,
 191     "48": 1,
 192     "31": 1,
 193     "16": 8,
 194     "42": 1,
 195     "12": 27,
 196     "9": 88,
 197     "45": 3,
 198     "11": 38,
 199     "32": 2,
 200     "43": 1,
 201     "46": 2,
 202     "22": 4,
 203     "44": 2,
 204     "72": 1,
 205     "17": 6,
 206     "25": 1,
 207     "36": 1,
 208     "23": 4,
 209     "26": 1,
 210     "33": 2,
 211     "37": 1,
 212     "21": 2,
 213     "39": 1,
 214     "18": 2,
 215     "20": 2
 216   },
 217   "attribute_conflicts": {
 218     "id": 17121,
 219     "releaseYear": 7911,
 220     "developer": 7310,
 221     "genres": 12497,
 222     "userScore": 5068,
 223     "name": 2245,
 224     "criticScore": 48,
 225     "series": 104,
 226     "ESRB": 4,
 227     "publisher": 1
 228   },
 229   "missing_fused": {
 230     "id": 0,
 231     "name": 0,
 232     "releaseYear": 1152,
 233     "developer": 670,
 234     "genres": 89,
 235     "publisher": 32432,
 236     "platform": 410,
 237     "criticScore": 19021,
 238     "userScore": 20736,
 239     "ESRB": 21280,
 240     "series": 25882
 241   },
 242   "multisource_entities": 11290,
 243   "platform_conflicting_clusters": 0
 244 }
 245 ```
 246 
 247 ## Exhaustive internal audit
 248 These are format, source-coverage, graph-coherence and provenance checks, not benchmark accuracy measurements. The offline rebuild also runs scripts/self_check.py.
 249 ```json
 250 {
 251   "native_record_coverage": 74951,
 252   "fused_entities": 40278,
 253   "membership_complete_unique": true,
 254   "candidate_pairs": 1231067,
 255   "scored_pairs_cover_candidates": true,
 256   "accepted_edges": 27358,
 257   "all_edges_within_final_clusters": true,
 258   "all_platforms_coherent": true,
 259   "all_scalar_fused_values_member_supported": true,
 260   "provenance_rows": 321386,
 261   "provenance_member_resolution": true,
 262   "populated_value_schema_checks": "passed; missing values retained rather than fabricated",
 263   "max_cluster_size": 72
 264 }
 265 ```
 266 
 267 ## Frozen artifact SHA-256
 268 ```json
 269 {
 270   "work/pipeline.py": "8d8120d6e7c3ad775c95be9ea1c2398c199dc267a2e5ccb1380b2787905220d1",
 271   "work/normalize.py": "8d81711c54de403a7fc3525815c1a19274b1edb60190e054ad2c9c3a5e6cc574",
 272   "work/audit.py": "5e420993c0a2533048b8b4b42f500ec56070b5b7a1fd6134ce3576273e88ad13",
 273   "work/rebuild.sh": "31f6e4635ea880842d34720e932a2b0848725cf97bc0db9a0ea46f30ec652ded",
 274   "work/matcher.joblib": "646da4b4599be5a496e886c2533d82fbea998f4b84d914867ee0a81801ae3287",
 275   "work/matching_aliases.csv": "0a658fee4c2e615b97dbc909cd01a9b0b1f5aa18562d513f3087ae0d51be8ae3",
 276   "work/emb/dbpedia.npy": "ab8994b9cfdcd5d10c5eb24ba2a3658336f50765310b775dc9f96548ab961dcf",
 277   "work/emb/metacritic.npy": "41f7b642ec83f3e4674398234132eeaa6aeef791414848ccd08acab02f924f2e",
 278   "work/emb/sales.npy": "f66ba1f2245111ab84e4bdf802b1ad4b97f390753091954b945ea5664825d305"
 279 }
 280 ```
<<<END FILE work/rebuild_verification_expected/report.md>>>
<<<FILE submission/sm_mapping.csv (27 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,wiki_ref,games,id,1
   3 dbpedia,title,games,name,1
   4 dbpedia,launch_yr,games,releaseYear,1
   5 dbpedia,studio,games,developer,1
   6 dbpedia,system,games,platform,1
   7 dbpedia,genre,games,genres,1
   8 dbpedia,franchise,games,series,1
   9 metacritic,mc_id,games,id,1
  10 metacritic,game_title,games,name,1
  11 metacritic,year_published,games,releaseYear,1
  12 metacritic,made_by,games,developer,1
  13 metacritic,console,games,platform,1
  14 metacritic,genres,games,genres,1
  15 metacritic,press_rating,games,criticScore,1
  16 metacritic,player_rating,games,userScore,1
  17 metacritic,age_rating,games,ESRB,1
  18 sales,rec_id,games,id,1
  19 sales,prod_title,games,name,1
  20 sales,launch_dt,games,releaseYear,1
  21 sales,studio,games,developer,1
  22 sales,dist,games,publisher,1
  23 sales,hw,games,platform,1
  24 sales,genre,games,genres,1
  25 sales,press_score,games,criticScore,1
  26 sales,comm_rating,games,userScore,1
  27 sales,age_classification,games,ESRB,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 0,
   3  "invocations_left": 12,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 3,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.0935,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.9065
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/03320e64e108.json (30 lines)>>>
   1 {
   2  "id": "03320e64e108",
   3  "left_csv": "work/label_input/sales.csv",
   4  "right_csv": "work/label_input/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "title": "name",
  11   "platform": "platform",
  12   "year": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres"
  15  },
  16  "right_schema_map": {
  17   "id": "record_id",
  18   "title": "name",
  19   "platform": "platform",
  20   "year": "releaseYear",
  21   "developer": "developer",
  22   "genres": "genres"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 350,
  26  "seed_size": 100,
  27  "seed_positives": 30,
  28  "faiss_k": 30,
  29  "run_name": "sales_dbpedia"
  30 }
<<<END FILE work/adl/requests/03320e64e108.json>>>
<<<FILE work/adl/requests/6ddddfa6d699.json (30 lines)>>>
   1 {
   2  "id": "6ddddfa6d699",
   3  "left_csv": "work/label_input/metacritic.csv",
   4  "right_csv": "work/label_input/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "metacritic.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "title": "name",
  11   "platform": "platform",
  12   "year": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres"
  15  },
  16  "right_schema_map": {
  17   "id": "record_id",
  18   "title": "name",
  19   "platform": "platform",
  20   "year": "releaseYear",
  21   "developer": "developer",
  22   "genres": "genres"
  23  },
  24  "target_size": 1500,
  25  "target_positives": 350,
  26  "seed_size": 100,
  27  "seed_positives": 30,
  28  "faiss_k": 30,
  29  "run_name": "metacritic_dbpedia"
  30 }
<<<END FILE work/adl/requests/6ddddfa6d699.json>>>
<<<FILE work/adl/requests/8f2e5b0e522f.json (36 lines)>>>
   1 {
   2  "id": "8f2e5b0e522f",
   3  "left_csv": "work/label_input/sales.csv",
   4  "right_csv": "work/label_input/metacritic.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "metacritic.npy",
   8  "left_schema_map": {
   9   "id": "record_id",
  10   "title": "name",
  11   "platform": "platform",
  12   "year": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "criticScore": "criticScore",
  16   "userScore": "userScore",
  17   "ESRB": "ESRB"
  18  },
  19  "right_schema_map": {
  20   "id": "record_id",
  21   "title": "name",
  22   "platform": "platform",
  23   "year": "releaseYear",
  24   "developer": "developer",
  25   "genres": "genres",
  26   "criticScore": "criticScore",
  27   "userScore": "userScore",
  28   "ESRB": "ESRB"
  29  },
  30  "target_size": 1500,
  31  "target_positives": 350,
  32  "seed_size": 100,
  33  "seed_positives": 30,
  34  "faiss_k": 30,
  35  "run_name": "sales_metacritic"
  36 }
<<<END FILE work/adl/requests/8f2e5b0e522f.json>>>
<<<FILE work/adl/responses/03320e64e108.json (35 lines)>>>
   1 {
   2  "id": "03320e64e108",
   3  "ok": false,
   4  "error": "ADL exit -9: ls=827/4000, neg=182, neg_target=70, pos=21, pos_target=30]\nSeed labeling:  21%|\u2588\u2588        | 828/4000 [44:58<2:52:05,  3.26s/call, accepted=203, calls=827/4000, neg=182, neg_target=70, pos=21, pos_target=30]\nSeed labeling:  21%|\u2588\u2588        | 829/4000 [45:04<3:26:57,  3.92s/call, accepted=203, calls=827/4000, neg=182, neg_target=70, pos=21, pos_target=30]\nSeed labeling:  21%|\u2588\u2588        | 830/4000 [45:06<2:57:51,  3.37s/call, accepted=203, calls=827/4000, neg=182, neg_target=70, pos=21, pos_target=30]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/label_input/sales.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales_dbpedia-03320e64e108/left_full.npy",
  12    "n_rows": 7877,
  13    "id_column": "record_id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/label_input/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales_dbpedia-03320e64e108/right_full.npy",
  18    "n_rows": 46580,
  19    "id_column": "record_id"
  20   }
  21  },
  22  "cost_usd": 0.063284,
  23  "quota_refunded": true,
  24  "invocation": 2,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0633,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.9367
  34  }
  35 }
<<<END FILE work/adl/responses/03320e64e108.json>>>
<<<FILE work/adl/responses/6ddddfa6d699.json (35 lines)>>>
   1 {
   2  "id": "6ddddfa6d699",
   3  "ok": false,
   4  "error": "ADL exit -9: ls=859/4000, neg=170, neg_target=70, pos=17, pos_target=30]\nSeed labeling:  22%|\u2588\u2588\u258f       | 867/4000 [43:14<2:40:28,  3.07s/call, accepted=187, calls=859/4000, neg=170, neg_target=70, pos=17, pos_target=30]\nSeed labeling:  22%|\u2588\u2588\u258f       | 868/4000 [43:16<2:19:55,  2.68s/call, accepted=187, calls=859/4000, neg=170, neg_target=70, pos=17, pos_target=30]\nSeed labeling:  22%|\u2588\u2588\u258f       | 869/4000 [43:18<2:07:39,  2.45s/call, accepted=187, calls=859/4000, neg=170, neg_target=70, pos=17, pos_target=30]",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/label_input/metacritic.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_full.npy",
  12    "n_rows": 20494,
  13    "id_column": "record_id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/label_input/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/metacritic_dbpedia-6ddddfa6d699/right_full.npy",
  18    "n_rows": 46580,
  19    "id_column": "record_id"
  20   }
  21  },
  22  "cost_usd": 0.004433,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 1,
  27   "invocations_left": 11,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 2,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0677,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.9323
  34  }
  35 }
<<<END FILE work/adl/responses/6ddddfa6d699.json>>>
<<<FILE work/adl/responses/8f2e5b0e522f.json (35 lines)>>>
   1 {
   2  "id": "8f2e5b0e522f",
   3  "ok": false,
   4  "error": "ADL exit -9:                                      \n\nAL features train:   0%|          | 0/1500 [00:00<?, ?row/s]\n                                                            \n\nAL features pool:   0%|          | 0/20000 [00:00<?, ?row/s]\nAL features pool:  57%|\u2588\u2588\u2588\u2588\u2588\u258b    | 11365/20000 [00:00<00:00, 113643.33row/s]\n                                                                            \n\nAL features train:   0%|          | 0/1747 [00:00<?, ?row/s]\n                                                            \n",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/label_input/sales.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales_metacritic-8f2e5b0e522f/left_full.npy",
  12    "n_rows": 7877,
  13    "id_column": "record_id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/label_input/metacritic.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales_metacritic-8f2e5b0e522f/right_full.npy",
  18    "n_rows": 20494,
  19    "id_column": "record_id"
  20   }
  21  },
  22  "cost_usd": 0.025821,
  23  "quota_refunded": true,
  24  "invocation": 1,
  25  "quota": {
  26   "invocations_used": 0,
  27   "invocations_left": 12,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 3,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.0935,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.9065
  34  }
  35 }
<<<END FILE work/adl/responses/8f2e5b0e522f.json>>>
<<<FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same video game on the same platform.
<<<END FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/entity_definition.txt>>>
<<<FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_schema_map.json (1 line)>>>
   1 {"id": "record_id", "title": "name", "platform": "platform", "year": "releaseYear", "developer": "developer", "genres": "genres"}
<<<END FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_schema_map.json>>>
<<<FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 60,
   4   "seed_pos": 0,
   5   "seed_neg": 8,
   6   "seed_total": 8,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 2,
  10   "queries_with_matches": 0,
  11   "token_usage": {
  12     "prompt_tokens": 18125,
  13     "completion_tokens": 6770,
  14     "total_tokens": 24895,
  15     "seed_prompt_tokens": 18125,
  16     "seed_completion_tokens": 6770,
  17     "seed_total_tokens": 24895,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/run_state.json>>>
<<<FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/seed_labels_internal.csv (9 lines)>>>
   1 id1,id2,label,similarity,label_iteration,label_stage
   2 L:1258,R:9534,FALSE,0.795133113861084,0,seed
   3 L:1258,R:36147,FALSE,0.8381198048591614,0,seed
   4 L:1258,R:13649,FALSE,0.8102301955223083,0,seed
   5 L:1258,R:7589,FALSE,0.8237113952636719,0,seed
   6 L:10227,R:3648,FALSE,0.6917726397514343,0,seed
   7 L:10227,R:45785,FALSE,0.7042840123176575,0,seed
   8 L:10227,R:44609,FALSE,0.6956787705421448,0,seed
   9 L:10227,R:26983,FALSE,0.7026982307434082,0,seed
<<<END FILE work/adl/runs/metacritic_dbpedia-6ddddfa6d699/seed_labels_internal.csv>>>
<<<FILE work/adl/runs/sales_dbpedia-03320e64e108/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_labeling",
   3   "llm_calls": 790,
   4   "seed_pos": 20,
   5   "seed_neg": 178,
   6   "seed_total": 198,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 34,
  10   "queries_with_matches": 14,
  11   "token_usage": {
  12     "prompt_tokens": 227981,
  13     "completion_tokens": 112023,
  14     "total_tokens": 340004,
  15     "seed_prompt_tokens": 227981,
  16     "seed_completion_tokens": 112023,
  17     "seed_total_tokens": 340004,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/sales_dbpedia-03320e64e108/run_state.json>>>
<<<FILE work/adl/runs/sales_metacritic-8f2e5b0e522f/left_schema_map.json (1 line)>>>
   1 {"id": "record_id", "title": "name", "platform": "platform", "year": "releaseYear", "developer": "developer", "genres": "genres", "criticScore": "criticScore", "userScore": "userScore", "ESRB": "ESRB"}
<<<END FILE work/adl/runs/sales_metacritic-8f2e5b0e522f/left_schema_map.json>>>
<<<FILE work/adl/runs/sales_metacritic-8f2e5b0e522f/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 330,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 34,
  10   "queries_with_matches": 30,
  11   "token_usage": {
  12     "prompt_tokens": 98241,
  13     "completion_tokens": 43099,
  14     "total_tokens": 141340,
  15     "seed_prompt_tokens": 98241,
  16     "seed_completion_tokens": 43099,
  17     "seed_total_tokens": 141340,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/sales_metacritic-8f2e5b0e522f/run_state.json>>>
<<<FILE work/audit.json (15 lines)>>>
   1 {
   2   "native_record_coverage": 74951,
   3   "fused_entities": 40278,
   4   "membership_complete_unique": true,
   5   "candidate_pairs": 1231067,
   6   "scored_pairs_cover_candidates": true,
   7   "accepted_edges": 27358,
   8   "all_edges_within_final_clusters": true,
   9   "all_platforms_coherent": true,
  10   "all_scalar_fused_values_member_supported": true,
  11   "provenance_rows": 321386,
  12   "provenance_member_resolution": true,
  13   "populated_value_schema_checks": "passed; missing values retained rather than fabricated",
  14   "max_cluster_size": 72
  15 }
<<<END FILE work/audit.json>>>
<<<FILE work/blocking_diagnostics.json (48 lines)>>>
   1 {
   2   "count": 1231067,
   3   "full_cross_source_universe": 1482952418,
   4   "reduction_ratio": 0.9991698540121332,
   5   "method_unique_additions": {
   6     "exact_title_any_platform": 110563,
   7     "platform_char_neighbors": 584323,
   8     "platform_embedding_neighbors": 530973,
   9     "missing_platform_title": 5208
  10   },
  11   "per_source": {
  12     "dbpedia": {
  13       "zero_candidates": 12093,
  14       "candidate_count_quantiles": [
  15         0.0,
  16         19.0,
  17         48.0,
  18         79.0,
  19         336.0
  20       ]
  21     },
  22     "metacritic": {
  23       "zero_candidates": 1,
  24       "candidate_count_quantiles": [
  25         0.0,
  26         38.0,
  27         69.0,
  28         132.0,
  29         587.0
  30       ]
  31     },
  32     "sales": {
  33       "zero_candidates": 0,
  34       "candidate_count_quantiles": [
  35         16.0,
  36         56.0,
  37         145.0,
  38         425.2399999999998,
  39         1304.0
  40       ]
  41     }
  42   },
  43   "by_source_pair": {
  44     "dbpedia--metacritic": 609291,
  45     "dbpedia--sales": 365878,
  46     "metacritic--sales": 255898
  47   }
  48 }
<<<END FILE work/blocking_diagnostics.json>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795707860.8478832, "out": "sales.npy", "n": 7877, "tokens": 175195, "cost_usd": 0.003504}
   2 {"ts": 1795707873.5615404, "out": "metacritic.npy", "n": 20494, "tokens": 661777, "cost_usd": 0.013236}
   3 {"ts": 1795707900.1624022, "out": "dbpedia.npy", "n": 46580, "tokens": 1056773, "cost_usd": 0.021135}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/embed_metacritic.log (82 lines)>>>
   1   embedded 256/20494
   2   embedded 512/20494
   3   embedded 768/20494
   4   embedded 1024/20494
   5   embedded 1280/20494
   6   embedded 1536/20494
   7   embedded 1792/20494
   8   embedded 2048/20494
   9   embedded 2304/20494
  10   embedded 2560/20494
  11   embedded 2816/20494
  12   embedded 3072/20494
  13   embedded 3328/20494
  14   embedded 3584/20494
  15   embedded 3840/20494
  16   embedded 4096/20494
  17   embedded 4352/20494
  18   embedded 4608/20494
  19   embedded 4864/20494
  20   embedded 5120/20494
  21   embedded 5376/20494
  22   embedded 5632/20494
  23   embedded 5888/20494
  24   embedded 6144/20494
  25   embedded 6400/20494
  26   embedded 6656/20494
  27   embedded 6912/20494
  28   embedded 7168/20494
  29   embedded 7424/20494
  30   embedded 7680/20494
  31   embedded 7936/20494
  32   embedded 8192/20494
  33   embedded 8448/20494
  34   embedded 8704/20494
  35   embedded 8960/20494
  36   embedded 9216/20494
  37   embedded 9472/20494
  38   embedded 9728/20494
  39   embedded 9984/20494
  40   embedded 10240/20494
  41   embedded 10496/20494
  42   embedded 10752/20494
  43   embedded 11008/20494
  44   embedded 11264/20494
  45   embedded 11520/20494
  46   embedded 11776/20494
  47   embedded 12032/20494
  48   embedded 12288/20494
  49   embedded 12544/20494
  50   embedded 12800/20494
  51   embedded 13056/20494
  52   embedded 13312/20494
  53   embedded 13568/20494
  54   embedded 13824/20494
  55   embedded 14080/20494
  56   embedded 14336/20494
  57   embedded 14592/20494
  58   embedded 14848/20494
  59   embedded 15104/20494
  60   embedded 15360/20494
  61   embedded 15616/20494
  62   embedded 15872/20494
  63   embedded 16128/20494
  64   embedded 16384/20494
  65   embedded 16640/20494
  66   embedded 16896/20494
  67   embedded 17152/20494
  68   embedded 17408/20494
  69   embedded 17664/20494
  70   embedded 17920/20494
  71   embedded 18176/20494
  72   embedded 18432/20494
  73   embedded 18688/20494
  74   embedded 18944/20494
  75   embedded 19200/20494
  76   embedded 19456/20494
  77   embedded 19712/20494
  78   embedded 19968/20494
  79   embedded 20224/20494
  80   embedded 20480/20494
  81   embedded 20494/20494
  82 wrote work/emb/metacritic.npy  shape=(20494, 256)  tokens=661777  ~$0.0132
<<<END FILE work/embed_metacritic.log>>>
<<<FILE work/embed_sales.log (32 lines)>>>
   1   embedded 256/7877
   2   embedded 512/7877
   3   embedded 768/7877
   4   embedded 1024/7877
   5   embedded 1280/7877
   6   embedded 1536/7877
   7   embedded 1792/7877
   8   embedded 2048/7877
   9   embedded 2304/7877
  10   embedded 2560/7877
  11   embedded 2816/7877
  12   embedded 3072/7877
  13   embedded 3328/7877
  14   embedded 3584/7877
  15   embedded 3840/7877
  16   embedded 4096/7877
  17   embedded 4352/7877
  18   embedded 4608/7877
  19   embedded 4864/7877
  20   embedded 5120/7877
  21   embedded 5376/7877
  22   embedded 5632/7877
  23   embedded 5888/7877
  24   embedded 6144/7877
  25   embedded 6400/7877
  26   embedded 6656/7877
  27   embedded 6912/7877
  28   embedded 7168/7877
  29   embedded 7424/7877
  30   embedded 7680/7877
  31   embedded 7877/7877
  32 wrote work/emb/sales.npy  shape=(7877, 256)  tokens=175195  ~$0.0035
<<<END FILE work/embed_sales.log>>>
<<<FILE work/final_diagnostics.json (76 lines)>>>
   1 {
   2   "records": 74951,
   3   "entities": 40278,
   4   "accepted_edges": 27358,
   5   "blocked_merges": {
   6     "same_source_distinct_title": 5208
   7   },
   8   "cluster_sizes": {
   9     "3": 4754,
  10     "4": 1599,
  11     "7": 246,
  12     "1": 23157,
  13     "10": 70,
  14     "6": 386,
  15     "8": 143,
  16     "2": 8955,
  17     "14": 10,
  18     "5": 710,
  19     "13": 23,
  20     "15": 19,
  21     "35": 2,
  22     "47": 2,
  23     "48": 1,
  24     "31": 1,
  25     "16": 8,
  26     "42": 1,
  27     "12": 27,
  28     "9": 88,
  29     "45": 3,
  30     "11": 38,
  31     "32": 2,
  32     "43": 1,
  33     "46": 2,
  34     "22": 4,
  35     "44": 2,
  36     "72": 1,
  37     "17": 6,
  38     "25": 1,
  39     "36": 1,
  40     "23": 4,
  41     "26": 1,
  42     "33": 2,
  43     "37": 1,
  44     "21": 2,
  45     "39": 1,
  46     "18": 2,
  47     "20": 2
  48   },
  49   "attribute_conflicts": {
  50     "id": 17121,
  51     "releaseYear": 7911,
  52     "developer": 7310,
  53     "genres": 12497,
  54     "userScore": 5068,
  55     "name": 2245,
  56     "criticScore": 48,
  57     "series": 104,
  58     "ESRB": 4,
  59     "publisher": 1
  60   },
  61   "missing_fused": {
  62     "id": 0,
  63     "name": 0,
  64     "releaseYear": 1152,
  65     "developer": 670,
  66     "genres": 89,
  67     "publisher": 32432,
  68     "platform": 410,
  69     "criticScore": 19021,
  70     "userScore": 20736,
  71     "ESRB": 21280,
  72     "series": 25882
  73   },
  74   "multisource_entities": 11290,
  75   "platform_conflicting_clusters": 0
  76 }
<<<END FILE work/final_diagnostics.json>>>
<<<FILE work/labels_metacritic_dbpedia.log (1 line)>>>
   1 labeling request 6ddddfa6d699 submitted; waiting for the harness…
<<<END FILE work/labels_metacritic_dbpedia.log>>>
<<<FILE work/labels_sales_dbpedia.log (1 line)>>>
   1 labeling request 03320e64e108 submitted; waiting for the harness…
<<<END FILE work/labels_sales_dbpedia.log>>>
<<<FILE work/labels_sales_metacritic.log (1 line)>>>
   1 labeling request 8f2e5b0e522f submitted; waiting for the harness…
<<<END FILE work/labels_sales_metacritic.log>>>
<<<FILE work/learned_pipeline.log (97 lines)>>>
   1 Normalized: {'dbpedia': 46580, 'metacritic': 20494, 'sales': 7877}
   2 Features 300000
   3 Features 600000
   4 Features 900000
   5 Features 1200000
   6 Matches before clustering 27845 threshold 0.5000000000000003
   7 {
   8   "records": 74951,
   9   "entities": 40780,
  10   "accepted_edges": 25884,
  11   "blocked_merges": {
  12     "same_source_distinct_title": 1961
  13   },
  14   "cluster_sizes": {
  15     "3": 4684,
  16     "4": 1535,
  17     "7": 244,
  18     "1": 23814,
  19     "10": 70,
  20     "6": 386,
  21     "8": 140,
  22     "2": 8964,
  23     "13": 26,
  24     "5": 693,
  25     "15": 16,
  26     "35": 2,
  27     "47": 2,
  28     "48": 1,
  29     "31": 1,
  30     "16": 8,
  31     "42": 1,
  32     "12": 26,
  33     "9": 82,
  34     "45": 3,
  35     "11": 38,
  36     "32": 2,
  37     "43": 1,
  38     "46": 2,
  39     "22": 4,
  40     "44": 2,
  41     "72": 1,
  42     "14": 9,
  43     "17": 6,
  44     "25": 1,
  45     "36": 1,
  46     "23": 4,
  47     "26": 1,
  48     "33": 2,
  49     "37": 1,
  50     "21": 2,
  51     "39": 1,
  52     "18": 2,
  53     "20": 2
  54   },
  55   "attribute_conflicts": {
  56     "id": 16966,
  57     "releaseYear": 7757,
  58     "developer": 7089,
  59     "genres": 12203,
  60     "userScore": 5047,
  61     "name": 1758,
  62     "criticScore": 44,
  63     "series": 104,
  64     "publisher": 1,
  65     "ESRB": 1
  66   },
  67   "missing_fused": {
  68     "id": 0,
  69     "name": 0,
  70     "releaseYear": 1155,
  71     "developer": 691,
  72     "genres": 90,
  73     "publisher": 32934,
  74     "platform": 410,
  75     "criticScore": 19490,
  76     "userScore": 21213,
  77     "ESRB": 21751,
  78     "series": 26384
  79   },
  80   "multisource_entities": 10938,
  81   "platform_conflicting_clusters": 0
  82 }
  83 {
  84   "native_record_coverage": 74951,
  85   "fused_entities": 40780,
  86   "membership_complete_unique": true,
  87   "candidate_pairs": 1230967,
  88   "scored_pairs_cover_candidates": true,
  89   "accepted_edges": 25884,
  90   "all_edges_within_final_clusters": true,
  91   "all_platforms_coherent": true,
  92   "all_scalar_fused_values_member_supported": true,
  93   "provenance_rows": 324462,
  94   "provenance_member_resolution": true,
  95   "populated_value_schema_checks": "passed; missing values retained rather than fabricated",
  96   "max_cluster_size": 72
  97 }
<<<END FILE work/learned_pipeline.log>>>
<<<FILE work/pipeline.log (85 lines)>>>
   1 Normalized: {'dbpedia': 46580, 'metacritic': 20494, 'sales': 7877}
   2 Blocking dbpedia metacritic
   3 Blocking dbpedia sales
   4 Blocking metacritic sales
   5 Candidates 1230624 Counter({'platform_char_neighbors': 587878, 'platform_embedding_neighbors': 528907, 'exact_title_any_platform': 108672, 'missing_platform_title': 5167})
   6 Features 300000
   7 Features 600000
   8 Features 900000
   9 Features 1200000
  10 Matches before clustering 26391 threshold 0.85
  11 {
  12   "records": 74951,
  13   "entities": 41261,
  14   "accepted_edges": 24575,
  15   "blocked_merges": {
  16     "same_source_distinct_title": 1816
  17   },
  18   "cluster_sizes": {
  19     "3": 4561,
  20     "4": 1486,
  21     "7": 242,
  22     "1": 24403,
  23     "10": 69,
  24     "6": 387,
  25     "8": 139,
  26     "2": 9063,
  27     "13": 28,
  28     "5": 667,
  29     "15": 15,
  30     "35": 2,
  31     "47": 1,
  32     "48": 1,
  33     "31": 1,
  34     "16": 9,
  35     "42": 1,
  36     "12": 26,
  37     "9": 77,
  38     "45": 3,
  39     "11": 37,
  40     "32": 2,
  41     "43": 1,
  42     "46": 3,
  43     "22": 4,
  44     "44": 2,
  45     "72": 1,
  46     "14": 9,
  47     "23": 5,
  48     "36": 1,
  49     "26": 1,
  50     "33": 2,
  51     "37": 1,
  52     "21": 2,
  53     "17": 4,
  54     "39": 1,
  55     "18": 2,
  56     "20": 2
  57   },
  58   "attribute_conflicts": {
  59     "id": 16858,
  60     "releaseYear": 7679,
  61     "developer": 6938,
  62     "genres": 11898,
  63     "userScore": 5010,
  64     "name": 1342,
  65     "series": 105,
  66     "criticScore": 49,
  67     "ESRB": 2,
  68     "publisher": 1
  69   },
  70   "missing_fused": {
  71     "id": 0,
  72     "name": 0,
  73     "releaseYear": 1154,
  74     "developer": 699,
  75     "genres": 92,
  76     "publisher": 33388,
  77     "platform": 410,
  78     "criticScore": 19913,
  79     "userScore": 21649,
  80     "ESRB": 22173,
  81     "series": 26870
  82   },
  83   "multisource_entities": 10600,
  84   "platform_conflicting_clusters": 0
  85 }
<<<END FILE work/pipeline.log>>>
<<<FILE work/prepare_matcher.log (6 lines)>>>
   1 Normalized: {'dbpedia': 46580, 'metacritic': 20494, 'sales': 7877}
   2 Blocking dbpedia metacritic
   3 Blocking dbpedia sales
   4 Blocking metacritic sales
   5 Candidates 1231067 Counter({'platform_char_neighbors': 584323, 'platform_embedding_neighbors': 530973, 'exact_title_any_platform': 110563, 'missing_platform_title': 5208})
   6 Prepared 1231067 pairs and 35 features
<<<END FILE work/prepare_matcher.log>>>
<<<FILE work/provisional_model_run.log (97 lines)>>>
   1 Normalized: {'dbpedia': 46580, 'metacritic': 20494, 'sales': 7877}
   2 Features 300000
   3 Features 600000
   4 Features 900000
   5 Features 1200000
   6 Matches before clustering 253621 threshold 0.5000000000000003
   7 {
   8   "records": 74951,
   9   "entities": 36734,
  10   "accepted_edges": 33666,
  11   "blocked_merges": {
  12     "same_source_distinct_title": 219955
  13   },
  14   "cluster_sizes": {
  15     "3": 5668,
  16     "4": 1905,
  17     "7": 290,
  18     "1": 18716,
  19     "10": 83,
  20     "6": 415,
  21     "8": 173,
  22     "2": 8391,
  23     "14": 11,
  24     "13": 28,
  25     "5": 819,
  26     "15": 17,
  27     "35": 2,
  28     "47": 2,
  29     "48": 1,
  30     "33": 3,
  31     "16": 13,
  32     "43": 1,
  33     "9": 94,
  34     "46": 3,
  35     "11": 41,
  36     "45": 2,
  37     "34": 1,
  38     "44": 3,
  39     "12": 25,
  40     "22": 2,
  41     "72": 1,
  42     "32": 1,
  43     "17": 5,
  44     "25": 2,
  45     "36": 1,
  46     "23": 5,
  47     "26": 1,
  48     "37": 1,
  49     "21": 3,
  50     "39": 1,
  51     "18": 2,
  52     "19": 1,
  53     "20": 1
  54   },
  55   "attribute_conflicts": {
  56     "id": 18018,
  57     "releaseYear": 10276,
  58     "developer": 9641,
  59     "genres": 14326,
  60     "userScore": 5205,
  61     "name": 5569,
  62     "criticScore": 296,
  63     "series": 105,
  64     "ESRB": 121,
  65     "publisher": 1
  66   },
  67   "missing_fused": {
  68     "id": 0,
  69     "name": 0,
  70     "releaseYear": 1063,
  71     "developer": 548,
  72     "genres": 62,
  73     "publisher": 28888,
  74     "platform": 410,
  75     "criticScore": 15685,
  76     "userScore": 17325,
  77     "ESRB": 17934,
  78     "series": 22343
  79   },
  80   "multisource_entities": 13461,
  81   "platform_conflicting_clusters": 0
  82 }
  83 {
  84   "native_record_coverage": 74951,
  85   "fused_entities": 36734,
  86   "membership_complete_unique": true,
  87   "candidate_pairs": 1230967,
  88   "scored_pairs_cover_candidates": true,
  89   "accepted_edges": 33666,
  90   "all_edges_within_final_clusters": true,
  91   "all_platforms_coherent": true,
  92   "all_scalar_fused_values_member_supported": true,
  93   "provenance_rows": 299816,
  94   "provenance_member_resolution": true,
  95   "populated_value_schema_checks": "passed; missing values retained rather than fabricated",
  96   "max_cluster_size": 72
  97 }
<<<END FILE work/provisional_model_run.log>>>
<<<FILE work/rebuild_verification.json (20 lines)>>>
   1 {
   2   "fresh_submission_directory": true,
   3   "offline_rebuild_exit_code": 0,
   4   "byte_identical": true,
   5   "files": 11,
   6   "differences": [],
   7   "sha256": {
   8     "blocking/candidates.csv": "1070aae96431097dd267c7d2441bfb64f3993478b9db57456260284f6afb53b6",
   9     "correspondences.csv": "09912e7d63fccf10dd585d66a71775ea4949eb9d644c813e56131d46d9290f3b",
  10     "fused.csv": "54d477b6262ffb63677b144570112a549db857cab530725fa32c59858736df46",
  11     "fusion/provenance.csv": "c025eb852f262b6d631a8db800fa4d4f9d92aae6f56b932a5f7c41cd0a37027b",
  12     "matching/scored_pairs.csv": "a9a936060dd77fbe58f1c8770e231dff85f3c9f516cd48d7fcf50840a5cce78a",
  13     "membership.csv": "236b84bd5999a98bf0c5bf0a86aaaa97d404b653f9be9133148766d20e0c2ae1",
  14     "normalization/dbpedia.csv": "04d234d7646702f38d37a8c188ab4abc27da558335a9fe8d608995f78f07f2f2",
  15     "normalization/metacritic.csv": "bc8a5de79295670f6d41bd5fb5955dfeee2663f83dd02d11b5aac04f77fb4986",
  16     "normalization/sales.csv": "22a0f9b2ae6c02b62a748034c12401ceb4df5fe7954a1ea46e6d97b354d1a2d6",
  17     "report.md": "e1174eeae8af66243cccfc18147d8e4cc9da4ee2934f6ba051477286cbc100d5",
  18     "sm_mapping.csv": "9c8d09bf7d8d437c9cc64defde817b21997b04b0587e22b3cfcebe3055149401"
  19   }
  20 }
<<<END FILE work/rebuild_verification.json>>>
<<<FILE work/rebuild_verification_summary.log (20 lines)>>>
   1 {
   2   "fresh_submission_directory": true,
   3   "offline_rebuild_exit_code": 0,
   4   "byte_identical": true,
   5   "files": 11,
   6   "differences": [],
   7   "sha256": {
   8     "blocking/candidates.csv": "1070aae96431097dd267c7d2441bfb64f3993478b9db57456260284f6afb53b6",
   9     "correspondences.csv": "09912e7d63fccf10dd585d66a71775ea4949eb9d644c813e56131d46d9290f3b",
  10     "fused.csv": "54d477b6262ffb63677b144570112a549db857cab530725fa32c59858736df46",
  11     "fusion/provenance.csv": "c025eb852f262b6d631a8db800fa4d4f9d92aae6f56b932a5f7c41cd0a37027b",
  12     "matching/scored_pairs.csv": "a9a936060dd77fbe58f1c8770e231dff85f3c9f516cd48d7fcf50840a5cce78a",
  13     "membership.csv": "236b84bd5999a98bf0c5bf0a86aaaa97d404b653f9be9133148766d20e0c2ae1",
  14     "normalization/dbpedia.csv": "04d234d7646702f38d37a8c188ab4abc27da558335a9fe8d608995f78f07f2f2",
  15     "normalization/metacritic.csv": "bc8a5de79295670f6d41bd5fb5955dfeee2663f83dd02d11b5aac04f77fb4986",
  16     "normalization/sales.csv": "22a0f9b2ae6c02b62a748034c12401ceb4df5fe7954a1ea46e6d97b354d1a2d6",
  17     "report.md": "e1174eeae8af66243cccfc18147d8e4cc9da4ee2934f6ba051477286cbc100d5",
  18     "sm_mapping.csv": "9c8d09bf7d8d437c9cc64defde817b21997b04b0587e22b3cfcebe3055149401"
  19   }
  20 }
<<<END FILE work/rebuild_verification_summary.log>>>
<<<FILE work/self_check.json (5 lines)>>>
   1 {
   2  "ok": true,
   3  "problems": [],
   4  "warnings": []
   5 }
<<<END FILE work/self_check.json>>>
<<<FILE work/taxonomy_coverage.csv (10 lines)>>>
   1 source,attribute,non_null,canonical,unmapped,canonical_rate
   2 dbpedia,platform,46170,41900,4270,0.907516
   3 dbpedia,genres,46364,40939,5425,0.882991
   4 dbpedia,ESRB,0,0,0,0
   5 metacritic,platform,20494,20494,0,1.0
   6 metacritic,genres,70208,35345,34863,0.503433
   7 metacritic,ESRB,18218,18218,0,1.0
   8 sales,platform,7877,7877,0,1.0
   9 sales,genres,7877,7877,0,1.0
  10 sales,ESRB,7877,7877,0,1.0
<<<END FILE work/taxonomy_coverage.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 35,637,886 bytes; the same bytes as work/rebuild_verification_expected/blocking/candidates.csv (shown once)
submission/correspondences.csv: 1,092,624 bytes; the same bytes as work/rebuild_verification_expected/correspondences.csv (shown once)
submission/fused.csv: 6,738,571 bytes; the same bytes as work/rebuild_verification_expected/fused.csv (shown once)
submission/fusion/provenance.csv: 17,371,329 bytes; the same bytes as work/rebuild_verification_expected/fusion/provenance.csv (shown once)
submission/matching/scored_pairs.csv: 51,641,772 bytes; the same bytes as work/rebuild_verification_expected/matching/scored_pairs.csv (shown once)
submission/membership.csv: 3,433,737 bytes; the same bytes as work/rebuild_verification_expected/membership.csv (shown once)
submission/normalization/dbpedia.csv: 5,675,774 bytes; the same bytes as work/rebuild_verification_expected/normalization/dbpedia.csv (shown once)
submission/normalization/metacritic.csv: 3,295,566 bytes; the same bytes as work/rebuild_verification_expected/normalization/metacritic.csv (shown once)
submission/normalization/sales.csv: 985,492 bytes; the same bytes as work/rebuild_verification_expected/normalization/sales.csv (shown once)
submission/report.md: 13,571 bytes; the same bytes as work/rebuild_verification_expected/report.md (shown once)
work/accepted_review.json: 86,398 bytes; JSON list of 444 items, the first a list
work/adl/runs/metacritic_dbpedia-6ddddfa6d699/faiss_candidates.csv: 36,801,421 bytes; CSV, 572,130 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/metacritic_dbpedia-6ddddfa6d699/prefiltered_left.csv: 3,051,730 bytes; CSV, 19,071 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/adl/runs/metacritic_dbpedia-6ddddfa6d699/prefiltered_left.npy: 19,528,832 bytes; binary (.npy), not opened
work/adl/runs/metacritic_dbpedia-6ddddfa6d699/right_full.npy: 47,698,048 bytes; binary (.npy), not opened
work/adl/runs/metacritic_dbpedia-6ddddfa6d699/right_schema_map.json: 129 bytes; the same bytes as work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_schema_map.json (shown once)
work/adl/runs/sales_dbpedia-03320e64e108/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/metacritic_dbpedia-6ddddfa6d699/entity_definition.txt (shown once)
work/adl/runs/sales_dbpedia-03320e64e108/faiss_candidates.csv: 13,563,031 bytes; CSV, 233,190 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sales_dbpedia-03320e64e108/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sales_dbpedia-03320e64e108/left_schema_map.json: 129 bytes; the same bytes as work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_schema_map.json (shown once)
work/adl/runs/sales_dbpedia-03320e64e108/prefiltered_left.csv: 964,848 bytes; CSV, 7,773 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/adl/runs/sales_dbpedia-03320e64e108/prefiltered_left.npy: 7,959,680 bytes; binary (.npy), not opened
work/adl/runs/sales_dbpedia-03320e64e108/right_full.npy: 47,698,048 bytes; binary (.npy), not opened
work/adl/runs/sales_dbpedia-03320e64e108/right_schema_map.json: 129 bytes; the same bytes as work/adl/runs/metacritic_dbpedia-6ddddfa6d699/left_schema_map.json (shown once)
work/adl/runs/sales_dbpedia-03320e64e108/seed_labels_internal.csv: 9,267 bytes; CSV, 198 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sales_metacritic-8f2e5b0e522f/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/metacritic_dbpedia-6ddddfa6d699/entity_definition.txt (shown once)
work/adl/runs/sales_metacritic-8f2e5b0e522f/faiss_candidates.csv: 14,227,546 bytes; CSV, 235,320 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sales_metacritic-8f2e5b0e522f/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sales_metacritic-8f2e5b0e522f/prefiltered_left.csv: 973,857 bytes; CSV, 7,844 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/adl/runs/sales_metacritic-8f2e5b0e522f/prefiltered_left.npy: 8,032,384 bytes; binary (.npy), not opened
work/adl/runs/sales_metacritic-8f2e5b0e522f/right_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/sales_metacritic-8f2e5b0e522f/right_schema_map.json: 201 bytes; the same bytes as work/adl/runs/sales_metacritic-8f2e5b0e522f/left_schema_map.json (shown once)
work/adl/runs/sales_metacritic-8f2e5b0e522f/seed_labels.csv: 7,370 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sales_metacritic-8f2e5b0e522f/seed_labels_internal.csv: 4,640 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/boundary_review.json: 11,668 bytes; JSON list of 65 items, the first a list
work/candidate_features.npy: 172,349,508 bytes; binary (.npy), not opened
work/candidate_indices.npy: 9,848,664 bytes; binary (.npy), not opened
work/emb/dbpedia.npy: 47,698,048 bytes; binary (.npy), not opened
work/emb/metacritic.npy: 20,985,984 bytes; binary (.npy), not opened
work/emb/sales.npy: 8,066,176 bytes; binary (.npy), not opened
work/embed_dbpedia.log: 4,217 bytes; text, 183 lines
work/final_pair_scores.npz: 11,080,119 bytes; binary (.npz), not opened
work/final_rebuild.log: 2,257 bytes; text, 106 lines
work/label_input/dbpedia.csv: 5,692,514 bytes; CSV, 46,580 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/label_input/metacritic.csv: 3,296,363 bytes; CSV, 20,494 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/label_input/sales.csv: 985,746 bytes; CSV, 7,877 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/labels_train.csv: 461,475 bytes; CSV, 14,982 data rows; header: id1,id2,label
work/labels_val.csv: 4,555 bytes; CSV, 143 data rows; header: id1,id2,label
work/manual_labels.csv: 16,268 bytes; CSV, 513 data rows; header: id1,id2,label
work/matcher.joblib: 6,916,729 bytes; binary (.joblib), not opened
work/matching_aliases.csv: 3,853 bytes; CSV, 118 data rows; header: id1,id2,label
work/model_validation.json: 2,177 bytes; JSON object of 14 keys, the first key "label_sources", values list / number / object / string
work/profile.json: 92,092 bytes; JSON object of 3 keys, the first key "dbpedia", values object
work/rebuild.log: 2,229 bytes; text, 105 lines
work/rebuild_verification.log: 2,257 bytes; the same bytes as work/final_rebuild.log (shown once)
work/rebuild_verification_expected/blocking/candidates.csv: 35,637,886 bytes; CSV, 1,231,067 data rows; header: id1,id2
work/rebuild_verification_expected/correspondences.csv: 1,092,624 bytes; CSV, 27,358 data rows; header: id1,id2,score
work/rebuild_verification_expected/fused.csv: 6,738,571 bytes; CSV, 40,278 data rows; header: _id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/rebuild_verification_expected/fusion/provenance.csv: 17,371,329 bytes; CSV, 321,386 data rows; header: _id,attribute,record_ids
work/rebuild_verification_expected/matching/scored_pairs.csv: 51,641,772 bytes; CSV, 1,231,067 data rows; header: id1,id2,score,decision
work/rebuild_verification_expected/membership.csv: 3,433,737 bytes; CSV, 74,951 data rows; header: record_id,source,cluster_id
work/rebuild_verification_expected/normalization/dbpedia.csv: 5,675,774 bytes; CSV, 46,580 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/rebuild_verification_expected/normalization/metacritic.csv: 3,295,566 bytes; CSV, 20,494 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/rebuild_verification_expected/normalization/sales.csv: 985,492 bytes; CSV, 7,877 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/rebuild_verification_expected/sm_mapping.csv: 963 bytes; the same bytes as submission/sm_mapping.csv (shown once)
work/review_aliases.json: 291,824 bytes; JSON list of 1,569 items, the first a list
work/review_pairs.json: 573,282 bytes; JSON list of 3,139 items, the first a list
work/source_profile.json: 2,291 bytes; JSON object of 3 keys, the first key "dbpedia", values object
work/taxonomy_plan.json: 20,301 bytes; JSON object of 6 keys, the first key "paths", values object / string
work/training.log: 2,772 bytes; text, 90 lines
work/validation_errors.json: 3,729 bytes; JSON list of 12 items, the first an object
work/validation_predictions.csv: 6,431 bytes; CSV, 143 data rows; header: id1,id2,score,label,prediction