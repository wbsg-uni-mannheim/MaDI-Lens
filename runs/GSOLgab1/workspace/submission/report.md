# Video game integration

## Entity definition and schema alignment
An entity is one game on one canonical platform. All native record ids are preserved. Source metadata and value profiles establish explicit semantic mappings (in `sm_mapping.csv`); sales `units_sold_mm` is intentionally unmapped because the target has no sales attribute. Source ids map to target `id`, while fused ids are stable hashes of member ids. Profiles are in `work/source_profile.json`.

## Normalization
Dates are ISO year-start dates because these inputs provide year precision. Critic scores become integers and user scores remain on 0–10. No unit scaling is needed. Platform aliases are applied symmetrically using the supplied taxonomy (PC/Windows to Windows PC, console abbreviations, Mac and Linux aliases). ESRB K-A maps to E and invalid closed-vocabulary values become missing. Genre aliases use canonical taxonomy labels at appropriate levels; unsupported descriptors are retained because the vocabulary is non-exhaustive. Lists are JSON arrays with stable deduplication. Wikipedia video-game disambiguation suffixes are removed from display titles but original titles and disambiguating years remain matching evidence. Developer company disambiguators are removed, not corporate names. Extracted studio cells that exactly name a known console/OS are treated as missing rather than as developers. Missing fields remain missing. `work/taxonomy_plan.json` records aliases and policy; `work/taxonomy_coverage.csv` measures canonical coverage.

## Blocking
The union contains all cross-source compact-exact titles regardless of platform, symmetric top-12 character TF-IDF title neighbors within platform (2–5 character word-boundary ngrams, minimum cosine .12), symmetric top-8 cached embedding neighbors per platform (minimum cosine .45), and a title fallback for absent platforms. The 256-dimensional embeddings were generated once from a saved normalized source snapshot and are reused without network calls. The full candidate set, not a sample, is exported. Different-platform exact-title candidates remain visible negatives. Diagnostics below are label-free and do not estimate true pair completeness.

## Matching
Interpretable features include normalized title, edit/token similarities, title numbers, alphabetic stems, title-tail similarity, episode/collection markers, year, studio, platform, genres, ESRB and score differences. Comparison titles additionally remove leading Disney, DreamWorks, and Tom Clancy branding without changing the normalized display values. Missing values are unknown, not agreement. LLM-teacher labels are requested for all three source pairs using record-rich inputs and 256-dimensional embeddings; these judgments are not independent ground truth. Available teacher judgments are supplemented by manually reviewed title aliases/sequels and explicit weak-label rules: unambiguous exact-title/platform/date agreement, very different titles, incompatible platforms, and same-title-stem conflicting sequel numbers. Teacher and manually reviewed labels are split together into 25% held-out query-title groups across platforms; rule-derived labels are train-only and exclude titles from both held-out endpoints. This replaces a provisional teacher-only split whose 31 easy seed pairs concealed fuzzy-title errors. Extra Trees, random forest and XGBoost models are compared on that held-out split, with threshold selected by F1 and precision tie-break. The validation JSON identifies partial versus completed teacher artifacts and sample sizes; small seed-only validation is especially optimistic. A saved train-only fitted model is loaded without retraining by rebuild. Platform conflicts and missing platforms are conservative nonmatches. Compact-exact title/platform evidence has a deterministic positive rule unless homonymous source titles exist; these anchors score 1.0 and precede fuzzy edges capped at .999. Same alphabetic title stems with different numeric identities, collection/member mismatches, and individual episode/chapter versus complete-game mismatches are conservative negatives. Year-number aliases such as 2007/07 agree. Manually reviewed optional-number/port exceptions are frozen in work/matching_aliases.csv using train-only examples outside held-out title groups; an exception removes only that veto and never forces a match. Additional manual reviews of weak accepted links supplied clear sequel/expansion/compilation and unrelated-title negatives, and port/branding/regional positives. Their later inclusion in the grouped split makes this an internal development validation set, not a pristine external test. All scores and pre-clustering decisions are exported. Validation details below describe only our own judged sample.

## Refinement and clustering
Repeated same-source DBpedia title/platform projections are consolidated directly, preserving raw disambiguating years; this is important because DBpedia has many Cartesian combinations of developers, dates and genres. Sales duplicates are treated similarly. Accepted cross-source edges are processed by descending confidence. Distinct titles within one source and conflicting platforms block transitive merges. Multiple DBpedia rows for one title are permitted, not arbitrarily discarded by one-to-one matching. Explicit list/series/collection-page records lack individual-game identity and remain singletons rather than being merged across unrelated releases. All records, including unmatched records, receive membership. Correspondences are accepted scored edges, not transitive closure pairs.

