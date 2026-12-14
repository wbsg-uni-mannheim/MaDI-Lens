"""Normalize the 4 source tables into target-schema attributes.

Structured fields come from the source extraction; text (title/desc) is used to
fix units (e.g. a structured capacity of 1.0 on a "1TB" title) and to fill
missing values. Output: submission/normalization/<source>.csv and
work/norm.csv (normalized values + raw fields, used by blocking/matching).
"""
import csv, json, os, re, sys
from collections import Counter

BASE = 'task/input/data/'
TARGET_ATTRS = ['id','brand','title','description','price','priceCurrency','url','model',
                'model_number','product_type','chipset_name','vram_gb','storage_gb',
                'read_speed_mb_s','write_speed_mb_s','bus_type','interface_type',
                'width_mm','length_mm','height_mm','weight_g','storage_connection_type',
                'memory_type','color','form_factor']

def num(x):
    if x is None: return None
    s = str(x).strip().replace(',', '')
    try: return float(s)
    except ValueError: return None

def fmt(x):
    if x is None: return ''
    if isinstance(x, float) and x == int(x): return str(int(x))
    return ('%g' % x) if isinstance(x, float) else str(x)

# ---------- capacity ----------
def cap_candidates(text):
    out = []
    for m in re.finditer(r'(?<!\d)(\d+(?:[.,]\d+)?)\s*(TB|GB|TO)(?![A-Za-z])', text, re.I):
        v = float(m.group(1).replace(',', '.'))
        u = m.group(2).upper()
        if u == 'TO': u = 'TB'
        if u == 'GB' and v > 100000: continue
        if u == 'TB' and v > 100: continue
        # avoid "TBW"/buffer/cache contexts
        pre = text[max(0, m.start()-12):m.start()].upper()
        post = text[m.end():m.end()+4].upper()
        if post.startswith('W'): continue          # TBW write endurance
        if 'BUFFER' in pre or 'CACHE' in pre: continue
        out.append((v, u))
    return out

def norm_storage_gb(struct_cap, cat, title, desc):
    text = (title or '') + ' ' + (desc or '')
    cands = cap_candidates(text)
    gb_c = [v for v, u in cands if u == 'GB']
    tb_c = [v for v, u in cands if u == 'TB']
    s = num(struct_cap)
    if s is not None:
        if any(abs(v - s) < 0.01 for v in tb_c):      # structured TB value in GB column
            return s * 1000.0
        if any(abs(v - s) < 0.01 for v in gb_c):
            return s
        if s >= 100:                                   # plausible GB range, trust it
            return s
        if s < 100 and cat == 'USB_STICK':
            return s
        if tb_c:                                       # e.g. struct 1.0, title "1.92 TB"
            return max(tb_c) * 1000.0
        return s
    # no structured value: prefer TB values, then GB values from title, then desc
    tb = [v for v, u in cap_candidates(title or '') if u == 'TB']
    gbt = [v for v, u in cap_candidates(title or '') if u == 'GB']
    if tb: return max(tb) * 1000.0
    if gbt: return max(gbt)
    gbd = [v for v, u in cap_candidates(desc or '') if u == 'GB']
    if gbd: return max(gbd)
    tbd = [v for v, u in cap_candidates(desc or '') if u == 'TB']
    if tbd: return max(tbd) * 1000.0
    return None

# ---------- speeds ----------
SPEED_RE = re.compile(r'(\d{2,5}(?:[.,]\d+)?)\s*(MB/s|MBPS|MB/S|Mbs|Mb/s|Mbps)\b', re.I)
def speed_candidates(text):
    out = []
    for m in SPEED_RE.finditer(text or ''):
        v = float(m.group(1).replace(',', '.'))
        if v > 20000: v = v / 8.0     # megabits
        if 1 <= v <= 20000: out.append(v)
    return out

def norm_speed(struct_v, key, title, desc):
    s = num(struct_v)
    text = (title or '') + ' ' + (desc or '')
    # paired "2550/2100 MB/s" -> read/write
    pair = re.search(r'(\d{2,5})\s*/\s*(\d{2,5})\s*(?:MB/s|MBPS)\b', text, re.I)
    if pair:
        r, w = float(pair.group(1)), float(pair.group(2))
        if s is None or any(abs(v - s) < 1 for v in (r, w)):
            return r if key == 'rd' else w
    if s is not None and 1 <= s <= 20000: return s
    if s is not None and 20000 < s <= 160000: return s / 8.0
    cands = speed_candidates(text)
    if key == 'rd' and cands: return max(cands)
    if key == 'wr' and cands: return min(cands)
    return s if s is not None else None

