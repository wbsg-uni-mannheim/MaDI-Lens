#!/usr/bin/env python3
"""Deterministic, source-only game/platform integration."""
import argparse
import csv
import hashlib
import html
import json
import math
import os
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations, product
from pathlib import Path

import numpy as np
from rapidfuzz import fuzz
from scipy.sparse import load_npz

PYTHON = '/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
SOURCES = ['dbpedia', 'metacritic', 'sales']
MAPPING = {
    'dbpedia': {'wiki_ref': 'id', 'title': 'name', 'launch_yr': 'releaseYear', 'studio': 'developer', 'system': 'platform', 'genre': 'genres', 'franchise': 'series'},
    'metacritic': {'mc_id': 'id', 'game_title': 'name', 'year_published': 'releaseYear', 'made_by': 'developer', 'console': 'platform', 'genres': 'genres', 'press_rating': 'criticScore', 'player_rating': 'userScore', 'age_rating': 'ESRB'},
    'sales': {'rec_id': 'id', 'prod_title': 'name', 'launch_dt': 'releaseYear', 'studio': 'developer', 'dist': 'publisher', 'hw': 'platform', 'genre': 'genres', 'press_score': 'criticScore', 'comm_rating': 'userScore', 'age_classification': 'ESRB'},
}
ROMAN = dict(zip(['ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv', 'xvi', 'xvii', 'xviii', 'xix', 'xx', 'xxi', 'xxii', 'xxiii', 'xxiv', 'xxv'], map(str, range(2, 26))))
NUMBER_WORDS = dict(zip(['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'], map(str, range(10))))


def clean(value):
    value = html.unescape(str(value or '')).strip()
    value = unicodedata.normalize('NFC', value)
    return re.sub(r'\s+', ' ', value)


def key(value):
    value = unicodedata.normalize('NFKD', clean(value)).encode('ascii', 'ignore').decode().lower()
    value = value.replace('&', ' and ').replace('’', '').replace("'", '')
    return ' '.join(re.findall(r'[a-z0-9]+', value))


PLATFORMS = {}

def aliases(canonical, *variants):
    for variant in (canonical,) + variants:
        PLATFORMS[key(variant)] = canonical


aliases('PlayStation', 'Playstation', 'PS', 'PS1', 'PSX', 'Sony PlayStation')
for n in range(2, 6):
    aliases(f'PlayStation {n}', f'PS{n}', f'Sony PlayStation {n}')
aliases('PlayStation Portable (PSP)', 'PlayStation Portable', 'PSP', 'PlayStation Potable')
aliases('PlayStation Vita', 'PS Vita', 'PSV', 'Playstation VitaR', 'PlayStation TV')
aliases('Xbox', 'Xbox (console)')
aliases('Xbox 360', 'X360', 'XBox360', 'Xbox 360 (console)', 'Xbox Live Arcade')
aliases('Xbox One', 'XOne', 'XBOne')
aliases('Xbox Series X', 'Xbox Series X/S', 'Xbox Series X and Series S', 'Xbox Series', 'XSX')
aliases('Nintendo Switch', 'Switch', 'NS')
aliases('Nintendo GameCube', 'GameCube', 'GC', 'GCN')
aliases('Nintendo DS', 'DS', 'NDS')
aliases('Nintendo DSi', 'DSi', 'DSiWare', 'List of DSiWare games and applications')
aliases('Nintendo 3DS', '3DS', '3DS family')
aliases('New Nintendo 3DS', 'New 3DS')
aliases('Nintendo 64', 'N64', 'IQue Player')
aliases('Nintendo Entertainment System (NES)', 'NES', 'Nintendo Entertainment System', 'Family Computer', 'Famicom', 'Famicom/Nintendo Entertainment System')
aliases('Super Nintendo (SNES)', 'Super Nintendo', 'SNES', 'Super Famicom', 'SNintendo Entertainment System', 'Super Nintendo Entertainment System')
aliases('Wii U', 'WiiU', 'Wii U Virtual Console')
aliases('Wii', 'WiiWare', 'Wii Virtual Console')
aliases('Game Boy', 'GB')
aliases('Game Boy Color', 'GBC')
aliases('Game Boy Advance', 'GBA')
aliases('Sega Dreamcast', 'DC', 'Dreamcast')
aliases('Sega Saturn', 'Saturn')
aliases('Sega Genesis / Mega Drive', 'Genesis', 'Sega Genesis', 'Mega Drive', 'Sega Mega Drive', 'Sega Megadrive', 'Mega Drive/Genesis', 'Sega Mega Drive/Genesis', 'Sega Genesis/Mega Drive', 'Sega Mega Drive/Sega Genesis')
aliases('Sega Master System', 'Master System', 'Sega Mark III')
aliases('Sega Game Gear', 'Game Gear', 'GG')
aliases('macOS', 'Mac OS X', 'MacOS', 'OS X', 'Mac OS', 'Macintosh', 'Classic Mac OS', 'Apple Macintosh', 'Apple Mac', 'Macintosh operating systems', 'OS/X')
aliases('Linux / SteamOS', 'Linux', 'SteamOS')
aliases('Windows PC', 'PC', 'Microsoft Windows', 'Windows', 'Personal computer', 'IBM PC', 'IBM PC compatible', 'IBM Personal Computer', 'Windows PC', 'PC/AT', 'PC AT', 'Desktop Computer', 'Laptop', 'Games for Windows – Live')
aliases('iOS (iPhone)', 'IOS', 'IOS (Apple)', 'IPhone', 'IPhone OS', 'Apple iOS', 'Apple iPhone')
aliases('iPadOS (iPad)', 'IPadOS', 'IPad', 'IPad 2')
aliases('Android', 'Android (operating system)', 'Android (OS)', 'Android OS', 'Android Operating System')
aliases('Google Stadia', 'Stadia')
aliases('Arcade Cabinet', 'Arcade game', 'Arcade video game', 'Arcade Game', 'Video arcade', 'Amusement arcade', 'Arcade cabinet', 'Video game arcade cabinet', 'Arcade games')
aliases('DOS', 'MS-DOS', 'IBM PC DOS')
aliases('Amiga', 'Commodore Amiga', 'AmigaOS', 'Amiga OS')
aliases('Sega CD', 'Sega Mega-CD', 'Mega CD', 'Mega-CD')
aliases('Sega 32X', '32X')
aliases('TurboGrafx-16', 'PC Engine', 'PC-Engine', 'PC Engine/TurboGrafx-16')
aliases('TurboGrafx-CD', 'PC Engine CD-ROM²', 'PC Engine CD', 'PC Engine CD-ROM', 'TurboGrafx CD', 'PC Engine Super CD-ROM²', 'Super CD-ROM² System')
aliases('PC-98', 'NEC PC-9801', 'PC-9800 series', 'PC-9801', 'NEC PC-98', 'PC-9821', 'NEC PC9801', 'PC-9800')
aliases('PC-88', 'NEC PC-8801', 'PC-8801', 'PC-8800 series', 'NEC PC-88', 'PC8801')
aliases('Sharp X68000', 'X68000')
aliases('Sharp X1', 'X1 (computer)')
aliases('FM Towns', 'FM-Towns')
aliases('Famicom Disk System', 'Family Computer Disk System')
aliases('N-Gage', 'N-Gage (device)', 'Nokia N-Gage')
aliases('N-Gage (service)', 'N-Gage 2.0')
aliases('3DO Interactive Multiplayer', '3DO')
aliases('Neo Geo AES', 'Neo Geo (system)', 'Neo Geo (console)')
aliases('Neo Geo Pocket Color', 'Neo-Geo Pocket Color')
aliases('Neo Geo Pocket', 'Neo-Geo Pocket')
aliases('Web browser', 'Browser game', 'Internet Browser', 'Web Browser', 'Web app')
aliases('Mobile phone', 'Mobile game', 'Mobile Phones', 'Mobile games', 'Phone', 'Cellphone', 'Mobile gaming', 'Mobile computing', 'Mobile device', 'Smartphone')
aliases('iPod', 'Apple iPod', 'IPod games', 'IPod game')
aliases('Philips CD-i', 'CD-i')
aliases('Nintendo Game & Watch', 'Game & Watch', 'Game and Watch')
aliases('Atari Lynx', 'Lynx (video game console)')
aliases('Apple II', 'Apple II series')
aliases('Atari 8-bit family', 'Atari 8-bit')
aliases('Java ME', 'Java Platform, Micro Edition', 'Java Micro Edition', 'J2ME')
aliases('Commodore VIC-20', 'VIC-20')
aliases('Commodore CDTV', 'Amiga CDTV')
aliases('Oculus Quest 2', 'Meta Quest 2')


