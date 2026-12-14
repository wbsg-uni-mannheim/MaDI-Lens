# Report — papers integration (DBLP + Crossref + OpenAlex)

## Entity definition
One entity = one publication as it appeared in one venue on one occasion.
Cross-library duplicates merge; conference/journal versions stay separate.

## Schema matching (`sm_mapping.csv`)
Rule-based column correspondences, one per source column to the target attribute
(`journal-article→article`, `proceedings-article→inproceedings`, etc. for types).
Crossref `publisher_name` is a weak fallback for `container_title` into `journal`
(score 0.5). All other mappings 1:1 with confidence 1.0.

## Normalization
`submission/normalization/<source>.csv` covers every source record. Types are
mapped into the target enum (unmappable source types are left empty). Authors are
kept as ordered JSON lists of display names; counts and years are integers
(written without `.0`); cells are empty where the source has no value.

## Blocking
Complementary cross-source candidate blocks:
1. rare-title-token blocks (3 rarest title tokens per record, block ≤200),
2. folded-title-prefix blocks (first 40 alnum chars),
3. author+year blocks (first/last author surname prefix + year, ≤60),
4. embedding top-5 cosine blocks over 256-dim source embeddings (|Δyear| ≤ 1).
Result: 11,615,602 candidate pairs (`blocking/candidates.csv`).

## Matching
Features per pair: title-token Jaccard; two author signals (flat token Jaccard
plus a refined greedy name-to-name matching over token sets with initials
support, computed for all pairs with title Jaccard ≥ 0.5); year equality /
|Δyear|; page equality when both present; volume/issue equality; journal
compatibility (token Jaccard ≥ 0.5 or abbreviation-compatible = match,
both present and incompatible = conflict); type compatibility.
Decision rule (validated on 99 LLM-teacher seed labels for the
crossref↔openalex pair): weighted score ≥ 0.75 AND title Jaccard ≥ 0.7.
Penalties: |Δyear| ≥ 2 (−0.15), differing both-present pages (−0.15),
conflicting publication types (−0.35; sources classify the same venue
differently often enough that conflict is only partial evidence, but on the
seed labels every type-conflict pair with identical other metadata that the
teacher rejected had this signature), journal conflict (−0.12).
Validation on the seed labels: precision 1.00 (0 FP), recall 0.93 (2 FN, both
type-conflict cases; 38 additional labeled pairs were all negatives not in the
candidate set — all seed positives are covered by my blocking).
The labeling service stalled mid-run (only one of three source pairs returned
its 99 seed labels; active-learning iterations never started), so the final
matcher is the tuned heuristic rather than a trained classifier.
All 11.6M candidate pairs with scores/decisions are in `matching/scored_pairs.csv`
(before any one-to-one step). `correspondences.csv` holds 45,920 accepted edges
after greedy one-to-one assignment (highest score first, each record used once).

## Fusion
Clusters = connected components of accepted edges → 136,139 entities.
Deterministic rules: longest ordered author list wins (ties by source priority
crossref > dblp > open_alex); reference/citation counts take the max across
members; publication year by majority vote; other attributes by source priority.
`fusion/provenance.csv` records which member record supplied each value.

## Known weaknesses
- Lexical+embedding blocking may still miss heavily rewritten titles.
- Conference/journal twins with equal titles but no page/volume/venue evidence
  remain hard; type-conflict pairs are the main residual error source (both FP
  and FN per the teacher's own inconsistent judgments).
- OpenAlex/Crossref citation counts differ by crawl date; fusion takes the max.
- Self-measured recall on teacher labels is optimistic (candidates overlap).
