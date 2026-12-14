"""Stage 1: schema mapping + value normalization into the target format."""
import re, json, os
import numpy as np, pandas as pd
from common import *

SM_ROWS = [
    ('dbpedia', 'org_name', 'name'), ('dbpedia', 'established', 'founded'), ('dbpedia', 'nation', 'country'),
    ('dbpedia', 'headquarters', 'city'), ('dbpedia', 'sector', 'industry'), ('dbpedia', 'keypeople_name', 'keypeople'),
    ('dbpedia', 'total_assets_val', 'assets'), ('dbpedia', 'annual_income', 'revenue'),
    ('forbes', 'company', 'name'), ('forbes', 'region', 'country'), ('forbes', 'business_segment', 'industry'),
    ('forbes', 'asset_value', 'assets'), ('forbes', 'sales_figure', 'revenue'),
    ('fullcontact', 'Attribute_2', 'name'), ('fullcontact', 'Attribute_3', 'country'), ('fullcontact', 'Attribute_4', 'city'),
    ('fullcontact', 'Attribute_5', 'keypeople'), ('fullcontact', 'Attribute_6', 'founded'),
]
# id columns map to the target 'id'
SM_ROWS += [(s, c, 'id') for s, c in IDCOL.items()]

# ---------------- country ----------------
cldr = pd.read_csv(os.path.join(SM, 'CLDR_Country_Taxonomy.csv'), dtype=str, keep_default_na=False)
COUNTRY = {}
for _, r in cldr.iterrows():
    for c in ['Country Name', 'Country Short Name', 'Country Variant Name']:
        if r[c]:
            COUNTRY[ascii_fold(r[c]).lower()] = r['Country Name']
COUNTRY_EXTRA = {
    'england': 'United Kingdom', 'scotland': 'United Kingdom', 'wales': 'United Kingdom', 'northern ireland': 'United Kingdom',
    'kingdom of england': 'United Kingdom', 'british empire': 'United Kingdom', 'peerage of the united kingdom': 'United Kingdom',
    'united kingdom of great britain and northern ireland': 'United Kingdom', 'great britain': 'United Kingdom',
    'united states of america': 'United States', 'banking in the united states': 'United States', 'usa': 'United States',
    'korea (republic of)': 'South Korea', 'korea, south': 'South Korea', 'korea, north': 'North Korea', 'republic of korea': 'South Korea',
    'taiwan, province of china[a]': 'Taiwan', 'taiwan, province of china': 'Taiwan', 'republic of china (191249)': 'Taiwan',
    'guanxi, hsinchu': 'Taiwan', 'mailiao, yunlin': 'Taiwan', 'canton road': 'Hong Kong SAR China',
    'russian federation': 'Russia', 'soviet union': 'Russia', 'venezuela (bolivarian republic of)': 'Venezuela',
    'czech republic': 'Czechia', 'republic of ireland': 'Ireland', 'republic of macedonia': 'North Macedonia',
    'republic of the congo': 'Congo - Brazzaville', 'democratic republic of the congo': 'Congo - Kinshasa',
    'georgia (country)': 'Georgia', 'the bahamas': 'Bahamas', 'burma': 'Myanmar (Burma)',
    'west germany': 'Germany', 'german empire': 'Germany', 'wurttemberg': 'Germany', 'empire of japan': 'Japan',
    'kingdom of portugal': 'Portugal', 'portuguese empire': 'Portugal', 'dutch republic': 'Netherlands',
    'grand duchy of finland': 'Finland', 'upper canada': 'Canada', 'republika srpska': 'Bosnia & Herzegovina',
    'bosnia and herzegovina': 'Bosnia & Herzegovina', 'socialist federal republic of yugoslavia': 'Serbia',
    'british raj': 'India', 'spanish protectorate in morocco': 'Morocco', 'hong kong': 'Hong Kong SAR China',
    'macau': 'Macao SAR China', 'northern cyprus': 'Cyprus', 'svalbard': 'Svalbard & Jan Mayen',
    'vietnam': 'Vietnam', 'ivory coast': 'Côte d’Ivoire',
}


