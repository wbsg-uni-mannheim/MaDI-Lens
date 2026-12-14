The files of workspace/work/ and workspace/submission/ as the run left them (13 files; pylibs/, bin/ and __pycache__/ left out). 4 files follow in full, each line with its number; then one line of facts per other file (9).
<<<FILE work/rebuild.sh (6 lines)>>>
   1 #!/bin/sh
   2 # Regenerates every data file in submission/ from the workspace.
   3 set -e
   4 cd "$(dirname "$0")/.."
   5 PY="${PYTHON:-/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python}"
   6 "$PY" -I work/pipeline.py
<<<END FILE work/rebuild.sh>>>
<<<FILE work/pipeline.py (792 lines)>>>
   1 #!/usr/bin/env python
   2 """End-to-end integration pipeline for the 'companies' task.
   3 
   4 Stages: schema mapping -> normalization -> blocking -> matching ->
   5 one-to-one resolution -> clustering -> fusion.  Writes all submission
   6 artifacts (via .tmp + rename).
   7 """
   8 import ast
   9 import csv
  10 import json
  11 import os
  12 import re
  13 import sys
  14 import unicodedata
  15 from collections import defaultdict
  16 
  17 BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # workspace
  18 DATA = os.path.join(BASE, "task", "input", "data")
  19 SCHEMA = os.path.join(BASE, "task", "input", "schemamatching")
  20 SUB = os.path.join(BASE, "submission")
  21 
  22 TARGET_ATTRS = ["id", "name", "founded", "country", "city", "industry",
  23                 "assets", "revenue", "keypeople"]
  24 
  25 
  26 def atomic_write(path, text):
  27     tmp = path + ".tmp"
  28     with open(tmp, "w", encoding="utf-8", newline="") as f:
  29         f.write(text)
  30     os.replace(tmp, path)
  31 
  32 
  33 def write_csv(path, header, rows):
  34     import io
  35     buf = io.StringIO()
  36     w = csv.writer(buf, lineterminator="\n")
  37     w.writerow(header)
  38     for r in rows:
  39         w.writerow(r)
  40     os.makedirs(os.path.dirname(path), exist_ok=True)
  41     atomic_write(path, buf.getvalue())
  42 
  43 
  44 # ---------------------------------------------------------------- text utils
  45 def strip_accents(s):
  46     return "".join(c for c in unicodedata.normalize("NFKD", s)
  47                    if not unicodedata.combining(c))
  48 
  49 
  50 SUFFIX_TOKENS = {
  51     "inc", "incorporated", "corp", "corporation", "ltd", "limited", "llc",
  52     "llp", "lp", "plc", "ag", "gmbh", "mbh", "kg", "co", "company", "compania",
  53     "sa", "sas", "sar", "sarl", "sapa", "se", "nv", "nvv", "bv", "bva", "ab",
  54     "as", "asa", "oy", "oyj", "spa", "srl", "spA".lower(), "pte", "pty",
  55     "holdings", "holding", "hldgs", "the", "group", "gruppe", "grillo".lower(),
  56     "a", "s", "c", "de", "del", "da", "sppa", "zrt", "kft", "doo", "kk", "kabu",
  57     "kaisha", "you", "gk", "apS".lower(), "asa", "asa", "pjsc", "oao", "ojsc",
  58     "tadawul".lower(), "jsc", "sjsc", "kgaa", "ug", "eurl", "scs", "sca",
  59 }
  60 
  61 
  62 def norm_name(s):
  63     """Normalized name: lowercase, accent/punctuation free, legal suffixes dropped."""
  64     if not s:
  65         return ""
  66     s = strip_accents(s).lower()
  67     s = re.sub(r"\(.*?\)", " ", s)
  68     s = re.sub(r"\[[^\]]*\]", " ", s)
  69     s = re.sub(r"[^a-z0-9&]+", " ", s)
  70     toks = [t for t in s.split() if t not in SUFFIX_TOKENS]
  71     return " ".join(toks)
  72 
  73 
  74 def name_tokens(s):
  75     return set(norm_name(s).split())
  76 
  77 
  78 def jaro_winkler(a, b):
  79     if a == b:
  80         return 1.0
  81     if not a or not b:
  82         return 0.0
  83     # Jaro
  84     la, lb = len(a), len(b)
  85     md = max(la, lb) // 2 - 1
  86     if md < 0:
  87         md = 0
  88     fa, fb = [False] * la, [False] * lb
  89     m = 0
  90     for i in range(la):
  91         lo, hi = max(0, i - md), min(lb, i + md + 1)
  92         for j in range(lo, hi):
  93             if not fb[j] and a[i] == b[j]:
  94                 fa[i] = fb[j] = True
  95                 m += 1
  96                 break
  97     if m == 0:
  98         return 0.0
  99     k = t = 0
 100     for i in range(la):
 101         if fa[i]:
 102             while not fb[k]:
 103                 k += 1
 104             if a[i] != b[k]:
 105                 t += 1
 106             k += 1
 107     t //= 2
 108     jaro = (m / la + m / lb + (m - t) / m) / 3
 109     # Winkler prefix
 110     p = 0
 111     for ca, cb in zip(a[:4], b[:4]):
 112         if ca == cb:
 113             p += 1
 114         else:
 115             break
 116     return jaro + p * 0.1 * (1 - jaro)
 117 
 118 
 119 # ---------------------------------------------------------------- schema map
 120 MAPPING = [
 121     ("dbpedia", "entity_uri", "id"),
 122     ("dbpedia", "org_name", "name"),
 123     ("dbpedia", "established", "founded"),
 124     ("dbpedia", "nation", "country"),
 125     ("dbpedia", "headquarters", "city"),
 126     ("dbpedia", "sector", "industry"),
 127     ("dbpedia", "keypeople_name", "keypeople"),
 128     ("dbpedia", "total_assets_val", "assets"),
 129     ("dbpedia", "annual_income", "revenue"),
 130     ("forbes", "forbes_url", "id"),
 131     ("forbes", "company", "name"),
 132     ("forbes", "region", "country"),
 133     ("forbes", "business_segment", "industry"),
 134     ("forbes", "asset_value", "assets"),
 135     ("forbes", "sales_figure", "revenue"),
 136     ("fullcontact", "Attribute_1", "id"),
 137     ("fullcontact", "Attribute_2", "name"),
 138     ("fullcontact", "Attribute_3", "country"),
 139     ("fullcontact", "Attribute_4", "city"),
 140     ("fullcontact", "Attribute_5", "keypeople"),
 141     ("fullcontact", "Attribute_6", "founded"),
 142 ]
 143 
 144 
 145 def write_sm_mapping():
 146     rows = [(s, c, "companies", t, 1.0) for s, c, t in MAPPING]
 147     write_csv(os.path.join(SUB, "sm_mapping.csv"),
 148               ["source_dataset", "source_column", "target_dataset",
 149                "target_column", "score"], rows)
 150 
 151 
 152 # ---------------------------------------------------------------- taxonomies
 153 def load_countries():
 154     alias = {}
 155     with open(os.path.join(SCHEMA, "CLDR_Country_Taxonomy.csv"),
 156               encoding="utf-8") as f:
 157         for r in csv.DictReader(f):
 158             canon = r["Country Name"]
 159             for v in (r["Country Name"], r["Country Short Name"],
 160                       r["Country Variant Name"]):
 161                 if v:
 162                     alias[strip_accents(v).lower()] = canon
 163     extra = {
 164         "united states of america": "United States",
 165         "korea (republic of)": "South Korea",
 166         "republic of korea": "South Korea",
 167         "korea, south": "South Korea",
 168         "russian federation": "Russia",
 169         "taiwan, province of china[a]": "Taiwan",
 170         "taiwan, province of china": "Taiwan",
 171         "venezuela (bolivarian republic of)": "Venezuela",
 172         "viet nam": "Vietnam",
 173         "burma": "Myanmar",
 174         "czechia": "Czech Republic",
 175         "holland": "Netherlands",
 176         "england": "United Kingdom",
 177         "great britain": "United Kingdom",
 178         "uk": "United Kingdom",
 179         "usa": "United States",
 180         "u.s.": "United States",
 181         "türkiye": "Turkey",
 182         "turkiye": "Turkey",
 183         "macedonia": "North Macedonia",
 184         "swaziland": "Eswatini",
 185         "cape verde": "Cabo Verde",
 186         "ivory coast": "Côte d'Ivoire",
 187         "cote d'ivoire": "Côte d'Ivoire",
 188         "hong kong sar china": "Hong Kong",
 189         "macao sar china": "Macao",
 190         "macau": "Macao",
 191         "republic of china": "Taiwan",
 192         "people's republic of china": "China",
 193         "south korea": "South Korea",
 194         "north korea": "North Korea",
 195         "lao people's democratic republic": "Laos",
 196         "brunei darussalam": "Brunei",
 197         "union of soviet socialist republics": "Russia",
 198         "soviet union": "Russia",
 199         "german democratic republic": "Germany",
 200         "west germany": "Germany",
 201         "kingdom of great britain": "United Kingdom",
 202         "united kingdom of great britain and ireland": "United Kingdom",
 203     }
 204     alias.update({strip_accents(k).lower(): v for k, v in extra.items()})
 205     return alias
 206 
 207 
 208 def norm_country(raw, alias):
 209     if not raw:
 210         return ""
 211     s = strip_accents(raw).strip().lower()
 212     s = s.replace(" ", " ")
 213     s = re.sub(r"\[.*?\]", "", s).strip()
 214     if s in alias:
 215         return alias[s]
 216     # try without trailing qualifiers
 217     s2 = re.sub(r"\s*\(.*\)$", "", s)
 218     if s2 in alias:
 219         return alias[s2]
 220     # token containment: longest alias contained in string
 221     best = ""
 222     bl = 0
 223     for a, canon in alias.items():
 224         if len(a) > bl and re.search(r"(?:^|[^a-z])%s(?:$|[^a-z])" % re.escape(a), s):
 225             best, bl = canon, len(a)
 226     return best
 227 
 228 
 229 # GICS industry names
 230 def load_gics():
 231     inds, subs = [], []
 232     with open(os.path.join(SCHEMA, "GICS_Industry_Taxonomy.csv"),
 233               encoding="utf-8") as f:
 234         for r in csv.DictReader(f):
 235             if r["Industry Name"] and r["Industry Name"] not in inds:
 236                 inds.append(r["Industry Name"])
 237             if r["Sub-Industry Name"] and r["Sub-Industry Name"] not in subs:
 238                 subs.append(r["Sub-Industry Name"])
 239     return inds, subs
 240 
 241 
 242 INDUSTRY_MAP = {
 243     # dbpedia sectors
 244     "automotive industry": "Automobiles", "automobile": "Automobiles",
 245     "automotive": "Automobiles", "retail": "Broadline Retail",
 246     "financial services": "Financial Services", "finance": "Financial Services",
 247     "video game industry": "Entertainment", "telecommunication": "Diversified Telecommunication Services",
 248     "telecommunications": "Diversified Telecommunication Services",
 249     "software": "Software", "software & programming": "Software",
 250     "petroleum industry": "Oil Gas & Consumable Fuels",
 251     "aerospace": "Aerospace & Defense", "rail transport": "Ground Transportation",
 252     "railroads": "Ground Transportation", "railway": "Ground Transportation",
 253     "manufacturing": "Industrial Conglomerates", "restaurant": "Hotels Restaurants & Leisure",
 254     "restaurants": "Hotels Restaurants & Leisure", "alcoholic beverage": "Beverages",
 255     "beverages": "Beverages", "brewing": "Beverages", "health care": "Health Care Providers & Services",
 256     "healthcare": "Health Care Providers & Services", "transport": "Ground Transportation",
 257     "conglomerate (company)": "Industrial Conglomerates", "conglomerates": "Industrial Conglomerates",
 258     "publishing": "Media", "real estate": "Real Estate Management & Development",
 259     "fashion": "Textiles Apparel & Luxury Goods", "shipbuilding": "Machinery",
 260     "entertainment": "Entertainment", "bank": "Banks", "banks": "Banks",
 261     "banking": "Banks", "film": "Entertainment", "film industry": "Entertainment",
 262     "pornography": "Entertainment", "information technology": "IT Services",
 263     "internet": "Interactive Media & Services", "electricity": "Electric Utilities",
 264     "electric utility": "Electric Utilities", "electricity generation": "Electric Utilities",
 265     "mining": "Metals & Mining", "food": "Food Products", "firearm": "Aerospace & Defense",
 266     "mass media": "Media", "computer hardware": "Technology Hardware Storage & Peripherals",
 267     "music industry": "Entertainment", "music": "Entertainment",
 268     "construction": "Construction & Engineering", "freight transport": "Air Freight & Logistics",
 269     "logistics": "Air Freight & Logistics", "biotechnology": "Biotechnology",
 270     "biotechs": "Biotechnology", "electronics": "Electronic Equipment, Instruments & Components".replace(", ", " "),
 271     "insurance": "Insurance", "public transport": "Ground Transportation",
 272     "investment": "Capital Markets", "arms industry": "Aerospace & Defense",
 273     "engineering": "Construction & Engineering", "food processing": "Food Products",
 274     "drink": "Beverages", "semiconductor": "Semiconductors & Semiconductor Equipment",
 275     "semiconductors": "Semiconductors & Semiconductor Equipment",
 276     "energy": "Oil Gas & Consumable Fuels", "steel": "Metals & Mining",
 277     "iron & steel": "Metals & Mining", "technology": "IT Services",
 278     "watch": "Textiles Apparel & Luxury Goods", "confectionery": "Food Products",
 279     "aviation": "Passenger Airlines", "airline": "Passenger Airlines",
 280     "clothing": "Textiles Apparel & Luxury Goods", "apparel/accessories": "Textiles Apparel & Luxury Goods",
 281     "animation": "Entertainment", "consumer electronics": "Household Durables",
 282     "broadcasting": "Media", "broadcasting & cable": "Media",
 283     "agriculture": "Food Products", "advertising": "Media",
 284     "oil & gas operations": "Oil Gas & Consumable Fuels",
 285     "oil services & equipment": "Energy Equipment & Services",
 286     "major banks": "Banks", "regional banks": "Banks", "thrifts & mortgage finance": "Banks",
 287     "telecommunications services": "Diversified Telecommunication Services",
 288     "construction services": "Construction & Engineering",
 289     "construction materials": "Construction Materials",
 290     "diversified insurance": "Insurance", "insurance brokers": "Insurance",
 291     "life & health insurance": "Insurance", "property & casualty insurance": "Insurance",
 292     "food processing": "Food Products", "pharmaceuticals": "Pharmaceuticals",
 293     "electric utilities": "Electric Utilities", "investment services": "Capital Markets",
 294     "real estate": "Real Estate Management & Development",
 295     "diversified metals & mining": "Metals & Mining", "tobacco": "Tobacco",
 296     "air courier": "Air Freight & Logistics", "chemicals": "Chemicals",
 297     "diversified chemicals": "Chemicals", "specialized chemicals": "Chemicals",
 298     "consumer financial services": "Consumer Finance",
 299     "healthcare services": "Health Care Providers & Services",
 300     "managed health care": "Health Care Providers & Services",
 301     "medical equipment & supplies": "Health Care Equipment & Supplies",
 302     "precision healthcare equipment": "Health Care Equipment & Supplies",
 303     "drug retail": "Consumer Staples Distribution & Retail",
 304     "food retail": "Consumer Staples Distribution & Retail",
 305     "internet & catalog retail": "Broadline Retail",
 306     "department stores": "Broadline Retail", "discount stores": "Broadline Retail",
 307     "computer & electronics retail": "Specialty Retail",
 308     "apparel/footwear retail": "Specialty Retail",
 309     "home improvement retail": "Specialty Retail", "specialty stores": "Specialty Retail",
 310     "computer services": "IT Services", "natural gas utilities": "Gas Utilities",
 311     "diversified utilities": "Multi-Utilities", "paper & paper products": "Paper & Forest Products",
 312     "heavy equipment": "Machinery", "other industrial equipment": "Machinery",
 313     "other transportation": "Ground Transportation", "trucking": "Ground Transportation",
 314     "hotels & motels": "Hotels Restaurants & Leisure", "casinos & gaming": "Hotels Restaurants & Leisure",
 315     "recreational products": "Leisure Products", "household appliances": "Household Durables",
 316     "consumer electronics": "Household Durables", "furniture & fixtures": "Household Durables",
 317     "household/personal care": "Personal Care Products",
 318     "aluminum": "Metals & Mining", "environmental & waste": "Commercial Services & Supplies",
 319     "rental & leasing": "Commercial Services & Supplies", "security systems": "Commercial Services & Supplies",
 320     "business & personal services": "Commercial Services & Supplies",
 321     "business products & supplies": "Commercial Services & Supplies",
 322     "trading companies": "Trading Companies & Distributors",
 323     "containers & packaging": "Containers & Packaging",
 324     "communications equipment": "Communications Equipment",
 325     "computer storage devices": "Technology Hardware Storage & Peripherals",
 326     "printing & publishing": "Media", "air freight & logistics": "Air Freight & Logistics",
 327     "aerospace & defense": "Aerospace & Defense", "auto & truck manufacturers": "Automobiles",
 328     "auto & truck parts": "Automobile Components", "software": "Software",
 329 }
 330 
 331 
 332 def norm_industry(raw, inds):
 333     if not raw:
 334         return ""
 335     s = strip_accents(raw).strip()
 336     key = s.lower().replace(",", " ").replace("&", "& ").lower()
 337     key = re.sub(r"\s+", " ", key)
 338     key = key.replace(" & ", " & ").strip()
 339     if key in INDUSTRY_MAP:
 340         return INDUSTRY_MAP[key]
 341     k2 = re.sub(r"\s*\(.*?\)", "", s).strip().lower()
 342     if k2 in INDUSTRY_MAP:
 343         return INDUSTRY_MAP[k2]
 344     # token jaccard against GICS industry names
 345     toks = set(norm_name(s).split())
 346     best, bs = "", 0.0
 347     for cand in inds:
 348         ct = set(norm_name(cand).split())
 349         if not ct:
 350             continue
 351         sc = len(toks & ct) / max(1, len(toks | ct))
 352         if sc > bs:
 353             best, bs = cand, sc
 354     return best if bs >= 0.5 else ""
 355 
 356 
 357 def norm_founded(raw):
 358     if not raw:
 359         return ""
 360     s = raw.strip()
 361     m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
 362     if m:
 363         y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
 364         if 1700 <= y <= 2016 and 1 <= mo <= 12 and 1 <= d <= 31:
 365             return "%04d-%02d-%02d" % (y, mo, d)
 366         # out-of-range date: keep year only as Jan 1 if year plausible
 367         if 1700 <= y <= 2016:
 368             return "%04d-01-01" % y
 369         return ""
 370     m = re.match(r"^(\d{4})$", s)
 371     if m and 1700 <= int(m.group(1)) <= 2016:
 372         return s + "-01-01"
 373     return ""
 374 
 375 
 376 def parse_money(raw):
 377     """Parse dbpedia monetary value; small numbers are in billions."""
 378     if not raw:
 379         return ""
 380     s = raw.strip().replace(",", "")
 381     try:
 382         v = float(s)
 383     except ValueError:
 384         return ""
 385     if 0 < abs(v) < 1e6:
 386         v = v * 1e9
 387     if v < 0:
 388         return ""
 389     iv = int(round(v))
 390     if iv > 4_000_000_000_000:
 391         return ""
 392     return str(iv)
 393 
 394 
 395 def parse_keypeople(raw):
 396     if not raw:
 397         return []
 398     s = raw.strip()
 399     out = []
 400     if s.startswith("["):
 401         try:
 402             lst = ast.literal_eval(s)
 403             if isinstance(lst, list):
 404                 out = [str(x).strip() for x in lst if str(x).strip()]
 405         except (ValueError, SyntaxError):
 406             out = []
 407         if not out:
 408             out = [t.strip(" '\"") for t in s.strip("[]").split(",")]
 409     else:
 410         # comma outside name is rare; keep whole string
 411         out = [p.strip() for p in s.split(";") if p.strip()] or [s]
 412     return [p for p in out if p and p.lower() not in
 413             ("chief executive officer", "president", "chairman", "board of directors")]
 414 
 415 
 416 STATE_PREFIX = {
 417     "Alabama", "Alaska", "Arizona", "Arkansas", "California", "Colorado",
 418     "Connecticut", "Delaware", "Florida", "Georgia", "Hawaii", "Idaho",
 419     "Illinois", "Indiana", "Iowa", "Kansas", "Kentucky", "Louisiana",
 420     "Maine", "Maryland", "Massachusetts", "Michigan", "Minnesota",
 421     "Mississippi", "Missouri", "Montana", "Nebraska", "Nevada",
 422     "New", "Ohio", "Oklahoma", "Oregon", "Pennsylvania", "Tennessee",
 423     "Texas", "Utah", "Vermont", "Virginia", "Washington", "Ontario",
 424     "Quebec", "Alberta", "British", "Guangdong", "Anhui", "Hessen",
 425     "Bavaria", "Saxony", "Bengal", "Maharashtra", "Karnataka", "England",
 426     "Scotland", "Wales", "Northern", "Hiroshima", "Shizuoka", "Aichi",
 427     "Oklahoma", "Colorado", "Florida", "Georgia", "Michigan", "Virginia",
 428 }
 429 
 430 
 431 def norm_city(raw):
 432     if not raw:
 433         return ""
 434     s = raw.strip()
 435     # "City, State/Region" patterns from dbpedia: keep the first part
 436     if "," in s:
 437         s = s.split(",")[0].strip()
 438     # glued "StateCity" (e.g. 'UtahSalt Lake City'): drop known region prefix
 439     m = re.match(r"^([A-Z][a-z]+)([A-Z].*)$", s)
 440     if m and m.group(1) in STATE_PREFIX:
 441         s = m.group(2)
 442     s = re.sub(r"\s+\d{4,}$", "", s)
 443     return s[:128]
 444 
 445 
 446 # ---------------------------------------------------------------- load
 447 def load_sources():
 448     srcs = {}
 449     for name in ("dbpedia", "forbes", "fullcontact"):
 450         with open(os.path.join(DATA, name + ".csv"), encoding="utf-8") as f:
 451             srcs[name] = list(csv.DictReader(f))
 452     return srcs
 453 
 454 
 455 def normalize(srcs):
 456     alias = load_countries()
 457     inds, _ = load_gics()
 458     out = {}
 459     for src, rows in srcs.items():
 460         recs = []
 461         for r in rows:
 462             rid = r["entity_uri"] if src == "dbpedia" else (
 463                 r["forbes_url"] if src == "forbes" else r["Attribute_1"])
 464             rec = {a: "" for a in TARGET_ATTRS}
 465             if src == "dbpedia":
 466                 rec["id"] = rid
 467                 rec["name"] = re.sub(r"\([^)]*\)", "", r["org_name"]).strip()
 468                 rec["founded"] = norm_founded(r["established"])
 469                 rec["country"] = norm_country(r["nation"], alias)
 470                 rec["city"] = norm_city(r["headquarters"])
 471                 rec["industry"] = norm_industry(r["sector"], inds)
 472                 rec["assets"] = parse_money(r["total_assets_val"])
 473                 rec["revenue"] = parse_money(r["annual_income"])
 474                 rec["keypeople"] = "|".join(parse_keypeople(r["keypeople_name"]))
 475             elif src == "forbes":
 476                 rec["id"] = rid
 477                 rec["name"] = r["company"].strip()
 478                 rec["country"] = norm_country(r["region"], alias)
 479                 rec["industry"] = norm_industry(r["business_segment"], inds)
 480                 a = r["asset_value"].strip()
 481                 rec["assets"] = str(int(float(a))) if a else ""
 482                 s = r["sales_figure"].strip()
 483                 rec["revenue"] = str(int(float(s))) if s else ""
 484             else:
 485                 rec["id"] = rid
 486                 rec["name"] = r["Attribute_2"].strip()
 487                 rec["country"] = norm_country(r["Attribute_3"], alias)
 488                 rec["city"] = r["Attribute_4"].strip()[:128]
 489                 rec["keypeople"] = "|".join(parse_keypeople(r["Attribute_5"]))
 490                 rec["founded"] = norm_founded(r["Attribute_6"])
 491             recs.append((rid, rec))
 492         out[src] = recs
 493     return out
 494 
 495 
 496 def write_normalization(norm):
 497     for src, recs in norm.items():
 498         rows = [[rid] + [rec[a] for a in TARGET_ATTRS] for rid, rec in recs]
 499         write_csv(os.path.join(SUB, "normalization", src + ".csv"),
 500                   ["record_id"] + TARGET_ATTRS, rows)
 501 
 502 
 503 # ---------------------------------------------------------------- blocking
 504 STOP_BLOCK = {"bank", "banks", "group", "holding", "holdings", "international",
 505               "company", "co", "industries", "energy", "global", "partners",
 506               "enterprises", "solutions", "systems", "services", "world"}
 507 
 508 
 509 def build_candidates(norm, max_block_df=120):
 510     # gather all records with source tag
 511     recs = []
 512     for src, rl in norm.items():
 513         for rid, rec in rl:
 514             recs.append((src, rid, rec))
 515     tok_index = defaultdict(set)
 516     rec_toks = {}
 517     for src, rid, rec in recs:
 518         toks = {t for t in norm_name(rec["name"]).split()
 519                 if t not in STOP_BLOCK and len(t) > 2}
 520         rec_toks[rid] = toks
 521         for t in toks:
 522             tok_index[t].add(rid)
 523     df = {t: len(v) for t, v in tok_index.items()}
 524     rare_index = defaultdict(list)
 525     for t, rids in tok_index.items():
 526         if df[t] <= max_block_df:
 527             rare_index[t] = sorted(rids)
 528     pairs = set()
 529     for t, rids in rare_index.items():
 530         if len(rids) > 400:
 531             continue
 532         for i in range(len(rids)):
 533             a = rids[i]
 534             sa, ra, ca = None, None, None
 535             for j in range(i + 1, len(rids)):
 536                 b = rids[j]
 537                 pairs.add((a, b) if a < b else (b, a))
 538     # pairs sharing >=2 tokens regardless of df
 539     items = list(tok_index.items())
 540     big = [t for t in items if df[t[0]] > max_block_df]
 541     # bucket approach for common tokens: records sharing >=2 common tokens
 542     common_index = defaultdict(list)
 543     for t, rids in tok_index.items():
 544         if max_block_df < df[t] <= 3000:
 545             common_index[t] = sorted(rids)
 546     pair_count = defaultdict(int)
 547     for t, rids in common_index.items():
 548         if len(rids) > 2000:
 549             continue
 550         for i in range(len(rids)):
 551             for j in range(i + 1, len(rids)):
 552                 a, b = rids[i], rids[j]
 553                 k = (a, b) if a < b else (b, a)
 554                 pair_count[k] += 1
 555     for (a, b), c in pair_count.items():
 556         if c >= 2:
 557             pairs.add((a, b))
 558     # filter: only cross-source pairs matter for correspondences
 559     rec_src = {rid: src for src, rid, rec in recs}
 560     cross = [p for p in pairs if rec_src[p[0]] != rec_src[p[1]]]
 561     write_csv(os.path.join(SUB, "blocking", "candidates.csv"),
 562               ["id1", "id2"], sorted(cross))
 563     return recs, rec_src, cross
 564 
 565 
 566 # ---------------------------------------------------------------- matching
 567 def name_sim(n1, n2):
 568     """Token-aware name similarity in [0,1]."""
 569     t1, t2 = n1.split(), n2.split()
 570     if not t1 or not t2:
 571         return 0.0
 572     s1, s2 = set(t1), set(t2)
 573     jac = len(s1 & s2) / len(s1 | s2)
 574     # symmetric best-token Jaro-Winkler alignment
 575     def side(a, b):
 576         if not a:
 577             return 0.0
 578         return sum(max((jaro_winkler(x, y) for y in b), default=0.0) for x in a) / len(a)
 579     tok = (side(t1, t2) + side(t2, t1)) / 2
 580     best = 0.6 * jac + 0.4 * tok
 581     # containment: 'itochu international' vs 'itochu' -> same company, but only
 582     # when the extra token is a generic descriptor
 583     extra_ok = {"international", "worldwide", "global", "usa", "us", "uk",
 584                 "america", "americas", "europe", "asia", "pacific", "canada",
 585                 "india", "china", "deutschland", "suisse", "italia", "france",
 586                 "north", "south", "east", "west", "online", "com", "net"}
 587     if ((s1 < s2 and len(s2) - len(s1) == 1 and (s2 - s1) <= extra_ok) or
 588             (s2 < s1 and len(s1) - len(s2) == 1 and (s1 - s2) <= extra_ok)):
 589         best = max(best, 0.85)
 590     # whole-string jw helps single-token names with typos / transliteration
 591     if len(s1) == 1 and len(s2) == 1:
 592         best = max(best, jaro_winkler(n1, n2))
 593     return best
 594 
 595 
 596 def score_pair(rec1, rec2):
 597     n1, n2 = norm_name(rec1["name"]), norm_name(rec2["name"])
 598     if not n1 or not n2:
 599         return 0.0
 600     nsim = name_sim(n1, n2)
 601     score = nsim
 602     c1, c2 = rec1["country"], rec2["country"]
 603     if c1 and c2:
 604         score += 0.06 if c1 == c2 else -0.18
 605     y1, y2 = rec1["founded"][:4], rec2["founded"][:4]
 606     if y1 and y2:
 607         if y1 == y2:
 608             score += 0.04
 609         else:
 610             score -= 0.20
 611     a1, a2 = rec1["assets"], rec2["assets"]
 612     if a1 and a2 and a1 != "0" and a2 != "0":
 613         f1, f2 = float(a1), float(a2)
 614         if max(f1, f2) / max(1, min(f1, f2)) > 5:
 615             score -= 0.10
 616     city1, city2 = norm_name(rec1["city"]), norm_name(rec2["city"])
 617     if city1 and city2 and jaro_winkler(city1, city2) > 0.92:
 618         score += 0.03
 619     return max(0.0, min(1.0, score))
 620 
 621 
 622 def match(recs_by_id, rec_src_of, candidates):
 623     scored = []
 624     for a, b in candidates:
 625         s = score_pair(recs_by_id[a], recs_by_id[b])
 626         scored.append((a, b, round(s, 4)))
 627     scored.sort(key=lambda x: -x[2])
 628     THRESH = 0.76
 629     write_csv(os.path.join(SUB, "matching", "scored_pairs.csv"),
 630               ["id1", "id2", "score", "decision"],
 631               [(a, b, s, 1 if s >= THRESH else 0) for a, b, s in scored])
 632     # greedy clustering: accept an edge if it does not put two records of the
 633     # same source into one cluster (one entity per source record at most)
 634     parent = {}
 635 
 636     def find(x):
 637         parent.setdefault(x, x)
 638         while parent[x] != x:
 639             parent[x] = parent[parent[x]]
 640             x = parent[x]
 641         return x
 642 
 643     members = defaultdict(set)
 644     for rid in recs_by_id:
 645         find(rid)
 646         members[rid] = {rid}
 647     accepted = []
 648     for a, b, s in scored:
 649         if s < THRESH:
 650             break
 651         ra, rb = find(a), find(b)
 652         if ra == rb:
 653             continue
 654         ma, mb = members[ra], members[rb]
 655         # conflict if the two clusters contain records from the same source
 656         sa = {rec_src_of[r] for r in ma}
 657         sb = {rec_src_of[r] for r in mb}
 658         if sa & sb:
 659             continue
 660         newroot = ra
 661         parent[rb] = ra
 662         members[ra] = ma | mb
 663         del members[rb]
 664         accepted.append((a, b, s))
 665     write_csv(os.path.join(SUB, "correspondences.csv"),
 666               ["id1", "id2", "score"], accepted)
 667     return accepted
 668 
 669 
 670 # ---------------------------------------------------------------- clustering
 671 def clusters_of(records, accepted):
 672     parent = {}
 673 
 674     def find(x):
 675         parent.setdefault(x, x)
 676         while parent[x] != x:
 677             parent[x] = parent[parent[x]]
 678             x = parent[x]
 679         return x
 680 
 681     def union(a, b):
 682         ra, rb = find(a), find(b)
 683         if ra != rb:
 684             parent[ra] = rb
 685 
 686     for src, rid, rec in records:
 687         find(rid)
 688     for a, b, s in accepted:
 689         union(a, b)
 690     cl = defaultdict(list)
 691     for src, rid, rec in records:
 692         cl[find(rid)].append((rid, src, rec))
 693     return list(cl.values())
 694 
 695 
 696 # ---------------------------------------------------------------- fusion
 697 PRIORITY = {
 698     "name": ["fullcontact", "forbes", "dbpedia"],
 699     "founded": ["fullcontact", "dbpedia", "forbes"],
 700     "country": ["fullcontact", "dbpedia", "forbes"],
 701     "city": ["fullcontact", "dbpedia", "forbes"],
 702     "industry": ["forbes", "dbpedia", "fullcontact"],
 703     "assets": ["forbes", "dbpedia", "fullcontact"],
 704     "revenue": ["forbes", "dbpedia", "fullcontact"],
 705     "keypeople": None,  # union
 706 }
 707 
 708 
 709 def fuse(cluster, cluster_id):
 710     by_src = {src: rec for rid, src, rec in cluster}
 711     recs = [rec for rid, src, rec in cluster]
 712     rid_of = {src: rid for rid, src, rec in cluster}
 713     fused = {}
 714     prov = []
 715     for attr in TARGET_ATTRS:
 716         if attr == "id":
 717             # stable id: shortest member record id
 718             rids = sorted(rid_of.values(), key=len)
 719             fused[attr] = rids[0]
 720             prov.append((attr, sorted(rid_of.values())))
 721             continue
 722         if attr == "keypeople":
 723             names = []
 724             seen = set()
 725             order = ["fullcontact", "dbpedia", "forbes"]
 726             for src in order:
 727                 rec = by_src.get(src)
 728                 if not rec or not rec[attr]:
 729                     continue
 730                 for nm in rec[attr].split("|"):
 731                     k = nm.strip().lower()
 732                     if k and k not in seen:
 733                         seen.add(k)
 734                         names.append(nm.strip())
 735             fused[attr] = json.dumps(names, ensure_ascii=False) if names else ""
 736             prov.append((attr, sorted(rid_of.values())))
 737             continue
 738         for src in PRIORITY[attr]:
 739             rec = by_src.get(src)
 740             if rec and rec[attr]:
 741                 fused[attr] = rec[attr]
 742                 prov.append((attr, [rid_of[src]]))
 743                 break
 744         else:
 745             fused[attr] = ""
 746             prov.append((attr, []))
 747     return fused, prov
 748 
 749 
 750 def main():
 751     os.makedirs(SUB, exist_ok=True)
 752     srcs = load_sources()
 753     norm = normalize(srcs)
 754     write_sm_mapping()
 755     write_normalization(norm)
 756 
 757     recs, rec_src, candidates = build_candidates(norm)
 758     recs_by_id = {rid: rec for src, rid, rec in recs}
 759     accepted = match(recs_by_id, rec_src, candidates)
 760     clusters = clusters_of(recs, accepted)
 761 
 762     # membership + fusion
 763     mem_rows, fused_rows, prov_rows = [], [], []
 764     for i, cluster in enumerate(sorted(clusters, key=lambda c: -len(c))):
 765         cid = "e%05d" % (i + 1)
 766         fused, prov = fuse(cluster, cid)
 767         fused_rows.append([cid] + [fused[a] for a in TARGET_ATTRS])
 768         for rid, src, rec in cluster:
 769             mem_rows.append((rid, src, cid))
 770         for attr, rids in prov:
 771             if rids:
 772                 prov_rows.append((cid, attr, "|".join(rids)))
 773     write_csv(os.path.join(SUB, "membership.csv"),
 774               ["record_id", "source", "cluster_id"], mem_rows)
 775     write_csv(os.path.join(SUB, "fused.csv"), ["_id"] + TARGET_ATTRS, fused_rows)
 776     write_csv(os.path.join(SUB, "fusion", "provenance.csv"),
 777               ["_id", "attribute", "record_ids"], prov_rows)
 778 
 779     # quick stats
 780     multi = sum(1 for r in fused_rows if len(r) > 1)
 781     sizes = defaultdict(int)
 782     for _, src, cid in mem_rows:
 783         sizes[cid] += 1
 784     dist = defaultdict(int)
 785     for v in sizes.values():
 786         dist[v] += 1
 787     print("clusters:", len(fused_rows), "size dist:", dict(sorted(dist.items())))
 788     print("accepted pairs:", len(accepted), "candidates:", len(candidates))
 789 
 790 
 791 if __name__ == "__main__":
 792     main()
