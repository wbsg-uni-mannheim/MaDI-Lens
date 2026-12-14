# Music release integration

## Scope and evidence

An entity is a **specific release issue**, not an album in general. Only the three supplied source tables, their metadata, the target schema and its taxonomy were used. There were no independent matching or fusion labels, no external data lookups, and no evaluator calls. Qualitative record inspections and synthetic tests are the author's judgments, not independent ground truth. CUDA was available (`torch.cuda.is_available()` was checked); this implementation uses CPU text processing and does not require a GPU, pretrained model, training, or an embeddings endpoint.

## 1. Schema matching

Read the source metadata and inspect the records to establish direct column correspondences. All 21 source columns are mapped: native identifiers to `id`; source-specific title, artist, date, country, duration, label, category and track columns to their corresponding target attributes. In particular, MusicBrainz's opaque `Attribute_1`–`Attribute_6` and `Attribute_9` are interpreted using the supplied descriptions. Missing source attributes remain empty. Dataset names are the exact CSV file stems. Native identifiers, including the case of `lastFM_`, are preserved without renumbering.

## 2. Normalization

- Repair Unicode mojibake with `ftfy`, decode HTML entities and normalize whitespace. Use transliterated, punctuation-insensitive keys only for comparison; do not transliterate the displayed output values.
- Remove observed Last.fm advertising prefixes (`Album:`, `[explicit]`, `*popular*`, `- new -`) and an artist prefix when it equals the source artist.
- Remove generic MusicBrainz title annotations `(orig.)`, `(album)` and `(release)`, and incomplete trailing artist annotations `feat.` and `(and others)`. Preserve substantive release modifiers such as live, remix, deluxe and instrumental.
- Remove Discogs artist-number disambiguators. Invert straightforward MusicBrainz surname-first artist credits. Learn unambiguous abbreviated Last.fm artist aliases from exact-title/compatible-artist evidence in the supplied records, then reuse an alias only when its canonical artist is unambiguous. The final run expanded 1,490 artist credits.
- Normalize country aliases to MusicBrainz's long names, including the full United Kingdom and United States names. Preserve release markets such as Europe and UK & US rather than pretending they are individual countries.
- Convert partial dates to full ISO dates using January/first-day defaults; blank dates outside the schema coverage or invalid calendar dates. This padding is an explicit imputation, not evidence that the issue was released on that day.
- Treat zero and invalid durations as missing; serialize positive durations as integer seconds, never floating-point strings.
- Parse Python-literal track lists safely with `ast.literal_eval`, repair the text, remove exact duplicate entries and serialize JSON arrays. Do not mix tracklists during normalization.
- Map Discogs category names into the taxonomy's exact top-level **Genre Name** values. Examples: Electronic → Electronic / Dance; Hip Hop → Hip Hop / Rap; Funk / Soul → R&B / Soul; Reggae → Reggae / Dub; Stage & Screen → Soundtrack / Score. Choose the first mapped category for a multi-category record. The ambiguous Folk, World, & Country composite maps to Folk; Latin and Brass & Military map to World Music; Non-Music maps to Experimental / Avant-Garde. These are lossy judgments forced by a single exhaustive genre field.

Every source record has one row in its normalization file, with the values supplied to fusion. Empty unsupported fields are not fabricated from other releases.

## 3. Blocking

Export the complete deduplicated union of cross-source candidates from:

1. Exact normalized title keys and artist keys; very common artists do not generate unrestricted Cartesian products.
2. Parenthesis-free title cores and artist-initial/title-prefix signatures.
3. Shared informative track titles appearing in at most 45 records.
4. Bidirectional character 3–5-gram TF-IDF neighbors: up to 18 title neighbors per opposite source above cosine 0.28, plus up to 12 title/artist neighbors above 0.30.

Exact title blocks are not truncated, so common titles such as Greatest Hits remain eligible for artist and issue disambiguation. All blocked pairs are scored and submitted; the candidates file is not a sample. Blocking completeness against true matches is unknown because independent labels are unavailable.

## 4. Pair matching

Compute 35 evidence features: character/token title similarity and word containment; abbreviation-aware artist alignment; exact track overlap and fuzzy one-to-one track-title alignment; track count compatibility; duration agreement; release year and precise date agreement; country and release-market overlap; and conflicting edition words or numbers. An isolated coinciding artist initial is not enough to identify an artist. Omitted title words can supply matching evidence without being invented in the output title. Missing metadata does not count as a disagreement.

A deterministic logistic evidence rule rewards compatible identifying text and tracklists, penalizes disjoint countries, distant release years, edition modifiers and substantial tracklist disagreements, and allows a Last.fm tracklist to be incomplete. European and explicitly combined release markets are compared by market overlap rather than exact country equality. An additional local competition penalty lowers a pair when an alternative issue in the same opposite source has materially stronger evidence. This happens before assignment: the submitted score and decision are the contextual pair-level results, not a list restricted to assignment winners.

