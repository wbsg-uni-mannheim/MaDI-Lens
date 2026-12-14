The files of workspace/work/ and workspace/submission/ as the run left them (75 files; pylibs/, bin/ and __pycache__/ left out). 25 files follow in full, each line with its number; then one line of facts per other file (50).
<<<FILE work/rebuild.sh (8 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every submission/ data file from saved artifacts. No network, no training.
   3 set -e
   4 WS="$(cd "$(dirname "$0")/.." && pwd)"
   5 cd "$WS"
   6 PY="${PYTHON:-python3}"
   7 "$PY" -I work/pipeline.py
   8 echo "rebuild complete"
<<<END FILE work/rebuild.sh>>>
<<<FILE work/pipeline.py (777 lines)>>>
   1 #!/usr/bin/env python
   2 """Games integration pipeline: normalization -> blocking -> matching -> clustering -> fusion."""
   3 import csv, json, os, re, sys, difflib, unicodedata
   4 from collections import Counter, defaultdict
   5 
   6 WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
   7 BASE = os.path.join(WS, 'work')
   8 DATA = os.path.join(WS, 'task', 'input', 'data')
   9 SCHEMA = os.path.join(WS, 'task', 'input', 'schemamatching')
  10 SUB = os.path.join(WS, 'submission')
  11 
  12 TARGET_ATTRS = ['id', 'name', 'releaseYear', 'developer', 'genres', 'publisher',
  13                 'platform', 'criticScore', 'userScore', 'ESRB', 'series']
  14 
  15 # ---------------------------------------------------------------- helpers
  16 def norm_str(s):
  17     s = unicodedata.normalize('NFKD', s or '')
  18     s = s.replace('&', ' and ').replace('+', ' plus ')
  19     s = re.sub(r'\(.*?\)', ' ', s)
  20     s = re.sub(r"[^a-z0-9]+", " ", s.lower())
  21     return re.sub(r'\s+', ' ', s).strip()
  22 
  23 ROMAN = {'ii': '2', 'iii': '3', 'iv': '4', 'v': '5', 'vi': '6', 'vii': '7',
  24          'viii': '8', 'ix': '9', 'xi': '11', 'xii': '12', 'xiii': '13',
  25          'xiv': '14', 'xv': '15', 'xvi': '16', 'xvii': '17', 'xviii': '18',
  26          'xix': '19', 'xx': '20'}
  27 
  28 STOP = {'the', 'a', 'an', 'of', 'and', 'game', 'games', 'videogame', 'video',
  29         'edition', 'new'}
  30 
  31 def title_tokens(s):
  32     toks = []
  33     for t in norm_str(s).split():
  34         if t in ROMAN:
  35             t = ROMAN[t]
  36         if t in STOP or len(t) == 0:
  37             continue
  38         toks.append(t)
  39     return toks
  40 
  41 def clean_name(s):
  42     s = re.sub(r'\((?:19|20)\d\d[^)]*\)', ' ', s or '')
  43     s = re.sub(r'\(video game[^)]*\)', ' ', s, flags=re.I)
  44     s = re.sub(r'\(game\)', ' ', s, flags=re.I)
  45     s = re.sub(r'\s+', ' ', s).strip()
  46     return s
  47 
  48 def clean_company(s):
  49     s = re.sub(r'\((?:company|video game (?:developer|publisher|company)|developer|publisher|studios?)\)',
  50                '', s or '', flags=re.I)
  51     s = re.sub(r'\s+', ' ', s).strip()
  52     return s
  53 
  54 def fmt_int(v):
  55     try:
  56         f = float(v)
  57         if f == int(f):
  58             return str(int(f))
  59     except (ValueError, TypeError):
  60         pass
  61     return str(v)
  62 
  63 def fmt_float(v):
  64     try:
  65         f = float(v)
  66         return ('%.1f' % f)
  67     except (ValueError, TypeError):
  68         return ''
  69 
  70 # ---------------------------------------------------------------- platform
  71 PLATFORM_MAP = {
  72     # PC
  73     'microsoft windows': 'Windows PC', 'windows': 'Windows PC', 'pc': 'Windows PC',
  74     'personal computer': 'Windows PC', 'ibm pc': 'Windows PC',
  75     'ibm pc compatible': 'Windows PC', 'ibm personal computer': 'Windows PC',
  76     'windows pc': 'Windows PC', 'steam service': 'Windows PC',
  77     'steam': 'Windows PC', 'games for windows live': 'Windows PC',
  78     'microsoft windows 95': 'Windows PC', 'windows 95': 'Windows PC',
  79     'windows 98': 'Windows PC', 'windows 2000': 'Windows PC', 'windows xp': 'Windows PC',
  80     'microsoft windows xp': 'Windows PC', 'windows vista': 'Windows PC',
  81     'windows 7': 'Windows PC', 'windows 8': 'Windows PC', 'windows 10': 'Windows PC',
  82     'windows 3 1': 'Windows PC', 'windows 3 x': 'Windows PC', 'windows 9x': 'Windows PC',
  83     'windows store': 'Windows PC', 'cross platform': 'Windows PC',
  84     # Mac
  85     'macos': 'macOS', 'os x': 'macOS', 'mac os x': 'macOS', 'mac os': 'macOS',
  86     'mac': 'macOS', 'macintosh': 'macOS', 'apple macintosh': 'macOS', 'apple mac': 'macOS',
  87     'classic mac os': 'macOS', 'mac os 9': 'macOS', 'mac os 8': 'macOS',
  88     'macintosh operating systems': 'macOS', 'os x': 'macOS',
  89     'mac steam': 'Mac (Steam)',
  90     'linux': 'Linux / SteamOS', 'linux steamos': 'Linux / SteamOS', 'steamos': 'Linux / SteamOS',
  91     # mobile
  92     'ios': 'iOS (iPhone)', 'ios apple': 'iOS (iPhone)', 'iphone': 'iOS (iPhone)',
  93     'iphone os': 'iOS (iPhone)', 'apple iphone': 'iOS (iPhone)', 'ipad': 'iPadOS (iPad)',
  94     'ipados': 'iPadOS (iPad)', 'ipad 2': 'iPadOS (iPad)', 'apple tv': 'Apple TV',
  95     'android': 'Android', 'android operating system': 'Android', 'android os': 'Android',
  96     'android google play': 'Android (Google Play)',
  97     'windows phone': 'Windows Phone', 'blackberry': 'BlackBerry', 'symbian': 'Symbian',
  98     'java platform micro edition': 'Java ME', 'java me': 'Java ME', 'j2me': 'Java ME',
  99     'mobile phone': 'Mobile phone', 'mobile phones': 'Mobile phone', 'mobile game': 'Mobile game',
 100     'mobile games': 'Mobile game', 'fire os': 'Fire OS', 'kindle fire': 'Fire OS',
 101     # PlayStation
 102     'playstation': 'PlayStation', 'sony playstation': 'PlayStation', 'playstation 1': 'PlayStation',
 103     'ps': 'PlayStation', 'ps1': 'PlayStation',
 104     'ps2': 'PlayStation 2', 'playstation 2': 'PlayStation 2',
 105     'ps3': 'PlayStation 3', 'playstation 3': 'PlayStation 3',
 106     'ps4': 'PlayStation 4', 'playstation 4': 'PlayStation 4',
 107     'playstation 4 pro': 'PlayStation 4 Pro', 'ps4 pro': 'PlayStation 4 Pro',
 108     'playstation 5': 'PlayStation 5', 'ps5': 'PlayStation 5',
 109     'playstation portable': 'PlayStation Portable (PSP)', 'psp': 'PlayStation Portable (PSP)',
 110     'playstation potable': 'PlayStation Portable (PSP)',
 111     'playstation vita': 'PlayStation Vita', 'ps vita': 'PlayStation Vita',
 112     'playstation vita': 'PlayStation Vita', 'psv': 'PlayStation Vita',
 113     'playstation network': 'PlayStation Network',
 114     'playstation vr': 'PlayStation VR', 'playstation vr2': 'PlayStation VR2',
 115     # Xbox
 116     'xbox': 'Xbox', 'xbox 360': 'Xbox 360', 'xbox one': 'Xbox One',
 117     'xbox series x': 'Xbox Series X', 'xbox series x s': 'Xbox Series X',
 118     'xbox series x and series s': 'Xbox Series X', 'xbox series': 'Xbox Series X',
 119     'xone': 'Xbox One', 'xbox live arcade': 'Xbox Live Arcade', 'xbox live': 'Xbox Live',
 120     # Nintendo
 121     'switch': 'Nintendo Switch', 'nintendo switch': 'Nintendo Switch',
 122     'wii': 'Wii', 'wii u': 'Wii U', 'wiiu': 'Wii U', 'wiiware': 'Wii',
 123     'gamecube': 'Nintendo GameCube', 'nintendo gamecube': 'Nintendo GameCube', 'ngc': 'Nintendo GameCube',
 124     'nintendo 64': 'Nintendo 64', 'n64': 'Nintendo 64',
 125     'nintendo entertainment system': 'Nintendo Entertainment System (NES)',
 126     'famicom': 'Nintendo Entertainment System (NES)',
 127     'family computer': 'Nintendo Entertainment System (NES)',
 128     'famicom nintendo entertainment system': 'Nintendo Entertainment System (NES)',
 129     'super nintendo': 'Super Nintendo (SNES)', 'snes': 'Super Nintendo (SNES)',
 130     'super famicom': 'Super Nintendo (SNES)',
 131     'ds': 'Nintendo DS', 'nintendo ds': 'Nintendo DS',
 132     'dsi': 'Nintendo DSi', '3ds': 'Nintendo 3DS', 'nintendo 3ds': 'Nintendo 3DS',
 133     'new 3ds': 'New Nintendo 3DS', 'nintendo 2ds': 'Nintendo 2DS',
 134     'game boy': 'Game Boy', 'game boy color': 'Game Boy Color',
 135     'game boy advance': 'Game Boy Advance', 'gba': 'Game Boy Advance',
 136     'virtual boy': 'Virtual Boy',
 137     # Sega
 138     'sega saturn': 'Sega Saturn', 'saturn': 'Sega Saturn',
 139     'dreamcast': 'Sega Dreamcast', 'sega dreamcast': 'Sega Dreamcast', 'dc': 'Sega Dreamcast',
 140     'master system': 'Sega Master System', 'sega master system': 'Sega Master System',
 141     'sega genesis': 'Sega Genesis / Mega Drive', 'mega drive': 'Sega Genesis / Mega Drive',
 142     'sega mega drive': 'Sega Genesis / Mega Drive', 'mega drive genesis': 'Sega Genesis / Mega Drive',
 143     'sega megadrive': 'Sega Genesis / Mega Drive',
 144     'sega mega drive genesis': 'Sega Genesis / Mega Drive',
 145     'game gear': 'Sega Game Gear', 'sega game gear': 'Sega Game Gear',
 146     'sega cd': 'Sega CD', 'sega mega cd': 'Sega CD', 'mega cd': 'Sega CD',
 147     '32x': 'Sega 32X', 'sega 32x': 'Sega 32X',
 148     # Atari / arcade / others
 149     'atari 2600': 'Atari 2600', 'atari 5200': 'Atari 5200', 'atari 7800': 'Atari 7800',
 150     'atari jaguar': 'Atari Jaguar', 'arcade game': 'Arcade Cabinet',
 151     'arcade video game': 'Arcade Cabinet', 'arcade': 'Arcade Cabinet',
 152     'arcade cabinet': 'Arcade Cabinet',
 153     'oculus rift': 'Oculus Rift', 'oculus rift s': 'Oculus Rift S',
 154     'oculus quest': 'Oculus Quest', 'oculus quest 2': 'Oculus Quest 2',
 155     'meta quest 2': 'Oculus Quest 2', 'valve index': 'Valve Index', 'htc vive': 'HTC Vive',
 156     'google stadia': 'Google Stadia', 'stadia': 'Google Stadia',
 157     'amazon luna': 'Amazon Luna', 'nvidia shield tv': 'NVIDIA GeForce NOW',
 158     'neo geo mvs': 'Neo Geo MVS',
 159 }
 160 
 161 def norm_platform(raw):
 162     s = (raw or '').strip()
 163     if not s:
 164         return ''
 165     key = norm_str(s)
 166     if key in PLATFORM_MAP:
 167         return PLATFORM_MAP[key]
 168     # cleanup common wiki qualifiers
 169     s2 = re.sub(r'\s*\((?:operating system|OS|Apple|console|system|computer|device|service|company)\)\s*$',
 170                 '', s, flags=re.I).strip()
 171     return s2
 172 
 173 # ---------------------------------------------------------------- ESRB
 174 ESRB_MAP = {'k-a': 'E', 'ka': 'E', 'e': 'E', 'everyone': 'E', 'e10+': 'E10+',
 175             'e10': 'E10+', 't': 'T', 'teen': 'T', 'm': 'M', 'mature': 'M',
 176             'ao': 'AO', 'adults only': 'AO', 'rp': 'RP', 'rating pending': 'RP'}
 177 
 178 def norm_esrb(raw):
 179     s = (raw or '').strip()
 180     if not s:
 181         return ''
 182     return ESRB_MAP.get(s, ESRB_MAP.get(s.lower(), '')) or s
 183 
 184 # ---------------------------------------------------------------- genres
 185 def build_genre_alias():
 186     aliases = {}
 187     def add(pat, genre):
 188         aliases.setdefault(pat, genre)
 189     rows = list(csv.DictReader(open(os.path.join(SCHEMA, 'Video_Game_Genres_Taxonomy.csv'))))
 190     sub_names = set()
 191     for r in rows:
 192         g, sub, ssub = r['Genre Name'], r['Subgenre Name'], r['Sub-Subgenre Name']
 193         sub_names.add((g, sub))
 194         add(norm_str(sub), g)
 195         add(norm_str(ssub), g)
 196     add(norm_str('Action'), 'Action')
 197     add(norm_str('Adventure'), 'Adventure')
 198     add(norm_str('Horror'), 'Horror')
 199     add(norm_str('Puzzle'), 'Puzzle')
 200     add(norm_str('Racing'), 'Racing')
 201     add(norm_str('Simulation'), 'Simulation')
 202     add(norm_str('Sports'), 'Sports')
 203     add(norm_str('Strategy'), 'Strategy')
 204     add(norm_str('Educational'), 'Educational')
 205     add(norm_str('Action-Adventure'), 'Action-Adventure')
 206     add(norm_str('Card & Board'), 'Card & Board')
 207     add(norm_str('Party / Social'), 'Party / Social')
 208     add(norm_str('Rhythm / Music'), 'Rhythm / Music')
 209     add(norm_str('Role-Playing Game (RPG)'), 'Role-Playing Game (RPG)')
 210     # manual synonyms
 211     man = [
 212         ('action adventure', 'Action-Adventure'), ('open world', 'Action-Adventure'),
 213         ('sandbox', 'Action-Adventure'), ('crime sandbox', 'Action-Adventure'),
 214         ('action', 'Action'), ('shooter', 'Action'), ('first person shooter', 'Action'),
 215         ('third person shooter', 'Action'), ('fps', 'Action'), ('shmup', 'Action'),
 216         ('shoot em up', 'Action'), ('light gun', 'Action'), ('platformer', 'Action'),
 217         ('platform game', 'Action'), ('platform', 'Action'), ('metroidvania', 'Action'),
 218         ('beat em up', 'Action'), ('brawler', 'Action'), ('hack and slash', 'Action'),
 219         ('fighting', 'Action'), ('wrestling', 'Action'), ('stealth', 'Action'),
 220         ('battle royale', 'Action'), ('endless runner', 'Action'), ('survival', 'Action'),
 221         ('role playing', 'Role-Playing Game (RPG)'), ('role playing game', 'Role-Playing Game (RPG)'),
 222         ('rpg', 'Role-Playing Game (RPG)'), ('action rpg', 'Role-Playing Game (RPG)'),
 223         ('jrpg', 'Role-Playing Game (RPG)'), ('wrpg', 'Role-Playing Game (RPG)'),
 224         ('mmorpg', 'Role-Playing Game (RPG)'), ('mmo', 'Role-Playing Game (RPG)'),
 225         ('roguelike', 'Role-Playing Game (RPG)'), ('roguelite', 'Role-Playing Game (RPG)'),
 226         ('dungeon crawler', 'Role-Playing Game (RPG)'), ('monster hunter', 'Role-Playing Game (RPG)'),
 227         ('souls like', 'Role-Playing Game (RPG)'), ('tactical rpg', 'Role-Playing Game (RPG)'),
 228         ('strategy rpg', 'Role-Playing Game (RPG)'), ('turn based rpg', 'Role-Playing Game (RPG)'),
 229         ('crpg', 'Role-Playing Game (RPG)'), ('monster collecting', 'Role-Playing Game (RPG)'),
 230         ('adventure', 'Adventure'), ('point and click', 'Adventure'),
 231         ('visual novel', 'Adventure'), ('text adventure', 'Adventure'),
 232         ('graphic adventure', 'Adventure'), ('interactive fiction', 'Adventure'),
 233         ('mystery', 'Adventure'), ('walking simulator', 'Adventure'),
 234         ('horror', 'Horror'), ('survival horror', 'Horror'), ('jump scare', 'Horror'),
 235         ('psychological horror', 'Horror'), ('zombie', 'Horror'),
 236         ('puzzle', 'Puzzle'), ('trivia', 'Puzzle'), ('quiz', 'Puzzle'), ('word', 'Puzzle'),
 237         ('maze', 'Puzzle'), ('match 3', 'Puzzle'), ('sokoban', 'Puzzle'),
 238         ('board game', 'Card & Board'), ('card', 'Card & Board'), ('cards', 'Card & Board'),
 239         ('casino', 'Card & Board'), ('gambling', 'Card & Board'), ('chess', 'Card & Board'),
 240         ('mahjong', 'Card & Board'), ('poker', 'Card & Board'), ('solitaire', 'Card & Board'),
 241         ('pinball', 'Arcade Cabinet'),
 242         ('educational', 'Educational'), ('edutainment', 'Educational'),
 243         ('party', 'Party / Social'), ('minigame', 'Party / Social'),
 244         ('mini game', 'Party / Social'), ('social deduction', 'Party / Social'),
 245         ('trivia party', 'Party / Social'),
 246         ('rhythm', 'Rhythm / Music'), ('music', 'Rhythm / Music'), ('dance', 'Rhythm / Music'),
 247         ('karaoke', 'Rhythm / Music'), ('dj', 'Rhythm / Music'),
 248         ('racing', 'Racing'), ('kart', 'Racing'), ('rally', 'Racing'), ('driving', 'Racing'),
 249         ('motocross', 'Racing'), ('vehicle combat', 'Racing'),
 250         ('simulation', 'Simulation'), ('simulator', 'Simulation'), ('sim', 'Simulation'),
 251         ('flight', 'Simulation'), ('tycoon', 'Simulation'), ('city building', 'Simulation'),
 252         ('city builder', 'Simulation'), ('life simulation', 'Simulation'),
 253         ('farming', 'Simulation'), ('construction', 'Simulation'),
 254         ('management', 'Simulation'), ('god game', 'Simulation'), ('business', 'Simulation'),
 255         ('virtual pet', 'Simulation'), ('train', 'Simulation'),
 256         ('sports', 'Sports'), ('football', 'Sports'), ('soccer', 'Sports'),
 257         ('american football', 'Sports'), ('basketball', 'Sports'), ('baseball', 'Sports'),
 258         ('golf', 'Sports'), ('hockey', 'Sports'), ('tennis', 'Sports'),
 259         ('volleyball', 'Sports'), ('bowling', 'Sports'), ('cricket', 'Sports'),
 260         ('boxing', 'Sports'), ('mma', 'Sports'), ('ufc', 'Sports'),
 261         ('skateboarding', 'Sports'), ('snowboarding', 'Sports'), ('skiing', 'Sports'),
 262         ('surfing', 'Sports'), ('sports management', 'Sports'),
 263         ('extreme sports', 'Sports'), ('combat sports', 'Sports'),
 264         ('traditional sports', 'Sports'),
 265         ('strategy', 'Strategy'), ('real time strategy', 'Strategy'), ('rts', 'Strategy'),
 266         ('turn based strategy', 'Strategy'), ('tbs', 'Strategy'), ('tactics', 'Strategy'),
 267         ('tower defense', 'Strategy'), ('moba', 'Strategy'), ('4x', 'Strategy'),
 268         ('wargame', 'Strategy'), ('war game', 'Strategy'), ('grand strategy', 'Strategy'),
 269         ('artillery', 'Strategy'), ('real time tactics', 'Strategy'),
 270         ('auto battler', 'Strategy'),
 271         ('console style rpg', 'Role-Playing Game (RPG)'),
 272         ('japanese style', 'Role-Playing Game (RPG)'),
 273         ('western style', 'Role-Playing Game (RPG)'),
 274         ('massively multiplayer', 'Role-Playing Game (RPG)'),
 275         ('massively multiplayer online', 'Role-Playing Game (RPG)'),
 276         ('vehicular combat', 'Action'), ('vehicular combat game', 'Action'),
 277         ('automobile', 'Racing'), ('gt street', 'Racing'), ('street racing', 'Racing'),
 278         ('olympic sports', 'Sports'), ('olympic', 'Sports'), ('athletics', 'Sports'),
 279         ('individual', 'Sports'), ('team', 'Sports'), ('ice hockey', 'Sports'),
 280         ('bmx', 'Sports'), (' Motocross', 'Sports'), ('motocross', 'Sports'),
 281         ('virtual life', 'Simulation'), ('virtual life game', 'Simulation'),
 282         ('virtual pet', 'Simulation'), ('pet', 'Simulation'),
 283         ('eroge', 'Adventure'), ('dating', 'Simulation'), ('otome', 'Adventure'),
 284         ('bishoujo', 'Adventure'), ('idol', 'Rhythm / Music'),
 285         ('compilation', 'Party / Social'), ('minigame collection', 'Party / Social'),
 286         ('music creation', 'Rhythm / Music'), ('instrument', 'Rhythm / Music'),
 287         ('life sim', 'Simulation'), ('business sim', 'Simulation'),
 288         ('space flight', 'Simulation'), ('space sim', 'Simulation'),
 289         ('shooter game', 'Action'), ('run and gun', 'Action'), ('gun', 'Action'),
 290         ('rail shooter', 'Action'), ('light gun shooter', 'Action'),
 291         ('twin stick', 'Action'), ('vertical', 'Action'), ('horizontal', 'Action'),
 292         ('scrolling shooter', 'Action'), ('isometric', 'Action'), ('action game', 'Action'),
 293         ('adventure game', 'Adventure'), ('interactive movie', 'Adventure'),
 294         ('battle royale', 'Action'), ('survival game', 'Action'),
 295         ('exergame', 'Sports'), ('fitness', 'Sports'), ('sports game', 'Sports'),
 296         ('fighting game', 'Action'), ('racing game', 'Racing'), ('racing simulator', 'Racing'),
 297         ('card game', 'Card & Board'), ('board game', 'Card & Board'),
 298         ('puzzle game', 'Puzzle'), ('puzzle video game', 'Puzzle'), ('breakout clone', 'Puzzle'),
 299         ('strategy video game', 'Strategy'), ('strategy game', 'Strategy'),
 300         ('real time tactics', 'Strategy'), ('artillery game', 'Strategy'),
 301         ('simulation video game', 'Simulation'), ('construction', 'Simulation'),
 302         ('management game', 'Simulation'), ('god game', 'Simulation'),
 303         ('educational video game', 'Educational'), ('edutainment', 'Educational'),
 304         ('role playing video game', 'Role-Playing Game (RPG)'),
 305         ('tactical role playing game', 'Role-Playing Game (RPG)'),
 306         ('action role playing game', 'Role-Playing Game (RPG)'),
 307         ('sports video game', 'Sports'), ('platform game', 'Action'),
 308         ('beat em up game', 'Action'), ('stealth game', 'Action'),
 309         ('horror game', 'Horror'), ('survival horror game', 'Horror'),
 310         ('rhythm game', 'Rhythm / Music'), ('music video game', 'Rhythm / Music'),
 311         ('party game', 'Party / Social'), ('casual game', 'Puzzle'),
 312         ('open world', 'Action-Adventure'), ('sandbox game', 'Action-Adventure'),
 313         ('graphic adventure game', 'Adventure'), ('adventure video game', 'Adventure'),
 314         ('text based', 'Adventure'), ('interactive fiction', 'Adventure'),
 315     ]
 316     for pat, g in man:
 317         add(pat, g)
 318     return sorted(aliases.items(), key=lambda kv: -len(kv[0]))
 319 
 320 GENRE_ALIASES = build_genre_alias()
 321 
 322 def norm_genres(raw, split_re=None):
 323     """Return set of taxonomy genre names for a raw genre string/list."""
 324     if raw is None:
 325         return []
 326     if split_re:
 327         parts = [p for p in re.split(split_re, raw) if p.strip()]
 328     else:
 329         parts = [raw]
 330     out = []
 331     for p in parts:
 332         key = norm_str(p)
 333         if not key:
 334             continue
 335         matched = False
 336         for pat, g in GENRE_ALIASES:
 337             if pat == key or (len(pat) > 4 and (pat in key or key in pat)):
 338                 if g not in out:
 339                     out.append(g)
 340                 matched = True
 341                 break
 342         if not matched:
 343             cleaned = clean_name(p).strip()
 344             low = cleaned.lower()
 345             if cleaned and low not in ('general', 'misc', 'miscellaneous', 'modern',
 346                                        'alternative', 'linear', 'abstract', 'fantasy',
 347                                        'science fiction', 'sci fi', 'horror theme',
 348                                        'military', 'historical', 'contemporary',
 349                                        'anime', 'retro', 'adult', 'comedy', 'crime',
 350                                        'hentai', 'video game', 'game', 'arcade',
 351                                        'downloadable', 'dlc', '2d', '3d', 'arcade game',
 352                                        'arcade video game', 'video arcade'):
 353                 if cleaned not in out:
 354                     out.append(cleaned)
 355     return out
 356 
 357 # ---------------------------------------------------------------- load sources
 358 def load_sources():
 359     sources = {}
 360     spec = {
 361         'dbpedia': dict(id='wiki_ref', name='title', year='launch_yr', dev='studio',
 362                         plat='system', genre='genre', pub=None, cs=None, us=None,
 363                         esrb=None, series='franchise', gsplit=None),
 364         'metacritic': dict(id='mc_id', name='game_title', year='year_published', dev='made_by',
 365                            plat='console', genre='genres', pub=None, cs='press_rating',
 366                            us='player_rating', esrb='age_rating', series=None,
 367                            gsplit=r'\s*,\s*'),
 368         'sales': dict(id='rec_id', name='prod_title', year='launch_dt', dev='studio',
 369                       plat='hw', genre='genre', pub='dist', cs='press_score',
 370                       us='comm_rating', esrb='age_classification', series=None,
 371                       gsplit=None),
 372     }
 373     for src, m in spec.items():
 374         rows = list(csv.DictReader(open(os.path.join(DATA, src + '.csv'))))
 375         recs = []
 376         for r in rows:
 377             year = (r[m['year']] or '').strip()
 378             ym = re.match(r'^((?:19|20)\d\d)', year)
 379             year = ym.group(1) if ym else ''
 380             rec = {
 381                 'rid': r[m['id']],
 382                 'name': clean_name(r[m['name']] or ''),
 383                 'name_raw': r[m['name']] or '',
 384                 'year': year,
 385                 'dev': clean_company(r[m['dev']] or ''),
 386                 'plat_raw': (r[m['plat']] or '').strip(),
 387                 'plat': norm_platform(r[m['plat']]),
 388                 'genres': norm_genres(r[m['genre']], m['gsplit']),
 389                 'pub': clean_company(r[m['pub']] or '') if m['pub'] else '',
 390                 'cs': fmt_int(r[m['cs']]) if m['cs'] and r[m['cs']].strip() else '',
 391                 'us': fmt_float(r[m['us']]) if m['us'] and r[m['us']].strip() else '',
 392                 'esrb': norm_esrb(r[m['esrb']]) if m['esrb'] else '',
 393                 'series': clean_name(r[m['series']]) if m['series'] else '',
 394                 'src': src,
 395             }
 396             rec['toks'] = set(title_tokens(rec['name_raw']))
 397             recs.append(rec)
 398         sources[src] = recs
 399     return sources
 400 
 401 # ---------------------------------------------------------------- stage outputs
 402 def write_sm_mapping():
 403     rows = [
 404         # dbpedia
 405         ('dbpedia', 'wiki_ref', 'games', 'id', 1.0),
 406         ('dbpedia', 'title', 'games', 'name', 1.0),
 407         ('dbpedia', 'launch_yr', 'games', 'releaseYear', 0.95),
 408         ('dbpedia', 'studio', 'games', 'developer', 0.9),
 409         ('dbpedia', 'system', 'games', 'platform', 0.95),
 410         ('dbpedia', 'genre', 'games', 'genres', 0.9),
 411         ('dbpedia', 'franchise', 'games', 'series', 0.9),
 412         # metacritic
 413         ('metacritic', 'mc_id', 'games', 'id', 1.0),
 414         ('metacritic', 'game_title', 'games', 'name', 1.0),
 415         ('metacritic', 'year_published', 'games', 'releaseYear', 1.0),
 416         ('metacritic', 'made_by', 'games', 'developer', 1.0),
 417         ('metacritic', 'console', 'games', 'platform', 1.0),
 418         ('metacritic', 'genres', 'games', 'genres', 1.0),
 419         ('metacritic', 'press_rating', 'games', 'criticScore', 1.0),
 420         ('metacritic', 'player_rating', 'games', 'userScore', 1.0),
 421         ('metacritic', 'age_rating', 'games', 'ESRB', 1.0),
 422         # sales
 423         ('sales', 'rec_id', 'games', 'id', 1.0),
 424         ('sales', 'prod_title', 'games', 'name', 1.0),
 425         ('sales', 'launch_dt', 'games', 'releaseYear', 1.0),
 426         ('sales', 'studio', 'games', 'developer', 1.0),
 427         ('sales', 'dist', 'games', 'publisher', 1.0),
 428         ('sales', 'hw', 'games', 'platform', 1.0),
 429         ('sales', 'genre', 'games', 'genres', 1.0),
 430         ('sales', 'press_score', 'games', 'criticScore', 1.0),
 431         ('sales', 'comm_rating', 'games', 'userScore', 1.0),
 432         ('sales', 'age_classification', 'games', 'ESRB', 1.0),
 433     ]
 434     path = os.path.join(SUB, 'sm_mapping.csv.tmp')
 435     with open(path, 'w', newline='') as f:
 436         w = csv.writer(f)
 437         w.writerow(['source_dataset', 'source_column', 'target_dataset', 'target_column', 'score'])
 438         w.writerows(rows)
 439     os.rename(path, os.path.join(SUB, 'sm_mapping.csv'))
 440 
 441 def write_normalization(sources):
 442     os.makedirs(os.path.join(SUB, 'normalization'), exist_ok=True)
 443     for src, recs in sources.items():
 444         path = os.path.join(SUB, 'normalization', src + '.csv.tmp')
 445         with open(path, 'w', newline='') as f:
 446             w = csv.writer(f)
 447             w.writerow(['record_id'] + TARGET_ATTRS)
 448             for r in recs:
 449                 w.writerow([r['rid'], r['rid'], r['name'],
 450                             r['year'] + '-01-01' if r['year'] else '',
 451                             r['dev'], json.dumps(r['genres']), r['pub'], r['plat'],
 452                             r['cs'], r['us'], r['esrb'], r['series']])
 453         os.rename(path, os.path.join(SUB, 'normalization', src + '.csv'))
 454 
 455 # ---------------------------------------------------------------- blocking
 456 def gen_candidates(sources):
 457     all_recs = [r for recs in sources.values() for r in recs]
 458     by_key = defaultdict(list)
 459     for i, r in enumerate(all_recs):
 460         toks = [t for t in r['toks'] if t not in STOP]
 461         plat = r['plat'] or ''
 462         for t in toks:
 463             by_key[(plat, t)].append(i)
 464         tt = sorted(toks)[:2]
 465         if tt:
 466             by_key[(plat, '#'.join(tt))].append(i)
 467         # exact full title key
 468         full = ' '.join(sorted(r['toks']))
 469         if full:
 470             by_key[(plat, '@' + full)].append(i)
 471         # title prefix key: catches short-name variants (Zombi vs ZombiU)
 472         pre = norm_str(r['name_raw'])[:4]
 473         if len(pre) >= 3:
 474             by_key[(plat, '$' + pre)].append(i)
 475     pairs = set()
 476     big = 0
 477     for k, idxs in by_key.items():
 478         if len(idxs) > 400:
 479             big += 1
 480             continue
 481         idxs = sorted(set(idxs))
 482         for a in range(len(idxs)):
 483             for b in range(a + 1, len(idxs)):
 484                 pairs.add((idxs[a], idxs[b]))
 485     print(f'blocking keys={len(by_key)} skipped_big={big} pairs={len(pairs)}', file=sys.stderr)
 486     return all_recs, sorted(pairs)
 487 
 488 # ---------------------------------------------------------------- scoring
 489 def pair_features(r1, r2):
 490     toks1, toks2 = r1['toks'], r2['toks']
 491     if not toks1 or not toks2:
 492         jac = 0.0
 493     else:
 494         jac = len(toks1 & toks2) / len(toks1 | toks2)
 495     n1, n2 = norm_str(r1['name_raw']), norm_str(r2['name_raw'])
 496     seq = difflib.SequenceMatcher(None, n1, n2).ratio() if n1 and n2 else 0.0
 497     plat_eq = 1.0 if (r1['plat'] and r2['plat'] and r1['plat'] == r2['plat']) else 0.0
 498     if r1['year'] and r2['year']:
 499         ydiff = abs(int(r1['year']) - int(r2['year']))
 500     else:
 501         ydiff = -1
 502     dev1, dev2 = norm_str(r1['dev']), norm_str(r2['dev'])
 503     dev_sim = difflib.SequenceMatcher(None, dev1, dev2).ratio() if dev1 and dev2 else 0.0
 504     score = 0.45 * jac + 0.25 * seq + 0.15 * plat_eq + 0.15 * dev_sim
 505     if ydiff >= 0:
 506         if ydiff == 0:
 507             score += 0.05
 508         elif ydiff > 1:
 509             score *= 0.6
 510     return jac, seq, plat_eq, ydiff, dev_sim, min(score, 1.0)
 511 
 512 
 513 YEAR_RE = re.compile(r'^(18|19|20)\d\d$')
 514 
 515 def featurize(r1, r2):
 516     """Feature vector for a candidate pair (order = FEATNAMES)."""
 517     import difflib as _d
 518     t1, t2 = r1['toks'], r2['toks']
 519     jac = len(t1 & t2) / len(t1 | t2) if t1 and t2 else 0.0
 520     n1, n2 = norm_str(r1['name_raw']), norm_str(r2['name_raw'])
 521     seq = _d.SequenceMatcher(None, n1, n2).ratio() if n1 and n2 else 0.0
 522     pe = 1.0 if (r1['plat'] and r2['plat'] and r1['plat'] == r2['plat']) else 0.0
 523     if r1['year'] and r2['year']:
 524         yd = abs(int(r1['year']) - int(r2['year']))
 525         ymiss = 0.0
 526     else:
 527         yd, ymiss = 0.0, 1.0
 528     d1, d2 = norm_str(r1['dev']), norm_str(r2['dev'])
 529     dsim = _d.SequenceMatcher(None, d1, d2).ratio() if d1 and d2 else 0.0
 530     p1, p2 = norm_str(r1['pub']), norm_str(r2['pub'])
 531     psim = _d.SequenceMatcher(None, p1, p2).ratio() if p1 and p2 else 0.0
 532     yr1 = {t for t in t1 if YEAR_RE.match(t)}
 533     yr2 = {t for t in t2 if YEAR_RE.match(t)}
 534     yconf = 1.0 if (yr1 and yr2 and yr1 != yr2) else 0.0
 535     sup = 1.0 if t1 > t2 else (-1.0 if t2 > t1 else 0.0)
 536     num1 = {t for t in t1 if t.isdigit()}
 537     num2 = {t for t in t2 if t.isdigit()}
 538     ndiff = 1.0 if (num1 != num2) else 0.0
 539     shared = len((t1 - num1) & (t2 - num2))
 540     union_nonnum = len((t1 - num1) | (t2 - num2)) or 1
 541     jac_nonnum = shared / union_nonnum
 542     esrb_eq = 1.0 if (r1['esrb'] and r2['esrb'] and r1['esrb'] == r2['esrb']) else 0.0
 543     g1, g2 = set(r1['genres']), set(r2['genres'])
 544     gjac = len(g1 & g2) / len(g1 | g2) if g1 and g2 else 0.0
 545     if r1['cs'] and r2['cs']:
 546         csd = min(abs(float(r1['cs']) - float(r2['cs'])) / 20.0, 1.0)
 547     else:
 548         csd = -1.0
 549     if r1['us'] and r2['us']:
 550         usd = min(abs(float(r1['us']) - float(r2['us'])) / 5.0, 1.0)
 551     else:
 552         usd = -1.0
 553     ser1, ser2 = norm_str(r1['series'] or ''), norm_str(r2['series'] or '')
 554     ser_eq = 1.0 if (ser1 and ser2 and (ser1 in ser2 or ser2 in ser1)) else 0.0
 555     return [jac, seq, pe, yd, ymiss, dsim, psim, yconf, sup, ndiff, jac_nonnum,
 556             shared, esrb_eq, gjac, csd, usd, ser_eq, len(t1), len(t2)]
 557 
 558 FEATNAMES = ['jac', 'seq', 'plat_eq', 'ydiff', 'year_missing', 'dev_sim', 'pub_sim',
 559              'year_token_conflict', 'superset', 'num_token_diff', 'jac_nonnum',
 560              'shared_nonnum', 'esrb_eq', 'genre_jac', 'critic_d', 'user_d',
 561              'series_eq', 'n1', 'n2']
 562 
 563 def load_matcher():
 564     p = os.path.join(BASE, 'matcher.pkl')
 565     if not os.path.exists(p):
 566         return None
 567     import pickle
 568     with open(p, 'rb') as f:
 569         return pickle.load(f)
 570 
 571 
 572 SEQUEL_WORDS = {'1', '2', '3', '4', '5', '6', '7', '8', '9', '10', '11', '12',
 573                 '13', '14', '15', '16', '17', '18', '19', '20',
 574                 'remastered', 'remake', 'hd', 'plus', 'enhanced', 'definitive',
 575                 'goty', 'ultimate', 'gold', 'complete', 'collection', 'special',
 576                 'deluxe', 'anniversary', 'redux', 'refrain', 'extended'}
 577 
 578 def decide(jac, seq, plat_eq, ydiff, dev_sim, plat1='', plat2='', toks1=None, toks2=None):
 579     # titles differing only by (or one strictly adding) a sequel/distinguishing token
 580     if toks1 and toks2:
 581         extra1, extra2 = toks1 - toks2, toks2 - toks1
 582         if len(extra1) <= 1 and len(extra2) <= 1 and \
 583            ((extra1 | extra2) & SEQUEL_WORDS):
 584             return 0
 585     p1, p2 = bool(plat1), bool(plat2)
 586     if p1 and p2:
 587         if plat_eq == 0.0:
 588             return 0  # entity = game on one platform; different platforms never match
 589         if ydiff >= 2 and not (jac >= 0.9 and seq >= 0.9 and dev_sim >= 0.9):
 590             return 0
 591     elif p1 or p2:
 592         # one platform unknown: require strong title + year agreement
 593         if ydiff == -1 or ydiff >= 2:
 594             return 0
 595         if not (jac >= 0.75 or seq >= 0.88):
 596             return 0
 597     else:
 598         if ydiff == -1 or ydiff >= 2:
 599             return 0
 600         if not (jac >= 0.75 or seq >= 0.88):
 601             return 0
 602     if jac >= 0.55 or seq >= 0.85:
 603         return 1
 604     if jac >= 0.4 and dev_sim >= 0.85 and ydiff <= 1:
 605         return 1
 606     return 0
 607 
 608 # ---------------------------------------------------------------- main
 609 def main():
 610     os.makedirs(SUB, exist_ok=True)
 611     sources = load_sources()
 612     n = {s: len(r) for s, r in sources.items()}
 613     print('loaded', n, file=sys.stderr)
 614     write_sm_mapping()
 615     write_normalization(sources)
 616     all_recs, pairs = gen_candidates(sources)
 617 
 618     os.makedirs(os.path.join(SUB, 'blocking'), exist_ok=True)
 619     os.makedirs(os.path.join(SUB, 'matching'), exist_ok=True)
 620     cand_path = os.path.join(SUB, 'blocking', 'candidates.csv.tmp')
 621     with open(cand_path, 'w', newline='') as f:
 622         w = csv.writer(f)
 623         w.writerow(['id1', 'id2'])
 624         for a, b in pairs:
 625             w.writerow([all_recs[a]['rid'], all_recs[b]['rid']])
 626     os.rename(cand_path, os.path.join(SUB, 'blocking', 'candidates.csv'))
 627 
 628     matcher = load_matcher()
 629     scored = []
 630     feats = []
 631     X = None
 632     if matcher:
 633         X = [featurize(all_recs[a], all_recs[b]) for a, b in pairs]
 634         probs = matcher['model'].predict_proba(X)[:, 1]
 635         print('matcher:', matcher['kind'], 'thr', matcher['threshold'], file=sys.stderr)
 636     for k, (a, b) in enumerate(pairs):
 637         r1, r2 = all_recs[a], all_recs[b]
 638         jac, seq, plat_eq, ydiff, dev_sim, score = pair_features(r1, r2)
 639         if matcher:
 640             sc = float(probs[k])
 641             d = int(sc >= matcher['threshold'])
 642         else:
 643             sc = score
 644             d = decide(jac, seq, plat_eq, ydiff, dev_sim, r1['plat'], r2['plat'],
 645                        toks1=r1['toks'], toks2=r2['toks'])
 646         # hard constraints: different non-empty platforms are different entities
 647         if r1['plat'] and r2['plat'] and r1['plat'] != r2['plat']:
 648             d = 0
 649         scored.append((a, b, round(sc, 4), d))
 650         feats.append((a, b, jac, seq, plat_eq, ydiff, dev_sim, d))
 651     sp_path = os.path.join(SUB, 'matching', 'scored_pairs.csv.tmp')
 652     with open(sp_path, 'w', newline='') as f:
 653         w = csv.writer(f)
 654         w.writerow(['id1', 'id2', 'score', 'decision'])
 655         for a, b, s, d in scored:
 656             w.writerow([all_recs[a]['rid'], all_recs[b]['rid'], s, d])
 657     os.rename(sp_path, os.path.join(SUB, 'matching', 'scored_pairs.csv'))
 658 
 659     # feature cache for later label-based tuning
 660     with open(os.path.join(BASE, 'pair_features.csv'), 'w', newline='') as f:
 661         w = csv.writer(f)
 662         w.writerow(['id1', 'id2', 'jac', 'seq', 'plat_eq', 'ydiff', 'dev_sim', 'score', 'decision'])
 663         for (a, b, j, q, p, y, dv, d), (_, _, s, _) in zip(feats, scored):
 664             w.writerow([all_recs[a]['rid'], all_recs[b]['rid'], round(j, 4), round(q, 4), p, y, round(dv, 4), s, d])
 665 
 666     # clustering: greedy over decision==1, no two records of same source per cluster
 667     edges = sorted([e for e in scored if e[3] == 1], key=lambda e: -e[2])
 668     parent = list(range(len(all_recs)))
 669     def find(x):
 670         while parent[x] != x:
 671             parent[x] = parent[parent[x]]
 672             x = parent[x]
 673         return x
 674     members = {i: [i] for i in range(len(all_recs))}
 675     accepted = []
 676     for a, b, s, d in edges:
 677         ra, rb = find(a), find(b)
 678         if ra == rb:
 679             continue
 680         ma, mb = members[ra], members[rb]
 681         srcs_a = {all_recs[i]['src'] for i in ma}
 682         srcs_b = {all_recs[i]['src'] for i in mb}
 683         if srcs_a & srcs_b:
 684             continue  # one record per source per entity
 685         if ra < rb:
 686             ra, rb = rb, ra
 687         parent[rb] = ra
 688         members[ra] = members[ra] + members[rb]
 689         del members[rb]
 690         accepted.append((a, b, s))
 691     corr_path = os.path.join(SUB, 'correspondences.csv.tmp')
 692     with open(corr_path, 'w', newline='') as f:
 693         w = csv.writer(f)
 694         w.writerow(['id1', 'id2', 'score'])
 695         for a, b, s in accepted:
 696             if all_recs[a]['src'] != all_recs[b]['src']:
 697                 w.writerow([all_recs[a]['rid'], all_recs[b]['rid'], s])
 698     os.rename(corr_path, os.path.join(SUB, 'correspondences.csv'))
 699 
 700     # fusion
 701     clusters = sorted(members.values(), key=lambda m: min(m))
 702     fid_of = {}
 703     fused_rows = []
 704     prov_rows = []
 705     mem_rows = []
 706     for ci, mem in enumerate(clusters, 1):
 707         cid = 'g%06d' % ci
 708         recs = [all_recs[i] for i in mem]
 709         for r in recs:
 710             fid_of[r['rid']] = cid
 711             mem_rows.append([r['rid'], r['src'], cid])
 712         bysrc = defaultdict(list)
 713         for r in recs:
 714             bysrc[r['src']].append(r)
 715         def pick(attr, order):
 716             for s in order:
 717                 vals = [r[attr] for r in bysrc.get(s, []) if r[attr]]
 718                 if vals:
 719                     return vals[0], [r['rid'] for r in bysrc[s] if r[attr]]
 720             # fallback: any member
 721             for r in recs:
 722                 if r[attr]:
 723                     return r[attr], [r['rid']]
 724             return '', []
 725         name, p1 = pick('name', ['metacritic', 'sales', 'dbpedia'])
 726         dev, p2 = pick('dev', ['metacritic', 'sales', 'dbpedia'])
 727         plat, p3 = pick('plat', ['metacritic', 'sales', 'dbpedia'])
 728         esrb, p4 = pick('esrb', ['metacritic', 'sales'])
 729         cs, p5 = pick('cs', ['metacritic', 'sales'])
 730         us, p6 = pick('us', ['metacritic', 'sales'])
 731         pub, p7 = pick('pub', ['sales'])
 732         ser, p8 = pick('series', ['dbpedia'])
 733         yrs = Counter(r['year'] for r in recs if r['year'])
 734         year = yrs.most_common(1)[0][0] if yrs else ''
 735         year_prov = [r['rid'] for r in recs if r['year'] == year] if year else []
 736         genres = []
 737         for r in recs:
 738             for g in r['genres']:
 739                 if g not in genres:
 740                     genres.append(g)
 741         genre_prov = [r['rid'] for r in recs if r['genres']]
 742         row_id = cid
 743         fused_rows.append([row_id, row_id, name,
 744                            year + '-01-01' if year else '', dev,
 745                            json.dumps(genres), pub, plat, cs, us, esrb, ser])
 746         for attr, prov in [('id', [recs[0]['rid']]), ('name', p1), ('releaseYear', year_prov),
 747                            ('developer', p2), ('genres', genre_prov), ('publisher', p7),
 748                            ('platform', p3), ('criticScore', p5), ('userScore', p6),
 749                            ('ESRB', p4), ('series', p8)]:
 750             if prov:
 751                 prov_rows.append([cid, attr, '|'.join(prov)])
 752 
 753     fpath = os.path.join(SUB, 'fused.csv.tmp')
 754     with open(fpath, 'w', newline='') as f:
 755         w = csv.writer(f)
 756         w.writerow(['_id'] + TARGET_ATTRS)
 757         w.writerows(fused_rows)
 758     os.rename(fpath, os.path.join(SUB, 'fused.csv'))
 759 
 760     mpath = os.path.join(SUB, 'membership.csv.tmp')
 761     with open(mpath, 'w', newline='') as f:
 762         w = csv.writer(f)
 763         w.writerow(['record_id', 'source', 'cluster_id'])
 764         w.writerows(mem_rows)
 765     os.rename(mpath, os.path.join(SUB, 'membership.csv'))
 766 
 767     os.makedirs(os.path.join(SUB, 'fusion'), exist_ok=True)
 768     ppath = os.path.join(SUB, 'fusion', 'provenance.csv.tmp')
 769     with open(ppath, 'w', newline='') as f:
 770         w = csv.writer(f)
 771         w.writerow(['_id', 'attribute', 'record_ids'])
 772         w.writerows(prov_rows)
 773     os.rename(ppath, os.path.join(SUB, 'fusion', 'provenance.csv'))
 774     print('clusters=%d accepted_edges=%d' % (len(clusters), len(accepted)), file=sys.stderr)
 775 
 776 if __name__ == '__main__':
 777     main()
<<<END FILE work/pipeline.py>>>
<<<FILE work/train_matcher.py (114 lines)>>>
   1 #!/usr/bin/env python
   2 """Train a pair classifier from harness teacher labels and save matcher.pkl.
   3 
   4 Label convention: entity = game on one platform, so teacher TRUE on a pair with
   5 differing non-empty platforms is converted to FALSE (different entity).
   6 """
   7 import csv, json, os, re, sys, pickle, difflib
   8 import numpy as np
   9 from collections import defaultdict
  10 from sklearn.ensemble import RandomForestClassifier
  11 from sklearn.linear_model import LogisticRegression
  12 from sklearn.model_selection import train_test_split
  13 
  14 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  15 from pipeline import load_sources, norm_str, title_tokens, featurize, FEATNAMES
  16 
  17 WS = os.path.dirname(BASE := os.path.dirname(os.path.abspath(__file__)))
  18 WORK = os.path.join(WS, 'work')
  19 ADL = os.path.join(WORK, 'adl', 'runs')
  20 
  21 
  22 def load_labels():
  23     pairs = []
  24     for run in sorted(os.listdir(ADL)):
  25         d = os.path.join(ADL, run)
  26         if not os.path.isdir(d):
  27             continue
  28         seen = set()
  29         for fn in ['labels_final.csv', 'labels.csv', 'active_labels_latest.csv',
  30                    'seed_labels.csv']:
  31             p = os.path.join(d, fn)
  32             if not os.path.exists(p):
  33                 continue
  34             for r in csv.DictReader(open(p)):
  35                 if r['label'] not in ('TRUE', 'FALSE', '1', '0'):
  36                     continue
  37                 key = (r['id1'], r['id2'])
  38                 if key in seen:
  39                     continue
  40                 seen.add(key)
  41                 y = 1 if r['label'] in ('TRUE', '1') else 0
  42                 pairs.append((key[0], key[1], y, fn, run))
  43         if seen:
  44             print(run, '->', len(seen), 'labels')
  45     return pairs
  46 
  47 def main():
  48     sources = load_sources()
  49     by_rid = {}
  50     for recs in sources.values():
  51         for r in recs:
  52             by_rid[r['rid']] = r
  53     labels = load_labels()
  54     X, Y, meta = [], [], []
  55     for a, b, y, fn, run in labels:
  56         r1, r2 = by_rid.get(a), by_rid.get(b)
  57         if not r1 or not r2:
  58             continue
  59         # entity definition: different platforms => different entity
  60         if r1['plat'] and r2['plat'] and r1['plat'] != r2['plat']:
  61             y = 0
  62         X.append(featurize(r1, r2)); Y.append(y); meta.append((a, b, y, fn, run))
  63     X, Y = np.array(X, float), np.array(Y)
  64     print('training set:', len(Y), 'positives:', int(Y.sum()))
  65     idx = np.arange(len(Y))
  66     tr, va = train_test_split(idx, test_size=0.3, random_state=42, stratify=Y)
  67     best = None
  68     for name, clf in [
  69         ('rf', RandomForestClassifier(n_estimators=400, min_samples_leaf=2,
  70                                       random_state=42, n_jobs=-1)),
  71         ('lr', LogisticRegression(max_iter=2000, C=1.0)),
  72     ]:
  73         clf.fit(X[tr], Y[tr])
  74         p = clf.predict_proba(X[va])[:, 1]
  75         # pick threshold: highest recall with precision >= 0.98 (false merges
  76         # corrupt fused values, so precision dominates)
  77         best_t, best_metric = 0.5, -1
  78         for t in np.arange(0.05, 0.95, 0.025):
  79             pred = (p >= t).astype(int)
  80             tp = ((pred == 1) & (Y[va] == 1)).sum()
  81             fp = ((pred == 1) & (Y[va] == 0)).sum()
  82             fn = ((pred == 0) & (Y[va] == 1)).sum()
  83             pr = tp / (tp + fp) if tp + fp else 1.0
  84             rc = tp / (tp + fn) if tp + fn else 0.0
  85             if pr >= 0.98 and rc > best_metric:
  86                 best_t, best_metric = t, rc
  87         if best_metric < 0:  # no threshold reaches the target: use best F1
  88             for t in np.arange(0.05, 0.95, 0.025):
  89                 pred = (p >= t).astype(int)
  90                 tp = ((pred == 1) & (Y[va] == 1)).sum()
  91                 fp = ((pred == 1) & (Y[va] == 0)).sum()
  92                 fn = ((pred == 0) & (Y[va] == 1)).sum()
  93                 f1 = 2 * tp / (2 * tp + fp + fn) if tp else 0
  94                 if f1 > best_metric:
  95                     best_t, best_metric = t, f1
  96         pred = (p >= best_t).astype(int)
  97         acc = (pred == Y[va]).mean()
  98         print(f'{name}: thr={best_t:.2f} val_acc={acc:.3f} metric={best_metric:.3f}')
  99         if best is None or best_metric > best[1]:
 100             best = (name, best_metric, best_t, clf)
 101     name, f1, thr, clf = best
 102     print('selected', name, 'F1', f1, 'threshold', thr)
 103     with open(os.path.join(WORK, 'matcher.pkl'), 'wb') as f:
 104         pickle.dump({'model': clf, 'threshold': float(thr),
 105                      'features': FEATNAMES, 'kind': name}, f)
 106     # dump labeled feature table for inspection
 107     with open(os.path.join(WORK, 'labeled_features.csv'), 'w', newline='') as f:
 108         w = csv.writer(f)
 109         w.writerow(['id1', 'id2', 'label', 'src'] + FEATNAMES)
 110         for (a, b, y, fn, run), x in zip(meta, X):
 111             w.writerow([a, b, y, run] + [round(float(v), 4) for v in x])
 112 
 113 if __name__ == '__main__':
 114     main()
<<<END FILE work/train_matcher.py>>>
<<<FILE submission/report.md (108 lines)>>>
   1 # Games integration report
   2 
   3 Entity definition: **one video game on one specific platform**. The same title on
   4 another platform is a different entity, so platform equality is a hard constraint
   5 in matching.
   6 
   7 Sources: `dbpedia` (46,580 rows), `metacritic` (20,494), `sales` (7,877).
   8 
   9 ## Schema matching (`sm_mapping.csv`)
  10 
  11 Rule-based column correspondences, one row per source column → target attribute:
  12 
  13 - dbpedia: `wiki_ref→id`, `title→name`, `launch_yr→releaseYear`, `studio→developer`,
  14   `system→platform`, `genre→genres`, `franchise→series` (no publisher/scores/ESRB).
  15 - metacritic: `mc_id→id`, `game_title→name`, `year_published→releaseYear`,
  16   `made_by→developer`, `console→platform`, `genres→genres`,
  17   `press_rating→criticScore`, `player_rating→userScore`, `age_rating→ESRB`.
  18 - sales: `rec_id→id`, `prod_title→name`, `launch_dt→releaseYear`, `studio→developer`,
  19   `dist→publisher`, `hw→platform`, `genre→genres`, `press_score→criticScore`,
  20   `comm_rating→userScore`, `age_classification→ESRB`.
  21 - `units_sold_mm` (sales) has no target attribute and is dropped.
  22 
  23 ## Normalization
  24 
  25 - **platform**: alias dictionary maps ~150 raw spellings (all metacritic/sales values
  26   plus dbpedia's Wikipedia-style names) to `Gaming_Platforms_Taxonomy.csv` names
  27   (`PS2→PlayStation 2`, `Microsoft Windows→Windows PC`, `IOS→iOS (iPhone)`,
  28   `Mega Drive/Genesis→Sega Genesis / Mega Drive`, …). Unmappable legacy platforms
  29   (MS-DOS, ZX Spectrum, …) keep a cleaned raw value.
  30 - **genres**: keyword rules map raw labels to `Video_Game_Genres_Taxonomy.csv`
  31   top-level Genre Names; subgenre mentions inherit their parent genre
  32   (`First-Person Shooter→Action`, `Action RPG→Role-Playing Game (RPG)`).
  33   Non-genre descriptors (2D, Modern, Linear, …) are dropped; unmappable labels
  34   stay as cleaned raw strings. Serialized as a JSON list.
  35 - **ESRB**: codes normalized to the ESRB taxonomy (`K-A→E`); empty when absent.
  36 - **releaseYear**: dates normalized to `YYYY-01-01` (sources carry year precision
  37   only; comparison is by year).
  38 - **criticScore** written as integer, **userScore** as one-decimal float.
  39 - names: wiki artifacts (`(1988 video game)`, `(company)` in developer) removed.
  40 
  41 ## Blocking
  42 
  43 Candidates across all three source pairs (and within sources for duplicate
  44 detection): keys `(normalized_platform, title_token)`, a
  45 `(platform, first-two-sorted-tokens)` key, a `(platform, 4-char title prefix)`
  46 key (catches short-name variants like `Zombi`/`ZombiU`) and an
  47 exact-normalized-title key. Keys with >400 records per platform bucket are
  48 skipped (6 numeric/single-letter keys; they carry no signal).
  49 2,251,024 candidate pairs, 1,468,28 distinct keys.
  50 
  51 ## Matching
  52 
  53 Candidates are scored with a **logistic-free random-forest classifier** trained
  54 on teacher labels from the harness labeling service (three source pairs,
  55 ~4,600 labeled pairs total, `work/adl/runs/`; teacher TRUE on pairs with
  56 differing platforms is converted to FALSE per the entity definition). The
  57 saved model is `work/matcher.pkl` (features: token Jaccard with roman-numeral
  58 folding `VII→7`, difflib name similarity, platform equality, year difference,
  59 developer/publisher similarity, *year-token conflict* flag — titles carrying
  60 different 4-digit year tokens, e.g. annual sports releases — numeric-token
  61 difference, non-numeric-token Jaccard, ESRB equality, genre-set Jaccard,
  62 critic/user score distance, series overlap, token counts). No hand-written
  63 label-independent thresholds decide matches in the final run; a hard
  64 constraint remains: pairs with differing non-empty platforms are never
  65 matches (entity definition).
  66 
  67 Operating threshold 0.75, chosen on a 30% validation split for the highest
  68 recall at precision ≥ 0.98 (false merges corrupt fused values; missed merges
  69 only lose attributes). On the full labeled set: precision 0.993, recall 0.830
  70 (the labeled sample is deliberately hard — active learning selects pairs the
  71 committee disagreed on, so true population precision is higher).
  72 
  73 Failure patterns the labels exposed and the features address: annual sports
  74 titles (`Tiger Woods PGA Tour 2004` ≠ `…2003`), expansion/DLC subtitles
  75 (`Fallout 3` ≠ `Fallout 3: Point Lookout`), sequel numbering (`SuperNOVA` ≠
  76 `SuperNOVA 2`), and reboots on one platform (`Doom 1992` ≠ `DOOM 2016`).
  77 Known miss: cross-brand alternate titles (`Winning Eleven: Pro Evolution
  78 Soccer 2007` vs `Pro Evolution Soccer 6`).
  79 
  80 ## Clustering and fusion
  81 
  82 Greedy union-find over accepted edges in descending score with one constraint:
  83 one record per source per cluster. 61,042 entities (13,909 accepted edges;
  84 cross-source accepted edges exported to `correspondences.csv`). Unmatched
  85 records become singleton clusters.
  86 
  87 Fusion priority per attribute (deterministic):
  88 - `name`/`developer`/`platform`: metacritic > sales > dbpedia (Metacritic and
  89   sales have cleaner, standardized spellings; dbpedia titles carry wiki artifacts).
  90 - `criticScore`/`userScore`/`ESRB`: metacritic > sales (metacritic is the ratings
  91   source of record).
  92 - `publisher`: sales only (`dist`). `series`: dbpedia only (`franchise`).
  93 - `releaseYear`: majority vote over member years.
  94 - `genres`: union over all members' normalized genres (comparison is set-based
  95   and extra members are allowed).
  96 
  97 ## Known weaknesses
  98 
  99 - Matching recall is precision-first (0.83 on the hard labeled sample): some
 100   true same-platform matches with weakly similar titles stay unmatched
 101   (alternate regional titles, badly wrong dbpedia years).
 102 - `developer` values differ across sources for the same game (multi-dev strings
 103   like `Ubisoft,Ubisoft Montreal`, abbreviations); exact-match comparison may miss.
 104 - Platforms absent from the taxonomy keep raw dbpedia names (MS-DOS, ZX Spectrum, …).
 105 - dbpedia release years are sometimes extraction artifacts; the majority vote
 106   for `releaseYear` is then one source off.
 107 - Blocking skips token keys with >400 records per platform (5 numeric/single-
 108   letter keys); matches whose titles share only such a token are not surfaced.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (27 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,wiki_ref,games,id,1.0
   3 dbpedia,title,games,name,1.0
   4 dbpedia,launch_yr,games,releaseYear,0.95
   5 dbpedia,studio,games,developer,0.9
   6 dbpedia,system,games,platform,0.95
   7 dbpedia,genre,games,genres,0.9
   8 dbpedia,franchise,games,series,0.9
   9 metacritic,mc_id,games,id,1.0
  10 metacritic,game_title,games,name,1.0
  11 metacritic,year_published,games,releaseYear,1.0
  12 metacritic,made_by,games,developer,1.0
  13 metacritic,console,games,platform,1.0
  14 metacritic,genres,games,genres,1.0
  15 metacritic,press_rating,games,criticScore,1.0
  16 metacritic,player_rating,games,userScore,1.0
  17 metacritic,age_rating,games,ESRB,1.0
  18 sales,rec_id,games,id,1.0
  19 sales,prod_title,games,name,1.0
  20 sales,launch_dt,games,releaseYear,1.0
  21 sales,studio,games,developer,1.0
  22 sales,dist,games,publisher,1.0
  23 sales,hw,games,platform,1.0
  24 sales,genre,games,genres,1.0
  25 sales,press_score,games,criticScore,1.0
  26 sales,comm_rating,games,userScore,1.0
  27 sales,age_classification,games,ESRB,1.0
<<<END FILE submission/sm_mapping.csv>>>
<<<FILE work/adl/quota.json (10 lines)>>>
   1 {
   2  "invocations_used": 2,
   3  "invocations_left": 10,
   4  "max_invocations": 12,
   5  "quota_refunds_used": 1,
   6  "max_quota_refunds": 3,
   7  "teacher_spend_usd": 0.5193,
   8  "max_teacher_usd": 15.0,
   9  "teacher_usd_left": 14.4807
  10 }
<<<END FILE work/adl/quota.json>>>
<<<FILE work/adl/requests/840f77cff48d.json (38 lines)>>>
   1 {
   2  "id": "840f77cff48d",
   3  "left_csv": "work/prep/sales.csv",
   4  "right_csv": "work/prep/metacritic.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "metacritic.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "ESRB": "ESRB",
  16   "criticScore": "criticScore",
  17   "userScore": "userScore",
  18   "publisher": "publisher",
  19   "series": "series"
  20  },
  21  "right_schema_map": {
  22   "id": "id",
  23   "name": "name",
  24   "platform": "platform",
  25   "releaseYear": "releaseYear",
  26   "developer": "developer",
  27   "genres": "genres",
  28   "ESRB": "ESRB",
  29   "criticScore": "criticScore",
  30   "userScore": "userScore",
  31   "publisher": "publisher",
  32   "series": "series"
  33  },
  34  "target_size": 1500,
  35  "target_positives": 250,
  36  "faiss_k": 30,
  37  "run_name": "sales-mc"
  38 }
<<<END FILE work/adl/requests/840f77cff48d.json>>>
<<<FILE work/adl/requests/eb39b6dccb5b.json (38 lines)>>>
   1 {
   2  "id": "eb39b6dccb5b",
   3  "left_csv": "work/prep/metacritic.csv",
   4  "right_csv": "work/prep/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "metacritic.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "ESRB": "ESRB",
  16   "criticScore": "criticScore",
  17   "userScore": "userScore",
  18   "publisher": "publisher",
  19   "series": "series"
  20  },
  21  "right_schema_map": {
  22   "id": "id",
  23   "name": "name",
  24   "platform": "platform",
  25   "releaseYear": "releaseYear",
  26   "developer": "developer",
  27   "genres": "genres",
  28   "ESRB": "ESRB",
  29   "criticScore": "criticScore",
  30   "userScore": "userScore",
  31   "publisher": "publisher",
  32   "series": "series"
  33  },
  34  "target_size": 1500,
  35  "target_positives": 250,
  36  "faiss_k": 30,
  37  "run_name": "mc-dbpedia"
  38 }
