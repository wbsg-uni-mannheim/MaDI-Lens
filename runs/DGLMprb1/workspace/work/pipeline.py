#!/usr/bin/env python
"""Products integration pipeline: normalization -> blocking -> matching -> clustering -> fusion."""
import json, os, re, csv, sys, math, collections, statistics

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IN = os.path.join(WS, 'task', 'input', 'data')
SCH = os.path.join(WS, 'task', 'input', 'schemamatching')
OUT = os.path.join(WS, 'submission')

DATA = 'dataset_1 dataset_2 dataset_3 dataset_4'.split()

CONF = {
 'dataset_1': dict(brand='manufacturer', title='product_name', desc='product_description',
   price='list_price', cur='currency_code', url='product_url', model='model_name', mpn='manufacturer_part_number',
   cat='category', chip='gpu_chipset', vram='video_memory_gb', cap='capacity_gb',
   rd='sequential_read_mb_s', wr='sequential_write_mb_s', bus='bus_standard', iface='interface',
   w='width_millimeters', l='length_millimeters', h='height_millimeters', wt='weight_grams',
   conn='connector', mem='memory_technology', clr='colour', ff='form_factor'),
 'dataset_2': dict(brand='brandName', title='name', desc='descriptionText',
   price='priceAmount', cur='currency', url='productUrl', model='modelName', mpn='mpn',
   cat='productCategory', chip='chipset', vram='vramGb', cap='capacityGb',
   rd='readSpeedMbps', wr='writeSpeedMbps', bus='busType', iface='interfaceType',
   w='widthMm', l='depthMm', h='heightMm', wt='weightG',
   conn='connectionType', mem='memoryType', clr='color', ff='formFactor'),
 'dataset_3': dict(brand='Brand', title='ProductTitle', desc='Details',
   price='Price', cur='Currency', url='Link', model='Model', mpn='PartNo',
   cat='Type', chip='Chipset', vram='MemorySizeGB', cap='CapacityGB',
   rd='ReadMBs', wr='WriteMBs', bus='Bus', iface='Interface',
   w='WidthMM', l='LengthMM', h='HeightMM', wt='WeightG',
   conn='Connector', mem='MemoryType', clr='Colour', ff='FormFactor'),
 'dataset_4': dict(brand='mfr', title='name', desc='desc',
   price='amt', cur='cur', url='link', model='mdl', mpn='pn',
   cat='cat', chip='chip', vram='vram', cap='cap_gb',
   rd='rd_mbs', wr='wr_mbs', bus='bus', iface='iface',
   w='w_mm', l='l_mm', h='h_mm', wt='wt_g',
   conn='conn', mem='mem', clr='clr', ff='ff'),
}
ATTRS = ['brand','title','description','price','priceCurrency','url','model','model_number',
 'product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s',
 'bus_type','interface_type','width_mm','length_mm','height_mm','weight_g',
 'storage_connection_type','memory_type','color','form_factor']

# ---------------- generic helpers ----------------
def clean(s):
    if s is None: return None
    s = str(s).strip()
    return s or None

def num(x):
    if x is None: return None
    if isinstance(x, (int, float)):
        v = float(x)
        if v != v or v in (float('inf'), float('-inf')): return None
        return v
    s = str(x).strip().replace(',', '')
    try:
        return float(s)
    except ValueError:
        return None

def fmt_num(v):
    if v is None: return ''
    v = float(v)
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return ('%f' % v).rstrip('0').rstrip('.')

TOKEN_RE = re.compile(r'[a-z0-9]+')
def toks(s):
    return TOKEN_RE.findall((s or '').lower())

def jaccard(a, b):
    if not a or not b: return 0.0
    A, B = set(a), set(b)
    return len(A & B) / len(A | B)

# ---------------- unit normalization ----------------
TB_SIZES = {1,1.2,1.6,1.92,2,2.4,3,3.84,4,5,6,8,10,12,14,16,18,20,22,24}
TB_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:tb|terabyte)', re.I)

def norm_capacity(v, cat, txt):
    if v is None: return None
    if cat == 'USB_STICK':
        if v >= 1000: return v / 1000.0
        return v
    if cat in ('HDD', 'SSD'):
        if v > 40: return v
        tb = [float(m.group(1).replace(',', '.')) for m in TB_RE.finditer(txt)]
        for t in tb:
            if abs(t - v) < 1e-6: return v * 1000.0
        if v in TB_SIZES and cat == 'HDD': return v * 1000.0
        if v in (1.2, 1.6, 1.92, 2.4, 3.84): return v * 1000.0
        return v
    return v

def norm_vram(v, cat, txt):
    if v is None: return None
    if v >= 1000: return v / 1024.0
    if cat == 'GPU' and v < 100:
        mb = v * 1000.0
        if abs(mb - round(mb)) < 1e-6 and round(mb) % 1024 == 0:
            return mb / 1024.0
    return v

IN_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:inch|inches|"|”)', re.I)
OZ_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:oz|ounces?)', re.I)
KG_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(?:kg|kgs|kilograms?)', re.I)

def _dim_norm(v, txt):
    if v is None: return None
    if v >= 2: return v
    for m in IN_RE.finditer(txt):
        if abs(float(m.group(1)) - v) < 1e-6: return v * 25.4
    return v * 25.4

def norm_weight(v, cat, txt):
    if v is None: return None
    if v < 5:
        for pat, mult in ((KG_RE, 1000.0), (OZ_RE, 28.3495)):
            for m in pat.finditer(txt):
                if abs(float(m.group(1)) - v) < 1e-6:
                    return v * mult
        if cat == 'USB_STICK':
            return v * 28.3495
        return v * 1000.0
    return v

