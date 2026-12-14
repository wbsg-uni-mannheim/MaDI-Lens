#!/usr/bin/env python
"""Games integration pipeline: normalization -> blocking -> matching -> clustering -> fusion."""
import csv, json, os, re, sys, difflib, unicodedata
from collections import Counter, defaultdict

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(WS, 'work')
DATA = os.path.join(WS, 'task', 'input', 'data')
SCHEMA = os.path.join(WS, 'task', 'input', 'schemamatching')
SUB = os.path.join(WS, 'submission')

TARGET_ATTRS = ['id', 'name', 'releaseYear', 'developer', 'genres', 'publisher',
                'platform', 'criticScore', 'userScore', 'ESRB', 'series']

# ---------------------------------------------------------------- helpers
def norm_str(s):
    s = unicodedata.normalize('NFKD', s or '')
    s = s.replace('&', ' and ').replace('+', ' plus ')
    s = re.sub(r'\(.*?\)', ' ', s)
    s = re.sub(r"[^a-z0-9]+", " ", s.lower())
    return re.sub(r'\s+', ' ', s).strip()

ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7',
         'viii': '8', 'ix': '9', 'xi': '11', 'xii': '12', 'xiii': '13',
         'xiv': '14', 'xv': '15', 'xvi': '16', 'xvii': '17', 'xviii': '18',
         'xix': '19', 'xx': '20'}

STOP = {'the', 'a', 'an', 'of', 'and', 'game', 'games', 'videogame', 'video',
        'edition', 'new'}

def title_tokens(s):
    toks = []
    for t in norm_str(s).split():
        if t in ROMAN:
            t = ROMAN[t]
        if t in STOP or len(t) == 0:
            continue
        toks.append(t)
    return toks

def clean_name(s):
    s = re.sub(r'\((?:19|20)\d\d[^)]*\)', ' ', s or '')
    s = re.sub(r'\(video game[^)]*\)', ' ', s, flags=re.I)
    s = re.sub(r'\(game\)', ' ', s, flags=re.I)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def clean_company(s):
    s = re.sub(r'\((?:company|video game (?:developer|publisher|company)|developer|publisher|studios?)\)',
               '', s or '', flags=re.I)
    s = re.sub(r'\s+', ' ', s).strip()
    return s

def fmt_int(v):
    try:
        f = float(v)
        if f == int(f):
            return str(int(f))
    except (ValueError, TypeError):
        pass
    return str(v)

def fmt_float(v):
    try:
        f = float(v)
        return ('%.1f' % f)
    except (ValueError, TypeError):
        return ''

