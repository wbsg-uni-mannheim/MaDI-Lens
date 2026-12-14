# Companies integration — method report

## Schema mapping (`sm_mapping.csv`)
Direct column-to-attribute correspondences (confidence 1.0), derived from the
source metadata descriptions:

- **dbpedia**: entity_uri→id, org_name→name, established→founded, nation→country,
  headquarters→city, sector→industry, keypeople_name→keypeople,
  total_assets_val→assets, annual_income→revenue.
- **forbes**: forbes_url→id, company→name, region→country,
  business_segment→industry, asset_value→assets, sales_figure→revenue.
- **fullcontact**: Attribute_1→id, Attribute_2→name, Attribute_3→country,
  Attribute_4→city, Attribute_5→keypeople, Attribute_6→founded.

## Normalization
- **name**: accents stripped, parentheticals removed (dbpedia), lowercased for matching; legal-form suffixes (Inc, Ltd, Corp, GmbH, AG, …) dropped from matching tokens but the original string is fused.
- **founded**: ISO `YYYY-MM-DD`; out-of-range dates fall back to the year (Jan 1); dates outside 1700–2016 dropped.
- **country**: mapped to the CLDR taxonomy via all three CLDR name columns plus a manual alias table (e.g. "United States of America"→United States, "Korea (Republic of)"→South Korea, "Russian Federation"→Russia). Unmappable values left empty.
- **city**: dbpedia headquarters "City, Region" reduced to the city part; glued "RegionCity" strings (e.g. "UtahSalt Lake City") split by a region-prefix dictionary.
- **industry**: manual map (≈150 entries) from Forbes business segments and dbpedia sectors to GICS industry names; fallback token-Jaccard ≥ 0.5 against GICS industry names, else empty.
- **assets/revenue**: dbpedia values are mixed raw-US$ and billions; values with magnitude < 1e6 are interpreted as billions (×1e9). Forbes values already full US$. Values out of the target schema's plausible range dropped.
- **keypeople**: dbpedia single names; fullcontact Python-list-style strings parsed with `ast.literal_eval`; serialized as a JSON list.

## Blocking
Token-inverted index over significant normalized name tokens (stop tokens such as "bank", "group", "holding" excluded). Candidates = pairs sharing a token with document frequency ≤ 120, plus pairs sharing ≥2 moderately common tokens (df ≤ 3000). Restricted to cross-source pairs. Blocking recall measured on pseudo-positives (cross-source records with identical normalized names): **99.3%** (1556/1556); 47,360 candidate pairs.

## Matching
Score per candidate pair = weighted combination of token-Jaccard and symmetric best-token Jaro-Winkler alignment of normalized names (0.6/0.4), a containment bonus when one name is the other plus one generic descriptor (e.g. "ITOCHU International" vs "ITOCHU"), a whole-string Jaro-Winkler for single-token names, plus boosts/penalties: same country +0.06, different country −0.18, founded-year equal +0.04 / different −0.20, assets differing by >5× −0.10, similar city +0.03.

Threshold 0.76 for the binary decision, calibrated on the pseudo-positive score distribution (positives plateau ≥ 0.82; noise band inspected manually, and multiple FP families traced to overly permissive similarity variants were fixed).

## One-to-one / clustering
Greedy left-decreasing-score acceptance with a union-find: an edge is accepted only if merging the two clusters would not put two records from the same source into one cluster (each source contributes at most one record per entity). Accepted edges are written to `correspondences.csv`; the threshold decisions for all scored candidates are in `matching/scored_pairs.csv`.

## Fusion
Connected components = entities (singletons kept). Per-attribute source priority: name/city/country/founded → fullcontact > dbpedia > forbes; industry/assets/revenue → forbes > dbpedia; keypeople → union over fullcontact, dbpedia, forbes (deduplicated, JSON list). `fusion/provenance.csv` records the member records behind every fused value.

## Self-measurement
- Blocking recall on pseudo-positives: 99.3%.
- Manual inspection of random samples of accepted pairs (overall and low-score band): after fixing three similarity bugs, the low-score band (0.76–0.85, 155 edges) contains roughly 90% clearly-correct matches.
- 12,533 clusters from 14,016 records; 1,335 multi-source clusters (1,187 pairs, 148 triples).

## Known weaknesses
- Acronym/alias names cannot match (e.g. "ICBC" vs "Industrial and Commercial Bank of China").
- Subsidiary/division names ("Johnson Matthey Graduate Recruitment") can match the parent; the brief's entity rule is only partly enforceable by name alone.
- dbpedia monetary units are inferred by magnitude, so a few assets/revenue values may be mis-scaled.
- Some industry values (ambiguous dbpedia sectors) are left unmapped.