# ---------------- string canonicalization ----------------
BRAND_ALIAS = {
 'western digital': 'WD', 'wd': 'WD', 'hewlett-packard': 'HP', 'hewlett packard': 'HP',
 'hewlett packard enterprise': 'HPE', 'hpe': 'HPE', 'patriot memory': 'Patriot',
 'patriot': 'Patriot', 'sandisk': 'SanDisk', 'crucial': 'Crucial', 'intel': 'Intel',
 'asus': 'ASUS', 'asustek': 'ASUS', 'zotac': 'ZOTAC', 'gigabyte': 'Gigabyte',
 'kingston': 'Kingston', 'kingston technology': 'Kingston', 'seagate': 'Seagate',
 'samsung': 'Samsung', 'toshiba': 'Toshiba', 'msi': 'MSI', 'adata': 'ADATA',
 'a-data': 'ADATA', 'sapphire technology': 'Sapphire', '\u534e\u7855': 'ASUS', 'xpg': 'ADATA', 'qnap': 'QNAP', 'wd elements': 'WD',
 'western digital technologies': 'WD', 'hewlett': 'HP', 'pny technologies': 'PNY', 'transcend': 'Transcend', 'lexar': 'Lexar', 'pny': 'PNY',
 'lenovo': 'Lenovo', 'dell': 'Dell', 'apple': 'Apple', 'micron': 'Micron',
}
def norm_brand(b):
    b = clean(b)
    if not b: return None
    key = re.sub(r'\s+', ' ', b.lower()).strip()
    return BRAND_ALIAS.get(key, b.strip())

def norm_pt(c):
    if not c: return None
    c = c.strip().upper().replace(' ', '_')
    if c in ('GPU', 'SSD', 'HDD'): return c
    if 'USB' in c or 'STICK' in c or 'FLASH' in c or 'PENDRIVE' in c: return 'USB_STICK'
    return c

def norm_price(p):
    return num(p)

def norm_cur(c):
    c = clean(c)
    if not c: return None
    c = c.strip().upper()
    return c if re.fullmatch(r'[A-Z]{3}', c) else None

