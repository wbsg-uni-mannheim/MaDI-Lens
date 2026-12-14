#!/usr/bin/env python3
"""Games integration pipeline.

Stages: schema mapping -> normalization -> blocking -> matching -> clustering
-> fusion. Writes every deliverable under submission/ (via .tmp + rename).
"""
import csv, json, os, re, sys, collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "task", "input", "data")
SCHEMA_DIR = os.path.join(ROOT, "task", "input", "schemamatching")
SUB = os.path.join(ROOT, "submission")

TARGET_ATTRS = ["name", "releaseYear", "developer", "genres", "publisher",
                "platform", "criticScore", "userScore", "ESRB", "series"]


def atomic_write(path, rows_fn_or_text):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        if callable(rows_fn_or_text):
            rows_fn_or_text(f)
        else:
            f.write(rows_fn_or_text)
    os.replace(tmp, path)


def atomic_csv(path, header, rows):
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)


# ---------------------------------------------------------------- loading
def load(name):
    with open(os.path.join(DATA, name), newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


dbpedia = load("dbpedia.csv")
metacritic = load("metacritic.csv")
sales = load("sales.csv")

# ---------------------------------------------------------------- taxonomies
platform_names = []
with open(os.path.join(SCHEMA_DIR, "Gaming_Platforms_Taxonomy.csv"), newline="") as f:
    for r in csv.DictReader(f):
        platform_names.append(r["Platform Name"])
PLATFORM_SET = set(platform_names)

# ---------------------------------------------------------------- helpers
WS = re.compile(r"[^a-z0-9]+")


ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7",
         "viii": "8", "ix": "9", "x": "10", "xi": "11", "xii": "12",
         "xiii": "13", "xiv": "14", "xv": "15", "xvi": "16", "xvii": "17"}


def norm_title(s):
    s = (s or "").lower()
    s = re.sub(r"\([^)]*\)", " ", s)          # strip parenthetical annotations
    s = s.replace("&", " and ")
    s = s.replace("philosopher's", "sorcerers")  # HP regional title variants
    toks = WS.sub(" ", s).split()
    toks = [t for t in toks if t not in ("the", "a", "an", "of", "video", "games", "game")]
    toks = [ROMAN.get(t, t) for t in toks]
    return " ".join(toks)


def norm_ws(s):
    return WS.sub(" ", (s or "").lower()).strip()


def digits_of(s):
    return re.findall(r"\d+", (s or "").lower())


def jaro_winkler(a, b):
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    match_dist = max(la, lb) // 2 - 1
    if match_dist < 0:
        match_dist = 0
    a_m = [False] * la
    b_m = [False] * lb
    matches = 0
    for i in range(la):
        lo, hi = max(0, i - match_dist), min(lb, i + match_dist + 1)
        for j in range(lo, hi):
            if not b_m[j] and a[i] == b[j]:
                a_m[i] = b_m[j] = True
                matches += 1
                break
    if not matches:
        return 0.0
    t = 0
    k = 0
    for i in range(la):
        if a_m[i]:
            while not b_m[k]:
                k += 1
            if a[i] != b[k]:
                t += 1
            k += 1
    t /= 2
    jaro = (matches / la + matches / lb + (matches - t) / matches) / 3
    p = 0
    for i in range(min(4, la, lb)):
        if a[i] == b[i]:
            p += 1
        else:
            break
    return jaro + p * 0.1 * (1 - jaro)


# ---------------------------------------------------------------- platform map
# canonical taxonomy platform per lowercase source string
PLATFORM_MAP = {}


def add_plat(canonical, variants):
    for v in variants:
        PLATFORM_MAP[norm_ws(v)] = canonical


add_plat("PlayStation", ["playstation", "playstation 1", "ps", "ps1", "psx"])
add_plat("PlayStation 2", ["playstation 2", "ps2"])
add_plat("PlayStation 3", ["playstation 3", "ps3"])
add_plat("PlayStation 4", ["playstation 4", "ps4"])
add_plat("PlayStation 4 Pro", ["playstation 4 pro", "ps4 pro"])
add_plat("PlayStation 5", ["playstation 5", "ps5"])
add_plat("Xbox", ["xbox"])
add_plat("Xbox 360", ["xbox 360", "x360"])
add_plat("Xbox One", ["xbox one", "xone", "x1 console", "xbone"])
add_plat("Xbox One S", ["xbox one s"])
add_plat("Xbox One X", ["xbox one x"])
add_plat("Xbox Series S", ["xbox series s"])
add_plat("Xbox Series X", ["xbox series x", "xbox series x and series s", "xbox series x s",
                           "xbox series x|x", "xbox series x / s", "xbox series xs"])
