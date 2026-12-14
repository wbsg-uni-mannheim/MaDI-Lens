"""Value normalization: platforms, titles, genres, people/companies, scores."""
import re
import unicodedata

# ---------------------------------------------------------------- platforms
_P = {}


def _add(target, *keys):
    for k in (target,) + keys:
        _P[k.lower()] = target


_add("Windows PC", "Microsoft Windows", "Windows", "PC", "Personal computer", "IBM PC compatible",
     "Windows 95", "Windows XP", "Microsoft Windows 2000", "Windows 98", "Windows 2000", "Windows 7",
     "Windows 8", "Windows 8.1", "Windows Vista", "Windows 3.1x", "Windows 3.1", "Microsoft Windows 95",
     "Microsoft Windows XP", "Microsoft Windows 98", "Microsoft Windows 3.1", "Windows Store",
     "Steam (service)", "IBM PC", "IBM Personal Computer", "Windows 10")
_add("macOS", "MacOS", "OS X", "Mac OS X", "Mac OS", "Macintosh", "Classic Mac OS", "Apple Macintosh",
     "Mac OS X 10.6", "Macintosh operating systems", "Mac", "Mac OS 9", "Mac OS 7", "Mac OS 8.6")
_add("MS-DOS", "DOS", "PC DOS")
_add("Xbox 360", "Xbox Live Arcade")
_add("Wii", "WiiWare")
_add("Linux / SteamOS", "Linux", "SteamOS")
_add("iOS (iPhone)", "IOS", "IOS (Apple)", "IPhone", "IPhone OS", "Apple iOS", "IPod Touch", "IOS 8")
_add("iPadOS (iPad)", "IPadOS", "IPad", "IPad 2")
_add("Android", "Android (operating system)", "Android (OS)", "Android OS", "Android (Operating System)",
     "Android Operating System")
_add("PlayStation", "Playstation", "PS1", "PSX", "Sony PlayStation", "PlayStation (console)")
_add("PlayStation 2", "PS2")
_add("PlayStation 3", "PS3")
_add("PlayStation 4", "PS4")
_add("PlayStation 5", "PS5")
_add("PlayStation Portable (PSP)", "PlayStation Portable", "PSP", "PlayStation Potable")
_add("PlayStation Vita", "PS Vita", "Vita")
_add("PlayStation VR", "PlayStation VR")
_add("Xbox", "Xbox")
_add("Xbox 360", "Xbox 360", "X360")
_add("Xbox One", "Xbox One", "XOne", "XB1")
_add("Xbox Series X", "Xbox Series X", "Xbox Series X/S", "Xbox Series X and Series S", "Xbox Series")
_add("Nintendo Switch", "Switch")
_add("Nintendo DS", "DS", "NDS")
_add("Nintendo DSi", "DSi")
_add("Nintendo 3DS", "3DS", "New 3DS", "New Nintendo 3DS", "Nintendo 2DS")
_add("Wii", "Wii")
_add("Wii U", "WiiU", "Wii U")
_add("Nintendo GameCube", "GameCube", "GC", "Nintendo Gamecube")
_add("Nintendo 64", "N64", "Nintendo 64")
_add("Game Boy", "Game Boy", "GB")
_add("Game Boy Color", "Game Boy Color", "GBC")
_add("Game Boy Advance", "Game Boy Advance", "GBA")
_add("Super Nintendo (SNES)", "Super Nintendo", "SNES", "Super Famicom", "SNintendo Entertainment System",
     "Super Nintendo Entertainment System")
_add("Nintendo Entertainment System (NES)", "Nintendo Entertainment System", "NES", "Famicom",
     "Family Computer", "Famicom/Nintendo Entertainment System")
_add("Sega Genesis / Mega Drive", "Sega Genesis", "Mega Drive", "Sega Mega Drive", "Mega Drive/Genesis",
     "Sega Mega Drive/Genesis", "Sega Megadrive", "Genesis")
_add("Sega Saturn", "Sega Saturn", "Saturn")
_add("Sega Dreamcast", "Dreamcast", "DC", "Sega Dreamcast")
_add("Sega Master System", "Master System", "Sega Master System")
_add("Sega Game Gear", "Game Gear", "Sega Game Gear")
_add("Google Stadia", "Google Stadia", "Stadia")
_add("Arcade Cabinet", "Arcade game", "Arcade video game", "Arcade", "Arcade cabinet", "Video arcade",
     "Amusement arcade", "Arcade Game")
