# Companies integration — reproducible final pipeline

## Scope and evidence

The pipeline integrates all **14,016** supplied records: DBpedia 10,085; Forbes 2,000; FullContact 1,931. It retains unmatched records as singletons. One entity is one individually reported company; a parent, separately listed group member, regional subsidiary or brand is not automatically the same entity. All judgments and transformations use the supplied records, metadata and taxonomies. There is no independent correctness dataset or evaluator in this workspace.

## 1. Schema matching

Source-native identifiers are `entity_uri`, `forbes_url`, and `Attribute_1`, preserved exactly in every join. Explicit field alignments are exported in `sm_mapping.csv`. DBpedia name, founding date, nation, headquarters, sector, assets, annual income and key people map to the corresponding target concepts. The observed `annual_income` magnitudes are annual revenue, not net profit. Forbes company, region, business segment, assets and sales map to name, country, industry, assets and revenue. Forbes `url` is a duplicate of `forbes_url`, not a separate target attribute. FullContact columns 2–6 are company name, country, city, founder evidence and founding date, inferred from types and representative values rather than column position alone. Missing attributes remain missing.

## 2. Normalization

Every source record has a complete target-column row in `normalization/`. Name normalization removes terminal international legal forms and descriptive disambiguators, while preserving meaningful group, holding and geographic distinctions. Unicode comparison copies are transliterated; display names retain source spelling. Corrupt DBpedia display names are repaired only where their own percent-encoded resource URI supplies the spelling.

Countries use the supplied CLDR canonical names, declared aliases, country codes and explicit saved variants. UK component countries are rolled up to the United Kingdom. Ambiguous or noncountry values remain empty. Industries use the supplied GICS **Industry Name**, with subindustry roll-ups and explicit semantic crosswalks in `work/industry_rules.json` and `work/industry_extra.json`. Broad terms such as Manufacturing, Technology and Final good are not forced into an unsupported GICS industry. `work/taxonomy_plan.json` states the closed-vocabulary policy.

| Source | Attribute | Nonempty input | Canonical output | Unmapped |
|---|---|---:|---:|---:|
| dbpedia | country | 10085 | 10082 | 3 |
| dbpedia | industry | 6878 | 6589 | 289 |
| forbes | country | 1929 | 1929 | 0 |
| forbes | industry | 1957 | 1957 | 0 |
| fullcontact | country | 1423 | 1421 | 2 |
| fullcontact | industry | 0 | 0 | 0 |

Dates are ISO dates; year-only evidence uses January 1. Invalid or out-of-schema-range dates are empty rather than fabricated. Literal null strings are empty. Monetary CSV values are already absolute dollars, notwithstanding the Forbes metadata's description of billions: multiplying those numbers again would be wrong. Nonnegative numeric values are rounded to target integers; values outside target bounds are empty. Unspecified units in malformed small DBpedia financial amounts are not guessed.

City cleanup removes state/country attachments and known aliases. Concatenated DBpedia locations are parsed using a country-conditioned gazetteer derived only from simple city observations in these same source tables; administrative regions are excluded. Multiple-location ambiguity is not fully resolvable. Founder strings are parsed safely into JSON arrays, with role-only entries, duplicate names and person-disambiguation parentheses removed. Predecessor-company names remain eligible under the schema.

## 3. Blocking

The candidate set is a union of bidirectional character TF-IDF nearest neighbors (12 per direction), cached profile-embedding neighbors (15/20 by direction), exact normalized/compact/URI-derived names, and shared-token blocks capped at 1,500 pair products per token. Empty keys never create a block. The full union is exported, not sampled.

| Source pair | Possible pairs | Candidates |
|---|---:|---:|
| dbpedia:forbes | 20,170,000 | 257,193 |
| dbpedia:fullcontact | 19,474,135 | 256,831 |
| forbes:fullcontact | 3,862,000 | 77,509 |

Total: **591,533 / 43,506,135** possible cross-source pairs, a **98.64%** reduction. Per-record candidates: minimum 30, median 54, 95th percentile 231, maximum 1022; **0 zero-candidate records**. The embeddings were obtained through the authorized embeddings-only endpoint and are cached row-aligned by source. No endpoint is used during rebuild. GPU availability was checked (`torch.cuda.is_available()` was true), but this pipeline uses CPU estimators and matrix operations.

