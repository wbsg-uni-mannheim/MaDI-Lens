#!/usr/bin/env python3
import csv, json, re, math, os, html, unicodedata, itertools
from pathlib import Path
from collections import Counter, defaultdict
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from identity import family, gpu_features, pnkey
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'submission'
ATTRS = list(json.loads((ROOT/'task/input/schemamatching/target_schema.json').read_text())['properties'])
SOURCES = {
'dataset_1': 'id manufacturer product_name product_description list_price currency_code product_url model_name manufacturer_part_number category gpu_chipset video_memory_gb capacity_gb sequential_read_mb_s sequential_write_mb_s bus_standard interface width_millimeters length_millimeters height_millimeters weight_grams connector memory_technology colour form_factor'.split(),
'dataset_2': 'id brandName name descriptionText priceAmount currency productUrl modelName mpn productCategory chipset vramGb capacityGb readSpeedMbps writeSpeedMbps busType interfaceType widthMm depthMm heightMm weightG connectionType memoryType color formFactor'.split(),
'dataset_3': 'id Brand ProductTitle Details Price Currency Link Model PartNo Type Chipset MemorySizeGB CapacityGB ReadMBs WriteMBs Bus Interface WidthMM LengthMM HeightMM WeightG Connector MemoryType Colour FormFactor'.split(),
'dataset_4': 'id mfr name desc amt cur link mdl pn cat chip vram cap_gb rd_mbs wr_mbs bus iface w_mm l_mm h_mm wt_g conn mem clr ff'.split()}

def write_csv(name, fields, rows):
 p=OUT/name; p.parent.mkdir(parents=True,exist_ok=True)
 tmp=p.with_suffix(p.suffix+'.tmp')
 with tmp.open('w',newline='') as f:
  w=csv.writer(f); w.writerow(fields); w.writerows(rows)
 tmp.replace(p)

def clean(v):
 if v is None: return ''
 return re.sub(r'\s+', ' ', html.unescape(str(v))).strip()
def key(v): return re.sub('[^a-z0-9]','',str(v).lower())
def num(v):
 try:return float(v)
 except:return None
def fmt(v):
 if v is None:return ''
 return format(round(float(v),4),'.10g')

BRANDS={}
for canonical, aliases in {
'Western Digital':['wd','wdblack','wd western digital','western digital corporation'],
'HP':['hewlett packard','hewlett-packard','hewlett packard hp'],
'HPE':['hewlett packard enterprise','hp enterprise','midline'],
'Kingston':['kingston technology','kingston digital'],
'ADATA':['a-data','adata xpg','xpg'],
'Patriot':['patriot memory'], 'Sapphire':['sapphire technology'],
'Gigabyte':['aorus'], 'ASUS':['rog strix'],
'Seagate':['barracuda','firecuda','ironwolf','exos','hikvision seagate','maxtor/seagate'],
'Zotac':['zotac gaming'], 'LaCie':['la cie','seagate lacie'],
'Team Group':['team','teamgroup'], 'Dell':['dell equallogic'],
'Intel':['intel®']}.items():
 for a in [canonical]+aliases:BRANDS[key(a)]=canonical
for b in ['Samsung','ASUS','MSI','PNY','Zotac','SanDisk','Seagate','Crucial','Toshiba','Corsair','EVGA','AMD','NVIDIA','XFX','PowerColor','ASRock','Palit','Inno3D','Transcend','Silicon Power','Fujitsu','Lenovo','Micron','LaCie','Sabrent','Intenso','Lexar','HyperX','Maxtor']:
 BRANDS[key(b)]=b

def brand(v,title):
 b=BRANDS.get(key(v),clean(v))
 if not b:
  for a in sorted(BRANDS,key=len,reverse=True):
   if len(a)>2 and re.search(r'\b'+re.escape(a)+r'\b',re.sub(r'[^a-z0-9 ]','',title[:70].lower())):return BRANDS[a]
 return b