def norm_bus(s):
    s = clean(s)
    if not s: return None
    t = s.lower()
    t = re.sub(r'[^a-z0-9./ ]+', ' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    if 'thunderbolt' in t:
        m = re.search(r'(\d)', t)
        return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
    if 'firewire' in t:
        m = re.search(r'(\d+)', t)
        return 'FireWire ' + m.group(1) if m else 'FireWire'
    if 'sas' in t and 'sata' not in t:
        m = re.search(r'(\d+)', t)
        return 'SAS %sGb/s' % m.group(1) if m else 'SAS'
    if 'sata' in t or 'serial ata' in t:
        if re.search(r'\b(iii|6|600)\b', t): return 'SATA 6Gb/s'
        if re.search(r'\b(ii|3|300)\b', t): return 'SATA 3Gb/s'
        if re.search(r'\b(i\b|1\.5|150)\b', t): return 'SATA 1.5Gb/s'
        return 'SATA'
    if 'pcie' in t or 'pci' in t or 'pci-e' in t:
        m = re.search(r'(\d(?:\.\d)?)', t)
        gen = m.group(1) if m else None
        lanes = None
        mx = re.search(r'x\s*(\d{1,2})\b', t) or re.search(r'\b(\d{1,2})\s*x\b', t) or re.search(r'(\d{1,2})x\b', t)
        if mx: lanes = mx.group(1)
        if gen is None and lanes is None: return 'PCIe'
        if gen is None: return 'PCIe x%s' % lanes
        if lanes is None: return 'PCIe %s' % gen
        return 'PCIe %s x%s' % (gen, lanes)
    if 'usb' in t:
        if re.search(r'gen\s*2\s*x\s*2|3\.2\s*gen\s*2x2|20\s*gbit|20gbps', t): return 'USB 3.2 Gen 2x2'
        if re.search(r'gen\s*2\b|10\s*gbit|10gbps', t): return 'USB 3.1 Gen 2'
        if re.search(r'3\.2', t): return 'USB 3.0'
        if re.search(r'3\.1', t): return 'USB 3.0'
        if re.search(r'3\.0|usb3\b|usb 3\b|5\s*gbit|5gbps', t): return 'USB 3.0'
        if re.search(r'2\.0|usb2\b|usb 2\b', t): return 'USB 2.0'
        if re.search(r'1\.1|1\.0', t): return 'USB 1.1'
        return 'USB'
    return s.strip()

def norm_iface(s):
    s = clean(s)
    if not s: return None
    t = s.lower()
    if 'nvme' in t.replace(' ', ''): return 'NVMe'
    if 'msata' in t.replace(' ', '') or 'mini sata' in t: return 'mSATA'
    if 'micro usb' in t: return 'Micro USB'
    if 'lightning' in t: return 'Lightning'
    if 'type-c' in t or 'type c' in t or 'usb-c' in t or 'usbc' in t: return 'USB-C'
    if 'type-a' in t or 'type a' in t or 'usb-a' in t: return 'USB'
    if 'thunderbolt' in t:
        m = re.search(r'(\d)', t)
        return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
    if 'sas' in t and 'sata' not in t: return 'SAS'
    if 'sata' in t or 'serial ata' in t: return 'SATA'
    if 'usb' in t: return 'USB'
    if 'pcie' in t or 'pci' in t: return 'PCIe'
    return s.strip()

def norm_conn(s):
    s = clean(s)
    if not s: return None
    t = s.lower()
    toks = []
    if '3.5' in t or '3,5' in t: toks.append('3.5-inch')
    elif '2.5' in t or '2,5' in t: toks.append('2.5-inch')
    if 'm.2' in t or 'm2' in t: toks.append('M.2')
    elif 'msata' in t.replace(' ', ''): toks.append('mSATA')
    elif 'u.2' in t.replace(' ', '') or 'u2' in t: toks.append('U.2')
    elif 'usb-c' in t or 'type-c' in t or 'usb type c' in t: toks.append('USB-C')
    elif 'usb' in t: toks.append('USB')
    elif 'sas' in t and 'sata' not in t: toks.append('SAS')
    elif 'sata' in t or 'serial ata' in t: toks.append('SATA')
    elif 'nvme' in t: toks.append('NVMe')
    elif 'pcie' in t or 'pci' in t: toks.append('PCIe')
    if 'sff' in t: toks.append('SFF')
    if 'internal' in t: toks.append('Internal')
    if 'external' in t: toks.append('External')
    return ' '.join(toks) if toks else s.strip()

def norm_mem(s):
    s = clean(s)
    if not s: return None
    t = s.lower().replace(' ', '')
    if 'gddr6x' in t: return 'GDDR6X'
    if 'gddr6' in t: return 'GDDR6'
    if 'gddr5x' in t: return 'GDDR5X'
    if 'gddr5' in t: return 'GDDR5'
    if 'gddr4' in t: return 'GDDR4'
    if 'gddr3' in t: return 'GDDR3'
    if t in ('gddr', 'gdd'): return None
    if 'hbm3e' in t: return 'HBM3e'
    if 'hbm3' in t: return 'HBM3'
    if 'hbm2e' in t: return 'HBM2e'
    if 'hbm2' in t or 'hbm' in t: return 'HBM2'
    if 'lpddr5x' in t: return 'LPDDR5X'
    if 'lpddr5' in t: return 'LPDDR5'
    if 'lpddr4x' in t: return 'LPDDR4X'
    if 'lpddr4' in t: return 'LPDDR4'
    if 'ddr5' in t: return 'DDR5'
    if 'ddr4' in t: return 'DDR4'
    if 'ddr3l' in t: return 'DDR3L'
    if 'ddr3' in t: return 'DDR3'
    if 'mlc' in t: return 'MLC'
    if 'tlc' in t: return 'TLC'
    if 'slc' in t: return 'SLC'
    if 'qlc' in t: return 'QLC'
    if 'xpoint' in t: return '3D XPoint'
    if 'nand' in t: return 'NAND'
    return s.strip()

def norm_chip(s):
    s = clean(s)
    if not s: return None
    t = re.sub(r'\s+', ' ', s).strip()
    t = re.sub(r'\bnvidia\b|\bamd\b|\bati\b', '', t, flags=re.I)
    t = re.sub(r'\bgeforce\b|\bradeon\b', '', t, flags=re.I)
    t = re.sub(r'\s+', ' ', t).strip(' -')
    if not t: return None
    t = re.sub(r'\bsuper\b', 'SUPER', t, flags=re.I)
    t = re.sub(r'\bti\b', 'Ti', t, flags=re.I)
    return t

def norm_ff(s, cat):
    s = clean(s)
    if not s: return None
    t = s.lower().strip()
    if 'msata' in t.replace(' ', ''): return 'mSATA'
    if 'low profile' in t: return 'Low Profile'
    if 'u.2' in t.replace(' ', ''): return 'U.2'
    m = re.match(r'^(\d(?:\.5)?)\s*(?:"|”|inch|inches|-inch|in)?\s*(sff)?', t)
    if m and m.group(1) in ('2.5', '3.5'):
        base = m.group(1) + '-inch'
        if m.group(2): base += ' SFF'
        return base
    if 'm.2' in t or 'm2' in t:
        mm = re.search(r'(\d{4})', t)
        return 'M.2 2280' if (mm and mm.group(1) == '2280') else 'M.2'
    if t == '2280': return 'M.2 2280'
    if 'external' in t: return 'External'
    if 'atx' in t: return 'ATX'
    return s.strip()

def norm_color(s):
    s = clean(s)
    if not s: return None
    t = re.sub(r'\s+', ' ', s.strip())
    fixes = {'black':'Black','white':'White','silver':'Silver','blue':'Blue','red':'Red',
      'green':'Green','zilver':'Silver','gold':'Gold','grey':'Grey','gray':'Gray'}
    return fixes.get(t.lower(), t)

def norm_model(s):
    s = clean(s)
    if not s: return None
    return re.sub(r'\s+', ' ', s).strip()

def norm_txt(s, maxlen=None):
    s = clean(s)
    if not s: return None
    s = re.sub(r'\s+', ' ', s).strip()
    if maxlen and len(s) > maxlen: s = s[:maxlen]
    return s

# ---------------- load + normalize ----------------
def load_all():
    recs = []
    for d in DATA:
        rows = json.load(open(os.path.join(IN, d + '.json'), encoding='utf-8'))
        c = CONF[d]
        for r in rows:
            rid = str(r['id'])
            cat = norm_pt(r[c['cat']])
            title = norm_txt(r[c['title']], 512)
            desc = norm_txt(r[c['desc']], 10000)
            ctx = (title or '') + ' ' + (desc or '')
            recs.append(dict(
                src=d, rid=rid, brand=norm_brand(r[c['brand']]), title=title, desc=desc,
                price=norm_price(r[c['price']]), cur=norm_cur(r[c['cur']]),
                url=norm_txt(r[c['url']], 2048), model=norm_model(r[c['model']]),
                mpn=clean(r[c['mpn']]), pt=cat, chip=norm_chip(r[c['chip']]),
                vram=norm_vram(num(r[c['vram']]), cat, ctx),
                cap=norm_capacity(num(r[c['cap']]), cat, ctx),
                rd=num(r[c['rd']]), wr=num(r[c['wr']]),
                bus=norm_bus(r[c['bus']]), iface=norm_iface(r[c['iface']]),
                w=_dim_norm(num(r[c['w']]), ctx), l=_dim_norm(num(r[c['l']]), ctx),
                h=_dim_norm(num(r[c['h']]), ctx), wt=norm_weight(num(r[c['wt']]), cat, ctx),
                conn=norm_conn(r[c['conn']]), mem=norm_mem(r[c['mem']]),
                clr=norm_color(r[c['clr']]), ff=norm_ff(r[c['ff']], cat),
                series=None,
            ))
    return recs

def write_normalization(recs):
    os.makedirs(os.path.join(OUT, 'normalization'), exist_ok=True)
    by = collections.defaultdict(list)
    for r in recs: by[r['src']].append(r)
    for d, rows in by.items():
        path = os.path.join(OUT, 'normalization', d + '.csv.tmp')
        with open(path, 'w', newline='', encoding='utf-8') as f:
            wr = csv.writer(f)
            wr.writerow(['record_id'] + ATTRS)
            for r in rows:
                vals = dict(
                    brand=r['brand'] or '', title=r['title'] or '', description=r['desc'] or '',
                    price=fmt_num(r['price']) if r['price'] is not None else '',
                    priceCurrency=r['cur'] or '', url=r['url'] or '',
                    model=r['model'] or '', model_number=r['mpn'] or '',
                    product_type=r['pt'] or '', chipset_name=r['chip'] or '',
                    vram_gb=fmt_num(r['vram']), storage_gb=fmt_num(r['cap']),
                    read_speed_mb_s=fmt_num(r['rd']), write_speed_mb_s=fmt_num(r['wr']),
                    bus_type=r['bus'] or '', interface_type=r['iface'] or '',
                    width_mm=fmt_num(r['w']), length_mm=fmt_num(r['l']),
                    height_mm=fmt_num(r['h']), weight_g=fmt_num(r['wt']),
                    storage_connection_type=r['conn'] or '', memory_type=r['mem'] or '',
                    color=r['clr'] or '', form_factor=r['ff'] or '',
                )
                wr.writerow([r['rid']] + [vals[a] for a in ATTRS])
        os.rename(path, os.path.join(OUT, 'normalization', d + '.csv'))

# ---------------- schema mapping ----------------
COLMAP = {
 'dataset_1': [('manufacturer','brand'),('product_name','title'),('product_description','description'),
   ('list_price','price'),('currency_code','priceCurrency'),('product_url','url'),
   ('model_name','model'),('manufacturer_part_number','model_number'),('category','product_type'),
   ('gpu_chipset','chipset_name'),('video_memory_gb','vram_gb'),('capacity_gb','storage_gb'),
   ('sequential_read_mb_s','read_speed_mb_s'),('sequential_write_mb_s','write_speed_mb_s'),
   ('bus_standard','bus_type'),('interface','interface_type'),('width_millimeters','width_mm'),
   ('length_millimeters','length_mm'),('height_millimeters','height_mm'),('weight_grams','weight_g'),
   ('connector','storage_connection_type'),('memory_technology','memory_type'),('colour','color'),
   ('form_factor','form_factor')],
 'dataset_2': [('brandName','brand'),('name','title'),('descriptionText','description'),
   ('priceAmount','price'),('currency','priceCurrency'),('productUrl','url'),
   ('modelName','model'),('mpn','model_number'),('productCategory','product_type'),
   ('chipset','chipset_name'),('vramGb','vram_gb'),('capacityGb','storage_gb'),
   ('readSpeedMbps','read_speed_mb_s'),('writeSpeedMbps','write_speed_mb_s'),
   ('busType','bus_type'),('interfaceType','interface_type'),('widthMm','width_mm'),
   ('depthMm','length_mm'),('heightMm','height_mm'),('weightG','weight_g'),
   ('connectionType','storage_connection_type'),('memoryType','memory_type'),('color','color'),
   ('formFactor','form_factor')],
 'dataset_3': [('Brand','brand'),('ProductTitle','title'),('Details','description'),
   ('Price','price'),('Currency','priceCurrency'),('Link','url'),
   ('Model','model'),('PartNo','model_number'),('Type','product_type'),
   ('Chipset','chipset_name'),('MemorySizeGB','vram_gb'),('CapacityGB','storage_gb'),
   ('ReadMBs','read_speed_mb_s'),('WriteMBs','write_speed_mb_s'),
   ('Bus','bus_type'),('Interface','interface_type'),('WidthMM','width_mm'),
   ('LengthMM','length_mm'),('HeightMM','height_mm'),('WeightG','weight_g'),
   ('Connector','storage_connection_type'),('MemoryType','memory_type'),('Colour','color'),
   ('FormFactor','form_factor')],
 'dataset_4': [('mfr','brand'),('name','title'),('desc','description'),
   ('amt','price'),('cur','priceCurrency'),('link','url'),
   ('mdl','model'),('pn','model_number'),('cat','product_type'),
   ('chip','chipset_name'),('vram','vram_gb'),('cap_gb','storage_gb'),
   ('rd_mbs','read_speed_mb_s'),('wr_mbs','write_speed_mb_s'),
   ('bus','bus_type'),('iface','interface_type'),('w_mm','width_mm'),
   ('l_mm','length_mm'),('h_mm','height_mm'),('wt_g','weight_g'),
   ('conn','storage_connection_type'),('mem','memory_type'),('clr','color'),
   ('ff','form_factor')],
}
def write_sm_mapping():
    path = os.path.join(OUT, 'sm_mapping.csv.tmp')
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['source_dataset','source_column','target_dataset','target_column','score'])
        for d, pairs in COLMAP.items():
            for sc, tc in pairs:
                w.writerow([d, sc, 'hardware_trimmed', tc, 1.0])
    os.rename(path, os.path.join(OUT, 'sm_mapping.csv'))