# ---------------------------------------------------------------- platform
PLATFORM_MAP = {
    # PC
    'microsoft windows': 'Windows PC', 'windows': 'Windows PC', 'pc': 'Windows PC',
    'personal computer': 'Windows PC', 'ibm pc': 'Windows PC',
    'ibm pc compatible': 'Windows PC', 'ibm personal computer': 'Windows PC',
    'windows pc': 'Windows PC', 'steam service': 'Windows PC',
    'steam': 'Windows PC', 'games for windows live': 'Windows PC',
    'microsoft windows 95': 'Windows PC', 'windows 95': 'Windows PC',
    'windows 98': 'Windows PC', 'windows 2000': 'Windows PC', 'windows xp': 'Windows PC',
    'microsoft windows xp': 'Windows PC', 'windows vista': 'Windows PC',
    'windows 7': 'Windows PC', 'windows 8': 'Windows PC', 'windows 10': 'Windows PC',
    'windows 3 1': 'Windows PC', 'windows 3 x': 'Windows PC', 'windows 9x': 'Windows PC',
    'windows store': 'Windows PC', 'cross platform': 'Windows PC',
    # Mac
    'macos': 'macOS', 'os x': 'macOS', 'mac os x': 'macOS', 'mac os': 'macOS',
    'mac': 'macOS', 'macintosh': 'macOS', 'apple macintosh': 'macOS', 'apple mac': 'macOS',
    'classic mac os': 'macOS', 'mac os 9': 'macOS', 'mac os 8': 'macOS',
    'macintosh operating systems': 'macOS', 'os x': 'macOS',
    'mac steam': 'Mac (Steam)',
    'linux': 'Linux / SteamOS', 'linux steamos': 'Linux / SteamOS', 'steamos': 'Linux / SteamOS',
    # mobile
    'ios': 'iOS (iPhone)', 'ios apple': 'iOS (iPhone)', 'iphone': 'iOS (iPhone)',
    'iphone os': 'iOS (iPhone)', 'apple iphone': 'iOS (iPhone)', 'ipad': 'iPadOS (iPad)',
    'ipados': 'iPadOS (iPad)', 'ipad 2': 'iPadOS (iPad)', 'apple tv': 'Apple TV',
    'android': 'Android', 'android operating system': 'Android', 'android os': 'Android',
    'android google play': 'Android (Google Play)',
    'windows phone': 'Windows Phone', 'blackberry': 'BlackBerry', 'symbian': 'Symbian',
    'java platform micro edition': 'Java ME', 'java me': 'Java ME', 'j2me': 'Java ME',
    'mobile phone': 'Mobile phone', 'mobile phones': 'Mobile phone', 'mobile game': 'Mobile game',
    'mobile games': 'Mobile game', 'fire os': 'Fire OS', 'kindle fire': 'Fire OS',
    # PlayStation
    'playstation': 'PlayStation', 'sony playstation': 'PlayStation', 'playstation 1': 'PlayStation',
    'ps': 'PlayStation', 'ps1': 'PlayStation',
    'ps2': 'PlayStation 2', 'playstation 2': 'PlayStation 2',
    'ps3': 'PlayStation 3', 'playstation 3': 'PlayStation 3',
    'ps4': 'PlayStation 4', 'playstation 4': 'PlayStation 4',
    'playstation 4 pro': 'PlayStation 4 Pro', 'ps4 pro': 'PlayStation 4 Pro',
    'playstation 5': 'PlayStation 5', 'ps5': 'PlayStation 5',
    'playstation portable': 'PlayStation Portable (PSP)', 'psp': 'PlayStation Portable (PSP)',
    'playstation potable': 'PlayStation Portable (PSP)',
    'playstation vita': 'PlayStation Vita', 'ps vita': 'PlayStation Vita',
    'playstation vita': 'PlayStation Vita', 'psv': 'PlayStation Vita',
    'playstation network': 'PlayStation Network',
    'playstation vr': 'PlayStation VR', 'playstation vr2': 'PlayStation VR2',
    # Xbox
    'xbox': 'Xbox', 'xbox 360': 'Xbox 360', 'xbox one': 'Xbox One',
    'xbox series x': 'Xbox Series X', 'xbox series x s': 'Xbox Series X',
    'xbox series x and series s': 'Xbox Series X', 'xbox series': 'Xbox Series X',
    'xone': 'Xbox One', 'xbox live arcade': 'Xbox Live Arcade', 'xbox live': 'Xbox Live',
    # Nintendo
    'switch': 'Nintendo Switch', 'nintendo switch': 'Nintendo Switch',
    'wii': 'Wii', 'wii u': 'Wii U', 'wiiu': 'Wii U', 'wiiware': 'Wii',
    'gamecube': 'Nintendo GameCube', 'nintendo gamecube': 'Nintendo GameCube', 'ngc': 'Nintendo GameCube',
    'nintendo 64': 'Nintendo 64', 'n64': 'Nintendo 64',
    'nintendo entertainment system': 'Nintendo Entertainment System (NES)',
    'famicom': 'Nintendo Entertainment System (NES)',
    'family computer': 'Nintendo Entertainment System (NES)',
    'famicom nintendo entertainment system': 'Nintendo Entertainment System (NES)',
    'super nintendo': 'Super Nintendo (SNES)', 'snes': 'Super Nintendo (SNES)',
    'super famicom': 'Super Nintendo (SNES)',
    'ds': 'Nintendo DS', 'nintendo ds': 'Nintendo DS',
    'dsi': 'Nintendo DSi', '3ds': 'Nintendo 3DS', 'nintendo 3ds': 'Nintendo 3DS',
    'new 3ds': 'New Nintendo 3DS', 'nintendo 2ds': 'Nintendo 2DS',
    'game boy': 'Game Boy', 'game boy color': 'Game Boy Color',
    'game boy advance': 'Game Boy Advance', 'gba': 'Game Boy Advance',
    'virtual boy': 'Virtual Boy',
    # Sega
    'sega saturn': 'Sega Saturn', 'saturn': 'Sega Saturn',
    'dreamcast': 'Sega Dreamcast', 'sega dreamcast': 'Sega Dreamcast', 'dc': 'Sega Dreamcast',
    'master system': 'Sega Master System', 'sega master system': 'Sega Master System',
    'sega genesis': 'Sega Genesis / Mega Drive', 'mega drive': 'Sega Genesis / Mega Drive',
    'sega mega drive': 'Sega Genesis / Mega Drive', 'mega drive genesis': 'Sega Genesis / Mega Drive',
    'sega megadrive': 'Sega Genesis / Mega Drive',
    'sega mega drive genesis': 'Sega Genesis / Mega Drive',
    'game gear': 'Sega Game Gear', 'sega game gear': 'Sega Game Gear',
    'sega cd': 'Sega CD', 'sega mega cd': 'Sega CD', 'mega cd': 'Sega CD',
    '32x': 'Sega 32X', 'sega 32x': 'Sega 32X',
    # Atari / arcade / others
    'atari 2600': 'Atari 2600', 'atari 5200': 'Atari 5200', 'atari 7800': 'Atari 7800',
    'atari jaguar': 'Atari Jaguar', 'arcade game': 'Arcade Cabinet',
    'arcade video game': 'Arcade Cabinet', 'arcade': 'Arcade Cabinet',
    'arcade cabinet': 'Arcade Cabinet',
    'oculus rift': 'Oculus Rift', 'oculus rift s': 'Oculus Rift S',
    'oculus quest': 'Oculus Quest', 'oculus quest 2': 'Oculus Quest 2',
    'meta quest 2': 'Oculus Quest 2', 'valve index': 'Valve Index', 'htc vive': 'HTC Vive',
    'google stadia': 'Google Stadia', 'stadia': 'Google Stadia',
    'amazon luna': 'Amazon Luna', 'nvidia shield tv': 'NVIDIA GeForce NOW',
    'neo geo mvs': 'Neo Geo MVS',
}

def norm_platform(raw):
    s = (raw or '').strip()
    if not s:
        return ''
    key = norm_str(s)
    if key in PLATFORM_MAP:
        return PLATFORM_MAP[key]
    # cleanup common wiki qualifiers
    s2 = re.sub(r'\s*\((?:operating system|OS|Apple|console|system|computer|device|service|company)\)\s*$',
                '', s, flags=re.I).strip()
    return s2