add_plat("Nintendo Entertainment System (NES)",
         ["nintendo entertainment system", "nes", "famicom", "family computer",
          "famicom nintendo entertainment system", "famicom disk system",
          "famicom nintendo entertainment system", "sintendo entertainment system",
          "snes classic edition", "nes classic edition"])
add_plat("Super Nintendo (SNES)", ["super nintendo", "snes", "super famicom",
                                   "super nintendo entertainment system",
                                   "snintendo entertainment system"])
add_plat("Nintendo 64", ["nintendo 64", "n64"])
add_plat("Nintendo GameCube", ["gamecube", "nintendo gamecube", "ngc"])
add_plat("Wii", ["wii"])
add_plat("Wii U", ["wii u", "wiiu", "wiiu console"])
add_plat("Nintendo Switch", ["switch", "nintendo switch"])
add_plat("Sega Master System", ["sega master system", "master system", "sms"])
add_plat("Sega Genesis / Mega Drive", ["sega genesis", "mega drive", "sega mega drive",
                                       "mega drive genesis", "sega mega drive genesis",
                                       "genesis"])
add_plat("Sega Saturn", ["sega saturn", "saturn"])
add_plat("Sega Dreamcast", ["dreamcast", "sega dreamcast", "dc"])
add_plat("Atari 2600", ["atari 2600", "atari vedo game system"])
add_plat("Atari 5200", ["atari 5200"])
add_plat("Atari 7800", ["atari 7800"])
add_plat("Atari Jaguar", ["atari jaguar"])
add_plat("PlayStation Portable (PSP)", ["playstation portable", "psp", "playstation portable psp"])
add_plat("PlayStation Vita", ["playstation vita", "ps vita", "vita"])
add_plat("Game Boy", ["game boy", "gameboy", "gb"])
add_plat("Game Boy Color", ["game boy color", "gameboy color", "gbc", "game boy colour",
                            "game boy color console", "gameboy color console"])
add_plat("Game Boy Advance", ["game boy advance", "gameboy advance", "gba"])
add_plat("Nintendo DS", ["ds", "nintendo ds"])
add_plat("Nintendo DSi", ["dsi", "nintendo dsi"])
add_plat("Nintendo 3DS", ["3ds", "nintendo 3ds"])
add_plat("New Nintendo 3DS", ["new 3ds", "new nintendo 3ds"])
add_plat("Nintendo 2DS", ["2ds", "nintendo 2ds"])
add_plat("Sega Game Gear", ["sega game gear", "game gear"])
add_plat("Windows PC", ["pc", "windows pc", "microsoft windows", "windows", "ms dos", "dos",
                        "windows 95", "windows 98", "windows xp", "windows 2000", "windows 7",
                        "windows 8", "windows 10", "windows 3 1x", "windows vista",
                        "personal computer", "ibm pc", "ibm personal computer",
                        "ibm pc compatible", "personal computers", "steam service",
                        "microsoft windows 95", "microsoft windows 2000",
                        "microsoft windows xp"])
add_plat("macOS", ["macos", "mac os x", "mac os", "macintosh", "apple macintosh", "os x",
                   "classic mac os", "mac"])
add_plat("Linux / SteamOS", ["linux", "steam os", "steamos"])
add_plat("iOS (iPhone)", ["ios", "ios apple", "iphone", "iphone os", "ipod touch"])
add_plat("iPadOS (iPad)", ["ipados", "ipad", "ipad 2"])
add_plat("Android", ["android", "android operating system", "android os"])
add_plat("Google Stadia", ["google stadia", "stadia"])
add_plat("PlayStation VR", ["playstation vr", "psvr", "playstation vr headset"])
add_plat("Oculus Quest", ["oculus quest"])
add_plat("Oculus Rift", ["oculus rift"])
add_plat("Valve Index", ["valve index"])
add_plat("HTC Vive", ["htc vive"])
add_plat("Arcade Cabinet", ["arcade game", "arcade video game", "arcade", "arcade cabinet",
                            "arcades", "video arcade", "arcade game console"])