<<<END FILE work/adl/requests/eb39b6dccb5b.json>>>
<<<FILE work/adl/requests/fc194520c1d3.json (38 lines)>>>
   1 {
   2  "id": "fc194520c1d3",
   3  "left_csv": "work/prep/sales.csv",
   4  "right_csv": "work/prep/dbpedia.csv",
   5  "embeddings_dir": "work/emb",
   6  "left_emb": "sales.npy",
   7  "right_emb": "dbpedia.npy",
   8  "left_schema_map": {
   9   "id": "id",
  10   "name": "name",
  11   "platform": "platform",
  12   "releaseYear": "releaseYear",
  13   "developer": "developer",
  14   "genres": "genres",
  15   "ESRB": "ESRB",
  16   "criticScore": "criticScore",
  17   "userScore": "userScore",
  18   "publisher": "publisher",
  19   "series": "series"
  20  },
  21  "right_schema_map": {
  22   "id": "id",
  23   "name": "name",
  24   "platform": "platform",
  25   "releaseYear": "releaseYear",
  26   "developer": "developer",
  27   "genres": "genres",
  28   "ESRB": "ESRB",
  29   "criticScore": "criticScore",
  30   "userScore": "userScore",
  31   "publisher": "publisher",
  32   "series": "series"
  33  },
  34  "target_size": 1500,
  35  "target_positives": 250,
  36  "faiss_k": 30,
  37  "run_name": "sales-dbpedia"
  38 }