# ---------- vram ----------
def norm_vram(struct_v, cat, title, desc):
    s = num(struct_v)
    if s is not None and 0.5 <= s <= 128: return s
    text = (title or '') + ' ' + (desc or '')
    m = re.search(r'(\d+(?:\.\d+)?)\s*GB\s*(?:GDDR|HBM|DDR|Memory)', text, re.I)
    if m: return float(m.group(1))
    m = re.search(r'(?:GDDR|HBM)\S*\s*(\d+(?:\.\d+)?)\s*GB', text, re.I)
    if m: return float(m.group(1))
    if cat == 'GPU':
        m = re.search(r'\b(\d{1,2})\s*GB\b', title or '', re.I)
        if m: return float(m.group(1))
    return None

# ---------- chipset ----------
CHIP_RE = re.compile(r'(GeForce\s+(?:RTX|GTX|GT)\s*[\dA-Z]+(?:\s*(?:Ti|SUPER|Super))?|Radeon\s+(?:RX|PRO)\s*[\dA-Z]+(?:\s*\w+)?|Quadro\s+[\w\d ]+|FirePro\s+[\w\d ]+)', re.I)
def norm_chip(struct_v, title, desc):
    v = (struct_v or '').strip()
    if v:
        v = re.sub(r'^(NVIDIA|AMD)\s+', '', v, flags=re.I).strip()
        v = re.sub(r'\bSUPER\b', 'Super', v, flags=re.I)
        return v
    text = (title or '') + ' ' + (desc or '')
    m = CHIP_RE.search(text)
    if m:
        c = re.sub(r'\s+', ' ', m.group(1)).strip()
        c = re.sub(r'\bSUPER\b', 'Super', c, flags=re.I)
        return c
    return None

# ---------- memory type ----------
MEM_TOKENS = ['GDDR7','GDDR6X','GDDR6','GDDR5X','GDDR5','GDDR4','GDDR3','HBM3E','HBM3','HBM2E','HBM2','HBM1','HBM',
              'LPDDR5X','LPDDR5','LPDDR4X','LPDDR4','LPDDR3','DDR5','DDR4','DDR3L','DDR3','DDR2',
              'V-NAND','NAND','TLC','MLC','SLC','QLC','XPOINT']
def norm_mem(struct_v, cat, title, desc):
    vals = []
    for v in [struct_v]:
        if v: vals.append(str(v))
    text = (title or '') + ' ' + (desc or '')
    joined = ' '.join(vals).upper().replace(' ', '').replace('-', '')
    joined = joined.replace('GDRR', 'GDDR').replace('GDD', 'GDDR')
    if cat == 'GPU' and re.fullmatch(r'DDR\d', joined): joined = 'G' + joined
    for t in MEM_TOKENS:
        if t in joined.replace('-', ''): return t
    tu = text.upper()
    for t in MEM_TOKENS:
        if t in tu.replace(' ', ''): return t
    return None

