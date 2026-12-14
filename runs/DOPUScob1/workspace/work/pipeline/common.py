import os, re, json, ast, unicodedata
import numpy as np, pandas as pd

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DATA = os.path.join(ROOT, 'task/input/data')
SM = os.path.join(ROOT, 'task/input/schemamatching')
SUB = os.path.join(ROOT, 'submission')
CACHE = os.path.join(ROOT, 'work/cache')
ATTRS = ['name', 'founded', 'country', 'city', 'industry', 'assets', 'revenue', 'keypeople']
SOURCES = ['dbpedia', 'forbes', 'fullcontact']
IDCOL = {'dbpedia': 'entity_uri', 'forbes': 'forbes_url', 'fullcontact': 'Attribute_1'}


def load(src):
    return pd.read_csv(os.path.join(DATA, src + '.csv'), dtype=str, keep_default_na=False)


def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path + '.tmp', index=False)
    os.replace(path + '.tmp', path)


def ascii_fold(s):
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode()


_emb = None
def emb(texts):
    """Cached text-embedding-3-large vectors (L2 normalized)."""
    global _emb
    if _emb is None:
        E = np.load(os.path.join(CACHE, 'emb.npy'))
        E /= np.linalg.norm(E, axis=1, keepdims=True)
        T = json.load(open(os.path.join(CACHE, 'emb_texts.json')))
        _emb = (E, {t: i for i, t in enumerate(T)})
    E, ix = _emb
    return E[[ix[t] for t in texts]]


LEGAL = r'(inc|incorporated|corp|corporation|co|company|ltd|limited|plc|llc|l l c|lp|llp|sa|s a|ag|nv|n v|se|spa|s p a|ab|asa|as|a s|oyj|oy|bhd|berhad|gmbh|sarl|sas|bv|kk|k k|tbk|pt|pjsc|ojsc|jsc|oao|pao|sab de cv|sab|de cv|cv|nl|pty|holdings?|group)'


def strip_legal(name):
    """Remove trailing legal-form suffixes (and '(DEL)' style tags) from a company name."""
    s = name.strip()
    s = re.sub(r'\s*\((?:DEL|DE|The)\)\s*$', '', s, flags=re.I)
    for _ in range(3):
        s2 = re.sub(r'[,\s]+(Inc|Incorporated|Corp|Corporation|Co|Cos|Company|Ltd|Limited|Plc|PLC|LLC|L\.L\.C|LP|LLP|S\.?A|AG|N\.?V|SE|S\.?p\.?A|AB|ASA|Oyj|Bhd|Berhad|GmbH|SARL|SAS|B\.?V|K\.?K|Tbk|PJSC|OJSC|JSC|SAB de CV|S\.A\.B\. de C\.V|Pty)\.?$', '', s, flags=re.I)
        s2 = re.sub(r'[,\s]+(&|and)\s*$', '', s2)
        if s2 == s or not s2:
            break
        s = s2
    return s.strip(' ,')


def key(name):
    """Aggressive matching key: ascii, lowercase, no punctuation, no legal forms."""
    s = ascii_fold(name).lower().replace('&', ' and ')
    s = re.sub(r'\([^)]*\)', ' ', s)
    s = re.sub(r"[`'’]", '', s)
    s = re.sub(r'[^a-z0-9]+', ' ', s)
    s = re.sub(r'\b' + LEGAL + r'\b', ' ', s)
    s = re.sub(r'\bthe\b', ' ', s)
    return ' '.join(s.split())


def parse_list(v):
    v = (v or '').strip()
    if not v:
        return []
    if v.startswith('['):
        try:
            return [str(x).strip() for x in ast.literal_eval(v) if str(x).strip()]
        except Exception:
            pass
    return [v]
