# Music release integration — report

## Overview

Three source tables (Discogs 22,627 records, LastFM 9,865, MusicBrainz 4,763;
37,255 total) are integrated into one consolidated `Music Release` table.
One entity = one specific release issue. The pipeline is a deterministic,
rule-based Python script (`work/pipeline.py`, entry point `work/rebuild.sh`).

## Stage 1 — Schema mapping (`sm_mapping.csv`)

Direct column correspondences were read from the source metadata files:
Discogs `rec_uid/title_str/performer/pub_dt/origin_loc/duration/imprint/category/tracks_track-name`
→ `id/name/artist/release-date/release-country/duration/label/genre/tracks`;
LastFM `item_code/album_title/band/album_length/tracks_track-name` →
`id/name/artist/duration/tracks`; MusicBrainz `Attribute_1..9` per the
metadata descriptions (`Attribute_9` = track list). Confidence 1.0 for
rule-based mappings (0.9 for the Discogs genre, which needs a taxonomy
translation; 0.85 for LastFM `album_title`, which embeds an artist prefix).

## Stage 2 — Normalization (`normalization/*.csv`)

One row per source record with the source's own ids. Transformations:

- `name` / `artist`: trimmed; MusicBrainz `Last, First` personal names
  inverted; LastFM `album_title` stripped of a leading `Artist - ` prefix
  when it matches the record's artist.
- `release-date`: validated `YYYY-MM-DD` (full calendar dates only, years
  1900–2016), else empty.
- `release-country`: alias mapping (`UK` → `United Kingdom of Great Britain
  and Northern Ireland`, `USA`/`US` → `United States of America`).
- `label`: kept as the Discogs imprint string.
- `genre`: Discogs `category` is a `|`-separated multi-genre string; the
  first component is translated into the taxonomy's top-level `Genre Name`
  vocabulary (e.g. `Electronic` → `Electronic / Dance`, `Funk / Soul` →
  `R&B / Soul`, `Hip Hop` → `Hip Hop / Rap`, `Reggae` → `Reggae / Dub`,
  `Stage & Screen` → `Soundtrack / Score`).
- `tracks`: parsed with `ast.literal_eval`, kept as lists (serialized as
  JSON in output files).
- `duration`: integer seconds; 0 and out-of-range values treated as missing
  per the schema's `zero_as_missing` rule.

## Stage 3 — Blocking (`blocking/candidates.csv`)

Keys: sorted normalized-title token set, and normalized artist name.
Candidates = pairs sharing a title key, plus all pairs within small (≤40)
artist blocks. Filtered to pairs with title-token Jaccard ≥ 0.34 or
track-token Jaccard ≥ 0.3. Result: 86,509 candidate pairs (full set, no
sampling).

## Stage 4 — Matching (`matching/scored_pairs.csv`)

Weighted score per pair: 0.30·title Jaccard + 0.25·artist Jaccard +
0.30·track Jaccard (case/punctuation-insensitive) + 0.10·duration agreement
(1.0 if |Δ|≤5 s, 0.6 if ≤60 s) + 0.05·one-sided track coverage (partial
tracklists). Match decision (before any one-to-one step) requires one of:

- title Jaccard ≥ 0.8 and artist ≥ 0.6;
- title ≥ 0.6, tracks ≥ 0.5, artist ≥ 0.4;
- tracks ≥ 0.85 and artist ≥ 0.5;
- title ≥ 0.5, artist ≥ 0.8 and exact duration agreement — this keeps
  short-title releases distinguishable (e.g. "Sunrise" vs "Mango Sunrise"
  by the same artist do not match unless durations agree).

14,232 of 86,509 pairs decided as matches.

## Stage 5 — One-to-one acceptance and clustering (`correspondences.csv`)

Because different issues of the same title are different entities, greedy
one-to-one acceptance: pairs by descending score, a record may take part in
at most one accepted edge. 6,774 accepted edges (all cross-source).
Clusters = connected components of accepted edges: 30,481 entities
(22,627 Discogs, 9,865 LastFM, 4,763 MusicBrainz records all placed,
singletons included).

## Stage 6 — Fusion (`fused.csv`, `fusion/provenance.csv`)

Per cluster, source priority MusicBrainz > Discogs > LastFM (MB is the
canonical album catalog the other sources were built against):

- `name`, `artist`, `release-date`, `release-country`: first non-empty by
  priority.
- `label`: Discogs imprint.
- `genre`: Discogs mapped genre.
- `tracks`: union over members, case-insensitive deduplication (the
  comparison is set-based; extra members are allowed).
- `duration`: median MusicBrainz value if present, else median of the other
  members' values (tolerance ±5 s).

Provenance records which member record supplied each fused value.
Cluster `_id` is the MusicBrainz member id when present, else the
lexicographically smallest member id.

## Self-measurements / weaknesses

- Blocking is title/artist based; releases whose title or artist is
  heavily corrupted in one source may be missed.
- The one-to-one rule can miss legitimate many-to-one cases (a LastFM
  album that legitimately aggregates two issues is kept to its best edge).
- Genre only exists on Discogs; fused genre for clusters without a Discogs
  member is empty.
- The genre mapping for multi-genre Discogs categories uses only the first
  component; "Folk, World, & Country" is mapped to "Folk".
- Source encoding artifacts (mojibake in some artist/title strings) are
  left as-is; normalization strips non-alphanumerics for matching but the
  fused value keeps the highest-priority source's raw string.
