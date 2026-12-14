# Music release integration

## Entity and schema alignment
An entity is a specific issue, not a general artist/title album. All source records are retained, including unmatched singletons. Source-native IDs are used in every join. Metadata and observed examples establish the direct semantic mapping exported in `sm_mapping.csv`; source identifiers map to `id`. MusicBrainz has no label or genre contributor; Last.fm has no date, country, label or genre contributor. Those values remain missing rather than being inferred from column order.

## Normalization
`work/normalize.py` applies Unicode/mojibake repair, HTML decoding, whitespace cleanup, source-aware artist sort-name inversion and removal of Discogs numeric artist disambiguators. Artist abbreviation expansions are not invented. Presentation wrappers are removed from titles, while remix, live, deluxe, bonus and edition descriptors are retained. Original inputs remain read-only. Comparison keys alone are case-folded and accent/punctuation-insensitive.

Dates are converted to ISO dates; missing month/day in partial source dates is represented as January/first day, an explicitly uncertain convention rather than newly observed precision. Missing and zero durations are empty, positive seconds are integral, and values over the schema maximum are missing. Python-list track strings are parsed safely, text-normalized and emitted as JSON lists; empty lists become missing. Multi-label imprints retain `|` serialization.

The exhaustive genre taxonomy is read from `Music_Genres_Taxonomy.csv`, column `Genre Name`. The first source genre is treated as primary; Electronic → Electronic / Dance, Hip Hop → Hip Hop / Rap, Funk / Soul → R&B / Soul, Reggae → Reggae / Dub, Stage & Screen → Soundtrack / Score. The broad Folk, World, & Country tag is approximated as Folk. Unsupported Non-Music and Children's tags are not forced into the closed vocabulary. Country aliases are expanded consistently, preserving compound release markets. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` record the choices and coverage.

## Blocking
The full candidate union combines exact normalized titles, exact normalized artists, rare track-name anchors, bidirectional character TF-IDF nearest neighbors for joint artist/title and title alone, and bidirectional 256-dimensional embedding neighbors over source-supported release evidence. Empty keys do not form blocks. Embeddings were generated once through the provided endpoint and saved, aligned with original source row order. Rebuild is offline. All candidate pairs are cross-source, deduplicated, and exported without truncation. Counts, contributions and degree diagnostics appear below. These are label-free diagnostics, not measured blocking recall.

## Entity matching
Pair evidence includes normalized title and artist edit/token/partial similarities, artist initials, track set overlap and fuzzy overlap, track count and order, duration agreement, year/date/country comparisons, edition-token conflict, embedding cosine and source pair. Missing evidence is explicit, not agreement. Labels were requested separately for all three source pairs through the supplied teacher service; they are fallible source-only judgments and not independent ground truth. The Discogs–MusicBrainz run returned 1,500 labels (300 positives), and Discogs–Last.fm returned 2,163 labels (299 positives). MusicBrainz–Last.fm timed out harness-side after 7,200 seconds; its completed source-native seed checkpoint supplies 100 labels (30 positives), not a full active-learning run. Local waiting processes also reached their initial 30-minute limit and were resumed against the same request IDs, without duplicate submissions. Saved training/validation splits are disjoint and stratified by source pair and label. A CatBoost depth-five classifier is trained on 75% of labels with early stopping on the remaining 25%; per-pair thresholds maximize precision-biased F0.8 on that validation split. The validated model is retained without retraining on validation. The final model configuration and held-out metrics are recorded below; candidate-conditioned validation recall cannot estimate global blocking recall.

All scored candidates, including negatives and alternative matches, appear in `matching/scored_pairs.csv`. Its decision precedes clustering constraints. `correspondences.csv` contains accepted graph edges, not cluster-closure pairs.

