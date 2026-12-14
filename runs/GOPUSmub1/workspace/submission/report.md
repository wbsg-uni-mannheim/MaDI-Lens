# Music release integration — method report

Pipeline: `work/rebuild.sh` → `work/src/{normalize,blocking,match,cluster,fuse}.py`.
Saved artifacts used by the rebuild: `work/emb/*.npy` (text-embedding-3-small, 256-d, name+artist+tracks),
`work/cache/model.txt` (LightGBM matcher). No training or network calls happen in the rebuild.

## 1. Schema matching (`sm_mapping.csv`)
Rule-based mapping from the metadata descriptions (all score 1.0). discogs: rec_uid→id, title_str→name, performer→artist,
pub_dt→release-date, origin_loc→release-country, duration, imprint→label, category→genre, tracks_track-name→tracks.
lastfm: item_code, album_title, band, album_length→duration, tracks. musicbrainz: Attribute_1..6, Attribute_9→tracks.

## 2. Normalization (`normalization/*.csv`)
- Text: `ftfy` mojibake repair, whitespace collapse.
- Discogs: drop the `(n)` disambiguation suffixes from artists and labels. Multiple artists are joined with ` & `; multiple labels are kept `|`-separated.
- MusicBrainz: rewrite "Last, First" → "First Last" and "X, The" → "The X". Strip the trailing ` feat.` / `(and others)`. Remove the generic
  title suffixes `(orig.)`, `(album)` and `(release)` (≈80 each, only in this source, judged to be injected noise).
- Last.fm: strip the title prefixes `*popular*`, `[explicit]`, `- new -`, `Album:` and the leading `Artist -  ` part. Strip the `(.` artist suffix.
- Dates: ISO; `YYYY-MM` → `-01`, `YYYY` → `-01-01`, kept within 1900–2016. The original precision is kept internally for matching and fusion.
- Country: alias → the ISO long names MusicBrainz uses (UK → United Kingdom of Great Britain and Northern Ireland, Russia → Russian Federation, …).
  Release-market labels such as Europe or UK & Europe are kept.
- Genre: the first Discogs category is mapped onto the exhaustive taxonomy `Genre Name`. Electronic→Electronic / Dance,
  Funk / Soul→R&B / Soul, Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub, Folk, World, & Country→Folk, Latin→World Music,
  Stage & Screen→Soundtrack / Score, Non-Music→Experimental / Avant-Garde, Children's→Pop, Brass & Military→Classical.
  100% of genre values map; the last few mappings are judgment calls.
- Duration: integer seconds; 0 treated as missing. Tracks: JSON list with empty items dropped.

## 3. Blocking (`blocking/candidates.csv`, 1,508,423 pairs)
Per source pair (mb–lfm, mb–dc, lfm–dc), the union of top-10 nearest neighbours in both directions over three views:
OpenAI embeddings, char-3gram TF-IDF on the title, and char-3gram TF-IDF on title+artist (GPU dense products).
Each view contributes many unique pairs. 100% of the teacher-labeled positives (1,125) are covered; this is an optimistic check.

## 4. Matching (`matching/scored_pairs.csv`)
- Labels: 3 runs of the labeling service, 1,500 pairs each (375 positives), split 60/40 into train/val.
- Features: title (ratio, token set/sort, partial, Jaro-Winkler, Jaccard, title with parentheticals removed). Artist (token set, ratio,
  initial-abbreviation match for Last.fm's "R. Trent" style). Embedding cosine. Tracks (exact Jaccard, fuzzy per-track coverage
  over the shorter and the longer list, token set/sort). Track-count and duration differences. Year difference, exact date only when both
  dates are full, country equality.
- Model: one LightGBM classifier over all three pairs (300 rounds, 15 leaves), trained on the train split only.
- **Teacher disagreement and my relabeling.** Inspection showed the teacher rejects Last.fm records whose partial tracklist
  or partial duration is shorter than the release's. Last.fm only lists partial tracklists, and my samples show these are the same release.
  For Last.fm pairs (train and val) I relabel as positive when a content rule holds:
  artist compatible (token set ≥ 0.85 or abbreviation match), title core ratio ≥ 0.85, and fuzzy track coverage ≥ 0.8.
  For MB–Last.fm pairs without tracks, a title core ratio ≥ 0.95 replaces the track condition.
  MB–Discogs labels are kept as given, so the model learns date and country preferences there. These preferences pick among the many Discogs issues of one title.
- Final score = 0.5 + 0.5·p when the content rule holds, else p. Decision threshold 0.5.

## 5. Clustering (`correspondences.csv`, `membership.csv`)
Greedy constrained merging over the edges with score ≥ 0.5, at most one record per source per cluster (each source holds one row per
release; Discogs often has several issues of one title, e.g. 14× Nevermind). Phase 1 handles edges involving MusicBrainz
in descending score order; phase 2 handles Last.fm–Discogs edges. Edges that are consistent with an existing cluster are kept as accepted edges.
Result: 30,016 clusters (1,681 three-source, 3,877 two-source, 24,458 singletons; only 273 MB singletons).

Self-measured on the validation split (correspondences):
- Raw teacher labels: P 0.31, R 0.82.
- Relabeled val: P 0.77, R 0.87, F1 0.81. Per pair: mb–lfm F1 0.985, lfm–dc P 0.98 / R 0.71, mb–dc P 0.33 / R 0.87.
- The low MB–Discogs precision and the gap to the sweep optimum (0.91 at threshold 0.88) are deliberate. About 260 of the MB–Discogs pairs I accept are teacher
  negatives. Samples show them to be content-identical releases with the same tracklist, artist and year. The teacher was shown Discogs year-only dates
  expanded to `-01-01`, which made them look like a different issue. Only 9 of these pairs have a teacher-positive alternative for the same MB record.
  A higher threshold would drop these content matches, so I kept 0.5.

## 6. Fusion (`fused.csv`, `fusion/provenance.csv`)
- name, artist, tracks: vote on case/punctuation/order-insensitive keys; ties go by priority discogs > musicbrainz > lastfm.
  Last.fm is lowest because its titles and tracklists are noisy or partial.
- release-date: highest precision first, then musicbrainz > discogs.
- release-country: agreement first, then musicbrainz > discogs.
- duration: the value with the most agreement within ±5 s; ties go musicbrainz > discogs > lastfm (Last.fm durations cover partial tracklists).
- label (`|`-separated set) and genre: Discogs only.
Provenance lists the member records that support each fused value.

## Known weaknesses
- Source priorities in fusion are assumptions; I could not measure their accuracy.
- Discogs year-only dates are emitted as `YYYY-01-01` when no better date exists.
- Picking the right Discogs issue for Last.fm-only clusters is weakly supported, because Last.fm has no date, country or label.
- Some double-encoded Cyrillic text in Last.fm and MusicBrainz is not repaired.