# ---------- bus / interface ----------
def norm_bus(struct_v, iface_v, cat, title, desc):
    v = (struct_v or '').strip()
    text = title or ''
    vl = v.lower()
    def pcie_gen(s):
        m = re.search(r'(\d(?:\.\d)?)', s)
        return m.group(1) if m else None
    if vl:
        if 'sata' in vl or 'serial ata' in vl:
            if re.search(r'6|iii|600', vl): return 'SATA 6Gb/s'
            if re.search(r'3\s*g|ii\b|300|3gbps', vl) and 'iii' not in vl: return 'SATA 3Gb/s'
            if '1.5' in vl or '150' in vl: return 'SATA 1.5Gb/s'
            return 'SATA'
        if 'sas' in vl:
            if '12' in vl: return 'SAS 12Gb/s'
            if '6' in vl: return 'SAS 6Gb/s'
            if re.search(r'\b3\s*g|3gb', vl): return 'SAS 3Gb/s'
            return 'SAS'
        if 'usb' in vl:
            if '2.0' in vl: return 'USB 2.0'
            if '3.2' in vl:
                if '2x2' in vl: return 'USB 3.2 Gen 2x2'
                if 'gen 2' in vl or 'gen2' in vl: return 'USB 3.2 Gen 2'
                return 'USB 3.2 Gen 1'
            if '3.1' in vl:
                if 'gen 2' in vl or 'gen2' in vl: return 'USB 3.2 Gen 2'
                return 'USB 3.2 Gen 1'
            if '3.0' in vl or 'gen 1' in vl: return 'USB 3.2 Gen 1'
            return 'USB'
        if 'thunderbolt' in vl:
            m = re.search(r'(\d)', vl)
            return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
        if 'firewire' in vl or '1394' in vl: return 'FireWire'
        if 'pcie' in vl.replace('-', '') or 'pci express' in vl or 'pci-e' in vl:
            m = re.search(r'x\s*(\d)', vl)
            lanes = 'x' + m.group(1) if m else None
            g = re.search(r'gen\s*(\d(?:\.\d)?)', vl)
            gen = g.group(1) if g else pcie_gen(vl.replace('gen', ''))
            if gen and '.' not in gen and len(gen) == 1: gen = gen + '.0'
            base = 'PCIe ' + gen if gen else 'PCIe'
            return (base + ' ' + lanes) if lanes else base
        if re.fullmatch(r'\d+\s*g\b', vl):  # "12G", "3G" with SAS interface
            n = int(re.search(r'\d+', vl).group(0))
            return f'SAS {n}Gb/s'
        if re.fullmatch(r'\d+(\.\d+)?', vl):  # bare generation, e.g. "4.0"
            iface_l = (iface_v or '').lower()
            if 'sas' in iface_l: return f'SAS {v}Gb/s'
            if 'sata' in iface_l:
                return {'3.0': 'SATA 6Gb/s', '6.0': 'SATA 6Gb/s', '2.0': 'SATA 3Gb/s'}.get(vl, 'SATA')
            return 'PCIe ' + vl
        return v
    # fallback: derive from interface
    il = (iface_v or '').lower()
    if 'sata' in il: return 'SATA 6Gb/s' if ('6' in il or 'iii' in il or '600' in il) else 'SATA'
    if 'sas' in il: return 'SAS'
    if 'usb' in il: return 'USB'
    if 'nvme' in il: return 'PCIe'
    if cat == 'GPU' or 'pcie' in text.lower(): return 'PCIe'
    return None

def norm_iface(struct_v, title, desc):
    v = (struct_v or '').strip().lower()
    if v:
        vs = v.replace(' ', '').replace('-', '')
        if 'msata' in vs: return 'mSATA'
        if 'serialata' in vs or 'sata' in vs: return 'SATA'
        if vs in ('otg',): return 'USB'
        if 'nvme' in vs or 'nvm' in vs: return 'NVMe'
        if 'sas' in vs: return 'SAS'
        if 'lightning' in vs: return 'Lightning'
        if 'usb' in vs or 'typec' in vs: return 'USB'
        if 'pcie' in vs: return 'PCIe'
        return (struct_v or '').strip()
    text = ((title or '') + ' ' + (desc or '')).lower()
    if 'lightning' in text: return 'Lightning'
    if 'nvme' in text: return 'NVMe'
    if 'msata' in text: return 'mSATA'
    if ' sas' in text or 'sas ' in text: return 'SAS'
    if 'sata' in text or 'serial ata' in text: return 'SATA'
    return None

# ---------- form factor / connection ----------
def norm_ff(struct_v, cat, title, desc):
    v = (struct_v or '').strip()
    vl = v.lower().replace('\\"', '"')
    if vl:
        if re.match(r'^2[.,]?5', vl) or '2.5' in vl or '2,5' in vl:
            if 'sff' in vl: return '2.5-inch'
            return '2.5-inch'
        if re.match(r'^3[.,]?5', vl) or '3.5' in vl or '3,5' in vl:
            if 'lff' in vl: return '3.5-inch'
            return '3.5-inch'
        if 'msata' in vl: return 'mSATA'
        if 'm.2' in vl or 'm2' in vl or '2280' in vl or '2280' in vl:
            if '2280' in vl: return 'M.2 2280'
            return 'M.2'
        if 'low profile' in vl: return 'Low Profile'
        if 'u.2' in vl or 'sff-8639' in vl: return 'U.2'
        if 'external' in vl or 'portable' in vl: return 'External'
        if 'atx' in vl: return 'ATX'
        return v
    text = ((title or '') + ' ' + (desc or '')).lower()
    if 'm.2' in text or '2280' in text: return 'M.2'
    if '3.5' in text or '3,5' in text: return '3.5-inch'
    if '2.5' in text or '2,5' in text: return '2.5-inch'
    if cat == 'USB_STICK': return 'External'
    return None