def chipset(s):
 s=clean(s).replace('®','').replace('™','')
 m=re.search(r'\b(RTX|GTX|GT)\s*(\d{3,4})\s*(TI|SUPER|S\b)?',s,re.I)
 if m:return 'GeForce '+m[1].upper()+' '+m[2]+(' '+('SUPER' if m[3].upper()=='S' else m[3].upper()) if m[3] else '')
 m=re.search(r'RX\s*(Vega\s*)?(\d{2,4})\s*(XT)?',s,re.I)
 if m:return 'Radeon RX '+('Vega ' if m[1] else '')+m[2]+(' XT' if m[3] else '')
 m=re.search(r'WX\s*(\d+)',s,re.I)
 if m:return 'Radeon Pro WX '+m[1]
 m=re.search(r'Quadro\s*(RTX\s*)?([PGV]+\s*\d+|\d+)',s,re.I)
 if m:return 'Quadro '+('RTX ' if m[1] else '')+m[2].replace(' ','').upper()
 return s

def bus(s):
 s=clean(s); l=s.lower().replace('×','x')
 if not s:return ''
 if 'pci' in l or re.fullmatch(r'gen\.?\s*[34]',l):
  g=re.search(r'([1-5])\s*\.\s*([0-9o])',l) or re.search(r'(?:gen\.?\s*|g)([1-5])',l)
  x=re.search(r'x\s*(16|8|4|2|1)\b',l) or re.search(r'\b(16|8|4|2|1)\s*x\b',l)
  return 'PCIe'+(' '+g[1]+'.'+(g[2].replace('o','0') if g.lastindex>1 else '0') if g else '')+(' x'+x[1] if x else '')
 if 'sata' in l or 'serial ata' in l or 's-ata' in l:
  if re.search(r'iii|600|6\s*(?:\.?0)?\s*g|sata\s*[- ]?3|ata\s*3|rev\s*3|gen\s*3',l):return 'SATA 6Gb/s'
  if re.search(r'ii|300|3\s*(?:\.0)?\s*g',l):return 'SATA 3Gb/s'
  if '1.5' in l or re.search(r'\bi\b|sata\s*1',l):return 'SATA 1.5Gb/s'
  return 'SATA'
 if 'sas' in l or 'attached scsi' in l:
  g=re.search(r'(12|6|3)(?:\.0)?\s*g',l)
  return 'SAS'+(' '+g[1]+'Gb/s' if g else '')
 if 'usb' in l or l=='3.0 (3.1 gen 1)':
  if re.search(r'gen\.?\s*2\s*x\s*2',l):return 'USB 3.2 Gen 2x2'
  if re.search(r'gen\.?\s*2|g2\b',l):return 'USB 3.1 Gen 2'
  if '3.0' in l or re.search(r'gen\s*1|usb\s*3\b',l) and not re.search(r'3\.[12]',l):return 'USB 3.0'
  if re.search(r'gen\s*1',l):return 'USB 3.0'
  g=re.search(r'(\d\.\d)',l)
  return 'USB'+(' '+g[1] if g else '')
 return s

def interface(s):
 s=clean(s);l=s.lower()
 if 'msata' in l:return 'mSATA'
 if 'sata' in l or 'serial ata' in l or 'série ata' in l:return 'SATA'
 if 'sas' in l or 'attached scsi' in l:return 'SAS'
 if 'nvme' in l:
  m=re.search(r'1\.[0-9]',l);return 'NVMe'+(' '+m[0] if m else '')
 if 'pci' in l:return 'PCIe'
 if l in ['m.2','u.2']:return s.upper()
 if re.search('type.?c|usb.?c|tip c',l):return 'USB Type-C'
 if re.search('type.?a|usb.?a|tipo a',l):return 'USB Type-A'
 if re.search('micro.?[ub]|micro b',l):return 'Micro USB'
 if 'lightning' in l:return 'Lightning'
 if 'usb' in l:return 'USB'
 return s

def form(s):
 s=clean(s);l=s.lower().replace(',','.');k=key(l)
 if 'msata' in k:return 'mSATA'
 if 'm2' in k or k in ['2280','22x80mm']:
  return 'M.2 2280' if any(x in k for x in ['2280','22x80']) else 'M.2'
 if '2.5' in l or k=='sff':return '2.5-inch'
 if '3.5' in l or k=='lff' or '3 5' in l:return '3.5-inch'
 if 'lowprofile' in k:return 'Low Profile'
 if 'external' in k or 'portable' in k:return 'External'
 if 'atx' in k:return 'ATX'
 if 'singleslot' in k:return 'Single Slot'
 if 'dualslot' in k:return 'Dual Slot'
 return s