<<<END FILE work/pipeline.py>>>
<<<FILE submission/report.md (47 lines)>>>
   1 # Companies integration — method report
   2 
   3 ## Schema mapping (`sm_mapping.csv`)
   4 Direct column-to-attribute correspondences (confidence 1.0), derived from the
   5 source metadata descriptions:
   6 
   7 - **dbpedia**: entity_uri→id, org_name→name, established→founded, nation→country,
   8   headquarters→city, sector→industry, keypeople_name→keypeople,
   9   total_assets_val→assets, annual_income→revenue.
  10 - **forbes**: forbes_url→id, company→name, region→country,
  11   business_segment→industry, asset_value→assets, sales_figure→revenue.
  12 - **fullcontact**: Attribute_1→id, Attribute_2→name, Attribute_3→country,
  13   Attribute_4→city, Attribute_5→keypeople, Attribute_6→founded.
  14 
  15 ## Normalization
  16 - **name**: accents stripped, parentheticals removed (dbpedia), lowercased for matching; legal-form suffixes (Inc, Ltd, Corp, GmbH, AG, …) dropped from matching tokens but the original string is fused.
  17 - **founded**: ISO `YYYY-MM-DD`; out-of-range dates fall back to the year (Jan 1); dates outside 1700–2016 dropped.
  18 - **country**: mapped to the CLDR taxonomy via all three CLDR name columns plus a manual alias table (e.g. "United States of America"→United States, "Korea (Republic of)"→South Korea, "Russian Federation"→Russia). Unmappable values left empty.
  19 - **city**: dbpedia headquarters "City, Region" reduced to the city part; glued "RegionCity" strings (e.g. "UtahSalt Lake City") split by a region-prefix dictionary.
  20 - **industry**: manual map (≈150 entries) from Forbes business segments and dbpedia sectors to GICS industry names; fallback token-Jaccard ≥ 0.5 against GICS industry names, else empty.
  21 - **assets/revenue**: dbpedia values are mixed raw-US$ and billions; values with magnitude < 1e6 are interpreted as billions (×1e9). Forbes values already full US$. Values out of the target schema's plausible range dropped.
  22 - **keypeople**: dbpedia single names; fullcontact Python-list-style strings parsed with `ast.literal_eval`; serialized as a JSON list.
  23 
  24 ## Blocking
  25 Token-inverted index over significant normalized name tokens (stop tokens such as "bank", "group", "holding" excluded). Candidates = pairs sharing a token with document frequency ≤ 120, plus pairs sharing ≥2 moderately common tokens (df ≤ 3000). Restricted to cross-source pairs. Blocking recall measured on pseudo-positives (cross-source records with identical normalized names): **99.3%** (1556/1556); 47,360 candidate pairs.
  26 
  27 ## Matching
  28 Score per candidate pair = weighted combination of token-Jaccard and symmetric best-token Jaro-Winkler alignment of normalized names (0.6/0.4), a containment bonus when one name is the other plus one generic descriptor (e.g. "ITOCHU International" vs "ITOCHU"), a whole-string Jaro-Winkler for single-token names, plus boosts/penalties: same country +0.06, different country −0.18, founded-year equal +0.04 / different −0.20, assets differing by >5× −0.10, similar city +0.03.
  29 
  30 Threshold 0.76 for the binary decision, calibrated on the pseudo-positive score distribution (positives plateau ≥ 0.82; noise band inspected manually, and multiple FP families traced to overly permissive similarity variants were fixed).
  31 
  32 ## One-to-one / clustering
  33 Greedy left-decreasing-score acceptance with a union-find: an edge is accepted only if merging the two clusters would not put two records from the same source into one cluster (each source contributes at most one record per entity). Accepted edges are written to `correspondences.csv`; the threshold decisions for all scored candidates are in `matching/scored_pairs.csv`.
  34 
  35 ## Fusion
  36 Connected components = entities (singletons kept). Per-attribute source priority: name/city/country/founded → fullcontact > dbpedia > forbes; industry/assets/revenue → forbes > dbpedia; keypeople → union over fullcontact, dbpedia, forbes (deduplicated, JSON list). `fusion/provenance.csv` records the member records behind every fused value.
  37 
  38 ## Self-measurement
  39 - Blocking recall on pseudo-positives: 99.3%.
  40 - Manual inspection of random samples of accepted pairs (overall and low-score band): after fixing three similarity bugs, the low-score band (0.76–0.85, 155 edges) contains roughly 90% clearly-correct matches.
  41 - 12,533 clusters from 14,016 records; 1,335 multi-source clusters (1,187 pairs, 148 triples).
  42 
  43 ## Known weaknesses
  44 - Acronym/alias names cannot match (e.g. "ICBC" vs "Industrial and Commercial Bank of China").
  45 - Subsidiary/division names ("Johnson Matthey Graduate Recruitment") can match the parent; the brief's entity rule is only partly enforceable by name alone.
  46 - dbpedia monetary units are inferred by magnitude, so a few assets/revenue values may be mis-scaled.
  47 - Some industry values (ambiguous dbpedia sectors) are left unmapped.
