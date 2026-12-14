---
name: blocking
kind: knowledge
description: Construct complementary candidate sets and inspect label-free coverage and computational cost.
---

# Blocking

Blocking limits comparisons; matching decides identity. Inspect source sizes and
compute the full cross-source comparison count before choosing how many
candidates to keep. Preserve source-native ids and explicitly identify each
source pair.

Combine complementary approaches appropriate to the data: reliable shared keys,
normalized token blocks, type/brand/specification keys, sorted neighborhoods or
nearest neighbors over token or character similarity. Union and deduplicate their
candidates. Avoid blocking on a field that is mostly missing or incompatible
across sources; missing keys must not create a giant all-null block.

Measure candidate counts by source pair, per-record candidate-count distributions,
zero-candidate records, largest blocks, duplicate pairs and reduction ratio.
Inspect whether one source or entity category is almost completely excluded.
Add a conservative fallback for sparse records where justified. Compare alternate
blocking methods' overlap and unique contributions to see what they miss.

Your labels come from candidates the labeler's own blocking surfaced, so they
cannot measure blocking recall: the share of labeled matches your candidates
keep is an optimistic check, not pair completeness. The labeling response also
returns full row-aligned embeddings, which make a useful nearest-neighbor
blocker. Never claim PC from your own matching predictions.

Export the complete candidate set, then confirm every correspondence belongs to
it. After normalization or key changes regenerate candidates and all downstream
artifacts. Keep blocking simple enough to rerun quickly.
