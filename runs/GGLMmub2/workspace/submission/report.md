# Music release integration report

## Task
Integrate discogs (22,627 releases), lastfm (9,865) and musicbrainz (4,763) into
one consolidated table of music releases. Entity = one specific release issue
(not the recording), so same title + artist with different issue evidence
(duration, tracklist) are different entities.

## Schema matching (`sm_mapping.csv`)
Direct column-name/semantic correspondence, confirmed against the metadata
JSONs: discogs `title_str/performer/pub_dt/origin_loc/imprint/category/duration/
tracks_track-name`, lastfm `album_title/band/album_length/tracks_track-name`,
musicbrainz `Attribute_2/3/4/5/6/9`. lastfm has no date/country/label/genre;
musicbrainz has no label/genre. `category` scored 0.9 (needs taxonomy
normalization, see below).

## Normalization (`normalization/<source>.csv`)
- Mojibake repair: iterated cp1252→utf-8 round-trip (lastfm text was double-
  encoded, e.g. `BjÃƒÂ¶rk` → `Björk`).
- lastfm `album_title` values embed the artist (`John B - Fermats Theorem`);
  the `artist - ` prefix is stripped when it matches `band`.
- Duration: `0` → missing (per schema `zero_as_missing`); ints written bare.
- Dates: kept only full `YYYY-MM-DD` in 1900–2016.
- Country: `UK`/`US` variants mapped to full names so they compare equal to
  musicbrainz's `United Kingdom of Great Britain and Northern Ireland`.
- Genre: discogs first category token mapped to the taxonomy top level
  (`Electronic`→`Electronic / Dance`, `Funk / Soul`→`R&B / Soul`,
  `Stage & Screen`→`Soundtrack / Score`, `Latin`→`World Music`, …).
  Ambiguous categories (`Non-Music`, `Children's`, `Brass & Military`) left
  empty rather than guessed.

## Blocking (`blocking/candidates.csv`, 447,995 pairs)
Union of three complementary methods over the 3 cross-source pairs:
1. Embedding NN (text-embedding-3-small over name+artist+tracks, 256-d):
   top-8 per record in both directions, cosine ≥ 0.55 (~407k).
2. Exact normalized-title blocks (~4.8k cross-source pairs).
3. Shared-rare-token title signature (≥2 shared tokens) + artist
   token/prefix compatibility (~9.3k).
Counts: discogs–lastfm 206k, discogs–musicbrainz 172k, lastfm–musicbrainz 69k.

## Entity matching (`matching/scored_pairs.csv`, `correspondences.csv`)
The LLM labeling service (committee-guided ADL) produced ~4,600 teacher labels
(~880 positives) over my candidates for the three source pairs (three runs;
one initial request per pair was rejected by the harness for the reserved
field name `label` and refiled — those two rejections consumed no quota).
23 similarity features per pair: token/char similarity of title and artist,
artist prefix-abbreviation compatibility, title-prefix-cleaned token
containment, relative/absolute duration difference, track-set
Jaccard/containment/equality, release-year difference, country equality,
embedding cosine. Pooled RandomForest (400 trees) chosen over per-pair and
gradient-boosting on a 25% validation split (F1 0.66, P 0.58, R 0.77 at
t=0.35); final model refit on all labels.

Validation F1 is capped by genuine label hardness: 226 teacher-FALSE pairs are
indistinguishable from TRUE ones on every measurable feature (same title,
artist, track overlap, duration within 30 s) — the teacher separates
release *issues* on evidence not visible in the CSV columns. Precision at the
operating point is deliberately moderate; downstream one-to-one assignment and
the conflict guard absorb many of the residual false positives.

## Clustering
Greedy per-source-pair one-to-one assignment (a record keeps at most one
partner per other source, highest score first) — triples spanning all three
sources are allowed, 828 formed. Then a merge-conflict guard on union-find:
a merge is refused if it would place two same-source records with conflicting
evidence (duration relative difference > 0.15, track-set Jaccard < 0.5, or
release years ≥ 3 apart) in one cluster (4737/5230 edges kept). Components
become clusters; unmatched records become singleton entities.

## Fusion (`fused.csv`, `fusion/provenance.csv`)
Deterministic per attribute: name/artist by largest token-normalized group with
source priority musicbrainz > discogs > lastfm; release-date/country/label/
genre by majority with same priority; tracks by the maximal (non-subsumed)
track set, majority then size then priority; duration by median. Provenance
records the source record(s) behind every fused value.

## Measured results
32,518 entities: 28,619 singletons, 3,066 pairs, 828 triples, 5 quadruples.
Correspondences ⊆ candidates verified. Fused coverage: tracks 87%,
country 74%, label 70%, genre 68%, duration 59%, date 29% (data-limited:
discogs has dates for only 26% of its records).

## Known weaknesses
- Matcher validation precision ~0.58 limits pair quality; the conflict guard
  and one-to-one assignment reduce but do not eliminate wrong merges.
- Genre only exists in discogs and is a coarse first-token mapping; the
  sub-genre taxonomy is unused.
- Mojibake heuristics may mis-decode rare legacy encodings.
- Blocking recall is unmeasurable without labels beyond the ADL candidates
  (optimistic); embedding NN with cosine ≥ 0.55 is the main recall risk for
  noisy-title records.
