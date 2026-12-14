The files of workspace/work/ and workspace/submission/ as the run left them (16 files; pylibs/, bin/ and __pycache__/ left out). 7 files follow in full, each line with its number; then one line of facts per other file (9).
<<<FILE work/rebuild.sh (7 lines)>>>
   1 #!/usr/bin/env bash
   2 # Regenerates every data file in submission/ from task inputs (deterministic, no network, no training).
   3 set -euo pipefail
   4 cd "$(dirname "$0")/.."
   5 PY=${PY:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}
   6 mkdir -p submission
   7 PYTHONPATH=work/pylibs:${PYTHONPATH:-} "$PY" work/pipeline.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/diag_pairs.py (15 lines)>>>
   1 import pandas as pd
   2 sc=pd.read_csv('submission/matching/scored_pairs.csv')
   3 co=pd.read_csv('submission/correspondences.csv'); acc=set(zip(co.id1,co.id2))
   4 recs={}
   5 for s in ['dbpedia','metacritic','sales']:
   6     d=pd.read_csv(f'submission/normalization/{s}.csv',dtype=str).fillna('')
   7     for r in d.itertuples(): recs[r.record_id]=(r.name,r.platform,r.releaseYear[:4])
   8 sc['acc']=[ (a,b) in acc for a,b in zip(sc.id1,sc.id2)]
   9 sc['n1']=sc.id1.map(lambda x:recs[x][0]); sc['n2']=sc.id2.map(lambda x:recs[x][0]); sc['p']=sc.id1.map(lambda x:recs[x][1])
  10 sc['y2']=sc.id2.map(lambda x:recs[x][2]); sc['y1']=sc.id1.map(lambda x:recs[x][2])
  11 u=sc.drop_duplicates(['n1','n2','p','y2'])
  12 pd.set_option('display.width',250); pd.set_option('display.max_colwidth',50)
  13 x=u[(u.n1!=u.n2)]
  14 print(x[x.decision==1].sample(40,random_state=3)[['n1','n2','p','y1','y2','score','acc']].to_string())
  15 print(x[(x.decision==0)&(x.score>0.7)].sample(30,random_state=3)[['n1','n2','p','y1','y2','score']].to_string())
<<<END FILE work/diag_pairs.py>>>
<<<FILE work/diag_sales.py (13 lines)>>>
   1 import pandas as pd, sys
   2 sys.path.insert(0,'work'); import normalize as N
   3 from rapidfuzz import process,fuzz
   4 mem=pd.read_csv('submission/membership.csv')
   5 sz=mem.groupby('cluster_id').source.agg(lambda x:'+'.join(sorted(set(x))))
   6 s=pd.read_csv('submission/normalization/sales.csv',dtype=str).fillna(''); m=pd.read_csv('submission/normalization/metacritic.csv',dtype=str).fillna('')
   7 single=set(mem[(mem.source=='sales')&(mem.cluster_id.map(sz)=='sales')].record_id)
   8 x=s[s.record_id.isin(single)]
   9 for r in x.sample(40,random_state=2).itertuples():
  10     mm=m[m.platform==r.platform]
  11     b=process.extractOne(N.key_title(r.name),mm.name.map(N.key_title).tolist(),scorer=fuzz.token_sort_ratio)
  12     q=mm.iloc[b[2]]
  13     print(r.name,'|',r.platform,r.releaseYear[:4],'||',q['name'],q.releaseYear[:4],round(b[1]), sz.get(mem.set_index('record_id').cluster_id.get(q.record_id)))
