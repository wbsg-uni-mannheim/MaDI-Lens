#!/usr/bin/env python
"""End-to-end integration pipeline for the 'companies' task.

Stages: schema mapping -> normalization -> blocking -> matching ->
one-to-one resolution -> clustering -> fusion.  Writes all submission
artifacts (via .tmp + rename).
"""
import ast
import csv
import json
import os
import re
import sys
import unicodedata
from collections import defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # workspace
DATA = os.path.join(BASE, "task", "input", "data")
SCHEMA = os.path.join(BASE, "task", "input", "schemamatching")
SUB = os.path.join(BASE, "submission")

TARGET_ATTRS = ["id", "name", "founded", "country", "city", "industry",
                "assets", "revenue", "keypeople"]


def atomic_write(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)


def write_csv(path, header, rows):
    import io
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, buf.getvalue())


# ---------------------------------------------------------------- text utils
def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


SUFFIX_TOKENS = {
    "inc", "incorporated", "corp", "corporation", "ltd", "limited", "llc",
    "llp", "lp", "plc", "ag", "gmbh", "mbh", "kg", "co", "company", "compania",
    "sa", "sas", "sar", "sarl", "sapa", "se", "nv", "nvv", "bv", "bva", "ab",
    "as", "asa", "oy", "oyj", "spa", "srl", "spA".lower(), "pte", "pty",
    "holdings", "holding", "hldgs", "the", "group", "gruppe", "grillo".lower(),
    "a", "s", "c", "de", "del", "da", "sppa", "zrt", "kft", "doo", "kk", "kabu",
    "kaisha", "you", "gk", "apS".lower(), "asa", "asa", "pjsc", "oao", "ojsc",
    "tadawul".lower(), "jsc", "sjsc", "kgaa", "ug", "eurl", "scs", "sca",
}


def norm_name(s):
    """Normalized name: lowercase, accent/punctuation free, legal suffixes dropped."""
    if not s:
        return ""
    s = strip_accents(s).lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"[^a-z0-9&]+", " ", s)
    toks = [t for t in s.split() if t not in SUFFIX_TOKENS]
    return " ".join(toks)


def name_tokens(s):
    return set(norm_name(s).split())


def jaro_winkler(a, b):
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    # Jaro
    la, lb = len(a), len(b)
    md = max(la, lb) // 2 - 1
    if md < 0:
        md = 0
    fa, fb = [False] * la, [False] * lb
    m = 0
    for i in range(la):
        lo, hi = max(0, i - md), min(lb, i + md + 1)
        for j in range(lo, hi):
            if not fb[j] and a[i] == b[j]:
                fa[i] = fb[j] = True
                m += 1
                break
    if m == 0:
        return 0.0
    k = t = 0
    for i in range(la):
        if fa[i]:
            while not fb[k]:
                k += 1
            if a[i] != b[k]:
                t += 1
            k += 1
    t //= 2
    jaro = (m / la + m / lb + (m - t) / m) / 3
    # Winkler prefix
    p = 0
    for ca, cb in zip(a[:4], b[:4]):
        if ca == cb:
            p += 1
        else:
            break
    return jaro + p * 0.1 * (1 - jaro)


# ---------------------------------------------------------------- schema map
MAPPING = [
    ("dbpedia", "entity_uri", "id"),
    ("dbpedia", "org_name", "name"),
    ("dbpedia", "established", "founded"),
    ("dbpedia", "nation", "country"),
    ("dbpedia", "headquarters", "city"),
    ("dbpedia", "sector", "industry"),
    ("dbpedia", "keypeople_name", "keypeople"),
    ("dbpedia", "total_assets_val", "assets"),
    ("dbpedia", "annual_income", "revenue"),
    ("forbes", "forbes_url", "id"),
    ("forbes", "company", "name"),
    ("forbes", "region", "country"),
    ("forbes", "business_segment", "industry"),
    ("forbes", "asset_value", "assets"),
    ("forbes", "sales_figure", "revenue"),
    ("fullcontact", "Attribute_1", "id"),
    ("fullcontact", "Attribute_2", "name"),
    ("fullcontact", "Attribute_3", "country"),
    ("fullcontact", "Attribute_4", "city"),
    ("fullcontact", "Attribute_5", "keypeople"),
    ("fullcontact", "Attribute_6", "founded"),
]