## 4. Pairwise matching

A saved **all** classifier ensemble (Extra Trees / histogram gradient boosting / random forest weights: `[0.35, 0.45, 0.2]`) uses 63 evidence features: exact, compact, token and character name similarities; rare-token overlap; acronyms; source-URI/raw-name evidence; cached profile embedding similarity; geographic and industry agreement; founding-year differences; financial ratios; founder-list overlap; and regional/group/holding qualifiers. Missing values are unknown, not agreements. The candidate features are content-keyed and cached.

The training script compared Extra Trees, histogram gradient boosting, random forests, and fixed-weight ensembles. Teacher labels were split into disjoint 75% training and 25% pair-level validation sets (seed 1729). It selected the ensemble and threshold **0.21** on validation. The saved estimators are not retrained by rebuild.

A first teacher-only model overgeneralized from easy DBpedia seed negatives to unrelated substring names in the candidate population. The final fit therefore adds **3,024 own training judgments**: 324 reviewed analyst pairs and 2,700 conservative negative pseudo-labels (low full-name/token/URI/profile similarity without acronym support, usually conflicting countries). Half of these rule negatives are sampled randomly and half from the first model's highest-scoring eligible candidates, separately per source pair. Their labels come from our own explicit rules, not from a teacher or independent truth. Every teacher-labeled pair, including all validation pairs, is excluded from this augmentation. Exact added pairs and reasons are saved in `work/training_augmented.csv`. Total fit size: 4,686. This trades sampling-shift errors for a risk of incorrectly rejecting rare aliases; the holdout is still not a population accuracy estimate.

Requested teacher labels: **2,216 pairs**, including **394 positives**; train **1,662**, validation **554**. The FullContact–Forbes request completed (2,016 labels); both DBpedia requests timed out after 7,200 seconds, and their saved 100-pair seed checkpoints were retained. No additional labels or successful completion are claimed for those two requests. Exact label sources are recorded in `work/training_metrics.json`.

On that self-created teacher-label holdout, before analyst overrides and clustering: precision **0.9151**, recall **0.9700**, F1 **0.9417**. These are not benchmark correctness estimates. Labels were actively surfaced by the labeling service; recall is optimistic, the teacher can be wrong, and records may occur on both sides of the pair-level split. The DBpedia source-pair validation samples are especially small. Per-pair validation results: `{"dbpedia:forbes": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "dbpedia:fullcontact": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "forbes:fullcontact": {"f1": 0.9310344827586207, "pairs": 504, "positives": 84, "precision": 0.9, "recall": 0.9642857142857143}}`. Blocking retained 394/394 labeled positives; this is only an optimistic label-retention diagnostic, not measured pair completeness.

Separately, the analyst reviewed **480** source-only pairs (35 accepted, 445 rejected), saved with reasons in `work/pair_overrides.csv`. These are our own judgments, not independent labels. Reviewed pairs outside the entire teacher-label set may also augment training as described above; no teacher validation pair is used for fitting. They address transparent aliases, lookalikes, acronyms, and parent/subsidiary boundaries. Examples include keeping Russian Alfa Group separate from Mexican ALFA, Chinese ICBC separate from the Canadian ICBC profile, US Bayer Corporation separate from German Bayer, and Heineken Holding separate from the operating-company profile. Analyst decisions replace pair scores with explicit high/low confidence values; manually rejected identities also act as clustering cannot-links. The reported classifier validation metrics precede these overrides.

All **591,533** candidate pairs have a saved probability/evidence score and pre-clustering 0/1 decision. **1,650** pairwise decisions are positive. Scores are not asserted to be calibrated population probabilities under active-sampling shift.

## 5. Clustering and refinement

Positive edges are processed in descending score order with deterministic ties. DBpedia and Forbes are individually reported company catalogs: DBpedia has no duplicate raw display names, and Forbes has one record per listed company, so each cluster permits at most one record from each of these sources. FullContact has observed duplicate names/profiles, so compatible duplicate FullContact records may share a cluster. FullContact multiplicity requires strong mutual name compatibility; manually rejected identities cannot be connected indirectly. Rejected competing edges are saved separately in `work/clustering_rejected.csv`. Unmatched records remain represented.

