# Papers integration: method per stage

Pipeline: `work/rebuild.sh` runs `work/src/{normalize,blocking,featurize,matching,cluster,fusion}.py`, which takes about 6 minutes on a GPU. The output is deterministic: a rebuild in a fresh copy was byte-identical after sorting.

## Schema matching (`sm_mapping.csv`)
Rule-based one-to-one mapping from source column to target attribute, using the column descriptions in the metadata files (score 1.0). Unmapped columns: crossref `publisher_name` and `abstract_text`, and open_alex `topic_terms`. dblp has no reference or citation counts.

## Normalization (`normalization/*.csv`)
- Strings: HTML/MathML tags are stripped (a tag glued between two word characters becomes a space), entities are unescaped, and whitespace is collapsed. `None`, `null` and empty values become empty cells.
- Titles: the trailing `.` that dblp adds is removed.
- Authors: written as JSON lists, with names trimmed (crossref has leading spaces) and dblp homonym numbers (`Bing Li 0005`) removed.
- Years and counts: integers. Volume, issue and pages are kept as strings, with float artefacts (`1.0` → `1`) removed.
- Type: kept as the source reports it (all values are in the target enum).

## Blocking (`blocking/candidates.csv`, 2.65M pairs)
- Title TF-IDF (char 3-grams over folded tokens). For every source pair and both directions, the top 8 cosine neighbours with similarity ≥ 0.25 are kept (computed on the GPU).
- Second block for records with ≤ 3 title tokens (dblp loses titles at inline markup; crossref/ACM sometimes gives only the acronym): same first or last author key (surname + first initial), year within ±1, skipping blocks with more than 600 records.

## Matching (`matching/scored_pairs.csv`)
A hand-built additive log-odds score; the decision is `score_raw ≥ 2.5`, and the reported score is `sigmoid(raw − 2.5)`.
- **Title:** blend of char ratio and word Jaccard, scaled to [−8, 3.5].
  - Exact folded key: +4.
  - Shorter title is a prefix of the longer, ending at a separator (main title vs. title with subtitle): +2.5.
  - Shorter dblp title truncated elsewhere: +1.
  - Empty title: −1.
  - Leading `RETRACTED` and similar markers are ignored.
- **Authors:** containment of name tokens, (c − 0.5)·6, plus 0.5 if the first author agrees.
- **Bibliographic fields:** agreement or conflict on volume number, issue number, first and last page.
- **Year:** difference penalty (0 / −0.5 / −1.5 / −4). OpenAlex years are often off by 1–2.
- **Venue kind:** conflict penalty −4.5 when one record is a proceedings paper and the other a journal paper. dblp/crossref types and venue-name regexes are used, with exceptions for journals named "Proceedings of the ACM on…", PNAS, PVLDB and similar. This keeps conference and journal versions of the same paper as separate entities, as the brief requires.

I first tried a LightGBM model trained on self-generated weak labels. It only reproduced the labeling rules: same-title-with-subtitle pairs scored 0. I dropped it in favour of the transparent score, which I tuned by reading samples in each score band, among rejected edges, and among the best candidates of singletons.

## Clustering (`correspondences.csv`, `membership.csv`)
Accepted pairs are processed globally in descending score order and merged with union-find. A merge is refused if it would put two records from the same source into one cluster, so the result is one-to-one per source pair. Accepted edges: 156,240.

Clusters: 76,130 in total.
- 50,342 contain all three sources.
- 5,073 are dblp+open_alex and 172 are other pairs.
- 20,543 are singletons. Most of these are crossref records that have no counterpart.

## Fusion (`fused.csv`, `fusion/provenance.csv`)
- **type, year, volume, issue, pages:** majority vote over non-empty values, ties broken by source priority.
  - type: dblp > crossref > open_alex.
  - year: crossref > dblp > open_alex.
  - volume, issue, pages: crossref > open_alex > dblp.
- **title:** majority over the folded key, ties broken crossref > open_alex > dblp. dblp comes last because it truncates titles.
- **authors:** the medoid list, i.e. the list with the highest name-key agreement with the other lists. Ties go to dblp, which has the cleanest full names.
- **journal:** first non-empty of crossref > open_alex > dblp, because dblp uses abbreviations.
- **referenced_works_count, cited_by_count:** open_alex first, then crossref. The target attribute names are OpenAlex's, and the two sources disagree in about 89% of reference counts.

## Known weaknesses
- No ground truth was available. Thresholds and weights are hand-tuned on inspected samples only, and I did not measure precision or recall.
- Records whose dblp title is empty are matched on authors and bibliographic fields alone.
- When the crossref and OpenAlex titles lack the subtitle, the vote prefers the short title.
- Which source each fused attribute should come from (counts, type) is a guess.
