import sys,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from normalize import *
def main():
 model=json.load(open(ROOT/'work/model_config.json'));block=json.load(open(ROOT/'work/blocking_diagnostics.json'));diag=json.load(open(ROOT/'work/final_diagnostics.json'));audit=json.load(open(ROOT/'work/audit.json'))
 coverage=list(csv.DictReader(open(ROOT/'work/taxonomy_coverage.csv')))
 totals=collections.defaultdict(lambda:[0,0])
 for r in coverage:totals[r['attribute']][0]+=int(r['canonical']);totals[r['attribute']][1]+=int(r['non_null'])
 text=f'''# Product integration

## Entity and data
One entity is one manufacturer's specific hardware configuration, not a family or an offer. All 3,012 source records are retained, using their original ids. Source sizes are 812, 812, 762, and 626. No external product data, benchmark labels, or correctness evaluator was used.

## Schema matching
The source metadata and actual examples establish 25 direct semantic mappings per source. Depth maps to length, video memory is distinct from disk capacity, and model is distinct from manufacturer part number. `sm_mapping.csv` contains all 100 mappings. `work/mapping_inventory.csv` documents transformations. Native identifiers never serve as identity evidence.

## Normalization
The exact per-record inputs to fusion are exported in all four normalization tables. Shared functions canonicalize brand aliases, category names, GPU chipset spelling, PCIe and SATA conventions, USB-IF aliases, memory technology, connector names, colors (including observed multilingual aliases), and form factors. Part-number suffixes remain intact. Numeric values use compact decimal strings without integer `.0` suffixes. Raw TB capacities convert with 1 TB = 1,000 GB; raw GPU MB values convert with 1 GB = 1,024 MB. Dimensions and weight use explicit source unit evidence when available and conservative geometry-based scale heuristics otherwise. Conversions include inches to mm, cm to mm, kg to grams, ounces and pounds to grams. Attached USB-version/capacity text is handled separately. Missing values remain empty. Product type and brand are inferred from source text only when supported.

All three supplied taxonomy files were read. Product type is the schema's closed four-value enum; the other references are partial vocabularies and do not invalidate unlisted hardware terms. `work/taxonomy_plan.json` records policies and `work/taxonomy_coverage.csv` counts recognized versus retained open values. Recognized/nonempty values: {dict((k,f'{v[0]}/{v[1]}') for k,v in totals.items())}. Recognition rates measure coverage, not correctness. Original conflicting title/description extractions are not silently replaced with outside facts.

## Blocking
The complete candidate union combines bidirectional top-35 word-TFIDF neighbors, top-35 character-TFIDF neighbors, top-40 embedding neighbors, exact model numbers, brand/model keys, and brand/type/capacity or chipset blocks. Embeddings are cached 256-dimensional text-embedding-3-small vectors made from supplied product fields. No embeddings or network calls are needed on rebuild.

Full cross-source Cartesian size: {block['full_pairs']:,}. Exported candidates: {block['candidates']:,}. Reduction ratio: {block['reduction_ratio']:.4%}. Zero-candidate records: {block['zero_candidates']}. Per-record candidate quantiles (min, 25%, median, 75%, 95%, max): {block['candidates_per_record_quantiles']}. Per-source-pair counts: {block['by_source_pair']}. No correctness claim about blocking completeness is possible without independent labels.

## Matching
Requested LLM-teacher committee-guided active-learning labels for all six source pairs. Labels are judgments of the service, not independent ground truth. The saved disjoint stratified split uses seed {model['seed']}: {model['train_size']} training pairs ({model['train_positive']} positive) and {model['val_size']} validation pairs ({model['val_positive']} positive). All comparable raw source fields were supplied to the teacher. Validation sampling is candidate-biased, so its recall is optimistic.

The saved CPU CatBoost binary classifier uses {len(model['features'])} interpretable similarity features: TFIDF and embedding cosine, edit and token agreement, identifier overlap (including source-observed part numbers in titles/URLs), numeric tolerances, capacity evidence, and configuration markers. Missing evidence is distinct from agreement. Native record ids are excluded. GPU availability was checked (`True`), but this small classifier does not require GPU execution. Training used early stopping; saved trees: {model['iterations']}. Validation-selected threshold: {model['threshold']}. Validation precision: {model['validation']['precision']:.4f}; recall: {model['validation']['recall']:.4f}; F1: {model['validation']['f1']:.4f}; average precision: {model['average_precision']:.4f}. These are measurements on our teacher-label split only. The rebuild loads the saved model and never trains.

Every candidate receives a score and pre-clustering binary decision in `matching/scored_pairs.csv`. Pairwise positive decisions: {diag['pairwise_positive']:,}.

## Refinement and clustering
Merge candidate edges in descending score with deterministic tie-breaking, checking configuration consistency throughout each proposed merge. Observed nearly identical category inventories across sources support a one-record-per-source refinement constraint for these sampled tables; this is not asserted as a universal offer-identity rule. Contradictory capacities (2% tolerance), VRAM, categories, chipset variants, explicit physical form factors, or brands (except the observed HP/HPE alias relationship) cannot be joined through a weak transitive bridge. Unmatched records are singleton entities. `correspondences.csv` contains only accepted scored edges, not cluster-closure pairs.

Final entities: {diag['entities']:,}. Accepted edges: {diag['accepted_edges']:,}. Proposed merges excluded by source multiplicity or configuration checks: {diag['contradictory_merges_rejected']:,}. Cluster size distribution: {diag['size_distribution']}. Clusters with within-source multiplicity: {diag['within_source_multiplicity_clusters']}.

## Fusion
Fuse only the final membership, using exported normalized values. Ignore empties, vote on canonical values, and retain member-supported representatives. Numeric vote groups use 2% relative tolerance; incompatible numeric values are never averaged. Ties use support count, informativeness, and deterministic record/value ordering rather than assumed source accuracy. Model identifiers remain whole strings. Titles and descriptions use informative member representatives; offer-level URL/price/currency use deterministic source-supported values. Every fused attribute has optional cell-level provenance. Entity ids are stable functions of member native ids. `id` in the fused row is its entity id.

Attribute disagreement rates among entities with nonempty evidence are recorded in `work/final_diagnostics.json`; they are diagnostics, not accuracy. No independent fusion labels exist. Known limitations include raw extraction errors, title/description conflicts, incomplete model identifiers, unobserved color or revision distinctions, ambiguous physical dimensions, and the source uniqueness assumption. Fusion may retain an incorrect but supported extraction where member evidence cannot resolve a conflict.

## Validation and reproducibility
`work/audit.json` checks normalized record counts, numeric bounds, category enum, membership coverage, accepted-edge inclusion in candidates, and cell provenance. It found {len(audit['schema_range_violations'])} numeric/category violations, {len(audit['provenance_errors'])} provenance problems, and {len(audit['correspondences_outside_candidates'])} out-of-candidate correspondences. Every one of the {audit['membership_records']} membership records is unique and resolves to a native source id. `scripts/self_check.py` is run after the final revision. It checks contracts and joins, not benchmark correctness.

Run `bash work/rebuild.sh` to regenerate every submission data file and this report with no network, labels request, or training. Writes are atomic via temporary files and rename. Cached embeddings and the saved classifier are included in the workspace.
'''
 tmp=ROOT/'submission/report.md.tmp';tmp.write_text(text);tmp.replace(ROOT/'submission/report.md')
if __name__=='__main__':main()