# ---------------------------------------------------------------- ESRB
ESRB_MAP = {'k-a': 'E', 'ka': 'E', 'e': 'E', 'everyone': 'E', 'e10+': 'E10+',
            'e10': 'E10+', 't': 'T', 'teen': 'T', 'm': 'M', 'mature': 'M',
            'ao': 'AO', 'adults only': 'AO', 'rp': 'RP', 'rating pending': 'RP'}

def norm_esrb(raw):
    s = (raw or '').strip()
    if not s:
        return ''
    return ESRB_MAP.get(s, ESRB_MAP.get(s.lower(), '')) or s

# ---------------------------------------------------------------- genres
def build_genre_alias():
    aliases = {}
    def add(pat, genre):
        aliases.setdefault(pat, genre)
    rows = list(csv.DictReader(open(os.path.join(SCHEMA, 'Video_Game_Genres_Taxonomy.csv'))))
    sub_names = set()
    for r in rows:
        g, sub, ssub = r['Genre Name'], r['Subgenre Name'], r['Sub-Subgenre Name']
        sub_names.add((g, sub))
        add(norm_str(sub), g)
        add(norm_str(ssub), g)
    add(norm_str('Action'), 'Action')
    add(norm_str('Adventure'), 'Adventure')
    add(norm_str('Horror'), 'Horror')
    add(norm_str('Puzzle'), 'Puzzle')
    add(norm_str('Racing'), 'Racing')
    add(norm_str('Simulation'), 'Simulation')
    add(norm_str('Sports'), 'Sports')
    add(norm_str('Strategy'), 'Strategy')
    add(norm_str('Educational'), 'Educational')
    add(norm_str('Action-Adventure'), 'Action-Adventure')
    add(norm_str('Card & Board'), 'Card & Board')
    add(norm_str('Party / Social'), 'Party / Social')
    add(norm_str('Rhythm / Music'), 'Rhythm / Music')
    add(norm_str('Role-Playing Game (RPG)'), 'Role-Playing Game (RPG)')
    # manual synonyms
    man = [
        ('action adventure', 'Action-Adventure'), ('open world', 'Action-Adventure'),
        ('sandbox', 'Action-Adventure'), ('crime sandbox', 'Action-Adventure'),
        ('action', 'Action'), ('shooter', 'Action'), ('first person shooter', 'Action'),
        ('third person shooter', 'Action'), ('fps', 'Action'), ('shmup', 'Action'),
        ('shoot em up', 'Action'), ('light gun', 'Action'), ('platformer', 'Action'),
        ('platform game', 'Action'), ('platform', 'Action'), ('metroidvania', 'Action'),
        ('beat em up', 'Action'), ('brawler', 'Action'), ('hack and slash', 'Action'),
        ('fighting', 'Action'), ('wrestling', 'Action'), ('stealth', 'Action'),
        ('battle royale', 'Action'), ('endless runner', 'Action'), ('survival', 'Action'),
        ('role playing', 'Role-Playing Game (RPG)'), ('role playing game', 'Role-Playing Game (RPG)'),
        ('rpg', 'Role-Playing Game (RPG)'), ('action rpg', 'Role-Playing Game (RPG)'),
        ('jrpg', 'Role-Playing Game (RPG)'), ('wrpg', 'Role-Playing Game (RPG)'),
        ('mmorpg', 'Role-Playing Game (RPG)'), ('mmo', 'Role-Playing Game (RPG)'),
        ('roguelike', 'Role-Playing Game (RPG)'), ('roguelite', 'Role-Playing Game (RPG)'),
        ('dungeon crawler', 'Role-Playing Game (RPG)'), ('monster hunter', 'Role-Playing Game (RPG)'),
        ('souls like', 'Role-Playing Game (RPG)'), ('tactical rpg', 'Role-Playing Game (RPG)'),
        ('strategy rpg', 'Role-Playing Game (RPG)'), ('turn based rpg', 'Role-Playing Game (RPG)'),
        ('crpg', 'Role-Playing Game (RPG)'), ('monster collecting', 'Role-Playing Game (RPG)'),
        ('adventure', 'Adventure'), ('point and click', 'Adventure'),
        ('visual novel', 'Adventure'), ('text adventure', 'Adventure'),
        ('graphic adventure', 'Adventure'), ('interactive fiction', 'Adventure'),
        ('mystery', 'Adventure'), ('walking simulator', 'Adventure'),
        ('horror', 'Horror'), ('survival horror', 'Horror'), ('jump scare', 'Horror'),
        ('psychological horror', 'Horror'), ('zombie', 'Horror'),
        ('puzzle', 'Puzzle'), ('trivia', 'Puzzle'), ('quiz', 'Puzzle'), ('word', 'Puzzle'),
        ('maze', 'Puzzle'), ('match 3', 'Puzzle'), ('sokoban', 'Puzzle'),
        ('board game', 'Card & Board'), ('card', 'Card & Board'), ('cards', 'Card & Board'),
        ('casino', 'Card & Board'), ('gambling', 'Card & Board'), ('chess', 'Card & Board'),
        ('mahjong', 'Card & Board'), ('poker', 'Card & Board'), ('solitaire', 'Card & Board'),
        ('pinball', 'Arcade Cabinet'),
        ('educational', 'Educational'), ('edutainment', 'Educational'),
        ('party', 'Party / Social'), ('minigame', 'Party / Social'),
        ('mini game', 'Party / Social'), ('social deduction', 'Party / Social'),
        ('trivia party', 'Party / Social'),
        ('rhythm', 'Rhythm / Music'), ('music', 'Rhythm / Music'), ('dance', 'Rhythm / Music'),
        ('karaoke', 'Rhythm / Music'), ('dj', 'Rhythm / Music'),
        ('racing', 'Racing'), ('kart', 'Racing'), ('rally', 'Racing'), ('driving', 'Racing'),
        ('motocross', 'Racing'), ('vehicle combat', 'Racing'),
        ('simulation', 'Simulation'), ('simulator', 'Simulation'), ('sim', 'Simulation'),
        ('flight', 'Simulation'), ('tycoon', 'Simulation'), ('city building', 'Simulation'),
        ('city builder', 'Simulation'), ('life simulation', 'Simulation'),
        ('farming', 'Simulation'), ('construction', 'Simulation'),
        ('management', 'Simulation'), ('god game', 'Simulation'), ('business', 'Simulation'),
        ('virtual pet', 'Simulation'), ('train', 'Simulation'),
        ('sports', 'Sports'), ('football', 'Sports'), ('soccer', 'Sports'),
        ('american football', 'Sports'), ('basketball', 'Sports'), ('baseball', 'Sports'),
        ('golf', 'Sports'), ('hockey', 'Sports'), ('tennis', 'Sports'),
        ('volleyball', 'Sports'), ('bowling', 'Sports'), ('cricket', 'Sports'),
        ('boxing', 'Sports'), ('mma', 'Sports'), ('ufc', 'Sports'),
        ('skateboarding', 'Sports'), ('snowboarding', 'Sports'), ('skiing', 'Sports'),
        ('surfing', 'Sports'), ('sports management', 'Sports'),
        ('extreme sports', 'Sports'), ('combat sports', 'Sports'),
        ('traditional sports', 'Sports'),
        ('strategy', 'Strategy'), ('real time strategy', 'Strategy'), ('rts', 'Strategy'),
        ('turn based strategy', 'Strategy'), ('tbs', 'Strategy'), ('tactics', 'Strategy'),
        ('tower defense', 'Strategy'), ('moba', 'Strategy'), ('4x', 'Strategy'),
        ('wargame', 'Strategy'), ('war game', 'Strategy'), ('grand strategy', 'Strategy'),
        ('artillery', 'Strategy'), ('real time tactics', 'Strategy'),
        ('auto battler', 'Strategy'),
        ('console style rpg', 'Role-Playing Game (RPG)'),
        ('japanese style', 'Role-Playing Game (RPG)'),
        ('western style', 'Role-Playing Game (RPG)'),
        ('massively multiplayer', 'Role-Playing Game (RPG)'),
        ('massively multiplayer online', 'Role-Playing Game (RPG)'),
        ('vehicular combat', 'Action'), ('vehicular combat game', 'Action'),
        ('automobile', 'Racing'), ('gt street', 'Racing'), ('street racing', 'Racing'),
        ('olympic sports', 'Sports'), ('olympic', 'Sports'), ('athletics', 'Sports'),
        ('individual', 'Sports'), ('team', 'Sports'), ('ice hockey', 'Sports'),
        ('bmx', 'Sports'), (' Motocross', 'Sports'), ('motocross', 'Sports'),
        ('virtual life', 'Simulation'), ('virtual life game', 'Simulation'),
        ('virtual pet', 'Simulation'), ('pet', 'Simulation'),
        ('eroge', 'Adventure'), ('dating', 'Simulation'), ('otome', 'Adventure'),
        ('bishoujo', 'Adventure'), ('idol', 'Rhythm / Music'),
        ('compilation', 'Party / Social'), ('minigame collection', 'Party / Social'),
        ('music creation', 'Rhythm / Music'), ('instrument', 'Rhythm / Music'),
        ('life sim', 'Simulation'), ('business sim', 'Simulation'),
        ('space flight', 'Simulation'), ('space sim', 'Simulation'),
        ('shooter game', 'Action'), ('run and gun', 'Action'), ('gun', 'Action'),
        ('rail shooter', 'Action'), ('light gun shooter', 'Action'),
        ('twin stick', 'Action'), ('vertical', 'Action'), ('horizontal', 'Action'),
        ('scrolling shooter', 'Action'), ('isometric', 'Action'), ('action game', 'Action'),
        ('adventure game', 'Adventure'), ('interactive movie', 'Adventure'),
        ('battle royale', 'Action'), ('survival game', 'Action'),
        ('exergame', 'Sports'), ('fitness', 'Sports'), ('sports game', 'Sports'),
        ('fighting game', 'Action'), ('racing game', 'Racing'), ('racing simulator', 'Racing'),
        ('card game', 'Card & Board'), ('board game', 'Card & Board'),
        ('puzzle game', 'Puzzle'), ('puzzle video game', 'Puzzle'), ('breakout clone', 'Puzzle'),
        ('strategy video game', 'Strategy'), ('strategy game', 'Strategy'),
        ('real time tactics', 'Strategy'), ('artillery game', 'Strategy'),
        ('simulation video game', 'Simulation'), ('construction', 'Simulation'),
        ('management game', 'Simulation'), ('god game', 'Simulation'),
        ('educational video game', 'Educational'), ('edutainment', 'Educational'),
        ('role playing video game', 'Role-Playing Game (RPG)'),
        ('tactical role playing game', 'Role-Playing Game (RPG)'),
        ('action role playing game', 'Role-Playing Game (RPG)'),
        ('sports video game', 'Sports'), ('platform game', 'Action'),
        ('beat em up game', 'Action'), ('stealth game', 'Action'),
        ('horror game', 'Horror'), ('survival horror game', 'Horror'),
        ('rhythm game', 'Rhythm / Music'), ('music video game', 'Rhythm / Music'),
        ('party game', 'Party / Social'), ('casual game', 'Puzzle'),
        ('open world', 'Action-Adventure'), ('sandbox game', 'Action-Adventure'),
        ('graphic adventure game', 'Adventure'), ('adventure video game', 'Adventure'),
        ('text based', 'Adventure'), ('interactive fiction', 'Adventure'),
    ]
    for pat, g in man:
        add(pat, g)
    return sorted(aliases.items(), key=lambda kv: -len(kv[0]))