add_plat("Neo Geo MVS", ["neo geo system", "neo geo aes", "neo geo mvs", "neo geo"])
add_plat("Nintendo Switch Lite", ["nintendo switch lite", "switch lite"])
add_plat("Nintendo Switch 2", ["nintendo switch 2", "switch 2"])
add_plat("Amazon Luna", ["amazon luna"])
add_plat("Xbox Cloud Gaming (xCloud)", ["xcloud", "xbox cloud gaming"])
add_plat("Meta Quest 3", ["meta quest 3"])
add_plat("Oculus Quest 2", ["oculus quest 2", "meta quest 2"])


def canon_platform(value, source):
    v = (value or "").strip()
    if not v:
        return ""
    key = norm_ws(v)
    if key in PLATFORM_MAP:
        return PLATFORM_MAP[key]
    # dbpedia wiki-style leftovers: try substring matching against taxonomy names
    low = key.replace("operating system", "").replace(" console", " ").strip()
    if low in PLATFORM_MAP:
        return PLATFORM_MAP[low]
    for pname in platform_names:
        pl = norm_ws(pname)
        if pl and (pl == low or low == norm_ws(re.sub(r"\(.*\)", "", pname))):
            return pname
    # a few common families
    if re.match(r"windows", low) or low in ("ms dos", "dos"):
        return "Windows PC"
    if "mac" in low or "os x" in low:
        return "macOS"
    if "android" in low:
        return "Android"
    if "ios" in low or "iphone" in low:
        return "iOS (iPhone)"
    if "ipad" in low:
        return "iPadOS (iPad)"
    if "linux" in low:
        return "Linux / SteamOS"
    if "stadia" in low:
        return "Google Stadia"
    if "arcade" in low:
        return "Arcade Cabinet"
    if "dreamcast" in low:
        return "Sega Dreamcast"
    if "saturn" in low:
        return "Sega Saturn"
    if "game gear" in low:
        return "Sega Game Gear"
    if "master system" in low:
        return "Sega Master System"
    if "genesis" in low or "mega drive" in low:
        return "Sega Genesis / Mega Drive"
    if "neo geo" in low:
        return "Neo Geo MVS"
    if "xbox" in low:
        return "Xbox"
    if low.startswith("playstation") or re.fullmatch(r"ps\d", low):
        return "PlayStation"
    if "nintendo" in low or "famicom" in low:
        return None or ""
    if "atari" in low:
        return ""
    # legacy computers / obscure platforms: leave empty (not in taxonomy)
    return ""


# ---------------------------------------------------------------- genre map
GENRE_NAMES = set()
with open(os.path.join(SCHEMA_DIR, "Video_Game_Genres_Taxonomy.csv"), newline="") as f:
    for r in csv.DictReader(f):
        GENRE_NAMES.add(r["Genre Name"])
        GENRE_NAMES.add(r["Subgenre Name"])
        GENRE_NAMES.add(r["Sub-Subgenre Name"])
GENRE_NAMES.discard("")