# ---------------- blocking ----------------
def rel_diff(a, b):
    if a is None or b is None: return None
    m = max(abs(a), abs(b))
    if m == 0: return 0.0
    return abs(a - b) / m

def build_candidates(recs):
    by_key = collections.defaultdict(list)
    df = collections.Counter()
    for r in recs:
        ts = set(t for t in toks(r['title']) if len(t) >= 3)
        r['ttoks'] = ts
        for t in ts: df[t] += 1
    for i, r in enumerate(recs):
        ks = set()
        if r['cap'] is not None: ks.add(('cap', round(r['cap'], 2)))
        if r['vram'] is not None: ks.add(('vram', round(r['vram'], 2)))
        if r['brand'] and r['pt']: ks.add(('bp', r['pt'], r['brand'].lower()))
        for t in (set(toks(r['mpn'])) if r['mpn'] else set()):
            if len(t) >= 4: ks.add(('mpn', t))
        for t in (set(toks(r['model'])) if r['model'] else set()):
            if len(t) >= 5 and df.get(t, 0) <= 80: ks.add(('mdl', t))
        for t in r['ttoks']:
            if len(t) >= 5 and df[t] <= 40: ks.add(('t', t))
        r['bkeys'] = list(ks)
        for k in ks: by_key[k].append(i)
    pairs = set()
    for k, idx in by_key.items():
        n = len(idx)
        for a in range(n):
            for b in range(a + 1, n):
                i, j = idx[a], idx[b]
                ri, rj = recs[i], recs[j]
                if ri['src'] == rj['src']: continue
                if ri['pt'] != rj['pt']: continue
                pairs.add((min(i, j), max(i, j)))
    return sorted(pairs)