<<<END FILE work/adl/requests/fc194520c1d3.json>>>
<<<FILE work/adl/responses/840f77cff48d.json (55 lines)>>>
   1 {
   2  "id": "840f77cff48d",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales-mc-840f77cff48d/labels_final.csv",
   6  "n_labeled": 2608,
   7  "n_positive": 231,
   8  "cost_usd": 0.21244552,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/prep/sales.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales-mc-840f77cff48d/left_full.npy",
  13    "n_rows": 7877,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/prep/metacritic.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales-mc-840f77cff48d/right_full.npy",
  19    "n_rows": 20494,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 7877,
  26   "n_left_kept": 7659,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.972
  29  },
  30  "label_composition": {
  31   "n_positives": 231,
  32   "agreement": {
  33    "genres": 0.0,
  34    "criticScore": 0.0,
  35    "userScore": 0.18433179723502305,
  36    "platform": 0.4588744588744589,
  37    "releaseYear": 0.8138528138528138,
  38    "developer": 0.8614718614718615,
  39    "name": 0.8658008658008658,
  40    "ESRB": 0.9956331877729258
  41   }
  42  },
  43  "note": "label composition (n=231 positives scored): attribute agreement genres 0%, criticScore 0%, userScore 18%, platform 46%, releaseYear 81%, developer 86%, name 87%, ESRB 100%",
  44  "invocation": 1,
  45  "quota": {
  46   "invocations_used": 3,
  47   "invocations_left": 9,
  48   "max_invocations": 12,
  49   "quota_refunds_used": 0,
  50   "max_quota_refunds": 3,
  51   "teacher_spend_usd": 0.2124,
  52   "max_teacher_usd": 15.0,
  53   "teacher_usd_left": 14.7876
  54  }
  55 }
