# Companies integration — method report

Sources: dbpedia (10,085), forbes (2,000), fullcontact (1,931). Entry point: `work/rebuild.sh`
(sm_mapping → normalize → blocking → features → match_cluster → fuse). Rebuild uses only cached artifacts
(embeddings `work/emb/*.npy`, embedding-based industry map `work/industry_map_auto.csv`, cross-encoder scores
`work/ce_scores.csv`, GBM `work/matcher.pkl`, threshold `work/threshold.json`); no network, no training.
Training scripts (not in rebuild): `work/src/industry_map_build.py`, `work/src/train_stack.py`.

## Schema matching
Rule-based from the metadata files and value inspection (`work/src/sm_mapping.py`). fullcontact's anonymous
columns: Attribute_1 id, 2 name, 3 country, 4 city, 5 key people, 6 founding date. dbpedia `annual_income` →
revenue with lower confidence (0.8): when checked against matched forbes rows it is often net income or in another currency.

## Normalization (`work/src/normalize.py`)
- name: legal-form suffixes stripped iteratively (Inc, Corp, Corporation, Company, Ltd, Limited, PLC, AG, SA, S.p.A., NV, …),
  parenthetical qualifiers stripped ("Kenzo (brand)" → "Kenzo"). Broken dbpedia names (U+FFFD) are rebuilt from the URI.
- country: CLDR canonical name using the Country Name, Short Name and Variant columns plus a manual alias table
  (United States of America, United Kingdom of Great Britain…, England/Scotland/Wales → United Kingdom, Korea (Republic of),
  "Taiwan, Province of China[a]", Russian Federation, Hong Kong → Hong Kong SAR China, historic states…). Unmapped values → empty.
- city: dbpedia headquarters strings are run-together ("ColoradoDenver", "Frisco, TexasTexas"). They are split at
  lower→Upper and letter→digit boundaries and at commas. Segments that are states, countries or regions, or contain
  digits, are dropped, and the segment that most often appears as a standalone city value wins. fullcontact city: the
  part before the first comma, with ALL-CAPS converted to title case.
- industry: GICS Industry Name (an exhaustive taxonomy). Each distinct source value is mapped to its nearest GICS
  industry or sub-industry by embedding similarity (text-embedding-3-small), with about 70 manual overrides for frequent
  or obviously wrong values (`work/src/industry_overrides.py`).
- founded: YYYY-MM-DD; dates outside 1700-01-01..2016-12-31 are dropped.
- assets/revenue: integer USD. forbes values are already absolute. dbpedia scaling was measured against matched forbes
  rows: values < 1000 are billions (×1e9), values in [1000, 1e6) are millions (×1e6), larger values are kept as they are.
- keypeople: python-list strings parsed into a JSON list, with parenthetical disambiguators removed.

## Blocking (`work/src/blocking.py`)
For each of the 3 source pairs, the union of: embedding kNN (k=10 left→right, 5 right→left; OpenAI 256-d on name+country),
char 2–4-gram TF-IDF kNN on normalized names (k=10 / 5), and exact normalized-name-key matches. 262,520 candidates.
Every LLM-labeled positive (all three label sets) is in the candidate set; label recall is optimistic
because the labeler surfaced its pairs with similar embeddings.

## Matching (`work/src/features.py`, `work/src/match_cluster.py`)
Labels: the harness LLM teacher (committee active learning). forbes↔fullcontact: 1,200 pairs (300 positive);
fullcontact↔dbpedia: 1,425 (248); forbes↔dbpedia: 1,044 (140). The first forbes↔dbpedia run timed out (its seed
labels were kept); a smaller rerun completed. Each set was split into train and validation with `eval_self.py split`.
Features: embedding cosine, TF-IDF cosine, Jaro-Winkler, token set/sort ratios, IDF-weighted Jaccard, acronym,
first-token match, country/city/industry equality (−1 = unknown), founding-year difference, log ratio of assets and
revenue, key-people overlap, parenthetical/geographic-qualifier flags (e.g. "Safeway (Canada)"), and per-record rank
and gap features. Model: a stack.
1. RoBERTa-base cross-encoder fine-tuned on serialized records (raw name; country; city; year; industry). Its training
   data adds 4,000 easy negatives (candidates with GBM score < 0.01), because without them it gave score 0.99 to
   unrelated same-country pairs.
2. A HistGradientBoosting classifier on the features plus the out-of-fold cross-encoder score (5-fold cross-fitting).

Self-measured (5-fold cross-fitted, pair level, all labels): stacked F1 0.856 at threshold 0.3 and 0.860 at 0.4;
GBM alone 0.846; cross-encoder alone 0.843. The final models are trained on all labels (train and validation), so
`eval_self.py score` on the validation split is optimistic (it reports 0.97 after clustering) and is not an honest
estimate. Threshold 0.3 was chosen deliberately below the CV-best 0.4: the CV curve is flat between them (0.856 vs
0.860); committee-selected negatives understate precision; and a manual audit of the 0.2–0.4 band found many true
matches (Gentiva, Saks, JouleX, Femsa, SETEC). A random audit of 30 accepted edges found 1 clear error.

## Clustering
- Exact within-source duplicates are merged first: fullcontact has repeated records such as Google ×3 and
  HugeDomains ×10. Records are merged when they share a normalized name and do not conflict on
  country/city/founding year; for dbpedia/forbes the full profile must be identical. 37 merges.
- Accepted edges (score ≥ 0.3) are then merged greedily in descending score order. A merge is refused when the
  cluster would contain two records from the same source. This enforces one record per source per company, so
  subsidiaries or regional arms with similar names cannot chain together.
- correspondences.csv contains every accepted cross-source edge whose two ends fall in the same final cluster,
  including triangle edges.
- Result: 12,378 entities; cluster sizes {1: 10,929, 2: 1,275, 3: 166, 4+: 8}.

## Fusion (`work/src/fuse.py`)
For each attribute, the first non-empty value in a fixed source priority, with provenance in `fusion/provenance.csv`:
name forbes > dbpedia > fullcontact; country forbes > dbpedia > fullcontact; city dbpedia > fullcontact;
founded dbpedia > fullcontact; industry forbes > dbpedia; assets/revenue forbes > dbpedia (dbpedia money is
unreliable in units and currency); keypeople dbpedia > fullcontact (dbpedia holds founders, fullcontact holds executives).
Diagnostics: city agrees in 71% of dbpedia/fullcontact pairs (exact) and founding year in 77% (82% within ±1 year).
Coverage of fused attributes: name 100%, country 98%, founded 86%, city 83%, industry 68%, revenue 31%, assets 20%, keypeople 9%.

## Known weaknesses
- Teacher labels are noisy (the same Prudential pair is labelled inconsistently, for example), so parent-vs-subsidiary
  decisions remain uncertain.
- The source priorities are judgments, not measured. City choice is ambiguous ("New York City" vs "New York";
  multi-city HQ strings), and dbpedia-only money values may still be in local currency or be net income.
- The industry mapping for long-tail dbpedia sectors relies on embedding nearest neighbour.