def norm_country(v):
    v = v.strip()
    if not v:
        return ''
    k = ascii_fold(v).lower().replace('–', '-')
    if k in COUNTRY_EXTRA:
        out = COUNTRY_EXTRA[k]
    else:
        out = COUNTRY.get(k, '')
    if out and out not in set(cldr['Country Name']):
        out = COUNTRY.get(ascii_fold(out).lower(), '')
    return out

# ---------------- industry ----------------
gics = pd.read_csv(os.path.join(SM, 'GICS_Industry_Taxonomy.csv'), dtype=str)
IND_DESC = gics.groupby('Industry Name')['Sub-Industry Name'].apply(lambda s: ', '.join(s)).to_dict()
IND_NAMES = list(IND_DESC)
IND_OVERRIDE = {
    # forbes segments
    'Diversified Insurance': 'Insurance', 'Telecommunications services': 'Diversified Telecommunication Services',
    'Food Retail': 'Consumer Staples Distribution & Retail', 'Consumer Electronics': 'Household Durables',
    'Printing & Publishing': 'Media', 'Diversified Utilities': 'Multi-Utilities', 'Discount Stores': 'Consumer Staples Distribution & Retail',
    'Department Stores': 'Broadline Retail', 'Household Appliances': 'Household Durables', 'Thrifts & Mortgage Finance': 'Financial Services',
    'Internet & Catalog Retail': 'Broadline Retail', 'Drug Retail': 'Consumer Staples Distribution & Retail',
    'Security Systems': 'Commercial Services & Supplies', 'Environmental & Waste': 'Commercial Services & Supplies',
    'Apparel/Footwear Retail': 'Specialty Retail', 'Investment Services': 'Capital Markets', 'Other Industrial Equipment': 'Machinery',
    'Rental & Leasing': 'Commercial Services & Supplies', 'Broadcasting & Cable': 'Media',
    # dbpedia sectors
    'Telecommunication': 'Diversified Telecommunication Services', 'Health care': 'Health Care Providers & Services',
    'Shipbuilding': 'Machinery', 'Firearm': 'Aerospace & Defense', 'Weapon': 'Aerospace & Defense',
    'Watch': 'Textiles Apparel & Luxury Goods', 'Watchmaker': 'Textiles Apparel & Luxury Goods', 'Agriculture': 'Food Products',
    'Final good': 'Household Durables', 'Fast food': 'Hotels Restaurants & Leisure', 'Foodservice': 'Hotels Restaurants & Leisure',
    'Restaurant': 'Hotels Restaurants & Leisure', 'Education': 'Diversified Consumer Services', 'Mail': 'Air Freight & Logistics',
    'Pottery': 'Household Durables', 'Stationery': 'Commercial Services & Supplies', 'Collectable': 'Leisure Products',
    'Energy': 'Oil Gas & Consumable Fuels', 'Investment management': 'Capital Markets', 'Asset management': 'Capital Markets',
    'Mobile phone': 'Technology Hardware Storage & Peripherals', 'Computer': 'Technology Hardware Storage & Peripherals',
    'Computer security': 'Software', 'Internet security': 'Software', 'Research and development': 'Professional Services',
    'Research': 'Professional Services', 'Musical instrument': 'Leisure Products', 'PC game': 'Entertainment', 'Mobile game': 'Entertainment',
    'Video game': 'Entertainment', 'Video game industry': 'Entertainment', 'Grocery store': 'Consumer Staples Distribution & Retail',
    'Institutional investor': 'Capital Markets', 'Cable television': 'Media', 'Travel': 'Hotels Restaurants & Leisure',
    'Bicycle': 'Leisure Products', 'Finance': 'Financial Services', 'Department store': 'Broadline Retail', 'Marketing': 'Media',
    'Architecture': 'Professional Services', 'Technology': 'Technology Hardware Storage & Peripherals', 'Computer network': 'Communications Equipment',
    'Investment': 'Capital Markets', 'Glass': 'Building Products', 'Computer-generated imagery': 'Entertainment',
    'Convenience store': 'Consumer Staples Distribution & Retail', 'Supermarket': 'Consumer Staples Distribution & Retail',
    'Law': 'Professional Services', 'Brokerage firm': 'Capital Markets', 'Gambling': 'Hotels Restaurants & Leisure',
    'Toy': 'Leisure Products', 'Home appliance': 'Household Durables', 'Coal': 'Oil Gas & Consumable Fuels',
    'Coal mining': 'Oil Gas & Consumable Fuels', 'Water supply': 'Water Utilities', 'Waste management': 'Commercial Services & Supplies',
    'Nuclear power': 'Independent Power and Renewable Electricity Producers', 'Natural gas': 'Gas Utilities',
    'Fast-moving consumer goods': 'Household Products', 'Port': 'Transportation Infrastructure', 'Airline': 'Passenger Airlines',
    'Airport': 'Transportation Infrastructure', 'Banking': 'Banks', 'Bank': 'Banks', 'Steel': 'Metals & Mining',
    'Consumer electronics': 'Household Durables', 'Electronics': 'Electronic Equipment Instruments & Components',
    'Publishing': 'Media', 'Music industry': 'Entertainment', 'Music': 'Entertainment', 'Record label': 'Entertainment',
    'Cosmetics': 'Personal Care Products', 'Venture capital': 'Capital Markets', 'Private equity': 'Capital Markets',
    'Retail': 'Broadline Retail', 'Food': 'Food Products', 'Drink': 'Beverages', 'Automotive industry': 'Automobiles',
}