def platform(value):
    value = clean(value)
    k = key(value)
    if k in PLATFORMS:
        return PLATFORMS[k]
    if re.match(r'^(microsoft )?windows (95|98|2000|xp|vista|7|8|8 1|10|3|nt|me|9x|server)', k) and not any(x in k for x in ['mobile', 'phone', 'mixed']):
        return 'Windows PC'
    if k.startswith('mac os '):
        return 'macOS'
    if k.startswith('ios ') or k.startswith('iphone os '):
        return 'iOS (iPhone)'
    if k.startswith('android ') and re.search(r'\d', k):
        return 'Android'
    return value


# Canonical genre parents plus informative non-exhaustive genre labels.
GENRE_ALIASES = {
    'action adventure': 'Action-Adventure', 'role playing': 'Role-Playing Game (RPG)',
    'roleplaying': 'Role-Playing Game (RPG)', 'rpg': 'Role-Playing Game (RPG)',
    'platform': 'Platformer', 'platforming': 'Platformer',
    'misc': 'Miscellaneous', 'sim': 'Simulation', 'driving': 'Racing',
    'music': 'Rhythm / Music', 'rhythm': 'Rhythm / Music',
    'party': 'Party / Social', 'party minigame': 'Party / Social',
    'board card': 'Card & Board', 'board card game': 'Card & Board',
    'open world': 'Open World', 'beat em up': "Beat 'em Up / Hack and Slash",
    'hack and slash': "Beat 'em Up / Hack and Slash", 'hack slash': "Beat 'em Up / Hack and Slash",
    'hack n slash': "Beat 'em Up / Hack and Slash", 'hack nslash': "Beat 'em Up / Hack and Slash",
    'shoot em up': "Shoot 'em Up (Shmup)", 'shootem up': "Shoot 'em Up (Shmup)",
    'first person shooter': 'First-Person Shooter (FPS)', 'third person shooter': 'Third-Person Shooter (TPS)',
    'action role playing': 'Action RPG', 'action rpg': 'Action RPG',
    'tactical role playing': 'Tactical RPG', 'strategy role playing': 'Tactical RPG',
    'tactical rpg': 'Tactical RPG', 'console style rpg': 'JRPG (Japanese RPG)',
    'japanese style': 'JRPG (Japanese RPG)', 'western style': 'WRPG (Western RPG)',
    'pc style rpg': 'CRPG', 'real time strategy': 'Real-Time Strategy (RTS)',
    'turn based strategy': 'Turn-Based Strategy (TBS)',
    'mmorpg': 'MMORPG', 'massively multiplayer online role playing': 'MMORPG',
    'massively multiplayer online real time strategy': 'Real-Time Strategy (RTS)',
    'multiplayer online battle arena': 'MOBA (Multiplayer Online Battle Arena)',
    'moba': 'MOBA (Multiplayer Online Battle Arena)',
    'construction and management simulation': 'Construction & Management',
    'city building': 'City Builder', 'city simulator': 'City Builder',
    'sim racing': 'Simulation Racing', 'racing simulation': 'Simulation Racing',
    'life simulation': 'Life Simulation', 'virtual life': 'Life Simulation',
    'business tycoon': 'Business Simulation', 'business simulation': 'Business Simulation',
    'edutainment': 'Educational', 'educational software': 'Educational',
    'graphic adventure': 'Graphic Adventure', 'interactive fiction': 'Interactive Fiction',
    'visual novels': 'Visual Novel', 'point and click adventure': 'Point-and-Click',
    'point and click': 'Point-and-Click', 'puzzle platform': 'Puzzle Platformer',
    'platform adventure': 'Metroidvania', 'puzzle adventure': 'Puzzle Adventure',
    'soccer': 'Football (Soccer)', 'association football': 'Football (Soccer)',
    'football': 'American Football', 'ice hockey': 'Hockey',
    'professional wrestling': 'Wrestling', 'snowboarding': 'Snowboarding / Skiing',
    'skiing': 'Snowboarding / Skiing', 'skate skateboard': 'Skateboarding',
    'sport': 'Sports', 'sports management': 'Sports Management',
    'card battle': 'Digital Card Game', 'card': 'Digital Card Game',
    'board': 'Digital Board Game', 'board games': 'Digital Board Game',
    'collectible card': 'Collectible Card Game (CCG)', 'digital collectible card': 'Collectible Card Game (CCG)',
    'trading card': 'Trading Card Game (TCG)', 'gambling': 'Casino / Gambling',
    'quiz': 'Trivia / Quiz', 'trivia': 'Trivia / Quiz', 'trivia game show': 'Trivia / Quiz',
    'minigame': 'Minigame Collection', 'minigames': 'Minigame Collection',
    'mini game': 'Minigame Collection', 'exergaming': 'Sports', 'exergame': 'Sports',
    'exercise fitness': 'Sports', 'fitness': 'Sports',
    'fishing': 'Fishing Simulation', 'hunting': 'Hunting Simulation',
    'dance': 'Dance Game', 'dancing': 'Dance Game',
    'flight simulator': 'Flight Simulation', 'combat flight simulator': 'Flight Simulation',
    'combat flight simulation': 'Flight Simulation', 'space flight simulator': 'Space Simulation',
    'vehicle simulation': 'Vehicle Simulation', 'train simulator': 'Train Simulation',
    'dating sim': 'Dating Simulation', 'digital pet': 'Virtual Pet', 'pet raising simulation': 'Virtual Pet',
    'virtual pet': 'Virtual Pet', 'dungeon crawl': 'Dungeon Crawler',
    'roguelike': 'Roguelike / Roguelite', 'rogue like': 'Roguelike / Roguelite',
    'roguelite': 'Roguelike / Roguelite', 'rogue lite': 'Roguelike / Roguelite',
    'wargame': 'Wargame', 'computer wargame': 'Wargame',
    'interactive film': 'Interactive Movie', 'fmv': 'Interactive Movie',
    'horror fiction': 'Horror', 'psychological horror': 'Psychological Horror',
    'sandbox': 'Sandbox', 'stealth': 'Stealth', 'survival': 'Survival',
    'scifi': 'Sci-Fi', 'sci fi': 'Sci-Fi', 'science fiction': 'Sci-Fi',
}


