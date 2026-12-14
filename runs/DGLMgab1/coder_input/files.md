The files of workspace/work/ and workspace/submission/ as the run left them (13 files; pylibs/, bin/ and __pycache__/ left out). 4 files follow in full, each line with its number; then one line of facts per other file (9).
<<<FILE work/rebuild.sh (7 lines)>>>
   1 #!/bin/bash
   2 # Regenerates every data file in submission/ from the workspace.
   3 set -euo pipefail
   4 cd "$(dirname "$0")/.."
   5 PY=/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python
   6 mkdir -p submission/blocking submission/matching submission/normalization submission/fusion
   7 "$PY" work/pipeline.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/pipeline.py (805 lines)>>>
   1 #!/usr/bin/env python3
   2 """Games integration pipeline.
   3 
   4 Stages: schema mapping -> normalization -> blocking -> matching -> clustering
   5 -> fusion. Writes every deliverable under submission/ (via .tmp + rename).
   6 """
   7 import csv, json, os, re, sys, collections
   8 
   9 ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
  10 DATA = os.path.join(ROOT, "task", "input", "data")
  11 SCHEMA_DIR = os.path.join(ROOT, "task", "input", "schemamatching")
  12 SUB = os.path.join(ROOT, "submission")
  13 
  14 TARGET_ATTRS = ["name", "releaseYear", "developer", "genres", "publisher",
  15                 "platform", "criticScore", "userScore", "ESRB", "series"]
  16 
  17 
  18 def atomic_write(path, rows_fn_or_text):
  19     tmp = path + ".tmp"
  20     with open(tmp, "w", newline="", encoding="utf-8") as f:
  21         if callable(rows_fn_or_text):
  22             rows_fn_or_text(f)
  23         else:
  24             f.write(rows_fn_or_text)
  25     os.replace(tmp, path)
  26 
  27 
  28 def atomic_csv(path, header, rows):
  29     tmp = path + ".tmp"
  30     with open(tmp, "w", newline="", encoding="utf-8") as f:
  31         w = csv.writer(f)
  32         w.writerow(header)
  33         w.writerows(rows)
  34     os.replace(tmp, path)
  35 
  36 
  37 # ---------------------------------------------------------------- loading
  38 def load(name):
  39     with open(os.path.join(DATA, name), newline="", encoding="utf-8") as f:
  40         return list(csv.DictReader(f))
  41 
  42 
  43 dbpedia = load("dbpedia.csv")
  44 metacritic = load("metacritic.csv")
  45 sales = load("sales.csv")
  46 
  47 # ---------------------------------------------------------------- taxonomies
  48 platform_names = []
  49 with open(os.path.join(SCHEMA_DIR, "Gaming_Platforms_Taxonomy.csv"), newline="") as f:
  50     for r in csv.DictReader(f):
  51         platform_names.append(r["Platform Name"])
  52 PLATFORM_SET = set(platform_names)
  53 
  54 # ---------------------------------------------------------------- helpers
  55 WS = re.compile(r"[^a-z0-9]+")
  56 
  57 
  58 ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7",
  59          "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12",
  60          "xiii": "13", "xiv": "14", "xv": "15", "xvi": "16", "xvii": "17"}
  61 
  62 
  63 def norm_title(s):
  64     s = (s or "").lower()
  65     s = re.sub(r"\([^)]*\)", " ", s)          # strip parenthetical annotations
  66     s = s.replace("&", " and ")
  67     s = s.replace("philosopher's", "sorcerers")  # HP regional title variants
  68     toks = WS.sub(" ", s).split()
  69     toks = [t for t in toks if t not in ("the", "a", "an", "of", "video", "games", "game")]
  70     toks = [ROMAN.get(t, t) for t in toks]
  71     return " ".join(toks)
  72 
  73 
  74 def norm_ws(s):
  75     return WS.sub(" ", (s or "").lower()).strip()
  76 
  77 
  78 def digits_of(s):
  79     return re.findall(r"\d+", (s or "").lower())
  80 
  81 
  82 def jaro_winkler(a, b):
  83     if a == b:
  84         return 1.0
  85     la, lb = len(a), len(b)
  86     if not la or not lb:
  87         return 0.0
  88     match_dist = max(la, lb) // 2 - 1
  89     if match_dist < 0:
  90         match_dist = 0
  91     a_m = [False] * la
  92     b_m = [False] * lb
  93     matches = 0
  94     for i in range(la):
  95         lo, hi = max(0, i - match_dist), min(lb, i + match_dist + 1)
  96         for j in range(lo, hi):
  97             if not b_m[j] and a[i] == b[j]:
  98                 a_m[i] = b_m[j] = True
  99                 matches += 1
 100                 break
 101     if not matches:
 102         return 0.0
 103     t = 0
 104     k = 0
 105     for i in range(la):
 106         if a_m[i]:
 107             while not b_m[k]:
 108                 k += 1
 109             if a[i] != b[k]:
 110                 t += 1
 111             k += 1
 112     t /= 2
 113     jaro = (matches / la + matches / lb + (matches - t) / matches) / 3
 114     p = 0
 115     for i in range(min(4, la, lb)):
 116         if a[i] == b[i]:
 117             p += 1
 118         else:
 119             break
 120     return jaro + p * 0.1 * (1 - jaro)
 121 
 122 
 123 # ---------------------------------------------------------------- platform map
 124 # canonical taxonomy platform per lowercase source string
 125 PLATFORM_MAP = {}
 126 
 127 
 128 def add_plat(canonical, variants):
 129     for v in variants:
 130         PLATFORM_MAP[norm_ws(v)] = canonical
 131 
 132 
 133 add_plat("PlayStation", ["playstation", "playstation 1", "ps", "ps1", "psx"])
 134 add_plat("PlayStation 2", ["playstation 2", "ps2"])
 135 add_plat("PlayStation 3", ["playstation 3", "ps3"])
 136 add_plat("PlayStation 4", ["playstation 4", "ps4"])
 137 add_plat("PlayStation 4 Pro", ["playstation 4 pro", "ps4 pro"])
 138 add_plat("PlayStation 5", ["playstation 5", "ps5"])
 139 add_plat("Xbox", ["xbox"])
 140 add_plat("Xbox 360", ["xbox 360", "x360"])
 141 add_plat("Xbox One", ["xbox one", "xone", "x1 console", "xbone"])
 142 add_plat("Xbox One S", ["xbox one s"])
 143 add_plat("Xbox One X", ["xbox one x"])
 144 add_plat("Xbox Series S", ["xbox series s"])
 145 add_plat("Xbox Series X", ["xbox series x", "xbox series x and series s", "xbox series x s",
 146                            "xbox series x|x", "xbox series x / s", "xbox series xs"])
 147 add_plat("Nintendo Entertainment System (NES)",
 148          ["nintendo entertainment system", "nes", "famicom", "family computer",
 149           "famicom nintendo entertainment system", "famicom disk system",
 150           "famicom nintendo entertainment system", "sintendo entertainment system",
 151           "snes classic edition", "nes classic edition"])
 152 add_plat("Super Nintendo (SNES)", ["super nintendo", "snes", "super famicom",
 153                                    "super nintendo entertainment system",
 154                                    "snintendo entertainment system"])
 155 add_plat("Nintendo 64", ["nintendo 64", "n64"])
 156 add_plat("Nintendo GameCube", ["gamecube", "nintendo gamecube", "ngc"])
 157 add_plat("Wii", ["wii"])
 158 add_plat("Wii U", ["wii u", "wiiu", "wiiu console"])
 159 add_plat("Nintendo Switch", ["switch", "nintendo switch"])
 160 add_plat("Sega Master System", ["sega master system", "master system", "sms"])
 161 add_plat("Sega Genesis / Mega Drive", ["sega genesis", "mega drive", "sega mega drive",
 162                                        "mega drive genesis", "sega mega drive genesis",
 163                                        "genesis"])
 164 add_plat("Sega Saturn", ["sega saturn", "saturn"])
 165 add_plat("Sega Dreamcast", ["dreamcast", "sega dreamcast", "dc"])
 166 add_plat("Atari 2600", ["atari 2600", "atari vedo game system"])
 167 add_plat("Atari 5200", ["atari 5200"])
 168 add_plat("Atari 7800", ["atari 7800"])
 169 add_plat("Atari Jaguar", ["atari jaguar"])
 170 add_plat("PlayStation Portable (PSP)", ["playstation portable", "psp", "playstation portable psp"])
 171 add_plat("PlayStation Vita", ["playstation vita", "ps vita", "vita"])
 172 add_plat("Game Boy", ["game boy", "gameboy", "gb"])
 173 add_plat("Game Boy Color", ["game boy color", "gameboy color", "gbc", "game boy colour",
 174                             "game boy color console", "gameboy color console"])
 175 add_plat("Game Boy Advance", ["game boy advance", "gameboy advance", "gba"])
 176 add_plat("Nintendo DS", ["ds", "nintendo ds"])
 177 add_plat("Nintendo DSi", ["dsi", "nintendo dsi"])
 178 add_plat("Nintendo 3DS", ["3ds", "nintendo 3ds"])
 179 add_plat("New Nintendo 3DS", ["new 3ds", "new nintendo 3ds"])
 180 add_plat("Nintendo 2DS", ["2ds", "nintendo 2ds"])
 181 add_plat("Sega Game Gear", ["sega game gear", "game gear"])
 182 add_plat("Windows PC", ["pc", "windows pc", "microsoft windows", "windows", "ms dos", "dos",
 183                         "windows 95", "windows 98", "windows xp", "windows 2000", "windows 7",
 184                         "windows 8", "windows 10", "windows 3 1x", "windows vista",
 185                         "personal computer", "ibm pc", "ibm personal computer",
 186                         "ibm pc compatible", "personal computers", "steam service",
 187                         "microsoft windows 95", "microsoft windows 2000",
 188                         "microsoft windows xp"])
 189 add_plat("macOS", ["macos", "mac os x", "mac os", "macintosh", "apple macintosh", "os x",
 190                    "classic mac os", "mac"])
 191 add_plat("Linux / SteamOS", ["linux", "steam os", "steamos"])
 192 add_plat("iOS (iPhone)", ["ios", "ios apple", "iphone", "iphone os", "ipod touch"])
 193 add_plat("iPadOS (iPad)", ["ipados", "ipad", "ipad 2"])
 194 add_plat("Android", ["android", "android operating system", "android os"])
 195 add_plat("Google Stadia", ["google stadia", "stadia"])
 196 add_plat("PlayStation VR", ["playstation vr", "psvr", "playstation vr headset"])
 197 add_plat("Oculus Quest", ["oculus quest"])
 198 add_plat("Oculus Rift", ["oculus rift"])
 199 add_plat("Valve Index", ["valve index"])
 200 add_plat("HTC Vive", ["htc vive"])
 201 add_plat("Arcade Cabinet", ["arcade game", "arcade video game", "arcade", "arcade cabinet",
 202                             "arcades", "video arcade", "arcade game console"])
 203 add_plat("Neo Geo MVS", ["neo geo system", "neo geo aes", "neo geo mvs", "neo geo"])
 204 add_plat("Nintendo Switch Lite", ["nintendo switch lite", "switch lite"])
 205 add_plat("Nintendo Switch 2", ["nintendo switch 2", "switch 2"])
 206 add_plat("Amazon Luna", ["amazon luna"])
 207 add_plat("Xbox Cloud Gaming (xCloud)", ["xcloud", "xbox cloud gaming"])
 208 add_plat("Meta Quest 3", ["meta quest 3"])
 209 add_plat("Oculus Quest 2", ["oculus quest 2", "meta quest 2"])
 210 
 211 
 212 def canon_platform(value, source):
 213     v = (value or "").strip()
 214     if not v:
 215         return ""
 216     key = norm_ws(v)
 217     if key in PLATFORM_MAP:
 218         return PLATFORM_MAP[key]
 219     # dbpedia wiki-style leftovers: try substring matching against taxonomy names
 220     low = key.replace("operating system", "").replace(" console", " ").strip()
 221     if low in PLATFORM_MAP:
 222         return PLATFORM_MAP[low]
 223     for pname in platform_names:
 224         pl = norm_ws(pname)
 225         if pl and (pl == low or low == norm_ws(re.sub(r"\(.*\)", "", pname))):
 226             return pname
 227     # a few common families
 228     if re.match(r"windows", low) or low in ("ms dos", "dos"):
 229         return "Windows PC"
 230     if "mac" in low or "os x" in low:
 231         return "macOS"
 232     if "android" in low:
 233         return "Android"
 234     if "ios" in low or "iphone" in low:
 235         return "iOS (iPhone)"
 236     if "ipad" in low:
 237         return "iPadOS (iPad)"
 238     if "linux" in low:
 239         return "Linux / SteamOS"
 240     if "stadia" in low:
 241         return "Google Stadia"
 242     if "arcade" in low:
 243         return "Arcade Cabinet"
 244     if "dreamcast" in low:
 245         return "Sega Dreamcast"
 246     if "saturn" in low:
 247         return "Sega Saturn"
 248     if "game gear" in low:
 249         return "Sega Game Gear"
 250     if "master system" in low:
 251         return "Sega Master System"
 252     if "genesis" in low or "mega drive" in low:
 253         return "Sega Genesis / Mega Drive"
 254     if "neo geo" in low:
 255         return "Neo Geo MVS"
 256     if "xbox" in low:
 257         return "Xbox"
 258     if low.startswith("playstation") or re.fullmatch(r"ps\d", low):
 259         return "PlayStation"
 260     if "nintendo" in low or "famicom" in low:
 261         return None or ""
 262     if "atari" in low:
 263         return ""
 264     # legacy computers / obscure platforms: leave empty (not in taxonomy)
 265     return ""
 266 
 267 
 268 # ---------------------------------------------------------------- genre map
 269 GENRE_NAMES = set()
 270 with open(os.path.join(SCHEMA_DIR, "Video_Game_Genres_Taxonomy.csv"), newline="") as f:
 271     for r in csv.DictReader(f):
 272         GENRE_NAMES.add(r["Genre Name"])
 273         GENRE_NAMES.add(r["Subgenre Name"])
 274         GENRE_NAMES.add(r["Sub-Subgenre Name"])
 275 GENRE_NAMES.discard("")
 276 
 277 GENRE_MAP = {
 278     # sales / generic
 279     "action": ["Action"], "adventure": ["Adventure"], "fighting": ["Fighting"],
 280     "platform": ["Platformer"], "puzzle": ["Puzzle"], "racing": ["Racing"],
 281     "role-playing": ["Role-Playing Game (RPG)"], "shooter": ["Shooter"],
 282     "simulation": ["Simulation"], "sports": ["Sports"], "strategy": ["Strategy"],
 283     "misc": [], "miscellaneous": [],
 284     # dbpedia
 285     "platform game": ["Platformer"], "platformer": ["Platformer"],
 286     "action-adventure game": ["Action-Adventure"], "action-adventure": ["Action-Adventure"],
 287     "sports game": ["Sports"], "sports video game": ["Sports"], "sports": ["Sports"],
 288     "fighting game": ["Fighting"],
 289     "first-person shooter": ["Shooter", "First-Person Shooter (FPS)"],
 290     "role-playing video game": ["Role-Playing Game (RPG)"],
 291     "role-playing game": ["Role-Playing Game (RPG)"],
 292     "role playing game": ["Role-Playing Game (RPG)"],
 293     "puzzle video game": ["Puzzle"], "puzzle game": ["Puzzle"], "puzzle": ["Puzzle"],
 294     "racing video game": ["Racing"], "racing game": ["Racing"], "racing": ["Racing"],
 295     "action game": ["Action"], "action video game": ["Action"], "action": ["Action"],
 296     "adventure game": ["Adventure"], "adventure": ["Adventure"],
 297     "shoot 'em up": ["Shooter", "Shoot 'em Up (Shmup)"],
 298     "shoot-em-up": ["Shooter", "Shoot 'em Up (Shmup)"],
 299     "action role-playing game": ["Action RPG", "Role-Playing Game (RPG)"],
 300     "action role-playing": ["Action RPG", "Role-Playing Game (RPG)"],
 301     "visual novel": ["Visual Novel"],
 302     "third-person shooter": ["Shooter", "Third-Person Shooter (TPS)"],
 303     "turn-based strategy": ["Turn-Based Strategy (TBS)", "Strategy"],
 304     "turn-based tactics": ["Strategy"],
 305     "hack and slash": ["Hack and Slash", "Beat 'em Up / Hack and Slash"],
 306     "strategy video game": ["Strategy"], "strategy game": ["Strategy"],
 307     "beat 'em up": ["Beat 'em Up / Hack and Slash"],
 308     "beat-em-up": ["Beat 'em Up / Hack and Slash"],
 309     "real-time strategy": ["Real-Time Strategy (RTS)", "Strategy"],
 310     "rhythm game": ["Rhythm Game", "Rhythm / Music"],
 311     "music video game": ["Rhythm / Music"],
 312     "tactical role-playing game": ["Tactical RPG", "Role-Playing Game (RPG)"],
 313     "survival horror": ["Survival Horror", "Horror", "Survival"],
 314     "vehicular combat game": ["Action"], "vehicular combat": ["Action"],
 315     "graphic adventure game": ["Graphic Adventure", "Adventure"],
 316     "card game": ["Card & Board"], "interactive fiction": ["Text Adventure"],
 317     "stealth game": ["Stealth"], "city-building game": ["Construction & Management"],
 318     "city building game": ["Construction & Management"],
 319     "puzzle-platform game": ["Puzzle Platformer", "Platformer", "Puzzle"],
 320     "tactical shooter": ["Tactical Shooter", "Shooter"],
 321     "professional wrestling": ["Sports", "Fighting"],
 322     "shooter game": ["Shooter"], "real-time tactics": ["Strategy"],
 323     "interactive movie": [], "sim racing": ["Simulation Racing", "Racing"],
 324     "life simulation game": ["Life Simulation", "Simulation"],
 325     "arcade game": [], "social simulation game": ["Simulation"],
 326     "business simulation game": ["Simulation"],
 327     "tower defense": ["Strategy"], "metroidvania": ["Metroidvania", "Platformer"],
 328     "sandbox game": ["Sandbox / Creative"], "survival game": ["Survival"],
 329     "eroge": [], "party game": ["Party Game", "Party / Social"],
 330     "party video game": ["Party Game", "Party / Social"],
 331     "construction and management simulation": ["Construction & Management", "Simulation"],
 332     "construction and management simulation game": ["Construction & Management", "Simulation"],
 333     "massively multiplayer online role-playing game": ["MMORPG", "Role-Playing Game (RPG)"],
 334     "simulation video game": ["Simulation"], "simulation game": ["Simulation"],
 335     "light gun shooter": ["Shooter"], "educational game": ["Educational"],
 336     "pinball": [], "run-and-gun shooter": ["Shooter"],
 337     "point-and-click adventure game": ["Point-and-Click", "Adventure"],
 338     "exergaming": ["Sports"], "combat flight simulator": ["Vehicle Simulation"],
 339     "combat flight simulation game": ["Vehicle Simulation"],
 340     "toys-to-life": [], "collectible card game": ["Digital Card Game", "Card & Board"],
 341     "scrolling shooter": ["Shooter"], "rail shooter": ["Shooter"],
 342     "wargame": ["Wargame", "Strategy"], "sports management game": ["Sports"],
 343 }
 344 # metacritic tokens (GameFAQs style)
 345 MC_GENRE_MAP = {
 346     "action": ["Action"], "adventure": ["Adventure"],
 347     "action adventure": ["Action-Adventure"], "role-playing": ["Role-Playing Game (RPG)"],
 348     "platformer": ["Platformer"], "strategy": ["Strategy"], "puzzle": ["Puzzle"],
 349     "shooter": ["Shooter"], "sports": ["Sports"], "fighting": ["Fighting"],
 350     "racing": ["Racing"], "simulation": ["Simulation"], "sim": ["Simulation"],
 351     "action rpg": ["Action RPG", "Role-Playing Game (RPG)"],
 352     "console-style rpg": ["Role-Playing Game (RPG)"],
 353     "pc-style rpg": ["Role-Playing Game (RPG)"],
 354     "japanese-style rpg": ["Role-Playing Game (RPG)"],
 355     "western-style rpg": ["Role-Playing Game (RPG)"],
 356     "horror": ["Horror"], "survival": ["Survival"], "open-world": ["Open World"],
 357     "sandbox": ["Sandbox / Creative"], "metroidvania": ["Metroidvania", "Platformer"],
 358     "rhythm": ["Rhythm Game", "Rhythm / Music"], "music": ["Rhythm / Music"],
 359     "party": ["Party Game", "Party / Social"], "party / minigame": ["Party Game", "Party / Social"],
 360     "point-and-click": ["Point-and-Click", "Adventure"],
 361     "beat-'em-up": ["Beat 'em Up / Hack and Slash"],
 362     "beat-'em-up / hack-and-slash": ["Beat 'em Up / Hack and Slash"],
 363     "shoot-'em-up": ["Shoot 'em Up (Shmup)", "Shooter"],
 364     "roguelike": ["Roguelike / Roguelite"], "roguelike / deckbuilder": ["Roguelike / Roguelite"],
 365     "visual novel": ["Visual Novel"], "educational": ["Educational"],
 366     "edutainment": ["Educational"], "board / card game": ["Card & Board"],
 367     "board games": ["Card & Board"], "card battle": ["Digital Card Game", "Card & Board"],
 368     "gambling": ["Casino / Gambling", "Card & Board"],
 369     "trivia / game show": ["Word & Trivia"], "wargame": ["Wargame", "Strategy"],
 370     "turn-based": [], "real-time": [], "tactical": [], "tactics": [], "general": [],
 371     "first-person": [], "third-person": [], "2d": [], "3d": [], "arcade": [],
 372     "sci-fi": [], "fantasy": [], "modern": [], "historic": [], "team": [],
 373     "individual": [], "compilation": [], "alternative": [], "other": [], "application": [],
 374     "massively multiplayer online": [], "massively multiplayer": [],
 375     "interactive movie": [], "linear": [], "mission-based": [], "miscellaneous": [],
 376 }
 377 
 378 
 379 def map_genres(value, kind):
 380     out = []
 381     if kind == "mc":
 382         for tok in re.split(r"[,|]", value or ""):
 383             tok = tok.strip().lower()
 384             if not tok:
 385                 continue
 386             out.extend(GENRE_MAP.get(tok, MC_GENRE_MAP.get(tok, [])))
 387     else:
 388         key = norm_ws(value)
 389         if key in GENRE_MAP:
 390             out.extend(GENRE_MAP[key])
 391         else:
 392             # heuristic fallback for long dbpedia genre strings
 393             k = key.replace(" video game", "").replace(" game", "").strip()
 394             if k in GENRE_MAP:
 395                 out.extend(GENRE_MAP[k])
 396             elif k in ("sim racing", "kart racing", "arcade racing"):
 397                 out.extend(["Racing"])
 398     seen, res = set(), []
 399     for g in out:
 400         if g not in seen:
 401             seen.add(g)
 402             res.append(g)
 403     return res
 404 
 405 
 406 # ---------------------------------------------------------------- ESRB
 407 def canon_esrb(v):
 408     v = (v or "").strip().upper()
 409     if not v:
 410         return ""
 411     if v in ("K-A", "KA"):
 412         return "E"
 413     if v in ("E", "E10+", "T", "M", "AO", "RP", "RP-LM17"):
 414         return v
 415     return ""
 416 
 417 
 418 # ---------------------------------------------------------------- record struct
 419 class Rec:
 420     __slots__ = ("src", "rid", "raw", "name", "ntitle", "date", "year", "dev",
 421                  "genres", "publisher", "plat", "critic", "user", "esrb",
 422                  "series", "ndev")
 423 
 424 
 425 def year_of(date):
 426     m = re.match(r"^(\d{4})-\d{2}-\d{2}$", date or "")
 427     if not m:
 428         return None
 429     y = int(m.group(1))
 430     if y < 1960 or y > 2024:
 431         return None
 432     return y
 433 
 434 
 435 def clean_dev(s):
 436     s = (s or "").strip()
 437     s = re.sub(r"\s*\((company|developer|video game [a-z]+|games?|studio|software|publisher|division|inc\.?|ltd\.?|corp\.?|corporation)\)\s*$", "", s, flags=re.I)
 438     s = re.sub(r"\s*\[[a-z\- ]+\]", "", s)
 439     return s.strip()
 440 
 441 
 442 def clean_series(s):
 443     s = (s or "").strip()
 444     s = re.sub(r"\s*\((video game series|series|video games?|franchise|comics?|tv series|media franchise|novel series|film series|novels?|films?|franchise)\)\s*$", "", s, flags=re.I)
 445     s = re.sub(r"^list of\s+", "", s, flags=re.I)
 446     return s.strip()
 447 
 448 
 449 def clean_name(s):
 450     s = (s or "").strip()
 451     s = re.sub(r"\s*\((\d{4}\s+)?video games?\)\s*$", "", s, flags=re.I)
 452     s = re.sub(r"\s*\((\d{4})\)\s*$", r" (\1)", s)
 453     return s.strip()
 454 
 455 
 456 def fmt_num(v):
 457     v = (v or "").strip()
 458     if not v:
 459         return ""
 460     try:
 461         f = float(v)
 462     except ValueError:
 463         return ""
 464     if f == int(f):
 465         return str(int(f))
 466     return ("%g" % f)
 467 
 468 
 469 def make_rec(src, rid, raw):
 470     r = Rec()
 471     r.src = src
 472     r.rid = rid
 473     r.raw = raw
 474     if src == "dbpedia":
 475         r.name = clean_name(raw["title"])
 476         r.date = (raw["launch_yr"] or "").strip()
 477         r.dev = clean_dev(raw["studio"])
 478         r.genres = map_genres(raw["genre"], "db")
 479         r.publisher = ""
 480         r.plat = canon_platform(raw["system"], src)
 481         r.critic = ""
 482         r.user = ""
 483         r.esrb = ""
 484         r.series = clean_series(raw["franchise"])
 485     elif src == "metacritic":
 486         r.name = clean_name(raw["game_title"])
 487         d = (raw["year_published"] or "").strip()
 488         r.date = "" if d.startswith("0001") else d
 489         r.dev = clean_dev(raw["made_by"])
 490         r.genres = map_genres(raw["genres"], "mc")
 491         r.publisher = ""
 492         r.plat = canon_platform(raw["console"], src)
 493         pr = (raw["press_rating"] or "").strip()
 494         r.critic = fmt_num(str(int(float(pr)))) if pr else ""
 495         r.user = fmt_num(raw["player_rating"])
 496         r.esrb = canon_esrb(raw["age_rating"])
 497         r.series = ""
 498     else:
 499         r.name = clean_name(raw["prod_title"])
 500         r.date = (raw["launch_dt"] or "").strip()
 501         r.dev = clean_dev(raw["studio"])
 502         r.genres = map_genres(raw["genre"], "sales")
 503         d = (raw["dist"] or "").strip()
 504         r.publisher = d
 505         r.plat = canon_platform(raw["hw"], src)
 506         ps = (raw["press_score"] or "").strip()
 507         r.critic = str(int(float(ps))) if ps else ""
 508         r.user = fmt_num(raw["comm_rating"])
 509         r.esrb = canon_esrb(raw["age_classification"])
 510         r.series = ""
 511     r.year = year_of(r.date)
 512     r.ntitle = norm_title(r.name)
 513     r.ndev = norm_ws(clean_dev(r.dev))
 514     return r
 515 
 516 
 517 records = []
 518 for row in dbpedia:
 519     records.append(make_rec("dbpedia", row["wiki_ref"], row))
 520 for row in metacritic:
 521     records.append(make_rec("metacritic", row["mc_id"], row))
 522 for row in sales:
 523     records.append(make_rec("sales", row["rec_id"], row))
 524 by_id = {r.rid: r for r in records}
 525 print("records:", collections.Counter(r.src for r in records), file=sys.stderr)
 526 
 527 # ---------------------------------------------------------------- 1. sm_mapping
 528 sm_rows = [
 529     ("dbpedia", "wiki_ref", "videogames", "id", 1.0),
 530     ("dbpedia", "title", "videogames", "name", 1.0),
 531     ("dbpedia", "launch_yr", "videogames", "releaseYear", 0.9),
 532     ("dbpedia", "studio", "videogames", "developer", 0.9),
 533     ("dbpedia", "system", "videogames", "platform", 1.0),
 534     ("dbpedia", "genre", "videogames", "genres", 0.8),
 535     ("dbpedia", "franchise", "videogames", "series", 0.9),
 536     ("metacritic", "mc_id", "videogames", "id", 1.0),
 537     ("metacritic", "game_title", "videogames", "name", 1.0),
 538     ("metacritic", "year_published", "videogames", "releaseYear", 0.9),
 539     ("metacritic", "made_by", "videogames", "developer", 0.8),
 540     ("metacritic", "console", "videogames", "platform", 1.0),
 541     ("metacritic", "genres", "videogames", "genres", 0.8),
 542     ("metacritic", "press_rating", "videogames", "criticScore", 1.0),
 543     ("metacritic", "player_rating", "videogames", "userScore", 1.0),
 544     ("metacritic", "age_rating", "videogames", "ESRB", 1.0),
 545     ("sales", "rec_id", "videogames", "id", 1.0),
 546     ("sales", "prod_title", "videogames", "name", 1.0),
 547     ("sales", "launch_dt", "videogames", "releaseYear", 0.9),
 548     ("sales", "studio", "videogames", "developer", 0.9),
 549     ("sales", "dist", "videogames", "publisher", 1.0),
 550     ("sales", "hw", "videogames", "platform", 1.0),
 551     ("sales", "genre", "videogames", "genres", 0.9),
 552     ("sales", "press_score", "videogames", "criticScore", 0.9),
 553     ("sales", "comm_rating", "videogames", "userScore", 0.9),
 554     ("sales", "age_classification", "videogames", "ESRB", 1.0),
 555     ("sales", "units_sold_mm", "videogames", "", 0.0),
 556 ]
 557 atomic_csv(os.path.join(SUB, "sm_mapping.csv"),
 558            ["source_dataset", "source_column", "target_dataset", "target_column", "score"],
 559            sm_rows)
 560 
 561 # ---------------------------------------------------------------- 2. normalization
 562 def genres_json(gl):
 563     return json.dumps(gl, ensure_ascii=False)
 564 
 565 
 566 def norm_rows(src_records):
 567     rows = []
 568     for r in src_records:
 569         rows.append([r.rid, r.name, r.date, r.dev, genres_json(r.genres),
 570                      r.publisher, r.plat, r.critic, r.user, r.esrb, r.series, r.rid])
 571     return rows
 572 
 573 
 574 NORM_HEADER = ["record_id"] + TARGET_ATTRS + ["id"]
 575 os.makedirs(os.path.join(SUB, "normalization"), exist_ok=True)
 576 for src, src_records in (("dbpedia", dbpedia), ("metacritic", metacritic), ("sales", sales)):
 577     pass
 578 recs_by_src = collections.defaultdict(list)
 579 for r in records:
 580     recs_by_src[r.src].append(r)
 581 for src in ("dbpedia", "metacritic", "sales"):
 582     atomic_csv(os.path.join(SUB, "normalization", src + ".csv"),
 583                NORM_HEADER, norm_rows(recs_by_src[src]))
 584 
 585 # ---------------------------------------------------------------- 3. blocking
 586 # candidates: same normalized platform AND (shared title prefix-token or
 587 # high-overlap title tokens). Fallback: exact normalized title across
 588 # platforms is NOT a candidate (entity = game+platform).
 589 blocks = collections.defaultdict(list)
 590 for r in records:
 591     if not r.plat:
 592         continue
 593     toks = r.ntitle.split()
 594     if not toks:
 595         continue
 596     blocks[(r.plat, toks[0])].append(r)
 597     if len(toks) > 1:
 598         blocks[(r.plat, toks[0], toks[1])].append(r)
 599 
 600 cand_set = set()
 601 for key, group in blocks.items():
 602     if len(key) == 3:
 603         # first-two-token blocks: all pairs (usually small)
 604         n = len(group)
 605         if n <= 60:
 606             for i in range(n):
 607                 for j in range(i + 1, n):
 608                     a, b = group[i], group[j]
 609                     if a.src != b.src:
 610                         cand_set.add((a.rid, b.rid))
 611     else:
 612         # first-token blocks can be big (e.g. 'grand'): only pair records whose
 613         # title token sets overlap
 614         for i in range(len(group)):
 615             for j in range(i + 1, len(group)):
 616                 a, b = group[i], group[j]
 617                 if a.src == b.src:
 618                     continue
 619                 sa, sb = set(a.ntitle.split()), set(b.ntitle.split())
 620                 if sa & sb:
 621                     cand_set.add((a.rid, b.rid))
 622 print("candidates:", len(cand_set), file=sys.stderr)
 623 
 624 atomic_csv(os.path.join(SUB, "blocking", "candidates.csv"), ["id1", "id2"],
 625            sorted(cand_set))
 626 
 627 # ---------------------------------------------------------------- 4. scoring
 628 def year_score(a, b):
 629     if a.year is None or b.year is None:
 630         return 0.5
 631     d = abs(a.year - b.year)
 632     if d == 0:
 633         return 1.0
 634     if d <= 1:
 635         return 0.7
 636     if d <= 2:
 637         return 0.4
 638     return 0.0
 639 
 640 
 641 scored = []
 642 for rid1, rid2 in sorted(cand_set):
 643     a, b = by_id[rid1], by_id[rid2]
 644     if a.src == b.src:
 645         continue
 646     jw = jaro_winkler(a.ntitle, b.ntitle)
 647     da, db_ = digits_of(a.ntitle), digits_of(b.ntitle)
 648     digits_ok = (not da and not db_) or (sorted(da) == sorted(db_))
 649     ys = year_score(a, b)
 650     dev_sim = jaro_winkler(a.ndev, b.ndev)
 651     ta = sorted(a.ntitle.split())
 652     tb = sorted(b.ntitle.split())
 653     score = 0.62 * jw + 0.20 * ys + 0.18 * max(dev_sim, 0.0)
 654     # Decision rule: exact normalized title is accepted regardless of year
 655     # (dbpedia often lists the original release year while metacritic/sales
 656     # list the platform-specific release year of the same game). Fuzzy
 657     # titles need corroboration from year and/or developer.
 658     decision = 0
 659     if a.plat == b.plat and digits_ok:
 660         if a.ntitle == b.ntitle:
 661             decision = 1
 662         elif ta == tb and jw >= 0.90 and ys >= 0.4:
 663             decision = 1
 664         elif jw >= 0.94 and ys >= 0.7 and dev_sim >= 0.85 and abs(len(ta) - len(tb)) <= 1:
 665             decision = 1
 666     scored.append([rid1, rid2, round(score, 4), decision])
 667 atomic_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
 668            ["id1", "id2", "score", "decision"], scored)
 669 
 670 # ---------------------------------------------------------------- 5. clustering
 671 # Step 1: merge unambiguous same-source dbpedia duplicates (same title,
 672 # platform, release year and developer — dbpedia contains cartesian-extraction
 673 # duplicates of the same game+platform entity).
 674 dup_key = collections.defaultdict(list)
 675 for r in records:
 676     if r.src == "dbpedia" and r.ntitle and r.plat and r.year is not None and r.ndev:
 677         dup_key[(r.ntitle, r.plat, r.year, r.ndev)].append(r.rid)
 678 pre_edges = []
 679 for key, group in dup_key.items():
 680     if len(group) > 1:
 681         for other in group[1:]:
 682             pre_edges.append((group[0], other))
 683 parent = {}
 684 
 685 
 686 def find(x):
 687     parent.setdefault(x, x)
 688     while parent[x] != x:
 689         parent[x] = parent[parent[x]]
 690         x = parent[x]
 691     return x
 692 
 693 
 694 for a, b in pre_edges:
 695     ra, rb = find(a), find(b)
 696     if ra != rb:
 697         parent[ra] = rb
 698 
 699 
 700 def member_records(x):
 701     root = find(x)
 702     return [k for k in parent if find(k) == root]
 703 
 704 
 705 # Step 2: greedy cross-source merging by score. At most 2 records per source
 706 # and 4 records total per cluster.
 707 edges = [(s, a, b) for a, b, s, d in scored if d == 1]
 708 edges.sort(key=lambda x: -x[0])
 709 accepted = []
 710 for s, a, b in edges:
 711     if find(a) == find(b):
 712         continue
 713     ma = member_records(a)
 714     mb = member_records(b)
 715     if len(ma) + len(mb) > 4:
 716         continue
 717     cnt = collections.Counter(by_id[k].src for k in ma + mb)
 718     if max(cnt.values()) > 2:
 719         continue
 720     parent[find(a)] = find(b)
 721     accepted.append((a, b, s))
 722 atomic_csv(os.path.join(SUB, "correspondences.csv"), ["id1", "id2", "score"],
 723            sorted((a, b, round(s, 4)) for a, b, s in accepted))
 724 
 725 # clusters
 726 clusters = collections.defaultdict(list)
 727 for rid in by_id:
 728     clusters[find(rid)].append(rid)
 729 cluster_lists = sorted((sorted(v) for v in clusters.values()),
 730                        key=lambda cl: cl[0])
 731 
 732 # ---------------------------------------------------------------- 6. fusion
 733 def pick(members, attr, order, cleaner=None):
 734     for src in order:
 735         for m in members:
 736             if m.src == src:
 737                 v = getattr(m, attr)
 738                 if v:
 739                     return v, m.rid
 740     return "", None
 741 
 742 
 743 SRC_ALL = ("metacritic", "sales", "dbpedia")
 744 fused_rows, membership_rows, prov_rows = [], [], []
 745 for idx, cl in enumerate(cluster_lists, 1):
 746     cid = "game-%06d" % idx
 747     members = [by_id[rid] for rid in cl]
 748     name, nsrc = pick(members, "name", SRC_ALL)
 749     # releaseYear: majority vote across members (dbpedia often carries the
 750     # original-release year rather than the platform release year); ties
 751     # broken by source priority.
 752     yrc = collections.Counter()
 753     yrprio = {}
 754     prio = {"metacritic": 0, "sales": 1, "dbpedia": 2}
 755     for m in members:
 756         if m.year is not None:
 757             y = "%04d-01-01" % m.year
 758             yrc[y] += 1
 759             yrprio[y] = min(yrprio.get(y, 9), prio[m.src])
 760     if yrc:
 761         # pick most common; tie -> smallest priority index
 762         mx = max(yrc.values())
 763         date = min((y for y, c in yrc.items() if c == mx), key=lambda y: yrprio[y])
 764         dsrc = next(m.rid for m in members if m.year is not None and "%04d-01-01" % m.year == date)
 765     else:
 766         date, dsrc = "", None
 767     dev, dvsrc = pick(members, "dev", SRC_ALL)
 768     pub, psrc = pick(members, "publisher", SRC_ALL)
 769     plat, _ = pick(members, "plat", SRC_ALL)
 770     critic, csrc = pick(members, "critic", SRC_ALL)
 771     user, usrc = pick(members, "user", SRC_ALL)
 772     esrb, esrc = pick(members, "esrb", SRC_ALL)
 773     series, ssrc = pick(members, "series", SRC_ALL)
 774     # genres: union over all members
 775     gset, gsrcs = [], []
 776     for m in members:
 777         for g in m.genres:
 778             if g not in gset:
 779                 gset.append(g)
 780                 gsrcs.append(m.rid)
 781     for rid in cl:
 782         membership_rows.append([rid, by_id[rid].src, cid])
 783     fused_rows.append([cid, cid, name, date, dev, genres_json(gset), pub,
 784                        plat, critic, user, esrb, series])
 785     for attr, rid in (("name", nsrc), ("releaseYear", dsrc), ("developer", dvsrc),
 786                       ("publisher", psrc), ("platform", cl[0]),
 787                       ("criticScore", csrc), ("userScore", usrc),
 788                       ("ESRB", esrc), ("series", ssrc)):
 789         if rid:
 790             prov_rows.append([cid, attr, rid])
 791     if gsrcs:
 792         prov_rows.append([cid, "genres", "|".join(cl)])
 793 
 794 atomic_csv(os.path.join(SUB, "membership.csv"),
 795            ["record_id", "source", "cluster_id"], membership_rows)
 796 
 797 FUSED_HEADER = ["_id", "id"] + TARGET_ATTRS
 798 atomic_csv(os.path.join(SUB, "fused.csv"), FUSED_HEADER, fused_rows)
 799 os.makedirs(os.path.join(SUB, "fusion"), exist_ok=True)
 800 atomic_csv(os.path.join(SUB, "fusion", "provenance.csv"),
 801            ["_id", "attribute", "record_ids"], prov_rows)
 802 
 803 print("clusters:", len(cluster_lists),
 804       "multi:", sum(1 for c in cluster_lists if len(c) > 1), file=sys.stderr)
 805 print("matches accepted:", len(accepted), file=sys.stderr)
