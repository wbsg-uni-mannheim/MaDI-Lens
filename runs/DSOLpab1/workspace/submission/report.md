# Scholarly publication integration

## Scope and reproduction
Only the three supplied source tables, their metadata, and the target schema were used. No independent labels, reference answers, external bibliographic data, or correctness evaluator were available. `work/rebuild.sh` rebuilds every submission file deterministically, without network calls or training, and runs the supplied contract checker. Dependencies needed beyond the supplied Python environment are saved locally in `work/pylibs/`. All output files are written to temporary names and atomically renamed. CUDA was checked and is available, but this pipeline uses CPU sparse retrieval and string comparisons; it does not need a GPU, embeddings, or a pretrained model.

## Final run statistics

- Input records: **182,059** (Crossref 60,749; DBLP 60,591; OpenAlex 60,719).
- Exported and scored candidates: **4,098,117**.
- Initial positive pair decisions: **154,615**.
- Accepted correspondence edges: **154,176**; edges excluded by component constraints: **439**.
- Fused entities: **77,123** (49,406 three-source, 6,124 two-source, 21,593 singleton).
- Entities with no available member title: **40**.

## 1. Schema matching
Explicit, metadata-supported mappings connect source IDs, publication types, titles, author arrays, years, venues, volumes, issues, and page endpoints to their target attributes. Reference and citation counts map from Crossref and OpenAlex only. The target label is consistently `papers`. Publisher, abstract, and topic columns have no target counterparts and are not mapped. Mapping confidences are 1 because the correspondences are explicit in the supplied metadata.

## 2. Normalization
Every source record appears exactly once in its source normalization CSV, with its unmodified native ID in `record_id` and all target attributes in schema order. Authors remain ordered arrays, serialized as JSON; absent arrays and scalar values are empty cells. Text normalization decodes HTML entities, removes complete and trailing incomplete XML/HTML tags, avoids concatenating prose around inline styling, applies Unicode compatibility normalization, unifies typographic dashes, and trims/collapses whitespace. DBLP numeric author-disambiguation suffixes and its terminal bibliographic title period are removed. Source publication-type terminology is translated where necessary. Target integer attributes are serialized without decimal suffixes. The 11 Crossref years outside the target's 2018–2020 domain are withheld from fusion, rather than silently changed to another year; their original years remain available as matching evidence. Page locators preserve their meaningful components: a leading hash is removed and colon separators become hyphens to fit the target's locator syntax. Large numeric article locators are retained rather than mistaken for invalid page counts.

For matching only, additional folded/transliterated title and author representations are constructed. Full venue names are learned for DBLP abbreviations using unambiguous long exact-title anchors. An alias must have at least two supporting observations and at least 80% of its abbreviation's votes. These feature aliases do not rewrite the normalized source values.

## 3. Blocking
The full deduplicated candidate set is the union of these cross-source blocks:

- compact normalized title equality;
- a 32-character compact title prefix;
- sorted author-surname signatures;
- either of the first two normalized full author names and overlapping year windows;
- either of the first two author surname/initial keys and overlapping year windows;
- normalized venue, volume, and a nontrivial first page;
- bidirectional top-six TF-IDF unigram/bigram title neighbors, with cosine similarity at least 0.12, for every source pair.

Title-equality blocks are capped at 200 records; prefix blocks at 100; surname-list blocks at 90; name/year blocks at 150; and venue-coordinate blocks at 60. These bounds avoid common-name/title combinatorial expansion. Each record's top-six retrieval is performed separately against each other source, in both directions, and all retrieved pairs above threshold are exported, not sampled. Source row order and numeric ID proximity are not identity features.

## 4. Pair matching
Every candidate is scored once. Evidence includes compact-title equality, character similarity, title-token containment, title-prefix and main-title/subtitle agreement, surname/initial-compatible author-list agreement, year distance, canonicalized venue similarity, and volume/issue/page agreements and contradictions. Informative exact titles need less supporting evidence than short generic titles. Acronym-only titles can match their expanded main-title/subtitle forms when author evidence is strong. Severely truncated or absent titles require strong bibliographic evidence or a highly agreeing, non-repeated author group in the same year.

Publication-kind, venue, volume, and pagination contradictions veto otherwise plausible pairs. DBLP's local versus proceedings-wide pagination is allowed when page spans agree. Different numbered parts, annual editorial identifiers, errata, preprints versus final publications, and explicitly different publication forms receive additional safeguards. Year differences up to two years accommodate online versus print dating when other evidence supports identity. Scores are deterministic heuristic confidence indicators, not calibrated probabilities. Continuous bibliographic evidence breaks ties between repeated identical titles. All initial decisions are exported before clustering.

## 5. Entity resolution
Initial positive edges are processed by descending confidence with deterministic tie breaking. A component may contain at most one record from each source. Every proposed component merge also checks all cross-component member pairs for hard bibliographic contradictions; an ambiguous bridging record cannot override known incompatible venues, publication kinds, or pagination. Edges violating these constraints are omitted from correspondences. Already-connected positive edges remain actual accepted edges; no extra pairs are invented by transitive closure. Unmatched records become singletons, and every input record has exactly one membership. The representative native ID is used as both the stable fused `_id` and target `id`.

## 6. Fusion and provenance
All fused values come from normalized records in the entity. Default source preferences are:

| Attribute | Preferred source, followed by fallbacks |
|---|---|
| type, authors, publication_year | DBLP; Crossref; OpenAlex |
| title | Crossref; OpenAlex; DBLP |
| journal | Crossref; OpenAlex; DBLP |
| volume, issue | Crossref; DBLP; OpenAlex |
| first_page, last_page | Crossref; OpenAlex; DBLP |
| referenced_works_count, cited_by_count | OpenAlex; Crossref |

A longer member title can replace a strict-prefix truncated title, restoring missing subtitles. A longer compatible author list can replace an incomplete preferred list. For volume, issue, and page endpoints, agreement by two of three populated sources overrides a conflicting preference. A positive reference count is preferred to an otherwise preferred zero when another member supplies one. Publication-year preferences intentionally favor the bibliographic publication year over an earlier indexing/online date; citation-count preferences favor OpenAlex's citation coverage. Optional provenance lists exactly the contributing member records agreeing with each selected value. Missing values remain empty rather than being fabricated, including titles where every member is missing its title.

## 7. Validation and limitations
`python scripts/self_check.py` checks formats and joins, not benchmark correctness. `work/sanity_check.py` additionally checks complete source-ID coverage, uniqueness and source consistency of membership, one-record-per-source components, the entity/membership join, every candidate-to-score row, and every accepted edge's scored-positive status and cluster membership. Forty explicitly author-created source-pair judgments cover acronym expansions, missing subtitles, truncated markup, related but different papers, numbered parts, publication versions, and errata. These judgments are engineering regression tests, not independent ground truth and not an unbiased accuracy estimate.

Diagnostics also inspect cluster sizes, source disagreements, lower-confidence positives, high-scoring negatives, and singleton candidates. No benchmark precision, recall, or fusion accuracy is claimed. Limitations include ambiguous repeated publications with no discriminating metadata, simultaneously missing identifying fields, author-list differences, unresolved source errors, changing citation snapshots, and online/print year conflicts. The one-record-per-source constraint can split genuine within-library duplicates. Blocking caps can omit exceptionally common-name/title combinations. Source preferences remain judgments where the supplied records conflict. Contract validity and reproducibility do not establish semantic correctness.