def norm_conn(struct_v, cat, iface, bus, ff):
    v = (struct_v or '').strip().lower()
    if v:
        if 'msata' in v: return 'mSATA'
        if 'm.2' in v or v == 'm2': return 'M.2'
        if 'sata' in v: return 'SATA'
        if 'sas' in v: return 'SAS'
        if 'pcie' in v.replace('-', '') or 'pci' in v: return 'PCIe'
        if 'usb' in v or 'type' in v: return 'USB'
        if 'nvme' in v: return 'PCIe'
        # form-factor-only values like "2.5-inch" -> use interface
        pass
    il = (iface or '').lower()
    if 'nvme' in il: return 'PCIe'
    if 'sata' in il: return 'SATA'
    if 'sas' in il: return 'SAS'
    if 'usb' in il: return 'USB'
    bl = (bus or '').lower()
    if 'sata' in bl: return 'SATA'
    if 'sas' in bl: return 'SAS'
    if 'usb' in bl: return 'USB'
    if 'pcie' in bl.replace('-', ''): return 'PCIe'
    if cat == 'GPU': return 'PCIe'
    return None

# ---------- color ----------
COLOR_MAP = {'negru':'Black','zwart':'Black','sort':'Black','dyb sort':'Black','nero':'Black','noir':'Black',
             'schwarz':'Black','preto':'Black','negro':'Black','zilver':'Silver','argintiu':'Silver',
             'silber':'Silver','grigio':'Gray','grijs':'Gray','grau':'Gray','blauw':'Blue','blu':'Blue',
             'bleu':'Blue','bianco':'White','weiss':'White','blanc':'White','wit':'White','rosu':'Red',
             'rosso':'Red','rouge':'Red','rot':'Red','verde':'Green','vert':'Green','grun':'Green',
             'galben':'Yellow','giallo':'Yellow','jaune':'Yellow','alb':'White','albastru':'Blue',
             'metallic':'Metallic','gri':'Gray','czarny':'Black','bialy':'White','czarne':'Black'}
def norm_color(struct_v, title):
    v = (struct_v or '').strip()
    if not v:
        m = re.search(r'\b(Black|White|Silver|Blue|Red|Green|Gray|Grey|Yellow|Orange|Purple|Pink|Gold)\b', title or '', re.I)
        if m and re.search(r'color|colour|colr', (title or '').lower()):
            v = m.group(1)
    if not v: return None
    v = v.replace('+', '/').replace(' and ', '/')
    parts = [p.strip() for p in v.split('/') if p.strip()]
    out = []
    for p in parts:
        pl = p.lower()
        pl = COLOR_MAP.get(pl, p)
        p = pl.strip().capitalize()
        out.append(p)
    return '/'.join(out)

# ---------- brand ----------
BRAND_ALIAS = {'western digital':'WD','wd':'WD','wdc':'WD','hewlett packard enterprise':'HPE','hpe':'HPE',
               'hewlett packard':'HP','hewlett-packard':'HP','hp':'HP','patriot memory':'Patriot','patriot':'Patriot',
               'kingston technology':'Kingston','kingston':'Kingston','adata':'ADATA','a-data':'ADATA',
               'sandisk':'SanDisk','san disk':'SanDisk','hgst':'HGST','intel':'Intel','samsung':'Samsung',
               'seagate':'Seagate','toshiba':'Toshiba','crucial':'Crucial','corsair':'Corsair','gigabyte':'Gigabyte',
               'asus':'ASUS','msi':'MSI','sapphire':'Sapphire','zotac':'ZOTAC','pny':'PNY','lenovo':'Lenovo',
               'dell':'Dell','transcend':'Transcend','verbatim':'Verbatim','goodram':'GoodRam','kioxia':'Kioxia',
               'micron':'Micron','supermicro':'Supermicro','fujitsu':'Fujitsu','apacer':'Apacer','emtec':'Emtec',
               'philips':'Philips','intenso':'Intenso','plugable':'Plugable','startech':'StarTech.com'}
