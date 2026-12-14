import csv, json, re, unicodedata
from pathlib import Path
from collections import Counter
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'submission'
ATTRS = list(json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties'])
MAP = {
 'dbpedia': {'wiki_ref':'id','title':'name','launch_yr':'releaseYear','studio':'developer','system':'platform','genre':'genres','franchise':'series'},
 'metacritic': {'mc_id':'id','game_title':'name','year_published':'releaseYear','made_by':'developer','console':'platform','genres':'genres','press_rating':'criticScore','player_rating':'userScore','age_rating':'ESRB'},
 'sales': {'rec_id':'id','prod_title':'name','launch_dt':'releaseYear','studio':'developer','dist':'publisher','hw':'platform','genre':'genres','press_score':'criticScore','comm_rating':'userScore','age_classification':'ESRB'}
}
def write_csv(path, fields, rows):
 path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
 tmp = path.with_name(path.name+'.tmp')
 with tmp.open('w', newline='') as f:
  w=csv.DictWriter(f, fieldnames=fields); w.writeheader(); w.writerows(rows)
 tmp.replace(path)
def key(x):
 return re.sub(r'[^a-z0-9]+','',unicodedata.normalize('NFKD',x).encode('ascii','ignore').decode().lower())
def clean(x):
 return re.sub(r'\s+', ' ',unicodedata.normalize('NFC', x)).strip()
PLAT = {}
def pa(canonical, *aliases):
 for a in (canonical,)+aliases: PLAT[key(a)]=canonical
for r in csv.DictReader((ROOT/'task/input/schemamatching/Gaming_Platforms_Taxonomy.csv').open()): pa(r['Platform Name'])
pa('Windows PC','PC','Microsoft Windows','Windows','Personal computer','Windows 95','Windows 98','Windows XP','Windows Vista','Windows 7','Windows 8','Windows 10','IBM PC compatible','IBM PC','Win')
pa('macOS','Mac OS X','MacOS','OS X','Mac OS','Macintosh','Classic Mac OS','Mac')
pa('Linux / SteamOS','Linux','SteamOS')
pa('PlayStation','Playstation','PS','PS1','PSX')
for n in range(2,6): pa(f'PlayStation {n}',f'PS{n}',f'Playstation {n}')
pa('PlayStation Portable (PSP)','Playstation Portable','PSP')
pa('PlayStation Vita','PS Vita','PSV','PSVita')
pa('Nintendo DS','DS','NDS'); pa('Nintendo 3DS','3DS'); pa('Nintendo DSi','DSi')
pa('Nintendo GameCube','GameCube','GC','NGC'); pa('Nintendo Switch','Switch','NS')
pa('Wii U','WiiU'); pa('Xbox One','XOne','Xbone'); pa('Xbox 360','X360','XBox360')
pa('Xbox Series X','Xbox Series X/S','Xbox Series X and Series S','Xbox Series XS')
pa('Sega Dreamcast','Dreamcast','DC'); pa('Sega Genesis / Mega Drive','Sega Genesis','Mega Drive','Sega Mega Drive','Genesis')
pa('Sega Master System','Master System'); pa('Sega Game Gear','Game Gear')
pa('Nintendo Entertainment System (NES)','Nintendo Entertainment System','NES','Famicom','Family Computer','Famicom/Nintendo Entertainment System')
pa('Super Nintendo (SNES)','Super Nintendo','Super Nintendo Entertainment System','SNintendo Entertainment System','Super Famicom','SNES')
pa('Arcade Cabinet','Arcade','Arcade game','Arcade video game','Arcade Game')
pa('iOS (iPhone)','IOS','IOS (Apple)','IPhone','IPhone OS','iOS')
pa('iPadOS (iPad)','IPadOS','IPad','IPad 2'); pa('Android','Android (operating system)')
pa('Google Stadia','Stadia'); pa('Game Boy Advance','GBA'); pa('Game Boy Color','GBC'); pa('Game Boy','GB')
pa('DOS','MS-DOS'); pa('TurboGrafx-16','PC Engine'); pa('PC-98','PC-9801','NEC PC-9801','PC-9800 series')
pa('PC-88','PC-8801','NEC PC-8801'); pa('Sharp X68000','X68000'); pa('Sharp X1','X1 (computer)')
pa('3DO','3DO Interactive Multiplayer'); pa('Sega 32X','32X'); pa('Amiga','AmigaOS')
pa('Neo Geo','Neo Geo (system)'); pa('N-Gage','N-Gage (device)')
pa('Java ME','Java Platform, Micro Edition','J2ME'); pa('Web Browser','Browser game','Web browser')
pa('Apple II','Apple II series'); pa('Famicom Disk System','Family Computer Disk System')
pa('Windows PC','Microsoft Windows 95','Microsoft Windows 98','Microsoft Windows 2000','Windows 2000','Windows 3.1x','IBM Personal Computer')
pa('macOS','Apple Macintosh'); pa('Android','Android (OS)')
pa('Sega Genesis / Mega Drive','Mega Drive/Genesis','Sega Mega Drive/Genesis')
pa('Wii','WiiWare','Wii Virtual Console'); pa('Xbox 360','Xbox Live Arcade')
pa('Nintendo DSi','DSiWare'); pa('New Nintendo 3DS','New 3DS')
pa('Sega CD','Sega Mega-CD','Mega CD'); pa('TurboGrafx-CD','PC Engine CD','PC Engine CD-ROM²')
pa('Mobile phone','Mobile phones','Mobile Phones','Mobile Phone')
pa('Amiga','Commodore Amiga'); pa('FM Towns','FM-Towns'); pa('PC-88','PC-8800 series')
pa('Philips CD-i','CD-i'); pa('Commodore VIC-20','VIC-20')
pa('Windows Phone','Windows Phone 7','Windows Phone 8')
pa('Game & Watch','Game and Watch'); pa('iOS (iPhone)','IPod Touch')
GEN = {}; PARENTS = {}
for r in csv.DictReader((ROOT/'task/input/schemamatching/Video_Game_Genres_Taxonomy.csv').open()):
 for c in ['Genre Name','Subgenre Name','Sub-Subgenre Name']:
  GEN[key(r[c])] = r[c]; PARENTS[r[c]]=r['Genre Name']
def ga(canonical,*aliases):
 for a in (canonical,)+aliases: GEN[key(a)]=canonical
# A non-exhaustive taxonomy: retain supported descriptors rather than force categories.
ga('Role-Playing Game (RPG)','Role-Playing','Role-playing video game','Role-playing game','Roleplaying game','RPG')
ga('Action-Adventure','Action Adventure','Action-adventure game')
ga('Platformer','Platform','Platform game','Platform video game')
ga('Racing','Racing video game','Racing game')
ga('Action','Action game','Action video game'); ga('Adventure','Adventure game','Adventure video game')
ga('Sports','Sports game','Sports video game'); ga('Puzzle','Puzzle game','Puzzle video game','Computer puzzle game')
ga('Strategy','Strategy game','Strategy video game'); ga('Simulation','Simulation game','Simulation video game')
ga('Fighting','Fighting game','Fighting video game','Versus fighting game')
ga('Shooter','Shooter game'); ga('First-Person Shooter (FPS)','First-person shooter')
ga('Third-Person Shooter (TPS)','Third-person shooter')
ga("Shoot 'em Up (Shmup)","Shoot 'em up","Shoot'em up","Shoot-'Em-Up",'Scrolling shooter')
ga("Beat 'em Up / Hack and Slash","Beat 'em up","Beat-'Em-Up",'Hack and slash')
ga('Action RPG','Action role-playing game','Action role-playing video game','Action role-playing')
ga('Tactical RPG','Tactical role-playing game','Tactical role-playing','Strategy role-playing game')
ga('Real-Time Strategy (RTS)','Real-time strategy'); ga('Turn-Based Strategy (TBS)','Turn-based strategy')
ga('Real-Time Tactics (RTT)','Real-time tactics'); ga('Turn-Based Tactics','Turn-based tactics')
ga('MMORPG','Massively multiplayer online role-playing game')
ga('Rhythm / Music','Music video game','Music','Rhythm','Rhythm game')
ga('Party / Social','Party game','Party video game'); ga('Educational','Educational game','Educational video game')
ga('Card & Board','Card game','Board game'); ga('Miscellaneous','Misc')
ga('Life Simulation','Life simulation game'); ga('Social Simulation','Social simulation game')
ga('Business Simulation','Business simulation game'); ga('Construction & Management','Construction and management simulation','Construction and management simulation game')
ga('City Builder','City-building game'); ga('Graphic Adventure','Graphic adventure game')
ga('Point-and-Click','Point-and-click adventure','Point-and-click adventure game')
ga('Visual Novel','Visual novel'); ga('Puzzle Platformer','Puzzle-platform game','Puzzle-platform')
ga('Stealth','Stealth game'); ga('Survival','Survival game'); ga('Horror','Horror game')
ga('Racing Simulation','Sim racing'); ga('Kart Racing','Kart racing game'); ga('Dating Simulation','Dating sim')
def norm_gen(x):
 parts = [clean(p) for p in re.split(r'[,|;]',x) if clean(p)]
 return list(dict.fromkeys(GEN.get(key(p),p) for p in parts))
def normalize():
 mappings=[]; coverage=[]; profiles={}
 for source, mp in MAP.items():
  raw=list(csv.DictReader((ROOT/f'task/input/data/{source}.csv').open()))
  rows=[]
  for r in raw:
   n={a:'' for a in ATTRS}
   for c,a in mp.items(): n[a]=clean(r[c])
   if n['publisher'].casefold() in {'unknown','n/a','null','none'}: n['publisher']=''
   n['platform']=PLAT.get(key(n['platform']),n['platform'])
   n['name']=re.sub(r'\s*\([^)]*\bvideo game\)\s*',' ',n['name'],flags=re.I).strip()
   n['name']=re.sub(r'\s*\(\d{4}\)\s*$','',n['name']).strip()
   suffix=re.search(r'\s*\(([^()]+)\)\s*$',n['name'])
   if suffix and PLAT.get(key(suffix[1]))==n['platform']: n['name']=n['name'][:suffix.start()].strip()
   n['developer']=re.sub(r'\s*\((?:company|video game company|game developer)\)$','',n['developer'])
   # Some extracted studio cells are actually operating systems or consoles.
   if key(n['developer']) in PLAT or n['developer'] in {'BlackBerry','Ouya','OnLive','Symbian','Windows Mobile','Windows Phone'}: n['developer']=''
   n['genres']=json.dumps(norm_gen(n['genres']),ensure_ascii=False) if n['genres'] else ''
   n['ESRB']={'K-A':'E'}.get(n['ESRB'],n['ESRB'])
   if n['ESRB'] not in ['E','E10+','T','M','AO','RP','RP-LM17']: n['ESRB']=''
   for a,maxv in [('criticScore',100),('userScore',10)]:
    if n[a]:
     try:
      v=float(n[a]); n[a]=format(v,'.15g') if 0<=v<=maxv else ''
     except ValueError: n[a]=''
   if n['releaseYear']:
    m=re.match(r'(\d{4})',n['releaseYear']); n['releaseYear']=m[1]+'-01-01' if m and 1960<=int(m[1])<=2024 else ''
   rows.append({'record_id':n['id'],**n})
  write_csv(OUT/f'normalization/{source}.csv',['record_id']+ATTRS,rows)
  label_path=ROOT/f'work/label_input/{source}.csv'
  if not label_path.exists(): write_csv(label_path,['record_id']+ATTRS,rows)
  for c,a in mp.items(): mappings.append(dict(source_dataset=source,source_column=c,target_dataset='games',target_column=a,score='1'))
  profiles[source]={'rows':len(raw),'columns':{c:{'non_null':sum(bool(r[c]) for r in raw),'unique':len(set(r[c] for r in raw))} for c in raw[0]}}
  for a,vocab in [('platform',set(PLAT.values())),('genres',set(GEN.values())),('ESRB',{'E','E10+','T','M','AO','RP','RP-LM17'})]:
   vals=[v for r in rows for v in (json.loads(r[a]) if a=='genres' and r[a] else [r[a]]) if v]
   can=sum(v in vocab for v in vals)
   coverage.append(dict(source=source,attribute=a,non_null=len(vals),canonical=can,unmapped=len(vals)-can,canonical_rate=round(can/len(vals),6) if vals else 0))
 write_csv(OUT/'sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mappings)
 write_csv(ROOT/'work/taxonomy_coverage.csv',list(coverage[0]),coverage)
 (ROOT/'work/source_profile.json').write_text(json.dumps(profiles,indent=2))
 (ROOT/'work/taxonomy_plan.json').write_text(json.dumps({'paths':{'platform':'task/input/schemamatching/Gaming_Platforms_Taxonomy.csv:Platform Name','genres':'task/input/schemamatching/Video_Game_Genres_Taxonomy.csv:Genre Name and specific subgenres','ESRB':'task/input/schemamatching/ESRB_Rating_Taxonomy.csv:Rating Code'},'platform_aliases':PLAT,'genre_aliases':GEN,'ESRB_aliases':{'K-A':'E'},'list_serialization':'JSON arrays; stable deduplication','unmapped_policy':'Preserve non-exhaustive platforms and genres; blank invalid ESRB; do not infer absent attributes.'},indent=2))
 print('Normalized:', {s:p['rows'] for s,p in profiles.items()})
if __name__=='__main__': normalize()
