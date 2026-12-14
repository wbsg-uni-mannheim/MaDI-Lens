# Music release integration

## Scope and evidence
An entity is a specific issue of an album, EP, or single, not an artist/title family. The pipeline uses only the three supplied CSVs, their metadata, and the supplied target schema/taxonomy. No reference answers, independent labels, external music lookups, or evaluation services were used. No model was trained. `torch.cuda.is_available()` returned true; the implemented method is CPU-based and does not need the GPU or embeddings endpoint.

## 1. Schema matching
The source metadata explicitly identifies each column's semantics, including the opaque MusicBrainz column names. Every supplied column maps to its corresponding target attribute with confidence 1.0. Source IDs map to target `id`; the separate `record_id` column preserves the original ID byte-for-byte. MusicBrainz and Last.fm do not supply label or genre. Last.fm does not supply release date or country. These attributes remain empty in those sources' normalization files.

## 2. Normalization
- Parse serialized Python track lists with `ast.literal_eval` **before** repairing their individual strings. This preserves list syntax even when encoding repair uncurls apostrophes. All source tracks are retained except empty strings, and mix/version annotations are preserved. Lists are serialized as JSON.
- Repair repeated UTF-8 mojibake using the locally saved `ftfy` package; normalize whitespace without title-casing names.
- Reorder MusicBrainz surname-first credits, including trailing articles, while preserving comma-separated band credits where identifiable. Remove Discogs numeric artist disambiguation suffixes. Remove the observed MusicBrainz `(and others)` and dangling `feat.` decorations.
- Remove Last.fm artist-title wrappers and the observed leading `[explicit]`, `*popular*`, `Album:`, and `- new -` decorations. Remove MusicBrainz's observed terminal `(orig.)`, `(album)`, and `(release)` decorations. Genuine remix/live/edition subtitles remain.
- Expand an abbreviated Last.fm artist only when an exact normalized title or a complete track signature and compatible artist initials identify one unique full credit among the supplied Discogs/MusicBrainz records. No missing dates, countries, labels, durations, or genres are copied into normalization from other sources.
- Convert dates to valid `YYYY-MM-DD`, filling absent months/days with January/the first day. Retain inferred precision internally: January 1 is treated as potentially year-only, and other first-of-month dates as potentially month-only. Invalid/out-of-range dates are empty.
- Treat zero and invalid/out-of-range durations as missing; serialize positive durations as integer seconds, without `.0`.
- Expand country abbreviations and reconcile equivalent country names. Preserve regional/composite release markets. During matching, markets such as Europe, Scandinavia, Benelux, and USA & Canada can overlap a specific country without being identical to it.
- Select the first source genre and map it to the taxonomy's **Genre Name** level. Examples: Electronic → Electronic / Dance; Hip Hop → Hip Hop / Rap; Funk / Soul → R&B / Soul; Reggae → Reggae / Dub. Ambiguous Folk, World, & Country maps to Folk; Latin maps to World Music; Stage & Screen maps to Soundtrack / Score; Non-Music maps to Experimental / Avant-Garde. These umbrella mappings are heuristic.

## 3. Blocking
Take the union of cross-source pairs retrieved by:
1. Exact punctuation/case/diacritic-normalized titles, ignoring word order.
2. Subtitle-free titles, ignoring leading articles and word order.
3. Exact normalized artists, including pairs with differing titles.
4. Artist initial signatures and title edit similarity of at least 0.48.
5. A shared non-generic track of at least five characters, occurring in at most 100 records.
6. Character-TFIDF title retrieval (3–5 character boundary n-grams, minimum document frequency 2): top 14 neighbors above cosine 0.30 for each source pair.

Every generated candidate is submitted and scored. No candidate sampling or truncation is used after these explicit retrieval rules. Edition stripping is a retrieval aid, not a declaration that editions are the same entity.

## 4. Pair matching
A deterministic sigmoid evidence score combines title edit/token similarity, compatible artist initials, component credits, exact/fuzzy track overlap, track counts, duration proximity, release year/date, and country/market compatibility. Multiple distinctive tracks can support a transliterated or otherwise different artist credit. Last.fm tracklists can be incomplete, so sufficiently supported containment is accepted there; the same containment boost is not applied to Discogs–MusicBrainz pairs.

