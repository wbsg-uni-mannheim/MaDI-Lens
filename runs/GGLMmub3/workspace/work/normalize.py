#!/usr/bin/env python3
"""Stage 1-2: schema mapping + normalization into target schema format."""
import ast
import json
import re
import sys
from pathlib import Path

import pandas as pd

WS = Path(__file__).resolve().parent.parent
DATA = WS / "task" / "input" / "data"
SUB = WS / "submission"
TAX = WS / "task" / "input" / "schemamatching" / "Music_Genres_Taxonomy.csv"

ATTRS = ["name", "artist", "release-date", "release-country", "label",
         "genre", "tracks", "duration"]

# --- genre mapping: discogs category token -> taxonomy top-level Genre Name
GENRE_MAP = {
    "rock": "Rock",
    "pop": "Pop",
    "electronic": "Electronic / Dance",
    "hip hop": "Hip Hop / Rap",
    "funk / soul": "R&B / Soul",
    "jazz": "Jazz",
    "blues": "Blues",
    "classical": "Classical",
    "reggae": "Reggae / Dub",
    "folk, world, & country": "Folk",
    "latin": "World Music",
    "stage & screen": "Soundtrack / Score",
    "gospel / christian": "Gospel / Christian",
    "world music": "World Music",
    "country": "Country",
    "folk": "Folk",
    "soundtrack / score": "Soundtrack / Score",
    "r&b / soul": "R&B / Soul",
    "hip hop / rap": "Hip Hop / Rap",
    "electronic / dance": "Electronic / Dance",
    "experimental / avant-garde": "Experimental / Avant-Garde",
    "reggae / dub": "Reggae / Dub",
}

# --- country mapping: discogs value -> canonical country name (mbrainz style)
COUNTRY_MAP = {
    "uk": "United Kingdom of Great Britain and Northern Ireland",
    "usa": "United States of America",
    "united states of america": "United States of America",
    "united states": "United States of America",
    "russia": "Russian Federation",
    "russian federation": "Russian Federation",
    "south korea": "Korea, Republic of",
    "korea, republic of": "Korea, Republic of",
    "bolivia": "Bolivia, Plurinational State of",
    "bosnia & herzegovina": "Bosnia and Herzegovina",
    "bosnia and herzegovina": "Bosnia and Herzegovina",
    "german democratic republic (gdr)": "Germany",
    "moldova, republic of": "Moldova",
    "czech republic": "Czech Republic",
    "europe": "Europe",
    "north america (inc mexico)": "North America",
    "ussr": "USSR",
}


def norm_country(v):
    if not isinstance(v, str) or not v.strip():
        return ""
    key = v.strip()
    return COUNTRY_MAP.get(key.lower(), key)


def norm_genre(v):
    """First mapped top-level taxonomy genre from a (possibly |-separated) value."""
    if not isinstance(v, str) or not v.strip():
        return ""
    for part in [p.strip() for p in v.split("|")]:
        g = GENRE_MAP.get(part.lower().strip())
        if g:
            return g
    return ""


def parse_tracks(s):
    if not isinstance(s, str) or not s.strip():
        return []
    try:
        v = ast.literal_eval(s)
        if isinstance(v, list):
            return [str(x).strip() for x in v if str(x).strip()]
    except Exception:
        pass
    return []


def norm_date(v):
    """Return a full YYYY-MM-DD date or empty."""
    if not isinstance(v, str):
        return ""
    v = v.strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return v
    return ""