<<<END FILE work/diag_sales.py>>>
<<<FILE work/normalize.py (279 lines)>>>
   1 """Value normalization: platforms, titles, genres, people/companies, scores."""
   2 import re
   3 import unicodedata
   4 
   5 # ---------------------------------------------------------------- platforms
   6 _P = {}
   7 
   8 
   9 def _add(target, *keys):
  10     for k in (target,) + keys:
  11         _P[k.lower()] = target
  12 
  13 
  14 _add("Windows PC", "Microsoft Windows", "Windows", "PC", "Personal computer", "IBM PC compatible",
  15      "Windows 95", "Windows XP", "Microsoft Windows 2000", "Windows 98", "Windows 2000", "Windows 7",
  16      "Windows 8", "Windows 8.1", "Windows Vista", "Windows 3.1x", "Windows 3.1", "Microsoft Windows 95",
  17      "Microsoft Windows XP", "Microsoft Windows 98", "Microsoft Windows 3.1", "Windows Store",
  18      "Steam (service)", "IBM PC", "IBM Personal Computer", "Windows 10")
  19 _add("macOS", "MacOS", "OS X", "Mac OS X", "Mac OS", "Macintosh", "Classic Mac OS", "Apple Macintosh",
  20      "Mac OS X 10.6", "Macintosh operating systems", "Mac", "Mac OS 9", "Mac OS 7", "Mac OS 8.6")
  21 _add("MS-DOS", "DOS", "PC DOS")
  22 _add("Xbox 360", "Xbox Live Arcade")
  23 _add("Wii", "WiiWare")
  24 _add("Linux / SteamOS", "Linux", "SteamOS")
  25 _add("iOS (iPhone)", "IOS", "IOS (Apple)", "IPhone", "IPhone OS", "Apple iOS", "IPod Touch", "IOS 8")
  26 _add("iPadOS (iPad)", "IPadOS", "IPad", "IPad 2")
  27 _add("Android", "Android (operating system)", "Android (OS)", "Android OS", "Android (Operating System)",
  28      "Android Operating System")
  29 _add("PlayStation", "Playstation", "PS1", "PSX", "Sony PlayStation", "PlayStation (console)")
  30 _add("PlayStation 2", "PS2")
  31 _add("PlayStation 3", "PS3")
  32 _add("PlayStation 4", "PS4")
  33 _add("PlayStation 5", "PS5")
  34 _add("PlayStation Portable (PSP)", "PlayStation Portable", "PSP", "PlayStation Potable")
  35 _add("PlayStation Vita", "PS Vita", "Vita")
  36 _add("PlayStation VR", "PlayStation VR")
  37 _add("Xbox", "Xbox")
  38 _add("Xbox 360", "Xbox 360", "X360")
  39 _add("Xbox One", "Xbox One", "XOne", "XB1")
  40 _add("Xbox Series X", "Xbox Series X", "Xbox Series X/S", "Xbox Series X and Series S", "Xbox Series")
  41 _add("Nintendo Switch", "Switch")
  42 _add("Nintendo DS", "DS", "NDS")
  43 _add("Nintendo DSi", "DSi")
  44 _add("Nintendo 3DS", "3DS", "New 3DS", "New Nintendo 3DS", "Nintendo 2DS")
  45 _add("Wii", "Wii")
  46 _add("Wii U", "WiiU", "Wii U")
  47 _add("Nintendo GameCube", "GameCube", "GC", "Nintendo Gamecube")
  48 _add("Nintendo 64", "N64", "Nintendo 64")
  49 _add("Game Boy", "Game Boy", "GB")
  50 _add("Game Boy Color", "Game Boy Color", "GBC")
  51 _add("Game Boy Advance", "Game Boy Advance", "GBA")
  52 _add("Super Nintendo (SNES)", "Super Nintendo", "SNES", "Super Famicom", "SNintendo Entertainment System",
  53      "Super Nintendo Entertainment System")
  54 _add("Nintendo Entertainment System (NES)", "Nintendo Entertainment System", "NES", "Famicom",
  55      "Family Computer", "Famicom/Nintendo Entertainment System")
  56 _add("Sega Genesis / Mega Drive", "Sega Genesis", "Mega Drive", "Sega Mega Drive", "Mega Drive/Genesis",
  57      "Sega Mega Drive/Genesis", "Sega Megadrive", "Genesis")
  58 _add("Sega Saturn", "Sega Saturn", "Saturn")
  59 _add("Sega Dreamcast", "Dreamcast", "DC", "Sega Dreamcast")
  60 _add("Sega Master System", "Master System", "Sega Master System")
  61 _add("Sega Game Gear", "Game Gear", "Sega Game Gear")
  62 _add("Google Stadia", "Google Stadia", "Stadia")
  63 _add("Arcade Cabinet", "Arcade game", "Arcade video game", "Arcade", "Arcade cabinet", "Video arcade",
  64      "Amusement arcade", "Arcade Game")
  65 _add("Atari 2600", "Atari 2600")
  66 _add("Atari 5200", "Atari 5200")
  67 _add("Atari 7800", "Atari 7800")
  68 _add("Atari Jaguar", "Atari Jaguar")
  69 _add("Oculus Quest", "Oculus Quest")
  70 _add("Oculus Quest 2", "Oculus Quest 2")
  71 _add("Oculus Rift", "Oculus Rift")
  72 _add("Oculus Rift S", "Oculus Rift S")
  73 _add("Amazon Luna", "Amazon Luna")
  74 _add("Valve Index", "Valve Index")
  75 _add("HTC Vive", "HTC Vive")
  76 
  77 
  78 def norm_platform(v):
  79     if v is None or v != v:
  80         return ""
  81     v = str(v).strip()
  82     if not v:
  83         return ""
  84     t = _P.get(v.lower())
  85     if t:
  86         return t
  87     t = _P.get(re.sub(r"\s*\([^)]*\)\s*$", "", v).strip().lower())
  88     if t:
  89         return t
  90     return re.sub(r"\s*\((device|system|console|computer|service|company)\)\s*$", "", v).strip()
  91 
  92 
  93 # ---------------------------------------------------------------- titles
  94 _DISAMB = re.compile(r"\s*\(([^)]*\b(video ?game|game|series|franchise|\d{4})s?\b[^)]*)\)\s*$", re.I)
  95 
  96 
  97 def clean_title(t):
  98     """Display title: drop Wikipedia disambiguators such as '(1988 video game)'."""
  99     if t is None or t != t:
 100         return ""
 101     t = str(t).strip()
 102     t2 = _DISAMB.sub("", t).strip()
 103     return t2 or t
 104 
 105 
 106 _ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}
 107 
 108 
 109 def key_title(t):
 110     """Matching key: lower, ascii-fold, punctuation-free, roman numerals -> digits."""
 111     t = clean_title(t)
 112     t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
 113     t = t.lower().replace("&", " and ").replace("\u2019", "'")
 114     t = re.sub(r"'s\b", "", t).replace("'", "")
 115     t = re.sub(r"[^a-z0-9 ]+", " ", t)
 116     toks = [_ROMAN.get(w, w) for w in t.split()]
 117     if toks and toks[0] == "the":
 118         toks = toks[1:]
 119     return " ".join(toks)
 120 
 121 
 122 # ---------------------------------------------------------------- companies
 123 def clean_company(v):
 124     if v is None or v != v:
 125         return ""
 126     v = str(v).strip()
 127     v = re.sub(r"\s*\((company|developer|video game company|studio|publisher|corporation|video game developer)\)\s*$",
 128                "", v, flags=re.I)
 129     return v.strip()
 130 
 131 
 132 def mc_dev(v):
 133     if v is None or v != v:
 134         return ""
 135     parts = [p.strip() for p in str(v).split(",") if p.strip()]
 136     # metacritic glues multiple developers with ','; re-join with ', ' (sales style)
 137     # but keep company suffixes like 'Inc.' attached
 138     out = []
 139     for p in parts:
 140         if out and re.fullmatch(r"(inc\.?|ltd\.?|llc|co\.?,? ?ltd\.?|corp\.?|s\.a\.|gmbh)", p, re.I):
 141             out[-1] += ", " + p
 142         else:
 143             out.append(p)
 144     return ", ".join(out)
 145 
 146 
 147 def clean_series(v):
 148     if v is None or v != v:
 149         return ""
 150     v = str(v).strip()
 151     m = re.match(r"^List of (.+?) (video )?games$", v, re.I)
 152     if m:
 153         v = m.group(1)
 154     v = re.sub(r"\s*\((video game series|video game franchise|series|franchise|video game)\)\s*$", "", v, flags=re.I)
 155     return v.strip()
 156 
 157 
 158 # ---------------------------------------------------------------- genres
 159 # keyword -> taxonomy (Genre Name, optional Subgenre Name)
 160 _GRULES = [
 161     (r"role.?playing|\brpg\b|roleplaying|dungeon crawl|roguelike|mmorpg|japanese-style|western-style",
 162      ["Role-Playing Game (RPG)"]),
 163     (r"action rpg|action role", ["Role-Playing Game (RPG)", "Action RPG"]),
 164     (r"tactical role|strategy role|tactical rpg", ["Role-Playing Game (RPG)", "Tactical RPG"]),
 165     (r"mmorpg|massively multiplayer online role", ["Role-Playing Game (RPG)", "MMORPG"]),
 166     (r"roguelike|roguelite", ["Role-Playing Game (RPG)", "Roguelike / Roguelite"]),
 167     (r"action.?adventure", ["Action-Adventure"]),
 168     (r"open.?world|sandbox", ["Action-Adventure", "Open World"]),
 169     (r"shoot|shmup|run.and.gun|light gun|rail shooter|\bfps\b|bullet hell", ["Action", "Shooter"]),
 170     (r"fighting|fighter|wrestling|boxing|beat.?.?em|hack and slash|brawler", ["Action"]),
 171     (r"fighting|wrestling", ["Action", "Fighting"]),
 172     (r"beat.?.?em|hack and slash|brawler", ["Action", "Beat 'em Up / Hack and Slash"]),
 173     (r"platform|metroidvania|endless runner|side.?scroll", ["Action", "Platformer"]),
 174     (r"stealth", ["Action", "Stealth"]),
 175     (r"survival horror", ["Horror", "Survival Horror", "Action"]),
 176     (r"horror", ["Horror"]),
 177     (r"survival|battle royale", ["Action", "Survival"]),
 178     (r"^action|action game|action video game|^misc.*action", ["Action"]),
 179     (r"adventure|point.and.click|visual novel|interactive (fiction|movie|film|story)|hidden object|text adventure|dating sim|otome|eroge",
 180      ["Adventure"]),
 181     (r"point.and.click", ["Adventure", "Point-and-Click"]),
 182     (r"visual novel|graphic adventure|dating sim|otome|eroge", ["Adventure", "Graphic Adventure"]),
 183     (r"interactive fiction|text adventure", ["Adventure", "Text Adventure"]),
 184     (r"puzzle|tile.matching|breakout|trivia|quiz|logic|word", ["Puzzle"]),
 185     (r"racing|driving|kart|automobile|motorcycle|rally|gt / street|formula", ["Racing"]),
 186     (r"arcade racing|kart|^racing,arcade", ["Racing", "Arcade Racing"]),
 187     (r"sim racing|racing simulation", ["Racing", "Simulation Racing"]),
 188     (r"simulat|god game|city.?building|management|tycoon|virtual life|life sim|pet|farming|flight|train|vehicle sim|space sim",
 189      ["Simulation"]),
 190     (r"life sim|social sim|virtual life|pet", ["Simulation", "Life Simulation"]),
 191     (r"city.?building|construction|management|tycoon|business sim|god game", ["Simulation", "Construction & Management"]),
 192     (r"flight|vehicle sim|combat flight|space flight|train sim|space combat", ["Simulation", "Vehicle Simulation"]),
 193     (r"sport|soccer|football|basketball|baseball|hockey|golf|tennis|bowling|skate|snowboard|ski|cricket|fishing|hunting|billiard|pool|surf|olympic|boxing|wrestling|extreme",
 194      ["Sports"]),
 195     (r"strategy|tactics|4x|wargame|tower defense|real.time tactics|artillery|moba|multiplayer online battle", ["Strategy"]),
 196     (r"real.time strategy|^strategy,real-time", ["Strategy", "Real-Time Strategy (RTS)"]),
 197     (r"turn.based strategy|turn-based tactics|^strategy,turn-based", ["Strategy", "Turn-Based Strategy (TBS)"]),
 198     (r"wargame", ["Strategy", "Wargame"]),
 199     (r"music|rhythm|karaoke|dance", ["Rhythm / Music"]),
 200     (r"rhythm|dance|music video game|music game", ["Rhythm / Music", "Rhythm Game"]),
 201     (r"party|minigame|exergam", ["Party / Social"]),
 202     (r"card|board game|collectible|pinball|casino|gambling|poker|mahjong|chess|solitaire", ["Card & Board"]),
 203     (r"educational|edutainment", ["Educational"]),
 204 ]
 205 _GRULES = [(re.compile(p, re.I), g) for p, g in _GRULES]
 206 
 207 
 208 def map_genre(label):
 209     out = []
 210     for rx, gs in _GRULES:
 211         if rx.search(label):
 212             for g in gs:
 213                 if g not in out:
 214                     out.append(g)
 215     return out
 216 
 217 
 218 def norm_genres(labels, context=None):
 219     """labels: list of raw labels. context: full raw string used for multi-token rules."""
 220     out = []
 221 
 222     def add(x):
 223         if x and x not in out:
 224             out.append(x)
 225     for l in labels:
 226         add(l)
 227     for l in labels:
 228         for g in map_genre(l):
 229             add(g)
 230     if context:
 231         for g in map_genre(context):
 232             add(g)
 233     return out
 234 
 235 
 236 SALES_GENRE = {"Misc": "Miscellaneous", "Platform": "Platformer", "Role-Playing": "Role-Playing Game (RPG)"}
 237 
 238 
 239 # ---------------------------------------------------------------- misc
 240 def esrb(v):
 241     if v is None or v != v:
 242         return ""
 243     v = str(v).strip().upper()
 244     if v == "K-A":
 245         return "E"
 246     return v if v in {"E", "E10+", "T", "M", "AO", "RP", "RP-LM17"} else ""
 247 
 248 
 249 def int_str(v):
 250     try:
 251         f = float(v)
 252     except (TypeError, ValueError):
 253         return ""
 254     if f != f:
 255         return ""
 256     return str(int(round(f)))
 257 
 258 
 259 def float_str(v):
 260     try:
 261         f = float(v)
 262     except (TypeError, ValueError):
 263         return ""
 264     if f != f:
 265         return ""
 266     return f"{f:.1f}"
 267 
 268 
 269 def date_str(v):
 270     if v is None or v != v:
 271         return ""
 272     v = str(v).strip()
 273     m = re.match(r"^(\d{4})(-\d{2}-\d{2})?", v)
 274     if not m:
 275         return ""
 276     y = int(m.group(1))
 277     if y < 1960 or y > 2024:
 278         return ""
 279     return m.group(1) + (m.group(2) or "-01-01")
