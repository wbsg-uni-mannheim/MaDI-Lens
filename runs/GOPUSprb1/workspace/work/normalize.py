"""Normalize each source (target-named columns from sm.py) into target-schema format.
Writes work/norm/<source>.pkl (typed values) and submission/normalization/<source>.csv."""
import os, re, math, json
import pandas as pd

B = os.path.dirname(os.path.abspath(__file__)) + '/..'
T = ['id','brand','title','description','price','priceCurrency','url','model','model_number','product_type','chipset_name','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','bus_type','interface_type','width_mm','length_mm','height_mm','weight_g','storage_connection_type','memory_type','color','form_factor']
NUM = ['price','vram_gb','storage_gb','read_speed_mb_s','write_speed_mb_s','width_mm','length_mm','height_mm','weight_g']

def s(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    x = str(x).replace('®', '').replace('™', '').strip()
    return x or None

# ---------------- brand
BRAND_ALIAS = {
    'wd': 'Western Digital', 'western digital': 'Western Digital', 'western digital corporation': 'Western Digital',
    'wd western digital': 'Western Digital', 'wd_black': 'Western Digital', 'asus': 'ASUS', 'rog strix': 'ASUS', '华硕': 'ASUS', 'gigabyte': 'Gigabyte', 'aorus': 'Gigabyte',
    'zotac': 'Zotac', 'zotac gaming': 'Zotac', 'kingston': 'Kingston', 'kingston technology': 'Kingston',
    'kingston digital': 'Kingston', 'hyperx': 'Kingston', 'adata': 'ADATA', 'a-data': 'ADATA', 'adata xpg': 'ADATA',
    'xpg': 'ADATA', 'seagate': 'Seagate', 'barracuda': 'Seagate', 'firecuda': 'Seagate', 'ironwolf': 'Seagate',
    'exos': 'Seagate', 'hikvision seagate': 'Seagate', 'sg': 'Seagate', 'samsung': 'Samsung', 'sandisk': 'SanDisk',
    'hpe': 'HPE', 'hewlett packard enterprise': 'HPE', 'hp enterprise': 'HPE', 'midline': 'HPE',
    'hp': 'HP', 'hewlett-packard': 'HP', 'hewlett packard': 'HP', 'hewlett packard hp': 'HP',
    'sapphire': 'Sapphire', 'sapphire technology': 'Sapphire', 'lacie': 'LaCie', 'la cie': 'LaCie', 'seagate lacie': 'LaCie',
    'corsair': 'Corsair', 'patriot': 'Patriot', 'patriot memory': 'Patriot', 'msi': 'MSI', 'pny': 'PNY',
    'palit': 'Palit', 'powercolor': 'PowerColor', 'nvidia': 'NVIDIA', 'intel': 'Intel', 'crucial': 'Crucial',
    'team group': 'Team Group', 'teamgroup': 'Team Group', 'team': 'Team Group', 'asrock': 'ASRock',
    'fujitsu': 'Fujitsu', 'dell equallogic': 'Dell', 'maxtor/seagate': 'Maxtor', 'radeon': 'AMD',
    'toshiba': 'Toshiba', 'micron': 'Micron', 'evga': 'EVGA', 'xfx': 'XFX', 'transcend': 'Transcend',
    'silicon power': 'Silicon Power', 'intenso': 'Intenso', 'inno3d': 'Inno3D', 'sabrent': 'Sabrent', 'lexar': 'Lexar',
    'amd': 'AMD', 'dell': 'Dell', 'lenovo': 'Lenovo', 'g-technology': 'G-Technology', 'istorage': 'iStorage',
}
TITLE_BRANDS = ['western digital', 'wd', 'seagate', 'samsung', 'gigabyte', 'asus', 'kingston', 'hpe', 'hp', 'msi',
                'toshiba', 'intel', 'sandisk', 'zotac', 'crucial', 'adata', 'sapphire', 'corsair', 'evga', 'pny',
                'palit', 'patriot', 'lacie', 'xpg', 'silicon power', 'xfx', 'micron', 'transcend', 'powercolor',
                'intenso', 'dell', 'lenovo', 'nvidia', 'inno3d', 'sabrent', 'asrock', 'lexar', 'fujitsu', 'amd',
                'hewlett packard enterprise', 'aorus', 'barracuda', 'ironwolf', 'firecuda']

LINE_BRANDS = [(r'my passport|wd_?black|\bwd\b', 'Western Digital'), (r'skyhawk|exos|constellation|barracuda|ironwolf|firecuda|backup plus|\bst\d{3,5}[a-z]{2}', 'Seagate'),
               (r'\bt[57] portable|\b(860|870|970|980) (evo|pro|qvo)|\bm3 portable', 'Samsung'), (r'\bkc\d{3,4}\b|\ba400\b', 'Kingston')]

def norm_brand(b, title):
    b = s(b)
    if b:
        k = b.lower().replace('®', '').strip()
        return BRAND_ALIAS.get(k, b)
    t = (title or '').lower()
    for pat, br in LINE_BRANDS:
        if re.search(pat, t): return br
    for tb in TITLE_BRANDS:
        if re.search(r'(^|[^a-z0-9])' + re.escape(tb) + r'($|[^a-z0-9])', t[:60]):
            return BRAND_ALIAS.get(tb, tb)
    return None

# ---------------- numbers
def fnum(x):
    if x is None: return None
    try:
        if isinstance(x, str):
            x = x.strip().replace(',', '')
            if not x: return None
        v = float(x)
        return None if math.isnan(v) else v
    except Exception:
        return None

def fmt(v):
    if v is None: return ''
    v = round(v, 3)
    if abs(v - round(v)) < 1e-9: return str(int(round(v)))
    return ('%.3f' % v).rstrip('0').rstrip('.')

CAP_RE = re.compile(r'(\d+(?:[.,]\d+)?)\s*(TB|GB|TO|GO)\b', re.I)

def caps_in(text):
    out = []
    for m in CAP_RE.finditer(text or ''):
        n = float(m.group(1).replace(',', '.'))
        u = m.group(2).upper()
        out.append(n * 1000 if u in ('TB', 'TO') else n)
    return out

def norm_storage(raw, title, desc, ptype):
    if ptype == 'GPU': return None
    v = fnum(raw)
    tc = caps_in(title)
    if v is not None:
        if v * 1000 in tc and v not in tc:
            v = v * 1000
        elif v < 20 and ptype in ('HDD', 'SSD') and not tc and v * 1000 in caps_in(desc):
            v = v * 1000
        return v
    if tc:
        return tc[0]
    return None

def norm_vram(raw, title, ptype):
    v = fnum(raw)
    if v is not None:
        if v >= 256: v = v / 1024
        if abs(v - 1.024) < 1e-6: v = 1.0
        return v
    if ptype == 'GPU':
        m = re.search(r'(\d+)\s*G(?:B|D)?\b', title or '')
        m = re.search(r'\b(\d{1,2})\s*GB\b', title or '', re.I)
        if m: return float(m.group(1))
    return None

def norm_speed(raw, text):
    v = fnum(raw)
    if v is None: return None
    if v < 10 and re.search(re.escape(fmt(v)) + r'\s*GB/?s', text or '', re.I):
        v = v * 1000
    return v

def norm_dim(raw, text):
    v = fnum(raw)
    if v is None: return None
    t = text or ''
    num = re.escape(fmt(v))
    if re.search(num + r'\s*cm\b', t, re.I): return v * 10
    if re.search(num + r'\s*(\"|”|″|in\b|inch)', t, re.I) and v < 20: return v * 25.4
    return v

def norm_weight(raw, text):
    v = fnum(raw)
    if v is None: return None
    t = text or ''
    num = re.escape(fmt(v))
    if re.search(num + r'\s*(lb|lbs|pound)', t, re.I): return v * 453.592
    if re.search(num + r'\s*oz', t, re.I): return v * 28.3495
    if re.search(num + r'\s*kg', t, re.I): return v * 1000
    if re.search(num + r'\s*g\b', t, re.I): return v
    if v < 5: return v * 1000
    return v

# ---------------- categorical
def size_of(x):
    xl = x.lower()
    if 'msata' in xl: return 'mSATA'
    if 'u.2' in xl: return 'U.2'
    if re.search(r'm\.?2|2280|22\s*x\s*80|2242|2230', xl): return 'M.2'
    if re.search(r'2[.,]\s?5|\bsff\b', xl): return '2.5-inch'
    if re.search(r'3[.,]\s?5|\blff\b', xl): return '3.5-inch'
    return None

def norm_form_factor(x):
    x = s(x)
    if not x: return None
    xl = x.lower()
    if '2.5' in xl and '3.5' in xl and 'carrier' not in xl and '-' in xl: return x
    z = size_of(x)
    if z and z != 'U.2': return z
    if re.search(r'low[\s-]?profile', xl): return 'Low Profile'
    if 'atx' in xl and 'mini' not in xl: return 'ATX'
    if 'external' in xl or 'portable' in xl: return 'External'
    return x

def norm_conn(x):
    x = s(x)
    if not x: return None
    xl = x.lower()
    z = size_of(x)
    if z in ('M.2', 'mSATA'): return z
    usb = None
    if 'lightning' in xl: usb = 'Lightning'
    elif re.search(r'type[\s-]?c|usb[\s-]?c\b', xl): usb = 'USB-C'
    elif 'usb' in xl or 'type-a' in xl or 'type a' in xl: usb = 'USB'
    if usb and not z: return usb
    iface = None
    if 'sas' in xl: iface = 'SAS'
    elif 'sata' in xl: iface = 'SATA'
    if z == 'U.2': return 'U.2'
    if z:
        return z + (' ' + iface if iface else '')
    if iface: return iface
    return x

def norm_bus(x, iface=None):
    x = s(x)
    if not x: return None
    xl = x.lower().replace('×', 'x')
    if 'thunderbolt' in xl:
        m = re.search(r'thunderbolt\s*(\d)', xl)
        return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
    if 'usb' in xl:
        if re.search(r'gen\.?\s*2\s*x\s*2', xl): return 'USB 3.2 Gen 2x2'
        if re.search(r'gen\.?\s*2', xl) or '10gbps' in xl.replace(' ', ''):
            return 'USB 3.2 Gen 2' if '3.2' in xl else 'USB 3.1 Gen 2'
        if re.search(r'gen\.?\s*1', xl) or re.search(r'usb\s*3(\.0)?\b', xl) or '3.0' in xl: return 'USB 3.0'
        if '3.1' in xl: return 'USB 3.1'
        if '3.2' in xl: return 'USB 3.2'
        if '2.0' in xl: return 'USB 2.0'
        return 'USB'
    if 'firewire' in xl: return 'FireWire'
    if re.search(r'pci|gen\s*\d|nvme', xl):
        gen = None
        m = re.search(r'(?:gen\s*\.?\s*|pci[\w\s-]*?)(\d)\.(\d)', xl) or re.search(r'\b([2-5])\.([01])\b', xl)
        if m: gen = m.group(1) + '.' + m.group(2)
        else:
            m = re.search(r'gen\.?\s*(\d)|g(\d)\b|(\d)\s*gen', xl)
            if m: gen = (m.group(1) or m.group(2) or m.group(3)) + '.0'
        lanes = None
        m = re.search(r'x\s*(16|8|4|2|1)\b', xl.replace('1x4', 'x4')) or re.search(r'\b(16|8|4|2|1)\s*x\b', xl) or re.search(r'(\d+)\s*lanes', xl)
        if m: lanes = m.group(1)
        out = 'PCIe' + (' ' + gen if gen else '') + (' x' + lanes if lanes else '')
        return out
    sas = 'sas' in xl or 'serial attached' in xl
    sata = 'sata' in xl or 'serial ata' in xl
    if not sas and not sata:
        if iface == 'SAS': sas = True
        elif iface == 'SATA': sata = True
    nx = xl.replace(' ', '')
    if sas:
        if re.search(r'12', nx) or 'sas-3' in xl or 'sas3' in nx: return 'SAS 12Gb/s'
        if re.search(r'6g|6\.0g|sas2|sas-2', nx): return 'SAS 6Gb/s'
        if re.search(r'3g|3\.0g', nx): return 'SAS 3Gb/s'
        return 'SAS'
    if sata:
        if re.search(r'1\.5g|150', nx): return 'SATA 1.5Gb/s'
        if re.search(r'sataii(?!i)|s-ataii(?!i)|3g|3\.0g|300\b|sata2\b', nx): return 'SATA 3Gb/s'
        if re.search(r'iii|6g|6\.0g|600|sata3|sata-3|sata\s*3|sata6', nx + ' ' + xl): return 'SATA 6Gb/s'
        return 'SATA'
    return x

def norm_iface(x):
    x = s(x)
    if not x: return None
    xl = x.lower()
    if 'nvme' in xl: return 'NVMe'
    if 'lightning' in xl: return 'Lightning'
    if 'sas' in xl or 'serial attached' in xl: return 'SAS'
    if 'msata' in xl: return 'mSATA'
    if 'sata' in xl or 'serial ata' in xl or 'série ata' in xl: return 'SATA'
    if 'micro' in xl and ('usb' in xl or 'b' in xl): return 'Micro USB'
    if re.search(r'type[\s-]?c|usb[\s-]?c\b|tip c', xl): return 'USB-C'
    if 'usb' in xl or 'type-a' in xl or 'otg' in xl: return 'USB'
    if 'pci' in xl: return 'PCIe'
    if 'm.2' in xl: return 'M.2'
    if 'u.2' in xl: return 'U.2'
    return x

MEM_RE = re.compile(r'(LPDDR\dX?|GDDR\dX?|HBM\d?E?|DDR\dL?)', re.I)

def norm_mem(x, ptype):
    x = s(x)
    if not x: return None
    xu = x.upper().replace(' ', '').replace('GDRR', 'GDDR')
    if 'HIGHBANDWIDTHMEMORY2' in xu: return 'HBM2'
    m = MEM_RE.search(xu)
    if m:
        v = m.group(1).upper()
        if v.endswith('E') and v.startswith('HBM'): v = v[:-1] + 'e'
        if v.endswith('L') and v.startswith('DDR'): v = v[:-1] + 'L'
        if ptype == 'GPU' and v in ('DDR6', 'DDR5X', 'DDR6X'): v = 'G' + v
        return v
    for k in ('TLC', 'MLC', 'QLC', 'SLC'):
        if k in xu: return k
    if 'NAND' in xu: return 'NAND'
    return x

def norm_chipset(x):
    x = s(x)
    if not x: return None
    x = re.sub(r'^(nvidia|amd|ati)\s+', '', x, flags=re.I)
    x = re.sub(r'^GF\s+', 'GeForce ', x)
    x = re.sub(r'(\d)S\b', r'\1 SUPER', x)
    x = re.sub(r'\bWX\s*(\d)', r'WX \1', x, flags=re.I)
    x = re.sub(r'\bvega\b', 'Vega', x, flags=re.I)
    x = re.sub(r'\b(geforce|radeon|quadro)\b', lambda m: {'geforce': 'GeForce', 'radeon': 'Radeon', 'quadro': 'Quadro'}[m.group(1).lower()], x, flags=re.I)
    x = re.sub(r'\b(RTX|GTX|GT|RX)\s*(\d)', lambda m: m.group(1).upper() + ' ' + m.group(2), x, flags=re.I)
    x = re.sub(r'(\d)\s*(ti|super|xt)\b', r'\1 \2', x, flags=re.I)
    x = re.sub(r'\bsuper\b', 'SUPER', x, flags=re.I)
    x = re.sub(r'\bti\b', 'Ti', x, flags=re.I)
    x = re.sub(r'\bxt\b', 'XT', x, flags=re.I)
    if re.match(r'(RTX|GTX|GT) ', x): x = 'GeForce ' + x
    if re.match(r'RX ', x): x = 'Radeon ' + x
    return re.sub(r'\s+', ' ', x).strip()

COLOR = {'zwart': 'Black', 'negru': 'Black', 'sort': 'Black', 'noir': 'Black', 'svart': 'Black', 'nero': 'Black',
         'schwarz': 'Black', 'siyah': 'Black', 'si̇yah': 'Black', 'blk': 'Black', 'dyb sort': 'Black',
         'zilver': 'Silver', 'argento': 'Silver', 'silber': 'Silver', 'silver colour': 'Silver', 'rood': 'Red',
         'rouge': 'Red', 'blanc': 'White', 'wit': 'White', 'grijs': 'Grey', 'gray': 'Grey', 'albastru': 'Blue', 'blauw': 'Blue',
         'black-on-black': 'Black'}

def norm_color(x):
    x = s(x)
    if not x: return None
    k = x.lower()
    if k in COLOR: return COLOR[k]
    return ' '.join(w[:1].upper() + w[1:].lower() if w.isupper() or w.islower() else w for w in x.split())

CUR = {'лв.': 'BGN', 'LEI': 'RON', '€': 'EUR', '$': 'USD', '£': 'GBP'}

MN_OK = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._\-/()]*$')