The decision threshold is **0.80**. These are heuristic confidence values, **not calibrated probabilities**. The threshold and rules were sanity-checked through qualitative source-record audits and the author's synthetic examples; no independently measured precision, recall, or F1 is claimed. Every candidate appears in `matching/scored_pairs.csv`, including all negative decisions.

## 5. Release-level refinement

Use maximum-weight bipartite assignments over connected components, with free unmatched options and log-odds evidence above the decision threshold as the weight. First link Discogs and MusicBrainz, which carry release-date/country information. Then assign Last.fm records to the resulting entities, combining support from both members when available. A Last.fm record cannot join a two-source entity if its other cross-pair has confidence below 0.22.

Each final cluster has at most one record from each source. This prevents transitive chains from collapsing multiple reissues of the same album. All unmatched records become singletons. Correspondences contain only positively decided edges whose endpoints belong to the same final entity; rejected edges and merely implied closure pairs are not added.

## 6. Fusion

Resolve each attribute using actual members of that exact cluster, with stable keyed cluster identifiers:

| Attribute | Default priority |
|---|---|
| name, artist | Discogs, MusicBrainz, Last.fm |
| release-date, release-country | MusicBrainz, Discogs, Last.fm |
| duration, tracks | MusicBrainz, Discogs, Last.fm |
| label, genre | Discogs, then any available source |

A more precise date outranks a first-day/year default. A duration supported by two members within five seconds outranks an unsupported value. Where comparable full tracklists have a much shorter MusicBrainz total, a bounded track-count/duration plausibility rule can select Discogs instead: this addresses apparent totals for only one disc of a multi-disc set. That guard is heuristic, not a reconstruction of missing per-track durations. Exploratory agreement checks showed Last.fm to be the most frequent duration outlier among three-source clusters, supporting its lower default priority.

Tracks come from one preferred member, not a union that could mix editions or add headings and aliases. All supplied label members are retained. Attribute-level provenance records the native members supplying each selected value. Every record appears in membership, including singletons.

## 7. Validation and reproducibility

`work/test_pipeline.py` contains 14 author-written tests for observed text transformations, date/duration handling, abbreviation and edition behavior, release metadata discrimination, maximum-weight assignment, duration consensus, native-id coverage, one-record-per-source clusters, candidate/scored-pair equality and accepted-edge consistency. These tests validate implementation behavior and internal consistency, not benchmark correctness. An additional value-length audit found no target-schema string or track-list length violations. `scripts/self_check.py` is run on the submission and must return `ok: true` with no contract problems.

`work/rebuild.sh` regenerates all outputs from the read-only source inputs, locally saved Python dependencies, and `work/features.npz`. That saved artifact contains the complete final candidate-index pairs and their 35 input-derived features, preserving the final blocking/indexing revision. The rebuild performs normalization, exports all cached candidates, rescoring, assignment and fusion afresh, without reading any existing submission. There are no network calls, model training or manual steps. Every output is written under a temporary name and atomically renamed only after completion. For full re-indexing from the raw sources, run `python -I work/pipeline.py` without `--reuse-features`; this reconstructs the TF-IDF corpus indexes and replaces the feature artifact. The final feature artifact and submission were generated together before the clean-submission rebuild test.

## Known weaknesses

Last.fm frequently has no date, country, duration or tracks. Two same-artist/title issues can therefore be observationally indistinguishable; assignment cannot recover unavailable evidence, and some choices remain uncertain. Cross-source dates and countries can genuinely disagree or contain source errors. Partial tracklists may reflect missing metadata or a distinct edition, which cannot always be distinguished. The one-record-per-source assumption may split genuine duplicates within a source. Broad composite genre categories lose information under the single-valued target taxonomy. Source authority and duration plausibility are reasoned defaults, not independently validated fusion accuracies.

## Final run counts

```json
{
  "source_rows": {
    "discogs": 22627,
    "lastfm": 9865,
    "musicbrainz": 4763
  },
  "normalization_rows": 37255,
  "membership_rows": 37255,
  "candidates": 1137434,
  "scored_pairs": 1137434,
  "pair_decisions": 10728,
  "accepted_edges": 9034,
  "clusters": 29802,
  "cluster_sizes": {
    "3": 1604,
    "2": 4245,
    "1": 23953
  },
  "max_cluster_size": 3,
  "clusters_with_same_source_duplicates": 0,
  "matched_records_by_source": {
    "discogs": 4410,
    "lastfm": 4406,
    "musicbrainz": 4486
  }
}
```
