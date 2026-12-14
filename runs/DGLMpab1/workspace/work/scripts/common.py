"""Shared helpers for the papers integration pipeline."""
import html
import json, re, os, sys, unicodedata

WS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = os.path.join(WS, "task", "input", "data")
SUB = os.path.join(WS, "submission")
CACHE = os.path.join(WS, "work", "cache")

TARGET_ATTRS = ["type", "title", "authors", "publication_year", "journal",
                "volume", "issue", "first_page", "last_page",
                "referenced_works_count", "cited_by_count"]

TYPE_ENUM = {"article", "inproceedings", "incollection", "posted-content",
             "review", "editorial", "letter", "preprint", "erratum",
             "book-chapter", "paratext"}

# ---- type normalisation -------------------------------------------------
CR_TYPE = {
    "journal-article": "article", "article": "article",
    "proceedings-article": "inproceedings", "inproceedings": "inproceedings",
    "book-chapter": "book-chapter", "posted-content": "posted-content",
    "preprint": "preprint", "review-article": "review", "review": "review",
    "letter": "letter", "erratum": "erratum", "editorial": "editorial",
    "paratext": "paratext", "report-component": "article",
    "journal-issue": "paratext", "component": "article",
}

def norm_type(source, v):
    if not v:
        return ""
    v = v.strip().lower()
    if source == "dblp":
        return v if v in TYPE_ENUM else ""
    m = CR_TYPE.get(v, v)
    return m if m in TYPE_ENUM else ""

DISAMBIG = re.compile(r"\s+\d{4}$")
PAREN = re.compile(r"\s*\([^)]*\)")

def clean_name(n):
    n = n.strip()
    n = DISAMBIG.sub("", n)          # DBLP 'Bing Li 0005' -> 'Bing Li'
    n = PAREN.sub("", n)             # 'Wanying (amanda) Chen' -> 'Wanying Chen'
    return re.sub(r"\s+", " ", n)

def clean_year(v):
    try:
        y = int(v)
        return y if 1990 <= y <= 2030 else None
    except (TypeError, ValueError):
        return None

def clean_count(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None

def clean_title(s):
    if not s:
        return ""
    s = html.unescape(s)
    return re.sub(r"\s+", " ", TAGS.sub(" ", s)).strip()

def clean_page(v):
    if v is None:
        return ""
    v = str(v).strip()
    if v.lower() in ("none", "null", "", "-"):
        return ""
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", v):
        return v
    return ""

# ---- text normalisation for matching ------------------------------------
TRANS = str.maketrans({
    "­": "", "‐": "-", "‑": "-", "‒": "-",
    "–": "-", "—": "-", "―": "-", "−": "-",
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi",
    "ﬄ": "ffl", "‘": "'", "’": "'", "“": '"',
    "”": '"', "´": "'", "ʼ": "'",
})

TAGS = re.compile(r"<[^>]+>")

def fold(s):
    if not s:
        return ""
    s = TAGS.sub(" ", s)             # strip <scp>, <i>, <jats:...> markup
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    for a, b in (("ı", "i"), ("ł", "l"), ("ø", "o"), ("đ", "d"), ("ð", "d"),
                 ("þ", "th"), ("æ", "ae"), ("œ", "oe"), ("ß", "ss")):
        s = s.replace(a, b)
    s = s.translate(TRANS).lower()
    s = re.sub(r"\s+", " ", s).strip()
    return s

TITLE_STRIP = re.compile(r"[^a-z0-9 ]+")
STOP = {"a", "an", "the", "of", "for", "and", "in", "on", "to", "with",
        "via", "by", "from", "using", "at"}

def title_tokens(s):
    s = fold(s)
    s = TITLE_STRIP.sub(" ", s)
    toks = [t for t in s.split() if t]
    if toks and toks[0] == "retracted":
        toks = toks[1:]
    return toks

STOPPUNCT = re.compile(r"[.,:;!?]+$")

def strip_trailing_dot(s):
    return STOPPUNCT.sub("", s or "").strip()

# ---- record loading -----------------------------------------------------
def load_source(name):
    fn = os.path.join(DATA, name + ".jsonl")
    recs = []
    with open(fn, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs

def write_csv(path, header, rows):
    import csv
    tmp = path + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.replace(tmp, path)