Disagreeing tracklists, edition/live/remix qualifiers, low duration ratios, and release metadata contradictions reduce confidence. A release-year difference greater than two is rejected. For Discogs–MusicBrainz, simultaneous content-length disagreement and conflicting year/market evidence is rejected; a duration ratio below 0.65 together with a nonidentical tracklist or conflicting edition qualifier is also rejected. The decision threshold is 0.82. Scores are heuristic confidence/ranking scores, not probabilities calibrated against independent labels. `scored_pairs.csv` records **all** scores and threshold decisions before clustering.

## 5. Release clustering
First process accepted Discogs–MusicBrainz edges by descending score, keeping at most one issue from each of these sources in an entity. Then attach Last.fm records to anchor entities, ranking support from both anchor sources above otherwise similar single-source support. Last.fm may repeat the same API result in multiple rows, so multiple Last.fm members are allowed. A bridge cannot merge two Discogs issues or two MusicBrainz issues, and its Discogs–MusicBrainz anchors must themselves score at least 0.65. Records without accepted links remain singleton entities. `correspondences.csv` contains only accepted scored cross-source edges, including accepted redundant edges; it does not expand clusters into unscored closure pairs.

## 6. Fusion and provenance
Prefer agreement between **distinct sources**, not a raw member majority: repeated Last.fm observations receive at most one source vote. Tie-break by Discogs, then MusicBrainz, then Last.fm. Names remain complete source values. Artists prefer non-abbreviated credits. Dates prefer greater inferred precision before agreement and source priority. Durations vote within a small tolerance (at least five seconds). Tracklists vote by full case-insensitive set agreement and are selected as one observed list, rather than unioning incompatible issues or mixing track spellings. Labels and genres come from the supplying Discogs issue. Every nonempty fused attribute has submitted provenance identifying member records whose normalized value supplied it. Stable entity IDs are based on a native anchor ID.

## 7. Development checks and limitations
Source-only reviews covered repeated Last.fm rows, missing-track subsets, artist abbreviations and collaborations, regional market disagreements, and competing issues with different years/content lengths. These reviews guided rules; they are not independent ground truth, and no benchmark precision/recall or fusion accuracy is claimed.

`work/audit.py` additionally verifies complete native-ID coverage, lossless nonempty-track parsing, all target bounds and taxonomy values, every candidate being scored exactly once, accepted edges having positive decisions and consistent cluster membership, anchor cardinalities, and every fused value's provenance. `scripts/self_check.py` validates the required submission contract. Neither checker establishes semantic correctness.

Known weaknesses include ambiguous same-title issues when Last.fm has neither track nor issue metadata; genuine metadata errors versus real reissues; aliases without shared track evidence; uncertain dates imputed to the first day; and coarse source genre umbrellas. Country/date contradictions are scored as evidence rather than assumed infallible, so some ambiguous issues may still merge or remain separate incorrectly. No catalog number or physical format is supplied to disambiguate them further.

## Reproduction
Run `bash work/rebuild.sh`. It regenerates every submitted file, including this report and provenance, without network access, interactive steps, or training. Dependencies installed for this run are saved under `work/pylibs/`. A content-signed feature cache accelerates rebuilds; it is used only when normalized inputs, candidate IDs, and feature definitions agree. Matching, clustering, and fusion always rerun. Output CSVs and the report are written to temporary files and atomically renamed.

## Final run measurements (source-only)

| Source | Records | Nonempty tracklists | Positive durations | Nonempty dates | Records in multisource entities |
|---|---:|---:|---:|---:|---:|
| discogs | 22,627 | 22,627 | 12,892 | 20,393 | 4,136 |
| lastfm | 9,865 | 4,602 | 4,552 | 0 | 4,499 |
| musicbrainz | 4,763 | 4,763 | 4,276 | 4,450 | 4,396 |

- Full candidate set / scored pairs: **846,656** of 377,974,751 possible cross-source pairs (99.776% pair reduction; not a recall estimate).
- Positive pre-clustering decisions: **10,561**.
- Accepted scored edges: **8,998**.
- Fused entities: **29,780**, including **24,224** singletons.
- Entities with repeated Last.fm observations: **242**.
- Entity sizes (members → entities): 1 → 24,224, 2 → 3,802, 3 → 1,663, 4 → 58, 5 → 13, 6 → 10, 7 → 5, 8 → 2, 9 → 2, 12 → 1.
- These counts measure pipeline behavior and coverage, not correctness against unavailable reference labels.
