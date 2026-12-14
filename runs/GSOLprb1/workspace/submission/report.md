# Product integration

## Entity and data
One entity is one manufacturer's specific hardware configuration, not a family or an offer. All 3,012 source records are retained, using their original ids. Source sizes are 812, 812, 762, and 626. No external product data, benchmark labels, or correctness evaluator was used.

## Schema matching
The source metadata and actual examples establish 25 direct semantic mappings per source. Depth maps to length, video memory is distinct from disk capacity, and model is distinct from manufacturer part number. `sm_mapping.csv` contains all 100 mappings. `work/mapping_inventory.csv` documents transformations. Native identifiers never serve as identity evidence.

## Normalization
The exact per-record inputs to fusion are exported in all four normalization tables. Shared functions canonicalize brand aliases, category names, GPU chipset spelling, PCIe and SATA conventions, USB-IF aliases, memory technology, connector names, colors (including observed multilingual aliases), and form factors. Part-number suffixes remain intact. Numeric values use compact decimal strings without integer `.0` suffixes. Raw TB capacities convert with 1 TB = 1,000 GB; raw GPU MB values convert with 1 GB = 1,024 MB. Dimensions and weight use explicit source unit evidence when available and conservative geometry-based scale heuristics otherwise. Conversions include inches to mm, cm to mm, kg to grams, ounces and pounds to grams. Attached USB-version/capacity text is handled separately. Missing values remain empty. Product type and brand are inferred from source text only when supported.

All three supplied taxonomy files were read. Product type is the schema's closed four-value enum; the other references are partial vocabularies and do not invalidate unlisted hardware terms. `work/taxonomy_plan.json` records policies and `work/taxonomy_coverage.csv` counts recognized versus retained open values. Recognized/nonempty values: {'product_type': '3012/3012', 'memory_type': '761/774', 'interface_type': '1569/1574', 'bus_type': '2285/2286', 'form_factor': '1520/1527', 'brand': '2882/2958', 'color': '359/365'}. Recognition rates measure coverage, not correctness. Original conflicting title/description extractions are not silently replaced with outside facts.

## Blocking
The complete candidate union combines bidirectional top-35 word-TFIDF neighbors, top-35 character-TFIDF neighbors, top-40 embedding neighbors, exact model numbers, brand/model keys, and brand/type/capacity or chipset blocks. Embeddings are cached 256-dimensional text-embedding-3-small vectors made from supplied product fields. No embeddings or network calls are needed on rebuild.

Full cross-source Cartesian size: 3,390,468. Exported candidates: 344,595. Reduction ratio: 89.8364%. Zero-candidate records: 0. Per-record candidate quantiles (min, 25%, median, 75%, 95%, max): [134.0, 191.75, 215.0, 252.25, 334.4499999999998, 545.0]. Per-source-pair counts: {'dataset_1--dataset_2': 61136, 'dataset_1--dataset_3': 60064, 'dataset_1--dataset_4': 55087, 'dataset_2--dataset_3': 60033, 'dataset_2--dataset_4': 55290, 'dataset_3--dataset_4': 52985}. No correctness claim about blocking completeness is possible without independent labels.

## Matching
Requested LLM-teacher committee-guided active-learning labels for all six source pairs. Labels are judgments of the service, not independent ground truth. The saved disjoint stratified split uses seed 8723: 7880 training pairs (1321 positive) and 2627 validation pairs (441 positive). All comparable raw source fields were supplied to the teacher. Validation sampling is candidate-biased, so its recall is optimistic.

The saved CPU CatBoost binary classifier uses 141 interpretable similarity features: TFIDF and embedding cosine, edit and token agreement, identifier overlap (including source-observed part numbers in titles/URLs), numeric tolerances, capacity evidence, and configuration markers. Missing evidence is distinct from agreement. Native record ids are excluded. GPU availability was checked (`True`), but this small classifier does not require GPU execution. Training used early stopping; saved trees: 1781. Validation-selected threshold: 0.45. Validation precision: 0.8881; recall: 0.8639; F1: 0.8759; average precision: 0.9422. These are measurements on our teacher-label split only. The rebuild loads the saved model and never trains.

Every candidate receives a score and pre-clustering binary decision in `matching/scored_pairs.csv`. Pairwise positive decisions: 4,053.

## Refinement and clustering
Merge candidate edges in descending score with deterministic tie-breaking, checking configuration consistency throughout each proposed merge. Observed nearly identical category inventories across sources support a one-record-per-source refinement constraint for these sampled tables; this is not asserted as a universal offer-identity rule. Contradictory capacities (2% tolerance), VRAM, categories, chipset variants, explicit physical form factors, or brands (except the observed HP/HPE alias relationship) cannot be joined through a weak transitive bridge. Unmatched records are singleton entities. `correspondences.csv` contains only accepted scored edges, not cluster-closure pairs.

Final entities: 1,066. Accepted edges: 3,261. Proposed merges excluded by source multiplicity or configuration checks: 792. Cluster size distribution: {'4': 451, '2': 119, '3': 237, '1': 259}. Clusters with within-source multiplicity: 0.

## Fusion
Fuse only the final membership, using exported normalized values. Ignore empties, vote on canonical values, and retain member-supported representatives. Numeric vote groups use 2% relative tolerance; incompatible numeric values are never averaged. Ties use support count, informativeness, and deterministic record/value ordering rather than assumed source accuracy. Model identifiers remain whole strings. Titles and descriptions use informative member representatives; offer-level URL/price/currency use deterministic source-supported values. Every fused attribute has optional cell-level provenance. Entity ids are stable functions of member native ids. `id` in the fused row is its entity id.

Attribute disagreement rates among entities with nonempty evidence are recorded in `work/final_diagnostics.json`; they are diagnostics, not accuracy. No independent fusion labels exist. Known limitations include raw extraction errors, title/description conflicts, incomplete model identifiers, unobserved color or revision distinctions, ambiguous physical dimensions, and the source uniqueness assumption. Fusion may retain an incorrect but supported extraction where member evidence cannot resolve a conflict.

## Validation and reproducibility
`work/audit.json` checks normalized record counts, numeric bounds, category enum, membership coverage, accepted-edge inclusion in candidates, and cell provenance. It found 0 numeric/category violations, 0 provenance problems, and 0 out-of-candidate correspondences. Every one of the 3012 membership records is unique and resolves to a native source id. `scripts/self_check.py` is run after the final revision. It checks contracts and joins, not benchmark correctness.

Run `bash work/rebuild.sh` to regenerate every submission data file and this report with no network, labels request, or training. Writes are atomic via temporary files and rename. Cached embeddings and the saved classifier are included in the workspace.
