import ast, json, os, re, unicodedata
import pandas as pd
import ftfy
from unidecode import unidecode

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(WS, 'task/input/data')
SUB = os.path.join(WS, 'submission')
CACHE = os.path.join(WS, 'work/cache')
SOURCES = ['discogs', 'lastfm', 'musicbrainz']
ATTRS = ['name', 'artist', 'release-date', 'release-country', 'label', 'genre', 'tracks', 'duration']

COLMAP = {
    'discogs': {'rec_uid': 'id', 'title_str': 'name', 'performer': 'artist', 'pub_dt': 'release-date',
                'origin_loc': 'release-country', 'duration': 'duration', 'imprint': 'label',
                'category': 'genre', 'tracks_track-name': 'tracks'},
    'lastfm': {'item_code': 'id', 'album_title': 'name', 'band': 'artist', 'album_length': 'duration',
               'tracks_track-name': 'tracks'},
    'musicbrainz': {'Attribute_1': 'id', 'Attribute_2': 'name', 'Attribute_3': 'artist',
                    'Attribute_4': 'release-date', 'Attribute_5': 'release-country',
                    'Attribute_6': 'duration', 'Attribute_9': 'tracks'},
}


def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path + '.tmp', index=False)
    os.replace(path + '.tmp', path)


def load_raw(src):
    return pd.read_csv(os.path.join(DATA, src + '.csv'), dtype=str, keep_default_na=False)


def fix(s):
    s = ftfy.fix_text(s or '')
    return re.sub(r'\s+', ' ', s).strip()


def parse_list(s):
    if not s:
        return []
    try:
        v = ast.literal_eval(s)
        if isinstance(v, (list, tuple)):
            return [fix(str(x)) for x in v if str(x).strip()]
    except Exception:
        pass
    return [fix(s)]


def key(s):
    """Loose comparison key: ascii, lowercase, alphanumeric tokens."""
    s = unidecode(ftfy.fix_text(s or '')).lower().replace('&', ' and ')
    return ' '.join(re.findall(r'[a-z0-9]+', s))


def tokens(s):
    return key(s).split()
