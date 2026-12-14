# Music release integration – method report

Pipeline: `work/rebuild.sh` → `work/src/{normalize,block,featurize,match,fuse}.py`.
It is fully rule-based: no training, no labels, no embeddings endpoint.

## 1. Schema matching (`sm_mapping.csv`)
I mapped the columns by hand using the metadata descriptions (each source column has a one-to-one meaning), all with score 1.0.
discogs: title_str→name, performer→artist, pub_dt→release-date, origin_loc→release-country,
duration, imprint→label, category→genre, tracks_track-name→tracks. lastfm: album_title, band,
album_length→duration, tracks. musicbrainz: Attribute_2..6, Attribute_9→tracks. The id columns map to `id`.

## 2. Normalization (`normalization/*.csv`)
- Text: fixed mojibake with ftfy (lastfm and MB have single, double or triple UTF-8/latin-1 mis-decoding) and collapsed whitespace.
- Names: removed the lastfm noise prefixes `*popular* `, `[explicit] `, `- new - ` and `Album: `, and the leading `Artist - `.
  Removed the MB disambiguation suffixes `(orig.)`, `(album)` and `(release)`.
- Artists: removed the discogs `(n)` disambiguators and trailing `*`, for each `|`-separated artist. Removed the lastfm `(2)` and `(.` suffixes.
  Removed the MB `(and others)` and `feat.` suffixes, and reordered "Last, First" / "Name, The" → "First Last" / "The Name".
- Dates: YYYY → YYYY-01-01 and YYYY-MM → YYYY-MM-01 (MB itself pads like this). Dates outside 1900–2016 are dropped.
- Country: discogs short names are mapped to MB/ISO-style names (UK → United Kingdom of Great Britain and Northern Ireland,
  Russia → Russian Federation, …). Market labels such as Europe or UK & US are kept.
- Genre (discogs only): the first discogs genre is mapped to the taxonomy's top-level `Genre Name`
  (Electronic→Electronic / Dance, Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub,
  Stage & Screen→Soundtrack / Score, Folk, World, & Country→Folk, Latin→World Music, …).
- Tracks: parsed the Python list literal and wrote it as a JSON list. Duration: integer seconds, 0 → empty.
- Labels: `|`-separated and de-duplicated, with `(n)` suffixes removed.

## 3. Blocking (`blocking/candidates.csv`, 1.2M pairs)
For each of the 3 source pairs, both directions, I took the union of the top-k neighbours by TF-IDF char-3-gram cosine on:
the title (k=10), the title plus artist (k=10), and the concatenated tracklist (k=5).

## 4. Matching (`matching/scored_pairs.csv`)
Features: title similarity (token sort/set ratio, with the set ratio damped by length ratio) and artist similarity.
The artist similarity uses token coverage with initials matching ("R. Trent" ~ "Ron Trent"), needs at least one full,
non-generic token match, and takes the best score over the `|` parts of discogs multi-artist credits. Other features:
- the share of tracks fuzzy-matched;
- relative duration difference;
- date equality and year difference;
- country equality (ignored for market regions);
- a number/roman-numeral mismatch in titles.

lastfm-specific handling (observed corruption in lastfm):
- lastfm titles drop words, so an ordered subsequence of the other title scores high. lastfm title words absent from the other title are penalised.
- lastfm tracklists are often partial, so lastfm tracks are judged by the share of lastfm tracks found in the other record.
- lastfm durations are only compared when the track counts are equal.

The score is a hand-weighted linear combination plus penalties/bonuses (`work/src/score.py`). Decision: score ≥ 0.80.

## 5. Clustering (`correspondences.csv`, `membership.csv`)
Greedy one-to-one assignment per source pair, in descending score order. Then union-find over the accepted edges in
descending score order, refusing any edge that would put two records of the same source in one cluster.
Within-source records are never merged: each one is a distinct release/issue.
Unmatched records are singleton entities. Result: 29,563 entities (1,669 with 3 members, 4,354 with 2 members, 23,540 singletons); 9,322 accepted correspondences.

## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
Source preference per attribute (first non-empty value wins):
- name, artist, tracks: discogs > MB > lastfm (discogs is the cleanest).
- release-date: a full discogs date > MB > a year-only discogs date.
- country: discogs > MB.
- label and genre: discogs only.
- duration: a value on which two sources agree within 5 s wins. Otherwise the order is lastfm (only if its tracklist is
  complete) > discogs > MB.

## What I measured myself
There is no ground truth. I eyeballed random samples of best-candidate pairs in several score bands and tuned rules on them.
Above 0.85 the sampled pairs were nearly all correct. In the 0.70–0.80 band they were mostly wrong: related albums,
compilations or lastfm search noise. I also checked that the cluster structure stays stable across thresholds 0.70–0.90
(about 1,600 fully closed 3-source triangles).

## Known weaknesses
- About half of lastfm has no tracks or duration, so those records rely on title and artist alone. With abbreviated
  artists and dropped title words, some false or missed matches are unavoidable (e.g. "California" vs "California Blue").
- Telling apart re-issues of the same title (discogs has many) relies on date, country, duration and tracks. Year-only
  dates limit this.
- The genre mapping to taxonomy top-level genres is my own judgment, and so are the fusion preferences.