GENRE_ALIASES = build_genre_alias()

def norm_genres(raw, split_re=None):
    """Return set of taxonomy genre names for a raw genre string/list."""
    if raw is None:
        return []
    if split_re:
        parts = [p for p in re.split(split_re, raw) if p.strip()]
    else:
        parts = [raw]
    out = []
    for p in parts:
        key = norm_str(p)
        if not key:
            continue
        matched = False
        for pat, g in GENRE_ALIASES:
            if pat == key or (len(pat) > 4 and (pat in key or key in pat)):
                if g not in out:
                    out.append(g)
                matched = True
                break
        if not matched:
            cleaned = clean_name(p).strip()
            low = cleaned.lower()
            if cleaned and low not in ('general', 'misc', 'miscellaneous', 'modern',
                                       'alternative', 'linear', 'abstract', 'fantasy',
                                       'science fiction', 'sci fi', 'horror theme',
                                       'military', 'historical', 'contemporary',
                                       'anime', 'retro', 'adult', 'comedy', 'crime',
                                       'hentai', 'video game', 'game', 'arcade',
                                       'downloadable', 'dlc', '2d', '3d', 'arcade game',
                                       'arcade video game', 'video arcade'):
                if cleaned not in out:
                    out.append(cleaned)
    return out

# ---------------------------------------------------------------- load sources
def load_sources():
    sources = {}
    spec = {
        'dbpedia': dict(id='wiki_ref', name='title', year='launch_yr', dev='studio',
                        plat='system', genre='genre', pub=None, cs=None, us=None,
                        esrb=None, series='franchise', gsplit=None),
        'metacritic': dict(id='mc_id', name='game_title', year='year_published', dev='made_by',
                           plat='console', genre='genres', pub=None, cs='press_rating',
                           us='player_rating', esrb='age_rating', series=None,
                           gsplit=r'\s*,\s*'),
        'sales': dict(id='rec_id', name='prod_title', year='launch_dt', dev='studio',
                      plat='hw', genre='genre', pub='dist', cs='press_score',
                      us='comm_rating', esrb='age_classification', series=None,
                      gsplit=None),
    }
    for src, m in spec.items():
        rows = list(csv.DictReader(open(os.path.join(DATA, src + '.csv'))))
        recs = []
        for r in rows:
            year = (r[m['year']] or '').strip()
            ym = re.match(r'^((?:19|20)\d\d)', year)
            year = ym.group(1) if ym else ''
            rec = {
                'rid': r[m['id']],
                'name': clean_name(r[m['name']] or ''),
                'name_raw': r[m['name']] or '',
                'year': year,
                'dev': clean_company(r[m['dev']] or ''),
                'plat_raw': (r[m['plat']] or '').strip(),
                'plat': norm_platform(r[m['plat']]),
                'genres': norm_genres(r[m['genre']], m['gsplit']),
                'pub': clean_company(r[m['pub']] or '') if m['pub'] else '',
                'cs': fmt_int(r[m['cs']]) if m['cs'] and r[m['cs']].strip() else '',
                'us': fmt_float(r[m['us']]) if m['us'] and r[m['us']].strip() else '',
                'esrb': norm_esrb(r[m['esrb']]) if m['esrb'] else '',
                'series': clean_name(r[m['series']]) if m['series'] else '',
                'src': src,
            }
            rec['toks'] = set(title_tokens(rec['name_raw']))
            recs.append(rec)
        sources[src] = recs
    return sources

