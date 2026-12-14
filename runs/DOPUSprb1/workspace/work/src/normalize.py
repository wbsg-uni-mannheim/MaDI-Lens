"""Stage 2: value normalization of every source record into the target schema format."""
import re, math
from load import TARGET

BRAND_ALIASES = [
    (r'^(wd|wd_black|western digital( corporation)?|wd western digital)$', 'Western Digital'),
    (r'^(kingston( technology| digital)?|hyperx)$', 'Kingston'),
    (r'^(a-?data|adata xpg|xpg)$', 'ADATA'),
    (r'^(hpe|hewlett packard enterprise|hp enterprise)$', 'HPE'),
    (r'^(hp|hewlett-packard|hewlett packard( hp)?)$', 'HP'),
    (r'^(seagate|seagate lacie|hikvision seagate|maxtor/seagate|barracuda|firecuda|ironwolf|exos|sg)$', 'Seagate'),
    (r'^(lacie|la cie)$', 'LaCie'),
    (r'^(samsung)$', 'Samsung'),
    (r'^(gigabyte|aorus)$', 'Gigabyte'),
    (r'^(asus|rog strix|华硕)$', 'ASUS'),
    (r'^(zotac( gaming)?)$', 'ZOTAC'),
    (r'^(sandisk)$', 'SanDisk'),
    (r'^(sapphire( technology)?)$', 'Sapphire'),
    (r'^(intel®?)$', 'Intel'),
    (r'^(patriot( memory)?)$', 'Patriot'),
    (r'^(team( ?group)?|teamgroup)$', 'Team Group'),
    (r'^(nvidia)$', 'NVIDIA'),
    (r'^(powercolor)$', 'PowerColor'),
    (r'^(corsair)$', 'Corsair'),
    (r'^(crucial)$', 'Crucial'),
    (r'^(palit)$', 'Palit'),
    (r'^(msi)$', 'MSI'),
    (r'^(pny)$', 'PNY'),
    (r'^(toshiba)$', 'Toshiba'),
    (r'^(fujitsu)$', 'Fujitsu'),
    (r'^(asrock)$', 'ASRock'),
    (r'^(dell( equallogic)?)$', 'Dell'),
    (r'^(radeon|amd)$', 'AMD'),
    (r'^(midline|memoria|cle|m&m|naruto)$', None),
]
# brands detectable in titles (lowercase pattern -> canonical)
TITLE_BRANDS = [
    ('western digital', 'Western Digital'), ('wd', 'Western Digital'), ('seagate', 'Seagate'), ('samsung', 'Samsung'),
    ('gigabyte', 'Gigabyte'), ('aorus', 'Gigabyte'), ('asus', 'ASUS'), ('kingston', 'Kingston'), ('hpe', 'HPE'),
    ('hp', 'HP'), ('msi', 'MSI'), ('toshiba', 'Toshiba'), ('intel', 'Intel'), ('sandisk', 'SanDisk'),
    ('zotac', 'ZOTAC'), ('crucial', 'Crucial'), ('adata', 'ADATA'), ('xpg', 'ADATA'), ('sapphire', 'Sapphire'),
    ('corsair', 'Corsair'), ('evga', 'EVGA'), ('pny', 'PNY'), ('palit', 'Palit'), ('patriot', 'Patriot'),
    ('lacie', 'LaCie'), ('silicon power', 'Silicon Power'), ('xfx', 'XFX'), ('micron', 'Micron'),
    ('transcend', 'Transcend'), ('powercolor', 'PowerColor'), ('dell', 'Dell'), ('intenso', 'Intenso'),
    ('lenovo', 'Lenovo'), ('sabrent', 'Sabrent'), ('inno3d', 'Inno3D'), ('asrock', 'ASRock'), ('lexar', 'Lexar'),
    ('barracuda', 'Seagate'), ('ironwolf', 'Seagate'), ('skyhawk', 'Seagate'), ('exos', 'Seagate'),
    ('my passport', 'Western Digital'), ('geforce', None), ('radeon', None),
]


def clean(v):
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    s = str(v).replace('\\"', '"').replace('\\', '').strip()
    s = re.sub(r'\s+', ' ', s)
    return s or None


def fmt_num(x):
    if x is None:
        return ''
    x = round(float(x), 3)
    if abs(x - round(x)) < 1e-9:
        return str(int(round(x)))
    return ('%.3f' % x).rstrip('0').rstrip('.')


