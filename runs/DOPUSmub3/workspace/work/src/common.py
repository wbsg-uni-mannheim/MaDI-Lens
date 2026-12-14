import json, re, unicodedata
import pandas as pd
from normalize import CACHE, SUB, write_csv

SOURCES = ['discogs', 'lastfm', 'musicbrainz']
PAIRS = [('discogs', 'musicbrainz'), ('discogs', 'lastfm'), ('lastfm', 'musicbrainz')]


def simp(s):
    s = unicodedata.normalize('NFKD', s.lower())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    s = s.replace('&', ' and ')
    s = re.sub(r"[’'`]", '', s)
    s = re.sub(r'[^\w]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


def load():
    out = {}
    for s in SOURCES:
        d = pd.read_pickle(f'{CACHE}/norm_{s}.pkl').reset_index(drop=True)
        d['src'] = s
        d['tlist'] = [json.loads(t) if t else [] for t in d.tracks]
        d['n_s'] = d.name.map(simp)
        d['a_s'] = d.artist.map(simp)
        d['a_parts'] = [[simp(p) for p in a.split('|')] if '|' in a else [] for a in d.artist]
        d['t_s'] = [[simp(x) for x in t] for t in d.tlist]
        out[s] = d
    return out
