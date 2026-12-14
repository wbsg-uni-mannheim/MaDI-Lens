# Music release integration — method report

Pipeline: `work/rebuild.sh` → `sm_mapping.py`, `normalize.py`, `block.py`, `features.py`, `match.py`, `fuse.py`
(all in `work/scripts/`). Saved artifacts used at rebuild: `work/emb/*.npy` (text-embedding-3-small, 256-d, of
name+artist+tracks), `work/model.txt` (LightGBM). Training (`train.py`, `relabel.py`) is not part of rebuild.

## Schema matching
Rule-based, from the metadata descriptions plus value inspection (all three sources have self-describing metadata).
discogs: title_str→name, performer→artist, pub_dt→release-date, origin_loc→release-country, duration, imprint→label,
category→genre, tracks_track-name→tracks. lastfm: album_title, band, album_length, tracks. musicbrainz: Attribute_2..6, 9.
Id columns → id. Score 1.0 for all of them.

## Normalization (symmetric across sources)
- Text: mojibake repaired with ftfy (MusicBrainz has "Ã©"-style errors), whitespace collapsed.
- name: lastfm "Artist -  Title" prefix removed. Injected MusicBrainz suffixes `(album)`, `(orig.)` and `(release)` removed.
- artist: Discogs disambiguators ` (n)` and `*` removed. MusicBrainz sort-names ("Numan, Gary", "CNK, The") reordered
  when there are exactly two comma parts. MusicBrainz ` (and others)` and trailing ` feat.` removed.
- release-date: YYYY → YYYY-01-01 and YYYY-MM → YYYY-MM-01 (the sources already use the -01-01 convention). Dates
  outside 1900-01-01..2016-12-31 are dropped.
- release-country: Discogs short names mapped to the ISO-style names MusicBrainz uses (UK, Russia, South Korea, …).
  Market labels (Europe, UK & Europe, …) kept as they are; the schema allows them.
- genre (exhaustive taxonomy, column "Genre Name"): the first Discogs genre that maps is used. Rock, Pop, Jazz, Blues and
  Classical map to themselves; Electronic→Electronic / Dance, Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap,
  Reggae→Reggae / Dub, Stage & Screen→Soundtrack / Score, Latin→World Music, and Folk, World, & Country→Folk (a judgment call).
  Non-Music, Children's and Brass & Military are left unmapped (empty if nothing else maps). About 99.3% of Discogs records get a genre.
- duration: integer seconds; 0 and out-of-range values become missing. tracks: JSON list. label: Discogs `|` list kept as is.
- Coverage is written to `work/taxonomy_coverage.csv`.

## Blocking
Run per source pair (mb–discogs, mb–lastfm, lastfm–discogs). The candidate set is the union of top-10 neighbours in both
directions from three methods: embedding cosine, TF-IDF char-3gram on the title, and TF-IDF words on artist+title (GPU
matrix products). That gives 1.57M candidates out of about 378M possible pairs. All teacher-labelled positives from the
three labeling runs (1,124 pairs) are in the candidate set, and their candidate rank is ≤ 15 (this measure is optimistic).

## Matching
- Labels come from three committee-guided labeling runs, one per source pair (about 1.5k pairs each, about 375 positives each).
- Inspection showed systematic teacher errors. The teacher rejects lastfm copies that have abbreviated artists ("Linkin P.")
  or dropped title words even when tracklists and durations are identical, and it rejects Discogs issues whose dates differ
  only by placeholder precision.
- I therefore apply my own correction (`relabel.py`): a pair is forced positive when titles match (token-set ≥ 95), the
  artists are compatible (including initials), the tracklist and/or duration agree, and there is no date or country conflict.
  This flipped 485 of 4.7k labels, almost all of them mb–lastfm. Those are my judgments, not ground truth.
- Matcher: LightGBM over 32 features. These cover title and artist fuzzy similarity, artist initial compatibility, date
  equality and year difference, country equality, duration absolute and relative difference, track count difference,
  tracklist Jaccard/containment/fuzzy similarity, embedding cosine, and per-record rank and gap of the candidate.
- Hash-based disjoint train/val split. Results on val with the model trained on the train split only, before 1:1:
  - Against my corrected labels: mb–dg F1 0.78, mb–lf 0.96, lf–dg 0.80.
  - Against the raw teacher labels: mb–dg 0.72, mb–lf 0.60, lf–dg 0.77.
- Final model retrained on all labels. Decision threshold 0.3, chosen after 1:1: lower thresholds gain mb–dg recall, and
  precision on these hard, committee-selected negatives is a lower bound.
- `scored_pairs.csv` holds every candidate with its score and the pre-1:1 decision.

## Clustering
- Greedy one-to-one per source pair (score-descending). Then union-find over the accepted edges, allowing at most one
  record per source in a cluster; a merge that would put two records of one source together is skipped.
- Reason: the entity is a specific release. Discogs contains many issues of the same title, and lastfm cannot tell them
  apart (no date or country), so the lastfm–discogs teacher labels are many-to-many. 1:1 keeps only the best-supported issue.
- Result: 6,714 accepted edges (mb–dg 2,619; mb–lf 2,226; lf–dg 1,869). 31,292 entities: 1,198 three-source clusters,
  3,567 pairs, 26,527 singletons.
- Validation after 1:1 and clustering (final model, which also saw val, so optimistic): P 0.90 / R 0.88 against my
  corrected labels; P 0.61 / R 0.83 against the raw teacher labels.

## Fusion
Per attribute, member values are grouped by the comparison key (token-sorted text, case-insensitive track set, label set,
duration within ±5 s). The group with the most member support wins. Ties are broken by source priority, and the
representative value comes from the highest-priority source in the winning group.
- Priorities: name and artist discogs > musicbrainz > lastfm (lastfm has abbreviations and dropped words).
  Date and country musicbrainz > discogs. Tracks and duration musicbrainz > discogs > lastfm (lastfm durations disagree
  with the other sources by a median of about 180 s on exact title matches). Label and genre come from discogs only.
- release-date: specific dates (not -01-01 placeholders) are preferred over year-only placeholders.
- Provenance is in `fusion/provenance.csv`.

## Known weaknesses
- Teacher labels are noisy; my corrections are rule-based, so the "own labels" scores are partly circular.
- Choosing between Discogs issues with the same title (date, country or label differences) remains the main error source for mb–dg.
- The genre mapping for "Folk, World, & Country" is a judgment call. Year-only dates are emitted as YYYY-01-01.
- lastfm-only records keep their noisy titles and abbreviated artists, because there is no other evidence to fix them.

## Note on the shipped vs. sweep-best gap
`eval_self.py sweep` reports a higher F1 for the raw pre-1:1 decisions at about the same threshold (0.318). The gap
(shipped R 0.83–0.88 vs 0.98) comes entirely from the one-to-one and one-record-per-source steps. They drop the extra
positives of the many-to-many lastfm–discogs and multi-issue mb–discogs labels. This is deliberate: under the entity
definition (one specific issue), a lastfm or MusicBrainz record can correspond to only one Discogs issue, and a
labeling-sample F1 that rewards linking every issue does not reflect the target.
