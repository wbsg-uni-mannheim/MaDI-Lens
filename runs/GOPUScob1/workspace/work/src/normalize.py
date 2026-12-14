"""Normalize the three sources to target schema -> work/norm/<src>.csv and submission/normalization/<src>.csv"""
import pandas as pd, numpy as np, re, json, ast, os, sys, urllib.parse
from collections import Counter
sys.path.insert(0, os.path.dirname(__file__))
from industry_overrides import OVR
D = 'task/input/data/'
TGT = ['name','founded','country','city','industry','assets','revenue','keypeople']

# ---------- country ----------
cl = pd.read_csv('task/input/schemamatching/CLDR_Country_Taxonomy.csv', dtype=str, keep_default_na=False)
CMAP = {}
for _, r in cl.iterrows():
    for c in ['Country Name','Country Short Name','Country Variant Name']:
        if r[c]: CMAP[r[c].lower()] = r['Country Name']
CMAP.update({k.lower(): v for k, v in {
 'England':'United Kingdom','Scotland':'United Kingdom','Wales':'United Kingdom','Northern Ireland':'United Kingdom',
 'Great Britain':'United Kingdom','United Kingdom of Great Britain and Northern Ireland':'United Kingdom',
 'United States of America':'United States','USA':'United States','U.S.':'United States',
 'Korea (Republic of)':'South Korea','Republic of Korea':'South Korea','Korea, South':'South Korea','Korea':'South Korea',
 'Korea, North':'North Korea',"Korea (Democratic People's Republic of)":'North Korea',
 'Taiwan, Province of China[a]':'Taiwan','Taiwan, Province of China':'Taiwan','Republic of China':'Taiwan',
 "People's Republic of China":'China','Russian Federation':'Russia','Soviet Union':'Russia',
 'Venezuela (Bolivarian Republic of)':'Venezuela','Iran (Islamic Republic of)':'Iran',
 'Republic of Ireland':'Ireland','Republic of Macedonia':'North Macedonia','Macedonia':'North Macedonia',
 'Holland':'Netherlands','The Netherlands':'Netherlands','Bosnia and Herzegovina':'Bosnia & Herzegovina',
 'Trinidad and Tobago':'Trinidad & Tobago','Antigua and Barbuda':'Antigua & Barbuda','Saint Kitts and Nevis':'St. Kitts & Nevis',
 'Saint Lucia':'St. Lucia','Saint Vincent and the Grenadines':'St. Vincent & Grenadines','Turks and Caicos Islands':'Turks & Caicos Islands',
 'Sao Tome and Principe':'São Tomé & Príncipe','Ivory Coast':"Côte d’Ivoire","Côte d'Ivoire":"Côte d’Ivoire",
 'Democratic Republic of the Congo':'Congo - Kinshasa','Republic of the Congo':'Congo - Brazzaville',
 'Burma':'Myanmar (Burma)','Macau':'Macao SAR China','Vatican City':'Vatican City','State of Palestine':'Palestinian Territories',
 'Czech Republic':'Czechia','Slovak Republic':'Slovakia','Viet Nam':'Vietnam','Lao':'Laos','Brunei Darussalam':'Brunei',
 'Syrian Arab Republic':'Syria','Federated States of Micronesia':'Micronesia','The Bahamas':'Bahamas','The Gambia':'Gambia',
 'Isle of Man':'Isle of Man','Curacao':'Curaçao','Reunion':'Réunion','Kingdom of Denmark':'Denmark',
 'Hong Kong':'Hong Kong SAR China','West Germany':'Germany','East Germany':'Germany','Yugoslavia':'Serbia',
 'Serbia and Montenegro':'Serbia','Georgia (country)':'Georgia','British Raj':'India','Kingdom of Portugal':'Portugal','Portuguese Empire':'Portugal','Kingdom of England':'United Kingdom','British Empire':'United Kingdom','Peerage of the United Kingdom':'United Kingdom','Empire of Japan':'Japan','German Empire':'Germany','Württemberg':'Germany','Upper Canada':'Canada','Dutch Republic':'Netherlands','Grand Duchy of Finland':'Finland','Banking in the United States':'United States','Socialist Federal Republic of Yugoslavia':'Serbia','Republika Srpska':'Bosnia & Herzegovina','Svalbard':'Svalbard & Jan Mayen','Republic of China (1912–49)':'China','Czechoslovakia':'Czechia','UAE':'United Arab Emirates','U.S.A.':'United States',
}.items()})
CLDR_NAMES = set(cl['Country Name'])
def norm_country(v):
    if not isinstance(v, str) or not v.strip(): return ''
    v = v.strip()
    k = re.sub(r'\[.*?\]', '', v).strip().lower()
    if k in CMAP: return CMAP[k]
    k2 = k.replace('&', 'and')
    for kk, vv in CMAP.items():
        if kk.replace('&','and') == k2: return vv
    return ''