# ---------------- scoring ----------------
def alnum(s):
    return re.sub(r'[^a-z0-9]', '', (s or '').lower())

SPEC_WORDS = set('''gb tb mb kb cache rpm ms sata sas nvme usb ssd hdd nas pcie pci express serial ata hard disk drive solid state external internal graphics card video new retail factory recertified sealed inch inches i ii iii iv'''.split())

UNIT_NUM_RE = re.compile(r'^\d+(gb|tb|mb|kb|g|t|m|w|mm|k|rpm|mah|bit|inch|in|oz|lbs|lb|ms|hz|mhz|ghz|kw|psu)?[a-z]{0,3}$')

def is_spec_token(t):
    if t in SPEC_WORDS: return True
    if UNIT_NUM_RE.match(t) and not t.isdigit(): return True
    return False

def jaccard_set(A, B):
    if not A or not B: return 0.0
    A, B = set(A), set(B)
    return len(A & B) / len(A | B)

def build_idf(recs):
    df = collections.Counter()
    for r in recs:
        for t in set(r['ttoks']): df[t] += 1
    return df

GPU_RE = re.compile(r'\b(?:gtx|rtx|gt|rx)\s*(\d{3,4})\s*(ti|super|xtx|xl)?', re.I)
GPU_RE2 = re.compile(r'\b(\d{3,4})(ti|super)\b', re.I)
SERIES_PHRASES = ['red sa','red pro','red','purple pro','purple','blue','black','green','elements desktop','elements','my book','easystore','backup plus slim','backup plus','game drive','ironwolf pro','ironwolf','barracuda pro','barracuda','skyhawk ai','skyhawk','firecuda 510','firecuda 520','firecuda','exos 7e8','exos 5e8','exos','enterprise capacity','constellation es','constellation','archive','ultrastar','deskstar','p300','x300','n300','dt01','t7 touch','t7','t5','rugged mini','rugged','860 qvo','860 evo','860 pro','870 qvo','870 evo','970 evo plus','970 evo','970 pro','960 evo','a400','sx8200 pro','sx8200','sx6000 pro','sx6000','vpn100','uv500','a2000','mx500','bx500','p5','p2','p3','p1','m57','nv500','basic','portable','d30','s01','gold','t5','t3','locker plus g3','datatraveler g4','g4','g3','dt50','dt80','datatraveler 80','datatraveler 100','100 g3','elite g2','se9 g2','se9','microduo 3c','microduo','duo 3c','duo 3','dtse9g2','dteg2','dtig4','ddr4','ddr5']

def series_extract(r):
    txt = ((r['title'] or '') + ' ' + (r['model'] or '')).lower()
    txt = txt.replace('+', ' plus ')
    txt = ' ' + re.sub(r'[^a-z0-9]+', ' ', txt) + ' '
    found = []
    used = []
    for ph in sorted(SERIES_PHRASES, key=len, reverse=True):
        idx = txt.find(' ' + ph + ' ')
        while idx >= 0:
            if any(a <= idx < b for a, b in used):
                idx = txt.find(' ' + ph + ' ', idx + 1)
                continue
            used.append((idx, idx + len(ph) + 2))
            found.append(ph)
            break
    return set(found)

