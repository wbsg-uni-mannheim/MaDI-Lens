"""Stage 1+2: schema mapping and normalization of each source into target-schema columns."""
import ast, json, os, re, sys
import pandas as pd
import ftfy

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA = f"{ROOT}/task/input/data"
SUB = f"{ROOT}/submission"
CACHE = f"{ROOT}/work/cache"
ATTRS = ["name", "artist", "release-date", "release-country", "label", "genre", "tracks", "duration"]

MAPPING = {
    "discogs": {"rec_uid": "id", "title_str": "name", "performer": "artist", "pub_dt": "release-date",
                "origin_loc": "release-country", "duration": "duration", "imprint": "label",
                "category": "genre", "tracks_track-name": "tracks"},
    "lastfm": {"item_code": "id", "album_title": "name", "band": "artist", "album_length": "duration",
               "tracks_track-name": "tracks"},
    "musicbrainz": {"Attribute_1": "id", "Attribute_2": "name", "Attribute_3": "artist",
                    "Attribute_4": "release-date", "Attribute_5": "release-country",
                    "Attribute_6": "duration", "Attribute_9": "tracks"},
}

# Discogs top-level genres -> taxonomy 'Genre Name' (exhaustive closed set)
GENRE_MAP = {
    "Rock": "Rock", "Pop": "Pop", "Electronic": "Electronic / Dance", "Hip Hop": "Hip Hop / Rap",
    "Funk / Soul": "R&B / Soul", "Jazz": "Jazz", "Blues": "Blues", "Classical": "Classical",
    "Reggae": "Reggae / Dub", "Folk, World, & Country": "Folk", "Latin": "World Music",
    "Stage & Screen": "Soundtrack / Score", "Non-Music": "Experimental / Avant-Garde",
    "Children's": "Pop", "Brass & Military": "Classical",
}

# country aliases -> ISO-style long names used by MusicBrainz and the schema examples
COUNTRY_MAP = {
    "UK": "United Kingdom of Great Britain and Northern Ireland",
    "US": "United States of America", "USA": "United States of America",
    "Russia": "Russian Federation", "South Korea": "Korea, Republic of",
    "Korea": "Korea, Republic of", "Iran": "Iran, Islamic Republic of",
    "Venezuela": "Venezuela, Bolivarian Republic of", "Bolivia": "Bolivia, Plurinational State of",
    "Taiwan": "Taiwan, Province of China", "Vietnam": "Viet Nam", "Moldova": "Moldova, Republic of",
    "Czech Republic": "Czech Republic", "Macedonia": "Macedonia, the former Yugoslav Republic of",
    "Tanzania": "Tanzania, United Republic of", "Syria": "Syrian Arab Republic",
}

def fix(s):
    if s is None or (isinstance(s, float) and pd.isna(s)):
        return ""
    s = ftfy.fix_text(str(s))
    return re.sub(r"\s+", " ", s).strip()

def strip_disamb(s):
    return re.sub(r"\s*\(\d+\)", "", s).strip()

def parse_tracks(s):
    s = "" if pd.isna(s) else str(s)
    try:
        v = ast.literal_eval(s)
        if isinstance(v, str):
            v = [v]
    except Exception:
        v = [s] if s.strip() else []
    out = [fix(t) for t in v]
    return [t for t in out if t]

def norm_date(s):
    s = fix(s)
    if not s:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        d = s
    elif re.fullmatch(r"\d{4}-\d{2}", s):
        d = s + "-01"
    elif re.fullmatch(r"\d{4}", s):
        d = s + "-01-01"
    else:
        return ""
    return d if "1900-01-01" <= d <= "2016-12-31" else ""

def date_precision(s):
    s = fix(s)
    return {10: 3, 7: 2, 4: 1}.get(len(s), 0)

def norm_duration(s):
    s = fix(s)
    try:
        v = int(round(float(s)))
    except Exception:
        return ""
    return str(v) if 1 <= v <= 86400 else ""

