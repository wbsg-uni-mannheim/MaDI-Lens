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

A saved **all** classifier ensemble uses 63 evidence features: exact, compact, token and character name similarities; rare-token overlap; acronyms; source-URI/raw-name evidence; cached profile embedding similarity; geographic and industry agreement; founding-year differences; financial ratios; founder-list overlap; and regional/group/holding qualifiers. Missing values are unknown, not agreements. The candidate features are content-keyed and cached.

The training script compared Extra Trees, histogram gradient boosting, random forests, and fixed-weight ensembles. It trained only on a 75% split and selected the ensemble and threshold **0.27** on the disjoint 25% pair-level validation split (seed 1729). The saved estimators are not retrained by rebuild.

Requested teacher labels: **2,216 pairs**, including **-118 positives**; train **1,662**, validation **554**. The FullContact–Forbes request completed (2,016 labels); both DBpedia requests timed out after 7,200 seconds, and their saved 100-pair seed checkpoints were retained. No additional labels or successful completion are claimed for those two requests. Exact label sources are recorded in `work/training_metrics.json`.

On that self-created teacher-label holdout, before analyst overrides and clustering: precision **0.9143**, recall **0.9600**, F1 **0.9366**. These are not benchmark correctness estimates. Labels were actively surfaced by the labeling service; recall is optimistic, the teacher can be wrong, and records may occur on both sides of the pair-level split. The DBpedia source-pair validation samples are especially small. Per-pair validation results: `{"dbpedia:forbes": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "dbpedia:fullcontact": {"f1": 1.0, "pairs": 25, "positives": 8, "precision": 1.0, "recall": 1.0}, "forbes:fullcontact": {"f1": 0.9248554913294798, "pairs": 504, "positives": 84, "precision": 0.898876404494382, "recall": 0.9523809523809523}}`. Blocking retained 394/-118 labeled positives; this is only an optimistic label-retention diagnostic, not measured pair completeness.

Separately, the analyst reviewed **334** source-only pairs (33 accepted, 301 rejected), saved with reasons in `work/pair_overrides.csv`. These are our own judgments, not independent labels, and are not used to train the teacher-holdout models. They address transparent aliases, lookalikes, acronyms, and parent/subsidiary boundaries. Examples include keeping Russian Alfa Group separate from Mexican ALFA, Chinese ICBC separate from the Canadian ICBC profile, US Bayer Corporation separate from German Bayer, and Heineken Holding separate from the operating-company profile. Analyst decisions replace pair scores with explicit high/low confidence values; manually rejected identities also act as clustering cannot-links. The reported classifier validation metrics precede these overrides.

All **591,533** candidate pairs have a saved probability/evidence score and pre-clustering 0/1 decision. **2,761** pairwise decisions are positive. Scores are not asserted to be calibrated population probabilities under active-sampling shift.

## 5. Clustering and refinement

Positive edges are processed in descending score order with deterministic ties. DBpedia and Forbes are individually reported company catalogs: DBpedia has no duplicate raw display names, and Forbes has one record per listed company, so each cluster permits at most one record from each of these sources. FullContact has observed duplicate names/profiles, so compatible duplicate FullContact records may share a cluster. FullContact multiplicity requires strong mutual name compatibility; manually rejected identities cannot be connected indirectly. Rejected competing edges are saved separately in `work/clustering_rejected.csv`. Unmatched records remain represented.

Final accepted edges: **2,033**, by pair: `{"dbpedia:forbes": 574, "dbpedia:fullcontact": 802, "forbes:fullcontact": 657}`. These are actual accepted scored edges, not generated cluster closure. The final membership has **12,162 entities**, including **10,562 singletons**. Cluster-size distribution: `{"1": 10562, "2": 1356, "3": 235, "4": 8, "5": 1}`. Clusters with within-source multiplicity: **16**. Source-combination and coverage diagnostics are saved in `work/diagnostics.json`; no desired cluster count was used to tune decisions.

## 6. Attribute fusion and provenance

Fusion reads the final normalized members, not a stale earlier clustering. It ignores empty values and preserves meaningful numeric zero. Nonempty agreement resolves country, founding year and city first, followed by deterministic source preference. Tie preferences are Forbes then DBpedia then FullContact for country/name/industry/finances, and DBpedia then FullContact for founding, city and founder evidence. A clean FullContact city may complete/replace a compound DBpedia location when the source location supports that city and the country agrees. A source-supported strict superset may complete a partial founder list; contradictory founder lists are not blindly unioned. Other unresolved founder conflicts prefer DBpedia. These source orders are documented heuristics, not measured accuracy weights.

Forbes financial observations are preferred over DBpedia's heterogeneous monetary fields. Different reporting vintages are not averaged. The target's temporal goal is 2016; the supplied metadata describe older observations, so the pipeline uses the available source observations rather than inventing 2016 values or retrieving current profiles. This limits temporal accuracy.

Every populated non-ID fused attribute has member-record provenance in `fusion/provenance.csv` (**60,273 cells**). The audit verifies the chosen value exists in its own normalized member evidence, that every contributor is a member, and that membership joins match fused entity identifiers. Attribute disagreements and missingness are diagnostics, not fusion accuracy.

| Attribute | Populated fused rows | Missing fused rows |
|---|---:|---:|
| name | 12,162 | 0 |
| founded | 10,603 | 1,559 |
| country | 11,903 | 259 |
| city | 10,154 | 2,008 |
| industry | 8,091 | 4,071 |
| assets | 2,494 | 9,668 |
| revenue | 3,764 | 8,398 |
| keypeople | 1,102 | 11,060 |

Disagreeing clusters by attribute: `{"assets": 158, "city": 199, "country": 207, "founded": 151, "industry": 203, "keypeople": 13, "name": 555, "revenue": 280}`.

## 7. Validation, reproducibility and weaknesses

Run `bash work/rebuild.sh`. It regenerates every submission data file and this report atomically, without network access, training or interactive steps. Code, crosswalks, cached embeddings/features, analyst judgments and saved model parameters are all in `work/`. The source files under `task/` are unchanged. Caches are invalidated when normalized evidence or feature revision changes.

`work/diagnose.py` checks full native-ID coverage, candidate/score equality, accepted-edge containment, taxonomy membership, scalar/list/date formats, membership/fusion joins and per-cell provenance. Its current error count is **0**. `scripts/self_check.py` is also run by the entrypoint; it validates the submission contract, not correctness.

Known weaknesses are sparse or misleading FullContact profiles, acronyms and unrelated namesakes, unresolved parent/subsidiary cases without explicit evidence, noncurrent financial data, ambiguous headquarters versus registration countries, malformed monetary units, compound locations and incomplete founder sets. Label-based metrics cannot establish benchmark precision/recall, blocking completeness or fused-value correctness.
