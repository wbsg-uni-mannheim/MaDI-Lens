# Company integration

## Schema matching
Source columns were mapped using metadata and observed values. Opaque FullContact columns were identified by their contents: identifier, company name, country, city, founder/key-person names, and founding date. DBpedia `annual_income` contains sales/revenue, not net profit, as illustrated by the supplied Apple and Microsoft records. Forbes financial cells already contain full dollar amounts despite metadata describing billions; they are not multiplied again. Forbes `url` duplicates `forbes_url` and is not a separate target attribute.

## Normalization
All native source identifiers are preserved. Company legal suffixes are stripped, without removing substantive divisions or geographic qualifiers. Broken replacement characters in DBpedia names are recovered from their own resource URI. Dates use ISO format, year-only dates use January 1, missing markers are blank, and financial amounts are nonnegative integer dollar strings. Amounts above the target's explicit maximum are treated as unresolvable currency/scale anomalies and blanked, rather than clipped or assigned an invented conversion. Founder strings and Python-list strings become JSON arrays; trailing Wikipedia disambiguators are removed, and a company is not retained as its own founder. Genuine observed historical founding years are retained, including pre-1700 companies; the obvious FullContact year-1000 placeholder and post-2016 dates are blanked. Countries are canonicalized against the supplied CLDR taxonomy and explicit historical/formal-name aliases. Cities receive conservative punctuation, parenthetical, state-suffix, and concatenated-Wikipedia-link cleanup. Industries are mapped into the supplied GICS Industry Name vocabulary using cached embeddings of source labels and taxonomy descriptions, supplemented by explicit semantic corrections. These are normalization judgments, not externally verified labels.

## Blocking
The full candidate union includes bidirectional top-12 character TF-IDF neighbors for each source pair, shared uncommon words, compact exact name/URI aliases, and acronym-to-expanded-name blocks. Country is not a hard block because country values can disagree. All submitted pairs are across different sources. The candidate file is never sampled.

## Matching
A deterministic matcher compares cleaned company names, source-derived URI aliases, compact spelling, token order, initials, and name containment. Country, city, founding date, mapped industry, and historical financial agreement provide supporting evidence. Short names require stronger spelling evidence. Extra geographic, operating-company, or divisional tokens are not treated as disposable suffixes. A saved review table contains agent-made judgments on ambiguous candidate pairs based only on supplied records. Review covered exact-name country and date conflicts, high-scoring nonexact names, intermediate scores, and lower-scoring distinctive aliases. Positive reviewed pairs receive score 0.998 and negative ones 0.002; other scores follow the fixed feature rules with decision threshold 0.895. Scores are confidence rankings, not calibrated probabilities. All candidate scores and binary decisions are saved before refinement.

## Refinement and entity definition
Edges are processed by descending confidence. Clusters cannot contain more than one DBpedia record or more than one Forbes listing; separately reported companies remain distinct. Genuine repeated FullContact profiles may share a cluster. Reviewed negative judgments are also cannot-link constraints across entire clusters, so an indirect path cannot silently rejoin a rejected parent/subsidiary pair. A maximum cluster size of nine is a final safeguard. Rejected structural conflicts remain visible in the work directory. Correspondences contain accepted edges, not all pairs implied by transitive closure. Every unmatched record is retained as a singleton.

## Fusion
Fusion uses attribute-specific source preferences, with nonempty fallback. Forbes is preferred for names, countries, industries and dated financial amounts; DBpedia for founding dates, founder sets, and usable headquarters cities, with FullContact fallback. City-conflict inspection found many FullContact local-office locations; region-only and facility-only DBpedia values are left blank instead of being mistaken for cities. A small saved fusion-rules file selects a supplied alternative for clear founding-date conflicts and the clean Cobra Beer founder spelling. Conflicting founders are not indiscriminately unioned because FullContact sometimes mixes founders and other key people; only the reviewed complementary PPG and Sherwin-Williams founder sets are combined. Financials are restricted to supplied historical records, not current outside profiles. Deterministic cluster identifiers key both membership and fused rows. Per-value member provenance is included.

## Reproducibility, measurements and limitations
`work/rebuild.sh` regenerates every submission data file and this report without network calls or training. Industry embeddings and semantic mappings are cached in the workspace; inference does not need a GPU. CUDA availability was checked and was true, but the final pipeline uses CPU sparse retrieval and rules.

Counts, coverage, cluster sizes, ambiguous candidate decisions and representative normalization outputs were inspected locally. No independent labeled data, external evaluation results, or evaluator were available. Manual review decisions are the agent's own judgments, not independent ground truth; no benchmark accuracy is claimed. The rebuild runs both the supplied format/join checker and `work/verify.py`. The latter checks native-ID coverage, country/industry taxonomy membership, calendar validity, financial bounds, positive-review blocking coverage, provenance membership, and the absence of any reviewed cannot-link pair inside a cluster. These are invariants, not correctness estimates. Reproducibility is additionally checked by regenerating the output directory from absent and comparing file hashes. Known weaknesses include inaccessible aliases, domain-parking or unrelated FullContact profiles, noisy city strings, broad or ambiguous industries, conflicting historical values and missing founders. Source preference cannot recover a 2016 value when no source provides it. Some DBpedia financial cells appear to have lost their scale or currency; no unsupported company-specific multiplier or currency conversion is invented. The one-listing-per-source restriction could split a genuine duplicate listing, but prevents destructive group-level over-merging.

## Final run statistics

```json
{
  "source_records": {
    "dbpedia": 10085,
    "forbes": 2000,
    "fullcontact": 1931
  },
  "candidates": 289838,
  "pre_refinement_matches": 1617,
  "accepted_edges": 1617,
  "review_judgments": {
    "0": 1810,
    "1": 333
  },
  "entities": 12532,
  "cluster_sizes": {
    "1": 11203,
    "2": 1180,
    "3": 144,
    "5": 1,
    "4": 4
  },
  "fused_nonempty": {
    "id": 12532,
    "name": 12532,
    "founded": 10743,
    "country": 12231,
    "city": 10230,
    "industry": 8511,
    "assets": 2516,
    "revenue": 3825,
    "keypeople": 1083
  }
}
```
