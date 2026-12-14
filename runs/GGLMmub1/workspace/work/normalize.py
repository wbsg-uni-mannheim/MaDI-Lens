#!/usr/bin/env python
"""Stage 1-2: schema mapping + value normalization.

Translates each source table into the target schema's attributes, applying
symmetric canonicalization (country aliases, artist name order, dates, genre
taxonomy mapping, durations) and writes submission/normalization/<source>.csv
plus submission/sm_mapping.csv.
"""
import ast
import csv
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = os.path.join(ROOT, "task", "input")
SUB = os.path.join(ROOT, "submission")

TARGET_ATTRS = ["name", "artist", "release-date", "release-country",
                "label", "genre", "tracks", "duration"]


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def fix_mojibake(s):
    """Repair double-encoded UTF-8 (e.g. 'KÃƒÂ¶hncke' -> 'Köhncke')."""
    s = s or ""
    for _ in range(3):
        if not any(c in s for c in ("Ã", "Â", "â€")):
            return s
        try:
            t = s.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return s
        if t == s:
            return s
        s = t
    return s


def parse_tracks(v):
    if not v or v.strip() in ("", "[]"):
        return []
    try:
        val = ast.literal_eval(v)
        if isinstance(val, str):
            val = [val]
        return [str(t).strip() for t in val if str(t).strip()]
    except Exception:
        return [t.strip() for t in v.split("|") if t.strip()]


COUNTRY_ALIAS = {
    "UK": "United Kingdom of Great Britain and Northern Ireland",
    "Russia": "Russian Federation",
    "German Democratic Republic (GDR)": "Germany",
}

# Discogs genre-set vocabulary -> target taxonomy top-level genre.
GENRE_MAP = {
    "Electronic": "Electronic / Dance",
    "Rock": "Rock",
    "Pop": "Pop",
    "Jazz": "Jazz",
    "Classical": "Classical",
    "Blues": "Blues",
    "Funk / Soul": "R&B / Soul",
    "Hip Hop": "Hip Hop / Rap",
    "Reggae": "Reggae / Dub",
    "Folk, World, & Country": "Folk",
    "Stage & Screen": "Soundtrack / Score",
    "Latin": "World Music",
    "Non-Music": "",
    "Children's": "",
    "Brass & Military": "",
}


