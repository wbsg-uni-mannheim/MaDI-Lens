# Music release integration

## Entity and schema mapping
One entity is a particular release issue, not an abstract album or recording. All native record IDs are preserved. Metadata and inspected column contents establish the mappings in `sm_mapping.csv`. There are 37,255 input records. No external data, reference solutions, or evaluation artifacts were used.

## Normalization
Whitespace and Unicode are cleaned and conservative encoding repairs applied without introducing replacement characters. Verified MusicBrainz `(album)`, `(release)`, `(orig.)` suffixes and Last.fm `[explicit]`, `- new -`, `*popular*`, `Album:` tags and matching artist prefixes are removed. MusicBrainz sort names are reordered; dangling `feat.` and Discogs numeric disambiguators are removed. Artist initials are not expanded without source evidence. Tracks are parsed as Python literals and serialized as JSON arrays with source-supported spelling, preserving version annotations. Labels remain pipe-separated when multiple labels occur.

Durations are integer seconds, with zero and values outside 1–86400 treated as missing. Countries use explicit aliases to the names observed in MusicBrainz; multi-country release markets are preserved. Dates use ISO calendar format. Bare years and year-month values are completed with January 1 or day 1; their original precision is retained for matching/fusion. This completion is an explicit uncertainty, not evidence of the exact historical date.

The exhaustive genre taxonomy uses only the `Genre Name` column. The first source-listed genre is primary and explicit aliases map Electronic, Hip Hop, Funk/Soul, Reggae and Stage/Screen to taxonomy headings. The broad Folk/World/Country source category is mapped to Folk, and Latin to World Music; Non-Music, Children's, and Brass & Military are left missing rather than forced into unrelated genres. Coverage and unmapped values are recorded in `work/taxonomy_coverage.csv`, `work/taxonomy_plan.json`, and `work/normalization_stats.json`.

## Blocking
Candidates are the deduplicated union of bounded exact title blocks, artist blocks, rare shared track titles, bidirectional character-TFIDF neighbors and bidirectional 256-dimensional embedding neighbors. Blank keys never form blocks. Embeddings were obtained from the permitted embeddings endpoint and cached; rebuild has no network calls.

There are 2,432,970 candidates among 377,974,751 possible cross-source pairs (reduction ratio 0.99356). Counts and degrees are in `work/blocking_stats.json`. The full candidate set is submitted, not a sample. These diagnostics are not a measurement of pair completeness.

