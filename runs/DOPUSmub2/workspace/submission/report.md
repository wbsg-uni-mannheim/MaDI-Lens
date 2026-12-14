# Music release integration — method report

Pipeline: `work/rebuild.sh` → `normalize.py` → `blocking.py` → `feat_run.py` (features.py) → `matching.py` → `fusion.py`.
No external labels were used. All the numbers below are my own diagnostics; none of them is a benchmark score.

## 1. Schema matching (`sm_mapping.csv`)
I mapped the columns by hand using the source metadata descriptions, each with score 1.0. Discogs:
title_str→name, performer→artist, pub_dt→release-date, origin_loc→release-country, imprint→label,
category→genre, tracks_track-name→tracks, duration→duration. Last.fm: album_title, band, album_length,
tracks. MusicBrainz: Attribute_2/3/4/5/6/9. The id columns map to `id`.

## 2. Normalization (`normalization/*.csv`)
- Text: ftfy repairs mojibake (`BjÃƒÂ¶rk`→`Björk`), and repeated whitespace is collapsed.
- Last.fm titles: I strip the injected prefixes `*popular*`, `[explicit]`, `- new -` and `Album:`, plus the
  `Artist -  Title` prefix (the double space marks it).
- MusicBrainz artists: sort names are un-inverted when there is one comma (`Beatles, The`→`The Beatles`).
- Dates: written as YYYY-MM-DD. A bare year becomes YYYY-01-01 and a year-month becomes YYYY-MM-01;
  MusicBrainz already uses YYYY-01-01 for most year-only releases.
- Countries: Discogs short names are mapped to the ISO names MusicBrainz uses (UK→United Kingdom of Great
  Britain and Northern Ireland, Russia→Russian Federation, South Korea→Korea, Republic of, …). Market
  labels such as Europe, UK & Europe and USA & Canada are kept.
- Genre: the first Discogs category that maps to a taxonomy Genre Name (Electronic→Electronic / Dance,
  Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub, Stage & Screen→Soundtrack / Score,
  Folk, World, & Country→Folk, Latin→World Music, others identical). Non-Music, Children's and
  Brass & Military are left empty.
- Duration: an integer number of seconds; 0 is treated as missing. Tracks: a JSON list. Label: the raw
  Discogs value (multiple labels stay `|`-separated).

## 3. Blocking (`blocking/candidates.csv`)
For each source pair (D–L, D–M, L–M) I take the union of the TF-IDF cosine top-15 neighbours, queried in
both directions, over three views: title (char 3-grams), artist+title (char 3-grams) and the concatenated
tracklist (word 1–2-grams), with a cosine floor of 0.2. This gives 1.31M candidate pairs. I kept recall
high on purpose.

## 4. Matching (`matching/scored_pairs.csv`)
- Features:
  - title: fuzzy ratio, token-set ratio, ratio without parentheticals, exact match, number mismatch;
  - artist: a Dice-style token alignment that understands the Last.fm abbreviations (`D. Bowie`) and
    multi-artist Discogs credits;
  - tracklist: fuzzy coverage in both directions, Jaccard, and IDF-weighted coverage and information mass
    over unique track keys, so generic tracks such as "Untitled" or "Intro" carry little weight;
  - duration relative difference, date and year equality, country equality.
- Two-view self-training, with no manual labels:
  - View A (title, artist, date, country, duration) is a gradient-boosted model. Its training labels come
    from the track view: a positive is distinctive tracklist agreement (IDF-weighted coverage ≥ 0.9 and
    information ≥ 12); a negative is clear disagreement.
  - View B (tracklist features) is trained on view A's confident predictions (≥ 0.95 / ≤ 0.05).
  - Both use 5-fold out-of-fold predictions. The views are combined naive-Bayes style:
    logit(pA) + clip(LLR_B, −8, 3).
  - decision = score ≥ 0.5. The fitted fold models are saved in `work/models/`, so the rebuild does not
    retrain.

## 5. One-to-one and clustering (`correspondences.csv`)
- Greedy one-to-one per source pair by descending score: each record gets at most one partner per other
  source, because the entity is a specific issue.
- Edges are then added in score order, and an edge is skipped if it would put two records of the same
  source in one cluster.
- Result: 9,330 accepted edges (D–L 3,068, D–M 3,098, L–M 3,164).
- Consistency check: of the 1,702 three-source clusters, 1,622 have all three edges accepted
  (closed triangles).

## 6. Fusion (`membership.csv`, `fused.csv`, `fusion/provenance.csv`)
Entities are the connected components of the accepted edges, with singletons kept: 29,547 entities.
- name, artist, tracks: Discogs first, then MusicBrainz, then Last.fm. Discogs is the cleanest:
  MusicBrainz tracks are lowercased and contain typos, and Last.fm abbreviates artists.
- release-date: a specific day is preferred over a YYYY-01-01 placeholder, then MusicBrainz over Discogs.
- release-country, label, genre: Discogs first (it is issue-level and the only source of label and genre).
- duration: the value with the most support within ±5 s across members wins, with ties broken
  MusicBrainz > Discogs > Last.fm. Last.fm durations agree with the other sources only ~25% of the time,
  while Discogs and MusicBrainz agree within 5 s 65% of the time.

## Known weaknesses
- Different issues of the same album with identical tracklists (for example several 2Pac pressings)
  cannot be told apart from Last.fm, which has no date, country or label. In those cases the one-to-one
  step's pick among issues is close to arbitrary.
- About half of the Last.fm records have no tracks. Their matches rest on title and artist alone, and the
  Last.fm word insertions and deletions make many of those decisions borderline (scores 0.3–0.7).
- Date and country conflicts between Discogs and MusicBrainz are resolved by fixed source preference, not
  by evidence.
- The self-training labels are my own heuristics; precision and recall have not been measured against
  ground truth.
