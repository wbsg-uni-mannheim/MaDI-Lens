"""Shared helpers: paths, loading, normalization rules, string keys."""
import ast
import json
import os
import re
import unicodedata

import ftfy
import pandas as pd

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(WS, "task", "input", "data")
SUB = os.path.join(WS, "submission")
CACHE = os.path.join(WS, "work", "cache")
SOURCES = ["discogs", "lastfm", "musicbrainz"]
ATTRS = ["name", "artist", "release-date", "release-country", "label",
         "genre", "tracks", "duration"]

COLMAP = {
    "discogs": {"rec_uid": "id", "title_str": "name", "performer": "artist",
                "pub_dt": "release-date", "origin_loc": "release-country",
                "duration": "duration", "imprint": "label", "category": "genre",
                "tracks_track-name": "tracks"},
    "lastfm": {"item_code": "id", "album_title": "name", "band": "artist",
               "album_length": "duration", "tracks_track-name": "tracks"},
    "musicbrainz": {"Attribute_1": "id", "Attribute_2": "name",
                    "Attribute_3": "artist", "Attribute_4": "release-date",
                    "Attribute_5": "release-country", "Attribute_6": "duration",
                    "Attribute_9": "tracks"},
}


def write_csv(df, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    df.to_csv(path + ".tmp", index=False)
    os.replace(path + ".tmp", path)


def load_raw(src):
    return pd.read_csv(os.path.join(DATA, src + ".csv"), dtype=str,
                       keep_default_na=False)


def fix(s):
    s = ftfy.fix_text(s or "")
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- countries
COUNTRY = {
    "UK": "United Kingdom of Great Britain and Northern Ireland",
    "Russia": "Russian Federation",
    "South Korea": "Korea, Republic of",
    "Bosnia & Herzegovina": "Bosnia and Herzegovina",
    "Bolivia": "Bolivia, Plurinational State of",
}

# ---------------------------------------------------------------- genres
GENRE = {
    "Rock": "Rock", "Electronic": "Electronic / Dance", "Pop": "Pop",
    "Funk / Soul": "R&B / Soul", "Folk, World, & Country": "Folk",
    "Hip Hop": "Hip Hop / Rap", "Jazz": "Jazz", "Reggae": "Reggae / Dub",
    "Classical": "Classical", "Stage & Screen": "Soundtrack / Score",
    "Blues": "Blues", "Latin": "World Music", "Children's": "Pop",
    "Brass & Military": "Classical", "Non-Music": "",
}


def norm_genre(cat):
    for g in (cat or "").split("|"):
        g = GENRE.get(g.strip(), "")
        if g:
            return g
    return ""


def norm_date(s):
    s = (s or "").strip()
    if re.fullmatch(r"\d{4}", s):
        s = s + "-01-01"
    elif re.fullmatch(r"\d{4}-\d{2}", s):
        s = s + "-01"
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        return ""
    if not ("1900-01-01" <= s <= "2016-12-31"):
        return ""
    return s


def norm_duration(s):
    try:
        v = int(float(s))
    except (TypeError, ValueError):
        return ""
    return str(v) if 1 <= v <= 86400 else ""


def parse_tracks(s):
    try:
        t = ast.literal_eval(s) if s else []
    except (ValueError, SyntaxError):
        t = []
    return [fix(str(x)) for x in t if str(x).strip()]


DISC_SUFFIX = re.compile(r"\s*\(\d+\)$")


def norm_artist_discogs(s):
    parts = [DISC_SUFFIX.sub("", fix(p)) for p in (s or "").split("|")]
    return ", ".join(p for p in parts if p)


def norm_artist_mb(s):
    s = fix(s)
    s = re.sub(r"\s*\(and others\)$", "", s)
    m = re.fullmatch(r"([^,]+), (The|A|An|Die|Les|Le|La|Los|El|Il)", s)
    if m:
        return f"{m.group(2)} {m.group(1)}"
    m = re.fullmatch(r"([^,]+), ([^,]+)", s)
    if m:  # "Garnier, Laurent" -> "Laurent Garnier"
        return f"{m.group(2)} {m.group(1)}"
    return s


LFM_PREFIX = re.compile(r"^(album:\s*|\*popular\*\s*|\[explicit\]\s*|- new -\s*)",
                        re.I)


def norm_title_lastfm(title, artist):
    t = fix(title)
    for _ in range(3):
        t = LFM_PREFIX.sub("", t).strip()
    a = fix(artist)
    if a and t.lower().startswith(a.lower() + " - "):
        t = t[len(a) + 3:].strip()
    return t


def normalize(src):
    raw = load_raw(src).rename(columns=COLMAP[src])
    out = pd.DataFrame({"record_id": raw["id"]})
    if src == "discogs":
        out["name"] = raw["name"].map(fix)
        out["artist"] = raw["artist"].map(norm_artist_discogs)
    elif src == "musicbrainz":
        out["name"] = raw["name"].map(
            lambda t: re.sub(r"\s*\((orig\.|album|release)\)$", "", fix(t)))
        out["artist"] = raw["artist"].map(norm_artist_mb)
    else:
        out["name"] = [norm_title_lastfm(t, a) for t, a in
                       zip(raw["name"], raw["artist"])]
        out["artist"] = raw["artist"].map(fix)
    out["release-date"] = raw["release-date"].map(norm_date) \
        if "release-date" in raw else ""
    out["release-country"] = raw["release-country"].map(
        lambda c: COUNTRY.get(fix(c), fix(c))) if "release-country" in raw else ""
    out["label"] = raw["label"].map(
        lambda s: "|".join(fix(x) for x in s.split("|") if fix(x))) \
        if "label" in raw else ""
    out["genre"] = raw["genre"].map(norm_genre) if "genre" in raw else ""
    tr = raw["tracks"].map(parse_tracks)
    out["tracks"] = [json.dumps(t, ensure_ascii=False) if t else "" for t in tr]
    out["duration"] = raw["duration"].map(norm_duration)
    return out


# ---------------------------------------------------------------- keys
def strip_acc(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s)
                   if not unicodedata.combining(c))


def key(s):
    s = strip_acc((s or "").lower()).replace("&", " and ")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def toks(s):
    return key(s).split()