## Clustering and refinement
Process positive edges in descending score with deterministic ID tie-breaking. To avoid collapsing neighboring issues, a cluster cannot contain two records from the same source. This is supported particularly by Discogs' many artist/title duplicates that differ by year, market or tracklist, but may leave genuine source duplicates separate. A three-source bridge cannot join incompatible explicit MusicBrainz/Discogs release markets or years differing by more than two. Clusters are at most size three; unmatched records are retained. The one-per-source assumption is conservative for sparse or duplicated Last.fm results and is a known limitation.

## Fusion
Fuse only final cluster members. Empty values do not vote. Choose the modal canonical value; text votes use punctuation/order-insensitive word keys, tracks vote by case-insensitive sets. Dates first prefer the most precise raw source date (full calendar date over a year or year-month); other ties use MusicBrainz, Discogs, then Last.fm, and native ID. This is a deterministic heuristic, not an empirically established accuracy ranking: MusicBrainz supplies structured release data, while Last.fm often has absent or partial tracklists and abbreviated artist strings. Do not average incompatible duration totals or union competing editions' tracklists. Labels are the union of supported label tokens. Every output value has member-record provenance in `fusion/provenance.csv`; IDs select the preferred member identifier, distinct from deterministic cluster `_id`.

## Diagnostics and reproducibility
`work/rebuild.sh` regenerates normalization, mapping, candidates, model scores, membership, accepted edges, fused values, provenance, diagnostics and this report without network or training. The saved model and embeddings are run artifacts, not external answer data. The provided self-check verifies IDs, formats and joins; it does not establish correctness. No reference solutions, hidden evaluation files or external music metadata were used. GPU availability was checked and was true, but the feature model and blocking use CPU execution.

Known limitations: partial dates have imputed first-day precision; broad multi-genres lose secondary tags; sparse Last.fm rows often cannot identify a specific issue; same-content reissues without edition identifiers are intrinsically ambiguous; teacher labels may treat album-level similarity as release identity.