GENRE_MAP = {
    # sales / generic
    "action": ["Action"], "adventure": ["Adventure"], "fighting": ["Fighting"],
    "platform": ["Platformer"], "puzzle": ["Puzzle"], "racing": ["Racing"],
    "role-playing": ["Role-Playing Game (RPG)"], "shooter": ["Shooter"],
    "simulation": ["Simulation"], "sports": ["Sports"], "strategy": ["Strategy"],
    "misc": [], "miscellaneous": [],
    # dbpedia
    "platform game": ["Platformer"], "platformer": ["Platformer"],
    "action-adventure game": ["Action-Adventure"], "action-adventure": ["Action-Adventure"],
    "sports game": ["Sports"], "sports video game": ["Sports"], "sports": ["Sports"],
    "fighting game": ["Fighting"],
    "first-person shooter": ["Shooter", "First-Person Shooter (FPS)"],
    "role-playing video game": ["Role-Playing Game (RPG)"],
    "role-playing game": ["Role-Playing Game (RPG)"],
    "role playing game": ["Role-Playing Game (RPG)"],
    "puzzle video game": ["Puzzle"], "puzzle game": ["Puzzle"], "puzzle": ["Puzzle"],
    "racing video game": ["Racing"], "racing game": ["Racing"], "racing": ["Racing"],
    "action game": ["Action"], "action video game": ["Action"], "action": ["Action"],
    "adventure game": ["Adventure"], "adventure": ["Adventure"],
    "shoot 'em up": ["Shooter", "Shoot 'em Up (Shmup)"],
    "shoot-em-up": ["Shooter", "Shoot 'em Up (Shmup)"],
    "action role-playing game": ["Action RPG", "Role-Playing Game (RPG)"],
    "action role-playing": ["Action RPG", "Role-Playing Game (RPG)"],
    "visual novel": ["Visual Novel"],
    "third-person shooter": ["Shooter", "Third-Person Shooter (TPS)"],
    "turn-based strategy": ["Turn-Based Strategy (TBS)", "Strategy"],
    "turn-based tactics": ["Strategy"],
    "hack and slash": ["Hack and Slash", "Beat 'em Up / Hack and Slash"],
    "strategy video game": ["Strategy"], "strategy game": ["Strategy"],
    "beat 'em up": ["Beat 'em Up / Hack and Slash"],
    "beat-em-up": ["Beat 'em Up / Hack and Slash"],
    "real-time strategy": ["Real-Time Strategy (RTS)", "Strategy"],
    "rhythm game": ["Rhythm Game", "Rhythm / Music"],
    "music video game": ["Rhythm / Music"],
    "tactical role-playing game": ["Tactical RPG", "Role-Playing Game (RPG)"],
    "survival horror": ["Survival Horror", "Horror", "Survival"],
    "vehicular combat game": ["Action"], "vehicular combat": ["Action"],
    "graphic adventure game": ["Graphic Adventure", "Adventure"],
    "card game": ["Card & Board"], "interactive fiction": ["Text Adventure"],
    "stealth game": ["Stealth"], "city-building game": ["Construction & Management"],
    "city building game": ["Construction & Management"],
    "puzzle-platform game": ["Puzzle Platformer", "Platformer", "Puzzle"],
    "tactical shooter": ["Tactical Shooter", "Shooter"],
    "professional wrestling": ["Sports", "Fighting"],
    "shooter game": ["Shooter"], "real-time tactics": ["Strategy"],
    "interactive movie": [], "sim racing": ["Simulation Racing", "Racing"],
    "life simulation game": ["Life Simulation", "Simulation"],
    "arcade game": [], "social simulation game": ["Simulation"],
    "business simulation game": ["Simulation"],
    "tower defense": ["Strategy"], "metroidvania": ["Metroidvania", "Platformer"],
    "sandbox game": ["Sandbox / Creative"], "survival game": ["Survival"],
    "eroge": [], "party game": ["Party Game", "Party / Social"],
    "party video game": ["Party Game", "Party / Social"],
    "construction and management simulation": ["Construction & Management", "Simulation"],
    "construction and management simulation game": ["Construction & Management", "Simulation"],
    "massively multiplayer online role-playing game": ["MMORPG", "Role-Playing Game (RPG)"],
    "simulation video game": ["Simulation"], "simulation game": ["Simulation"],
    "light gun shooter": ["Shooter"], "educational game": ["Educational"],
    "pinball": [], "run-and-gun shooter": ["Shooter"],
    "point-and-click adventure game": ["Point-and-Click", "Adventure"],
    "exergaming": ["Sports"], "combat flight simulator": ["Vehicle Simulation"],
    "combat flight simulation game": ["Vehicle Simulation"],
    "toys-to-life": [], "collectible card game": ["Digital Card Game", "Card & Board"],
    "scrolling shooter": ["Shooter"], "rail shooter": ["Shooter"],
    "wargame": ["Wargame", "Strategy"], "sports management game": ["Sports"],
}
# metacritic tokens (GameFAQs style)
MC_GENRE_MAP = {
    "action": ["Action"], "adventure": ["Adventure"],
    "action adventure": ["Action-Adventure"], "role-playing": ["Role-Playing Game (RPG)"],
    "platformer": ["Platformer"], "strategy": ["Strategy"], "puzzle": ["Puzzle"],
    "shooter": ["Shooter"], "sports": ["Sports"], "fighting": ["Fighting"],
    "racing": ["Racing"], "simulation": ["Simulation"], "sim": ["Simulation"],
    "action rpg": ["Action RPG", "Role-Playing Game (RPG)"],
    "console-style rpg": ["Role-Playing Game (RPG)"],
    "pc-style rpg": ["Role-Playing Game (RPG)"],
    "japanese-style rpg": ["Role-Playing Game (RPG)"],
    "western-style rpg": ["Role-Playing Game (RPG)"],
    "horror": ["Horror"], "survival": ["Survival"], "open-world": ["Open World"],
    "sandbox": ["Sandbox / Creative"], "metroidvania": ["Metroidvania", "Platformer"],
    "rhythm": ["Rhythm Game", "Rhythm / Music"], "music": ["Rhythm / Music"],
    "party": ["Party Game", "Party / Social"], "party / minigame": ["Party Game", "Party / Social"],
    "point-and-click": ["Point-and-Click", "Adventure"],
    "beat-'em-up": ["Beat 'em Up / Hack and Slash"],
    "beat-'em-up / hack-and-slash": ["Beat 'em Up / Hack and Slash"],
    "shoot-'em-up": ["Shoot 'em Up (Shmup)", "Shooter"],
    "roguelike": ["Roguelike / Roguelite"], "roguelike / deckbuilder": ["Roguelike / Roguelite"],
    "visual novel": ["Visual Novel"], "educational": ["Educational"],
    "edutainment": ["Educational"], "board / card game": ["Card & Board"],
    "board games": ["Card & Board"], "card battle": ["Digital Card Game", "Card & Board"],
    "gambling": ["Casino / Gambling", "Card & Board"],
    "trivia / game show": ["Word & Trivia"], "wargame": ["Wargame", "Strategy"],
    "turn-based": [], "real-time": [], "tactical": [], "tactics": [], "general": [],
    "first-person": [], "third-person": [], "2d": [], "3d": [], "arcade": [],
    "sci-fi": [], "fantasy": [], "modern": [], "historic": [], "team": [],
    "individual": [], "compilation": [], "alternative": [], "other": [], "application": [],
    "massively multiplayer online": [], "massively multiplayer": [],
    "interactive movie": [], "linear": [], "mission-based": [], "miscellaneous": [],
}