<<<END FILE work/pipeline.py>>>
<<<FILE submission/report.md (101 lines)>>>
   1 # Games integration — method report
   2 
   3 Entity definition: one video game on one platform. Sources: `dbpedia`
   4 (46,580 records), `metacritic` (20,494), `sales` (7,877); 74,951 records total.
   5 
   6 ## Schema matching (`sm_mapping.csv`)
   7 Rule-based column correspondences, one row per source column. Score 1.0 for
   8 certain matches (ids, titles, platform, scores, ESRB), 0.8–0.9 for columns
   9 with noisy or partially off-target content (dbpedia `launch_yr`/`studio`,
  10 metacritic `made_by` which sometimes holds a publisher). `sales.units_sold_mm`
  11 has no target attribute (score 0).
  12 
  13 ## Normalization (`normalization/<source>.csv`)
  14 Every record of every source is normalized into the target schema:
  15 
  16 - **name**: parenthetical annotations like "(video game)" / "(1988 video
  17   game)" stripped.
  18 - **releaseYear**: kept in ISO format; `0001-01-01` (metacritic placeholder)
  19   and years outside 1960–2024 dropped.
  20 - **platform**: all source strings mapped to the `Gaming_Platforms_Taxonomy`
  21   "Platform Name" values via a curated alias table (≈90 entries: `PS2` →
  22   `PlayStation 2`, `Microsoft Windows`/`PC`/`MS-DOS` → `Windows PC`,
  23   `GAME BOY COLOR` → `Game Boy Color`, `DC` → `Sega Dreamcast`, wiki-style
  24   dbpedia noise like `Android (operating system)` → `Android`, …), plus
  25   family fallbacks. 6,567 dbpedia records on legacy/obscure systems
  26   (Amiga, ZX Spectrum, mobile services, …) have no taxonomy counterpart and
  27   get an empty platform; they cannot cross-source match.
  28 - **genres**: mapped to the genre taxonomy. sales' 12 coarse codes, dbpedia's
  29   515 wiki genre strings and metacritic's GameFAQs-style descriptors are
  30   mapped through a curated dictionary (e.g. `Racing video game` → `Racing`,
  31   `Action-adventure game` → `Action-Adventure`, `First-person shooter` →
  32   `Shooter` + `First-Person Shooter (FPS)`, `Platform` → `Platformer`).
  33   Non-genre descriptors (`3D`, `Sci-Fi`, `General`, …) are dropped.
  34 - **ESRB**: taxonomy codes; the schema alias `K-A` → `E` applied.
  35 - **developer/series**: wiki noise `((company)`, `(series)`, `List of …`
  36   prefixes/suffixes removed.
  37 - **criticScore** as integer, **userScore** as float, integers written
  38   without `.0`.
  39 
  40 ## Blocking (`blocking/candidates.csv`)
  41 Within a normalized-platform group, records are indexed by first title
  42 token and first-two title tokens (title lowercased, punctuation and
  43 parentheticals stripped, stopwords `the/a/an/of/video game` removed, roman
  44 numerals mapped to digits). Candidates are all cross-source pairs sharing
  45 a first-two-token key, plus same-first-token pairs sharing at least one
  46 title token. 162,655 candidate pairs.
  47 
  48 ## Matching (`matching/scored_pairs.csv`)
  49 Score = 0.62·Jaro-Winkler(title) + 0.20·year-agreement + 0.18·Jaro-Winkler
  50 (developer). Year agreement is graded (equal 1.0, ≤1 0.7, ≤2 0.4, else 0;
  51 0.5 when a year is missing).
  52 
  53 Decision rule (cross-source pairs only):
  54 1. normalized titles identical → match (dbpedia frequently carries the
  55    original-release year while metacritic/sales carry the platform release
  56    year, so year is *not* required for exact titles);
  57 2. same token set, JW ≥ 0.90 and year within 2 → match;
  58 3. JW ≥ 0.94, year equal, developer JW ≥ 0.85, token-count difference ≤ 1
  59    → match.
  60 Digit tokens (after roman-numeral conversion) must be compatible — this
  61 blocks annual releases ("Madden NFL 06" vs "Madden NFL 2005", "FIFA 17" vs
  62 "FIFA 18"). 24,856 pairs accepted. Manual sampling of accepted/rejected
  63 pairs drove two rule revisions (removing the year requirement for exact
  64 titles raised recall; token-set guards removed prefix-driven false
  65 positives such as "Tom Clancy's Rainbow Six" vs "Tom Clancy's HAWX 2").
  66 
  67 ## Clustering (`correspondences.csv`)
  68 Union-find, greedy by score. Constraints: cross-source edges only in the
  69 correspondence list; at most 2 records per source and 4 records per
  70 cluster. Unambiguous same-source dbpedia duplicates (same title, platform,
  71 year and developer — the SPARQL extraction emits cartesian duplicates of
  72 one entity) are merged before the greedy pass; noisier dbpedia repeats
  73 (differing year/developer) are left as separate records. 16,444 accepted
  74 edges; 57,866 clusters, 11,129 with ≥2 members, largest cluster 4 records.
  75 
  76 ## Fusion (`membership.csv`, `fused.csv`, `fusion/provenance.csv`)
  77 All 74,951 records appear in membership (unmatched records as singletons).
  78 Per attribute: `name`, `developer`, `criticScore`, `userScore`, `ESRB` by
  79 source priority metacritic > sales > dbpedia; `publisher` from sales only;
  80 `series` from dbpedia only; `platform` from the canonical normalized value;
  81 `releaseYear` by majority vote across members (tie broken by source
  82 priority — dbpedia's year is often the original release, not the platform
  83 release); `genres` = union of mapped genres of all members (safe under the
  84 set comparison). Provenance records the member(s) each value came from.
  85 
  86 ## Self-measurement
  87 No gold labels exist in the workspace, so I measured structurally: all
  88 exact (normalized title + platform) cross-source groups not co-clustered
  89 were inspected (886 remain, all blocked by the same-source/cluster-size
  90 caps, not by scoring errors), and random samples of accepted and
  91 high-score-rejected pairs were reviewed by hand after each rule revision.
  92 
  93 ## Known weaknesses
  94 - Year majority voting can pick a platform-release year where gold expects
  95   the original (or vice versa).
  96 - Fuzzy matching misses transliteration/typo titles not sharing tokens
  97   (blocking is token-based).
  98 - dbpedia's noisy repeated rows beyond the duplicate rule stay singleton
  99   entities, so a few entities appear as duplicate fused rows.
 100 - Genres are mapped conservatively; rare dbpedia genre strings fall back to
 101   heuristic suffix stripping and may stay unmapped.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (28 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,wiki_ref,videogames,id,1.0
   3 dbpedia,title,videogames,name,1.0
   4 dbpedia,launch_yr,videogames,releaseYear,0.9
   5 dbpedia,studio,videogames,developer,0.9
   6 dbpedia,system,videogames,platform,1.0
   7 dbpedia,genre,videogames,genres,0.8
   8 dbpedia,franchise,videogames,series,0.9
   9 metacritic,mc_id,videogames,id,1.0
  10 metacritic,game_title,videogames,name,1.0
  11 metacritic,year_published,videogames,releaseYear,0.9
  12 metacritic,made_by,videogames,developer,0.8
  13 metacritic,console,videogames,platform,1.0
  14 metacritic,genres,videogames,genres,0.8
  15 metacritic,press_rating,videogames,criticScore,1.0
  16 metacritic,player_rating,videogames,userScore,1.0
  17 metacritic,age_rating,videogames,ESRB,1.0
  18 sales,rec_id,videogames,id,1.0
  19 sales,prod_title,videogames,name,1.0
  20 sales,launch_dt,videogames,releaseYear,0.9
  21 sales,studio,videogames,developer,0.9
  22 sales,dist,videogames,publisher,1.0
  23 sales,hw,videogames,platform,1.0
  24 sales,genre,videogames,genres,0.9
  25 sales,press_score,videogames,criticScore,0.9
  26 sales,comm_rating,videogames,userScore,0.9
  27 sales,age_classification,videogames,ESRB,1.0
  28 sales,units_sold_mm,videogames,,0.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 4,728,673 bytes; CSV, 162,655 data rows; header: id1,id2
submission/correspondences.csv: 564,449 bytes; CSV, 16,444 data rows; header: id1,id2,score
submission/fused.csv: 6,774,055 bytes; CSV, 57,866 data rows; header: _id,id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series
submission/fusion/provenance.csv: 13,421,972 bytes; CSV, 362,771 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 6,133,416 bytes; CSV, 162,655 data rows; header: id1,id2,score,decision
submission/membership.csv: 2,684,227 bytes; CSV, 74,951 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 5,110,682 bytes; CSV, 46,580 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series,id
submission/normalization/metacritic.csv: 2,800,855 bytes; CSV, 20,494 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series,id
submission/normalization/sales.csv: 955,060 bytes; CSV, 7,877 data rows; header: record_id,name,releaseYear,developer,genres,publisher,platform,criticScore,userScore,ESRB,series,id