def build_industry_map(values):
    vals = sorted(set(v for v in values if v))
    G = emb(IND_NAMES) + emb([f'{k}: {v}' for k, v in IND_DESC.items()])
    G /= np.linalg.norm(G, axis=1, keepdims=True)
    S = emb(vals) @ G.T
    m = {}
    for v, row in zip(vals, S):
        m[v] = IND_OVERRIDE.get(v) or IND_NAMES[int(row.argmax())]
    return m

# ---------------- city ----------------
_REG = '''alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|west virginia|wisconsin|wyoming|ontario|quebec|alberta|british columbia|manitoba|saskatchewan|nova scotia|new brunswick|new south wales|victoria|queensland|western australia|south australia|tasmania|bavaria|baden-wurttemberg|north rhine-westphalia|hesse|lower saxony|saxony|thuringia|rhineland-palatinate|guangdong|fujian|sichuan|zhejiang|jiangsu|shandong|hubei|hunan|henan|hebei|anhui|liaoning|jilin|heilongjiang|yunnan|guangxi|shaanxi|shanxi|sarawak|sabah|selangor|essex|kent|surrey|england|scotland|wales|northern ireland|greater london|maharashtra|karnataka|tamil nadu|kerala|gujarat|punjab|haryana|telangana|andhra pradesh|west bengal|uttar pradesh|catalonia|andalusia|lombardy|piedmont|tuscany|veneto|hong kong island|gyeonggi province|neuchatel|canton of zurich|lazio|attica'''
REGIONS = set(_REG.split('|'))


def norm_city(v):
    v = v.strip()
    if not v:
        return ''
    # dbpedia concatenates several place values without separator: "TexasDallas", "LondonEngland"
    parts = re.split(r'(?<=[a-z\)\.])(?<!\bMc)(?<!\bMac)(?=[A-Z])', v)
    cands = []
    for p in parts:
        p = re.sub(r'\([^)]*\)', '', p).strip()
        p = p.split(',')[0].strip()
        if p:
            cands.append(p)
    if not cands:
        return ''
    for p in cands:
        k = ascii_fold(p).lower()
        if k in REGIONS or norm_country(p):
            continue
        if re.search(r'\d|\b(Building|Tower|Towers|Square|Street|Road|Centre|Center|Plaza|House|Park)\b', p):
            continue
        return p
    return cands[0]

