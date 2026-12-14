"""Stage 1+2: schema mapping and per-source normalization into target format."""
import os, re, json, html
import pandas as pd
from common import *

MAP = {
    'crossref': {'work_type': 'type', 'title_text': 'title', 'contributor_names': 'authors',
                 'issued_year': 'publication_year', 'container_title': 'journal', 'volume_id': 'volume',
                 'issue_id': 'issue', 'page_first': 'first_page', 'page_last': 'last_page',
                 'reference_total': 'referenced_works_count', 'cited_total': 'cited_by_count'},
    'dblp': {'entry_type': 'type', 'publication_title': 'title', 'author_list': 'authors',
             'pub_year': 'publication_year', 'venue_name': 'journal', 'volume_no': 'volume',
             'issue_no': 'issue', 'page_start': 'first_page', 'page_finish': 'last_page'},
    'open_alex': {'work_kind': 'type', 'display_title': 'title', 'authors_list': 'authors',
                  'year_published': 'publication_year', 'source_name': 'journal', 'volume_tag': 'volume',
                  'issue_tag': 'issue', 'start_page': 'first_page', 'end_page': 'last_page',
                  'refs_count': 'referenced_works_count', 'citations_count': 'cited_by_count'},
}
TYPES = {"article", "inproceedings", "incollection", "posted-content", "review", "editorial", "letter",
         "preprint", "erratum", "book-chapter", "paratext"}

TAG = re.compile(r'<[^>]+>')

def clean_text(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ''
    v = str(v)
    if v.strip() in ('', 'None', 'null', 'nan'):
        return ''
    if '<' in v:
        # tag glued between two word characters -> space, otherwise drop
        v = re.sub(r'(?<=\w)<(?!/)[^>]+>(?=\w)', ' ', v)
        v = re.sub(r'(?<=\w)</[^>]+>(?=\w)', ' ', v)
        v = TAG.sub('', v)
    v = html.unescape(v)
    v = re.sub(r'\s+', ' ', v).strip()
    return v

def norm_title(v, source):
    t = clean_text(v)
    if source == 'dblp' and t.endswith('.') and not t.endswith('..'):
        t = t[:-1].rstrip()
    return t

def norm_authors(v, source):
    if not isinstance(v, list):
        return ''
    out = []
    for a in v:
        a = clean_text(a)
        if source == 'dblp':
            a = re.sub(r'\s+\d{4}$', '', a)
        if a:
            out.append(a)
    return json.dumps(out, ensure_ascii=False) if out else ''

def norm_code(v):
    t = clean_text(v)
    if re.fullmatch(r'\d+\.0', t):
        t = t[:-2]
    return t

def norm_int(v):
    t = clean_text(v)
    if not t:
        return ''
    try:
        return str(int(float(t)))
    except ValueError:
        return ''

def main():
    rows = []
    for s in SOURCES:
        recs = [json.loads(l) for l in open(os.path.join(DATA, s + '.jsonl'), encoding='utf-8')]
        m = MAP[s]
        inv = {v: k for k, v in m.items()}
        out = []
        for r in recs:
            o = {'record_id': r['id']}
            for a in ATTRS:
                c = inv.get(a)
                v = r.get(c) if c else None
                if a == 'type':
                    t = clean_text(v).lower()
                    o[a] = t if t in TYPES else ''
                elif a == 'title':
                    o[a] = norm_title(v, s)
                elif a == 'authors':
                    o[a] = norm_authors(v, s)
                elif a in ('publication_year', 'referenced_works_count', 'cited_by_count'):
                    o[a] = norm_int(v)
                elif a == 'journal':
                    o[a] = clean_text(v)
                else:
                    o[a] = norm_code(v)
            out.append(o)
        df = pd.DataFrame(out, columns=['record_id'] + ATTRS)
        write_csv(df, os.path.join(SUB, 'normalization', s + '.csv'))
        for c, a in m.items():
            rows.append({'source_dataset': s, 'source_column': c, 'target_dataset': 'papers',
                         'target_column': a, 'score': 1.0})
        rows.append({'source_dataset': s, 'source_column': 'id', 'target_dataset': 'papers',
                     'target_column': 'id', 'score': 1.0})
        print(s, len(df))
    write_csv(pd.DataFrame(rows), os.path.join(SUB, 'sm_mapping.csv'))

if __name__ == '__main__':
    main()
