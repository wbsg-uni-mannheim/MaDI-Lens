"""Record preparation shared by blocking / matching: normalized values, codes, tokens, embeddings."""
import json, os, re, math, collections
import numpy as np
from load import SOURCES, load
from normalize import normalize, text_caps
from codes import record_codes, strip_codes
from modeltok import model_tokens

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, '..', 'cache')

STOP = set('''graphics graphic card video gpu vga placa scheda tarjeta grafikkort de di la le el para for with and the a
 hard drive disk disco dysk duro hdd ssd solid state internal interno interne external extern externe portable
 gb tb mb g t go to new retail oem bulk box pack buy price best deal review free shipping fast nvidia amd geforce radeon
 sata pcie pci express pci-e nvme m.2 usb flash pen stick memory memoria pendrive drive drives in inch
 up rpm cache mb/s gb/s gddr6 gddr5 gddr6x bit ti super xt rtx gtx gt rx'''.split())

GPU_LINE = set('''dual strix rog tuf phoenix turbo ventus gaming trio armor mech windforce eagle aorus master xtreme vision
 amp twin mini ftw3 ftw xc sc ko ultra pulse nitro devil thicc stormx jetstream gamerock gamingpro waterforce extreme
 holo aero itx lp silent sl blower founders challenger fighter hof ichill x2 x3 plus core evo oc d6 d5 trinity
 apex black red dragon ex fe xlr8 epic hybrid kingpin gp xs v2 lp advanced gamingx'''.split())


def title_tokens(t):
    t = (t or '').lower()
    t = re.sub(r'[®™]', ' ', t)
    t = re.sub(r'\bg?ddr\s?\d\w*', ' ', t)
    t = re.sub(r'gaming\s?pro', 'gamingpro', t)
    t = re.sub(r'gaming\s?x\b', 'gamingx', t)
    t = re.sub(r'low[ -]?profile', 'lp', t)
    t = re.sub(r'overclock\w*|o\.c\.', 'oc', t)
    t = re.sub(r'([a-z])(\d)', r'\1 \2', t)
    t = re.sub(r'(\d)([a-z])', r'\1 \2', t)
    toks = re.findall(r'[a-z]+|\d+(?:\.\d+)?', t)
    return toks


def spec_flags(title, desc):
    """Discrete specification signals found in title text."""
    t = (title or '').lower()
    f = {}
    m = re.search(r'(?<![\w.])(5400|5900|7200|10000|15000|10\s?k|15\s?k|7\.2\s?k|5\.4\s?k)\s*(rpm|k\b|ot|u/min)?', t)
    if m and not (m.group(1).isdigit() and not m.group(2) and m.group(1) in ('10000', '15000')):
        v = m.group(1)
        v = v.replace(' ', '')
        f['rpm'] = {'10k': '10000', '15k': '15000', '7.2k': '7200', '5.4k': '5400'}.get(v, v)
    m = re.search(r'(?<![\d.])(8|16|32|64|128|256|512)\s?mb\b', t)
    if m and not re.search(r'mb/s|mbps', t[m.start():m.end() + 2]):
        f['cache'] = m.group(1)
    m = re.search(r'(?<![\d.])(12|6|3)\s?(g\b|gb/s|gbps|gbit|gb\b)', t)
    if m and ('sas' in t or 'sata' in t or re.search(r'\b(12|6|3)g\b', t)):
        f['link'] = m.group(1)
    if re.search(r'\bm\.?2\b|\bm\.2|2280|msata', t):
        f['ff'] = 'm2' if 'msata' not in t else 'msata'
    elif re.search(r'\b(lff|3[.,]5)', t):
        f['ff'] = '3.5'
    elif re.search(r'\b(sff|2[.,]5)', t):
        f['ff'] = '2.5'
    if re.search(r'usb|portable|external|extern|passport|thunderbolt|game drive|rugged', t):
        f['proto'] = 'usb'
    elif re.search(r'nvme|pcie|pci-e|pci express', t):
        f['proto'] = 'nvme'
    elif re.search(r'\bsas\b', t):
        f['proto'] = 'sas'
    elif re.search(r'sata|serial ata', t):
        f['proto'] = 'sata'
    mods = set()
    tt = re.sub(r'(evo|qvo)\s?\+', r'\1 plus', t)
    tt = re.sub(r'(\d)(pro|plus|evo|qvo)\b', r'\1 \2', tt)
    tt = re.sub(r'backup plus', 'backup', tt)
    tt = ' '.join(re.split(r'[\s,;|]+', tt)[:12])  # modifiers belong to the product name at the start
    tt = re.sub(r'passport go', 'passport gomod', tt)
    for w in ('plus', 'pro', 'max', 'ultra', 'se', 'lite', 'slim', 'touch', 'extreme', 'elite', 'mini', 'hub', 'fast',
              'qvo', 'evo', 'gomod', 'nano', 'turbo', 'gold', 'v2'):
        if re.search(r'\b' + w + r'\b', tt):
            mods.add(w)
    f['mods'] = mods
    f['oc'] = bool(re.search(r'\boc\b|\bo\d{1,2}g|overclock|-oc-|\boc\d', t))
    return f