KNOWN_BRANDS = sorted(set(BRAND_ALIAS.keys()) | {'xpg','lacie','lexar','netac','axiom','inland','sony','hama','qumo','team','emtec','apacer','goodram','kioxia','plextor','fantech','toshiba','panasonic','dane-elec','wintec','pentium',' Buffalo'}, key=len, reverse=True)
LINE_BRAND = {'skyhawk':'Seagate','exos':'Seagate','ironwolf':'Seagate','barracuda':'Seagate','constellation':'Seagate','nytro':'Seagate','970 evo':'Samsung','970 pro':'Samsung','860 evo':'Samsung','870 evo':'Samsung','850 evo':'Samsung','evo plus':'Samsung','barraCuda':'Seagate','worldwide':'Seagate','st8':'Seagate','st1':'Seagate','st2':'Seagate','st3':'Seagate','st4':'Seagate','st5':'Seagate','st6':'Seagate','st9':'Seagate','wd':'WD','data traveler':'Kingston','dt1':'Kingston','dt5':'Kingston','tx31':'Kingston'}
def norm_brand(struct_v, title, model=''):
    v = (struct_v or '').strip()
    if not v:
        t = (title or '')
        tl = t.lower()
        for b in KNOWN_BRANDS:
            if tl[:40].find(b) >= 0: v = b; break
        if not v:
            for k, b in LINE_BRAND.items():
                if k.lower() in tl.lower() or k.lower() in (model or '').lower():
                    v = b; break
        if not v:
            m = re.match(r'^([A-Za-z][\w\'\-]+)', t)
            v = m.group(1) if m else None
    if not v: return None
    key = v.lower().strip()
    return BRAND_ALIAS.get(key, v.strip())

# ---------- product type ----------
def norm_cat(struct_v, title, desc):
    v = (struct_v or '').strip().upper()
    if v in ('GPU','SSD','HDD','USB_STICK'): return v
    text = ((title or '') + ' ' + (desc or '')).lower()
    if 'usb' in text and ('stick' in text or 'flash' in text or 'pen drive' in text or 'pendrive' in text):
        return 'USB_STICK'
    if 'graphics' in text or 'geforce' in text or 'radeon' in text: return 'GPU'
    if 'ssd' in text or 'solid state' in text: return 'SSD'
    if 'hard disk' in text or 'hard drive' in text or 'hdd' in text: return 'HDD'
    return None