## Matching
{
  "method": "CatBoost classifier over interpretable pair features, CPU; fitted only on training split",
  "teacher_request_ids": [
    "a2d9c4720489",
    "ca8cbc4293dd",
    "bec35b1644c6",
    "37219b77ad10",
    "d65c79256dd2",
    "e7788e3e8f23"
  ],
  "teacher_label_files": [
    "work/teacher_seed_snapshot.csv"
  ],
  "teacher_labels": 234,
  "teacher_positives": 30,
  "own_manually_reviewed_labels_used": 124,
  "all_nonweak_labels": 358,
  "train_labels": 281,
  "train_positives": 88,
  "val_labels": 77,
  "val_positives": 19,
  "split": "deterministic 80/20 hash of smaller-source native record ID, separating alternatives",
  "self_judged_weak_training_examples": 9930,
  "weak_training_positives": 3200,
  "weak_example_weight": 0.15,
  "manual_example_weight": 3.0,
  "threshold": 0.4999999999999999,
  "threshold_selection": "maximize F1 on our generated-label validation split; precision then proximity to 0.5 break ties",
  "validation_metrics": {
    "threshold": 0.4999999999999999,
    "precision": 1.0,
    "recall": 1.0,
    "f1": 1.0,
    "predicted_positive": 19
  },
  "validation_average_precision": 0.9999999999999998,
  "iterations": 486,
  "feature_importance": {
    "title_ratio": 1.203165783775208,
    "title_token_sort": 1.2296744332009666,
    "title_token_set": 1.1808961453585891,
    "title_partial": 0.10616716378412991,
    "title_exact": 0.2515867195412282,
    "title_compact_exact": 0.211513913316953,
    "title_jaccard": 9.62780829224142,
    "title_overlap": 2.989359828358185,
    "title_base_ratio": 0.1084457222036898,
    "title_base_exact": 0.06999312186827963,
    "title_len_ratio": 0.04214388356977895,
    "title_numbers_jaccard": 0.04480176210691558,
    "artist_ratio": 1.7626727088325644,
    "artist_token_sort": 0.7605209681071088,
    "artist_token_set": 3.808174742945262,
    "artist_partial": 1.5528640790660853,
    "artist_exact": 0.0,
    "artist_base_exact": 2.5174794099527002e-11,
    "artist_jaccard": 2.214257833196323,
    "artist_overlap": 2.153625284797967,
    "artist_alignment": 1.1741792915132472,
    "artist_len_ratio": 0.05460999153039276,
    "tracks_present": 1.6991990529145293,
    "track_intersection": 0.0909273407212029,
    "track_jaccard": 0.7922509228752042,
    "track_overlap": 0.9554729029307722,
    "track_f1": 0.9738520704606273,
    "track_same_count": 0.0,
    "track_count_difference": 0.016653829237159374,
    "track_min_count": 1.1919696953085714,
    "track_max_count": 0.09555805674986352,
    "track_text_ratio": 4.325244906577696,
    "track_text_token_set": 0.9249815964017751,
    "track_token_jaccard": 1.575136709109402,
    "first_track_ratio": 0.37757271395515524,
    "last_track_ratio": 2.7402318859903527,
    "track_raw_set_exact": 0.18190290061986583,
    "track_base_jaccard": 0.46786754507604533,
    "track_base_overlap": 0.1658201966753307,
    "track_base_f1": 0.5924969333197838,
    "non_title_shared_tracks": 0.1525182525844621,
    "informative_shared_tracks": 0.4545136148659957,
    "single_track_title_redundancy": 0.03779324842490877,
    "duration_present": 0.0,
    "duration_diff": 0.06968283588474536,
    "duration_relative_diff": 0.5310807271976755,
    "duration_ratio": 0.11032494272322098,
    "duration_within5": 8.41413045068826e-06,
    "duration_within30": 0.0,
    "dates_present": 0.06271815194710158,
    "year_difference": 5.157278181948525,
    "year_equal": 0.1048177113599735,
    "date_equal": 0.013901892422014216,
    "month_equal": 0.0,
    "min_date_precision": 0.08216890254188731,
    "country_present": 14.200794091026612,
    "country_equal": 0.7395964514802047,
    "country_compatible": 13.329111185355774,
    "embedding_cosine": 4.014478277865391,
    "title_cosine": 5.299945382276615,
    "artist_cosine": 0.5965907924965271,
    "pair_dl": 0.09733719364250036,
    "pair_dm": 2.8611922490636235,
    "pair_lm": 0.0,
    "title_lfreq": 0.42480392771932535,
    "title_rfreq": 0.4857014291416289,
    "artist_lfreq": 0.5353384757372186,
    "artist_rfreq": 1.0287992274643512,
    "title_tribute_conflict": 0.0027486061931616857,
    "title_live_conflict": 0.41104174856441045,
    "title_extended_conflict": 0.025698684996349207,
    "title_remix_conflict": 4.610631736680906e-05,
    "track_live_conflict": 0.09185480595943803,
    "track_base_min_count": 0.43428375727185903,
    "title_numeric_conflict": 0.9302298031338687
  },
  "labeled_positive_block_retention": 1.0,
  "caution": "All labels are generated judgments, including our manual reviews and low-weight rule labels. Validation excludes weak labels but is selected and not independent benchmark ground truth; recall is optimistic.",
  "validation_by_source_pair": {
    "discogs:lastfm": {
      "n": 13,
      "positives": 5,
      "threshold": 0.4999999999999999,
      "precision": 1.0,
      "recall": 1.0,
      "f1": 1.0,
      "predicted_positive": 5
    },
    "discogs:musicbrainz": {
      "n": 29,
      "positives": 7,
      "threshold": 0.4999999999999999,
      "precision": 1.0,
      "recall": 1.0,
      "f1": 1.0,
      "predicted_positive": 7
    },
    "lastfm:musicbrainz": {
      "n": 35,
      "positives": 7,
      "threshold": 0.4999999999999999,
      "precision": 1.0,
      "recall": 1.0,
      "f1": 1.0,
      "predicted_positive": 7
    }
  }
}