# ---------- industry ----------
auto = pd.read_csv('work/industry_map_auto.csv')
IMAP = dict(zip(auto.value, auto.industry)); IMAP.update(OVR)
def norm_industry(v):
    if not isinstance(v, str) or not v.strip(): return ''
    return IMAP.get(v.strip(), '')

# ---------- name ----------
LEGAL = r"(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|l\.l\.c|plc|p\.l\.c|se|gmbh|ag|sa|s\.a|sarl|sas|s\.a\.s|s\.p\.a|spa|nv|n\.v|bv|b\.v|oyj|oy|ab|asa|as|a/s|kgaa|kg|pte|pty|lp|l\.p|llp|d\.d|d\.o\.o|s\.r\.l|srl|sab de cv|s\.a\.b\. de c\.v|bhd|berhad|tbk|pcl|k\.k|kk|co\., ltd|holdings? (?=$)xx)"
LEG_RE = re.compile(r"[\s,]+(" + LEGAL + r")\.?$", re.I)
def norm_name(v):
    if not isinstance(v, str): return ''
    s = re.sub(r'\s*\([^)]*\)', '', v).strip()       # parenthetical disambiguators / suffixes
    s = re.sub(r'\s+', ' ', s)
    prev = None
    while prev != s:
        prev = s
        s = LEG_RE.sub('', s).strip().rstrip(',').strip()
        s = re.sub(r'\s*&\s*$', '', s)
    return s or v.strip()

# ---------- people ----------
def norm_people(v):
    if not isinstance(v, str) or not v.strip(): return ''
    v = v.strip()
    items = None
    if v.startswith('['):
        try: items = ast.literal_eval(v)
        except Exception: items = None
    if items is None: items = [v]
    out = []
    for x in items:
        x = re.sub(r'\s*\([^)]*\)', '', str(x)).strip()
        if x and x not in out: out.append(x)
    return json.dumps(out[:20], ensure_ascii=False) if out else ''

def norm_date(v):
    if not isinstance(v, str): return ''
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', v.strip())
    if not m: 
        m2 = re.match(r'^(\d{4})$', v.strip())
        if not m2: return ''
        y = m2.group(1); v = y + '-01-01'
    else: v = m.group(0)
    if not ('1700-01-01' <= v <= '2016-12-31'): return ''
    return v

def norm_money(v, scale=1.0):
    try: x = float(v)
    except Exception: return ''
    if not np.isfinite(x) or x < 0: return ''
    x = x * scale
    return str(int(round(x)))

# ---------- city ----------
US_STATES = set("""Alabama Alaska Arizona Arkansas California Colorado Connecticut Delaware Florida Georgia Hawaii Idaho Illinois Indiana Iowa Kansas Kentucky Louisiana Maine Maryland Massachusetts Michigan Minnesota Mississippi Missouri Montana Nebraska Nevada Ohio Oklahoma Oregon Pennsylvania Tennessee Texas Utah Vermont Virginia Washington Wisconsin Wyoming""".split()) | {
 'New Hampshire','New Jersey','New Mexico','New York','North Carolina','North Dakota','Rhode Island','South Carolina','South Dakota',
 'West Virginia','Washington (state)','Georgia (U.S. state)','New York (state)','District of Columbia','Washington, D.C.'}
REGIONS = US_STATES | {'England','Scotland','Wales','Northern Ireland','Ontario','Quebec','British Columbia','Alberta','Manitoba',
 'Nova Scotia','Saskatchewan','New South Wales','Victoria','Queensland','Western Australia','South Australia','Bavaria','Schleswig-Holstein','Baden-Württemberg','North Rhine-Westphalia','Hesse','Lower Saxony','Saxony','Tokyo Metropolis','Île-de-France','Lombardy','Catalonia',
 'Guangdong','Zhejiang','Jiangsu','Shandong','Fujian','Sichuan','Hubei','Henan','Hunan','Hebei','Liaoning','Anhui',
 'Maharashtra','Karnataka','Tamil Nadu','Kerala','Gujarat','Telangana','Andhra Pradesh','West Bengal','Delhi NCR','U.S.','UK','USA','US'}