def map_genres(value, kind):
    out = []
    if kind == "mc":
        for tok in re.split(r"[,|]", value or ""):
            tok = tok.strip().lower()
            if not tok:
                continue
            out.extend(GENRE_MAP.get(tok, MC_GENRE_MAP.get(tok, [])))
    else:
        key = norm_ws(value)
        if key in GENRE_MAP:
            out.extend(GENRE_MAP[key])
        else:
            # heuristic fallback for long dbpedia genre strings
            k = key.replace(" video game", "").replace(" game", "").strip()
            if k in GENRE_MAP:
                out.extend(GENRE_MAP[k])
            elif k in ("sim racing", "kart racing", "arcade racing"):
                out.extend(["Racing"])
    seen, res = set(), []
    for g in out:
        if g not in seen:
            seen.add(g)
            res.append(g)
    return res


# ---------------------------------------------------------------- ESRB
def canon_esrb(v):
    v = (v or "").strip().upper()
    if not v:
        return ""
    if v in ("K-A", "KA"):
        return "E"
    if v in ("E", "E10+", "T", "M", "AO", "RP", "RP-LM17"):
        return v
    return ""


# ---------------------------------------------------------------- record struct
class Rec:
    __slots__ = ("src", "rid", "raw", "name", "ntitle", "date", "year", "dev",
                 "genres", "publisher", "plat", "critic", "user", "esrb",
                 "series", "ndev")


def year_of(date):
    m = re.match(r"^(\d{4})-\d{2}-\d{2}$", date or "")
    if not m:
        return None
    y = int(m.group(1))
    if y < 1960 or y > 2024:
        return None
    return y


def clean_dev(s):
    s = (s or "").strip()
    s = re.sub(r"\s*\((company|developer|video game [a-z]+|games?|studio|software|publisher|division|inc\.?|ltd\.?|corp\.?|corporation)\)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*\[[a-z\- ]+\]", "", s)
    return s.strip()


def clean_series(s):
    s = (s or "").strip()
    s = re.sub(r"\s*\((video game series|series|video games?|franchise|comics?|tv series|media franchise|novel series|film series|novels?|films?|franchise)\)\s*$", "", s, flags=re.I)
    s = re.sub(r"^list of\s+", "", s, flags=re.I)
    return s.strip()


def clean_name(s):
    s = (s or "").strip()
    s = re.sub(r"\s*\((\d{4}\s+)?video games?\)\s*$", "", s, flags=re.I)
    s = re.sub(r"\s*\((\d{4})\)\s*$", r" (\1)", s)
    return s.strip()


def fmt_num(v):
    v = (v or "").strip()
    if not v:
        return ""
    try:
        f = float(v)
    except ValueError:
        return ""
    if f == int(f):
        return str(int(f))
    return ("%g" % f)