### Blocking diagnostics
```json
{
  "contributions": [
    [
      "name_key",
      64328
    ],
    [
      "artist_key",
      17551
    ],
    [
      "rare_track",
      101147
    ],
    [
      "joint",
      677822
    ],
    [
      "title",
      207436
    ],
    [
      "embedding",
      813559
    ]
  ],
  "count": 1881843,
  "by_source_pair": {
    "discogs__lastfm": {
      "candidates": 823637,
      "all_pairs": 223215355,
      "zero_candidates": 0,
      "degree_quantiles": [
        16.0,
        36.0,
        80.0,
        274.0,
        2583.0
      ]
    },
    "discogs__musicbrainz": {
      "candidates": 720316,
      "all_pairs": 107772401,
      "zero_candidates": 0,
      "degree_quantiles": [
        15.0,
        32.0,
        98.0,
        365.0,
        2140.0
      ]
    },
    "lastfm__musicbrainz": {
      "candidates": 337890,
      "all_pairs": 46986995,
      "zero_candidates": 0,
      "degree_quantiles": [
        15.0,
        34.0,
        80.0,
        184.45999999999913,
        461.0
      ]
    }
  },
  "records": 37255
}
```
### Matching configuration and validation
```json
{
  "thresholds": {
    "discogs__lastfm": 0.3370129797803297,
    "discogs__musicbrainz": 0.3970414528901208,
    "lastfm__musicbrainz": 0.34800517584641166
  },
  "validation_metrics": {
    "discogs__lastfm": {
      "n": 541,
      "positive": 75,
      "threshold": 0.3370129797803297,
      "precision": 0.7611940298507462,
      "recall": 0.68,
      "f1": 0.7183098591549296,
      "average_precision": 0.776450195586772
    },
    "discogs__musicbrainz": {
      "n": 378,
      "positive": 78,
      "threshold": 0.3970414528901208,
      "precision": 0.6268656716417911,
      "recall": 0.5384615384615384,
      "f1": 0.5793103448275863,
      "average_precision": 0.6770617725958957
    },
    "lastfm__musicbrainz": {
      "n": 25,
      "positive": 8,
      "threshold": 0.34800517584641166,
      "precision": 1.0,
      "recall": 1.0,
      "f1": 1.0,
      "average_precision": 1.0
    }
  },
  "n_labels": 3776,
  "n_positive": 642,
  "tree_count": 376,
  "features": [
    "name_ratio",
    "name_tokens",
    "name_set",
    "name_partial",
    "artist_ratio",
    "artist_tokens",
    "artist_set",
    "artist_partial",
    "artist_initial",
    "name_exact",
    "artist_exact",
    "tracks_jaccard",
    "tracks_containment",
    "tracks_count_ratio",
    "tracks_count_delta",
    "tracks_fuzzy",
    "tracks_base_jaccard",
    "tracks_present",
    "duration_abs",
    "duration_rel",
    "duration_present",
    "year_delta",
    "date_exact",
    "country_equal",
    "dates_present",
    "countries_present",
    "embedding",
    "pair_discogs_lastfm",
    "pair_discogs_musicbrainz",
    "pair_lastfm_musicbrainz",
    "name_length_ratio",
    "artist_length_ratio",
    "track_order_equal",
    "duration_close",
    "title_edition_conflict"
  ],
  "feature_importance": {
    "name_ratio": 3.2482985182440607,
    "name_tokens": 4.8420660440157555,
    "name_set": 1.1596527485573704,
    "name_partial": 1.5754368987675846,
    "artist_ratio": 2.5796476205386156,
    "artist_tokens": 1.5854668785160744,
    "artist_set": 3.5906999410225824,
    "artist_partial": 3.777694415327666,
    "artist_initial": 2.328703255945748,
    "name_exact": 0.5342032343811359,
    "artist_exact": 0.07652171326716195,
    "tracks_jaccard": 2.5871733227272884,
    "tracks_containment": 2.429594388648947,
    "tracks_count_ratio": 5.8875566131134285,
    "tracks_count_delta": 5.754229421529834,
    "tracks_fuzzy": 3.621394624834095,
    "tracks_base_jaccard": 1.9156618892547164,
    "tracks_present": 0.22503084329496822,
    "duration_abs": 11.52898453187881,
    "duration_rel": 8.090221449201357,
    "duration_present": 0.03814279846725411,
    "year_delta": 5.810480518672074,
    "date_exact": 4.843551490743218,
    "country_equal": 5.5154726070077595,
    "dates_present": 0.543197150343159,
    "countries_present": 1.100864871116517,
    "embedding": 6.281244509440196,
    "pair_discogs_lastfm": 0.013829411069116752,
    "pair_discogs_musicbrainz": 0.08251957727470642,
    "pair_lastfm_musicbrainz": 1.5406630826632188,
    "name_length_ratio": 1.9389839379301295,
    "artist_length_ratio": 2.0038027296921177,
    "track_order_equal": 1.6303252607639167,
    "duration_close": 1.0213909221067083,
    "title_edition_conflict": 0.2972927796427298
  }
}
```
### Final integration diagnostics
```json
{
  "records": 37255,
  "entities": 31895,
  "accepted_edges": 5991,
  "precluster_positive_pairs": 6959,
  "cluster_sizes": {
    "3": 1046,
    "2": 3268,
    "1": 27581
  },
  "rejected": {
    "same_source_competition": 873,
    "issue_conflict": 95
  },
  "multi_source_clusters": 4314,
  "attribute_disagreements": {
    "id": 4314,
    "duration": 1828,
    "release-date": 367,
    "tracks": 2851,
    "name": 1641,
    "artist": 1572,
    "release-country": 14
  },
  "fused_nonempty": {
    "id": 31895,
    "name": 31895,
    "artist": 31895,
    "release-date": 22654,
    "release-country": 24016,
    "label": 22627,
    "genre": 22330,
    "tracks": 27546,
    "duration": 18536
  }
}
```