# ---------------------------------------------------------------- stage outputs
def write_sm_mapping():
    rows = [
        # dbpedia
        ('dbpedia', 'wiki_ref', 'games', 'id', 1.0),
        ('dbpedia', 'title', 'games', 'name', 1.0),
        ('dbpedia', 'launch_yr', 'games', 'releaseYear', 0.95),
        ('dbpedia', 'studio', 'games', 'developer', 0.9),
        ('dbpedia', 'system', 'games', 'platform', 0.95),
        ('dbpedia', 'genre', 'games', 'genres', 0.9),
        ('dbpedia', 'franchise', 'games', 'series', 0.9),
        # metacritic
        ('metacritic', 'mc_id', 'games', 'id', 1.0),
        ('metacritic', 'game_title', 'games', 'name', 1.0),
        ('metacritic', 'year_published', 'games', 'releaseYear', 1.0),
        ('metacritic', 'made_by', 'games', 'developer', 1.0),
        ('metacritic', 'console', 'games', 'platform', 1.0),
        ('metacritic', 'genres', 'games', 'genres', 1.0),
        ('metacritic', 'press_rating', 'games', 'criticScore', 1.0),
        ('metacritic', 'player_rating', 'games', 'userScore', 1.0),
        ('metacritic', 'age_rating', 'games', 'ESRB', 1.0),
        # sales
        ('sales', 'rec_id', 'games', 'id', 1.0),
        ('sales', 'prod_title', 'games', 'name', 1.0),
        ('sales', 'launch_dt', 'games', 'releaseYear', 1.0),
        ('sales', 'studio', 'games', 'developer', 1.0),
        ('sales', 'dist', 'games', 'publisher', 1.0),
        ('sales', 'hw', 'games', 'platform', 1.0),
        ('sales', 'genre', 'games', 'genres', 1.0),
        ('sales', 'press_score', 'games', 'criticScore', 1.0),
        ('sales', 'comm_rating', 'games', 'userScore', 1.0),
        ('sales', 'age_classification', 'games', 'ESRB', 1.0),
    ]
    path = os.path.join(SUB, 'sm_mapping.csv.tmp')
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'])
        w.writerows(rows)
    os.rename(path, os.path.join(SUB, 'sm_mapping.csv'))