## Fusion
Fusion reads the exact normalized cluster members. Scalar values use a source-balanced vote; duplicate projections cannot outvote independent sources. Ties resolve deterministically in Metacritic, sales, DBpedia order, then frequency and lexical value. This is a tie convention, not a claim of measured source accuracy. Genres use set union and supported taxonomy parents. To honor the schema limit of 10 genres, rare overflow lists first drop generic viewpoint/setting descriptors, then use a stable lexical limit. Absent values are not invented, nor are records enriched from other platforms. Provenance identifies supporting members; derived genre parents are supported by their child taxonomy categories. No fusion correctness labels exist.

## Limitations and reproducibility
DBpedia includes aggregate series/list pages, erroneous studios and release-year projections. These cannot always be resolved to individual releases; conservative unmatched groups are retained. Exact-title homonyms and regional naming variants remain difficult. Platforms absent from the non-exhaustive taxonomy remain source-supported strings. The three teacher request commands reached their time limits without final label files, so only the preserved partial seed labels are used; no request was resubmitted. Teacher validation is tiny, candidate-biased and can overstate recall. Manual review and weak-label rules provide development coverage, not independent validation. Some manual examples were selected after inspecting earlier models, so reported held-out metrics remain development estimates. Conservative episode and collection distinctions can miss ambiguous catalog conventions. Genre union can preserve noisy source descriptors. All scripts and frozen model artifacts are local; `work/rebuild.sh` regenerates every submission data file without network or training.

## Blocking diagnostics
```json
{
  "count": 1231067,
  "full_cross_source_universe": 1482952418,
  "reduction_ratio": 0.9991698540121332,
  "method_unique_additions": {
    "exact_title_any_platform": 110563,
    "platform_char_neighbors": 584323,
    "platform_embedding_neighbors": 530973,
    "missing_platform_title": 5208
  },
  "per_source": {
    "dbpedia": {
      "zero_candidates": 12093,
      "candidate_count_quantiles": [
        0.0,
        19.0,
        48.0,
        79.0,
        336.0
      ]
    },
    "metacritic": {
      "zero_candidates": 1,
      "candidate_count_quantiles": [
        0.0,
        38.0,
        69.0,
        132.0,
        587.0
      ]
    },
    "sales": {
      "zero_candidates": 0,
      "candidate_count_quantiles": [
        16.0,
        56.0,
        145.0,
        425.2399999999998,
        1304.0
      ]
    }
  },
  "by_source_pair": {
    "dbpedia--metacritic": 609291,
    "dbpedia--sales": 365878,
    "metacritic--sales": 255898
  }
}
```

## Matching validation
```json
{
  "label_sources": [
    {
      "run": "metacritic_dbpedia-6ddddfa6d699",
      "artifact": "seed_labels_internal.csv",
      "partial": true
    },
    {
      "run": "sales_dbpedia-03320e64e108",
      "artifact": "seed_labels_internal.csv",
      "partial": true
    },
    {
      "run": "sales_metacritic-8f2e5b0e522f",
      "artifact": "seed_labels_internal.csv",
      "partial": true
    }
  ],
  "labels": 15125,
  "teacher_labels": 112,
  "own_manual_labels": 513,
  "rule_derived_train_only_labels": 14500,
  "positive_labels": 4213,
  "train": 14982,
  "validation": 143,
  "validation_positives": 64,
  "validation_label_origins": {
    "manual": 132,
    "teacher": 11
  },
  "split": "25% held-out query-title groups from teacher and manual judgments, seed 42; weak labels train-only and exclude both held-out endpoint titles; model fitted on train only",
  "selected_model": "extra_trees",
  "models": {
    "extra_trees": {
      "threshold": 0.4700000000000003,
      "precision": 0.90625,
      "recall": 0.90625,
      "f1": 0.90625,
      "average_precision": 0.9674420918906812,
      "confusion_matrix": [
        [
          73,
          6
        ],
        [
          6,
          58
        ]
      ]
    },
    "random_forest": {
      "threshold": 0.5200000000000004,
      "precision": 0.9166666666666666,
      "recall": 0.859375,
      "f1": 0.8870967741935484,
      "average_precision": 0.9562455230228665,
      "confusion_matrix": [
        [
          74,
          5
        ],
        [
          9,
          55
        ]
      ]
    },
    "xgboost": {
      "threshold": 0.21000000000000005,
      "precision": 0.9193548387096774,
      "recall": 0.890625,
      "f1": 0.9047619047619048,
      "average_precision": 0.9716035360722847,
      "confusion_matrix": [
        [
          74,
          5
        ],
        [
          7,
          57
        ]
      ]
    }
  },
  "warning": "All labels are own judgments, candidate-biased, not independent ground truth. Manual labels include reviewed model errors and aliases. Metrics include platform/exact-title/variant rules and must not be interpreted as benchmark accuracy."
}
```

