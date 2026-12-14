# Product integration

## Schema matching
The four metadata documents and actual columns identify parallel 25-field schemas. Explicit one-to-one correspondences map each source column to the target property, including source `id` to target `id`. Dataset labels are the original file stems.

## Normalization
A deterministic Python pipeline preserves native record identifiers and normalizes HTML, whitespace, numeric representations, manufacturer aliases, storage/VRAM units, physical units when explicitly supported by the listing, interfaces, bus standards, form factors, and translated color names. Storage TB is decimal GB; GPU MB is converted using 1024 MB/GB. Empty source values remain empty unless identifying evidence can be extracted directly from the listing. Source titles and descriptions are retained. The target taxonomies guide canonical product categories and technical terminology; they are not treated as exhaustive lists of permitted hardware.

## Blocking
Candidates are the union of cross-source manufacturer/category blocks, exact catalog-code blocks, and the 40 nearest title/model neighbors under character 3–5-gram TF-IDF. The full deduplicated set is submitted. No cross-source one-to-one constraint is assumed: a source can contain multiple offers of one product configuration.

## Matching and refinement
Rules combine catalog codes, title similarity, manufacturer, capacity, product family, form factor, GPU chipset, board/cooler line, clock edition, and explicit variant indicators. Capacity conflicts reject proposed matches (allowing 2.5% rounding differences); chipset conflicts reject name-based matches, while exact catalog codes take precedence over noisy extracted chipset names. The pre-clustering acceptance threshold is 0.92; cluster merges require every cross-cluster comparison to score at least 0.90. Manufacturer code agreements receive the strongest scores. The scores express rule confidence, not calibrated probabilities. Every candidate receives a score and a pre-clustering decision. Edges are processed in descending confidence with complete-link compatibility checks to avoid transitive chains through ambiguous products. Correspondences contain accepted cross-source edges only, not cluster-closure pairs. All unmatched records are retained as singleton entities.

## Fusion
Each cluster receives a stable identifier derived from its smallest native member identifier. Nonempty normalized attribute values are resolved by case-insensitive majority with deterministic source-order tie breaking; longest source title/description is retained. Native member ids are emitted in membership and per-value provenance. The fused target `id` equals the entity identifier. Price/currency/URL are selected deterministically from member offers and should not be interpreted as market aggregates.

## Validation and limitations
No independent labeled examples, external correctness evaluator, or web lookup were used. Inspections are judgments of the supplied source records, not ground-truth accuracy measurements. The pipeline saves its own record/candidate/edge/entity and cluster-size counts in `work/stats.json`. Contract validation uses `scripts/self_check.py`. Primary weaknesses are incomplete manufacturer codes, vague titles that omit product generations/clock editions, inconsistent multilingual extractions, and physical measurements whose units or axis assignment are ambiguous. Fusion voting cannot correct errors repeated by every listing. Rebuild is offline and deterministic via `work/rebuild.sh`; no GPU/model endpoint is needed (CUDA availability was checked and is true).

## Final run counts

- records: 3012
- candidates: 215568
- pairwise_matches: 3577
- accepted_edges: 3209
- entities: 1262
- cluster_sizes: {1: 478, 2: 223, 3: 238, 4: 289, 5: 15, 6: 9, 7: 3, 8: 3, 9: 1, 11: 2, 13: 1}