def make_rec(src, rid, raw):
    r = Rec()
    r.src = src
    r.rid = rid
    r.raw = raw
    if src == "dbpedia":
        r.name = clean_name(raw["title"])
        r.date = (raw["launch_yr"] or "").strip()
        r.dev = clean_dev(raw["studio"])
        r.genres = map_genres(raw["genre"], "db")
        r.publisher = ""
        r.plat = canon_platform(raw["system"], src)
        r.critic = ""
        r.user = ""
        r.esrb = ""
        r.series = clean_series(raw["franchise"])
    elif src == "metacritic":
        r.name = clean_name(raw["game_title"])
        d = (raw["year_published"] or "").strip()
        r.date = "" if d.startswith("0001") else d
        r.dev = clean_dev(raw["made_by"])
        r.genres = map_genres(raw["genres"], "mc")
        r.publisher = ""
        r.plat = canon_platform(raw["console"], src)
        pr = (raw["press_rating"] or "").strip()
        r.critic = fmt_num(str(int(float(pr)))) if pr else ""
        r.user = fmt_num(raw["player_rating"])
        r.esrb = canon_esrb(raw["age_rating"])
        r.series = ""
    else:
        r.name = clean_name(raw["prod_title"])
        r.date = (raw["launch_dt"] or "").strip()
        r.dev = clean_dev(raw["studio"])
        r.genres = map_genres(raw["genre"], "sales")
        d = (raw["dist"] or "").strip()
        r.publisher = d
        r.plat = canon_platform(raw["hw"], src)
        ps = (raw["press_score"] or "").strip()
        r.critic = str(int(float(ps))) if ps else ""
        r.user = fmt_num(raw["comm_rating"])
        r.esrb = canon_esrb(raw["age_classification"])
        r.series = ""
    r.year = year_of(r.date)
    r.ntitle = norm_title(r.name)
    r.ndev = norm_ws(clean_dev(r.dev))
    return r


records = []
for row in dbpedia:
    records.append(make_rec("dbpedia", row["wiki_ref"], row))
for row in metacritic:
    records.append(make_rec("metacritic", row["mc_id"], row))
for row in sales:
    records.append(make_rec("sales", row["rec_id"], row))
by_id = {r.rid: r for r in records}
print("records:", collections.Counter(r.src for r in records), file=sys.stderr)

# ---------------------------------------------------------------- 1. sm_mapping
sm_rows = [
    ("dbpedia", "wiki_ref", "videogames", "id", 1.0),
    ("dbpedia", "title", "videogames", "name", 1.0),
    ("dbpedia", "launch_yr", "videogames", "releaseYear", 0.9),
    ("dbpedia", "studio", "videogames", "developer", 0.9),
    ("dbpedia", "system", "videogames", "platform", 1.0),
    ("dbpedia", "genre", "videogames", "genres", 0.8),
    ("dbpedia", "franchise", "videogames", "series", 0.9),
    ("metacritic", "mc_id", "videogames", "id", 1.0),
    ("metacritic", "game_title", "videogames", "name", 1.0),
    ("metacritic", "year_published", "videogames", "releaseYear", 0.9),
    ("metacritic", "made_by", "videogames", "developer", 0.8),
    ("metacritic", "console", "videogames", "platform", 1.0),
    ("metacritic", "genres", "videogames", "genres", 0.8),
    ("metacritic", "press_rating", "videogames", "criticScore", 1.0),
    ("metacritic", "player_rating", "videogames", "userScore", 1.0),
    ("metacritic", "age_rating", "videogames", "ESRB", 1.0),
    ("sales", "rec_id", "videogames", "id", 1.0),
    ("sales", "prod_title", "videogames", "name", 1.0),
    ("sales", "launch_dt", "videogames", "releaseYear", 0.9),
    ("sales", "studio", "videogames", "developer", 0.9),
    ("sales", "dist", "videogames", "publisher", 1.0),
    ("sales", "hw", "videogames", "platform", 1.0),
    ("sales", "genre", "videogames", "genres", 0.9),
    ("sales", "press_score", "videogames", "criticScore", 0.9),
    ("sales", "comm_rating", "videogames", "userScore", 0.9),
    ("sales", "age_classification", "videogames", "ESRB", 1.0),
    ("sales", "units_sold_mm", "videogames", "", 0.0),
]
atomic_csv(os.path.join(SUB, "sm_mapping.csv"),
           ["source_dataset", "source_column", "target_dataset", "target_column", "score"],
           sm_rows)

# ---------------------------------------------------------------- 2. normalization
def genres_json(gl):
    return json.dumps(gl, ensure_ascii=False)


def norm_rows(src_records):
    rows = []
    for r in src_records:
        rows.append([r.rid, r.name, r.date, r.dev, genres_json(r.genres),
                     r.publisher, r.plat, r.critic, r.user, r.esrb, r.series, r.rid])
    return rows


