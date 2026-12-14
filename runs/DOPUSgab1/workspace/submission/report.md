# Games integration — method report

Pipeline: `work/pipeline.py` (+ `work/normalize.py`), entrypoint `work/rebuild.sh`. Deterministic and rule-based. No training, embeddings or network.

## Schema matching
I mapped the columns by hand from the metadata descriptions (score 1.0). dbpedia: title→name, launch_yr→releaseYear, studio→developer, system→platform, genre→genres, franchise→series. metacritic: game_title, year_published, made_by, console, genres, press_rating→criticScore, player_rating→userScore, age_rating→ESRB. sales: prod_title, launch_dt, studio→developer, dist→publisher, hw, genre, press_score, comm_rating, age_classification. `units_sold_mm` has no target attribute.

## Normalization
- **platform**: an alias table maps names onto the Gaming_Platforms taxonomy (PS2→PlayStation 2, PC/Microsoft Windows→Windows PC, DS→Nintendo DS, XOne→Xbox One, Xbox Series X/S→Xbox Series X, Switch→Nintendo Switch, MacOS/OS X→macOS, …). Platforms that are not in the taxonomy (Amiga, MSX, …) keep their source name, with disambiguation parentheses removed.
- **name**: Wikipedia disambiguators such as "(1988 video game)" are removed.
- **releaseYear**: YYYY-MM-DD, kept only if it falls in 1960–2024.
- **developer/publisher**: suffixes like "(company)" or "(developer)" are removed. Metacritic's comma-joined developer lists are rejoined with ", " to match the sales style. dbpedia studio values that are actually platform names (a misalignment from the column explosion) are blanked.
- **genres**: the list keeps the raw source labels (metacritic is split on ",") plus the taxonomy Genre/Subgenre names produced by keyword rules.
- **ESRB**: K-A becomes E. Values outside the taxonomy are blanked.
- **scores**: criticScore is an integer, userScore has one decimal.
- **series**: "(series)" suffixes are removed, and "List of X video games" becomes X.

## Blocking
dbpedia is a cartesian explosion: each game/platform appears once per combination of date, genre, studio and so on. For blocking only, dbpedia rows with the same title key and normalized platform are grouped. Candidates are pairs with the same normalized platform and either RapidFuzz token_sort_ratio ≥ 75 or token_set_ratio ≥ 90 on normalized title keys (lowercase, ASCII-folded, punctuation and possessives removed, roman numerals turned into digits). The group candidates are then expanded to every dbpedia row.

## Matching
The score has two parts.
- **Title score**:
  - exact key match: 1.0
  - same tokens in a different order: 0.97
  - different number tokens (sequels, years, 2K8 vs 2K9): ≤ 0.5
  - one title a subset of the other, with variant words such as episode, edition, legends or remastered: 0.6
  - extra words as a prefix (brand, e.g. "DreamWorks Shrek …"): 0.92
  - extra words as a suffix or infix (subtitle/DLC-like): 0.86
  - otherwise, the fuzzy ratio
- **Year penalty**: this is stricter between metacritic and sales, and milder with dbpedia, whose rows carry many dates.
- **Tie-break**: +0.003 when the genres overlap, to choose among exploded dbpedia rows.

The decision threshold is 0.88. A second pass also accepts weak pairs (≥ 0.84) when they are mutually best and neither side has a strong candidate from that source.

## Clustering
Accepted edges are merged greedily: metacritic–sales edges first, then dbpedia edges, each best-first. A merge is refused if the result would hold more than one record from the same source, so each entity has at most one record per source. The leftover exploded dbpedia rows stay as singleton entities. `correspondences.csv` contains the accepted edges, including consistent triangle edges.

## Fusion
- name, releaseYear and platform: metacritic, then sales, then dbpedia.
- developer: sales, then metacritic, then dbpedia.
- publisher: sales.
- criticScore, userScore and ESRB: metacritic, then sales.
- series: dbpedia.
- genres: the union over all members.

Provenance for each value is written to `fusion/provenance.csv`.

## Self-measurement and known weaknesses
- I had no labels. I tuned the rules by inspecting samples of accepted and borderline pairs (sequel numbers, DLC subtitles, year gaps between metacritic and sales such as JP vs NA release), so this was manual inspection, not a measured accuracy.
- The DLC/base-game distinction is heuristic.
- Which exploded dbpedia row is the "true" record is a guess: same year first, then genre overlap, then id order.
- Exact-match fields (developer format, platform names) depend on guessed canonical forms.
- dbpedia rows without a platform are never matched.