GENRE_PARENTS = {'Action', 'Adventure', 'Action-Adventure', 'Role-Playing Game (RPG)', 'Simulation', 'Strategy', 'Sports', 'Racing', 'Puzzle', 'Rhythm / Music', 'Horror', 'Card & Board', 'Educational', 'Party / Social'}
GENRE_DESCRIPTORS = {'General', '2D', '3D', 'First-Person', 'Third-Person', 'Modern', 'Historic', 'Fantasy', 'Sci-Fi', 'Traditional', 'Alternative', 'Individual', 'Team', 'Virtual', 'Other', 'Linear', 'Scrolling', 'Vertical', 'Horizontal', 'Static', 'Mission-based', 'Career', 'Command', 'Military', 'WWII', 'WWI', 'On-foot'}


def encode_genres(values):
    values = set(values) - GENRE_DESCRIPTORS - {''}
    selected = sorted(values, key=lambda v: (0 if v in GENRE_PARENTS else 1 if v in GENRE_ALIASES.values() else 2, v))[:10]
    return '|'.join(sorted(selected))


def genre_labels(raw, source):
    output = set()
    for value in raw.split(',') if source == 'metacritic' else [raw]:
        value = clean(value)
        if not value:
            continue
        k = key(value)
        k = re.sub(r'\b(video games?|games?|video)\b', '', k)
        k = re.sub(r'\s+', ' ', k).strip()
        if k.startswith('list of '):
            k = k[8:]
        label = GENRE_ALIASES.get(k)
        if not label:
            label = {'action': 'Action', 'adventure': 'Adventure', 'sports': 'Sports', 'racing': 'Racing', 'strategy': 'Strategy', 'simulation': 'Simulation', 'puzzle': 'Puzzle', 'horror': 'Horror', 'educational': 'Educational', 'fighting': 'Fighting', 'shooter': 'Shooter'}.get(k)
        if not label:
            # The genre taxonomy is explicitly non-exhaustive.
            label = value
            label = re.sub(r' (?:video )?games?$', '', label, flags=re.I)
        output.add(label)
        lk = key(label)
        if any(x in lk for x in ['role playing', 'rpg', 'roguel', 'dungeon crawl']):
            output.add('Role-Playing Game (RPG)')
        if any(x in lk for x in ['shooter', 'shoot em', 'platform', 'fighting', 'beat em', 'hack and slash', 'stealth', 'survival', 'run and gun', 'bullet hell', 'brawler']):
            output.add('Action')
        if any(x in lk for x in ['adventure', 'visual novel', 'interactive fiction', 'interactive movie', 'point and click', 'walking simulator', 'text adventure']):
            if label != 'Action-Adventure':
                output.add('Adventure')
        if label == 'Action-Adventure' or lk in ['open world', 'sandbox', 'metroidvania', 'immersive sim']:
            output.add('Action-Adventure')
        if any(x in lk for x in ['puzzle', 'tile matching', 'block kuzushi', 'breakout', 'pinball', 'maze', 'nonogram']):
            output.add('Puzzle')
        if any(x in lk for x in ['strategy', 'tactics', 'wargame', 'tower defense', 'moba', '4x', 'auto battler']):
            output.add('Strategy')
        if any(x in lk for x in ['simulation', 'simulator', 'city builder', 'construction', 'management', 'tycoon', 'virtual pet', 'dating sim', 'god game']):
            output.add('Simulation')
        if any(x in lk for x in ['racing', 'kart racer', 'driving', 'vehicular combat', 'car combat', 'formula one']):
            output.add('Racing')
        if any(x in lk for x in ['sports', 'football', 'basketball', 'baseball', 'hockey', 'golf', 'tennis', 'cricket', 'wrestling', 'boxing', 'billiard', 'skateboard', 'snowboard', 'rugby', 'bowling', 'athletics', 'surfing', 'volleyball', 'aerobics']):
            output.add('Sports')
        if any(x in lk for x in ['rhythm', 'music', 'dance', 'dancing', 'karaoke']):
            output.add('Rhythm / Music')
        if any(x in lk for x in ['card', 'board', 'casino', 'gambling', 'poker', 'chess', 'shogi', 'mahjong']):
            output.add('Card & Board')
        if any(x in lk for x in ['party', 'minigame', 'social deduction']):
            output.add('Party / Social')
        if 'horror' in lk:
            output.add('Horror')
    # Infer compound Metacritic genre descriptors without discarding originals.
    k = key(raw)
    if 'shooter' in k and 'first person' in k:
        output.add('First-Person Shooter (FPS)')
    if 'shooter' in k and 'third person' in k:
        output.add('Third-Person Shooter (TPS)')
    if 'strategy' in k and 'real time' in k:
        output.add('Real-Time Strategy (RTS)')
    if 'strategy' in k and 'turn based' in k:
        output.add('Turn-Based Strategy (TBS)')
    return encode_genres(output)


