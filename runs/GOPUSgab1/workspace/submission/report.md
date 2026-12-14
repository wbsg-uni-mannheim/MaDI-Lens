# Games integration — method report

Pipeline: `work/rebuild.sh` → `work/src/{normalize,block,features,match,cluster_fuse}.py`.
Training (`work/src/train.py`) is run once, offline; models are saved in `work/models/*.pkl` and only applied by `rebuild.sh`.

## Schema matching
Rule-based from the source metadata files and value inspection (all score 1.0), see `sm_mapping.csv`.
dbpedia: title→name, launch_yr→releaseYear, studio→developer, system→platform, genre→genres, franchise→series.
metacritic: game_title, year_published, made_by, console, genres, press_rating→criticScore, player_rating→userScore, age_rating→ESRB.
sales: prod_title, launch_dt, studio→developer, dist→publisher, hw, genre, press_score, comm_rating, age_classification. `units_sold_mm` has no target attribute.

## Normalization
- **platform** (defines the entity): explicit alias table to the taxonomy `Platform Name` (e.g. PS2→PlayStation 2, PC / Microsoft Windows→Windows PC, DS→Nintendo DS, Playstation Portable→PlayStation Portable (PSP), XOne→Xbox One, OS X/Mac OS→macOS, Arcade game→Arcade Cabinet, Xbox Series X/S→Xbox Series X). Coverage: metacritic and sales 100%, dbpedia 83%. The rest are platforms missing from the non-exhaustive taxonomy (Amiga, MS-DOS, ZX Spectrum…), which keep their source spelling. Coverage is in `work/taxonomy_coverage.csv`.
- **genres**: tokens (metacritic list, sales/dbpedia single label) map to top-level taxonomy `Genre Name` via an exact token table plus substring rules for dbpedia's free-text Wikipedia genres. Coverage is 94–98%. Uninformative tokens (General, Miscellaneous, 2D…) are dropped. Stored as a JSON list.
- **ESRB**: closed taxonomy; K-A→E (schema alias).
- **dates**: already ISO; years outside 1960–2024 (e.g. `0001-01-01`) become empty.
- **scores**: criticScore as an int, userScore as a 1-decimal float.
- **name**: dbpedia Wikipedia disambiguators like "(1988 video game)" or "(arcade game)" are stripped. The comparison key also drops a trailing "(2001)".
- **developer/series**: dbpedia trailing "(company)" etc. stripped; "List of X video games"→X for series.

## Blocking
Candidates must have the same normalized platform. Within each platform: exact title-key match, plus char-3-gram TF-IDF and word TF-IDF cosine top-20 in both directions (sim ≥ 0.35). That gives 205,771 cross-source pairs. All 375 sales–metacritic positives and 99.6–100% of the dbpedia positives from the teacher labels are inside the candidate set.

## Matching
dbpedia is a SPARQL cross-product: the same title+platform appears up to 20 times with different dates, studios and genres. The labeling service timed out on the raw table, so labels for the dbpedia pairs were requested on a deduplicated view: one real representative id per (title, platform), with aggregated years and developers.

Labels: sales–metacritic 1,500 pairs (375 positive); sales–dbpedia 2,007 + 1,953 pairs; metacritic–dbpedia 2,315 + 1,500 pairs. Each set was split with `eval_self.py split` (hash-disjoint train/val), and training used train only.

Features: title token Jaccard/containment, rapidfuzz ratios, number mismatch/conflict, edition/variant-word extras, prefix, extra-token counts, rank/gap among alternatives, year difference, developer similarity, genre overlap, score differences (sales–metacritic only) and embedding cosine. dbpedia year/developer are aggregated over its duplicate group, matching what the teacher saw.

Models:
- sales–metacritic: HistGradientBoosting, threshold 0.30, val F1 0.993.
- Both dbpedia pairs: one pooled RandomForest, threshold 0.40, val F1 0.877.

Thresholds were chosen on val, counting val positives outside blocking as misses.

## Clustering
1. sales↔metacritic: greedy 1:1 over accepted pairs.
2. Each dbpedia record attaches to at most one sales/metacritic cluster: greedy 1:1 on the best member score. Ties between duplicate dbpedia rows are broken by the row's own year and developer agreement. Unlinked dbpedia rows stay singletons, so every entity holds at most one record per source.

Cluster-level P/R on held-out teacher labels:

| pair | P | R | F1 |
|---|---|---|---|
| sales–metacritic | 1.00 | 0.99 | 0.997 |
| sales–dbpedia, set 1 | 0.78 | 0.90 | 0.83 |
| sales–dbpedia, set 2 | 0.94 | 0.97 | 0.95 |
| metacritic–dbpedia, set 1 | 0.82 | 0.88 | 0.85 |
| metacritic–dbpedia, set 2 | 0.89 | 0.93 | 0.91 |

The val negatives are hard near-misses, so these precision numbers are lower bounds.

## Fusion
Per attribute, take the first source in a fixed priority order that has a value:
- name: metacritic > sales > dbpedia
- developer: sales > metacritic > dbpedia (metacritic often lists co-developers comma-joined; sales holds one studio)
- criticScore / userScore / ESRB: metacritic > sales
- publisher: sales only
- series: dbpedia only

releaseYear is a majority vote of the members' years, ties going to sales > metacritic > dbpedia; sales agrees with dbpedia more often (92%) than metacritic does (85%). genres is the union of the members' taxonomy genres, and platform is the shared normalized platform. Per-value provenance is in `fusion/provenance.csv`. `_id` is the metacritic id if present, else sales, else dbpedia.

## Known weaknesses
- Teacher labels are LLM judgments. Editions, remasters, DLC and "Portable"/"HD" variants are ambiguous, and they are where most dbpedia disagreements sit.
- dbpedia duplicate rows not chosen as the representative stay as singleton entities. This follows the one-record-per-source contract but inflates the entity count.
- dbpedia platforms outside the taxonomy are kept in source spelling. The genre mapping is heuristic.