## Final diagnostics
```json
{
  "records": 74951,
  "entities": 40278,
  "accepted_edges": 27358,
  "blocked_merges": {
    "same_source_distinct_title": 5208
  },
  "cluster_sizes": {
    "3": 4754,
    "4": 1599,
    "7": 246,
    "1": 23157,
    "10": 70,
    "6": 386,
    "8": 143,
    "2": 8955,
    "14": 10,
    "5": 710,
    "13": 23,
    "15": 19,
    "35": 2,
    "47": 2,
    "48": 1,
    "31": 1,
    "16": 8,
    "42": 1,
    "12": 27,
    "9": 88,
    "45": 3,
    "11": 38,
    "32": 2,
    "43": 1,
    "46": 2,
    "22": 4,
    "44": 2,
    "72": 1,
    "17": 6,
    "25": 1,
    "36": 1,
    "23": 4,
    "26": 1,
    "33": 2,
    "37": 1,
    "21": 2,
    "39": 1,
    "18": 2,
    "20": 2
  },
  "attribute_conflicts": {
    "id": 17121,
    "releaseYear": 7911,
    "developer": 7310,
    "genres": 12497,
    "userScore": 5068,
    "name": 2245,
    "criticScore": 48,
    "series": 104,
    "ESRB": 4,
    "publisher": 1
  },
  "missing_fused": {
    "id": 0,
    "name": 0,
    "releaseYear": 1152,
    "developer": 670,
    "genres": 89,
    "publisher": 32432,
    "platform": 410,
    "criticScore": 19021,
    "userScore": 20736,
    "ESRB": 21280,
    "series": 25882
  },
  "multisource_entities": 11290,
  "platform_conflicting_clusters": 0
}
```

## Exhaustive internal audit
These are format, source-coverage, graph-coherence and provenance checks, not benchmark accuracy measurements. The offline rebuild also runs scripts/self_check.py.
```json
{
  "native_record_coverage": 74951,
  "fused_entities": 40278,
  "membership_complete_unique": true,
  "candidate_pairs": 1231067,
  "scored_pairs_cover_candidates": true,
  "accepted_edges": 27358,
  "all_edges_within_final_clusters": true,
  "all_platforms_coherent": true,
  "all_scalar_fused_values_member_supported": true,
  "provenance_rows": 321386,
  "provenance_member_resolution": true,
  "populated_value_schema_checks": "passed; missing values retained rather than fabricated",
  "max_cluster_size": 72
}
```

## Frozen artifact SHA-256
```json
{
  "work/pipeline.py": "8d8120d6e7c3ad775c95be9ea1c2398c199dc267a2e5ccb1380b2787905220d1",
  "work/normalize.py": "8d81711c54de403a7fc3525815c1a19274b1edb60190e054ad2c9c3a5e6cc574",
  "work/audit.py": "5e420993c0a2533048b8b4b42f500ec56070b5b7a1fd6134ce3576273e88ad13",
  "work/rebuild.sh": "31f6e4635ea880842d34720e932a2b0848725cf97bc0db9a0ea46f30ec652ded",
  "work/matcher.joblib": "646da4b4599be5a496e886c2533d82fbea998f4b84d914867ee0a81801ae3287",
  "work/matching_aliases.csv": "0a658fee4c2e615b97dbc909cd01a9b0b1f5aa18562d513f3087ae0d51be8ae3",
  "work/emb/dbpedia.npy": "ab8994b9cfdcd5d10c5eb24ba2a3658336f50765310b775dc9f96548ab961dcf",
  "work/emb/metacritic.npy": "41f7b642ec83f3e4674398234132eeaa6aeef791414848ccd08acab02f924f2e",
  "work/emb/sales.npy": "f66ba1f2245111ab84e4bdf802b1ad4b97f390753091954b945ea5664825d305"
}
```
