# Integration report — music

Pipeline: schema matching → normalization → blocking → pair features →
trained matcher → constrained clustering → fusion. Everything is regenerated
by `work/rebuild.sh` from `work/` artifacts.

## Entity definition

One entity is one specific issue of a release (album / EP / single), not the
recording. Same title by same artist on different issues are different
entities — this makes matching hard: the strongest textual evidence (title +
artist) does not separate different issues, so release-level evidence
(release date/year, duration, track-set differences) carries the decision.

## Schema matching (sm_mapping.csv)

Direct semantic mapping, no positional guesses:
- discogs: rec_uid→id, title_str→name, performer→artist, pub_dt→release-date,
  origin_loc→release-country, imprint→label, category→genre,
  tracks_track-name→tracks, duration→duration.
- lastfm: item_code→id, album_title→name, band→artist,
  album_length→duration, tracks_track-name→tracks. lastfm has no
  date/country/label/genre data — those targets stay empty for lastfm rows.
- musicbrainz: Attribute_1..9 → id, name, artist, release-date,
  release-country, duration, tracks (Attribute_6 is duration, Attribute_9 the
  track list; the intermediate attributes 7–8 do not exist in this subset).

## Normalization (normalization/<source>.csv)

- Dates: only full `YYYY-MM-DD` values are emitted; bare years and year-month
  values are left empty because the target attribute is a whole-date field
  (a bare year would never compare equal to a full date).
- Durations: integer seconds; 0 treated as missing everywhere
  (schema rule `zero_as_missing`). lastfm album_length is already in seconds.
- Country: alias canonicalization toward the MusicBrainz long forms
  (`UK` → `United Kingdom of Great Britain and Northern Ireland`,
  `Russia` → `Russian Federation`, GDR → Germany); multi-market labels
  (`UK & Europe`, `USA & Canada`, ...) are kept as release-market labels,
  which the target schema explicitly allows.
- Artist: MusicBrainz inverted names (`Trent, Ron`) are flipped to natural
  order.
- Title: lastfm album titles that embed the artist (`John B -  Fermats ...`)
  have the artist prefix stripped (~966 of 9,865 rows).
- Genre: discogs `category` is a `|`-separated genre set; the primary (first)
  component is mapped into the taxonomy's top-level genres
  (`Electronic` → `Electronic / Dance`, `Funk / Soul` → `R&B / Soul`,
  `Hip Hop` → `Hip Hop / Rap`, `Reggae` → `Reggae / Dub`,
  `Folk, World, & Country` → `Folk`, `Stage & Screen` → `Soundtrack / Score`,
  `Latin` → `World Music`; `Non-Music`, `Children's`, `Brass & Military`
  have no taxonomy target and are left empty).
- Tracks: parsed from Python-literal strings, joined with `|` (an allowed
  array serialization).
- Text: double-encoded UTF-8 mojibake repaired (`KÃƒÂ¶hncke` → `Köhncke`).

Measured coverage (work/taxonomy_coverage.csv): discogs genre 22,568/22,627
canonical; discogs full dates 5,822; musicbrainz full dates 4,136; lastfm
durations 4,552 non-empty.

## Blocking (blocking/candidates.csv)

Cross-source only (690,594 pairs), union of three complementary generators:
1. exact key on (normalized title, normalized artist);
2. exact key on a shared distinctive normalized track name (track names
   appearing in >50 records are excluded as non-distinctive);
3. top-10 cosine nearest neighbors per record over the 256-dim embeddings of
   title+artist (precomputed via the harness embedding endpoint).

Cost: ~1.9% of the 36.2M cross-source comparisons. The embedding generator
covers records whose keys were normalized differently; the track generator
covers albums whose title differs across sources.

## Pair features (work/features.py)

24 interpretable features: title/artist token Jaccard and string ratio,
exact and fuzzy track-set similarity, title⊂tracks, duration equality bands,
full-date equality, release-year equality/distance (year-only dates count),
label similarity, country/genre equality, embedding cosine, and an
artist-abbreviation indicator (`S. Selvaggi` vs `Sentieri Selvaggi`).

## Matching (matching/scored_pairs.csv)

Labels were obtained from the harness labeling service for all three source
pairs (`work/adl/runs/*`): 4,736 labeled pairs total, 743 positives, split
70/30 into train/validation. A GradientBoostingClassifier (400 trees, depth 3)
trained on the train split; threshold tuned on validation (F1 optimum).
Matcher validation F1 ≈ 0.63 (P≈0.56 / R≈0.63); the final accepted-edge set
scores F1 ≈ 0.71 (P 0.755 / R 0.671) on the same validation split, which is a
lower bound on precision because the split's negatives are the committee's
hardest near-misses. This is a genuinely hard problem: the teacher's
negatives include same-title/same-artist different issues that differ only in
evidence the sources barely provide (one side often has no date, no label, no
duration). Known weakness: duration disagreement is weak evidence (the same
issue is reported with durations differing by >60 s in many triples), so
duration-based rejections cost recall.

## Clustering (correspondences.csv, membership.csv)

Greedy agglomerative merge over accepted edges (highest score first) with a
hard constraint of at most one record per source per cluster — each source
has one row per issue, so a two-records-from-one-source cluster would be an
over-merge. Correspondences are the accepted edges only. Unmatched records
become singleton entities (~30k of ~37k records; most discogs/lastfm records
have no counterpart in the other sources).

## Fusion (fused.csv, fusion/provenance.csv)

Deterministic per-attribute resolvers:
- name / artist / release-country / label / genre: most-voted value among
  members (case-folded voting); ties broken by source priority
  musicbrainz > discogs > lastfm (MusicBrainz carries the canonical long
  forms and full dates).
- release-date: full date of the highest-priority member that has one
  (year-only dates were dropped in normalization).
- tracks: union over members (case-insensitive dedup), order-stable. The
  target comparison is a set, so unioning tracklists from all members is
  safe and maximizes expected set recall.
- duration: modal integer value among members, ties to the smallest.
- id: the highest-priority member's source id.
Provenance (`_id,attribute,record_ids`) records the member records each fused
value came from.

## Diagnostics / known weaknesses

- Validation F1 of the matcher is ~0.59 on teacher-surfaced pairs; both
  residual errors concentrate on same-title different-issue pairs, which are
  indistinguishable when the sources omit date/label/duration.
- ~half of lastfm records have no duration, discogs dates are often year-only
  → release-date/duration coverage in fused.csv is partial.
- Genre exists only in discogs; release-country only in discogs/musicbrainz;
  label only in discogs.
- Blocking recall was not measurable (labels come from the labeler's own
  blocking); the three complementary generators + conservative thresholds
  mitigate this.
