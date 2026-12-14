The files of workspace/work/ and workspace/submission/ as the run left them (29 files; pylibs/, bin/ and __pycache__/ left out). 12 files follow in full, each line with its number; then one line of facts per other file (17).
<<<FILE work/rebuild.sh (6 lines)>>>
   1 #!/bin/sh
   2 set -eu
   3 ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
   4 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/pipeline.py" --root "$ROOT"
   5 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/work/validate_outputs.py"
   6 /work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python -I "$ROOT/scripts/self_check.py" "$ROOT"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/inspect_matches.py (70 lines)>>>
   1 import csv
   2 import importlib.util
   3 import json
   4 import sys
   5 from collections import defaultdict
   6 from pathlib import Path
   7 from rapidfuzz import fuzz
   8 
   9 root = Path(__file__).resolve().parent.parent
  10 spec = importlib.util.spec_from_file_location('pipeline', root/'work/pipeline.py')
  11 p = importlib.util.module_from_spec(spec)
  12 sys.modules[spec.name] = p
  13 spec.loader.exec_module(p)
  14 records = {}
  15 for source in p.SOURCES:
  16     with (root/f'submission/normalization/{source}.csv').open() as handle:
  17         records[source] = list(csv.DictReader(handle))
  18 groups = p.make_groups(records)
  19 lookup = {row['id']: g for g in groups for row in g.members}
  20 membership = {r['record_id']: r['cluster_id'] for r in csv.DictReader((root/'submission/membership.csv').open())}
  21 labels = list(csv.DictReader((root/'work/review_labels.csv').open()))
  22 confusion = defaultdict(int)
  23 print('REVIEW DISAGREEMENTS')
  24 for r in labels:
  25     a, b = lookup[r['id1']], lookup[r['id2']]
  26     score, decision = p.score_pair(a, b)
  27     label = r['label'] == '1'
  28     predicted = membership[r['id1']] == membership[r['id2']]
  29     confusion['TP' if label and predicted else 'FN' if label else 'FP' if predicted else 'TN'] += 1
  30     if label != predicted:
  31         print(r['id1'], r['id2'], r['label'], f'{score:.4f}', decision, a.title, ' / ', b.title)
  32 print(dict(confusion))
  33 # Strong metadata agreements for inspecting potential regional naming variants.
  34 index = defaultdict(list)
  35 for a in groups:
  36     if a.source == 'metacritic':
  37         for dev in a.devs:
  38             for year in a.years:
  39                 index[a.platform, dev, year].append(a)
  40 potential = []
  41 seen = set()
  42 for b in groups:
  43     if b.source != 'sales':
  44         continue
  45     br = b.members[0]
  46     bc = int(br['criticScore'])
  47     for dev in b.devs:
  48         for year in b.years:
  49             for a in index[b.platform, dev, year]:
  50                 ar = a.members[0]
  51                 if not ar['criticScore'] or abs(int(ar['criticScore'])-bc) > 1:
  52                     continue
  53                 if ar['userScore'] and br['userScore'] and abs(float(ar['userScore'])-float(br['userScore'])) > .5:
  54                     continue
  55                 if membership[ar['id']] == membership[br['id']]:
  56                     continue
  57                 score, decision = p.score_pair(a,b)
  58                 if score > .9:
  59                     continue
  60                 pair = (ar['id'], br['id'])
  61                 if pair in seen:
  62                     continue
  63                 seen.add(pair)
  64                 potential.append({'id1': ar['id'], 'id2': br['id'], 'title1': a.title, 'title2': b.title, 'platform': a.platform,
  65                     'year': str(year), 'developer': dev, 'critic1': ar['criticScore'], 'critic2': br['criticScore'],
  66                     'user1': ar['userScore'], 'user2': br['userScore'], 'score': f'{score:.4f}'})
  67 p.atomic_csv(root/'work/metadata_alias_review.csv', list(potential[0]) if potential else ['id1','id2'], potential)
  68 print('POTENTIAL ALIASES',len(potential))
  69 for r in potential:
  70     print(r)