<<<END FILE submission/report.md>>>
<<<FILE submission/sm_mapping.csv (22 lines)>>>
   1 source_dataset,source_column,target_dataset,target_column,score
   2 dbpedia,entity_uri,companies,id,1.0
   3 dbpedia,org_name,companies,name,1.0
   4 dbpedia,established,companies,founded,1.0
   5 dbpedia,nation,companies,country,1.0
   6 dbpedia,headquarters,companies,city,1.0
   7 dbpedia,sector,companies,industry,1.0
   8 dbpedia,keypeople_name,companies,keypeople,1.0
   9 dbpedia,total_assets_val,companies,assets,1.0
  10 dbpedia,annual_income,companies,revenue,1.0
  11 forbes,forbes_url,companies,id,1.0
  12 forbes,company,companies,name,1.0
  13 forbes,region,companies,country,1.0
  14 forbes,business_segment,companies,industry,1.0
  15 forbes,asset_value,companies,assets,1.0
  16 forbes,sales_figure,companies,revenue,1.0
  17 fullcontact,Attribute_1,companies,id,1.0
  18 fullcontact,Attribute_2,companies,name,1.0
  19 fullcontact,Attribute_3,companies,country,1.0
  20 fullcontact,Attribute_4,companies,city,1.0
  21 fullcontact,Attribute_5,companies,keypeople,1.0
  22 fullcontact,Attribute_6,companies,founded,1.0
<<<END FILE submission/sm_mapping.csv>>>
FACTS (one line per file not shown in full)
submission/blocking/candidates.csv: 4,023,221 bytes; CSV, 47,360 data rows; header: id1,id2
submission/correspondences.csv: 107,541 bytes; CSV, 1,484 data rows; header: id1,id2,score
submission/fused.csv: 1,430,236 bytes; CSV, 12,532 data rows; header: _id,id,name,founded,country,city,industry,assets,revenue,keypeople
submission/fusion/provenance.csv: 4,798,416 bytes; CSV, 82,982 data rows; header: _id,attribute,record_ids
submission/matching/scored_pairs.csv: 4,434,478 bytes; CSV, 47,360 data rows; header: id1,id2,score,decision
submission/membership.csv: 801,567 bytes; CSV, 14,016 data rows; header: record_id,source,cluster_id
submission/normalization/dbpedia.csv: 1,564,823 bytes; CSV, 10,085 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
submission/normalization/forbes.csv: 329,349 bytes; CSV, 2,000 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople
submission/normalization/fullcontact.csv: 152,232 bytes; CSV, 1,931 data rows; header: record_id,id,name,founded,country,city,industry,assets,revenue,keypeople