def norm_date(v):
    """Only emit dates the target format can hold (full YYYY-MM-DD)."""
    v = (v or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return v
    return ""


def norm_int(v):
    """Integer seconds; 0 is treated as missing (zero_as_missing rule)."""
    v = (v or "").strip()
    if not v:
        return ""
    try:
        n = int(float(v))
    except ValueError:
        return ""
    if n == 0:
        return ""
    return str(n)


def norm_country(v):
    v = (v or "").strip()
    if not v:
        return ""
    return COUNTRY_ALIAS.get(v, v)


def norm_artist_mb(v):
    """MusicBrainz stores 'Last, First'; flip simple inverted names."""
    v = (v or "").strip()
    if not v:
        return ""
    m = re.fullmatch(r"([^,]+),\s*(.+)", v)
    if m and "," not in m.group(2):
        return f"{m.group(2).strip()} {m.group(1).strip()}"
    return v


def norm_title_lastfm(v, band):
    """LastFM album titles sometimes embed the artist as 'Band - Title'."""
    v = (v or "").strip()
    b = (band or "").strip()
    if b:
        for pat in (b.lower(), re.sub(r"\s+", " ", b.lower())):
            if v.lower().startswith(pat):
                rest = v[len(pat):]
                m = re.match(r"\s*[-–]\s*(.+)$", rest)
                if m:
                    return m.group(1).strip()
    return v


def write_csv(path, header, rows):
    tmp = path + ".tmp"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    os.rename(tmp, path)


def serialize_tracks(tracks):
    if not tracks:
        return ""
    return "|".join(tracks)


def main():
    dsc = read(os.path.join(TASK, "data", "discogs.csv"))
    lfm = read(os.path.join(TASK, "data", "lastfm.csv"))
    mbz = read(os.path.join(TASK, "data", "musicbrainz.csv"))

    # ---- sm_mapping.csv --------------------------------------------------
    mapping = [
        # discogs
        ("discogs", "rec_uid", "music_release", "id", 1.0),
        ("discogs", "title_str", "music_release", "name", 1.0),
        ("discogs", "performer", "music_release", "artist", 1.0),
        ("discogs", "pub_dt", "music_release", "release-date", 0.9),
        ("discogs", "origin_loc", "music_release", "release-country", 1.0),
        ("discogs", "imprint", "music_release", "label", 1.0),
        ("discogs", "category", "music_release", "genre", 0.9),
        ("discogs", "tracks_track-name", "music_release", "tracks", 1.0),
        ("discogs", "duration", "music_release", "duration", 1.0),
        # lastfm
        ("lastfm", "item_code", "music_release", "id", 1.0),
        ("lastfm", "album_title", "music_release", "name", 1.0),
        ("lastfm", "band", "music_release", "artist", 1.0),
        ("lastfm", "album_length", "music_release", "duration", 1.0),
        ("lastfm", "tracks_track-name", "music_release", "tracks", 1.0),
        # musicbrainz
        ("musicbrainz", "Attribute_1", "music_release", "id", 1.0),
        ("musicbrainz", "Attribute_2", "music_release", "name", 1.0),
        ("musicbrainz", "Attribute_3", "music_release", "artist", 1.0),
        ("musicbrainz", "Attribute_4", "music_release", "release-date", 1.0),
        ("musicbrainz", "Attribute_5", "music_release", "release-country", 1.0),
        ("musicbrainz", "Attribute_6", "music_release", "duration", 1.0),
        ("musicbrainz", "Attribute_9", "music_release", "tracks", 1.0),
    ]
    write_csv(os.path.join(SUB, "sm_mapping.csv"),
              ["source_dataset", "source_column", "target_dataset",
               "target_column", "score"], mapping)

    # ---- normalization/discogs.csv ---------------------------------------
    rows = []
    for r in dsc:
        tracks = parse_tracks(r["tracks_track-name"])
        dur = norm_int(r["duration"])
        rows.append([r["rec_uid"],
                     fix_mojibake(r["title_str"].strip()),
                     fix_mojibake(r["performer"].strip()),
                     norm_date(r["pub_dt"]),
                     norm_country(r["origin_loc"]),
                     fix_mojibake(r["imprint"].strip()),
                     GENRE_MAP.get(r["category"].split("|")[0].strip(),
                                   r["category"].split("|")[0].strip()),
                     serialize_tracks([fix_mojibake(t) for t in tracks]),
                     dur])
    write_csv(os.path.join(SUB, "normalization", "discogs.csv"),
              ["record_id"] + TARGET_ATTRS, rows)

    # ---- normalization/lastfm.csv ----------------------------------------
    rows = []
    for r in lfm:
        tracks = parse_tracks(r["tracks_track-name"])
        rows.append([r["item_code"],
                     fix_mojibake(norm_title_lastfm(r["album_title"], r["band"])),
                     fix_mojibake(r["band"].strip()),
                     "", "", "", "",
                     serialize_tracks([fix_mojibake(t) for t in tracks]),
                     norm_int(r["album_length"])])
    write_csv(os.path.join(SUB, "normalization", "lastfm.csv"),
              ["record_id"] + TARGET_ATTRS, rows)

    # ---- normalization/musicbrainz.csv ------------------------------------
    rows = []
    for r in mbz:
        tracks = parse_tracks(r["Attribute_9"])
        rows.append([r["Attribute_1"],
                     fix_mojibake((r["Attribute_2"] or "").strip()),
                     fix_mojibake(norm_artist_mb(r["Attribute_3"])),
                     norm_date(r["Attribute_4"]),
                     norm_country(r["Attribute_5"]),
                     "",
                     "",
                     serialize_tracks([fix_mojibake(t) for t in tracks]),
                     norm_int(r["Attribute_6"])])
    write_csv(os.path.join(SUB, "normalization", "musicbrainz.csv"),
              ["record_id"] + TARGET_ATTRS, rows)

    # ---- taxonomy coverage diagnostics ------------------------------------
    cov_rows = [
        ["discogs", "category", len(dsc),
         sum(1 for r in dsc if GENRE_MAP.get(r["category"].split("|")[0].strip()))],
        ["discogs", "origin_loc", len(dsc),
         sum(1 for r in dsc if r["origin_loc"].strip())],
        ["discogs", "pub_dt(full date)", len(dsc),
         sum(1 for r in dsc if norm_date(r["pub_dt"]))],
        ["musicbrainz", "Attribute_5", len(mbz),
         sum(1 for r in mbz if r["Attribute_5"].strip())],
        ["musicbrainz", "Attribute_4(full date)", len(mbz),
         sum(1 for r in mbz if norm_date(r["Attribute_4"]))],
        ["lastfm", "album_length", len(lfm),
         sum(1 for r in lfm if norm_int(r["album_length"]))],
    ]
    write_csv(os.path.join(ROOT, "work", "taxonomy_coverage.csv"),
              ["source", "attribute", "non_null", "canonical"], cov_rows)
    print("normalization done")


if __name__ == "__main__":
    sys.exit(main())