def main():
    rows = list(csv.DictReader(open('work/unified.csv')))
    out = []
    for r in rows:
        title, desc = r['title'], r['desc']
        cat = norm_cat(r['cat'], title, desc)
        o = {
            'id': r['record_id'],
            'brand': norm_brand(r['brand'], title, r['model']) or '',
            'title': title or '',
            'description': (desc or '')[:10000],
            'price': fmt(num(r['price'])) if num(r['price']) is not None else '',
            'priceCurrency': (r['currency'] or '').strip().upper()[:3],
            'url': r['url'] or '',
            'model': (r['model'] or '').strip(),
            'model_number': (r['mpn'] or '').strip(),
            'product_type': cat or '',
            'chipset_name': norm_chip(r['chip'], title, desc) or '',
            'vram_gb': fmt(norm_vram(r['vram'], cat, title, desc)) if norm_vram(r['vram'], cat, title, desc) else '',
            'storage_gb': (fmt(norm_storage_gb(r['cap'], cat, title, desc))
                           if (cat != 'GPU' and norm_storage_gb(r['cap'], cat, title, desc)) else ''),
            'read_speed_mb_s': fmt(norm_speed(r['rd'], 'rd', title, desc)) if norm_speed(r['rd'], 'rd', title, desc) else '',
            'write_speed_mb_s': fmt(norm_speed(r['wr'], 'wr', title, desc)) if norm_speed(r['wr'], 'wr', title, desc) else '',
            'bus_type': norm_bus(r['bus'], r['iface'], cat, title, desc) or '',
            'interface_type': norm_iface(r['iface'], title, desc) or '',
            'width_mm': fmt(num(r['w'])) if num(r['w']) else '',
            'length_mm': fmt(num(r['l'])) if num(r['l']) else '',
            'height_mm': fmt(num(r['h'])) if num(r['h']) else '',
            'weight_g': fmt(num(r['wt'])) if num(r['wt']) else '',
            'storage_connection_type': norm_conn(r['conn'], cat, r['iface'], r['bus'], r['ff']) or '',
            'memory_type': norm_mem(r['mem'], cat, title, desc) or '',
            'color': norm_color(r['color'], title) or '',
            'form_factor': norm_ff(r['ff'], cat, title, desc) or '',
        }
        out.append(o)
        r.update({k: o[k] for k in TARGET_ATTRS})
    os.makedirs('submission/normalization', exist_ok=True)
    for src in ['dataset_1','dataset_2','dataset_3','dataset_4']:
        subset = [o for o, r in zip(out, rows) if r['source'] == src]
        with open(f'submission/normalization/{src}.csv.tmp', 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=['record_id'] + TARGET_ATTRS)
            w.writeheader()
            for o, r in zip(subset, [r for r in rows if r['source'] == src]):
                row = dict(o); row['record_id'] = r['record_id']; row.pop('id')
                w.writerow(row)
        os.rename(f'submission/normalization/{src}.csv.tmp', f'submission/normalization/{src}.csv')
    # work file for matching: source + record_id + normalized attrs + key raw fields
    with open('work/norm.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['source','record_id'] + TARGET_ATTRS + ['raw_cap','raw_chip','raw_bus','raw_iface','raw_ff','raw_conn'])
        w.writeheader()
        for r in rows:
            row = {k: r[k] for k in TARGET_ATTRS}
            row['source'] = r['source']; row['record_id'] = r['record_id']
            row['raw_cap'] = r['cap'] or ''; row['raw_chip'] = r['chip'] or ''
            row['raw_bus'] = r['bus'] or ''; row['raw_iface'] = r['iface'] or ''
            row['raw_ff'] = r['ff'] or ''; row['raw_conn'] = r['conn'] or ''
            w.writerow(row)
    # sm_mapping.csv
    mapping = [
        # target_attr, col per source, score
        ('brand', ['manufacturer','brandName','Brand','mfr']),
        ('title', ['product_name','name','ProductTitle','name']),
        ('description', ['product_description','descriptionText','Details','desc']),
        ('price', ['list_price','priceAmount','Price','amt']),
        ('priceCurrency', ['currency_code','currency','Currency','cur']),
        ('url', ['product_url','productUrl','Link','link']),
        ('model', ['model_name','modelName','Model','mdl']),
        ('model_number', ['manufacturer_part_number','mpn','PartNo','pn']),
        ('product_type', ['category','productCategory','Type','cat']),
        ('chipset_name', ['gpu_chipset','chipset','Chipset','chip']),
        ('vram_gb', ['video_memory_gb','vramGb','MemorySizeGB','vram']),
        ('storage_gb', ['capacity_gb','capacityGb','CapacityGB','cap_gb']),
        ('read_speed_mb_s', ['sequential_read_mb_s','readSpeedMbps','ReadMBs','rd_mbs']),
        ('write_speed_mb_s', ['sequential_write_mb_s','writeSpeedMbps','WriteMBs','wr_mbs']),
        ('bus_type', ['bus_standard','busType','Bus','bus']),
        ('interface_type', ['interface','interfaceType','Interface','iface']),
        ('width_mm', ['width_millimeters','widthMm','WidthMM','w_mm']),
        ('length_mm', ['length_millimeters','depthMm','LengthMM','l_mm']),
        ('height_mm', ['height_millimeters','heightMm','HeightMM','h_mm']),
        ('weight_g', ['weight_grams','weightG','WeightG','wt_g']),
        ('storage_connection_type', ['connector','connectionType','Connector','conn']),
        ('memory_type', ['memory_technology','memoryType','MemoryType','mem']),
        ('color', ['colour','color','Colour','clr']),
        ('form_factor', ['form_factor','formFactor','FormFactor','ff']),
    ]
    with open('submission/sm_mapping.csv.tmp', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['source_dataset','source_column','target_dataset','target_column','score'])
        for attr, cols in mapping:
            for ds, col in zip(['dataset_1','dataset_2','dataset_3','dataset_4'], cols):
                w.writerow([ds, col, 'hardware_trimmed', attr, 1.0])
    os.rename('submission/sm_mapping.csv.tmp', 'submission/sm_mapping.csv')
    print('normalized', len(out))

if __name__ == '__main__':
    main()