GPU_LINES = {'strix','dual','turbo','phoenix','tuf','windforce','aorus','eagle','ventus','aero','itx','armor','amp','mini','kolink'}
def gpu_lines(r):
    ts = set(toks(r['title'])) | set(toks(r['model']))
    return ts & GPU_LINES

def gpu_sigs(r):
    txt = (r['title'] or '') + ' ' + (r['model'] or '')
    out = set()
    for m in GPU_RE.finditer(txt):
        out.add((m.group(1), (m.group(2) or '').lower().replace('s', 'super')))
    for m in GPU_RE2.finditer(txt):
        out.add((m.group(1), m.group(2).lower()))
    return out

def mpn_chunks(x):
    out = []
    for c in re.split(r'[^A-Za-z0-9]+', x or ''):
        c = re.sub(r'[^A-Za-z0-9]', '', c)
        if len(c) >= 5 and not re.fullmatch(r'\d+(gb|tb)', c.lower()):
            out.append(c)
    return out

def _mpn_sets_conflict(sa, sb):
    import difflib
    def sig(c):
        return len(c) >= 7 or any(ch.isdigit() for ch in c)
    A2 = {c.lower() for c in sa if sig(c)}
    B2 = {c.lower() for c in sb if sig(c)}
    if not A2 or not B2:
        return False
    eq = A2 & B2
    if eq:
        return False
    best = 0.0
    for ca in A2:
        for cb in B2:
            best = max(best, difflib.SequenceMatcher(None, ca, cb).ratio())
    return best > 0.7

def mpn_conflict(a, b):
    sa, sb = mpn_chunks(a['mpn']), mpn_chunks(b['mpn'])
    if not sa or not sb: return False
    return _mpn_sets_conflict(sa, sb)

def score_pair(a, b, idf, ndocs):
    f = {}
    rare_a = {t for t in a['ttoks'] if idf.get(t, 0) <= 30 and not is_spec_token(t)}
    rare_b = {t for t in b['ttoks'] if idf.get(t, 0) <= 30 and not is_spec_token(t)}
    f['jac'] = jaccard(a['ttoks'], b['ttoks'])
    f['rare'] = jaccard_set(rare_a, rare_b)
    ma = set(toks(a['model'])) | set(toks(a['mpn']))
    mb = set(toks(b['model'])) | set(toks(b['mpn']))
    f['model'] = jaccard(ma, mb)
    f['mpn'] = 1.0 if (a['mpn'] and b['mpn'] and alnum(a['mpn']) == alnum(b['mpn']) and len(alnum(a['mpn'])) >= 4) else 0.0
    f['brand'] = 1.0 if (a['brand'] and b['brand'] and a['brand'].lower() == b['brand'].lower()) else 0.0
    BRAND_COMPAT = {('hp', 'hpe'), ('hpe', 'hp'), ('hp', 'hewlett-packard')}
    brand_incompat = False
    if a['brand'] and b['brand'] and f['brand'] == 0.0:
        ka, kb = a['brand'].lower(), b['brand'].lower()
        if (ka, kb) not in BRAND_COMPAT:
            brand_incompat = True
    num_ok, num_n = 0.0, 0
    conf = 0.0
    for k in ('cap', 'vram', 'rd', 'wr'):
        va, vb = a[k], b[k]
        if va is None or vb is None: continue
        num_n += 1
        d = rel_diff(va, vb)
        if d <= 0.02: num_ok += 1.0
        elif d <= 0.10: num_ok += 0.5
        elif k in ('cap', 'vram') and d > 0.10: conf += 0.5; f['nconf'] = f.get('nconf', 0) + 1
    f['num'] = num_ok / num_n if num_n else None
    str_ok, str_n, spec_dis = 0.0, 0, 0
    for k in ('chip', 'mem', 'bus', 'iface', 'conn', 'ff', 'clr'):
        va, vb = a[k], b[k]
        if va is None or vb is None: continue
        str_n += 1
        if str(va).lower() == str(vb).lower():
            str_ok += 1.0
        else:
            ta, tb = set(toks(str(va))), set(toks(str(vb)))
            if ta & tb: str_ok += 0.4
            elif k in ('bus', 'iface', 'conn', 'ff', 'mem'):
                spec_dis += 1
    f['attr'] = str_ok / str_n if str_n else None
    f['spec_dis'] = spec_dis
    ROTA_RE = re.compile(r'\b(\d{1,2}(?:\.\d)?k|\d{3,5}\s?rpm)\b', re.I)
    ra = {m.group(1).lower().replace(' ', '') for m in ROTA_RE.finditer((a['title'] or '') + ' ' + (a['model'] or ''))}
    rb = {m.group(1).lower().replace(' ', '') for m in ROTA_RE.finditer((b['title'] or '') + ' ' + (b['model'] or ''))}
    def _rot_norm(x):
        x = x.replace('rpm', '')
        if x.endswith('k'): return str(int(float(x[:-1]) * 1000))
        return x
    ra = {_rot_norm(x) for x in ra}
    rb = {_rot_norm(x) for x in rb}
    rot_conf = bool(ra and rb and not (ra & rb))
    hard = False
    if rot_conf: hard = True
    ga, gb = gpu_sigs(a), gpu_sigs(b)
    if ga and gb and not (ga & gb):
        hard = True
    if a['pt'] == 'GPU':
        la, lb = gpu_lines(a), gpu_lines(b)
        if la and lb and not (la & lb):
            hard = True
    else:
        sa, sb = a.get('series') or series_extract(a), b.get('series') or series_extract(b)
        if sa and sb and not (sa & sb):
            hard = True
    if mpn_conflict(a, b):
        hard = True
    score = 0.0
    score += 0.18 * f['jac']
    score += 0.26 * f['rare']
    score += 0.15 * f['model']
    score += 0.20 * f['mpn']
    score += 0.05 * f['brand']
    if f['num'] is not None: score += 0.12 * f['num']
    if f['attr'] is not None: score += 0.16 * f['attr']
    score -= conf * 0.5
    if f['model'] >= 0.8 and (ma and mb):
        score += 0.10
    if f['num'] == 1.0 and f['attr'] is not None and f['attr'] >= 0.7 and f['brand'] == 1.0 and f['jac'] >= 0.25:
        score += 0.08
    score -= spec_dis * 0.22
    if spec_dis >= 2: hard = True
    if brand_incompat: score -= 0.3
    if hard: score = min(score, 0.35)
    f['hard'] = hard
    f['brand_incompat'] = brand_incompat
    return score, f