def company(value):
    value = clean(value)
    # DBpedia qualifiers are resource disambiguators, not company names.
    value = re.sub(r'\s*\((?:company|video game company|developer|game developer|video game developer|studio)\)$', '', value, flags=re.I)
    return value


def normalize(row, source, attrs):
    out = dict.fromkeys(attrs, '')
    for old, new in MAPPING[source].items():
        value = row[old]
        if new == 'platform':
            value = platform(value)
        elif new == 'genres':
            value = genre_labels(value, source)
        elif new in ['developer', 'publisher']:
            value = company(value)
            if source == 'dbpedia' and new == 'developer' and (key(value) in PLATFORMS or key(value) in {'blackberry', 'ouya', 'symbian', 'onlive'}):
                value = ''
        elif new == 'releaseYear':
            match = re.search(r'\b((?:19|20)\d{2})\b', value)
            value = match[1] + '-01-01' if match and 1960 <= int(match[1]) <= 2024 else ''
        elif new in ['criticScore', 'userScore']:
            try:
                n = float(value)
                value = str(round(n)) if new == 'criticScore' and 0 <= n <= 100 else (f'{n:g}' if new == 'userScore' and 0 <= n <= 10 else '')
            except ValueError:
                value = ''
        elif new == 'ESRB':
            value = {'K-A': 'E'}.get(clean(value), clean(value))
            if value not in {'E', 'E10+', 'T', 'M', 'AO', 'RP', 'RP-LM17'}:
                value = ''
        elif new == 'series':
            value = re.sub(r'\s*\((?:video game series|series|franchise|video games)\)$', '', clean(value), flags=re.I)
            value = re.sub(r'^List of ', '', value, flags=re.I)
            value = re.sub(r' video games$', '', value, flags=re.I)
        else:
            value = clean(value)
        out[new] = value
    return out


def title_key(title):
    title = clean(title)
    title = re.sub(r'\s*\((?:(?:19|20)\d{2} )?(?:video game|computer game|arcade game|game|video games)\)', '', title, flags=re.I)
    title = re.sub(r'\s*\((?:19|20)\d{2}\)', '', title)
    title = re.sub(r'\s*\((?:Live Arcade|Xbox Live Arcade|PSN|WiiWare|DSiWare)\)', '', title, flags=re.I)
    title = re.sub(r'\s*:?\s+the video\s*game$', '', title, flags=re.I)
    k = key(title)
    # Arabic/Roman sequel equivalence, punctuation/possessives and common abbreviations.
    tokens = [ROMAN.get(w, NUMBER_WORDS.get(w, w)) for w in k.split()]
    tokens = ['1' if w == 'i' and i > 0 else w for i, w in enumerate(tokens)]
    k = ' '.join(tokens)
    k = re.sub(r'\b(?:tom clancys|disneys|disney pixars|disney pixar|walt disney pictures|disney|nickelodeon|dreamworks|marvels)\b\s*', '', k)
    k = re.sub(r'\bcrime scene investigation\b', '', k)
    k = re.sub(r'\bversus\b', 'vs', k)
    k = re.sub(r'\bphilosophers stone\b', 'sorcerers stone', k)
    k = re.sub(r'\bgoty\b', 'game of the year', k)
    k = re.sub(r'\bhd\s+remaster(?:ed)?\b', 'hd', k)
    k = re.sub(r'^the ', '', k)
    return re.sub(r'\s+', ' ', k).strip()


def developer_keys(value):
    parts = re.split(r'[,|;/]', value)
    out = set()
    for part in parts:
        k = key(part)
        k = re.sub(r'\b(?:incorporated|inc|ltd|limited|llc|co|corporation|corp)\b', '', k)
        k = re.sub(r'\s+', ' ', k).strip()
        k = {'from software': 'fromsoftware', 'ea black box': 'black box', 'core design': 'core design', 'sony computer entertainment': 'sce', 'sony computer entertainment america': 'sce', 'nintendo ead': 'nintendo entertainment analysis and development'}.get(k, k)
        if k:
            out.add(k)
    return out


@dataclass
class Group:
    source: str
    members: list
    title: str
    platform: str
    tkey: str = ''
    years: set = field(default_factory=set)
    devs: set = field(default_factory=set)
    hints: set = field(default_factory=set)

    def __post_init__(self):
        match_title = re.sub(r'\(([^()]*)\)', lambda m: '' if key(m[1]) in PLATFORMS and platform(m[1]) == self.platform else m[0], self.title)
        self.tkey = title_key(match_title)
        if self.platform == 'Nintendo 3DS':
            self.tkey = re.sub(r'\b3d\b', '', self.tkey)
            self.tkey = re.sub(r'\s+', ' ', self.tkey).strip()
        self.hints = set(int(x) for x in re.findall(r'\(((?:19|20)\d{2})(?: video game)?\)', self.title))
        for row in self.members:
            if row['releaseYear']:
                self.years.add(int(row['releaseYear'][:4]))
            self.devs.update(developer_keys(row['developer']))


