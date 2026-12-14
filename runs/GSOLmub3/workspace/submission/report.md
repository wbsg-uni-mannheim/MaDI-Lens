# Music release integration

## Scope and reproducibility
One entity is a specific release issue, not an album work. All 37,255 source rows retain native identifiers and are represented exactly once, including unmatched singletons. `work/rebuild.sh` regenerates every submitted data file from source tables, saved complete candidate/feature intermediates, saved embeddings, and (when available) saved classifiers; it performs no network access or training, including no TF-IDF refit. A SHA-256 manifest binds the intermediates to the exact pipeline, source tables, schema, taxonomy, and embeddings. `work/pipeline.py --stage all` is the development entrypoint that freshly recomputes those intermediates. Outputs are written to temporary files and atomically renamed. Source tables are never modified.

## Schema matching
Metadata descriptions, actual column types, examples, and missingness establish all correspondences. `rec_uid`, `item_code`, and `Attribute_1` map to `id`; release titles, performers, country, release date, duration, imprint, category, and tracklists map by meaning. Last.fm has no date, country, label, or genre; MusicBrainz has no label or genre. These remain missing rather than being imputed during normalization. All source columns contribute. Detailed source profiles (non-null counts, null rates, physical types, semantic targets, and examples) are in `work/source_profile.json`; `work/mapping_inventory.csv` records every transformation and its rationale.

## Normalization
Unicode/encoding repair, whitespace canonicalization, and source-native ids are applied symmetrically. Comparison keys additionally ignore case, punctuation and diacritics, without destroying displayed edition qualifiers. Synthetic Last.fm title decorations (`Album:`, `*popular*`, `[explicit]`, `- new -`), redundant exact artist prefixes, and MusicBrainz suffixes `(album)`, `(release)`, `(orig.)` are removed. MusicBrainz inverted sort names are restored to display order when structurally recognizable. Real remix, live, deluxe, and other issue qualifiers remain.

