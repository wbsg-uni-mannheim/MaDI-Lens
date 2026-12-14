# Music release integration — method report

## Task
Integrate `discogs` (22,627 rows), `lastfm` (9,865), `musicbrainz` (4,763)
into the Music Release target schema. One entity = one specific issue of a
release; cross-source duplicates of the same title/artist may still be
different entities (different tracklists/dates).

## Schema matching (sm_mapping.csv)
Direct column-level correspondence by metadata descriptions and value
inspection. `lastfm.album_title` often embeds "Artist - Title"; `band`
maps to `artist`. All source columns that hold a target attribute are
mapped (18 rows). `discogs.category` → `genre` with score 0.9 because it
holds Discogs-style categories, not the taxonomy's top-level genre names.

## Normalization (normalization/<source>.csv)
- `tracks`: parse the stringified Python list; kept as JSON list.
- `duration`: integer seconds; 0 and missing → empty (schema's
  `zero_as_missing` rule).
- `release-date`: only full `YYYY-MM-DD` dates are emitted (a bare year is
  not a date under the target format); discogs year-only values are kept
  in `work/years_*.csv` and used only as a matching feature (year_diff).
- `release-country`: mapped to canonical country names (UK → United Kingdom
  of Great Britain and Northern Ireland, Russia → Russian Federation,
  etc.), matching musicbrainz's ISO style. Market labels (Europe, UK & US)
  are kept verbatim.
- `genre`: discogs category tokens mapped onto the taxonomy's top-level
  `Genre Name` values (Electronic → Electronic / Dance, Funk / Soul →
  R&B / Soul, ...); first mapped token of `|`-separated categories wins.
- `name` (lastfm): strip a leading `Artist - ` prefix when it matches `band`.

## Blocking (blocking/candidates.csv)
Cross-source only (three source pairs). Union of three generators:
1. shared normalized track names (≥2 shared, or 1 when the record has <4
   tracks) — "Untitled"-style track names are excluded from signatures;
2. rare title-token sharing (tokens with ≤8 records per source);
3. embedding nearest neighbours (k=10 cosine, text-embedding-3-small
   row-aligned embeddings of each source).
Result: 242,611 candidate pairs. Coverage check: all 300 labeled positives
of the lastfm×musicbrainz labeling run are contained in the candidate set
(optimistic — labels came from embedding-based candidate generation too).

## Matching (matching/scored_pairs.csv, correspondences.csv)
Features per pair: title/artist token Jaccard + containment, exact-match
indicators, artist-initials compatibility ("Camille J." vs "Jones,
Camille"), track-set Jaccard/containments, common-track count, duration
absolute/relative difference (capped), year difference, full-date
difference, country compatibility, embedding cosine, source-pair one-hots.

Labels: LLM committee labeling (harness ADL service) for all three source
pairs, ~1500 pairs and ~300 positives each (4,173 labeled pairs total
after dedup). Random forest (400 trees, min_samples_leaf=3,
class_weight=balanced), deterministic hash-based 60/40 train/val split.
Threshold: lowest cutoff within 0.02 F1 of the validation optimum
(precision on committee-selected hard negatives is a lower bound, so the
recall-friendly side of a tie is preferred). Final threshold 0.45.

Key insight from the labels: the entity definition makes a different
release year, a different full release date, or a different release
country evidence of a *different issue* even when title, artist and
tracklist are identical (only 2-4% of labeled positives show such a
mismatch, and 0% for year_diff ≥ 2). A hard veto on those three
conditions is applied to the model decision. With this, the pairs
discogs_47917/mbrainz_9882 ("Oh Please! / Brothers", 2010-03-25 vs
2010-01-14) and the Beatles "Yellow Submarine / Eleanor Rigby" (NZ vs US
pressing) are correctly rejected.

Measured on the eval_self lastfm×mbrainz validation split (hard
AL-selected negatives): shipped F1 = 0.725 (R = 0.800) vs sweep best
F1 = 0.738 at threshold 0.6074 — the 0.013 F1 given up buys +0.108
recall, deliberate per the tie-band rule. Note validation recall is
optimistic (labeler shares my embedding blocker) and validation precision
is pessimistic (hard negatives).

Acceptance: model threshold + veto on scored pairs (before any
clustering), then greedy agglomeration by descending score with a
one-record-per-source constraint per cluster (each source lists each
issue at most once).

## Fusion (fused.csv, membership.csv, fusion/provenance.csv)
Deterministic per-cluster rules:
- `name`, `artist`: musicbrainz > discogs > lastfm (source priority);
- `release-date`: source priority (musicbrainz has full dates; lastfm none);
- `release-country`: musicbrainz > discogs;
- `label`, `genre`: majority vote (discogs-only sources);
- `tracks`: the member with the longest tracklist (avoids union noise);
- `duration`: median of available member values.
Singleton clusters are kept for unmatched records (~31.8k entities in
this revision, of which ~4.4k are multi-record clusters).

## Self-measurement and known weaknesses
- Blocking pair completeness is not measurable from my own labels (they
  share the embedding blocker); measured recall on labeled positives = 1.0
  for all three pairs after adding embedding NN blocking, optimistic.
- lastfm×mbrainz is the hardest pair (no date/country evidence, partial
  tracklists and unreliable album durations); shipped val F1 0.725 means
  some wrong merges remain at the chosen operating point.
- Genre exists only in discogs; clusters without a discogs member have no
  genre (taxonomy is treated as exhaustive so no invention). Discogs
  categories with no clear taxonomy parent (Children's, Brass & Military,
  Non-Music) are left empty rather than guessed.
- The issue-veto is a hard rule measured at 2-4% false-rejection risk on
  labeled pairs; rare same-issue pairs with mislisted years/countries are
  lost by design in exchange for removing a systematic different-issue
  false-match family.
