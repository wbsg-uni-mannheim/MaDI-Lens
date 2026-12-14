# Papers integration — method report

Sources: crossref (60,749), dblp (60,591), open_alex (60,719). Pipeline scripts in `work/`, entrypoint `work/rebuild.sh`
(normalize → blocking → features → match → cluster → fuse). Training (`work/train.py`) is run offline; the saved model
`work/cache/model_pooled.json` is used by rebuild.

## Schema matching
Rule-based, by meaning and verified on sample values (`work/normalize.py`, `MAP`). All source columns that carry a target
attribute are mapped (score 1.0). Not mapped: crossref `publisher_name`, `abstract_text`; open_alex `topic_terms`
(no target attribute). dblp has no reference/citation counts.

## Normalization
- `'None'`/null/empty → empty cell; whitespace collapsed; integers without `.0` (dblp pages were floats).
- type: kept the source value when it is in the target enum (all observed values are).
- title: dblp trailing period removed; HTML entities (`&amp;`) unescaped. Markup (MathML) kept as in source.
- authors: JSON list, leading spaces stripped (crossref), dblp homonym suffixes (` 0001`) removed.
- journal: HTML entities unescaped; dblp abbreviations kept (they are only used as fallback in fusion).
- volume/issue/pages: en-dash → hyphen; strings otherwise unchanged.

## Blocking
Per source pair (dblp–crossref, dblp–open_alex, crossref–open_alex), union of
(a) OpenAI text-embedding-3-small (256-d; title+authors+venue+year) exact cosine kNN, k=10 in both directions,
(b) char-3gram TF-IDF title kNN, k=10 both directions, (c) exact normalized title key (blocks ≤5).
≈4.93M candidate pairs (~1.64M per pair, reduction ratio ≈99.95%). Exact-title pairs missed by the embedding kNN: 1/1/17,
all recovered by TF-IDF. Inspection of singleton records' top candidates showed genuinely unrelated papers.

## Matching
Features (`work/features.py`): title ratio/token-set/partial/length-ratio/exact/prefix, colon-prefix (subtitle dropped)
flags, author token overlap / last-name overlap / fuzzy full-name string, year diff, venue similarity, volume/issue/page
equality (missing = −1), type flags, embedding cosine, per-record rank features. Title/author folding removes markup,
"RETRACTED ARTICLE:" prefix, diacritics and unicode hyphens.

Labels: the harness LLM teacher, 1,500 dblp–open_alex pairs (375 pos) plus 100 seed labels each for dblp–crossref and
crossref–open_alex (the latter two full runs timed out in the harness). A further dblp–crossref run (800 pairs, 200 pos) completed. In total 2,413 teacher labels, 2,281 inside my candidate set.
**Teacher bias found and corrected**: the teacher rejected 773 pairs that are the same publication but where OpenAlex
types a conference paper as `article`, or reports the online-first year (same volume/pages), or drops the subtitle.
Correction rule (documented in `train.py`): teacher-negative pairs with (title ratio > 0.9 or colon-prefix title) AND
author-token overlap > 0.7 AND (year diff ≤ 1, or ≤ 2 with equal volume) AND no conflict on volume/issue/first page → relabelled positive.
These corrected labels are my own judgment, not ground truth.

Model: one pooled XGBoost (300 trees, depth 4) with source-pair indicators; hash split 75/25 train/validation;
threshold chosen on validation. Validation (25% hash split, 570 pairs): threshold 0.60, P 0.988 / R 1.000 / F1 0.996 (dblp–open_alex P 0.992 R 1.0; dblp–crossref P 0.987 R 1.0; crossref–open_alex 20 pairs, all correct). Validation is optimistic (teacher-surfaced pairs, and the relabel rule
is feature-defined). Post-model veto: if both author lists are present and clearly disagree (token overlap < 0.25 and fuzzy
string < 0.5) the pair is rejected (fixed truncated-dblp-title false positives like "Quantum (").

## Clustering
Greedy, source-constrained union: positive edges in descending score; two clusters merge only if they share no source
(each source holds one record per publication; within-source near-duplicates have distinct DOIs and are separate
entities). Correspondences = accepted edges (merging edges plus positive edges inside the final cluster).
Result: 76,699 entities — 49,779 three-source, 5,069 dblp+open_alex, 718 crossref+open_alex, 15 crossref+dblp, and
21,118 singletons (crossref 10,237, dblp 5,728, open_alex 5,153). Positive pairwise decisions: 155,400; accepted edges (correspondences.csv)
154,812; the rest were rejected by the one-record-per-source constraint (mostly within-source duplicate records).

## Fusion
Per attribute vote over normalized comparison keys among cluster members, deterministic source-priority tie-break;
provenance in `fusion/provenance.csv`.
- type: vote, tie dblp > crossref > open_alex (OpenAlex labels proceedings papers `article`).
- title: vote on folded title; a title that is a strict prefix of another member's (dropped subtitle/truncation) supports
  the longer one; tie open_alex > crossref > dblp.
- authors: vote on order-free folded name sets; tie crossref > dblp > open_alex; `|`-separated.
- publication_year: vote, tie crossref > dblp > open_alex (crossref and dblp agree 99%; OpenAlex often gives online year).
- journal: crossref/open_alex vote (full names), dblp abbreviation only as fallback.
- volume/issue/pages: vote, tie crossref > open_alex > dblp.
- referenced_works_count / cited_by_count: open_alex (target names follow OpenAlex), crossref as fallback.

## Known weaknesses
- Teacher labels for dblp–crossref and crossref–open_alex are few; the pooled model transfers from dblp–open_alex.
- Within-source duplicate records: only the highest-scoring one joins a cluster; the choice may be wrong.
- Fusion source preferences (year, counts, title variants) are assumptions, not validated against ground truth.
- Retracted papers: the crossref "RETRACTED ARTICLE:" title can win when only crossref+open_alex disagree.