def atomic_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with tmp.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    os.replace(tmp, path)


def atomic_text(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(content)
    os.replace(tmp, path)


def make_groups(records):
    groups = []
    for source in SOURCES:
        buckets = defaultdict(list)
        for row in records[source]:
            # DBpedia materializes independent genre/studio/date assertions.
            # Do not pretend aggregate list articles describe a single video game.
            if source == 'dbpedia' and row['platform'] and not row['name'].startswith('List of '):
                group_key = (key(row['name']), row['platform'])
            elif source == 'sales':
                group_key = (key(row['name']), row['platform'], row['developer'], row['criticScore'], row['userScore'], row['ESRB'])
            else:
                group_key = (row['id'],)
            buckets[group_key].append(row)
        for rows in buckets.values():
            groups.append(Group(source, rows, rows[0]['name'], rows[0]['platform']))
    return groups


def block(groups, root):
    pairs = set()
    # Exact normalized titles, including conflicting platforms: retain evidence
    # for explicit negative scoring and allow missing-platform records through.
    by_title = defaultdict(list)
    for i, g in enumerate(groups):
        by_title[g.tkey].append(i)
    for ids in by_title.values():
        for i, j in combinations(ids, 2):
            if groups[i].source != groups[j].source:
                pairs.add((i, j))
    # Character TF-IDF nearest neighbors in each known platform. Sparse matrix
    # products are batched; top-k is in both directions for all source pairs.
    # The development-prepared index is a saved artifact. Rebuild performs no
    # vocabulary/IDF fitting or model training and verifies row alignment first.
    titles = [g.tkey for g in groups]
    fingerprint = hashlib.sha256(json.dumps(titles, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
    meta = json.loads((root / 'work/blocking_index_meta.json').read_text())
    assert fingerprint == meta['titles_sha256'], 'Saved blocking index is stale'
    matrix = load_npz(root / 'work/blocking_index.npz').tocsr()
    assert list(matrix.shape) == meta['shape']
    by_platform_source = defaultdict(list)
    for i, g in enumerate(groups):
        by_platform_source[g.platform, g.source].append(i)
    platforms = sorted({g.platform for g in groups})
    for plat in platforms:
        for sa, sb in combinations(SOURCES, 2):
            a = by_platform_source.get((plat, sa), [])
            b = by_platform_source.get((plat, sb), [])
            if not a or not b:
                continue
            for left, right in [(a, b), (b, a)]:
                target = matrix[right].T.tocsr()
                for start in range(0, len(left), 256):
                    ids = left[start:start + 256]
                    sim = (matrix[ids] @ target).tocsr()
                    for rownum, gi in enumerate(ids):
                        lo, hi = sim.indptr[rownum:rownum+2]
                        values = sim.data[lo:hi]
                        indices = sim.indices[lo:hi]
                        keep = np.flatnonzero(values >= 0.15)
                        if len(keep) > 10:
                            keep = keep[np.argpartition(values[keep], -10)[-10:]]
                        for p in keep:
                            gj = right[indices[p]]
                            pairs.add((min(gi, gj), max(gi, gj)))
    # Studio/year blocks add candidates for regional title aliases even when
    # the two titles share no lexical tokens.
    by_studio_year = defaultdict(list)
    for i, g in enumerate(groups):
        if g.platform:
            for dev in g.devs:
                for year in g.years:
                    by_studio_year[g.platform, dev, year].append(i)
    for ids in by_studio_year.values():
        if len(ids) <= 120:
            for i, j in combinations(ids, 2):
                if groups[i].source != groups[j].source:
                    pairs.add((min(i, j), max(i, j)))
    # Rare tokens recover short or differently qualified/subtitled names.
    tokens = defaultdict(list)
    for i, g in enumerate(groups):
        for word in set(g.tkey.split()):
            if len(word) >= 3:
                tokens[g.platform, word].append(i)
    for ids in tokens.values():
        if len(ids) <= 55:
            for i, j in combinations(ids, 2):
                if groups[i].source != groups[j].source:
                    pairs.add((min(i, j), max(i, j)))
    return sorted(pairs)


def dev_similarity(a, b):
    if not a.devs or not b.devs:
        return 0.0
    if a.devs & b.devs:
        return 1.0
    return max(fuzz.ratio(x, y) / 100 for x in a.devs for y in b.devs)


def pair_features(a, b):
    x, y = a.tkey, b.tkey
    ratio = fuzz.ratio(x, y) / 100
    sort = fuzz.token_sort_ratio(x, y) / 100
    xt, yt = set(x.split()), set(y.split())
    intersection = xt & yt
    jaccard = len(intersection) / len(xt | yt) if xt | yt else 0
    contain = min(len(intersection) / max(1, len(xt)), len(intersection) / max(1, len(yt)))
    numx = set(re.findall(r'\d+', x))
    numy = set(re.findall(r'\d+', y))
    numbers = numx == numy
    yd = min((abs(i-j) for i in a.years for j in b.years), default=99)
    return ratio, sort, jaccard, contain, numbers, yd, dev_similarity(a, b)


def score_pair(a, b):
    if a.platform and b.platform and a.platform != b.platform:
        return 0.001, False
    if not a.platform or not b.platform:
        # Unknown hardware cannot identify one specific platform entity.
        return 0.50 if a.tkey == b.tkey else .01, False
    r, ts, jac, contain, numbers, yd, dev = pair_features(a, b)
    exact = a.tkey == b.tkey
    compact = a.tkey.replace(' ', '') == b.tkey.replace(' ', '')
    if exact or compact:
        score = 0.965 + (0.015 if dev >= .92 else 0) + (0.012 if yd <= 1 else 0)
        if a.devs and b.devs and dev < .70:
            score -= .06
        # Scores and developer distinguish regional dates from named remakes.
        if a.source != 'dbpedia' and b.source != 'dbpedia' and yd > 2:
            ca = {int(row['criticScore']) for row in a.members if row['criticScore']}
            cb = {int(row['criticScore']) for row in b.members if row['criticScore']}
            cd = min((abs(x-y) for x in ca for y in cb), default=99)
            if dev >= .92 and (yd <= 6 or cd <= 1):
                score -= .025
            else:
                score -= .12
        if a.hints and b.hints and not a.hints & b.hints:
            return .10, False
        return min(.999, score), score >= .90
    # Expansion packs, numbered episodes and explicitly named spin-offs are
    # not equivalent to their parent title merely because all words overlap.
    words_a, words_b = set(a.tkey.split()), set(b.tkey.split())
    extra = words_a ^ words_b
    if extra & {'empires', 'ascension', 'vietnam', 'dawnguard', 'dragonborn'}:
        return .35, False
    if {'red', 'alert'} <= extra and min(len(words_a), len(words_b)) <= 3:
        return .35, False
    if ('episode' in words_a) != ('episode' in words_b):
        return .35, False
    if {'lost', 'empire'} <= (words_a & words_b) and 'immortals' in extra:
        return .35, False
    if 'sims' in words_a & words_b and extra & {'castaway', 'life', 'pet'} and ('stories' in words_a & words_b):
        return .35, False
    # Standalone year qualifiers are sometimes omitted by Metacritic.
    ay = re.sub(r'\b(?:19|20)\d{2}\b', '', a.tkey).replace(' ', '')
    by = re.sub(r'\b(?:19|20)\d{2}\b', '', b.tkey).replace(' ', '')
    one_year_qualifier = bool(re.search(r'\b(?:19|20)\d{2}\b', a.tkey)) != bool(re.search(r'\b(?:19|20)\d{2}\b', b.tkey))
    if ay == by and one_year_qualifier and dev >= .92 and yd == 0:
        return .94, True
    sim = max(r, ts * .99)
    # Edition and subtitle omissions need more supporting evidence than typos.
    score = .67 * sim + .12 * jac + .10 * dev + (.08 if yd == 0 else .055 if yd == 1 else .025 if yd == 2 else 0)
    if not numbers:
        score -= .14
    if sim >= .94 and numbers:
        score += .04
    if ts >= .97 and numbers:
        score += .035
    # Containment title variants occur due to regional names and disambiguation.
    small, large = sorted([set(a.tkey.split()), set(b.tkey.split())], key=len)
    extras = large - small
    stop = {'the', 'a', 'an', 'and', 'of', 'for', 'in', 'to', 's', 'game', 'edition', 'version', 'hd', 'remastered', 'remaster', 'definitive', 'ultimate', 'complete', 'anniversary', 'enhanced', 'deluxe', 'collectors', 'special', 'international', 'dx', 'directors', 'cut', 'goty'}
    qualified_edition = False
    if small <= large and numbers and len(small) >= 2:
        if extras <= stop and dev >= .70:
            score = max(score, .93 if yd <= 2 else .905)
            qualified_edition = True
        elif dev >= .95 and yd <= 1 and len(small) / len(large) >= .55:
            score = max(score, .91)
        elif a.source != 'dbpedia' and b.source != 'dbpedia' and dev >= .95 and yd <= 1:
            ca = {row['criticScore'] for row in a.members if row['criticScore']}
            cb = {row['criticScore'] for row in b.members if row['criticScore']}
            if ca & cb and len(small) / len(large) >= .35 and len(''.join(small)) >= 8:
                score = max(score, .905)
                qualified_edition = True
    if not numbers:
        score = min(score, .60)
    # Ignore articles when all remaining title words agree, not arbitrary
    # subtitles. This also covers 'The Galactic Circus Games' variants.
    content_a = words_a - {'a', 'an', 'the'}
    content_b = words_b - {'a', 'an', 'the'}
    if content_a == content_b and len(content_a) >= 2 and numbers:
        score = max(score, .94)
    if sim < .66 and not qualified_edition:
        score = min(score, .60)
    if a.hints and b.hints and not a.hints & b.hints:
        score = min(score, .2)
    if not a.platform or not b.platform:
        score -= .04
    return max(.001, min(.999, score)), score >= .87


class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))
        self.members = {i: [i] for i in range(n)}

    def find(self, i):
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, i, j):
        i, j = self.find(i), self.find(j)
        if i == j:
            return
        if i > j:
            i, j = j, i
        self.parent[j] = i
        self.members[i] += self.members.pop(j)


