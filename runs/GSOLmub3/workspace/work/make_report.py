import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
work=ROOT/'work'
out=ROOT/'submission'
stats=json.loads((work/'integration_diagnostics.json').read_text())
blocking=json.loads((work/'blocking_diagnostics.json').read_text())
config=json.loads((work/'model_config.json').read_text()) if (work/'model_config.json').exists() else {}
validation=json.loads((work/'validation_metrics.json').read_text()) if (work/'validation_metrics.json').exists() else {}
audit=json.loads((work/'audit.json').read_text()) if (work/'audit.json').exists() else {}
final_validation=json.loads((work/'final_validation_metrics.json').read_text()) if (work/'final_validation_metrics.json').exists() else {}
text=f'''# Music release integration

## Scope and reproducibility
One entity is a specific release issue, not an album work. All {stats['records']:,} source rows retain native identifiers and are represented exactly once, including unmatched singletons. `work/rebuild.sh` regenerates every submitted data file from source tables, saved complete candidate/feature intermediates, saved embeddings, and (when available) saved classifiers; it performs no network access or training, including no TF-IDF refit. A SHA-256 manifest binds the intermediates to the exact pipeline, source tables, schema, taxonomy, and embeddings. `work/pipeline.py --stage all` is the development entrypoint that freshly recomputes those intermediates. Outputs are written to temporary files and atomically renamed. Source tables are never modified.

## Schema matching
Metadata descriptions, actual column types, examples, and missingness establish all correspondences. `rec_uid`, `item_code`, and `Attribute_1` map to `id`; release titles, performers, country, release date, duration, imprint, category, and tracklists map by meaning. Last.fm has no date, country, label, or genre; MusicBrainz has no label or genre. These remain missing rather than being imputed during normalization. All source columns contribute. Detailed source profiles (non-null counts, null rates, physical types, semantic targets, and examples) are in `work/source_profile.json`; `work/mapping_inventory.csv` records every transformation and its rationale.

## Normalization
Unicode/encoding repair, whitespace canonicalization, and source-native ids are applied symmetrically. Comparison keys additionally ignore case, punctuation and diacritics, without destroying displayed edition qualifiers. Synthetic Last.fm title decorations (`Album:`, `*popular*`, `[explicit]`, `- new -`), redundant exact artist prefixes, and MusicBrainz suffixes `(album)`, `(release)`, `(orig.)` are removed. MusicBrainz inverted sort names are restored to display order when structurally recognizable. Real remix, live, deluxe, and other issue qualifiers remain.

Durations are already seconds in all three metadata files; zero and out-of-domain durations are missing. Tracklists are parsed with `ast.literal_eval` (never `eval`) and serialized as JSON arrays. Partial release dates are expanded with month/day 01; this is a documented precision convention, not evidence of an observed January release. Countries are harmonized to long-form aliases while regional release markets remain valid. Genres use only the exhaustive `Genre Name` column of the supplied taxonomy: aliases map Electronic to Electronic / Dance, Hip Hop to Hip Hop / Rap, Funk / Soul to R&B / Soul, Reggae to Reggae / Dub, etc. For multi-genre source values, the first recognized source-ordered genre is primary; unsupported categories remain empty. This loses the original broad Folk/World/Country distinction. `work/taxonomy_plan.json` and `work/taxonomy_coverage.csv` document choices and coverage. Materialized normalized tables are reloaded by subsequent stages.

## Blocking
The complete union includes normalized exact artist/title/tracklist blocks, independent title and artist character-TFIDF neighbors, and bidirectional 256-dimensional embedding neighbors. Empty keys never block together; generic tracklists and extremely large exact blocks are excluded from that blocking view, not from other views. No candidate is dropped merely to fit an output size. Embeddings were obtained through the provided embeddings endpoint and saved locally. Counts and degree distributions are label-free diagnostics, not measured pair completeness.

```json
{json.dumps(blocking,indent=2)}
```

## Entity matching
Pair features include title/artist edit and token similarities; ordered token alignment allowing full-name/initial matches; artist comparison copies without database numeric suffixes; exact, fuzzy, informative, and order-sensitive tracklist agreement and track counts; duration agreement and difference; calendar-year/date agreement; country agreement; missingness; and embedding similarity. Artist abbreviations are not blindly expanded in displayed normalization: even an apparently unique full-name expansion can corrupt genuine stage names. Missing values are unknown, not agreements. Release-specific evidence is separate from generic album title agreement. Explicit disjoint release markets or known release years more than one year apart cap the match score at 0.001, rather than collapsing a reissue into the original album; broad/composite market labels are expanded only for compatibility comparisons, not fused output. This conservative gate can miss true links when a source country or year is wrong. The teacher labeling service is used only to create our own judgments; its labels are not independent ground truth. Matching configuration:

```json
{json.dumps(config or {'matcher':'initial conservative evidence rules','threshold':0.9},indent=2)}
```

Self-labeled held-out measurements (not benchmark correctness):

```json
{json.dumps(validation,indent=2)}
```

The submitted scored-pairs file contains every candidate and its pre-clustering decision, including rejected pairs. End-to-end checks on the same held-out own teacher/manual judgments distinguish candidate retention, pair decisions, accepted edges, and final cluster closure:

```json
{json.dumps(final_validation,indent=2)}
```

These teacher judgments and the focused request selection are correlated with the features; additional manual judgments in `work/manual_judgments.csv` were selected by inspecting ambiguous model scores and have explicit per-pair rationales. Both kinds are our own labels. The manual review exposed different compilations, numbered volumes, remix issues, and a five-track English single versus a ten-track English/Finnish double-disc issue despite identical recorded durations. Validation is development-selected, not independent benchmark correctness; pair partitioning remains stable, but record-level overlap and using earlier model scores for sample selection can make the measurements optimistic.

## Refinement and clustering
Positive edges are considered in descending score with deterministic id tie-breaks. Discogs and MusicBrainz remain source-exclusive to prevent a sparse Last.fm title from bridging multiple issues. An observed exception permits rich Last.fm duplicates only when normalized title, artist core, complete ordered nonempty tracklist, and nonzero duration are identical. Sparse Last.fm duplicates remain separate. Before joining larger clusters, any scored cross-link below 0.15 vetoes the merge; unknown cross-links are not treated as negative. Same-component accepted edges are retained; source-conflicting merges are rejected. These are conservative issue-level assumptions, not proven universal uniqueness constraints; some genuine within-source duplicates can therefore remain separate. All rejected alternatives remain available in scored candidates, and rejected positive edges are logged in `work/cluster_rejected.csv`. Cluster identifiers are stable hashes of sorted native member ids. Correspondences contain accepted edges, not all closure-implied pairs.

## Fusion
Fusion reads final membership and normalized member values only. Text and country values use normalized majority vote with a deterministic source-order tie-break, not learned claims of source accuracy. Dates prefer supported non-placeholder month/day values in the majority year. Duration is an observed value with most support within 5 seconds; unsupported numerical averages are avoided. Labels are source-supported set unions. Tracklists choose a template by modal member track-count, breaking ties toward completeness, then align other lists by maximum-weight track-title assignment. Near-equivalent spellings vote within each slot (case-insensitive), with deterministic source-order tie-breaks. This avoids a naive union introducing both a misspelling and its corrected version. No unsupported tracks are invented, but unresolved edits and source omissions remain possible. Genre is a controlled canonical member value. Every nonempty fused cell has member-id provenance in `fusion/provenance.csv`.

## Diagnostics and limitations
```json
{json.dumps(stats,indent=2)}
```
Materialized-output audit:

```json
{json.dumps(audit,indent=2)}
```

These are coverage, density, graph, provenance-support, and disagreement measurements, not fusion accuracy. The supplied checker validates contracts and joins, not identity correctness. No reference mappings, judged fusion values, external answers, or evaluation artifacts were used. Ambiguous short/common titles, sparse Last.fm rows, copied metadata, same-title release issues, fuzzy track differences, and day-01 date conventions remain limitations. GPU availability was checked and was true; embedding search and tabular matching do not require it.
'''
proof_path=work/'reproducibility.json'
if proof_path.exists():
    proof=json.loads(proof_path.read_text())
    current_models={path.name:hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(work.glob('matcher_*.cbm'))}
    same_pipeline=proof.get('pipeline_sha256')==hashlib.sha256((work/'pipeline.py').read_bytes()).hexdigest()
    same_data=all((out/name).exists() and hashlib.sha256((out/name).read_bytes()).hexdigest()==value for name,value in proof.get('data_sha256',{}).items())
    if same_pipeline and proof.get('model_hashes')==current_models and same_data:
        text+='\n## Offline rebuild verification\nA test temporarily removed `submission/`, unset both embedding API environment variables, and executed the complete declared rebuild. Every regenerated CSV was byte-identical by SHA-256, including complete candidates and scores. The proof in `work/reproducibility.json` matches the current pipeline, classifiers, and submitted CSVs.\n'
p=out/'report.md.tmp'
p.write_text(text)
p.replace(out/'report.md')
