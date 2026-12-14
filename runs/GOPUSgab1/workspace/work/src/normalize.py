"""Stage: schema mapping + normalization. Writes submission/sm_mapping.csv and
submission/normalization/<source>.csv, plus work/state/norm_<source>.csv (incl. helper keys)."""
import re, json
import pandas as pd
from common import *

SM = {
    'dbpedia': {'title': 'name', 'launch_yr': 'releaseYear', 'studio': 'developer', 'system': 'platform',
                'genre': 'genres', 'franchise': 'series'},
    'metacritic': {'game_title': 'name', 'year_published': 'releaseYear', 'made_by': 'developer',
                   'console': 'platform', 'genres': 'genres', 'press_rating': 'criticScore',
                   'player_rating': 'userScore', 'age_rating': 'ESRB'},
    'sales': {'prod_title': 'name', 'launch_dt': 'releaseYear', 'studio': 'developer', 'dist': 'publisher',
              'hw': 'platform', 'genre': 'genres', 'press_score': 'criticScore', 'comm_rating': 'userScore',
              'age_classification': 'ESRB'},
}
IDCOL = {'dbpedia': 'wiki_ref', 'metacritic': 'mc_id', 'sales': 'rec_id'}


def title_clean(t):
    t = clean(t)
    m = re.search(r'\s*\(([^)]*)\)\s*$', t)
    if m:
        inner = m.group(1).lower()
        if re.search(r'game|series|video|\bmod\b', inner) or PLATFORM_MAP.get(inner) or inner in (
                'neo geo', 'game boy', 'wii'):
            t = t[:m.start()].strip()
    return t


def series_clean(s):
    s = strip_wiki_paren(clean(s))
    m = re.match(r'^List of (.+?) (video )?games$', s)
    if m:
        s = m.group(1)
    return s


def main():
    rows = []
    for src, mp in SM.items():
        for c, t in mp.items():
            rows.append((src, c, 'target', t, 1.0))
        rows.append((src, IDCOL[src], 'target', 'id', 1.0))
    write_csv(pd.DataFrame(rows, columns=['source_dataset', 'source_column', 'target_dataset',
                                          'target_column', 'score']), f'{SUB}/sm_mapping.csv')
    cov = []
    for src, mp in SM.items():
        d = pd.read_csv(f'{DATA}/{src}.csv', dtype=str, keep_default_na=False)
        o = pd.DataFrame({'record_id': d[IDCOL[src]]})
        inv = {v: k for k, v in mp.items()}
        def col(a):
            return d[inv[a]] if a in inv else pd.Series([''] * len(d))
        o['name'] = col('name').map(title_clean if src == 'dbpedia' else clean)
        o['releaseYear'] = col('releaseYear').map(fmt_date)
        dev = col('developer').map(clean)
        o['developer'] = dev.map(strip_wiki_paren) if src == 'dbpedia' else dev
        if src == 'metacritic':
            g = col('genres').map(lambda x: genres_from_tokens(clean(x).split(',')))
        else:
            g = col('genres').map(lambda x: genres_from_tokens([clean(x)]))
        o['genres'] = g.map(lambda l: json.dumps(l) if l else '')
        o['publisher'] = col('publisher').map(clean)
        o['platform'] = col('platform').map(norm_platform)
        o['criticScore'] = col('criticScore').map(fmt_int)
        o['userScore'] = col('userScore').map(fmt_float)
        o['ESRB'] = col('ESRB').map(norm_esrb)
        o['series'] = col('series').map(series_clean)
        o = o[['record_id'] + ATTRS]
        write_csv(o, f'{SUB}/normalization/{src}.csv')
        # coverage for taxonomy attrs
        tax_plat = set(pd.read_csv(f'{WS}/task/input/schemamatching/Gaming_Platforms_Taxonomy.csv')['Platform Name'])
        for a in ['platform', 'genres', 'ESRB']:
            raw = col(a).map(clean) if a in inv else pd.Series([''] * len(d))
            nn = (raw != '').sum()
            if a == 'platform':
                can = o[a].isin(tax_plat).sum()
            else:
                can = (o[a] != '').sum()
            cov.append((src, a, nn, can, nn - can, round(can / nn, 4) if nn else ''))
        st = o.copy()
        st['source'] = src
        st['raw_platform'] = col('platform').map(clean)
        st['key'] = o['name'].map(norm_key)
        write_csv(st, f'{STATE}/norm_{src}.csv')
    write_csv(pd.DataFrame(cov, columns=['source', 'attribute', 'non_null', 'canonical', 'unmapped',
                                         'canonical_rate']), f'{WS}/work/taxonomy_coverage.csv')


if __name__ == '__main__':
    main()