# ---------------- numbers / dates / people ----------------
def fmt_int(x):
    return '' if x is None else str(int(round(x)))


def money_dbpedia(v):
    """dbpedia values have inconsistent units: small values are billions, mid values millions."""
    v = v.strip()
    if not v:
        return None
    x = float(v)
    if x <= 0:
        return None
    if x < 100:
        x *= 1e9
    elif x < 100000:
        x *= 1e6
    return x


def money_plain(v):
    v = v.strip()
    return float(v) if v else None


def norm_date(v):
    v = v.strip()
    m = re.match(r'^(\d{4})(?:-(\d{2})-(\d{2}))?', v)
    if not m:
        return ''
    y = int(m.group(1))
    if y < 1700 or y > 2016:
        return ''
    return f'{y:04d}-{m.group(2) or "01"}-{m.group(3) or "01"}'


def norm_people(v):
    ppl = []
    for p in parse_list(v):
        p = re.sub(r'\s+', ' ', p).strip()
        if p and p not in ppl:
            ppl.append(p)
    return json.dumps(ppl, ensure_ascii=False) if ppl else ''


def main():
    os.makedirs(SUB, exist_ok=True)
    sm = pd.DataFrame(SM_ROWS, columns=['source_dataset', 'source_column', 'target_column'])
    sm.insert(2, 'target_dataset', 'companies')
    sm['score'] = 1.0
    write_csv(sm, os.path.join(SUB, 'sm_mapping.csv'))

    raw = {s: load(s) for s in SOURCES}
    imap = build_industry_map(list(raw['dbpedia'].sector) + list(raw['forbes'].business_segment))
    out = {}
    d = raw['dbpedia']
    out['dbpedia'] = pd.DataFrame({
        'record_id': d.entity_uri, 'name': d.org_name.map(lambda v: strip_legal(re.sub(r'\s*\([^)]*\)\s*$', '', v))), 'founded': d.established.map(norm_date),
        'country': d.nation.map(norm_country), 'city': d.headquarters.map(norm_city),
        'industry': d.sector.map(lambda v: imap.get(v, '')),
        'assets': d.total_assets_val.map(lambda v: fmt_int(money_dbpedia(v))),
        'revenue': d.annual_income.map(lambda v: fmt_int(money_dbpedia(v))),
        'keypeople': d.keypeople_name.map(norm_people)})
    f = raw['forbes']
    out['forbes'] = pd.DataFrame({
        'record_id': f.forbes_url, 'name': f.company.map(strip_legal), 'founded': '',
        'country': f.region.map(norm_country), 'city': '',
        'industry': f.business_segment.map(lambda v: imap.get(v, '')),
        'assets': f.asset_value.map(lambda v: fmt_int(money_plain(v))),
        'revenue': f.sales_figure.map(lambda v: fmt_int(money_plain(v))), 'keypeople': ''})
    c = raw['fullcontact']
    out['fullcontact'] = pd.DataFrame({
        'record_id': c.Attribute_1, 'name': c.Attribute_2.map(strip_legal), 'founded': c.Attribute_6.map(norm_date),
        'country': c.Attribute_3.map(norm_country), 'city': c.Attribute_4.map(lambda v: v.split(',')[0].strip()),
        'industry': '', 'assets': '', 'revenue': '', 'keypeople': c.Attribute_5.map(norm_people)})
    for s, df in out.items():
        df = df[['record_id'] + ATTRS]
        write_csv(df, os.path.join(SUB, 'normalization', s + '.csv'))
        df.to_pickle(os.path.join(CACHE, f'norm_{s}.pkl'))
        # report unmapped values
        rawcol = {'dbpedia': 'nation', 'forbes': 'region', 'fullcontact': 'Attribute_3'}[s]
        miss = raw[s][rawcol][(raw[s][rawcol] != '') & (df.country == '')].value_counts()
        if len(miss):
            print(s, 'unmapped countries:', dict(miss))


if __name__ == '__main__':
    main()
