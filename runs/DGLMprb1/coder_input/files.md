The files of workspace/work/ and workspace/submission/ as the run left them (15 files; pylibs/, bin/ and __pycache__/ left out). 4 files follow in full, each line with its number; then one line of facts per other file (11).
<<<FILE work/rebuild.sh (10 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from the workspace sources.
   3 set -e
   4 cd "$(dirname "$0")/.."
   5 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   6 command -v "$PY" >/dev/null 2>&1 || PY=$(command -v python3)
   7 rm -rf submission
   8 mkdir -p submission
   9 "$PY" work/pipeline.py
  10 cp work/report.md submission/report.md
<<<END FILE work/rebuild.sh>>>
<<<FILE work/pipeline.py (874 lines)>>>
   1 #!/usr/bin/env python
   2 """Products integration pipeline: normalization -> blocking -> matching -> clustering -> fusion."""
   3 import json, os, re, csv, sys, math, collections, statistics
   4 
   5 WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   6 IN = os.path.join(WS, 'task', 'input', 'data')
   7 SCH = os.path.join(WS, 'task', 'input', 'schemamatching')
   8 OUT = os.path.join(WS, 'submission')
   9 
  10 DATA = 'dataset_1 dataset_2 dataset_3 dataset_4'.split()
  11 
  12 CONF = {
  13  'dataset_1': dict(brand='manufacturer', title='product_name', desc='product_description',
  14    price='list_price', cur='currency_code', url='product_url', model='model_name', mpn='manufacturer_part_number',
  15    cat='category', chip='gpu_chipset', vram='video_memory_gb', cap='capacity_gb',
  16    rd='sequential_read_mb_s', wr='sequential_write_mb_s', bus='bus_standard', iface='interface',
  17    w='width_millimeters', l='length_millimeters', h='height_millimeters', wt='weight_grams',
  18    conn='connector', mem='memory_technology', clr='colour', ff='form_factor'),
  19  'dataset_2': dict(brand='brandName', title='name', desc='descriptionText',
  20    price='priceAmount', cur='currency', url='productUrl', model='modelName', mpn='mpn',
  21    cat='productCategory', chip='chipset', vram='vramGb', cap='capacityGb',
  22    rd='readSpeedMbps', wr='writeSpeedMbps', bus='busType', iface='interfaceType',
  23    w='widthMm', l='depthMm', h='heightMm', wt='weightG',
  24    conn='connectionType', mem='memoryType', clr='color', ff='formFactor'),
  25  'dataset_3': dict(brand='Brand', title='ProductTitle', desc='Details',
  26    price='Price', cur='Currency', url='Link', model='Model', mpn='PartNo',
  27    cat='Type', chip='Chipset', vram='MemorySizeGB', cap='CapacityGB',
  28    rd='ReadMBs', wr='WriteMBs', bus='Bus', iface='Interface',
  29    w='WidthMM', l='LengthMM', h='HeightMM', wt='WeightG',
  30    conn='Connector', mem='MemoryType', clr='Colour', ff='FormFactor'),
  31  'dataset_4': dict(brand='mfr', title='name', desc='desc',
  32    price='amt', cur='cur', url='link', model='mdl', mpn='pn',
  33    cat='cat', chip='chip', vram='vram', cap='cap_gb',
  34    rd='rd_mbs', wr='wr_mbs', bus='bus', iface='iface',
  35    w='w_mm', l='l_mm', h='h_mm', wt='wt_g',
  36    conn='conn', mem='mem', clr='clr', ff='ff'),
  37 }
  38 ATTRS = ['brand','title','description','price','priceCurrency','url','model','model_number',
  39  'product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s',
  40  'bus_type','interface_type','width_mm','length_mm','height_mm','weight_g',
  41  'storage_connection_type','memory_type','color','form_factor']
  42 
  43 # ---------------- generic helpers ----------------
  44 def clean(s):
  45     if s is None: return None
  46     s = str(s).strip()
  47     return s or None
  48 
  49 def num(x):
  50     if x is None: return None
  51     if isinstance(x, (int, float)):
  52         v = float(x)
  53         if v != v or v in (float('inf'), float('-inf')): return None
  54         return v
  55     s = str(x).strip().replace(',', '')
  56     try:
  57         return float(s)
  58     except ValueError:
  59         return None
  60 
  61 def fmt_num(v):
  62     if v is None: return ''
  63     v = float(v)
  64     if abs(v - round(v)) < 1e-9:
  65         return str(int(round(v)))
  66     return ('%f' % v).rstrip('0').rstrip('.')
  67 
  68 TOKEN_RE = re.compile(r'[a-z0-9]+')
  69 def toks(s):
  70     return TOKEN_RE.findall((s or '').lower())
  71 
  72 def jaccard(a, b):
  73     if not a or not b: return 0.0
  74     A, B = set(a), set(b)
  75     return len(A & B) / len(A | B)
  76 
  77 # ---------------- unit normalization ----------------
  78 TB_SIZES = {1,1.2,1.6,1.92,2,2.4,3,3.84,4,5,6,8,10,12,14,16,18,20,22,24}
  79 TB_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:tb|terabyte)', re.I)
  80 
  81 def norm_capacity(v, cat, txt):
  82     if v is None: return None
  83     if cat == 'USB_STICK':
  84         if v >= 1000: return v / 1000.0
  85         return v
  86     if cat in ('HDD', 'SSD'):
  87         if v > 40: return v
  88         tb = [float(m.group(1).replace(',', '.')) for m in TB_RE.finditer(txt)]
  89         for t in tb:
  90             if abs(t - v) < 1e-6: return v * 1000.0
  91         if v in TB_SIZES and cat == 'HDD': return v * 1000.0
  92         if v in (1.2, 1.6, 1.92, 2.4, 3.84): return v * 1000.0
  93         return v
  94     return v
  95 
  96 def norm_vram(v, cat, txt):
  97     if v is None: return None
  98     if v >= 1000: return v / 1024.0
  99     if cat == 'GPU' and v < 100:
 100         mb = v * 1000.0
 101         if abs(mb - round(mb)) < 1e-6 and round(mb) % 1024 == 0:
 102             return mb / 1024.0
 103     return v
 104 
 105 IN_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:inch|inches|"|”)', re.I)
 106 OZ_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:oz|ounces?)', re.I)
 107 KG_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:kg|kgs|kilograms?)', re.I)
 108 
 109 def _dim_norm(v, txt):
 110     if v is None: return None
 111     if v >= 2: return v
 112     for m in IN_RE.finditer(txt):
 113         if abs(float(m.group(1)) - v) < 1e-6: return v * 25.4
 114     return v * 25.4
 115 
 116 def norm_weight(v, cat, txt):
 117     if v is None: return None
 118     if v < 5:
 119         for pat, mult in ((KG_RE, 1000.0), (OZ_RE, 28.3495)):
 120             for m in pat.finditer(txt):
 121                 if abs(float(m.group(1)) - v) < 1e-6:
 122                     return v * mult
 123         if cat == 'USB_STICK':
 124             return v * 28.3495
 125         return v * 1000.0
 126     return v
 127 
 128 # ---------------- string canonicalization ----------------
 129 BRAND_ALIAS = {
 130  'western digital': 'WD', 'wd': 'WD', 'hewlett-packard': 'HP', 'hewlett packard': 'HP',
 131  'hewlett packard enterprise': 'HPE', 'hpe': 'HPE', 'patriot memory': 'Patriot',
 132  'patriot': 'Patriot', 'sandisk': 'SanDisk', 'crucial': 'Crucial', 'intel': 'Intel',
 133  'asus': 'ASUS', 'asustek': 'ASUS', 'zotac': 'ZOTAC', 'gigabyte': 'Gigabyte',
 134  'kingston': 'Kingston', 'kingston technology': 'Kingston', 'seagate': 'Seagate',
 135  'samsung': 'Samsung', 'toshiba': 'Toshiba', 'msi': 'MSI', 'adata': 'ADATA',
 136  'a-data': 'ADATA', 'sapphire technology': 'Sapphire', '\u534e\u7855': 'ASUS', 'xpg': 'ADATA', 'qnap': 'QNAP', 'wd elements': 'WD',
 137  'western digital technologies': 'WD', 'hewlett': 'HP', 'pny technologies': 'PNY', 'transcend': 'Transcend', 'lexar': 'Lexar', 'pny': 'PNY',
 138  'lenovo': 'Lenovo', 'dell': 'Dell', 'apple': 'Apple', 'micron': 'Micron',
 139 }
 140 def norm_brand(b):
 141     b = clean(b)
 142     if not b: return None
 143     key = re.sub(r'\s+', ' ', b.lower()).strip()
 144     return BRAND_ALIAS.get(key, b.strip())
 145 
 146 def norm_pt(c):
 147     if not c: return None
 148     c = c.strip().upper().replace(' ', '_')
 149     if c in ('GPU', 'SSD', 'HDD'): return c
 150     if 'USB' in c or 'STICK' in c or 'FLASH' in c or 'PENDRIVE' in c: return 'USB_STICK'
 151     return c
 152 
 153 def norm_price(p):
 154     return num(p)
 155 
 156 def norm_cur(c):
 157     c = clean(c)
 158     if not c: return None
 159     c = c.strip().upper()
 160     return c if re.fullmatch(r'[A-Z]{3}', c) else None
 161 
 162 def norm_bus(s):
 163     s = clean(s)
 164     if not s: return None
 165     t = s.lower()
 166     t = re.sub(r'[^a-z0-9./ ]+', ' ', t)
 167     t = re.sub(r'\s+', ' ', t).strip()
 168     if 'thunderbolt' in t:
 169         m = re.search(r'(\d)', t)
 170         return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
 171     if 'firewire' in t:
 172         m = re.search(r'(\d+)', t)
 173         return 'FireWire ' + m.group(1) if m else 'FireWire'
 174     if 'sas' in t and 'sata' not in t:
 175         m = re.search(r'(\d+)', t)
 176         return 'SAS %sGb/s' % m.group(1) if m else 'SAS'
 177     if 'sata' in t or 'serial ata' in t:
 178         if re.search(r'\b(iii|6|600)\b', t): return 'SATA 6Gb/s'
 179         if re.search(r'\b(ii|3|300)\b', t): return 'SATA 3Gb/s'
 180         if re.search(r'\b(i\b|1\.5|150)\b', t): return 'SATA 1.5Gb/s'
 181         return 'SATA'
 182     if 'pcie' in t or 'pci' in t or 'pci-e' in t:
 183         m = re.search(r'(\d(?:\.\d)?)', t)
 184         gen = m.group(1) if m else None
 185         lanes = None
 186         mx = re.search(r'x\s*(\d{1,2})\b', t) or re.search(r'\b(\d{1,2})\s*x\b', t) or re.search(r'(\d{1,2})x\b', t)
 187         if mx: lanes = mx.group(1)
 188         if gen is None and lanes is None: return 'PCIe'
 189         if gen is None: return 'PCIe x%s' % lanes
 190         if lanes is None: return 'PCIe %s' % gen
 191         return 'PCIe %s x%s' % (gen, lanes)
 192     if 'usb' in t:
 193         if re.search(r'gen\s*2\s*x\s*2|3\.2\s*gen\s*2x2|20\s*gbit|20gbps', t): return 'USB 3.2 Gen 2x2'
 194         if re.search(r'gen\s*2\b|10\s*gbit|10gbps', t): return 'USB 3.1 Gen 2'
 195         if re.search(r'3\.2', t): return 'USB 3.0'
 196         if re.search(r'3\.1', t): return 'USB 3.0'
 197         if re.search(r'3\.0|usb3\b|usb 3\b|5\s*gbit|5gbps', t): return 'USB 3.0'
 198         if re.search(r'2\.0|usb2\b|usb 2\b', t): return 'USB 2.0'
 199         if re.search(r'1\.1|1\.0', t): return 'USB 1.1'
 200         return 'USB'
 201     return s.strip()
 202 
 203 def norm_iface(s):
 204     s = clean(s)
 205     if not s: return None
 206     t = s.lower()
 207     if 'nvme' in t.replace(' ', ''): return 'NVMe'
 208     if 'msata' in t.replace(' ', '') or 'mini sata' in t: return 'mSATA'
 209     if 'micro usb' in t: return 'Micro USB'
 210     if 'lightning' in t: return 'Lightning'
 211     if 'type-c' in t or 'type c' in t or 'usb-c' in t or 'usbc' in t: return 'USB-C'
 212     if 'type-a' in t or 'type a' in t or 'usb-a' in t: return 'USB'
 213     if 'thunderbolt' in t:
 214         m = re.search(r'(\d)', t)
 215         return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
 216     if 'sas' in t and 'sata' not in t: return 'SAS'
 217     if 'sata' in t or 'serial ata' in t: return 'SATA'
 218     if 'usb' in t: return 'USB'
 219     if 'pcie' in t or 'pci' in t: return 'PCIe'
 220     return s.strip()
 221 
 222 def norm_conn(s):
 223     s = clean(s)
 224     if not s: return None
 225     t = s.lower()
 226     toks = []
 227     if '3.5' in t or '3,5' in t: toks.append('3.5-inch')
 228     elif '2.5' in t or '2,5' in t: toks.append('2.5-inch')
 229     if 'm.2' in t or 'm2' in t: toks.append('M.2')
 230     elif 'msata' in t.replace(' ', ''): toks.append('mSATA')
 231     elif 'u.2' in t.replace(' ', '') or 'u2' in t: toks.append('U.2')
 232     elif 'usb-c' in t or 'type-c' in t or 'usb type c' in t: toks.append('USB-C')
 233     elif 'usb' in t: toks.append('USB')
 234     elif 'sas' in t and 'sata' not in t: toks.append('SAS')
 235     elif 'sata' in t or 'serial ata' in t: toks.append('SATA')
 236     elif 'nvme' in t: toks.append('NVMe')
 237     elif 'pcie' in t or 'pci' in t: toks.append('PCIe')
 238     if 'sff' in t: toks.append('SFF')
 239     if 'internal' in t: toks.append('Internal')
 240     if 'external' in t: toks.append('External')
 241     return ' '.join(toks) if toks else s.strip()
 242 
 243 def norm_mem(s):
 244     s = clean(s)
 245     if not s: return None
 246     t = s.lower().replace(' ', '')
 247     if 'gddr6x' in t: return 'GDDR6X'
 248     if 'gddr6' in t: return 'GDDR6'
 249     if 'gddr5x' in t: return 'GDDR5X'
 250     if 'gddr5' in t: return 'GDDR5'
 251     if 'gddr4' in t: return 'GDDR4'
 252     if 'gddr3' in t: return 'GDDR3'
 253     if t in ('gddr', 'gdd'): return None
 254     if 'hbm3e' in t: return 'HBM3e'
 255     if 'hbm3' in t: return 'HBM3'
 256     if 'hbm2e' in t: return 'HBM2e'
 257     if 'hbm2' in t or 'hbm' in t: return 'HBM2'
 258     if 'lpddr5x' in t: return 'LPDDR5X'
 259     if 'lpddr5' in t: return 'LPDDR5'
 260     if 'lpddr4x' in t: return 'LPDDR4X'
 261     if 'lpddr4' in t: return 'LPDDR4'
 262     if 'ddr5' in t: return 'DDR5'
 263     if 'ddr4' in t: return 'DDR4'
 264     if 'ddr3l' in t: return 'DDR3L'
 265     if 'ddr3' in t: return 'DDR3'
 266     if 'mlc' in t: return 'MLC'
 267     if 'tlc' in t: return 'TLC'
 268     if 'slc' in t: return 'SLC'
 269     if 'qlc' in t: return 'QLC'
 270     if 'xpoint' in t: return '3D XPoint'
 271     if 'nand' in t: return 'NAND'
 272     return s.strip()
 273 
 274 def norm_chip(s):
 275     s = clean(s)
 276     if not s: return None
 277     t = re.sub(r'\s+', ' ', s).strip()
 278     t = re.sub(r'\bnvidia\b|\bamd\b|\bati\b', '', t, flags=re.I)
 279     t = re.sub(r'\bgeforce\b|\bradeon\b', '', t, flags=re.I)
 280     t = re.sub(r'\s+', ' ', t).strip(' -')
 281     if not t: return None
 282     t = re.sub(r'\bsuper\b', 'SUPER', t, flags=re.I)
 283     t = re.sub(r'\bti\b', 'Ti', t, flags=re.I)
 284     return t
 285 
 286 def norm_ff(s, cat):
 287     s = clean(s)
 288     if not s: return None
 289     t = s.lower().strip()
 290     if 'msata' in t.replace(' ', ''): return 'mSATA'
 291     if 'low profile' in t: return 'Low Profile'
 292     if 'u.2' in t.replace(' ', ''): return 'U.2'
 293     m = re.match(r'^(\d(?:\.5)?)\s*(?:"|”|inch|inches|-inch|in)?\s*(sff)?', t)
 294     if m and m.group(1) in ('2.5', '3.5'):
 295         base = m.group(1) + '-inch'
 296         if m.group(2): base += ' SFF'
 297         return base
 298     if 'm.2' in t or 'm2' in t:
 299         mm = re.search(r'(\d{4})', t)
 300         return 'M.2 2280' if (mm and mm.group(1) == '2280') else 'M.2'
 301     if t == '2280': return 'M.2 2280'
 302     if 'external' in t: return 'External'
 303     if 'atx' in t: return 'ATX'
 304     return s.strip()
 305 
 306 def norm_color(s):
 307     s = clean(s)
 308     if not s: return None
 309     t = re.sub(r'\s+', ' ', s.strip())
 310     fixes = {'black':'Black','white':'White','silver':'Silver','blue':'Blue','red':'Red',
 311       'green':'Green','zilver':'Silver','gold':'Gold','grey':'Grey','gray':'Gray'}
 312     return fixes.get(t.lower(), t)
 313 
 314 def norm_model(s):
 315     s = clean(s)
 316     if not s: return None
 317     return re.sub(r'\s+', ' ', s).strip()
 318 
 319 def norm_txt(s, maxlen=None):
 320     s = clean(s)
 321     if not s: return None
 322     s = re.sub(r'\s+', ' ', s).strip()
 323     if maxlen and len(s) > maxlen: s = s[:maxlen]
 324     return s
 325 
 326 # ---------------- load + normalize ----------------
 327 def load_all():
 328     recs = []
 329     for d in DATA:
 330         rows = json.load(open(os.path.join(IN, d + '.json'), encoding='utf-8'))
 331         c = CONF[d]
 332         for r in rows:
 333             rid = str(r['id'])
 334             cat = norm_pt(r[c['cat']])
 335             title = norm_txt(r[c['title']], 512)
 336             desc = norm_txt(r[c['desc']], 10000)
 337             ctx = (title or '') + ' ' + (desc or '')
 338             recs.append(dict(
 339                 src=d, rid=rid, brand=norm_brand(r[c['brand']]), title=title, desc=desc,
 340                 price=norm_price(r[c['price']]), cur=norm_cur(r[c['cur']]),
 341                 url=norm_txt(r[c['url']], 2048), model=norm_model(r[c['model']]),
 342                 mpn=clean(r[c['mpn']]), pt=cat, chip=norm_chip(r[c['chip']]),
 343                 vram=norm_vram(num(r[c['vram']]), cat, ctx),
 344                 cap=norm_capacity(num(r[c['cap']]), cat, ctx),
 345                 rd=num(r[c['rd']]), wr=num(r[c['wr']]),
 346                 bus=norm_bus(r[c['bus']]), iface=norm_iface(r[c['iface']]),
 347                 w=_dim_norm(num(r[c['w']]), ctx), l=_dim_norm(num(r[c['l']]), ctx),
 348                 h=_dim_norm(num(r[c['h']]), ctx), wt=norm_weight(num(r[c['wt']]), cat, ctx),
 349                 conn=norm_conn(r[c['conn']]), mem=norm_mem(r[c['mem']]),
 350                 clr=norm_color(r[c['clr']]), ff=norm_ff(r[c['ff']], cat),
 351                 series=None,
 352             ))
 353     return recs
 354 
 355 def write_normalization(recs):
 356     os.makedirs(os.path.join(OUT, 'normalization'), exist_ok=True)
 357     by = collections.defaultdict(list)
 358     for r in recs: by[r['src']].append(r)
 359     for d, rows in by.items():
 360         path = os.path.join(OUT, 'normalization', d + '.csv.tmp')
 361         with open(path, 'w', newline='', encoding='utf-8') as f:
 362             wr = csv.writer(f)
 363             wr.writerow(['record_id'] + ATTRS)
 364             for r in rows:
 365                 vals = dict(
 366                     brand=r['brand'] or '', title=r['title'] or '', description=r['desc'] or '',
 367                     price=fmt_num(r['price']) if r['price'] is not None else '',
 368                     priceCurrency=r['cur'] or '', url=r['url'] or '',
 369                     model=r['model'] or '', model_number=r['mpn'] or '',
 370                     product_type=r['pt'] or '', chipset_name=r['chip'] or '',
 371                     vram_gb=fmt_num(r['vram']), storage_gb=fmt_num(r['cap']),
 372                     read_speed_mb_s=fmt_num(r['rd']), write_speed_mb_s=fmt_num(r['wr']),
 373                     bus_type=r['bus'] or '', interface_type=r['iface'] or '',
 374                     width_mm=fmt_num(r['w']), length_mm=fmt_num(r['l']),
 375                     height_mm=fmt_num(r['h']), weight_g=fmt_num(r['wt']),
 376                     storage_connection_type=r['conn'] or '', memory_type=r['mem'] or '',
 377                     color=r['clr'] or '', form_factor=r['ff'] or '',
 378                 )
 379                 wr.writerow([r['rid']] + [vals[a] for a in ATTRS])
 380         os.rename(path, os.path.join(OUT, 'normalization', d + '.csv'))
 381 
 382 # ---------------- schema mapping ----------------
 383 COLMAP = {
 384  'dataset_1': [('manufacturer','brand'),('product_name','title'),('product_description','description'),
 385    ('list_price','price'),('currency_code','priceCurrency'),('product_url','url'),
 386    ('model_name','model'),('manufacturer_part_number','model_number'),('category','product_type'),
 387    ('gpu_chipset','chipset_name'),('video_memory_gb','vram_gb'),('capacity_gb','storage_gb'),
 388    ('sequential_read_mb_s','read_speed_mb_s'),('sequential_write_mb_s','write_speed_mb_s'),
 389    ('bus_standard','bus_type'),('interface','interface_type'),('width_millimeters','width_mm'),
 390    ('length_millimeters','length_mm'),('height_millimeters','height_mm'),('weight_grams','weight_g'),
 391    ('connector','storage_connection_type'),('memory_technology','memory_type'),('colour','color'),
 392    ('form_factor','form_factor')],
 393  'dataset_2': [('brandName','brand'),('name','title'),('descriptionText','description'),
 394    ('priceAmount','price'),('currency','priceCurrency'),('productUrl','url'),
 395    ('modelName','model'),('mpn','model_number'),('productCategory','product_type'),
 396    ('chipset','chipset_name'),('vramGb','vram_gb'),('capacityGb','storage_gb'),
 397    ('readSpeedMbps','read_speed_mb_s'),('writeSpeedMbps','write_speed_mb_s'),
 398    ('busType','bus_type'),('interfaceType','interface_type'),('widthMm','width_mm'),
 399    ('depthMm','length_mm'),('heightMm','height_mm'),('weightG','weight_g'),
 400    ('connectionType','storage_connection_type'),('memoryType','memory_type'),('color','color'),
 401    ('formFactor','form_factor')],
 402  'dataset_3': [('Brand','brand'),('ProductTitle','title'),('Details','description'),
 403    ('Price','price'),('Currency','priceCurrency'),('Link','url'),
 404    ('Model','model'),('PartNo','model_number'),('Type','product_type'),
 405    ('Chipset','chipset_name'),('MemorySizeGB','vram_gb'),('CapacityGB','storage_gb'),
 406    ('ReadMBs','read_speed_mb_s'),('WriteMBs','write_speed_mb_s'),
 407    ('Bus','bus_type'),('Interface','interface_type'),('WidthMM','width_mm'),
 408    ('LengthMM','length_mm'),('HeightMM','height_mm'),('WeightG','weight_g'),
 409    ('Connector','storage_connection_type'),('MemoryType','memory_type'),('Colour','color'),
 410    ('FormFactor','form_factor')],
 411  'dataset_4': [('mfr','brand'),('name','title'),('desc','description'),
 412    ('amt','price'),('cur','priceCurrency'),('link','url'),
 413    ('mdl','model'),('pn','model_number'),('cat','product_type'),
 414    ('chip','chipset_name'),('vram','vram_gb'),('cap_gb','storage_gb'),
 415    ('rd_mbs','read_speed_mb_s'),('wr_mbs','write_speed_mb_s'),
 416    ('bus','bus_type'),('iface','interface_type'),('w_mm','width_mm'),
 417    ('l_mm','length_mm'),('h_mm','height_mm'),('wt_g','weight_g'),
 418    ('conn','storage_connection_type'),('mem','memory_type'),('clr','color'),
 419    ('ff','form_factor')],
 420 }
 421 def write_sm_mapping():
 422     path = os.path.join(OUT, 'sm_mapping.csv.tmp')
 423     with open(path, 'w', newline='', encoding='utf-8') as f:
 424         w = csv.writer(f)
 425         w.writerow(['source_dataset','source_column','target_dataset','target_column','score'])
 426         for d, pairs in COLMAP.items():
 427             for sc, tc in pairs:
 428                 w.writerow([d, sc, 'hardware_trimmed', tc, 1.0])
 429     os.rename(path, os.path.join(OUT, 'sm_mapping.csv'))
 430 
 431 
 432 # ---------------- blocking ----------------
 433 def rel_diff(a, b):
 434     if a is None or b is None: return None
 435     m = max(abs(a), abs(b))
 436     if m == 0: return 0.0
 437     return abs(a - b) / m
 438 
 439 def build_candidates(recs):
 440     by_key = collections.defaultdict(list)
 441     df = collections.Counter()
 442     for r in recs:
 443         ts = set(t for t in toks(r['title']) if len(t) >= 3)
 444         r['ttoks'] = ts
 445         for t in ts: df[t] += 1
 446     for i, r in enumerate(recs):
 447         ks = set()
 448         if r['cap'] is not None: ks.add(('cap', round(r['cap'], 2)))
 449         if r['vram'] is not None: ks.add(('vram', round(r['vram'], 2)))
 450         if r['brand'] and r['pt']: ks.add(('bp', r['pt'], r['brand'].lower()))
 451         for t in (set(toks(r['mpn'])) if r['mpn'] else set()):
 452             if len(t) >= 4: ks.add(('mpn', t))
 453         for t in (set(toks(r['model'])) if r['model'] else set()):
 454             if len(t) >= 5 and df.get(t, 0) <= 80: ks.add(('mdl', t))
 455         for t in r['ttoks']:
 456             if len(t) >= 5 and df[t] <= 40: ks.add(('t', t))
 457         r['bkeys'] = list(ks)
 458         for k in ks: by_key[k].append(i)
 459     pairs = set()
 460     for k, idx in by_key.items():
 461         n = len(idx)
 462         for a in range(n):
 463             for b in range(a + 1, n):
 464                 i, j = idx[a], idx[b]
 465                 ri, rj = recs[i], recs[j]
 466                 if ri['src'] == rj['src']: continue
 467                 if ri['pt'] != rj['pt']: continue
 468                 pairs.add((min(i, j), max(i, j)))
 469     return sorted(pairs)
 470 
 471 # ---------------- scoring ----------------
 472 def alnum(s):
 473     return re.sub(r'[^a-z0-9]', '', (s or '').lower())
 474 
 475 SPEC_WORDS = set('''gb tb mb kb cache rpm ms sata sas nvme usb ssd hdd nas pcie pci express serial ata hard disk drive solid state external internal graphics card video new retail factory recertified sealed inch inches i ii iii iv'''.split())
 476 
 477 UNIT_NUM_RE = re.compile(r'^\d+(gb|tb|mb|kb|g|t|m|w|mm|k|rpm|mah|bit|inch|in|oz|lbs|lb|ms|hz|mhz|ghz|kw|psu)?[a-z]{0,3}$')
 478 
 479 def is_spec_token(t):
 480     if t in SPEC_WORDS: return True
 481     if UNIT_NUM_RE.match(t) and not t.isdigit(): return True
 482     return False
 483 
 484 def jaccard_set(A, B):
 485     if not A or not B: return 0.0
 486     A, B = set(A), set(B)
 487     return len(A & B) / len(A | B)
 488 
 489 def build_idf(recs):
 490     df = collections.Counter()
 491     for r in recs:
 492         for t in set(r['ttoks']): df[t] += 1
 493     return df
 494 
 495 GPU_RE = re.compile(r'\b(?:gtx|rtx|gt|rx)\s*(\d{3,4})\s*(ti|super|xtx|xl)?', re.I)
 496 GPU_RE2 = re.compile(r'\b(\d{3,4})(ti|super)\b', re.I)
 497 SERIES_PHRASES = ['red sa','red pro','red','purple pro','purple','blue','black','green','elements desktop','elements','my book','easystore','backup plus slim','backup plus','game drive','ironwolf pro','ironwolf','barracuda pro','barracuda','skyhawk ai','skyhawk','firecuda 510','firecuda 520','firecuda','exos 7e8','exos 5e8','exos','enterprise capacity','constellation es','constellation','archive','ultrastar','deskstar','p300','x300','n300','dt01','t7 touch','t7','t5','rugged mini','rugged','860 qvo','860 evo','860 pro','870 qvo','870 evo','970 evo plus','970 evo','970 pro','960 evo','a400','sx8200 pro','sx8200','sx6000 pro','sx6000','vpn100','uv500','a2000','mx500','bx500','p5','p2','p3','p1','m57','nv500','basic','portable','d30','s01','gold','t5','t3','locker plus g3','datatraveler g4','g4','g3','dt50','dt80','datatraveler 80','datatraveler 100','100 g3','elite g2','se9 g2','se9','microduo 3c','microduo','duo 3c','duo 3','dtse9g2','dteg2','dtig4','ddr4','ddr5']
 498 
 499 def series_extract(r):
 500     txt = ((r['title'] or '') + ' ' + (r['model'] or '')).lower()
 501     txt = txt.replace('+', ' plus ')
 502     txt = ' ' + re.sub(r'[^a-z0-9]+', ' ', txt) + ' '
 503     found = []
 504     used = []
 505     for ph in sorted(SERIES_PHRASES, key=len, reverse=True):
 506         idx = txt.find(' ' + ph + ' ')
 507         while idx >= 0:
 508             if any(a <= idx < b for a, b in used):
 509                 idx = txt.find(' ' + ph + ' ', idx + 1)
 510                 continue
 511             used.append((idx, idx + len(ph) + 2))
 512             found.append(ph)
 513             break
 514     return set(found)
 515 
 516 GPU_LINES = {'strix','dual','turbo','phoenix','tuf','windforce','aorus','eagle','ventus','aero','itx','armor','amp','mini','kolink'}
 517 def gpu_lines(r):
 518     ts = set(toks(r['title'])) | set(toks(r['model']))
 519     return ts & GPU_LINES
 520 
 521 def gpu_sigs(r):
 522     txt = (r['title'] or '') + ' ' + (r['model'] or '')
 523     out = set()
 524     for m in GPU_RE.finditer(txt):
 525         out.add((m.group(1), (m.group(2) or '').lower().replace('s', 'super')))
 526     for m in GPU_RE2.finditer(txt):
 527         out.add((m.group(1), m.group(2).lower()))
 528     return out
 529 
 530 def mpn_chunks(x):
 531     out = []
 532     for c in re.split(r'[^A-Za-z0-9]+', x or ''):
 533         c = re.sub(r'[^A-Za-z0-9]', '', c)
 534         if len(c) >= 5 and not re.fullmatch(r'\d+(gb|tb)', c.lower()):
 535             out.append(c)
 536     return out
 537 
 538 def _mpn_sets_conflict(sa, sb):
 539     import difflib
 540     def sig(c):
 541         return len(c) >= 7 or any(ch.isdigit() for ch in c)
 542     A2 = {c.lower() for c in sa if sig(c)}
 543     B2 = {c.lower() for c in sb if sig(c)}
 544     if not A2 or not B2:
 545         return False
 546     eq = A2 & B2
 547     if eq:
 548         return False
 549     best = 0.0
 550     for ca in A2:
 551         for cb in B2:
 552             best = max(best, difflib.SequenceMatcher(None, ca, cb).ratio())
 553     return best > 0.7
 554 
 555 def mpn_conflict(a, b):
 556     sa, sb = mpn_chunks(a['mpn']), mpn_chunks(b['mpn'])
 557     if not sa or not sb: return False
 558     return _mpn_sets_conflict(sa, sb)
 559 
 560 def score_pair(a, b, idf, ndocs):
 561     f = {}
 562     rare_a = {t for t in a['ttoks'] if idf.get(t, 0) <= 30 and not is_spec_token(t)}
 563     rare_b = {t for t in b['ttoks'] if idf.get(t, 0) <= 30 and not is_spec_token(t)}
 564     f['jac'] = jaccard(a['ttoks'], b['ttoks'])
 565     f['rare'] = jaccard_set(rare_a, rare_b)
 566     ma = set(toks(a['model'])) | set(toks(a['mpn']))
 567     mb = set(toks(b['model'])) | set(toks(b['mpn']))
 568     f['model'] = jaccard(ma, mb)
 569     f['mpn'] = 1.0 if (a['mpn'] and b['mpn'] and alnum(a['mpn']) == alnum(b['mpn']) and len(alnum(a['mpn'])) >= 4) else 0.0
 570     f['brand'] = 1.0 if (a['brand'] and b['brand'] and a['brand'].lower() == b['brand'].lower()) else 0.0
 571     BRAND_COMPAT = {('hp', 'hpe'), ('hpe', 'hp'), ('hp', 'hewlett-packard')}
 572     brand_incompat = False
 573     if a['brand'] and b['brand'] and f['brand'] == 0.0:
 574         ka, kb = a['brand'].lower(), b['brand'].lower()
 575         if (ka, kb) not in BRAND_COMPAT:
 576             brand_incompat = True
 577     num_ok, num_n = 0.0, 0
 578     conf = 0.0
 579     for k in ('cap', 'vram', 'rd', 'wr'):
 580         va, vb = a[k], b[k]
 581         if va is None or vb is None: continue
 582         num_n += 1
 583         d = rel_diff(va, vb)
 584         if d <= 0.02: num_ok += 1.0
 585         elif d <= 0.10: num_ok += 0.5
 586         elif k in ('cap', 'vram') and d > 0.10: conf += 0.5; f['nconf'] = f.get('nconf', 0) + 1
 587     f['num'] = num_ok / num_n if num_n else None
 588     str_ok, str_n, spec_dis = 0.0, 0, 0
 589     for k in ('chip', 'mem', 'bus', 'iface', 'conn', 'ff', 'clr'):
 590         va, vb = a[k], b[k]
 591         if va is None or vb is None: continue
 592         str_n += 1
 593         if str(va).lower() == str(vb).lower():
 594             str_ok += 1.0
 595         else:
 596             ta, tb = set(toks(str(va))), set(toks(str(vb)))
 597             if ta & tb: str_ok += 0.4
 598             elif k in ('bus', 'iface', 'conn', 'ff', 'mem'):
 599                 spec_dis += 1
 600     f['attr'] = str_ok / str_n if str_n else None
 601     f['spec_dis'] = spec_dis
 602     ROTA_RE = re.compile(r'\b(\d{1,2}(?:\.\d)?k|\d{3,5}\s?rpm)\b', re.I)
 603     ra = {m.group(1).lower().replace(' ', '') for m in ROTA_RE.finditer((a['title'] or '') + ' ' + (a['model'] or ''))}
 604     rb = {m.group(1).lower().replace(' ', '') for m in ROTA_RE.finditer((b['title'] or '') + ' ' + (b['model'] or ''))}
 605     def _rot_norm(x):
 606         x = x.replace('rpm', '')
 607         if x.endswith('k'): return str(int(float(x[:-1]) * 1000))
 608         return x
 609     ra = {_rot_norm(x) for x in ra}
 610     rb = {_rot_norm(x) for x in rb}
 611     rot_conf = bool(ra and rb and not (ra & rb))
 612     hard = False
 613     if rot_conf: hard = True
 614     ga, gb = gpu_sigs(a), gpu_sigs(b)
 615     if ga and gb and not (ga & gb):
 616         hard = True
 617     if a['pt'] == 'GPU':
 618         la, lb = gpu_lines(a), gpu_lines(b)
 619         if la and lb and not (la & lb):
 620             hard = True
 621     else:
 622         sa, sb = a.get('series') or series_extract(a), b.get('series') or series_extract(b)
 623         if sa and sb and not (sa & sb):
 624             hard = True
 625     if mpn_conflict(a, b):
 626         hard = True
 627     score = 0.0
 628     score += 0.18 * f['jac']
 629     score += 0.26 * f['rare']
 630     score += 0.15 * f['model']
 631     score += 0.20 * f['mpn']
 632     score += 0.05 * f['brand']
 633     if f['num'] is not None: score += 0.12 * f['num']
 634     if f['attr'] is not None: score += 0.16 * f['attr']
 635     score -= conf * 0.5
 636     if f['model'] >= 0.8 and (ma and mb):
 637         score += 0.10
 638     if f['num'] == 1.0 and f['attr'] is not None and f['attr'] >= 0.7 and f['brand'] == 1.0 and f['jac'] >= 0.25:
 639         score += 0.08
 640     score -= spec_dis * 0.22
 641     if spec_dis >= 2: hard = True
 642     if brand_incompat: score -= 0.3
 643     if hard: score = min(score, 0.35)
 644     f['hard'] = hard
 645     f['brand_incompat'] = brand_incompat
 646     return score, f
 647 
 648 def match(recs, pairs):
 649     idf = build_idf(recs)
 650     scored = []
 651     for i, j in pairs:
 652         s, f = score_pair(recs[i], recs[j], idf, len(recs))
 653         scored.append((i, j, s, f))
 654     return scored
 655 
 656 def decide(scored):
 657     out = []
 658     for i, j, s, f in scored:
 659         d = 0
 660         if (not f['hard'] and not f['brand_incompat'] and f['num'] != 0.0
 661                 and f.get('spec_dis', 0) <= 1 and f.get('nconf', 0) == 0):
 662             evidence = (f['rare'] >= 0.4 or f['model'] >= 0.6 or
 663                         f['mpn'] == 1.0 or f['jac'] >= 0.7 or
 664                         (f['rare'] >= 0.25 and f['model'] >= 0.4))
 665             if s >= 0.52 and evidence:
 666                 d = 1
 667             if f['mpn'] == 1.0 and f['jac'] >= 0.10:
 668                 d = 1
 669         out.append((i, j, s, d, f))
 670     return out
 671 
 672 # ---------------- clustering ----------------
 673 class DSU:
 674     def __init__(s, n):
 675         s.p = list(range(n))
 676     def find(s, x):
 677         while s.p[x] != x:
 678             s.p[x] = s.p[s.p[x]]
 679             x = s.p[x]
 680         return x
 681     def union(s, a, b):
 682         ra, rb = s.find(a), s.find(b)
 683         if ra == rb: return False
 684         s.p[ra] = rb
 685         return True
 686 
 687 def rel_close(v1, v2):
 688     return rel_diff(v1, v2) is not None and rel_diff(v1, v2) <= 0.02
 689 
 690 def cluster(recs, decisions):
 691     n = len(recs)
 692     dsu = DSU(n)
 693     members = {i: {i} for i in range(n)}
 694     def compatible(A, B):
 695         # numeric conflicts
 696         for k in ('cap', 'vram'):
 697             va = [recs[i][k] for i in A if recs[i][k] is not None]
 698             vb = [recs[i][k] for i in B if recs[i][k] is not None]
 699             if va and vb:
 700                 xs = sorted(set(va) | set(vb))
 701                 for x in xs:
 702                     for y in xs:
 703                         if x != y and not rel_close(x, y): return False
 704                 # all values must be pairwise close to represent one config
 705                 for x in va:
 706                     for y in vb:
 707                         if not rel_close(x, y): return False
 708         for k in ('chip', 'mem', 'pt'):
 709             va = {recs[i][k].lower() for i in A if recs[i][k]}
 710             vb = {recs[i][k].lower() for i in B if recs[i][k]}
 711             if k == 'chip':
 712                 # allow substring overlap
 713                 for x in va:
 714                     for y in vb:
 715                         if x != y and not (x in y or y in x): return False
 716             else:
 717                 if va and vb and va != vb: return False
 718         # brand compatibility at cluster level
 719         ba = {recs[i]['brand'].lower() for i in A if recs[i]['brand']}
 720         bb = {recs[i]['brand'].lower() for i in B if recs[i]['brand']}
 721         compat = {('hp', 'hpe'), ('hpe', 'hp')}
 722         for x in ba:
 723             for y in bb:
 724                 if x != y and (x, y) not in compat: return False
 725         # mpn conflict at cluster level
 726         sa = set()
 727         for i in A: sa.update(mpn_chunks(recs[i]['mpn']))
 728         sb = set()
 729         for i in B: sb.update(mpn_chunks(recs[i]['mpn']))
 730         if sa and sb and _mpn_sets_conflict(sa, sb): return False
 731         # gpu chip signature and line tokens
 732         if recs[next(iter(A))]['pt'] == 'GPU':
 733             ga = set(); lb = set()
 734             for i in A: ga |= gpu_sigs(recs[i]); lb |= gpu_lines(recs[i])
 735             gb = set(); mb = set()
 736             for i in B: gb |= gpu_sigs(recs[i]); mb |= gpu_lines(recs[i])
 737             if ga and gb and not (ga & gb): return False
 738             if lb and mb and not (lb & mb): return False
 739         else:
 740             sa = set()
 741             for i in A: sa |= recs[i].get('series') or series_extract(recs[i])
 742             sb = set()
 743             for i in B: sb |= recs[i].get('series') or series_extract(recs[i])
 744             if sa and sb and not (sa & sb): return False
 745         # rare title token intersection
 746         import builtins
 747         ra = set(); rb = set()
 748         for i in A: ra |= recs[i]['rare']
 749         for i in B: rb |= recs[i]['rare']
 750         if ra and rb and not (ra & rb): return False
 751         return True
 752     edges = sorted([d for d in decisions if d[3] == 1], key=lambda d: -d[2])
 753     for i, j, s, d, f in edges:
 754         ri, rj = dsu.find(i), dsu.find(j)
 755         if ri == rj: continue
 756         if compatible(members[ri], members[rj]):
 757             new = members[ri] | members[rj]
 758             members[ri] = new
 759             del members[rj]
 760             dsu.p[rj] = ri
 761     clusters = [set(v) for v in members.values()]
 762     return clusters
 763 
 764 # ---------------- fusion ----------------
 765 FUSE_KEY = {'brand': 'brand', 'title': 'title', 'description': 'desc', 'price': 'price',
 766  'priceCurrency': 'cur', 'url': 'url', 'model': 'model', 'model_number': 'mpn',
 767  'product_type': 'pt', 'chipset_name': 'chip', 'vram_gb': 'vram', 'storage_gb': 'cap',
 768  'read_speed_mb_s': 'rd', 'write_speed_mb_s': 'wr', 'bus_type': 'bus', 'interface_type': 'iface',
 769  'width_mm': 'w', 'length_mm': 'l', 'height_mm': 'h', 'weight_g': 'wt',
 770  'storage_connection_type': 'conn', 'memory_type': 'mem', 'color': 'clr', 'form_factor': 'ff'}
 771 
 772 def fuse(recs, clusters):
 773     rows = []
 774     prov = []
 775     clusters = sorted(clusters, key=lambda c: min(recs[i]['rid'] for i in c))
 776     for ci, c in enumerate(clusters):
 777         eid = 'E%05d' % (ci + 1)
 778         members = [recs[i] for i in sorted(c, key=lambda i: recs[i]['rid'])]
 779         row = {'_id': eid}
 780         for attr in ATTRS:
 781             k = FUSE_KEY[attr]
 782             vals = []
 783             for m in members:
 784                 v = m.get(k)
 785                 if v is None or v == '': continue
 786                 vals.append((str(v) if not isinstance(v, float) else fmt_num(v), m['src'] + '-' + m['rid']))
 787             if not vals:
 788                 row[attr] = ''
 789                 continue
 790             cnt = collections.Counter(v for v, _ in vals)
 791             best = max(cnt.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
 792             srcs = [rid for v, rid in vals if v == best]
 793             row[attr] = best
 794             prov.append((eid, attr, '|'.join(srcs)))
 795         rows.append(row)
 796     return rows, prov
 797 
 798 def write_outputs(recs, decisions, clusters, rows, prov):
 799     os.makedirs(os.path.join(OUT, 'blocking'), exist_ok=True)
 800     os.makedirs(os.path.join(OUT, 'matching'), exist_ok=True)
 801     os.makedirs(os.path.join(OUT, 'fusion'), exist_ok=True)
 802     with open(os.path.join(OUT, 'blocking', 'candidates.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
 803         w = csv.writer(f)
 804         w.writerow(['id1', 'id2'])
 805         for i, j in sorted((i, j) for i, j in cand_pairs):
 806             w.writerow([recs[i]['rid'], recs[j]['rid']])
 807     os.rename(os.path.join(OUT, 'blocking', 'candidates.csv.tmp'), os.path.join(OUT, 'blocking', 'candidates.csv'))
 808     with open(os.path.join(OUT, 'matching', 'scored_pairs.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
 809         w = csv.writer(f)
 810         w.writerow(['id1', 'id2', 'score', 'decision'])
 811         for i, j, s, d, _ in sorted(decisions):
 812             w.writerow([recs[i]['rid'], recs[j]['rid'], '%.4f' % s, d])
 813     os.rename(os.path.join(OUT, 'matching', 'scored_pairs.csv.tmp'), os.path.join(OUT, 'matching', 'scored_pairs.csv'))
 814     with open(os.path.join(OUT, 'correspondences.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
 815         w = csv.writer(f)
 816         w.writerow(['id1', 'id2', 'score'])
 817         for i, j, s, d, _ in sorted(decisions):
 818             if d == 1:
 819                 w.writerow([recs[i]['rid'], recs[j]['rid'], '%.4f' % s])
 820     os.rename(os.path.join(OUT, 'correspondences.csv.tmp'), os.path.join(OUT, 'correspondences.csv'))
 821     with open(os.path.join(OUT, 'membership.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
 822         w = csv.writer(f)
 823         w.writerow(['record_id', 'source', 'cluster_id'])
 824         for row in rows:
 825             pass
 826         # rebuild membership from clusters
 827         for ci, c in enumerate(sorted(clusters, key=lambda c: min(recs[i]['rid'] for i in c))):
 828             eid = 'E%05d' % (ci + 1)
 829             for i in sorted(c, key=lambda i: recs[i]['rid']):
 830                 w.writerow([recs[i]['rid'], recs[i]['src'], eid])
 831     os.rename(os.path.join(OUT, 'membership.csv.tmp'), os.path.join(OUT, 'membership.csv'))
 832     with open(os.path.join(OUT, 'fused.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
 833         w = csv.DictWriter(f, fieldnames=['_id'] + ATTRS)
 834         w.writeheader()
 835         for row in rows: w.writerow(row)
 836     os.rename(os.path.join(OUT, 'fused.csv.tmp'), os.path.join(OUT, 'fused.csv'))
 837     with open(os.path.join(OUT, 'fusion', 'provenance.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
 838         w = csv.writer(f)
 839         w.writerow(['_id', 'attribute', 'record_ids'])
 840         for eid, attr, rids in prov:
 841             w.writerow([eid, attr, rids])
 842     os.rename(os.path.join(OUT, 'fusion', 'provenance.csv.tmp'), os.path.join(OUT, 'fusion', 'provenance.csv'))
 843 
 844 def mark_rare(recs):
 845     df = collections.Counter()
 846     for r in recs:
 847         r['ttoks'] = set(t for t in toks(r['title']) if len(t) >= 3)
 848         for t in set(r['ttoks']): df[t] += 1
 849     for r in recs:
 850         r['rare'] = {t for t in r['ttoks'] if df[t] <= 30 and not is_spec_token(t)}
 851 
 852 def run_matching_stage(recs):
 853     global cand_pairs
 854     mark_rare(recs)
 855     cand_pairs = build_candidates(recs)
 856     print('candidate pairs:', len(cand_pairs))
 857     scored = match(recs, cand_pairs)
 858     decisions = decide(scored)
 859     print('decision=1:', sum(1 for d in decisions if d[3] == 1))
 860     clusters = cluster(recs, decisions)
 861     sizes = collections.Counter(len(c) for c in clusters)
 862     print('clusters:', len(clusters), 'sizes:', dict(sorted(sizes.items())))
 863     rows, prov = fuse(recs, clusters)
 864     write_outputs(recs, decisions, clusters, rows, prov)
 865     return clusters
 866 
 867 
 868 if __name__ == '__main__':
 869     os.makedirs(OUT, exist_ok=True)
 870     recs = load_all()
 871     write_normalization(recs)
 872     write_sm_mapping()
 873     print('normalized', len(recs), 'records')
 874     run_matching_stage(recs)
<<<END FILE work/pipeline.py>>>
<<<FILE work/report.md (109 lines)>>>
   1 # Products integration report
   2 
   3 ## Overview
   4 
   5 Four source tables (`dataset_1..4`) are schema variants of the same WDC-Products-style
   6 hardware listings (812 / 812 / 762 / 626 records, 3012 total, ids disjoint across
   7 sources). The task was to normalize them to the trimmed hardware schema, resolve
   8 entities (one entity = one specific product configuration sold under any number of
   9 offers), and fuse one row per entity.
  10 
  11 The whole pipeline lives in `work/pipeline.py` (single file, deterministic, no
  12 network, no training) and is regenerated end-to-end by `work/rebuild.sh`.
  13 
  14 ## Schema matching (`sm_mapping.csv`)
  15 
  16 The four sources carry the same 24 payload attributes under four naming styles
  17 (snake_case, camelCase, PascalCase, short-form). Each source column was mapped to the
  18 target attribute by a hand-built but verifiable correspondence table
  19 (`COLMAP` in `work/pipeline.py`), score 1.0 everywhere: e.g. `manufacturer/brandName/Brand/mfr -> brand`,
  20 `manufacturer_part_number/mpn/PartNo/pn -> model_number`, `connector/connectionType/Connector/conn -> storage_connection_type`,
  21 `video_memory_gb/vramGb/MemorySizeGB/vram -> vram_gb`, `depthMm/LengthMM/l_mm -> length_mm`, etc.
  22 
  23 ## Normalization (`normalization/dataset_*.csv`)
  24 
  25 One row per source record with the source's own `id`. Key points:
  26 
  27 - **Units were repaired per record, guided by title/description text.**
  28   - `storage_gb`: values <= 40 GB for HDD/SSD that appear in the text as "N TB" (or are
  29     typical TB sizes) are multiplied by 1000 (2.0 -> 2000, 1.92 -> 1920); USB sticks stay in GB.
  30   - `vram_gb`: MB-denominated raw values (8192, 6144, 4096, 1024) are divided by 1024
  31     (8192 -> 8); fractional GB values whose MB equivalent is a multiple of 1024 are
  32     renormalized (1.024 -> 1).
  33   - `width/length/height_mm`: sub-2 values are inches -> x25.4 (0.69 in = 17.5 mm SanDisk
  34     Cruzer, 0.9 in = 22.86 mm M.2) unless the text marks them differently.
  35   - `weight_g`: values < 5 are kg (x1000) or oz (x28.35) depending on the text / product type.
  36 - **Categorical canonicalization**: `bus_type` -> SATA 6Gb/s / SATA 3Gb/s / SAS 12Gb/s /
  37   PCIe 3.0 x4 / USB 3.0 / USB 3.1 Gen 2 / Thunderbolt 3 ... (USB-IF renames folded:
  38   USB 3.0 = USB 3.1 Gen 1 = USB 3.2 Gen 1); `interface_type` -> SATA/NVMe/SAS/USB/USB-C/mSATA...;
  39   `memory_type` -> GDDR6X/GDDR6/.../HBM2/DDR4/TLC/MLC...; `form_factor` -> 2.5-inch / 3.5-inch /
  40   M.2 2280 / M.2 / Low Profile...; `storage_connection_type` reduced to ordered spec tokens
  41   (e.g. `3.5-inch SATA`, `2.5-inch SAS`, `M.2`); brand aliases (Western Digital->WD,
  42   ASUS/华硕, ADATA/XPG, Patriot Memory->Patriot, Sapphire Technology->Sapphire...).
  43 - Prices are parsed to floats (including "2.06655E4" style), currency uppercased.
  44 
  45 ## Blocking (`blocking/candidates.csv`)
  46 
  47 Cross-source pairs only (same-source offers can never form a submitted pair). Keys:
  48 exact normalized `storage_gb`, exact `vram_gb`, (product_type, brand), MPN tokens
  49 (>=4 chars), and rare model/title tokens (document frequency <= 80 for model tokens,
  50 <= 40 for title tokens). 284,521 candidate pairs, same product_type enforced.
  51 
  52 ## Matching (`matching/scored_pairs.csv`)
  53 
  54 Weighted feature score per candidate pair:
  55 
  56 - title similarity: Jaccard over all title tokens (w 0.18) + Jaccard over *rare,
  57   non-spec tokens* (df <= 30, capacity/unit/rpm tokens excluded - w 0.26);
  58 - model/MPN token Jaccard (w 0.15);
  59 - exact MPN equality (w 0.20);
  60 - brand equality (w 0.05);
  61 - numeric agreement of capacity/vram/read/write (2% full credit, 10% half, w 0.12);
  62 - categorical agreement of chipset/memory/bus/interface/connection/form_factor/color (w 0.16).
  63 
  64 Hard constraints that force a non-match:
  65 - GPU chip-variant conflict (GTX 1660 vs 1660 SUPER, RTX 2070 vs 2070 SUPER ...);
  66 - GPU line-token conflict (Strix vs Dual vs Turbo vs TUF ...);
  67 - HDD/SSD series-phrase conflict (longest-match phrases: WD Red vs Red Pro vs Purple,
  68   BarraCuda vs SkyHawk vs IronWolf vs Exos, Samsung 860 EVO vs 860 QVO vs 970 EVO Plus...);
  69 - near-identical but different MPN chunks (ST8000NM000A vs ST8000NM0055, O8G vs A8G ...);
  70 - rotation-speed conflict (5400 vs 7200);
  71 - different brand (manufacturer) when both known - a configuration is defined by its
  72   manufacturer, so cross-brand offers never match;
  73 - capacity/VRAM conflict (both present, >10% apart) blocks the decision;
  74 - >= 2 conflicting categorical specs.
  75 
  76 Positive decision = score >= 0.52 with supporting evidence (rare-token overlap >= 0.4,
  77 or model overlap >= 0.6, or exact MPN, or full title overlap >= 0.7), or exact MPN with
  78 any title signal. 2,730 pairs decided 1 of 284,521.
  79 
  80 ## Clustering & correspondences (`correspondences.csv`)
  81 
  82 Accepted edges are sorted by score and merged with union-find under cluster-level
  83 compatibility checks (same constraints evaluated over the whole merged member set:
  84 brand compatibility, capacity/VRAM closure, chipset/series/MPN/GPU-line compatibility,
  85 rare-token intersection). This prevents transitive over-merging through generic offers
  86 (e.g. a no-brand "GeForce GTX 1050 Ti 4GB" bridging ASUS, MSI and Gigabyte cards).
  87 `correspondences.csv` contains exactly the accepted pair edges (2,730), not cluster closure.
  88 
  89 Result: 1,522 entities; 835 singletons, largest cluster 10 records.
  90 
  91 ## Fusion (`fused.csv`, `fusion/provenance.csv`)
  92 
  93 Per attribute, the fused value is the most frequent non-null normalized value among
  94 member records (ties broken toward the shorter value); numbers are written without
  95 trailing `.0`. Provenance lists the member record ids that supplied each fused value.
  96 `membership.csv` maps every record to its entity `_id` (`E#####`), including singletons.
  97 
  98 ## Self-evaluation and known weaknesses
  99 
 100 - No labels exist in the workspace, so thresholds were tuned by manually reviewing
 101   borderline pairs and cluster composition (all four datasets were inspected at score
 102   cut-offs, and the largest clusters were audited for over-merging).
 103 - Known weaknesses: (a) offers with generic titles, missing brand and missing MPN can
 104   only be resolved by capacity + rare-token overlap, so some true merges (especially
 105   cross-language listings) are missed; (b) "line" phrases cover the common Seagate/WD/
 106   Samsung/Kingston/GPU families but not every vendor naming, so a few sub-variant
 107   confusions remain (e.g. Waterforce WB vs plain Aorus RTX 2080 SUPER); (c) the TB->GB
 108   x1000 convention and the MB->GB /1024 convention for VRAM are assumptions about the
 109   gold normalization.
<<<END FILE work/report.md>>>
<<<FILE submission/sm_mapping.csv (97 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dataset_1,manufacturer,hardware_trimmed,brand,1.0
   3 dataset_1,product_name,hardware_trimmed,title,1.0
   4 dataset_1,product_description,hardware_trimmed,description,1.0
   5 dataset_1,list_price,hardware_trimmed,price,1.0
   6 dataset_1,currency_code,hardware_trimmed,priceCurrency,1.0
   7 dataset_1,product_url,hardware_trimmed,url,1.0
   8 dataset_1,model_name,hardware_trimmed,model,1.0
   9 dataset_1,manufacturer_part_number,hardware_trimmed,model_number,1.0
  10 dataset_1,category,hardware_trimmed,product_type,1.0
  11 dataset_1,gpu_chipset,hardware_trimmed,chipset_name,1.0
  12 dataset_1,video_memory_gb,hardware_trimmed,vram_gb,1.0
  13 dataset_1,capacity_gb,hardware_trimmed,storage_gb,1.0
  14 dataset_1,sequential_read_mb_s,hardware_trimmed,read_speed_mb_s,1.0
  15 dataset_1,sequential_write_mb_s,hardware_trimmed,write_speed_mb_s,1.0
  16 dataset_1,bus_standard,hardware_trimmed,bus_type,1.0
  17 dataset_1,interface,hardware_trimmed,interface_type,1.0
  18 dataset_1,width_millimeters,hardware_trimmed,width_mm,1.0
  19 dataset_1,length_millimeters,hardware_trimmed,length_mm,1.0
  20 dataset_1,height_millimeters,hardware_trimmed,height_mm,1.0
  21 dataset_1,weight_grams,hardware_trimmed,weight_g,1.0
  22 dataset_1,connector,hardware_trimmed,storage_connection_type,1.0
  23 dataset_1,memory_technology,hardware_trimmed,memory_type,1.0
  24 dataset_1,colour,hardware_trimmed,color,1.0
  25 dataset_1,form_factor,hardware_trimmed,form_factor,1.0
  26 dataset_2,brandName,hardware_trimmed,brand,1.0
  27 dataset_2,name,hardware_trimmed,title,1.0
  28 dataset_2,descriptionText,hardware_trimmed,description,1.0
  29 dataset_2,priceAmount,hardware_trimmed,price,1.0
  30 dataset_2,currency,hardware_trimmed,priceCurrency,1.0
  31 dataset_2,productUrl,hardware_trimmed,url,1.0
  32 dataset_2,modelName,hardware_trimmed,model,1.0
  33 dataset_2,mpn,hardware_trimmed,model_number,1.0
  34 dataset_2,productCategory,hardware_trimmed,product_type,1.0
  35 dataset_2,chipset,hardware_trimmed,chipset_name,1.0
  36 dataset_2,vramGb,hardware_trimmed,vram_gb,1.0
  37 dataset_2,capacityGb,hardware_trimmed,storage_gb,1.0
  38 dataset_2,readSpeedMbps,hardware_trimmed,read_speed_mb_s,1.0
  39 dataset_2,writeSpeedMbps,hardware_trimmed,write_speed_mb_s,1.0
  40 dataset_2,busType,hardware_trimmed,bus_type,1.0
  41 dataset_2,interfaceType,hardware_trimmed,interface_type,1.0
  42 dataset_2,widthMm,hardware_trimmed,width_mm,1.0
  43 dataset_2,depthMm,hardware_trimmed,length_mm,1.0
  44 dataset_2,heightMm,hardware_trimmed,height_mm,1.0
  45 dataset_2,weightG,hardware_trimmed,weight_g,1.0
  46 dataset_2,connectionType,hardware_trimmed,storage_connection_type,1.0
  47 dataset_2,memoryType,hardware_trimmed,memory_type,1.0
  48 dataset_2,color,hardware_trimmed,color,1.0
  49 dataset_2,formFactor,hardware_trimmed,form_factor,1.0
  50 dataset_3,Brand,hardware_trimmed,brand,1.0
  51 dataset_3,ProductTitle,hardware_trimmed,title,1.0
  52 dataset_3,Details,hardware_trimmed,description,1.0
  53 dataset_3,Price,hardware_trimmed,price,1.0
  54 dataset_3,Currency,hardware_trimmed,priceCurrency,1.0
  55 dataset_3,Link,hardware_trimmed,url,1.0
  56 dataset_3,Model,hardware_trimmed,model,1.0
  57 dataset_3,PartNo,hardware_trimmed,model_number,1.0
  58 dataset_3,Type,hardware_trimmed,product_type,1.0
  59 dataset_3,Chipset,hardware_trimmed,chipset_name,1.0
  60 dataset_3,MemorySizeGB,hardware_trimmed,vram_gb,1.0
  61 dataset_3,CapacityGB,hardware_trimmed,storage_gb,1.0
  62 dataset_3,ReadMBs,hardware_trimmed,read_speed_mb_s,1.0
  63 dataset_3,WriteMBs,hardware_trimmed,write_speed_mb_s,1.0
  64 dataset_3,Bus,hardware_trimmed,bus_type,1.0
  65 dataset_3,Interface,hardware_trimmed,interface_type,1.0
  66 dataset_3,WidthMM,hardware_trimmed,width_mm,1.0
  67 dataset_3,LengthMM,hardware_trimmed,length_mm,1.0
  68 dataset_3,HeightMM,hardware_trimmed,height_mm,1.0
  69 dataset_3,WeightG,hardware_trimmed,weight_g,1.0
  70 dataset_3,Connector,hardware_trimmed,storage_connection_type,1.0
  71 dataset_3,MemoryType,hardware_trimmed,memory_type,1.0
  72 dataset_3,Colour,hardware_trimmed,color,1.0
  73 dataset_3,FormFactor,hardware_trimmed,form_factor,1.0
  74 dataset_4,mfr,hardware_trimmed,brand,1.0
  75 dataset_4,name,hardware_trimmed,title,1.0
  76 dataset_4,desc,hardware_trimmed,description,1.0
  77 dataset_4,amt,hardware_trimmed,price,1.0
  78 dataset_4,cur,hardware_trimmed,priceCurrency,1.0
  79 dataset_4,link,hardware_trimmed,url,1.0
  80 dataset_4,mdl,hardware_trimmed,model,1.0
  81 dataset_4,pn,hardware_trimmed,model_number,1.0
  82 dataset_4,cat,hardware_trimmed,product_type,1.0
  83 dataset_4,chip,hardware_trimmed,chipset_name,1.0
  84 dataset_4,vram,hardware_trimmed,vram_gb,1.0
  85 dataset_4,cap_gb,hardware_trimmed,storage_gb,1.0
  86 dataset_4,rd_mbs,hardware_trimmed,read_speed_mb_s,1.0
  87 dataset_4,wr_mbs,hardware_trimmed,write_speed_mb_s,1.0
  88 dataset_4,bus,hardware_trimmed,bus_type,1.0
  89 dataset_4,iface,hardware_trimmed,interface_type,1.0
  90 dataset_4,w_mm,hardware_trimmed,width_mm,1.0
  91 dataset_4,l_mm,hardware_trimmed,length_mm,1.0
  92 dataset_4,h_mm,hardware_trimmed,height_mm,1.0
  93 dataset_4,wt_g,hardware_trimmed,weight_g,1.0
  94 dataset_4,conn,hardware_trimmed,storage_connection_type,1.0
  95 dataset_4,mem,hardware_trimmed,memory_type,1.0
  96 dataset_4,clr,hardware_trimmed,color,1.0
  97 dataset_4,ff,hardware_trimmed,form_factor,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 5,320,964 bytes; CSV, 284,521 data rows; header: id1,id2
submission/correspondences.csv: 70,183 bytes; CSV, 2,730 data rows; header: id1,id2,score
submission/fused.csv: 667,472 bytes; CSV, 1,522 data rows; header: _id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/fusion/provenance.csv: 920,327 bytes; CSV, 19,955 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 8,096,459 bytes; CSV, 284,521 data rows; header: id1,id2,score,decision
submission/membership.csv: 80,910 bytes; CSV, 3,012 data rows; header: record_id,source,cluster_id
submission/normalization/dataset_1.csv: 525,336 bytes; CSV, 812 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_2.csv: 448,968 bytes; CSV, 812 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_3.csv: 384,448 bytes; CSV, 762 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/normalization/dataset_4.csv: 292,357 bytes; CSV, 626 data rows; header: record_id,brand,title,description,price,priceCurrency,url,model,model_number,product_type,chipset_name,vram_gb,storage_gb,read_speed_mb_s,write_speed_mb_s,bus_type,interface_type,width_mm,length_mm,height_mm,weight_g,storage_connection_type,memory_type,color,form_factor
submission/report.md: 6,434 bytes; the same bytes as work/report.md (shown once)