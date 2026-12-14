The files of workspace/work/ and workspace/submission/ as the run left them (29 files; pylibs/, bin/ and __pycache__/ left out). 9 files follow in full, each line with its number; then one line of facts per other file (20).
<<<FILE work/rebuild.sh (4 lines)>>>
   1 #!/bin/sh
   2 set -eu
   3 ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
   4 exec /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/diagnose.py (16 lines)>>>
   1 import sys,json,csv,collections
   2 from pathlib import Path
   3 sys.path.insert(0,str(Path(__file__).resolve().parent))
   4 import pipeline as p
   5 R=p.load();p.identities(R)
   6 M={r['record_id']:r['cluster_id'] for r in csv.DictReader(open(p.OUT/'membership.csv'))}
   7 from sklearn.feature_extraction.text import TfidfVectorizer
   8 X=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True).fit_transform([r['title'].lower()+' '+r['model'].lower() for r in R]);S=(X@X.T).toarray()
   9 with open(p.ROOT/'work/near_misses.txt','w') as f:
  10  for i,a in enumerate(R):
  11   candidates=[(float(S[i,j]),j) for j,b in enumerate(R) if M[a['id']]!=M[b['id']] and p.compatible(a,b) and a['source']!=b['source']]
  12   if not candidates:continue
  13   sim,j=max(candidates);b=R[j]
  14   if sim<.4:continue
  15   f.write(f"{sim:.3f} score {p.matchscore(a,b,sim):.3f}\n")
  16   for r in [a,b]:f.write(f"{r['id']} | {r['brand']} | {r['_cap']} | {r['chipset_name']} | {r['_family']} | {r['_gpu']} | {r['_ff']} | {','.join(sorted(r['_pns']))} | {r['title']}\n")
<<<END FILE work/diagnose.py>>>
<<<FILE work/identity.py (107 lines)>>>
   1 import re
   2 
   3 def compact(s):return re.sub(r'[^a-z0-9]','',s.lower())
   4 def pnkey(s):
   5  s=s.lower().strip().lstrip('~')
   6  s=re.sub(r'/(ww|am|eu)$','',s)
   7  if s.startswith('mz-'):s=re.sub(r'bw$','b',s)
   8  s=re.sub(r'-wesn$|-eesn$','',s)
   9  s=s.replace('ph-gtx1660s-06g','ph-gtx1660s-o6g')
  10  s=re.sub(r'\s+1\.0$','',s)
  11  return compact(s)
  12 
  13 def family(r):
  14  t=r['product_type'];b=r['brand'];s=(r['title']+' '+r['model']).lower().replace('™','').replace('®','')
  15  c=compact(s)
  16  if t=='GPU':return ''
  17  if t=='SSD':
  18   patterns={
  19    'Samsung':[r'(850|860|870|960|970)\s*(evo\s*(?:plus|\+)?|pro|qvo)',r'(evo|pro|qvo)\s*(850|860|870|960|970)',r'(pm\s*883)',r'(t[57])\s*(touch)?'],
  20    'Kingston':[r'(kc\s*\d{3,4}|a\s*[24]000?|uv\s*500|dc\s*450r|dc\s*500[rm]?)',r'(savage\s*exo)'],
  21    'HyperX':[r'(savage\s*exo)'],
  22    'Crucial':[r'(mx\s*\d{3}|p[125]|x8)',r'(7300\s*pro)'],
  23    'Micron':[r'(1300|5200\s*eco|5300\s*pro|7300\s*pro|p1)'],
  24    'Intel':[r'(p4800x|905p|s45[01]0|s4610|p4510|660p|665p)'],
  25    'ADATA':[r'(sx\s*8200\s*pro|sx\s*6000(?:np)?\s*(?:pro|lite)|s40g|su800|sc680|sd700)',r'(s11\s*pro|s50|s5)'],
  26    'Corsair':[r'(mp\s*510b?|mp\s*600)'],
  27    'Seagate':[r'(ironwolf|firecuda|barracuda)\s*(110|120|510|520|q1|fast|gaming)?',r'(nytro)\s*(xf1230|1351|1551|1000)?',r'(one\s*touch)'],
  28    'Patriot':[r'(vpn100|vp4100|burst)'],
  29    'Western Digital':[r'(sn\s*500|sn\s*550|sn\s*750)',r'(my\s*passport|mypassp\.?)\s*(go)?',r'(blue|green|red|black)'],
  30    'Gigabyte':[r'(aorus)\s*(rgb)?'],
  31    'Silicon Power':[r'(a55|a80|p34a80)'],
  32    'SanDisk':[r'(extreme)\s*(pro)?'],
  33    'Team Group':[r'(l3\s*evo|mp34)'],
  34    'Transcend':[r'(230s?|220s?)'],
  35    'LaCie':[r'(rugged)\s*(ssd)?\s*(pro)?',r'(portable)'],
  36    'Intenso':[r'(high)'], 'PNY':[r'(cs900)']}
  37   for p in patterns.get(b,[]):
  38    m=re.search(p,s)
  39    if m:
  40     f=compact(m[0]);f=f.replace('p34a80','a80').replace('extremepro','extremepro').replace('mypassp','mypassport') if 'mypassport' not in f else f
  41     f=f.replace('sx6000np','sx6000')
  42     if b=='Samsung':
  43      rev=re.fullmatch(r'(evo|pro|qvo)(\d+)',f)
  44      if rev:f=rev[2]+rev[1]
  45     if b=='Transcend':f=f.rstrip('s')
  46     if b=='Western Digital':
  47      if f=='black':f='sn750'
  48      if f=='blue' and 'nvme' in c:f='sn550' if '550' in c else 'sn500'
  49     if b=='Gigabyte' and f=='aorus':f+='gen4' if '4.0' in s or 'gen4' in c else ''
  50     return f
  51   if b=='Gigabyte':return 'nvme' if 'nvme' in s else 'sata'
  52  if t=='HDD':
  53   if b=='ADATA':
  54    m=re.search(r'(hv620s|hd830)',s)
  55    if m:return m[1]
  56   if b=='Maxtor' or 'm3 portable' in s:return 'm3portable'
  57   for p in [r'(ironwolf)\s*(pro)?',r'(skyhawk)\s*(ai)?',r'(exos)\s*(x\s*\d+|[57]e\d+)?',r'(barracuda)\s*(pro)?',r'(firecuda)',r'(constellation)\s*(es\.?\s*[23]?)?',r'(enterprise\s*capacity)',r'(red)\s*(pro|plus)?',r'(purple)',r'(gold)',r'(blue)',r'(black)',r'(green)',r'(my\s*passport)\s*(ultra|go)?',r'(elements)',r'(expansion)\s*(desktop|portable)?',r'(backup\s*plus)\s*(hub|slim|portable)?',r'(one\s*touch)',r'(p300|x300|n300|l200)',r'(rugged)\s*(mini|raid\s*pro)?',r'(canvio)\s*(basics|advance|ready)?',r'(storejet)\s*(\d+)?']:
  58    m=re.search(p,s)
  59    if m:return compact(m[0])
  60  if t=='USB_STICK':
  61   for p in [r'(uv\s*\d+|s102\s*pro|c008)',r'(dt\s*(?:100\s*g3|se9\s*g2|se9|ig4|50|70|80|106|20|mc3|eg2|duo3c|duo3|lpg3|vp30))',r'(data\s*travell?er)\s*(100\s*g3|se9\s*g2|se9|g4|50|70|80|106|20|micro\s*duo\s*3c|duo\s*3c|micro\s*duo|duo\s*3|locker\+?\s*g3|elite\s*g2|vault|privacy\s*vault|micro\s*3\.1|micro)',r'(ultra\s*dual\s*drive\s*go|ultra\s*fit|ultra\s*flair|extreme\s*go|cruzer\s*blade|cruzer\s*glide|cruzer\s*force|ixpand)\s*(?:flash\s*drive\s*)?(go)?',r'(cz\s*(?:430|800|73|48|50|60|71))',r'(bar\s*plus)',r'(u202)',r'(jumpdrive\s*s57)',r'(flash\s*voyager)\s*(slider\s*x1|v2)?',r'(xporter)']:
  62    m=re.search(p,s)
  63    if m:
  64     f=compact(m[0]);f=f.replace('datatraveller','datatraveler').replace('datatraveler','dt')
  65     aliases={'dtg4':'dtig4','dt100':'dt100g3','dtmicroduo3c':'dtduo3c','dtduo3c':'dtduo3c','dtmicroduo':'dtduo3','dtduo3':'dtduo3','dtlockerg3':'dtlpg3','dteliteg2':'dteg2','dtvault':'dtvp30','dtprivacyvault':'dtvp30','dtmicro31':'dtmc3','dtmicro':'dtmc3','cz430':'ultrafit','cz800':'extremego','cz73':'ultraflair','cz48':'ultra','cz50':'cruzerblade','cz60':'cruzerglide','cz71':'cruzerforce','ixpandflashdrive':'ixpand','ixpandflashdrivego':'ixpandgo'}
  66     return aliases.get(f,f)
  67   if 'ultra' in s:return 'ultra'
  68  return ''
  69 
  70 def gpu_features(r):
  71  s=(r['title']+' '+r['model']+' '+r['model_number']).lower().replace('™','').replace('®','');c=compact(s);b=r['brand']
  72  # Product names and explicit part numbers distinguish board, cooler and clock variants.
  73  tokens=[]
  74  groups={
  75  'ASUS': [('strix',['strix']),('dual',['dual']),('phoenix',['phoenix','phgt']),('tuf3',['tuf3']),('tuf',['tuf']),('turbo',['turbo'])],
  76  'Gigabyte':[('aoruswater',['aorusxtremewater','aoruswater','aoruswb']),('aorus',['aorus']),('gaming',['gaming']),('windforce',['windforce','wf2','wf3']),('eagle',['eagle']),('turbo',['turbo']),('itx',['itx','miniitx','ixoc']),('lowprofile',['lowprofile','4gl','2gl']),('silent',['silent','sl2gl'])],
  77  'MSI':[('gamingxtrio',['gamingxtrio']),('gamingx',['gamingx']),('gaming',['gaming']),('mech',['mech']),('evoke',['evoke']),('ventusxs',['ventusxs']),('ventus',['ventus']),('armor',['armor']),('aeroitx',['aeroitx']),('aero',['aero']),('4gt',['4gt']),('lp',['lowprofile','lpoc','lp'])],
  78  'Zotac':[('amp',['amp']),('twinfan',['twinfan']),('min i',['mini']),('triplefan',['triplefan'])],
  79  'EVGA':[('ftw3ultra',['ftw3ultra']),('ftw3',['ftw3']),('xcultra',['xcultra']),('xcblack',['xcblack']),('xc',['xc']),('scultra',['scultra']),('sc',['1030sc','scgaming']),('black',['black'])],
  80  'Sapphire':[('nitro',['nitro']),('pulse',['pulse'])],
  81  'Palit':[('gamerock',['gamerock']),('gamingpro',['gamingpro']),('dual',['dual']),('stormx',['stormx']),('jetstream',['jetstream'])],
  82  'PowerColor':[('reddragon',['reddragon']),('reddevil',['reddevil'])],
  83  'XFX':[('fatboy',['fatboy']),('gtsxxx',['gtsxxx','gtsxx']),('rsxxx',['rsxxx'])],
  84  'PNY':[('xlr8',['xlr8']),('dvi',['dvi'])],
  85  }
  86  line=''
  87  for name,terms in groups.get(b,[]):
  88   if any(x in c for x in terms):line=name;break
  89  edition=''
  90  if b=='ASUS':
  91   if 'advanced' in s or re.search(r'[- ]a\d+g',s):edition='advanced'
  92   elif re.search(r'\boc\b|overclock|[- ]o\d+g|boost',s):edition='oc'
  93   else:edition='base'
  94  elif b in ['Gigabyte','MSI','Zotac','Palit','EVGA']:
  95   edition='oc' if re.search(r'\boc\b|overclock|gamingoc|wf[23]oc|ixoc|\doc',s) else 'base'
  96  if b=='ASUS' and line=='phoenix':line='ph'
  97  flags=[]
  98  if b=='ASUS':
  99   for name in ['evo','v2','csm']:
 100    if name in c:flags.append(name)
 101   if re.search(r'\b4h\b|4\s*(?:x\s*)?hdmi',s):flags.append('4h')
 102  if b=='Sapphire' and re.search(r'\bse\b|special edition',s):flags.append('se')
 103  if b=='Gigabyte' and 'water' in s:
 104   line='aoruswater';flags.append('wb' if re.search(r'\bwb\b|waterblock',s) else 'water')
 105  if b=='Gigabyte' and 'mini' in s and not line:line='itx'
 106  if b=='Zotac' and 'extreme' in s:flags.append('extreme')
 107  return line,edition,','.join(flags)
