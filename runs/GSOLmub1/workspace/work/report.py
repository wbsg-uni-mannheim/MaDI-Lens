import json,os
from pathlib import Path
from normalize import ROOT

def report():
 def read(p):
  p=ROOT/p
  return json.loads(p.read_text()) if p.exists() else {}
 d=read('work/final_diagnostics.json');b=read('work/blocking_diagnostics.json');m=read('work/model_config.json')
 text='''# Music release integration

## Entity and schema alignment
An entity is a specific issue, not a general artist/title album. All source records are retained, including unmatched singletons. Source-native IDs are used in every join. Metadata and observed examples establish the direct semantic mapping exported in `sm_mapping.csv`; source identifiers map to `id`. MusicBrainz has no label or genre contributor; Last.fm has no date, country, label or genre contributor. Those values remain missing rather than being inferred from column order.

## Normalization
`work/normalize.py` applies Unicode/mojibake repair, HTML decoding, whitespace cleanup, source-aware artist sort-name inversion and removal of Discogs numeric artist disambiguators. Artist abbreviation expansions are not invented. Presentation wrappers are removed from titles, while remix, live, deluxe, bonus and edition descriptors are retained. Original inputs remain read-only. Comparison keys alone are case-folded and accent/punctuation-insensitive.

Dates are converted to ISO dates; missing month/day in partial source dates is represented as January/first day, an explicitly uncertain convention rather than newly observed precision. Missing and zero durations are empty, positive seconds are integral, and values over the schema maximum are missing. Python-list track strings are parsed safely, text-normalized and emitted as JSON lists; empty lists become missing. Multi-label imprints retain `|` serialization.

The exhaustive genre taxonomy is read from `Music_Genres_Taxonomy.csv`, column `Genre Name`. The first source genre is treated as primary; Electronic → Electronic / Dance, Hip Hop → Hip Hop / Rap, Funk / Soul → R&B / Soul, Reggae → Reggae / Dub, Stage & Screen → Soundtrack / Score. The broad Folk, World, & Country tag is approximated as Folk. Unsupported Non-Music and Children's tags are not forced into the closed vocabulary. Country aliases are expanded consistently, preserving compound release markets. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` record the choices and coverage.

## Blocking
The full candidate union combines exact normalized titles, exact normalized artists, rare track-name anchors, bidirectional character TF-IDF nearest neighbors for joint artist/title and title alone, and bidirectional 256-dimensional embedding neighbors over source-supported release evidence. Empty keys do not form blocks. Embeddings were generated once through the provided endpoint and saved, aligned with original source row order. Rebuild is offline. All candidate pairs are cross-source, deduplicated, and exported without truncation. Counts, contributions and degree diagnostics appear below. These are label-free diagnostics, not measured blocking recall.

## Entity matching
Pair evidence includes normalized title and artist edit/token/partial similarities, artist initials, track set overlap and fuzzy overlap, track count and order, duration agreement, year/date/country comparisons, edition-token conflict, embedding cosine and source pair. Missing evidence is explicit, not agreement. Labels were requested separately for all three source pairs through the supplied teacher service; they are fallible source-only judgments and not independent ground truth. The Discogs–MusicBrainz run returned 1,500 labels (300 positives), and Discogs–Last.fm returned 2,163 labels (299 positives). MusicBrainz–Last.fm timed out harness-side after 7,200 seconds; its completed source-native seed checkpoint supplies 100 labels (30 positives), not a full active-learning run. Local waiting processes also reached their initial 30-minute limit and were resumed against the same request IDs, without duplicate submissions. Saved training/validation splits are disjoint and stratified by source pair and label. A CatBoost depth-five classifier is trained on 75% of labels with early stopping on the remaining 25%; per-pair thresholds maximize precision-biased F0.8 on that validation split. The validated model is retained without retraining on validation. The final model configuration and held-out metrics are recorded below; candidate-conditioned validation recall cannot estimate global blocking recall.

All scored candidates, including negatives and alternative matches, appear in `matching/scored_pairs.csv`. Its decision precedes clustering constraints. `correspondences.csv` contains accepted graph edges, not cluster-closure pairs.

## Clustering and refinement
Process positive edges in descending score with deterministic ID tie-breaking. To avoid collapsing neighboring issues, a cluster cannot contain two records from the same source. This is supported particularly by Discogs' many artist/title duplicates that differ by year, market or tracklist, but may leave genuine source duplicates separate. A three-source bridge cannot join incompatible explicit MusicBrainz/Discogs release markets or years differing by more than two. Clusters are at most size three; unmatched records are retained. The one-per-source assumption is conservative for sparse or duplicated Last.fm results and is a known limitation.

## Fusion
Fuse only final cluster members. Empty values do not vote. Choose the modal canonical value; text votes use punctuation/order-insensitive word keys, tracks vote by case-insensitive sets. Dates first prefer the most precise raw source date (full calendar date over a year or year-month); other ties use MusicBrainz, Discogs, then Last.fm, and native ID. This is a deterministic heuristic, not an empirically established accuracy ranking: MusicBrainz supplies structured release data, while Last.fm often has absent or partial tracklists and abbreviated artist strings. Do not average incompatible duration totals or union competing editions' tracklists. Labels are the union of supported label tokens. Every output value has member-record provenance in `fusion/provenance.csv`; IDs select the preferred member identifier, distinct from deterministic cluster `_id`.

## Diagnostics and reproducibility
`work/rebuild.sh` regenerates normalization, mapping, candidates, model scores, membership, accepted edges, fused values, provenance, diagnostics and this report without network or training. The saved model and embeddings are run artifacts, not external answer data. The provided self-check verifies IDs, formats and joins; it does not establish correctness. No reference solutions, hidden evaluation files or external music metadata were used. GPU availability was checked and was true, but the feature model and blocking use CPU execution.

Known limitations: partial dates have imputed first-day precision; broad multi-genres lose secondary tags; sparse Last.fm rows often cannot identify a specific issue; same-content reissues without edition identifiers are intrinsically ambiguous; teacher labels may treat album-level similarity as release identity.

'''
 text+='### Blocking diagnostics\n```json\n'+json.dumps(b,indent=2)+'\n```\n'
 text+='### Matching configuration and validation\n```json\n'+json.dumps(m,indent=2)+'\n```\n'
 text+='### Final integration diagnostics\n```json\n'+json.dumps(d,indent=2)+'\n```\n'
 p=ROOT/'submission/report.md';p.with_suffix('.md.tmp').write_text(text);os.replace(p.with_suffix('.md.tmp'),p)
if __name__=='__main__':report()
