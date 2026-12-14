"""Shared helpers: name normalization, taxonomies, numeric parsing."""
import csv, json, math, re, unicodedata, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = os.path.join(ROOT, 'task', 'input')
SUB = os.path.join(ROOT, 'submission')

# ---------------- name normalization ----------------
LEGAL = re.compile(
    r'\b(inc|incorporated|corp|corporation|co|company|companies|ltd|limited|llc|llp|lp|plc|'
    r'ag|gmbh|se|sa|saa|sas|sarl|nv|bv|oyj|ab|asa|a\/s|kg|ug|pte|pty|kk|kabushiki|kaisha|'
    r'holdings?|group|international|s\.p\.a|spa|oy|abp|zrt|kft|d\.o\.o|jsc|oao|pjsc|'
    r'the|de|der|den|of|and|und|fuer|for)\b', re.I)

def strip_accents(s):
    return ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))

def norm_name(s):
    """Aggressive normalized key for matching (comparison copy only)."""
    if not s:
        return ''
    s = strip_accents(s).lower()
    s = re.sub(r'\([^)]*\)', ' ', s)          # drop parenthetical qualifiers
    s = re.sub(r'[^\w\s]', ' ', s)
    s = LEGAL.sub(' ', s)
    toks = [t for t in s.split() if t and not t.isdigit()]
    return ' '.join(toks)

def clean_name(s):
    """Light display-name cleanup: strip trailing legal-form suffix tokens only."""
    if not s:
        return ''
    s = s.strip()
    toks = s.split()
    while len(toks) > 1 and re.sub(r'[^\w]', '', toks[-1]).lower() in (
            'inc','incorporated','corp','corporation','co','company','companies','ltd',
            'limited','llc','llp','plc','ag','gmbh','se','sa','sas','sarl','nv','bv','oyj',
            'ab','asa','kg','pte','pty','kk','zrt','kft','jsc','oao','pjsc','spa','s.p.a','a/s'):
        toks = toks[:-1]
    return ' '.join(toks).strip(' ,.-')

def name_tokens(s):
    return set(norm_name(s).split())

# ---------------- country taxonomy ----------------
COUNTRY_ALIASES = {
    'united states of america': 'United States',
    'united states': 'United States',
    'usa': 'United States', 'us': 'United States', 'u.s.': 'United States',
    'russian federation': 'Russia',
    'korea (republic of)': 'South Korea', 'republic of korea': 'South Korea',
    'korea, republic of': 'South Korea', 'korea': 'South Korea',
    'democratic people\'s republic of korea': 'North Korea',
    'united kingdom of great britain and northern ireland': 'United Kingdom',
    'uk': 'United Kingdom', 'great britain': 'United Kingdom',
    'taiwan, province of china': 'Taiwan', 'taiwan, province of china[a]': 'Taiwan',
    'chinese taipei': 'Taiwan',
    'viet nam': 'Vietnam',
    'iran (islamic republic of)': 'Iran',
    'syrian arab republic': 'Syria',
    'bolivia (plurinational state of)': 'Bolivia',
    'venezuela (bolivarian republic of)': 'Venezuela',
    'moldova (the republic of)': 'Moldova', 'republic of moldova': 'Moldova',
    'tanzania, united republic of': 'Tanzania',
    'czech republic': 'Czechia',
    'hong kong sar': 'Hong Kong', 'hong kong, china': 'Hong Kong',
    'macao sar': 'Macau', 'macau': 'Macau',
    'republic of ireland': 'Ireland',
    'the netherlands': 'Netherlands',
    'saudi arabia': 'Saudi Arabia',
    'united arab emirates': 'United Arab Emirates',
    'palestine, state of': 'Palestine',
    "côte d'ivoire": 'Ivory Coast', 'ivory coast': 'Ivory Coast',
    'myanmar (burma)': 'Myanmar', 'burma': 'Myanmar',
    'lao people\'s democratic republic': 'Laos',
    'brunei darussalam': 'Brunei',
    'congo (kinshasa)': 'Congo - Kinshasa',
    'democratic republic of the congo': 'Congo - Kinshasa',
    'congo (brazzaville)': 'Congo - Brazzaville',
    'england': 'United Kingdom', 'scotland': 'United Kingdom',
    'wales': 'United Kingdom', 'northern ireland': 'United Kingdom',
    'kingdom of england': 'United Kingdom',
    'bosnia and herzegovina': 'Bosnia & Herzegovina',
    'republic of macedonia': 'North Macedonia', 'macedonia': 'North Macedonia',
    'korea, north': 'North Korea',
    'the bahamas': 'Bahamas',
    'hong kong sar china': 'Hong Kong SAR China',
    'china hong kong sar': 'Hong Kong SAR China',
    'republic of china': 'Taiwan',
    'korea, south': 'South Korea',
    'cape verde': 'Cape Verde',
    'east timor': 'Timor-Leste',
    'burma': 'Myanmar (Burma)', 'myanmar': 'Myanmar (Burma)',
    'swaziland': 'Eswatini',
    'macedonia (region)': 'North Macedonia',
}