def norm_mn(x):
    x = s(x)
    if not x: return None
    x = re.sub(r'[^A-Za-z0-9 ._\-/()]', '', x).strip()
    x = re.sub(r'^[^A-Za-z0-9]+', '', x)
    return x if x and MN_OK.match(x) else None

def normalize(df):
    out = []
    for r in df.to_dict('records'):
        title = s(r['title']) or ''
        desc = s(r['description']) or ''
        text = title + ' ' + desc
        pt = s(r['product_type'])
        pt = pt.upper() if pt and pt.upper() in ('GPU', 'SSD', 'HDD', 'USB_STICK') else None
        iface = norm_iface(r['interface_type'])
        o = {
            'id': r['id'],
            'brand': norm_brand(r['brand'], title),
            'title': title or None,
            'description': desc[:10000] or None,
            'price': fnum(r['price']),
            'priceCurrency': (lambda c: CUR.get(c, c.upper()) if c else None)(s(r['priceCurrency'])),
            'url': s(r['url']),
            'model': s(r['model']),
            'model_number': norm_mn(r['model_number']),
            'product_type': pt,
            'chipset_name': norm_chipset(r['chipset_name']) if pt in ('GPU', None) else None,
            'vram_gb': norm_vram(r['vram_gb'], title, pt) if pt in ('GPU', None) else None,
            'storage_gb': norm_storage(r['storage_gb'], title, desc, pt),
            'read_speed_mb_s': norm_speed(r['read_speed_mb_s'], text) if pt != 'GPU' else None,
            'write_speed_mb_s': norm_speed(r['write_speed_mb_s'], text) if pt != 'GPU' else None,
            'bus_type': norm_bus(r['bus_type'], iface),
            'interface_type': iface,
            'width_mm': norm_dim(r['width_mm'], text),
            'length_mm': norm_dim(r['length_mm'], text),
            'height_mm': norm_dim(r['height_mm'], text),
            'weight_g': norm_weight(r['weight_g'], text),
            'storage_connection_type': norm_conn(r['storage_connection_type']) if pt != 'GPU' else None,
            'memory_type': norm_mem(r['memory_type'], pt) if pt in ('GPU', 'SSD', None) else None,
            'color': norm_color(r['color']),
            'form_factor': norm_form_factor(r['form_factor']),
        }
        sc = o['storage_connection_type']
        if sc in ('2.5-inch', '3.5-inch'):
            fam = iface if iface in ('SATA', 'SAS') else (o['bus_type'].split()[0] if o['bus_type'] and o['bus_type'].split()[0] in ('SATA', 'SAS') else None)
            if fam: o['storage_connection_type'] = sc + ' ' + fam
        if o['priceCurrency'] and not re.match(r'^[A-Z]{3}$', o['priceCurrency']): o['priceCurrency'] = None
        if o['url'] and not re.match(r'^(https?://)?[A-Za-z0-9.-]+\.[A-Za-z]{2,}(:[0-9]+)?([/?#].*)?$', o['url']): o['url'] = None
        # schema ranges
        for c, lo, hi in [('vram_gb', 1, 128), ('storage_gb', 1, 100000), ('read_speed_mb_s', 1, 20000), ('write_speed_mb_s', 1, 20000),
                          ('width_mm', .1, 1000), ('length_mm', .1, 1000), ('height_mm', .1, 300), ('weight_g', .5, 10000), ('price', 0, 1e12)]:
            if o[c] is not None and not (lo <= o[c] <= hi): o[c] = None
        out.append(o)
    return pd.DataFrame(out, columns=T)

def to_str(df):
    d = df.copy()
    for c in NUM: d[c] = d[c].map(lambda v: fmt(v) if v is not None and not (isinstance(v, float) and math.isnan(v)) else '')
    d = d.rename(columns={'id': 'record_id'})
    return d.fillna('')

if __name__ == '__main__':
    os.makedirs(f'{B}/work/norm', exist_ok=True)
    os.makedirs(f'{B}/submission/normalization', exist_ok=True)
    cov = []
    for i in range(1, 5):
        sname = f'dataset_{i}'
        raw = pd.read_pickle(f'{B}/work/src/{sname}.pkl')
        n = normalize(raw)
        n.to_pickle(f'{B}/work/norm/{sname}.pkl')
        p = f'{B}/submission/normalization/{sname}.csv'
        to_str(n).to_csv(p + '.tmp', index=False)
        os.replace(p + '.tmp', p)
        for c in T[1:]:
            cov.append((sname, c, int(raw[c].notna().sum()), int(n[c].notna().sum())))
    pd.DataFrame(cov, columns=['source', 'attribute', 'raw_non_null', 'norm_non_null']).to_csv(f'{B}/work/taxonomy_coverage.csv', index=False)