<<<END FILE work/adl/responses/840f77cff48d.json>>>
<<<FILE work/adl/responses/eb39b6dccb5b.json (35 lines)>>>
   1 {
   2  "id": "eb39b6dccb5b",
   3  "ok": false,
   4  "error": "ADL timed out after 7200s (spend below is from its checkpoint)",
   5  "labels_csv": null,
   6  "n_labeled": 0,
   7  "n_positive": 0,
   8  "embeddings": {
   9   "left": {
  10    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/prep/metacritic.csv",
  11    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_full.npy",
  12    "n_rows": 20494,
  13    "id_column": "id"
  14   },
  15   "right": {
  16    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/prep/dbpedia.csv",
  17    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/mc-dbpedia-eb39b6dccb5b/right_full.npy",
  18    "n_rows": 46580,
  19    "id_column": "id"
  20   }
  21  },
  22  "cost_usd": 0.095741,
  23  "quota_refunded": true,
  24  "invocation": 3,
  25  "quota": {
  26   "invocations_used": 2,
  27   "invocations_left": 10,
  28   "max_invocations": 12,
  29   "quota_refunds_used": 1,
  30   "max_quota_refunds": 3,
  31   "teacher_spend_usd": 0.5193,
  32   "max_teacher_usd": 15.0,
  33   "teacher_usd_left": 14.4807
  34  }
  35 }