BASE_COLORS = {'black': 'black', 'white': 'white', 'red': 'red', 'blue': 'blue', 'silver': 'silver', 'grey': 'grey',
               'gray': 'grey', 'orange': 'orange', 'gold': 'gold', 'purple': 'purple', 'green': 'green',
               'yellow': 'yellow', 'pink': 'pink', 'titan': 'grey', 'titanium': 'grey', 'cobalt': 'blue',
               'indigo': 'blue', 'zwart': 'black', 'zilver': 'silver', 'noir': 'black', 'negru': 'black',
               'sort': 'black', 'svart': 'black', 'rose': 'pink', 'blauw': 'blue', 'blau': 'blue', 'bleu': 'blue',
               'azul': 'blue', 'rouge': 'red', 'rojo': 'red', 'rot': 'red', 'rood': 'red', 'weiss': 'white',
               'blanc': 'white', 'wit': 'white', 'blanco': 'white', 'schwarz': 'black', 'negro': 'black',
               'nero': 'black', 'musta': 'black', 'grau': 'grey', 'gris': 'grey', 'grijs': 'grey', 'silber': 'silver',
               'zilver': 'silver', 'argento': 'silver', 'plata': 'silver', 'roz': 'pink', 'rosa': 'pink',
               'colbolt': 'blue', 'amber': 'orange', 'yellow': 'yellow', 'galben': 'yellow'}


def colors_of(n, toks):
    out = set()
    if n['color']:
        out |= {BASE_COLORS[w] for w in re.findall(r'[a-z]+', n['color'].lower()) if w in BASE_COLORS}
    t = (n['title'] or '').lower()
    external = n['product_type'] == 'USB_STICK' or re.search(r'portable|external|extern|passport|\bt[57]\b|usb|game drive|rugged', t)
    if external and n['product_type'] != 'GPU':
        out |= {BASE_COLORS[w] for w in toks if w in BASE_COLORS}
        if 'wd' in toks and 'black' in toks:
            out.discard('black')  # WD_BLACK product line
    return out


STORAGE_LINE = set('''red blue black purple green gold ironwolf barracuda skyhawk exos firecuda constellation cheetah
 nytro passport elements expansion backup basic rugged canvio gammix spectrix force viper burst savage cruzer glide blade
 flair dashdrive ixpand microduo fit voyager slider jumpdrive locker vault spectrix kc a2000 sx pm mx bx p1 p2 p5
 a400 uv uv500 sn optane'''.split())


GPU_SERIES = set('''dual strix tuf phoenix turbo ventus trio armor mech windforce eagle aorus amp twin mini ftw3 xc sc ko
 pulse nitro devil dragon thicc stormx gamingpro jetstream gamerock xlr8 waterforce xtreme master vision blower
 founders challenger fighter hof ichill kingpin hybrid epic aero itx sl lp silent evoke'''.split())


class Rec:
    __slots__ = ('key', 'src', 'id', 'n', 'codes', 'toks', 'flags', 'lines', 'idx', 'colors', 'tcap', 'mtoks', 'mv', 'mt')