def write_normalization(sources):
    os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)
    for src, recs in sources.items():
        path = os.path.join(SUB, 'normalization', src + '.csv.tmp')
        with open(path, 'w', newline='') as f:
            w = csv.writer(f)
            w.writerow(['record_id'] + TARGET_ATTRS)
            for r in recs:
                w.writerow([r['rid'], r['rid'], r['name'],
                            r['year'] + '-01-01' if r['year'] else '',
                            r['dev'], json.dumps(r['genres']), r['pub'], r['plat'],
                            r['cs'], r['us'], r['esrb'], r['series']])
        os.rename(path, os.path.join(SUB, 'normalization', src + '.csv'))

# ---------------------------------------------------------------- blocking
def gen_candidates(sources):
    all_recs = [r for recs in sources.values() for r in recs]
    by_key = defaultdict(list)
    for i, r in enumerate(all_recs):
        toks = [t for t in r['toks'] if t not in STOP]
        plat = r['plat'] or ''
        for t in toks:
            by_key[(plat, t)].append(i)
        tt = sorted(toks)[:2]
        if tt:
            by_key[(plat, '#'.join(tt))].append(i)
        # exact full title key
        full = ' '.join(sorted(r['toks']))
        if full:
            by_key[(plat, '@' + full)].append(i)
        # title prefix key: catches short-name variants (Zombi vs ZombiU)
        pre = norm_str(r['name_raw'])[:4]
        if len(pre) >= 3:
            by_key[(plat, '$' + pre)].append(i)
    pairs = set()
    big = 0
    for k, idxs in by_key.items():
        if len(idxs) > 400:
            big += 1
            continue
        idxs = sorted(set(idxs))
        for a in range(len(idxs)):
            for b in range(a + 1, len(idxs)):
                pairs.add((idxs[a], idxs[b]))
    print(f'blocking keys={len(by_key)} skipped_big={big} pairs={len(pairs)}', file=sys.stderr)
    return all_recs, sorted(pairs)

# ---------------------------------------------------------------- scoring
def pair_features(r1, r2):
    toks1, toks2 = r1['toks'], r2['toks']
    if not toks1 or not toks2:
        jac = 0.0
    else:
        jac = len(toks1 & toks2) / len(toks1 | toks2)
    n1, n2 = norm_str(r1['name_raw']), norm_str(r2['name_raw'])
    seq = difflib.SequenceMatcher(None, n1, n2).ratio() if n1 and n2 else 0.0
    plat_eq = 1.0 if (r1['plat'] and r2['plat'] and r1['plat'] == r2['plat']) else 0.0
    if r1['year'] and r2['year']:
        ydiff = abs(int(r1['year']) - int(r2['year']))
    else:
        ydiff = -1
    dev1, dev2 = norm_str(r1['dev']), norm_str(r2['dev'])
    dev_sim = difflib.SequenceMatcher(None, dev1, dev2).ratio() if dev1 and dev2 else 0.0
    score = 0.45 * jac + 0.25 * seq + 0.15 * plat_eq + 0.15 * dev_sim
    if ydiff >= 0:
        if ydiff == 0:
            score += 0.05
        elif ydiff > 1:
            score *= 0.6
    return jac, seq, plat_eq, ydiff, dev_sim, min(score, 1.0)


YEAR_RE = re.compile(r'^(18|19|20)\d\d$')

def featurize(r1, r2):
    """Feature vector for a candidate pair (order = FEATNAMES)."""
    import difflib as _d
    t1, t2 = r1['toks'], r2['toks']
    jac = len(t1 & t2) / len(t1 | t2) if t1 and t2 else 0.0
    n1, n2 = norm_str(r1['name_raw']), norm_str(r2['name_raw'])
    seq = _d.SequenceMatcher(None, n1, n2).ratio() if n1 and n2 else 0.0
    pe = 1.0 if (r1['plat'] and r2['plat'] and r1['plat'] == r2['plat']) else 0.0
    if r1['year'] and r2['year']:
        yd = abs(int(r1['year']) - int(r2['year']))
        ymiss = 0.0
    else:
        yd, ymiss = 0.0, 1.0
    d1, d2 = norm_str(r1['dev']), norm_str(r2['dev'])
    dsim = _d.SequenceMatcher(None, d1, d2).ratio() if d1 and d2 else 0.0
    p1, p2 = norm_str(r1['pub']), norm_str(r2['pub'])
    psim = _d.SequenceMatcher(None, p1, p2).ratio() if p1 and p2 else 0.0
    yr1 = {t for t in t1 if YEAR_RE.match(t)}
    yr2 = {t for t in t2 if YEAR_RE.match(t)}
    yconf = 1.0 if (yr1 and yr2 and yr1 != yr2) else 0.0
    sup = 1.0 if t1 > t2 else (-1.0 if t2 > t1 else 0.0)
    num1 = {t for t in t1 if t.isdigit()}
    num2 = {t for t in t2 if t.isdigit()}
    ndiff = 1.0 if (num1 != num2) else 0.0
    shared = len((t1 - num1) & (t2 - num2))
    union_nonnum = len((t1 - num1) | (t2 - num2)) or 1
    jac_nonnum = shared / union_nonnum
    esrb_eq = 1.0 if (r1['esrb'] and r2['esrb'] and r1['esrb'] == r2['esrb']) else 0.0
    g1, g2 = set(r1['genres']), set(r2['genres'])
    gjac = len(g1 & g2) / len(g1 | g2) if g1 and g2 else 0.0
    if r1['cs'] and r2['cs']:
        csd = min(abs(float(r1['cs']) - float(r2['cs'])) / 20.0, 1.0)
    else:
        csd = -1.0
    if r1['us'] and r2['us']:
        usd = min(abs(float(r1['us']) - float(r2['us'])) / 5.0, 1.0)
    else:
        usd = -1.0
    ser1, ser2 = norm_str(r1['series'] or ''), norm_str(r2['series'] or '')
    ser_eq = 1.0 if (ser1 and ser2 and (ser1 in ser2 or ser2 in ser1)) else 0.0
    return [jac, seq, pe, yd, ymiss, dsim, psim, yconf, sup, ndiff, jac_nonnum,
            shared, esrb_eq, gjac, csd, usd, ser_eq, len(t1), len(t2)]