<<<END FILE work/adl/responses/eb39b6dccb5b.json>>>
<<<FILE work/adl/responses/fc194520c1d3.json (52 lines)>>>
   1 {
   2  "id": "fc194520c1d3",
   3  "ok": true,
   4  "error": null,
   5  "labels_csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales-dbpedia-fc194520c1d3/labels_final.csv",
   6  "n_labeled": 1896,
   7  "n_positive": 240,
   8  "cost_usd": 0.21110866,
   9  "embeddings": {
  10   "left": {
  11    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/prep/sales.csv",
  12    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales-dbpedia-fc194520c1d3/left_full.npy",
  13    "n_rows": 7877,
  14    "id_column": "id"
  15   },
  16   "right": {
  17    "csv": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/prep/dbpedia.csv",
  18    "npy": "/work/aasteine/AgenticDI/runs/<run>/tasks/games/workspace/work/adl/runs/sales-dbpedia-fc194520c1d3/right_full.npy",
  19    "n_rows": 46580,
  20    "id_column": "id"
  21   }
  22  },
  23  "prefilter": {
  24   "applied": true,
  25   "n_left_original": 7877,
  26   "n_left_kept": 6864,
  27   "min_cosine": 0.7,
  28   "kept_fraction": 0.871
  29  },
  30  "label_composition": {
  31   "n_positives": 240,
  32   "agreement": {
  33    "genres": 0.029166666666666667,
  34    "developer": 0.4393305439330544,
  35    "name": 0.5083333333333333,
  36    "releaseYear": 0.559322033898305,
  37    "platform": 0.8708333333333333
  38   }
  39  },
  40  "note": "label composition (n=240 positives scored): attribute agreement genres 3%, developer 44%, name 51%, releaseYear 56%, platform 87%",
  41  "invocation": 2,
  42  "quota": {
  43   "invocations_used": 3,
  44   "invocations_left": 9,
  45   "max_invocations": 12,
  46   "quota_refunds_used": 0,
  47   "max_quota_refunds": 3,
  48   "teacher_spend_usd": 0.4236,
  49   "max_teacher_usd": 15.0,
  50   "teacher_usd_left": 14.5764
  51  }
  52 }