Final accepted edges: **1,644**, by pair: `{"dbpedia:forbes": 407, "dbpedia:fullcontact": 635, "forbes:fullcontact": 602}`. These are actual accepted scored edges, not generated cluster closure. The final membership has **12,501 entities**, including **11,151 singletons**. Cluster-size distribution: `{"1": 11151, "2": 1191, "3": 154, "4": 4, "5": 1}`. Clusters with within-source multiplicity: **16**. Source-combination and coverage diagnostics are saved in `work/diagnostics.json`; no desired cluster count was used to tune decisions.

## 6. Attribute fusion and provenance

Fusion reads the final normalized members, not a stale earlier clustering. It ignores empty values and preserves meaningful numeric zero. Nonempty agreement resolves country, founding year and city first, followed by deterministic source preference. Tie preferences are Forbes then DBpedia then FullContact for country/name/industry/finances, and DBpedia then FullContact for founding, city and founder evidence. A clean FullContact city may complete/replace a compound DBpedia location when the source location supports that city and the country agrees. A source-supported strict superset may complete a partial founder list; contradictory founder lists are not blindly unioned. Other unresolved founder conflicts prefer DBpedia. These source orders are documented heuristics, not measured accuracy weights.

Forbes financial observations are preferred over DBpedia's heterogeneous monetary fields. Different reporting vintages are not averaged. The target's temporal goal is 2016; the supplied metadata describe older observations, so the pipeline uses the available source observations rather than inventing 2016 values or retrieving current profiles. This limits temporal accuracy.

Every populated non-ID fused attribute has member-record provenance in `fusion/provenance.csv` (**61,274 cells**). The audit verifies the chosen value exists in its own normalized member evidence, that every contributor is a member, and that membership joins match fused entity identifiers. Attribute disagreements and missingness are diagnostics, not fusion accuracy.

| Attribute | Populated fused rows | Missing fused rows |
|---|---:|---:|
| name | 12,501 | 0 |
| founded | 10,696 | 1,805 |
| country | 12,177 | 324 |
| city | 10,274 | 2,227 |
| industry | 8,201 | 4,300 |
| assets | 2,509 | 9,992 |
| revenue | 3,812 | 8,689 |
| keypeople | 1,104 | 11,397 |

Disagreeing clusters by attribute: `{"assets": 143, "city": 113, "country": 54, "founded": 88, "industry": 122, "keypeople": 12, "name": 308, "revenue": 232}`.

## 7. Validation, reproducibility and weaknesses

Run `bash work/rebuild.sh`. It regenerates every submission data file and this report atomically, without network access, training or interactive steps. Code, crosswalks, cached embeddings/features, analyst judgments and saved model parameters are all in `work/`. The source files under `task/` are unchanged. Caches are invalidated when normalized evidence or feature revision changes. `work/verify_rebuild.py` performs an additional absent-`submission/` rebuild and exact SHA256 comparison of every generated file, including this report, recording the result in `work/rebuild_verification.json` and retaining a declared-output snapshot.

The supplied self-label scorer also logs a post-override/clustering diagnostic in `work/metrics_log.jsonl`. This is not independent validation: analyst review overlaps some held-out pairs, and its result must not be substituted for the pre-override classifier metrics above. Its optional revision-snapshot helper was unavailable (`ModuleNotFoundError: revisions`); our own earlier revision snapshots are retained under `work/revisions/`.

`work/diagnose.py` checks full native-ID coverage, candidate/score equality, accepted-edge containment, taxonomy membership, scalar/list/date formats, membership/fusion joins and per-cell provenance. Its current error count is **0**. `scripts/self_check.py` is also run by the entrypoint; it validates the submission contract, not correctness.

Known weaknesses are sparse or misleading FullContact profiles, acronyms and unrelated namesakes, unresolved parent/subsidiary cases without explicit evidence, noncurrent financial data, ambiguous headquarters versus registration countries, malformed monetary units, compound locations and incomplete founder sets. Label-based metrics cannot establish benchmark precision/recall, blocking completeness or fused-value correctness.
