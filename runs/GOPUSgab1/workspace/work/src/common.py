import re, os, csv, json
import pandas as pd

WS = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
DATA = os.path.join(WS, 'task/input/data')
SUB = os.path.join(WS, 'submission')
STATE = os.path.join(WS, 'work/state')
os.makedirs(STATE, exist_ok=True)

SOURCES = ['dbpedia', 'metacritic', 'sales']
ATTRS = ['name', 'releaseYear', 'developer', 'genres', 'publisher', 'platform',
         'criticScore', 'userScore', 'ESRB', 'series']


def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    df.to_csv(tmp, index=False)
    os.replace(tmp, path)


# ---- platform: source value (lower-cased) -> taxonomy Platform Name
_PLAT = {
    'Windows PC': ['pc', 'microsoft windows', 'windows', 'windows 95', 'windows 98', 'windows xp',
                   'microsoft windows 2000', 'windows 2000', 'personal computer', 'ibm pc compatible',
                   'pc (microsoft windows)', 'windows 10', 'windows 7', 'windows vista', 'win'],
    'PlayStation': ['playstation', 'ps1', 'ps', 'psx', 'playstation (console)', 'sony playstation'],
    'PlayStation 2': ['ps2', 'playstation 2'],
    'PlayStation 3': ['ps3', 'playstation 3'],
    'PlayStation 4': ['ps4', 'playstation 4'],
    'PlayStation 5': ['ps5', 'playstation 5'],
    'Xbox': ['xbox', 'xbox (console)'],
    'Xbox 360': ['xbox 360', 'x360'],
    'Xbox One': ['xbox one', 'xone'],
    'Xbox Series X': ['xbox series x', 'xbox series x/s', 'xbox series x and series s', 'xbox series x|s',
                      'xbox series'],
    'Nintendo Entertainment System (NES)': ['nintendo entertainment system', 'nes', 'famicom',
                                            'family computer', 'famicom/nintendo entertainment system',
                                            'snintendo entertainment system'],
    'Super Nintendo (SNES)': ['super nintendo', 'snes', 'super nintendo entertainment system',
                              'super famicom', 'super nes'],
    'Nintendo 64': ['nintendo 64', 'n64'],
    'Nintendo GameCube': ['gamecube', 'nintendo gamecube', 'gc'],
    'Wii': ['wii'],
    'Wii U': ['wii u', 'wiiu'],
    'Nintendo Switch': ['switch', 'nintendo switch'],
    'Sega Master System': ['master system', 'sega master system'],
    'Sega Genesis / Mega Drive': ['sega genesis', 'mega drive', 'genesis', 'sega mega drive',
                                  'mega drive/genesis', 'sega genesis/mega drive', 'genesis/mega drive'],
    'Sega Saturn': ['sega saturn', 'saturn'],
    'Sega Dreamcast': ['dreamcast', 'sega dreamcast', 'dc'],
    'Atari 2600': ['atari 2600'],
    'Atari 5200': ['atari 5200'],
    'Atari 7800': ['atari 7800'],
    'Atari Jaguar': ['atari jaguar', 'jaguar'],
    'PlayStation Portable (PSP)': ['playstation portable', 'psp'],
    'PlayStation Vita': ['playstation vita', 'ps vita', 'psv'],
    'Game Boy': ['game boy', 'gb'],
    'Game Boy Color': ['game boy color', 'gbc'],
    'Game Boy Advance': ['game boy advance', 'gba'],
    'Nintendo DS': ['ds', 'nintendo ds'],
    'Nintendo DSi': ['dsi', 'nintendo dsi'],
    'Nintendo 3DS': ['3ds', 'nintendo 3ds'],
    'New Nintendo 3DS': ['new nintendo 3ds'],
    'Sega Game Gear': ['game gear', 'sega game gear'],
    'macOS': ['macos', 'os x', 'mac os x', 'mac os', 'macintosh', 'classic mac os', 'apple macintosh',
              'mac', 'macos classic'],
    'Linux / SteamOS': ['linux', 'steamos'],
    'iOS (iPhone)': ['ios', 'ios (apple)', 'iphone', 'iphone os'],
    'iPadOS (iPad)': ['ipados', 'ipad', 'ipad 2'],
    'Android': ['android (operating system)', 'android'],
    'Google Stadia': ['google stadia', 'stadia'],
    'Amazon Luna': ['amazon luna'],
    'Oculus Quest': ['oculus quest'],
    'Oculus Quest 2': ['oculus quest 2'],
    'Oculus Rift': ['oculus rift'],
    'PlayStation VR': ['playstation vr'],
    'HTC Vive': ['htc vive'],
    'Arcade Cabinet': ['arcade game', 'arcade video game', 'arcade'],
}
PLATFORM_MAP = {a: k for k, v in _PLAT.items() for a in v}