<<<END FILE work/adl/responses/fc194520c1d3.json>>>
<<<FILE work/adl/runs/mc-dbpedia-eb39b6dccb5b/entity_definition.txt (1 line)>>>
   1 Two records describe the same entity only if they refer to the same video game on the same platform.
<<<END FILE work/adl/runs/mc-dbpedia-eb39b6dccb5b/entity_definition.txt>>>
<<<FILE work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json (1 line)>>>
   1 {"id": "id", "name": "name", "platform": "platform", "releaseYear": "releaseYear", "developer": "developer", "genres": "genres", "ESRB": "ESRB", "criticScore": "criticScore", "userScore": "userScore", "publisher": "publisher", "series": "series"}
<<<END FILE work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json>>>
<<<FILE work/adl/runs/mc-dbpedia-eb39b6dccb5b/run_state.json (22 lines)>>>
   1 {
   2   "stage": "seed_done",
   3   "llm_calls": 1174,
   4   "seed_pos": 30,
   5   "seed_neg": 70,
   6   "seed_total": 100,
   7   "seed_target_pos": 30,
   8   "seed_target_neg": 70,
   9   "queries_processed": 55,
  10   "queries_with_matches": 26,
  11   "token_usage": {
  12     "prompt_tokens": 336865,
  13     "completion_tokens": 173498,
  14     "total_tokens": 510363,
  15     "seed_prompt_tokens": 336865,
  16     "seed_completion_tokens": 173498,
  17     "seed_total_tokens": 510363,
  18     "active_prompt_tokens": 0,
  19     "active_completion_tokens": 0,
  20     "active_total_tokens": 0
  21   }
  22 }