_add("Atari 2600", "Atari 2600")
_add("Atari 5200", "Atari 5200")
_add("Atari 7800", "Atari 7800")
_add("Atari Jaguar", "Atari Jaguar")
_add("Oculus Quest", "Oculus Quest")
_add("Oculus Quest 2", "Oculus Quest 2")
_add("Oculus Rift", "Oculus Rift")
_add("Oculus Rift S", "Oculus Rift S")
_add("Amazon Luna", "Amazon Luna")
_add("Valve Index", "Valve Index")
_add("HTC Vive", "HTC Vive")


def norm_platform(v):
    if v is None or v != v:
        return ""
    v = str(v).strip()
    if not v:
        return ""
    t = _P.get(v.lower())
    if t:
        return t
    t = _P.get(re.sub(r"\s*\([^)]*\)\s*$", "", v).strip().lower())
    if t:
        return t
    return re.sub(r"\s*\((device|system|console|computer|service|company)\)\s*$", "", v).strip()


# ---------------------------------------------------------------- titles
_DISAMB = re.compile(r"\s*\(([^)]*\b(video ?game|game|series|franchise|\d{4})s?\b[^)]*)\)\s*$", re.I)


def clean_title(t):
    """Display title: drop Wikipedia disambiguators such as '(1988 video game)'."""
    if t is None or t != t:
        return ""
    t = str(t).strip()
    t2 = _DISAMB.sub("", t).strip()
    return t2 or t


_ROMAN = {"ii": "2", "iii": "3", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "ix": "9", "x": "10"}


def key_title(t):
    """Matching key: lower, ascii-fold, punctuation-free, roman numerals -> digits."""
    t = clean_title(t)
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()
    t = t.lower().replace("&", " and ").replace("\u2019", "'")
    t = re.sub(r"'s\b", "", t).replace("'", "")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    toks = [_ROMAN.get(w, w) for w in t.split()]
    if toks and toks[0] == "the":
        toks = toks[1:]
    return " ".join(toks)


# ---------------------------------------------------------------- companies
def clean_company(v):
    if v is None or v != v:
        return ""
    v = str(v).strip()
    v = re.sub(r"\s*\((company|developer|video game company|studio|publisher|corporation|video game developer)\)\s*$",
               "", v, flags=re.I)
    return v.strip()


def mc_dev(v):
    if v is None or v != v:
        return ""
    parts = [p.strip() for p in str(v).split(",") if p.strip()]
    # metacritic glues multiple developers with ','; re-join with ', ' (sales style)
    # but keep company suffixes like 'Inc.' attached
    out = []
    for p in parts:
        if out and re.fullmatch(r"(inc\.?|ltd\.?|llc|co\.?,? ?ltd\.?|corp\.?|s\.a\.|gmbh)", p, re.I):
            out[-1] += ", " + p
        else:
            out.append(p)
    return ", ".join(out)


def clean_series(v):
    if v is None or v != v:
        return ""
    v = str(v).strip()
    m = re.match(r"^List of (.+?) (video )?games$", v, re.I)
    if m:
        v = m.group(1)
    v = re.sub(r"\s*\((video game series|video game franchise|series|franchise|video game)\)\s*$", "", v, flags=re.I)
    return v.strip()


