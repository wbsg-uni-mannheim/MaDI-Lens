# Games integration — method report

Entity definition: one video game on one platform. Sources: `dbpedia`
(46,580 records), `metacritic` (20,494), `sales` (7,877); 74,951 records total.

## Schema matching (`sm_mapping.csv`)
Rule-based column correspondences, one row per source column. Score 1.0 for
certain matches (ids, titles, platform, scores, ESRB), 0.8–0.9 for columns
with noisy or partially off-target content (dbpedia `launch_yr`/`studio`,
metacritic `made_by` which sometimes holds a publisher). `sales.units_sold_mm`
has no target attribute (score 0).

## Normalization (`normalization/<source>.csv`)
Every record of every source is normalized into the target schema:

- **name**: parenthetical annotations like "(video game)" / "(1988 video
  game)" stripped.
- **releaseYear**: kept in ISO format; `0001-01-01` (metacritic placeholder)
  and years outside 1960–2024 dropped.
- **platform**: all source strings mapped to the `Gaming_Platforms_Taxonomy`
  "Platform Name" values via a curated alias table (≈90 entries: `PS2` →
  `PlayStation 2`, `Microsoft Windows`/`PC`/`MS-DOS` → `Windows PC`,
  `GAME BOY COLOR` → `Game Boy Color`, `DC` → `Sega Dreamcast`, wiki-style
  dbpedia noise like `Android (operating system)` → `Android`, …), plus
  family fallbacks. 6,567 dbpedia records on legacy/obscure systems
  (Amiga, ZX Spectrum, mobile services, …) have no taxonomy counterpart and
  get an empty platform; they cannot cross-source match.
- **genres**: mapped to the genre taxonomy. sales' 12 coarse codes, dbpedia's
  515 wiki genre strings and metacritic's GameFAQs-style descriptors are
  mapped through a curated dictionary (e.g. `Racing video game` → `Racing`,
  `Action-adventure game` → `Action-Adventure`, `First-person shooter` →
  `Shooter` + `First-Person Shooter (FPS)`, `Platform` → `Platformer`).
  Non-genre descriptors (`3D`, `Sci-Fi`, `General`, …) are dropped.
- **ESRB**: taxonomy codes; the schema alias `K-A` → `E` applied.
- **developer/series**: wiki noise `((company)`, `(series)`, `List of …`
  prefixes/suffixes removed.
- **criticScore** as integer, **userScore** as float, integers written
  without `.0`.

## Blocking (`blocking/candidates.csv`)
Within a normalized-platform group, records are indexed by first title
token and first-two title tokens (title lowercased, punctuation and
parentheticals stripped, stopwords `the/a/an/of/video game` removed, roman
numerals mapped to digits). Candidates are all cross-source pairs sharing
a first-two-token key, plus same-first-token pairs sharing at least one
title token. 162,655 candidate pairs.

## Matching (`matching/scored_pairs.csv`)
Score = 0.62·Jaro-Winkler(title) + 0.20·year-agreement + 0.18·Jaro-Winkler
(developer). Year agreement is graded (equal 1.0, ≤1 0.7, ≤2 0.4, else 0;
0.5 when a year is missing).

Decision rule (cross-source pairs only):
1. normalized titles identical → match (dbpedia frequently carries the
   original-release year while metacritic/sales carry the platform release
   year, so year is *not* required for exact titles);
2. same token set, JW ≥ 0.90 and year within 2 → match;
3. JW ≥ 0.94, year equal, developer JW ≥ 0.85, token-count difference ≤ 1
   → match.
Digit tokens (after roman-numeral conversion) must be compatible — this
blocks annual releases ("Madden NFL 06" vs "Madden NFL 2005", "FIFA 17" vs
"FIFA 18"). 24,856 pairs accepted. Manual sampling of accepted/rejected
pairs drove two rule revisions (removing the year requirement for exact
titles raised recall; token-set guards removed prefix-driven false
positives such as "Tom Clancy's Rainbow Six" vs "Tom Clancy's HAWX 2").

## Clustering (`correspondences.csv`)
Union-find, greedy by score. Constraints: cross-source edges only in the
correspondence list; at most 2 records per source and 4 records per
cluster. Unambiguous same-source dbpedia duplicates (same title, platform,
year and developer — the SPARQL extraction emits cartesian duplicates of
one entity) are merged before the greedy pass; noisier dbpedia repeats
(differing year/developer) are left as separate records. 16,444 accepted
edges; 57,866 clusters, 11,129 with ≥2 members, largest cluster 4 records.

## Fusion (`membership.csv`, `fused.csv`, `fusion/provenance.csv`)
All 74,951 records appear in membership (unmatched records as singletons).
Per attribute: `name`, `developer`, `criticScore`, `userScore`, `ESRB` by
source priority metacritic > sales > dbpedia; `publisher` from sales only;
`series` from dbpedia only; `platform` from the canonical normalized value;
`releaseYear` by majority vote across members (tie broken by source
priority — dbpedia's year is often the original release, not the platform
release); `genres` = union of mapped genres of all members (safe under the
set comparison). Provenance records the member(s) each value came from.

## Self-measurement
No gold labels exist in the workspace, so I measured structurally: all
exact (normalized title + platform) cross-source groups not co-clustered
were inspected (886 remain, all blocked by the same-source/cluster-size
caps, not by scoring errors), and random samples of accepted and
high-score-rejected pairs were reviewed by hand after each rule revision.

## Known weaknesses
- Year majority voting can pick a platform-release year where gold expects
  the original (or vice versa).
- Fuzzy matching misses transliteration/typo titles not sharing tokens
  (blocking is token-based).
- dbpedia's noisy repeated rows beyond the duplicate rule stay singleton
  entities, so a few entities appear as duplicate fused rows.
- Genres are mapped conservatively; rare dbpedia genre strings fall back to
  heuristic suffix stripping and may stay unmapped.