def cluster(groups, scored):
    uf = UnionFind(len(groups))
    accepted = []
    for i, j, score, decision in sorted(scored, key=lambda p: (-p[2], p[0], p[1])):
        if not decision:
            continue
        ri, rj = uf.find(i), uf.find(j)
        if ri == rj:
            accepted.append((i, j, score))
            continue
        left, right = uf.members[ri], uf.members[rj]
        all_ids = left + right
        plats = {groups[k].platform for k in all_ids} - {''}
        if len(plats) > 1:
            continue
        sources = [groups[k].source for k in all_ids]
        # A source contributes at most one distinct title/platform group.
        if len(sources) != len(set(sources)):
            continue
        # Reject inconsistent transitive bridges rather than blindly taking CCs.
        if any(score_pair(groups[a], groups[b])[0] < .74 for a in left for b in right):
            continue
        uf.join(i, j)
        accepted.append((i, j, score))
    return uf, sorted(accepted)


def choose_value(attribute, rows):
    priority = {
        'name': ['metacritic', 'sales', 'dbpedia'],
        'releaseYear': ['metacritic', 'sales', 'dbpedia'],
        'developer': ['metacritic', 'sales', 'dbpedia'],
        'platform': ['metacritic', 'sales', 'dbpedia'],
        'criticScore': ['metacritic', 'sales', 'dbpedia'],
        'userScore': ['metacritic', 'sales', 'dbpedia'],
        'ESRB': ['metacritic', 'sales', 'dbpedia'],
        'publisher': ['sales', 'metacritic', 'dbpedia'],
        'series': ['dbpedia', 'metacritic', 'sales'],
        'id': ['metacritic', 'sales', 'dbpedia'],
    }
    if attribute == 'genres':
        values = sorted({g for _, row in rows for g in row[attribute].split('|') if g})
        return encode_genres(values), [r['id'] for s, r in rows if r[attribute]]
    for source in priority[attribute]:
        candidates = [row[attribute] for s, row in rows if s == source and row[attribute]]
        if candidates:
            counter = Counter(candidates)
            # Dates in DBpedia are often independent assertions; earliest modal
            # year is a deterministic conservative default in DBpedia-only games.
            value = min(counter, key=lambda v: (-counter[v], v))
            support = [r['id'] for s, r in rows if r[attribute] == value]
            if attribute == 'name':
                value = re.sub(r'\s*\((?:(?:19|20)\d{2} )?(?:video game|computer game|arcade game)\)$', '', value, flags=re.I)
            return value, support
    return '', []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    args = parser.parse_args()
    root = args.root
    sub = root / 'submission'
    attrs = list(json.loads((root / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
    records = {}
    for source in SOURCES:
        with (root / f'task/input/data/{source}.csv').open(newline='') as handle:
            records[source] = [normalize(row, source, attrs) for row in csv.DictReader(handle)]
    atomic_csv(sub / 'sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
               ({'source_dataset': source, 'source_column': a, 'target_dataset': 'Videogames', 'target_column': b, 'score': '1'} for source in SOURCES for a, b in MAPPING[source].items()))
    for source in SOURCES:
        atomic_csv(sub / f'normalization/{source}.csv', ['record_id'] + attrs,
                   ({'record_id': row['id'], **row} for row in records[source]))
    print('Normalized', {s: len(v) for s, v in records.items()}, flush=True)
    groups = make_groups(records)
    print('Groups', len(groups), Counter(g.source for g in groups), 'largest', max(len(g.members) for g in groups), flush=True)
    candidates = block(groups, root)
    print('Candidate groups', len(candidates), flush=True)
    def expanded_candidates():
        for i, j in candidates:
            for a, b in product(groups[i].members, groups[j].members):
                yield {'id1': a['id'], 'id2': b['id']}
    atomic_csv(sub / 'blocking/candidates.csv', ['id1', 'id2'], expanded_candidates())
    scored = [(i, j, *score_pair(groups[i], groups[j])) for i, j in candidates]
    def expanded_scores():
        for i, j, score, decision in scored:
            for a, b in product(groups[i].members, groups[j].members):
                yield {'id1': a['id'], 'id2': b['id'], 'score': f'{score:.6f}', 'decision': int(decision)}
    atomic_csv(sub / 'matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'], expanded_scores())
    uf, accepted = cluster(groups, scored)
    def expanded_accepted():
        for i, j, score in accepted:
            for a, b in product(groups[i].members, groups[j].members):
                yield {'id1': a['id'], 'id2': b['id'], 'score': f'{score:.6f}'}
    atomic_csv(sub / 'correspondences.csv', ['id1', 'id2', 'score'], expanded_accepted())
    fused, membership, provenance = [], [], []
    for _, ids in sorted(uf.members.items()):
        rows = [(groups[i].source, row) for i in ids for row in groups[i].members]
        cid = 'game_' + hashlib.sha1('|'.join(sorted(row['id'] for _, row in rows)).encode()).hexdigest()[:16]
        entity = {'_id': cid}
        for attr in attrs:
            value, support = choose_value(attr, rows)
            entity[attr] = value
            if value:
                provenance.append({'_id': cid, 'attribute': attr, 'record_ids': '|'.join(sorted(support))})
        fused.append(entity)
        membership.extend({'record_id': row['id'], 'source': source, 'cluster_id': cid} for source, row in rows)
    atomic_csv(sub / 'membership.csv', ['record_id', 'source', 'cluster_id'], membership)
    atomic_csv(sub / 'fused.csv', ['_id'] + attrs, fused)
    atomic_csv(sub / 'fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)
    stats = {
        'source_rows': {s: len(v) for s, v in records.items()},
        'groups': len(groups), 'group_candidates': len(candidates),
        'candidate_pairs': sum(len(groups[i].members)*len(groups[j].members) for i, j in candidates),
        'positive_group_decisions': sum(int(d) for _, _, _, d in scored),
        'accepted_group_pairs': len(accepted),
        'accepted_record_pairs': sum(len(groups[i].members)*len(groups[j].members) for i, j, _ in accepted),
        'entities': len(fused),
        'cluster_sizes': dict(sorted(Counter(Counter(r['cluster_id'] for r in membership).values()).items())),
        'accepted_by_source': dict(Counter(groups[i].source + '/' + groups[j].source for i, j, _ in accepted)),
    }
    atomic_text(root / 'work/stats.json', json.dumps(stats, indent=2))
    # This is an agent-authored, purposive error-analysis set, NOT ground truth
    # and NOT a held-out or independently labelled accuracy measurement.
    reviewed = list(csv.DictReader((root / 'work/review_labels.csv').open()))
    record_group = {row['id']: i for i, g in enumerate(groups) for row in g.members}
    candidate_set = set(candidates)
    accepted_set = {(i, j) for i, j, _ in accepted}
    review_counts = Counter()
    for row in reviewed:
        i, j = sorted([record_group[row['id1']], record_group[row['id2']]])
        label = row['label'] == '1'
        predicted = (i, j) in accepted_set
        review_counts['tp' if label and predicted else 'fn' if label else 'fp' if predicted else 'tn'] += 1
        if label:
            review_counts['positive_candidates'] += int((i, j) in candidate_set)
    review_stats = dict(review_counts)
    review_stats['n'] = len(reviewed)
    review_stats['precision'] = review_counts['tp'] / max(1, review_counts['tp'] + review_counts['fp'])
    review_stats['recall'] = review_counts['tp'] / max(1, review_counts['tp'] + review_counts['fn'])
    review_stats['warning'] = 'Agent-authored diagnostic judgments used during rule development; not independent accuracy.'
    atomic_text(root / 'work/review_results.json', json.dumps(review_stats, indent=2))
    # Compact group-level diagnostics: every row remains traceable to native ids.
    diagnostics = []
    accepted_set = {(i, j) for i, j, _ in accepted}
    for i, j, score, decision in scored:
        if score >= .64 and (groups[i].tkey != groups[j].tkey or not decision):
            a, b = groups[i], groups[j]
            diagnostics.append({'id1': a.members[0]['id'], 'id2': b.members[0]['id'], 'source1': a.source, 'source2': b.source,
                'title1': a.title, 'title2': b.title, 'platform': a.platform, 'years1': '|'.join(map(str, sorted(a.years))), 'years2': '|'.join(map(str, sorted(b.years))),
                'developer1': '|'.join(sorted(a.devs)), 'developer2': '|'.join(sorted(b.devs)), 'score': f'{score:.6f}', 'decision': int(decision), 'accepted': int((i, j) in accepted_set)})
    atomic_csv(root / 'work/pair_diagnostics.csv', list(diagnostics[0]) if diagnostics else ['id1', 'id2'], diagnostics)
    report = f'''# Games integration

## Scope and reproducibility
One entity is one game on one specific platform. All {sum(stats['source_rows'].values()):,} input records are retained, including unmatched singletons. `work/rebuild.sh` regenerates all submission files offline using Python, NumPy, scikit-learn, and RapidFuzz. The source-title TF-IDF matrix is cached in `work/blocking_index.npz` with a title-row fingerprint; rebuild loads that artifact rather than refitting vocabulary or IDF. `work/prepare_index.py` documents the development-only preparation and is not called by rebuild. No network access or training occurs during rebuild. No external game information, pretrained models, external labels, or evaluation data are used. CUDA availability was checked (available); this pipeline uses the CPU.

## Schema matching
Metadata and the observed column values establish {sum(map(len, MAPPING.values()))} explicit source-to-target mappings. Native source identifiers map to `id`; sales volume has no target attribute and is not mapped. Each source's own native identifiers are retained verbatim throughout every phase.

## Normalization
Unicode/HTML/whitespace cleanup; taxonomy-aware console aliases (including PC/Windows, Sony/Nintendo/Sega abbreviations, mobile operating systems, and retro systems); valid ISO year dates; bounded numeric scores with integer critic scores; ESRB K-A to E; and DBpedia company/franchise disambiguator cleanup. Missing values remain empty. Genre arrays use sorted `|`-separated labels, with canonical synonyms, meaningful non-exhaustive subgenres, and their applicable taxonomy parents. Non-genre camera, era, and generic descriptors are removed. Arrays are limited to the schema's ten items, prioritizing taxonomy parents and recognized subgenres. Platform names erroneously appearing as DBpedia studios are treated as missing rather than company names. Normalization outputs contain every original row and the full target schema. Match-only title keys remove resource disambiguators and punctuation and reconcile Roman sequel numerals; displayed titles are preserved.

## Blocking
DBpedia repeats independent date/developer/genre assertions for a title/platform. Identical DBpedia title/platform assertions are grouped internally (not title-only); aggregate list articles and unknown-platform rows are not deduplicated as if they were individual platform-specific games. Sales rows with the same title/platform/developer/scores/ESRB are treated as duplicate observations, even when their reported years differ. Blocking combines cross-source exact normalized titles (even across different platforms), bidirectional top-10 character TF-IDF neighbors within platform, shared platform-specific rare tokens, and developer/year/platform blocks for regional aliases. Every original-record pair expanded from these groups is written, without sampling. There are {stats['group_candidates']:,} group pairs / {stats['candidate_pairs']:,} original-record candidate pairs.

## Matching
Deterministic title character and token similarities, numeral agreement, developer similarity, release-year proximity, and title disambiguation hints. A known platform conflict is a hard rejection; an unknown platform is not guessed into one of several possible hardware entities. Exact title matches tolerate DBpedia date disagreement because its dates are independent assertions. Developer contradictions lower confidence to distinguish named remakes. Nonexact names require stronger combined evidence, with limited edition/subtitle containment rules. Digits embedded in titles (for example 2K8 versus 2K9) are checked as well as standalone numerals; expansions and episode names are not automatically equated with the base game. Regional sales date disagreements can be overridden by matching title, studio and critic scores. Every candidate is scored and its pre-refinement decision is submitted. Scores are rule-based confidence/ranking values, not externally calibrated probabilities.

## Refinement and membership
Process proposed edges in decreasing confidence. Enforce one distinct title/platform group per source, consistent known platforms, and cross-cluster title compatibility to avoid transitive chaining. Original DBpedia assertion rows within a group remain members of the same entity. Correspondences are precisely the accepted cross-source edges, expanded to native rows, not cluster closure. Singleton groups remain in membership. Cluster ids are hashes of the sorted native member ids and fusion is keyed directly by these same ids.

## Fusion
Use platform-specific Metacritic evidence first for titles, dates, developers, ratings, and scores; sales supplies publishers and fallback fields; DBpedia supplies series and remaining fields. Within a selected source use the modal nonempty value, with deterministic lexical tie-breaking (earliest modal date). Genres are unioned across members including taxonomy parents. Do not infer scores, publishers, or companies from unrelated platform entities. Full per-value member provenance is supplied.

## Measurements and limitations
Source counts: {json.dumps(stats['source_rows'], sort_keys=True)}. Accepted group edges: {stats['accepted_group_pairs']:,}; original-record edges: {stats['accepted_record_pairs']:,}; output entities: {stats['entities']:,}. Cluster-size histogram: `{json.dumps(stats['cluster_sizes'], sort_keys=True)}`. Internal diagnostics include source coverage, duplicate distributions, title-variant pair inspection, and complete candidate/edge containment. These are structural and source-only checks, not independently measured accuracy. A purposive set of {review_stats['n']} agent-authored title-variant/near-negative judgments is saved in `work/review_labels.csv` and was used during rule development, not held out. Final accepted-edge agreement with those judgments: {json.dumps(review_stats, sort_keys=True)}. This is a development diagnostic, not a benchmark estimate. There are no independent labels, so true precision, recall, and benchmark correctness are unknown. Remaining weaknesses include regional title aliases, editions versus remakes, absent platform values, DBpedia list articles and cross-product dates, and source disagreement about studios or historical user ratings. `work/validate_outputs.py` additionally checks all native-id sets, one membership per record, all candidate/score/accepted joins, score ranges, integer formats, all schema length/date/array limits, fused ids, and absence of known platform conflicts. The supplied self-check validates output contracts and joins, not semantic correctness.
'''
    atomic_text(sub / 'report.md', report)
    print(json.dumps(stats, indent=2), flush=True)


if __name__ == '__main__':
    main()