# ---------------------------------------------------------------- genres
# keyword -> taxonomy (Genre Name, optional Subgenre Name)
_GRULES = [
    (r"role.?playing|\brpg\b|roleplaying|dungeon crawl|roguelike|mmorpg|japanese-style|western-style",
     ["Role-Playing Game (RPG)"]),
    (r"action rpg|action role", ["Role-Playing Game (RPG)", "Action RPG"]),
    (r"tactical role|strategy role|tactical rpg", ["Role-Playing Game (RPG)", "Tactical RPG"]),
    (r"mmorpg|massively multiplayer online role", ["Role-Playing Game (RPG)", "MMORPG"]),
    (r"roguelike|roguelite", ["Role-Playing Game (RPG)", "Roguelike / Roguelite"]),
    (r"action.?adventure", ["Action-Adventure"]),
    (r"open.?world|sandbox", ["Action-Adventure", "Open World"]),
    (r"shoot|shmup|run.and.gun|light gun|rail shooter|\bfps\b|bullet hell", ["Action", "Shooter"]),
    (r"fighting|fighter|wrestling|boxing|beat.?.?em|hack and slash|brawler", ["Action"]),
    (r"fighting|wrestling", ["Action", "Fighting"]),
    (r"beat.?.?em|hack and slash|brawler", ["Action", "Beat 'em Up / Hack and Slash"]),
    (r"platform|metroidvania|endless runner|side.?scroll", ["Action", "Platformer"]),
    (r"stealth", ["Action", "Stealth"]),
    (r"survival horror", ["Horror", "Survival Horror", "Action"]),
    (r"horror", ["Horror"]),
    (r"survival|battle royale", ["Action", "Survival"]),
    (r"^action|action game|action video game|^misc.*action", ["Action"]),
    (r"adventure|point.and.click|visual novel|interactive (fiction|movie|film|story)|hidden object|text adventure|dating sim|otome|eroge",
     ["Adventure"]),
    (r"point.and.click", ["Adventure", "Point-and-Click"]),
    (r"visual novel|graphic adventure|dating sim|otome|eroge", ["Adventure", "Graphic Adventure"]),
    (r"interactive fiction|text adventure", ["Adventure", "Text Adventure"]),
    (r"puzzle|tile.matching|breakout|trivia|quiz|logic|word", ["Puzzle"]),
    (r"racing|driving|kart|automobile|motorcycle|rally|gt / street|formula", ["Racing"]),
    (r"arcade racing|kart|^racing,arcade", ["Racing", "Arcade Racing"]),
    (r"sim racing|racing simulation", ["Racing", "Simulation Racing"]),
    (r"simulat|god game|city.?building|management|tycoon|virtual life|life sim|pet|farming|flight|train|vehicle sim|space sim",
     ["Simulation"]),
    (r"life sim|social sim|virtual life|pet", ["Simulation", "Life Simulation"]),
    (r"city.?building|construction|management|tycoon|business sim|god game", ["Simulation", "Construction & Management"]),
    (r"flight|vehicle sim|combat flight|space flight|train sim|space combat", ["Simulation", "Vehicle Simulation"]),
    (r"sport|soccer|football|basketball|baseball|hockey|golf|tennis|bowling|skate|snowboard|ski|cricket|fishing|hunting|billiard|pool|surf|olympic|boxing|wrestling|extreme",
     ["Sports"]),
    (r"strategy|tactics|4x|wargame|tower defense|real.time tactics|artillery|moba|multiplayer online battle", ["Strategy"]),
    (r"real.time strategy|^strategy,real-time", ["Strategy", "Real-Time Strategy (RTS)"]),
    (r"turn.based strategy|turn-based tactics|^strategy,turn-based", ["Strategy", "Turn-Based Strategy (TBS)"]),
    (r"wargame", ["Strategy", "Wargame"]),
    (r"music|rhythm|karaoke|dance", ["Rhythm / Music"]),
    (r"rhythm|dance|music video game|music game", ["Rhythm / Music", "Rhythm Game"]),
    (r"party|minigame|exergam", ["Party / Social"]),
    (r"card|board game|collectible|pinball|casino|gambling|poker|mahjong|chess|solitaire", ["Card & Board"]),
    (r"educational|edutainment", ["Educational"]),
]
_GRULES = [(re.compile(p, re.I), g) for p, g in _GRULES]


def map_genre(label):
    out = []
    for rx, gs in _GRULES:
        if rx.search(label):
            for g in gs:
                if g not in out:
                    out.append(g)
    return out


def norm_genres(labels, context=None):
    """labels: list of raw labels. context: full raw string used for multi-token rules."""
    out = []

    def add(x):
        if x and x not in out:
            out.append(x)
    for l in labels:
        add(l)
    for l in labels:
        for g in map_genre(l):
            add(g)
    if context:
        for g in map_genre(context):
            add(g)
    return out


SALES_GENRE = {"Misc": "Miscellaneous", "Platform": "Platformer", "Role-Playing": "Role-Playing Game (RPG)"}


# ---------------------------------------------------------------- misc
def esrb(v):
    if v is None or v != v:
        return ""
    v = str(v).strip().upper()
    if v == "K-A":
        return "E"
    return v if v in {"E", "E10+", "T", "M", "AO", "RP", "RP-LM17"} else ""


def int_str(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    if f != f:
        return ""
    return str(int(round(f)))


def float_str(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return ""
    if f != f:
        return ""
    return f"{f:.1f}"


def date_str(v):
    if v is None or v != v:
        return ""
    v = str(v).strip()
    m = re.match(r"^(\d{4})(-\d{2}-\d{2})?", v)
    if not m:
        return ""
    y = int(m.group(1))
    if y < 1960 or y > 2024:
        return ""
    return m.group(1) + (m.group(2) or "-01-01")
