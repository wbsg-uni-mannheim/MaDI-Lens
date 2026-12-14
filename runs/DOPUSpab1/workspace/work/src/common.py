import os, re, json, unicodedata
import pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DATA = os.path.join(ROOT, 'task', 'input', 'data')
SUB = os.path.join(ROOT, 'submission')
CACHE = os.path.join(ROOT, 'work', 'cache')
SOURCES = ['crossref', 'dblp', 'open_alex']
ATTRS = ['type', 'title', 'authors', 'publication_year', 'journal', 'volume', 'issue',
         'first_page', 'last_page', 'referenced_works_count', 'cited_by_count']

def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)

def fold(t):
    if not isinstance(t, str):
        return ''
    t = unicodedata.normalize('NFKD', t)
    t = ''.join(c for c in t if not unicodedata.combining(c))
    return t.lower()

def title_key(t):
    return re.sub(r'[^a-z0-9]+', '', fold(t))

def tokens(t):
    return re.findall(r'[a-z0-9]+', fold(t))

def load_norm():
    out = {}
    for s in SOURCES:
        df = pd.read_csv(os.path.join(SUB, 'normalization', s + '.csv'), dtype=str, keep_default_na=False)
        df['source'] = s
        out[s] = df
    return out