def match(recs, pairs):
    idf = build_idf(recs)
    scored = []
    for i, j in pairs:
        s, f = score_pair(recs[i], recs[j], idf, len(recs))
        scored.append((i, j, s, f))
    return scored

def decide(scored):
    out = []
    for i, j, s, f in scored:
        d = 0
        if (not f['hard'] and not f['brand_incompat'] and f['num'] != 0.0
                and f.get('spec_dis', 0) <= 1 and f.get('nconf', 0) == 0):
            evidence = (f['rare'] >= 0.4 or f['model'] >= 0.6 or
                        f['mpn'] == 1.0 or f['jac'] >= 0.7 or
                        (f['rare'] >= 0.25 and f['model'] >= 0.4))
            if s >= 0.52 and evidence:
                d = 1
            if f['mpn'] == 1.0 and f['jac'] >= 0.10:
                d = 1
        out.append((i, j, s, d, f))
    return out

# ---------------- clustering ----------------
class DSU:
    def __init__(s, n):
        s.p = list(range(n))
    def find(s, x):
        while s.p[x] != x:
            s.p[x] = s.p[s.p[x]]
            x = s.p[x]
        return x
    def union(s, a, b):
        ra, rb = s.find(a), s.find(b)
        if ra == rb: return False
        s.p[ra] = rb
        return True

def rel_close(v1, v2):
    return rel_diff(v1, v2) is not None and rel_diff(v1, v2) <= 0.02

def cluster(recs, decisions):
    n = len(recs)
    dsu = DSU(n)
    members = {i: {i} for i in range(n)}
    def compatible(A, B):
        # numeric conflicts
        for k in ('cap', 'vram'):
            va = [recs[i][k] for i in A if recs[i][k] is not None]
            vb = [recs[i][k] for i in B if recs[i][k] is not None]
            if va and vb:
                xs = sorted(set(va) | set(vb))
                for x in xs:
                    for y in xs:
                        if x != y and not rel_close(x, y): return False
                # all values must be pairwise close to represent one config
                for x in va:
                    for y in vb:
                        if not rel_close(x, y): return False
        for k in ('chip', 'mem', 'pt'):
            va = {recs[i][k].lower() for i in A if recs[i][k]}
            vb = {recs[i][k].lower() for i in B if recs[i][k]}
            if k == 'chip':
                # allow substring overlap
                for x in va:
                    for y in vb:
                        if x != y and not (x in y or y in x): return False
            else:
                if va and vb and va != vb: return False
        # brand compatibility at cluster level
        ba = {recs[i]['brand'].lower() for i in A if recs[i]['brand']}
        bb = {recs[i]['brand'].lower() for i in B if recs[i]['brand']}
        compat = {('hp', 'hpe'), ('hpe', 'hp')}
        for x in ba:
            for y in bb:
                if x != y and (x, y) not in compat: return False
        # mpn conflict at cluster level
        sa = set()
        for i in A: sa.update(mpn_chunks(recs[i]['mpn']))
        sb = set()
        for i in B: sb.update(mpn_chunks(recs[i]['mpn']))
        if sa and sb and _mpn_sets_conflict(sa, sb): return False
        # gpu chip signature and line tokens
        if recs[next(iter(A))]['pt'] == 'GPU':
            ga = set(); lb = set()
            for i in A: ga |= gpu_sigs(recs[i]); lb |= gpu_lines(recs[i])
            gb = set(); mb = set()
            for i in B: gb |= gpu_sigs(recs[i]); mb |= gpu_lines(recs[i])
            if ga and gb and not (ga & gb): return False
            if lb and mb and not (lb & mb): return False
        else:
            sa = set()
            for i in A: sa |= recs[i].get('series') or series_extract(recs[i])
            sb = set()
            for i in B: sb |= recs[i].get('series') or series_extract(recs[i])
            if sa and sb and not (sa & sb): return False
        # rare title token intersection
        import builtins
        ra = set(); rb = set()
        for i in A: ra |= recs[i]['rare']
        for i in B: rb |= recs[i]['rare']
        if ra and rb and not (ra & rb): return False
        return True
    edges = sorted([d for d in decisions if d[3] == 1], key=lambda d: -d[2])
    for i, j, s, d, f in edges:
        ri, rj = dsu.find(i), dsu.find(j)
        if ri == rj: continue
        if compatible(members[ri], members[rj]):
            new = members[ri] | members[rj]
            members[ri] = new
            del members[rj]
            dsu.p[rj] = ri
    clusters = [set(v) for v in members.values()]
    return clusters

