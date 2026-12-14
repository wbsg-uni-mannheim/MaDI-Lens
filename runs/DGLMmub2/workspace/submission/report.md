# Music release integration — report

## Schema mapping (`sm_mapping.csv`)
Direct column correspondences between the three sources and the target
`Music Release` schema, identified from the column semantics declared in the
`*_metadata.json` files. Discogs `rec_uid`/`title_str`/`performer`/`pub_dt`/
`origin_loc`/`duration`/`imprint`/`category`/`tracks_track-name` map to
`id`/`name`/`artist`/`release-date`/`release-country`/`duration`/`label`/
`genre`/`tracks`; LastFM `item_code`/`album_title`/`band`/`album_length`/
`tracks_track-name` map to `id`/`name`/`artist`/`duration`/`tracks`;
MusicBrainz `Attribute_1..9` map to `id`/`name`/`artist`/`release-date`/
`release-country`/`duration`/`tracks`.

## Normalization (`normalization/<source>.csv`)
One row per source record, target-format values:

- **name**: trimmed. LastFM album titles were retrieved by querying with
  MusicBrainz album names, so a leading `<artist> - ` prefix is stripped.
- **release-date**: kept only when the source gives a full `YYYY-MM-DD` date
  and the year is within 1900–2016; bare years (`1999`) and `YYYY-MM` are
  left empty because the target schema requires a whole calendar date.
- **release-country**: `UK` expanded to `United Kingdom of Great Britain and
  Northern Ireland`; `Russian Federation` → `Russia`,
  `Korea, Republic of` → `South Korea`; market labels such as
  `UK & Europe`, `USA & Canada` kept as-is.
- **label / genre / duration**: only Discogs carries label and genre. Discogs
  category values (e.g. `Electronic`, `Funk / Soul`, `Hip Hop`,
  `Stage & Screen`, `Folk, World, & Country`) are mapped onto the taxonomy's
  top-level `Genre Name` values (`Electronic / Dance`, `R&B / Soul`,
  `Hip Hop / Rap`, `Soundtrack / Score`, `Folk`, ...) taking the first
  mappable part of `|`-separated combinations. Durations `<= 0` are treated
  as missing (per the schema's `zero_as_missing` rule); values above one day
  are dropped.
- **tracks**: the Python-literal string lists are parsed and re-serialized as
  JSON lists; empty strings dropped.

## Blocking (`blocking/candidates.csv`)
Cross-source pairs only (matches are between different sources). Three block
types on accent-stemmed lowercase token sets of title/artist (stopwords
`the/a/an/and/of/...` dropped, simple plural stemming):
exact `(title, artist)`, `(artist, first title token)`, and title-only blocks
skipped when larger than 150 records. 75,207 candidate pairs.

## Matching (`matching/scored_pairs.csv`, `correspondences.csv`)
Weighted score: 0.45·title similarity + 0.25·artist similarity +
0.20·track-set Jaccard (0.10 when no tracklists) + 0.08·duration agreement
(|Δ| ≤ max(30 s, 15%)) + 0.04·duration-missing neutral, minus 0.25 for a
year conflict between two known dates and 0.15 for an "edition-word"
conflict (one title adds e.g. `live`, `deluxe`, `remastered`, `remix`).
Track names are mojibake-repaired before comparison; a tracklist that is a
subset of the other counts as agreement (truncated lists).

Decision `1` iff title Jaccard ≥ 0.85, artist Jaccard ≥ 0.75, no date
conflict, no edition conflict, and no strong contradiction: when both
durations are known and far apart (Δ > 15%), a match is accepted only with
track Jaccard ≥ 0.4. 8,301 pairs accepted. Scores and 0/1 decisions for all
75,207 candidates are in `matching/scored_pairs.csv` (before clustering).

## Clustering + fusion (`membership.csv`, `fused.csv`, `fusion/provenance.csv`)
Accepted edges are sorted by score and merged with union-find under a
constraint that keeps at most one Discogs and at most one MusicBrainz record
per entity — different issues of the same title/artist (frequent in Discogs)
must not be chained together through a shared LastFM record, while multiple
LastFM duplicates of one album are allowed to co-exist in one entity.
Unmatched records become singleton clusters. Result: 31,194 entities from
37,256 records (6,061 merging edges used).

Fused values are taken from the highest-priority source available in the
cluster: MusicBrainz → Discogs → LastFM for name/artist/date/country/tracks;
Discogs only for label/genre; MusicBrainz → LastFM → Discogs for duration
(Discogs durations are mostly 0/missing, LastFM carries album_length).
For tracks the member with the longest tracklist of the best source is used.
Each fused value's provenance is recorded in `fusion/provenance.csv`.

## Self-measurement / weaknesses
- No labeled data; the thresholds were tuned by manually inspecting samples
  of accepted and rejected pairs.
- The duration rule is weak evidence: the same issue's duration varies
  considerably across sources (e.g. 1055 s vs 903 s for the same release),
  so duration mismatches alone rarely veto a match except together with
  low track agreement.
- Genre, label, date and country exist in only one or two sources, so fused
  values stay empty for many clusters (LastFM-only entities carry
  name/artist/tracks/duration only).
- Mojibake (`â€™` …) in MusicBrainz track names is repaired heuristically;
  unrepaired encoding variants may lower track similarity slightly.