<<<END FILE work/inspect_matches.py>>>
<<<FILE work/pipeline.py (793 lines)>>>
   1 #!/usr/bin/env python3
   2 """Deterministic, source-only game/platform integration."""
   3 import argparse
   4 import csv
   5 import hashlib
   6 import html
   7 import json
   8 import math
   9 import os
  10 import re
  11 import unicodedata
  12 from collections import Counter, defaultdict
  13 from dataclasses import dataclass, field
  14 from itertools import combinations, product
  15 from pathlib import Path
  16 
  17 import numpy as np
  18 from rapidfuzz import fuzz
  19 from scipy.sparse import load_npz
  20 
  21 PYTHON = '/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'
  22 SOURCES = ['dbpedia', 'metacritic', 'sales']
  23 MAPPING = {
  24     'dbpedia': {'wiki_ref': 'id', 'title': 'name', 'launch_yr': 'releaseYear', 'studio': 'developer', 'system': 'platform', 'genre': 'genres', 'franchise': 'series'},
  25     'metacritic': {'mc_id': 'id', 'game_title': 'name', 'year_published': 'releaseYear', 'made_by': 'developer', 'console': 'platform', 'genres': 'genres', 'press_rating': 'criticScore', 'player_rating': 'userScore', 'age_rating': 'ESRB'},
  26     'sales': {'rec_id': 'id', 'prod_title': 'name', 'launch_dt': 'releaseYear', 'studio': 'developer', 'dist': 'publisher', 'hw': 'platform', 'genre': 'genres', 'press_score': 'criticScore', 'comm_rating': 'userScore', 'age_classification': 'ESRB'},
  27 }
  28 ROMAN = dict(zip(['ii', 'iii', 'iv', 'v', 'vi', 'vii', 'viii', 'ix', 'x', 'xi', 'xii', 'xiii', 'xiv', 'xv', 'xvi', 'xvii', 'xviii', 'xix', 'xx', 'xxi', 'xxii', 'xxiii', 'xxiv', 'xxv'], map(str, range(2, 26))))
  29 NUMBER_WORDS = dict(zip(['zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'], map(str, range(10))))
  30 
  31 
  32 def clean(value):
  33     value = html.unescape(str(value or '')).strip()
  34     value = unicodedata.normalize('NFC', value)
  35     return re.sub(r'\s+', ' ', value)
  36 
  37 
  38 def key(value):
  39     value = unicodedata.normalize('NFKD', clean(value)).encode('ascii', 'ignore').decode().lower()
  40     value = value.replace('&', ' and ').replace('’', '').replace("'", '')
  41     return ' '.join(re.findall(r'[a-z0-9]+', value))
  42 
  43 
  44 PLATFORMS = {}
  45 
  46 def aliases(canonical, *variants):
  47     for variant in (canonical,) + variants:
  48         PLATFORMS[key(variant)] = canonical
  49 
  50 
  51 aliases('PlayStation', 'Playstation', 'PS', 'PS1', 'PSX', 'Sony PlayStation')
  52 for n in range(2, 6):
  53     aliases(f'PlayStation {n}', f'PS{n}', f'Sony PlayStation {n}')
  54 aliases('PlayStation Portable (PSP)', 'PlayStation Portable', 'PSP', 'PlayStation Potable')
  55 aliases('PlayStation Vita', 'PS Vita', 'PSV', 'Playstation VitaR', 'PlayStation TV')
  56 aliases('Xbox', 'Xbox (console)')
  57 aliases('Xbox 360', 'X360', 'XBox360', 'Xbox 360 (console)', 'Xbox Live Arcade')
  58 aliases('Xbox One', 'XOne', 'XBOne')
  59 aliases('Xbox Series X', 'Xbox Series X/S', 'Xbox Series X and Series S', 'Xbox Series', 'XSX')
  60 aliases('Nintendo Switch', 'Switch', 'NS')
  61 aliases('Nintendo GameCube', 'GameCube', 'GC', 'GCN')
  62 aliases('Nintendo DS', 'DS', 'NDS')
  63 aliases('Nintendo DSi', 'DSi', 'DSiWare', 'List of DSiWare games and applications')
  64 aliases('Nintendo 3DS', '3DS', '3DS family')
  65 aliases('New Nintendo 3DS', 'New 3DS')
  66 aliases('Nintendo 64', 'N64', 'IQue Player')
  67 aliases('Nintendo Entertainment System (NES)', 'NES', 'Nintendo Entertainment System', 'Family Computer', 'Famicom', 'Famicom/Nintendo Entertainment System')
  68 aliases('Super Nintendo (SNES)', 'Super Nintendo', 'SNES', 'Super Famicom', 'SNintendo Entertainment System', 'Super Nintendo Entertainment System')
  69 aliases('Wii U', 'WiiU', 'Wii U Virtual Console')
  70 aliases('Wii', 'WiiWare', 'Wii Virtual Console')
  71 aliases('Game Boy', 'GB')
  72 aliases('Game Boy Color', 'GBC')
  73 aliases('Game Boy Advance', 'GBA')
  74 aliases('Sega Dreamcast', 'DC', 'Dreamcast')
  75 aliases('Sega Saturn', 'Saturn')
  76 aliases('Sega Genesis / Mega Drive', 'Genesis', 'Sega Genesis', 'Mega Drive', 'Sega Mega Drive', 'Sega Megadrive', 'Mega Drive/Genesis', 'Sega Mega Drive/Genesis', 'Sega Genesis/Mega Drive', 'Sega Mega Drive/Sega Genesis')
  77 aliases('Sega Master System', 'Master System', 'Sega Mark III')
  78 aliases('Sega Game Gear', 'Game Gear', 'GG')
  79 aliases('macOS', 'Mac OS X', 'MacOS', 'OS X', 'Mac OS', 'Macintosh', 'Classic Mac OS', 'Apple Macintosh', 'Apple Mac', 'Macintosh operating systems', 'OS/X')
  80 aliases('Linux / SteamOS', 'Linux', 'SteamOS')
  81 aliases('Windows PC', 'PC', 'Microsoft Windows', 'Windows', 'Personal computer', 'IBM PC', 'IBM PC compatible', 'IBM Personal Computer', 'Windows PC', 'PC/AT', 'PC AT', 'Desktop Computer', 'Laptop', 'Games for Windows – Live')
  82 aliases('iOS (iPhone)', 'IOS', 'IOS (Apple)', 'IPhone', 'IPhone OS', 'Apple iOS', 'Apple iPhone')
  83 aliases('iPadOS (iPad)', 'IPadOS', 'IPad', 'IPad 2')
  84 aliases('Android', 'Android (operating system)', 'Android (OS)', 'Android OS', 'Android Operating System')
  85 aliases('Google Stadia', 'Stadia')
  86 aliases('Arcade Cabinet', 'Arcade game', 'Arcade video game', 'Arcade Game', 'Video arcade', 'Amusement arcade', 'Arcade cabinet', 'Video game arcade cabinet', 'Arcade games')
  87 aliases('DOS', 'MS-DOS', 'IBM PC DOS')
  88 aliases('Amiga', 'Commodore Amiga', 'AmigaOS', 'Amiga OS')
  89 aliases('Sega CD', 'Sega Mega-CD', 'Mega CD', 'Mega-CD')
  90 aliases('Sega 32X', '32X')
  91 aliases('TurboGrafx-16', 'PC Engine', 'PC-Engine', 'PC Engine/TurboGrafx-16')
  92 aliases('TurboGrafx-CD', 'PC Engine CD-ROM²', 'PC Engine CD', 'PC Engine CD-ROM', 'TurboGrafx CD', 'PC Engine Super CD-ROM²', 'Super CD-ROM² System')
  93 aliases('PC-98', 'NEC PC-9801', 'PC-9800 series', 'PC-9801', 'NEC PC-98', 'PC-9821', 'NEC PC9801', 'PC-9800')
  94 aliases('PC-88', 'NEC PC-8801', 'PC-8801', 'PC-8800 series', 'NEC PC-88', 'PC8801')
  95 aliases('Sharp X68000', 'X68000')
  96 aliases('Sharp X1', 'X1 (computer)')
  97 aliases('FM Towns', 'FM-Towns')
  98 aliases('Famicom Disk System', 'Family Computer Disk System')
  99 aliases('N-Gage', 'N-Gage (device)', 'Nokia N-Gage')
 100 aliases('N-Gage (service)', 'N-Gage 2.0')
 101 aliases('3DO Interactive Multiplayer', '3DO')
 102 aliases('Neo Geo AES', 'Neo Geo (system)', 'Neo Geo (console)')
 103 aliases('Neo Geo Pocket Color', 'Neo-Geo Pocket Color')
 104 aliases('Neo Geo Pocket', 'Neo-Geo Pocket')
 105 aliases('Web browser', 'Browser game', 'Internet Browser', 'Web Browser', 'Web app')
 106 aliases('Mobile phone', 'Mobile game', 'Mobile Phones', 'Mobile games', 'Phone', 'Cellphone', 'Mobile gaming', 'Mobile computing', 'Mobile device', 'Smartphone')
 107 aliases('iPod', 'Apple iPod', 'IPod games', 'IPod game')
 108 aliases('Philips CD-i', 'CD-i')
 109 aliases('Nintendo Game & Watch', 'Game & Watch', 'Game and Watch')
 110 aliases('Atari Lynx', 'Lynx (video game console)')
 111 aliases('Apple II', 'Apple II series')
 112 aliases('Atari 8-bit family', 'Atari 8-bit')
 113 aliases('Java ME', 'Java Platform, Micro Edition', 'Java Micro Edition', 'J2ME')
 114 aliases('Commodore VIC-20', 'VIC-20')
 115 aliases('Commodore CDTV', 'Amiga CDTV')
 116 aliases('Oculus Quest 2', 'Meta Quest 2')
 117 
 118 
 119 def platform(value):
 120     value = clean(value)
 121     k = key(value)
 122     if k in PLATFORMS:
 123         return PLATFORMS[k]
 124     if re.match(r'^(microsoft )?windows (95|98|2000|xp|vista|7|8|8 1|10|3|nt|me|9x|server)', k) and not any(x in k for x in ['mobile', 'phone', 'mixed']):
 125         return 'Windows PC'
 126     if k.startswith('mac os '):
 127         return 'macOS'
 128     if k.startswith('ios ') or k.startswith('iphone os '):
 129         return 'iOS (iPhone)'
 130     if k.startswith('android ') and re.search(r'\d', k):
 131         return 'Android'
 132     return value
 133 
 134 
 135 # Canonical genre parents plus informative non-exhaustive genre labels.
 136 GENRE_ALIASES = {
 137     'action adventure': 'Action-Adventure', 'role playing': 'Role-Playing Game (RPG)',
 138     'roleplaying': 'Role-Playing Game (RPG)', 'rpg': 'Role-Playing Game (RPG)',
 139     'platform': 'Platformer', 'platforming': 'Platformer',
 140     'misc': 'Miscellaneous', 'sim': 'Simulation', 'driving': 'Racing',
 141     'music': 'Rhythm / Music', 'rhythm': 'Rhythm / Music',
 142     'party': 'Party / Social', 'party minigame': 'Party / Social',
 143     'board card': 'Card & Board', 'board card game': 'Card & Board',
 144     'open world': 'Open World', 'beat em up': "Beat 'em Up / Hack and Slash",
 145     'hack and slash': "Beat 'em Up / Hack and Slash", 'hack slash': "Beat 'em Up / Hack and Slash",
 146     'hack n slash': "Beat 'em Up / Hack and Slash", 'hack nslash': "Beat 'em Up / Hack and Slash",
 147     'shoot em up': "Shoot 'em Up (Shmup)", 'shootem up': "Shoot 'em Up (Shmup)",
 148     'first person shooter': 'First-Person Shooter (FPS)', 'third person shooter': 'Third-Person Shooter (TPS)',
 149     'action role playing': 'Action RPG', 'action rpg': 'Action RPG',
 150     'tactical role playing': 'Tactical RPG', 'strategy role playing': 'Tactical RPG',
 151     'tactical rpg': 'Tactical RPG', 'console style rpg': 'JRPG (Japanese RPG)',
 152     'japanese style': 'JRPG (Japanese RPG)', 'western style': 'WRPG (Western RPG)',
 153     'pc style rpg': 'CRPG', 'real time strategy': 'Real-Time Strategy (RTS)',
 154     'turn based strategy': 'Turn-Based Strategy (TBS)',
 155     'mmorpg': 'MMORPG', 'massively multiplayer online role playing': 'MMORPG',
 156     'massively multiplayer online real time strategy': 'Real-Time Strategy (RTS)',
 157     'multiplayer online battle arena': 'MOBA (Multiplayer Online Battle Arena)',
 158     'moba': 'MOBA (Multiplayer Online Battle Arena)',
 159     'construction and management simulation': 'Construction & Management',
 160     'city building': 'City Builder', 'city simulator': 'City Builder',
 161     'sim racing': 'Simulation Racing', 'racing simulation': 'Simulation Racing',
 162     'life simulation': 'Life Simulation', 'virtual life': 'Life Simulation',
 163     'business tycoon': 'Business Simulation', 'business simulation': 'Business Simulation',
 164     'edutainment': 'Educational', 'educational software': 'Educational',
 165     'graphic adventure': 'Graphic Adventure', 'interactive fiction': 'Interactive Fiction',
 166     'visual novels': 'Visual Novel', 'point and click adventure': 'Point-and-Click',
 167     'point and click': 'Point-and-Click', 'puzzle platform': 'Puzzle Platformer',
 168     'platform adventure': 'Metroidvania', 'puzzle adventure': 'Puzzle Adventure',
 169     'soccer': 'Football (Soccer)', 'association football': 'Football (Soccer)',
 170     'football': 'American Football', 'ice hockey': 'Hockey',
 171     'professional wrestling': 'Wrestling', 'snowboarding': 'Snowboarding / Skiing',
 172     'skiing': 'Snowboarding / Skiing', 'skate skateboard': 'Skateboarding',
 173     'sport': 'Sports', 'sports management': 'Sports Management',
 174     'card battle': 'Digital Card Game', 'card': 'Digital Card Game',
 175     'board': 'Digital Board Game', 'board games': 'Digital Board Game',
 176     'collectible card': 'Collectible Card Game (CCG)', 'digital collectible card': 'Collectible Card Game (CCG)',
 177     'trading card': 'Trading Card Game (TCG)', 'gambling': 'Casino / Gambling',
 178     'quiz': 'Trivia / Quiz', 'trivia': 'Trivia / Quiz', 'trivia game show': 'Trivia / Quiz',
 179     'minigame': 'Minigame Collection', 'minigames': 'Minigame Collection',
 180     'mini game': 'Minigame Collection', 'exergaming': 'Sports', 'exergame': 'Sports',
 181     'exercise fitness': 'Sports', 'fitness': 'Sports',
 182     'fishing': 'Fishing Simulation', 'hunting': 'Hunting Simulation',
 183     'dance': 'Dance Game', 'dancing': 'Dance Game',
 184     'flight simulator': 'Flight Simulation', 'combat flight simulator': 'Flight Simulation',
 185     'combat flight simulation': 'Flight Simulation', 'space flight simulator': 'Space Simulation',
 186     'vehicle simulation': 'Vehicle Simulation', 'train simulator': 'Train Simulation',
 187     'dating sim': 'Dating Simulation', 'digital pet': 'Virtual Pet', 'pet raising simulation': 'Virtual Pet',
 188     'virtual pet': 'Virtual Pet', 'dungeon crawl': 'Dungeon Crawler',
 189     'roguelike': 'Roguelike / Roguelite', 'rogue like': 'Roguelike / Roguelite',
 190     'roguelite': 'Roguelike / Roguelite', 'rogue lite': 'Roguelike / Roguelite',
 191     'wargame': 'Wargame', 'computer wargame': 'Wargame',
 192     'interactive film': 'Interactive Movie', 'fmv': 'Interactive Movie',
 193     'horror fiction': 'Horror', 'psychological horror': 'Psychological Horror',
 194     'sandbox': 'Sandbox', 'stealth': 'Stealth', 'survival': 'Survival',
 195     'scifi': 'Sci-Fi', 'sci fi': 'Sci-Fi', 'science fiction': 'Sci-Fi',
 196 }
 197 
 198 
 199 GENRE_PARENTS = {'Action', 'Adventure', 'Action-Adventure', 'Role-Playing Game (RPG)', 'Simulation', 'Strategy', 'Sports', 'Racing', 'Puzzle', 'Rhythm / Music', 'Horror', 'Card & Board', 'Educational', 'Party / Social'}
 200 GENRE_DESCRIPTORS = {'General', '2D', '3D', 'First-Person', 'Third-Person', 'Modern', 'Historic', 'Fantasy', 'Sci-Fi', 'Traditional', 'Alternative', 'Individual', 'Team', 'Virtual', 'Other', 'Linear', 'Scrolling', 'Vertical', 'Horizontal', 'Static', 'Mission-based', 'Career', 'Command', 'Military', 'WWII', 'WWI', 'On-foot'}
 201 
 202 
 203 def encode_genres(values):
 204     values = set(values) - GENRE_DESCRIPTORS - {''}
 205     selected = sorted(values, key=lambda v: (0 if v in GENRE_PARENTS else 1 if v in GENRE_ALIASES.values() else 2, v))[:10]
 206     return '|'.join(sorted(selected))
 207 
 208 
 209 def genre_labels(raw, source):
 210     output = set()
 211     for value in raw.split(',') if source == 'metacritic' else [raw]:
 212         value = clean(value)
 213         if not value:
 214             continue
 215         k = key(value)
 216         k = re.sub(r'\b(video games?|games?|video)\b', '', k)
 217         k = re.sub(r'\s+', ' ', k).strip()
 218         if k.startswith('list of '):
 219             k = k[8:]
 220         label = GENRE_ALIASES.get(k)
 221         if not label:
 222             label = {'action': 'Action', 'adventure': 'Adventure', 'sports': 'Sports', 'racing': 'Racing', 'strategy': 'Strategy', 'simulation': 'Simulation', 'puzzle': 'Puzzle', 'horror': 'Horror', 'educational': 'Educational', 'fighting': 'Fighting', 'shooter': 'Shooter'}.get(k)
 223         if not label:
 224             # The genre taxonomy is explicitly non-exhaustive.
 225             label = value
 226             label = re.sub(r' (?:video )?games?$', '', label, flags=re.I)
 227         output.add(label)
 228         lk = key(label)
 229         if any(x in lk for x in ['role playing', 'rpg', 'roguel', 'dungeon crawl']):
 230             output.add('Role-Playing Game (RPG)')
 231         if any(x in lk for x in ['shooter', 'shoot em', 'platform', 'fighting', 'beat em', 'hack and slash', 'stealth', 'survival', 'run and gun', 'bullet hell', 'brawler']):
 232             output.add('Action')
 233         if any(x in lk for x in ['adventure', 'visual novel', 'interactive fiction', 'interactive movie', 'point and click', 'walking simulator', 'text adventure']):
 234             if label != 'Action-Adventure':
 235                 output.add('Adventure')
 236         if label == 'Action-Adventure' or lk in ['open world', 'sandbox', 'metroidvania', 'immersive sim']:
 237             output.add('Action-Adventure')
 238         if any(x in lk for x in ['puzzle', 'tile matching', 'block kuzushi', 'breakout', 'pinball', 'maze', 'nonogram']):
 239             output.add('Puzzle')
 240         if any(x in lk for x in ['strategy', 'tactics', 'wargame', 'tower defense', 'moba', '4x', 'auto battler']):
 241             output.add('Strategy')
 242         if any(x in lk for x in ['simulation', 'simulator', 'city builder', 'construction', 'management', 'tycoon', 'virtual pet', 'dating sim', 'god game']):
 243             output.add('Simulation')
 244         if any(x in lk for x in ['racing', 'kart racer', 'driving', 'vehicular combat', 'car combat', 'formula one']):
 245             output.add('Racing')
 246         if any(x in lk for x in ['sports', 'football', 'basketball', 'baseball', 'hockey', 'golf', 'tennis', 'cricket', 'wrestling', 'boxing', 'billiard', 'skateboard', 'snowboard', 'rugby', 'bowling', 'athletics', 'surfing', 'volleyball', 'aerobics']):
 247             output.add('Sports')
 248         if any(x in lk for x in ['rhythm', 'music', 'dance', 'dancing', 'karaoke']):
 249             output.add('Rhythm / Music')
 250         if any(x in lk for x in ['card', 'board', 'casino', 'gambling', 'poker', 'chess', 'shogi', 'mahjong']):
 251             output.add('Card & Board')
 252         if any(x in lk for x in ['party', 'minigame', 'social deduction']):
 253             output.add('Party / Social')
 254         if 'horror' in lk:
 255             output.add('Horror')
 256     # Infer compound Metacritic genre descriptors without discarding originals.
 257     k = key(raw)
 258     if 'shooter' in k and 'first person' in k:
 259         output.add('First-Person Shooter (FPS)')
 260     if 'shooter' in k and 'third person' in k:
 261         output.add('Third-Person Shooter (TPS)')
 262     if 'strategy' in k and 'real time' in k:
 263         output.add('Real-Time Strategy (RTS)')
 264     if 'strategy' in k and 'turn based' in k:
 265         output.add('Turn-Based Strategy (TBS)')
 266     return encode_genres(output)
 267 
 268 
 269 def company(value):
 270     value = clean(value)
 271     # DBpedia qualifiers are resource disambiguators, not company names.
 272     value = re.sub(r'\s*\((?:company|video game company|developer|game developer|video game developer|studio)\)$', '', value, flags=re.I)
 273     return value
 274 
 275 
 276 def normalize(row, source, attrs):
 277     out = dict.fromkeys(attrs, '')
 278     for old, new in MAPPING[source].items():
 279         value = row[old]
 280         if new == 'platform':
 281             value = platform(value)
 282         elif new == 'genres':
 283             value = genre_labels(value, source)
 284         elif new in ['developer', 'publisher']:
 285             value = company(value)
 286             if source == 'dbpedia' and new == 'developer' and (key(value) in PLATFORMS or key(value) in {'blackberry', 'ouya', 'symbian', 'onlive'}):
 287                 value = ''
 288         elif new == 'releaseYear':
 289             match = re.search(r'\b((?:19|20)\d{2})\b', value)
 290             value = match[1] + '-01-01' if match and 1960 <= int(match[1]) <= 2024 else ''
 291         elif new in ['criticScore', 'userScore']:
 292             try:
 293                 n = float(value)
 294                 value = str(round(n)) if new == 'criticScore' and 0 <= n <= 100 else (f'{n:g}' if new == 'userScore' and 0 <= n <= 10 else '')
 295             except ValueError:
 296                 value = ''
 297         elif new == 'ESRB':
 298             value = {'K-A': 'E'}.get(clean(value), clean(value))
 299             if value not in {'E', 'E10+', 'T', 'M', 'AO', 'RP', 'RP-LM17'}:
 300                 value = ''
 301         elif new == 'series':
 302             value = re.sub(r'\s*\((?:video game series|series|franchise|video games)\)$', '', clean(value), flags=re.I)
 303             value = re.sub(r'^List of ', '', value, flags=re.I)
 304             value = re.sub(r' video games$', '', value, flags=re.I)
 305         else:
 306             value = clean(value)
 307         out[new] = value
 308     return out
 309 
 310 
 311 def title_key(title):
 312     title = clean(title)
 313     title = re.sub(r'\s*\((?:(?:19|20)\d{2} )?(?:video game|computer game|arcade game|game|video games)\)', '', title, flags=re.I)
 314     title = re.sub(r'\s*\((?:19|20)\d{2}\)', '', title)
 315     title = re.sub(r'\s*\((?:Live Arcade|Xbox Live Arcade|PSN|WiiWare|DSiWare)\)', '', title, flags=re.I)
 316     title = re.sub(r'\s*:?\s+the video\s*game$', '', title, flags=re.I)
 317     k = key(title)
 318     # Arabic/Roman sequel equivalence, punctuation/possessives and common abbreviations.
 319     tokens = [ROMAN.get(w, NUMBER_WORDS.get(w, w)) for w in k.split()]
 320     tokens = ['1' if w == 'i' and i > 0 else w for i, w in enumerate(tokens)]
 321     k = ' '.join(tokens)
 322     k = re.sub(r'\b(?:tom clancys|disneys|disney pixars|disney pixar|walt disney pictures|disney|nickelodeon|dreamworks|marvels)\b\s*', '', k)
 323     k = re.sub(r'\bcrime scene investigation\b', '', k)
 324     k = re.sub(r'\bversus\b', 'vs', k)
 325     k = re.sub(r'\bphilosophers stone\b', 'sorcerers stone', k)
 326     k = re.sub(r'\bgoty\b', 'game of the year', k)
 327     k = re.sub(r'\bhd\s+remaster(?:ed)?\b', 'hd', k)
 328     k = re.sub(r'^the ', '', k)
 329     return re.sub(r'\s+', ' ', k).strip()
 330 
 331 
 332 def developer_keys(value):
 333     parts = re.split(r'[,|;/]', value)
 334     out = set()
 335     for part in parts:
 336         k = key(part)
 337         k = re.sub(r'\b(?:incorporated|inc|ltd|limited|llc|co|corporation|corp)\b', '', k)
 338         k = re.sub(r'\s+', ' ', k).strip()
 339         k = {'from software': 'fromsoftware', 'ea black box': 'black box', 'core design': 'core design', 'sony computer entertainment': 'sce', 'sony computer entertainment america': 'sce', 'nintendo ead': 'nintendo entertainment analysis and development'}.get(k, k)
 340         if k:
 341             out.add(k)
 342     return out
 343 
 344 
 345 @dataclass
 346 class Group:
 347     source: str
 348     members: list
 349     title: str
 350     platform: str
 351     tkey: str = ''
 352     years: set = field(default_factory=set)
 353     devs: set = field(default_factory=set)
 354     hints: set = field(default_factory=set)
 355 
 356     def __post_init__(self):
 357         match_title = re.sub(r'\(([^()]*)\)', lambda m: '' if key(m[1]) in PLATFORMS and platform(m[1]) == self.platform else m[0], self.title)
 358         self.tkey = title_key(match_title)
 359         if self.platform == 'Nintendo 3DS':
 360             self.tkey = re.sub(r'\b3d\b', '', self.tkey)
 361             self.tkey = re.sub(r'\s+', ' ', self.tkey).strip()
 362         self.hints = set(int(x) for x in re.findall(r'\(((?:19|20)\d{2})(?: video game)?\)', self.title))
 363         for row in self.members:
 364             if row['releaseYear']:
 365                 self.years.add(int(row['releaseYear'][:4]))
 366             self.devs.update(developer_keys(row['developer']))
 367 
 368 
 369 def atomic_csv(path, fields, rows):
 370     path.parent.mkdir(parents=True, exist_ok=True)
 371     tmp = path.with_name(path.name + '.tmp')
 372     with tmp.open('w', newline='') as handle:
 373         writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
 374         writer.writeheader()
 375         writer.writerows(rows)
 376     os.replace(tmp, path)
 377 
 378 
 379 def atomic_text(path, content):
 380     path.parent.mkdir(parents=True, exist_ok=True)
 381     tmp = path.with_name(path.name + '.tmp')
 382     tmp.write_text(content)
 383     os.replace(tmp, path)
 384 
 385 
 386 def make_groups(records):
 387     groups = []
 388     for source in SOURCES:
 389         buckets = defaultdict(list)
 390         for row in records[source]:
 391             # DBpedia materializes independent genre/studio/date assertions.
 392             # Do not pretend aggregate list articles describe a single video game.
 393             if source == 'dbpedia' and row['platform'] and not row['name'].startswith('List of '):
 394                 group_key = (key(row['name']), row['platform'])
 395             elif source == 'sales':
 396                 group_key = (key(row['name']), row['platform'], row['developer'], row['criticScore'], row['userScore'], row['ESRB'])
 397             else:
 398                 group_key = (row['id'],)
 399             buckets[group_key].append(row)
 400         for rows in buckets.values():
 401             groups.append(Group(source, rows, rows[0]['name'], rows[0]['platform']))
 402     return groups
 403 
 404 
 405 def block(groups, root):
 406     pairs = set()
 407     # Exact normalized titles, including conflicting platforms: retain evidence
 408     # for explicit negative scoring and allow missing-platform records through.
 409     by_title = defaultdict(list)
 410     for i, g in enumerate(groups):
 411         by_title[g.tkey].append(i)
 412     for ids in by_title.values():
 413         for i, j in combinations(ids, 2):
 414             if groups[i].source != groups[j].source:
 415                 pairs.add((i, j))
 416     # Character TF-IDF nearest neighbors in each known platform. Sparse matrix
 417     # products are batched; top-k is in both directions for all source pairs.
 418     # The development-prepared index is a saved artifact. Rebuild performs no
 419     # vocabulary/IDF fitting or model training and verifies row alignment first.
 420     titles = [g.tkey for g in groups]
 421     fingerprint = hashlib.sha256(json.dumps(titles, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
 422     meta = json.loads((root / 'work/blocking_index_meta.json').read_text())
 423     assert fingerprint == meta['titles_sha256'], 'Saved blocking index is stale'
 424     matrix = load_npz(root / 'work/blocking_index.npz').tocsr()
 425     assert list(matrix.shape) == meta['shape']
 426     by_platform_source = defaultdict(list)
 427     for i, g in enumerate(groups):
 428         by_platform_source[g.platform, g.source].append(i)
 429     platforms = sorted({g.platform for g in groups})
 430     for plat in platforms:
 431         for sa, sb in combinations(SOURCES, 2):
 432             a = by_platform_source.get((plat, sa), [])
 433             b = by_platform_source.get((plat, sb), [])
 434             if not a or not b:
 435                 continue
 436             for left, right in [(a, b), (b, a)]:
 437                 target = matrix[right].T.tocsr()
 438                 for start in range(0, len(left), 256):
 439                     ids = left[start:start + 256]
 440                     sim = (matrix[ids] @ target).tocsr()
 441                     for rownum, gi in enumerate(ids):
 442                         lo, hi = sim.indptr[rownum:rownum+2]
 443                         values = sim.data[lo:hi]
 444                         indices = sim.indices[lo:hi]
 445                         keep = np.flatnonzero(values >= 0.15)
 446                         if len(keep) > 10:
 447                             keep = keep[np.argpartition(values[keep], -10)[-10:]]
 448                         for p in keep:
 449                             gj = right[indices[p]]
 450                             pairs.add((min(gi, gj), max(gi, gj)))
 451     # Studio/year blocks add candidates for regional title aliases even when
 452     # the two titles share no lexical tokens.
 453     by_studio_year = defaultdict(list)
 454     for i, g in enumerate(groups):
 455         if g.platform:
 456             for dev in g.devs:
 457                 for year in g.years:
 458                     by_studio_year[g.platform, dev, year].append(i)
 459     for ids in by_studio_year.values():
 460         if len(ids) <= 120:
 461             for i, j in combinations(ids, 2):
 462                 if groups[i].source != groups[j].source:
 463                     pairs.add((min(i, j), max(i, j)))
 464     # Rare tokens recover short or differently qualified/subtitled names.
 465     tokens = defaultdict(list)
 466     for i, g in enumerate(groups):
 467         for word in set(g.tkey.split()):
 468             if len(word) >= 3:
 469                 tokens[g.platform, word].append(i)
 470     for ids in tokens.values():
 471         if len(ids) <= 55:
 472             for i, j in combinations(ids, 2):
 473                 if groups[i].source != groups[j].source:
 474                     pairs.add((min(i, j), max(i, j)))
 475     return sorted(pairs)
 476 
 477 
 478 def dev_similarity(a, b):
 479     if not a.devs or not b.devs:
 480         return 0.0
 481     if a.devs & b.devs:
 482         return 1.0
 483     return max(fuzz.ratio(x, y) / 100 for x in a.devs for y in b.devs)
 484 
 485 
 486 def pair_features(a, b):
 487     x, y = a.tkey, b.tkey
 488     ratio = fuzz.ratio(x, y) / 100
 489     sort = fuzz.token_sort_ratio(x, y) / 100
 490     xt, yt = set(x.split()), set(y.split())
 491     intersection = xt & yt
 492     jaccard = len(intersection) / len(xt | yt) if xt | yt else 0
 493     contain = min(len(intersection) / max(1, len(xt)), len(intersection) / max(1, len(yt)))
 494     numx = set(re.findall(r'\d+', x))
 495     numy = set(re.findall(r'\d+', y))
 496     numbers = numx == numy
 497     yd = min((abs(i-j) for i in a.years for j in b.years), default=99)
 498     return ratio, sort, jaccard, contain, numbers, yd, dev_similarity(a, b)
 499 
 500 
 501 def score_pair(a, b):
 502     if a.platform and b.platform and a.platform != b.platform:
 503         return 0.001, False
 504     if not a.platform or not b.platform:
 505         # Unknown hardware cannot identify one specific platform entity.
 506         return 0.50 if a.tkey == b.tkey else .01, False
 507     r, ts, jac, contain, numbers, yd, dev = pair_features(a, b)
 508     exact = a.tkey == b.tkey
 509     compact = a.tkey.replace(' ', '') == b.tkey.replace(' ', '')
 510     if exact or compact:
 511         score = 0.965 + (0.015 if dev >= .92 else 0) + (0.012 if yd <= 1 else 0)
 512         if a.devs and b.devs and dev < .70:
 513             score -= .06
 514         # Scores and developer distinguish regional dates from named remakes.
 515         if a.source != 'dbpedia' and b.source != 'dbpedia' and yd > 2:
 516             ca = {int(row['criticScore']) for row in a.members if row['criticScore']}
 517             cb = {int(row['criticScore']) for row in b.members if row['criticScore']}
 518             cd = min((abs(x-y) for x in ca for y in cb), default=99)
 519             if dev >= .92 and (yd <= 6 or cd <= 1):
 520                 score -= .025
 521             else:
 522                 score -= .12
 523         if a.hints and b.hints and not a.hints & b.hints:
 524             return .10, False
 525         return min(.999, score), score >= .90
 526     # Expansion packs, numbered episodes and explicitly named spin-offs are
 527     # not equivalent to their parent title merely because all words overlap.
 528     words_a, words_b = set(a.tkey.split()), set(b.tkey.split())
 529     extra = words_a ^ words_b
 530     if extra & {'empires', 'ascension', 'vietnam', 'dawnguard', 'dragonborn'}:
 531         return .35, False
 532     if {'red', 'alert'} <= extra and min(len(words_a), len(words_b)) <= 3:
 533         return .35, False
 534     if ('episode' in words_a) != ('episode' in words_b):
 535         return .35, False
 536     if {'lost', 'empire'} <= (words_a & words_b) and 'immortals' in extra:
 537         return .35, False
 538     if 'sims' in words_a & words_b and extra & {'castaway', 'life', 'pet'} and ('stories' in words_a & words_b):
 539         return .35, False
 540     # Standalone year qualifiers are sometimes omitted by Metacritic.
 541     ay = re.sub(r'\b(?:19|20)\d{2}\b', '', a.tkey).replace(' ', '')
 542     by = re.sub(r'\b(?:19|20)\d{2}\b', '', b.tkey).replace(' ', '')
 543     one_year_qualifier = bool(re.search(r'\b(?:19|20)\d{2}\b', a.tkey)) != bool(re.search(r'\b(?:19|20)\d{2}\b', b.tkey))
 544     if ay == by and one_year_qualifier and dev >= .92 and yd == 0:
 545         return .94, True
 546     sim = max(r, ts * .99)
 547     # Edition and subtitle omissions need more supporting evidence than typos.
 548     score = .67 * sim + .12 * jac + .10 * dev + (.08 if yd == 0 else .055 if yd == 1 else .025 if yd == 2 else 0)
 549     if not numbers:
 550         score -= .14
 551     if sim >= .94 and numbers:
 552         score += .04
 553     if ts >= .97 and numbers:
 554         score += .035
 555     # Containment title variants occur due to regional names and disambiguation.
 556     small, large = sorted([set(a.tkey.split()), set(b.tkey.split())], key=len)
 557     extras = large - small
 558     stop = {'the', 'a', 'an', 'and', 'of', 'for', 'in', 'to', 's', 'game', 'edition', 'version', 'hd', 'remastered', 'remaster', 'definitive', 'ultimate', 'complete', 'anniversary', 'enhanced', 'deluxe', 'collectors', 'special', 'international', 'dx', 'directors', 'cut', 'goty'}
 559     qualified_edition = False
 560     if small <= large and numbers and len(small) >= 2:
 561         if extras <= stop and dev >= .70:
 562             score = max(score, .93 if yd <= 2 else .905)
 563             qualified_edition = True
 564         elif dev >= .95 and yd <= 1 and len(small) / len(large) >= .55:
 565             score = max(score, .91)
 566         elif a.source != 'dbpedia' and b.source != 'dbpedia' and dev >= .95 and yd <= 1:
 567             ca = {row['criticScore'] for row in a.members if row['criticScore']}
 568             cb = {row['criticScore'] for row in b.members if row['criticScore']}
 569             if ca & cb and len(small) / len(large) >= .35 and len(''.join(small)) >= 8:
 570                 score = max(score, .905)
 571                 qualified_edition = True
 572     if not numbers:
 573         score = min(score, .60)
 574     # Ignore articles when all remaining title words agree, not arbitrary
 575     # subtitles. This also covers 'The Galactic Circus Games' variants.
 576     content_a = words_a - {'a', 'an', 'the'}
 577     content_b = words_b - {'a', 'an', 'the'}
 578     if content_a == content_b and len(content_a) >= 2 and numbers:
 579         score = max(score, .94)
 580     if sim < .66 and not qualified_edition:
 581         score = min(score, .60)
 582     if a.hints and b.hints and not a.hints & b.hints:
 583         score = min(score, .2)
 584     if not a.platform or not b.platform:
 585         score -= .04
 586     return max(.001, min(.999, score)), score >= .87
 587 
 588 
 589 class UnionFind:
 590     def __init__(self, n):
 591         self.parent = list(range(n))
 592         self.members = {i: [i] for i in range(n)}
 593 
 594     def find(self, i):
 595         while self.parent[i] != i:
 596             self.parent[i] = self.parent[self.parent[i]]
 597             i = self.parent[i]
 598         return i
 599 
 600     def join(self, i, j):
 601         i, j = self.find(i), self.find(j)
 602         if i == j:
 603             return
 604         if i > j:
 605             i, j = j, i
 606         self.parent[j] = i
 607         self.members[i] += self.members.pop(j)
 608 
 609 
 610 def cluster(groups, scored):
 611     uf = UnionFind(len(groups))
 612     accepted = []
 613     for i, j, score, decision in sorted(scored, key=lambda p: (-p[2], p[0], p[1])):
 614         if not decision:
 615             continue
 616         ri, rj = uf.find(i), uf.find(j)
 617         if ri == rj:
 618             accepted.append((i, j, score))
 619             continue
 620         left, right = uf.members[ri], uf.members[rj]
 621         all_ids = left + right
 622         plats = {groups[k].platform for k in all_ids} - {''}
 623         if len(plats) > 1:
 624             continue
 625         sources = [groups[k].source for k in all_ids]
 626         # A source contributes at most one distinct title/platform group.
 627         if len(sources) != len(set(sources)):
 628             continue
 629         # Reject inconsistent transitive bridges rather than blindly taking CCs.
 630         if any(score_pair(groups[a], groups[b])[0] < .74 for a in left for b in right):
 631             continue
 632         uf.join(i, j)
 633         accepted.append((i, j, score))
 634     return uf, sorted(accepted)
 635 
 636 
 637 def choose_value(attribute, rows):
 638     priority = {
 639         'name': ['metacritic', 'sales', 'dbpedia'],
 640         'releaseYear': ['metacritic', 'sales', 'dbpedia'],
 641         'developer': ['metacritic', 'sales', 'dbpedia'],
 642         'platform': ['metacritic', 'sales', 'dbpedia'],
 643         'criticScore': ['metacritic', 'sales', 'dbpedia'],
 644         'userScore': ['metacritic', 'sales', 'dbpedia'],
 645         'ESRB': ['metacritic', 'sales', 'dbpedia'],
 646         'publisher': ['sales', 'metacritic', 'dbpedia'],
 647         'series': ['dbpedia', 'metacritic', 'sales'],
 648         'id': ['metacritic', 'sales', 'dbpedia'],
 649     }
 650     if attribute == 'genres':
 651         values = sorted({g for _, row in rows for g in row[attribute].split('|') if g})
 652         return encode_genres(values), [r['id'] for s, r in rows if r[attribute]]
 653     for source in priority[attribute]:
 654         candidates = [row[attribute] for s, row in rows if s == source and row[attribute]]
 655         if candidates:
 656             counter = Counter(candidates)
 657             # Dates in DBpedia are often independent assertions; earliest modal
 658             # year is a deterministic conservative default in DBpedia-only games.
 659             value = min(counter, key=lambda v: (-counter[v], v))
 660             support = [r['id'] for s, r in rows if r[attribute] == value]
 661             if attribute == 'name':
 662                 value = re.sub(r'\s*\((?:(?:19|20)\d{2} )?(?:video game|computer game|arcade game)\)$', '', value, flags=re.I)
 663             return value, support
 664     return '', []
 665 
 666 
 667 def main():
 668     parser = argparse.ArgumentParser()
 669     parser.add_argument('--root', type=Path, required=True)
 670     args = parser.parse_args()
 671     root = args.root
 672     sub = root / 'submission'
 673     attrs = list(json.loads((root / 'task/input/schemamatching/target_schema.json').read_text())['properties'])
 674     records = {}
 675     for source in SOURCES:
 676         with (root / f'task/input/data/{source}.csv').open(newline='') as handle:
 677             records[source] = [normalize(row, source, attrs) for row in csv.DictReader(handle)]
 678     atomic_csv(sub / 'sm_mapping.csv', ['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'],
 679                ({'source_dataset': source, 'source_column': a, 'target_dataset': 'Videogames', 'target_column': b, 'score': '1'} for source in SOURCES for a, b in MAPPING[source].items()))
 680     for source in SOURCES:
 681         atomic_csv(sub / f'normalization/{source}.csv', ['record_id'] + attrs,
 682                    ({'record_id': row['id'], **row} for row in records[source]))
 683     print('Normalized', {s: len(v) for s, v in records.items()}, flush=True)
 684     groups = make_groups(records)
 685     print('Groups', len(groups), Counter(g.source for g in groups), 'largest', max(len(g.members) for g in groups), flush=True)
 686     candidates = block(groups, root)
 687     print('Candidate groups', len(candidates), flush=True)
 688     def expanded_candidates():
 689         for i, j in candidates:
 690             for a, b in product(groups[i].members, groups[j].members):
 691                 yield {'id1': a['id'], 'id2': b['id']}
 692     atomic_csv(sub / 'blocking/candidates.csv', ['id1', 'id2'], expanded_candidates())
 693     scored = [(i, j, *score_pair(groups[i], groups[j])) for i, j in candidates]
 694     def expanded_scores():
 695         for i, j, score, decision in scored:
 696             for a, b in product(groups[i].members, groups[j].members):
 697                 yield {'id1': a['id'], 'id2': b['id'], 'score': f'{score:.6f}', 'decision': int(decision)}
 698     atomic_csv(sub / 'matching/scored_pairs.csv', ['id1', 'id2', 'score', 'decision'], expanded_scores())
 699     uf, accepted = cluster(groups, scored)
 700     def expanded_accepted():
 701         for i, j, score in accepted:
 702             for a, b in product(groups[i].members, groups[j].members):
 703                 yield {'id1': a['id'], 'id2': b['id'], 'score': f'{score:.6f}'}
 704     atomic_csv(sub / 'correspondences.csv', ['id1', 'id2', 'score'], expanded_accepted())
 705     fused, membership, provenance = [], [], []
 706     for _, ids in sorted(uf.members.items()):
 707         rows = [(groups[i].source, row) for i in ids for row in groups[i].members]
 708         cid = 'game_' + hashlib.sha1('|'.join(sorted(row['id'] for _, row in rows)).encode()).hexdigest()[:16]
 709         entity = {'_id': cid}
 710         for attr in attrs:
 711             value, support = choose_value(attr, rows)
 712             entity[attr] = value
 713             if value:
 714                 provenance.append({'_id': cid, 'attribute': attr, 'record_ids': '|'.join(sorted(support))})
 715         fused.append(entity)
 716         membership.extend({'record_id': row['id'], 'source': source, 'cluster_id': cid} for source, row in rows)
 717     atomic_csv(sub / 'membership.csv', ['record_id', 'source', 'cluster_id'], membership)
 718     atomic_csv(sub / 'fused.csv', ['_id'] + attrs, fused)
 719     atomic_csv(sub / 'fusion/provenance.csv', ['_id', 'attribute', 'record_ids'], provenance)
 720     stats = {
 721         'source_rows': {s: len(v) for s, v in records.items()},
 722         'groups': len(groups), 'group_candidates': len(candidates),
 723         'candidate_pairs': sum(len(groups[i].members)*len(groups[j].members) for i, j in candidates),
 724         'positive_group_decisions': sum(int(d) for _, _, _, d in scored),
 725         'accepted_group_pairs': len(accepted),
 726         'accepted_record_pairs': sum(len(groups[i].members)*len(groups[j].members) for i, j, _ in accepted),
 727         'entities': len(fused),
 728         'cluster_sizes': dict(sorted(Counter(Counter(r['cluster_id'] for r in membership).values()).items())),
 729         'accepted_by_source': dict(Counter(groups[i].source + '/' + groups[j].source for i, j, _ in accepted)),
 730     }
 731     atomic_text(root / 'work/stats.json', json.dumps(stats, indent=2))
 732     # This is an agent-authored, purposive error-analysis set, NOT ground truth
 733     # and NOT a held-out or independently labelled accuracy measurement.
 734     reviewed = list(csv.DictReader((root / 'work/review_labels.csv').open()))
 735     record_group = {row['id']: i for i, g in enumerate(groups) for row in g.members}
 736     candidate_set = set(candidates)
 737     accepted_set = {(i, j) for i, j, _ in accepted}
 738     review_counts = Counter()
 739     for row in reviewed:
 740         i, j = sorted([record_group[row['id1']], record_group[row['id2']]])
 741         label = row['label'] == '1'
 742         predicted = (i, j) in accepted_set
 743         review_counts['tp' if label and predicted else 'fn' if label else 'fp' if predicted else 'tn'] += 1
 744         if label:
 745             review_counts['positive_candidates'] += int((i, j) in candidate_set)
 746     review_stats = dict(review_counts)
 747     review_stats['n'] = len(reviewed)
 748     review_stats['precision'] = review_counts['tp'] / max(1, review_counts['tp'] + review_counts['fp'])
 749     review_stats['recall'] = review_counts['tp'] / max(1, review_counts['tp'] + review_counts['fn'])
 750     review_stats['warning'] = 'Agent-authored diagnostic judgments used during rule development; not independent accuracy.'
 751     atomic_text(root / 'work/review_results.json', json.dumps(review_stats, indent=2))
 752     # Compact group-level diagnostics: every row remains traceable to native ids.
 753     diagnostics = []
 754     accepted_set = {(i, j) for i, j, _ in accepted}
 755     for i, j, score, decision in scored:
 756         if score >= .64 and (groups[i].tkey != groups[j].tkey or not decision):
 757             a, b = groups[i], groups[j]
 758             diagnostics.append({'id1': a.members[0]['id'], 'id2': b.members[0]['id'], 'source1': a.source, 'source2': b.source,
 759                 'title1': a.title, 'title2': b.title, 'platform': a.platform, 'years1': '|'.join(map(str, sorted(a.years))), 'years2': '|'.join(map(str, sorted(b.years))),
 760                 'developer1': '|'.join(sorted(a.devs)), 'developer2': '|'.join(sorted(b.devs)), 'score': f'{score:.6f}', 'decision': int(decision), 'accepted': int((i, j) in accepted_set)})
 761     atomic_csv(root / 'work/pair_diagnostics.csv', list(diagnostics[0]) if diagnostics else ['id1', 'id2'], diagnostics)
 762     report = f'''# Games integration
 763 
 764 ## Scope and reproducibility
 765 One entity is one game on one specific platform. All {sum(stats['source_rows'].values()):,} input records are retained, including unmatched singletons. `work/rebuild.sh` regenerates all submission files offline using Python, NumPy, scikit-learn, and RapidFuzz. The source-title TF-IDF matrix is cached in `work/blocking_index.npz` with a title-row fingerprint; rebuild loads that artifact rather than refitting vocabulary or IDF. `work/prepare_index.py` documents the development-only preparation and is not called by rebuild. No network access or training occurs during rebuild. No external game information, pretrained models, external labels, or evaluation data are used. CUDA availability was checked (available); this pipeline uses the CPU.
 766 
 767 ## Schema matching
 768 Metadata and the observed column values establish {sum(map(len, MAPPING.values()))} explicit source-to-target mappings. Native source identifiers map to `id`; sales volume has no target attribute and is not mapped. Each source's own native identifiers are retained verbatim throughout every phase.
 769 
 770 ## Normalization
 771 Unicode/HTML/whitespace cleanup; taxonomy-aware console aliases (including PC/Windows, Sony/Nintendo/Sega abbreviations, mobile operating systems, and retro systems); valid ISO year dates; bounded numeric scores with integer critic scores; ESRB K-A to E; and DBpedia company/franchise disambiguator cleanup. Missing values remain empty. Genre arrays use sorted `|`-separated labels, with canonical synonyms, meaningful non-exhaustive subgenres, and their applicable taxonomy parents. Non-genre camera, era, and generic descriptors are removed. Arrays are limited to the schema's ten items, prioritizing taxonomy parents and recognized subgenres. Platform names erroneously appearing as DBpedia studios are treated as missing rather than company names. Normalization outputs contain every original row and the full target schema. Match-only title keys remove resource disambiguators and punctuation and reconcile Roman sequel numerals; displayed titles are preserved.
 772 
 773 ## Blocking
 774 DBpedia repeats independent date/developer/genre assertions for a title/platform. Identical DBpedia title/platform assertions are grouped internally (not title-only); aggregate list articles and unknown-platform rows are not deduplicated as if they were individual platform-specific games. Sales rows with the same title/platform/developer/scores/ESRB are treated as duplicate observations, even when their reported years differ. Blocking combines cross-source exact normalized titles (even across different platforms), bidirectional top-10 character TF-IDF neighbors within platform, shared platform-specific rare tokens, and developer/year/platform blocks for regional aliases. Every original-record pair expanded from these groups is written, without sampling. There are {stats['group_candidates']:,} group pairs / {stats['candidate_pairs']:,} original-record candidate pairs.
 775 
 776 ## Matching
 777 Deterministic title character and token similarities, numeral agreement, developer similarity, release-year proximity, and title disambiguation hints. A known platform conflict is a hard rejection; an unknown platform is not guessed into one of several possible hardware entities. Exact title matches tolerate DBpedia date disagreement because its dates are independent assertions. Developer contradictions lower confidence to distinguish named remakes. Nonexact names require stronger combined evidence, with limited edition/subtitle containment rules. Digits embedded in titles (for example 2K8 versus 2K9) are checked as well as standalone numerals; expansions and episode names are not automatically equated with the base game. Regional sales date disagreements can be overridden by matching title, studio and critic scores. Every candidate is scored and its pre-refinement decision is submitted. Scores are rule-based confidence/ranking values, not externally calibrated probabilities.
 778 
 779 ## Refinement and membership
 780 Process proposed edges in decreasing confidence. Enforce one distinct title/platform group per source, consistent known platforms, and cross-cluster title compatibility to avoid transitive chaining. Original DBpedia assertion rows within a group remain members of the same entity. Correspondences are precisely the accepted cross-source edges, expanded to native rows, not cluster closure. Singleton groups remain in membership. Cluster ids are hashes of the sorted native member ids and fusion is keyed directly by these same ids.
 781 
 782 ## Fusion
 783 Use platform-specific Metacritic evidence first for titles, dates, developers, ratings, and scores; sales supplies publishers and fallback fields; DBpedia supplies series and remaining fields. Within a selected source use the modal nonempty value, with deterministic lexical tie-breaking (earliest modal date). Genres are unioned across members including taxonomy parents. Do not infer scores, publishers, or companies from unrelated platform entities. Full per-value member provenance is supplied.
 784 
 785 ## Measurements and limitations
 786 Source counts: {json.dumps(stats['source_rows'], sort_keys=True)}. Accepted group edges: {stats['accepted_group_pairs']:,}; original-record edges: {stats['accepted_record_pairs']:,}; output entities: {stats['entities']:,}. Cluster-size histogram: `{json.dumps(stats['cluster_sizes'], sort_keys=True)}`. Internal diagnostics include source coverage, duplicate distributions, title-variant pair inspection, and complete candidate/edge containment. These are structural and source-only checks, not independently measured accuracy. A purposive set of {review_stats['n']} agent-authored title-variant/near-negative judgments is saved in `work/review_labels.csv` and was used during rule development, not held out. Final accepted-edge agreement with those judgments: {json.dumps(review_stats, sort_keys=True)}. This is a development diagnostic, not a benchmark estimate. There are no independent labels, so true precision, recall, and benchmark correctness are unknown. Remaining weaknesses include regional title aliases, editions versus remakes, absent platform values, DBpedia list articles and cross-product dates, and source disagreement about studios or historical user ratings. `work/validate_outputs.py` additionally checks all native-id sets, one membership per record, all candidate/score/accepted joins, score ranges, integer formats, all schema length/date/array limits, fused ids, and absence of known platform conflicts. The supplied self-check validates output contracts and joins, not semantic correctness.
 787 '''
 788     atomic_text(sub / 'report.md', report)
 789     print(json.dumps(stats, indent=2), flush=True)
 790 
 791 
 792 if __name__ == '__main__':
 793     main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/prepare_index.py (35 lines)>>>
   1 #!/usr/bin/env python3
   2 """Development-only TF-IDF index preparation; never invoked by rebuild.sh."""
   3 import csv
   4 import hashlib
   5 import importlib.util
   6 import json
   7 import os
   8 import sys
   9 from pathlib import Path
  10 import numpy as np
  11 from scipy.sparse import save_npz
  12 from sklearn.feature_extraction.text import TfidfVectorizer
  13 
  14 root = Path(__file__).resolve().parent.parent
  15 spec = importlib.util.spec_from_file_location('pipeline', root/'work/pipeline.py')
  16 pipeline = importlib.util.module_from_spec(spec)
  17 sys.modules[spec.name] = pipeline
  18 spec.loader.exec_module(pipeline)
  19 attrs = list(json.loads((root/'task/input/schemamatching/target_schema.json').read_text())['properties'])
  20 records = {}
  21 for source in pipeline.SOURCES:
  22     with (root/f'task/input/data/{source}.csv').open() as handle:
  23         records[source] = [pipeline.normalize(row, source, attrs) for row in csv.DictReader(handle)]
  24 groups = pipeline.make_groups(records)
  25 titles = [g.tkey for g in groups]
  26 fingerprint = hashlib.sha256(json.dumps(titles, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()
  27 vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(2,5), sublinear_tf=True, dtype=np.float32)
  28 matrix = vectorizer.fit_transform(titles)
  29 path = root/'work/blocking_index.npz'
  30 tmp = path.with_name(path.name + '.tmp')
  31 with tmp.open('wb') as handle:
  32     save_npz(handle, matrix)
  33 os.replace(tmp, path)
  34 pipeline.atomic_text(root/'work/blocking_index_meta.json', json.dumps({'titles_sha256': fingerprint, 'shape': list(matrix.shape), 'analyzer': 'char_wb', 'ngrams': [2,5], 'sublinear_tf': True, 'dtype': 'float32'}, indent=2))
  35 print('Prepared cached source-title TF-IDF matrix', matrix.shape, fingerprint)
<<<END FILE work/prepare_index.py>>>
<<<FILE work/validate_outputs.py (109 lines)>>>
   1 #!/usr/bin/env python3
   2 """Exhaustive local contract/invariant checks; no correctness labels."""
   3 import csv
   4 import json
   5 import re
   6 from collections import Counter, defaultdict
   7 from datetime import date
   8 from pathlib import Path
   9 
  10 root = Path(__file__).resolve().parent.parent
  11 sub = root/'submission'
  12 properties = json.loads((root/'task/input/schemamatching/target_schema.json').read_text())['properties']
  13 ids = {}
  14 normalized = {}
  15 for source, idcol in [('dbpedia', 'wiki_ref'), ('metacritic', 'mc_id'), ('sales', 'rec_id')]:
  16     native = list(csv.DictReader((root/f'task/input/data/{source}.csv').open()))
  17     ids[source] = {r[idcol] for r in native}
  18     rows = list(csv.DictReader((sub/f'normalization/{source}.csv').open()))
  19     assert len(rows) == len(native)
  20     assert {r['record_id'] for r in rows} == ids[source]
  21     assert set(rows[0]) == {'record_id'} | set(properties)
  22     normalized.update({r['record_id']: r for r in rows})
  23 source_of = {rid: s for s, values in ids.items() for rid in values}
  24 assert len(source_of) == sum(map(len, ids.values()))
  25 
  26 
  27 def check_values(row):
  28     for attr, spec in properties.items():
  29         value = row[attr]
  30         if not value:
  31             continue
  32         if spec['type'] == 'array':
  33             labels = value.split('|')
  34             assert len(labels) == len(set(labels))
  35             assert len(labels) <= spec['maxItems']
  36             assert all(0 < len(v) <= spec['items']['maxLength'] for v in labels)
  37         elif spec['type'] == 'integer':
  38             assert re.fullmatch(r'\d+', value)
  39             assert spec['minimum'] <= int(value) <= spec['maximum']
  40         elif spec['type'] == 'number':
  41             assert spec['minimum'] <= float(value) <= spec['maximum']
  42         elif spec['type'] == 'string':
  43             if 'maxLength' in spec:
  44                 assert len(value) <= spec['maxLength']
  45             if spec.get('format') == 'date':
  46                 date.fromisoformat(value)
  47                 assert '1960-01-01' <= value <= '2024-12-31'
  48     assert row['ESRB'] in {'', 'E', 'E10+', 'T', 'M', 'AO', 'RP', 'RP-LM17'}
  49 
  50 
  51 for row in normalized.values():
  52     check_values(row)
  53 members = list(csv.DictReader((sub/'membership.csv').open()))
  54 assert len(members) == len(source_of)
  55 assert Counter(r['record_id'] for r in members) == Counter(source_of.keys())
  56 assert all(source_of[r['record_id']] == r['source'] for r in members)
  57 cluster = {r['record_id']: r['cluster_id'] for r in members}
  58 platforms = defaultdict(set)
  59 for r in members:
  60     p = normalized[r['record_id']]['platform']
  61     if p:
  62         platforms[r['cluster_id']].add(p)
  63 assert all(len(v) == 1 for v in platforms.values())
  64 fused = list(csv.DictReader((sub/'fused.csv').open()))
  65 assert len({r['_id'] for r in fused}) == len(fused)
  66 assert {r['_id'] for r in fused} == set(cluster.values())
  67 assert len({r['id'] for r in fused}) == len(fused)
  68 for row in fused:
  69     check_values(row)
  70     assert row['id'] in source_of and cluster[row['id']] == row['_id']
  71     assert not platforms[row['_id']] or row['platform'] in platforms[row['_id']]
  72 
  73 
  74 def pair(r):
  75     a, b = r['id1'], r['id2']
  76     assert a in source_of and b in source_of
  77     assert source_of[a] != source_of[b]
  78     return tuple(sorted([a, b]))
  79 
  80 
  81 candidates = set()
  82 for r in csv.DictReader((sub/'blocking/candidates.csv').open()):
  83     p = pair(r)
  84     assert p not in candidates
  85     candidates.add(p)
  86 positive = set()
  87 scored = set()
  88 for r in csv.DictReader((sub/'matching/scored_pairs.csv').open()):
  89     p = pair(r)
  90     assert p not in scored and p in candidates
  91     scored.add(p)
  92     assert 0 <= float(r['score']) <= 1
  93     assert r['decision'] in {'0', '1'}
  94     if r['decision'] == '1':
  95         positive.add(p)
  96 assert scored == candidates
  97 accepted = set()
  98 for r in csv.DictReader((sub/'correspondences.csv').open()):
  99     p = pair(r)
 100     assert p not in accepted and p in positive
 101     assert cluster[r['id1']] == cluster[r['id2']]
 102     assert 0 <= float(r['score']) <= 1
 103     accepted.add(p)
 104 assert not list(sub.rglob('*.tmp'))
 105 result = {'all_invariants_passed': True, 'records': len(members), 'entities': len(fused), 'candidates': len(candidates), 'scored': len(scored), 'pre_refinement_positive_pairs': len(positive), 'accepted': len(accepted), 'platform_conflicts': 0}
 106 p = root/'work/validation_results.json'
 107 p.with_suffix('.json.tmp').write_text(json.dumps(result, indent=2))
 108 p.with_suffix('.json.tmp').replace(p)
 109 print(json.dumps(result, indent=2))
<<<END FILE work/validate_outputs.py>>>
<<<FILE submission/report.md (25 lines)>>>
   1 # Games integration
   2 
   3 ## Scope and reproducibility
   4 One entity is one game on one specific platform. All 74,951 input records are retained, including unmatched singletons. `work/rebuild.sh` regenerates all submission files offline using Python, NumPy, scikit-learn, and RapidFuzz. The source-title TF-IDF matrix is cached in `work/blocking_index.npz` with a title-row fingerprint; rebuild loads that artifact rather than refitting vocabulary or IDF. `work/prepare_index.py` documents the development-only preparation and is not called by rebuild. No network access or training occurs during rebuild. No external game information, pretrained models, external labels, or evaluation data are used. CUDA availability was checked (available); this pipeline uses the CPU.
   5 
   6 ## Schema matching
   7 Metadata and the observed column values establish 26 explicit source-to-target mappings. Native source identifiers map to `id`; sales volume has no target attribute and is not mapped. Each source's own native identifiers are retained verbatim throughout every phase.
   8 
   9 ## Normalization
  10 Unicode/HTML/whitespace cleanup; taxonomy-aware console aliases (including PC/Windows, Sony/Nintendo/Sega abbreviations, mobile operating systems, and retro systems); valid ISO year dates; bounded numeric scores with integer critic scores; ESRB K-A to E; and DBpedia company/franchise disambiguator cleanup. Missing values remain empty. Genre arrays use sorted `|`-separated labels, with canonical synonyms, meaningful non-exhaustive subgenres, and their applicable taxonomy parents. Non-genre camera, era, and generic descriptors are removed. Arrays are limited to the schema's ten items, prioritizing taxonomy parents and recognized subgenres. Platform names erroneously appearing as DBpedia studios are treated as missing rather than company names. Normalization outputs contain every original row and the full target schema. Match-only title keys remove resource disambiguators and punctuation and reconcile Roman sequel numerals; displayed titles are preserved.
  11 
  12 ## Blocking
  13 DBpedia repeats independent date/developer/genre assertions for a title/platform. Identical DBpedia title/platform assertions are grouped internally (not title-only); aggregate list articles and unknown-platform rows are not deduplicated as if they were individual platform-specific games. Sales rows with the same title/platform/developer/scores/ESRB are treated as duplicate observations, even when their reported years differ. Blocking combines cross-source exact normalized titles (even across different platforms), bidirectional top-10 character TF-IDF neighbors within platform, shared platform-specific rare tokens, and developer/year/platform blocks for regional aliases. Every original-record pair expanded from these groups is written, without sampling. There are 458,192 group pairs / 687,062 original-record candidate pairs.
  14 
  15 ## Matching
  16 Deterministic title character and token similarities, numeral agreement, developer similarity, release-year proximity, and title disambiguation hints. A known platform conflict is a hard rejection; an unknown platform is not guessed into one of several possible hardware entities. Exact title matches tolerate DBpedia date disagreement because its dates are independent assertions. Developer contradictions lower confidence to distinguish named remakes. Nonexact names require stronger combined evidence, with limited edition/subtitle containment rules. Digits embedded in titles (for example 2K8 versus 2K9) are checked as well as standalone numerals; expansions and episode names are not automatically equated with the base game. Regional sales date disagreements can be overridden by matching title, studio and critic scores. Every candidate is scored and its pre-refinement decision is submitted. Scores are rule-based confidence/ranking values, not externally calibrated probabilities.
  17 
  18 ## Refinement and membership
  19 Process proposed edges in decreasing confidence. Enforce one distinct title/platform group per source, consistent known platforms, and cross-cluster title compatibility to avoid transitive chaining. Original DBpedia assertion rows within a group remain members of the same entity. Correspondences are precisely the accepted cross-source edges, expanded to native rows, not cluster closure. Singleton groups remain in membership. Cluster ids are hashes of the sorted native member ids and fusion is keyed directly by these same ids.
  20 
  21 ## Fusion
  22 Use platform-specific Metacritic evidence first for titles, dates, developers, ratings, and scores; sales supplies publishers and fallback fields; DBpedia supplies series and remaining fields. Within a selected source use the modal nonempty value, with deterministic lexical tie-breaking (earliest modal date). Genres are unioned across members including taxonomy parents. Do not infer scores, publishers, or companies from unrelated platform entities. Full per-value member provenance is supplied.
  23 
  24 ## Measurements and limitations
  25 Source counts: {"dbpedia": 46580, "metacritic": 20494, "sales": 7877}. Accepted group edges: 18,437; original-record edges: 25,763; output entities: 40,802. Cluster-size histogram: `{"1": 23802, "2": 9071, "3": 4632, "4": 1519, "5": 680, "6": 387, "7": 249, "8": 139, "9": 80, "10": 69, "11": 38, "12": 31, "13": 24, "14": 9, "15": 19, "16": 9, "17": 5, "18": 2, "20": 2, "21": 2, "22": 4, "23": 4, "25": 1, "26": 1, "31": 1, "32": 2, "33": 2, "35": 2, "36": 1, "37": 1, "39": 1, "42": 1, "43": 1, "44": 2, "45": 3, "46": 2, "47": 2, "48": 1, "72": 1}`. Internal diagnostics include source coverage, duplicate distributions, title-variant pair inspection, and complete candidate/edge containment. These are structural and source-only checks, not independently measured accuracy. A purposive set of 71 agent-authored title-variant/near-negative judgments is saved in `work/review_labels.csv` and was used during rule development, not held out. Final accepted-edge agreement with those judgments: {"n": 71, "positive_candidates": 40, "precision": 1.0, "recall": 1.0, "tn": 31, "tp": 40, "warning": "Agent-authored diagnostic judgments used during rule development; not independent accuracy."}. This is a development diagnostic, not a benchmark estimate. There are no independent labels, so true precision, recall, and benchmark correctness are unknown. Remaining weaknesses include regional title aliases, editions versus remakes, absent platform values, DBpedia list articles and cross-product dates, and source disagreement about studios or historical user ratings. `work/validate_outputs.py` additionally checks all native-id sets, one membership per record, all candidate/score/accepted joins, score ranges, integer formats, all schema length/date/array limits, fused ids, and absence of known platform conflicts. The supplied self-check validates output contracts and joins, not semantic correctness.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (27 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,wiki_ref,Videogames,id,1
   3 dbpedia,title,Videogames,name,1
   4 dbpedia,launch_yr,Videogames,releaseYear,1
   5 dbpedia,studio,Videogames,developer,1
   6 dbpedia,system,Videogames,platform,1
   7 dbpedia,genre,Videogames,genres,1
   8 dbpedia,franchise,Videogames,series,1
   9 metacritic,mc_id,Videogames,id,1
  10 metacritic,game_title,Videogames,name,1
  11 metacritic,year_published,Videogames,releaseYear,1
  12 metacritic,made_by,Videogames,developer,1
  13 metacritic,console,Videogames,platform,1
  14 metacritic,genres,Videogames,genres,1
  15 metacritic,press_rating,Videogames,criticScore,1
  16 metacritic,player_rating,Videogames,userScore,1
  17 metacritic,age_rating,Videogames,ESRB,1
  18 sales,rec_id,Videogames,id,1
  19 sales,prod_title,Videogames,name,1
  20 sales,launch_dt,Videogames,releaseYear,1
  21 sales,studio,Videogames,developer,1
  22 sales,dist,Videogames,publisher,1
  23 sales,hw,Videogames,platform,1
  24 sales,genre,Videogames,genres,1
  25 sales,press_score,Videogames,criticScore,1
  26 sales,comm_rating,Videogames,userScore,1
  27 sales,age_classification,Videogames,ESRB,1
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/blocking_index_meta.json (14 lines)>>>
   1 {
   2   "titles_sha256": "c5cbe5a5ff456a2c432e7b964ca9adf56fb031ba55fb5454e42629a6aa6c9405",
   3   "shape": [
   4     55445,
   5     59375
   6   ],
   7   "analyzer": "char_wb",
   8   "ngrams": [
   9     2,
  10     5
  11   ],
  12   "sublinear_tf": true,
  13   "dtype": "float32"
  14 }
<<<END FILE work/blocking_index_meta.json>>>
<<<FILE work/reproducibility_results.json (16 lines)>>>
   1 {
   2   "fresh_rebuild_identical": true,
   3   "sha256": {
   4     "blocking/candidates.csv": "d9b0af713b65fb617f815106146dda0ec2a7555c7a45f0310a793934206b50f0",
   5     "correspondences.csv": "4b9ba13eae3895cf3f7375d618e0906e9649bd4396c5256c58f9b1042f1668af",
   6     "fused.csv": "63e36dd984ffcfd2a0ef327cae38aedfbac2be094b746aaedf52b966a7cbf240",
   7     "fusion/provenance.csv": "3dc5488e77ac16126bcd8336ca472111efd753be6fb49378ef0bf1208ae0bffe",
   8     "matching/scored_pairs.csv": "42c36d3bb19c19dad6c5688f2ff6fdb374c2c6f598ff74f47668a52d4fb271c4",
   9     "membership.csv": "a0e7a0199d4bc477a322a013a71432c72cc054c51de25ccda83aee1dc3307476",
  10     "normalization/dbpedia.csv": "6e3b0257e652893960cf74cf56d6ab5248f10cb4218fc2e36250be452e253edb",
  11     "normalization/metacritic.csv": "dc09c58b60cc7e9ae68547b3548a6a043cbb6aa8c50022a692a928cbf68bde94",
  12     "normalization/sales.csv": "6cb8e69beb35fdaed94aa6315d9047ee86c208a49615547308f76288dd2e42e7",
  13     "report.md": "6c9c3033b6065112ef13e1a48ebf207d33daf6395cc555a647b43b94d4bdca39",
  14     "sm_mapping.csv": "ff7888099ab36f3ecc2588a3ea0a3b8068e4627ea6728899f72de92d95f0f7ab"
  15   }
  16 }
<<<END FILE work/reproducibility_results.json>>>
<<<FILE work/review_results.json (9 lines)>>>
   1 {
   2   "tp": 40,
   3   "positive_candidates": 40,
   4   "tn": 31,
   5   "n": 71,
   6   "precision": 1.0,
   7   "recall": 1.0,
   8   "warning": "Agent-authored diagnostic judgments used during rule development; not independent accuracy."
   9 }
<<<END FILE work/review_results.json>>>
<<<FILE work/stats.json (60 lines)>>>
   1 {
   2   "source_rows": {
   3     "dbpedia": 46580,
   4     "metacritic": 20494,
   5     "sales": 7877
   6   },
   7   "groups": 55445,
   8   "group_candidates": 458192,
   9   "candidate_pairs": 687062,
  10   "positive_group_decisions": 18963,
  11   "accepted_group_pairs": 18437,
  12   "accepted_record_pairs": 25763,
  13   "entities": 40802,
  14   "cluster_sizes": {
  15     "1": 23802,
  16     "2": 9071,
  17     "3": 4632,
  18     "4": 1519,
  19     "5": 680,
  20     "6": 387,
  21     "7": 249,
  22     "8": 139,
  23     "9": 80,
  24     "10": 69,
  25     "11": 38,
  26     "12": 31,
  27     "13": 24,
  28     "14": 9,
  29     "15": 19,
  30     "16": 9,
  31     "17": 5,
  32     "18": 2,
  33     "20": 2,
  34     "21": 2,
  35     "22": 4,
  36     "23": 4,
  37     "25": 1,
  38     "26": 1,
  39     "31": 1,
  40     "32": 2,
  41     "33": 2,
  42     "35": 2,
  43     "36": 1,
  44     "37": 1,
  45     "39": 1,
  46     "42": 1,
  47     "43": 1,
  48     "44": 2,
  49     "45": 3,
  50     "46": 2,
  51     "47": 2,
  52     "48": 1,
  53     "72": 1
  54   },
  55   "accepted_by_source": {
  56     "dbpedia/metacritic": 7207,
  57     "dbpedia/sales": 4138,
  58     "metacritic/sales": 7092
  59   }
  60 }
<<<END FILE work/stats.json>>>
<<<FILE work/validation_results.json (10 lines)>>>
   1 {
   2   "all_invariants_passed": true,
   3   "records": 74951,
   4   "entities": 40802,
   5   "candidates": 687062,
   6   "scored": 687062,
   7   "pre_refinement_positive_pairs": 26567,
   8   "accepted": 25763,
   9   "platform_conflicts": 0
  10 }
<<<END FILE work/validation_results.json>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 20,059,807 bytes; CSV, 687,062 data rows; header: id1,id2
submission/correspondences.csv: 976,265 bytes; CSV, 25,763 data rows; header: id1,id2,score
submission/fused.csv: 5,739,099 bytes; CSV, 40,802 data rows; header: _id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/fusion/provenance.csv: 17,014,021 bytes; CSV, 324,514 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 27,617,504 bytes; CSV, 687,062 data rows; header: id1,id2,score,decision
submission/membership.csv: 3,433,737 bytes; CSV, 74,951 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 5,569,966 bytes; CSV, 46,580 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/metacritic.csv: 2,839,886 bytes; CSV, 20,494 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/sales.csv: 935,407 bytes; CSV, 7,877 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/audit_accepted.csv: 32,001 bytes; CSV, 180 data rows; header: id1,id2,source1,source2,title1,title2,platform,years1,years2,developer1,developer2,score,decision,accepted
work/audit_rejected.csv: 36,306 bytes; CSV, 220 data rows; header: id1,id2,source1,source2,title1,title2,platform,years1,years2,developer1,developer2,score,decision,accepted
work/blocking_index.npz: 15,301,854 bytes; binary (.npz), not opened
work/db_genres.json: 13,035 bytes; JSON object of 515 keys, the first key "Platform game", values number
work/metadata_alias_review.csv: 38,291 bytes; CSV, 312 data rows; header: id1,id2,title1,title2,platform,year,developer,critic1,critic2,user1,user2,score
work/pair_diagnostics.csv: 850,321 bytes; CSV, 5,118 data rows; header: id1,id2,source1,source2,title1,title2,platform,years1,years2,developer1,developer2,score,decision,accepted
work/review_labels.csv: 5,423 bytes; CSV, 71 data rows; header: id1,id2,label,reason
work/unmatched_sales.csv: 20,064 bytes; CSV, 128 data rows; header: id1,id2,source1,source2,title1,title2,platform,years1,years2,developer1,developer2,score,decision,accepted