def connector(s):
 s=clean(s);l=s.lower();f=form(s)
 if f in ['2.5-inch','3.5-inch']:
  return f+(' SAS' if 'sas' in l else ' SATA' if 'sata' in l else '')
 if 'm2' in key(s):return 'M.2'
 if 'msata' in l:return 'mSATA'
 if 'u.2' in l:return 'U.2'
 if 'usb' in l or 'type' in l:return interface(s)
 return s

COLORS={'black':['negru','zwart','dyb sort','sort','musta','svart','noir','blk','nero','czarny','siyah','si̇yah','black-on-black'], 'white':['blanco','alb','bianco','blanc'], 'blue':['albastru','blauw','blå','bl.'], 'silver':['zilver','argintiu','argento','silver colour'], 'red':['rosu','rood','rød'], 'orange':['portocaliu'], 'yellow':['galben'], 'green':['verde'], 'gray':['grey']}
def color(s):
 l=clean(s).lower()
 for c,aa in COLORS.items():
  for a in sorted(aa,key=len,reverse=True):l=re.sub(r'(?<!\w)'+re.escape(a)+r'(?!\w)',c,l)
 l=l.replace('titan grey','titanium gray').replace('titan gray','titanium gray').replace('titanium grey','titanium gray').replace('colbolt','cobalt').replace('chromium-grey','chromium gray')
 l=re.sub(r'\s*(?:\+|/|,|\band\b)\s*','/',l)
 if '/' in l:
  l='/'.join(sorted(set(l.split('/'))))
 return l.title()

def numeric(v,a,text,title):
 n=num(v)
 if n is None:return ''
 if a in ['storage_gb','vram_gb']:
  matches=list(re.finditer(r'(?<![\d.])(\d+(?:[.,]\d+)?)\s*(TB|GB|MB|To|Go)\b',title,re.I))
  for m in matches:
   x=float(m[1].replace(',','.'));u=m[2].lower()
   if abs(x-n)<0.001:
    if u in ['tb','to']:n*=1000
    elif u=='mb':n/=1024
    break
  else:
   if a=='storage_gb' and n<16 and re.search(r'\b'+re.escape(fmt(n))+r'\s*(?:TB|To)\b',text,re.I):n*=1000
   if a=='vram_gb' and n>=1024:n/=1024
 elif a in ['width_mm','length_mm','height_mm','weight_g']:
  # Use an explicit unit attached to this measurement, never a unit from a different spec.
  pattern=r'(?<![\d.])'+re.escape(fmt(n))+r'\s*(kg|grams?|g\b|lbs?\b|pounds?|oz\b|cm\b|mm\b|inches\b|inch\b|in\b|[”″"])'
  units=re.findall(pattern,text,re.I)
  if not units and a!='weight_g':
   for triplet in re.finditer(r'(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)\s*(mm|cm|inches|inch|in\b|[”″"])',text,re.I):
    if any(abs(float(triplet[k])-n)<.0001 for k in [1,2,3]):units.append(triplet[4]);break
  if units:
   u=units[0].lower()
   factor={'kg':1000,'lb':453.59237,'lbs':453.59237,'pound':453.59237,'pounds':453.59237,'oz':28.349523,'cm':10,'inches':25.4,'inch':25.4,'in':25.4,'"':25.4,'”':25.4,'″':25.4}.get(u,1)
   if (a=='weight_g' and u in ['kg','lb','lbs','pound','pounds','oz']) or (a!='weight_g' and u in ['cm','in','inch','inches','"','”','″']):n*=factor
  elif a=='weight_g' and n<3 and 'kg' in text.lower():n*=1000
 return fmt(n)