def norm_platform(v):
    if v is None or (isinstance(v, float)) or str(v).strip() == '':
        return ''
    s = str(v).strip()
    return PLATFORM_MAP.get(s.lower(), s)


# ---- genres -> taxonomy Genre Name (top level)
G_ACT, G_AA, G_ADV, G_CB, G_EDU, G_HOR, G_PARTY, G_PUZ, G_RACE, G_RHY, G_RPG, G_SIM, G_SPO, G_STR = (
    'Action', 'Action-Adventure', 'Adventure', 'Card & Board', 'Educational', 'Horror', 'Party / Social',
    'Puzzle', 'Racing', 'Rhythm / Music', 'Role-Playing Game (RPG)', 'Simulation', 'Sports', 'Strategy')

# exact token mapping (metacritic tokens, sales genres)
GENRE_TOKEN = {
    'action': [G_ACT], 'shooter': [G_ACT], 'platformer': [G_ACT], 'platform': [G_ACT], 'fighting': [G_ACT],
    "beat-'em-up": [G_ACT], "shoot-'em-up": [G_ACT], 'action adventure': [G_AA], 'open-world': [G_AA],
    'adventure': [G_ADV], 'point-and-click': [G_ADV], 'visual novel': [G_ADV], 'text': [G_ADV],
    'interactive movie': [G_ADV], 'hidden object': [G_ADV],
    'role-playing': [G_RPG], 'action rpg': [G_RPG], 'japanese-style': [G_RPG], 'western-style': [G_RPG],
    'console-style rpg': [G_RPG], 'pc-style rpg': [G_RPG], 'roguelike': [G_RPG],
    'massively multiplayer online': [G_RPG],
    'strategy': [G_STR], 'real-time': [G_STR], 'turn-based': [G_STR], '4x': [G_STR], 'wargame': [G_STR],
    'tactics': [G_STR], 'moba': [G_STR], 'defense': [G_STR],
    'sports': [G_SPO], 'racing': [G_RACE], 'driving': [G_RACE], 'kart': [G_RACE],
    'simulation': [G_SIM], 'virtual life': [G_SIM], 'management': [G_SIM], 'business / tycoon': [G_SIM],
    'tycoon': [G_SIM], 'flight': [G_SIM], 'city building': [G_SIM], 'government': [G_SIM],
    'puzzle': [G_PUZ], 'matching': [G_PUZ], 'stacking': [G_PUZ], 'logic': [G_PUZ],
    'trivia / game show': [G_PUZ],
    'horror': [G_HOR], 'rhythm': [G_RHY], 'music': [G_RHY], 'dancing': [G_RHY], 'music maker': [G_RHY],
    'party': [G_PARTY], 'party / minigame': [G_PARTY],
    'board / card game': [G_CB], 'card battle': [G_CB], 'board games': [G_CB], 'gambling': [G_CB],
    'parlor': [G_CB], 'edutainment': [G_EDU],
}