def load_countries():
    path = os.path.join(TASK, 'schemamatching', 'CLDR_Country_Taxonomy.csv')
    out = {}
    with open(path, encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            canonical = r['Country Name'].strip()
            if canonical:
                out[canonical.lower()] = canonical
            for col in ('Country Short Name', 'Country Variant Name'):
                v = r[col].strip()
                if v:
                    out[v.lower()] = canonical
    return out

_CLDR = None
def canon_country(raw):
    global _CLDR
    if _CLDR is None:
        _CLDR = load_countries()
    if not raw:
        return ''
    v = strip_accents(raw).strip()
    for key in (v.lower(), re.sub(r'\[.*?\]', '', v).strip().lower(),
                re.sub(r'\s*\(.*?\)', '', v).strip().lower()):
        if key in _CLDR:
            return _CLDR[key]
        if key in COUNTRY_ALIASES:
            return COUNTRY_ALIASES[key]
    return COUNTRY_ALIASES.get(v.lower(), '')

# ---------------- industry taxonomy ----------------
GICS_INDUSTRIES = set()

def load_gics():
    path = os.path.join(TASK, 'schemamatching', 'GICS_Industry_Taxonomy.csv')
    inds, by_sub, by_group, by_sector = set(), {}, {}, {}
    with open(path, encoding='utf-8') as fh:
        for r in csv.DictReader(fh):
            ind = r['Industry Name'].strip()
            inds.add(ind)
            by_sub.setdefault(r['Sub-Industry Name'].strip().lower(), ind)
            by_group.setdefault(r['Industry Group Name'].strip().lower(), ind)
            by_sector.setdefault(r['Sector Name'].strip().lower(), ind)
    return inds, by_sub, by_group, by_sector

_G = None
def gics():
    global _G
    if _G is None:
        _G = load_gics()
    return _G

# Forbes segment -> GICS industry (curated; Forbes categories map cleanly)
FORBES_SEGMENT_MAP = {
    'Regional Banks': 'Banks', 'Major Banks': 'Banks',
    'Thrifts & Mortgage Finance': 'Banks',
    'Oil & Gas Operations': 'Oil Gas & Consumable Fuels',
    'Electric Utilities': 'Electric Utilities',
    'Diversified Utilities': 'Multi-Utilities',
    'Natural Gas Utilities': 'Gas Utilities',
    'Water Utilities': 'Water Utilities',
    'Investment Services': 'Capital Markets',
    'Insurance Brokers': 'Insurance',
    'Diversified Insurance': 'Insurance', 'Life & Health Insurance': 'Insurance',
    'Property & Casualty Insurance': 'Insurance',
    'Real Estate': 'Real Estate Management & Development',
    'Telecommunications services': 'Diversified Telecommunication Services',
    'Communications Equipment': 'Communications Equipment',
    'Construction Services': 'Construction & Engineering',
    'Construction Materials': 'Construction Materials',
    'Food Processing': 'Food Products',
    'Food Retail': 'Consumer Staples Distribution & Retail',
    'Drug Retail': 'Consumer Staples Distribution & Retail',
    'Diversified Metals & Mining': 'Metals & Mining', 'Iron & Steel': 'Metals & Mining',
    'Aluminum': 'Metals & Mining',
    'Pharmaceuticals': 'Pharmaceuticals', 'Biotechs': 'Biotechnology',
    'Managed Health Care': 'Health Care Providers & Services',
    'Healthcare Services': 'Health Care Providers & Services',
    'Medical Equipment & Supplies': 'Health Care Equipment & Supplies',
    'Precision Healthcare Equipment': 'Health Care Equipment & Supplies',
    'Conglomerates': 'Industrial Conglomerates',
    'Specialized Chemicals': 'Chemicals', 'Diversified Chemicals': 'Chemicals',
    'Semiconductors': 'Semiconductors & Semiconductor Equipment',
    'Computer Storage Devices': 'Technology Hardware Storage & Peripherals',
    'Computer Hardware': 'Technology Hardware Storage & Peripherals',
    'Consumer Electronics': 'Technology Hardware Storage & Peripherals',
    'Electronics': 'Electronic Equipment Instruments & Components',
    'Computer Services': 'IT Services',
    'Software & Programming': 'Software',
    'Specialty Stores': 'Specialty Retail',
    'Apparel/Footwear Retail': 'Specialty Retail',
    'Home Improvement Retail': 'Specialty Retail',
    'Computer & Electronics Retail': 'Specialty Retail',
    'Department Stores': 'Broadline Retail',
    'Discount Stores': 'Broadline Retail',
    'Internet & Catalog Retail': 'Broadline Retail',
    'Beverages': 'Beverages',
    'Auto & Truck Parts': 'Automobile Components',
    'Auto & Truck Manufacturers': 'Automobiles',
    'Oil Services & Equipment': 'Energy Equipment & Services',
    'Heavy Equipment': 'Machinery', 'Other Industrial Equipment': 'Machinery',
    'Business & Personal Services': 'Commercial Services & Supplies',
    'Business Products & Supplies': 'Commercial Services & Supplies',
    'Environmental & Waste': 'Commercial Services & Supplies',
    'Security Systems': 'Commercial Services & Supplies',
    'Rental & Leasing': 'Commercial Services & Supplies',
    'Advertising': 'Media', 'Broadcasting & Cable': 'Media',
    'Printing & Publishing': 'Media',
    'Household/Personal Care': 'Personal Care Products',
    'Household Appliances': 'Household Durables',
    'Homebuilding': 'Household Durables',
    'Furniture & Fixtures': 'Household Durables',
    'Recreational Products': 'Leisure Products',
    'Consumer Financial Services': 'Consumer Finance',
    'Other Transportation': 'Ground Transportation',
    'Trucking': 'Ground Transportation',
    'Railroads': 'Ground Transportation',
    'Air Courier': 'Air Freight & Logistics',
    'Airline': 'Passenger Airlines',
    'Aerospace & Defense': 'Aerospace & Defense',
    'Tobacco': 'Tobacco',
    'Apparel/Accessories': 'Textiles Apparel & Luxury Goods',
    'Trading Companies': 'Trading Companies & Distributors',
    'Electrical Equipment': 'Electrical Equipment',
    'Hotels & Motels': 'Hotels Restaurants & Leisure',
    'Restaurants': 'Hotels Restaurants & Leisure',
    'Casinos & Gaming': 'Hotels Restaurants & Leisure',
    'Paper & Paper Products': 'Paper & Forest Products',
    'Containers & Packaging': 'Containers & Packaging',
}

# dbpedia sector -> GICS industry (curated for the frequent head of the distribution)
DBPEDIA_SECTOR_MAP = {
    'automotive industry': 'Automobiles', 'automobile': 'Automobiles',
    'motor vehicle': 'Automobiles', 'motorcycle': 'Automobiles',
    'tire': 'Automobile Components', 'bicycle': 'Leisure Products',
    'retail': 'Broadline Retail', 'department store': 'Broadline Retail',
    'supermarket': 'Consumer Staples Distribution & Retail',
    'grocery store': 'Consumer Staples Distribution & Retail',
    'convenience store': 'Consumer Staples Distribution & Retail',
    'e-commerce': 'Broadline Retail', 'online shopping': 'Broadline Retail',
    'discount store': 'Broadline Retail', 'online auction': 'Broadline Retail',
    'bookselling': 'Broadline Retail', 'wholesale': 'Consumer Staples Distribution & Retail',
    'distribution (business)': 'Trading Companies & Distributors',
    'financial services': 'Financial Services', 'finance': 'Financial Services',
    'bank': 'Banks', 'banking': 'Banks', 'investment banking': 'Banks',
    'investment': 'Capital Markets', 'investment management': 'Capital Markets',
    'asset management': 'Capital Markets', 'private equity': 'Capital Markets',
    'venture capital': 'Capital Markets', 'institutional investor': 'Capital Markets',
    'brokerage firm': 'Capital Markets', 'wealth management': 'Capital Markets',
    'stock exchange': 'Capital Markets',
    'insurance': 'Insurance', 'life insurance': 'Insurance',
    'personal finance': 'Consumer Finance', 'credit card': 'Consumer Finance',
    'security (finance)': 'Financial Services',
    'video game industry': 'Entertainment', 'video game': 'Entertainment',
    'pc game': 'Entertainment', 'mobile game': 'Entertainment',
    'interactive entertainment': 'Entertainment',
    'massively multiplayer online role-playing game': 'Entertainment',
    'game': 'Entertainment', 'toy': 'Leisure Products',
    'telecommunication': 'Diversified Telecommunication Services',
    'telecommunications equipment': 'Communications Equipment',
    'wireless': 'Wireless Telecommunication Services',
    'internet service provider': 'Diversified Telecommunication Services',
    'software': 'Software', 'software industry': 'Software',
    'software development': 'Software', 'software as a service': 'Software',
    'enterprise software': 'Software', 'computer software': 'Software',
    'information technology': 'IT Services', 'it service management': 'IT Services',
    'information technology consulting': 'IT Services',
    'information technology services': 'IT Services',
    'cloud computing': 'IT Services', 'computer security': 'IT Services',
    'internet security': 'IT Services', 'information security': 'IT Services',
    'network management': 'IT Services', 'customer relationship management': 'Software',
    'business intelligence': 'IT Services', 'web hosting service': 'IT Services',
    'computer network': 'IT Services', 'data center': 'IT Services',
    'health informatics': 'Health Care Technology',
    'business process outsourcing': 'Commercial Services & Supplies',
    'outsourcing': 'Commercial Services & Supplies',
    'internet': 'Interactive Media & Services', 'social media': 'Interactive Media & Services',
    'online advertising': 'Media', 'advertising': 'Media',
    'advertising agency': 'Media', 'marketing': 'Media', 'digital marketing': 'Media',
    'mass media': 'Media', 'mass media inc.': 'Media', 'broadcasting': 'Media',
    'cable television': 'Media', 'television': 'Media', 'radio broadcasting': 'Media',
    'terrestrial television': 'Media', 'broadcast syndication': 'Media',
    'news media': 'Media', 'digital media': 'Media', 'publishing': 'Media',
    'newspaper': 'Media', 'production company': 'Entertainment',
    'multimedia': 'Media', 'music industry': 'Entertainment', 'music': 'Entertainment',
    'popular music': 'Entertainment', 'sound recording and reproduction': 'Entertainment',
    'petroleum industry': 'Oil Gas & Consumable Fuels', 'petroleum': 'Oil Gas & Consumable Fuels',
    'oil': 'Oil Gas & Consumable Fuels', 'oil and gas': 'Oil Gas & Consumable Fuels',
    'natural gas': 'Gas Utilities', 'hydrocarbon': 'Oil Gas & Consumable Fuels',
    'petrochemical': 'Chemicals', 'coal': 'Oil Gas & Consumable Fuels',
    'coal mining': 'Oil Gas & Consumable Fuels',
    'aerospace': 'Aerospace & Defense', 'aerospace manufacturer': 'Aerospace & Defense',
    'arms industry': 'Aerospace & Defense', 'weapon': 'Aerospace & Defense',
    'firearm': 'Aerospace & Defense', 'ammunition': 'Aerospace & Defense',
    'military': 'Aerospace & Defense', 'aviation': 'Passenger Airlines',
    'general aviation': 'Passenger Airlines', 'airline': 'Passenger Airlines',
    'rail transport': 'Ground Transportation', 'rail transport in new zealand': 'Ground Transportation',
    'railroad': 'Ground Transportation', 'locomotive': 'Ground Transportation',
    'transport': 'Ground Transportation', 'freight transport': 'Air Freight & Logistics',
    'logistics': 'Air Freight & Logistics', 'shipping': 'Marine Transportation',
    'ship transport': 'Marine Transportation', 'port': 'Marine Transportation',
    'public transport': 'Ground Transportation',
    'public transport bus service': 'Ground Transportation', 'bus': 'Ground Transportation',
    'car rental': 'Ground Transportation', 'transportation': 'Ground Transportation',
    'manufacturing': 'Machinery', 'engineering': 'Construction & Engineering',
    'mechanical engineering': 'Machinery', 'electrical engineering': 'Electrical Equipment',
    'electrical equipment': 'Electrical Equipment', 'electronics': 'Electronic Equipment Instruments & Components',
    'consumer electronics': 'Technology Hardware Storage & Peripherals',
    'audio electronics': 'Electronic Equipment Instruments & Components',
    'computer hardware': 'Technology Hardware Storage & Peripherals',
    'computer': 'Technology Hardware Storage & Peripherals',
    'computer industry': 'Technology Hardware Storage & Peripherals',
    'computer data storage': 'Technology Hardware Storage & Peripherals',
    'solid-state drive': 'Technology Hardware Storage & Peripherals',
    'mobile phone': 'Technology Hardware Storage & Peripherals',
    'home appliance': 'Household Durables', 'major appliance': 'Household Durables',
    'semiconductor': 'Semiconductors & Semiconductor Equipment',
    'semiconductor industry': 'Semiconductors & Semiconductor Equipment',
    'networking hardware': 'Communications Equipment',
    'technology': 'IT Services', 'electronics manufacturing services': 'Electronic Equipment Instruments & Components',
    'restaurant': 'Hotels Restaurants & Leisure', 'fast food': 'Hotels Restaurants & Leisure',
    'fast food restaurant': 'Hotels Restaurants & Leisure',
    'fast casual restaurant': 'Hotels Restaurants & Leisure',
    'foodservice': 'Hotels Restaurants & Leisure', 'catering': 'Hotels Restaurants & Leisure',
    'hotel': 'Hotels Restaurants & Leisure', 'hospitality': 'Hotels Restaurants & Leisure',
    'hospitality industry': 'Hotels Restaurants & Leisure', 'tourism': 'Hotels Restaurants & Leisure',
    'travel': 'Hotels Restaurants & Leisure', 'travel agency': 'Hotels Restaurants & Leisure',
    'gambling': 'Hotels Restaurants & Leisure', 'casino': 'Hotels Restaurants & Leisure',
    'alcoholic beverage': 'Beverages', 'brewing': 'Beverages', 'brewery': 'Beverages',
    'wine': 'Beverages', 'beer': 'Beverages', 'trappist beer': 'Beverages',
    'drink': 'Beverages', 'beverage': 'Beverages',
    'food': 'Food Products', 'food industry': 'Food Products',
    'food processing': 'Food Products', 'dairy': 'Food Products',
    'dairy product': 'Food Products', 'meat': 'Food Products',
    'meat packing industry': 'Food Products', 'confectionery': 'Food Products',
    'chocolate': 'Food Products', 'snack food': 'Food Products',
    'ice cream': 'Food Products', 'coffee': 'Food Products',
    'agriculture': 'Food Products', 'agribusiness': 'Food Products',
    'fertilizer': 'Chemicals', 'food and beverage': 'Beverages',
    'health care': 'Health Care Providers & Services', 'hospital': 'Health Care Providers & Services',
    'pharmaceutical drug': 'Pharmaceuticals', 'pharmaceutical industry': 'Pharmaceuticals',
    'pharmacy': 'Health Care Providers & Services', 'biotechnology': 'Biotechnology',
    'medical device': 'Health Care Equipment & Supplies', 'medical research': 'Biotechnology',
    'life sciences': 'Biotechnology', 'bioinformatics': 'Biotechnology',
    'conglomerate (company)': 'Industrial Conglomerates', 'holding company': 'Industrial Conglomerates',
    'real estate': 'Real Estate Management & Development',
    'real estate development': 'Real Estate Management & Development',
    'property': 'Real Estate Management & Development',
    'property management': 'Real Estate Management & Development',
    'real estate broker': 'Real Estate Management & Development',
    'real estate investment trust': 'Office REITs',
    'fashion': 'Textiles Apparel & Luxury Goods', 'clothing': 'Textiles Apparel & Luxury Goods',
    'apparel': 'Textiles Apparel & Luxury Goods', 'footwear': 'Textiles Apparel & Luxury Goods',
    'sportswear (activewear)': 'Textiles Apparel & Luxury Goods',
    'textile': 'Textiles Apparel & Luxury Goods', 'textile industry': 'Textiles Apparel & Luxury Goods',
    'fashion design': 'Textiles Apparel & Luxury Goods',
    'fashion accessory': 'Textiles Apparel & Luxury Goods',
    'jewellery': 'Textiles Apparel & Luxury Goods', 'luxury goods': 'Textiles Apparel & Luxury Goods',
    'watch': 'Textiles Apparel & Luxury Goods', 'watchmaker': 'Textiles Apparel & Luxury Goods',
    'cosmetics': 'Personal Care Products', 'tailor': 'Textiles Apparel & Luxury Goods',
    'shipbuilding': 'Machinery', 'heavy equipment': 'Machinery',
    'agricultural machinery': 'Machinery', 'industrial equipment': 'Machinery',
    'entertainment': 'Entertainment', 'film': 'Entertainment', 'film industry': 'Entertainment',
    'filmmaking': 'Entertainment', 'film distributor': 'Entertainment',
    'film distribution': 'Entertainment', 'cinema of china': 'Entertainment',
    'cinema of hong kong': 'Entertainment', 'animation': 'Entertainment',
    'computer animation': 'Entertainment', 'computer-generated imagery': 'Entertainment',
    'show business': 'Entertainment', 'sports entertainment': 'Entertainment',
    'photography': 'Commercial Services & Supplies', 'stock photography': 'Commercial Services & Supplies',
    'comics': 'Entertainment', 'home video': 'Entertainment',
    'pornography': 'Entertainment', 'pornographic film': 'Entertainment',
    'mixed martial arts': 'Entertainment', 'sport': 'Entertainment',
    'skiing': 'Entertainment', 'physical fitness': 'Hotels Restaurants & Leisure',
    'broadcasting company': 'Media',
    'mining': 'Metals & Mining', 'metal': 'Metals & Mining', 'steel': 'Metals & Mining',
    'metallurgy': 'Metals & Mining', 'metalworking': 'Metals & Mining', 'copper': 'Metals & Mining',
    'aluminium': 'Metals & Mining', 'natural rubber': 'Metals & Mining',
    'energy': 'Oil Gas & Consumable Fuels', 'energy industry': 'Oil Gas & Consumable Fuels',
    'electricity': 'Electric Utilities', 'electric utility': 'Electric Utilities',
    'electric power industry': 'Electric Utilities', 'electric power': 'Electric Utilities',
    'electricity generation': 'Independent Power and Renewable Electricity Producers',
    'electric power distribution': 'Electric Utilities',
    'electric power transmission': 'Electric Utilities',
    'solar energy': 'Independent Power and Renewable Electricity Producers',
    'photovoltaics': 'Independent Power and Renewable Electricity Producers',
    'renewable energy': 'Independent Power and Renewable Electricity Producers',
    'wind power industry': 'Independent Power and Renewable Electricity Producers',
    'nuclear power': 'Electric Utilities', 'biofuel': 'Oil Gas & Consumable Fuels',
    'clean technology': 'Independent Power and Renewable Electricity Producers',
    'public utility': 'Multi-Utilities', 'water supply': 'Water Utilities',
    'construction': 'Construction & Engineering', 'general contractor': 'Construction & Engineering',
    'building material': 'Construction Materials', 'cement': 'Construction Materials',
    'glass': 'Construction Materials', 'architecture': 'Construction & Engineering',
    'architectural firm': 'Construction & Engineering', 'infrastructure': 'Construction & Engineering',
    'chemical industry': 'Chemicals', 'chemical substance': 'Chemicals',
    'chemistry': 'Chemicals', 'plastics': 'Chemicals', 'ink': 'Chemicals',
    'paper': 'Paper & Forest Products', 'papermaking': 'Paper & Forest Products',
    'forestry': 'Paper & Forest Products', 'packaging and labeling': 'Containers & Packaging',
    'pottery': 'Building Products', 'stationery': 'Commercial Services & Supplies',
    'biotech': 'Biotechnology',
    'aircraft': 'Aerospace & Defense', 'it': 'IT Services',
    'information and communications technology': 'IT Services',
    'electronics company': 'Electronic Equipment Instruments & Components',
    'investment company': 'Capital Markets', 'mail': 'Air Freight & Logistics',
    'computer-aided design': 'IT Services',
    'interactive media': 'Interactive Media & Services',
    'waste management': 'Commercial Services & Supplies', 'recycling': 'Commercial Services & Supplies',
    'law': 'Professional Services', 'law enforcement agency': 'Professional Services',
    'consultant': 'Professional Services', 'management consulting': 'Professional Services',
    'professional services': 'Professional Services', 'market research': 'Professional Services',
    'public relations': 'Professional Services', 'auction': 'Professional Services',
    'lobbying': 'Professional Services', 'research': 'Professional Services',
    'research and development': 'Professional Services',
    'accounting': 'Professional Services', 'education': 'Diversified Consumer Services',
    'for-profit education': 'Diversified Consumer Services', 'e-learning': 'Diversified Consumer Services',
    'security': 'Commercial Services & Supplies', 'funeral director': 'Professional Services',
    'trade': 'Trading Companies & Distributors', 'international trade': 'Trading Companies & Distributors',
    'commerce': 'Broadline Retail', 'sales': 'Broadline Retail',
    'franchising': 'Hotels Restaurants & Leisure',
    'sports equipment': 'Leisure Products', 'musical instrument': 'Leisure Products',
    'board game': 'Leisure Products', 'collectable': 'Diversified Consumer Services',
    'final good': 'Diversified Consumer Services', 'consumer goods': 'Consumer Discretionary',
    'fast-moving consumer goods': 'Consumer Staples Distribution & Retail',
    'furniture': 'Household Durables', 'digital signage': 'Media',
    'radio-frequency identification': 'Electronic Equipment Instruments & Components',
    'global positioning system': 'Electronic Equipment Instruments & Components',
    'robotics': 'Machinery', '3d printing': 'Machinery',
    'business software': 'Software', 'application software': 'Software',
    'application performance management': 'Software',
    'graphic arts': 'Media', 'video game development': 'Software',
}

def canon_industry(raw):
    """Map a raw industry/sector string to a GICS Industry Name ('' if unmapped)."""
    if not raw:
        return ''
    inds, by_sub, by_group, by_sector = gics()
    v = strip_accents(raw).strip()
    lv = v.lower()
    if v in inds:
        return v
    if lv in FORBES_SEGMENT_MAP or lv.lower() in {k.lower() for k in FORBES_SEGMENT_MAP}:
        ind = FORBES_SEGMENT_MAP.get(lv) or FORBES_SEGMENT_MAP[next(k for k in FORBES_SEGMENT_MAP if k.lower()==lv)]
        return ind if ind in inds else ''
    if lv in DBPEDIA_SECTOR_MAP or lv.lower() in {k.lower() for k in DBPEDIA_SECTOR_MAP}:
        ind = DBPEDIA_SECTOR_MAP.get(lv) or DBPEDIA_SECTOR_MAP[next(k for k in DBPEDIA_SECTOR_MAP if k.lower()==lv)]
        return ind if ind in inds else ''
    if lv in by_sub:
        return by_sub[lv]
    if lv in by_group:
        return by_group[lv]
    if lv in by_sector:
        return by_sector[lv]
    return ''

# ---------------- numeric parsing ----------------
def parse_money(raw):
    """Parse a monetary amount to integer USD.

    Bare values < 1e6 in DBpedia extracts are unit-scaled: <100 -> billions,
    100..1e6 -> millions (validated against known companies). Returns None if
    unparseable or negative.
    """
    if raw is None:
        return None
    s = str(raw).strip().replace(',', '')
    if not s:
        return None
    try:
        x = float(s)
    except ValueError:
        m = re.match(r'^\s*([\d.]+)\s*(million|billion|bn|m|b)\b', s.lower())
        if m:
            x = float(m.group(1)) * (1e9 if m.group(2)[0] == 'b' else 1e6)
        else:
            return None
    if x < 0 or math.isnan(x):
        return None
    if x < 100:
        return int(round(x * 1e9))
    if x < 1e6:
        return int(round(x * 1e6))
    return int(round(x))

def parse_date(raw):
    """Parse a founding date/year to ISO YYYY-MM-DD ('' if unparseable)."""
    if not raw:
        return ''
    s = str(raw).strip()
    m = re.match(r'^(\d{4})$', s)
    if m:
        return f'{m.group(1)}-01-01'
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})$', s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1700 <= y <= 2016 and 1 <= mo <= 12 and 1 <= d <= 31:
            return s
        return ''
    m = re.match(r'^(\d{4})[-/](\d{1,2})[-/](\d{1,2})', s)
    if m:
        y, mo, d = m.group(1), int(m.group(2)), int(m.group(3))
        if 1700 <= int(y) <= 2016 and 1 <= mo <= 12 and 1 <= d <= 31:
            return f'{y}-{mo:02d}-{d:02d}'
    return ''