def norm_duration(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    try:
        d = float(v)
    except (TypeError, ValueError):
        return ""
    if d <= 0:  # zero_as_missing consistency rule
        return ""
    return str(int(round(d)))


def clean_title(t, artist=""):
    """Strip a leading 'Artist - ' prefix (lastfm style)."""
    if not isinstance(t, str):
        return ""
    t = t.strip()
    if artist and isinstance(artist, str) and artist.strip():
        a = artist.strip().lower()
        low = t.lower()
        # tolerate 'Artist -  Title' with double spaces
        if low.startswith(a) and re.match(re.escape(a) + r"\s*-\s+", low):
            t = re.sub(re.escape(a) + r"\s*-\s+", "", t, count=1, flags=re.I).strip()
    return t


def fmt_int(v):
    return "" if v == "" else v


def main():
    SUB.mkdir(exist_ok=True)
    norm_dir = SUB / "normalization"
    norm_dir.mkdir(exist_ok=True)

    d = pd.read_csv(DATA / "discogs.csv", dtype=str)
    l = pd.read_csv(DATA / "lastfm.csv", dtype=str)
    m = pd.read_csv(DATA / "musicbrainz.csv", dtype=str)

    # discogs
    dnorm = pd.DataFrame({
        "record_id": d["rec_uid"],
        "name": d["title_str"].map(clean_title),
        "artist": d["performer"].fillna(""),
        "release-date": d["pub_dt"].map(norm_date),
        "release-country": d["origin_loc"].map(norm_country),
        "label": d["imprint"].fillna(""),
        "genre": d["category"].map(norm_genre),
        "tracks": d["tracks_track-name"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False)),
        "duration": d["duration"].map(norm_duration),
        "year": d["pub_dt"].fillna("").str.strip(),
    })
    # lastfm
    lnorm = pd.DataFrame({
        "record_id": l["item_code"],
        "name": [clean_title(t, a) for t, a in zip(l["album_title"], l["band"])],
        "artist": l["band"].fillna(""),
        "release-date": "",
        "release-country": "",
        "label": "",
        "genre": "",
        "tracks": l["tracks_track-name"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False)),
        "duration": l["album_length"].map(norm_duration),
        "year": "",
    })
    # musicbrainz
    def clean_mb_title(t):
        # drop MusicBrainz disambiguation suffixes, not part of the title
        if isinstance(t, str):
            t = re.sub(r"\s*\((album|single|EP|compilation|live|remix)\)\s*$", "", t, flags=re.I)
        return t or ""

    mnorm = pd.DataFrame({
        "record_id": m["Attribute_1"],
        "name": m["Attribute_2"].map(clean_mb_title),
        "artist": m["Attribute_3"].fillna(""),
        "release-date": m["Attribute_4"].map(norm_date),
        "release-country": m["Attribute_5"].map(norm_country),
        "label": "",
        "genre": "",
        "tracks": m["Attribute_9"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False)),
        "duration": m["Attribute_6"].map(norm_duration),
        "year": m["Attribute_4"].fillna("").str.strip(),
    })

    for name, df in [("discogs", dnorm), ("lastfm", lnorm), ("musicbrainz", mnorm)]:
        out_cols = ["record_id"] + ATTRS
        tmp = norm_dir / f"{name}.csv.tmp"
        df[out_cols].to_csv(tmp, index=False)
        tmp.rename(norm_dir / f"{name}.csv")
        # raw (possibly year-only) dates kept in work/ for blocking features
        ytmp = WS / "work" / f"years_{name}.csv.tmp"
        df[["record_id", "year"]].to_csv(ytmp, index=False)
        ytmp.rename(WS / "work" / f"years_{name}.csv")
        print(name, len(df), "normalized")

    # schema mapping
    rows = [
        ("discogs", "title_str", "music", "name", 1.0),
        ("discogs", "performer", "music", "artist", 1.0),
        ("discogs", "pub_dt", "music", "release-date", 1.0),
        ("discogs", "origin_loc", "music", "release-country", 1.0),
        ("discogs", "imprint", "music", "label", 1.0),
        ("discogs", "category", "music", "genre", 0.9),
        ("discogs", "tracks_track-name", "music", "tracks", 1.0),
        ("discogs", "duration", "music", "duration", 1.0),
        ("lastfm", "album_title", "music", "name", 1.0),
        ("lastfm", "band", "music", "artist", 1.0),
        ("lastfm", "album_length", "music", "duration", 1.0),
        ("lastfm", "tracks_track-name", "music", "tracks", 1.0),
        ("musicbrainz", "Attribute_2", "music", "name", 1.0),
        ("musicbrainz", "Attribute_3", "music", "artist", 1.0),
        ("musicbrainz", "Attribute_4", "music", "release-date", 1.0),
        ("musicbrainz", "Attribute_5", "music", "release-country", 1.0),
        ("musicbrainz", "Attribute_6", "music", "duration", 1.0),
        ("musicbrainz", "Attribute_9", "music", "tracks", 1.0),
    ]
    with open(SUB / "sm_mapping.csv", "w", newline="") as f:
        f.write("source_dataset,source_column,target_dataset,target_column,score\n")
        w = __import__("csv").writer(f)
        for r in rows:
            w.writerow(r)
    print("sm_mapping written")


if __name__ == "__main__":
    main()