def norm_brand(b, title):
    b = clean(b)
    if b:
        low = b.lower().strip()
        for pat, canon in BRAND_ALIASES:
            if re.match(pat, low):
                if canon is None:
                    b = None
                else:
                    return canon
                break
        if b:
            return b
    t = ' ' + re.sub(r'[^a-z0-9 ]', ' ', (title or '').lower()) + ' '
    for pat, canon in TITLE_BRANDS:
        if ' ' + pat + ' ' in t:
            return canon
    return None


def parse_float(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else float(v)
    s = str(v).strip().replace(',', '')
    try:
        return float(s)
    except ValueError:
        m = re.search(r'\d+(\.\d+)?', s)
        return float(m.group()) if m else None


CAP_RE = re.compile(r'(?<![\w.,])(\d+(?:[.,]\d{1,2})?)\s*-?\s*(TB|GB|To|Go|T|G)(?![a-z/])', re.I)


def text_caps(text):
    out = []
    for x, u in CAP_RE.findall(text or ''):
        x = float(x.replace(',', '.'))
        u = u.upper()
        if u == 'G' and x < 16:
            continue
        out.append(x * 1000 if u.startswith('T') else x)
    return out


def norm_storage(v, title, desc, ptype):
    v = parse_float(v)
    if ptype == 'GPU':
        return None
    tcaps = text_caps(title)
    dcaps = text_caps(desc)
    caps = tcaps + dcaps
    if v is None:
        if ptype in ('SSD', 'HDD') and tcaps:
            return tcaps[0]
        return None
    if v < 30:  # a TB figure stored as GB
        big_t = [c for c in tcaps if c >= 30]
        if v * 1000 in caps:
            v = v * 1000
        elif v not in tcaps and big_t and ptype in ('SSD', 'HDD'):
            v = big_t[0]
        elif ptype == 'HDD' or (ptype == 'SSD' and v <= 8):
            v = v * 1000
    # binary-TB conversions (2048 for "2TB")
    if v >= 1000 and abs(v / 1024 - round(v / 1024)) < 1e-6:
        k = round(v / 1024)
        if k * 1000 in caps or v not in caps:
            v = k * 1000.0
    # a single unambiguous capacity in the title overrides a conflicting extracted value
    ut = set(c for c in tcaps if c >= 1)
    if len(ut) == 1:
        c = ut.pop()
        if abs(c - v) > 0.03 * max(c, v) and abs(c * 1.024 - v) > 0.01 * v and abs(c / 1.024 - v) > 0.01 * v:
            v = c
    return v


def norm_vram(v, title, desc):
    v = parse_float(v)
    if v is None:
        m = re.search(r'(?<![\d.])(\d{1,2})\s*GB?(?![a-z])', title or '', re.I)
        return float(m.group(1)) if m and 1 <= int(m.group(1)) <= 48 else None
    if v >= 256:
        v = v / 1024
    if 0.9 < v < 1.1:
        v = 1.0
    return round(v, 2)


def norm_speed(v, text):
    v = parse_float(v)
    if v is None:
        return None
    if v < 15 and re.search(r'\d\s*GB/s', text or '', re.I) and not re.search(r'\d\s*MB/s', text or '', re.I):
        v = v * 1000
    return v


def norm_chipset(c, title, ptype, _inner=False):
    c = clean(c)
    if ptype != 'GPU':
        return c if c else None
    if not _inner:
        a = norm_chipset(c, title, ptype, True)
        tc = extract_chipset(title or '')
        b = norm_chipset(tc, '', ptype, True) if tc else None
        # the title is the primary evidence; the extracted field is kept only when it is a more specific
        # form of the title's chipset (e.g. title 'RTX 2070', field 'RTX 2070 SUPER')
        if b:
            if a and a.lower().startswith(b.lower() + ' '):
                return a
            return b
        return a
    src = c
    if not src or src.lower() in ('radeon', 'radeon rx', 'geforce gt', 'geforce gtx'):
        src = extract_chipset(title or '') or src
    if not src:
        return None
    s = re.sub(r'[®™]', '', src)
    s = re.sub(r'^(nvidia|amd)\s+', '', s, flags=re.I)
    s = re.sub(r'^gf\s+', 'GeForce ', s, flags=re.I)
    s = re.sub(r'(?i)\b(gtx|rtx|gt|rx|wx)(\d)', r'\1 \2', s)
    s = re.sub(r'(?i)(\d)(ti|xt|super|s)\b', r'\1 \2', s)
    toks = []
    for t in s.split():
        tl = t.lower()
        mp = {'geforce': 'GeForce', 'gtx': 'GTX', 'rtx': 'RTX', 'gt': 'GT', 'rx': 'RX', 'ti': 'Ti', 'super': 'SUPER',
              's': 'SUPER', 'xt': 'XT', 'radeon': 'Radeon', 'quadro': 'Quadro', 'pro': 'Pro', 'wx': 'WX',
              'vega': 'Vega'}
        toks.append(mp.get(tl, t.upper() if re.match(r'^[a-z]+\d+$', tl) else t))
    s = ' '.join(toks)
    if re.match(r'^(GTX|RTX|GT) ', s) or re.match(r'^\d{3}$', s):
        s = 'GeForce ' + s
    if re.match(r'^(RX|Pro WX) ', s):
        s = 'Radeon ' + s
    return s


def extract_chipset(title):
    t = title
    m = re.search(r'(?i)\b(RTX|GTX|GT)\s?-?(\d{3,4})\s?(Ti|SUPER|S)?\b', t)
    if m:
        return ' '.join(x for x in m.groups() if x)
    m = re.search(r'(?i)\bRX\s?-?(\d{3,4})\s?(XT)?\b', t)
    if m:
        return 'RX ' + ' '.join(x for x in m.groups() if x)
    m = re.search(r'(?i)\bQuadro\s+(RTX\s?\d{4}|[A-Z]{1,2}\d{3,4})\b', t)
    if m:
        return 'Quadro ' + m.group(1)
    m = re.search(r'(?i)\bWX\s?(\d{4})\b', t)
    if m:
        return 'Radeon Pro WX ' + m.group(1)
    return None


def norm_bus(b):
    b = clean(b)
    if not b:
        return None
    s = b.replace('×', 'x')
    low = s.lower()
    if 'thunderbolt' in low:
        m = re.search(r'thunderbolt\s*(\d)', low)
        return 'Thunderbolt ' + m.group(1) if m else 'Thunderbolt'
    if re.search(r'gen\.?\s?1\)', low) and 'sata' not in low:
        return 'USB 3.0'
    if re.search(r'pci|pcie|pc ex', low) or re.match(r'^gen', low):
        gen = None
        m = re.search(r'([2-5])\s?\.\s?[0o13]', low) or re.search(r'gen\.?\s*([2-5])', low) or re.search(r'pci-?e?x?\s?([2-5])\b', low)
        if m:
            gen = m.group(1)
        lanes = re.search(r'(?<![a-z])x\s?(16|8|4|2|1)\b', low) or re.search(r'\b(16|8|4|2|1)\s?x\b', low) or re.search(r'1x4', low)
        lane = None
        if lanes:
            lane = lanes.group(1) if lanes.re.pattern != '1x4' else '4'
        if 'uses x8' in low:
            lane = '16'
        out = 'PCIe'
        if gen:
            out += ' %s.0' % gen
        if lane:
            out += ' x%s' % lane
        return out
    if 'sas' in low or 'serial attached' in low:
        m = re.search(r'(12|6|3)(\.0)?\s?g', low)
        return 'SAS %sGb/s' % m.group(1) if m else 'SAS'
    if 'sata' in low or 'serial ata' in low or re.match(r'^\d', low) or 's-ata' in low:
        if re.search(r'(^|\D)6(\.0)?\s?(g|$)|600|iii|sata\s?-?3(?!\s?g)|3\.0(?!\s?g)|rev 3|gen 3|3\.3', low):
            return 'SATA 6Gb/s'
        if re.search(r'3(\.0)?\s?g|ii\b|sata 2', low):
            return 'SATA 3Gb/s'
        if re.search(r'sata 1', low):
            return 'SATA 1.5Gb/s'
        if re.search(r'8 ?gb', low):
            return 'SATA'
        return 'SATA' if 'sata' in low or 'ata' in low else None
    if 'usb' in low or 'firewire' in low:
        if '2x2' in low:
            return 'USB 3.2 Gen 2x2'
        if re.search(r'gen\.?\s?2|g2|10\s?gbps', low):
            return 'USB 3.2 Gen 2'
        if re.search(r'3\.[0-2]|usb\s?3\b|gen\.?\s?1', low):
            if re.search(r'usb\s?3\.1\b', low) and 'gen' not in low and '3.0' not in low:
                return 'USB 3.1'
            if re.search(r'usb\s?3\.2\b', low) and 'gen' not in low:
                return 'USB 3.2'
            return 'USB 3.0'
        if '2.0' in low:
            return 'USB 2.0'
        if 'type c' in low or 'usb-c' in low:
            return 'USB-C'
        return 'USB'
    return s


def norm_interface(v):
    v = clean(v)
    if not v:
        return None
    low = v.lower()
    if 'nvme' in low:
        return 'NVMe'
    if low in ('m.2',):
        return 'M.2'
    if 'msata' in low:
        return 'mSATA'
    if 'sas' in low or 'serial attached' in low:
        return 'SAS'
    if 'sata' in low or 'serial ata' in low or 'série ata' in low:
        return 'SATA'
    if 'lightning' in low:
        return 'Lightning'
    if 'micro' in low and 'type c' not in low:
        return 'Micro USB'
    if re.search(r'type[ -]?c|usb-c|tip c', low):
        return 'USB-C'
    if re.search(r'type[ -]?a|usb-a|tipo a', low):
        return 'USB-A'
    if 'usb' in low or low in ('otg',):
        return 'USB'
    if 'pci' in low:
        return 'PCIe'
    if low == 'u.2':
        return 'U.2'
    return v


def inch_size(low):
    m = re.search(r'(2|3)\s?[.,]\s?5', low)
    if m:
        return m.group(1) + '.5-inch'
    if 'lff' in low:
        return '3.5-inch'
    if 'sff' in low:
        return '2.5-inch'
    return None


def norm_conn(v):
    v = clean(v)
    if not v:
        return None
    low = v.lower()
    if re.match(r'^m\.?2', low):
        return 'M.2'
    if low.startswith('u.2'):
        return 'U.2'
    if 'msata' in low:
        return 'mSATA'
    size = inch_size(low)
    if size:
        bus = 'SAS' if 'sas' in low else 'SATA' if 'sata' in low else None
        return size + (' ' + bus if bus else '')
    if re.search(r'type[ -]?c|usb-c', low):
        return 'USB-C'
    if re.search(r'type[ -]?a|usb-a|tipo a', low):
        return 'USB-A'
    if 'usb' in low:
        return 'USB'
    if 'aic' in low or 'hhhl' in low:
        return 'PCIe AIC'
    return v


def norm_ff(v):
    v = clean(v)
    if not v:
        return None
    low = v.lower()
    if 'msata' in low:
        return 'mSATA'
    if re.search(r'm\.?2|2280|22x80', low):
        return 'M.2 2280' if re.search(r'2280|22x80', low) else 'M.2'
    if 'x 5.70' in low:
        return v
    size = inch_size(low)
    if size and not low.startswith('2.5" - 3.5'):
        return size
    if 'low' in low and 'profile' in low:
        return 'Low Profile'
    if 'atx' in low:
        return 'ATX'
    if 'portable' in low or 'external' in low:
        return 'External'
    if 'single' in low and 'slot' in low:
        return 'Single Slot'
    if 'dual' in low and 'slot' in low:
        return 'Dual Slot'
    if 'aic' in low or 'add-in' in low or 'hhhl' in low:
        return 'HHHL'
    return v


def norm_mem(v, ptype):
    v = clean(v)
    if not v:
        return None
    s = re.sub(r'[™]', '', v)
    low = s.lower().replace(' ', '')
    m = re.search(r'(gddr|gdrr|hbm|lpddr|ddr)(\d)(x|e)?', low)
    if 'highbandwidthmemory2' in low:
        return 'HBM2'
    if m:
        fam = m.group(1).replace('gdrr', 'gddr').upper()
        if fam == 'DDR' and ptype == 'GPU' and m.group(2) in '56':
            fam = 'GDDR'
        suf = (m.group(3) or '').upper()
        if fam == 'HBM' and suf == 'E':
            suf = 'e'
        return fam + m.group(2) + suf
    if 'gdd' in low:
        return 'GDDR'
    if 'mlc' in low and 'nand' in low:
        return 'MLC NAND'
    if low == 'emlc':
        return 'MLC'
    if 'xpoint' in low:
        return '3D XPoint'
    if 'nand' in low:
        return 'NAND'
    return s


COLOR_MAP = {
    'zwart': 'Black', 'negru': 'Black', 'noir': 'Black', 'sort': 'Black', 'nero': 'Black', 'czarny': 'Black',
    'svart': 'Black', 'siyah': 'Black', 'musta': 'Black', 'blk': 'Black', 'dyb sort': 'Black', 'black-on-black': 'Black',
    'zilver': 'Silver', 'argento': 'Silver', 'argintiu': 'Silver', 'silver colour': 'Silver',
    'alb': 'White', 'blanco': 'White', 'blanc': 'White',
    'albastru': 'Blue', 'rood': 'Red', 'rosu': 'Red', 'rød': 'Red', 'galben': 'Yellow', 'portocaliu': 'Orange',
    'colbolt': 'Cobalt', 'gray': 'Grey', 'titan gray': 'Titan Grey', 'titanium gray': 'Titanium Grey',
    'chromium-gray': 'Chromium Grey',
}


def norm_color(v):
    v = clean(v)
    if not v:
        return None
    low = v.lower().replace('i̇', 'i').replace('İ'.lower(), 'i')
    low = low.replace('ı', 'i')
    if low in COLOR_MAP:
        return COLOR_MAP[low]
    if low.startswith('siyah') or low.startswith('si̇yah'):
        return 'Black'
    return ' '.join(w.capitalize() if not w.isupper() or len(w) > 3 else w.capitalize() for w in v.split())


def norm_dim(v):
    v = parse_float(v)
    return v if v and v > 0 else None


def norm_weight(v, text):
    v = parse_float(v)
    if not v:
        return None
    if v < 5 and re.search(r'\d\s*kg', text or '', re.I):
        v = v * 1000
    return v


def norm_ptype(v, title):
    v = clean(v)
    if v in ('GPU', 'SSD', 'HDD', 'USB_STICK'):
        return v
    t = (title or '').lower()
    if re.search(r'geforce|radeon|graphics|gtx|rtx|quadro', t):
        return 'GPU'
    if re.search(r'ssd|solid state|nvme', t):
        return 'SSD'
    if re.search(r'usb|flash|pen ?drive', t) and not re.search(r'hdd|hard', t):
        return 'USB_STICK'
    if re.search(r'hdd|hard', t):
        return 'HDD'
    return None


def norm_currency(v):
    v = clean(v)
    if not v:
        return None
    v = v.upper()
    return v if re.match(r'^[A-Z]{3}$', v) else None


def norm_model_number(v):
    v = clean(v)
    if not v:
        return None
    v = re.sub(r'[^A-Za-z0-9 ._\-/()]', '', v).strip()
    v = re.sub(r'^[^A-Za-z0-9]+', '', v)
    return v or None


def normalize(r):
    title = clean(r['title'])
    desc = clean(r['description'])
    text = (title or '') + ' ' + (desc or '')
    pt = norm_ptype(r['product_type'], title)
    out = {
        'record_id': str(r['id']),
        'brand': norm_brand(r['brand'], title),
        'title': title,
        'description': desc,
        'price': parse_float(r['price']),
        'priceCurrency': norm_currency(r['priceCurrency']),
        'url': clean(r['url']),
        'model': clean(r['model']),
        'model_number': norm_model_number(r['model_number']),
        'product_type': pt,
        'chipset_name': norm_chipset(r['chipset_name'], title, pt),
        'vram_gb': norm_vram(r['vram_gb'], title, desc) if pt == 'GPU' else None,
        'storage_gb': norm_storage(r['storage_gb'], title, desc, pt),
        'read_speed_mb_s': norm_speed(r['read_speed_mb_s'], text) if pt != 'GPU' else None,
        'write_speed_mb_s': norm_speed(r['write_speed_mb_s'], text) if pt != 'GPU' else None,
        'bus_type': norm_bus(r['bus_type']),
        'interface_type': norm_interface(r['interface_type']),
        'width_mm': norm_dim(r['width_mm']),
        'length_mm': norm_dim(r['length_mm']),
        'height_mm': norm_dim(r['height_mm']),
        'weight_g': norm_weight(r['weight_g'], text),
        'storage_connection_type': norm_conn(r['storage_connection_type']) if pt != 'GPU' else None,
        'memory_type': norm_mem(r['memory_type'], pt),
        'color': norm_color(r['color']),
        'form_factor': norm_ff(r['form_factor']),
    }
    return out


NUMERIC = ['price', 'vram_gb', 'storage_gb', 'read_speed_mb_s', 'write_speed_mb_s', 'width_mm', 'length_mm',
           'height_mm', 'weight_g']


def to_row(n):
    row = {}
    for k, v in n.items():
        if k in NUMERIC:
            row[k] = fmt_num(v)
        else:
            row[k] = '' if v is None else str(v)
    return row