NORM_HEADER = ["record_id"] + TARGET_ATTRS + ["id"]
os.makedirs(os.path.join(SUB, "normalization"), exist_ok=True)
for src, src_records in (("dbpedia", dbpedia), ("metacritic", metacritic), ("sales", sales)):
    pass
recs_by_src = collections.defaultdict(list)
for r in records:
    recs_by_src[r.src].append(r)
for src in ("dbpedia", "metacritic", "sales"):
    atomic_csv(os.path.join(SUB, "normalization", src + ".csv"),
               NORM_HEADER, norm_rows(recs_by_src[src]))

# ---------------------------------------------------------------- 3. blocking
# candidates: same normalized platform AND (shared title prefix-token or
# high-overlap title tokens). Fallback: exact normalized title across
# platforms is NOT a candidate (entity = game+platform).
blocks = collections.defaultdict(list)
for r in records:
    if not r.plat:
        continue
    toks = r.ntitle.split()
    if not toks:
        continue
    blocks[(r.plat, toks[0])].append(r)
    if len(toks) > 1:
        blocks[(r.plat, toks[0], toks[1])].append(r)

cand_set = set()
for key, group in blocks.items():
    if len(key) == 3:
        # first-two-token blocks: all pairs (usually small)
        n = len(group)
        if n <= 60:
            for i in range(n):
                for j in range(i + 1, n):
                    a, b = group[i], group[j]
                    if a.src != b.src:
                        cand_set.add((a.rid, b.rid))
    else:
        # first-token blocks can be big (e.g. 'grand'): only pair records whose
        # title token sets overlap
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                if a.src == b.src:
                    continue
                sa, sb = set(a.ntitle.split()), set(b.ntitle.split())
                if sa & sb:
                    cand_set.add((a.rid, b.rid))
print("candidates:", len(cand_set), file=sys.stderr)

atomic_csv(os.path.join(SUB, "blocking", "candidates.csv"), ["id1", "id2"],
           sorted(cand_set))

# ---------------------------------------------------------------- 4. scoring
def year_score(a, b):
    if a.year is None or b.year is None:
        return 0.5
    d = abs(a.year - b.year)
    if d == 0:
        return 1.0
    if d <= 1:
        return 0.7
    if d <= 2:
        return 0.4
    return 0.0


scored = []
for rid1, rid2 in sorted(cand_set):
    a, b = by_id[rid1], by_id[rid2]
    if a.src == b.src:
        continue
    jw = jaro_winkler(a.ntitle, b.ntitle)
    da, db_ = digits_of(a.ntitle), digits_of(b.ntitle)
    digits_ok = (not da and not db_) or (sorted(da) == sorted(db_))
    ys = year_score(a, b)
    dev_sim = jaro_winkler(a.ndev, b.ndev)
    ta = sorted(a.ntitle.split())
    tb = sorted(b.ntitle.split())
    score = 0.62 * jw + 0.20 * ys + 0.18 * max(dev_sim, 0.0)
    # Decision rule: exact normalized title is accepted regardless of year
    # (dbpedia often lists the original release year while metacritic/sales
    # list the platform-specific release year of the same game). Fuzzy
    # titles need corroboration from year and/or developer.
    decision = 0
    if a.plat == b.plat and digits_ok:
        if a.ntitle == b.ntitle:
            decision = 1
        elif ta == tb and jw >= 0.90 and ys >= 0.4:
            decision = 1
        elif jw >= 0.94 and ys >= 0.7 and dev_sim >= 0.85 and abs(len(ta) - len(tb)) <= 1:
            decision = 1
    scored.append([rid1, rid2, round(score, 4), decision])
atomic_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
           ["id1", "id2", "score", "decision"], scored)

# ---------------------------------------------------------------- 5. clustering
# Step 1: merge unambiguous same-source dbpedia duplicates (same title,
# platform, release year and developer — dbpedia contains cartesian-extraction
# duplicates of the same game+platform entity).
dup_key = collections.defaultdict(list)
for r in records:
    if r.src == "dbpedia" and r.ntitle and r.plat and r.year is not None and r.ndev:
        dup_key[(r.ntitle, r.plat, r.year, r.ndev)].append(r.rid)
pre_edges = []
for key, group in dup_key.items():
    if len(group) > 1:
        for other in group[1:]:
            pre_edges.append((group[0], other))
parent = {}


def find(x):
    parent.setdefault(x, x)
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


for a, b in pre_edges:
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[ra] = rb


