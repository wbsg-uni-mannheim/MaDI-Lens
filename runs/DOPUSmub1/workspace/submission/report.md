# Music release integration – method

Pipeline: `work/rebuild.sh` runs `s1_normalize.py` → `s2_block.py` → `s3_features.py` → `s4_match.py` → `s5_fuse.py`
(shared code in `common.py`, `features.py`, `scoring.py`). Everything is rule-based: no training, no network, no labels.

## 1. Schema matching (`sm_mapping.csv`)
I mapped the columns by hand using the metadata descriptions. All three sources map 1:1 onto target attributes,
so every mapping has score 1.0. Last.fm only has name, artist, duration and tracks. MusicBrainz has no label or genre.

## 2. Normalization (`normalization/*.csv`)
- Text is repaired with ftfy (mojibake such as `Ãœber`) and whitespace is collapsed.
- Discogs artist: the disambiguation suffix ` (n)` is removed and `|`-joined artists are written as `A, B`.
- MusicBrainz artist: `Last, First` / `Name, The` is turned back into `First Last` / `The Name`, and `(and others)` is removed.
- MusicBrainz name: the injected suffixes `(orig.)`, `(album)` and `(release)` are removed.
- Last.fm name: the noise prefixes `Album:`, `*popular*`, `[explicit]`, `- new -` and a leading `Artist -  ` are removed.
- Dates are written as `YYYY-MM-DD`. A bare year becomes `YYYY-01-01` and year-month becomes `YYYY-MM-01`. Dates outside 1900–2016 are dropped.
- Countries use the ISO-style names that MusicBrainz and the target examples use (`UK` → `United Kingdom of Great Britain and Northern Ireland`, `Russia` → `Russian Federation`, …). Market labels such as `Europe` are kept.
- Genre: the first Discogs category that maps onto a top-level taxonomy `Genre Name` is used (Electronic→Electronic / Dance, Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Folk, World, & Country→Folk, Stage & Screen→Soundtrack / Score, Reggae→Reggae / Dub, Latin→World Music). Non-Music is left empty.
- Label: Discogs imprint as is, `|`-separated when there are several.
- Duration: 0 is treated as missing.
- Tracks: JSON list.

## 3. Blocking (`blocking/candidates.csv`, 367,896 pairs)
For each source pair I take TF-IDF top-k neighbours on three views:
- title, character 3-grams, k=10, plus k=3 in the reverse direction;
- title + artist, character 3-grams, k=10;
- tracklist words, k=5.

Sanity check: every cross-source pair whose normalized title+artist keys are equal is in the candidate set (no misses).

## 4. Matching (`matching/scored_pairs.csv`, `correspondences.csv`)
Features:
- title ratio, core title (brackets removed) and token-set similarity;
- artist token coverage that accepts Last.fm initials (`R. Trent` ~ `Ron Trent`, `T.` ~ `The`) but requires at least one full token to match;
- fuzzy tracklist overlap (relative to the longer list, and containment relative to the shorter list because Last.fm tracklists are partial);
- relative duration difference, date and year agreement, and country agreement.

The score is a hand-weighted mix (title 0.4, artist 0.35, tracks 0.25), with:
- penalties for disagreeing artist or title, disjoint tracklists, very different track counts and dates more than 2 years apart;
- small bonuses for equal date, country and duration (within 1%);
- +0.05 when the pair is also supported through the third source.

Decision: score ≥ 0.80. One-to-one / clustering: greedy, highest score first. Two clusters are merged only if they share no source, so each entity has at most one record per source. The accepted edges are written to `correspondences.csv` (9.5k edges, about 6.1k multi-record entities).

## 5. Fusion (`fused.csv`, `membership.csv`, `fusion/provenance.csv`)
- Every record belongs to exactly one cluster; unmatched records are singletons. The cluster `_id` is the id of its highest-priority member.
- Source priority is discogs > musicbrainz > lastfm. MusicBrainz and Discogs agree well, and Last.fm has abbreviated artists, truncated titles and partial tracklists.
- release-date: a specific date (not `-01-01`) is preferred over a year padded to `-01-01`. When both sources had a specific date they agreed 81% of the time; when Discogs had only a year, MusicBrainz's full date had the same year 91% of the time.
- duration: the value with the most agreeing members (±5 s) wins, ties go to source priority.
- All other attributes take the first non-empty value by priority.

## Self-measurements / known weaknesses
- I had no ground truth, only manual inspection of sampled pairs per score band. Discogs–MusicBrainz pairs above the threshold look almost all correct.
- For Last.fm pairs, precision in the 0.80–0.87 band looks to be about 55–65% by eye, and about 85–90% in the 0.87–0.94 band.
- Last.fm records with no tracklist and a generic title, and Discogs releases with several identical issues, remain ambiguous. When duplicates are identical, the pick between them is effectively arbitrary.
- The genre mapping for multi-genre Discogs releases takes the first category. Mapping of the Discogs categories onto the taxonomy is my own judgment.