# substring rules for free-text (dbpedia) genre labels; order matters little: all hits are kept
GENRE_SUBSTR = [
    ('action-adventure', G_AA), ('action adventure', G_AA), ('open world', G_AA), ('open-world', G_AA),
    ('role-playing', G_RPG), ('role playing', G_RPG), ('roleplaying', G_RPG), ('rpg', G_RPG),
    ('roguelike', G_RPG), ('roguelite', G_RPG), ('dungeon crawl', G_RPG),
    ('shooter', G_ACT), ("shoot 'em up", G_ACT), ("shoot'em up", G_ACT), ('shoot-em-up', G_ACT),
    ('platform', G_ACT), ('fighting', G_ACT), ("beat 'em up", G_ACT), ('hack and slash', G_ACT),
    ('run and gun', G_ACT), ('run-and-gun', G_ACT), ('stealth', G_ACT), ('action game', G_ACT),
    ('action video game', G_ACT), ('metroidvania', G_ACT), ('battle royale', G_ACT),
    ('professional wrestling', G_SPO), ('wrestling', G_SPO),
    ('survival horror', G_HOR), ('horror', G_HOR),
    ('adventure', G_ADV), ('visual novel', G_ADV), ('interactive fiction', G_ADV),
    ('interactive movie', G_ADV), ('point-and-click', G_ADV), ('text adventure', G_ADV),
    ('real-time strategy', G_STR), ('turn-based strategy', G_STR), ('strategy', G_STR),
    ('tactics', G_STR), ('tower defense', G_STR), ('4x', G_STR), ('wargame', G_STR),
    ('multiplayer online battle arena', G_STR), ('artillery', G_STR), ('god game', G_SIM),
    ('racing', G_RACE), ('kart', G_RACE), ('driving', G_RACE),
    ('sports', G_SPO), ('sport game', G_SPO), ('football', G_SPO), ('basketball', G_SPO),
    ('golf', G_SPO), ('baseball', G_SPO), ('soccer', G_SPO), ('hockey', G_SPO), ('tennis', G_SPO),
    ('bowling', G_SPO), ('boxing', G_SPO), ('skateboarding', G_SPO), ('snowboarding', G_SPO),
    ('fishing', G_SPO), ('exergaming', G_SPO),
    ('simulation', G_SIM), ('simulator', G_SIM), ('city-building', G_SIM), ('sandbox', G_SIM),
    ('dating sim', G_SIM), ('digital pet', G_SIM), ('pet-raising', G_SIM), ('vehicular combat', G_ACT),
    ('sim racing', G_RACE), ('flight', G_SIM), ('time management', G_SIM), ('survival game', G_ACT),
    ('puzzle', G_PUZ), ('maze', G_PUZ), ('breakout', G_PUZ), ('trivia', G_PUZ), ('tile-matching', G_PUZ),
    ('music', G_RHY), ('rhythm', G_RHY), ('dance', G_RHY),
    ('party', G_PARTY), ('social deduction', G_PARTY),
    ('card game', G_CB), ('board game', G_CB), ('collectible card', G_CB), ('pinball', G_CB),
    ('casino', G_CB), ('mahjong', G_CB), ('chess', G_CB), ('poker', G_CB),
    ('educational', G_EDU), ('edutainment', G_EDU),
]


def genres_from_tokens(tokens):
    out = []
    for t in tokens:
        t = t.strip().lower()
        if not t:
            continue
        hits = GENRE_TOKEN.get(t)
        if hits is None:
            hits = [g for k, g in GENRE_SUBSTR if k in t]
        for g in hits:
            if g not in out:
                out.append(g)
    return out


_paren = re.compile(r'\s*\(([^)]*)\)\s*$')


def strip_wiki_paren(s):
    """Remove a trailing Wikipedia disambiguator like '(1988 video game)'/'(company)'."""
    if not isinstance(s, str):
        return ''
    s = s.strip()
    m = _paren.search(s)
    if m:
        s = s[:m.start()].strip()
    return s


def clean(s):
    if s is None or (isinstance(s, float)) or str(s).strip() in ('', 'nan', 'tbd', 'TBD'):
        return ''
    return str(s).strip()


def fmt_int(v):
    v = clean(v)
    if not v:
        return ''
    try:
        f = float(v)
    except ValueError:
        return ''
    return str(int(round(f)))


def fmt_float(v):
    v = clean(v)
    if not v:
        return ''
    try:
        f = float(v)
    except ValueError:
        return ''
    return ('%.1f' % f)


def fmt_date(v):
    v = clean(v)
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', v):
        return ''
    y = int(v[:4])
    if y < 1960 or y > 2024:
        return ''
    return v


ESRB_OK = {'E', 'E10+', 'T', 'M', 'AO', 'RP', 'RP-LM17'}


def norm_esrb(v):
    v = clean(v).upper()
    if v == 'K-A':
        return 'E'
    return v if v in ESRB_OK else ''


def norm_key(s):
    """comparison-only title key"""
    s = clean(s).lower()
    s = re.sub(r'\s*\((19|20)\d\d\)\s*$', '', s)  # '(2001)' disambiguator
    s = s.replace('&', ' and ')
    s = re.sub(r"[’'`]", '', s)
    s = re.sub(r'[^a-z0-9]+', ' ', s)
    return ' '.join(s.split())
