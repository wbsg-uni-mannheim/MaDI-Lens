# Music release integration — method report

Sources: discogs (22,627), lastfm (9,865), musicbrainz (4,763). Entity = one specific
issue of a release. `work/rebuild.sh` regenerates every file from cached embeddings
(`work/emb/*.npy`) and the saved matcher (`work/model.pkl`):
`prep.py → block.py → features.py → match.py → fuse.py`.

## 1. Schema matching (`work/prep.py`)
Rule-based, using the source metadata descriptions plus inspected values (score 1.0).
discogs: rec_uid→id, title_str→name, performer→artist, pub_dt→release-date,
origin_loc→release-country, duration, imprint→label, category→genre,
tracks_track-name→tracks. lastfm: item_code, album_title, band, album_length→duration,
tracks. musicbrainz: Attribute_1..6, 9 (id, name, artist, date, country, duration, tracks).

## 2. Normalization (`work/prep.py`)
- All text: mojibake repair with `ftfy`, whitespace collapsed.
- lastfm names: removed the injected tags `*popular*`, `[explicit]`, leading `- new -`,
  and the `Artist -  ` prefix. MusicBrainz names: removed the trailing `(orig.)`, `(album)`
  and `(release)` tags. MusicBrainz artists: `Beatles, The`→`The Beatles`,
  `Garnier, Laurent`→`Laurent Garnier`, and dropped `(and others)` and a trailing `feat.`.
  Discogs `(n)` disambiguators are kept: they are native Discogs values.
- Dates: `YYYY`→`YYYY-01-01` and `YYYY-MM`→`YYYY-MM-01`. Dates outside 1900–2016 are
  dropped. The original precision is kept separately (`date_prec`) for matching and fusion.
- Country: Discogs short names are mapped to the ISO long names used by MusicBrainz and the
  schema (UK→United Kingdom of Great Britain and Northern Ireland, Russia→Russian
  Federation, South Korea→Korea, Republic of, …). Release-market labels (Europe,
  UK & Europe, …) are kept as they are.
- Genre (exhaustive taxonomy, column `Genre Name`): the first Discogs genre that has a
  taxonomy equivalent is used: Electronic→Electronic / Dance, Funk / Soul→R&B / Soul,
  Hip Hop→Hip Hop / Rap, Reggae→Reggae / Dub, Stage & Screen→Soundtrack / Score,
  Folk, World, & Country→Folk, Latin→World Music, Brass & Military→Classical, and
  Rock, Pop, Jazz, Blues and Classical map to themselves. Non-Music and Children's are left
  empty because no taxonomy class fits. 146 records get no genre.
- Duration: integer seconds; 0 is treated as missing. Tracks: a JSON list with empty
  entries removed.

## 3. Blocking (`work/block.py`)
Within each source pair, the union of k-nearest neighbours in both directions over three
representations:
- OpenAI text-embedding-3-small (title, artist, tracks), k=10;
- character 3-gram TF-IDF of title+artist, k=10;
- word TF-IDF of the track list, k=5.

Candidates: 1,410,790 (mb–dc 547,710; lf–dc 611,944; mb–lf 251,136). Every
teacher-labelled positive (1,742) falls inside the candidate set. This is an optimistic
check, not pair completeness.

## 4. Matching (`work/features.py`, `work/train_matcher.py`, `work/match.py`)
- **Labels:** from the LLM labelling service, five runs over all three source pairs. A
  first MB–Discogs run was **discarded**: its CSV showed year-only Discogs dates as
  `YYYY-01-01`, and that misled the teacher into "different issue" verdicts. It was
  re-run with the raw dates. After removing 133 conflicting duplicates, 8,486 labelled
  pairs remain (1,742 positive), split into disjoint train and validation sets
  (`scripts/eval_self.py split`).
- **Features:**
  - title: fuzzy ratio, token-set, token-sort, partial, exact and Levenshtein;
  - artist: fuzzy scores plus an initial-aware match for lastfm's `R. Trent` style;
  - embedding cosine;
  - dates, aware of precision: full-date equality, month equality, day difference, year
    difference, minimum precision;
  - country: equality and a release-market flag;
  - duration: absolute and relative difference;
  - tracks: exact-set Jaccard, word Jaccard, first-track similarity, counts;
  - candidate context: rank and gap of title+artist similarity, number of exact-title
    candidates per record.
- **Model:** sklearn HistGradientBoosting. The threshold (0.45) was chosen on the
  validation split after clustering. Pairwise validation F1: lf–dc 0.76, mb–dc 0.81,
  mb–lf 0.80. Accepted correspondences on validation: P 0.79, R 0.68, F1 0.73. These
  are committee-selected hard pairs, so precision is a lower bound and recall is
  optimistic.
- **Tried and rejected:**
  - A second-stage model using the best rival candidate's score: no gain.
  - A rule rescuing mutual-best pairs that agree on content but disagree slightly on date:
    the teacher had rejected 95% of the 372 such pairs it labelled. This is consistent with
    the issue-level entity definition, so the rule was dropped.

## 5. Clustering (`work/fuse.py`)
Accepted pairs (decision = 1) are processed by score, highest first. An edge is accepted
unless it would put two records of the same source into one cluster, because each source
lists one record per issue. Result: 5,107 accepted edges and 32,668 entities:

| entities | count |
|---|---|
| singletons | 28,827 |
| two-source | 3,095 |
| three-source | 746 |

`correspondences.csv` holds exactly the accepted edges.

## 6. Fusion (`work/fuse.py`)
- name, artist, country, label, genre, tracks: source priority discogs > musicbrainz >
  lastfm. This order reflects the noise observed in each source: lastfm abbreviates
  artists and drops title words, MusicBrainz injects tags and has wrong values. Label and
  genre exist only in Discogs.
- release-date: a full-precision date that is not a Jan-01 placeholder is preferred. After
  that, a full date, then a year-only date, each tie broken by source priority.
- duration: a value supported within ±5 s by another member wins. Otherwise the priority
  is discogs > musicbrainz > lastfm, because on unambiguous pairs MusicBrainz agrees with
  Discogs far more often than lastfm does.
- `fusion/provenance.csv` lists, for each fused value, the member records that support it.

## Known weaknesses
- Teacher labels are noisy, especially for lastfm, which has no date or country. Different
  issues of an album often cannot be told apart from lastfm data, and the one-to-one
  constraint drops lastfm↔discogs pairs the teacher accepted for several issues.
- The genre mapping of `Folk, World, & Country`→Folk and the choice of the first-listed
  genre as primary are judgement calls.
- Year-only dates become `YYYY-01-01`, which may not equal the true calendar date.
- No accuracy figure is available for fusion. Fill rates of fused.csv: release-date 69%,
  release-country 73%, label 69%, genre 69%, tracks 87%, duration 58%.