def normalize(raw,source):
 r={a:clean(raw.get(k)) for a,k in zip(ATTRS,SOURCES[source])}
 text=r['title']+' '+r['description']
 r['brand']=brand(r['brand'],r['title'])
 for a in ['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']:
  if a=='price':
   s=r[a]
   try:r[a]=fmt(float(s))
   except:
    s=re.sub(r'[^\d,.\-]','',s)
    if ',' in s and '.' in s:s=s.replace(',','') if s.rfind('.')>s.rfind(',') else s.replace('.','').replace(',','.')
    elif ',' in s:s=s.replace(',','.') if len(s.split(',')[-1]) in [1,2] else s.replace(',','')
    r[a]=fmt(num(s))
  else:r[a]=numeric(r[a],a,text,r['title'])
 r['chipset_name']=chipset(r['chipset_name'])
 r['bus_type']=bus(r['bus_type']);r['interface_type']=interface(r['interface_type'])
 r['storage_connection_type']=connector(r['storage_connection_type']);r['form_factor']=form(r['form_factor'])
 r['memory_type']=r['memory_type'].upper().replace('GDRR','GDDR').replace('GDDR ','GDDR').replace('™','')
 if r['product_type']=='GPU':
  m=re.search(r'(GDDR[3-7]X?|HBM[123]E?|LPDDR[345]X?|DDR[3456])',r['memory_type'])
  if m:r['memory_type']=m[1]
  if r['memory_type'] in ['DDR5','DDR6']:r['memory_type']='G'+r['memory_type']
  if r['memory_type'].startswith('HBM'):r['memory_type']=r['memory_type'].replace('E','e')
 r['color']=color(r['color'])
 for a in ['model','model_number']:r[a]=r[a].replace('™','').replace('®','').strip()
 r['source']=source
 return r