def write_sm_mapping():
    rows = [(s, c, "companies", t, 1.0) for s, c, t in MAPPING]
    write_csv(os.path.join(SUB, "sm_mapping.csv"),
              ["source_dataset", "source_column", "target_dataset",
               "target_column", "score"], rows)


# ---------------------------------------------------------------- taxonomies
def load_countries():
    alias = {}
    with open(os.path.join(SCHEMA, "CLDR_Country_Taxonomy.csv"),
              encoding="utf-8") as f:
        for r in csv.DictReader(f):
            canon = r["Country Name"]
            for v in (r["Country Name"], r["Country Short Name"],
                      r["Country Variant Name"]):
                if v:
                    alias[strip_accents(v).lower()] = canon
    extra = {
        "united states of america": "United States",
        "korea (republic of)": "South Korea",
        "republic of korea": "South Korea",
        "korea, south": "South Korea",
        "russian federation": "Russia",
        "taiwan, province of china[a]": "Taiwan",
        "taiwan, province of china": "Taiwan",
        "venezuela (bolivarian republic of)": "Venezuela",
        "viet nam": "Vietnam",
        "burma": "Myanmar",
        "czechia": "Czech Republic",
        "holland": "Netherlands",
        "england": "United Kingdom",
        "great britain": "United Kingdom",
        "uk": "United Kingdom",
        "usa": "United States",
        "u.s.": "United States",
        "türkiye": "Turkey",
        "turkiye": "Turkey",
        "macedonia": "North Macedonia",
        "swaziland": "Eswatini",
        "cape verde": "Cabo Verde",
        "ivory coast": "Côte d'Ivoire",
        "cote d'ivoire": "Côte d'Ivoire",
        "hong kong sar china": "Hong Kong",
        "macao sar china": "Macao",
        "macau": "Macao",
        "republic of china": "Taiwan",
        "people's republic of china": "China",
        "south korea": "South Korea",
        "north korea": "North Korea",
        "lao people's democratic republic": "Laos",
        "brunei darussalam": "Brunei",
        "union of soviet socialist republics": "Russia",
        "soviet union": "Russia",
        "german democratic republic": "Germany",
        "west germany": "Germany",
        "kingdom of great britain": "United Kingdom",
        "united kingdom of great britain and ireland": "United Kingdom",
    }
    alias.update({strip_accents(k).lower(): v for k, v in extra.items()})
    return alias


def norm_country(raw, alias):
    if not raw:
        return ""
    s = strip_accents(raw).strip().lower()
    s = s.replace(" ", " ")
    s = re.sub(r"\[.*?\]", "", s).strip()
    if s in alias:
        return alias[s]
    # try without trailing qualifiers
    s2 = re.sub(r"\s*\(.*\)$", "", s)
    if s2 in alias:
        return alias[s2]
    # token containment: longest alias contained in string
    best = ""
    bl = 0
    for a, canon in alias.items():
        if len(a) > bl and re.search(r"(?:^|[^a-z])%s(?:$|[^a-z])" % re.escape(a), s):
            best, bl = canon, len(a)
    return best