Six teacher-label requests were submitted (three broad, then three likely-overlap subsets after early queries yielded few positives); only completed returned labels and an explicitly saved snapshot of completed seed judgments from our own current requests enter training. The snapshot is joined from the broker's saved prefiltered-left row indices and requested right-table indices back to native IDs; positive examples were inspected to verify the alignment. Unfinished calls supply no labels, and the fitted model, labels and seed-snapshot metadata are frozen for offline rebuild. An explicit set of pairs was also manually reviewed from catalog conflicts, incomplete track lists, sparse records and title-discrepancy audits; ambiguous reviews were skipped. Counts of labels actually used are above, and the judgments and rationales are saved in `work/manual_labels.csv`. Low-weight deterministic judgments supply additional high-evidence positives and clear negatives, including explicit issue conflicts, the same artist with different album titles, different compilations with partial track overlap, tribute/live/expanded issues, explicitly different numbered parts, and the same generic single title by different artists. Accepted-edge discrepancy review motivated these contrast categories; generated-label validation remains a small selected sample, not independent evidence of generalization. These weak examples are training-only and excluded for held-out smaller-source record IDs; they are never validation truth. Manual and teacher labels are split before training. Manual review and weak-label rules are our own judgments, not independent ground truth. Features compare title and artist edit/token/character similarities, abbreviation-compatible artist tokens, exact and fuzzy track-list evidence, duration differences, date precision and differences, country agreement/market compatibility, and cached embedding cosine. Track comparison additionally uses parenthesis/bracket-stripped names to tolerate descriptive subtitles, while retaining the full version-specific features and original output names. Separate title flags distinguish tribute/karaoke, live, expanded/deluxe/anniversary, and remix annotations, and track-level live-annotation disagreement supplies performance evidence. A missing edition annotation alone is not sufficient for a rule-generated negative: changed programs or different credited performers provide the additional contrast. The number of distinct base track names prevents treating many remixes of one song as a multi-song program. Disjoint explicit title numbers (including terminal Roman numerals) supply a numbered-issue contrast. Shared tracks other than the release title and rare informative track counts distinguish independent track evidence from a single whose lone track simply repeats its title. Missing evidence is explicit, not treated as agreement. Every candidate's score and pre-cluster 0/1 decision is exported.

## Refinement and clustering
Edges are processed in descending score, with deterministic native-order tie breaks. At most one row per source is assigned to a cluster, to avoid bridging multiple neighboring Discogs issues through an underspecified Last.fm album. Two catalog records with disjoint known country/market sets or release years separated by at least two years cannot be merged, including through a third source. Multi-country markets and Europe are allowed to overlap their member countries; a broad market is not treated as a contradictory country. All unmatched records are retained as singleton entities. This conservative one-row-per-source policy can undermerge genuine duplicate source rows; some issue distinctions are unresolvable because format/catalog number are absent. Accepted edges, not transitive closure, are exported.

## Fusion
Fusion operates on final memberships and normalized source values. Nonempty canonical votes are used for text/countries/genre, with deterministic Discogs, MusicBrainz, Last.fm tie order. Labels are set-unioned. Track lists are selected whole by exact case-insensitive list-set support, then completeness, then deterministic source order; they are not unioned. Duration is a source-supported value with most agreement within five seconds (MusicBrainz first on ties), never an average. Dates prefer effective precision (first-day/year placeholders are less specific when a more detailed date competes), then original precision and agreement, then MusicBrainz on ties. This placeholder heuristic can be wrong for genuine first-of-month releases. Identifiers are selected source-native values. Per-value provenance is included. Source priority is a transparent tie-break heuristic, not a measured source-accuracy claim.

## Diagnostics and limitations
Final integration diagnostics:
```json
{
  "entities": 30135,
  "records": 37255,
  "accepted_edges": 8597,
  "pairwise_positive_decisions": 9947,
  "cluster_size_histogram": {
    "3": 1508,
    "2": 4104,
    "1": 24523
  },
  "rejected_edges": {
    "same_source_alternative": 1245,
    "issue_conflict": 105
  },
  "attribute_disagreement_clusters": {
    "id": 5612,
    "duration": 3064,
    "release-date": 801,
    "tracks": 4063,
    "name": 2199,
    "artist": 1954,
    "release-country": 86
  },
  "fused_nonempty": {
    "id": 30135,
    "name": 30135,
    "artist": 30135,
    "release-date": 22007,
    "release-country": 23417,
    "label": 22627,
    "genre": 22425,
    "tracks": 25850,
    "duration": 17002
  },
  "multi_source_records": {
    "discogs": 4122,
    "lastfm": 4203,
    "musicbrainz": 4407
  }
}
```

Saved `work/match_review_summary.json` and `work/match_review.json` contain low-evidence accepted edges, plausible rejected pairs, random accepted samples and three-source bridge inspections. A subthreshold third pair is inspected rather than automatically severed: missing fields, abbreviated titles and transliterated credits can give asymmetric pair scores even in a coherent cluster. The contract checker validates IDs, format, joins and artifact consistency, not correctness. Teacher judgments, if used, are our own generated labels, not benchmark ground truth; their selection makes measured recall optimistic. No independent blocking recall or fusion accuracy is available. Partial track lists can be indistinguishable from bonus-track editions, and transliterated credits, regional issues and performance annotations remain sources of identity uncertainty. Validation has been reused during feature and contrast-category diagnosis, so its reported scores should not be read as an unbiased generalization estimate.

## Reproduction
Run `bash work/rebuild.sh` from the workspace. It regenerates all submission data and this report from supplied tables, saved embedding arrays and the saved matching model, with no network access or training.