<<<END FILE work/normalize.py>>>
<<<FILE work/pipeline.py (375 lines)>>>
   1 """End-to-end pipeline: schema mapping, normalization, blocking, matching, clustering, fusion."""
   2 import json
   3 import os
   4 import sys
   5 from collections import Counter, defaultdict
   6 
   7 import numpy as np
   8 import pandas as pd
   9 from rapidfuzz import fuzz, process
  10 
  11 sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
  12 import normalize as N  # noqa: E402
  13 
  14 WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  15 DATA = os.path.join(WS, "task/input/data")
  16 SUB = os.path.join(WS, "submission")
  17 ATTRS = ["name", "releaseYear", "developer", "genres", "publisher", "platform", "criticScore", "userScore",
  18          "ESRB", "series"]
  19 
  20 
  21 def write_csv(df, rel):
  22     path = os.path.join(SUB, rel)
  23     os.makedirs(os.path.dirname(path), exist_ok=True)
  24     df.to_csv(path + ".tmp", index=False)
  25     os.replace(path + ".tmp", path)
  26 
  27 
  28 # ------------------------------------------------------------------ schema mapping
  29 SM = {
  30     "dbpedia": {"wiki_ref": "id", "title": "name", "launch_yr": "releaseYear", "studio": "developer",
  31                 "system": "platform", "genre": "genres", "franchise": "series"},
  32     "metacritic": {"mc_id": "id", "game_title": "name", "year_published": "releaseYear", "made_by": "developer",
  33                    "console": "platform", "genres": "genres", "press_rating": "criticScore",
  34                    "player_rating": "userScore", "age_rating": "ESRB"},
  35     "sales": {"rec_id": "id", "prod_title": "name", "launch_dt": "releaseYear", "studio": "developer",
  36               "dist": "publisher", "hw": "platform", "genre": "genres", "press_score": "criticScore",
  37               "comm_rating": "userScore", "age_classification": "ESRB"},
  38 }
  39 IDCOL = {"dbpedia": "wiki_ref", "metacritic": "mc_id", "sales": "rec_id"}
  40 
  41 
  42 def stage_sm():
  43     rows = [(s, c, "videogames", t, 1.0) for s, m in SM.items() for c, t in m.items()]
  44     write_csv(pd.DataFrame(rows, columns=["source_dataset", "source_column", "target_dataset", "target_column",
  45                                           "score"]), "sm_mapping.csv")
  46 
  47 
  48 # ------------------------------------------------------------------ normalization
  49 def stage_norm():
  50     raw = {s: pd.read_csv(os.path.join(DATA, f"{s}.csv"), dtype=str, keep_default_na=False) for s in SM}
  51     out = {}
  52     for s, df in raw.items():
  53         m = SM[s]
  54         inv = {t: c for c, t in m.items()}
  55         recs = []
  56         for r in df.to_dict("records"):
  57             g = lambda a: r.get(inv[a], "") if a in inv else ""  # noqa: E731
  58             d = {"record_id": r[IDCOL[s]]}
  59             d["name"] = N.clean_title(g("name"))
  60             d["releaseYear"] = N.date_str(g("releaseYear"))
  61             if s == "metacritic":
  62                 d["developer"] = N.mc_dev(g("developer"))
  63             else:
  64                 dev = N.clean_company(g("developer"))
  65                 if s == "dbpedia" and dev.lower() in N._P:  # misaligned platform value in studio column
  66                     dev = ""
  67                 d["developer"] = dev
  68             graw = g("genres")
  69             if s == "metacritic":
  70                 labels = list(dict.fromkeys(x.strip() for x in graw.split(",") if x.strip()))
  71                 d["genres"] = N.norm_genres(labels, context=graw)
  72             else:
  73                 d["genres"] = N.norm_genres([graw.strip()] if graw.strip() else [])
  74             d["publisher"] = N.clean_company(g("publisher"))
  75             d["platform"] = N.norm_platform(g("platform"))
  76             d["criticScore"] = N.int_str(g("criticScore"))
  77             d["userScore"] = N.float_str(g("userScore"))
  78             d["ESRB"] = N.esrb(g("ESRB"))
  79             d["series"] = N.clean_series(g("series"))
  80             d["_key"] = N.key_title(g("name"))
  81             recs.append(d)
  82         nd = pd.DataFrame(recs)
  83         o = nd[["record_id"] + ATTRS].copy()
  84         o["genres"] = o["genres"].map(lambda l: json.dumps(l, ensure_ascii=False) if l else "")
  85         write_csv(o, f"normalization/{s}.csv")
  86         out[s] = nd
  87     return out
  88 
  89 
  90 # ------------------------------------------------------------------ units
  91 def build_units(nd):
  92     """Blocking units. dbpedia is a cartesian explosion (one row per date x platform x genre x ...), so for
  93     blocking all dbpedia rows with the same title key and platform form one group; matching then picks
  94     single rows (one record per source per entity)."""
  95     units = []
  96     for s, df in nd.items():
  97         if s == "dbpedia":
  98             for (k, p), grp in df.groupby(["_key", "platform"], sort=False):
  99                 years = sorted({int(y[:4]) for y in grp.releaseYear if y})
 100                 units.append(dict(src=s, ids=list(grp.record_id), key=k, platform=p, years=years))
 101         else:
 102             for r in df.rename(columns={"_key": "key"}).itertuples():
 103                 years = [int(r.releaseYear[:4])] if r.releaseYear else []
 104                 units.append(dict(src=s, ids=[r.record_id], key=r.key, platform=r.platform, years=years))
 105     return units
 106 
 107 
 108 def record_units(nd):
 109     units, idx = [], {}
 110     for s, df in nd.items():
 111         for r in df.rename(columns={"_key": "key"}).itertuples():
 112             idx[r.record_id] = len(units)
 113             units.append(dict(src=s, ids=[r.record_id], key=r.key, platform=r.platform,
 114                               years=[int(r.releaseYear[:4])] if r.releaseYear else [], gen=set(r.genres)))
 115     return units, idx
 116 
 117 
 118 def year_gap(a, b):
 119     if not a or not b:
 120         return None
 121     return min(abs(x - y) for x in a for y in b)
 122 
 123 
 124 import re as _re
 125 _NUM = _re.compile(r"\d")
 126 _VARIANT = {"episode", "season", "dlc", "expansion", "pack", "edition", "legends", "empires", "remastered", "hd",
 127             "collection", "2nd", "3rd", "encore", "deluxe", "gold", "goty", "complete", "trilogy", "chapter",
 128             "part", "all", "play", "allplay", "extreme", "returns", "reloaded", "redux", "definitive", "remake",
 129             "portable", "advance", "ds", "3d", "online", "black", "plus", "ultimate", "anniversary", "special",
 130             "xl", "vs", "rearmed", "revelations", "origins", "evolution", "party", "unleashed",
 131             "rising", "revolution", "zero", "chronicles", "director", "directors", "cut", "royal", 
 132             "mix", "jr", "kids", "junior", "mobile", "tactics", 
 133             "f", "s", "x", "z", "ex", "dx", "ii", "next", "new", "super", "mini", "lite", "pocket"}
 134 
 135 
 136 def title_score(ka, kb, tsim):
 137     if ka == kb:
 138         return 1.0
 139     ta, tb = ka.split(), kb.split()
 140     na = sorted(t for t in ta if _NUM.search(t))
 141     nb = sorted(t for t in tb if _NUM.search(t))
 142     if na != nb:
 143         return min(0.5, tsim / 100.0)
 144     sa, sb = set(ta), set(tb)
 145     if sa == sb:
 146         return 0.97
 147     if sa < sb or sb < sa:
 148         extra = (sb - sa) if sa < sb else (sa - sb)
 149         if extra & _VARIANT:
 150             return 0.6
 151         short, long_ = (ta, tb) if len(sa) < len(sb) else (tb, ta)
 152         if len(set(short)) < 2:
 153             return 0.8
 154         # extra words only at the end = subtitle/DLC-like suffix -> weak; prefix/infix (brand) -> strong
 155         if long_[:len(short)] == short:
 156             return 0.86
 157         if long_[len(long_) - len(short):] == short:
 158             return 0.92
 159         return 0.86
 160     r = tsim / 100.0
 161     return r if r >= 0.9 else r - 0.1
 162 
 163 
 164 def score_pair(u, v, tsim):
 165     t = title_score(u["key"], v["key"], tsim)
 166     gap = year_gap(u["years"], v["years"])
 167     db = "dbpedia" in (u["src"], v["src"])
 168     if gap is None:
 169         pen = 0.02
 170     elif gap == 0:
 171         pen = 0.0
 172     elif gap == 1:
 173         pen = 0.01 if db else 0.05
 174     elif gap <= 3:
 175         pen = 0.05 if db else 0.08
 176     else:
 177         pen = 0.1 if db else 0.4
 178     return round(max(0.0, min(1.0, t - pen)), 4)
 179 
 180 
 181 THRESH = 0.88
 182 WEAK = 0.84
 183 
 184 
 185 def block(units):
 186     by = defaultdict(lambda: defaultdict(list))
 187     for i, u in enumerate(units):
 188         if u["platform"]:
 189             by[u["platform"]][u["src"]].append(i)
 190     cand = {}
 191     srcs = ["dbpedia", "metacritic", "sales"]
 192     for p, d in by.items():
 193         for a_i in range(3):
 194             for b_i in range(a_i + 1, 3):
 195                 A, B = d.get(srcs[a_i], []), d.get(srcs[b_i], [])
 196                 if not A or not B:
 197                     continue
 198                 ka = [units[i]["key"] for i in A]
 199                 kb = [units[i]["key"] for i in B]
 200                 M = process.cdist(ka, kb, scorer=fuzz.token_sort_ratio, workers=-1, score_cutoff=75)
 201                 M2 = process.cdist(ka, kb, scorer=fuzz.token_set_ratio, workers=-1, score_cutoff=90)
 202                 ii, jj = np.nonzero((M > 0) | (M2 > 0))
 203                 for x, y in zip(ii, jj):
 204                     ts = float(M[x, y])
 205                     # token_set credit only for short subtitle differences
 206                     if M2[x, y] > 0 and ts < 85:
 207                         ts = max(ts, float(M2[x, y]) - 12)
 208                     cand[(A[x], B[y])] = ts
 209     return cand
 210 
 211 
 212 def score_records(gunits, cand, runits, ridx):
 213     """Score each (dbpedia row | record) x record pair inside the group-level candidates."""
 214     scored = []
 215     for (gi, gj), ts in cand.items():
 216         for a in gunits[gi]["ids"]:
 217             for b in gunits[gj]["ids"]:
 218                 i, j = ridx[a], ridx[b]
 219                 u, v = runits[i], runits[j]
 220                 sc = score_pair(u, v, ts)
 221                 if "dbpedia" in (u["src"], v["src"]) and u["gen"] & v["gen"]:
 222                     sc = round(min(1.0, sc + 0.003), 4)  # tie-break among exploded dbpedia rows
 223                 scored.append([i, j, sc, int(sc >= THRESH)])
 224     units = runits
 225     # second pass: weak pairs (>= WEAK) become matches when mutually best for a source pair and
 226     # neither side has any strong candidate from that other source
 227     best, strong = {}, set()
 228     for i, j, sc, dec in scored:
 229         for a, b in ((i, j), (j, i)):
 230             k = (a, units[b]["src"])
 231             if dec:
 232                 strong.add(k)
 233             if sc > best.get(k, (-1, None))[0]:
 234                 best[k] = (sc, b)
 235     for t in scored:
 236         i, j, sc, dec = t
 237         if dec or sc < WEAK:
 238             continue
 239         ki, kj = (i, units[j]["src"]), (j, units[i]["src"])
 240         if ki in strong or kj in strong:
 241             continue
 242         if best[ki] == (sc, j) and best[kj] == (sc, i):
 243             t[3] = 1
 244     return [tuple(t) for t in scored]
 245 
 246 
 247 def expand(units, pairs, with_dec=True):
 248     rows = []
 249     for t in pairs:
 250         i, j, sc = t[0], t[1], t[2]
 251         for a in units[i]["ids"]:
 252             for b in units[j]["ids"]:
 253                 rows.append((a, b, round(sc, 4)) + ((t[3],) if with_dec else ()))
 254     return rows
 255 
 256 
 257 def cluster(units, scored):
 258     """Greedy best-first merge: accept an edge only if the merged cluster keeps at most one unit per source."""
 259     parent = list(range(len(units)))
 260     members = {i: {units[i]["src"]: i} for i in range(len(units))}
 261 
 262     def find(x):
 263         while parent[x] != x:
 264             parent[x] = parent[parent[x]]
 265             x = parent[x]
 266         return x
 267     accepted = []
 268     # metacritic-sales edges first (one row each per entity), then dbpedia edges, each best-first
 269     order = sorted(scored, key=lambda t: ("dbpedia" in (units[t[0]]["src"], units[t[1]]["src"]), -t[2]))
 270     for i, j, sc, dec in order:
 271         if not dec:
 272             continue
 273         ri, rj = find(i), find(j)
 274         if ri == rj:
 275             accepted.append((i, j, sc))  # consistent triangle edge
 276             continue
 277         if set(members[ri]) & set(members[rj]):
 278             continue
 279         parent[rj] = ri
 280         members[ri].update(members.pop(rj))
 281         accepted.append((i, j, sc))
 282     clusters = defaultdict(list)
 283     for i in range(len(units)):
 284         clusters[find(i)].append(i)
 285     return accepted, list(clusters.values())
 286 
 287 
 288 # ------------------------------------------------------------------ fusion
 289 PRI = {"name": ["metacritic", "sales", "dbpedia"],
 290        "releaseYear": ["metacritic", "sales", "dbpedia"],
 291        "developer": ["sales", "metacritic", "dbpedia"],
 292        "publisher": ["sales"],
 293        "criticScore": ["metacritic", "sales"],
 294        "userScore": ["metacritic", "sales"],
 295        "ESRB": ["metacritic", "sales"],
 296        "series": ["dbpedia"],
 297        "platform": ["metacritic", "sales", "dbpedia"]}
 298 
 299 
 300 def fuse(units, clusters, nd):
 301     rec = {}
 302     for s, df in nd.items():
 303         for r in df.to_dict("records"):
 304             r["_src"] = s
 305             rec[r["record_id"]] = r
 306     fused, mem, prov = [], [], []
 307     for cl in clusters:
 308         ids_by_src = defaultdict(list)
 309         for ui in cl:
 310             ids_by_src[units[ui]["src"]].extend(units[ui]["ids"])
 311         all_ids = [x for s in ("metacritic", "sales", "dbpedia") for x in ids_by_src.get(s, [])]
 312         cid = all_ids[0]
 313         row = {"_id": cid}
 314         for a in ATTRS:
 315             if a == "genres":
 316                 g, used = [], []
 317                 for x in all_ids:
 318                     gl = rec[x]["genres"]
 319                     if gl:
 320                         used.append(x)
 321                         for v in gl:
 322                             if v not in g:
 323                                 g.append(v)
 324                 row[a] = json.dumps(g, ensure_ascii=False) if g else ""
 325                 if g:
 326                     prov.append((cid, a, "|".join(used)))
 327                 continue
 328             val, used = "", []
 329             for s in PRI[a]:
 330                 ids = ids_by_src.get(s, [])
 331                 vals = [rec[x][a] for x in ids if rec[x][a]]
 332                 if not vals:
 333                     continue
 334                 if s == "dbpedia" and a == "releaseYear":
 335                     val = min(vals)
 336                 elif s == "dbpedia":
 337                     val = Counter(vals).most_common(1)[0][0]
 338                 else:
 339                     val = vals[0]
 340                 used = [x for x in ids if rec[x][a] == val]
 341                 break
 342             row[a] = val
 343             if val:
 344                 prov.append((cid, a, "|".join(used)))
 345         fused.append(row)
 346         for x in all_ids:
 347             mem.append((x, rec[x]["_src"], cid))
 348     return (pd.DataFrame(fused, columns=["_id"] + ATTRS),
 349             pd.DataFrame(mem, columns=["record_id", "source", "cluster_id"]),
 350             pd.DataFrame(prov, columns=["_id", "attribute", "record_ids"]))
 351 
 352 
 353 def main():
 354     stage_sm()
 355     nd = stage_norm()
 356     gunits = build_units(nd)
 357     cand = block(gunits)
 358     units, ridx = record_units(nd)
 359     scored = score_records(gunits, cand, units, ridx)
 360     cands = sorted({(units[i]["ids"][0], units[j]["ids"][0]) for i, j, _, _ in scored})
 361     write_csv(pd.DataFrame(cands, columns=["id1", "id2"]), "blocking/candidates.csv")
 362     write_csv(pd.DataFrame(expand(units, scored), columns=["id1", "id2", "score", "decision"]),
 363               "matching/scored_pairs.csv")
 364     accepted, clusters = cluster(units, scored)
 365     write_csv(pd.DataFrame(expand(units, accepted, False), columns=["id1", "id2", "score"]), "correspondences.csv")
 366     fused, mem, prov = fuse(units, clusters, nd)
 367     write_csv(mem, "membership.csv")
 368     write_csv(fused, "fused.csv")
 369     write_csv(prov, "fusion/provenance.csv")
 370     print("units", len(units), "scored", len(scored), "accepted", len(accepted), "clusters", len(clusters))
 371     print("cluster source combos", Counter(tuple(sorted({units[u]['src'] for u in c})) for c in clusters))
 372 
 373 
 374 if __name__ == "__main__":
 375     main()
