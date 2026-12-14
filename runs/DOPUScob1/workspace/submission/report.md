# Companies integration – method report

Pipeline: `work/pipeline/{normalize,block,features,match,fuse}.py`, driven by `work/rebuild.sh`.
Saved artifacts the rebuild uses: `work/cache/emb.npy` + `emb_texts.json` (text-embedding-3-large vectors for all
names, sector labels and GICS industries, made once by `work/embed_cache.py`), and `work/cache/matcher_lr.json` /
`matcher_lr2.json` (matcher coefficients fitted by `work/pipeline/train_matcher.py` on my own labels in `work/labels/`).

## 1. Schema matching (`sm_mapping.csv`)
I mapped the columns by hand from the metadata and the values (all with confidence 1.0). dbpedia: org_name→name, established→founded,
nation→country, headquarters→city, sector→industry, keypeople_name→keypeople, total_assets_val→assets,
annual_income→revenue. forbes: company→name, region→country, business_segment→industry, asset_value→assets,
sales_figure→revenue. fullcontact (anonymous Attribute_n): 2→name, 3→country, 4→city, 5→keypeople, 6→founded. The id
columns map to `id`. forbes `url` duplicates `forbes_url` and is not mapped.

## 2. Normalization (`normalization/*.csv`)
- name: legal-form suffixes stripped (Inc, Corp, Ltd, PLC, AG, SA, Cos, "(DEL)" …). For dbpedia, trailing
  disambiguation parentheticals are also removed ("Globus (company)" → "Globus").
- country: mapped to the CLDR `Country Name` through the taxonomy names and aliases, plus a manual alias table
  (England/Scotland/Wales→United Kingdom, "Korea (Republic of)"→South Korea, "Taiwan, Province of China[a]"→Taiwan,
  Hong Kong→"Hong Kong SAR China", Czech Republic→Czechia, historical states → their successor state).
- city: dbpedia headquarters strings join several place values without a separator ("TexasDallas",
  "LondonEngland"). I split them at camel-case boundaries, drop the ", State" suffix and parentheticals, and skip parts that are
  states, provinces, countries or street/building names.
- industry: mapped to a GICS `Industry Name`. A manual override table covers all frequent Forbes segments and DBpedia
  sectors. The remaining values get the nearest GICS industry by embedding similarity (industry name plus its
  sub-industry list).
- founded: ISO date, kept only in the range 1700–2016.
- assets/revenue: integers in US$. Forbes values are already in US$. DBpedia values have mixed units, so I used a
  heuristic: values below 100 are treated as billions, values between 100 and 100,000 as millions, and larger values as-is.
- keypeople: python-list strings parsed and written as a JSON list.

## 3. Blocking (`blocking/candidates.csv`, 437k pairs)
For each source pair, the union of:
- top-10 neighbours in both directions by name-embedding cosine;
- top-10 neighbours in both directions by char-3-gram TF-IDF cosine on normalized name keys;
- all pairs with exactly equal keys.

## 4. Matching (`matching/scored_pairs.csv`)
Features: embedding cosine, TF-IDF cosine, key equality (with and without spaces), Jaro-Winkler, ratio,
IDF-weighted fuzzy token coverage of the shorter and longer name (generic words such as group, holdings, international
down-weighted), residual distinctive tokens on one or both sides, acronym match, geographic residual tokens or parentheticals
(regional arms), agreement or conflict on country, founding year and city, and agreement of revenue/assets (DBpedia vs Forbes).
- Stage 1 is a logistic regression over these features.
- Stage 2 is a logistic regression over the stage-1 logit plus rank context: mutual-best within the source pair and the
  margin to the best competing candidate, with Forbes–FullContact interactions.
- Training data: 672 pairs I labelled myself. 462 were stratified by score bin; 210 came from one active-learning round
  near the decision boundary. Each label follows the brief's entity definition: subsidiaries, regional arms, divisions and
  brands are non-matches, and separately listed group members are separate entities (e.g. Unilever NV vs Unilever PLC).
  Profile-page variants of the same company ("AstraZeneca Careers", "Acciona - English") are labelled as matches.
- Decision threshold: 0.4.
- Measured by 5-fold CV on my own labels, which are mostly hard, borderline pairs, so this is pessimistic:
  - stage 1: AUC 0.916, F1@0.5 0.76;
  - stage 2: AUC 0.926, F1@0.4 0.81 (P 0.78 / R 0.85);
  - the earlier hand-weighted score on the same labels: AUC 0.84.

## 5. One-to-one and clustering (`correspondences.csv`, `membership.csv`)
- Greedy one-to-one assignment per source pair by descending score.
- The accepted edges are then merged with union-find in score order. An edge is skipped if its merge would put two
  records of the same source into one entity.
- Result: 1,817 accepted edges and 12,338 entities (10,828 singletons, 1,342 pairs, 168 triples).

## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
Each attribute takes the first non-empty value in a fixed source order:
- name: Forbes > DBpedia > FullContact
- country: Forbes > DBpedia > FullContact
- industry, assets, revenue: Forbes > DBpedia
- founded, city, keypeople: DBpedia > FullContact

FullContact countries are unreliable (they often name the country of the profile's office), so FullContact comes last
for country. Provenance lists every member record that has the chosen value.

## Known weaknesses
- Whether "X" and "X Something" are the same company (Costco vs Costco Wholesale, but Renault vs Renault Sport) is
  judged from names, and many such pairs are ambiguous. My labels are my own judgments, not ground truth.
- The DBpedia money unit heuristic is a guess. Forbes figures are 2013/14 values, not 2016.
- Some DBpedia names carry mojibake from the source (e.g. "�?guas de Portugal"), which I left as is.
- Fallback industries from embeddings for rare DBpedia sectors are noisy.