def load():
 rows=[];mapping=[]
 for s,keys in SOURCES.items():
  raw=json.loads((ROOT/'task/input/data'/f'{s}.json').read_text())
  for a,k in zip(ATTRS,keys):mapping.append([s,k,'hardware_product',a,1])
  normalized=[normalize(r,s) for r in raw]
  write_csv(f'normalization/{s}.csv',['record_id']+ATTRS,([r['id']]+[r[a] for a in ATTRS] for r in normalized))
  rows.extend(normalized)
 write_csv('sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 return rows

def identities(rows):
 # The supplied structured extraction is sparse. Infer identifying evidence from original text.
 known=defaultdict(set)
 for r in rows:
  p=pnkey(r['model_number'])
  if len(p)>=7 and any(c.isdigit() for c in p):known[r['brand']].add(p)
 for r in rows:
  s=r['title']+' '+r['description']; title=r['title'].lower();c=key(s)
  if not r['product_type']:
   r['product_type']='USB_STICK' if re.search('flash|usb|pen drive',title) else 'SSD' if re.search('ssd|solid|a400',title) else ''
  if not r['brand']:
   guesses=[('Samsung',r'\b(?:8[567]0|9[67]0)\s*(?:evo|pro|qvo)|\bt[57]\b|mz-|mu-p'),('Kingston',r'\b(?:kc[26]000|kc600|kc2500|dc[45]00[rm]|dc450r|a2000)\b'),('Western Digital',r'\bmy\s*passport|\bred sa500|\bwd[0-9]|\bwds[0-9]'),('Seagate',r'\b(?:st[0-9]|firecuda|ironwolf|nytro)'),('Intel',r'\bdc [sp][0-9]|ssds'),('ADATA',r'sx6000|sx8200|s102 pro'),('ASUS',r'gt710-sl|ph-gtx'),('MSI',r'\bventus|gaming x|4gt oc'),('EVGA',r'xc black|xcblack|1030 sc'),('Gigabyte',r'\bd5 4g|\boc 4g|1030 low profile 2g|2080ti gaming oc'),('AMD',r'radeon pro wx')]
   for b,p in guesses:
    if re.search(p,s,re.I):r['brand']=b;break
  if r['brand']=='SG':r['brand']='Seagate'
  if r['brand']=='华硕':r['brand']='ASUS'
  if r['brand']=='Radeon':r['brand']='AMD'
  if not r['chipset_name'] and r['product_type']=='GPU':r['chipset_name']=chipset(r['title'])
  elif r['product_type']=='GPU':
   ch=chipset(r['title'])
   if re.search(r'\d',ch) and len(ch)<40:r['chipset_name']=ch
  if r['product_type'] in ['GPU','SSD','HDD','USB_STICK']:
   attr='vram_gb' if r['product_type']=='GPU' else 'storage_gb'
   if not r[attr]:
    capacities=[]
    for m in re.finditer(r'(?<![\d.])(\d+(?:[.,]\d+)?)\s*(TB|GB)\b',r['title'],re.I):
     n=float(m[1].replace(',','.'))*(1000 if m[2].lower()=='tb' else 1)
     if not (r['product_type']=='HDD' and n<72):capacities.append(fmt(n))
    if len(set(capacities))==1:r[attr]=capacities[0]
  if not r['brand']:
   if re.search(r'm3 portable',title):r['brand']='Maxtor'
   elif 'enterprise capacity' in title or 'enterprise performance' in title or 'archive hdd' in title:r['brand']='Seagate'
   elif 'nhp' in title:r['brand']='HPE'
  r['_family']=family(r);r['_gpu']=gpu_features(r)
  r['_cap']=r['vram_gb'] if r['product_type']=='GPU' else r['storage_gb']
  r['_pns']=set()
  p=pnkey(r['model_number'])
  if p and len(p)>=6:r['_pns'].add(p)
  # Exact catalog keys in listing text; don't cross manufacturer boundaries.
  for p in known[r['brand']]:
   if p in c:r['_pns'].add(p)
  # A longer explicit part code supersedes its prefix (e.g. EVO versus EVO-V2).
  r['_pns']={p for p in r['_pns'] if not any(p!=q and q.startswith(p) and len(q)-len(p)<8 for q in r['_pns'])}
  if '|' in r['model_number']:
   r['_pns'].discard(pnkey(r['model_number']))
   r['_pns'].update(pnkey(x) for x in r['model_number'].split('|'))
  # Important HDD/SSD product codes frequently appear only in the URL or title.
  z=r['title']+' '+r['url']
  for pat in [r'\bST\d{3,7}[A-Z]{2}\d{3,4}[A-Z]?\b',r'\bWD\d{2,4}[A-Z]{3,4}\b',r'\bWDS\d{3}[A-Z]\d[A-Z]\d[A-Z]\b',r'\b\d{6}-B21\b',r'\bHDW[A-Z0-9]{6,12}\b',r'\bMG\d{2}[A-Z]{3}\d{2,3}[A-Z]{1,2}\b']:
   for m in re.findall(pat,z,re.I):r['_pns'].add(pnkey(m))
  r['_ff']=r['form_factor']
  if not r['_ff']:
   ff=re.search(r'\b([23][.,]5)\s*(?:in|inch|["”]|\x27\x27)',r['title'],re.I)
   if ff:r['_ff']=ff[1].replace(',','.')+'-inch'
   elif re.search(r'\bm[.]?2\b',title):r['_ff']='M.2'
  r['_color']=r['color']
  if not r['_color'] and r['product_type'] in ['USB_STICK','SSD']:
   m=re.search(r'\b(black|blue|red|silver|white|gold|gray|grey|orange|yellow|purple)\b',title)
   if m and ('passport' in title or 'portable' in title or r['product_type']=='USB_STICK'):r['_color']=color(m[1])
  r['_text']=key(r['title'])
  r['_protocol']='SAS' if re.search(r'\bsas\b',r['title'],re.I) else 'SATA' if re.search(r'sata|serial ata',r['title'],re.I) else ''
  rpm=re.search(r'(15000|10000|7200|5900|5700|5400)\s*rpm|\b(15|10|7[.,]2|5[.,]4)\s*k\b',r['title'],re.I)
  r['_rpm']=str(int(float((rpm[1] or rpm[2]).replace(',','.'))*(1000 if rpm[2] else 1))) if rpm else ''
  if r['product_type']=='SSD' and r['brand']=='Gigabyte' and r['_family']=='aorus' and (r['read_speed_mb_s'] and float(r['read_speed_mb_s'])>=4500 or 'gpasm2ne6' in c):r['_family']='aorusgen4'


def compatible(a,b):
 if a['product_type'] and b['product_type'] and a['product_type']!=b['product_type']:return False
 if a['brand'] and b['brand'] and a['brand']!=b['brand']:
  if {a['brand'],b['brand']} not in [{'HP','HPE'},{'Kingston','HyperX'},{'Crucial','Micron'}]:return False
 for f in ['_cap']:
  if a[f] and b[f] and a[f]!=b[f]:
   x,y=float(a[f]),float(b[f])
   if abs(x-y)/max(x,y)>.025:return False
 return True

def matchscore(a,b,sim):
 if not compatible(a,b):return 0.001
 typ=a['product_type'] or b['product_type']
 pa,pb=a['_pns'],b['_pns'];both=bool(pa and pb); same=bool(pa&pb)
 fa,fb=a['_family'],b['_family']
 if same:return .998
 if a['_text']==b['_text']:return .997
 if a['url'] and a['url']==b['url']:return .997
 cap=bool(a['_cap'] and b['_cap'] and abs(float(a['_cap'])-float(b['_cap']))/max(float(a['_cap']),float(b['_cap']))<=.025)
 mod=bool(a['model'] and key(a['model'])==key(b['model']))
 if typ=='GPU':
  ca,cb=key(a['chipset_name']),key(b['chipset_name'])
  if ca and cb and ca!=cb:return .005
  ga,gb=a['_gpu'],b['_gpu']
  if ga[0] and gb[0] and ga[0]!=gb[0]:return .01
  if ga[1]!=gb[1]:return .03
  if ga[2]!=gb[2]:return .06
  if a['memory_type'] and b['memory_type'] and a['memory_type']!=b['memory_type']:return .04
  if both:
   numeric_a=all(p.startswith('90yv') or p.startswith('912v') for p in pa)
   numeric_b=all(p.startswith('90yv') or p.startswith('912v') for p in pb)
   if numeric_a==numeric_b:return .20+.2*sim
  if ca==cb and ca and (cap or (not a['_cap'] or not b['_cap']) and sim>.65):
   if ga[0] and ga[0]==gb[0]:return .94+.05*sim
   if a['brand'] in ['AMD','NVIDIA'] and mod:return .96
   if sim>.73 or mod:return .90+.09*sim
  return .3+.5*sim
 if both:return .05+.2*sim
 if typ=='HDD':
  for feature in ['_protocol','_rpm']:
   if a[feature] and b[feature] and a[feature]!=b[feature]:return .03
 if fa and fb and fa!=fb:return .04+.15*sim
 if a['_ff'] and b['_ff'] and a['_ff']!=b['_ff']:
  if not (a['_ff'].startswith('M.2') and b['_ff'].startswith('M.2')):return .05
 if typ=='USB_STICK' or (typ in ['HDD','SSD'] and any(x in fa for x in ['passport','portable','t5','t7','expansion','backupplus','rugged'])):
  if a['_color'] and b['_color'] and a['_color']!=b['_color']:return .08
 if fa and fa==fb and cap:
  if typ=='HDD':
   # Mechanical disk generations can share family/capacity; require good title evidence.
   if sim>.64 or mod and sim>.48:return .92+.06*sim
  elif typ=='SSD':return .95+.04*sim
  elif typ=='USB_STICK':return .95+.04*sim
 if mod and cap and sim>.40:return .92+.06*sim
 if sim>.86 and (cap or not a['_cap'] or not b['_cap']):return .91+.08*sim
 return .2+.6*sim


def integrate(rows):
 identities(rows)
 for source in SOURCES:
  write_csv(f'normalization/{source}.csv',['record_id']+ATTRS,([r['id']]+[r[a] for a in ATTRS] for r in rows if r['source']==source))
 n=len(rows)
 titles=[r['title'].lower()+' '+r['model'].lower() for r in rows]
 vect=TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True)
 X=vect.fit_transform(titles);sims=(X@X.T).toarray()
 pairs=set()
 blocks=defaultdict(list)
 for i,r in enumerate(rows):
  blocks[(r['product_type'],r['brand'])].append(i)
  for p in r['_pns']:blocks[('pn',p)].append(i)
 for block in blocks.values():
  for i,j in itertools.combinations(block,2):
   if rows[i]['source']!=rows[j]['source']:pairs.add((min(i,j),max(i,j)))
 # Text nearest-neighbor pass recovers missing/mis-extracted manufacturer/category.
 for i in range(n):
  for j in np.argsort(sims[i])[-41:]:
   j=int(j)
   if i!=j and rows[i]['source']!=rows[j]['source']:pairs.add((min(i,j),max(i,j)))
 pairs=sorted(pairs)
 write_csv('blocking/candidates.csv',['id1','id2'],([rows[i]['id'],rows[j]['id']] for i,j in pairs))
 scored=[(i,j,matchscore(rows[i],rows[j],float(sims[i,j]))) for i,j in pairs]
 threshold=.92
 write_csv('matching/scored_pairs.csv',['id1','id2','score','decision'],([rows[i]['id'],rows[j]['id'],f'{s:.6f}',int(s>=threshold)] for i,j,s in scored))
 parent=list(range(n));members={i:[i] for i in range(n)}
 def find(i):
  while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
  return i
 edges=[]
 # Complete-link compatibility prevents bridging separate model codes/configurations.
 for i,j,s in sorted(scored,key=lambda x:(-x[2],x[0],x[1])):
  if s<threshold:break
  u,v=find(i),find(j)
  if u==v:edges.append((i,j,s));continue
  ok=True
  for x in members[u]:
   for y in members[v]:
    if matchscore(rows[x],rows[y],float(sims[x,y]))<.90:
     ok=False;break
   if not ok:break
  if not ok:continue
  parent[v]=u;members[u]+=members.pop(v);edges.append((i,j,s))
 write_csv('correspondences.csv',['id1','id2','score'],([rows[i]['id'],rows[j]['id'],f'{s:.6f}'] for i,j,s in edges))
 clusters=sorted(members.values(),key=lambda m:min(rows[i]['id'] for i in m))
 membership=[];fused=[];prov=[]
 for m in clusters:
  cid='product_'+str(min(int(rows[i]['id']) for i in m))
  for i in m:membership.append([rows[i]['id'],rows[i]['source'],cid])
  values={}
  for a in ATTRS:
   present=[rows[i][a] for i in m if rows[i][a]]
   if a=='id':values[a]=cid;continue
   if not present:values[a]='';continue
   if a in ['title','description','url','price','priceCurrency']:
    if a in ['title','description']:val=max(present,key=len)
    else:val=present[0]
   else:
    counts=Counter(v.lower() for v in present)
    best=max(counts,key=lambda v:(counts[v],-next(k for k,w in enumerate(present) if w.lower()==v)))
    val=next(v for v in present if v.lower()==best)
   values[a]=val
   prov.append([cid,a,'|'.join(rows[i]['id'] for i in m if rows[i][a]==val)])
  fused.append([cid]+[values[a] for a in ATTRS])
 write_csv('membership.csv',['record_id','source','cluster_id'],membership)
 write_csv('fused.csv',['_id']+ATTRS,fused)
 write_csv('fusion/provenance.csv',['_id','attribute','record_ids'],prov)
 stats={'records':n,'candidates':len(pairs),'pairwise_matches':sum(s>=threshold for _,_,s in scored),'accepted_edges':len(edges),'entities':len(clusters),'cluster_sizes':dict(sorted(Counter(map(len,clusters)).items()))}
 (ROOT/'work/stats.json').write_text(json.dumps(stats,indent=2))
 # Diagnostic copies are our own pipeline outputs, not reference labels.
 with (ROOT/'work/clusters.txt').open('w') as f:
  for m in sorted(clusters,key=lambda m:(-len(m),rows[m[0]]['brand'],rows[m[0]]['title'])):
   f.write('\nCLUSTER '+str(len(m))+'\n')
   for i in m:
    r=rows[i];f.write(f"{r['id']} | {r['brand']} | {r['_cap']} | {r['_family']} | {r['_gpu'] if r['product_type']=='GPU' else r['_ff']} | {','.join(sorted(r['_pns']))} | {r['title']}\n")
 (ROOT/'work/normalized.json').write_text(json.dumps([{k:v for k,v in r.items() if not k.startswith('_')} for r in rows],indent=1))
 print(json.dumps(stats,indent=2))
 return stats

if __name__=='__main__':
 rows=load()
 stats=integrate(rows)
 report=(ROOT/'work/report_template.md').read_text()
 report+='\n## Final run counts\n\n'+ '\n'.join(f'- {k}: {v}' for k,v in stats.items())+'\n'
 tmp=OUT/'report.md.tmp';tmp.write_text(report);tmp.replace(OUT/'report.md')
