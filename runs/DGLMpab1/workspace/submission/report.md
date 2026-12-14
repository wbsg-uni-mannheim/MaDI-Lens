# Report — papers integration (crossref, dblp, open_alex)

Pipeline: `work/rebuild.sh` → `work/scripts/step1_normalize.py`,
`step2_match.py`, `step3_mapping.py`. All outputs land in `submission/`.

## Schema matching (`sm_mapping.csv`)
Rule-based column mappings, confidence 1.0: each source column maps 1:1 onto
a target attribute (e.g. crossref `title_text`→`title`, dblp `page_start`→
`first_page`, openalex `refs_count`→`referenced_works_count`). DBLP has no
reference/citation counts, so those target columns are empty in
`normalization/dblp.csv`.

## Normalization
Per record, written to `normalization/<source>.csv` for all 182,059 records:
- `type` mapped into the target enum (crossref `journal-article`→`article`,
  `proceedings-article`→`inproceedings`; unknown/unmappable values left empty).
- titles: HTML tags stripped (`<scp>`, `<i>`, `<jats:*>`), HTML entities
  unescaped, DBLP trailing "`.`" removed, whitespace collapsed.
- authors: DBLP disambiguation suffixes (`Bing Li 0005`→`Bing Li`) and
  parenthetical given names (`Wanying (amanda) Chen`) removed, names trimmed.
- years/counts coerced to integers; pages cleaned to the schema pattern,
  literal `"None"` strings dropped.

## Blocking (`blocking/candidates.csv`)
Cross-source only. Blocking keys: the sorted title-token set, plus every
one-token-deleted variant (catches typos and added/missing words). Buckets
larger than 120 records are skipped to avoid combinatorial explosion.
136,280 candidate pairs. A brute-force check on a 150-record random sample
found no near-duplicate (token Jaccard ≥ 0.85 across sources) missed by
blocking.

## Matching (`matching/scored_pairs.csv`)
Score = 0.62·title + 0.22·author + 0.16·year.
- title: 0.5·token Jaccard + 0.5·SequenceMatcher ratio over folded strings
  (Unicode NFKD, diacritics/Turkish `ı`/`ł`/`ß` folded, punctuation
  casefolded); leading `RETRACTED:` token ignored.
- authors: order-insensitive greedy token matching per name — exact token,
  initial-of (`F.`~`Frank`), truncated-forename prefix (`Min`~`Minwoo`),
  concatenated-token equality (`lan-lan`~`lanlan`, any name order); Cyrillic
  names transliterated. Averaged symmetrically over both lists.
- year: 1 if equal, 0.5 if off by one, 0 otherwise.

Match decision rules (any one suffices), tuned by manual inspection of the
score-ordered pairs: identical titles with partly agreeing authors; high
title + high author + year within 1; contained title (subtitle dropped by
one source) + strong author agreement, same year; near-identical title +
authors with year drift; identical title, same year with ≥0.3 author
agreement; same authors, same year, near-identical title.
134,475 of 136,280 candidate pairs decided as matches.

## Clustering / correspondences
Greedy union-find over accepted pairs in descending score, with the
constraint that a cluster never contains two records from the same source
(each library holds at most one record per publication). 87,231 entities
(39,113 triples, 16,423 pairs, 31,874 singletons). `correspondences.csv`
holds the 134,475 accepted edges themselves (cross-source pairs only).

## Fusion (`fused.csv`, `fusion/provenance.csv`)
Per attribute, values are taken from the highest-priority member that has
one (provenance records the contributing record):
- title/authors/year/volume/issue/pages: crossref → openalex → dblp.
- journal: openalex → crossref → dblp (openalex venue names are cleanest).
- `referenced_works_count`: crossref, unless it is 0 (unknown) and openalex
  reports a count, then openalex.
- `cited_by_count`: openalex, else crossref (both snapshots are within the
  allowed ±2/10% tolerance).
- `type`: majority vote among members (ties resolved by source rank).

## Known weaknesses
- Matching relies almost entirely on titles + authors; venue/pages are not
  used, so two genuinely different publications sharing a near-identical
  title in the same year with overlapping authors could merge.
- Conference vs. journal versions (separate entities by definition) are kept
  apart only because their titles/pages differ; a renamed version with a
  very similar title could be merged.
- 260 fused entities have no title at all (no member record carries one);
  260 source records in crossref lack titles and stay singletons or merge on
  other attributes.
- DBLP reference/citation counts do not exist; fused counts come from
  crossref/openalex only.
