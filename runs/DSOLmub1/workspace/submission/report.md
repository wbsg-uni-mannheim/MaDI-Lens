# Music release integration

## Schema matching
Source metadata and observed CSV values establish the column mappings. The mapping includes each native record identifier and all available target attributes. No external records or reference labels are used.

## Normalization
Retain native record ids exactly. Repair Unicode mojibake, normalize whitespace, remove Discogs numeric artist disambiguators and MusicBrainz retrieval-only title suffixes. Reorder MusicBrainz sort-name artists and remove dangling `feat.` artifacts. Strip Last.fm promotional and `Album:` prefixes and redundant artist-title prefixes. Expand abbreviated Last.fm artists only where the supplied catalogues contain a unique compatible full artist key under the exact normalized title. Normalize country aliases to full names and source genres to the supplied top-level Genre Name taxonomy (the first listed source genre is primary). Parse Python-list track strings into JSON arrays, preserving title order. Treat zero durations and empty lists as missing. Convert durations to integer seconds. Represent partial dates by the first day of the available period; these are imputations rather than independently verified days. All normalization outputs contain every source record.

## Blocking
Union exact normalized title blocks, exact artist blocks, pairs sharing at least two informative track names, and top-12 character-TFIDF neighbors from each other source. Ignore generic tracks and oversized artist/track blocks; retain title retrieval to avoid losing those records. No candidate samples are substituted for the full set. Saved candidate indices and feature arrays are deterministic intermediate artifacts in source row order.

## Matching
The matcher combines title character and token similarity, artist similarity with initial-expansion and component-credit compatibility, track intersection/Jaccard/coverage and count balance, duration differences, date/year agreement, and country agreement. For plausibly related candidates, a one-to-one fuzzy alignment of track names handles spelling, reordered tokens, and boilerplate remaster/album-version suffixes; it preserves distinctions between live, remix, instrumental and other versions. Country, year, duration and track contradictions reduce confidence. Explicit edition descriptors and conflicting volume numbers receive penalties; date conflicts receive extra weight between the two issue-bearing catalogues. Every candidate receives a score and a threshold decision at 0.85 before clustering. Scores preserve fine ranking rather than clipping all strong matches to a common maximum. They are heuristic evidence scores, not externally calibrated probabilities.

## Clustering
First resolve Discogs–MusicBrainz issues in descending score order, then attach Last.fm records using combined scores to the catalogued members. Greedy assignment enforces at most one record from each source per entity, protecting different issues with identical album titles from indiscriminate transitive merging. All directly scored, threshold-positive edges internal to the final assignments are accepted and submitted (including supported triangles), not unscored or threshold-negative closure pairs. Unmatched records remain singletons.

## Fusion
Resolve fields independently. Prefer MusicBrainz for descriptive fields, tracklists and durations; prefer Discogs for labels and genre. Duration agreement among members overrides source preference. Prefer dates more precise than a January 1 default, then MusicBrainz. Retain the chosen member's full tracklist rather than combining incompatible editions. Each fused field has member provenance.

## Validation and limitations
No labeled data or independent evaluator is available, so accuracy cannot be measured internally. Source profiling and direct inspection guide the rules. The supplied sources contain 22,627 Discogs, 4,763 MusicBrainz and 9,865 Last.fm records. Last.fm has 5,263 empty tracklists and 5,230 missing duration cells; MusicBrainz has 487 zero durations and Discogs has 9,734. Manual audits sampled accepted pairs, weakest accepted pairs, high-scoring unmatched alternatives, and competing issues under a shared artist/title. These are qualitative engineering inspections, not independent accuracy estimates. They motivated unsaturated ranking, track-version checks and stronger issue-date conflict handling. Duration disagreements remain especially hard: MusicBrainz sometimes appears to have a partial multi-disc total, while Last.fm frequently has partial tracklists. The contract checker validates formats and internal joins only. Last.fm records with no tracklist or issue information are inherently ambiguous; release dates and countries can conflict across sources. One-record-per-source assignment is a conservative assumption rather than evidence that within-source duplicates are impossible. The GPU was detected but is not needed for this CPU sparse-retrieval pipeline. Rebuild uses only local scripts and cached intermediates, with no network or training.


## Final run counts

```json
{
  "records": 37255,
  "candidates": 713313,
  "decisions": 11664,
  "accepted_edges": 9313,
  "entities": 29562,
  "cluster_sizes": {
    "3": 1662,
    "2": 4369,
    "1": 23531
  }
}
```