# GICS industry names
def load_gics():
    inds, subs = [], []
    with open(os.path.join(SCHEMA, "GICS_Industry_Taxonomy.csv"),
              encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["Industry Name"] and r["Industry Name"] not in inds:
                inds.append(r["Industry Name"])
            if r["Sub-Industry Name"] and r["Sub-Industry Name"] not in subs:
                subs.append(r["Sub-Industry Name"])
    return inds, subs


INDUSTRY_MAP = {
    # dbpedia sectors
    "automotive industry": "Automobiles", "automobile": "Automobiles",
    "automotive": "Automobiles", "retail": "Broadline Retail",
    "financial services": "Financial Services", "finance": "Financial Services",
    "video game industry": "Entertainment", "telecommunication": "Diversified Telecommunication Services",
    "telecommunications": "Diversified Telecommunication Services",
    "software": "Software", "software & programming": "Software",
    "petroleum industry": "Oil Gas & Consumable Fuels",
    "aerospace": "Aerospace & Defense", "rail transport": "Ground Transportation",
    "railroads": "Ground Transportation", "railway": "Ground Transportation",
    "manufacturing": "Industrial Conglomerates", "restaurant": "Hotels Restaurants & Leisure",
    "restaurants": "Hotels Restaurants & Leisure", "alcoholic beverage": "Beverages",
    "beverages": "Beverages", "brewing": "Beverages", "health care": "Health Care Providers & Services",
    "healthcare": "Health Care Providers & Services", "transport": "Ground Transportation",
    "conglomerate (company)": "Industrial Conglomerates", "conglomerates": "Industrial Conglomerates",
    "publishing": "Media", "real estate": "Real Estate Management & Development",
    "fashion": "Textiles Apparel & Luxury Goods", "shipbuilding": "Machinery",
    "entertainment": "Entertainment", "bank": "Banks", "banks": "Banks",
    "banking": "Banks", "film": "Entertainment", "film industry": "Entertainment",
    "pornography": "Entertainment", "information technology": "IT Services",
    "internet": "Interactive Media & Services", "electricity": "Electric Utilities",
    "electric utility": "Electric Utilities", "electricity generation": "Electric Utilities",
    "mining": "Metals & Mining", "food": "Food Products", "firearm": "Aerospace & Defense",
    "mass media": "Media", "computer hardware": "Technology Hardware Storage & Peripherals",
    "music industry": "Entertainment", "music": "Entertainment",
    "construction": "Construction & Engineering", "freight transport": "Air Freight & Logistics",
    "logistics": "Air Freight & Logistics", "biotechnology": "Biotechnology",
    "biotechs": "Biotechnology", "electronics": "Electronic Equipment, Instruments & Components".replace(", ", " "),
    "insurance": "Insurance", "public transport": "Ground Transportation",
    "investment": "Capital Markets", "arms industry": "Aerospace & Defense",
    "engineering": "Construction & Engineering", "food processing": "Food Products",
    "drink": "Beverages", "semiconductor": "Semiconductors & Semiconductor Equipment",
    "semiconductors": "Semiconductors & Semiconductor Equipment",
    "energy": "Oil Gas & Consumable Fuels", "steel": "Metals & Mining",
    "iron & steel": "Metals & Mining", "technology": "IT Services",
    "watch": "Textiles Apparel & Luxury Goods", "confectionery": "Food Products",
    "aviation": "Passenger Airlines", "airline": "Passenger Airlines",
    "clothing": "Textiles Apparel & Luxury Goods", "apparel/accessories": "Textiles Apparel & Luxury Goods",
    "animation": "Entertainment", "consumer electronics": "Household Durables",
    "broadcasting": "Media", "broadcasting & cable": "Media",
    "agriculture": "Food Products", "advertising": "Media",
    "oil & gas operations": "Oil Gas & Consumable Fuels",
    "oil services & equipment": "Energy Equipment & Services",
    "major banks": "Banks", "regional banks": "Banks", "thrifts & mortgage finance": "Banks",
    "telecommunications services": "Diversified Telecommunication Services",
    "construction services": "Construction & Engineering",
    "construction materials": "Construction Materials",
    "diversified insurance": "Insurance", "insurance brokers": "Insurance",
    "life & health insurance": "Insurance", "property & casualty insurance": "Insurance",
    "food processing": "Food Products", "pharmaceuticals": "Pharmaceuticals",
    "electric utilities": "Electric Utilities", "investment services": "Capital Markets",
    "real estate": "Real Estate Management & Development",
    "diversified metals & mining": "Metals & Mining", "tobacco": "Tobacco",
    "air courier": "Air Freight & Logistics", "chemicals": "Chemicals",
    "diversified chemicals": "Chemicals", "specialized chemicals": "Chemicals",
    "consumer financial services": "Consumer Finance",
    "healthcare services": "Health Care Providers & Services",
    "managed health care": "Health Care Providers & Services",
    "medical equipment & supplies": "Health Care Equipment & Supplies",
    "precision healthcare equipment": "Health Care Equipment & Supplies",
    "drug retail": "Consumer Staples Distribution & Retail",
    "food retail": "Consumer Staples Distribution & Retail",
    "internet & catalog retail": "Broadline Retail",
    "department stores": "Broadline Retail", "discount stores": "Broadline Retail",
    "computer & electronics retail": "Specialty Retail",
    "apparel/footwear retail": "Specialty Retail",
    "home improvement retail": "Specialty Retail", "specialty stores": "Specialty Retail",
    "computer services": "IT Services", "natural gas utilities": "Gas Utilities",
    "diversified utilities": "Multi-Utilities", "paper & paper products": "Paper & Forest Products",
    "heavy equipment": "Machinery", "other industrial equipment": "Machinery",
    "other transportation": "Ground Transportation", "trucking": "Ground Transportation",
    "hotels & motels": "Hotels Restaurants & Leisure", "casinos & gaming": "Hotels Restaurants & Leisure",
    "recreational products": "Leisure Products", "household appliances": "Household Durables",
    "consumer electronics": "Household Durables", "furniture & fixtures": "Household Durables",
    "household/personal care": "Personal Care Products",
    "aluminum": "Metals & Mining", "environmental & waste": "Commercial Services & Supplies",
    "rental & leasing": "Commercial Services & Supplies", "security systems": "Commercial Services & Supplies",
    "business & personal services": "Commercial Services & Supplies",
    "business products & supplies": "Commercial Services & Supplies",
    "trading companies": "Trading Companies & Distributors",
    "containers & packaging": "Containers & Packaging",
    "communications equipment": "Communications Equipment",
    "computer storage devices": "Technology Hardware Storage & Peripherals",
    "printing & publishing": "Media", "air freight & logistics": "Air Freight & Logistics",
    "aerospace & defense": "Aerospace & Defense", "auto & truck manufacturers": "Automobiles",
    "auto & truck parts": "Automobile Components", "software": "Software",
}


def norm_industry(raw, inds):
    if not raw:
        return ""
    s = strip_accents(raw).strip()
    key = s.lower().replace(",", " ").replace("&", "& ").lower()
    key = re.sub(r"\s+", " ", key)
    key = key.replace(" & ", " & ").strip()
    if key in INDUSTRY_MAP:
        return INDUSTRY_MAP[key]
    k2 = re.sub(r"\s*\(.*?\)", "", s).strip().lower()
    if k2 in INDUSTRY_MAP:
        return INDUSTRY_MAP[k2]
    # token jaccard against GICS industry names
    toks = set(norm_name(s).split())
    best, bs = "", 0.0
    for cand in inds:
        ct = set(norm_name(cand).split())
        if not ct:
            continue
        sc = len(toks & ct) / max(1, len(toks | ct))
        if sc > bs:
            best, bs = cand, sc
    return best if bs >= 0.5 else ""


def norm_founded(raw):
    if not raw:
        return ""
    s = raw.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1700 <= y <= 2016 and 1 <= mo <= 12 and 1 <= d <= 31:
            return "%04d-%02d-%02d" % (y, mo, d)
        # out-of-range date: keep year only as Jan 1 if year plausible
        if 1700 <= y <= 2016:
            return "%04d-01-01" % y
        return ""
    m = re.match(r"^(\d{4})$", s)
    if m and 1700 <= int(m.group(1)) <= 2016:
        return s + "-01-01"
    return ""


def parse_money(raw):
    """Parse dbpedia monetary value; small numbers are in billions."""
    if not raw:
        return ""
    s = raw.strip().replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return ""
    if 0 < abs(v) < 1e6:
        v = v * 1e9
    if v < 0:
        return ""
    iv = int(round(v))
    if iv > 4_000_000_000_000:
        return ""
    return str(iv)


def parse_keypeople(raw):
    if not raw:
        return []
    s = raw.strip()
    out = []
    if s.startswith("["):
        try:
            lst = ast.literal_eval(s)
            if isinstance(lst, list):
                out = [str(x).strip() for x in lst if str(x).strip()]
        except (ValueError, SyntaxError):
            out = []
        if not out:
            out = [t.strip(" '\"") for t in s.strip("[]").split(",")]
    else:
        # comma outside name is rare; keep whole string
        out = [p.strip() for p in s.split(";") if p.strip()] or [s]
    return [p for p in out if p and p.lower() not in
            ("chief executive officer", "president", "chairman", "board of directors")]


STATE_PREFIX = {
    "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
    "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho",
    "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana",
    "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
    "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada",
    "New", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Tennessee",
    "Texas", "Utah", "Vermont", "Virginia", "Washington", "Ontario",
    "Quebec", "Alberta", "British", "Guangdong", "Anhui", "Hessen",
    "Bavaria", "Saxony", "Bengal", "Maharashtra", "Karnataka", "England",
    "Scotland", "Wales", "Northern", "Hiroshima", "Shizuoka", "Aichi",
    "Oklahoma", "Colorado", "Florida", "Georgia", "Michigan", "Virginia",
}


def norm_city(raw):
    if not raw:
        return ""
    s = raw.strip()
    # "City, State/Region" patterns from dbpedia: keep the first part
    if "," in s:
        s = s.split(",")[0].strip()
    # glued "StateCity" (e.g. 'UtahSalt Lake City'): drop known region prefix
    m = re.match(r"^([A-Z][a-z]+)([A-Z].*)$", s)
    if m and m.group(1) in STATE_PREFIX:
        s = m.group(2)
    s = re.sub(r"\s+\d{4,}$", "", s)
    return s[:128]


# ---------------------------------------------------------------- load
def load_sources():
    srcs = {}
    for name in ("dbpedia", "forbes", "fullcontact"):
        with open(os.path.join(DATA, name + ".csv"), encoding="utf-8") as f:
            srcs[name] = list(csv.DictReader(f))
    return srcs


def normalize(srcs):
    alias = load_countries()
    inds, _ = load_gics()
    out = {}
    for src, rows in srcs.items():
        recs = []
        for r in rows:
            rid = r["entity_uri"] if src == "dbpedia" else (
                r["forbes_url"] if src == "forbes" else r["Attribute_1"])
            rec = {a: "" for a in TARGET_ATTRS}
            if src == "dbpedia":
                rec["id"] = rid
                rec["name"] = re.sub(r"\([^)]*\)", "", r["org_name"]).strip()
                rec["founded"] = norm_founded(r["established"])
                rec["country"] = norm_country(r["nation"], alias)
                rec["city"] = norm_city(r["headquarters"])
                rec["industry"] = norm_industry(r["sector"], inds)
                rec["assets"] = parse_money(r["total_assets_val"])
                rec["revenue"] = parse_money(r["annual_income"])
                rec["keypeople"] = "|".join(parse_keypeople(r["keypeople_name"]))
            elif src == "forbes":
                rec["id"] = rid
                rec["name"] = r["company"].strip()
                rec["country"] = norm_country(r["region"], alias)
                rec["industry"] = norm_industry(r["business_segment"], inds)
                a = r["asset_value"].strip()
                rec["assets"] = str(int(float(a))) if a else ""
                s = r["sales_figure"].strip()
                rec["revenue"] = str(int(float(s))) if s else ""
            else:
                rec["id"] = rid
                rec["name"] = r["Attribute_2"].strip()
                rec["country"] = norm_country(r["Attribute_3"], alias)
                rec["city"] = r["Attribute_4"].strip()[:128]
                rec["keypeople"] = "|".join(parse_keypeople(r["Attribute_5"]))
                rec["founded"] = norm_founded(r["Attribute_6"])
            recs.append((rid, rec))
        out[src] = recs
    return out


def write_normalization(norm):
    for src, recs in norm.items():
        rows = [[rid] + [rec[a] for a in TARGET_ATTRS] for rid, rec in recs]
        write_csv(os.path.join(SUB, "normalization", src + ".csv"),
                  ["record_id"] + TARGET_ATTRS, rows)


# ---------------------------------------------------------------- blocking
STOP_BLOCK = {"bank", "banks", "group", "holding", "holdings", "international",
              "company", "co", "industries", "energy", "global", "partners",
              "enterprises", "solutions", "systems", "services", "world"}


def build_candidates(norm, max_block_df=120):
    # gather all records with source tag
    recs = []
    for src, rl in norm.items():
        for rid, rec in rl:
            recs.append((src, rid, rec))
    tok_index = defaultdict(set)
    rec_toks = {}
    for src, rid, rec in recs:
        toks = {t for t in norm_name(rec["name"]).split()
                if t not in STOP_BLOCK and len(t) > 2}
        rec_toks[rid] = toks
        for t in toks:
            tok_index[t].add(rid)
    df = {t: len(v) for t, v in tok_index.items()}
    rare_index = defaultdict(list)
    for t, rids in tok_index.items():
        if df[t] <= max_block_df:
            rare_index[t] = sorted(rids)
    pairs = set()
    for t, rids in rare_index.items():
        if len(rids) > 400:
            continue
        for i in range(len(rids)):
            a = rids[i]
            sa, ra, ca = None, None, None
            for j in range(i + 1, len(rids)):
                b = rids[j]
                pairs.add((a, b) if a < b else (b, a))
    # pairs sharing >=2 tokens regardless of df
    items = list(tok_index.items())
    big = [t for t in items if df[t[0]] > max_block_df]
    # bucket approach for common tokens: records sharing >=2 common tokens
    common_index = defaultdict(list)
    for t, rids in tok_index.items():
        if max_block_df < df[t] <= 3000:
            common_index[t] = sorted(rids)
    pair_count = defaultdict(int)
    for t, rids in common_index.items():
        if len(rids) > 2000:
            continue
        for i in range(len(rids)):
            for j in range(i + 1, len(rids)):
                a, b = rids[i], rids[j]
                k = (a, b) if a < b else (b, a)
                pair_count[k] += 1
    for (a, b), c in pair_count.items():
        if c >= 2:
            pairs.add((a, b))
    # filter: only cross-source pairs matter for correspondences
    rec_src = {rid: src for src, rid, rec in recs}
    cross = [p for p in pairs if rec_src[p[0]] != rec_src[p[1]]]
    write_csv(os.path.join(SUB, "blocking", "candidates.csv"),
              ["id1", "id2"], sorted(cross))
    return recs, rec_src, cross


# ---------------------------------------------------------------- matching
def name_sim(n1, n2):
    """Token-aware name similarity in [0,1]."""
    t1, t2 = n1.split(), n2.split()
    if not t1 or not t2:
        return 0.0
    s1, s2 = set(t1), set(t2)
    jac = len(s1 & s2) / len(s1 | s2)
    # symmetric best-token Jaro-Winkler alignment
    def side(a, b):
        if not a:
            return 0.0
        return sum(max((jaro_winkler(x, y) for y in b), default=0.0) for x in a) / len(a)
    tok = (side(t1, t2) + side(t2, t1)) / 2
    best = 0.6 * jac + 0.4 * tok
    # containment: 'itochu international' vs 'itochu' -> same company, but only
    # when the extra token is a generic descriptor
    extra_ok = {"international", "worldwide", "global", "usa", "us", "uk",
                "america", "americas", "europe", "asia", "pacific", "canada",
                "india", "china", "deutschland", "suisse", "italia", "france",
                "north", "south", "east", "west", "online", "com", "net"}
    if ((s1 < s2 and len(s2) - len(s1) == 1 and (s2 - s1) <= extra_ok) or
            (s2 < s1 and len(s1) - len(s2) == 1 and (s1 - s2) <= extra_ok)):
        best = max(best, 0.85)
    # whole-string jw helps single-token names with typos / transliteration
    if len(s1) == 1 and len(s2) == 1:
        best = max(best, jaro_winkler(n1, n2))
    return best


def score_pair(rec1, rec2):
    n1, n2 = norm_name(rec1["name"]), norm_name(rec2["name"])
    if not n1 or not n2:
        return 0.0
    nsim = name_sim(n1, n2)
    score = nsim
    c1, c2 = rec1["country"], rec2["country"]
    if c1 and c2:
        score += 0.06 if c1 == c2 else -0.18
    y1, y2 = rec1["founded"][:4], rec2["founded"][:4]
    if y1 and y2:
        if y1 == y2:
            score += 0.04
        else:
            score -= 0.20
    a1, a2 = rec1["assets"], rec2["assets"]
    if a1 and a2 and a1 != "0" and a2 != "0":
        f1, f2 = float(a1), float(a2)
        if max(f1, f2) / max(1, min(f1, f2)) > 5:
            score -= 0.10
    city1, city2 = norm_name(rec1["city"]), norm_name(rec2["city"])
    if city1 and city2 and jaro_winkler(city1, city2) > 0.92:
        score += 0.03
    return max(0.0, min(1.0, score))


def match(recs_by_id, rec_src_of, candidates):
    scored = []
    for a, b in candidates:
        s = score_pair(recs_by_id[a], recs_by_id[b])
        scored.append((a, b, round(s, 4)))
    scored.sort(key=lambda x: -x[2])
    THRESH = 0.76
    write_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
              ["id1", "id2", "score", "decision"],
              [(a, b, s, 1 if s >= THRESH else 0) for a, b, s in scored])
    # greedy clustering: accept an edge if it does not put two records of the
    # same source into one cluster (one entity per source record at most)
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    members = defaultdict(set)
    for rid in recs_by_id:
        find(rid)
        members[rid] = {rid}
    accepted = []
    for a, b, s in scored:
        if s < THRESH:
            break
        ra, rb = find(a), find(b)
        if ra == rb:
            continue
        ma, mb = members[ra], members[rb]
        # conflict if the two clusters contain records from the same source
        sa = {rec_src_of[r] for r in ma}
        sb = {rec_src_of[r] for r in mb}
        if sa & sb:
            continue
        newroot = ra
        parent[rb] = ra
        members[ra] = ma | mb
        del members[rb]
        accepted.append((a, b, s))
    write_csv(os.path.join(SUB, "correspondences.csv"),
              ["id1", "id2", "score"], accepted)
    return accepted