def mb_artist(s):
    s = fix(s)
    s = re.sub(r"\s*\(and others\)$", "", s)
    s = re.sub(r"\s+feat\.$", "", s)
    m = re.fullmatch(r"([^,]+), The", s)
    if m:
        return "The " + m.group(1)
    m = re.fullmatch(r"([^,]+), ([^,]+?)( (?:and|&|feat\.?) .*)?", s)
    if m and len(m.group(1).split()) <= 3:
        return f"{m.group(2)} {m.group(1)}" + (m.group(3) or "")
    return s

LFM_PREFIX = re.compile(r"^(\*popular\*|\[explicit\]|- new -|Album:)\s*", re.I)

def lfm_name(title, artist):
    t = fix(title)
    for _ in range(3):
        t2 = LFM_PREFIX.sub("", t)
        if t2 == t:
            break
        t = t2
    raw = str(title)
    m = re.match(r"^(.*?) -  (.*)$", re.sub(r"^(\*popular\*|\[explicit\]|- new -|Album:)\s*", "", raw))
    if m:
        t = fix(m.group(2))
    return t

def main():
    os.makedirs(f"{SUB}/normalization", exist_ok=True)
    rows = []
    for src, mp in MAPPING.items():
        for c, t in mp.items():
            rows.append((src, c, "target", t, 1.0))
    pd.DataFrame(rows, columns=["source_dataset", "source_column", "target_dataset", "target_column", "score"]) \
        .to_csv(f"{SUB}/sm_mapping.csv.tmp", index=False)
    os.replace(f"{SUB}/sm_mapping.csv.tmp", f"{SUB}/sm_mapping.csv")

    unmapped = {}
    for src, mp in MAPPING.items():
        df = pd.read_csv(f"{DATA}/{src}.csv", dtype=str, keep_default_na=False)
        df = df.rename(columns=mp)
        out = pd.DataFrame({"record_id": df["id"]})
        if src == "lastfm":
            out["name"] = [lfm_name(t, a) for t, a in zip(df["name"], df["artist"])]
        else:
            out["name"] = df["name"].map(fix)
        if src == "musicbrainz":  # injected generic suffixes, not part of the title
            out["name"] = out["name"].str.replace(r"\s*\((orig\.|album|release)\)$", "", regex=True)
        if src == "discogs":
            out["artist"] = df["artist"].map(lambda s: " & ".join(strip_disamb(fix(a)) for a in s.split("|")) if s else "")
        elif src == "musicbrainz":
            out["artist"] = df["artist"].map(mb_artist)
        else:
            out["artist"] = df["artist"].map(lambda a: re.sub(r"\s*\(\.$", "", fix(a)))
        out["release-date"] = df["release-date"].map(norm_date) if "release-date" in df else ""
        if "release-country" in df:
            out["release-country"] = df["release-country"].map(lambda s: COUNTRY_MAP.get(fix(s), fix(s)))
        else:
            out["release-country"] = ""
        out["label"] = df["label"].map(lambda s: "|".join(dict.fromkeys(strip_disamb(fix(x)) for x in s.split("|") if fix(x)))) if "label" in df else ""
        if "genre" in df:
            def g(s):
                first = fix(s).split("|")[0] if s else ""
                if first and first not in GENRE_MAP:
                    unmapped[first] = unmapped.get(first, 0) + 1
                return GENRE_MAP.get(first, "")
            out["genre"] = df["genre"].map(g)
        else:
            out["genre"] = ""
        out["tracks"] = df["tracks"].map(lambda s: json.dumps(parse_tracks(s), ensure_ascii=False))
        out.loc[out["tracks"] == "[]", "tracks"] = ""
        out["duration"] = df["duration"].map(norm_duration)
        out["_date_prec"] = df["release-date"].map(date_precision) if "release-date" in df else 0
        out = out.fillna("")
        out.to_csv(f"{CACHE}/norm_{src}.csv", index=False)
        out[["record_id"] + ATTRS].to_csv(f"{SUB}/normalization/{src}.csv.tmp", index=False)
        os.replace(f"{SUB}/normalization/{src}.csv.tmp", f"{SUB}/normalization/{src}.csv")
        print(src, len(out), {a: round((out[a] != "").mean(), 3) for a in ATTRS})
    print("unmapped genres", unmapped)

if __name__ == "__main__":
    main()