FEATNAMES = ['jac', 'seq', 'plat_eq', 'ydiff', 'year_missing', 'dev_sim', 'pub_sim',
             'year_token_conflict', 'superset', 'num_token_diff', 'jac_nonnum',
             'shared_nonnum', 'esrb_eq', 'genre_jac', 'critic_d', 'user_d',
             'series_eq', 'n1', 'n2']

def load_matcher():
    p = os.path.join(BASE, 'matcher.pkl')
    if not os.path.exists(p):
        return None
    import pickle
    with open(p, 'rb') as f:
        return pickle.load(f)


SEQUEL_WORDS = {'1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12',
                '13', '14', '15', '16', '17', '18', '19', '20',
                'remastered', 'remake', 'hd', 'plus', 'enhanced', 'definitive',
                'goty', 'ultimate', 'gold', 'complete', 'collection', 'special',
                'deluxe', 'anniversary', 'redux', 'refrain', 'extended'}

def decide(jac, seq, plat_eq, ydiff, dev_sim, plat1='', plat2='', toks1=None, toks2=None):
    # titles differing only by (or one strictly adding) a sequel/distinguishing token
    if toks1 and toks2:
        extra1, extra2 = toks1 - toks2, toks2 - toks1
        if len(extra1) <= 1 and len(extra2) <= 1 and \
           ((extra1 | extra2) & SEQUEL_WORDS):
            return 0
    p1, p2 = bool(plat1), bool(plat2)
    if p1 and p2:
        if plat_eq == 0.0:
            return 0  # entity = game on one platform; different platforms never match
        if ydiff >= 2 and not (jac >= 0.9 and seq >= 0.9 and dev_sim >= 0.9):
            return 0
    elif p1 or p2:
        # one platform unknown: require strong title + year agreement
        if ydiff == -1 or ydiff >= 2:
            return 0
        if not (jac >= 0.75 or seq >= 0.88):
            return 0
    else:
        if ydiff == -1 or ydiff >= 2:
            return 0
        if not (jac >= 0.75 or seq >= 0.88):
            return 0
    if jac >= 0.55 or seq >= 0.85:
        return 1
    if jac >= 0.4 and dev_sim >= 0.85 and ydiff <= 1:
        return 1
    return 0