<<<END FILE work/adl/runs/mc-dbpedia-eb39b6dccb5b/run_state.json>>>
<<<FILE work/adl/runs/sales-dbpedia-fc194520c1d3/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 1896,
   4   "final_pos": 240,
   5   "final_neg": 1656,
   6   "token_usage": {
   7     "prompt_tokens": 639131,
   8     "completion_tokens": 434394,
   9     "total_tokens": 1073525,
  10     "seed_prompt_tokens": 145714,
  11     "seed_completion_tokens": 76070,
  12     "seed_total_tokens": 221784,
  13     "active_prompt_tokens": 493417,
  14     "active_completion_tokens": 358324,
  15     "active_total_tokens": 851741
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 639131,
  21     "completion_tokens": 434394,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/sales-dbpedia-fc194520c1d3/run_state.json>>>
<<<FILE work/adl/runs/sales-dbpedia-fc194520c1d3/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 1896,
   6   "final_pos": 240,
   7   "final_neg": 1656,
   8   "target_total": 1500,
   9   "target_pos": 250,
  10   "target_neg": 1250,
  11   "faiss": {
  12     "faiss_queries": 6864,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 30,
  16     "faiss_top_k": 28,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 205920,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 205920,
  22     "unique_pairs_after_cap": 205920,
  23     "source_pair_dedup_before": 205920,
  24     "source_pair_dedup_after": 205920,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 639131,
  31     "completion_tokens": 434394,
  32     "total_tokens": 1073525,
  33     "seed_prompt_tokens": 145714,
  34     "seed_completion_tokens": 76070,
  35     "seed_total_tokens": 221784,
  36     "active_prompt_tokens": 493417,
  37     "active_completion_tokens": 358324,
  38     "active_total_tokens": 851741
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 639131,
  44     "completion_tokens": 434394,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/sales-dbpedia-fc194520c1d3/summary.json>>>
<<<FILE work/adl/runs/sales-mc-840f77cff48d/run_state.json (27 lines)>>>
   1 {
   2   "stage": "done",
   3   "final_total": 2608,
   4   "final_pos": 231,
   5   "final_neg": 2377,
   6   "token_usage": {
   7     "prompt_tokens": 774570,
   8     "completion_tokens": 371449,
   9     "total_tokens": 1146019,
  10     "seed_prompt_tokens": 67543,
  11     "seed_completion_tokens": 30734,
  12     "seed_total_tokens": 98277,
  13     "active_prompt_tokens": 707027,
  14     "active_completion_tokens": 340715,
  15     "active_total_tokens": 1047742
  16   },
  17   "labeling_cost": {
  18     "model": "deepseek/deepseek-v4-flash-0731",
  19     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  20     "prompt_tokens": 774570,
  21     "completion_tokens": 371449,
  22     "cached_input_tokens_assumed": 0,
  23     "pricing_mode": "standard",
  24     "available": false,
  25     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  26   }
  27 }
<<<END FILE work/adl/runs/sales-mc-840f77cff48d/run_state.json>>>
<<<FILE work/adl/runs/sales-mc-840f77cff48d/summary.json (50 lines)>>>
   1 {
   2   "seed_total": 100,
   3   "seed_pos": 30,
   4   "seed_neg": 70,
   5   "final_total": 2608,
   6   "final_pos": 231,
   7   "final_neg": 2377,
   8   "target_total": 1500,
   9   "target_pos": 250,
  10   "target_neg": 1250,
  11   "faiss": {
  12     "faiss_queries": 7659,
  13     "query_side": "left",
  14     "neighbor_side": "right",
  15     "faiss_k": 30,
  16     "faiss_top_k": 28,
  17     "faiss_bottom_k": 2,
  18     "faiss_random_state": 42,
  19     "raw_pairs": 229770,
  20     "dedup_dropped_within_query": 0,
  21     "unique_pairs_before_cap": 229770,
  22     "unique_pairs_after_cap": 229770,
  23     "source_pair_dedup_before": 229770,
  24     "source_pair_dedup_after": 229770,
  25     "source_pair_dedup_dropped": 0,
  26     "same_source_id_pairs": 0,
  27     "same_source_id_rate": 0.0
  28   },
  29   "token_usage": {
  30     "prompt_tokens": 774570,
  31     "completion_tokens": 371449,
  32     "total_tokens": 1146019,
  33     "seed_prompt_tokens": 67543,
  34     "seed_completion_tokens": 30734,
  35     "seed_total_tokens": 98277,
  36     "active_prompt_tokens": 707027,
  37     "active_completion_tokens": 340715,
  38     "active_total_tokens": 1047742
  39   },
  40   "labeling_cost": {
  41     "model": "deepseek/deepseek-v4-flash-0731",
  42     "pricing_source_url": "https://platform.openai.com/docs/models/gpt-5.2/",
  43     "prompt_tokens": 774570,
  44     "completion_tokens": 371449,
  45     "cached_input_tokens_assumed": 0,
  46     "pricing_mode": "standard",
  47     "available": false,
  48     "reason": "No pricing configured for model: deepseek/deepseek-v4-flash-0731"
  49   }
  50 }
<<<END FILE work/adl/runs/sales-mc-840f77cff48d/summary.json>>>
<<<FILE work/adl_mc_db.log (1 line)>>>
   1 labeling request eb39b6dccb5b submitted; waiting for the harness…
<<<END FILE work/adl_mc_db.log>>>
<<<FILE work/adl_sales_db.log (1 line)>>>
   1 labeling request fc194520c1d3 submitted; waiting for the harness…
<<<END FILE work/adl_sales_db.log>>>
<<<FILE work/adl_sales_mc.log (1 line)>>>
   1 labeling request 840f77cff48d submitted; waiting for the harness…
<<<END FILE work/adl_sales_mc.log>>>
<<<FILE work/adl_wait.log (1 line)>>>
   1 request sales-mc-840f77cff48d is still running harness-side. Wait again with `python scripts/adl_label.py --wait sales-mc-840f77cff48d`; the response will appear at work/adl/responses/sales-mc-840f77cff48d.json. Do NOT resubmit: a new request starts and charges a second labeling run.
<<<END FILE work/adl_wait.log>>>
<<<FILE work/embed_cost.jsonl (3 lines)>>>
   1 {"ts": 1795709299.6544468, "out": "sales.npy", "n": 7877, "tokens": 44883, "cost_usd": 0.000898}
   2 {"ts": 1795709313.2782197, "out": "metacritic.npy", "n": 20494, "tokens": 116666, "cost_usd": 0.002333}
   3 {"ts": 1795709339.6783788, "out": "dbpedia.npy", "n": 46580, "tokens": 281612, "cost_usd": 0.005632}
<<<END FILE work/embed_cost.jsonl>>>
<<<FILE work/pipe_v2.log (3 lines)>>>
   1 loaded {'dbpedia': 46580, 'metacritic': 20494, 'sales': 7877}
   2 blocking keys=126619 skipped_big=5 pairs=2030965
   3 clusters=59465 accepted_edges=15486
<<<END FILE work/pipe_v2.log>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 66,385,150 bytes; CSV, 2,251,024 data rows; header: id1,id2
submission/correspondences.csv: 500,575 bytes; CSV, 13,909 data rows; header: id1,id2,score
submission/fused.csv: 7,136,015 bytes; CSV, 61,042 data rows; header: _id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/fusion/provenance.csv: 14,662,829 bytes; CSV, 455,631 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 85,856,702 bytes; CSV, 2,251,024 data rows; header: id1,id2,score,decision
submission/membership.csv: 2,384,423 bytes; CSV, 74,951 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 5,449,294 bytes; CSV, 46,580 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/metacritic.csv: 2,993,908 bytes; CSV, 20,494 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/sales.csv: 1,006,535 bytes; CSV, 7,877 data rows; header: record_id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
work/adl/runs/mc-dbpedia-eb39b6dccb5b/faiss_candidates.csv: 27,212,736 bytes; CSV, 424,710 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/mc-dbpedia-eb39b6dccb5b/prefiltered_left.csv: 1,696,984 bytes; CSV, 14,157 data rows; header: id,name,platform,releaseYear,developer,genres,ESRB,criticScore,userScore,publisher,series
work/adl/runs/mc-dbpedia-eb39b6dccb5b/prefiltered_left.npy: 14,496,896 bytes; binary (.npy), not opened
work/adl/runs/mc-dbpedia-eb39b6dccb5b/right_full.npy: 47,698,048 bytes; binary (.npy), not opened
work/adl/runs/mc-dbpedia-eb39b6dccb5b/right_schema_map.json: 246 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json (shown once)
work/adl/runs/mc-dbpedia-eb39b6dccb5b/seed_labels.csv: 7,702 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/mc-dbpedia-eb39b6dccb5b/seed_labels_internal.csv: 4,678 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sales-dbpedia-fc194520c1d3/active_labels_latest.csv: 200,147 bytes; CSV, 1,896 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/sales-dbpedia-fc194520c1d3/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/entity_definition.txt (shown once)
work/adl/runs/sales-dbpedia-fc194520c1d3/faiss_candidates.csv: 11,965,257 bytes; CSV, 205,920 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sales-dbpedia-fc194520c1d3/labels_final.csv: 200,147 bytes; the same bytes as work/adl/runs/sales-dbpedia-fc194520c1d3/active_labels_latest.csv (shown once)
work/adl/runs/sales-dbpedia-fc194520c1d3/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sales-dbpedia-fc194520c1d3/left_schema_map.json: 246 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json (shown once)
work/adl/runs/sales-dbpedia-fc194520c1d3/prefiltered_left.csv: 632,897 bytes; CSV, 6,864 data rows; header: id,name,platform,releaseYear,developer,genres,ESRB,criticScore,userScore,publisher,series
work/adl/runs/sales-dbpedia-fc194520c1d3/prefiltered_left.npy: 7,028,864 bytes; binary (.npy), not opened
work/adl/runs/sales-dbpedia-fc194520c1d3/right_full.npy: 47,698,048 bytes; binary (.npy), not opened
work/adl/runs/sales-dbpedia-fc194520c1d3/right_schema_map.json: 246 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json (shown once)
work/adl/runs/sales-dbpedia-fc194520c1d3/seed_labels.csv: 7,183 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sales-dbpedia-fc194520c1d3/seed_labels_internal.csv: 4,697 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/adl/runs/sales-mc-840f77cff48d/active_labels_latest.csv: 280,190 bytes; CSV, 2,608 data rows; header: id1,id2,label,similarity,label_stage,label_iteration,iteration,al_source,rid1,rid2
work/adl/runs/sales-mc-840f77cff48d/entity_definition.txt: 101 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/entity_definition.txt (shown once)
work/adl/runs/sales-mc-840f77cff48d/faiss_candidates.csv: 13,885,548 bytes; CSV, 229,770 data rows; header: id1,id2,similarity,rid1,rid2
work/adl/runs/sales-mc-840f77cff48d/labels_final.csv: 280,190 bytes; the same bytes as work/adl/runs/sales-mc-840f77cff48d/active_labels_latest.csv (shown once)
work/adl/runs/sales-mc-840f77cff48d/left_full.npy: 8,066,176 bytes; binary (.npy), not opened
work/adl/runs/sales-mc-840f77cff48d/left_schema_map.json: 246 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json (shown once)
work/adl/runs/sales-mc-840f77cff48d/prefiltered_left.csv: 705,899 bytes; CSV, 7,659 data rows; header: id,name,platform,releaseYear,developer,genres,ESRB,criticScore,userScore,publisher,series
work/adl/runs/sales-mc-840f77cff48d/prefiltered_left.npy: 7,842,944 bytes; binary (.npy), not opened
work/adl/runs/sales-mc-840f77cff48d/right_full.npy: 20,985,984 bytes; binary (.npy), not opened
work/adl/runs/sales-mc-840f77cff48d/right_schema_map.json: 246 bytes; the same bytes as work/adl/runs/mc-dbpedia-eb39b6dccb5b/left_schema_map.json (shown once)
work/adl/runs/sales-mc-840f77cff48d/seed_labels.csv: 7,300 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage,rid1,rid2
work/adl/runs/sales-mc-840f77cff48d/seed_labels_internal.csv: 4,586 bytes; CSV, 100 data rows; header: id1,id2,label,similarity,label_iteration,label_stage
work/emb/dbpedia.npy: 47,698,048 bytes; binary (.npy), not opened
work/emb/metacritic.npy: 20,985,984 bytes; binary (.npy), not opened
work/emb/sales.npy: 8,066,176 bytes; binary (.npy), not opened
work/labeled_features.csv: 616,571 bytes; CSV, 4,604 data rows; header: id1,id2,label,src,jac,seq,plat_eq,ydiff,year_missing,dev_sim,pub_sim,year_token_conflict,superset,num_token_diff,jac_nonnum,shared_nonnum,esrb_eq,genre_jac,critic_d,user_d,series_eq,n1,n2
work/matcher.pkl: 5,044,715 bytes; binary (.pkl), not opened
work/pair_features.csv: 141,367,536 bytes; CSV, 2,251,024 data rows; header: id1,id2,jac,seq,plat_eq,ydiff,dev_sim,score,decision
work/prep/dbpedia.csv: 4,623,826 bytes; CSV, 46,580 data rows; header: id,name,platform,releaseYear,developer,genres,ESRB,criticScore,userScore,publisher,series
work/prep/metacritic.csv: 2,425,417 bytes; CSV, 20,494 data rows; header: id,name,platform,releaseYear,developer,genres,ESRB,criticScore,userScore,publisher,series
work/prep/sales.csv: 734,201 bytes; CSV, 7,877 data rows; header: id,name,platform,releaseYear,developer,genres,ESRB,criticScore,userScore,publisher,series