# ---------------------------------------------------------------- clustering
def clusters_of(records, accepted):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for src, rid, rec in records:
        find(rid)
    for a, b, s in accepted:
        union(a, b)
    cl = defaultdict(list)
    for src, rid, rec in records:
        cl[find(rid)].append((rid, src, rec))
    return list(cl.values())


# ---------------------------------------------------------------- fusion
PRIORITY = {
    "name": ["fullcontact", "forbes", "dbpedia"],
    "founded": ["fullcontact", "dbpedia", "forbes"],
    "country": ["fullcontact", "dbpedia", "forbes"],
    "city": ["fullcontact", "dbpedia", "forbes"],
    "industry": ["forbes", "dbpedia", "fullcontact"],
    "assets": ["forbes", "dbpedia", "fullcontact"],
    "revenue": ["forbes", "dbpedia", "fullcontact"],
    "keypeople": None,  # union
}


def fuse(cluster, cluster_id):
    by_src = {src: rec for rid, src, rec in cluster}
    recs = [rec for rid, src, rec in cluster]
    rid_of = {src: rid for rid, src, rec in cluster}
    fused = {}
    prov = []
    for attr in TARGET_ATTRS:
        if attr == "id":
            # stable id: shortest member record id
            rids = sorted(rid_of.values(), key=len)
            fused[attr] = rids[0]
            prov.append((attr, sorted(rid_of.values())))
            continue
        if attr == "keypeople":
            names = []
            seen = set()
            order = ["fullcontact", "dbpedia", "forbes"]
            for src in order:
                rec = by_src.get(src)
                if not rec or not rec[attr]:
                    continue
                for nm in rec[attr].split("|"):
                    k = nm.strip().lower()
                    if k and k not in seen:
                        seen.add(k)
                        names.append(nm.strip())
            fused[attr] = json.dumps(names, ensure_ascii=False) if names else ""
            prov.append((attr, sorted(rid_of.values())))
            continue
        for src in PRIORITY[attr]:
            rec = by_src.get(src)
            if rec and rec[attr]:
                fused[attr] = rec[attr]
                prov.append((attr, [rid_of[src]]))
                break
        else:
            fused[attr] = ""
            prov.append((attr, []))
    return fused, prov