# ---------------- fusion ----------------
FUSE_KEY = {'brand': 'brand', 'title': 'title', 'description': 'desc', 'price': 'price',
 'priceCurrency': 'cur', 'url': 'url', 'model': 'model', 'model_number': 'mpn',
 'product_type': 'pt', 'chipset_name': 'chip', 'vram_gb': 'vram', 'storage_gb': 'cap',
 'read_speed_mb_s': 'rd', 'write_speed_mb_s': 'wr', 'bus_type': 'bus', 'interface_type': 'iface',
 'width_mm': 'w', 'length_mm': 'l', 'height_mm': 'h', 'weight_g': 'wt',
 'storage_connection_type': 'conn', 'memory_type': 'mem', 'color': 'clr', 'form_factor': 'ff'}

def fuse(recs, clusters):
    rows = []
    prov = []
    clusters = sorted(clusters, key=lambda c: min(recs[i]['rid'] for i in c))
    for ci, c in enumerate(clusters):
        eid = 'E%05d' % (ci + 1)
        members = [recs[i] for i in sorted(c, key=lambda i: recs[i]['rid'])]
        row = {'_id': eid}
        for attr in ATTRS:
            k = FUSE_KEY[attr]
            vals = []
            for m in members:
                v = m.get(k)
                if v is None or v == '': continue
                vals.append((str(v) if not isinstance(v, float) else fmt_num(v), m['src'] + '-' + m['rid']))
            if not vals:
                row[attr] = ''
                continue
            cnt = collections.Counter(v for v, _ in vals)
            best = max(cnt.items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
            srcs = [rid for v, rid in vals if v == best]
            row[attr] = best
            prov.append((eid, attr, '|'.join(srcs)))
        rows.append(row)
    return rows, prov

def write_outputs(recs, decisions, clusters, rows, prov):
    os.makedirs(os.path.join(OUT, 'blocking'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'matching'), exist_ok=True)
    os.makedirs(os.path.join(OUT, 'fusion'), exist_ok=True)
    with open(os.path.join(OUT, 'blocking', 'candidates.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2'])
        for i, j in sorted((i, j) for i, j in cand_pairs):
            w.writerow([recs[i]['rid'], recs[j]['rid']])
    os.rename(os.path.join(OUT, 'blocking', 'candidates.csv.tmp'), os.path.join(OUT, 'blocking', 'candidates.csv'))
    with open(os.path.join(OUT, 'matching', 'scored_pairs.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'score', 'decision'])
        for i, j, s, d, _ in sorted(decisions):
            w.writerow([recs[i]['rid'], recs[j]['rid'], '%.4f' % s, d])
    os.rename(os.path.join(OUT, 'matching', 'scored_pairs.csv.tmp'), os.path.join(OUT, 'matching', 'scored_pairs.csv'))
    with open(os.path.join(OUT, 'correspondences.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'score'])
        for i, j, s, d, _ in sorted(decisions):
            if d == 1:
                w.writerow([recs[i]['rid'], recs[j]['rid'], '%.4f' % s])
    os.rename(os.path.join(OUT, 'correspondences.csv.tmp'), os.path.join(OUT, 'correspondences.csv'))
    with open(os.path.join(OUT, 'membership.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['record_id', 'source', 'cluster_id'])
        for row in rows:
            pass
        # rebuild membership from clusters
        for ci, c in enumerate(sorted(clusters, key=lambda c: min(recs[i]['rid'] for i in c))):
            eid = 'E%05d' % (ci + 1)
            for i in sorted(c, key=lambda i: recs[i]['rid']):
                w.writerow([recs[i]['rid'], recs[i]['src'], eid])
    os.rename(os.path.join(OUT, 'membership.csv.tmp'), os.path.join(OUT, 'membership.csv'))
    with open(os.path.join(OUT, 'fused.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=['_id'] + ATTRS)
        w.writeheader()
        for row in rows: w.writerow(row)
    os.rename(os.path.join(OUT, 'fused.csv.tmp'), os.path.join(OUT, 'fused.csv'))
    with open(os.path.join(OUT, 'fusion', 'provenance.csv.tmp'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['_id', 'attribute', 'record_ids'])
        for eid, attr, rids in prov:
            w.writerow([eid, attr, rids])
    os.rename(os.path.join(OUT, 'fusion', 'provenance.csv.tmp'), os.path.join(OUT, 'fusion', 'provenance.csv'))

def mark_rare(recs):
    df = collections.Counter()
    for r in recs:
        r['ttoks'] = set(t for t in toks(r['title']) if len(t) >= 3)
        for t in set(r['ttoks']): df[t] += 1
    for r in recs:
        r['rare'] = {t for t in r['ttoks'] if df[t] <= 30 and not is_spec_token(t)}

def run_matching_stage(recs):
    global cand_pairs
    mark_rare(recs)
    cand_pairs = build_candidates(recs)
    print('candidate pairs:', len(cand_pairs))
    scored = match(recs, cand_pairs)
    decisions = decide(scored)
    print('decision=1:', sum(1 for d in decisions if d[3] == 1))
    clusters = cluster(recs, decisions)
    sizes = collections.Counter(len(c) for c in clusters)
    print('clusters:', len(clusters), 'sizes:', dict(sorted(sizes.items())))
    rows, prov = fuse(recs, clusters)
    write_outputs(recs, decisions, clusters, rows, prov)
    return clusters


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    recs = load_all()
    write_normalization(recs)
    write_sm_mapping()
    print('normalized', len(recs), 'records')
    run_matching_stage(recs)
