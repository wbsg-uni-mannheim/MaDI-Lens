"""Stage 1: schema mapping + normalization to target schema."""
import csv, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (TASK, SUB, canon_country, canon_industry, clean_name,
                    parse_date, parse_keypeople, parse_money, read_csv,
                    write_csv, strip_accents)

TARGET_COLS = ['id', 'name', 'founded', 'country', 'city', 'industry',
               'assets', 'revenue', 'keypeople']

def norm_city(raw):
    """Headquarters strings often carry state/region after a comma."""
    if not raw:
        return ''
    s = strip_accents(raw).strip()
    # drop glued state/country fragments like 'MichiganUnited States'
    s = re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', s)
    s = s.split(',')[0].strip()
    s = re.sub(r'\s+(city|province|state|region|prefecture|district)$', '', s, flags=re.I)
    return s[:128]

def norm_dbpedia(rows):
    out = []
    for r in rows:
        rid = r['entity_uri']
        vals = {
            'id': rid,
            'name': clean_name(r['org_name']),
            'founded': parse_date(r['established']),
            'country': canon_country(r['nation']),
            'city': norm_city(r['headquarters']),
            'industry': canon_industry(r['sector']),
            'assets': parse_money(r['total_assets_val']),
            'revenue': parse_money(r['annual_income']),
            'keypeople': parse_keypeople(r['keypeople_name']),
        }
        out.append((rid, vals))
    return out

def norm_forbes(rows):
    out = []
    for r in rows:
        rid = r['forbes_url']
        vals = {
            'id': rid,
            'name': clean_name(r['company']),
            'founded': '',
            'country': canon_country(r['region']),
            'city': '',
            'industry': canon_industry(r['business_segment']),
            'assets': parse_money(r['asset_value']),
            'revenue': parse_money(r['sales_figure']),
            'keypeople': [],
        }
        out.append((rid, vals))
    return out

def norm_fullcontact(rows):
    out = []
    for r in rows:
        rid = r['Attribute_1']
        vals = {
            'id': rid,
            'name': clean_name(r['Attribute_2']),
            'founded': parse_date(r['Attribute_6']),
            'country': canon_country(r['Attribute_3']),
            'city': norm_city(r['Attribute_4']),
            'industry': '',
            'assets': None,
            'revenue': None,
            'keypeople': parse_keypeople(r['Attribute_5']),
        }
        out.append((rid, vals))
    return out

def fmt(v):
    if v is None:
        return ''
    if isinstance(v, int):
        return str(v)
    if isinstance(v, list):
        if not v:
            return ''
        return json.dumps(v, ensure_ascii=False)
    return str(v)

NORMS = {'dbpedia': norm_dbpedia, 'forbes': norm_forbes, 'fullcontact': norm_fullcontact}

def main():
    # sm_mapping.csv
    mapping = [
        ('dbpedia', 'entity_uri', 'companies', 'id', 1.0),
        ('dbpedia', 'org_name', 'companies', 'name', 1.0),
        ('dbpedia', 'established', 'companies', 'founded', 1.0),
        ('dbpedia', 'nation', 'companies', 'country', 1.0),
        ('dbpedia', 'headquarters', 'companies', 'city', 1.0),
        ('dbpedia', 'sector', 'companies', 'industry', 0.7),
        ('dbpedia', 'total_assets_val', 'companies', 'assets', 1.0),
        ('dbpedia', 'annual_income', 'companies', 'revenue', 0.9),
        ('dbpedia', 'keypeople_name', 'companies', 'keypeople', 0.8),
        ('forbes', 'forbes_url', 'companies', 'id', 1.0),
        ('forbes', 'company', 'companies', 'name', 1.0),
        ('forbes', 'region', 'companies', 'country', 1.0),
        ('forbes', 'business_segment', 'companies', 'industry', 0.85),
        ('forbes', 'asset_value', 'companies', 'assets', 1.0),
        ('forbes', 'sales_figure', 'companies', 'revenue', 1.0),
        ('fullcontact', 'Attribute_1', 'companies', 'id', 1.0),
        ('fullcontact', 'Attribute_2', 'companies', 'name', 1.0),
        ('fullcontact', 'Attribute_3', 'companies', 'country', 1.0),
        ('fullcontact', 'Attribute_4', 'companies', 'city', 1.0),
        ('fullcontact', 'Attribute_5', 'companies', 'keypeople', 0.8),
        ('fullcontact', 'Attribute_6', 'companies', 'founded', 1.0),
    ]
    write_csv(os.path.join(SUB, 'sm_mapping.csv'),
              ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
              mapping)

    os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)
    stats = {}
    normalized = {}
    for src, fn in NORMS.items():
        idc, rows = None, None
        for stem, (idc_, rows_) in load_all().items():
            if stem == src:
                idc, rows = idc_, rows_
        norm = fn(rows)
        normalized[src] = norm
        header = ['record_id'] + TARGET_COLS
        out_rows = []
        for rid, vals in norm:
            out_rows.append([rid] + [fmt(vals[c]) for c in TARGET_COLS])
        write_csv(os.path.join(SUB, 'normalization', src + '.csv'), header, out_rows)
        cov = {}
        for c in TARGET_COLS:
            if c == 'keypeople':
                cov[c] = sum(1 for _, v in norm if v['keypeople'])
            else:
                cov[c] = sum(1 for _, v in norm if v[c] not in (None, ''))
        stats[src] = (len(norm), cov)
        print(src, len(norm), cov)

    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'normalized.json'), 'w', encoding='utf-8') as fh:
        json.dump({s: [[rid, v] for rid, v in nv.items() if False] for s, nv in []}, fh)
    # persist normalized values for downstream stages
    ser = {s: {rid: {k: (list(x) if isinstance(x, list) else x) for k, x in v.items()}
               for rid, v in norm} for s, norm in normalized.items()}
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'normalized.json'), 'w', encoding='utf-8') as fh:
        json.dump(ser, fh, ensure_ascii=False)

def load_all():
    import common
    return common.load_sources()

if __name__ == '__main__':
    main()