def prepare():
    recs = []
    for s in SOURCES:
        for r in load(s):
            x = Rec()
            x.src = s
            x.id = str(r['id'])
            x.key = f'{s}|{x.id}'
            x.n = normalize(r)
            x.codes = record_codes(x.n)
            x.toks = title_tokens(x.n['title'])
            x.flags = spec_flags(x.n['title'], x.n['description'])
            if x.n['product_type'] == 'GPU':
                tl = (x.n['title'] or '').lower()
                ser = set(x.toks) & GPU_SERIES
                if re.search(r'gaming\s?pro', tl):
                    ser.add('gamingpro')
                if re.search(r'gaming\s?x\b', tl):
                    ser.add('gamingx')
                if re.search(r'low[ -]?profile|\blp\b', tl):
                    ser.add('lp')
                ser.discard('sl') if 'sl' in ser and 'lp' in ser else None
                x.flags['series'] = ser
            else:
                x.flags['series'] = set()
            x.lines = set(x.toks) & (GPU_LINE if x.n['product_type'] == 'GPU' else STORAGE_LINE)
            x.colors = colors_of(x.n, x.toks)
            tc = set(text_caps(x.n['title']))
            x.tcap = tc.pop() if len(tc) == 1 else None
            caps = set()
            for v in (x.n['storage_gb'], x.n['vram_gb'], x.tcap):
                if v:
                    caps.add(str(int(v)) if v == int(v) else str(v))
                    if v >= 1000 and v % 1000 == 0:
                        caps.add(str(int(v // 1000)))
            x.mt = model_tokens(x.n['title'], x.n['product_type'], caps)
            recs.append(x)
    keys = json.load(open(os.path.join(CACHE, 'emb_keys.json')))
    E = np.load(os.path.join(CACHE, 'emb_text-embedding-3-large.npy'))
    E = E / np.linalg.norm(E, axis=1, keepdims=True)
    pos = {k: i for i, k in enumerate(keys)}
    order = [pos[x.key] for x in recs]
    E = E[order]
    for i, x in enumerate(recs):
        x.idx = i
    # code statistics: a code shared by records of different capacities is a family/model name, not an MPN
    code_caps = collections.defaultdict(set)
    code_cnt = collections.Counter()
    for x in recs:
        cap = x.n['storage_gb'] or x.n['vram_gb']
        for c in x.codes:
            code_cnt[c] += 1
            if cap:
                code_caps[c].add(round(cap))
    strong = {c for c in code_cnt if len(code_caps[c]) <= 1 and len(c) >= 6 and code_cnt[c] <= 12}
    for x in recs:
        drop = {c for c in x.codes if c in strong or len(c) >= 8}
        x.mtoks = title_tokens(strip_codes(x.n['title'], drop))
    # brand-specific model vocabulary: tokens concentrated in one brand's titles
    fam = {'HPE': 'HP', 'XPG': 'ADATA', 'Micron': 'Crucial', 'HyperX': 'Kingston'}
    bc = collections.defaultdict(collections.Counter)
    tot = collections.Counter()
    for x in recs:
        b = fam.get(x.n['brand'], x.n['brand'])
        for t in set(x.mtoks) - STOP:
            tot[t] += 1
            if b:
                bc[t][b] += 1
    V = collections.defaultdict(set)
    for t, c in bc.items():
        b, k = c.most_common(1)[0]
        if k >= 2 and k / tot[t] >= 0.6 and len(t) > 1:
            V[b].add(t)
    # brand inference for brandless records from strongly brand-specific title tokens
    strong_tok = {}
    for t, c in bc.items():
        b, k = c.most_common(1)[0]
        if k >= 3 and k / tot[t] >= 0.9 and len(t) > 2 and not t.isdigit():
            strong_tok[t] = b
    canon = {}
    for x in recs:
        if x.n['brand']:
            canon.setdefault(fam.get(x.n['brand'], x.n['brand']), x.n['brand'])
    for x in recs:
        if not x.n['brand']:
            votes = collections.Counter(strong_tok[t] for t in set(x.mtoks) if t in strong_tok)
            if votes:
                b, k = votes.most_common(1)[0]
                if k >= 1 and (len(votes) == 1 or k > votes.most_common(2)[1][1]):
                    x.n['brand'] = canon.get(b, b)
    for x in recs:
        b = fam.get(x.n['brand'], x.n['brand'])
        x.mv = set(x.mtoks) & V[b] if b else set()
    df = collections.Counter()
    for x in recs:
        df.update(set(x.toks))
    N = len(recs)
    idf = {t: math.log(N / (1 + c)) for t, c in df.items()}
    return recs, E, strong, idf