Durations are already seconds in all three metadata files; zero and out-of-domain durations are missing. Tracklists are parsed with `ast.literal_eval` (never `eval`) and serialized as JSON arrays. Partial release dates are expanded with month/day 01; this is a documented precision convention, not evidence of an observed January release. Countries are harmonized to long-form aliases while regional release markets remain valid. Genres use only the exhaustive `Genre Name` column of the supplied taxonomy: aliases map Electronic to Electronic / Dance, Hip Hop to Hip Hop / Rap, Funk / Soul to R&B / Soul, Reggae to Reggae / Dub, etc. For multi-genre source values, the first recognized source-ordered genre is primary; unsupported categories remain empty. This loses the original broad Folk/World/Country distinction. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` document choices and coverage. Materialized normalized tables are reloaded by subsequent stages.

## Blocking
The complete union includes normalized exact artist/title/tracklist blocks, independent title and artist character-TFIDF neighbors, and bidirectional 256-dimensional embedding neighbors. Empty keys never block together; generic tracklists and extremely large exact blocks are excluded from that blocking view, not from other views. No candidate is dropped merely to fit an output size. Embeddings were obtained through the provided embeddings endpoint and saved locally. Counts and degree distributions are label-free diagnostics, not measured pair completeness.

```json
{
  "discogs:lastfm": {
    "candidates": 918563,
    "full_cross_product": 223215355,
    "reduction_ratio": 0.9958848574731788,
    "contributions": {
      "embedding": 478967,
      "_title": 339231,
      "_artist": 96633,
      "exact_artist": 225,
      "exact_title": 3226,
      "exact_tracktext": 281
    },
    "left_zero": 0,
    "right_zero": 0,
    "left_degree_quantiles": [
      12.0,
      37.0,
      54.0,
      97.0,
      324.0
    ],
    "right_degree_quantiles": [
      30.0,
      65.0,
      161.0,
      453.0,
      2030.0
    ]
  },
  "discogs:musicbrainz": {
    "candidates": 743302,
    "full_cross_product": 107772401,
    "reduction_ratio": 0.9931030394321455,
    "contributions": {
      "embedding": 348885,
      "_title": 339635,
      "_artist": 54275,
      "exact_artist": 0,
      "exact_title": 0,
      "exact_tracktext": 507
    },
    "left_zero": 0,
    "right_zero": 0,
    "left_degree_quantiles": [
      12.0,
      31.0,
      39.0,
      71.0,
      281.0
    ],
    "right_degree_quantiles": [
      31.0,
      115.0,
      274.0,
      799.3200000000015,
      2038.0
    ]
  },
  "lastfm:musicbrainz": {
    "candidates": 383572,
    "full_cross_product": 46986995,
    "reduction_ratio": 0.9918366347965006,
    "contributions": {
      "embedding": 222150,
      "_title": 138417,
      "_artist": 22967,
      "exact_artist": 0,
      "exact_title": 0,
      "exact_tracktext": 38
    },
    "left_zero": 0,
    "right_zero": 0,
    "left_degree_quantiles": [
      12.0,
      32.0,
      54.0,
      175.0,
      742.0
    ],
    "right_degree_quantiles": [
      30.0,
      68.0,
      130.0,
      267.0,
      412.0
    ]
  }
}
```

## Entity matching
Pair features include title/artist edit and token similarities; ordered token alignment allowing full-name/initial matches; artist comparison copies without database numeric suffixes; exact, fuzzy, informative, and order-sensitive tracklist agreement and track counts; duration agreement and difference; calendar-year/date agreement; country agreement; missingness; and embedding similarity. Artist abbreviations are not blindly expanded in displayed normalization: even an apparently unique full-name expansion can corrupt genuine stage names. Missing values are unknown, not agreements. Release-specific evidence is separate from generic album title agreement. Explicit disjoint release markets or known release years more than one year apart cap the match score at 0.001, rather than collapsing a reissue into the original album; broad/composite market labels are expanded only for compatibility comparisons, not fused output. This conservative gate can miss true links when a source country or year is wrong. The teacher labeling service is used only to create our own judgments; its labels are not independent ground truth. Matching configuration:

```json
{
  "models": [
    "matcher_17.cbm",
    "matcher_29.cbm",
    "matcher_43.cbm"
  ],
  "threshold": 0.77,
  "features": [
    "title_ratio",
    "title_sort",
    "title_set",
    "title_exact",
    "title_jaccard",
    "title_length_ratio",
    "artist_ratio",
    "artist_sort",
    "artist_set",
    "artist_exact",
    "artist_jaccard",
    "artist_length_ratio",
    "tracks_left",
    "tracks_right",
    "track_jaccard",
    "track_fuzzy",
    "track_sequence",
    "track_count_ratio",
    "track_count_difference",
    "track_first",
    "track_last",
    "duration_both",
    "duration_ratio",
    "duration_difference",
    "duration_exact5",
    "year_both",
    "year_difference",
    "date_exact",
    "country_exact",
    "left_jan1",
    "right_jan1",
    "embedding",
    "various_artist",
    "title_words_left",
    "title_words_right",
    "tracks_min",
    "tracks_max",
    "source_left",
    "source_right",
    "artist_initial_alignment",
    "artist_initial_containment",
    "artist_core_ratio",
    "title_stopword_ratio",
    "informative_shared_tracks",
    "informative_track_jaccard",
    "track_order_exact",
    "track_order_fuzzy",
    "country_market_overlap",
    "date_precision_left",
    "date_precision_right"
  ],
  "label_sources": [
    "work/partial_labels/556a70baa1f1.csv",
    "work/partial_labels/8622262b6432.csv",
    "work/partial_labels/87c8ee4e6ea5.csv",
    "work/manual_judgments.csv"
  ],
  "training_pairs": 277,
  "validation_pairs": 85,
  "split": "stable SHA-256 pair partition, about 75/25 train/validation; salt 2026; labels never affect partition; no train-pair overlap; adding labels never moves existing pairs",
  "model": "three CatBoost classifiers, depths 5/6/7, seeds 17/29/43, learning rate .035, logloss early stopping 120; mean probability",
  "label_collection": "Completed own requests when available; otherwise explicitly frozen valid streamed seed judgments from those same own requests. Internal row indices are converted through the run-specific CSVs to native ids. Additional manual judgments with per-pair rationales inspect ambiguous scores, incomplete tracklists, and distinct numbered or remix issues; they use the same stable pair partition. Both are own labels, not independent truth. The manually reviewed sample is development-selected and not an unbiased test. No live labeling dependency at rebuild.",
  "duplicate_teacher_labels": "Repeated pair judgments use majority label, with unresolved ties negative; correlated judgments are not independent truth.",
  "issue_constraints": {
    "country": "Known disjoint release markets reject; Europe and explicit market combinations expand for overlap.",
    "year": "Known release years more than one year apart reject.",
    "conflict_probability_cap": 0.001
  }
}
```

Self-labeled held-out measurements (not benchmark correctness):

```json
{
  "all_labels": 362,
  "positives": 80,
  "train": 277,
  "validation": 85,
  "validation_positives": 17,
  "selected": {
    "threshold": 0.77,
    "precision": 1.0,
    "recall": 0.9411764705882353,
    "f1": 0.9696969696969697
  },
  "average_precision": 0.9529411764705884,
  "roc_auc": 0.9472318339100345,
  "interpretation": "Own teacher and explicit manual judgments on development-selected candidates, not independent truth; blocking recall is optimistic.",
  "issue_gate_conflicts_with_teacher_positives": 1,
  "raw_classifier_at_selected_threshold": {
    "precision": 1.0,
    "recall": 1.0,
    "f1": 1.0
  },
  "source_pairs": {
    "discogs:lastfm": {
      "n": 29,
      "positives": 3,
      "precision": 1.0,
      "recall": 1.0,
      "f1": 1.0
    },
    "discogs:musicbrainz": {
      "n": 28,
      "positives": 9,
      "precision": 1.0,
      "recall": 0.8888888888888888,
      "f1": 0.9411764705882353
    },
    "lastfm:musicbrainz": {
      "n": 28,
      "positives": 5,
      "precision": 1.0,
      "recall": 1.0,
      "f1": 1.0
    }
  }
}
```

The submitted scored-pairs file contains every candidate and its pre-clustering decision, including rejected pairs. End-to-end checks on the same held-out own teacher/manual judgments distinguish candidate retention, pair decisions, accepted edges, and final cluster closure:

```json
{
  "validation_pairs": 85,
  "validation_positives": 17,
  "candidate_retention_all": 0.9411764705882353,
  "candidate_retention_positive": 1.0,
  "preclustering_decisions": {
    "tp": 16,
    "fp": 0,
    "fn": 1,
    "precision": 1.0,
    "recall": 0.9411764705882353,
    "f1": 0.9696969696969697
  },
  "accepted_edges": {
    "tp": 15,
    "fp": 0,
    "fn": 2,
    "precision": 1.0,
    "recall": 0.8823529411764706,
    "f1": 0.9375
  },
  "same_final_cluster": {
    "tp": 15,
    "fp": 0,
    "fn": 2,
    "precision": 1.0,
    "recall": 0.8823529411764706,
    "f1": 0.9375
  },
  "interpretation": "Own teacher/manual-label split only, selected during development; candidate retention is optimistic, not measured blocking recall. Accepted edges and cluster closure are distinct."
}
```

These teacher judgments and the focused request selection are correlated with the features; additional manual judgments in `work/manual_judgments.csv` were selected by inspecting ambiguous model scores and have explicit per-pair rationales. Both kinds are our own labels. The manual review exposed different compilations, numbered volumes, remix issues, and a five-track English single versus a ten-track English/Finnish double-disc issue despite identical recorded durations. Validation is development-selected, not independent benchmark correctness; pair partitioning remains stable, but record-level overlap and using earlier model scores for sample selection can make the measurements optimistic.

## Refinement and clustering
Positive edges are considered in descending score with deterministic id tie-breaks. Discogs and MusicBrainz remain source-exclusive to prevent a sparse Last.fm title from bridging multiple issues. An observed exception permits rich Last.fm duplicates only when normalized title, artist core, complete ordered nonempty tracklist, and nonzero duration are identical. Sparse Last.fm duplicates remain separate. Before joining larger clusters, any scored cross-link below 0.15 vetoes the merge; unknown cross-links are not treated as negative. Same-component accepted edges are retained; source-conflicting merges are rejected. These are conservative issue-level assumptions, not proven universal uniqueness constraints; some genuine within-source duplicates can therefore remain separate. All rejected alternatives remain available in scored candidates, and rejected positive edges are logged in `work/cluster_rejected.csv`. Cluster identifiers are stable hashes of sorted native member ids. Correspondences contain accepted edges, not all closure-implied pairs.

## Fusion
Fusion reads final membership and normalized member values only. Text and country values use normalized majority vote with a deterministic source-order tie-break, not learned claims of source accuracy. Dates prefer supported non-placeholder month/day values in the majority year. Duration is an observed value with most support within 5 seconds; unsupported numerical averages are avoided. Labels are source-supported set unions. Tracklists choose a template by modal member track-count, breaking ties toward completeness, then align other lists by maximum-weight track-title assignment. Near-equivalent spellings vote within each slot (case-insensitive), with deterministic source-order tie-breaks. This avoids a naive union introducing both a misspelling and its corrected version. No unsupported tracks are invented, but unresolved edits and source omissions remain possible. Genre is a controlled canonical member value. Every nonempty fused cell has member-id provenance in `fusion/provenance.csv`.

## Diagnostics and limitations
```json
{
  "records": 37255,
  "clusters": 30077,
  "accepted_edges": 8707,
  "positive_pair_decisions": 10328,
  "rejected_edges": 1621,
  "cluster_sizes": {
    "3": 1583,
    "2": 3997,
    "1": 24492,
    "4": 5
  },
  "source_combinations": {
    "discogs+lastfm+musicbrainz": 1570,
    "discogs+musicbrainz": 1360,
    "discogs": 18563,
    "discogs+lastfm": 1116,
    "discogs+lastfm+lastfm": 13,
    "discogs+lastfm+lastfm+musicbrainz": 2,
    "discogs+lastfm+lastfm+lastfm": 3,
    "lastfm": 5619,
    "lastfm+musicbrainz": 1521,
    "musicbrainz": 310
  },
  "attribute_disagreements": {
    "tracks": 4174,
    "name": 2280,
    "release-date": 803,
    "artist": 1964,
    "duration": 3156,
    "release-country": 93
  },
  "fused_nonempty": {
    "id": 30077,
    "name": 30077,
    "artist": 30077,
    "release-date": 22003,
    "release-country": 23409,
    "label": 22627,
    "genre": 22466,
    "tracks": 25659,
    "duration": 16859
  }
}
```
Materialized-output audit:

```json
{
  "normalization_nonempty": {
    "discogs": {
      "id": 22627,
      "name": 22627,
      "artist": 22627,
      "release-date": 20393,
      "release-country": 22027,
      "label": 22627,
      "genre": 22466,
      "tracks": 22627,
      "duration": 12892
    },
    "lastfm": {
      "id": 9865,
      "name": 9865,
      "artist": 9865,
      "release-date": 0,
      "release-country": 0,
      "label": 0,
      "genre": 0,
      "tracks": 4602,
      "duration": 4552
    },
    "musicbrainz": {
      "id": 4763,
      "name": 4763,
      "artist": 4763,
      "release-date": 4450,
      "release-country": 4015,
      "label": 0,
      "genre": 0,
      "tracks": 4763,
      "duration": 4276
    }
  },
  "invalid_normalized_cells": [],
  "native_ids_unique": true,
  "all_records_represented": true,
  "each_record_exactly_once": true,
  "cluster_ids_exactly_aligned": true,
  "provenance_resolves_to_actual_members": true,
  "all_nonempty_cells_have_provenance": true,
  "unsupported_fused_values": [],
  "issue_conflict_panel": {}
}
```

These are coverage, density, graph, provenance-support, and disagreement measurements, not fusion accuracy. The supplied checker validates contracts and joins, not identity correctness. No reference mappings, judged fusion values, external answers, or evaluation artifacts were used. Ambiguous short/common titles, sparse Last.fm rows, copied metadata, same-title release issues, fuzzy track differences, and day-01 date conventions remain limitations. GPU availability was checked and was true; embedding search and tabular matching do not require it.

## Offline rebuild verification
A test temporarily removed `submission/`, unset both embedding API environment variables, and executed the complete declared rebuild. Every regenerated CSV was byte-identical by SHA-256, including complete candidates and scores. The proof in `work/reproducibility.json` matches the current pipeline, classifiers, and submitted CSVs.
