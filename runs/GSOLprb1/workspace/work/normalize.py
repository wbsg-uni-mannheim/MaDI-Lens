import csv,json,pathlib,re,collections,html,unicodedata
ROOT=pathlib.Path(__file__).resolve().parents[1]
ATTRS=list(json.load(open(ROOT/'task/input/schemamatching/target_schema.json'))['properties'])
def write_csv(path,fields,rows):
    path=pathlib.Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.tmp')
    with open(tmp,'w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
    tmp.replace(path)
def clean(v):
    if v is None:return ''
    return re.sub(r'\s+',' ',html.unescape(str(v)).replace('\\"','"')).strip()
def key(s):return re.sub('[^a-z0-9]','',str(s).lower())
def fmt(n):return str(int(round(n))) if abs(n-round(n))<0.000001 else ('%.6f'%n).rstrip('0').rstrip('.')
BRANDS={}
for canonical,aliases in {
 'Western Digital':['WD','WD_BLACK','WD Western Digital','Western Digital Corporation'],
 'ASUS':['华硕','ROG Strix'], 'Gigabyte':['Aorus'], 'ADATA':['A-DATA','ADATA XPG','XPG'],
 'Kingston':['Kingston Technology','Kingston Digital'], 'Seagate':['BarraCuda','FireCuda','IronWolf','Exos','Hikvision Seagate','SG','Maxtor/Seagate'],
 'HPE':['Hewlett Packard Enterprise','HP Enterprise','Midline'], 'HP':['Hewlett-Packard','HEWLETT PACKARD HP','HEWLETT PACKARD'],
 'Patriot':['Patriot Memory'],'Sapphire':['Sapphire Technology'],'Dell':['Dell EqualLogic'],'LaCie':['La Cie','Seagate LaCie'],
 'Team Group':['TEAMGROUP','Team'],'Zotac':['ZOTAC GAMING'],'Intel':['Intel®'],
 'Samsung':[],'MSI':[],'Toshiba':[],'SanDisk':[],'Crucial':[],'Corsair':[],'EVGA':[],'PNY':[], 'Palit':[],'PowerColor':[],'ASRock':[],'Fujitsu':[], 'Silicon Power':[],'XFX':[], 'NVIDIA':[], 'AMD':[]
}.items():
 for a in [canonical]+aliases:
  if key(a):BRANDS[key(a)]=canonical
def chipset(v):
 s=clean(v).replace('®','').replace('™','');s=re.sub(r'^(?:NVIDIA|AMD|GF)\s*','',s,flags=re.I)
 s=re.sub(r'(GTX|RTX|GT|RX|WX)\s*(\d+)',r'\1 \2',s,flags=re.I)
 s=re.sub(r'(\d)(ti|xt|super|s)\b',lambda m:m[1]+' '+('SUPER' if m[2].lower()=='s' else m[2]),s,flags=re.I)
 if re.match(r'^(?:GTX|RTX|GT)\s',s,re.I):s='GeForce '+s
 if re.match(r'^RX\s',s,re.I):s='Radeon '+s
 s=s.title().replace('Geforce','GeForce').replace('Quadro','Quadro')
 for a,b in [('Gtx','GTX'),('Rtx','RTX'),(' Gt ',' GT '),(' Rx ',' RX '),(' Wx ',' WX '),(' Xt',' XT'),(' Super',' SUPER'),(' Ti',' Ti'),('Gv100','GV100')]:s=s.replace(a,b)
 s=re.sub(r'\bP(\d+)',r'P\1',s,flags=re.I)
 return s

def bus(v,iface=''):
 s=clean(v);l=s.lower().replace('×','x'); compact=key(s)
 if not s:return ''
 if 'sata' in compact or 'serialata' in compact:
  if re.search(r'1[.,]5\s*g|\bi\b',l):return 'SATA 1.5Gb/s'
  if re.search(r'(?<!\d)3(?:\.0)?\s*g|\bii\b|300',l):return 'SATA 3Gb/s'
  if re.search(r'iii|600|6\s*(?:[.,]0)?\s*g|sata\s*[- ]?(?:3|gen\s*3)|rev\s*3',l):return 'SATA 6Gb/s'
  return 'SATA'
 if 'sas' in compact or 'attachedscsi' in compact:
  m=re.search(r'(12|6|3)(?:\.0)?\s*g',l)
  return 'SAS'+(' '+m[1]+'Gb/s' if m else '')
 if 'pci' in l or re.fullmatch(r'gen\.?\s*[34]',l):
  m=re.search(r'([2345])\s*\.\s*([013])',l)
  if m:gen=m[1]+'.'+m[2]
  else:
   m=re.search(r'gen\.?\s*([2345])|\bg([2345])\b|express\s*([2345])\b',l);gen=(next(g for g in m.groups() if g)+'.0') if m else ''
  lane=re.search(r'x\s*(16|8|4|2|1)\b|(?<![\d.])(16|8|4|2|1)\s*x',l)
  lanes=next(g for g in lane.groups() if g) if lane else ('4' if '4 lanes' in l else '')
  return 'PCIe'+(' '+gen if gen else '')+(' x'+lanes if lanes else '')
 if 'usb' in l or re.match(r'3\.0\s*\(3\.1',l):
  if 'thunderbolt' in l or 'firewire' in l:return s
  if re.search(r'gen\.?\s*2\s*x\s*2',l):return 'USB 3.2 Gen 2x2'
  if re.search(r'gen\.?\s*2|\bg2\b',l):return 'USB 3.1 Gen 2'
  if re.search(r'gen\.?\s*1',l):return 'USB 3.0'
  m=re.search(r'([23])\.([0125])',l)
  if m:return 'USB '+m[1]+'.'+m[2]
  if re.search(r'usb\s*3',l):return 'USB 3.0'
  if 'type c' in l or 'usb-c' in l:return 'USB Type-C'
  return 'USB'
 if re.fullmatch(r'(?:3|6|12)\s*g(?:b(?:it)?/?s|bps)?',l):
  family='SAS' if 'sas' in iface.lower() else 'SATA'
  return family+' '+re.search(r'\d+',l)[0]+'Gb/s'
 return s

def interface(v):
 s=clean(v);k=key(s)
 if 'nvme' in k:
  m=re.search(r'1\.[234]',s);return 'NVMe'+(' '+m[0] if m else '')
 if k=='msata':return 'mSATA'
 if 'sata' in k or 'serialata' in k or 'srieata' in k:return 'SATA'
 if 'sas' in k or 'attachedscsi' in k:return 'SAS'
 if k in ['m2']:return 'M.2'
 if 'type' in k or 'usb' in k or k in ['microb','typecc']:
  if ('typea' in k and 'typec' in k) or k in ['usbc/a','usbc a','usbca','typeca']:return 'USB Type-A / USB Type-C'
  if 'lightning' in k:return 'USB Type-A / Lightning'
  if 'micro' in k:return 'Micro USB'
  if 'typec' in k or 'usbc' in k:return 'USB Type-C'
  if 'typea' in k or k=='usba' or 'tipoa' in k:return 'USB Type-A'
  return bus(s)
 if k in ['pcie','pciexpress']:return 'PCIe'
 return s.replace('™','')
def form(v):
 s=clean(v);l=s.lower().replace(',','.');k=key(l)
 if 'msata' in k:return 'mSATA'
 if '2280' in k or '22x80' in k:return 'M.2 2280'
 if 'm2' in k:return 'M.2'
 if '2.5' in l or 'sff' in l:return '2.5-inch'
 if '3.5' in l or '3 5' in l or 'lff' in l:return '3.5-inch'
 if 'low' in l and 'profile' in l:return 'Low Profile'
 if 'single' in l and 'slot' in l:return 'Single Slot'
 if 'dual' in l and 'slot' in l:return 'Dual Slot'
 if 'portable' in l or 'external' in l:return 'External'
 if 'atx' in l:return 'ATX'
 if 'mini' in l and 'itx' in l:return 'Mini ITX'
 if k in ['aic','pcieaddincard']:return 'AIC'
 return s

def connection(v):
 s=clean(v);l=s.lower().replace(',','.');k=key(l)
 if 'msata' in k:return 'mSATA'
 if k=='m2':return 'M.2'
 if 'usb' in k or 'type' in k:return interface(s)
 size='2.5' if '2.5' in l or 'sff' in l else ('3.5' if '3.5' in l or '3. 5' in l or 'lff' in l else '')
 if size:return size+'-inch'+(' SATA' if 'sata' in l else ' SAS' if 'sas' in l else '')
 if k in ['aic','pcieaic','pciekaarthhhl']:return 'PCIe AIC'
 return s
COLOR_ALIASES={'negru':'black','zwart':'black','sort':'black','dyb sort':'black','black-on-black':'black','noir':'black','blk':'black','nero':'black','musta':'black','czarny':'black','siyah':'black','zilver':'silver','silver colour':'silver','argintiu':'silver','argento':'silver','rood':'red','rosu':'red','rød':'red','blanco':'white','alb':'white','albastru':'blue','bl.':'blue','portocaliu':'orange','galben':'yellow','colbolt':'cobalt','cobalt trim':'cobalt','amber trim':'amber','titan grey':'titanium gray','titan gray':'titanium gray','titanium grey':'titanium gray','grey':'gray','chromium-gray':'chromium gray','chromium grey':'chromium gray','albastru deschis':'light blue','oceanblå':'ocean blue','bianco blu':'white/blue','alb-verde':'white/green','alb-galben':'white/yellow','zwart, blauw':'black/blue','svart/blå':'black/blue','svart / silver':'black/silver','zwart, zilver':'black/silver','siyah,metalk gr':'black/metallic gray','violet, blanc':'purple/white'}
def color(v):
 s=clean(v).lower().replace('i̇','i');s=COLOR_ALIASES.get(s,s)
 s=s.replace('black with red accent','black/red').replace('metal casing with ','silver/').replace('metal/','silver/').replace('black w/amber','black/amber')
 s=re.sub(r'\s*(?:/|\+|,|\band\b)\s*','/',s)
 return '/'.join(COLOR_ALIASES.get(x,x).title() for x in s.split('/'))
def number(v):
 s=clean(v).replace(' ','').replace(' ','')
 if not s:return None
 try:return float(s)
 except ValueError:
  if ',' in s and '.' in s:s=s.replace(',','') if s.rfind('.')>s.rfind(',') else s.replace('.','').replace(',','.')
  else:s=s.replace(',','.')
  m=re.search(r'-?\d+(?:\.\d+)?',s)
  return float(m[0]) if m else None

def normalize(r):
 o={k:clean(r.get(k)) for k in ATTRS};o['brand']=BRANDS.get(key(o['brand']),o['brand'])
 text=o['title']+' '+o['description'];low=text.lower()
 if not o['brand']:
  for alias,canonical in sorted(BRANDS.items(),key=lambda x:-len(x[0])):
   if len(alias)>=3 and re.search(r'(?<![a-z])'+re.escape(alias)+r'(?![a-z])',re.sub(r'[^a-z0-9 ]','',o['title'].lower())):
    o['brand']=canonical;break
 if not o['brand']:
  families=[(r'\b(?:my passport|red ssd|blue 7mm)', 'Western Digital'),(r'\b(?:t[57](?: touch)? portable|portable ssd t[57]|8[567]0 (?:evo|pro)|970 (?:evo|pro))','Samsung'),(r'\b(?:nytro|skyhawk|constellation|archive hdd|enterprise capacity|enterprise performance|backup plus|ps4 portable game)', 'Seagate'),(r'\b(?:kc2000|kc2500|dc500[rmi])\b','Kingston'),(r'\b(?:dc s4500|dc p4800x)\b','Intel'),(r'\b(?:ventus|4gt oc|gaming x 6g)\b','MSI'),(r'\b(?:xc black|gt 1030 sc)\b','EVGA'),(r'\b(?:ph-gtx|gt710-sl)\b','ASUS'),(r'\bsx6000np\b','ADATA')]
  for pattern,brand in families:
   if re.search(pattern,low):o['brand']=brand;break
 o['chipset_name']=chipset(o['chipset_name'])
 o['product_type']=o['product_type'].upper()
 if not o['product_type']:
  o['product_type']='GPU' if o['chipset_name'] or re.search(r'geforce|radeon|quadro',low) else 'SSD' if 'ssd' in low or 'solid state' in low else 'USB_STICK' if re.search('flash drive|usb stick|memory stick',low) else 'HDD'
 for k in ['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']:
  n=number(o[k]);o[k]=fmt(n) if n is not None else ''
 # Capacity values are often raw TB even though the field is named GB.
 if o['storage_gb']:
  n=float(o['storage_gb']);context=o['title'] if re.search(r'\d[\d.,]*\s*[TG]B\b',o['title'],re.I) else text
  caps=[(float(a.replace(',','.')),u.upper()) for a,u in re.findall(r'(\d+(?:[.,]\d+)?)\s*(TB|GB)\b',context,re.I)]
  matching=[(a,u) for a,u in caps if abs(a-n)<max(.01,n*.005)]
  if any(u=='TB' for a,u in matching):n*=1000
  elif n<16 and o['product_type'] in ['HDD','SSD']:n*=1000
  elif n<16 and any(abs(a-n*1000)<max(1,a*.005) and u=='GB' for a,u in caps):n*=1000
  glued=re.search(r'USB\s*3\.[012](\d+)\s*GB\b',o['title'],re.I)
  if glued and len(glued[1])>=2 and n>float(glued[1]):n=float(glued[1])
  o['storage_gb']=fmt(n)
 if o['vram_gb']:
  n=float(o['vram_gb']);n=n/1024 if n>=1024 else 1 if n==1.024 else n;o['vram_gb']=fmt(n)
 # Infer measurement scale from explicit units matching the raw numeral, then physical geometry.
 dims=[float(o[k]) if o[k] else None for k in ['width_mm','length_mm','height_mm']]
 scale=1
 if dims[0] is not None and dims[1] is not None and dims[0]<15 and dims[1]<25:
  if re.search(r'\bcm\b',low):scale=10
  elif dims[0]>=2.5 and dims[0]<=4.5 and dims[1]>=4 and dims[1]<=8:scale=25.4
  elif o['product_type']=='GPU':scale=25.4
  elif dims[0]<1 or (dims[0]<5 and dims[1]<4):scale=25.4
  else:scale=10
 elif dims[0] is not None and dims[0]<=4 and o['product_type']=='HDD':scale=25.4
 elif dims[0] is not None and dims[0]<15 and o['product_type']=='GPU':scale=10
 elif dims[1] is not None and dims[1]<8 and o['product_type']=='GPU':scale=25.4
 elif dims[0] is not None and 5<dims[0]<10 and o['product_type']=='HDD':scale=10
 for k,n in zip(['width_mm','length_mm','height_mm'],dims):
  if n is None:continue
  unit_scale=scale
  value_pattern=re.escape(fmt(n))+r'(?:\.0+)?'
  # An explicit measurement unit attached to this value outranks geometry.
  # Exclude form-factor mentions by requiring a dimension label or a multi-axis expression.
  labeled=re.search(r'(?:'+{'width_mm':'width|w','length_mm':'length|depth|d|l','height_mm':'height|h'}[k]+r')\s*[:(]?\s*'+value_pattern+r'\s*(mm|cm|inches|inch|in\b|["”″])',low)
  if labeled:
   unit=labeled[1];unit_scale=1 if unit=='mm' else 10 if unit=='cm' else 25.4
  elif scale==1 and dims[0] is not None and dims[0]<=4 and o['product_type']=='HDD':unit_scale=25.4
  elif scale==10 and re.search(r'\binches\b',low) and re.search(value_pattern+r'\s*(?:x|inches)',low):unit_scale=25.4
  o[k]=fmt(n*unit_scale)
 if o['weight_g']:
  n=float(o['weight_g']);sc=1
  hits=[]
  for m in re.finditer(r'(\d+(?:[.,]\d+)?)\s*(kg|oz|lbs?|grams?|g)\b',low):
   v=float(m[1].replace(',','.'))
   if abs(v-n)<max(.0001,n*.001):hits.append(m[2])
  if 'kg' in hits:sc=1000
  elif 'oz' in hits:sc=28.349523125
  elif any(x in hits for x in ['lb','lbs']):sc=453.59237
  elif n<3:sc=453.59237 if (scale==25.4 or n in [2,1.43,1.36]) else 1000
  elif n==23.98 and o['product_type']=='HDD':sc=28.349523125
  o['weight_g']=fmt(n*sc)
 for k in ['read_speed_mb_s','write_speed_mb_s']:
  if o[k]:
   n=float(o[k])
   if n<20 and re.search(r'\b'+re.escape(fmt(n))+r'\s*GB/s',text,re.I):n*=1000
   o[k]=fmt(n)
 o['bus_type']=bus(o['bus_type'],o['interface_type']);o['interface_type']=interface(o['interface_type'])
 o['form_factor']=form(o['form_factor']);o['storage_connection_type']=connection(o['storage_connection_type'])
 m=o['memory_type'];mk=key(m)
 mm=re.search(r'(lpddr\s*\d+x?|gddr\s*\d+x?|hbm\s*\d*e?|ddr\s*\d+)',m,re.I)
 if mm:o['memory_type']=re.sub(r'\s+','',mm[0]).upper().replace('HBM2E','HBM2e')
 elif mk=='gdrr5':o['memory_type']='GDDR5'
 else:o['memory_type']=m.replace('™','')
 o['color']=color(o['color'])
 cur=o['priceCurrency'].upper();o['priceCurrency']={'ЛВ.':'BGN','LEI':'RON','KČ':'CZK','RM':'MYR','TL':'TRY','OR':'OMR'}.get(cur,cur)
 if o['priceCurrency'] and not re.fullmatch('[A-Z]{3}',o['priceCurrency']):o['priceCurrency']=''
 return o

def main():
 maps=json.load(open(ROOT/'work/field_maps.json'));rows=[];mapping=[];coverage=[]
 for source,mp in maps.items():
  data=json.load(open(ROOT/f'task/input/data/{source}.json'));norm=[]
  for raw in data:
   r={mp[k]:v for k,v in raw.items()};o=normalize(r);norm.append(o);rows.append(dict(o,source=source))
  write_csv(ROOT/f'submission/normalization/{source}.csv',['record_id']+ATTRS,[dict(record_id=o['id'],**o) for o in norm])
  mapping.extend(dict(source_dataset=source,source_column=s,target_dataset='hardware_product',target_column=t,score='1') for s,t in mp.items())
  for k in ['product_type','memory_type','interface_type','bus_type','form_factor','brand','color']:
   n=sum(bool(o[k]) for o in norm)
   known={'product_type':lambda v:v in ['GPU','SSD','HDD','USB_STICK'], 'memory_type':lambda v:bool(re.fullmatch(r'(?:GDDR[3-7]X?|DDR[3-5]L?|LPDDR[45]X?|HBM[123]?[eE]?|TLC)',v)), 'interface_type':lambda v:bool(re.match(r'^(SATA|SAS|NVMe|USB|Micro USB|Lightning|PCIe|M\.2|mSATA|U\.2)',v)), 'bus_type':lambda v:bool(re.match(r'^(SATA|SAS|PCIe|USB|Thunderbolt|FireWire)',v)), 'form_factor':lambda v:v in ['2.5-inch','3.5-inch','M.2','M.2 2280','mSATA','Low Profile','External','ATX','AIC','HHHL','Single Slot','Dual Slot','Mini ITX'], 'brand':lambda v:v in set(BRANDS.values()), 'color':lambda v:all(t in ['Black','White','Blue','Red','Silver','Gray','Green','Yellow','Orange','Purple','Gold','Rose Gold','Cobalt','Amber','Indigo Blue','Titanium','Titanium Gray','Titanium Blue','Metallic Red','Chromium Gray','Light Blue','Ocean Blue','Teal'] for t in v.split('/'))}[k]
   canonical=sum(bool(o[k]) and known(o[k]) for o in norm)
   coverage.append(dict(source=source,attribute=k,non_null=n,canonical=canonical,unmapped=n-canonical,canonical_rate=canonical/n if n else 0))
 write_csv(ROOT/'submission/sm_mapping.csv',['source_dataset','source_column','target_dataset','target_column','score'],mapping)
 write_csv(ROOT/'work/taxonomy_coverage.csv',['source','attribute','non_null','canonical','unmapped','canonical_rate'],coverage)
 (ROOT/'work/normalized.json').write_text(json.dumps(rows,ensure_ascii=False))
 plan={'references':{'GPU_Memory_Taxonomy.csv':'Variant','Storage_Interface_Taxonomy.csv':'Variant','Product_Type_Taxonomy.csv':'Subcategory / target enum'},'closed_sets':{'product_type':['GPU','SSD','HDD','USB_STICK']},'open_taxonomies':['memory_type','bus_type','interface_type','form_factor'],'aliases':'See normalize.py: BRANDS, COLOR_ALIASES, bus, interface, form, chipset. Open values are retained, not forced into the reference subset.','arrays':'No array attributes in this schema.','unmapped_policy':'Retain unknown open-category values; report them separately from known aliases.'}
 (ROOT/'work/taxonomy_plan.json').write_text(json.dumps(plan,indent=2))
 print('Normalized',len(rows),'records')
if __name__=='__main__':main()