<<<END FILE work/pipeline.py>>>
<<<FILE submission/report.md (54 lines)>>>
   1 # Games integration — method report
   2 
   3 Pipeline: `work/pipeline.py` (+ `work/normalize.py`), entrypoint `work/rebuild.sh`. Deterministic and rule-based. No training, embeddings or network.
   4 
   5 ## Schema matching
   6 I mapped the columns by hand from the metadata descriptions (score 1.0). dbpedia: title→name, launch_yr→releaseYear, studio→developer, system→platform, genre→genres, franchise→series. metacritic: game_title, year_published, made_by, console, genres, press_rating→criticScore, player_rating→userScore, age_rating→ESRB. sales: prod_title, launch_dt, studio→developer, dist→publisher, hw, genre, press_score, comm_rating, age_classification. `units_sold_mm` has no target attribute.
   7 
   8 ## Normalization
   9 - **platform**: an alias table maps names onto the Gaming_Platforms taxonomy (PS2→PlayStation 2, PC/Microsoft Windows→Windows PC, DS→Nintendo DS, XOne→Xbox One, Xbox Series X/S→Xbox Series X, Switch→Nintendo Switch, MacOS/OS X→macOS, …). Platforms that are not in the taxonomy (Amiga, MSX, …) keep their source name, with disambiguation parentheses removed.
  10 - **name**: Wikipedia disambiguators such as "(1988 video game)" are removed.
  11 - **releaseYear**: YYYY-MM-DD, kept only if it falls in 1960–2024.
  12 - **developer/publisher**: suffixes like "(company)" or "(developer)" are removed. Metacritic's comma-joined developer lists are rejoined with ", " to match the sales style. dbpedia studio values that are actually platform names (a misalignment from the column explosion) are blanked.
  13 - **genres**: the list keeps the raw source labels (metacritic is split on ",") plus the taxonomy Genre/Subgenre names produced by keyword rules.
  14 - **ESRB**: K-A becomes E. Values outside the taxonomy are blanked.
  15 - **scores**: criticScore is an integer, userScore has one decimal.
  16 - **series**: "(series)" suffixes are removed, and "List of X video games" becomes X.
  17 
  18 ## Blocking
  19 dbpedia is a cartesian explosion: each game/platform appears once per combination of date, genre, studio and so on. For blocking only, dbpedia rows with the same title key and normalized platform are grouped. Candidates are pairs with the same normalized platform and either RapidFuzz token_sort_ratio ≥ 75 or token_set_ratio ≥ 90 on normalized title keys (lowercase, ASCII-folded, punctuation and possessives removed, roman numerals turned into digits). The group candidates are then expanded to every dbpedia row.
  20 
  21 ## Matching
  22 The score has two parts.
  23 - **Title score**:
  24   - exact key match: 1.0
  25   - same tokens in a different order: 0.97
  26   - different number tokens (sequels, years, 2K8 vs 2K9): ≤ 0.5
  27   - one title a subset of the other, with variant words such as episode, edition, legends or remastered: 0.6
  28   - extra words as a prefix (brand, e.g. "DreamWorks Shrek …"): 0.92
  29   - extra words as a suffix or infix (subtitle/DLC-like): 0.86
  30   - otherwise, the fuzzy ratio
  31 - **Year penalty**: this is stricter between metacritic and sales, and milder with dbpedia, whose rows carry many dates.
  32 - **Tie-break**: +0.003 when the genres overlap, to choose among exploded dbpedia rows.
  33 
  34 The decision threshold is 0.88. A second pass also accepts weak pairs (≥ 0.84) when they are mutually best and neither side has a strong candidate from that source.
  35 
  36 ## Clustering
  37 Accepted edges are merged greedily: metacritic–sales edges first, then dbpedia edges, each best-first. A merge is refused if the result would hold more than one record from the same source, so each entity has at most one record per source. The leftover exploded dbpedia rows stay as singleton entities. `correspondences.csv` contains the accepted edges, including consistent triangle edges.
  38 
  39 ## Fusion
  40 - name, releaseYear and platform: metacritic, then sales, then dbpedia.
  41 - developer: sales, then metacritic, then dbpedia.
  42 - publisher: sales.
  43 - criticScore, userScore and ESRB: metacritic, then sales.
  44 - series: dbpedia.
  45 - genres: the union over all members.
  46 
  47 Provenance for each value is written to `fusion/provenance.csv`.
  48 
  49 ## Self-measurement and known weaknesses
  50 - I had no labels. I tuned the rules by inspecting samples of accepted and borderline pairs (sequel numbers, DLC subtitles, year gaps between metacritic and sales such as JP vs NA release), so this was manual inspection, not a measured accuracy.
  51 - The DLC/base-game distinction is heuristic.
  52 - Which exploded dbpedia row is the "true" record is a guess: same year first, then genre overlap, then id order.
  53 - Exact-match fields (developer format, platform names) depend on guessed canonical forms.
  54 - dbpedia rows without a platform are never matched.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (27 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,wiki_ref,videogames,id,1.0
   3 dbpedia,title,videogames,name,1.0
   4 dbpedia,launch_yr,videogames,releaseYear,1.0
   5 dbpedia,studio,videogames,developer,1.0
   6 dbpedia,system,videogames,platform,1.0
   7 dbpedia,genre,videogames,genres,1.0
   8 dbpedia,franchise,videogames,series,1.0
   9 metacritic,mc_id,videogames,id,1.0
  10 metacritic,game_title,videogames,name,1.0
  11 metacritic,year_published,videogames,releaseYear,1.0
  12 metacritic,made_by,videogames,developer,1.0
  13 metacritic,console,videogames,platform,1.0
  14 metacritic,genres,videogames,genres,1.0
  15 metacritic,press_rating,videogames,criticScore,1.0
  16 metacritic,player_rating,videogames,userScore,1.0
  17 metacritic,age_rating,videogames,ESRB,1.0
  18 sales,rec_id,videogames,id,1.0
  19 sales,prod_title,videogames,name,1.0
  20 sales,launch_dt,videogames,releaseYear,1.0
  21 sales,studio,videogames,developer,1.0
  22 sales,dist,videogames,publisher,1.0
  23 sales,hw,videogames,platform,1.0
  24 sales,genre,videogames,genres,1.0
  25 sales,press_score,videogames,criticScore,1.0
  26 sales,comm_rating,videogames,userScore,1.0
  27 sales,age_classification,videogames,ESRB,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 1,863,726 bytes; CSV, 66,759 data rows; header: id1,id2
submission/correspondences.csv: 594,281 bytes; CSV, 18,527 data rows; header: id1,id2,score
submission/fused.csv: 8,947,976 bytes; CSV, 60,267 data rows; header: _id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/fusion/provenance.csv: 15,054,241 bytes; CSV, 389,657 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 2,343,840 bytes; CSV, 66,759 data rows; header: id1,id2,score,decision
submission/membership.csv: 2,832,590 bytes; CSV, 74,951 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 6,233,268 bytes; CSV, 46,580 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/metacritic.csv: 3,281,215 bytes; CSV, 20,494 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/normalization/sales.csv: 931,007 bytes; CSV, 7,877 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series