def split_concat(s):
    # 'LondonEngland' -> ['London','England'] ; keep 'McLean', 'DeKalb', 'MacDonald'
    s = s.replace('Washington, D.C.', 'Washington').replace('D.C.', '')
    parts = re.split(r'(?<=[a-z\)])(?=[A-Z])|(?<=[a-z])(?=\d)', s)
    out = []
    for p in parts:
        if out and re.search(r'(^|\s)(Mc|Mac|De|La|Le|Di|Du|Van|O)$', out[-1]): out[-1] += p
        else: out.append(p)
    return out

def build_city_norm(dbp_hq, fc_city):
    freq = Counter()
    for v in list(dbp_hq.dropna()) + list(fc_city.dropna()):
        v = v.strip()
        if len(split_concat(v)) == 1: freq[v.split(',')[0].strip()] += 1
    def f(v):
        if not isinstance(v, str) or not v.strip(): return ''
        segs = []
        for p in split_concat(v.strip()):
            for q in p.split(','):
                q = re.sub(r'\s*\([^)]*\)', '', q).strip()
                if q: segs.append(q)
        if not segs: return ''
        cands = [s for s in segs if s not in REGIONS and s.lower() not in CMAP and not re.search(r'\d', s)]
        if not cands: cands = [s for s in segs if s.lower() not in CMAP] or segs
        best = max(cands, key=lambda s: (freq.get(s, 0) > 0, -cands.index(s)))
        if best in ('New York City',): best = 'New York City'
        return best
    return f

def fc_city_norm(v):
    if not isinstance(v, str) or not v.strip(): return ''
    s = v.split(',')[0].strip()
    if s.isupper() and len(s) > 3: s = s.title()
    return s

def main():
    os.makedirs('work/norm', exist_ok=True); os.makedirs('submission/normalization', exist_ok=True)
    d = pd.read_csv(D+'dbpedia.csv', dtype=str); f = pd.read_csv(D+'forbes.csv', dtype=str); c = pd.read_csv(D+'fullcontact.csv', dtype=str)
    cityf = build_city_norm(d.headquarters, c.Attribute_4)
    # dbpedia
    def dname(r):
        n = r.org_name
        if not isinstance(n, str) or '�' in n:
            n = urllib.parse.unquote(r.entity_uri.rsplit('/', 1)[1]).replace('_', ' ')
        return norm_name(n)
    nd = pd.DataFrame({'record_id': d.entity_uri, 'name': [dname(r) for r in d.itertuples()],
        'founded': d.established.map(norm_date), 'country': d.nation.map(norm_country), 'city': d.headquarters.map(cityf),
        'industry': d.sector.map(norm_industry), 'assets': d.total_assets_val.map(dbp_money), 'revenue': d.annual_income.map(dbp_money),
        'keypeople': d.keypeople_name.map(norm_people)})
    nf = pd.DataFrame({'record_id': f.forbes_url, 'name': f.company.map(norm_name), 'founded': '', 'country': f.region.map(norm_country),
        'city': '', 'industry': f.business_segment.map(norm_industry), 'assets': f.asset_value.map(norm_money),
        'revenue': f.sales_figure.map(norm_money), 'keypeople': ''})
    nc = pd.DataFrame({'record_id': c.Attribute_1, 'name': c.Attribute_2.map(norm_name), 'founded': c.Attribute_6.map(norm_date),
        'country': c.Attribute_3.map(norm_country), 'city': c.Attribute_4.map(fc_city_norm), 'industry': '', 'assets': '', 'revenue': '',
        'keypeople': c.Attribute_5.map(norm_people)})
    for nm, df in [('dbpedia', nd), ('forbes', nf), ('fullcontact', nc)]:
        df = df[['record_id'] + TGT].fillna('')
        df.to_csv(f'work/norm/{nm}.csv', index=False)
        df.to_csv(f'submission/normalization/{nm}.csv.tmp', index=False)
        os.replace(f'submission/normalization/{nm}.csv.tmp', f'submission/normalization/{nm}.csv')
        print(nm, len(df), (df[TGT] != '').mean().round(3).to_dict())

def dbp_money(v):
    # dbpedia raw values are mostly USD; checked against matched forbes rows: values < 1000 are billions (e.g. '3.95'),
    # values in [1000, 1e6) are millions
    try: x = float(v)
    except Exception: return ''
    return norm_money(x, 1e9 if 0 < x < 1000 else 1e6 if 1000 <= x < 1e6 else 1.0)

if __name__ == '__main__':
    main()