# ---------------------------------------------------------------- main
def main():
    os.makedirs(SUB, exist_ok=True)
    sources = load_sources()
    n = {s: len(r) for s, r in sources.items()}
    print('loaded', n, file=sys.stderr)
    write_sm_mapping()
    write_normalization(sources)
    all_recs, pairs = gen_candidates(sources)

    os.makedirs(os.path.join(SUB, 'blocking'), exist_ok=True)
    os.makedirs(os.path.join(SUB, 'matching'), exist_ok=True)
    cand_path = os.path.join(SUB, 'blocking', 'candidates.csv.tmp')
    with open(cand_path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2'])
        for a, b in pairs:
            w.writerow([all_recs[a]['rid'], all_recs[b]['rid']])
    os.rename(cand_path, os.path.join(SUB, 'blocking', 'candidates.csv'))

    matcher = load_matcher()
    scored = []
    feats = []
    X = None
    if matcher:
        X = [featurize(all_recs[a], all_recs[b]) for a, b in pairs]
        probs = matcher['model'].predict_proba(X)[:, 1]
        print('matcher:', matcher['kind'], 'thr', matcher['threshold'], file=sys.stderr)
    for k, (a, b) in enumerate(pairs):
        r1, r2 = all_recs[a], all_recs[b]
        jac, seq, plat_eq, ydiff, dev_sim, score = pair_features(r1, r2)
        if matcher:
            sc = float(probs[k])
            d = int(sc >= matcher['threshold'])
        else:
            sc = score
            d = decide(jac, seq, plat_eq, ydiff, dev_sim, r1['plat'], r2['plat'],
                       toks1=r1['toks'], toks2=r2['toks'])
        # hard constraints: different non-empty platforms are different entities
        if r1['plat'] and r2['plat'] and r1['plat'] != r2['plat']:
            d = 0
        scored.append((a, b, round(sc, 4), d))
        feats.append((a, b, jac, seq, plat_eq, ydiff, dev_sim, d))
    sp_path = os.path.join(SUB, 'matching', 'scored_pairs.csv.tmp')
    with open(sp_path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'score', 'decision'])
        for a, b, s, d in scored:
            w.writerow([all_recs[a]['rid'], all_recs[b]['rid'], s, d])
    os.rename(sp_path, os.path.join(SUB, 'matching', 'scored_pairs.csv'))

    # feature cache for later label-based tuning
    with open(os.path.join(BASE, 'pair_features.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'jac', 'seq', 'plat_eq', 'ydiff', 'dev_sim', 'score', 'decision'])
        for (a, b, j, q, p, y, dv, d), (_, _, s, _) in zip(feats, scored):
            w.writerow([all_recs[a]['rid'], all_recs[b]['rid'], round(j, 4), round(q, 4), p, y, round(dv, 4), s, d])

    # clustering: greedy over decision==1, no two records of same source per cluster
    edges = sorted([e for e in scored if e[3] == 1], key=lambda e: -e[2])
    parent = list(range(len(all_recs)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    members = {i: [i] for i in range(len(all_recs))}
    accepted = []
    for a, b, s, d in edges:
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        ma, mb = members[ra], members[rb]
        srcs_a = {all_recs[i]['src'] for i in ma}
        srcs_b = {all_recs[i]['src'] for i in mb}
        if srcs_a & srcs_b:
            continue  # one record per source per entity
        if ra < rb:
            ra, rb = rb, ra
        parent[rb] = ra
        members[ra] = members[ra] + members[rb]
        del members[rb]
        accepted.append((a, b, s))
    corr_path = os.path.join(SUB, 'correspondences.csv.tmp')
    with open(corr_path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['id1', 'id2', 'score'])
        for a, b, s in accepted:
            if all_recs[a]['src'] != all_recs[b]['src']:
                w.writerow([all_recs[a]['rid'], all_recs[b]['rid'], s])
    os.rename(corr_path, os.path.join(SUB, 'correspondences.csv'))

    # fusion
    clusters = sorted(members.values(), key=lambda m: min(m))
    fid_of = {}
    fused_rows = []
    prov_rows = []
    mem_rows = []
    for ci, mem in enumerate(clusters, 1):
        cid = 'g%06d' % ci
        recs = [all_recs[i] for i in mem]
        for r in recs:
            fid_of[r['rid']] = cid
            mem_rows.append([r['rid'], r['src'], cid])
        bysrc = defaultdict(list)
        for r in recs:
            bysrc[r['src']].append(r)
        def pick(attr, order):
            for s in order:
                vals = [r[attr] for r in bysrc.get(s, []) if r[attr]]
                if vals:
                    return vals[0], [r['rid'] for r in bysrc[s] if r[attr]]
            # fallback: any member
            for r in recs:
                if r[attr]:
                    return r[attr], [r['rid']]
            return '', []
        name, p1 = pick('name', ['metacritic', 'sales', 'dbpedia'])
        dev, p2 = pick('dev', ['metacritic', 'sales', 'dbpedia'])
        plat, p3 = pick('plat', ['metacritic', 'sales', 'dbpedia'])
        esrb, p4 = pick('esrb', ['metacritic', 'sales'])
        cs, p5 = pick('cs', ['metacritic', 'sales'])
        us, p6 = pick('us', ['metacritic', 'sales'])
        pub, p7 = pick('pub', ['sales'])
        ser, p8 = pick('series', ['dbpedia'])
        yrs = Counter(r['year'] for r in recs if r['year'])
        year = yrs.most_common(1)[0][0] if yrs else ''
        year_prov = [r['rid'] for r in recs if r['year'] == year] if year else []
        genres = []
        for r in recs:
            for g in r['genres']:
                if g not in genres:
                    genres.append(g)
        genre_prov = [r['rid'] for r in recs if r['genres']]
        row_id = cid
        fused_rows.append([row_id, row_id, name,
                           year + '-01-01' if year else '', dev,
                           json.dumps(genres), pub, plat, cs, us, esrb, ser])
        for attr, prov in [('id', [recs[0]['rid']]), ('name', p1), ('releaseYear', year_prov),
                           ('developer', p2), ('genres', genre_prov), ('publisher', p7),
                           ('platform', p3), ('criticScore', p5), ('userScore', p6),
                           ('ESRB', p4), ('series', p8)]:
            if prov:
                prov_rows.append([cid, attr, '|'.join(prov)])

    fpath = os.path.join(SUB, 'fused.csv.tmp')
    with open(fpath, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['_id'] + TARGET_ATTRS)
        w.writerows(fused_rows)
    os.rename(fpath, os.path.join(SUB, 'fused.csv'))

    mpath = os.path.join(SUB, 'membership.csv.tmp')
    with open(mpath, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['record_id', 'source', 'cluster_id'])
        w.writerows(mem_rows)
    os.rename(mpath, os.path.join(SUB, 'membership.csv'))

    os.makedirs(os.path.join(SUB, 'fusion'), exist_ok=True)
    ppath = os.path.join(SUB, 'fusion', 'provenance.csv.tmp')
    with open(ppath, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['_id', 'attribute', 'record_ids'])
        w.writerows(prov_rows)
    os.rename(ppath, os.path.join(SUB, 'fusion', 'provenance.csv'))
    print('clusters=%d accepted_edges=%d' % (len(clusters), len(accepted)), file=sys.stderr)

if __name__ == '__main__':
    main()
