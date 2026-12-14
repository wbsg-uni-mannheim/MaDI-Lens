# Games integration report

Entity definition: **one video game on one specific platform**. The same title on
another platform is a different entity, so platform equality is a hard constraint
in matching.

Sources: `dbpedia` (46,580 rows), `metacritic` (20,494), `sales` (7,877).

## Schema matching (`sm_mapping.csv`)

Rule-based column correspondences, one row per source column → target attribute:

- dbpedia: `wiki_ref→id`, `title→name`, `launch_yr→releaseYear`, `studio→developer`,
  `system→platform`, `genre→genres`, `franchise→series` (no publisher/scores/ESRB).
- metacritic: `mc_id→id`, `game_title→name`, `year_published→releaseYear`,
  `made_by→developer`, `console→platform`, `genres→genres`,
  `press_rating→criticScore`, `player_rating→userScore`, `age_rating→ESRB`.
- sales: `rec_id→id`, `prod_title→name`, `launch_dt→releaseYear`, `studio→developer`,
  `dist→publisher`, `hw→platform`, `genre→genres`, `press_score→criticScore`,
  `comm_rating→userScore`, `age_classification→ESRB`.
- `units_sold_mm` (sales) has no target attribute and is dropped.

## Normalization

- **platform**: alias dictionary maps ~150 raw spellings (all metacritic/sales values
  plus dbpedia's Wikipedia-style names) to `Gaming_Platforms_Taxonomy.csv` names
  (`PS2→PlayStation 2`, `Microsoft Windows→Windows PC`, `IOS→iOS (iPhone)`,
  `Mega Drive/Genesis→Sega Genesis / Mega Drive`, …). Unmappable legacy platforms
  (MS-DOS, ZX Spectrum, …) keep a cleaned raw value.
- **genres**: keyword rules map raw labels to `Video_Game_Genres_Taxonomy.csv`
  top-level Genre Names; subgenre mentions inherit their parent genre
  (`First-Person Shooter→Action`, `Action RPG→Role-Playing Game (RPG)`).
  Non-genre descriptors (2D, Modern, Linear, …) are dropped; unmappable labels
  stay as cleaned raw strings. Serialized as a JSON list.
- **ESRB**: codes normalized to the ESRB taxonomy (`K-A→E`); empty when absent.
- **releaseYear**: dates normalized to `YYYY-01-01` (sources carry year precision
  only; comparison is by year).
- **criticScore** written as integer, **userScore** as one-decimal float.
- names: wiki artifacts (`(1988 video game)`, `(company)` in developer) removed.

## Blocking

Candidates across all three source pairs (and within sources for duplicate
detection): keys `(normalized_platform, title_token)`, a
`(platform, first-two-sorted-tokens)` key, a `(platform, 4-char title prefix)`
key (catches short-name variants like `Zombi`/`ZombiU`) and an
exact-normalized-title key. Keys with >400 records per platform bucket are
skipped (6 numeric/single-letter keys; they carry no signal).
2,251,024 candidate pairs, 1,468,28 distinct keys.

## Matching

Candidates are scored with a **logistic-free random-forest classifier** trained
on teacher labels from the harness labeling service (three source pairs,
~4,600 labeled pairs total, `work/adl/runs/`; teacher TRUE on pairs with
differing platforms is converted to FALSE per the entity definition). The
saved model is `work/matcher.pkl` (features: token Jaccard with roman-numeral
folding `VII→7`, difflib name similarity, platform equality, year difference,
developer/publisher similarity, *year-token conflict* flag — titles carrying
different 4-digit year tokens, e.g. annual sports releases — numeric-token
difference, non-numeric-token Jaccard, ESRB equality, genre-set Jaccard,
critic/user score distance, series overlap, token counts). No hand-written
label-independent thresholds decide matches in the final run; a hard
constraint remains: pairs with differing non-empty platforms are never
matches (entity definition).

Operating threshold 0.75, chosen on a 30% validation split for the highest
recall at precision ≥ 0.98 (false merges corrupt fused values; missed merges
only lose attributes). On the full labeled set: precision 0.993, recall 0.830
(the labeled sample is deliberately hard — active learning selects pairs the
committee disagreed on, so true population precision is higher).

Failure patterns the labels exposed and the features address: annual sports
titles (`Tiger Woods PGA Tour 2004` ≠ `…2003`), expansion/DLC subtitles
(`Fallout 3` ≠ `Fallout 3: Point Lookout`), sequel numbering (`SuperNOVA` ≠
`SuperNOVA 2`), and reboots on one platform (`Doom 1992` ≠ `DOOM 2016`).
Known miss: cross-brand alternate titles (`Winning Eleven: Pro Evolution
Soccer 2007` vs `Pro Evolution Soccer 6`).

## Clustering and fusion

Greedy union-find over accepted edges in descending score with one constraint:
one record per source per cluster. 61,042 entities (13,909 accepted edges;
cross-source accepted edges exported to `correspondences.csv`). Unmatched
records become singleton clusters.

Fusion priority per attribute (deterministic):
- `name`/`developer`/`platform`: metacritic > sales > dbpedia (Metacritic and
  sales have cleaner, standardized spellings; dbpedia titles carry wiki artifacts).
- `criticScore`/`userScore`/`ESRB`: metacritic > sales (metacritic is the ratings
  source of record).
- `publisher`: sales only (`dist`). `series`: dbpedia only (`franchise`).
- `releaseYear`: majority vote over member years.
- `genres`: union over all members' normalized genres (comparison is set-based
  and extra members are allowed).

## Known weaknesses

- Matching recall is precision-first (0.83 on the hard labeled sample): some
  true same-platform matches with weakly similar titles stay unmatched
  (alternate regional titles, badly wrong dbpedia years).
- `developer` values differ across sources for the same game (multi-dev strings
  like `Ubisoft,Ubisoft Montreal`, abbreviations); exact-match comparison may miss.
- Platforms absent from the taxonomy keep raw dbpedia names (MS-DOS, ZX Spectrum, …).
- dbpedia release years are sometimes extraction artifacts; the majority vote
  for `releaseYear` is then one source off.
- Blocking skips token keys with >400 records per platform (5 numeric/single-
  letter keys); matches whose titles share only such a token are not surfaced.