def parse_keypeople(raw):
    """Parse a key-people field into a list of clean names."""
    if not raw:
        return []
    s = str(raw).strip()
    if (s.startswith('[') and s.endswith(']')) or (s.startswith('(') and s.endswith(')')):
        try:
            import ast
            v = ast.literal_eval(s)
            if isinstance(v, (list, tuple)):
                return [str(x).strip() for x in v if str(x).strip()]
        except (ValueError, SyntaxError):
            pass
    if '|' in s:
        parts = s.split('|')
    elif ';' in s:
        parts = s.split(';')
    else:
        parts = [s]
    out = []
    for p in parts:
        p = p.strip().strip(',').strip()
        if p and p.lower() not in ('none', 'n/a', 'null'):
            out.append(p)
    return out

# ---------------- io ----------------
def write_csv(path, header, rows):
    tmp = path + '.tmp'
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(tmp, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)

def read_csv(path):
    with open(path, encoding='utf-8', errors='replace') as fh:
        return list(csv.DictReader(fh))

def load_sources():
    """Return {source: (id_col, rows)} with native ids."""
    out = {}
    for stem, idc in (('dbpedia', 'entity_uri'), ('forbes', 'forbes_url'),
                      ('fullcontact', 'Attribute_1')):
        out[stem] = (idc, read_csv(os.path.join(TASK, 'data', stem + '.csv')))
    return out

def jw(s1, s2):
    """Jaro-Winkler similarity."""
    if not s1 or not s2:
        return 0.0
    if s1 == s2:
        return 1.0
    l1, l2 = len(s1), len(s2)
    win = max(l1, l2) // 2 - 1
    if win < 1:
        win = 1
    f1 = [False] * l1
    f2 = [False] * l2
    m = 0
    for i in range(l1):
        lo, hi = max(0, i - win), min(l2, i + win + 1)
        for j in range(lo, hi):
            if not f2[j] and s1[i] == s2[j]:
                f1[i] = f2[j] = True
                m += 1
                break
    if m == 0:
        return 0.0
    k = t = 0
    for i in range(l1):
        if f1[i]:
            while not f2[k]:
                k += 1
            if s1[i] != s2[k]:
                t += 1
            k += 1
    t //= 2
    j = (m / l1 + m / l2 + (m - t) / m) / 3
    p = 0
    for a, b in zip(s1[:4], s2[:4]):
        if a == b:
            p += 1
        else:
            break
    return j + p * 0.1 * (1 - j)