<<<END FILE work/identity.py>>>
<<<FILE work/pipeline.py (425 lines)>>>
   1 #!/usr/bin/env python3
   2 import csv, json, re, math, os, html, unicodedata, itertools
   3 from pathlib import Path
   4 from collections import Counter, defaultdict
   5 import sys
   6 sys.path.insert(0,str(Path(__file__).resolve().parent))
   7 from identity import family, gpu_features, pnkey
   8 import numpy as np
   9 from sklearn.feature_extraction.text import TfidfVectorizer
  10 from sklearn.metrics.pairwise import cosine_similarity
  11 
  12 ROOT = Path(__file__).resolve().parents[1]
  13 OUT = ROOT/'submission'
  14 ATTRS = list(json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties'])
  15 SOURCES = {
  16 'dataset_1': 'id manufacturer product_name product_description list_price currency_code product_url model_name manufacturer_part_number category gpu_chipset video_memory_gb capacity_gb sequential_read_mb_s sequential_write_mb_s bus_standard interface width_millimeters length_millimeters height_millimeters weight_grams connector memory_technology colour form_factor'.split(),
  17 'dataset_2': 'id brandName name descriptionText priceAmount currency productUrl modelName mpn productCategory chipset vramGb capacityGb readSpeedMbps writeSpeedMbps busType interfaceType widthMm depthMm heightMm weightG connectionType memoryType color formFactor'.split(),
  18 'dataset_3': 'id Brand ProductTitle Details Price Currency Link Model PartNo Type Chipset MemorySizeGB CapacityGB ReadMBs WriteMBs Bus Interface WidthMM LengthMM HeightMM WeightG Connector MemoryType Colour FormFactor'.split(),
  19 'dataset_4': 'id mfr name desc amt cur link mdl pn cat chip vram cap_gb rd_mbs wr_mbs bus iface w_mm l_mm h_mm wt_g conn mem clr ff'.split()}
  20 
  21 def write_csv(name, fields, rows):
  22  p=OUT/name; p.parent.mkdir(parents=True,exist_ok=True)
  23  tmp=p.with_suffix(p.suffix+'.tmp')
  24  with tmp.open('w',newline='') as f:
  25   w=csv.writer(f); w.writerow(fields); w.writerows(rows)
  26  tmp.replace(p)
  27 
  28 def clean(v):
  29  if v is None: return ''
  30  return re.sub(r'\s+', ' ', html.unescape(str(v))).strip()
  31 def key(v): return re.sub('[^a-z0-9]','',str(v).lower())
  32 def num(v):
  33  try:return float(v)
  34  except:return None
  35 def fmt(v):
  36  if v is None:return ''
  37  return format(round(float(v),4),'.10g')
  38 
  39 BRANDS={}
  40 for canonical, aliases in {
  41 'Western Digital':['wd','wdblack','wd western digital','western digital corporation'],
  42 'HP':['hewlett packard','hewlett-packard','hewlett packard hp'],
  43 'HPE':['hewlett packard enterprise','hp enterprise','midline'],
  44 'Kingston':['kingston technology','kingston digital'],
  45 'ADATA':['a-data','adata xpg','xpg'],
  46 'Patriot':['patriot memory'], 'Sapphire':['sapphire technology'],
  47 'Gigabyte':['aorus'], 'ASUS':['rog strix'],
  48 'Seagate':['barracuda','firecuda','ironwolf','exos','hikvision seagate','maxtor/seagate'],
  49 'Zotac':['zotac gaming'], 'LaCie':['la cie','seagate lacie'],
  50 'Team Group':['team','teamgroup'], 'Dell':['dell equallogic'],
  51 'Intel':['intel®']}.items():
  52  for a in [canonical]+aliases:BRANDS[key(a)]=canonical
  53 for b in ['Samsung','ASUS','MSI','PNY','Zotac','SanDisk','Seagate','Crucial','Toshiba','Corsair','EVGA','AMD','NVIDIA','XFX','PowerColor','ASRock','Palit','Inno3D','Transcend','Silicon Power','Fujitsu','Lenovo','Micron','LaCie','Sabrent','Intenso','Lexar','HyperX','Maxtor']:
  54  BRANDS[key(b)]=b
  55 
  56 def brand(v,title):
  57  b=BRANDS.get(key(v),clean(v))
  58  if not b:
  59   for a in sorted(BRANDS,key=len,reverse=True):
  60    if len(a)>2 and re.search(r'\b'+re.escape(a)+r'\b',re.sub(r'[^a-z0-9 ]','',title[:70].lower())):return BRANDS[a]
  61  return b
  62 
  63 def chipset(s):
  64  s=clean(s).replace('®','').replace('™','')
  65  m=re.search(r'\b(RTX|GTX|GT)\s*(\d{3,4})\s*(TI|SUPER|S\b)?',s,re.I)
  66  if m:return 'GeForce '+m[1].upper()+' '+m[2]+(' '+('SUPER' if m[3].upper()=='S' else m[3].upper()) if m[3] else '')
  67  m=re.search(r'RX\s*(Vega\s*)?(\d{2,4})\s*(XT)?',s,re.I)
  68  if m:return 'Radeon RX '+('Vega ' if m[1] else '')+m[2]+(' XT' if m[3] else '')
  69  m=re.search(r'WX\s*(\d+)',s,re.I)
  70  if m:return 'Radeon Pro WX '+m[1]
  71  m=re.search(r'Quadro\s*(RTX\s*)?([PGV]+\s*\d+|\d+)',s,re.I)
  72  if m:return 'Quadro '+('RTX ' if m[1] else '')+m[2].replace(' ','').upper()
  73  return s
  74 
  75 def bus(s):
  76  s=clean(s); l=s.lower().replace('×','x')
  77  if not s:return ''
  78  if 'pci' in l or re.fullmatch(r'gen\.?\s*[34]',l):
  79   g=re.search(r'([1-5])\s*\.\s*([0-9o])',l) or re.search(r'(?:gen\.?\s*|g)([1-5])',l)
  80   x=re.search(r'x\s*(16|8|4|2|1)\b',l) or re.search(r'\b(16|8|4|2|1)\s*x\b',l)
  81   return 'PCIe'+(' '+g[1]+'.'+(g[2].replace('o','0') if g.lastindex>1 else '0') if g else '')+(' x'+x[1] if x else '')
  82  if 'sata' in l or 'serial ata' in l or 's-ata' in l:
  83   if re.search(r'iii|600|6\s*(?:\.?0)?\s*g|sata\s*[- ]?3|ata\s*3|rev\s*3|gen\s*3',l):return 'SATA 6Gb/s'
  84   if re.search(r'ii|300|3\s*(?:\.0)?\s*g',l):return 'SATA 3Gb/s'
  85   if '1.5' in l or re.search(r'\bi\b|sata\s*1',l):return 'SATA 1.5Gb/s'
  86   return 'SATA'
  87  if 'sas' in l or 'attached scsi' in l:
  88   g=re.search(r'(12|6|3)(?:\.0)?\s*g',l)
  89   return 'SAS'+(' '+g[1]+'Gb/s' if g else '')
  90  if 'usb' in l or l=='3.0 (3.1 gen 1)':
  91   if re.search(r'gen\.?\s*2\s*x\s*2',l):return 'USB 3.2 Gen 2x2'
  92   if re.search(r'gen\.?\s*2|g2\b',l):return 'USB 3.1 Gen 2'
  93   if '3.0' in l or re.search(r'gen\s*1|usb\s*3\b',l) and not re.search(r'3\.[12]',l):return 'USB 3.0'
  94   if re.search(r'gen\s*1',l):return 'USB 3.0'
  95   g=re.search(r'(\d\.\d)',l)
  96   return 'USB'+(' '+g[1] if g else '')
  97  return s
  98 
  99 def interface(s):
 100  s=clean(s);l=s.lower()
 101  if 'msata' in l:return 'mSATA'
 102  if 'sata' in l or 'serial ata' in l or 'série ata' in l:return 'SATA'
 103  if 'sas' in l or 'attached scsi' in l:return 'SAS'
 104  if 'nvme' in l:
 105   m=re.search(r'1\.[0-9]',l);return 'NVMe'+(' '+m[0] if m else '')
 106  if 'pci' in l:return 'PCIe'
 107  if l in ['m.2','u.2']:return s.upper()
 108  if re.search('type.?c|usb.?c|tip c',l):return 'USB Type-C'
 109  if re.search('type.?a|usb.?a|tipo a',l):return 'USB Type-A'
 110  if re.search('micro.?[ub]|micro b',l):return 'Micro USB'
 111  if 'lightning' in l:return 'Lightning'
 112  if 'usb' in l:return 'USB'
 113  return s
 114 
 115 def form(s):
 116  s=clean(s);l=s.lower().replace(',','.');k=key(l)
 117  if 'msata' in k:return 'mSATA'
 118  if 'm2' in k or k in ['2280','22x80mm']:
 119   return 'M.2 2280' if any(x in k for x in ['2280','22x80']) else 'M.2'
 120  if '2.5' in l or k=='sff':return '2.5-inch'
 121  if '3.5' in l or k=='lff' or '3 5' in l:return '3.5-inch'
 122  if 'lowprofile' in k:return 'Low Profile'
 123  if 'external' in k or 'portable' in k:return 'External'
 124  if 'atx' in k:return 'ATX'
 125  if 'singleslot' in k:return 'Single Slot'
 126  if 'dualslot' in k:return 'Dual Slot'
 127  return s
 128 
 129 def connector(s):
 130  s=clean(s);l=s.lower();f=form(s)
 131  if f in ['2.5-inch','3.5-inch']:
 132   return f+(' SAS' if 'sas' in l else ' SATA' if 'sata' in l else '')
 133  if 'm2' in key(s):return 'M.2'
 134  if 'msata' in l:return 'mSATA'
 135  if 'u.2' in l:return 'U.2'
 136  if 'usb' in l or 'type' in l:return interface(s)
 137  return s
 138 
 139 COLORS={'black':['negru','zwart','dyb sort','sort','musta','svart','noir','blk','nero','czarny','siyah','si̇yah','black-on-black'], 'white':['blanco','alb','bianco','blanc'], 'blue':['albastru','blauw','blå','bl.'], 'silver':['zilver','argintiu','argento','silver colour'], 'red':['rosu','rood','rød'], 'orange':['portocaliu'], 'yellow':['galben'], 'green':['verde'], 'gray':['grey']}
 140 def color(s):
 141  l=clean(s).lower()
 142  for c,aa in COLORS.items():
 143   for a in sorted(aa,key=len,reverse=True):l=re.sub(r'(?<!\w)'+re.escape(a)+r'(?!\w)',c,l)
 144  l=l.replace('titan grey','titanium gray').replace('titan gray','titanium gray').replace('titanium grey','titanium gray').replace('colbolt','cobalt').replace('chromium-grey','chromium gray')
 145  l=re.sub(r'\s*(?:\+|/|,|\band\b)\s*','/',l)
 146  if '/' in l:
 147   l='/'.join(sorted(set(l.split('/'))))
 148  return l.title()
 149 
 150 def numeric(v,a,text,title):
 151  n=num(v)
 152  if n is None:return ''
 153  if a in ['storage_gb','vram_gb']:
 154   matches=list(re.finditer(r'(?<![\d.])(\d+(?:[.,]\d+)?)\s*(TB|GB|MB|To|Go)\b',title,re.I))
 155   for m in matches:
 156    x=float(m[1].replace(',','.'));u=m[2].lower()
 157    if abs(x-n)<0.001:
 158     if u in ['tb','to']:n*=1000
 159     elif u=='mb':n/=1024
 160     break
 161   else:
 162    if a=='storage_gb' and n<16 and re.search(r'\b'+re.escape(fmt(n))+r'\s*(?:TB|To)\b',text,re.I):n*=1000
 163    if a=='vram_gb' and n>=1024:n/=1024
 164  elif a in ['width_mm','length_mm','height_mm','weight_g']:
 165   # Use an explicit unit attached to this measurement, never a unit from a different spec.
 166   pattern=r'(?<![\d.])'+re.escape(fmt(n))+r'\s*(kg|grams?|g\b|lbs?\b|pounds?|oz\b|cm\b|mm\b|inches\b|inch\b|in\b|[”″"])'
 167   units=re.findall(pattern,text,re.I)
 168   if not units and a!='weight_g':
 169    for triplet in re.finditer(r'(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*(mm|cm|inches|inch|in\b|[”″"])',text,re.I):
 170     if any(abs(float(triplet[k])-n)<.0001 for k in [1,2,3]):units.append(triplet[4]);break
 171   if units:
 172    u=units[0].lower()
 173    factor={'kg':1000,'lb':453.59237,'lbs':453.59237,'pound':453.59237,'pounds':453.59237,'oz':28.349523,'cm':10,'inches':25.4,'inch':25.4,'in':25.4,'"':25.4,'”':25.4,'″':25.4}.get(u,1)
 174    if (a=='weight_g' and u in ['kg','lb','lbs','pound','pounds','oz']) or (a!='weight_g' and u in ['cm','in','inch','inches','"','”','″']):n*=factor
 175   elif a=='weight_g' and n<3 and 'kg' in text.lower():n*=1000
 176  return fmt(n)
 177 
 178 def normalize(raw,source):
 179  r={a:clean(raw.get(k)) for a,k in zip(ATTRS,SOURCES[source])}
 180  text=r['title']+' '+r['description']
 181  r['brand']=brand(r['brand'],r['title'])
 182  for a in ['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']:
 183   if a=='price':
 184    s=r[a]
 185    try:r[a]=fmt(float(s))
 186    except:
 187     s=re.sub(r'[^\d,.\-]','',s)
 188     if ',' in s and '.' in s:s=s.replace(',','') if s.rfind('.')>s.rfind(',') else s.replace('.','').replace(',','.')
 189     elif ',' in s:s=s.replace(',','.') if len(s.split(',')[-1]) in [1,2] else s.replace(',','')
 190     r[a]=fmt(num(s))
 191   else:r[a]=numeric(r[a],a,text,r['title'])
 192  r['chipset_name']=chipset(r['chipset_name'])
 193  r['bus_type']=bus(r['bus_type']);r['interface_type']=interface(r['interface_type'])
 194  r['storage_connection_type']=connector(r['storage_connection_type']);r['form_factor']=form(r['form_factor'])
 195  r['memory_type']=r['memory_type'].upper().replace('GDRR','GDDR').replace('GDDR ','GDDR').replace('™','')
 196  if r['product_type']=='GPU':
 197   m=re.search(r'(GDDR[3-7]X?|HBM[123]E?|LPDDR[345]X?|DDR[3456])',r['memory_type'])
 198   if m:r['memory_type']=m[1]
 199   if r['memory_type'] in ['DDR5','DDR6']:r['memory_type']='G'+r['memory_type']
 200   if r['memory_type'].startswith('HBM'):r['memory_type']=r['memory_type'].replace('E','e')
 201  r['color']=color(r['color'])
 202  for a in ['model','model_number']:r[a]=r[a].replace('™','').replace('®','').strip()
 203  r['source']=source
 204  return r
 205 
 206 def load():
 207  rows=[];mapping=[]
 208  for s,keys in SOURCES.items():
 209   raw=json.loads((ROOT/'task/input/data'/f'{s}.json').read_text())
 210   for a,k in zip(ATTRS,keys):mapping.append([s,k,'hardware_product',a,1])
 211   normalized=[normalize(r,s) for r in raw]
 212   write_csv(f'normalization/{s}.csv',['record_id']+ATTRS,([r['id']]+[r[a] for a in ATTRS] for r in normalized))
 213   rows.extend(normalized)
 214  write_csv('sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 215  return rows
 216 
 217 def identities(rows):
 218  # The supplied structured extraction is sparse. Infer identifying evidence from original text.
 219  known=defaultdict(set)
 220  for r in rows:
 221   p=pnkey(r['model_number'])
 222   if len(p)>=7 and any(c.isdigit() for c in p):known[r['brand']].add(p)
 223  for r in rows:
 224   s=r['title']+' '+r['description']; title=r['title'].lower();c=key(s)
 225   if not r['product_type']:
 226    r['product_type']='USB_STICK' if re.search('flash|usb|pen drive',title) else 'SSD' if re.search('ssd|solid|a400',title) else ''
 227   if not r['brand']:
 228    guesses=[('Samsung',r'\b(?:8[567]0|9[67]0)\s*(?:evo|pro|qvo)|\bt[57]\b|mz-|mu-p'),('Kingston',r'\b(?:kc[26]000|kc600|kc2500|dc[45]00[rm]|dc450r|a2000)\b'),('Western Digital',r'\bmy\s*passport|\bred sa500|\bwd[0-9]|\bwds[0-9]'),('Seagate',r'\b(?:st[0-9]|firecuda|ironwolf|nytro)'),('Intel',r'\bdc [sp][0-9]|ssds'),('ADATA',r'sx6000|sx8200|s102 pro'),('ASUS',r'gt710-sl|ph-gtx'),('MSI',r'\bventus|gaming x|4gt oc'),('EVGA',r'xc black|xcblack|1030 sc'),('Gigabyte',r'\bd5 4g|\boc 4g|1030 low profile 2g|2080ti gaming oc'),('AMD',r'radeon pro wx')]
 229    for b,p in guesses:
 230     if re.search(p,s,re.I):r['brand']=b;break
 231   if r['brand']=='SG':r['brand']='Seagate'
 232   if r['brand']=='华硕':r['brand']='ASUS'
 233   if r['brand']=='Radeon':r['brand']='AMD'
 234   if not r['chipset_name'] and r['product_type']=='GPU':r['chipset_name']=chipset(r['title'])
 235   elif r['product_type']=='GPU':
 236    ch=chipset(r['title'])
 237    if re.search(r'\d',ch) and len(ch)<40:r['chipset_name']=ch
 238   if r['product_type'] in ['GPU','SSD','HDD','USB_STICK']:
 239    attr='vram_gb' if r['product_type']=='GPU' else 'storage_gb'
 240    if not r[attr]:
 241     capacities=[]
 242     for m in re.finditer(r'(?<![\d.])(\d+(?:[.,]\d+)?)\s*(TB|GB)\b',r['title'],re.I):
 243      n=float(m[1].replace(',','.'))*(1000 if m[2].lower()=='tb' else 1)
 244      if not (r['product_type']=='HDD' and n<72):capacities.append(fmt(n))
 245     if len(set(capacities))==1:r[attr]=capacities[0]
 246   if not r['brand']:
 247    if re.search(r'm3 portable',title):r['brand']='Maxtor'
 248    elif 'enterprise capacity' in title or 'enterprise performance' in title or 'archive hdd' in title:r['brand']='Seagate'
 249    elif 'nhp' in title:r['brand']='HPE'
 250   r['_family']=family(r);r['_gpu']=gpu_features(r)
 251   r['_cap']=r['vram_gb'] if r['product_type']=='GPU' else r['storage_gb']
 252   r['_pns']=set()
 253   p=pnkey(r['model_number'])
 254   if p and len(p)>=6:r['_pns'].add(p)
 255   # Exact catalog keys in listing text; don't cross manufacturer boundaries.
 256   for p in known[r['brand']]:
 257    if p in c:r['_pns'].add(p)
 258   # A longer explicit part code supersedes its prefix (e.g. EVO versus EVO-V2).
 259   r['_pns']={p for p in r['_pns'] if not any(p!=q and q.startswith(p) and len(q)-len(p)<8 for q in r['_pns'])}
 260   if '|' in r['model_number']:
 261    r['_pns'].discard(pnkey(r['model_number']))
 262    r['_pns'].update(pnkey(x) for x in r['model_number'].split('|'))
 263   # Important HDD/SSD product codes frequently appear only in the URL or title.
 264   z=r['title']+' '+r['url']
 265   for pat in [r'\bST\d{3,7}[A-Z]{2}\d{3,4}[A-Z]?\b',r'\bWD\d{2,4}[A-Z]{3,4}\b',r'\bWDS\d{3}[A-Z]\d[A-Z]\d[A-Z]\b',r'\b\d{6}-B21\b',r'\bHDW[A-Z0-9]{6,12}\b',r'\bMG\d{2}[A-Z]{3}\d{2,3}[A-Z]{1,2}\b']:
 266    for m in re.findall(pat,z,re.I):r['_pns'].add(pnkey(m))
 267   r['_ff']=r['form_factor']
 268   if not r['_ff']:
 269    ff=re.search(r'\b([23][.,]5)\s*(?:in|inch|["”]|\x27\x27)',r['title'],re.I)
 270    if ff:r['_ff']=ff[1].replace(',','.')+'-inch'
 271    elif re.search(r'\bm[.]?2\b',title):r['_ff']='M.2'
 272   r['_color']=r['color']
 273   if not r['_color'] and r['product_type'] in ['USB_STICK','SSD']:
 274    m=re.search(r'\b(black|blue|red|silver|white|gold|gray|grey|orange|yellow|purple)\b',title)
 275    if m and ('passport' in title or 'portable' in title or r['product_type']=='USB_STICK'):r['_color']=color(m[1])
 276   r['_text']=key(r['title'])
 277   r['_protocol']='SAS' if re.search(r'\bsas\b',r['title'],re.I) else 'SATA' if re.search(r'sata|serial ata',r['title'],re.I) else ''
 278   rpm=re.search(r'(15000|10000|7200|5900|5700|5400)\s*rpm|\b(15|10|7[.,]2|5[.,]4)\s*k\b',r['title'],re.I)
 279   r['_rpm']=str(int(float((rpm[1] or rpm[2]).replace(',','.'))*(1000 if rpm[2] else 1))) if rpm else ''
 280   if r['product_type']=='SSD' and r['brand']=='Gigabyte' and r['_family']=='aorus' and (r['read_speed_mb_s'] and float(r['read_speed_mb_s'])>=4500 or 'gpasm2ne6' in c):r['_family']='aorusgen4'
 281 
 282 
 283 def compatible(a,b):
 284  if a['product_type'] and b['product_type'] and a['product_type']!=b['product_type']:return False
 285  if a['brand'] and b['brand'] and a['brand']!=b['brand']:
 286   if {a['brand'],b['brand']} not in [{'HP','HPE'},{'Kingston','HyperX'},{'Crucial','Micron'}]:return False
 287  for f in ['_cap']:
 288   if a[f] and b[f] and a[f]!=b[f]:
 289    x,y=float(a[f]),float(b[f])
 290    if abs(x-y)/max(x,y)>.025:return False
 291  return True
 292 
 293 def matchscore(a,b,sim):
 294  if not compatible(a,b):return 0.001
 295  typ=a['product_type'] or b['product_type']
 296  pa,pb=a['_pns'],b['_pns'];both=bool(pa and pb); same=bool(pa&pb)
 297  fa,fb=a['_family'],b['_family']
 298  if same:return .998
 299  if a['_text']==b['_text']:return .997
 300  if a['url'] and a['url']==b['url']:return .997
 301  cap=bool(a['_cap'] and b['_cap'] and abs(float(a['_cap'])-float(b['_cap']))/max(float(a['_cap']),float(b['_cap']))<=.025)
 302  mod=bool(a['model'] and key(a['model'])==key(b['model']))
 303  if typ=='GPU':
 304   ca,cb=key(a['chipset_name']),key(b['chipset_name'])
 305   if ca and cb and ca!=cb:return .005
 306   ga,gb=a['_gpu'],b['_gpu']
 307   if ga[0] and gb[0] and ga[0]!=gb[0]:return .01
 308   if ga[1]!=gb[1]:return .03
 309   if ga[2]!=gb[2]:return .06
 310   if a['memory_type'] and b['memory_type'] and a['memory_type']!=b['memory_type']:return .04
 311   if both:
 312    numeric_a=all(p.startswith('90yv') or p.startswith('912v') for p in pa)
 313    numeric_b=all(p.startswith('90yv') or p.startswith('912v') for p in pb)
 314    if numeric_a==numeric_b:return .20+.2*sim
 315   if ca==cb and ca and (cap or (not a['_cap'] or not b['_cap']) and sim>.65):
 316    if ga[0] and ga[0]==gb[0]:return .94+.05*sim
 317    if a['brand'] in ['AMD','NVIDIA'] and mod:return .96
 318    if sim>.73 or mod:return .90+.09*sim
 319   return .3+.5*sim
 320  if both:return .05+.2*sim
 321  if typ=='HDD':
 322   for feature in ['_protocol','_rpm']:
 323    if a[feature] and b[feature] and a[feature]!=b[feature]:return .03
 324  if fa and fb and fa!=fb:return .04+.15*sim
 325  if a['_ff'] and b['_ff'] and a['_ff']!=b['_ff']:
 326   if not (a['_ff'].startswith('M.2') and b['_ff'].startswith('M.2')):return .05
 327  if typ=='USB_STICK' or (typ in ['HDD','SSD'] and any(x in fa for x in ['passport','portable','t5','t7','expansion','backupplus','rugged'])):
 328   if a['_color'] and b['_color'] and a['_color']!=b['_color']:return .08
 329  if fa and fa==fb and cap:
 330   if typ=='HDD':
 331    # Mechanical disk generations can share family/capacity; require good title evidence.
 332    if sim>.64 or mod and sim>.48:return .92+.06*sim
 333   elif typ=='SSD':return .95+.04*sim
 334   elif typ=='USB_STICK':return .95+.04*sim
 335  if mod and cap and sim>.40:return .92+.06*sim
 336  if sim>.86 and (cap or not a['_cap'] or not b['_cap']):return .91+.08*sim
 337  return .2+.6*sim
 338 
 339 
 340 def integrate(rows):
 341  identities(rows)
 342  for source in SOURCES:
 343   write_csv(f'normalization/{source}.csv',['record_id']+ATTRS,([r['id']]+[r[a] for a in ATTRS] for r in rows if r['source']==source))
 344  n=len(rows)
 345  titles=[r['title'].lower()+' '+r['model'].lower() for r in rows]
 346  vect=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True)
 347  X=vect.fit_transform(titles);sims=(X@X.T).toarray()
 348  pairs=set()
 349  blocks=defaultdict(list)
 350  for i,r in enumerate(rows):
 351   blocks[(r['product_type'],r['brand'])].append(i)
 352   for p in r['_pns']:blocks[('pn',p)].append(i)
 353  for block in blocks.values():
 354   for i,j in itertools.combinations(block,2):
 355    if rows[i]['source']!=rows[j]['source']:pairs.add((min(i,j),max(i,j)))
 356  # Text nearest-neighbor pass recovers missing/mis-extracted manufacturer/category.
 357  for i in range(n):
 358   for j in np.argsort(sims[i])[-41:]:
 359    j=int(j)
 360    if i!=j and rows[i]['source']!=rows[j]['source']:pairs.add((min(i,j),max(i,j)))
 361  pairs=sorted(pairs)
 362  write_csv('blocking/candidates.csv',['id1','id2'],([rows[i]['id'],rows[j]['id']] for i,j in pairs))
 363  scored=[(i,j,matchscore(rows[i],rows[j],float(sims[i,j]))) for i,j in pairs]
 364  threshold=.92
 365  write_csv('matching/scored_pairs.csv',['id1','id2','score','decision'],([rows[i]['id'],rows[j]['id'],f'{s:.6f}',int(s>=threshold)] for i,j,s in scored))
 366  parent=list(range(n));members={i:[i] for i in range(n)}
 367  def find(i):
 368   while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 369   return i
 370  edges=[]
 371  # Complete-link compatibility prevents bridging separate model codes/configurations.
 372  for i,j,s in sorted(scored,key=lambda x:(-x[2],x[0],x[1])):
 373   if s<threshold:break
 374   u,v=find(i),find(j)
 375   if u==v:edges.append((i,j,s));continue
 376   ok=True
 377   for x in members[u]:
 378    for y in members[v]:
 379     if matchscore(rows[x],rows[y],float(sims[x,y]))<.90:
 380      ok=False;break
 381    if not ok:break
 382   if not ok:continue
 383   parent[v]=u;members[u]+=members.pop(v);edges.append((i,j,s))
 384  write_csv('correspondences.csv',['id1','id2','score'],([rows[i]['id'],rows[j]['id'],f'{s:.6f}'] for i,j,s in edges))
 385  clusters=sorted(members.values(),key=lambda m:min(rows[i]['id'] for i in m))
 386  membership=[];fused=[];prov=[]
 387  for m in clusters:
 388   cid='product_'+str(min(int(rows[i]['id']) for i in m))
 389   for i in m:membership.append([rows[i]['id'],rows[i]['source'],cid])
 390   values={}
 391   for a in ATTRS:
 392    present=[rows[i][a] for i in m if rows[i][a]]
 393    if a=='id':values[a]=cid;continue
 394    if not present:values[a]='';continue
 395    if a in ['title','description','url','price','priceCurrency']:
 396     if a in ['title','description']:val=max(present,key=len)
 397     else:val=present[0]
 398    else:
 399     counts=Counter(v.lower() for v in present)
 400     best=max(counts,key=lambda v:(counts[v],-next(k for k,w in enumerate(present) if w.lower()==v)))
 401     val=next(v for v in present if v.lower()==best)
 402    values[a]=val
 403    prov.append([cid,a,'|'.join(rows[i]['id'] for i in m if rows[i][a]==val)])
 404   fused.append([cid]+[values[a] for a in ATTRS])
 405  write_csv('membership.csv',['record_id','source','cluster_id'],membership)
 406  write_csv('fused.csv',['_id']+ATTRS,fused)
 407  write_csv('fusion/provenance.csv',['_id','attribute','record_ids'],prov)
 408  stats={'records':n,'candidates':len(pairs),'pairwise_matches':sum(s>=threshold for _,_,s in scored),'accepted_edges':len(edges),'entities':len(clusters),'cluster_sizes':dict(sorted(Counter(map(len,clusters)).items()))}
 409  (ROOT/'work/stats.json').write_text(json.dumps(stats,indent=2))
 410  # Diagnostic copies are our own pipeline outputs, not reference labels.
 411  with (ROOT/'work/clusters.txt').open('w') as f:
 412   for m in sorted(clusters,key=lambda m:(-len(m),rows[m[0]]['brand'],rows[m[0]]['title'])):
 413    f.write('\nCLUSTER '+str(len(m))+'\n')
 414    for i in m:
 415     r=rows[i];f.write(f"{r['id']} | {r['brand']} | {r['_cap']} | {r['_family']} | {r['_gpu'] if r['product_type']=='GPU' else r['_ff']} | {','.join(sorted(r['_pns']))} | {r['title']}\n")
 416  (ROOT/'work/normalized.json').write_text(json.dumps([{k:v for k,v in r.items() if not k.startswith('_')} for r in rows],indent=1))
 417  print(json.dumps(stats,indent=2))
 418  return stats
 419 
 420 if __name__=='__main__':
 421  rows=load()
 422  stats=integrate(rows)
 423  report=(ROOT/'work/report_template.md').read_text()
 424  report+='\n## Final run counts\n\n'+ '\n'.join(f'- {k}: {v}' for k,v in stats.items())+'\n'
 425  tmp=OUT/'report.md.tmp';tmp.write_text(report);tmp.replace(OUT/'report.md')
<<<END FILE work/pipeline.py>>>
<<<FILE work/report_template.md (19 lines)>>>
   1 # Product integration
   2 
   3 ## Schema matching
   4 The four metadata documents and actual columns identify parallel 25-field schemas. Explicit one-to-one correspondences map each source column to the target property, including source `id` to target `id`. Dataset labels are the original file stems.
   5 
   6 ## Normalization
   7 A deterministic Python pipeline preserves native record identifiers and normalizes HTML, whitespace, numeric representations, manufacturer aliases, storage/VRAM units, physical units when explicitly supported by the listing, interfaces, bus standards, form factors, and translated color names. Storage TB is decimal GB; GPU MB is converted using 1024 MB/GB. Empty source values remain empty unless identifying evidence can be extracted directly from the listing. Source titles and descriptions are retained. The target taxonomies guide canonical product categories and technical terminology; they are not treated as exhaustive lists of permitted hardware.
   8 
   9 ## Blocking
  10 Candidates are the union of cross-source manufacturer/category blocks, exact catalog-code blocks, and the 40 nearest title/model neighbors under character 3–5-gram TF-IDF. The full deduplicated set is submitted. No cross-source one-to-one constraint is assumed: a source can contain multiple offers of one product configuration.
  11 
  12 ## Matching and refinement
  13 Rules combine catalog codes, title similarity, manufacturer, capacity, product family, form factor, GPU chipset, board/cooler line, clock edition, and explicit variant indicators. Capacity conflicts reject proposed matches (allowing 2.5% rounding differences); chipset conflicts reject name-based matches, while exact catalog codes take precedence over noisy extracted chipset names. The pre-clustering acceptance threshold is 0.92; cluster merges require every cross-cluster comparison to score at least 0.90. Manufacturer code agreements receive the strongest scores. The scores express rule confidence, not calibrated probabilities. Every candidate receives a score and a pre-clustering decision. Edges are processed in descending confidence with complete-link compatibility checks to avoid transitive chains through ambiguous products. Correspondences contain accepted cross-source edges only, not cluster-closure pairs. All unmatched records are retained as singleton entities.
  14 
  15 ## Fusion
  16 Each cluster receives a stable identifier derived from its smallest native member identifier. Nonempty normalized attribute values are resolved by case-insensitive majority with deterministic source-order tie breaking; longest source title/description is retained. Native member ids are emitted in membership and per-value provenance. The fused target `id` equals the entity identifier. Price/currency/URL are selected deterministically from member offers and should not be interpreted as market aggregates.
  17 
  18 ## Validation and limitations
  19 No independent labeled examples, external correctness evaluator, or web lookup were used. Inspections are judgments of the supplied source records, not ground-truth accuracy measurements. The pipeline saves its own record/candidate/edge/entity and cluster-size counts in `work/stats.json`. Contract validation uses `scripts/self_check.py`. Primary weaknesses are incomplete manufacturer codes, vague titles that omit product generations/clock editions, inconsistent multilingual extractions, and physical measurements whose units or axis assignment are ambiguous. Fusion voting cannot correct errors repeated by every listing. Rebuild is offline and deterministic via `work/rebuild.sh`; no GPU/model endpoint is needed (CUDA availability was checked and is true).
<<<END FILE work/report_template.md>>>
<<<FILE submission/report.md (28 lines)>>>
   1 # Product integration
   2 
   3 ## Schema matching
   4 The four metadata documents and actual columns identify parallel 25-field schemas. Explicit one-to-one correspondences map each source column to the target property, including source `id` to target `id`. Dataset labels are the original file stems.
   5 
   6 ## Normalization
   7 A deterministic Python pipeline preserves native record identifiers and normalizes HTML, whitespace, numeric representations, manufacturer aliases, storage/VRAM units, physical units when explicitly supported by the listing, interfaces, bus standards, form factors, and translated color names. Storage TB is decimal GB; GPU MB is converted using 1024 MB/GB. Empty source values remain empty unless identifying evidence can be extracted directly from the listing. Source titles and descriptions are retained. The target taxonomies guide canonical product categories and technical terminology; they are not treated as exhaustive lists of permitted hardware.
   8 
   9 ## Blocking
  10 Candidates are the union of cross-source manufacturer/category blocks, exact catalog-code blocks, and the 40 nearest title/model neighbors under character 3–5-gram TF-IDF. The full deduplicated set is submitted. No cross-source one-to-one constraint is assumed: a source can contain multiple offers of one product configuration.
  11 
  12 ## Matching and refinement
  13 Rules combine catalog codes, title similarity, manufacturer, capacity, product family, form factor, GPU chipset, board/cooler line, clock edition, and explicit variant indicators. Capacity conflicts reject proposed matches (allowing 2.5% rounding differences); chipset conflicts reject name-based matches, while exact catalog codes take precedence over noisy extracted chipset names. The pre-clustering acceptance threshold is 0.92; cluster merges require every cross-cluster comparison to score at least 0.90. Manufacturer code agreements receive the strongest scores. The scores express rule confidence, not calibrated probabilities. Every candidate receives a score and a pre-clustering decision. Edges are processed in descending confidence with complete-link compatibility checks to avoid transitive chains through ambiguous products. Correspondences contain accepted cross-source edges only, not cluster-closure pairs. All unmatched records are retained as singleton entities.
  14 
  15 ## Fusion
  16 Each cluster receives a stable identifier derived from its smallest native member identifier. Nonempty normalized attribute values are resolved by case-insensitive majority with deterministic source-order tie breaking; longest source title/description is retained. Native member ids are emitted in membership and per-value provenance. The fused target `id` equals the entity identifier. Price/currency/URL are selected deterministically from member offers and should not be interpreted as market aggregates.
  17 
  18 ## Validation and limitations
  19 No independent labeled examples, external correctness evaluator, or web lookup were used. Inspections are judgments of the supplied source records, not ground-truth accuracy measurements. The pipeline saves its own record/candidate/edge/entity and cluster-size counts in `work/stats.json`. Contract validation uses `scripts/self_check.py`. Primary weaknesses are incomplete manufacturer codes, vague titles that omit product generations/clock editions, inconsistent multilingual extractions, and physical measurements whose units or axis assignment are ambiguous. Fusion voting cannot correct errors repeated by every listing. Rebuild is offline and deterministic via `work/rebuild.sh`; no GPU/model endpoint is needed (CUDA availability was checked and is true).
  20 
  21 ## Final run counts
  22 
  23 - records: 3012
  24 - candidates: 215568
  25 - pairwise_matches: 3577
  26 - accepted_edges: 3209
  27 - entities: 1262
  28 - cluster_sizes: {1: 478, 2: 223, 3: 238, 4: 289, 5: 15, 6: 9, 7: 3, 8: 3, 9: 1, 11: 2, 13: 1}
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (101 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dataset_1,id,hardware_product,id,1
   3 dataset_1,manufacturer,hardware_product,brand,1
   4 dataset_1,product_name,hardware_product,title,1
   5 dataset_1,product_description,hardware_product,description,1
   6 dataset_1,list_price,hardware_product,price,1
   7 dataset_1,currency_code,hardware_product,priceCurrency,1
   8 dataset_1,product_url,hardware_product,url,1
   9 dataset_1,model_name,hardware_product,model,1
  10 dataset_1,manufacturer_part_number,hardware_product,model_number,1
  11 dataset_1,category,hardware_product,product_type,1
  12 dataset_1,gpu_chipset,hardware_product,chipset_name,1
  13 dataset_1,video_memory_gb,hardware_product,vram_gb,1
  14 dataset_1,capacity_gb,hardware_product,storage_gb,1
  15 dataset_1,sequential_read_mb_s,hardware_product,read_speed_mb_s,1
  16 dataset_1,sequential_write_mb_s,hardware_product,write_speed_mb_s,1
  17 dataset_1,bus_standard,hardware_product,bus_type,1
  18 dataset_1,interface,hardware_product,interface_type,1
  19 dataset_1,width_millimeters,hardware_product,width_mm,1
  20 dataset_1,length_millimeters,hardware_product,length_mm,1
  21 dataset_1,height_millimeters,hardware_product,height_mm,1
  22 dataset_1,weight_grams,hardware_product,weight_g,1
  23 dataset_1,connector,hardware_product,storage_connection_type,1
  24 dataset_1,memory_technology,hardware_product,memory_type,1
  25 dataset_1,colour,hardware_product,color,1
  26 dataset_1,form_factor,hardware_product,form_factor,1
  27 dataset_2,id,hardware_product,id,1
  28 dataset_2,brandName,hardware_product,brand,1
  29 dataset_2,name,hardware_product,title,1
  30 dataset_2,descriptionText,hardware_product,description,1
  31 dataset_2,priceAmount,hardware_product,price,1
  32 dataset_2,currency,hardware_product,priceCurrency,1
  33 dataset_2,productUrl,hardware_product,url,1
  34 dataset_2,modelName,hardware_product,model,1
  35 dataset_2,mpn,hardware_product,model_number,1
  36 dataset_2,productCategory,hardware_product,product_type,1
  37 dataset_2,chipset,hardware_product,chipset_name,1
  38 dataset_2,vramGb,hardware_product,vram_gb,1
  39 dataset_2,capacityGb,hardware_product,storage_gb,1
  40 dataset_2,readSpeedMbps,hardware_product,read_speed_mb_s,1
  41 dataset_2,writeSpeedMbps,hardware_product,write_speed_mb_s,1
  42 dataset_2,busType,hardware_product,bus_type,1
  43 dataset_2,interfaceType,hardware_product,interface_type,1
  44 dataset_2,widthMm,hardware_product,width_mm,1
  45 dataset_2,depthMm,hardware_product,length_mm,1
  46 dataset_2,heightMm,hardware_product,height_mm,1
  47 dataset_2,weightG,hardware_product,weight_g,1
  48 dataset_2,connectionType,hardware_product,storage_connection_type,1
  49 dataset_2,memoryType,hardware_product,memory_type,1
  50 dataset_2,color,hardware_product,color,1
  51 dataset_2,formFactor,hardware_product,form_factor,1
  52 dataset_3,id,hardware_product,id,1
  53 dataset_3,Brand,hardware_product,brand,1
  54 dataset_3,ProductTitle,hardware_product,title,1
  55 dataset_3,Details,hardware_product,description,1
  56 dataset_3,Price,hardware_product,price,1
  57 dataset_3,Currency,hardware_product,priceCurrency,1
  58 dataset_3,Link,hardware_product,url,1
  59 dataset_3,Model,hardware_product,model,1
  60 dataset_3,PartNo,hardware_product,model_number,1
  61 dataset_3,Type,hardware_product,product_type,1
  62 dataset_3,Chipset,hardware_product,chipset_name,1
  63 dataset_3,MemorySizeGB,hardware_product,vram_gb,1
  64 dataset_3,CapacityGB,hardware_product,storage_gb,1
  65 dataset_3,ReadMBs,hardware_product,read_speed_mb_s,1
  66 dataset_3,WriteMBs,hardware_product,write_speed_mb_s,1
  67 dataset_3,Bus,hardware_product,bus_type,1
  68 dataset_3,Interface,hardware_product,interface_type,1
  69 dataset_3,WidthMM,hardware_product,width_mm,1
  70 dataset_3,LengthMM,hardware_product,length_mm,1
  71 dataset_3,HeightMM,hardware_product,height_mm,1
  72 dataset_3,WeightG,hardware_product,weight_g,1
  73 dataset_3,Connector,hardware_product,storage_connection_type,1
  74 dataset_3,MemoryType,hardware_product,memory_type,1
  75 dataset_3,Colour,hardware_product,color,1
  76 dataset_3,FormFactor,hardware_product,form_factor,1
  77 dataset_4,id,hardware_product,id,1
  78 dataset_4,mfr,hardware_product,brand,1
  79 dataset_4,name,hardware_product,title,1
  80 dataset_4,desc,hardware_product,description,1
  81 dataset_4,amt,hardware_product,price,1
  82 dataset_4,cur,hardware_product,priceCurrency,1
  83 dataset_4,link,hardware_product,url,1
  84 dataset_4,mdl,hardware_product,model,1
  85 dataset_4,pn,hardware_product,model_number,1
  86 dataset_4,cat,hardware_product,product_type,1
  87 dataset_4,chip,hardware_product,chipset_name,1
  88 dataset_4,vram,hardware_product,vram_gb,1
  89 dataset_4,cap_gb,hardware_product,storage_gb,1
  90 dataset_4,rd_mbs,hardware_product,read_speed_mb_s,1
  91 dataset_4,wr_mbs,hardware_product,write_speed_mb_s,1
  92 dataset_4,bus,hardware_product,bus_type,1
  93 dataset_4,iface,hardware_product,interface_type,1
  94 dataset_4,w_mm,hardware_product,width_mm,1
  95 dataset_4,l_mm,hardware_product,length_mm,1
  96 dataset_4,h_mm,hardware_product,height_mm,1
  97 dataset_4,wt_g,hardware_product,weight_g,1
  98 dataset_4,conn,hardware_product,storage_connection_type,1
  99 dataset_4,mem,hardware_product,memory_type,1
 100 dataset_4,clr,hardware_product,color,1
 101 dataset_4,ff,hardware_product,form_factor,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/stats.json (20 lines)>>>
   1 {
   2   "records": 3012,
   3   "candidates": 215568,
   4   "pairwise_matches": 3577,
   5   "accepted_edges": 3209,
   6   "entities": 1262,
   7   "cluster_sizes": {
   8     "1": 478,
   9     "2": 223,
  10     "3": 238,
  11     "4": 289,
  12     "5": 15,
  13     "6": 9,
  14     "7": 3,
  15     "8": 3,
  16     "9": 1,
  17     "11": 2,
  18     "13": 1
  19   }
  20 }
<<<END FILE work/stats.json>>>
<<<FILE work/submission_hashes.json (14 lines)>>>
   1 {
   2   "membership.csv": "6c36623c4a5e2a14bbd4c3aac39ddbded06720972aa4e88d943879659f49b44d",
   3   "report.md": "425779fbc16106514270a49837399a72edea74b68385988a8c8fb247abbf3701",
   4   "correspondences.csv": "3a5ef60407bea54d1a58cea4bf8fbcbf9b6a16c7a5fd9ef181ed6aaa1ef00d1d",
   5   "sm_mapping.csv": "3f47e486cab04b6c4ee651376a5c4cd8aeb6bd51c0d3e052db2c67d6a8b90887",
   6   "fused.csv": "9d5ee402191087288988f4c81e8894b5551e03767567a691fd51abb1df158946",
   7   "matching/scored_pairs.csv": "c6b2fb8cf259df5b32f569d8f32c2332560716700fb66f1b32f795eb3568f689",
   8   "normalization/dataset_1.csv": "7814922e0a861072898f7a72d56f7fdbafc858a70b1210b35bcbf6e43563b31c",
   9   "normalization/dataset_3.csv": "22173d9d66b6920337d585b61a80b2a1132e0460ad7bf1ea06d435375bd19075",
  10   "normalization/dataset_4.csv": "d63f77b0a86cec64a7067d1fca65327ae2a1223757fffce379072fb63617e60a",
  11   "normalization/dataset_2.csv": "3839f3473cb5c54efe5d867fc6be49471df9e2b60e607090d69a879704e4b411",
  12   "fusion/provenance.csv": "28dacc214fb5c07df3bcb849f310bbc828ed1948b62c222f3f6500609b9f0088",
  13   "blocking/candidates.csv": "704d1848a91afb4a8f478126bc883c45ceb21bbc044dfc50467ad454b9689cc5"
  14 }
<<<END FILE work/submission_hashes.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 4,033,362 bytes; CSV, 215,568 data rows; header: id1,id2
submission/correspondences.csv: 88,962 bytes; CSV, 3,209 data rows; header: id1,id2,score
submission/fused.csv: 980,942 bytes; CSV, 1,262 data rows; header: _id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/fusion/provenance.csv: 715,580 bytes; CSV, 16,775 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 6,404,625 bytes; CSV, 215,568 data rows; header: id1,id2,score,decision
submission/membership.csv: 109,847 bytes; CSV, 3,012 data rows; header: record_id,source,cluster_id
submission/normalization/dataset_1.csv: 536,165 bytes; CSV, 812 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_2.csv: 459,936 bytes; CSV, 812 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_3.csv: 394,879 bytes; CSV, 762 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_4.csv: 301,161 bytes; CSV, 626 data rows; header: record_id,id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
work/clusters.txt: 369,585 bytes; text, 5,536 lines
work/dimensions.txt: 216,847 bytes; text, 684 lines
work/listings.txt: 316,597 bytes; text, 3,012 lines
work/models_HDD.txt: 7,454 bytes; text, 365 lines
work/models_SSD.txt: 6,008 bytes; text, 388 lines
work/models_USB_STICK.txt: 3,491 bytes; text, 177 lines
work/near_misses.txt: 653,766 bytes; text, 6,840 lines
work/normalized.json: 3,153,018 bytes; JSON list of 3,012 items, the first an object
work/profiles.txt: 28,655 bytes; text, 48 lines
work/singletons.txt: 55,525 bytes; text, 991 lines