def member_records(x):
    root = find(x)
    return [k for k in parent if find(k) == root]


# Step 2: greedy cross-source merging by score. At most 2 records per source
# and 4 records total per cluster.
edges = [(s, a, b) for a, b, s, d in scored if d == 1]
edges.sort(key=lambda x: -x[0])
accepted = []
for s, a, b in edges:
    if find(a) == find(b):
        continue
    ma = member_records(a)
    mb = member_records(b)
    if len(ma) + len(mb) > 4:
        continue
    cnt = collections.Counter(by_id[k].src for k in ma + mb)
    if max(cnt.values()) > 2:
        continue
    parent[find(a)] = find(b)
    accepted.append((a, b, s))
atomic_csv(os.path.join(SUB, "correspondences.csv"), ["id1", "id2", "score"],
           sorted((a, b, round(s, 4)) for a, b, s in accepted))

# clusters
clusters = collections.defaultdict(list)
for rid in by_id:
    clusters[find(rid)].append(rid)
cluster_lists = sorted((sorted(v) for v in clusters.values()),
                       key=lambda cl: cl[0])

# ---------------------------------------------------------------- 6. fusion
def pick(members, attr, order, cleaner=None):
    for src in order:
        for m in members:
            if m.src == src:
                v = getattr(m, attr)
                if v:
                    return v, m.rid
    return "", None


SRC_ALL = ("metacritic", "sales", "dbpedia")
fused_rows, membership_rows, prov_rows = [], [], []
for idx, cl in enumerate(cluster_lists, 1):
    cid = "game-%06d" % idx
    members = [by_id[rid] for rid in cl]
    name, nsrc = pick(members, "name", SRC_ALL)
    # releaseYear: majority vote across members (dbpedia often carries the
    # original-release year rather than the platform release year); ties
    # broken by source priority.
    yrc = collections.Counter()
    yrprio = {}
    prio = {"metacritic": 0, "sales": 1, "dbpedia": 2}
    for m in members:
        if m.year is not None:
            y = "%04d-01-01" % m.year
            yrc[y] += 1
            yrprio[y] = min(yrprio.get(y, 9), prio[m.src])
    if yrc:
        # pick most common; tie -> smallest priority index
        mx = max(yrc.values())
        date = min((y for y, c in yrc.items() if c == mx), key=lambda y: yrprio[y])
        dsrc = next(m.rid for m in members if m.year is not None and "%04d-01-01" % m.year == date)
    else:
        date, dsrc = "", None
    dev, dvsrc = pick(members, "dev", SRC_ALL)
    pub, psrc = pick(members, "publisher", SRC_ALL)
    plat, _ = pick(members, "plat", SRC_ALL)
    critic, csrc = pick(members, "critic", SRC_ALL)
    user, usrc = pick(members, "user", SRC_ALL)
    esrb, esrc = pick(members, "esrb", SRC_ALL)
    series, ssrc = pick(members, "series", SRC_ALL)
    # genres: union over all members
    gset, gsrcs = [], []
    for m in members:
        for g in m.genres:
            if g not in gset:
                gset.append(g)
                gsrcs.append(m.rid)
    for rid in cl:
        membership_rows.append([rid, by_id[rid].src, cid])
    fused_rows.append([cid, cid, name, date, dev, genres_json(gset), pub,
                       plat, critic, user, esrb, series])
    for attr, rid in (("name", nsrc), ("releaseYear", dsrc), ("developer", dvsrc),
                      ("publisher", psrc), ("platform", cl[0]),
                      ("criticScore", csrc), ("userScore", usrc),
                      ("ESRB", esrc), ("series", ssrc)):
        if rid:
            prov_rows.append([cid, attr, rid])
    if gsrcs:
        prov_rows.append([cid, "genres", "|".join(cl)])

atomic_csv(os.path.join(SUB, "membership.csv"),
           ["record_id", "source", "cluster_id"], membership_rows)

FUSED_HEADER = ["_id", "id"] + TARGET_ATTRS
atomic_csv(os.path.join(SUB, "fused.csv"), FUSED_HEADER, fused_rows)
os.makedirs(os.path.join(SUB, "fusion"), exist_ok=True)
atomic_csv(os.path.join(SUB, "fusion", "provenance.csv"),
           ["_id", "attribute", "record_ids"], prov_rows)

print("clusters:", len(cluster_lists),
      "multi:", sum(1 for c in cluster_lists if len(c) > 1), file=sys.stderr)
print("matches accepted:", len(accepted), file=sys.stderr)