def main():
    os.makedirs(SUB, exist_ok=True)
    srcs = load_sources()
    norm = normalize(srcs)
    write_sm_mapping()
    write_normalization(norm)

    recs, rec_src, candidates = build_candidates(norm)
    recs_by_id = {rid: rec for src, rid, rec in recs}
    accepted = match(recs_by_id, rec_src, candidates)
    clusters = clusters_of(recs, accepted)

    # membership + fusion
    mem_rows, fused_rows, prov_rows = [], [], []
    for i, cluster in enumerate(sorted(clusters, key=lambda c: -len(c))):
        cid = "e%05d" % (i + 1)
        fused, prov = fuse(cluster, cid)
        fused_rows.append([cid] + [fused[a] for a in TARGET_ATTRS])
        for rid, src, rec in cluster:
            mem_rows.append((rid, src, cid))
        for attr, rids in prov:
            if rids:
                prov_rows.append((cid, attr, "|".join(rids)))
    write_csv(os.path.join(SUB, "membership.csv"),
              ["record_id", "source", "cluster_id"], mem_rows)
    write_csv(os.path.join(SUB, "fused.csv"), ["_id"] + TARGET_ATTRS, fused_rows)
    write_csv(os.path.join(SUB, "fusion", "provenance.csv"),
              ["_id", "attribute", "record_ids"], prov_rows)

    # quick stats
    multi = sum(1 for r in fused_rows if len(r) > 1)
    sizes = defaultdict(int)
    for _, src, cid in mem_rows:
        sizes[cid] += 1
    dist = defaultdict(int)
    for v in sizes.values():
        dist[v] += 1
    print("clusters:", len(fused_rows), "size dist:", dict(sorted(dist.items())))
    print("accepted pairs:", len(accepted), "candidates:", len(candidates))


if __name__ == "__main__":
    main()
